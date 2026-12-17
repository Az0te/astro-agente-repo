"""Fallos de la comparativa de M31 (17 dic 2026):
- guardarImagen/exportarFinal sin 'vista' con varias vistas abiertas se niegan (Qwen4 guardó la capa de estrellas).
- previa con fichero en una carpeta que no existe la crea (Opus: FileNotFoundError).
- nucleoCandidatos con el núcleo sin quemar no recomienda nada (Qwen4: óvalo rojo con borde duro).
- fondoCandidatos descarta lo que exportarFinal rechazaría por negros (Qwen4: atasco).
- dominante del cielo por zonas tras estirar (Sonnet violeta, Opus naranja: la de las celdas oscuras daba 0).
- HDR siempre: componerHDR compone sin meseta; unirCapas no junta exposiciones distintas.
- el puente pasa «ruta» a «fichero» y «0.15» a número (Sonnet).
Uso: python sas/pruebas/m31_errores_dic.py"""
import ast
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
import herramientas as H  # noqa: E402

fallos = []
rng = np.random.default_rng(5)
h, w = 300, 400
yy, xx = np.mgrid[:h, :w].astype(np.float32)
gal = 0.80 * np.exp(-(((xx - 200) ** 2) / 6000 + ((yy - 150) ** 2) / 1500))      # estirada, núcleo ~0,86: sin quemar
img = np.clip(0.06 + gal + rng.normal(0, 0.01, (h, w)), 0, 1).astype(np.float32)
rgb = np.stack([img, img * 0.95, img * 0.9], -1)

app = F.App(); ctx = F.Ctx(app)
app.doc_manager.open_array(rgb, {}, "M31")
app.doc_manager.open_array(np.clip(rgb * 0.02, 0, 1), {}, "M31_estrellas")
tmp = Path(tempfile.mkdtemp(prefix="m31err_"))
try:
    for fn, kw in ((H.guardarImagen, {"fichero": str(tmp / "a.xisf")}), (H.exportarFinal, {"carpeta": str(tmp)})):
        try:
            fn(ctx, **kw)
            fallos.append(f"{fn.__name__} sin vista con dos abiertas no se negó")
        except RuntimeError as e:
            if "indica 'vista'" not in str(e):
                fallos.append(f"{fn.__name__}: otro error {e}")
    r = H.previa(ctx, vista="M31", fichero=str(tmp / "nueva" / "sub" / "p.jpg"), lado=200)
    if not Path(r["fichero"]).exists():
        fallos.append("previa no creó la carpeta")
    r = H.nucleoCandidatos(ctx, vista="M31")
    print("núcleo:", r["recomendado"], r["motivo"][:90])
    if r["antes"]["meseta_radio_px"] <= 2 and r["recomendado"] is not None:
        fallos.append("nucleoCandidatos recomienda con el núcleo sin quemar")
    # fondo: cielo 0,06 con muchos píxeles cerca del cielo: bajar a 0,015 + rango recorta a 0
    r = H.fondoCandidatos(ctx, vista="M31", cielos=[0.015])
    for c in r["candidatos"]:
        ng = c["metricas"].get("negros_interior_pct")
        if ng is not None and max(ng) > H.NEGROS_MAX_PCT and not any("negros a 0" in t for t in c["no_cumple"]):
            fallos.append(f"{c['id']} deja {ng} % a 0 y cumple")
    print("fondo:", [(c["id"], c["metricas"].get("negros_interior_pct"), c["no_cumple"][:1]) for c in r["candidatos"]][:4])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# cielo teñido por zonas tras estirar (Sonnet violeta, Opus naranja): la dominante de siempre no lo ve, la de zonas sí
