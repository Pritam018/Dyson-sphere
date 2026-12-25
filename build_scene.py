"""Builds dyson_sphere.blend (20 s, 10 shots, 24 fps) for Blender 5.3.

    blender -b --factory-startup -P build_scene.py -- --out dyson_sphere.blend

Everything is procedural: no textures, HDRIs or add-ons. Z is up, the star sits
at the origin with radius 10, and azimuth 270 deg faces the hero camera.
"""
import bpy, bmesh, math, random, sys, os
from mathutils import Vector, Matrix

ARGV = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = ARGV[ARGV.index("--out") + 1] if "--out" in ARGV else "dyson_sphere.blend"

FPS, SHOT_LEN, N_SHOTS = 24, 48, 10
END = SHOT_LEN * N_SHOTS
rng = random.Random(7)
rad = math.radians
TAU = math.tau

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.edit.keyframe_new_interpolation_type = 'LINEAR'
scene = bpy.context.scene
scene.frame_start, scene.frame_end = 1, END
scene.render.fps = FPS


def collection(name):
    c = bpy.data.collections.new(name)
    scene.collection.children.link(c)
    return c


COL = {k: collection("COL_" + k) for k in
       ("Star", "Cage", "Gears", "Outer", "Ships", "Lights", "Cameras",
        "Shot02", "Shot06", "Shot07", "Shot10")}


def new_obj(name, data, col, parent=None, loc=None, rot=None):
    o = bpy.data.objects.new(name, data)
    COL[col].objects.link(o)
    if parent:
        o.parent = parent
    if loc is not None:
        o.location = loc
    if rot is not None:
        o.rotation_euler = rot
    return o


def spin(obj, degrees, axis=2):
    """Constant rotation of `degrees` over the whole film about a local axis."""
    degrees *= 0.65
    base = obj.rotation_euler[axis]
    obj.rotation_euler[axis] = base
    obj.keyframe_insert('rotation_euler', index=axis, frame=1)
    obj.rotation_euler[axis] = base + rad(degrees)
    obj.keyframe_insert('rotation_euler', index=axis, frame=END)


