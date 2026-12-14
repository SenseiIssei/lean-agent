"""Draws the README pictures in assets/, light and dark, in the riso style of fude.

Text is set in Klee One and Zen Maru Gothic and stored as outlines, because GitHub
shows SVGs as images and those load no web fonts. Each glyph is stored once and
reused, so the files stay small. The fonts are not in this repository; get them from
github.com/google/fonts (OFL) and pass their folder:

    python -I assets/draw.py assets path/to/fonts
    (needs fontTools; the folder holds KleeOne-Regular.ttf, KleeOne-SemiBold.ttf,
     ZenMaruGothic-Bold.ttf)
"""
import math
import random
import sys
from pathlib import Path

from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont

Q = 4  # glyph outlines are stored on a grid of 4 font units (0.1 px at 25 px)
MONO = "'JetBrains Mono','Cascadia Code',Consolas,'SF Mono',Menlo,monospace"

# Two inks and paper. The dark version turns the paper into night blue.
THEMES = {
    "light": dict(bg="#f4e9d8", ink="#24344f", blue="#2b4a78", red="#e5533f", snow="#fdf8f0",
                  soft="#646c79", term="#fdf8f0",
                  grain="0 0 0 0 0.35 0 0 0 0 0.27 0 0 0 0 0.18 0 0 0 0.10 0"),
    "dark": dict(bg="#100c28", ink="#f6efdc", blue="#5d82bd", red="#e5533f", snow="#f6efdc",
                 soft="#afa9a4", term="#0a0720",
                 grain="0 0 0 0 0.96 0 0 0 0 0.91 0 0 0 0 0.85 0 0 0 0.07 0"),
}


# ------------------------------------------------------------------ type as outlines
class RelPen(BasePen):
    """Writes a glyph as a compact relative SVG path in whole font units."""

    def __init__(self, glyphset):
        super().__init__(glyphset)
        self.d, self.cur, self.start = [], (0, 0), (0, 0)

    def _rel(self, *pts):
        out, (cx, cy) = [], self.cur
        for x, y in pts:
            x, y = round(x / Q), round(y / Q)
            out.append(f"{x - cx} {y - cy}")
        return out, (round(pts[-1][0] / Q), round(pts[-1][1] / Q))

    def _moveTo(self, p):
        s, self.cur = self._rel(p)
        self.start = self.cur
        self.d.append("m" + s[0])

    def _lineTo(self, p):
        s, self.cur = self._rel(p)
        self.d.append("l" + s[0])

    def _qCurveToOne(self, p1, p2):
        s, end = self._rel(p1, p2)
        self.d.append("q" + " ".join(s))
        self.cur = end

    def _curveToOne(self, p1, p2, p3):
        s, end = self._rel(p1, p2, p3)
        self.d.append("c" + " ".join(s))
        self.cur = end

    def _closePath(self):
        self.d.append("z")
        self.cur = self.start

    def path(self):
        return "".join(self.d).replace(" -", "-")


class Face:
    def __init__(self, path, tag):
        self.f = TTFont(path, lazy=True)
        self.gs = self.f.getGlyphSet()
        self.cmap = self.f.getBestCmap()
        self.hmtx = self.f["hmtx"]
        self.tag = tag


class Typesetter:
    """Keeps the glyphs one picture uses and emits text as <use> runs."""

    def __init__(self, faces):
        self.faces = faces
        self.ids = {}
        self.defs = []

    def _glyph(self, face, ch):
        key = (face.tag, ch)
        if key not in self.ids:
            name = face.cmap[ord(ch)]
            gid = f"{face.tag}{len(self.ids):x}"
            pen = RelPen(face.gs)
            face.gs[name].draw(pen)
            d = pen.path()
            self.ids[key] = gid if d else None
            if d:
                self.defs.append(f'<path id="{gid}" d="{d}"/>')
        return self.ids[key]

    def width(self, face, s, size, spacing=0.0):
        units = sum(face.hmtx[face.cmap[ord(c)]][0] for c in s)
        return units * size / 1000 + spacing * size * (len(s) - 1)

    def text(self, s, x, y, size, fill, face="k", anchor="start", spacing=0.0, extra=""):
        f = self.faces[face]
        w = self.width(f, s, size, spacing)
        if anchor == "middle":
            x -= w / 2
        elif anchor == "end":
            x -= w
        k = size * Q / 1000
        out, ux = [], 0.0
        for c in s:
            gid = self._glyph(f, c)
            if gid:
                out.append(f'<use href="#{gid}" x="{ux / Q:.0f}"/>')
            ux += f.hmtx[f.cmap[ord(c)]][0] + spacing * 1000
        return (f'<g fill="{fill}" transform="translate({x:.1f} {y:.1f}) scale({k:.4f} -{k:.4f})"{extra}>'
                + "".join(out) + "</g>")


