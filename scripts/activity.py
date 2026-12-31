"""Draw my latest GitHub activity as an animated neon monitor (SVG).

Private work appears only as a date and a commit count. Repo names, commit messages
and line counts from private repos are never drawn or printed: this repo, its images
and its Actions logs are all public.
"""
import json
import os
import re
import urllib.request
from datetime import datetime, timezone
from html import escape

USER = "Sp1cyTortilla"
# Repos to keep off the monitor. The profile repo is skipped so it doesn't list itself.
EXCLUDE = {USER}
API = os.environ.get("GITHUB_API_URL", "https://api.github.com")
OUT = os.path.join(os.path.dirname(__file__), "..", "assets")

BG, TEXT, MUTED = "#12061f", "#f3e9ff", "#c3aee0"
PINK, CYAN, YELLOW, VIOLET = "#ff3d9a", "#38e8ff", "#ffd166", "#b18cff"
COLORS = {"MERGE": VIOLET, "COMMIT": CYAN, "NEW REPO": YELLOW, "RELEASE": PINK}
FONT = "ui-monospace,SFMono-Regular,Menlo,Consolas,'DejaVu Sans Mono',monospace"


def get(path, token=os.environ.get("GITHUB_TOKEN")):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": USER}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with urllib.request.urlopen(urllib.request.Request(API + path, headers=headers), timeout=30) as r:
        return json.load(r)


def collect_private(limit=4):
    """One anonymous line per day of private work, or nothing if there is no working token."""
    token = os.environ.get("PRIVATE_TOKEN")
    if not token:
        print("No private token set, showing public activity only")
        return []
    days = {}
    try:
        for repo in get("/user/repos?affiliation=owner&visibility=private&sort=pushed&per_page=10", token):
            if not repo["private"] or repo["size"] == 0:
                continue
            for c in get(f"/repos/{repo['full_name']}/commits?author={USER}&per_page=100", token):
                when = c["commit"]["committer"]["date"]
                d = days.setdefault(when[:10], {"when": when, "count": 0, "repos": set()})
                d["when"] = max(d["when"], when)
                d["count"] += 1
                d["repos"].add(repo["id"])
    except Exception:
        # Say nothing specific: the error text could contain a private repo's name.
        print("Could not read private activity (token expired or missing access?)")
        return []
    items = []
    for d in sorted(days.values(), key=lambda d: d["when"], reverse=True)[:limit]:
        n, r = d["count"], len(d["repos"])
        commits = f"{n} commit{'s' if n > 1 else ''}"
        items.append({"when": d["when"], "kind": "COMMIT", "repo": "private work",
                      "text": f"{commits} in {r} repos" if r > 1 else f"{commits} in 1 repo"})
    return items


def collect(limit=8):
    items = []
    repos = get(f"/users/{USER}/repos?type=owner&sort=pushed&per_page=100")
    repos = [r for r in repos if not (r["private"] or r["fork"] or r["name"] in EXCLUDE)]
    for repo in repos:
        name = repo["name"]
        items.append({"when": repo["created_at"], "kind": "NEW REPO", "repo": name, "text": "Created repository"})
    # Repos are sorted by last push, so the newest activity is always in the first few.
    for repo in repos[:limit]:
        name = repo["name"]
        if repo["size"] == 0:  # an empty repo has no commits to list
            continue
        merged = set()
        for c in get(f"/repos/{USER}/{name}/commits?author={USER}&per_page=30"):
            lines = [l for l in c["commit"]["message"].splitlines() if l.strip()] or ["(no message)"]
            kind, text = "COMMIT", lines[0]
            if len(c["parents"]) > 1:
                kind = "MERGE"
                if text.startswith("Merge pull request") and len(lines) > 1:
                    text = lines[1]
                    merged.add(text)
            elif text in merged:  # already shown by the merge that brought it in
                continue
            items.append({"when": c["commit"]["committer"]["date"], "kind": kind, "repo": name,
                          "text": text, "sha": c["sha"]})
        for rel in get(f"/repos/{USER}/{name}/releases?per_page=5"):
            if rel["published_at"]:
                items.append({"when": rel["published_at"], "kind": "RELEASE", "repo": name,
                              "text": rel["name"] or rel["tag_name"]})
    items += collect_private()
    items.sort(key=lambda i: i["when"], reverse=True)
    items = items[:limit]
    for i in items:
        if "sha" in i:
            i["stats"] = get(f"/repos/{USER}/{i['repo']}/commits/{i['sha']}").get("stats")
    return items


def clip(s, n):
    s = re.sub(r"[\x00-\x1f\x7f]", " ", s)
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def short(n):
    return str(n) if n < 1000 else f"{n / 1000:.1f}k"


def day(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).strftime("%b %d")


def t(x, y, s, color, size=15, extra=""):
    return f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" {extra}>{escape(s)}</text>'


