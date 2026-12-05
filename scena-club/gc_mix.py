"""
Glitch Club intro - "the sign switches on": relights the still render in the compositor.

The master render saved one linear EXR per light group (out/passes/Sky_0001.exr, Arch_0001.exr, L0..L9_0001.exr).
Light is additive, so every frame of the intro is  Sky + Arch*a(t) + sum(L_i * f_i(t)),  with a slow 2D push-in,
a little lens dispersion on every "tick" and the same bloom / AgX view transform as the stills. No 3D render needed.

  Blender -b -P gc_mix.py -- --pct 100                                  4.0 s (120 frames) -> out/intro2
  Blender -b -P gc_mix.py -- --pct 100 --hold 45 --zoom1 0.945 --dir intro3   5.5 s: the lit sign holds 1.5 s longer
  ... --glitch 1                                                          the word "Glitch" stutters once at 3.97 s
"""
import argparse, math, os, sys
import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--pct", type=int, default=100)
ap.add_argument("--fstart", type=int, default=1)
ap.add_argument("--fend", type=int, default=0)             # 0 = last frame
ap.add_argument("--fstep", type=int, default=1)
ap.add_argument("--exposure", type=float, default=0.0)
ap.add_argument("--zoom0", type=float, default=0.75)     # 0.75 = whole 2560x1440 master inside 1920x1080
ap.add_argument("--zoom1", type=float, default=0.93)
ap.add_argument("--hold", type=int, default=0)             # extra frames with the sign lit, before the fade-out
ap.add_argument("--glitch", type=int, default=0)           # 1 = the word "Glitch" stutters once during the hold
ap.add_argument("--dir", default="")                       # output folder inside out/
args, _ = ap.parse_known_args(argv)
FPS = 30
NF = 120 + max(0, args.hold)
FADE0 = NF - (12 if args.hold <= 0 else 16)                # first frame of the fade to black
if args.fend <= 0:
    args.fend = NF
here = os.path.dirname(os.path.abspath(__file__))
pdir = os.path.join(here, "out", "passes")

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam")); scene.collection.objects.link(cam); scene.camera = cam
r = scene.render
r.resolution_x, r.resolution_y, r.resolution_percentage = 1920, 1080, args.pct
r.fps = FPS; scene.frame_start, scene.frame_end, scene.frame_step = args.fstart, args.fend, args.fstep
for vt in ("AgX", "Filmic"):
    try:
        scene.view_settings.view_transform = vt; break
    except TypeError:
        continue
for look in ("AgX - Punchy", "Punchy"):
    try:
        scene.view_settings.look = look; break
    except TypeError:
        continue

scene.use_nodes = True
ct = scene.node_tree
for n in list(ct.nodes):
    ct.nodes.remove(n)


def image_node(name):
    path = os.path.join(pdir, name + "_0001.exr")
    if not os.path.exists(path):
        raise SystemExit("missing pass " + path)
    n = ct.nodes.new("CompositorNodeImage"); n.image = bpy.data.images.load(path)
    return n.outputs[0]


def key(sock, frame, value):
    sock.default_value = value
    sock.keyframe_insert("default_value", frame=frame)


IGN = [46 + 2 * i for i in range(10)]          # ignition frame of each letter (1.50 s ... 2.10 s), one every 2 frames
HIT = 64                                       # last letter on: the big hit at 2.10 s
PRE = {(3, 20): 0.5, (3, 21): 0.1, (3, 22): 0.35, (7, 30): 0.45, (7, 31): 0.15, (0, 36): 0.5, (0, 37): 0.2,
       (5, 40): 0.3, (8, 42): 0.4, (1, 43): 0.25}   # the tubes "struggle" before they catch
SEQ = [1.8, 0.2, 1.35, 0.55, 1.15]


GL = 120                                       # the glitch: frame 120 = 3.97 s, 7 frames, only the letters of "Glitch"
GSEQ = [[0.20, 0.90, 0.10, 0.30, 0.80, 0.15],
        [1.20, 0.10, 0.90, 0.05, 0.20, 1.10],
        [0.04, 0.04, 0.04, 0.04, 0.04, 0.04],
        [0.05, 0.60, 0.05, 1.30, 0.05, 0.40],
        [1.45, 1.45, 1.45, 1.45, 1.45, 1.45],
        [0.70, 0.70, 0.70, 0.70, 0.70, 0.70],
        [1.15, 1.15, 1.15, 1.15, 1.15, 1.15]]
GLITCH = bool(args.glitch) and NF >= GL + 20


