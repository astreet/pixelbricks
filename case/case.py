"""Back cover for the 128x64 P2.5 panel: two halves (Prusa Mini+ bed is 180x180), shelf cradles, fit-test pieces.

Run: .venv/bin/python case.py   ->  stl/*.stl (already turned over for printing: outer face on the bed) + preview PNGs.

Coordinates are the BACK of the panel as it hangs, looked at from behind: x 0..320 left to right, y 0..160 bottom to
top, z up out of the back with z = 0 on the top of the panel's plastic struts. The Waveshare board is at the x = 0 end
(left from behind, right from the front), with the flash port in that wall; the power input and the switch are in the
x = 320 wall (left from the front). Measurements in Dimens.md.
Values marked CHECK are read off a photo, not measured: the fit-test prints are there to check them first.
"""
from pathlib import Path

import numpy as np
from manifold3d import CrossSection, Manifold

OUT = Path(__file__).parent / "stl"

# panel
PW, PH = 320.0, 160.0
EDGE = 10.75                       # screw hole centre to the panel's outer edge
LONG_X = (36.5, 128.25, 191.75, 283.5)     # holes along the top and bottom edges; fit test: middle four exact, outer four ~2 mm further out
SHORT_Y = (37.25, 122.75)          # holes on the two ends: 85.5 apart (fit test and photo), centred
SLOT = 2.0                         # long-edge holes are slots +-2 mm in x: Dimens says hole 1 is 36.75 from the end, symmetry says 38.25
INSERT_DEPTH = 6.0                 # CHECK: usable thread depth in the brass inserts

# cover
INSET = 0.5                        # cover stops short of the panel edge so it can't be seen from the front
T = 2.4                            # back and wall thickness
IH = 22.5                          # inside height: the switch body (20 mm, under a 22.5 mm lip) on the end wall sets it
H = IH + T                         # 28.4: total depth = 14 (panel) + 28.4
SEAM = PW / 2                      # halves meet over the 24 mm middle strut
BOSS_D, HOLE_D, HEAD_D = 10.6, 4.5, 8.4     # M4 heads: 7.6 was barely enough in the slots and too tight in round holes (prints undersize)
FLOOR = 4.0                        # plastic under each screw head: screw = FLOOR + thread engagement (M4x10)

# left end from the front (x = 320 here)
ROCKER = dict(y=55.0, z=H / 2, d=20.0)             # fits (fit test); lip is 22.5; centred in the wall's depth
# PD trigger (28 x 11.3 PCB, 12 tall at the screw terminal): lies flat on a shelf parallel to the bottom wall, USB-C
# against the end wall, so the plug goes in flat when the panel stands
TRIGGER = dict(l=28.0, w=11.3, z0=H / 2 - 11.3 / 2, port_y=22.0, port_h=3.2)   # port centred in the wall's depth; port_h: PCB underside to the middle of the USB-C (measured)
TRIG_PCB_Y = TRIGGER["port_y"] - TRIGGER["port_h"]                 # top of the shelf
USBC = dict(y=TRIGGER["port_y"], z=TRIGGER["z0"] + TRIGGER["w"] / 2, w=7.0, h=11.0)   # cut for the cable's overmould

# board end, x = 0 here
FLASH = dict(y=71.5, z=7.0, w=26.0, h=10.0)        # both of the board's USB-C ports (fit test lined up, at 160 - 71.5 on the other end); closed by flash_plug()

