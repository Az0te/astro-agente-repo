# /// script
# dependencies = ["numpy"]
# [tool.dspx]
# name = "AstroPilot: candidatos de ruido lineal (M31)"
# ///
"""Rehace en DSPX la cadena lineal de M31 desde el gradiente elegido hasta la starless (sin ruido), y compara candidatos
de ruido con el criterio de Rafael (25 nov 2026, ruidoCandidatos de SASpro): gana el que MÁS ruido quita perdiendo
< 10 % del detalle de 2–8 px del objeto, sin recortes y sin dejar el fondo muerto (lineal: no bajar del 25 % del
ruido); se prefieren los de residual_estructura ≤ 2 (en la imagen y en el objeto). Mejor dos pasadas de 0,5 o 0,7 que
una de 0,9.

Abrir con --file M31_grad_halo_croma_2.xisf (el candidato de gradiente con cabecera y astrometría). Guarda
M31_DSPX_v1c_lineal_prerruido.xisf y M31_DSPX_v1c_lineal_starless.xisf en la carpeta de trabajo. Necesita medidas.py
junto a este script.
"""
import json
import time

import numpy as np

import dspx
import medidas as M

img = dspx.image()
t00 = time.time()


def paso(proc, **aj):
    t0 = time.time()
    dspx.run(proc, **aj)
    dspx.log("PASO %s %s en %.1f s" % (proc, json.dumps(aj, ensure_ascii=False), time.time() - t0))


# Cadena de v1b (30 dic): estrellas redondas, SPCC con curvas del IMX571, Deep Sharpen 0,7, Deep Star Removal lineal
# sin curar áreas grandes (curarlas convertía el núcleo en un disco plano).
paso("AISharpen", correctOnly=True)
paso("SpectrophotometricColorCalibration",
     redFilterName="ZWO ASI2600MC (IMX571) R", greenFilterName="ZWO ASI2600MC (IMX571) G",
     blueFilterName="ZWO ASI2600MC (IMX571) B", deviceQECurveName="Ideal QE curve",
     whiteReferenceName="DSPX Average spiral galaxy (5890 K)", neutralizeBackground=True, backgroundUseROI=True,
     backgroundROIX0=5300, backgroundROIY0=80, backgroundROIX1=6100, backgroundROIY1=800)
paso("AISharpen", amount=0.7, starAmount=0.7)
paso("DeepStarRemoval", linear=True, createStarImage=False, healLargeAreas=False, fixDarkStars=False,
     highOverlap=True)
dspx.clear_undo()
base = img.pixels().astype(np.float32)
img.save("M31_DSPX_v1c_lineal_prerruido.xisf")
dspx.log("Starless sin ruido guardada (%.0f s desde el principio)" % (time.time() - t00))

# Medidas de ruidoCandidatos (sas/herramientas/herramientas.py)
p = base
c0 = M.cielo(p)
z = M.zonas_objeto_cielo(p)
L0 = M.lum(p)
zb = M.zona_brillante(L0, z)
cpx = z["cielo_px"]
e0 = M.energia_brillante(L0, zb, cpx) if zb is not None else None
rec0 = M.recortes(p)
dspx.log("BASE cielo %s, objeto %d px, zona brillante %s, e0 %s" %
         (c0, int(z["obj_px"].sum()), None if zb is None else int(zb.sum()), e0))


def r(v, n):
    return None if v is None else round(float(v), n)


def medir(q):
    c = M.cielo(q)
    L = M.lum(q)
    e1 = M.energia_brillante(L, zb, cpx) if zb is not None else None
    perd = max(0.0, 100.0 * (1.0 - e1 / e0)) if e0 and e1 is not None else None
    re_ = M.residual_estructura(L0, L)
    re_obj = M.residual_estructura(L0, L, zona=z["obj_px"]) if z["obj_px"].any() else None
    rc = M.recortes(q)
    ruido_canal = [r(1.4826 * np.median(np.abs(q[k][80:800, 5300:6100] - np.median(q[k][80:800, 5300:6100]))) /
                     max(1.4826 * np.median(np.abs(p[k][80:800, 5300:6100] - np.median(p[k][80:800, 5300:6100]))), 1e-12), 3)
                   for k in range(3)]
    return {"ruido_vs_antes": r(c["ruido"] / max(c0["ruido"], 1e-12), 3), "ruido_rgb_vs_antes": ruido_canal,
            "detalle_perdido_pct": r(perd, 1), "residual_estructura": r(re_, 2),
            "residual_estructura_objeto": r(re_obj, 2),
            "recortes_nuevos": bool(rc["altos_pct"] - rec0["altos_pct"] > 0.01 or rc["ceros_pct"] - rec0["ceros_pct"] > 0.01)}


NXT = "NoiseXTerminator"
cands = [
    ("NoiseX 0,5", [(NXT, dict(dn=0.5, it=1))]),
    ("NoiseX 0,7", [(NXT, dict(dn=0.7, it=1))]),
    ("NoiseX 0,5 ×2 pasadas", [(NXT, dict(dn=0.5, it=1)), (NXT, dict(dn=0.5, it=1))]),
    ("NoiseX 0,7 ×2 pasadas", [(NXT, dict(dn=0.7, it=1)), (NXT, dict(dn=0.7, it=1))]),
    ("Noise Reduction DSPX 0,6 croma 0,5 (referencia)",
     [("NoiseReduction", dict(mode="Quality", amount=0.6, chrominanceAmount=0.5))]),
]
res = []
for nombre, pasos in cands:
    img.write(base)
    t0 = time.time()
    try:
        for proc, aj in pasos:
            dspx.run(proc, **aj)
    except (dspx.ProcessError, dspx.LicenseError) as e:
        dspx.log("%s: no se pudo (%s)" % (nombre, e), "warning")
        continue
    seg = time.time() - t0
    m = medir(img.pixels().astype(np.float32))
    m["segundos"] = round(seg, 1)
    m["no_cumple"] = []
    if (m["ruido_vs_antes"] or 1) < 0.25:
        m["no_cumple"].append("fondo muerto")
    if m["recortes_nuevos"]:
        m["no_cumple"].append("recortes nuevos")
    solo_ruido = all(v is None or v <= 2.0 for v in (m["residual_estructura"], m["residual_estructura_objeto"]))
    m["solo_ruido"] = solo_ruido
    if not solo_ruido and (m["detalle_perdido_pct"] or 0) > 3:
        m["no_cumple"].append("lo quitado tiene estructura y se pierde detalle")
    res.append({"id": nombre, "pasos": pasos, "metricas": m})
    dspx.log("CANDIDATO " + json.dumps({"id": nombre, **m}, ensure_ascii=False))

ok = [x for x in res if not x["metricas"]["no_cumple"] and x["metricas"]["detalle_perdido_pct"] is not None
      and x["metricas"]["detalle_perdido_pct"] < 10]
pref = [x for x in ok if x["metricas"]["solo_ruido"]] or ok
mejor = (min(pref, key=lambda x: (round(x["metricas"]["ruido_vs_antes"] / 0.03), x["metricas"]["detalle_perdido_pct"]))
         if pref else None)
img.write(base)
if mejor:
    dspx.log("ELEGIDO " + mejor["id"])
    for proc, aj in mejor["pasos"]:
        dspx.run(proc, **aj)
    img.save("M31_DSPX_v1c_lineal_starless.xisf")
    dspx.log("Guardado M31_DSPX_v1c_lineal_starless.xisf")
else:
    dspx.log("Ningún candidato cumple: no se guarda v1c", "warning")
dspx.log("FIN en %.0f s" % (time.time() - t00))
