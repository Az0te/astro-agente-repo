"""Visibilidad de estrellas con una lista común de picos (capa StarNet2 alineada de v1f) sobre la imagen recombinada,
para comparar con la v2: pico 3×3 − mediana del anillo 8–12 px ≥ 0,10. Uso: vis_comun.py starless.xisf estrellas.npy cand.json"""
import json, sys
import numpy as np, xisf
import debil, medidas as M
D = r"D:\Astronomia\Master\master\M31\DSPX_v1"
E0 = np.load(D + r"\sep_v1f\v1f_sep_starnet2_estrellas_alineadas.npy")
L0 = E0.mean(0); H, W = L0.shape
ys, xs = debil.picos_estrellas(L0, kappa=10)
ok = (ys > 15) & (xs > 15) & (ys < H - 30) & (xs < W - 30); ys, xs = ys[ok], xs[ok]
del E0, L0
S = np.array(np.moveaxis(xisf.XISF.read(sys.argv[1]), -1, 0), dtype=np.float32)
E = np.load(sys.argv[2]).astype(np.float32)
Lb = M.lum(E); mk = M.px_estrella(Lb)
yy, xx = np.mgrid[-12:13, -12:13]; an = (np.hypot(yy, xx) >= 8) & (np.hypot(yy, xx) <= 12)


def asinh_pc(p90):
    v = E[:, mk].mean(0); lo, hi = 0.0, np.log(1e8)
    for _ in range(30):
        s = np.exp((lo + hi) / 2)
        if np.percentile(np.arcsinh(s * v) / np.arcsinh(s), 90) < p90: lo = np.log(s)
        else: hi = np.log(s)
    s = np.exp((lo + hi) / 2); return np.arcsinh(s * np.clip(E, 0, 1)) / np.arcsinh(s)


def asinh_color(p90):
    Ls = np.maximum(Lb, 1e-7); v = Lb[mk]; lo, hi = 0.0, np.log(1e8)
    for _ in range(30):
        s = np.exp((lo + hi) / 2)
        if np.percentile(np.arcsinh(s * v) / np.arcsinh(s), 90) < p90: lo = np.log(s)
        else: hi = np.log(s)
    s = np.exp((lo + hi) / 2); Lt = np.arcsinh(s * Ls) / np.arcsinh(s)
    q = E * (Lt / Ls)[None]; mx = q.max(0); q = np.where(mx > 1, q / np.maximum(mx, 1e-6)[None], q)
    t = np.clip((Lt - 0.35) / 0.5, 0, 1); w = (t * t * (3 - 2 * t))[None]
    return (1 - w) * q + w * asinh_pc(p90)


for c in json.load(open(sys.argv[3])):
    Fl = M.lum(1 - (1 - S) * (1 - asinh_color(c["p90"])))
    v = np.array([Fl[y-12:y+13, x-12:x+13][11:14, 11:14].max() - np.median(Fl[y-12:y+13, x-12:x+13][an]) for y, x in zip(ys, xs)])
    print(c, "visibles_comun_pct", round(100 * float((v >= 0.10).mean()), 1), flush=True)
