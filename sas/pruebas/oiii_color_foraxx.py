"""oiiiColorCandidatos y la Foraxx dinámica (3 dic 2026) con una paleta HOO sintética ya estirada: cielo neutro a 0,12,
una nube de Hα (roja) grande y, a un lado, una nube de OIII (turquesa) que casi no la pisa; estrellas y ruido. Comprueba que:
- oiiiColorCandidatos se niega en lineal (paleta u OIII) y con el OIII de otro tamaño;
- el cielo no cambia (< 0,5 %), el azul de la zona de OIII sube con Δ, la zona de Hα solo casi no cambia (fuga) y no
  hay recortes; la variante cian sube también el verde;
- recomienda el mayor Δ que cumple, la vista no cambia y aplicarCandidato lo pone;
- un Δ que no cabe sale en errores, no como candidato;
- el OIII como fichero funciona igual que como vista;
- si el OIII está dentro del Hα (zona rosa), subir el azul lo lleva al violeta y eso no cumple;
- foraxx() es la fórmula de PixInsight y del Perfect Palette Picker de SASpro (bicolor y clásica con SII);
- paletasCandidatos ofrece Foraxx_bicolor con Hα y OIII, y la Foraxx clásica sólo con SII.
Uso: python sas/pruebas/oiii_color_foraxx.py"""
import os
import sys
import tempfile
from pathlib import Path

# Carpeta de trabajo temporal: las comparaciones no tocan ~/.setiastropilot del usuario.
_TMP = tempfile.mkdtemp(prefix="oiii_color_")
os.environ["USERPROFILE"] = os.environ["HOME"] = _TMP

import numpy as np  # noqa: E402

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
import herramientas as H  # noqa: E402
import medidas as M  # noqa: E402
import multicapa as MC  # noqa: E402
import oiii_color as OC  # noqa: E402


def escena(h=600, w=900, semilla=3, ox=0.75):
    """(paleta HOO estirada (3, h, w), Hα, OIII estirados (h, w)) y las zonas verdaderas. ox: centro del OIII (fracción
    del ancho); con 0,40 queda dentro del Hα y la zona de OIII es rosa."""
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
    pal = np.stack([Ha, O, O]).astype(np.float32)
    solo_ha = (ha > 0.5) & (oi < 0.01)
    zona_o = oi > 0.6
    return pal, Ha, O, solo_ha, zona_o


def abrir(pal, O, Ha=None, S=None):
    app = F.App()
    ctx = F.Ctx(app)
    app.doc_manager.open_array(O, {"file_path": str(Path(_TMP) / "OIII.fits")}, "OIII")
    if Ha is not None:
        app.doc_manager.open_array(Ha, {"file_path": str(Path(_TMP) / "Ha.fits")}, "Ha")
    if S is not None:
        app.doc_manager.open_array(S, {"file_path": str(Path(_TMP) / "SII.fits")}, "SII")
    d = app.doc_manager.open_array(np.moveaxis(pal, 0, -1), {"file_path": str(Path(_TMP) / "pal.fits")}, "paleta")
    return app, ctx, d


