exec(open("gen7.py").read().split('\nadd7("Level stripes"')[0])  # balloon 50, helpers

def peaks(base=0, back=(None, None)):
    """The folded-paper mountains of 69, optionally raised by -base."""
    a, b = back[0] or R[0], back[1] or RINGS[0]
    s = poly([(100, 760), (290, 560), (520, 824), (520, 924), (100, 924)], a)
    s += poly([(400, 790), (720, 520), (924, 720), (924, 924), (400, 924)], b)
    s += poly([(720, 520), (650, 579), (700, 568), (735, 600), (775, 571)], L) + poly([(290, 560), (240, 613), (288, 600), (312, 626), (340, 618)], L)
    return f'<g transform="translate(0 {base})">{s}</g>'

def waves(top, step, colors, rise=42):
    s = ""
    for i, c in enumerate(colors):
        y = top + i*step
        s += f'<path d="M100 {y} C240 {y-rise} 370 {y-rise} 512 {y} S784 {y+rise} 924 {y} V1000 H100 Z" fill="{c}"/>'
    return s

def diagonal(y0, gap, colors):
    """Stripes climbing from the lower left, each covering the one above."""
    return "".join(poly([(100, y0 + i*gap), (924, y0 + i*gap - 520), (924, 1100), (100, 1100)], c) for i, c in enumerate(colors))

add7("Mountains and waves", "Peaks rising out of the water",
     peaks() + waves(782, 48, (R[1], R[2], R[3])))

add7("Mountains, striped sky", "Diagonal stripes behind the peaks",
     diagonal(640, 80, (RINGS[0], R[0], R[1], R[0], BG)) + peaks(20, (DEEP, "#123f68")) + poly([(100, 860), (360, 720), (620, 924), (100, 924)], R[1]) + poly([(380, 924), (700, 750), (924, 860), (924, 924)], R[3]))

add7("Diagonal waves", "The waves tilted to climb like the stripes",
     f'<g transform="rotate(-22 512 760)">' + "".join(
         f'<path d="M-100 {y} C80 {y-55} 260 {y-55} 440 {y} S800 {y+55} 980 {y} S1200 {y-30} 1200 {y-30} V1400 H-100 Z" fill="{c}"/>'
         for y, c in ((690, RINGS[0]), (765, R[0]), (840, R[1]), (915, R[3]))) + '</g>')

add7("All three", "Striped sky, peaks, then water",
     diagonal(600, 90, (RINGS[0], BG, RINGS[0], BG)) + peaks(-10) + waves(775, 46, (R[1], R[2], R[3]), 34))

hill = "M100 800 L290 560 L450 760 L720 520 L924 710 V924 H100 Z"
add7("Striped mountain", "The diagonal stripes painted inside the peaks",
     f'<clipPath id="hill"><path d="{hill}"/></clipPath><g clip-path="url(#hill)">' + diagonal(700, 80, (R[0], R[1], R[2], R[3], R[0], R[1], R[2])) + '</g>'
     + poly([(720, 520), (650, 582), (700, 570), (735, 604), (777, 573)], L) + poly([(290, 560), (240, 620), (288, 606), (312, 632), (338, 620)], L))

add7("Inlet", "Peaks reflected in calm water",
     peaks(-40) + f'<rect x="100" y="770" width="824" height="160" fill="{R[0]}"/>'
     + "".join(f'<rect x="{x}" y="{y}" width="{w}" height="18" rx="9" fill="{c}"/>' for x, y, w, c in
               ((150, 794, 250, R[1]), (610, 800, 230, R[1]), (230, 838, 340, R[2]), (640, 852, 190, R[2]), (130, 884, 190, R[3]), (430, 888, 360, R[3]))))

add7("Ridges", "Mountains drawn as layered waves",
     f'<path d="M100 720 L290 580 L440 700 L720 530 L924 690 V924 H100 Z" fill="{RINGS[0]}"/>'
     f'<path d="M100 790 L250 690 L420 790 L650 660 L924 800 V924 H100 Z" fill="{R[0]}"/>'
     + waves(792, 44, (R[1], R[2], R[3]), 30))

add7("Striped water", "Peaks over diagonal stripes",
     peaks(-20) + diagonal(960, 52, (R[1], R[2], R[3], L, R[3])))

for i, (name, note, s) in enumerate(out):
    open(f"icon-{71 + i}.svg", "w").write(s)
open("names.txt", "w").write("\n".join(n for n, _, _ in out))
open("notes.txt", "w").write("\n".join(n for _, n, _ in out))
