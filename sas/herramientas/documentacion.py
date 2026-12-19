# SetiAstroPilot — documentación oficial de SASpro (las páginas HTML que trae la instalación) en texto.
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# SASpro 2.x trae su ayuda en setiastro/saspro/docs/<página>.html (88–89 páginas). Este módulo las busca en la
# instalación (sin red), las pasa a texto (títulos, listas y tablas) y relaciona cada comando del registro con su página.
# Lo usan ayudaProceso(explicar=true) y listarComandos. Solo biblioteca estándar: se puede importar fuera de SASpro.

import difflib
import html
import os
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

# Comandos cuyo id no coincide con el nombre de la página (id del registro → página sin .html).
ALIAS = {
    "background_neutralization": "background_neutral", "bn": "background_neutral",
    "graxpert_denoise": "graxpert", "graxpert_bge": "graxpert",
    "cosmic_clarity_sharpen": "cosmic_clarity", "cosmic_clarity_denoise": "cosmic_clarity",
    "satellite_removal": "cosmic_clarity_satellite", "cc_satellite": "cosmic_clarity_satellite",
    "starnet": "remove_stars", "darkstar": "remove_stars",
    "sfcc": "sfcc", "spcc": "sfcc",
    "image_combine": "image_combine", "pixelmath": "pixel_math",
    "rgb_combine": "rgb_combination", "rgb_extract": "rgb_combination",
    "extract_luminance": "luminance_recombine", "recombine_luminance": "luminance_recombine",
    "wavescale_hdr": "wavescale_hdr", "wavescale_dse": "wavescale_dark_enhance",
    "dse": "wavescale_dark_enhance", "freq_sep": "frequency_separation",
    "multiscale_decomposition": "multiscale_decomp", "mask": "mask_creation",
    "plate_solve": "plate_solver", "continuum_subtraction": "continuum_subtract",
    "curves_editor": "curves", "ghs_stretch": "ghs", "star_align": "star_alignment",
    "geom_crop": "crop", "rescale": "crop",
}

MAX_TEXTO = 6000


def carpeta_docs():
    """Carpeta de las páginas HTML de SASpro, o None. Orden: SETIASTROPILOT_DOCS, el paquete importado (dentro de SASpro),
    la instalación de Windows y los site-packages de este Python."""
    candidatas = []
    if os.environ.get("SETIASTROPILOT_DOCS"):
        candidatas.append(Path(os.environ["SETIASTROPILOT_DOCS"]))
    mod = sys.modules.get("setiastro.saspro")
    if mod is None:
        try:
            import setiastro.saspro as mod  # noqa: F811
        except Exception:
            mod = None
    if mod is not None and getattr(mod, "__file__", None):
        candidatas.append(Path(mod.__file__).resolve().parent / "docs")
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramW6432"), r"C:\Program Files"):
        if base:
            candidatas.append(Path(base) / "SetiAstroSuitePro" / "_internal" / "setiastro" / "saspro" / "docs")
    candidatas += [Path("/opt/SetiAstroSuitePro/_internal/setiastro/saspro/docs"),             # Linux (paquete descomprimido)
                   Path.home() / "SetiAstroSuitePro" / "_internal" / "setiastro" / "saspro" / "docs",
                   Path("/Applications/SetiAstroSuitePro.app/Contents/Resources/setiastro/saspro/docs"),
                   Path("/Applications/SetiAstroSuitePro.app/Contents/Frameworks/setiastro/saspro/docs")]
    for c in candidatas:
        try:
            if c.is_dir() and any(c.glob("*.html")):
                return c
        except OSError:
            continue
    return None


def paginas(carpeta=None):
    """{nombre de la página sin .html: ruta}."""
    c = Path(carpeta) if carpeta else carpeta_docs()
    if c is None:
        return {}
    return {p.stem: p for p in sorted(c.glob("*.html"))}


