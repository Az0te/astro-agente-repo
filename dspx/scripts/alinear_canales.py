"""Alinea R y B con G en una capa de estrellas lineal (.npy): mide el desplazamiento de centroide por canal en ~4 000
estrellas, ajusta un plano por componente (la dispersión atmosférica varía suave en el campo) y desplaza R y B con
interpolación cúbica. Sin esto, unas décimas de píxel entre canales dejan un anillo de color a un lado de las estrellas al
estirar conservando el color. Uso: python alinear_canales.py entrada.npy salida.npy"""
import sys
import numpy as np
from scipy.ndimage import map_coordinates

import comun  # noqa: F401  (rutas de los módulos)
import debil

if len(sys.argv) < 3:
    sys.exit(__doc__)
E = np.load(sys.argv[1]).astype(np.float32)
L = E.mean(0)
H, W = L.shape


def cen(a):
    yy, xx = np.mgrid[:a.shape[0], :a.shape[1]]
    a = np.clip(a - np.median(a), 0, None)
    s = a.sum()
    return ((a * yy).sum() / s, (a * xx).sum() / s) if s > 0 else (np.nan, np.nan)


def medir(E):
    ys, xs = debil.picos_estrellas(E.mean(0), kappa=10)
    ok = (ys > 10) & (xs > 10) & (ys < H - 10) & (xs < W - 10)
    ys, xs = ys[ok], xs[ok]
    o = np.argsort(E.mean(0)[ys, xs])[::-1][100:4000]
    R = []
    for k in o:
        s = E[:, ys[k] - 5:ys[k] + 6, xs[k] - 5:xs[k] + 6]
        if s.max() > 0.9:
            continue
        c = [cen(s[i]) for i in range(3)]
        R.append([ys[k] / H - .5, xs[k] / W - .5, c[0][0] - c[1][0], c[0][1] - c[1][1], c[2][0] - c[1][0], c[2][1] - c[1][1]])
    return np.array(R)


R = medir(E)
R = R[np.isfinite(R).all(1)] if len(R) else R
if len(R) < 30:
    sys.exit("Sólo %d estrellas medibles: no hay bastantes para alinear los canales." % len(R))
A = np.stack([np.ones(len(R)), R[:, 1], R[:, 0]], 1)
co = []
for j in range(2, 6):
    z = R[:, j]
    keep = np.ones(len(z), bool)
    for _ in range(4):
        c, *_ = np.linalg.lstsq(A[keep], z[keep], rcond=None)
        r = z - A @ c
        keep = np.abs(r - np.median(r)) < 3 * 1.4826 * np.median(np.abs(r - np.median(r)))
    co.append(c)
print("antes  R-G (dy,dx) %.3f %.3f  B-G %.3f %.3f" % tuple(np.median(R[:, 2:], 0)))
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
X, Y = xx / W - .5, yy / H - .5
out = E.copy()
for ch, (cy, cx) in ((0, (co[0], co[1])), (2, (co[2], co[3]))):
    dy = cy[0] + cy[1] * X + cy[2] * Y
    dx = cx[0] + cx[1] * X + cx[2] * Y
    out[ch] = map_coordinates(E[ch], [yy + dy, xx + dx], order=3, mode="nearest").astype(np.float32)
out = np.clip(out, 0, 1)
R2 = medir(out)
print("despues R-G (dy,dx) %.3f %.3f  B-G %.3f %.3f" % tuple(np.nanmedian(R2[:, 2:], 0)))
np.save(sys.argv[2], out)
