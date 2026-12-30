"""Recorte de bordes (debil.marco_final), exportación TIF 16 bit + JPG y comparación con la final de M31_HDR_v2.
Uso: py -3.12 exportar_comparar.py final_sin_recorte.npy carpeta_salida nombre referencia.tif"""
import json
import os
import sys

import numpy as np
import tifffile
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import debil  # noqa: E402
import medidas as M  # noqa: E402

F = np.load(sys.argv[1]).astype(np.float32)
out, nombre, ref = sys.argv[2], sys.argv[3], sys.argv[4]
mf = debil.marco_final(F)
x0, y0, x1, y1 = mf["rect"]
Fc = np.ascontiguousarray(F[:, y0:y1, x0:x1])
a = np.moveaxis(Fc, 0, -1)
tifffile.imwrite(os.path.join(out, nombre + ".tif"), (np.clip(a, 0, 1) * 65535 + 0.5).astype(np.uint16),
                 photometric="rgb", compression="zlib")
Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)).save(os.path.join(out, nombre + ".jpg"), quality=92)


def medir(p):
    C, H, W = p.shape
    L = M.lum(p)
    c = M.cielo(p)
    # núcleo: pico de la luminancia suavizada
    B = M.suave(L[::4, ::4], 8)
    cy, cx = np.unravel_index(np.argmax(B), B.shape)
    cy, cx = cy * 4, cx * 4
    yy, xx = np.ogrid[:H, :W]
    r2 = (yy - cy) ** 2 + (xx - cx) ** 2
    nuc = r2 < 120 ** 2
    z = M.zonas_objeto_cielo(p)
    br = z["obj_px"] & (r2 > (W / 12) ** 2)
    S = M.saturacion(p)
    med = [float(np.median(p[k][nuc])) for k in range(3)]
    return {"tamano": [W, H], "cielo": c["cielo"], "cielo_rgb": [round(float(v), 4) for v in M.cielo_por_canal(p, c["_celdas"])],
            "ruido_rel_cielo": c["ruido_rel"], "negros_pct_rgb": [round(100.0 * float((p[k] <= 1e-4).mean()), 4) for k in range(3)],
            "quemados_pct": M.recortes(p)["altos_pct"], "pico_nucleo": round(float(L[nuc].max()), 4),
            "meseta_nucleo_px": round(float(np.sqrt(((L >= 0.95) & nuc).sum() / np.pi)), 1),
            "color_nucleo_R/G_B/G": [round(med[0] / med[1], 3), round(med[2] / med[1], 3)],
            "mediana_brazos": round(float(np.median(L[br])), 4), "sat_brazos": round(float(np.median(S[br])), 4),
            "sat_nucleo": round(float(np.median(S[nuc])), 4),
            "contraste_brazos_ruido": round(M.contraste_local(L, br, r=16) / max(c["ruido"], 1e-9), 2)}


R = tifffile.imread(ref)
R = np.moveaxis(R, -1, 0).astype(np.float32) / (65535.0 if R.dtype == np.uint16 else 255.0)
res = {"recorte": mf, "v1d": medir(Fc), "HDR_v2": medir(np.ascontiguousarray(R[:3]))}
print(json.dumps(res, ensure_ascii=False, indent=1))
