"""Build a non-human 3D model from scratch with Blender primitives.

Usage: blender -b --python montar_objeto.py -- <colors.json> <out.glb> [preview.png]

Tipo comes from extrair_cores.py: carro, moto, cadeira, animal
(cao/felino/ave/peixe/cavalo), aviao, barco, bicicleta, robo,
dinossauro, casa, arvore, guitarra, objeto, caminhao (bau/onibus),
trem, helicoptero, foguete, sofa or tenis. Per-region colors (regiao_topo/meio/base) from the image
are distributed across parts (roof/walls, tail/fuselage, ...).
Approximates shape + dominant colors of the image. Never a relief
plate / inflated silhouette (Edson rejected those, 2026-12-12).
Front of the model faces -Y, matching the human path.
"""
import json
import math
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from texturas import mat_textured
from primitivas import (apply_pending, bevel as _bevel, box, cone, cyl,
                        ensure_outward, finish as _finish, joint, mesh_obj,
                        raw_box, scale_about, soft_box, sphere, torus, tube)

args = sys.argv[sys.argv.index("--") + 1:]
COLORS = json.load(open(args[0]))
out = args[1]
preview = args[2] if len(args) > 2 else None
tipo = COLORS.get("tipo", "objeto")


def col(key, fallback):
    return tuple(COLORS.get(key, fallback))


bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()


def mat(name, rgb, rough=0.6, metallic=0.0, kind="plastic", repeat=2.0):
    # real baked procedural texture per material (wood grain, brushed
    # metal, tire tread, glass streaks...), embedded in the .glb
    return mat_textured(name, rgb, kind, rough=rough, metallic=metallic,
                        repeat=repeat)


_material = COLORS.get("material", "plastico")
_rough, _metal = {"madeira": (0.8, 0.0), "metal": (0.3, 0.85),
                  "plastico": (0.45, 0.0)}.get(_material, (0.5, 0.0))
_kind_mat = {"madeira": "wood", "metal": "metal",
             "plastico": "plastic"}.get(_material, "plastic")

# texture kind per role, by model type
if tipo in ("carro", "moto", "bicicleta", "aviao", "caminhao", "trem", "helicoptero", "foguete"):
    _kinds = {"principal": "paint", "secundaria": "plastic",
              "detalhe": "metal", "extra": "plastic",
              "topo": "paint", "meio": "paint", "base": "plastic"}
elif tipo == "animal":
    _kinds = {"principal": "fur", "secundaria": "fur", "detalhe": "fur",
              "extra": "fur", "topo": "fur", "meio": "fur", "base": "fur"}
elif tipo == "dinossauro":
    _kinds = {"principal": "scales", "secundaria": "scales",
              "detalhe": "scales", "extra": "scales",
              "topo": "scales", "meio": "scales", "base": "scales"}
elif tipo == "arvore":
    _kinds = {"principal": "leaf", "secundaria": "wood",
              "detalhe": "leaf", "extra": "leaf",
              "topo": "leaf", "meio": "leaf", "base": "wood"}
elif tipo == "casa":
    _kinds = {"principal": "plaster", "secundaria": "wood",
              "detalhe": "wood", "extra": "plastic",
              "topo": "roof", "meio": "plaster", "base": "plaster"}
elif tipo == "robo":
    _kinds = {"principal": "metal", "secundaria": "metal",
              "detalhe": "glass", "extra": "plastic",
              "topo": "metal", "meio": "metal", "base": "metal"}
elif tipo in ("sofa", "tenis"):
    _kinds = {"principal": "fabric", "secundaria": "fabric",
              "detalhe": "fabric", "extra": "fabric",
              "topo": "fabric", "meio": "fabric", "base": "rubber"}
elif tipo in ("cadeira", "guitarra", "barco"):
    _k = "wood" if _material == "madeira" else _kind_mat
    _kinds = {"principal": _k, "secundaria": _k, "detalhe": _k,
              "extra": "plastic", "topo": _k, "meio": _k, "base": _k}
else:  # objeto generico: follow the detected material
    _kinds = {"principal": _kind_mat, "secundaria": _kind_mat,
              "detalhe": _kind_mat, "extra": "plastic",
              "topo": _kind_mat, "meio": _kind_mat, "base": _kind_mat}

PRINCIPAL = mat("Principal", col("principal", (0.5, 0.1, 0.1)),
                0.28 if tipo == "carro" else _rough,
                0.35 if tipo == "carro" else _metal,
                _kinds["principal"], 2.0)
SECUNDARIA = mat("Secundaria", col("secundaria", (0.1, 0.1, 0.12)), 0.5,
                 0.0, _kinds["secundaria"], 2.0)
DETALHE = mat("Detalhe", col("detalhe", (0.8, 0.8, 0.8)), 0.35, 0.3,
              _kinds["detalhe"], 2.0)
EXTRA = mat("Extra", col("extra", (0.6, 0.4, 0.2)), 0.6, 0.0,
            _kinds["extra"], 2.0)
# dark parts are tires/grips: tread texture with grooves
ESCURA = mat("Escura", col("escura", (0.02, 0.02, 0.02)), 0.9, 0.0,
             "tire", 3.0)
VIDRO = mat("Vidro", (0.015, 0.045, 0.085), 0.14, 0.35, "glass", 1.0)
BRANCO = mat("Branco", (0.9, 0.9, 0.9), 0.35, 0.0, "plastic", 2.0)
CROMO = mat("Cromo", (0.75, 0.78, 0.82), 0.16, 0.95, "chrome", 2.0)
VERMELHO = mat("Vermelho", (0.55, 0.02, 0.02), 0.22, 0.0, "glass", 1.0)
AMBAR = mat("Ambar", (0.85, 0.45, 0.02), 0.25, 0.0, "glass", 1.0)
COLEIRA = mat("Coleira", col("collar_color", (0.6, 0.05, 0.05)), 0.6,
              0.0, "leather", 3.0)
# per-region colors from the image
TOPO = mat("RegiaoTopo", col("regiao_topo", col("principal", (0.5, 0.1, 0.1))),
           _rough, _metal, _kinds["topo"], 2.0)
MEIO = mat("RegiaoMeio", col("regiao_meio", col("principal", (0.5, 0.1, 0.1))),
           _rough, _metal, _kinds["meio"], 2.0)
BASEC = mat("RegiaoBase", col("regiao_base", col("secundaria", (0.1, 0.1, 0.12))),
            _rough, _metal, _kinds["base"], 2.0)
VERDE = mat("Verde", (0.035, 0.30, 0.07), 0.75, 0.0, "leaf", 3.0)
VERDE_CLARO = mat("VerdeClaro", (0.09, 0.45, 0.12), 0.75, 0.0, "leaf", 3.0)
MARROM = mat("Marrom", (0.16, 0.08, 0.03), 0.85, 0.0, "wood", 2.0)

# fidelity data from extrair_cores.measure(): real proportions,
# per-piece colors sampled in each piece's region, detail flags
MED = COLORS.get("medidas", {}) or {}
PEC = COLORS.get("pecas", {}) or {}
DET = COLORS.get("detalhes", {}) or {}
SUB = COLORS.get("subtipo") or DET.get("subtipo") or "padrao"
PADRAO = DET.get("padrao", "liso")


def _is_blue(rgb):
    r, g, b = (list(rgb) + [0, 0, 0])[:3]
    return b > 0.12 and b > r * 1.8 and b > g * 1.15


def _is_yellow(rgb):
    r, g, b = (list(rgb) + [0, 0, 0])[:3]
    return r > 0.30 and g > 0.16 and b < r * 0.35


# "custom" café-racer style (site illustration): explicit estilo, or a
# blue bike with yellow accents. The approved common moto is untouched.
CUSTOM = tipo == "moto" and (
    SUB == "custom" or
    COLORS.get("estilo") == "custom" or DET.get("estilo") == "custom" or (
        (_is_blue(PEC.get("tanque", ())) or _is_blue(col("principal", (0, 0, 0))))
        and any(_is_yellow(c) for c in (
            PEC.get("faixa", ()), col("extra", (0, 0, 0)),
            col("secundaria", (0, 0, 0)), col("detalhe", (0, 0, 0))))))


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def pmat(name, key, kind, fallback_mat, rough=0.45, metallic=0.0):
    """Material from the piece's own sampled color, else fallback."""
    if key in PEC:
        return mat(name, tuple(PEC[key]), rough, metallic, kind, 2.0)
    return fallback_mat


PADRAO_M = (mat("PadraoCor", tuple(PEC.get("padrao") or DET.get("padrao_cor")),
                0.4, 0.0, "paint", 2.0)
            if (PEC.get("padrao") or DET.get("padrao_cor"))
            else EXTRA)


def padrao_flancos(x0, x1, y, z0, z1):
    """Transfer detected surface pattern onto both flanks: horizontal
    bands, vertical bands, spots, or a two-tone lower band. Thin
    shells hugging the body, never a plate of the photo."""
    if PADRAO == "liso":
        return
    # vertical bands on vehicles are windows/doors, not paint stripes
    if PADRAO == "listras_v" and tipo in ("carro", "moto", "aviao", "barco", "caminhao", "trem", "helicoptero"):
        return
    if PADRAO.startswith("listras") and DET.get("padrao_intensidade", 1) < 0.6:
        return
    for sy in (y, -y):
        if PADRAO == "listras_h":
            for i in range(3):
                z = z0 + (z1 - z0) * (0.25 + 0.25 * i)
                box("PadraoListra", ((x0 + x1) / 2, sy, z),
                    ((x1 - x0) / 2, 0.012, (z1 - z0) * 0.055), PADRAO_M, 0.006)
        elif PADRAO == "listras_v":
            for i in range(5):
                x = x0 + (x1 - x0) * (0.12 + 0.19 * i)
                box("PadraoListraV", (x, sy, (z0 + z1) / 2),
                    ((x1 - x0) * 0.035, 0.012, (z1 - z0) / 2), PADRAO_M, 0.006)
        elif PADRAO == "manchas":
            spots = [(0.18, 0.72, 0.10), (0.42, 0.38, 0.13), (0.66, 0.68, 0.09),
                     (0.85, 0.42, 0.11), (0.30, 0.55, 0.07)]
            for fx, fz, fs in spots:
                sphere("PadraoMancha",
                       (x0 + (x1 - x0) * fx, sy, z0 + (z1 - z0) * fz),
                       ((x1 - x0) * fs, 0.014, (z1 - z0) * fs * 0.8), PADRAO_M)
        elif PADRAO == "dois_tons":
            box("PadraoDoisTons", ((x0 + x1) / 2, sy, z0 + (z1 - z0) * 0.22),
                ((x1 - x0) / 2, 0.012, (z1 - z0) * 0.22), PADRAO_M, 0.006)























def poly_tube(name, points, radius, material):
    """Tube along a polyline: cables, wipers, seat stitching."""
    for i in range(len(points) - 1):
        tube(name, points[i], points[i + 1], radius, material)


def helix(name, p1, p2, coil_r, wire_r, turns, material):
    """Coil spring between two points (rear shocks)."""
    from mathutils import Vector
    a, b = Vector(p1), Vector(p2)
    axis = (b - a).normalized()
    u = axis.cross(Vector((0, 1, 0)))
    if u.length < 0.1:
        u = axis.cross(Vector((1, 0, 0)))
    u.normalize()
    v = axis.cross(u)
    pts = []
    steps = int(turns * 6)
    for i in range(steps + 1):
        t = i / steps
        ang = t * turns * 2 * math.pi
        pts.append(tuple(a + (b - a) * t
                         + (u * math.cos(ang) + v * math.sin(ang)) * coil_r))
    poly_tube(name, pts, wire_r, material)


def tread_blocks(cx, cz, wr, width, material, count=26, depth=0.018, block=0.020):
    """Raised tread blocks around a tire (wheel plane = XZ, axle Y)."""
    for i in range(count):
        a = i * 2 * math.pi / count
        raw_box("SulcoPneu",
                (cx + math.cos(a) * (wr - depth * 0.4), 0,
                 cz + math.sin(a) * (wr - depth * 0.4)),
                (block, width * 0.42, depth * 0.55), material,
                rot=(0, -a + (0.35 if i % 2 else -0.35), 0))


def brake_disc(cx, cy, cz, r, caliper_mat, disc_mat=None):
    """Drilled brake disc + caliper."""
    cyl("DiscoFreio", (cx, cy, cz), r, 0.012, disc_mat or CROMO, (math.radians(90), 0, 0))
    cyl("DiscoCentro", (cx, cy, cz), r * 0.45, 0.02, ESCURA, (math.radians(90), 0, 0))
    for i in range(8):
        a = i * math.radians(45)
        cyl("FuroDisco", (cx + math.cos(a) * r * 0.78, cy, cz + math.sin(a) * r * 0.78),
            r * 0.065, 0.02, ESCURA, (math.radians(90), 0, 0))
    box("PincaFreio", (cx - r * 0.72, cy, cz + r * 0.55),
        (r * 0.34, 0.035, r * 0.42), caliper_mat, 0.012,
        rot=(0, math.radians(35), 0))


def _catmull(points, samples=6, closed=True):
    """Smooth a 2D polygon through its points (profile curves)."""
    pts = list(points)
    n = len(pts)
    out = []
    rng = range(n) if closed else range(n - 1)
    for i in rng:
        p0 = pts[(i - 1) % n] if closed else pts[max(i - 1, 0)]
        p1, p2 = pts[i % n], pts[(i + 1) % n]
        p3 = pts[(i + 2) % n] if closed else pts[min(i + 2, n - 1)]
        for s in range(samples):
            t = s / samples
            t2, t3 = t * t, t * t * t
            out.append(tuple(
                0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t
                       + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2
                       + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3)
                for k in (0, 1)))
    return out


def profile(name, points_xz, half_depth, material, bevel=0.035, taper=0.82):
    """Extrude a smoothed side profile (XZ) across Y with rounded,
    slightly tapered sides — car body, tank, seat, hull, fairing.
    This is a solid part with real thickness, not a relief plate."""
    pts = _catmull(points_xz, samples=4)
    layers = [(-half_depth, taper), (-half_depth * 0.86, 0.94),
              (-half_depth * 0.55, 0.99), (0.0, 1.0),
              (half_depth * 0.55, 0.99), (half_depth * 0.86, 0.94),
              (half_depth, taper)]
    cx = sum(p[0] for p in pts) / len(pts)
    cz = sum(p[1] for p in pts) / len(pts)
    verts, faces = [], []
    for y, f in layers:
        for x, z in pts:
            verts.append((cx + (x - cx) * f, y, cz + (z - cz) * f))
    n = len(pts)
    for li in range(len(layers) - 1):
        for i in range(n):
            a = li * n + i
            b = li * n + (i + 1) % n
            faces.append((a, b, b + n, a + n))
    faces.append(tuple(reversed(range(n))))
    faces.append(tuple(range((len(layers) - 1) * n, len(layers) * n)))
    xs = [v[0] for v in verts]; zs = [v[2] for v in verts]
    sx = max(max(xs) - min(xs), 1e-6); sz = max(max(zs) - min(zs), 1e-6)
    uvs = [((verts[i][0] - min(xs)) / sx, (verts[i][2] - min(zs)) / sz)
           for f in faces for i in f]
    o = ensure_outward(mesh_obj(name, verts, faces, uvs))
    _bevel(o, bevel, segments=3)
    return _finish(o, material, angle=55)



def facet_profile(name, points_xz, half_depth, material, bevel=0.008,
                  taper=0.88):
    """Angular mid-poly panel: straight-edged side polygon extruded
    across Y with tapered flanks (tank shrouds, side covers, tail,
    headlight mask). Unlike profile() it does not Catmull-round the
    corners, so separate panels read as separate pieces."""
    pts = list(points_xz)
    layers = [(-half_depth, taper), (-half_depth * 0.7, 0.97),
              (0.0, 1.0), (half_depth * 0.7, 0.97), (half_depth, taper)]
    cx = sum(q[0] for q in pts) / len(pts)
    cz = sum(q[1] for q in pts) / len(pts)
    verts, faces = [], []
    for y, f in layers:
        for x, z in pts:
            verts.append((cx + (x - cx) * f, y, cz + (z - cz) * f))
    n = len(pts)
    for li in range(len(layers) - 1):
        for i in range(n):
            a = li * n + i
            b = li * n + (i + 1) % n
            faces.append((a, b, b + n, a + n))
    faces.append(tuple(reversed(range(n))))
    faces.append(tuple(range((len(layers) - 1) * n, len(layers) * n)))
    xs = [v[0] for v in verts]; zs = [v[2] for v in verts]
    sx = max(max(xs) - min(xs), 1e-6); sz = max(max(zs) - min(zs), 1e-6)
    uvs = [((verts[i][0] - min(xs)) / sx, (verts[i][2] - min(zs)) / sz)
           for f in faces for i in f]
    o = ensure_outward(mesh_obj(name, verts, faces, uvs))
    _bevel(o, bevel, segments=2)
    return _finish(o, material, angle=38)


# ring template for loft_x: (y_frac, z_frac) around the section, with
# a slightly dished top (centre channel), full shoulder, widest flank
# and a tucked waist below it = sculpted character line, mid-poly.
_LOFT_RING = [(0.0, 0.965), (0.42, 1.0), (0.78, 0.90), (0.97, 0.68),
              (1.0, 0.50), (0.90, 0.32), (0.70, 0.13), (0.38, 0.025),
              (0.0, 0.0), (-0.38, 0.025), (-0.70, 0.13), (-0.90, 0.32),
              (-1.0, 0.50), (-0.97, 0.68), (-0.78, 0.90), (-0.42, 1.0)]


def loft_x(name, sections, material, bevel=0.010, angle=40):
    """Sculpted bodywork lofted along X. sections = [(x, z_top, z_bot,
    half_width), ...] rear->front (or any order); the surface flows
    continuously through the sections (tank shoulder curving down
    into the side shroud), faceted mid-poly, with real volume.
    This is a solid part, not a relief plate."""
    verts, faces = [], []
    ring = _LOFT_RING
    n = len(ring)
    for x, zt, zb, hw in sections:
        for yf, zf in ring:
            verts.append((x, yf * hw, zb + (zt - zb) * zf))
    for li in range(len(sections) - 1):
        for i in range(n):
            a = li * n + i
            b = li * n + (i + 1) % n
            faces.append((a, b, b + n, a + n))
    # end caps as fans around each end section centre
    for li, flip in ((0, True), (len(sections) - 1, False)):
        x, zt, zb, hw = sections[li]
        c = len(verts)
        verts.append((x, 0.0, (zt + zb) / 2))
        base = li * n
        for i in range(n):
            j = (i + 1) % n
            faces.append((base + j, base + i, c) if flip
                         else (base + i, base + j, c))
    xs = [v[0] for v in verts]; zs = [v[2] for v in verts]
    sx = max(max(xs) - min(xs), 1e-6); sz = max(max(zs) - min(zs), 1e-6)
    uvs = [((verts[i][0] - min(xs)) / sx, (verts[i][2] - min(zs)) / sz)
           for f in faces for i in f]
    o = ensure_outward(mesh_obj(name, verts, faces, uvs))
    _bevel(o, bevel, segments=2)
    return _finish(o, material, angle=angle)


def flank_ribbon(name, points, y_at, material, sgn=1, thick=0.009):
    """Curved graphic ribbon hugging a flank: points = [(x, z, width)],
    y_at(x, z) = flank half-width there. Real thin solid following the
    body curve (spark/Y graphic), not a straight stripe plate."""
    # smooth the path a little so the ribbon bends, not kinks
    pts = list(points)
    for _ in range(2):
        pts = [pts[0]] + [tuple((a[k] + 2 * b[k] + c[k]) / 4
                                for k in range(3))
                          for a, b, c in zip(pts, pts[1:], pts[2:])] \
            + [pts[-1]]
    verts, faces = [], []
    for i, (x, z, w) in enumerate(pts):
        x0, z0 = pts[max(i - 1, 0)][:2]
        x1, z1 = pts[min(i + 1, len(pts) - 1)][:2]
        dx, dz = x1 - x0, z1 - z0
        ln = max(math.hypot(dx, dz), 1e-6)
        px, pz = -dz / ln * w / 2, dx / ln * w / 2
        y = (y_at(x, z) + 0.004) * sgn
        verts += [(x + px, y, z + pz), (x - px, y, z - pz),
                  (x + px, y + thick * sgn, z + pz),
                  (x - px, y + thick * sgn, z - pz)]
    for i in range(len(pts) - 1):
        a = i * 4
        faces += [(a + 2, a + 3, a + 7, a + 6),      # outer face
                  (a, a + 4, a + 5, a + 1),          # inner face
                  (a, a + 2, a + 6, a + 4),          # edges
                  (a + 1, a + 5, a + 7, a + 3)]
    faces += [(0, 1, 3, 2)]
    a = (len(pts) - 1) * 4
    faces += [(a, a + 2, a + 3, a + 1)]
    uvs = [(verts[i][0], verts[i][2]) for f in faces for i in f]
    o = ensure_outward(mesh_obj(name, verts, faces, uvs))
    return _finish(o, material, angle=50)


def arc_panel(name, center, radius, width, thick, a0, a1, material):
    """Curved panel with real thickness following a wheel arc
    (fender/mudguard), angles in degrees from +X toward +Z."""
    cx, cy, cz = center
    steps = 18
    verts, faces = [], []
    for r in (radius, radius + thick):
        for y in (cy - width / 2, cy + width / 2):
            for i in range(steps + 1):
                a = math.radians(a0 + (a1 - a0) * i / steps)
                verts.append((cx + math.cos(a) * r, y, cz + math.sin(a) * r))
    ring = steps + 1
    # surfaces: outer(0..), inner, two sides, two end caps via quads
    def quad(a, b, c, d):
        faces.append((a, b, c, d))
    for i in range(steps):
        quad(ring + i, ring + i + 1, i + 1, i)                       # outer? (y- side row order)
        quad(2 * ring + i, 2 * ring + i + 1, 3 * ring + i + 1, 3 * ring + i)
        quad(i, i + 1, 2 * ring + i + 1, 2 * ring + i)
        quad(ring + i, 3 * ring + i, 3 * ring + i + 1, ring + i + 1)
    quad(0, ring, 3 * ring, 2 * ring)
    quad(steps, 2 * ring + steps, 3 * ring + steps, ring + steps)
    uvs = [(i % ring / steps, (verts[i][1] - (cy - width / 2)) / width)
           for f in faces for i in f]
    o = ensure_outward(mesh_obj(name, verts, faces, uvs))
    _bevel(o, min(0.012, thick * 0.4), segments=2)
    return _finish(o, material, angle=60)


def flat_panel(name, points_xy, z, thick, material, bevel=0.015):
    """Extrude a top-view polygon (XY) in Z: swept tapered wing,
    stabilizer, fin lying flat. Real thickness, rounded edges."""
    pts = list(points_xy)
    verts = [(x, y, z - thick / 2) for x, y in pts] + \
            [(x, y, z + thick / 2) for x, y in pts]
    n = len(pts)
    faces = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    sx = max(max(xs) - min(xs), 1e-6); sy = max(max(ys) - min(ys), 1e-6)
    uvs = [((verts[i][0] - min(xs)) / sx, (verts[i][1] - min(ys)) / sy)
           for f in faces for i in f]
    o = ensure_outward(mesh_obj(name, verts, faces, uvs))
    _bevel(o, bevel, segments=2)
    return _finish(o, material, angle=55)


def lathe(name, loc, prof_rz, material, rot=(0, 0, 0), segments=32):
    """Surface of revolution from (radius, z) points: muffler, lamp,
    bottle-like tank ends, vase, helmet dome."""
    verts, faces = [], []
    for r, z in prof_rz:
        for i in range(segments):
            a = 2 * math.pi * i / segments
            verts.append((math.cos(a) * r, math.sin(a) * r, z))
    for li in range(len(prof_rz) - 1):
        for i in range(segments):
            a = li * segments + i
            b = li * segments + (i + 1) % segments
            faces.append((a, b, b + segments, a + segments))
    zmin = min(z for _, z in prof_rz)
    zspan = max(max(z for _, z in prof_rz) - zmin, 1e-6)
    uvs = [((i % segments) / segments, (verts[i][2] - zmin) / zspan)
           for f in faces for i in f]
    o = ensure_outward(mesh_obj(name, verts, faces, uvs))
    from mathutils import Euler, Matrix, Vector
    o.data.transform(Matrix.LocRotScale(
        Vector(loc), Euler(rot).to_quaternion(), Vector((1, 1, 1))))
    o.data.update()
    return _finish(o, material, angle=70)


def roof_prism(name, loc, sx, sy, sz, material):
    """Triangular prism, ridge along X (house roof)."""
    x, y, z = loc
    verts = [(x - sx, y - sy, z), (x + sx, y - sy, z),
             (x + sx, y + sy, z), (x - sx, y + sy, z),
             (x - sx, y, z + sz), (x + sx, y, z + sz)]
    faces = [(0, 1, 5, 4), (1, 2, 5), (3, 4, 5, 2), (0, 4, 3), (0, 3, 2, 1)]
    uvs = [((verts[i][0] - (x - sx)) / (2 * sx),
            (verts[i][2] - z) / max(sz, 1e-6)) for f in faces for i in f]
    return mesh_obj(name, verts, faces, uvs, material)



