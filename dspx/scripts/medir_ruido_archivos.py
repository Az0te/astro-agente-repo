"""Mide candidatos de ruido guardados como XISF frente a la starless sin ruido, con las medidas de ruidoCandidatos
(sas/herramientas/herramientas.py) y la regla de Rafael (25 nov 2026). Uso:
    py -3.12 medir_ruido_archivos.py base.xisf cand1.xisf [cand2.xisf ...]
"""
import json
import os
import sys

import numpy as np
import xisf

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "sas", "herramientas"))
import medidas as M  # noqa: E402


def load(p):
    a = xisf.XISF.read(p)
    if a.ndim == 3 and a.shape[-1] == 3:
        a = np.moveaxis(a, -1, 0)
    return np.ascontiguousarray(a, dtype=np.float32)


def r(v, n):
    return None if v is None else round(float(v), n)


p = load(sys.argv[1])
c0 = M.cielo(p)
z = M.zonas_objeto_cielo(p)
L0 = M.lum(p)
zb = M.zona_brillante(L0, z)
cpx = z["cielo_px"]
e0 = M.energia_brillante(L0, zb, cpx) if zb is not None else None
rec0 = M.recortes(p)
sky = (slice(80, 800), slice(5300, 6100))


def mad(x):
    return 1.4826 * float(np.median(np.abs(x - np.median(x))))


out = []
for f in sys.argv[2:]:
    q = load(f)
    c = M.cielo(q)
    L = M.lum(q)
    e1 = M.energia_brillante(L, zb, cpx) if zb is not None else None
    perd = max(0.0, 100.0 * (1.0 - e1 / e0)) if e0 and e1 is not None else None
    re_ = M.residual_estructura(L0, L)
    re_obj = M.residual_estructura(L0, L, zona=z["obj_px"]) if z["obj_px"].any() else None
    rc = M.recortes(q)
    m = {"id": os.path.basename(f), "ruido_vs_antes": r(c["ruido"] / max(c0["ruido"], 1e-12), 3),
         "ruido_rgb_vs_antes": [r(mad(q[k][sky]) / max(mad(p[k][sky]), 1e-12), 3) for k in range(3)],
         "detalle_perdido_pct": r(perd, 1), "residual_estructura": r(re_, 2), "residual_estructura_objeto": r(re_obj, 2),
         "recortes_nuevos": bool(rc["altos_pct"] - rec0["altos_pct"] > 0.01 or rc["ceros_pct"] - rec0["ceros_pct"] > 0.01)}
    m["no_cumple"] = []
    if (m["ruido_vs_antes"] or 1) < 0.25:
        m["no_cumple"].append("fondo muerto")
    if m["recortes_nuevos"]:
        m["no_cumple"].append("recortes nuevos")
    m["solo_ruido"] = all(v is None or v <= 2.0 for v in (re_, re_obj))
    if not m["solo_ruido"] and (perd or 0) > 3:
        m["no_cumple"].append("lo quitado tiene estructura y se pierde detalle")
    out.append(m)
    print(json.dumps(m, ensure_ascii=False))
ok = [m for m in out if not m["no_cumple"] and m["detalle_perdido_pct"] is not None and m["detalle_perdido_pct"] < 10]
pref = [m for m in ok if m["solo_ruido"]] or ok
if pref:
    best = min(pref, key=lambda m: (round(m["ruido_vs_antes"] / 0.03), m["detalle_perdido_pct"]))
    print("ELEGIDO", best["id"])
else:
    print("NINGUNO CUMPLE")
