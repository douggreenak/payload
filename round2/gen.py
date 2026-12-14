import math, random

BOX = 'x="100" y="100" width="824" height="824" rx="186"'

def lg(i, *stops, x1=0, y1=0, x2=0, y2=1):
    s = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in stops)
    return f'<linearGradient id="{i}" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}">{s}</linearGradient>'

def shadow(i, dy=24, blur=24, op=.4):
    return f'<filter id="{i}" x="-40%" y="-40%" width="180%" height="180%"><feDropShadow dx="0" dy="{dy}" stdDeviation="{blur}" flood-color="#000" flood-opacity="{op}"/></filter>'

def icon(n, bg, body, defs=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024"><defs><clipPath id="c{n}"><rect {BOX}/></clipPath>{defs}</defs>'
            f'<g clip-path="url(#c{n})"><rect {BOX} fill="{bg}"/>{body}</g></svg>')

def bars(xs, y, w, h, fill, r=8):
    return "".join(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}"/>' for x in xs)

out = []
def add(name, note, svg): out.append((name, note, svg))

# 11 Pelican
b = '<circle cx="760" cy="250" r="330" fill="#fff" opacity="0.07"/>'
b += '<path d="M150 924 C170 760 210 640 250 520 C270 440 250 330 300 270 C360 195 480 215 500 320 C515 420 420 470 430 560 C445 680 560 720 600 924 Z" fill="#fffaf0"/>'
b += '<g transform="rotate(18 690 350) translate(690 345)" filter="url(#s11)"><path d="M-78 -96 H38 L84 -50 V110 H-78 Z" fill="#24324f"/>' + bars((-56,-24,8), -72, 20, 52, "#ffd34d") + '</g>'
b += '<path d="M442 372 C560 400 760 470 888 556 C840 700 660 750 550 680 C470 630 440 520 442 372 Z" fill="url(#pouch)"/>'
b += '<path d="M430 282 C580 300 780 420 900 540 Q930 580 884 576 C740 500 570 430 440 404 C420 380 415 320 430 282 Z" fill="url(#bill)"/>'
b += '<path d="M884 576 Q934 584 902 540" stroke="#e8661f" stroke-width="20" fill="none" stroke-linecap="round"/>'
b += '<circle cx="388" cy="308" r="30" fill="#1b2540"/><circle cx="398" cy="298" r="10" fill="#fff"/>'
b += '<path d="M300 270 C290 215 330 175 368 170 C360 195 368 214 392 230 C360 232 325 246 300 270 Z" fill="#fffaf0"/>'
add("Pelican", "A mascot: the bird that carries the payload", icon(11, "url(#sea)", b,
    lg("sea", (0,"#2bb3b0"), (1,"#0e5566")) + lg("pouch", (0,"#ffb03a"), (1,"#f0772b")) + lg("bill", (0,"#ffd45c"), (1,"#ff9a2e"), x2=1) + shadow("s11", 10, 10, .3)))

# 12 Split-flap folder number
def flap(x, d):
    return (f'<g filter="url(#s12)"><rect x="{x}" y="270" width="300" height="440" rx="36" fill="url(#top)"/></g>'
            f'<text x="{x+150}" y="635" font-family="DejaVu Sans, sans-serif" font-weight="700" font-size="400" text-anchor="middle" fill="#f6f1e4">{d}</text>'
            f'<rect x="{x}" y="490" width="300" height="220" rx="36" fill="#000" opacity="0.2"/><rect x="{x}" y="484" width="300" height="12" fill="#0b0b0d"/>'
            f'<rect x="{x-10}" y="462" width="26" height="56" rx="8" fill="#8d8f96"/><rect x="{x+284}" y="462" width="26" height="56" rx="8" fill="#8d8f96"/>')
b = flap(196, "1") + flap(528, "3") + '<rect x="196" y="772" width="632" height="22" rx="11" fill="#1c1d22" opacity="0.35"/><rect x="196" y="772" width="410" height="22" rx="11" fill="#1c1d22"/>'
add("Flip board", "The next folder number, like an airport departure board", icon(12, "url(#amber)", b,
    lg("amber", (0,"#ffc845"), (1,"#f08a12")) + lg("top", (0,"#3a3c44"), (1,"#1c1d22")) + shadow("s12", 26, 22, .4)))

