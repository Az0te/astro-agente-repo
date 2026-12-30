# /// script
# dependencies = ["numpy"]
# [tool.dspx]
# name = "AstroPilot: contraste y saturación por candidatos (galaxia)"
# ///
"""NL5 sobre la starless estirada (abrir con --file): candidatos de contraste local (Local Equalization y Local Contrast
de DSPX) y de saturación (Saturation de DSPX y nuestra saturación con máscara de luminancia). Cada paso elige con la
regla de la ficha para galaxias: el que más contraste de brazos da con el ruido del cielo ≤ ×1,10, sin luces nuevas
quemadas ni negros nuevos; la saturación, la mayor que no tiñe el cielo (+≤ 2 %) ni deja > 0,5 % de píxeles muy
saturados. Aplica el elegido y guarda; previas de todos. Necesita medidas.py al lado."""
import json
import os
import time

import numpy as np
from PIL import Image

import dspx
import medidas as M

img = dspx.image()
_v = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tmp", "version.txt")
VER = open(_v, encoding="utf-8").read().strip() if os.path.exists(_v) else "v1d"
P0 = img.pixels().astype(np.float32)
C, H, W = P0.shape
CEN = (2047, 3022)
yy, xx = np.ogrid[:H, :W]
r2 = (yy - CEN[0]) ** 2 + (xx - CEN[1]) ** 2
z = M.zonas_objeto_cielo(P0)
brazos = z["obj_px"] & (r2 > 500 ** 2)
nucleo = r2 < 250 ** 2
c0 = M.cielo(P0)
cel = c0["_celdas"]


def jpg(q, nombre):
    a = np.clip(np.moveaxis(q, 0, -1), 0, 1)
    Image.fromarray((a[::4, ::4] * 255 + 0.5).astype(np.uint8)).save("previa_%s_%s_completa.jpg" % (VER, nombre), quality=90)
    y0, x0 = CEN[0] - 600, CEN[1] - 800
    Image.fromarray((a[y0:y0 + 1200, x0:x0 + 1600] * 255 + 0.5).astype(np.uint8)).save(
        "previa_%s_%s_nucleo.jpg" % (VER, nombre), quality=90)


def medir(q, base):
    c = M.cielo(q)
    L = M.lum(q)
    S = M.saturacion(q)
    cb = M.cielo(base)
    return {"cielo": c["cielo"], "ruido_cielo_x": round(c["ruido"] / max(cb["ruido"], 1e-9), 3),
            "contraste_brazos": round(M.contraste_local(L, brazos, r=16), 5),
            "mediana_brazos": round(float(np.median(L[brazos])), 4),
            "luces_095_pct": c["alto_pct"], "negros_pct": c["cero_pct"],
            "pico_nucleo": round(float(L[nucleo].max()), 4),
            "meseta_canal_px": round(float(np.sqrt(((q.max(axis=0) >= 0.98) & nucleo).sum() / np.pi)), 1),
            "sat_brazos": round(float(np.median(S[brazos])), 4),
            "sat_cielo": round(float(np.median(np.concatenate([S[y * 64:(y + 1) * 64, x * 64:(x + 1) * 64].ravel()
                                                                  for y, x in zip(cel[0], cel[1])]))), 4),
            "sat_nucleo": round(float(np.median(S[nucleo])), 4),
            "muy_saturados_pct": round(100.0 * float((S > 0.8)[z["obj_px"]].mean()), 3)}


def candidatos(etapa, base, lista, elegir):
    res = []
    for nom, fn in lista:
        t0 = time.time()
        try:
            q = fn(base)
        except (dspx.ProcessError, dspx.LicenseError, TypeError) as e:
            dspx.log("%s: no se pudo (%s)" % (nom, e), "warning")
            img.write(base)
            dspx.clear_undo()
            continue
        m = medir(q, base)
        m["segundos"] = round(time.time() - t0, 1)
        res.append({"id": nom, **m})
        dspx.log("CANDIDATO %s %s" % (etapa, json.dumps({"id": nom, **m}, ensure_ascii=False)))
        jpg(q, etapa + "_" + nom)
        res[-1]["_q"] = q
    mejor = elegir(res)
    dspx.log("ELEGIDO %s %s" % (etapa, mejor["id"]))
    return mejor["_q"]


