import math
exec(open("gen5.py").read().split("\n# 41 puffin")[0])  # shapes, palette and helpers

# Balloon 50, unchanged.
BALLOON = P("0,-230 -130,-190 -200,-70 -60,120", L) + P("0,-230 -200,-70 -175,30 -60,120", M) + P("0,-230 -130,-190 -60,120", TEAL) + P("0,-230 -60,120 60,120", W)
BALLOON += P("0,-230 130,-190 60,120", BLUE2) + P("0,-230 130,-190 200,-70 60,120", M) + P("200,-70 175,30 60,120", D) + P("-60,120 60,120 45,160 -45,160", D)
BALLOON += line("M-45,158 L-30,225 M45,158 L30,225", M, 8) + card(0, 290, 0, L, MARK, 1.05)

R = RINGS[1:5]  # deep blue, teal, sea blue, bright blue
out = []
def add7(name, note, back, cx=512):
    n = 61 + len(out)
    body = back + f'<g filter="url(#s{n})"><g transform="translate({cx} 420)">{BALLOON}</g></g>'
    out.append((name, note, icon(n, BG, body, shadow(f"s{n}", 18, 16, .35))))

def poly(pts, c): return P(" ".join(f"{x:.0f},{y:.0f}" for x, y in pts), c)

add7("Level stripes", "Straight bands along the bottom",
     "".join(f'<rect x="100" y="{640 + i*72}" width="824" height="74" fill="{c}"/>' for i, c in enumerate((RINGS[0], R[0], R[1], R[3]))))

add7("Diagonal", "Stripes climbing from the lower left",
     "".join(poly([(100, y), (924, y - 520), (924, y - 420), (100, y + 100)], c) for y, c in zip((780, 880, 980, 1080, 1180), (RINGS[0], R[0], R[1], R[2], R[3]))), cx=470)

add7("Swoop", "One ribbon sweeping up behind the balloon",
     stripes("M40 850 H300 C620 850 640 420 1000 250", (R[0], R[1], R[2], R[3], L), 40), cx=440)

rays = ""
for i in range(16):
    a, b_ = math.radians(i*22.5 - 5), math.radians(i*22.5 + 6.25)
    rays += poly([(512, 390), (512 + 900*math.cos(a), 390 + 900*math.sin(a)), (512 + 900*math.cos(b_), 390 + 900*math.sin(b_))], RINGS[0])
add7("Sunburst", "Rays spreading from behind the balloon", rays)

add7("Halo", "Rings centred on the balloon",
     "".join(f'<circle cx="512" cy="380" r="{r}" fill="{c}"/>' for r, c in ((500, RINGS[0]), (400, R[0]), (305, R[2]), (215, BG))))

add7("Chevrons", "Angular stripes pointing up",
     "".join(poly([(512, y), (924, y + 260), (924, 1100), (100, 1100), (100, y + 260)], c) for y, c in zip((520, 600, 680, 760, 840), (RINGS[0], R[0], R[1], R[3], BG))))

waves = ""
for y, c in zip((650, 720, 790, 860), (R[0], R[1], R[2], R[3])):
    waves += f'<path d="M100 {y} C240 {y-70} 370 {y-70} 512 {y} S784 {y+70} 924 {y} V924 H100 Z" fill="{c}"/>'
add7("Waves", "Rolling water under the flight", waves)

sun = "".join(f'<circle cx="512" cy="924" r="{r}" fill="{c}"/>' for r, c in ((470, RINGS[0]), (385, R[0]), (300, R[1]), (215, R[2]), (130, R[3])))
add7("Horizon", "The same rings, centred like a rising sun", sun)

hills = poly([(100, 760), (290, 560), (520, 824), (100, 924)], R[0]) + poly([(400, 790), (720, 520), (924, 720), (924, 924), (400, 924)], RINGS[0])
hills += poly([(720, 520), (650, 579), (700, 568), (735, 600), (775, 571)], L) + poly([(290, 560), (240, 613), (288, 600), (312, 626), (340, 618)], L)
hills += poly([(100, 850), (360, 700), (620, 924), (100, 924)], R[1]) + poly([(380, 924), (700, 740), (924, 850), (924, 924)], R[3])
add7("Mountains", "Folded-paper peaks", hills)

twin = "".join(f'<circle cx="{x}" cy="924" r="{r}" fill="{c}"/>' for r, c in ((430, RINGS[0]), (350, R[0]), (270, R[1]), (190, R[2]), (110, R[3])) for x in (100, 924))
add7("Twin corners", "Your stripes mirrored into both corners", twin)

for i, (name, note, s) in enumerate(out):
    open(f"icon-{61 + i}.svg", "w").write(s)
open("names.txt", "w").write("\n".join(n for n, _, _ in out))
open("notes.txt", "w").write("\n".join(n for _, n, _ in out))
