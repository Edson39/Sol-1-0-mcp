"""Take a base human GLB (X Bot) and customize: shirt, jeans, shoes, hair, skin.

Usage: blender -b --python personalizar_humano.py -- <base.glb> <out.glb> [colors.json]
Without colors.json, uses Edson's character colors (black shirt, jeans,
white shoes, silver chain). With it, colors come from the request image
(see extrair_cores.py) and the chain is only added if "chain": true.
"""
import json
import math as _math
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from texturas import image_from_rgba, mat_textured
from primitivas import (apply_pending, box as _pbox, cone as _pcone,
                        raw_box as _praw,
                        cyl as _pcyl, finish as _finish, scale_about,
                        sphere as _psphere, torus as _ptorus)


def _sphere(name, loc, scale, material):
    return _psphere(name, loc, scale, material, segments=32, rings=16)


def _box(name, loc, scale, material, rot=(0, 0, 0)):
    return _pbox(name, loc, scale, material, bevel_w=min(scale) * 0.5,
                 rot=rot)


def _cyl(name, loc, radius, depth, material, rot=(0, 0, 0)):
    return _pcyl(name, loc, radius, depth, material, rot=rot, vertices=20)

args = sys.argv[sys.argv.index("--") + 1:]
src, out = args[0], args[1]
COLORS = {}
if len(args) > 2:
    COLORS = json.load(open(args[2]))
preview = args[3] if len(args) > 3 else None
# rodada 61: pose da foto (detalhes.pose) ou explicita (texto/spec)
_POSE = (COLORS.get("pose")
         or (COLORS.get("detalhes") or {}).get("pose") or "")
if _POSE == "costas":
    # de costas nao ha rosto: sem oculos/barba/corrente/estampa
    for _k in ("glasses", "beard", "chain", "has_print"):
        COLORS[_k] = False
# optional cut-out request image (background removed): its chest print
# is projected as a decal texture on the shirt when a print is detected
request_image = args[4] if len(args) > 4 else None

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
bpy.ops.import_scene.gltf(filepath=src)


def mat(name, rgb, rough=0.75, kind="plastic", repeat=3.0, metallic=0.0):
    # real baked procedural texture (fabric weave, skin, hair strands...)
    # embedded in the .glb, not just a flat color
    return mat_textured(name, rgb, kind, rough=rough, metallic=metallic,
                        repeat=repeat)


def col(key, fallback):
    return tuple(COLORS.get(key, fallback))


MATS = {
    "skin": mat("Pele", col("skin", (0.45, 0.26, 0.16)), 0.62, "skin", 4.0),
    "hair": mat("Cabelo", col("hair", (0.01, 0.01, 0.01)), 0.72, "hair", 5.0),
    "shirt": mat("Camiseta", col("shirt", (0.012, 0.012, 0.015)), 0.88,
                 "fabric", 7.0),
    "jeans": mat("Calca", col("jeans", (0.04, 0.10, 0.28)), 0.85,
                 "denim", 7.0),
    "shoe": mat("Tenis", col("shoe", (0.85, 0.85, 0.85)), 0.7, "fabric", 4.0),
    "silver": mat("Prata", (0.8, 0.82, 0.85), 0.25, "chrome", 2.0, 0.9),
    "hat": mat("Bone", col("hat_color", (0.02, 0.02, 0.05)), 0.85,
               "fabric", 5.0),
    "beard": mat("Barba", col("beard_color", (0.01, 0.01, 0.01)), 0.8,
                 "hair", 6.0),
    "dark": mat("Escuro", (0.01, 0.01, 0.01), 0.35, "plastic", 2.0),
    "white": mat("Branco", (0.92, 0.92, 0.92), 0.35, "plastic", 2.0),
    "iris": mat("Iris", (0.03, 0.02, 0.01), 0.2, "glass", 1.0),
    "mouth": mat("Boca", (0.25, 0.05, 0.05), 0.5, "skin", 2.0),
    "print": mat("Estampa", col("print_color", (0.8, 0.6, 0.02)), 0.8,
                 "fabric", 5.0),
    "sole": mat("Sola", col("sole_color", (0.9, 0.9, 0.88)), 0.9, "rubber", 4.0),
    "sleeve": mat("Manga", col("sleeve_color", col("shirt", (0.012, 0.012, 0.015))),
                  0.88, "fabric", 7.0),
    "glasses": mat("OculosCor", col("glasses_color", (0.01, 0.01, 0.01)),
                   0.35, "plastic", 2.0),
    "stitch": mat("Costura", (0.55, 0.42, 0.18), 0.8, "fabric", 6.0),
    "vestido": mat("Vestido", col("vestido_cor", col("shirt", (0.5, 0.05, 0.25))),
                   0.85, "fabric", 7.0),
    "mochila": mat("Mochila", col("mochila_cor", (0.6, 0.15, 0.02)),
                   0.85, "fabric", 6.0),
    "cinto": mat("CintoCor", col("cinto_cor", (0.01, 0.01, 0.01)),
                 0.55, "leather", 4.0),
    "relogio": mat("RelogioCor", col("relogio_cor", (0.01, 0.01, 0.01)),
                   0.4, "plastic", 3.0),
}

for obj in list(bpy.context.scene.objects):
    if obj.name in ("Beta_Joints", "Icosphere"):
        bpy.data.objects.remove(obj, do_unlink=True)

body = max((o for o in bpy.context.scene.objects if o.type=="MESH"), key=lambda o: len(o.data.polygons))
mesh = body.data
mesh.materials.clear()
order = ["skin", "hair", "shirt", "jeans", "shoe"]
for k in order:
    mesh.materials.append(MATS[k])

# World-space face centroids (apply object transform manually)
mw = body.matrix_world
verts = [mw @ v.co for v in mesh.vertices]
zmax = max(v.z for v in verts)
zmin = min(v.z for v in verts)
H = zmax - zmin
print("HEIGHT", zmax)