def build_carro():
    # proportions measured from the photo (wheelbase, wheel size,
    # cabin position/height, hood height); defaults = old fixed sizes
    L = 2.3
    H = clamp(L / MED.get("aspect", 1.9), 0.95, 1.35) if MED else 1.09
    X = lambda f: (f - 0.5) * L
    Z = lambda y: (1 - y) * H
    body = pmat("CarroceriaCor", "carroceria", "paint", PRINCIPAL, 0.28, 0.35)
    roof_m = pmat("TetoCor", "teto", "paint", body, 0.28, 0.35)
    glass = pmat("VidroCor", "vidro", "glass", VIDRO, 0.08, 0.6)
    bumper = pmat("ParaChoqueCor", "parachoque", "plastic", SECUNDARIA, 0.6)
    head_m = pmat("FarolCor", "farol", "glass", BRANCO, 0.2)
    tail_m = pmat("LanternaCor", "lanterna", "glass", VERMELHO, 0.22)
    wr = clamp(MED.get("roda_dir", {}).get("diam_w", 0.23) * L / 2, 0.20, 0.34)
    wx_f = clamp(X(MED.get("roda_dir", {}).get("cx", 0.80)), 0.55, 0.92)
    wx_r = clamp(X(MED.get("roda_esq", {}).get("cx", 0.20)), -0.92, -0.55)
    cab_x0 = X(MED.get("cabine_x0", 0.26))
    cab_x1 = X(MED.get("cabine_x1", 0.74))
    cab_cx = (cab_x0 + cab_x1) / 2
    cab_sx = max(0.30, (cab_x1 - cab_x0) / 2)
    roof_z = Z(MED.get("teto_y", 0.04))
    hood_z = Z(MED.get("capo_y", 0.42))
    body_top = max(hood_z, roof_z * 0.62)
    # one flowing side silhouette: nose, hood, beltline, trunk, tail
    profile("Carroceria", [
        (-L / 2 + 0.06, 0.16), (-L / 2 + 0.02, body_top * 0.72),
        (-L / 2 + 0.10, body_top * 0.98), (cab_x0 - 0.18, body_top),
        (cab_x1 + 0.10, body_top * 0.99), (wx_f + 0.28, hood_z),
        (L / 2 - 0.10, hood_z * 0.82), (L / 2 - 0.02, hood_z * 0.55),
        (L / 2 - 0.06, 0.18), (wx_f, 0.10), (0.0, 0.08), (wx_r, 0.10),
    ], 0.46, body, bevel=0.045, taper=0.86)
    cab_h = max(0.18, (roof_z - body_top) / 2)
    # glasshouse: sloped windshield + curved roof line + sloped rear
    profile("Cabine", [
        (cab_x0 - 0.06, body_top - 0.04), (cab_x0 + 0.10, roof_z - 0.10),
        (cab_cx - cab_sx * 0.35, roof_z), (cab_cx + cab_sx * 0.42, roof_z - 0.02),
        (cab_x1 + 0.02, body_top + cab_h * 0.35), (cab_x1 - 0.08, body_top - 0.04),
        (cab_cx, body_top - 0.10),
    ], 0.38, glass, bevel=0.04, taper=0.80)
    soft_box("Teto", (cab_cx, 0, roof_z - 0.035), (cab_sx * 0.78, 0.32, 0.026), roof_m)
    for sy in (0.405, -0.405):
        box("Coluna", (cab_cx, sy, body_top + cab_h * 0.82), (0.035, 0.012, cab_h * 0.72), body, 0.01)
        for dx in (cab_x1 - 0.05, cab_x0 + 0.05):
            box("LinhaPorta", (dx, sy * 1.14, body_top * 0.62), (0.012, 0.008, body_top * 0.32), ESCURA, 0.004)
        box("LinhaPortaBase", (cab_cx, sy * 1.14, 0.24), (cab_sx * 0.8, 0.008, 0.012), ESCURA, 0.004)
        for dx in (cab_cx + cab_sx * 0.45, cab_cx - cab_sx * 0.55):
            box("MacanetaBolso", (dx, sy * 1.145, body_top - 0.06), (0.085, 0.01, 0.03), ESCURA, 0.01)
            box("Macaneta", (dx, sy * 1.16, body_top - 0.055), (0.065, 0.014, 0.016), CROMO, 0.008)
        box("FrisoLateral", (0, sy * 1.15, 0.34), (0.85, 0.01, 0.025), CROMO, 0.008)
    for sx in (wx_f, wx_r):
        for sy in (0.44, -0.44):
            # wheel-arch lip with thickness, hugging the tire
            arc_panel("ArcoRoda", (sx, sy * 1.06, wr), wr + 0.035, 0.055, 0.03,
                      -12, 192, body)
            # low-profile tire: thinner sidewall, wider tread band
            torus("PneuCarro", (sx, sy, wr), wr - 0.045, 0.052, ESCURA,
                  (math.radians(90), 0, 0))
            for i in range(18):
                a = i * 2 * math.pi / 18
                raw_box("SulcoPneuCarro",
                        (sx + math.cos(a) * (wr - 0.014), sy,
                         wr + math.sin(a) * (wr - 0.014)),
                        (0.016, 0.044, 0.005), ESCURA,
                        rot=(0, -a + (0.3 if i % 2 else -0.3), 0))
            cyl("DiscoRoda", (sx, sy, wr), wr * 0.62, 0.10, ESCURA,
                (math.radians(90), 0, 0))
            torus("Aro", (sx, sy * 1.14, wr), wr * 0.58, 0.026, CROMO, (math.radians(90), 0, 0))
            nsp = 5 if DET.get("roda_tipo", "liga") == "liga" else 10
            for i in range(nsp):
                a = i * math.radians(360 / nsp)
                soft_box("Raio", (sx + math.cos(a) * wr * 0.3, sy * 1.14,
                                  wr + math.sin(a) * wr * 0.3),
                         (wr * 0.3, 0.02, 0.03 if nsp == 5 else 0.013), CROMO,
                         rot=(0, -a, 0))
            cyl("Cubo", (sx, sy * 1.14, wr), 0.045, 0.05, ESCURA, (math.radians(90), 0, 0))
            for i in range(5):  # lug nuts + center cap
                a = i * math.radians(72) + 0.3
                cyl("ParafusoRoda", (sx + math.cos(a) * 0.032, sy * 1.17,
                                     wr + math.sin(a) * 0.032),
                    0.011, 0.02, CROMO, (math.radians(90), 0, 0))
            cyl("CalotaCentro", (sx, sy * 1.18, wr), 0.02, 0.018, body,
                (math.radians(90), 0, 0))
    for sy in (0.28, -0.28):
        # dark housing sunk into the nose, lens nearly flush (the old
        # protruding spheres read as eyeballs)
        soft_box("FarolCaixa", (L / 2 - 0.10, sy, hood_z - 0.105),
                 (0.04, 0.108, 0.064), ESCURA)
        sphere("Farol", (L / 2 - 0.075, sy, hood_z - 0.105),
               (0.024, 0.096, 0.056), head_m)
        for dy in (0.045, -0.045):
            cyl("RefletorFarol", (L / 2 - 0.045, sy + dy, hood_z - 0.10),
                0.028, 0.02, CROMO, (0, math.radians(90), 0))
            sphere("LenteFarol", (L / 2 - 0.034, sy + dy, hood_z - 0.10),
                   (0.012, 0.021, 0.021), VIDRO)
        box("LedFarol", (L / 2 - 0.038, sy, hood_z - 0.042),
            (0.012, 0.085, 0.010), BRANCO, 0.005)
        sphere("Seta", (L / 2 - 0.07, sy * 1.42, hood_z - 0.10),
               (0.032, 0.038, 0.042), AMBAR)
        soft_box("Lanterna", (-L / 2 + 0.04, sy, body_top - 0.12), (0.045, 0.13, 0.07), tail_m)
    box("Grade", (L / 2 - 0.05, 0, hood_z - 0.26), (0.05, 0.30, 0.11), ESCURA, 0.03)
    for dz in (-0.05, 0.0, 0.05):
        box("GradeFilete", (L / 2 - 0.02, 0, hood_z - 0.26 + dz), (0.02, 0.28, 0.014), CROMO, 0.006)
    soft_box("ParaChoqueDianteiro", (L / 2 - 0.06, 0, 0.20), (0.08, 0.45, 0.075), bumper)
    soft_box("ParaChoqueTraseiro", (-L / 2 + 0.06, 0, 0.22), (0.08, 0.45, 0.075), bumper)
    box("PlacaDianteira", (L / 2 + 0.02, 0, 0.20), (0.012, 0.14, 0.045), BRANCO, 0.005)
    box("PlacaTraseira", (-L / 2 - 0.02, 0, body_top - 0.24), (0.012, 0.14, 0.045), BRANCO, 0.005)
    cyl("LogoGrade", (L / 2 + 0.005, 0, hood_z - 0.26), 0.045, 0.025, CROMO,
        (0, math.radians(90), 0))
    cyl("LogoGradeCentro", (L / 2 + 0.02, 0, hood_z - 0.26), 0.028, 0.012, body,
        (0, math.radians(90), 0))
    # windshield wipers resting at the base of the glass
    for sy in (0.17, -0.17):
        poly_tube("Limpador", [(cab_x1 + 0.03, sy, body_top + 0.02),
                               (cab_x1 - 0.10, sy * 1.25, body_top + cab_h * 0.62)],
                  0.011, ESCURA)
        tube("Palheta", (cab_x1 - 0.10, sy * 1.25, body_top + cab_h * 0.62),
             (cab_x1 - 0.20, sy * 1.45, body_top + cab_h * 0.95), 0.016, ESCURA)
    for sy in (0.455, -0.455):
        box("SaiaLateral", (0, sy, 0.155), (0.62, 0.02, 0.055), ESCURA, 0.015)
    # shark-fin antenna on the roof rear
    soft_box("Antena", (cab_x0 + 0.17, 0, roof_z + 0.012),
             (0.052, 0.012, 0.024), body, rot=(0, math.radians(-16), 0))
    # dual exhaust tips
    for sy in (0.30, -0.30):
        cyl("Escapamento", (-L / 2 + 0.02, sy, 0.14), 0.038, 0.17, CROMO,
            (0, math.radians(90), 0))
        cyl("EscapamentoBoca", (-L / 2 - 0.065, sy, 0.14), 0.030, 0.02, ESCURA,
            (0, math.radians(90), 0))
    for sy in (0.485, -0.485):
        mz = body_top + cab_h * 1.05
        tube("HasteRetrovisorCarro", (cab_x1 - 0.06, sy * 0.68, mz - 0.05),
             (cab_x1 - 0.03, sy * 0.94, mz), 0.027, ESCURA)
        soft_box("Retrovisor", (cab_x1 - 0.03, sy, mz), (0.075, 0.038, 0.055), body)
        box("RetrovisorVidro", (cab_x1 - 0.098, sy, mz), (0.010, 0.032, 0.046), CROMO, 0.005)


    # ---- subtype identity + detected pattern (rodada 4) ----
    padrao_flancos(-L/2 + 0.18, L/2 - 0.18, 0.468, 0.20, body_top - 0.04)
    if SUB == "picape":
        bed_x0, bed_x1 = -L/2 + 0.06, cab_x0 - 0.04
        bed_cx, bed_sx = (bed_x0 + bed_x1) / 2, (bed_x1 - bed_x0) / 2
        box("CacambaFundo", (bed_cx, 0, body_top - 0.015),
            (bed_sx, 0.36, 0.025), ESCURA, 0.01)
        for i in range(5):
            box("CacambaRipinha", (bed_x0 + 0.08 + i * bed_sx * 0.36, 0,
                                   body_top + 0.012), (0.025, 0.34, 0.012), SECUNDARIA, 0.005)
        for sy in (0.415, -0.415):
            box("CacambaLateral", (bed_cx, sy, body_top + 0.075),
                (bed_sx, 0.035, 0.085), body, 0.02)
            box("CacambaBorda", (bed_cx, sy, body_top + 0.165),
                (bed_sx, 0.045, 0.018), ESCURA, 0.008)
        box("CacambaTampa", (bed_x0 + 0.02, 0, body_top + 0.075),
            (0.03, 0.42, 0.085), body, 0.02)
        box("VidroTraseiroCabine", (cab_x0 - 0.015, 0, body_top + cab_h * 0.95),
            (0.02, 0.30, cab_h * 0.62), glass, 0.01)
        for sy in (0.34, -0.34):  # roll bar behind the cab
            tube("SantoAntonio", (cab_x0 - 0.10, sy, body_top),
                 (cab_x0 - 0.10, sy, body_top + cab_h * 1.55), 0.028, ESCURA)
        tube("SantoAntonioTopo", (cab_x0 - 0.10, -0.34, body_top + cab_h * 1.55),
             (cab_x0 - 0.10, 0.34, body_top + cab_h * 1.55), 0.028, ESCURA)
    elif SUB == "suv":
        for sy in (0.24, -0.24):
            tube("RackTeto", (cab_x0 + 0.08, sy, roof_z + 0.035),
                 (cab_x1 - 0.08, sy, roof_z + 0.035), 0.022, ESCURA)
            for dx in (cab_x0 + 0.14, cab_cx, cab_x1 - 0.14):
                box("RackPe", (dx, sy, roof_z + 0.012), (0.035, 0.03, 0.022), ESCURA, 0.008)
            box("Estribo", (0, sy * 1.95, 0.17), (0.62, 0.045, 0.028), ESCURA, 0.01)
        box("EstepeTraseiro", (-L/2 - 0.07, 0, body_top - 0.05),
            (0.07, 0.30, 0.30), ESCURA, 0.05)
        cyl("EstepeCapa", (-L/2 - 0.145, 0, body_top - 0.05), 0.24, 0.03,
            body, (0, math.radians(90), 0))
    elif SUB == "hatch":
        profile("VidroTraseiroHatch", [(cab_x0 + 0.06, roof_z - 0.03),
                (cab_x0 - 0.34, body_top + 0.10), (cab_x0 - 0.42, body_top - 0.02),
                (cab_x0 - 0.02, body_top - 0.06)], 0.34, glass, bevel=0.03, taper=0.85)
        box("SpoilerHatch", (cab_x0 - 0.10, 0, roof_z + 0.045),
            (0.16, 0.34, 0.022), body, 0.01, rot=(0, math.radians(14), 0))
    elif SUB == "esportivo":
        for sy in (0.30, -0.30):
            tube("SuporteAerofolio", (-L/2 + 0.16, sy, body_top),
                 (-L/2 + 0.10, sy, body_top + 0.20), 0.024, ESCURA)
        box("Aerofolio", (-L/2 + 0.08, 0, body_top + 0.23),
            (0.17, 0.46, 0.025), ESCURA, 0.01, rot=(0, math.radians(-10), 0))
        box("Splitter", (L/2 - 0.02, 0, 0.085), (0.14, 0.46, 0.028), ESCURA, 0.01)
        for sy in (0.11, -0.11):  # racing stripes over hood/roof/trunk
            box("ListraCapo", ((cab_x1 + L/2) / 2 + 0.04, sy, hood_z + 0.012),
                ((L/2 - cab_x1) / 2 - 0.02, 0.075, 0.012), PADRAO_M, 0.005,
                rot=(0, math.radians(-6), 0))
            box("ListraTeto", (cab_cx, sy, roof_z + 0.012),
                (cab_sx * 0.72, 0.075, 0.012), PADRAO_M, 0.005)
            box("ListraTraseira", ((cab_x0 - L/2) / 2, sy, body_top + 0.012),
                ((cab_x0 + L/2) / 2 - 0.04, 0.075, 0.012), PADRAO_M, 0.005)
    else:  # seda: trunk lip
        box("SpoilerSeda", (-L/2 + 0.10, 0, body_top + 0.025),
            (0.13, 0.40, 0.02), body, 0.01, rot=(0, math.radians(8), 0))


def build_cadeira():
    # rounded-rect seat cushion on a frame, curved slatted back
    soft_box("AssentoBase", (0, 0, 0.58), (0.45, 0.43, 0.055), SECUNDARIA, power=0.55)
    soft_box("Assento", (0, -0.01, 0.65), (0.43, 0.41, 0.065), PRINCIPAL, power=0.6)
    # back posts curving back + three horizontal slats + top rail
    for sx in (0.38, -0.38):
        tube("MontanteEncosto", (sx, 0.36, 0.58), (sx, 0.44, 1.05), 0.038, SECUNDARIA, r2=0.032)
        tube("MontanteEncostoTopo", (sx, 0.44, 1.05), (sx, 0.47, 1.52), 0.032, SECUNDARIA, r2=0.027)
        sphere("TopoMontante", (sx, 0.47, 1.54), (0.04, 0.04, 0.04), DETALHE)
    for i, (zz, yy) in enumerate(((0.92, 0.415), (1.14, 0.445), (1.36, 0.465))):
        soft_box("RipinhaEncosto", (0, yy, zz), (0.39, 0.032, 0.085),
                 PRINCIPAL if i != 1 else EXTRA, rot=(math.radians(-7), 0, 0), power=0.6)
    soft_box("TraveTopo", (0, 0.475, 1.52), (0.41, 0.04, 0.055), SECUNDARIA, power=0.6)
    # splayed tapered legs + stretchers on all four sides + feet
    for sx in (1, -1):
        for sy in (1, -1):
            tube("Perna", (sx * 0.37, sy * 0.35, 0.58), (sx * 0.42, sy * 0.40, 0.03),
                 0.042, SECUNDARIA, r2=0.027)
            cyl("Pezinho", (sx * 0.42, sy * 0.40, 0.018), 0.045, 0.035, ESCURA)
    for sx in (0.40, -0.40):
        cyl("TravaLateral", (sx, 0, 0.22), 0.023, 0.74, DETALHE, (math.radians(90), 0, 0))
    cyl("TravaFrente", (0, -0.385, 0.26), 0.023, 0.78, DETALHE, (0, math.radians(90), 0))
    cyl("TravaTras", (0, 0.385, 0.18), 0.023, 0.78, DETALHE, (0, math.radians(90), 0))
    # seat stitching line
    for i in range(7):
        box("CosturaAssento", (-0.30 + i * 0.10, -0.36, 0.705),
            (0.03, 0.008, 0.008), EXTRA, 0.003)

def build_animal():
    if SUB == "peixe":
        build_peixe()
        return
    if SUB == "cavalo":
        build_cavalo()
        return
    if SUB == "ave":
        corpo_m = pmat("CorpoCor", "corpo", "fur", PRINCIPAL, 0.8)
        barriga_m = pmat("BarrigaCor", "barriga", "fur", SECUNDARIA, 0.8)
        cabeca_m = pmat("CabecaCor", "cabeca", "fur", corpo_m, 0.8)
        bico_m = mat("BicoCor", col("detalhe", (0.85, 0.35, 0.02)), 0.45,
                     0.0, "plastic", 2.0)
        # egg body tilted up, breast forward, head high
        sphere("CorpoAve", (0, 0, 0.78), (0.46, 0.36, 0.58), corpo_m)
        sphere("PeitoAve", (0.20, 0, 0.72), (0.34, 0.30, 0.46), barriga_m)
        sphere("CabecaAve", (0.28, 0, 1.42), (0.27, 0.25, 0.26), cabeca_m)
        sphere("BochechaAve", (0.42, 0, 1.34), (0.16, 0.20, 0.17), barriga_m)
        cone("Bico", (0.62, 0, 1.40), 0.11, 0.34, bico_m,
             (0, math.radians(96), 0))
        cone("BicoBaixo", (0.56, 0, 1.31), 0.075, 0.24, bico_m,
             (0, math.radians(102), 0))
        for i in range(3):  # crest feathers
            cone("CristaAve", (0.16 - i * 0.07, 0, 1.72 + (0.05 if i == 1 else 0)),
                 0.045, 0.30, EXTRA, (0, math.radians(-28 - i * 14), 0))
        for sy in (0.20, -0.20):
            sphere("OlhoAveBranco", (0.44, sy, 1.50), (0.055, 0.04, 0.055), BRANCO)
            sphere("OlhoAve", (0.48, sy * 1.05, 1.50), (0.032, 0.026, 0.032), ESCURA)
            # folded wing: flattened teardrop + feather grooves
            w = profile("AsaAve", [(0.28, 1.08), (-0.05, 1.14), (-0.42, 0.72),
                                   (-0.50, 0.42), (-0.12, 0.48), (0.24, 0.66)],
                        0.035, EXTRA, bevel=0.02, taper=0.9)
            w.location.y = sy * 1.72
            for i in range(3):
                tube("PenaAsa", (0.16 - i * 0.13, sy * 1.86, 0.98 - i * 0.10),
                     (-0.34 - i * 0.05, sy * 1.86, 0.52 - i * 0.03),
                     0.014, corpo_m)
        for i in range(5):  # tail feather fan
            a = math.radians(-32 + i * 16)
            f = flat_panel("PenaRabo", [(-0.30, -0.045), (-0.95, -0.075),
                                        (-1.02, 0.0), (-0.95, 0.075),
                                        (-0.30, 0.045)], 0.52, 0.022,
                           EXTRA if i % 2 else corpo_m, bevel=0.008)
            f.rotation_euler = (a, math.radians(-16), 0)
        for sy in (0.15, -0.15):  # thin legs + toes
            cyl("PernaAve", (0.05, sy, 0.16), 0.028, 0.34, bico_m)
            for i in range(3):
                tube("DedoAve", (0.05, sy, 0.025),
                     (0.24, sy + (i - 1) * 0.09, 0.015), 0.016, bico_m, r2=0.008)
            tube("DedoAveTras", (0.05, sy, 0.025), (-0.10, sy, 0.015),
                 0.014, bico_m, r2=0.008)
        padrao_flancos(-0.38, 0.34, 0.365, 0.45, 1.12)
        return
    # head size + coat colors measured from the photo
    hs = clamp(MED.get("cabeca", {}).get("w", 0.34) / 0.34, 0.75, 1.4)
    corpo_m = pmat("CorpoCor", "corpo", "fur", PRINCIPAL, 0.8)
    barriga_m = pmat("BarrigaCor", "barriga", "fur", SECUNDARIA, 0.8)
    cabeca_m = pmat("CabecaCor", "cabeca", "fur", corpo_m, 0.8)
    sphere("Corpo", (0, 0, 0.72), (0.62, 0.34, 0.34), corpo_m)
    sphere("Peito", (0.42, 0, 0.74), (0.34, 0.30, 0.32), corpo_m)
    sphere("PescocoAnimal", (0.58, 0, 0.92), (0.26, 0.24, 0.26), corpo_m)
    sphere("Barriga", (0.02, 0, 0.58), (0.52, 0.30, 0.26), barriga_m)
    # coat spots in secondary/extra colors on both flanks + back
    for (px, py, pz, ps, pm) in ((-0.25, 0.27, 0.82, 0.16, EXTRA),
                                 (0.18, -0.28, 0.78, 0.13, EXTRA),
                                 (-0.05, 0.26, 0.62, 0.11, SECUNDARIA),
                                 (0.30, 0.27, 0.90, 0.10, EXTRA),
                                 (-0.38, -0.25, 0.70, 0.12, SECUNDARIA)):
        sphere("Mancha", (px, py, pz), (ps, ps * 0.22, ps * 0.8), pm)
    sphere("Cabeca", (0.72, 0, 0.98), (0.30 * hs, 0.28 * hs, 0.28 * hs), cabeca_m)
    sphere("ManchaOlho", (0.84, 0.19, 1.08), (0.11, 0.07, 0.11), EXTRA)
    sphere("Focinho", (0.72 + 0.26 * hs, 0, 0.88), (0.16 * hs, 0.15 * hs, 0.13 * hs), barriga_m)
    sphere("Nariz", (1.12, 0, 0.92), (0.05, 0.06, 0.05), ESCURA)
    box("Boca", (1.08, 0, 0.80), (0.03, 0.07, 0.012), ESCURA, 0.005)
    sphere("Lingua", (1.06, 0, 0.75), (0.05, 0.035, 0.02), mat("Rosa", (0.75, 0.25, 0.35), 0.4))
    for sy in (0.13, -0.13):
        sphere("OlhoBranco", (0.93, sy, 1.06), (0.055, 0.05, 0.055), BRANCO)
        sphere("Olho", (0.97, sy, 1.06), (0.032, 0.032, 0.032), ESCURA)
        if SUB == "felino":
            ear = cone("Orelha", (0.62, sy * 1.2, 1.28), 0.095, 0.24, corpo_m,
                       (math.radians(14 if sy > 0 else -14), math.radians(-8), 0))
            scale_about(ear, (0.62, sy * 1.2, 1.28), (1.0, 0.55, 1.0))
            inner = cone("OrelhaInterna", (0.65, sy * 1.2, 1.26), 0.05, 0.15,
                         mat("RosaClaro", (0.85, 0.55, 0.6), 0.6),
                         (math.radians(14 if sy > 0 else -14), math.radians(-8), 0))
            scale_about(inner, (0.65, sy * 1.2, 1.26), (1.0, 0.4, 1.0))
        else:  # cao: floppy ears hanging beside the head
            sphere("OrelhaCaida", (0.60, sy * 1.85, 1.02),
                   (0.13, 0.055, 0.24), EXTRA)
            sphere("OrelhaCaidaPonta", (0.60, sy * 1.88, 0.82),
                   (0.11, 0.05, 0.10), EXTRA)
    if COLORS.get("collar", True):
        torus("Coleira", (0.50, 0, 0.94), 0.24, 0.035, COLEIRA, (0, math.radians(90), 0))
        sphere("Plaquinha", (0.52, 0, 0.68), (0.03, 0.05, 0.06), CROMO)
    for sx in (0.38, -0.38):
        for sy in (0.20, -0.20):
            sphere("Coxa", (sx - (0.03 if sx < 0 else 0.0), sy, 0.48),
                   (0.15, 0.11, 0.20), corpo_m)
            cyl("Perna", (sx, sy, 0.24), 0.085, 0.48, corpo_m, r2=0.06)
            sphere("Pata", (sx + 0.045, sy, 0.05), (0.115, 0.09, 0.05), barriga_m)
            for i in range(3):
                cone("Garra", (sx + 0.15, sy + (i - 1) * 0.045, 0.035), 0.014, 0.05,
                     BRANCO, (0, math.radians(100), 0))
    tube("Rabo", (-0.52, 0, 0.82), (-0.88, 0, 1.04), 0.062, corpo_m, r2=0.038)
    sphere("PontaRabo", (-0.90, 0, 1.05), (0.055, 0.055, 0.055), barriga_m)


    padrao_flancos(-0.52, 0.48, 0.345, 0.48, 0.98)
    if SUB == "felino":
        for sy in (0.16, -0.16):  # whiskers
            for dz in (-0.035, 0.0, 0.035):
                tube("Bigode", (1.02, sy * 0.55, 0.90 + dz),
                     (1.22, sy * 1.9, 0.88 + dz * 1.8), 0.005, BRANCO)
        # long tail curving up with a dark tip
        pts = [(-0.58, 0, 0.86), (-0.92, 0, 0.98), (-1.12, 0, 1.24),
               (-1.16, 0, 1.52)]
        for i in range(len(pts) - 1):
            tube("RaboFelino", pts[i], pts[i + 1], 0.045 - i * 0.007,
                 corpo_m, r2=0.038 - i * 0.007)
        sphere("PontaRaboFelino", pts[-1], (0.05, 0.05, 0.07), EXTRA)


