"""Modo pantalla de combinarEstiradoCandidatos y la resta del continuo con estrellas en galaxias (3 dic 2026, vídeo de
Seti Astro de M31), con escenas sintéticas y el SASpro falso. Comprueba que:
- pantalla: sin recortar los negros de la capa el cielo sube mucho y no cumple; con el negro elegido sube ≤ 1 %, la
  nebulosa gana en rojo, el croma ×2 da más color al objeto que ×1, la vista no cambia, recomienda una que cumple y
  aplicarCandidato la pone; con el RGB lineal se niega; con 'ha' y tipo galaxia salen la mezcla de Bernhard y la pantalla;
- resta del continuo en una galaxia con regiones HII puntuales: la resta con estrellas encuentra los nudos; si el
  separador de estrellas se los lleva, sin_estrellas los da por perdidos y recomienda con estrellas; si los respeta,
  recomienda sin estrellas; con nombres starless en una galaxia avisa; sin nudos (nebulosa), recomienda sin estrellas.
Uso: python sas/pruebas/pantalla_continuo.py"""
import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="pantalla_continuo_")
os.environ["USERPROFILE"] = os.environ["HOME"] = _TMP

import numpy as np  # noqa: E402

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
import herramientas as H  # noqa: E402
import medidas as M  # noqa: E402
import multicapa as MC  # noqa: E402
import nudos_hii as NH  # noqa: E402
import pantalla_nb as PN  # noqa: E402

K = 0.3


def _gauss(yy, xx, y, x, s):
    return np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * s * s))


def galaxia_lineal(h=500, w=800, semilla=5, nudos=40):
    """Continuo RGB lineal (galaxia + 400 estrellas) y Hα = k·R + nudos HII puntuales. Devuelve las capas con y sin
    estrellas: el Hα sin estrellas «come» los nudos (como StarNet con las HII lejanas) y otra versión que los respeta."""
    rng = np.random.default_rng(semilla)
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    re_ = np.hypot((xx - w / 2) / (w * 0.32), (yy - h / 2) / (h * 0.18))
    disco = 0.25 * np.exp(-3 * re_)
    est = np.zeros((h, w), np.float32)
    for _ in range(400):
        y, x = rng.uniform(15, h - 15), rng.uniform(15, w - 15)
        est += float(np.exp(rng.uniform(np.log(0.02), np.log(0.4)))) * _gauss(yy, xx, y, x, 1.3)
    kn = np.zeros((h, w), np.float32)
    n = 0
    while n < nudos:
        y, x = rng.uniform(20, h - 20), rng.uniform(20, w - 20)
        if np.hypot((x - w / 2) / (w * 0.32), (y - h / 2) / (h * 0.18)) < 0.9:
            kn += float(rng.uniform(0.04, 0.12)) * _gauss(yy, xx, y, x, 1.2)
            n += 1
    ruido = [rng.normal(0, 0.002, (h, w)).astype(np.float32) for _ in range(4)]
    col = (1.0, 0.9, 0.75)
    C_sin = np.stack([0.02 + c * disco + ruido[i] for i, c in enumerate(col)]).astype(np.float32)
    C = (C_sin + est[None]).astype(np.float32)
    base = 0.01 + K * (C_sin[0] - 0.02) + ruido[3]
    NB = (base + K * est + kn).astype(np.float32)
    NB_sin_come = base.astype(np.float32)
    NB_sin_respeta = (base + kn).astype(np.float32)
    return C, C_sin, NB, NB_sin_come, NB_sin_respeta


def escena_estirada(h=500, w=800, semilla=8):
    """RGB estirado y sin estrellas (galaxia blanco-azulada sobre cielo 0,10) y HOO sin continuo estirada, con su fondo
    (~0,10, el que aclara el cielo en pantalla), nudos de Hα en el disco y un poco de OIII."""
    rng = np.random.default_rng(semilla)
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    re_ = np.hypot((xx - w / 2) / (w * 0.30), (yy - h / 2) / (h * 0.17))
    disco = np.exp(-2.2 * re_)
    rgb = np.stack([0.10 + 0.50 * c * disco + rng.normal(0, 0.006, (h, w)) for c in (0.93, 0.97, 1.0)])
    kn = np.zeros((h, w), np.float32)
    for _ in range(60):
        y, x = rng.uniform(20, h - 20), rng.uniform(20, w - 20)
        if np.hypot((x - w / 2) / (w * 0.30), (y - h / 2) / (h * 0.17)) < 0.9:
            kn += float(rng.uniform(0.25, 0.5)) * _gauss(yy, xx, y, x, 2.0)
    ha = 0.10 + 0.15 * disco + kn + rng.normal(0, 0.008, (h, w))
    oi = 0.10 + 0.05 * disco + rng.normal(0, 0.008, (h, w))
    pal = np.stack([ha, oi, oi])
    return (np.clip(rgb, 0, 1).astype(np.float32), np.clip(pal, 0, 1).astype(np.float32),
            np.clip(ha, 0, 1).astype(np.float32), np.clip(oi, 0, 1).astype(np.float32))


