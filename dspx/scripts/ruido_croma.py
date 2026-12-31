"""Ruido lineal con candidatos de crominancia sobre una imagen sin estrellas en color (.npy): NoiseX con la fuerza de
luminancia y la de color por separado. Mide el ruido de luminancia y el de color (σ de R−G y B−G, paso alto 8 px) en el
cielo y en el objeto, frente al original. Deja cada candidato en .npy.
Uso: python ruido_croma.py starless.npy carpeta '[["nombre", [[lum, color], ...]], ...]'"""
import json
import os
import sys

import numpy as np

import comun
import cielo
import medidas as M
import rc

if len(sys.argv) < 4:
    sys.exit(__doc__)
_op0 = rc._opciones


def _opciones(producto, op):
    """--denoise y --denoise-color chocan en rc-astro: luminancia y color por bandas (alta y baja frecuencia)."""
    if producto == "nxt" and op.get("color") is not None:
        lum, col = float(op["denoise"]), float(op["color"])
        return ["--dihf", f"{lum:g}", "--dilf", f"{lum:g}", "--dchf", f"{col:g}", "--dclf", f"{col:g}"]
    return _op0(producto, op)


rc._opciones = _opciones
p = np.load(sys.argv[1]).astype(np.float32)
if p.ndim != 3 or p.shape[0] != 3:
    sys.exit("Hace falta una imagen en color (3, alto, ancho).")
Z = comun.Zonas(p)
ZONAS = {"cielo": Z.celdas_cielo(), "objeto": Z.celdas_objeto()}


def hp(x):
    return x - cielo._blur3(x, 8)


def medir(q):
    L, rg, bg = hp(M.lum(q)), hp(q[0] - q[1]), hp(q[2] - q[1])
    r = {}
    for nom, cel in ZONAS.items():
        if cel:
            r["lum_" + nom] = comun.ruido_celdas(L, cel)
            r["croma_" + nom] = (comun.ruido_celdas(rg, cel) + comun.ruido_celdas(bg, cel)) / 2
    return r


m0 = medir(p)
print("ORIGINAL", json.dumps({k: round(v, 8) for k, v in m0.items()}))
for nom, pasos in json.loads(sys.argv[3]):
    q = p
    for lum, col in pasos:
        q = rc.correr(q, "nxt", denoise=lum, color=col)
    m = medir(q)
    print("CANDIDATO", json.dumps({"id": nom, **{k: round(m[k] / max(m0[k], 1e-12), 3) for k in m}}, ensure_ascii=False), flush=True)
    np.save(os.path.join(sys.argv[2], "ruido_%s.npy" % comun.limpiar_nombre(nom)), q.astype(np.float32))