def build_objeto():
    # generic object: stacked rounded forms following the image aspect
    # and region colors (top/middle/base), with panel details so it
    # reads as a designed object, not a plain ball
    aspect = COLORS.get("aspect", 1.0)
    if aspect > 1.15:      # wide: low rounded body + lid
        soft_box("Corpo", (0, 0, 0.52), (0.78, 0.52, 0.46), MEIO, power=0.62)
        soft_box("Tampa", (0, 0, 0.98), (0.62, 0.42, 0.16), TOPO, power=0.6)
        cyl("Base", (0, 0, 0.07), 0.52, 0.14, BASEC)
        torus("AnelBase", (0, 0, 0.15), 0.50, 0.028, DETALHE)
        for sx in (0.42, -0.42):
            sphere("PeObjeto", (sx, 0.30, 0.05), (0.09, 0.09, 0.05), ESCURA)
            sphere("PeObjeto", (sx, -0.30, 0.05), (0.09, 0.09, 0.05), ESCURA)
        front_y, front_z = -0.52, 0.55
    elif aspect < 0.75:    # tall: column with cap and collar
        soft_box("Corpo", (0, 0, 0.78), (0.42, 0.42, 0.72), MEIO, power=0.58)
        sphere("Topo", (0, 0, 1.52), (0.34, 0.34, 0.24), TOPO)
        torus("Colar", (0, 0, 1.34), 0.40, 0.045, DETALHE)
        cyl("Base", (0, 0, 0.08), 0.50, 0.16, BASEC)
        torus("AnelBase", (0, 0, 0.17), 0.48, 0.03, DETALHE)
        front_y, front_z = -0.43, 0.85
    else:                  # roundish: sphere body, cap, equator band
        sphere("Corpo", (0, 0, 0.66), (0.60, 0.57, 0.60), MEIO)
        sphere("Topo", (0, 0, 1.24), (0.38, 0.38, 0.26), TOPO)
        torus("FaixaMeio", (0, 0, 0.66), 0.585, 0.035, SECUNDARIA)
        cyl("Base", (0, 0, 0.07), 0.48, 0.14, BASEC)
        torus("AnelBase", (0, 0, 0.15), 0.46, 0.028, DETALHE)
        front_y, front_z = -0.57, 0.72
    # front panel: recessed plate, button, indicator lights, slot
    soft_box("PainelFrente", (0, front_y, front_z), (0.24, 0.045, 0.20),
             SECUNDARIA, power=0.6)
    cyl("BotaoFrente", (0, front_y - 0.045, front_z + 0.04), 0.085, 0.04,
        DETALHE, (math.radians(90), 0, 0))
    cyl("BotaoCentro", (0, front_y - 0.065, front_z + 0.04), 0.045, 0.03,
        EXTRA, (math.radians(90), 0, 0))
    for i, lm in enumerate((VERMELHO, AMBAR, mat("LuzVerdeObj", (0.05, 0.65, 0.12), 0.25))):
        sphere("LuzIndicadora", (-0.12 + i * 0.12, front_y - 0.04, front_z - 0.12),
               (0.032, 0.025, 0.032), lm)
    if PADRAO in ("listras_h", "dois_tons"):
        for i in range(3):
            torus("PadraoObjeto", (0, 0, front_z - 0.28 + i * 0.28),
                  0.60 if aspect <= 1.15 else 0.72, 0.022, PADRAO_M)
    elif PADRAO == "manchas":
        padrao_flancos(-0.45, 0.45, 0.54, 0.30, 1.05)
    for i in range(6):
        a = i * math.radians(60)
        cyl("ParafusoBase", (math.cos(a) * 0.40, math.sin(a) * 0.40, 0.145),
            0.02, 0.02, CROMO)

