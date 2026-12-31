"""Recorte de bordes (debil.marco_final), exportación TIF 16 bit + JPG y medidas de la final; si se da, también las de una
imagen de referencia del mismo objeto.
Uso: python exportar_comparar.py final_sin_recorte.npy carpeta_salida nombre [referencia.tif]"""
import json
import os
import sys

import numpy as np
import tifffile
from PIL import Image

import comun
import debil
import medidas as M

if len(sys.argv) < 4:
    sys.exit(__doc__)
F = np.load(sys.argv[1]).astype(np.float32)
out, nombre = sys.argv[2], sys.argv[3]
mf = debil.marco_final(F)
x0, y0, x1, y1 = mf["rect"]
Fc = np.ascontiguousarray(F[:, y0:y1, x0:x1])
a = np.clip(np.moveaxis(np.broadcast_to(Fc, (3,) + Fc.shape[1:]), 0, -1), 0, 1)
tifffile.imwrite(os.path.join(out, nombre + ".tif"), (a * 65535 + 0.5).astype(np.uint16), photometric="rgb", compression="zlib")
Image.fromarray((a * 255 + 0.5).astype(np.uint8)).save(os.path.join(out, nombre + ".jpg"), quality=92)


def medir(p):
    Z = comun.Zonas(p)
    c, L, S = Z.z["medidas"], Z.L, M.saturacion(p)
    med = [float(np.median(k[Z.nucleo])) for k in p]
    m = {"tamano": [Z.W, Z.H], "cielo": c["cielo"], "ruido_rel_cielo": c["ruido_rel"],
         "cielo_canal": [round(float(v), 4) for v in M.cielo_por_canal(p, c["_celdas"])],
         "negros_pct_canal": [round(100.0 * float((k <= 1e-4).mean()), 4) for k in p],
         "quemados_pct": M.recortes(p)["altos_pct"], "centro": [Z.cx, Z.cy],
         "pico_centro": round(float(L[Z.nucleo].max()), 4),
         "meseta_centro_px": round(float(np.sqrt(((L >= 0.95) & Z.nucleo).sum() / np.pi)), 1),
         "mediana_objeto": round(float(np.median(L[Z.objeto])), 4), "sat_objeto": round(float(np.median(S[Z.objeto])), 4),
         "sat_centro": round(float(np.median(S[Z.nucleo])), 4),
         "contraste_objeto_ruido": round(M.contraste_local(L, Z.objeto, r=16) / max(c["ruido"], 1e-9), 2)}
    if len(med) == 3:
        m["color_centro_R/G_B/G"] = [round(med[0] / max(med[1], 1e-6), 3), round(med[2] / max(med[1], 1e-6), 3)]
    return m


res = {"recorte": mf, "final": medir(Fc)}
if len(sys.argv) > 4:
    R = tifffile.imread(sys.argv[4])
    R = np.moveaxis(R if R.ndim == 3 else R[..., None], -1, 0)[:3]
    esc = np.iinfo(R.dtype).max if R.dtype.kind == "u" else 1.0
    res["referencia"] = medir(np.ascontiguousarray(R, dtype=np.float32) / np.float32(esc))
print(json.dumps(res, ensure_ascii=False, indent=1, default=float))
