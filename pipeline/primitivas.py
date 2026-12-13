"""Fast primitive creation for the 3D model bot (data API, no bpy.ops).

bpy.ops primitive_add + transform_apply + modifier_apply each trigger a
full view-layer/depsgraph update; with hundreds of detail parts that was
~11s of the moto build. Creating meshes via bpy.data and deferring
modifier application to one evaluated-depsgraph pass at the end cuts
that to well under a second, with the same geometry, UVs and finish
(smooth-by-angle + weighted normals + bevel).

Usage in a builder script:
    from primitivas import (box, soft_box, sphere, cyl, cone, torus,
                            tube, raw_box, finish, bevel, apply_pending)
    ... build parts ...
    apply_pending()   # once, before joining/rendering/exporting
"""
import math
import os

import bpy
from mathutils import Euler, Matrix, Quaternion, Vector

# Modo leve (SOL_LIGHT_MODE=1): usado SO pelo MCP no Render free
# (512MB). O bot do Discord usa ~/workspace/tools/ sem esta variavel
# e continua com qualidade total.
LIGHT = os.environ.get("SOL_LIGHT_MODE") == "1"

_pending = []  # objects with modifiers waiting for one depsgraph pass


def _obj(name, verts, faces, uvs=None, material=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    if uvs is not None:
        layer = mesh.uv_layers.new(name="UVMap")
        flat = [c for uv in uvs for c in uv]
        layer.data.foreach_set("uv", flat)
    o = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(o)
    bpy.context.view_layer.objects.active = o
    if material is not None:
        mesh.materials.append(material)
    return o


def scale_about(o, center, scale):
    """Scale baked mesh geometry around a center point (sails, plates)."""
    c = Vector(center)
    m = (Matrix.Translation(c) @ Matrix.Diagonal((*scale, 1.0))
         @ Matrix.Translation(-c))
    o.data.transform(m)
    o.data.update()
    return o


def _xform(o, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1), quat=None):
    """Bake loc/rot/scale into the mesh (object stays at origin, so a
    later .location offset by the caller still works)."""
    q = quat if quat is not None else Euler(rot).to_quaternion()
    m = Matrix.LocRotScale(Vector(loc), q, Vector(scale))
    o.data.transform(m)
    o.data.update()
    return o


def finish(o, material=None, angle=42):
    """Smooth-by-angle + weighted normals, deferred to apply_pending()."""
    o.data.shade_smooth()
    try:
        o.data.set_sharp_from_angle(angle=math.radians(angle))
    except Exception:
        pass
    if LIGHT:  # sem weighted-normal no modo leve
        if material is not None and material.name not in [
                m.name for m in o.data.materials if m]:
            o.data.materials.append(material)
        return o
    mod = o.modifiers.new("wn", "WEIGHTED_NORMAL")
    mod.keep_sharp = True
    if o not in _pending:
        _pending.append(o)
    if material is not None and material.name not in [
            m.name for m in o.data.materials if m]:
        o.data.materials.append(material)
    return o


def bevel(o, width, segments=3):
    if width <= 0:
        return o
    mod = o.modifiers.new("bev", "BEVEL")
    mod.width = width
    mod.segments = 1 if LIGHT else segments
    mod.limit_method = "ANGLE"
    if o not in _pending:
        _pending.append(o)
    return o


def apply_pending():
    """Apply every deferred modifier in one depsgraph evaluation."""
    if not _pending:
        return
    dg = bpy.context.evaluated_depsgraph_get()
    for o in _pending:
        if not o.modifiers:
            continue
        try:
            new = bpy.data.meshes.new_from_object(o.evaluated_get(dg))
        except Exception:
            o.modifiers.clear()
            continue
        old = o.data
        mats = list(old.materials)
        o.data = new
        o.modifiers.clear()
        if mats and not list(new.materials):
            for m in mats:
                new.materials.append(m)
        if old.users == 0:
            bpy.data.meshes.remove(old)
    _pending.clear()


# --- primitive geometry (verts, faces, per-loop UVs) -------------------