# 13 Embroidered mission patch
b = '<circle cx="512" cy="512" r="372" fill="#f2e6c9" filter="url(#s13)"/><circle cx="512" cy="512" r="350" fill="#c8432b"/>'
b += '<circle cx="512" cy="512" r="262" fill="url(#dusk)" stroke="#f2e6c9" stroke-width="16"/><g clip-path="url(#inner)">'
b += '<circle cx="512" cy="560" r="130" fill="#ffcf5a"/><path d="M240 690 L390 520 L470 610 L580 470 L790 700 V800 H240 Z" fill="#1f3b4d"/>'
b += '<path d="M580 470 L540 520 L572 512 L592 532 L622 515 Z M390 520 L358 556 L388 548 L406 566 L428 562 Z" fill="#f2e6c9"/></g>'
b += '<g stroke="#f2e6c9" stroke-width="18" stroke-linecap="round" fill="none"><path d="M430 355 L594 425 M594 355 L430 425"/><path d="M386 340 H474 M550 340 H638 M386 410 H474 M550 410 H638"/></g><rect x="478" y="362" width="68" height="56" rx="20" fill="#f2e6c9"/>'
b += '<g font-family="DejaVu Sans, sans-serif" font-weight="700" fill="#f2e6c9" text-anchor="middle"><text font-size="76" letter-spacing="14"><textPath href="#up" startOffset="50%">PAYLOAD</textPath></text>'
b += '<text font-size="50" letter-spacing="10"><textPath href="#down" startOffset="50%">FIELD CREW</textPath></text></g>'
b += '<circle cx="207" cy="512" r="16" fill="#f2e6c9"/><circle cx="817" cy="512" r="16" fill="#f2e6c9"/>'
b += '<circle cx="512" cy="512" r="338" fill="none" stroke="#f2e6c9" stroke-width="7" stroke-dasharray="18 14"/>'
add("Mission patch", "A stitched flight-crew patch", icon(13, "#23343f", b,
    lg("dusk", (0,"#3d7ea6"), (1,"#f49b6b")) + '<clipPath id="inner"><circle cx="512" cy="512" r="254"/></clipPath><path id="up" d="M216 512 A296 296 0 0 1 808 512"/><path id="down" d="M194 512 A318 318 0 0 0 830 512"/>' + shadow("s13", 20, 22, .45)))

# 14 Isometric card sliding into a drive
CY = 650
def iso(x, y, z): return f"{512 + (x - y)*0.866:.1f},{CY + (x + y)*0.5 - z:.1f}"
def poly(pts, fill):
    return f'<polygon points="{" ".join(iso(*p) for p in pts)}" fill="{fill}" stroke="{fill}" stroke-width="10" stroke-linejoin="round"/>'
b = '<ellipse cx="512" cy="790" rx="330" ry="90" fill="#5b2a86" opacity="0.28" filter="url(#blur)"/>'
X, Y, Z0, Z1 = 220, 220, -70, 10
b += poly([(-X,Y,Z0),(X,Y,Z0),(X,Y,Z1),(-X,Y,Z1)], "#b9a6dc") + poly([(X,-Y,Z0),(X,Y,Z0),(X,Y,Z1),(X,-Y,Z1)], "#8f78bd") + poly([(-X,-Y,Z1),(X,-Y,Z1),(X,Y,Z1),(-X,Y,Z1)], "#fbf7ff")
b += poly([(-120,-10,11),(120,-10,11),(120,50,11),(-120,50,11)], "#3b2a5c")
b += poly([(150,150,11),(180,150,11),(180,180,11),(150,180,11)], "#3fe08a")
b += poly([(100,0,40),(100,36,40),(100,36,300),(100,0,300)], "#171b36") + poly([(100,0,300),(100,36,300),(40,36,370),(40,0,370)], "#4a5288") + poly([(-100,0,370),(40,0,370),(40,36,370),(-100,36,370)], "#5a63a0")
b += poly([(-100,36,40),(100,36,40),(100,36,300),(40,36,370),(-100,36,370)], "#2a2f55")
for i in range(4):
    x, top = -78 + i*38, 350 if i < 3 else 320
    b += poly([(x,37,290),(x+18,37,290),(x+18,37,top),(x,37,top)], "#ffd24a")
