"""desmezclarDualBand de Siril con el candidato DBXtract (fórmula 1.7 de Raúl Hussein, reescrita; 30 dic 2026), sobre la
imagen cargada en el Siril falso con la respuesta del IMX571: 'comparar' guarda las capas del IMX571 y las _dbx y
recomienda; metodo='dbxtract' sólo las _dbx; un metodo desconocido se rechaza. La fórmula es la misma que en
SetiAstroPilot (sas/pruebas/desmezclar_dbxtract.py mide allí las fugas entre rayas).
Uso: python siril/pruebas/desmezclar_dbxtract.py"""
import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="dbxtract_siril_")
os.environ["USERPROFILE"] = os.environ["HOME"] = _TMP
os.environ["SIRIL_FALSO_TAM"] = "640x480"

import numpy as np  # noqa: E402

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sirilpy  # noqa: E402
import herramientas  # noqa: E402,F401
import pasos as P  # noqa: E402,F401
import multicapa as MC  # noqa: E402

h, w = 480, 640
yy, xx = np.mgrid[:h, :w].astype(np.float32)
L1 = 0.20 * np.exp(-(((xx - 220) / 120.0) ** 2 + ((yy - 240) / 100.0) ** 2))
L2 = 0.06 * np.exp(-(((xx - 450) / 80.0) ** 2 + ((yy - 220) / 70.0) ** 2))
rng = np.random.default_rng(5)
bien = True
for filtro, rayas, metodo in (("HaO3", ("Ha", "OIII"), "comparar"), ("S2Hb", ("SII", "Hb"), "comparar"),
                              ("HaO3", ("Ha", "OIII"), "dbxtract")):
    A = np.array([MC.RESPUESTA_IMX571[r] for r in rayas]).T
    img = np.stack([0.04 + A[k, 0] * L1 + A[k, 1] * L2 for k in range(3)]).astype(np.float32)
    img = np.clip(img + rng.normal(0, 0.003, img.shape).astype(np.float32), 0, 1)
    s = sirilpy.SirilInterface()
    s.img = img.copy()
    carpeta = Path(_TMP) / f"{filtro}_{metodo}"
    r = MC.desmezclarDualBand(s, carpeta=str(carpeta), nombre=filtro, filtro=filtro, metodo=metodo)
    ficheros = sorted(f.name for f in carpeta.iterdir() if f.suffix == ".fit")
    print(filtro, metodo, "→", r.get("recomendado", "—"), "|", (r.get("motivo") or r["metodo"])[:150])
    print("   ficheros:", ficheros)
    if metodo == "comparar":
        bien &= r["recomendado"] in ("imx571", "dbxtract") and set(r["candidatos"]) == {"imx571", "dbxtract"}
        bien &= all(f"{filtro}_{x}_dbx.fit" in ficheros and f"{filtro}_{x}.fit" in ficheros for x in rayas)
        for k, v in r["candidatos"].items():
            print(f"   {k:9}:", {c: x["senal_p995_en_ruidos"] for c, x in v["capas"].items()}, "cruce",
                  v["cruce_entre_capas"])
    else:
        bien &= r["metodo"].startswith("DBXtract") and ficheros == [f"{filtro}_{x}_dbx.fit" for x in rayas]
try:
    MC.desmezclarDualBand(sirilpy.SirilInterface(), filtro="HaO3", metodo="xx")
    bien = False
except ValueError as e:
    print("   metodo malo:", e)
print("OK" if bien else "MAL")
sys.exit(0 if bien else 1)
