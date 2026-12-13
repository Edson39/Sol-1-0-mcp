"""Procedural textures for the 3D model bot, baked into images.

glTF only embeds image textures, so every procedural pattern here is
generated with numpy into a real bpy image (base color + tangent-space
normal map derived from a height field). The exporter then embeds the
PNGs in the .glb, so the texture shows outside Blender too.

Usage from a Blender script:
    import sys, os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from texturas import mat_textured
    m = mat_textured("Camiseta", (0.02, 0.15, 0.35), "fabric", rough=0.85)

Colors are linear RGB (same convention as extrair_cores.py output).
Kinds: fabric, denim, skin, hair, fur, scales, wood, metal, chrome,
plastic, paint, tire, rubber, glass, leather, leaf, plaster, roof.
"""
import os

import bpy
import numpy as np

# Modo leve (SOL_LIGHT_MODE=1): usado SO pelo MCP no Render free
# (512MB). O bot do Discord usa ~/workspace/tools/ sem esta variavel
# e continua com qualidade total.
LIGHT = os.environ.get("SOL_LIGHT_MODE") == "1"
_SIZE = 64 if LIGHT else 160
_cache = {}


def _blur(a, passes=2):
    for _ in range(passes):
        a = (a + np.roll(a, 1, 0) + np.roll(a, -1, 0)
             + np.roll(a, 1, 1) + np.roll(a, -1, 1)) / 5.0
    return a


