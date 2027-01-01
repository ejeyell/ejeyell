#!/usr/bin/env python3
"""Generate the contribution city and daily squares for the profile README."""
import argparse
import base64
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
QUERY = """query Profile($login: String!, $from: DateTime, $to: DateTime) {
  user(login: $login) {
    createdAt
    contributionsCollection(from: $from, to: $to) {
      contributionYears
      contributionCalendar {
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}"""


def github_calendar(start=None, end=None):
    """Request only aggregate daily counts. No private repository access needed."""
    login = os.environ.get("GITHUB_REPOSITORY_OWNER", "ejeyell")
    variables = {"login": login}
    if start is not None:
        variables.update({"from": f"{start}T00:00:00Z", "to": f"{end}T23:59:59Z"})
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": variables}).encode(),
        headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"],
                 "Content-Type": "application/json", "User-Agent": "profile-calendar"},
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=25) as response:
                body = json.load(response)
            if body.get("errors"):
                raise RuntimeError("GitHub calendar query failed: " + body["errors"][0]["message"])
            user = body["data"]["user"]
            collection = user["contributionsCollection"]
            data = collection["contributionCalendar"]
            days = [d for w in data["weeks"] for d in w["contributionDays"]]
            counts = {date.fromisoformat(d["date"]): d["contributionCount"] for d in days}
            if len(counts) != len(days) or not counts:
                raise ValueError("Unexpected calendar size. Preserving the last good chart.")
            if start is None:
                if not 365 <= len(counts) <= 373:
                    raise ValueError("Incomplete rolling calendar.")
                first = min([int(user["createdAt"][:4]), *collection["contributionYears"]])
                return counts, first
            period = {d: n for d, n in counts.items() if start <= d <= end}
            if len(period) != (end-start).days + 1:
                raise ValueError(f"Incomplete calendar for {start} through {end}.")
            return period
        except (OSError, ValueError, RuntimeError) as error:
            if attempt == 2:
                raise
            print(f"Calendar temporarily unavailable ({error}). Retrying.")
            time.sleep(5 * (attempt + 1))


def calendar_years(rolling, first):
    """Reuse the rolling query where possible and keep requests within 365 days."""
    today = max(rolling)
    years = {}
    for year in range(today.year, first - 1, -1):
        start = date(year, 1, 1)
        end = min(date(year, 12, 31), today)
        if min(rolling) <= start:
            counts = {d: n for d, n in rolling.items() if start <= d <= end}
        elif (end - start).days >= 365:
            mid = date(year, 7, 1)
            counts = github_calendar(start, mid - timedelta(days=1))
            counts.update(github_calendar(mid, end))
        else:
            counts = github_calendar(start, end)
        if len(counts) != (end - start).days + 1 or any(type(n) is not int or n < 0 for n in counts.values()):
            raise ValueError(f"Invalid calendar for {year}.")
        years[year] = counts
    return years


def fmt(day):
    return f"{day:%b} {day.day}, {day.year}"


