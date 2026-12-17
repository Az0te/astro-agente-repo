"""componerHDR de Siril (17 dic 2026, port de SetiAstroPilot): con núcleo saturado sustituye por la corta; sin meseta
compone igual (HDR siempre); FITS nuevo en la escala de la corta; la larga más corta que la corta se niega; unirCapas se
niega con exposiciones distintas.
Uso: python siril/pruebas/hdr_siril.py"""
import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="hdr_siril_")
os.environ["USERPROFILE"] = os.environ["HOME"] = _TMP
os.environ["SIRIL_FALSO_TAM"] = "500x400"

import numpy as np  # noqa: E402

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sirilpy  # noqa: E402
import herramientas  # noqa: E402,F401
import pasos as P  # noqa: E402,F401
import multicapa as MC  # noqa: E402

rng = np.random.default_rng(5)
h, w = 400, 500
yy, xx = np.mgrid[:h, :w].astype(np.float32)
fallos = []


def masters(pico_nucleo):
    base = 0.01 + pico_nucleo * np.exp(-(((xx - 250) ** 2) / 600 + ((yy - 200) ** 2) / 300))
    for _ in range(150):
        x, y, f = rng.integers(15, w - 15), rng.integers(15, h - 15), rng.uniform(0.005, 0.12)
        base = base + f * np.exp(-(((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.7 ** 2)))
    col = np.array([1.0, 0.9, 0.75], np.float32)[:, None, None]
    larga = np.clip(2.0 * base[None] * col + rng.normal(0, 0.002, (3, h, w)), 0, 1).astype(np.float32)
    corta = np.clip(base[None] * col + 0.003 + rng.normal(0, 0.002, (3, h, w)), 0, 1).astype(np.float32)
    return larga, corta


s = sirilpy.SirilInterface()
d = Path(_TMP)
for caso, pico in (("satura", 0.9), ("sin_meseta", 0.0)):
    larga, corta = masters(pico)
    s.img = larga.copy()
    fl, fc = d / f"{caso}_120s.fit", d / f"{caso}_60s.fit"
    s.save_image_file(larga, "SIMPLE  =                    T\nEXPTIME =                120.0\nEND", str(fl))
    s.save_image_file(corta, "SIMPLE  =                    T\nEXPTIME =                 60.0\nEND", str(fc))
    r = MC.componerHDR(s, str(fl), str(fc))
    out = np.load(open(r["fichero"], "rb"))
    m = r["medidas"]
    print(caso, Path(r["fichero"]).name, "k", r["razon_larga_corta"], "umbrales", r["umbrales"], "sin_meseta" in r,
          "rampa", r["rampa"]["modo"], "costura", m.get("costura_pct"), "núcleo", m.get("nucleo_desvio_corta_pct"),
          "exp", r["razon_exposiciones"])
    if out.shape != (3, h, w):
        fallos.append(f"{caso}: forma {out.shape}")
    if abs(r["razon_larga_corta"] - 2.0) > 0.15:
        fallos.append(f"{caso}: razón {r['razon_larga_corta']}")
    if (caso == "sin_meseta") != ("sin_meseta" in r):
        fallos.append(f"{caso}: sin_meseta mal marcado")
    if caso == "satura":
        nuc = (larga.max(axis=0) >= 0.999)
        dev = float(np.median(np.abs(out[:, nuc] - corta[:, nuc]) / np.maximum(corta[:, nuc], 1e-6)))
        print("  desvío del núcleo frente a la corta", round(100 * dev, 2), "%")
        if dev > 0.05:
            fallos.append(f"satura: el núcleo se aparta un {100 * dev:.1f} % de la corta")
    if r["razon_exposiciones"] != 2.0:
        fallos.append(f"{caso}: razón de exposiciones {r['razon_exposiciones']}")
    if caso == "satura":
        try:
            MC.componerHDR(s, str(fc), str(fl))
            fallos.append("larga/corta al revés no se niega")
        except RuntimeError as e:
            print("  al revés:", str(e)[:70])
        try:
            MC.unirCapas(s, [str(fl), str(fc)])
            fallos.append("unirCapas unió 120 s y 60 s")
        except RuntimeError as e:
            if "HDR siempre" not in str(e):
                fallos.append(f"unirCapas: otro error {e}")
print("FALLOS:", fallos or "ninguno")
print("OK" if not fallos else "MAL")
sys.exit(1 if fallos else 0)
