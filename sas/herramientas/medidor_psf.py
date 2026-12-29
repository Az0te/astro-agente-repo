# Medidor de estrellas por ajuste de perfil para el apilado propio (SetiAstroPilot y SirilAstroPilot).
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# Por qué (29-dic-2026): tomas_estrellas._estrellas mide la FWHM con segundos momentos sin pesos en una ventana fija,
# recortando a 0 lo que queda bajo el fondo. Esa medida depende del ruido: con ruido el recorte y las alas pesan de
# una manera y sin él de otra, así que un master (ruido ÷10) salía con 5,8 px de «FWHM» apilando tomas de 2,3. Con
# ella se descartan tomas, se dan pesos y se elige el candidato recomendado. Aquí:
#   medir_psf(L)            → FWHM y excentricidad por momentos ADAPTATIVOS (peso gaussiano con la forma de la propia
#                             estrella, iterado: equivale a ajustar una gaussiana elíptica; no depende del ruido ni de
#                             la ventana), centroide subpíxel, y FWHM y beta de un Moffat ajustado al perfil radial
#                             mediano de todas las estrellas. Global, centro y cuatro esquinas.
#   residuo_alineado(a, b)  → empareja las estrellas de dos imágenes ya alineadas y separa el error de alineado en
#                             parte sistemática (un campo suave: lo que un modelo con distorsión quitaría, y lo que
#                             emborrona el apilado) y parte aleatoria (ruido del centroide, que no emborrona).
# Solo numpy y OpenCV (la venv de Siril no trae scipy).

import math

import numpy as np

import tomas_estrellas as TE

_K = 2.0 * math.sqrt(2.0 * math.log(2.0))            # FWHM = _K · sigma (gaussiana)


