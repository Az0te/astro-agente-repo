# GHS al fallo por pasadas cortas para SetiAstroPilot (port del de SirilAstroPilot, siril/herramientas/pasos.py,
# _ghs_al_fallo). Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# Curva GHS (Generalized Hyperbolic Stretch, Payne y Cranfield; la misma familia que el «ght» de Siril) con b > 0 y
# LP = 0, en numpy:
#   T(y) = 1 − (1 + b·D·y)^(−1/b)
#   q(x) = T(x − SP) si x ≥ SP;  −T(SP − x) si x < SP;  por encima de HP, la recta tangente en HP
#   salida = (q(x) − q(0)) / (q(1) − q(0))
# D es el del interfaz logarítmico de Siril y PixInsight (D real = e^D − 1).
#
# Receta de la ficha (guia/no-lineal/01-estirado.md): fase 1 (D 2,5, b 12, SP = mediana, HP 0,95) y después pasadas
# cortas (D 1, b 6, SP = cielo, HP 0,92), cada una seguida de un punto negro que devuelve el cielo al objetivo. Se para
# en la pasada anterior a que el ruido del cielo pase del límite o recorte (> 0,05 % a 0 o > 0,95); si una pasada falla
# se deshace y se prueba la mitad de corta.

import numpy as np

import medidas as M


def _T(y, D, b):
    return 1.0 - np.power(1.0 + b * D * np.maximum(y, 0.0), -1.0 / b)


def curva(x, D, b, sp, hp=1.0):
    """GHS con LP = 0 sobre x (0–1). D real (no logarítmico)."""
    x = np.clip(x, 0.0, 1.0)
    hp = max(float(hp), sp + 1e-6)
    q = np.where(x >= sp, _T(x - sp, D, b), -_T(sp - x, D, b))
    qh = float(_T(hp - sp, D, b))
    dh = D * (1.0 + b * D * (hp - sp)) ** (-1.0 / b - 1.0)
    q = np.where(x > hp, qh + dh * (x - hp), q)
    q0 = -float(_T(sp, D, b))
    q1 = qh + dh * (1.0 - hp) if hp < 1.0 else float(_T(1.0 - sp, D, b))
    return ((q - q0) / max(q1 - q0, 1e-9)).astype(np.float32)


def aplicar(p, D_log, b, sp, hp, modo="luminancia"):
    """modo 'luminancia': la curva sobre la media de los canales y el mismo factor en cada canal (color conservado,
    como el -even de Siril); 'enlazado': la misma curva en R, G y B (como -independent de Siril o el STF enlazado)."""
    D = float(np.exp(D_log) - 1.0)
    if p.shape[0] == 1 or modo == "enlazado":
        return curva(p, D, b, sp, hp)
    L = p.mean(axis=0)
    k = curva(L, D, b, sp, hp) / np.maximum(L, 1e-7)
    q = p * k[None]
    m = q.max(axis=0)
    return np.where(m[None] > 1.0, q / np.maximum(m, 1e-7)[None], q).astype(np.float32)


def punto_negro(q, cielo_obj):
    """Lleva el cielo medido al objetivo con un punto negro lineal común (como linstretch -BP de Siril)."""
    c = M.cielo(q)["cielo"]
    if c <= cielo_obj:
        return q, 0.0
    bp = (c - cielo_obj) / (1.0 - cielo_obj)
    return np.clip((q - bp) / (1.0 - bp), 0.0, 1.0).astype(np.float32), float(bp)


def negro_lineal(p, margen=10.0):
    """Quita el pedestal en lineal antes de estirar (port de _negro_lineal de Siril): el mismo pedestal en todos los
    canales, el cielo queda 'margen' ruidos por encima de 0, sin bajar del percentil 0,02 de cada canal (no mandar a 0
    las nebulosas oscuras)."""
    c = M.cielo(p)
    cel = c["_celdas"]
    cielos = M.cielo_por_canal(p, cel) if p.shape[0] > 1 else [c["cielo"]]
    qs = []
    for k in range(p.shape[0]):
        d = p[k, ::3, ::3]
        qs.append(float(np.percentile(d[d > 1e-6], 0.02)) if (d > 1e-6).any() else 0.0)
    ped = max([margen * float(c["ruido"])] + [ck - qk for ck, qk in zip(cielos, qs)])
    bps = [max(0.0, float(ck) - ped) for ck in cielos]
    out = np.empty_like(p, dtype=np.float32)
    for k, bp in enumerate(bps):
        out[k] = np.clip((p[k] - bp) / max(1.0 - bp, 1e-6), 0, 1)
    return out, bps


def _fallos(c, ruido, cero=0.05, alto=0.05):
    f = []
    if c["ruido_rel"] > ruido:
        f.append(f"ruido del cielo {c['ruido_rel']} > {ruido}")
    if c["cero_pct"] > cero:
        f.append(f"sombras a 0 {c['cero_pct']} % > {cero} %")
    if c["alto_pct"] > alto:
        f.append(f"luces > 0,95 {c['alto_pct']} % > {alto} %")
    return f


def al_fallo(p, cielo=0.10, ruido=0.15, modo="luminancia", maxp=25, margen=None):
    """Devuelve (imagen estirada, detalle). p lineal (canales, alto, ancho) 0–1."""
    p = np.clip(np.asarray(p, dtype=np.float32), 0, 1)
    if p.ndim == 2:
        p = p[None]
    x, bps = negro_lineal(p, margen=margen or max(3.0, 2.0 / max(ruido, 1e-3)))
    # Recortes de partida (nebulosas oscuras: núcleos ya a 0 en el lineal): los límites cuentan lo que añade el estirado
    c00 = M.cielo(x)
    cero_lim = 0.05 + float(c00["cero_pct"])
    m0 = float(np.median(M.lum(x)[::4, ::4]))
    q = aplicar(x, 2.5, 12.0, max(m0, 1e-5), 0.95, modo)
    c = M.cielo(q)
    pasadas = [{"n": 1, "D": 2.5, "b": 12, "SP": round(m0, 5), "cielo": c["cielo"], "ruido_rel": c["ruido_rel"]}]
    D, motivo, desc = 1.0, "máximo de pasadas", 0
    for n in range(2, maxp + 1):
        sp = float(c["cielo"])
        q1 = aplicar(q, D, 6.0, max(sp, 1e-5), 0.92, modo)
        q1, bp = punto_negro(q1, cielo)
        c1 = M.cielo(q1)
        f = _fallos(c1, ruido, cero=cero_lim)
        if f:
            desc += 1
            if D / 2 < 0.03:
                motivo = f"fallo con la pasada más corta (D {D:g}): {'; '.join(f)}; se queda la anterior"
                break
            D /= 2
            continue
        pasadas.append({"n": n, "D": D, "b": 6, "SP": round(sp, 4), "punto_negro": round(bp, 5),
                        "cielo": c1["cielo"], "ruido_rel": c1["ruido_rel"]})
        q, c = q1, c1
    if c["cielo"] < cielo - 0.02:
        motivo += f" (el cielo se queda en {c['cielo']}, por debajo del objetivo)"
    return q, {"modo": modo, "pedestal_lineal": [round(b, 6) for b in bps], "pasadas": len(pasadas),
               "descartadas": desc, "parada": motivo, "detalle": pasadas[-6:]}
