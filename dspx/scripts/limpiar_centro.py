"""Quita los puntitos de la capa de estrellas en el centro del bulbo de M31 y recombina en screen.
En r < 50 px hay 19 picos (2,4 por kpx², frente a 0,8–1,6 alrededor): son el propio núcleo, de perfil empinado, tomado
por estrellas al separar dentro de la máscara (estrellas_nucleo.py detecta desde r ≥ 20 px). Con el arcsinh fuerte de la
capa (p90 0,30) salen como un racimo de puntos. La luz del núcleo ya está en la starless. La capa se apaga con una
rampa suave: 0 en r < 50 px y 1 desde 90 px.
Uso: py -3.12 limpiar_centro.py starless_estirada.xisf estrellas_estiradas.xisf salida.npy"""
import sys

import numpy as np
import xisf


def load(f):
    return np.array(np.moveaxis(xisf.XISF.read(f), -1, 0), dtype=np.float32, copy=True)


S, E = load(sys.argv[1]), load(sys.argv[2])
cy, cx, r0, r1 = 2047, 3022, 50.0, 90.0
y0, y1, x0, x1 = cy - 100, cy + 100, cx - 100, cx + 100
yy, xx = np.mgrid[y0:y1, x0:x1]
t = np.clip((np.hypot(yy - cy, xx - cx) - r0) / (r1 - r0), 0, 1)
E[:, y0:y1, x0:x1] *= (t * t * (3 - 2 * t))[None]
F = 1 - (1 - S) * (1 - E)
np.save(sys.argv[3], F.astype(np.float32))
print("hecho")
