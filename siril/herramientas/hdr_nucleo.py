"""Núcleo de la HDR propia (componerHDR) para Siril: COPIA LITERAL de sas/herramientas/medidas.py y
sas/herramientas/multicapa.py, sólo sin el prefijo «M.» y con scipy_cv.py en lugar de scipy (la venv de Siril no lo trae). 17 dic 2026 (Rafael: «porta componerHDR a
Siril»). GENERADO: no se edita a mano; si cambia la HDR de SASpro, python siril/pruebas/hdr_copia.py --escribir."""

import math

import numpy as np


def _r(x, n=6):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return x
    if math.isnan(x) or math.isinf(x):
        return None
    return round(x, n)


def lum(p):
    return p.mean(axis=0) if p.shape[0] > 1 else p[0]


def lineal(p):
    return float(np.median(lum(p))) < 0.05


def celdas(L, S=64):
    """Medianas de celdas S×S (submuestreadas a 1 de cada 2 píxeles)."""
    h, w = L.shape[0] // S * S, L.shape[1] // S * S
    c = L[:h:2, :w:2].reshape(h // S, S // 2, w // S, S // 2).transpose(0, 2, 1, 3).reshape(h // S, w // S, -1)
    return np.median(c, axis=2)


def cielo(p, S=64):
    """Criterios de la ficha de estirado: cielo, ruido relativo, percentiles y píxeles a 0 / > 0,95."""
    L = lum(p)
    m = celdas(L, S)
    ys, xs = np.nonzero(m > 1e-6)
    vals = m[ys, xs]
    if vals.size == 0:
        raise RuntimeError("La imagen no tiene datos (todo a 0).")
    orden = np.argsort(vals)
    k = max(min(5, len(vals)), int(len(vals) * 0.10))
    sel = orden[:k]
    c = float(np.median(vals[sel]))
    dif = []
    for j in sel:
        y0, x0 = ys[j] * S, xs[j] * S
        blk = L[y0:y0 + S, x0:x0 + S]
        dif.append(np.abs(blk[:, 1::2] - blk[:, 0:-1:2]).ravel())
    ruido = float(np.median(np.concatenate(dif))) / (0.6745 * np.sqrt(2)) if dif else 0.0
    pc = np.percentile(L.ravel()[::17], [50, 90, 99, 99.9])
    n = p.size
    return {
        "cielo": _r(c, 4), "ruido": _r(ruido, 6), "ruido_rel": _r(ruido / max(c, 1e-6), 3),
        "mediana": _r(pc[0], 4), "p90": _r(pc[1], 4), "p99": _r(pc[2], 4), "p999": _r(pc[3], 4),
        "cero_pct": _r(100.0 * float((p <= 0.0001).sum()) / n, 4),
        "alto_pct": _r(100.0 * float((p >= 0.95).sum()) / n, 4),
        "_celdas": (ys[sel], xs[sel], S),
    }


def cielo_por_canal(p, cel):
    ys, xs, S = cel
    r = []
    for c in range(p.shape[0]):
        v = np.concatenate([p[c, y * S:(y + 1) * S:2, x * S:(x + 1) * S:2].ravel() for y, x in zip(ys, xs)])
        r.append(float(np.median(v)))
    return r


def _caja(x, r):
    """Media en caja (2r+1)² con sumas acumuladas."""
    if r <= 0:
        return x
    p = np.pad(x, r, mode="reflect").astype(np.float64)
    c = p.cumsum(0).cumsum(1)
    c = np.pad(c, ((1, 0), (1, 0)))
    k = 2 * r + 1
    s = c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]
    return (s / (k * k)).astype(np.float32)


def suave(x, r):
    """Desenfoque casi gaussiano (tres cajas de radio r/2), como _suave de Siril."""
    k = max(1, int(round(r / 2)))
    return _caja(_caja(_caja(x, k), k), k)


def _picos_estrellas(nb, borde=12):
    """Picos de estrella (máximos locales > 15 σ del paso alto) a más de `borde` px del marco: (ys, xs, altura)."""
    hp = nb - _caja(nb, 5)
    s = 1.4826 * float(np.median(np.abs(hp[::4, ::4] - np.median(hp[::4, ::4]))))
    cand = hp > 15 * max(s, 1e-12)
    cand[:borde, :] = cand[-borde:, :] = False
    cand[:, :borde] = cand[:, -borde:] = False
    ys, xs = np.nonzero(cand)
    v = hp[ys, xs]
    pico = np.ones(len(ys), bool)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dy or dx:
                pico &= v >= hp[ys + dy, xs + dx]
    ys, xs = ys[pico], xs[pico]
    return ys, xs, hp[ys, xs]


