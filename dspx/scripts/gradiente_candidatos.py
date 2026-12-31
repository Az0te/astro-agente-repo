# /// script
# requires-python = ">=3.9"
# [tool.dspx]
# name = "AstroPilot: candidatos de gradiente"
# description = "Compara modelos de fondo de DSPX con los de la guía astro-procesado (polinomio fuera del halo, + crominancia) y los mide con las métricas de la guía."
# author = "astro-agente-repo"
# version = "0.4.0"
# api = ">=0.2"
# [[tool.dspx.parameters]]
# id = "tipo"
# label = "Tipo de objeto"
# type = "choice"
# choices = ["elegir:(elige uno)", "galaxia:Galaxia", "nebulosa:Nebulosa", "oscura:Nebulosa oscura o polvo", "cumulo:Cúmulo"]
# default = "elegir"
# [[tool.dspx.parameters]]
# id = "graxpert"
# label = "Incluir GraXpert IA"
# type = "boolean"
# default = true
# [[tool.dspx.parameters]]
# id = "guardar"
# label = "Guardar (XISF) el recomendado y los candidatos propios que cumplen los límites"
# type = "boolean"
# default = true
# [[tool.dspx.parameters]]
# id = "ventana"
# label = "Al acabar, abrir una ventana con las previas, las medidas y las razones"
# type = "boolean"
# default = true
# [[tool.dspx.parameters]]
# id = "prefijo"
# label = "Prefijo de los archivos (vacío: el nombre de la imagen)"
# type = "text"
# ///
"""Candidatos de gradiente (paso L9 de la guía) dentro de DSPX.

Necesita ventana_gradiente.py, comun.py y cielo.py, halo.py y medidas.py (copias de sas/herramientas) en la misma carpeta que
este script: el modo seguro de DSPX no deja leer otras carpetas. No cambia la imagen: todos los candidatos parten de la
original, que se repone al acabar. Escribe las métricas en el Log (una línea JSON por candidato, un resumen y el recomendado según la guía y el tipo de objeto) y, si se
pide, el recomendado y los candidatos propios que cumplen los límites como XISF en la carpeta de trabajo. En una nebulosa que llena el campo no hay
cielo de verdad: con «nebulosa» u «oscura» se descartan los modelos que se llevan nebulosa extensa o su color rojo (Hα).

La crominancia sale en tres versiones: completa, al 50 % y «sin nebulosa», que no sigue los excesos de color.

Al acabar abre una ventana con las previas de todos, el gradiente que quita cada uno, sus medidas y por qué gana el
recomendado. El script espera a que se cierre: para lanzarlo sin nadie delante (DSPX --run-script), --param ventana=false.
"""
import inspect
import json
import time

import numpy as np

import dspx
import comun
import cielo
import halo
import medidas
import ventana_gradiente as ventana

if "proteger" not in inspect.signature(halo.calcular).parameters:
    raise SystemExit("halo.py es de una versión anterior. Ejecuta el instalador (instalar\\Instalar.cmd) o cópialo de "
                     "sas\\herramientas a la carpeta de este script.")

img = dspx.image()
p0 = img.pixels().astype(np.float32)
H, W = p0.shape[1:]
VER = comun.prefijo(img, dspx.params)
TIPO = comun.tipo(dspx.params)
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
mini = {}                         # copia reducida de cada candidato (previas y color): enteras no caben en memoria


def medir(nombre, p, seg):
    m = medidas.medir_gradiente(base, p)
    m.update(manchas(p))
    m["segundos"] = round(seg, 1)
    m["mediana_rgb"] = [round(float(np.median(p[c][::8, ::8])), 6) for c in range(3)]
    resultados.append({"id": nombre, "metricas": m})
    mini[nombre] = ventana.reducir(p)
    dspx.log("CANDIDATO " + json.dumps({"id": nombre, **m}, ensure_ascii=False))


def reponer():
    # dspx.run guarda un estado antes de cada proceso, así que un solo undo() tras una cadena de dos deja puesto el primero:
    # el candidato siguiente partía de una imagen ya corregida. Reponer los píxeles vale para cualquier número de pasos.
    img.write(p0)
    dspx.clear_undo()


rehacer = {}


