# /// script
# requires-python = ">=3.9"
# [tool.dspx]
# name = "AstroPilot: candidatos de gradiente"
# description = "Compara modelos de fondo de DSPX con los de la guía astro-procesado (polinomio fuera del halo, + crominancia) y los mide con las métricas de la guía."
# author = "astro-agente-repo"
# version = "0.1.0"
# api = ">=0.2"
# [[tool.dspx.parameters]]
# id = "graxpert"
# label = "Incluir GraXpert IA"
# type = "boolean"
# default = true
# [[tool.dspx.parameters]]
# id = "guardar"
# label = "Guardar los candidatos propios (XISF) en la carpeta de trabajo"
# type = "boolean"
# default = true
# [[tool.dspx.parameters]]
# id = "prefijo"
# label = "Prefijo de los archivos (vacío: el nombre de la imagen)"
# type = "text"
# ///
"""Candidatos de gradiente (paso L9 de la guía) dentro de DSPX.

Necesita cielo.py, halo.py y medidas.py (copias de sas/herramientas) en la misma carpeta que este script: el modo seguro de DSPX no
deja leer otras carpetas. No cambia la imagen: cada proceso de DSPX se deshace tras medirlo. Escribe las métricas en el Log
(una línea JSON por candidato y un resumen) y, si se pide, los candidatos propios como XISF en la carpeta de trabajo.
"""
import json
import time

import numpy as np

import dspx
import comun
import cielo
import halo
import medidas

img = dspx.image()
p0 = img.pixels().astype(np.float32)
H, W = p0.shape[1:]
VER = comun.prefijo(img, dspx.params)
if p0.shape[0] != 3:
    raise SystemExit("Este script necesita una imagen en color; en una mono usa Background Extraction y GraXpert.")
dspx.log("Imagen %dx%dx%d" % (p0.shape[2], p0.shape[1], p0.shape[0]))

t = time.time()
base = medidas.preparar_gradiente(p0)
hbase = halo.preparar(p0)
dspx.log("Preparado en %.1f s; objeto en el %.0f %% del campo" % (time.time() - t, base["objeto_campo_pct"]))


def manchas(p):
    # diagnosticar da % del cielo de cada canal: con el Triband sin calibrar el cielo R es ~13 veces menor que el G y su
    # % se infla, y GraXpert iguala los cielos. Para comparar igual, se lleva el cielo de los tres canales al mismo nivel
    # (el mayor) antes de medir: sólo cambia el pedestal, no las manchas.
    cie = [float(np.median(p[c][::8, ::8])) for c in range(3)]
    ref = max(cie)
    p = np.stack([p[c] + np.float32(ref - cie[c]) for c in range(3)])
    d = halo.diagnosticar(p, base=None)
    z = d["zonas"]
    peor = max((max(abs(q["R_pct"]), abs(q["G_pct"]), abs(q["B_pct"])) for q in z), default=0.0)
    art = sum(1 for q in z if q["tipo"] in ("hueco", "exceso en un canal"))
    return {"manchas_peor_pct": round(peor, 3), "manchas_zonas": len(z), "manchas_artefactos": art,
            "manchas_tipos": [q["tipo"] for q in z], "manchas_resumen": d["resumen"]}


resultados = []


def medir(nombre, p, seg):
    m = medidas.medir_gradiente(base, p)
    m.update(manchas(p))
    m["segundos"] = round(seg, 1)
    m["mediana_rgb"] = [round(float(np.median(p[c][::8, ::8])), 6) for c in range(3)]
    resultados.append({"id": nombre, "metricas": m})
    dspx.log("CANDIDATO " + json.dumps({"id": nombre, **m}, ensure_ascii=False))


