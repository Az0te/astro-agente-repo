# Contraste del polvo y color por tono para SirilAstroPilot y SetiAstroPilot, escrito desde cero en numpy.
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# Nebulosas oscuras, polvo e IFN (30 nov 2026). Recoge lo que repiten cinco tutoriales (Naztronomy en PixInsight y en
# Siril, The Space Koala, Benjamin DeHaven, Adam Block), escrito desde cero:
#   - Contraste limitado por rango de luminancia (como el «Luminance Range Limiting» de VeraLux Curves: curva en S sólo
#     entre el 28 y el 72 % de luminancia, con transición suave): el contraste cae en los medios tonos del polvo; el
#     cielo no gana ruido y las luces no se queman.
#   - «Bajar el fondo y subir la nube»: curva que fija el cielo, lo baja un poco (sin recortar) y sube la nube.
#   - Realce del fondo débil (gran escala sumada a través de una máscara invertida de luminancia) y realce de
#     estructuras oscuras (oscurecer lo que es más oscuro que su entorno de gran escala), los de la ficha 05-boost.
#   - Color por tono (como Selective Color Correction): máscara por tono y croma en Lab (amarillo-pardo del polvo, rojo
#     Hα, azul de reflexión…) reforzada y difuminada, limitada en sombras para que no coja el fondo, y ajuste de
#     luminosidad, saturación y contraste dentro de ella.
# Todo trabaja sobre la imagen ya estirada (0–1), mejor la starless. El CLAHE suave (límite 2, rejilla 4) lo pone cada
# programa con su CLAHE (Siril: comando clahe; SASpro: _clahe), no está aquí. Ningún canal sale de 0–1.

import numpy as np

import orton as _o

_caja = _o._caja
desenfocar = _o.desenfocar


def lum(p):
    return p.mean(axis=0) if p.shape[0] > 1 else p[0]


def con_luminancia(p, L1, pedestal=0.05):
    """Cambia la luminancia conservando el color (cociente con pedestal, como _reponer de orton) y sin pasar de 1."""
    L1 = np.clip(L1, 0, 1)
    if p.shape[0] == 1:
        return L1[None].astype(np.float32)
    f = (L1 + pedestal) / np.maximum(lum(p) + pedestal, 1e-6)
    r = (p + pedestal) * f[None] - pedestal
    mx = r.max(axis=0)
    r = np.where(mx > 1, r / np.maximum(mx, 1e-6), r)
    return np.clip(r, 0, 1).astype(np.float32)


