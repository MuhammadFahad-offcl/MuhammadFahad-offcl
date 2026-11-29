#!/usr/bin/env python3
"""Draws assets/dashboard.svg for the profile README.

Pulls live numbers from GitHub (contribution calendar, streaks, repos,
languages) and renders a self-contained animated SVG. Standard library only.

Usage
  GH_TOKEN=... python scripts/generate_dashboard.py     # live data
  python scripts/generate_dashboard.py --placeholder    # empty skeleton, no network

Env
  PROFILE_LOGIN  GitHub username (default MuhammadFahad-offcl)
  GH_TOKEN       token used for the API (Actions' GITHUB_TOKEN works and counts
                 public activity; use a PAT with read:user to include private
                 contributions)
"""
import datetime as dt
import html
import json
import os
import re
import sys
import textwrap
import urllib.error
import urllib.request

LOGIN = os.environ.get("PROFILE_LOGIN", "MuhammadFahad-offcl")
TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
OUT = os.path.join(ROOT, "assets", "dashboard.svg")
CARDS_DIR = os.path.join(ROOT, "assets", "cards")
README = os.path.join(ROOT, "README.md")
CARD_COUNT = 6  # latest pushed repos shown as cards (even number looks best)
HEATMAP_WEEKS = 26
EXCLUDE_LANGS = {"Jupyter Notebook"}  # keep the language bar about real code

LANG_COLORS = {
    "Python": "#34D399", "TypeScript": "#3178C6", "JavaScript": "#F7DF1E",
    "HTML": "#E34C26", "CSS": "#C084FC", "C++": "#F34B7D", "C": "#8A8A8A",
    "Java": "#B07219", "Shell": "#89E051", "Dockerfile": "#2496ED",
    "PLpgSQL": "#818CF8", "SCSS": "#C6538C", "Go": "#00ADD8", "Rust": "#DEA584",
}
FALLBACK = ["#06B6D4", "#8B5CF6", "#F59E0B", "#10B981", "#EC4899", "#64748B"]

# ---------------------------------------------------------------- fetching


def _request(url, data=None):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "profile-dashboard"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def graphql(query, variables=None):
    body = json.dumps({"query": query, "variables": variables or {}}).encode()
    res = _request("https://api.github.com/graphql", body)
    if "errors" in res:
        raise RuntimeError(res["errors"])
    return res["data"]


def rest(path):
    return _request("https://api.github.com" + path)


def fetch():
    now = dt.datetime.now(dt.timezone.utc)
    user = graphql(
        "query($l:String!){user(login:$l){createdAt followers{totalCount}}}", {"l": LOGIN}
    )["user"]
    created = dt.datetime.fromisoformat(user["createdAt"].replace("Z", "+00:00"))

    days, total_all = {}, 0
    q = (
        "query($l:String!,$f:DateTime!,$t:DateTime!){user(login:$l){contributionsCollection(from:$f,to:$t)"
        "{contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}}}"
    )
    for year in range(created.year, now.year + 1):
        start = max(created, dt.datetime(year, 1, 1, tzinfo=dt.timezone.utc))
        end = min(now, dt.datetime(year, 12, 31, 23, 59, 59, tzinfo=dt.timezone.utc))
        cal = graphql(q, {"l": LOGIN, "f": start.isoformat(), "t": end.isoformat()})[
            "user"]["contributionsCollection"]["contributionCalendar"]
        total_all += cal["totalContributions"]
        for w in cal["weeks"]:
            for d in w["contributionDays"]:
                day = dt.date.fromisoformat(d["date"])
                days[day] = max(days.get(day, 0), d["contributionCount"])

    repos, page = [], 1
    while True:
        batch = rest(f"/users/{LOGIN}/repos?type=owner&sort=pushed&per_page=100&page={page}")
        repos += batch
        if len(batch) < 100:
            break
        page += 1
    own = [r for r in repos if not r["fork"]]
    langs = {}
    for r in own:
        try:
            for name, n in rest(f"/repos/{r['full_name']}/languages").items():
                if name not in EXCLUDE_LANGS:
                    langs[name] = langs.get(name, 0) + n
        except urllib.error.URLError:
            pass

    return {
        "days": days, "total_all": total_all, "since": created.year,
        "repos": len(own), "followers": user["followers"]["totalCount"],
        "langs": langs,
        "repo_list": own,
    }


