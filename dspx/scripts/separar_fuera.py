"""Compara la separación de estrellas en lineal, fuera de DSPX (sus scripts no pueden lanzar otros programas):
StarXTerminator (rc-astro), StarNet2 y, si se da, el Deep Star Removal de DSPX (dsr.npy, de dsr_npy.py).

En galaxias todo quitaestrellas puede tomar un núcleo por una estrella, así que cada método se mide también con una máscara
de núcleos: dentro se devuelve sólo la parte LISA de lo que quitó. Con --tipo galaxia se protege el centro del objeto más
brillante, que se busca solo; las galaxias compañeras se dan con --nucleos, en píxeles (x,y).

Mide: luz de cada núcleo que se queda en la imagen sin estrellas, núcleo que se va a la capa de estrellas, escalón en el
borde de la máscara y halos alrededor de estrellas brillantes y medias. Guarda cada candidato (.npy) y láminas con todos
lado a lado.

Uso: python separar_fuera.py lineal.xisf carpeta [--tipo galaxia] [--nucleos 3500,2870 3440,660] [--dsr dsr.npy]
                             [--metodos sxt starnet2] [--prefijo nombre]"""
import argparse
import json
import os
import time

import numpy as np
from PIL import Image, ImageDraw

import comun
import cielo
import debil
import medidas as M
import rc


def punto(t):
    x, y = t.split(",")
    return int(x), int(y)


ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("lineal")
ap.add_argument("carpeta")
ap.add_argument("--tipo", default="galaxia", choices=sorted(comun.TIPOS))
ap.add_argument("--nucleos", nargs="*", type=punto, default=[])
ap.add_argument("--dsr")
ap.add_argument("--metodos", nargs="*", default=["sxt", "starnet2"], choices=["sxt", "starnet2"])
ap.add_argument("--prefijo")
A = ap.parse_args()
P = comun.leer_xisf(A.lineal)
VER = comun.limpiar_nombre(A.prefijo or A.lineal)
os.makedirs(A.carpeta, exist_ok=True)
C, H, W = P.shape
Z = comun.Zonas(P)
LP = Z.L
cielo0 = float(Z.z["medidas"]["cielo"])
ruido = max(comun.ruido_celdas(LP, Z.celdas_cielo()), 1e-9)
RMAX = max(40, int(0.11 * comun.lado(P)))      # hasta dónde se busca luz extensa quitada alrededor de un núcleo

NUC = {}
if A.tipo == "galaxia":
    NUC["principal"] = (Z.cx, Z.cy)
