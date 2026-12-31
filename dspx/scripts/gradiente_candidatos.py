# /// script
# requires-python = ">=3.9"
# [tool.dspx]
# name = "AstroPilot: candidatos de gradiente"
# description = "Compara modelos de fondo de DSPX con los de la guía astro-procesado (polinomio fuera del halo, + crominancia) y los mide con las métricas de la guía."
# author = "astro-agente-repo"
# version = "0.6.0"
# api = ">=0.2"
# [[tool.dspx.parameters]]
# id = "tipo"
# label = "Tipo de objeto"
# type = "choice"
# choices = ["elegir:(elige uno)", "galaxia:Galaxia", "nebulosa:Nebulosa", "oscura:Nebulosa oscura o polvo", "cumulo:Cúmulo"]
# default = "elegir"
# [[tool.dspx.parameters]]
# id = "configurar"
# label = "Elegir antes qué métodos y valores probar"
# type = "boolean"
# default = true
# [[tool.dspx.parameters]]
# id = "graxpert"
# label = "Incluir GraXpert IA"
# type = "boolean"
# default = true
# [[tool.dspx.parameters]]
# id = "guardar"
# label = "Sin ventanas: guardar el recomendado en XISF"
# type = "boolean"
# default = true
# [[tool.dspx.parameters]]
# id = "ventana"
# label = "Abrir al acabar la ventana de resultados"
# type = "boolean"
# default = true
# [[tool.dspx.parameters]]
# id = "prefijo"
# label = "Prefijo de los archivos (vacío: el nombre de la imagen)"
# type = "text"
# ///
"""Candidatos de gradiente (paso L9 de la guía) dentro de DSPX.

Antes de empezar abre una ventana para elegir qué métodos se prueban y con qué valores (config_gradiente.py): se añaden,
quitan, duplican y encadenan, cada tipo de objeto tiene su lista y recuerda los cambios, y se importa y exporta. Al acabar abre otra (ventana_gradiente.py) con las previas, el
gradiente que quita cada uno, sus medidas y por qué gana el recomendado; desde ella se vuelve a la configuración y sólo se
calcula lo nuevo. El script espera a que se cierren: para lanzarlo sin nadie delante (DSPX --run-script),
--param ventana=false. Sin configurar se prueba la lista propuesta para el tipo o, si está, gradiente_lista.json de esta carpeta.

Necesita config_gradiente.py, ventana_gradiente.py, comun.py y cielo.py, halo.py y medidas.py (copias de sas/herramientas)
en la misma carpeta que este script: el modo seguro de DSPX no deja leer otras carpetas. No cambia la imagen: todos los
candidatos parten de la original, que se repone al acabar. Escribe las métricas en el Log (una línea JSON por candidato, un
resumen y el recomendado según la guía y el tipo de objeto). El elegido se abre en DSPX como imagen nueva y, si se pide, se
guarda como XISF en la carpeta de trabajo.

En una nebulosa que llena el campo no hay cielo de verdad: con «nebulosa» u «oscura» se descartan los modelos que se llevan
nebulosa extensa o su color rojo (Hα).
"""
import inspect
import json
import os
import time

import numpy as np

import dspx
import comun
import cielo
import config_gradiente as config
import halo
import medidas
import ventana_gradiente as ventana

if "proteger" not in inspect.signature(halo.calcular).parameters:
    raise SystemExit("halo.py es de una versión anterior. Ejecuta el instalador (instalar\\Instalar.cmd) o cópialo de "
                     "sas\\herramientas a la carpeta de este script.")

TIPOS = {"galaxia": "Galaxia", "nebulosa": "Nebulosa", "oscura": "Nebulosa oscura o polvo", "cumulo": "Cúmulo"}
EXTENSOS = ("nebulosa", "oscura")


def ajuste(nombre):
    """Un ajuste de sí o no. Todos valen sí de entrada, también si DSPX no puede leer la cabecera y no los conoce."""
    try:
        return bool(getattr(dspx.params, nombre))
    except AttributeError:
        return True