def con_dspx(nombre, pasos):
    def aplicar():
        reponer()
        for proc, ajustes in pasos:
            dspx.run(proc, **ajustes)
        return img.pixels().astype(np.float32)

    t0 = time.time()
    try:
        p = aplicar()
    except (dspx.ProcessError, dspx.LicenseError) as e:
        dspx.log("%s: no se pudo (%s)" % (nombre, e), "warning")
        return None
    finally:
        reponer()
    rehacer[nombre] = aplicar
    medir(nombre, p, time.time() - t0)
    return p


def recomendar():
    """La regla de la guía (medidas.elegir_gradiente, la misma que en SASpro) y, si la hay, una alternativa igual de segura
    con bastante menos mancha de color, que esa regla no mira."""
    c = [{"id": x["id"], "metodo": x["id"], "metricas": x["metricas"]} for x in resultados if x["id"] != "sin tocar"]
    conservan = [x for x in c if (x["metricas"].get("rojo_quitado_pct") or 0) <= ventana.ROJO_MAX]
    quitan_rojo = [x["id"] for x in c if x not in conservan]
    c = conservan or c
    mejor, criterio, motivo = medidas.elegir_gradiente(c, base["objeto_campo_pct"], TIPO)
    for x in c:                                             # la regla lo apunta en el candidato y la ventana lee las métricas
        if x.get("no_cumple"):
            x["metricas"]["no_cumple"] = x["no_cumple"]
    r = {"recomendado": mejor, "criterio": criterio, "motivo": motivo,
         "descartados": {x["id"]: x["no_cumple"] for x in c if x.get("no_cumple")}}
    if quitan_rojo and conservan:
        r["descartados"].update({n: ["quita el rojo de la nebulosa"] for n in quitan_rojo})
    m = next((x["metricas"] for x in c if x["id"] == mejor), None)
    if m and EXTENSO:
        # Aquí las «manchas de color» son en parte nebulosa y premiarían al que se la lleva: la alternativa es la crominancia
        # que no sigue los excesos de color, si cumple.
        a = next((x for x in c if x["id"] == PROTEGIDA and x["id"] != mejor), None)
        if a and not ventana.fallos(a["metricas"], medidas.tope_gradiente(base["objeto_campo_pct"], TIPO)[1]):
            r["alternativa"] = PROTEGIDA
            r["por_que_alternativa"] = "corrige también el color del fondo sin seguir el rojo de la nebulosa; compararla a ojo"
    elif m:
        tope = medidas.tope_gradiente(base["objeto_campo_pct"], TIPO)[1]
        alt = [x for x in c if x["id"] != mejor and not x.get("no_cumple")
               and abs(x["metricas"]["objeto_quitado_pct"] or 0) <= tope and abs(x["metricas"]["copia_objeto"] or 0) < 0.3
               and x["metricas"]["gradiente_restante"] is not None and m["gradiente_restante"] is not None
               and x["metricas"]["gradiente_restante"] <= m["gradiente_restante"] + 0.15
               and x["metricas"]["manchas_peor_pct"] <= 0.6 * m["manchas_peor_pct"]]
        if alt:
            # A manchas parecidas (hasta un 25 % más), la que deja menos gradiente.
            lim = 1.25 * min(x["metricas"]["manchas_peor_pct"] for x in alt)
            a = min((x for x in alt if x["metricas"]["manchas_peor_pct"] <= lim),
                    key=lambda x: x["metricas"]["gradiente_restante"])
            r["alternativa"] = a["id"]
            r["por_que_alternativa"] = ("mancha de color %.1f %% frente a %.1f %%: compararlas a ojo"
                                        % (a["metricas"]["manchas_peor_pct"], m["manchas_peor_pct"]))
    return r


EXTENSO = TIPO in ("nebulosa", "oscura")
PROTEGIDA = "propio fuera del halo + crominancia sin nebulosa"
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
guardar = {"propio polinomio fuera del halo": VER + "_grad_halo"}
listos = {"propio polinomio fuera del halo": poly}
suave = None
if croma is not None:
    medir("propio fuera del halo + crominancia", croma, seg)
    mitad = 0.5 * (poly + croma)
    medir("propio fuera del halo + crominancia 50 %", mitad, seg)
    t0 = time.time()
    suave = halo.calcular(p0, base=hbase, suavizado=0.05, proteger=True)[1]
    medir(PROTEGIDA, suave, time.time() - t0)
    listos.update({"propio fuera del halo + crominancia": croma, "propio fuera del halo + crominancia 50 %": mitad,
                   PROTEGIDA: suave})
    guardar.update({"propio fuera del halo + crominancia": VER + "_grad_halo_croma",
                    "propio fuera del halo + crominancia 50 %": VER + "_grad_halo_croma50",
                    PROTEGIDA: VER + "_grad_halo_croma_sin_nebulosa"})

