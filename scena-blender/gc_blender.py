"""
Glitch Club - photoreal Vice-City sunset with the 3D "Glitch Club" logo (Blender 4.5 LTS, Cycles).

  Blender -b -P gc_blender.py -- --mode banner --out out/banner.png
  Blender -b -P gc_blender.py -- --mode avatar --out out/avatar.png
  Blender -b -P gc_blender.py -- --mode banner --intro 1 --fstart 1 --fend 120      (intro frames -> out/intro/)

Modes: banner (2048x1152), avatar (800x800). --intro renders the 4 s logo intro at 1920x1080, 30 fps.
"""
import argparse, math, os, random, sys
import bpy, bmesh
from mathutils import Vector, Matrix

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--mode", default="banner")
ap.add_argument("--out", default="out/render.png")
ap.add_argument("--tag", default="")
ap.add_argument("--samples", type=int, default=128)
ap.add_argument("--pct", type=int, default=100)
ap.add_argument("--sunelev", type=float, default=2.3)      # degrees above the horizon
ap.add_argument("--sunaz", type=float, default=19.5)       # degrees right of straight ahead (+Y)
ap.add_argument("--exposure", type=float, default=0.0)
ap.add_argument("--sky", type=float, default=0.42)         # world strength
ap.add_argument("--intro", type=int, default=0)
ap.add_argument("--fstart", type=int, default=1)
ap.add_argument("--fend", type=int, default=120)
ap.add_argument("--fstep", type=int, default=1)
ap.add_argument("--alpha", type=int, default=0)             # 1 = logo only on a transparent background
ap.add_argument("--blend", type=int, default=0)            # 1 = also save the .blend
ap.add_argument("--font", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", "pricedown.ttf"))
args = ap.parse_args(argv)
MODE = args.mode
INTRO = bool(args.intro)
FPS, NFRAMES = 30, 120
random.seed(7)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
print("Blender", bpy.app.version_string)


# ------------------------------------------------------------------ helpers
def link(obj):
    scene.collection.objects.link(obj)
    return obj


def put(sock, val):
    """Connect a socket or set a constant."""
    if isinstance(val, bpy.types.NodeSocket):
        sock.id_data.links.new(val, sock)
    else:
        sock.default_value = val


def setin(node, names, value):
    for n in ([names] if isinstance(names, str) else names):
        if n in node.inputs:
            put(node.inputs[n], value)
            return True
    return False


def math_node(nt, op, a, b=None, clamp=False):
    n = nt.nodes.new("ShaderNodeMath"); n.operation = op; n.use_clamp = clamp
    put(n.inputs[0], a)
    if b is not None:
        put(n.inputs[1], b)
    return n.outputs[0]


def maprange(nt, v, a, b, c=0.0, d=1.0, smooth=True):
    n = nt.nodes.new("ShaderNodeMapRange"); n.clamp = True
    if smooth:
        n.interpolation_type = "SMOOTHSTEP"
    put(n.inputs["Value"], v); put(n.inputs["From Min"], a); put(n.inputs["From Max"], b)
    put(n.inputs["To Min"], c); put(n.inputs["To Max"], d)
    return n.outputs[0]


def mixc(nt, fac, a, b, blend="MIX"):
    n = nt.nodes.new("ShaderNodeMix"); n.data_type = "RGBA"; n.blend_type = blend
    put(n.inputs[0], fac); put(n.inputs[6], a); put(n.inputs[7], b)
    return n.outputs[2]


def rgb(c):
    return (c[0], c[1], c[2], 1.0)


def new_mat(name):
    m = bpy.data.materials.new(name); m.use_nodes = True
    return m, m.node_tree, m.node_tree.nodes["Principled BSDF"]


def principled(name, color=(0.8, 0.8, 0.8), metallic=0.0, rough=0.5, coat=0.0):
    m, nt, b = new_mat(name)
    setin(b, "Base Color", rgb(color)); setin(b, "Metallic", metallic); setin(b, "Roughness", rough)
    setin(b, ["Coat Weight", "Clearcoat"], coat)
    return m, nt, b


def look_at(obj, target):
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def fcurves_of(idb):
    ad = getattr(idb, "animation_data", None)
    if not ad or not ad.action:
        return []
    act = ad.action
    try:
        fcs = list(act.fcurves)
        if fcs:
            return fcs
    except Exception:
        pass
    out = []
    for layer in getattr(act, "layers", []):
        for strip in layer.strips:
            for cb in getattr(strip, "channelbags", []):
                out.extend(cb.fcurves)
    return out


def set_interp(idb, interp="LINEAR"):
    for fc in fcurves_of(idb):
        for kp in fc.keyframe_points:
            kp.interpolation = interp


# ------------------------------------------------------------------ layout
if MODE == "avatar":
    RES = (800, 800); LENS = 50
    CAM_LOC = Vector((0.0, -10.5, 1.5)); TARGET = Vector((0.0, 0.0, 2.55))
    TEXT = "GC"; TEXT_W = 4.5; LOGO_CENTER = Vector((0.0, 0.0, 2.6)); YAW = -15.0
else:
    RES = (2048, 1152); LENS = 35
    CAM_LOC = Vector((0.0, -14.0, 1.65)); TARGET = Vector((0.0, 0.0, 2.55))
    TEXT = "Glitch Club"; TEXT_W = 7.2; LOGO_CENTER = Vector((0.0, 0.0, 2.65)); YAW = -13.0
if INTRO:
    RES = (1920, 1080)

cam_data = bpy.data.cameras.new("Cam"); cam_data.lens = LENS
cam_data.clip_start = 0.1; cam_data.clip_end = 40000.0
cam = link(bpy.data.objects.new("Cam", cam_data)); cam.location = CAM_LOC
aim = link(bpy.data.objects.new("Aim", None)); aim.location = TARGET
tr = cam.constraints.new("TRACK_TO"); tr.target = aim; tr.track_axis = "TRACK_NEGATIVE_Z"; tr.up_axis = "UP_Y"
focus = link(bpy.data.objects.new("Focus", None)); focus.location = LOGO_CENTER
cam_data.dof.use_dof = True; cam_data.dof.focus_object = focus; cam_data.dof.aperture_fstop = 1.4
scene.camera = cam

SUN_AZ, SUN_EL = math.radians(args.sunaz), math.radians(args.sunelev)
sun_dir = Vector((math.sin(SUN_AZ) * math.cos(SUN_EL), math.cos(SUN_AZ) * math.cos(SUN_EL), math.sin(SUN_EL)))

# ------------------------------------------------------------------ world: physical sunset + art direction
world = bpy.data.worlds.new("World"); scene.world = world; world.use_nodes = True
wt = world.node_tree; wn = wt.nodes
bg = wn["Background"]
sky = wn.new("ShaderNodeTexSky")
for st in ("NISHITA", "MULTIPLE_SCATTERING"):
    try:
        sky.sky_type = st; break
    except TypeError:
        continue
sky.sun_disc = True; sky.sun_size = math.radians(1.6); sky.sun_intensity = 0.8
sky.sun_elevation = SUN_EL
sky.sun_rotation = SUN_AZ        # 0 = sun straight ahead on +Y, positive = towards +X (right of frame)
sky.altitude = 20.0; sky.air_density = 1.4; sky.dust_density = 2.4; sky.ozone_density = 2.2

tc = wn.new("ShaderNodeTexCoord")
sep = wn.new("ShaderNodeSeparateXYZ"); wt.links.new(tc.outputs["Generated"], sep.inputs[0])
Zs, Xs, Ys = sep.outputs["Z"], sep.outputs["X"], sep.outputs["Y"]
# Vice gradient by elevation (z = sin(elevation))
ramp = wn.new("ShaderNodeValToRGB"); wt.links.new(Zs, ramp.inputs["Fac"])
stops = [(0.0, (1.0, 0.30, 0.10)), (0.10, (0.95, 0.12, 0.30)), (0.30, (0.42, 0.06, 0.50)), (0.62, (0.10, 0.03, 0.30)), (1.0, (0.02, 0.01, 0.10))]
ramp.color_ramp.elements[0].position = stops[0][0]; ramp.color_ramp.elements[0].color = rgb(stops[0][1])
ramp.color_ramp.elements[1].position = stops[-1][0]; ramp.color_ramp.elements[1].color = rgb(stops[-1][1])
for p, c in stops[1:-1]:
    e = ramp.color_ramp.elements.new(p); e.color = rgb(c)
gr0 = mixc(wt, 0.35, sky.outputs[0], (1.0, 0.55, 0.80, 1.0), "MULTIPLY")
nsc = wn.new("ShaderNodeVectorMath"); nsc.operation = "SCALE"; wt.links.new(gr0, nsc.inputs[0]); nsc.inputs["Scale"].default_value = 0.34
graded = nsc.outputs[0]
vice = wn.new("ShaderNodeVectorMath"); vice.operation = "SCALE"
wt.links.new(ramp.outputs["Color"], vice.inputs[0]); vice.inputs["Scale"].default_value = 1.9
base_sky = mixc(wt, 1.0, graded, vice.outputs[0], "ADD")
# sun-ness of a direction
dotn = wn.new("ShaderNodeVectorMath"); dotn.operation = "DOT_PRODUCT"
wt.links.new(tc.outputs["Generated"], dotn.inputs[0]); dotn.inputs[1].default_value = sun_dir
sunness = math_node(wt, "POWER", math_node(wt, "MAXIMUM", dotn.outputs["Value"], 0.0), 5.0)
# cloud streaks: project the direction on a flat layer, stretch along X
zc = math_node(wt, "MAXIMUM", Zs, 0.03)
cx = math_node(wt, "MULTIPLY", math_node(wt, "DIVIDE", Xs, zc), 0.30)
cy = math_node(wt, "DIVIDE", Ys, zc)
cvec = wn.new("ShaderNodeCombineXYZ"); put(cvec.inputs[0], cx); put(cvec.inputs[1], cy)
noise = wn.new("ShaderNodeTexNoise"); wt.links.new(cvec.outputs[0], noise.inputs["Vector"])
setin(noise, "Scale", 0.55); setin(noise, "Detail", 9.0); setin(noise, "Roughness", 0.62); setin(noise, "Distortion", 0.6)
cmask = maprange(wt, noise.outputs[0], 0.46, 0.66)
band = math_node(wt, "MULTIPLY", maprange(wt, Zs, 0.035, 0.11), maprange(wt, Zs, 0.30, 0.70, 1.0, 0.0))
camount = math_node(wt, "MULTIPLY", math_node(wt, "MULTIPLY", cmask, band), 0.85)
ccol = mixc(wt, sunness, (0.20, 0.045, 0.20, 1.0), (5.0, 1.5, 0.6, 1.0))
final = mixc(wt, camount, base_sky, ccol)
wt.links.new(final, bg.inputs["Color"])
bg.inputs["Strength"].default_value = args.sky

sun_d = bpy.data.lights.new("Sun", "SUN"); sun_d.energy = 3.0; sun_d.color = (1.0, 0.5, 0.25); sun_d.angle = math.radians(1.6)
sun = link(bpy.data.objects.new("Sun", sun_d))
sun.rotation_euler = (-sun_dir).to_track_quat("-Z", "Y").to_euler()

# ------------------------------------------------------------------ ocean
WATER, wnt, wb = principled("Water", color=(0.006, 0.022, 0.034), rough=0.02)
setin(wb, "IOR", 1.33)
geo = wnt.nodes.new("ShaderNodeNewGeometry")
n1 = wnt.nodes.new("ShaderNodeTexNoise"); wnt.links.new(geo.outputs["Position"], n1.inputs["Vector"])
setin(n1, "Scale", 2.4); setin(n1, "Detail", 3.0); setin(n1, "Roughness", 0.55)
n2 = wnt.nodes.new("ShaderNodeTexNoise"); wnt.links.new(geo.outputs["Position"], n2.inputs["Vector"])
setin(n2, "Scale", 0.55); setin(n2, "Detail", 2.0)
hsum = math_node(wnt, "ADD", n1.outputs[0], math_node(wnt, "MULTIPLY", n2.outputs[0], 1.6))
bump = wnt.nodes.new("ShaderNodeBump"); setin(bump, "Strength", 0.16); setin(bump, "Distance", 0.06)
put(bump.inputs["Height"], hsum); wnt.links.new(bump.outputs["Normal"], wb.inputs["Normal"])

bpy.ops.mesh.primitive_plane_add(size=2, location=(0, 0, 0))
ocean = bpy.context.active_object; ocean.name = "Ocean"
om = ocean.modifiers.new("Ocean", "OCEAN")
om.geometry_mode = "GENERATE"; om.spatial_size = 90; om.repeat_x = 3 if INTRO else 4; om.repeat_y = 3 if INTRO else 4
om.resolution = 12 if INTRO else 14; om.wave_scale = 0.2; om.choppiness = 0.7; om.wind_velocity = 5.0
om.wave_alignment = 0.3; om.time = 2.0
bpy.ops.object.shade_smooth()
bpy.context.view_layer.update()
ev = ocean.evaluated_get(bpy.context.evaluated_depsgraph_get())
bb = [ev.matrix_world @ Vector(c) for c in ev.bound_box]
bx0 = min(v.x for v in bb); bx1 = max(v.x for v in bb); by0 = min(v.y for v in bb)
ocean.location = (-(bx0 + bx1) / 2, -24.0 - by0 - (36 if INTRO else 0), 0)
print("Ocean tile:", round(bx1 - bx0), "m")
ocean.data.materials.append(WATER)
for p in ocean.data.polygons:
    p.use_smooth = True
if INTRO:
    om.time = 0.0; om.keyframe_insert("time", frame=1)
    om.time = NFRAMES / FPS * 1.25; om.keyframe_insert("time", frame=NFRAMES)
    set_interp(ocean, "LINEAR")

bpy.ops.mesh.primitive_plane_add(size=30000, location=(0, 9000, -0.4))
far = bpy.context.active_object; far.name = "FarSea"
FAR, _, fb = principled("FarSea", color=(0.006, 0.022, 0.034), rough=0.06)
setin(fb, "IOR", 1.33)
far.data.materials.append(FAR)

SAND, snt, sb = principled("Sand", color=(0.30, 0.21, 0.16), rough=0.9)
sn = snt.nodes.new("ShaderNodeTexNoise"); setin(sn, "Scale", 60.0); setin(sn, "Detail", 6.0)
sbump = snt.nodes.new("ShaderNodeBump"); setin(sbump, "Strength", 0.3)
snt.links.new(sn.outputs[0], sbump.inputs["Height"]); snt.links.new(sbump.outputs["Normal"], sb.inputs["Normal"])

# ------------------------------------------------------------------ skyline across the bay
def building_mat(name, lit, tint):
    m, nt, b = new_mat(name)
    n = nt.nodes; out = n["Material Output"]
    setin(b, "Base Color", (0.03, 0.025, 0.04, 1)); setin(b, "Roughness", 0.3); setin(b, "Metallic", 0.5)
    g = n.new("ShaderNodeNewGeometry"); s = n.new("ShaderNodeSeparateXYZ"); nt.links.new(g.outputs["Position"], s.inputs[0])
    info = n.new("ShaderNodeObjectInfo")
    u = math_node(nt, "ADD", math_node(nt, "ADD", s.outputs["X"], math_node(nt, "MULTIPLY", s.outputs["Y"], 0.37)),
                  math_node(nt, "MULTIPLY", info.outputs["Random"], 400.0))
    cv = n.new("ShaderNodeCombineXYZ"); put(cv.inputs[0], u); put(cv.inputs[1], s.outputs["Z"])
    brick = n.new("ShaderNodeTexBrick"); brick.offset = 0.0
    nt.links.new(cv.outputs[0], brick.inputs["Vector"])
    setin(brick, "Scale", 1.0); setin(brick, "Brick Width", 3.6); setin(brick, "Row Height", 3.1)
    setin(brick, "Mortar Size", 1.15); setin(brick, "Mortar Smooth", 0.0); setin(brick, "Bias", 0.0)
    setin(brick, "Color1", (0, 0, 0, 1)); setin(brick, "Color2", (1, 1, 1, 1)); setin(brick, "Mortar", (0, 0, 0, 1))
    sepc = n.new("ShaderNodeSeparateColor"); nt.links.new(brick.outputs["Color"], sepc.inputs[0])
    on = math_node(nt, "GREATER_THAN", sepc.outputs[0], 1.0 - lit)
    em = n.new("ShaderNodeEmission"); setin(em, "Color", rgb(tint)); setin(em, "Strength", 2.0)
    add = n.new("ShaderNodeMixShader"); put(add.inputs[0], on)
    nt.links.new(b.outputs[0], add.inputs[1]); nt.links.new(em.outputs[0], add.inputs[2])
    camd = n.new("ShaderNodeCameraData")
    hz = maprange(nt, camd.outputs["View Distance"], 300.0, 3200.0, 0.05, 0.5, smooth=False)
    haze = n.new("ShaderNodeEmission"); setin(haze, "Color", (0.95, 0.28, 0.30, 1)); setin(haze, "Strength", 0.38)
    mixh = n.new("ShaderNodeMixShader"); put(mixh.inputs[0], hz)
    nt.links.new(add.outputs[0], mixh.inputs[1]); nt.links.new(haze.outputs[0], mixh.inputs[2])
    nt.links.new(mixh.outputs[0], out.inputs["Surface"])
    return m

bmats = [building_mat("BldWarm", 0.16, (1.0, 0.70, 0.40)), building_mat("BldCool", 0.12, (0.55, 0.85, 1.0)),
         building_mat("BldPink", 0.10, (1.0, 0.45, 0.75))]
SKY_Y = 1500.0


def box(x, y, w, d, h, mat):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(x, y, h / 2 - 1))
    o = bpy.context.active_object; o.scale = (w, d, h); o.data.materials.append(mat)
    return o

