"""siril/herramientas/hdr_nucleo.py es una COPIA LITERAL del núcleo de la HDR propia de SASpro (medidas.py y
multicapa.py, con «M.» quitado). Esta prueba la regenera en memoria y comprueba que es igual; con --escribir la reescribe.
Uso: python siril/pruebas/hdr_copia.py [--escribir]"""
import ast
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
DESTINO = RAIZ / "siril" / "herramientas" / "hdr_nucleo.py"
MEDIDAS = ["_r", "lum", "lineal", "celdas", "cielo", "cielo_por_canal", "_caja", "suave"]
MULTICAPA = ["_picos_estrellas", "_fwhm_estrellas", "_flujos_estrellas_fwhm", "_flujos_estrellas", "_suave_valido",
             "_razones_hdr", "HDR_UMBRAL_RUIDO", "_ruido_relativo_corta", "_elegir_rampa", "_mascara_rampa", "_hdr_propio",
             "_anillo_comun", "_costura_anillo", "ANILLOS_RUIDO", "_sigma_mad", "_ruido_anillos", "_medir_hdr"]
CABECERA = '''"""Núcleo de la HDR propia (componerHDR) para Siril: COPIA LITERAL de sas/herramientas/medidas.py y
sas/herramientas/multicapa.py, sólo sin el prefijo «M.» y con scipy_cv.py en lugar de scipy (la venv de Siril no lo trae). 17 dic 2026 (Rafael: «porta componerHDR a
Siril»). GENERADO: no se edita a mano; si cambia la HDR de SASpro, python siril/pruebas/hdr_copia.py --escribir."""

import math

import numpy as np
'''


def _trozos(f, nombres):
    s = (RAIZ / f).read_text(encoding="utf-8")
    lin = s.splitlines()
    out = {}
    for n in ast.parse(s).body:
        nm = (n.name if isinstance(n, ast.FunctionDef) else
              n.targets[0].id if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) else None)
        if nm in nombres:
            ini = n.lineno - 1
            while ini > 0 and lin[ini - 1].startswith("#"):
                ini -= 1
            out[nm] = "\n".join(lin[ini:n.end_lineno])
    falta = [x for x in nombres if x not in out]
    if falta:
        raise SystemExit(f"No encuentro en {f}: {falta}")
    return [out[x] for x in nombres]


def generar():
    cuerpo = _trozos("sas/herramientas/medidas.py", MEDIDAS) + _trozos("sas/herramientas/multicapa.py", MULTICAPA)
    txt = "\n\n\n".join(re.sub(r"\bM\.", "", c) for c in cuerpo)
    # la venv de Siril no trae scipy: lo poco que se usa sale de scipy_cv.py (OpenCV + numpy)
    for x, y in (("from scipy.spatial import cKDTree", "from scipy_cv import cKDTree"),
                 ("from scipy.ndimage import ", "from scipy_cv import "),
                 ("from scipy import ndimage as ndi", "import scipy_cv as ndi")):
        txt = txt.replace(x, y)
    if "scipy." in txt or "from scipy " in txt:
        raise SystemExit("hdr_nucleo usaría scipy: añadir la función a siril/herramientas/scipy_cv.py")
    return CABECERA + "\n\n" + txt + "\n"


if __name__ == "__main__":
    txt = generar()
    if "--escribir" in sys.argv:
        DESTINO.write_text(txt, encoding="utf-8", newline="\n")
        print("escrito", DESTINO)
        sys.exit(0)
    igual = DESTINO.exists() and DESTINO.read_text(encoding="utf-8") == txt
    print("OK" if igual else "MAL: hdr_nucleo.py no es la copia de SASpro (python siril/pruebas/hdr_copia.py --escribir)")
    sys.exit(0 if igual else 1)
