"""Mide candidatos de ruido guardados como XISF frente a la imagen de partida, con el criterio de ruidoCandidatos, y elige.
Uso: python medir_ruido_archivos.py base.xisf cand1.xisf [cand2.xisf ...]"""
import json
import os
import sys

import comun

if len(sys.argv) < 3:
    sys.exit(__doc__)
R = comun.Ruido(comun.leer_xisf(sys.argv[1]))
res = []
for f in sys.argv[2:]:
    res.append({"id": os.path.basename(f), **R.medir(comun.leer_xisf(f))})
    print("CANDIDATO", json.dumps(res[-1], ensure_ascii=False), flush=True)
mejor = comun.elegir_ruido(res)
print("ELEGIDO", mejor["id"] if mejor else "ninguno cumple")
