#!/usr/bin/env python3
"""Generate a self-contained 3D contribution calendar for the profile README."""
import argparse
import json
import math
import random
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
            if len(counts) != len(days) or not 365 <= len(counts) <= 373:
                raise ValueError("Unexpected calendar size. Preserving the last good chart.")
            return counts
        except (OSError, ValueError, RuntimeError) as error:
            if attempt == 2:
                raise
            print(f"Calendar temporarily unavailable ({error}). Retrying.")
            time.sleep(5 * (attempt + 1))


def fmt(day):
    return f"{day:%b} {day.day}, {day.year}"


# All chart colors live here. Both versions use exactly the same dates and skyline.
THEMES = {
    "green": {
        "sky": "#020a06", "glow": "#062616", "line": "#174029", "type": "#ebfff1",
        "soft": "#a1c5ae", "accent": "#47ef8d", "lit": "#aeffca", "moon": "#edfff4",
        "road": "#071910", "front": "#0b3927", "side": "#061f18", "rim": "#25845b",
        "roofs": ["#113423", "#186744", "#18a765", "#25df81", "#84ffb0"],
    },
    "blue": {
        "sky": "#04050e", "glow": "#0a1329", "line": "#202d44", "type": "#f3f7ff",
        "soft": "#a6afc3", "accent": "#47def3", "lit": "#a7f3ff", "moon": "#f0f4ff",
        "road": "#0b1020", "front": "#112c54", "side": "#0a1732", "rim": "#2a568a",
        "roofs": ["#151e34", "#16366a", "#2452a1", "#377df0", "#42e3ff"],
    },
}


def windows(rng, theme):
    """Small, repeatable patterns keep the SVG light even for a fully lit year."""
    tiles = []
    for k in range(8):
        groups = [[], [], []]
        for row in range(13):
            for col in range(4):
                v = rng.random()
                if v < .68:
                    index = 0 if v < .23 else 1 if v < .53 else 2
                    groups[index].append(f"M{1+4*col} {2+6*row}h2.5v2h-2.5z")
        tiles.append(f'<pattern id="win{k}" width="16" height="78" patternUnits="userSpaceOnUse">')
        for j, (color, opacity) in enumerate([(theme["accent"], .53), (theme["lit"], .98), (theme["moon"], .83)]):
            tiles.append(f'<path d="{"".join(groups[j])}" fill="{color}" opacity="{opacity}"/>')
        tiles.append('</pattern>')
    return "".join(tiles)


def building(h, level, variant, t):
    """A single day. A level of zero has no lit windows."""
    lit = level > 0
    front, side = (t["front"], t["side"]) if lit else (t["road"], t["sky"])
    top = t["roofs"][level]
    front_wall = f'<path fill="{front}" d="M0 0h17v{h}H0z"/>'
    right_wall = f'<path fill="{side}" d="M0 0h9v{h}H0z"/>'
    if lit:
        front_wall += (f'<rect x=".5" y="1" width="16" height="{h-3}" fill="url(#win{variant})"/>'
                       f'<rect width="17" height="{h}" fill="url(#shade)"/>')
        right_wall += (f'<rect x=".5" y="1" width="8" height="{h-3}" opacity=".8" fill="url(#win{(variant+3)%8})"/>'
                       f'<rect width="9" height="{h}" fill="url(#shade)"/>')
    beacon = ""
    if level == 4:
        beacon = (f'<path d="M14 -1v-11" stroke="{t["rim"]}" stroke-width="1.5"/>'
                  f'<circle class="spark" cx="14" cy="-12" r="2" fill="{t["lit"]}"/>')
    return (f'<g transform="translate(0 {-h})">'
            f'<g transform="skewY(9)">{front_wall}</g>'
            f'<g transform="translate(17 2.69) skewY(-31)">{right_wall}</g>'
            f'<path fill="{top}" d="M0 0l9-5.4 17 2.69-9 5.4z"/>'
            f'<path fill="none" stroke="{t["moon"] if lit else t["rim"]}" opacity="{.55 if lit else .21}" '
            f'stroke-width=".65" d="M0 0l17 2.69 9-5.4"/>'
            f'{beacon}</g>')