def _fwhm_estrellas(img, ys, xs, tope, n=300):
    """FWHM mediana (px) de las estrellas dadas no recortadas: área por encima de la mitad del pico, con el fondo en un
    anillo de 10–15 px (FWHM = 2·√(área/π))."""
    R = 15
    yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
    rr = np.hypot(yy, xx)
    an, dentro = (rr >= 10) & (rr <= R), rr <= 9
    f = []
    for y, x in zip(ys, xs):
        if y < R or x < R or y + R >= img.shape[0] or x + R >= img.shape[1]:
            continue
        st = img[y - R:y + R + 1, x - R:x + R + 1]
        if st.max() > tope:
            continue
        st = st - np.median(st[an])
        pk = float(st[R - 1:R + 2, R - 1:R + 2].max())
        if pk <= 0:
            continue
        a = int(((st > 0.5 * pk) & dentro).sum())
        f.append(2.0 * np.sqrt(a / np.pi))
        if len(f) >= n:
            break
    return float(np.median(f)) if len(f) >= 10 else None


def _flujos_estrellas_fwhm(base, nb, max_n=800, radio=None, fwhms=None):
    """Flujos de estrellas en las dos tomas con apertura según el seeing: radio 3 × FWHM de la más ancha de las dos
    (como HDR Composition de SASpro dev, 1 dic 2026), fondo local en anillo de r+2 a r+2+máx(4, 2·FWHM), fuera las
    estrellas recortadas en cualquiera de las dos y las que tienen otra estrella dentro del anillo. Con 4 px fijos la
    razón larga/corta salía corta cuando el seeing cambia entre noches (IC 63 120/30 s: 3,28 frente a 3,61 con 12 px;
    M31 120/60 s: ~5 % corta). radio: el de otra medida (para los canales). fwhms (dict): si se da, guarda en él la
    FWHM de cada toma ('base', 'nb'). Devuelve (fb, fn, radio, fwhm)."""
    tb, tn = 0.8 * float(base.max()), 0.8 * float(nb.max())
    ys, xs, v = _picos_estrellas(nb)
    orden = np.argsort(-v)
    ys, xs = ys[orden], xs[orden]
    fwhm = None
    if radio is None:
        fb_, fn_ = _fwhm_estrellas(base, ys, xs, tb), _fwhm_estrellas(nb, ys, xs, tn)
        if fwhms is not None:
            fwhms.update(base=fb_, nb=fn_)
        if fb_ is None or fn_ is None:
            return np.array([]), np.array([]), None, None
        fwhm = max(fb_, fn_)
        radio = float(np.clip(3.0 * fwhm, 4.0, 30.0))
    r_in = radio + 2.0
    r_out = r_in + max(4.0, 2.0 * (fwhm if fwhm else radio / 3.0))
    R = int(np.ceil(r_out))
    yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
    rr = np.hypot(yy, xx)
    ap, an = rr <= radio, (rr >= r_in) & (rr <= r_out)
    # vecinas: picos a menos de r_out (con su propio pico ≥ 5 % del de la estrella medida)
    from scipy_cv import cKDTree
    arbol = cKDTree(np.c_[ys, xs]) if len(ys) else None
    vs = v[orden]
    fb, fn = [], []
    for j in range(min(len(ys), 6 * max_n)):
        y, x = ys[j], xs[j]
        if y < R or x < R or y + R >= base.shape[0] or x + R >= base.shape[1]:
            continue
        cerca = [i for i in arbol.query_ball_point((y, x), r_out) if i != j]
        if any(vs[i] >= 0.05 * vs[j] for i in cerca):
            continue
        bb, nn = base[y - R:y + R + 1, x - R:x + R + 1], nb[y - R:y + R + 1, x - R:x + R + 1]
        if bb.max() > tb or nn.max() > tn:
            continue
        f1 = float((bb[ap] - np.median(bb[an])).sum())
        f2 = float((nn[ap] - np.median(nn[an])).sum())
        if f1 > 0 and f2 > 0:
            fb.append(f1); fn.append(f2)
        if len(fb) >= max_n:
            break
    return np.array(fb), np.array(fn), radio, fwhm


def _flujos_estrellas(base, nb, max_n=600):
    ys, xs, v = _picos_estrellas(nb)
    orden = np.argsort(-v)[: 4 * max_n]
    yy, xx = np.mgrid[-9:10, -9:10]
    rr = np.hypot(yy, xx)
    ap, an = rr <= 4, (rr >= 6) & (rr <= 9)
    fb, fn = [], []
    for j in orden:
        y, x = ys[j], xs[j]
        bb, nn = base[y - 9:y + 10, x - 9:x + 10], nb[y - 9:y + 10, x - 9:x + 10]
        if bb.max() > 0.9:
            continue
        f1 = float((bb[ap] - np.median(bb[an])).sum())
        f2 = float((nn[ap] - np.median(nn[an])).sum())
        if f1 > 0 and f2 > 0:
            fb.append(f1); fn.append(f2)
        if len(fb) >= max_n:
            break
    return np.array(fb), np.array(fn)


