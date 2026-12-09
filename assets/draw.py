"""Draws the lean-agent README graphics, light (paper and ink) and dark (night sky).

Run from the repository root: python -I assets/draw.py assets
"""
import random
import sys
from pathlib import Path

SANS = "'Segoe UI',system-ui,-apple-system,Helvetica,Arial,sans-serif"
MONO = "'JetBrains Mono','Cascadia Code',Consolas,'SF Mono',Menlo,monospace"
SERIF_JP = "'Yu Mincho','Hiragino Mincho ProN','Noto Serif JP',serif"

THEMES = {
    "light": dict(
        bg="#f4e9d8", panel="#fdf8f0", ink="#24344f", ink2="#2b4a78", muted="#6f6553",
        line="#d8c7a9", accent="#e5533f", without="#2b4a78", with_="#e5533f",
        prompt="#e5533f", term_bg="#fdf8f0", term_bar="#efe2cc", term_text="#24344f",
        term_dim="#8a7d66", hi="#e5533f", hanko="#e5533f", hanko_text="#fdf8f0",
    ),
    "dark": dict(
        bg="#0b0924", panel="#100c28", ink="#f6efdc", ink2="#c9b8ff", muted="#9d95c4",
        line="#2c2360", accent="#5fe1d2", without="#8c7fd9", with_="#5fe1d2",
        prompt="#5fe1d2", term_bg="#07061a", term_bar="#1d1340", term_text="#f6efdc",
        term_dim="#7d75a8", hi="#ffd98a", hanko="#e5533f", hanko_text="#f6efdc",
    ),
}


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def defs(t, mode, w, h, extra=""):
    """Shared defs: rough edge filter, paper grain (light) or gradient (dark)."""
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">',
        "<defs>",
        '<filter id="rough" x="-3%" y="-10%" width="106%" height="120%">'
        '<feTurbulence type="fractalNoise" baseFrequency="0.035" numOctaves="2" seed="7" result="n"/>'
        '<feDisplacementMap in="SourceGraphic" in2="n" scale="3.2" xChannelSelector="R" yChannelSelector="G"/>'
        "</filter>",
        '<filter id="soft" x="-5%" y="-20%" width="110%" height="140%">'
        '<feTurbulence type="fractalNoise" baseFrequency="0.05" numOctaves="1" seed="3" result="n"/>'
        '<feDisplacementMap in="SourceGraphic" in2="n" scale="1.6" xChannelSelector="R" yChannelSelector="G"/>'
        "</filter>",
    ]
    if mode == "light":
        out.append(
            '<filter id="grain" x="0" y="0" width="100%" height="100%">'
            '<feTurbulence type="fractalNoise" baseFrequency="0.7" numOctaves="2" seed="11"/>'
            '<feColorMatrix values="0 0 0 0 0.35 0 0 0 0 0.27 0 0 0 0 0.18 0 0 0 0.09 0"/>'
            "</filter>"
        )
    else:
        out.append(
            '<linearGradient id="sky" x1="0" y1="0" x2="1" y2="1">'
            f'<stop offset="0" stop-color="#0b0924"/><stop offset="1" stop-color="#1d1340"/>'
            "</linearGradient>"
        )
    out.append(extra)
    out.append("</defs>")
    out.append(
        f"<style>text{{font-family:{SANS}}}.m{{font-family:{MONO};white-space:pre}}.j{{font-family:{SERIF_JP}}}</style>"
    )
    out.append(f'<clipPath id="card"><rect width="{w}" height="{h}" rx="18"/></clipPath>')
    out.append('<g clip-path="url(#card)">')
    if mode == "light":
        out.append(f'<rect width="{w}" height="{h}" fill="{t["bg"]}"/>')
        out.append(f'<rect width="{w}" height="{h}" filter="url(#grain)"/>')
    else:
        out.append(f'<rect width="{w}" height="{h}" fill="url(#sky)"/>')
    return out


def stars(rng, w, h, n, avoid=None):
    out = []
    for _ in range(n):
        x, y = rng.uniform(0, w), rng.uniform(0, h)
        if avoid and avoid[0] < x < avoid[2] and avoid[1] < y < avoid[3]:
            continue
        r = rng.choice((0.6, 0.8, 1.0, 1.3))
        o = rng.choice((0.25, 0.4, 0.6, 0.85))
        out.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r}" opacity="{o}"/>')
    return '<g fill="#f6efdc">' + "".join(out) + "</g>"


def close(out):
    out.append("</g></svg>")
    return "\n".join(out) + "\n"


