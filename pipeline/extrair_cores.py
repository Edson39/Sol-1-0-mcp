#!/usr/bin/env python3
"""Analyze a background-removed image for the !modelo3d bot.

Usage: extrair_cores.py <cut.png> <colors.json>

Outputs JSON with:
- tipo: "humano" | "carro" | "moto" | "cadeira" | "animal" | "aviao" |
  "barco" | "bicicleta" | "robo" | "dinossauro" | "casa" | "arvore" |
  "guitarra" | "objeto" | "caminhao" (subtipo onibus) | "trem" |
  "helicoptero" | "foguete" | "sofa" | "tenis" | "drone" | "navio" |
  "mesa" | "luminaria" | "predio" | "controle" | "celular" |
  "tv" (subtipo monitor) | "notebook" | "fone" |
  "geladeira" (subtipo side_by_side) | "teclado" (subtipo piano) |
  "planta" (subtipo flor) | "hamburguer" | "castelo"
  (animal subtipos: cao/felino/ave/peixe/cavalo; guitarra: violao/eletrica)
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
    # rodada 13: the main subject is the one the user framed, near
    # the centre -- not simply the largest blob. A solid building
    # at the frame edge outweighed the train in front of it and
    # was kept as "the subject". Score area against distance of
    # the component centre from the frame centre.
    def _centre_score(c):
        xs = [q[0] for q in c]; ys = [q[1] for q in c]
        cx = (min(xs) + max(xs)) / 2 / max(1, w)
        cy = (min(ys) + max(ys)) / 2 / max(1, h)
        d = ((cx - 0.5) ** 2 + (cy - 0.54) ** 2) ** 0.5
        return len(c) / (1 + (d / 0.24) ** 2)
    comps.sort(key=_centre_score, reverse=True)
    # rodada 9: drop small components far from the main subject
    # (clutter blob above a sofa read as a sail -> barco; a purple
    # rectangle beside a truck front widened the box -> carro).
    # Parts of the subject (wheels, hat, rotor) sit close to or
    # inside the main box; clutter floats away from it.
    def _bbox_c(c):
        xs = [p[0] for p in c]; ys = [p[1] for p in c]
        return min(xs), min(ys), max(xs) + 1, max(ys) + 1
    mx0, my0, mx1, my1 = _bbox_c(comps[0])
    mw0, mh0 = max(1, mx1 - mx0), max(1, my1 - my0)
    kept = [comps[0]]
    for c in comps[1:]:
        cx0, cy0, cx1, cy1 = _bbox_c(c)
        gap_x = max(mx0 - cx1, cx0 - mx1, 0) / mw0
        gap_y = max(my0 - cy1, cy0 - my1, 0) / mh0
        thin_long = (cx1 - cx0 > 0.45 * mw0 and cy1 - cy0 < 0.30 * mh0) or \
                    (cy1 - cy0 > 0.45 * mh0 and cx1 - cx0 < 0.30 * mw0)
        if len(c) < 0.08 * len(comps[0]) and not thin_long \
                and (gap_x > 0.12 or gap_y > 0.12):
            continue  # far clutter
        # rodada 13: a big component far from the centred subject
        # is scenery (building beside the train, picture frame),
        # not a part of it -- parts of one subject touch or nearly
        # touch its box. Thin-long pieces overlapping the subject
        # range (rotor/wing/mast) are exempt.
        def _cdist(c):
            xs = [q[0] for q in c]; ys = [q[1] for q in c]
            cx = (min(xs) + max(xs)) / 2 / max(1, w)
            cy = (min(ys) + max(ys)) / 2 / max(1, h)
            return ((cx - 0.5) ** 2 + (cy - 0.54) ** 2) ** 0.5
        # ...but a part of the subject near the centre (truck cab
        # beside its chassis) is not scenery just for being apart
        if not thin_long and (gap_x > 0.24 or gap_y > 0.30) \
                and _cdist(c) > _cdist(comps[0]) + 0.12:
            continue
        # tall scenery tower touching the subject's side (building
        # merged against the train): rises far above the subject,
        # much taller than it, and less centred -- a subject part
        # near the centre (truck cab) fails the distance test
        if not thin_long and cy0 < my0 - 0.6 * mh0 \
                and (cy1 - cy0) > 1.3 * mh0 \
                and _cdist(c) > _cdist(comps[0]) + 0.08:
            continue
        kept.append(c)
    if len(kept) < len(comps):
        mask = Image.new("L", (w, h), 0)
        mp = mask.load()
        for c in kept:
            for x, y in c:
                mp[x, y] = 255
        mask = mask.resize(im.size, Image.NEAREST)
        from PIL import ImageChops
        im.putalpha(ImageChops.multiply(alpha, mask))
        return im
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
    if len(comps[0]) / total > 0.92 or \
            max(len(c) for c in comps[1:]) / total < 0.04:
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
        # screenshot chrome: thin bars spanning the full width at the
        # top/bottom edge (phone UI) are not part of the subject; left
        # in, they poison the bbox and fake a multi-view sheet
        bars = [c for c in comps
                if c["bbox"][0] <= 0.02 * raw.width
                and c["bbox"][2] >= 0.98 * raw.width
                and c["bbox"][3] - c["bbox"][1] <= 0.025 * raw.height]
        if bars and len(bars) < len(comps):
            alpha = raw.getchannel("A")
            apx = alpha.load()
            for c in bars:
                _m = c["scale"] * 2  # faint alpha edge outside the comp
                for y in range(max(0, c["bbox"][1] - _m),
                               min(raw.height, c["bbox"][3] + _m)):
                    for x in range(raw.width):
                        apx[x, y] = 0
            raw.putalpha(alpha)
            comps = [c for c in comps if c not in bars]
        total = sum(c["area"] for c in comps) or 1
        big = [c for c in comps if c["area"] / total > 0.05]
        profile = [c for c in big if 1.22 < c["aspect"] < 3.4]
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
        _faint = _alpha.point(lambda v: 255 if v > 64 else 0).getbbox()
        _solid = _alpha.point(lambda v: 255 if v > 128 else 0).getbbox()
        if _faint and _solid:
            # rodada 13: faint ghost alpha far from the subject
            # (isnet haze over buildings, UI circles) inflated the
            # box and poisoned every fraction (truck -> bicicleta,
            # moto screenshot -> humano) while the solid mask was
            # perfect. Keep faint extent only near the solid box.
            _mx = max(8, int(0.05 * (_solid[2] - _solid[0])))
            _my = max(8, int(0.05 * (_solid[3] - _solid[1])))
            self.bbox = (max(_faint[0], _solid[0] - _mx),
                         max(_faint[1], _solid[1] - _my),
                         min(_faint[2], _solid[2] + _mx),
                         min(_faint[3], _solid[3] + _my))
        else:
            self.bbox = (_faint or _alpha.getbbox()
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
        # rodada 13: median of the actual pixels in the bucket --
        # the bucket centre quantised every colour by up to
        # 16/channel (washed/shifted piece colours in hard photos)
        px = [c for c in s if (c[0] // 32, c[1] // 32, c[2] // 32)
              == (br, bg, bb)]
        center = tuple(statistics.median([c[i] for c in px])
                       for i in range(3))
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
    # rodada 18: colour diversity (containers/buttons/icons are
    # multicolour; a shaded car body is one hue) + dark/bright share
    hues = set()
    for s_ in all_s:
        mx, mn = max(s_), min(s_)
        if mx > 60 and (mx - mn) / mx > 0.35:
            dom = max(range(3), key=lambda i: s_[i])
            hues.add(dom * 2 + (s_[(dom + 1) % 3] > s_[(dom + 2) % 3]))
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
        "hue_bins": len(hues),
        "sat_frac": frac(all_s, lambda s: max(s) > 60
                         and (max(s) - min(s)) / max(s) > 0.35),
        "dark_frac": frac(all_s, dark),
        "bright_frac": frac(all_s, bright),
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
                          "foguete", "sofa", "tenis",
                          # rodada 14: categorias novas
                          "drone", "navio", "mesa", "luminaria",
                          "predio", "controle", "celular",
                          # rodada 19: categorias novas
                          "tv", "notebook", "fone", "geladeira",
                          "teclado", "planta", "hamburguer", "castelo")}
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
    # wheel_any required (rodada 10): a striped cat also has an open
    # bottom between its legs, but no dark wheels
    if a > 1.05 and wheel_any and f["center_bottom"] < 0.25 and f["bottom_density"] < 0.18 and f["mid_width"] > 0.72:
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
    # aviao de perfil/3-4 com asa baixa (rodada 13): very long,
    # bright fuselage, tail fin narrow on top, wing sweeping wide
    # at the bottom, no dark wheels, no skin. A long animal has
    # skin-tone fur and a narrow bottom (legs); barco is taller.
    if a > 1.75 and not wheel_any and f["top_width"] < 0.25 \
            and f["bottom_width"] > 0.55 and f["skin_torso"] < 0.10 \
            and 0.35 < f["overall"] < 0.65 \
            and (f["headlight_pair"] > 0.35 or f["sole_light"] > 0.30):
        add("aviao", 7.0, "fuselagem clara longa, asa larga embaixo, sem rodas")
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
    # rodada 9: long uniform window row = trem, not caminhao/onibus
    # rodada 13: a clean small train (roof stripe in frame, so
    # top_density high) still differs from a bus by its small
    # wheels -- bus wheels fill the bottom corners, train bogie
    # wheels do not
    trem_row = (f["win_trans"] >= 12 and f["neck_width"] > 0.90
                and f["window_dark"] > 0.30 and strong_wheels
                and a > 0.95 and (f["top_density"] < 0.55 or a > 1.9
                                  or (a > 1.6 and f["top_density"] < 0.90
                                      and max(f["wheel_l"], f["wheel_r"]) < 0.65)))
    if a > 1.02 and strong_wheels and f["mid_density"] > 0.78 \
            and f["top_density"] > 0.24 and f["top_width"] > 0.55 \
            and not trem_row:
        add("caminhao", 10.0, "caixa alta e longa sobre rodas")
    if a > 1.02 and strong_wheels and f["overall"] > 0.72 \
            and f["neck_width"] > 0.8 and f["window_dark"] > 0.15 \
            and not trem_row:
        add("caminhao", 4.0, "corpo alto com janelas preenchendo o quadro")
    if a > 1.02 and abs(f["top_left"] - f["top_right"]) > 0.35 \
            and f["top_width"] > 0.55 and strong_wheels:
        add("caminhao", 3.5, "baú alto de um lado, cabine baixa do outro")
    if f["win_trans"] >= 8 and a > 1.2 and strong_wheels \
            and f["neck_width"] > 0.75:
        add("caminhao", 3.0, "fileira de janelas")
        add("trem", 3.0, "fileira de janelas")
    # rodada 9 trem vs onibus/carro: a uniform wagon with a long
    # window row (trans>=12), neck as wide as the body and either
    # sparse roof gear (pantograph, top_density low) or a very long
    # profile is a train even in 3/4 (a~1.06) or small in clutter
    # (roof stripe cropped, top_density=1). Bus: roof solid AND
    # aspect ~1.5. Car: neck narrows at the cabin.
    if trem_row:
        add("trem", 12.0, "vagão uniforme, fileira longa de janelas")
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
    # rotor_d floor (rodada 10): a cat's ears + tail tip make a wide
    # top row too, but far sparser than a real rotor line (0.04 vs
    # 0.25+ in the helicopter cases)
    if f["rotor_w"] > 0.82 and 0.10 < f["rotor_d"] < 0.38 and a > 1.0 \
            and f["mid_density"] > 0.5 and f["bottom_density"] < 0.45 \
            and not strong_wheels:
        add("helicoptero", 9.0, "rotor fino e largo no topo, cabine no meio")
    if f["rotor_w"] > 0.9 and f["top_density"] < 0.25 and a > 1.1 \
            and not strong_wheels:
        add("helicoptero", 3.0, "linha do rotor acima do corpo")
    # foguete: tall, pointed nose widening downward, fins at base,
    # symmetric; guitar has a thin neck + round bottom instead
    if a < 0.85 and f["w_top"] < 0.22 and f["w_top"] < f["w_upper"] * 0.55 \
            and f["w_upper"] > 0.30 and f["symmetry"] > 0.80 \
            and 0.32 < f["overall"] < 0.55 and f["bottom_density"] < 0.45 \
            and f["green"] < 0.10:
        # bottom_density up to 0.45: flame+fins fill the base when
        # small in clutter (was <0.28, foguete virava humano)
        add("foguete", 9.0, "bico pontudo alargando pra baixo, simétrico")
    if a < 0.8 and f["w_lower"] > f["w_upper"] * 1.15 \
            and 0.30 < f["neck_width"] < 0.60 and f["symmetry"] > 0.8 \
            and f["w_top"] < 0.30 and f["overall"] < 0.60 \
            and f["bottom_density"] < 0.45:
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
    if f["headlight_pair"] > 0.10 and wheels_both and 0.75 < a < 1.35 \
            and f["neck_width"] < 0.85 and f["win_trans"] < 10:
        # bright wagon flanks are not headlights (trem 3/4, rodada 9)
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
    # aviao de frente com asa pálida (rodada 9): wings survive only
    # as outline, leaving a very sparse pointed fuselage column —
    # overall<0.26, needle top, thin neck, empty top/bottom, no
    # skin. Humano has a wide head/shoulders and skin; foguete is
    # denser with wide fins; guitarra/barco have a solid base.
    if 0.5 < a < 1.0 and f["overall"] < 0.26 and f["w_top"] < 0.10 \
            and f["neck_width"] < 0.28 and f["top_density"] < 0.18 \
            and f["bottom_density"] < 0.18 and f["skin_face"] < 0.05 \
            and 0.25 < f["mid_width"] < 0.55 and f["bottom_width"] < 0.30:
        add("aviao", 9.0, "fuselagem fina de frente, asa pálida")
    # aviao de frente so fuselagem (rodada 13): pale wings vanish
    # against buildings/sky, leaving a narrow symmetric column --
    # pointed tail tip on top, wide fuselage middle, dark cockpit,
    # small gear at the bottom. Foguete/guitarra/robo are wider
    # (a>0.5), humano has skin and a head-width top.
    if a < 0.42 and f["symmetry"] > 0.80 and f["w_top"] < 0.18 \
            and f["w_upper"] > 0.45 and f["overall"] > 0.38 \
            and f["bottom_width"] < 0.45 and f["skin_face"] < 0.05 \
            and f["window_dark"] > 0.08:
        add("aviao", 14.0, "fuselagem estreita de frente, cockpit escuro")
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
    # moto 3/4 fechado (foto real, rodada 8): aspecto encurtado pela
    # perspectiva, uma roda grande dominante, centro inferior aberto,
    # massa do tanque/motor no meio e topo esparso (guidão/retrovisor).
    # Humano tem pele/roda fraca, cadeira tem encosto denso no topo.
    if 0.70 < a < 1.25 and max(f["wheel_l"], f["wheel_r"]) > 0.55 \
            and f["center_bottom"] < 0.18 and f["mid_density"] > 0.55 \
            and f["top_density"] < 0.32 and f["skin_face"] < 0.05:
        add("moto", 6.0, "moto 3/4: roda grande, centro aberto, tanque no meio")
    # moto de perfil/3-4 sem cabine: topo quase vazio e pescoço fino
    # entre guidão e banco (carro tem cabine preenchendo o topo)
    if a > 1.0 and wheels_both and f["top_density"] < 0.12 \
            and f["neck_width"] < 0.30 and f["mid_width"] > 0.80:
        add("moto", 6.0, "sem cabine: topo vazio, guidão e banco baixos")
    if f["leg_cols"] >= 4 and abs(f["top_left"] - f["top_right"]) > 0.28 \
            and f["overall"] < 0.5 and a > 0.75 and f["rotor_w"] < 0.8:
        add("animal", 6.0, "quatro patas longas e cabeça alta de um lado")
    # ---- rodada 10: profile car / front robot / profile bird ----
    # profile car (photo or drawing): two dark wheels, body+cabin
    # filling the middle band almost solidly (mid>0.88; moto max
    # 0.81, bicicleta one dark corner only) and a dark glass band.
    # Truck/bus keep their higher box gates; neck<0.85 keeps the
    # uniform wagon (trem) out.
    if 1.3 < a < 2.6 and wheels_both and f["mid_density"] > 0.88 \
            and f["overall"] > 0.47 and f["window_dark"] > 0.20 \
            and f["neck_width"] < 0.85:
        add("carro", 8.0, "perfil sólido com cabine de vidro e duas rodas")
    # front robot, tall-thin or short-wide: symmetric, no skin, two
    # bright eyes, solid legs/feet in the center bottom. Foguete has
    # an empty center bottom (fins), carro de frente is wider
    # (a>1.0), moto de frente is sparser, animal de frente has skin.
    if a < 0.95 and f["symmetry"] > 0.80 and f["skin_face"] < 0.05 \
            and f["overall"] > 0.42 and f["center_bottom"] > 0.50 \
            and f["headlight_pair"] > 0.25:
        add("robo", 11.0, "frente simétrica, olhos brilhantes, pernas sólidas")
    # profile bird: asymmetric (beak/tail), head+body mass on top,
    # thin legs + tail as 3+ bottom columns, no skin face. A person
    # is symmetric with 1 leg column in these features.
    if 0.7 < a < 1.15 and f["symmetry"] < 0.45 and f["skin_face"] < 0.05 \
            and f["leg_cols"] >= 3 and 0.35 < f["mid_density"] < 0.62 \
            and f["top_density"] > 0.28 and not wheels_both:
        add("animal", 5.0, "ave de perfil: cabeça/corpo em cima, pernas finas")
    # ---- rodada 14: categorias novas (gates conservadores, varios
    # sinais ao mesmo tempo; medidos contra as 20 categorias atuais
    # para nao roubar caso existente) ----
    # drone: 4 rotores largos no topo, corpo estreito no meio,
    # pernas/camera vazadas embaixo. Helicoptero tem cabine densa
    # no meio (mid 0.60-0.67 medido) e centro inferior cheio.
    # Rodada 15: drone fotografico/3-4 mid=0.524 perdia por 0.004
    if a > 1.20 and f["rotor_w"] > 0.88 and f["top_width"] > 0.80 \
            and f["overall"] < 0.40 and f["mid_density"] < 0.56 \
            and f["bottom_density"] < 0.24 and f["center_bottom"] < 0.45 \
            and f["symmetry"] > 0.60 and f["w_upper"] < 0.65 \
            and f["skin_face"] < 0.05:
        add("drone", 13.0, "rotores largos no topo, corpo estreito, pernas vazadas")
    # navio: casco longo e solido preenchendo a base, superestrutura/
    # conteineres esparsos em cima, sem rodas de verdade. Tenis tem
    # sola clara e topo mais denso; caminhao/trem tem topo largo e
    # base vazada entre rodas.
    if a > 1.30 and f["bottom_density"] > 0.60 \
            and f["center_bottom"] > 0.75 and f["top_density"] < 0.34 \
            and 0.50 < f["mid_density"] < 0.90 \
            and f["sole_light"] < 0.16 and f["skin_face"] < 0.05 \
            and (abs(f["top_left"] - f["top_right"]) > 0.16
                 or f["win_trans"] >= 14):
        add("navio", 13.0, "casco longo solido na base, superestrutura em cima")
    # mesa: tampo largo em cima, meio quase vazio, pernas nos lados.
    # Sofa/cadeira tem meio denso; drone tem rotores e meio mais cheio.
    if a > 1.05 and f["mid_density"] < 0.32 and f["overall"] < 0.48 \
            and f["symmetry"] > 0.75 and f["center_bottom"] < 0.35 \
            and f["neck_width"] > 0.65 and f["bottom_density"] < 0.28 \
            and f["top_density"] > 0.35:
        add("mesa", 13.0, "tampo largo, meio vazio, pernas nos lados")
    # luminaria: cupula larga e densa no topo, haste fina no meio,
    # base estreita embaixo, simetrica, sem verde (arvore tem copa
    # verde e meio mais denso; casa tem meio solido).
    # rodada 15: cupula amarela sombreada le como pele
    # (skin_face 0.95) e o 3/4 baixa a simetria pra 0.79; humano
    # tem top_density 0.34, nao alcanca o gate da cupula
    if a < 0.98 and f["top_density"] > 0.60 and f["mid_density"] < 0.40 \
            and f["w_lower"] < 0.26 and f["symmetry"] > 0.75 \
            and f["green"] < 0.08 and f["top_width"] > 0.50:
        add("luminaria", 13.0, "cupula larga no topo, haste fina, base estreita")
    # predio: bloco alto e denso de ponta a ponta com grade de
    # janelas (transicoes repetidas). Casa tem telhado estreito e
    # meio menos denso; celular e mais estreito e sem grade.
    if 0.40 < a < 0.92 and f["overall"] > 0.76 \
            and f["top_width"] > 0.68 and f["bottom_density"] > 0.65 \
            and f["win_trans"] >= 5 and f["symmetry"] > 0.75 \
            and f["skin_face"] < 0.05:
        add("predio", 13.0, "bloco alto denso com grade de janelas")
    # controle (gamepad): corpo largo e denso em cima, dois grips
    # descendo nos lados com o centro inferior vazio, simetrico.
    # Sofa/onibus tem centro inferior cheio; mesa tem meio vazio.
    if a > 1.15 and f["center_bottom"] < 0.14 and f["symmetry"] > 0.82 \
            and f["top_density"] > 0.58 and f["mid_density"] > 0.55 \
            and 0.16 < f["bottom_density"] < 0.52 and f["leg_cols"] >= 2 \
            and f["overall"] > 0.48 and f["skin_face"] < 0.05:
        add("controle", 13.0, "corpo largo, dois grips, centro inferior vazio")
    # controle escuro em fundo escuro com sombra (rodada 15): o
    # vao entre os grips enche de sombra/chao e o bloco vira
    # solido -- simetrico, denso de ponta a ponta, corpo escuro
    # (window_dark alto), sem fileira de janelas. Sofa tem base
    # vazada e tecido claro; onibus tem janelas e base vazada.
    if 1.15 < a < 1.65 and f["symmetry"] > 0.88 \
            and f["overall"] > 0.78 and f["bottom_density"] > 0.55 \
            and f["center_bottom"] > 0.55 and f["win_trans"] <= 3 \
            and f["top_density"] > 0.75 and f["window_dark"] > 0.65 \
            and f["skin_face"] < 0.05:
        add("controle", 15.0, "bloco escuro simetrico, grips fundidos na sombra")
    # celular: retangulo alto, fino e solido de ponta a ponta, sem
    # grade de janelas. Predio tem grade; objeto e menos denso e
    # mais largo; guitarra tem pescoco fino (neck baixo).
    # rodada 15: icones/sol na tela leem como pele (0.15)
    if a < 0.65 and f["overall"] > 0.80 and f["top_width"] > 0.72 \
            and f["neck_width"] > 0.72 and f["bottom_density"] > 0.58 \
            and f["win_trans"] <= 4 and f["symmetry"] > 0.80 \
            and f["skin_face"] < 0.20:
        add("celular", 13.0, "retangulo alto fino e solido, tela de ponta a ponta")
    # ---- rodada 18: foto 3/4 sombreada (previa 3D em cena baguncada,
    # sombra forte, print com UI colorida, luz ruim). O 3/4 encurta o
    # aspecto (1.1-1.75, nao o perfil >2), adensa as bandas e mostra
    # UMA roda so -- os gates de perfil chapado nao disparam e os
    # pontos genericos de carro/humano venciam (12/45 no conjunto
    # novo). Cada gate abaixo foi medido contra os 170 casos antigos
    # + os 45 novos: zero falso positivo nos antigos (exceto navio,
    # que tambem pega o controle-foto da rodada 15 -- la o gate de
    # controle vale 15 e continua vencendo; e robo, que pega
    # predio/celular 3/4 -- os gates deles valem 13 > 11 daqui).
    # animal 3/4: pelagem no torso, patas separadas, sem janela/roda
    if 0.95 < a < 1.45 and f["skin_torso"] > 0.55 \
            and f["bottom_density"] < 0.25 and f["leg_cols"] >= 3 \
            and f["win_trans"] <= 5:
        add("animal", 12.0, "animal 3/4: pelagem, patas, sem rodas")
    # robo 3/4 estreito e denso, frente escura, sem pele
    if a < 0.55 and f["overall"] > 0.55 and f["symmetry"] > 0.80 \
            and f["skin_face"] < 0.05 and f["window_dark"] > 0.60 \
            and f["bottom_density"] > 0.35 and f["win_trans"] <= 4:
        add("robo", 11.0, "robo 3/4 estreito e denso, sem pele")
    # robo pequeno no canto: so a cabeca sobrevive ao recorte --
    # bloco simetrico escuro e denso de ponta a ponta
    if 0.80 < a < 1.10 and f["overall"] > 0.62 \
            and f["symmetry"] > 0.85 and f["window_dark"] > 0.70 \
            and f["top_density"] > 0.65 and f["skin_face"] < 0.05 \
            and f["center_bottom"] > 0.80:
        add("robo", 11.0, "cabeca de robo simetrica e escura")
    # drone 3/4: rotores finos somem, sobra corpo+pernas vazado
    if a > 1.15 and f["overall"] < 0.30 and f["top_density"] < 0.15 \
            and f["bottom_density"] < 0.15 \
            and 0.30 < f["mid_density"] < 0.60 \
            and f["neck_width"] < 0.30:
        add("drone", 12.0, "drone 3/4: corpo vazado, topo e base vazios")
    # navio 3/4: casco solido na base + conteineres multicoloridos
    if 1.15 < a < 1.60 and f["bottom_density"] > 0.38 \
            and f["center_bottom"] > 0.65 and f["overall"] > 0.65 \
            and f["hue_bins"] >= 4:
        add("navio", 12.0, "navio 3/4: casco solido, conteineres coloridos")
    # mesa 3/4: tampo denso em cima, meio e centro inferior vazios
    if a > 1.25 and f["top_density"] > 0.60 \
            and f["mid_density"] < 0.35 and f["center_bottom"] < 0.10 \
            and f["bottom_density"] < 0.15:
        add("mesa", 12.0, "mesa 3/4: tampo em cima, pernas vazadas")
    # predio 3/4: bloco alto denso, grade de janelas, telhado estreito
    if 0.40 < a < 0.70 and f["overall"] > 0.68 \
            and f["win_trans"] >= 5 and f["symmetry"] > 0.80 \
            and f["bottom_density"] > 0.60 and f["skin_face"] < 0.05:
        add("predio", 12.0, "predio 3/4: bloco alto com grade de janelas")
    # controle 3/4: corpo escuro denso, grips com centro vazio
    if 1.15 < a < 1.60 and f["center_bottom"] < 0.08 \
            and f["top_density"] > 0.65 and f["mid_density"] > 0.70 \
            and f["window_dark"] > 0.70 and f["bottom_density"] < 0.35:
        add("controle", 12.0, "controle 3/4: corpo escuro, grips, centro vazio")
    # guitarra vertical 3/4: braco finissimo, corpo redondo embaixo
    if a < 0.90 and f["neck_width"] < 0.16 \
            and 0.35 < f["bottom_density"] < 0.55 \
            and f["overall"] < 0.32 and f["top_density"] < 0.20 \
            and f["bottom_width"] > 0.35:
        add("guitarra", 12.0, "guitarra 3/4: braco fino, corpo embaixo")
    # aviao 3/4: fuselagem densa no meio, centro inferior vazio
    if 1.05 < a < 1.50 and f["center_bottom"] < 0.10 \
            and f["bottom_density"] < 0.18 and f["mid_density"] > 0.60 \
            and f["skin_torso"] < 0.05 and f["top_density"] > 0.35:
        add("aviao", 12.0, "aviao 3/4: fuselagem no meio, base vazia")
    # caminhao 3/4: bau alto e largo, uma roda dominante
    if 1.15 < a < 1.60 and f["top_width"] > 0.60 \
            and f["neck_width"] > 0.82 and f["mid_density"] > 0.88 \
            and f["overall"] > 0.65 \
            and max(f["wheel_l"], f["wheel_r"]) > 0.60 \
            and f["bottom_density"] < 0.35:
        add("caminhao", 12.0, "caminhao 3/4: bau alto sobre rodas")
    # sofa 3/4/print: bloco largo denso, centro inferior cheio
    if a > 1.45 and f["overall"] > 0.68 and f["top_density"] > 0.62 \
            and f["window_dark"] < 0.22 and f["center_bottom"] > 0.55 \
            and f["bottom_density"] < 0.45 and f["win_trans"] <= 6:
        add("sofa", 12.0, "sofa 3/4: encosto e assento largos e densos")
    # tenis 3/4: perfil longo, cadarco/listras = transicoes repetidas
    if a > 1.45 and f["top_density"] < 0.55 \
            and f["bottom_density"] < 0.30 \
            and f["center_bottom"] > 0.45 and f["overall"] < 0.62 \
            and f["neck_width"] < 0.75 and f["win_trans"] >= 10:
        add("tenis", 12.0, "tenis 3/4: perfil longo com cadarco")
    # foguete luz ruim: simetria cai pra 0.66 com sombra de um lado
    if 0.45 < a < 0.85 and f["w_top"] < 0.22 \
            and f["w_top"] < f["w_upper"] * 0.55 \
            and f["symmetry"] > 0.60 and 0.32 < f["overall"] < 0.55 \
            and f["bottom_density"] < 0.45 and f["green"] < 0.10 \
            and f["headlight_pair"] > 0.08:
        add("foguete", 12.0, "foguete sombreado: bico pontudo, base larga")
    # barco 3/4: casco+vela assimetricos, tronco solido, sem janela
    if a < 0.85 and f["overall"] > 0.58 and f["trunk"] > 0.85 \
            and f["window_dark"] < 0.15 and f["bottom_density"] > 0.45 \
            and f["green"] < 0.10 and f["symmetry"] < 0.62:
        add("barco", 12.0, "barco 3/4: vela assimetrica, casco solido")
    # bicicleta cortada na borda: quadro vazado, duas rodas, topo vazio
    if 0.90 < a < 1.40 and f["overall"] < 0.42 \
            and f["neck_width"] < 0.20 and f["top_density"] < 0.18 \
            and f["wheel_l"] > 0.40 and f["wheel_r"] > 0.40 \
            and f["mid_density"] < 0.55:
        add("bicicleta", 12.0, "bicicleta cortada: quadro vazado, duas rodas")
    # moto print/site 3/4: sem cabine, centro aberto, duas rodas
    if 1.15 < a < 1.60 and f["top_density"] < 0.35 \
            and f["mid_density"] > 0.70 and f["center_bottom"] < 0.32 \
            and f["wheel_l"] > 0.40 and f["wheel_r"] > 0.40 \
            and f["overall"] < 0.68 and f["neck_width"] < 0.80:
        add("moto", 12.0, "moto 3/4/print: sem cabine, centro aberto")
    # casa luz ruim: so o telhado sobrevive ao recorte
    if 0.70 < a < 1.10 and f["top_density"] > 0.60 \
            and f["mid_density"] < 0.40 and f["win_trans"] >= 14 \
            and f["top_width"] > 0.65:
        add("casa", 10.0, "telhado denso sobrevivente do recorte")
    # dinossauro sombreado: verde some na sombra, cabeca alta de um
    # lado, patas separadas, assimetrico
    if 0.90 < a < 1.30 and f["symmetry"] < 0.40 \
            and f["leg_cols"] >= 3 \
            and abs(f["top_left"] - f["top_right"]) > 0.60 \
            and f["bottom_density"] < 0.25 and f["skin_face"] < 0.05:
        add("dinossauro", 10.0, "dinossauro sombreado: cabeca alta, patas")
    # objeto 3/4 denso simetrico com detalhe repetido
    if a < 0.85 and f["overall"] > 0.50 and f["symmetry"] > 0.70 \
            and f["top_density"] < 0.55 and f["skin_face"] < 0.05 \
            and f["win_trans"] >= 6 and f["wheel_l"] > 0.50 \
            and f["wheel_r"] > 0.50:
        add("objeto", 10.0, "objeto 3/4 denso e simetrico")
    # ---- rodada 19: categorias novas (gates conservadores, varios
    # sinais ao mesmo tempo; medidos contra os 215 casos existentes
    # via features-all da rodada 18: zero falso positivo) ----
    # tv/monitor: tela larga e escura ocupando topo+meio, base
    # estreita de pescoco+pe oval embaixo. Controle tem base larga
    # e cheia (grips); notebook tem base cheia e clara (teclado).
    if 1.0 < a < 2.0 and f["top_density"] > 0.75 \
            and f["mid_density"] > 0.75 and f["window_dark"] > 0.55 \
            and f["bottom_density"] < 0.48 and f["bottom_width"] < 0.62 \
            and f["symmetry"] > 0.80 and f["leg_cols"] <= 2 \
            and f["skin_face"] < 0.05 and f["win_trans"] <= 8:
        add("tv", 14.0, "tela larga escura, pescoco e pe estreito")
    # notebook aberto: tela escura em cima mais estreita que a base,
    # base cheia e clara com teclado embaixo. Controle escuro tem
    # base escura (sole_light baixo) e centro inferior vazio.
    if 0.85 < a < 1.7 and f["overall"] > 0.68 \
            and f["bottom_density"] > 0.65 and f["center_bottom"] > 0.70 \
            and f["window_dark"] > 0.45 and f["sole_light"] > 0.22 \
            and f["top_width"] < 0.92 and f["bottom_width"] > 0.82 \
            and f["symmetry"] > 0.80:
        add("notebook", 16.0, "tela escura sobre base clara de teclado")
    # fone: arco fino no topo, duas conchas nos lados embaixo,
    # centro inferior totalmente vazado, simetrico. Controle tem
    # topo denso (corpo); mesa tem tampo denso e meio vazio.
    if 0.7 < a < 1.4 and f["center_bottom"] < 0.12 \
            and f["leg_cols"] == 2 and 0.28 < f["bottom_density"] < 0.62 \
            and f["top_density"] < 0.48 and f["overall"] < 0.52 \
            and f["symmetry"] > 0.82 and f["mid_density"] < 0.50 \
            and f["bottom_width"] > 0.70:
        add("fone", 15.0, "arco fino, duas conchas, centro vazado")
    # geladeira: bloco alto, claro e solido de ponta a ponta, sem
    # grade de janelas nem tela escura. Celular tem tela escura/
    # colorida (window_dark alto, bright baixo); predio tem grade.
    if 0.34 < a < 0.78 and f["overall"] > 0.80 \
            and f["bright_frac"] > 0.40 and f["window_dark"] < 0.14 \
            and f["win_trans"] <= 5 and f["bottom_density"] > 0.65 \
            and f["top_width"] > 0.80 and f["dark_frac"] < 0.20:
        add("geladeira", 15.0, "bloco alto claro e solido, sem janelas")
    # geladeira clara em fundo claro: o recorte come o corpo e so
    # sobra o topo claro com display/imas (overall 0,25 medido;
    # zero falso positivo nos 215 casos antigos)
    if 0.4 < a < 0.8 and f["bright_frac"] > 0.55 \
            and f["window_dark"] < 0.05 and f["win_trans"] == 0 \
            and f["top_width"] > 0.80 and f["dark_frac"] < 0.05 \
            and f["sat_frac"] < 0.10 and f["top_density"] > 0.35 \
            and f["skin_face"] < 0.05:
        add("geladeira", 12.0, "topo claro de geladeira sobrevivente do recorte")
    # teclado/piano: corpo longo e denso no topo com fileira de
    # teclas (transicoes repetidas + faixa clara), pe vazado
    # embaixo. Mesa nao tem teclas; trem/caminhao tem meio solido.
    if a > 1.25 and f["win_trans"] >= 14 and f["bright_frac"] > 0.12 \
            and f["top_density"] > 0.70 and f["bottom_density"] < 0.42 \
            and f["center_bottom"] < 0.45 and f["overall"] < 0.72 \
            and f["neck_width"] > 0.80:
        add("teclado", 14.0, "corpo longo com fileira de teclas, pe vazado")
    # planta em vaso: folhagem verde esparsa no topo (topo estreito),
    # vaso solido e largo no centro inferior. Arvore tem tronco
    # fino e base vazada; dinossauro e alongado sem vaso.
    if a < 1.25 and f["green"] > 0.30 and f["green_top"] > 0.45 \
            and f["bottom_density"] > 0.26 and f["center_bottom"] > 0.60 \
            and f["top_width"] < 0.55 and f["overall"] < 0.62 \
            and f["trunk"] > 0.60:
        add("planta", 14.0, "folhagem verde sobre vaso solido")
    # hamburguer: cupula do pao estreita no topo, camadas saturadas
    # (alface verde no meio), base cheia e simetrica. Sofa tem base
    # vazada; navio tem topo esparso; animal tem patas/base vazada.
    if 1.0 < a < 1.95 and f["overall"] > 0.66 \
            and f["bottom_density"] > 0.55 and f["center_bottom"] > 0.70 \
            and f["sat_frac"] > 0.50 and 0.03 < f["green"] < 0.32 \
            and f["top_width"] < 0.68 and f["window_dark"] < 0.30 \
            and f["symmetry"] > 0.80:
        add("hamburguer", 14.0, "pao em cupula, camadas coloridas, base cheia")
    # castelo: torres/telhados esparsos no topo, muralha densa no
    # meio e na base, janelas repetidas, simetrico. Casa tem topo
    # denso (telhado cheio); predio e mais alto e sem telhado conico.
    if 0.72 < a < 1.4 and f["overall"] > 0.58 \
            and f["bottom_density"] > 0.62 and f["mid_density"] > 0.70 \
            and 0.20 < f["top_density"] < 0.60 and f["symmetry"] > 0.82 \
            and f["win_trans"] >= 4 and f["hue_bins"] >= 3 \
            and f["skin_face"] < 0.08 and f["green"] < 0.12:
        add("castelo", 14.0, "torres no topo, muralha densa e simetrica")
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


def _piece_color(col, nx, ny, x0, x1, y0, y1, pred, fallback,
                 bright=False):
    s = [col[y][x] for y in range(int(y0 * ny), int(y1 * ny))
         for x in range(int(x0 * nx), int(x1 * nx))
         if col[y][x] and pred(col[y][x])]
    if len(s) < 8:
        return fallback
    buckets = Counter((r // 32, g // 32, b // 32) for r, g, b in s)
    if bright:
        # painted pieces: the shaded side of the tank outnumbers the
        # lit side in a 3/4 photo and the dominant bucket comes out
        # near-black (red Titan -> black bike, rodada 8); weight
        # buckets by brightness so the lit paint color wins.
        # rodada 13: also reward saturation -- in a polluted/shadowed
        # photo the grey-blue shadow/background bucket can outnumber
        # the paint (red cab -> blue-grey, green frame -> lilac);
        # real paint keeps its hue in shadow, grey does not.
        def _w(kv):
            (br, bg, bb), n = kv
            lum = (br * 32 + bg * 32 + bb * 32) / 3 / 255
            sat = (max(br, bg, bb) - min(br, bg, bb)) * 32 / 255
            return n * (0.10 + lum ** 2.2) * (0.55 + 0.9 * sat)
        _b = max(buckets.items(), key=_w)[0]
    else:
        _b = buckets.most_common(1)[0][0]
    # rodada 13: median of the bucket's real pixels, not its centre
    px = [c for c in s if (c[0] // 32, c[1] // 32, c[2] // 32) == _b]
    return lin([statistics.median([c[i] for c in px]) for i in range(3)])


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
        if teto<0.07 and (cx1-cx0)>0.50 and tras<0.30 and cx0>0.05 and cx1<0.90 and capo<0.34: return "suv"
        if a<1.65: return "seda"
        if cx0>0.38 and tras>0.33 and a>1.5: return "picape"
        if a>2.25 and teto>0.09: return "esportivo"
        if a<1.78 and teto<0.09 and (cx1-cx0)>0.46: return "suv"
        # long low profile, cabin set back, hood+trunk both low
        if a>1.9 and (cx1-cx0)<0.52 and capo>0.34 and cx0>0.26: return "esportivo"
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
                and (det.get("bico_frac",0)>=0.30
                     or det.get("bolha_frac",0)>=0.20
                     or (det.get("paralama_alto_frac",0)>=0.16 and raio)) \
                and (esc_alto or m.get("roda_frente_tras",1.0)>=1.07
                     or raio) and fairing<=0.72:
            return "trail"
        # custom/cruiser by proportions: big tall tank, smallish
        # wheels, low exhaust, no bubble/full fairing (seat/bar
        # heights alone are unreliable when mirrors/reflection poison
        # the dense-top scan, rodada 8)
        _tank=m.get("tanque") or {}
        if _tank.get("h",0)>=0.34 and _tank.get("w",0)>=0.29 \
                and wheel<=0.29 and not esc_alto \
                and det.get("bolha_frac",0)<0.12 and fairing<=0.80 \
                and det.get("vao_central_frac",0)<0.30:
            return "custom"
        # esportiva: full fairing mass + bubble, low bar; in a
        # foreshortened 3/4 the fairing fraction inflates, so there
        # the dark bubble is mandatory (street 3/4 is not esportiva)
        if fairing>0.52 and det.get("carenagem_baixa_frac",0)>0.50 \
                and 0.30<=seat<=0.41 \
                and m.get("banco_guidao_dy",0.2)>=-0.03 \
                and (det.get("bolha_frac",0)>=0.30
                     or (a>=1.35 and det.get("bolha_frac",0)>=0.12
                         and m.get("banco_guidao_dy",0.2)<=0.16)):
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
        # rodada 18: cao 3/4 tambem tem cabeca alta de um lado, mas
        # o outro lado do topo e o corpo/rabo (0.36); cavalo tem o
        # lado oposto quase vazio (0.02 medido)
        neck_lo=min(dens(0.0,0.30,0.72,1.0),dens(0.0,0.30,0.0,0.28))
        if a>0.95 and neck_hi>0.30 and neck_lo<0.18 and legs<0.30 and _legs>=3 \
                and dens(0.30,0.60,0.30,0.70)>0.55:
            return "cavalo"
        if a>1.08 and legs<0.30 and max(tail_l,tail_r)>0.28 \
                and dens(0.0,0.30)<0.28 and dens(0.35,0.65)>0.68:
            return "peixe"
        head_w=(m.get("cabeca") or {}).get("w",0.34)
        if a>1.38 and head_w<0.27 and dens(0.15,0.45,0.0,0.22)>0.20: return "felino"
        # striped coat + ear/tail mass up high (rodada 10)
        if a>1.25 and det.get("padrao")=="listras_v" and det.get("orelha_frac",0)>0.06: return "felino"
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
    if tipo=="guitarra":
        # violao: boca escura redonda no centro do corpo; eletrica:
        # corpo solido sem boca, captadores escuros na parte baixa
        # (rodada 14; boca_frac/captador_frac medidos em measure())
        # rodada 15: eletrica sombreada escurece o centro do corpo
        # e le como boca (0.87), mas captadores+ponte cobrem a
        # faixa baixa quase toda (0.97; violao max 0.73 medido)
        if det.get("captador_frac",0)>0.85: return "eletrica"
        if det.get("boca_frac",0)>0.30: return "violao"
        # rodada 18: violao 3/4 diagonal -- a boca cai fora da
        # janela central (boca_frac=0) e ele virava eletrica; o
        # corpo de madeira quente separa limpo (0.53-0.86 medido
        # vs <0.03 nas eletricas pintadas)
        if det.get("corpo_madeira_frac",0)>0.35: return "violao"
        if det.get("boca_frac",1)<0.14 and det.get("captador_frac",0)>0.10:
            return "eletrica"
        return "violao"
    if tipo=="navio":
        return "cargueiro" if det.get("conteiner_frac",0)>0.12 else "navio"
    if tipo=="mesa":
        return "redonda" if a<1.15 else "retangular"
    if tipo=="luminaria":
        return "chao" if a<0.55 else "mesa"
    if tipo=="celular":
        return "celular"
    # rodada 19: subtipos das categorias novas (conservadores;
    # o padrao e a forma classica do builder)
    if tipo=="tv":
        # monitor: tela menos larga (4:3/16:10 de mesa) que tv 16:9
        return "monitor" if a<1.15 else "tv"
    if tipo=="geladeira":
        # side-by-side e bem mais larga que a duplex comum
        return "side_by_side" if a>0.62 else "duplex"
    if tipo=="teclado":
        # piano (vertical/de cauda visto de frente) e menos alongado
        # que o teclado eletronico no pe em X
        return "piano" if a<1.32 else "teclado"
    if tipo=="planta":
        return "flor" if det.get("flor_frac",0)>0.03 else "planta"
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
        def _row_dens(gy, x0, x1):
            cells = fg[gy][int(x0 * nx):int(x1 * nx)]
            return sum(cells) / len(cells) if cells else 0.0
        def top_dense(x0, x1, thresh):
            # sustained density over ~4 rows: a mirror head, stalk or
            # screenshot line is dense for 1-2 rows only and must not
            # set the seat height (banco_y=0 bug, rodada 8)
            for gy in range(int(0.03 * ny), ny - 4):
                if sum(_row_dens(gy + k, x0, x1)
                       for k in range(4)) / 4 > thresh:
                    return round(gy / ny, 3)
            return top_med(x0, x1, 0.25)
        def bar_dense(x0, x1):
            # handlebar row: dark AND reasonably filled, sustained;
            # mirror heads above it are dark but sparse
            for gy in range(int(0.06 * ny), int(0.45 * ny) - 3):
                ok = 0
                for k in range(3):
                    cells = [col[gy + k][gx] for gx in range(
                        int(x0 * nx), int(x1 * nx)) if col[gy + k][gx]]
                    if cells and frac(cells, dark) > 0.34 \
                            and _row_dens(gy + k, x0, x1) > 0.16:
                        ok += 1
                if ok >= 2:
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
            # round only reads round from front/3-4; in profile a
            # teardrop mask lens also blobs round but is trapezoidal
            det["farol_forma"] = "redondo" if (
                0.65 < farol["w"] / max(farol["h"], 0.01) < 1.45
                and farol["w"] < 0.16
                and img.w / img.h < 1.30) else "trapezoidal"
        esc = _blob(col, nx, ny, 0.05, 0.44, 0.30, 0.95, light_gray) if front_right \
            else _blob(col, nx, ny, 0.56, 0.95, 0.30, 0.95, light_gray)
        if esc:
            esc["cx"] = fx(esc["cx"])
            m["escapamento"] = esc
            det["escapamento_alto"] = bool(esc["cy"] < 0.55)
        det["guidao_alto"] = bool(m["guidao_y"] < m["banco_y"] - 0.16)
        # top box / luggage: solid blob behind/above the seat rear
        rear = (0.0, 0.20) if front_right else (0.80, 1.0)
        bau_density = sum(1 for y in range(int(0.10 * ny), int(max(0.12, m["banco_y"] - 0.06) * ny))
                          for x in range(int(rear[0] * nx), int(rear[1] * nx))
                          if fg[y][x])
        bau_area = max(1, int((rear[1] - rear[0]) * nx) *
                       max(1, int((m["banco_y"] - 0.16) * ny)))
        # a top box only reads in profile-ish views; from the front
        # the mirrors/bar fake the same density (giant box, rodada 8)
        det["bau"] = bool(bau_density / bau_area > 0.35
                          and img.w / img.h > 1.15)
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
        pecas["tanque"] = _piece_color(col, nx, ny, *X(0.42, 0.70), 0.22, 0.48, saturated, dom[0], bright=True)
        pecas["banco"] = _piece_color(col, nx, ny, *X(0.14, 0.42), 0.24, 0.45, dark, dom[1])
        pecas["paralama"] = _piece_color(col, nx, ny, *X(0.68, 0.95), 0.42, 0.62, saturated, pecas["tanque"], bright=True)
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
                                          pecas["tanque"], bright=True)
        pecas["tampa"] = _piece_color(
            col, nx, ny, *X(0.16, 0.44), 0.42, 0.66,
            lambda c: dark(c) or saturated(c), dom[1])
        pecas["aro"] = _piece_color(col, nx, ny, 0.0, 1.0, 0.68, 0.95,
                                    light_gray, pecas["rodas"])
        if det.get("grafismo_presente"):
            pecas["grafismo"] = _piece_color(
                col, nx, ny, *X(0.30, 0.80), 0.26, 0.62, light_gray,
                pecas["faixa"], bright=True)

    elif tipo == "carro":
        # front side (rodada 10): bright headlight blob at one end +
        # red tail light at the other; normalize front to +X (right)
        # so a car facing left does not build mirrored (cabin/hood
        # swapped). Conservative: only flip on a clear score win.
        def _end_frac(x0, x1, pred):
            cells = [col[y][x] for y in range(int(0.30 * ny), int(0.68 * ny))
                     for x in range(int(x0 * nx), int(x1 * nx)) if col[y][x]]
            return frac(cells, pred)
        _red = lambda c: c[0] > 110 and c[0] > c[1] + 50
        _score_r = _end_frac(0.84, 1.0, bright) + _end_frac(0.0, 0.16, _red)
        _score_l = _end_frac(0.0, 0.16, bright) + _end_frac(0.84, 1.0, _red)
        front_right = not (_score_l > _score_r + 0.08)
        m["frente_direita"] = bool(front_right)
        def X(a, b):
            return (a, b) if front_right else (1 - b, 1 - a)
        # cabin = x-range where the roofline is high; hood = front top
        # cabin = longest contiguous run of high roofline columns
        # (rodada 10): a rear wing / mirror is a separate short run
        # and must not stretch the cabin to the tail
        _runs, _cur = [], []
        for gx in range(nx):
            if top[gx] < 0.30:
                _cur.append(gx)
            elif _cur:
                _runs.append(_cur); _cur = []
        if _cur:
            _runs.append(_cur)
        roof = max(_runs, key=len) if _runs else []
        if roof:
            cx0, cx1 = roof[0] / nx, roof[-1] / nx
            if not front_right:
                cx0, cx1 = 1 - cx1, 1 - cx0
            m["cabine_x0"] = round(cx0, 3)
            m["cabine_x1"] = round(cx1, 3)
            m["teto_y"] = round(min(top), 3)
        if front_right:
            m["capo_y"] = top_med(0.78, 0.97, 0.4)
            m["traseira_y"] = top_med(0.03, 0.22, 0.4)
        else:
            m["capo_y"] = top_med(0.03, 0.22, 0.4)
            m["traseira_y"] = top_med(0.78, 0.97, 0.4)
            if "roda_esq" in m and "roda_dir" in m:
                m["roda_esq"], m["roda_dir"] = m["roda_dir"], m["roda_esq"]
                for r in (m["roda_esq"], m["roda_dir"]):
                    r["cx"] = round(1 - r["cx"], 3)
        # headlight shape + grille presence at the front end
        _fx0, _fx1 = X(0.82, 1.0)
        _farol = _blob(col, nx, ny, _fx0, _fx1, 0.32, 0.66, bright)
        if _farol:
            m["farol"] = _farol
            det["farol_forma"] = ("alongado" if _farol["w"] > _farol["h"] * 1.35
                                  else "redondo" if _farol["w"] < _farol["h"] * 1.2
                                  else "trapezoidal")
        _grade_cells = [col[y][x] for y in range(int(0.52 * ny), int(0.85 * ny))
                        for x in range(int(_fx0 * nx), int(_fx1 * nx)) if col[y][x]]
        det["grade_frac"] = round(frac(_grade_cells, dark), 3)
        det["grade_presente"] = bool(det["grade_frac"] > 0.18)
        pecas["carroceria"] = _piece_color(col, nx, ny, 0.15, 0.9, 0.42, 0.68, saturated, dom[0], bright=True)
        _tx0, _tx1 = X(0.3, 0.7)
        pecas["teto"] = _piece_color(col, nx, ny, _tx0, _tx1, 0.02, 0.22, saturated, pecas["carroceria"], bright=True)
        pecas["vidro"] = _piece_color(col, nx, ny, 0.28, 0.72, 0.16, 0.40,
                                      lambda c: luminance(c) < 110, [0.02, 0.05, 0.09])
        pecas["rodas"] = _piece_color(col, nx, ny, 0.0, 1.0, 0.72, 1.0, dark, dom[1])
        # rim color: light metal in the wheel band (silver vs black
        # wheels are a signature difference the builder now follows)
        pecas["aro"] = _piece_color(col, nx, ny, 0.0, 1.0, 0.66, 0.97,
                                    light_gray, pecas["rodas"])
        _hx0, _hx1 = X(0.85, 1.0)
        pecas["farol"] = _piece_color(col, nx, ny, _hx0, _hx1, 0.38, 0.62, bright, [0.9, 0.9, 0.9])
        _px0, _px1 = X(0.8, 1.0)
        pecas["parachoque"] = _piece_color(col, nx, ny, _px0, _px1, 0.68, 0.92, dark, dom[1])
        pecas["grade"] = _piece_color(col, nx, ny, _hx0, _hx1, 0.52, 0.85, dark, dom[1])
        _lx0, _lx1 = X(0.0, 0.15)
        pecas["lanterna"] = _piece_color(col, nx, ny, _lx0, _lx1, 0.38, 0.62,
                                         _red, [0.55, 0.02, 0.02])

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
        # rodada 10: clothing/hair extents so the builder follows
        # THIS outfit (dress hem, shorts hem, sleeve end, hair length)
        def _skin_frac(y0, y1, x0, x1):
            cells = [col[y][x] for y in range(int(y0 * ny), int(y1 * ny))
                     for x in range(int(x0 * nx), int(x1 * nx)) if col[y][x]]
            return frac(cells, is_skin)
        # leg skin starts below the hem (dress/shorts) or never (pants)
        hem = None
        for gy in range(int(0.42 * ny), int(0.88 * ny)):
            if _skin_frac(gy / ny, (gy + 4) / ny, 0.36, 0.64) > 0.45:
                hem = round(gy / ny, 3)
                break
        if hem:
            m["barra_frac"] = hem
        # arm skin starts below the sleeve end (short vs long sleeve)
        sleeve = None
        for gy in range(int(0.26 * ny), int(0.62 * ny)):
            sides = (_skin_frac(gy / ny, (gy + 4) / ny, 0.02, 0.24)
                     + _skin_frac(gy / ny, (gy + 4) / ny, 0.76, 0.98)) / 2
            if sides > 0.40:
                sleeve = round(gy / ny, 3)
                break
        if sleeve:
            m["manga_frac"] = sleeve
        # hair length: lowest dark mass beside the face
        hair_low = 0.10
        for gy in range(int(0.06 * ny), int(0.45 * ny)):
            cells = [col[gy][x] for x in list(range(int(0.08 * nx), int(0.30 * nx)))
                     + list(range(int(0.70 * nx), int(0.92 * nx))) if col[gy][x]]
            if cells and frac(cells, lambda c: luminance(c) < 95) > 0.35:
                hair_low = gy / ny
        m["cabelo_ate_frac"] = round(hair_low, 3)

    elif tipo == "animal":
        # head side (rodada 10): top mass at one end = head/neck;
        # normalize head to +X so a left-facing animal is not built
        # with the tail where the head is. Bird beak = saturated
        # blob sticking out at head height on the head side.
        def _dens(y0, y1, x0, x1):
            cells = [fg[y][x] for y in range(int(y0 * ny), int(y1 * ny))
                     for x in range(int(x0 * nx), int(x1 * nx))]
            return sum(cells) / max(1, len(cells))
        front_right = _dens(0.0, 0.38, 0.66, 1.0) >= _dens(0.0, 0.38, 0.0, 0.34)
        m["frente_direita"] = bool(front_right)
        def X(a, b):
            return (a, b) if front_right else (1 - b, 1 - a)
        _hx0, _hx1 = X(0.6, 1.0)
        head = _blob(col, nx, ny, _hx0, _hx1, 0.0, 0.55, lambda c: True)
        if head:
            if not front_right:
                head["cx"] = round(1 - head["cx"], 3)
            m["cabeca"] = head
        m["corpo_y"] = top_med(0.25, 0.6, 0.3)
        # leg length: belly bottom in the center columns (legs are
        # at the sides); body depth = belly bottom - back top
        belly = 0.62
        for gy in range(int(0.35 * ny), ny):
            row = fg[gy][int(0.38 * nx):int(0.62 * nx)]
            if sum(row) / max(1, len(row)) < 0.35:
                belly = gy / ny
                break
        m["barriga_y"] = round(belly, 3)
        m["perna_frac"] = round(max(0.05, 1.0 - belly), 3)
        # tail: top reach + density at the rear end
        _rx0, _rx1 = X(0.0, 0.20)
        m["rabo_topo_y"] = round(min(top[int(_rx0 * nx):int(_rx1 * nx)] or [0.5]), 3)
        det["rabo_frac"] = round(_dens(0.0, 0.55, _rx0, _rx1), 3)
        # ear mass above the head line (pointy ears / crest)
        _ex0, _ex1 = X(0.62, 0.95)
        det["orelha_frac"] = round(_dens(0.0, 0.22, _ex0, _ex1), 3)
        # saddle/blanket patch on the back (horse): saturated mass
        # in the back band contrasting with the coat
        _back = [col[y][x] for y in range(int(0.22 * ny), int(0.45 * ny))
                 for x in range(int(0.32 * nx), int(0.68 * nx)) if col[y][x]]
        det["sela_frac"] = round(frac(_back, saturated), 3)
        pecas["corpo"] = _piece_color(col, nx, ny, 0.15, 0.65, 0.3, 0.65,
                                      lambda c: True, dom[0])
        pecas["barriga"] = _piece_color(col, nx, ny, 0.2, 0.65, 0.6, 0.85, bright, dom[1])
        _cx0, _cx1 = X(0.65, 1.0)
        pecas["cabeca"] = _piece_color(col, nx, ny, _cx0, _cx1, 0.05, 0.5,
                                       lambda c: True, pecas["corpo"])
        _ox0, _ox1 = X(0.60, 0.95)
        pecas["orelha"] = _piece_color(col, nx, ny, _ox0, _ox1, 0.0, 0.30,
                                       lambda c: True, pecas["cabeca"])
        _fx0, _fx1 = X(0.78, 1.0)
        pecas["focinho"] = _piece_color(col, nx, ny, _fx0, _fx1, 0.25, 0.60,
                                        bright, pecas["barriga"])
        # beak / fin / mane accent: saturated color at the head end
        pecas["bico"] = _piece_color(col, nx, ny, _fx0, _fx1, 0.15, 0.55,
                                     saturated, dom[2])
        pecas["pata"] = _piece_color(col, nx, ny, 0.1, 0.9, 0.85, 1.0,
                                     bright, pecas["barriga"])
        pecas["rabo"] = _piece_color(col, nx, ny, _rx0, _rx1, 0.0, 0.6,
                                     lambda c: True, pecas["corpo"])
        # mane: dark mass along the neck crest (horse)
        _mx0, _mx1 = X(0.55, 0.85)
        pecas["crina"] = _piece_color(col, nx, ny, _mx0, _mx1, 0.0, 0.45,
                                      dark, pecas["corpo"])
        pecas["sela"] = _piece_color(col, nx, ny, 0.32, 0.68, 0.22, 0.48,
                                     saturated, dom[2])

    elif tipo == "robo":
        # rodada 10: head/torso/leg proportions + antenna + eyes,
        # so a tall-thin robot and a short-wide one build differently
        # head end: first width jump below the top (shoulders)
        # head ends at the neck narrowing below the head mass
        # (antenna is a narrow spike above it, arms widen below)
        _peak = max(width_row[int(0.05 * ny):int(0.32 * ny)] or [0.4])
        _band = [(width_row[gy], gy) for gy in range(int(0.16 * ny), int(0.55 * ny))]
        _min_w, _min_gy = min(_band) if _band else (0.4, int(0.3 * ny))
        head_end = _min_gy / ny if _min_w < _peak * 0.88 else 0.30
        m["cabeca_frac"] = round(head_end, 3)
        m["cabeca_largura_frac"] = round(_peak, 3)
        m["ombro_largura_frac"] = round(
            max(width_row[int(head_end * ny):int((head_end + 0.18) * ny)] or [0.7]), 3)
        # leg split: center column empties below the torso
        split = 0.72
        for gy in range(int(0.45 * ny), int(0.92 * ny)):
            if not fg[gy][nx // 2]:
                split = gy / ny
                break
        m["perna_inicio_frac"] = round(split, 3)
        # antenna: narrow center mass above the head shoulders line
        cells = [fg[y][x] for y in range(0, int(0.14 * ny))
                 for x in range(int(0.42 * nx), int(0.58 * nx))]
        side = [fg[y][x] for y in range(0, int(0.14 * ny))
                for x in list(range(0, int(0.30 * nx))) + list(range(int(0.70 * nx), nx))]
        det["antena"] = bool(cells and sum(cells) / len(cells) > 0.18
                             and side and sum(side) / len(side) < 0.10)
        # eyes: bright/saturated blobs in the head band; a wide dark
        # band with bright slits = visor
        _eyes = _blob(col, nx, ny, 0.15, 0.85, 0.08, max(0.16, head_end),
                      lambda c: luminance(c) > 150 or _sat(c) > 110)
        if _eyes:
            m["olhos"] = _eyes
        _head_cells = [col[y][x] for y in range(int(0.08 * ny), int(max(0.16, head_end) * ny))
                       for x in range(int(0.15 * nx), int(0.85 * nx)) if col[y][x]]
        det["visor_frac"] = round(frac(_head_cells, dark), 3)
        det["olho_forma"] = ("visor" if det["visor_frac"] > 0.24
                             else "redondo")
        pecas["cabeca"] = _piece_color(col, nx, ny, 0.2, 0.8, 0.05, max(0.12, head_end),
                                       lambda c: True, dom[0])
        pecas["torso"] = _piece_color(col, nx, ny, 0.25, 0.75,
                                      head_end, min(0.85, split + 0.08),
                                      saturated, dom[0])
        pecas["braco"] = _piece_color(col, nx, ny, 0.0, 0.22,
                                      head_end, 0.80, lambda c: True, dom[1])
        pecas["perna"] = _piece_color(col, nx, ny, 0.25, 0.75, split, 1.0,
                                      lambda c: True, dom[1])
        pecas["olho"] = _piece_color(col, nx, ny, 0.15, 0.85, 0.08,
                                     max(0.16, head_end),
                                     lambda c: luminance(c) > 130 or _sat(c) > 100,
                                     dom[2])
        pecas["antena_ponta"] = _piece_color(col, nx, ny, 0.38, 0.62, 0.0, 0.16,
                                             saturated, dom[2])

    # silhouette profile (10 width bands) + pattern + subtype:
    # builders scale/paint from these instead of fixed proportions
    m["perfil_largura"]=[round(statistics.median(width_row[int(i*ny/10):int((i+1)*ny/10)] or [0]),3) for i in range(10)]
    m["preenchimento"]=round(sum(sum(r) for r in fg)/(nx*ny),3)
    if tipo=="animal":
        # coat pattern from the body band only (rodada 10): the whole
        # frame rows (back/belly/legs) fake horizontal stripes on a
        # solid dog; inside the flank, tiger stripes are vertical
        # bands and a cream belly reads as two-tone
        _sub=[row[int(0.08*nx):int(0.80*nx)] for row in col[int(0.16*ny):int(0.74*ny)]]
        _pad,_pad_cor,_pad_int=_pattern(_sub,len(_sub[0]),len(_sub))
        if _pad=="listras_h": _pad="dois_tons"
        # thin dark stripes (tiger) vanish in column medians; count
        # dark-fraction column transitions inside the flank instead
        _cd=[]
        for _x in range(len(_sub[0])):
            _cells=[_sub[_y][_x] for _y in range(len(_sub)) if _sub[_y][_x]]
            _cd.append(frac(_cells,lambda c:luminance(c)<95) if _cells else 0.0)
        _trans=sum(1 for u,v in zip(_cd,_cd[1:]) if (u>0.30)!=(v>0.30))
        det["listras_corpo"]=_trans
        if _trans>=6 and _pad in ("manchas","liso","dois_tons"):
            _pad="listras_v"; _pad_int=0.85
            _dark=[c for _row in _sub for c in _row if c and luminance(c)<95]
            if _dark:
                _b=Counter((r//32,g//32,b//32) for r,g,b in _dark).most_common(1)[0][0]
                _pad_cor=tuple(c*32+16 for c in _b)
    else:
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
        pecas["carroceria"]=_piece_color(col,nx,ny,0.05,0.95,0.35,0.75,saturated,dom[0],bright=True)
        if tipo=="trem":
            # white wagon + red stripe: the saturated sample picks
            # the stripe and the whole wagon builds red (rodada 13).
            # When bright low-sat paint covers much of the flank it
            # IS the body; the stripe is sampled separately as faixa.
            _fl=[col[y][x] for y in range(int(0.30*ny),int(0.82*ny))
                 for x in range(int(0.05*nx),int(0.95*nx)) if col[y][x]]
            _bright=[c for c in _fl if luminance(c)>150 and _sat(c)<95]
            if _fl and len(_bright)/len(_fl)>0.32:
                pecas["carroceria"]=_piece_color(
                    col,nx,ny,0.05,0.95,0.30,0.82,
                    lambda c: luminance(c)>150 and _sat(c)<95,dom[0])
        pecas["vidro"]=_piece_color(col,nx,ny,0.05,0.95,0.14,0.46,
                                    lambda c: luminance(c)<110,[0.02,0.05,0.09])
        pecas["rodas"]=_piece_color(col,nx,ny,0.0,1.0,0.72,1.0,dark,dom[1])
        pecas["farol"]=_piece_color(col,nx,ny,0.8,1.0,0.4,0.75,bright,[0.9,0.9,0.9])
        # stripe = saturated band above/below the windows (trem/bus
        # faixa was falling back to lilac EXTRA, rodada 11)
        pecas["faixa"]=_piece_color(col,nx,ny,0.05,0.95,0.04,0.34,saturated,dom[1],bright=True)
        if tipo=="caminhao":
            # cab = saturated side, cargo box = bright opposite side
            # (white box + red cab was building a lilac cab, rodada 11)
            _sat_x=[x/nx for y in range(int(0.25*ny),int(0.8*ny))
                    for x in range(nx) if col[y][x] and saturated(col[y][x])]
            _cab_right=bool(_sat_x) and statistics.median(_sat_x)>0.5
            _bx=(0.02,0.55) if _cab_right else (0.45,0.98)
            _cx=(0.55,0.98) if _cab_right else (0.02,0.45)
            pecas["bau"]=_piece_color(col,nx,ny,_bx[0],_bx[1],0.08,0.72,
                                      lambda c: luminance(c)>120,dom[0],bright=True)
            pecas["cabine"]=_piece_color(col,nx,ny,_cx[0],_cx[1],0.25,0.8,
                                         saturated,pecas["carroceria"],bright=True)
    elif tipo=="helicoptero":
        pecas["cabine"]=_piece_color(col,nx,ny,0.25,0.75,0.3,0.7,saturated,dom[0])
        pecas["vidro"]=_piece_color(col,nx,ny,0.55,0.9,0.3,0.65,
                                    lambda c: luminance(c)<110,[0.02,0.05,0.09])
    elif tipo=="foguete":
        pecas["corpo"]=_piece_color(col,nx,ny,0.3,0.7,0.25,0.7,bright,dom[0])
        pecas["aleta"]=_piece_color(col,nx,ny,0.0,1.0,0.62,0.92,saturated,dom[1])
        pecas["janela"]=_piece_color(col,nx,ny,0.35,0.65,0.3,0.55,saturated,dom[2])
    elif tipo=="sofa":
        # tecido from the back band, almofada from the seat band
        # (rodada 14: one mixed sample made a medium-blue sofa build
        # light cyan -- the light seat cushions won the bucket)
        pecas["tecido"]=_piece_color(col,nx,ny,0.1,0.9,0.12,0.52,saturated,dom[0])
        pecas["almofada"]=_piece_color(col,nx,ny,0.2,0.8,0.52,0.85,saturated,pecas["tecido"])
    elif tipo=="tenis":
        # upper from the collar/tongue band, accent from the side
        # panel: sampling the whole flank made a blue/yellow/white
        # shoe build all-yellow (rodada 11)
        pecas["cabedal"]=_piece_color(col,nx,ny,0.05,0.8,0.10,0.48,saturated,dom[0],bright=True)
        pecas["sola"]=_piece_color(col,nx,ny,0.05,0.95,0.86,1.0,bright,[0.9,0.9,0.9])
        pecas["detalhe_tenis"]=_piece_color(col,nx,ny,0.1,0.9,0.45,0.85,saturated,dom[2],bright=True)
        if sum((a-b)**2 for a,b in zip(pecas["cabedal"],pecas["detalhe_tenis"]))<0.04:
            pecas["detalhe_tenis"]=dom[2]
    # per-piece colors for the remaining categories (rodada 11): the
    # dominant color alone mislabels pieces (blue stripe -> whole
    # plane, lilac basket -> bike frame, grey region -> tree trunk)
    elif tipo=="aviao":
        pecas["fuselagem"]=_piece_color(col,nx,ny,0.2,0.9,0.3,0.7,bright,dom[1],bright=True)
        pecas["faixa"]=_piece_color(col,nx,ny,0.15,0.9,0.35,0.8,saturated,dom[0],bright=True)
        pecas["cauda"]=_piece_color(col,nx,ny,0.0,1.0,0.0,0.35,saturated,pecas["faixa"],bright=True)
        pecas["asa"]=_piece_color(col,nx,ny,0.1,0.9,0.55,0.95,
                                  lambda c: luminance(c)>110,pecas["fuselagem"],bright=True)
    elif tipo=="barco":
        pecas["casco"]=_piece_color(col,nx,ny,0.05,0.95,0.62,1.0,
                                    lambda c: luminance(c)>90,dom[1],bright=True)
        pecas["vela"]=_piece_color(col,nx,ny,0.25,0.85,0.05,0.6,bright,[0.9,0.9,0.9],bright=True)
        pecas["cabine"]=_piece_color(col,nx,ny,0.05,0.6,0.35,0.7,saturated,dom[0],bright=True)
        pecas["mastro"]=_piece_color(col,nx,ny,0.35,0.7,0.0,0.6,dark,dom[2])
    elif tipo=="bicicleta":
        pecas["quadro"]=_piece_color(col,nx,ny,0.2,0.85,0.25,0.75,
                                     lambda c: _sat(c)>36 and max(c)>70,dom[0],bright=True)
        pecas["selim"]=_piece_color(col,nx,ny,0.1,0.6,0.05,0.4,dark,dom[1])
        pecas["cesta"]=_piece_color(col,nx,ny,0.55,1.0,0.1,0.55,light_gray,dom[2],bright=True)
    elif tipo=="dinossauro":
        pecas["corpo"]=_piece_color(col,nx,ny,0.15,0.85,0.25,0.7,saturated,dom[0],bright=True)
        pecas["barriga"]=_piece_color(col,nx,ny,0.3,0.7,0.5,0.78,
                                      lambda c: luminance(c)>110 and _sat(c)>22,dom[1],bright=True)
        pecas["placa"]=_piece_color(col,nx,ny,0.1,0.9,0.0,0.35,saturated,dom[2],bright=True)
    elif tipo=="arvore":
        pecas["copa"]=_piece_color(col,nx,ny,0.05,0.95,0.0,0.6,saturated,dom[0],bright=True)
        pecas["tronco"]=_piece_color(col,nx,ny,0.38,0.62,0.5,1.0,dark,dom[1])
        pecas["fruta"]=_piece_color(col,nx,ny,0.05,0.95,0.05,0.6,bright,dom[2],bright=True)
    elif tipo=="guitarra":
        pecas["corpo"]=_piece_color(col,nx,ny,0.15,0.85,0.5,1.0,saturated,dom[1],bright=True)
        pecas["braco"]=_piece_color(col,nx,ny,0.35,0.65,0.0,0.45,saturated,pecas["corpo"],bright=True)
        pecas["escala"]=_piece_color(col,nx,ny,0.4,0.6,0.0,0.6,dark,dom[0])
        # boca do violao (dark round hole, body centre) vs captadores
        # da eletrica (dark bars low on a solid body) -- rodada 14
        def _dark_frac(x0,x1,y0,y1):
            cells=[col[y][x] for y in range(int(y0*ny),int(y1*ny))
                   for x in range(int(x0*nx),int(x1*nx)) if col[y][x]]
            return round(frac(cells,dark),3) if cells else 0.0
        det["boca_frac"]=_dark_frac(0.40,0.60,0.46,0.68)
        det["captador_frac"]=_dark_frac(0.35,0.65,0.62,0.86)
        _bc=[col[y][x] for y in range(int(0.50*ny),ny)
             for x in range(int(0.15*nx),int(0.85*nx)) if col[y][x]]
        det["corpo_madeira_frac"]=round(frac(
            _bc, lambda c: c[0]>70 and c[0]>c[1]>c[2]
            and 0.25 < c[1]/max(c[0],1) < 0.80),3) if _bc else 0.0
    elif tipo=="cadeira":
        pecas["encosto"]=_piece_color(col,nx,ny,0.15,0.85,0.0,0.45,saturated,dom[0])
        pecas["assento"]=_piece_color(col,nx,ny,0.1,0.9,0.4,0.7,saturated,pecas["encosto"])
        pecas["pernas"]=_piece_color(col,nx,ny,0.05,0.95,0.65,1.0,dark,dom[1])
    elif tipo=="casa":
        pecas["telhado"]=_piece_color(col,nx,ny,0.05,0.95,0.0,0.4,saturated,dom[1],bright=True)
        # parede: warm light paint across both walls (rodada 14: the
        # old left-strip bright-weighted sample picked the grey
        # shadow side and a cream house built grey). Warm = r>b;
        # grey shadow/trim has r~b. Fall back to light neutral.
        _warm=lambda c: luminance(c)>115 and c[0]-c[2]>14 and _sat(c)<140
        pecas["parede"]=_piece_color(col,nx,ny,0.05,0.95,0.42,0.88,_warm,dom[0])
        if pecas["parede"]==dom[0]:
            pecas["parede"]=_piece_color(
                col,nx,ny,0.05,0.95,0.42,0.88,
                lambda c: luminance(c)>125 and _sat(c)<110,dom[0])
        # porta: a white/cream door in a saturated frame sampled as
        # the frame colour (red door, rodada 11). Bright low-sat
        # mass in the centre strip = the door leaf itself.
        _dc=[col[y][x] for y in range(int(0.50*ny),int(0.82*ny))
             for x in range(int(0.44*nx),int(0.56*nx)) if col[y][x]]
        _dl=[c for c in _dc if luminance(c)>165 and _sat(c)<80]
        _ds=[c for c in _dc if _sat(c)>70 and max(c)>80]
        if _dc and len(_dl)/len(_dc)>0.20 and len(_dl)>len(_ds)*0.8:
            pecas["porta"]=_piece_color(
                col,nx,ny,0.44,0.56,0.50,0.82,
                lambda c: luminance(c)>165 and _sat(c)<80,dom[2])
        else:
            pecas["porta"]=_piece_color(col,nx,ny,0.35,0.65,0.45,0.95,saturated,dom[2],bright=True)
    elif tipo=="objeto":
        pecas["corpo"]=_piece_color(col,nx,ny,0.1,0.9,0.3,0.85,saturated,dom[1],bright=True)
        pecas["topo_peca"]=_piece_color(col,nx,ny,0.2,0.8,0.0,0.35,bright,dom[0],bright=True)
        pecas["base_peca"]=_piece_color(col,nx,ny,0.15,0.85,0.8,1.0,light_gray,dom[2],bright=True)
    # ---- rodada 14: per-piece colors for the new categories ----
    elif tipo=="drone":
        pecas["corpo"]=_piece_color(col,nx,ny,0.32,0.68,0.30,0.68,
                                    lambda c: luminance(c)>90,dom[0],bright=True)
        pecas["rotor"]=_piece_color(col,nx,ny,0.0,1.0,0.0,0.42,dark,dom[1])
        pecas["acento"]=_piece_color(col,nx,ny,0.25,0.75,0.25,0.70,saturated,dom[2],bright=True)
        pecas["camera"]=_piece_color(col,nx,ny,0.38,0.62,0.62,1.0,dark,dom[1])
    elif tipo=="navio":
        pecas["casco"]=_piece_color(col,nx,ny,0.05,0.95,0.68,1.0,
                                    lambda c: luminance(c)>45,dom[0],bright=True)
        pecas["superestrutura"]=_piece_color(col,nx,ny,0.05,0.95,0.08,0.62,bright,dom[1],bright=True)
        pecas["conteiner"]=_piece_color(col,nx,ny,0.08,0.80,0.30,0.66,saturated,dom[2],bright=True)
        pecas["chamine"]=_piece_color(col,nx,ny,0.55,0.98,0.0,0.42,saturated,pecas["conteiner"],bright=True)
        pecas["faixa"]=_piece_color(col,nx,ny,0.05,0.95,0.58,0.74,saturated,pecas["chamine"],bright=True)
        _cc=[col[y][x] for y in range(int(0.30*ny),int(0.66*ny))
             for x in range(int(0.08*nx),int(0.80*nx)) if col[y][x]]
        # rodada 18: luz ruim derruba o maximo absoluto e o
        # conteiner colorido lia 0.007; saturacao relativa mantem
        det["conteiner_frac"]=round(frac(
            _cc, lambda c: max(c)>35
            and (max(c)-min(c))/max(c) > 0.35),3) if _cc else 0.0
    elif tipo=="mesa":
        pecas["tampo"]=_piece_color(col,nx,ny,0.05,0.95,0.08,0.45,
                                    lambda c: luminance(c)>55,dom[0],bright=True)
        pecas["pernas"]=_piece_color(col,nx,ny,0.05,0.95,0.50,1.0,
                                     lambda c: luminance(c)>35,pecas["tampo"])
        # objeto sobre o tampo (livro): amostra SO a faixa acima do
        # tampo; a regiao antiga (0-0.30) incluia a madeira saturada
        # do tampo e o acento saia igual ao tampo -> livro sumia
        # (rodada 15/16). Sem objeto, a faixa e o proprio tampo e o
        # acento continua ~= tampo (builder nao poe livro).
        pecas["acento"]=_piece_color(col,nx,ny,0.15,0.85,0.0,0.16,saturated,dom[2],bright=True)
        _top=[col[y][x] for y in range(int(0.16*ny))
              for x in range(int(0.15*nx),int(0.85*nx)) if col[y][x]]
        det["objeto_topo_frac"]=round(frac(_top,saturated),3) if _top else 0.0
    elif tipo=="luminaria":
        pecas["cupula"]=_piece_color(col,nx,ny,0.08,0.92,0.0,0.48,
                                     lambda c: luminance(c)>90,dom[0],bright=True)
        pecas["haste"]=_piece_color(col,nx,ny,0.38,0.62,0.45,1.0,dark,dom[1])
        pecas["base"]=_piece_color(col,nx,ny,0.20,0.80,0.85,1.0,
                                   lambda c: luminance(c)>35,pecas["haste"])
        pecas["bulbo"]=_piece_color(col,nx,ny,0.35,0.65,0.38,0.62,bright,[0.95,0.85,0.55],bright=True)
    elif tipo=="predio":
        pecas["parede"]=_piece_color(col,nx,ny,0.08,0.92,0.08,0.92,
                                     lambda c: luminance(c)>95 and _sat(c)<120,dom[0])
        pecas["janela"]=_piece_color(col,nx,ny,0.08,0.92,0.08,0.88,
                                     lambda c: luminance(c)<115,dom[1])
        pecas["porta"]=_piece_color(col,nx,ny,0.38,0.62,0.78,1.0,dark,dom[2])
        pecas["telhado"]=_piece_color(col,nx,ny,0.05,0.95,0.0,0.14,
                                      lambda c: luminance(c)>45,pecas["parede"])
        pecas["janela_acesa"]=_piece_color(col,nx,ny,0.08,0.92,0.08,0.88,
                                           lambda c: luminance(c)>175 and c[0]>c[2]+40,
                                           pecas["janela"],bright=True)
    elif tipo=="controle":
        pecas["corpo"]=_piece_color(col,nx,ny,0.08,0.92,0.10,0.85,
                                    lambda c: luminance(c)>30,dom[0])
        pecas["botao"]=_piece_color(col,nx,ny,0.62,0.98,0.15,0.65,saturated,dom[2],bright=True)
        pecas["analogico"]=_piece_color(col,nx,ny,0.10,0.70,0.30,0.80,dark,dom[1])
        pecas["acento"]=_piece_color(col,nx,ny,0.35,0.65,0.08,0.40,light_gray,pecas["botao"],bright=True)
    elif tipo=="celular":
        pecas["tela"]=_piece_color(col,nx,ny,0.18,0.82,0.10,0.88,
                                   lambda c: _sat(c)>45 or luminance(c)<110,dom[0],bright=True)
        pecas["moldura"]=_piece_color(col,nx,ny,0.0,1.0,0.0,1.0,dark,dom[1])
        pecas["camera"]=_piece_color(col,nx,ny,0.30,0.70,0.0,0.22,dark,pecas["moldura"])
        pecas["acento"]=_piece_color(col,nx,ny,0.25,0.75,0.82,1.0,light_gray,dom[2],bright=True)
    # ---- rodada 19: per-piece colors for the new categories ----
    elif tipo=="tv":
        pecas["tela"]=_piece_color(col,nx,ny,0.08,0.92,0.05,0.72,
                                   lambda c: _sat(c)>35 or luminance(c)<110,
                                   dom[0],bright=True)
        pecas["moldura"]=_piece_color(col,nx,ny,0.0,1.0,0.0,0.80,dark,dom[1])
        pecas["base"]=_piece_color(col,nx,ny,0.15,0.85,0.78,1.0,dark,
                                   pecas["moldura"])
        pecas["acento"]=_piece_color(col,nx,ny,0.15,0.85,0.10,0.65,saturated,
                                     pecas["tela"],bright=True)
    elif tipo=="notebook":
        pecas["tela"]=_piece_color(col,nx,ny,0.15,0.85,0.05,0.68,
                                   lambda c: _sat(c)>35 or luminance(c)<110,
                                   dom[0],bright=True)
        pecas["corpo"]=_piece_color(col,nx,ny,0.05,0.95,0.68,1.0,
                                    lambda c: luminance(c)>95,dom[1],bright=True)
        pecas["teclas"]=_piece_color(col,nx,ny,0.12,0.88,0.68,0.92,dark,dom[2])
        pecas["acento"]=_piece_color(col,nx,ny,0.15,0.85,0.10,0.60,saturated,
                                     pecas["tela"],bright=True)
    elif tipo=="fone":
        pecas["concha"]=_piece_color(col,nx,ny,0.0,1.0,0.45,1.0,saturated,
                                     dom[0],bright=True)
        pecas["arco"]=_piece_color(col,nx,ny,0.05,0.95,0.0,0.45,dark,dom[1])
        pecas["almofada"]=_piece_color(col,nx,ny,0.08,0.92,0.55,0.95,dark,
                                       pecas["arco"])
        pecas["acento"]=_piece_color(col,nx,ny,0.0,1.0,0.35,0.85,saturated,
                                     pecas["concha"],bright=True)
    elif tipo=="geladeira":
        pecas["corpo"]=_piece_color(col,nx,ny,0.05,0.95,0.03,0.97,bright,
                                    dom[0],bright=True)
        pecas["puxador"]=_piece_color(col,nx,ny,0.55,1.0,0.10,0.75,
                                      lambda c: luminance(c)<150 and _sat(c)<70,
                                      dom[1])
        pecas["display"]=_piece_color(col,nx,ny,0.05,0.70,0.03,0.35,saturated,
                                      dom[2],bright=True)
        pecas["acento"]=_piece_color(col,nx,ny,0.05,0.75,0.10,0.55,saturated,
                                     pecas["display"],bright=True)
    elif tipo=="teclado":
        pecas["corpo"]=_piece_color(col,nx,ny,0.03,0.97,0.0,0.45,dark,dom[0])
        pecas["teclas"]=_piece_color(col,nx,ny,0.03,0.97,0.25,0.70,bright,
                                     [0.92,0.91,0.88],bright=True)
        pecas["acento"]=_piece_color(col,nx,ny,0.05,0.95,0.0,0.40,saturated,
                                     dom[2],bright=True)
        pecas["pe"]=_piece_color(col,nx,ny,0.05,0.95,0.60,1.0,dark,
                                 pecas["corpo"])
    elif tipo=="planta":
        _verde=lambda c: c[1]>c[0]+18 and c[1]>c[2]+18
        pecas["folha"]=_piece_color(col,nx,ny,0.0,1.0,0.0,0.75,_verde,
                                    [0.04,0.30,0.07],bright=True)
        pecas["vaso"]=_piece_color(col,nx,ny,0.15,0.85,0.62,1.0,
                                   lambda c: luminance(c)>40 and not _verde(c),
                                   dom[1],bright=True)
        pecas["flor"]=_piece_color(col,nx,ny,0.0,1.0,0.0,0.70,
                                   lambda c: saturated(c) and not _verde(c),
                                   dom[2],bright=True)
        # flores ficam na folhagem (topo); a faixa antiga (0-0.70)
        # incluia o vaso de terracota saturado e toda planta virava flor
        _top=[col[y][x] for y in range(int(0.45*ny)) for x in range(nx)
              if col[y][x]]
        det["flor_frac"]=round(frac(
            _top,lambda c: saturated(c) and not _verde(c)),3) if _top else 0.0
    elif tipo=="hamburguer":
        pecas["pao"]=_piece_color(col,nx,ny,0.10,0.90,0.0,0.45,
                                  lambda c: c[0]>140 and c[0]>c[1]>c[2],
                                  [0.72,0.38,0.12],bright=True)
        pecas["alface"]=_piece_color(col,nx,ny,0.03,0.97,0.35,0.72,
                                     lambda c: c[1]>c[0]+15 and c[1]>c[2]+15,
                                     [0.10,0.45,0.08],bright=True)
        pecas["queijo"]=_piece_color(col,nx,ny,0.03,0.97,0.40,0.78,
                                     lambda c: c[0]>170 and c[1]>110 and c[2]<110,
                                     [0.90,0.45,0.03],bright=True)
        pecas["carne"]=_piece_color(col,nx,ny,0.05,0.95,0.55,0.95,
                                    lambda c: luminance(c)<115 and c[0]>c[2]+25,
                                    [0.20,0.08,0.03])
        pecas["tomate"]=_piece_color(col,nx,ny,0.05,0.95,0.45,0.80,
                                     lambda c: c[0]>150 and c[0]>c[1]+70,
                                     [0.65,0.05,0.03],bright=True)
    elif tipo=="castelo":
        pecas["parede"]=_piece_color(col,nx,ny,0.05,0.95,0.25,0.98,
                                     lambda c: luminance(c)>95 and _sat(c)<110,
                                     dom[0])
        pecas["telhado"]=_piece_color(col,nx,ny,0.0,1.0,0.0,0.45,saturated,
                                      dom[2],bright=True)
        pecas["porta"]=_piece_color(col,nx,ny,0.35,0.65,0.62,1.0,
                                    lambda c: luminance(c)<140 and c[0]>c[2]+20,
                                    dom[1])
        pecas["janela"]=_piece_color(col,nx,ny,0.05,0.95,0.20,0.85,dark,dom[1])
        pecas["bandeira"]=_piece_color(col,nx,ny,0.44,0.72,0.0,0.24,saturated,
                                       pecas["telhado"],bright=True)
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

    # outfit colors by dominant bucket of matching pixels (rodada
    # 10): plain band medians mix cap+glasses into skin, straps+
    # print into shirt, jeans into shoes
    def _bucket(samples, pred, fallback):
        s = [c for c in samples if pred(c)]
        if len(s) < 20:
            return fallback
        _b = Counter((r // 32, g // 32, b // 32) for r, g, b in s).most_common(1)[0][0]
        return lin([c * 32 + 16 for c in _b])
    hair = _bucket(img.samples(0.00, 0.10, 0.30, 0.70),
                   lambda c: not is_skin(c) and luminance(c) < 170,
                   img.band_color(0.00, 0.07, 0.38, 0.62, [0.01, 0.01, 0.01]))
    skin = _bucket(img.samples(0.06, 0.22, 0.35, 0.65), is_skin,
                   img.band_color(0.08, 0.15, 0.42, 0.58, [0.45, 0.26, 0.16]))
    shirt = _bucket(img.samples(0.24, 0.45, 0.38, 0.62),
                    lambda c: not is_skin(c),
                    img.band_color(0.24, 0.45, 0.38, 0.62, [0.02, 0.02, 0.02]))
    jeans = _bucket(img.samples(0.56, 0.80, 0.38, 0.62),
                    lambda c: not is_skin(c),
                    img.band_color(0.56, 0.80, 0.38, 0.62, [0.04, 0.10, 0.28]))
    shoe = _bucket(img.samples(0.92, 1.00, 0.30, 0.70),
                   lambda c: not is_skin(c),
                   img.band_color(0.93, 1.00, 0.30, 0.70, [0.85, 0.85, 0.85]))

    # --- accessory heuristics (conservative) ---
    # hat: top band much wider than the face band, or top color very
    # different from hair zone sides
    top_width = img.band_fill(0.0, 0.05)
    face_width = img.band_fill(0.08, 0.16)
    hat_color = img.band_color(0.0, 0.05, 0.3, 0.7, hair)
    hat = tipo == "humano" and top_width > face_width * 1.35 and top_width > 0.45
    if tipo == "humano" and not hat:
        _top_c = img.samples(0.0, 0.07, 0.30, 0.70)
        _face_s = img.samples(0.10, 0.20, 0.38, 0.62)
        hat = bool(top_width > 0.28 and len(_top_c) >= 20
                   and frac(_top_c, lambda c: max(c) - min(c) > 85) > 0.55
                   and frac(_face_s, is_skin) > 0.30)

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

    # sleeve / sole / glasses colors (rodada 10): pieces follow the
    # photo instead of the print color or a fixed white sole
    sleeve_color = img.band_color(0.34, 0.55, 0.02, 0.20, shirt)
    sole_color = img.band_color(0.965, 1.0, 0.30, 0.70, [0.9, 0.9, 0.88])
    glasses_color = img.band_color(0.095, 0.135, 0.30, 0.70, [0.01, 0.01, 0.01])

    colors = {
        "tipo": tipo, "confianca": confianca,
        # vestido/mochila were detected but never emitted (rodada 10
        # bug: the human builder never saw the flags)
        "vestido": bool(vestido), "vestido_cor": vestido_cor,
        "mochila": bool(mochila), "mochila_cor": mochila_cor,
        "sleeve_color": sleeve_color, "sole_color": sole_color,
        "glasses_color": glasses_color,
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
