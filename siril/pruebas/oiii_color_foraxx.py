"""oiiiColorCandidatos y la Foraxx dinámica de SirilAstroPilot (3 dic 2026) con el Siril falso: la misma escena HOO
sintética ya estirada que sas/pruebas/oiii_color_foraxx.py (paleta cargada, OIII y Hα como ficheros). Comprueba que:
- se niega en lineal (paleta u OIII) y con el OIII de otro tamaño;
- el cielo no cambia (< 0,5 %), el azul de la zona de OIII sube, la zona de Hα solo casi no cambia y la imagen cargada no
  cambia; recomienda el mayor que cumple y aplicarCandidato lo pone;
- paletasCandidatos ofrece Foraxx_bicolor con Hα y OIII, y la Foraxx clásica sólo con SII.
Uso: python siril/pruebas/oiii_color_foraxx.py"""
import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="oiii_color_siril_")
os.environ["USERPROFILE"] = os.environ["HOME"] = _TMP
os.environ["SIRIL_FALSO_TAM"] = "900x600"

import numpy as np  # noqa: E402

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sirilpy  # noqa: E402
import herramientas  # noqa: E402,F401   primero, como el script de Siril (pasos importa herramientas)
import pasos as P  # noqa: E402
import oiii_color as OC  # noqa: E402


def escena(h=600, w=900, semilla=3, ox=0.75):
    """La de sas/pruebas/oiii_color_foraxx.py (no se importa: sus módulos se llaman igual que los de Siril)."""
    rng = np.random.default_rng(semilla)
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    ha = np.exp(-(((xx - w * 0.36) / (w * 0.22)) ** 2 + ((yy - h / 2) / (h * 0.32)) ** 2))
    oi = np.exp(-(((xx - w * ox) / (w * 0.12)) ** 2 + ((yy - h / 2) / (h * 0.16)) ** 2))
    Ha = 0.12 + 0.45 * ha
    O = 0.12 + 0.35 * oi
    est = np.zeros((h, w), np.float32)
    for _ in range(50):
        y, x = rng.integers(15, h - 15), rng.integers(15, w - 15)
        est += 0.6 * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.4 ** 2))
    Ha = np.clip(Ha + est + rng.normal(0, 0.008, (h, w)), 0, 1).astype(np.float32)
    O = np.clip(O + est + rng.normal(0, 0.010, (h, w)), 0, 1).astype(np.float32)
    return np.stack([Ha, O, O]).astype(np.float32), Ha, O, (ha > 0.5) & (oi < 0.01), oi > 0.6


def siril_con(pal):
    """Siril falso con la paleta (3, alto, ancho, fila 0 arriba) cargada; Siril la guarda de abajo arriba."""
    s = sirilpy.SirilInterface()
    s.img = np.ascontiguousarray(pal[:, ::-1, :]).astype(np.float32)
    return s


def fichero(nombre, a):
    """Una capa como la lee el Siril falso (np.load), de abajo arriba como un FITS."""
    ruta = Path(_TMP) / f"{nombre}.npy"
    np.save(ruta, np.ascontiguousarray(a[::-1, :]).astype(np.float32))
    return str(ruta)