def _suave_valido(x, valido, r):
    """Suavizado normalizado sólo con los píxeles válidos: suave(x·m)/suave(m). Junto a un núcleo recortado, el
    suavizado normal mete en el anillo píxeles pegados a la meseta de la larga y falsea la costura (Frank, 1 dic 2026)."""
    m = valido.astype(np.float32)
    return suave(x.astype(np.float32) * m, r) / np.maximum(suave(m, r), 1e-6)


def _razones_hdr(L, C):
    """Razón de flujo larga/corta en estrellas no saturadas comunes (luminancia y por canal) y la FWHM de la larga.
    Devuelve un dict: k, ks, dispersion, n, radio, fwhm (la de las dos), fwhm_larga."""
    fw = {}
    fb, fs, radio, fwhm = _flujos_estrellas_fwhm(L.mean(axis=0), C.mean(axis=0), max_n=800, fwhms=fw)
    if len(fb) < 20:                     # pocas estrellas aisladas: apertura fija de 4 px, como antes
        fb, fs = _flujos_estrellas(L.mean(axis=0), C.mean(axis=0), max_n=800)
        radio = fwhm = None
    if len(fb) < 20:
        raise RuntimeError(f"Sólo {len(fb)} estrellas no saturadas comunes: no puedo medir la razón larga/corta.")
    razones = fb / fs
    k = float(np.median(razones))
    dispersion = float(1.4826 * np.median(np.abs(razones - k)) / k)
    # Razón por canal: con mono y rueda, la larga y la corta de cada filtro pueden ser de noches distintas (otra
    # transparencia, otra altura). B33 60 s / 30 s: R 1,83, G 2,64, B 2,23 frente a 2,25 de la luminancia; con una sola
    # razón el borde de la máscara quedaba un ±17 % por canal (anillo de color) aunque la luminancia casaba al 0,4 %.
    ks = [k] * L.shape[0]
    if L.shape[0] > 1:
        for c in range(L.shape[0]):
            fbc, fsc = (_flujos_estrellas_fwhm(L[c], C[c], max_n=800, radio=radio)[:2] if radio
                        else _flujos_estrellas(L[c], C[c], max_n=800))
            if len(fbc) >= 20:
                ks[c] = float(np.median(fbc / fsc))
    return {"k": k, "ks": ks, "dispersion": dispersion, "n": int(len(fb)), "radio": radio, "fwhm": fwhm,
            "fwhm_larga": fw.get("base")}


# Rampa de la máscara según el ruido de la corta (Frank, 1 dic 2026). r = ruido del paso alto (imagen − mediana 5×5,
# MAD) en el cielo de la corta ESCALADA a la larga / el de la larga, peor canal. Si la corta escalada no es más ruidosa
# (r ≤ umbral_ruido) una rampa ancha (crecer ≈ 6 FWHM) esconde la costura sin meter ruido; si lo es, la rampa estrecha
# (crecer 3, bajada en suavizar px) mete la corta sólo donde hace falta. M31 120/60 s: r 0,93; B33 60/30 s:
# 1,75–2,05; IC 63 120/30 s: 3,3–3,5. Con r ~2 la ancha ya dobla el ruido junto a las estrellas (B33).
HDR_UMBRAL_RUIDO = 1.3


def _ruido_relativo_corta(L, C, ks, max_celdas=300):
    """r por canal: σ(paso alto de ks·C) / σ(paso alto de L) en las celdas de cielo de la corta. Devuelve (r_max, lista)."""
    from scipy_cv import median_filter
    ys, xs, S = cielo(C)["_celdas"]
    if len(ys) > max_celdas:
        sel = np.random.default_rng(0).choice(len(ys), max_celdas, replace=False)
        ys, xs = ys[sel], xs[sel]
    r = []
    for c in range(L.shape[0]):
        hl, hc = [], []
        for y, x in zip(ys, xs):
            bl = L[c, y * S:(y + 1) * S, x * S:(x + 1) * S].astype(np.float32)
            bc = C[c, y * S:(y + 1) * S, x * S:(x + 1) * S].astype(np.float32) * float(ks[c])
            hl.append((bl - median_filter(bl, 5))[3:-3, 3:-3].ravel())
            hc.append((bc - median_filter(bc, 5))[3:-3, 3:-3].ravel())
        sl, sc = _sigma_mad(np.concatenate(hl)), _sigma_mad(np.concatenate(hc))
        r.append(float(sc / sl) if sl > 0 else None)
    validos = [x for x in r if x is not None]
    return (max(validos) if validos else None), r