def stats(i, x, y):
    s = i.get("stats")
    if not s:
        return ""
    return (f'<text x="{x}" y="{y}" font-size="14" text-anchor="end"><tspan fill="#5dffb0">+{short(s["additions"])}</tspan>'
            f'<tspan fill="#ff7a9c"> -{short(s["deletions"])}</tspan></text>')


def tag(kind, x, y):
    c = COLORS[kind]
    return (f'<rect x="{x}" y="{y - 16}" width="84" height="22" rx="4" fill="{c}" fill-opacity=".14" stroke="{c}"/>'
            + t(x + 42, y, kind, c, 13, 'text-anchor="middle" font-weight="700"'))


def monitor(items, wide):
    W, step = (900, 37) if wide else (420, 58)
    items = items if wide else items[:5]
    n = len(items)
    screen_h = 74 + n * step + 26
    H = screen_h + 24 + 50
    css, rows = "", ""
    for i, it in enumerate(items):
        # Oldest line lands first, newest lands last on top. The loop is 16 s.
        start = 3 + (n - 1 - i) * 4
        css += (f".r{i}{{animation:r{i} 16s infinite}}@keyframes r{i}{{0%,{start}%{{opacity:0;transform:translateX(-18px)}}"
                f"{start + 2}%,96%{{opacity:1;transform:none}}100%{{opacity:0;transform:none}}}}")
        y = 100 + i * step
        hl = f'<rect x="28" y="{y - 24}" width="{W - 56}" height="{step - 1}" rx="4" fill="{PINK}" fill-opacity=".16"/>' if i == 0 else ""
        if wide:
            body = (t(44, y, day(it["when"]), MUTED) + tag(it["kind"], 112, y) + t(214, y, clip(it["repo"], 16), YELLOW)
                    + t(374, y, clip(it["text"], 40), TEXT) + stats(it, W - 44, y))
        else:
            body = (tag(it["kind"], 36, y) + t(130, y, clip(it["repo"], 16), YELLOW)
                    + t(W - 36, y, day(it["when"]), MUTED, 14, 'text-anchor="end"') + t(36, y + 25, clip(it["text"], 26), TEXT)
                    + stats(it, W - 36, y + 25))
        rows += f'<g class="r{i}">{hl}{body}</g>'
    synced = datetime.now(timezone.utc).strftime("synced %b %d")
    end = 80 + n * step + 14
    label = "; ".join(f'{day(i["when"])} {i["kind"].lower()} {i["repo"]}: {i["text"]}' for i in items)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="{FONT}"><title>Recent GitHub activity. {escape(label)}</title>
<defs><pattern id="s" width="4" height="4" patternUnits="userSpaceOnUse"><rect width="4" height="1.4" fill="#000" fill-opacity=".28"/></pattern>
<linearGradient id="b" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{PINK}"/><stop offset="1" stop-color="{CYAN}"/></linearGradient>
<linearGradient id="w" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{CYAN}" stop-opacity="0"/><stop offset="1" stop-color="{CYAN}" stop-opacity=".13"/></linearGradient>
<clipPath id="c"><rect x="18" y="18" width="{W - 36}" height="{screen_h}" rx="10"/></clipPath></defs>
<style>{css}.k{{animation:k 1.1s infinite steps(1)}}@keyframes k{{50%{{opacity:0}}}}.w{{animation:w 7s infinite linear}}@keyframes w{{from{{transform:translateY(-80px)}}to{{transform:translateY({screen_h + 20}px)}}}}@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}.w{{display:none}}}}</style>
<path d="M{W / 2 - 50} {screen_h + 34}h100l12 30h-124z" fill="#2a1145"/><rect x="{W / 2 - 110}" y="{H - 14}" width="220" height="10" rx="5" fill="url(#b)"/>
<rect x="3" y="3" width="{W - 6}" height="{screen_h + 30}" rx="18" fill="#1f0d36" stroke="url(#b)" stroke-width="3"/>
<g clip-path="url(#c)"><rect x="18" y="18" width="{W - 36}" height="{screen_h}" fill="{BG}"/>
{t(36, 48, "RECENT ACTIVITY", PINK, 17, 'font-weight="700" letter-spacing="1.5"')}{t(W - 36, 48, synced, MUTED, 14, 'text-anchor="end"')}
<path d="M18 64H{W - 18}" stroke="{PINK}" stroke-opacity=".5"/>{rows}
{t(36, end, ">", PINK)}<rect class="k" x="52" y="{end - 13}" width="9" height="16" fill="{CYAN}"/>
<rect class="w" x="18" y="0" width="{W - 36}" height="80" fill="url(#w)"/><rect x="18" y="18" width="{W - 36}" height="{screen_h}" fill="url(#s)"/></g></svg>
'''


if __name__ == "__main__":
    found = collect()
    if not found:
        raise SystemExit("No activity found, keeping the old monitor")
    for name, wide in (("activity", True), ("activity-mobile", False)):
        with open(os.path.join(OUT, f"{name}.svg"), "w", encoding="utf-8") as f:
            f.write(monitor(found, wide))