# inside, hanging from the back (components sit on 4 mm tie bridges)
BUCK = dict(x=205.0, y=38.0, ears=53.0)           # 46 x 32 x 18, ears on the 46 ends, holes 4 mm and 53 apart
# Inline ATC fuse holder (41.5 over the wire stubs x 36 x 13.5, measured): a ~30 mm wide base (fit_fuse's pocket fitted)
# with an 8 mm round wire stub on each side, centred in the thickness, and a cap that pulls off along its length. It lies
# flat on the back, base end down, so the cap pulls off upward into free space; each stub snaps into a C clip. On the
# tether side only ~2 mm of stub next to the body is free, so that clip is thin (put the tether side there: the holder
# can lie either face up). stub_y is read off a photo: CHECK with fit_fuse.
FUSE = dict(x=261.0, y0=22.0, base_w=30.0, t=13.5, stub_d=8.0, stub_y=4.5)   # y0: the base's end face; stub_y: stub centre from it
FUSE_CLIP_W = (1.8, 4.0)                            # clip widths along the stub: tether side (x-), plain side (x+)
FUSE_CLIP_RING = 1.6                                # ring wall
FUSE_CLIP_GRIP = 0.2                                # how far each arm reaches past the stub's widest point (fit_fuse #3, 0.2, chosen 2026-12-05). 0.7 snapped both arms
                                                    # (they bend across the layer lines)
# Tie points for the panel's spare power leads and second connector, which fold over from its middle connector
# (x ~175, y ~82) into the empty left half. Clear of the seam splice (x 150..170) and the keyhole pocket.
BUNDLE_TIES = ((138.0, 80.0, "y"), (110.0, 80.0, "y"), (110.0, 50.0, "x"), (110.0, 110.0, "x"))
# Wago lever connectors (18.5 x 18.5 x 8): one press-fit pocket each, no ties, so the levers stay free to open and close
# with the connector in place. Each pocket has its own two walls (3 mm apart from the next), gripping the sides below the
# levers; the wire-entry end and the lever-hinge end are open.
WAGO = 18.8                                         # 3-port (221-413) pocket width: 18.5 body + 0.3
WAGO2 = 13.4                                        # 2-port (221-412) pocket width: 13.1 body (measured) + 0.3
WAGO_WALL, WAGO_GAP = 1.6, 3.0
WAGO_WALL_H = 3.5                                   # below the levers: they open with the connector seated (fit_wago)
WAGO_WALL_L = 12.0                                  # walls grip the middle of each side, clear of both ends
WAGO_RIB = 0.6                                      # crush ribs stand this far proud of each wall: 0.6, the tightest of fit_wago's three, held best
WAGO_X0, WAGO_Y = 173.0, 73.0               # three 3-port pockets, 3 mm clear of the seam splice (to x 170)
WAGO2_X0, WAGO2_Y = 252.0, 100.0            # three 2-port pockets, between the keyhole pocket and the end wall
KEYHOLES = ((80.0, 118.0), (240.0, 118.0))


def box(x0, y0, z0, x1, y1, z1):
    return Manifold.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0))


def cyl(x, y, z0, z1, d, seg=48):
    return Manifold.cylinder(z1 - z0, d / 2, circular_segments=seg).translate((x, y, z0))


def union(parts):
    return Manifold.batch_boolean(parts, manifold3d.OpType.Add) if parts else Manifold()


def stadium_x(x0, x1, y, w, z0, z1):
    """Slot along x, rounded ends, w wide."""
    return Manifold.batch_hull([cyl(x0, y, z0, z1, w), cyl(x1, y, z0, z1, w)])


def stadium_y(x, y0, y1, w, z0, z1):
    """Slot along y, rounded ends, w wide."""
    return Manifold.batch_hull([cyl(x, y0, z0, z1, w), cyl(x, y1, z0, z1, w)])


def wall_cut_x(y, z, w, h, r=None, end=PW):
    """Rounded rectangle through the end wall at x = end (0 or 320), centred (y, z)."""
    r = min(r or h / 2, w / 2, h / 2)
    pts = []
    for cy, cz in ((y - w / 2 + r, z - h / 2 + r), (y + w / 2 - r, z - h / 2 + r), (y + w / 2 - r, z + h / 2 - r), (y - w / 2 + r, z + h / 2 - r)):
        pts.append(Manifold.cylinder(20, r, circular_segments=32).rotate((0, 90, 0)).translate((end - 10, cy, cz)))
    return Manifold.batch_hull(pts)


