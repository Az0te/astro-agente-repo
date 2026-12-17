# Planitud del cielo estirado, realce de los brazos débiles de una galaxia y estrellas visibles, para SirilAstroPilot y
# SetiAstroPilot, escrito desde cero en numpy (igual en los dos programas).
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# Comparativa de M31 con cuatro modelos (17 dic 2026). Las notas de Rafael repetían tres fallos en los tres mejores:
#   1. Gradiente en bordes y esquinas tras estirar (Sonnet: banda azul vertical en el 10 % derecho, B −0,035 en la
#      final; Qwen3.8 y Opus: esquinas +0,05 a +0,12 sobre el cielo). En lineal la banda era 2·10⁻⁵ y ninguna medida
#      del gradiente la veía; estirada se ve a simple vista. Se mide en la imagen ya estirada.
#   2. El polvo suave de los brazos exteriores sin realzar: el contraste local trabaja en todo el disco y el núcleo
#      manda; lo débil (justo sobre el cielo) se queda igual.
#   3. Pocas estrellas: el arcsinh a p90 0,07 deja visibles (pico ≥ 0,10) la mitad de las estrellas detectadas en la
#      capa; la final de Qwen3.8, la de más estrellas, estiró la capa dos veces.

import numpy as np

import orton as _o

_caja = _o._caja


def _lum(p):
    return p.mean(axis=0) if p.shape[0] > 1 else p[0]


def _r(x, n=4):
    return None if x is None else round(float(x), n)


# --- 1. Planitud del cielo estirado --------------------------------------------------------------------------------

PLANITUD_TOPE = 0.010       # desvío máximo admitido de un borde o una esquina frente al cielo (imagen estirada, 0–1)
PLANITUD_BANDA = 0.15       # una desviación que no pasa del 15 % exterior se puede recortar; más adentro es gradiente


def _celdas(p, S):
    """Mediana por celdas S×S de cada canal (submuestreo 2 dentro de la celda). Devuelve (C, gh, gw)."""
    c, h, w = p.shape
    gh, gw = h // S, w // S
    q = p[:, :gh * S, :gw * S].reshape(c, gh, S, gw, S)[:, :, ::2, :, ::2]
    return np.median(q.transpose(0, 1, 3, 2, 4).reshape(c, gh, gw, -1), axis=3)


def _oscuras(v, frac=0.3):
    """Mediana de la fracción más oscura de los valores (por canal), con la luminancia para elegir las celdas."""
    L = v.mean(axis=0)
    k = max(1, int(round(frac * L.size)))
    idx = np.argsort(L.ravel())[:k]
    return np.array([float(np.median(v[ch].ravel()[idx])) for ch in range(v.shape[0])])


