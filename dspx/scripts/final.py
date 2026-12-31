# /// script
# requires-python = ">=3.9"
# [tool.dspx]
# name = "AstroPilot: nitidez, estrellas y recombinación"
# description = "Compara nitidez y tamaños de estrella sobre la imagen estirada sin estrellas, elige con las medidas de la guía y recombina. Guarda archivos nuevos."
# author = "astro-agente-repo"
# api = ">=0.2"
# [[tool.dspx.parameters]]
# id = "tipo"
# label = "Tipo de objeto"
# type = "choice"
# choices = ["elegir:(elige uno)", "galaxia:Galaxia", "nebulosa:Nebulosa", "oscura:Nebulosa oscura", "cumulo:Cúmulo"]
# default = "elegir"
# [[tool.dspx.parameters]]
# id = "prefijo"
# label = "Prefijo de los archivos (vacío: el nombre de la imagen)"
# type = "text"
# ///
"""NL7–NL9 sobre la imagen estirada sin estrellas, con su ruido final: nitidez por candidatos (Multiscale Sharpen
y Local Contrast textura de DSPX), ruido del cielo ≤ ×1,10; estrellas lineales de tmp/estrellas.npy estiradas con
arcsinh a varios p90 y elegidas por la regla de la guía (80–90 % de las estrellas visibles, las más pequeñas en el
rango); recombinación screen (aporte ≥ 2 %). Guarda NL7, la capa de estrellas estirada y final_sin_recorte.npy.
Necesita cielo.py, medidas.py, debil.py y orton.py al lado. Opcionales en tmp/: estrellas_cand.json (lista de {"modo":
"canal"|"color", "p90": x, "reduccion": y}) y objetivo.json ({"estrellas_medias": [radio a media altura, radio visible,
saturación]}, como las da estrellas_final_medir.py)."""
import json
import os
import time

import numpy as np

import comun
import cielo
import debil
import dspx
import medidas as M

img = dspx.image()
D = os.path.join(comun.AQUI, "tmp")
VER = comun.prefijo(img, dspx.params)
TIPO = comun.tipo(dspx.params)
P0 = img.pixels().astype(np.float32)
C, H, W = P0.shape
_e = os.path.join(D, "estrellas.npy")
if not os.path.exists(_e):
    raise SystemExit("Falta la capa de estrellas lineal en tmp/estrellas.npy (la deja separar_fuera.py).")
E = np.load(_e).astype(np.float32)
if E.shape != P0.shape:
    raise SystemExit("La capa de estrellas mide %s y la imagen %s." % (E.shape, P0.shape))
Z = comun.Zonas(P0)
objeto = Z.objeto
c0 = M.cielo(P0)


def log(etapa, d):
    dspx.log("CANDIDATO %s %s" % (etapa, json.dumps(d, ensure_ascii=False)))


# NL7 nitidez
def dspx_fn(proc, **aj):
    img.write(P0)
    dspx.clear_undo()
    dspx.run(proc, **aj)
    q = img.pixels().astype(np.float32)
    dspx.clear_undo()
    return q


MS, LC = "MultiscaleSharpen", "LocalContrast"
nit = [("sin_nitidez", lambda: P0.copy()),
       ("dspx_multiescala_suave", lambda: dspx_fn(MS, multiscaleLayer2=1.3, multiscaleLayer3=1.2)),
       ("dspx_multiescala_media", lambda: dspx_fn(MS, multiscaleLayer2=1.6, multiscaleLayer3=1.35, multiscaleLayer4=1.1)),
       ("dspx_textura20", lambda: dspx_fn(LC, texture=20)),
       ("dspx_textura40", lambda: dspx_fn(LC, texture=40))]
L0 = M.lum(P0)
fino0 = M.contraste_local(L0, objeto, r=2)
res = []
for nom, fn in nit:
    t0 = time.time()
    q = fn()
    c = M.cielo(q)
    L = M.lum(q)
    m = {"id": nom, "ruido_cielo_x": round(c["ruido"] / max(c0["ruido"], 1e-9), 3),
         "detalle_fino_x": round(M.contraste_local(L, objeto, r=2) / fino0, 3),
         "luces_095_pct": c["alto_pct"], "negros_pct": c["cero_pct"], "segundos": round(time.time() - t0, 1)}
    log("nitidez", m)
    comun.previas(q, "%s_nitidez_%s" % (VER, nom), Z.cx, Z.cy)
    m["_q"] = q
    res.append(m)