class _ATexto(HTMLParser):
    """HTML de la ayuda de SASpro a texto plano: h1–h3 como títulos, listas con «-», filas de tabla con «|»."""

    BLOQUE = {"p", "div", "br", "tr", "table", "ul", "ol", "pre", "section", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.partes = []
        self.saltar = 0
        self.titulo = ""
        self.en_titulo = False
        self.sub = ""
        self.en_sub = False
        self.celda = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "head"):
            self.saltar += 1
            return
        if tag in ("h1", "h2", "h3"):
            self.partes.append("\n\n" + {"h1": "# ", "h2": "## ", "h3": "### "}[tag])
            self.en_titulo = tag == "h1" and not self.titulo
        elif tag == "li":
            self.partes.append("\n- ")
        elif tag in ("td", "th"):
            self.partes.append(" | " if self.celda else "")
            self.celda += 1
        elif tag == "tr":
            self.celda = 0
            self.partes.append("\n")
        elif tag in self.BLOQUE:
            self.partes.append("\n")
        if tag == "p" and dict(attrs).get("class") == "sub" and not self.sub:
            self.en_sub = True

    def handle_endtag(self, tag):
        if tag in ("style", "script", "head"):
            self.saltar = max(0, self.saltar - 1)
            return
        if tag in ("h1", "h2", "h3"):
            self.partes.append("\n")
            self.en_titulo = False
        elif tag == "p":
            self.en_sub = False
            self.partes.append("\n")
        elif tag in self.BLOQUE:
            self.partes.append("\n")

    def handle_data(self, data):
        if self.saltar:
            return
        t = re.sub(r"\s+", " ", data)
        if self.en_titulo:
            self.titulo += t
        if self.en_sub:
            self.sub += t
        self.partes.append(t)

    def texto(self):
        t = "".join(self.partes)
        t = re.sub(r"[ \t]+\n", "\n", t)
        t = re.sub(r"\n[ \t]+", "\n", t)
        t = re.sub(r"\n{3,}", "\n\n", t)
        return html.unescape(t).strip()


def leer(pagina, max_car=MAX_TEXTO, carpeta=None):
    """Una página (nombre o ruta) en texto: {pagina, titulo, resumen, secciones, texto, recortado}."""
    p = Path(pagina)
    if not p.suffix:
        p = paginas(carpeta).get(str(pagina))
        if p is None:
            raise FileNotFoundError(f"No hay página «{pagina}» en la documentación de SASpro.")
    a = _ATexto()
    a.feed(p.read_text(encoding="utf-8", errors="replace"))
    t = a.texto()
    secciones = [l[3:].strip() for l in t.splitlines() if l.startswith("## ")]
    recortado = len(t) > max_car
    if recortado:
        corte = t.rfind("\n", 0, max_car)
        t = t[: corte if corte > max_car // 2 else max_car].rstrip() + "\n…"
    return {"pagina": p.stem, "titulo": a.titulo.strip(), "resumen": a.sub.strip(), "secciones": secciones,
            "texto": t, "recortado": recortado}


def _slug(s):
    s = re.sub(r"[^a-z0-9]+", "_", str(s or "").lower()).strip("_")
    return s


def pagina_de(cid, nombre=None, carpeta=None):
    """Nombre de la página de un comando (id del registro y, si hace falta, su nombre visible), o None."""
    ps = paginas(carpeta)
    if not ps:
        return None
    cid = _slug(cid)
    for c in (cid, ALIAS.get(cid), _slug(nombre)):
        if c and c in ps:
            return c
    # Sin coincidencia exacta: la más parecida por id o por nombre (umbral alto para no inventar).
    for c in (cid, _slug(nombre)):
        if c:
            m = difflib.get_close_matches(c, list(ps), n=1, cutoff=0.82)
            if m:
                return m[0]
    return None


def indice(carpeta=None):
    """[{pagina, titulo, resumen}] de todas las páginas (para el índice del anexo K)."""
    r = []
    for nombre, p in paginas(carpeta).items():
        try:
            d = leer(p, max_car=200)
            r.append({"pagina": nombre, "titulo": d["titulo"], "resumen": d["resumen"]})
        except Exception as e:                                       # una página rota no impide el resto
            r.append({"pagina": nombre, "titulo": "", "resumen": f"(no se pudo leer: {e})"})
    return r


if __name__ == "__main__":       # python documentacion.py [página]  → índice o una página, en UTF-8
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    if len(sys.argv) > 1:
        d = leer(sys.argv[1], max_car=int(os.environ.get("MAX", MAX_TEXTO)))
        print(d["texto"])
    else:
        print(f"Carpeta: {carpeta_docs()}")
        for x in indice():
            print(f"{x['pagina']}\t{x['titulo']}\t{x['resumen']}")