def build_moto():
    # Fidelity first (Edson, rodada 7): build THIS photo's motorcycle,
    # not a fixed mold. Subtype (street/naked, esportiva, trail, cross,
    # scooter; custom has its own builder), measured proportions
    # (wheel size/wheelbase, seat/bar heights, tank position/length),
    # per-piece sampled colors, wheel type, headlight shape, exhaust
    # height and graphic presence all drive the build. The Titan 160
    # reference is only the finish-quality bar: sculpted continuous
    # bodywork (loft_x), curved graphic ribbons, separated materials.
    style = SUB if SUB in ("esportiva", "trail", "cross", "scooter") \
        else "naked"
    L = 2.25
    H = clamp(L / MED.get("aspect", 1.62), 1.05, 1.52) if MED else 1.39
    X = lambda f: (f - 0.5) * L
    Z = lambda y: (1 - y) * H

    def _matte(m, rough, coat=0.15):
        try:
            b = m.node_tree.nodes["Principled BSDF"]
            b.inputs["Roughness"].default_value = rough
            if "Coat Weight" in b.inputs:
                b.inputs["Coat Weight"].default_value = coat
            if "Coat Roughness" in b.inputs:
                b.inputs["Coat Roughness"].default_value = 0.30
        except Exception:
            pass
        return m

    def _vivid(c):
        """Saturated sampled paint stays vivid (reference red is alive,
        not washed pink): lift the dominant channel, compress the
        minors. Grays/blacks/whites pass through untouched."""
        if not c:
            return None
        c = [float(v) for v in c[:3]]
        mx, mn = max(c), min(c)
        if mx - mn > 0.14 and mx > 0.09:
            target = min(0.90, mx * 1.42 + 0.05)
            f = target / mx
            c = [min(1.0, v * f * (1.0 if v == mx else 0.92)) for v in c]
        return tuple(c)

    def _paint(name, key, fallback):
        c = _vivid(PEC.get(key)) or fallback
        return _matte(mat(name, c, 0.30, 0.05, "paint", 2.0), 0.30, 0.55)

    tank_c = _vivid(PEC.get("tanque")) or _vivid(col("principal", (0.45, 0.01, 0.01)))
    tank_m = _paint("TanqueCor", "tanque", tank_c)
    caren_m = _paint("CarenagemCor", "carenagem", tank_c)
    fender_m = _paint("ParalamaCor", "paralama", tank_c)
    _seat_c = PEC.get("banco")
    if _seat_c and max(_seat_c) - min(_seat_c) > 0.18 and style != "scooter":
        seat_m = _matte(mat("BancoCor", tuple(v * 0.22 for v in _seat_c),
                            0.85, 0.0, "leather", 2.0), 0.85, 0.0)
    else:
        seat_m = _matte(pmat("BancoCor", "banco", "leather", ESCURA, 0.85),
                        0.85, 0.0)
    _tc = PEC.get("tampa")
    tampa_m = (_paint("TampaCor", "tampa", tuple(_tc))
               if _tc and max(_tc) - min(_tc) > 0.10 else None)
    _ec = PEC.get("escapamento")
    exhaust_m = (mat("EscapamentoCor", tuple(v * 0.85 for v in _ec),
                     0.34, 0.7, "metal", 2.0) if _ec else CROMO)
    engine_m = pmat("MotorCor", "motor", "metal",
                    mat("MotorPrata", (0.42, 0.44, 0.47), 0.36, 0.65,
                        "metal", 2.0), 0.36, 0.65)
    _hc = PEC.get("farol")
    head_m = (mat("FarolCor", tuple(min(0.95, v * 1.05) for v in _hc),
                  0.16, 0.1, "glass", 1.0) if _hc else BRANCO)
    # graphic paint: sampled light graphic, else sampled accent stripe
    # unlike the tank, else silver. Presence follows the photo when
    # the analysis measured it (old JSONs keep the street graphic).
    grafismo = DET.get("grafismo_presente", True)
    _gc = PEC.get("grafismo")
    _faixa = PEC.get("faixa")
    if _gc and sum(_gc) > 0.45:
        stripe_m = _matte(mat("GrafismoCor", tuple(v * 0.66 for v in _gc),
                              0.38, 0.5, "metal", 2.0), 0.38)
    elif _faixa and sum(_faixa) > 0.55:
        stripe_m = _matte(mat("FaixaCor", tuple(v * 0.60 for v in _faixa),
                              0.38, 0.45, "metal", 2.0), 0.38)
    elif _faixa and max(_faixa) - min(_faixa) > 0.14 and \
            abs(_faixa[0] - tank_c[0]) + abs(_faixa[2] - tank_c[2]) > 0.25:
        stripe_m = _paint("FaixaCor", "faixa", _vivid(_faixa))
    else:
        stripe_m = mat("FaixaPrata", (0.40, 0.42, 0.45), 0.38, 0.55,
                       "metal", 2.0)
    grip_m = _matte(pmat("GuidaoCor", "guidao", "rubber", ESCURA, 0.9),
                    0.9, 0.0)
    PRETO = _matte(mat("PretoFosco", (0.010, 0.010, 0.012), 0.76, 0.0,
                       "plastic", 2.0), 0.76, 0.08)
    if tampa_m is None:
        tampa_m = PRETO
    GRAFITE = _matte(mat("GrafiteMetal", (0.035, 0.037, 0.042), 0.52,
                         0.45, "metal", 2.0), 0.52, 0.1)
    PRATA = mat("PrataFosca", (0.52, 0.54, 0.57), 0.34, 0.65, "metal", 2.0)
    DISCO = mat("DiscoFreioMat", (0.46, 0.48, 0.50), 0.38, 0.65,
                "metal", 2.0)
    BORRACHA = _matte(mat("BorrachaMoto", (0.006, 0.006, 0.007), 0.95,
                          0.0, "rubber", 2.0), 0.95, 0.0)
    vinco_m = _matte(mat("VincoCor", tuple(v * 0.45 for v in tank_c),
                         0.4, 0.0, "paint", 2.0), 0.4, 0.3)

    # ---- measured proportions, clamped per subtype ----
    _wr_clamp = {"scooter": (0.225, 0.300), "cross": (0.330, 0.405),
                 "trail": (0.320, 0.400), "esportiva": (0.300, 0.365),
                 "naked": (0.315, 0.370)}[style]
    _wr_r_clamp = {"scooter": (0.215, 0.295), "cross": (0.310, 0.380),
                   "trail": (0.305, 0.370), "esportiva": (0.300, 0.365),
                   "naked": (0.315, 0.370)}[style]
    wr_f = clamp(MED.get("roda_dir", {}).get("diam_w", 0.30) * L / 2,
                 *_wr_clamp)
    wr_r = clamp(MED.get("roda_esq", {}).get("diam_w", 0.30) * L / 2,
                 *_wr_r_clamp)
    wx_f = clamp(X(MED.get("roda_dir", {}).get("cx", 0.85)), 0.66, 0.87)
    wx_r = clamp(X(MED.get("roda_esq", {}).get("cx", 0.15)), -0.87, -0.66)
    _seat_clamp = {"scooter": (0.72, 0.85), "cross": (0.90, 1.03),
                   "trail": (0.85, 0.99), "esportiva": (0.72, 0.86),
                   "naked": (0.76, 0.88)}[style]
    seat_z = clamp(Z(MED.get("banco_y", 0.42)), *_seat_clamp)
    _bar_clamp = {"scooter": (0.92, 1.06), "cross": (1.00, 1.14),
                  "trail": (0.98, 1.12), "esportiva": (0.84, 0.99),
                  "naked": (0.96, 1.09)}[style]
    bar_z = clamp(Z(MED.get("guidao_y", 0.24)), *_bar_clamp)
    if style == "esportiva":
        bar_z = min(bar_z, seat_z + 0.16)
    mirror_z = bar_z + 0.175
    tank = MED.get("tanque", {})
    tank_x = clamp(X(tank.get("cx", 0.60)), 0.06, 0.32)
    tank_sx = clamp(tank.get("w", 0.28) * L / 2, 0.22, 0.33)
    half_w = clamp((MED.get("largura_frontal_frac") or 0.32) * L / 2,
                   0.29, 0.38)
    liga = DET.get("roda_tipo", "liga") == "liga"
    if "roda_tipo" not in DET and style in ("trail", "cross"):
        liga = False
    sz = seat_z
    tx = tank_x
    tl = clamp(tank_sx / 0.34, 0.78, 0.98)  # tank length scale
    esc_alto = bool(DET.get("escapamento_alto",
                            style in ("trail", "cross")))
    if style == "scooter":
        esc_alto = False
    if style in ("trail", "cross") and \
            MED.get("escapamento", {}).get("cy", 0.5) < 0.80:
        esc_alto = True  # high muffler is the type's signature
    farol_redondo = DET.get("farol_forma") == "redondo"
    fx = clamp(wx_f - 0.175, 0.50, 0.72)
    fz = clamp(sz + 0.105, 0.80, 1.00)
    if style == "scooter":
        fz = clamp(bar_z - 0.06, 0.84, 1.02)
    eng_z = {"cross": 0.375, "trail": 0.355}.get(style, 0.315)
    bar_x = wx_f - {"scooter": 0.23, "cross": 0.35, "trail": 0.34,
                    "esportiva": 0.28}.get(style, 0.305)

    def flank_y(sections):
        """Half-width of a loft flank at (x, z), for graphic ribbons."""
        ring = [(0.025, 0.38), (0.13, 0.70), (0.32, 0.90), (0.50, 1.0),
                (0.68, 0.97), (0.90, 0.78), (1.0, 0.42)]
        def y_at(x, z):
            secs = sections
            if x <= secs[0][0]:
                _, zt, zb, hw = secs[0]
            elif x >= secs[-1][0]:
                _, zt, zb, hw = secs[-1]
            else:
                for a, b in zip(secs, secs[1:]):
                    if a[0] <= x <= b[0]:
                        t = (x - a[0]) / max(b[0] - a[0], 1e-6)
                        zt = a[1] + (b[1] - a[1]) * t
                        zb = a[2] + (b[2] - a[2]) * t
                        hw = a[3] + (b[3] - a[3]) * t
                        break
            zf = clamp((z - zb) / max(zt - zb, 1e-6), 0.0, 1.0)
            f = ring[-1][1]
            for (z0, f0), (z1, f1) in zip(ring, ring[1:]):
                if z0 <= zf <= z1:
                    f = f0 + (f1 - f0) * (zf - z0) / max(z1 - z0, 1e-6)
                    break
            return hw * f
        return y_at

    # ---- wheels: size/type/tire from the photo + subtype ----
    _aro_c = PEC.get("aro")
    # sampled light rim only trusted for spoked wheels or colored rims
    # (on mag wheels the light sample is usually disc/background)
    aro_m = (mat("AroCor", tuple(v * 0.8 for v in _aro_c), 0.36, 0.6,
                 "metal", 2.0)
             if _aro_c and (sum(_aro_c) > 0.45 and not liga
                            or max(_aro_c) - min(_aro_c) > 0.18)
             else (PRETO if liga else PRATA))
    knobs = {"cross": (24, 0.020, 0.024), "trail": (28, 0.011, 0.016),
             "scooter": (0, 0, 0), "esportiva": (0, 0, 0),
             "naked": (40, 0.0016, 0.006)}[style]
    for sx, wr, front in ((wx_f, wr_f, True), (wx_r, wr_r, False)):
        minor = {"scooter": 0.052, "cross": 0.040, "trail": 0.042,
                 "esportiva": 0.048}.get(style, 0.037 if front else 0.043)
        torus("Pneu", (sx, 0, wr), wr - minor, minor, BORRACHA,
              (math.radians(90), 0, 0))
        if knobs[0]:
            tread_blocks(sx, wr, wr - 0.003, minor * 1.5, BORRACHA,
                         count=knobs[0], depth=knobs[1], block=knobs[2])
        else:  # street/sport/scooter tire: smooth with fine grooves
            for gy in (-minor * 0.45, minor * 0.45):
                torus("SulcoPneu", (sx, gy, wr), wr - 0.004, 0.0035,
                      PRETO, (math.radians(90), 0, 0))
        torus("AroMoto", (sx, 0, wr), wr * 0.80, 0.015, aro_m,
              (math.radians(90), 0, 0))
        cyl("CuboMoto", (sx, 0, wr), 0.042, 0.085, GRAFITE,
            (math.radians(90), 0, 0))
        cyl("EixoRoda", (sx, 0, wr), 0.016, 0.17, PRATA,
            (math.radians(90), 0, 0))
        if liga:
            for i in range(5):
                for da in (-0.145, 0.145):
                    a = i * math.radians(72) + 0.5 + da
                    box("RaioLiga",
                        (sx + math.cos(a) * wr * 0.43, 0,
                         wr + math.sin(a) * wr * 0.43),
                        (wr * 0.38, 0.015, 0.019), aro_m, 0.007,
                        rot=(0, -a, 0))
        else:
            for i in range(16):
                a = i * math.radians(22.5)
                cyl("RaioMoto",
                    (sx + math.cos(a) * wr * 0.40, 0,
                     wr + math.sin(a) * wr * 0.40),
                    0.006, wr * 0.78, aro_m, (0, math.radians(90) - a, 0))
        if front:  # drilled disc + caliper on the visible side
            brake_disc(sx, -0.052, wr, wr * 0.42, GRAFITE, disc_mat=DISCO)
    # fenders: hugger (street/sport/scooter) vs high beak (trail/cross)
    if style in ("trail", "cross"):
        if style == "cross":
            arc_panel("ParalamaAlto", (wx_f, 0, wr_f), wr_f + 0.105,
                      0.105, 0.014, 28, 138, fender_m)
        if style == "trail":
            facet_profile("BicoTrail", [
                (wx_f - 0.26, wr_f + 0.32), (wx_f + 0.06, wr_f + 0.35),
                (wx_f + 0.30, wr_f + 0.25), (wx_f + 0.08, wr_f + 0.20),
                (wx_f - 0.18, wr_f + 0.21)], 0.046, fender_m, bevel=0.010,
                taper=0.78)
    else:
        arc_panel("Paralama", (wx_f, 0, wr_f), wr_f + 0.018,
                  0.105 if style == "scooter" else 0.092, 0.013,
                  18, 150, fender_m)
    arc_panel("ParalamaTras", (wx_r, 0, wr_r), wr_r + 0.020, 0.085, 0.012,
              55, 165, PRETO)

    # ---- frame visible in the gaps ----
    if style != "scooter":
        tube("QuadroEspinha", (bar_x + 0.05, 0, bar_z - 0.09),
             (-0.18, 0, sz - 0.03), 0.030, PRETO)
        tube("QuadroDescida", (bar_x + 0.05, 0, bar_z - 0.10),
             (0.26, 0, eng_z + 0.10), 0.028, PRETO)
        tube("QuadroBerco", (0.26, 0, eng_z + 0.10), (0.10, 0, eng_z - 0.13),
             0.024, PRETO)
        tube("QuadroBerco2", (0.10, 0, eng_z - 0.13), (-0.16, 0, eng_z - 0.10),
             0.024, PRETO)
        for sy in (0.085, -0.085):
            tube("QuadroBanco", (-0.06, sy, sz - 0.05),
                 (wx_r + 0.06, sy, sz - 0.07), 0.020, PRETO)
            tube("QuadroSub", (-0.10, sy, eng_z + 0.03),
                 (wx_r + 0.10, sy, sz - 0.08), 0.018, PRETO)

    # ---- engine: big silver crankcase + inclined finned cylinder ----
    if style != "scooter":
        soft_box("Motor", (0.0, 0, eng_z), (0.240, 0.150, 0.165), engine_m)
        soft_box("MotorBaixo", (0.02, 0, eng_z - 0.125),
                 (0.205, 0.128, 0.055), GRAFITE)
        cyl_a = (0.085, 0, eng_z + 0.11)
        cyl_b = (0.215, 0, eng_z + 0.325)
        tube("Cilindro", cyl_a, cyl_b, 0.076, GRAFITE)
        _lean = math.atan2(cyl_b[0] - cyl_a[0], cyl_b[2] - cyl_a[2])
        for i in range(8):  # silver fins, visible under the shroud
            t = i / 7
            box("AletaCilindro",
                (cyl_a[0] + (cyl_b[0] - cyl_a[0]) * t, 0,
                 cyl_a[2] + (cyl_b[2] - cyl_a[2]) * t),
                (0.128, 0.112, 0.011), engine_m, 0.006, rot=(0, -_lean, 0))
        box("Cabecote", (0.238, 0, eng_z + 0.352), (0.112, 0.100, 0.050),
            engine_m, 0.016, rot=(0, -_lean, 0))
        box("TampaValvulas", (0.250, 0, eng_z + 0.392),
            (0.090, 0.084, 0.027), PRATA, 0.012, rot=(0, -_lean, 0))
        for sy in (0.158, -0.158):  # big round covers + centre + bolts
            cyl("TampaMotor", (-0.01, sy, eng_z), 0.128, 0.032, engine_m,
                (math.radians(90), 0, 0))
            cyl("TampaMotorCentro", (-0.01, sy * 1.06, eng_z + 0.005),
                0.056, 0.022, GRAFITE, (math.radians(90), 0, 0))
            for i in range(6):
                a = i * math.radians(60) + 0.3
                cyl("ParafusoTampa",
                    (-0.01 + math.cos(a) * 0.108, sy * 1.05,
                     eng_z + 0.005 + math.sin(a) * 0.108),
                    0.011, 0.015, GRAFITE, (math.radians(90), 0, 0))
        if style in ("trail", "cross"):  # skid plate under the engine
            facet_profile("ProtetorCarter", [
                (0.30, eng_z - 0.10), (0.24, eng_z - 0.20),
                (-0.22, eng_z - 0.20), (-0.28, eng_z - 0.08)],
                0.125, PRATA, bevel=0.012, taper=0.85)

    # ---- bodywork per subtype ----
    if style == "scooter":
        # leg shield (curved, painted), dark inner shield, floorboard,
        # enclosed rear body covering the engine, long stepped seat
        shx = wx_f - 0.24
        profile("EscudoScooter", [
            (shx + 0.16, 0.30), (shx + 0.24, 0.55), (shx + 0.21, 0.84),
            (shx + 0.08, bar_z - 0.02), (shx - 0.06, bar_z - 0.05),
            (shx - 0.02, 0.60), (shx - 0.04, 0.32)], 0.135, caren_m,
            bevel=0.030, taper=0.80)
        p = profile("EscudoInterno", [
            (shx + 0.02, 0.36), (shx + 0.06, 0.62), (shx + 0.02, 0.88),
            (shx - 0.08, 0.86), (shx - 0.08, 0.40)], 0.118, PRETO,
            bevel=0.020, taper=0.85)
        box("Assoalho", (shx - 0.24, 0, 0.305), (0.27, 0.150, 0.028),
            PRETO, 0.012)
        for sgn in (1, -1):
            sk = facet_profile("SaiaAssoalho", [
                (shx + 0.02, 0.34), (shx - 0.42, 0.34),
                (shx - 0.48, 0.26), (shx - 0.02, 0.24)], 0.014, caren_m,
                bevel=0.008, taper=0.92)
            sk.location.y = 0.148 * sgn
        rear_secs = [(wx_r - 0.04, sz + 0.01, 0.36, 0.075),
                     (-0.55, sz + 0.045, 0.285, 0.140),
                     (-0.18, sz + 0.035, 0.295, 0.148),
                     (0.10, sz - 0.04, 0.335, 0.105),
                     (0.22, sz - 0.16, 0.36, 0.060)]
        loft_x("CorpoTrasScooter", rear_secs, caren_m, bevel=0.016)
        if grafismo:
            for sgn in (1, -1):
                flank_ribbon("GrafismoScooter", [
                    (-0.62, sz - 0.10, 0.016), (-0.40, sz - 0.055, 0.045),
                    (-0.12, sz - 0.045, 0.045), (0.08, sz - 0.11, 0.016)],
                    flank_y(rear_secs), stripe_m, sgn)
        # CVT case + swingarm cover on the visible side, rear shock
        soft_box("CapaCVT", (-0.28, -0.135, 0.33), (0.30, 0.045, 0.095),
                 engine_m)
        cyl("CapaCVTCentro", (-0.52, -0.175, 0.33), 0.062, 0.030, GRAFITE,
            (math.radians(90), 0, 0))
        tube("AmortecedorScooter", (wx_r + 0.10, -0.10, wr_r + 0.05),
             (-0.52, -0.11, sz - 0.06), 0.026, GRAFITE)
        helix("MolaScooter", (wx_r + 0.13, -0.10, wr_r + 0.10),
              (-0.54, -0.11, sz - 0.11), 0.038, 0.009, 6, PRETO)
    elif style == "esportiva":
        # tank loft + full fairing loft flowing to the belly pan
        tank_secs = [(tx - 0.30 * tl, sz + 0.03, sz - 0.10, 0.070),
                     (tx - 0.20 * tl, sz + 0.125, sz - 0.16, 0.128),
                     (tx - 0.02 * tl, sz + 0.160, sz - 0.20, 0.142),
                     (tx + 0.16 * tl, sz + 0.145, sz - 0.24, 0.138),
                     (tx + 0.30 * tl, sz + 0.095, sz - 0.28, 0.118),
                     (tx + 0.40 * tl, sz + 0.02, sz - 0.30, 0.088)]
        loft_x("Tanque", tank_secs, tank_m, bevel=0.014)
        fair_secs = [(tx - 0.28, sz - 0.02, 0.30, 0.125),
                     (tx + 0.02, sz + 0.03, 0.185, 0.158),
                     (tx + 0.30, sz - 0.01, 0.165, 0.152),
                     (fx - 0.04, fz - 0.02, 0.20, 0.138),
                     (fx + 0.09, fz - 0.05, 0.33, 0.102)]
        loft_x("CarenagemIntegral", fair_secs, caren_m, bevel=0.014)
        if grafismo:
            for sgn in (1, -1):
                flank_ribbon("GrafismoEsportiva", [
                    (fx + 0.02, fz - 0.20, 0.024), (tx + 0.28, sz - 0.22, 0.092),
                    (tx + 0.02, sz - 0.13, 0.088), (tx - 0.20, sz - 0.10, 0.022)],
                    flank_y(fair_secs), stripe_m, sgn)
                flank_ribbon("GrafismoTanqueEsp", [
                    (tx + 0.26, sz + 0.045, 0.016), (tx + 0.08, sz - 0.03, 0.042),
                    (tx - 0.12, sz - 0.06, 0.016)],
                    flank_y(tank_secs), stripe_m, sgn)
        facet_profile("Quilha", [(0.42, 0.15), (-0.26, 0.13),
                       (-0.38, 0.30), (0.26, 0.32)], 0.130, PRETO,
                      bevel=0.018, taper=0.82)
        cyl("TampaTanque", (tx + 0.05, 0, sz + 0.152), 0.034, 0.018, GRAFITE)
    elif style in ("trail", "cross"):
        # slim high tank flowing into pointed shrouds; cross is more
        # minimal, trail fuller with a taller screen (front section)
        full = 1.0 if style == "trail" else 0.82
        tank_secs = [(tx - 0.32 * tl, sz + 0.015, sz - 0.09, 0.062),
                     (tx - 0.22 * tl, sz + 0.105, sz - 0.17, 0.118 * full),
                     (tx - 0.04 * tl, sz + 0.140, sz - 0.24, 0.132 * full),
                     (tx + 0.14 * tl, sz + 0.125, sz - 0.32, 0.126 * full),
                     (tx + 0.28 * tl, sz + 0.060, sz - 0.40, 0.104 * full),
                     (tx + 0.40 * tl, sz - 0.06, sz - 0.44, 0.072 * full),
                     (tx + 0.48 * tl, sz - 0.24, sz - 0.40, 0.034)]
        loft_x("TanqueCarenagem", tank_secs, caren_m, bevel=0.013)
        if grafismo:
            for sgn in (1, -1):
                flank_ribbon("GrafismoTrail", [
                    (tx + 0.42, sz - 0.34, 0.018), (tx + 0.24, sz - 0.24, 0.058),
                    (tx + 0.04, sz - 0.13, 0.052), (tx - 0.16, sz - 0.09, 0.016)],
                    flank_y(tank_secs), stripe_m, sgn)
        # black underbody / airbox mass under seat and tank
        loft_x("CorpoCentral", [
            (wx_r + 0.16, sz - 0.03, sz - 0.30, 0.082),
            (-0.36, sz - 0.02, eng_z + 0.06, 0.102),
            (-0.08, sz - 0.04, eng_z + 0.04, 0.108),
            (tx - 0.04, sz - 0.08, eng_z + 0.10, 0.100)], PRETO,
            bevel=0.014)
        cyl("TampaTanque", (tx + 0.04, 0, sz + 0.132), 0.032, 0.018, GRAFITE)
        if style == "cross":  # white side number plates
            for sgn in (1, -1):
                np_ = facet_profile("PlacaLateral", [
                    (-0.34, sz - 0.04), (-0.62, sz - 0.02),
                    (wx_r + 0.02, sz - 0.10), (-0.52, sz - 0.26),
                    (-0.36, sz - 0.22)], 0.012, BRANCO, bevel=0.008,
                    taper=0.94)
                np_.location.y = 0.104 * sgn
    else:  # street / naked: ONE sculpted mass, tank -> shroud
        tank_secs = [(tx - 0.34 * tl, sz + 0.030, sz - 0.070, 0.058),
                     (tx - 0.27 * tl, sz + 0.118, sz - 0.135, 0.124),
                     (tx - 0.13 * tl, sz + 0.155, sz - 0.195, 0.140),
                     (tx + 0.02 * tl, sz + 0.166, sz - 0.240, 0.152),
                     (tx + 0.16 * tl, sz + 0.150, sz - 0.300, 0.148),
                     (tx + 0.28 * tl, sz + 0.112, sz - 0.360, 0.130),
                     (tx + 0.37 * tl, sz + 0.050, sz - 0.385, 0.102),
                     (tx + 0.445 * tl, sz - 0.045, sz - 0.380, 0.068),
                     (tx + 0.50 * tl, sz - 0.185, sz - 0.305, 0.028)]
        loft_x("TanqueCarenagem", tank_secs, tank_m, bevel=0.013)
        fy = flank_y(tank_secs)
        for sgn in (1, -1):
            # character crease (vinco) along the waist of the loft
            flank_ribbon("VincoTanque", [
                (tx - 0.24, sz - 0.045, 0.011), (tx - 0.05, sz - 0.085, 0.011),
                (tx + 0.16, sz - 0.135, 0.011), (tx + 0.34, sz - 0.205, 0.010),
                (tx + 0.42, sz - 0.245, 0.008)], fy, vinco_m, sgn,
                thick=0.006)
            # integrated knee pad on the rear lower flank
            flank_ribbon("Joelheira", [
                (tx - 0.26, sz - 0.115, 0.020), (tx - 0.14, sz - 0.150, 0.078),
                (tx - 0.01, sz - 0.175, 0.072), (tx + 0.08, sz - 0.195, 0.018)],
                fy, PRETO, sgn, thick=0.007)
            if grafismo:
                # curved spark/Y graphic following the body form
                flank_ribbon("GrafismoPrincipal", [
                    (tx + 0.425, sz - 0.305, 0.016), (tx + 0.355, sz - 0.245, 0.052),
                    (tx + 0.270, sz - 0.182, 0.064), (tx + 0.175, sz - 0.112, 0.058),
                    (tx + 0.105, sz - 0.058, 0.044)], fy, stripe_m, sgn)
                flank_ribbon("GrafismoRamoTras", [
                    (tx + 0.105, sz - 0.058, 0.044), (tx - 0.01, sz - 0.072, 0.040),
                    (tx - 0.13, sz - 0.105, 0.034), (tx - 0.235, sz - 0.132, 0.012)],
                    fy, stripe_m, sgn)
                flank_ribbon("GrafismoRamoCima", [
                    (tx + 0.105, sz - 0.058, 0.040), (tx + 0.175, sz + 0.012, 0.038),
                    (tx + 0.240, sz + 0.072, 0.013)], fy, stripe_m, sgn)
        cyl("TampaTanque", (tx + 0.06, 0, sz + 0.158), 0.034, 0.018, GRAFITE)
        torus("AnelTampaTanque", (tx + 0.06, 0, sz + 0.152), 0.050, 0.008,
              PRETO)
        # sculpted black underbody (not a slab) + side cover
        loft_x("CorpoCentral", [
            (wx_r + 0.18, sz - 0.035, sz - 0.28, 0.080),
            (-0.38, sz - 0.020, 0.425, 0.104),
            (-0.10, sz - 0.030, 0.405, 0.110),
            (tx - 0.02, sz - 0.070, 0.445, 0.104),
            (tx + 0.20, sz - 0.140, 0.485, 0.086)], PRETO, bevel=0.014)
        for sgn in (1, -1):
            c = profile("TampaLateral", [
                (tx - 0.20, sz - 0.105), (-0.30, sz - 0.095),
                (-0.375, sz - 0.185), (-0.315, sz - 0.295),
                (tx - 0.24, sz - 0.270), (tx - 0.21, sz - 0.180)],
                0.015, tampa_m, bevel=0.010, taper=0.92)
            c.location.y = 0.110 * sgn
            v = facet_profile("RespiroLateral", [
                (-0.265, sz - 0.145), (-0.345, sz - 0.180),
                (-0.330, sz - 0.212), (-0.250, sz - 0.178)],
                0.006, GRAFITE, bevel=0.003, taper=0.96)
            v.location.y = 0.126 * sgn

    # ---- seat + tail per subtype ----
    if style == "esportiva":
        loft_x("Assento", [
            (tx - 0.24, sz + 0.045, sz - 0.035, 0.085),
            (-0.28, sz + 0.055, sz - 0.040, 0.102),
            (-0.42, sz + 0.085, sz - 0.030, 0.100)], seat_m, bevel=0.014)
        loft_x("RabetaEsportiva", [
            (-0.40, sz + 0.095, sz - 0.040, 0.105),
            (-0.62, sz + 0.150, sz - 0.020, 0.092),
            (wx_r - 0.02, sz + 0.145, sz + 0.010, 0.058),
            (wx_r - 0.12, sz + 0.085, sz + 0.030, 0.026)], caren_m,
            bevel=0.014)
    elif style in ("trail", "cross"):
        # long flat seat running up to the tank, narrow tail
        loft_x("Assento", [
            (tx - 0.26, sz + 0.045, sz - 0.045, 0.082),
            (-0.20, sz + 0.055, sz - 0.050, 0.100),
            (-0.48, sz + 0.070, sz - 0.040, 0.098),
            (wx_r + 0.04, sz + 0.075, sz - 0.020, 0.080),
            (wx_r - 0.05, sz + 0.045, sz - 0.005, 0.048)], seat_m,
            bevel=0.014)
        facet_profile("Rabeta", [
            (wx_r + 0.16, sz - 0.01), (wx_r - 0.06, sz + 0.02),
            (wx_r - 0.16, sz - 0.07), (wx_r - 0.02, sz - 0.13),
            (wx_r + 0.14, sz - 0.10)], 0.070, caren_m, bevel=0.012,
            taper=0.80)
        if style == "trail" and DET.get("bau"):
            box("Bau", (wx_r - 0.08, 0, sz + 0.20), (0.23, 0.19, 0.17),
                PRETO, 0.05)
    elif style == "scooter":
        loft_x("Assento", [
            (0.16, sz + 0.055, sz - 0.030, 0.095),
            (-0.12, sz + 0.070, sz - 0.040, 0.128),
            (-0.38, sz + 0.085, sz - 0.035, 0.132),
            (-0.44, sz + 0.135, sz - 0.020, 0.126),
            (-0.66, sz + 0.140, sz - 0.010, 0.112),
            (wx_r - 0.02, sz + 0.095, sz + 0.010, 0.070)], seat_m,
            bevel=0.016)
        poly_tube("AlcaGarupa", [(-0.58, -0.10, sz + 0.06),
                                 (wx_r - 0.06, -0.09, sz + 0.10),
                                 (wx_r - 0.08, 0, sz + 0.11),
                                 (wx_r - 0.06, 0.09, sz + 0.10),
                                 (-0.58, 0.10, sz + 0.06)], 0.016, GRAFITE)
    else:  # street: stepped seat with marked step + full tail panel
        loft_x("Assento", [
            (tx - 0.22, sz + 0.048, sz - 0.038, 0.086),
            (-0.16, sz + 0.058, sz - 0.045, 0.108),
            (-0.325, sz + 0.066, sz - 0.045, 0.112),
            (-0.385, sz + 0.128, sz - 0.032, 0.110),
            (-0.57, sz + 0.138, sz - 0.018, 0.104),
            (wx_r + 0.03, sz + 0.118, sz - 0.008, 0.086),
            (wx_r - 0.055, sz + 0.078, sz + 0.006, 0.052)], seat_m,
            bevel=0.015)
        for sgn in (1, -1):
            tp = profile("PainelRabeta", [
                (-0.375, sz + 0.015), (-0.60, sz + 0.035),
                (wx_r - 0.03, sz + 0.025), (wx_r - 0.105, sz - 0.045),
                (-0.56, sz - 0.090), (-0.40, sz - 0.055)],
                0.016, stripe_m if grafismo else tampa_m, bevel=0.012,
                taper=0.92)
            tp.location.y = 0.100 * sgn
            poly_tube("CosturaBanco",
                      [(tx - 0.24, 0.092 * sgn, sz + 0.048),
                       (-0.30, 0.100 * sgn, sz + 0.058),
                       (-0.40, 0.098 * sgn, sz + 0.112),
                       (wx_r + 0.02, 0.082 * sgn, sz + 0.104)],
                      0.005, GRAFITE)
        facet_profile("Rabeta", [
            (wx_r + 0.10, sz - 0.010), (wx_r - 0.075, sz + 0.020),
            (wx_r - 0.145, sz - 0.060), (wx_r - 0.020, sz - 0.115),
            (wx_r + 0.09, sz - 0.095)], 0.082, PRETO, bevel=0.012,
            taper=0.80)
    if style != "cross":
        box("LanternaMoto", (wx_r - 0.125, 0, sz - 0.030),
            (0.026, 0.062, 0.040), VERMELHO, 0.010)
        tube("SuportePlaca", (wx_r - 0.08, 0, sz - 0.085),
             (wx_r - 0.20, 0, sz - 0.20), 0.019, PRETO, r2=0.025)
        box("PlacaMoto", (wx_r - 0.21, 0, sz - 0.25), (0.011, 0.085, 0.066),
            BRANCO, 0.006, rot=(0, math.radians(14), 0))
        if DET.get("bau") and style == "naked":
            box("Bau", (wx_r - 0.10, 0, sz + 0.22), (0.24, 0.20, 0.18),
                PRETO, 0.05)
            box("BauTampa", (wx_r - 0.10, 0, sz + 0.42), (0.25, 0.21, 0.04),
                GRAFITE, 0.02)

    # ---- front: fork, clamps, bar, mirrors, mask/screen ----
    for sy in (0.065, -0.065):
        top = (bar_x + 0.015, sy, bar_z - 0.035)
        mid = (wx_f + (top[0] - wx_f) * 0.44, sy,
               wr_f + (top[2] - wr_f) * 0.44)
        tube("BengalaBaixo", (wx_f, sy, wr_f), mid, 0.031, PRETO, r2=0.027)
        tube("BengalaCromo", mid, top, 0.020, PRATA)
        cyl("RetentorBengala", mid, 0.030, 0.035, GRAFITE,
            (0, math.atan2(top[0] - wx_f, top[2] - wr_f), 0))
        if style in ("trail", "cross"):  # fork guards
            g1 = (wx_f + (top[0] - wx_f) * 0.10, sy * 1.25,
                  wr_f + (top[2] - wr_f) * 0.10)
            g2 = (wx_f + (top[0] - wx_f) * 0.52, sy * 1.25,
                  wr_f + (top[2] - wr_f) * 0.52)
            tube("ProtetorBengala", g1, g2, 0.040, caren_m, r2=0.034)
        if style != "scooter":  # twin rear shocks with coil springs
            p1 = (wx_r + 0.115, sy * 1.85, wr_r + 0.045)
            p2 = (-0.505, sy * 1.95, sz - 0.055)
            if style in ("trail", "cross", "esportiva"):
                p1 = (wx_r + 0.16, sy * 1.55, wr_r + 0.10)
                p2 = (-0.30, sy * 1.35, sz - 0.10)
            tube("Amortecedor", p1, p2, 0.024, GRAFITE)
            helix("MolaAmortecedor",
                  (p1[0] + (p2[0] - p1[0]) * 0.14, p1[1],
                   p1[2] + (p2[2] - p1[2]) * 0.14),
                  (p1[0] + (p2[0] - p1[0]) * 0.86, p1[1],
                   p1[2] + (p2[2] - p1[2]) * 0.86),
                  0.037, 0.0085, 7, PRETO)
            joint("OlhalAmortecedor", p1, 0.028, PRETO)
            joint("OlhalAmortecedor", p2, 0.028, PRETO)
    box("MesaInferior", (bar_x + 0.055, 0, bar_z - 0.185),
        (0.045, 0.105, 0.028), GRAFITE, 0.010)
    box("MesaSuperior", (bar_x + 0.015, 0, bar_z - 0.035),
        (0.042, 0.100, 0.026), GRAFITE, 0.010)
    tube("ColunaDirecao", (bar_x + 0.055, 0, bar_z - 0.20),
         (bar_x + 0.015, 0, bar_z - 0.02), 0.026, GRAFITE)
    grip_y = half_w - 0.015
    if style == "esportiva":  # clip-ons: low, forward, narrow
        poly_tube("Guidao", [(bar_x + 0.06, -grip_y * 0.82, bar_z - 0.01),
                             (bar_x + 0.02, -0.13, bar_z + 0.01),
                             (bar_x, 0, bar_z + 0.02),
                             (bar_x + 0.02, 0.13, bar_z + 0.01),
                             (bar_x + 0.06, grip_y * 0.82, bar_z - 0.01)],
                  0.015, GRAFITE)
    else:  # handlebar bent back toward the rider
        poly_tube("Guidao", [(bar_x - 0.075, -grip_y, bar_z + 0.018),
                             (bar_x - 0.020, -0.170, bar_z + 0.028),
                             (bar_x, 0, bar_z + 0.012),
                             (bar_x - 0.020, 0.170, bar_z + 0.028),
                             (bar_x - 0.075, grip_y, bar_z + 0.018)],
                  0.016, GRAFITE)
    box("Painel", (bar_x + 0.030, 0, bar_z + 0.022), (0.034, 0.066, 0.024),
        PRETO, 0.012, rot=(0, math.radians(-18), 0))
    box("PainelTela", (bar_x + 0.015, 0, bar_z + 0.040),
        (0.022, 0.054, 0.009), VIDRO, 0.005, rot=(0, math.radians(-18), 0))
    for sgn in (1, -1):
        gy = grip_y * sgn
        if style == "esportiva":
            cyl("Manopla", (bar_x + 0.055, gy * 0.82 - 0.04 * sgn,
                            bar_z - 0.01), 0.024, 0.105, grip_m,
                (math.radians(90), 0, 0))
        else:
            cyl("Manopla", (bar_x - 0.075, gy - 0.045 * sgn, bar_z + 0.018),
                0.026, 0.115, grip_m, (math.radians(90), 0, 0))
            box("Manicoto", (bar_x - 0.045, (grip_y - 0.115) * sgn,
                             bar_z + 0.022), (0.032, 0.034, 0.034), PRETO,
                0.009)
        poly_tube("Manete", [(bar_x - 0.020, (grip_y - 0.115) * sgn,
                              bar_z + 0.015),
                             (bar_x + 0.075, (grip_y - 0.085) * sgn,
                              bar_z - 0.005),
                             (bar_x + 0.135, (grip_y - 0.070) * sgn,
                              bar_z - 0.038)], 0.008, PRATA)
        poly_tube("CaboGuidao",
                  [(bar_x - 0.03, 0.14 * sgn, bar_z),
                   (bar_x + 0.06, 0.10 * sgn, bar_z - 0.24),
                   (0.20, 0.06 * sgn, eng_z + 0.22)], 0.006, PRETO)
        if style in ("trail", "cross"):  # hand guards
            hg = facet_profile("ProtetorMao", [
                (bar_x - 0.09, bar_z + 0.055), (bar_x + 0.10, bar_z + 0.045),
                (bar_x + 0.13, bar_z - 0.03), (bar_x - 0.04, bar_z - 0.045)],
                0.012, caren_m, bevel=0.008, taper=0.92)
            hg.location.y = (grip_y - 0.02) * sgn
        if style != "cross":  # angular oval mirrors on bent stalks
            poly_tube("HasteRetrovisor",
                      [(bar_x - 0.03, 0.185 * sgn, bar_z + 0.025),
                       (bar_x - 0.055, 0.235 * sgn, bar_z + 0.110),
                       (bar_x - 0.045, 0.255 * sgn, mirror_z - 0.045)],
                      0.009, PRETO)
            mir = facet_profile("RetrovisorMoto", [
                (bar_x - 0.075, mirror_z - 0.030),
                (bar_x - 0.055, mirror_z + 0.038),
                (bar_x - 0.018, mirror_z + 0.048),
                (bar_x - 0.008, mirror_z - 0.012),
                (bar_x - 0.038, mirror_z - 0.046)], 0.052, PRETO,
                bevel=0.010, taper=0.86)
            mir.location.y = 0.258 * sgn
            mg = facet_profile("RetrovisorVidroMoto", [
                (bar_x - 0.080, mirror_z - 0.024),
                (bar_x - 0.062, mirror_z + 0.032),
                (bar_x - 0.030, mirror_z + 0.040),
                (bar_x - 0.022, mirror_z - 0.010),
                (bar_x - 0.044, mirror_z - 0.038)], 0.044, VIDRO,
                bevel=0.008, taper=0.88)
            mg.location.y = 0.258 * sgn
    box("ReservatorioFreio", (bar_x - 0.015, -(grip_y - 0.150),
                              bar_z + 0.055), (0.036, 0.040, 0.030), PRETO,
        0.009)

    # headlight mask / screen / number plate per subtype
    if style == "cross":
        plate = facet_profile("PlacaFrontal", [
            (fx + 0.02, fz + 0.17), (fx - 0.10, fz + 0.15),
            (fx - 0.12, fz - 0.10), (fx - 0.02, fz - 0.16),
            (fx + 0.05, fz - 0.06)], 0.085, BRANCO, bevel=0.012,
            taper=0.86)
        soft_box("FarolMoto", (fx + 0.045, 0, fz - 0.02),
                 (0.030, 0.055, 0.060), head_m,
                 rot=(0, math.radians(-12), 0))
    elif style == "scooter":
        # handlebar cowl in body color + light, small screen if tall
        loft_x("CarenagemGuidao", [
            (bar_x - 0.09, bar_z + 0.075, bar_z - 0.055, 0.062),
            (bar_x + 0.03, bar_z + 0.095, bar_z - 0.075, 0.082),
            (bar_x + 0.13, bar_z + 0.045, bar_z - 0.085, 0.066)],
            caren_m, bevel=0.014)
        if farol_redondo:
            sphere("FarolMoto", (bar_x + 0.145, 0, bar_z + 0.005),
                   (0.040, 0.068, 0.068), head_m)
            torus("AroFarol", (bar_x + 0.165, 0, bar_z + 0.005), 0.066,
                  0.012, PRATA, (0, math.radians(90), 0))
        else:
            soft_box("FarolMoto", (bar_x + 0.150, 0, bar_z - 0.005),
                     (0.034, 0.072, 0.062), head_m,
                     rot=(0, math.radians(-14), 0))
    elif style == "esportiva":
        # tinted bubble screen + twin angled lenses in the fairing
        facet_profile("Bolha", [(fx - 0.02, fz + 0.10),
                       (fx - 0.20, fz + 0.30), (fx - 0.32, fz + 0.27),
                       (fx - 0.19, fz + 0.08)], 0.098,
                      _matte(mat("BolhaEscura", (0.012, 0.02, 0.035),
                                 0.18, 0.2, "plastic", 1.0), 0.18, 0.6),
                      bevel=0.014, taper=0.85)
        for sgn in (1, -1):
            soft_box("FarolMoto", (fx + 0.085, 0.052 * sgn, fz - 0.045),
                     (0.034, 0.048, 0.062), head_m,
                     rot=(0, math.radians(-16), math.radians(10 * sgn)))
    else:
        # faceted mask lofted to a forward point, black visor on top,
        # silver insert + V lens (street) / tall screen (trail)
        loft_x("CarenagemFarol", [
            (fx - 0.115, fz + 0.095, fz - 0.135, 0.068),
            (fx - 0.02, fz + 0.120, fz - 0.150, 0.088),
            (fx + 0.055, fz + 0.075, fz - 0.125, 0.076),
            (fx + 0.105, fz - 0.010, fz - 0.085, 0.040)], caren_m,
            bevel=0.012)
        loft_x("ViseiraFarol", [
            (fx - 0.10, fz + 0.155, fz + 0.050, 0.060),
            (fx - 0.01, fz + 0.170, fz + 0.055, 0.076),
            (fx + 0.06, fz + 0.120, fz + 0.035, 0.058)], PRETO,
            bevel=0.010)
        if style == "trail":
            facet_profile("BolhaTrail", [(fx - 0.06, fz + 0.12),
                           (fx - 0.17, fz + 0.36), (fx - 0.27, fz + 0.34),
                           (fx - 0.18, fz + 0.10)], 0.092,
                          _matte(mat("BolhaTrailMat", (0.03, 0.05, 0.08),
                                     0.2, 0.2, "plastic", 1.0), 0.2, 0.6),
                          bevel=0.014, taper=0.85)
        if farol_redondo:
            sphere("FarolMoto", (fx + 0.075, 0, fz - 0.040),
                   (0.048, 0.072, 0.076), head_m)
            torus("AroFarol", (fx + 0.105, 0, fz - 0.040), 0.074, 0.013,
                  PRATA, (0, math.radians(90), 0))
        else:
            box("MolduraFarol", (fx + 0.080, 0, fz - 0.048),
                (0.022, 0.068, 0.084), stripe_m, 0.010,
                rot=(0, math.radians(-14), 0))
            for sgn in (1, -1):  # V-shaped lens halves
                soft_box("FarolMoto", (fx + 0.100, 0.034 * sgn, fz - 0.048),
                         (0.030, 0.038, 0.078), head_m,
                         rot=(0, math.radians(-14),
                              math.radians(22 * sgn)))
    for sgn in (1, -1):
        tube("HasteSeta", (fx - 0.05, 0.085 * sgn, fz - 0.085),
             (fx - 0.03, 0.165 * sgn, fz - 0.085), 0.010, PRETO)
        sphere("SetaMoto", (fx - 0.025, 0.180 * sgn, fz - 0.085),
               (0.036, 0.030, 0.030), AMBAR)
        tube("HasteSetaTras", (wx_r - 0.10, 0.07 * sgn, sz - 0.055),
             (wx_r - 0.145, 0.155 * sgn, sz - 0.055), 0.009, PRETO)
        sphere("SetaTras", (wx_r - 0.150, 0.168 * sgn, sz - 0.055),
               (0.032, 0.027, 0.027), AMBAR)

    # ---- exhaust: high or low, following the photo ----
    esc = MED.get("escapamento", {})
    esc_z = clamp(Z(esc.get("cy", 0.80)), 0.19, 0.30)
    if esc_alto:
        poly_tube("ColetorEscape",
                  [(0.27, -0.06, eng_z + 0.26), (0.31, -0.12, eng_z + 0.05),
                   (0.16, -0.16, eng_z - 0.06), (-0.10, -0.175, eng_z + 0.02),
                   (-0.30, -0.180, sz - 0.22)], 0.027, GRAFITE)
        muf = (-0.28, -0.185, sz - 0.205)
        ang = 9
        lathe("Ponteira", muf, [
            (0.001, 0.0), (0.042, 0.03), (0.058, 0.14), (0.063, 0.30),
            (0.057, 0.44), (0.047, 0.52), (0.001, 0.545)], PRETO,
            rot=(0, math.radians(-(90 - ang)), 0))
        tip = (muf[0] - 0.53 * math.cos(math.radians(ang)), -0.185,
               muf[2] + 0.53 * math.sin(math.radians(ang)))
        cyl("PonteiraPrata", (tip[0] + 0.02, -0.185, tip[2]), 0.047, 0.05,
            exhaust_m, (0, math.radians(90 - ang), 0))
        cyl("PonteiraBoca", (tip[0] - 0.008, -0.185, tip[2] + 0.004),
            0.031, 0.02, BORRACHA, (0, math.radians(90 - ang), 0))
    else:
        poly_tube("ColetorEscape",
                  [(0.275, -0.055, eng_z + 0.26), (0.315, -0.115, eng_z + 0.06),
                   (0.24, -0.155, esc_z + 0.03), (0.06, -0.180, esc_z)],
                  0.027, GRAFITE)
        ang = 5 if style != "esportiva" else 13
        muf = (0.045, -0.185, esc_z)
        lathe("Ponteira", muf, [
            (0.001, 0.0), (0.040, 0.03), (0.056, 0.14), (0.061, 0.30),
            (0.056, 0.46), (0.046, 0.55), (0.042, 0.575), (0.001, 0.58)],
            PRETO, rot=(0, math.radians(-(90 - ang)), 0))
        tip = (muf[0] - 0.565 * math.cos(math.radians(ang)), -0.185,
               muf[2] + 0.565 * math.sin(math.radians(ang)))
        cyl("PonteiraPrata", (tip[0] + 0.018, -0.185, tip[2]), 0.046,
            0.045, exhaust_m, (0, math.radians(90 - ang), 0))
        cyl("PonteiraBoca", (tip[0] - 0.006, -0.185, tip[2] + 0.002),
            0.030, 0.020, BORRACHA, (0, math.radians(90 - ang), 0))
        sh = facet_profile("ProtetorEscape", [
            (-0.06, esc_z + 0.045), (-0.34, esc_z + 0.075),
            (-0.44, esc_z + 0.045), (-0.40, esc_z + 0.005),
            (-0.12, esc_z - 0.005)], 0.008, exhaust_m, bevel=0.005,
            taper=0.95)
        sh.location.y = -0.242

    # ---- swingarm, chain, pegs, stand ----
    for sy in (0.088, -0.088):
        tube("Balanca", (wx_r, sy, wr_r), (-0.07, sy, eng_z + 0.02), 0.027,
             GRAFITE, r2=0.032)
    if style != "scooter":
        cyl("Coroa", (wx_r, 0.100, wr_r), wr_r * 0.38, 0.013, GRAFITE,
            (math.radians(90), 0, 0))
        for i in range(16):
            a = i * math.radians(22.5)
            raw_box("DenteCoroa",
                    (wx_r + math.cos(a) * wr_r * 0.405, 0.100,
                     wr_r + math.sin(a) * wr_r * 0.405),
                    (0.014, 0.007, 0.018), GRAFITE, rot=(0, -a, 0))
        cyl("Pinhao", (-0.075, 0.100, eng_z + 0.03), 0.050, 0.015, GRAFITE,
            (math.radians(90), 0, 0))
        for (z0, z1) in ((wr_r + wr_r * 0.38, eng_z + 0.08),
                         (wr_r - wr_r * 0.38, eng_z - 0.015)):
            nlinks = 18
            for i in range(nlinks):
                t = i / (nlinks - 1)
                x = wx_r + (-0.075 - wx_r) * t
                z = z0 + (z1 - z0) * t - (0.010 if z0 < wr_r else 0) * \
                    math.sin(t * math.pi)
                raw_box("EloCorrente", (x, 0.100, z), (0.019, 0.010, 0.012),
                        PRETO if i % 2 else GRAFITE,
                        rot=(0, -math.atan2(z1 - z0, -0.075 - wx_r), 0))
        cg = facet_profile("CapaCorrente", [
            (wx_r + 0.06, wr_r + wr_r * 0.42), (-0.16, eng_z + 0.12),
            (-0.13, eng_z + 0.08), (wx_r + 0.10, wr_r + wr_r * 0.33)],
            0.008, PRETO, bevel=0.004, taper=0.95)
        cg.location.y = 0.122
        for sgn in (1, -1):
            tube("SuportePedaleira", (-0.04, 0.10 * sgn, eng_z),
                 (-0.04, 0.195 * sgn, eng_z - 0.02), 0.016, GRAFITE)
            cyl("Pedaleira", (-0.04, 0.215 * sgn, eng_z - 0.023), 0.023,
                0.105, grip_m, (math.radians(90), 0, 0))
            tube("SuportePedaleiraTras", (-0.34, 0.10 * sgn, eng_z + 0.05),
                 (-0.47, 0.175 * sgn, eng_z + 0.13), 0.014, GRAFITE)
            cyl("PedaleiraTras", (-0.475, 0.195 * sgn, eng_z + 0.133),
                0.019, 0.090, grip_m, (math.radians(90), 0, 0))
        poly_tube("PedalCambio", [(-0.08, 0.145, eng_z - 0.015),
                                  (0.06, 0.205, eng_z - 0.04),
                                  (0.145, 0.215, eng_z - 0.02)], 0.010, PRATA)
        poly_tube("PedalFreio", [(-0.08, -0.145, eng_z - 0.015),
                                 (0.08, -0.210, eng_z - 0.04),
                                 (0.155, -0.220, eng_z - 0.02)], 0.010, PRATA)
    tube("Descanso", (-0.13, -0.13, eng_z - 0.04), (-0.30, -0.255, 0.025),
         0.015, GRAFITE, r2=0.012)
    box("PeDescanso", (-0.305, -0.260, 0.018), (0.045, 0.035, 0.010),
        GRAFITE, 0.005)

    if style in ("naked", "trail") and PADRAO != "manchas":
        padrao_flancos(tx - 0.30, tx + 0.28, 0.155, sz - 0.30, sz + 0.08)



