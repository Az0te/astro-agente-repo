"""Compara la separación de estrellas en lineal (abrir con --file el lineal tras deconvolución y SPCC): StarXTerminator,
StarNet2 y Deep Star Removal de DSPX, cada uno solo y con nuestra máscara de núcleos (versión 2: se devuelve sólo la
parte LISA de lo que quitó dentro de la máscara, así dentro queda el mismo ruido que fuera, y transición ancha).
Mide por galaxia (M31, M32, M110): luz del núcleo que se queda en la starless, núcleo en la capa de estrellas (el
«punto estelar»), escalón radial en el borde de la máscara; halos que deja en la starless alrededor de las estrellas
brillantes, y estrellas que se quedan. Previas con el mismo estirado de cada zona, lado a lado. Guarda cada candidato.
Fuera de DSPX (sus scripts no pueden lanzar StarXTerminator y StarNet2 no está configurado en DSPX): SXT por rc-astro
(rc.py), StarNet2 por su CLI con --linear, y el Deep Star Removal de DSPX desde dsr.npy (dsr_npy.py).
Uso: py -3.12 separar_fuera.py prestar.xisf dsr.npy carpeta_salida prefijo"""
import os
import subprocess
import sys
import tempfile
import xisf
import tifffile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "sas", "herramientas"))
import json
import os
import time

import numpy as np
from PIL import Image, ImageDraw

import cielo
import rc
import medidas as M

import os  # noqa: E402,F811
P = np.array(np.moveaxis(xisf.XISF.read(sys.argv[1]), -1, 0), dtype=np.float32)
DSR = np.load(sys.argv[2]).astype(np.float32)
OUT, VER = sys.argv[3], sys.argv[4]
os.makedirs(OUT, exist_ok=True)


class _D:
    @staticmethod
    def log(t, *a):
        print(t, flush=True)


dspx = _D()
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
        idx = [i for i in (1, 3, 6, 10, 20, 40, 80, 120, 160) if i < len(q)]
        m[k] = {"nucleo_en_starless_pct": round(100 * float(np.median(LS[caja]) - cielo0) / max(float(np.median(LP[caja])) - cielo0, 1e-9), 1),
                "pico_en_estrellas_pct": round(100 * float(LE[cy - 4:cy + 5, cx - 4:cx + 5].max()) / max(float(LP[cy, cx]), 1e-9), 1),
                "perfil_starless_pct_r": [round(100 * float(v), 0) for v in q[idx] if np.isfinite(v)],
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
    np.save(os.path.join(OUT, "%s_sep_%s_starless.npy" % (VER, nom)), S.astype(np.float32))
    np.save(os.path.join(OUT, "%s_sep_%s_estrellas.npy" % (VER, nom)), E.astype(np.float32))


def _mtf(x, m):
    return ((m - 1) * x) / ((2 * m - 1) * x - m)


def starnet(p):
    """StarNet2 CLI sólo acepta 8/16 bit: estirado MTF enlazado (sombras −2,8 MAD, fondo 0,25, como el modo lineal
    de DSPX y de StarNet), 16 bit, StarNet2 sin --linear y estirado inverso."""
    exe = r"D:\Astronomia\Siril\starnet2_win_2.6.2-0242_ORT_x64_cli\starnet2.exe"
    s = p[:, ::4, ::4]
    med = float(np.median(s))
    mad = 1.4826 * float(np.median(np.abs(s - med)))
    c0 = max(0.0, med - 2.8 * mad)
    x = np.clip((p - c0) / (1 - c0), 0, 1)
    mx = (med - c0) / (1 - c0)
    m = float(_mtf(mx, 0.25))          # MTF(mx, m) = 0.25  ⇔  m = MTF(mx, 0.25)
    y = _mtf(x, m)
    tmp = tempfile.mkdtemp(prefix="sn2_")
    ent, sal = os.path.join(tmp, "in.tif"), os.path.join(tmp, "out.tif")
    tifffile.imwrite(ent, (np.moveaxis(np.clip(y, 0, 1), 0, -1) * 65535 + 0.5).astype(np.uint16))
    r = subprocess.run([exe, "-i", ent, "-o", sal, "-s", "128"], capture_output=True, text=True,
                       cwd=os.path.dirname(exe), timeout=7200)
    if not os.path.exists(sal):
        raise RuntimeError((r.stderr or r.stdout)[-400:])
    a = tifffile.imread(sal).astype(np.float32) / 65535.0
    ys = np.moveaxis(a, -1, 0)
    xs = _mtf(np.clip(ys, 0, 1), 1 - m)
    return np.ascontiguousarray((xs * (1 - c0) + c0).astype(np.float32))


def correr(proc, **aj):
    t0 = time.time()
    if proc == "sxt":
        S = rc.correr(P, "sxt")[0]
    elif proc == "starnet2":
        S = starnet(P)
    else:
        S = DSR
    dspx.log("PASO %s en %.0f s" % (proc, time.time() - t0))
    return np.asarray(S, dtype=np.float32)


previas["original"] = recortes(P, KK)
res = []
_lista = (("sxt", "sxt", {}), ("starnet2", "starnet2", {}), ("dsr", "dsr", {}))
for nom, proc, aj in _lista:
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
    lam.save(os.path.join(OUT, "previa_%s_separacion_%s.jpg" % (VER, zona)), quality=92)
dspx.log("RESUMEN " + json.dumps(res, ensure_ascii=False, default=float))
