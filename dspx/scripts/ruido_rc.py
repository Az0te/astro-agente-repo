"""Candidatos de ruido lineal (NoiseXTerminator) sobre una imagen sin estrellas, fuera de DSPX: los scripts de DSPX no
pueden lanzar RC Astro. Elige el que MÁS ruido quita perdiendo < 10 % del detalle de 2–8 px del objeto, sin recortes ni
fondo muerto (no bajar del 25 % del ruido), y deja el ganador en salida.npy.
Uso: python ruido_rc.py starless.xisf salida.npy ['[["suave", [0.3]], ["dos pasadas", [0.5, 0.5]]]'] [forzar]
«forzar» guarda el primero de la lista aunque no cumpla (elección del usuario)."""
import json
import sys
import time

import numpy as np

import comun
import rc

if len(sys.argv) < 3:
    sys.exit(__doc__)
p = comun.leer_xisf(sys.argv[1])
R = comun.Ruido(p)
cands = [("NoiseX 0,3", [0.3]), ("NoiseX 0,5", [0.5]), ("NoiseX 0,7", [0.7]),
         ("NoiseX 0,5 ×2 pasadas", [0.5, 0.5]), ("NoiseX 0,7 ×2 pasadas", [0.7, 0.7])]
if len(sys.argv) > 3:
    cands = [tuple(x) for x in json.loads(sys.argv[3])]
res, imgs = [], {}
for nombre, fuerzas in cands:
    t0 = time.time()
    q = p
    for f in fuerzas:
        q = rc.correr(q, "nxt", denoise=f)
    res.append({"id": nombre, **R.medir(q), "segundos": round(time.time() - t0, 1)})
    imgs[nombre] = q
    print("CANDIDATO", json.dumps(res[-1], ensure_ascii=False), flush=True)
mejor = comun.elegir_ruido(res)
if mejor is None and "forzar" in sys.argv[4:]:
    mejor = res[0]
    print("FORZADO por el usuario:", mejor["id"], mejor["no_cumple"])
print("ELEGIDO", mejor["id"] if mejor else "ninguno cumple")
if mejor:
    np.save(sys.argv[2], imgs[mejor["id"]])
