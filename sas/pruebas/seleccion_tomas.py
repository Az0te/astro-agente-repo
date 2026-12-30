"""Selección previa de tomas del apilado propio (29 dic 2026): nota conjunta por noche y siempre aplicada.
IC 63 entró con su lista de aprobados y las 24 tomas del crepúsculo dentro (la selección se saltaba las noches con lista):
excentricidad del master 0,48 frente a 0,42 sin ellas.
- _seleccion_nota quita las tomas con nota n = estrellas·(1−exc)·(FWHM_med/FWHM)·(fondo_med/fondo) < 1 − k·1,4826·MAD,
  o con la misma nota sin el fondo < NOTA_MIN (0,67).
- Con las medidas reales guardadas (seleccion_tomas_datos.json): IC 63 quita las 24 del crepúsculo y ninguna más; LBN 788,
  las 14 que quitó Rafael a mano y las 10 previstas, 24 en total.
- No toca una noche sana, respeta el tope, sobrevive a fondo ≤ 0, medidas ausentes, grupos pequeños y MAD cero.
- _apilarCandidatos ya no excluye de la selección las noches con lista de aprobados, y seleccion=False la desactiva.
Uso: python sas/pruebas/seleccion_tomas.py"""
import inspect
import sys
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso  # noqa: E402,F401
import herramientas  # noqa: E402,F401
import apilado as A  # noqa: E402

fallos = []
rng = np.random.default_rng(7)


def noche(n, malas=(), nombre="2026-10-10", fondo=0.003):
    ts = []
    for i in range(n):
        m = {"estrellas": 8000, "exc": float(rng.normal(0.35, 0.02)), "fwhm": float(rng.normal(2.4, 0.05)),
             "fondo": float(fondo * rng.normal(1.0, 0.03))}
        if i in malas:                                   # crepúsculo: estrellas alargadas, más gordas y cielo claro
            m.update(exc=0.6, fwhm=2.7, fondo=fondo * 1.5)
        ts.append({"ruta": f"{nombre}/t{i:03d}.fits", "noche": nombre, "m": m})
    return ts


# 1. noche con 8 malas de 40: salen esas 8 y ninguna más
ts = noche(40, malas=range(8))
f = A._seleccion_nota(ts, A.K_NOTA, 0.3, [])
if set(f) != {f"2026-10-10/t{i:03d}.fits" for i in range(8)}:
    fallos.append(f"8 malas de 40: quita {sorted(f)}")
if not all(t.get("motivos") and "nota" in t["motivos"][0] for t in ts[:8]):
    fallos.append("las tomas quitadas no dicen su nota en 'motivos'")
if any(t.get("nota") is None for t in ts):
    fallos.append("falta la nota en alguna toma")

# 2. noche sana: un corte a 2 MAD por debajo quita como mucho la cola normal (~2 %), no un bloque
for semilla in range(5):
    rng = np.random.default_rng(100 + semilla)
    f = A._seleccion_nota(noche(43), A.K_NOTA, 0.3, [])
    if len(f) > 2:
        fallos.append(f"una noche sana pierde {len(f)} de 43 tomas")

# 3. tope: 15 malas de 40 con máximo 30 % → 12 fuera, las peores, y aviso
rng = np.random.default_rng(7)
ts = noche(40, malas=range(15))
for i in range(15):
    ts[i]["m"]["exc"] = 0.55 + 0.01 * i                # la 14 es la peor
av = []
f = A._seleccion_nota(ts, A.K_NOTA, 0.3, av)
if len(f) != 12 or f"2026-10-10/t{14:03d}.fits" not in f or "2026-10-10/t000.fits" in f or not av:
    fallos.append(f"tope del 30 %: {len(f)} fuera, aviso {av}")

# 4. fondo ≤ 0 (cielo restado): el término del fondo no entra y no falla
ts = noche(30, malas=(0, 1))
for t in ts:
    t["m"]["fondo"] -= 0.003
try:
    f = A._seleccion_nota(ts, A.K_NOTA, 0.3, [])
    if not {"2026-10-10/t000.fits", "2026-10-10/t001.fits"} <= set(f):
        fallos.append(f"fondo ≤ 0: no quita las malas ({sorted(f)})")
except Exception as e:
    fallos.append(f"fondo ≤ 0: {type(e).__name__} {e}")

# 5. medidas ausentes: la toma sin FWHM sale como «sin estrellas medibles», las demás siguen
ts = noche(30)
ts[5]["m"]["fwhm"] = None
ts[6]["m"]["exc"] = None
f = A._seleccion_nota(ts, A.K_NOTA, 0.3, [])
if set(f) != {"2026-10-10/t005.fits", "2026-10-10/t006.fits"} or "sin estrellas" not in ts[5]["motivos"][0]:
    fallos.append(f"medidas ausentes: {sorted(f)}")

