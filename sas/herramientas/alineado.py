# Alineado fino para el apilado propio: de la transformación inicial (semejanza, la de astroalign) a un modelo ajustado
# con TODAS las estrellas emparejadas, con distorsión si hace falta.
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# astroalign da giro, escala y traslación con unas decenas de estrellas. Con eso se emparejan todas las estrellas de la
# toma con las de la referencia (miles) y se ajusta por mínimos cuadrados robustos el modelo que se pida:
#   'semejanza' (4 parámetros), 'afin' (6), 'homografia' (8), 'poli2' (12), 'poli3' (20), 'poli4' (30).
# El modelo va de la toma a la referencia: (x, y) toma → (u, v) referencia, como la matriz de warpAffine. Para
# interpolar hace falta el inverso (para cada píxel de salida, de dónde sale): Modelo.mapa_inverso() lo da para cv2.remap
# ajustando el mismo tipo de modelo en sentido contrario con las mismas estrellas.
# Solo numpy (y OpenCV para el mapa).

import math

import numpy as np

import medidor_psf as MP

MODELOS = ("semejanza", "afin", "homografia", "poli2", "poli3", "poli4")


def _terminos(x, y, grado):
    cols = [np.ones_like(x)]
    for g in range(1, grado + 1):
        for k in range(g + 1):
            cols.append(x ** (g - k) * y ** k)
    return np.stack(cols, 1)


class Modelo:
    """Transformación (x, y) → (u, v). Coordenadas normalizadas por dentro (centro y medio lado de la imagen) para que
    el ajuste polinómico esté bien condicionado."""

    def __init__(self, tipo, forma):
        if tipo not in MODELOS:
            raise ValueError(f"modelo {tipo!r}: {', '.join(MODELOS)}")
        self.tipo = tipo
        h, w = forma
        self.c = np.array([w / 2.0, h / 2.0])
        self.s = max(h, w) / 2.0
        self.p = None

    def _n(self, xy):
        return (np.asarray(xy, np.float64) - self.c) / self.s

    def ajustar(self, xy, uv, pesos=None):
        a, b = self._n(xy), self._n(uv)
        x, y = a[:, 0], a[:, 1]
        wt = np.ones(len(a)) if pesos is None else np.sqrt(np.asarray(pesos, np.float64))
        if self.tipo == "semejanza":
            # u = p0·x − p1·y + p2 ; v = p1·x + p0·y + p3
            A = np.zeros((2 * len(a), 4))
            A[0::2] = np.stack([x, -y, np.ones_like(x), np.zeros_like(x)], 1)
            A[1::2] = np.stack([y, x, np.zeros_like(x), np.ones_like(x)], 1)
            ww = np.repeat(wt, 2)
            self.p, *_ = np.linalg.lstsq(A * ww[:, None], b.ravel() * ww, rcond=None)
        elif self.tipo == "homografia":
            # (h0 x + h1 y + h2) / (h6 x + h7 y + 1): lineal en h multiplicando por el denominador; dos vueltas con el
            # peso 1/denominador para que el residuo sea el de la imagen
            den = np.ones(len(a))
            for _ in range(3):
                A = np.zeros((2 * len(a), 8))
                A[0::2] = np.stack([x, y, np.ones_like(x), 0 * x, 0 * x, 0 * x, -b[:, 0] * x, -b[:, 0] * y], 1)
                A[1::2] = np.stack([0 * x, 0 * x, 0 * x, x, y, np.ones_like(x), -b[:, 1] * x, -b[:, 1] * y], 1)
                ww = np.repeat(wt / den, 2)
                self.p, *_ = np.linalg.lstsq(A * ww[:, None], b.ravel() * ww, rcond=None)
                den = self.p[6] * x + self.p[7] * y + 1.0
        else:
            g = {"afin": 1, "poli2": 2, "poli3": 3, "poli4": 4}[self.tipo]
            P = _terminos(x, y, g)
            self.p, *_ = np.linalg.lstsq(P * wt[:, None], b * wt[:, None], rcond=None)
        return self

    def aplicar(self, xy):
        a = self._n(xy)
        x, y = a[:, 0], a[:, 1]
        if self.tipo == "semejanza":
            p = self.p
            o = np.stack([p[0] * x - p[1] * y + p[2], p[1] * x + p[0] * y + p[3]], 1)
        elif self.tipo == "homografia":
            p = self.p
            den = p[6] * x + p[7] * y + 1.0
            o = np.stack([(p[0] * x + p[1] * y + p[2]) / den, (p[3] * x + p[4] * y + p[5]) / den], 1)
        else:
            g = {"afin": 1, "poli2": 2, "poli3": 3, "poli4": 4}[self.tipo]
            o = _terminos(x, y, g) @ self.p
        return o * self.s + self.c

    def matriz_afin(self):
        """Matriz 2×3 (la de warpAffine) de la parte lineal en el centro de la imagen: giro y escala para los informes."""
        e = 1.0
        c = self.c[None]
        o = self.aplicar(np.concatenate([c, c + [[e, 0]], c + [[0, e]]]))
        M = np.zeros((2, 3))
        M[:, 0] = (o[1] - o[0]) / e
        M[:, 1] = (o[2] - o[0]) / e
        M[:, 2] = o[0] - M[:, :2] @ self.c
        return M


