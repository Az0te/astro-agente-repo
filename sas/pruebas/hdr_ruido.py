"""Medida de ruido junto a la costura de la HDR (_ruido_anillos, 1 dic 2026). Imagen sintética con estrellas que
saturan en la larga: si el resultado es la larga, razón 1 en todos los anillos; si dentro de 16 px de cada núcleo se
mete una corta 4× más ruidosa (misma señal), razón ~4 en los anillos de 4–16 px (en 2–4 px, más baja: la pendiente del ala infla el paso alto de las dos) y ~1 en los de 32–64 px (los de
0–2 px pasan de 30 σ en la corta y no se miden).
Uso: python sas/pruebas/hdr_ruido.py"""
import sys
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas")]
import herramientas  # noqa: E402,F401  (antes que multicapa: import circular)
import multicapa as MC  # noqa: E402


def datos(semilla=3, h=900, w=1200, sigma=0.002):
    rng = np.random.default_rng(semilla)
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    senal = np.full((h, w), 0.02, np.float32)
    # rejilla de estrellas brillantes separadas 150 px (núcleos saturados de ~20–40 px) y estrellas débiles al azar
    for y in range(90, h - 80, 150):
        for x in range(90, w - 80, 150):
            senal += 3.0 * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.8 ** 2))
    senal = np.repeat(senal[None], 3, axis=0) * np.array([1.0, 0.9, 0.8], np.float32)[:, None, None]
    L = np.clip(senal + rng.normal(0, sigma, senal.shape), 0, 0.92).astype(np.float32)
    C = np.clip(senal / 2 + rng.normal(0, sigma, senal.shape), 0, 1).astype(np.float32)
    ruidosa = np.clip(senal + rng.normal(0, 4 * sigma, senal.shape), 0, 0.92).astype(np.float32)
    return L, C, ruidosa


def main():
    from scipy import ndimage as ndi
    L, C, ruidosa = datos()
    sat = (L >= 0.9).any(axis=0)
    comun = MC._anillo_comun(sat, L, C)
    uno, cero = np.ones(3, np.float32), np.zeros(3, np.float32)
    r1 = MC._ruido_anillos(L, L, C, sat, uno, cero, comun)
    print("resultado = larga:", r1["razon_por_canal"], r1["media_4_32"], r1["estrellas_por_anillo"])
    assert r1["nucleos_medianos"] >= 20, r1
    # 0–2 px: las alas pasan de 30 σ en la corta y quedan fuera (None); el resto, exactamente 1
    for rc in r1["razon_por_canal"]:
        for x in rc[1:]:
            assert x is not None and abs(x - 1) < 1e-6, r1
    w = (ndi.distance_transform_edt(~sat) <= 16).astype(np.float32)
    R = (1 - w)[None] * L + w[None] * ruidosa
    r4 = MC._ruido_anillos(R, L, C, sat, uno, cero, comun)
    print("corta 4× dentro de 16 px:", r4["razon_por_canal"], r4["media_4_32"], r4["estrellas_por_anillo"])
    an = r4["anillos_px"]
    for rc in r4["razon_por_canal"]:
        for nombre, x in zip(an, rc):
            if nombre in ("4-8", "8-16"):
                assert 3.3 < x < 4.7, (nombre, rc)
            if nombre == "2-4":          # pocos píxeles bajo 30 σ y en la pendiente del ala: la señal tira hacia 1
                assert 1.1 < x < 4.7, (nombre, rc)
            if nombre in ("32-64",):
                assert 0.9 < x < 1.1, (nombre, rc)
    # resumen 4–32: dos anillos a ~4 y uno (16–32) a ~1
    assert 2.5 < r4["media_4_32"] < 3.3, r4
    print("OK")


if __name__ == "__main__":
    main()