VENTANA, GRAXPERT, GUARDAR = ajuste("ventana"), ajuste("graxpert"), ajuste("guardar")
CONFIGURAR = VENTANA and ajuste("configurar")

img = dspx.image()
p0 = img.pixels().astype(np.float32)
VER = comun.prefijo(img, dspx.params)
TITULO = img.name or VER
if p0.shape[0] != 3:
    raise SystemExit("Este script necesita una imagen en color; en una mono usa Background Extraction y GraXpert.")
dspx.log("Imagen %dx%dx%d" % (p0.shape[2], p0.shape[1], p0.shape[0]))


# ---------------------------------------------------------------- pasos

actual = p0                       # la matriz que tiene ahora la imagen de trabajo (None: ninguna de las que hay en memoria)
_halo = {}                        # lo último de halo.calcular: la crominancia al 100 % y al 50 % salen de la misma cuenta


def poner(q):
    global actual
    if actual is not q:
        img.write(np.ascontiguousarray(q, dtype=np.float32))
        dspx.clear_undo()
        actual = q


def con_dspx(q, proceso, ajustes):
    global actual
    poner(q)
    actual = None
    dspx.run(proceso, **ajustes)
    r = img.pixels().astype(np.float32)
    actual = r
    return r


def fuera_halo(q, **ajustes):
    """(polinomio, polinomio + crominancia) de halo.py."""
    k = json.dumps(ajustes, sort_keys=True)
    if _halo.get("q") is not q or _halo.get("k") != k:
        _halo.clear()
        poly, croma, info = halo.calcular(q, base=hbase if q is p0 else None, **ajustes)
        dspx.log("halo: " + json.dumps(info, ensure_ascii=False))
        if croma is None and ajustes["croma"]:
            raise RuntimeError(info.get("aviso", "no se pudo ajustar la crominancia"))
        _halo.update(q=q, k=k, r=(poly, croma))
    return _halo["r"]


def aplicar(q, metodo, v):
    """Un paso de un candidato (los de config_gradiente.METODOS) sobre q. No cambia q."""
    BE, GX = "BackgroundExtraction", "GraXpertBackgroundExtraction"
    divide = v.get("correccion") == "dividir"
    if metodo in ("polinomio", "spline"):
        modelo = (dict(modelType="Polynomial", polyDegree=v["grado"]) if metodo == "polinomio"
                  else dict(modelType="SurfaceSpline", smoothing=v["suavizado"]))
        r = con_dspx(q, BE, dict(modelo, samplesPerRow=v["cajas"], tolerance=v["tolerancia"], normalize=True,
                                 targetCorrection="Divide" if divide else "Subtract"))
    elif metodo == "graxpert":
        r = con_dspx(q, GX, dict(method="AI", smoothing=v["suavizado"], correction="Division" if divide else "Subtraction"))
    elif metodo == "graxpert_sin":
        r = con_dspx(q, GX, dict(method="SampleFree", sampleFreeDegree=v["grado"], sampleFreeScale=v["escala"],
                                 sampleFreeSmoothness=v["suavizado"], sampleFreeProtect=v["proteger"],
                                 correction="Division" if divide else "Subtraction"))
    elif metodo == "oscuras":
        r = cielo.plano_oscuras(q, v["parte"] / 100.0)
    elif metodo == "halo":
        r = fuera_halo(q, escala=v["agrandar"], croma=False)[0]
    elif metodo in ("crominancia", "crominancia_neb"):
        poly, croma = fuera_halo(q, escala=v["agrandar"], cajas=v["cajas"], suavizado=v["suavizado"], croma=True,
                                 proteger=metodo == "crominancia_neb")
        f = np.float32(v["crominancia"] / 100.0)
        return croma if f == 1 else poly + f * (croma - poly)
    elif metodo in ("cielo", "bordes"):
        r = cielo.corregir(q, masc, bordes=metodo == "bordes")
    else:
        raise ValueError(metodo)
    f = np.float32(v["fuerza"] / 100.0)
    return r if f == 1 else q + f * (r - q)