# ------------------------------------------------------------------ shared pieces
def defs(t):
    return f"""<filter id="rough" x="-5%" y="-5%" width="110%" height="110%">
<feTurbulence type="fractalNoise" baseFrequency="0.03" numOctaves="2" seed="7" result="w"/>
<feDisplacementMap in="SourceGraphic" in2="w" scale="5" xChannelSelector="R" yChannelSelector="G" result="d"/>
<feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="1" seed="2" result="g"/>
<feColorMatrix in="g" values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 -1.5 1.72" result="gm"/>
<feComposite in="d" in2="gm" operator="in"/></filter>
<filter id="wobble" x="-5%" y="-5%" width="110%" height="110%">
<feTurbulence type="fractalNoise" baseFrequency="0.03" numOctaves="2" seed="4" result="w"/>
<feDisplacementMap in="SourceGraphic" in2="w" scale="3" xChannelSelector="R" yChannelSelector="G"/></filter>
<filter id="paper" x="0" y="0" width="100%" height="100%">
<feTurbulence type="fractalNoise" baseFrequency="0.65" numOctaves="3" seed="11"/>
<feColorMatrix values="{t['grain']}"/></filter>
<pattern id="dotsB" width="8" height="8" patternUnits="userSpaceOnUse">
<circle cx="4" cy="4" r="1.6" fill="{t['blue']}"/></pattern>"""


def page(t, ts, w, h, body, card=True, style=""):
    frame = ""
    if card:
        frame = (f'<g filter="url(#wobble)"><rect x="16" y="16" width="{w - 32}" height="{h - 32}" rx="14" '
                 f'fill="none" stroke="{t["ink"]}" stroke-width="3"/></g>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
            f"<defs>{defs(t)}{''.join(ts.defs)}</defs>{style}"
            f'<rect width="{w}" height="{h}" fill="{t["bg"]}"/>'
            f'<rect width="{w}" height="{h}" filter="url(#paper)"/>'
            f"{body}{frame}</svg>\n")


def heading(t, ts, kicker, title, x=74):
    return (ts.text(kicker, x, 80, 16, t["red"], face="z", spacing=0.16)
            + ts.text(title, x - 2, 134, 42, t["ink"]))


def waves(t, w, top):
    def band(y, amp, period, offset=0.0):
        d = [f"M0 {y}"]
        x = -offset
        while x < w + period:
            d.append(f"Q{x + period / 4:.1f} {y - amp} {x + period / 2:.1f} {y} T{x + period:.1f} {y}")
            x += period
        return " ".join(d)

    blue = band(top, 8, 100) + f" L{w + 100} 400 L0 400 Z"
    red = band(top + 24, 7, 170, 40) + f" L{w + 170} 400 L0 400 Z"
    dash_color = t["snow"] if t["bg"] == "#f4e9d8" else t["bg"]
    dashes = "".join(f'<path d="M{x} {top + 42} q32 -12 64 0"/>' for x in range(18, w, 100))
    return (f'<g filter="url(#rough)"><path fill="{t["blue"]}" d="{blue}"/></g>'
            f'<g filter="url(#rough)"><path fill="{t["red"]}" d="{red}"/></g>'
            f'<g filter="url(#wobble)" fill="none" stroke="{dash_color}" stroke-width="4" '
            f'stroke-linecap="round">{dashes}</g>')


def hanko(t, ts, x, y, s):
    return (f'<g filter="url(#rough)"><rect x="{x}" y="{y}" width="{s}" height="{s}" rx="6" fill="{t["red"]}"/></g>'
            f'<g filter="url(#wobble)"><rect x="{x + 6}" y="{y + 6}" width="{s - 12}" height="{s - 12}" rx="3" '
            f'fill="none" stroke="{t["snow"]}" stroke-width="2"/></g>'
            + ts.text("軽", x + s / 2, y + s * 0.76, s * 0.62, t["snow"], face="b", anchor="middle"))