# GitHub chooses the SVG that matches the viewer's theme. Both have transparent skies.
THEMES = {
    "light": {
        "sky": "#a5a5a5", "type": "#161616", "soft": "#535353", "accent": "#151515",
        "lit": "#ffffff", "moon": "#303030", "road": "#d2d2d2", "front": "#404040",
        "side": "#181818", "rim": "#858585", "star": "#888888",
        "roofs": ["#ededed", "#b6b6b6", "#838383", "#555555", "#151515"],
    },
    "dark": {
        "sky": "#141414", "type": "#f4f4f4", "soft": "#bfbfbf", "accent": "#ffffff",
        "lit": "#ffffff", "moon": "#eeeeee", "road": "#242424", "front": "#414141",
        "side": "#202020", "rim": "#888888", "star": "#c0c0c0",
        "roofs": ["#505050", "#757575", "#a0a0a0", "#c8c8c8", "#ffffff"],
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
        for j, (color, opacity) in enumerate([(theme["lit"], .54), (theme["lit"], .98), (theme["lit"], .82)]):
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
                  f'<circle class="spark" cx="14" cy="-12" r="2" fill="{t["accent"]}"/>')
    return (f'<g transform="translate(0 {-h})">'
            f'<g transform="skewY(9)">{front_wall}</g>'
            f'<g transform="translate(17 2.69) skewY(-31)">{right_wall}</g>'
            f'<path fill="{top}" d="M0 0l9-5.4 17 2.69-9 5.4z"/>'
            f'<path fill="none" stroke="{t["lit"] if lit else t["rim"]}" opacity="{.55 if lit else .21}" '
            f'stroke-width=".65" d="M0 0l17 2.69 9-5.4"/>'
            f'{beacon}</g>')


def render(counts, theme="light"):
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
 <radialGradient id="halo"><stop stop-color="{t['moon']}" stop-opacity=".25"/><stop offset="1" stop-color="{t['moon']}" stop-opacity="0"/></radialGradient>
 <linearGradient id="shade" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#000000" stop-opacity="0"/><stop offset="1" stop-color="#000000" stop-opacity=".26"/></linearGradient>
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
<text x="12" y="38" font-size="26" font-weight="bold"><tspan class="highlight">~/</tspan>contribution-city</text>
<path d="M12 52H1068" stroke="{t['rim']}" opacity=".75"/>
<path d="M12 52H161" stroke="{t['accent']}" stroke-width="2"/>
<text x="12" y="87" font-size="19"><tspan class="highlight">$</tspan> render-city --last 365d <tspan class="muted" opacity=".95"># one building per day</tspan></text>
<g transform="translate(1016 102)">
<circle r="43" fill="url(#halo)"/><path d="M4 -14 A15 15 0 1 0 14 6 A12 12 0 1 1 4 -14" fill="{t['moon']}"/>
</g>
<g text-anchor="end" font-size="18">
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
                   f'fill="{t["star"]}" d="{"".join(stars)}"/>')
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


# The portrait continues from the main image into the left edge of the tab row.
# GitHub renders each link in the row as a normal, keyboard-accessible anchor.
PALETTES = {
    "light": ("#eff5fa", "#101e2c", "#3f5368", "#193b59", "#ffffff", "#c4d4e1",
              ["#d4dfe8", "#8795a2", "#586674", "#263744", "#101820"]),
    "dark": ("#061625", "#f3f9ff", "#b7c9da", "#c7e9ff", "#061625", "#334e65",
             ["#243747", "#72818f", "#a4b0ba", "#d5dce3", "#ffffff"]),
}
FONT = "'SFMono-Regular',Consolas,'Liberation Mono','DejaVu Sans Mono',monospace"


def background(theme, artwork):
    paper = PALETTES[theme][0]
    return f"""<defs>
 <clipPath id="round"><rect width="1080" height="365" rx="17"/></clipPath>
 <linearGradient id="fade">
  <stop offset=".235" stop-color="{paper}" stop-opacity="0"/>
  <stop offset=".305" stop-color="{paper}" stop-opacity=".1"/>
  <stop offset=".373" stop-color="{paper}" stop-opacity=".78"/>
  <stop offset=".40" stop-color="{paper}"/>
 </linearGradient>
</defs>
<g clip-path="url(#round)">
<rect width="1080" height="365" fill="{paper}"/>
<image x="-59" y="-1" width="992" height="418.5" xlink:href="data:image/webp;base64,{artwork}"/>
<rect width="1080" height="365" fill="url(#fade)"/>
</g>"""


