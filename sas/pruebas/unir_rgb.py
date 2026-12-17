"""unirCapas con masters RGB del mismo filtro y distinta exposición (17 dic 2026): se unen canal a canal y la salida es
RGB (antes promediaba los tres canales y salía MONO). Mono sigue igual; mono con RGB se niega.
Uso: python sas/pruebas/unir_rgb.py"""
import sys
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
import herramientas as H  # noqa: E402,F401
import multicapa as MC  # noqa: E402

rng = np.random.default_rng(3)
h, w = 400, 500
yy, xx = np.mgrid[:h, :w].astype(np.float32)
base = 0.01 + 0.05 * np.exp(-(((xx - 250) ** 2) / 8000 + ((yy - 200) ** 2) / 3000))
for _ in range(120):
    x, y, f = rng.integers(10, w - 10), rng.integers(10, h - 10), rng.uniform(0.01, 0.3)
    base = base + f * np.exp(-(((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.6 ** 2)))
col = np.array([1.0, 0.9, 0.75], np.float32)[:, None, None]
larga = (2.0 * base[None] * col + rng.normal(0, 0.003, (3, h, w))).astype(np.float32)
corta = (base[None] * col + 0.004 + rng.normal(0, 0.003, (3, h, w))).astype(np.float32)

app = F.App(); ctx = F.Ctx(app)
app.doc_manager.open_array(np.moveaxis(np.clip(larga, 0, 1), 0, -1), {}, "M_120s")
app.doc_manager.open_array(np.moveaxis(np.clip(corta, 0, 1), 0, -1), {}, "M_60s")
r = MC.unirCapas(ctx, ["M_120s", "M_60s"], nombre="M_unida")
out = H._p(H._doc(ctx, r["vista"]).image)
print(r["vista"], out.shape, r["canales"]["G"], r["ruido_baja_pct"])
bien = out.shape == (3, h, w)
bien &= all(abs(x["escala"] - 2.0) < 0.15 for k in "RGB" for x in r["canales"][k] if x["vista"] == "M_60s")
bien &= 0 < r["ruido_baja_pct"]
# color conservado: B/G del cielo de la galaxia como el de la larga
bien &= abs(float(out[2].mean() / out[1].mean()) - float(larga[2].mean() / larga[1].mean())) < 0.03
# mono sigue saliendo mono
app.doc_manager.open_array(np.clip(larga[1], 0, 1), {}, "G_a")
app.doc_manager.open_array(np.clip(corta[1], 0, 1), {}, "G_b")
rm = MC.unirCapas(ctx, ["G_a", "G_b"])
bien &= H._p(H._doc(ctx, rm["vista"]).image).shape[0] == 1 and "canales" not in rm
try:
    MC.unirCapas(ctx, ["G_a", "M_60s"])
    bien = False
except RuntimeError as e:
    print("mezcla:", e)
print("OK" if bien else "MAL")
sys.exit(0 if bien else 1)
