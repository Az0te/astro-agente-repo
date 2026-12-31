"""Qué candidatos de gradiente se prueban: catálogo de métodos con sus valores, las listas propuestas para cada tipo de objeto y la ventana para cambiarlas.

Un candidato es una lista de pasos [método, valores] que se aplican uno tras otro, y «usar» dice si se lanza. Las listas se
guardan y se abren como JSON. gradiente_candidatos.py pone aquí la lista y aplica los pasos; este archivo no toca la imagen."""
import copy
import json
import re

VERSION = 1
SUMA = [("restar", "Restar"), ("dividir", "Dividir")]


def _n(corto, texto, defecto, minimo, maximo, paso, ayuda):
    return {"clase": "num", "corto": corto, "texto": texto, "defecto": defecto, "min": minimo, "max": maximo, "paso": paso,
            "ayuda": ayuda}


def _s(corto, texto, defecto, ayuda):
    return {"clase": "sino", "corto": corto, "texto": texto, "defecto": defecto, "ayuda": ayuda}


CORRECCION = {"clase": "lista", "corto": "", "texto": "Corrección", "defecto": "restar", "opciones": SUMA,
              "ayuda": "Restar para un gradiente de luz; dividir para un viñeteo que no quitaron los planos."}
FUERZA = _n("fuerza", "Fuerza (%)", 100, 5, 100, 5, "Cuánto se aplica de la corrección: al 50 % se quita la mitad del fondo.")
CAJAS = "Cajas a lo ancho con las que se mide el cielo: más cajas siguen gradientes más pequeños."
TOLERANCIA = ("Las cajas que sobresalen del fondo más de estos σ se descartan. Más baja, más nebulosa queda fuera del "
              "modelo.")
AGRANDAR = "Cuánto se agranda la zona del objeto que no cuenta como cielo: 1,1 es un 10 % más."