def calendar_banner(counts, theme, artwork, year=None):
    """Render the selected calendar above its linked tabs."""
    dates = sorted(counts) if year else sorted(counts)[-365:]
    total = sum(counts[d] for d in (dates if year else dates[-30:]))
    run = longest = 0
    for d in dates:
        run = run + 1 if counts[d] else 0
        longest = max(longest, run)
    streak = longest if year else run
    metric = f"{year} total" if year else "Last 30 days"
    streak_label = "Longest streak" if year else "Current streak"
    interval = f"in {year}" if year else "in the last 30 days"
    peak = max(counts[d] for d in dates)
    offset = (dates[0].weekday() + 1) % 7
    _, ink, sub, _, _, _, shades = PALETTES[theme]
    period = f"{fmt(dates[0])} – {fmt(dates[-1])}" if dates[0] != dates[-1] else fmt(dates[0])
    unit = "contribution" if total == 1 else "contributions"
    days = "day" if streak == 1 else "days"
    out = [f"""<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1080" height="278" viewBox="0 0 1080 278" role="img" aria-labelledby="title desc">
<title id="title">Contribution calendar · {period}</title>
<desc id="desc">{total:,} {unit} {interval}. {streak_label} of {streak} {days}. Each square represents one day, starting Sunday at the top.</desc>
<defs><rect id="tile" width="8.8" height="8.8" rx="1.6"/></defs>
<style>
text{{font-family:{FONT};fill:{ink}}}
.label{{font-size:18px;fill:{sub}}} .caption{{font-size:16px;fill:{sub}}}
.value{{font-size:41px;font-weight:700}} .unit{{font-size:20px;font-weight:500}}
@media(prefers-reduced-motion:no-preference){{
 .active{{animation:appear .48s ease-out backwards}}
 @keyframes appear{{from{{opacity:.45}}to{{opacity:1}}}}
}}
</style>
{background(theme, artwork)}
<g transform="translate(449 0)">
<text y="49" class="label">{metric}</text>
<text y="96" class="value">{total:,}<tspan class="unit" dx="10">{unit}</tspan></text>
<path d="M323 35v63" stroke="{sub}" stroke-opacity=".35"/>
<text x="365" y="49" class="label">{streak_label}</text>
<text x="365" y="96" class="value">{streak}<tspan class="unit" dx="10">{days}</tspan></text>"""]
    last_label = -4
    if year:
        # Reserve future dates with hollow squares that do not count as quiet days.
        last = dates[-1]
        dates.extend(last + timedelta(days=i+1) for i in range((date(year, 12, 31) - last).days))
    for i, day in enumerate(dates):
        week, row = divmod(i + offset, 7)
        x, y = week * 11, 150 + row * 11
        if (day.day == 1 or (i == 0 and day.day <= 5)) and week - last_label >= 4 and week <= 50:
            out.append(f'<text x="{x}" y="137" class="caption">{day:%b}</text>')
            last_label = week
        if day not in counts:
            out.append(f'<use xlink:href="#tile" x="{x}" y="{y}" fill="none" stroke="{shades[0]}" stroke-width="1"/>')
            continue
        n = counts[day]
        level = math.ceil(4 * math.sqrt(n / peak)) if n else 0
        motion = f' class="active" style="animation-delay:{week*13}ms"' if n else ""
        out.append(f'<use xlink:href="#tile" x="{x}" y="{y}" fill="{shades[level]}"{motion}/>')
    out.append(f'<text y="260" class="caption">{period}</text>')
    out.append('<text x="381" y="260" class="caption">Less</text>')
    for i, color in enumerate(shades):
        out.append(f'<rect x="{432+i*19}" y="247" rx="2" width="14" height="14" fill="{color}"/>')
    out.append('<text x="542" y="260" class="caption">More</text></g></svg>')
    return "\n".join(out) + "\n"