def letter_factor(i, f):
    if GLITCH and i < 6 and 0 <= f - GL < len(GSEQ):
        return GSEQ[f - GL][i]
    if f < IGN[i]:
        v = PRE.get((i, f), 0.0) + (0.04 if 38 <= f < IGN[i] and f % 2 == 0 else 0.0)
    else:
        k = f - IGN[i]
        v = SEQ[k] if k < len(SEQ) else 1.0
    if f >= HIT:
        v *= 1.0 + 0.8 * math.exp(-(f - HIT) / 3.0)                       # flash on the hit
        c = 65.5 + i * (22.5 / 9.0)                                        # glint travelling left to right, 2.15-2.90 s
        v *= 1.0 + 0.6 * math.exp(-((f - c) / 1.7) ** 2)
    return v


def exposure_of(v):
    return math.log2(max(v, 1e-7))


acc = image_node("Sky")
layers = [("Arch", lambda f: 0.92 + (0.25 * math.exp(-(f - HIT) / 4.0) if f >= HIT else 0.0))]
layers += [("L%d" % i, (lambda f, i=i: letter_factor(i, f))) for i in range(10)]
for name, fn in layers:
    ex = ct.nodes.new("CompositorNodeExposure")
    ct.links.new(image_node(name), ex.inputs[0])
    for f in range(1, NF + 1):
        key(ex.inputs[1], f, exposure_of(fn(f)))
    add = ct.nodes.new("CompositorNodeMixRGB"); add.blend_type = "ADD"; add.inputs[0].default_value = 1.0
    ct.links.new(acc, add.inputs[1]); ct.links.new(ex.outputs[0], add.inputs[2])
    acc = add.outputs[0]

# slow push-in (2D): ease-out from zoom0 to zoom1, drifting up towards the sign
sc = ct.nodes.new("CompositorNodeScale"); sc.space = "RELATIVE"
try:
    sc.interpolation = "BICUBIC"
except Exception:
    pass
ct.links.new(acc, sc.inputs[0])
tr = ct.nodes.new("CompositorNodeTranslate"); ct.links.new(sc.outputs[0], tr.inputs[0])
for f in range(1, NF + 1):
    u = (f - 1) / (NF - 1); e = 1 - (1 - u) ** 2.2
    z = args.zoom0 + (args.zoom1 - args.zoom0) * e
    key(sc.inputs[1], f, z); key(sc.inputs[2], f, z)
    key(tr.inputs[1], f, 0.0); key(tr.inputs[2], f, -40.0 * e * (args.pct / 100.0))
acc = tr.outputs[0]

# lens dispersion: a short chromatic "glitch" on every ignition and on the hit
try:
    ld = ct.nodes.new("CompositorNodeLensdist")
    ct.links.new(acc, ld.inputs[0])
    disp = ld.inputs.get("Dispersion") or ld.inputs[2]
    for f in range(1, NF + 1):
        d = 0.012
        for ig in IGN:
            if f == ig:
                d = 0.07
            elif f == ig + 1:
                d = max(d, 0.035)
        if f >= HIT:
            d = max(d, 0.012 + 0.14 * math.exp(-(f - HIT) / 2.0))
        for kf in PRE:
            if kf[1] == f:
                d = max(d, 0.05)
        if GLITCH and 0 <= f - GL < len(GSEQ):
            d = max(d, (0.09, 0.05, 0.11, 0.06, 0.10, 0.04, 0.025)[f - GL])
        key(disp, f, d)
    acc = ld.outputs[0]
except Exception as e:
    print("WARN lens dispersion skipped:", e)

glare = ct.nodes.new("CompositorNodeGlare")
for gt in ("BLOOM", "FOG_GLOW"):
    try:
        glare.glare_type = gt; break
    except TypeError:
        continue
for nm, val in (("Threshold", 1.2), ("Strength", 0.22), ("Size", 0.4), ("Saturation", 1.0)):
    if nm in glare.inputs:
        glare.inputs[nm].default_value = val
ct.links.new(acc, glare.inputs[0])
comp = ct.nodes.new("CompositorNodeComposite"); ct.links.new(glare.outputs[0], comp.inputs[0])

# fade from black, a small exposure kick on the hit, fade to black
vs = scene.view_settings
for f, ex in ((1, -10.0), (11, args.exposure), (HIT - 1, args.exposure), (HIT, args.exposure + 0.35), (HIT + 8, args.exposure),
              (FADE0, args.exposure), (NF, -10.0)):
    vs.exposure = ex; vs.keyframe_insert("exposure", frame=f)

r.image_settings.file_format = "PNG"; r.image_settings.color_depth = "8"; r.image_settings.color_mode = "RGB"; r.image_settings.compression = 15
fdir = os.path.join(here, "out", args.dir or ("intro2" if args.pct == 100 else "intro2_test"))
os.makedirs(fdir, exist_ok=True)
r.filepath = os.path.join(fdir, "frame_")
bpy.ops.render.render(animation=True)
print("WROTE frames", args.fstart, "-", args.fend, "to", fdir)