def streaks(days, today):
    cur = 0
    d = today if days.get(today, 0) > 0 else today - dt.timedelta(days=1)
    while days.get(d, 0) > 0:
        cur += 1
        d -= dt.timedelta(days=1)
    best = run = 0
    if days:
        d, last = min(days), today
        while d <= last:
            run = run + 1 if days.get(d, 0) > 0 else 0
            best = max(best, run)
            d += dt.timedelta(days=1)
    return cur, best

# --------------------------------------------------------------- rendering


def esc(s):
    return html.escape(str(s), quote=True)


def fmt(n):
    return f"{n:,}" if isinstance(n, int) else n


CSS = """
.s{font-family:-apple-system,'Segoe UI',Helvetica,Arial,sans-serif}
.m{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.v{font-size:40px;font-weight:800;fill:#F8FAFC}
.v2{font-size:30px;font-weight:800;fill:#F8FAFC}
.l{font-size:15px;fill:#CBD5E1}
.d{font-size:13px;fill:#94A3B8}
.h{font-size:22px;font-weight:700;fill:#F8FAFC}
.c{animation:pop .55s ease-out both}
.dot{animation:pulse 2s ease-in-out infinite}
.card{animation:rise .7s ease-out both}
@keyframes pop{from{opacity:0;transform:scale(.4)}to{opacity:1;transform:scale(1)}}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.25}}
@keyframes rise{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
.c{transform-box:fill-box;transform-origin:center}
"""

LEVELS = ["#141C30", "#164E63", "#0E7490", "#06B6D4", "#67E8F9"]
ACCENTS = {"blue": "#38BDF8", "amber": "#F59E0B", "green": "#34D399", "violet": "#A78BFA", "rose": "#FB7185"}


def tile(x, y, w, h, value, l1, l2, color, big=True, delay=0.0):
    c = ACCENTS[color]
    out = [
        f'<g class="card" style="animation-delay:{delay:.2f}s">',
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="16" fill="{c}" fill-opacity=".10" stroke="{c}" stroke-opacity=".40"/>',
        f'<rect x="{x}" y="{y + 18}" width="4" height="{h - 36}" rx="2" fill="{c}"/>',
    ]
    if big:
        out += [
            f'<text x="{x + 24}" y="{y + 54}" class="s v">{esc(value)}</text>',
            f'<text x="{x + 24}" y="{y + 80}" class="s l">{esc(l1)}</text>',
            f'<text x="{x + 24}" y="{y + 99}" class="s d">{esc(l2)}</text>',
        ]
    else:
        out += [
            f'<text x="{x + 24}" y="{y + 40}" class="s v2">{esc(value)}</text>',
            f'<text x="{x + 24}" y="{y + 62}" class="s l">{esc(l1)}</text>',
        ]
    out.append("</g>")
    return "".join(out)