ok = [m for m in res[1:] if m["ruido_cielo_x"] <= 1.10 and m["luces_095_pct"] <= res[0]["luces_095_pct"] + 0.02]
mejor = max(ok, key=lambda m: m["detalle_fino_x"]) if ok else res[0]
dspx.log("ELEGIDO nitidez " + mejor["id"])
S = mejor["_q"]
del res, ok, mejor
img.write(S)
img.save("%s_NL7_nitidez.xisf" % VER)
dspx.clear_undo()

# NL8 estrellas: arcsinh a varios p90, regla 80–90 % visibles
Lb = M.lum(E)
mk = M.px_estrella(Lb)
ys, xs = debil.picos_estrellas(Lb)
vals = E[:, mk].mean(axis=0)


def asinh(p90):
    lo, hi = 0.0, float(np.log(1e8))
    for _ in range(30):
        s = float(np.exp((lo + hi) / 2))
        if float(np.percentile(np.arcsinh(s * vals) / np.arcsinh(s), 90)) < p90:
            lo = np.log(s)
        else:
            hi = np.log(s)
    s = float(np.exp((lo + hi) / 2))
    return (np.arcsinh(s * np.clip(E, 0, 1)) / np.arcsinh(s)).astype(np.float32)


def asinh_color(p90):
    """Mismo estirado en la luminancia de la capa y el mismo factor en los tres canales: conserva el color."""
    Ls = np.maximum(Lb, 1e-7)
    lo, hi = 0.0, float(np.log(1e8))
    v = Lb[mk]
    for _ in range(30):
        s = float(np.exp((lo + hi) / 2))
        if float(np.percentile(np.arcsinh(s * v) / np.arcsinh(s), 90)) < p90:
            lo = np.log(s)
        else:
            hi = np.log(s)
    s = float(np.exp((lo + hi) / 2))
    Lt = np.arcsinh(s * Ls) / np.arcsinh(s)
    q = E * (Lt / Ls)[None]
    mx = q.max(axis=0)
    q = np.where(mx > 1, q / np.maximum(mx, 1e-6)[None], q)
    # núcleos casi saturados: el canal dominante se iba a 1 con los otros a la mitad (anillo rojo puro alrededor del
    # centro blanco recortado). Hacia el centro se pasa al estirado por canal: centro blanco y borde con su color.
    t = np.clip((Lt - 0.35) / 0.5, 0, 1)
    w = (t * t * (3 - 2 * t))[None]
    return ((1 - w) * q + w * asinh(p90)).astype(np.float32)