# ------------------------------------------------------------------ materials
def material(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.node_tree.nodes.clear()
    return m


class Nodes:
    """Tiny helper for wiring shader nodes."""
    def __init__(self, tree):
        self.t = tree

    def n(self, kind, **props):
        node = self.t.nodes.new(kind)
        for k, v in props.items():
            setattr(node, k, v)
        return node

    def link(self, a, b):
        self.t.links.new(a, b)

    def put(self, sock, value):
        if isinstance(value, bpy.types.NodeSocket):
            self.link(value, sock)
        else:
            sock.default_value = value

    def math(self, op, a, b=None, clamp=False):
        node = self.n('ShaderNodeMath', operation=op, use_clamp=clamp)
        self.put(node.inputs[0], a)
        if b is not None:
            self.put(node.inputs[1], b)
        return node.outputs[0]

    def noise(self, vec, scale, detail=4, rough=0.55, distortion=0.0, w=None):
        node = self.n('ShaderNodeTexNoise', noise_dimensions='4D' if w is not None else '3D')
        self.put(node.inputs['Vector'], vec)
        node.inputs['Scale'].default_value = scale
        node.inputs['Detail'].default_value = detail
        node.inputs['Roughness'].default_value = rough
        node.inputs['Distortion'].default_value = distortion
        if w is not None:
            node.inputs['W'].default_value = w[0]
            node.inputs['W'].keyframe_insert('default_value', frame=1)
            node.inputs['W'].default_value = w[1]
            node.inputs['W'].keyframe_insert('default_value', frame=END)
        return node.outputs[0]

    def ramp(self, fac, stops):
        node = self.n('ShaderNodeValToRGB')
        els = node.color_ramp.elements
        while len(els) < len(stops):
            els.new(0.5)
        for el, (pos, col) in zip(els, stops):
            el.position = pos
            el.color = (*col, 1.0) if len(col) == 3 else col
        self.put(node.inputs[0], fac)
        return node.outputs[0]

    def range(self, value, a, b, c=0.0, d=1.0):
        node = self.n('ShaderNodeMapRange', clamp=True)
        self.put(node.inputs[0], value)
        for i, v in zip((1, 2, 3, 4), (a, b, c, d)):
            node.inputs[i].default_value = v
        return node.outputs[0]


def metal(name, color, rough, metallic=0.9, panel_scale=1.6):
    m = material(name)
    N = Nodes(m.node_tree)
    out = N.n('ShaderNodeOutputMaterial')
    bsdf = N.n('ShaderNodeBsdfPrincipled')
    co = N.n('ShaderNodeTexCoord').outputs['Object']
    cells = N.n('ShaderNodeTexVoronoi', distance='CHEBYCHEV')
    cells.inputs['Scale'].default_value = panel_scale
    N.link(co, cells.inputs['Vector'])
    sep = N.n('ShaderNodeSeparateColor')
    N.link(cells.outputs['Color'], sep.inputs[0])
    grime = N.noise(co, 2.2, detail=6, rough=0.65)
    value = N.math('MULTIPLY', N.range(sep.outputs[0], 0, 1, 0.62, 1.3),
                   N.range(grime, 0.35, 0.68, 0.55, 1.15))
    ao = N.n('ShaderNodeAmbientOcclusion', samples=4)
    ao.inputs['Distance'].default_value = 0.7
    value = N.math('MULTIPLY', value, N.range(N.math('POWER', ao.outputs['AO'], 1.6), 0.0, 1.0, 0.12, 1.12))
    worn = N.n('ShaderNodeMix', data_type='RGBA')
    N.put(worn.inputs[0], N.math('MULTIPLY', N.range(N.noise(co, 0.75, detail=8, rough=0.7), 0.53, 0.66), 0.7))
    worn.inputs[6].default_value = (*color, 1)
    worn.inputs[7].default_value = (color[0] * 0.85 + 0.05, color[1] * 0.45 + 0.012, color[2] * 0.2, 1)
    tint = N.n('ShaderNodeVectorMath', operation='SCALE')
    N.link(worn.outputs[2], tint.inputs[0])
    N.put(tint.inputs['Scale'], value)
    N.link(tint.outputs[0], bsdf.inputs['Base Color'])
    bsdf.inputs['Metallic'].default_value = metallic
    N.put(bsdf.inputs['Roughness'], N.range(grime, 0.3, 0.7, rough - 0.12, rough + 0.18))
    bump = N.n('ShaderNodeBump')
    bump.inputs['Strength'].default_value = 0.35
    bump.inputs['Distance'].default_value = 0.08
    N.link(N.math('ADD', sep.outputs[1], N.math('MULTIPLY', grime, 0.6)), bump.inputs['Height'])
    N.link(bump.outputs[0], bsdf.inputs['Normal'])
    N.link(bsdf.outputs[0], out.inputs['Surface'])
    return m


def emissive(name, color, strength):
    m = material(name)
    N = Nodes(m.node_tree)
    out = N.n('ShaderNodeOutputMaterial')
    e = N.n('ShaderNodeEmission')
    e.inputs['Color'].default_value = (*color, 1)
    e.inputs['Strength'].default_value = strength
    N.link(e.outputs[0], out.inputs['Surface'])
    m.cycles.emission_sampling = 'NONE'
    return m


def solar(name, glow):
    """Photovoltaic cells drawn from UVs (u along, v across, in scene units)."""
    m = material(name)
    N = Nodes(m.node_tree)
    out = N.n('ShaderNodeOutputMaterial')
    bsdf = N.n('ShaderNodeBsdfPrincipled')
    uv = N.n('ShaderNodeSeparateXYZ')
    N.link(N.n('ShaderNodeTexCoord').outputs['UV'], uv.inputs[0])

    def lines(coord, pitch, width):
        f = N.math('FRACT', N.math('MULTIPLY', coord, 1.0 / pitch))
        return N.math('LESS_THAN', f, width)

    fine = N.math('MAXIMUM', lines(uv.outputs[0], 0.34, 0.07), lines(uv.outputs[1], 0.34, 0.07))
    coarse = N.math('MAXIMUM', lines(uv.outputs[0], 1.36, 0.05), lines(uv.outputs[1], 1.36, 0.05))
    grid = N.math('MAXIMUM', fine, coarse)
    base = N.ramp(grid, [(0.0, (0.012, 0.034, 0.11)), (1.0, (0.42, 0.38, 0.32))])
    N.link(base, bsdf.inputs['Base Color'])
    bsdf.inputs['Metallic'].default_value = 0.85
    N.put(bsdf.inputs['Roughness'], N.range(grid, 0, 1, 0.16, 0.45))
    if glow:
        patchy = N.noise(N.n('ShaderNodeTexCoord').outputs['Object'], 0.9)
        bsdf.inputs['Emission Color'].default_value = (1.0, 0.36, 0.05, 1)
        cell = N.math('SUBTRACT', 1.0, grid)
        s = N.math('ADD', N.math('MULTIPLY', grid, 1.3), N.math('MULTIPLY', cell, 0.16))
        N.put(bsdf.inputs['Emission Strength'], N.math('MULTIPLY', s, N.range(patchy, 0.4, 0.65, 0.15, 1.2)))
    N.link(bsdf.outputs[0], out.inputs['Surface'])
    m.cycles.emission_sampling = 'NONE'
    return m


def trail_material():
    m = material('MAT_Engine_Trail')
    N = Nodes(m.node_tree)
    out = N.n('ShaderNodeOutputMaterial')
    uv = N.n('ShaderNodeSeparateXYZ')
    N.link(N.n('ShaderNodeTexCoord').outputs['UV'], uv.inputs[0])
    em = N.n('ShaderNodeEmission')
    em.inputs['Color'].default_value = (0.25, 0.55, 1.0, 1)
    N.put(em.inputs['Strength'], N.math('MULTIPLY', N.math('POWER', uv.outputs[0], 2.2), 3.5))
    tr = N.n('ShaderNodeBsdfTransparent')
    add = N.n('ShaderNodeAddShader')
    N.link(tr.outputs[0], add.inputs[0])
    N.link(em.outputs[0], add.inputs[1])
    N.link(add.outputs[0], out.inputs['Surface'])
    m.cycles.emission_sampling = 'NONE'
    return m


MATS = [
    metal("MAT_Hull_Dark", (0.14, 0.145, 0.16), 0.38),            # 0
    metal("MAT_Hull_Mid", (0.32, 0.31, 0.29), 0.36),               # 1
    metal("MAT_Hull_Light", (0.55, 0.49, 0.40), 0.42, 0.75),        # 2
    metal("MAT_Bronze", (0.48, 0.30, 0.13), 0.38, 1.0),             # 3
    metal("MAT_Recess", (0.018, 0.018, 0.022), 0.65, 0.5),          # 4
    emissive("MAT_Window_Warm", (1.0, 0.55, 0.18), 3.6),            # 5
    emissive("MAT_Light_Blue", (0.30, 0.60, 1.0), 8.0),             # 6
    solar("MAT_Solar", False),                                      # 7
    solar("MAT_Solar_Amber", True),                                 # 8
    emissive("MAT_Engine", (0.35, 0.65, 1.0), 22.0),                # 9
    trail_material(),                                               # 10
    metal("MAT_Paint_Ochre", (0.62, 0.27, 0.035), 0.5, 0.45),       # 11
    emissive("MAT_Beacon_Red", (1.0, 0.035, 0.015), 7.0),          # 12
    emissive("MAT_Collector_Tip", (1.0, 0.42, 0.05), 5.0),         # 13
]
DARK, MID, LIGHT, BRONZE, RECESS, WARM, BLUE, PANEL, AMBER, ENGINE, TRAIL, PAINT, RED, TIP = range(14)


# ------------------------------------------------------------------- geometry
_box_cache = {}


def chamfer_box(sx, sy, sz):
    key = (round(sx, 4), round(sy, 4), round(sz, 4))
    if key in _box_cache:
        return _box_cache[key]
    h = (sx / 2, sy / 2, sz / 2)
    c = min(0.045, min(h) * 0.45)
    verts, index = [], {}
    for a in (-1, 1):
        for b in (-1, 1):
            for d in (-1, 1):
                s = (a, b, d)
                for axis in range(3):
                    index[(s, axis)] = len(verts)
                    verts.append(Vector([s[i] * (h[i] if i == axis else h[i] - c) for i in range(3)]))
    faces = []
    for axis in range(3):
        u, v = [i for i in range(3) if i != axis]
        for side in (-1, 1):
            f = []
            for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                s = [0, 0, 0]
                s[axis], s[u], s[v] = side, su, sv
                f.append(index[(tuple(s), axis)])
            faces.append(f)
    for along in range(3):
        u, v = [i for i in range(3) if i != along]
        for su in (-1, 1):
            for sv in (-1, 1):
                p, q = [0, 0, 0], [0, 0, 0]
                p[along], q[along] = -1, 1
                p[u] = q[u] = su
                p[v] = q[v] = sv
                p, q = tuple(p), tuple(q)
                faces.append([index[(p, u)], index[(q, u)], index[(q, v)], index[(p, v)]])
    for a in (-1, 1):
        for b in (-1, 1):
            for d in (-1, 1):
                faces.append([index[((a, b, d), i)] for i in range(3)])
    for f in faces:  # convex and centred: orient every face outward
        p0, p1, p2 = verts[f[0]], verts[f[1]], verts[f[2]]
        if (p1 - p0).cross(p2 - p0).dot(sum((verts[i] for i in f), Vector())) < 0:
            f.reverse()
    _box_cache[key] = (verts, faces)
    return verts, faces


class MB:
    """Accumulates many parts into one mesh."""
    def __init__(self):
        self.v, self.f, self.m, self.uv = [], [], [], []

    def add(self, verts, faces, mat, uvs=None):
        base = len(self.v)
        self.v.extend(verts)
        for i, f in enumerate(faces):
            self.f.append([base + k for k in f])
            self.m.append(mat)
            self.uv.append(uvs[i] if uvs else [(0.0, 0.0)] * len(f))

    def box(self, center, size, mat, rot=None):
        verts, faces = chamfer_box(*size)
        c = Vector(center)
        self.add([(rot @ v if rot else v) + c for v in verts], faces, mat)

    def cyl(self, p0, p1, r, mat, seg=8, r1=None):
        p0, p1 = Vector(p0), Vector(p1)
        axis = (p1 - p0).normalized()
        a = axis.orthogonal().normalized()
        b = axis.cross(a)
        r1 = r if r1 is None else r1
        ring = lambda p, rr: [p + (a * math.cos(TAU * i / seg) + b * math.sin(TAU * i / seg)) * rr for i in range(seg)]
        verts = ring(p0, r) + ring(p1, r1)
        faces = [[i, (i + 1) % seg, seg + (i + 1) % seg, seg + i] for i in range(seg)]
        faces.append(list(range(seg))[::-1])
        faces.append(list(range(seg, 2 * seg)))
        self.add(verts, faces, mat)

    def panel(self, corners, uvs, mat):
        self.add([Vector(c) for c in corners], [[0, 1, 2, 3]], mat, [uvs])

    def mesh(self, name, warp=None):
        me = bpy.data.meshes.new(name)
        verts = [warp(v) for v in self.v] if warp else self.v
        me.from_pydata([tuple(v) for v in verts], [], self.f)
        for m in MATS:
            me.materials.append(m)
        me.polygons.foreach_set('material_index', self.m)
        layer = me.uv_layers.new(name="UVMap")
        flat = [c for face in self.uv for uv in face for c in uv]
        layer.data.foreach_set('uv', flat)
        me.update()
        return me


def bend(R):
    """Module space (x radial, y arc length, z axial) -> ring of radius R."""
    def f(v):
        a = v.y / R
        return Vector(((R + v.x) * math.cos(a), (R + v.x) * math.sin(a), v.z))
    return f


# --------------------------------------------------------------- ring modules
def hull_module(variant, L, W, H, seed):
    r = random.Random(seed)
    b = MB()
    hw, hh = W / 2, H / 2
    for x in (-hh, hh):
        for z in (-hw, hw):
            b.box((x, 0, z), (0.17, L * 1.01, 0.17), MID)
    for z in (-hw + 0.1, hw - 0.1):
        b.box((0, 0, z), (H - 0.12, L, 0.05), RECESS)
    b.box((-hh + 0.08, 0, 0), (0.05, L, W - 0.1), DARK)
    b.box((hh - 0.12, 0, 0), (0.05, L, W - 0.1), RECESS)
    y = -L / 2 + 0.1
    for z in (-hw, hw):
        b.box((0, y, z), (H + 0.22, 0.2, 0.2), MID)
        b.box((0, 0.08 * L, z), (H, 0.08, 0.09), DARK)
    for x in (-hh, hh):
        b.box((x, y, 0), (0.18, 0.2, W + 0.2), MID)
    for z in (-hw * 0.86, hw * 0.86):  # guard rail along the outer deck
        b.cyl((hh + 0.30, -L / 2, z), (hh + 0.30, L / 2, z), 0.018, LIGHT, 4)
        for i in range(4):
            yy = -L / 2 + (i + 0.5) * L / 4
            b.cyl((hh, yy, z), (hh + 0.30, yy, z), 0.016, MID, 4)
    for z in (-hw, hw):  # bolt heads on the flanges
        for i in range(6):
            b.box((hh + 0.095, -L / 2 + (i + 0.5) * L / 6, z), (0.04, 0.05, 0.05), LIGHT)
    for z in (-0.22 * W, 0.05 * W, 0.27 * W):  # inner-face conduits
        b.cyl((-hh - 0.06, -L / 2, z), (-hh - 0.06, L / 2, z), 0.035, BRONZE if z > 0 else DARK, 5)
    for i in range(5):  # vent slats
        b.box((-hh - 0.03, -0.2 * L + i * 0.055 * L, -0.02 * W), (0.035, 0.03 * L, W * 0.3), MID)
    if r.random() < 0.5:
        b.box((-hh - 0.1, 0.3 * L, 0), (0.06, 0.07, 0.07), BLUE if r.random() < 0.3 else WARM)
    for z in (-hw * 1.04, hw * 1.04):  # side bracing, hatches, port-holes
        b.cyl((-hh, -L / 2, z), (hh, 0.0, z), 0.022, MID, 4)
        b.cyl((hh, 0.0, z), (-hh, L / 2, z), 0.022, MID, 4)
        for _ in range(5):
            b.box((r.uniform(-.7, .7) * hh, r.uniform(-.45, .45) * L, z),
                  (r.uniform(.08, .24), r.uniform(.08, .3), 0.07), r.choice((DARK, DARK, MID, LIGHT)))
        for i in range(10):
            if r.random() < 0.35:
                b.box((hh * 0.62, -L / 2 + (i + 0.5) * L / 10, z * 1.02), (0.035, 0.05, 0.025), WARM)
    sag = [(-hh - 0.14 - 0.12 * math.sin(math.pi * k / 4), -L / 2 + L * k / 4) for k in range(5)]
    for z in (-0.36 * W, 0.4 * W):  # slack cable runs
        for (x0, y0), (x1, y1) in zip(sag, sag[1:]):
            b.cyl((x0, y0, z), (x1, y1, z), 0.02, DARK, 4)
    if r.random() < 0.45:
        b.box((hh + 0.12, r.uniform(-.3, .3) * L, r.choice((-1, 1)) * 0.3 * W), (0.05, 0.34 * L, 0.18 * W), PAINT)
    if r.random() < 0.3:
        z = r.choice((-hw, hw))
        b.cyl((hh, 0.25 * L, z), (hh + 0.55, 0.25 * L, z), 0.018, MID, 4)
        b.box((hh + 0.58, 0.25 * L, z), (0.075, 0.075, 0.075), RED)
    for z in (-hw * 1.13, hw * 1.13):
        b.box((hh - 0.02, 0, z), (0.06, L * 0.98, 0.04), PAINT if variant == 1 else LIGHT)
    if variant == 4:  # pressure tanks
        for z in (-0.22 * W, 0.22 * W):
            b.cyl((hh + 0.2, -0.32 * L, z), (hh + 0.2, 0.32 * L, z), 0.15 * W, LIGHT, 10)
            for e in (-1, 1):
                b.cyl((hh + 0.2, 0.32 * L * e, z), (hh + 0.2, 0.39 * L * e, z), 0.15 * W, MID, 10, 0.05 * W)
            for yy in (-0.15, 0.15):
                b.box((hh + 0.2, yy * L, z), (0.33 * W, 0.07, 0.33 * W), DARK)
        for z in (-hw, hw):
            b.box((0, 0, z * 1.03), (H * 0.55, L * 0.6, 0.09), DARK)
            b.box((0.12, 0, z * 1.13), (0.05, L * 0.42, 0.03), WARM)
    elif variant == 5:  # sensor dish and equipment cabinets
        b.cyl((hh, -0.18 * L, 0), (hh + 0.35, -0.18 * L, 0), 0.05, MID, 6)
        b.cyl((hh + 0.35, -0.18 * L, 0), (hh + 0.55, -0.18 * L, 0), 0.07, LIGHT, 14, 0.36 * W)
        b.cyl((hh + 0.55, -0.18 * L, 0), (hh + 0.8, -0.18 * L, 0), 0.015, MID, 4)
        b.box((hh + 0.83, -0.18 * L, 0), (0.05, 0.05, 0.05), BLUE)
        for i in range(4):
            b.box((hh + 0.14, 0.08 * L + i * 0.11 * L, r.uniform(-.2, .2) * W), (0.24, 0.09 * L, 0.3 * W), DARK if i % 2 else MID)
        for z in (-hw, hw):
            b.box((0.02, -0.1 * L, z * 1.04), (H * 0.42, L * 0.36, 0.1), MID)
            b.box((-0.05, 0.25 * L, z * 1.05), (H * 0.3, L * 0.2, 0.12), DARK)
    elif variant == 0:
        b.box((hh, 0.05, 0), (0.12, L * 0.78, W * 0.74), DARK)
        b.box((hh + 0.07, -0.15 * L, 0), (0.06, L * 0.34, W * 0.5), MID)
        for z in (-hw, hw):
            b.box((0.02, 0.05, z), (H * 0.46, L * 0.66, 0.1), MID)
            b.box((0.02, 0.2, z * 1.06), (H * 0.24, L * 0.2, 0.08), DARK)
    elif variant == 1:
        for z in (-hw - 0.02, hw + 0.02):
            for x in (-0.18, 0.16):
                b.cyl((x * H, -L / 2, z), (x * H, L / 2, z), 0.055, BRONZE if x > 0 else MID, 6)
        for _ in range(5):
            b.box((hh + 0.05, r.uniform(-.35, .35) * L, r.uniform(-.3, .3) * W),
                  (r.uniform(.08, .22), r.uniform(.2, .55), r.uniform(.18, .45)), r.choice((DARK, MID, LIGHT)))
    elif variant == 2:
        b.box((hh, 0, 0), (0.1, L * 0.84, W * 0.55), MID)
        for z in (-hw, hw):
            b.box((0.0, 0.04, z * 1.02), (H * 0.4, L * 0.74, 0.08), DARK)
            for i in range(5):
                if r.random() < 0.6:
                    b.box((0.0, -0.28 * L + i * 0.14 * L, z * 1.02 + math.copysign(0.05, z)),
                          (0.085, 0.13, 0.03), WARM)
    else:
        for _ in range(8):
            b.box((hh + r.uniform(0, .14), r.uniform(-.4, .4) * L, r.uniform(-.38, .38) * W),
                  (r.uniform(.1, .34), r.uniform(.14, .6), r.uniform(.12, .5)), r.choice((DARK, MID, MID, LIGHT)))
        b.cyl((hh, 0.1, 0.2), (hh + r.uniform(.7, 1.3), 0.1, 0.2), 0.03, MID, 5, 0.01)
        b.box((hh + 0.3, -0.3 * L, -0.2 * W), (0.07, 0.07, 0.07), BLUE)
        for z in (-hw, hw):
            b.box((0, 0, z), (H * 0.5, L * 0.5, 0.11), MID)
            b.box((0.0, 0.3 * L, z * 1.04), (0.07, 0.07, 0.05), BLUE if r.random() < .4 else WARM)
    return b


def lattice_module(variant, L, W, H, seed):
    r = random.Random(seed)
    b = MB()
    hw, hh = W / 2, H / 2
    for x in (-hh, hh):
        for z in (-hw, hw):
            b.box((x, 0, z), (0.11, L * 1.01, 0.11), BRONZE)
    for x in (-hh, hh):
        b.box((x, -L / 2, 0), (0.08, 0.1, W), BRONZE)
        b.cyl((x, -L / 2, -hw), (x, L / 2, hw), 0.035, MID, 5)
    for z in (-hw, hw):
        b.box((0, -L / 2, z), (H, 0.1, 0.08), BRONZE)
        if variant % 2 == 0:
            b.box((0, 0, z), (H * 0.62, L * 0.62, 0.06), LIGHT)
            b.box((0, 0, z * 1.08), (0.05, L * 0.3, 0.02), WARM)
        else:
            b.cyl((-hh, -L / 2, z), (hh, L / 2, z), 0.035, BRONZE, 5)
    if variant == 3:
        b.box((hh + 0.1, 0, 0), (0.2, L * 0.4, W * 0.6), DARK)
        b.box((hh + 0.23, 0, 0), (0.05, 0.08, 0.08), BLUE)
    return b


def solar_module(variant, L, W, H, seed):
    """Flat ring segment: W = radial width, H = thickness (axial)."""
    r = random.Random(seed)
    b = MB()
    hw, hh = W / 2, H / 2
    for x in (-hw, 0.0, hw):
        b.box((x, 0, 0), (0.22 if x else 0.12, L * 1.01, H if x else H * 0.6), MID)
    b.box((0, -L / 2 + 0.09, 0), (W, 0.18, H * 0.8), MID)
    b.box((0, 0, -hh * 0.5), (W, L, 0.06), DARK)
    mat = AMBER if variant == 1 else PANEL
    steps = 3
    for x0, x1 in ((-hw + 0.18, -0.12), (0.12, hw - 0.18)):
        for i in range(steps):
            y0 = -L / 2 + 0.22 + (L - 0.3) * i / steps
            y1 = -L / 2 + 0.22 + (L - 0.3) * (i + 1) / steps - 0.04
            off = seed * 0.37
            b.panel([(x0, y0, 0.06), (x1, y0, 0.06), (x1, y1, 0.06), (x0, y1, 0.06)],
                    [(y0 + off, x0), (y0 + off, x1), (y1 + off, x1), (y1 + off, x0)], mat)
    for x in (-hw - 0.14, hw + 0.14):
        b.box((x, 0, 0), (0.08, L * 0.8, H * 0.7), DARK)
        if variant == 2:
            b.box((x * 1.02, 0, 0), (0.05, 0.14, 0.1), BLUE)
        else:
            for i in range(3):
                b.box((x * 1.015, -0.3 * L + 0.3 * L * i, 0), (0.03, 0.14, 0.07), WARM)
    for x in (-hw + 0.2, -0.16, 0.16, hw - 0.2):  # panel mounts and actuators
        for yy in (-0.28, 0.22):
            b.box((x, yy * L, 0.1), (0.12, 0.16, 0.14), DARK)
            b.box((x, yy * L, -hh - 0.14), (0.14, 0.22, 0.3), MID)
    b.cyl((-hw, 0, -hh - 0.3), (hw, 0, -hh - 0.3), 0.06, DARK, 6)
    if variant == 2:
        b.box((0, 0, 0.18), (W * 0.22, L * 0.3, 0.3), DARK)
        b.cyl((0, 0, 0.3), (0, 0, 1.3), 0.04, MID, 5, 0.01)
    return b


def make_ring(name, col, R, W, H, n, builder, weights, rot, spin_deg, z=0.0):
    L = TAU * R / n
    meshes = [builder(v, L, W, H, 100 * v + n).mesh(f"SM_{name}_V{v}", bend(R)) for v in range(len(weights))]
    root = new_obj(f"EMPTY_{name}", None, col)
    root.matrix_world = Matrix.Translation((0, 0, z)) @ rot.to_4x4()
    wheel = new_obj(f"EMPTY_{name}_Spin", None, col, parent=root)
    spin(wheel, spin_deg)
    for i in range(n):
        v = rng.choices(range(len(weights)), weights)[0]
        new_obj(f"SM_{name}_{i:03d}", meshes[v], col, parent=wheel, rot=(0, 0, TAU * i / n))
    return root


I3 = Matrix.Identity(3)


def tilt(axis_az, deg):
    return Matrix.Rotation(rad(deg), 3, Vector((math.cos(rad(axis_az)), math.sin(rad(axis_az)), 0)))


def meridian(az):
    return Matrix.Rotation(rad(az), 3, 'Z') @ Matrix.Rotation(rad(90), 3, 'X')


HW = [3, 3, 3, 2, 1, 1]
make_ring("Ring_Equator", "Cage", 20.6, 1.9, 1.25, 48, hull_module, HW, I3, 7)
for k, az in enumerate((10, 70, 130)):
    make_ring(f"Ring_Meridian{k}", "Cage", 20.0, 1.45, 1.0, 46, hull_module, HW, meridian(az), (5, -6, 4)[k])
make_ring("Ring_TiltA", "Cage", 23.7, 1.05, 0.75, 58, hull_module, [2, 3, 2, 1, 1, 1], tilt(10, 25), 15)
make_ring("Ring_TiltB", "Cage", 25.7, 0.9, 0.65, 66, hull_module, [1, 4, 2, 1, 0, 1], tilt(130, -19), -13)
make_ring("Ring_LatticeA", "Cage", 17.4, 1.0, 0.55, 64, lattice_module, [2, 3, 2, 1], tilt(55, 42), 24)
make_ring("Ring_LatticeB", "Cage", 15.9, 0.85, 0.5, 60, lattice_module, [2, 3, 2, 1], tilt(160, -56), -28)
make_ring("Ring_Service", "Outer", 29.0, 1.2, 0.85, 68, hull_module, HW, I3, 4, z=-1.0)
make_ring("Ring_SolarInner", "Outer", 33.5, 2.8, 0.42, 64, solar_module, [6, 2, 1], I3, 3.5, z=-1.1)
make_ring("Ring_SolarOuter", "Outer", 43.0, 5.8, 0.5, 72, solar_module, [6, 2, 1], I3, -3, z=-1.2)


# ---------------------------------------------------------------- gear hubs
def gear_mesh(name, R, teeth, th, mat=MID):
    b = MB()
    n = teeth * 4
    outer, inner = [], []
    for t in range(teeth):
        for frac, rr in ((0.0, R * 0.86), (0.18, R), (0.5, R), (0.68, R * 0.86)):
            a = TAU * (t + frac) / teeth
            outer.append((rr * math.cos(a), rr * math.sin(a)))
            inner.append((R * 0.7 * math.cos(a), R * 0.7 * math.sin(a)))
    verts = [Vector((x, y, z)) for z in (-th / 2, th / 2) for ring in (outer, inner) for x, y in ring]
    o0, i0, o1, i1 = 0, n, 2 * n, 3 * n
    faces = []
    for i in range(n):
        j = (i + 1) % n
        faces += [[o1 + i, o1 + j, i1 + j, i1 + i], [o0 + j, o0 + i, i0 + i, i0 + j],
                  [o0 + i, o0 + j, o1 + j, o1 + i], [i0 + j, i0 + i, i1 + i, i1 + j]]
    b.add(verts, faces, mat)
    for k in range(6):
        a = TAU * k / 6
        m = Matrix.Rotation(a, 3, 'Z')
        b.box(m @ Vector((R * 0.45, 0, 0)), (R * 0.58, R * 0.11, th * 0.7), DARK, m)
        b.box(m @ Vector((R * 0.5, 0, th * 0.42)), (R * 0.34, R * 0.035, th * 0.2), MID, m)
    for k in range(teeth):
        a = TAU * k / teeth
        p = (R * 0.775 * math.cos(a), R * 0.775 * math.sin(a))
        b.cyl((*p, th / 2), (*p, th / 2 + 0.07), R * 0.022, LIGHT, 6)
    for rr, mt in ((R * 0.69, LIGHT), (R * 0.855, DARK)):
        for k in range(48):
            a = TAU * (k + .5) / 48
            m = Matrix.Rotation(a, 3, 'Z')
            b.box(m @ Vector((rr, 0, th * 0.55)), (R * 0.035, TAU * rr / 48 * 1.02, th * 0.16), mt, m)
    return b.mesh(name)


def hub_mesh(name, R, th):
    b = MB()
    for r0, z0, z1, mt in ((.40, -.9, .35, DARK), (.34, .35, .62, MID), (.25, .62, .86, DARK),
                           (.16, .86, 1.02, MID), (.085, 1.02, 1.12, RECESS)):
        b.cyl((0, 0, z0 * th * 1.4), (0, 0, z1 * th * 1.4), R * r0, mt, 40)
    b.cyl((0, 0, 1.12 * th * 1.4), (0, 0, 1.17 * th * 1.4), R * 0.04, BLUE, 20)
    for k in range(16):
        a = TAU * k / 16
        p = (R * 0.295 * math.cos(a), R * 0.295 * math.sin(a))
        b.cyl((*p, .5 * th), (*p, 1.0 * th), R * 0.018, LIGHT, 6)
        if k % 2 == 0:
            q = (R * 0.205 * math.cos(a), R * 0.205 * math.sin(a))
            b.cyl((*q, 1.1 * th), (*q, 1.24 * th), R * 0.011, BLUE, 6)
    b.cyl((0, 0, -2.0), (0, 0, -0.9 * th), R * 0.3, DARK, 16)
    return b.mesh(name)


gm_big = gear_mesh("SM_Gear_Big", 3.9, 36, 0.62)
gm_small = gear_mesh("SM_Gear_Small", 2.3, 24, 0.45)
gm_pin = gear_mesh("SM_Gear_Pinion", 1.5, 18, 0.34, BRONZE)
hb_big = hub_mesh("SM_Hub_Big", 3.9, 0.62)
hb_small = hub_mesh("SM_Hub_Small", 2.3, 0.45)


def place_gear(name, pos, normal, gear, hub, turn, col="Gears"):
    root = new_obj(f"EMPTY_{name}", None, col, loc=pos)
    root.rotation_mode = 'QUATERNION'
    root.rotation_quaternion = Vector(normal).to_track_quat('Z', 'Y')
    wheel = new_obj(f"SM_{name}_Wheel", gear, col, parent=root)
    spin(wheel, turn)
    if hub:
        new_obj(f"SM_{name}_Hub", hub, col, parent=root)


def azdir(az, el=0.0):
    a, e = rad(az), rad(el)
    return Vector((math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e)))


