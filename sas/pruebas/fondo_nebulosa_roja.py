"""fondoCandidatos con una nebulosa roja sobre un cielo neutro (IC 434, 29 nov 2026: todos los candidatos salían
«cambia el R/G» porque el R/G bruto sube al quitar un pedestal gris) y con el cielo teñido (IC 405: ahí sí debe saltar).
Uso: python sas/pruebas/fondo_nebulosa_roja.py"""
import sys
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
import herramientas as H  # noqa: E402


def imagen(cielo):
    rng = np.random.default_rng(1)
    h, w = 600, 900
    yy, xx = np.mgrid[:h, :w]
    neb = np.exp(-(((xx - 450) / 220.0) ** 2 + ((yy - 330) / 140.0) ** 2))
    p = np.empty((3, h, w), np.float32)
    for k, (c, a) in enumerate(zip(cielo, (0.30, 0.10, 0.08))):
        p[k] = c + a * neb + rng.normal(0, 0.006, (h, w))
    return np.clip(p, 0, 1)


def probar(nombre, cielo, debe_cumplir):
    app = F.App()
    ctx = F.Ctx(app)
    app.doc_manager.open_array(np.moveaxis(imagen(cielo), 0, -1), {"file_path": str(Path.home() / "falso" / f"{nombre}.fits")}, nombre)
    r = H.fondoCandidatos(ctx, vista=nombre)
    rg = [(x["metodo"], x["metricas"]["objeto_rg_x"], x["metricas"].get("objeto_rg_sobre_cielo_x"),
           any("color del objeto" in n for n in x["no_cumple"])) for x in r["candidatos"] if "+" not in x["metodo"]]
    for f in rg:
        print(nombre, f)
    color = [f[3] for f in rg]
    ok = (not any(color)) if debe_cumplir else all(color)
    print(nombre, "recomendado:", r["recomendado"], "->", "OK" if ok else "MAL")
    return ok


bien = probar("neutro", (0.118, 0.120, 0.123), True) & probar("tenido", (0.05, 0.13, 0.16), False)
sys.exit(0 if bien else 1)
