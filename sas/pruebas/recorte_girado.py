"""revisarRecorte con un master girado (1 dic 2026). En B33 el master de 30 s alineado por estrellas venía girado −172,27°
y dejaba cuñas sin datos en las esquinas; revisarRecorte sólo miraba el ruido y quitaba 88 px. Casos: una toma girada
~8° (cuñas diagonales en las cuatro esquinas) y otra girada 180° y desplazada (franjas con 0 y con NaN). El rectángulo
con datos tiene que quedar sin un solo píxel sin datos en ningún master y casi tan grande como el mayor posible
(fuerza bruta píxel a píxel); el recorte final, sin datos vacíos y con las cuatro esquinas con datos.
Uso: python sas/pruebas/recorte_girado.py"""
import sys
import tempfile
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
import herramientas as H  # noqa: E402,F401
import multicapa as MC  # noqa: E402
import medidas as M  # noqa: E402


def cielo(h=600, w=900, semilla=3):
    rng = np.random.default_rng(semilla)
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    img = 0.02 + 0.05 * np.exp(-(((xx - 500) / 200.0) ** 2 + ((yy - 280) / 120.0) ** 2))
    for _ in range(200):
        x, y, f = rng.uniform(0, w), rng.uniform(0, h), rng.uniform(0.01, 0.4)
        img += f * np.exp(-(((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.5 ** 2)))
    return (img + rng.normal(0, 0.002, img.shape)).astype(np.float32)


def girar(img, grados, dx=0.0, dy=0.0, relleno=0.0):
    """Giro bilineal alrededor del centro (más desplazamiento), con 'relleno' fuera, como deja un alineado."""
    h, w = img.shape
    t = np.deg2rad(grados)
    yy, xx = np.mgrid[:h, :w].astype(np.float64)
    cx, cy = (w - 1) / 2.0, (h - 1) / 2.0
    u, v = xx - cx - dx, yy - cy - dy
    sx = np.cos(t) * u + np.sin(t) * v + cx
    sy = -np.sin(t) * u + np.cos(t) * v + cy
    dentro = (sx >= 0) & (sx <= w - 1) & (sy >= 0) & (sy <= h - 1)
    x0 = np.clip(np.floor(sx).astype(int), 0, w - 2)
    y0 = np.clip(np.floor(sy).astype(int), 0, h - 2)
    fx, fy = np.clip(sx - x0, 0, 1), np.clip(sy - y0, 0, 1)
    out = (img[y0, x0] * (1 - fx) * (1 - fy) + img[y0, x0 + 1] * fx * (1 - fy) +
           img[y0 + 1, x0] * (1 - fx) * fy + img[y0 + 1, x0 + 1] * fx * fy)
    return np.where(dentro, out, relleno).astype(np.float32)


def caso(nombre, masters, sueltos=0):
    almacen = {}
    tmp = Path(tempfile.mkdtemp(prefix="recorte_girado_"))
    for k, img in enumerate(masters):
        almacen[str(tmp / f"m{k}.xisf")] = img
    ctx = F.Ctx(F.App())
    ctx.load_image = lambda ruta, return_metadata=True: (almacen[str(Path(ruta))], {})
    r = MC.revisarRecorte(ctx, list(almacen), aplicar=False, margen=0)
    x0, y0, x1, y1 = r["recorte"]
    vacio = np.zeros(masters[0].shape, bool)
    for img in masters:
        vacio |= ~(np.isfinite(img) & (img != 0))
    dentro = int(vacio[y0:y1, x0:x1].sum())
    bx0, by0, bx1, by1 = M._mayor_rectangulo(~vacio)
    dx0, dy0, dx1, dy1 = r["rect_con_datos"]          # el final, además, quita las franjas de ruido y el margen
    area, mejor = (dx1 - dx0) * (dy1 - dy0), (bx1 - bx0) * (by1 - by0)
    esquinas = [v for d in r["por_fichero"].values() for v in d["esquinas_sin_datos_pct"].values()]
    print(f"{nombre}: recorte {r['recorte']} (datos {r['rect_con_datos']}), ruido por lado {r['cobertura_por_lado_px']}, "
          f"px sin datos dentro {dentro}, área con datos {area} frente a la mayor {mejor} ({100.0 * area / mejor:.1f} %), "
          f"esquinas sin datos {max(esquinas)} %, pasa {r['pasa']} {r['fallos'][:2]}")
    if sueltos:
        return dentro == sueltos and area == masters[0].size
    dentro_datos = int(vacio[dy0:dy1, dx0:dx1].sum())
    return dentro == 0 and dentro_datos == 0 and area >= 0.98 * mejor and max(esquinas) == 0


base = cielo()
bien = True
bien &= caso("girado_8", [base, girar(base, 8.0, dx=12, dy=-7)])
bien &= caso("girado_180", [base, girar(base, 180.0, dx=-30, dy=20), girar(base, 180.0, dx=14, dy=-9, relleno=np.nan)])
# Un 0 suelto dentro (píxel muerto) no debe recortar nada.
suelto = base.copy()
suelto[300, 450] = 0.0
bien &= caso("cero_suelto", [base, suelto], sueltos=1)
print("OK" if bien else "MAL")
sys.exit(0 if bien else 1)