for az in (10, 70, 130, 190, 250, 310):
    big = az in (130, 250, 310)
    d = azdir(az)
    place_gear(f"Gear_{az}", d * 21.45, d, gm_big if big else gm_small,
               hb_big if big else hb_small, 55 if az % 120 == 10 else -48)
    if big:  # meshing pinion beside the large wheel
        t = Vector((-d.y, d.x, 0))
        place_gear(f"Pinion_{az}", d * 21.0 + t * 3.9 + Vector((0, 0, 2.9)), d, gm_pin, None, -130)
for az, el in ((70, 45), (190, 38), (310, 46), (130, -42)):
    d = azdir(az, el)
    place_gear(f"Gear_Mid_{az}", d * 20.75, d, gm_small, hb_small, 40)
for s, label in ((1, "North"), (-1, "South")):
    place_gear(f"Polar_{label}", Vector((0, 0, s * 20.75)), (0, 0, s), gm_big, hb_big, 30 * s)


# ------------------------------------------------------------- radial trusses
def spoke_mesh():
    b = MB()
    x0, x1 = 21.3, 45.6
    n = 22
    L = (x1 - x0) / n
    for y in (-0.62, 0.62):
        for z in (-0.5, 0.5):
            b.box(((x0 + x1) / 2, y, z), (x1 - x0, 0.17, 0.17), MID)
    r = random.Random(3)
    for i in range(n):
        x = x0 + i * L
        for y in (-0.62, 0.62):
            b.box((x, y, 0), (0.13, 0.13, 1.0), DARK)
            b.cyl((x, y, -0.5), (x + L, y, 0.5), 0.045, MID, 5)
        for z in (-0.5, 0.5):
            b.box((x, 0, z), (0.13, 1.24, 0.12), DARK)
        b.cyl((x, -0.62, 0.5), (x + L, 0.62, 0.5), 0.04, DARK, 5)
        b.box((x + L / 2, 0, 0.55), (L * 0.84, 0.74, 0.09), DARK if i % 3 else MID)
        for k in range(3):
            b.box((x + r.uniform(.1, L - .1), r.uniform(-.45, .45), 0.66),
                  (r.uniform(.1, .35), r.uniform(.1, .28), r.uniform(.07, .2)), r.choice((DARK, MID, LIGHT)))
        for y in (-0.78, 0.78):
            b.box((x + L / 2, y, 0.3), (L * 0.6, 0.12, 0.3), DARK)
            if i % 2 == 0:
                b.box((x + L / 2, y * 1.09, 0.34), (0.16, 0.03, 0.08), WARM)
    for y in (-0.3, 0.3):
        b.cyl((x0, y, 0.68), (x1, y, 0.68), 0.05, BRONZE, 6)
    for x in (24.5, 31.0, 38.0):
        b.box((x, 0, -0.05), (0.9, 1.7, 1.25), DARK)
        b.box((x, 0, 0.66), (0.6, 1.2, 0.18), MID)
    b.cyl((45.4, 0, 0), (47.8, 0, 0), 0.1, MID, 6, 0.02)
    return b.mesh("SM_Spoke")


spoke = spoke_mesh()
spokes_root = new_obj("EMPTY_Spokes", None, "Outer", loc=(0, 0, -0.55))
spin(spokes_root, 1.0)
for az in (40, 100, 160, 220, 280, 340):
    new_obj(f"SM_Spoke_{az}", spoke, "Outer", parent=spokes_root, rot=(0, 0, rad(az)))

# docking spires on the equator
b = MB()
b.box((0, 0, 0), (0.7, 0.7, 0.5), DARK)
b.cyl((0, 0, 0.2), (0, 0, 2.6), 0.09, MID, 6, 0.02)
b.box((0, 0, 1.2), (0.6, 0.05, 0.05), MID)
b.box((0, 0, 1.8), (0.05, 0.4, 0.05), MID)
b.box((0, 0, 2.62), (0.08, 0.08, 0.08), BLUE)
spire = b.mesh("SM_Spire")
for i, az in enumerate((24, 55, 112, 168, 205, 262, 275, 297, 332)):
    s = 1 if i % 3 else -1
    o = new_obj(f"SM_Spire_{az}", spire, "Cage", loc=azdir(az) * 20.6 + Vector((0, 0, 0.9 * s)))
    o.rotation_euler = (0 if s > 0 else math.pi, 0, rad(az))
    o.scale = (rng.uniform(.6, 1.1),) * 3


# ----------------------------------------------------------- curved PV arrays
def curved_array(name, col, R, az0, az1, el0, el1, na, ne, amber=0.12):
    b = MB()
    r = random.Random(int(az0 * 7 + el0))
    P = lambda az, el, rr=R: azdir(az, el) * rr
    for i in range(na):
        for j in range(ne):
            a = az0 + (az1 - az0) * i / na
            a2 = az0 + (az1 - az0) * (i + 1) / na
            e = el0 + (el1 - el0) * j / ne
            e2 = el0 + (el1 - el0) * (j + 1) / ne
            ga, ge = (a2 - a) * 0.04, (e2 - e) * 0.05
            corners = [P(a + ga, e + ge), P(a2 - ga, e + ge), P(a2 - ga, e2 - ge), P(a + ga, e2 - ge)]
            w = (corners[1] - corners[0]).length
            h = (corners[3] - corners[0]).length
            o = r.random() * 5
            b.panel(corners, [(o, 0), (o + w, 0), (o + w, h), (o, h)], AMBER if r.random() < amber else PANEL)
            for p, q in ((0, 1), (1, 2), (2, 3), (3, 0)):
                b.cyl(corners[p], corners[q], 0.055, MID, 5)
    for i in range(na + 1):
        a = az0 + (az1 - az0) * i / na
        for j in range(ne * 2):
            e = el0 + (el1 - el0) * j / (ne * 2)
            e2 = el0 + (el1 - el0) * (j + 1) / (ne * 2)
            b.cyl(P(a, e, R + 0.25), P(a, e2, R + 0.25), 0.11, DARK, 6)
        for j in range(ne + 1):
            e = el0 + (el1 - el0) * j / ne
            b.box(P(a, e, R + 0.3), (0.28, 0.28, 0.28), MID)
            if (i + j) % 3 == 0:
                b.box(P(a, e, R - 0.18), (0.09, 0.09, 0.09), WARM)
    return new_obj(name, b.mesh(name), col)