# --- fidelity: deform the base mesh toward the photo's proportions ---
# head size vs body, shoulder width, leg length measured by
# extrair_cores.measure(); clamped so the model never looks broken
_med = COLORS.get("medidas", {}) or {}
if _med.get("cabeca_frac"):
    def _clamp(v, lo, hi):
        return max(lo, min(hi, v))
    head_f = _clamp(_med["cabeca_frac"] / 0.14, 0.82, 1.42)
    torso = [v for v in verts if 0.62 < (v.z - zmin) / H < 0.84]
    model_shoulder = (max(v.y for v in torso) - min(v.y for v in torso)) / H if torso else 0.34
    shoulder_f = _clamp(_med.get("ombro_largura_frac", model_shoulder) /
                        max(model_shoulder, 0.05), 0.82, 1.28)
    split = _clamp(_med.get("perna_inicio_frac", 0.52), 0.44, 0.62)
    inv = mw.inverted()
    for v in mesh.vertices:
        w = mw @ v.co
        zf = (w.z - zmin) / H
        # leg/torso proportion: remap z around the hip line
        if zf < 0.52:
            zf2 = zf * (1 - split) / 0.48 if split != 0.52 else zf
            # keep feet on the ground: scale from the hip down
            zf2 = split + (zf - 0.52) * split / 0.52
        else:
            zf2 = split + (zf - 0.52) * (1 - split) / 0.48
        w.z = zmin + zf2 * H
        # shoulder width, fading in/out across the torso band
        if 0.52 < zf < 0.88:
            t = min(1.0, (zf - 0.52) / 0.12, (0.88 - zf) / 0.08 + 0.3)
            w.y *= 1 + (shoulder_f - 1) * max(0.0, t)
        # head size around the neck pivot
        if zf > 0.855:
            t = min(1.0, (zf - 0.855) / 0.05)
            f = 1 + (head_f - 1) * t
            w.x *= f
            w.y *= f
            w.z = zmin + (0.855 + (zf2 - 0.855) * (1 + (head_f - 1) * 0.55 * t)) * H
        v.co = inv @ w
    mesh.update()
    verts = [mw @ v.co for v in mesh.vertices]
    zmax = max(v.z for v in verts)
    zmin = min(v.z for v in verts)
    H = zmax - zmin
    print("PROPORCOES cabeca", round(head_f, 2), "ombro", round(shoulder_f, 2),
          "perna_split", split)

# clothing extents measured from the photo (rodada 10): dress/shorts
# hem and sleeve end follow THIS outfit instead of fixed bands
_barra = _med.get("barra_frac")
_hem_z = min(0.45, max(0.20, 1.0 - _barra)) if _barra else 0.36
_sleeve_z = (min(0.80, max(0.54, 1.0 - _med["manga_frac"]))
             if _med.get("manga_frac") else 0.68)
print("ROUPA barra_z", round(_hem_z, 2), "manga_z", round(_sleeve_z, 2))

for poly in mesh.polygons:
    c = sum((verts[i] for i in poly.vertices), verts[poly.vertices[0]] * 0) / len(poly.vertices)
    z = (c.z - zmin) / H
    x = abs(c.y)  # lateral axis of the base model is Y
    if z < 0.055 and x < 0.25:
        key = "shoe"
    elif z < 0.52:
        if x > 0.22:
            key = "skin"  # hands hang beside thighs
        elif (COLORS.get("vestido") or COLORS.get("subtipo")=="vestido") and z < _hem_z:
            key = "skin"  # bare legs below the dress hem
        elif (COLORS.get("vestido") or COLORS.get("subtipo")=="vestido"):
            key = "shirt"  # dress covers hips/thighs (skirt mesh adds flare)
        elif COLORS.get("shorts") and z < _hem_z:
            key = "skin"  # bare legs under shorts
        else:
            key = "jeans"
    elif z < 0.82:
        # torso + sleeves = shirt; forearms = skin unless long sleeve
        if x < 0.20 or z > _sleeve_z or COLORS.get("long_sleeve"):
            key = "shirt"
        else:
            key = "skin"
    elif z < 0.875:
        key = "skin"  # neck / jaw
    else:
        # head: hair on top/back, skin on face (front = +X)
        key = "hair" if (z > 0.945 or c.x < -0.01) else "skin"
    poly.material_index = order.index(key)

# organic finish on the base mesh: smooth shading + weighted normals
_finish(body, angle=55)

if COLORS.get("chain", True):
    # Silver chain + cross on chest (front faces +X)
    import math
    _ptorus("Corrente", (0.055, 0, zmin + H * 0.775), 0.085, 0.008,
            MATS["silver"], rot=(0, math.radians(72), 0),
            major_seg=32, minor_seg=8)
    _pbox("Cruz", (0.135, 0, zmin + H * 0.715), (0.006, 0.010, 0.042),
          MATS["silver"], bevel_w=0.002)
    _pbox("CruzH", (0.135, 0, zmin + H * 0.73), (0.006, 0.030, 0.010),
          MATS["silver"], bevel_w=0.002)

# --- accessories detected in the image (hat / glasses / beard) ---
_head = [v for v in verts if (v.z - zmin) / H > 0.86]
_hx_min = min(v.x for v in _head)
_hx_max = max(v.x for v in _head)
_hy_min = min(v.y for v in _head)
_hy_max = max(v.y for v in _head)
_hcx = (_hx_min + _hx_max) / 2
_head_r = max((_hx_max - _hx_min) / 2, (_hy_max - _hy_min) / 2)


if COLORS.get("hat"):
    if COLORS.get("hat_style") == "chapeu":
        # rodada 34: chapeu de aba larga (copa + aba dos dois
        # lados + faixa), nao bone com aba so na frente
        _sphere("CopaChapeu", (_hcx, 0, zmin + H * 0.972),
                (_head_r * 1.05, _head_r * 1.05, _head_r * 0.72),
                MATS["hat"])
        _cyl("AbaChapeu", (_hcx, 0, zmin + H * 0.945),
             _head_r * 1.85, _head_r * 0.10, MATS["hat"])
        _ptorus("FaixaChapeu", (_hcx, 0, zmin + H * 0.955),
                _head_r * 1.06, _head_r * 0.09, MATS["print"],
                major_seg=28, minor_seg=8)
    else:
        _sphere("Bone", (_hcx, 0, zmin + H * 0.965),
                (_head_r * 1.12, _head_r * 1.12, _head_r * 0.62), MATS["hat"])
        _sphere("Aba", (_hx_max + _head_r * 0.45, 0, zmin + H * 0.948),
                (_head_r * 0.85, _head_r * 0.95, _head_r * 0.10), MATS["hat"])
        _sphere("BotaoBone", (_hcx, 0, zmin + H * 0.965 + _head_r * 0.60),
                (_head_r * 0.16, _head_r * 0.16, _head_r * 0.10), MATS["hat"])