def render(data, today):
    W, PAD = 880, 32
    inner = W - 2 * PAD
    placeholder = data is None
    days = {} if placeholder else data["days"]
    cur, best = (0, 0) if placeholder else streaks(days, today)
    last_year = sum(c for d, c in days.items() if today - dt.timedelta(days=364) <= d <= today)
    six_months = {d: c for d, c in days.items()
                  if d >= today - dt.timedelta(days=HEATMAP_WEEKS * 7) and d <= today}
    active = sum(1 for c in six_months.values() if c > 0)

    dash = "—"
    v = (lambda x: dash) if placeholder else fmt
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{{H}}" viewBox="0 0 {W} {{H}}" role="img" '
        f'aria-label="GitHub activity dashboard for {esc(LOGIN)}">',
        f"<style>{CSS}</style>",
        '<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#0B1224"/><stop offset="1" stop-color="#0A0F1E"/></linearGradient>'
        '<linearGradient id="lb" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#38BDF8"/>'
        '<stop offset="1" stop-color="#818CF8"/></linearGradient></defs>',
        f'<rect x=".5" y=".5" width="{W - 1}" height="{{H}}" rx="24" fill="url(#bg)" stroke="#1E293B"/>',
    ]

    # header
    stamp = "first refresh pending" if placeholder else f"redrawn every night · {today.day} {today.strftime('%b %Y')}"
    parts += [
        f'<text x="{PAD}" y="52" class="s h">On GitHub</text>',
        f'<text x="{W - PAD - 22}" y="50" text-anchor="end" class="m d">{esc(stamp)}</text>',
        f'<circle cx="{W - PAD - 8}" cy="45" r="5" fill="#34D399" class="dot"/>',
    ]

    # row 1
    gap, y = 16, 78
    w4 = (inner - 3 * gap) // 4
    since = "—" if placeholder else data["since"]
    row1 = [
        (v(last_year), "contributions in", "the last year", "blue"),
        (f"{v(cur)} days" if not placeholder else dash, "current streak", "days in a row", "amber"),
        (f"{v(best)} days" if not placeholder else dash, "longest streak", "all time", "green"),
        (v(0 if placeholder else data["total_all"]), "contributions", f"since {since}", "violet"),
    ]
    for i, (val, a, b, col) in enumerate(row1):
        parts.append(tile(PAD + i * (w4 + gap), y, w4, 116, val, a, b, col, delay=0.05 * i))

    # row 2
    y2 = y + 116 + gap
    w3 = (inner - 2 * gap) // 3
    nlang = 0 if placeholder else len(data["langs"])
    row2 = [
        (v(0 if placeholder else data["repos"]), "public repositories", "blue"),
        (v(active), "active days, last 6 months", "green"),
        (v(nlang), "languages used", "rose"),
    ]
    for i, (val, a, col) in enumerate(row2):
        parts.append(tile(PAD + i * (w3 + gap), y2, w3, 76, val, a, "", col, big=False, delay=0.25 + 0.05 * i))

    # heatmap panel
    py = y2 + 76 + gap
    ph = 340
    parts.append(f'<rect x="{PAD}" y="{py}" width="{inner}" height="{ph}" rx="16" fill="#0F172A" stroke="#1E293B"/>')
    px = PAD + 24
    gw = inner - 48 - 34  # leave room for weekday labels
    pitch = gw / HEATMAP_WEEKS
    cell = pitch - 4
    total6 = sum(six_months.values())
    title = "contributions in the last 6 months" if not placeholder else "contribution graph"
    parts.append(f'<text x="{px}" y="{py + 38}" class="s l" style="font-weight:700">'
                 f'{"" if placeholder else fmt(total6) + " "}{title}</text>')

    # grid origin: Sunday of the week HEATMAP_WEEKS-1 weeks ago
    sunday = today - dt.timedelta(days=(today.weekday() + 1) % 7)
    start = sunday - dt.timedelta(weeks=HEATMAP_WEEKS - 1)
    nz = sorted(c for c in six_months.values() if c > 0)

    def level(c):
        if c <= 0 or not nz:
            return 0
        q = lambda p: nz[min(len(nz) - 1, int(p * len(nz)))]
        return 1 if c <= q(.25) else 2 if c <= q(.5) else 3 if c <= q(.75) else 4

    gx, gy = px + 34, py + 86
    last_month = None
    for wk in range(HEATMAP_WEEKS):
        wdate = start + dt.timedelta(weeks=wk)
        if wdate.month != last_month and wk < HEATMAP_WEEKS - 1:
            parts.append(f'<text x="{gx + wk * pitch:.1f}" y="{py + 72}" class="s d">{wdate.strftime("%b")}</text>')
            last_month = wdate.month
    for i, lab in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        parts.append(f'<text x="{px}" y="{gy + i * pitch + cell * .75:.1f}" class="s d" style="font-size:12px">{lab}</text>')
    for wk in range(HEATMAP_WEEKS):
        for dow in range(7):
            d = start + dt.timedelta(weeks=wk, days=dow)
            if d > today:
                continue
            c = days.get(d, 0)
            parts.append(
                f'<rect class="c" x="{gx + wk * pitch:.1f}" y="{gy + dow * pitch:.1f}" width="{cell:.1f}" height="{cell:.1f}" '
                f'rx="5" fill="{LEVELS[level(c)]}" style="animation-delay:{0.4 + wk * 0.025:.2f}s"/>'
            )
    ly = py + ph - 26
    sx = PAD + inner - 24 - 150
    parts.append(f'<text x="{sx - 8}" y="{ly + 4}" class="s d" text-anchor="end">Less</text>')
    for i, col in enumerate(LEVELS):
        parts.append(f'<rect x="{sx + i * 22}" y="{ly - 10}" width="16" height="16" rx="4" fill="{col}"/>')
    parts.append(f'<text x="{sx + 112}" y="{ly + 4}" class="s d">More</text>')

    # languages panel
    ly0 = py + ph + gap
    lh = 150
    parts.append(f'<rect x="{PAD}" y="{ly0}" width="{inner}" height="{lh}" rx="16" fill="#0F172A" stroke="#1E293B"/>')
    parts.append(f'<text x="{px}" y="{ly0 + 38}" class="s l" style="font-weight:700">most used languages</text>')
    bar_w = inner - 48
    parts.append(f'<clipPath id="bar"><rect x="{px}" y="{ly0 + 54}" width="{bar_w}" height="14" rx="7"/></clipPath>')
    parts.append(f'<rect x="{px}" y="{ly0 + 54}" width="{bar_w}" height="14" rx="7" fill="#141C30"/>')
    if not placeholder and data["langs"]:
        items = sorted(data["langs"].items(), key=lambda kv: -kv[1])
        total = sum(n for _, n in items)
        top, rest = items[:6], sum(n for _, n in items[6:])
        if rest / total >= 0.005:
            top.append(("Other", rest))
        x = px
        parts.append('<g clip-path="url(#bar)">')
        for i, (name, n) in enumerate(top):
            w = bar_w * n / total
            col = LANG_COLORS.get(name, FALLBACK[i % len(FALLBACK)]) if name != "Other" else "#475569"
            parts.append(f'<rect x="{x:.1f}" y="{ly0 + 54}" width="{w + 1:.1f}" height="14" fill="{col}"/>')
            x += w
        parts.append("</g>")
        colw = bar_w / 4
        for i, (name, n) in enumerate(top):
            col = LANG_COLORS.get(name, FALLBACK[i % len(FALLBACK)]) if name != "Other" else "#475569"
            cx, cy = px + (i % 4) * colw, ly0 + 98 + (i // 4) * 26
            parts.append(f'<circle cx="{cx + 6:.1f}" cy="{cy - 5}" r="6" fill="{col}"/>')
            parts.append(f'<text x="{cx + 20:.1f}" y="{cy}" class="s l" style="font-size:14px">{esc(name)} '
                         f'<tspan fill="#94A3B8">{100 * n / total:.1f}%</tspan></text>')
    else:
        parts.append(f'<text x="{px}" y="{ly0 + 104}" class="s d">filled in by the nightly refresh</text>')

    H = ly0 + lh + PAD // 2 + 4
    return "".join(parts).replace("{H}", str(H)) + "</svg>"


# ------------------------------------------------------------ project cards


def ago(iso, now):
    t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    secs = max(0, int((now - t).total_seconds()))
    for size, unit in ((86400 * 30, "mo"), (86400 * 7, "w"), (86400, "d"), (3600, "h"), (60, "m")):
        if secs >= size:
            return f"{secs // size}{unit} ago"
    return "just now"


def clip(text, n):
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def last_commit(full_name):
    try:
        c = rest(f"/repos/{full_name}/commits?per_page=1")
        return c[0]["commit"]["message"].splitlines()[0] if c else ""
    except Exception:
        return ""


def card_svg(repo, commit, now):
    lang = repo.get("language") or ""
    col = LANG_COLORS.get(lang, "#38BDF8")
    desc = textwrap.wrap(repo.get("description") or "", 46)[:2]
    if len(textwrap.wrap(repo.get("description") or "", 46)) > 2:
        desc[1] = clip(desc[1] + " …", 46)
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="430" height="176" viewBox="0 0 430 176" '
        f'role="img" aria-label="{esc(repo["name"])}">',
        f"<style>{CSS}</style>",
        f'<rect x=".5" y=".5" width="429" height="175" rx="16" fill="#0F172A" stroke="#1E293B"/>',
        f'<rect x="0" y="24" width="4" height="128" rx="2" fill="{col}"/>',
        f'<text x="24" y="40" class="s" style="font-size:18px;font-weight:700;fill:#F8FAFC">{esc(clip(repo["name"], 27))}</text>',
        f'<text x="408" y="39" text-anchor="end" class="m d" style="font-size:12px">{esc(ago(repo["pushed_at"], now))}</text>',
    ]
    for i, line in enumerate(desc):
        out.append(f'<text x="24" y="{68 + i * 20}" class="s l" style="font-size:14px">{esc(line)}</text>')
    if commit:
        out.append(f'<text x="24" y="124" class="m" style="font-size:12.5px;fill:#7DD3FC">› {esc(clip(commit, 46))}</text>')
    x = 24
    if lang:
        out.append(f'<circle cx="{x + 5}" cy="152" r="5" fill="{col}"/>')
        out.append(f'<text x="{x + 16}" y="157" class="s l" style="font-size:13px">{esc(lang)}</text>')
        x += 24 + 8 * len(lang)
    if repo.get("stargazers_count"):
        out.append(f'<text x="{x}" y="157" class="s d" style="font-size:13px">★ {repo["stargazers_count"]}</text>')
        x += 44
    if repo.get("homepage"):
        out.append(f'<text x="406" y="157" text-anchor="end" class="s" style="font-size:13px;fill:#38BDF8">live ↗</text>')
    return "".join(out) + "</svg>"