for k in range(6):
    az = 8 + k * 29
    curved_array(f"SM_Petal_{k}", "Shot02", 21.9, az, az + 23, 36, 63, 3, 3, 0.08)
curved_array("SM_PV_Wall", "Shot07", 26.6, 221, 251, -37, 37, 4, 9, 0.22)

# shot 6: photovoltaic wings flanking the spoke that faces the camera
b = MB()
for s in (-1, 1):
    for i in range(8):
        x0, x1 = 23.0 + i * 2.05, 23.0 + i * 2.05 + 1.9
        P = lambda x, y: (x, s * y, -0.6 - (y - 1.0) * 0.22)
        c = [P(x0, 1.15), P(x1, 1.15), P(x1, 8.4), P(x0, 8.4)]
        if s < 0:
            c = [c[1], c[0], c[3], c[2]]
        b.panel(c, [(x0, 1.15), (x1, 1.15), (x1, 8.4), (x0, 8.4)], PANEL if (i + s) % 5 else AMBER)
        for p, q in ((0, 1), (1, 2), (2, 3), (3, 0)):
            b.cyl(c[p], c[q], 0.07, MID, 5)
        b.cyl((x0, s * 0.6, -0.5), P(x0, 8.4), 0.05, DARK, 5)
new_obj("SM_Wings", b.mesh("SM_Wings"), "Shot06", rot=(0, 0, rad(280)), loc=(0, 0, -0.55))
b = MB()
r = random.Random(61)
x0, x1, n = 22.0, 42.0, 16
step = (x1 - x0) / n
for i in range(n):
    x = x0 + i * step
    w = 0.95 + 1.15 * (i / n)  # widens toward the camera
    for y in (-w, w):
        b.box((x + step / 2, y, -0.15), (step * 1.02, 0.28, 0.28), MID)
        b.box((x + step / 2, y * 0.62, 0.02), (step * 1.02, 0.14, 0.16), LIGHT if i % 4 == 0 else DARK)
        b.cyl((x, y, -0.15), (x + step, y * 0.62, -0.9), 0.07, DARK, 5)
        b.box((x, y, -0.5), (0.18, 0.18, 0.8), DARK)
        if i % 2:
            b.box((x + step / 2, y * 1.1, -0.05), (0.3, 0.04, 0.09), WARM)
    b.box((x, 0, -0.2), (0.22, w * 2, 0.22), MID)
    b.box((x + step / 2, 0, -0.34), (step * 0.8, w * 1.15, 0.12), RECESS if i % 2 else DARK)
    for _ in range(9):
        b.box((x + r.uniform(0, step), r.uniform(-w, w) * 0.88, r.uniform(-.2, .05)),
              (r.uniform(.15, .55), r.uniform(.12, .5), r.uniform(.08, .3)), r.choice((DARK, DARK, MID, LIGHT)))
    for y in (-0.45, 0.45):
        b.cyl((x, y * w, 0.02), (x + step, y * w, 0.02), 0.075, BRONZE, 6)
b.cyl((x0, 0, 0.0), (x0, 0, 3.6), 0.16, MID, 8, 0.02)
for zz, ww in ((1.2, 1.6), (2.0, 1.0), (2.8, 0.55)):
    b.box((x0, 0, zz), (0.08, ww, 0.07), MID)
b.box((x0, 0, 3.65), (0.14, 0.14, 0.14), BLUE)
new_obj("SM_Spoke_Tower", b.mesh("SM_Spoke_Tower"), "Shot06", rot=(0, 0, rad(280)), loc=(0, 0, -0.45))


# distant comet streak seen in the upper left of the spoke shot
def comet():
    b = MB()
    cam = azdir(280) * 42 + Vector((0, 0, 4.5))
    fwd = (Vector((0, 0, -4.0)) - cam).normalized()
    right = fwd.cross(Vector((0, 0, 1))).normalized()
    up = right.cross(fwd)
    head = cam + fwd * 420 - right * 205 + up * 92
    tail = head - right * 62 + up * 34
    axis = (tail - head).normalized()
    a, c = axis.orthogonal().normalized(), axis.cross(axis.orthogonal()).normalized()
    for i in range(8):
        p = head + (a * math.cos(TAU * i / 8) + c * math.sin(TAU * i / 8)) * 1.3
        q = head + (a * math.cos(TAU * (i + 1) / 8) + c * math.sin(TAU * (i + 1) / 8)) * 1.3
        b.add([p, q, tail], [[0, 1, 2]], TRAIL, [[(1, 0), (1, 0), (0, 0)]])
    b.box(head, (2.0, 2.0, 2.0), ENGINE)
    new_obj("FX_Comet", b.mesh("FX_Comet"), "Shot06")


comet()


def truss(b, p0, p1, w, n, mat=MID):
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    a = d.normalized().orthogonal().normalized()
    c = d.normalized().cross(a)
    offs = [(a + c) * w, (a - c) * w, (-a - c) * w, (-a + c) * w]
    for o in offs:
        b.cyl(p0 + o, p1 + o, w * 0.16, mat, 6)
    for i in range(n):
        u0, u1 = p0 + d * (i / n), p0 + d * ((i + 1) / n)
        for k in range(4):
            b.cyl(u0 + offs[k], u0 + offs[(k + 1) % 4], w * 0.09, DARK, 5)
            b.cyl(u0 + offs[k], u1 + offs[(k + 1) % 4], w * 0.08, mat, 5)


# ----------------------------------------------------------------- shot 7 crane
CRANE_AT = Vector((-6.8, -1.2, 2.5))
b = MB()
truss(b, (7.5, -28.5, -2.4), (0.6, -27.5, -1.5), 0.45, 9)
b.box((2.6, -27.8, -1.0), (2.2, 1.0, 0.5), DARK)
b.box((4.6, -28.0, -1.0), (1.2, 1.2, 0.9), MID)
for i in range(14):
    b.box((rng.uniform(1.0, 5.4), -28.0 + rng.uniform(-.7, .7), rng.uniform(-.9, -.35)),
          (rng.uniform(.15, .5), rng.uniform(.15, .4), rng.uniform(.12, .35)), rng.choice((DARK, MID, LIGHT)))
for x in (1.4, 2.3, 3.2):
    b.box((x, -28.55, -1.0), (0.14, 0.03, 0.07), WARM)
truss(b, (0.6, -27.5, -1.5), (-1.4, -27.0, -0.2), 0.2, 4)
b.cyl((-1.4, -27.0, -0.2), (-1.4, -27.0, -2.3), 0.035, DARK, 6)
b.box((-1.4, -27.0, -2.4), (0.45, 0.45, 0.3), MID)
for s in (-1, 1):
    b.cyl((-1.4 + s * .15, -27.0, -2.5), (-1.4 + s * .5, -27.0, -3.0), 0.07, BRONZE, 6)
    b.cyl((-1.4 + s * .5, -27.0, -3.0), (-1.4 + s * .2, -27.0, -3.4), 0.055, BRONZE, 6, 0.015)
truss(b, (-7.5, -26.0, -9.5), (-3.2, -27.5, -6.0), 0.28, 6)
b.box((-3.0, -27.6, -5.8), (0.9, 0.6, 0.5), DARK)
truss(b, (-10.5, -24.3, 0.3), (0.6, -27.5, -1.5), 0.16, 14, DARK)
# tether bundle from the array wall to the platform, and a drill arm below
for i in range(6):
    y0 = azdir(236 + i * 0.7, -1.0 + (i % 3) * 1.3) * 26.4 - CRANE_AT
    y1 = Vector((0.4 + 0.12 * (i % 2), -27.6 + 0.16 * (i % 3), -1.7 + 0.14 * i))
    b.cyl(y0, y1, 0.035 + 0.02 * (i % 2), MID if i % 2 else BRONZE, 6)
    for u in (0.3, 0.55, 0.8):
        if i == 0:
            b.box(y0.lerp(y1, u), (0.22, 0.6, 0.6), DARK)
truss(b, (-9.0, -25.6, -6.4), (-4.4, -27.6, -3.6), 0.2, 7)
b.box((-4.3, -27.65, -3.5), (0.55, 0.45, 0.4), MID)
b.cyl((-4.2, -27.7, -3.6), (-3.2, -28.2, -4.9), 0.13, DARK, 10, 0.04)
for i in range(7):
    b.cyl((-4.1 + i * 0.13, -27.75 - i * 0.065, -3.72 - i * 0.17), (-4.05 + i * 0.13, -27.78 - i * 0.065, -3.8 - i * 0.17), 0.19 - i * 0.018, MID, 10)
b.box((-4.3, -27.95, -3.45), (0.09, 0.05, 0.07), WARM)
# work platform, operator cabin and railings
b.box((3.3, -27.9, -1.55), (4.6, 1.7, 0.28), MID)
b.box((3.3, -28.78, -1.55), (4.4, 0.08, 0.16), LIGHT)
for i in range(12):
    x = 1.15 + i * 0.39
    b.cyl((x, -28.75, -1.4), (x, -28.75, -0.95), 0.028, LIGHT, 5)
    if i % 2 == 0:
        b.box((x, -28.83, -1.55), (0.14, 0.03, 0.07), WARM)
b.cyl((1.15, -28.75, -0.95), (5.45, -28.75, -0.95), 0.035, LIGHT, 6)
b.box((2.2, -28.2, -0.35), (1.0, 0.8, 0.7), LIGHT)
b.box((2.2, -28.62, -0.22), (0.72, 0.03, 0.22), WARM)
b.box((2.2, -28.2, 0.07), (1.15, 0.95, 0.12), DARK)
b.cyl((2.5, -28.2, 0.1), (2.5, -28.2, 0.9), 0.025, MID, 5)
b.box((2.5, -28.2, 0.93), (0.08, 0.08, 0.08), BLUE)
truss(b, (0.6, -27.5, -1.5), (-2.6, -27.6, 1.0), 0.17, 8, LIGHT)
b.cyl((-2.6, -27.6, 1.0), (1.8, -27.9, 0.2), 0.03, MID, 5)
b.cyl((-2.6, -27.6, 1.0), (-2.6, -27.6, -1.4), 0.03, LIGHT, 5)
b.box((-2.6, -27.6, -1.55), (0.8, 0.5, 0.25), BRONZE)
new_obj("SM_Crane", b.mesh("SM_Crane"), "Shot07", loc=CRANE_AT)


# --------------------------------------------------------------------- ships
def exhaust(b, x, y, z, r, length):
    """Tapered additive plume; UV.x fades from nozzle (1) to tip (0)."""
    seg = 8
    ring = [Vector((x, y + r * math.cos(TAU * i / seg), z + r * math.sin(TAU * i / seg))) for i in range(seg)]
    tip = Vector((x - length, y, z))
    for i in range(seg):
        b.add([ring[i], ring[(i + 1) % seg], tip], [[0, 1, 2]], TRAIL, [[(1, 0), (1, 0), (0, 0)]])


def engine(b, x, y, z, r, length=1.6):
    b.cyl((x, y, z), (x - 0.16, y, z), r * 1.25, DARK, 10, r * 1.1)
    b.cyl((x - 0.165, y, z), (x - 0.19, y, z), r, ENGINE, 10)
    exhaust(b, x - 0.19, y, z, r * 0.9, length)