if COLORS.get("glasses"):
    for _sx in (1, -1):
        if COLORS.get("glasses_style") == "sol":
            # lente escura cheia + haste ate a orelha
            _sphere("LenteSol", (_hx_max + 0.010, _sx * _head_r * 0.42,
                                 zmin + H * 0.925),
                    (_head_r * 0.10, _head_r * 0.34, _head_r * 0.30),
                    MATS["dark"])
            _box("HasteOculosSol",
                 (_hcx + _head_r * 0.35, _sx * _head_r * 0.98,
                  zmin + H * 0.935),
                 (_head_r * 0.55, _head_r * 0.05, _head_r * 0.05),
                 MATS["glasses"])
        _ptorus("Oculos",
                (_hx_max + 0.012, _sx * _head_r * 0.42, zmin + H * 0.925),
                _head_r * 0.34, 0.006, MATS["glasses"],
                rot=(0, _math.radians(90), 0), major_seg=24, minor_seg=8)
    _pbox("PonteOculos", (_hx_max + 0.012, 0, zmin + H * 0.93),
          (0.005, _head_r * 0.25, 0.005), MATS["dark"], bevel_w=0.002)

if COLORS.get("beard"):
    _sphere("Barba", (_hx_max - _head_r * 0.34, 0, zmin + H * 0.878),
            (_head_r * 0.52, _head_r * 0.66, _head_r * 0.58), MATS["beard"])


# --- fine details: face, ears, shirt print, shoes, pockets, fingers ---


# --- hair volume by style (skip crown when wearing a hat) ---
_hair_style = COLORS.get("hair_style", "curto")
_hair_top_z = zmin + H * 0.962
if not COLORS.get("hat"):
    if _hair_style == "espetado":
        _sphere("CabeloBase", (_hcx - _head_r * 0.08, 0, _hair_top_z),
                (_head_r * 1.02, _head_r * 1.02, _head_r * 0.55), MATS["hair"])
        for _i in range(9):
            _a = (_i / 8 - 0.5) * 2.2
            _pcone("CabeloEspeto",
                   (_hcx + _math.sin(_a) * _head_r * 0.55,
                    _math.cos(_a * 1.7) * _head_r * 0.45,
                    _hair_top_z + _head_r * 0.55),
                   _head_r * 0.20, _head_r * 0.85, MATS["hair"],
                   rot=(_math.cos(_a) * 0.35, -_math.sin(_a) * 0.4, 0),
                   vertices=14)
    elif _hair_style == "cacheado":
        # cluster of curls over the crown and sides
        import random as _rnd
        _rnd.seed(7)
        for _i in range(40):
            _a = _rnd.uniform(0, 2 * _math.pi)
            _e = _rnd.uniform(0.15, 1.25)  # elevation from crown
            _r = _head_r * _rnd.uniform(0.13, 0.21)
            _sphere("CabeloCacho",
                    (_hcx + _math.cos(_a) * _math.sin(_e) * _head_r * 0.98,
                     _math.sin(_a) * _math.sin(_e) * _head_r * 0.98,
                     _hair_top_z + _math.cos(_e) * _head_r * 0.52),
                    (_r, _r, _r * 0.9), MATS["hair"])
    elif _hair_style == "preso":
        _sphere("CabeloTopo", (_hcx - _head_r * 0.10, 0, _hair_top_z),
                (_head_r * 1.06, _head_r * 1.06, _head_r * 0.60), MATS["hair"])
        _sphere("Coque", (_hcx - _head_r * 0.55, 0, _hair_top_z + _head_r * 0.62),
                (_head_r * 0.52, _head_r * 0.52, _head_r * 0.48), MATS["hair"])
        _ptorus("PrendedorCoque", (_hcx - _head_r * 0.42, 0,
                                   _hair_top_z + _head_r * 0.38),
                _head_r * 0.34, _head_r * 0.07, MATS["print"],
                rot=(0, _math.radians(35), 0), major_seg=20, minor_seg=8)
        for _sy in (1, -1):
            _box("Costeleta", (_hcx + _head_r * 0.25, _sy * _head_r * 1.0,
                               zmin + H * 0.915),
                 (_head_r * 0.16, _head_r * 0.10, _head_r * 0.30), MATS["hair"])
    elif _hair_style == "longo":
        # length from the photo: lowest dark mass beside the face
        _hair_len = min(1.55, max(0.65,
                        ((_med.get("cabelo_ate_frac", 0.28) - 0.12) / 0.16)))
        _sphere("CabeloTopo", (_hcx - _head_r * 0.10, 0, _hair_top_z),
                (_head_r * 1.08, _head_r * 1.08, _head_r * 0.62), MATS["hair"])
        # back panel + side locks, falling as far as the photo shows
        _sphere("CabeloCostas", (_hcx - _head_r * 0.72, 0,
                                 zmin + H * (0.86 - 0.035 * (_hair_len - 1))),
                (_head_r * 0.55, _head_r * 1.05,
                 _head_r * 1.55 * _hair_len), MATS["hair"])
        for _sy in (1, -1):
            _sphere("CabeloLateral", (_hcx - _head_r * 0.15,
                                      _sy * _head_r * 0.98,
                                      zmin + H * (0.875 - 0.04 * (_hair_len - 1))),
                    (_head_r * 0.62, _head_r * 0.34,
                     _head_r * 1.25 * _hair_len), MATS["hair"])
            _sphere("CabeloPonta", (_hcx - _head_r * 0.2,
                                    _sy * _head_r * 0.95,
                                    zmin + H * (0.795 - 0.075 * (_hair_len - 1))),
                    (_head_r * 0.5, _head_r * 0.3, _head_r * 0.45), MATS["hair"])
    else:  # curto: neat cap with slight volume + fringe line
        _sphere("CabeloTopo", (_hcx - _head_r * 0.10, 0, _hair_top_z),
                (_head_r * 1.06, _head_r * 1.06, _head_r * 0.60), MATS["hair"])
        _sphere("CabeloFrente", (_hx_max - _head_r * 0.28, 0, zmin + H * 0.955),
                (_head_r * 0.42, _head_r * 0.92, _head_r * 0.34), MATS["hair"])
        for _sy in (1, -1):  # sideburns
            _box("Costeleta", (_hcx + _head_r * 0.25, _sy * _head_r * 1.0,
                               zmin + H * 0.915),
                 (_head_r * 0.16, _head_r * 0.10, _head_r * 0.30), MATS["hair"])


