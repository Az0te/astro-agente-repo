"""paletasCandidatos de Siril con SII, Hβ y OIII (30 dic 2026): deben salir SBO y HSBO (galería de DBXtract).
Uso: python siril/pruebas/paletas_hsbo.py"""
import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="hsbo_siril_")
os.environ["USERPROFILE"] = os.environ["HOME"] = _TMP
os.environ["SIRIL_FALSO_TAM"] = "640x480"

import numpy as np  # noqa: E402

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sirilpy  # noqa: E402
import herramientas  # noqa: E402,F401
import pasos as P  # noqa: E402

h, w = 480, 640
yy, xx = np.mgrid[:h, :w].astype(np.float32)
rng = np.random.default_rng(2)


def capa(cx, cy, a):
    x = 0.10 + a * np.exp(-(((xx - cx) / 120.0) ** 2 + ((yy - cy) / 90.0) ** 2)) + rng.normal(0, 0.01, (h, w))
    return np.clip(x, 0, 1).astype(np.float32)[None]


s = sirilpy.SirilInterface()
rutas = {}
for n, c in (("Ha", capa(300, 240, 0.7)), ("OIII", capa(400, 220, 0.4)), ("SII", capa(250, 260, 0.35)),
             ("Hb", capa(320, 240, 0.3))):
    rutas[n] = str(Path(_TMP) / f"{n}.fit")
    s.save_image_file(c, "", rutas[n])
s.img = np.concatenate([capa(300, 240, 0.7)] * 3)
r = P.paletasCandidatos(s, ha=rutas["Ha"], oiii=rutas["OIII"], sii=rutas["SII"], hb=rutas["Hb"], forzar=True)
nombres = [x.get("metodo") or x.get("nombre") for x in r["candidatos"]]
print(nombres, r.get("errores"))
bien = any(str(n).startswith("SBO") for n in nombres) and any(str(n).startswith("HSBO") for n in nombres)
print("OK" if bien else "MAL")
sys.exit(0 if bien else 1)