def abrir(vistas):
    app = F.App()
    ctx = F.Ctx(app)
    d = None
    for nombre, a in vistas.items():
        img = np.moveaxis(a, 0, -1) if a.ndim == 3 else a
        d = app.doc_manager.open_array(np.ascontiguousarray(img), {"file_path": str(Path(_TMP) / f"{nombre}.fits")},
                                       nombre)
    return app, ctx, d


def prueba_pantalla(fallos):
    rgb, pal, ha, oi = escena_estirada()

    # se niega con el RGB lineal
    app, ctx, d = abrir({"paleta": pal, "rgb": rgb * 0.08})
    try:
        MC.combinarEstiradoCandidatos(ctx, paleta="paleta", vista="rgb", tipo="galaxia")
        fallos.append("pantalla: con el RGB lineal no se ha negado")
    except RuntimeError as e:
        print("RGB lineal ->", str(e)[:90])

    app, ctx, d = abrir({"paleta": pal, "rgb": rgb})
    h0 = M.huella(d.image)
    r = MC.combinarEstiradoCandidatos(ctx, paleta="paleta", vista="rgb", tipo="galaxia")
    print("pantalla:", r["pantalla"])
    if M.huella(d.image) != h0:
        fallos.append("pantalla: la vista ha cambiado")
    c = r["candidatos"]
    if len(c) != 4 or not all("pantalla" in x for x in c):
        fallos.append(f"pantalla: {len(c)} candidatos (esperados 4 de pantalla: sin recortar y ×1/×1,5/×2)")
    for x in c:
        m = x["metricas"]
        print(f"{x['id']:14} {x['metodo'][:62]:62} cielo +{m['cielo_sube_pct']} % Hα +{m['nebulosa_halfa_ganada_pct']} % "
              f"ruido ×{m['ruido_cielo_x']} croma {m['croma_objeto']} tono {m['tono_objeto']} "
              f"{'NO: ' + '; '.join(x['no_cumple']) if x['no_cumple'] else ''}")
    sin = [x for x in c if x["pantalla"]["negro"] == 0]
    con = {x["pantalla"]["croma"]: x for x in c if x["pantalla"]["negro"] > 0}
    if not sin or sin[0]["metricas"]["cielo_sube_pct"] < 10 or not any("cielo" in t for t in sin[0]["no_cumple"]):
        fallos.append("pantalla: sin recortar negros el cielo debería subir mucho y no cumplir")
    for s, x in con.items():
        if x["metricas"]["cielo_sube_pct"] > 1.05:
            fallos.append(f"pantalla ×{s}: el cielo sube {x['metricas']['cielo_sube_pct']} % (> 1 %)")
        if x["metricas"]["nebulosa_halfa_ganada_pct"] < 5:
            fallos.append(f"pantalla ×{s}: la nebulosa sólo gana {x['metricas']['nebulosa_halfa_ganada_pct']} %")
    if set(con) != {1.0, 1.5, 2.0}:
        fallos.append(f"pantalla: cromas {sorted(con)}")
    elif not con[2.0]["metricas"]["croma_objeto"] > con[1.0]["metricas"]["croma_objeto"]:
        fallos.append("pantalla: el croma ×2 no da más color al objeto que ×1")
    if not r["recomendado"] or r["recomendado"] not in [x["id"] for x in con.values() if not x["no_cumple"]]:
        fallos.append(f"pantalla: recomendado {r['recomendado']} ({r['motivo']})")
    else:
        H.aplicarCandidato(ctx, r["recomendado"], vista="rgb")
        if M.huella(d.image) == h0:
            fallos.append("pantalla: aplicarCandidato no cambió la vista")

    # con 'ha' y 'oiii' mono en una galaxia: mezcla de Bernhard + pantalla HOO
    app, ctx, d = abrir({"Ha": ha, "OIII": oi, "rgb": rgb})
    r = MC.combinarEstiradoCandidatos(ctx, ha="Ha", oiii="OIII", vista="rgb", tipo="galaxia")
    np_ = sum("pantalla" in x for x in r["candidatos"])
    print(f"con ha+oiii: {len(r['candidatos'])} candidatos, {np_} de pantalla, emisión {r['pantalla']['emision']}")
    if np_ != 4 or len(r["candidatos"]) <= 4 or r["pantalla"]["emision"] != "HOO":
        fallos.append(f"ha+oiii en galaxia: {len(r['candidatos'])} candidatos, {np_} de pantalla")

    # el núcleo: el negro hallado deja el cielo en el tope
    z = M.zonas_objeto_cielo(rgb)
    b, sube_b, sube_0 = PN.negro_para_cielo(rgb, pal, z["cielo_px"], 1.0)
    if not (0.05 < b < 0.5 and sube_b <= 1.0 + 1e-6 and sube_0 > 10):
        fallos.append(f"negro_para_cielo: b {b}, sube {sube_b} %, sin recorte {sube_0} %")