def _suave01(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def _monotona(xs, ys, x):
    """Interpolación cúbica monótona (Fritsch–Carlson): curva sin escalones ni rebotes por los puntos dados."""
    xs = np.asarray(xs, np.float64)
    ys = np.asarray(ys, np.float64)
    h = np.diff(xs)
    d = np.diff(ys) / h
    m = np.zeros_like(ys)
    m[1:-1] = np.where(d[:-1] * d[1:] > 0, 2 / (1 / np.where(d[:-1] == 0, 1e-12, d[:-1]) + 1 / np.where(d[1:] == 0, 1e-12, d[1:])), 0)
    m[0], m[-1] = d[0], d[-1]
    i = np.clip(np.searchsorted(xs, x) - 1, 0, len(h) - 1)
    t = (x - xs[i]) / h[i]
    h00 = 2 * t ** 3 - 3 * t ** 2 + 1
    h10 = t ** 3 - 2 * t ** 2 + t
    h01 = -2 * t ** 3 + 3 * t ** 2
    h11 = t ** 3 - t ** 2
    return (h00 * ys[i] + h10 * h[i] * m[i] + h01 * ys[i + 1] + h11 * h[i] * m[i + 1]).astype(np.float32)


# --- Contraste ----------------------------------------------------------------------------------------------------

def curva_rango(p, lo=0.28, hi=0.72, transicion=0.25, fuerza=0.5):
    """Curva en S sólo entre lo y hi (luminancia 0–1), con una transición suave de 'transicion'·(hi − lo) a cada lado
    (fuera, sin cambio). fuerza 0–1 = cuánto sube la pendiente en el centro del rango (1 + fuerza)."""
    L = lum(p)
    a = max(float(hi) - float(lo), 1e-3)
    t = np.clip((L - lo) / a, 0, 1)
    s = t - float(fuerza) * np.sin(2 * np.pi * t) / (2 * np.pi)
    f = max(float(transicion) * a, 1e-4)
    w = _suave01((L - (lo - f)) / f) * _suave01(((hi + f) - L) / f)
    return con_luminancia(p, L + w * (s - t) * a)


def bajar_fondo_subir_nube(p, cielo, nube, bajada=0.15, subida=0.12, ruido=0.0):
    """Curva por puntos: 0→0, cielo→cielo·(1 − bajada), cielo + 3σ con la misma pendiente que abajo, nube→nube·
    (1 + subida), 1→1 (monótona; nada nuevo a 0). El punto de cielo + 3σ deja la pendiente < 1 en el ruido del
    cielo: sin él la subida empezaba en el cielo y el ruido del cielo salía × 1,6–1,8 (prueba sintética, 30 nov 2026).
    cielo y nube = luminancia del cielo y mediana de la nube; ruido = σ del cielo."""
    c = float(np.clip(cielo, 0.005, 0.6))
    e = max(3.0 * float(ruido), 0.005)
    n = float(np.clip(max(nube, c + 2 * e), c + 2 * e, 0.95))
    k = 1 - float(bajada)
    xs = [0.0, c, c + e, n, 1.0]
    ys = [0.0, c * k, (c + e) * k, min(n * (1 + float(subida)), 0.5 * (n + 1)), 1.0]
    L = lum(p)
    return con_luminancia(p, _monotona(xs, ys, L))


def fondo_debil(p, cielo, fuerza=0.4, radio=None):
    """Realce del fondo débil (05-boost): suma la gran escala de la señal sobre el cielo a través de una máscara
    invertida de luminancia; sube lo débil y extenso sin quemar lo brillante ni el ruido fino."""
    L = lum(p)
    radio = radio or max(16, int(round(min(L.shape) / 60)))
    G = np.clip(desenfocar(L, radio) - float(cielo), 0, None)
    hi = max(float(np.percentile(L[::4, ::4], 98)), float(cielo) + 1e-3)
    inv = 1 - _suave01((desenfocar(L, 4) - cielo) / (hi - cielo))
    puerta = _suave01((desenfocar(L, 4) - cielo) / max(0.02, 0.1 * (hi - cielo)))   # el cielo puro no se toca
    return con_luminancia(p, L + float(fuerza) * inv * puerta * G)


def mapa_oscuro(p, radio=None):
    """Lo que es más oscuro que su entorno de gran escala: max(L_grande − L_suave, 0), suavizado a 2 px."""
    L = lum(p)
    radio = radio or max(16, int(round(min(L.shape) / 50)))
    return np.clip(desenfocar(L, radio) - desenfocar(L, 2), 0, None).astype(np.float32)


def moteado(D):
    """Fracción de la energía del mapa oscuro en escalas < 4 px: > 0,5 = es ruido moteado, no estructura (la ficha
    05-boost lo pide mirar antes de aceptar el realce)."""
    fino = D - _caja(D, 2)
    return float(np.sum(fino ** 2) / max(float(np.sum((D - D.mean()) ** 2)), 1e-18))


def mapa_en_cielo(D, cielo_px, polvo):
    """Mapa oscuro medio en el cielo / en el polvo. Un mapa que sigue estructuras reales es mucho mayor en el polvo;
    si en el cielo sale casi igual, es moteado de escala media (10–20 px), que moteado() no ve (prueba real de una
    nebulosa oscura, 30 nov 2026)."""
    if cielo_px is None or polvo is None or not cielo_px.any() or not polvo.any():
        return None
    return float(D[cielo_px].mean()) / max(float(D[polvo].mean()), 1e-9)


def estructuras_oscuras(p, cielo, fuerza=0.5, radio=None):
    """Realce de estructuras oscuras (05-boost): oscurece sólo lo que es más oscuro que su entorno, fuera del cielo y
    sin bajar de él (nada nuevo a 0)."""
    L = lum(p)
    D = mapa_oscuro(p, radio)
    puerta = _suave01((desenfocar(L, 8) - cielo) / 0.03)
    L1 = L - float(fuerza) * D * puerta
    L1 = np.maximum(L1, np.minimum(L, float(cielo)))
    return con_luminancia(p, L1), D


CONTRASTE = ("rango_28_72", "rango_30_82", "rango_auto", "rango_auto_fuerte", "fondo_nube_suave", "fondo_nube_medio", "fondo_debil",
             "estructuras_oscuras")


def contraste_candidatos(metodos=None):
    """(clave, nombre, parámetros). Por defecto: los puntos de partida de los tutoriales."""
    t = {
        "rango_28_72": ("Curva S en el rango 28–72 %, transición 25 %, fuerza 0,5", dict(lo=0.28, hi=0.72, transicion=0.25, fuerza=0.5)),
        "rango_28_72_fuerte": ("Curva S en el rango 28–72 %, transición 25 %, fuerza 0,8", dict(lo=0.28, hi=0.72, transicion=0.25, fuerza=0.8)),
        "rango_30_82": ("Curva S en el rango 30–82 %, transición 25 %, fuerza 0,5", dict(lo=0.30, hi=0.82, transicion=0.25, fuerza=0.5)),
        "rango_auto": ("Curva S en el rango medido del polvo (cielo + 3 σ a p98), fuerza 0,5", dict(auto=True, fuerza=0.5)),
        "rango_auto_fuerte": ("Curva S en el rango medido del polvo (cielo + 3 σ a p98), fuerza 0,9", dict(auto=True, fuerza=0.9)),
        "fondo_nube_suave": ("Bajar fondo 5 %, subir nube 10 %", dict(bajada=0.05, subida=0.10)),
        "fondo_nube_medio": ("Bajar fondo 10 %, subir nube 20 %", dict(bajada=0.10, subida=0.20)),
        "fondo_debil": ("Realce del fondo débil 0,4", dict(fuerza=0.4)),
        "estructuras_oscuras": ("Realce de estructuras oscuras 0,5", dict(fuerza=0.5)),
    }
    claves = list(metodos or CONTRASTE)
    out = []
    for k in claves:
        if k not in t:
            raise ValueError(f"Método desconocido: {k} ({', '.join(t)}; el CLAHE lo pone el programa).")
        out.append((k, t[k][0], t[k][1]))
    return out


def aplicar_contraste(p, clave, params, cielo, ruido, nube):
    """Devuelve (imagen, extra). extra lleva el mapa oscuro y su moteado en el realce de estructuras oscuras."""
    if clave.startswith("rango"):
        q = dict(params)
        if q.pop("auto", False):
            L = lum(p)
            q["lo"] = float(cielo + 3 * ruido)
            q["hi"] = max(float(np.percentile(L[::4, ::4], 98)), q["lo"] + 0.05)
            q["transicion"] = 0.25
        return curva_rango(p, **q), {"rango": [round(q["lo"], 3), round(q["hi"], 3)]}
    if clave.startswith("fondo_nube"):
        return bajar_fondo_subir_nube(p, cielo, nube, ruido=ruido, **params), {}
    if clave == "fondo_debil":
        return fondo_debil(p, cielo, **params), {}
    if clave == "estructuras_oscuras":
        q, D = estructuras_oscuras(p, cielo, **params)
        return q, {"mapa_oscuro": D, "moteado": round(moteado(D), 3)}
    raise ValueError(clave)


def celdas_contraste(L, zona, S=64, minimo=0.5):
    """Contraste local: mediana, en las celdas de S px con al menos 'minimo' de la zona, del rango p10–p90."""
    h, w = L.shape
    v = []
    for y in range(0, h - S + 1, S):
        for x in range(0, w - S + 1, S):
            z = zona[y:y + S, x:x + S]
            if z.mean() >= minimo:
                b = L[y:y + S, x:x + S][z]
                v.append(float(np.percentile(b, 90) - np.percentile(b, 10)))
    return float(np.median(v)) if v else None


def ruido_px(L, zona):
    """σ del ruido por diferencias entre vecinos en la zona."""
    d = (L[:, 1:] - L[:, :-1])[zona[:, 1:] & zona[:, :-1]]
    if d.size < 50:
        return None
    return float(1.4826 * np.median(np.abs(d - np.median(d))) / np.sqrt(2))


def zona_polvo(L, cielo, ruido, estrellas=None):
    """Polvo y nebulosidad débil: luminancia suavizada entre cielo + 3 σ y el percentil 95, sin estrellas."""
    Ls = desenfocar(L, 4)
    hi = max(float(np.percentile(Ls[::4, ::4], 95)), cielo + 4 * ruido + 1e-3)
    z = (Ls > cielo + 3 * ruido) & (Ls < hi)
    if estrellas is not None:
        z &= ~estrellas
    return z


def croma(p):
    if p.shape[0] < 3:
        return np.zeros(p.shape[1:], np.float32)
    return (p.max(axis=0) - p.min(axis=0)).astype(np.float32)


def medir_contraste(p0, q, polvo, cielo_px):
    L0, L1 = lum(p0), lum(q)
    m = {}
    c0, c1 = celdas_contraste(L0, polvo), celdas_contraste(L1, polvo)
    if c0 and c1 is not None:
        m["contraste_polvo_ganado_pct"] = 100.0 * (c1 / c0 - 1)
    if cielo_px is not None and cielo_px.any():
        r0, r1 = ruido_px(L0, cielo_px), ruido_px(L1, cielo_px)
        if r0 and r1 is not None:
            m["ruido_cielo_rel"] = r1 / r0
        m["cielo_antes"] = float(np.median(L0[cielo_px]))
        m["cielo"] = float(np.median(L1[cielo_px]))
        k0, k1 = float(croma(p0)[cielo_px].mean()), float(croma(q)[cielo_px].mean())
        m["croma_cielo_rel"] = k1 / max(k0, 1e-6)
    if polvo.any():
        # Ruido en el borde débil del polvo (el 20 % más tenue): una curva empinada justo encima del cielo lo dispara y
        # el borde sale moteado aunque el cielo puro no cambie (sintético, 30 nov 2026: bajar fondo 20 % y subir nube).
        Ls = desenfocar(L0, 4)
        borde = polvo & (Ls < np.percentile(Ls[polvo], 20))
        r0, r1 = ruido_px(L0, borde), ruido_px(L1, borde)
        if r0 and r1 is not None:
            m["ruido_borde_rel"] = r1 / r0
        m["brillo_polvo_pct"] = 100.0 * (float(np.median(L1[polvo])) / max(float(np.median(L0[polvo])), 1e-6) - 1)
    m["ceros_nuevos_pct"] = 100.0 * float(((q.min(axis=0) <= 0) & (p0.min(axis=0) > 0)).mean())
    m["altos_nuevos_pct"] = 100.0 * float(((q.max(axis=0) >= 0.999) & (p0.max(axis=0) < 0.999)).mean())
    return m


def no_cumple_contraste(m, ruido_max=1.25, borde_max=1.15, borde_abs_max=1.4, cielo_max=0.03, croma_max=1.25,
                        moteado_max=0.5, mapa_cielo_max=0.6):
    fal = []
    if m.get("ruido_cielo_rel") is not None and m["ruido_cielo_rel"] > ruido_max:
        fal.append(f"sube el ruido del cielo × {round(m['ruido_cielo_rel'], 2)} (> {ruido_max:g})")
    # El ruido del borde se compara con lo que sube el contraste: un estirado sube los dos por igual (la SNR no cambia).
    g = 1 + max(m.get("contraste_polvo_ganado_pct") or 0, 0) / 100.0
    if m.get("ruido_borde_rel") is not None and m["ruido_borde_rel"] / g > borde_max:
        fal.append(f"el borde débil del polvo sale moteado: ruido × {round(m['ruido_borde_rel'], 2)} con contraste × "
                   f"{round(g, 2)} (> {borde_max:g} veces lo que sube el contraste)")
    # Además, un tope absoluto: en una nebulosa oscura real, bajar fondo 10 % y subir nube 20 % daba ruido del borde
    # × 1,52 con contraste × 1,86 (pasaba el relativo) y al 100 % el borde salía con sal y pimienta; × 1,29 se veía bien.
    if m.get("ruido_borde_rel") is not None and m["ruido_borde_rel"] > borde_abs_max:
        fal.append(f"el borde débil del polvo gana grano: ruido × {round(m['ruido_borde_rel'], 2)} (> {borde_abs_max:g})")
    if m.get("cielo") is not None and abs(m["cielo"] - m["cielo_antes"]) > cielo_max:
        fal.append(f"mueve el cielo {round(m['cielo_antes'], 3)} → {round(m['cielo'], 3)}")
    if m.get("croma_cielo_rel") is not None and m["croma_cielo_rel"] > croma_max:
        fal.append(f"el cielo gana croma × {round(m['croma_cielo_rel'], 2)}")
    if m.get("ceros_nuevos_pct", 0) > 0.05:
        fal.append(f"recorta negros nuevos ({round(m['ceros_nuevos_pct'], 2)} %)")
    if m.get("altos_nuevos_pct", 0) > 0.01:
        fal.append(f"quema luces nuevas ({round(m['altos_nuevos_pct'], 3)} %)")
    if m.get("contraste_polvo_ganado_pct") is not None and abs(m["contraste_polvo_ganado_pct"]) < 1.0 and abs(m.get("brillo_polvo_pct") or 0) < 1.0:
        fal.append("no cambia el polvo (el rango de la curva no cae en la luminancia de esta imagen)")
    if m.get("moteado") is not None and m["moteado"] > moteado_max:
        fal.append(f"el mapa de estructuras oscuras es ruido moteado ({m['moteado']} > {moteado_max:g}): no usar")
    if m.get("mapa_en_cielo") is not None and m["mapa_en_cielo"] > mapa_cielo_max:
        fal.append(f"el mapa de estructuras oscuras sale casi igual en el cielo que en el polvo ({round(m['mapa_en_cielo'], 2)}"
                   f" > {mapa_cielo_max:g}): es moteado, no estructura")
    return fal


def elegir_contraste(cands):
    """El que más sube el contraste del polvo y cumple (≥ +3 %)."""
    ok = [c for c in cands if not c.get("no_cumple") and (c["metricas"].get("contraste_polvo_ganado_pct") or 0) >= 3]
    return max(ok, key=lambda c: c["metricas"]["contraste_polvo_ganado_pct"]) if ok else None


# --- Color por tono -----------------------------------------------------------------------------------------------

def _lin(v):
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def _enc(v):
    v = np.clip(v, 0, None)
    return np.where(v <= 0.0031308, 12.92 * v, 1.055 * v ** (1 / 2.4) - 0.055)


_M = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]])
_Mi = np.linalg.inv(_M)
_W = np.array([0.95047, 1.0, 1.08883])