b += poly([(-70,37,110),(70,37,110),(70,37,240),(-70,37,240)], "#ff6f61")
add("Isometric drop", "A 3D card sliding into the drive", icon(14, "url(#peach)", b,
    lg("peach", (0,"#ffd9b8"), (1,"#e79ad0"), x2=1) + '<filter id="blur" x="-50%" y="-100%" width="200%" height="300%"><feGaussianBlur stdDeviation="26"/></filter>'))

# 15 Low-poly origami bird carrying a card
def tri(p, c): return f'<polygon points="{p}" fill="{c}" stroke="{c}" stroke-width="3" stroke-linejoin="round"/>'
b = "".join(tri(p, c) for p, c in (
    ("500,520 300,190 590,455", "#ffd7a8"), ("500,520 590,455 640,560", "#f7a072"),
    ("395,500 500,520 450,600", "#ef6f6c"), ("500,520 640,560 450,600", "#d9516b"),
    ("395,500 450,600 180,640", "#b83b6e"), ("640,560 590,455 760,330", "#ff8a65"),
    ("760,330 720,400 880,392", "#ffb38a"), ("500,520 420,230 300,190", "#fff0d6"),
    ("500,520 590,455 420,230", "#ffc38b")))
b += '<path d="M490 588 L515 700" stroke="#f4efe6" stroke-width="7" fill="none"/>'
b += '<g transform="translate(515 768) rotate(-8)" filter="url(#s15)"><path d="M-55 -76 H26 L58 -44 V80 H-55 Z" fill="#f4efe6"/>' + bars((-38,-15,8), -58, 14, 36, "#d9516b", 5) + '</g>'
add("Origami courier", "A folded paper bird with the card on a string", icon(15, "url(#ink)", b, lg("ink", (0,"#2b2d6e"), (1,"#141233")) + shadow("s15", 14, 14, .45)))

# 16 1970s stripes
b = "".join(f'<circle cx="100" cy="924" r="{r}" fill="{c}"/>' for r, c in ((700,"#2f4858"),(590,"#33658a"),(480,"#f6ae2d"),(370,"#f26419"),(260,"#d1345b"),(150,"#f4e9cd")))
b += '<g transform="translate(668 340) rotate(45) scale(1.12)" filter="url(#s16)"><path d="M0 -205 C28 -205 40 -170 40 -130 V-60 L215 45 V95 L40 40 V125 L95 170 V205 L0 180 L-95 205 V170 L-40 125 V40 L-215 95 V45 L-40 -60 V-130 C-40 -170 -28 -205 0 -205 Z" fill="#f4e9cd"/></g>'
add("Retro climb-out", "1970s airline stripes", icon(16, "#1d2d3a", b, shadow("s16", 20, 14, .4)))

# 17 Flight path on a contour map
b = ""
for cx, cy, n in ((330,330,7),(760,720,8)):
    for k in range(1, n):
        pts = []
        for i in range(120):
            a = i * math.tau / 120
            r = k*52 + 18*math.sin(3*a + k*.5) + 10*math.sin(5*a)
            pts.append(f"{cx + r*math.cos(a):.0f} {cy + r*math.sin(a):.0f}")
        b += f'<path d="M{" L".join(pts)} Z" fill="none" stroke="#7d9a78" stroke-width="7" opacity="0.55"/>'
b += '<path d="M250 760 C160 560 420 500 520 590 C640 700 500 800 450 680 C380 500 560 260 740 290" fill="none" stroke="#e4572e" stroke-width="34" stroke-linecap="round" stroke-dasharray="2 66"/>'
b += '<path d="M208 718 L292 802 M292 718 L208 802" stroke="#243b35" stroke-width="34" stroke-linecap="round"/>'
b += '<g filter="url(#s17)"><path d="M740 180 C814 180 860 232 860 296 C860 376 740 480 740 480 C740 480 620 376 620 296 C620 232 666 180 740 180 Z" fill="#e4572e"/></g>'
b += '<path d="M706 245 H760 L790 275 V350 H706 Z" fill="#fff6e6"/>' + bars((718,736,754), 258, 11, 28, "#e4572e", 4)
add("Flight map", "A contour map with the flight ending at your footage", icon(17, "#efe8d2", b, shadow("s17", 16, 14, .35)))

