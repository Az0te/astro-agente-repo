# Efecto Orton (resplandor suave) para SirilAstroPilot y SetiAstroPilot, escrito desde cero en numpy.
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# El efecto Orton de la fotografía (Michael Orton, años 80) superpone a la imagen una copia aclarada y desenfocada: las
# zonas brillantes ganan un brillo suave, como un halo luminoso, y el detalle fino sigue debajo. En una nebulosa difusa
# ya estirada da el aspecto «etéreo» de la nube sin subir el ruido (el desenfoque lo promedia).
#
# Modos (los de Photoshop que usan los tutoriales, más el Orton clásico), para comparar a la vista (regla de la guía:
# comparar, no fijar método). Fuentes, 29 nov 2026: script Orton Glow Utility de Paulyman Astro para PixInsight
# (convolución σ 25 px; pantalla al 50 %, luz suave y superponer al 70 %; al final reponer la luminancia original con
# LRGB para no perder nitidez; sobre la starless, estrellas después) y vídeo de SKY STORY en Photoshop (gauss 20 px en
# pantalla al 50 % con «blend if» para que solo afecte a lo brillante).
#   - «pantalla»: 1 − (1 − x)(1 − g) con g = copia desenfocada de la señal SOBRE EL CIELO (cada canal menos su cielo).
#     Aclara y rellena un poco los huecos oscuros junto a lo brillante: el más etéreo.
#   - «luz_suave» y «superponer»: la copia desenfocada y aclarada (sin restar el cielo) oscurece donde es < 0,5 y aclara
#     donde es > 0,5: más contraste de escala grande y más saturación que pantalla (superponer, más fuerte).
#   - «multiplicar» (el Orton clásico, aclarar y multiplicar): x·(1 + k·g) con g = luminancia desenfocada; lo oscuro
#     sigue oscuro y lo brillante brilla más; mismo factor en los tres canales, no cambia el tono.
# En todos, la mezcla va pesada por una «puerta» de luminancia (0 en el cielo, 1 en la señal), como el «blend if» de
# Photoshop: el cielo no cambia. Las estrellas se quitan de la copia antes de desenfocarla (si no, a cada estrella le
# crece un halo); mejor aún, aplicarlo a la starless. detalle: «fino» repone el detalle de < 4 px de la luminancia
# original (lo que el resplandor tapa), «luminancia» repone toda la luminancia original (el LRGB de Paulyman: queda el
# resplandor de color, no el de brillo), «no» lo deja tal cual. Ningún canal sale de 0–1.

import numpy as np


def _caja(x, r):
    """Media en caja (2r+1)² con sumas acumuladas y bordes reflejados."""
    r = int(r)
    if r < 1:
        return np.asarray(x, dtype=np.float32)
    g = np.pad(np.asarray(x, np.float64), r, mode="reflect")
    c = np.cumsum(np.cumsum(g, 0), 1)
    c = np.pad(c, ((1, 0), (1, 0)))
    n = 2 * r + 1
    s = c[n:, n:] - c[:-n, n:] - c[n:, :-n] + c[:-n, :-n]
    return (s / (n * n)).astype(np.float32)