def _cube_geo():
    v = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1),
         (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
    f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
         (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    uv = [(0, 0), (1, 0), (1, 1), (0, 1)] * 6
    return v, f, uv


def _cyl_geo(radius, depth, r2, verts_n):
    if LIGHT:
        verts_n = min(verts_n, 16)
    """Cylinder/cone along Z, capped. r2 = top radius (0 = cone tip)."""
    verts, faces, uvs = [], [], []
    hz = depth / 2
    for i in range(verts_n):
        a = 2 * math.pi * i / verts_n
        verts.append((math.cos(a) * radius, math.sin(a) * radius, -hz))
    for i in range(verts_n):
        a = 2 * math.pi * i / verts_n
        verts.append((math.cos(a) * r2, math.sin(a) * r2, hz))
    for i in range(verts_n):
        j = (i + 1) % verts_n
        faces.append((i, j, verts_n + j, verts_n + i))
        u0, u1 = i / verts_n, (i + 1) / verts_n
        uvs += [(u0, 0), (u1, 0), (u1, 1), (u0, 1)]
    if radius > 0:  # bottom cap fan
        c = len(verts)
        verts.append((0, 0, -hz))
        for i in range(verts_n):
            j = (i + 1) % verts_n
            faces.append((j, i, c))
            uvs += [(0.5 + 0.5 * math.cos(2 * math.pi * j / verts_n),
                     0.5 + 0.5 * math.sin(2 * math.pi * j / verts_n)),
                    (0.5 + 0.5 * math.cos(2 * math.pi * i / verts_n),
                     0.5 + 0.5 * math.sin(2 * math.pi * i / verts_n)),
                    (0.5, 0.5)]
    if r2 > 0:  # top cap fan
        c = len(verts)
        verts.append((0, 0, hz))
        for i in range(verts_n):
            j = (i + 1) % verts_n
            faces.append((verts_n + i, verts_n + j, c))
            uvs += [(0.5 + 0.5 * math.cos(2 * math.pi * i / verts_n),
                     0.5 + 0.5 * math.sin(2 * math.pi * i / verts_n)),
                    (0.5 + 0.5 * math.cos(2 * math.pi * j / verts_n),
                     0.5 + 0.5 * math.sin(2 * math.pi * j / verts_n)),
                    (0.5, 0.5)]
    return verts, faces, uvs


def _sphere_geo(segments=20, rings=10, power=None):
    if LIGHT:
        segments, rings = min(segments, 18), min(rings, 10)
    verts, faces, uvs = [], [], []
    for ri in range(rings + 1):
        phi = math.pi * ri / rings
        for si in range(segments):
            th = 2 * math.pi * si / segments
            p = (math.sin(phi) * math.cos(th), math.sin(phi) * math.sin(th),
                 math.cos(phi))
            if power is not None:  # superellipsoid: fuller than a sphere
                p = tuple(math.copysign(abs(c) ** power, c) if c else 0.0
                          for c in p)
            verts.append(p)
    for ri in range(rings):
        for si in range(segments):
            j = (si + 1) % segments
            a, b = ri * segments + si, ri * segments + j
            faces.append((a, b, b + segments, a + segments))
            u0, u1 = si / segments, (si + 1) / segments
            v0, v1 = 1 - ri / rings, 1 - (ri + 1) / rings
            uvs += [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
    return verts, faces, uvs


def _torus_geo(major, minor, major_seg=28, minor_seg=8):
    if LIGHT:
        major_seg, minor_seg = min(major_seg, 24), min(minor_seg, 8)
    verts, faces, uvs = [], [], []
    for i in range(major_seg):
        a = 2 * math.pi * i / major_seg
        for j in range(minor_seg):
            b = 2 * math.pi * j / minor_seg
            r = major + minor * math.cos(b)
            verts.append((r * math.cos(a), r * math.sin(a),
                          minor * math.sin(b)))
    for i in range(major_seg):
        i2 = (i + 1) % major_seg
        for j in range(minor_seg):
            j2 = (j + 1) % minor_seg
            a, b = i * minor_seg + j, i2 * minor_seg + j
            faces.append((a, b, i2 * minor_seg + j2, i * minor_seg + j2))
            u0, u1 = i / major_seg, (i + 1) / major_seg
            v0, v1 = j / minor_seg, (j + 1) / minor_seg
            uvs += [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
    return verts, faces, uvs


# --- public builders (same signatures the scripts already use) ---------

def box(name, loc, scale, material, bevel_w=0.02, rot=(0, 0, 0)):
    o = _obj(name, *_cube_geo())
    _xform(o, loc, rot, scale)
    bevel(o, min(bevel_w, min(scale) * 0.92))
    return finish(o, material)


def soft_box(name, loc, scale, material, rot=(0, 0, 0), power=0.72):
    """Pillow-like rounded volume: superellipsoid, no hard corners."""
    o = _obj(name, *_sphere_geo(26, 16, power=power))
    _xform(o, loc, rot, scale)
    return finish(o, material, angle=80)


def sphere(name, loc, scale, material, segments=26, rings=14):
    o = _obj(name, *_sphere_geo(segments, rings))
    _xform(o, loc, (0, 0, 0), scale)
    return finish(o, material, angle=80)


def cyl(name, loc, radius, depth, material, rot=(0, 0, 0), r2=None,
        vertices=24):
    o = _obj(name, *_cyl_geo(radius, depth, radius if r2 is None else r2,
                             vertices))
    _xform(o, loc, rot)
    bevel(o, min(0.012, depth * 0.2, radius * 0.35), segments=3)
    return finish(o, material)


def cone(name, loc, r1, depth, material, rot=(0, 0, 0), vertices=24):
    o = _obj(name, *_cyl_geo(r1, depth, 0.0, vertices))
    _xform(o, loc, rot)
    return finish(o, material, angle=70)


def torus(name, loc, major, minor, material, rot=(0, 0, 0),
          major_seg=36, minor_seg=12):
    o = _obj(name, *_torus_geo(major, minor, major_seg, minor_seg))
    _xform(o, loc, rot)
    return finish(o, material, angle=80)


def tube(name, p1, p2, radius, material, r2=None):
    a, b = Vector(p1), Vector(p2)
    o = _obj(name, *_cyl_geo(radius, (b - a).length,
                             radius if r2 is None else r2, 16))
    q = Vector((0, 0, 1)).rotation_difference(b - a)
    _xform(o, (a + b) / 2, quat=q)
    return finish(o, material, angle=70)


def joint(name, loc, radius, material):
    return sphere(name, loc, (radius, radius, radius), material)


def raw_box(name, loc, scale, material, rot=(0, 0, 0)):
    """Cheap small detail box (no bevel): tread, chain links, stitching."""
    o = _obj(name, *_cube_geo())
    _xform(o, loc, rot, scale)
    if material is not None:
        o.data.materials.append(material)
    return o


def mesh_obj(name, verts, faces, uvs=None, material=None):
    """Custom from_pydata mesh with UVs (profile/arc/lathe builders)."""
    return _obj(name, verts, faces, uvs, material)


def ensure_outward(o):
    """Flip faces if the signed volume says normals point inward
    (replaces edit-mode normals_make_consistent)."""
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(o.data)
    try:
        vol = bm.calc_volume(signed=True)
    except Exception:
        vol = 1.0
    bm.free()
    if vol < 0:
        o.data.flip_normals()
    return o
