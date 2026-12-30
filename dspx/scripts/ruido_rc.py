"""Candidatos de ruido lineal (NoiseXTerminator) sobre una starless, fuera de DSPX: el mismo rc-astro.exe que lanza DSPX,
llamado desde sas/herramientas/rc.py, porque los scripts de DSPX no pueden lanzar RC Astro (mejora 18) y por el MCP cada
candidato pide guardar una copia con tarjeta. Mide como ruidoCandidatos y elige con la regla de Rafael (25 nov 2026):
el que MÁS ruido quita perdiendo < 10 % del detalle de 2–8 px del objeto, sin recortes ni fondo muerto (lineal: no
bajar del 25 % del ruido), prefiriendo residual_estructura ≤ 2. Deja el ganador en salida.npy.
Uso: py -3.12 ruido_rc.py starless.xisf salida.npy [candidatos JSON]
"""
import json
import os
import sys
import time

import numpy as np
import xisf

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "sas", "herramientas"))
import medidas as M  # noqa: E402
import rc  # noqa: E402


def load(f):
    a = xisf.XISF.read(f)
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
sk = (slice(80, 800), slice(5300, 6100))


def mad(x):
    return 1.4826 * float(np.median(np.abs(x - np.median(x))))


def medir(q):
    c = M.cielo(q)
    L = M.lum(q)
    e1 = M.energia_brillante(L, zb, cpx) if zb is not None else None
    perd = max(0.0, 100.0 * (1.0 - e1 / e0)) if e0 and e1 is not None else None
    re_ = M.residual_estructura(L0, L)
    re_obj = M.residual_estructura(L0, L, zona=z["obj_px"]) if z["obj_px"].any() else None
    rc_ = M.recortes(q)
    m = {"ruido_vs_antes": r(c["ruido"] / max(c0["ruido"], 1e-12), 3),
         "ruido_rgb_vs_antes": [r(mad(q[k][sk]) / max(mad(p[k][sk]), 1e-12), 3) for k in range(3)],
         "detalle_perdido_pct": r(perd, 1), "residual_estructura": r(re_, 2), "residual_estructura_objeto": r(re_obj, 2)}
    m["no_cumple"] = []
    if (m["ruido_vs_antes"] or 1) < 0.25:
        m["no_cumple"].append("fondo muerto")
    if rc_["altos_pct"] - rec0["altos_pct"] > 0.01 or rc_["ceros_pct"] - rec0["ceros_pct"] > 0.01:
        m["no_cumple"].append("recortes nuevos")
    m["solo_ruido"] = all(v is None or v <= 2.0 for v in (re_, re_obj))
    if not m["solo_ruido"] and (perd or 0) > 3:
        m["no_cumple"].append("lo quitado tiene estructura y se pierde detalle")
    return m


cands = [("NoiseX 0,3", [0.3]), ("NoiseX 0,5", [0.5]), ("NoiseX 0,7", [0.7]),
         ("NoiseX 0,5 ×2 pasadas", [0.5, 0.5]), ("NoiseX 0,7 ×2 pasadas", [0.7, 0.7])]
if len(sys.argv) > 3:   # lista propia: '[["NoiseX 0,3", [0.3]], ...]'
    cands = [tuple(x) for x in json.loads(sys.argv[3])]
res, imgs = [], {}
for nombre, fuerzas in cands:
    t0 = time.time()
    q = p
    for f in fuerzas:
        q = rc.correr(q, "nxt", denoise=f)
    m = medir(q)
    m["segundos"] = round(time.time() - t0, 1)
    res.append({"id": nombre, "metricas": m})
    imgs[nombre] = q
    print("CANDIDATO", json.dumps({"id": nombre, **m}, ensure_ascii=False), flush=True)
ok = [x for x in res if not x["metricas"]["no_cumple"] and x["metricas"]["detalle_perdido_pct"] is not None
      and x["metricas"]["detalle_perdido_pct"] < 10]
pref = [x for x in ok if x["metricas"]["solo_ruido"]] or ok
mejor = (min(pref, key=lambda x: (round(x["metricas"]["ruido_vs_antes"] / 0.03), x["metricas"]["detalle_perdido_pct"]))
         if pref else None)
if mejor is None and len(sys.argv) > 4 and sys.argv[4] == "forzar":   # elección del usuario fuera del criterio
    mejor = res[0]
    print("FORZADO por el usuario:", mejor["id"], mejor["metricas"]["no_cumple"])
print("ELEGIDO", mejor["id"] if mejor else "ninguno cumple")
if mejor:
    np.save(sys.argv[2], imgs[mejor["id"]])