def _elegir_rampa(rampa, crecer, suavizar, umbral_ruido, r, fwhm):
    """Rampa de la máscara para las dos HDR. Devuelve un dict con modo, crecer_sas (growth de SASpro) y propia
    ({crecer, ancho}: máscara por distancia a lo saturado, la misma forma que la de SASpro; None = la de antes, dilatar
    y desenfocar) y el motivo."""
    sv = float(suavizar)
    F = float(fwhm) if fwhm else None
    Fu = F or 3.0
    nota_f = "" if F else " (FWHM de la larga sin medir: se toma 3 px)"
    modo = str(rampa if rampa is not None else "auto").strip().lower()
    if modo == "auto" and crecer is not None:
        return {"modo": "manual", "crecer_sas": int(crecer), "propia": None,
                "motivo": f"crecer={int(crecer)} dado a mano: máscara de antes (dilatar crecer y desenfocar suavizar)"}
    if modo == "auto":
        if r is None:
            modo, mot = "estrecha", "r sin medir: se usa la estrecha (la que no mete ruido)"
        elif r <= umbral_ruido:
            modo, mot = "ancha", (f"r = {_r(r, 2)} ≤ {umbral_ruido}: la corta escalada apenas es más ruidosa que la "
                                  "larga, la rampa ancha esconde la costura sin subir el ruido")
        else:
            modo, mot = "estrecha", (f"r = {_r(r, 2)} > {umbral_ruido}: la corta escalada es más ruidosa, la rampa "
                                     "estrecha la mete sólo junto al núcleo")
    else:
        mot = "pedida a mano"
    if modo == "ancha":
        cs = max(3, int(round(6 * Fu)))
        pro = {"crecer": cs, "ancho": max(1, int(round(sv)))}
    elif modo == "estrecha":
        cs = 3
        # la propia, como la de SASpro: crecer 3 (o 2 FWHM si es menos) y la bajada en suavizar px. Con todo dentro de
        # 2 FWHM (B33: 1 + 4 px) la costura en el borde subía al 18,9 % en R (12,1 % con 3 + 8)
        pro = {"crecer": min(3, max(1, int(round(2 * Fu)))), "ancho": max(1, int(round(sv)))}
    else:
        try:
            cs = max(0, int(round(float(modo))))
        except ValueError:
            raise ValueError("rampa: 'auto', 'ancha', 'estrecha' o un número de px (crecer de las dos).")
        modo, mot = "px", f"crecer = {cs} px pedido a mano"
        pro = {"crecer": cs, "ancho": max(1, int(round(sv)))}
    return {"modo": modo, "crecer_sas": cs, "propia": pro, "motivo": mot + nota_f}


def _mascara_rampa(sat, crecer, ancho):
    """w = 1 en lo saturado y hasta `crecer` px; luego bajada smoothstep en `ancho` px (como _feather de SASpro dev)."""
    from scipy_cv import distance_transform_edt, find_objects
    w = np.zeros(sat.shape, np.float32)
    caja = find_objects(sat.astype(np.int8))
    if not caja:
        return w
    m = int(crecer) + int(ancho) + 2
    y0, y1 = max(caja[0][0].start - m, 0), min(caja[0][0].stop + m, sat.shape[0])
    x0, x1 = max(caja[0][1].start - m, 0), min(caja[0][1].stop + m, sat.shape[1])
    d = distance_transform_edt(~sat[y0:y1, x0:x1]).astype(np.float32)
    t = np.clip((d - float(crecer)) / max(float(ancho), 1e-6), 0, 1)
    u = 1 - t
    w[y0:y1, x0:x1] = u * u * (3 - 2 * u)
    w[sat] = 1.0
    return w