def dspx_fn(proc, **aj):
    def f(base):
        img.write(base)
        dspx.clear_undo()
        dspx.run(proc, **aj)
        q = img.pixels().astype(np.float32)
        dspx.clear_undo()
        return q
    return f


# Contraste (M31, dic 2026: CLAHE 3 rechazado por Rafael; CLAHE 2 al 0,30 el recomendado)
LE, LC = "LocalEqualization", "LocalContrast"
cont = [("sin_realce", lambda b: b.copy()),
        ("dspx_clahe_l2_a030", dspx_fn(LE, amount=0.30, contrastLimit=2.0, tileSize=12.5, autoProtect=True)),
        ("dspx_clahe_l2_a050", dspx_fn(LE, amount=0.50, contrastLimit=2.0, tileSize=12.5, autoProtect=True)),
        ("dspx_clahe_l15_a050_t6", dspx_fn(LE, amount=0.50, contrastLimit=1.5, tileSize=6.0, autoProtect=True)),
        ("dspx_clarity20", dspx_fn(LC, clarity=20)),
        ("dspx_clarity40", dspx_fn(LC, clarity=40))]


def elegir_contraste(res):
    base = res[0]
    ok = [r for r in res[1:] if r["ruido_cielo_x"] <= 1.10 and r["luces_095_pct"] <= base["luces_095_pct"] + 0.02
          and r["negros_pct"] <= base["negros_pct"] + 0.02 and r["meseta_canal_px"] <= base["meseta_canal_px"] + 2]
    return max(ok, key=lambda r: r["contraste_brazos"]) if ok else base


Q1 = candidatos("contraste", P0, cont, elegir_contraste)

# Saturación
fondo = float(M.cielo(Q1)["cielo"])


def sat_dspx(y):
    return dspx_fn("Saturation", HS=[[0.0, y], [1.0, y]])


sat = [("sin_saturar", lambda b: b.copy())]
sat += [("propia_mascara_k%03d" % round(k * 100), (lambda k: lambda b: M.saturar(b, k, fondo=fondo, mascara=True))(k))
        for k in (0.25, 0.5, 0.75, 1.0, 1.5)]
sat += [("dspx_saturation_%03d" % round(y * 100), sat_dspx(y)) for y in (0.3, 0.6)]


_obj = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tmp", "objetivo.json")
OBJ = json.load(open(_obj, encoding="utf-8")) if os.path.exists(_obj) else None


def elegir_sat(res):
    base = res[0]
    if OBJ and "sat_brazos" in OBJ:
        # imagen objetivo (M31 v1f, 30 dic 2026: «la v2 es la que más me gusta»): el más cercano en saturación de brazos
        # y del bulbo, sin teñir el cielo
        ok = [r for r in res if r["sat_cielo"] <= base["sat_cielo"] + 0.02 and r["muy_saturados_pct"] <= 0.5]
        return min(ok, key=lambda r: abs(r["sat_brazos"] - OBJ["sat_brazos"]) / OBJ["sat_brazos"]
                   + abs(r["sat_nucleo"] - OBJ["sat_nucleo"]) / OBJ["sat_nucleo"])
    # M31 v1d (30 dic 2026): con k 1,0 el bulbo salía salmón (saturación 0,40 frente a 0,16 de la HDR_v2): el núcleo
    # no puede pasar de ×1,25 su saturación (×1,5 dejaba k 0,75: 0,35)
    ok = [r for r in res[1:] if r["sat_cielo"] <= base["sat_cielo"] + 0.02 and r["muy_saturados_pct"] <= 0.5
          and r["sat_nucleo"] <= 1.25 * base["sat_nucleo"] and r["meseta_canal_px"] <= base["meseta_canal_px"] + 2]
    return max(ok, key=lambda r: r["sat_brazos"]) if ok else base


Q2 = candidatos("saturacion", Q1, sat, elegir_sat)
img.write(Q2)
img.save("M31_DSPX_%s_NL5_realces.xisf" % VER)
dspx.clear_undo()
img.write(P0)
dspx.clear_undo()