def _momentos_adaptativos(W, vueltas=60, tol=1e-3):
    """W (n, k, k): recortes con el fondo local restado, centrados en el pico. Devuelve (cy, cx, Cyy, Cxx, Cxy, A, ...):
    centro respecto al centro del recorte, covarianza de la gaussiana elíptica equivalente, amplitud y convergencia.
    Momentos adaptativos (Bernstein y Jarvis 2002; Hirata y Seljak 2003): los momentos se pesan con una gaussiana de
    covarianza C centrada en c. Para una estrella gaussiana de covarianza T centrada en x0, los momentos pesados dan
    M = (T⁻¹ + C⁻¹)⁻¹ y un centroide desplazado e = M·T⁻¹·(x0 − c). De ahí sale el paso exacto: T = (M⁻¹ − C⁻¹)⁻¹ y
    x0 = c + T·M⁻¹·e; se repite con C = T, c = x0 hasta que no cambie. (Iterar C ← 2·M también llega, pero a la mitad
    de error por vuelta, y con estrellas de 2 px no convergía: se quedaban fuera justo las más finas.)"""
    n, k, _ = W.shape
    med = k // 2
    yy, xx = np.mgrid[-med:med + 1, -med:med + 1].astype(np.float64)
    cy = np.zeros(n)
    cx = np.zeros(n)
    Cyy = np.full(n, 1.5 ** 2)
    Cxx = np.full(n, 1.5 ** 2)
    Cxy = np.zeros(n)
    ok = np.ones(n, bool)
    hecho = np.zeros(n, bool)
    smax = (med / 2.0) ** 2
    for _ in range(vueltas):
        act = ok & ~hecho
        if not act.any():
            break
        i = np.nonzero(act)[0]
        dy = yy[None] - cy[i, None, None]
        dx = xx[None] - cx[i, None, None]
        det = Cyy[i] * Cxx[i] - Cxy[i] ** 2
        q = (Cxx[i, None, None] * dy * dy - 2 * Cxy[i, None, None] * dy * dx + Cyy[i, None, None] * dx * dx) / det[:, None, None]
        g = np.exp(-0.5 * q)
        wi = g * W[i]
        m0 = wi.sum((1, 2))
        bien = m0 > 0
        m0s = np.where(bien, m0, 1.0)
        ey = (wi * dy).sum((1, 2)) / m0s
        ex = (wi * dx).sum((1, 2)) / m0s
        myy = (wi * dy * dy).sum((1, 2)) / m0s - ey * ey
        mxx = (wi * dx * dx).sum((1, 2)) / m0s - ex * ex
        mxy = (wi * dy * dx).sum((1, 2)) / m0s - ey * ex
        mdet = myy * mxx - mxy ** 2
        bien &= (mdet > 1e-6) & (myy > 0) & (mxx > 0)
        mds = np.where(bien, mdet, 1.0)
        # M⁻¹ − C⁻¹ (inversas de 2×2: [[a, b], [b, d]]⁻¹ = [[d, −b], [−b, a]] / det)
        tyy_i = mxx / mds - Cxx[i] / det
        txx_i = myy / mds - Cyy[i] / det
        txy_i = -mxy / mds + Cxy[i] / det
        tdet_i = tyy_i * txx_i - txy_i ** 2
        exacto = bien & (tdet_i > 1e-9) & (tyy_i > 0) & (txx_i > 0)
        tds = np.where(exacto, tdet_i, 1.0)
        nyy = np.where(exacto, txx_i / tds, 2 * myy)          # sin paso exacto (la estrella «mide» más que el peso):
        nxx = np.where(exacto, tyy_i / tds, 2 * mxx)          # C ← 2·M, que ensancha el peso
        nxy = np.where(exacto, -txy_i / tds, 2 * mxy)
        # no más del doble ni menos de la mitad por vuelta
        esc = np.sqrt(np.clip((nyy * nxx - nxy ** 2) / det, 1e-12, None))
        f = np.clip(esc, 0.5, 2.0) / np.maximum(esc, 1e-12)
        nyy, nxx, nxy = nyy * f, nxx * f, nxy * f
        ndet = nyy * nxx - nxy ** 2
        # centro: x0 − c = T·M⁻¹·e
        ay = (mxx * ey - mxy * ex) / mds
        ax = (-mxy * ey + myy * ex) / mds
        sy = nyy * ay + nxy * ax
        sx = nxy * ay + nxx * ax
        paso = np.hypot(sy, sx)
        fp = np.minimum(1.0, 1.0 / np.maximum(paso, 1e-12))
        ncy, ncx = cy[i] + sy * fp, cx[i] + sx * fp
        bien &= (ndet > 1e-4) & (nyy > 0.05) & (nxx > 0.05) & (nyy < smax) & (nxx < smax)
        bien &= (np.abs(ncy) < 3.0) & (np.abs(ncx) < 3.0)
        cambio = (np.abs(nyy - Cyy[i]) + np.abs(nxx - Cxx[i]) + 2 * np.abs(nxy - Cxy[i])) / np.maximum(Cyy[i] + Cxx[i], 1e-9)
        cambio = np.maximum(cambio, paso)
        ok[i] = bien
        cy[i] = np.where(bien, ncy, cy[i])
        cx[i] = np.where(bien, ncx, cx[i])
        Cyy[i] = np.where(bien, nyy, Cyy[i])
        Cxx[i] = np.where(bien, nxx, Cxx[i])
        Cxy[i] = np.where(bien, nxy, Cxy[i])
        hecho[i] = bien & (cambio < tol)
    ok &= hecho
    # amplitud de la gaussiana ajustada y residuo relativo (mezclas, núcleos quemados y rayos ajustan mal)
    dy = yy[None] - cy[:, None, None]
    dx = xx[None] - cx[:, None, None]
    det = np.maximum(Cyy * Cxx - Cxy ** 2, 1e-9)
    q = (Cxx[:, None, None] * dy * dy - 2 * Cxy[:, None, None] * dy * dx + Cyy[:, None, None] * dx * dx) / det[:, None, None]
    g = np.exp(-0.5 * q)
    sg2 = (g * g).sum((1, 2))
    A = (g * W).sum((1, 2)) / np.maximum(sg2, 1e-12)
    nuc = q < 4.0                                      # dentro de 2 sigmas
    res = np.sqrt(((W - A[:, None, None] * g) ** 2 * nuc).sum((1, 2)) / np.maximum(((A[:, None, None] * g) ** 2 * nuc).sum((1, 2)), 1e-30))
    return cy, cx, Cyy, Cxx, Cxy, A, sg2, res, ok, q