def a_lab(p):
    """RGB 0–1 (imagen estirada, tomada como sRGB) → L* a* b*."""
    x = np.tensordot(_M, _lin(np.clip(p, 0, 1).astype(np.float64)), axes=1) / _W[:, None, None]
    f = np.where(x > 216 / 24389, np.cbrt(x), (24389 / 27 * x + 16) / 116)
    return np.stack([116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])])


def de_lab(lab):
    fy = (lab[0] + 16) / 116
    fx = fy + lab[1] / 500
    fz = fy - lab[2] / 200
    f = np.stack([fx, fy, fz])
    x = np.where(f ** 3 > 216 / 24389, f ** 3, (116 * f - 16) / (24389 / 27)) * _W[:, None, None]
    return np.clip(_enc(np.tensordot(_Mi, x, axes=1)), 0, 1).astype(np.float32)


# Centro (grados de tono h en Lab) y semiancho. Polvo: amarillo-pardo; rojo: Hα en banda ancha; azul: reflexión.
TONOS = {"rojo": (35, 35), "amarillo_pardo": (75, 35), "verde": (140, 35), "cian": (200, 30), "azul": (275, 40),
         "magenta": (330, 30)}


def mascara_tono(lab, tono, cielo_L=None, croma_min=None, croma_lleno=None, sombras=None, luces=100.0, reforzar=True,
                 difuminar=6):
    """Máscara 0–1 de un tono: peso de tono (coseno alzado) × peso de croma × ventana de luminancia (sombras–luces, L*),
    reforzada (niveles p5–p95 de lo que no es cero) y difuminada dos veces. Por defecto, sombras = L* del cielo + 4
    para que no coja el fondo (lo que pide el primer tutorial al ajustar la máscara azul)."""
    if tono not in TONOS:
        raise ValueError(f"Tono desconocido: {tono} ({', '.join(TONOS)}).")
    c0, ancho = TONOS[tono]
    h = np.degrees(np.arctan2(lab[2], lab[1])) % 360
    c = np.hypot(lab[1], lab[2])
    if croma_min is None:
        # Croma del ruido: p75 del croma en los píxeles con la L* del cielo (± 1,5). El polvo débil tiene croma 5–10
        # (sintético, 30 nov 2026): con un umbral fijo de 3–12 la máscara del polvo sólo cogía el 13 % de él.
        cerca = np.abs(lab[0] - (cielo_L if cielo_L is not None else np.percentile(lab[0][::8, ::8], 10))) < 1.5
        croma_min = float(np.percentile(c[cerca], 75)) if cerca.sum() > 100 else 2.0
    if croma_lleno is None:
        croma_lleno = croma_min + 4.0
    d = np.abs((h - c0 + 180) % 360 - 180)
    wt = np.where(d < ancho, 0.5 * (1 + np.cos(np.pi * d / ancho)), 0)
    wc = _suave01((c - croma_min) / max(croma_lleno - croma_min, 1e-3))
    if sombras is None:
        sombras = (cielo_L if cielo_L is not None else 0.0) + 4.0
    wl = _suave01((lab[0] - sombras) / 6.0) * _suave01((luces - lab[0]) / 6.0)
    m = (wt * wc * wl).astype(np.float32)
    if reforzar and (m > 0.02).any():
        v = m[m > 0.02]
        lo, hi = float(np.percentile(v, 5)), float(np.percentile(v, 95))
        m = np.clip((m - lo) / max(hi - lo, 1e-3), 0, 1)
    for _ in range(2):
        m = desenfocar(m, difuminar)
    return np.clip(m, 0, 1).astype(np.float32)


