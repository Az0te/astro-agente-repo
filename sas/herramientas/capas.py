# SetiAstroPilot — capas de escala (descomposición multiescala) para ver y para aplicar: verCapas y multiescala.
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
# (14 dic 2026.) Usa multiscale_decompose / multiscale_reconstruct de SASpro (pirámide «à trous» gaussiana: la capa k
# es la imagen desenfocada hasta σ·2^(k−1) menos la desenfocada hasta σ·2^k; el residuo es lo que queda). Si no están
# (SASpro antigua o las pruebas), la misma pirámide con un desenfoque propio.
#
# Para qué: verCapas enseña qué hay en cada capa (para explicar «la capa 3» al usuario) y multiescala aplica ganancias
# por capa: < 1 suaviza las capas finas (ruido), > 1 realza las medias. Es el aspecto MLT/MMT de PixInsight (textura
# suave con contraste) que Rafael busca, con las estrellas protegidas por máscara para no crear anillos.

import json
import time

import numpy as np

import medidas as M
from medidas import _r

# Las dos versiones «estilo MLT» que se añaden a contrasteCandidatos (capas 1–5). Medidas el 14 dic 2026 en un recorte
# de 1400 px de LBN 788 (LRGB starless estirada, NL5): suave → estructura sin grano +12 %, ruido del cielo × 0,63,
# suavidad 1,09 → 1,76; fuerte → estructura +35 %, ruido × 0,64, suavidad 1,78, sin recortes (la mejor de 10 pruebas
# por estructura ganada a igual ruido; 0,7/0,9/1,8/1,7/1,3 da +44 % pero deja más grano: ruido × 0,73).
MLT_SUAVE = (0.6, 0.85, 1.25, 1.25, 1.1)
MLT_FUERTE = (0.6, 0.85, 1.6, 1.6, 1.3)


# --- Descomposición ---------------------------------------------------------------------------------------------------

def _desenfocar(x, sigma):
    try:
        from scipy.ndimage import gaussian_filter
        return gaussian_filter(x, float(sigma), mode="reflect").astype(np.float32)
    except ImportError:
        return M.suave(x, max(1.0, 2.0 * float(sigma)))


def descomponer(img, n, sigma=1.0):
    """img (alto, ancho) o (alto, ancho, canales) → (capas, residuo), como SASpro."""
    img = np.ascontiguousarray(img, dtype=np.float32)
    try:
        from setiastro.saspro.multiscale_decomp import multiscale_decompose
        det, res = multiscale_decompose(img, int(n), float(sigma))
        return [np.asarray(d, np.float32) for d in det], np.asarray(res, np.float32)
    except ImportError:
        pass
    planos = [img] if img.ndim == 2 else [img[..., c] for c in range(img.shape[2])]
    det_p, res_p = [[] for _ in range(int(n))], []
    for c in planos:
        for k in range(int(n)):
            nxt = _desenfocar(c, float(sigma) * 2 ** k)
            det_p[k].append(c - nxt)
            c = nxt
        res_p.append(c)
    if img.ndim == 2:
        return [d[0] for d in det_p], res_p[0]
    return [np.stack(d, axis=-1) for d in det_p], np.stack(res_p, axis=-1)


def reconstruir(det, res):
    try:
        from setiastro.saspro.multiscale_decomp import multiscale_reconstruct
        return np.asarray(multiscale_reconstruct(det, res), np.float32)
    except ImportError:
        return (res + sum(det)).astype(np.float32)


def escala_px(k, sigma=1.0):
    """Tamaño aproximado (px) de lo que recoge la capa k (1 = la más fina)."""
    return (_r(2 * sigma * 2 ** (k - 2), 1) if k > 1 else _r(sigma, 1), _r(2 * sigma * 2 ** (k - 1), 1))


def _hwc(p):
    return p[0] if p.shape[0] == 1 else np.moveaxis(p, 0, -1)


def _chw(a):
    return a[np.newaxis] if a.ndim == 2 else np.moveaxis(a, -1, 0)


