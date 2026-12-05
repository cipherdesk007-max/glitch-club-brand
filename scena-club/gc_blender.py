"""
Glitch Club - "the club at dusk": an Art Deco club facade with a 3D neon channel-letter sign (Blender 4.5 LTS, Cycles).

  Blender -b -P gc_blender.py -- --mode banner --out out/banner.png      (2560x1440 at --pct 125)
  Blender -b -P gc_blender.py -- --mode avatar --out out/avatar.png      (round "GC" crest above the entrance)
  ... --passes 1     also writes one linear EXR per light group (letters L0..L9, Arch, Sky) for the intro relight

Coordinates: X right, Y away from the camera, Z up. Sidewalk top is z = 0, the street is at z = -0.15.
"""
import argparse, math, os, random, sys, traceback
import bpy, bmesh
from mathutils import Vector, Matrix

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--mode", default="banner")
ap.add_argument("--out", default="out/render.png")
ap.add_argument("--tag", default="")
ap.add_argument("--samples", type=int, default=96)
ap.add_argument("--pct", type=int, default=100)
ap.add_argument("--exposure", type=float, default=0.0)
ap.add_argument("--sky", type=float, default=0.22)
ap.add_argument("--sunaz", type=float, default=30.0)
ap.add_argument("--sunelev", type=float, default=2.3)
ap.add_argument("--camaz", type=float, default=20.0)        # camera off-axis angle (degrees to the left of the facade normal)
ap.add_argument("--face", type=float, default=0.9)          # emission of the letter faces
ap.add_argument("--neon", type=float, default=1.0)          # multiplier for every neon tube
ap.add_argument("--passes", type=int, default=0)
ap.add_argument("--blend", type=int, default=0)
ap.add_argument("--font", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", "pricedown.ttf"))
args = ap.parse_args(argv)
MODE = args.mode
random.seed(11)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
vl = scene.view_layers[0]
print("Blender", bpy.app.version_string)


# ------------------------------------------------------------------ helpers
def link(obj):
    scene.collection.objects.link(obj)
    return obj


def attempt(label, fn):
    try:
        return fn()
    except Exception:
        print("WARN", label); traceback.print_exc()


def put(sock, val):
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


def math_node(nt, op, a, b=None):
    n = nt.nodes.new("ShaderNodeMath"); n.operation = op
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
    return m


def emit(name, color, strength):
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree
    e = nt.nodes.new("ShaderNodeEmission")
    e.inputs["Color"].default_value = rgb(color); e.inputs["Strength"].default_value = strength
    nt.links.new(e.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    return m


def noise(nt, scale, detail=4.0, rough=0.55, distortion=0.0):
    g = nt.nodes.new("ShaderNodeNewGeometry")
    n = nt.nodes.new("ShaderNodeTexNoise"); nt.links.new(g.outputs["Position"], n.inputs["Vector"])
    setin(n, "Scale", scale); setin(n, "Detail", detail); setin(n, "Roughness", rough); setin(n, "Distortion", distortion)
    return n.outputs[0]


def bump(nt, bsdf, height, strength, distance=0.02):
    b = nt.nodes.new("ShaderNodeBump"); put(b.inputs["Strength"], strength); setin(b, "Distance", distance)
    put(b.inputs["Height"], height); nt.links.new(b.outputs["Normal"], bsdf.inputs["Normal"])


LG = set()


def group(ob, name):
    """Put an emitter (light, emissive mesh) into a light group."""
    try:
        if name not in LG:
            vl.lightgroups.add(name=name); LG.add(name)
        ob.lightgroup = name
    except Exception as e:
        print("WARN lightgroup", name, e)
    return ob


def mesh_obj(name, bm, mat=None):
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    ob = link(bpy.data.objects.new(name, me))
    if mat:
        me.materials.append(mat)
    return ob


def box(name, x0, x1, y0, y1, z0, z1, mat, bevel=0.0):
    x0, x1 = min(x0, x1), max(x0, x1)
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((x1 if v.co.x > 0 else x0, y1 if v.co.y > 0 else y0, z1 if v.co.z > 0 else z0))
    if bevel > 0:
        try:
            bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel, segments=2, profile=0.5, affect="EDGES")
        except Exception as e:
            print("WARN bevel", name, e)
    return mesh_obj(name, bm, mat)


def cyl(name, center, r, depth, mat, axis="Z", segs=48):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=r, radius2=r, depth=depth)
    if axis == "Y":
        bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(90), 3, "X"))
    elif axis == "X":
        bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(90), 3, "Y"))
    bmesh.ops.translate(bm, verts=bm.verts, vec=Vector(center))
    ob = mesh_obj(name, bm, mat)
    for p in ob.data.polygons:
        p.use_smooth = len(p.vertices) == 4
    return ob


def spheres(name, centers, r, mat):
    bm = bmesh.new()
    for c in centers:
        bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=8, radius=r, matrix=Matrix.Translation(Vector(c)))
    ob = mesh_obj(name, bm, mat)
    for p in ob.data.polygons:
        p.use_smooth = True
    return ob


def tube(name, loops, radius, mat, cyclic=False, res=4):
    """Round tubes along one or more polylines (list of lists of xyz)."""
    cu = bpy.data.curves.new(name, "CURVE"); cu.dimensions = "3D"
    cu.bevel_depth = radius; cu.bevel_resolution = res; cu.fill_mode = "FULL"; cu.use_fill_caps = True
    for pts in loops:
        if len(pts) < 2:
            continue
        sp = cu.splines.new("POLY"); sp.points.add(len(pts) - 1)
        for p, c in zip(sp.points, pts):
            p.co = (c[0], c[1], c[2], 1.0)
        sp.use_cyclic_u = cyclic
    cu.materials.append(mat)
    return link(bpy.data.objects.new(name, cu))


