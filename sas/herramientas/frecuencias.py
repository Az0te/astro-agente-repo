"""Candidato «nítido» del apilado: combinación por frecuencias con la PSF de cada toma.

Idea (Fourier Burst Accumulation de Delbracio y Sapiro, con la PSF MEDIDA de cada toma en vez de la magnitud del
espectro, y con los pesos por ruido de la coadición óptima de Zackay y Ofek): cada toma es el cielo emborronado por
su propia PSF. En cada frecuencia espacial pesa más la toma que la conserva mejor:

    X(f) = Σ w_i·H_i(f)·Y_i(f) / Σ w_i·H_i(f),    w_i = peso por ruido (1/σ²),  H_i = MTF gaussiana elíptica de la toma.

A baja frecuencia H ≈ 1 y es el promedio de siempre (mismo ruido grueso); a media frecuencia mandan las tomas finas.
No es una deconvolución: X nunca es más nítido que la mejor toma. El SUELO de H corta la ganancia donde ya ninguna
toma tiene señal (ahí todas pesan igual, como en el promedio), que es donde solo se amplificaba ruido.

Medido en LBN 788 (43 tomas, RCD + alineado fino) frente al winsorized con pesos 1/σ²: suelo 0,1 → FWHM −2,3 %, ruido
grueso −0,4 %, ruido por píxel +1 %; suelo 0,05 → −3,0 % y +2,8 %; sin suelo → −3,2 % y +9 %. El peso FWHM⁻⁴ daba
−2,8 % con +4,4 % de ruido en todas las escalas.

Se calcula como corrección del apilado base: X = base + Σ G_i ∗ (Y_i − base), con G_i = w_i·H_i / Σ w·H (Σ G_i = 1).
Así lo que se transforma es casi solo ruido (sin problemas de borde ni de precisión), los píxeles sin dato valen cero
y el rechazo es recortar esa diferencia (satélites, calientes) a k sigmas más una tolerancia en las estrellas.
"""
import math
import numpy as np

try:
    import scipy.fft as _F
    _KW = lambda h: {"workers": h}
except Exception:                                    # sin SciPy: numpy (un hilo, doble precisión)
    _F = np.fft
    _KW = lambda h: {}

_K = 2.0 * math.sqrt(2.0 * math.log(2.0))
SUELO = 0.10


def psf_cov(fwhm, exc, ang):
    """Covarianza (Cxx, Cyy, Cxy) en px² de una PSF gaussiana de FWHM media geométrica, excentricidad y ángulo (°)."""
    q = max(1.0 - float(exc or 0.0) ** 2, 1e-3)
    l1 = (fwhm / _K) ** 2 / math.sqrt(q)
    l2 = (fwhm / _K) ** 2 * math.sqrt(q)
    t = math.radians(float(ang or 0.0))
    c, s = math.cos(t), math.sin(t)
    return l1 * c * c + l2 * s * s, l1 * s * s + l2 * c * c, (l1 - l2) * s * c


def mtf(cov, forma, suelo=0.0):
    """MTF de esa gaussiana en la rejilla de rfft2 de una imagen (h, w), float32, con suelo."""
    h, w = forma
    fy = np.fft.fftfreq(h).astype(np.float32)[:, None]
    fx = np.fft.rfftfreq(w).astype(np.float32)[None, :]
    cxx, cyy, cxy = (np.float32(v) for v in cov)
    e = fx * fx * cxx
    e = e + fy * fy * cyy
    e = e + (fx * fy) * (2 * cxy)
    e *= np.float32(-2 * math.pi ** 2)
    np.exp(e, out=e)
    if suelo:
        np.maximum(e, np.float32(suelo), out=e)
    return e


def _mad(v):
    v = v[np.isfinite(v)]
    if v.size == 0:
        return 0.0, 0.0
    m = float(np.median(v))
    return m, 1.4826 * float(np.median(np.abs(v - m)))


