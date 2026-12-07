#!/usr/bin/env python3
"""Build contribution-streak cards (dark + light SVG) from the GitHub contribution calendar.

Runs inside GitHub Actions. Needs two environment variables:
  GITHUB_TOKEN  the token Actions provides automatically
  USERNAME      the GitHub account to read
Writes streak/streak-dark.svg and streak/streak-light.svg
"""
import html
import json
import os
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone

API = "https://api.github.com/graphql"

QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    createdAt
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""

FONT = "'Fira Code','JetBrains Mono',ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"

THEMES = {
    "dark": dict(bg="#0d1117", border="#1f2a24", text="#e6edf3", sub="#8b949e",
                 accent="#22c55e", lime="#84cc16", divider="#30363d"),
    "light": dict(bg="#ffffff", border="#d0d7de", text="#24292f", sub="#57606a",
                  accent="#16a34a", lime="#65a30d", divider="#d0d7de"),
}


# ----------------------------------------------------------------- data
def graphql(token, variables):
    request = urllib.request.Request(
        API,
        data=json.dumps({"query": QUERY, "variables": variables}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "profile-streak-card"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.load(response)
    if payload.get("errors"):
        raise RuntimeError(payload["errors"])
    return payload["data"]["user"]


def fetch_days(login, token, today):
    """Return {date: contribution_count} for the whole life of the account."""
    days = {}

    def collect(user):
        calendar = user["contributionsCollection"]["contributionCalendar"]
        for week in calendar["weeks"]:
            for day in week["contributionDays"]:
                d = date.fromisoformat(day["date"])
                # overlapping weeks at year edges report 0, so keep the larger value
                days[d] = max(days.get(d, 0), day["contributionCount"])

    current = graphql(token, {"login": login, "from": f"{today.year}-01-01T00:00:00Z",
                              "to": f"{today.isoformat()}T23:59:59Z"})
    collect(current)
    created_year = int(current["createdAt"][:4])
    for year in range(created_year, today.year):
        collect(graphql(token, {"login": login, "from": f"{year}-01-01T00:00:00Z",
                                "to": f"{year}-12-31T23:59:59Z"}))
    return days


# ----------------------------------------------------------------- logic
def compute(days, today):
    total = sum(days.values())
    active = sorted(d for d, count in days.items() if count > 0)
    first = active[0] if active else None

    longest = (0, None, None)
    run_start, run_len, previous = None, 0, None
    for d in active:
        if previous is not None and (d - previous).days == 1:
            run_len += 1
        else:
            run_start, run_len = d, 1
        previous = d
        if run_len > longest[0]:
            longest = (run_len, run_start, d)

    # today may not have a commit yet: the streak is only broken once the day is over
    end = today if days.get(today, 0) > 0 else today - timedelta(days=1)
    length, d = 0, end
    while days.get(d, 0) > 0:
        length += 1
        d -= timedelta(days=1)
    current = (length, end - timedelta(days=length - 1) if length else None, end if length else None)

    return dict(total=total, first=first, current=current, longest=longest, today=today)


# ----------------------------------------------------------------- render
def fmt(d, today):
    label = f"{d.strftime('%b')} {d.day}"
    return label if d.year == today.year else f"{label}, {d.year}"


def span(start, end, today):
    if start is None:
        return "No streak yet"
    right = "Present" if end == today else fmt(end, today)
    return f"{fmt(start, today)} - {right}"


def render(stats, theme_name):
    t = THEMES[theme_name]
    today = stats["today"]
    cur_len, cur_start, cur_end = stats["current"]
    best_len, best_start, best_end = stats["longest"]
    first = stats["first"]
    total_span = f"{fmt(first, today)} - Present" if first else "No contributions yet"
    circumference = 365  # 2 * pi * 58
    ring_fill = circumference if cur_len else 0

    def column(x, value, label, caption):
        return (f'<g class="fade"><text x="{x}" y="122" text-anchor="middle" font-size="64" font-weight="700" fill="{t["text"]}">{value}</text>'
                f'<text x="{x}" y="164" text-anchor="middle" font-size="21" fill="{t["text"]}">{html.escape(label)}</text>'
                f'<text x="{x}" y="194" text-anchor="middle" font-size="16" fill="{t["sub"]}">{html.escape(caption)}</text></g>')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 250" width="100%" role="img" aria-label="Contribution streak: {cur_len} day current streak, {best_len} day longest streak, {stats["total"]} total contributions">
<style>
text{{font-family:{FONT}}}
.fade{{opacity:0;animation:fade .8s ease-out .2s forwards}}
@keyframes fade{{to{{opacity:1}}}}
.ring{{stroke-dasharray:{circumference};stroke-dashoffset:{circumference};animation:ring 1.3s ease-out .3s forwards}}
@keyframes ring{{to{{stroke-dashoffset:{circumference - ring_fill}}}}}
.flame{{animation:flicker 1.6s ease-in-out infinite}}
@keyframes flicker{{0%,100%{{opacity:1}}50%{{opacity:.65}}}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}.fade{{opacity:1!important}}.ring{{stroke-dashoffset:{circumference - ring_fill}!important}}}}
</style>
<rect x=".5" y=".5" width="899" height="249" rx="16" fill="{t["bg"]}" stroke="{t["border"]}"/>
<line x1="300" y1="28" x2="300" y2="210" stroke="{t["divider"]}"/>
<line x1="600" y1="28" x2="600" y2="210" stroke="{t["divider"]}"/>
{column(150, f"{stats['total']:,}", "Total Contributions", total_span)}
<g class="fade">
<circle cx="450" cy="100" r="58" fill="none" stroke="{t["divider"]}" stroke-width="7"/>
<circle class="ring" cx="450" cy="100" r="58" fill="none" stroke="{t["accent"]}" stroke-width="7" stroke-linecap="round" transform="rotate(-90 450 100)"/>
<g class="flame" transform="translate(450 42) scale(1.4)"><path d="M0-10C4-5 8-1 8 3A8 8 0 0 1-8 3C-8 0-5-2-4-6-3-4-1-3 0-10Z" fill="{t["lime"]}"/></g>
<text x="450" y="120" text-anchor="middle" font-size="54" font-weight="700" fill="{t["accent"]}">{cur_len}</text>
<text x="450" y="184" text-anchor="middle" font-size="21" font-weight="700" fill="{t["accent"]}">Current Streak</text>
<text x="450" y="210" text-anchor="middle" font-size="16" fill="{t["sub"]}">{html.escape(span(cur_start, cur_end, today))}</text>
</g>
{column(750, str(best_len), "Longest Streak", span(best_start, best_end, today))}
<text x="450" y="238" text-anchor="middle" font-size="11" fill="{t["sub"]}" opacity=".7">as of {fmt(today, today)}</text>
</svg>'''


# ----------------------------------------------------------------- main
def main():
    token, login = os.environ.get("GITHUB_TOKEN"), os.environ.get("USERNAME")
    if not token or not login:
        sys.exit("GITHUB_TOKEN and USERNAME must be set")
    today = datetime.now(timezone.utc).date()
    stats = compute(fetch_days(login, token, today), today)
    os.makedirs("streak", exist_ok=True)
    for name in THEMES:
        with open(f"streak/streak-{name}.svg", "w", encoding="utf-8") as out:
            out.write(render(stats, name))
    print(f"total={stats['total']} current={stats['current'][0]} longest={stats['longest'][0]}")


if __name__ == "__main__":
    main()