guardados = {}                    # imagen tras los primeros pasos de una cadena, mientras otra la vaya a usar


def cadena(c, pendientes=()):
    """Aplica todos los pasos de un candidato. Lo que otra cadena pendiente vaya a repetir se queda en memoria."""
    pasos, q, n = c["pasos"], p0, 0
    for k in range(len(pasos), 0, -1):
        if json.dumps(pasos[:k]) in guardados:
            q, n = guardados[json.dumps(pasos[:k])], k
            break
    for k in range(n, len(pasos)):
        q = aplicar(q, *pasos[k])
        if any(len(o["pasos"]) > k + 1 and o["pasos"][:k + 1] == pasos[:k + 1] for o in pendientes):
            guardados[json.dumps(pasos[:k + 1])] = q
    for k in list(guardados):
        i = json.loads(k)
        if not any(len(o["pasos"]) > len(i) and o["pasos"][:len(i)] == i for o in pendientes):
            del guardados[k]
    return q


# ---------------------------------------------------------------- medidas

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


def medir(nombre, p, seg):
    """(métricas, copia reducida). Las imágenes enteras no caben todas en memoria."""
    m = medidas.medir_gradiente(base, p)
    m.update(manchas(p))
    m["segundos"] = round(seg, 1)
    m["mediana_rgb"] = [round(float(np.median(p[c][::8, ::8])), 6) for c in range(3)]
    dspx.log("CANDIDATO " + json.dumps({"id": nombre, **m}, ensure_ascii=False))
    return m, ventana.reducir(p)


ERRORES = (dspx.ProcessError, dspx.LicenseError, RuntimeError, np.linalg.LinAlgError)
hechos, fallidos = {}, {}         # clave del candidato -> (métricas, copia reducida) o motivo del error
PLANO = config.candidato(config.paso("polinomio", grado=1))
FUERA = config.candidato(config.paso("halo"))


def calcular(lista):
    """Calcula los candidatos que falten."""
    faltan = [c for c in lista if config.clave(c) not in hechos]
    for i, c in enumerate(faltan):
        k, n = config.clave(c), config.nombre(c)
        dspx.progress(i / len(faltan), "%d de %d: %s" % (i + 1, len(faltan), n))
        t0 = time.time()
        try:
            q = cadena(c, faltan[i + 1:])
        except ERRORES as e:
            fallidos[k] = str(e)
            dspx.log("%s: no se pudo (%s)" % (n, e), "warning")
            continue
        fallidos.pop(k, None)
        hechos[k] = medir(n, q, time.time() - t0)
    guardados.clear()
    dspx.progress_reset()


# ---------------------------------------------------------------- recomendación