def hanko(t, x, y, s):
    return (
        f'<g filter="url(#soft)"><rect x="{x}" y="{y}" width="{s}" height="{s}" rx="5" fill="{t["hanko"]}"/></g>'
        f'<text class="j" x="{x + s / 2}" y="{y + s * 0.74}" font-size="{s * 0.66:.0f}" '
        f'text-anchor="middle" fill="{t["hanko_text"]}" font-weight="700">軽</text>'
    )


# ---------------------------------------------------------------- banner
def banner(mode):
    t = THEMES[mode]
    w, h = 1200, 300
    rng = random.Random(3)
    out = defs(t, mode, w, h, '<clipPath id="above"><rect x="0" y="0" width="1200" height="200"/></clipPath>')
    if mode == "dark":
        out.append(stars(rng, w, h, 70, avoid=(30, 40, 680, 280)))

    # the sun sets (light) or the moon is up (dark) behind the flat line
    if mode == "light":
        out.append(
            '<clipPath id="sun"><circle cx="985" cy="200" r="58"/></clipPath>'
            '<g filter="url(#soft)" clip-path="url(#above)">'
            f'<circle cx="985" cy="200" r="58" fill="{t["accent"]}"/>'
            f'<g clip-path="url(#sun)" fill="{t["bg"]}"><rect x="920" y="164" width="130" height="6"/>'
            '<rect x="920" y="178" width="130" height="4.5"/><rect x="920" y="190" width="130" height="3"/></g>'
            "</g>"
            # three birds, as on the Ko-fi banner
            f'<g fill="none" stroke="{t["ink"]}" stroke-width="2" stroke-linecap="round">'
            '<path d="M850 74 q7 -7 14 0 q7 -7 14 0"/><path d="M886 58 q6 -6 12 0 q6 -6 12 0"/>'
            '<path d="M900 86 q5 -5 10 0 q5 -5 10 0"/></g>'
        )
    else:
        out.append(
            '<radialGradient id="glow"><stop offset="0" stop-color="#f6efdc" stop-opacity=".22"/>'
            '<stop offset="1" stop-color="#f6efdc" stop-opacity="0"/></radialGradient>'
            '<circle cx="1010" cy="112" r="90" fill="url(#glow)"/>'
            '<mask id="cres"><rect width="1200" height="300" fill="#fff"/>'
            '<circle cx="1026" cy="100" r="34" fill="#000"/></mask>'
            '<circle cx="1010" cy="112" r="36" fill="#f6efdc" mask="url(#cres)"/>'
        )

    # CPU trace: busy spikes while working, then flat while idle
    pts = []
    x = 700.0
    while x < 870:
        amp = rng.uniform(26, 74) if rng.random() < 0.65 else rng.uniform(8, 20)
        pts.append((x, 200))
        pts.append((x + 5, 200 - amp))
        pts.append((x + 10, 200))
        x += rng.uniform(13, 19)
    for i, k in enumerate((0.45, 0.25, 0.12, 0.05)):
        pts.append((x, 200))
        pts.append((x + 5, 200 - 50 * k))
        pts.append((x + 10, 200))
        x += 18 + i * 5
    pts.append((x, 200))
    pts.append((1100, 200))
    d = "M" + " L".join(f"{px:.1f} {py:.1f}" for px, py in pts)
    out.append(
        f'<g filter="url(#soft)"><path d="{d}" fill="none" stroke="{t["ink2"]}" stroke-width="2.6" '
        'stroke-linejoin="round" stroke-linecap="round"/></g>'
    )
    out.append(
        f'<text class="m" x="700" y="232" font-size="14" fill="{t["muted"]}">while working</text>'
        f'<text class="m" x="1100" y="232" font-size="14" text-anchor="end" fill="{t["accent"]}">idle: 0 cycles/s</text>'
    )
    # z z z rising from the flat line
    for i, (zx, zy, zs) in enumerate(((1062, 180, 13), (1076, 162, 16), (1092, 140, 19))):
        out.append(
            f'<text x="{zx}" y="{zy}" font-size="{zs}" font-style="italic" fill="{t["ink2"]}" '
            f'opacity="{0.5 + i * 0.2:.1f}">z</text>'
        )

    # words
    out.append(
        f'<text class="m" x="64" y="84" font-size="15" letter-spacing="3" fill="{t["accent"]}">AGENT SKILL</text>'
        f'<text x="60" y="158" font-size="84" font-weight="800" letter-spacing="-2" fill="{t["ink"]}">lean-agent</text>'
        f'<text x="64" y="200" font-size="22" fill="{t["ink"]}" opacity=".88">Your coding agent builds software that needs little RAM,</text>'
        f'<text x="64" y="230" font-size="22" fill="{t["ink"]}" opacity=".88">sleeps at zero CPU when idle, and proves it with numbers.</text>'
    )
    out.append(hanko(t, 1124, 228, 46))
    return close(out)