# Los rangos son los de los procesos de DSPX (Beta 58) o más estrechos cuando el resto no sirve para un gradiente.
METODOS = {
    "polinomio": {
        "texto": "DSPX: polinomio", "de": "Background Extraction",
        "ayuda": "Un fondo muy liso. De grado 1 o 2 casi no puede seguir a la nebulosa.",
        "valores": {
            "grado": _n("", "Grado", 2, 1, 8, 1, "1 es un plano inclinado; 2, una curva suave. Desde 4 puede ondular."),
            "cajas": _n("cajas", "Cajas por fila", 12, 2, 60, 1, CAJAS),
            "tolerancia": _n("tolerancia", "Tolerancia (σ)", 3.0, 0.1, 20.0, 0.1, TOLERANCIA),
            "correccion": CORRECCION, "fuerza": FUERZA}},
    "spline": {
        "texto": "DSPX: spline", "de": "Background Extraction",
        "ayuda": "Una superficie flexible. Sigue gradientes irregulares, pero también puede llevarse nebulosa.",
        "valores": {
            "suavizado": _n("", "Suavizado", 0.5, 0.0, 1.0, 0.05, "Más alto, fondo más liso y menos riesgo para la nebulosa."),
            "cajas": _n("cajas", "Cajas por fila", 10, 2, 60, 1, CAJAS),
            "tolerancia": _n("tolerancia", "Tolerancia (σ)", 3.0, 0.1, 20.0, 0.1, TOLERANCIA),
            "correccion": CORRECCION, "fuerza": FUERZA}},
    "graxpert": {
        "texto": "GraXpert: IA", "de": "GraXpert",
        "ayuda": "El modelo de inteligencia artificial de GraXpert. Es el más lento.",
        "valores": {
            "suavizado": _n("", "Suavizado", 0.5, 0.0, 1.0, 0.05, "Más alto, fondo más liso."),
            "correccion": CORRECCION, "fuerza": FUERZA}},
    "graxpert_sin": {
        "texto": "GraXpert: sin muestras", "de": "GraXpert",
        "ayuda": "Ajusta el fondo con la propia imagen, sin IA. Necesita GraXpert 4 o posterior.",
        "valores": {
            "grado": _n("grado", "Grado", 1, 1, 6, 1, "Grado del polinomio que quita primero el gradiente ancho."),
            "escala": _n("escala", "Escala", 5.0, 1.0, 10.0, 0.5, "Más alta, sólo sigue los gradientes anchos."),
            "suavizado": _n("suavizado", "Suavizado", 1.0, 0.0, 3.0, 0.1, "Suavizado extra del fondo."),
            "proteger": _s("sin proteger", "Proteger lo brillante", True, "Deja nebulosas y estrellas fuera del modelo."),
            "correccion": CORRECCION, "fuerza": FUERZA}},
    "oscuras": {
        "texto": "Propio: plano en las zonas oscuras", "de": "AstroPilot",
        "ayuda": "Un plano ajustado sólo en las zonas más oscuras. Para nebulosa o polvo que llenan el campo.",
        "valores": {
            "parte": _n("zonas", "Zonas usadas (%)", 25, 5, 60, 5, "Qué parte del campo, empezando por lo más oscuro."),
            "fuerza": FUERZA}},
    "halo": {
        "texto": "Propio: polinomio fuera del halo", "de": "AstroPilot",
        "ayuda": "Polinomio de grado 2 medido sólo fuera del objeto y de su halo.",
        "valores": {
            "agrandar": _n("objeto", "Agrandar el objeto (×)", 1.1, 1.0, 2.0, 0.05, AGRANDAR), "fuerza": FUERZA}},
    "crominancia": {
        "texto": "Propio: crominancia", "de": "AstroPilot",
        "ayuda": "El anterior y, además, corrige el color del cielo. En una nebulosa que llena el campo se lleva su rojo.",
        "valores": {
            "crominancia": _n("", "Crominancia (%)", 100, 5, 100, 5, "Cuánto se corrige el color. La luz se corrige entera."),
            "suavizado": _n("suavizado", "Suavizado", 0.005, 0.001, 0.2, 0.001, "Más alto, el color corregido cambia más despacio."),
            "cajas": _n("cajas", "Cajas de cielo", 21, 10, 40, 1, CAJAS),
            "agrandar": _n("objeto", "Agrandar el objeto (×)", 1.1, 1.0, 2.0, 0.05, AGRANDAR)}},
    "crominancia_neb": {
        "texto": "Propio: crominancia sin nebulosa", "de": "AstroPilot",
        "ayuda": "Corrige el color del cielo sin apoyarse en las zonas con exceso de color, para no llevarse la nebulosa.",
        "valores": {
            "crominancia": _n("", "Crominancia (%)", 100, 5, 100, 5, "Cuánto se corrige el color. La luz se corrige entera."),
            "suavizado": _n("suavizado", "Suavizado", 0.05, 0.001, 0.2, 0.001, "Más alto, el color corregido cambia más despacio."),
            "cajas": _n("cajas", "Cajas de cielo", 21, 10, 40, 1, CAJAS),
            "agrandar": _n("objeto", "Agrandar el objeto (×)", 1.1, 1.0, 2.0, 0.05, AGRANDAR)}},
    "bordes": {
        "texto": "Propio: bordes", "de": "AstroPilot",
        "ayuda": "Corrige sólo cerca de los bordes. Suele ir después de otro método.",
        "valores": {"fuerza": FUERZA}},
    "cielo": {
        "texto": "Propio: cielo con máscara", "de": "AstroPilot",
        "ayuda": "Alisa el cielo que queda fuera del objeto. Suele ir después de otro método; con nebulosa que llena el campo, "
                 "se la puede llevar.",
        "valores": {"fuerza": FUERZA}},
}


# ---------------------------------------------------------------- lista

def paso(metodo, **valores):
    v = {k: d["defecto"] for k, d in METODOS[metodo]["valores"].items()}
    v.update(valores)
    return [metodo, v]


def candidato(*pasos, usar=True):
    return {"usar": usar, "pasos": list(pasos)}


def clave(c):
    """Lo mismo para dos candidatos que hacen lo mismo: lo ya calculado no se repite."""
    return json.dumps(c["pasos"], sort_keys=True)


def _numero(v):
    return ("%g" % v).replace(".", ",")