def con_dspx(nombre, pasos):
    dspx.checkpoint("antes de " + nombre)
    t0 = time.time()
    try:
        for proc, ajustes in pasos:
            dspx.run(proc, **ajustes)
    except (dspx.ProcessError, dspx.LicenseError) as e:
        dspx.log("%s: no se pudo (%s)" % (nombre, e), "warning")
        try:
            dspx.undo()
        except dspx.Error:
            pass
        return
    seg = time.time() - t0
    p = img.pixels().astype(np.float32)
    dspx.undo()
    medir(nombre, p, seg)
    return p


medir("sin tocar", p0, 0.0)
BE = "BackgroundExtraction"
con_dspx("DSPX polinomio 1", [(BE, dict(modelType="Polynomial", polyDegree=1, normalize=True))])
con_dspx("DSPX polinomio 2", [(BE, dict(modelType="Polynomial", polyDegree=2, normalize=True))])
con_dspx("DSPX spline 0,5", [(BE, dict(modelType="SurfaceSpline", smoothing=0.5, samplesPerRow=10, normalize=True))])
if dspx.params.graxpert:
    gx = con_dspx("GraXpert IA 0,5", [("GraXpertBackgroundExtraction", dict(method="AI", smoothing=0.5))])
    con_dspx("DSPX polinomio 2 + GraXpert IA suave 0,9",
             [(BE, dict(modelType="Polynomial", polyDegree=2, normalize=True)),
              ("GraXpertBackgroundExtraction", dict(method="AI", smoothing=0.9))])
    con_dspx("GraXpert sin muestras grado 1 (DSPX)",
             [("GraXpertBackgroundExtraction", dict(method="SampleFree", sampleFreeDegree=1))])

t0 = time.time()
poly, croma, info = halo.calcular(p0, base=hbase)
seg = time.time() - t0
dspx.log("halo: " + json.dumps(info, ensure_ascii=False))
medir("propio polinomio fuera del halo", poly, seg)
if croma is not None:
    medir("propio fuera del halo + crominancia", croma, seg)

# Cadenas con nuestros modelos de cielo (cielo.py, port de gradbordes.js): sobre un método que no se coma el objeto, el
# «gradiente de bordes» y el «cielo con máscara».
guardar = {VER + "_grad_halo": poly, VER + "_grad_halo_croma": croma}
masc, ncc, ntot = cielo.mascara_cielo(medidas.binar(medidas.lum(p0), cielo.B))
dspx.log("cielo con máscara: %d de %d cajas de cielo" % (ncc, ntot))
fuentes = [("propio fuera del halo + crominancia", croma)]
if dspx.params.graxpert and gx is not None:
    fuentes.append(("GraXpert IA 0,5", gx))
for nom0, q0 in fuentes:
    if q0 is None:
        continue
    for suf, fn in ((" + cielo con máscara", lambda q: cielo.corregir(q, masc, bordes=False)),
                    (" + bordes", lambda q: cielo.corregir(q, masc, bordes=True)),
                    (" + bordes + cielo con máscara",
                     lambda q: cielo.corregir(cielo.corregir(q, masc, bordes=True), masc, bordes=False))):
        t0 = time.time()
        q = fn(q0)
        medir(nom0 + suf, q, time.time() - t0)
        if nom0.startswith("propio"):
            guardar[VER + "_grad_halo_croma" + suf.replace(" + ", "_").replace(" ", "_")] = q

dspx.clear_undo()
if dspx.params.guardar:
    for nombre, arr in guardar.items():
        if arr is None:
            continue
        try:
            # Sobre la propia imagen (copia de trabajo), no con dspx.new: una imagen nueva sale sin cabecera ni
            # astrometría y la SPCC no podría usarla. El master no se toca: el script sólo guarda archivos nuevos.
            img.write(np.ascontiguousarray(arr, dtype=np.float32))
            img.save(nombre + ".xisf")
            dspx.log("Guardado %s.xisf" % nombre)
        except (dspx.LicenseError, OSError, PermissionError) as e:
            dspx.log("No se guardó %s: %s" % (nombre, e), "warning")

img.write(p0)
dspx.clear_undo()
dspx.log("RESUMEN " + json.dumps(resultados, ensure_ascii=False))
