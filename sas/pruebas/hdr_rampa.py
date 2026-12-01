"""componerHDR con rampa='auto' (1 dic 2026): r = ruido del cielo (paso alto) de la corta escalada / el de la larga.
Con una corta tan ruidosa como la larga una vez escalada (r ≈ 1) elige la rampa ancha (crecer ≈ 6 FWHM en las dos); con
la corta 3× más ruidosa (r ≈ 3), la estrecha (crecer 3 en las dos). Además: crecer dado a mano deja
la máscara de antes, 'ancha'/'estrecha'/número a mano, y la forma de la máscara por distancia.
Uso: python sas/pruebas/hdr_rampa.py"""
import sys
import types
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
import herramientas as H  # noqa: E402,F401  (antes que multicapa: import circular)
import multicapa as MC  # noqa: E402

GROWTH = []


def compose_hdr_falso(images, threshold=0.8, growth=1, smoothness=7.0, names=None, exposures=None, auto_order=True):
    """Lo justo de compose_hdr: apunta el growth que recibe y sustituye con a·corta (a por mínimos cuadrados)."""
    from scipy.ndimage import binary_dilation, distance_transform_edt
    GROWTH.append(int(growth))
    L, C = (np.asarray(x, np.float32) for x in images)
    sat = (L >= threshold).any(axis=-1)
    core = binary_dilation(sat, iterations=int(growth)) if growth else sat
    mask = np.clip(1 - distance_transform_edt(~core) / max(float(smoothness), 1e-6), 0, 1).astype(np.float32)
    ok = (mask == 0) & (C.max(axis=-1) > 0.05)
    out, scales = L.copy(), []
    for c in range(L.shape[-1]):
        a = float((L[..., c][ok] * C[..., c][ok]).sum() / (C[..., c][ok] ** 2).sum())
        scales.append(a)
        out[..., c] = (1 - mask) * L[..., c] + mask * a * C[..., c]
    pico = float(out.max())
    steps = [{"scales": scales, "offsets": [0.0] * len(scales), "order_names": list(names), "measured": True}]
    if pico > 1:
        out /= pico
        steps[0]["rescaled_by"] = pico
    return out, mask, steps


def masters(ruido_corta, semilla=7, h=700, w=900, razon=2.0, ruido_larga=0.004):
    """Larga = razon × corta, meseta a 0,92; estrellas gaussianas de σ 1,6 px (FWHM ≈ 3,8)."""
    rng = np.random.default_rng(semilla)
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    base = np.full((h, w), 0.012, np.float32)
    for _ in range(300):
        x, y, f = rng.integers(15, w - 15), rng.integers(15, h - 15), rng.uniform(0.01, 0.6)
        base += f * np.exp(-(((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.6 ** 2)))
    corta = base[None] * np.array([1.0, 0.92, 0.8], np.float32)[:, None, None]
    larga = razon * corta + rng.normal(0, ruido_larga, corta.shape)
    corta = corta + rng.normal(0, ruido_corta, corta.shape)
    return np.clip(larga, 0, 0.92).astype(np.float32), np.clip(corta, 0, 1).astype(np.float32)


def caso(nombre, ruido_corta, **kw):
    m = types.ModuleType("setiastro.saspro.hdr_composition")
    m.compose_hdr = compose_hdr_falso
    sys.modules["setiastro.saspro.hdr_composition"] = m
    GROWTH.clear()
    app = F.App()
    ctx = F.Ctx(app)
    L, C = masters(ruido_corta)
    for vista, img, exp in (("M_120s", L, 120.0), ("M_60s", C, 60.0)):
        app.doc_manager.open_array(np.moveaxis(img, 0, -1), {"original_header": {"EXPTIME": exp}}, vista)
    r = MC.componerHDR(ctx, "M_120s", "M_60s", **kw)
    ra = r["rampa"]
    print(f"{nombre:14} r {ra['r']} {ra['r_por_canal']} FWHM {ra['fwhm_larga_px']} → {ra['modo']}: SASpro crecer "
          f"{GROWTH} propia {r['propia'].get('mascara')} | {ra['motivo'][:90]}")
    return r, ra


bien = True
# corta escalada (×2) con el mismo ruido que la larga: r ≈ 1 → ancha, crecer ≈ 6 FWHM (≈ 23 px) en las dos
r, ra = caso("mismo_ruido", 0.002)
bien &= 0.8 < ra["r"] < 1.2 and ra["modo"] == "ancha" and 3.0 < ra["fwhm_larga_px"] < 4.6
bien &= GROWTH == [ra["crecer_sas"]] and 18 <= ra["crecer_sas"] <= 28
bien &= r["propia"]["mascara"] == {"tipo": "distancia", "crecer_px": ra["crecer_sas"], "rampa_px": 8}
bien &= "medidas" in r["propia"] and "medidas" in r["saspro"]
# corta 3× más ruidosa una vez escalada: r ≈ 3 → estrecha, crecer 3 en las dos
r, ra = caso("ruido_x3", 0.006)
bien &= 2.6 < ra["r"] < 3.4 and ra["modo"] == "estrecha" and GROWTH == [3]
mp = r["propia"]["mascara"]
bien &= mp == {"tipo": "distancia", "crecer_px": 3, "rampa_px": 8}
# el umbral se puede mover: con umbral_ruido 4 la de 3× pasa a ancha
r, ra = caso("umbral_4", 0.006, umbral_ruido=4.0)
bien &= ra["modo"] == "ancha"
# crecer a mano con rampa auto: la máscara de antes con ese crecer
r, ra = caso("crecer_mano", 0.006, crecer=5)
bien &= ra["modo"] == "manual" and GROWTH == [5] and r["propia"]["mascara"]["tipo"] == "dilatar_y_desenfocar"
# rampa a mano (gana a crecer)
r, ra = caso("ancha_mano", 0.006, rampa="ancha", crecer=5)
bien &= ra["modo"] == "ancha" and GROWTH[0] > 10
r, ra = caso("px_mano", 0.002, rampa=12)
bien &= ra["modo"] == "px" and GROWTH == [12] and r["propia"]["mascara"]["crecer_px"] == 12
# forma de la máscara por distancia: 1 hasta crecer, 0 desde crecer + ancho, smoothstep en medio
sat = np.zeros((101, 101), bool)
sat[50, 50] = True
w = MC._mascara_rampa(sat, 5, 8)
fila = w[50, 50:]
print("máscara:", np.round(fila[:16], 3).tolist())
bien &= fila[5] == 1.0 and fila[13] == 0.0 and 0.4 < fila[9] < 0.6 and np.all(np.diff(fila[:20]) <= 1e-6)
try:
    MC._elegir_rampa("rara", None, 8, 1.3, 1.0, 3.0)
    bien = False
except ValueError:
    pass
print("OK" if bien else "MAL")
sys.exit(0 if bien else 1)
