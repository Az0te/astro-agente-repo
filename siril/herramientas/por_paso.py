# Carga por paso para el chat local (Ollama / API): en cada momento sólo van la guía corta, las herramientas del paso
# activo más las de siempre, y la ficha del paso se lee con la herramienta local paso() (30 nov 2026).
# Con todo el anexo y las 78 herramientas el prompt de SASpro llegaba a ~40k tokens; por paso queda en ~11-20k.
# El mismo fichero está en sas/herramientas y siril/herramientas: si se cambia uno, copiar al otro.
import re
import unicodedata

MAX_FICHA = 12000
LARGO_PARAM = 120
# Grupos que no son una fila de la tabla del anexo: se piden con paso('cometa'), etc.
GRUPOS = {
    "cometa": {"herr": {"apilarCometa", "combinarCometaEstrellas", "transferirColorCometa", "larsonSekanina"},
               "fichas": ["anexos/D-flujos-por-tipo-objeto.md#cometas"], "ancla": "cometas", "fila": "Cometas: apilado por el núcleo y por las "
               "estrellas, combinación, color y realce de la cola (Larson-Sekanina)."},
}
ALIAS = {"apilado": "L4", "apilar": "L4", "subs": "L4", "inventario": "L2", "mascaras": "NL4", "mascara": "NL4",
         "cometas": "cometa", "comet": "cometa", "todo": "todas", "all": "todas",
         "lineal": "lineal", "faselineal": "lineal", "l": "lineal", "linear": "lineal",
         "nolineal": "no_lineal", "no_lineal": "no_lineal", "no-lineal": "no_lineal", "fasenolineal": "no_lineal",
         "nl": "no_lineal", "nonlinear": "no_lineal", "non-linear": "no_lineal"}
# Plan B (30 nov 2026): la fase entera (todas las herramientas de sus pasos + las de siempre; ~23k SAS, ~18-19k Siril).
# Va antes que 'todas' cuando el modelo llama a una herramienta que no tiene, o pide un paso que no existe.
FASES = ("lineal", "no_lineal")
# Herramientas de candidatos cuyo aplicarCandidato deja la imagen estirada: ahí la fase cambia sola a no_lineal.
ESTIRADO = {"estirarCandidatos", "combinarEstiradoCandidatos"}
EXTRA = {"L4": {"correccionCosmetica", "alinearPorEstrellas", "inventarioSubs"}, "L3": {"revisarCalibracion"}}
INTERNET = {"documentarObjeto", "simbad", "wikipedia", "leerWeb"}


def _sin_acentos(t):
    return "".join(c for c in unicodedata.normalize("NFD", str(t)) if unicodedata.category(c) != "Mn").lower().strip()


def _codigos(texto):
    """'L2–L4 Inventario' -> [L2, L3, L4]; 'L15 / NL6 Ruido' -> [L15, NL6]; 'L11 / L13' -> [L11, L13]."""
    out = []
    for m in re.finditer(r"\b(N?L)(\d+)(?:\s*[–-]\s*(N?L)?(\d+))?", texto):
        pre, a, pre2, b = m.group(1), int(m.group(2)), m.group(3), m.group(4)
        if b and (pre2 or pre) == pre:
            out += [f"{pre}{n}" for n in range(a, int(b) + 1)]
        else:
            out.append(f"{pre}{a}")
            if b:
                out.append(f"{pre2}{int(b)}")
    return out


def _codigo_de_ficha(rel):
    m = re.match(r"(lineal|no-lineal)/(\d+)-", rel or "")
    return (("NL" if m.group(1) == "no-lineal" else "L") + str(int(m.group(2)))) if m else None