def _hdr_propio(L, C, umbral, crecer, suavizar, razones=None, rampa=None):
    """La HDR propia con arrays (canales, alto, ancho). Devuelve (out, w, sat, info); si no hace falta HDR,
    (None, None, None, info) con 'aplicado': False y el aviso. rampa: la 'propia' de _elegir_rampa ({crecer, ancho},
    máscara por distancia) o None (dilatar crecer y desenfocar suavizar, la de antes)."""
    rz = razones or _razones_hdr(L, C)
    k, ks, dispersion, radio, fwhm = rz["k"], rz["ks"], rz["dispersion"], rz["radio"], rz["fwhm"]
    # Meseta de saturación de cada canal de la larga: píxeles pegados a su máximo (con normalización local no llega a 1:
    # guía, Paso 6). Umbral = 85 % de la meseta (la guía usó 0,80 con mesetas de 0,89–0,96). Sin meseta: no hace falta.
    mesetas = []
    for c in range(L.shape[0]):
        mx = float(L[c].max())
        # ≥ 20 px a menos del 2 % del máximo: en un drizzle ×2 los núcleos saturados no quedan planos del todo
        # (IC 63: con el 0,5 % no detectaba ninguna meseta)
        mesetas.append(mx if int((L[c] >= 0.98 * mx).sum()) >= 20 else None)
    sin_meseta = False
    if umbral is None:
        if not any(mesetas):
            # HDR siempre (Rafael, 17 dic 2026): sin meseta de saturación se compone igual, con el umbral en el 85 % del
            # máximo de cada canal: lo más brillante (núcleo, estrellas) sale de la corta, que no satura ni hincha.
            sin_meseta = True
            umbrales = [0.85 * float(L[c].max()) for c in range(L.shape[0])]
        else:
            umbrales = [0.85 * m if m else 1.01 for m in mesetas]
    else:
        umbrales = [float(umbral)] * L.shape[0]
    sat = np.zeros(L.shape[1:], bool)
    for c in range(L.shape[0]):
        sat |= L[c] >= umbrales[c]
    if not sat.any():
        return None, None, None, {"aplicado": False, "razon_larga_corta": _r(k, 3),
                                  "umbrales": [_r(u, 3) for u in umbrales],
                                  "aviso": "La larga no tiene píxeles saturados por encima del umbral: no hace falta HDR."}
    # Máscara que crece hacia fuera (como la de SASpro): se dilata crecer + el alcance del desenfoque (3 cajas de radio
    # suavizar) y luego se desenfoca, así dentro de lo saturado w = 1 y la rampa queda fuera. Antes se desenfocaba la
    # dilatación de crecer y en núcleos de estrella pequeños w no pasaba de ~0,5: se colaba la meseta de la larga (M31
    # 120/60 s: el núcleo se apartaba un 25,5 % de la corta). Con rampa (componerHDR, rampa auto): por distancia, la
    # misma forma que la de SASpro dev.
    if rampa:
        w = _mascara_rampa(sat, rampa["crecer"], rampa["ancho"])
    else:
        kr = max(1, int(round(int(suavizar))))
        rd = int(crecer if crecer is not None else 3) + 3 * kr
        w = (_caja(sat.astype(np.float32), rd) > 0.1 / (2 * rd + 1) ** 2).astype(np.float32)
        w = np.clip(suave(w, 2 * int(suavizar)), 0, 1)
        w[sat] = 1.0
    # La larga se lleva a la escala de la corta con su fondo: (L − cielo_L)/k + cielo_C por canal. Sólo dividir por k
    # dejaba el pedestal de la larga (otra noche, otro cielo) y un escalón que crecía hacia fuera (M31: 9–17 %).
    cel = cielo(C)["_celdas"]
    bL, bC = cielo_por_canal(L, cel), cielo_por_canal(C, cel)
    Lk = np.stack([(L[c] - bL[c]) / ks[c] + bC[c] for c in range(L.shape[0])]).astype(np.float32)
    out = (1 - w)[None] * Lk + w[None] * C
    out = np.clip(out, 0, 1).astype(np.float32)
    # Escalón: en el borde exterior de la máscara (0,02 < w < 0,2) la larga aún es lineal y larga/k debe coincidir con
    # la corta; una diferencia ahí se ve como un anillo tras estirar. (Dentro de la transición la larga ya satura.)
    anillo = (w > 0.02) & (w < 0.2) & ~sat
    escalon = None
    if anillo.sum() > 50:
        # suavizado (radio ~6 px): las dos tomas pueden ser de noches con distinto seeing y, píxel a píxel junto al
        # núcleo, el perfil no coincide aunque el flujo sí (M31 120 s / 60 s: 18 % sin suavizar)
        # por canal y el peor: un escalón de color no se ve en la media de los canales
        # suavizado sólo con píxeles sin recortar en la larga (los recortados del núcleo bajaban la larga en el anillo)
        for c in range(L.shape[0]):
            a = _suave_valido(Lk[c], ~sat, 12)[anillo]
            b = _suave_valido(C[c], ~sat, 12)[anillo]
            e = float(np.median(a / np.maximum(b, 1e-6)) - 1)
            if escalon is None or abs(e) > abs(escalon):
                escalon = e
    info = {"aplicado": True, "razon_larga_corta": _r(k, 3), "dispersion_razon_pct": _r(100 * dispersion, 1),
            "razon_por_canal": [_r(x, 3) for x in ks] if L.shape[0] > 1 else None,
            "estrellas_medidas": rz["n"], "fwhm_px": _r(fwhm, 2) if fwhm else None,
            "apertura_px": _r(radio, 1) if radio else 4, "umbrales": [_r(u, 3) for u in umbrales],
            "mesetas": [_r(m, 3) if m else None for m in mesetas],
            **({"sin_meseta": "La larga no tiene mesetas de saturación: HDR igualmente (regla: siempre), umbral en el "
                              "85 % del máximo de cada canal."} if sin_meseta else {}),
            "sustituido_pct": _r(100.0 * float((w > 0.5).mean()), 3),
            "escalon_transicion_pct": _r(100 * escalon, 1) if escalon is not None else None,
            "mascara": ({"tipo": "distancia", "crecer_px": int(rampa["crecer"]), "rampa_px": int(rampa["ancho"])} if rampa
                        else {"tipo": "dilatar_y_desenfocar", "crecer_px": int(crecer if crecer is not None else 3),
                              "suavizar": suavizar}),
            "_razon": k, "_mapa_l": ([1.0 / x for x in ks], [bC[c] - bL[c] / ks[c] for c in range(L.shape[0])])}
    return out, w, sat, info