# ---------------------------------------------------------------- comparison
ROWS = [
    ("Memory while idle", "private bytes", 15.5, 0.9, "15.5 MB", "0.9 MB", "17×", "less"),
    ("Peak memory", "while reading a 280 MB log", 27.6, 0.9, "27.6 MB", "0.9 MB", "31×", "less"),
    ("CPU while idle", "cycles per second", 5156190, 0, "5,156,190", "0", "0", "asleep"),
]


def compare(mode):
    t = THEMES[mode]
    w, h = 1200, 460
    hatch = (
        f'<pattern id="hatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
        f'<rect width="7" height="7" fill="{t["bg"] if mode == "light" else "#141033"}"/>'
        f'<line x1="0" y1="0" x2="0" y2="7" stroke="{t["without"]}" stroke-width="3"/></pattern>'
    )
    out = defs(t, mode, w, h, hatch)
    if mode == "dark":
        out.append(stars(random.Random(5), w, h, 40, avoid=(30, 30, 1170, 420)))

    out.append(
        f'<text x="48" y="64" font-size="26" font-weight="700" fill="{t["ink"]}">Same task, same model. Only the skill differs.</text>'
        f'<text x="48" y="94" font-size="16" fill="{t["muted"]}">A log watcher with a small HTTP API, built twice by the same agent, measured by the same harness.</text>'
    )
    # legend
    lx = 48
    out.append(
        f'<g filter="url(#soft)"><rect x="{lx}" y="118" width="26" height="14" fill="url(#hatch)" '
        f'stroke="{t["without"]}" stroke-width="1.6"/>'
        f'<rect x="{lx + 270}" y="118" width="26" height="14" fill="{t["with_"]}"/></g>'
        f'<text x="{lx + 36}" y="131" font-size="15" fill="{t["ink"]}">without the skill: Python</text>'
        f'<text x="{lx + 306}" y="131" font-size="15" fill="{t["ink"]}" font-weight="700">with the skill: Rust</text>'
    )
    bx, bw = 340, 600
    for i, (label, sub, a, b, av, bv, ratio, word) in enumerate(ROWS):
        y = 164 + i * 84
        out.append(f'<line x1="48" y1="{y - 8}" x2="1152" y2="{y - 8}" stroke="{t["line"]}" stroke-width="1"/>')
        out.append(
            f'<text x="48" y="{y + 30}" font-size="19" font-weight="700" fill="{t["ink"]}">{label}</text>'
            f'<text class="m" x="48" y="{y + 54}" font-size="13" fill="{t["muted"]}">{esc(sub)}</text>'
        )
        wa = bw
        wb = bw * b / a
        out.append(
            f'<g filter="url(#soft)"><rect x="{bx}" y="{y + 10}" width="{wa}" height="24" fill="url(#hatch)" '
            f'stroke="{t["without"]}" stroke-width="1.8"/>'
        )
        if wb > 0:
            out.append(f'<rect x="{bx}" y="{y + 42}" width="{max(wb, 6):.1f}" height="24" fill="{t["with_"]}"/></g>')
            vx = bx + max(wb, 6) + 12
        else:
            out.append(
                f'<circle cx="{bx + 6}" cy="{y + 54}" r="6" fill="none" stroke="{t["with_"]}" stroke-width="2.4"/></g>'
            )
            vx = bx + 22
        out.append(
            f'<text class="m" x="{bx + wa + 12}" y="{y + 28}" font-size="15" fill="{t["ink"]}">{av}</text>'
            f'<text class="m" x="{vx:.1f}" y="{y + 60}" font-size="15" font-weight="700" fill="{t["with_"] if mode == "dark" else t["ink"]}">{bv}</text>'
        )
        if ratio == "0":
            out.append(
                f'<text x="1152" y="{y + 46}" font-size="28" font-weight="800" text-anchor="end" fill="{t["accent"]}">{word}</text>'
            )
        else:
            out.append(
                f'<text x="1152" y="{y + 44}" font-size="30" font-weight="800" text-anchor="end" fill="{t["accent"]}">{ratio}</text>'
                f'<text x="1152" y="{y + 64}" font-size="14" text-anchor="end" fill="{t["muted"]}">{word}</text>'
            )
    out.append(
        f'<text class="m" x="48" y="{h - 24}" font-size="13" fill="{t["muted"]}">'
        "Median of 3 runs, Windows 11, 16 cores. Every run is in bench/results.jsonl.</text>"
    )
    return close(out)


