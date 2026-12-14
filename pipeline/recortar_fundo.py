#!/usr/bin/env python3
"""Fast background removal for the 3D model bot.

Replaces `rembg` + isnet-general-use in a subprocess (~11s: heavy
imports, 171MB model, 1024px inference) with a direct onnxruntime
call to the light u2netp model (4.4MB, 320px, ~0.4s inference).
The mask only feeds silhouette/color analysis and the shirt-print
decal, where u2netp quality is plenty; if its mask looks implausible
(almost empty or almost everything), fall back to isnet-general-use
directly (same preprocessing rembg uses).

Usage: recortar_fundo.py <input> <output.png>
Run with ~/workspace/tools/venv3d/bin/python (onnxruntime + PIL).
"""
import os
import sys

import numpy as np
import onnxruntime as ort
from PIL import Image

MODELS = os.path.expanduser("~/.rembg/models")
# Modo leve (SOL_LIGHT_MODE=1): SO o MCP no Render free (512MB)
LIGHT = os.environ.get("SOL_LIGHT_MODE") == "1"
MAX_SIZE = 640 if LIGHT else 1024

_sessions = {}


def _session(model):
    """Cache ONNX sessions in-process (rodada 12): creating one costs
    ~0.4s (u2netp) to ~1.6s (isnet, 171MB) and _mask used to pay it
    on every call -- zoom/inset second passes and the difficult-case
    second isnet run each reloaded the model for identical results."""
    if model not in _sessions:
        path = os.path.join(MODELS, model, f"{model}.onnx")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = os.cpu_count() or 4
        opts.inter_op_num_threads = 1
        _sessions[model] = ort.InferenceSession(
            path, sess_options=opts, providers=["CPUExecutionProvider"])
    return _sessions[model]


def _mask(img, model, size, mean, std):
    sess = _session(model)
    im = img.resize((size, size), Image.Resampling.LANCZOS)
    pixels = np.asarray(im)
    levels = np.arange(256, dtype=np.float64) / max(pixels.max(), 1e-6)
    tensor = np.empty((1, 3, size, size), dtype=np.float32)
    for c in range(3):
        lookup = ((levels - mean[c]) / std[c]).astype(np.float32)
        tensor[0, c] = lookup[pixels[:, :, c]]
    pred = sess.run(None, {sess.get_inputs()[0].name: tensor})[0][:, 0]
    pred = np.squeeze(pred)
    ma, mi = pred.max(), pred.min()
    pred = (pred - mi) / max(ma - mi, 1e-6)
    mask = Image.fromarray((pred.clip(0, 1) * 255).astype("uint8"), "L")
    return mask.resize(img.size, Image.Resampling.LANCZOS)


def _bbox(mask):
    a = np.asarray(mask) > 128
    ys, xs = np.where(a)
    if len(xs) < 20:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def _rescue_thin_lines(img, mask):
    """u2netp erases thin structures (helicopter rotor, antenna,
    pantograph wire, wing edges). Rescue long thin dark horizontal
    runs in the original that sit above/around the subject but
    outside the mask, plus faint wide alpha bands (pale wings).
    Conservative: thin, long, near the subject, little total area —
    clutter rectangles are thick and do not qualify."""
    a = np.asarray(mask).astype(np.int16)
    px = np.asarray(img).astype(np.float32)
    lum = 0.2126 * px[:, :, 0] + 0.7152 * px[:, :, 1] + 0.0722 * px[:, :, 2]
    h, w = a.shape
    bb = _bbox(mask)
    if not bb:
        return mask
    bx0, by0, bx1, by1 = bb
    dark = lum < 85
    rescued = np.zeros_like(dark)
    for y in range(h):
        row = dark[y]
        # longest dark run in this row
        best, cur, start = (0, 0, 0), 0, 0
        for x in range(w + 1):
            if x < w and row[x]:
                if cur == 0:
                    start = x
                cur += 1
            else:
                if cur > best[0]:
                    best = (cur, start, x)
                cur = 0
        length, x0, x1 = best
        # rodada 9: a small subject's rotor is short in frame terms
        # (250px of 720) but spans the subject box; judge the run
        # against the subject width too, with a stricter thinness
        # test below for those shorter runs
        small_subject = length < 0.38 * w
        if small_subject and not (length > 0.85 * (bx1 - bx0)
                                  and length > 0.10 * w):
            continue
        if y > by0 + 0.5 * (by1 - by0) or y < by0 - 0.30 * (by1 - by0):
            continue  # rotor/wing/antenna live near the subject top
        overlap = min(x1, bx1) - max(x0, bx0)
        if overlap < 0.35 * length:
            continue  # window/frame edges beside the subject (rodada 9)
        # thin: rows a few px away are not equally dark over the run
        thick = 0
        for dy in (-9, 9):
            yy = y + dy
            if 0 <= yy < h and dark[yy, x0:x1].mean() > 0.6:
                thick += 1
        if thick == 2:
            continue
        if small_subject:
            # clutter rectangles are thick: a real rotor/wing line
            # is gone a few px above and below
            near = [dark[yy, x0:x1].mean() for yy in (y - 7, y + 7)
                    if 0 <= yy < h]
            if near and max(near) > 0.35:
                continue
        # mostly outside the current mask (else already captured)
        if (a[y, x0:x1] > 128).mean() > 0.55:
            continue
        rescued[max(0, y - 2):y + 3, x0:x1] &= True
        rescued[max(0, y - 2):y + 3, x0:x1] |= dark[max(0, y - 2):y + 3, x0:x1]
    if 0 < rescued.mean() < 0.03:
        a[rescued] = 255
        print(f"thin-line rescue: {rescued.mean():.3%} of frame")
    # faint wide band (pale wing the model only half-sees): alpha
    # span much wider than the solid span, subject itself narrow
    if (bx1 - bx0) < 0.62 * w:
        faint_rows = []
        for y in range(h):
            xs_f = np.where(a[y] > 8)[0]
            xs_s = np.where(a[y] > 128)[0]
            if len(xs_f) and len(xs_s) and xs_f.max() - xs_f.min() > 0.68 * w \
                    and xs_s.max() - xs_s.min() < 0.5 * w:
                faint_rows.append(y)
        if len(faint_rows) >= 8:
            for y in faint_rows:
                a[y][a[y] > 8] = np.maximum(a[y][a[y] > 8], 200)
            print(f"faint-band rescue: {len(faint_rows)} rows")
    return Image.fromarray(a.clip(0, 255).astype("uint8"), "L")


