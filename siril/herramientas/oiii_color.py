# Color del OIII con máscara de OIII para SirilAstroPilot y SetiAstroPilot, escrito desde cero en numpy.
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# 3 dic 2026, vídeo de Seti Astro «Viewer Requested: Advanced Processing with Free Data!» (NGC 7000, HOO, 8:37–10:10):
# sobre la paleta YA estirada, la capa de OIII estirada hace de máscara y una curva en el azul (anclada en el fondo, que no
# se mueve) sube sólo lo brillante; opcionalmente el verde, para ir hacia el cian. Sin máscara el fondo se aclararía.
#   - Máscara: OIII suavizado (gaussiana de 2–4 px), menos el cielo del OIII (mediana en el cielo + 2 ruidos del OIII
#     suavizado) y normalizado al p99: 0 en el cielo y en lo que no es OIII, 1 en el OIII brillante.
#   - Curva por canal, anclada en el cielo de ESE canal: sin cambio por debajo; por encima sube con un arranque suave
#     (smoothstep) hasta +Δ en la mediana del canal en la zona de OIII y vuelve a 0 en el blanco (parábola), así que es
#     monótona, C1 y no recorta: f(x) = x + Δ·w(u), u = (x − cielo) / (1 − cielo).
#   - Resultado = imagen + máscara · (curva − imagen).
# El mismo fichero en siril/herramientas y sas/herramientas (como polvo.py): sólo numpy (la venv de Siril no trae scipy).

import numpy as np

import polvo as _polvo

# Topes por defecto (los de la propuesta del 3 dic 2026). Aquí SÍ se quiere girar el tono: el turquesa del OIII (tono Lab
# ~195–230°) hacia el azul (~300°), así que el giro tiene un tope amplio (90°) y lo que se vigila es adónde llega: si el
# tono medio de la zona acaba en el violeta/magenta (≥ 305°, p. ej. donde el Hα rosa se mezcla con el OIII) y antes no lo
# estaba, el OIII ya no parece OIII. Las dos cosas sólo cuentan con color de verdad: si el color medio de la zona es casi
# gris (croma del color medio < 5 en Lab, como el OIII de IC 1396 en HOO: tono 21–33° con croma ~2), su tono no dice
# nada y el giro tampoco (en IC 1396 el mismo azul final daba 99° desde un gris y 73° desde otro).
TOPES = {"cielo_max_pct": 0.5, "fuga_max_pct": 10.0, "giro_max": 90.0, "violeta_desde": 305.0, "croma_tono_min": 5.0,
         "altos_nuevos_max_pct": 0.01, "zona_min_pct": 0.5}


def gauss(x, s=3.0):
    """Gaussiana separable de σ s (núcleo ±3σ, bordes por repetición), sin scipy."""
    x = np.asarray(x, dtype=np.float32)
    if s <= 0:
        return x
    k = int(np.ceil(3 * s))
    w = np.exp(-0.5 * (np.arange(-k, k + 1) / s) ** 2).astype(np.float32)
    w /= w.sum()
    for eje in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[eje] = (k, k)
        xp = np.pad(x, pad, mode="edge")
        n = x.shape[eje]
        x = sum(w[i] * (xp[i:i + n] if eje == 0 else xp[:, i:i + n]) for i in range(2 * k + 1)).astype(np.float32)
    return x


def mascara(O, cielo_px=None, suavizar=3.0):
    """Máscara 0–1 del OIII (alto, ancho) y sus niveles. El cielo del OIII se mide en cielo_px (las celdas de cielo de la
    paleta) o, sin ellas, en el p10; el ruido, por la MAD del OIII suavizado en el cielo."""
    Os = gauss(O, float(suavizar))
    sub = Os[::2, ::2]
    if cielo_px is not None and cielo_px.any():
        v = Os[cielo_px]
    else:
        v = sub[sub <= np.percentile(sub, 10)]
    c = float(np.median(v))
    ruido = 1.4826 * float(np.median(np.abs(v - c)))
    base = c + 2.0 * ruido
    top = float(np.percentile(sub, 99))
    if top <= base + 1e-4:
        raise RuntimeError("El OIII no sale del cielo (p99 del OIII suavizado ≈ cielo): no hay zona de OIII que colorear.")
    m = np.clip((Os - base) / (top - base), 0, 1).astype(np.float32)
    return m, {"cielo_oiii": c, "ruido_oiii": ruido, "base": base, "p99": top}