def tie_bridge(x, y, along="y"):
    """A 4 mm block under a component with a 3.6 x 2 tunnel at the back for a cable tie."""
    if along == "y":
        b = box(x - 3, y - 5, IH - 4, x + 3, y + 5, IH)
        return b - box(x - 1.8, y - 6, IH - 2, x + 1.8, y + 6, IH)
    b = box(x - 5, y - 3, IH - 4, x + 5, y + 3, IH)
    return b - box(x - 6, y - 1.8, IH - 2, x + 6, y + 1.8, IH)


def holes():
    """(x, y, slotted) for the 12 inserts."""
    e = EDGE + 0.5                                       # fit test: the long-edge inserts sit 0.5 further in than measured
    out = [(x, e, True) for x in LONG_X] + [(x, PH - e, True) for x in LONG_X]
    out += [(EDGE, y, False) for y in SHORT_Y] + [(PW - EDGE, y, False) for y in SHORT_Y]
    return out


def shell(x0, x1):
    """Open tray from x0 to x1: back at z IH..H, walls down to z 0 on the three outside edges (none at the seam)."""
    outer = box(x0, INSET, 0, x1, PH - INSET, H)
    lo = x0 + T if x0 <= INSET else x0 - 1
    hi = x1 - T if x1 >= PW - INSET else x1 + 1
    return outer - box(lo, INSET + T, -1, hi, PH - INSET - T, IH)


def dovetails(sign):
    """Puzzle tabs in the back, across the seam: sign +1 = tabs (left half), -1 = sockets (right half, 0.2 bigger)."""
    g = 0.0 if sign > 0 else 0.2
    out = []
    for y in (30.0, 80.0, 130.0):
        cs = CrossSection([[(SEAM - 1, y - 4 - g), (SEAM + 8 + g, y - 6 - g), (SEAM + 8 + g, y + 6 + g), (SEAM - 1, y + 4 + g)]])
        out.append(Manifold.extrude(cs, T + (0 if sign > 0 else 2)).translate((0, 0, IH if sign > 0 else IH - 1)))
    return union(out)


def bosses(x0, x1):
    add, cut = [], []
    for x, y, slotted in holes():
        if not x0 <= x <= x1:
            continue
        s = SLOT if slotted else 0
        add.append(stadium_x(x - s, x + s, y, BOSS_D, 0, H))
        cut.append(stadium_x(x - s, x + s, y, HOLE_D, -1, H + 1))
        cut.append(stadium_x(x - s, x + s, y, HEAD_D, FLOOR, H + 1))
    return add, cut


def keyhole(x, y):
    """Hangs on a screw: head goes in the big hole, panel drops 10 mm. A capped pocket inside keeps wires off the head."""
    pocket = box(x - 8, y - 9, IH - 7, x + 8, y + 18, IH) - box(x - 6, y - 7, IH - 5, x + 6, y + 16, IH + 1)
    cut = cyl(x, y, IH - 1, H + 1, 9.0) + stadium_y(x, y, y + 10, 4.6, IH - 1, H + 1)
    return pocket, cut


def vents(x0, x1):
    """Slots in the top and bottom walls of the right half (the buck sits flat on the back, so none behind it)."""
    cut = []
    for x in np.arange(176.0, 296.0, 8.0):
        if x0 < x < x1:
            for y in (INSET - 1, PH - INSET - T - 1):
                cut.append(box(x - 1.25, y, 6, x + 1.25, y + T + 2, IH - 4))
    return cut