def recomendar(resultados, tipo):
    """La regla de la guía (medidas.elegir_gradiente, la misma que en SASpro) y, si la hay, una alternativa igual de segura
    con bastante menos mancha de color, que esa regla no mira."""
    extenso_rojo = tipo in EXTENSOS
    campo = base["objeto_campo_pct"]
    extenso, tope = medidas.tope_gradiente(campo, tipo)
    plano, protegida = config.nombre(PLANO), config.nombre(config.candidato(config.paso("crominancia_neb")))
    # La regla busca el polinomio 1 por su nombre para medir cuánto aplana cada uno: que no tome por él a una variante.
    # El plano en zonas oscuras también tiene allí su nombre: es el preferido de la guía si la nebulosa llena el campo.
    propios = {plano: plano, config.nombre(config.candidato(config.paso("oscuras"))): "Polinomio celdas oscuras"}
    c = [{"id": x["id"], "metricas": x["metricas"],
          "metodo": propios.get(x["id"], x["id"].replace("polinomio 1", "polinomio de grado 1"))}
         for x in resultados if x["id"] != "sin tocar"]
    aplanan = {}
    if extenso and tipo != "galaxia" and plano not in {x["id"] for x in c} and config.clave(PLANO) in hechos:
        # El polinomio 1 no está en la lista: se compara con él igual, sin que pueda salir recomendado.
        ref = {"id": plano, "metodo": plano, "metricas": dict(hechos[config.clave(PLANO)][0])}
        fuera = set(medidas.aplanado_gradiente([ref] + c, True))
        aplanan = {x["id"]: x["no_cumple"] for x in c if x["id"] in fuera}
        for x in c:
            x["metricas"]["no_cumple"] = list(x.get("no_cumple") or [])
        c = [x for x in c if x["id"] not in fuera] or c
    conservan = [x for x in c if (x["metricas"].get("rojo_quitado_pct") or 0) <= ventana.ROJO_MAX]
    quitan_rojo = [x["id"] for x in c if x not in conservan]
    c = conservan or c
    mejor, criterio, motivo = medidas.elegir_gradiente(c, campo, tipo)
    r = {"recomendado": mejor, "criterio": criterio, "motivo": motivo,
         "descartados": {**aplanan, **{x["id"]: x["no_cumple"] for x in c if x.get("no_cumple")}}}
    if quitan_rojo and conservan:
        r["descartados"].update({n: ["quita el rojo de la nebulosa"] for n in quitan_rojo})
    for x in c:
        if x.get("no_cumple"):
            x["metricas"]["no_cumple"] = list(x["no_cumple"])
    m = next((x["metricas"] for x in c if x["id"] == mejor), None)
    if m and extenso_rojo:
        # Aquí las «manchas de color» son en parte nebulosa y premiarían al que se la lleva: la alternativa es la crominancia
        # que no sigue los excesos de color, si cumple.
        a = next((x for x in c if x["id"] == protegida and x["id"] != mejor), None)
        if a and not ventana.fallos(a["metricas"], tope):
            r["alternativa"] = protegida
            r["por_que_alternativa"] = "corrige también el color del fondo sin seguir el rojo de la nebulosa; compararla a ojo"
    elif m:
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


def evaluar(lista, tipo):
    """(mini, resultados, recomendación, tope) de los candidatos calculados de la lista."""
    mini, resultados = {"sin tocar": original[1]}, [{"id": "sin tocar", "metricas": dict(original[0])}]
    for c in lista:
        if config.clave(c) in hechos:
            m, r = hechos[config.clave(c)]
            resultados.append({"id": config.nombre(c), "metricas": dict(m)})       # copia: cada tipo añade lo suyo
            mini[config.nombre(c)] = r
    if tipo in EXTENSOS and config.clave(FUERA) in hechos:
        rojo = ventana.rojo_quitado({**mini, "(referencia)": hechos[config.clave(FUERA)][1]}, "(referencia)")
        for x in resultados:
            x["metricas"]["rojo_quitado_pct"] = rojo.get(x["id"])
    rec = recomendar(resultados, tipo)
    tope = medidas.tope_gradiente(base["objeto_campo_pct"], tipo)[1]
    for x in ventana.ordenar(resultados, rec, tope):
        dspx.log("%s [%s]: %s" % (x["id"], ventana.etiqueta(x["id"], x["metricas"], rec, tope),
                                  " ".join(ventana.razones(x["id"], resultados, rec, tope))))
    dspx.log("RESUMEN " + json.dumps(resultados, ensure_ascii=False))
    dspx.log("RECOMENDADO " + json.dumps(rec, ensure_ascii=False))
    return mini, resultados, rec, tope


# ---------------------------------------------------------------- guardar

def archivo(nombre):
    """Nombre del XISF. Los de siempre se conservan: otros pasos de la guía los buscan así."""
    t = nombre
    for a, b in (("propio polinomio fuera del halo", "halo"), ("propio fuera del halo + crominancia sin nebulosa",
                 "halo_croma_sin_nebulosa"), ("propio fuera del halo + crominancia 50 %", "halo_croma50"),
                 ("propio fuera del halo + crominancia", "halo_croma"), (" + ", "_"), (",", "-")):
        t = t.replace(a, b)
    return VER + "_grad_" + comun.limpiar_nombre(t)


