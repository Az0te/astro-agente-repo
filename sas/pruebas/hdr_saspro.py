"""componerHDR con metodo='comparar': la HDR propia frente a HDR Composition de SASpro (2.1.2, 1 dic 2026).
El falso de compose_hdr imita el de SASpro (base la larga, ajuste lineal larga ≈ a·corta + b en lo no saturado,
máscara que crece hacia fuera, reescalado si el pico pasa de 1). Casos: los dos van y se comparan con las dos vistas
abiertas (HDR y HDR_sas); la larga con un pedestal que la corta no tiene; razón larga/corta distinta por canal (mono
con rueda, cada filtro de otra noche: B33 60/30 s), con la razón medida con apertura según la FWHM; y sin el módulo de SASpro, queda la propia y se dice por qué.
Uso: python sas/pruebas/hdr_saspro.py"""
import sys
import types
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
import herramientas as H  # noqa: E402
import multicapa as MC  # noqa: E402
import medidas as M  # noqa: E402


def masters(semilla=5, h=700, w=900, pedestal_larga=0.0, razones=(2.0, 2.0, 2.0)):
    """Corta (60 s) y larga (120 s = 2 × corta + pedestal), con un núcleo de galaxia y estrellas que saturan en la larga
    (meseta a 0,92 por canal, como con normalización local)."""
    rng = np.random.default_rng(semilla)
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    base = 0.012 + 0.12 * np.exp(-(((xx - 450) / 160.0) ** 2 + ((yy - 350) / 70.0) ** 2))
    base += 0.40 * np.exp(-(((xx - 450) / 14.0) ** 2 + ((yy - 350) / 10.0) ** 2))        # núcleo
    for _ in range(260):
        x, y, f = rng.integers(15, w - 15), rng.integers(15, h - 15), rng.uniform(0.01, 0.6)
        base += f * np.exp(-(((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.6 ** 2)))
    color = np.array([1.0, 0.92, 0.8], np.float32)[:, None, None]
    corta = base[None] * color
    larga = np.asarray(razones, np.float32)[:, None, None] * corta + pedestal_larga
    corta = corta + rng.normal(0, 0.0025, corta.shape)
    larga = larga + rng.normal(0, 0.0035, larga.shape)
    return np.clip(larga, 0, 0.92).astype(np.float32), np.clip(corta, 0, 1).astype(np.float32)


def compose_hdr_falso(images, threshold=0.8, growth=1, smoothness=7.0, names=None, exposures=None, auto_order=True):
    from scipy.ndimage import binary_dilation, distance_transform_edt
    L, C = (np.asarray(x, np.float32) for x in images)
    sat = (L >= threshold).any(axis=-1)
    core = binary_dilation(sat, iterations=int(growth)) if growth else sat
    mask = np.clip(1 - distance_transform_edt(~core) / max(float(smoothness), 1e-6), 0, 1).astype(np.float32)
    ok = (mask == 0) & (L.max(axis=-1) < threshold) & (C.max(axis=-1) > 0.05)
    out, scales, offsets = L.copy(), [], []
    for c in range(L.shape[-1]):
        a, b = np.polyfit(C[..., c][ok], L[..., c][ok], 1)
        scales.append(float(a)), offsets.append(float(b))
        out[..., c] = (1 - mask) * L[..., c] + mask * (a * C[..., c] + b)
    steps = [{"name": names[1], "scales": scales, "offsets": offsets, "replaced": 100.0 * float((mask > 0.5).mean()),
              "order": [0, 1], "order_names": list(names), "measured": True}]
    pico = float(out.max())
    if pico > 1:
        out /= pico
        steps[0]["rescaled_by"] = pico
    return out, mask, steps


class HDRCompositionError(ValueError):
    def __init__(self, msg="", *, retry_threshold=None):
        super().__init__(msg)
        self.retry_threshold = retry_threshold


PIDE = {}                # SASpro 2.2.2: con un umbral por debajo de éste no puede medir la escala y propone éste


def compose_hdr_222(images, threshold=0.8, **kw):
    if "umbral" in PIDE and threshold < PIDE["umbral"]:
        PIDE.setdefault("vistos", []).append(threshold)
        raise HDRCompositionError("Could not measure a scale factor. Raise the threshold to "
                                  f"{PIDE['umbral']:.2f}", retry_threshold=PIDE.get("propone"))
    PIDE.setdefault("vistos", []).append(threshold)
    out, mask, steps = compose_hdr_falso(images, threshold=threshold, **kw)
    steps[0].update(params={"threshold": threshold, "growth": kw.get("growth", 1),
                            "smoothness": kw.get("smoothness", 7.0)},
                    clipped_px=int((np.asarray(images[0]) >= threshold).any(axis=-1).sum()),
                    aperture=(5.5, (8.0, 12.0), 3.7))
    return out, mask, steps


def instalar_falso(con_modulo):
    sys.modules.pop("setiastro.saspro.hdr_composition", None)
    if con_modulo:
        m = types.ModuleType("setiastro.saspro.hdr_composition")
        m.compose_hdr = compose_hdr_222
        m.HDRCompositionError = HDRCompositionError
        sys.modules["setiastro.saspro.hdr_composition"] = m
    else:
        sys.modules["setiastro.saspro.hdr_composition"] = None          # import → ImportError


def caso(nombre, con_modulo, pedestal=0.0, razones=(2.0, 2.0, 2.0)):
    instalar_falso(con_modulo)
    app = F.App()
    ctx = F.Ctx(app)
    L, C = masters(pedestal_larga=pedestal, razones=razones)
    for vista, img, exp in (("M_120s", L, 120.0), ("M_60s", C, 60.0)):
        app.doc_manager.open_array(np.moveaxis(img, 0, -1), {"original_header": {"EXPTIME": exp}}, vista)
    r = MC.componerHDR(ctx, "M_120s", "M_60s")
    abiertas = sorted(H._nombre(x) for x in H._docs(ctx))
    print(nombre, "recomendado:", r["recomendado"], "|", r["motivo"][:200])
    for k in ("propia", "saspro"):
        print(f"   {k:7}:", r[k].get("medidas") or r[k].get("error"))
    print("   vistas:", abiertas)
    return r, abiertas


bien = True
r, abiertas = caso("con_saspro", True)
bien &= "HDR" in abiertas and "HDR_sas" in abiertas
bien &= r["recomendado"] in ("propia", "saspro") and r["saspro"]["medidas"]["px_sobre_1_pct"] == 0
bien &= abs(r["saspro"]["escalas_corta_a_larga"][0] - 2.0) < 0.1 and abs(r["propia"]["razon_larga_corta"] - 2.0) < 0.1
bien &= all(abs(r[k]["medidas"].get("costura_pct", 99)) < 3 for k in ("propia", "saspro"))
# costura en el anillo común (el mismo para las dos) y, aparte, la del borde de la máscara de cada una
ac = [r[k]["medidas"].get("costura_px") or 0 for k in ("propia", "saspro")]
bien &= ac[0] == ac[1] > 1000
bien &= all("costura_mascara_pct" in r[k]["medidas"] and abs(r[k]["medidas"].get("costura_lejana_pct", 99)) < 3
            for k in ("propia", "saspro"))
# apertura según la FWHM (estrellas de σ 1,6 px: FWHM ≈ 3,8, radio ≈ 11 px), no los 4 px fijos
print("   FWHM:", r["propia"].get("fwhm_px"), "apertura:", r["propia"].get("apertura_px"))
bien &= 3.0 < (r["propia"].get("fwhm_px") or 0) < 4.8 and 9 < (r["propia"].get("apertura_px") or 0) < 15
r, _ = caso("pedestal", True, pedestal=0.02)
bien &= all(abs(r[k]["medidas"].get("costura_pct", 99)) < 3 for k in ("propia", "saspro"))
r, _ = caso("razon_por_canal", True, razones=(1.6, 2.4, 2.0))
rp = r["propia"]["razon_por_canal"]
print("   razón por canal (propia):", rp, "costura por canal:", r["propia"]["medidas"].get("costura_por_canal_pct"))
bien &= all(abs(a - b) < 0.1 for a, b in zip(rp, (1.6, 2.4, 2.0)))
bien &= abs(r["propia"]["medidas"].get("costura_pct", 99)) < 3 and len(r["propia"]["medidas"]["costura_por_canal_pct"]) == 3
# regla: el fallo grave (> 5 %) se mira en el borde de la máscara de cada una; el anillo común (alas de las estrellas,
# M31: +40 % con cualquier escala) sólo compara las dos
base = {"px_sobre_1_pct": 0, "nucleo_desvio_corta_pct": 0, "nucleo_meseta_pct": 0}
pr = {"vista": "HDR", "medidas": {**base, "costura_pct": 41.8, "costura_mascara_pct": 1.0}}
sa = {"vista": "HDR_sas", "medidas": {**base, "costura_pct": 44.4, "costura_mascara_pct": 8.9}}
rec, por = MC._recomendar_hdr(pr, sa)
print("   regla:", rec, "|", por[:120])
bien &= rec == "propia" and "las dos fallan" not in por and "borde de su máscara" in por
sa["medidas"].update(costura_pct=40.7, costura_mascara_pct=4.1)
rec, por = MC._recomendar_hdr(pr, sa)
print("   regla:", rec, "|", por[:120])
bien &= rec == "saspro" and "anillo común" in por
# las dos pasan del 5 % en el borde de su máscara: gana la de menos costura (borde y luego anillo común) si su ruido
# 4–32 px no es peor; antes quedaba la propia sin más. Cifras de IC 63 (2 dic 2026, SASpro 2.1.3).
ic63 = lambda cm, ca, cl, rd: {"vista": "x", "medidas": {**base, "costura_mascara_pct": cm, "costura_pct": ca,
                                                         "costura_lejana_pct": cl, "ruido_anillos": {"media_4_32": rd}}}
rec, por = MC._recomendar_hdr(ic63(6.47, 29.13, 6.85, 1.0), ic63(5.11, 26.38, 4.57, 1.0))
print("   IC 63:", rec, "|", por[:220])
bien &= rec == "saspro" and "las dos fallan" in por and "borde de su máscara" in por
rec, por = MC._recomendar_hdr(ic63(6.47, 29.13, 6.85, 1.0), ic63(5.11, 26.38, 4.57, 1.2))   # SASpro más ruido
print("   IC 63 + ruido:", rec, "|", por[-160:])
bien &= rec == "propia" and "ruido" in por
rec, por = MC._recomendar_hdr(ic63(6.2, 29.13, 6, 1.0), ic63(6.0, 26.38, 6, 1.0))           # borde empata → anillo
bien &= rec == "saspro" and "anillo común" in por
rec, por = MC._recomendar_hdr(ic63(6.0, 26.5, 6, 1.0), ic63(5.9, 26.0, 6, 1.0))             # empate en todo
bien &= rec == "propia" and "empatan" in por
p2 = ic63(9.0, 30, 6, 1.0)
s2 = ic63(5.5, 26, 6, 1.0)
s2["medidas"]["px_sobre_1_pct"], s2["medidas"]["maximo"] = 0.5, 1.3                         # otro fallo, no de costura
rec, por = MC._recomendar_hdr(p2, s2)
print("   SASpro > 1:", rec, "|", por[-120:])
bien &= rec == "propia"
# 2.2.2: HDRCompositionError con retry_threshold → un reintento con ése (más alto), y lo dice; parámetros, píxeles
# saturados y apertura en el informe. Si propone uno más bajo (o ninguno), no se reintenta: error y queda la propia.
PIDE.update(umbral=0.85, propone=0.86)
r, abiertas = caso("reintento", True)
sa = r["saspro"]
print("   reintento:", sa.get("reintento"), sa.get("parametros_sas"), sa.get("pixeles_saturados"), sa.get("apertura_px"))
bien &= sa.get("reintento", {}).get("umbral_usado") == 0.86 and PIDE["vistos"][-1] == 0.86 and "HDR_sas" in abiertas
bien &= sa["parametros_sas"]["threshold"] == 0.86 and sa["pixeles_saturados"] > 0 and sa["apertura_px"]["r"] == 5.5
PIDE.clear()
PIDE.update(umbral=0.85, propone=0.5)
r, abiertas = caso("propone_mas_bajo", True)
print("   más bajo:", r["saspro"].get("error", "")[:120])
bien &= "HDR_sas" not in abiertas and r["recomendado"] == "propia" and len(PIDE["vistos"]) == 1
PIDE.clear()
r, abiertas = caso("sin_modulo", False)
bien &= r["recomendado"] == "propia" and "no se ha podido usar" in r["motivo"] and "HDR_sas" not in abiertas
print("OK" if bien else "MAL")
sys.exit(0 if bien else 1)
