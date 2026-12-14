exec(open("gen.py").read().split("out = []")[0])  # reuse the helpers

NAVY, CREAM, RED, ORANGE, GOLD, BLUE, SLATE = "#1d2d3a", "#f4e9cd", "#d1345b", "#f26419", "#f6ae2d", "#33658a", "#2f4858"
RETRO = (RED, ORANGE, GOLD)

out = []
def add(name, note, body, bg=NAVY, defs=""):
    n = 21 + len(out)
    out.append((name, note, icon(n, bg, body, defs + shadow(f"s{n}", 18, 16, .35))))

WARM = ("#ffd7a8", "#f7a072", "#ef6f6c", "#d9516b", "#b83b6e", "#ff8a65", "#ffb38a", "#fff0d6", "#ffc38b")
SUN = ("#fbe3a1", GOLD, ORANGE, "#e14b45", RED, "#f98a2b", "#ffc65c", "#fff6dc", "#ffd47a")
PAPER = ("#f4e9cd", "#e3d3ac", "#cdb98d", "#b9a276", "#a08a60", "#e8d9b5", "#f4e9cd", "#fffaec", "#efe2c0")
FACETS = ("500,520 300,190 590,455", "500,520 590,455 640,560", "395,500 500,520 450,600", "500,520 640,560 450,600",
          "395,500 450,600 180,640", "640,560 590,455 760,330", "760,330 720,400 880,392", "500,520 420,230 300,190", "500,520 590,455 420,230")

def bird(cx, cy, s=1.0, colors=WARM, turn=0, filt=""):
    f = f' filter="url(#{filt})"' if filt else ""
    g = "".join(f'<polygon points="{p}" fill="{c}" stroke="{c}" stroke-width="3" stroke-linejoin="round"/>' for p, c in zip(FACETS, colors))
    return f'<g transform="translate({cx} {cy}) rotate({turn}) scale({s}) translate(-530 -415)"{f}>{g}</g>'

def tri(pts, c): return f'<polygon points="{pts}" fill="{c}" stroke="{c}" stroke-width="4" stroke-linejoin="round"/>'

def dart(cx, cy, s=1.0, filt="", c=("#fff6dc", "#e8d5a8", "#c9ae78", "#f4e9cd")):
    """A folded paper plane pointing up and to the right."""
    g = tri("830,200 180,420 430,530", c[0]) + tri("830,200 430,530 470,720", c[2]) + tri("830,200 470,720 545,590", c[1]) + tri("830,200 545,590 700,800", c[3])
    f = f' filter="url(#{filt})"' if filt else ""
    return f'<g transform="translate({cx} {cy}) scale({s}) translate(-505 -500)"{f}>{g}</g>'

def trail(path, colors, width):
    """Parallel stripes along a path: ever narrower strokes on top of each other."""
    bands = len(colors) * 2 - 1
    seq = list(colors) + list(colors[:-1])[::-1]
    return "".join(f'<path d="{path}" fill="none" stroke="{seq[i]}" stroke-width="{width * (bands - i) / bands}"/>' for i in range(bands))

def stripes(path, colors, width, gap=0):
    """Side-by-side stripes, outermost colour first."""
    n = len(colors)
    return "".join(f'<path d="{path}" fill="none" stroke="{c}" stroke-width="{width * (n - i)}"/>' for i, c in enumerate(colors))

def card(x, y, turn, fill=CREAM, pins=RED, s=1.0):
    return (f'<g transform="translate({x} {y}) rotate({turn}) scale({s})"><path d="M-55 -76 H26 L58 -44 V80 H-55 Z" fill="{fill}" stroke="{fill}" stroke-width="8" stroke-linejoin="round"/>'
            + bars((-38, -15, 8), -58, 14, 36, pins, 5) + '</g>')

# 21 the two favourites together
b = "".join(f'<circle cx="100" cy="924" r="{r}" fill="{c}"/>' for r, c in ((640, SLATE), (530, BLUE), (420, GOLD), (320, ORANGE), (220, RED), (125, CREAM)))
b += '<path d="M640 470 L668 650" stroke="#f4e9cd" stroke-width="8"/>' + card(672, 718, -9, s=1.05) + bird(615, 340, 0.86, PAPER, filt="s21")
add("Paper over stripes", "15 and 16 together", b)

# 22 paper plane leaving a striped wake
b = stripes("M60 1000 C200 800 330 640 560 450", (GOLD, ORANGE, RED), 62) + dart(585, 420, 0.98, "s22")
add("Paper plane", "A folded dart with a three-colour wake", b)

