"""medirContinuo con el segundo k de Continuum Subtract de SASpro 2.2.2 (continuum_calibration.calibrate_pair) y
restarContinuo con la resta del otro k para comparar (9 dic 2026). El falso de calibrate_pair hace la fotometría de
estrellas brillantes con un k 6 % más alto (como si Gaia quitara las estrellas con emisión) y da k_galaxia. Casos:
los dos k salen con su diferencia; restarContinuo acepta los dos y da comparacion_k; un k que no sale de ninguno se
rechaza; sin el módulo, queda el propio con el error de SASpro. Uso: python sas/pruebas/continuo_k_sas.py"""
import os
import sys
import tempfile
import types
from dataclasses import dataclass, field
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="continuo_k_sas_")
os.environ["USERPROFILE"] = os.environ["HOME"] = _TMP

import numpy as np  # noqa: E402

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
import herramientas as H  # noqa: E402,F401
import multicapa as MC  # noqa: E402

K = 0.3


@dataclass
class Cal:
    k: float
    k_galaxy: float
    blur_nb: float = 0.4
    blur_bb: list = field(default_factory=lambda: [0.0])
    eps: float = 0.012
    info: dict = field(default_factory=dict)


LLAMADAS = []


def calibrate_pair(nb, bbs, line="Ha", header=None, curves=None, use_gaia=True, per_star=True, log=print):
    LLAMADAS.append({"line": line, "curves": curves, "per_star": per_star, "shape": nb.shape})
    return Cal(k=K * 1.06, k_galaxy=K * 1.15,
               info={"n_fit": 312, "n_usable": 340, "n_saturated": 12, "scatter_measured": 0.021, "k_measured": K * 1.06,
                     "align": [{"shift_px": 0.12}], "gaia": {"used": False, "why": "no plate solution"}})


def instalar(con_modulo):
    for n in ("setiastro", "setiastro.saspro", "setiastro.saspro.imageops"):
        sys.modules.setdefault(n, types.ModuleType(n))
    if con_modulo:
        m = types.ModuleType("setiastro.saspro.imageops.continuum_calibration")
        m.calibrate_pair = calibrate_pair
        m.load_curves = lambda *a, **k: None
        m.GENERIC_BANDS_NM = {"R": (600.0, 700.0), "G": (490.0, 575.0), "B": (400.0, 505.0)}
        sys.modules["setiastro.saspro.imageops.continuum_calibration"] = m
        sys.modules["setiastro.saspro.imageops"].continuum_calibration = m
    else:
        sys.modules["setiastro.saspro.imageops.continuum_calibration"] = None
        if hasattr(sys.modules["setiastro.saspro.imageops"], "continuum_calibration"):
            del sys.modules["setiastro.saspro.imageops"].continuum_calibration


def escena(h=500, w=700, semilla=4):
    rng = np.random.default_rng(semilla)
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    est = np.zeros((h, w), np.float32)
    for _ in range(500):
        y, x = rng.uniform(20, h - 20), rng.uniform(20, w - 20)
        est += float(np.exp(rng.uniform(np.log(0.02), np.log(0.4)))) * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / 3.4)
    neb = 0.05 * np.exp(-(((xx - 350) / 150.0) ** 2 + ((yy - 250) / 100.0) ** 2))
    C = np.stack([0.02 + est + rng.normal(0, 0.001, (h, w)) for _ in range(3)]).astype(np.float32)
    N = (0.01 + K * (C[0] - 0.02) + neb + rng.normal(0, 0.001, (h, w))).astype(np.float32)
    return N, C


def main():
    bien = True
    N, C = escena()
    instalar(True)
    app = F.App()
    ctx = F.Ctx(app)
    app.doc_manager.open_array(N, {}, "Ha")
    app.doc_manager.open_array(np.moveaxis(C, 0, -1), {}, "RGB")
    r = MC.medirContinuo(ctx, "Ha", "RGB")
    ks = r.get("k_saspro", {})
    print("propio", r["k"], "| SASpro", ks.get("k"), "galaxia", ks.get("k_galaxia"), "| dif", r["comparacion_k"])
    bien &= abs(r["k"] - K) < 0.01 and abs(ks["k"] - K * 1.06) < 1e-3 and ks["k_galaxia"] == round(K * 1.15, 4)
    bien &= abs(r["comparacion_k"]["diferencia_pct"] - 6) < 2.5 and LLAMADAS[-1]["line"] == "Ha"
    bien &= ks["estrellas"] == 312 and ks["gaia"]["usada"] is False and ks["alineado_px"] == [0.12]
    for k, fuente in ((r["k"], "propia"), (ks["k"], "saspro")):
        rr = MC.restarContinuo(ctx, "Ha", "RGB", k, nombre=f"Ha_CS_{fuente}")
        ck = rr.get("comparacion_k") or {}
        print("  resta con", fuente, {a: b for a, b in ck.items() if a != "nota"})
        bien &= set(ck) >= {"propia", "saspro"} and ck[fuente]["k"] == float(k)
    try:
        MC.restarContinuo(ctx, "Ha", "RGB", round(K * 1.5, 4))
        bien = False
    except RuntimeError as e:
        bien &= "no lo ha medido" in str(e)
    instalar(False)
    r = MC.medirContinuo(ctx, "Ha", "RGB")
    print("sin módulo:", r["k"], r["k_saspro"])
    bien &= "error" in r["k_saspro"] and "comparacion_k" not in r
    r = MC.medirContinuo(ctx, "Ha", "RGB", comparar=False)
    bien &= "k_saspro" not in r
    print("OK" if bien else "MAL")
    sys.exit(0 if bien else 1)


if __name__ == "__main__":
    main()
