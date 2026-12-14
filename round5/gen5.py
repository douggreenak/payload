exec(open("gen3.py").read().split("\n# 21 ")[0])  # shapes and helpers

BG = "#06203a"
RINGS = ("#0a2f52", "#0f5c85", "#2ec4b6", "#1ba3c6", "#1f6fd1", "#d9fbff")
W, L, M, D, K = "#ffffff", "#e3f8ff", "#bfe6f2", "#8cc6dc", "#5d9fc0"
TEAL, BLUE2, INK, DEEP, MID, ORNG = "#2ec4b6", "#1f6fd1", "#06203a", "#2a5a86", "#3d7bab", "#ff9442"
MARK = BLUE2

def P(pts, c): return tri(pts, c)
def E(cx, cy, rx, ry, fill="none", stroke="none", w=0, op=1):
    return f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="{fill}" stroke="{stroke}" stroke-width="{w}" opacity="{op}"/>'
def line(d, c, w): return f'<path d="{d}" stroke="{c}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'

out = []
def add(name, note, body, hang=None, cx=590, cy=370, s=1.0, turn=0):
    """body is drawn around 0,0; hang is the point the card dangles from."""
    n = 41 + len(out)
    b = "".join(f'<circle cx="100" cy="924" r="{r}" fill="{c}"/>' for r, c in zip((640, 530, 420, 320, 220, 125), RINGS))
    if hang:
        x, y = cx + hang[0]*s, cy + hang[1]*s
        b += line(f"M{x:.0f} {y:.0f} L668 650", M, 8) + card(672, 718, -9, L, MARK, 1.05)
    b += f'<g filter="url(#s{n})"><g transform="translate({cx} {cy}) rotate({turn}) scale({s})">{body}</g></g>'
    out.append((name, note, icon(n, BG, b, shadow(f"s{n}", 18, 16, .35))))

# 41 puffin
g = P("-190,50 -310,40 -200,110", DEEP) + P("-190,50 -50,-70 90,-50 -20,130", DEEP) + P("-20,130 90,-50 130,60", L) + P("-190,50 -20,130 -90,40", MID)
g += P("40,-160 140,-150 190,-70 110,-10 20,-60", MID) + P("40,-160 20,-60 -50,-70", DEEP) + P("75,-130 150,-120 165,-55 100,-30 70,-75", W)
g += P("-120,10 -180,-200 -40,-110", MID) + P("-120,10 -40,-110 50,-30", DEEP)
g += P("165,-128 285,-72 168,-22", ORNG) + P("165,-128 205,-109 205,-34 168,-22", "#e8432f") + E(122, -92, 15, 15, INK) + E(127, -97, 5, 5, W)
g += P("-40,122 -10,175 30,118", ORNG) + P("40,108 85,155 100,92", ORNG)
add("Puffin", "A folded-paper puffin", g, hang=(230, -55), cx=560, s=1.05)

# 42 eagle
def wing(sx):
    return (P(f"{sx*30},-20 {sx*320},-200 {sx*250},-50", W if sx < 0 else L) + P(f"{sx*30},-20 {sx*250},-50 {sx*60},60", D)
            + P(f"{sx*60},60 {sx*250},-50 {sx*225},45", K) + P(f"{sx*60},60 {sx*225},45 {sx*150},95", MID))
g = wing(-1) + wing(1) + P("0,100 75,205 0,180", M) + P("0,100 -75,205 0,180", W)
g += P("0,-60 62,20 0,165", MID) + P("0,-60 -62,20 0,165", K) + P("0,-135 45,-80 0,-25", L) + P("0,-135 -45,-80 0,-25", W) + P("-18,-78 18,-78 0,-35", ORNG)
g += E(-20, -92, 7, 7, INK) + E(20, -92, 7, 7, INK)
add("Eagle", "Wings spread, coming straight at you", g, hang=(0, 165), cx=575, cy=330)

# 43 hummingbird
g = P("-20,0 40,-250 75,-20", K) + P("-150,90 -290,185 -230,215 -90,115", BLUE2) + P("-150,90 -290,185 -185,95", TEAL)
g += P("-150,90 -20,-20 75,-25 -10,70", TEAL) + P("-150,90 -10,70 40,70 -60,115", L) + P("-10,70 75,-25 40,70", M)
g += P("35,-85 120,-75 110,-5 75,-25", TEAL) + P("75,-25 110,-5 40,70", W) + P("115,-62 310,-112 116,-40", M)
g += P("-40,10 -150,-260 55,-25", W) + P("-40,10 55,-25 -20,30", D) + E(82, -55, 12, 12, INK)
add("Hummingbird", "Needle beak and raised wings", g, hang=(-10, 80), cx=555, cy=380, s=1.05)

# 44 float plane
g = line("M-40,30 L-80,105 M90,30 L130,105 M-40,30 L130,105", M, 14)
g += P("-265,-10 -290,-160 -215,-160 -130,-45", TEAL) + P("-265,-10 -60,-70 150,-65 120,0", L) + P("-265,-10 120,0 240,25 -60,45", D) + P("150,-65 250,-30 240,25 120,0", W)
g += P("20,-52 115,-52 160,-15 20,-15", INK) + line("M75,-50 V-16", L, 8) + P("-265,-10 -60,-12 -62,8", TEAL) + P("-60,-12 240,0 238,18 -62,8", BLUE2)
g += P("-110,-125 190,-125 160,-92 -140,-92", W) + P("-140,-92 160,-92 150,-72 -120,-72", D) + line("M-20,-75 L20,-20 M100,-75 L50,-20", M, 12)
g += P("-165,100 275,100 235,140 -135,140", L) + P("275,100 330,85 235,140", W) + P("-165,100 -135,140 -90,100", D)
g += E(262, -3, 12, 95, W, op=0.75) + E(264, -3, 20, 20, ORNG)
add("Float plane", "A bush plane on floats", g, hang=(20, 140), cx=560, cy=360, s=0.98, turn=-7)

