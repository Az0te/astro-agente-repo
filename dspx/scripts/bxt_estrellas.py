"""Capa de estrellas más compacta: BlurX (sólo estrellas, no estelar 0) sobre el lineal antes de separar, StarNet2,
capa = BXT − starless y R/B alineados con G (alinear_canales.py). Uso:
py -3.12 bxt_estrellas.py prestar.xisf carpeta fuerza [fuerza...]"""
import os
import subprocess
import sys
import tempfile
import numpy as np
import tifffile
import xisf
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "sas", "herramientas"))
import rc  # noqa: E402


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



P = np.array(np.moveaxis(xisf.XISF.read(sys.argv[1]), -1, 0), dtype=np.float32)
out = sys.argv[2]
aqui = os.path.dirname(os.path.abspath(__file__))
for f in sys.argv[3:]:
    q = rc.correr(P, "bxt", stars=float(f), nonstellar=0.0)
    S = starnet(q)
    E = np.clip(q - S, 0, 1).astype(np.float32)
    ruta = os.path.join(out, "estrellas_bxt%03d.npy" % round(100 * float(f)))
    np.save(ruta, E)
    subprocess.run([sys.executable, os.path.join(aqui, "alinear_canales.py"), ruta, ruta.replace(".npy", "_alin.npy")], check=True)
    print("HECHO", ruta, flush=True)