# ------------------------------------------------------------------ banner
def banner(t, ts):
    w, h = 1280, 320
    rng = random.Random(3)
    b = []
    b.append(ts.text("A SKILL FOR CODING AGENTS", 74, 84, 16, t["red"], face="z", spacing=0.16))
    b.append(ts.text("lean-agent", 66, 196, 100, t["ink"], face="b"))
    tw = ts.width(ts.faces["b"], "lean-agent", 100)
    b.append(hanko(t, ts, round(66 + tw + 28), 122, 66))
    b.append(ts.text("Your coding agent builds it lean, then measures it.", 74, 244, 25, t["soft"]))

    # the sun, as in the other pictures
    b.append(f'<clipPath id="sun"><circle cx="1110" cy="128" r="64"/></clipPath>'
             f'<g filter="url(#rough)"><circle cx="1110" cy="128" r="64" fill="{t["red"]}"/>'
             f'<g clip-path="url(#sun)" fill="{t["bg"]}"><rect x="1040" y="138" width="140" height="8"/>'
             '<rect x="1040" y="156" width="140" height="6"/><rect x="1040" y="171" width="140" height="4"/></g></g>')

    # CPU trace: busy while working, flat while idle
    base, pts, x = 226, [], 700.0
    while x < 880:
        amp = rng.uniform(30, 92) if rng.random() < 0.65 else rng.uniform(8, 22)
        pts += [(x, base), (x + 6, base - amp), (x + 12, base)]
        x += rng.uniform(15, 22)
    for i, k in enumerate((0.4, 0.2, 0.08)):
        pts += [(x, base), (x + 6, base - 60 * k), (x + 12, base)]
        x += 22 + i * 6
    pts.append((1200, base))
    d = "M" + " L".join(f"{px:.0f} {py:.0f}" for px, py in pts)
    b.append(f'<g filter="url(#wobble)"><path d="{d}" fill="none" stroke="{t["ink"]}" stroke-width="3" '
             'stroke-linejoin="round" stroke-linecap="round"/></g>')
    b.append(ts.text("while working", 700, 252, 17, t["soft"]))
    b.append(ts.text("idle: 0 cycles/s", 1200, 252, 17, t["red"], anchor="end"))
    b.append(ts.text("z", 1150, 204, 24, t["red"]) + ts.text("z", 1172, 180, 18, t["red"]))
    b.append(waves(t, w, 262))
    return page(t, ts, w, h, "".join(b), card=False)


# ------------------------------------------------------------------ comparison
ROWS = [
    ("Memory while idle", "private bytes", 15.5, 0.9, "15.5 MB", "0.9 MB", "17× less"),
    ("Peak memory", "reading a 280 MB log", 27.6, 0.9, "27.6 MB", "0.9 MB", "31× less"),
    ("CPU while idle", "cycles per second", 5156190, 0, "5,156,190", "0", "asleep"),
]


def compare(t, ts):
    w, h = 1280, 560
    b = [heading(t, ts, "THE SAME TASK, TWICE", "With and without the skill")]
    # legend
    lx = 790
    b.append(f'<g filter="url(#rough)"><rect x="{lx}" y="100" width="26" height="20" rx="3" fill="{t["red"]}"/></g>'
             + ts.text("with the skill: Rust", lx + 36, 117, 19, t["ink"]))
    lx2 = lx + 36 + ts.width(ts.faces["k"], "with the skill: Rust", 19) + 30
    b.append(f'<g filter="url(#wobble)"><rect x="{lx2:.0f}" y="100" width="26" height="20" rx="3" fill="url(#dotsB)" '
             f'stroke="{t["blue"]}" stroke-width="2"/></g>'
             + ts.text("without: Python", lx2 + 36, 117, 19, t["ink"]))
    bx, bw = 448, 600
    for i, (label, sub, a, v, av, bv, note) in enumerate(ROWS):
        y = 206 + i * 102
        b.append(ts.text(label, 74, y + 6, 26, t["ink"]))
        b.append(ts.text(sub, 75, y + 38, 16, t["soft"]))
        wb = bw * v / a
        if wb > 0:
            b.append(f'<g filter="url(#rough)"><rect x="{bx}" y="{y - 16}" width="{max(wb, 8):.0f}" height="26" '
                     f'rx="3" fill="{t["red"]}"/></g>')
            vx = bx + max(wb, 8) + 16
        else:
            b.append(f'<g filter="url(#wobble)"><circle cx="{bx + 9}" cy="{y - 3}" r="8" fill="none" '
                     f'stroke="{t["red"]}" stroke-width="3"/></g>')
            vx = bx + 30
        b.append(ts.text(bv, vx, y + 5, 22, t["red"]))
        b.append(ts.text(note, vx + ts.width(ts.faces["k"], bv, 22) + 14, y + 5, 17, t["soft"]))
        b.append(f'<g filter="url(#wobble)"><rect x="{bx}" y="{y + 22}" width="{bw}" height="28" rx="3" '
                 f'fill="url(#dotsB)" stroke="{t["blue"]}" stroke-width="2.4"/></g>')
        b.append(ts.text(av, bx + bw + 16, y + 44, 22, t["ink"]))
    b.append(ts.text("Median of 3 runs, Windows 11, 16 cores. Every run is in bench/results/errwatch.jsonl.",
                     74, 512, 16, t["soft"]))
    return page(t, ts, w, h, "".join(b))