import medidas as M  # noqa: E402
cielo = np.full((3, 640, 640), 0.07, np.float32) + rng.normal(0, 0.004, (3, 640, 640)).astype(np.float32)
z0 = M.dominante_zonas(cielo)
cielo[2, :, 420:] += 0.015; cielo[0, :, 420:] -= 0.015   # tercio derecho violeta-azul, misma luminancia
z1 = M.dominante_zonas(cielo)
print("zonas:", z0["max_pct"], "→", z1["max_pct"], z1["zona"], z1["canal_alto"])
if z0["max_pct"] > 3 or z1["max_pct"] < 15 or z1["canal_alto"] != "B" or "derecha" not in z1["zona"]:
    fallos.append(f"dominante_zonas: {z0['max_pct']} / {z1}")

# HDR siempre (17 dic 2026): sin meseta se compone igual; unirCapas se niega con exposiciones distintas
import multicapa as MC  # noqa: E402
hh, ww = 300, 400
yy2, xx2 = np.mgrid[:hh, :ww].astype(np.float32)
base = 0.01 + 0.15 * np.exp(-(((xx2 - 200) ** 2) / 900 + ((yy2 - 150) ** 2) / 400))
for _ in range(80):
    x, y, f = rng.integers(10, ww - 10), rng.integers(10, hh - 10), rng.uniform(0.005, 0.15)
    base = base + f * np.exp(-(((xx2 - x) ** 2 + (yy2 - y) ** 2) / (2 * 1.6 ** 2)))
larga = np.clip(2 * base[None] * np.array([1.0, 0.9, 0.8])[:, None, None] + rng.normal(0, 0.002, (3, hh, ww)), 0, 1)
corta = np.clip(base[None] * np.array([1.0, 0.9, 0.8])[:, None, None] + 0.003 + rng.normal(0, 0.002, (3, hh, ww)), 0, 1)
out, w, sat, inf = MC._hdr_propio(larga.astype(np.float32), corta.astype(np.float32), None, None, 8)
print("HDR sin meseta:", inf.get("aplicado"), inf.get("umbrales"), "sin_meseta" in inf)
if out is None or "sin_meseta" not in inf:
    fallos.append(f"HDR sin meseta no compone: {inf.get('aviso')}")
for n, e in (("M_120", 120.0), ("M_60", 60.0)):
    app.doc_manager.open_array(np.moveaxis((larga if e == 120 else corta).astype(np.float32), 0, -1),
                               {"original_header": {"EXPTIME": e}}, n)
try:
    MC.unirCapas(ctx, ["M_120", "M_60"])
    fallos.append("unirCapas unió masters de 120 s y 60 s")
except RuntimeError as e:
    if "HDR siempre" not in str(e):
        fallos.append(f"unirCapas: otro error {e}")

# filtro de argumentos del puente (sin Qt: sólo las funciones)
src = (AQUI.parent / "puente" / "puente.py").read_text(encoding="utf-8")
arbol = ast.parse(src)
keep = [n for n in arbol.body if (isinstance(n, ast.FunctionDef) and n.name in ("_filtrar_args", "_a_numero", "_normalizar_enum"))
        or (isinstance(n, ast.Assign) and any(getattr(t, "id", "") in ("SINONIMOS", "ENUMS") for t in n.targets))]
g = {}
exec(compile(ast.Module(keep, []), "puente", "exec"), g)
a, _ = g["_filtrar_args"](H.guardarImagen, {"vista": "M31", "ruta": "x.xisf"})
if a.get("fichero") != "x.xisf":
    fallos.append(f"ruta no pasa a fichero: {a}")
a, _ = g["_filtrar_args"](H.estirarEstrellas, {"vista": "e", "p90_objetivo": "0.15", "p90_variantes": ["0.1", "0,2"]})
if a.get("p90_objetivo") != 0.15 or a.get("p90_variantes") != [0.1, 0.2]:
    fallos.append(f"números en texto no convertidos: {a}")
print("FALLOS:", fallos if fallos else "ninguno")
print("OK" if not fallos else "MAL")
sys.exit(1 if fallos else 0)
