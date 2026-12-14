exec(open("gen3.py").read().split("\n# 21 ")[0])  # shapes and helpers

PALETTES = [  # name, background, six ring colours (outer to inner), paper shades (light to dark), card mark
    ("Miami", "#1b1240", ("#2d1b5e", "#5b2a9d", "#22d3ee", "#7c5cff", "#ff3d9a", "#ffe4f3"), ("#ffffff", "#ffe4f3", "#f5b8dc", "#d58ac4", "#a867ad"), "#ff3d9a"),
    ("Forest", "#17271f", ("#21382c", "#3f6b4f", "#e9b44c", "#d9772b", "#a8432a", "#f1e9d2"), ("#fffaed", "#f1e9d2", "#dccfa8", "#bda97c", "#978258"), "#a8432a"),
    ("Ocean", "#06203a", ("#0a2f52", "#0f5c85", "#2ec4b6", "#1ba3c6", "#1f6fd1", "#d9fbff"), ("#ffffff", "#e3f8ff", "#bfe6f2", "#8cc6dc", "#5d9fc0"), "#1f6fd1"),
    ("Black and orange", "#0e0e10", ("#19191d", "#2a2a30", "#ff7a1a", "#3a3a42", "#e85d04", "#f5f5f5"), ("#ffffff", "#ececec", "#cfcfd2", "#a9a9ae", "#808087"), "#e85d04"),
    ("Daylight", "#f7f3ea", ("#e6eef2", "#9cc7dd", "#ffd166", "#ff9f68", "#ef6461", "#fff8ef"), ("#8190c4", "#5f6fa8", "#47558c", "#343f6e", "#262f55"), "#ef6461"),
]

def facets(p):  # nine bird faces from five shades
    return (p[1], p[2], p[3], p[4], p[4], p[1], p[2], p[0], p[1])

out = []
def add(name, note, bg, body):
    n = 31 + len(out)
    out.append((name, note, icon(n, bg, body, shadow(f"s{n}", 18, 16, .3))))

for name, bg, rings, paper, mark in PALETTES:
    n = 31 + len(out)
    b = "".join(f'<circle cx="100" cy="924" r="{r}" fill="{c}"/>' for r, c in zip((640, 530, 420, 320, 220, 125), rings))
    b += f'<path d="M640 470 L668 650" stroke="{paper[2]}" stroke-width="8"/>' + card(672, 718, -9, paper[1], mark, 1.05) + bird(615, 340, 0.86, facets(paper), filt=f"s{n}")
    add(f"Bird, {name}", f"Icon 21 in {name.lower()} colours", bg, b)
for name, bg, rings, paper, mark in PALETTES:
    n = 31 + len(out)
    b = stripes("M60 1000 C200 800 330 640 560 450", (rings[2], rings[3], rings[4]), 62)
    b += dart(585, 420, 0.98, f"s{n}", (paper[0], paper[2], paper[3], paper[1]))
    add(f"Plane, {name}", f"Icon 22 in {name.lower()} colours", bg, b)

for i, (name, note, s) in enumerate(out, 31):
    open(f"icon-{i}.svg", "w").write(s)
open("names.txt", "w").write("\n".join(n for n, _, _ in out))
open("notes.txt", "w").write("\n".join(n for _, n, _ in out))