def curva(x, s, xm, delta):
    """x + Δ·w(u): w = 0 por debajo del cielo s; smoothstep de 0 a 1 entre s y la mediana xm; 1 − ((u − um)/(1 − um))²
    hasta el blanco. Monótona si Δ ≤ 0,45·(1 − xm) (se comprueba en hacer)."""
    if delta == 0:
        return x
    u = np.clip((x - s) / max(1.0 - s, 1e-6), 0, 1)
    um = (xm - s) / max(1.0 - s, 1e-6)
    a = np.clip(u / um, 0, 1)
    sube = a * a * (3 - 2 * a)
    b = np.clip((u - um) / max(1.0 - um, 1e-6), 0, 1)
    baja = 1.0 - b * b
    w = np.where(u <= um, sube, baja)
    return x + float(delta) * w


def preparar(p, O, cielo_px, suavizar=3.0):
    """Máscara, zona de OIII (máscara > 0,5) y, por canal, el cielo (ancla) y la mediana en la zona."""
    m, niveles = mascara(O, cielo_px, suavizar)
    zona = m > 0.5
    if cielo_px is not None and cielo_px.any():
        cielos = [float(np.median(p[c][cielo_px])) for c in range(3)]
    else:
        cielos = [float(np.percentile(p[c][::2, ::2], 10)) for c in range(3)]
    medianas = [float(np.median(p[c][zona])) if zona.any() else None for c in range(3)]
    return {"m": m, "zona": zona, "cielos": cielos, "medianas": medianas, "niveles": niveles}


def hacer(p, prep, d_azul, d_verde=0.0):
    """La paleta con +Δ en el azul (y en el verde) en la mediana de la zona de OIII, a través de la máscara."""
    q = np.array(p, dtype=np.float32, copy=True)
    m = prep["m"]
    for c, d in ((2, d_azul), (1, d_verde)):
        if not d:
            continue
        s, xm = prep["cielos"][c], prep["medianas"][c]
        if xm is None or xm <= s + 0.01:
            raise RuntimeError(f"el canal {'BG'[c - 1]} no sube sobre su cielo en la zona de OIII (mediana {xm}, cielo "
                               f"{round(s, 4)})")
        if d > 0.45 * (1.0 - xm):
            raise RuntimeError(f"+{d:g} no cabe: la mediana del canal en la zona de OIII ya es {round(xm, 3)} (máximo "
                               f"{round(0.45 * (1 - xm), 3)} para no recortar ni invertir la curva)")
        q[c] = p[c] + m * (curva(p[c], s, xm, d) - p[c])
    return np.clip(q, 0, 1).astype(np.float32)


def lista(azul=(0.05, 0.10, 0.15), cian=(0.10,)):
    """[(nombre, d_azul, d_verde)]: azul solo y la variante cian (verde a la mitad de lo que sube el azul)."""
    out = [(f"azul +{float(d):.2f} en el OIII", float(d), 0.0) for d in azul or ()]
    out += [(f"cian +{float(d):.2f} (azul +{float(d):.2f}, verde +{float(d) / 2:.3f}) en el OIII", float(d), float(d) / 2)
            for d in cian or ()]
    return out


def medir(p0, q, prep, cielo_px):
    """Croma azul ganado en la zona de OIII (−b* de Lab, y croma C*), giro de tono, cambio del cielo, fuga fuera de la
    máscara y recortes nuevos."""
    m, zona = prep["m"], prep["zona"]
    lab0, lab1 = _polvo.a_lab(p0), _polvo.a_lab(q)
    r = {"zona_oiii_pct": 100.0 * float(zona.mean())}
    if zona.any():
        r["azul_ganado_lab"] = float((lab0[2][zona] - lab1[2][zona]).mean())          # b* baja = más azul
        c0 = float(np.hypot(lab0[1], lab0[2])[zona].mean())
        c1 = float(np.hypot(lab1[1], lab1[2])[zona].mean())
        r["croma_zona_pct"] = 100.0 * (c1 / max(c0, 1e-6) - 1)
        r["azul_zona_antes"] = float(p0[2][zona].mean())
        r["azul_zona_despues"] = float(q[2][zona].mean())
        h0, h1 = _polvo._tono_medio(lab0, zona.astype(np.float32)), _polvo._tono_medio(lab1, zona.astype(np.float32))
        r["croma_medio_antes"] = float(np.hypot(lab0[1][zona].mean(), lab0[2][zona].mean()))
        r["croma_medio_despues"] = float(np.hypot(lab1[1][zona].mean(), lab1[2][zona].mean()))
        if h0 is not None and h1 is not None:
            r["tono_antes_grados"] = h0
            r["tono_despues_grados"] = h1
            r["giro_tono_grados"] = float(abs((h1 - h0 + 180) % 360 - 180))
    if cielo_px is not None and cielo_px.any():
        a = [float(np.median(p0[c][cielo_px])) for c in range(3)]
        b = [float(np.median(q[c][cielo_px])) for c in range(3)]
        r["cambio_cielo_pct"] = 100.0 * max(abs(y - x) for x, y in zip(a, b)) / max(float(np.mean(a)), 1e-6)
        r["mascara_en_cielo_pct"] = 100.0 * float(m[cielo_px].mean())
    # Fuga: lo que cambia fuera de la máscara (máscara < 0,1, sin el cielo: nebulosa sin OIII, p. ej. Hα solo), frente a lo
    # que cambia en la zona de OIII.
    fuera = m < 0.1
    if cielo_px is not None:
        fuera &= ~cielo_px
    d = np.abs(q - p0).sum(axis=0)
    if zona.any() and fuera.sum() > 100:
        r["fuga_pct"] = 100.0 * float(d[fuera].mean()) / max(float(d[zona].mean()), 1e-9)
    r["altos_nuevos_pct"] = 100.0 * float(((q.max(axis=0) >= 0.999) & (p0.max(axis=0) < 0.999)).mean())
    r["azul_recortado_pct"] = 100.0 * float((q[2] >= 0.999).mean())
    return r