def right_end():
    """Cuts and holders for the power input and the switch, on the x = 320 wall."""
    cut = [wall_cut_x(USBC["y"], USBC["z"], USBC["w"], USBC["h"], 2.5),
           Manifold.cylinder(20, ROCKER["d"] / 2, circular_segments=96).rotate((0, 90, 0)).translate((PW - 10, ROCKER["y"], ROCKER["z"]))]
    # trigger: a shelf hanging from the back; a lip at the PCB's inner end takes the push of plugging in, one along the
    # back edge sets its depth, and ties go round PCB and shelf over the DIP switch (the shelf ends at the PCB's edge)
    wall = PW - INSET - T
    face = PW - INSET - 1.2                            # the wall is thinned to 1.2 round the port, from inside
    x0 = face - 0.2 - TRIGGER["l"]                     # inner end of the PCB; the socket is flush with the PCB's end, so a
    y, z0, z1 = TRIG_PCB_Y, TRIGGER["z0"], TRIGGER["z0"] + TRIGGER["w"] + 0.3   # plug's body goes 0.4 into the hole
    cut.append(box(wall - 1, y - 0.2, z0 - 0.25, face, TRIGGER["port_y"] + 2.2, z1 - 0.05))
    # the PCB sits between two lips, 0.25 mm play across its 11.3 mm width (the first version had only the back one)
    lip0, lip1 = z0 - 0.1, z0 + TRIGGER["w"] + 0.15
    shelf = box(x0 - 1.6, y - 2, lip0 - 1.2, wall, y, IH)
    shelf += box(x0 - 1.6, y, lip0 - 1.2, x0, y + 1.4, IH)   # backstop, below the terminal's wire entries
    shelf += box(x0, y, lip1, wall, y + 1.4, lip1 + 1.2)     # back lip
    shelf += box(x0, y, lip0 - 1.2, wall, y + 1.4, lip0)     # front lip, on the panel side
    for x in (x0 + 11, x0 + 17):                       # tie slots, between the lip and the back
        shelf -= box(x - 1.8, y - 3, z1 + 1.6, x + 1.8, y + 3, z1 + 3.6)
    return [shelf], cut


BUCK_PAD = 2.6     # extra plastic under each ear, so a screw head can sit flush in the 2.4 mm back


def buck_screws():
    """The buck lies on the inside of the back, held by its ears: M3 socket or pan heads sunk flush from outside
    (head up to 6 mm wide, 3 mm tall), nuts inside. Returns (pads to add, holes to cut)."""
    add, cut = [], []
    for dx in (-BUCK["ears"] / 2, BUCK["ears"] / 2):
        x = BUCK["x"] + dx
        add.append(cyl(x, BUCK["y"], IH - BUCK_PAD, IH, 10.0, 48))
        cut.append(cyl(x, BUCK["y"], IH - BUCK_PAD - 1, H + 1, 3.4, 32))
        cut.append(cyl(x, BUCK["y"], H - 3.2, H + 1, 6.4, 48))
    return add, cut


def fuse_clip(x0, x1, yc, zc, grip=FUSE_CLIP_GRIP):
    """A C clip from x0 to x1 round a stub along x centred (yc, zc), hanging from the back and open toward the panel.
    It wraps only just past half way: the arms reach `grip` past the stub's widest point, so they barely flex."""
    r = FUSE["stub_d"] / 2 + 0.1
    R = r + FUSE_CLIP_RING
    rod = lambda rad, a, b: Manifold.cylinder(b - a, rad, circular_segments=64).rotate((0, 90, 0)).translate((a, yc, zc))
    body = rod(R, x0, x1) + box(x0, yc - R, zc, x1, yc + R, IH)     # ring, filled up to the back
    body -= rod(r, x0 - 1, x1 + 1)
    mouth = 2 * (FUSE["stub_d"] / 2 - grip)
    body -= box(x0 - 1, yc - mouth / 2, zc - R - 1, x1 + 1, yc + mouth / 2, zc)   # the mouth
    return body


def fuse_cradle():
    """Two C clips the holder's wire stubs snap into, the body lying flat on the back between them."""
    x, hw = FUSE["x"], FUSE["base_w"] / 2 + 0.2
    yc, zc = FUSE["y0"] + FUSE["stub_y"], IH - FUSE["t"] / 2
    thin, wide = FUSE_CLIP_W
    return fuse_clip(x - hw - thin, x - hw, yc, zc) + fuse_clip(x + hw, x + hw + wide, yc, zc)