def ship_mesh(kind):
    b = MB()
    r = random.Random(40 + kind)

    def plates(n, x0, x1, hy, z):
        for _ in range(n):
            b.box((r.uniform(x0, x1), r.uniform(-hy, hy), z), (r.uniform(.08, .3), r.uniform(.06, .2), r.uniform(.04, .11)),
                  r.choice((DARK, MID, LIGHT)))

    if kind == 0:  # freighter
        b.box((0, 0, 0), (2.4, 0.55, 0.38), MID)
        b.box((1.3, 0, 0.02), (0.55, 0.36, 0.26), DARK)
        b.box((1.66, 0, -0.01), (0.22, 0.2, 0.14), MID)
        b.box((0.5, 0, 0.27), (0.5, 0.3, 0.2), LIGHT)
        b.box((0.76, 0, 0.3), (0.04, 0.24, 0.06), WARM)
        for s in (-1, 1):
            b.box((-0.35, s * 0.46, -0.03), (1.4, 0.3, 0.3), DARK)
            b.box((-0.2, s * 0.3, 0), (0.3, 0.2, 0.1), MID)
            b.box((0.45, s * 0.47, -0.03), (0.25, 0.2, 0.2), MID)
            engine(b, -1.05, s * 0.46, -0.03, 0.11, 2.2)
            for i in range(4):
                b.box((-0.8 + i * 0.35, s * 0.62, -0.03), (0.2, 0.04, 0.12), MID)
                b.box((-0.5 + i * 0.3, s * 0.285, 0.06), (0.09, 0.02, 0.05), WARM)
        for i in range(5):
            b.box((-0.85 + i * 0.36, 0, 0.25), (0.28, 0.4, 0.12), DARK if i % 2 else LIGHT)
        plates(22, -1.1, 1.0, 0.24, 0.21)
    elif kind == 1:  # interceptor
        b.cyl((-0.8, 0, 0), (1.3, 0, 0), 0.22, MID, 8, 0.03)
        for s in (-1, 1):
            b.box((-0.4, s * 0.5, 0), (0.55, 0.8, 0.06), DARK, Matrix.Rotation(rad(s * -28), 3, 'Z'))
            b.cyl((-0.45, s * 0.86, 0), (0.45, s * 0.86, 0), 0.04, LIGHT, 6)
            b.box((-0.6, s * 0.93, 0), (0.07, 0.05, 0.05), BLUE)
            engine(b, -0.82, s * 0.18, 0, 0.08, 1.5)
        b.box((0.15, 0, 0.2), (0.45, 0.18, 0.14), LIGHT)
        b.box((0.4, 0, 0.21), (0.08, 0.12, 0.06), BLUE)
        b.box((-0.55, 0, 0.25), (0.4, 0.05, 0.35), DARK)
        plates(10, -0.7, 0.3, 0.14, 0.18)
    elif kind == 2:  # heavy carrier
        b.box((0, 0, 0), (3.4, 0.95, 0.34), DARK)
        b.box((-0.2, 0, 0.27), (2.3, 0.6, 0.22), MID)
        b.box((-0.9, 0, 0.55), (0.7, 0.34, 0.34), LIGHT)
        b.box((-0.55, 0, 0.6), (0.04, 0.3, 0.07), WARM)
        b.box((1.95, 0, 0), (0.6, 0.6, 0.24), MID)
        for s in (-1, 1):
            b.box((0.1, s * 0.56, 0), (2.4, 0.14, 0.2), MID)
            for i in range(12):
                b.box((-1.3 + i * 0.23, s * 0.48, 0.06), (0.07, 0.015, 0.04), WARM)
            engine(b, -1.72, s * 0.28, 0, 0.14, 2.8)
        engine(b, -1.72, 0, 0.14, 0.1, 2.0)
        b.cyl((-0.9, 0, 0.7), (-0.9, 0, 1.35), 0.02, MID, 4)
        plates(45, -1.5, 1.5, 0.42, 0.2)
        plates(18, -1.2, 0.7, 0.26, 0.41)
    else:  # shuttle tug
        b.cyl((-0.6, 0, 0), (0.6, 0, 0), 0.3, LIGHT, 12)
        b.cyl((0.6, 0, 0), (0.95, 0, 0), 0.3, DARK, 12, 0.12)
        b.box((0.62, 0, 0.19), (0.16, 0.26, 0.08), WARM)
        for s in (-1, 1):
            b.cyl((-0.55, s * 0.42, 0), (0.35, s * 0.42, 0), 0.11, MID, 8)
            b.box((-0.1, s * 0.34, 0), (0.3, 0.2, 0.07), DARK)
            engine(b, -0.55, s * 0.42, 0, 0.07, 1.2)
        engine(b, -0.6, 0, 0, 0.15, 1.8)
        plates(10, -0.45, 0.4, 0.14, 0.31)
    return b.mesh(f"SM_Ship_{kind}")


ships = [ship_mesh(k) for k in range(4)]


def ship(name, col, kind, p0, p1, scale):
    """Ship flying a straight line from p0 to p1, nose along travel."""
    o = new_obj(name, ships[kind], col, loc=p0)
    o.rotation_euler = (Vector(p1) - Vector(p0)).to_track_quat('X', 'Z').to_euler()
    o.scale = (scale,) * 3
    return o


def orbit(name, kind, radius, az, z, sweep, scale):
    pivot = new_obj(f"EMPTY_{name}", None, "Ships")
    spin(pivot, sweep)
    s = 1 if sweep > 0 else -1
    o = new_obj(name, ships[kind], "Ships", parent=pivot, loc=azdir(az) * radius + Vector((0, 0, z)))
    o.rotation_euler = (0, 0, rad(az + 90 * s))
    o.scale = (scale,) * 3


for i in range(70):
    r = rng.uniform(24, 58)
    orbit(f"Ship_{i:02d}", rng.choices((0, 1, 2, 3), (4, 4, 1, 3))[0], r, rng.uniform(0, 360),
          rng.choice((-1, 1)) * rng.uniform(1.8, 12), rng.choice((-1, 1)) * rng.uniform(18, 45) * 30 / r,
          rng.uniform(.5, .95))
for i in range(14):  # tiny craft working close to the star
    orbit(f"Ship_Inner_{i:02d}", (1, 3)[i % 2], rng.uniform(12.6, 14.6), rng.uniform(0, 360),
          rng.uniform(-6, 6), rng.choice((-1, 1)) * rng.uniform(30, 70), rng.uniform(.32, .55))

# shot 10 fleet (frames 433-480)
for i, (p0, p1, sc, kind) in enumerate((
        ((-27.0, -34.0, 4.5), (-22.0, -31.0, 4.8), 1.0, 2),
        ((-15.0, -31.0, 7.5), (-10.0, -28.0, 7.6), 0.6, 0),
        ((-13.0, -29.0, 4.0), (-8.5, -26.5, 4.0), 0.5, 1),
        ((-19.0, -23.0, 10.5), (-14.0, -20.0, 10.8), 0.55, 1),
        ((-22.0, -27.0, 2.5), (-17.0, -24.5, 2.6), 0.42, 0),
        ((-9.0, -27.0, 1.8), (-5.0, -25.0, 1.9), 0.4, 1),
        ((-31.0, -30.0, 13.0), (-25.0, -27.0, 13.3), 0.9, 1),
        ((-24.0, -38.0, 1.0), (-18.0, -34.5, 1.2), 0.75, 3),
        ((-12.0, -34.0, 11.0), (-7.0, -31.0, 11.0), 0.5, 3),
        ((-30.0, -22.0, 6.0), (-25.0, -19.5, 6.0), 0.8, 0))):
    o = ship(f"Fleet_{i}", "Shot10", kind, p0, p1, sc)
    o.keyframe_insert('location', frame=9 * SHOT_LEN + 1)
    o.location = Vector(p0).lerp(Vector(p1), 0.65)
    o.keyframe_insert('location', frame=END)


# ----------------------------------------------- gear couplings (thick arms)
def collar_mesh(name, inner, outer, wy, wz):
    """Four armoured sleeves that carry the crossing rings into a gear hub."""
    b = MB()
    r = random.Random(int(outer * 10))
    n = 5
    step = (outer - inner) / n
    for k in range(4):
        turn = Matrix.Rotation(k * math.pi / 2, 3, 'Z')
        for i in range(n):
            x = inner + (i + 0.5) * step
            z = -x * x / (2 * 20.9) - 0.75
            slope = Matrix.Rotation(x / 20.9, 3, 'Y')
            m = turn @ slope
            at = lambda dx, dy, dz: turn @ (Vector((x, 0, z)) + slope @ Vector((dx, dy, dz)))
            b.box(at(0, 0, 0), (step * 0.9, wy * (0.92 if i % 2 else 1.0), wz), DARK if i % 2 else MID, m)
            b.box(at(-step * 0.47, 0, 0), (0.14, wy * 1.14, wz * 1.12), MID, m)
            b.box(at(0, 0, wz * 0.56), (step * 0.62, wy * 0.5, 0.12), LIGHT if i % 2 else DARK, m)
            for side in (-1, 1):
                b.cyl(at(-step / 2, side * wy * 0.58, 0.15), at(step / 2, side * wy * 0.58, 0.15), 0.09, BRONZE, 6)
                b.box(at(0.1, side * wy * 0.52, -0.12), (step * 0.45, 0.04, 0.1), WARM if (i + k) % 2 else DARK, m)
            for _ in range(4):
                b.box(at(r.uniform(-.4, .4) * step, r.uniform(-.42, .42) * wy, wz * 0.55 + 0.05),
                      (r.uniform(.12, .36), r.uniform(.12, .3), r.uniform(.08, .2)), r.choice((DARK, MID, LIGHT)), m)
        end = outer
        b.box(turn @ Vector((end, 0, -end * end / 41.8 - 0.75)), (0.3, wy * 0.8, wz * 0.8), RECESS, turn)
    return b.mesh(name)


collar_big = collar_mesh("SM_Collar_Big", 3.2, 6.6, 1.75, 1.15)
collar_small = collar_mesh("SM_Collar_Small", 1.9, 4.0, 1.45, 0.95)
for az in (10, 70, 130, 190, 250, 310):
    d = azdir(az)
    o = new_obj(f"SM_Collar_{az}", collar_big if az in (130, 250, 310) else collar_small, "Gears", loc=d * 21.3)
    o.rotation_mode = 'QUATERNION'
    o.rotation_quaternion = d.to_track_quat('Z', 'Y')


# -------------------------------------------- polar spoke wheels (both poles)
def polar_wheel(sign):
    b = MB()
    R = 21.0

    def P(az, lat, lift=0.0):
        return azdir(az, lat * sign) * (R + lift)

    for lat, rr, mt in ((68, 0.22, MID), (78, 0.12, BRONZE)):
        for k in range(96):
            b.cyl(P(k * 3.75, lat), P((k + 1) * 3.75, lat), rr, mt, 8)
            if k % 4 == 0:
                b.box(P(k * 3.75, lat, 0.2), (0.45, 0.45, 0.4), DARK)
            if k % 8 == 2:
                b.box(P(k * 3.75, lat, 0.45), (0.12, 0.12, 0.1), WARM)
    for i in range(16):
        az = i * 22.5 + 4
        for off in (-1.6, 1.6):
            for j in range(7):
                l0, l1 = 68 + j * 2.6, 68 + (j + 1) * 2.6
                w0, w1 = off * (l0 - 66) / 14, off * (l1 - 66) / 14
                b.cyl(P(az + w0, l0), P(az + w1, l1), 0.1, MID, 6)
        for j in range(1, 6):
            l = 68 + j * 2.6
            b.cyl(P(az - 1.6 * (l - 66) / 14, l), P(az + 1.6 * (l - 66) / 14, l), 0.05, DARK, 5)
    return b.mesh(f"SM_PolarWheel_{sign}")


for sign in (1, -1):
    o = new_obj(f"SM_PolarWheel_{sign}", polar_wheel(sign), "Cage")
    spin(o, 12 * sign)
# beacon lamp on the north hub
b = MB()
b.cyl((0, 0, 0), (0, 0, 0.5), 0.55, MID, 24, 0.4)
b.cyl((0, 0, 0.5), (0, 0, 0.62), 0.34, WARM, 24)
for k in range(8):
    a = TAU * k / 8
    b.cyl((1.0 * math.cos(a), 1.0 * math.sin(a), 0), (0.5 * math.cos(a), 0.5 * math.sin(a), 0.7), 0.05, LIGHT, 5)
new_obj("SM_PolarBeacon", b.mesh("SM_PolarBeacon"), "Cage", loc=(0, 0, 22.0))


# --------------------------------------------------- outboard booms and masts
def boom_mesh():
    b = MB()
    truss(b, (45.8, 0, 0), (58.0, 0, 0), 0.34, 14)
    truss(b, (58.0, 0, 0), (68.0, 0, 0), 0.16, 12, DARK)
    b.cyl((68.0, 0, 0), (73.0, 0, 0), 0.06, MID, 5, 0.015)
    for x in (49.0, 55.0, 62.0):
        b.box((x, 0, 0), (0.9, 1.0, 0.8), DARK)
        b.box((x, 0, 0.48), (0.6, 0.7, 0.18), MID)
        b.box((x, -0.52, 0), (0.4, 0.03, 0.09), WARM)
        b.cyl((x, -1.9, 0), (x, 1.9, 0), 0.06, MID, 5)
        for y in (-1.9, 1.9):
            b.box((x, y, 0), (0.14, 0.14, 0.14), BLUE)
    b.box((73.1, 0, 0), (0.18, 0.18, 0.18), BLUE)
    return b


boom = boom_mesh().mesh("SM_Boom")
for az, z, sc in ((8, -1.2, 1.0), (96, -1.2, 0.8), (178, -1.0, 1.05), (204, -1.6, 0.85), (356, -1.6, 0.8), (322, -1.3, 0.7)):
    o = new_obj(f"SM_Boom_{az}", boom, "Outer", loc=(0, 0, z), rot=(0, 0, rad(az)))
    o.scale = (1, sc, sc)


def mast_mesh(h):
    b = MB()
    b.box((0, 0, 0.15), (0.9, 0.9, 0.35), DARK)
    for x, y in ((-.22, -.22), (.22, -.22), (.22, .22), (-.22, .22)):
        b.cyl((x, y, 0.3), (x * 0.2, y * 0.2, h * 0.7), 0.04, MID, 5)
    for i in range(1, 9):
        zz = 0.3 + (h * 0.7 - 0.3) * i / 9
        w = 0.44 * (1 - 0.8 * i / 9)
        b.box((0, 0, zz), (w, w, 0.04), DARK)
    b.cyl((0, 0, h * 0.68), (0, 0, h), 0.05, LIGHT, 6, 0.008)
    for zz, w in ((h * 0.45, 1.3), (h * 0.62, 0.9), (h * 0.78, 0.5)):
        b.box((0, 0, zz), (w, 0.05, 0.05), MID)
        for e in (-1, 1):
            b.cyl((e * w / 2, 0, zz - 0.15), (e * w / 2, 0, zz + 0.35), 0.018, MID, 4)
    b.box((0, 0, h + 0.02), (0.09, 0.09, 0.09), BLUE)
    return b.mesh(f"SM_Mast_{int(h * 10)}")


tall, short = mast_mesh(5.2), mast_mesh(2.8)
for i, (R, az, z, mesh) in enumerate((
        (20.7, 279, 0.95, tall), (20.7, 291, 0.95, short), (20.7, 268, 0.95, short), (20.7, 58, 0.95, short),
        (29.0, 244, -0.55, tall), (29.0, 312, -0.55, short), (29.0, 18, -0.55, tall), (29.0, 150, -0.55, short),
        (43.0, 232, -0.95, short), (43.0, 301, -0.95, tall), (43.0, 66, -0.95, short))):
    new_obj(f"SM_Mast_{i:02d}", mesh, "Outer" if R > 25 else "Cage", loc=azdir(az) * R + Vector((0, 0, z)), rot=(0, 0, rad(az + 90)))


