"""desmezclarDualBand con metodo='comparar': la separación del IMX571 frente a NBExtract de SASpro (2.1.2, 1 dic 2026).
El falso de NBExtract separa con la matriz «real» del montaje (distinta de la tabla del IMX571, como con unos flats que
no conservan la escala de cada canal), así que debe salir con menos mezcla entre capas y recomendado. Sin astrometría
ni comando nbextract, la comparación debe quedarse con el IMX571 y decir por qué.
Uso: python sas/pruebas/desmezclar_nbextract.py"""
import sys
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
from setiastro.saspro.ops import commands as C  # noqa: E402
import herramientas as H  # noqa: E402
import multicapa as MC  # noqa: E402

# Matriz «real» (canal × raya): el verde recibe más Hα y el azul menos OIII que en la tabla del IMX571.
A_REAL = np.array([[0.80, 0.04], [0.20, 0.80], [0.04, 0.35]])


def imagen(semilla=3):
    rng = np.random.default_rng(semilla)
    h, w = 640, 960
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    ha = 0.20 * np.exp(-(((xx - 380) / 200.0) ** 2 + ((yy - 320) / 130.0) ** 2))
    o3 = 0.06 * np.exp(-(((xx - 620) / 110.0) ** 2 + ((yy - 300) / 90.0) ** 2))      # OIII en otro sitio que el Hα
    p = np.empty((3, h, w), np.float32)
    for k in range(3):
        p[k] = 0.04 + A_REAL[k, 0] * ha + A_REAL[k, 1] * o3
    for _ in range(150):                                                          # estrellas (continuo gris)
        x, y, f = rng.integers(10, w - 10), rng.integers(10, h - 10), rng.uniform(0.02, 0.4)
        p[:, y - 1:y + 2, x - 1:x + 2] += f
    p += rng.normal(0, 0.003, p.shape).astype(np.float32)
    return np.clip(p, 0, 1)


def nbextract_falso(ctx, cid, preset, target_doc=None):
    if cid != "nbextract":
        return ORIGINAL(ctx, cid, preset, target_doc)
    d = ctx.app.doc_manager.activo
    if not H._tiene_wcs(d):
        raise RuntimeError("Star fetch returned no stars. The image must be plate-solved.")
    sub = H._p(d.image)
    sub = sub - sub.reshape(3, -1).min(axis=1)[:, None, None]
    P = np.linalg.pinv(A_REAL)
    l1, l2 = (np.maximum(np.tensordot(P[i], sub, axes=1), 0) + 0.01 for i in range(2))
    for raya, capa in (("Ha", l1), ("OIII", l2)):
        meta = {"NBExtract_line": raya, "NBExtract_preset": preset["preset"], "NBExtract_n_cal_stars": 120,
                "NBExtract_A_matrix": A_REAL.tolist(), "NBExtract_Q1": 1.0, "NBExtract_Q2": 1.0}
        ctx.app.doc_manager.open_array(np.clip(capa, 0, 1).astype(np.float32), meta, f"{raya} (NBExtract)")
    ctx.app.doc_manager.activo = d


def close_document(self, doc=None, force=False):         # ctx.close_document de SASpro ≥ 1.24.5
    dm = self.app.doc_manager
    dm._docs = [x for x in dm._docs if x is not doc]
    if dm.activo is doc:
        dm.activo = dm._docs[-1] if dm._docs else None


ORIGINAL = F.run_command
F.run_command = nbextract_falso
F.Ctx.close_document = close_document


def caso(nombre, con_wcs, con_comando):
    """con_wcs: True = resuelta (como tras el plate solve de SASpro), 'semilla' = sólo la semilla de la captura (debe
    resolver antes de NBExtract), False = nada."""
    C._SPECS.pop("nbextract", None)
    if con_comando:
        C._SPECS["nbextract"] = C.CommandSpec("nbextract", "Narrowband Channel Extractor (NBExtract)")
    app = F.App()
    ctx = F.Ctx(app)
    meta = {"file_path": str(Path.home() / "falso" / f"{nombre}.fits")}
    if con_wcs == "semilla":
        meta["fits_header"] = F.WCS_SEMILLA()
    elif con_wcs:
        meta["wcs_header"] = F.WCS_RESUELTA(960, 640)
    app.doc_manager.open_array(np.moveaxis(imagen(), 0, -1), meta, nombre)
    r = MC.desmezclarDualBand(ctx, vista=nombre, filtro="HaO3")
    abiertas = sorted(H._nombre(x) for x in H._docs(ctx))
    print(nombre, "recomendado:", r["recomendado"], "|", r["motivo"][:160])
    print("   imx571  :", {k: v["senal_p995_en_ruidos"] for k, v in r["imx571"]["capas"].items()},
          "cruce", r["imx571"]["cruce_entre_capas"])
    nb = r["nbextract"]
    if "error" not in nb:
        print("   nbextract:", {k: v["senal_p995_en_ruidos"] for k, v in nb["capas"].items()}, "cruce",
              nb["cruce_entre_capas"], "dif. matriz", nb.get("diferencia_matriz"))
    print("   vistas:", abiertas)
    return r, abiertas


bien = True
r, abiertas = caso("HaO3_wcs", True, True)
bien &= r["recomendado"] == "nbextract" and "HaO3_wcs_OIII_nbx" in abiertas and not any("NBExtract)" in a for a in abiertas)
bien &= r["nbextract"]["cruce_entre_capas"] < r["imx571"]["cruce_entre_capas"]
r, _ = caso("HaO3_sin_comando", True, False)
bien &= r["recomendado"] == "imx571" and "nbextract" in r["motivo"]
# Sólo la semilla de la captura (IC 1396, 2 dic 2026): antes se daba por resuelta y NBExtract no encontraba estrellas.
# Ahora resuelve antes (el falso de plate_solve deja una WCS resuelta) y NBExtract sale.
r, abiertas = caso("HaO3_semilla", "semilla", True)
bien &= r["recomendado"] == "nbextract" and "HaO3_semilla_OIII_nbx" in abiertas
print("OK" if bien else "MAL")
sys.exit(0 if bien else 1)
