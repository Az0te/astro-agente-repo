# Emisión de banda estrecha en modo pantalla (screen) sobre el RGB YA estirado, para SirilAstroPilot y SetiAstroPilot,
# escrito desde cero en numpy.
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# 3 dic 2026, vídeo de Seti Astro «SASpro Tutorial: Galaxy Continuum Subtraction Example» (M31, 19:31–21:34): la HOO
# sin continuo, sin estrellas y estirada se pone en capa sobre el RGB estirado en modo pantalla, 1 − (1 − RGB)(1 − capa).
# El fondo de la capa (~0,1) aclara el cielo, así que antes se recortan sus negros con una curva hasta que dejan de
# aclararlo; luego, como el screen lava el color, se sube el croma de la capa. Aquí:
#   - Capa: la paleta (en color) o, con capas mono, HOO (R = Hα, G = B = OIII) o sólo Hα en el rojo.
#   - Negro: el punto b más bajo (búsqueda binaria) con el que el cielo de la mezcla sube como mucho tope_cielo_pct
#     (1 %) frente al RGB; capa' = (capa − b) / (1 − b), recortada a 0–1. El mismo b en los tres canales (no cambia el
#     color de la capa).
#   - Croma: capa'' = m + s·(capa' − m), m = media de los canales del píxel (s = 1 sin cambio).
# El mismo fichero en siril/herramientas y sas/herramientas (como oiii_color.py): sólo numpy.

import numpy as np

import polvo as _polvo

TOPES = {"cielo_max_pct": 1.0, "giro_galaxia_aviso": 30.0, "croma_tono_min": 5.0}
CROMAS = (1.0, 1.5, 2.0)


def capa_emision(ha=None, oiii=None, paleta=None):
    """(3, alto, ancho) en 0–1: la paleta tal cual, o HOO con las capas mono, o Hα sólo en el rojo."""
    if paleta is not None:
        q = np.asarray(paleta, np.float32)
        if q.ndim == 2 or q.shape[0] == 1:
            q = np.repeat(q.reshape((1,) + q.shape[-2:]), 3, axis=0)
        return np.clip(q, 0, 1)
    if ha is None:
        raise ValueError("Falta la emisión: paleta (en color) o ha (y oiii).")
    h = np.asarray(ha, np.float32)
    o = np.asarray(oiii, np.float32) if oiii is not None else np.zeros_like(h)
    return np.clip(np.stack([h, o, o]), 0, 1)


def pantalla(a, b):
    return 1.0 - (1.0 - a) * (1.0 - b)


def recortar_negro(capa, b):
    return np.clip((capa - b) / max(1.0 - b, 1e-6), 0, 1).astype(np.float32)


def subir_croma(capa, s):
    if abs(float(s) - 1.0) < 1e-6:
        return capa
    m = capa.mean(axis=0, keepdims=True)
    return np.clip(m + float(s) * (capa - m), 0, 1).astype(np.float32)


def _cielo_l(q, cielo_px):
    return float(np.median(q.mean(axis=0)[cielo_px]))


def subida_cielo_pct(rgb, q, cielo_px):
    s0 = _cielo_l(rgb, cielo_px)
    return 100.0 * (_cielo_l(q, cielo_px) - s0) / max(s0, 1e-6)


def negro_para_cielo(rgb, capa, cielo_px, tope_pct=1.0, paso=4, s=1.0):
    """El negro b más bajo de la capa con el que el cielo de la pantalla (con el croma ×s) sube ≤ tope_pct (búsqueda
    binaria sobre una muestra de 1 de cada 'paso' píxeles). Con más croma hace falta algo más de negro: el croma separa
    los canales del ruido del cielo y el recorte a 0 sube su media. Devuelve (b, subida_pct con b, subida_pct sin
    recorte)."""
    r, c, cp = rgb[:, ::paso, ::paso], capa[:, ::paso, ::paso], cielo_px[::paso, ::paso]
    if cp.sum() < 50:
        cp = np.ones(cp.shape, bool)

    def sube(b):
        return subida_cielo_pct(r, hacer(r, c, b, s), cp)
    sin = sube(0.0)
    if sin <= tope_pct:
        return 0.0, sin, sin
    lo, hi = 0.0, float(np.percentile(c.max(axis=0), 99.5))
    for _ in range(22):
        mid = 0.5 * (lo + hi)
        if sube(mid) <= tope_pct:
            hi = mid
        else:
            lo = mid
    return hi, sube(hi), sin


def hacer(rgb, capa, b, s):
    return np.clip(pantalla(rgb, subir_croma(recortar_negro(capa, b), s)), 0, 1).astype(np.float32)


def tono(q, zona, cielo_px=None):
    """Tono (grados Lab) y croma del color medio de la zona: el de la galaxia o la nebulosa."""
    if zona is None or zona.sum() < 50:
        return None, None
    lab = _polvo.a_lab(q)
    a, b = float(lab[1][zona].mean()), float(lab[2][zona].mean())
    return float(np.degrees(np.arctan2(b, a)) % 360), float(np.hypot(a, b))