def wago_pocket(x, y, rib=WAGO_RIB, w=WAGO):
    """Two walls hanging from the back either side of a connector centred (x, y), wire entry and lever hinge facing +-y.
    Two crush ribs on each wall's inner face hold it; they taper to nothing over the first 1.5 mm as a lead-in."""
    z0 = IH - WAGO_WALL_H                     # the open edge (the back is at IH)
    out = []
    for sx in (-1, 1):
        face = x + sx * w / 2
        wx = (face, face + sx * WAGO_WALL)
        out.append(box(min(wx), y - WAGO_WALL_L / 2, z0, max(wx), y + WAGO_WALL_L / 2, IH))
        for dy in (-3.5, 3.5):
            rr = 1.0                          # rib radius; its centre sits so it stands `rib` proud of the face
            cx = face + sx * (rr - rib)
            lead = Manifold.cylinder(1.5, rr - rib, rr, circular_segments=24).translate((cx, y + dy, z0))
            out.append(lead + cyl(cx, y + dy, z0 + 1.5, IH, 2 * rr, 24))
    return union(out)


def wago_x(i, w=WAGO, x0=WAGO_X0):
    return x0 + WAGO_WALL + w / 2 + i * (w + 2 * WAGO_WALL + WAGO_GAP)


def holders():
    add = [fuse_cradle()]
    add += [wago_pocket(wago_x(i), WAGO_Y) for i in range(3)]
    add += [wago_pocket(wago_x(i, WAGO2, WAGO2_X0), WAGO2_Y, w=WAGO2) for i in range(3)]
    return add


def fit_wago():
    """A 2.4 mm strip with three pockets, ribs 0.3 / 0.45 / 0.6 proud: press a connector into each, keep the one that holds
    without a fight and open the levers in it (~25 min)."""
    xs = [wago_x(i) for i in range(3)]
    plate = box(xs[0] - WAGO / 2 - WAGO_WALL - 3, WAGO_Y - 13, IH, xs[-1] + WAGO / 2 + WAGO_WALL + 3, WAGO_Y + 13, H)
    return union([plate] + [wago_pocket(x, WAGO_Y, r) for x, r in zip(xs, (0.3, 0.45, 0.6))])


def fit_wago2():
    """The same for the 2-port connectors (~15 min): checks the width, ribs 0.5 / 0.6 / 0.7 (0.6 was best on 3-port)."""
    xs = [wago_x(i, WAGO2, 0) for i in range(3)]
    plate = box(xs[0] - WAGO2 / 2 - WAGO_WALL - 3, -13, IH, xs[-1] + WAGO2 / 2 + WAGO_WALL + 3, 13, H)
    return union([plate] + [wago_pocket(x, 0, r, WAGO2) for x, r in zip(xs, (0.5, 0.6, 0.7))])


FUSE_FIT_GRIPS = (0.0, 0.1, 0.2, 0.35, 0.5)


def fit_fuse():
    """Five single clips in a column, arms reaching 0 / 0.1 / 0.2 / 0.35 / 0.5 past the stub (~15 min), numbered 1-5 beside them
    on the clip side: press one stub into each, keep the one that clicks in without stress and holds. Its grip goes in
    FUSE_CLIP_GRIP."""
    zc, w, step, px = IH - FUSE["t"] / 2, 4.0, 15.0, 0.8
    R = FUSE["stub_d"] / 2 + 0.1 + FUSE_CLIP_RING
    n = len(FUSE_FIT_GRIPS)
    plate = box(-4, -R - 3, IH, w + 10, (n - 1) * step + R + 3, H)
    out = [plate]
    for i, g in enumerate(FUSE_FIT_GRIPS):
        yc = i * step
        out.append(fuse_clip(0, w, yc, zc, g))
        # raised on the clip side, right of the clip; mirrored in x so it reads looking at that side
        digit = glyph_solid(str(i + 1), 0, 0.6 + 0.01).scale((-px, px, 1)).mirror((0, 0, 1))
        out.append(digit.translate((w + 3 + 3 * px, yc + 2.5 * px, IH + 0.01)))
    return union(out)


