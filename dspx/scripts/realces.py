# /// script
# requires-python = ">=3.9"
# [tool.dspx]
# name = "AstroPilot: contraste y saturación por candidatos"
# description = "Compara realces de contraste y saturación sobre la imagen estirada sin estrellas, elige con las medidas de la guía y guarda el resultado en un archivo nuevo."
# author = "astro-agente-repo"
# api = ">=0.2"
# [[tool.dspx.parameters]]
# id = "prefijo"
# label = "Prefijo de los archivos (vacío: el nombre de la imagen)"
# type = "text"
# ///
"""NL5 sobre la imagen estirada sin estrellas: candidatos de contraste local (Local Equalization y Local Contrast
de DSPX) y de saturación (Saturation de DSPX y nuestra saturación con máscara de luminancia). Cada paso elige con la
regla de la ficha: el que más contraste del objeto da con el ruido del cielo ≤ ×1,10, sin luces nuevas
quemadas ni negros nuevos; la saturación, la mayor que no tiñe el cielo (+≤ 2 %) ni deja > 0,5 % de píxeles muy
saturados. Guarda el elegido; previas de todos (si hay Pillow). Necesita cielo.py y medidas.py al lado. Imagen objetivo opcional en
tmp/objetivo.json: {"sat_objeto": x, "sat_nucleo": y} (las da exportar_comparar.py como sat_objeto y sat_centro)."""
import json
import time

import numpy as np

import comun
import dspx
import medidas as M

img = dspx.image()
VER = comun.prefijo(img, dspx.params)
P0 = img.pixels().astype(np.float32)
C, H, W = P0.shape
Z = comun.Zonas(P0)
z, nucleo, objeto = Z.z, Z.nucleo, Z.objeto
c0 = M.cielo(P0)
cel = c0["_celdas"]


def medir(q, base):
    c = M.cielo(q)
    L = M.lum(q)
    S = M.saturacion(q)
    cb = M.cielo(base)
    return {"cielo": c["cielo"], "ruido_cielo_x": round(c["ruido"] / max(cb["ruido"], 1e-9), 3),
            "contraste_objeto": round(M.contraste_local(L, objeto, r=16), 5),
            "mediana_objeto": round(float(np.median(L[objeto])), 4),
            "luces_095_pct": c["alto_pct"], "negros_pct": c["cero_pct"],
            "pico_nucleo": round(float(L[nucleo].max()), 4),
            "meseta_canal_px": round(float(np.sqrt(((q.max(axis=0) >= 0.98) & nucleo).sum() / np.pi)), 1),
            "sat_objeto": round(float(np.median(S[objeto])), 4),
            "sat_cielo": round(float(np.median(np.concatenate([S[y * 64:(y + 1) * 64, x * 64:(x + 1) * 64].ravel()
                                                                  for y, x in zip(cel[0], cel[1])]))), 4),
            "sat_nucleo": round(float(np.median(S[nucleo])), 4),
            "muy_saturados_pct": round(100.0 * float((S > 0.8)[z["obj_px"] if z["obj_px"].any() else objeto].mean()), 3)}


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
        comun.previas(q, "%s_%s_%s" % (VER, etapa, nom), Z.cx, Z.cy)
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


# Contraste: CLAHE con límite 2 como mucho; con 3 el objeto sale artificial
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
    return max(ok, key=lambda r: r["contraste_objeto"]) if ok else base


Q1 = candidatos("contraste", P0, cont, elegir_contraste)

# Saturación
fondo = float(M.cielo(Q1)["cielo"])


def sat_dspx(y):
    return dspx_fn("Saturation", HS=[[0.0, y], [1.0, y]])


sat = [("sin_saturar", lambda b: b.copy())]
sat += [("propia_mascara_k%03d" % round(k * 100), (lambda k: lambda b: M.saturar(b, k, fondo=fondo, mascara=True))(k))
        for k in (0.25, 0.5, 0.75, 1.0, 1.5)]
sat += [("dspx_saturation_%03d" % round(y * 100), sat_dspx(y)) for y in (0.3, 0.6)]


OBJ = comun.leer_json("objetivo.json")


def elegir_sat(res):
    base = res[0]
    if OBJ and "sat_objeto" in OBJ:
        # imagen objetivo: el más cercano en saturación del objeto y de su centro, sin teñir el cielo
        ok = [r for r in res if r["sat_cielo"] <= base["sat_cielo"] + 0.02 and r["muy_saturados_pct"] <= 0.5]
        return min(ok or [base], key=lambda r: abs(r["sat_objeto"] - OBJ["sat_objeto"]) / OBJ["sat_objeto"]
                   + abs(r["sat_nucleo"] - OBJ["sat_nucleo"]) / OBJ["sat_nucleo"])
    # el centro no puede pasar de ×1,25 su saturación: con más, el bulbo de una galaxia sale salmón
    ok = [r for r in res[1:] if r["sat_cielo"] <= base["sat_cielo"] + 0.02 and r["muy_saturados_pct"] <= 0.5
          and r["sat_nucleo"] <= 1.25 * base["sat_nucleo"] and r["meseta_canal_px"] <= base["meseta_canal_px"] + 2]
    return max(ok, key=lambda r: r["sat_objeto"]) if ok else base


Q2 = candidatos("saturacion", Q1, sat, elegir_sat) if C == 3 else Q1
img.write(Q2)
img.save("%s_NL5_realces.xisf" % VER)
dspx.clear_undo()
img.write(P0)
dspx.clear_undo()