# 23 bird against a banded sunset
b = f'<circle cx="512" cy="560" r="300" fill="url(#sun23)"/>'
b += "".join(f'<rect x="100" y="{y}" width="824" height="{h}" fill="{NAVY}"/>' for y, h in ((600, 14), (660, 22), (728, 30), (806, 38)))
b += bird(520, 390, 0.92, PAPER, filt="s23")
add("Sunset flight", "Folded bird in front of a 70s sun", b, defs=lg("sun23", (0, GOLD), (0.5, ORANGE), (1, RED)))

# 24 stripes that sweep up and become the flight
b = stripes("M40 800 H420 C640 800 640 360 1000 190", (BLUE, CREAM, RED, ORANGE, GOLD), 42) + bird(440, 340, 0.72, WARM, -8, "s24") + card(470, 570, -8, s=0.9) + '<path d="M425 405 L465 505" stroke="#f4e9cd" stroke-width="7"/>'
add("Swoop", "Stripes sweep up across the tile under the bird", b)

# 25 cream poster version
b = "".join(f'<rect x="100" y="{y}" width="824" height="52" fill="{c}"/>' for y, c in ((660, GOLD), (724, ORANGE), (788, RED), (852, SLATE)))
b += bird(515, 390, 1.05, WARM, filt="s25")
add("Cream poster", "Light version with level stripes", b, bg=CREAM)

# 26 retro drone, same corner stripes as 16
b = "".join(f'<circle cx="100" cy="924" r="{r}" fill="{c}"/>' for r, c in ((700, SLATE), (590, BLUE), (480, GOLD), (370, ORANGE), (260, RED), (150, CREAM)))
d = '<path d="M-120 -120 L120 120 M120 -120 L-120 120" stroke="#f4e9cd" stroke-width="44" stroke-linecap="round"/>'
d += "".join(f'<circle cx="{x}" cy="{y}" r="88" fill="{NAVY}" fill-opacity="0.35" stroke="{CREAM}" stroke-width="22"/>' for x in (-130, 130) for y in (-130, 130))
d += f'<rect x="-70" y="-88" width="140" height="176" rx="52" fill="{CREAM}"/>' + card(0, 4, 0, RED, CREAM, 0.72)
b += f'<g transform="translate(624 392) rotate(12)" filter="url(#s26)">{d}</g>'
add("Retro quad", "16's stripes with your drone", b)

# 27 paper plane looping the loop
b = stripes("M40 760 C360 800 700 640 640 440 C590 290 370 340 420 490 C470 640 700 560 720 370", (GOLD, ORANGE, RED), 30) + dart(700, 300, 0.62, "s27")
add("Loop", "A paper plane pulling a looping ribbon", b)

# 28 big close-up bird, card in its beak
b = f'<circle cx="760" cy="300" r="190" fill="{ORANGE}"/><circle cx="760" cy="300" r="130" fill="{GOLD}"/>'
b += bird(455, 525, 1.02, PAPER, filt="s28") + card(808, 596, 10, RED, CREAM, 1.05) + '<path d="M806 505 L810 524" stroke="#f4e9cd" stroke-width="8"/>'
add("Courier close-up", "Larger bird, so it reads at small sizes", b, bg=BLUE)

# 29 low-poly mountains under the stripes
b = "".join(f'<circle cx="512" cy="790" r="{r}" fill="{c}"/>' for r, c in ((560, SLATE), (460, BLUE), (360, GOLD), (270, ORANGE), (180, RED)))
b += tri("100,924 330,600 420,924", "#24404f") + tri("330,600 420,924 600,924", NAVY) + tri("420,924 690,650 760,924", "#24404f") + tri("690,650 760,924 924,924 924,860", NAVY)
b += dart(505, 335, 0.66, "s29")
add("Over the ridge", "Folded mountains, banded sky", b)

# 30 the P from the stripes
p = "M320 924 V250 H530 C850 250 850 650 530 650 H450"
b = "".join(f'<path d="{p}" fill="none" stroke="{c}" stroke-width="{w}" stroke-linejoin="round"/>' for c, w in ((GOLD, 190), (ORANGE, 126), (RED, 62)))
b += bird(690, 420, 0.5, PAPER, -6, "s30")
add("Striped P", "The stripes draw a P, with the bird perched on the curve", b)

for i, (name, note, s) in enumerate(out, 21):
    open(f"icon-{i}.svg", "w").write(s)
open("names.txt", "w").write("\n".join(n for n, _, _ in out))
open("notes.txt", "w").write("\n".join(n for _, n, _ in out))
