"""lrgbCandidatos con un LRGB sintético ya estirado (3 dic 2026): cielo neutro, una nube azul de reflexión y una roja de
Hα; el RGB más ruidoso y más blando que la L. Comprueba que:
- se niega en lineal (RGB o L);
- corrige un desplazamiento pequeño de la L;
- Rec.709 lava más los azules que el perfil del sensor y que el igual;
- con el cielo cerca de 0, el pedestal (0,05 o 0,10) baja el ruido de color del cielo frente a 0, y el ruido de color
  1,5 px lo baja mucho;
- todos los propios ganan detalle sobre ruido frente al RGB;
- Recombine Luminance del SASpro falso se compara y la vista temporal de la L se cierra;
- la vista no cambia y aplicarCandidato pone el recomendado.
Uso: python sas/pruebas/lrgb_candidatos.py"""
import sys
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
import herramientas as H  # noqa: E402
import medidas as M  # noqa: E402
import multicapa as MC  # noqa: E402


def escena(h=700, w=1000, semilla=5):
    rng = np.random.default_rng(semilla)
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    azul = np.exp(-(((xx - 300) / 120.0) ** 2 + ((yy - 350) / 110.0) ** 2))
    roja = np.exp(-(((xx - 700) / 130.0) ** 2 + ((yy - 330) / 120.0) ** 2))
    # textura fina de la nebulosa (lo que la L resuelve y el RGB, más blando, no)
    tex = M.suave(rng.normal(0, 1, (h, w)).astype(np.float32), 3)
    tex = tex / tex.std()
    neb = (azul + roja) * (1 + 0.15 * tex)
    color = np.stack([0.03 * azul + 0.30 * roja, 0.08 * azul + 0.06 * roja, 0.40 * azul + 0.05 * roja])
    limpio = 0.075 + color * (1 + 0.15 * tex)[None]
    for _ in range(60):                                  # estrellas
        y, x = rng.integers(20, h - 20), rng.integers(20, w - 20)
        limpio += 0.5 * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * 1.5 ** 2))[None]
    rgb = np.stack([M.suave(c, 3) for c in limpio]) + rng.normal(0, 0.025, limpio.shape)
    L = 0.075 + 0.25 * neb * (1 + 0.15 * tex) + (limpio.mean(axis=0) - 0.075 - color.mean(axis=0) * (1 + 0.15 * tex)) \
        + rng.normal(0, 0.006, (h, w))
    return np.clip(rgb, 0, 1).astype(np.float32), np.clip(L, 0, 1).astype(np.float32)


def abrir(rgb, L, desplazar=None):
    app = F.App()
    ctx = F.Ctx(app)
    if desplazar:
        L = np.roll(L, desplazar, axis=(0, 1))
    app.doc_manager.open_array(L, {"file_path": str(Path.home() / "falso" / "L.fits")}, "L")
    d = app.doc_manager.open_array(np.moveaxis(rgb, 0, -1), {"file_path": str(Path.home() / "falso" / "RGB.fits")}, "RGB")
    return app, ctx, d


