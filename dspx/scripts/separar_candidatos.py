# /// script
# dependencies = ["numpy"]
# [tool.dspx]
# name = "AstroPilot: candidatos de separación de estrellas en lineal (galaxia)"
# ///
"""Compara la separación de estrellas en lineal (abrir con --file el lineal tras deconvolución y SPCC): StarXTerminator,
StarNet2 y Deep Star Removal de DSPX, cada uno solo y con nuestra máscara de núcleos (versión 2: se devuelve sólo la
parte LISA de lo que quitó dentro de la máscara, así dentro queda el mismo ruido que fuera, y transición ancha).
Mide por galaxia (M31, M32, M110): luz del núcleo que se queda en la starless, núcleo en la capa de estrellas (el
«punto estelar»), escalón radial en el borde de la máscara; halos que deja en la starless alrededor de las estrellas
brillantes, y estrellas que se quedan. Previas con el mismo estirado de cada zona, lado a lado. Guarda cada candidato.
Necesita medidas.py y cielo.py al lado. Prefijo en tmp/version.txt."""
import json
import os
import time

import numpy as np
from PIL import Image, ImageDraw

import cielo
import dspx
import medidas as M

img = dspx.image()
D0 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tmp")
VER = open(os.path.join(D0, "version.txt"), encoding="utf-8").read().strip()
P = img.pixels().astype(np.float32)
C, H, W = P.shape
LP = M.lum(P)
sk = (slice(80, 800), slice(5300, 6100))
ruido = 1.4826 * float(np.median(np.abs(LP[sk] - np.median(LP[sk]))))
cielo0 = float(np.median(LP[sk]))
GAL = {"M31": (3022, 2047), "M32": (3502, 2869), "M110": (3437, 664)}


def centro(x0, y0, r):
    ya, yb, xa, xb = max(0, y0 - r), min(H, y0 + r), max(0, x0 - r), min(W, x0 + r)
    sub = cielo._blur3(LP[ya:yb, xa:xb], 25)
    j, i = np.unravel_index(int(np.argmax(sub)), sub.shape)
    return xa + i, ya + j


GAL = {k: centro(x, y, 250 if k == "M31" else 100) for k, (x, y) in GAL.items()}
dspx.log("CENTROS " + json.dumps({k: [int(v[0]), int(v[1])] for k, v in GAL.items()}))

# Estrellas brillantes de campo (fuera de las galaxias) para medir halos
Lb = cielo._blur3(LP, 1)
lejos = np.ones((H, W), bool)
yy0, xx0 = np.ogrid[:H, :W]
for k, (cx, cy) in GAL.items():
    lejos &= (yy0 - cy) ** 2 + (xx0 - cx) ** 2 > (1500 if k == "M31" else 400) ** 2