x = -1900.0
while x < 1900.0:
    w = random.uniform(18, 46); d = random.uniform(20, 50)
    left = math.exp(-((x + 640) / 190.0) ** 2); right = math.exp(-((x - 760) / 230.0) ** 2)
    h = random.uniform(8, 26) + left * random.uniform(20, 78) + right * random.uniform(24, 96)
    y = SKY_Y + random.uniform(-90, 90)
    box(x, y, w, d, h, random.choice(bmats))
    if h > 62 and random.random() < 0.6:          # stepped crown
        box(x, y, w * 0.55, d * 0.55, h + random.uniform(8, 18), random.choice(bmats))
    x += w + random.uniform(1, 12)
LAND, _, _ = principled("Land", color=(0.02, 0.02, 0.025), rough=0.9)
box(0, SKY_Y, 4400, 420, 5.0, LAND)

# ------------------------------------------------------------------ palms
TRUNK, tnt, tb = principled("Bark", color=(0.15, 0.10, 0.065), rough=0.85)
wave = tnt.nodes.new("ShaderNodeTexWave"); wave.bands_direction = "Z"
setin(wave, "Scale", 2.6); setin(wave, "Distortion", 2.5)
tbump = tnt.nodes.new("ShaderNodeBump"); setin(tbump, "Strength", 0.7)
tnt.links.new(wave.outputs[0], tbump.inputs["Height"]); tnt.links.new(tbump.outputs["Normal"], tb.inputs["Normal"])
LEAF, lnt, lb = new_mat("Leaf")
setin(lb, "Base Color", (0.03, 0.085, 0.022, 1)); setin(lb, "Roughness", 0.5)
trl = lnt.nodes.new("ShaderNodeBsdfTranslucent"); setin(trl, "Color", (0.30, 0.34, 0.04, 1))
lm = lnt.nodes.new("ShaderNodeMixShader"); lm.inputs[0].default_value = 0.4
lnt.links.new(lb.outputs[0], lm.inputs[1]); lnt.links.new(trl.outputs[0], lm.inputs[2])
lnt.links.new(lm.outputs[0], lnt.nodes["Material Output"].inputs["Surface"])


