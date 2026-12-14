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

# rodada 200: modo leve (so pacote MCP, SOL_LIGHT_MODE=1 no
# ambiente dele) usa textura menor e sem mapas normal/rugosidade
# pra caber no teto de RAM do Render free; bot/site nao definem
# a variavel e seguem com qualidade total
_LEVE = os.environ.get("SOL_LIGHT_MODE") == "1"
_SIZE = 80 if _LEVE else 160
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
        # rodada 65: fio irregular (slub) horizontal + trama marcada
        slub = _blur(np.repeat(rng.random((size, 1)).astype(np.float32),
                               size, axis=1), 2)
        height = np.clip(height * 0.85 + slub * 0.30, 0, 1)
        # rodada 87: espinha-de-peixe sutil (diagonais alternadas)
        herr = ((x + np.where((y // 16) % 2, y, -y)) // 4) % 2
        height = np.clip(height + (herr - 0.5) * 0.10, 0, 1)
        shade = 0.78 + 0.38 * height + 0.08 * (blotch2 - 0.5)
    elif kind == "denim":
        twill = ((x + y * 2) // 3) % 2
        height = _blur(twill.astype(np.float32), 1)
        # rodada 87: fios verticais do urdume + desbotado irregular
        warp = 0.5 + 0.5 * np.sin(u * 160 * np.pi)
        height = np.clip(height * 0.85 + warp * 0.15, 0, 1)
        shade = (0.80 + 0.30 * height + 0.08 * (fine - 0.5)
                 + 0.14 * (blotch - 0.5))
    elif kind == "skin":
        pores = (fine > 0.94).astype(np.float32)
        height = (0.5 + 0.25 * (blotch2 - 0.5) + 0.10 * (fine - 0.5)
                  - pores * 0.18)
        shade = (0.94 + 0.10 * (blotch - 0.5) + 0.05 * (blotch2 - 0.5)
                 - pores * 0.05)
    elif kind in ("hair", "fur"):
        strands = _noise(rng, size, 64)
        strands = np.repeat(strands[:, :1], size, axis=1) * 0.3 \
            + _blur(rng.random((size, size)).astype(np.float32), 1) * 0.0
        col = rng.random((1, size)).astype(np.float32)
        col = _blur(np.repeat(col, size, axis=0), 2)
        streak = 0.5 + 0.5 * np.sin((u * 34 + blotch * 14 + blotch2 * 5) * np.pi)
        height = 0.45 + 0.20 * streak + 0.15 * col
        # rodada 87: fios de guarda (mechas claras esparsas)
        guard = np.clip(streak - 0.82, 0, 1) * 2.2
        shade = (0.88 + 0.16 * height + 0.05 * (fine - 0.5)
                 + 0.13 * guard)
    elif kind == "scales":
        cells = _noise(rng, size, 16)
        edge = np.abs(np.gradient(_blur(cells, 3))[0]) \
            + np.abs(np.gradient(_blur(cells, 3))[1])
        height = np.clip(1.0 - edge * 6, 0, 1)
        # rodada 87: borda inferior de cada escama (fileiras)
        rows = (y // 20) % 2
        arc = np.abs(((x + rows * 16) % 32) - 16) / 16
        lip = np.exp(-(((y % 20) - 17) ** 2) / 6.0) * (1 - arc * 0.5)
        height = np.clip(height - lip * 0.35, 0, 1)
        shade = (0.76 + 0.37 * height + 0.12 * (blotch - 0.5)
                 - lip * 0.10)
    elif kind == "wood":
        rings = np.sin((u * 14 + blotch * 2.2 + blotch2 * 0.7) * 2 * np.pi)
        grain = 0.5 + 0.5 * rings
        streak = _blur(rng.random((size, size)).astype(np.float32), 1)
        # rodada 65: veio fino entre os aneis + dois nos com aneis
        fine_grain = 0.5 + 0.5 * np.sin(
            (u * 95 + blotch * 9 + blotch2 * 3) * 2 * np.pi)
        knot = np.zeros_like(u)
        for kx, ky in ((0.30, 0.35), (0.74, 0.72)):
            dist = np.sqrt(((u - kx) * 1.6) ** 2 + (v - ky) ** 2)
            knot = np.maximum(knot, np.exp(-dist * 9)
                              * (0.6 + 0.4 * np.sin(dist * 90)))
        height = (0.46 + 0.24 * grain + 0.10 * fine_grain
                  + 0.16 * (streak - 0.5) - 0.22 * knot)
        shade = (0.80 + 0.30 * grain + 0.10 * fine_grain
                 + 0.07 * (blotch2 - 0.5) - 0.34 * knot)
    elif kind in ("metal", "chrome"):
        rows = rng.random((size, 1)).astype(np.float32)
        brushed = _blur(np.repeat(rows, size, axis=1), 1)
        # rodada 65: escovado anisotropico marcado + riscos finos
        fine_rows = np.repeat(rng.random((size, 1)).astype(np.float32),
                              size, axis=1)
        scratch = (rng.random((1, size)) > 0.985).astype(np.float32)
        scratch = _blur(np.repeat(scratch, size, axis=0), 1)
        height = (0.5 + 0.22 * (brushed - 0.5)
                  + 0.10 * (fine_rows - 0.5) - 0.18 * scratch)
        shade = (0.94 + 0.17 * (brushed - 0.5)
                 + 0.07 * (fine_rows - 0.5) - 0.12 * scratch
                 + 0.04 * (blotch - 0.5))
    elif kind == "paint":
        flake = (fine > 0.92).astype(np.float32)
        # rodada 87: casca-de-laranja fina + flocos metalicos
        peel = _noise(rng, size, 64)
        height = 0.5 + 0.10 * (peel - 0.5) + 0.04 * (blotch2 - 0.5)
        shade = (0.95 + 0.07 * (blotch - 0.5) + 0.10 * flake
                 + 0.05 * (peel - 0.5))
    elif kind == "tire":
        # chevron tread blocks with deep grooves
        chev = np.abs(((x + np.abs(y - size / 2) * 0.9) % 42) - 21)
        groove = (chev < 5) | ((y % 64) < 6)
        height = np.where(groove, 0.08, 0.85).astype(np.float32)
        height = _blur(height, 1)
        shade = 0.42 + 0.75 * height + 0.08 * (fine - 0.5)
    elif kind == "rubber":
        grain = _noise(rng, size, 64)
        height = (0.5 + 0.2 * (blotch2 - 0.5) + 0.12 * (fine - 0.5)
                  + 0.16 * (grain - 0.5))
        shade = 0.87 + 0.20 * (blotch2 - 0.5) + 0.08 * (grain - 0.5)
    elif kind == "glass":
        streak = np.exp(-((u + v - 0.75) ** 2) / 0.012) \
            + 0.6 * np.exp(-((u + v - 1.25) ** 2) / 0.02)
        height = np.full((size, size), 0.5, np.float32)
        shade = 0.90 + 0.20 * streak + 0.06 * (blotch - 0.5)
    elif kind == "leather":
        cells = _noise(rng, size, 24)
        edge = np.abs(np.gradient(_blur(cells, 2))[0]) \
            + np.abs(np.gradient(_blur(cells, 2))[1])
        # rodada 65: poros finos + vincos suaves de dobra
        pores = (fine > 0.93).astype(np.float32)
        crease = np.exp(-((v - 0.30 - 0.18 * np.sin(u * 6)) ** 2) / 0.0012) \
            + np.exp(-((v - 0.72 + 0.14 * np.cos(u * 5)) ** 2) / 0.0012)
        height = np.clip(0.88 - edge * 5.5 - pores * 0.35
                         - crease * 0.22, 0, 1)
        shade = (0.80 + 0.32 * height + 0.06 * (fine - 0.5)
                 - 0.10 * crease)
    elif kind == "leaf":
        # rodada 87: nervura central + laterais diagonais
        vein_c = np.exp(-((u - 0.5) ** 2) / 0.0006)
        vein_d = np.exp(-(((u + v * 0.55) % 0.25) - 0.125) ** 2 / 0.0004)
        vein = np.clip(vein_c + vein_d * 0.55, 0, 1)
        height = 0.42 + 0.38 * blotch2 + 0.12 * (fine - 0.5) \
            + vein * 0.22
        shade = (0.76 + 0.38 * blotch + 0.18 * (blotch2 - 0.5)
                 + vein * 0.14)
    elif kind == "plaster":
        sand = (fine > 0.90).astype(np.float32)
        arcs = 0.5 + 0.5 * np.sin((u * 3 + v * 2 + blotch * 1.5)
                                  * 2 * np.pi)
        height = (0.5 + 0.22 * (blotch2 - 0.5) + 0.10 * (fine - 0.5)
                  + sand * 0.10 + 0.06 * (arcs - 0.5))
        shade = (0.92 + 0.11 * (blotch - 0.5) + 0.05 * (fine - 0.5)
                 + 0.04 * (arcs - 0.5))
    elif kind == "roof":
        rows = (y // 32) % 2
        cols = ((x + rows * 32) // 64) % 2
        tile = 0.5 + 0.5 * np.sin(u * 8 * np.pi + rows * np.pi)
        groove = ((y % 32) < 3) | (((x + rows * 32) % 64) < 3)
        height = np.where(groove, 0.15, 0.45 + 0.4 * tile).astype(np.float32)
        height = _blur(height, 1)
        shade = (0.72 + 0.38 * height) * (0.92 + 0.14 * cols)
    else:  # plastic and anything unknown: fine speckle
        # rodada 87: micrograo de molde (textura de injecao)
        grain = _noise(rng, size, 64)
        height = (0.5 + 0.14 * (blotch2 - 0.5) + 0.08 * (fine - 0.5)
                  + 0.14 * (grain - 0.5))
        shade = (0.94 + 0.10 * (blotch2 - 0.5) + 0.04 * (fine - 0.5)
                 + 0.05 * (grain - 0.5))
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
                 "roof", "hair", "fur", "leaf", "metal", "chrome"}
# rodada 65: mapa de rugosidade por tipo (brilho varia com a
# textura: veio/pore/escovado brilham diferente do resto)
_ROUGH_KINDS = {"wood", "fabric", "denim", "leather", "metal",
                "chrome", "paint", "plastic"}
_rough_cache = {}
_normal_cache = {}  # rodada 189: normal so depende do kind


def mat_textured(name, rgb, kind="plastic", rough=0.6, metallic=0.0,
                 repeat=1.0, normal_strength=1.0):
    """Principled material with baked procedural base-color (+normal) image."""
    rgb = tuple(float(c) for c in rgb[:3])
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
        if kind in _NORMAL_KINDS and not _LEVE:
            # rodada 189: o mapa normal e identico pra toda cor
            # do mesmo kind, mas era gerado/embutido de novo por
            # cor (moto: 23 imagens, normais repetidos). Cache
            # por kind corta imagens duplicadas do .glb sem
            # mudar um pixel do visual.
            if kind not in _normal_cache:
                nstr = {"fur": 0.7, "hair": 0.9, "wood": 1.2, "leaf": 1.2}.get(kind, 2.0)
                # rodada 189: normal/rugosidade sao mapas suaves;
                # metade da resolucao (80px) nao muda o visual na
                # previa e corta ~3/4 dos bytes desses PNGs
                _normal_cache[kind] = _make_image(
                    f"nrm_{kind}",
                    _normal_map(height, nstr)[::2, ::2],
                    "Non-Color")
            normal_img = _normal_cache[kind]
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

    if kind in _ROUGH_KINDS and not _LEVE:
        _rk = (kind, round(float(rough), 2))
        if _rk not in _rough_cache:
            _sh, _ht = _pattern(kind)
            _rv = np.clip(rough + (0.5 - _ht) * 0.28, 0.05, 1.0)
            _rough_cache[_rk] = _make_image(
                f"rgh_{kind}_{int(rough * 100)}",
                np.repeat(_rv[::2, ::2, None], 3, axis=2).astype(np.float32),
                "Non-Color")
        _rtex = nt.nodes.new("ShaderNodeTexImage")
        _rtex.image = _rough_cache[_rk]
        _rtex.extension = "REPEAT"
        nt.links.new(mapping.outputs["Vector"], _rtex.inputs["Vector"])
        nt.links.new(_rtex.outputs["Color"],
                     bsdf.inputs["Roughness"])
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
