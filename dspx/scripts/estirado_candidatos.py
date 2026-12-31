# /// script
# requires-python = ">=3.9"
# [tool.dspx]
# name = "AstroPilot: candidatos de estirado al fallo"
# description = "Compara estirados de la guía y de DSPX sobre la imagen lineal sin estrellas y los mide. No cambia la imagen."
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
"""NL1: candidatos de estirado sobre la imagen lineal sin estrellas. Nuestro GHS al fallo (ghs.py, con el cielo y el ruido
que pide la guía para el tipo de objeto), el mismo GHS al fallo hecho con Hyperbolic Stretch de DSPX en pasadas cortas, y Stretch
Fusion de DSPX. Mide cielo, ruido relativo, negros recortados por canal (los que añade el estirado), luces, meseta de
la zona más brillante, contraste del objeto frente al ruido y color del cielo; deja previas JPG (si hay Pillow) y guarda
cada candidato en XISF. Necesita cielo.py, medidas.py y ghs.py al lado. Ajustes propios, opcionales, en tmp/estirado.json:
{"ghs": [[modo, ruido], ...], "dspx_ghs": true/false, "sf": [[nombre, {ajustes}], ...]}"""
import json
import time

import numpy as np

import comun
import dspx
import ghs
import medidas as M

img = dspx.image()
VER = comun.prefijo(img, dspx.params)
P0 = img.pixels().astype(np.float32)
C, H, W = P0.shape
CIELO, RUIDO = comun.TIPOS[comun.tipo(dspx.params)]
cero0 = [float((P0[k] <= 1e-5).mean()) * 100 for k in range(C)]
Z = comun.Zonas(P0)
nucleo, objeto = Z.nucleo, Z.objeto
res = []
CFG = comun.leer_json("estirado.json") or {}


def medir(nombre, q, seg, extra=None):
    c = M.cielo(q)
    L = M.lum(q)
    cp = M.cielo_por_canal(q, c["_celdas"])
    cero = [round(float((q[k] <= 1e-5).mean()) * 100 - cero0[k], 4) for k in range(C)]
    # la meseta se mide con el canal más alto: un canal puede llegar a 1 con la luminancia en 0,85 y dejar una mancha plana
    mes = float(np.sqrt(((q.max(axis=0) >= 0.98) & nucleo).sum() / np.pi))
    m = {"cielo": c["cielo"], "cielo_rgb": [round(float(v), 4) for v in cp], "ruido_rel": c["ruido_rel"],
         "negros_nuevos_pct_rgb": cero, "luces_095_pct": c["alto_pct"], "pico_nucleo": round(float(L[nucleo].max()), 4),
         "meseta_nucleo_px": round(mes, 1), "mediana_objeto": round(float(np.median(L[objeto])), 4),
         "contraste_objeto_ruido": round(M.contraste_local(L, objeto, r=16) / max(c["ruido"], 1e-9), 2),
         "segundos": round(seg, 1)}
    dz = M.dominante_zonas(q[:, ::2, ::2])
    if dz:
        m["dominante_zonas_pct"] = dz["max_pct"]
    nc = []
    if abs(m["cielo"] - CIELO) > 0.02:
        nc.append("cielo %.3f lejos de %.2f" % (m["cielo"], CIELO))
    if m["ruido_rel"] > RUIDO * 1.1:
        nc.append("ruido del cielo %.3f > %.3f" % (m["ruido_rel"], RUIDO))
    if max(cero) > 0.05:
        nc.append("negros recortados %.3f %%" % max(cero))
    if m["luces_095_pct"] > 0.05 or mes > 2:
        nc.append("núcleo o luces quemados")
    m["no_cumple"] = nc
    if extra:
        m.update(extra)
    res.append({"id": nombre, **m})
    dspx.log("CANDIDATO " + json.dumps({"id": nombre, **m}, ensure_ascii=False))
    comun.previas(q, "%s_%s" % (VER, nombre), Z.cx, Z.cy)