def _nombre_paso(metodo, v):
    dif = {k: x for k, x in v.items() if x != METODOS[metodo]["valores"][k]["defecto"]}
    if metodo == "polinomio":
        t = "DSPX polinomio %s" % _numero(v["grado"])
        dif.pop("grado", None)
    elif metodo == "spline":
        t = "DSPX spline " + _numero(v["suavizado"])
        dif.pop("suavizado", None)
    elif metodo == "graxpert":
        t = "GraXpert IA " + _numero(v["suavizado"])
        dif.pop("suavizado", None)
    elif metodo == "graxpert_sin":
        t = "GraXpert sin muestras grado %s" % _numero(v["grado"])
        dif.pop("grado", None)
    elif metodo == "oscuras":
        t = "propio plano en zonas oscuras"
    elif metodo == "halo":
        t = "propio polinomio fuera del halo"
    elif metodo in ("crominancia", "crominancia_neb"):
        t = "propio fuera del halo + crominancia" + (" sin nebulosa" if metodo == "crominancia_neb" else "")
        if "crominancia" in dif:
            t += " %s %%" % _numero(dif.pop("crominancia"))
    else:
        t = {"bordes": "bordes", "cielo": "cielo con máscara"}[metodo]
    extra = []
    for k, x in dif.items():
        d = METODOS[metodo]["valores"][k]
        if d["clase"] == "num":
            extra.append("%s %s%s" % (d["corto"], _numero(x), " %" if k in ("fuerza", "parte") else ""))
        elif d["clase"] == "sino":
            extra.append(d["corto"])
        else:
            extra.append(dict(d["opciones"])[x].lower())
    return t + (" (%s)" % ", ".join(extra) if extra else "")


def nombre(c):
    """Nombre que sale en la tabla: el método y sólo los valores distintos de los normales. Distinto si algo cambia."""
    return " + ".join(_nombre_paso(m, v) for m, v in c["pasos"])


TIPOS = ("galaxia", "nebulosa", "oscura", "cumulo")


def guia(tipo, graxpert=True):
    """La lista de un tipo de objeto: primero sus candidatos propuestos y detrás, sin marcar, los que se proponen para los
    demás tipos. Así están todos en todos los tipos y sólo cambia lo marcado. [] sin tipo."""
    lista = _propuestos(tipo, graxpert)
    ya = {clave(c) for c in lista}
    for t in TIPOS if lista else ():
        for c in _propuestos(t, graxpert):
            if clave(c) not in ya:
                ya.add(clave(c))
                lista.append(dict(c, usar=False))
    return lista


def _propuestos(tipo, graxpert):
    """Los candidatos que se proponen para cada tipo de objeto (guía, lineal/09).

    Galaxia: hay cielo libre, así que ganan las cadenas que terminan en el modelo del cielo. Nebulosa: no lo hay; esas cadenas
    la aplanan y la crominancia completa se lleva su rojo, así que salen las que la respetan. Oscura: además, pocos métodos
    flexibles, porque el polvo se parece al fondo. Cúmulo: casi todo es cielo y caben modelos más flexibles."""
    p, c = paso, candidato
    gx = dict(usar=graxpert)
    if tipo == "galaxia":
        return [c(p("polinomio", grado=1)), c(p("polinomio")), c(p("spline")), c(p("graxpert"), **gx),
                c(p("polinomio"), p("graxpert", suavizado=0.9), **gx), c(p("graxpert_sin"), **gx),
                c(p("halo")), c(p("halo", agrandar=1.4)), c(p("crominancia")), c(p("crominancia", agrandar=1.4)),
                c(p("crominancia"), p("cielo")), c(p("crominancia"), p("bordes")),
                c(p("crominancia"), p("bordes"), p("cielo")), c(p("graxpert"), p("bordes"), p("cielo"), **gx)]
    if tipo == "nebulosa":
        return [c(p("polinomio", grado=1)), c(p("polinomio")), c(p("oscuras")), c(p("spline", suavizado=0.8)),
                c(p("graxpert", suavizado=0.9), **gx), c(p("polinomio"), p("graxpert", suavizado=0.9), **gx),
                c(p("graxpert_sin"), **gx), c(p("halo")), c(p("crominancia_neb")), c(p("crominancia_neb", crominancia=50)),
                c(p("crominancia", crominancia=50)), c(p("oscuras"), p("crominancia_neb")), c(p("crominancia_neb"), p("bordes"))]
    if tipo == "oscura":
        return [c(p("polinomio", grado=1)), c(p("oscuras")), c(p("oscuras", parte=15)), c(p("polinomio")),
                c(p("spline", suavizado=0.9)), c(p("graxpert_sin"), **gx), c(p("halo")), c(p("crominancia_neb")),
                c(p("crominancia_neb", crominancia=50)), c(p("oscuras"), p("crominancia_neb")),
                c(p("graxpert", suavizado=1.0), usar=False)]
    if tipo == "cumulo":
        return [c(p("polinomio", grado=1)), c(p("polinomio")), c(p("polinomio", grado=3)), c(p("spline")),
                c(p("spline", suavizado=0.25)), c(p("graxpert"), **gx), c(p("graxpert", suavizado=0.8), **gx),
                c(p("graxpert_sin"), **gx), c(p("halo")), c(p("crominancia")), c(p("crominancia"), p("cielo")),
                c(p("crominancia"), p("bordes"))]
    return []


