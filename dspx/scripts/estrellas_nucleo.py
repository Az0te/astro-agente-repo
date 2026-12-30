# /// script
# dependencies = ["numpy"]
# [tool.dspx]
# name = "AstroPilot: separar estrellas con el núcleo protegido (M31)"
# ///
"""Separación de estrellas en lineal sin que el quitaestrellas se lleve el núcleo de la galaxia.

Deep Star Removal toma el núcleo de M31 (y el de M32) por una estrella: con «Heal large star areas» lo cambia por un
disco plano y sin ella deja un hueco (30 dic 2026). Aquí se aplica como a través de una máscara que excluye los núcleos:
starless = DSR·(1 − m) + original·m, con m un círculo suavizado en cada núcleo cuyo radio sale de dónde el DSR quitó luz
extensa (perfil radial de lo quitado). Las estrellas son el resto en modo screen: 1 − (1 − original)/(1 − starless),
así que la capa de estrellas no lleva núcleo y la recombinación screen devuelve el original.

Rehace la cadena desde el gradiente elegido (abrir con --file M31_grad_halo_croma_2.xisf): estrellas redondas, SPCC,
Deep Sharpen 0,7; guarda el lineal previo, la starless y las estrellas (v1c). Necesita medidas.py y cielo.py al lado.
"""
import json
import time

import numpy as np

import cielo
import dspx
import medidas as M

img = dspx.image()
t00 = time.time()
import os  # noqa: E402
_v = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tmp", "version.txt")
VER = open(_v, encoding="utf-8").read().strip() if os.path.exists(_v) else "v1c"   # prefijo de los archivos


def paso(proc, **aj):
    t0 = time.time()
    dspx.run(proc, **aj)
    dspx.log("PASO %s en %.1f s" % (proc, time.time() - t0))


paso("AISharpen", correctOnly=True)
paso("SpectrophotometricColorCalibration",
     redFilterName="ZWO ASI2600MC (IMX571) R", greenFilterName="ZWO ASI2600MC (IMX571) G",
     blueFilterName="ZWO ASI2600MC (IMX571) B", deviceQECurveName="Ideal QE curve",
     whiteReferenceName="DSPX Average spiral galaxy (5890 K)", neutralizeBackground=True, backgroundUseROI=True,
     backgroundROIX0=5300, backgroundROIY0=80, backgroundROIX1=6100, backgroundROIY1=800)
paso("AISharpen", amount=0.7, starAmount=0.7)
dspx.clear_undo()
P = img.pixels().astype(np.float32)
img.save("M31_DSPX_%s_lineal_prestar.xisf" % VER)

# Deep Star Removal sin curar áreas grandes; «Fix dark star areas» sólo aclara (lleva el interior de las estrellas
# grandes al nivel del anillo de alrededor), para que no queden huecos en las estrellas brillantes.
paso("DeepStarRemoval", linear=True, createStarImage=False, healLargeAreas=False, fixDarkStars=True,
     darkMinDiameter=20, highOverlap=True)
S = img.pixels().astype(np.float32)
C, H, W = P.shape
LP, LS = M.lum(P), M.lum(S)
D = LP - LS                                    # luz que quitó el DSR
sk = (slice(80, 800), slice(5300, 6100))
ruido = 1.4826 * float(np.median(np.abs(LP[sk] - np.median(LP[sk]))))


def centro(x0, y0, r=250):
    """Máximo de la luminancia suavizada (sin estrellas sueltas) cerca de (x0, y0)."""
    ya, yb, xa, xb = max(0, y0 - r), min(H, y0 + r), max(0, x0 - r), min(W, x0 + r)
    sub = cielo._blur3(LP[ya:yb, xa:xb], 25)   # escala de galaxia: una estrella brillante no gana
    j, i = np.unravel_index(int(np.argmax(sub)), sub.shape)
    return xa + i, ya + j


def radio(cx, cy, rmax=700):
    """Radio hasta donde el DSR quitó luz extensa: mediana de lo quitado en anillos de 4 px; se para cuando baja de
    5σ del ruido del cielo durante 3 anillos seguidos."""
    ya, yb, xa, xb = max(0, cy - rmax), min(H, cy + rmax), max(0, cx - rmax), min(W, cx + rmax)
    yy, xx = np.mgrid[ya:yb, xa:xb]
    rr = np.hypot(xx - cx, yy - cy)
    d = D[ya:yb, xa:xb]
    bajos, perfil = 0, []
    for r0 in range(0, rmax, 4):
        sel = (rr >= r0) & (rr < r0 + 4)
        v = float(np.median(d[sel])) if sel.any() else 0.0
        perfil.append(round(v / ruido, 1))
        bajos = bajos + 1 if v < 5 * ruido else 0
        if bajos >= 3:
            return max(8, r0 - 8), perfil
    return rmax, perfil


nucleos = []
for nombre, (x0, y0) in (("M31", (3021, 2046)), ("M32", (3497, 2832)), ("M110", (3437, 664))):
    cx, cy = centro(x0, y0, r=250 if nombre == "M31" else 100)
    R, perfil = radio(cx, cy)
    nucleos.append({"objeto": nombre, "centro": [int(cx), int(cy)], "radio_px": int(R), "perfil_sigma": perfil[:40]})
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
m = np.zeros((H, W), np.float32)
for n in nucleos:
    R = n["radio_px"] * 1.25                   # margen
    pluma = max(6.0, 0.35 * R)                 # transición suave
    d = np.hypot(xx - n["centro"][0], yy - n["centro"][1])
    m = np.maximum(m, np.clip((R + pluma - d) / pluma, 0, 1))