def medir(rgb, q, cielo_px, obj_px):
    """Cielo (subida %), nebulosa ganada en R y en B (mediana en el objeto − cielo), ruido del cielo, R/G del objeto y su
    tono."""
    def niveles(x):
        cie = [float(np.median(x[k][cielo_px])) for k in range(3)]
        zo = obj_px if obj_px.any() else np.ones(cielo_px.shape, bool)
        s = [float(np.median(x[k][zo])) - cie[k] for k in range(3)]
        L = x.mean(axis=0)
        cl = float(np.median(L[cielo_px]))
        ruido = 1.4826 * float(np.median(np.abs(L[cielo_px] - cl)))
        return cie, s, ruido
    c0, s0, r0 = niveles(rgb)
    c1, s1, r1 = niveles(q)
    t0, k0 = tono(rgb, obj_px)
    t1, k1 = tono(q, obj_px)
    m = {"cielo_sube_pct": subida_cielo_pct(rgb, q, cielo_px),
         "nebulosa_roja_ganada_pct": 100.0 * (s1[0] / max(s0[0], 1e-6) - 1),
         "nebulosa_azul_ganada_pct": 100.0 * (s1[2] / max(s0[2], 1e-6) - 1),
         "ruido_cielo_x": r1 / max(r0, 1e-9),
         "objeto_rg_antes": s0[0] / s0[1] if s0[1] > 1e-6 else None,
         "objeto_rg": s1[0] / s1[1] if s1[1] > 1e-6 else None,
         "tono_objeto_antes": t0, "tono_objeto": t1, "croma_objeto_antes": k0, "croma_objeto": k1}
    if t0 is not None and t1 is not None:
        m["giro_tono_objeto"] = float(abs((t1 - t0 + 180) % 360 - 180))
    m["recortados_pct"] = 100.0 * float(((q.max(axis=0) >= 0.999) & (rgb.max(axis=0) < 0.999)).mean())
    return m


def no_cumple(m, ruido_max=1.25, topes=None):
    t = dict(TOPES, **(topes or {}))
    fal = []
    if m["cielo_sube_pct"] > t["cielo_max_pct"] + 0.05:
        fal.append(f"el cielo sube un {m['cielo_sube_pct']:.2f} % (máx {t['cielo_max_pct']:g} %)")
    if m["ruido_cielo_x"] > ruido_max:
        fal.append(f"el ruido del cielo sube ×{m['ruido_cielo_x']:.2f} (> ×{ruido_max:g})")
    rg0, rg1 = m.get("objeto_rg_antes"), m.get("objeto_rg")
    if rg0 and rg1 and rg0 > 0 and (rg1 / rg0 > 2.5 or rg1 / rg0 < 0.4):
        fal.append(f"el R/G del objeto cambia ×{rg1 / rg0:.2f} (máx ×2,5): la emisión domina el color")
    if m["recortados_pct"] > 0.05:
        fal.append(f"{m['recortados_pct']:.2f} % de píxeles nuevos recortados a 1")
    return fal


def aviso_tono(m, topes=None):
    """Aviso (no tope): el tono del objeto gira mucho, p. ej. al naranja-amarillo con Foraxx en una galaxia."""
    t = dict(TOPES, **(topes or {}))
    g = m.get("giro_tono_objeto")
    if g is not None and g > t["giro_galaxia_aviso"] and (m.get("croma_objeto") or 0) >= t["croma_tono_min"]:
        return (f"el tono del objeto gira {g:.0f}° ({m['tono_objeto_antes']:.0f}° → {m['tono_objeto']:.0f}°): mira si la "
                "galaxia cambia de color (en el vídeo, Foraxx la volvía naranja-amarilla)")
    return None


def elegir(cands):
    """El de más nebulosa ganada (R + B) entre los que cumplen y aportan (≥ 5 %)."""
    ok = [x for x in cands if not x["no_cumple"]
          and x["metricas"]["nebulosa_roja_ganada_pct"] + x["metricas"]["nebulosa_azul_ganada_pct"] >= 5]
    sin_aviso = [x for x in ok if not x.get("aviso")]
    ok = sin_aviso or ok
    return max(ok, key=lambda x: x["metricas"]["nebulosa_roja_ganada_pct"] + x["metricas"]["nebulosa_azul_ganada_pct"]) \
        if ok else None


LEYENDA = ("Pantalla: 1 − (1 − RGB)(1 − capa), con la capa de emisión (sin continuo, sin estrellas, estirada) con sus "
           "negros recortados (negro b, el mismo en los tres canales) hasta que el cielo sube como mucho un 1 % y el croma "
           "subido ×s (s = 1 sin cambio; el screen lava el color). nebulosa_*_ganada_pct: mediana en el objeto − cielo, "
           "frente al RGB. tono_objeto: tono Lab del color medio del objeto (aviso si gira > 30° con color).")
