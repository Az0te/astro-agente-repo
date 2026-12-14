# SetiAstroPilot — arranque automático del puente desde el MCP (14 dic 2026).
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# No hay que copiarlo a ninguna parte: el MCP (sas/mcp) se lo pide a SASpro por su canal de instancia única
# (lo mismo que hace «setiastrosuitepro --run-script <fichero>», SASpro 2.0 o posterior) cuando el puente no
# contesta en 127.0.0.1:48733. SASpro lo ejecuta en su hilo de Qt con run(ctx); arrancamos el puente SIN la ventana
# del chat (si abriera una ventana, SASpro no daría la orden por terminada hasta cerrarla) y volvemos enseguida.

import importlib.util
import os
from pathlib import Path

SCRIPT_NAME = "SetiAstroPilot (arranque desde el MCP)"
SCRIPT_GROUP = "AstroPilot"


def _ruta_puente():
    candidatas = [Path(__file__).resolve().parent / "puente.py"]
    if os.environ.get("SETIASTROPILOT_REPO"):
        candidatas.append(Path(os.environ["SETIASTROPILOT_REPO"]) / "sas" / "puente" / "puente.py")
    candidatas.append(Path.home() / "astro-agente-repo" / "sas" / "puente" / "puente.py")
    for r in candidatas:
        if r.exists():
            return r
    raise FileNotFoundError("No encuentro sas/puente/puente.py (ni junto a este script ni en SETIASTROPILOT_REPO).")


def _cargar_puente():
    ruta = _ruta_puente()
    spec = importlib.util.spec_from_file_location(f"setiastropilot_puente_{ruta.stat().st_mtime_ns}", ruta)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _contexto_duradero(ctx):
    """El ctx de la orden lleva una sesión que SASpro borra al terminar (y su log escribe en ella). El puente vive
    tanto como SASpro: le damos un ScriptContext normal que, como el de la orden, encuentra la vista aunque SASpro
    no tenga el foco (activeSubWindow o, si no hay, currentSubWindow)."""
    base = next((c for c in type(ctx).__mro__ if c.__name__ == "ScriptContext"), None)
    if base is None:
        return ctx

    class _Ctx(base):
        def active_subwindow(self):
            try:
                mdi = self.app.mdi
                return mdi.activeSubWindow() or mdi.currentSubWindow()
            except Exception:
                return None

    try:
        return _Ctx(ctx.app)
    except Exception:
        return ctx


def run(ctx):
    p = _cargar_puente()
    p.arrancar(_contexto_duradero(ctx), chat=False)
    print(f"SetiAstroPilot: puente arrancado en 127.0.0.1:{p.PUERTO} (sin chat).")