def seam_splice():
    """A U glued inside across the seam, 10 mm onto each half: the 2 mm strip holds the two backs flush (the dovetails alone
    let them step) and its two 1.6 mm flanges do the same for the top and bottom walls. Printed strip down, flanges up."""
    y0, y1 = INSET + T + 0.15, PH - INSET - T - 0.15
    strip = box(SEAM - 10, y0, IH - 2.0, SEAM + 10, y1, IH)
    flanges = [box(SEAM - 10, y0, 3.0, SEAM + 10, y0 + 1.6, IH), box(SEAM - 10, y1 - 1.6, 3.0, SEAM + 10, y1, IH)]
    return union([strip] + flanges)


def half(which):
    x0, x1 = (INSET, SEAM) if which == "left" else (SEAM, PW - INSET)
    body = shell(x0, x1)
    add, cut = bosses(x0, x1)
    for x, y in KEYHOLES:
        if x0 < x < x1:
            p, c = keyhole(x, y)
            add.append(p)
            cut.append(c)
    cut += vents(x0, x1)
    if which == "left":
        add.append(dovetails(+1))
        add += [tie_bridge(x, y, along) for x, y, along in BUNDLE_TIES]
        cut.append(wall_cut_x(FLASH["y"], FLASH["z"], FLASH["w"], FLASH["h"], 3, end=0))
        cut += port_labels()
    else:
        cut.append(dovetails(-1))
        a, c = right_end()
        add += a
        cut += c
        add += holders()
        a, c = buck_screws()
        add += a
        cut += c
    body = union([body] + add)
    return body - union(cut)


def easel():
    """Shelf stand, print two: its peg goes into a keyhole like a wall screw, so the panel stands on the shelf with the
    easel behind it. Drawn as printed: the side profile on the bed (x = behind the cover, y = up), 12 mm thick."""
    peg_y = KEYHOLES[0][1] + 10                     # the top of the keyhole slot, with the panel standing on the shelf
    post = box(0, 0, 0, 8, peg_y + 8, 12)
    base = box(0, 0, 0, 75, 6, 12)
    brace = Manifold.extrude(CrossSection([[(8, peg_y - 44), (56, 6), (70, 6), (8, peg_y - 30)]]), 12)
    neck = Manifold.cylinder(T + 0.4, 2.1, circular_segments=32).rotate((0, -90, 0)).translate((0, peg_y, 4.2))
    head = Manifold.cylinder(2.0, 4.2, circular_segments=48).rotate((0, -90, 0)).translate((-(T + 0.4), peg_y, 4.2))
    return union([post, base, brace, neck, head])


def rounded_rect(w, h, r, t):
    """w x h rounded rectangle centred on the origin in xy, t thick."""
    return Manifold.batch_hull([cyl(sx * (w / 2 - r), sy * (h / 2 - r), 0, t, 2 * r, 32) for sx in (-1, 1) for sy in (-1, 1)])


FLASH_CLICK = 0.25     # ridge height: of 0.25 / 0.4 / 0.55 / 0.7 / 0.85 only 0.25 went in, and it holds well


def flash_plug(click=FLASH_CLICK, number=None):
    """Snap-in cover for the flash slot: a 1.2 mm flange outside (fingernail notch at one end) and a hollow tongue whose
    long sides flex; a ridge `click` mm proud at the tip snaps in behind the inside of the wall. Printed flange down."""
    w, h, r, c = FLASH["w"], FLASH["h"], 3.0, 0.1
    flange = rounded_rect(w + 3, h + 3, r + 1.5, 1.2)
    flange -= box(w / 2 - 1, -2.5, 0.6, w / 2 + 3, 2.5, 2)          # notch on the flange's wall side, at one end
    L = T + 1.0                                                     # tongue reaches 1 mm past the inside of the wall
    tongue = rounded_rect(w - 2 * c, h - 2 * c, r - c, L) - rounded_rect(w - 2 * c - 2, h - 2 * c - 2, r - c - 1, L + 1).translate((0, 0, -0.5))
    tongue = tongue.translate((0, 0, 1.2))
    z0 = 1.2 + T + 0.1                                              # just behind the wall
    ridges = []
    for sy in (-1, 1):
        y = sy * (h / 2 - c)
        base = box(-6, min(y, y + sy * click), z0, 6, max(y, y + sy * click), z0 + 0.2)
        tip = box(-6, min(y, y - sy * 0.01), 1.2 + L - 0.01, 6, max(y, y - sy * 0.01), 1.2 + L)
        ridges.append(Manifold.batch_hull([base, tip]))
    marks = []
    if number is not None:     # raised on the floor inside the hollow tongue: seen in the hand, hidden once fitted
        px = LABEL_PX
        marks.append(glyph_solid(str(number), 1.2 - 0.01, 1.8).scale((px, px, 1)).translate((-1.5 * px, 2.5 * px, 0)))
    return union([flange, tongue] + ridges + marks)