def ajustar_tono(lab, m, luminosidad=0.0, saturacion=0.0, contraste=0.0):
    """Dentro de la máscara: luminosidad (+L* en unidades L*), saturación (× 1 + s en a*, b*) y contraste (alrededor
    de la mediana de L* de la máscara)."""
    out = lab.copy()
    if contraste and (m > 0.5).any():
        mid = float(np.median(lab[0][m > 0.5]))
        out[0] = out[0] + m * float(contraste) * (lab[0] - mid)
    out[0] = out[0] + m * float(luminosidad)
    out[1] = out[1] * (1 + m * float(saturacion))
    out[2] = out[2] * (1 + m * float(saturacion))
    out[0] = np.clip(out[0], 0, 100)
    return out


AJUSTES = {"suave": dict(luminosidad=3.0, saturacion=0.15, contraste=0.15),
           "medio": dict(luminosidad=6.0, saturacion=0.30, contraste=0.30)}


def color_candidatos(tonos=None, niveles=("suave", "medio"), ajustes=None):
    """Lista de (nombre, [(tono, ajuste), ...]). Por defecto: polvo amarillo-pardo, rojo y azul en suave y medio, el
    polvo completo (pardo medio + rojo suave) y quitar magenta. ajustes = {tono: {luminosidad, saturacion, contraste}}
    para pedir uno concreto."""
    if ajustes:
        return [(f"{t}: " + ", ".join(f"{k} {v:g}" for k, v in a.items()), [(t, a)]) for t, a in ajustes.items()]
    out = []
    for t in (tonos or ("amarillo_pardo", "rojo", "azul")):
        for n in niveles:
            out.append((f"{t.replace('_', '-')} {n}", [(t, AJUSTES[n])]))
    if not tonos:
        out.append(("polvo completo: amarillo-pardo medio + rojo suave",
                    [("amarillo_pardo", AJUSTES["medio"]), ("rojo", AJUSTES["suave"])]))
        out.append(("quitar magenta (saturación −50 %)", [("magenta", dict(saturacion=-0.5))]))
    return out


