"""Guardas de estrellas con imágenes reales (11 dic 2026, pasada de M31 con la guía en inglés): recombinarEstrellas se
negó tres veces sobre la starless de M31 (1,2 % de píxeles «de estrella» por los grumos de la galaxia, 0 estrellas
fuertes) y la pasada acabó exportando la starless. Ahora:
  - recombinarEstrellas deja recombinar sobre esa starless y sigue negándose sobre una imagen con estrellas (IC 1396);
  - exportarFinal se niega a entregar una starless aunque ya no esté enlazada con su capa de estrellas, y deja una con
    estrellas.
Usa ficheros de D:\\Astronomia (se salta el caso si falta). Uso: python sas/pruebas/guardas_starless.py"""
import sys
import tempfile
from pathlib import Path

import numpy as np
import tifffile

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
import herramientas as H  # noqa: E402
import medidas as M  # noqa: E402

R = Path(r"D:\Astronomia\Master\master")
EN = R / "M31/Pruebas/Qwen4_Strata_EN_20261210/sas_M31_mtp2"
CASOS = {
    "m31_starless": EN / "M31_v17_final.tif",                     # la starless exportada por error
    "m31_final_es": R / "M31/Pruebas/Qwen4_Strata_Q8_128k_20261210/sas_M31_mtp2/M31_sas_final_2.tif",
    "m31_v1": R / "M31/M31_SAS_v1/final/M31_SAS_v1_sfcc_final.tif",
    "ic1396": R / "IC1396/Pruebas/Claude_SAS_20261125/07_final/IC1396_SASpro_v19k_final.tif",
}


def leer(f):
    a = tifffile.imread(str(f)).astype(np.float32)
    return a / 65535 if a.max() > 1.5 else a


def capa_estrellas(h, w, semilla=3):
    rng = np.random.default_rng(semilla)
    est = np.zeros((h, w), np.float32)
    n = h * w // 150                  # densidad de un campo real: el p99,5 de la capa por encima de 0,02
    ys, xs = rng.integers(5, h - 5, n), rng.integers(5, w - 5, n)
    est[ys, xs] = rng.uniform(0.3, 0.9, n)
    k = np.exp(-np.arange(-3, 4) ** 2 / (2 * 1.2 ** 2)).astype(np.float32)
    k /= k.max()
    est = np.apply_along_axis(lambda r: np.convolve(r, k, "same"), 1, est)
    est = np.apply_along_axis(lambda c: np.convolve(c, k, "same"), 0, est)
    return np.clip(np.repeat(est[..., None], 3, -1), 0, 1).astype(np.float32)


def main():
    faltan = [k for k, f in CASOS.items() if not f.exists()]
    if faltan:
        print("Faltan ficheros, se saltan:", faltan)
    app = F.App()
    ctx = F.Ctx(app)
    ctx.save_image = lambda img, fn, original_header=None, **kw: Path(fn).write_bytes(b"x")
    docs = {k: app.doc_manager.open_array(leer(f), {}, k) for k, f in CASOS.items() if f.exists()}
    for k, d in docs.items():
        print(f"{k:13} pct {H._pct_estrellas(d):5.2f} %  fuertes {H._estrellas_mp(d):6.1f}/MP")
    H._ESTRELLAS.clear()

    if "m31_starless" in docs:
        d = docs["m31_starless"]
        h, w = d.image.shape[:2]
        app.doc_manager.open_array(capa_estrellas(h, w), {}, "estrellas_m31")
        # 18 dic 2026: una capa de estrellas de otra pasada (2 px más ancha) da un error que nombra la que sí encaja
        app.doc_manager.open_array(capa_estrellas(h, w + 2), {}, "vieja_estr")
        try:
            H.recombinarEstrellas(ctx, "vieja_estr", vista="m31_starless")
            raise AssertionError("recombinó capas de distinto tamaño")
        except RuntimeError as ex:
            assert "estrellas_m31" in str(ex), ex
            print("OK medidas distintas: nombra la capa que encaja")
        r = H.recombinarEstrellas(ctx, "estrellas_m31", vista="m31_starless")
        assert r.get("aplicado"), r
        print("OK recombinarEstrellas sobre la starless de M31 (grumos al 1,2–1,4 %): aplicado")
        d.undo()
        with tempfile.TemporaryDirectory() as t:
            try:
                H.exportarFinal(ctx, carpeta=t, nombre="m31", vista="m31_starless")
            except RuntimeError as e:
                assert "sin estrellas" in str(e), e
                print("OK exportarFinal se niega con la starless:", str(e)[:90], "…")
            else:
                raise AssertionError("exportarFinal entregó la starless")

    if "ic1396" in docs:
        d = docs["ic1396"]
        h, w = d.image.shape[:2]
        app.doc_manager.open_array(capa_estrellas(h, w, 4), {}, "estrellas_ic")
        r = H.recombinarEstrellas(ctx, "estrellas_ic", vista="ic1396")
        assert not r.get("aplicado") and "ya tiene estrellas" in r.get("aviso", ""), r
        print("OK recombinarEstrellas se niega sobre IC 1396 con estrellas:", r["estrellas_fuertes_mp"], "/MP")

    for k in ("m31_final_es", "m31_v1", "ic1396"):
        if k not in docs:
            continue
        with tempfile.TemporaryDirectory() as t:
            try:
                H.exportarFinal(ctx, carpeta=t, nombre=k, vista=k)
                print(f"OK exportarFinal entrega {k}")
            except RuntimeError as e:
                assert "sin estrellas" not in str(e), (k, e)
                print(f"OK exportarFinal no lo para por estrellas ({k}; otra guarda: {str(e)[:70]}…)")


if __name__ == "__main__":
    main()
