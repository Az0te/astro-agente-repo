"""Tamaño y color de las estrellas en una imagen final (TIF): picos en el paso alto, para cada uno el radio a media
altura sobre el fondo local y la saturación del núcleo. Uso: python estrellas_final_medir.py a.tif [b.tif ...]"""
import json
import os
import sys

import numpy as np
import tifffile

import comun  # noqa: F401  (rutas de los módulos)
import debil
import medidas as M

for f in sys.argv[1:]:
    a = tifffile.imread(f).astype(np.float32)
    a = a / (65535.0 if a.max() > 255 else 255.0)
    p = np.moveaxis(a, -1, 0)[:3]
    L = M.lum(p)
    ys, xs = debil.picos_estrellas(L, kappa=10)
    H, W = L.shape
    ok = (ys > 30) & (xs > 30) & (ys < H - 30) & (xs < W - 30)
    ys, xs = ys[ok], xs[ok]
    pk = L[ys, xs]
    orden = np.argsort(pk)[::-1]
    res = {}
    for nom, sel in (("brillantes", orden[:150]), ("medias", orden[len(orden) // 3:len(orden) // 3 + 300])):
        rad, sat, halo = [], [], []
        for k in sel:
            y, x = ys[k], xs[k]
            sub = L[y - 30:y + 31, x - 30:x + 31]
            yy, xx = np.mgrid[-30:31, -30:31]
            rr = np.hypot(yy, xx)
            fondo = float(np.median(sub[(rr >= 24)]))
            amp = float(sub[30, 30]) - fondo
            if amp <= 0.05:
                continue
            rad.append(float(np.sqrt(((sub - fondo) > amp / 2).sum() / np.pi)))
            halo.append(float(np.sqrt(((sub - fondo) > 0.05).sum() / np.pi)))
            c = p[:, y - 1:y + 2, x - 1:x + 2].reshape(3, -1).mean(axis=1)
            # color de la estrella: en el anillo a media altura (el centro puede estar blanco)
            an = (rr >= 1.5) & (rr < 4)
            cc = np.array([float(np.median(p[ch, y - 30:y + 31, x - 30:x + 31][an])) for ch in range(3)]) - fondo
            sat.append(float((cc.max() - cc.min()) / max(cc.max(), 1e-6)))
        if not rad:
            continue
        res[nom] = {"n": len(rad), "radio_media_altura_px": round(float(np.median(rad)), 2),
                    "radio_visible_px(>0,05)": round(float(np.median(halo)), 2),
                    "saturacion_color": round(float(np.median(sat)), 3)}
    res["estrellas_detectadas"] = int(len(ys))
    print(os.path.basename(f), json.dumps(res, ensure_ascii=False))
