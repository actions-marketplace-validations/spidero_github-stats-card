"""Star history of chosen repositories: cumulative stars over time (line chart, one line per repo).

Option star_repos: up to 5 repositories, "owner/repo" or just "repo" (= owned by the user).
Data comes from GitHub's star history endpoint (GET /repos/{owner}/{repo}/stargazers/history,
2026-09): exact star counts per day, grouped in weeks, newest first, 30 weeks per page. It works
for any public repository with the default GITHUB_TOKEN (the stargazer *list* is limited to
repository admins since 2026-07). The line always ends at today's real total.
"""
import datetime as dt
import urllib.error

from ..svg import THEMES, card, escape, human
from .activity import CSS, LEFT, RIGHT, TOP, _draw, _grid, _path, nice_max

DESCRIPTION = "Star history of chosen repositories (option star_repos, one line per repo)"

MAX_REPOS = 5
MAX_PAGES = 100     # the endpoint serves at most 100 pages of 30 weeks (~57 years)
MAX_POINTS = 200    # points kept per repository (keeps --dump-data files small)
# Line colors after the theme accent (mid-tones, readable on light and dark backgrounds)
PALETTE = ["#f0883e", "#a371f7", "#3fb950", "#db61a2", "#e3b341", "#39c5cf"]


def _rgb(color):
    h = color.lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return None


def line_colors(accent):
    """Accent first, then the palette without colors too close to the accent (e.g. orange on sunset)."""
    a = _rgb(accent)
    rest = [p for p in PALETTE
            if a is None or sum((x - y) ** 2 for x, y in zip(a, _rgb(p))) ** 0.5 >= 90]
    return [accent] + rest


def full_name(login, repo):
    return repo if "/" in repo else f"{login}/{repo}"


def cumulative(weeks):
    """Star history weeks [{"week": unix ts of Sunday, "days": [7 counts]}] (any order)
    -> [(iso_date, cumulative stars)] for days on which stars were added."""
    out, total = [], 0
    for w in sorted(weeks, key=lambda w: w["week"]):
        sunday = dt.datetime.fromtimestamp(w["week"], dt.timezone.utc).date()
        for i, n in enumerate(w["days"]):
            if n:
                total += n
                out.append(((sunday + dt.timedelta(days=i)).isoformat(), total))
    return out


def thin(points, limit=MAX_POINTS):
    """Keep at most `limit` points, evenly spread, always with the first and the last one."""
    if len(points) <= limit:
        return points
    return [points[round(i * (len(points) - 1) / (limit - 1))] for i in range(limit)]


def fetch(api, login, options):
    repos = options.get("star_repos") or []
    if not repos:
        raise SystemExit("the 'stars' card needs star_repos (e.g. star_repos: owner/repo)")
    out = []
    for repo in repos[:MAX_REPOS]:
        name = full_name(login, repo)
        try:
            info = api.rest(f"/repos/{name}")
        except urllib.error.HTTPError as e:
            raise SystemExit(f"'stars' card: cannot read repository {name} (HTTP {e.code})")
        weeks = []
        for page in range(1, MAX_PAGES + 1):
            batch = api.rest(f"/repos/{info['full_name']}/stargazers/history?per_page=30&page={page}")
            weeks += batch
            if len(batch) < 30:
                break
        out.append({"name": info["full_name"], "total": info["stargazers_count"],
                    "points": thin(cumulative(weeks))})
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    return {"today": today, "repos": out}


def _day(iso):
    return dt.date.fromisoformat(iso).toordinal()


