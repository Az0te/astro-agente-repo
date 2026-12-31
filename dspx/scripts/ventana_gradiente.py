"""Ventana final de gradiente_candidatos.py: previas de cada candidato, fondo que quita, medidas y por qué se recomienda.

Ni cambia la imagen ni guarda nada: devuelve qué candidatos hay que abrir y si se quiere volver a la configuración. Usa tkinter y numpy (el Python de DSPX no trae Pillow). Si tkinter no se
puede abrir, lamina() monta las mismas previas en una sola imagen para que DSPX la abra."""
import math

import numpy as np

import halo
import medidas

LADO = 1100                       # lado mayor de las previas guardadas, en píxeles
VERDE, AZUL, ROJO, GRIS = "#7bd88f", "#7ab8ff", "#ff8f8f", "#c8c8c8"


# ---------------------------------------------------------------- previas

def reducir(p):
    """Imagen reducida por medias de bloque: baja el ruido y deja ver el gradiente. Lineal, float32."""
    k = max(1, math.ceil(max(p.shape[1:]) / LADO))
    h, w = p.shape[1] // k * k, p.shape[2] // k * k
    return np.stack([c[:h, :w].reshape(h // k, k, w // k, k).mean(axis=(1, 3)) for c in p]).astype(np.float32)


def _mediana(x):
    return float(np.median(x[::2, ::2]))


def _mad(x):
    x = x[::2, ::2]
    return 1.4826 * float(np.median(np.abs(x - np.median(x))))


class Previas:
    """Previas de todos los candidatos con el MISMO estirado, para que un gradiente se vea igual de fuerte en todas.

    Cada canal se lleva a la misma mediana (los métodos dejan el pedestal a alturas distintas) y se estira con la dispersión
    mediana de los candidatos. El fondo quitado es original − corregida sin su mediana: gris = no quita nada."""

    def __init__(self, mini):
        self.mini = mini
        self.orig = mini["sin tocar"]
        self.n = self.orig.shape[0]
        self.med = {k: [_mediana(c) for c in a] for k, a in mini.items()}
        self.sig = [max(1e-9, float(np.median([_mad(a[c]) for a in mini.values()]))) for c in range(self.n)]
        quitado = [self._modelo(k) for k in mini if k != "sin tocar"]
        # La misma escala para todos: percentil (alguno copia estrellas) y mediana, para que uno muy malo no apague al resto.
        self.amp = max(1e-9, float(np.median([np.percentile(np.abs(m[:, ::3, ::3]), 99) for m in quitado]))) if quitado else 1e-9
        self.memoria = {}

    def _modelo(self, k):
        d = self.orig - self.mini[k]
        return d - np.array([_mediana(c) for c in d], np.float32)[:, None, None]

    def ver(self, k, que="corregida", fuerte=False):
        """RGB de 8 bits (alto, ancho, 3). La original no quita nada: con «quitado» se enseña tal cual, para comparar."""
        if k == "sin tocar":
            que = "corregida"
        clave = (k, que, fuerte)
        if clave not in self.memoria:
            if que == "quitado":
                y = 0.5 + self._modelo(k) / (self.amp * (1.0 if fuerte else 2.0))
            else:
                y = np.empty_like(self.orig)
                sombras, alto, fondo = (2.0, 12.0, 0.40) if fuerte else (2.8, 60.0, 0.25)
                for c in range(self.n):
                    x = (self.mini[k][c] - self.med[k][c]) / self.sig[c]       # en σ sobre la mediana
                    x = np.clip((x + sombras) / (alto + sombras), 0, 1)
                    m0 = sombras / (alto + sombras)
                    y[c] = medidas.mtf(float(medidas.mtf(fondo, np.float64(m0))), x)
            a = (np.clip(y, 0, 1) * 255 + 0.5).astype(np.uint8)
            self.memoria[clave] = np.ascontiguousarray(np.moveaxis(np.broadcast_to(a, (3,) + a.shape[1:]), 0, -1))
        return self.memoria[clave]


def encajar(a, ancho, alto):
    """Reduce o amplía (vecino más próximo sobre una media previa) hasta caber en ancho × alto."""
    h, w = a.shape[:2]
    f = min(ancho / w, alto / h)
    k = int(1 / f) if f < 1 else 1
    if k > 1:
        a = a[:h // k * k, :w // k * k].reshape(h // k, k, w // k, k, 3).mean(axis=(1, 3)).astype(np.uint8)
    nh, nw = max(1, round(h * f)), max(1, round(w * f))
    return a[(np.arange(nh) + 0.5).astype(int) * a.shape[0] // nh][:, (np.arange(nw) + 0.5).astype(int) * a.shape[1] // nw]


# ---------------------------------------------------------------- rojo de la nebulosa

ROJO_MAX = 40.0                   # % del rojo de la nebulosa que se tolera perder. Con IC 1396 (31 dic 2026) la crominancia
#                                   completa quita más de la mitad y al 50 %, cerca de un tercio


def rojo_quitado(mini, referencia):
    """% del exceso de rojo (R−G) de las zonas más rojas del campo que quita cada candidato, frente a la referencia, un
    polinomio de grado 2 que no puede seguir la nebulosa. «Objeto quitado» mide luz y no ve esto: la crominancia apenas toca
    la luminancia. Negativo: deja más rojo que la referencia. {} si no hay zonas rojas que medir."""
    k = max(1, max(mini[referencia].shape[1:]) // 200)

    def exceso(a):
        m = [halo._binar_mediana(c, k) for c in a[:2]]            # la mediana quita las estrellas
        d = halo._suave(m[0] - m[1], 2)
        return d - np.median(d)

    e0 = exceso(mini[referencia])
    zona = e0 > np.percentile(e0, 85)
    fuerza = float(e0[zona].mean())
    if fuerza < 0.01 * float(np.median(mini[referencia][1])):      # menos del 1 % del fondo: no hay nebulosa roja que perder
        return {}
    return {n: round(100.0 * (1.0 - float(exceso(a)[zona].mean()) / fuerza), 1) for n, a in mini.items() if n != "sin tocar"}


# ---------------------------------------------------------------- razones

def num(v, dec=1, sufijo=""):
    # + 0.0: que un −0,04 redondeado no salga como «-0,0»
    return "–" if v is None else (("%." + str(dec) + "f") % (round(v, dec) + 0.0)).replace(".", ",") + sufijo


def _pct(v):
    return None if v is None else 100.0 * v


def estado(nombre, rec):
    if nombre == rec.get("recomendado"):
        return "Recomendado"
    if nombre == rec.get("alternativa"):
        return "Alternativa"
    return "Original" if nombre == "sin tocar" else ""


def fallos(m, tope):
    """Límites de la guía que no cumple un candidato."""
    r = list(m.get("no_cumple") or [])
    q, c = m.get("objeto_quitado_pct"), m.get("copia_objeto")
    if q is None:
        r.append("no se pudo medir cuánto objeto se lleva")
    elif abs(q) > tope:
        r.append("cambia el objeto un %s (límite %s)" % (num(abs(q), 1, " %"), num(tope, 0, " %")))
    if (m.get("rojo_quitado_pct") or 0) > ROJO_MAX:
        r.append("quita el %s del rojo de la nebulosa (límite %s)" % (num(m["rojo_quitado_pct"], 0, " %"),
                                                                     num(ROJO_MAX, 0, " %")))
    if abs(c or 0) >= 0.3:
        r.append("el fondo que quita se parece al objeto (correlación %s, límite 0,30)" % num(abs(c), 2))
    return r


def razones(nombre, resultados, rec, tope):
    """Líneas que explican por qué un candidato gana, es alternativa o se queda atrás."""
    M = {x["id"]: x["metricas"] for x in resultados}
    m, g = M[nombre], M.get(rec.get("recomendado"))
    if nombre == "sin tocar":
        return ["La imagen de partida, sin corregir. Sirve para comparar."]
    mal = fallos(m, tope)
    if nombre == rec.get("recomendado"):
        n = sum(1 for k, x in M.items() if k != "sin tocar" and not fallos(x, tope))
        r = [] if mal else ["Es el único que cumple los límites." if n == 1 else
                            "De los %d que cumplen los límites, es el que mejor resultado da con la regla: poco gradiente y cielo "
                            "parejo, sin llevarse objeto ni dejar un borde marcado." % n]
        if m.get("irregularidad_cielo") is not None:
            r.append("Cielo desigual: %s." % num(_pct(m["irregularidad_cielo"]), 0, " %"))
        r.append(rec["motivo"].split(": ", 1)[-1].replace("-0.0 %", "0.0 %"))
        r[-1] = r[-1][:1].upper() + r[-1][1:]
        if mal:
            r.append("Ojo: ningún candidato cumple todos los límites y éste es el menos malo. " + "; ".join(mal) + ".")
        return r
    r = []
    if nombre == rec.get("alternativa"):
        r.append("Alternativa: " + rec["por_que_alternativa"] + ".")
    r.append("No cumple: " + "; ".join(mal) + "." if mal else "Cumple los límites.")
    if g:
        partes = []
        for clave, texto, f, dec, suf, margen in (
                ("gradiente_restante", "gradiente que queda", 100.0, 0, " %", 0.5),
                ("irregularidad_cielo", "cielo desigual", 100.0, 0, " %", 0.5),
                ("objeto_quitado_pct", "objeto quitado", 1.0, 1, " %", 0.05),
                ("rojo_quitado_pct", "rojo de la nebulosa quitado", 1.0, 0, " %", 3.0),
                ("manchas_peor_pct", "peor mancha de color", 1.0, 1, " %", 0.05),
                ("peor_borde_sigma", "peor borde", 1.0, 1, " σ", 0.05)):
            a, b = m.get(clave), g.get(clave)
            if a is None or b is None:
                continue
            # Rojo negativo = lo conserva: no es peor que cero.
            a, b = (max(0.0, a), max(0.0, b)) if clave == "rojo_quitado_pct" else (abs(a * f), abs(b * f))
            peor = "igual" if abs(a - b) < margen else "peor" if a > b else "mejor"
            partes.append("%s %s frente a %s (%s)" % (texto, num(a, dec, suf), num(b, dec, suf), peor))
        r.append("Comparado con el recomendado: " + "; ".join(partes) + ".")
    return r


def ordenar(resultados, rec, tope):
    """Original, recomendado, alternativa, los que cumplen y los que no; dentro, el que menos gradiente deja primero."""
    def clave(x):
        n, m = x["id"], x["metricas"]
        g = m.get("gradiente_restante")
        grupo = {"Original": 0, "Recomendado": 1, "Alternativa": 2}.get(estado(n, rec), 4 if fallos(m, tope) else 3)
        return grupo, 9e9 if g is None else g
    return sorted(resultados, key=clave)


def etiqueta(nombre, m, rec, tope):
    return estado(nombre, rec) or ("No cumple" if fallos(m, tope) else "Cumple")


COLOR = {"Recomendado": VERDE, "Alternativa": AZUL, "No cumple": ROJO}
COLUMNAS = (("estado", "Resultado", 12), ("abrir", "Abrir", 8), ("grad", "Gradiente que queda", 19), ("irreg", "Cielo desigual", 14), ("obj", "Objeto quitado", 14),
            ("rojo", "Rojo quitado", 13), ("copia", "Parecido al objeto", 18), ("mancha", "Peor mancha de color", 20), ("borde", "Peor borde", 11),
            ("neg", "Negativos", 10), ("seg", "Tiempo", 8))
CORTOS = {"grad": "Gradiente", "irreg": "Desigual", "obj": "Objeto", "rojo": "Rojo", "copia": "Parecido", "mancha": "Mancha", "borde": "Borde", "neg": "Neg."}
AYUDA = ("Cuanto más cerca de cero, mejor. En un campo de nebulosa, la mancha de color puede ser nebulosa. Gradiente que queda: inclinación del fondo; 100 % es la de la original. Cielo desigual: diferencias entre zonas del cielo, también frente a la original; cuenta el peor de los dos. "
         "Objeto quitado: luz del objeto que se va con el fondo. Rojo quitado: color de la nebulosa que se va (sólo en nebulosas; negativo, lo conserva). Peor borde: diferencia con el centro, en σ del ruido; "
         "desde 1 σ se ve como una banda al estirar.")


def fila(nombre, m, rec, tope):
    return (etiqueta(nombre, m, rec, tope), "", num(_pct(m.get("gradiente_restante")), 0, " %"),
            num(_pct(m.get("irregularidad_cielo")), 0, " %"),
            num(m.get("objeto_quitado_pct"), 1, " %"), num(m.get("rojo_quitado_pct"), 0, " %"), num(m.get("copia_objeto"), 2),
            num(m.get("manchas_peor_pct"), 1, " %"), num(m.get("peor_borde_sigma"), 1, " σ"),
            num(m.get("negativos_pct"), 2, " %"), num(m.get("segundos"), 0, " s"))


# ---------------------------------------------------------------- ventana

FONDO, TEXTO = "#2b2b2b", "#e6e6e6"


def estilo(root, titulo):
    """Título, colores y letra comunes a las ventanas del gradiente. Devuelve la letra normal."""
    from tkinter import ttk
    from tkinter import font as tkfont
    root.title(titulo)
    root.configure(bg=FONDO)
    st = ttk.Style(root)
    st.theme_use("clam")
    base = tkfont.nametofont("TkDefaultFont", root=root)
    base.configure(size=10)
    st.configure(".", background=FONDO, foreground=TEXTO, font=base)
    st.configure("TButton", background="#444444", padding=5)
    st.map("TButton", background=[("active", "#5a5a5a")], foreground=[("disabled", "#8a8a8a")])
    st.configure("Fuerte.TButton", background="#2f6b45", padding=(16, 5))
    st.map("Fuerte.TButton", background=[("disabled", "#3a3a3a"), ("active", "#3b8556")])
    st.configure("TMenubutton", background="#444444", padding=5, arrowcolor=TEXTO)
    st.map("TMenubutton", background=[("active", "#5a5a5a")])
    for w in ("TRadiobutton", "TCheckbutton"):
        st.map(w, background=[("active", "#3a3a3a")])
    st.configure("Treeview", background="#232323", fieldbackground="#232323", foreground=TEXTO,
                 rowheight=int(base.metrics("linespace") * 1.45))
    st.map("Treeview", background=[("selected", "#3d5a78")])
    st.configure("Treeview.Heading", background="#3a3a3a", foreground=TEXTO)
    st.map("Treeview.Heading", background=[("active", "#3a3a3a")])
    st.configure("TNotebook", background=FONDO)
    st.configure("TNotebook.Tab", background="#3a3a3a", foreground=TEXTO, padding=(14, 5))
    st.map("TNotebook.Tab", background=[("selected", "#55708c")])
    st.configure("TLabelframe", background=FONDO, bordercolor="#555555")
    st.configure("TLabelframe.Label", background=FONDO, foreground=AZUL)
    st.configure("TScale", background="#5a5a5a", troughcolor="#1e1e1e")
    st.configure("TEntry", fieldbackground="#3a3a3a", foreground=TEXTO, insertcolor=TEXTO)
    st.configure("TCombobox", fieldbackground="#3a3a3a", background="#444444", foreground=TEXTO, arrowcolor=TEXTO)
    st.map("TCombobox", fieldbackground=[("readonly", "#3a3a3a")], foreground=[("readonly", TEXTO)])
    return base


def nitida():
    """Ventana nítida en pantallas con escala de Windows. Hay que llamarla antes de abrir la primera."""
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (ImportError, AttributeError, OSError):
        pass


def mostrar(root, ancho, alto):
    """Coloca la ventana (partes de la pantalla) y la enseña delante de DSPX; luego es una ventana normal."""
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    w, h = int(sw * ancho), int(sh * alto)
    root.geometry("%dx%d+%d+%d" % (w, h, (sw - w) // 2, max(0, (sh - h) // 3)))
    root.minsize(min(900, w), min(600, h))
    root.deiconify()
    root.lift()
    root.attributes("-topmost", True)
    root.after(600, lambda: root.attributes("-topmost", False))


def cerrar(root):
    """Cierra la ventana, también si se quedó a medias o ya no está, y sin tareas suyas pendientes."""
    import tkinter
    try:
        for t in root.tk.splitlist(root.tk.call("after", "info")):
            root.after_cancel(t)
        root.destroy()
    except tkinter.TclError:
        pass


def abrir(titulo, mini, resultados, rec, tope, nota="", marcados=(), archivo=False, configurar=False):
    """Abre la ventana y espera. Devuelve {"accion": "abrir", "cerrar" o "configurar", "abrir": los marcados o, si no hay, el
    seleccionado, "marcados", "archivo": guardar también el XISF, "elegido": el seleccionado}. Lanza ImportError o tkinter.TclError si no se puede abrir."""
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    try:
        return _montar(root, tk, ttk, titulo, mini, resultados, rec, tope, nota, marcados, archivo, configurar)
    finally:
        cerrar(root)


def _montar(root, tk, ttk, titulo, mini, resultados, rec, tope, nota, marcados, archivo, configurar):
    root.withdraw()
    base = estilo(root, "Candidatos de gradiente - " + titulo)
    negrita = base.copy()
    negrita.configure(weight="bold", size=12)

    prev = Previas(mini)
    orden = ordenar(resultados, rec, tope)
    nombres = [x["id"] for x in orden]
    M = {x["id"]: x["metricas"] for x in orden}
    sel = tk.StringVar(root, rec.get("recomendado") or nombres[0])
    izq = tk.StringVar(root, "sin tocar")
    que, fuerte = tk.StringVar(root, "corregida"), tk.BooleanVar(root, False)

    def foto(a):
        h, w = a.shape[:2]
        return tk.PhotoImage(master=root, format="PPM", data=b"P6 %d %d 255\n" % (w, h) + a.tobytes())

    # pie primero, para que nunca quede fuera de una pantalla baja
    pie = ttk.Frame(root)
    pie.pack(side="bottom", fill="x", padx=12, pady=(4, 10))
    salida = {"accion": "cerrar"}
    marcas = {n for n in marcados if n in nombres}
    v_archivo = tk.BooleanVar(root, archivo)

    def acabar(accion):
        salida["accion"] = accion
        root.quit()

    def cerrar_sin_mas():
        acabar("cerrar")
    ttk.Button(pie, text="Cerrar sin abrir", command=cerrar_sin_mas).pack(side="right")
    b_abrir = ttk.Button(pie, style="Fuerte.TButton", command=lambda: acabar("abrir"))
    b_abrir.pack(side="right", padx=8)
    if configurar:
        ttk.Button(pie, text="Cambiar métodos y valores", command=lambda: acabar("configurar")).pack(side="right")
    ttk.Checkbutton(pie, text="Guardar también en XISF", variable=v_archivo).pack(side="right", padx=(8, 12))
    v_marca = tk.BooleanVar(root, False)
    b_marca = ttk.Checkbutton(pie, text="Marcar para abrir varios", variable=v_marca)
    b_marca.pack(side="right", padx=(8, 0))
    ttk.Label(pie, text=nota, foreground=GRIS).pack(side="left")

    cab = ttk.Label(root, font=negrita, foreground=VERDE,
                    text=("Recomendado: " + rec["recomendado"]) if rec.get("recomendado") else "Sin recomendación")
    cab.pack(anchor="w", padx=12, pady=(10, 0))
    crit = ttk.Label(root, text="Regla aplicada: " + rec["criterio"] + ".", foreground=GRIS, justify="left")
    crit.pack(anchor="w", padx=12)

    barra = ttk.Frame(root)
    barra.pack(fill="x", padx=12, pady=(8, 4))
    ttk.Label(barra, text="Ver:").pack(side="left")
    ttk.Radiobutton(barra, text="Imagen corregida", variable=que, value="corregida").pack(side="left", padx=6)
    ttk.Radiobutton(barra, text="Gradiente eliminado", variable=que, value="quitado").pack(side="left", padx=6)
    ttk.Checkbutton(barra, text="Contraste fuerte", variable=fuerte).pack(side="left", padx=18)

    abajo = ttk.Frame(root)
    abajo.pack(side="bottom", fill="x", padx=12)
    pest = ttk.Notebook(root)
    pest.pack(fill="both", expand=True, padx=12)

    # --- comparar dos
    dos = ttk.Frame(pest)
    pest.add(dos, text="Comparar dos")
    dos.rowconfigure(1, weight=1)
    lienzos = []
    for i, var in enumerate((izq, sel)):
        dos.columnconfigure(i, weight=1, uniform="v")
        c = ttk.Combobox(dos, textvariable=var, values=nombres, state="readonly")
        c.grid(row=0, column=i, sticky="ew", padx=4, pady=6)
        var.trace_add("write", lambda *_, c=c: c.after_idle(c.selection_clear))    # sin restos de texto marcado
        lz = tk.Canvas(dos, bg="#181818", highlightthickness=0, width=200, height=120)
        lz.grid(row=1, column=i, sticky="nsew", padx=4, pady=(0, 6))
        lienzos.append((lz, var))

    # --- todas
    todas = ttk.Frame(pest)
    pest.add(todas, text="Todas las previas")
    rueda = tk.Canvas(todas, bg=FONDO, highlightthickness=0, width=200, height=120)
    desl = ttk.Scrollbar(todas, orient="vertical", command=rueda.yview)
    rueda.configure(yscrollcommand=desl.set)
    desl.pack(side="right", fill="y")
    rueda.pack(side="left", fill="both", expand=True)

    # --- tabla y razones
    marco = ttk.Frame(abajo)
    marco.pack(fill="x", pady=(6, 0))
    tabla = ttk.Treeview(marco, columns=[c[0] for c in COLUMNAS], height=min(7 if root.winfo_screenheight() > 900 else 5, len(orden)), selectmode="browse")
    barra_t = ttk.Scrollbar(marco, orient="vertical", command=tabla.yview)
    tabla.configure(yscrollcommand=barra_t.set)
    barra_t.pack(side="right", fill="y")
    tabla.pack(side="left", fill="x", expand=True)
    letra = base.measure("0")
    tabla.heading("#0", text="Candidato", anchor="w")
    estrecha = root.winfo_screenwidth() < letra * 210
    tabla.column("#0", width=letra * (40 if estrecha else 46), stretch=True)
    for cid, tit, n in COLUMNAS:
        if estrecha:                                        # que quepan todas las columnas en un portátil
            tit, n = CORTOS.get(cid, tit), 14 if cid == "estado" else 8
        tabla.heading(cid, text=tit)
        textos = [tit] + ([*COLOR] if cid == "estado" else [])
        tabla.column(cid, width=max(letra * n, max(base.measure(t) for t in textos) + 3 * letra), anchor="center",
                     stretch=False)
    for t, col in COLOR.items():
        tabla.tag_configure(t, foreground=col)
    for x in orden:
        v = fila(x["id"], x["metricas"], rec, tope)
        tabla.insert("", "end", iid=x["id"], text=x["id"], values=v, tags=(v[0],))
    ayuda = ttk.Label(abajo, text=AYUDA, foreground=GRIS, justify="left")
    ayuda.pack(anchor="w", pady=(4, 0))
    porque = ttk.Label(abajo, justify="left")
    porque.pack(anchor="w", pady=(6, 2))

    vivas = {}                                              # tkinter no guarda las fotos: sin referencia se borran

    def pintar_dos():
        for i, (lz, var) in enumerate(lienzos):
            w, h = lz.winfo_width(), lz.winfo_height()
            if w < 20 or h < 20:
                continue
            vivas[i] = foto(encajar(prev.ver(var.get(), que.get(), fuerte.get()), w, h))
            lz.delete("all")
            lz.create_image(w // 2, h // 2, image=vivas[i])

    def pintar_todas():
        ancho = rueda.winfo_width()
        if ancho < 50:
            return
        cols = max(2, ancho // (letra * 48))
        paso = ancho // cols
        hh, ww = prev.orig.shape[1:]
        aw = paso - 16
        ah = max(1, round(aw * hh / ww))
        alto_txt = int(base.metrics("linespace") * 2.6)
        rueda.delete("all")
        vivas["todas"] = []
        for i, n in enumerate(nombres):
            x, y = (i % cols) * paso + 8, (i // cols) * (ah + alto_txt + 14) + 8
            f = foto(encajar(prev.ver(n, que.get(), fuerte.get()), aw, ah))
            vivas["todas"].append(f)
            et = etiqueta(n, M[n], rec, tope)
            col = COLOR.get(et, GRIS)
            tag = "c%d" % i
            rueda.create_image(x, y, image=f, anchor="nw", tags=tag)
            if n == sel.get() or et in ("Recomendado", "Alternativa"):
                rueda.create_rectangle(x - 2, y - 2, x + aw + 1, y + ah + 1, width=3 if n == sel.get() else 2,
                                       outline="#ffffff" if n == sel.get() else col, tags=tag)
            rueda.create_text(x, y + ah + 4, anchor="nw", fill=col, font=base, width=aw, tags=tag,
                              text="%s\n%s · queda %s · objeto %s%s" % (
                                  n, et, num(_pct(M[n].get("gradiente_restante")), 0, " %"),
                                  num(M[n].get("objeto_quitado_pct"), 1, " %"),
                                  "" if M[n].get("rojo_quitado_pct") is None
                                  else " · rojo " + num(M[n]["rojo_quitado_pct"], 0, " %")))
            rueda.tag_bind(tag, "<Button-1>", lambda e, n=n: sel.set(n))
            rueda.tag_bind(tag, "<Double-Button-1>", lambda e: pest.select(dos))
        filas = -(-len(nombres) // cols)
        rueda.configure(scrollregion=(0, 0, ancho, filas * (ah + alto_txt + 14) + 8))

    pend = {"id": None}

    def pintar(*_):
        if pend["id"]:
            root.after_cancel(pend["id"])
        pend["id"] = root.after(40, ahora)

    def ahora():
        pend["id"] = None
        pintar_dos() if pest.index("current") == 0 else pintar_todas()

    def pintar_marcas():
        n, original = sel.get(), sel.get() == "sin tocar"
        v_marca.set(n in marcas)
        b_marca.state(["disabled"] if original else ["!disabled"])
        b_abrir.configure(text="Abrir en DSPX los marcados (%d)" % len(marcas) if marcas else "Abrir en DSPX el seleccionado")
        b_abrir.state(["disabled"] if original and not marcas else ["!disabled"])
        for x in nombres:
            tabla.set(x, "abrir", "Sí" if x in marcas else "")

    def marcar():
        marcas.symmetric_difference_update({sel.get()})
        pintar_marcas()
    b_marca.configure(command=marcar)

    def elegido(*_):
        n = sel.get()
        pintar_marcas()
        porque.configure(text=n + "\n" + "\n".join(razones(n, resultados, rec, tope)),
                         foreground=COLOR.get(etiqueta(n, M[n], rec, tope), TEXTO))
        if tabla.selection() != (n,):
            tabla.selection_set(n)
        tabla.see(n)
        pintar()

    tabla.bind("<<TreeviewSelect>>", lambda e: tabla.selection() and tabla.selection()[0] != sel.get()
               and sel.set(tabla.selection()[0]))
    sel.trace_add("write", elegido)
    for v in (izq, que, fuerte):
        v.trace_add("write", pintar)
    pest.bind("<<NotebookTabChanged>>", pintar)
    for lz in (lienzos[0][0], lienzos[1][0], rueda):
        lz.bind("<Configure>", pintar)
    rueda.bind("<MouseWheel>", lambda e: rueda.yview_scroll(-1 if e.delta > 0 else 1, "units"))
    rueda.bind("<Button-4>", lambda e: rueda.yview_scroll(-1, "units"))
    rueda.bind("<Button-5>", lambda e: rueda.yview_scroll(1, "units"))

    def ajustar_textos(e):
        if e.widget is root:
            for t in (crit, ayuda, porque):
                t.configure(wraplength=max(300, e.width - 30))
    root.bind("<Configure>", ajustar_textos)
    root.bind("<Escape>", lambda e: cerrar_sin_mas())
    root.protocol("WM_DELETE_WINDOW", cerrar_sin_mas)

    elegido()
    mostrar(root, 0.9, 0.88)
    root.after(150, lambda: tabla.yview_moveto(0))
    root.mainloop()
    abrir_ = [n for n in nombres if n in marcas]
    return {**salida, "marcados": abrir_, "abrir": abrir_ or [sel.get()], "archivo": v_archivo.get(), "elegido": sel.get()}


# ---------------------------------------------------------------- sin ventana

def lamina(mini, resultados, rec, tope, texto=None):
    """Una sola imagen (3, alto, ancho) con, por candidato, la corregida y el gradiente eliminado. texto(cadena, tamaño)
    devuelve la máscara de letras (dspx.text)."""
    prev = Previas(mini)
    orden = ordenar(resultados, rec, tope)
    hh, ww = prev.orig.shape[1:]
    aw, cols = 520, 2
    ah, tit = max(1, round(aw * hh / ww)), 34
    filas = -(-len(orden) // cols)
    lam = np.full((3, filas * (ah + tit + 14) + 14, cols * (2 * aw + 30) + 14), 0.12, np.float32)
    for i, x in enumerate(orden):
        n, m = x["id"], x["metricas"]
        x0, y0 = 14 + (i % cols) * (2 * aw + 30), 14 + (i // cols) * (ah + tit + 14)
        for j, q in enumerate(("corregida", "quitado")):
            a = np.moveaxis(encajar(prev.ver(n, q), aw, ah), -1, 0).astype(np.float32) / 255
            lam[:, y0 + tit:y0 + tit + a.shape[1], x0 + j * (aw + 4):x0 + j * (aw + 4) + a.shape[2]] = a
        if texto is not None:
            et = etiqueta(n, m, rec, tope)
            t = texto("%s: %s, queda %s, objeto %s" % (et, n, num(_pct(m.get("gradiente_restante")), 0, " %"),
                                                       num(m.get("objeto_quitado_pct"), 1, " %")), 20)
            t = np.asarray(t)[:tit - 4, :2 * aw]
            col = COLOR.get(et, "#e6e6e6")
            for c in range(3):
                z = lam[c, y0 + 2:y0 + 2 + t.shape[0], x0:x0 + t.shape[1]]
                z += t * (int(col[1 + 2 * c:3 + 2 * c], 16) / 255 - z)
    return lam