# ---------------------------------------------------------------- loop
STEPS = [
    ("Choose", "the stack by idle cost"),
    ("Build", "events, streams, bounds"),
    ("Release", "LTO, strip, no debug"),
    ("Measure", "measure.ps1 / .sh"),
    ("Report", "measured numbers only"),
]


def enso(cx, cy, r, color, rng):
    """An open brush circle: two arcs, slightly off, leaving a gap at the top right."""
    import math

    start = math.radians(-60 + rng.uniform(-8, 8))
    end = start + math.radians(330)
    pts = []
    n = 40
    for k in range(n + 1):
        a = start + (end - start) * k / n
        rr = r + math.sin(k * 0.7) * 1.4
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts)
    return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="5" stroke-linecap="round"/>'


def loop(mode):
    t = THEMES[mode]
    w, h = 1200, 280
    rng = random.Random(9)
    marker = (
        f'<marker id="arr" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="9" markerHeight="9" orient="auto">'
        f'<path d="M1 1 L8 5 L1 9" fill="none" stroke="{t["ink2"]}" stroke-width="1.8" stroke-linecap="round"/></marker>'
        f'<marker id="arrb" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="9" markerHeight="9" orient="auto">'
        f'<path d="M1 1 L8 5 L1 9" fill="none" stroke="{t["accent"]}" stroke-width="1.8" stroke-linecap="round"/></marker>'
    )
    out = defs(t, mode, w, h, marker)
    if mode == "dark":
        out.append(stars(rng, w, h, 45, avoid=(40, 40, 1160, 270)))
    xs = [140, 370, 600, 830, 1060]
    cy, r = 152, 42
    g = ['<g filter="url(#rough)">']
    for i, x in enumerate(xs):
        if mode == "light":
            g.append(f'<circle cx="{x}" cy="{cy}" r="{r - 6}" fill="{t["panel"]}"/>')
        g.append(enso(x, cy, r, t["accent"] if i == 3 else t["ink2"], rng))
        if i < 4:
            x1, x2 = x + r + 14, xs[i + 1] - r - 16
            g.append(
                f'<path d="M{x1} {cy} Q{(x1 + x2) / 2} {cy - 7} {x2} {cy}" fill="none" stroke="{t["ink2"]}" '
                'stroke-width="2.4" stroke-linecap="round" marker-end="url(#arr)"/>'
            )
    # back arrow: report -> build
    g.append(
        f'<path d="M{xs[4] - 18} {cy - r - 6} Q{(xs[1] + xs[4]) / 2} 4 {xs[1] + 18} {cy - r - 8}" fill="none" '
        f'stroke="{t["accent"]}" stroke-width="2.2" stroke-dasharray="7 6" stroke-linecap="round" marker-end="url(#arrb)"/>'
    )
    g.append("</g>")
    out.extend(g)
    out.append(
        f'<text class="m" x="{(xs[1] + xs[4]) / 2}" y="44" font-size="14" text-anchor="middle" '
        f'fill="{t["accent"]}">over budget? fix it and measure again</text>'
    )
    for i, (x, (name, sub)) in enumerate(zip(xs, STEPS)):
        out.append(
            f'<text x="{x}" y="{cy + 11}" font-size="30" font-weight="800" text-anchor="middle" fill="{t["ink"]}">{i + 1}</text>'
            f'<text x="{x}" y="{cy + r + 38}" font-size="19" font-weight="700" text-anchor="middle" fill="{t["ink"]}">{name}</text>'
            f'<text class="m" x="{x}" y="{cy + r + 60}" font-size="13" text-anchor="middle" fill="{t["muted"]}">{esc(sub)}</text>'
        )
    return close(out)


