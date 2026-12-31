"""Partes comunes de los scripts de DSPX. Nada depende de un objeto, un equipo ni un tamaño de imagen: las zonas se miden
en cada imagen y las distancias van en proporción a su lado mayor.

Dentro de DSPX, medidas.py y compañía deben estar en esta carpeta (los copia el instalador). Fuera de DSPX se usan los de
sas/herramientas si no hay copia aquí."""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import numpy as np

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.join(AQUI, "..", "..", "sas", "herramientas"))
try:
    import cielo
    import medidas as M
except ImportError as e:
    raise ImportError("Falta %s.py junto a los scripts de DSPX. Cópialo de sas/herramientas o ejecuta el instalador."
                      % e.name) from e

# cielo objetivo y ruido relativo máximo tras estirar, por tipo de objeto (los de la guía, no lineal 1)
TIPOS = {"galaxia": (0.07, 0.12), "nebulosa": (0.10, 0.15), "cumulo": (0.10, 0.15), "oscura": (0.12, 0.20)}


# ---------------------------------------------------------------- zonas

def mad(x):
    return 1.4826 * float(np.median(np.abs(x - np.median(x))))


def lado(p):
    return max(p.shape[-2:])


def centro_objeto(L, z):
    """(x, y) de lo más brillante del objeto a escala extensa: una estrella suelta no gana."""
    b = max(1, lado(L) // 1500)
    h, w = L.shape[0] // b * b, L.shape[1] // b * b
    # mínimo por bloques: quita estrellas antes de suavizar
    m = L[:h, :w].reshape(h // b, b, w // b, b).min(axis=(1, 3)) if b > 1 else L[:h, :w]
    s = cielo._blur3(m.astype(np.float32), max(3, lado(L) // (250 * b)))
    obj = z["a_px"](z["obj_c"])[:h, :w][::b, ::b][:s.shape[0], :s.shape[1]]
    s = np.where(obj, s, -1) if obj.any() else s
    j, i = np.unravel_index(int(np.argmax(s)), s.shape)
    return int(i * b + b // 2), int(j * b + b // 2)


class Zonas:
    """Cielo, objeto y zona más brillante (núcleo) de una imagen (canales, alto, ancho)."""

    def __init__(self, p):
        self.H, self.W = p.shape[-2:]
        self.L = M.lum(p)
        self.z = M.zonas_objeto_cielo(p)
        self.cx, self.cy = centro_objeto(self.L, self.z)
        self.r = max(8, int(0.04 * lado(p)))
        yy, xx = np.ogrid[:self.H, :self.W]
        d2 = (yy - self.cy) ** 2 + (xx - self.cx) ** 2
        self.nucleo = d2 < self.r ** 2
        fuera = self.z["obj_px"] & (d2 > (2 * self.r) ** 2)       # el objeto sin su centro
        for m in (fuera, self.z["obj_px"], ~self.z["est_px"]):
            if m.sum() > 2000:
                self.objeto = m
                break
        else:
            self.objeto = np.ones((self.H, self.W), bool)

    def celdas_cielo(self):
        ys, xs, S = self.z["medidas"]["_celdas"]
        return [(slice(y * S, (y + 1) * S), slice(x * S, (x + 1) * S)) for y, x in zip(ys, xs)]

    def celdas_objeto(self):
        S = self.z["S"]
        return [(slice(y * S, (y + 1) * S), slice(x * S, (x + 1) * S)) for y, x in zip(*np.nonzero(self.z["obj_c"]))]


def ruido_celdas(x, celdas):
    """Ruido mediano por celda: un gradiente de lado a lado del cielo no cuenta como ruido."""
    return float(np.median([mad(x[c]) for c in celdas])) if celdas else 0.0


def recorte(a, cx, cy, ancho, alto):
    """Ventana de una imagen (canales, alto, ancho) centrada donde se pueda, sin salirse."""
    H, W = a.shape[-2:]
    ancho, alto = min(ancho, W), min(alto, H)
    x0, y0 = int(np.clip(cx - ancho // 2, 0, W - ancho)), int(np.clip(cy - alto // 2, 0, H - alto))
    return a[..., y0:y0 + alto, x0:x0 + ancho]


# ---------------------------------------------------------------- archivos

def limpiar_nombre(t):
    return re.sub(r"[^\w\-]+", "_", os.path.splitext(os.path.basename(str(t or "")))[0]).strip("_") or "imagen"


def prefijo(img, params=None):
    """Prefijo de los archivos: el parámetro «prefijo» o el nombre de la imagen."""
    return limpiar_nombre((params.get("prefijo") if params is not None else "") or img.name)


def tipo(params, obligatorio=True):
    """El tipo de objeto elegido en la ventana de ajustes, con --param tipo=… o como argumento (Run Script File). DSPX sólo
    abre la ventana desde el panel Scripts o el editor; por las demás vías entraba el valor por defecto sin avisar, así que
    sin elegir se para antes de empezar (obligatorio=False: devuelve «», para preguntarlo después)."""
    t = str(params.get("tipo") or "")
    if t not in TIPOS:
        args = [a.strip().lower().replace("tipo=", "").lstrip("-") for a in sys.argv[1:]]
        t = next((a for a in args if a in TIPOS), "")
    if not t and not obligatorio:
        return ""
    if not t:
        raise SystemExit("Falta el tipo de objeto. Lanza el script desde Scripts > Scripts... y elígelo en la ventana, o "
                         "con Run Script File escribe uno de estos en los argumentos: " + ", ".join(sorted(TIPOS)) + ".")
    print("Tipo de objeto: " + t, flush=True)
    return t


def leer_json(nombre):
    """Ajustes opcionales en tmp/<nombre>; None si no están."""
    ruta = os.path.join(AQUI, "tmp", nombre)
    if not os.path.exists(ruta):
        return None
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


def leer_xisf(ruta):
    import xisf
    a = xisf.XISF.read(ruta)
    if a.ndim == 3 and a.shape[-1] in (1, 3):
        a = np.moveaxis(a, -1, 0)
    return np.ascontiguousarray(a if a.ndim == 3 else a[None], dtype=np.float32)


def previas(q, nombre, cx, cy):
    """JPG de la imagen entera reducida y de una zona al 100 %. Sin Pillow (el Python de DSPX no lo trae) no hace nada."""
    try:
        from PIL import Image
    except ImportError:
        return False
    k = max(1, lado(q) // 1600)
    for suf, a in (("completa", q[:, ::k, ::k]), ("detalle", recorte(q, cx, cy, 1600, 1200))):
        a = np.moveaxis(np.broadcast_to(a, (3,) + a.shape[1:]), 0, -1)
        Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)).save("previa_%s_%s.jpg" % (nombre, suf), quality=90)
    return True


# ---------------------------------------------------------------- ruido (criterio de ruidoCandidatos)

class Ruido:
    """Mide candidatos de reducción de ruido frente a la imagen de partida."""

    def __init__(self, p):
        self.p, self.zonas = p, Zonas(p)
        self.L0, self.z = self.zonas.L, self.zonas.z
        self.c0, self.rec0 = self.z["medidas"], M.recortes(p)
        self.zb = M.zona_brillante(self.L0, self.z)
        self.e0 = M.energia_brillante(self.L0, self.zb, self.z["cielo_px"]) if self.zb is not None else None

    def medir(self, q):
        def r(v, n):
            return None if v is None else round(float(v), n)
        L, c, rec, cel = M.lum(q), M.cielo(q), M.recortes(q), self.zonas.celdas_cielo()
        e1 = M.energia_brillante(L, self.zb, self.z["cielo_px"]) if self.zb is not None else None
        perd = max(0.0, 100.0 * (1.0 - e1 / self.e0)) if self.e0 and e1 is not None else None
        re_ = M.residual_estructura(self.L0, L)
        re_obj = M.residual_estructura(self.L0, L, zona=self.z["obj_px"]) if self.z["obj_px"].any() else None
        m = {"ruido_vs_antes": r(c["ruido"] / max(self.c0["ruido"], 1e-12), 3),
             "ruido_canal_vs_antes": [r(ruido_celdas(q[k], cel) / max(ruido_celdas(self.p[k], cel), 1e-12), 3)
                                      for k in range(q.shape[0])],
             "detalle_perdido_pct": r(perd, 1), "residual_estructura": r(re_, 2),
             "residual_estructura_objeto": r(re_obj, 2), "no_cumple": []}
        if m["ruido_vs_antes"] < 0.25:
            m["no_cumple"].append("fondo muerto")
        if rec["altos_pct"] - self.rec0["altos_pct"] > 0.01 or rec["ceros_pct"] - self.rec0["ceros_pct"] > 0.01:
            m["no_cumple"].append("recortes nuevos")
        m["solo_ruido"] = all(v is None or v <= 2.0 for v in (re_, re_obj))
        if not m["solo_ruido"] and (perd or 0) > 3:
            m["no_cumple"].append("lo quitado tiene estructura y se pierde detalle")
        return m


def elegir_ruido(res):
    """El que más ruido quita perdiendo < 10 % del detalle del objeto. Sin zona brillante que medir (cúmulos, campos
    vacíos) decide sólo que lo quitado sea ruido. None si ninguno cumple."""
    ok = [m for m in res if not m["no_cumple"] and (m["detalle_perdido_pct"] or 0) < 10
          and (m["detalle_perdido_pct"] is not None or m["solo_ruido"])]
    pref = [m for m in ok if m["solo_ruido"]] or ok
    return min(pref, key=lambda m: (round(m["ruido_vs_antes"] / 0.03), m["detalle_perdido_pct"] or 0)) if pref else None


# ---------------------------------------------------------------- StarNet2

def starnet_exe():
    """StarNet2: variable STARNET2_EXE, config.json de AstroPilot, PATH o carpetas habituales."""
    cands = [os.environ.get("STARNET2_EXE")]
    for d in (".setiastropilot", ".sirilastropilot"):
        try:
            with open(os.path.join(os.path.expanduser("~"), d, "config.json"), encoding="utf-8") as f:
                cands.append(json.load(f).get("starnet2"))
        except (OSError, ValueError):
            pass
    cands.append(shutil.which("starnet2"))
    for base in (os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA"), "/opt", "/usr/local"):
        if base:
            for pat in ("StarNet*/starnet2*", "StarNet*/bin/starnet2*"):
                cands += [x for x in sorted(glob.glob(os.path.join(base, pat))) if x.endswith(".exe") or os.access(x, os.X_OK)]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def _mtf(x, m):
    return ((m - 1) * x) / ((2 * m - 1) * x - m)


def starnet(p):
    """Imagen lineal sin estrellas con la línea de comandos de StarNet2, que sólo acepta 8/16 bit: estirado MTF enlazado
    (sombras −2,8 MAD, fondo 0,25), 16 bit y estirado inverso."""
    import tifffile
    exe = starnet_exe()
    if not exe:
        raise RuntimeError("No encuentro StarNet2. Pon su ruta en la variable STARNET2_EXE.")
    s = p[:, ::4, ::4]
    med = float(np.median(s))
    c0 = max(0.0, med - 2.8 * mad(s))
    m = float(_mtf((med - c0) / (1 - c0), 0.25))          # MTF(fondo, m) = 0,25
    y = _mtf(np.clip((p - c0) / (1 - c0), 0, 1), m)
    y = np.broadcast_to(y, (3,) + y.shape[1:])
    tmp = tempfile.mkdtemp(prefix="sn2_")
    try:
        ent, sal = os.path.join(tmp, "in.tif"), os.path.join(tmp, "out.tif")
        tifffile.imwrite(ent, (np.moveaxis(np.clip(y, 0, 1), 0, -1) * 65535 + 0.5).astype(np.uint16), photometric="rgb")
        r = subprocess.run([exe, "-i", ent, "-o", sal, "-s", "128"], capture_output=True, text=True,
                           cwd=os.path.dirname(exe), timeout=7200)
        if not os.path.exists(sal):
            raise RuntimeError("StarNet2 falló: " + (r.stderr or r.stdout)[-400:])
        a = np.moveaxis(tifffile.imread(sal).astype(np.float32) / 65535.0, -1, 0)[:p.shape[0]]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return np.ascontiguousarray((_mtf(np.clip(a, 0, 1), 1 - m) * (1 - c0) + c0).astype(np.float32))
