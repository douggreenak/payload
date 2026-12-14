import math
exec(open("gen8.py").read().split('\nadd7("Mountains and waves"')[0])  # balloon 50, peaks, helpers

TEAL_, BLUE_, SEA, DEEPSEA, FOAM = R[1], R[3], R[2], R[0], L
XS = list(range(90, 936, 6))

def ribbon(y0, amp, length, phase, thick, color, slope=0.0, swell=0.0, edge=BG, clip=None):
    """A wave-shaped band. swell makes it fatten and thin along its length."""
    def y(x): return y0 + amp*math.sin(math.tau*x/length + phase) - slope*(x - 512)
    def t(x): return thick*(1 - swell + swell*abs(math.sin(math.tau*x/(length*2) + phase/2))*2)/2
    top = [f"{x},{y(x) - t(x):.1f}" for x in XS]
    bottom = [f"{x},{y(x) + t(x):.1f}" for x in reversed(XS)]
    shape = f'<polygon points="{" ".join(top + bottom)}" fill="{color}"/>'
    lines = "".join(f'<polyline points="{" ".join(p)}" fill="none" stroke="{edge}" stroke-width="10"/>' for p in (top, bottom))
    return shape + lines

def woven(key, a, b, over):
    """b lies on a, except between the x positions in over, where a comes back on top."""
    if not over:
        return a + b
    x0, x1 = over
    return (a + b + f'<clipPath id="{key}"><rect x="{x0}" y="100" width="{x1 - x0}" height="900"/></clipPath>'
            f'<g clip-path="url(#{key})">{a}</g>')

def braid(key, y0, amp, length, thick, strands, slope=0.0):
    """Weave waves [(phase, colour)]. Depth is the cosine, so layers only swap while the waves are apart."""
    k = math.tau / length
    cuts = {90, 936}
    for i, (p, _) in enumerate(strands):
        for q, _ in strands[i+1:]:
            first = -(p + q) / 2
            for m in range(-8, 9):
                x = (first + m * math.pi) / k
                if 90 < x < 936:
                    cuts.add(x)
    cuts = sorted(cuts)
    drawn = [ribbon(y0, amp, length, p, thick, c, slope) for p, c in strands]
    out_ = ""
    for n, (a, b) in enumerate(zip(cuts, cuts[1:])):
        order = sorted(range(len(strands)), key=lambda i: math.cos(k*(a+b)/2 + strands[i][0]))
        out_ += f'<clipPath id="{key}{n}"><rect x="{a - 0.6:.1f}" y="100" width="{b - a + 1.2:.1f}" height="900"/></clipPath><g clip-path="url(#{key}{n})">' + "".join(drawn[i] for i in order) + "</g>"
    return out_

def base(colour=R[1]):
    return f'<path d="M100 830 C300 790 700 790 924 830 V924 H100 Z" fill="{colour}"/>'

# 79: two waves, one crossing
add7("Single cross", "Two waves swapping places once, under the peaks",
     peaks(-20) + base(DEEPSEA) + ribbon(815, 48, 900, 0.3, 58, TEAL_) + ribbon(815, 48, 900, 0.3 + math.pi, 58, BLUE_))

# 80: twisting pair, woven over and under
add7("Twist", "Two waves weaving over and under",
     peaks(-30) + braid("w80", 812, 46, 560, 46, ((0.0, TEAL_), (math.pi, BLUE_))))

# 81: three-strand braid
add7("Braid", "Three strands crossing",
     peaks(-35) + braid("w81", 815, 60, 660, 36, ((0.0, TEAL_), (math.tau/3, BLUE_), (2*math.tau/3*1.0 + 0.0, M))))

# 82: tapered swooshes
add7("Swooshes", "Waves that swell and thin as they cross",
     peaks(-25) + ribbon(820, 46, 800, 0.9, 70, DEEPSEA, swell=0.6) + ribbon(820, 46, 800, 0.9 + math.pi, 66, TEAL_, swell=0.75)
     + ribbon(845, 30, 800, 2.4, 40, BLUE_, swell=0.7))

# 83: crossing waves climbing diagonally
add7("Climbing cross", "Crossing waves that rise to the right",
     ribbon(790, 62, 760, 0.6, 70, TEAL_, slope=0.3) + ribbon(790, 62, 760, 0.6 + math.pi, 70, BLUE_, slope=0.3)
     + ribbon(880, 40, 760, 2.0, 44, DEEPSEA, slope=0.3), cx=480)

# 84: big waves, no mountains
add7("Big water", "Larger crossing waves, no mountains",
     ribbon(760, 80, 880, 0.4, 92, DEEPSEA) + braid("w84", 800, 74, 700, 66, ((0.0, TEAL_), (math.pi, BLUE_)))
     + ribbon(897, 24, 620, 1.0, 38, SEA))

# 85: thin foam line threading through
add7("Foam line", "A white crest threading through two waves",
     peaks(-20) + ribbon(820, 38, 820, 0.2, 76, BLUE_) + ribbon(830, 38, 820, 0.2 + math.pi, 60, TEAL_)
     + ribbon(818, 56, 660, 1.6, 18, FOAM))

# 86: the peaks themselves made from crossing waves
add7("Wave peaks", "No mountains: tall waves crossing behind the card",
     ribbon(730, 105, 620, 1.2, 54, DEEPSEA) + ribbon(760, 90, 620, 1.2 + math.pi, 54, SEA)
     + braid("w86", 830, 52, 720, 52, ((0.0, TEAL_), (math.pi, BLUE_)))
     + ribbon(905, 18, 720, 0.8, 40, DEEPSEA))

for i, (name, note, s) in enumerate(out):
    open(f"icon-{79 + i}.svg", "w").write(s)
open("names.txt", "w").write("\n".join(n for n, _, _ in out))
open("notes.txt", "w").write("\n".join(n for _, n, _ in out))