def build_cards(repos, now):
    """Write assets/cards/*.svg and return the README block."""
    picks = [r for r in repos if r["name"].lower() != LOGIN.lower() and not r.get("archived")][:CARD_COUNT]
    os.makedirs(CARDS_DIR, exist_ok=True)
    for f in os.listdir(CARDS_DIR):
        if f.endswith(".svg"):
            os.remove(os.path.join(CARDS_DIR, f))
    lines = ['<p align="center">']
    for r in picks:
        fn = re.sub(r"[^A-Za-z0-9_.-]", "_", r["name"]) + ".svg"
        with open(os.path.join(CARDS_DIR, fn), "w", encoding="utf-8") as f:
            f.write(card_svg(r, last_commit(r["full_name"]), now))
        alt = esc(f'{r["name"]}: {r.get("description") or "repository"}')
        lines.append(f'  <a href="{r["html_url"]}"><img src="assets/cards/{fn}" width="49%" alt="{alt}"></a>')
    lines.append("</p>")
    return "\n".join(lines)


def update_readme(block):
    with open(README, encoding="utf-8") as f:
        text = f.read()
    pat = re.compile(r"(<!-- PROJECTS:START -->).*?(<!-- PROJECTS:END -->)", re.S)
    if not pat.search(text):
        print("README has no PROJECTS markers; skipped")
        return
    new = pat.sub(lambda m: f"{m.group(1)}\n{block}\n{m.group(2)}", text)
    if new != text:
        with open(README, "w", encoding="utf-8") as f:
            f.write(new)


def main():
    today = dt.datetime.now(dt.timezone.utc).date()
    if "--placeholder" in sys.argv:
        svg = render(None, today)
    else:
        data = fetch()
        svg = render(data, today)
        update_readme(build_cards(data["repo_list"], dt.datetime.now(dt.timezone.utc)))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"wrote {os.path.normpath(OUT)} ({len(svg)} bytes)")


if __name__ == "__main__":
    main()