def _lista(x, n, defecto):
    if x is None:
        return [defecto] * n
    if isinstance(x, str):
        x = json.loads(x)
    if isinstance(x, (int, float)):
        return [float(x)] * n
    x = [float(v) for v in x]
    return (x + [defecto] * n)[:n]


def mascara_estrellas(L, crecer=2, borde=4):
    """0–1: 1 en las estrellas (paso alto > 5σ, crecida y difuminada para que el paso no se note)."""
    hp = L - M._caja(L, 5)                       # como mascaras._estrellas: paso alto > 5σ (MAD)
    v = hp[::4, ::4]
    s = 1.4826 * float(np.median(np.abs(v - np.median(v))))
    m = (M._caja((hp > 5.0 * max(s, 1e-9)).astype(np.float32), int(crecer)) > 0).astype(np.float32)
    return np.clip(M.suave(m, borde) * 1.5, 0, 1).astype(np.float32)


def aplicar(p, ganancias=MLT_SUAVE, suavizado=None, proteger_estrellas=True, sigma=1.0):
    """p (canales, alto, ancho) 0–1 → (resultado, info). Capa k × ganancia k; suavizado k (0–1) recorta antes los
    coeficientes de la capa por debajo de suavizado·3σ_ruido (umbral suave: quita grano sin difuminar los bordes).
    Con proteger_estrellas, las estrellas (máscara crecida 2 px y difuminada) se quedan como estaban."""
    g = [float(v) for v in (json.loads(ganancias) if isinstance(ganancias, str) else ganancias)]
    n = len(g)
    s = _lista(suavizado, n, 0.0)
    det, res = descomponer(_hwc(p), n, sigma)
    info = []
    for k in range(n):
        d = det[k]
        umbral = 0.0
        if s[k] > 0:
            v = d[::3, ::3].ravel()
            sig = 1.4826 * float(np.median(np.abs(v - np.median(v))))
            umbral = float(s[k]) * 3.0 * sig
            d = np.sign(d) * np.maximum(np.abs(d) - umbral, 0.0)
        det[k] = (d * g[k]).astype(np.float32)
        info.append({"capa": k + 1, "px": escala_px(k + 1, sigma), "ganancia": g[k], "suavizado": s[k],
                     "umbral": _r(umbral, 6)})
    q = np.clip(_chw(reconstruir(det, res)), 0, 1).astype(np.float32)
    if proteger_estrellas:
        m = mascara_estrellas(M.lum(p))
        q = (q * (1 - m) + p * m).astype(np.float32)
        info.append({"estrellas_protegidas_pct": _r(100 * float((m > 0.5).mean()), 2)})
    return q, info


# --- verCapas ---------------------------------------------------------------------------------------------------------

def _rms(x, m=None):
    v = x[m] if m is not None and m.any() else x.ravel()
    return float(np.sqrt(np.mean(v.astype(np.float64) ** 2))) if v.size else 0.0


_REF_RUIDO = {}


def _ruido_blanco(n, sigma):
    """RMS de cada capa para ruido blanco de σ 1 (pirámide hecha una vez sobre 512² de ruido; misma n y sigma)."""
    k = (int(n), float(sigma))
    if k not in _REF_RUIDO:
        z = np.random.default_rng(7).standard_normal((512, 512)).astype(np.float32)
        det, _ = descomponer(z, n, sigma)
        _REF_RUIDO[k] = [float(np.sqrt(np.mean(d[32:-32, 32:-32].astype(np.float64) ** 2))) for d in det]
    return _REF_RUIDO[k]


def _que_contiene(px_hasta, frac_est, sn):
    if frac_est > 0.5:
        return "estrellas y sus bordes (la mayor parte de la energía está en las estrellas)"
    if sn < 1.25:
        return "sobre todo ruido: la energía es la que daría el grano solo"
    if sn < 2.0 and px_hasta <= 8:
        return "ruido con algo de detalle fino (bordes nítidos, filamentos finos)"
    if px_hasta <= 4:
        return "detalle muy fino (filamentos finos, bordes nítidos) mezclado con ruido"
    if px_hasta <= 16:
        return "filamentos y nudos: la textura de la nebulosa"
    if px_hasta <= 64:
        return "estructuras medias: pilares, bordes de nubes, brazos"
    return "nebulosa grande y variaciones suaves del brillo"