def make_palm(base, height, lean_dir, lean, seed):
    rnd = random.Random(seed)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=1, location=(base.x, base.y, -0.6))
    isl = bpy.context.active_object; isl.scale = (3.3, 2.6, 0.92); isl.data.materials.append(SAND)
    for p in isl.data.polygons:
        p.use_smooth = True
    cd = bpy.data.curves.new("trunk", "CURVE"); cd.dimensions = "3D"; cd.bevel_depth = 0.2; cd.bevel_resolution = 5
    sp = cd.splines.new("NURBS"); n = 7; sp.points.add(n - 1)
    pts = []
    for i in range(n):
        u = i / (n - 1)
        off = lean * (u ** 2) * height
        p = Vector((base.x + lean_dir.x * off, base.y + lean_dir.y * off, base.z + u * height))
        pts.append(p); sp.points[i].co = (p.x, p.y, p.z, 1); sp.points[i].radius = 1.2 - 0.5 * u
    sp.use_endpoint_u = True; sp.order_u = 4
    link(bpy.data.objects.new("PalmTrunk", cd)); cd.materials.append(TRUNK)
    top = pts[-1]
    bm = bmesh.new()
    for k in range(16):
        ang = k / 16 * math.tau + rnd.uniform(-0.15, 0.15)
        length = height * rnd.uniform(0.33, 0.44); lift = rnd.uniform(0.1, 0.6)
        dirv = Vector((math.cos(ang), math.sin(ang), 0)); side = Vector((-dirv.y, dirv.x, 0))
        segs = 30
        for s in range(1, segs):
            u = s / segs
            spine = top + dirv * (u * length) + Vector((0, 0, lift * length * u - (u ** 1.7) * length * 0.95))
            leaf_len = length * 0.33 * math.sin(math.pi * min(1.0, u * 1.08)) + 0.05
            for sgn in (1, -1):
                tip = spine + side * sgn * leaf_len + Vector((0, 0, -leaf_len * 0.55)) + dirv * leaf_len * 0.25
                wv = dirv * 0.05
                bm.faces.new((bm.verts.new(spine - wv), bm.verts.new(spine + wv), bm.verts.new(tip)))
    me = bpy.data.meshes.new("fronds"); bm.to_mesh(me); bm.free()
    link(bpy.data.objects.new("PalmFronds", me)); me.materials.append(LEAF)
    for c in range(3):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.16, location=top + Vector((rnd.uniform(-.25, .25), rnd.uniform(-.25, .25), -0.25)))
        bpy.context.active_object.data.materials.append(TRUNK)

