"""Plancha a 100 % de las mismas zonas en varias finales (TIF). La de M31_HDR_v2 está girada 180° respecto a las de
DSPX: se gira para que las zonas coincidan. Uso: py -3.12 plancha_v2.py salida_carpeta nombre=ruta.tif[@girar] ..."""
import os
import sys
import numpy as np
import tifffile
from PIL import Image, ImageDraw

out = sys.argv[1]
ims = []
for arg in sys.argv[2:]:
    nom, ruta = arg.split("=", 1)
    girar = ruta.endswith("@girar")
    ruta = ruta.replace("@girar", "")
    a = tifffile.imread(ruta).astype(np.float32)
    a = a / (65535.0 if a.max() > 255 else 255.0)
    a = a[..., :3]
    if girar:
        a = a[::-1, ::-1]
    ims.append((nom, a))
H, W = ims[0][1].shape[:2]
# estrellas de referencia: una brillante y una media del campo, lejos de las galaxias, en la primera imagen
L = ims[0][1].mean(-1)
yy, xx = np.ogrid[:H, :W]
lejos = ((yy - 2047) ** 2 + (xx - 3022) ** 2 > 1600 ** 2) & ((yy - 2869) ** 2 + (xx - 3502) ** 2 > 300 ** 2) & \
        ((yy - 673) ** 2 + (xx - 3452) ** 2 > 400 ** 2)
lejos[:100], lejos[-100:], lejos[:, :100], lejos[:, -100:] = False, False, False, False
Ls = np.where(lejos, L, 0)
yb, xb = np.unravel_index(np.argmax(Ls), Ls.shape)
v = np.sort(Ls[::3, ::3].ravel())
obj = v[int(len(v) * 0.9995)]
cand = np.argwhere((np.abs(Ls - obj) < 0.02) & lejos)
ym, xm = cand[len(cand) // 2]
zonas = [("completa", None), ("nucleo_M31", (2047, 3022, 300)), ("bulbo_M31", (2047 + 250, 3022 - 300, 200)),
         ("M32", (2869, 3502, 150)), ("M110", (673, 3452, 200)), ("estrella_brillante", (yb, xb, 60)),
         ("estrella_media", (ym, xm, 40))]
for z, c in zonas:
    tiles = []
    for nom, a in ims:
        if c is None:
            t = Image.fromarray((np.clip(a[::6, ::6], 0, 1) * 255 + .5).astype(np.uint8))
        else:
            y, x, r = c
            t = Image.fromarray((np.clip(a[y - r:y + r, x - r:x + r], 0, 1) * 255 + .5).astype(np.uint8))
            if t.width < 500:
                t = t.resize((t.width * (500 // t.width), t.height * (500 // t.width)), Image.NEAREST)
        ImageDraw.Draw(t).text((6, 6), nom, fill=(255, 255, 0))
        tiles.append(t)
    w = sum(t.width for t in tiles) + 6 * (len(tiles) - 1)
    lam = Image.new("RGB", (w, tiles[0].height))
    x0 = 0
    for t in tiles:
        lam.paste(t, (x0, 0))
        x0 += t.width + 6
    lam.save(os.path.join(out, "plancha_%s.jpg" % z), quality=92)
print("estrella brillante", yb, xb, "media", ym, xm)
