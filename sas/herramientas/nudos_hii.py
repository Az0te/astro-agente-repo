# Nudos compactos de emisión (regiones HII de galaxias) en la resta del continuo, para SirilAstroPilot y SetiAstroPilot,
# escrito desde cero en numpy.
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# 3 dic 2026, vídeo de Seti Astro «SASpro Tutorial: Galaxy Continuum Subtraction Example» (M31, 4:07): en galaxias NO
# se quitan las estrellas antes de restar el continuo, porque las regiones HII lejanas son puntuales y el separador de
# estrellas se las lleva. Aquí se mide: en la resta hecha CON estrellas (NB − k·C) se buscan nudos compactos dominados por
# la emisión (las estrellas, que son continuo puro, quedan ≈ 0 con un k bueno) y se mira cuánto de su flujo queda en la
# resta hecha con las capas SIN estrellas.
#   - Nudo: máximo local (5×5) del paso alto (resta − media en caja de 17 px) por encima de 6 ruidos, con flujo de
#     apertura (r ≤ 3 px, anillo 6–9 px) > 5 ruidos de apertura y mayor que la mitad del continuo k·C en la misma
#     apertura (una estrella mal restada deja ~|Δk|/k de su flujo, normalmente < 20 %).
#   - Retenido: flujo de apertura en la resta sin estrellas / flujo en la resta con estrellas, por nudo.
#   - Mezcla: la resta con estrellas y, bajo la máscara de estrellas de la RGB, la de sin estrellas.
# El mismo fichero en siril/herramientas y sas/herramientas: sólo numpy.

import numpy as np

R_AP, R_A1, R_A2 = 3, 6, 9


def _caja(x, r):
    c = np.pad(x.astype(np.float64), r, mode="reflect").cumsum(0).cumsum(1)
    c = np.pad(c, ((1, 0), (1, 0)))
    k = 2 * r + 1
    return ((c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)).astype(np.float32)


def _ruido(x):
    v = x[::3, ::3]
    return 1.4826 * float(np.median(np.abs(v - np.median(v))))


_YY, _XX = np.mgrid[-R_A2:R_A2 + 1, -R_A2:R_A2 + 1]
_RR = np.hypot(_YY, _XX)
_AP, _AN = _RR <= R_AP, (_RR >= R_A1) & (_RR <= R_A2)


def _flujo(img, y, x):
    b = img[y - R_A2:y + R_A2 + 1, x - R_A2:x + R_A2 + 1]
    return float((b[_AP] - np.median(b[_AN])).sum())


def nudos(cs, cont_k, max_nudos=2000, pico_max=0.8, cont_bruto=None):
    """Nudos compactos de emisión en la resta CON estrellas 'cs' (NB − k·C). cont_k: k·C (lo restado). Devuelve una
    lista de (y, x, flujo)."""
    cs = np.asarray(cs, np.float32)
    hp = cs - _caja(cs, 8)
    s = max(_ruido(hp), 1e-9)
    cand = hp > 6 * s
    cand[:R_A2 + 3, :] = cand[-R_A2 - 3:, :] = False
    cand[:, :R_A2 + 3] = cand[:, -R_A2 - 3:] = False
    ys, xs = np.nonzero(cand)
    v = hp[ys, xs]
    pico = np.ones(len(ys), bool)
    for dy in (-2, -1, 0, 1, 2):
        for dx in (-2, -1, 0, 1, 2):
            if dy or dx:
                pico &= v >= hp[ys + dy, xs + dx]
    ys, xs = ys[pico], xs[pico]
    orden = np.argsort(-hp[ys, xs])
    s_ap = _ruido(cs) * np.sqrt(_AP.sum())
    out, usados = [], np.zeros(cs.shape, bool)
    for j in orden:
        y, x = int(ys[j]), int(xs[j])
        if usados[y, x]:
            continue
        if cont_bruto is not None and float(cont_bruto[y, x]) >= pico_max:
            continue
        usados[y - R_A1:y + R_A1 + 1, x - R_A1:x + R_A1 + 1] = True
        f = _flujo(cs, y, x)
        fc = _flujo(cont_k, y, x)
        if f > 5 * s_ap and f > 0.5 * max(fc, 0.0):
            out.append((y, x, f))
            if len(out) >= max_nudos:
                break
    return out