if MODE == "avatar":
    make_palm(Vector((-5.2, 7.0, 0.3)), 8.5, Vector((0.6, 0.2, 0)), 0.18, 1)
    make_palm(Vector((5.6, 8.0, 0.3)), 9.5, Vector((-0.6, 0.3, 0)), 0.16, 2)
else:
    make_palm(Vector((-9.8, 10.0, 0.3)), 9.6, Vector((0.6, 0.1, 0)), 0.2, 1)
    make_palm(Vector((-13.4, 15.0, 0.3)), 7.6, Vector((-0.4, 0.5, 0)), 0.16, 2)
    make_palm(Vector((10.0, 9.5, 0.3)), 10.3, Vector((-0.6, 0.1, 0)), 0.22, 3)
    make_palm(Vector((13.8, 15.5, 0.3)), 7.3, Vector((0.5, 0.6, 0)), 0.15, 4)
    make_palm(Vector((-36, 75, 0.3)), 8.0, Vector((0.3, 0.5, 0)), 0.15, 5)
    make_palm(Vector((44, 95, 0.3)), 8.5, Vector((-0.3, 0.4, 0)), 0.15, 6)

# ------------------------------------------------------------------ 3D logo, one object per letter
font = bpy.data.fonts.load(args.font)
UPM = 1000.0
ADV = {"G": 412, "l": 321, "i": 206, "t": 439, "c": 412, "h": 412, " ": 177, "C": 412, "u": 412, "b": 412}
em_w = sum(ADV[ch] for ch in TEXT) / UPM
SIZE = TEXT_W / em_w


