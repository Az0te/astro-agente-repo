"""unirCapas de Siril con masters RGB del mismo filtro y distinta exposición (17 dic 2026): canal a canal, FITS RGB
(antes promediaba los tres canales y salía MONO). Mono sigue igual; mono con RGB se niega.
Uso: python siril/pruebas/unir_rgb.py"""
import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="unir_rgb_siril_")
os.environ["USERPROFILE"] = os.environ["HOME"] = _TMP
os.environ["SIRIL_FALSO_TAM"] = "500x400"

import numpy as np  # noqa: E402

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sirilpy  # noqa: E402
import herramientas  # noqa: E402,F401
import pasos as P  # noqa: E402,F401
import multicapa as MC  # noqa: E402

rng = np.random.default_rng(3)
h, w = 400, 500
yy, xx = np.mgrid[:h, :w].astype(np.float32)
base = 0.01 + 0.05 * np.exp(-(((xx - 250) ** 2) / 8000 + ((yy - 200) ** 2) / 3000))
for _ in range(120):
    x, y, f = rng.integers(10, w - 10), rng.integers(10, h - 10), rng.uniform(0.01, 0.3)
    base = base + f * np.exp(-(((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.6 ** 2)))
col = np.array([1.0, 0.9, 0.75], np.float32)[:, None, None]
larga = np.clip(2.0 * base[None] * col + rng.normal(0, 0.003, (3, h, w)), 0, 1).astype(np.float32)
corta = np.clip(base[None] * col + 0.004 + rng.normal(0, 0.003, (3, h, w)), 0, 1).astype(np.float32)

s = sirilpy.SirilInterface()
s.img = larga.copy()
d = Path(_TMP)
rutas = {}
for n, a in (("M_120s.fit", larga), ("M_60s.fit", corta), ("G_a.fit", larga[1:2]), ("G_b.fit", corta[1:2])):
    s.save_image_file(a, "", str(d / n))
    rutas[n] = str(d / n)
r = MC.unirCapas(s, [rutas["M_120s.fit"], rutas["M_60s.fit"]], nombre="M_unida")
out = np.load(open(r["fichero"], "rb"))
print(Path(r["fichero"]).name, out.shape, r["canales"]["G"], r["ruido_baja_pct"])
bien = out.shape == (3, h, w)
bien &= all(abs(x["escala"] - 2.0) < 0.15 for k in "RGB" for x in r["canales"][k] if x["fichero"].endswith("M_60s.fit"))
bien &= abs(float(out[2].mean() / out[1].mean()) - float(larga[2].mean() / larga[1].mean())) < 0.03
rm = MC.unirCapas(s, [rutas["G_a.fit"], rutas["G_b.fit"]])
bien &= np.load(open(rm["fichero"], "rb")).shape == (h, w) and "canales" not in rm
try:
    MC.unirCapas(s, [rutas["G_a.fit"], rutas["M_60s.fit"]])
    bien = False
except RuntimeError as e:
    print("mezcla:", e)
print("OK" if bien else "MAL")
sys.exit(0 if bien else 1)