def circle_xz(cx, y, cz, r, n=96):
    return [(cx + r * math.cos(i / n * math.tau), y, cz + r * math.sin(i / n * math.tau)) for i in range(n)]


def round_rect_xz(x0, x1, y, z0, z1, cr, n=8):
    pts = []
    for (cx, cz, a0) in ((x1 - cr, z1 - cr, 0), (x0 + cr, z1 - cr, 90), (x0 + cr, z0 + cr, 180), (x1 - cr, z0 + cr, 270)):
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            pts.append((cx + cr * math.cos(a), y, cz + cr * math.sin(a)))
    return pts


def look_at(obj, target):
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def area(name, loc, target, power, color, sx, sy=None, grp="Arch"):
    d = bpy.data.lights.new(name, "AREA"); d.energy = power; d.color = color; d.size = sx
    if sy:
        d.shape = "RECTANGLE"; d.size_y = sy
    o = link(bpy.data.objects.new(name, d)); o.location = loc; look_at(o, target); o.visible_camera = False
    return group(o, grp)


def spot(name, loc, target, power, color, deg, blend=0.6, grp="Arch"):
    d = bpy.data.lights.new(name, "SPOT"); d.energy = power; d.color = color
    d.spot_size = math.radians(deg); d.spot_blend = blend; d.shadow_soft_size = 0.08
    o = link(bpy.data.objects.new(name, d)); o.location = loc; look_at(o, target)
    return group(o, grp)


# ------------------------------------------------------------------ world: Vice dusk sky
SUN_AZ, SUN_EL = math.radians(args.sunaz), math.radians(args.sunelev)
sun_dir = Vector((math.sin(SUN_AZ) * math.cos(SUN_EL), math.cos(SUN_AZ) * math.cos(SUN_EL), math.sin(SUN_EL)))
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
sky.sun_elevation = SUN_EL; sky.sun_rotation = SUN_AZ
sky.altitude = 20.0; sky.air_density = 1.4; sky.dust_density = 2.4; sky.ozone_density = 2.2
tc = wn.new("ShaderNodeTexCoord")
sep = wn.new("ShaderNodeSeparateXYZ"); wt.links.new(tc.outputs["Generated"], sep.inputs[0])
Zs, Xs, Ys = sep.outputs["Z"], sep.outputs["X"], sep.outputs["Y"]
ramp = wn.new("ShaderNodeValToRGB"); wt.links.new(Zs, ramp.inputs["Fac"])
stops = [(0.0, (1.0, 0.36, 0.08)), (0.17, (1.0, 0.24, 0.10)), (0.25, (1.0, 0.09, 0.30)), (0.34, (0.55, 0.05, 0.50)), (0.55, (0.13, 0.03, 0.36)), (1.0, (0.02, 0.012, 0.12))]
ramp.color_ramp.elements[0].position = stops[0][0]; ramp.color_ramp.elements[0].color = rgb(stops[0][1])
ramp.color_ramp.elements[1].position = stops[-1][0]; ramp.color_ramp.elements[1].color = rgb(stops[-1][1])
for p, c in stops[1:-1]:
    e = ramp.color_ramp.elements.new(p); e.color = rgb(c)
gr0 = mixc(wt, 0.35, sky.outputs[0], (1.0, 0.55, 0.80, 1.0), "MULTIPLY")
nsc = wn.new("ShaderNodeVectorMath"); nsc.operation = "SCALE"; wt.links.new(gr0, nsc.inputs[0]); nsc.inputs["Scale"].default_value = 0.10
vice = wn.new("ShaderNodeVectorMath"); vice.operation = "SCALE"
wt.links.new(ramp.outputs["Color"], vice.inputs[0]); vice.inputs["Scale"].default_value = 2.3
dotn = wn.new("ShaderNodeVectorMath"); dotn.operation = "DOT_PRODUCT"
wt.links.new(tc.outputs["Generated"], dotn.inputs[0]); dotn.inputs[1].default_value = sun_dir
cool = wn.new("ShaderNodeValToRGB"); wt.links.new(Zs, cool.inputs["Fac"])
cool.color_ramp.elements[0].position = 0.0; cool.color_ramp.elements[0].color = (0.10, 0.38, 0.62, 1.0)
cool.color_ramp.elements[1].position = 1.0; cool.color_ramp.elements[1].color = (0.006, 0.012, 0.07, 1.0)
ce = cool.color_ramp.elements.new(0.28); ce.color = (0.04, 0.14, 0.42, 1.0)
warmth = maprange(wt, dotn.outputs["Value"], -0.25, 0.80)
base_sky = mixc(wt, 1.0, nsc.outputs[0], mixc(wt, warmth, cool.outputs["Color"], vice.outputs[0]), "ADD")
sunness = math_node(wt, "POWER", math_node(wt, "MAXIMUM", dotn.outputs["Value"], 0.0), 5.0)
zc = math_node(wt, "MAXIMUM", Zs, 0.03)
cvec = wn.new("ShaderNodeCombineXYZ")
put(cvec.inputs[0], math_node(wt, "MULTIPLY", math_node(wt, "DIVIDE", Xs, zc), 0.30)); put(cvec.inputs[1], math_node(wt, "DIVIDE", Ys, zc))
cn = wn.new("ShaderNodeTexNoise"); wt.links.new(cvec.outputs[0], cn.inputs["Vector"])
setin(cn, "Scale", 1.25); setin(cn, "Detail", 9.0); setin(cn, "Roughness", 0.62); setin(cn, "Distortion", 0.6)
cmask = maprange(wt, cn.outputs[0], 0.47, 0.62)
band = math_node(wt, "MULTIPLY", maprange(wt, Zs, 0.10, 0.19), maprange(wt, Zs, 0.34, 0.75, 1.0, 0.0))
camount = math_node(wt, "MULTIPLY", math_node(wt, "MULTIPLY", cmask, band), 0.92)
ccol = mixc(wt, sunness, (0.16, 0.03, 0.22, 1.0), (4.0, 0.9, 0.35, 1.0))
wt.links.new(mixc(wt, camount, base_sky, ccol), bg.inputs["Color"])
bg.inputs["Strength"].default_value = args.sky
attempt("world lightgroup", lambda: (vl.lightgroups.add(name="Sky"), LG.add("Sky"), setattr(world, "lightgroup", "Sky")))
sun_d = bpy.data.lights.new("Sun", "SUN"); sun_d.energy = 2.0; sun_d.color = (1.0, 0.5, 0.25); sun_d.angle = math.radians(1.6)
sun = link(bpy.data.objects.new("Sun", sun_d)); sun.rotation_euler = (-sun_dir).to_track_quat("-Z", "Y").to_euler()
group(sun, "Sky")