def build_moto_custom():
    """Café-racer custom in the site illustration's proportions: small
    wheels with very wide tires, big high teardrop tank with a curved
    yellow stripe, low short seat, big low chrome V-twin, wide bar.
    Colors follow the photo (sampled tank/accent/seat, kept vivid);
    the approved blue+yellow scheme is just what that photo sampled."""
    def _viv(c, fallback):
        if not c:
            return fallback
        c = [float(v) for v in c[:3]]
        mx, mn = max(c), min(c)
        if mx - mn > 0.14 and mx > 0.09:
            target = min(0.98, mx * 1.55 + 0.06)
            f = target / mx
            c = [min(1.0, v * f * (1.0 if v == mx else 0.92)) for v in c]
        return tuple(c)
    _tank_c = _viv(PEC.get("tanque") or col("principal", None),
                   (0.0, 0.26, 1.0))
    _acc_c = _viv(PEC.get("faixa"), (1.0, 0.74, 0.0))
    if sum(abs(a - b) for a, b in zip(_acc_c, _tank_c)) < 0.35:
        _acc_c = (1.0, 0.74, 0.0)  # no accent sampled: classic stripe
    AZUL = mat("CustomPrincipal", _tank_c, 0.10, 0.15, "paint", 2.0)
    AMARELO = mat("CustomDestaque", _acc_c, 0.16, 0.0, "paint", 2.0)
    _bsdf = AMARELO.node_tree.nodes["Principled BSDF"]
    if "Emission Color" in _bsdf.inputs:  # keep accent vivid under AgX
        _bsdf.inputs["Emission Color"].default_value = (*_acc_c, 1)
        _bsdf.inputs["Emission Strength"].default_value = 0.22
    CROMO2 = mat("CustomCromo", (0.82, 0.85, 0.90), 0.14, 0.55, "chrome", 2.0)
    MOTOR = mat("CustomMotor", (0.52, 0.55, 0.60), 0.30, 0.45, "metal", 2.0)
    MOTOR_ESC = mat("CustomMotorEscuro", (0.10, 0.10, 0.12), 0.45, 0.4,
                    "metal", 2.0)
    _seat_c = PEC.get("banco")
    BANCO = mat("CustomBanco",
                _viv(_seat_c, (0.0, 0.22, 0.90))
                if _seat_c and max(_seat_c) - min(_seat_c) > 0.10
                else tuple(v * 0.85 for v in _tank_c),
                0.32, 0.0, "leather", 2.0)
    LENTE = mat("CustomLente", (0.85, 0.90, 0.95), 0.06, 0.2, "glass", 1.0)

    wx_f, wx_r, wr = 0.84, -0.84, 0.345
    # ---- wheels: small, very wide tires, yellow rim + yellow spokes
    for sx in (wx_f, wx_r):
        torus("PneuCustom", (sx, 0, wr), wr - 0.088, 0.092, ESCURA,
              (math.radians(90), 0, 0))
        torus("AroCustom", (sx, 0, wr), 0.175, 0.030, AMARELO,
              (math.radians(90), 0, 0))
        cyl("CuboCustom", (sx, 0, wr), 0.055, 0.13, CROMO2,
            (math.radians(90), 0, 0))
        for i in range(14):
            a = i * math.radians(360 / 14) + 0.2
            cyl("RaioCustom",
                (sx + math.cos(a) * 0.095, 0, wr + math.sin(a) * 0.095),
                0.012, 0.19, AMARELO, (0, math.radians(90) - a, 0))
        brake_disc(sx, -0.085, wr, 0.085, AZUL)
    # short hugger fenders, not full rings
    arc_panel("ParalamaCustomF", (wx_f, 0, wr), wr + 0.02, 0.19, 0.022,
              28, 152, AZUL)
    arc_panel("ParalamaCustomT", (wx_r, 0, wr), wr + 0.02, 0.19, 0.022,
              42, 158, AZUL)

    # ---- frame (blue tubes)
    tube("QuadroCustom", (0.56, 0, 0.98), (-0.30, 0, 0.84), 0.040, AZUL)
    tube("QuadroCustomBaixo", (0.54, 0, 0.94), (0.30, 0, 0.30), 0.038, AZUL)
    tube("QuadroCustomBerco", (0.30, 0, 0.28), (-0.28, 0, 0.28), 0.034, AZUL)
    for sy in (0.09, -0.09):
        tube("BalancaCustom", (wx_r, sy, wr), (-0.10, sy, 0.36), 0.034, AZUL)
        tube("QuadroCustomTras", (-0.28, sy, 0.82), (-0.10, sy, 0.36),
             0.026, AZUL)

    # ---- big low chrome V-twin engine
    soft_box("MotorCustom", (0.02, 0, 0.40), (0.34, 0.20, 0.23), MOTOR)
    for dz in (-0.16, -0.11, -0.06, -0.01, 0.04, 0.09, 0.14):
        soft_box("AletaMotorCustom", (0.02, 0, 0.40 + dz),
                 (0.345, 0.205, 0.014), MOTOR)
    for bx, lean in ((0.20, -24), (-0.04, 14)):  # two finned barrels
        top = (bx + math.sin(math.radians(-lean)) * 0.30, 0,
               0.52 + math.cos(math.radians(lean)) * 0.30)
        tube("CilindroCustom", (bx, 0, 0.50), top, 0.088, MOTOR)
        for i in range(5):
            t = i / 4
            cyl("AletaCilindroCustom",
                (bx + (top[0] - bx) * t, 0, 0.54 + (top[2] - 0.54) * t),
                0.102, 0.015, MOTOR, (0, math.radians(lean), 0))
        soft_box("CabecoteCustom", (top[0], 0, top[2] + 0.02),
                 (0.115, 0.105, 0.05), CROMO2, rot=(0, math.radians(lean), 0))
    for sy in (0.205, -0.205):  # round chrome side covers + bolts
        cyl("TampaMotorCustom", (0.04, sy, 0.38), 0.135, 0.035, CROMO2,
            (math.radians(90), 0, 0))
        cyl("TampaMotorCentro", (0.04, sy * 1.06, 0.38), 0.055, 0.03,
            MOTOR, (math.radians(90), 0, 0))
        for i in range(6):
            a = i * math.radians(60)
            cyl("ParafusoCustom",
                (0.04 + math.cos(a) * 0.10, sy * 1.07,
                 0.38 + math.sin(a) * 0.10),
                0.013, 0.018, AMARELO, (math.radians(90), 0, 0))

    # ---- big high teardrop tank + curved yellow stripe on both flanks
    profile("TanqueCustom", [
        (0.60, 0.88), (0.52, 1.06), (0.24, 1.17), (-0.14, 1.13),
        (-0.36, 0.97), (-0.24, 0.80), (0.22, 0.77), (0.52, 0.80),
    ], 0.205, AZUL, bevel=0.06, taper=0.66)
    for sy in (0.192, -0.192):
        s = profile("FaixaTanqueCustom", [
            (0.55, 0.97), (0.46, 1.09), (0.16, 1.16), (-0.18, 1.09),
            (-0.28, 1.02), (-0.10, 1.03), (0.18, 1.09), (0.46, 0.95),
        ], 0.014, AMARELO, bevel=0.008, taper=0.9)
        s.location.y = sy
    cyl("TampaTanqueCustom", (0.30, 0, 1.155), 0.042, 0.028, CROMO2)

    # ---- low short seat with yellow stripe, short tail
    profile("BancoCustom", [
        (-0.26, 0.92), (-0.52, 0.94), (-0.74, 0.89), (-0.78, 0.81),
        (-0.52, 0.76), (-0.28, 0.78),
    ], 0.165, BANCO, bevel=0.045, taper=0.74)
    for sy in (0.158, -0.158):
        poly_tube("FaixaBancoCustom",
                  [(-0.74, sy * 0.92, 0.845), (-0.52, sy, 0.835),
                   (-0.30, sy, 0.845)], 0.016, AMARELO)
    profile("RabetaCustom", [
        (-0.55, 0.80), (-0.82, 0.80), (-0.90, 0.72), (-0.70, 0.64),
        (-0.52, 0.68),
    ], 0.13, AZUL, bevel=0.03, taper=0.74)
    box("LanternaCustom", (-0.885, 0, 0.74), (0.028, 0.065, 0.04),
        VERMELHO, 0.012)
    # blue side covers under seat/tank
    for sy in (0.15, -0.15):
        p = profile("LateralCustom", [
            (-0.06, 0.77), (-0.34, 0.77), (-0.40, 0.68), (-0.26, 0.62),
            (-0.06, 0.65),
        ], 0.026, AZUL, bevel=0.018, taper=0.9)
        p.location.y = sy

    # ---- front fork: blue legs, yellow gaiters, chrome stanchions
    bar_x, bar_z = 0.50, 1.13
    for sy in (0.085, -0.085):
        mid = (wx_f + (bar_x - wx_f) * 0.45, sy, wr + (1.06 - wr) * 0.45)
        tube("BengalaCustom", (wx_f, sy, wr), mid, 0.042, AZUL)
        tube("BengalaCromoCustom", mid, (bar_x, sy, 1.06), 0.027, CROMO2)
        for i in range(6):  # yellow rubber gaiter bellows
            t = 0.46 + i * 0.065
            gx = wx_f + (bar_x - wx_f) * t
            gz = wr + (1.06 - wr) * t
            torus("SanfonaCustom", (gx, sy, gz), 0.042 - i * 0.002, 0.014,
                  AMARELO,
                  (0, math.radians(90) - math.atan2(1.06 - wr, bar_x - wx_f), 0))
        # rear shocks with big yellow springs
        p1, p2 = (wx_r + 0.10, sy * 1.55, wr + 0.04), (-0.46, sy * 1.55, 0.78)
        tube("AmortecedorCustom", p1, p2, 0.028, CROMO2)
        helix("MolaCustom",
              (p1[0] + (p2[0] - p1[0]) * 0.10, p1[1],
               p1[2] + (p2[2] - p1[2]) * 0.10),
              (p1[0] + (p2[0] - p1[0]) * 0.90, p1[1],
               p1[2] + (p2[2] - p1[2]) * 0.90),
              0.052, 0.013, 7, AMARELO)

    # ---- wide blue handlebar, yellow grips, small blue mirrors
    poly_tube("GuidaoCustom",
              [(bar_x - 0.06, -0.34, bar_z), (bar_x + 0.02, -0.16, bar_z + 0.02),
               (bar_x + 0.02, 0.16, bar_z + 0.02), (bar_x - 0.06, 0.34, bar_z)],
              0.026, AZUL)
    box("PainelCustom", (bar_x + 0.02, 0, bar_z + 0.05),
        (0.045, 0.08, 0.035), MOTOR_ESC, 0.015)
    for sy in (0.34, -0.34):
        cyl("ManoplaCustom", (bar_x - 0.07, sy, bar_z), 0.036, 0.14,
            AMARELO, (math.radians(90), 0, 0))
        poly_tube("ManeteCustom",
                  [(bar_x + 0.02, sy * 0.82, bar_z),
                   (bar_x + 0.14, sy * 0.9, bar_z - 0.03)], 0.010, CROMO2)
        tube("HasteRetrovisorCustom", (bar_x, sy * 0.72, bar_z),
             (bar_x - 0.02, sy * 0.92, bar_z + 0.16), 0.011, AZUL)
        sphere("RetrovisorCustom", (bar_x - 0.02, sy * 0.95, bar_z + 0.19),
               (0.028, 0.062, 0.062), AZUL)
        sphere("RetrovisorVidroCustom", (bar_x - 0.045, sy * 0.95, bar_z + 0.19),
               (0.012, 0.05, 0.05), LENTE)

    # ---- small round headlight, chrome bucket (no big cowl)
    cyl("FarolBaldeCustom", (0.66, 0, 0.90), 0.105, 0.13, CROMO2,
        (0, math.radians(90), 0))
    sphere("FarolLenteCustom", (0.725, 0, 0.90), (0.035, 0.092, 0.092), LENTE)
    torus("AroFarolCustom", (0.72, 0, 0.90), 0.098, 0.016, AZUL,
          (0, math.radians(90), 0))
    for sy in (0.19, -0.19):
        sphere("SetaCustom", (0.62, sy, 0.82), (0.04, 0.034, 0.034), AMARELO)
        sphere("SetaTrasCustom", (-0.86, sy * 0.85, 0.72),
               (0.036, 0.03, 0.03), AMARELO)

    # ---- low chrome exhaust + chain drive on the camera side (-Y)
    poly_tube("ColetorCustom",
              [(0.30, -0.14, 0.52), (0.34, -0.19, 0.34), (0.16, -0.21, 0.27),
               (-0.08, -0.21, 0.27)], 0.036, CROMO2)
    lathe("PonteiraCustom", (-0.06, -0.21, 0.27), [
        (0.001, 0.0), (0.05, 0.03), (0.072, 0.14), (0.075, 0.30),
        (0.066, 0.46), (0.052, 0.56), (0.045, 0.58), (0.001, 0.585),
    ], CROMO2, rot=(0, math.radians(-92), 0))
    cyl("PonteiraBocaCustom", (-0.645, -0.21, 0.29), 0.038, 0.03,
        MOTOR_ESC, (0, math.radians(92), 0))
    cyl("CoroaCustom", (wx_r, -0.125, wr), 0.11, 0.016, MOTOR,
        (math.radians(90), 0, 0))
    for i in range(18):
        a = i * math.radians(20)
        raw_box("DenteCoroaCustom",
                (wx_r + math.cos(a) * 0.117, -0.125, wr + math.sin(a) * 0.117),
                (0.018, 0.009, 0.022), MOTOR, rot=(0, -a, 0))
    cyl("PinhaoCustom", (-0.08, -0.125, 0.38), 0.06, 0.018, MOTOR,
        (math.radians(90), 0, 0))
    for z0, z1 in ((wr + 0.11, 0.44), (wr - 0.11, 0.32)):
        for i in range(22):
            t = i / 21
            raw_box("EloCorrenteCustom",
                    (wx_r + (-0.08 - wx_r) * t, -0.125,
                     z0 + (z1 - z0) * t - 0.01 * math.sin(t * math.pi)),
                    (0.022, 0.012, 0.014), MOTOR_ESC if i % 2 else MOTOR,
                    rot=(0, -math.atan2(z1 - z0, -0.08 - wx_r), 0))
    for sy in (0.23, -0.23):  # pegs with yellow rubber rings
        cyl("PedaleiraCustom", (-0.02, sy, 0.30), 0.027, 0.15, MOTOR_ESC,
            (math.radians(90), 0, 0))
        for dy in (-0.045, 0.0, 0.045):
            torus("AnelPedaleiraCustom", (-0.02, sy + dy, 0.30), 0.028,
                  0.007, AMARELO, (math.radians(90), 0, 0))



def build_aviao():
    if SUB == "caca":
        # sleek fighter: pointed nose, bubble canopy, delta wings,
        # twin canted tails, side intakes, single exhaust nozzle
        cyl("FuselagemCaca", (-0.15, 0, 0.82), 0.27, 2.5, PRINCIPAL,
            (0, math.radians(90), 0))
        cone("NarizCaca", (1.42, 0, 0.82), 0.26, 0.95, PRINCIPAL,
             (0, math.radians(90), 0))
        sphere("DorsoCaca", (-0.25, 0, 0.96), (1.05, 0.23, 0.18), SECUNDARIA)
        sphere("Canopy", (0.72, 0, 1.04), (0.52, 0.21, 0.20), VIDRO)
        sphere("CanopyMoldura", (0.30, 0, 0.98), (0.16, 0.23, 0.17), PRINCIPAL)
        cyl("TuboPitot", (1.98, 0, 0.82), 0.012, 0.30, CROMO,
            (0, math.radians(90), 0))
        for s in (1, -1):
            flat_panel("AsaDelta", [(0.55, s * 0.20), (-0.85, s * 0.22),
                                    (-1.05, s * 1.35), (-0.55, s * 1.42)],
                       0.68, 0.045, MEIO)
            flat_panel("Canard", [(0.95, s * 0.18), (0.55, s * 0.18),
                                  (0.42, s * 0.72), (0.72, s * 0.74)],
                       0.86, 0.035, MEIO)
            tail = profile("LemeCaca", [(-0.78, 0.92), (-1.30, 0.94),
                                        (-1.42, 1.52), (-1.05, 1.54)],
                           0.028, TOPO, bevel=0.012, taper=0.88)
            tail.location.y = s * 0.30
            tail.rotation_euler = (math.radians(s * 14), 0, 0)
            box("EntradaAr", (0.18, s * 0.34, 0.72), (0.42, 0.13, 0.20),
                SECUNDARIA, 0.04)
            box("EntradaArBoca", (0.58, s * 0.34, 0.72), (0.03, 0.10, 0.16),
                ESCURA, 0.015)
            sphere("LuzAsaCaca", (-0.72, s * 1.40, 0.70), (0.04, 0.04, 0.04),
                   VERMELHO if s > 0 else mat("VerdeLuzCaca", (0.02, 0.5, 0.05), 0.3))
        cyl("BocalEscape", (-1.48, 0, 0.82), 0.19, 0.28, ESCURA,
            (0, math.radians(90), 0), r2=0.15)
        cyl("BocalInterno", (-1.63, 0, 0.82), 0.12, 0.03,
            mat("EscapeQuente", (0.45, 0.12, 0.02), 0.4, 0.6, "metal", 1.0),
            (0, math.radians(90), 0))
        sphere("TanqueExterno", (-0.15, 0, 0.42), (0.55, 0.14, 0.14), SECUNDARIA)
        cone("TanquePonta", (0.48, 0, 0.42), 0.13, 0.30, SECUNDARIA,
             (0, math.radians(90), 0))
        for (gx, gy) in ((0.85, 0), (-0.45, 0.38), (-0.45, -0.38)):
            cyl("TremCaca", (gx, gy, 0.30), 0.028, 0.44, CROMO)
            cyl("RodaCaca", (gx, gy, 0.10), 0.10, 0.06, ESCURA,
                (math.radians(90), 0, 0))
        padrao_flancos(-0.9, 0.7, 0.278, 0.66, 0.98)
        return
    # fuselage along X, nose at +X, elevated on landing gear
    cyl("Fuselagem", (0, 0, 0.85), 0.34, 2.7, PRINCIPAL, (0, math.radians(90), 0))
    sphere("Nariz", (1.38, 0, 0.85), (0.42, 0.33, 0.33), PRINCIPAL)
    cone("CaudaCone", (-1.55, 0, 0.95), 0.29, 0.75, PRINCIPAL, (0, math.radians(-78), 0))
    # belly in secondary color only below the cheatline (thin shell cap)
    sphere("BarrigaAviao", (0.05, 0, 0.66), (1.30, 0.325, 0.20), SECUNDARIA)
    cyl("FaixaFuselagem", (0.05, 0, 0.79), 0.343, 2.15, SECUNDARIA, (0, math.radians(90), 0))
    cyl("FuselagemTopo", (0.05, 0, 0.90), 0.338, 2.15, PRINCIPAL, (0, math.radians(90), 0))
    # cockpit glass wrapping the nose + windows + flush doors
    sphere("CabinePiloto", (1.42, 0, 1.00), (0.30, 0.27, 0.17), VIDRO)
    sphere("CabineMascara", (1.30, 0, 0.92), (0.34, 0.30, 0.20), PRINCIPAL)
    sphere("CabineVidro", (1.48, 0, 1.02), (0.24, 0.24, 0.13), VIDRO)
    for sy in (0.332, -0.332):
        for i in range(9):
            sphere("Janela", (0.88 - i * 0.23, sy, 0.99), (0.052, 0.02, 0.052), VIDRO)
        box("Porta", (1.08, sy * 0.99, 0.86), (0.085, 0.012, 0.19), PRINCIPAL, 0.01)
        box("PortaContorno", (1.08, sy * 1.005, 0.86), (0.095, 0.006, 0.20), DETALHE, 0.01)
        box("PortaTras", (-1.02, sy * 0.99, 0.88), (0.085, 0.012, 0.19), PRINCIPAL, 0.01)
    # swept, tapered wings (top-view polygon) with dihedral via two panels
    for s in (1, -1):
        flat_panel("Asa", [(0.42, s * 0.18), (-0.38, s * 0.18),
                           (-0.62, s * 1.78), (-0.28, s * 1.82)],
                   0.66, 0.055, MEIO)
        flat_panel("AsaPonta", [(-0.28, s * 1.78), (-0.62, s * 1.78),
                                (-0.70, s * 1.92), (-0.42, s * 1.94)],
                   0.72, 0.04, TOPO)
        # small swept winglet, not a slab
        wl = profile("Winglet", [(-0.30, 0.70), (-0.62, 0.70), (-0.72, 0.98),
                                 (-0.52, 0.98)], 0.018, TOPO, bevel=0.008,
                     taper=0.9)
        wl.location.y = s * 1.86
        # engine on a pylon under the wing, intake ring + fan disc
        box("Pilone", (0.02, s * 0.88, 0.60), (0.20, 0.035, 0.14), MEIO, 0.015)
        cyl("Motor", (0.05, s * 0.88, 0.44), 0.175, 0.58, SECUNDARIA, (0, math.radians(90), 0))
        torus("AnelMotor", (0.34, s * 0.88, 0.44), 0.155, 0.028, CROMO, (0, math.radians(90), 0))
        cyl("EntradaMotor", (0.33, s * 0.88, 0.44), 0.145, 0.03, ESCURA, (0, math.radians(90), 0))
        sphere("ConeMotor", (0.36, s * 0.88, 0.44), (0.05, 0.05, 0.05), DETALHE)
        sphere("LuzAsa", (-0.48, s * 1.90, 0.74), (0.045, 0.045, 0.045),
               VERMELHO if s > 0 else mat("VerdeLuz", (0.02, 0.5, 0.05), 0.3))
    # tail: swept fin (side profile) + logo disc + tapered stabilizers
    profile("Leme", [(-1.28, 1.05), (-1.86, 1.08), (-1.92, 1.78),
                     (-1.58, 1.80)], 0.035, TOPO, bevel=0.015, taper=0.85)
    for sy in (0.045, -0.045):
        cyl("LogoCauda", (-1.70, sy, 1.50), 0.14, 0.015, DETALHE, (math.radians(90), 0, 0))
    for s in (1, -1):
        flat_panel("Estabilizador", [(-1.42, s * 0.08), (-1.86, s * 0.08),
                                     (-1.98, s * 0.78), (-1.72, s * 0.80)],
                   1.04, 0.04, MEIO)
    # landing gear with struts + twin wheels
    for (gx, gy) in ((1.02, 0), (-0.22, 0.40), (-0.22, -0.40)):
        cyl("TremPouso", (gx, gy, 0.30), 0.032, 0.42, CROMO)
        for dy in (0.055, -0.055):
            cyl("RodaAviao", (gx, gy + dy, 0.11), 0.11, 0.07, ESCURA, (math.radians(90), 0, 0))
            cyl("CuboAviao", (gx, gy + dy * 1.35, 0.11), 0.045, 0.02, CROMO, (math.radians(90), 0, 0))
    sphere("Antena", (0.25, 0, 1.22), (0.10, 0.028, 0.065), SECUNDARIA)
    sphere("Antena2", (-0.55, 0, 1.20), (0.08, 0.025, 0.055), SECUNDARIA)