def ticks(start, end, width):
    """X-axis labels [(ordinal, text)]: years for long spans, months otherwise; never overlapping."""
    d0, d1 = dt.date.fromordinal(start), dt.date.fromordinal(end)
    if end - start >= 730:
        marks = [(dt.date(y, 1, 1), str(y)) for y in range(d0.year + 1, d1.year + 1)]
        min_gap = 34
    else:
        marks, y, m = [], d0.year, d0.month
        while True:
            m += 1
            if m > 12:
                y, m = y + 1, 1
            day = dt.date(y, m, 1)
            if day > d1:
                break
            marks.append((day, day.strftime("%b %Y")))
        min_gap = 56
    px = width / max(end - start, 1)
    out, last_x = [], -1e9
    for day, label in marks:
        x = (day.toordinal() - start) * px
        if x - last_x >= min_gap:
            out.append((day.toordinal(), label))
            last_x = x
    return out


def render(data, theme, options):
    c = THEMES[theme]
    height, bottom = 235, 160
    today = _day(data["today"])
    repos = data["repos"]
    firsts = [_day(r["points"][0][0]) for r in repos if r["points"]]
    start = min(firsts, default=today - 30)
    if today - start < 30:
        start = today - 30
    ymax = nice_max(max((r["total"] for r in repos), default=0))
    px = (RIGHT - LEFT) / (today - start)

    def xy(day, count):
        return LEFT + (day - start) * px, bottom - (bottom - TOP) * count / ymax

    body = _grid(c, TOP, bottom, ymax)
    for day, label in ticks(start, today, RIGHT - LEFT):
        x = LEFT + (day - start) * px
        anchor = "end" if x > RIGHT - 25 else "middle"
        body.append(f'<line x1="{x:.1f}" y1="{bottom}" x2="{x:.1f}" y2="{bottom + 4}" stroke="{c["border"]}"/>')
        body.append(f'<text x="{x:.1f}" y="{bottom + 16}" text-anchor="{anchor}" class="small">{label}</text>')

    colors = line_colors(c["accent"])
    legend = []
    # Drawn in reverse, so the first repository (accent color) ends up on top
    for k in reversed(range(len(repos))):
        repo, color = repos[k], colors[k % len(colors)]
        pts = [xy(_day(d), n) for d, n in repo["points"]]
        if not pts:
            pts = [xy(start, 0)]
        pts.append(xy(today, repo["total"]))  # the line always ends at today's total
        if len(repos) == 1 and len(pts) > 1:
            area = _path(pts) + f" L{pts[-1][0]:.1f},{bottom} L{pts[0][0]:.1f},{bottom} Z"
            body.append(f'<path d="{area}" fill="{color}" fill-opacity="0.12" class="fade" '
                        f'style="animation-delay:600ms"/>')
        body.append(f'<path d="{_path(pts)}" pathLength="1" fill="none" stroke="{color}" stroke-width="2" '
                    f'stroke-linejoin="round" stroke-linecap="round" {_draw(k)}/>')
        legend.append((f"{repo['name']}: {human(repo['total'])}", color))

    # Legend in the given order; wraps into more rows (the card grows) when it doesn't fit
    rows, row, x = [], [], LEFT
    for label, color in reversed(legend):
        w = 23 + 6 * len(label) + 16
        if row and x + w - 16 > RIGHT:
            rows.append(row)
            row, x = [], LEFT
        row.append((x, label, color))
        x += w
    rows.append(row)
    for r, items in enumerate(rows):
        y = bottom + 33 + r * 16
        for x, label, color in items:
            body.append(f'<g class="fade" style="animation-delay:500ms">'
                        f'<line x1="{x}" y1="{y}" x2="{x + 18}" y2="{y}" stroke="{color}" stroke-width="2"/>'
                        f'<text x="{x + 23}" y="{y + 4}" class="small">{escape(label)}</text></g>')
    height += 16 * (len(rows) - 1)

    if len(repos) == 1:
        body.append(f'<text x="{RIGHT}" y="35" text-anchor="end" class="small">'
                    f'{escape(human(repos[0]["total"]))} stars</text>')
    title = options.get("title") or "Star History"
    return card(theme, title, "".join(body), height=height, extra_css=CSS)
