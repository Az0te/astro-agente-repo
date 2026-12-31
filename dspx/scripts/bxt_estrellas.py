"""Capa de estrellas más compacta: BlurX (sólo estrellas, no estelar 0) sobre el lineal antes de separar, StarNet2,
capa = BXT − sin estrellas, y R/B alineados con G (alinear_canales.py). StarNet2 se busca solo; si no aparece, su ruta va
en la variable STARNET2_EXE.
Uso: python bxt_estrellas.py lineal.xisf carpeta fuerza [fuerza...]"""
import os
import subprocess
import sys

import numpy as np

import comun
import rc

if len(sys.argv) < 4:
    sys.exit(__doc__)
P = comun.leer_xisf(sys.argv[1])
for f in sys.argv[3:]:
    q = rc.correr(P, "bxt", stars=float(f), nonstellar=0.0)
    ruta = os.path.join(sys.argv[2], "estrellas_bxt%03d.npy" % round(100 * float(f)))
    np.save(ruta, np.clip(q - comun.starnet(q), 0, 1).astype(np.float32))
    if P.shape[0] == 3:
        subprocess.run([sys.executable, os.path.join(comun.AQUI, "alinear_canales.py"), ruta,
                        ruta.replace(".npy", "_alin.npy")], check=True)
    print("HECHO", ruta, flush=True)