def build_barco():
    if SUB == "lancha":
        # speedboat: sleek hull, open cockpit, windshield, outboard
        profile("CascoLancha", [(-1.35, 0.58), (0.55, 0.60), (1.42, 0.38),
                (1.05, 0.12), (0.1, 0.0), (-1.05, 0.03), (-1.38, 0.30)],
                0.44, BASEC, bevel=0.05, taper=0.70)
        box("FaixaLancha", (-0.05, 0, 0.52), (1.25, 0.45, 0.055), SECUNDARIA, 0.025)
        profile("ConvesLancha", [(-1.30, 0.60), (0.62, 0.62), (1.30, 0.44),
                (0.70, 0.58), (-1.25, 0.56)], 0.40, MEIO, bevel=0.03, taper=0.85)
        # open cockpit tub + seats + console
        box("Cockpit", (-0.42, 0, 0.63), (0.72, 0.34, 0.07), ESCURA, 0.03)
        for sy in (0.17, -0.17):
            soft_box("BancoLancha", (-0.18, sy, 0.74), (0.20, 0.14, 0.10), BRANCO)
            soft_box("EncostoLancha", (-0.38, sy, 0.88), (0.07, 0.14, 0.20), BRANCO,
                     rot=(0, math.radians(-12), 0))
            soft_box("BancoTrasLancha", (-0.92, sy, 0.72), (0.24, 0.15, 0.09), BRANCO)
        box("ConsoleLancha", (0.28, -0.17, 0.80), (0.16, 0.16, 0.18), MEIO, 0.03)
        torus("VolanteLancha", (0.16, -0.17, 0.92), 0.09, 0.016, ESCURA,
              (0, math.radians(65), 0))
        # sloped tinted windshield with frame
        ws = box("ParaBrisaLancha", (0.52, 0, 0.94), (0.025, 0.38, 0.24), VIDRO,
                 0.01, rot=(0, math.radians(-32), 0))
        box("MolduraParaBrisa", (0.63, 0, 1.10), (0.03, 0.40, 0.03), ESCURA,
            0.01, rot=(0, math.radians(-32), 0))
        for sy in (0.40, -0.40):
            tube("GuardaLancha", (0.75, sy, 0.66), (1.28, sy * 0.55, 0.55),
                 0.016, CROMO)
            cyl("VigiaLancha", (-0.55, sy * 1.06, 0.36), 0.045, 0.025, VIDRO,
                (math.radians(90), 0, 0))
        # outboard motor on the transom
        soft_box("MotorPopa", (-1.48, 0, 0.72), (0.14, 0.16, 0.26), ESCURA)
        box("MotorPopaFaixa", (-1.48, 0, 0.82), (0.145, 0.165, 0.05), SECUNDARIA, 0.02)
        box("RabetaMotor", (-1.50, 0, 0.34), (0.05, 0.045, 0.30), ESCURA, 0.015)
        for i in range(3):
            a = i * math.radians(120)
            sphere("Helice", (-1.58, math.cos(a) * 0.09, 0.16 + math.sin(a) * 0.09),
                   (0.018, 0.075, 0.045), CROMO)
        sphere("LuzProa", (1.34, 0, 0.50), (0.045, 0.045, 0.045), BRANCO)
        padrao_flancos(-1.15, 0.95, 0.452, 0.18, 0.50)
        return
    # hull along X, bow at +X; base region color below, stripe above
    profile("Casco", [(-1.20, 0.62), (0.75, 0.62), (1.38, 0.42), (1.05, 0.14), (0.2, 0.02), (-0.85, 0.04), (-1.22, 0.30)], 0.42, BASEC, bevel=0.05, taper=0.72)
    box("FaixaCasco", (-0.05, 0, 0.56), (1.18, 0.435, 0.07), SECUNDARIA, 0.03)
    box("Conves", (-0.05, 0, 0.66), (1.15, 0.40, 0.05), DETALHE, 0.02)
    for sy in (0.43, -0.43):
        for i in range(4):
            cyl("Vigia", (-0.75 + i * 0.42, sy, 0.38), 0.055, 0.03, BRANCO,
                (math.radians(90), 0, 0))
            cyl("VigiaVidro", (-0.75 + i * 0.42, sy * 1.02, 0.38), 0.04, 0.03, VIDRO,
                (math.radians(90), 0, 0))
    # cabin with windows + roof
    box("Cabine", (-0.55, 0, 0.92), (0.48, 0.32, 0.24), MEIO, 0.05)
    soft_box("TetoCabine", (-0.55, 0, 1.19), (0.52, 0.36, 0.05), TOPO, power=0.55)
    box("JanelaFrenteCabine", (-0.06, 0, 0.98), (0.015, 0.20, 0.11), VIDRO, 0.008)
    for sy in (0.325, -0.325):
        for i in range(3):
            box("JanelaCabine", (-0.82 + i * 0.28, sy, 0.96), (0.09, 0.015, 0.10), VIDRO, 0.01)
    box("PortaCabine", (-0.05, 0, 0.92), (0.02, 0.13, 0.22), ESCURA, 0.01)
    cyl("Chamine", (-0.95, 0.15, 1.32), 0.07, 0.30, SECUNDARIA)
    torus("Boia", (-0.55, -0.36, 0.95), 0.13, 0.045, VERMELHO, (math.radians(90), 0, 0))
    # mast + sail + boom + flag
    cyl("Mastro", (0.45, 0, 1.55), 0.035, 1.9, MARROM)
    sphere("TopoMastro", (0.45, 0, 2.52), (0.045, 0.045, 0.045), DETALHE)
    # curved sails: side profile with belly, thin across Y
    profile("Vela", [(0.44, 2.42), (0.30, 1.85), (0.06, 1.25),
                     (-0.30, 0.88), (0.44, 0.86)], 0.022, BRANCO,
            bevel=0.008, taper=0.92)
    profile("VelaFaixa", [(0.40, 1.62), (0.18, 1.30), (-0.10, 1.02),
                          (0.40, 1.02)], 0.026, TOPO, bevel=0.006, taper=0.92)
    profile("VelaFrente", [(0.46, 2.30), (0.78, 1.70), (1.06, 0.92),
                           (0.52, 0.90)], 0.020, SECUNDARIA,
            bevel=0.008, taper=0.92)
    tube("Retranca", (0.45, 0, 0.82), (-0.35, 0, 0.86), 0.025, MARROM)
    tube("Estai", (0.45, 0, 2.45), (1.25, 0, 0.70), 0.012, ESCURA)
    tube("EstaiTras", (0.45, 0, 2.45), (-1.15, 0, 0.70), 0.012, ESCURA)
    box("Bandeira", (0.58, 0, 2.42), (0.16, 0.012, 0.09), TOPO, 0.01)
    # railing posts + anchor
    for sx in (-1.05, -0.4, 0.3, 0.95):
        for sy in (0.38, -0.38):
            cyl("GuardaMancebo", (sx, sy, 0.80), 0.018, 0.26, CROMO)
    for sy in (0.38, -0.38):
        tube("GuardaCorpo", (-1.05, sy, 0.93), (0.95, sy, 0.93), 0.015, CROMO)
    torus("Ancora", (1.18, -0.30, 0.42), 0.09, 0.025, CROMO, (math.radians(90), 0, 0))
    # bow sprit + deck crates + coiled rope
    tube("Gurupes", (1.15, 0, 0.66), (1.62, 0, 0.82), 0.028, MARROM, r2=0.018)
    box("CaixoteConves", (0.78, 0.18, 0.80), (0.14, 0.14, 0.12), DETALHE, 0.015)
    box("CaixoteConves2", (0.80, -0.16, 0.78), (0.11, 0.11, 0.10), MARROM, 0.015,
        rot=(0, 0, math.radians(18)))
    torus("CordaEnrolada", (-1.02, 0.16, 0.72), 0.11, 0.032, EXTRA)
    torus("CordaEnrolada2", (-1.02, 0.16, 0.76), 0.085, 0.028, EXTRA)



def build_bicicleta():
    # thin wheels along X + tube frame in principal color
    for sx in (0.82, -0.82):
        torus("PneuBike", (sx, 0, 0.42), 0.40, 0.034, ESCURA, (math.radians(90), 0, 0))
        torus("AroBike", (sx, 0, 0.42), 0.365, 0.015, CROMO, (math.radians(90), 0, 0))
        cyl("CuboBike", (sx, 0, 0.42), 0.035, 0.08, DETALHE, (math.radians(90), 0, 0))
        for i in range(12):
            a = i * math.radians(30)
            tube("RaioBike", (sx, 0.012 if i % 2 else -0.012, 0.42),
                 (sx + math.cos(a) * 0.36, 0, 0.42 + math.sin(a) * 0.36), 0.005, CROMO)
        # partial fender arc over the top of the wheel (not a full ring)
        arc_panel("ParalamaBike", (sx, 0, 0.42), 0.445, 0.075, 0.014,
                  18, 162, SECUNDARIA)
    bb = (-0.08, 0, 0.42)      # bottom bracket
    seat_t = (-0.38, 0, 1.02)
    head_t = (0.58, 0, 1.00)
    tube("QuadroSuperior", seat_t, head_t, 0.032, PRINCIPAL)
    tube("QuadroDiagonal", bb, head_t, 0.034, PRINCIPAL)
    tube("QuadroSelim", bb, seat_t, 0.030, PRINCIPAL)
    for sy in (0.035, -0.035):
        tube("GarfoBike", (head_t[0], sy, head_t[2]), (0.82, sy, 0.42), 0.018, SECUNDARIA)
        tube("TraseiraSup", (seat_t[0], sy, seat_t[2]), (-0.82, sy, 0.42), 0.014, PRINCIPAL)
        tube("TraseiraInf", (bb[0], sy, bb[2]), (-0.82, sy, 0.42), 0.014, PRINCIPAL)
    tube("Corrente", (bb[0], 0.05, bb[2] + 0.09), (-0.82, 0.05, 0.48), 0.011, ESCURA)
    tube("CorrenteBaixo", (bb[0], 0.05, bb[2] - 0.09), (-0.82, 0.05, 0.36), 0.011, ESCURA)
    cyl("Coroa", (bb[0], 0.045, bb[2]), 0.11, 0.02, DETALHE, (math.radians(90), 0, 0))
    torus("GuardaCorrente", (bb[0], 0.055, bb[2]), 0.125, 0.016, SECUNDARIA, (math.radians(90), 0, 0))
    for s in (1, -1):
        tube("Pedivela", bb, (bb[0] + 0.14 * s, 0.10 * s, bb[2] - 0.14 * s), 0.018, CROMO)
        box("Pedal", (bb[0] + 0.16 * s, 0.16 * s, bb[2] - 0.16 * s),
            (0.09, 0.07, 0.02), ESCURA, 0.008)
    cyl("Canote", (-0.40, 0, 1.08), 0.022, 0.18, CROMO, (0, math.radians(12), 0))
    # saddle: wide back, narrow nose pointing forward
    sphere("SelimTras", (-0.50, 0, 1.20), (0.11, 0.095, 0.04), ESCURA)
    sphere("SelimBico", (-0.34, 0, 1.19), (0.13, 0.04, 0.03), ESCURA)
    tube("Avanco", head_t, (0.55, 0, 1.14), 0.024, CROMO)
    cyl("GuidaoBike", (0.55, 0, 1.16), 0.021, 0.58, CROMO, (math.radians(90), 0, 0))
    for sy in (0.26, -0.26):
        cyl("ManoplaBike", (0.55, sy, 1.16), 0.032, 0.13, ESCURA, (math.radians(90), 0, 0))
        box("ManeteFreio", (0.62, sy * 0.8, 1.08), (0.10, 0.015, 0.02), DETALHE, 0.006,
            rot=(0, math.radians(-30), 0))
    sphere("Campainha", (0.55, 0.14, 1.20), (0.04, 0.04, 0.03), DETALHE)
    sphere("FarolBike", (0.72, 0, 0.98), (0.055, 0.055, 0.055), CROMO)
    sphere("FarolVidro", (0.77, 0, 0.98), (0.03, 0.04, 0.04), AMBAR)
    # woven front basket: slatted, tapered, smaller than the wheel
    for i in range(5):
        yy = -0.16 + i * 0.08
        box("CestaRipinha", (0.93, yy, 0.86), (0.012, 0.018, 0.13), DETALHE, 0.005)
    for zz in (0.76, 0.86, 0.96):
        box("CestaFaixa", (0.93, 0, zz), (0.012, 0.19, 0.022), DETALHE, 0.005)
        for sy in (0.19, -0.19):
            box("CestaLateral", (0.85, sy, zz), (0.09, 0.012, 0.022), DETALHE, 0.005)
    box("CestaFundo", (0.85, 0, 0.74), (0.09, 0.18, 0.015), DETALHE, 0.005)
    box("CestaBorda", (0.85, 0, 0.99), (0.10, 0.20, 0.02), SECUNDARIA, 0.008)
    tube("SuporteCesta", (0.78, 0.10, 0.78), (0.82, 0.03, 0.45), 0.012, CROMO)
    tube("SuporteCesta", (0.78, -0.10, 0.78), (0.82, -0.03, 0.45), 0.012, CROMO)
    # rear rack + reflector + kickstand
    box("Bagageiro", (-0.72, 0, 0.92), (0.24, 0.13, 0.015), CROMO, 0.006)
    for sx in (-0.88, -0.58):
        tube("SuporteBagageiro", (sx, 0.08, 0.91), (-0.82, 0.03, 0.45), 0.011, CROMO)
        tube("SuporteBagageiro", (sx, -0.08, 0.91), (-0.82, -0.03, 0.45), 0.011, CROMO)
    box("RefletorTras", (-0.97, 0, 0.88), (0.015, 0.05, 0.04), VERMELHO, 0.006)
    tube("DescansoBike", (-0.15, 0.10, 0.40), (-0.30, 0.34, 0.02), 0.016, CROMO)

def build_robo():
    # boxy robot facing -Y; head=top region, torso=middle, legs=base
    box("CabecaRobo", (0, 0, 1.62), (0.35, 0.31, 0.31), TOPO, 0.10)
    box("Visor", (0, -0.30, 1.68), (0.26, 0.03, 0.16), ESCURA, 0.05)
    for sx in (0.13, -0.13):
        sphere("OlhoRobo", (sx, -0.325, 1.70), (0.055, 0.028, 0.07),
               mat("OlhoBrilha", col("detalhe", (0.1, 0.8, 0.9)), 0.15))
        sphere("BrilhoOlho", (sx + 0.018, -0.35, 1.735), (0.014, 0.008, 0.014), BRANCO)
    for i in range(4):
        box("BocaGrade", (-0.09 + i * 0.06, -0.305, 1.46), (0.016, 0.012, 0.05), CROMO, 0.004)
    for sx in (0.38, -0.38):
        cyl("OrelhaRobo", (sx, 0, 1.62), 0.095, 0.09, SECUNDARIA, (0, math.radians(90), 0))
        cyl("OrelhaCentro", (sx * 1.10, 0, 1.62), 0.048, 0.05, DETALHE, (0, math.radians(90), 0))
    cyl("AntenaRobo", (0, 0, 2.02), 0.018, 0.22, CROMO)
    sphere("AntenaBola", (0, 0, 2.16), (0.055, 0.055, 0.055), VERMELHO)
    cyl("PescocoRobo", (0, 0, 1.26), 0.11, 0.14, DETALHE)
    torus("AnelPescoco", (0, 0, 1.30), 0.12, 0.022, SECUNDARIA)
    torus("AnelPescoco", (0, 0, 1.22), 0.12, 0.022, SECUNDARIA)
    box("TorsoRobo", (0, 0, 0.92), (0.41, 0.31, 0.35), MEIO, 0.09)
    for vx in (-0.30, 0.30):  # side vents
        for vz in (0.80, 0.90, 1.00):
            box("RespiroRobo", (vx, -0.305, vz), (0.05, 0.012, 0.018), ESCURA, 0.005)
    box("PainelPeito", (0, -0.30, 0.98), (0.26, 0.025, 0.22), ESCURA, 0.02)
    for i, bm in enumerate((VERMELHO, AMBAR, mat("BotaoVerde", (0.05, 0.6, 0.1), 0.3))):
        cyl("Botao", (-0.13 + i * 0.13, -0.33, 1.04), 0.04, 0.03, bm, (math.radians(90), 0, 0))
    box("TelaPeito", (0, -0.33, 0.84), (0.16, 0.015, 0.07),
        mat("Tela", col("detalhe", (0.1, 0.8, 0.9)), 0.2), 0.008)
    box("CintoRobo", (0, 0, 0.60), (0.38, 0.29, 0.06), SECUNDARIA, 0.02)
    cyl("Fivela", (0, -0.30, 0.60), 0.055, 0.03, DETALHE, (math.radians(90), 0, 0))
    for s in (1, -1):
        sphere("Ombro", (s * 0.47, 0, 1.16), (0.14, 0.14, 0.14), SECUNDARIA)
        torus("AnelOmbro", (s * 0.52, 0, 1.04), 0.095, 0.024, DETALHE)
        cyl("BracoSup", (s * 0.55, 0, 0.92), 0.085, 0.38, MEIO, (0, 0, math.radians(8 * s)))
        sphere("Cotovelo", (s * 0.58, 0, 0.72), (0.09, 0.09, 0.09), DETALHE)
        cyl("BracoInf", (s * 0.60, 0, 0.52), 0.075, 0.34, TOPO, (0, 0, math.radians(4 * s)))
        for a in (-25, 0, 25):
            cone("GarraRobo", (s * 0.62 + math.sin(math.radians(a)) * 0.07, 0, 0.30),
                 0.028, 0.16, CROMO, (0, math.radians(180 + a * 0.4), 0))
        cyl("PernaRobo", (s * 0.20, 0, 0.32), 0.11, 0.44, BASEC)
        torus("AnelTornozelo", (s * 0.20, 0, 0.16), 0.115, 0.024, DETALHE)
        sphere("Joelho", (s * 0.20, -0.09, 0.34), (0.09, 0.055, 0.09), DETALHE)
        box("PeRobo", (s * 0.20, -0.06, 0.06), (0.16, 0.24, 0.06), SECUNDARIA, 0.03)
        box("SolaRobo", (s * 0.20, -0.06, 0.015), (0.165, 0.245, 0.018), ESCURA, 0.008)
    box("MochilaRobo", (0, 0.36, 0.98), (0.30, 0.10, 0.34), SECUNDARIA, 0.04)
    for sx in (0.16, -0.16):
        cyl("TanqueCostas", (sx, 0.42, 1.02), 0.07, 0.44, DETALHE)



def build_dinossauro():
    # T-rex-ish profile along X, head at +X, green principal
    sphere("CorpoDino", (-0.05, 0, 0.88), (0.72, 0.40, 0.46), PRINCIPAL)
    sphere("PeitoDino", (0.42, 0, 0.92), (0.40, 0.34, 0.40), PRINCIPAL)
    sphere("BarrigaDino", (0.05, 0, 0.64), (0.56, 0.33, 0.32), SECUNDARIA)
    for (px, py, pz, ps) in ((-0.35, 0.36, 1.02, 0.15), (0.22, -0.37, 0.94, 0.12),
                             (-0.05, 0.38, 0.74, 0.10), (-0.55, -0.33, 0.90, 0.11)):
        sphere("ManchaDino", (px, py, pz), (ps, ps * 0.28, ps * 0.8), EXTRA)
    # back plates in detail color, bigger over the hips
    for i in range(7):
        px = 0.58 - i * 0.23
        pz = 1.30 - abs(i - 3) * 0.06
        scale_about(cone("PlacaCostas", (px, 0, pz), 0.115,
                         0.34 - abs(i - 3) * 0.035, DETALHE,
                         (0, math.radians(-14), 0)),
                    (px, 0, pz), (1.0, 0.32, 1.0))
    # neck + tapered head (profile) + jaw + teeth
    tube("PescocoDino", (0.42, 0, 0.95), (0.82, 0, 1.28), 0.25, PRINCIPAL, r2=0.21)
    profile("CabecaDino", [(0.72, 1.22), (0.78, 1.58), (1.05, 1.70),
                           (1.42, 1.58), (1.62, 1.40), (1.58, 1.26),
                           (1.20, 1.20)], 0.24, PRINCIPAL, bevel=0.05, taper=0.78)
    profile("Mandibula", [(0.86, 1.20), (1.52, 1.18), (1.58, 1.08),
                          (1.05, 1.04)], 0.19, SECUNDARIA, bevel=0.035, taper=0.8)
    sphere("LinguaDino", (1.38, 0, 1.16), (0.14, 0.09, 0.035),
           mat("RosaDino", (0.72, 0.22, 0.32), 0.45))
    for i in range(7):
        for sy in (0.15, -0.15):
            cone("Dente", (1.08 + i * 0.075, sy, 1.20), 0.020, 0.085, BRANCO,
                 (0, math.radians(180), 0))
        cone("DenteBaixo", (1.12 + i * 0.075, 0.12, 1.17), 0.016, 0.06, BRANCO)
        cone("DenteBaixo", (1.12 + i * 0.075, -0.12, 1.17), 0.016, 0.06, BRANCO)
    for sy in (0.21, -0.21):
        sphere("CristaOlho", (1.02, sy, 1.62), (0.13, 0.06, 0.07), EXTRA)
        sphere("OlhoDinoBranco", (1.04, sy, 1.55), (0.068, 0.045, 0.068), BRANCO)
        sphere("OlhoDino", (1.08, sy * 1.06, 1.55), (0.036, 0.028, 0.036), ESCURA)
        sphere("BrilhoOlhoDino", (1.10, sy * 1.10, 1.58), (0.013, 0.01, 0.013), BRANCO)
        sphere("Narina", (1.54, sy * 0.42, 1.46), (0.028, 0.028, 0.028), ESCURA)
        sphere("BochechaDino", (0.92, sy * 1.05, 1.34), (0.10, 0.04, 0.09), SECUNDARIA)
    # smooth tapering tail: overlapping segments, no steps
    tail = [((-0.60, 0, 0.90), 0.30), ((-0.95, 0, 0.82), 0.24),
            ((-1.30, 0, 0.73), 0.185), ((-1.62, 0, 0.65), 0.135),
            ((-1.90, 0, 0.58), 0.09)]
    for (loc, r) in tail:
        sphere("RaboDino", loc, (r * 1.5, r, r), PRINCIPAL)
    cone("PontaRaboDino", (-2.12, 0, 0.55), 0.075, 0.34, PRINCIPAL,
         (0, math.radians(100), 0))
    # big hind legs: thigh + shin + foot + claws, tiny arms
    for sy in (0.27, -0.27):
        sphere("CoxaDino", (-0.22, sy, 0.52), (0.26, 0.17, 0.34), PRINCIPAL)
        cyl("CanelaDino", (-0.10, sy, 0.18), 0.115, 0.36, PRINCIPAL, r2=0.09)
        sphere("PeDino", (0.03, sy, 0.055), (0.21, 0.13, 0.06), SECUNDARIA)
        for i in range(3):
            cone("GarraDino", (0.26, sy + (i - 1) * 0.085, 0.04), 0.028, 0.13, BRANCO,
                 (0, math.radians(100), 0))
        tube("Bracinho", (0.50, sy * 0.82, 0.80), (0.68, sy * 0.88, 0.60), 0.052, PRINCIPAL, r2=0.04)
        for i in range(2):
            cone("GarraBracinho", (0.72, sy * 0.88 + (i - 0.5) * 0.05, 0.54), 0.015, 0.07,
                 BRANCO, (0, math.radians(150), 0))