def desenfocar(x, radio):
    """Desenfoque casi gaussiano de σ ≈ radio/2 (tres cajas). Para radios grandes se hace sobre la imagen reducida y se
    vuelve a ampliar (el resultado es suave igual y tarda una fracción)."""
    radio = max(1.0, float(radio))
    b = max(1, int(radio // 8))
    if b > 1:
        h, w = x.shape
        hh, ww = -(-h // b) * b, -(-w // b) * b
        xp = np.pad(x, ((0, hh - h), (0, ww - w)), mode="edge")
        small = xp.reshape(hh // b, b, ww // b, b).mean(axis=(1, 3))
        k = max(1, int(round(radio / b / 2)))
        s = _caja(_caja(_caja(small, k), k), k)
        # ampliación bilineal (sin escalones de b px)
        ys = (np.arange(hh) + 0.5) / b - 0.5
        xs = (np.arange(ww) + 0.5) / b - 0.5
        y0 = np.clip(np.floor(ys).astype(int), 0, s.shape[0] - 1)
        x0 = np.clip(np.floor(xs).astype(int), 0, s.shape[1] - 1)
        y1 = np.clip(y0 + 1, 0, s.shape[0] - 1)
        x1 = np.clip(x0 + 1, 0, s.shape[1] - 1)
        fy = np.clip(ys - y0, 0, 1)[:, None].astype(np.float32)
        fx = np.clip(xs - x0, 0, 1)[None, :].astype(np.float32)
        a = s[y0][:, x0] * (1 - fx) + s[y0][:, x1] * fx
        c = s[y1][:, x0] * (1 - fx) + s[y1][:, x1] * fx
        return (a * (1 - fy) + c * fy)[:h, :w].astype(np.float32)
    k = max(1, int(round(radio / 2)))
    return _caja(_caja(_caja(x, k), k), k)


def _lum(p):
    return p.mean(axis=0) if p.shape[0] > 1 else p[0]


def mascara_estrellas(L, ruido=None):
    """Núcleos de estrella: picos compactos del paso alto (L − caja 11 px) por encima de 5 σ y del percentil 99,5, con
    2 px de margen (el mismo criterio que las zonas de las comparaciones)."""
    hp = L - _caja(L, 5)
    if ruido is None:
        v = hp[::4, ::4]
        ruido = 1.4826 * float(np.median(np.abs(v - np.median(v))))
    est = hp > max(5 * max(ruido, 1e-6), float(np.percentile(hp.ravel()[::7], 99.5)))
    return _caja(est.astype(np.float32), 2) > 0


def _sin_estrellas(x, libre, radio):
    """Desenfoque normalizado que ignora las estrellas: Σ(x·libre) / Σ(libre)."""
    num = desenfocar(x * libre, radio)
    den = desenfocar(libre, radio)
    return np.where(den > 0.05, num / np.maximum(den, 1e-3), desenfocar(x, radio)).astype(np.float32)


def preparar(p, cielo_rgb=None, estrellas=None):
    """Lo que no depende del modo ni de la fuerza: cielo por canal, luminancia y máscara de estrellas."""
    p = np.asarray(p, dtype=np.float32)
    L = _lum(p)
    if cielo_rgb is None:
        cielo_rgb = [float(np.percentile(p[c, ::8, ::8], 10)) for c in range(p.shape[0])]
    if estrellas is None:
        estrellas = mascara_estrellas(L)
    return {"p": p, "L": L, "cielo": [float(c) for c in cielo_rgb], "libre": (~estrellas).astype(np.float32),
            "estrellas_pct": 100.0 * float(estrellas.mean()), "_copias": {}}


def _copia(prep, sigma):
    """Copias desenfocadas (σ en px; sin estrellas), por canal: la de la señal sobre el cielo (para pantalla) y la tal
    cual (luz suave, superponer), su luminancia y la puerta de luminancia. Se guardan por σ para no repetirlas."""
    clave = int(round(sigma))
    if clave in prep["_copias"]:
        return prep["_copias"][clave]
    p, libre = prep["p"], prep["libre"]
    radio = 2.0 * float(sigma)
    b = np.stack([_sin_estrellas(p[c], libre, radio) for c in range(p.shape[0])])
    cie = np.asarray(prep["cielo"], dtype=np.float32)[:, None, None]
    g = np.clip(b - cie, 0, None)
    gL = _lum(g)
    # Puerta: 0 hasta el percentil 25 de la copia (cielo), 1 desde el percentil 60, suave (smoothstep). Sin ella el ruido
    # positivo del cielo (la mitad que queda tras restar el cielo) aclaraba el fondo.
    lo = float(np.percentile(gL[::8, ::8], 25))
    hi = max(float(np.percentile(gL[::8, ::8], 60)), lo + 1e-4)
    w = np.clip((gL - lo) / (hi - lo), 0, 1)
    w = (w * w * (3 - 2 * w)).astype(np.float32)
    tope = max(float(np.percentile(gL[::4, ::4], 99.5)), 1e-4)
    prep["_copias"][clave] = (b, g, gL, w, tope)
    return prep["_copias"][clave]


def _luz_suave(a, b):
    """Luz suave (fórmula W3C/Photoshop): b < 0,5 oscurece, b > 0,5 aclara, suave."""
    d = np.where(a <= 0.25, ((16 * a - 12) * a + 4) * a, np.sqrt(np.clip(a, 0, None)))
    return np.where(b <= 0.5, a - (1 - 2 * b) * a * (1 - a), a + (2 * b - 1) * (d - a))


def _superponer(a, b):
    """Superponer (overlay): multiplica en las sombras de la base y pantalla en sus luces."""
    return np.where(a < 0.5, 2 * a * b, 1 - 2 * (1 - a) * (1 - b))


def _reponer(p, q, detalle):
    """Repone la luminancia original: toda ('luminancia', el LRGB de Paulyman) o sólo el detalle de < 4 px ('fino'; con
    < 2 px el detalle fino medido seguía en 0,92 tras pantalla al 50 %, con < 4 px en 1,00).
    El color va por cociente con pedestal 0,05 (como el contraste de escala grande) y sin pasar de 1."""
    if detalle in (None, "no", False):
        return q
    L0, L1 = _lum(p), _lum(q)
    if detalle == "luminancia":
        Ln = L0
    elif detalle == "fino":
        Ln = L1 + (L0 - _caja(L0, 4)) - (L1 - _caja(L1, 4))
    else:
        raise ValueError(f"detalle desconocido: {detalle} (no, fino o luminancia).")
    if q.shape[0] == 1:
        return np.clip(Ln[None], 0, 1)
    f = (np.clip(Ln, 0, 1) + 0.05) / np.maximum(L1 + 0.05, 1e-6)
    r = (q + 0.05) * f[None] - 0.05
    mx = r.max(axis=0)
    r = np.where(mx > 1, r / np.maximum(mx, 1e-6), r)
    return np.clip(r, 0, 1)


MODOS = ("pantalla", "luz_suave", "superponer", "multiplicar")


def candidatos(alto, ancho, modos=None, sigmas=None, fuerzas=None, detalle=None, maximo=16):
    """Lista de (modo, σ, fuerza, detalle) a comparar. Por defecto, los puntos de partida de los tutoriales (pantalla al
    50 %, luz suave al 70 %, superponer al 50 %) con σ por tamaño de imagen y ×2,5, la versión de Paulyman (luminancia
    original repuesta) y el Orton clásico. Con modos/sigmas/fuerzas/detalle se hace la combinación de lo que se pase."""
    s = sigma_por_defecto(alto, ancho)
    if not (modos or sigmas or fuerzas or detalle):
        g = int(round(2.5 * s))
        return [("pantalla", s, 0.5, "fino"), ("pantalla", g, 0.5, "fino"), ("pantalla", s, 0.5, "luminancia"),
                ("luz_suave", s, 0.4, "fino"), ("luz_suave", s, 0.7, "fino"), ("superponer", s, 0.5, "fino"),
                ("multiplicar", s, 0.5, "fino"), ("multiplicar", g, 0.5, "fino")]
    defecto_f = {"pantalla": 0.5, "luz_suave": 0.7, "superponer": 0.5, "multiplicar": 0.5}
    out = []
    for m in (modos or MODOS):
        if m not in MODOS:
            raise ValueError(f"Modo desconocido: {m} ({', '.join(MODOS)}).")
        for sg in (sigmas or [s]):
            for f in (fuerzas or [defecto_f[m]]):
                out.append((m, max(1, int(round(float(sg)))), float(f), detalle or "fino"))
    return out[:int(maximo)]


def nombre(modo, sigma, fuerza, detalle):
    t = {"pantalla": "pantalla", "luz_suave": "luz suave", "superponer": "superponer",
         "multiplicar": "multiplicar (Orton clásico)"}[modo]
    d = {"fino": ", detalle fino repuesto", "luminancia": ", luminancia original repuesta (LRGB)", "no": ""}[detalle]
    return f"Orton {t} {round(100 * fuerza)} %, σ {sigma} px{d}"


def no_cumple(m, m0=None, detalle_min=0.85, sat_max_pct=40.0, oscurece_max_pct=25.0):
    """Motivos para descartar un candidato a partir de sus medidas (las de medir() más sat_ganada_pct,
    dominante_cielo_pct y recortes nuevos)."""
    fal = []
    if m.get("cielo_sube_pct") is not None and m["cielo_sube_pct"] > 5.0:
        fal.append(f"el cielo sube un {round(m['cielo_sube_pct'], 1)} % (> 5 %)")
    if m.get("detalle_fino_rel") is not None and m["detalle_fino_rel"] < detalle_min:
        fal.append(f"pierde detalle fino: × {round(m['detalle_fino_rel'], 3)} < {detalle_min}")
    if m.get("sat_ganada_pct") is not None and m["sat_ganada_pct"] > sat_max_pct:
        fal.append(f"satura demasiado (+{round(m['sat_ganada_pct'])} % > {sat_max_pct:g} %): la saturación, después, con saturacionCandidatos")
    if m.get("brillo_objeto_pct") is not None and m["brillo_objeto_pct"] < -oscurece_max_pct:
        fal.append(f"oscurece el objeto un {round(-m['brillo_objeto_pct'])} %")
    if m0 is not None:
        if m.get("dominante_cielo_pct") is not None and m["dominante_cielo_pct"] - m0.get("dominante_cielo_pct", 0) > 1.0:
            fal.append(f"el cielo gana color: dominante {m0.get('dominante_cielo_pct')} → {m['dominante_cielo_pct']} %")
        if m.get("altos_pct", 0) - m0.get("altos_pct", 0) > 0.01:
            fal.append("recortes altos nuevos")
    return fal


def elegir(cands):
    """Recomendado: entre los que cumplen, el de más relieve de escala grande sin perder detalle fino
    (escala_grande_rel × min(detalle_fino_rel, 1)). Es una sugerencia: el Orton es estético, se elige a la vista."""
    ok = [c for c in cands if not c.get("no_cumple") and (c["metricas"].get("escala_grande_rel") or 0) > 1.02]
    if not ok:
        return None
    return max(ok, key=lambda c: (c["metricas"].get("escala_grande_rel") or 0) * min(c["metricas"].get("detalle_fino_rel") or 0, 1.0))


def aplicar(prep, modo="pantalla", sigma=25, fuerza=0.5, detalle="fino"):
    """Imagen con el efecto Orton. fuerza = opacidad 0–1 de la capa de resplandor. Devuelve float32 (canales, alto,
    ancho) en 0–1."""
    p = prep["p"]
    k = float(np.clip(fuerza, 0.0, 1.0))
    b, g, gL, w, tope = _copia(prep, sigma)
    if modo == "pantalla":
        m = 1.0 - (1.0 - p) * (1.0 - np.clip(g, 0, 1))
    elif modo in ("luz_suave", "superponer"):
        # Copia «sobreexpuesta» como en el Orton de la fotografía (la capa de arriba se aclara con pantalla sobre sí
        # misma, 1 − (1 − b)²): sin aclarar, en una nebulosa estirada (casi todo < 0,5) estos modos sólo oscurecían
        # (−30 % de brillo del objeto en la prueba sintética).
        ba = 1.0 - (1.0 - np.clip(b, 0, 1)) ** 2
        m = _luz_suave(p, ba) if modo == "luz_suave" else _superponer(p, ba)
    elif modo == "multiplicar":
        f = 1.0 + np.clip(gL / tope, 0, 1)
        m = p * f[None]
        # lo que sube se escala por (1 − x): nada pasa de 1 y lo ya brillante casi no cambia (sin recortes en núcleos)
        m = p + (m - p) * (1.0 - p)
    else:
        raise ValueError(f"Modo desconocido: {modo} ({', '.join(MODOS)}).")
    q = np.clip(p + k * w[None] * (m - p), 0, 1)
    return _reponer(p, q, detalle).astype(np.float32)


def sigma_por_defecto(alto, ancho):
    """σ ≈ lado corto / 160 (25 px en una toma de 4000 px, el valor de partida de Paulyman Astro), mínimo 6 px."""
    return max(6, int(round(min(alto, ancho) / 160.0)))


def medir(L0, L1, obj, cielo_px, banda=(1, 4)):
    """Medidas del efecto: brillo del objeto (mediana, después/antes), nivel del cielo, detalle fino conservado
    (energía de la banda 1–4 px en el objeto, después/antes) y contraste de escala media."""
    out = {}
    if obj is not None and obj.any():
        b0 = float(np.median(L0[obj]))
        b1 = float(np.median(L1[obj]))
        out["brillo_objeto_pct"] = 100.0 * (b1 / max(b0, 1e-6) - 1.0)
        D0 = _caja(L0, banda[0]) - _caja(L0, banda[1])
        D1 = _caja(L1, banda[0]) - _caja(L1, banda[1])
        e0 = float(np.mean(D0[obj] ** 2))
        out["detalle_fino_rel"] = float(np.sqrt(float(np.mean(D1[obj] ** 2)) / max(e0, 1e-18)))
        # «Suavidad» del resplandor: estructura grande (32–256 px) del objeto, después / antes
        s0 = desenfocar(L0, 32) - desenfocar(L0, 256)
        s1 = desenfocar(L1, 32) - desenfocar(L1, 256)
        out["escala_grande_rel"] = float(np.std(s1[obj]) / max(float(np.std(s0[obj])), 1e-9))
    if cielo_px is not None and cielo_px.any():
        c0 = float(np.median(L0[cielo_px]))
        c1 = float(np.median(L1[cielo_px]))
        out["cielo_antes"] = c0
        out["cielo"] = c1
        out["cielo_sube_pct"] = 100.0 * (c1 / max(c0, 1e-6) - 1.0)
    return out