def prueba_oiii(fallos):
    pal, Ha, O, solo_ha, zona_o = escena()

    # 1. se niega en lineal y con otro tamaño
    for nombre, (a, b) in {"paleta lineal": (pal * 0.2, O), "OIII lineal": (pal, O * 0.2),
                           "OIII de otro tamaño": (pal, O[:-8])}.items():
        app, ctx, d = abrir(a, b)
        try:
            MC.oiiiColorCandidatos(ctx, "OIII", vista="paleta")
            fallos.append(f"{nombre}: no se ha negado")
        except RuntimeError as e:
            print(nombre, "->", str(e)[:100])
            if "lineal" in nombre and "lineal" not in str(e):
                fallos.append(f"{nombre}: mensaje sin «lineal»: {e}")

    # 2. la comparación
    app, ctx, d = abrir(pal, O)
    h0 = M.huella(d.image)
    r = MC.oiiiColorCandidatos(ctx, "OIII", vista="paleta", azul=(0.05, 0.10, 0.15, 0.40))
    print("máscara:", r["mascara"], "| anclas:", r["anclas_cielo_rgb"], "| medianas:", r["medianas_zona_rgb"])
    print("errores:", r["errores"])
    if M.huella(d.image) != h0:
        fallos.append("la vista ha cambiado")
    if len(r["candidatos"]) != 4:
        fallos.append(f"{len(r['candidatos'])} candidatos (esperados 4: azul 0,05/0,10/0,15 y cian 0,10)")
    if not any("+0.4" in e and "no cabe" in e for e in r["errores"]):
        fallos.append("azul +0,40 no se ha rechazado por no caber")
    por = {}
    for x in r["candidatos"]:
        m = x["metricas"]
        print(f"{x['id']:12} {x['metodo'][:58]:58} b* -{m['azul_ganado_lab']} tono {m['tono_antes_grados']}→{m['tono_despues_grados']} giro {m['giro_tono_grados']}° cielo "
              f"{m['cambio_cielo_pct']} % fuga {m.get('fuga_pct')} % altos {m['altos_nuevos_pct']} "
              f"{'NO: ' + '; '.join(x['no_cumple']) if x['no_cumple'] else ''}")
        por[(x["d_azul"], x["d_verde"])] = x
        if m["cambio_cielo_pct"] >= 0.5:
            fallos.append(f"{x['metodo']}: el cielo cambia {m['cambio_cielo_pct']} %")
        if (m.get("fuga_pct") or 0) > 10:
            fallos.append(f"{x['metodo']}: fuga {m['fuga_pct']} %")
        q = np.load(H.TRABAJO / f"{x['id']}.npy")
        q = np.moveaxis(q, -1, 0) if q.shape[-1] == 3 else q
        dz = (q - pal)[:, zona_o].mean(axis=1)
        dh = np.abs(q - pal)[:, solo_ha].mean()
        if dz[2] < 0.5 * x["d_azul"]:
            fallos.append(f"{x['metodo']}: el azul de la zona de OIII sube {dz[2]:.3f} (< mitad de {x['d_azul']})")
        if dh > 0.003:
            fallos.append(f"{x['metodo']}: la zona de Hα solo cambia {dh:.4f}")
        if x["d_verde"] and dz[1] < 0.5 * x["d_verde"]:
            fallos.append(f"{x['metodo']}: el verde no sube en la variante cian ({dz[1]:.3f})")
        if not x["d_verde"] and abs(dz[1]) > 1e-4:
            fallos.append(f"{x['metodo']}: el verde cambia sin variante cian")
    b = [por[(k, 0.0)]["metricas"]["azul_ganado_lab"] for k in (0.05, 0.10, 0.15)]
    if not b[0] < b[1] < b[2]:
        fallos.append(f"el azul ganado no crece con Δ: {b}")
    print("recomendado:", r["recomendado"], "-", r["motivo"])
    ok = [x for x in r["candidatos"] if not x["no_cumple"]]
    esperado = OC.elegir(r["candidatos"])
    if not ok or r["recomendado"] != esperado["id"] or esperado["d_azul"] != max(x["d_azul"] for x in ok):
        fallos.append("el recomendado no es el mayor que cumple")
    if r["recomendado"]:
        H.aplicarCandidato(ctx, r["recomendado"], vista="paleta")
        if M.huella(d.image) == h0:
            fallos.append("aplicarCandidato no cambió la vista")

    # 3. el OIII como fichero
    ruta = Path(_TMP) / "OIII_estirado.fits"
    try:
        from astropy.io import fits
        fits.writeto(ruta, O, overwrite=True)
        app, ctx, d = abrir(pal, O)
        r2 = MC.oiiiColorCandidatos(ctx, str(ruta), vista="paleta", azul=(0.10,), cian=())
        if r2["oiii"] != ruta.name or len(r2["candidatos"]) != 1:
            fallos.append(f"OIII como fichero: {r2.get('oiii')}, {len(r2['candidatos'])} candidatos, {r2['errores']}")
        else:
            print("OIII como fichero: b* -", r2["candidatos"][0]["metricas"]["azul_ganado_lab"])
    except ImportError:
        print("(sin astropy: no se prueba el OIII como fichero)")

    # 4. OIII dentro del Hα: la zona es rosa y el azul la lleva al violeta
    palr, _, Or, _, _ = escena(ox=0.40)
    app, ctx, d = abrir(palr, Or)
    r3 = MC.oiiiColorCandidatos(ctx, "OIII", vista="paleta", azul=(0.15,), cian=())
    m3 = r3["candidatos"][0]["metricas"]
    print("OIII dentro del Hα: tono", m3["tono_antes_grados"], "→", m3["tono_despues_grados"], "|",
          r3["candidatos"][0]["no_cumple"])
    if not any("violeta" in t for t in r3["candidatos"][0]["no_cumple"]):
        fallos.append("OIII dentro del Hα: +0,15 no se marca como violeta")

    # 5. la curva: sin cambio por debajo del cielo, +Δ en la mediana, blanco fijo y monótona
    x = np.linspace(0, 1, 2001, dtype=np.float32)
    y = OC.curva(x, 0.12, 0.40, 0.10)
    if np.abs(y[x <= 0.12] - x[x <= 0.12]).max() > 1e-6:
        fallos.append("la curva cambia por debajo del cielo")
    if abs(float(OC.curva(np.float32(0.40), 0.12, 0.40, 0.10)) - 0.50) > 1e-5:
        fallos.append("la curva no sube +Δ en la mediana")
    if abs(float(y[-1]) - 1.0) > 1e-6 or np.any(np.diff(y) < -1e-7):
        fallos.append("la curva no deja el blanco en 1 o no es monótona")