def build_casa():
    # walls = base/middle region, roof = top region, front faces -Y
    sobrado = SUB == "sobrado"
    wh = 0.94 if sobrado else 0.62       # wall half-height
    rz = 2 * wh - 0.02                   # roof base height
    box("Paredes", (0, 0, wh), (0.85, 0.68, wh), MEIO, 0.03)
    if sobrado:  # floor band between storeys
        box("LajeEntreAndares", (0, 0, 0.94), (0.88, 0.71, 0.045), BRANCO, 0.015)
    box("Fundacao", (0, 0, 0.07), (0.90, 0.73, 0.08), BASEC, 0.02)
    roof_prism("Telhado", (0, 0, rz), 1.02, 0.86, 0.62, TOPO)
    telha_m = mat("TelhaLinhaCor",
                  tuple(c * 0.55 for c in col("regiao_topo", (0.5, 0.15, 0.08))),
                  0.8, 0.0, "roof", 2.0)
    cyl("Cumeeira", (0, 0, rz + 0.64), 0.055, 2.06, telha_m, (0, math.radians(90), 0))
    for i in range(5):  # roof tile lines front slope
        t = i / 4
        box("TelhaLinha", (0, -0.80 + t * 0.72, rz + 0.08 + t * 0.52),
            (1.0, 0.03, 0.018), telha_m, 0.006, rot=(math.radians(-36), 0, 0))
    for sy in (0.88, -0.88):  # gutters + downspouts
        cyl("Calha", (0, sy, rz + 0.02), 0.035, 2.05, BRANCO, (0, math.radians(90), 0))
        cyl("Condutor", (0.92, sy, rz / 2), 0.026, rz, BRANCO)
    box("Chamine", (0.55, 0.18, rz + 0.56), (0.13, 0.13, 0.34), BASEC, 0.02)
    box("ChamineTopo", (0.55, 0.18, rz + 0.76), (0.16, 0.16, 0.05), ESCURA, 0.015)
    # door + frame + knob + steps + porch roof
    box("MolduraPorta", (0, -0.685, 0.52), (0.24, 0.03, 0.52), BRANCO, 0.015)
    box("Porta", (0, -0.70, 0.50), (0.19, 0.025, 0.47), DETALHE, 0.012)
    box("JanelaPorta", (0, -0.72, 0.78), (0.11, 0.015, 0.14), VIDRO, 0.008)
    sphere("MacanetaCasa", (0.13, -0.74, 0.50), (0.035, 0.035, 0.035), DETALHE)
    box("Marquise", (0, -0.82, 1.10), (0.38, 0.20, 0.035), TOPO, 0.015,
        rot=(math.radians(14), 0, 0))
    box("Degrau1", (0, -0.84, 0.10), (0.34, 0.18, 0.10), BASEC, 0.02)
    box("Degrau2", (0, -0.98, 0.04), (0.38, 0.16, 0.045), BASEC, 0.015)
    # windows front + sides with frames, cross bars, shutters, sills
    def janela(x, y, z, ry=0):
        box("MolduraJanela", (x, y, z), (0.20, 0.03, 0.24), BRANCO, 0.012,
            rot=(0, 0, ry))
        box("VidroJanela", (x, y - 0.012 if ry == 0 else y, z),
            (0.16, 0.035, 0.20), VIDRO, 0.008, rot=(0, 0, ry))
        box("CruzV", (x, y - 0.03 if ry == 0 else y, z), (0.018, 0.02, 0.20), BRANCO, 0.005,
            rot=(0, 0, ry))
        box("CruzH", (x, y - 0.03 if ry == 0 else y, z), (0.16, 0.02, 0.018), BRANCO, 0.005,
            rot=(0, 0, ry))
    janela(-0.52, -0.685, 0.78)
    janela(0.52, -0.685, 0.78)
    if sobrado:  # second-storey windows + balcony over the door
        janela(-0.52, -0.685, 1.42)
        janela(0.52, -0.685, 1.42)
        janela(0.0, -0.685, 1.42)
        box("Sacada", (0, -0.82, 1.16), (0.34, 0.16, 0.035), BASEC, 0.012)
        for bx in (-0.30, -0.15, 0.0, 0.15, 0.30):
            cyl("GradeSacada", (bx, -0.96, 1.32), 0.014, 0.30, ESCURA)
        tube("CorrimaoSacada", (-0.32, -0.96, 1.48), (0.32, -0.96, 1.48),
             0.018, ESCURA)
    for wx in (-0.52, 0.52):
        box("Floreira", (wx, -0.76, 0.50), (0.22, 0.07, 0.06), DETALHE, 0.015)
        for fx in (-0.13, 0.0, 0.13):
            sphere("FlorJanela", (wx + fx, -0.78, 0.58), (0.055, 0.05, 0.05),
                   VERDE_CLARO if fx else VERMELHO)
    for sx in (-0.78, -0.26, 0.26, 0.78):
        box("Persiana", (sx, -0.69, 0.78), (0.09, 0.02, 0.24), SECUNDARIA, 0.01)
    for sx in (0.855, -0.855):
        for wz in ((0.78, 1.42) if sobrado else (0.78,)):
            box("JanelaLateral", (sx, 0, wz), (0.025, 0.20, 0.24), VIDRO, 0.01)
            box("MolduraLateral", (sx, 0, wz), (0.02, 0.24, 0.28), BRANCO, 0.01)
    cyl("JanelaSotao", (0, -0.60, rz + 0.20), 0.13, 0.05, VIDRO, (math.radians(90), 0, 0))
    torus("MolduraSotao", (0, -0.62, rz + 0.20), 0.13, 0.025, BRANCO, (math.radians(90), 0, 0))
    # stepping-stone path + railed fence + clustered bushes
    for i in range(4):
        cyl("PedraCaminho", ((0.05 if i % 2 else -0.05), -1.08 - i * 0.30, 0.018),
            0.20, 0.026, BASEC)
    for sx in (-0.95, -0.70, 0.70, 0.95):
        box("Cerca", (sx, -1.05, 0.22), (0.035, 0.02, 0.24), BRANCO, 0.008)
        sphere("CercaTopo", (sx, -1.05, 0.47), (0.045, 0.035, 0.045), BRANCO)
    for cx in (-0.825, 0.825):
        for dz in (0.16, 0.34):
            box("CercaTrilho", (cx, -1.05, dz), (0.15, 0.018, 0.035), BRANCO, 0.008)
    for sx in (-0.68, 0.68):
        sphere("Arbusto", (sx, -0.80, 0.24), (0.25, 0.21, 0.23), VERDE)
        sphere("Arbusto", (sx + 0.16, -0.86, 0.17), (0.17, 0.15, 0.16), VERDE_CLARO)
        sphere("Arbusto", (sx - 0.15, -0.84, 0.18), (0.16, 0.14, 0.15), VERDE_CLARO)
        for (fx, fz) in ((0.10, 0.38), (-0.12, 0.32), (0.02, 0.24)):
            sphere("FlorArbusto", (sx + fx, -0.98, fz), (0.042, 0.042, 0.042), VERMELHO)



def build_arvore():
    # tapered trunk with flare + branches reaching into the canopy
    cyl("Tronco", (0, 0, 0.62), 0.20, 1.25, BASEC, r2=0.11)
    cone("BaseTronco", (0, 0, 0.14), 0.30, 0.30, BASEC)
    for i in range(5):  # roots hugging the ground
        a = i * math.radians(72) + 0.4
        tube("Raiz", (math.cos(a) * 0.10, math.sin(a) * 0.10, 0.20),
             (math.cos(a) * 0.46, math.sin(a) * 0.46, 0.03), 0.055, BASEC, r2=0.025)
    branches = [((0.55, 0.15, 1.80), 0.06), ((-0.55, -0.10, 1.90), 0.055),
                ((0.15, -0.50, 2.0), 0.05), ((-0.20, 0.45, 2.10), 0.045),
                ((0.0, 0.0, 2.30), 0.05), ((0.42, -0.35, 1.70), 0.04),
                ((-0.45, 0.32, 1.68), 0.04)]
    for (p2, r) in branches:
        tube("Galho", (0, 0, 1.18), p2, r + 0.02, BASEC, r2=r * 0.6)
    # canopy: many overlapping clusters, varied size/tone, less lollipop
    import random
    rng = random.Random(7)
    greens = [TOPO, PRINCIPAL, SECUNDARIA, VERDE, VERDE_CLARO]
    canopy = [(0, 0, 2.18, 0.72), (0.58, 0.16, 1.90, 0.48),
              (-0.58, -0.10, 1.98, 0.50), (0.16, -0.52, 2.02, 0.46),
              (-0.24, 0.48, 2.28, 0.44), (0.34, 0.42, 2.46, 0.40),
              (-0.38, -0.40, 2.36, 0.38), (0, 0, 2.68, 0.48),
              (0.72, -0.28, 2.18, 0.34), (-0.74, 0.24, 2.22, 0.34),
              (0.10, 0.62, 2.05, 0.33), (-0.08, -0.66, 2.28, 0.33)]
    for i, (x, y, z, sc) in enumerate(canopy):
        sphere("Copa", (x, y, z), (sc, sc * 0.92, sc * 0.86), greens[i % len(greens)])
    for i in range(26):  # small leaf tufts breaking the smooth outline
        a = rng.uniform(0, 6.28); b = rng.uniform(-0.9, 1.2)
        r = rng.uniform(0.62, 0.92)
        sc = rng.uniform(0.13, 0.22)
        sphere("TufoFolha", (math.cos(a) * r, math.sin(a) * r * 0.9,
                             2.22 + math.sin(b) * 0.62),
               (sc, sc * 0.9, sc * 0.85), greens[rng.randrange(len(greens))])
    # fruits tucked on the canopy surface, with tiny stems
    for i in range(14):
        a = rng.uniform(0, 6.28); b = rng.uniform(-0.6, 0.9)
        r = rng.uniform(0.70, 0.88)
        fx, fy = math.cos(a) * r, math.sin(a) * r * 0.9 - 0.10
        fz = 2.18 + math.sin(b) * 0.58
        sphere("Fruta", (fx, fy, fz), (0.06, 0.06, 0.06), DETALHE)
        cyl("CabinhoFruta", (fx, fy, fz + 0.07), 0.012, 0.05, MARROM)
    # grass mound with tufts + flowers + stones
    cyl("Grama", (0, 0, 0.03), 0.85, 0.06, VERDE)
    for i in range(14):
        a = rng.uniform(0, 6.28); r = rng.uniform(0.35, 0.78)
        cone("TufoGrama", (math.cos(a) * r, math.sin(a) * r, 0.11),
             0.05, 0.14, VERDE_CLARO if i % 2 else VERDE)
    for i in range(8):
        a = i * math.radians(45) + 0.3
        sphere("Florzinha", (math.cos(a) * 0.68, math.sin(a) * 0.68, 0.10),
               (0.045, 0.045, 0.045), EXTRA if i % 2 else BRANCO)
    sphere("Pedra", (0.55, -0.45, 0.08), (0.16, 0.13, 0.09), DETALHE)
    sphere("Pedra2", (-0.62, 0.30, 0.06), (0.11, 0.09, 0.07), DETALHE)

def build_guitarra():
    # acoustic guitar standing, front faces -Y, body=base, neck=top
    # figure-8 body: wide lower bout, pinched waist, smaller upper bout
    sphere("CorpoBaixo", (0, 0, 0.50), (0.52, 0.17, 0.50), BASEC)
    sphere("CorpoAlto", (0, 0, 1.14), (0.39, 0.16, 0.38), BASEC)
    sphere("Cintura", (0, 0, 0.84), (0.40, 0.165, 0.30), BASEC)
    sphere("TampoBaixo", (0, -0.09, 0.50), (0.48, 0.10, 0.46), MEIO)
    sphere("TampoAlto", (0, -0.09, 1.14), (0.35, 0.095, 0.34), MEIO)
    sphere("TampoCintura", (0, -0.09, 0.84), (0.36, 0.10, 0.27), MEIO)
    cyl("BocaViolao", (0, -0.185, 1.10), 0.155, 0.05, ESCURA, (math.radians(90), 0, 0))
    torus("Roseta", (0, -0.20, 1.10), 0.185, 0.026, DETALHE, (math.radians(90), 0, 0))
    torus("RosetaInterna", (0, -0.20, 1.10), 0.155, 0.012, EXTRA, (math.radians(90), 0, 0))
    sphere("Escudo", (0.22, -0.175, 0.86), (0.15, 0.025, 0.20), SECUNDARIA)
    box("Cavalete", (0, -0.20, 0.52), (0.20, 0.03, 0.055), ESCURA, 0.01)
    box("Rastilho", (0, -0.215, 0.545), (0.16, 0.012, 0.014), BRANCO, 0.004)
    for i in range(6):
        sphere("PinoCorda", (-0.10 + i * 0.04, -0.225, 0.50), (0.014, 0.014, 0.014), BRANCO)
    # neck heel joining body + neck + fretboard + frets + headstock
    sphere("SaltoBraco", (0, 0.02, 1.42), (0.10, 0.10, 0.14), TOPO)
    box("BracoViolao", (0, -0.02, 1.92), (0.082, 0.065, 0.56), TOPO, 0.02)
    box("Escala", (0, -0.095, 1.90), (0.072, 0.022, 0.60), ESCURA, 0.01)
    box("EscalaCorpo", (0, -0.16, 1.36), (0.072, 0.02, 0.10), ESCURA, 0.008)
    for i in range(9):
        box("Traste", (0, -0.118, 1.44 + i * 0.11), (0.072, 0.008, 0.011), CROMO, 0.003)
    for i in range(4):
        sphere("Marcador", (0, -0.12, 1.58 + i * 0.22), (0.017, 0.008, 0.017), BRANCO)
    box("Pestana", (0, -0.10, 2.46), (0.075, 0.02, 0.016), BRANCO, 0.004)
    box("MaoViolao", (0, 0.0, 2.66), (0.105, 0.055, 0.19), TOPO, 0.02,
        rot=(math.radians(-10), 0, 0))
    box("MaoFrente", (0, -0.055, 2.66), (0.09, 0.015, 0.17), SECUNDARIA, 0.008,
        rot=(math.radians(-10), 0, 0))
    for i in range(3):
        for sg in (1, -1):
            cyl("Tarraxa", (sg * 0.13, 0.0, 2.54 + i * 0.12), 0.02, 0.07, CROMO,
                (0, 0, math.radians(90)))
            sphere("BotaoTarraxa", (sg * 0.185, 0.0, 2.54 + i * 0.12),
                   (0.032, 0.024, 0.042), BRANCO)
    for i in range(6):
        x = -0.055 + i * 0.022
        tube("Corda", (x * 1.6, -0.23, 0.52), (x, -0.13, 2.46), 0.0042, CROMO)
    cyl("BotaoAlca", (0, 0, 0.02), 0.028, 0.05, DETALHE)

# ---- rodada 5: new categories (caminhao/onibus, trem, helicoptero,
# foguete, sofa, tenis) + animal peixe/cavalo branches ----
def _wheel_v(x, y, z, r, width=0.09):
    torus("PneuVeiculo", (x, y, z), r - 0.04, 0.05, ESCURA,
          (math.radians(90), 0, 0))
    cyl("DiscoVeiculo", (x, y, z), r * 0.62, width, ESCURA,
        (math.radians(90), 0, 0))
    torus("AroVeiculo", (x, y + (0.045 if y > 0 else -0.045), z),
          r * 0.55, 0.024, CROMO, (math.radians(90), 0, 0))
    cyl("CuboVeiculo", (x, y + (0.05 if y > 0 else -0.05), z), 0.045,
        0.05, CROMO, (math.radians(90), 0, 0))
    for i in range(6):
        a = i * math.radians(60)
        cyl("ParafusoVeiculo",
            (x + math.cos(a) * r * 0.34,
             y + (0.055 if y > 0 else -0.055), z + math.sin(a) * r * 0.34),
            0.014, 0.02, ESCURA, (math.radians(90), 0, 0))


def build_caminhao():
    body = pmat("CarroceriaCor", "carroceria", "paint", PRINCIPAL, 0.3, 0.3)
    glass = pmat("VidroCor", "vidro", "glass", VIDRO, 0.08, 0.6)
    head_m = pmat("FarolCor", "farol", "glass", BRANCO, 0.2)
    L = 2.7
    wr = clamp(MED.get("roda_dir", {}).get("diam_w", 0.17) * L / 2, 0.19, 0.30)
    wx_f = clamp((MED.get("roda_dir", {}).get("cx", 0.82) - 0.5) * L, 0.75, 1.12)
    wx_r = clamp((MED.get("roda_esq", {}).get("cx", 0.18) - 0.5) * L, -1.12, -0.70)
    if SUB == "onibus":
        # one tall rounded box, window row, windshield, door, stripe
        soft_box("OnibusCorpo", (0, 0, 0.86), (L / 2, 0.47, 0.58), body, power=0.62)
        soft_box("OnibusTeto", (0, 0, 1.42), (L / 2 - 0.08, 0.42, 0.07), body, power=0.6)
        box("OnibusSaia", (0, 0, 0.30), (L / 2 - 0.04, 0.475, 0.10), SECUNDARIA, 0.03)
        for sy in (0.478, -0.478):
            for i in range(6):
                box("JanelaOnibus", (-1.02 + i * 0.40, sy, 1.08),
                    (0.155, 0.012, 0.20), glass, 0.02)
            box("FaixaOnibus", (0, sy, 0.66), (L / 2 - 0.10, 0.012, 0.07), EXTRA, 0.01)
            box("PortaOnibus", (1.02, sy, 0.72), (0.17, 0.014, 0.42), glass, 0.015)
        box("ParaBrisaOnibus", (L / 2 - 0.015, 0, 1.10), (0.03, 0.40, 0.30), glass, 0.02)
        box("GradeOnibus", (L / 2 - 0.01, 0, 0.52), (0.035, 0.30, 0.16), ESCURA, 0.02)
        for sy in (0.33, -0.33):
            soft_box("FarolOnibus", (L / 2 - 0.01, sy, 0.52), (0.035, 0.10, 0.075), head_m)
            soft_box("LanternaOnibus", (-L / 2 + 0.01, sy, 0.62), (0.035, 0.09, 0.16), VERMELHO)
            tube("HasteRetrovisorOnibus", (L / 2 - 0.12, sy * 1.25, 1.28),
                 (L / 2 + 0.02, sy * 1.45, 1.22), 0.02, ESCURA)
            soft_box("RetrovisorOnibus", (L / 2 + 0.03, sy * 1.48, 1.14),
                     (0.035, 0.03, 0.11), ESCURA)
        box("PlacaOnibus", (L / 2 + 0.01, 0, 0.30), (0.015, 0.15, 0.05), BRANCO, 0.005)
        for sx in (wx_f, wx_r):
            for sy in (0.46, -0.46):
                arc_panel("ArcoRodaOnibus", (sx, sy * 1.03, wr), wr + 0.04,
                          0.06, 0.03, -10, 190, body)
                _wheel_v(sx, sy, wr, wr)
    else:  # bau: cargo box + separate lower cab
        box("BauCarga", (-0.42, 0, 0.98), (0.92, 0.48, 0.60), mat("BauCor", col("regiao_esquerda", col("principal", (0.8,0.8,0.8))), 0.4, 0.1, "paint", 2.0), 0.035)
        box("BauTeto", (-0.42, 0, 1.60), (0.94, 0.50, 0.035), SECUNDARIA, 0.015)
        for sy in (0.487, -0.487):
            for i in range(7):  # cargo panel ribs
                box("NervoBau", (-1.22 + i * 0.27, sy, 0.98),
                    (0.018, 0.010, 0.54), SECUNDARIA, 0.006)
            box("FaixaBau", (-0.42, sy, 0.62), (0.88, 0.012, 0.08), EXTRA, 0.01)
        box("PortaBau", (-1.36, 0, 0.98), (0.03, 0.44, 0.56), SECUNDARIA, 0.02)
        box("PortaBauLinha", (-1.385, 0, 0.98), (0.012, 0.012, 0.52), ESCURA, 0.004)
        # cab: profile with sloped windshield + hood step
        profile("CabineCaminhao", [
            (0.52, 0.30), (0.52, 1.28), (0.72, 1.36), (1.02, 1.34),
            (1.22, 0.92), (1.34, 0.88), (1.36, 0.34), (1.10, 0.26),
            (0.72, 0.26)], 0.44, EXTRA if PEC.get("carroceria") else body,
            bevel=0.04, taper=0.88)
        for sy in (0.45, -0.45):
            box("JanelaCabine", (0.86, sy, 1.12), (0.24, 0.012, 0.17), glass, 0.02)
            box("LinhaPortaCaminhao", (0.62, sy * 1.01, 0.72),
                (0.012, 0.008, 0.40), ESCURA, 0.004)
            box("MacanetaCaminhao", (0.70, sy * 1.02, 0.92),
                (0.06, 0.012, 0.018), CROMO, 0.006)
            tube("HasteRetrovisorCaminhao", (1.10, sy * 0.95, 1.22),
                 (1.22, sy * 1.18, 1.18), 0.018, ESCURA)
            soft_box("RetrovisorCaminhao", (1.23, sy * 1.20, 1.10),
                     (0.035, 0.028, 0.10), ESCURA)
            box("EstriboCaminhao", (0.82, sy * 1.06, 0.34),
                (0.26, 0.05, 0.025), ESCURA, 0.01)
        box("ParaBrisaCaminhao", (1.14, 0, 1.13), (0.035, 0.38, 0.22), glass,
            0.015, rot=(0, math.radians(-24), 0))
        box("GradeCaminhao", (1.36, 0, 0.58), (0.04, 0.32, 0.20), ESCURA, 0.02)
        for dz in (-0.06, 0.0, 0.06):
            box("GradeFileteCaminhao", (1.39, 0, 0.58 + dz),
                (0.015, 0.29, 0.016), CROMO, 0.005)
        for sy in (0.34, -0.34):
            soft_box("FarolCaminhao", (1.36, sy, 0.62), (0.04, 0.09, 0.07), head_m)
            soft_box("LanternaCaminhao", (-1.37, sy, 0.48), (0.03, 0.08, 0.10), VERMELHO)
        box("ParaChoqueCaminhao", (1.34, 0, 0.30), (0.07, 0.46, 0.08), SECUNDARIA, 0.02)
        box("PlacaCaminhao", (1.42, 0, 0.30), (0.012, 0.15, 0.05), BRANCO, 0.005)
        box("ChassiCaminhao", (0, 0, 0.34), (1.30, 0.36, 0.07), ESCURA, 0.02)
        cyl("TanqueCombustivel", (0.30, 0.42, 0.42), 0.14, 0.55, CROMO,
            (0, math.radians(90), 0))
        for sx in (wx_f, wx_r, wx_r + 0.52):
            for sy in (0.46, -0.46):
                _wheel_v(sx, sy, wr, wr)
        for sy in (0.46, -0.46):
            box("ParaBarro", (wx_r - wr - 0.06, sy, 0.28),
                (0.025, 0.10, 0.24), ESCURA, 0.01)
    padrao_flancos(-L / 2 + 0.15, L / 2 - 0.15, 0.492, 0.45, 1.25)


def build_trem():
    body = mat("VagaoCor", col("principal",(0.8,0.8,0.8)), 0.3, 0.3, "paint", 2.0)
    glass = pmat("VidroCor", "vidro", "glass", VIDRO, 0.08, 0.6)
    head_m = pmat("FarolCor", "farol", "glass", BRANCO, 0.2)
    L = 3.0
    soft_box("Vagao", (0, 0, 0.88), (L / 2, 0.46, 0.52), body, power=0.66)
    soft_box("TetoTrem", (0, 0, 1.40), (L / 2 - 0.10, 0.40, 0.07), mat("TetoTremCor", (0.45,0.47,0.5), 0.5, 0.2, "metal", 1.0), power=0.6)
    box("SaiaTrem", (0, 0, 0.40), (L / 2 - 0.05, 0.47, 0.10), ESCURA, 0.03)
    for sy in (0.468, -0.468):
        for i in range(7):
            box("JanelaTrem", (-1.20 + i * 0.40, sy, 1.05),
                (0.145, 0.012, 0.19), glass, 0.025)
        box("FaixaTrem", (0, sy, 0.68), (L / 2 - 0.08, 0.012, 0.09), EXTRA, 0.01)
        for dx in (-0.62, 0.62):  # sliding doors with windows
            box("PortaTrem", (dx, sy, 0.82), (0.19, 0.014, 0.44), SECUNDARIA, 0.015)
            box("PortaTremJanela", (dx, sy * 1.005, 1.02),
                (0.13, 0.010, 0.16), glass, 0.02)
            box("PortaTremLinha", (dx, sy * 1.01, 0.82),
                (0.010, 0.008, 0.42), ESCURA, 0.004)
    box("ParaBrisaTrem", (L / 2 - 0.02, 0, 1.08), (0.035, 0.36, 0.26), glass, 0.02)
    box("FrenteTrem", (L / 2 - 0.01, 0, 0.62), (0.04, 0.42, 0.30), EXTRA, 0.02)
    for sy in (0.28, -0.28):
        cyl("FarolTrem", (L / 2 + 0.02, sy, 0.72), 0.065, 0.04, head_m,
            (0, math.radians(90), 0))
        cyl("LanternaTrem", (-L / 2 - 0.01, sy, 0.72), 0.05, 0.04, VERMELHO,
            (0, math.radians(90), 0))
    box("EngateTrem", (L / 2 + 0.10, 0, 0.38), (0.12, 0.07, 0.07), ESCURA, 0.02)
    # pantograph on the roof
    for sx in (-0.28, 0.28):
        tube("Pantografo", (sx, -0.20, 1.46), (0, 0, 1.72), 0.018, ESCURA)
        tube("Pantografo", (sx, 0.20, 1.46), (0, 0, 1.72), 0.018, ESCURA)
    tube("PantografoTopo", (0, -0.34, 1.74), (0, 0.34, 1.74), 0.02, ESCURA)
    for i in range(3):
        box("ArCondicionadoTrem", (-0.9 + i * 0.9, 0, 1.49),
            (0.26, 0.22, 0.035), SECUNDARIA, 0.02)
    # bogies: frame + 2 axles each, steel wheels
    for bx in (0.95, -0.95):
        box("TruqueTrem", (bx, 0, 0.30), (0.42, 0.40, 0.09), ESCURA, 0.02)
        for dx in (-0.26, 0.26):
            cyl("EixoTrem", (bx + dx, 0, 0.19), 0.035, 0.86, CROMO,
                (math.radians(90), 0, 0))
            for sy in (0.42, -0.42):
                cyl("RodaTrem", (bx + dx, sy, 0.19), 0.19, 0.07, ESCURA,
                    (math.radians(90), 0, 0))
                torus("AroRodaTrem", (bx + dx, sy * 1.09, 0.19), 0.12, 0.02,
                      CROMO, (math.radians(90), 0, 0))


