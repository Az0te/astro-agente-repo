"""calibrarColor(comparar=true) (9 dic 2026): White Balance por estrellas, la espectrofotométrica propia, SPCC y SSSC
de SASpro (sin ventana desde la 2.1.3) como candidatos, juzgados con la mitad de estrellas que la propia no usa.
Falsos: la medida (_medir_color: las ganancias que faltan son el color medio de las «estrellas» respecto al verde) y
SPCC/SSSC (multiplican los canales con un error conocido: SPCC 1 %, SSSC 6 %). La vista no cambia y aplicarCandidato
pone el elegido. Uso: python sas/pruebas/color_candidatos.py"""
import sys
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
import herramientas as H  # noqa: E402
import color_espectral as CE  # noqa: E402
import medidas as M  # noqa: E402

DOMINANTE = np.array([1.25, 1.0, 0.8], np.float32)       # la imagen: R ×1,25 y B ×0,8 de más


def imagen(h=500, w=700, semilla=3):
    rng = np.random.default_rng(semilla)
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    base = np.full((h, w), 0.02, np.float32)
    for _ in range(300):
        x, y, f = rng.integers(10, w - 10), rng.integers(10, h - 10), rng.uniform(0.02, 0.2)
        base += f * np.exp(-(((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.5 ** 2)))
    rgb = base[..., None] * DOMINANTE + rng.normal(0, 0.0008, (h, w, 3))
    return np.clip(rgb, 0, 1).astype(np.float32)


def medir_falso(q, cab, wcs, fil, sensor, lp, blanco, g_max=14.5, g_min=7.0, min_estrellas=50, max_estrellas=1500,
                mitad=None):
    est = q[1] > np.percentile(q[1], 99.5)
    cie = np.median(q.reshape(3, -1), axis=1)
    f = [float(np.mean(q[k][est]) - cie[k]) for k in range(3)]
    return {"_g": (f[1] / f[0], f[1] / f[2]), "no_cumple": [], "dispersion_estrella_pct": [1.0, 0.0, 1.0],
            "usadas": 150, "filtros": list(fil)}


ERROR = {"sfcc": 1.01, "sssc": 1.06}


def run_command(ctx, cid, preset, target_doc=None):
    d = target_doc
    if cid in ERROR:
        assert preset["r_filter"] == "SONY_COLOR_SENSOR_R-UVIRCUT", preset
        assert ("sensor" in preset) == (cid == "sfcc"), preset
        # 27 dic 2026: las curvas OSC ya llevan la QE; la SPCC con el sensor plano, no con el IMX571 otra vez.
        assert cid != "sfcc" or preset["sensor"] == CE.SENSOR_PLANO, preset
        g = (1.0 / DOMINANTE) * np.array([ERROR[cid], 1.0, 1.0], np.float32)
        d.apply_edit(np.clip(d.image * g, 0, 1), step_name=cid)
        return None
    if cid == "white_balance":           # por estrellas: R y B ×1,03 de error
        g = (1.0 / DOMINANTE) * np.array([1.03, 1.0, 1.03], np.float32)
        d.apply_edit(np.clip(d.image * g, 0, 1), step_name=cid)
        return None
    return F.run_command(ctx, cid, preset, target_doc)


def main():
    CE._medir_color = medir_falso
    CE._wcs = lambda d: None
    app = F.App()
    ctx = F.Ctx(app)
    ctx.run_command = lambda cid, preset=None, **kw: run_command(ctx, cid, dict(preset or {}), **kw)
    img = imagen()
    meta = {"original_header": {**F.WCS_RESUELTA(img.shape[1], img.shape[0]), "BAYERPAT": "RGGB",
                                "NAXIS1": img.shape[1], "NAXIS2": img.shape[0]}}
    d = app.doc_manager.open_array(img, meta, "master")
    h0 = M.huella(d.image)
    r = H.calibrarColor(ctx, "master", comparar=True)
    assert M.huella(d.image) == h0, "la vista ha cambiado"
    assert not r["errores"], r["errores"]
    por = {x["proceso"]: x for x in r["candidatos"]}
    assert set(por) == {"white_balance", "espectral_propia", "sfcc", "sssc"}, list(por)
    for k, x in por.items():
        print(f"{k:17s} residuo {x['metricas']['residuo_pct']:6.2f} %  no_cumple {x['no_cumple']}")
    assert abs(por["sssc"]["metricas"]["residuo_pct"] - 5.66) < 0.5, por["sssc"]["metricas"]
    assert por["espectral_propia"]["metricas"]["residuo_pct"] < 0.2
    assert r["recomendado"] == por["espectral_propia"]["id"], r["recomendado"]
    assert r["antes"]["residuo_pct"] > 20
    H.aplicarCandidato(ctx, r["recomendado"], "master")
    assert M.huella(d.image) != h0
    print("OK:", r["motivo"])
    # Sin resolver: error claro.
    d2 = app.doc_manager.open_array(img, {}, "sin_wcs")
    try:
        H.calibrarColor(ctx, "sin_wcs", comparar=True)
        raise AssertionError("debía pedir la astrometría")
    except RuntimeError as e:
        msg = str(e)
    assert "resolverAstrometria" in msg, msg
    print("OK sin astrometría:", msg[:90])
    assert "sfcc" in H.PROCESOS and "sssc" in H.PROCESOS
    # Cadena OSC: sensor plano y aviso; mono: el IMX571.
    assert r["cadena"]["sensor"] == CE.SENSOR_PLANO and "QE" in r.get("aviso", ""), (r["cadena"], r.get("aviso"))
    osc = CE.CADENAS["osc"]
    assert CE.sensor_de_cadena(osc, "IMX571")[0] is None and CE.sensor_de_cadena(osc, "IMX571")[1]
    assert CE.sensor_de_cadena(CE.CADENAS["astrodon_e"], "IMX571") == ("IMX571", None)
    assert CE.es_cadena_osc(CE.CADENAS["osc_antlia_triband"]) and not CE.es_cadena_osc(CE.CADENAS["astrodon_e"])
    # Preset de SASpro: osc_camera sólo desde la 2.3.5; con filtros mono, "" (que no se quede la cámara guardada).
    pre = {"r_filter": "x"}
    viejo = H._sas_al_menos
    try:
        H._sas_al_menos = lambda *a: False
        p = H._preset_cadena_sas(pre, osc, None)
        assert p["sensor"] == CE.SENSOR_PLANO and "osc_camera" not in p, p
        H._sas_al_menos = lambda *a: True
        p = H._preset_cadena_sas(pre, CE.CADENAS["astrodon_e"], "IMX571")
        assert p["sensor"] == "IMX571" and p["osc_camera"] == "", p
        CE._CACHE["osc"] = {"Generic Sony colour CMOS, UV/IR cut": tuple(osc)}
        p = H._preset_cadena_sas(pre, osc, None)
        assert p["osc_camera"] == "Generic Sony colour CMOS, UV/IR cut", p
    finally:
        H._sas_al_menos = viejo
        CE._CACHE.pop("osc", None)
    print("OK cadena OSC: sensor plano, osc_camera desde la 2.3.5")


if __name__ == "__main__":
    main()