def text_mesh(ch, extrude, bevel, offset):
    cu = bpy.data.curves.new("t", "FONT"); cu.body = ch; cu.font = font; cu.size = SIZE
    cu.align_x = "LEFT"; cu.extrude = extrude; cu.bevel_depth = bevel; cu.bevel_resolution = 4
    cu.offset = offset; cu.resolution_u = 14
    ob = link(bpy.data.objects.new("tmp", cu))
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    bpy.data.objects.remove(ob, do_unlink=True); bpy.data.curves.remove(cu)
    return me

DEPTH = 0.14 * SIZE
built = []
ymin, ymax = 1e9, -1e9
for ch in TEXT:
    if ch == " ":
        built.append(None); continue
    main = text_mesh(ch, DEPTH, 0.014 * SIZE, 0.0)
    outl = text_mesh(ch, DEPTH * 0.8, 0.0, 0.075 * SIZE)
    outl.transform(Matrix.Translation((0, 0, -0.045 * SIZE)))
    ys = [v.co.y for v in main.vertices]
    ymin = min(ymin, min(ys)); ymax = max(ymax, max(ys))
    built.append((main, outl))

# materials
FACE, fnt, fbsdf = new_mat("LogoFace")
attr = fnt.nodes.new("ShaderNodeAttribute"); attr.attribute_name = "g"
fr = fnt.nodes.new("ShaderNodeValToRGB"); fnt.links.new(attr.outputs["Fac"], fr.inputs["Fac"])
fst = [(0.0, (0.80, 0.0, 0.55)), (0.22, (1.0, 0.02, 0.30)), (0.48, (1.0, 0.16, 0.03)), (0.74, (1.0, 0.46, 0.0)), (1.0, (1.0, 0.88, 0.08))]
fr.color_ramp.elements[0].position = 0.0; fr.color_ramp.elements[0].color = rgb(fst[0][1])
fr.color_ramp.elements[1].position = 1.0; fr.color_ramp.elements[1].color = rgb(fst[-1][1])
for p, c in fst[1:-1]:
    e = fr.color_ramp.elements.new(p); e.color = rgb(c)
