"""paletasCandidatos con SII, Hβ y OIII (30 dic 2026): deben salir SBO y HSBO (galería de DBXtract). En HSBO la media de
los tres canales es el Hα (luminancia) y el color (diferencias entre canales) es el de la SBO.
Uso: python sas/pruebas/paletas_hsbo.py"""
import sys
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
import herramientas as H  # noqa: E402
import multicapa as MC  # noqa: E402

h, w = 480, 640
yy, xx = np.mgrid[:h, :w].astype(np.float32)
rng = np.random.default_rng(2)


def capa(cx, cy, a):
    x = 0.10 + a * np.exp(-(((xx - cx) / 120.0) ** 2 + ((yy - cy) / 90.0) ** 2)) + rng.normal(0, 0.01, (h, w))
    return np.clip(x, 0, 1).astype(np.float32)


app = F.App()
ctx = F.Ctx(app)
for n, c in (("Ha", capa(300, 240, 0.7)), ("OIII", capa(400, 220, 0.4)), ("SII", capa(250, 260, 0.35)),
             ("Hb", capa(320, 240, 0.3))):
    app.doc_manager.open_array(c[:, :, None], {"file_path": str(Path.home() / f"{n}.xisf"), "mono": True}, n)
r = MC.paletasCandidatos(ctx, "Ha", "OIII", sii="SII", hb="Hb", forzar=True)
nombres = [x["metodo"] for x in r["candidatos"]]
print(nombres)
bien = any(n.startswith("SBO") for n in nombres) and any(n.startswith("HSBO") for n in nombres)
Ha = H._p(H._doc(ctx, "Ha").image)[0]
S, B, O = (H._p(H._doc(ctx, n).image)[0] for n in ("SII", "Hb", "OIII"))
p = np.stack(MC._hsbo(Ha, S, B, O))
dentro = (p > 0.001).all(axis=0) & (p < 0.999).all(axis=0)
bien &= float(np.abs(p.mean(axis=0) - Ha)[dentro].max()) < 1e-5
bien &= float(np.abs((p[0] - p[2]) - (S - O))[dentro].max()) < 1e-5
print("OK" if bien else "MAL")
sys.exit(0 if bien else 1)
