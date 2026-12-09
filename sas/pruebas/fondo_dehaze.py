"""fondoCandidatos con el Dehaze de Texture Clarity (SASpro 2.2.2) como candidatos: Amount 0,2, 0,4 y 0,6, medidos
como los demás (cielo, señal y contraste del objeto sobre el cielo, color del objeto, recortes). El falso de
texture_clarity_headless repite la curva de SASpro: pedestal = Amount × p10 de la luminancia, pie softplus de ancho
pedestal/4, reestirado a 1 y +30 % × Amount de croma. Uso: python sas/pruebas/fondo_dehaze.py"""
import sys
import types
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
import herramientas as H  # noqa: E402


def dehaze(doc, dehaze_amount=0.0, **kw):
    src = np.clip(np.asarray(doc.image, np.float32), 0, 1)
    L = 0.2126 * src[..., 0] + 0.7152 * src[..., 1] + 0.0722 * src[..., 2]
    s = L[L > 0]
    h = min(1.0, dehaze_amount) * float(np.percentile(s, 10))
    w = 0.25 * h
    s0, s1 = w * np.logaddexp(0, -h / w), w * np.logaddexp(0, (1 - h) / w)
    Lo = np.clip((w * np.logaddexp(0, (L - h) / w) - s0) / (s1 - s0), 0, 1)
    k = 0.30 * min(1.0, dehaze_amount)
    out = src * (Lo / (L + 1e-7))[..., None] * (1 + k) - k * Lo[..., None]
    doc.apply_edit(np.clip(out, 0, 1).astype(np.float32), metadata={}, step_name="Texture and Clarity")


def imagen(cielo=(0.10, 0.10, 0.10)):
    rng = np.random.default_rng(1)
    h, w = 600, 900
    yy, xx = np.mgrid[:h, :w]
    neb = np.exp(-(((xx - 450) / 220.0) ** 2 + ((yy - 330) / 140.0) ** 2))
    p = np.empty((h, w, 3), np.float32)
    for k, (c, a) in enumerate(zip(cielo, (0.30, 0.18, 0.15))):
        p[..., k] = c + a * neb + rng.normal(0, 0.006, (h, w))
    return np.clip(p, 0, 1)


def main():
    m = types.ModuleType("setiastro.saspro.texture_clarity")
    m.texture_clarity_headless = dehaze
    for n in ("setiastro", "setiastro.saspro"):
        sys.modules.setdefault(n, types.ModuleType(n))
    sys.modules["setiastro.saspro.texture_clarity"] = m
    app = F.App()
    ctx = F.Ctx(app)
    d = app.doc_manager.open_array(imagen(), {}, "neb")
    h0 = d.image.copy()
    r = H.fondoCandidatos(ctx, vista="neb")
    assert np.array_equal(d.image, h0), "la vista ha cambiado"
    dh = [x for x in r["candidatos"] if x["metodo"].startswith("Dehaze")]
    assert [x["preset"]["dehaze_amount"] for x in dh] == [0.2, 0.4, 0.6], [x.get("preset") for x in dh]
    for x in dh:
        mm = x["metricas"]
        print(f"{x['metodo']:28s} cielo {mm['cielo']:.4f} contraste ×{mm['contraste_objeto_x']} "
              f"R/G sobre cielo ×{mm['objeto_rg_sobre_cielo_x']} ceros +{mm['ceros_nuevos_pct']} % {x['no_cumple']}")
    c = [x["metricas"]["cielo"] for x in dh]
    assert c[0] > c[1] > c[2] and c[0] < 0.1, c                       # más Amount, cielo más oscuro
    assert all(x["metricas"]["contraste_objeto_x"] > 1.0 for x in dh)
    assert all(x["metricas"]["ceros_nuevos_pct"] < 0.5 for x in dh)    # pie suave: no recorta
    print("recomendado:", r["recomendado"], "|", r["motivo"][:100])
    # sin dehaze, no salen; con cometa, tampoco
    r2 = H.fondoCandidatos(ctx, vista="neb", dehaze=False)
    assert not any(x["metodo"].startswith("Dehaze") for x in r2["candidatos"])
    # lineal: se niega antes de probar nada
    app.doc_manager.open_array(imagen((0.001, 0.001, 0.001)) * 0.02, {}, "lineal")
    try:
        H.fondoCandidatos(ctx, vista="lineal")
        raise AssertionError("debía negarse en lineal")
    except RuntimeError as e:
        assert "lineal" in str(e)
    print("OK")


if __name__ == "__main__":
    main()