# --------------------------------------------------------------------- debris
def rock_mesh(i):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
    r = random.Random(200 + i)
    for v in bm.verts:
        v.co *= r.uniform(0.55, 1.35)
    me = bpy.data.meshes.new(f"SM_Debris_{i}")
    bm.to_mesh(me)
    bm.free()
    me.materials.append(MATS[DARK if i % 2 else MID])
    return me


rocks = [rock_mesh(i) for i in range(5)]
debris_root = new_obj("EMPTY_Debris", None, "Outer")
spin(debris_root, 7)
for i in range(240):
    pos = azdir(rng.uniform(0, 360)) * rng.uniform(27, 66)
    pos.z = rng.gauss(0, 9)
    if i < 30:
        pos = azdir(rng.uniform(30, 150), rng.uniform(40, 70)) * rng.uniform(27, 36)
    o = new_obj(f"SM_Debris_{i:03d}", rocks[i % 5], "Outer", parent=debris_root, loc=pos,
                rot=(rng.uniform(0, 6), rng.uniform(0, 6), rng.uniform(0, 6)))
    o.scale = (rng.uniform(.04, .17), rng.uniform(.04, .13), rng.uniform(.03, .1))


# ------------------------------------------ shot 2: hanging row of PV panels
b = MB()
for k in range(5):
    az = 241 + k * 12.6
    c = [azdir(az + 0.8, 25) * 15.0, azdir(az + 10.6, 25) * 15.0, azdir(az + 9.8, 44) * 15.0, azdir(az + 1.6, 44) * 15.0]
    w, h = (c[1] - c[0]).length, (c[3] - c[0]).length
    b.panel(c, [(k, 0), (k + w, 0), (k + w, h), (k, h)], PANEL)
    for p, q in ((0, 1), (1, 2), (2, 3), (3, 0)):
        b.cyl(c[p], c[q], 0.085, MID, 6)
    top = (c[2] + c[3]) / 2
    b.cyl(top, Vector((0, 0, 20.2)), 0.05, DARK, 5)
    b.box(top, (0.3, 0.3, 0.22), DARK)
    if k < 4:
        b.cyl(c[1], azdir(az + 13.4, 25) * 15.0, 0.05, MID, 5)
new_obj("SM_Hanging_PV", b.mesh("SM_Hanging_PV"), "Shot02")

# ------------------------------------------------- stations, collectors, cables
def collector_mesh():
    """Needle that points from the equator ring down toward the star."""
    b = MB()
    b.box((0, 0, 0), (0.45, 0.6, 0.6), DARK)
    b.cyl((-0.2, 0, 0), (-1.7, 0, 0), 0.14, MID, 8, 0.035)
    for x, rr in ((-0.55, 0.30), (-0.9, 0.24), (-1.25, 0.18)):
        for k in range(10):
            a0, a1 = TAU * k / 10, TAU * (k + 1) / 10
            b.cyl((x, rr * math.cos(a0), rr * math.sin(a0)), (x, rr * math.cos(a1), rr * math.sin(a1)), 0.03, BRONZE, 4)
    for y in (-0.26, 0.26):
        b.cyl((0, y, 0), (-1.3, y * 0.2, 0), 0.025, LIGHT, 4)
    b.box((-1.74, 0, 0), (0.1, 0.11, 0.11), TIP)
    return b.mesh("SM_Collector")


collector = collector_mesh()
for az in range(2, 362, 12):
    if min(abs((az - g + 180) % 360 - 180) for g in (10, 70, 130, 190, 250, 310)) > 13:
        new_obj(f"SM_Collector_{az}", collector, "Cage", loc=azdir(az) * 19.95, rot=(0, 0, rad(az)))


def station_mesh(seed):
    b = MB()
    r = random.Random(seed)
    z = 0.0
    for rr, h in ((1.7, 0.5), (1.35, 0.55), (1.0, 0.45), (0.65, 0.5)):
        b.cyl((0, 0, z), (0, 0, z + h), rr, r.choice((DARK, MID)), 14, rr * 0.93)
        b.cyl((0, 0, z + h), (0, 0, z + h + 0.07), rr * 1.06, LIGHT, 14)
        for k in range(36):
            if r.random() < 0.55:
                a = TAU * k / 36
                b.box((rr * 0.975 * math.cos(a), rr * 0.975 * math.sin(a), z + h * 0.55), (0.06, 0.06, 0.07), WARM)
        for _ in range(10):
            a = r.uniform(0, TAU)
            b.box((rr * math.cos(a), rr * math.sin(a), z + r.uniform(.1, h)),
                  (r.uniform(.14, .34), r.uniform(.14, .34), r.uniform(.1, .28)), r.choice((DARK, MID, LIGHT, PAINT)))
        z += h + 0.07
    b.cyl((0, 0, z), (0, 0, z + 0.35), 0.5, LIGHT, 14, 0.12)
    for _ in range(6):
        x, y, h = r.uniform(-.5, .5), r.uniform(-.5, .5), r.uniform(.6, 2.0)
        b.cyl((x, y, z), (x, y, z + h), 0.025, MID, 5, 0.008)
        b.box((x, y, z + h), (0.07, 0.07, 0.07), r.choice((RED, BLUE, DARK)))
    for s_ in (-1, 1):  # hangar bays with lit mouths, radiator fins
        b.box((s_ * 2.15, 0, 0.3), (1.2, 1.0, 0.65), MID)
        b.box((s_ * 2.76, 0, 0.3), (0.05, 0.7, 0.3), WARM)
        b.box((s_ * 2.15, 0, 0.68), (1.3, 1.12, 0.1), DARK)
        for i in range(9):
            b.box((-0.8 + i * 0.2, s_ * 2.1, 0.45), (0.05, 1.1, 0.75), DARK if i % 2 else LIGHT)
    b.cyl((0, 0, -1.6), (0, 0, 0), 0.35, DARK, 10, 0.9)
    return b.mesh(f"SM_Station_{seed}")


stations = [station_mesh(5), station_mesh(9), station_mesh(13)]
for i, (R, az, z, sc) in enumerate(((46.4, 22, -1.2, 1.15), (46.4, 118, -1.2, 0.95), (46.4, 196, -1.2, 1.1),
                                    (46.4, 338, -1.2, 1.0), (29.0, 72, -0.6, 0.8), (29.0, 148, -0.6, 0.7),
                                    (29.0, 204, -0.6, 0.85), (29.0, 350, -0.6, 0.7))):
    o = new_obj(f"SM_Station_{i}", stations[i % 3], "Outer", loc=azdir(az) * R + Vector((0, 0, z)), rot=(0, 0, rad(az)))
    o.scale = (sc,) * 3

# stay cables and radiator combs between the outer rings
b = MB()
for k in range(36):
    az = k * 10 + 5
    a, c = azdir(az) * 29.5 + Vector((0, 0, -0.6)), azdir(az + 4) * 40.2 + Vector((0, 0, -1.2))
    prev = a
    for i in range(1, 7):
        q = a.lerp(c, i / 6) - Vector((0, 0, 0.9 * math.sin(math.pi * i / 6)))
        b.cyl(prev, q, 0.035, DARK, 4)
        prev = q
    if k % 3 == 0:
        b.box(a.lerp(c, 0.5) - Vector((0, 0, 0.9)), (0.35, 0.35, 0.2), MID)
        b.box(a.lerp(c, 0.5) - Vector((0, 0, 0.75)), (0.09, 0.09, 0.09), BLUE if k % 6 else RED)
for az0 in (30, 150, 205, 330):
    for i in range(16):
        d = azdir(az0 + i * 0.75)
        turn = Matrix.Rotation(rad(az0 + i * 0.75), 3, 'Z')
        b.box(d * 27.6 + Vector((0, 0, -1.0)), (1.5, 0.05, 0.9), DARK if i % 2 else MID, turn)
        b.box(d * 26.82 + Vector((0, 0, -1.0)), (0.08, 0.07, 0.8), PAINT, turn)
new_obj("SM_Cables_Radiators", b.mesh("SM_Cables_Radiators"), "Outer")

# capital ships far out, and work drones around the gears
for i, (R, az, z, sweep, sc) in enumerate(((60, 150, 6, 9, 2.6), (68, 20, -5, -7, 3.1), (56, 345, 11, 8, 2.0))):
    orbit(f"Capital_{i}", 2, R, az, z, sweep, sc)
for i in range(48):
    orbit(f"Drone_{i:02d}", 3 if i % 3 else 1, rng.uniform(22.4, 23.1), rng.choice((130, 250, 310)) + rng.uniform(-13, 13),
          rng.uniform(-4.5, 4.5), rng.choice((-1, 1)) * rng.uniform(5, 14), rng.uniform(.13, .24))


# ---------------------------------------------------------------------- star
def sphere(name, radius, sub, mat, col="Star", parent=None):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=radius)
    for f in bm.faces:
        f.smooth = True
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    o = new_obj(name, me, col, parent=parent)
    o.visible_shadow = False
    o.visible_diffuse = False
    o.visible_volume_scatter = False
    return o


def sun_material():
    m = material("MAT_Star_Surface")
    N = Nodes(m.node_tree)
    out = N.n('ShaderNodeOutputMaterial')
    em = N.n('ShaderNodeEmission')
    co = N.n('ShaderNodeVectorMath', operation='SCALE')
    N.link(N.n('ShaderNodeTexCoord').outputs['Object'], co.inputs[0])
    co.inputs['Scale'].default_value = 0.1
    p = co.outputs[0]
    vr = random.Random(91)  # convective vortices: twist space around surface points
    for i in range(18):
        centre = Vector((vr.gauss(0, 1), vr.gauss(0, 1), vr.gauss(0, 1))).normalized()
        dist = N.n('ShaderNodeVectorMath', operation='DISTANCE')
        N.link(p, dist.inputs[0])
        dist.inputs[1].default_value = centre
        x = N.math('MULTIPLY', dist.outputs['Value'], 1.0 / vr.uniform(.15, .33))
        fall = N.math('EXPONENT', N.math('MULTIPLY', N.math('MULTIPLY', x, x), -1.0))
        rot = N.n('ShaderNodeVectorRotate', rotation_type='AXIS_ANGLE')
        N.link(p, rot.inputs['Vector'])
        rot.inputs['Axis'].default_value = centre
        N.put(rot.inputs['Angle'], N.math('MULTIPLY', fall, vr.choice((-1, 1)) * vr.uniform(1.0, 2.2)))
        p = rot.outputs[0]
    warp = N.n('ShaderNodeTexNoise', noise_dimensions='4D')
    N.link(p, warp.inputs['Vector'])
    warp.inputs['Scale'].default_value = 3.0
    warp.inputs['Detail'].default_value = 4
    for f, w in ((1, 0.0), (END, 0.5)):
        warp.inputs['W'].default_value = w
        warp.inputs['W'].keyframe_insert('default_value', frame=f)
    off = N.n('ShaderNodeVectorMath', operation='SCALE')
    N.link(warp.outputs['Color'], off.inputs[0])
    off.inputs['Scale'].default_value = 0.17
    q = N.n('ShaderNodeVectorMath', operation='ADD')
    N.link(p, q.inputs[0])
    N.link(off.outputs[0], q.inputs[1])
    q = q.outputs[0]

    def ridged(scale, sharp, w, distortion=0.0, detail=6):
        n = N.noise(q, scale, detail=detail, rough=0.62, distortion=distortion, w=w)
        return N.math('SUBTRACT', 1.0, N.math('MULTIPLY', N.math('ABSOLUTE', N.math('SUBTRACT', n, 0.5)), sharp), clamp=True)

    base = N.range(N.noise(q, 3.3, detail=10, rough=0.66, w=(0.0, 0.7)), 0.40, 0.62, 0.04, 0.82)
    gran = N.n('ShaderNodeTexVoronoi', voronoi_dimensions='3D')
    gran.inputs['Scale'].default_value = 38
    N.link(q, gran.inputs['Vector'])
    heat = N.math('ADD', base, N.math('MULTIPLY', ridged(6.5, 8.0, (3.0, 4.0)), 0.20))
    heat = N.math('ADD', heat, N.math('MULTIPLY', ridged(14.0, 7.0, (5.0, 6.2)), 0.17))
    heat = N.math('ADD', heat, N.math('MULTIPLY', N.math('SUBTRACT', 0.45, gran.outputs['Distance']), 0.90))
    heat = N.math('SUBTRACT', heat, N.math('MULTIPLY', ridged(4.6, 10.0, (6.0, 6.8), 1.6, 4), 0.28), clamp=True)
    spots = N.range(N.noise(q, 2.3, detail=8, rough=0.6, w=(2.0, 2.3)), 0.63, 0.72)
    heat = N.math('SUBTRACT', heat, N.math('MULTIPLY', spots, 0.85), clamp=True)
    hot = N.math('POWER', N.range(N.noise(q, 2.9, detail=8, rough=0.72, w=(9.0, 9.6)), 0.52, 0.68), 1.6)
    hot = N.math('MULTIPLY', hot, N.math('ADD', 0.35, ridged(12.0, 6.0, (7.0, 8.0))))
    col = N.ramp(heat, [(0.0, (0.085, 0.004, 0.0)), (0.24, (0.34, 0.025, 0.0)), (0.48, (0.84, 0.115, 0.001)),
                        (0.70, (1.0, 0.29, 0.003)), (0.87, (1.0, 0.54, 0.022)), (1.0, (1.0, 0.82, 0.14))])
    white = N.n('ShaderNodeVectorMath', operation='SCALE')
    white.inputs[0].default_value = (1.0, 0.78, 0.30)
    N.put(white.inputs['Scale'], N.math('MULTIPLY', hot, 2.5))
    lit = N.n('ShaderNodeVectorMath', operation='ADD')
    N.link(col, lit.inputs[0])
    N.link(white.outputs[0], lit.inputs[1])
    lw = N.n('ShaderNodeLayerWeight')
    lw.inputs['Blend'].default_value = 0.5
    rim_glow = N.n('ShaderNodeVectorMath', operation='SCALE')
    rim_glow.inputs[0].default_value = (1.0, 0.36, 0.012)
    N.put(rim_glow.inputs['Scale'], N.math('MULTIPLY', N.math('POWER', lw.outputs['Facing'], 2.6), 2.1))
    final = N.n('ShaderNodeVectorMath', operation='ADD')
    N.link(lit.outputs[0], final.inputs[0])
    N.link(rim_glow.outputs[0], final.inputs[1])
    N.link(final.outputs[0], em.inputs['Color'])
    em.inputs['Strength'].default_value = 1.08
    N.link(em.outputs[0], out.inputs['Surface'])
    m.cycles.emission_sampling = 'NONE'
    return m