def acortar(texto, n=LARGO_PARAM):
    """Descripción de parámetro de ~n caracteres: primera frase o corte por palabra. No pierde los valores: lo que va
    entre comillas y los «por defecto …» que se caen se añaden al final."""
    t = " ".join(str(texto).split())
    if len(t) <= n:
        return t
    m = re.match(r"(.{20,%d}?[.;])(\s|$)" % n, t)
    corto = m.group(1) if m else (t[:n].rsplit(" ", 1)[0].rstrip(",;:") + "…")
    defecto = []
    for m in re.finditer(r"[Pp]or defecto", t):
        d = re.match(r"[^;)]{0,60}?(?=\.\s|\.$|[;)]|$)", t[m.end():])
        d = "por defecto" + (d.group(0) if d else " " + t[m.end():].split(" ", 2)[1 if t[m.end():].startswith(" ") else 0])
        if d.strip() not in corto and d.strip() not in defecto:
            defecto.append(d.strip())
    extra = []
    for v in re.findall(r"'([^'\s]{1,40})'|\"([^\"\s]{1,40})\"|`([^`]{1,40})`", t):
        v = next(x for x in v if x)
        if v not in corto and v not in extra and not any(v in d for d in defecto):
            extra.append(v)
    if extra:
        corto += " Valores: " + ", ".join(extra) + "."
    if defecto:
        corto += " " + "; ".join(defecto).capitalize() + "."
    return corto


def params_cortos(esquema, n=LARGO_PARAM):
    """Copia del esquema con las descripciones acortadas (tipos, enum, required y parámetros, intactos)."""
    if isinstance(esquema, dict):
        out = {}
        for k, v in esquema.items():
            if k == "description" and isinstance(v, str):
                out[k] = acortar(v, n)
            elif k == "properties" and isinstance(v, dict):
                out[k] = {p: params_cortos(e, n) for p, e in v.items()}
            else:
                out[k] = params_cortos(v, n)
        return out
    if isinstance(esquema, list):
        return [params_cortos(x, n) for x in esquema]
    return esquema