# ------------------------------------------------------------------ materials
def stucco(name, color):
    m, nt, b = new_mat(name)
    dark = tuple(c * 0.70 for c in color)
    col = mixc(nt, maprange(nt, noise(nt, 1.3, 6.0, 0.6), 0.35, 0.75), rgb(color), rgb(dark))
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion"); setin(ao, "Distance", 0.7)
    occl = mixc(nt, 0.62, col, (0.0, 0.0, 0.0, 1.0))
    put(b.inputs["Base Color"], mixc(nt, ao.outputs["AO"], occl, col))
    setin(b, "Roughness", 0.8)
    bump(nt, b, noise(nt, 150.0, 4.0), 0.16, 0.01)
    return m

STUCCO_W = stucco("StuccoCream", (0.74, 0.74, 0.70))
STUCCO_P = stucco("StuccoPink", (0.80, 0.26, 0.36))
TRIM = principled("Trim", (0.86, 0.86, 0.84), rough=0.4)
TURQ = principled("Turquoise", (0.03, 0.52, 0.52), rough=0.3)
NAVY = principled("NavyPanel", (0.006, 0.010, 0.035), rough=0.14, coat=1.0)
GOLD = principled("Gold", (1.0, 0.64, 0.24), metallic=1.0, rough=0.16)
CHROME = principled("Chrome", (0.92, 0.92, 0.94), metallic=1.0, rough=0.07)
LACQ = principled("DoorLacquer", (0.30, 0.01, 0.07), rough=0.10, coat=1.0)
DARK = principled("Dark", (0.02, 0.02, 0.025), rough=0.5)
SOIL = principled("Soil", (0.05, 0.035, 0.025), rough=0.95)
N = args.neon
N_MAG = emit("NeonMagenta", (1.0, 0.03, 0.36), 7.0 * N)
N_CYAN = emit("NeonCyan", (0.02, 0.75, 1.0), 8.0 * N)
N_HOT = emit("NeonHotPink", (1.0, 0.16, 0.45), 10.0 * N)
E_BULB = emit("Bulbs", (1.0, 0.66, 0.36), 26.0)
E_SCONCE = emit("Sconce", (1.0, 0.55, 0.28), 4.5)
E_PORT = emit("Porthole", (1.0, 0.14, 0.45), 3.0)

# glass blocks: glowing grid
GB, gnt, gb = new_mat("GlassBlock")
gg = gnt.nodes.new("ShaderNodeNewGeometry"); gs = gnt.nodes.new("ShaderNodeSeparateXYZ"); gnt.links.new(gg.outputs["Position"], gs.inputs[0])
gv = gnt.nodes.new("ShaderNodeCombineXYZ"); put(gv.inputs[0], gs.outputs["X"]); put(gv.inputs[1], gs.outputs["Z"])
gbr = gnt.nodes.new("ShaderNodeTexBrick"); gbr.offset = 0.0
gnt.links.new(gv.outputs[0], gbr.inputs["Vector"])
setin(gbr, "Scale", 1.0); setin(gbr, "Brick Width", 0.21); setin(gbr, "Row Height", 0.21); setin(gbr, "Mortar Size", 0.012)
setin(gbr, "Mortar Smooth", 0.4); setin(gbr, "Bias", 0.0)
setin(gbr, "Color1", (1.0, 0.44, 0.12, 1)); setin(gbr, "Color2", (1.0, 0.30, 0.16, 1)); setin(gbr, "Mortar", (0, 0, 0, 1))
setin(gb, "Base Color", (0.03, 0.03, 0.04, 1)); setin(gb, "Roughness", 0.07)
setin(gb, ["Emission Color", "Emission"], gbr.outputs[0])
setin(gb, "Emission Strength", maprange(gnt, gbr.outputs[1], 0.0, 1.0, 1.1, 0.0, smooth=False))
bump(gnt, gb, gbr.outputs[1], 0.5, 0.01)