def planitud(p, tope=PLANITUD_TOPE, banda=PLANITUD_BANDA):
    """Cielo de la imagen estirada: cuatro esquinas (10 % × 10 %) y cuatro franjas de borde (8 %) frente al cielo
    (mediana del 25 % de celdas más oscuras), por canal, con la mitad más oscura de las celdas de cada zona (un brazo o
    una estrella que entra en la franja no cuenta). Con un desvío > tope busca dónde acaba hacia dentro: si acaba antes
    del 15 % exterior es una banda de borde (se recorta: «recorte» en px de la imagen); si sigue, es gradiente (aplanar
    con el fondo por membrana). Devuelve {"pasa", "peor", "zonas", "recorte", "aplanar", "texto"}."""
    p = np.asarray(p, np.float32)
    if p.ndim == 2:
        p = p[None]
    C, h, w = p.shape
    S = max(8, min(h, w) // 48)
    cel = _celdas(p, S)
    _, gh, gw = cel.shape
    L = cel.mean(axis=0)
    k = max(4, int(0.25 * L.size))
    idx = np.argsort(L.ravel())[:k]
    cielo = np.array([float(np.median(cel[ch].ravel()[idx])) for ch in range(C)])
    ey, ex = max(1, int(round(0.10 * gh))), max(1, int(round(0.10 * gw)))
    by, bx = max(1, int(round(0.08 * gh))), max(1, int(round(0.08 * gw)))
    zonas = {
        "esquina sup. izq.": cel[:, :ey, :ex], "esquina sup. dcha.": cel[:, :ey, -ex:],
        "esquina inf. izq.": cel[:, -ey:, :ex], "esquina inf. dcha.": cel[:, -ey:, -ex:],
        "borde izq.": cel[:, ey:-ey, :bx], "borde dcho.": cel[:, ey:-ey, -bx:],
        "borde sup.": cel[:, :by, ex:-ex], "borde inf.": cel[:, -by:, ex:-ex],
    }
    res = {}
    for nom, v in zonas.items():
        d = _oscuras(v.reshape(C, v.shape[1], v.shape[2])) - cielo
        res[nom] = {"desvio_rgb": [_r(x) for x in d], "desvio_max": _r(float(np.max(np.abs(d))))}
    peor_nom = max(res, key=lambda n: res[n]["desvio_max"])
    peor = res[peor_nom]["desvio_max"]
    # Perfil hacia dentro de cada lado: dónde vuelve el cielo (desvío < tope/2 en todos los canales).
    recorte = {"izquierda": 0, "derecha": 0, "arriba": 0, "abajo": 0}
    aplanar = []
    lados = {"izquierda": (cel, 2, False), "derecha": (cel, 2, True), "arriba": (cel, 1, False), "abajo": (cel, 1, True)}
    hasta = {"izquierda": int(np.ceil(banda * gw)), "derecha": int(np.ceil(banda * gw)),
             "arriba": int(np.ceil(banda * gh)), "abajo": int(np.ceil(banda * gh))}
    for lado, (v, eje, rev) in lados.items():
        n = v.shape[eje]
        orden = list(range(n - 1, -1, -1)) if rev else list(range(n))
        desv = []
        for j in orden[: max(hasta[lado] + 4, 2 * hasta[lado])]:
            col = v[:, :, j] if eje == 2 else v[:, j, :]
            desv.append(float(np.max(np.abs(_oscuras(col[:, :, None]) - cielo))))
        if max(desv[:2]) <= tope:
            continue
        dentro = next((i for i, x in enumerate(desv) if x <= tope / 2), None)
        if dentro is not None and dentro <= hasta[lado]:
            recorte[lado] = int((dentro + 1) * S)       # una celda de margen
        else:
            aplanar.append(lado)
    pasa = peor <= tope
    malas = [f"{n} {res[n]['desvio_rgb']}" for n in res if res[n]["desvio_max"] > tope]
    texto = None
    if not pasa:
        texto = (f"Cielo no plano tras estirar: {'; '.join(malas)} (desvío R, G, B frente al cielo {[_r(x) for x in cielo]}; "
                 f"máx {tope:g}).")
        if any(recorte.values()):
            texto += (f" Banda de borde: recorta {', '.join(f'{v} px por la {k}' if k in ('izquierda', 'derecha') else f'{v} px por {k}' for k, v in recorte.items() if v)}"
                      " (recortarVista con rect; el resto del campo es plano).")
        if aplanar:
            texto += (f" Gradiente que entra más del {int(banda * 100)} % por {', '.join(aplanar)}: aplana el fondo (fondoCandidatos, "
                      "candidatos «aplanado») o vuelve al gradiente en lineal con otro candidato.")
    return {"pasa": bool(pasa), "peor": {"zona": peor_nom, "desvio": peor}, "tope": tope,
            "cielo_rgb": [_r(x) for x in cielo], "zonas": res, "recorte_px": recorte, "aplanar": aplanar,
            "celda_px": S, "texto": texto}


def estirado_rapido(p, medio=0.12):
    """Estirado de vista (por canal, como el autoestirado de los programas): punto negro en mediana − 2,8 MAD y MTF que
    lleva la mediana a 'medio'. Sólo para medir la planitud de una imagen lineal como se verá estirada."""
    p = np.asarray(p, np.float32)
    if p.ndim == 2:
        p = p[None]
    out = np.empty_like(p)
    for k in range(p.shape[0]):
        x = p[k]
        m = float(np.median(x[::4, ::4]))
        s = 1.4826 * float(np.median(np.abs(x[::4, ::4] - m)))
        c = max(m - 2.8 * s, 0.0)
        y = np.clip((x - c) / max(1 - c, 1e-6), 0, 1)
        mm = min(max((m - c) / max(1 - c, 1e-6), 1e-6), 0.99)
        b = mm * (medio - 1) / (2 * medio * mm - medio - mm)
        out[k] = ((b - 1) * y) / ((2 * b - 1) * y - b) if 0 < b < 1 else y
    return np.clip(out, 0, 1)


def es_lineal(p):
    return float(np.median(np.asarray(p)[..., ::8, ::8])) < 0.03


def planitud_auto(p, **kw):
    """planitud sobre la imagen tal cual si ya está estirada, o sobre su estirado de vista si es lineal."""
    lin = es_lineal(p)
    r = planitud(estirado_rapido(p) if lin else p, **kw)
    r["medida_sobre"] = "estirado de vista (imagen lineal)" if lin else "imagen estirada"
    return r


def zona_objeto(p, frac=0.05, dilatar=2):
    """Objeto + halo (para que el aplanado no lo toque): celdas cuya luminancia supera cielo + frac × (p99 − cielo),
    crecidas 'dilatar' celdas. En M31 (17 dic 2026) la membrana sin zona bajaba el halo débil un 38 %; con frac 0,05, un 3 %."""
    p = np.asarray(p, np.float32)
    L = _lum(p) if p.ndim == 3 else p
    S = max(8, min(L.shape) // 48)
    cel = _celdas(L[None], S)[0]
    c, hi = float(np.percentile(cel, 10)), float(np.percentile(cel, 99))
    g = cel > c + frac * (hi - c)
    for _ in range(int(dilatar)):
        q = np.pad(g, 1)
        g = q[1:-1, 1:-1] | q[:-2, 1:-1] | q[2:, 1:-1] | q[1:-1, :-2] | q[1:-1, 2:]
    z = np.zeros(L.shape, bool)
    z[:g.shape[0] * S, :g.shape[1] * S] = np.repeat(np.repeat(g, S, 0), S, 1)
    return z


def rect_recorte(forma, recorte):
    """[x0, y0, x1, y1] para recortarVista a partir de recorte_px de planitud."""
    h, w = forma
    return [int(recorte.get("izquierda", 0)), int(recorte.get("arriba", 0)),
            int(w - recorte.get("derecha", 0)), int(h - recorte.get("abajo", 0))]


# --- 2. Brazos débiles de una galaxia ------------------------------------------------------------------------------

DEBIL_NIVELES = {
    # fuerza: cuánto se suma de la señal suavizada sobre el cielo en la banda débil (0,5 = ×1,5 la señal);
    # local: contraste de escala media dentro de la banda (polvo de los brazos); escala en px.
    "suave": {"fuerza": 0.30, "local": 0.25, "escala": 24},
    "medio": {"fuerza": 0.55, "local": 0.40, "escala": 24},
    "fuerte": {"fuerza": 0.85, "local": 0.55, "escala": 24},
    "solo_subir": {"fuerza": 0.55, "local": 0.0, "escala": 24},
}


BANDA_X0 = 0.12   # escala de la banda (fracción del rango cielo–p99): peso = exp(−x / x0)


def banda_debil(L, cielo, ruido, cie=None, obj=None):
    """Límites de la banda débil sacados de esta imagen (17 dic 2026, M31 de Opus: tras un estirado fuerte, Dehaze y
    MLT el ruido del cielo valía 0,007 y la banda fija «cielo + 3–10 ruidos con x0 = 12 % del rango» quedaba vacía: los
    cuatro niveles subían la señal débil < 5 %). El ruido es el de la luminancia suavizada (8 px), la que lleva la
    máscara, medido en el cielo (cie), no el de un píxel; la subida acaba antes de la mitad de lo que hay entre el
    cielo y el p10 del objeto (obj) y x0 es al menos el doble de esa subida, así que siempre queda banda (peso > 0,5)
    y no llega al disco. Devuelve {ini, fin, x0, alto, ruido_s} (fin y alto como señal sobre el cielo)."""
    Ls = _caja(_caja(L.astype(np.float32), 4), 4)
    alto = float(np.percentile(Ls[::4, ::4], 99))
    rango = max(alto - cielo, 1e-4)
    rs = None
    if cie is not None and np.any(cie):
        v = Ls[cie][::7]
        if v.size > 200:
            rs = 1.4826 * float(np.median(np.abs(v - np.median(v))))
    rs = min(float(ruido), rs) if rs else float(ruido)
    rs = max(rs, 1e-5)
    ini, fin = 3 * rs, 10 * rs
    if obj is not None and np.any(obj):
        o10 = float(np.percentile(L[obj][::5], 10)) - cielo
        if o10 > 0:
            fin = min(fin, 0.5 * o10)
    fin = min(fin, 0.25 * rango)
    ini = min(ini, 0.4 * fin)
    x0 = max(BANDA_X0 * rango, 2.0 * fin)
    return {"ini": ini, "fin": fin, "x0": x0, "alto": alto, "ruido_s": rs}


def mascara_debil(L, cielo, ruido, alto=None, banda=None):
    """Peso de la banda débil: 0 en el cielo (hasta cielo + ini), sube a 1 en cielo + fin y decae como exp(−x / x0) con
    x la señal sobre el cielo (luminancia suavizada 8 px). Sin banda (banda_debil), la de antes: ini = 3 ruidos, fin = 10
    ruidos y x0 = 12 % del rango cielo–p99. La subida x·exp(−x/x0) nunca invierte el brillo (pendiente mínima
    1 − 0,14·fuerza): con una banda que se apagaba entre el 35 y el 70 % del rango subía el disco de M31 y le quitaba el
    contraste al polvo de dentro, y con el corte en 10–25 % el borde del disco quedaba más oscuro que el halo subido
    (un foso; 17 dic 2026)."""
    Ls = _caja(_caja(L.astype(np.float32), 4), 4)
    if banda:
        ini, fin, x0 = banda["ini"], banda["fin"], banda["x0"]
    else:
        alto = float(np.percentile(Ls[::4, ::4], 99)) if alto is None else float(alto)
        x0 = BANDA_X0 * max(alto - cielo, 1e-4)
        ini, fin = 3 * ruido, 10 * ruido
    a = np.clip((Ls - (cielo + ini)) / max(fin - ini, 1e-5), 0, 1)
    sube = a * a * (3 - 2 * a)
    return (sube * np.exp(-np.maximum(Ls - cielo, 0) / x0)).astype(np.float32), Ls


def realce_debil(p, cielo, ruido, fuerza=0.55, local=0.4, escala=24, pedestal=0.05, banda=None):
    """Sube la señal débil (lo que está justo sobre el cielo) con la luminancia suavizada (no añade grano) y le da
    contraste de escala media; el cielo y lo brillante quedan igual (máscara de banda). Conserva el color."""
    p = np.asarray(p, np.float32)
    L = _lum(p)
    m, Ls = mascara_debil(L, cielo, ruido, banda=banda)
    # la subida con la luminancia apenas suavizada (3 px): con la de 8 px rellenaba las nubes oscuras de los brazos
    sube = fuerza * np.maximum(_caja(L.astype(np.float32), 1) - cielo, 0)
    det = 0.0
    if local > 0:
        g = _caja(_caja(Ls, max(2, escala // 2)), max(2, escala // 2))
        det = local * (Ls - g)
    L1 = L + m * (sube + det)
    if p.shape[0] == 1:
        return np.clip(L1, 0, 1)[None].astype(np.float32)
    f = (np.clip(L1, 0, 1) + pedestal) / np.maximum(L + pedestal, 1e-6)
    r = (p + pedestal) * f[None] - pedestal
    mx = r.max(axis=0)
    r = np.where(mx > 1, r / np.maximum(mx, 1e-6), r)
    return np.clip(r, 0, 1).astype(np.float32)


def medir_debil(p0, q, cielo, ruido, banda=None):
    """Señal de la banda débil (mediana sobre el cielo), su contraste de escala media, el cielo, el ruido del cielo,
    el cambio en lo brillante (p99,5) y los recortes."""
    L0, L1 = _lum(p0), _lum(q)
    m, Ls0 = mascara_debil(L0, cielo, ruido, banda=banda)
    zona = m > 0.5
    cie = Ls0 < cielo + 1.5 * ruido
    if zona.sum() < 200:
        return {"banda_pct": _r(100.0 * float(zona.mean()), 2)}

    def lc(L):
        Lsm = _caja(L, 2)
        g = _caja(_caja(Lsm, 12), 12)
        d = (Lsm - g)[zona]
        return float(np.percentile(d, 90) - np.percentile(d, 10))

    def rui(L):
        hp = (L - _caja(L, 2))[cie][::3]
        return 1.4826 * float(np.median(np.abs(hp - np.median(hp)))) if hp.size > 50 else None

    s0 = float(np.median(L0[zona])) - cielo
    s1 = float(np.median(L1[zona])) - cielo
    r0, r1 = rui(L0), rui(L1)
    b0, b1 = float(np.percentile(L0[::4, ::4], 99.5)), float(np.percentile(L1[::4, ::4], 99.5))
    c0, c1 = lc(L0), lc(L1)
    return {"banda_pct": _r(100.0 * float(zona.mean()), 2),
            "senal_debil_ganada_pct": _r(100.0 * (s1 / s0 - 1), 1) if s0 > 1e-5 else None,
            "contraste_debil_ganado_pct": _r(100.0 * (c1 / c0 - 1), 1) if c0 > 1e-6 else None,
            "cielo_cambio": _r(float(np.median(L1[cie])) - float(np.median(L0[cie])), 4) if cie.any() else None,
            "ruido_cielo_rel": _r(r1 / r0, 3) if r0 and r1 else None,
            "brillante_cambio": _r(b1 - b0, 4)}


def no_cumple_debil(m, ruido_max=1.10):
    f = []
    if (m.get("ruido_cielo_rel") or 1) > ruido_max:
        f.append(f"ruido del cielo × {m['ruido_cielo_rel']} > {ruido_max}")
    if abs(m.get("cielo_cambio") or 0) > 0.004:
        f.append(f"mueve el cielo {m['cielo_cambio']:+g} (máx ±0,004)")
    if abs(m.get("brillante_cambio") or 0) > 0.01:
        f.append(f"cambia lo brillante (p99,5 {m['brillante_cambio']:+g}; máx ±0,01): toca el disco o el núcleo")
    if (m.get("senal_debil_ganada_pct") or 0) < 5:
        f.append("sube la señal débil menos de un 5 %")
    return f


# --- 3. Estrellas visibles -----------------------------------------------------------------------------------------

VISIBLE = 0.10              # pico de la capa de estrellas estirada que se ve sobre un cielo oscuro
VISIBLES_OBJETIVO = {"galaxia": 80.0, "cumulo": 80.0, None: 80.0}   # 17-dic: Rafael, «entre un 80 a 90 % está bien», todos los tipos
VISIBLES_TOPE = 90.0        # por encima, estrellas de más: se prefiere el que quede en 80–90


def picos_estrellas(L, kappa=8.0, max_picos=60000):
    """Picos de estrella de una capa de estrellas (lineal o estirada): máximos locales 5×5 del paso alto (15 px) por
    encima de kappa σ. Devuelve (ys, xs)."""
    L = np.asarray(L, np.float32)
    hp = L - _caja(L, 7)
    s = 1.4826 * float(np.median(np.abs(hp[::4, ::4] - np.median(hp[::4, ::4]))))
    cand = hp > kappa * max(s, 1e-9)
    # máximo local 5×5 sin scipy: comparar con los 24 vecinos sólo en los candidatos
    ys, xs = np.nonzero(cand)
    h, w = L.shape
    ok = (ys >= 2) & (ys < h - 2) & (xs >= 2) & (xs < w - 2)
    ys, xs = ys[ok], xs[ok]
    v = L[ys, xs]
    es_max = np.ones(ys.size, bool)
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            if dy or dx:
                es_max &= v >= L[ys + dy, xs + dx]
    ys, xs = ys[es_max], xs[es_max]
    if ys.size > max_picos:
        sel = np.linspace(0, ys.size - 1, max_picos).astype(int)
        ys, xs = ys[sel], xs[sel]
    return ys, xs


def visibles_pct(Lq, ys, xs, umbral=VISIBLE):
    """% de los picos detectados que, en la capa estirada Lq, llegan a umbral (máximo 3×3 alrededor del pico)."""
    if ys.size == 0:
        return None
    h, w = Lq.shape
    v = np.zeros(ys.size, np.float32)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            v = np.maximum(v, Lq[np.clip(ys + dy, 0, h - 1), np.clip(xs + dx, 0, w - 1)])
    return 100.0 * float((v >= umbral).mean())


def elegir_visibles(cands, vis, area, objetivo=None, tope=None):
    """Del rango de Rafael (80–90 % visibles): entre los que quedan dentro, el de menos área (estrellas más pequeñas);
    si ninguno entra, el que pasa del tope por menos; si ninguno llega, el que más enseña. Devuelve (cand, en_rango)."""
    objetivo = VISIBLES_OBJETIVO[None] if objetivo is None else objetivo
    tope = VISIBLES_TOPE if tope is None else tope
    cs = [c for c in cands if vis(c) is not None]
    if not cs:
        return None, False
    dentro = [c for c in cs if objetivo <= vis(c) <= tope]
    if dentro:
        return min(dentro, key=area), True
    pasan = [c for c in cs if vis(c) > tope]
    if pasan:
        return min(pasan, key=vis), False
    return max(cs, key=vis), False


def objetivo_visibles(tipo):
    t = str(tipo or "").lower()
    for k in ("galaxia", "cumulo"):
        if k in t or (k == "cumulo" and "cúmulo" in t):
            return VISIBLES_OBJETIVO[k]
    return VISIBLES_OBJETIVO[None]


def borde_fino(p, max_px=64, ref=(64, 160), k_sigma=4.0, frac_pix=0.15, rel_min=0.0, hueco=3):
    """Tercer cuadrado de la verificación de bordes tras alinear (Rafael, 17 dic 2026: «primero un cuadrado grande, después
    uno más pequeño y después uno menor»): 1) rectángulo con datos, 2) franjas con menos subs (ruido), 3) este: columna a
    columna desde cada borde, la mediana (sin el 1/8 de cada esquina) frente a la de las columnas 64–160 hacia dentro; es
    borde malo si se aparta más de max(4 σ de esas medianas, 0,15 σ por píxel). Huecos de hasta 3 px no cortan la franja.
    M31: en los *_rec da 0–1 px; tras BXT, 8–23 px (el marco oscuro y cálido de la final de Opus). Devuelve {lado: px}.
    En una imagen estirada el cielo es tan liso que una caída suave de unos % hacia el borde (viñeteo leve, Sonnet M31)
    pasaría el umbral: ahí se pide además rel_min (fracción del nivel del cielo) y hueco grande, para buscar el último
    borde que se aparta, no sólo los que empiezan en la columna 0."""
    p = np.asarray(p, dtype=np.float32)
    if p.ndim == 2:
        p = p[None]
    out = {"izquierda": 0, "derecha": 0, "arriba": 0, "abajo": 0}
    for c in range(p.shape[0]):
        x = p[c]
        for lado, a in (("izquierda", x), ("derecha", x[:, ::-1]), ("arriba", x.T), ("abajo", x[::-1, :].T)):
            h = a.shape[0]
            if a.shape[1] < 2 * ref[1]:
                continue
            s = a[h // 8: 7 * h // 8]
            cols = np.median(s[:, :ref[1]], axis=0)
            r = cols[ref[0]:ref[1]]
            rm = float(np.median(r))
            sig_med = 1.4826 * float(np.median(np.abs(r - rm)))
            pix = s[:, ref[0]:ref[1]]
            sig_pix = 1.4826 * float(np.median(np.abs(pix - np.median(pix))))
            umbral = max(k_sigma * sig_med, frac_pix * sig_pix, rel_min * abs(rm), 1e-7)
            malo = np.abs(cols[:max_px] - rm) > umbral
            n = 0
            for k in range(min(max_px, len(malo))):
                if malo[k]:
                    n = k + 1
                elif k - n >= hueco:
                    break
            out[lado] = max(out[lado], n)
    return out


def marco_final(p, max_px=48, rel_min=0.10, margen=2):
    """Marco en la imagen final, estirada (M31, 17 dic 2026: BXT dejó los 3–6 px de cada borde ~1 % distintos y el estirado
    fuerte, Dehaze y MLT lo hicieron un marco de 15–23 px, oscuro a la izquierda y cálido abajo). borde_fino con un mínimo
    del 10 % del nivel del cielo y buscando el último borde que se aparta. Un lado que llega a max_px no es un marco sino un
    gradiente de borde (Sonnet M31: verde −25 % en 60+ px a la derecha): no se recorta, se avisa. Devuelve rect
    [x0, y0, x1, y1] con 2 px de margen tras cada marco."""
    b = borde_fino(p, max_px=max_px, rel_min=rel_min, hueco=max_px)
    quitar = {k: (v + margen if 0 < v < max_px else 0) for k, v in b.items()}
    h, w = np.asarray(p).shape[-2:]
    return {"borde_px": b, "quitado_px": quitar, "recorta": any(quitar.values()),
            "rect": [quitar["izquierda"], quitar["arriba"], w - quitar["derecha"], h - quitar["abajo"]],
            "gradiente_borde": [k for k, v in b.items() if v >= max_px]}