def _moffat_perfil(r, v, rmax):
    """Moffat I0 / (1 + (r/a)²)^b ajustado al perfil (r, v) por mínimos cuadrados: rejilla en b, sección áurea en a,
    I0 lineal. Devuelve (fwhm, beta, I0, error relativo) o None."""
    sel = np.isfinite(v) & (r <= rmax)
    r, v = r[sel], v[sel]
    if r.size < 8:
        return None

    def err(a, b):
        m = 1.0 / (1.0 + (r / a) ** 2) ** b
        i0 = float((m * v).sum() / max(float((m * m).sum()), 1e-30))
        return float(((v - i0 * m) ** 2).sum()), i0

    mejor = None
    for b in (1.2, 1.5, 1.8, 2.1, 2.5, 3.0, 3.5, 4.0, 5.0, 6.5, 8.0, 10.0, 15.0, 25.0):
        lo, hi = 0.3, 4.0 * rmax
        fi = (math.sqrt(5) - 1) / 2
        x1, x2 = hi - fi * (hi - lo), lo + fi * (hi - lo)
        e1, e2 = err(x1, b)[0], err(x2, b)[0]
        for _ in range(48):
            if e1 < e2:
                hi, x2, e2 = x2, x1, e1
                x1 = hi - fi * (hi - lo)
                e1 = err(x1, b)[0]
            else:
                lo, x1, e1 = x1, x2, e2
                x2 = lo + fi * (hi - lo)
                e2 = err(x2, b)[0]
        a = 0.5 * (lo + hi)
        e, i0 = err(a, b)
        if mejor is None or e < mejor[0]:
            mejor = (e, a, b, i0)
    e, a, b, i0 = mejor
    if i0 <= 0:
        return None
    return 2.0 * a * math.sqrt(2.0 ** (1.0 / b) - 1.0), b, i0, math.sqrt(e / max(float((v * v).sum()), 1e-30))