def retenido(cs_sin, lista):
    """Por nudo, flujo en la resta SIN estrellas / flujo en la resta con estrellas. Resumen: mediana (%), % de nudos
    perdidos (< 50 % del flujo) y cuántos."""
    if not lista:
        return {"nudos": 0, "retenido_mediana_pct": None, "perdidos_pct": None}
    cs_sin = np.asarray(cs_sin, np.float32)
    rr = np.array([_flujo(cs_sin, y, x) / f for y, x, f in lista])
    return {"nudos": len(lista), "retenido_mediana_pct": float(100 * np.median(rr)),
            "retenido_p25_pct": float(100 * np.percentile(rr, 25)),
            "perdidos_pct": float(100 * (rr < 0.5).mean())}


def mascara_estrellas(cont, cont_sin, umbral=3.0, crecer=2):
    """Estrellas de la RGB: continuo con estrellas − sin estrellas > umbral·ruido, crecida crecer px (caja)."""
    d = np.asarray(cont, np.float32) - np.asarray(cont_sin, np.float32)
    s = max(_ruido(np.asarray(cont_sin, np.float32)), 1e-12)
    m = (d > umbral * s).astype(np.float32)
    return _caja(m, crecer) > 0


def mezcla(cs_con, cs_sin, cont, cont_sin, umbral=3.0, crecer=2):
    """La resta CON estrellas salvo bajo las estrellas de la RGB, donde va la resta SIN estrellas: quita los restos de
    las estrellas (k nunca es exacto) sin tocar los nudos HII que no coinciden con una estrella. Prueba semisintética en
    M31 (3 dic 2026): nudos σ 1,3–6 px retenidos 98,7–100 %, restos ≈ 0 con k un 10 % bajo; pasar el separador por la
    resta con estrellas se llevaba el 99–100 % de los nudos. Devuelve (imagen, % de la imagen bajo la máscara)."""
    m = mascara_estrellas(cont, cont_sin, umbral, crecer)
    return np.where(m, cs_sin, cs_con).astype(np.float32), 100.0 * float(m.mean())


def comparar(cs_con, cs_sin, cont_k, cont_bruto=None, max_nudos=2000):
    """Resta con estrellas frente a sin estrellas: nudos HII compactos en la primera y cuánto queda en la segunda, y la
    emisión total (suma de lo que pasa de 3 ruidos) de cada una."""
    lista = nudos(cs_con, cont_k, max_nudos=max_nudos, cont_bruto=cont_bruto)
    r = retenido(cs_sin, lista)

    def total(x):
        v = x[::2, ::2]
        c = float(np.median(v))
        s = 1.4826 * float(np.median(np.abs(v - c)))
        return float((v[v > c + 3 * s] - c).sum())
    t_con, t_sin = total(np.asarray(cs_con, np.float32)), total(np.asarray(cs_sin, np.float32))
    r["emision_total_sin_frente_con_pct"] = 100.0 * t_sin / max(t_con, 1e-12)
    perd = r["perdidos_pct"]
    if r["nudos"] < 10:
        r["recomendado"] = "sin_estrellas"
        r["motivo"] = (f"Sólo {r['nudos']} nudos compactos de emisión: no hay regiones HII puntuales que perder; la resta "
                       "sobre las capas sin estrellas deja menos restos.")
    elif perd is not None and perd > 20:
        r["recomendado"] = "con_estrellas"
        r["motivo"] = (f"Sin estrellas se pierde el {perd:.0f} % de los {r['nudos']} nudos HII compactos (mediana retenida "
                       f"{r['retenido_mediana_pct']:.0f} %): resta con estrellas y, bajo las estrellas de la RGB, la "
                       "resta sin estrellas (mezcla): el separador pasado por la emisión se lleva los nudos.")
    else:
        r["recomendado"] = "sin_estrellas"
        r["motivo"] = (f"Sin estrellas los {r['nudos']} nudos HII se conservan (perdidos {perd:.0f} %, mediana "
                       f"{r['retenido_mediana_pct']:.0f} %): cualquiera vale; la de sin estrellas deja menos restos.")
    return r