class Pasos:
    """Tabla «Herramientas por paso» del anexo del programa + el campo 'paso' del manifiesto."""

    def __init__(self, guia, anexo, funcs, ocultas=()):
        self.guia, self.anexo = guia, anexo
        self.nombres = {f["nombre"] for f in funcs}
        self.ocultas = set(ocultas) | {f["nombre"] for f in funcs if f.get("oculta")}
        self.texto_anexo = (guia / anexo).read_text(encoding="utf-8")
        self.tabla = {}                                      # código -> {"filas": [...], "herr": set()}
        for m in re.finditer(r"^\| ((?:N?L)\d[^|]*?) \| (.*) \|\s*$", self.texto_anexo, re.M):
            herr = set(re.findall(r"`(\w+)", m.group(2))) & self.nombres
            for c in _codigos(m.group(1)):
                e = self.tabla.setdefault(c, {"filas": [], "herr": set()})
                e["filas"].append(f"| {m.group(1)} | {m.group(2)} |")
                e["herr"] |= herr
        for c, ns in EXTRA.items():                          # herramientas que la tabla no nombra
            self.tabla.setdefault(c, {"filas": [], "herr": set()})["herr"] |= ns & self.nombres
        for f in funcs:                                      # lo que el manifiesto pone en la ficha de un paso
            c = _codigo_de_ficha(f.get("paso"))
            if c:
                self.tabla.setdefault(c, {"filas": [], "herr": set()})["herr"].add(f["nombre"])
        m = re.search(r"\*\*Siempre disponibles:\*\*(.*)", self.texto_anexo)
        self.siempre = (set(re.findall(r"`(\w+)`", m.group(1))) if m else set()) & self.nombres
        self.siempre |= {"aplicarCandidato", "estado", "abrirImagen", "guardarImagen"} & self.nombres

    # --- qué herramientas van -------------------------------------------------------------------------------
    def normalizar(self, paso):
        p = _sin_acentos(paso).replace(" ", "")
        p = ALIAS.get(p, p)
        if p in ("todas", "cometa") + FASES:
            return p
        m = re.match(r"^(nl|l)(\d+)", p)
        if not m:
            raise ValueError(f"Paso desconocido: {paso}. Usa un código de la tabla «Herramientas por paso» "
                             "(L1…L17, NL1…NL11), 'cometa', la fase entera ('lineal' o 'no_lineal') o, como último "
                             "recurso, 'todas'.")
        return m.group(1).upper() + str(int(m.group(2)))

    def herramientas(self, activos, internet):
        if "todas" in activos:
            ns = set(self.nombres)
        else:
            ns = set(self.siempre)
            for p in activos:
                if p in FASES:
                    for c, e in self.tabla.items():
                        if self.fase_de(c) == p:
                            ns |= e["herr"]
                else:
                    ns |= GRUPOS[p]["herr"] if p in GRUPOS else self.tabla.get(p, {}).get("herr", set())
        if not internet:
            ns -= INTERNET
        else:
            ns |= INTERNET & self.nombres
        return (ns & self.nombres) - self.ocultas

    @staticmethod
    def fase_de(cod):
        if cod in FASES:
            return cod
        return "no_lineal" if str(cod).startswith("NL") else "lineal" if re.match(r"L\d", str(cod)) else None

    def fase_actual(self, activos):
        """La fase del último paso activo con fase (lineal si no hay ninguno)."""
        for a in reversed(activos):
            f = self.fase_de(a)
            if f:
                return f
        return "lineal"

    def activar(self, activos, cod):
        """Activa un paso (se quedan los dos últimos). Una fase sustituye a la otra fase."""
        quita = set(FASES) - {cod} if cod in FASES else set()
        return ([a for a in activos if a != cod and a not in quita] + [cod])[-2:]

    def al_faltar(self, activos, nombre):
        """El modelo llamó a una herramienta que no tenía a mano: se ejecuta y se carga su fase (o la actual); 'todas'
        sólo si tampoco está en la fase."""
        if "todas" in activos or nombre not in self.nombres:   # una que no existe no carga nada: fallará sola
            return activos
        fase = self.fase_de(self.paso_de(nombre)) or self.fase_actual(activos)
        if nombre in self.herramientas([fase], True):
            return self.activar(activos, fase)
        return self.activar(activos, "todas")

    def tras_aplicar(self, activos, ultimo_candidatos):
        """Primer estirado aceptado: la fase lineal pasa sola a no_lineal (y los pasos lineales dejan sitio a NL1)."""
        if ultimo_candidatos not in ESTIRADO:
            return activos
        if "lineal" in activos:
            return self.activar(activos, "no_lineal")
        if activos and all(self.fase_de(a) == "lineal" for a in activos):
            return self.activar([], "NL1")
        return activos

    def paso_de(self, nombre):
        """Primer paso cuya lista lleva esa herramienta (para cuando el modelo llama a una que no tenía a mano)."""
        for c, e in self.tabla.items():
            if nombre in e["herr"]:
                return c
        for g, e in GRUPOS.items():
            if nombre in e["herr"]:
                return g
        return None

    # --- lo que devuelve paso() -----------------------------------------------------------------------------
    def leer(self, paso):
        c = self.normalizar(paso)
        if c == "todas":
            return c, {"paso": "todas", "aviso": "Tienes todas las herramientas a mano (el prompt es más grande y va "
                       "más lento): vuelve a un paso concreto en cuanto sepas cuál."}
        if c in FASES:
            herr = sorted(self.herramientas([c], True) - self.siempre)
            return c, {"paso": c, "aviso": f"Tienes a mano las herramientas de toda la fase {c.replace('_', ' ')} (más "
                       "lenta que un paso): vuelve a un paso concreto en cuanto sepas cuál. La ficha de cada paso, con "
                       "paso(<código>).", "herramientas_de_la_fase": herr}
        if c in GRUPOS:
            g = GRUPOS[c]
            fichas, filas = list(g["fichas"]), [g["fila"]]
            # 27 dic 2026: y el apartado del anexo del programa con la misma ancla (K#cometas en SAS, I#cometas en Siril)
            if g.get("ancla") and f'<a id="{g["ancla"]}"></a>' in self.texto_anexo:
                fichas.append(f"{self.anexo}#{g['ancla']}")
        else:
            d = "no-lineal" if c.startswith("NL") else "lineal"
            n = int(re.sub(r"\D", "", c))
            fichas = sorted(str(p.relative_to(self.guia)).replace("\\", "/") for p in (self.guia / d).glob(f"{n:02d}-*.md"))
            filas = self.tabla.get(c, {}).get("filas", [])
        texto = ""
        for rel in fichas:
            texto += f"=== guia/{rel} ===\n{leer_ficha(self.guia, rel)}\n"
        if len(texto) > MAX_FICHA:
            texto = texto[:MAX_FICHA] + "…"
        herr = sorted(GRUPOS[c]["herr"] if c in GRUPOS else self.tabla.get(c, {}).get("herr", set()))
        return c, {"paso": c, "fila_del_anexo": "\n".join(filas) or "(este paso no tiene herramienta propia: la ficha, "
                   "con las de siempre)", "herramientas_del_paso": [h for h in herr if h not in self.ocultas],
                   "ficha": texto or "(sin ficha)"}

    # --- guía corta: SKILL.md entero + arranque del anexo + índice de apartados ----------------------------
    def apartados(self):
        return [m.group(1).strip() for m in re.finditer(r"^## (.+)$", self.texto_anexo, re.M)]

    def guia_corta(self, skill):
        t = self.texto_anexo
        heads = [m.start() for m in re.finditer(r"^## ", t, re.M)]
        if len(heads) >= 2:
            arranque = t[:heads[1]]
        else:
            arranque = t
        resto = self.apartados()[1:]
        indice = ("\n\nApartados de este anexo que NO van aquí (léelos con ficha(fichero='" + self.anexo +
                  "', seccion='<título>') sólo si el paso lo necesita): " + "; ".join(f"«{a}»" for a in resto) + ".") if resto else ""
        return f"=== guia/SKILL.md ===\n{skill.strip()}\n\n=== guia/{self.anexo} (arranque) ===\n{arranque.strip()}{indice}"