def _perfil(W, cy, cx, A, fw, med, paso=0.2):
    """Perfil radial mediano de las estrellas: cada píxel de cada recorte, a su distancia del centroide, con el valor
    dividido por la amplitud de su estrella. Los centroides caen en fases subpíxel distintas, así que el perfil sale
    muestreado más fino que el píxel. La distancia se escala a la FWHM mediana para que estrellas de distinto tamaño
    (centro y esquinas) no ensanchen el perfil; después se deshace."""
    k = W.shape[1]
    yy, xx = np.mgrid[-(k // 2):k // 2 + 1, -(k // 2):k // 2 + 1].astype(np.float64)
    fmed = float(np.median(fw))
    r = np.hypot(yy[None] - cy[:, None, None], xx[None] - cx[:, None, None]) * (fmed / fw)[:, None, None]
    v = W / A[:, None, None]
    r, v = r.ravel(), v.ravel()
    nb = int(med / paso)
    ib = np.floor(r / paso).astype(np.int64)
    sel = ib < nb
    ib, v, r = ib[sel], v[sel], r[sel]
    orden = np.argsort(ib, kind="stable")
    ib, v, r = ib[orden], v[orden], r[orden]
    cortes = np.searchsorted(ib, np.arange(nb + 1))
    rr = np.full(nb, np.nan)
    vv = np.full(nb, np.nan)
    for j in range(nb):
        a, b = cortes[j], cortes[j + 1]
        if b - a >= 5:
            rr[j] = float(np.mean(r[a:b]))
            vv[j] = float(np.median(v[a:b]))
    return rr, vv


def _fwhm_cruce(rr, vv, i0):
    """FWHM directa del perfil: dos veces el radio donde cruza la mitad del máximo (sin modelo)."""
    ok = np.isfinite(vv)
    r, v = rr[ok], vv[ok] / i0
    bajo = np.nonzero(v < 0.5)[0]
    if bajo.size == 0 or bajo[0] == 0:
        return None
    j = bajo[0]
    return float(2.0 * (r[j - 1] + (v[j - 1] - 0.5) * (r[j] - r[j - 1]) / max(v[j - 1] - v[j], 1e-12)))


def _exc_coherente(e1, e2):
    """Excentricidad y ángulo (grados desde el eje x, hacia y) del alargamiento COMÚN de un grupo de estrellas: mediana
    de las dos componentes de la elipticidad. El ruido alarga cada estrella en una dirección al azar y se cancela; la
    mediana de las excentricidades de cada estrella no baja de ~0,15 con estrellas redondas."""
    a, b = float(np.median(e1)), float(np.median(e2))
    e = min(math.hypot(a, b), 0.999)
    return math.sqrt(1.0 - (1.0 - e) / (1.0 + e)), (math.degrees(0.5 * math.atan2(b, a)) % 180.0)


def _resumen(fw, ec, e1, e2, W, cy, cx, A, med):
    out = {"estrellas": int(fw.size)}
    if fw.size < 8:
        return out
    out["fwhm"] = round(float(np.median(fw)), 3)
    out["fwhm_p10"] = round(float(np.percentile(fw, 10)), 3)
    out["fwhm_p90"] = round(float(np.percentile(fw, 90)), 3)
    ex, an = _exc_coherente(e1, e2)
    out["exc"] = round(ex, 3)
    out["exc_angulo"] = round(an, 0)
    out["exc_por_estrella"] = round(float(np.median(ec)), 3)
    if fw.size >= 25:
        rr, vv = _perfil(W, cy, cx, A, fw, med)
        mo = _moffat_perfil(rr, vv, rmax=min(med - 1.0, 3.0 * out["fwhm"]))
        if mo:
            out["fwhm_moffat"] = round(mo[0], 3)
            out["beta"] = round(mo[1], 2)
            out["ajuste_err"] = round(mo[3], 4)
            fc = _fwhm_cruce(rr, vv, mo[2])
            if fc:
                out["fwhm_perfil"] = round(fc, 3)
    return out


def medir_psf(L, posiciones=None, max_n=4000, snr_min=30.0, med=None, zonas=True, detalle=False):
    """FWHM, excentricidad y centroides de las estrellas de L (luminancia o un canal, lineal).

    posiciones: (n, 2) y, x para medir justo esas estrellas (las mismas en la toma y en el master); si no, se detectan.
    snr_min: señal/ruido mínima del flujo ajustado (por debajo el ajuste es ruidoso, no sesgado). med: medio lado del
    recorte (por defecto 10 px, y se amplía solo si las estrellas son grandes).
    Devuelve {"estrellas", "fwhm" (gaussiana elíptica, mediana), "exc", "fwhm_moffat", "beta", "fwhm_perfil", "ruido",
    "centro": {...}, "esquinas": {...}, "esquinas_sobre_centro"} y, con detalle, "pos" (y, x), "fw", "ec", "snr"."""
    L = np.asarray(L, np.float32)
    h, w = L.shape
    hay = np.isfinite(L) & (L != 0)
    Lc = L if hay.all() else np.where(hay, L, float(np.median(L[hay])) if hay.any() else 0.0).astype(np.float32)
    r = Lc - TE._fondo(Lc)
    s = TE._ruido(r)
    if posiciones is None:
        pos0, amp0, _, _, _ = TE._estrellas(L, max_n=max_n, sigmas=8.0)
    else:
        pos0 = np.asarray(posiciones, np.float64).reshape(-1, 2)
    tope = 0.9 * float(np.nanmax(Lc))
    med = int(med or 10)
    for intento in range(3):
        ys = np.rint(pos0[:, 0]).astype(np.int64)
        xs = np.rint(pos0[:, 1]).astype(np.int64)
        dentro = (ys > med + 1) & (ys < h - med - 2) & (xs > med + 1) & (xs < w - med - 2)
        ys, xs = ys[dentro], xs[dentro]
        if ys.size == 0:
            return {"estrellas": 0, "ruido": float(s)}
        yy, xx = np.mgrid[-med:med + 1, -med:med + 1]
        W = r[ys[:, None, None] + yy[None], xs[:, None, None] + xx[None]].astype(np.float64)
        crudo = Lc[ys[:, None, None] + yy[None], xs[:, None, None] + xx[None]]
        completo = hay.all() or hay[ys[:, None, None] + yy[None], xs[:, None, None] + xx[None]].all((1, 2))
        anillo = np.concatenate([W[:, 0, :], W[:, -1, :], W[:, 1:-1, 0], W[:, 1:-1, -1]], axis=1)
        W = W - np.median(anillo, axis=1)[:, None, None]
        cy, cx, Cyy, Cxx, Cxy, A, sg2, res, ok, q = _momentos_adaptativos(W)
        det = np.maximum(Cyy * Cxx - Cxy ** 2, 1e-12)
        fw = _K * det ** 0.25
        tr, de = Cxx + Cyy, np.sqrt(np.maximum((Cxx - Cyy) ** 2 / 4 + Cxy ** 2, 0))
        l1, l2 = tr / 2 + de, np.maximum(tr / 2 - de, 1e-9)
        ec = np.sqrt(np.clip(1 - l2 / np.maximum(l1, 1e-9), 0, 1))
        e1 = (Cxx - Cyy) / np.maximum(tr, 1e-9)
        e2 = 2 * Cxy / np.maximum(tr, 1e-9)
        snr = A * np.sqrt(sg2) / max(s, 1e-12)
        ok &= (snr >= snr_min) & (crudo.max((1, 2)) < tope) & completo
        if ok.sum() >= 8:
            # una sola estrella por recorte: otra más brillante dentro (mezcla) estropea el ajuste
            ok &= res <= np.median(res[ok]) + 4 * 1.4826 * np.median(np.abs(res[ok] - np.median(res[ok]))) + 0.02
            f0 = float(np.median(fw[ok]))
            m0 = 1.4826 * float(np.median(np.abs(fw[ok] - f0)))
            ok &= (fw < f0 + 5 * max(m0, 0.03 * f0)) & (fw > f0 - 5 * max(m0, 0.03 * f0))
        if ok.sum() >= 8 and 4.0 * float(np.median(fw[ok])) > med and intento < 2:
            med = int(math.ceil(4.5 * float(np.median(fw[ok]))))        # estrellas grandes: recorte mayor y otra vez
            continue
        break
    # duplicadas (dos picos de la misma estrella): la de más señal
    py, px = ys + cy, xs + cx
    idx = np.nonzero(ok)[0]
    if idx.size > 1:
        o = idx[np.argsort(-snr[idx])]
        celda = {}
        guard = []
        for i in o:
            c = (int(py[i] // 3), int(px[i] // 3))
            if any((c[0] + a, c[1] + b) in celda for a in (-1, 0, 1) for b in (-1, 0, 1)):
                continue
            celda[c] = 1
            guard.append(i)
        idx = np.array(sorted(guard), np.int64)
    fw, ec, e1, e2, snr, py, px = fw[idx], ec[idx], e1[idx], e2[idx], snr[idx], py[idx], px[idx]
    W, cy, cx, A = W[idx], cy[idx], cx[idx], A[idx]
    out = _resumen(fw, ec, e1, e2, W, cy, cx, A, med)
    out["ruido"] = float(s)
    out["recorte_px"] = 2 * med + 1
    if zonas and fw.size >= 40:
        # "exc" global = alargamiento común a todo el campo (seguimiento, viento). El que cambia de dirección de una
        # zona a otra (coma, inclinación del sensor, curvatura) se cancela en esa mediana: se mide por celdas.
        fy, fx = np.clip((py / h * 3).astype(int), 0, 2), np.clip((px / w * 3).astype(int), 0, 2)
        celdas = {}
        for a in range(3):
            for b in range(3):
                m = (fy == a) & (fx == b)
                if m.sum() >= 12:
                    ex, an = _exc_coherente(e1[m], e2[m])
                    celdas[(a, b)] = {"estrellas": int(m.sum()), "fwhm": round(float(np.median(fw[m])), 3),
                                      "exc": round(ex, 3), "exc_angulo": round(an, 0)}
        if celdas:
            out["exc_local"] = round(float(np.median([c["exc"] for c in celdas.values()])), 3)
            out["exc_local_max"] = round(float(max(c["exc"] for c in celdas.values())), 3)
            out["celdas_3x3"] = {f"{a}{b}": c for (a, b), c in celdas.items()}
        cen = (np.abs(py - h / 2) < 0.2 * h) & (np.abs(px - w / 2) < 0.2 * w)
        esq = (np.abs(py - h / 2) > 0.3 * h) & (np.abs(px - w / 2) > 0.3 * w)
        out["centro"] = _resumen(fw[cen], ec[cen], e1[cen], e2[cen], W[cen], cy[cen], cx[cen], A[cen], med)
        out["esquinas"] = _resumen(fw[esq], ec[esq], e1[esq], e2[esq], W[esq], cy[esq], cx[esq], A[esq], med)
        if out["centro"].get("fwhm") and out["esquinas"].get("fwhm"):
            out["esquinas_sobre_centro"] = round(out["esquinas"]["fwhm"] / out["centro"]["fwhm"], 3)
    if detalle:
        out.update({"pos": np.stack([py, px], 1), "fw": fw, "ec": ec, "snr": snr})
    return out


def _emparejar(a, b, tol):
    """Índices (ia, ib) de los pares mutuos más cercanos a menos de tol px. Rejilla de celdas: sin scipy."""
    if len(a) == 0 or len(b) == 0:
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    c = max(float(tol), 1.0)
    kb = {}
    for j, (y, x) in enumerate(b):
        kb.setdefault((int(y // c), int(x // c)), []).append(j)
    mejor_a = np.full(len(a), -1, np.int64)
    dist_a = np.full(len(a), np.inf)
    for i, (y, x) in enumerate(a):
        cy, cx = int(y // c), int(x // c)
        for u in (-1, 0, 1):
            for v in (-1, 0, 1):
                for j in kb.get((cy + u, cx + v), ()):
                    d = math.hypot(b[j, 0] - y, b[j, 1] - x)
                    if d < dist_a[i]:
                        dist_a[i], mejor_a[i] = d, j
    ia = np.nonzero((mejor_a >= 0) & (dist_a <= tol))[0]
    # mutuo: cada estrella de b con una sola de a (la más cercana)
    visto = {}
    for i in ia:
        j = int(mejor_a[i])
        if j not in visto or dist_a[i] < dist_a[visto[j]]:
            visto[j] = int(i)
    ia = np.array(sorted(visto.values()), np.int64)
    return ia, mejor_a[ia]


def _poli(y, x, grado):
    cols = [np.ones_like(x)]
    for g in range(1, grado + 1):
        for k in range(g + 1):
            cols.append(x ** (g - k) * y ** k)
    return np.stack(cols, 1)


def residuo_alineado(pos_ref, pos_toma, forma, tol=2.0, grado=3):
    """Error de alineado entre dos listas de centroides (y, x) en la MISMA rejilla (la referencia y una toma ya alineada,
    o el master). Devuelve pares, residuo total (rms robusto por eje y radial), su parte sistemática (un polinomio de
    'grado' en x, y ajustado al campo de desplazamientos: rms en todo el campo, en el centro y en las esquinas, y el
    máximo) y la aleatoria (lo que queda: ruido de los centroides). La sistemática es la que emborrona al apilar."""
    a = np.asarray(pos_ref, np.float64)
    b = np.asarray(pos_toma, np.float64)
    h, w = forma
    ia, ib = _emparejar(a, b, tol)
    if ia.size < 30:
        return {"pares": int(ia.size)}
    d = b[ib] - a[ia]
    y = (a[ia, 0] - h / 2) / (max(h, w) / 2)
    x = (a[ia, 1] - w / 2) / (max(h, w) / 2)
    P = _poli(y, x, grado)
    sel = np.ones(ia.size, bool)
    for _ in range(3):                                  # ajuste robusto: fuera los pares a más de 5 sigmas (sigma de todos
        cf, *_ = np.linalg.lstsq(P[sel], d[sel], rcond=None)   # los pares: con la de los aceptados el corte se cierra solo)
        e = d - P @ cf
        sg = 1.4826 * np.median(np.abs(e - np.median(e, 0)), 0)
        sel = (np.abs(e) < 5 * np.maximum(sg, 1e-4)).all(1)
    sis = P @ cf
    rob = lambda v: float(1.4826 * np.median(np.abs(v - np.median(v))))
    mag = np.hypot(sis[:, 0], sis[:, 1])
    cen = (np.abs(y) < 0.4 * h / max(h, w)) & (np.abs(x) < 0.4 * w / max(h, w))
    esq = (np.abs(y) > 0.6 * h / max(h, w)) & (np.abs(x) > 0.6 * w / max(h, w))
    out = {"pares": int(ia.size),
           "total_rms_px": round(float(np.hypot(rob(d[:, 0]), rob(d[:, 1]))), 4),
           "desplazamiento_medio_px": [round(float(np.median(d[:, 0])), 4), round(float(np.median(d[:, 1])), 4)],
           "sistematico_rms_px": round(float(np.sqrt(np.mean(mag ** 2))), 4),
           "sistematico_max_px": round(float(np.percentile(mag, 99)), 4),
           "aleatorio_rms_px": round(float(np.hypot(rob(e[:, 0]), rob(e[:, 1]))), 4)}
    if cen.sum() >= 5:
        out["sistematico_centro_px"] = round(float(np.sqrt(np.mean(mag[cen] ** 2))), 4)
    if esq.sum() >= 5:
        out["sistematico_esquinas_px"] = round(float(np.sqrt(np.mean(mag[esq] ** 2))), 4)
    return out