# ------------------------------------------------------------------ loop
STEPS = [("Choose", "by idle cost"), ("Build", "events, streams, bounds"), ("Release", "LTO and strip"),
         ("Measure", "measure.ps1 / .sh"), ("Report", "numbers only")]


def enso(cx, cy, r, rng):
    start = math.radians(-58 + rng.uniform(-10, 10))
    pts = []
    for k in range(41):
        a = start + math.radians(328) * k / 40
        rr = r + math.sin(k * 0.6) * 1.5
        pts.append(f"{cx + rr * math.cos(a):.0f} {cy + rr * math.sin(a):.0f}")
    return "M" + " L".join(pts)


def loop(t, ts):
    w, h = 1280, 420
    rng = random.Random(9)
    xs, cy, r = [168, 404, 640, 876, 1112], 262, 46
    b = [heading(t, ts, "WHAT THE SKILL DOES", "One loop for every program")]
    b.append(f'<defs><marker id="ah" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="8" markerHeight="8" '
             f'orient="auto"><path d="M1 1 L8 5 L1 9" fill="none" stroke="{t["ink"]}" stroke-width="1.8" '
             f'stroke-linecap="round"/></marker><marker id="ar" viewBox="0 0 10 10" refX="7" refY="5" '
             f'markerWidth="8" markerHeight="8" orient="auto"><path d="M1 1 L8 5 L1 9" fill="none" '
             f'stroke="{t["red"]}" stroke-width="1.8" stroke-linecap="round"/></marker></defs>')
    g = ['<g filter="url(#wobble)" fill="none" stroke-linecap="round">']
    for i, x in enumerate(xs):
        color = t["red"] if i == 3 else t["blue"]
        g.append(f'<path d="{enso(x, cy, r, rng)}" stroke="{color}" stroke-width="6"/>')
        if i < 4:
            x1, x2 = x + r + 16, xs[i + 1] - r - 18
            g.append(f'<path d="M{x1} {cy} Q{(x1 + x2) / 2:.0f} {cy - 8} {x2} {cy}" stroke="{t["ink"]}" '
                     'stroke-width="2.6" marker-end="url(#ah)"/>')
    g.append(f'<path d="M{xs[4] - 20} {cy - r - 8} Q{(xs[1] + xs[4]) / 2:.0f} 150 {xs[1] + 20} {cy - r - 10}" '
             f'stroke="{t["red"]}" stroke-width="2.4" stroke-dasharray="8 7" marker-end="url(#ar)"/>')
    g.append("</g>")
    b += g
    b.append(ts.text("over budget? fix it and measure again", (xs[1] + xs[4]) / 2, 170, 18, t["red"], anchor="middle"))
    for i, (x, (name, sub)) in enumerate(zip(xs, STEPS)):
        b.append(ts.text(str(i + 1), x, cy + 13, 36, t["ink"], face="b", anchor="middle"))
        b.append(ts.text(name, x, cy + r + 42, 25, t["ink"], anchor="middle"))
        b.append(ts.text(sub, x, cy + r + 70, 16, t["soft"], anchor="middle"))
    return page(t, ts, w, h, "".join(b))