def guardar(nombre, q):
    img.write(np.ascontiguousarray(q, dtype=np.float32))
    img.save("%s_NL1_%s.xisf" % (VER, nombre))
    dspx.clear_undo()


# 1-2. Nuestro GHS al fallo (numpy), luminancia (color conservado) y enlazado
for modo, rl in CFG.get("ghs", [["luminancia", RUIDO], ["enlazado", RUIDO]] if C == 3 else [["luminancia", RUIDO]]):
    t0 = time.time()
    q, info = ghs.al_fallo(P0, cielo=CIELO, ruido=rl, modo=modo)
    nom = "ghs_fallo_" + modo + ("" if rl == RUIDO else "_ruido%03d" % round(rl * 100))
    medir(nom, q, time.time() - t0, {"pasadas": info["pasadas"], "parada": info["parada"]})
    guardar(nom, q)
    del q

# 3. El mismo GHS al fallo con Hyperbolic Stretch de DSPX (Color = color conservado)
def dspx_ghs():
    t0 = time.time()
    x, _ = ghs.negro_lineal(P0, margen=max(3.0, 2.0 / RUIDO))
    cero_lim = 0.05 + float(M.cielo(x)["cero_pct"])
    img.write(x)
    dspx.clear_undo()
    m0 = float(np.median(M.lum(x)[::4, ::4]))
    HS = "HyperbolicStretch"
    dspx.run(HS, stretchType="ST_GeneralisedHyperbolic", stretchChannel="SC_Colour", stretchFactor=2.5,
             localIntensity=12.0, symmetryPoint=max(m0, 1e-5), highlightProtection=0.95)
    dspx.clear_undo()
    q = img.pixels().astype(np.float32)
    c = M.cielo(q)
    D, n, desc = 1.0, 1, 0
    while n < 25:
        sp = float(c["cielo"])
        dspx.run(HS, stretchType="ST_GeneralisedHyperbolic", stretchChannel="SC_Colour", stretchFactor=D,
                 localIntensity=6.0, symmetryPoint=max(sp, 1e-5), highlightProtection=0.92)
        q1 = img.pixels().astype(np.float32)
        c1 = M.cielo(q1)
        pasos = 1
        if c1["cielo"] > CIELO:
            bp = (c1["cielo"] - CIELO) / (1 - CIELO)
            dspx.run(HS, stretchType="ST_Linear", blackPoint=float(bp), whitePoint=1.0)
            q1 = img.pixels().astype(np.float32)
            c1 = M.cielo(q1)
            pasos = 2
        if ghs._fallos(c1, RUIDO, cero=cero_lim):
            for _ in range(pasos):
                dspx.undo()
            desc += 1
            if D / 2 < 0.03:
                break
            D /= 2
            continue
        dspx.clear_undo()
        q, c, n = q1, c1, n + 1
    medir("dspx_ghs_fallo", q, time.time() - t0, {"pasadas": n, "descartadas": desc})
    guardar("dspx_ghs_fallo", q)


if CFG.get("dspx_ghs", True):
    dspx_ghs()

# 4-5. Stretch Fusion de DSPX
for nom, aj in CFG.get("sf", [["dspx_stretchfusion", dict(skyTarget=CIELO)],
                                ["dspx_stretchfusion_contraste", dict(skyTarget=CIELO, globalContrast=0.5,
                                                                      highlightTarget=0.80)]]):
    img.write(P0)
    dspx.clear_undo()
    t0 = time.time()
    try:
        dspx.run("StretchFusion", **aj)
    except (dspx.ProcessError, dspx.LicenseError) as e:
        dspx.log("%s: no se pudo (%s)" % (nom, e), "warning")
        continue
    q = img.pixels().astype(np.float32)
    medir(nom, q, time.time() - t0, {"ajustes": aj})
    guardar(nom, q)
    del q

ok = [r for r in res if not r["no_cumple"]] or res
mejor = max(ok, key=lambda r: r["contraste_objeto_ruido"])
dspx.log("ELEGIDO " + mejor["id"])
dspx.log("RESUMEN " + json.dumps(res, ensure_ascii=False))
img.write(P0)
dspx.clear_undo()