def _valor(d, x):
    """Un valor leído de un archivo o escrito a mano, dentro de su rango. ValueError si no vale."""
    if d["clase"] == "sino":
        if not isinstance(x, bool):
            raise ValueError("%s: tiene que ser sí o no" % d["texto"])
        return x
    if d["clase"] == "lista":
        if x not in dict(d["opciones"]):
            raise ValueError("%s: «%s» no es una opción" % (d["texto"], x))
        return x
    try:
        x = float(str(x).strip().replace(",", "."))
    except ValueError:
        raise ValueError("%s: «%s» no es un número" % (d["texto"], x)) from None
    if not d["min"] <= x <= d["max"]:
        raise ValueError("%s: va de %s a %s" % (d["texto"], _numero(d["min"]), _numero(d["max"])))
    return int(round(x)) if isinstance(d["defecto"], int) else round(x, 4)


def a_texto(lista, tipo=""):
    return json.dumps({"version": VERSION, "tipo": tipo, "candidatos": lista}, ensure_ascii=False, indent=1)


def de_texto(t):
    """(lista, tipo) de un JSON guardado. ValueError con el motivo si no es una lista de candidatos válida."""
    try:
        d = json.loads(t)
        lista = []
        for c in d["candidatos"]:
            pasos = []
            for m, v in c["pasos"]:
                if m not in METODOS:
                    raise ValueError("no conozco el método «%s»" % m)
                normal = METODOS[m]["valores"]
                pasos.append(paso(m, **{k: _valor(normal[k], x) for k, x in v.items() if k in normal}))
            if pasos:
                lista.append(candidato(*pasos, usar=bool(c.get("usar", True))))
    except (KeyError, TypeError, AttributeError, json.JSONDecodeError):
        raise ValueError("no es una lista de candidatos de gradiente") from None
    if not lista:
        raise ValueError("la lista está vacía")
    return lista, str(d.get("tipo") or "")