def aplicar_color(p, lista, cielo_L=None, sombras=None):
    """Aplica una lista de (tono, ajuste). Devuelve (imagen, máscara unión) — la máscara va a la previa."""
    if p.shape[0] < 3:
        raise ValueError("El color por tono necesita una imagen en color.")
    lab = a_lab(p)
    union = np.zeros(p.shape[1:], np.float32)
    out = lab
    for tono, aj in lista:
        m = mascara_tono(lab, tono, cielo_L=cielo_L, sombras=sombras)
        out = ajustar_tono(out, m, **aj)
        union = np.maximum(union, m)
    return de_lab(out), union


def _tono_medio(lab, peso):
    s = float(peso.sum())
    if s < 1:
        return None
    a = float((lab[1] * peso).sum() / s)
    b = float((lab[2] * peso).sum() / s)
    return float(np.degrees(np.arctan2(b, a)) % 360)


def medir_color(p0, q, m, cielo_px):
    lab0, lab1 = a_lab(p0), a_lab(q)
    r = {"mascara_pct": 100.0 * float((m > 0.5).mean())}
    if cielo_px is not None and cielo_px.any():
        r["mascara_en_cielo_pct"] = 100.0 * float(m[cielo_px].mean())
        k0 = float(np.hypot(lab0[1], lab0[2])[cielo_px].mean())
        k1 = float(np.hypot(lab1[1], lab1[2])[cielo_px].mean())
        r["croma_cielo_rel"] = k1 / max(k0, 1e-6)
    w = m > 0.5
    if w.any():
        c0 = float(np.hypot(lab0[1], lab0[2])[w].mean())
        c1 = float(np.hypot(lab1[1], lab1[2])[w].mean())
        r["croma_mascara_pct"] = 100.0 * (c1 / max(c0, 1e-6) - 1)
        r["luminosidad_mascara"] = float(lab1[0][w].mean() - lab0[0][w].mean())
        h0, h1 = _tono_medio(lab0, m), _tono_medio(lab1, m)
        if h0 is not None and h1 is not None:
            r["giro_tono_grados"] = float(abs((h1 - h0 + 180) % 360 - 180))
    s0 = (p0.max(axis=0) - p0.min(axis=0)) / np.maximum(p0.max(axis=0), 1e-6)
    s1 = (q.max(axis=0) - q.min(axis=0)) / np.maximum(q.max(axis=0), 1e-6)
    r["muy_saturados_pct"] = 100.0 * float((s1 > 0.9).mean())
    r["muy_saturados_antes_pct"] = 100.0 * float((s0 > 0.9).mean())
    r["ceros_nuevos_pct"] = 100.0 * float(((q.min(axis=0) <= 0) & (p0.min(axis=0) > 0)).mean())
    r["altos_nuevos_pct"] = 100.0 * float(((q.max(axis=0) >= 0.999) & (p0.max(axis=0) < 0.999)).mean())
    return r


