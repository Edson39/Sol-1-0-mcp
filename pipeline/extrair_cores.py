#!/usr/bin/env python3
"""Analyze a background-removed image for the !modelo3d bot.

Usage: extrair_cores.py <cut.png> <colors.json>

Outputs JSON with:
- tipo: "humano" | "carro" | "moto" | "cadeira" | "animal" | "aviao" |
  "barco" | "bicicleta" | "robo" | "dinossauro" | "casa" | "arvore" |
  "guitarra" | "objeto" | "caminhao" (subtipo onibus) | "trem" |
  "helicoptero" | "foguete" | "sofa" | "tenis"
  (animal subtipos: cao/felino/ave/peixe/cavalo)
  (simple shape/color heuristics on the alpha mask; person images keep
  the approved base-human customization path, everything else is built
  from scratch with Blender primitives — never a relief plate)
- outfit colors for humans (hair/skin/shirt/jeans/shoe) + accessory
  flags (hat, glasses, beard, long_sleeve, shorts) with colors
- dominant colors (principal/secundaria/detalhe/escura) for objects,
  plus per-region colors (regiao_topo/meio/base/esquerda/direita) so
  builders can distribute the image's colors across the model
- if several separate subjects are present, only the largest connected
  component (the main subject) is analyzed
"""
import json
import os
import statistics
import sys
from collections import Counter

from PIL import Image


