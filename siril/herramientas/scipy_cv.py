"""Lo poco de scipy que usa la HDR propia (hdr_nucleo.py), con OpenCV y numpy: la venv de Siril no trae scipy y no se
instala nada (17 dic 2026). Misma interfaz que scipy.ndimage / scipy.spatial en lo que se usa:
median_filter(x, size), distance_transform_edt(m), label(m), find_objects(lab) y cKDTree(p).query_ball_point(q, r).
Diferencias: median_filter replica el borde (scipy lo refleja); distance_transform_edt con la máscara exacta de OpenCV
(DIST_MASK_PRECISE)."""
import numpy as np

import cv2


def median_filter(x, size=5):
    x = np.ascontiguousarray(x, np.float32)
    k = int(size)
    if k in (3, 5):
        return cv2.medianBlur(x, k)
    from numpy.lib.stride_tricks import sliding_window_view
    r = k // 2
    return np.median(sliding_window_view(np.pad(x, r, mode="symmetric"), (k, k)), axis=(-2, -1)).astype(np.float32)


def distance_transform_edt(m):
    """Distancia euclídea de cada píxel distinto de 0 al 0 más cercano (como scipy)."""
    u = np.ascontiguousarray(np.asarray(m) != 0, np.uint8)
    if not u.any():
        return np.zeros(u.shape, np.float64)
    if u.all():                         # sin ceros: scipy da la distancia al borde de fuera; aquí, infinito práctico
        return np.full(u.shape, float(np.hypot(*u.shape)), np.float64)
    return cv2.distanceTransform(u, cv2.DIST_L2, cv2.DIST_MASK_PRECISE).astype(np.float64)


def label(m):
    """Componentes conexas con vecindad 4 (la de scipy por defecto). Devuelve (etiquetas int32, número)."""
    u = np.ascontiguousarray(np.asarray(m) != 0, np.uint8)
    n, lab = cv2.connectedComponents(u, connectivity=4, ltype=cv2.CV_32S)
    return lab, int(n) - 1


def find_objects(lab):
    """Caja (slice_y, slice_x) de cada etiqueta 1..máx; None para las que no están."""
    lab = np.asarray(lab)
    n = int(lab.max()) if lab.size else 0
    if n <= 0:
        return []
    ys, xs = np.nonzero(lab)
    v = lab[ys, xs]
    y0 = np.full(n + 1, np.iinfo(np.int64).max); y1 = np.full(n + 1, -1)
    x0 = np.full(n + 1, np.iinfo(np.int64).max); x1 = np.full(n + 1, -1)
    np.minimum.at(y0, v, ys); np.maximum.at(y1, v, ys)
    np.minimum.at(x0, v, xs); np.maximum.at(x1, v, xs)
    return [(slice(int(y0[i]), int(y1[i]) + 1), slice(int(x0[i]), int(x1[i]) + 1)) if y1[i] >= 0 else None
            for i in range(1, n + 1)]


class cKDTree:
    """Sólo query_ball_point de un punto: índices a distancia ≤ r (rejilla de celdas de lado r)."""

    def __init__(self, p):
        self.p = np.asarray(p, np.float64).reshape(-1, 2)
        self._lado = None

    def query_ball_point(self, q, r):
        q = np.asarray(q, np.float64)
        r = float(r)
        if self._lado != r:
            self._lado = r
            celda = np.floor(self.p / max(r, 1e-9)).astype(np.int64)
            self._celdas = {}
            for i, c in enumerate(map(tuple, celda)):
                self._celdas.setdefault(c, []).append(i)
        cy, cx = (int(np.floor(v / max(r, 1e-9))) for v in q)
        cand = [i for dy in (-1, 0, 1) for dx in (-1, 0, 1) for i in self._celdas.get((cy + dy, cx + dx), ())]
        if not cand:
            return []
        c = np.asarray(cand)
        d = np.hypot(*(self.p[c] - q).T)
        return [int(i) for i in c[d <= r]]