# ---------------------------------------------------------------- terminal
def terminal(mode):
    t = THEMES[mode]
    w, h = 1200, 490
    anim = (
        "<style>"
        ".ty{clip-path:inset(0 100% 0 0);animation:ty 1.8s steps(39,end) .6s forwards}"
        "@keyframes ty{to{clip-path:inset(0 0 0 0)}}"
        ".cu{opacity:0;animation:bl 1s step-end 2.4s 5}"
        "@keyframes bl{0%{opacity:1}50%{opacity:0}}"
        ".in{opacity:0;animation:in .4s ease-out forwards}"
        "@keyframes in{to{opacity:1}}"
        "@media (prefers-reduced-motion:reduce){.ty,.cu,.in{animation:none;clip-path:none;opacity:1}.cu{opacity:0}}"
        "</style>"
    )
    out = defs(t, mode, w, h, "")
    out.insert(out.index("</defs>") + 1, anim)
    if mode == "dark":
        out.append(stars(random.Random(13), w, h, 30, avoid=(20, 20, 1180, 450)))
    x0, y0, ww, hh = 36, 30, 1124, 424
    if mode == "light":
        out.append(f'<g filter="url(#rough)"><rect x="{x0 + 10}" y="{y0 + 10}" width="{ww}" height="{hh}" rx="12" fill="{t["ink2"]}"/></g>')
    out.append(
        f'<g filter="url(#rough)"><rect x="{x0}" y="{y0}" width="{ww}" height="{hh}" rx="12" fill="{t["term_bg"]}" '
        f'stroke="{t["ink2"] if mode == "light" else t["line"]}" stroke-width="2.4"/></g>'
        f'<path d="M{x0 + 1.2} {y0 + 42} V{y0 + 12} Q{x0 + 1.2} {y0 + 1.2} {x0 + 12} {y0 + 1.2} H{x0 + ww - 12} '
        f'Q{x0 + ww - 1.2} {y0 + 1.2} {x0 + ww - 1.2} {y0 + 12} V{y0 + 42} Z" fill="{t["term_bar"]}"/>'
    )
    for k, c in enumerate(("#e5533f", "#ffd98a", "#5fe1d2")):
        out.append(f'<circle cx="{x0 + 24 + k * 20}" cy="{y0 + 21}" r="6" fill="{c}"/>')
    out.append(
        f'<text class="m" x="{x0 + ww / 2}" y="{y0 + 26}" font-size="13" text-anchor="middle" fill="{t["term_dim"]}">your terminal</text>'
    )
    lx, ly, step = x0 + 28, y0 + 82, 26
    txt, dim, pr, hi = t["term_text"], t["term_dim"], t["prompt"], t["hi"]

    def line(i, body, cls="", delay=None):
        style = f' style="animation-delay:{delay}s"' if delay is not None else ""
        return f'<text class="m {cls}" x="{lx}" y="{ly + i * step}" font-size="17" fill="{txt}"{style}>{body}</text>'

    cmd = "npx skills add SenseiIssei/lean-agent"
    out.append(f'<text class="m" x="{lx}" y="{ly}" font-size="17" fill="{pr}">$</text>')
    out.append(f'<text class="m ty" x="{lx + 22}" y="{ly}" font-size="17" fill="{txt}" font-weight="700">{cmd}</text>')
    cur_x = lx + 22 + len(cmd) * 10.2 + 4
    out.append(f'<rect class="cu" x="{cur_x:.0f}" y="{ly - 15}" width="10" height="20" fill="{pr}"/>')
    d = 2.6
    out.append(line(1, f'<tspan fill="{dim}"># pick your agents. Then ask for a program as you always do.</tspan>', "in", d))
    out.append(line(3, f'<tspan fill="{dim}"># after the release build, the agent measures its own work:</tspan>', "in", d + 0.5))
    out.append(
        line(4, f'<tspan fill="{pr}">$</tspan> measure.ps1 -Idle 10 -- target\\release\\errwatch.exe logs', "in", d + 0.9)
    )
    rows = [
        "lean-agent measure (idle, Windows, 16 cores)",
        "  idle window      10 s",
        f'  private bytes    <tspan fill="{hi}" font-weight="700">0.9 MB</tspan> (max 0.9 MB during window)',
        "  working set      5.1 MB",
        "  cpu              0 % of one core",
        f'  cpu cycles       <tspan fill="{hi}" font-weight="700">0 per second</tspan> (near 0 = really asleep)',
        "  processes        1",
        "  peak private     0.9 MB since start",
    ]
    for k, body in enumerate(rows):
        out.append(line(5 + k, body, "in", round(d + 1.6 + k * 0.12, 2)))
    return close(out)


def main():
    dest = Path(sys.argv[1])
    dest.mkdir(parents=True, exist_ok=True)
    for name, fn in (("banner", banner), ("compare", compare), ("loop", loop), ("terminal", terminal)):
        for mode in ("light", "dark"):
            p = dest / f"{name}-{mode}.svg"
            p.write_text(fn(mode), encoding="utf-8", newline="\n")
            print(f"{p.name:22} {p.stat().st_size:6} bytes")


main()