def _anillo_comun(sat, L, C, dentro=2, fuera=8, lejos=(16, 64)):
    """Anillo de costura COMÚN a todos los métodos: de `dentro` a `fuera` px de la zona saturada, sin estrellas vecinas
    (manchas del paso alto de la corta > 5 σ, dilatadas 2 px, que no tocan lo saturado), con el cielo por canal de las
    dos tomas y el ruido de la corta; y otro lejano (`lejos`, informativo). Cada método medía en el borde de SU máscara
    (la propia, ~27 px fuera, casi sólo cielo; la de SASpro pegada al núcleo): las cifras no se podían comparar. Ojo:
    junto al núcleo pesan las alas de las estrellas, distintas entre noches (M31 120/60 s: la larga +50–90 % a 2–8 px,
    +30 % a 8–16, +5–12 % a 16–64, igual con cualquier escala), así que sirve para comparar métodos, no como umbral
    (1 dic 2026)."""
    import scipy_cv as ndi
    sf = sat.astype(np.float32)
    d_in = _caja(sf, dentro) > 0.5 / (2 * dentro + 1) ** 2
    d_out = _caja(sf, fuera) > 0.5 / (2 * fuera + 1) ** 2
    l_in = _caja(sf, lejos[0]) > 0.5 / (2 * lejos[0] + 1) ** 2
    l_out = _caja(sf, lejos[1]) > 0.5 / (2 * lejos[1] + 1) ** 2
    Cm = C.mean(axis=0)
    hp = Cm - _caja(Cm, 5)
    s = 1.4826 * float(np.median(np.abs(hp[::4, ::4] - np.median(hp[::4, ::4]))))
    est = _caja((hp > 5 * max(s, 1e-12)).astype(np.float32), 2) > 0.5 / 25
    lab, _ = ndi.label(est)
    toca = np.unique(lab[d_in & (lab > 0)])
    vecinas = est & ~np.isin(lab, toca)
    cel = cielo(C)["_celdas"]
    return {"anillo": d_out & ~d_in & ~vecinas, "lejano": l_out & ~l_in & ~vecinas, "vecinas": vecinas,
            "cielo_l": cielo_por_canal(L, cel),
            "cielo_c": cielo_por_canal(C, cel), "ruido_c": float(cielo(C)["ruido"])}


def _costura_anillo(an, L, C, sat, aL, aC, comun, r=4):
    """Costura por canal en el anillo `an`: larga y corta con el cielo restado, a la escala del resultado (aL, aC por
    canal), suavizadas sólo con píxeles sin recortar, donde la corta pasa de 30 × su ruido (con 3 × pesaban los píxeles
    débiles, donde un error del cielo de cada noche cambia mucho el cociente: M31 a 16–64 px, +25/+29/+56 % con 3 ×,
    +3/+1/+2 % con 30 ×). (por_canal, dispersión) o None."""
    if an.sum() <= 50:
        return None
    por_canal, disp = [], []
    for c in range(L.shape[0]):
        Ls = _suave_valido(L[c] - comun["cielo_l"][c], ~sat, r)[an] * float(aL[c])
        Cs = _suave_valido(C[c] - comun["cielo_c"][c], ~sat, r)[an] * float(aC[c])
        ok = Cs > 30 * comun["ruido_c"] * float(aC[c])
        if ok.sum() < 20:
            return None
        q = Ls[ok] / Cs[ok] - 1
        med = float(np.median(q))
        por_canal.append(med)
        disp.append(1.4826 * float(np.median(np.abs(q - med))))
    return por_canal, disp


ANILLOS_RUIDO = ((0, 2), (2, 4), (4, 8), (8, 16), (16, 32), (32, 64))


def _sigma_mad(x):
    return 1.4826 * float(np.median(np.abs(x - np.median(x))))