for n, (x, y) in enumerate(A.nucleos, 1):
    if not (0 <= x < W and 0 <= y < H):
        ap.error("El núcleo %d,%d cae fuera de la imagen (%dx%d)." % (x, y, W, H))
    r = max(10, Z.r // 2)                      # al máximo suavizado más cercano
    ya, xa = max(0, y - r), max(0, x - r)
    sub = cielo._blur3(LP[ya:y + r, xa:x + r], max(2, r // 5))
    j, i = np.unravel_index(int(np.argmax(sub)), sub.shape)
    NUC["compañera_%d" % n] = (int(xa + i), int(ya + j))
print("NUCLEOS", json.dumps(NUC, ensure_ascii=False), flush=True)


def ventana(cx, cy, r):
    return slice(max(0, cy - r), min(H, cy + r)), slice(max(0, cx - r), min(W, cx + r))


def radios(cx, cy, v):
    yy, xx = np.mgrid[v]
    return np.hypot(xx - cx, yy - cy)


def perfil(L, cx, cy, rmax, paso):
    """Mediana por anillos."""
    v = ventana(cx, cy, rmax)
    rr, sub = radios(cx, cy, v), L[v]
    return np.array([float(np.median(sub[s])) if s.any() else np.nan
                     for s in ((rr >= r0) & (rr < r0 + paso) for r0 in range(0, rmax, paso))])


def campo():
    """Estrellas brillantes y medias aisladas, fuera del objeto y de los bordes."""
    ys, xs = debil.picos_estrellas(LP, kappa=10)
    fuera = ~Z.z["a_px"](Z.z["obj_c"])
    dentro = (ys > 50) & (xs > 50) & (ys < H - 50) & (xs < W - 50)
    sel = dentro & fuera[ys, xs]
    if sel.sum() < 20:                         # el objeto llena el campo
        sel = dentro
    ys, xs = ys[sel], xs[sel]
    orden = np.argsort(LP[ys, xs])[::-1]

    def aisladas(idx, d):
        out = []
        for k in idx:
            if all(abs(xs[k] - x) > d or abs(ys[k] - y) > d for x, y in out):
                out.append((int(xs[k]), int(ys[k])))
            if len(out) >= 60:
                break
        return out
    n = len(orden)
    return aisladas(orden[:max(60, n // 10)], 80), aisladas(orden[n // 3:2 * n // 3], 40)



brillantes, medias = campo()


def mascara_nucleos(S):
    """Radio de cada núcleo: hasta donde se quitó luz extensa (> 5σ del cielo por anillos); margen ×1,25 y borde suave."""
    D, m, info = LP - M.lum(S), np.zeros((H, W), np.float32), {}
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    for k, (cx, cy) in NUC.items():
        bajos, R = 0, RMAX
        for n, v in enumerate(perfil(D, cx, cy, RMAX, 4)):
            bajos = 0 if v >= 5 * ruido else bajos + 1
            if bajos >= 3:
                R = max(8, 4 * n - 8)
                break
        R1 = 1.25 * R
        pl = max(10.0, 0.6 * R1)
        m = np.maximum(m, np.clip((R1 + pl - np.hypot(xx - cx, yy - cy)) / pl, 0, 1))
        info[k] = {"radio_px": int(R), "borde_px": int(R1 + pl)}
    return (m * m * (3 - 2 * m)).astype(np.float32), info


def con_mascara(S, m, info):
    """Dentro de la máscara: S + m·liso(lo quitado sin estrellas). Las estrellas se buscan en el original (paso alto 6 px
    > 5σ local, crecidas 3 px) y se rellenan; lo devuelto se suaviza a 3 px para no meter el ruido del original."""
    S2 = S.copy()
    for k, (cx, cy) in NUC.items():
        v = ventana(cx, cy, info[k]["borde_px"] + 30)
        alto = LP[v] - cielo._blur3(LP[v], 6)
        est = cielo._dilatar(alto > 5 * comun.mad(alto), 3)
        ok = (~est).astype(np.float32)
        for c in range(C):
            E = (P[c][v] - S[c][v]).astype(np.float32)
            rel = cielo._blur3(E * ok, 4) / np.maximum(cielo._blur3(ok, 4), 1e-3)
            E = cielo._blur3(np.where(est, rel, E).astype(np.float32), 3)
            S2[c][v] = np.maximum(S2[c][v], S[c][v] + m[v] * E)
    return S2


def halos(LS, lista, r_a, r_b):
    """Anillo r_a frente a r_b y centro frente a r_b, en σ del cielo (medianas)."""
    yy, xx = np.mgrid[-45:46, -45:46]
    rr = np.hypot(xx, yy)
    v = []
    for x, y in lista:
        sub = LS[y - 45:y + 46, x - 45:x + 46]
        b = float(np.median(sub[(rr >= r_b[0]) & (rr < r_b[1])]))
        v.append(((float(np.median(sub[(rr >= r_a[0]) & (rr < r_a[1])])) - b) / ruido, (float(sub[rr < 3].mean()) - b) / ruido))
    return [round(float(q), 2) for q in np.median(np.array(v), axis=0)] if v else [None, None]


def medir(nom, S, info=None):
    LS = M.lum(S)
    E = np.clip(1 - (1 - P) / np.maximum(1 - S, 1e-6), 0, 1)
    LE = M.lum(E)
    m = {"id": nom}
    for k, (cx, cy) in NUC.items():
        r_in = max(8, Z.r // 6) if k == "principal" else 10
        caja, pico = ventana(cx, cy, r_in), ventana(cx, cy, 5)
        pS, pP = perfil(LS, cx, cy, RMAX, 3), perfil(LP, cx, cy, RMAX, 3)
        n = np.maximum(2 * np.pi * np.arange(1, len(pS)) * 9, 9)      # píxeles de cada anillo
        salto = np.abs(np.diff(pS - pP)) / (ruido / np.sqrt(n))
        m[k] = {"nucleo_en_sin_estrellas_pct": round(100 * (float(np.median(LS[caja])) - cielo0)
                                                     / max(float(np.median(LP[caja])) - cielo0, 1e-9), 1),
                "pico_en_estrellas_pct": round(100 * float(LE[pico].max()) / max(float(LP[pico].max()), 1e-9), 1),
                "salto_max_sigma": round(float(np.nanmax(salto[3:])), 1)}
    m["halo_brillantes_sigma"], m["centro_brillantes_sigma"] = halos(LS, brillantes, (6, 20), (30, 45))
    m["halo_medias_sigma"], m["centro_medias_sigma"] = halos(LS, medias, (3, 8), (14, 20))
    if info:
        m["mascara"] = info
    print("CANDIDATO", json.dumps(m, ensure_ascii=False, default=float), flush=True)
    return E


def ver(q):
    """Mismo estirado en todos los recortes."""
    k = 1.0 / (3 * ruido)
    q = np.broadcast_to(q, (3,) + q.shape[1:])
    return np.clip(np.arcsinh(np.maximum(q - cielo0 + 2 * ruido, 0) * k) / np.arcsinh(k * 0.08), 0, 1)


def zonas(q):
    out = {k: ver(comun.recorte(q, cx, cy, 2 * r, 2 * r)) for k, (cx, cy) in NUC.items()
           for r in [int(1.2 * Z.r) if k == "principal" else max(60, int(0.7 * Z.r))]}
    if not NUC:
        out["objeto"] = ver(comun.recorte(q, Z.cx, Z.cy, 2 * Z.r, 2 * Z.r))
    for n, (x, y) in enumerate(brillantes[:3], 1):
        out["estrella_%d" % n] = ver(comun.recorte(q, x, y, 120, 120))
    return out


previas = {"original": (zonas(P), zonas(P))}


def guardar(nom, S, E):
    np.save(os.path.join(A.carpeta, "%s_sep_%s_sin_estrellas.npy" % (VER, nom)), S)
    np.save(os.path.join(A.carpeta, "%s_sep_%s_estrellas.npy" % (VER, nom)), E.astype(np.float32))
    previas[nom] = (zonas(S), zonas(E + cielo0 - 2 * ruido))


def deep_star_removal():
    S = np.load(A.dsr)
    if S.shape != P.shape:
        raise RuntimeError("%s mide %s y la imagen %s" % (A.dsr, S.shape, P.shape))
    return S


METODOS = {"sxt": lambda: rc.correr(P, "sxt")[0], "starnet2": lambda: comun.starnet(P), "dsr": deep_star_removal}
for nom in A.metodos + (["dsr"] if A.dsr else []):
    t0 = time.time()
    try:
        S = np.asarray(METODOS[nom](), dtype=np.float32)
    except Exception as e:  # noqa: BLE001
        print("%s: no se pudo (%s)" % (nom, e), flush=True)
        continue
    print("PASO %s en %.0f s" % (nom, time.time() - t0), flush=True)
    guardar(nom, S, medir(nom, S))
    if NUC:
        msk, info = mascara_nucleos(S)
        S2 = con_mascara(S, msk, info)
        guardar(nom + "_mascara", S2, medir(nom + "_mascara", S2, info))

if len(previas) == 1:
    raise SystemExit("Ningún método ha funcionado.")
# Láminas: una por zona, candidatos lado a lado (sin estrellas arriba, estrellas abajo)
for zona in previas["original"][0]:
    lam = Image.new("RGB", (320 * len(previas), 640))
    for i, (nom, filas) in enumerate(previas.items()):
        for f in (0, 1):
            t = Image.fromarray((np.moveaxis(filas[f][zona], 0, -1) * 255 + 0.5).astype(np.uint8)).resize((320, 320))
            ImageDraw.Draw(t).text((4, 4), nom + (" (estrellas)" if f and i else ""), fill=(255, 255, 0))
            lam.paste(t, (320 * i, 320 * f))
    lam.save(os.path.join(A.carpeta, "previa_%s_separacion_%s.jpg" % (VER, comun.limpiar_nombre(zona))), quality=92)
