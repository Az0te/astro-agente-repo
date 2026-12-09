"""SASpro 2.2.2 marca la starless al quitar estrellas: STARLESS = T y HISTORY «SASpro: stars removed (…)» en una copia
de la cabecera que se guarda (por edición). recombinarEstrellas y exportarFinal no deben llevar esa marca a la imagen
con estrellas; deshacer la recombinación la devuelve. Uso: python sas/pruebas/starless_cabecera.py"""
import sys
import tempfile
from pathlib import Path

import numpy as np
from astropy.io import fits

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
import herramientas as H  # noqa: E402


def capas(h=400, w=500, semilla=2):
    rng = np.random.default_rng(semilla)
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    neb = 0.03 + 0.15 * np.exp(-(((xx - 250) / 120.0) ** 2 + ((yy - 200) / 80.0) ** 2))
    est = np.zeros((h, w), np.float32)
    for _ in range(400):
        x, y, f = rng.integers(5, w - 5), rng.integers(5, h - 5), rng.uniform(0.1, 0.7)
        est += f * np.exp(-(((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.3 ** 2)))
    ruido = rng.normal(0, 0.002, (h, w, 3))
    a = np.clip(neb[..., None] * np.array([1.0, 0.8, 0.7]) + ruido, 0, 1).astype(np.float32)
    return a, np.clip(np.repeat(est[..., None], 3, -1), 0, 1).astype(np.float32)


def cab_marcada():
    h = fits.Header()
    h["OBJECT"] = "IC 1396"
    h.add_history("WBPP")
    h["STARLESS"] = (True, "stars removed (StarXTerminator)")
    h.add_history("SASpro: stars removed (StarXTerminator)")
    return h


def marcada(m):
    h = m.get("original_header")
    return h is not None and ("STARLESS" in h or any("stars removed" in str(x) for x in h.get("HISTORY", [])))


def main():
    app = F.App()
    ctx = F.Ctx(app)
    neb, est = capas()
    d = app.doc_manager.open_array(neb, {"original_header": cab_marcada(), "stars_removed": "StarXTerminator"},
                                   "starless")
    app.doc_manager.open_array(est, {}, "estrellas")
    sin = H._sin_starless(cab_marcada())
    assert "STARLESS" not in sin and list(sin["HISTORY"]) == ["WBPP"] and sin["OBJECT"] == "IC 1396", repr(sin)
    assert H._sin_starless(fits.Header({"OBJECT": "x"})) is None
    r = H.recombinarEstrellas(ctx, "estrellas", vista="starless")
    assert r["aplicado"], r
    assert not marcada(d.metadata) and not d.metadata.get("stars_removed"), d.metadata
    assert d.metadata["original_header"]["OBJECT"] == "IC 1396"
    print("OK recombinarEstrellas: sin STARLESS ni su HISTORY; OBJECT y HISTORY WBPP siguen")
    d.undo()
    assert marcada(d.metadata) and d.metadata.get("stars_removed")
    print("OK deshacer: la starless vuelve con su marca")
    # exportarFinal de una vista con estrellas que aún lleva la marca (p. ej. recombinada por otro camino)
    d.redo()
    d.metadata["original_header"] = cab_marcada()
    vistas = {}
    ctx.save_image = lambda img, fn, original_header=None, **kw: (vistas.__setitem__(fn, original_header),
                                                                  Path(fn).write_bytes(b"x"))
    with tempfile.TemporaryDirectory() as t:
        H._ESTRELLAS.clear()
        res = H.exportarFinal(ctx, carpeta=t, nombre="prueba", vista="starless", forzar=True)
    caps = [h for h in vistas.values() if h is not None]
    assert caps and all("STARLESS" not in h for h in caps), vistas
    print("OK exportarFinal: cabecera guardada sin STARLESS", sorted(Path(f).name for f in vistas))
    # una starless de verdad (sin estrellas) que se exporta a propósito conserva su marca
    s2 = app.doc_manager.open_array(neb, {"original_header": cab_marcada()}, "solo_neb")
    vistas.clear()
    with tempfile.TemporaryDirectory() as t:
        H.exportarFinal(ctx, carpeta=t, nombre="neb", vista="solo_neb", forzar=True)
    assert all("STARLESS" in h for h in vistas.values() if h is not None), vistas
    print("OK exportarFinal de una starless pedida: conserva STARLESS")


if __name__ == "__main__":
    main()