_face_x = _hx_max - _head_r * 0.06
_eye_z = zmin + H * 0.922
for _sy in (1, -1):
    # eye white + iris + pupil highlight
    _sphere("Olho", (_face_x, _sy * _head_r * 0.38, _eye_z),
            (_head_r * 0.13, _head_r * 0.17, _head_r * 0.15), MATS["white"])
    _sphere("Iris", (_face_x + _head_r * 0.10, _sy * _head_r * 0.38, _eye_z),
            (_head_r * 0.07, _head_r * 0.09, _head_r * 0.09), MATS["iris"])
    # eyebrow
    _box("Sobrancelha", (_face_x + _head_r * 0.05, _sy * _head_r * 0.40, _eye_z + _head_r * 0.30),
         (_head_r * 0.06, _head_r * 0.24, _head_r * 0.05), MATS["hair"],
         rot=(_sy * _math.radians(8), 0, 0))
    # ear
    _sphere("Orelha", (_hcx - _head_r * 0.05, _sy * (_hy_max if _sy > 0 else -_hy_min) * 0.98,
                       zmin + H * 0.915),
            (_head_r * 0.16, _head_r * 0.09, _head_r * 0.22), MATS["skin"])
for _sy in (1, -1):
    # eyelid crease + soft cheek blush
    _box("Palpebra", (_face_x + _head_r * 0.06, _sy * _head_r * 0.38,
                      _eye_z + _head_r * 0.17),
         (_head_r * 0.04, _head_r * 0.19, _head_r * 0.025), MATS["hair"],
         rot=(_sy * _math.radians(6), 0, 0))
    _sphere("Bochecha", (_face_x - _head_r * 0.02, _sy * _head_r * 0.62,
                         zmin + H * 0.898),
            (_head_r * 0.08, _head_r * 0.15, _head_r * 0.10),
            mat("Blush", (0.48, 0.20, 0.16), 0.85, "skin", 2.0))
# nose + smile (3 segments) unless beard covers the mouth
_sphere("Nariz", (_hx_max + _head_r * 0.02, 0, zmin + H * 0.905),
        (_head_r * 0.16, _head_r * 0.13, _head_r * 0.20), MATS["skin"])
if not COLORS.get("beard"):
    _mouth_z = zmin + H * 0.885
    _box("Boca", (_face_x + _head_r * 0.02, 0, _mouth_z),
         (_head_r * 0.05, _head_r * 0.26, _head_r * 0.045), MATS["mouth"])
    for _sy in (1, -1):
        _box("BocaCanto", (_face_x, _sy * _head_r * 0.30, _mouth_z + _head_r * 0.05),
             (_head_r * 0.045, _head_r * 0.12, _head_r * 0.04), MATS["mouth"],
             rot=(_sy * _math.radians(35), 0, 0))
    _box("Dentes", (_face_x + _head_r * 0.045, 0, _mouth_z + _head_r * 0.035),
         (_head_r * 0.03, _head_r * 0.17, _head_r * 0.035), MATS["white"])

# shirt print on chest (front = +X)
_torso = [v for v in verts if 0.60 < (v.z - zmin) / H < 0.80 and abs(v.y) < 0.16]
_chest_x = max(v.x for v in _torso) if _torso else 0.14


