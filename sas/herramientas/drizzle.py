# SetiAstroPilot — drizzle propio para apilarCandidatos (×1 Bayer drizzle en OSC, ×2 con submuestreo).
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# Variable-Pixel Linear Reconstruction (Fruchter y Hook 2002) con núcleo cuadrado alineado con los ejes («turbo»):
# cada píxel de entrada se lleva con la transformación del alineado (la misma matriz 2×3 que usa warpAffine) a la
# rejilla de salida, encogido a 'pixfrac' de su lado, y reparte su valor entre los píxeles de salida que toca en
# proporción al área que comparte con ellos. En OSC cada fotosito va sólo a su canal (Bayer drizzle): no hay debayer,
# así que no hay color interpolado; los huecos de cada canal los rellenan las otras tomas gracias al dithering.
# La salida es la media ponderada (valor por área): conserva el brillo superficial, como el drizzle de Siril.
# Rechazo: cada píxel de entrada se compara con el apilado normal ganador (misma normalización) en la toma alineada
# de escala 1; se descartan los que se apartan más de k·σ de la toma (satélites, rayos, calientes que queden).
# Sin SASpro: solo numpy; se prueba con datos sintéticos.
# Con numba (viene dentro de SASpro) el depósito va compilado y en paralelo, como el drizzle de Siril
# (cdrizzlebox.c, núcleo «turbo»): la toma se parte en franjas de filas cuyas huellas en la salida no se tocan, y
# se procesan a la vez las franjas pares y después las impares. Mismo resultado que la ruta numpy (salvo redondeo
# de float32). Sin numba, la ruta numpy de siempre.

import numpy as np

try:
    import numba as _nb
except Exception:                                    # pragma: no cover - sin numba, ruta numpy
    _nb = None

PATRONES = ("RGGB", "BGGR", "GRBG", "GBRG")