def como_nueva(nombre):
    """Copia de la imagen de trabajo como imagen del script, con su cabecera y su astrometría. dspx.new no lleva la
    astrometría, así que pasa por un archivo temporal de la carpeta de trabajo."""
    tmp = "_abrir_tmp.xisf"
    try:
        img.save(tmp, overwrite=True)
        return dspx.load(tmp)
    except (OSError, ValueError) as e:
        dspx.log("%s se abre sin astrometría (%s)." % (nombre, e), "warning")
        r = dspx.new(p0.shape[2], p0.shape[1], 3)
        r.write(img.pixels())
        r.copy_metadata(img)
        return r
    finally:
        try:                                                # DSPX copiaría a los resultados lo que quede aquí
            os.remove(tmp)
        except OSError:
            pass


def entregar(elegidos, abrir, archivos):
    """Abre los elegidos como imágenes nuevas de DSPX (salen al acabar el script) y, si se pide, los guarda en XISF."""
    for i, c in enumerate(elegidos):
        n = config.nombre(c)
        dspx.progress(i / len(elegidos), "Preparando %s" % n)
        try:
            # Sobre la propia imagen (copia de trabajo): así el archivo lleva su cabecera y su astrometría, y la SPCC
            # puede usarlo. El master no se toca: se repone al acabar.
            poner(cadena(c, elegidos[i + 1:]))
            if archivos:
                img.save(archivo(n) + ".xisf")
                dspx.log("Guardado %s.xisf" % archivo(n))
            if abrir:
                nueva = como_nueva(n)
                dspx.add_image(nueva, archivo(n))
                del nueva                                   # cientos de MB
                dspx.log("Se abre en DSPX: %s" % archivo(n))
        except ERRORES + (OSError, ValueError) as e:
            dspx.log("No se pudo entregar %s: %s" % (n, e), "warning")
    guardados.clear()
    dspx.progress_reset()


# ---------------------------------------------------------------- tandas

def lista_inicial(tipo):
    ruta = os.path.join(comun.AQUI, "gradiente_lista.json")
    if os.path.exists(ruta):
        try:
            with open(ruta, encoding="utf-8") as f:
                lista, t = config.de_texto(f.read())
            dspx.log("Lista de candidatos: gradiente_lista.json")
            return lista, tipo or (t if t in TIPOS else "")
        except (OSError, ValueError) as e:
            dspx.log("gradiente_lista.json no se puede usar (%s): se prueba la lista propuesta." % e, "warning")
    return config.guia(tipo, GRAXPERT), tipo


def ruta_listas():
    """Donde se recuerda la lista de cada tipo de objeto: la carpeta que DSPX guarda para este script entre una vez y otra."""
    return os.path.join(str(dspx.data_dir()), "gradiente_listas.json")


def preguntar(lista, tipo, elegido=None, otra_vez=False):
    """(lista, tipo) de la ventana de configuración; None si se cierra sin lanzar. Recuerda los cambios de cada tipo."""
    dspx.log("Ventana de configuración abierta: elige qué probar y pulsa Lanzar.")
    r = config.abrir(TITULO, listas.get(tipo, lista), tipo, TIPOS, GRAXPERT, hechos, fallidos, elegido, otra_vez, listas)
    try:
        config.guardar_listas(ruta_listas(), listas)
    except Exception as e:  # sin esa carpeta los cambios valen sólo mientras dura el script
        dspx.log("No se pudieron recordar las listas para otra vez: %s" % e, "warning")
    return r


tipo = comun.tipo(dspx.params, obligatorio=not CONFIGURAR)
lista, tipo = lista_inicial(tipo)
listas = {}                       # {tipo: lista cambiada en la ventana}, de esta vez y de las anteriores
if VENTANA:
    ventana.nitida()