def render(counts, theme="green"):
    t = THEMES[theme]
    dates = sorted(counts)[-365:]
    if len(dates) != 365 or (dates[-1] - dates[0]).days != 364:
        raise ValueError("Expected 365 consecutive dates. Keeping the previous city.")
    if any(type(counts[d]) is not int or counts[d] < 0 for d in dates):
        raise ValueError("Expected non-negative daily contribution counts")
    total = sum(counts[d] for d in dates)
    active = sum(counts[d] > 0 for d in dates)
    busiest = max(dates, key=counts.get)
    peak = counts[busiest]
    peak_day = f"{busiest:%b} {busiest.day}" if peak else "—"
    summary = f"{total:,} contribution{'s' if total != 1 else ''}"
    days_text = f"{active} active day{'s' if active != 1 else ''}"
    rng = random.Random(73)
    # Rows of 40 plots run from the back left to the front right.
    # A partial final street holds the remaining five days.
    def project(col, row):
        return 193 + 19.3*col - 10.7*row, 251 + 3.06*col + 6.42*row

    out = [f"""<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1080" height="450" viewBox="0 0 1080 450" role="img" aria-labelledby="title desc">
<title id="title">Contribution city · {summary} in the last 365 days</title>
<desc id="desc">{fmt(dates[0])} to {fmt(dates[-1])}. {days_text}. Busiest day {peak_day} with {peak} contributions. Each building is one day. More contributions light up taller buildings.</desc>
<defs>
 <radialGradient id="night" cx="48%" cy="74%" r="58%"><stop stop-color="{t['glow']}"/><stop offset="1" stop-color="{t['sky']}"/></radialGradient>
 <radialGradient id="halo"><stop stop-color="{t['moon']}" stop-opacity=".25"/><stop offset="1" stop-color="{t['moon']}" stop-opacity="0"/></radialGradient>
 <linearGradient id="shade" x1="0" y1="0" x2="0" y2="1"><stop stop-color="{t['road']}" stop-opacity="0"/><stop offset="1" stop-color="{t['road']}" stop-opacity=".26"/></linearGradient>
 <pattern id="grid" width="83" height="72" patternUnits="userSpaceOnUse"><path d="M0 72V0H83" stroke="{t['line']}" stroke-width="1.1" fill="none"/></pattern>
 {windows(rng,t)}
</defs>
<style>
text{{font-family:'SFMono-Regular',Consolas,'Liberation Mono','DejaVu Sans Mono',monospace;fill:{t['type']}}}
.muted{{fill:{t['soft']}}} .highlight{{fill:{t['accent']}}}
@media (prefers-reduced-motion: no-preference){{
 .spark{{animation:twinkle 3.75s ease-in-out infinite alternate}}
 .tower{{animation:rise 1.1s cubic-bezier(.25,.7,.25,1) backwards}}
 .lights{{animation:traffic 11s linear infinite}}
 @keyframes twinkle{{0%,15%{{opacity:.24}}80%,100%{{opacity:.94}}}}
 @keyframes rise{{from{{transform:scaleY(.14)}}to{{transform:scaleY(1)}}}}
 @keyframes traffic{{from{{stroke-dashoffset:0}}to{{stroke-dashoffset:-395}}}}
}}
</style>
<rect x="1" y="1" width="1078" height="448" rx="16" stroke="{t['line']}" stroke-width="2" fill="url(#night)"/>
<rect x="2" y="2" width="1076" height="446" rx="15" fill="url(#grid)" opacity=".23"/>
<text x="25" y="38" font-size="26" font-weight="bold"><tspan class="highlight">~/</tspan>contribution-city</text>
<text x="1054" y="36" text-anchor="end" font-size="16" class="highlight">{"blue version ↗" if theme=="green" else ""}</text>
<path d="M25 52H1055" stroke="{t['rim']}" opacity=".75"/>
<path d="M25 52H161" stroke="{t['accent']}" stroke-width="2"/>
<text x="25" y="87" font-size="18"><tspan class="highlight">$</tspan> render-city --last 365d <tspan class="muted" opacity=".8"># one building per day</tspan></text>
<g transform="translate(1016 102)">
<circle r="43" fill="url(#halo)"/><path d="M4 -14 A15 15 0 1 0 14 6 A12 12 0 1 1 4 -14" fill="{t['moon']}"/>
</g>
<g text-anchor="end" font-size="17">
<text x="1052" y="155" class="muted"><tspan class="highlight" font-weight="bold">{total:,}</tspan> contribution{'s' if total != 1 else ''} · last 365 days</text>
<text x="1052" y="180" class="muted">busiest day <tspan fill="{t['type']}" font-weight="bold">{peak_day}</tspan> · {peak:,}</text>
<text x="1052" y="205" class="muted">{days_text}</text>
</g>"""]
    for group in range(5):
        stars = []
        for _ in range(36):
            x, y = rng.randint(42, 1050), rng.randint(64, 280)
            if (x < 595 and y < 110) or (x > 678 and 135 < y < 230) or (x > 968 and y < 147):
                continue
            size = rng.choice([1, 1.25, 1.5, 2])
            stars.append(f'M{x} {y}h{size}v{size}h-{size}z')
        out.append(f'<path class="spark" style="animation-delay:-{group*1.34}s" opacity=".{group+3}" '
                   f'fill="{t["lit"]}" d="{"".join(stars)}"/>')
    # Predefine the low, unlit roofs so inactive plots use very little space.
    out.append("<defs>")
    for k, height in enumerate((2, 3, 5, 7, 12, 17)):
        out.append(f'<g id="low{k}" opacity="{.52+.058*k}">{building(height,0,k,t)}</g>')
    out.append("</defs>")
    out.append(f'<path fill="{t["road"]}" d="M203 239l778 123-109 69L94 308z"/>')
    out.append(f'<path d="M102 307l767 121" stroke="{t["rim"]}" opacity=".75" fill="none"/>')
    out.append(f'<path class="lights" d="M105 307l764 121" stroke="{t["lit"]}" stroke-dasharray="4 3 2 204 4 2 2 174" stroke-width="1.7" fill="none"/>')
    # Fine street edges divide the neighborhoods. Small lights travel on the avenue.
    for row in (3, 6, 9):
        x, y = project(0, row)
        out.append(f'<path d="M{x:.1f} {y-5:.1f}l765 121" fill="none" stroke="{t["rim"]}" opacity=".42"/>')
    for index, day in enumerate(dates):
        row, col = divmod(index, 40)
        x, y = project(col, row)
        n = counts[day]
        seed = day.toordinal()
        if not n:
            k = rng.choices(range(6), weights=(5,4,3,2,2,1))[0]
            out.append(f'<use xlink:href="#low{k}" x="{x:.1f}" y="{y:.1f}"/>')
            if k >= 3:
                out.append(f'<path d="M{x+1:.1f} {y:.1f}l2 .32" opacity=".54" stroke="{t["rim"]}" stroke-width="1.3"/>')
            continue
        ratio = math.sqrt(n / peak)
        height = round(34 + 110*ratio**.81)
        level = min(4, math.ceil(ratio**.69 * 4))
        face = building(height, level, seed%8, t)
        delay = round(col*.015 + row*.03, 2)
        out.append(f'<g transform="translate({x:.1f} {y:.1f})"><title>{fmt(day)} · {n}</title>'
                   f'<g class="tower" style="animation-delay:{delay}s">{face}</g></g>')
    out.append('<text x="25" y="427" class="muted" font-size="15">quiet</text>')
    for i, color in enumerate(t["roofs"]):
        out.append(f'<rect x="{84+i*17}" y="414" width="14" height="13" fill="{color}" rx="1.5"/>')
    out.append('<text x="180" y="427" class="muted" font-size="15">skyscraper</text>')
    out.append('</svg>')
    return "\n".join(out) + "\n"


def write_cities(counts):
    charts = [(OUT, render(counts)), (OUT.with_name("city-blue.svg"), render(counts, "blue"))]
    for _, content in charts:
        ElementTree.fromstring(content)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    for path, content in charts:
        path.write_text(content, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--3d", action="store_true", help="Draw the contribution city (default).")
    parser.parse_args()
    write_cities(github_calendar())