# Cadenas con nuestros modelos de cielo (cielo.py, port de gradbordes.js): sobre un método que no se coma el objeto, el
# «gradiente de bordes» y el «cielo con máscara».
masc, ncc, ntot = cielo.mascara_cielo(medidas.binar(medidas.lum(p0), cielo.B))
dspx.log("cielo con máscara: %d de %d cajas de cielo" % (ncc, ntot))
# En un campo de nebulosa, la crominancia completa ya se ha llevado el rojo: las cadenas parten de la protegida.
fuentes = [(PROTEGIDA, suave) if EXTENSO else ("propio fuera del halo + crominancia", croma)]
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
        rehacer[nom0 + suf] = lambda fn=fn, q0=q0: fn(q0)
        if nom0.startswith("propio"):
            guardar[nom0 + suf] = guardar[nom0] + suf.replace(" + ", "_").replace(" ", "_")

if EXTENSO:
    rojo = ventana.rojo_quitado(mini, "propio polinomio fuera del halo")
    for x in resultados:
        x["metricas"]["rojo_quitado_pct"] = rojo.get(x["id"])
rec = recomendar()
tope = medidas.tope_gradiente(base["objeto_campo_pct"], TIPO)[1]
if dspx.params.guardar:
    # Cada archivo ocupa cientos de MB: sólo los que se pueden usar, y las cadenas se rehacen en vez de tenerlas en memoria.
    buenos = {x["id"] for x in resultados if not ventana.fallos(x["metricas"], tope)}
    archivos = {n: a for n, a in guardar.items() if n in buenos or n == rec["recomendado"]}
    if rec["recomendado"] and rec["recomendado"] not in archivos:
        archivos[rec["recomendado"]] = VER + "_grad_recomendado"
    for cand, nombre in archivos.items():
        arr = listos[cand] if cand in listos else rehacer[cand]()
        try:
            # Sobre la propia imagen (copia de trabajo), no con dspx.new: una imagen nueva sale sin cabecera ni
            # astrometría y la SPCC no podría usarla. El master no se toca: el script sólo guarda archivos nuevos.
            img.write(np.ascontiguousarray(arr, dtype=np.float32))
            img.save(nombre + ".xisf")
            dspx.log("Guardado %s.xisf" % nombre)
        except (dspx.LicenseError, OSError, PermissionError) as e:
            dspx.log("No se guardó %s: %s" % (nombre, e), "warning")

reponer()
for x in ventana.ordenar(resultados, rec, tope):
    dspx.log("%s [%s]: %s" % (x["id"], ventana.etiqueta(x["id"], x["metricas"], rec, tope),
                              " ".join(ventana.razones(x["id"], resultados, rec, tope))))
dspx.log("RESUMEN " + json.dumps(resultados, ensure_ascii=False))
dspx.log("RECOMENDADO " + json.dumps(rec, ensure_ascii=False))
if dspx.params.ventana:
    dspx.log("Ventana de resultados abierta: el script acaba al cerrarla.")
    try:
        ventana.abrir(img.name or VER, mini, resultados, rec, tope,
                      "La imagen no se ha cambiado. Al cerrar, DSPX termina el script" +
                      (" y deja los XISF en la carpeta de resultados." if dspx.params.guardar else "."))
    except Exception as e:  # sin tkinter o sin permiso para abrir ventanas: las mismas previas, como imagen de DSPX
        dspx.log("No se pudo abrir la ventana (%s): las previas se abren como imagen nueva." % e, "warning")
        lam = ventana.lamina(mini, resultados, rec, tope, lambda t, n: dspx.text(t, n).mask)
        try:
            hoja = dspx.new(lam.shape[2], lam.shape[1], 3)
            hoja.write(lam)
            dspx.add_image(hoja, VER + "_gradiente_previas")
        except dspx.LicenseError as e2:
            dspx.log("Tampoco se pudo abrir la imagen con las previas: %s" % e2, "warning")