def corona_material():
    """Flame tongues and halo on a disc that always faces the camera."""
    m = material("MAT_Corona")
    N = Nodes(m.node_tree)
    out = N.n('ShaderNodeOutputMaterial')
    co = N.n('ShaderNodeTexCoord').outputs['Object']
    radius = N.n('ShaderNodeVectorMath', operation='LENGTH')
    N.link(co, radius.inputs[0])
    radius = radius.outputs['Value']
    direction = N.n('ShaderNodeVectorMath', operation='NORMALIZE')
    N.link(co, direction.inputs[0])
    h = N.math('MAXIMUM', N.math('SUBTRACT', radius, 10.0), 0.0)

    def polar(around, outward):
        a = N.n('ShaderNodeVectorMath', operation='SCALE')
        N.link(direction.outputs[0], a.inputs[0])
        a.inputs['Scale'].default_value = around
        z = N.n('ShaderNodeCombineXYZ')
        N.put(z.inputs['Z'], N.math('MULTIPLY', h, outward))
        add = N.n('ShaderNodeVectorMath', operation='ADD')
        N.link(a.outputs[0], add.inputs[0])
        N.link(z.outputs[0], add.inputs[1])
        return add.outputs[0]

    tongues = N.range(N.noise(polar(3.4, 0.30), 1.0, detail=6, rough=0.62, distortion=0.9, w=(0.0, 1.6)), 0.34, 0.70)
    threads = N.range(N.noise(polar(11.0, 0.55), 1.0, detail=8, rough=0.66, distortion=1.4, w=(4.0, 6.0)), 0.38, 0.66)
    reach = N.math('ADD', 0.35, N.math('MULTIPLY', N.math('POWER', tongues, 2.0), 2.6))
    flame = N.math('EXPONENT', N.math('MULTIPLY', N.math('DIVIDE', h, reach), -1.0))
    flame = N.math('MULTIPLY', flame, N.math('ADD', 0.15, N.math('MULTIPLY', threads, 1.45)))
    halo = N.math('MULTIPLY', N.math('EXPONENT', N.math('MULTIPLY', h, -0.34)), 0.17)
    total = N.math('MULTIPLY', N.math('ADD', flame, halo), N.range(radius, 18.0, 29.0, 1.0, 0.0))
    em = N.n('ShaderNodeEmission')
    N.link(N.ramp(N.range(h, 0.0, 6.0), [(0.0, (1.0, 0.52, 0.035)), (0.16, (1.0, 0.24, 0.004)),
                                         (0.5, (0.85, 0.10, 0.001)), (1.0, (0.40, 0.035, 0.002))]), em.inputs['Color'])
    N.put(em.inputs['Strength'], total)
    tr = N.n('ShaderNodeBsdfTransparent')
    add = N.n('ShaderNodeAddShader')
    N.link(tr.outputs[0], add.inputs[0])
    N.link(em.outputs[0], add.inputs[1])
    N.link(add.outputs[0], out.inputs['Surface'])
    m.cycles.emission_sampling = 'NONE'
    return m


star_root = new_obj("EMPTY_Star", None, "Star")
spin(star_root, 14)
star_obj = sphere("SM_Star", 10.0, 7, sun_material(), parent=star_root)
disc = MB()
disc.add([Vector((x, y, 0)) for x, y in ((-30, -30), (30, -30), (30, 30), (-30, 30))], [[0, 1, 2, 3]], 0)
disc_mesh = disc.mesh("SM_Corona")
disc_mesh.materials.clear()
disc_mesh.materials.append(corona_material())
disc_mesh.polygons[0].material_index = 0
corona = new_obj("SM_Corona", disc_mesh, "Star")
corona.visible_shadow = corona.visible_diffuse = corona.visible_glossy = corona.visible_volume_scatter = False
corona.cycles.use_motion_blur = False

# prominences: looping plasma arcs
prom_mats = [emissive(f"MAT_Prominence_{i}", c, s) for i, (c, s) in
             enumerate((((0.9, 0.11, 0.001), 0.9), ((1.0, 0.36, 0.012), 1.15)))]
for m in prom_mats:  # soften into the background
    N = Nodes(m.node_tree)
    out = [n for n in m.node_tree.nodes if n.type == 'OUTPUT_MATERIAL'][0]
    em = [n for n in m.node_tree.nodes if n.type == 'EMISSION'][0]
    tr = N.n('ShaderNodeBsdfTransparent')
    mix = N.n('ShaderNodeMixShader')
    co = N.n('ShaderNodeTexCoord').outputs['Object']
    N.put(mix.inputs[0], N.range(N.noise(co, 1.3, detail=5, w=(0.0, 3.0)), 0.42, 0.70, 0.0, 0.7))
    N.link(tr.outputs[0], mix.inputs[1])
    N.link(em.outputs[0], mix.inputs[2])
    N.link(mix.outputs[0], out.inputs['Surface'])

for i in range(58):
    d = Vector((rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1))).normalized()
    t = d.orthogonal().normalized()
    t.rotate(Matrix.Rotation(rng.uniform(0, TAU), 3, d))
    side = d.cross(t)
    span = rng.uniform(.10, .34)
    height = rng.uniform(.5, 2.4) if i % 6 else rng.uniform(3.0, 6.2)
    cu = bpy.data.curves.new(f"CU_Prom_{i}", 'CURVE')
    cu.dimensions = '3D'
    cu.bevel_depth = rng.uniform(.022, .06) if i % 6 else rng.uniform(.06, .11)
    cu.bevel_resolution = 2
    for strand in range(3):
        sp = cu.splines.new('POLY')
        n = 34
        sp.points.add(n - 1)
        hj = height * rng.uniform(.75, 1.1)
        for k in range(n):
            u = k / (n - 1)
            ang = (u - 0.5) * span * 2
            base = (d * math.cos(ang) + t * math.sin(ang)) * (9.96 + hj * math.sin(math.pi * u) ** 0.8)
            wob = side * (math.sin(u * 9 + strand * 2 + i) * 0.14 + (strand - 1) * 0.16) * math.sin(math.pi * u)
            sp.points[k].co = (*(base + wob), 1)
            sp.points[k].radius = 0.25 + 0.9 * math.sin(math.pi * u) ** 0.5 * rng.uniform(.6, 1.0)
    cu.materials.append(prom_mats[i % 2])
    o = new_obj(f"FX_Prominence_{i:02d}", cu, "Star", parent=star_root)
    o.visible_shadow = o.visible_diffuse = False

# curled filaments lying on the photosphere
for i in range(70):
    d = Vector((rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1))).normalized()
    t = d.orthogonal().normalized()
    t.rotate(Matrix.Rotation(rng.uniform(0, TAU), 3, d))
    side = d.cross(t)
    cu = bpy.data.curves.new(f"CU_Curl_{i}", 'CURVE')
    cu.dimensions = '3D'
    cu.bevel_depth = rng.uniform(.025, .06)
    cu.bevel_resolution = 1
    size, turns, hand = rng.uniform(.06, .17), rng.uniform(.8, 1.8), rng.choice((-1, 1))
    sp = cu.splines.new('POLY')
    n = 46
    sp.points.add(n - 1)
    for k in range(n):
        u = k / (n - 1)
        a, rr = hand * u * turns * TAU, size * (0.15 + 0.85 * u)
        v = (d + t * math.cos(a) * rr + side * math.sin(a) * rr).normalized()
        sp.points[k].co = (*(v * (10.04 + 0.35 * math.sin(math.pi * u))), 1)
        sp.points[k].radius = math.sin(math.pi * u) ** 0.6 + 0.1
    cu.materials.append(prom_mats[i % 2])
    o = new_obj(f"FX_Curl_{i:02d}", cu, "Star", parent=star_root)
    o.visible_shadow = o.visible_diffuse = o.visible_glossy = False


# -------------------------------------------------------------- world / lights
def build_world():
    w = bpy.data.worlds.new("WORLD_DeepSpace")
    scene.world = w
    w.use_nodes = True
    w.node_tree.nodes.clear()
    N = Nodes(w.node_tree)
    out = N.n('ShaderNodeOutputWorld')
    bg = N.n('ShaderNodeBackground')
    d = N.n('ShaderNodeTexCoord').outputs['Generated']

    def scaled(color, fac):
        n = N.n('ShaderNodeVectorMath', operation='SCALE')
        if isinstance(color, bpy.types.NodeSocket):
            N.link(color, n.inputs[0])
        else:
            n.inputs[0].default_value = color
        N.put(n.inputs['Scale'], fac)
        return n.outputs[0]

    def add(a, b):
        n = N.n('ShaderNodeVectorMath', operation='ADD')
        N.put(n.inputs[0], a)
        N.put(n.inputs[1], b)
        return n.outputs[0]

    def stars(scale, size, gain, density):
        v = N.n('ShaderNodeTexVoronoi')
        v.inputs['Scale'].default_value = scale
        N.link(d, v.inputs['Vector'])
        sep = N.n('ShaderNodeSeparateColor')
        N.link(v.outputs['Color'], sep.inputs[0])
        dot = N.range(v.outputs['Distance'], size * 0.35, size, 1.0, 0.0)
        pick = N.math('POWER', N.range(sep.outputs[0], 1.0 - density, 1.0), 2.0)
        col = N.ramp(sep.outputs[1], [(0.0, (0.55, 0.68, 1.0)), (0.55, (1, 1, 1)), (1.0, (1.0, 0.72, 0.45))])
        return scaled(col, N.math('MULTIPLY', N.math('MULTIPLY', dot, pick), gain))

    normal = Vector((0.707, -0.638, -0.375)).normalized()
    dist = N.n('ShaderNodeVectorMath', operation='DOT_PRODUCT')
    N.link(d, dist.inputs[0])
    dist.inputs[1].default_value = normal
    x = N.math('ADD', dist.outputs['Value'], N.math('MULTIPLY', N.math('SUBTRACT', N.noise(d, 2.4, 5), 0.5), 0.45))
    band = N.math('POWER', N.range(N.math('ABSOLUTE', x), 0.0, 0.42, 1.0, 0.0), 2.0)
    clouds = N.math('POWER', N.range(N.noise(d, 5.5, 12, 0.66), 0.42, 0.74), 1.6)
    dust = N.range(N.noise(d, 9.0, 10, 0.7, 0.8), 0.46, 0.58, 1.0, 0.08)
    tone = N.ramp(N.noise(d, 3.2, 3), [(0.38, (0.035, 0.055, 0.11)), (0.52, (0.09, 0.075, 0.11)),
                                       (0.64, (0.19, 0.10, 0.08))])
    neb = scaled(scaled(tone, 1.7), N.math('MULTIPLY', N.math('MULTIPLY', band, N.math('ADD', clouds, 0.12)), dust))
    base = add((0.0016, 0.0022, 0.0042), neb)
    wisps = N.math('POWER', N.range(N.noise(d, 2.1, 11, 0.68, 0.6), 0.50, 0.78), 2.0)
    hue = N.ramp(N.noise(d, 1.4, 2), [(0.40, (0.020, 0.040, 0.095)), (0.52, (0.055, 0.042, 0.085)), (0.66, (0.085, 0.045, 0.050))])
    base = add(base, scaled(hue, N.math('MULTIPLY', N.math('MULTIPLY', wisps, dust), 1.6)))
    base = add(base, stars(520, 0.11, 2.2, 0.35))
    base = add(base, stars(170, 0.075, 7.0, 0.12))
    milky = scaled(stars(900, 0.22, 0.5, 0.8), N.math('MULTIPLY', band, dust))
    base = add(base, milky)
    core = N.math('POWER', N.range(N.math('ABSOLUTE', x), 0.0, 0.16, 1.0, 0.0), 2.0)
    mist = N.range(N.noise(d, 14.0, 9, 0.7), 0.40, 0.70)
    base = add(base, scaled((0.085, 0.072, 0.092), N.math('MULTIPLY', N.math('MULTIPLY', core, mist), dust)))

    lp = N.n('ShaderNodeLightPath')
    cam = N.n('ShaderNodeVectorMath', operation='SCALE')
    N.link(base, cam.inputs[0])
    N.put(cam.inputs['Scale'], lp.outputs['Is Camera Ray'])
    amb = scaled((0.010, 0.013, 0.022), N.math('SUBTRACT', 1.0, lp.outputs['Is Camera Ray']))
    N.link(add(cam.outputs[0], amb), bg.inputs['Color'])
    bg.inputs['Strength'].default_value = 1.0
    N.link(bg.outputs[0], out.inputs['Surface'])
    w.cycles.sampling_method = 'NONE'


build_world()