# 3x5 pixel letters (the panel's own look), engraved beside the flash slot: which of the board's ports is which
GLYPHS = {"P": ("111", "101", "111", "100", "100"), "W": ("10001", "10001", "10101", "10101", "01010"),
          "R": ("110", "101", "110", "101", "101"), "U": ("101", "101", "101", "101", "111"),
          "S": ("111", "100", "111", "001", "111"), "B": ("110", "101", "110", "101", "110"),
          "1": ("010", "110", "010", "010", "111"), "2": ("111", "001", "111", "100", "111"),
          "3": ("111", "001", "111", "001", "111"), "4": ("101", "101", "111", "001", "001"),
          "5": ("111", "100", "111", "001", "111")}
PIX_OVERLAP = 0.01                                  # of a pixel: see glyph_solid
LABEL_PX, LABEL_DEPTH = 0.8, 0.6                    # 0.8 mm pixels: two 0.4 mm lines each
PORT_LABELS = (("PWR", FLASH["y"] + FLASH["w"] / 4), ("USB", FLASH["y"] - FLASH["w"] / 4))   # power port on top, USB below


def glyph_solid(ch, z0, z1):
    """One letter as a solid, x right and y up, its top-left at the origin and 1 unit per pixel (scale it afterwards).
    Neighbouring pixels overlap by PIX_OVERLAP: pixels that only touch are kept apart by the union, which leaves edges
    shared by four faces (slicers report them as open edges)."""
    rows, e = GLYPHS[ch], PIX_OVERLAP
    return union([box(c - e, -(r + 1) - e, z0, c + 1 + e, -r + e, z1)
                  for r, row in enumerate(rows) for c, bit in enumerate(row) if bit == "1"])


def port_labels():
    """Cuts in the outside of the x = 0 end wall. Read from outside, up is +y and the text runs along +z (front to back),
    starting just behind the slot."""
    out, px = [], LABEL_PX
    for text, yc in PORT_LABELS:
        z = FLASH["z"] + FLASH["h"] / 2 + 1.5
        top = yc + 2.5 * px
        for ch in text:
            # on this wall the letter's right is +z and its up is +y; the cut goes from outside into the wall along x
            rows = GLYPHS[ch]
            e = PIX_OVERLAP
            g = union([box(-1, -(r + 1) - e, c - e, INSET + LABEL_DEPTH, -r + e, c + 1 + e)
                       for r, row in enumerate(rows) for c, bit in enumerate(row) if bit == "1"])
            out.append(g.scale((1, px, px)).translate((0, top, z)))
            z += (len(GLYPHS[ch][0]) + 1) * px
    return out


def fit_end():
    """The x = 320 end of the right half: checks the switch, the power USB-C cut and the two end inserts (~1 h)."""
    return half("right") ^ box(290, -1, -1, PW + 1, PH + 1, H + 1)


def fit_holes():
    """A 1.2 mm frame of the whole panel with every hole: lay it on the back and check all 12 line up (~40 min, two halves)."""
    ring = box(INSET, INSET, 0, PW - INSET, PH - INSET, 1.2) - box(20, 20, -1, PW - 20, PH - 20, 2)
    cut = []
    for x, y, slotted in holes():
        s = SLOT if slotted else 0
        cut.append(stadium_x(x - s, x + s, y, HOLE_D, -1, 3))
        cut.append(cyl(x, y, -1, 3, 1.2, 12))   # centre mark: should sit over the middle of the insert
    ring = ring - union(cut)
    return ring ^ box(0, 0, -1, SEAM, PH, 3), ring ^ box(SEAM, 0, -1, PW, PH, 3)


