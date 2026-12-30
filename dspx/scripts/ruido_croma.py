"""Ruido lineal con candidatos de crominancia sobre una starless (.npy): NoiseX con la fuerza de luminancia fija y
varias de color. Mide el ruido de luminancia del cielo y el de color (σ de R−G y B−G en el cielo y en un trozo del bulbo
de M31, paso alto 8 px), frente al original. Deja cada candidato en .npy.
Uso: py -3.12 ruido_croma.py starless.npy carpeta '[[nombre, [[lum, color], ...]], ...]'"""
import json
import os
import sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "sas", "herramientas"))
import rc  # noqa: E402
import cielo  # noqa: E402
import medidas as M  # noqa: E402

_op0 = rc._opciones


def _opciones(producto, op):
    """--denoise y --denoise-color chocan en rc-astro: luminancia y color por bandas (alta y baja frecuencia)."""
    if producto == "nxt" and op.get("color") is not None:
        lum, col = float(op["denoise"]), float(op["color"])
        return ["--dihf", f"{lum:g}", "--dilf", f"{lum:g}", "--dchf", f"{col:g}", "--dclf", f"{col:g}"]
    return _op0(producto, op)


rc._opciones = _opciones
p = np.load(sys.argv[1]).astype(np.float32)
out = sys.argv[2]
cands = json.loads(sys.argv[3])
sk = (slice(80, 800), slice(5300, 6100))
bul = (slice(2047 + 150, 2047 + 350), slice(3022 - 400, 3022 - 100))


def mad(x):
    return 1.4826 * float(np.median(np.abs(x - np.median(x))))


def hp(x):
    return x - cielo._blur3(x, 8)


def medir(q):
    L = M.lum(q)
    r = {"ruido_lum_cielo": mad(hp(L[sk]))}
    for z, s in (("cielo", sk), ("bulbo", bul)):
        r["croma_" + z] = (mad(hp(q[0][s] - q[1][s])) + mad(hp(q[2][s] - q[1][s]))) / 2
        r["lum_" + z] = mad(hp(L[s]))
    return r


m0 = medir(p)
print("ORIGINAL", json.dumps({k: round(v, 8) for k, v in m0.items()}))
for nom, pasos in cands:
    q = p
    for lum, col in pasos:
        q = rc.correr(q, "nxt", denoise=lum, color=col)
    m = medir(q)
    rel = {k: round(m[k] / m0[k], 3) for k in m}
    print("CANDIDATO", json.dumps({"id": nom, **rel}, ensure_ascii=False), flush=True)
    np.save(os.path.join(out, "ruido_%s.npy" % nom), q.astype(np.float32))