def build_helicoptero():
    cabin_m = pmat("CabineCor", "cabine", "paint", PRINCIPAL, 0.28, 0.35)
    glass = pmat("VidroCor", "vidro", "glass", VIDRO, 0.08, 0.6)
    # cabin: egg profile, glass nose, engine deck
    profile("CabineHelicoptero", [
        (-0.72, 0.58), (-0.78, 1.02), (-0.48, 1.40), (0.22, 1.50),
        (0.68, 1.28), (0.84, 0.92), (0.72, 0.56), (0.20, 0.42),
        (-0.42, 0.44)], 0.40, cabin_m, bevel=0.05, taper=0.86)
    profile("VidroHelicoptero", [
        (0.18, 0.78), (0.30, 1.38), (0.62, 1.26), (0.80, 0.94),
        (0.66, 0.66), (0.34, 0.62)], 0.345, glass, bevel=0.04, taper=0.84)
    soft_box("MotorHelicoptero", (-0.18, 0, 1.52), (0.42, 0.30, 0.12),
             SECUNDARIA, power=0.6)
    for sy in (0.20, -0.20):
        cyl("EscapamentoHelicoptero", (-0.58, sy, 1.50), 0.065, 0.22, ESCURA,
            (0, math.radians(90), 0))
        box("PortaHelicoptero", (-0.12, sy * 2.02, 0.98),
            (0.30, 0.010, 0.42), cabin_m, 0.02)
        box("PortaHelicopteroLinha", (-0.42, sy * 2.04, 0.98),
            (0.012, 0.008, 0.40), ESCURA, 0.004)
        box("JanelaHelicoptero", (-0.05, sy * 2.04, 1.16),
            (0.22, 0.010, 0.17), glass, 0.02)
        box("FaixaHelicoptero", (0.02, sy * 2.03, 0.66),
            (0.52, 0.012, 0.07), EXTRA, 0.01)
    # tail boom + fin + tail rotor + stabilizer
    tube("CaudaHelicoptero", (-0.50, 0, 1.02), (-1.72, 0, 1.18), 0.13,
         cabin_m, r2=0.055)
    profile("LemeHelicoptero", [
        (-1.86, 0.82), (-1.80, 1.52), (-1.62, 1.56), (-1.58, 1.16),
        (-1.64, 0.84)], 0.035, EXTRA, bevel=0.02, taper=0.9)
    flat_panel("EstabilizadorHelicoptero",
               [(-1.55, -0.42), (-1.28, -0.40), (-1.30, 0.40), (-1.55, 0.42)],
               1.06, 0.035, cabin_m, bevel=0.012)
    cyl("EixoRotorCauda", (-1.72, 0.07, 1.20), 0.045, 0.12, ESCURA,
        (math.radians(90), 0, 0))
    for i in range(2):
        box("PaRotorCauda", (-1.72, 0.14, 1.20), (0.045, 0.012, 0.30),
            ESCURA, 0.008, rot=(math.radians(90 * i + 25), 0, 0))
    # main rotor: mast, hub, 4 long blades with colored tips
    cyl("MastroRotor", (-0.05, 0, 1.68), 0.045, 0.22, ESCURA)
    sphere("CuboRotor", (-0.05, 0, 1.80), (0.11, 0.11, 0.07), SECUNDARIA)
    for i in range(4):
        a = math.radians(22 + i * 90)
        dx, dy = math.cos(a), math.sin(a)
        box("PaRotor", (-0.05 + dx * 0.95, dy * 0.95, 1.82),
            (0.95, 0.065, 0.014), ESCURA, 0.008, rot=(0, 0, a))
        box("PontaPaRotor", (-0.05 + dx * 1.82, dy * 1.82, 1.82),
            (0.10, 0.068, 0.016), EXTRA, 0.008, rot=(0, 0, a))
    # skids with struts
    for sy in (0.42, -0.42):
        tube("PatimHelicoptero", (-0.72, sy, 0.10), (0.72, sy, 0.10),
             0.032, ESCURA)
        tube("PatimPonta", (0.72, sy, 0.10), (0.92, sy, 0.24), 0.030, ESCURA)
        for sx in (-0.42, 0.42):
            tube("SuportePatim", (sx, sy * 0.55, 0.48), (sx, sy, 0.12),
                 0.028, SECUNDARIA)
    cyl("FarolHelicoptero", (0.80, 0, 0.72), 0.06, 0.05, BRANCO,
        (0, math.radians(90), 0))
    padrao_flancos(-0.55, 0.62, 0.412, 0.55, 1.35)


def build_foguete():
    body_m = pmat("CorpoCor", "corpo", "paint", BRANCO, 0.3, 0.25)
    fin_m = pmat("AletaCor", "aleta", "paint", EXTRA, 0.35, 0.2)
    win_m = pmat("JanelaCor", "janela", "glass", VIDRO, 0.1, 0.5)
    # lathed body: rounded base, straight tube, ogive nose
    lathe("CorpoFoguete", (0, 0, 0), [
        (0.001, 0.42), (0.30, 0.42), (0.38, 0.55), (0.40, 0.90),
        (0.40, 1.85), (0.37, 2.20), (0.28, 2.52), (0.15, 2.78),
        (0.001, 2.95)], body_m, segments=36)
    lathe("BicoFoguete", (0, 0, 0), [
        (0.365, 2.18), (0.285, 2.52), (0.155, 2.78), (0.001, 2.95)],
        fin_m, segments=36)
    torus("AnelFoguete", (0, 0, 1.02), 0.405, 0.035, fin_m)
    torus("AnelFogueteTopo", (0, 0, 2.02), 0.40, 0.028, SECUNDARIA)
    # porthole with rim + bolts, front (-Y)
    torus("AroJanelaFoguete", (0, -0.385, 1.72), 0.165, 0.035, CROMO,
          (math.radians(90), 0, 0))
    cyl("JanelaFoguete", (0, -0.39, 1.72), 0.15, 0.05, win_m,
        (math.radians(90), 0, 0))
    sphere("BrilhoJanelaFoguete", (-0.05, -0.425, 1.79),
           (0.045, 0.015, 0.045), BRANCO)
    for i in range(8):
        a = i * math.radians(45)
        sphere("ParafusoJanela", (math.cos(a) * 0.205, -0.40,
                                  1.72 + math.sin(a) * 0.205),
               (0.018, 0.018, 0.018), ESCURA)
    # fins: 3 swept panels with rounded tips
    for i in range(3):
        a = math.radians(90 + i * 120)
        dx, dy = math.cos(a), math.sin(a)
        fin = profile("AletaFoguete", [
            (0.30, 1.18), (0.72, 0.62), (0.78, 0.40), (0.34, 0.42)],
            0.035, fin_m, bevel=0.02, taper=0.9)
        fin.rotation_euler = (0, 0, a)
        sphere("PontaAleta", (dx * 0.74, dy * 0.74, 0.48),
               (0.07, 0.07, 0.10), SECUNDARIA)
    # engine nozzle + flame
    lathe("BocalFoguete", (0, 0, 0), [
        (0.16, 0.46), (0.20, 0.34), (0.27, 0.20), (0.29, 0.14)],
        ESCURA, segments=28)
    cone("ChamaFoguete", (0, 0, -0.08), 0.20, 0.52,
         mat("ChamaLaranja", (0.95, 0.38, 0.03), 0.5, 0.0, "plastic", 1.0),
         (math.radians(180), 0, 0))
    cone("ChamaFogueteCentro", (0, 0, -0.02), 0.11, 0.40,
         mat("ChamaAmarela", (0.98, 0.72, 0.08), 0.5, 0.0, "plastic", 1.0),
         (math.radians(180), 0, 0))
    for i in range(6):  # rivet ring
        a = i * math.radians(60)
        sphere("RebiteFoguete", (math.cos(a) * 0.405, math.sin(a) * 0.405, 1.30),
               (0.02, 0.02, 0.02), CROMO)
    if PADRAO in ("listras_h", "dois_tons"):
        torus("PadraoFoguete", (0, 0, 1.45), 0.405, 0.045, PADRAO_M)


def build_sofa():
    fabric = pmat("TecidoCor", "tecido", "fabric", PRINCIPAL, 0.9)
    cushion = pmat("AlmofadaCor", "almofada", "fabric", fabric, 0.9)
    # base + back frame
    soft_box("BaseSofa", (0, 0, 0.42), (1.05, 0.46, 0.24), fabric, power=0.62)
    soft_box("EncostoSofa", (0, 0.36, 0.92), (1.05, 0.20, 0.52), fabric, power=0.62)
    for i in range(3):
        x = -0.66 + i * 0.66
        soft_box("AlmofadaEncosto", (x, 0.24, 0.96), (0.31, 0.15, 0.40),
                 cushion, rot=(math.radians(-8), 0, 0), power=0.58)
        soft_box("AlmofadaAssento", (x, -0.12, 0.64), (0.31, 0.36, 0.14),
                 cushion, power=0.58)
        for bx in (-0.14, 0.14):  # tuft buttons
            sphere("BotaoSofa", (x + bx, 0.085, 1.02),
                   (0.025, 0.015, 0.025), SECUNDARIA)
    # rolled arms
    for sx in (1.02, -1.02):
        soft_box("BracoSofa", (sx, 0.02, 0.70), (0.16, 0.47, 0.36), fabric, power=0.6)
        cyl("RoloBracoSofa", (sx, 0.02, 1.04), 0.155, 0.90, fabric,
            (math.radians(90), 0, 0))
        sphere("FrenteBracoSofa", (sx, -0.46, 1.02), (0.17, 0.10, 0.22), fabric)
    # throw pillows in accent colors
    soft_box("AlmofadaDecorativa", (-0.70, 0.16, 0.86), (0.22, 0.10, 0.22),
             EXTRA, rot=(math.radians(-16), 0, math.radians(10)), power=0.55)
    soft_box("AlmofadaDecorativa2", (0.70, 0.16, 0.86), (0.22, 0.10, 0.22),
             DETALHE, rot=(math.radians(-16), 0, math.radians(-10)), power=0.55)
    # wooden legs, slightly splayed
    for sx in (0.92, -0.92):
        for sy in (0.36, -0.36):
            tube("PeSofa", (sx, sy, 0.24), (sx * 1.04, sy * 1.08, 0.02),
                 0.045, MARROM, r2=0.032)
    # front stitching line
    for i in range(9):
        box("CosturaSofa", (-0.80 + i * 0.20, -0.465, 0.52),
            (0.045, 0.008, 0.010), SECUNDARIA, 0.003)
    if PADRAO == "manchas":
        padrao_flancos(-0.9, 0.9, 0.475, 0.35, 0.85)


def build_tenis():
    upper_m = pmat("CabedalCor", "cabedal", "fabric", PRINCIPAL, 0.85)
    sole_m = pmat("SolaCor", "sola", "rubber", BRANCO, 0.8)
    accent = pmat("DetalheTenisCor", "detalhe_tenis", "fabric", EXTRA, 0.8)
    # sole: side profile with toe spring + heel, extruded across
    profile("SolaTenis", [
        (-1.08, 0.10), (-1.10, 0.24), (-0.60, 0.27), (0.55, 0.25),
        (1.02, 0.30), (1.14, 0.20), (1.05, 0.08), (0.40, 0.03),
        (-0.70, 0.03)], 0.34, sole_m, bevel=0.035, taper=0.88)
    profile("FaixaSolaTenis", [
        (-1.09, 0.13), (-0.60, 0.155), (0.55, 0.14), (1.08, 0.17),
        (1.10, 0.10), (0.40, 0.055), (-0.70, 0.055)], 0.355, accent,
        bevel=0.02, taper=0.9)
    # upper: high heel collar sloping to low toe
    profile("CabedalTenis", [
        (-1.02, 0.24), (-1.04, 0.78), (-0.88, 0.92), (-0.52, 0.90),
        (-0.28, 0.72), (0.30, 0.52), (0.82, 0.40), (1.06, 0.30),
        (1.02, 0.24), (0.30, 0.22), (-0.60, 0.22)], 0.31, upper_m,
        bevel=0.045, taper=0.84)
    # toe cap + heel counter in accent/secondary
    profile("BiqueiraTenis", [
        (0.55, 0.24), (0.82, 0.40), (1.06, 0.30), (1.02, 0.24),
        (0.70, 0.22)], 0.325, SECUNDARIA, bevel=0.03, taper=0.86)
    profile("CalcanharTenis", [
        (-1.04, 0.24), (-1.04, 0.78), (-0.88, 0.92), (-0.72, 0.86),
        (-0.70, 0.24)], 0.325, accent, bevel=0.03, taper=0.86)
    # ankle opening + padded collar + tongue
    sphere("AberturaTenis", (-0.62, 0, 0.90), (0.30, 0.22, 0.10), ESCURA)
    torus("ColarTenis", (-0.62, 0, 0.92), 0.27, 0.055, upper_m)
    soft_box("LinguaTenis", (-0.18, 0, 0.78), (0.20, 0.17, 0.10), SECUNDARIA,
             rot=(0, math.radians(-24), 0), power=0.6)
    box("EtiquetaLingua", (-0.26, 0, 0.88), (0.07, 0.10, 0.03), accent, 0.01,
        rot=(0, math.radians(-24), 0))
    # laces crossing over the tongue slope + eyelets
    for i in range(5):
        x = -0.34 + i * 0.21
        z = 0.80 - i * 0.075
        tube("Cadarco", (x, -0.20, z - 0.05), (x + 0.13, 0.20, z + 0.03),
             0.026, BRANCO)
        tube("Cadarco", (x, 0.20, z - 0.05), (x + 0.13, -0.20, z + 0.03),
             0.026, BRANCO)
        for sy in (0.24, -0.24):
            cyl("IlhosTenis", (x + 0.02, sy, z - 0.02), 0.028, 0.03, CROMO,
                (math.radians(90), 0, 0))
    # side swoosh-like stripe + stitching
    for sy in (0.325, -0.325):
        stripe = profile("FaixaLateralTenis", [
            (-0.85, 0.34), (-0.10, 0.30), (0.55, 0.44), (0.72, 0.52),
            (0.30, 0.40), (-0.45, 0.44), (-0.88, 0.52)], 0.012, accent,
            bevel=0.008, taper=0.95)
        stripe.location.y = sy
        for i in range(6):
            box("CosturaTenis", (-0.75 + i * 0.30, sy * 1.01, 0.30),
                (0.05, 0.006, 0.008), BRANCO, 0.003)
    # pull tab + sole tread blocks
    tube("AlcaCalcanhar", (-1.04, 0, 0.86), (-1.14, 0, 1.04), 0.028, accent)
    tube("AlcaCalcanhar2", (-1.14, 0, 1.04), (-0.96, 0, 0.94), 0.028, accent)
    for i in range(9):
        box("SulcoSola", (-0.90 + i * 0.23, 0, 0.025),
            (0.07, 0.30, 0.028), sole_m, 0.008)


def build_peixe():
    corpo_m = pmat("CorpoCor", "corpo", "scales", PRINCIPAL, 0.45, 0.25)
    barriga_m = pmat("BarrigaCor", "barriga", "scales", SECUNDARIA, 0.5, 0.2)
    fin_m = mat("NadadeiraCor", col("detalhe", (0.9, 0.4, 0.05)), 0.5,
                0.0, "plastic", 2.0)
    # tapered body: two overlapping ellipsoids + head
    sphere("CorpoPeixe", (-0.05, 0, 0.85), (0.78, 0.30, 0.42), corpo_m)
    sphere("CabecaPeixe", (0.62, 0, 0.85), (0.38, 0.28, 0.38), corpo_m)
    sphere("BarrigaPeixe", (0.05, 0, 0.62), (0.62, 0.26, 0.28), barriga_m)
    sphere("FocinhoPeixe", (0.92, 0, 0.80), (0.18, 0.20, 0.22), barriga_m)
    box("BocaPeixe", (1.06, 0, 0.74), (0.03, 0.10, 0.018), ESCURA, 0.006)
    # tail fin: forked vertical fan (thin profile)
    profile("CaudaPeixe", [
        (-0.72, 0.85), (-1.18, 1.28), (-1.08, 0.85), (-1.18, 0.42)],
        0.035, fin_m, bevel=0.02, taper=0.9)
    tube("PedunculoPeixe", (-0.55, 0, 0.85), (-0.85, 0, 0.85), 0.13,
         corpo_m, r2=0.07)
    # dorsal + anal fins
    profile("NadadeiraDorsal", [
        (-0.45, 1.18), (-0.05, 1.52), (0.38, 1.20), (0.05, 1.12)],
        0.03, fin_m, bevel=0.018, taper=0.9)
    profile("NadadeiraAnal", [
        (-0.50, 0.52), (-0.12, 0.24), (0.28, 0.50), (-0.05, 0.58)],
        0.03, fin_m, bevel=0.018, taper=0.9)
    for sy in (0.24, -0.24):
        sphere("OlhoPeixeBranco", (0.78, sy, 0.96), (0.075, 0.045, 0.075), BRANCO)
        sphere("OlhoPeixe", (0.82, sy * 1.12, 0.96), (0.045, 0.03, 0.045), ESCURA)
        # gill curve
        pts = [(0.52, sy * 1.18, 1.14), (0.42, sy * 1.24, 0.88),
               (0.52, sy * 1.18, 0.62)]
        poly_tube("GuelraPeixe", pts, 0.016, SECUNDARIA)
        # pectoral fin, angled out
        fin = profile("NadadeiraPeitoral", [
            (0.34, 0.72), (0.02, 0.44), (-0.16, 0.40), (0.08, 0.66)],
            0.022, fin_m, bevel=0.012, taper=0.92)
        fin.location.y = sy * 1.18
        fin.rotation_euler = (math.radians(24 if sy > 0 else -24), 0, 0)
        # scale arcs on the flank
        for i in range(4):
            pts = [(0.28 - i * 0.24, sy * 1.22, 1.08),
                   (0.18 - i * 0.24, sy * 1.27, 0.85),
                   (0.28 - i * 0.24, sy * 1.22, 0.62)]
            poly_tube("EscamaPeixe", pts, 0.011, barriga_m)
    if PADRAO == "manchas":
        padrao_flancos(-0.62, 0.55, 0.305, 0.52, 1.18)


def build_cavalo():
    corpo_m = pmat("CorpoCor", "corpo", "fur", PRINCIPAL, 0.8)
    barriga_m = pmat("BarrigaCor", "barriga", "fur", SECUNDARIA, 0.8)
    mane_m = mat("CrinaCor", col("escura", (0.05, 0.03, 0.02)), 0.85,
                 0.0, "fur", 2.0)
    sphere("CorpoCavalo", (-0.08, 0, 1.02), (0.68, 0.33, 0.36), corpo_m)
    sphere("PeitoCavalo", (0.48, 0, 1.04), (0.34, 0.30, 0.34), corpo_m)
    sphere("GarupaCavalo", (-0.58, 0, 1.06), (0.36, 0.32, 0.36), corpo_m)
    sphere("BarrigaCavalo", (-0.05, 0, 0.88), (0.56, 0.29, 0.28), barriga_m)
    # arched neck + long head
    tube("PescocoCavalo", (0.52, 0, 1.12), (0.94, 0, 1.62), 0.24,
         corpo_m, r2=0.17)
    sphere("BasePescocoCavalo", (0.62, 0, 1.30), (0.30, 0.26, 0.34), corpo_m)
    profile("CabecaCavalo", [
        (0.82, 1.52), (0.94, 1.86), (1.10, 1.88), (1.38, 1.62),
        (1.46, 1.44), (1.34, 1.34), (1.05, 1.40)], 0.15, corpo_m,
        bevel=0.04, taper=0.85)
    sphere("FocinhoCavalo", (1.40, 0, 1.46), (0.13, 0.13, 0.12), barriga_m)
    for sy in (0.09, -0.09):
        sphere("NarinaCavalo", (1.50, sy, 1.44), (0.035, 0.03, 0.035), ESCURA)
        sphere("OlhoCavalo", (1.08, sy * 1.75, 1.70), (0.04, 0.028, 0.04), ESCURA)
        ear = cone("OrelhaCavalo", (0.94, sy, 1.98), 0.055, 0.22, corpo_m,
                   (math.radians(10 if sy > 0 else -10), math.radians(-8), 0))
        scale_about(ear, (0.94, sy, 1.98), (1.0, 0.55, 1.0))
    # mane along the neck crest + forelock
    for i in range(6):
        t = i / 5
        x = 0.55 + t * 0.42
        z = 1.34 + t * 0.52
        soft_box("CrinaCavalo", (x - 0.14, 0, z), (0.10, 0.045, 0.20),
                 mane_m, rot=(0, math.radians(-38), 0), power=0.6)
    soft_box("TopeteCavalo", (1.00, 0, 1.92), (0.12, 0.06, 0.10), mane_m,
             rot=(0, math.radians(20), 0), power=0.6)
    # long legs with knee/hock joints + hooves
    for sx, front in ((0.46, True), (-0.56, False)):
        for sy in (0.20, -0.20):
            sphere("CoxaCavalo", (sx, sy, 0.82), (0.17, 0.12, 0.26), corpo_m)
            tube("PernaCavaloAlta", (sx, sy, 0.86),
                 (sx + (0.02 if front else -0.05), sy, 0.46), 0.095,
                 corpo_m, r2=0.06)
            sphere("JoelhoCavalo", (sx + (0.02 if front else -0.05), sy, 0.46),
                   (0.07, 0.065, 0.07), corpo_m)
            tube("PernaCavaloBaixa", (sx + (0.02 if front else -0.05), sy, 0.46),
                 (sx + 0.03, sy, 0.10), 0.052, corpo_m, r2=0.042)
            cyl("CascoCavalo", (sx + 0.045, sy, 0.045), 0.065, 0.09, ESCURA)
    # flowing tail
    pts = [(-0.88, 0, 1.22), (-1.06, 0, 0.92), (-1.10, 0, 0.55),
           (-1.04, 0, 0.28)]
    for i in range(len(pts) - 1):
        tube("RaboCavalo", pts[i], pts[i + 1], 0.085 - i * 0.016,
             mane_m, r2=0.070 - i * 0.016)
    # saddle blanket + saddle (accent colors from the image)
    soft_box("MantaCavalo", (-0.02, 0, 1.34), (0.34, 0.37, 0.07), EXTRA,
             power=0.6)
    soft_box("SelaCavalo", (-0.02, 0, 1.44), (0.26, 0.24, 0.07), MARROM,
             power=0.6)
    torus("CilhaCavalo", (-0.02, 0, 1.02), 0.40, 0.028, MARROM,
          (0, math.radians(90), 0))
    padrao_flancos(-0.62, 0.45, 0.34, 0.72, 1.30)


def join_by_material():
    """Merge static parts sharing a material into one mesh each.
    Hundreds of tiny detail objects (chain links, tread, springs)
    otherwise bloat the .glb and slow the export."""
    from collections import defaultdict
    groups = defaultdict(list)
    for o in list(bpy.context.scene.objects):
        if o.type != "MESH" or not o.data.materials:
            continue
        groups[o.data.materials[0].name].append(o)
    for name, objs in groups.items():
        if len(objs) < 2:
            continue
        bpy.ops.object.select_all(action="DESELECT")
        for o in objs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = objs[0]
        try:
            bpy.ops.object.join()
            objs[0].name = "Pecas_" + name
        except Exception as e:
            print("JOIN_ERRO", name, e)
    bpy.ops.object.select_all(action="DESELECT")


BUILDERS = {"carro": build_carro, "cadeira": build_cadeira,
            "animal": build_animal, "objeto": build_objeto, "moto": build_moto,
            "aviao": build_aviao, "barco": build_barco, "bicicleta": build_bicicleta,
            "robo": build_robo, "dinossauro": build_dinossauro, "casa": build_casa,
            "arvore": build_arvore, "guitarra": build_guitarra,
            "caminhao": build_caminhao, "trem": build_trem,
            "helicoptero": build_helicoptero, "foguete": build_foguete,
            "sofa": build_sofa, "tenis": build_tenis}
(build_moto_custom if CUSTOM else BUILDERS.get(tipo, build_objeto))()
# silhouette-aspect fidelity: widen/narrow + counter-scale height
# toward the photo's measured aspect (vehicles already measure
# wheelbase/cabin; distorting them would oval the wheels)
_BASE_ASPECT = {"animal": 1.30, "dinossauro": 1.75, "casa": 1.05,
                "arvore": 0.80, "guitarra": 0.40, "cadeira": 0.60,
                "robo": 0.62, "objeto": 1.0, "barco": 1.05,
                "aviao": 1.95, "foguete": 0.42, "sofa": 1.55,
                "tenis": 1.95, "helicoptero": 1.85}
if tipo in _BASE_ASPECT and MED.get("aspect") and not CUSTOM:
    _f = clamp((MED["aspect"] / _BASE_ASPECT[tipo]) ** 0.5, 0.84, 1.20)
    if abs(_f - 1) > 0.03:
        for _o in list(bpy.context.scene.objects):
            if _o.type == "MESH":
                scale_about(_o, (0, 0, 0), (_f, 1.0, 1.0 / (_f ** 0.55)))
apply_pending()
if os.environ.get("SOL_LIGHT_MODE") != "1":
    join_by_material()

# Exporta o .glb ANTES da previa: se a previa estourar memoria
# (Render free), o arquivo ja esta no disco e o servidor entrega.
bpy.ops.object.select_all(action="SELECT")
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB")
print("GLB_EXPORTED", tipo, out, flush=True)

if preview and os.environ.get("SOL_NO_PREVIEW") != "1":
    from previa_estudio import render_studio
    angles = {"carro": (48, 0.30), "moto": (40, 0.28), "bicicleta": (40, 0.30),
              "animal": (40, 0.32), "dinossauro": (42, 0.34), "aviao": (48, 0.45),
              "barco": (44, 0.38), "casa": (26, 0.28), "arvore": (18, 0.24),
              "guitarra": (16, 0.22), "robo": (20, 0.26), "cadeira": (30, 0.32),
              "objeto": (32, 0.32), "caminhao": (42, 0.30),
              "trem": (40, 0.30), "helicoptero": (44, 0.38),
              "foguete": (24, 0.26), "sofa": (30, 0.34),
              "tenis": (42, 0.34)}
    az, elev = angles.get(tipo, (32, 0.32))
    if CUSTOM:  # site illustration: side 3/4, dark blue mirrored studio
        render_studio(preview, azimuth=16, elevation=0.14, res_x=1080,
                      res_y=760, target_frac=0.46, theme="azul", zoom=0.90)
    else:
        render_studio(preview, azimuth=az, elevation=elev, res_x=720,
                      res_y=720)