def prueba_oiii(fallos):
    pal, Ha, O, solo_ha, zona_o = escena()
    for nombre, (a, b) in {"paleta lineal": (pal * 0.2, O), "OIII lineal": (pal, O * 0.2),
                           "OIII de otro tamaño": (pal, O[:-8])}.items():
        s = siril_con(a)
        try:
            P.oiiiColorCandidatos(s, fichero("O_mal", b))
            fallos.append(f"{nombre}: no se ha negado")
        except RuntimeError as e:
            print(nombre, "->", str(e)[:100])

    s = siril_con(pal)
    antes = s.img.copy()
    r = P.oiiiColorCandidatos(s, fichero("OIII", O))
    print("máscara:", r["mascara"], "| anclas:", r["anclas_cielo_rgb"], "| errores:", r["errores"])
    if not np.array_equal(s.img, antes):
        fallos.append("la imagen cargada ha cambiado")
    if len(r["candidatos"]) != 4:
        fallos.append(f"{len(r['candidatos'])} candidatos (esperados 4)")
    for x in r["candidatos"]:
        m = x["metricas"]
        print(f"{x['id']:12} {x['metodo'][:58]:58} b* -{m['azul_ganado_lab']} tono {m.get('tono_antes_grados')}→"
              f"{m.get('tono_despues_grados')} cielo {m['cambio_cielo_pct']} % fuga {m.get('fuga_pct')} % "
              f"{'NO: ' + '; '.join(x['no_cumple']) if x['no_cumple'] else ''}")
        if m["cambio_cielo_pct"] >= 0.5:
            fallos.append(f"{x['metodo']}: el cielo cambia {m['cambio_cielo_pct']} %")
        q = np.load(P.TRABAJO / f"{x['id']}.npy")[:, ::-1, :]          # de abajo arriba → fila 0 arriba
        dz = (q - pal)[:, zona_o].mean(axis=1)
        dh = np.abs(q - pal)[:, solo_ha].mean()
        if dz[2] < 0.5 * x["d_azul"]:
            fallos.append(f"{x['metodo']}: el azul de la zona de OIII sube {dz[2]:.3f}")
        if dh > 0.003:
            fallos.append(f"{x['metodo']}: la zona de Hα solo cambia {dh:.4f}")
    print("recomendado:", r.get("recomendado"), "-", r.get("motivo"))
    ok = [x for x in r["candidatos"] if not x["no_cumple"]]
    esperado = OC.elegir(r["candidatos"])
    if not esperado or r.get("recomendado") != esperado["id"] or esperado["d_azul"] != max(x["d_azul"] for x in ok):
        fallos.append("el recomendado no es el mayor que cumple")
    else:
        P.aplicarCandidato(s, r["recomendado"])
        if np.array_equal(s.img, antes):
            fallos.append("aplicarCandidato no cambió la imagen")


def prueba_foraxx(fallos):
    pal, Ha, O, _, _ = escena(h=400, w=600)
    os.environ["SIRIL_FALSO_TAM"] = "600x400"
    s = siril_con(pal)
    r = P.paletasCandidatos(s, ha=fichero("Ha", Ha), oiii=fichero("OIII", O), forzar=True)
    nombres = [x["metodo"] for x in r["candidatos"]]
    print("HOO:", [n.split(" (")[0] for n in nombres], "| errores:", r["errores"])
    if not any(n.startswith("Foraxx bicolor") for n in nombres):
        fallos.append("sin Foraxx_bicolor con Hα y OIII")
    if any(n.startswith("Foraxx clásica") for n in nombres):
        fallos.append("Foraxx clásica sin SII")
    S = np.clip(0.12 + 0.6 * (Ha - 0.12), 0, 1).astype(np.float32)
    s = siril_con(pal)
    r = P.paletasCandidatos(s, ha=fichero("Ha", Ha), oiii=fichero("OIII", O), sii=fichero("SII", S),
                            paletas=["Foraxx", "Foraxx_bicolor"], forzar=True)
    nombres = [x["metodo"] for x in r["candidatos"]]
    print("SHO:", [n.split(" (")[0] for n in nombres], "| errores:", r["errores"])
    if len(nombres) != 2 or not nombres[0].startswith("Foraxx clásica"):
        fallos.append(f"con SII: {nombres}")
    # la fórmula de PixInsight (x^~x de PixelMath)
    rng = np.random.default_rng(7)
    H_, O_, S_ = (rng.uniform(0, 1, (40, 40)).astype(np.float32) for _ in range(3))

    def pi(x):
        return np.power(np.clip(x, 1e-6, 1), 1 - np.clip(x, 1e-6, 1))
    ho, o = pi(H_ * O_), pi(O_)
    R, G, B = P._foraxx(H_, O_)
    if not (np.allclose(R, H_) and np.allclose(G, ho * H_ + (1 - ho) * O_, atol=1e-6) and np.allclose(B, O_)):
        fallos.append("_foraxx bicolor no es R = H, G = ho·H + ~ho·O, B = O")
    R, G, B = P._foraxx(H_, O_, S_)
    if not np.allclose(R, o * S_ + (1 - o) * H_, atol=1e-6):
        fallos.append("_foraxx clásica no es R = o·S + ~o·H")


def main():
    fallos = []
    prueba_oiii(fallos)
    prueba_foraxx(fallos)
    print("\n".join(fallos) if fallos else "OK")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