fnt.links.new(fr.outputs["Color"], fbsdf.inputs["Base Color"])
setin(fbsdf, "Roughness", 0.4); setin(fbsdf, ["Coat Weight", "Clearcoat"], 0.35); setin(fbsdf, ["Specular IOR Level", "Specular"], 0.25)
setin(fbsdf, ["Coat Roughness", "Clearcoat Roughness"], 0.1)
setin(fbsdf, ["Emission Color", "Emission"], fr.outputs["Color"]); setin(fbsdf, "Emission Strength", 0.9)
CHROME, _, _ = principled("Chrome", color=(0.96, 0.88, 0.93), metallic=1.0, rough=0.1)
INK, _, _ = principled("Ink", color=(0.006, 0.004, 0.012), rough=0.3, coat=0.6)

root = link(bpy.data.objects.new("LogoRoot", None)); root.location = LOGO_CENTER
root.rotation_euler = (0, 0, math.radians(YAW))
recv = bpy.data.collections.new("LogoReceivers")
letters = []
xcur = -TEXT_W / 2
zbase = -(ymin + ymax) / 2
RX = Matrix.Rotation(math.radians(90), 4, "X")
for ch, pair in zip(TEXT, built):
    adv = ADV[ch] / UPM * SIZE
    if pair is not None:
        main, outl = pair
        bm = bmesh.new(); bm.from_mesh(main)
        for f in bm.faces:
            f.material_index = 0 if f.normal.z > 0.9 else (2 if f.normal.z < -0.9 else 1)
        nmain = len(bm.faces)
        bm.from_mesh(outl); bm.faces.ensure_lookup_table()
        for f in bm.faces[nmain:]:
            f.material_index = 2
        gl = bm.verts.layers.float.new("g")
        for v in bm.verts:
            v[gl] = min(1.0, max(0.0, (v.co.y - ymin) / (ymax - ymin)))
        xs = [v.co.x for v in bm.verts]; ysl = [v.co.y for v in bm.verts]; zs = [v.co.z for v in bm.verts]
        c = Vector(((min(xs) + max(xs)) / 2, (min(ysl) + max(ysl)) / 2, (min(zs) + max(zs)) / 2))
        bmesh.ops.translate(bm, verts=bm.verts, vec=-c)
        me = bpy.data.meshes.new("L_" + ch); bm.to_mesh(me); bm.free()
        for m in (FACE, CHROME, INK):
            me.materials.append(m)
        ob = link(bpy.data.objects.new("L_" + ch, me)); ob.parent = root
        ob.rotation_euler = (math.radians(90), 0, 0)
        ob.location = Vector((xcur, 0.0, zbase)) + (RX @ c)
        recv.objects.link(ob)
        letters.append(ob)
        bpy.data.meshes.remove(main); bpy.data.meshes.remove(outl)
    xcur += adv
print("Logo letters:", len(letters), "size", round(SIZE, 3), "height", round(ymax - ymin, 2))