def light(name, kind, color, energy, **props):
    d = bpy.data.lights.new(name, kind)
    d.color, d.energy = color, energy
    for k, v in props.items():
        setattr(d, k, v)
    return new_obj(name, d, "Lights")


key = light("LGT_Star_Core", 'POINT', (1.0, 0.44, 0.10), 62000, shadow_soft_size=8.5)
key.visible_camera = False
key.visible_glossy = False
fill = light("LGT_Fill_Camera", 'SUN', (0.68, 0.76, 1.0), 3.0, angle=rad(8))
rim = light("LGT_Rim_Camera", 'SUN', (1.0, 0.70, 0.40), 2.4, angle=rad(4))
for lamp in (key, fill, rim):
    lamp.visible_volume_scatter = False
# a compact source seen only by the haze: rings cut real shafts of light out of it
ray = light("LGT_God_Rays", 'POINT', (1.0, 0.47, 0.11), 34000, shadow_soft_size=1.6)
ray.visible_camera = ray.visible_diffuse = ray.visible_glossy = ray.visible_transmission = False
haze_mat = material("MAT_Haze")
N = Nodes(haze_mat.node_tree)
vol = N.n('ShaderNodeVolumeScatter')
vol.inputs['Color'].default_value = (1.0, 0.82, 0.6, 1)
vol.inputs['Density'].default_value = 0.0006
vol.inputs['Anisotropy'].default_value = 0.35
N.link(vol.outputs[0], N.n('ShaderNodeOutputMaterial').inputs['Volume'])
haze = sphere("SM_Haze", 42.0, 3, haze_mat, col="Lights")
haze.visible_volume_scatter = True
haze.visible_glossy = haze.visible_transmission = False

# ------------------------------------------------------------------- cameras
# name, move, start (azimuth, radius, height), end, target0, target1, lens0, lens1, roll0, roll1
SHOTS = [
    ("01_Establish", "slow push-in with orbit", (248, 146, 55), (262, 108, 38), (0, 0, -1), (0, 0, -1), 40, 40, -7, -4),
    ("02_PolarHub", "crane down around the north hub", (293, 43, 52), (257, 38, 36), (0, 0, 7.0), (0, 0, 2.5), 25, 27, 0, 0),
    ("03_Equator", "lateral dolly along the equator ring", (297, 43, 9.0), (262, 36.5, 5.4), (4, -2, 1.0), (-4, -2, 1.0), 31, 32, -5, -3),
    ("04_GearPass", "zoom in on the gear hub", (281, 40, 6.5), (262, 32.5, 2.4), (-4.0, -2, 0.3), (-7.0, -3, 0.3), 29, 37, 7, 4),
    ("05_Hero", "majestic orbit", (285, 93, 41), (260, 79, 30), (0, 0, -1.5), (0, 0, -1.5), 37, 40, -9, -4),
    ("06_Spoke", "dolly along the truss toward the star", (280, 51, 7.4), (280, 33.5, 3.0), (0, 0, -6.0), (0, 0, -3.0), 27, 29, 0, 0),
    ("07_Array", "pan that reveals the star past the array", (268, 45, 5.0), (261, 39.5, 2.6), (-17.0, -1, 0.5), (-8.0, -1, -0.5), 35, 36, 0, 0),
    ("08_Lattice", "arc through the lattice", (302, 43, 17), (287, 36, 9.0), (8.0, -1, 0.0), (7.0, -1, -1.0), 28, 30, 11, 5),
    ("09_GearHero", "slow zoom into the great gear", (270, 46, 5.0), (257, 37, 7.0), (-5.5, -1, -0.3), (-7.0, -2, -0.2), 30, 39, -10, -2),
    ("10_Fleet", "pull back with the departing fleet", (240, 53, 13), (231, 80, 27), (-9, 0, 0), (-14, 0, -1), 32, 32, 10, 5),
]


def cyl(az, r, z):
    return Vector((r * math.cos(rad(az)), r * math.sin(rad(az)), z))


star_on_screen = {}
disc_prev = None
for i, (name, move, c0, c1, t0, t1, l0, l1, r0, r1) in enumerate(SHOTS):
    start = i * SHOT_LEN + 1
    data = bpy.data.cameras.new("CAM_" + name)
    data.sensor_width = 36
    data.clip_start, data.clip_end = 0.3, 4000
    cam = new_obj("CAM_" + name, data, "Cameras")
    cam["move"] = move
    # travel less of each path in the same time: slower, heavier camera
    calm = 0.55 if i in (0, 4, 9) else 0.42
    mid_ = [(a + b_) / 2 for a, b_ in zip(c0, c1)]
    c0, c1 = ([m + (v - m) * calm for m, v in zip(mid_, end_)] for end_ in (c0, c1))
    t0, t1 = Vector(t0), Vector(t1)
    t0, t1 = (t0 + t1) / 2 + (t0 - t1) * calm / 2, (t0 + t1) / 2 + (t1 - t0) * calm / 2
    l0, l1 = (l0 + l1) / 2 + (l0 - l1) * calm / 2, (l0 + l1) / 2 + (l1 - l0) * calm / 2
    r0, r1 = (r0 + r1) / 2 + (r0 - r1) * calm / 2, (r0 + r1) / 2 + (r1 - r0) * calm / 2
    c0, c1 = list(c0), list(c1)
    prev = None
    for k in range(SHOT_LEN):
        u = k / (SHOT_LEN - 1)
        u = 0.7 * u + 0.3 * u * u * (3 - 2 * u)  # near-constant, gentle ease
        pos = cyl(*[a + (b_ - a) * u for a, b_ in zip(c0, c1)])
        tgt = Vector(t0).lerp(Vector(t1), u)
        q = (tgt - pos).to_track_quat('-Z', 'Y')
        q = q @ Matrix.Rotation(rad(r0 + (r1 - r0) * u), 3, 'Z').to_quaternion()
        e = q.to_euler('XYZ', prev) if prev else q.to_euler('XYZ')
        prev = e
        cam.location, cam.rotation_euler = pos, e
        data.lens = l0 + (l1 - l0) * u
        cam.keyframe_insert('location', frame=start + k)
        cam.keyframe_insert('rotation_euler', frame=start + k)
        data.keyframe_insert('lens', frame=start + k)
        dist = pos.length
        face = pos.to_track_quat('Z', 'Y')
        disc_prev = face.to_euler('XYZ', disc_prev) if disc_prev else face.to_euler('XYZ')
        corona.rotation_euler = disc_prev
        corona.scale = (1.0 / math.sqrt(1.0 - (10.0 / dist) ** 2),) * 3
        corona.keyframe_insert('rotation_euler', frame=start + k)
        corona.keyframe_insert('scale', frame=start + k)
        v = q.inverted() @ (-pos)  # star centre in camera space
        fx = data.lens / data.sensor_width
        star_on_screen[start + k] = (0.5 + v.x / -v.z * fx, 0.5 + v.y / -v.z * fx * 16 / 9)
    marker = scene.timeline_markers.new(name, frame=start)
    marker.camera = cam
    if i == 0:
        scene.camera = cam

    # camera-relative fill and rim so every angle stays readable
    mid = (cyl(*c0) + cyl(*c1)) / 2
    fwd = ((Vector(t0) + Vector(t1)) / 2 - mid).normalized()
    right = fwd.cross(Vector((0, 0, 1))).normalized()
    up = right.cross(fwd)
    for lamp, travel in ((fill, fwd * 0.55 + right * 0.65 - up * 0.55),
                         (rim, -fwd * 0.35 - right * 0.85 - up * 0.3)):
        lamp.rotation_euler = travel.normalized().to_track_quat('-Z', 'Y').to_euler()
        lamp.keyframe_insert('rotation_euler', frame=start)
        lamp.keyframe_insert('rotation_euler', frame=start + SHOT_LEN - 1)

SHOT_PROPS = {"Shot02": 1, "Shot06": 5, "Shot07": 6, "Shot10": 9}

for col_name, shot in SHOT_PROPS.items():
    on0, on1 = shot * SHOT_LEN - SHOT_LEN + 1, shot * SHOT_LEN
    if col_name == "Shot02":
        on0, on1 = SHOT_LEN + 1, 2 * SHOT_LEN
    else:
        on0, on1 = shot * SHOT_LEN + 1, (shot + 1) * SHOT_LEN
    for o in COL[col_name].objects:
        keys = [(1, on0 > 1), (on0, False)]
        if on1 < END:
            keys.append((on1 + 1, True))
        for frame, hidden in keys:
            o.hide_render = o.hide_viewport = hidden
            o.keyframe_insert('hide_render', frame=frame)
            o.keyframe_insert('hide_viewport', frame=frame)

# ------------------------------------------------------------ render settings
r = scene.render
r.engine = 'CYCLES'
r.resolution_x, r.resolution_y, r.resolution_percentage = 1920, 1080, 100
r.image_settings.file_format = 'PNG'
r.image_settings.color_mode = 'RGB'
r.filepath = '//frames/frame_'
r.use_persistent_data = True
r.compositor_device = 'CPU'  # headless servers have no GPU context
c = scene.cycles
c.samples = 64
c.use_adaptive_sampling = True
c.adaptive_threshold = 0.03
c.use_denoising = True
c.denoiser = 'OPENIMAGEDENOISE'
c.max_bounces = 4
c.diffuse_bounces = 2
c.glossy_bounces = 3
c.transmission_bounces = 2
c.transparent_max_bounces = 24
c.sample_clamp_indirect = 6.0
c.caustics_reflective = c.caustics_refractive = False
c.volume_bounces = 0
c.volume_biased = True
c.volume_step_rate = 4.0

scene.view_settings.view_transform = 'Standard'  # keeps the star's gold saturated
scene.view_settings.look = 'None'

# fade in from black and out to black
EXPOSURE = 0.0
for frame, value in ((1, -9.0), (7, -2.2), (16, EXPOSURE), (END - 18, EXPOSURE), (END - 7, -2.2), (END, -9.0)):
    scene.view_settings.exposure = value
    scene.view_settings.keyframe_insert('exposure', frame=frame)
r.use_motion_blur = True
r.motion_blur_shutter = 0.4

# compositor: sun beams from the visible star only, bloom, grade, vignette
for o in COL["Star"].objects:
    if o.name != "SM_Corona":
        o.pass_index = 1
scene.view_layers[0].use_pass_object_index = True
ng = bpy.data.node_groups.new("COMP_Dyson", 'CompositorNodeTree')
ng.interface.new_socket(name="Image", in_out='OUTPUT', socket_type='NodeSocketColor')
N = Nodes(ng)
layers = N.n('CompositorNodeRLayers', scene=scene)
image = layers.outputs['Image']


def blend(kind, a, b, fac=1.0):
    n = N.n('ShaderNodeMix', data_type='RGBA', blend_type=kind)
    n.inputs[0].default_value = fac
    N.put(n.inputs[6], a)
    N.put(n.inputs[7], b)
    return n.outputs[2]


mask = N.n('CompositorNodeIDMask')
index_pass = [o for o in layers.outputs if o.name in ('Object Index', 'IndexOB')][0]
N.link(index_pass, mask.inputs['ID value'])
mask.inputs['Index'].default_value = 1
mask.inputs['Anti-Alias'].default_value = True
source = blend('MULTIPLY', image, mask.outputs['Alpha'])
beams = N.n('CompositorNodeGlare')
beams.inputs['Type'].default_value = 'Sun Beams'
beams.inputs['Threshold'].default_value = 0.35
beams.inputs['Size'].default_value = 0.62
beams.inputs['Jitter'].default_value = 0.25
for frame, xy in star_on_screen.items():
    beams.inputs['Sun Position'].default_value = xy
    beams.inputs['Sun Position'].keyframe_insert('default_value', frame=frame)
N.link(source, beams.inputs['Image'])
image = blend('ADD', image, blend('MULTIPLY', beams.outputs['Glare'], (1.0, 0.55, 0.20, 1)), 0.75)

for kind, threshold, strength, size in (('Bloom', 0.92, 0.50, 0.55), ('Fog Glow', 1.5, 0.16, 0.8)):
    g = N.n('CompositorNodeGlare')
    g.inputs['Type'].default_value = kind
    g.inputs['Quality'].default_value = 'High'
    g.inputs['Threshold'].default_value = threshold
    g.inputs['Strength'].default_value = strength
    g.inputs['Size'].default_value = size
    N.link(image, g.inputs['Image'])
    image = g.outputs['Image']

image = blend('MULTIPLY', image, (1.04, 1.0, 0.95, 1))        # warm highlights
image = blend('ADD', image, (0.0, 0.0010, 0.0040, 1))      # cool shadows
coords = N.n('CompositorNodeImageCoordinates')
N.link(layers.outputs['Image'], coords.inputs['Image'])
centred = N.n('ShaderNodeVectorMath', operation='SUBTRACT')
N.link(coords.outputs['Normalized'], centred.inputs[0])
centred.inputs[1].default_value = (0.5, 0.5, 0.0)
dist = N.n('ShaderNodeVectorMath', operation='LENGTH')
N.link(centred.outputs[0], dist.inputs[0])
image = blend('MULTIPLY', image, N.range(dist.outputs['Value'], 0.34, 0.74, 1.0, 0.55))
lens = N.n('CompositorNodeLensdist')
lens.inputs['Dispersion'].default_value = 0.006
N.link(image, lens.inputs['Image'])
N.link(lens.outputs['Image'], N.n('NodeGroupOutput').inputs['Image'])
scene.compositing_node_group = ng

scene.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(OUT), compress=True)
tris = sum(len(p.vertices) - 2 for m in bpy.data.meshes for p in m.polygons)
print(f"BUILT {OUT}: {len(scene.objects)} objects, {tris} unique mesh triangles, {END} frames")