del yy, xx
m = (m * m * (3 - 2 * m)).astype(np.float32)   # smoothstep
# Dentro de la máscara no se copia el original tal cual: llevaría las estrellas de delante del núcleo (salen como un
# disco de estrellas). Se devuelve a la starless lo que quitó el DSR menos las estrellas: en lo quitado (D) las estrellas
# son picos estrechos sobre el perfil liso del núcleo; se marcan en el original (original − suavizado a 6 px > 5σ local, crecidas 3 px) y se
# rellenan con la media local de alrededor. El centro (r < 20 px) no se toca: ahí el núcleo es tan picudo como una
# estrella y es señal.
S2 = S.copy()
for n in nucleos:
    R = n["radio_px"] * 1.25 + max(6.0, 0.35 * n["radio_px"] * 1.25) + 30
    cx, cy = n["centro"]
    ya, yb, xa, xb = int(max(0, cy - R)), int(min(H, cy + R)), int(max(0, cx - R)), int(min(W, cx + R))
    yyw, xxw = np.mgrid[ya:yb, xa:xb]
    centro_c = np.hypot(xxw - cx, yyw - cy) < 20
    Pl = LP[ya:yb, xa:xb]          # estrellas buscadas en el original, no en D: el borde del hueco del DSR es un
    alto = Pl - cielo._blur3(Pl, 6)  # escalón en D que se marcaba como estrella y dejaba un anillo oscuro
    s_loc = 1.4826 * float(np.median(np.abs(alto - np.median(alto))))
    est = cielo._dilatar((alto > 5 * s_loc) & ~centro_c, 3)
    n["estrellas_quitadas_px"] = int(est.sum())
    mw = m[ya:yb, xa:xb]
    for c in range(C):
        E = (P[c, ya:yb, xa:xb] - S[c, ya:yb, xa:xb]).astype(np.float32)
        ok = ~est
        rel = cielo._blur3(np.where(ok, E, 0).astype(np.float32), 4) / np.maximum(cielo._blur3(ok.astype(np.float32), 4), 1e-3)
        E = np.where(est, rel, E).astype(np.float32)
        S2[c, ya:yb, xa:xb] = S[c, ya:yb, xa:xb] + mw * E
dspx.log("NUCLEOS " + json.dumps(nucleos, ensure_ascii=False))

# Comprobaciones
chk = {}
for n in nucleos:
    cx, cy = n["centro"]
    caja = (slice(max(0, cy - 60), cy + 60), slice(max(0, cx - 65), cx + 65))
    chk[n["objeto"]] = {"mediana_prestar": [round(float(np.median(P[c][caja])), 6) for c in range(C)],
                        "mediana_starless": [round(float(np.median(S2[c][caja])), 6) for c in range(C)],
                        "mediana_dsr_sin_proteger": [round(float(np.median(S[c][caja])), 6) for c in range(C)]}
# Huecos en estrellas grandes: las 40 que más luz perdieron (fuera de los núcleos); centro de la starless frente a su
# anillo (radio 3–5 veces el de la huella)
Db = cielo._blur3(np.where(m < 0.01, D, 0).astype(np.float32), 2)
huecos, vistos = [], np.zeros((H, W), bool)
orden = np.argsort(Db[::4, ::4], axis=None)[::-1]
LS2 = M.lum(S2)
for k in orden[:20000]:
    j, i = np.unravel_index(int(k), Db[::4, ::4].shape)
    y, x = j * 4, i * 4
    if vistos[y, x] or len(huecos) >= 40:
        if len(huecos) >= 40:
            break
        continue
    r = 6
    while r < 120 and y - r > 0 and x - r > 0 and y + r < H and x + r < W and D[y, x - r] > 5 * ruido:
        r += 2
    vistos[max(0, y - 3 * r):y + 3 * r, max(0, x - 3 * r):x + 3 * r] = True
    ya, yb, xa, xb = max(0, y - 5 * r), min(H, y + 5 * r), max(0, x - 5 * r), min(W, x + 5 * r)
    yyl, xxl = np.mgrid[ya:yb, xa:xb]
    rr = np.hypot(xxl - x, yyl - y)
    sub = LS2[ya:yb, xa:xb]
    dentro, anillo = sub[rr <= r], sub[(rr >= 3 * r) & (rr < 5 * r)]
    s_an = 1.4826 * float(np.median(np.abs(anillo - np.median(anillo))))
    dif = (float(np.median(dentro)) - float(np.median(anillo))) / max(s_an, ruido)
    huecos.append({"x": int(x), "y": int(y), "r": int(r), "centro_menos_anillo_sigma": round(dif, 1)})
malos = [h for h in huecos if h["centro_menos_anillo_sigma"] < -3]
chk["estrellas_grandes"] = {"medidas": len(huecos), "con_hueco_menos3sigma": len(malos), "peores": sorted(
    huecos, key=lambda h: h["centro_menos_anillo_sigma"])[:5]}
dspx.log("COMPROBACION " + json.dumps(chk, ensure_ascii=False, default=float))

img.write(np.ascontiguousarray(S2, dtype=np.float32))
img.save("M31_DSPX_%s_lineal_starless.xisf" % VER)
st = 1 - (1 - P) / np.maximum(1 - S2, 1e-6)
img.write(np.ascontiguousarray(np.clip(st, 0, 1), dtype=np.float32))
img.save("M31_DSPX_%s_lineal_estrellas.xisf" % VER)
dspx.log("FIN en %.0f s" % (time.time() - t00))