# 5b. entre noches: una noche floja entera (FWHM ×1,7) sale aunque contra sí misma sea normal; dos noches buenas, intactas;
# (la de menos estrellas pero igual de fina se queda); una noche de 3 tomas malas también se juzga; el tope es del grupo entero
rng = np.random.default_rng(11)
floja = noche(10, nombre="2026-10-12")
for t in floja:
    t["m"]["fwhm"] *= 1.7
corta = noche(3, nombre="2026-10-13")
for t in corta:
    t["m"].update(estrellas=2000, fwhm=4.0)
f = A._seleccion_nota(noche(30, nombre="2026-10-10") + noche(30, nombre="2026-10-11") + floja + corta, A.K_NOTA, 0.3, [])
de = lambda n: sum(r.startswith(n) for r in f)
if de("2026-10-12") != 10 or de("2026-10-13") != 3 or de("2026-10-10") + de("2026-10-11") > 4:
    fallos.append(f"entre noches: {sorted(f)}")
if not any("todas las noches" in m for t in floja for m in t.get("motivos", [])):
    fallos.append("entre noches: falta el motivo")
rng = np.random.default_rng(12)
pocas = noche(20, nombre="2026-10-12")
for t in pocas:
    t["m"]["estrellas"] = 3000
f = A._seleccion_nota(noche(30) + pocas, A.K_NOTA, 0.3, [])
if sum("entre" in m or "todas las noches" in m for t in pocas for m in t.get("motivos", [])):
    fallos.append("entre noches: quita una noche fina solo por tener menos estrellas")
rng = np.random.default_rng(13)
f = A._seleccion_nota([dict(t, m=dict(t["m"], fwhm=t["m"]["fwhm"] * 1.9)) for t in noche(28, nombre="2026-10-12")] + noche(30),
                      A.K_NOTA, 0.3, av := [])
if len(f) > 29:
    fallos.append(f"entre noches, tope: {len(f)} fuera de 58, avisos {av}")

# 6. grupo pequeño (< MIN_TOMAS_SELECCION) y MAD cero
if A._seleccion_nota(noche(A.MIN_TOMAS_SELECCION - 1, malas=(0,)), A.K_NOTA, 0.3, []):
    fallos.append("grupo pequeño: no debía seleccionar")
ts = [{"ruta": f"x/{i}", "noche": "x", "m": {"estrellas": 100, "exc": 0.3, "fwhm": 2.0, "fondo": 0.01}} for i in range(12)]
ts[0]["m"]["exc"] = 0.7
f = A._seleccion_nota(ts, A.K_NOTA, 0.3, [])
if set(f) != {"x/0"}:
    fallos.append(f"MAD cero: {sorted(f)}")

# 7. dos noches: cada una con su mediana (una noche más clara no se come a la otra)
ts = noche(20, nombre="n1", fondo=0.003) + noche(20, nombre="n2", fondo=0.006)
if len(A._seleccion_nota(ts, A.K_NOTA, 0.3, [])) > 2:
    fallos.append("dos noches con fondos distintos: quita tomas sanas")

# 7b. noches reales
import json  # noqa: E402
D = json.load(open(AQUI / "seleccion_tomas_datos.json", encoding="utf-8"))
for obj in ("ic63", "lbn788"):
    ts = [{"ruta": k, "noche": obj, "m": dict(zip(("estrellas", "exc", "fwhm", "fondo"), v))} for k, v in D[obj]["tomas"].items()]
    f = A._seleccion_nota(ts, A.K_NOTA, 0.3, [])
    if sorted(f) != D[obj]["fuera"]:
        fallos.append(f"{obj}: quita {len(f)}; de más {sorted(set(f) - set(D[obj]['fuera']))}, "
                      f"de menos {sorted(set(D[obj]['fuera']) - set(f))}")
    if obj == "lbn788" and not set(D[obj]["lista_rafael_fuera"]) <= set(f):
        fallos.append(f"lbn788: se deja dentro de la lista de Rafael {sorted(set(D[obj]['lista_rafael_fuera']) - set(f))}")

# 8. el apilado aplica la selección a todas las tomas (también con lista de aprobados) y seleccion=False la apaga
src = inspect.getsource(A._apilarCandidatos)
if "noches_con_lista\"])]" in src or "not (aprobados and t[\"noche\"]" in src:
    fallos.append("_apilarCandidatos sigue saltándose las noches con lista de aprobados")
if "_seleccion_nota(tomas," not in src:
    fallos.append("_apilarCandidatos no llama a _seleccion_nota con todas las tomas")
sig = inspect.signature(A._apilarCandidatos)
if sig.parameters["seleccion"].default is not True or sig.parameters["criterio_seleccion"].default != "nota":
    fallos.append("la selección por nota no está activa por defecto")

print("\n".join(fallos) if fallos else "OK seleccion_tomas")
sys.exit(1 if fallos else 0)