lejos[:60], lejos[-60:], lejos[:, :60], lejos[:, -60:] = False, False, False, False
brillantes = []
cand = np.argsort(np.where(lejos, Lb, 0)[::2, ::2], axis=None)[::-1]
usado = np.zeros((H // 2 + 1, W // 2 + 1), bool)
for k in cand[:200000]:
    j, i = np.unravel_index(int(k), (H // 2 + (H % 2), W // 2 + (W % 2)))
    if usado[j, i]:
        continue
    brillantes.append((i * 2, j * 2))
    usado[max(0, j - 40):j + 40, max(0, i - 40):i + 40] = True
    if len(brillantes) >= 60:
        break
# medias: del puesto 200 al 260 aprox., más débiles
medias = []
for k in cand[200000:800000:2000]:
    j, i = np.unravel_index(int(k), usado.shape)
    if not usado[j, i]:
        medias.append((i * 2, j * 2))
        usado[max(0, j - 20):j + 20, max(0, i - 20):i + 20] = True
    if len(medias) >= 60:
        break


def mascara_nucleos(S):
    """Máscara v2: radio desde lo quitado (como estrellas_nucleo.py), margen ×1,25 y pluma 0,6·R."""
    Dq = LP - M.lum(S)
    m = np.zeros((H, W), np.float32)
    info = {}
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    for k, (cx, cy) in GAL.items():
        rmax = 700
        ya, yb, xa, xb = max(0, cy - rmax), min(H, cy + rmax), max(0, cx - rmax), min(W, cx + rmax)
        sy, sx = np.mgrid[ya:yb, xa:xb]
        rr = np.hypot(sx - cx, sy - cy)
        d = Dq[ya:yb, xa:xb]
        bajos, R = 0, rmax
        for r0 in range(0, rmax, 4):
            sel = (rr >= r0) & (rr < r0 + 4)
            v = float(np.median(d[sel])) if sel.any() else 0.0
            bajos = bajos + 1 if v < 5 * ruido else 0
            if bajos >= 3:
                R = max(8, r0 - 8)
                break
        R1 = R * 1.25
        pl = max(10.0, 0.6 * R1)
        t = np.clip((R1 + pl - np.hypot(xx - cx, yy - cy)) / pl, 0, 1)
        m = np.maximum(m, t)
        info[k] = {"radio_px": int(R), "borde_px": int(R1 + pl)}
    return (m * m * (3 - 2 * m)).astype(np.float32), info


def con_mascara(S, m):
    """Dentro de la máscara: S + m·liso(lo quitado sin estrellas). Las estrellas se buscan en el original (paso alto
    6 px > 5σ local, crecidas 3 px) y se rellenan; lo devuelto se suaviza a 3 px, así no mete el ruido del original ni
    puntos y el grano dentro es el de la starless."""
    S2 = S.copy()
    ys, xs = np.nonzero(m > 0.001)
    ya, yb, xa, xb = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    for k, (cx, cy) in GAL.items():
        R = 900 if k == "M31" else 400
        ya, yb, xa, xb = max(0, cy - R), min(H, cy + R), max(0, cx - R), min(W, cx + R)
        mw = m[ya:yb, xa:xb]
        if mw.max() < 0.001:
            continue
        Pl = LP[ya:yb, xa:xb]
        alto = Pl - cielo._blur3(Pl, 6)
        s_loc = 1.4826 * float(np.median(np.abs(alto - np.median(alto))))
        est = cielo._dilatar(alto > 5 * s_loc, 3)
        ok = ~est
        for c in range(C):
            E = (P[c, ya:yb, xa:xb] - S[c, ya:yb, xa:xb]).astype(np.float32)
            rel = cielo._blur3(np.where(ok, E, 0).astype(np.float32), 4) / np.maximum(
                cielo._blur3(ok.astype(np.float32), 4), 1e-3)
            E = np.where(est, rel, E).astype(np.float32)
            E = cielo._blur3(E, 3)
            S2[c, ya:yb, xa:xb] = np.maximum(S2[c, ya:yb, xa:xb], S[c, ya:yb, xa:xb] + mw * E)
    return S2


def perfil(L, cx, cy, rmax, paso=3):
    ya, yb, xa, xb = max(0, cy - rmax), min(H, cy + rmax), max(0, cx - rmax), min(W, cx + rmax)
    sy, sx = np.mgrid[ya:yb, xa:xb]
    rr = np.hypot(sx - cx, sy - cy)
    sub = L[ya:yb, xa:xb]
    out = []
    for r0 in range(0, rmax, paso):
        sel = (rr >= r0) & (rr < r0 + paso)
        out.append(float(np.median(sub[sel])) if sel.any() else np.nan)
    return np.array(out)


def medir(nom, S, info):
    LS = M.lum(S)
    E = np.clip(1 - (1 - P) / np.maximum(1 - S, 1e-6), 0, 1)
    LE = M.lum(E)
    m = {"id": nom}
    for k, (cx, cy) in GAL.items():
        r_in = 40 if k == "M31" else 10
        caja = (slice(cy - r_in, cy + r_in), slice(cx - r_in, cx + r_in))
        rmax = 500 if k == "M31" else 160
        pS, pP = perfil(LS, cx, cy, rmax), perfil(LP, cx, cy, rmax)
        # escalón: salto del cociente starless/original entre anillos, frente al ruido del anillo
        q = (pS - cielo0) / np.maximum(pP - cielo0, 1e-9)
        sig = ruido / np.sqrt(np.maximum(2 * np.pi * np.arange(len(pS)) * 3 * 3, 9)) / np.maximum(pP - cielo0, 1e-9)
        dif = np.abs(np.diff(pS - pP)) / np.maximum(ruido / np.sqrt(np.maximum(2 * np.pi * np.arange(1, len(pS)) * 9, 9)), 1e-12)
        m[k] = {"nucleo_en_starless_pct": round(100 * float(np.median(LS[caja]) - cielo0) / max(float(np.median(LP[caja])) - cielo0, 1e-9), 1),
                "pico_en_estrellas_pct": round(100 * float(LE[cy - 4:cy + 5, cx - 4:cx + 5].max()) / max(float(LP[cy, cx]), 1e-9), 1),
                "perfil_starless_pct_r": [round(100 * float(v), 0) for v in q[[1, 3, 6, 10, 20, 40, 80, 120, 160][:len(q) // 1]] if np.isfinite(v)][:9],
                "salto_max_sigma": round(float(np.nanmax(dif[3:])), 1)}
    # halos: anillo 6–20 px alrededor de las brillantes, frente a 30–45 px, en σ del cielo
    def halos(lista, r_a=(6, 20), r_b=(30, 45)):
        v = []
        for x, y in lista:
            if y < 50 or x < 50 or y > H - 50 or x > W - 50:
                continue
            sub = LS[y - 45:y + 46, x - 45:x + 46]
            sy, sx = np.mgrid[-45:46, -45:46]
            rr = np.hypot(sx, sy)
            a = float(np.median(sub[(rr >= r_a[0]) & (rr < r_a[1])]))
            b = float(np.median(sub[(rr >= r_b[0]) & (rr < r_b[1])]))
            c0 = float(sub[(rr < 3)].mean() - b)
            v.append(((a - b) / ruido, c0 / ruido))
        v = np.array(v)
        return round(float(np.median(v[:, 0])), 2), round(float(np.median(v[:, 1])), 2)
    m["halo_brillantes_sigma"], m["centro_brillantes_sigma"] = halos(brillantes)
    m["halo_medias_sigma"], m["centro_medias_sigma"] = halos(medias, (3, 8), (14, 20))
    m.update(info or {})
    dspx.log("CANDIDATO " + json.dumps(m, ensure_ascii=False, default=float))
    return m, E


def est(q, k):
    return np.clip(np.arcsinh(np.maximum(q - cielo0 + 2 * ruido, 0) * k) / np.arcsinh(k * 0.08), 0, 1)


def recortes(q, kk):
    out = {}
    for nom, (cx, cy), r in (("M31_nucleo", GAL["M31"], 300), ("M32", GAL["M32"], 160), ("M110", GAL["M110"], 220)):
        out[nom] = est(q[:, cy - r:cy + r, cx - r:cx + r], kk)
    for n, (x, y) in enumerate(brillantes[:3]):
        out["estrella_%d" % n] = est(q[:, y - 60:y + 60, x - 60:x + 60], kk)
    return out


KK = 1.0 / (3 * ruido)
previas = {}


def guardar(nom, S, E):
    img.write(np.ascontiguousarray(S, dtype=np.float32))
    img.save("M31_DSPX_%s_sep_%s_starless.xisf" % (VER, nom))
    img.write(np.ascontiguousarray(E, dtype=np.float32))
    img.save("M31_DSPX_%s_sep_%s_estrellas.xisf" % (VER, nom))
    dspx.clear_undo()


def correr(proc, **aj):
    img.write(P)
    dspx.clear_undo()
    t0 = time.time()
    dspx.run(proc, **aj)
    S = img.pixels().astype(np.float32)
    dspx.clear_undo()
    dspx.log("PASO %s en %.0f s" % (proc, time.time() - t0))
    return S


previas["original"] = recortes(P, KK)
res = []
for nom, proc, aj in (("sxt", "StarXTerminator", dict(overlap=0.5)),
                      ("starnet2", "StarNetStarRemoval", dict(linear=True, stride=128)),
                      ("dsr", "DeepStarRemoval", dict(linear=True, createStarImage=False, healLargeAreas=False,
                                                       fixDarkStars=True, darkMinDiameter=20, highOverlap=True))):
    try:
        S = correr(proc, **aj)
    except Exception as e:  # noqa: BLE001
        dspx.log("%s: no se pudo (%s)" % (nom, e), "warning")
        continue
    mt, E = medir(nom, S, None)
    res.append(mt)
    previas[nom] = recortes(S, KK)
    previas[nom + "_estrellas"] = recortes(E + cielo0 - 2 * ruido, KK)
    guardar(nom, S, E)
    msk, info = mascara_nucleos(S)
    S2 = con_mascara(S, msk)
    mt, E2 = medir(nom + "_mascara", S2, {"mascara": info})
    res.append(mt)
    previas[nom + "_mascara"] = recortes(S2, KK)
    previas[nom + "_mascara_estrellas"] = recortes(E2 + cielo0 - 2 * ruido, KK)
    guardar(nom + "_mascara", S2, E2)
    del S, S2, E, E2

# Láminas: una por zona, candidatos lado a lado (starless arriba, estrellas abajo)
cols = [k for k in previas if not k.endswith("_estrellas")]
for zona in previas["original"]:
    tiles = []
    for fila in (cols, ["original"] + [k + "_estrellas" for k in cols[1:]]):
        fila_img = []
        for k in fila:
            a = previas[k][zona]
            t = Image.fromarray((np.moveaxis(a, 0, -1) * 255 + 0.5).astype(np.uint8))
            t = t.resize((320, 320 * t.height // t.width))
            ImageDraw.Draw(t).text((4, 4), k, fill=(255, 255, 0))
            fila_img.append(t)
        tiles.append(fila_img)
    w = 320 * len(cols)
    h = sum(f[0].height for f in tiles)
    lam = Image.new("RGB", (w, h))
    y = 0
    for f in tiles:
        for i, t in enumerate(f):
            lam.paste(t, (i * 320, y))
        y += f[0].height
    lam.save("previa_%s_separacion_%s.jpg" % (VER, zona), quality=92)
dspx.log("RESUMEN " + json.dumps(res, ensure_ascii=False, default=float))
img.write(P)
dspx.clear_undo()