def verCapas(ctx, vista=None, n=5, sigma=1.0, lado=420):
    """Descompone la luminancia en n capas de detalle y el residuo, y mide y enseña cada una."""
    import herramientas as H
    n = max(1, min(8, int(n)))
    d = H._doc(ctx, vista)
    p = H._p(d.image)
    L = M.lum(p)
    t0 = time.perf_counter()
    det, res = descomponer(L, n, sigma)
    z = M.zonas_objeto_cielo(p)
    obj, cie, est = z["obj_px"], z["cielo_px"], z["est_px"]
    # Ruido de la imagen: la capa 1 en las zonas sin estrellas (MAD); el que tocaría a cada capa sale de la misma
    # pirámide hecha sobre ruido blanco. señal_sobre_ruido = energía de la capa / ese ruido (≈ 1: la capa es grano).
    ref = _ruido_blanco(n, sigma)
    v1 = det[0][~est] if (~est).any() else det[0].ravel()
    sig_img = 1.4826 * float(np.median(np.abs(v1 - np.median(v1)))) / max(ref[0], 1e-9)
    capas = []
    for k, c in enumerate(det, 1):
        e = _rms(c)
        tot = float(np.sum(c.astype(np.float64) ** 2)) or 1e-12
        frac_est = float(np.sum(c[est].astype(np.float64) ** 2)) / tot if est.any() else 0.0
        e_obj, e_cie = _rms(c, obj), _rms(c, cie)
        sin_est = c[~est] if (~est).any() else c.ravel()
        ruido = sig_img * ref[k - 1]
        sn = _rms(sin_est) / max(ruido, 1e-12)
        px = escala_px(k, sigma)
        capas.append({"capa": k, "estructuras_px": f"{px[0]:g}–{px[1]:g}", "energia": _r(e * 1000, 3),
                      "energia_objeto": _r(e_obj * 1000, 3), "energia_cielo": _r(e_cie * 1000, 3),
                      "ruido_estimado": _r(ruido * 1000, 3), "senal_sobre_ruido": _r(sn, 2),
                      "objeto_sobre_cielo": _r(e_obj / max(e_cie, 1e-9), 2),
                      "energia_en_estrellas_pct": _r(100 * frac_est, 1), "contiene": _que_contiene(px[1], frac_est, sn)})
    # Lámina: recorte central al 100 % (para que las capas finas se vean) de cada capa y del residuo.
    h, w = L.shape
    a = min(int(lado), h, w)
    y0, x0 = (h - a) // 2, (w - a) // 2
    zona = (slice(y0, y0 + a), slice(x0, x0 + a))
    H.TRABAJO.mkdir(parents=True, exist_ok=True)
    teselas = []
    for k, c in enumerate(det, 1):
        cz = c[zona]
        sd = max(_rms(cz), 1e-9)
        teselas.append((np.clip(0.5 + cz / (6 * sd), 0, 1), f"capa {k} ({capas[k - 1]['estructuras_px'].replace('–', '-')} px)"))
    teselas.append((M.autoestirar(res[zona][None])[0], "residuo (lo que queda)"))
    Lz = L[zona]
    lo, hi = (float(np.percentile(Lz, q)) for q in (0.5, 99.8))
    teselas.append((np.clip((Lz - lo) / max(hi - lo, 1e-9), 0, 1), "original (contraste ampliado)"))
    cols = 3
    filas = (len(teselas) + cols - 1) // cols
    lam = np.full((filas * (a + 4), cols * (a + 4)), 0.1, np.float32)
    uid = (getattr(d, "uid", "") or "")[:8]
    rutas = []
    for i, (t, txt) in enumerate(teselas):
        f, c = divmod(i, cols)
        lam[f * (a + 4):f * (a + 4) + a, c * (a + 4):c * (a + 4) + a] = t
        rutas.append(txt)
    ruta = H.TRABAJO / f"capas_{uid}.jpg"
    H._jpg(lam[None], ruta, 88)
    try:                                         # etiquetas encima de cada tesela
        from PIL import Image, ImageDraw
        im = Image.open(ruta).convert("RGB")
        dr = ImageDraw.Draw(im)
        for i, txt in enumerate(rutas):
            f, c = divmod(i, cols)
            x, y = c * (a + 4), f * (a + 4)
            dr.rectangle([x, y, x + 7 * len(txt) + 10, y + 16], fill=(0, 0, 0))
            dr.text((x + 5, y + 3), txt, fill=(255, 255, 160))
        im.save(ruta, "JPEG", quality=88)
    except Exception:
        pass
    return {"vista": H._nombre(d), "n": n, "sigma": sigma, "capas": capas,
            "residuo": {"energia": _r(_rms(res - float(np.mean(res))) * 1000, 3), "contiene": "fondo y formas grandes"},
            "previa": str(ruta), "recorte": {"x": x0, "y": y0, "lado": a},
            "segundos": _r(time.perf_counter() - t0, 1),
            "leyenda": ("Energías y ruido × 1000 (RMS de la capa en la luminancia 0–1). ruido_estimado: lo que daría el "
                        "grano de la imagen en esa capa; senal_sobre_ruido: energía sin estrellas / ruido_estimado (≈ 1: "
                        "la capa es grano; ≥ 2: hay estructura que realzar). objeto_sobre_cielo: energía en el objeto / en "
                        "las celdas más oscuras. La lámina es un recorte central al 100 %: cada capa en gris "
                        "medio ± 3σ, el residuo y el original estirados. Ganancia < 1 en una capa la suaviza; > 1 la "
                        "realza (multiescala).")}


