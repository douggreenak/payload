exec(open("gen5.py").read().split("\n# 41 puffin")[0])  # shapes, palette and helpers

# Panel colours from the lit left side to the shaded right side.
SIDE = (L, W, TEAL, M, BLUE2, D)

def envelope(profile, seams, colour, split=False):
    """Panels between rows of (y, half width) and seams given as -1..1 across."""
    g = ""
    for r, ((y0, w0), (y1, w1)) in enumerate(zip(profile, profile[1:])):
        for c, (a, b) in enumerate(zip(seams, seams[1:])):
            q = [(a*w0, y0), (b*w0, y0), (b*w1, y1), (a*w1, y1)]
            pts = lambda v: " ".join(f"{x:.1f},{y:.1f}" for x, y in v)
            if split:  # two triangles per panel, lit differently
                one, two = ([q[0], q[1], q[2]], [q[0], q[2], q[3]]) if (r + c) % 2 else ([q[0], q[1], q[3]], [q[1], q[2], q[3]])
                g += P(pts(one), colour(r, c, 0)) + P(pts(two), colour(r, c, 1))
            else:
                g += P(pts(q), colour(r, c, 0))
    return g

def balloon(name, note, shape, neck=(120, 60), s=1.0, cx=600, cy=420, drop=290, card_s=1.05):
    y, w = neck
    g = shape + P(f"{-w},{y} {w},{y} {w*.75},{y+40} {-w*.75},{y+40}", D)
    g += line(f"M{-w*.75},{y+38} L-30,{drop-65} M{w*.75},{y+38} L30,{drop-65}", M, 8) + card(0, drop, 0, L, MARK, card_s)
    add(name, note, g, cx=cx, cy=cy, s=s)

out.clear()
ROUND = [(-230, 0), (-205, 110), (-140, 185), (-60, 200), (20, 165), (120, 60)]
FIVE = (-1, -.62, -.22, .22, .62, 1)
by_column = lambda r, c, t: SIDE[c]

balloon("Smooth gores", "Round, with vertical panels", envelope(ROUND, FIVE, by_column))

geo = ((W, L, L, M), (L, M, TEAL, D), (M, TEAL, D, BLUE2), (TEAL, D, BLUE2, K))
balloon("Low-poly", "Every panel split into triangles", envelope(ROUND, (-1, -.55, 0, .55, 1),
        lambda r, c, t: geo[c][(r*2 + t) % 4], split=True))

gem = [(-225, 90), (-110, 200), (0, 170), (120, 55)]
balloon("Cut gem", "A faceted jewel with a flat top", envelope(gem, (-1, -.45, .45, 1),
        lambda r, c, t: ((W, TEAL, M), (L, W, D), (M, L, BLUE2))[r][c]), neck=(120, 55))

tear = [(-255, 0), (-225, 90), (-160, 140), (-70, 135), (30, 90), (125, 40)]
balloon("Teardrop", "Tall and slim", envelope(tear, (-1, -.5, 0, .5, 1), lambda r, c, t: (L, W, TEAL, BLUE2)[c]), neck=(125, 40))

squat = [(-185, 0), (-170, 160), (-105, 250), (-20, 250), (60, 170), (115, 70)]
balloon("Wide", "Squat and broad, fills more of the tile", envelope(squat, FIVE, by_column), neck=(115, 70), cx=585)

bands = (W, L, TEAL, BLUE2, D)
balloon("Banded", "Level stripes to echo the corner", envelope(ROUND, (-1, -.4, .4, 1),
        lambda r, c, t: bands[r] if c < 2 else {W: M, L: D, TEAL: "#229e93", BLUE2: "#1857a8", D: K}[bands[r]]))

octa = [(-240, 0), (-60, 215), (120, 55)]
balloon("Crystal", "The fewest, biggest facets", envelope(octa, (-1, -.35, .35, 1),
        lambda r, c, t: ((L, W, M), (TEAL, D, BLUE2))[r][c]), neck=(120, 55))

big = [(y*1.18, w*1.18) for y, w in ROUND]
balloon("Big and bold", "Larger, simpler and clearest when small", envelope(big, (-1, -.34, .34, 1),
        lambda r, c, t: (L, W, TEAL)[c] if r < 5 else M), neck=(142, 71), cx=565, cy=390, drop=300, card_s=1.2)

chev = [(-230, 0), (-175, 160), (-95, 200), (-15, 190), (55, 135), (120, 60)]
balloon("Checkered", "Checkerboard panels", envelope(chev, (-1, -.5, 0, .5, 1),
        lambda r, c, t: (W, TEAL, L, BLUE2, M)[(r + abs(c - 1.5).__int__()) % 5]))

# Three faces of a cube, seen corner on.
cube = (P("0,-240 185,-133 0,-26 -185,-133", W) + P("-185,-133 0,-26 0,125 -55,120 -185,18", TEAL) + P("185,-133 185,18 55,120 0,125 0,-26", BLUE2))
balloon("Cube", "An isometric box balloon", cube, neck=(120, 55))

for i, (name, note, s) in enumerate(out):
    n = 51 + i
    open(f"icon-{n}.svg", "w").write(s)
open("names.txt", "w").write("\n".join(n for n, _, _ in out))
open("notes.txt", "w").write("\n".join(n for _, n, _ in out))