def main():
    fallos = []
    rgb, L = escena()

    # 1. en lineal se niega
    for nombre, (a, b) in {"RGB lineal": (rgb * 0.2, L), "L lineal": (rgb, L * 0.2)}.items():
        app, ctx, d = abrir(a, b)
        try:
            MC.lrgbCandidatos(ctx, "L", vista="RGB")
            fallos.append(f"{nombre}: no se ha negado")
        except RuntimeError as e:
            print(nombre, "->", str(e)[:90])
            if "lineal" not in str(e):
                fallos.append(f"{nombre}: mensaje sin «lineal»: {e}")

    # 2. con la L desplazada 3 px y 2 px
    app, ctx, d = abrir(rgb, L, desplazar=(3, -2))
    h0 = M.huella(d.image)
    r = MC.lrgbCandidatos(ctx, "L", vista="RGB", sensor="IMX571")
    print("desplazamiento corregido:", r["desplazamiento_corregido_px"], "| SNR L", r["snr_l"], "RGB", r["snr_rgb"])
    print("errores:", r["errores"], "| avisos:", r.get("avisos"))
    dxy = r["desplazamiento_corregido_px"]           # lo que se mueve la L: [dx, dy]
    if not dxy or abs(dxy[0] - 2) > 0.5 or abs(dxy[1] + 3) > 0.5:
        fallos.append(f"desplazamiento mal medido: {dxy} (esperado [2, -3])")
    if r["errores"]:
        fallos.append(f"errores: {r['errores']}")
    if [x.display_name() for x in app.doc_manager._docs] != ["L", "RGB"]:
        fallos.append(f"vistas al acabar: {[x.display_name() for x in app.doc_manager._docs]} (la temporal no se cerró)")
    if M.huella(d.image) != h0:
        fallos.append("la vista ha cambiado")
    por = {}
    for x in r["candidatos"]:
        m = x["metricas"]
        print(f"{x['id']:8} {x['metodo'][:72]:72} az {m['croma_azules_rel']} rj {m['croma_rojos_rel']} "
              f"rcol {m['ruido_color_rel']} det/r {m['detalle_sobre_ruido_pct']} {'NO: ' + '; '.join(x['no_cumple']) if x['no_cumple'] else ''}")
        por[x["metodo"]] = m
    print("recomendado:", r["recomendado"], "-", r["motivo"])

    def m_(txt):
        return next(v for k, v in por.items() if k == txt)
    base = "fuerza 1, pedestal 0.05"
    r709, sen, igu = (m_(f"L {p}, {base}") for p in ("Rec.709", "sensor IMX571", "igual"))
    if not r709["croma_azules_rel"] < sen["croma_azules_rel"]:
        fallos.append(f"Rec.709 no lava más los azules que el sensor: {r709['croma_azules_rel']} frente a {sen['croma_azules_rel']}")
    if not r709["croma_azules_rel"] < igu["croma_azules_rel"]:
        fallos.append("Rec.709 no lava más los azules que el igual")
    nr = m_("L sensor IMX571, fuerza 1, pedestal 0.05, ruido de color 1.5 px")
    # El pedestal cuenta con el cielo cerca de 0 (con el cielo a 0,075, 0,05 y 0,10 dan lo mismo): directo en la función,
    # con el RGB bajado a un cielo de ~0,01 y la L igual, para pedestal 0, 0,05 y 0,10.
    oscuro = np.clip(rgb - 0.065, 0, 1)
    Lo = np.clip(L - 0.065, 0, 1)
    cie = M.zonas_objeto_cielo(oscuro)["cielo_px"]

    def rcol(q):
        return float(np.std((q[0] - q[1])[cie]) + np.std((q[2] - q[1])[cie]))
    rp = [rcol(MC._recombinar_l(oscuro, Lo, MC.SENSORES_LUMA["IMX571"], k)) for k in (0.0, 0.05, 0.10)]
    print("ruido de color del cielo oscuro con pedestal 0 / 0,05 / 0,10:", [round(x, 4) for x in rp],
          "(RGB:", round(rcol(oscuro), 4), ")")
    if not (rp[0] > rp[1] and rp[0] > rp[2]):
        fallos.append(f"el pedestal no baja el ruido de color del cielo oscuro: {rp}")
    if not nr["ruido_color_rel"] < 0.7 * sen["ruido_color_rel"]:
        fallos.append(f"el ruido de color 1,5 px no lo baja: {nr['ruido_color_rel']} frente a {sen['ruido_color_rel']}")
    propios = [x for x in r["candidatos"] if x["proceso"] == "lrgb"]
    if len(propios) != 9 or any((x["metricas"]["detalle_sobre_ruido_pct"] or 0) <= 0 for x in propios):
        fallos.append("algún candidato propio no gana detalle sobre ruido (o no son 9)")
    sas = [x for x in r["candidatos"] if x["proceso"] == "recombine_luminance"]
    if len(sas) != 2:
        fallos.append(f"Recombine Luminance de SASpro: {len(sas)} candidatos (esperados 2)")
    # el sensor del SASpro falso y el propio con los mismos pesos, fuerza 1 y pedestal 0,05: casi iguales
    a = np.load(H.TRABAJO / f"{sas[0]['id']}.npy")
    b = np.load(H.TRABAJO / f"{next(x['id'] for x in propios if x['metodo'] == 'L sensor IMX571, ' + base)}.npy")
    dif = float(np.abs(a - b).mean())
    print("propio frente a SASpro (sensor):", round(dif, 5))
    if dif > 0.003:
        fallos.append(f"el propio y Recombine Luminance difieren {dif:.4f} de media")
    if not r["recomendado"]:
        fallos.append("sin recomendado")
    else:
        H.aplicarCandidato(ctx, r["recomendado"], vista="RGB")
        if M.huella(d.image) == h0:
            fallos.append("aplicarCandidato no cambió la vista")

    # 3. fichero de L que no mide lo mismo
    app, ctx, d = abrir(rgb, L[:-10])
    try:
        MC.lrgbCandidatos(ctx, "L", vista="RGB", recombinar_sas=False)
        fallos.append("tamaños distintos: no se ha negado")
    except RuntimeError as e:
        print("tamaño ->", str(e)[:80])

    print("\n".join(fallos) if fallos else "OK")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