def srgb_to_linear(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lin(rgb):
    return [round(srgb_to_linear(c), 4) for c in rgb]


def keep_main_subject(im):
    """If the alpha mask has several separate subjects, keep only the
    largest connected component so classification/colors describe the
    main subject, not the crowd. Works on a downscaled mask."""
    alpha = im.getchannel("A")
    scale = max(1, max(im.width, im.height) // 220)
    small = alpha.resize((max(1, im.width // scale), max(1, im.height // scale)))
    # dilate so parts of one subject separated by small gaps (head/torso,
    # hat, held object) stay one component; separate people stay separate
    from PIL import ImageFilter
    small = small.filter(ImageFilter.MaxFilter(7))
    w, h = small.size
    px = small.load()
    seen = [[False] * w for _ in range(h)]
    comps = []
    for sy in range(h):
        for sx in range(w):
            if seen[sy][sx] or px[sx, sy] <= 128:
                continue
            stack, comp = [(sx, sy)], []
            seen[sy][sx] = True
            while stack:
                x, y = stack.pop()
                comp.append((x, y))
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if 0 <= nx < w and 0 <= ny < h and not seen[ny][nx] and px[nx, ny] > 128:
                        seen[ny][nx] = True
                        stack.append((nx, ny))
            comps.append(comp)
    if len(comps) < 2:
        return im
    comps.sort(key=len, reverse=True)
    # thin-but-long extra components are rotor/wing/mast, not clutter:
    # isolating the main subject would amputate them
    def _cb(c):
        xs=[p[0] for p in c]; ys=[p[1] for p in c]
        return max(xs)-min(xs)+1, max(ys)-min(ys)+1
    mw,mh=_cb(comps[0])
    for c in comps[1:]:
        cw,ch=_cb(c)
        if (cw>0.45*mw and ch<0.30*mh) or (ch>0.45*mh and cw<0.30*mw):
            return im
    total = sum(len(c) for c in comps)
    # only isolate when there is a clear main subject + real extras
    if len(comps[0]) / total > 0.92 or len(comps[1]) / total < 0.04:
        return im
    mask = Image.new("L", (w, h), 0)
    mp = mask.load()
    for x, y in comps[0]:
        mp[x, y] = 255
    mask = mask.resize(im.size, Image.NEAREST)
    from PIL import ImageChops
    im.putalpha(ImageChops.multiply(alpha, mask))
    return im


def find_components(im):
    """Connected alpha components (no dilation) with bboxes in original
    coords. Used to detect multi-view sheets (e.g. 6 views of a bike)."""
    alpha = im.getchannel("A")
    scale = max(1, max(im.width, im.height) // 260)
    small = alpha.resize((max(1, im.width // scale), max(1, im.height // scale)))
    w, h = small.size
    px = small.load()
    seen = [[False] * w for _ in range(h)]
    comps = []
    for sy in range(h):
        for sx in range(w):
            if seen[sy][sx] or px[sx, sy] <= 128:
                continue
            stack, pts = [(sx, sy)], []
            seen[sy][sx] = True
            while stack:
                x, y = stack.pop()
                pts.append((x, y))
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if 0 <= nx < w and 0 <= ny < h and not seen[ny][nx] and px[nx, ny] > 128:
                        seen[ny][nx] = True
                        stack.append((nx, ny))
            if len(pts) < 30:
                continue
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            comps.append({"pts": pts, "area": len(pts),
                          "bbox": (min(xs) * scale, min(ys) * scale,
                                   (max(xs) + 1) * scale, (max(ys) + 1) * scale),
                          "scale": scale, "sw": w, "sh": h})
    for c in comps:
        bw = c["bbox"][2] - c["bbox"][0]
        bh = max(1, c["bbox"][3] - c["bbox"][1])
        c["aspect"] = bw / bh
    comps.sort(key=lambda c: -c["area"])
    return comps


def mask_to_component(im, comp):
    from PIL import ImageChops, ImageFilter
    mask = Image.new("L", (comp["sw"], comp["sh"]), 0)
    mp = mask.load()
    for x, y in comp["pts"]:
        mp[x, y] = 255
    mask = mask.filter(ImageFilter.MaxFilter(5)).resize(im.size, Image.NEAREST)
    im.putalpha(ImageChops.multiply(im.getchannel("A"), mask))
    return im


class Img:
    def __init__(self, path):
        raw = Image.open(path).convert("RGBA")
        if os.environ.get("SOL_LIGHT_MODE") == "1" and max(raw.size) > 640:
            raw.thumbnail((640, 640), Image.Resampling.LANCZOS)
        self.folha_vistas = False
        self.largura_frontal_frac = None
        self.n_vistas = 1
        comps = find_components(raw)
        total = sum(c["area"] for c in comps) or 1
        big = [c for c in comps if c["area"] / total > 0.05]
        profile = [c for c in big if c["aspect"] > 1.22]
        if len(big) >= 3 and profile:
            # multi-view sheet: analyze the largest profile view; a
            # narrow tall view (front/back) gives the real width ratio
            self.folha_vistas = True
            self.n_vistas = len(big)
            chosen = max(profile, key=lambda c: c["area"])
            frontal = [c for c in big if c["aspect"] < 0.8]
            if frontal:
                f = max(frontal, key=lambda c: c["area"])
                pw = chosen["bbox"][2] - chosen["bbox"][0]
                self.largura_frontal_frac = round(
                    (f["bbox"][2] - f["bbox"][0]) / max(1, pw), 3)
            self.im = mask_to_component(raw, chosen)
        else:
            self.im = keep_main_subject(raw)
        # bbox from a thresholded alpha: the soft halo u2netp leaves
        # around a small subject in a busy scene otherwise inflates
        # the box (mostly vertically) and poisons every fraction —
        # this was most of the remaining small-in-clutter misses
        _alpha = self.im.getchannel("A")
        self.bbox = (_alpha.point(lambda v: 255 if v > 64 else 0).getbbox()
                     or _alpha.getbbox()
                     or (0, 0, self.im.width, self.im.height))
        self.px = self.im.load()
        self.left, self.top, self.right, self.bottom = self.bbox
        self.w = max(1, self.right - self.left)
        self.h = max(1, self.bottom - self.top)

    def samples(self, y0, y1, x0, x1):
        out = []
        step_y = max(1, self.h // 160)
        step_x = max(1, self.w // 160)
        for y in range(int(self.top + y0 * self.h), int(self.top + y1 * self.h), step_y):
            for x in range(int(self.left + x0 * self.w), int(self.left + x1 * self.w), step_x):
                r, g, b, a = self.px[x, y]
                if a > 128:
                    out.append((r, g, b))
        return out

    def band_color(self, y0, y1, x0, x1, fallback):
        s = self.samples(y0, y1, x0, x1)
        if len(s) < 20:
            return fallback
        return lin([statistics.median([c[i] for c in s]) for i in range(3)])

    def band_fill(self, y0, y1):
        """Fraction of the bbox width covered by foreground in a band."""
        rows = []
        step_y = max(1, self.h // 60)
        for y in range(int(self.top + y0 * self.h), int(self.top + y1 * self.h), step_y):
            xs = [x for x in range(self.left, self.right, max(1, self.w // 200))
                  if self.px[x, y][3] > 128]
            if xs:
                rows.append((max(xs) - min(xs)) / self.w)
        return statistics.median(rows) if rows else 0.0

    def band_density(self, y0, y1, x0=0.0, x1=1.0):
        total = fg = 0
        step_y = max(1, self.h // 80)
        step_x = max(1, self.w // 80)
        for y in range(int(self.top + y0 * self.h), int(self.top + y1 * self.h), step_y):
            for x in range(int(self.left + x0 * self.w), int(self.left + x1 * self.w), step_x):
                total += 1
                if self.px[x, y][3] > 128:
                    fg += 1
        return fg / total if total else 0.0


def is_skin(rgb):
    r, g, b = rgb
    # saturated red/orange paint (rocket, helicopter, fish fin) is
    # not skin: real skin keeps the red-green gap moderate
    return (r > 90 and r > g > b and 30 < (r - b) < 150
            and (r - g) < 85 and r < 250)


def frac(samples, pred):
    return sum(1 for s in samples if pred(s)) / len(samples) if samples else 0.0


def luminance(rgb):
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def dominant_colors(img, k=4):
    s = img.samples(0, 1, 0, 1)
    if not s:
        return [[0.5, 0.5, 0.5]] * k
    buckets = Counter((r // 32, g // 32, b // 32) for r, g, b in s)
    out = []
    for (br, bg, bb), _ in buckets.most_common(k * 3):
        center = (br * 32 + 16, bg * 32 + 16, bb * 32 + 16)
        if all(sum((center[i] - o[i]) ** 2 for i in range(3)) > 60 ** 2 for o in out):
            out.append(center)
        if len(out) >= k:
            break
    while len(out) < k:
        out.append(out[-1])
    return [lin(c) for c in out]


def color_dist(a, b):
    return sum((a[i] - b[i]) ** 2 for i in range(3)) ** 0.5


def _features(img):
    """Distinctive-feature measurements for scoring (2026-12-13 round:
    the old rule chain only worked for side profiles; 3/4 views fell
    through to animal/humano). All fractions of the subject bbox."""
    face = img.samples(0.06, 0.18, 0.35, 0.65)
    torso = img.samples(0.25, 0.50, 0.35, 0.65)
    bl = img.samples(0.82, 1.0, 0.0, 0.22)
    br = img.samples(0.82, 1.0, 0.78, 1.0)
    dark = lambda s: luminance(s) < 70
    all_s = img.samples(0, 1, 0, 1)
    green_pred = lambda s: s[1] > s[0] + 18 and s[1] > s[2] + 18
    top_s = img.samples(0.0, 0.35, 0.0, 1.0)
    # leg split: center column empty low = two legs / open frame
    fg, col, nx, ny = _grid(img)
    split = 1.0
    for gy in range(int(0.45 * ny), int(0.92 * ny)):
        if not fg[gy][nx // 2]:
            split = gy / ny
            break
    # head: narrow top that widens at shoulders
    width_row = []
    for gy in range(ny):
        xs = [gx / nx for gx in range(nx) if fg[gy][gx]]
        width_row.append((max(xs) - min(xs)) if xs else 0.0)
    head_w = statistics.median(width_row[int(0.03 * ny):int(0.12 * ny)] or [0])
    shoulder_w = max(width_row[int(0.14 * ny):int(0.32 * ny)] or [0])
    # --- rodada 5: front/3-4 + new-category distinctive features ---
    # mirror symmetry of the silhouette (front views are symmetric,
    # side profiles are not)
    inter = union = 0
    for gy in range(ny):
        row = fg[gy]
        for gx in range(nx // 2):
            a_, b_ = row[gx], row[nx - 1 - gx]
            inter += a_ and b_
            union += a_ or b_
    symmetry = inter / union if union else 0.0
    # thin very wide row near the top = helicopter rotor / plane wing
    rotor_w = max(width_row[:int(0.14 * ny)] or [0])
    rotor_d = img.band_density(0.0, 0.14)
    # dark window band in the upper-middle (bus/train/truck/cabin)
    upper = img.samples(0.14, 0.58, 0.05, 0.95)
    window_dark = frac(upper, dark)
    # repeated dark windows: column profile transitions in that band
    col_dark = []
    for gx in range(nx):
        cells = [col[gy][gx] for gy in range(int(0.16 * ny), int(0.58 * ny))
                 if col[gy][gx]]
        col_dark.append(frac(cells, dark) if cells else 0.0)
    win_trans = sum(1 for u, v in zip(col_dark, col_dark[1:])
                    if (u > 0.32) != (v > 0.32))
    # dark clusters along the bottom (wheel count: train/truck > car)
    bot_cols = []
    for gx in range(nx):
        cells = [col[gy][gx] for gy in range(int(0.78 * ny), ny)
                 if col[gy][gx]]
        bot_cols.append(frac(cells, dark) if cells else 0.0)
    clusters, in_cl = 0, False
    for v in bot_cols:
        if v > 0.35 and not in_cl:
            clusters += 1
            in_cl = True
        elif v <= 0.2:
            in_cl = False
    # bright pair at mid height, both sides = headlights (front view)
    bright = lambda s: luminance(s) > 175
    headlight_pair = min(frac(img.samples(0.42, 0.72, 0.02, 0.30), bright),
                         frac(img.samples(0.42, 0.72, 0.70, 0.98), bright))
    # sole band: bottom strip much lighter or darker than the body
    sole = img.samples(0.86, 1.0, 0.05, 0.95)
    sole_light = frac(sole, bright)
    # pointed top: narrow at 4% height, wider at 30% (rocket nose)
    w_top = statistics.median(width_row[int(0.02 * ny):int(0.08 * ny)] or [0])
    w_upper = statistics.median(width_row[int(0.24 * ny):int(0.34 * ny)] or [0])
    w_lower = statistics.median(width_row[int(0.66 * ny):int(0.78 * ny)] or [0])
    # top mass asymmetry (shoe heel / horse neck / fish tail side)
    top_left = img.band_density(0.0, 0.38, 0.0, 0.34)
    top_right = img.band_density(0.0, 0.38, 0.66, 1.0)
    # leg columns: foreground clusters in the bottom band
    leg_cols = [1.0 if any(fg[gy][gx] for gy in range(int(0.80 * ny), ny))
                else 0.0 for gx in range(nx)]
    legs, in_cl = 0, False
    for v in leg_cols:
        if v and not in_cl:
            legs += 1
            in_cl = True
        elif not v:
            in_cl = False
    return {
        "aspect": img.w / img.h,
        "skin_face": frac(face, is_skin),
        "skin_torso": frac(torso, is_skin),
        "wheel_l": frac(bl, dark), "wheel_r": frac(br, dark),
        "bottom_density": img.band_density(0.85, 1.0),
        "center_bottom": img.band_density(0.80, 1.0, 0.35, 0.65),
        "top_width": img.band_fill(0.0, 0.12),
        "mid_width": img.band_fill(0.4, 0.6),
        "bottom_width": img.band_fill(0.85, 1.0),
        "neck_width": img.band_fill(0.15, 0.35),
        "top_density": img.band_density(0.0, 0.30),
        "mid_density": img.band_density(0.35, 0.65),
        "overall": img.band_density(0.0, 1.0),
        "green": frac(all_s, green_pred),
        "green_top": frac(top_s, green_pred),
        "leg_split": split,
        "head_w": head_w, "shoulder_w": shoulder_w,
        "trunk": img.band_density(0.70, 1.0, 0.42, 0.58),
        "bottom_sides": (img.band_density(0.70, 1.0, 0.0, 0.25)
                         + img.band_density(0.70, 1.0, 0.75, 1.0)) / 2,
        "symmetry": symmetry, "rotor_w": rotor_w, "rotor_d": rotor_d,
        "window_dark": window_dark, "win_trans": win_trans,
        "bottom_clusters": clusters, "headlight_pair": headlight_pair,
        "sole_light": sole_light, "w_top": w_top, "w_upper": w_upper,
        "w_lower": w_lower, "top_left": top_left, "top_right": top_right,
        "leg_cols": legs,
    }


def classify_scored(img):
    """Score every category from distinctive features; return
    (tipo, confianca 0-1, motivos, segunda_opcao)."""
    f = _features(img)
    a = f["aspect"]
    wheels_both = f["wheel_l"] > 0.25 and f["wheel_r"] > 0.25
    wheel_any = max(f["wheel_l"], f["wheel_r"]) > 0.18
    s = {t: 0.0 for t in ("humano", "carro", "moto", "cadeira", "animal",
                          "aviao", "barco", "bicicleta", "robo",
                          "dinossauro", "casa", "arvore", "guitarra",
                          "objeto", "caminhao", "trem", "helicoptero",
                          "foguete", "sofa", "tenis")}
    why = {t: [] for t in s}

    def add(t, pts, motivo):
        s[t] += pts
        if pts >= 1.5:
            why[t].append(motivo)

    # --- vehicles: elongated, solid middle, dark wheel(s) low ---
    if a > 1.15:
        for t in ("carro", "moto", "bicicleta", "aviao", "animal",
                  "dinossauro"):
            add(t, 1.5, "formato alongado")
    if wheel_any and a > 1.05:
        for t in ("carro", "moto", "bicicleta"):
            add(t, 2.5, "roda escura embaixo")
    if wheels_both and a > 1.15:
        for t in ("carro", "moto", "bicicleta"):
            add(t, 2.0, "duas rodas")
    if a > 2.3 and wheels_both:
        add("carro", 4, "perfil bem longo com rodas")
    # moto vs carro: open bottom center + sparse top = moto;
    # solid body/cabin filling middle+bottom = carro
    if a > 1.05 and f["center_bottom"] < 0.25 and f["bottom_density"] < 0.18 and f["mid_width"] > 0.72:
        add("moto", 3.5, "parte de baixo aberta entre as rodas")
        add("bicicleta", 1.5, "quadro aberto")
    if a > 1.05 and f["mid_density"] > 0.72 and f["center_bottom"] > 0.35 and wheel_any:
        add("carro", 3.5, "carroceria sólida no meio")
    if a > 1.05 and f["top_density"] < 0.22:
        add("moto", 2.0, "topo quase vazio (guidão/retrovisor)")
        add("aviao", 1.5, "topo vazio")
    if a > 1.05 and 0.25 < f["top_density"] < 0.5 and f["mid_density"] > 0.7 and wheel_any:
        add("carro", 1.5, "cabine no topo")
    # bicicleta: thin/sparse overall, open center
    if a > 1.15 and f["overall"] < 0.34 and wheel_any:
        add("bicicleta", 3.5, "quadro fino e vazado")
    if a > 1.15 and f["center_bottom"] < 0.18 and wheel_any:
        add("bicicleta", 3.0, "centro aberto entre as rodas (quadro)")
    # aviao: wide wings mid, thin top/bottom, low density
    if a > 1.25 and f["overall"] < 0.45 and f["bottom_width"] < 0.25 \
            and f["top_density"] < 0.2:
        add("aviao", 4.0, "asas no meio, corpo fino")
    if a > 1.9 and not wheels_both and f["mid_width"] > 0.8:
        add("aviao", 3.0, "bem largo, sem rodas grandes")
    # barco: sail/mast sparse top, solid hull bottom, mid aspect
    if f["top_density"] < 0.28 and f["bottom_density"] > 0.35 \
            and f["center_bottom"] > 0.5 and a < 1.6:
        add("barco", 4.0, "vela/mastro em cima, casco sólido embaixo")
    if a > 1.3 and f["bottom_density"] > 0.55 and f["top_density"] < 0.4:
        add("barco", 2.5, "casco preenchendo a base")
    # dinossauro / animal: profile body, head mass, legs
    if f["green"] > 0.28 and a > 0.95:
        add("dinossauro", 4.5, "corpo verde alongado")
    if f["green"] > 0.5 and a > 0.95:
        add("dinossauro", 3.0, "verde dominante no corpo todo")
    if a > 0.95 and f["mid_density"] > 0.55 and not wheel_any:
        add("animal", 2.5, "corpo alongado sem rodas")
    if 0.95 < a < 1.6 and f["top_density"] < 0.45 and f["bottom_density"] < 0.3 \
            and f["center_bottom"] > 0.3:
        add("animal", 2.0, "corpo com patas embaixo")
    if 0.95 < a < 1.7 and not wheel_any and f["bottom_density"] < 0.25:
        add("animal", 2.5, "corpo alongado, patas, sem rodas")
    if f["green"] > 0.2 and a <= 0.95:
        add("arvore", 2.0, "verde predominante")
    # arvore: green canopy top, trunk center-bottom, sparse sides
    if f["green_top"] > 0.3 and f["trunk"] > 0.45:
        add("arvore", 4.0, "copa verde e tronco no meio")
    if a < 1.05 and f["top_density"] > 0.4 and f["green"] > 0.15:
        add("arvore", 3.5, "copa verde densa no topo")
    # casa: dense solid block, roof narrower than walls
    if 0.65 < a < 1.5 and f["overall"] > 0.52 and f["mid_density"] > 0.6 \
            and f["top_density"] > 0.5 and f["top_width"] < f["mid_width"] * 0.9:
        add("casa", 4.0, "bloco sólido com telhado mais estreito")
    if f["top_density"] > 0.5 and a < 1.2 and f["overall"] > 0.5:
        add("casa", 1.5, "topo denso (telhado)")
    # guitarra: thin neck, round wide body at bottom
    if a < 0.75 and f["bottom_width"] > 0.6 and f["neck_width"] < 0.42 \
            and f["bottom_density"] > 0.45:
        add("guitarra", 6.5, "braço fino e corpo redondo embaixo")
    # cadeira: backrest top, sparse legs bottom, tall
    if a < 1.0 and f["top_density"] > 0.42 and f["bottom_density"] < 0.32 \
            and f["mid_width"] > 0.45:
        add("cadeira", 4.0, "encosto em cima, pernas vazadas embaixo")
    if a < 1.0 and wheels_both and f["bottom_density"] < 0.35 and f["top_density"] > 0.4:
        add("cadeira", 2.0, "pernas escuras nos cantos")
    # moto de frente/3-4 fechado: guidão largo no topo, roda escura
    # forte embaixo, centro inferior aberto
    if 0.65 < a < 1.15 and max(f["wheel_l"], f["wheel_r"]) > 0.55 \
            and f["center_bottom"] < 0.3 and f["top_width"] > 0.38:
        add("moto", 5.0, "guidão largo e roda na frente")
    # robo: boxy dense, no skin, wide mid, solid bottom
    if 0.4 < a < 1.1 and f["overall"] > 0.45 and f["skin_face"] < 0.08 \
            and f["mid_width"] > 0.7 and f["bottom_density"] > 0.3 \
            and f["head_w"] < 0.28:
        add("robo", 3.5, "corpo quadrado e denso, sem pele")
    # humano: skin face, head+shoulders, leg split, sparse silhouette
    if f["skin_face"] > 0.15 and a < 1.15 and f["bottom_density"] < 0.45:
        add("humano", 3.0, "pele no rosto")
    if a < 0.85 and f["overall"] < 0.42 and f["mid_density"] < 0.55:
        add("humano", 3.0, "silhueta alta e vazada (pessoa em pé)")
    if f["head_w"] > 0.05 and f["shoulder_w"] > f["head_w"] * 1.6 and a < 1.1:
        add("humano", 1.5, "cabeça menor que os ombros")
    if f["leg_split"] < 0.85 and a < 0.9:
        add("humano", 1.0, "pernas separadas")
    if f["skin_face"] > 0.15 and a >= 1.15:
        add("animal", 1.0, "tom de pelagem/pele em corpo alongado")
    # ---- rodada 5: new categories + front views ----
    # caminhao/onibus: tall flat-topped box on wheels, denser and
    # higher than a car; window row = bus
    strong_wheels = f["wheel_l"] > 0.45 and f["wheel_r"] > 0.45
    if a > 1.02 and strong_wheels and f["mid_density"] > 0.78 \
            and f["top_density"] > 0.24 and f["top_width"] > 0.55:
        add("caminhao", 10.0, "caixa alta e longa sobre rodas")
    if a > 1.02 and strong_wheels and f["overall"] > 0.72 \
            and f["neck_width"] > 0.8 and f["window_dark"] > 0.15:
        add("caminhao", 4.0, "corpo alto com janelas preenchendo o quadro")
    if a > 1.02 and abs(f["top_left"] - f["top_right"]) > 0.35 \
            and f["top_width"] > 0.55 and strong_wheels:
        add("caminhao", 3.5, "baú alto de um lado, cabine baixa do outro")
    if f["win_trans"] >= 8 and a > 1.2 and strong_wheels \
            and f["neck_width"] > 0.75:
        add("caminhao", 3.0, "fileira de janelas")
        add("trem", 3.0, "fileira de janelas")
    # trem: uniform long wagon (neck as wide as body), strong wheels,
    # sparse roof gear; a car cabin narrows the neck, a bus roof is
    # dense, a sofa has no real wheels/window row
    if a > 1.02 and strong_wheels and f["neck_width"] > 0.85 \
            and f["mid_density"] > 0.88 and f["top_density"] < 0.55 \
            and f["window_dark"] > 0.12:
        add("trem", 10.0, "vagão uniforme e longo com janelas e rodas")
    if a > 1.8 and f["mid_width"] > 0.9 and f["mid_density"] > 0.85 \
            and wheel_any and f["top_density"] < 0.45:
        add("trem", 4.0, "vagão longo e sólido")
    # helicoptero: thin rotor line wider than the body near the top,
    # dense cabin in the middle, nothing at the bottom (skids)
    if f["rotor_w"] > 0.82 and f["rotor_d"] < 0.38 and a > 1.0 \
            and f["mid_density"] > 0.5 and f["bottom_density"] < 0.45 \
            and not strong_wheels \
            and not (max(f["wheel_l"], f["wheel_r"]) > 0.8
                     and f["center_bottom"] < 0.12):
        add("helicoptero", 9.0, "rotor fino e largo no topo, cabine no meio")
    if f["rotor_w"] > 0.9 and f["top_density"] < 0.25 and a > 1.1 \
            and not strong_wheels:
        add("helicoptero", 3.0, "linha do rotor acima do corpo")
    # foguete: tall, pointed nose widening downward, fins at base,
    # symmetric; guitar has a thin neck + round bottom instead
    if a < 0.85 and f["w_top"] < 0.22 and f["w_top"] < f["w_upper"] * 0.55 \
            and f["w_upper"] > 0.30 and f["symmetry"] > 0.80 \
            and 0.32 < f["overall"] < 0.55 and f["bottom_density"] < 0.28 \
            and f["green"] < 0.10:
        add("foguete", 9.0, "bico pontudo alargando pra baixo, simétrico")
    if a < 0.8 and f["w_lower"] > f["w_upper"] * 1.15 \
            and 0.30 < f["neck_width"] < 0.60 and f["symmetry"] > 0.8 \
            and f["w_top"] < 0.30 and f["overall"] < 0.60 \
            and f["bottom_density"] < 0.35:
        add("foguete", 3.0, "aletas alargando a base")
    # sofa: wide dense back+seat block, arms, short legs, no wheels
    if a > 1.02 and f["overall"] > 0.62 and f["top_density"] > 0.55 \
            and f["bottom_density"] < 0.30 and f["mid_width"] > 0.85 \
            and f["window_dark"] < 0.08 and not strong_wheels:
        add("sofa", 10.0, "encosto e assento largos, pernas curtas")
    if a > 1.3 and f["neck_width"] > 0.8 and f["leg_cols"] >= 2 \
            and f["center_bottom"] < 0.45:
        add("sofa", 3.0, "bloco largo apoiado em pezinhos")
    # tenis: long low profile, solid sole band at the bottom, heel
    # mass on one side, toe tapering on the other, no wheels
    if a > 1.28 and f["bottom_density"] > 0.5 \
            and f["bottom_width"] > 0.8 and not wheels_both \
            and abs(f["top_left"] - f["top_right"]) > 0.12:
        add("tenis", 8.0, "sola sólida embaixo, calcanhar alto de um lado")
    if a > 1.28 and f["sole_light"] > 0.35 and f["bottom_width"] > 0.8 and f["top_density"] < 0.45:
        add("tenis", 3.5, "faixa clara da sola")
    # ---- front views (symmetric, paired features) ----
    if f["symmetry"] > 0.75 and 0.8 < a < 1.35 and wheels_both \
            and f["mid_density"] > 0.7 and f["window_dark"] > 0.12 \
            and f["neck_width"] < 0.80:
        add("carro", 6.0, "frente simétrica com para-brisa e duas rodas")
    if f["headlight_pair"] > 0.10 and wheels_both and 0.75 < a < 1.35:
        add("carro", 3.5, "par de faróis")
        add("caminhao", 2.0, "par de faróis")
    if f["symmetry"] > 0.6 and 0.7 < a < 1.2 and f["overall"] > 0.55 \
            and f["top_width"] > 0.62 and wheels_both \
            and f["window_dark"] > 0.18:
        add("caminhao", 9.5, "frente alta e quadrada de caminhão/ônibus")
    # moto de frente: wide handlebar row, narrow body, single wheel
    if 0.65 < a < 1.2 and f["rotor_w"] > 0.8 and f["mid_width"] < 0.62 \
            and f["center_bottom"] > 0.4:
        add("moto", 6.0, "guidão largo, corpo estreito, roda única")
    # aviao de frente: wing line across the middle, fuselage center
    if a > 1.7 and f["overall"] < 0.42 and f["mid_width"] > 0.85 \
            and f["bottom_width"] < 0.4:
        add("aviao", 6.0, "asas atravessando o meio, fuselagem no centro")
    # animal de frente: symmetric head+body, ears, no skin/wheels,
    # denser than a person silhouette
    if f["symmetry"] > 0.6 and 0.45 < a < 1.0 and f["overall"] > 0.5 \
            and not wheel_any and f["top_density"] > 0.45 \
            and (f["skin_face"] > 0.2 or f["leg_cols"] >= 2):
        add("animal", 5.0, "cabeça e corpo simétricos de frente")
    if a > 0.95 and f["skin_torso"] > 0.40 and f["bottom_density"] < 0.30 \
            and not strong_wheels:
        add("animal", 4.0, "pelagem no corpo alongado")
    if a > 1.05 and strong_wheels and f["mid_density"] > 0.72 \
            and f["center_bottom"] < 0.12 and f["bottom_density"] < 0.20:
        add("moto", 3.0, "motor sólido entre duas rodas grandes")
    # esportiva/trail profile: long wheelbase, solid fairing/engine
    # mass in the middle, open under the engine (not a thin bike frame)
    if a > 1.55 and strong_wheels and f["mid_density"] > 0.65 \
            and f["center_bottom"] < 0.15 and f["top_density"] < 0.22:
        add("moto", 3.5, "carenagem/motor sólido, entre-eixos longo")
    if f["leg_cols"] >= 4 and abs(f["top_left"] - f["top_right"]) > 0.28 \
            and f["overall"] < 0.5 and a > 0.75 and f["rotor_w"] < 0.8:
        add("animal", 6.0, "quatro patas longas e cabeça alta de um lado")
    # objeto: dense blob that fits nothing else
    if f["overall"] > 0.55 and a < 1.15:
        add("objeto", 2.0, "forma densa sem traço de categoria")
    add("objeto", 0.5, "categoria genérica")

    ranked = sorted(s.items(), key=lambda kv: -kv[1])
    tipo, best = ranked[0]
    second, second_pts = ranked[1]
    confianca = round(max(0.05, min(0.97,
                        best / (best + second_pts + 1.5))), 2)
    return tipo, confianca, why[tipo][:3], second


def classify(img):
    return classify_scored(img)[0]


# ---------- fidelity: real proportions, per-piece colors, details ----
def _grid(img):
    """Downsampled foreground grid + colors, fractions of the bbox."""
    nx, ny = 120, 120
    fg = [[False] * nx for _ in range(ny)]
    col = [[None] * nx for _ in range(ny)]
    for gy in range(ny):
        y = int(img.top + (gy + 0.5) / ny * img.h)
        for gx in range(nx):
            x = int(img.left + (gx + 0.5) / nx * img.w)
            r, g, b, a = img.px[x, y]
            if a > 128:
                fg[gy][gx] = True
                col[gy][gx] = (r, g, b)
    return fg, col, nx, ny


def _sat(c):
    return max(c) - min(c)


def _piece_color(col, nx, ny, x0, x1, y0, y1, pred, fallback):
    s = [col[y][x] for y in range(int(y0 * ny), int(y1 * ny))
         for x in range(int(x0 * nx), int(x1 * nx))
         if col[y][x] and pred(col[y][x])]
    if len(s) < 8:
        return fallback
    _b = Counter((r // 32, g // 32, b // 32) for r, g, b in s).most_common(1)[0][0]
    return lin([c * 32 + 16 for c in _b])


def _blob(col, nx, ny, x0, x1, y0, y1, pred):
    pts = [(x / nx, y / ny) for y in range(int(y0 * ny), int(y1 * ny))
           for x in range(int(x0 * nx), int(x1 * nx))
           if col[y][x] and pred(col[y][x])]
    if len(pts) < 6:
        return None
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return {"cx": round(statistics.median(xs), 3),
            "cy": round(statistics.median(ys), 3),
            "w": round(max(xs) - min(xs), 3), "h": round(max(ys) - min(ys), 3),
            "n": len(pts)}


def _pattern(col, nx, ny):
    """Detect transferable surface pattern: stripes / two-tone / spots.
    Row/column median-color transitions separate banding from blobs."""
    def med(cells):
        cells=[c for c in cells if c]
        if len(cells)<6: return None
        return tuple(statistics.median([c[i] for c in cells]) for i in range(3))
    rows=[med([col[y][x] for x in range(nx) for y in range(int(i*ny/12),int((i+1)*ny/12))]) for i in range(12)]
    cols=[med([col[y][x] for y in range(ny) for x in range(int(i*nx/12),int((i+1)*nx/12))]) for i in range(12)]
    def transitions(v):
        v=[c for c in v if c]
        return sum(1 for a,b in zip(v,v[1:]) if color_dist(a,b)>72)
    rt, ct = transitions(rows), transitions(cols)
    allc=[col[y][x] for y in range(ny) for x in range(nx) if col[y][x]]
    if not allc: return "liso", None, 0.0
    buckets=Counter((r//40,g//40,b//40) for r,g,b in allc).most_common(4)
    accent=None; accent_frac=0.0
    if len(buckets)>1:
        (br,bg,bb),n=buckets[1]
        accent=(br*40+20,bg*40+20,bb*40+20); accent_frac=n/len(allc)
    top,bottom=rows[2],rows[-3]
    if rt>=3 and rt>ct+1:
        return "listras_h", accent, round(min(1,rt/6),2)
    if ct>=3 and ct>rt+1:
        return "listras_v", accent, round(min(1,ct/6),2)
    if top and bottom and color_dist(top,bottom)>105 and rt<=2:
        return "dois_tons", bottom, 0.8
    if accent and 0.07<=accent_frac<=0.38 and rt<=2 and ct<=2:
        return "manchas", accent, round(accent_frac*2.2,2)
    return "liso", accent, 0.0


def _subtype(tipo, m, det, fg, nx, ny):
    """Conservative subtype from silhouette measures; default = the
    builder's classic form, so a miss never breaks the category."""
    a=m.get("aspect",1.0)
    def dens(y0,y1,x0=0.0,x1=1.0):
        cells=[fg[y][x] for y in range(int(y0*ny),int(y1*ny)) for x in range(int(x0*nx),int(x1*nx))]
        return sum(cells)/max(1,len(cells))
    if tipo=="carro":
        cx0,cx1=m.get("cabine_x0",.26),m.get("cabine_x1",.74)
        teto,tras=m.get("teto_y",.04),m.get("traseira_y",.40)
        capo=m.get("capo_y",.42)
        if a<1.35: return "seda"  # front/closed 3/4: stay classic
        # 3/4 view (rodada 5): aspect is foreshortened, so judge by
        # cabin position/height ratios, with stricter gates than
        # profile instead of giving up entirely
        if cx0>0.40 and cx1<0.90 and tras>0.36: return "picape"
        if teto>0.13 and capo>0.46 and (cx1-cx0)<0.44 and cx0>0.15: return "esportivo"
        if teto<0.07 and (cx1-cx0)>0.50 and tras<0.30 and cx0>0.12 and cx1<0.90: return "suv"
        if a<1.65: return "seda"
        if cx0>0.38 and tras>0.33 and a>1.5: return "picape"
        if a>2.25 and teto>0.09: return "esportivo"
        if a<1.78 and teto<0.09 and (cx1-cx0)>0.46: return "suv"
        if cx0<0.22 and tras<0.32: return "hatch"
        return "seda"
    if tipo=="caminhao":
        # bus: window row across most of the body + uniform tall box;
        # truck: cargo box + lower separate cab at one end
        if det.get("janelas_fileira",0)>=6: return "onibus"
        return "bau"
    if tipo=="trem":
        return "metro" if det.get("janelas_fileira",0)>=8 else "trem"
    if tipo=="moto":
        # Follow THIS photo, not a fixed mold (Edson, rodada 7): each
        # subtype needs several signature signals at once (conservative
        # gates), else fall back to street/naked, the classic form.
        fairing=det.get("carenagem_frac", dens(0.30,0.62,0.55,0.92))
        wheel=m.get("roda_diam_frac",0.30)
        seat=m.get("banco_y",0.42); bar=m.get("guidao_y",0.24)
        esc_alto=bool(det.get("escapamento_alto"))
        raio=det.get("roda_tipo")=="raio"
        # scooter: small wheels + leg shield + step-through gap above
        # a floorboard, enclosed rear body (no exposed tank/engine)
        if wheel<=0.255 and det.get("escudo_frac",0)>=0.50 \
                and det.get("vao_central_frac",0)>=0.36 \
                and det.get("assoalho_frac",0)>=0.28:
            return "scooter"
        # cross/motocross: very high flat seat, high exhaust, little
        # bodywork, spoked wheels / high front fender, big wheels
        if seat<=0.365 and esc_alto and fairing<=0.44 and wheel>=0.265 \
                and (raio or det.get("bico_frac",0)>=0.34) \
                and det.get("escudo_frac",0)<0.62:
            return "cross"
        # trail/adventure: high seat+bar, beak/high fender or tall
        # screen, high exhaust or bigger front wheel, partial fairing
        if seat<=0.405 and bar<=seat-0.09 \
                and (det.get("bico_frac",0)>=0.36
                     or det.get("paralama_alto_frac",0)>=0.16
                     or det.get("bolha_frac",0)>=0.20) \
                and (esc_alto or m.get("roda_frente_tras",1.0)>=1.07
                     or raio) and fairing<=0.72:
            return "trail"
        # esportiva: full fairing mass + trapezoidal light, low bar
        if fairing>0.52 and det.get("carenagem_baixa_frac",0)>0.50 \
                and 0.30<=seat<=0.41 \
                and (det.get("bolha_frac",0)>=0.30
                     or m.get("banco_guidao_dy",0.2)<=0.16):
            return "esportiva"
        # custom/cruiser: low seat, high/wide bar, low exhaust,
        # exposed engine, no full fairing
        if seat>=0.465 and det.get("guidao_alto") and fairing<=0.46 \
                and not esc_alto and det.get("escudo_frac",0)<0.55:
            return "custom"
        return "naked"
    if tipo=="animal":
        legs=dens(0.78,1.0); head_top=dens(0.0,0.25,0.55,1.0)
        if a<1.02 and legs<0.30 and head_top>0.18: return "ave"
        # peixe: long tapered body, tall fin mass at one end, no legs
        # (bottom band is body, not separated leg columns)
        tail_l=dens(0.15,0.85,0.0,0.14); tail_r=dens(0.15,0.85,0.86,1.0)
        _lc=[any(fg[y][x] for y in range(int(0.80*ny),ny)) for x in range(nx)]
        _legs=sum(1 for u,v in zip([False]+_lc,_lc) if v and not u)
        # cavalo first: head/neck mass high at one end + separated legs
        neck_hi=max(dens(0.0,0.30,0.72,1.0),dens(0.0,0.30,0.0,0.28))
        if a>0.95 and neck_hi>0.30 and legs<0.30 and _legs>=3 \
                and dens(0.30,0.60,0.30,0.70)>0.55:
            return "cavalo"
        if a>1.08 and legs<0.30 and max(tail_l,tail_r)>0.28 \
                and dens(0.0,0.30)<0.28 and dens(0.35,0.65)>0.68:
            return "peixe"
        head_w=(m.get("cabeca") or {}).get("w",0.34)
        if a>1.38 and head_w<0.27 and dens(0.15,0.45,0.0,0.22)>0.20: return "felino"
        return "cao"
    if tipo=="casa":
        return "sobrado" if a<0.82 else "terrea"
    if tipo=="aviao":
        return "caca" if 1.55<a<2.05 else "comercial"
    if tipo=="barco":
        mast=dens(0.0,0.35,0.35,0.65)
        if a>1.5 and dens(0.0,0.35)<0.16: return "lancha"
        if mast>0.05: return "veleiro"
        return "lancha" if a>1.35 else "veleiro"
    if tipo=="objeto":
        return "largo" if a>1.15 else ("alto" if a<0.75 else "redondo")
    return "padrao"


def measure(img, tipo, dom):
    """Measure real proportions/details from the silhouette so builders
    scale parts from the photo instead of fixed sizes. Coordinates are
    fractions of the subject bbox, front normalized to +X (right)."""
    fg, col, nx, ny = _grid(img)
    top = []
    for gx in range(nx):
        ys = [gy / ny for gy in range(ny) if fg[gy][gx]]
        top.append(min(ys) if ys else 1.0)
    width_row = []
    for gy in range(ny):
        xs = [gx / nx for gx in range(nx) if fg[gy][gx]]
        width_row.append((max(xs) - min(xs)) if xs else 0.0)

    def top_med(x0, x1, q=0.25):
        vals = sorted(top[int(x0 * nx):int(x1 * nx)])
        return round(vals[int(q * (len(vals) - 1))], 3) if vals else 1.0

    m = {"aspect": round(img.w / img.h, 3),
         "folha_vistas": bool(img.folha_vistas), "n_vistas": img.n_vistas,
         "largura_frontal_frac": img.largura_frontal_frac}
    pecas, det = {}, {}

    # --- wheels: dark clusters in the bottom band, left/right halves ---
    def wheel(x0, x1):
        # column histogram of dark pixels low in the frame; the wheel is
        # the widest contiguous dark column cluster in this half (the
        # engine/body above would poison a plain bounding box)
        y_start = int(0.60 * ny)
        cols = []
        for x in range(int(x0 * nx), int(x1 * nx)):
            dark_n = sum(1 for y in range(y_start, ny)
                         if col[y][x] and luminance(col[y][x]) < 75)
            cols.append((x, dark_n / max(1, ny - y_start)))
        clusters, cur = [], []
        for x, d in cols:
            if d > 0.18:
                cur.append(x)
            elif cur:
                clusters.append(cur)
                cur = []
        if cur:
            clusters.append(cur)
        if not clusters:
            return None
        cl = max(clusters, key=len)
        lo_x, hi_x = cl[0] / nx, (cl[-1] + 1) / nx
        ys = [y / ny for y in range(y_start, ny) for x in cl
              if col[y][x] and luminance(col[y][x]) < 75]
        if len(ys) < 20:
            return None
        lo_y, hi_y = min(ys), max(ys)
        cx, cy = (lo_x + hi_x) / 2, (lo_y + hi_y) / 2
        # light metal in the ring between hub and rim: thin bright
        # spokes (raio) vs thick dark mag spokes (liga)
        rx, ry = max(0.03, (hi_x - lo_x) / 2), max(0.03, (hi_y - lo_y) / 2)
        ring = []
        for y in range(ny):
            for x in range(nx):
                d = ((x / nx - cx) / rx) ** 2 + ((y / ny - cy) / ry) ** 2
                if 0.30 < d < 0.72 and col[y][x]:
                    ring.append(col[y][x])
        light = frac(ring, lambda c: luminance(c) > 95 and _sat(c) < 70)
        return {"cx": round(cx, 3), "cy": round(cy, 3),
                "diam_w": round(hi_x - lo_x, 3), "diam_h": round(hi_y - lo_y, 3),
                "metal_frac": round(light, 3)}

    if tipo in ("moto", "carro", "bicicleta", "caminhao", "trem"):
        # wheels live in the outer thirds; the middle is engine/body
        wl, wr = wheel(0.0, 0.40), wheel(0.60, 1.0)
        if wl and wr:
            m["roda_esq"], m["roda_dir"] = wl, wr
            m["entre_eixos_frac"] = round(wr["cx"] - wl["cx"], 3)
            metal = min(wl["metal_frac"], wr["metal_frac"])
            # bright ring = thin chrome spokes; dark ring = mag wheel
            # (black liga) or chunky alloy. The exhaust/disc can poison
            # one wheel, so trust the darker ring.
            det["roda_tipo"] = "raio" if metal > 0.30 else "liga"

    saturated = lambda c: _sat(c) > 70 and max(c) > 80
    dark = lambda c: luminance(c) < 75
    light_gray = lambda c: luminance(c) > 110 and _sat(c) < 60
    bright = lambda c: luminance(c) > 165

    if tipo == "moto":
        # front = side whose top reaches higher (handlebar/mirrors)
        front_right = top_med(0.7, 1.0, 0.05) <= top_med(0.0, 0.3, 0.05)
        m["frente_direita"] = bool(front_right)
        fx = (lambda v: v) if front_right else (lambda v: round(1 - v, 3))
        if "roda_esq" in m and not front_right:
            m["roda_esq"], m["roda_dir"] = m["roda_dir"], m["roda_esq"]
            for r in (m["roda_esq"], m["roda_dir"]):
                r["cx"] = round(1 - r["cx"], 3)
        # heights (y frac from top; smaller = higher). Dense-top scan:
        # first row where the region is solid, so mirror heads/stalks
        # and background specks do not set the bar/seat height.
        def top_dense(x0, x1, thresh):
            for gy in range(ny):
                cells = fg[gy][int(x0 * nx):int(x1 * nx)]
                if cells and sum(cells) / len(cells) > thresh:
                    return round(gy / ny, 3)
            return top_med(x0, x1, 0.25)
        def bar_dense(x0, x1):
            for gy in range(int(0.06 * ny), int(0.45 * ny)):
                cells = [col[gy][gx] for gx in range(int(x0 * nx),
                         int(x1 * nx)) if col[gy][gx]]
                if cells and frac(cells, dark) > 0.34:
                    return round(gy / ny, 3)
            return top_dense(x0, x1, 0.30)
        if front_right:
            m["guidao_y"] = bar_dense(0.58, 0.88)
            m["banco_y"] = top_dense(0.14, 0.42, 0.30)
        else:
            m["guidao_y"] = bar_dense(0.12, 0.42)
            m["banco_y"] = top_dense(0.58, 0.86, 0.30)
        m["retrovisor_y"] = min(top[int(0.6 * nx):]) if front_right else min(top[:int(0.4 * nx)])
        tank = _blob(col, nx, ny, 0.38, 0.72, 0.18, 0.55, saturated) if front_right \
            else _blob(col, nx, ny, 0.28, 0.62, 0.18, 0.55, saturated)
        if tank:
            tank["cx"] = fx(tank["cx"])
            m["tanque"] = tank
        farol = _blob(col, nx, ny, 0.76, 0.98, 0.24, 0.52, bright) if front_right \
            else _blob(col, nx, ny, 0.02, 0.24, 0.24, 0.52, bright)
        if farol:
            farol["cx"] = fx(farol["cx"])
            m["farol"] = farol
            det["farol_forma"] = "redondo" if 0.65 < farol["w"] / max(farol["h"], 0.01) < 1.45 \
                else "trapezoidal"
        esc = _blob(col, nx, ny, 0.05, 0.44, 0.30, 0.95, light_gray) if front_right \
            else _blob(col, nx, ny, 0.56, 0.95, 0.30, 0.95, light_gray)
        if esc:
            esc["cx"] = fx(esc["cx"])
            m["escapamento"] = esc
            det["escapamento_alto"] = bool(esc["cy"] < 0.62)
        det["guidao_alto"] = bool(m["guidao_y"] < m["banco_y"] - 0.16)
        # top box / luggage: solid blob behind/above the seat rear
        rear = (0.0, 0.20) if front_right else (0.80, 1.0)
        bau_density = sum(1 for y in range(int(0.10 * ny), int(max(0.12, m["banco_y"] - 0.06) * ny))
                          for x in range(int(rear[0] * nx), int(rear[1] * nx))
                          if fg[y][x])
        bau_area = max(1, int((rear[1] - rear[0]) * nx) *
                       max(1, int((m["banco_y"] - 0.16) * ny)))
        det["bau"] = bool(bau_density / bau_area > 0.35)
        # mirror shape: topmost front blob aspect
        mir = _blob(col, nx, ny, 0.6, 1.0, 0.0, 0.22, dark) if front_right \
            else _blob(col, nx, ny, 0.0, 0.4, 0.0, 0.22, dark)
        if mir:
            det["retrovisor_forma"] = "redondo" if mir["w"] / max(mir["h"], 0.01) < 1.5 else "oval"
        # --- subtype/fidelity metrics, front normalized to +X (right).
        # The builder must follow THIS photo (street/esportiva/trail/
        # cross/scooter/custom), so measure the signature regions:
        # leg shield + floorboard + step-through gap (scooter), high
        # beak/fender (trail/cross), full fairing mass (esportiva),
        # wheel size vs wheelbase, seat/bar heights.
        def _xr(a, b):
            return (a, b) if front_right else (1 - b, 1 - a)
        def dens_n(y0, y1, x0, x1, pred=None):
            a, b = _xr(x0, x1)
            cells = [1 for y in range(int(y0 * ny), int(y1 * ny))
                     for x in range(int(a * nx), int(b * nx))
                     if fg[y][x] and (pred is None or
                                      (col[y][x] and pred(col[y][x])))]
            area = max(1, (int(y1 * ny) - int(y0 * ny)) *
                       (int(b * nx) - int(a * nx)))
            return round(len(cells) / area, 3)
        _wl = m.get("roda_esq", {}).get("diam_w")
        _wr = m.get("roda_dir", {}).get("diam_w")
        if _wl and _wr:
            m["roda_diam_frac"] = round((_wl + _wr) / 2, 3)
            m["roda_frente_tras"] = round(_wr / max(_wl, 0.01), 3)
            if m.get("entre_eixos_frac"):
                m["roda_entre_eixos"] = round(
                    m["roda_diam_frac"] / m["entre_eixos_frac"], 3)
        m["banco_guidao_dy"] = round(m["banco_y"] - m["guidao_y"], 3)
        m["rabeta_y"] = top_med(0.0, 0.18, 0.35) if front_right \
            else top_med(0.82, 1.0, 0.35)
        det["carenagem_frac"] = dens_n(0.30, 0.62, 0.55, 0.92)
        det["carenagem_baixa_frac"] = dens_n(0.52, 0.82, 0.50, 0.85)
        det["escudo_frac"] = dens_n(0.28, 0.72, 0.66, 0.88)
        det["vao_central_frac"] = round(
            1 - dens_n(0.34, 0.58, 0.36, 0.62), 3)
        det["assoalho_frac"] = dens_n(0.60, 0.80, 0.34, 0.66)
        det["bico_frac"] = dens_n(0.36, 0.54, 0.84, 1.0)
        det["paralama_alto_frac"] = dens_n(0.34, 0.54, 0.70, 0.98, saturated)
        det["bolha_frac"] = dens_n(0.06, 0.30, 0.60, 0.84, dark)
        det["motor_frac"] = dens_n(0.52, 0.86, 0.36, 0.64)
        # graphic present? light-gray or accent paint inside the
        # tank/fairing region (silver Y, stripes) vs plain bodywork
        _gx0, _gx1 = _xr(0.30, 0.80)
        _body = [col[y][x] for y in range(int(0.26 * ny), int(0.62 * ny))
                 for x in range(int(_gx0 * nx), int(_gx1 * nx)) if col[y][x]]
        _light = [c for c in _body if luminance(c) > 105 and _sat(c) < 65]
        det["grafismo_frac"] = round(len(_light) / max(1, len(_body)), 3)
        det["grafismo_presente"] = bool(det["grafismo_frac"] > 0.025)
        # per-piece colors (sampled in the piece's own region)
        s = 1 if front_right else -1
        def X(a, b):
            return (a, b) if front_right else (1 - b, 1 - a)
        pecas["tanque"] = _piece_color(col, nx, ny, *X(0.42, 0.70), 0.22, 0.48, saturated, dom[0])
        pecas["banco"] = _piece_color(col, nx, ny, *X(0.14, 0.42), 0.24, 0.45, dark, dom[1])
        pecas["paralama"] = _piece_color(col, nx, ny, *X(0.68, 0.95), 0.42, 0.62, saturated, pecas["tanque"])
        pecas["rodas"] = _piece_color(col, nx, ny, 0.0, 1.0, 0.75, 1.0, dark, dom[1])
        pecas["escapamento"] = _piece_color(col, nx, ny, *X(0.08, 0.52), 0.60, 0.92, light_gray, dom[3])
        pecas["motor"] = _piece_color(col, nx, ny, *X(0.38, 0.66), 0.55, 0.85, light_gray, dom[2])
        pecas["farol"] = _piece_color(col, nx, ny, *X(0.74, 0.98), 0.22, 0.52, bright, [0.9, 0.9, 0.9])
        pecas["guidao"] = _piece_color(col, nx, ny, *X(0.60, 0.90), 0.05, 0.30, dark, dom[1])
        # accent stripe: saturated color unlike the tank (e.g. yellow);
        # dominant bucket, not median (median mixes stripe + bodywork)
        tank_rgb = tuple(round((c ** (1 / 2.2)) * 255) for c in pecas["tanque"])
        fx0, fx1 = X(0.25, 0.75)
        stripe = [col[y][x] for y in range(int(0.35 * ny), int(0.65 * ny))
                  for x in range(int(fx0 * nx), int(fx1 * nx))
                  if col[y][x] and _sat(col[y][x]) > 90 and max(col[y][x]) > 130
                  and color_dist(col[y][x], tank_rgb) > 110
                  and col[y][x].index(max(col[y][x])) != tank_rgb.index(max(tank_rgb))]
        if len(stripe) >= 3:
            _b = Counter((r // 32, g // 32, b // 32) for r, g, b in stripe).most_common(1)[0][0]
            pecas["faixa"] = lin([c * 32 + 16 for c in _b])
            det["grafismo_presente"] = True
        else:
            pecas["faixa"] = pecas["tanque"]
        # more per-piece colors so each part follows the photo:
        # front fairing/shroud, rear side cover, rim, graphic paint
        pecas["carenagem"] = _piece_color(col, nx, ny, *X(0.58, 0.88),
                                          0.30, 0.62, saturated,
                                          pecas["tanque"])
        pecas["tampa"] = _piece_color(
            col, nx, ny, *X(0.16, 0.44), 0.42, 0.66,
            lambda c: dark(c) or saturated(c), dom[1])
        pecas["aro"] = _piece_color(col, nx, ny, 0.0, 1.0, 0.68, 0.95,
                                    light_gray, pecas["rodas"])
        if det.get("grafismo_presente"):
            pecas["grafismo"] = _piece_color(
                col, nx, ny, *X(0.30, 0.80), 0.26, 0.62, light_gray,
                pecas["faixa"])

    elif tipo == "carro":
        # cabin = x-range where the roofline is high; hood = front top
        roof = [gx / nx for gx in range(nx) if top[gx] < 0.30]
        if roof:
            m["cabine_x0"] = round(min(roof), 3)
            m["cabine_x1"] = round(max(roof), 3)
            m["teto_y"] = round(min(top), 3)
        m["capo_y"] = top_med(0.78, 0.97, 0.4)
        m["traseira_y"] = top_med(0.03, 0.22, 0.4)
        pecas["carroceria"] = _piece_color(col, nx, ny, 0.15, 0.9, 0.42, 0.68, saturated, dom[0])
        pecas["teto"] = _piece_color(col, nx, ny, 0.3, 0.7, 0.02, 0.22, saturated, pecas["carroceria"])
        pecas["vidro"] = _piece_color(col, nx, ny, 0.28, 0.72, 0.16, 0.40,
                                      lambda c: luminance(c) < 110, [0.02, 0.05, 0.09])
        pecas["rodas"] = _piece_color(col, nx, ny, 0.0, 1.0, 0.72, 1.0, dark, dom[1])
        pecas["farol"] = _piece_color(col, nx, ny, 0.85, 1.0, 0.38, 0.62, bright, [0.9, 0.9, 0.9])
        pecas["parachoque"] = _piece_color(col, nx, ny, 0.8, 1.0, 0.68, 0.92, dark, dom[1])
        pecas["lanterna"] = _piece_color(col, nx, ny, 0.0, 0.15, 0.38, 0.62,
                                         lambda c: c[0] > 110 and c[0] > c[1] + 50,
                                         [0.55, 0.02, 0.02])

    elif tipo == "humano":
        # head height: rows until width jumps (shoulders) below the head
        head_w = statistics.median(width_row[int(0.04 * ny):int(0.12 * ny)] or [0.2])
        head_end = 0.16
        for gy in range(int(0.08 * ny), int(0.35 * ny)):
            if width_row[gy] > head_w * 1.7:
                head_end = gy / ny
                break
        m["cabeca_frac"] = round(head_end, 3)
        # width_row is a fraction of bbox WIDTH; convert to /height
        m["ombro_largura_frac"] = round(
            max(width_row[int(head_end * ny):int((head_end + 0.12) * ny)] or [0.4])
            * img.w / img.h, 3)
        # leg split: center column becomes empty in the lower half
        split = 0.55
        for gy in range(int(0.45 * ny), int(0.9 * ny)):
            if not fg[gy][nx // 2]:
                split = gy / ny
                break
        m["perna_inicio_frac"] = round(split, 3)
        m["largura_frac"] = round(max(width_row) * img.w / img.h, 3)

    elif tipo == "animal":
        head = _blob(col, nx, ny, 0.6, 1.0, 0.0, 0.55, lambda c: True)
        if head:
            m["cabeca"] = head
        m["corpo_y"] = top_med(0.25, 0.6, 0.3)
        pecas["corpo"] = _piece_color(col, nx, ny, 0.15, 0.65, 0.3, 0.65,
                                      lambda c: True, dom[0])
        pecas["barriga"] = _piece_color(col, nx, ny, 0.2, 0.65, 0.6, 0.85, bright, dom[1])
        pecas["cabeca"] = _piece_color(col, nx, ny, 0.65, 1.0, 0.05, 0.5,
                                       lambda c: True, pecas["corpo"])

    # silhouette profile (10 width bands) + pattern + subtype:
    # builders scale/paint from these instead of fixed proportions
    m["perfil_largura"]=[round(statistics.median(width_row[int(i*ny/10):int((i+1)*ny/10)] or [0]),3) for i in range(10)]
    m["preenchimento"]=round(sum(sum(r) for r in fg)/(nx*ny),3)
    _pad,_pad_cor,_pad_int=_pattern(col,nx,ny)
    det["padrao"]=_pad; det["padrao_intensidade"]=_pad_int
    # repeated dark windows in the upper band (bus/train subtype)
    _cd=[]
    for gx in range(nx):
        _cells=[col[gy][gx] for gy in range(int(0.16*ny),int(0.58*ny)) if col[gy][gx]]
        _cd.append(frac(_cells,dark) if _cells else 0.0)
    det["janelas_fileira"]=sum(1 for u,v in zip(_cd,_cd[1:]) if (u>0.32)!=(v>0.32))
    # per-piece colors for the new categories (sampled in-region)
    if tipo in ("caminhao","trem"):
        pecas["carroceria"]=_piece_color(col,nx,ny,0.05,0.95,0.35,0.75,saturated,dom[0])
        pecas["vidro"]=_piece_color(col,nx,ny,0.05,0.95,0.14,0.46,
                                    lambda c: luminance(c)<110,[0.02,0.05,0.09])
        pecas["rodas"]=_piece_color(col,nx,ny,0.0,1.0,0.72,1.0,dark,dom[1])
        pecas["farol"]=_piece_color(col,nx,ny,0.8,1.0,0.4,0.75,bright,[0.9,0.9,0.9])
    elif tipo=="helicoptero":
        pecas["cabine"]=_piece_color(col,nx,ny,0.25,0.75,0.3,0.7,saturated,dom[0])
        pecas["vidro"]=_piece_color(col,nx,ny,0.55,0.9,0.3,0.65,
                                    lambda c: luminance(c)<110,[0.02,0.05,0.09])
    elif tipo=="foguete":
        pecas["corpo"]=_piece_color(col,nx,ny,0.3,0.7,0.25,0.7,bright,dom[0])
        pecas["aleta"]=_piece_color(col,nx,ny,0.0,1.0,0.62,0.92,saturated,dom[1])
        pecas["janela"]=_piece_color(col,nx,ny,0.35,0.65,0.3,0.55,saturated,dom[2])
    elif tipo=="sofa":
        pecas["tecido"]=_piece_color(col,nx,ny,0.1,0.9,0.2,0.7,saturated,dom[0])
        pecas["almofada"]=_piece_color(col,nx,ny,0.2,0.8,0.45,0.8,saturated,dom[1])
    elif tipo=="tenis":
        pecas["cabedal"]=_piece_color(col,nx,ny,0.05,0.75,0.3,0.8,saturated,dom[0])
        pecas["sola"]=_piece_color(col,nx,ny,0.05,0.95,0.86,1.0,bright,[0.9,0.9,0.9])
        pecas["detalhe_tenis"]=_piece_color(col,nx,ny,0.1,0.9,0.45,0.85,saturated,dom[2])
    if "vidro" in pecas:
        _v=pecas["vidro"]
        if max(_v)-min(_v)>0.35: pecas["vidro"]=[0.02,0.05,0.09]
    if _pad_cor: pecas["padrao"]=lin(list(_pad_cor))
    det["subtipo"]=_subtype(tipo,m,det,fg,nx,ny)
    return m, pecas, det


def main():
    src, out = sys.argv[1], sys.argv[2]
    img = Img(src)
    tipo, confianca, motivos, segunda = classify_scored(img)
    dom = dominant_colors(img)
    dark_samples = [s for s in img.samples(0, 1, 0, 1) if luminance(s) < 50]
    if len(dark_samples) >= 20:
        _b = Counter((r // 32, g // 32, b // 32) for r, g, b in dark_samples).most_common(1)[0][0]
        escura = lin([c * 32 + 16 for c in _b])
    else:
        escura = [0.02, 0.02, 0.02]

    hair = img.band_color(0.00, 0.07, 0.38, 0.62, [0.01, 0.01, 0.01])
    skin = img.band_color(0.08, 0.15, 0.42, 0.58, [0.45, 0.26, 0.16])
    shirt = img.band_color(0.24, 0.45, 0.38, 0.62, [0.02, 0.02, 0.02])
    jeans = img.band_color(0.56, 0.80, 0.38, 0.62, [0.04, 0.10, 0.28])
    shoe = img.band_color(0.93, 1.00, 0.30, 0.70, [0.85, 0.85, 0.85])

    # --- accessory heuristics (conservative) ---
    # hat: top band much wider than the face band, or top color very
    # different from hair zone sides
    top_width = img.band_fill(0.0, 0.05)
    face_width = img.band_fill(0.08, 0.16)
    hat_color = img.band_color(0.0, 0.05, 0.3, 0.7, hair)
    hat = tipo == "humano" and top_width > face_width * 1.35 and top_width > 0.45

    # glasses: dark horizontal strip across the eyes band
    eyes = img.samples(0.095, 0.125, 0.30, 0.70)
    glasses = tipo == "humano" and frac(eyes, lambda s: luminance(s) < 60) > 0.45

    # beard: lower-face center much darker than skin and not skin-colored
    chin = img.samples(0.155, 0.20, 0.42, 0.58)
    beard = (tipo == "humano" and len(chin) >= 20
             and frac(chin, lambda s: luminance(s) < 80) > 0.40
             and statistics.median([luminance(s) for s in chin]) < 100)
    beard_color = img.band_color(0.155, 0.20, 0.42, 0.58, hair)

    # hair style: long = dark hair-colored mass beside the face down
    # to the shoulders; spiky = tall narrow dark top; curly = wide
    # dark top mass; else short. Conservative, default "curto".
    hair_style = "curto"
    if tipo == "humano" and not hat:
        side_hair = (img.samples(0.10, 0.30, 0.06, 0.24)
                     + img.samples(0.10, 0.30, 0.76, 0.94))
        top_dark = frac(img.samples(0.0, 0.09, 0.30, 0.70),
                        lambda s: luminance(s) < 90)
        if len(side_hair) >= 20 and frac(side_hair, lambda s: luminance(s) < 90) > 0.45:
            hair_style = "longo"
        elif top_width > face_width * 1.18 and top_dark > 0.6:
            hair_style = "cacheado"
        elif top_width < face_width * 0.85 and top_dark > 0.5:
            hair_style = "espetado"

    # long sleeve: arm zones at torso height match shirt, not skin
    arms = img.samples(0.30, 0.52, 0.02, 0.20) + img.samples(0.30, 0.52, 0.80, 0.98)
    long_sleeve = tipo == "humano" and len(arms) >= 20 and frac(arms, is_skin) < 0.20

    # shorts: lower legs are skin while upper legs are fabric
    lower_legs = img.samples(0.68, 0.88, 0.38, 0.62)
    shorts = tipo == "humano" and len(lower_legs) >= 20 and frac(lower_legs, is_skin) > 0.45

    # --- detail heuristics ---
    # shirt print: dominant chest-center color contrasting with shirt
    chest = img.samples(0.28, 0.42, 0.42, 0.58)
    shirt_rgb = tuple(round((c ** (1 / 2.2)) * 255) for c in shirt)
    print_candidates = [s for s in chest
                        if sum((s[i] - shirt_rgb[i]) ** 2 for i in range(3)) > 90 ** 2
                        and not is_skin(s)]
    has_print = tipo == "humano" and len(chest) >= 20 and len(print_candidates) / len(chest) > 0.12
    if print_candidates:
        _b = Counter((r // 32, g // 32, b // 32) for r, g, b in print_candidates).most_common(1)[0][0]
        print_color = lin([c * 32 + 16 for c in _b])
    else:
        print_color = dom[2]
    # print shape: wide band -> stripes, tall narrow -> emblem, else circle
    print_shape = "circulo"
    if has_print:
        wide = img.samples(0.30, 0.36, 0.30, 0.70)
        wide_c = [s for s in wide if sum((s[i] - shirt_rgb[i]) ** 2 for i in range(3)) > 90 ** 2]
        if len(wide) >= 20 and len(wide_c) / len(wide) > 0.35:
            print_shape = "faixas"

    # animal collar: saturated contrasting band at neck (right side, upper)
    neck = img.samples(0.22, 0.42, 0.62, 0.80)
    def saturated(s):
        return max(s) - min(s) > 90 and max(s) > 110
    collar = tipo == "animal" and len(neck) >= 20 and frac(neck, saturated) > 0.18
    collar_color = img.band_color(0.22, 0.42, 0.62, 0.80, dom[2])

    # material guess for objects/chairs from dominant color
    dom_rgb = tuple(round((c ** (1 / 2.2)) * 255) for c in dom[0])
    sat = max(dom_rgb) - min(dom_rgb)
    if dom_rgb[0] > dom_rgb[1] > dom_rgb[2] and 60 < dom_rgb[0] < 210 and sat > 35:
        material = "madeira"
    elif sat < 28 and 70 < luminance(dom_rgb) < 210:
        material = "metal"
    else:
        material = "plastico"

    # per-region colors: builders distribute these across the model
    # (roof vs walls, tail vs fuselage, canopy vs trunk, body vs neck)
    regiao_topo = img.band_color(0.0, 0.30, 0.0, 1.0, dom[0])
    regiao_meio = img.band_color(0.35, 0.65, 0.0, 1.0, dom[0])
    regiao_base = img.band_color(0.70, 1.0, 0.0, 1.0, dom[1])
    regiao_esquerda = img.band_color(0.0, 1.0, 0.0, 0.35, dom[0])
    regiao_direita = img.band_color(0.0, 1.0, 0.65, 1.0, dom[1])

    # vehicles: tires often dominate; body color = most saturated dominant
    if tipo in ("carro", "moto", "bicicleta", "aviao", "barco"):
        def _sat(c):
            return max(c) - min(c)
        best = max(dom, key=_sat)
        if _sat(best) > _sat(dom[0]) + 0.08:
            dom.remove(best)
            dom.insert(0, best)

    # --- human subtype: dress flare, backpack side mass, tied hair ---
    vestido = False; vestido_cor = shirt
    mochila = False; mochila_cor = dom[2]
    if tipo == "humano":
        flare = img.band_fill(0.46, 0.64)
        waist = img.band_fill(0.30, 0.42)
        skirt_c = img.band_color(0.46, 0.64, 0.34, 0.66, shirt)
        lower_skin = frac(img.samples(0.70, 0.90, 0.38, 0.62), is_skin)
        shirt_rgb2 = tuple(round((c ** (1/2.2)) * 255) for c in shirt)
        skirt_rgb = tuple(round((c ** (1/2.2)) * 255) for c in skirt_c)
        vestido = bool(flare > waist * 1.18 and flare > 0.34
                       and lower_skin > 0.35
                       and color_dist(shirt_rgb2, skirt_rgb) < 95)
        if vestido:
            vestido_cor = skirt_c
        dl = img.band_density(0.24, 0.52, 0.0, 0.20)
        dr = img.band_density(0.24, 0.52, 0.80, 1.0)
        side = (0.0, 0.20) if dl > dr else (0.80, 1.0)
        side_c = img.band_color(0.24, 0.52, side[0], side[1], dom[2])
        side_rgb = tuple(round((c ** (1/2.2)) * 255) for c in side_c)
        mochila = bool(abs(dl - dr) > 0.28 and max(dl, dr) > 0.45
                       and color_dist(side_rgb, shirt_rgb2) > 80
                       and not is_skin(side_rgb))
        if mochila:
            mochila_cor = side_c
        if hair_style == "longo":
            low_side = img.samples(0.22, 0.34, 0.06, 0.24) + img.samples(0.22, 0.34, 0.76, 0.94)
            if len(low_side) >= 20 and frac(low_side, lambda s: luminance(s) < 90) < 0.25:
                hair_style = "preso"
    # 3x3 region grid colors (front/back/top detail distribution)
    grade = [[img.band_color(i/3, (i+1)/3, j/3, (j+1)/3, dom[0])
              for j in range(3)] for i in range(3)]

    colors = {
        "tipo": tipo, "confianca": confianca,
        "identificacao_motivos": motivos, "segunda_opcao": segunda,
        "has_print": bool(has_print), "print_color": print_color,
        "print_shape": print_shape,
        "collar": bool(collar), "collar_color": collar_color,
        "material": material,
        "aspect": round(img.w / img.h, 3),
        "hair": hair, "skin": skin, "shirt": shirt, "jeans": jeans, "shoe": shoe,
        "chain": False,
        "hat": bool(hat), "hat_color": hat_color,
        "glasses": bool(glasses),
        "beard": bool(beard), "beard_color": beard_color,
        "long_sleeve": bool(long_sleeve), "hair_style": hair_style,
        "shorts": bool(shorts),
        "principal": dom[0], "secundaria": dom[1],
        "detalhe": dom[2], "extra": dom[3],
        "escura": escura,
        "regiao_topo": regiao_topo, "regiao_meio": regiao_meio,
        "regiao_base": regiao_base, "regiao_esquerda": regiao_esquerda,
        "regiao_direita": regiao_direita,
    }
    # fidelity: measured proportions + per-piece colors + detail flags
    try:
        medidas, pecas, detalhes = measure(img, tipo, dom)
        colors["medidas"] = medidas
        colors["pecas"] = pecas
        colors["detalhes"] = detalhes
        if tipo != "humano" and detalhes.get("subtipo"):
            colors["subtipo"] = detalhes["subtipo"]
    except Exception as e:
        print("MEDIDAS_ERRO", e)
    json.dump(colors, open(out, "w"))
    print("ANALISE", json.dumps(colors))


if __name__ == "__main__":
    main()