# ------------------------------------------------------------------ lights that only touch the logo
def logo_light(name, off, energy, color, size, size_y=None):
    d = bpy.data.lights.new(name, "AREA"); d.energy = energy; d.color = color; d.size = size
    if size_y:
        d.shape = "RECTANGLE"; d.size_y = size_y
    o = link(bpy.data.objects.new(name, d)); o.location = LOGO_CENTER + Vector(off); look_at(o, LOGO_CENTER)
    o.visible_camera = False
    try:
        o.light_linking.receiver_collection = recv
    except Exception as e:
        print("light linking unavailable:", e); o.visible_glossy = False
    return o

K = 1.0 if MODE != "avatar" else 0.55
logo_light("Key", (-4.5, -9.0, 4.5), 450 * K, (1.0, 0.92, 0.86), 6)
logo_light("Under", (2.0, -7.0, -2.2), 300 * K, (1.0, 0.45, 0.6), 5)
logo_light("RimMag", (-6.5, 3.5, 2.5), 2200 * K, (1.0, 0.15, 0.55), 3)
logo_light("RimCyan", (6.5, 3.0, 1.0), 1700 * K, (0.15, 0.85, 1.0), 3)

# ------------------------------------------------------------------ intro animation (30 fps, 120 frames)
if INTRO:
    scene.frame_start, scene.frame_end = args.fstart, args.fend
    scene.frame_step = args.fstep
    scene.render.fps = FPS
    # camera: low glide over the water, then a slow creep
    for f, loc, tgt in ((1, (1.6, -46.0, 0.55), (0.0, 0.0, 3.3)),
                        (48, (0.3, -17.0, 1.25), (0.0, 0.0, 2.7)),
                        (NFRAMES, (-0.25, -11.4, 1.72), (0.0, 0.0, 2.6))):
        cam.location = loc; cam.keyframe_insert("location", frame=f)
        aim.location = tgt; aim.keyframe_insert("location", frame=f)
    for kp_owner in (cam, aim):
        for fc in fcurves_of(kp_owner):
            for i, kp in enumerate(fc.keyframe_points):
                kp.interpolation = "SINE" if i == 0 else "BEZIER"; kp.easing = "EASE_OUT"
    # letters slam down one after another: landings at frames 45, 47, ... 63 (1.50 s ... 2.10 s)
    H = ymax - ymin
    for i, ob in enumerate(letters):
        land = 45 + i * 2; start = land - 6
        P = ob.location.copy()
        ob.hide_render = True; ob.keyframe_insert("hide_render", frame=1)
        ob.hide_render = False; ob.keyframe_insert("hide_render", frame=start)
        ob.location = P + Vector((0.0, -2.2, 6.5)); ob.rotation_euler = (math.radians(20), 0, math.radians(18 if i % 2 else -18))
        ob.scale = (1.5, 1.5, 1.5)
        for path in ("location", "rotation_euler", "scale"):
            ob.keyframe_insert(path, frame=start)
        ob.rotation_euler = (math.radians(90), 0, 0); ob.keyframe_insert("rotation_euler", frame=land)
        ob.scale = (1.16, 0.80, 1.16); ob.keyframe_insert("scale", frame=land)          # squash on impact (local Y = height)
        ob.location = P + Vector((0, 0, -0.10 * H)); ob.keyframe_insert("location", frame=land)
        ob.scale = (0.96, 1.07, 0.96); ob.keyframe_insert("scale", frame=land + 3)
        ob.location = P + Vector((0, 0, 0.035 * H)); ob.keyframe_insert("location", frame=land + 3)
        ob.scale = (1.0, 1.0, 1.0); ob.keyframe_insert("scale", frame=land + 7)
        ob.location = P; ob.keyframe_insert("location", frame=land + 7)
        for fc in fcurves_of(ob):
            if "hide_render" in fc.data_path:
                for kp in fc.keyframe_points:
                    kp.interpolation = "CONSTANT"
                continue
            for j, kp in enumerate(fc.keyframe_points):
                if j == 0:
                    kp.interpolation = "QUAD"; kp.easing = "EASE_IN"       # accelerate into the landing
                else:
                    kp.interpolation = "SINE"; kp.easing = "EASE_IN_OUT"
    # glint: a thin strip light sweeps across the logo, frames 65-87
    gl = logo_light("Glint", (-7.0, -3.2, 0.3), 0.0, (1.0, 0.97, 0.92), 0.5, 5.0)
    for f, xo, en in ((63, -7.0, 0.0), (65, -6.0, 2600.0), (87, 6.0, 2600.0), (89, 7.0, 0.0)):
        gl.location = LOGO_CENTER + Vector((xo, -3.2, 0.3)); gl.keyframe_insert("location", frame=f)
        gl.data.energy = en; gl.data.keyframe_insert("energy", frame=f)
    set_interp(gl, "LINEAR"); set_interp(gl.data, "LINEAR")
    # fade from black, small exposure kick on the last landing, fade to black
    vs = scene.view_settings
    for f, ex in ((1, -9.0), (11, args.exposure), (62, args.exposure), (64, args.exposure + 0.3), (72, args.exposure),
                  (108, args.exposure), (NFRAMES, -9.0)):
        vs.exposure = ex; vs.keyframe_insert("exposure", frame=f)
    set_interp(scene, "LINEAR")
    scene.render.use_motion_blur = True; scene.render.motion_blur_shutter = 0.5
    for ob in scene.objects:              # motion blur only where it matters: the falling letters (and the camera)
        if ob not in letters:
            try:
                ob.cycles.use_motion_blur = False
            except Exception:
                pass