def no_cumple_color(m, giro_max=10.0, cielo_mascara_max=5.0, croma_cielo_max=1.10):
    fal = []
    if m.get("mascara_pct", 0) < 0.5:
        fal.append("la máscara de ese tono casi no coge nada (< 0,5 % de la imagen)")
    if m.get("mascara_en_cielo_pct", 0) > cielo_mascara_max:
        fal.append(f"la máscara coge el fondo ({round(m['mascara_en_cielo_pct'], 1)} % > {cielo_mascara_max:g} %): subir sombras")
    if m.get("croma_cielo_rel") is not None and m["croma_cielo_rel"] > croma_cielo_max:
        fal.append(f"el cielo gana croma × {round(m['croma_cielo_rel'], 2)}")
    if m.get("giro_tono_grados") is not None and m["giro_tono_grados"] > giro_max:
        fal.append(f"gira el tono {round(m['giro_tono_grados'], 1)}° (> {giro_max:g}°)")
    if m.get("muy_saturados_pct", 0) - m.get("muy_saturados_antes_pct", 0) > 1.0:
        fal.append("dispara los píxeles muy saturados (> +1 %)")
    if m.get("ceros_nuevos_pct", 0) > 0.05 or m.get("altos_nuevos_pct", 0) > 0.01:
        fal.append("recortes nuevos")
    return fal


def elegir_color(cands):
    """Sugerencia: el que más croma gana en su máscara por superficie cubierta, entre los que cumplen y suben croma.
    El color es interpretación: se elige a la vista."""
    ok = [c for c in cands if not c.get("no_cumple") and (c["metricas"].get("croma_mascara_pct") or 0) > 2]
    if not ok:
        return None
    return max(ok, key=lambda c: c["metricas"]["croma_mascara_pct"] * np.sqrt(c["metricas"]["mascara_pct"]))