# 45 camera drone
g = line("M-70,-20 L-230,-75 M70,-20 L230,-75", D, 30) + line("M-60,30 L-215,45 M60,30 L215,45", M, 34)
for x, y in ((-230, -92), (230, -92), (-215, 28), (215, 28)):
    g += E(x, y - 14, 112, 17, L, op=0.8) + P(f"{x-26},{y+6} {x+26},{y+6} {x+20},{y+52} {x-20},{y+52}", W) + E(x, y - 14, 14, 14, BLUE2)
g += P("-110,-50 0,-85 0,70 -100,45", W) + P("110,-50 0,-85 0,70 100,45", M) + P("-60,-58 0,-85 60,-58 0,-40", TEAL)
g += P("-55,62 55,62 45,140 -45,140", D) + E(0, 102, 34, 34, INK) + E(0, 102, 18, 18, BLUE2) + E(-9, 92, 7, 7, W)
add("Camera drone", "Your camera drone, head on", g, hang=(0, 140), cx=570, cy=350)

# 46 FPV cinewhoop
def duct(x, y, back):
    return E(x, y + 20, 112, 70, DEEP) + E(x, y, 112, 70, "#0d3354", W if not back else M, 26) + line(f"M{x-72},{y-18} L{x+72},{y+18}", D, 18) + E(x, y, 18, 13, TEAL)
g = duct(-130, -110, True) + duct(130, -110, True) + line("M-130,-105 L130,85 M130,-105 L-130,85", K, 40) + duct(-145, 75, False) + duct(145, 75, False)
g += P("-70,-55 0,-95 0,75 -75,45", L) + P("70,-55 0,-95 0,75 75,45", D) + P("-48,30 48,30 40,105 -40,105", W) + E(0, 68, 30, 30, INK) + E(-8, 60, 9, 9, W)
g += line("M-30,-80 L-60,-200 M30,-80 L60,-200", M, 10) + E(-60, -205, 14, 14, ORNG) + E(60, -205, 14, 14, ORNG)
add("FPV whoop", "Ducted FPV drone with antennas", g, hang=(0, 105), cx=585, cy=370)

# 47 RC plane
g = P("0,-70 -310,-30 -305,35 0,30", L) + P("0,-70 310,-30 305,35 0,30", M) + P("-310,-30 -305,35 -255,32 -260,-36", TEAL) + P("310,-30 305,35 255,32 260,-36", TEAL)
g += P("0,150 -125,190 -122,225 0,210", L) + P("0,150 125,190 122,225 0,210", M)
g += P("0,-180 -42,-110 -14,235 0,240", W) + P("0,-180 42,-110 14,235 0,240", D) + P("0,-120 -24,-85 0,-50", INK) + P("0,-120 24,-85 0,-50", DEEP)
g += P("0,140 -9,225 9,225", BLUE2) + E(0, -190, 100, 14, W, op=0.8) + E(0, -186, 18, 18, ORNG)
add("RC plane", "A high-wing model, banking", g, hang=(20, 60), cx=580, cy=390, s=0.95, turn=38)

# 48 geese in formation
g = bird(70, -40, 0.56, (L, M, D, K, K, M, L, W, M)) + bird(-200, -120, 0.34, (M, D, K, MID, MID, D, M, L, D)) + bird(-60, 190, 0.34, (M, D, K, MID, MID, D, M, L, D))
add("Flock", "Three birds flying in formation", g, hang=(75, 0), cx=600, cy=360)

# 49 whale
g = P("-200,10 -330,-105 -265,0", M) + P("-200,10 -265,0 -330,85", D)
g += P("-200,10 -70,-105 90,-100 60,0", K) + P("90,-100 235,-30 60,0", MID) + P("-200,10 60,0 -60,70", D) + P("60,0 235,-30 250,40 110,90 -60,70", L) + P("60,0 110,90 -60,70", M)
g += P("10,40 -50,175 100,60", MID) + E(165, -5, 13, 13, INK) + line("M150,45 Q200,55 245,30", INK, 8)
g += line("M95,-110 Q80,-185 30,-190 M95,-110 Q120,-190 170,-185", W, 16)
add("Sky whale", "A whale that decided to fly", g, hang=(20, 80), cx=580, cy=360, s=1.05, turn=-6)

# 50 hot air balloon: the card is the basket
g = P("0,-230 -130,-190 -200,-70 -60,120", L) + P("0,-230 -200,-70 -175,30 -60,120", M) + P("0,-230 -130,-190 -60,120", TEAL) + P("0,-230 -60,120 60,120", W)
g += P("0,-230 130,-190 60,120", BLUE2) + P("0,-230 130,-190 200,-70 60,120", M) + P("200,-70 175,30 60,120", D) + P("-60,120 60,120 45,160 -45,160", D)
g += line("M-45,158 L-30,225 M45,158 L30,225", M, 8) + card(0, 290, 0, L, MARK, 1.05)
add("Balloon", "The card rides as the basket", g, cx=600, cy=420, s=1.0)

for i, (name, note, s) in enumerate(out, 41):
    open(f"icon-{i}.svg", "w").write(s)
open("names.txt", "w").write("\n".join(n for n, _, _ in out))
open("notes.txt", "w").write("\n".join(n for _, n, _ in out))
