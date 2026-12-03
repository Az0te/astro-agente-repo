"""Modo pantalla de combinarEstiradoCandidatos y la resta del continuo con estrellas en galaxias de SirilAstroPilot
(3 dic 2026, vídeo de Seti Astro de M31), con el Siril falso y las mismas escenas que sas/pruebas/pantalla_continuo.py.
Comprueba que:
- pantalla: sin recortar los negros el cielo sube mucho y no cumple; con el negro de cada croma sube ≤ 1 %, la nebulosa
  gana en rojo, el croma ×2 da más color que ×1, la imagen cargada no cambia, recomienda una que cumple y aplicarCandidato
  la pone; con el RGB lineal se niega; con 'ha' y 'oiii' mono sale la pantalla HOO;
- restarContinuo: con sin_estrellas, si el separador se come los nudos HII recomienda con estrellas y si los respeta, sin
  estrellas; una galaxia restada con ficheros starless avisa; sin nudos (nebulosa), sin estrellas.
Uso: python siril/pruebas/pantalla_continuo.py"""
import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="pantalla_continuo_siril_")
os.environ["USERPROFILE"] = os.environ["HOME"] = _TMP
os.environ["SIRIL_FALSO_TAM"] = "800x500"

import numpy as np  # noqa: E402

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sirilpy  # noqa: E402
import herramientas  # noqa: E402,F401   primero, como el script de Siril (pasos importa herramientas)
import pasos as P  # noqa: E402
import multicapa as MC  # noqa: E402

K = 0.3


def _gauss(yy, xx, y, x, s):
    return np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * s * s))


def galaxia_lineal(h=500, w=800, semilla=5, nudos=40):
    """La de sas/pruebas/pantalla_continuo.py (no se importa: sus módulos se llaman igual que los de Siril)."""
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
    return C, C_sin, (base + K * est + kn).astype(np.float32), base.astype(np.float32), (base + kn).astype(np.float32)


def escena_estirada(h=500, w=800, semilla=8):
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


def siril_con(img):
    s = sirilpy.SirilInterface()
    s.img = np.ascontiguousarray(img[:, ::-1, :]).astype(np.float32)
    return s


def fichero(nombre, a):
    """Como la lee el Siril falso (np.load), de abajo arriba como un FITS."""
    ruta = Path(_TMP) / f"{nombre}.npy"
    np.save(ruta, np.ascontiguousarray(a[..., ::-1, :]).astype(np.float32))
    return str(ruta)


def prueba_pantalla(fallos):
    rgb, pal, ha, oi = escena_estirada()
    try:
        MC.combinarEstiradoCandidatos(siril_con(rgb * 0.08), paleta=fichero("pal", pal), tipo="galaxia")
        fallos.append("pantalla: con el RGB lineal no se ha negado")
    except RuntimeError as e:
        print("RGB lineal ->", str(e)[:90])

    s = siril_con(rgb)
    antes = s.img.copy()
    r = MC.combinarEstiradoCandidatos(s, paleta=fichero("pal", pal), tipo="galaxia")
    print("pantalla:", {k: v for k, v in r.items() if k not in ("candidatos", "leyenda", "galeria", "motivo")})
    if not np.array_equal(s.img, antes):
        fallos.append("pantalla: la imagen cargada ha cambiado")
    c = r["candidatos"]
    for x in c:
        m = x["metricas"]
        print(f"{x['id']:12} {x['metodo'][:62]:62} cielo +{m['cielo_sube_pct']} % R +{m['nebulosa_roja_ganada_pct']} % "
              f"B +{m['nebulosa_azul_ganada_pct']} % ruido ×{m['ruido_cielo_x']} croma {m['croma_objeto']} tono "
              f"{m['tono_objeto']} {'NO: ' + '; '.join(x['no_cumple']) if x['no_cumple'] else ''}")
    if len(c) != 4:
        fallos.append(f"pantalla: {len(c)} candidatos (esperados 4) {r['errores']}")
    sin = [x for x in c if x["negro"] == 0]
    con = {x["croma"]: x for x in c if x["negro"] > 0}
    if not sin or sin[0]["metricas"]["cielo_sube_pct"] < 10 or not any("cielo" in t for t in sin[0]["no_cumple"]):
        fallos.append("pantalla: sin recortar negros el cielo debería subir mucho y no cumplir")
    for k, x in con.items():
        if x["metricas"]["cielo_sube_pct"] > 1.05:
            fallos.append(f"pantalla ×{k}: el cielo sube {x['metricas']['cielo_sube_pct']} %")
        if x["metricas"]["nebulosa_roja_ganada_pct"] < 5:
            fallos.append(f"pantalla ×{k}: la nebulosa sólo gana {x['metricas']['nebulosa_roja_ganada_pct']} %")
    if set(con) != {1.0, 1.5, 2.0}:
        fallos.append(f"pantalla: cromas {sorted(con)}")
    elif not con[2.0]["metricas"]["croma_objeto"] > con[1.0]["metricas"]["croma_objeto"]:
        fallos.append("pantalla: el croma ×2 no da más color al objeto que ×1")
    print("recomendado:", r.get("recomendado"), "-", r.get("motivo"))
    if not r.get("recomendado") or r["recomendado"] not in [x["id"] for x in con.values() if not x["no_cumple"]]:
        fallos.append(f"pantalla: recomendado {r.get('recomendado')}")
    else:
        P.aplicarCandidato(s, r["recomendado"])
        if np.array_equal(s.img, antes):
            fallos.append("pantalla: aplicarCandidato no cambió la imagen")

    r = MC.combinarEstiradoCandidatos(siril_con(rgb), ha=fichero("Ha_e", ha), oiii=fichero("O_e", oi), tipo="galaxia")
    print("con ha+oiii:", r["emision"], len(r["candidatos"]), "candidatos", r["errores"])
    if r["emision"] != "HOO" or len(r["candidatos"]) != 4:
        fallos.append(f"ha+oiii: {r['emision']}, {len(r['candidatos'])} candidatos")