# wet asphalt with puddles
ASPH, ant, ab = new_mat("WetAsphalt")
puddle = maprange(ant, noise(ant, 0.20, 3.0, 0.5, 0.4), 0.46, 0.57)
setin(ab, "Base Color", (0.012, 0.013, 0.018, 1)); setin(ab, "IOR", 1.33)
setin(ab, "Roughness", maprange(ant, puddle, 0.0, 1.0, 0.21, 0.012, smooth=False))
bump(ant, ab, noise(ant, 26.0, 6.0, 0.65), maprange(ant, puddle, 0.0, 1.0, 0.45, 0.0, smooth=False), 0.02)

# wet terrazzo sidewalk
SIDE, snt, sb = new_mat("Sidewalk")
sg = snt.nodes.new("ShaderNodeNewGeometry")
vor = snt.nodes.new("ShaderNodeTexVoronoi"); snt.links.new(sg.outputs["Position"], vor.inputs["Vector"]); setin(vor, "Scale", 55.0)
put(sb.inputs["Base Color"], mixc(snt, maprange(snt, vor.outputs[0], 0.0, 0.25), (0.13, 0.12, 0.12, 1), (0.36, 0.34, 0.33, 1)))
setin(sb, "Roughness", maprange(snt, noise(snt, 0.6, 3.0), 0.4, 0.6, 0.05, 0.3))
ss = snt.nodes.new("ShaderNodeSeparateXYZ"); snt.links.new(sg.outputs["Position"], ss.inputs[0])
sv = snt.nodes.new("ShaderNodeCombineXYZ"); put(sv.inputs[0], ss.outputs["X"]); put(sv.inputs[1], ss.outputs["Y"])
sbr = snt.nodes.new("ShaderNodeTexBrick"); sbr.offset = 0.0; snt.links.new(sv.outputs[0], sbr.inputs["Vector"])
setin(sbr, "Scale", 1.0); setin(sbr, "Brick Width", 1.6); setin(sbr, "Row Height", 1.6); setin(sbr, "Mortar Size", 0.012)
bump(snt, sb, sbr.outputs[1], 0.5, 0.01)

CARPET, cnt, cb = new_mat("Carpet")
setin(cb, "Base Color", (0.30, 0.008, 0.02, 1)); setin(cb, "Roughness", 0.95); setin(cb, ["Sheen Weight", "Sheen"], 1.0)
bump(cnt, cb, noise(cnt, 400.0, 2.0), 0.3, 0.005)
ROPE = principled("Rope", (0.35, 0.01, 0.03), rough=0.8)

TRUNK, tnt, tb = new_mat("Bark")
setin(tb, "Base Color", (0.15, 0.10, 0.065, 1)); setin(tb, "Roughness", 0.85)
wave = tnt.nodes.new("ShaderNodeTexWave"); wave.bands_direction = "Z"; setin(wave, "Scale", 2.6); setin(wave, "Distortion", 2.5)
bump(tnt, tb, wave.outputs[0], 0.7, 0.03)
LEAF, lnt, lb = new_mat("Leaf")
setin(lb, "Base Color", (0.035, 0.11, 0.03, 1)); setin(lb, "Roughness", 0.45)
trl = lnt.nodes.new("ShaderNodeBsdfTranslucent"); setin(trl, "Color", (0.30, 0.36, 0.05, 1))
lm = lnt.nodes.new("ShaderNodeMixShader"); lm.inputs[0].default_value = 0.35
lnt.links.new(lb.outputs[0], lm.inputs[1]); lnt.links.new(trl.outputs[0], lm.inputs[2])
lnt.links.new(lm.outputs[0], lnt.nodes["Material Output"].inputs["Surface"])

# ------------------------------------------------------------------ ground
ST = -0.15
box("Street", -90, 90, -90, -3.35, ST - 0.5, ST, ASPH)
box("Sidewalk", -90, 90, -3.2, 14, -0.5, 0.0, SIDE)
box("Curb", -90, 90, -3.35, -3.2, -0.5, 0.0, principled("Curb", (0.45, 0.43, 0.40), rough=0.35), bevel=0.02)

# ------------------------------------------------------------------ building
BAY, YB, HW, HB = 5.6, -0.5, 5.6, 7.2
for s in (-1, 1):
    box("Wing", s * 2.7, s * 13, 0.0, 10, 0, HW, STUCCO_W)
box("WingMid", -2.7, 2.7, 0.0, 10, 2.5, HW, STUCCO_W)
box("WingCap", -13.1, 13.1, -0.08, 10, HW, HW + 0.12, TRIM, bevel=0.02)
box("BayUpper", -BAY, BAY, YB, 9, 2.5, HB, STUCCO_P)
for s in (-1, 1):
    box("Pier", s * 2.7, s * BAY, YB, 9, 0, 2.5, STUCCO_P)
    cyl("BayCorner", (s * BAY, -0.22, HB / 2), 0.46, HB, STUCCO_P)
    cyl("BayCornerCap", (s * BAY, -0.22, HB + 0.05), 0.52, 0.1, TRIM)
box("BayCap", -BAY - 0.06, BAY + 0.06, YB - 0.08, 9, HB, HB + 0.12, TRIM, bevel=0.02)
box("Crown1", -3.4, 3.4, YB, 8, HB + 0.12, 7.95, STUCCO_P)
box("Crown1Cap", -3.48, 3.48, YB - 0.08, 8, 7.95, 8.05, TRIM, bevel=0.02)
box("Crown2", -2.0, 2.0, YB, 8, 8.05, 8.9, STUCCO_P)
box("Crown2Cap", -2.08, 2.08, YB - 0.08, 8, 8.9, 9.0, TRIM, bevel=0.02)
for x in (-4.5, -3.6, -2.7, 2.7, 3.6, 4.5):
    box("Pilaster", x - 0.14, x + 0.14, YB - 0.08, YB, 4.55, HB, STUCCO_P, bevel=0.015)