def prueba_foraxx(fallos):
    rng = np.random.default_rng(7)
    H_, O_, S_ = (rng.uniform(0, 1, (50, 50)).astype(np.float32) for _ in range(3))

    def pi(x):                       # x^~x de PixelMath
        return np.power(np.clip(x, 1e-6, 1), 1 - np.clip(x, 1e-6, 1))
    ho, o = pi(H_ * O_), pi(O_)
    R, G, B = MC.foraxx(H_, O_)
    if not (np.allclose(R, H_) and np.allclose(G, ho * H_ + (1 - ho) * O_, atol=1e-6) and np.allclose(B, O_)):
        fallos.append("foraxx bicolor no es R = H, G = ho·H + ~ho·O, B = O")
    R, G, B = MC.foraxx(H_, O_, S_)
    if not np.allclose(R, o * S_ + (1 - o) * H_, atol=1e-6) or not np.allclose(G, ho * H_ + (1 - ho) * O_, atol=1e-6):
        fallos.append("foraxx clásica no es R = o·S + ~o·H, G = ho·H + ~ho·O")
    # donde H y O son altos el verde lo pone el Hα; donde sólo hay OIII, el OIII
    a = np.array([0.9], np.float32)
    b = np.array([0.05], np.float32)
    if not abs(float(MC.foraxx(a, a)[1][0]) - 0.9) < 0.02:
        fallos.append("foraxx: con H y O altos el verde no sale del Hα")
    g = float(MC.foraxx(b, a)[1][0])
    if not abs(g - 0.9) < abs(g - 0.05):
        fallos.append(f"foraxx: con sólo OIII el verde no sale del OIII ({g:.3f})")

    pal, Ha, O, _, _ = escena(h=400, w=600)
    app, ctx, d = abrir(pal, O, Ha=Ha)
    r = MC.paletasCandidatos(ctx, "Ha", "OIII", forzar=True)
    nombres = [x["metodo"] for x in r["candidatos"]]
    print("HOO:", [n.split(" (")[0] for n in nombres], "| errores:", r["errores"])
    if not any(n.startswith("Foraxx bicolor") for n in nombres):
        fallos.append("sin Foraxx_bicolor con Hα y OIII")
    if any(n.startswith("Foraxx clásica") for n in nombres):
        fallos.append("Foraxx clásica sin SII")
    S = np.clip(0.12 + 0.6 * (Ha - 0.12), 0, 1).astype(np.float32)
    app, ctx, d = abrir(pal, O, Ha=Ha, S=S)
    r = MC.paletasCandidatos(ctx, "Ha", "OIII", sii="SII", paletas=["Foraxx", "Foraxx_bicolor"], forzar=True)
    nombres = [x["metodo"] for x in r["candidatos"]]
    print("SHO:", nombres, "| errores:", r["errores"])
    if len(nombres) != 2 or not nombres[0].startswith("Foraxx clásica"):
        fallos.append(f"con SII: {nombres}")


def main():
    fallos = []
    prueba_oiii(fallos)
    prueba_foraxx(fallos)
    print("\n".join(fallos) if fallos else "OK")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