def _ruido_anillos(R, L, C, sat, aL, bL, comun, anillos=ANILLOS_RUIDO, area=(6, 600), max_estrellas=1500, min_px=8,
                   semilla=0):
    """Ruido junto a la costura (Frank, 1 dic 2026: costura y ruido se compensan; una rampa ancha baja la costura pero
    mete la corta escalada, varias veces más ruidosa, y deja un disco granuloso alrededor de cada estrella brillante).
    Alrededor de cada núcleo saturado MEDIANO (componente de `sat` con área entre area[0] y area[1] px; los grandes y
    sus 64 px se dejan fuera porque sus alas y su estructura llenan el paso alto), en anillos por distancia al borde del
    núcleo (`anillos`, px), ruido robusto del paso alto (imagen − mediana 5×5, σ por MAD) del resultado R dividido por
    el de la larga llevada a la escala de R (aL·L + bL por canal), en los MISMOS píxeles: los más cercanos a ese núcleo
    que a otro, sin los que pasan de 30 σ en la corta con su cielo restado (alas brillantes: la señal infla el paso
    alto), sin recortados (núcleo, R ≥ 0,9999, corta ≥ 0,98) y sin estrellas vecinas (comun["vecinas"]). Razón 1 = el
    ruido de la larga; en lo sustituido por la corta, ~ el ruido de la corta escalada frente al de la larga. Por anillo
    y canal, la mediana de las razones de cada estrella (mínimo `min_px` píxeles). None si no hay núcleos medianos.
    Ojo: a 0–4 px casi todo pasa de 30 σ en la corta (queda vacío o con pocos píxeles en la pendiente del ala, donde la
    señal, igual en las dos, tira de la razón hacia 1: sintético con corta 4×, 1,2–1,4 a 2–4 px y 3,9–4,2 a 4–16 px)."""
    import scipy_cv as ndi
    lab, n = ndi.label(sat)
    if n == 0:
        return None
    areas = np.bincount(lab.ravel(), minlength=n + 1)
    ids = np.nonzero((areas >= area[0]) & (areas <= area[1]))[0]
    ids = ids[ids > 0]
    if len(ids) == 0:
        return None
    if len(ids) > max_estrellas:
        ids = np.sort(np.random.default_rng(semilla).choice(ids, max_estrellas, replace=False))
    fuera = int(max(b for _, b in anillos))
    grandes = areas > area[1]
    grandes[0] = False
    excl = np.zeros(sat.shape, bool)
    if grandes.any():
        g = grandes[lab].astype(np.float32)
        excl |= _caja(g, fuera) > 0.5 / (2 * fuera + 1) ** 2
    excl |= (R >= 0.9999).any(axis=0) | (C >= 0.98).any(axis=0)
    for c in range(C.shape[0]):
        excl |= (C[c] - float(comun["cielo_c"][c])) > 30 * float(comun["ruido_c"])
    if comun.get("vecinas") is not None:
        excl |= comun["vecinas"]
    objs = ndi.find_objects(lab)
    nc, (H_, W_) = R.shape[0], R.shape[1:]
    m = fuera + 3
    razones = [[[] for _ in anillos] for _ in range(nc)]
    for k in ids:
        sl = objs[k - 1]
        y0, y1 = max(sl[0].start - m, 0), min(sl[0].stop + m, H_)
        x0, x1 = max(sl[1].start - m, 0), min(sl[1].stop + m, W_)
        lb = lab[y0:y1, x0:x1]
        propio = lb == k
        d = ndi.distance_transform_edt(~propio)
        d_todos = ndi.distance_transform_edt(lb == 0)
        ok = (d > 0) & (d <= fuera) & (d <= d_todos + 0.5) & ~excl[y0:y1, x0:x1]
        if ok.sum() < min_px:
            continue
        bandas = [ok & (d > a) & (d <= b) for a, b in anillos]
        for c in range(nc):
            r_ = R[c, y0:y1, x0:x1]
            l_ = L[c, y0:y1, x0:x1]
            hr = r_ - ndi.median_filter(r_, size=5)
            hl = float(aL[c]) * (l_ - ndi.median_filter(l_, size=5))
            for i, b in enumerate(bandas):
                if b.sum() < min_px:
                    continue
                sL = _sigma_mad(hl[b])
                if sL > 0:
                    razones[c][i].append(_sigma_mad(hr[b]) / sL)
    por_canal = [[_r(float(np.median(x)), 3) if len(x) else None for x in rc] for rc in razones]
    estrellas = [len(x) for x in razones[0]]
    i4 = [i for i, (a, b) in enumerate(anillos) if a >= 4 and b <= 32]
    medias = []
    for rc in por_canal:
        v = [rc[i] for i in i4 if rc[i] is not None]
        medias.append(_r(float(np.mean(v)), 3) if v else None)
    validas = [x for x in medias if x is not None]
    return {"anillos_px": [f"{a}-{b}" for a, b in anillos], "razon_por_canal": por_canal, "estrellas_por_anillo": estrellas,
            "nucleos_medianos": int(len(ids)), "media_4_32_por_canal": medias,
            "media_4_32": _r(max(validas), 3) if validas else None}