fin_pts = []
for x in (-1.6, 1.6):
    box("Fin", x - 0.11, x + 0.11, -1.2, YB, 4.5, 9.6, STUCCO_P, bevel=0.02)
    fin_pts.append([(x, -1.245, 4.6), (x, -1.245, 9.5)])
group(tube("FinNeon", fin_pts, 0.03, N_MAG), "Arch")
group(tube("BayRoofNeon", [[(-BAY - 0.3, YB - 0.14, HB + 0.18), (BAY + 0.3, YB - 0.14, HB + 0.18)]], 0.028, N_MAG), "Arch")

# entrance recess, doors
box("DoorWall", -2.7, 2.7, 0.30, 0.45, 0, 2.5, DARK)
box("RecessCeil", -2.7, 2.7, YB, 0.45, 2.44, 2.5, TRIM)
for s in (-1, 1):
    box("Door", s * 0.02, s * 1.25, 0.20, 0.30, 0.02, 2.28, LACQ, bevel=0.01)
    group(cyl("Porthole", (s * 0.63, 0.195, 1.58), 0.25, 0.02, E_PORT, axis="Y"), "Arch")
    tube("PortRing", [circle_xz(s * 0.63, 0.185, 1.58, 0.265, 48)], 0.022, CHROME, cyclic=True)
    tube("Handle", [[(s * 0.16, 0.13, 0.92), (s * 0.16, 0.13, 1.42)]], 0.02, CHROME)
    group(box("SideLight", s * 1.38, s * 2.62, 0.24, 0.30, 0.06, 2.28, GB), "Arch")
    box("DoorPost", s * 1.25, s * 1.38, 0.18, 0.30, 0, 2.34, CHROME)
    group(cyl("Sconce", (s * 4.15, YB - 0.10, 1.75), 0.12, 0.75, E_SCONCE), "Arch")
    for dz in (-0.41, 0.41):
        cyl("SconceCap", (s * 4.15, YB - 0.10, 1.75 + dz), 0.14, 0.07, GOLD)
box("DoorHead", -1.38, 1.38, 0.18, 0.30, 2.28, 2.40, CHROME)
area("EntranceDown", (0, -0.15, 2.40), (0, -0.4, 0), 90, (1.0, 0.50, 0.50), 3.6, 0.5)

# sign panel + canopy
box("Fascia", -5.15, 5.15, YB - 0.12, YB, 2.5, 4.35, NAVY, bevel=0.02)
for z in (2.47, 4.32):
    box("FasciaTrimH", -5.22, 5.22, YB - 0.16, YB, z, z + 0.07, GOLD, bevel=0.01)
for s in (-1, 1):
    box("FasciaTrimV", s * 5.15, s * 5.22, YB - 0.16, YB, 2.47, 4.39, GOLD, bevel=0.01)
group(tube("FasciaNeon", [round_rect_xz(-5.0, 5.0, YB - 0.165, 2.64, 4.22, 0.2)], 0.02, N_CYAN, cyclic=True), "Arch")
box("Canopy", -5.4, 5.4, -1.85, YB, 2.27, 2.40, TRIM, bevel=0.03)
cyl("CanopyEdge", (0, -1.85, 2.335), 0.075, 10.8, CHROME, axis="X", segs=24)
group(tube("CanopyNeon", [[(-5.35, -1.90, 2.21), (5.35, -1.90, 2.21)]], 0.022, N_HOT), "Arch")
bulbs = [(-4.9 + i * 0.7, y, 2.245) for i in range(15) for y in (-0.95, -1.5)]
group(spheres("CanopyBulbs", bulbs, 0.05, E_BULB), "Arch")
area("CanopyDown", (0, -1.2, 2.20), (0, -1.3, 0), 130, (1.0, 0.66, 0.40), 9.0, 0.7)

# crest above the entrance: round "GC" neon medallion
CREST = Vector((0.0, YB, 5.95))
cyl("CrestDisc", (0, YB - 0.07, CREST.z), 1.12, 0.14, NAVY, axis="Y", segs=96)
tube("CrestRim", [circle_xz(0, YB - 0.14, CREST.z, 1.12)], 0.05, GOLD, cyclic=True, res=6)
group(tube("CrestNeonA", [circle_xz(0, YB - 0.18, CREST.z, 0.99)], 0.024, N_MAG, cyclic=True), "Arch")
group(tube("CrestNeonB", [circle_xz(0, YB - 0.17, CREST.z, 0.90)], 0.013, N_CYAN, cyclic=True), "Arch")