def leer_ficha(guia, rel):
    """El fichero entero o, con «fichero.md#ancla», sólo su bloque: desde <a id="ancla"> hasta la siguiente ancla, el
    siguiente apartado «## » o la siguiente raya «---»."""
    fichero, _, ancla = rel.partition("#")
    t = (guia / fichero).read_text(encoding="utf-8")
    marca = f'<a id="{ancla}"></a>'
    i = t.find(marca) if ancla else -1
    if i < 0:
        return t
    j = i + len(marca)
    h = re.compile(r'\s*#{2,6} [^\n]*\n').match(t, j)   # el título que va justo debajo del ancla es del bloque
    if h:
        j = h.end()
    m = re.compile(r'(?m)^(?:<a id="|## |---\s*$)').search(t, j)
    return t[i:m.start() if m else len(t)].rstrip() + "\n"


def seccion(texto, nombre):
    """Un apartado '## …' de un fichero Markdown, buscado sin mayúsculas ni acentos (vale un trozo del título)."""
    buscado = _sin_acentos(nombre)
    partes = re.split(r"(?m)^(?=## )", texto)
    for p in partes:
        tit = p.splitlines()[0] if p.startswith("## ") else ""
        if tit and buscado in _sin_acentos(tit):
            return p.strip()
    raise ValueError(f"No hay un apartado «{nombre}». Apartados: " +
                     "; ".join(p.splitlines()[0][3:] for p in partes if p.startswith("## ")))


PASO = {"nombre": "paso", "descripcion": "Activa un paso de la guía: devuelve su ficha y su fila del anexo, y desde tu "
        "siguiente respuesta tienes a mano sus herramientas (además de las de siempre). Llámalo al empezar cada paso o si "
        "te falta una herramienta. Si no sabes el paso: 'lineal' o 'no_lineal' (la fase entera); 'todas', sólo como "
        "último recurso.",
        "params": {"type": "object", "required": ["paso"], "properties": {"paso": {"type": "string", "description":
                   "Código de la tabla «Herramientas por paso» (L1…L17, NL1…NL11), 'cometa', 'lineal' / 'no_lineal' (la "
                   "fase entera) o 'todas' (la lista completa, último recurso)."}}}}