def _medir_hdr(R, L, C, w, sat, mapa_l, mapa_c, valido=None, comun=None):
    """Medidas comunes de una HDR R (canales, alto, ancho) con su máscara de sustitución w (0 larga – 1 corta), la zona
    saturada de la larga y cómo lleva cada método la larga y la corta a su escala (por canal: a·x + b). Ruido en la
    escala de la CORTA (cada método deja la suya). valido: píxeles sin recortar en la larga con el umbral del método
    (por defecto ~sat); la costura se suaviza sólo con ellos. comun (_anillo_comun): costura_pct en el anillo común,
    con el cielo restado en las dos tomas; la del borde de la máscara de cada método queda en costura_mascara_*."""
    if valido is None:
        valido = ~sat
    aL, bL = (np.asarray(v, np.float32)[:, None, None] for v in mapa_l)
    aC, bC = (np.asarray(v, np.float32)[:, None, None] for v in mapa_c)
    Rl = R.mean(axis=0)
    Lm, Cm = (aL * L + bL).mean(axis=0), (aC * C + bC).mean(axis=0)
    c = cielo(R)
    mx = float(R.max())
    a_corta = float(aC.mean())
    m = {"maximo": _r(mx, 4), "px_sobre_1_pct": _r(100.0 * float((R > 1.0).mean()), 4),
         "px_recortados_pct": _r(100.0 * float((R >= 0.9999).mean()), 4), "cielo": c["cielo"],
         "escala_vs_corta": _r(a_corta, 4), "ruido_cielo_escala_corta": _r(c["ruido"] / max(a_corta, 1e-9), 7),
         "rango_dinamico": _r((mx - c["cielo"]) / max(c["ruido"], 1e-9), 0)}
    if sat.sum() >= 20:
        nl, cl, ll = Rl[sat], Cm[sat], Lm[sat]
        m["nucleo_px"] = int(sat.sum())
        # lo saturado de la larga sólo tiene datos buenos en la corta: cuánto se aparta el resultado de ella
        m["nucleo_desvio_corta_pct"] = _r(100.0 * float(np.median(np.abs(nl - cl) / np.maximum(cl, 1e-6))), 2)
        # meseta que queda: donde la larga recortada y la corta ya no coinciden (> 5 %), píxeles más cerca de la larga
        dif = np.abs(ll - cl) > 0.05 * np.maximum(cl, 1e-6)
        if dif.sum() >= 10:
            m["nucleo_meseta_pct"] = _r(100.0 * float((np.abs(nl - ll) < np.abs(nl - cl))[dif].mean()), 2)
    anillo = (w > 0.02) & (w < 0.5) & ~sat
    if anillo.sum() > 50:
        # por canal: un escalón de color (razón larga/corta distinta por filtro) no se ve en la media de los canales
        # (B33 mono 60/30 s: luminancia 0,4 %, canales ±17 %). costura_pct es la del peor canal.
        Lc, Cc = aL * L + bL, aC * C + bC
        por_canal, disp = [], []
        for c in range(L.shape[0]):
            q = (_suave_valido(Lc[c], valido, 12)[anillo] /
                 np.maximum(_suave_valido(Cc[c], valido, 12)[anillo], 1e-6) - 1)
            med = float(np.median(q))
            por_canal.append(med)
            # un escalón que cambia de signo alrededor de los núcleos no se ve en la mediana
            disp.append(1.4826 * float(np.median(np.abs(q - med))))
        i = int(np.argmax(np.abs(por_canal)))
        m["costura_mascara_pct"] = _r(100.0 * por_canal[i], 2)
        m["costura_mascara_dispersion_pct"] = _r(100.0 * max(disp), 2)
        if L.shape[0] > 1:
            m["costura_mascara_por_canal_pct"] = [_r(100.0 * x, 2) for x in por_canal]
    if comun is None:
        for k in ("pct", "dispersion_pct", "por_canal_pct"):
            if f"costura_mascara_{k}" in m:
                m[f"costura_{k}"] = m[f"costura_mascara_{k}"]
        return m
    # costura comparable: el mismo anillo para todos, cielo restado en las dos tomas (el pedestal no cuenta), suavizado
    # sólo con píxeles sin recortar y sólo donde la corta tiene señal (> 3 × su ruido)
    a_l, a_c = aL[:, 0, 0], aC[:, 0, 0]
    for clave, an, r in (("costura", comun["anillo"], 4), ("costura_lejana", comun.get("lejano"), 12)):
        x = _costura_anillo(an, L, C, sat, a_l, a_c, comun, r) if an is not None else None
        if x is None:
            continue
        por_canal, disp = x
        i = int(np.argmax(np.abs(por_canal)))
        m[f"{clave}_pct"] = _r(100.0 * por_canal[i], 2)
        m[f"{clave}_dispersion_pct"] = _r(100.0 * max(disp), 2)
        m[f"{clave}_px"] = int(an.sum())
        if L.shape[0] > 1:
            m[f"{clave}_por_canal_pct"] = [_r(100.0 * x, 2) for x in por_canal]
    ra = _ruido_anillos(R, L, C, sat, a_l, bL[:, 0, 0], comun)
    if ra is not None:
        m["ruido_anillos"] = ra
    return m