# wings
wash = []
for s in (-1, 1):
    group(box("GlassBlocks", s * 6.5, s * 12.4, -0.04, 0.0, 0.5, 3.05, GB), "Arch")
    box("GBFrameT", s * 6.4, s * 12.5, -0.09, 0.0, 3.05, 3.15, TRIM, bevel=0.01)
    box("GBFrameB", s * 6.4, s * 12.5, -0.09, 0.0, 0.40, 0.50, TRIM, bevel=0.01)
    box("GBFrameS", s * 6.4, s * 6.5, -0.09, 0.0, 0.40, 3.15, TRIM, bevel=0.01)
    box("Eyebrow", s * 6.15, s * 13, -0.62, 0.0, 3.30, 3.42, TRIM, bevel=0.02)
    for z in (4.55, 4.80, 5.05):
        box("Stripe", s * 5.9, s * 13, -0.03, 0.0, z, z + 0.09, TURQ)
    group(tube("EyebrowNeon", [[(s * 6.2, -0.64, 3.26), (s * 12.95, -0.64, 3.26)]], 0.02, N_CYAN), "Arch")
    group(tube("BaseNeon", [[(s * 6.1, -0.06, 0.22), (s * 12.95, -0.06, 0.22)]], 0.02, N_CYAN), "Arch")
    group(tube("RoofNeon", [[(s * 6.0, -0.14, HW + 0.18), (s * 13.05, -0.14, HW + 0.18)]], 0.026, N_MAG), "Arch")
    area("WallWash", (s * 9.3, -0.85, 0.06), (s * 9.3, 0.0, 4.6), 420, (0.02, 0.50, 0.85), 6.0, 0.3)
    area("BayWash", (s * 3.6, -1.6, 2.45), (s * 3.4, YB, 6.6), 55, (1.0, 0.20, 0.55), 2.4, 0.3)


# carpet, rope posts
box("Carpet", -1.5, 1.5, -3.2, 0.2, 0.0, 0.012, CARPET)
ropes = []
for s in (-1, 1):
    for y in (-1.0, -2.9):
        cyl("Post", (s * 1.75, y, 0.48), 0.028, 0.96, GOLD, segs=20)
        cyl("PostBase", (s * 1.75, y, 0.015), 0.16, 0.03, GOLD, segs=32)
        spheres("PostTop", [(s * 1.75, y, 0.99)], 0.05, GOLD)
    ropes.append([(s * 1.75, -1.0 - 1.9 * i / 16, 0.93 - 0.20 * math.sin(math.pi * i / 16)) for i in range(17)])
tube("Ropes", ropes, 0.022, ROPE)

# ------------------------------------------------------------------ palms
def make_palm(base, height, lean_dir, lean, seed, planter=True):
    rnd = random.Random(seed)
    if planter:
        cyl("Planter", (base.x, base.y, 0.25), 0.8, 0.5, TRIM, segs=48)
        cyl("PlanterSoil", (base.x, base.y, 0.50), 0.72, 0.02, SOIL, segs=48)
    cd = bpy.data.curves.new("trunk", "CURVE"); cd.dimensions = "3D"; cd.bevel_depth = 0.19; cd.bevel_resolution = 5
    sp = cd.splines.new("NURBS"); n = 7; sp.points.add(n - 1)
    pts = []
    for i in range(n):
        u = i / (n - 1); off = lean * (u ** 2) * height
        p = Vector((base.x + lean_dir.x * off, base.y + lean_dir.y * off, base.z + u * height))
        pts.append(p); sp.points[i].co = (p.x, p.y, p.z, 1); sp.points[i].radius = 1.2 - 0.5 * u
    sp.use_endpoint_u = True; sp.order_u = 4
    link(bpy.data.objects.new("PalmTrunk", cd)); cd.materials.append(TRUNK)
    top = pts[-1]
    bm = bmesh.new()
    for k in range(18):
        ang = k / 18 * math.tau + rnd.uniform(-0.15, 0.15)
        length = height * rnd.uniform(0.34, 0.46); lift = rnd.uniform(0.1, 0.6)
        dirv = Vector((math.cos(ang), math.sin(ang), 0)); side = Vector((-dirv.y, dirv.x, 0))
        segs = 34
        for sgi in range(1, segs):
            u = sgi / segs
            spine = top + dirv * (u * length) + Vector((0, 0, lift * length * u - (u ** 1.7) * length * 0.95))
            leaf_len = length * 0.33 * math.sin(math.pi * min(1.0, u * 1.08)) + 0.05
            for sgn in (1, -1):
                tip = spine + side * sgn * leaf_len + Vector((0, 0, -leaf_len * 0.55)) + dirv * leaf_len * 0.25
                wv = dirv * 0.05
                bm.faces.new((bm.verts.new(spine - wv), bm.verts.new(spine + wv), bm.verts.new(tip)))
    me = bpy.data.meshes.new("fronds"); bm.to_mesh(me); bm.free()
    link(bpy.data.objects.new("PalmFronds", me)); me.materials.append(LEAF)
    return top

for s in (-1, 1):
    top = make_palm(Vector((s * 7.9, -1.9, 0.5)), 7.6, Vector((-s * 0.5, -0.4, 0)), 0.07, 3 + s)
    spot("PalmUp", (s * 7.9 - s * 0.55, -2.45, 0.6), top + Vector((0, 0, -1.0)), 650, (1.0, 0.60, 0.30), 55)
    spot("TrunkUp", (s * 7.9 - 1.1, -3.0, 0.15), (s * 7.9, -1.9, 4.2), 420, (1.0, 0.58, 0.28), 38)
    make_palm(Vector((s * 10.8, 13.0, 0.0)), 10.6, Vector((s * 0.3, 0.2, 0)), 0.10, 7 + s, planter=False)
    make_palm(Vector((s * 14.0, 15.0, 0.0)), 9.2, Vector((-s * 0.3, 0.3, 0)), 0.12, 11 + s, planter=False)

# ------------------------------------------------------------------ channel-letter signs
font = bpy.data.fonts.load(args.font)
UPM = 1000.0
ADV = {"G": 412, "l": 321, "i": 206, "t": 439, "c": 412, "h": 412, " ": 177, "C": 412, "u": 412, "b": 412}
RX = Matrix.Rotation(math.radians(90), 4, "X")
RETURN = principled("LetterReturn", (1.0, 0.62, 0.22), metallic=1.0, rough=0.2)
HALO = emit("LetterHalo", (0.03, 0.70, 1.0), 11.0)