def medir_estrellas(F):
    """Radio a media altura, radio visible (> 0,05 sobre el fondo) y saturación de color de las estrellas medias y
    brillantes de la imagen recombinada (como estrellas_final_medir.py)."""
    L = M.lum(F)
    pys, pxs = debil.picos_estrellas(L, kappa=10)
    ok = (pys > 30) & (pxs > 30) & (pys < H - 30) & (pxs < W - 30)
    pys, pxs = pys[ok], pxs[ok]
    orden = np.argsort(L[pys, pxs])[::-1]
    yy_, xx_ = np.mgrid[-30:31, -30:31]
    rr = np.hypot(yy_, xx_)
    an = (rr >= 1.5) & (rr < 4)
    out = {}
    for nom, sel in (("brillantes", orden[:150]), ("medias", orden[len(orden) // 3:len(orden) // 3 + 300])):
        rad, vis, sat = [], [], []
        for k in sel:
            y, x = pys[k], pxs[k]
            sub = L[y - 30:y + 31, x - 30:x + 31]
            fondo = float(np.median(sub[rr >= 24]))
            amp = float(sub[30, 30]) - fondo
            if amp <= 0.05:
                continue
            rad.append(float(np.sqrt(((sub - fondo) > amp / 2).sum() / np.pi)))
            vis.append(float(np.sqrt(((sub - fondo) > 0.05).sum() / np.pi)))
            cc = np.array([float(np.median(F[ch, y - 30:y + 31, x - 30:x + 31][an])) for ch in range(C)]) - fondo
            sat.append(float((cc.max() - cc.min()) / max(cc.max(), 1e-6)))
        if not rad:
            continue
        out[nom] = [round(float(np.median(rad)), 2), round(float(np.median(vis)), 2), round(float(np.median(sat)), 3)]
    return out


OBJ = comun.leer_json("objetivo.json")


def erosion(q, a):
    """Reducción de estrellas morfológica suave: mezcla con el mínimo 3×3 por canal (quita ~1 px de borde), con peso
    que sube con el brillo (0 por debajo de 0,2 y entero desde 0,6): las débiles no se tocan y siguen visibles (regla
    del 80–90 %). a > 1: pasadas enteras más una parcial."""
    while a > 0:
        paso = min(a, 1.0)
        mn = q.copy()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                mn = np.minimum(mn, np.roll(np.roll(q, dy, 1), dx, 2))
        Lq = cielo._blur3(M.lum(q), 2)
        w = (paso * np.clip((Lq - 0.2) / 0.4, 0, 1))[None]
        q = ((1 - w) * q + w * mn).astype(np.float32)
        a -= paso
    return q


def estirar(m):
    q = asinh(m["p90"]) if m["modo"] == "canal" else asinh_color(m["p90"])
    return erosion(q, m.get("reduccion", 0.0))


CANDS = comun.leer_json("estrellas_cand.json")
if not CANDS:
    CANDS = [{"modo": mo, "p90": p} for mo in (("canal", "color") if C == 3 else ("canal",)) for p in (0.05, 0.07, 0.10, 0.15, 0.20, 0.30)]
est = []
for c in CANDS:
    q = estirar(c)
    L = M.lum(q)
    fondo = float(np.median(L[~mk][::7]))
    m = {"id": "%s_p90_%03d%s" % (c["modo"], round(c["p90"] * 100),
                                  "_red%03d" % round(100 * c["reduccion"]) if c.get("reduccion") else ""), **c,
         "visibles_pct": round(debil.visibles_pct(L - fondo, ys, xs), 1),
         "area_visible_pct": round(100.0 * float((L > fondo + 0.1).mean()), 3),
         "altos_pct": M.recortes(q)["altos_pct"]}
    if OBJ:
        Fq = 1 - (1 - S) * (1 - q)
        m["estrellas_final"] = medir_estrellas(Fq)   # [radio media altura, radio visible, saturación]
        del Fq
    log("estrellas", m)
    est.append(m)
if OBJ and "estrellas_medias" in OBJ:
    t = OBJ["estrellas_medias"]

    def dist(m):
        r, v, s_ = m["estrellas_final"].get("medias") or (0, 0, 0)
        return abs(r - t[0]) / t[0] + abs(v - t[1]) / t[1] + abs(s_ - t[2])
    # 80–90 % de estrellas visibles; dentro, el más parecido a la imagen objetivo
    rango = [m for m in est if 80.0 <= m["visibles_pct"] <= 90.0]
    if rango:
        elegida, en_rango = min(rango, key=dist), True
    else:
        arriba = [m for m in est if m["visibles_pct"] >= 80.0]
        elegida = min(arriba, key=lambda m: m["visibles_pct"]) if arriba else max(est, key=lambda m: m["visibles_pct"])
        en_rango = False
else:
    sanos = [m for m in est if m["altos_pct"] < 0.05 and m["modo"] == "canal"]
    elegida, en_rango = debil.elegir_visibles(sanos or est, lambda m: m["visibles_pct"],
                                              lambda m: m["area_visible_pct"], debil.objetivo_visibles(TIPO))
dspx.log("ELEGIDO estrellas %s (en rango: %s; %d estrellas detectadas)" % (elegida["id"], en_rango, ys.size))
Es = estirar(elegida)
del E
img.write(Es)
img.save("%s_NL8_estrellas_estiradas.xisf" % VER)
dspx.clear_undo()

# NL9 recombinación screen
F = 1 - (1 - S) * (1 - Es)
aporte = 100.0 * float((M.lum(F) - M.lum(S)).mean()) / max(float(M.lum(F).mean()), 1e-9)
rec = M.recortes(F)
cF = M.cielo(F)
dspx.log("RECOMBINADA " + json.dumps({"aporte_estrellas_pct": round(aporte, 2), "cielo": cF["cielo"],
                                      "cielo_rgb": [round(float(v), 4) for v in M.cielo_por_canal(F, cF["_celdas"])],
                                      "negros_pct_rgb": [round(100.0 * float((F[k] <= 1e-4).mean()), 4) for k in range(C)],
                                      **rec}, ensure_ascii=False))
comun.previas(F, VER + "_recombinada", Z.cx, Z.cy)
np.save("final_sin_recorte.npy", F.astype(np.float32))
img.write(P0)
dspx.clear_undo()