def canal_bayer(patron, h, w):
    """Índice de canal (0 R, 1 G, 2 B) de cada píxel del mosaico."""
    patron = (patron or "RGGB").upper()
    if patron not in PATRONES:
        raise ValueError(f"Patrón Bayer {patron!r} no soportado ({', '.join(PATRONES)}).")
    m = np.empty((h, w), np.uint8)
    for j, letra in enumerate(patron):
        m[j // 2::2, j % 2::2] = "RGB".index(letra)
    return m


def dithering(matrices, osc, h, w):
    """Desplazamientos de las tomas (centro de la imagen llevado con la transformación de cada una) y ocupación de las
    posiciones subpíxel en una rejilla 4×4: del periodo Bayer (2 px) en OSC, del píxel en mono."""
    if len(matrices) < 3:
        return {"tomas": len(matrices), "ocupacion": 0.0, "amplitud_px": 0.0, "suficiente": False,
                "nota": "menos de 3 tomas"}
    c = np.array([w / 2.0, h / 2.0, 1.0])
    xy = np.array([np.asarray(M, float)[:2] @ c - c[:2] for M in matrices])
    per = 2.0 if osc else 1.0
    celdas = {(int(a), int(b)) for a, b in np.floor(np.mod(xy, per) / per * 4).clip(0, 3)}
    ocup = len(celdas) / 16
    amp = float(np.percentile(np.hypot(*(xy - np.median(xy, axis=0)).T), 90))
    ok = len(xy) >= 15 and ocup >= 0.5
    return {"tomas": int(len(xy)), "ocupacion": round(ocup, 2), "amplitud_px": round(amp, 1), "suficiente": ok,
            "nota": ("posiciones subpíxel bien repartidas" if ok else
                     f"{'pocas tomas (<15)' if len(xy) < 15 else 'posiciones subpíxel poco repartidas (¿sin dithering?)'}: "
                     "el drizzle dejaría huecos o motivos de rejilla")}


class Drizzle:
    """Acumulador. salida (c, H·escala, W·escala). add() una toma cada vez; resultado() la media y la cobertura."""

    def __init__(self, c, h, w, escala=1.0, pixfrac=1.0, tesela=512):
        self.c, self.escala, self.pixfrac, self.tesela = c, float(escala), float(pixfrac), int(tesela)
        self.H, self.W = int(round(h * self.escala)), int(round(w * self.escala))
        self.num = np.zeros((c, self.H, self.W), np.float32)
        self.den = np.zeros((c, self.H, self.W), np.float32)
        self.hd = 0.5 * self.pixfrac * self.escala          # medio lado de la gota en píxeles de salida
        self.rapido = True                                  # numba si está; False fuerza la ruta numpy
        self.aviso = None
        if not 0 < self.hd <= 1.5:
            raise ValueError("pixfrac × escala debe estar entre 0 y 3")

    def add(self, datos, M, canal=None, peso=1.0, normalizar=None, rechazo=None):
        """datos (h, w): toma calibrada sin interpolar (mosaico CFA o un plano mono).
        M: matriz 2×3 toma → referencia (la de warpAffine). canal: (h, w) uint8 con el canal de cada píxel (OSC) o None
        (todo al canal 0). normalizar: lista por canal de (s, m0, m1) → (v − m0)·s + m1. rechazo: (c, h_ref, w_ref) bool
        en la rejilla de referencia a escala 1 (True = descartar). Devuelve el nº de píxeles rechazados."""
        datos = np.asarray(datos, np.float32)
        h, w = datos.shape
        M = np.asarray(M, np.float64)[:2]
        if _nb is not None and self.rapido:
            try:
                return _add_numba(self, datos, M, canal, peso, normalizar, rechazo)
            except Exception as ex:                     # numba de SASpro sin compilar o sin caché: ruta numpy
                self.rapido = False
                self.aviso = f"drizzle numba no disponible ({type(ex).__name__}: {ex}); ruta numpy"
                if self.num.any() or self.den.any():
                    raise
        t = self.tesela
        rech_total = 0
        for y0 in range(0, h, t):
            for x0 in range(0, w, t):
                rech_total += self._tesela(datos, M, canal, peso, normalizar, rechazo, y0, min(h, y0 + t), x0, min(w, x0 + t))
        return rech_total

    def _tesela(self, datos, M, canal, peso, normalizar, rechazo, y0, y1, x0, x1):
        yy, xx = np.mgrid[y0:y1, x0:x1]
        xx = xx.ravel().astype(np.float64)
        yy = yy.ravel().astype(np.float64)
        v = datos[y0:y1, x0:x1].ravel()
        ch = canal[y0:y1, x0:x1].ravel().astype(np.int64) if canal is not None else np.zeros(v.size, np.int64)
        u = M[0, 0] * xx + M[0, 1] * yy + M[0, 2]           # centro del píxel en la referencia (convenio de OpenCV)
        q = M[1, 0] * xx + M[1, 1] * yy + M[1, 2]
        ok = np.isfinite(v)
        if normalizar is not None:
            s = np.array([n[0] for n in normalizar], np.float32)
            m0 = np.array([n[1] for n in normalizar], np.float32)
            m1 = np.array([n[2] for n in normalizar], np.float32)
            v = (v - m0[ch]) * s[ch] + m1[ch]
        rech = 0
        if rechazo is not None:
            ri = np.rint(q).astype(np.int64)
            rj = np.rint(u).astype(np.int64)
            dentro = (ri >= 0) & (ri < rechazo.shape[1]) & (rj >= 0) & (rj < rechazo.shape[2])
            malo = np.zeros(v.size, bool)
            malo[dentro] = rechazo[ch[dentro], ri[dentro], rj[dentro]]
            rech = int((malo & ok).sum())
            ok &= ~malo
        e = self.escala
        U = (u + 0.5) * e - 0.5                             # a la rejilla de salida (centros de píxel enteros)
        Q = (q + 0.5) * e - 0.5
        hd = self.hd
        ok &= (U + hd > -0.5) & (U - hd < self.W - 0.5) & (Q + hd > -0.5) & (Q - hd < self.H - 0.5)
        if not ok.any():
            return rech
        U, Q, v, ch = U[ok], Q[ok], v[ok], ch[ok]
        jx0 = np.floor(U - hd + 0.5).astype(np.int64)
        jy0 = np.floor(Q - hd + 0.5).astype(np.int64)
        area = (2 * hd) ** 2
        n_lado = int(np.ceil(2 * hd)) + 1
        ox = []
        oy = []
        for k in range(n_lado):
            jx = jx0 + k
            jy = jy0 + k
            ox.append((jx, np.clip(np.minimum(U + hd, jx + 0.5) - np.maximum(U - hd, jx - 0.5), 0, None)))
            oy.append((jy, np.clip(np.minimum(Q + hd, jy + 0.5) - np.maximum(Q - hd, jy - 0.5), 0, None)))
        ymin = max(0, int(jy0.min()))
        ymax = min(self.H - 1, int(jy0.max()) + n_lado - 1)
        xmin = max(0, int(jx0.min()))
        xmax = min(self.W - 1, int(jx0.max()) + n_lado - 1)
        if ymax < ymin or xmax < xmin:
            return rech
        bh, bw = ymax - ymin + 1, xmax - xmin + 1
        tam = self.c * bh * bw
        idxs, wts, vals = [], [], []
        base_ch = ch * bh
        for jy, wy in oy:
            for jx, wx in ox:
                wgt = wx * wy
                sel = (wgt > 0) & (jx >= 0) & (jx < self.W) & (jy >= 0) & (jy < self.H)
                if not sel.any():
                    continue
                idxs.append((base_ch[sel] + (jy[sel] - ymin)) * bw + (jx[sel] - xmin))
                wts.append(wgt[sel])
                vals.append(v[sel])
        if not idxs:
            return rech
        idx = np.concatenate(idxs)
        wv = np.concatenate(wts) * (peso / area)
        acc_d = np.bincount(idx, weights=wv, minlength=tam)
        acc_n = np.bincount(idx, weights=wv * np.concatenate(vals), minlength=tam)
        self.num[:, ymin:ymax + 1, xmin:xmax + 1] += acc_n.reshape(self.c, bh, bw).astype(np.float32)
        self.den[:, ymin:ymax + 1, xmin:xmax + 1] += acc_d.reshape(self.c, bh, bw).astype(np.float32)
        return rech

    def resultado(self):
        """(imagen (c, H, W) float32 con NaN donde no cayó nada, % de huecos por canal en la zona común)."""
        with np.errstate(invalid="ignore", divide="ignore"):
            out = np.where(self.den > 0, self.num / np.maximum(self.den, 1e-30), np.nan).astype(np.float32)
        # zona común: donde algún canal tiene datos (los bordes sin solape del alineado no cuentan como huecos)
        alguno = (self.den > 0).any(axis=0)
        mb = alguno.copy()
        b = max(2, int(4 * self.escala))
        mb[:b] = mb[-b:] = False
        mb[:, :b] = mb[:, -b:] = False
        huecos = [round(100.0 * float(((self.den[k] <= 0) & mb).sum()) / max(1, int(mb.sum())), 3) for k in range(self.c)]
        return out, huecos


if _nb is not None:
    @_nb.njit(cache=True, nogil=True)
    def _deposito(datos, M, canal, usa_canal, s, m0, m1, usa_norm, rech, usa_rech, e, hd, num, den, fac, y0, y1):
        """Deposita las filas y0..y1-1 de la toma. Devuelve el nº de píxeles rechazados (finitos)."""
        h, w = datos.shape
        H, W = num.shape[1], num.shape[2]
        n_lado = int(np.ceil(2 * hd)) + 1
        nrech = 0
        for i in range(y0, y1):
            fi = float(i)
            for j in range(w):
                v = datos[i, j]
                if not np.isfinite(v):
                    continue
                ch = canal[i, j] if usa_canal else 0
                fj = float(j)
                u = M[0, 0] * fj + M[0, 1] * fi + M[0, 2]
                q = M[1, 0] * fj + M[1, 1] * fi + M[1, 2]
                if usa_norm:
                    v = (v - m0[ch]) * s[ch] + m1[ch]
                if usa_rech:
                    ri = int(np.rint(q))
                    rj = int(np.rint(u))
                    if ri >= 0 and ri < rech.shape[1] and rj >= 0 and rj < rech.shape[2]:
                        if rech[ch, ri, rj]:
                            nrech += 1
                            continue
                U = (u + 0.5) * e - 0.5
                Q = (q + 0.5) * e - 0.5
                jx0 = int(np.floor(U - hd + 0.5))
                jy0 = int(np.floor(Q - hd + 0.5))
                for ky in range(n_lado):
                    jy = jy0 + ky
                    if jy < 0 or jy >= H:
                        continue
                    wy = min(Q + hd, jy + 0.5) - max(Q - hd, jy - 0.5)
                    if wy <= 0:
                        continue
                    for kx in range(n_lado):
                        jx = jx0 + kx
                        if jx < 0 or jx >= W:
                            continue
                        wx = min(U + hd, jx + 0.5) - max(U - hd, jx - 0.5)
                        if wx <= 0:
                            continue
                        wg = wx * wy * fac
                        num[ch, jy, jx] += wg * v
                        den[ch, jy, jx] += wg
        return nrech


def _franjas(M, h, w, e, hd, n):
    """Corta las filas de la toma en n franjas; vale si las de la misma paridad no comparten píxeles de salida
    (cajas de su huella separadas en x o en y). Si no, menos franjas; con 1 no hay paralelo."""
    while n > 1:
        cortes = np.linspace(0, h, n + 1).astype(int)
        cajas = []
        for a, b in zip(cortes[:-1], cortes[1:]):
            xs = np.array([0, w, 0, w], float)
            ys = np.array([a, a, b, b], float)
            U = ((M[0, 0] * xs + M[0, 1] * ys + M[0, 2]) + 0.5) * e - 0.5
            Q = ((M[1, 0] * xs + M[1, 1] * ys + M[1, 2]) + 0.5) * e - 0.5
            m = hd + 2 * e + 2                       # margen: gota, píxel completo y redondeos
            cajas.append((U.min() - m, U.max() + m, Q.min() - m, Q.max() + m))
        ok = True
        for k in range(len(cajas)):
            for l in range(k + 2, len(cajas), 2):
                a, b = cajas[k], cajas[l]
                if not (a[1] < b[0] or b[1] < a[0] or a[3] < b[2] or b[3] < a[2]):
                    ok = False
                    break
            if not ok:
                break
        if ok:
            return [(int(a), int(b)) for a, b in zip(cortes[:-1], cortes[1:])]
        n //= 2
    return [(0, h)]


_HILOS = None


def _pool():
    global _HILOS
    if _HILOS is None:
        import os
        from concurrent.futures import ThreadPoolExecutor
        _HILOS = ThreadPoolExecutor(max(1, min(16, (os.cpu_count() or 2) - 1)))
    return _HILOS


def _add_numba(dz, datos, M, canal, peso, normalizar, rechazo):
    h, w = datos.shape
    usa_canal = canal is not None
    can = np.ascontiguousarray(canal, np.uint8) if usa_canal else np.zeros((1, 1), np.uint8)
    usa_norm = normalizar is not None
    if usa_norm:
        s = np.array([n[0] for n in normalizar], np.float32)
        m0 = np.array([n[1] for n in normalizar], np.float32)
        m1 = np.array([n[2] for n in normalizar], np.float32)
    else:
        s = m0 = m1 = np.zeros(1, np.float32)
    usa_rech = rechazo is not None
    rech = np.ascontiguousarray(rechazo, np.bool_) if usa_rech else np.zeros((1, 1, 1), np.bool_)
    fac = float(peso) / (2 * dz.hd) ** 2
    pool = _pool()
    nh = pool._max_workers
    fr = _franjas(M, h, w, dz.escala, dz.hd, 2 * nh)
    total = 0
    for par in (0, 1):
        trozos = fr[par::2]
        futs = [pool.submit(_deposito, datos, M, can, usa_canal, s, m0, m1, usa_norm, rech, usa_rech,
                            dz.escala, dz.hd, dz.num, dz.den, fac, a, b) for a, b in trozos]
        total += sum(f.result() for f in futs)
    return total


def mascara_rechazo(alineada, norm, referencia, sigma, k=5.0, rel=0.25):
    """(c, h, w) bool: píxeles de la toma alineada (escala 1, ya normalizada con norm) que se apartan del apilado
    normal más de k·σ + rel·(señal sobre el fondo). rel deja margen en las estrellas, que cambian de toma a toma con el
    seeing; los satélites, rayos y calientes se van muy por encima."""
    c = alineada.shape[0]
    out = np.zeros(alineada.shape, bool)
    for k_ in range(c):
        s, m0, m1 = norm[k_]
        a = (np.asarray(alineada[k_], np.float32) - m0) * s + m1
        r = np.asarray(referencia[k_], np.float32)
        fondo = float(np.nanmedian(r[::8, ::8]))
        lim = k * sigma + rel * np.maximum(r - fondo, 0)
        with np.errstate(invalid="ignore"):
            out[k_] = np.abs(a - r) > lim
    return out