def _noise(rng, size, cells):
    """Tileable smooth noise: random grid upscaled with wrap-around blur."""
    small = rng.random((cells, cells)).astype(np.float32)
    up = np.kron(small, np.ones((size // cells, size // cells), np.float32))
    if up.shape[0] != size:
        up = np.resize(up, (size, size))
    return _blur(up, max(2, size // cells // 2))


def _pattern(kind, size=_SIZE):
    """Return (shade, height): shade multiplies base color (~0.7-1.15),
    height in 0..1 feeds the normal map. Both tileable."""
    rng = np.random.default_rng(abs(hash(kind)) % (2 ** 31))
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    u, v = x / size, y / size
    fine = rng.random((size, size)).astype(np.float32)
    blotch = _noise(rng, size, 8)
    blotch2 = _noise(rng, size, 32)

    if kind == "fabric":
        weave = ((x // 2 + y // 2) % 2) * 0.5 + ((x // 2) % 2) * 0.5
        height = _blur(weave.astype(np.float32), 1)
        shade = 0.82 + 0.30 * height + 0.06 * (blotch2 - 0.5)
    elif kind == "denim":
        twill = ((x + y * 2) // 3) % 2
        height = _blur(twill.astype(np.float32), 1)
        shade = 0.82 + 0.28 * height + 0.08 * (fine - 0.5)
    elif kind == "skin":
        height = 0.5 + 0.25 * (blotch2 - 0.5) + 0.10 * (fine - 0.5)
        shade = 0.94 + 0.10 * (blotch - 0.5) + 0.05 * (blotch2 - 0.5)
    elif kind in ("hair", "fur"):
        strands = _noise(rng, size, 64)
        strands = np.repeat(strands[:, :1], size, axis=1) * 0.3 \
            + _blur(rng.random((size, size)).astype(np.float32), 1) * 0.0
        col = rng.random((1, size)).astype(np.float32)
        col = _blur(np.repeat(col, size, axis=0), 2)
        streak = 0.5 + 0.5 * np.sin((u * 34 + blotch * 14 + blotch2 * 5) * np.pi)
        height = 0.45 + 0.20 * streak + 0.15 * col
        shade = 0.90 + 0.15 * height + 0.05 * (fine - 0.5)
    elif kind == "scales":
        cells = _noise(rng, size, 16)
        edge = np.abs(np.gradient(_blur(cells, 3))[0]) \
            + np.abs(np.gradient(_blur(cells, 3))[1])
        height = np.clip(1.0 - edge * 6, 0, 1)
        shade = 0.78 + 0.35 * height + 0.12 * (blotch - 0.5)
    elif kind == "wood":
        rings = np.sin((u * 14 + blotch * 2.2 + blotch2 * 0.7) * 2 * np.pi)
        grain = 0.5 + 0.5 * rings
        streak = _blur(rng.random((size, size)).astype(np.float32), 1)
        height = 0.48 + 0.26 * grain + 0.14 * (streak - 0.5)
        shade = 0.83 + 0.28 * grain + 0.07 * (blotch2 - 0.5)
    elif kind in ("metal", "chrome"):
        rows = rng.random((size, 1)).astype(np.float32)
        brushed = _blur(np.repeat(rows, size, axis=1), 1)
        height = 0.5 + 0.10 * (brushed - 0.5)
        shade = 0.95 + 0.08 * (brushed - 0.5) + 0.04 * (blotch - 0.5)
    elif kind == "paint":
        flake = (fine > 0.92).astype(np.float32)
        height = 0.5 + 0.06 * (blotch2 - 0.5)
        shade = 0.96 + 0.07 * (blotch - 0.5) + 0.10 * flake
    elif kind == "tire":
        # chevron tread blocks with deep grooves
        chev = np.abs(((x + np.abs(y - size / 2) * 0.9) % 42) - 21)
        groove = (chev < 5) | ((y % 64) < 6)
        height = np.where(groove, 0.08, 0.85).astype(np.float32)
        height = _blur(height, 1)
        shade = 0.42 + 0.75 * height + 0.08 * (fine - 0.5)
    elif kind == "rubber":
        height = 0.5 + 0.2 * (blotch2 - 0.5) + 0.12 * (fine - 0.5)
        shade = 0.88 + 0.18 * (blotch2 - 0.5)
    elif kind == "glass":
        streak = np.exp(-((u + v - 0.75) ** 2) / 0.012) \
            + 0.6 * np.exp(-((u + v - 1.25) ** 2) / 0.02)
        height = np.full((size, size), 0.5, np.float32)
        shade = 0.90 + 0.20 * streak + 0.06 * (blotch - 0.5)
    elif kind == "leather":
        cells = _noise(rng, size, 24)
        edge = np.abs(np.gradient(_blur(cells, 2))[0]) \
            + np.abs(np.gradient(_blur(cells, 2))[1])
        height = np.clip(0.85 - edge * 5, 0, 1)
        shade = 0.84 + 0.25 * height + 0.06 * (fine - 0.5)
    elif kind == "leaf":
        height = 0.42 + 0.38 * blotch2 + 0.12 * (fine - 0.5)
        shade = 0.78 + 0.38 * blotch + 0.18 * (blotch2 - 0.5)
    elif kind == "plaster":
        height = 0.5 + 0.22 * (blotch2 - 0.5) + 0.10 * (fine - 0.5)
        shade = 0.93 + 0.11 * (blotch - 0.5) + 0.05 * (fine - 0.5)
    elif kind == "roof":
        rows = (y // 32) % 2
        cols = ((x + rows * 32) // 64) % 2
        tile = 0.5 + 0.5 * np.sin(u * 8 * np.pi + rows * np.pi)
        groove = ((y % 32) < 3) | (((x + rows * 32) % 64) < 3)
        height = np.where(groove, 0.15, 0.45 + 0.4 * tile).astype(np.float32)
        height = _blur(height, 1)
        shade = (0.72 + 0.38 * height) * (0.92 + 0.14 * cols)
    else:  # plastic and anything unknown: fine speckle
        height = 0.5 + 0.14 * (blotch2 - 0.5) + 0.08 * (fine - 0.5)
        shade = 0.94 + 0.10 * (blotch2 - 0.5) + 0.04 * (fine - 0.5)
    if kind not in ("tire", "glass"):
        shade = shade / max(0.85, min(1.0, float(shade.mean())))
    return (np.clip(shade, 0.25, 1.45).astype(np.float32),
            np.clip(height, 0, 1).astype(np.float32))


def _make_image(name, rgb_array, colorspace):
    """rgb_array: (h, w, 3) or (h, w, 4) float 0..1 LINEAR -> bpy image.

    An sRGB-tagged image stores sRGB-encoded bytes: writing linear
    values raw made Blender and the glTF exporter decode them a
    second time (orange 240,110,10 embedded as 222,40,1, rodada 11),
    darkening/shifting every textured color in preview and .glb.
    """
    rgb_array = np.clip(rgb_array.astype(np.float32), 0, 1)
    if colorspace == "sRGB":
        rgb = rgb_array[:, :, :3]
        enc = np.where(rgb <= 0.0031308, rgb * 12.92,
                       1.055 * np.power(rgb, 1 / 2.4) - 0.055)
        rgb_array = np.concatenate(
            [enc, rgb_array[:, :, 3:]], axis=2) \
            if rgb_array.shape[2] == 4 else enc
    h, w = rgb_array.shape[:2]
    if rgb_array.shape[2] == 3:
        alpha = np.ones((h, w, 1), np.float32)
        rgb_array = np.concatenate([rgb_array, alpha], axis=2)
    img = bpy.data.images.new(name, w, h, alpha=True)
    img.colorspace_settings.name = colorspace
    img.pixels.foreach_set(rgb_array[::-1].ravel().tolist())
    img.pack()
    return img


def _normal_map(height, strength=2.0):
    gy, gx = np.gradient(height)
    nx, ny = -gx * strength, gy * strength  # image y is flipped in Blender
    nz = np.ones_like(height)
    norm = np.sqrt(nx ** 2 + ny ** 2 + nz ** 2)
    return np.stack([nx / norm * 0.5 + 0.5,
                     ny / norm * 0.5 + 0.5,
                     nz / norm * 0.5 + 0.5], axis=2).astype(np.float32)


# kinds where a normal map is worth the extra embedded PNG
_NORMAL_KINDS = {"fabric", "denim", "wood", "tire", "leather", "scales",
                 "roof", "hair", "fur", "leaf"}


def mat_textured(name, rgb, kind="plastic", rough=0.6, metallic=0.0,
                 repeat=1.0, normal_strength=1.0):
    """Principled material with baked procedural base-color (+normal) image."""
    rgb = tuple(float(c) for c in rgb[:3])
    if LIGHT:  # material plano, sem imagem procedural/coat/sheen
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        bsdf = m.node_tree.nodes["Principled BSDF"]
        bsdf.inputs["Base Color"].default_value = (*rgb, 1)
        bsdf.inputs["Roughness"].default_value = max(rough, 0.55)
        bsdf.inputs["Metallic"].default_value = min(metallic, 0.35)
        if kind == "glass":
            bsdf.inputs["Alpha"].default_value = 0.55
            try:
                m.surface_render_method = "BLENDED"
            except Exception:
                pass
        return m
    key = (kind, tuple(round(c, 3) for c in rgb), round(repeat, 2))
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*rgb, 1)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metallic
    # product-like finish per kind (glTF exporter maps coat -> clearcoat)
    def _set(inp, value):
        if inp in bsdf.inputs:
            bsdf.inputs[inp].default_value = value
    if kind == "paint":
        _set("Coat Weight", 0.55)
        _set("Coat Roughness", 0.16)
        _set("Specular IOR Level", 0.5)
    elif kind == "glass":
        _set("Coat Weight", 0.6)
        _set("Coat Roughness", 0.12)
        _set("Specular IOR Level", 0.6)
        _set("Alpha", 0.55)
        try:
            m.surface_render_method = "BLENDED"
        except Exception:
            pass
    elif kind in ("chrome", "metal"):
        _set("Coat Weight", 0.2)
        _set("Coat Roughness", 0.12)
    elif kind == "plastic":
        _set("Coat Weight", 0.25)
        _set("Coat Roughness", 0.28)
    elif kind in ("fabric", "denim", "fur", "hair", "leaf"):
        _set("Sheen Weight", {"hair": 0.06, "fur": 0.08, "leaf": 0.0, "fabric": 0.06, "denim": 0.06}.get(kind, 0.12))
        _set("Sheen Roughness", 0.8)
        _set("Sheen Color", (*rgb, 1))
    elif kind == "skin":
        _set("Subsurface Weight", 0.18)
        _set("Subsurface Radius", (0.35, 0.12, 0.08))
        _set("Coat Weight", 0.12)
        _set("Coat Roughness", 0.45)
    elif kind in ("tire", "rubber"):
        bsdf.inputs["Roughness"].default_value = max(rough, 0.92)

    if key not in _cache:
        shade, height = _pattern(kind)
        base = np.clip(np.array(rgb, np.float32)[None, None, :]
                       * shade[:, :, None], 0, 1)
        tag = f"{kind}_{abs(hash(key)) % 99999}"
        base_img = _make_image(f"tex_{tag}", base, "sRGB")
        normal_img = None
        if kind in _NORMAL_KINDS:
            nstr = {"fur": 0.7, "hair": 0.9, "wood": 1.2, "leaf": 1.2}.get(kind, 2.0)
            normal_img = _make_image(f"nrm_{tag}",
                                     _normal_map(height, nstr), "Non-Color")
        _cache[key] = (base_img, normal_img)
    base_img, normal_img = _cache[key]

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (repeat, repeat, repeat)
    nt.links.new(tex_coord.outputs["UV"], mapping.inputs["Vector"])

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = base_img
    tex.extension = "REPEAT"
    nt.links.new(mapping.outputs["Vector"], tex.inputs["Vector"])
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])

    if normal_img is not None:
        ntex = nt.nodes.new("ShaderNodeTexImage")
        ntex.image = normal_img
        ntex.extension = "REPEAT"
        nt.links.new(mapping.outputs["Vector"], ntex.inputs["Vector"])
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.inputs["Strength"].default_value = normal_strength
        nt.links.new(ntex.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def image_from_rgba(name, rgba):
    """rgba: (h, w, 4) float 0..1, top row first, linear RGB -> bpy image."""
    return _make_image(name, np.clip(rgba, 0, 1).astype(np.float32), "sRGB")