def refinar(pos_toma, pos_ref, M0, forma, modelo="poli3", tol=(3.0, 1.5, 1.0), min_pares=40, pesos_toma=None):
    """De la matriz inicial M0 (2×3, toma → referencia, la de astroalign) al modelo ajustado con todas las estrellas.
    pos_* son (n, 2) y, x (las de medir_psf con detalle). Empareja con M0, ajusta, vuelve a emparejar con el modelo y
    tolerancia menor, y así las vueltas de 'tol'. Fuera los pares a más de 4 sigmas. Si hay pocas estrellas para el
    modelo pedido baja a uno más simple. Devuelve (Modelo directo, Modelo inverso, informe)."""
    a = np.asarray(pos_toma, np.float64)[:, ::-1]            # x, y
    b = np.asarray(pos_ref, np.float64)[:, ::-1]
    M0 = np.asarray(M0, np.float64)[:2]
    pred = a @ M0[:, :2].T + M0[:, 2]
    orden = list(MODELOS)
    tipo = modelo
    params = {"semejanza": 4, "afin": 6, "homografia": 8, "poli2": 12, "poli3": 20, "poli4": 30}
    mod = None
    for t in tol:
        ia, ib = MP._emparejar(b[:, ::-1], pred[:, ::-1], t)      # índices en ref y en toma
        while tipo != "semejanza" and len(ia) < max(min_pares, 6 * params[tipo]):
            tipo = orden[orden.index(tipo) - 1]
        if len(ia) < 6:
            raise RuntimeError(f"solo {len(ia)} estrellas emparejadas")
        sel = np.ones(len(ia), bool)
        for _ in range(3):
            mod = Modelo(tipo, forma).ajustar(a[ib][sel], b[ia][sel])
            e = mod.aplicar(a[ib]) - b[ia]
            sg = 1.4826 * np.median(np.abs(e - np.median(e, 0)), 0)
            sel = (np.abs(e) < 4 * np.maximum(sg, 0.02)).all(1)
        pred = mod.aplicar(a)
    inv = Modelo(tipo, forma).ajustar(b[ia][sel], a[ib][sel])
    e = (mod.aplicar(a[ib]) - b[ia])[sel]
    rob = lambda v: float(1.4826 * np.median(np.abs(v - np.median(v))))
    M = mod.matriz_afin()
    info = {"modelo": tipo, "pares": int(sel.sum()), "residuo_px": round(float(np.hypot(rob(e[:, 0]), rob(e[:, 1]))), 4),
            "giro_grados": round(math.degrees(math.atan2(M[1, 0], M[0, 0])), 3),
            "escala": round(float(math.sqrt(abs(np.linalg.det(M[:, :2])))), 5),
            "desplazamiento_px": [round(float(M[0, 2] + M[0, 0] * mod.c[0] + M[0, 1] * mod.c[1] - mod.c[0]), 2),
                                  round(float(M[1, 2] + M[1, 0] * mod.c[0] + M[1, 1] * mod.c[1] - mod.c[1]), 2)]}
    info["_pares"] = (ib[sel], ia[sel])
    # la mejor matriz 2×3 con las mismas estrellas: para quien solo admite una matriz (drizzle) y para los informes
    info["M_afin"] = Modelo("afin", forma).ajustar(a[ib][sel], b[ia][sel]).matriz_afin()
    return mod, inv, info


def mapa_inverso(inv, forma_salida, x0=0, y0=0, paso=16):
    """Mapas (map_x, map_y) float32 para cv2.remap: para cada píxel de la salida (rejilla de la referencia, desde x0, y0),
    su posición en la toma. El modelo se evalúa en una rejilla cada 'paso' px y se interpola LINEALMENTE: los modelos
    son suaves (error < 0,0001 px con poli4) y cuesta 250 veces menos que evaluarlos en cada píxel. Ojo: el bicúbico
    de OpenCV (a = −0,75) NO reproduce una rampa lineal: deja un diente de sierra de ±0,76 px con pendiente 1 y
    paso 16 (29-dic: estropeaba todos los alineados refinados). La rejilla va en los centros de bloque, con un bloque
    de margen, que es donde cv2.resize es exacto."""
    import cv2
    h, w = forma_salida
    ny, nx = -(-h // paso) + 2, -(-w // paso) + 2
    gx = (np.arange(nx) - 1) * paso + (paso - 1) / 2.0
    gy = (np.arange(ny) - 1) * paso + (paso - 1) / 2.0
    X, Y = np.meshgrid(gx + x0, gy + y0)
    o = inv.aplicar(np.stack([X.ravel(), Y.ravel()], 1)).reshape(ny, nx, 2)
    out = []
    for k in range(2):
        g = cv2.resize(np.ascontiguousarray(o[:, :, k]), (nx * paso, ny * paso), interpolation=cv2.INTER_LINEAR)
        out.append(np.ascontiguousarray(g[paso:paso + h, paso:paso + w], np.float32))
    return out[0], out[1]