def tabs(years):
    """Integer widths fill the remaining 60% on a single line, even on mobile."""
    recent = sorted(years, reverse=True)[:4]
    items = ["recent", *recent]
    year_width = min(14, 42 // len(recent))
    for i, key in enumerate(items):
        width = (56 - year_width * len(recent)) if i == 0 else year_width
        yield key, width, i == len(items)-1


def tab_svg(theme, key, width, last, selected):
    paper, ink, sub, accent, inverse, border, _ = PALETTES[theme]
    label = "365 days" if key == "recent" else key
    w = width * 10.8
    full = w + (43.2 if last else 0)
    fill, stroke, color = (accent, accent, inverse) if selected else (paper, border, ink)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{full:g}" height="87" viewBox="0 0 {full:g} 87">
<title>{label}</title>
<rect x="-18" y="-18" width="{full+18:g}" height="105" rx="{17 if last else 0}" fill="{paper}"/>
<rect x="17" y="11" width="{w-20:g}" height="44" rx="9" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>
<text x="{w/2+7:g}" y="40" text-anchor="middle" font-family="{FONT}" font-size="21" font-weight="600" fill="{color}">{label}</text>
</svg>
"""


def picture(path, width, alt):
    return (f'<picture><source media="(prefers-color-scheme: dark)" srcset="./assets/dark/{path}" />'
            f'<source media="(prefers-color-scheme: light)" srcset="./assets/{path}" />'
            f'<img align="middle" width="{width}%" src="./assets/{path}" alt="{alt}" /></picture>')


def panel(years, active, alt):
    path = "calendar.svg" if active == "recent" else f"years/{active}.svg"
    # GitHub namespaces user-defined anchor names with "user-content-".
    # Keep the target on its own line, clear of the sticky GitHub navigation bar.
    target = f'<p><a name="ej-calendar-{active}"></a><br><br></p>'
    pieces = [picture(path, 100, alt), picture("tabs/portrait.svg", 40, "")]
    for key, width, last in tabs(years):
        suffix = "-selected" if key == active else ""
        name = "Last 365 days" if key == "recent" else str(key)
        tab = picture(f"tabs/{key}{suffix}.svg", width + (4 if last else 0), name)
        pieces.append(f'<a href="#user-content-ej-calendar-{key}">{tab}</a>')
    # Inline image whitespace would cause the final button to wrap.
    return target + '\n<p align="center">' + "".join(pieces) + '</p>'


def year_choices(readme, years):
    """Keep standard disclosure controls available as a fallback for older readers."""
    start, end = "<!-- contribution-years:start -->", "<!-- contribution-years:end -->"
    if readme.count(start) != 1 or readme.count(end) != 1 or readme.index(start) > readme.index(end):
        raise ValueError("Missing or ambiguous year markers in README.md.")
    main = panel(years, "recent", "Daily contributions over the last 365 days, 30-day total and current streak")
    controls = [f"""<details name="ejeyell-calendar" open>
<summary><code>~/calendar</code> · Last 365 days</summary>

{main}

</details>

<details name="ejeyell-calendar">
<summary><code>~/history</code> · Yearly contributions</summary>
"""]
    for year in sorted(years, reverse=True):
        total = sum(years[year].values())
        summary = f"{total:,} contribution{'s' if total != 1 else ''}"
        annual = panel(years, year, f"{year} contribution calendar · {summary} and longest streak")
        controls.append(f"""<details name="ejeyell-year">
<summary><code>{year}</code> · {summary}</summary>

{annual}

</details>""")
    controls.append("</details>")
    return readme.split(start)[0] + start + "\n" + "\n\n".join(controls) + "\n" + end + readme.split(end)[1]


def write_charts(counts, years):
    artwork = base64.b64encode((OUT.parent / "blue.webp").read_bytes()).decode("ascii")
    charts = []
    for theme in ("light", "dark"):
        folder = OUT.parent if theme == "light" else OUT.parent / "dark"
        charts.append((folder / OUT.name, render(counts, theme)))
        charts.append((folder / "calendar.svg", calendar_banner(counts, theme, artwork)))
        portrait = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
                    'width="432" height="87" viewBox="0 278 432 87">' + background(theme, artwork) + '</svg>\n')
        charts.append((folder / "tabs/portrait.svg", portrait))
        for key, width, last in tabs(years):
            for selected in (False, True):
                path = f"tabs/{key}{'-selected' if selected else ''}.svg"
                charts.append((folder / path, tab_svg(theme, key, width, last, selected)))
        for year, days in years.items():
            charts.append((folder / "years" / f"{year}.svg", calendar_banner(days, theme, artwork, year)))
    readme = OUT.parent.parent / "README.md"
    updated = year_choices(readme.read_text(encoding="utf-8"), years)
    for _, content in charts:
        ElementTree.fromstring(content)
    for path, content in charts:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    readme.write_text(updated, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--3d", action="store_true", help="Draw the contribution city (default).")
    parser.parse_args()
    recent, first_year = github_calendar()
    write_charts(recent, calendar_years(recent, first_year))