# ------------------------------------------------------------------ terminal
def terminal(t, ts):
    w, h = 1280, 560
    anim = ("<style>.m{font-family:" + MONO + ";white-space:pre;font-size:18px}"
            ".ty{clip-path:inset(0 100% 0 0);animation:ty 1.8s steps(39,end) .6s forwards}"
            "@keyframes ty{to{clip-path:inset(0 0 0 0)}}"
            ".cu{opacity:0;animation:bl 1s step-end 2.4s 5}@keyframes bl{0%{opacity:1}50%{opacity:0}}"
            ".in{opacity:0;animation:in .4s ease-out forwards}@keyframes in{to{opacity:1}}"
            "@media (prefers-reduced-motion:reduce){.ty,.in{animation:none;clip-path:none;opacity:1}.cu{display:none}}"
            "</style>")
    x0, y0, ww, hh = 58, 40, 1164, 472
    b = [f'<g filter="url(#rough)"><rect x="{x0 + 12}" y="{y0 + 12}" width="{ww}" height="{hh}" rx="18" '
         f'fill="{t["red"]}"/></g>',
         f'<g filter="url(#rough)"><rect x="{x0}" y="{y0}" width="{ww}" height="{hh}" rx="18" fill="{t["blue"]}"/></g>',
         f'<rect x="{x0 + 14}" y="{y0 + 46}" width="{ww - 28}" height="{hh - 60}" rx="8" fill="{t["term"]}"/>']
    for k, c in enumerate((t["red"], t["snow"], t["snow"])):
        b.append(f'<circle cx="{x0 + 30 + k * 22}" cy="{y0 + 24}" r="7" fill="{c}"/>')
    b.append(ts.text("your terminal", x0 + ww / 2, y0 + 30, 17, t["snow"], anchor="middle"))
    lx, ly, step = x0 + 40, y0 + 92, 28
    txt, dim, red = t["ink"], t["soft"], t["red"]

    def line(i, body, delay):
        return (f'<text class="m in" x="{lx}" y="{ly + i * step}" fill="{txt}" '
                f'style="animation-delay:{delay}s">{body}</text>')

    cmd = "npx skills add SenseiIssei/lean-agent"
    b.append(f'<text class="m" x="{lx}" y="{ly}" fill="{red}">$</text>')
    b.append(f'<text class="m ty" x="{lx + 24}" y="{ly}" fill="{txt}" font-weight="700">{cmd}</text>')
    b.append(f'<rect class="cu" x="{lx + 24 + len(cmd) * 10.8 + 4:.0f}" y="{ly - 16}" width="11" height="21" fill="{red}"/>')
    d = 2.6
    b.append(line(1, f'<tspan fill="{dim}"># pick your agents. Then ask for a program as you always do.</tspan>', d))
    b.append(line(3, f'<tspan fill="{dim}"># after the release build, the agent measures its own work:</tspan>', d + 0.5))
    b.append(line(4, f'<tspan fill="{red}">$</tspan> measure.ps1 -Idle 10 -- target\\release\\errwatch.exe logs', d + 0.9))
    rows = ["lean-agent measure (idle, Windows, 16 cores)",
            "  idle window      10 s",
            f'  private bytes    <tspan fill="{red}" font-weight="700">0.9 MB</tspan> (max 0.9 MB during window)',
            "  working set      5.1 MB",
            "  cpu              0 % of one core",
            f'  cpu cycles       <tspan fill="{red}" font-weight="700">0 per second</tspan> (near 0 = really asleep)',
            "  processes        1",
            "  peak private     0.9 MB since start"]
    for k, body in enumerate(rows):
        b.append(line(5 + k, body, round(d + 1.6 + k * 0.12, 2)))
    return page(t, ts, w, h, "".join(b), card=False, style=anim)


def main():
    dest, fonts = Path(sys.argv[1]), Path(sys.argv[2])
    faces = {"k": Face(fonts / "KleeOne-Regular.ttf", "k"),
             "b": Face(fonts / "KleeOne-SemiBold.ttf", "b"),
             "z": Face(fonts / "ZenMaruGothic-Bold.ttf", "z")}
    total = 0
    for name, fn in (("banner", banner), ("compare", compare), ("loop", loop), ("terminal", terminal)):
        for mode in ("light", "dark"):
            p = dest / f"{name}-{mode}.svg"
            p.write_text(fn(THEMES[mode], Typesetter(faces)), encoding="utf-8", newline="\n")
            total += p.stat().st_size
            print(f"{p.name:22} {p.stat().st_size:7} bytes")
    print(f"{'together':22} {total:7} bytes")


main()