def prueba_continuo(fallos):
    C, C_sin, NB, NB_come, NB_respeta = galaxia_lineal()

    # el núcleo: nudos y retención
    cs = NB - K * (C[0] - 0.02)
    lista = NH.nudos(cs, K * C[0], cont_bruto=C[0])
    print(f"nudos hallados: {len(lista)} (40 puestos)")
    if not 30 <= len(lista) <= 45:
        fallos.append(f"nudos: {len(lista)} (esperados ~40)")

    vistas = {"Ha": NB, "RGB": C, "Ha_starless": NB_come, "RGB_starless": C_sin}
    app, ctx, d = abrir(vistas)
    r = MC.restarContinuo(ctx, "Ha", "RGB", K, canal=0, forzar=True, tipo="galaxia",
                          sin_estrellas={"nb": "Ha_starless", "continuo": "RGB_starless"})
    ce = r.get("comparacion_estrellas") or {}
    print("galaxia, el separador se come los nudos:", ce)
    if ce.get("recomendado") != "con_estrellas" or (ce.get("perdidos_pct") or 0) < 80:
        fallos.append(f"galaxia (nudos comidos): {ce}")
    if "siguiente" not in r or "NO pases separarEstrellas" not in r["siguiente"]:
        fallos.append("galaxia: falta la nota de la mezcla (y de no usar el separador)")

    app, ctx, d = abrir({"Ha": NB, "RGB": C, "Ha_starless": NB_respeta, "RGB_starless": C_sin})
    r = MC.restarContinuo(ctx, "Ha", "RGB", K, canal=0, forzar=True, tipo="galaxia",
                          sin_estrellas={"nb": "Ha_starless", "continuo": "RGB_starless"})
    ce = r.get("comparacion_estrellas") or {}
    print("galaxia, el separador respeta los nudos:", ce)
    if ce.get("recomendado") != "sin_estrellas" or (ce.get("retenido_mediana_pct") or 0) < 90:
        fallos.append(f"galaxia (nudos respetados): {ce}")

    app, ctx, d = abrir(vistas)
    r = MC.restarContinuo(ctx, "Ha_starless", "RGB_starless", K, canal=0, forzar=True, tipo="galaxia")
    print("galaxia restada sin estrellas:", r.get("avisos"))
    if not any("SIN estrellas" in a for a in r.get("avisos", [])):
        fallos.append("galaxia con capas starless: sin aviso")

    # nebulosa sin nudos compactos: cualquiera vale, mejor sin estrellas
    C2, C2_sin, NB2, NB2_sin, _ = galaxia_lineal(semilla=9, nudos=0)
    app, ctx, d = abrir({"Ha": NB2, "RGB": C2, "Ha_s": NB2_sin, "RGB_s": C2_sin})
    r = MC.restarContinuo(ctx, "Ha", "RGB", K, canal=0, forzar=True, tipo="nebulosa",
                          sin_estrellas={"nb": "Ha_s", "continuo": "RGB_s"})
    ce = r.get("comparacion_estrellas") or {}
    print("sin nudos:", ce.get("nudos"), ce.get("recomendado"))
    if ce.get("recomendado") != "sin_estrellas" or ce.get("nudos", 99) >= 10:
        fallos.append(f"sin nudos: {ce}")


def main():
    fallos = []
    prueba_pantalla(fallos)
    prueba_continuo(fallos)
    print("\n".join(fallos) if fallos else "OK")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