def _cover(mask):
    return float((np.asarray(mask) > 128).mean())


def _suspicious(mask):
    """Mask probably swallowed background (rodada 9, measured on the
    test sets): a second component >=9% of the mask (rug + picture
    frame, skyline chunk, UI bars) almost never happens for a clean
    single subject (0/60 old, 1/51 new), and mask plastered along
    the left/right/top edge is skyline/UI, not subject. Only these
    pay the isnet second opinion."""
    a = np.asarray(mask) > 128
    if a.mean() < 0.04:
        return False
    edge = max(a[:, :3].mean(), a[:, -3:].mean(), a[2:6, :].mean())
    if edge > 0.30 and a.mean() > 0.10:
        return True
    # sparse mask spread over a wide box = subject + rug/frame/
    # skyline merged into one component (rodada 9 room cases);
    # bbox cap keeps tall single subjects (humano) out
    ys, xs = np.where(a)
    bbox_frac = 0.0
    if len(xs):
        bw, bh = xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
        bbox_frac = bw * bh / a.size
        fill = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1].mean()
        # rodada 12: a tall narrow box (aspect < 0.75) is a single
        # upright subject (foguete normal/espelhado, aspect 0.59,
        # paid ~4s of isnet that was always rejected), not a room
        # rug+frame merge -- every spread-rule room/street case in
        # the 129-case scan had aspect >= 1.34
        if 0.42 < bbox_frac < 0.55 and fill < 0.45 \
                and 0.10 < a.mean() < 0.22 and bw / bh >= 0.75:
            return True
    small = np.asarray(Image.fromarray((a * 255).astype("uint8"))
                       .resize((220, max(1, int(220 * a.shape[0] / a.shape[1]))),
                               Image.Resampling.NEAREST)) > 128
    h, w = small.shape
    seen = np.zeros_like(small)
    sizes = []
    for sy in range(h):
        for sx in range(w):
            if seen[sy, sx] or not small[sy, sx]:
                continue
            stack, n = [(sx, sy)], 0
            seen[sy, sx] = True
            while stack:
                x, y = stack.pop()
                n += 1
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if 0 <= nx < w and 0 <= ny < h and not seen[ny, nx] and small[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((nx, ny))
            sizes.append(n)
    sizes.sort(reverse=True)
    # rodada 12: second component only pays isnet when the mask box
    # sprawls over most of the frame (room rug+frame cases, bbox
    # 0.675, isnet accepted and cover collapsed 0.25 -> 0.07). A
    # compact box with a detached piece is the subject itself
    # (moto de frente: retrovisores, bbox 0.38; trem na rua 0.30 --
    # isnet was paid ~5s and always rejected there)
    return (len(sizes) > 1 and sizes[1] >= 0.09 * sum(sizes)
            and bbox_frac > 0.5)


def _ui_bands(img):
    """Screenshot chrome / letterbox (rodada 13): flat full-width
    bands at the top/bottom edge with a sharp jump into the photo
    (status bar + app header, bottom nav). Segmenting them in
    poisons the mask (UI circles under a moto made it 'humano',
    a UI line + building made a plane 'animal'). A gradual sky
    gradient does not qualify: each band row must be >=85% one
    flat colour and the boundary must jump. Returns (top, bottom)
    of the photo region."""
    a = np.asarray(img).astype(np.int16)
    h, w = a.shape[:2]
    if h < 200:
        return 0, h
    q = (a // 24).astype(np.int32)
    key = q[:, :, 0] * 121 + q[:, :, 1] * 11 + q[:, :, 2]
    flat = np.zeros(h, dtype=bool)
    rowcol = np.zeros((h, 3))
    lum_px = a.mean(axis=2)
    for y in range(h):
        vals, counts = np.unique(key[y], return_counts=True)
        flat[y] = counts.max() > 0.85 * w
        rowcol[y] = a[y].mean(axis=0)
    # UI rows are flat chrome or mostly near-black/near-white with
    # small icons/text on them (avatar row breaks a pure flat run)
    ui_row = ((lum_px < 70).mean(axis=1) > 0.80) | \
             ((lum_px > 232).mean(axis=1) > 0.80)
    top = 0
    while top < 0.35 * h and ui_row[top]:
        top += 1
    bot = h
    while bot > 0.65 * h and ui_row[bot - 1]:
        bot -= 1
    # require a real band (>=2.5% of height) with a sharp edge and
    # UI-like luminance (near-black or near-white chrome/letterbox);
    # a flat asphalt road at the bottom is photo, not UI (rodada 13
    # first version stripped the road and broke the street cases)
    def _ui_lum(rows):
        lum = rowcol[rows].mean()
        return lum < 70 or lum > 232
    def _jump(y0, y1):
        return np.abs(rowcol[y0:y0 + 5].mean(axis=0)
                      - rowcol[y1 - 5:y1].mean(axis=0)).max()
    # rodada 15: a dark floor gradient is near-black at the
    # bottom edge too (controle-foto lost 160px of floor as
    # "UI"); real chrome is flat -- measured flat-row fraction
    # 0.97-1.00 on screenshots vs 0.57 on the floor
    if top < 0.025 * h or _jump(top, top) < 28 \
            or not _ui_lum(slice(0, top)) or flat[:top].mean() < 0.75:
        top = 0
    if h - bot < 0.025 * h or _jump(bot, bot) < 28 \
            or not _ui_lum(slice(bot, h)) or flat[bot:].mean() < 0.75:
        bot = h
    if bot - top < 0.4 * h:
        return 0, h
    return top, bot


def _mask_stats(mask):
    a = np.asarray(mask) > 128
    cover = float(a.mean())
    ys, xs = np.where(a)
    if len(xs) < 20:
        return cover, 0.0, 0.0, 1.0, 0
    h, w = a.shape
    bw, bh = xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
    bbox_frac = bw * bh / a.size
    fill = cover / bbox_frac if bbox_frac else 0.0
    cx = (xs.min() + xs.max()) / 2 / w
    cy = (ys.min() + ys.max()) / 2 / h
    dist = ((cx - 0.5) ** 2 + (cy - 0.54) ** 2) ** 0.5
    edge = sum((xs.min() <= 2, xs.max() >= w - 3, ys.min() <= 2))
    return cover, bbox_frac, fill, dist, edge


def _second_ratio(mask):
    a = np.asarray(mask) > 128
    if a.mean() < 0.004:
        return 0.0
    small = np.asarray(Image.fromarray((a * 255).astype("uint8"))
                       .resize((220, max(1, int(220 * a.shape[0] / a.shape[1]))),
                               Image.Resampling.NEAREST)) > 128
    h, w = small.shape
    seen = np.zeros_like(small)
    sizes = []
    for sy in range(h):
        for sx in range(w):
            if seen[sy, sx] or not small[sy, sx]:
                continue
            stack, n = [(sx, sy)], 0
            seen[sy, sx] = True
            while stack:
                x, y = stack.pop(); n += 1
                for nx, ny in ((x+1,y),(x-1,y),(x,y+1),(x,y-1)):
                    if 0 <= nx < w and 0 <= ny < h and not seen[ny,nx] and small[ny,nx]:
                        seen[ny,nx] = True; stack.append((nx,ny))
            sizes.append(n)
    sizes.sort(reverse=True)
    return sizes[1] / sum(sizes) if len(sizes) > 1 else 0.0


def _mask_score(mask, crop_box=None, frame=None):
    """How much a mask looks like one centred subject (rodada 13).
    Used only to choose between full-frame and centre-crop masks
    when the full-frame one looks unreliable; a clean mask never
    goes through this."""
    cover, bbox_frac, fill, dist, edge = _mask_stats(mask)
    if cover < 0.004 or cover > 0.75:
        return -9.0
    # a big detached second blob is scenery merged into the mask
    # (building block above a helicopter fills the box nicely and
    # would otherwise out-score the clean sparse subject)
    score = (0.55 * min(fill, 0.85) - 2.0 * dist
             - 1.1 * max(0.0, bbox_frac - 0.36) - 0.35 * edge
             - 0.9 * _second_ratio(mask))
    if crop_box and frame:
        # subject cut by the crop border = possible amputation
        bb = _bbox(mask)
        if bb:
            x0, y0, x1, y1 = crop_box
            W, H = frame
            touch = sum((bb[0] <= x0 + 3 and x0 > 3,
                         bb[2] >= x1 - 3 and x1 < W - 3,
                         bb[1] <= y0 + 3 and y0 > 3,
                         bb[3] >= y1 - 3 and y1 < H - 3))
            score -= 0.85 * touch
    return score


def _unreliable(mask):
    """Full-frame mask probably swallowed the scene (rodada 13):
    sprawling box with a big detached scenery blob (room rug+frame,
    street buildings), off-centre dense sprawl, or plastered on
    the frame edges. A large clean subject filling the frame
    (moto/humano profile: big sparse box, one component, centred)
    must NOT trigger -- centre-cropping it amputates it."""
    cover, bbox_frac, fill, dist, edge = _mask_stats(mask)
    if cover < 0.01:
        return False
    second = None
    def _second():
        nonlocal second
        if second is None:
            second = _second_ratio(mask)
        return second
    if bbox_frac > 0.34 and fill < 0.55 and (_second() > 0.12 or dist > 0.14):
        return True
    # dense but sprawling and off-centre: subject merged with
    # scenery into one component (bicycle + buildings). Rodada 15:
    # navio/controle pequeno-em-fundo sat at bbox 0.338-0.339 and
    # missed the 0.34 gate by a hair (dense fill 0.90+, dist 0.18;
    # clean dense normals sofa/casa sit at dist ~0.05)
    if cover > 0.20 and bbox_frac > 0.32 and dist > 0.16:
        return True
    # sparse ghosty mask in a compact box (moto + faint buildings)
    if fill < 0.30 and 0.10 < bbox_frac < 0.34 and cover > 0.02:
        return True
    if cover > 0.12 and bbox_frac > 0.28 and _second() > 0.18:
        return True
    # rodada 31: small subject in a busy scene, scene merged into
    # ONE component (second~0) with mid fill -- the r28 pequeno-
    # em-fundo set sat at bbox 0.40-0.65, fill 0.56-0.66, cover
    # 0.26-0.38 and escaped every gate above (fill<0.55 by a
    # hair); clean normals of the same categories sit at fill
    # 0.79-0.99 (dense) or fill<0.33 (sparse bateria), so the
    # 0.50-0.70 fill band + sprawling box is scene, not subject
    if cover > 0.20 and bbox_frac > 0.38 and 0.50 < fill < 0.70 \
            and dist > 0.04:
        return True
    # rodada 31: same scene-swallow at smaller scale (pizza
    # pequeno: cover 0.134, bbox 0.221, fill 0.608, dist 0.109,
    # second 0.007; centre crop re-segments it clean at cover
    # 0.045). Narrow band so clean mid-size subjects stay out.
    if 0.10 < cover < 0.20 and 0.16 < bbox_frac < 0.32 \
            and 0.48 < fill < 0.72 and dist > 0.075 \
            and _second() < 0.05:
        return True
    # edge-plastered masks go through the existing isnet opinion
    # below, not the centre crop: a subject cropped by the frame
    # edge (moto-corte) is plastered too and centre-cropping it
    # only amputates more
    return False

def _flat_inset_trim(crop, mask_crop=None):
    """Rodada 41: photo-in-photo with a FLAT inset background
    (white card behind a small subject in a busy scene). The
    segmenter keeps the whole card -- and a white subject on a
    white card (fogao) cannot be re-segmented out of it at all.
    Trim by colour instead: pixels far from the flat border
    colour are the subject, holes inside its outline are filled
    (white body of the fogao, white panels of the bola), and
    detached clutter components that do not overlap the main
    component's box (pink rectangle beside the card) are dropped.
    Guards: border ring >=85% flat, flat colour >=35% of the
    crop, inner subject floats with margin on >=3 sides and its
    box is 3-65% of the crop -- a solid object filling its box
    touches the edges and is left alone."""
    a = np.asarray(crop).astype(np.float32)
    h, w = a.shape[:2]
    if h < 60 or w < 60:
        return None
    # card colour = dominant flat colour of the crop (the crop
    # also holds scene around the card, so the border ring is
    # not flat -- measured on r36 fogao/skate)
    q = (a // 24).astype(np.int32)
    key = q[:, :, 0] * 121 + q[:, :, 1] * 11 + q[:, :, 2]
    vals, counts = np.unique(key, return_counts=True)
    bg = np.median(a[key == vals[counts.argmax()]], axis=0)
    dist = np.abs(a - bg).max(axis=2)
    # rodada 42: o "cartao" tem que ser claro e neutro (papel/
    # tela branca). Sem isso o trim disparou numa moto de perfil
    # em cena escura (cor dominante preta 9,11,17 = moto+sombra)
    # e a base/gigante da r39 regrediu pra carro.
    if bg.min() < 190 or bg.max() - bg.min() > 25:
        return None
    if (dist < 24).mean() < 0.35:
        return None
    inner = dist > 30
    flat = dist < 24
    if mask_crop is not None:
        # scene around the card inside the mask bbox is not
        # subject either (blue wall read as one huge component)
        _m = np.asarray(mask_crop) > 128
        inner &= _m
        flat &= _m
    # the card itself: largest flat component; the subject is
    # the non-flat content INSIDE the card box -- clutter beside
    # the card (pink rectangle, larger than the fogao window)
    # must not win as "main component" (rodada 41)
    scale = max(1, max(w, h) // 220)
    def _small(arr):
        return np.asarray(Image.fromarray((arr * 255).astype("uint8"))
                          .resize((max(1, w // scale), max(1, h // scale)),
                                  Image.Resampling.NEAREST)) > 128
    def _comps(small):
        sh, sw = small.shape
        seen = np.zeros_like(small); out = []
        for sy in range(sh):
            for sx in range(sw):
                if seen[sy, sx] or not small[sy, sx]:
                    continue
                stack, pts = [(sx, sy)], []
                seen[sy, sx] = True
                while stack:
                    x, y = stack.pop(); pts.append((x, y))
                    for nx, ny in ((x+1,y),(x-1,y),(x,y+1),(x,y-1)):
                        if 0 <= nx < sw and 0 <= ny < sh and not seen[ny, nx] and small[ny, nx]:
                            seen[ny, nx] = True; stack.append((nx, ny))
                if len(pts) >= 8:
                    xs = [q[0] for q in pts]; ys = [q[1] for q in pts]
                    out.append((len(pts), pts,
                                (min(xs), min(ys), max(xs)+1, max(ys)+1)))
        return sorted(out, key=lambda c: -c[0])
    _flat_comps = _comps(_small(flat))
    if not _flat_comps:
        return None
    _fn, _, (_fx0, _fy0, _fx1, _fy1) = _flat_comps[0]
    _small_inner = _small(inner)
    sh, sw = _small_inner.shape
    if _fn < 0.20 * sw * sh:
        return None
    _card = np.zeros_like(_small_inner)
    _card[_fy0:_fy1, _fx0:_fx1] = True
    comps = _comps(_small_inner & _card)
    if not comps:
        return None
    _, _, (mx0, my0, mx1, my1) = comps[0]
    keep = np.zeros_like(_small_inner)
    for n, pts, (x0, y0, x1, y1) in comps:
        # keep parts overlapping the main box (wheels under a
        # skate deck, stand under a fan); drop far clutter
        if x1 < mx0 - 0.12 * sw or x0 > mx1 + 0.12 * sw or \
           y1 < my0 - 0.12 * sh or y0 > my1 + 0.12 * sh:
            continue
        for x, y in pts:
            keep[y, x] = True
    ys, xs = np.where(keep)
    if len(xs) < 20:
        return None
    kx0, ky0, kx1, ky1 = xs.min(), ys.min(), xs.max()+1, ys.max()+1
    margins = sum((kx0 > 0.04 * sw, ky0 > 0.04 * sh,
                   sw - kx1 > 0.04 * sw, sh - ky1 > 0.04 * sh))
    box_frac = (kx1-kx0) * (ky1-ky0) / float(sw * sh)
    if margins < 3 or not (0.03 < box_frac < 0.65):
        return None
    # fill holes: background = flood from the crop edges through
    # non-subject pixels; unreached non-subject = hole (body)
    reach = np.zeros_like(keep); stack = []
    for x in range(sw):
        for y in (0, sh-1):
            if not keep[y, x] and not reach[y, x]:
                reach[y, x] = True; stack.append((x, y))
    for y in range(sh):
        for x in (0, sw-1):
            if not keep[y, x] and not reach[y, x]:
                reach[y, x] = True; stack.append((x, y))
    while stack:
        x, y = stack.pop()
        for nx, ny in ((x+1,y),(x-1,y),(x,y+1),(x,y-1)):
            if 0 <= nx < sw and 0 <= ny < sh and not keep[ny, nx] and not reach[ny, nx]:
                reach[ny, nx] = True; stack.append((nx, ny))
    filled = ~reach
    # holes only count inside the subject box (flat card corners
    # enclosed by clutter must not come back)
    boxm = np.zeros_like(filled); boxm[ky0:ky1, kx0:kx1] = True
    filled = keep | (filled & boxm)
    m = Image.fromarray((filled * 255).astype("uint8"), "L")
    return m.resize((w, h), Image.Resampling.NEAREST)


def main():
    src, dst = sys.argv[1], sys.argv[2]
    # rodada 182 (foto extrema nunca quebra): corrompida nao
    # derruba mais o pedido -- sai recorte placeholder e o
    # extrair_cores entrega objeto generico com motivo legivel.
    # EXIF de rotacao e aplicado (foto de celular deitada vinha
    # deitada pro modelo), transparente compoe sobre branco
    # (convert RGB puro virava fundo preto e sujeito escuro
    # sumia), gigante reduz ANTES de qualquer conta (o
    # gradiente rodava na foto cheia) e teto de pixels barra
    # bomba de descompressao.
    Image.MAX_IMAGE_PIXELS = 80_000_000
    try:
        from PIL import ImageOps
        _raw = Image.open(src)
        _raw.draft("RGB", (2048, 2048))  # jpeg gigante: decode menor
        _raw = ImageOps.exif_transpose(_raw)
        if _raw.mode in ("RGBA", "LA", "PA") or (
                _raw.mode == "P" and "transparency" in _raw.info):
            _rgba = _raw.convert("RGBA")
            _fundo = Image.new("RGBA", _rgba.size, (255, 255, 255, 255))
            img = Image.alpha_composite(_fundo, _rgba).convert("RGB")
        else:
            img = _raw.convert("RGB")
        img.load()
    except Exception as e:
        print(f"RECORTE_FALLBACK imagem ilegivel ({type(e).__name__})")
        _ph = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
        _ph.save(dst, compress_level=1)
        return
    if max(img.size) > MAX_SIZE:
        img.thumbnail((MAX_SIZE, MAX_SIZE), Image.Resampling.LANCZOS)
    # rodada 42: foto borrada/minuscula -- unsharp leve SO quando
    # nao ha nenhuma borda nitida na imagem (p99 do gradiente
    # < 20). O unsharp da rodada 39 disparava por gradiente medio
    # baixo, que tambem ocorre em desenho/fundo chapado, e
    # regrediu 15 casos (revertido na 40); desenho tem p99>=39
    # medido, borrada 13, minuscula 17, base 47. Unsharp forte
    # (500) e contraste foram testados e pioraram.
    _g320 = np.asarray(img.convert("L").resize((320, 320)), dtype=float)
    _grad = np.concatenate([np.abs(np.diff(_g320, axis=1)).ravel(),
                            np.abs(np.diff(_g320, axis=0)).ravel()])
    # foto muito escura tambem tem p99 baixo, mas quem cuida
    # dela e a gama abaixo -- unsharp antes da gama regrediu
    # a muito-escura pra bicicleta (medido)
    if np.percentile(_grad, 99) < 20 and _g320.mean() >= 45:
        from PIL import ImageFilter
        img = img.filter(ImageFilter.UnsharpMask(2, 300, 0))
        print(f"foto borrada: unsharp leve (p99 grad "
              f"{np.percentile(_grad, 99):.0f})")

    if max(img.size) > MAX_SIZE:
        img.thumbnail((MAX_SIZE, MAX_SIZE), Image.Resampling.LANCZOS)
    # rodada 39: foto extrema -- normaliza antes de segmentar/
    # analisar (a mascara ate saia, mas cor/feature desabavam):
    # minuscula sobe pra ~640px, muito escura/estourada ganha
    # gama pra media ~90. Foto normal nao e tocada. (Unsharp
    # pra borrada foi testado e REVERTIDO na rodada 40: o
    # gradiente baixo tambem ocorre em desenho/fundo chapado e
    # regrediu 15 casos dos conjuntos; borrada forte segue
    # entregando modelo, sem inventar detalhe.)
    if max(img.size) < 200:
        _f = 640 / max(img.size)
        img = img.resize((int(img.width * _f), int(img.height * _f)),
                         Image.Resampling.LANCZOS)
        print(f"foto minuscula: upscale x{_f:.1f} -> {img.size}")
    _g = np.asarray(img.convert("L").resize((160, 160)), dtype=float)
    _mean = float(_g.mean())
    _clip = float((np.asarray(img) > 250).mean())
    # rodada 118: escuro-sobre-escuro (sujeito e fundo escuros,
    # media 48-52) ficava logo acima do limiar 45 e a mascara
    # amputava pernas/tronco; foto normal mais escura medida
    # tem media 81, entao o limiar sobe pra 60 sem tocar normal
    _img_cor = None
    if _mean < 60 or _clip > 0.25:  # fundo branco nao e estouro
        if _mean < 60:
            # gama so pra segmentar; a cor que sai e a original
            # (gama na cor virava casa/guitarra escuras; quem
            # recupera cor de contraluz e o extrair_cores r117)
            _img_cor = img.copy()
        _alvo = 90 if _mean < 45 else 110
        _gamma = float(np.clip(np.log(_alvo / 255)
                               / np.log(max(_mean, 1) / 255), 0.45, 2.6))
        _lut = [min(255, int(255 * (i / 255) ** _gamma)) for i in range(256)]
        img = img.point(_lut * 3)
        print(f"foto extrema: media {_mean:.0f} clip {_clip:.2f} "
              f"gama {_gamma:.2f}")
    # screenshot UI / letterbox bands: segment only the photo
    # region, paste the mask back into the full frame (rodada 13)
    _top, _bot = _ui_bands(img)
    if _top or _bot < img.height:
        print(f"ui bands stripped: top={_top} bottom={img.height - _bot}")
    photo = img.crop((0, _top, img.width, _bot))
    mask = _mask(photo, "u2netp", 320,
                 (0.485, 0.456, 0.406), (0.229, 0.224, 0.225))
    if _top or _bot < img.height:
        _full = Image.new("L", img.size, 0)
        _full.paste(mask, (0, _top))
        mask = _full
    cover = _cover(mask)
    # centre-crop second opinion (rodada 13): when the full-frame
    # mask swallowed the scene (flat-style buildings/rug in the
    # same style as the subject), the subject the user framed is
    # near the centre -- re-segmenting the central region drops
    # most of the scene. u2netp first (fast); isnet on the crop
    # only when the crop mask is still ghosty/sprawling. A clearly
    # better centre mask also skips the full-frame isnet below.
    centre_won = False
    centre_clean = False
    fragment_rejected = False
    # a screenshot's subject is centred in the photo region with
    # scene around it: always let the centre crop compete there
    if _unreliable(mask) or _top or _bot < img.height:
        W, H = photo.size
        box = (int(W * 0.16), _top + int(H * 0.24),
               int(W * 0.84), _top + int(H * 0.86))
        crop = img.crop(box)
        cand = Image.new("L", img.size, 0)
        cand.paste(_mask(crop, "u2netp", 320,
                         (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)),
                   (box[0], box[1]))
        # cands: (name, mask, crop_box, bonus). Rodada 15, measured
        # on the 7 new-category pequeno-em-fundo cases: centre u2
        # kept a chunk of the buildings in 7/7 (wrong category),
        # while isnet on a lower/tighter centre box (subject band
        # .30-.82, buildings' tops cut off) was right in 7/7. The
        # score alone prefers the u2 blob (denser = "better"), so
        # isnet centre candidates get a bonus; screenshots keep
        # the old behaviour (their centre prior already works).
        _shot = bool(_top or _bot < img.height)
        cands = [("centro-u2", cand, box, 0.0)]
        _cc, _cb, _cf, _cd, _ce = _mask_stats(cand)
        if _shot:
            if _unreliable(cand) or _cf < 0.38 \
                    or _second_ratio(cand) > 0.12 \
                    or _mask_score(cand, box, img.size) < 0.12:
                cand2 = Image.new("L", img.size, 0)
                cand2.paste(_mask(crop, "isnet-general-use", 1024,
                                  (0.5, 0.5, 0.5), (1.0, 1.0, 1.0)),
                            (box[0], box[1]))
                cands.append(("centro-isnet", cand2, box, 0.0))
        else:
            bbox2 = (int(W * 0.20), _top + int(H * 0.30),
                     int(W * 0.80), _top + int(H * 0.82))
            cand2 = Image.new("L", img.size, 0)
            cand2.paste(_mask(img.crop(bbox2), "isnet-general-use",
                              1024, (0.5, 0.5, 0.5), (1.0, 1.0, 1.0)),
                        (bbox2[0], bbox2[1]))
            cands.append(("centro-baixo-isnet", cand2, bbox2, 0.18))
            if _mask_score(cand2, bbox2, img.size) < -0.25:
                cand3 = Image.new("L", img.size, 0)
                cand3.paste(_mask(crop, "isnet-general-use", 1024,
                                  (0.5, 0.5, 0.5), (1.0, 1.0, 1.0)),
                            (box[0], box[1]))
                cands.append(("centro-isnet", cand3, box, 0.18))
        base_score = _mask_score(mask)
        _scored = []
        _u2_name, _u2_cand, _u2_box, _ = cands[0]
        _u2_score = _mask_score(_u2_cand, _u2_box, img.size)
        _u2_cover = _cover(_u2_cand)
        for _name, _cand, _box, _bonus in cands:
            # bonus only when isnet actually dropped scene (cover
            # well below u2) or u2 was already poor: dif-tenis
            # regressed when the bonus overrode a good u2 mask of
            # the same cover (0.030 vs isnet 0.031, u2 score 0.24)
            if _bonus and not (_cover(_cand) < 0.85 * _u2_cover
                               or _u2_score < 0.05):
                _bonus = 0.0
            _sc = _mask_score(_cand, _box, img.size) + _bonus
            print(f"centre rescue {_name}: score {_sc:.2f} "
                  f"vs full {base_score:.2f} cover {_cover(_cand):.3f}")
            _scored.append((_sc, _cand))
        # tall dense centre mask = subject merged with scenery
        # above it (train + buildings behind): a tighter centre
        # crop cuts the scenery off at the subject's own band
        _bsc, _bcand = max(_scored, key=lambda t: t[0])
        _bb2 = _bbox(_bcand)
        _bc, _bbf, _bf, _bd, _be = _mask_stats(_bcand)
        if _bb2 and (_bb2[3] - _bb2[1]) > 0.38 * img.height and _bf > 0.55:
            W, H = photo.size
            tbox = (int(W * 0.22), _top + int(H * 0.34),
                    int(W * 0.78), _top + int(H * 0.82))
            tcrop = img.crop(tbox)
            for _name, _model, _size, _mean, _std in (
                    ("centro-apertado-u2", "u2netp", 320,
                     (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)),
                    ("centro-apertado-isnet", "isnet-general-use", 1024,
                     (0.5, 0.5, 0.5), (1.0, 1.0, 1.0))):
                _cand = Image.new("L", img.size, 0)
                _cand.paste(_mask(tcrop, _model, _size, _mean, _std),
                            (tbox[0], tbox[1]))
                _sc = _mask_score(_cand, tbox, img.size) \
                    + (0.18 if "isnet" in _name and not _shot else 0.0)
                print(f"centre rescue {_name}: score {_sc:.2f} "
                      f"vs full {base_score:.2f} cover {_cover(_cand):.3f}")
                _scored.append((_sc, _cand))
                if _sc > _bsc + 0.10:
                    break  # tight u2 already clean, skip isnet
        # rodada 51: fragmento denso do centre-rescue (knob do
        # controle cover 0.017, fantasma da guitarra/notebook
        # 0.004) vencia a mascara cheia boa (cover 0.30-0.39) pelo
        # score de caixa compacta. Sujeito pequeno de verdade
        # (drone pequeno-em-fundo cover 0.022) tem bbox larga do
        # rotor; fragmento tem cover E bbox minusculas. Sem
        # candidato plausivel, fica a mascara cheia.
        _plaus = [(_s, _c) for _s, _c in _scored
                  if not (_cover(_c) < 0.03
                          and _mask_stats(_c)[1] < 0.06
                          and cover > 0.15)]
        if len(_plaus) < len(_scored):
            print("centre rescue fragmento rejeitado "
                  f"(cover cheio {cover:.3f})")
            _scored = _plaus or [(-9.0, mask)]
            fragment_rejected = True
        _sc, _cand = max(_scored, key=lambda t: t[0])
        # screenshot: centre prior is strong, accept a near-tie.
        # Rodada 15: a centre mask covering <30% of the full mask
        # is a small subject rescued from a scene blob (drone
        # 0.022 vs 0.318) -- its score cannot beat the dense blob
        # by the old 0.16 margin, so accept a near-tie there too
        _margin = -0.05 if (_shot or _cover(_cand) < 0.30 * cover) \
            else 0.16
        if _sc > base_score + _margin:
            mask, cover = _cand, _cover(_cand)
            centre_won = True
        # only a clean centre mask (single subject, no scenery
        # blob) skips the full-frame isnet opinion below; an
        # imperfect centre mask still gets compared against it
        _mc, _mb, _mf, _md, _me = _mask_stats(mask)
        _bb = _bbox(mask)
        _bh_frac = (_bb[3] - _bb[1]) / img.height if _bb else 1.0
        # a tall dense centre mask may be subject+building merged
        # into one component (helicopter under a building block):
        # not clean, let the full-frame isnet opinion compete
        centre_clean = centre_won and not _unreliable(mask) \
            and _second_ratio(mask) < 0.18 \
            and not (_bh_frac > 0.34 and _mf > 0.55)
        # remaining passes below work on the photo region coords;
        # the zoom/inset logic uses img-sized mask, already pasted
    sparse = 0.02 < cover < 0.10
    implausible = cover < 0.08 or cover > 0.92
    # rodada 51: se o centre so tinha fragmento, a mascara cheia
    # e a melhor evidencia -- isnet "suspicious" cortava o
    # notebook de cima pela metade (cover 0.31->0.16) e ele
    # virava moto; sparse/implausible continua valendo
    suspicious = (_suspicious(mask)
                  or (centre_won and not centre_clean)) \
        and not fragment_rejected
    isnet_ran = (sparse or implausible or suspicious) and not centre_clean
    if isnet_ran:
        # sparse subject (front plane wings, rocket, thin animal):
        # u2netp amputates pale/thin parts, isnet keeps them.
        # suspicious mask (rodada 9): background swallowed (rug,
        # skyline, UI); isnet usually drops it. One isnet run max:
        # the old code ran it twice when cover stayed <0.08.
        mask2 = _mask(photo, "isnet-general-use", 1024,
                      (0.5, 0.5, 0.5), (1.0, 1.0, 1.0))
        if _top or _bot < img.height:
            _full = Image.new("L", img.size, 0)
            _full.paste(mask2, (0, _top))
            mask2 = _full
        cover2 = _cover(mask2)
        if sparse or implausible:
            # cap growth: isnet cover 5x the u2netp cover is skyline
            # swallowed, not pale parts rescued (moto na rua)
            accept = 0.012 < cover2 < 0.60 and cover2 < 3 * cover + 0.02
            why = "sparse/implausible"
        else:
            # only trust isnet when it is much tighter (clutter
            # dropped); similar cover = same subject, keep u2netp
            accept = 0.012 < cover2 < 0.55 and cover2 < 0.72 * cover
            why = "suspicious"
        print(f"isnet second opinion ({why}): cover {cover:.3f} -> "
              f"{cover2:.3f} accept={accept}")
        if accept:
            mask, cover = mask2, cover2
    # small subject in a busy scene: crop-zoom second pass. The first
    # mask only has to roughly locate the subject; re-segmenting the
    # crop at full resolution separates it from the background clutter
    # that poisoned classification (rodada 4).
    bb = _bbox(mask)
    if bb and not centre_won and not (_top or _bot < img.height):
        bw, bh = bb[2] - bb[0], bb[3] - bb[1]
        area_frac = bw * bh / float(img.width * img.height)
        if area_frac < 0.34 and cover < 0.55:
            mx, my = int(bw * 0.55) + 12, int(bh * 0.55) + 12
            box = (max(0, bb[0] - mx), max(0, bb[1] - my),
                   min(img.width, bb[2] + mx), min(img.height, bb[3] + my))
            crop = img.crop(box)
            cmask = _mask(crop, "u2netp", 320,
                          (0.485, 0.456, 0.406), (0.229, 0.224, 0.225))
            ccover = float((np.asarray(cmask) > 128).mean())
            # rodada 12: skipping this second isnet when the
            # full-frame opinion already ran was tested and REVERTED
            # (identification 51/51 -> 48/51: sofa/cavalo/caminhao
            # pequeno-em-fundo need the crop isnet rescue). The
            # session cache above is what makes it cheaper now.
            if ccover < 0.10 or ccover > 0.92:
                cmask = _mask(crop, "isnet-general-use", 1024,
                              (0.5, 0.5, 0.5), (1.0, 1.0, 1.0))
                ccover = float((np.asarray(cmask) > 128).mean())
            if 0.02 < ccover < 0.92:
                full = Image.new("L", img.size, 0)
                full.paste(cmask, (box[0], box[1]))
                new_cover = _cover(full)
                nbb = _bbox(full)
                # accept the zoom mask when it is tighter than the
                # first pass (less background swallowed) but reject
                # amputations (rodada 9: zoom collapsed a truck from
                # cover 0.059 to 0.013, cab+box gone, and shrank a
                # helicopter box to 76% width, rotor+tail gone)
                keep_box = nbb and (nbb[2] - nbb[0] >= 0.70 * bw
                                    and nbb[3] - nbb[1] >= 0.70 * bh)
                if cover * 0.45 < new_cover < max(cover * 1.15,
                                                  cover + 0.02) and keep_box:
                    print(f"zoom recorte: cover {cover:.3f} -> {new_cover:.3f}")
                    mask, cover = full, new_cover
                else:
                    print(f"zoom rejected (amputation?): cover {cover:.3f} "
                          f"-> {new_cover:.3f}")
    # photo-in-photo / screenshot border: mask is a filled rectangle
    # (the inset picture), not the subject. Re-segment inside it.
    bb = _bbox(mask)
    if bb and not centre_won:
        bw, bh = bb[2] - bb[0], bb[3] - bb[1]
        fill = float((np.asarray(mask)[bb[1]:bb[3], bb[0]:bb[2]] > 128).mean())
        bbox_frac = bw * bh / float(img.width * img.height)
        # rodada 9: the inset rectangle is not always filled >0.92
        # (bicycle photo-in-photo: fill 0.69, clutter attached).
        # Re-segment inside a dense-ish box and accept only when
        # the inner subject is far smaller than the rectangle and
        # floats with margin on >=3 sides (a real solid object
        # re-segments to itself, touching the crop edges)
        # rodada 41: the r36 pequeno-em-fundo card sat at cover
        # 0.14-0.16, bbox 0.23, fill 0.61-0.67 (pink clutter blob
        # widening the box) and escaped the old trigger entirely
        if (fill > 0.92 and bbox_frac > 0.10) or \
                (fill > 0.58 and 0.15 < bbox_frac < 0.55 and cover > 0.08):
            crop = img.crop(bb)
            cmask = _mask(crop, "u2netp", 320,
                          (0.485, 0.456, 0.406), (0.229, 0.224, 0.225))
            ccover = _cover(cmask)
            cbb = _bbox(cmask)
            full = Image.new("L", img.size, 0)
            full.paste(cmask, (bb[0], bb[1]))
            new_cover = _cover(full)
            margins = 0
            if cbb:
                margins = sum((cbb[0] > 0.05 * bw, cbb[1] > 0.05 * bh,
                               bw - cbb[2] > 0.05 * bw,
                               bh - cbb[3] > 0.05 * bh))
            old_rule = fill > 0.92 and 0.08 < ccover < 0.80
            # rodada 41: skate inner cover 0.052 missed the 0.06 floor
            inset_rule = (0.03 < ccover < 0.55 and margins >= 3
                          and new_cover < 0.30 * cover)
            # rodada 15: a solid building/gamepad re-segments to
            # its windows/buttons only -- a sparse ghost floating
            # with margins (inner fill 0.22) that the inset rule
            # mistook for a photo-in-photo subject (bicicleta
            # inset inner fill measured 0.53)
            _inner_fill = 0.0
            if cbb:
                _ia = (cbb[2] - cbb[0]) * (cbb[3] - cbb[1])
                _inner_fill = ccover * bw * bh / max(_ia, 1)
            if _inner_fill < 0.28 and margins >= 3:
                old_rule = inset_rule = False
            if old_rule or inset_rule:
                print(f"inset re-segment: fill {fill:.2f} cover {cover:.3f} -> {new_cover:.3f}")
                mask = full
                cover = new_cover
            else:
                # rodada 41: flat-card trim when re-segmentation
                # keeps the card (white subject on white card)
                # only when re-segmentation did NOT return the
                # solid object itself (ccover high = clean solid
                # subject, trimming it would keep only details)
                # fill>=0.85 = solid subject filling its box (fogao
                # normal, fill 1.0): trim kept only its details
                # and it classified barco -- measured regression
                _trim = _flat_inset_trim(crop, mask.crop(bb)) \
                    if ccover < 0.6 and fill < 0.85 else None
                if _trim is not None:
                    _full = Image.new("L", img.size, 0)
                    _full.paste(_trim, (bb[0], bb[1]))
                    _nc = _cover(_full)
                    if 0.008 < _nc < 0.65 * cover:
                        print(f"inset flat-trim: fill {fill:.2f} "
                              f"cover {cover:.3f} -> {_nc:.3f}")
                        mask, cover = _full, _nc
    mask = _rescue_thin_lines(img, mask)
    cover = float((np.asarray(mask) > 128).mean())
    # kill the faint halo (alpha < 40) that inflates the subject box
    # in busy scenes; keep soft edges above it
    arr = np.asarray(mask).astype(np.float32)
    arr = np.clip((arr - 40) * 1.55, 0, 255)
    mask = Image.fromarray(arr.astype("uint8"), "L")
    out = (_img_cor if _img_cor is not None else img).convert("RGBA")
    out.putalpha(mask)
    # intermediate file (analysis + shirt decal): fast PNG encode,
    # ~0.3s saved per request at 720-1024px (rodada 12)
    out.save(dst, compress_level=1)
    print("RECORTE_OK", dst, out.size, f"cover={cover:.3f}")


if __name__ == "__main__":
    main()
