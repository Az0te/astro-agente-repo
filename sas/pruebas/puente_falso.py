# Lanza el puente de SetiAstroPilot con un SASpro falso (sin la aplicación), para probar el MCP y las herramientas.
# Uso (desde la raíz del repo):  python sas/pruebas/puente_falso.py
# SAS_FALSO_TAM=1600x1100 cambia el tamaño de la imagen sintética. El bucle del final hace de temporizador de Qt.
# 14 dic 2026: por defecto usa su propia carpeta de datos (~/.setiastropilot/prueba_falso) y el puerto 48799, para no
# pisar el puente.json del SASpro real si está abierto; prueba-mcp.mjs pone lo mismo al MCP. SAS_FALSO_PERMISO=apply o
# skip enciende el modo «pedir permiso» y contesta solo (sin cuadro de Qt).
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("SETIASTROPILOT_DATOS", str(Path.home() / ".setiastropilot" / "prueba_falso"))
os.environ.setdefault("SETIASTROPILOT_PUERTO", "48799")
Path(os.environ["SETIASTROPILOT_DATOS"]).mkdir(parents=True, exist_ok=True)
RESPUESTA_PERMISO = os.environ.get("SAS_FALSO_PERMISO", "").strip().lower()
if RESPUESTA_PERMISO in ("apply", "skip"):
    os.environ["SETIASTROPILOT_PEDIR_PERMISO"] = "1"

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI / "falso"))
sys.path.insert(0, str(AQUI.parent / "puente"))

import sas_falso as F  # noqa: E402
import puente  # noqa: E402

w, h = (int(x) for x in os.environ.get("SAS_FALSO_TAM", "1600x1100").split("x"))
app = F.App()
ctx = F.Ctx(app)
app.doc_manager.open_array(F.imagen_sintetica(w, h), {"file_path": str(Path.home() / "falso" / "M_falsa.fits"),
                                                      "original_header": {"OBJECT": "Falsa", "FOCALLEN": 400.0,
                                                                          "XPIXSZ": 3.76, "EXPTIME": 300.0}},
                           "M_falsa")
p = puente.Puente(ctx)
if RESPUESTA_PERMISO in ("apply", "skip"):
    def _preguntar(ctx_, titulo, texto):
        print(f"[permiso] {titulo}\n{texto}\n-> {RESPUESTA_PERMISO}", flush=True)
        return RESPUESTA_PERMISO == "apply"
    p.preguntar = _preguntar
p.arrancar(temporizador=False)
print(f"Puente falso en el puerto {puente.PUERTO}, datos en {puente.DATOS}.", flush=True)
try:
    while not p.parar.is_set():
        p._tic()
        time.sleep(0.02)
finally:
    p.detener()
    time.sleep(0.5)