def prueba_continuo(fallos):
    C, C_sin, NB, NB_come, NB_respeta = galaxia_lineal()
    s = siril_con(C)
    f_nb, f_c = fichero("Ha", NB), fichero("RGB", C)
    f_cs = fichero("RGB_starless", C_sin)
    r = MC.restarContinuo(s, f_nb, f_c, canal="R", tipo="galaxia",
                          sin_estrellas={"nb": fichero("Ha_starless", NB_come), "continuo": f_cs})
    ce = r.get("comparacion_estrellas") or {}
    print("k", r["k"], "| galaxia, el separador se come los nudos:", ce)
    if abs(r["k"] - K) > 0.02:
        fallos.append(f"k medido {r['k']} (puesto {K})")
    if ce.get("recomendado") != "con_estrellas" or (ce.get("perdidos_pct") or 0) < 80:
        fallos.append(f"galaxia (nudos comidos): {ce}")
    if "NO pases separarEstrellas" not in r.get("siguiente", ""):
        fallos.append("galaxia: falta la nota de la mezcla (y de no usar el separador)")

    r = MC.restarContinuo(s, f_nb, f_c, canal="R", tipo="galaxia", nombre="Ha_CS_b",
                          sin_estrellas={"nb": fichero("Ha_starless_b", NB_respeta), "continuo": f_cs})
    ce = r.get("comparacion_estrellas") or {}
    print("galaxia, el separador respeta los nudos:", ce)
    if ce.get("recomendado") != "sin_estrellas" or (ce.get("retenido_mediana_pct") or 0) < 90:
        fallos.append(f"galaxia (nudos respetados): {ce}")

    # starless: menos de 100 estrellas, así que con forzar
    r = MC.restarContinuo(s, fichero("Ha_starless_c", NB_respeta), f_c, canal="R", tipo="galaxia", forzar=True)
    print("galaxia con el Hα starless:", r.get("avisos"))
    if not any("SIN estrellas" in a for a in r.get("avisos", [])):
        fallos.append("galaxia con capa starless: sin aviso")

    C2, C2_sin, NB2, NB2_sin, _ = galaxia_lineal(semilla=9, nudos=0)
    r = MC.restarContinuo(siril_con(C2), fichero("Ha2", NB2), fichero("RGB2", C2), canal="R", tipo="nebulosa",
                          sin_estrellas={"nb": fichero("Ha2_s", NB2_sin), "continuo": fichero("RGB2_s", C2_sin)})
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