def combinar(leer, n, base, pesos, medir, suelo=SUELO, k=3.0, tol=0.25, hilos=4, latido=None, paralelo=1):
    """leer(i) → toma i alineada y normalizada (c, h, w) float32, NaN donde no hay dato. base: apilado de partida
    (c, h, w), NaN sin dato. pesos: los n pesos por ruido. medir(L) → {"fwhm", "exc", "exc_angulo"} de la luminancia
    de una toma ya alineada (None o sin "fwhm" si no se pudo: esa toma usa la PSF mediana de las demás).
    paralelo: tomas preparadas a la vez en hilos (leer, medir la PSF, recortar y transformar); la suma sigue el orden
    de las tomas, así que el resultado es el mismo que con 1 (31-dic: el paso iba toma a toma y tardaba 3,6 min con 76).
    Devuelve (resultado (c, h, w) float32, info)."""
    base = np.asarray(base, np.float32)
    c, h, w = base.shape
    hay = np.isfinite(base)
    b0 = np.where(hay, base, 0).astype(np.float32)
    fondo = [_mad(base[j, ::8, ::8])[0] for j in range(c)]
    paralelo = max(1, int(paralelo or 1))
    kw = _KW(max(1, int(hilos) // paralelo))
    num = [None] * c
    a1 = np.zeros((h, w // 2 + 1), np.float32)
    fw, covs, pend, cuentas = [], [], [], [0, 0]

    def _espectros(i, a, cov):                       # en un hilo: lo pesado de una toma, sin tocar lo común
        H = mtf(cov, (h, w), suelo)
        H *= np.float32(pesos[i])
        F, rec, tot = [], 0, 0
        for j in range(c):
            d = a[j] - b0[j]
            vale = np.isfinite(d) & hay[j]
            s = _mad(d[::4, ::4][vale[::4, ::4]])[1]
            lim = k * s + tol * np.maximum(b0[j] - fondo[j], 0)
            rec += int((np.abs(d[vale]) > lim[vale]).sum())
            tot += int(vale.sum())
            np.clip(d, -lim, lim, out=d)
            d[~vale] = 0
            f = _F.rfft2(d, **kw)
            f *= H
            F.append(f.astype(np.complex64))
        return H, F, rec, tot

    def _sumar(H, F, rec, tot):                      # en el hilo principal y en el orden de las tomas
        np.add(a1, H, out=a1)
        for j in range(c):
            num[j] = F[j] if num[j] is None else num[j] + F[j]
        cuentas[0] += rec
        cuentas[1] += tot
        if latido:
            latido()

    def _preparar(i):
        a = np.asarray(leer(i), np.float32)
        m = None
        try:
            m = medir(np.nan_to_num(a.mean(0), nan=0.0))
        except Exception:
            m = None
        if not m or not m.get("fwhm"):
            return i, None, None
        cov = psf_cov(m["fwhm"], m.get("exc"), m.get("exc_angulo"))
        return i, (float(m["fwhm"]), cov), _espectros(i, a, cov)

    def _en_orden(fn, idx):                          # resultados en el orden de idx, como mucho paralelo+1 en vuelo
        if paralelo == 1:
            for i in idx:
                yield fn(i)
            return
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(paralelo, thread_name_prefix="frecuencias") as ex:
            vuelo, idx = [], list(idx)
            for i in idx:
                vuelo.append(ex.submit(fn, i))
                if len(vuelo) > paralelo:
                    yield vuelo.pop(0).result()
                    if latido:
                        latido()
            while vuelo:
                yield vuelo.pop(0).result()

    for i, med, res in _en_orden(_preparar, range(n)):
        if med is None:
            pend.append(i)
            continue
        fw.append(med[0])
        covs.append(med[1])
        _sumar(*res)
        del res
    if not covs:
        raise RuntimeError("no se pudo medir la PSF de ninguna toma alineada")
    if pend:
        cov_med = tuple(float(np.median([cv[q] for cv in covs])) for q in range(3))
        for r in _en_orden(lambda i: _espectros(i, np.asarray(leer(i), np.float32), cov_med), pend):
            _sumar(*r)
    out = np.empty_like(base)
    for j in range(c):
        num[j] /= a1
        out[j] = b0[j] + _F.irfft2(num[j], s=(h, w), **kw).astype(np.float32)
        out[j][~hay[j]] = np.nan
        num[j] = None
    info = {"suelo": suelo, "tomas": n, "sin_psf": len(pend), "fwhm_min": round(min(fw), 3),
            "fwhm_mediana": round(float(np.median(fw)), 3), "fwhm_max": round(max(fw), 3),
            "recortado_pct": round(100.0 * cuentas[0] / max(cuentas[1], 1), 3)}
    return out, info
