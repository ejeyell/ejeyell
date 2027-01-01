#!/usr/bin/env python3
"""Generate a self-contained 3D contribution calendar for the profile README."""
import argparse
import json
import math
import os
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from xml.etree import ElementTree

OUT = Path(__file__).resolve().parent / "assets" / "contributions.svg"
QUERY = """query Profile($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}"""


def github_calendar():
    """Request only aggregate daily counts. No private repository access needed."""
    login = os.environ.get("GITHUB_REPOSITORY_OWNER", "ejeyell")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"],
                 "Content-Type": "application/json", "User-Agent": "profile-calendar"},
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=25) as response:
                body = json.load(response)
            if body.get("errors"):
                raise RuntimeError("GitHub calendar query failed: " + body["errors"][0]["message"])
            data = body["data"]["user"]["contributionsCollection"]["contributionCalendar"]
            days = [d for w in data["weeks"] for d in w["contributionDays"]]
            counts = {date.fromisoformat(d["date"]): d["contributionCount"] for d in days}
            if len(counts) != len(days) or not 360 <= len(counts) <= 373:
                raise ValueError("Unexpected calendar size. Preserving the last good chart.")
            return counts
        except (OSError, ValueError, RuntimeError) as error:
            if attempt == 2:
                raise
            print(f"Calendar temporarily unavailable ({error}). Retrying.")
            time.sleep(5 * (attempt + 1))


def fmt(day):
    return f"{day:%b} {day.day}, {day.year}"


def render(counts):
    dates = sorted(counts)
    if not dates or (dates[-1] - dates[0]).days + 1 != len(dates):
        raise ValueError("Expected consecutive calendar dates")
    if any(type(n) is not int or n < 0 for n in counts.values()):
        raise ValueError("Expected non-negative daily counts")
    start = dates[0] - timedelta(days=(dates[0].weekday() + 1) % 7)
    n_weeks = (dates[-1] - start).days // 7 + 1
    total, peak = sum(counts.values()), max(counts.values())
    active = sum(n > 0 for n in counts.values())
    best = streak = 0
    for day in dates:
        streak = streak + 1 if counts[day] else 0
        best = max(best, streak)
    period = f"{fmt(dates[0])} – {fmt(dates[-1])}"
    summary = f"{total:,} contribution{'s' if total != 1 else ''}"
    subtitle = f"{active} active day{'s' if active != 1 else ''} · Best streak {best}d"
    # Oblique projection. The long axis is weeks, the short axis runs Sun to Sat.
    dx, dy = 908 / n_weeks, -122 / n_weeks
    sx, sy = 13.0, 11.5
    def project(week, weekday):
        return 41 + dx * week + sx * weekday, 285 + dy * week + sy * weekday

    def face(height, top, front, side):
        a, b, c, d = (round(v * .9, 2) for v in (dx, dy, sx, sy))
        return (f'<path fill="{side}" d="M0 0v-{height}l{c} {d}v{height}z"/>'
                f'<path fill="{front}" d="M{c} {d}v-{height}l{a} {b}v{height}z"/>'
                f'<path fill="{top}" stroke="{top}" stroke-width=".35" '
                f'd="M0 -{height}l{a} {b} {c} {d} {-a} {-b}z"/>')

    palette = [
        ("#20443e", "#102925", "#0b1d20"),
        ("#26b575", "#127451", "#0b4b38"),
        ("#26dd88", "#10a466", "#08744e"),
        ("#55f9a1", "#17c775", "#0c8f5c"),
        ("#baffcf", "#40ee97", "#1ab476"),
    ]
    out = [f'''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1080" height="418" viewBox="0 0 1080 418" role="img" aria-labelledby="title desc">
<title id="title">GitHub activity · {summary}</title>
<desc id="desc">{period}. {subtitle}. Each block represents one day. Taller and brighter blocks show more contributions. Peak daily count was {peak}.</desc>
<defs>
 <radialGradient id="bg" cx="78%" cy="55%" r="65%"><stop stop-color="#0b2521"/><stop offset="1" stop-color="#070f12"/></radialGradient>
 <g id="base">{face(5, *palette[0])}</g>
</defs>
<style>
text{{font-family:'SFMono-Regular',Consolas,'Liberation Mono','DejaVu Sans Mono',monospace}}
@media (prefers-reduced-motion: no-preference){{
 .bar{{animation:rise .8s cubic-bezier(.2,.82,.25,1) both}}
 @keyframes rise{{from{{transform:scaleY(.25)}}to{{transform:scaleY(1)}}}}
}}
</style>
<rect x="1" y="1" width="1078" height="416" rx="18" fill="url(#bg)" stroke="#264838" stroke-width="2"/>
<text x="44" y="46" font-size="23" fill="#e3f5eb" font-weight="600"><tspan fill="#54f6a0">~</tspan><tspan fill="#7de3e2">/profile</tspan> $ ./activity.py --3d</text>
<text x="43" y="99" font-size="42" font-weight="bold" fill="#e6fff1"><tspan fill="#5cffab">{total:,}</tspan> {summary.split(' ')[1]}</text>
<text x="46" y="136" font-size="21" fill="#b3cfc4">{subtitle}</text>
<text x="1036" y="378" font-size="19" text-anchor="end" fill="#a7c4ba">{period}</text>''']
    months = []
    # Paint back-to-front, so elevated columns occlude their neighbors correctly.
    for day in dates:
        w, _ = divmod((day - start).days, 7)
        if day.day == 1 and w < n_weeks - 2:
            months.append((w, day.strftime("%b")))
    for w, name in months:
        x, y = project(w + .5, 7)
        out.append(f'<text x="{x:.1f}" y="{y+25:.1f}" fill="#9dbeb2" font-size="17">{name}</text>')
    for r in range(7):
        for w in reversed(range(n_weeks)):
            day = start + timedelta(days=w*7 + r)
            if day not in counts:
                continue
            x, y = project(w, r)
            n = counts[day]
            if n == 0:
                out.append(f'<use xlink:href="#base" x="{x:.1f}" y="{y:.1f}"/>')
                continue
            ratio = math.sqrt(n / peak)
            height = round(12 + 77 * ratio)
            color = min(4, math.ceil(4*ratio))
            block = face(height, *palette[color])
            delay = round(.7*w/n_weeks + r*.035, 2)
            out.append(f'<g transform="translate({x:.1f} {y:.1f})"><title>{fmt(day)} · {n}</title>'
                       f'<g class="bar" style="animation-delay:{delay}s">{block}</g></g>')
    out.append('<text x="778" y="338" font-size="17" fill="#b4cfc5">Less</text>')
    for i, (top, _, _) in enumerate(palette):
        out.append(f'<rect x="{831+30*i}" y="321" width="21" height="19" rx="4" fill="{top}"/>')
    out.append('<text x="987" y="338" font-size="17" fill="#b4cfc5">More</text>')
    out.append('</svg>')
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--3d", action="store_true", help="Render the isometric calendar (default).")
    parser.parse_args()
    content = render(github_calendar())
    ElementTree.fromstring(content)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(content, encoding="utf-8")