else:
    scene.view_settings.exposure = args.exposure

ALPHA = bool(args.alpha) and not INTRO
if ALPHA:
    for ob in scene.objects:
        if ob not in letters and ob.type in {"MESH", "CURVE"}:
            ob.visible_camera = False
    cam_data.dof.use_dof = False
    scene.render.film_transparent = True

# ------------------------------------------------------------------ render settings
r = scene.render
r.resolution_x, r.resolution_y = RES; r.resolution_percentage = args.pct
r.engine = "CYCLES"
c = scene.cycles
c.samples = args.samples; c.use_adaptive_sampling = True; c.adaptive_threshold = 0.03 if INTRO else 0.015
c.adaptive_min_samples = 8
c.use_denoising = True
try:
    c.denoiser = "OPENIMAGEDENOISE"
except TypeError:
    pass
try:
    c.denoising_quality = "BALANCED" if INTRO else "HIGH"
except Exception:
    pass
c.max_bounces = 6; c.glossy_bounces = 4; c.transmission_bounces = 2; c.diffuse_bounces = 2
c.caustics_reflective = False; c.caustics_refractive = False
c.sample_clamp_indirect = 6.0; c.sample_clamp_direct = 0.0
r.use_persistent_data = True
for vt in ("AgX", "Filmic"):
    try:
        scene.view_settings.view_transform = vt; break
    except TypeError:
        continue
for look in ("AgX - Punchy", "Punchy", "AgX - Medium High Contrast", "Medium High Contrast"):
    try:
        scene.view_settings.look = look; break
    except TypeError:
        continue
print("View:", scene.view_settings.view_transform, "/", scene.view_settings.look)

prefs = bpy.context.preferences.addons["cycles"].preferences
c.device = "CPU"
for kind in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
    try:
        prefs.compute_device_type = kind
    except TypeError:
        continue
    prefs.get_devices()
    gpus = [d for d in prefs.devices if d.type == kind]
    if gpus:
        for d in prefs.devices:
            d.use = d.type == kind
        c.device = "GPU"; print("Cycles GPU:", kind, [d.name for d in gpus]); break
print("Cycles device:", c.device)

# compositor: bloom only (grading is done by the view transform)
try:
    if ALPHA:
        raise RuntimeError("alpha render, no bloom")
    scene.use_nodes = True
    ct = scene.node_tree; cn = ct.nodes
    rl = cn.get("Render Layers") or cn.new("CompositorNodeRLayers")
    comp = cn.get("Composite") or cn.new("CompositorNodeComposite")
    glare = cn.new("CompositorNodeGlare")
    for gt in ("BLOOM", "FOG_GLOW"):
        try:
            glare.glare_type = gt; break
        except TypeError:
            continue
    for nm, val in (("Threshold", 2.2), ("Strength", 0.16), ("Size", 0.4), ("Saturation", 1.0)):
        if nm in glare.inputs:
            glare.inputs[nm].default_value = val
    ct.links.new(rl.outputs["Image"], glare.inputs[0]); ct.links.new(glare.outputs[0], comp.inputs[0])
    print("Compositor: bloom on")
except Exception as e:
    print("Compositor skipped:", e)

here = os.path.dirname(os.path.abspath(__file__))
if INTRO:
    r.image_settings.file_format = "PNG"; r.image_settings.color_depth = "8"; r.image_settings.compression = 15
    fdir = os.path.join(here, "out", "intro" if args.pct == 100 else "intro_test")
    os.makedirs(fdir, exist_ok=True)
    r.filepath = os.path.join(fdir, "frame_")
    if args.blend:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(here, "out", "glitchclub_intro.blend"))
    bpy.ops.render.render(animation=True)
    print("WROTE frames", args.fstart, "-", args.fend, "to", fdir)
else:
    r.image_settings.file_format = "PNG"; r.image_settings.color_depth = "16"
    r.image_settings.color_mode = "RGBA" if ALPHA else "RGB"
    out = os.path.abspath(args.out); os.makedirs(os.path.dirname(out), exist_ok=True)
    r.filepath = out
    if args.blend:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.splitext(out)[0] + ".blend")
    bpy.ops.render.render(write_still=True)
    print("WROTE", out)