def leer_listas(ruta):
    """{tipo: lista} con lo que se cambió otras veces. {} si no hay nada o el archivo no se entiende."""
    try:
        with open(ruta, encoding="utf-8") as f:
            d = json.load(f)["listas"]
        return {t: de_texto(json.dumps({"candidatos": d[t]}))[0] for t in TIPOS if d.get(t)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def guardar_listas(ruta, listas):
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump({"version": VERSION, "listas": listas}, f, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------- ventana

def abrir(titulo, lista, tipo, tipos, graxpert=True, hechos=(), fallidos=None, elegido=None, otra_vez=False,
          listas=None):
    """Abre la ventana y espera. Devuelve (lista, tipo) al pulsar Lanzar o None si se cierra. tipos: {id: nombre};
    hechos y fallidos: claves ya calculadas y las que dieron error, con su motivo. listas: {tipo: lista} con las que se han
    cambiado; al cerrar, de cualquier forma, quedan ahí los cambios de cada tipo."""
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    import ventana_gradiente as V

    root = tk.Tk()
    try:
        root.withdraw()
        base = V.estilo(root, "Gradiente: qué probar - " + titulo)
        return _montar(root, tk, ttk, filedialog, messagebox, V, base, copy.deepcopy(lista), tipo, tipos, graxpert,
                       set(hechos), fallidos or {}, elegido, otra_vez, {} if listas is None else listas)
    finally:
        V.cerrar(root)


def _montar(root, tk, ttk, filedialog, messagebox, V, base, lista, tipo, tipos, graxpert, hechos, fallidos,
            elegido, otra_vez, listas):
    letra = base.measure("0")
    salida = {"r": None}
    est = {"i": 0}
    ids = [""] + list(tipos)
    rotulos = ["(elige uno)"] + list(tipos.values())
    v_tipo = tk.StringVar(root, rotulos[ids.index(tipo) if tipo in ids else 0])

    def tipo_id():
        return ids[rotulos.index(v_tipo.get())]

    # --- pie
    pie = ttk.Frame(root)
    pie.pack(side="bottom", fill="x", padx=12, pady=(6, 10))
    b_lanzar = ttk.Button(pie, style="Fuerte.TButton")
    b_lanzar.pack(side="right")
    ttk.Button(pie, text="Volver a los resultados" if otra_vez else "Cancelar", command=root.quit).pack(side="right", padx=8)
    aviso = ttk.Label(pie, foreground=V.GRIS, justify="left")
    aviso.pack(side="left", fill="x", expand=True)

    # --- cabecera
    cab = ttk.Frame(root)
    cab.pack(fill="x", padx=12, pady=(10, 6))
    ttk.Label(cab, text="Tipo de objeto:").pack(side="left")
    c_tipo = ttk.Combobox(cab, textvariable=v_tipo, values=rotulos, state="readonly", width=26)
    c_tipo.pack(side="left", padx=8)
    ttk.Label(cab, text="Según el tipo cambian los candidatos marcados y los límites para recomendar uno.",
              foreground=V.GRIS).pack(side="left")

    cuerpo = ttk.Frame(root)
    cuerpo.pack(fill="both", expand=True, padx=12)
    cuerpo.columnconfigure(0, weight=3, uniform="c")
    cuerpo.columnconfigure(1, weight=2, uniform="c")
    cuerpo.rowconfigure(0, weight=1)

    # --- lista
    izq = ttk.Frame(cuerpo)
    izq.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
    bot2 = ttk.Frame(izq)
    bot2.pack(side="bottom", fill="x", pady=(4, 0))
    bot = ttk.Frame(izq)
    bot.pack(side="bottom", fill="x", pady=(6, 0))
    marco = ttk.Frame(izq)
    marco.pack(fill="both", expand=True)
    tabla = ttk.Treeview(marco, columns=("nombre", "estado"), selectmode="browse", height=8)
    desl = ttk.Scrollbar(marco, orient="vertical", command=tabla.yview)
    tabla.configure(yscrollcommand=desl.set)
    desl.pack(side="right", fill="y")
    tabla.pack(side="left", fill="both", expand=True)
    tabla.heading("#0", text="Probar")
    tabla.column("#0", width=letra * 9, stretch=False, anchor="center")
    tabla.heading("nombre", text="Candidato", anchor="w")
    tabla.column("nombre", width=letra * 40, stretch=True)
    tabla.heading("estado", text="Estado")
    tabla.column("estado", width=letra * 13, stretch=False, anchor="center")
    if not otra_vez:                                        # la primera vez no hay nada calculado
        tabla.configure(displaycolumns=("nombre",))
    tabla.tag_configure("no", foreground="#8a8a8a")
    tabla.tag_configure("mal", foreground=V.ROJO)

    # --- editor
    der = ttk.Frame(cuerpo)
    der.grid(row=0, column=1, sticky="nsew")
    titulo_ed = ttk.Label(der, justify="left", foreground=V.VERDE)
    titulo_ed.pack(anchor="w", fill="x")
    lienzo = tk.Canvas(der, bg=V.FONDO, highlightthickness=0, width=200, height=200)
    desl_ed = ttk.Scrollbar(der, orient="vertical", command=lienzo.yview)
    lienzo.configure(yscrollcommand=desl_ed.set)
    desl_ed.pack(side="right", fill="y")
    lienzo.pack(side="left", fill="both", expand=True, pady=(6, 0))
    ed = ttk.Frame(lienzo)
    dentro = lienzo.create_window(0, 0, window=ed, anchor="nw")
    ed.bind("<Configure>", lambda e: lienzo.configure(scrollregion=(0, 0, e.width, e.height)))
    textos_ed = []

    def ancho_editor(e):
        lienzo.itemconfigure(dentro, width=e.width)
        titulo_ed.configure(wraplength=e.width)
        for t in textos_ed:
            t.configure(wraplength=max(150, e.width - 40))
    lienzo.bind("<Configure>", ancho_editor)

    def estado_de(c):
        k = clave(c)
        return "no se pudo" if k in fallidos else "ya calculado" if k in hechos else ""

    def pintar_fila(i):
        c = lista[i]
        e = estado_de(c)
        tabla.item(str(i), text="☑" if c["usar"] else "☐", values=(nombre(c), e),
                   tags=("mal",) if e == "no se pudo" else () if c["usar"] else ("no",))

    def resumen():
        usados = {clave(c) for c in lista if c["usar"]}
        nuevos = usados - hechos
        t = "Lanzar (%d)" % len(usados)
        if otra_vez:
            t = "Ver resultados (%d)" % len(usados) if usados and not nuevos else "Lanzar (%d por calcular)" % len(nuevos)
        b_lanzar.configure(text=t)
        falta = "Elige el tipo de objeto." if not tipo_id() else "Marca al menos un candidato." if not usados else ""
        b_lanzar.state(["disabled"] if falta else ["!disabled"])
        k = clave(lista[est["i"]]) if lista else None
        if falta:
            aviso.configure(text=falta, foreground=V.ROJO)
        elif k in fallidos:
            aviso.configure(text="No se pudo calcular: " + fallidos[k], foreground=V.ROJO)
        else:
            t = "Los ya calculados no se repiten." if otra_vez else "La imagen no cambia."
            if lista != guia(tipo_id(), graxpert):
                t = "Lista con tus cambios: se recuerdan para este tipo. " + t
            aviso.configure(text=t, foreground=V.GRIS)

    def rellenar(sel=0):
        tabla.delete(*tabla.get_children())
        for i in range(len(lista)):
            tabla.insert("", "end", iid=str(i))
            pintar_fila(i)
        if lista:
            sel = min(max(0, sel), len(lista) - 1)
            est["i"] = sel
            tabla.selection_set(str(sel))
            tabla.focus(str(sel))
            tabla.see(str(sel))
        montar_editor()
        resumen()

    def cambio():
        pintar_fila(est["i"])
        titulo_ed.configure(text=nombre(lista[est["i"]]))
        resumen()

    def marcar(i):
        lista[i]["usar"] = not lista[i]["usar"]
        pintar_fila(i)
        resumen()

    # --- editor de un valor
    def fila_valor(padre, r, v, k, d):
        ttk.Label(padre, text=d["texto"]).grid(row=r, column=0, sticky="w", padx=(8, 6), pady=(6, 0))
        if d["clase"] == "sino":
            b = tk.BooleanVar(root, v[k])

            def poner():
                v[k] = b.get()
                cambio()
            ttk.Checkbutton(padre, variable=b, command=poner).grid(row=r, column=1, columnspan=2, sticky="w", pady=(6, 0))
            padre.vivas.append(b)
        elif d["clase"] == "lista":
            nombres = dict(d["opciones"])
            c = ttk.Combobox(padre, values=list(nombres.values()), state="readonly", width=12)
            c.set(nombres[v[k]])

            def poner(_):
                v[k] = next(i for i, t in nombres.items() if t == c.get())
                c.selection_clear()
                cambio()
            c.bind("<<ComboboxSelected>>", poner)
            c.bind("<MouseWheel>", lambda e: "break")       # la rueda baja el panel, no cambia el valor
            c.grid(row=r, column=1, columnspan=2, sticky="w", pady=(6, 0))
        else:
            txt = tk.StringVar(root, _numero(v[k]))
            esc = ttk.Scale(padre, from_=d["min"], to=d["max"], value=v[k])
            esc.grid(row=r, column=1, sticky="ew", pady=(6, 0))
            caja = ttk.Entry(padre, textvariable=txt, width=8, justify="right")
            caja.grid(row=r, column=2, padx=(6, 8), pady=(6, 0))

            def deslizar(x):
                n = _valor(d, min(d["max"], max(d["min"], round(float(x) / d["paso"]) * d["paso"])))
                if n != v[k]:
                    v[k] = n
                    txt.set(_numero(n))
                    cambio()
            esc.configure(command=deslizar)

            def escribir(_=None):
                try:
                    n = _valor(d, txt.get())
                except ValueError as e:                     # se repone el valor que había y se dice por qué
                    txt.set(_numero(v[k]))
                    aviso.configure(text=str(e) + ".", foreground=V.ROJO)
                    return
                txt.set(_numero(n))

            def tecla(_):                                   # cada valor válido entra al escribirlo; al salir se avisa si no lo es
                try:
                    n = _valor(d, txt.get())
                except ValueError:
                    return
                if n != v[k]:
                    v[k] = n
                    esc.configure(command="")
                    esc.set(n)
                    esc.configure(command=deslizar)
                    cambio()
            caja.bind("<KeyRelease>", tecla)
            caja.bind("<Return>", escribir)
            caja.bind("<FocusOut>", escribir)
            padre.vivas.append(txt)
        t = ttk.Label(padre, text=d["ayuda"], foreground=V.GRIS, justify="left")
        t.grid(row=r + 1, column=0, columnspan=3, sticky="w", padx=8)
        textos_ed.append(t)

    def menu_metodos(boton, accion):
        m = tk.Menu(boton, tearoff=0, bg="#3a3a3a", fg=V.TEXTO, activebackground="#55708c", font=base)
        for k, d in METODOS.items():
            m.add_command(label=d["texto"], command=lambda k=k: accion(k))
        boton.configure(menu=m)

    def montar_editor():
        for w in ed.winfo_children():
            w.destroy()
        textos_ed.clear()
        lienzo.yview_moveto(0)
        if not lista:
            titulo_ed.configure(text="Añade un método o importa una lista." if tipo_id() else "Elige arriba el tipo de objeto y saldrán sus candidatos.")
            return
        c = lista[est["i"]]
        titulo_ed.configure(text=nombre(c))
        for j, (m, v) in enumerate(c["pasos"]):
            g = ttk.LabelFrame(ed, text=("Paso %d. " % (j + 1) if len(c["pasos"]) > 1 else "") + METODOS[m]["texto"])
            g.vivas = []
            g.pack(fill="x", pady=(0, 8), padx=(0, 6))
            g.columnconfigure(1, weight=1)
            t = ttk.Label(g, text=METODOS[m]["ayuda"], foreground=V.GRIS, justify="left")
            t.grid(row=0, column=0, columnspan=3, sticky="w", padx=8, pady=(2, 0))
            textos_ed.append(t)
            for q, (k, d) in enumerate(METODOS[m]["valores"].items()):
                fila_valor(g, 1 + 2 * q, v, k, d)
            pb = ttk.Frame(g)
            pb.grid(row=99, column=0, columnspan=3, sticky="e", padx=8, pady=6)
            ttk.Button(pb, text="Valores normales", command=lambda j=j, m=m: poner_paso(j, paso(m))).pack(side="left")
            if len(c["pasos"]) > 1:
                ttk.Button(pb, text="Quitar este paso", command=lambda j=j: poner_paso(j, None)).pack(side="left", padx=(6, 0))
        b = ttk.Menubutton(ed, text="Añadir otro paso después")
        menu_metodos(b, lambda k: poner_paso(len(c["pasos"]), paso(k)))
        b.pack(anchor="w", pady=(0, 8))
        root.update_idletasks()
        for t in textos_ed:
            t.configure(wraplength=max(150, lienzo.winfo_width() - 40))
        for w in _todos(ed):
            for ev, n in (("<MouseWheel>", 0), ("<Button-4>", -1), ("<Button-5>", 1)):
                if not isinstance(w, ttk.Combobox) or n:
                    w.bind(ev, lambda e, n=n: lienzo.yview_scroll(n or (-1 if e.delta > 0 else 1), "units"), add="+")

    def poner_paso(j, p):
        ps = lista[est["i"]]["pasos"]
        if p is None:
            del ps[j]
        else:
            ps[j:j + 1] = [p]
        montar_editor()
        cambio()

    # --- botones de la lista
    def anadir(k):
        lista.append(candidato(paso(k)))
        rellenar(len(lista) - 1)

    def duplicar():
        if lista:
            c = copy.deepcopy(lista[est["i"]])
            c["usar"] = True
            lista.insert(est["i"] + 1, c)
            rellenar(est["i"] + 1)
            aviso.configure(text="Copia hecha: cambia algún valor. Dos iguales se lanzan una sola vez.", foreground=V.GRIS)

    def quitar():
        if lista:
            del lista[est["i"]]
            rellenar(est["i"])

    def todos(v):
        for i, c in enumerate(lista):
            c["usar"] = v
            pintar_fila(i)
        resumen()

    def normal():
        lista[:] = guia(tipo_id(), graxpert)
        rellenar()

    TIPO_ARCHIVO = [("Candidatos de gradiente", "*.json")]

    def exportar(cuales):
        if not cuales:
            aviso.configure(text="No hay candidatos que exportar.", foreground=V.ROJO)
            return
        propuesto = nombre(cuales[0]) if len(cuales) == 1 else "gradiente " + (tipo_id() or "lista")
        propuesto = re.sub(r"[^\w\-]+", "_", propuesto).strip("_")
        ruta = filedialog.asksaveasfilename(parent=root, title="Exportar", defaultextension=".json",
                                            initialfile=propuesto + ".json", filetypes=TIPO_ARCHIVO)
        if ruta:
            try:
                with open(ruta, "w", encoding="utf-8") as f:
                    f.write(a_texto(cuales, tipo_id()))
                aviso.configure(text="Exportado: %d." % len(cuales), foreground=V.VERDE)
            except OSError as e:
                aviso.configure(text="No se pudo exportar: %s" % e, foreground=V.ROJO)

    def importar(sustituir):
        rutas = filedialog.askopenfilenames(parent=root, title="Importar", filetypes=TIPO_ARCHIVO)
        nuevos, t = [], ""
        for ruta in rutas or ():
            try:
                with open(ruta, encoding="utf-8") as f:
                    n, t1 = de_texto(f.read())
            except (OSError, ValueError) as e:
                messagebox.showwarning("Importar", "No se pudo importar %s: %s." % (ruta, e), parent=root)
                return
            nuevos, t = nuevos + n, t or t1
        if not nuevos:
            return
        if not tipo_id() and t in tipos:                    # el archivo dice para qué tipo se hizo
            v_tipo.set(tipos[t])
            if not sustituir:
                lista[:] = lista_de(t)
        antes = [] if sustituir else list(lista)
        ya = {clave(c) for c in antes}
        distintos = [c for c in {clave(c): c for c in nuevos}.values() if clave(c) not in ya]
        lista[:] = antes + distintos
        ultimo["tipo"] = tipo_id()
        rellenar(len(antes))
        rep = len(nuevos) - len(distintos)
        aviso.configure(foreground=V.VERDE, text="Importados: %d.%s" % (
            len(distintos), " Ya estaban: %d." % rep if rep else ""))

    b_mas = ttk.Menubutton(bot, text="Añadir método")
    menu_metodos(b_mas, anadir)
    b_mas.pack(side="left")
    for t, f in (("Duplicar", duplicar), ("Quitar", quitar), ("Marcar todo", lambda: todos(True)),
                 ("Ninguno", lambda: todos(False))):
        ttk.Button(bot, text=t, command=f).pack(side="left", padx=(6, 0))
    ttk.Button(bot2, text="Lista propuesta para el tipo", command=normal).pack(side="left")
    for t, ops in (("Importar", (("Añadir a la lista...", lambda: importar(False)),
                                 ("Sustituir la lista...", lambda: importar(True)))),
                   ("Exportar", (("El candidato seleccionado...", lambda: exportar(lista[est["i"]:est["i"] + 1])),
                                 ("Los marcados...", lambda: exportar([c for c in lista if c["usar"]])),
                                 ("Toda la lista...", lambda: exportar(lista))))):
        b = ttk.Menubutton(bot2, text=t)
        m = tk.Menu(b, tearoff=0, bg="#3a3a3a", fg=V.TEXTO, activebackground="#55708c", font=base)
        for t2, f in ops:
            m.add_command(label=t2, command=f)
        b.configure(menu=m)
        b.pack(side="left", padx=(6, 0))

    # --- sucesos: cada tipo tiene su lista
    ultimo = {"tipo": tipo}

    def lista_de(t):
        return copy.deepcopy(listas[t]) if t in listas else guia(t, graxpert)

    def recordar():
        t = ultimo["tipo"]
        if t and lista and lista != guia(t, graxpert):
            listas[t] = copy.deepcopy(lista)
        elif t:                                             # la propuesta no se guarda: así llega la de una versión nueva
            listas.pop(t, None)

    def tipo_cambiado(_=None):
        c_tipo.selection_clear()
        t = tipo_id()
        if t == ultimo["tipo"]:
            return
        recordar()
        if ultimo["tipo"] or not lista:                     # una lista importada antes de elegir el tipo se queda
            lista[:] = lista_de(t)
        ultimo["tipo"] = t
        rellenar()
    c_tipo.bind("<<ComboboxSelected>>", tipo_cambiado)

    def elegir(_):
        s = tabla.selection()
        if s and int(s[0]) != est["i"]:
            est["i"] = int(s[0])
            montar_editor()
            resumen()
    tabla.bind("<<TreeviewSelect>>", elegir)

    def clic(e):
        if tabla.identify_region(e.x, e.y) in ("tree", "cell") and tabla.identify_column(e.x) == "#0":
            i = tabla.identify_row(e.y)
            if i:
                marcar(int(i))
    tabla.bind("<Button-1>", clic, add="+")
    tabla.bind("<space>", lambda e: lista and marcar(est["i"]))
    tabla.bind("<Delete>", lambda e: quitar())

    def lanzar():
        if b_lanzar.instate(["disabled"]):
            return
        salida["r"] = (lista, tipo_id())
        root.quit()
    b_lanzar.configure(command=lanzar)
    root.protocol("WM_DELETE_WINDOW", root.quit)
    root.bind("<Escape>", lambda e: root.quit())

    rellenar(next((i for i, c in enumerate(lista) if clave(c) == elegido), 0))
    V.mostrar(root, 0.8, 0.85)
    root.mainloop()
    recordar()
    return salida["r"]


def _todos(w):
    yield w
    for h in w.winfo_children():
        yield from _todos(h)