if CONFIGURAR:
    try:
        listas = config.leer_listas(ruta_listas())
    except Exception as e:
        dspx.log("No se pudieron leer las listas de otras veces: %s" % e, "warning")
    if lista != config.guia(tipo, GRAXPERT):                # gradiente_lista.json manda sobre lo recordado
        listas.pop(tipo, None)
    try:
        r = preguntar(lista, tipo)
    except Exception as e:  # sin tkinter o sin permiso para abrir ventanas
        dspx.log("No se pudo abrir la ventana de configuración (%s): se prueba la lista propuesta." % e, "warning")
        CONFIGURAR, tipo = False, tipo or comun.tipo(dspx.params)
        r = lista or config.guia(tipo, GRAXPERT), tipo
    if r is None:
        dspx.log("Cancelado: no se ha probado nada y la imagen no ha cambiado.")
        raise SystemExit(0)
    lista, tipo = r

t = time.time()
dspx.progress(None, "Midiendo la imagen")
base = medidas.preparar_gradiente(p0)
hbase = halo.preparar(p0)
masc, ncc, ntot = cielo.mascara_cielo(medidas.binar(medidas.lum(p0), cielo.B))
dspx.log("Preparado en %.1f s; objeto en el %.0f %% del campo; cielo con máscara: %d de %d cajas"
         % (time.time() - t, base["objeto_campo_pct"], ncc, ntot))
original = medir("sin tocar", p0, 0.0)

elegidos, marcados, abrir, archivos = [], [], False, GUARDAR and not VENTANA
v = {}
while True:
    # Sin repetidos: dos candidatos iguales se lanzan una vez.
    usados = list({config.clave(c): c for c in lista if c["usar"]}.values())
    necesarios = usados + ([FUERA] if tipo in EXTENSOS else []) + (
        [PLANO] if tipo != "galaxia" and medidas.tope_gradiente(base["objeto_campo_pct"], tipo)[0] else [])
    dspx.log("Tipo de objeto: %s. Candidatos: %s" % (tipo, "; ".join(config.nombre(c) for c in usados)))
    calcular(list({config.clave(c): c for c in necesarios}.values()))
    poner(p0)
    mini, resultados, rec, tope = evaluar(usados, tipo)
    por_nombre = {config.nombre(c): c for c in usados}
    if not VENTANA:                                         # sin nadie que elija: el recomendado y los propios que cumplen
        propios = [x["id"] for x in resultados if x["id"].startswith("propio") and not ventana.fallos(x["metricas"], tope)]
        elegidos = [n for n in dict.fromkeys(propios + [rec["recomendado"]]) if n] if GUARDAR else []
        break
    nota = "La imagen no ha cambiado."
    malos = [config.nombre(c) for c in usados if config.clave(c) in fallidos]
    if malos:
        nota += " No se pudo calcular: %s (motivo en el Log)." % "; ".join(malos)
    try:
        while True:
            dspx.log("Ventana de resultados abierta: el script sigue al cerrarla.")
            v = ventana.abrir(TITULO, mini, resultados, rec, tope, nota, marcados, v.get("archivo", False), CONFIGURAR)
            marcados = v["marcados"]
            if v["accion"] != "configurar":
                break
            r = preguntar(lista, tipo, config.clave(por_nombre[v["elegido"]]) if v["elegido"] in por_nombre else None, True)
            if r is not None:
                break
    except Exception as e:  # las mismas previas, como imagen de DSPX
        dspx.log("No se pudo abrir la ventana (%s): las previas se abren como imagen nueva." % e, "warning")
        lam = ventana.lamina(mini, resultados, rec, tope, lambda t, n: dspx.text(t, n).mask)
        try:
            hoja = dspx.new(lam.shape[2], lam.shape[1], 3)
            hoja.write(lam)
            dspx.add_image(hoja, VER + "_gradiente_previas")
        except dspx.LicenseError as e2:
            dspx.log("Tampoco se pudo abrir la imagen con las previas: %s" % e2, "warning")
        elegidos, archivos = [rec["recomendado"]] if GUARDAR and rec["recomendado"] else [], GUARDAR
        break
    if v["accion"] == "abrir":
        elegidos, abrir, archivos = v["abrir"], True, v["archivo"]
    if v["accion"] != "configurar":
        break
    lista, tipo = r

entregar([por_nombre[n] for n in elegidos if n in por_nombre], abrir, archivos)
poner(p0)
