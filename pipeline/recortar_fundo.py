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

MODELS = os.environ.get(
    "SOL_MODELS_DIR",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                 "models"))
LIGHT = os.environ.get("SOL_LIGHT_MODE") == "1"
MAX_SIZE = 640 if LIGHT else 1024


def _mask(img, model, size, mean, std):
    path = os.path.join(MODELS, model, f"{model}.onnx")
    if not os.path.exists(path) and model != "u2netp":
        # Render free: isnet (171MB) nao vai no pacote; u2netp assume.
        print(f"modelo {model} ausente, usando u2netp")
        model, size = "u2netp", 320
        mean, std = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)
        path = os.path.join(MODELS, model, f"{model}.onnx")
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 1 if LIGHT else (os.cpu_count() or 4)
    opts.inter_op_num_threads = 1
    if LIGHT:
        opts.enable_cpu_mem_arena = False
        opts.enable_mem_pattern = False
        opts.graph_optimization_level = \
            ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
    sess = ort.InferenceSession(path, sess_options=opts,
                                providers=["CPUExecutionProvider"])
    im = img.resize((size, size), Image.Resampling.LANCZOS)
    pixels = np.asarray(im)
    levels = np.arange(256, dtype=np.float64) / max(pixels.max(), 1e-6)
    tensor = np.empty((1, 3, size, size), dtype=np.float32)
    for c in range(3):
        lookup = ((levels - mean[c]) / std[c]).astype(np.float32)
        tensor[0, c] = lookup[pixels[:, :, c]]
    pred = sess.run(None, {sess.get_inputs()[0].name: tensor})[0][:, 0]
    del sess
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
        if length < 0.38 * w:
            continue
        if y > by0 + 0.5 * (by1 - by0):
            continue  # rotor/wing/antenna live in the upper half
        if x1 < bx0 - 0.1 * w or x0 > bx1 + 0.1 * w:
            continue  # must touch the subject's column range
        # thin: rows a few px away are not equally dark over the run
        thick = 0
        for dy in (-9, 9):
            yy = y + dy
            if 0 <= yy < h and dark[yy, x0:x1].mean() > 0.6:
                thick += 1
        if thick == 2:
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


def main():
    src, dst = sys.argv[1], sys.argv[2]
    img = Image.open(src).convert("RGB")
    if max(img.size) > MAX_SIZE:
        img.thumbnail((MAX_SIZE, MAX_SIZE), Image.Resampling.LANCZOS)
    mask = _mask(img, "u2netp", 320,
                 (0.485, 0.456, 0.406), (0.229, 0.224, 0.225))
    cover = float((np.asarray(mask) > 128).mean())
    if not LIGHT and 0.02 < cover < 0.10:
        # sparse subject (front plane wings, rocket, thin animal):
        # u2netp often amputates pale/thin parts; isnet keeps them.
        # Only these hard cases pay the heavier model.
        mask2 = _mask(img, "isnet-general-use", 1024,
                      (0.5, 0.5, 0.5), (1.0, 1.0, 1.0))
        cover2 = float((np.asarray(mask2) > 128).mean())
        if 0.03 < cover2 < 0.60:
            print(f"sparse subject: isnet cover {cover:.3f} -> {cover2:.3f}")
            mask, cover = mask2, cover2
    if not LIGHT and (cover < 0.08 or cover > 0.92):
        print(f"u2netp mask implausible (cover={cover:.3f}), isnet fallback")
        mask = _mask(img, "isnet-general-use", 1024,
                     (0.5, 0.5, 0.5), (1.0, 1.0, 1.0))
        cover = float((np.asarray(mask) > 128).mean())
    # small subject in a busy scene: crop-zoom second pass. The first
    # mask only has to roughly locate the subject; re-segmenting the
    # crop at full resolution separates it from the background clutter
    # that poisoned classification (rodada 4).
    bb = _bbox(mask)
    if bb:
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
            if not LIGHT and (ccover < 0.10 or ccover > 0.92):
                cmask = _mask(crop, "isnet-general-use", 1024,
                              (0.5, 0.5, 0.5), (1.0, 1.0, 1.0))
                ccover = float((np.asarray(cmask) > 128).mean())
            if 0.02 < ccover < 0.92:
                full = Image.new("L", img.size, 0)
                full.paste(cmask, (box[0], box[1]))
                new_cover = float((np.asarray(full) > 128).mean())
                # accept the zoom mask when it is tighter than the
                # first pass (less background swallowed)
                if new_cover < cover * 1.15:
                    print(f"zoom recorte: cover {cover:.3f} -> {new_cover:.3f}")
                    mask, cover = full, new_cover
    # photo-in-photo / screenshot border: mask is a filled rectangle
    # (the inset picture), not the subject. Re-segment inside it.
    bb = _bbox(mask)
    if bb:
        bw, bh = bb[2] - bb[0], bb[3] - bb[1]
        fill = float((np.asarray(mask)[bb[1]:bb[3], bb[0]:bb[2]] > 128).mean())
        if fill > 0.92 and bw * bh > 0.10 * img.width * img.height:
            crop = img.crop(bb)
            cmask = _mask(crop, "u2netp", 320,
                          (0.485, 0.456, 0.406), (0.229, 0.224, 0.225))
            ccover = float((np.asarray(cmask) > 128).mean())
            if 0.08 < ccover < 0.80:
                full = Image.new("L", img.size, 0)
                full.paste(cmask, (bb[0], bb[1]))
                print(f"inset re-segment: fill {fill:.2f} cover {cover:.3f} -> {float((np.asarray(full) > 128).mean()):.3f}")
                mask = full
                cover = float((np.asarray(mask) > 128).mean())
    mask = _rescue_thin_lines(img, mask)
    cover = float((np.asarray(mask) > 128).mean())
    # kill the faint halo (alpha < 40) that inflates the subject box
    # in busy scenes; keep soft edges above it
    arr = np.asarray(mask).astype(np.float32)
    arr = np.clip((arr - 40) * 1.55, 0, 255)
    mask = Image.fromarray(arr.astype("uint8"), "L")
    out = img.convert("RGBA")
    out.putalpha(mask)
    out.save(dst)
    print("RECORTE_OK", dst, out.size, f"cover={cover:.3f}")


if __name__ == "__main__":
    main()