# 18 FPV goggles
lens = "M188 430 C188 372 224 352 300 350 H724 C800 352 836 372 836 430 V560 C836 640 790 668 718 668 H636 C580 668 562 598 512 598 C462 598 444 668 388 668 H306 C234 668 188 640 188 560 Z"
b = '<path d="M100 470 H924" stroke="#ff5a36" stroke-width="86"/><path d="M360 352 L322 200 M664 352 L702 200" stroke="#c9ced8" stroke-width="24" stroke-linecap="round"/><circle cx="322" cy="200" r="34" fill="#ff5a36"/><circle cx="702" cy="200" r="34" fill="#ff5a36"/>'
b += f'<g filter="url(#s18)"><path d="{lens}" fill="#e9ecf2" stroke="#e9ecf2" stroke-width="76" stroke-linejoin="round"/></g><g clip-path="url(#lens)">'
b += '<rect x="150" y="300" width="724" height="420" fill="url(#sky18)"/><circle cx="640" cy="488" r="66" fill="#fff3b0"/>'
b += '<path d="M150 560 L300 470 L420 540 L560 450 L700 545 L874 480 V720 H150 Z" fill="#4b2a6b"/><path d="M150 610 Q512 520 874 610 V720 H150 Z" fill="#1c1240"/>'
b += '<path d="M486 720 L506 555 H518 L538 720 Z" fill="#ffb347" opacity="0.9"/><path d="M250 350 L360 350 L250 640 H170 Z" fill="#fff" opacity="0.14"/></g>'
b += f'<path d="{lens}" fill="none" stroke="#171922" stroke-width="16"/>'
add("FPV goggles", "A sunset seen in the goggles", icon(18, "url(#slate)", b,
    lg("slate", (0,"#343846"), (1,"#14161d")) + lg("sky18", (0,"#3b2d8f"), (0.55,"#e8508a"), (1,"#ffb05c")) + f'<clipPath id="lens"><path d="{lens}"/></clipPath>' + shadow("s18", 30, 26, .5)))

# 19 Monogram: a P cut from an SD card
b = '<path d="M290 190 H640 L780 330 V520 C780 640 690 700 580 700 H470 V834 H290 Z" fill="#ff4f2e"/>'
b += '<rect x="470" y="390" width="140" height="170" rx="50" fill="#f3efe6"/>' + bars((338,414,490,566), 232, 50, 104, "#f3efe6", 14)
add("P card", "A bold monogram: the letter P shaped from an SD card", icon(19, "#f3efe6", b))

# 20 Pixel art
art = ["................", ".aaaa......aaaa.", "...b........b...", "..bbb......bbb..", "....cc....cc....", ".....cccccc.....",
       "......cddc......", ".....cccccc.....", "....cc.cc.cc....", ".......e........", ".......e........", ".....ffff.......",
       ".....fgfgf......", ".....ffffff.....", ".....ffffff.....", "................"]
cols = {"a":"#8ff7ff","b":"#ffffff","c":"#ff5d8f","d":"#1b1035","e":"#c9c3e6","f":"#ffd84d","g":"#1b1035"}
random.seed(7)
b = "".join(f'<rect x="{random.randrange(130,890,24)}" y="{random.randrange(130,890,24)}" width="12" height="12" fill="#fff" opacity="{random.choice((.25,.5,.8))}"/>' for _ in range(46))
p = 46
b += "".join(f'<rect x="{144+x*p}" y="{150+y*p}" width="{p+1}" height="{p+1}" fill="{cols[ch]}"/>' for y, row in enumerate(art) for x, ch in enumerate(row) if ch != ".")
add("Pixel drone", "8-bit drone with its cargo", icon(20, "url(#night20)", b, lg("night20", (0,"#2a1a5e"), (1,"#120a2b"))))

for i, (name, note, s) in enumerate(out, 11):
    open(f"icon-{i}.svg", "w").write(s)
open("names.txt", "w").write("\n".join(n for n, _, _ in out))
open("notes.txt", "w").write("\n".join(n for _, n, _ in out))