def _print_decal():
    """Project the actual print from the request photo onto the chest.

    Crops the chest band of the cut-out image, masks out shirt/skin
    colored pixels (keeps only the graphic, feathered alpha) and puts
    it on a slightly curved patch hugging the torso. Returns True when
    the decal was placed; False -> caller falls back to geometric print.
    This is a texture on the 3D model, never a plate of the image.
    """
    if not (request_image and os.path.exists(request_image)
            and COLORS.get("has_print")):
        return False
    try:
        import numpy as np
        img = bpy.data.images.load(request_image)
        w, h = img.size
        px = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)
        px = px[::-1].copy()  # Blender pixels are bottom-up; work top-down
        # bpy returns sRGB-encoded values; COLORS are linear -> convert
        px[:, :, :3] = np.clip(px[:, :, :3], 0, 1) ** 2.2
        alpha = px[:, :, 3] > 0.5
        ys, xs = np.where(alpha)
        if len(ys) < 200:
            return False
        y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
        bh, bw = y1 - y0, x1 - x0
        # chest band of the subject, same fractions extrair_cores uses
        cy0, cy1 = int(y0 + bh * 0.24), int(y0 + bh * 0.48)
        cx0, cx1 = int(x0 + bw * 0.28), int(x0 + bw * 0.72)
        crop = px[cy0:cy1, cx0:cx1].copy()
        if crop.shape[0] < 16 or crop.shape[1] < 16:
            return False
        shirt = np.array(col("shirt", (0.02, 0.02, 0.02)), np.float32)
        skin = np.array(col("skin", (0.45, 0.26, 0.16)), np.float32)
        d_shirt = np.sqrt(((crop[:, :, :3] - shirt) ** 2).sum(axis=2))
        d_skin = np.sqrt(((crop[:, :, :3] - skin) ** 2).sum(axis=2))
        mask = ((crop[:, :, 3] > 0.5) & (d_shirt > 0.22)
                & (d_skin > 0.22)).astype(np.float32)
        coverage = float(mask.mean())
        if coverage < 0.03 or coverage > 0.75:
            print("PRINT_DECAL_SKIP coverage", round(coverage, 3))
            return False
        # trim to the graphic itself so it fills the chest patch
        mys, mxs = np.where(mask > 0.5)
        ty0 = max(0, mys.min() - 4)
        ty1 = min(mask.shape[0], mys.max() + 5)
        tx0 = max(0, mxs.min() - 4)
        tx1 = min(mask.shape[1], mxs.max() + 5)
        crop, mask = crop[ty0:ty1, tx0:tx1], mask[ty0:ty1, tx0:tx1]
        # feather the mask edges
        for _ in range(2):
            mask = (mask + np.roll(mask, 1, 0) + np.roll(mask, -1, 0)
                    + np.roll(mask, 1, 1) + np.roll(mask, -1, 1)) / 5.0
        crop[:, :, 3] = np.clip(mask * 1.4, 0, 1)
        # cap texture size for the .glb
        step = max(1, max(crop.shape[:2]) // 256)
        crop = crop[::step, ::step]
        tex = image_from_rgba("estampa_foto", crop)

        m = bpy.data.materials.new("EstampaFoto")
        m.use_nodes = True
        try:
            m.surface_render_method = "BLENDED"
        except Exception:
            pass
        bsdf = m.node_tree.nodes["Principled BSDF"]
        bsdf.inputs["Roughness"].default_value = 0.85
        node = m.node_tree.nodes.new("ShaderNodeTexImage")
        node.image = tex
        m.node_tree.links.new(node.outputs["Color"],
                              bsdf.inputs["Base Color"])
        m.node_tree.links.new(node.outputs["Alpha"], bsdf.inputs["Alpha"])

        # curved patch: grid in YZ, X wraps back at the edges
        cols, rows = 14, 12
        # fit the graphic in a 0.21 x 0.25 chest box, keeping aspect
        aspect = crop.shape[1] / crop.shape[0]
        half_w = min(0.105, 0.125 * aspect)
        half_h = half_w / aspect
        cz = zmin + H * 0.715
        verts_d, faces_d, uvs_d = [], [], []
        for r in range(rows + 1):
            for c in range(cols + 1):
                fy = c / cols * 2 - 1
                fz = r / rows * 2 - 1
                x = (_chest_x + 0.006 - fy * fy * 0.030
                     - fz * fz * 0.008)
                verts_d.append((x, fy * half_w, cz + fz * half_h))
                uvs_d.append((c / cols, r / rows))
        for r in range(rows):
            for c in range(cols):
                a = r * (cols + 1) + c
                faces_d.append((a, a + 1, a + cols + 2, a + cols + 1))
        mesh_d = bpy.data.meshes.new("EstampaFoto")
        mesh_d.from_pydata(verts_d, [], faces_d)
        mesh_d.update()
        uv = mesh_d.uv_layers.new(name="UVMap")
        for loop in mesh_d.loops:
            uv.data[loop.index].uv = uvs_d[loop.vertex_index]
        obj_d = bpy.data.objects.new("EstampaFoto", mesh_d)
        bpy.context.collection.objects.link(obj_d)
        mesh_d.materials.append(m)
        print("PRINT_DECAL_OK coverage", round(coverage, 3),
              "tex", crop.shape[1], "x", crop.shape[0])
        return True
    except Exception as e:
        print("PRINT_DECAL_ERRO", e)
        return False


_decal_ok = _print_decal()
if COLORS.get("has_print", True) and not _decal_ok:
    if COLORS.get("print_shape") == "faixas":
        for _i, _dz in enumerate((0.045, 0.0, -0.045)):
            _box("EstampaFaixa", (_chest_x + 0.004, 0, zmin + H * 0.72 + _dz),
                 (0.008, 0.115, 0.016), MATS["print"])
    else:
        _cyl("Estampa", (_chest_x - 0.004, 0, zmin + H * 0.72), 0.062, 0.006,
             MATS["print"], rot=(0, _math.radians(90), 0))
        _cyl("EstampaCentro", (_chest_x - 0.001, 0, zmin + H * 0.72), 0.032, 0.006,
             MATS["white"], rot=(0, _math.radians(90), 0))

# pants pockets + stitching (front hips)
_hips = [v for v in verts if 0.46 < (v.z - zmin) / H < 0.54 and abs(v.y) < 0.18]
_hip_x = max(v.x for v in _hips) if _hips else 0.12
if not COLORS.get("shorts"):
    for _sy in (1, -1):
        _box("Bolso", (_hip_x - 0.025, _sy * 0.088, zmin + H * 0.50),
             (0.008, 0.038, 0.048), MATS["jeans"], rot=(_sy * _math.radians(12), 0, 0))
        _box("CosturaBolso", (_hip_x + 0.004, _sy * 0.095, zmin + H * 0.545),
             (0.005, 0.034, 0.005), MATS["stitch"])
    _box("CosturaCinto", (_hip_x + 0.002, 0, zmin + H * 0.535),
         (0.005, 0.07, 0.005), MATS["stitch"])


# --- clothing detail: pants front crease ---
if not COLORS.get("shorts"):
    for _sy in (1, -1):
        # front crease line down each leg + folded ankle cuff
        _box("VincoCalca", (_hip_x - 0.055, _sy * 0.085, zmin + H * 0.30),
             (0.005, 0.007, H * 0.13), MATS["jeans"])

# shoes: sole, toe cap, laces (feet clusters at bottom, lateral = Y)
_feet = [v for v in verts if (v.z - zmin) / H < 0.06]
for _sy in (1, -1):
    _foot = [v for v in _feet if v.y * _sy > 0.02]
    if not _foot:
        continue
    _fx0, _fx1 = min(v.x for v in _foot), max(v.x for v in _foot)
    _fy = sum(v.y for v in _foot) / len(_foot)
    _box("Sola", ((_fx0 + _fx1) / 2, _fy, zmin + 0.012),
         ((_fx1 - _fx0) / 2 + 0.008, 0.055, 0.014), MATS["sole"])
    _accent = MATS["print"] if COLORS.get("has_print") else MATS["shoe"]
    _box("Entressola", ((_fx0 + _fx1) / 2, _fy, zmin + 0.027),
         ((_fx1 - _fx0) / 2, 0.053, 0.007), _accent)
    _sphere("Calcanhar", (_fx0 + 0.018, _fy, zmin + H * 0.032),
            (0.035, 0.052, 0.038), _accent)
    _sphere("Biqueira", (_fx1 - 0.02, _fy, zmin + H * 0.028),
            (0.045, 0.05, 0.028), MATS["white"])
    for _i in range(3):
        _cyl("Cadarco", (_fx1 - 0.055 - _i * 0.028, _fy, zmin + H * 0.048),
             0.006, 0.07, MATS["white"], rot=(_math.radians(90), 0, 0))

# simple fingers at hand bottoms (hands hang beside thighs)
_hands = [v for v in verts if 0.42 < (v.z - zmin) / H < 0.56 and abs(v.y) > 0.22]
for _sy in (1, -1):
    _hand = [v for v in _hands if v.y * _sy > 0]
    if not _hand:
        continue
    _hx = sum(v.x for v in _hand) / len(_hand)
    _hy = sum(v.y for v in _hand) / len(_hand)
    _hz = min(v.z for v in _hand)
    for _i in range(4):
        _cyl("Dedo", (_hx + (_i - 1.5) * 0.016, _hy, _hz - 0.018),
             0.0075, 0.045, MATS["skin"])


# --- dress flare, backpack, collar and sleeve cuffs (rodada 4) ---
if (COLORS.get("vestido") or COLORS.get("subtipo")=="vestido"):
    _skirt_top = 0.545
    # rodada 11: A-line frustum (waist -> hem) instead of two stacked
    # spheres, which read as a bulbous pot; hem flare follows length
    _hem_r = 0.175 + max(0.0, _skirt_top - _hem_z) * 0.10
    _skirt = _pcyl("SaiaVestido", (0, 0, zmin + H * (_skirt_top + _hem_z) / 2),
                   _hem_r, H * max(0.06, _skirt_top - _hem_z),
                   MATS["vestido"], r2=0.128, vertices=36)
    scale_about(_skirt, (0, 0, zmin + H * (_skirt_top + _hem_z) / 2),
                (0.80, 1.16, 1.0))
    _barra = _ptorus("BarraVestido", (0, 0, zmin + H * _hem_z), _hem_r,
                     0.010,
                     MATS["print"] if COLORS.get("has_print")
                     else MATS["vestido"], major_seg=36, minor_seg=8)
    scale_about(_barra, (0, 0, zmin + H * _hem_z), (0.80, 1.16, 1.0))
    _ptorus("CintoVestido", (0, 0, zmin + H * 0.545), 0.160, 0.016,
            MATS["print"], major_seg=32, minor_seg=8)
    for _i in range(10):  # hem pleats
        _a = _i * 2 * _math.pi / 10
        _box("PregaSaia", (_math.cos(_a) * _hem_r * 0.76,
                           _math.sin(_a) * _hem_r * 1.10,
                           zmin + H * (_hem_z + 0.06)),
             (0.007, 0.007, H * 0.038), MATS["vestido"],
             rot=(0, _math.cos(_a) * 0.22, 0))
if COLORS.get("mochila"):
    _box("Mochila", (-0.205, 0, zmin + H * 0.685),
         (0.095, 0.165, H * 0.125), MATS["mochila"])
    _box("BolsoMochila", (-0.295, 0, zmin + H * 0.645),
         (0.035, 0.115, H * 0.075), MATS["print"])
    _box("TampaMochila", (-0.21, 0, zmin + H * 0.80),
         (0.10, 0.17, 0.035), MATS["mochila"])
    _ptorus("AlcaMochila", (-0.20, 0, zmin + H * 0.845), 0.055, 0.014,
            MATS["dark"], rot=(0, _math.radians(90), 0),
            major_seg=20, minor_seg=8)
    for _sy in (1, -1):  # shoulder straps over the chest
        _box("AlcaOmbro", (0.055, _sy * 0.115, zmin + H * 0.755),
             (0.045, 0.024, H * 0.065), MATS["mochila"],
             rot=(0, _math.radians(-18), 0))
        _box("FivelaAlca", (_chest_x + 0.01, _sy * 0.115, zmin + H * 0.68),
             (0.012, 0.036, 0.028), MATS["dark"])
# shirt collar ring + sleeve cuffs (clothing finish)
_ptorus("GolaCamiseta", (0.01, 0, zmin + H * 0.838), 0.082, 0.020,
        MATS["print"] if COLORS.get("has_print") else MATS["shirt"],
        major_seg=28, minor_seg=8)
for _sy in (1, -1):
    _arm = [v for v in verts if 0.60 < (v.z - zmin) / H < 0.72
            and v.y * _sy > 0.20]
    if _arm:
        _ax = sum(v.x for v in _arm) / len(_arm)
        _ay = sum(v.y for v in _arm) / len(_arm)
        _sphere("PunhoManga", (_ax, _ay,
                               zmin + H * (0.655 if not COLORS.get("long_sleeve")
                                           else max(0.56, _sleeve_z - 0.02))),
                (0.062, 0.062, 0.045), MATS["sleeve"])

# --- rodada 17 fine clothing detail: belt, seams, pocket, shoes ---
_vestido = COLORS.get("vestido") or COLORS.get("subtipo") == "vestido"
# collar ribbing: second smaller ring inside the collar
_ptorus("GolaCostura", (0.01, 0, zmin + H * 0.846), 0.068, 0.009,
        MATS["stitch"], major_seg=24, minor_seg=6)
# shoulder seams + shirt side seams
_torso_y = max((abs(v.y) for v in verts
                if 0.60 < (v.z - zmin) / H < 0.80 and abs(v.y) < 0.22),
               default=0.17)
for _sy in (1, -1):
    _box("CosturaOmbro", (0.0, _sy * _torso_y * 0.82, zmin + H * 0.812),
         (0.055, 0.008, 0.010), MATS["stitch"],
         rot=(_sy * _math.radians(18), 0, 0))
    # (side seam removed: torso width varies with z, the straight
    # stitch box floated beside the body like a string in preview)
if not _vestido:
    # chest pocket when the shirt has no print competing with it
    if not COLORS.get("has_print"):
        _box("BolsoPeito", (_chest_x - 0.002, -0.072, zmin + H * 0.745),
             (0.010, 0.036, 0.046), MATS["shirt"])
        _box("CosturaBolsoPeito", (_chest_x + 0.006, -0.072,
                                   zmin + H * 0.788),
             (0.005, 0.038, 0.006), MATS["stitch"])
    # belt + buckle + loops over the waistband
    _cinto = _ptorus("Cinto", (0, 0, zmin + H * 0.542), 0.152, 0.019,
                     MATS["cinto"], major_seg=32, minor_seg=8)
    scale_about(_cinto, (0, 0, zmin + H * 0.542), (0.84, 1.06, 1.0))
    _box("FivelaCinto", (_hip_x + 0.018, 0, zmin + H * 0.542),
         (0.010, 0.038, 0.030), MATS["white"])
    for _ly in (-0.11, -0.055, 0.055, 0.11):
        _box("PassanteCinto", (_hip_x - 0.018, _ly, zmin + H * 0.542),
             (0.018, 0.012, 0.034), MATS["jeans"])
    # fly stitch + knee crease + ankle cuffs
    _box("CosturaBraguilha", (_hip_x + 0.004, 0, zmin + H * 0.495),
         (0.005, 0.006, H * 0.035), MATS["stitch"])
    if not COLORS.get("shorts"):
        for _sy in (1, -1):
            _box("VincoJoelho", (_hip_x - 0.075, _sy * 0.085,
                                 zmin + H * 0.27),
                 (0.005, 0.045, 0.006), MATS["jeans"])
            _barra_calca = _ptorus(
                "BarraCalca", (-0.01, _sy * 0.085, zmin + H * 0.075),
                0.056, 0.013, MATS["jeans"], major_seg=20, minor_seg=6)
            scale_about(_barra_calca, (-0.01, _sy * 0.085,
                                       zmin + H * 0.075), (0.82, 1.0, 1.0))
# shoe side stripe, lace eyelets, heel tab (feet clusters, lateral Y)
for _sy in (1, -1):
    _foot = [v for v in _feet if v.y * _sy > 0.02]
    if not _foot:
        continue
    _fx0, _fx1 = min(v.x for v in _foot), max(v.x for v in _foot)
    _fy = sum(v.y for v in _foot) / len(_foot)
    _box("FaixaTenis", ((_fx0 + _fx1) / 2, _fy + _sy * 0.056,
                        zmin + H * 0.030),
         ((_fx1 - _fx0) / 2 - 0.01, 0.006, 0.014),
         MATS["print"] if COLORS.get("has_print") else MATS["dark"])
    for _i in range(3):
        _psphere("IlhosTenis", (_fx1 - 0.055 - _i * 0.028, _fy + 0.032,
                                zmin + H * 0.050),
                 (0.007, 0.007, 0.005), MATS["dark"], segments=10, rings=6)
        _psphere("IlhosTenis", (_fx1 - 0.055 - _i * 0.028, _fy - 0.032,
                                zmin + H * 0.050),
                 (0.007, 0.007, 0.005), MATS["dark"], segments=10, rings=6)
    _box("PuxadorCalcanhar", (_fx0 - 0.004, _fy, zmin + H * 0.055),
         (0.008, 0.016, 0.028), MATS["dark"])
# hair strand grooves over the crown (darker shade lines)
if not COLORS.get("hat"):
    for _i in range(5):
        _a = (_i / 4 - 0.5) * 1.5
        _box("FioCabelo", (_hcx + _math.sin(_a) * _head_r * 0.55,
                           _math.cos(_a) * _head_r * 0.35,
                           _hair_top_z + _head_r * 0.52),
             (_head_r * 0.55, 0.008, 0.010), MATS["dark"],
             rot=(0, _math.radians(-18), _a * 0.6))

# rodada 34: relogio no pulso esquerdo (pulseira + caixa + visor)
if COLORS.get("relogio"):
    _wrist = [v for v in verts if 0.50 < (v.z - zmin) / H < 0.58
              and v.y > 0.20]
    if _wrist:
        _wx = sum(v.x for v in _wrist) / len(_wrist)
        _wy = sum(v.y for v in _wrist) / len(_wrist)
        _wz = zmin + H * 0.545
        _ptorus("PulseiraRelogio", (_wx, _wy, _wz), 0.048, 0.014,
                MATS["relogio"], major_seg=20, minor_seg=8)
        _cyl("CaixaRelogio", (_wx + 0.045, _wy, _wz + 0.01), 0.032, 0.018,
             MATS["silver"], rot=(0, _math.radians(90), 0))
        _cyl("VisorRelogio", (_wx + 0.056, _wy, _wz + 0.01), 0.026, 0.006,
             MATS["dark"], rot=(0, _math.radians(90), 0))

# rodada 85: gravata + botoes da camisa, brinco de argola,
# pulseira com pingente (so quando detectados na foto)
if COLORS.get("gravata"):
    _grav_m = mat("GravataCor", col("gravata_cor", (0.45, 0.02, 0.04)),
                  0.6, "fabric", 4.0)
    _box("NoGravata", (_chest_x + 0.012, 0, zmin + H * 0.822),
         (0.016, 0.026, 0.030), _grav_m)
    _box("CorpoGravata", (_chest_x + 0.010, 0, zmin + H * 0.715),
         (0.010, 0.030, H * 0.085), _grav_m)
    _pcone("PontaGravata", (_chest_x + 0.010, 0, zmin + H * 0.615),
           0.030, H * 0.045, _grav_m, rot=(_math.radians(180), 0, 0),
           vertices=4)
    for _i in range(4):
        _psphere("BotaoCamisa",
                 (_chest_x + 0.008, 0.052, zmin + H * (0.79 - _i * 0.055)),
                 (0.008, 0.008, 0.008), MATS["white"],
                 segments=10, rings=6)
if COLORS.get("brinco"):
    for _sy in (1, -1):
        _ptorus("Brinco", (_hcx - _head_r * 0.05,
                           _sy * (_hy_max if _sy > 0 else -_hy_min) * 1.0,
                           zmin + H * 0.895),
                _head_r * 0.13, 0.006, MATS["silver"],
                rot=(_math.radians(90), 0, 0), major_seg=18, minor_seg=6)
if COLORS.get("pulseira"):
    _pul_m = mat("PulseiraCor", col("pulseira_cor", (0.6, 0.05, 0.4)),
                 0.45, "plastic", 3.0)
    _wrist2 = [v for v in verts if 0.50 < (v.z - zmin) / H < 0.58
               and v.y < -0.20]
    if _wrist2:
        _wx2 = sum(v.x for v in _wrist2) / len(_wrist2)
        _wy2 = sum(v.y for v in _wrist2) / len(_wrist2)
        _ptorus("Pulseira", (_wx2, _wy2, zmin + H * 0.545), 0.048,
                0.013, _pul_m, major_seg=20, minor_seg=8)
        _psphere("PingentePulseira", (_wx2 + 0.045, _wy2,
                                      zmin + H * 0.525),
                 (0.016, 0.016, 0.020), MATS["silver"],
                 segments=12, rings=8)

# rodada 95: cachecol (volta no pescoco + ponta no peito com
# franja) e luva nas duas maos (so quando detectados)
if COLORS.get("cachecol"):
    _cac_m = mat("CachecolCor", col("cachecol_cor", (0.5, 0.05, 0.08)),
                 0.85, "fabric", 4.0)
    _volta = _ptorus("Cachecol", (_hcx - _head_r * 0.15, 0,
                                  zmin + H * 0.845),
                     _head_r * 0.92, _head_r * 0.30, _cac_m,
                     major_seg=28, minor_seg=10)
    scale_about(_volta, (_hcx - _head_r * 0.15, 0, zmin + H * 0.845),
                (0.92, 1.05, 0.72))
    _box("PontaCachecol", (_chest_x + 0.012, 0.055, zmin + H * 0.725),
         (0.012, 0.052, H * 0.085), _cac_m)
    for _i in range(4):
        _box("FranjaCachecol",
             (_chest_x + 0.012, 0.022 + _i * 0.022, zmin + H * 0.632),
             (0.006, 0.007, H * 0.014), _cac_m)
if COLORS.get("luva"):
    _luv_m = mat("LuvaCor", col("luva_cor", (0.05, 0.10, 0.45)),
                 0.8, "fabric", 4.0)
    for _sy in (1, -1):
        _mao = [v for v in verts if 0.42 < (v.z - zmin) / H < 0.56
                and (_sy * v.y) > 0.20]
        if _mao:
            _mx = sum(v.x for v in _mao) / len(_mao)
            _my = sum(v.y for v in _mao) / len(_mao)
            _psphere("Luva", (_mx, _my, zmin + H * 0.488),
                     (0.052, 0.052, 0.075), _luv_m,
                     segments=16, rings=12)
            _ptorus("PunhoLuva", (_mx, _my, zmin + H * 0.545),
                    0.048, 0.016, _luv_m, major_seg=18, minor_seg=8)

# rodada 123: detalhe fino de roupa que faltava — bolsos
# dianteiros da calca (costura diagonal), botao do jeans, barra
# da camiseta e sulcos do solado do tenis
if not _vestido:
    for _sy in (1, -1):
        _praw("BolsoCalca", (_hip_x + 0.002, _sy * 0.105,
                            zmin + H * 0.505),
             (0.004, 0.040, 0.006), MATS["stitch"],
             rot=(_sy * _math.radians(38), 0, 0))
        _praw("BolsoCalcaBaixo", (_hip_x - 0.004, _sy * 0.128,
                                 zmin + H * 0.472),
             (0.004, 0.006, H * 0.020), MATS["stitch"])
    _cyl("BotaoJeans", (_hip_x + 0.020, 0, zmin + H * 0.542),
         0.015, 0.009, MATS["silver"], rot=(0, _math.radians(90), 0))
    _barra = _ptorus("BarraCamiseta", (0, 0, zmin + H * 0.568),
                     0.155, 0.015, MATS["shirt"],
                     major_seg=24, minor_seg=6)
    scale_about(_barra, (0, 0, zmin + H * 0.568), (0.84, 1.06, 0.75))
for _sy in (1, -1):
    _foot = [v for v in _feet if v.y * _sy > 0.02]
    if not _foot:
        continue
    _fx0, _fx1 = min(v.x for v in _foot), max(v.x for v in _foot)
    _fy = sum(v.y for v in _foot) / len(_foot)
    for _i in range(4):
        _praw("SulcoSolado",
             (_fx0 + (_fx1 - _fx0) * (0.18 + _i * 0.21),
              _fy + _sy * 0.058, zmin + H * 0.012),
             (0.008, 0.006, 0.012), MATS["dark"])

# merge detail objects by material (curls, spikes, folds...) so the
# .glb stays small; body mesh and photo decal stay untouched
def _join_details():
    from collections import defaultdict as _dd
    _groups = _dd(list)
    for _o in list(bpy.context.scene.objects):
        if _o.type != "MESH" or _o is body or _o.name == "EstampaFoto":
            continue
        if not _o.data.materials:
            continue
        _groups[_o.data.materials[0].name].append(_o)
    for _name, _objs in _groups.items():
        if len(_objs) < 2:
            continue
        bpy.ops.object.select_all(action="DESELECT")
        for _o in _objs:
            _o.select_set(True)
        bpy.context.view_layer.objects.active = _objs[0]
        try:
            bpy.ops.object.join()
            _objs[0].name = "Pessoa_" + _name  # rodada 20: nome legivel
        except Exception as _e:
            print("JOIN_ERRO", _name, _e)
    bpy.ops.object.select_all(action="DESELECT")

apply_pending()
if os.environ.get("SOL_LIGHT_MODE") != "1":
    _join_details()

# rodada 61: pose entregue mais perto da foto, deformando TODAS as
# pecas juntas no fim (roupa/acessorios acompanham; humano base e
# o mesmo, sem placa/relevo). Sentado: coxa pra frente + canela
# pra baixo + banco simples removivel. Deitado: corpo gira pra
# horizontal (frente pra cima) + tapete. Costas: gira 180 graus.
def _aplicar_pose():
    if _POSE not in ("sentado", "deitado", "costas"):
        return
    _objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    _pts = [o.matrix_world @ v.co for o in _objs for v in o.data.vertices]
    _zmin = min(v.z for v in _pts); _zmax = max(v.z for v in _pts)
    _xmin = min(v.x for v in _pts); _H = _zmax - _zmin
    def _transf(x, y, z):
        if _POSE == "costas":
            return (-x, -y, z)
        if _POSE == "deitado":
            return (z - _zmin, y, _zmin + (x - _xmin))
        # sentado
        _hip = _zmin + 0.52 * _H; _coxa = 0.25 * _H
        if z >= _hip:
            return (x, y, z - 0.23 * _H)
        _d = _hip - z
        _blend = min(1.0, _d / (0.05 * _H))
        _blend = _blend * _blend * (3 - 2 * _blend)
        if _d <= _coxa:
            _nx, _nz = x + _d * 0.95, _hip - _d * 0.12
        else:
            _nx = x + _coxa * 0.95 + (_d - _coxa) * 0.05
            _nz = _hip - _coxa * 0.12 - (_d - _coxa) * 0.95
        return (x + (_nx - x) * _blend, y,
                z - 0.23 * _H + (_nz - z) * _blend)
    for _o in _objs:
        _inv = _o.matrix_world.inverted()
        for _v in _o.data.vertices:
            _w = _o.matrix_world @ _v.co
            _v.co = _inv @ __import__("mathutils").Vector(
                _transf(_w.x, _w.y, _w.z))
        _o.data.update()
    _wood = mat("BancoPoseMadeira", (0.30, 0.17, 0.08), 0.8, "wood", 2.0)
    if _POSE == "sentado":
        _seat_z = _zmin + 0.52 * _H - 0.23 * _H - 0.05
        _pbox("BancoPoseAssento", (-0.02, 0, _seat_z),
              (0.24, 0.30, 0.035), _wood, bevel_w=0.015)
        _leg_h = _seat_z - _zmin
        for _sx in (-0.18, 0.14):
            for _sy in (-0.24, 0.24):
                _pcyl("BancoPosePerna",
                      (_sx, _sy, _zmin + _leg_h / 2),
                      0.028, _leg_h, _wood, vertices=12)
    elif _POSE == "deitado":
        _pbox("TapetePose", (_H / 2, 0, _zmin + 0.012),
              (_H * 0.54, 0.42, 0.012),
              mat("TapetePoseCor", col("shirt", (0.2, 0.2, 0.4)),
                  0.9, "fabric", 4.0), bevel_w=0.01)
    apply_pending()
    _pts = [o.matrix_world @ v.co
            for o in bpy.context.scene.objects if o.type == "MESH"
            for v in o.data.vertices]
    print("POSE_OK", _POSE, "bbox",
          [round(max(v[i] for v in _pts) - min(v[i] for v in _pts), 3)
           for i in range(3)], "H_orig", round(_H, 3))

_aplicar_pose()

if preview and os.environ.get("SOL_NO_PREVIEW") != "1":
    from previa_estudio import render_studio
    # human front faces +X: azimuth measured from -Y, so ~68 deg
    # puts the camera front-right of the character
    render_studio(preview, azimuth=68,
                  elevation=0.55 if _POSE == "deitado" else 0.16,
                  res_x=640, res_y=800, target_frac=0.5)

bpy.ops.object.select_all(action="SELECT")
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB",
                          export_extras=True)  # rodada 20
print("GLB_EXPORTED", out)