# --- multiescala ------------------------------------------------------------------------------------------------------

def multiescala(ctx, vista=None, ganancias=MLT_SUAVE, suavizado=None, proteger_estrellas=True, sigma=1.0):
    """Aplica ganancias (y suavizado) por capa a la vista, con un paso de deshacer."""
    import herramientas as H
    d = H._doc(ctx, vista)
    p = H._p(d.image)
    if M.parece_lineal(p[:, ::8, ::8]):
        raise RuntimeError("La imagen parece lineal: el realce por capas va después de estirar.")
    t0 = time.perf_counter()
    obj = M.zonas_objeto_cielo(p)["obj_px"]
    L0 = M.lum(p)
    k0, e0 = M.contraste_local(L0, obj), M.contraste_local(M.suave(L0, 4), obj)
    r0 = float(M.cielo(p)["ruido"])
    q, info = aplicar(p, ganancias, suavizado, proteger_estrellas, sigma)
    g = [x["ganancia"] for x in info if "ganancia" in x]
    paso = f"SetiAstroPilot: multiescala ×{'/'.join(f'{v:g}' for v in g)}" + (" ★" if proteger_estrellas else "")
    d.apply_edit(H._a_sas(q, d.image), metadata={}, step_name=paso[:120])
    L1 = M.lum(q)
    k1, e1 = M.contraste_local(L1, obj), M.contraste_local(M.suave(L1, 4), obj)
    return {"vista": H._nombre(d), "capas": info, "segundos": _r(time.perf_counter() - t0, 1),
            "contraste_ganado_pct": _r(100 * (k1 / k0 - 1), 1) if k0 and k1 else None,
            "estructura_ganada_pct": _r(100 * (e1 / e0 - 1), 1) if e0 and e1 else None,
            "ruido_rel": _r(float(M.cielo(q)["ruido"]) / max(r0, 1e-9), 3), **M.recortes(q),
            "paso": H._ultimo_paso(d)}


LISTA_CAPAS = {"verCapas": verCapas, "multiescala": multiescala}