def for_print(m):
    """Outer face (z = top) down on the bed, moved to the origin."""
    m = m.rotate((180, 0, 0))
    lo = m.bounding_box()[:3]
    return m.translate((-lo[0], -lo[1], -lo[2]))


def write_stl(m, path):
    mesh = m.to_mesh()
    v = np.asarray(mesh.vert_properties)[:, :3].astype(np.float32)
    t = np.asarray(mesh.tri_verts)
    tri = v[t]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    rec = np.zeros(len(t), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"], rec["v"] = n, tri
    with open(path, "wb") as f:
        f.write(b"pixelbricks case".ljust(80, b" "))
        f.write(np.uint32(len(t)).tobytes())
        f.write(rec.tobytes())


import manifold3d  # noqa: E402  (OpType)

if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    left, right = half("left"), half("right")
    hl, hr = fit_holes()
    parts = {"cover_left": left, "cover_right": right, "easel": easel(), "fit_end": fit_end(),
             "flash_plug": flash_plug(FLASH_CLICK),
             "fit_holes_left": hl, "fit_holes_right": hr, "fit_wago": fit_wago(),
             "fit_wago2": fit_wago2(), "seam_splice": seam_splice(),
             "fit_fuse": fit_fuse()}
    for name, m in parts.items():
        assert m.status() == manifold3d.Error.NoError, name
        p = for_print(m) if not name.startswith(("easel", "flash_plug")) else m.translate([-v for v in m.bounding_box()[:3]])
        size = np.subtract(p.bounding_box()[3:], p.bounding_box()[:3])
        assert size[0] <= 180 and size[1] <= 180, (name, size)
        write_stl(p, OUT / f"{name}.stl")
        print(f"{name:16s} {size[0]:6.1f} x {size[1]:6.1f} x {size[2]:5.1f} mm  {m.volume() / 1000:6.1f} cm3")
    from render import render
    panel = box(0, 0, -14, PW, PH, 0)
    render([(panel, "#333333"), (left, "#e8e2d6"), (right, "#c9d6e3")], OUT / "assembled.png", 40, -25, title="back, assembled")
    render([(right, "#c9d6e3")], OUT / "right_inside.png", -60, -20, title="right half, inside")
    render([(right ^ box(240, -1, -1, 330, 170, 40), "#c9d6e3")], OUT / "left_end.png", 20, -75, title="end with the ports")
    render([(right ^ box(270, -1, -1, 330, 45, 40), "#c9d6e3")], OUT / "trigger.png", -50, -60, title="trigger shelf, inside")
    render([(right ^ box(160, 50, -1, 320, 120, 40), "#c9d6e3")], OUT / "wago.png", -55, -25, title="wago pockets, inside")
    render([(right ^ box(230, 0, -1, 300, 70, 40), "#c9d6e3")], OUT / "fuse.png", -55, -25, title="fuse cradle, inside")
    render([(left, "#e8e2d6")], OUT / "left_inside.png", -60, -20, title="left half, inside")
    render([(fit_wago(), "#c9d6e3")], OUT / "fit_wago.png", -55, -25, title="fit_wago (ribs 0.3 / 0.45 / 0.6)")
    render([(easel(), "#e8e2d6")], OUT / "easel.png", 90, 0, title="easel, as printed")
    render([(right.rotate((0, -90, 0)), "#c9d6e3")], OUT / "end_wall.png", 90, 90, title="power end wall, outside")
    render([(left.rotate((0, 90, 0)), "#e8e2d6")], OUT / "board_end_wall.png", 90, 90, title="board end wall, outside")
    render([(left, "#e8e2d6"), (right, "#c9d6e3")], OUT / "back.png", 90, 0, title="back, straight on")
