"""Regenera el índice de tokens de guia/SKILL.md (lo que se lee siempre y cada ficha lineal y no lineal) y avisa de las
fichas que el chat de los programas cortaría.

Uso (desde la raíz del repo):  python pruebas/guia/indice_tokens.py          (reescribe el índice)
                                python pruebas/guia/indice_tokens.py --ver    (sólo enseña las cifras)

Cuenta con tiktoken (cl100k_base) si está instalado; si no, caracteres / 3,5. Las dos son aproximadas: el tokenizador
de cada modelo (Claude, Qwen…) da cifras algo distintas, pero sirven para repartir el contexto. Reescribe el bloque que
va desde «## Índice» hasta la línea «**Cómo en cada programa».

«Se lee siempre» = SKILL.md + el arranque del anexo del programa (I en Siril, K en SASpro, M en DSPX), cortado como lo corta
por_paso.guia_corta: hasta el segundo apartado «## ». Límite de ficha: MAX_FICHA de sas/herramientas/por_paso.py
(lo que devuelve paso(), con la cabecera «=== guia/… ===»); avisa por encima del 95 %. Sale con código 1 si alguna
ficha (o lo que carga paso('cometa'): el bloque de cometas del anexo D) pasa del límite.
"""
import importlib.util
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
GUIA = RAIZ / "guia"
SKILL = GUIA / "SKILL.md"
ANEXOS = {"Siril": "anexos/I-siril.md", "SASpro": "anexos/K-saspro.md", "DSPX": "anexos/M-dspx.md"}
# MAX_FICHA, GRUPOS y la lectura de fichas («fichero.md#ancla») se toman del propio por_paso.py, para no desfasarse.
_spec = importlib.util.spec_from_file_location("por_paso", RAIZ / "sas" / "herramientas" / "por_paso.py")
por_paso = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(por_paso)
MAX_FICHA = por_paso.MAX_FICHA
GRUPOS = {g: e["fichas"] for g, e in por_paso.GRUPOS.items()}

try:
    import tiktoken
    _enc = tiktoken.get_encoding("cl100k_base")
    CONTADOR = "tiktoken cl100k_base"

    def tokens(t):
        return len(_enc.encode(t))
except Exception:  # sin tiktoken o sin su tabla descargada
    CONTADOR = "caracteres / 3,5"

    def tokens(t):
        return round(len(t) / 3.5)


def redondear(n):
    return int(round(n / 10.0)) * 10


FICHAS = {
    "lineal": [
        ("1 Análisis del objeto", "01-analisis-del-objeto"), ("2 Inventario", "02-inventario"),
        ("3 Selección de subs", "03-blink-subframeselector"), ("4 Preprocesado", "04-preprocesado"),
        ("5 Alineado y recorte", "05-staralignment-crop"), ("6 HDR", "06-hdr-composition"),
        ("7 Extracción de canales", "07-extraccion-canales"), ("8 Astrometría", "08-plate-solve"),
        ("9 Gradiente", "09-correccion-gradiente"), ("10 Combinación RGB / NB, la inyección tras el 16", "10-combinacion-rgb-nb"),
        ("11 Deconvolución de corrección", "11-bxt-correct-only"), ("12 Calibración de color", "12-spcc"),
        ("13 Deconvolución completa", "13-bxt-completo"), ("14 Ruido suave", "14-noisex-suave"),
        ("15 Estrellas y ruido de la starless", "15-starx"), ("16 Sustracción de continuo", "16-linearfit-continuo"),
        ("17 Checkpoint", "17-checkpoint"),
    ],
    "no-lineal": [
        ("1 Estirado", "01-estirado"), ("2 LRGB / paleta", "02-lrgb-paleta"), ("3 Quitar verde", "03-scnr"),
        ("4 Máscaras", "04-mascaras"), ("5 Realces", "05-boost"), ("6 Ruido final", "06-noisex"),
        ("7 Nitidez", "07-nitidez"), ("8 Estrellas", "08-estrellas"), ("9 Recombinación", "09-recombinacion"),
        ("10 Recorte y exportación", "10-recorte-exportacion"), ("11 Dossier", "11-dossier"),
    ],
}


def leer(rel):
    return (GUIA / rel).read_text(encoding="utf-8")


def arranque(rel):
    """Como por_paso.Pasos.guia_corta: el anexo hasta su segundo apartado «## »."""
    t = leer(rel)
    heads = [m.start() for m in re.finditer(r"^## ", t, re.M)]
    return t[:heads[1]] if len(heads) >= 2 else t


def largo_paso(rels):
    """Caracteres que devuelve paso() para esas fichas (con la cabecera de cada una)."""
    return sum(len(f"=== guia/{r} ===\n{por_paso.leer_ficha(GUIA, r)}\n") for r in rels)


def avisos():
    """[(nombre, caracteres)] de lo que paso() devolvería por encima del 95 % de MAX_FICHA."""
    cargas = [(f"{f}/{b}.md", [f"{f}/{b}.md"]) for f in FICHAS for _, b in FICHAS[f]]
    cargas += [(f"paso('{g}')", rels) for g, rels in GRUPOS.items()]
    return [(n, largo_paso(rels)) for n, rels in cargas if largo_paso(rels) > 0.95 * MAX_FICHA]


def bloque():
    lineas = [f"## Índice (cargar sólo el paso en curso; tokens aproximados, contados con {CONTADOR})", ""]
    sk = tokens(SKILL.read_text(encoding="utf-8"))
    ar = {p: tokens(arranque(rel)) for p, rel in ANEXOS.items()}
    lineas.append(f"**Se lee siempre:** SKILL.md ~{redondear(sk)} y el arranque del anexo del programa "
                  f"([I](anexos/I-siril.md#arranque) ~{redondear(ar['Siril'])} en Siril, "
                  f"[K](anexos/K-saspro.md#arranque) ~{redondear(ar['SASpro'])} en SASpro, "
                  f"[M](anexos/M-dspx.md#arranque) ~{redondear(ar['DSPX'])} en DSPX). **Con 32k de contexto, no "
                  f"cargar más de una ficha y su apartado del anexo a la vez.** Cifras regeneradas con "
                  f"`pruebas/guia/indice_tokens.py`.")
    lineas.append("")
    for fase, titulo in (("lineal", "Lineal"), ("no-lineal", "No lineal")):
        partes = [f"[{etiqueta}]({fase}/{base}.md) ~{redondear(tokens(leer(f'{fase}/{base}.md')))}"
                  for etiqueta, base in FICHAS[fase]]
        lineas.append(f"**{titulo}:** " + " · ".join(partes))
        lineas.append("")
    return "\n".join(lineas) + "\n"


def reescribir():
    s = SKILL.read_text(encoding="utf-8")
    s2 = s[: s.index("## Índice")] + bloque() + s[s.index("**Cómo en cada programa"):]
    if s2 != s:
        SKILL.write_text(s2, encoding="utf-8", newline="\r\n")
        return True
    return False


def main():
    if "--ver" not in sys.argv:
        # La línea «Se lee siempre» incluye el tamaño de SKILL.md, que cambia al reescribirla: se repite hasta que no cambie.
        for _ in range(4):
            if not reescribir():
                break
        print(f"Índice regenerado ({CONTADOR})")
    print(bloque())
    malos = False
    for nombre, n in avisos():
        malos |= n > MAX_FICHA
        print(f"{'CORTADA' if n > MAX_FICHA else 'cerca del límite'}: {nombre} {n} car. (MAX_FICHA {MAX_FICHA})")
    sys.exit(1 if malos else 0)


if __name__ == "__main__":
    main()