def no_cumple(m, topes=None):
    t = dict(TOPES, **(topes or {}))
    fal = []
    if m.get("zona_oiii_pct", 0) < t["zona_min_pct"]:
        fal.append(f"la zona de OIII casi no existe (< {t['zona_min_pct']:g} % de la imagen)")
    if m.get("cambio_cielo_pct") is not None and m["cambio_cielo_pct"] >= t["cielo_max_pct"]:
        fal.append(f"el cielo cambia {round(m['cambio_cielo_pct'], 2)} % (≥ {t['cielo_max_pct']:g} %): más suavizar o el "
                   "OIII no está igualado")
    if m.get("fuga_pct") is not None and m["fuga_pct"] > t["fuga_max_pct"]:
        fal.append(f"fuga fuera de la máscara {round(m['fuga_pct'], 1)} % (> {t['fuga_max_pct']:g} %)")
    c0, c1 = m.get("croma_medio_antes") or 0.0, m.get("croma_medio_despues") or 0.0
    if (m.get("giro_tono_grados") is not None and m["giro_tono_grados"] > t["giro_max"]
            and c0 >= t["croma_tono_min"]):
        fal.append(f"gira el tono del OIII {round(m['giro_tono_grados'], 1)}° (> {t['giro_max']:g}°)")
    h0, h1 = m.get("tono_antes_grados"), m.get("tono_despues_grados")
    if (h0 is not None and h1 is not None and h1 >= t["violeta_desde"] and c1 >= t["croma_tono_min"]
            and not (h0 >= t["violeta_desde"] and c0 >= t["croma_tono_min"])):
        fal.append(f"el OIII se va al violeta/magenta (tono {round(h0)}° → {round(h1)}°, ≥ {t['violeta_desde']:g}°)")
    if m.get("altos_nuevos_pct", 0) > t["altos_nuevos_max_pct"]:
        fal.append(f"recortes nuevos en el blanco ({round(m['altos_nuevos_pct'], 3)} %)")
    if (m.get("azul_ganado_lab") or 0) <= 0.3:
        fal.append("casi no gana azul (−b* < 0,3)")
    return fal


def elegir(cands):
    """El que más sube el azul sin romper los topes (a igual subida, el azul solo antes que el cian)."""
    ok = [c for c in cands if not c.get("no_cumple")]
    if not ok:
        return None
    return max(ok, key=lambda c: (c.get("d_azul", 0), -c.get("d_verde", 0)))


LEYENDA = ("Máscara = OIII estirado y suavizado, con el cielo a 0. azul_ganado_lab: lo que baja b* (Lab) en la zona "
           "de OIII (máscara > 0,5; más = más azul). croma_zona_pct: croma C* ganado allí. giro_tono_grados: tono "
           "medio de la zona, después frente a antes (tope 90°; el turquesa ~200–230° pasa a azul ~300°), y no debe "
           "acabar en el violeta/magenta (≥ 305°); las dos cosas sólo con color de verdad (croma del color medio ≥ "
           "5: croma_medio_antes/despues). cambio_cielo_pct: mediana del cielo por canal (tope 0,5 %). fuga_pct: "
           "cambio medio fuera de la máscara (sin el cielo) frente al de la zona (tope 10 %). altos_nuevos_pct: "
           "píxeles nuevos en el blanco. Se recomienda el que más sube sin romper ningún tope; el color es "
           "interpretación: míralo en la galería.")