def text_mesh(ch, size, extrude, bevel, offset, fill="BOTH"):
    cu = bpy.data.curves.new("t", "FONT"); cu.body = ch; cu.font = font; cu.size = size
    cu.align_x = "LEFT"; cu.extrude = extrude; cu.bevel_depth = bevel; cu.bevel_resolution = 3
    cu.offset = offset; cu.resolution_u = 12; cu.fill_mode = fill
    ob = link(bpy.data.objects.new("tmp", cu))
    bpy.context.view_layer.update()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(ob, do_unlink=True); bpy.data.curves.remove(cu)
    return me


def outline_loops(ch, size, offset):
    """Outline polylines of a glyph (text space), from the boundary of its flat filled mesh."""
    me = text_mesh(ch, size, 0.0, 0.0, offset, fill="FRONT")
    bm = bmesh.new(); bm.from_mesh(me); bpy.data.meshes.remove(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bm.verts.index_update(); bm.verts.ensure_lookup_table()
    adj = {}
    for e in bm.edges:
        if len(e.link_faces) == 1:
            a, b = e.verts[0].index, e.verts[1].index
            adj.setdefault(a, []).append(b); adj.setdefault(b, []).append(a)
    loops, seen = [], set()
    for start in adj:
        if start in seen:
            continue
        loop = [start]; seen.add(start); cur = start
        while True:
            nxt = next((n for n in adj[cur] if n not in seen), None)
            if nxt is None:
                break
            loop.append(nxt); seen.add(nxt); cur = nxt
        if len(loop) > 2:
            loops.append([bm.verts[i].co.copy() for i in loop])
    bm.free()
    return loops


def build_sign(text, width, center, depth, standoff, face_mat, tube_mat, tube_r, groups):
    """Extruded channel letters with glowing faces, a neon outline tube and a halo back-light. Returns the letter objects."""
    size = width / (sum(ADV[ch] for ch in text) / UPM)
    E, B = depth / 2, 0.012 * size
    meshes, ymin, ymax = [], 1e9, -1e9
    for ch in text:
        if ch == " ":
            meshes.append(None); continue
        me = text_mesh(ch, size, E, B, 0.0)
        ys = [v.co.y for v in me.vertices]; ymin = min(ymin, min(ys)); ymax = max(ymax, max(ys))
        meshes.append(me)
    root = link(bpy.data.objects.new("Sign_" + text.replace(" ", ""), None))
    root.location = Vector(center) + Vector((0, -(standoff + E + B), 0))
    out, xcur, zbase, li = [], -width / 2, -(ymin + ymax) / 2, 0
    for ch, me in zip(text, meshes):
        if me is not None:
            bm = bmesh.new(); bm.from_mesh(me); bpy.data.meshes.remove(me)
            for f in bm.faces:
                f.material_index = 0 if f.normal.z > 0.9 else (2 if f.normal.z < -0.9 else 1)
            gl = bm.verts.layers.float.new("g")
            for v in bm.verts:
                v[gl] = min(1.0, max(0.0, (v.co.y - ymin) / (ymax - ymin)))
            xs = [v.co.x for v in bm.verts]; ysl = [v.co.y for v in bm.verts]
            c = Vector(((min(xs) + max(xs)) / 2, (min(ysl) + max(ysl)) / 2, 0.0))
            bmesh.ops.translate(bm, verts=bm.verts, vec=-c)
            m2 = bpy.data.meshes.new("L_" + ch); bm.to_mesh(m2); bm.free()
            for m in (face_mat, RETURN, HALO):
                m2.materials.append(m)
            ob = link(bpy.data.objects.new("L_" + ch, m2)); ob.parent = root
            ob.rotation_euler = (math.radians(90), 0, 0)
            ob.location = Vector((xcur, 0.0, zbase)) + (RX @ c)
            g = groups[li] if isinstance(groups, list) else groups
            group(ob, g)
            loops = attempt("outline " + ch, lambda: outline_loops(ch, size, 0.6 * B)) or []
            if loops:
                pts = [[(p.x - c.x, p.y - c.y, E + B + tube_r * 0.9) for p in lp] for lp in loops]
                tb = tube("T_" + ch, pts, tube_r, tube_mat, cyclic=True, res=3)
                tb.parent = root; tb.rotation_euler = ob.rotation_euler; tb.location = ob.location
                group(tb, g)
            out.append(ob); li += 1
        xcur += ADV[ch] / UPM * size
    print("Sign", text, "letters", len(out), "size", round(size, 3), "height", round(ymax - ymin, 2))
    return out


def face_material(name, strength):
    m, nt, b = new_mat(name)
    attr = nt.nodes.new("ShaderNodeAttribute"); attr.attribute_name = "g"
    fr = nt.nodes.new("ShaderNodeValToRGB"); nt.links.new(attr.outputs["Fac"], fr.inputs["Fac"])
    st = [(0.0, (1.0, 0.0, 0.30)), (0.30, (1.0, 0.02, 0.10)), (0.58, (1.0, 0.16, 0.0)), (0.82, (1.0, 0.40, 0.0)), (1.0, (1.0, 0.76, 0.04))]
    fr.color_ramp.elements[0].position = 0.0; fr.color_ramp.elements[0].color = rgb(st[0][1])
    fr.color_ramp.elements[1].position = 1.0; fr.color_ramp.elements[1].color = rgb(st[-1][1])
    for p, c in st[1:-1]:
        e = fr.color_ramp.elements.new(p); e.color = rgb(c)
    nt.links.new(fr.outputs["Color"], b.inputs["Base Color"])
    setin(b, "Roughness", 0.25)
    setin(b, ["Emission Color", "Emission"], fr.outputs["Color"]); setin(b, "Emission Strength", strength)
    return m

SIGN_C = Vector((0.0, YB - 0.12, 3.42))
N_SIGN = emit("NeonSignTube", (1.0, 0.32, 0.52), 8.0 * N)
letters = build_sign("Glitch Club", 8.9, SIGN_C, 0.42, 0.10, face_material("SignFace", args.face), N_SIGN, 0.016,
                     ["L%d" % i for i in range(10)])
build_sign("GC", 1.26, Vector((0.0, YB - 0.14, CREST.z)), 0.16, 0.05, face_material("CrestFace", args.face * 1.1), N_SIGN, 0.008, "Arch")

# ------------------------------------------------------------------ camera
cam_data = bpy.data.cameras.new("Cam"); cam_data.clip_start = 0.1; cam_data.clip_end = 40000.0
cam = link(bpy.data.objects.new("Cam", cam_data)); scene.camera = cam
if MODE == "avatar":
    RES = (800, 800); cam_data.lens = 85
    tgt = Vector((0.0, YB - 0.2, CREST.z))
    cam.location = tgt + Vector((-2.3, -7.0, -1.5)); look_at(cam, tgt)
    cam_data.dof.use_dof = True; cam_data.dof.focus_distance = (tgt - cam.location).length; cam_data.dof.aperture_fstop = 2.8
else:
    RES = (2048, 1152); cam_data.lens = 50
    az = math.radians(args.camaz); D = 25.7
    tgt = Vector((0.0, SIGN_C.y - 0.3, SIGN_C.z))
    cam.location = (tgt.x - D * math.sin(az), tgt.y - D * math.cos(az), ST + 1.1)
    cam.rotation_euler = (math.radians(90), 0.0, -az)              # level camera: verticals stay vertical
    cam_data.shift_y = (tgt.z - cam.location.z) / (D * 36.0 / cam_data.lens)   # lens shift brings the sign to the centre

# ------------------------------------------------------------------ render settings
scene.view_settings.exposure = args.exposure
r = scene.render
r.resolution_x, r.resolution_y = RES; r.resolution_percentage = args.pct
r.engine = "CYCLES"
c = scene.cycles
c.samples = args.samples; c.use_adaptive_sampling = True; c.adaptive_threshold = 0.012; c.adaptive_min_samples = 16
c.use_denoising = True
attempt("denoiser", lambda: setattr(c, "denoiser", "OPENIMAGEDENOISE"))
attempt("denoise quality", lambda: setattr(c, "denoising_quality", "HIGH"))
c.max_bounces = 6; c.glossy_bounces = 4; c.transmission_bounces = 2; c.diffuse_bounces = 3
c.caustics_reflective = False; c.caustics_refractive = False
c.sample_clamp_indirect = 8.0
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
print("View:", scene.view_settings.view_transform, "/", scene.view_settings.look, "| light groups:", sorted(LG))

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

here = os.path.dirname(os.path.abspath(__file__))
out = os.path.abspath(args.out); os.makedirs(os.path.dirname(out), exist_ok=True)


def setup_comp():
    scene.use_nodes = True
    ct = scene.node_tree; cnodes = ct.nodes
    rl = cnodes.get("Render Layers") or cnodes.new("CompositorNodeRLayers")
    comp = cnodes.get("Composite") or cnodes.new("CompositorNodeComposite")
    glare = cnodes.new("CompositorNodeGlare")
    for gt in ("BLOOM", "FOG_GLOW"):
        try:
            glare.glare_type = gt; break
        except TypeError:
            continue
    for nm, val in (("Threshold", 1.2), ("Strength", 0.22), ("Size", 0.4), ("Saturation", 1.0)):
        if nm in glare.inputs:
            glare.inputs[nm].default_value = val
    ct.links.new(rl.outputs["Image"], glare.inputs[0]); ct.links.new(glare.outputs[0], comp.inputs[0])
    if args.passes:
        vl.cycles.denoising_store_passes = True
        fo = cnodes.new("CompositorNodeOutputFile")
        fo.base_path = os.path.join(here, "out", "passes"); os.makedirs(fo.base_path, exist_ok=True)
        fo.format.file_format = "OPEN_EXR"; fo.format.color_depth = "16"; fo.format.exr_codec = "DWAA"
        fo.file_slots.clear()
        for g in sorted(LG):
            src = rl.outputs.get("Combined_" + g)
            if src is None:
                print("WARN no pass for light group", g); continue
            dn = cnodes.new("CompositorNodeDenoise")
            ct.links.new(src, dn.inputs["Image"])
            for a, b in (("Denoising Normal", "Normal"), ("Denoising Albedo", "Albedo")):
                if rl.outputs.get(a) is not None and b in dn.inputs:
                    ct.links.new(rl.outputs[a], dn.inputs[b])
            fo.file_slots.new(g + "_")
            ct.links.new(dn.outputs[0], fo.inputs[-1])
        print("Passes ->", fo.base_path)

attempt("compositor", setup_comp)
r.image_settings.file_format = "PNG"; r.image_settings.color_depth = "16"; r.image_settings.color_mode = "RGB"
r.filepath = out
if args.blend:
    attempt("save blend", lambda: bpy.ops.wm.save_as_mainfile(filepath=os.path.splitext(out)[0] + ".blend"))
bpy.ops.render.render(write_still=True)
print("WROTE", out)
