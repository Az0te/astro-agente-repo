"""desmezclarDualBand con el candidato DBXtract (fórmula 1.7 de Raúl Hussein, reescrita; 30 dic 2026). Imagen falsa
con la respuesta del IMX571: en 'comparar' deben salir las capas _dbx junto a las del IMX571, con sus medidas; con
metodo='dbxtract' sólo las _dbx; con S2Hb, SII y Hβ. Cada capa debe parecerse a su raya verdadera (correlación binando
8×) y se mide cuánto le queda de la otra raya (fuga: pendiente en la zona con sólo la otra, en % de su propia escala).
Medido 30 dic 2026: con la respuesta exacta del IMX571, DBXtract deja en el OIII un 2,4 % del Hα (resta 0,108·R en vez de
0,1375·R: la recorta a 0,9·min(g/r, 0,12)) y en el Hβ del SH un 17,6 % del SII (no lo resta); los mínimos cuadrados,
0 %. Con datos reales manda la comparación: la respuesta del montaje no es la tabla.
Uso: python sas/pruebas/desmezclar_dbxtract.py"""
import sys
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
import herramientas as H  # noqa: E402
import multicapa as MC  # noqa: E402

h, w = 640, 960
yy, xx = np.mgrid[:h, :w].astype(np.float32)
L1 = 0.20 * np.exp(-(((xx - 330) / 170.0) ** 2 + ((yy - 320) / 130.0) ** 2))     # raya roja (Hα o SII)
L2 = 0.06 * np.exp(-(((xx - 680) / 110.0) ** 2 + ((yy - 300) / 90.0) ** 2))      # raya verde-azul (OIII o Hβ)


def imagen(rayas, semilla=5):
    rng = np.random.default_rng(semilla)
    A = np.array([MC.RESPUESTA_IMX571[r] for r in rayas]).T
    p = np.stack([0.04 + A[k, 0] * L1 + A[k, 1] * L2 for k in range(3)]).astype(np.float32)
    p += rng.normal(0, 0.003, p.shape).astype(np.float32)
    return np.clip(p, 0, 1)


def binar(x):
    return x[:h // 8 * 8, :w // 8 * 8].reshape(h // 8, 8, w // 8, 8).mean(axis=(1, 3))


def corr(a, b):
    a, b = binar(a), binar(b)
    return float(np.corrcoef(a.ravel(), b.ravel())[0, 1])


def fuga(capa, verdad, otra):
    """% de la otra raya que queda en la capa, en unidades de su propia raya."""
    zo, zp = verdad < 1e-5, otra < 1e-5
    return 100.0 * np.polyfit(otra[zo], capa[zo], 1)[0] / np.polyfit(verdad[zp], capa[zp], 1)[0]


def caso(nombre, filtro, rayas, metodo):
    app = F.App()
    ctx = F.Ctx(app)
    app.doc_manager.open_array(np.moveaxis(imagen(rayas), 0, -1), {"file_path": str(Path.home() / f"{nombre}.fits")},
                               nombre)
    r = MC.desmezclarDualBand(ctx, vista=nombre, filtro=filtro, metodo=metodo)
    abiertas = sorted(H._nombre(x) for x in H._docs(ctx))
    capas = {H._nombre(x): H._p(x.image)[0] for x in H._docs(ctx)}
    print(nombre, metodo, "→", r.get("recomendado", "—"), "|", (r.get("motivo") or r.get("metodo"))[:170])
    for k in ("imx571", "dbxtract"):
        if k in r and "capas" in r[k]:
            print(f"   {k:9}:", {c: v["senal_p995_en_ruidos"] for c, v in r[k]["capas"].items()},
                  "cruce", r[k]["cruce_entre_capas"])
    return r, abiertas, capas


bien = True
for filtro, rayas in (("HaO3", ("Ha", "OIII")), ("S2O3", ("SII", "OIII")), ("S2Hb", ("SII", "Hb"))):
    nombre = f"{filtro}_cmp"
    r, abiertas, capas = caso(nombre, filtro, rayas, "comparar")
    bien &= "dbxtract" in r and "capas" in r["dbxtract"] and r["recomendado"] in ("imx571", "nbextract", "dbxtract")
    bien &= all(f"{nombre}_{x}_dbx" in abiertas for x in rayas)
    for x, verdad, otra in ((rayas[0], L1, L2), (rayas[1], L2, L1)):
        for suf in ("", "_dbx"):
            c = capas[f"{nombre}_{x}{suf}"]
            cv, fg = corr(c, verdad), fuga(c, verdad, otra)
            print(f"   {x + suf:9}: corr. con su raya {cv:.3f}; fuga de la otra {fg:+.1f} %")
            hb = filtro == "S2Hb" and x == "Hb" and suf
            bien &= cv > (0.7 if hb else 0.95) and abs(fg) < (25 if hb else 5 if suf else 1.0)

r, abiertas, _ = caso("HaO3_solo", "HaO3", ("Ha", "OIII"), "dbxtract")
bien &= r["metodo"].startswith("DBXtract") and "HaO3_solo_OIII_dbx" in abiertas and "HaO3_solo_OIII" not in abiertas
try:
    app = F.App()
    app.doc_manager.open_array(np.moveaxis(imagen(("Ha", "OIII")), 0, -1), {"file_path": str(Path.home() / "m.fits")}, "m")
    MC.desmezclarDualBand(F.Ctx(app), vista="m", filtro="HaO3", metodo="xx")
    bien = False
except Exception as e:
    print("   metodo malo:", e)
    bien &= "dbxtract" in str(e)
print("OK" if bien else "MAL")
sys.exit(0 if bien else 1)
