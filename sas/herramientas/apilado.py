# SetiAstroPilot — inventario y apilado de subs (pasos 2–4 lineales) sin el Stacking Suite de SASpro.
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# inventarioSubs: lee las cabeceras (sin abrir las imágenes) y agrupa lights por filtro, exposición, gain, offset y
#   tamaño, y dentro de cada grupo por noche. Busca para cada grupo su master dark (en el árbol o en la biblioteca) y
#   para cada noche su master flat (en la raíz de la noche, por filtro) o los flats brutos para hacerlo.
# apilarCandidatos: un grupo (un filtro) por llamada. Calibra cada light (dark, flat, píxeles calientes del dark y
#   fríos del flat), mide estrellas, FWHM, excentricidad y cielo, descarta los peores por noche (k MAD, como mucho un
#   30 %), alinea por estrellas (astroalign de SASpro) contra la mejor toma o contra un master dado (así todos los
#   filtros salen en la misma rejilla), normaliza y apila por franjas con winsorized 3/3 y MAD 3/3 alrededor de la
#   mediana, con y sin pesos 1/σ². Mide cada candidato y recomienda como Siril: el de menos ruido con la FWHM a menos
#   de un 3 % de la mejor. Guarda FITS de 32 bits y abre el recomendado.
#   drizzle ('auto' por defecto, módulo drizzle.py): con dithering suficiente añade Bayer drizzle ×1 en OSC (cada
#   fotosito a su canal, sin debayer) y ×2 solo con submuestreo (FWHM mediana < 2 px y ≥ 50 tomas), con los pesos y el
#   rechazo del mejor apilado normal; un ×2 solo se recomienda si afina la FWHM un 5 % (con drizzle decide el
#   ruido a escala gruesa, bloques de 8×8 px nativos: por píxel el núcleo del drizzle parece más limpio sin serlo).
# Los ficheros del usuario no se tocan: las tomas calibradas y alineadas van a <salida>/_trabajo_apilado y se borran.

import math
import os
import re
import shutil
import time
import warnings
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

import herramientas as H
import multicapa as _multicapa
import tomas_estrellas as TE
import cometas as _C
import drizzle as _DZ
import medidor_psf as MP
import alineado as AL
import frecuencias as FR

_r = H._r
EXT = (".fit", ".fits", ".fts", ".xisf")
# Biblioteca de master darks: SETIASTROPILOT_BIBLIOTECA_DARKS o biblioteca_darks en ~/.setiastropilot/config.json; la
# de Rafael sólo de respaldo y sólo si existe (27 dic 2026: estaba fija y en otro equipo no vale).
BIBLIOTECA_DARKS_RESPALDO = Path(r"D:\Astronomia\Master\MASTER DARKS")


def _biblioteca_darks():
    v = os.environ.get("SETIASTROPILOT_BIBLIOTECA_DARKS") or H._config().get("biblioteca_darks")
    if v:
        return Path(v)
    return BIBLIOTECA_DARKS_RESPALDO if BIBLIOTECA_DARKS_RESPALDO.is_dir() else None
CARPETAS_FUERA = ("rechazados", "_rechazados", "wbpp", "_trabajo_apilado", "apilado_cometa", "masters", "_python_malos",
                  "_flats_trabajo", "prev")
TIPOS = (("darkflat", ("dark flat", "darkflat", "flatdark", "flat dark")), ("bias", ("bias", "offset")),
         ("flat", ("flat",)), ("dark", ("dark",)), ("light", ("light", "science", "object")))
CARPETAS_TIPO = (("darkflat", ("darkflat", "flatdark", "darkflats", "flatdarks")), ("bias", ("bias", "biases")),
                 ("flat", ("flat", "flats")), ("dark", ("dark", "darks")), ("light", ("light", "lights")))


# --- Cabeceras ------------------------------------------------------------------------------------------------


# --- Anti-cuelgues -------------------------------------------------------------------------------------------------
# SASpro 2.2.3 se quedó dos veces parado (0 % de CPU, sin error) al empezar el alineado del SEGUNDO apilado de la
# misma sesión (M31, 13-dic), con el alineado en 4 hilos (astroalign + warpAffine) tras la integración y el drizzle
# numba en paralelo del primero. La primera pasada de cada sesión iba siempre bien. Por eso:
#  - el alineado va por defecto en el hilo principal, sin pool (HILOS_ALINEADO = 1);
#  - con pool (HILOS_ALINEADO > 1), espera máxima por toma (MAX_ESPERA_TOMA_S) y cierre sin esperar en un finally;
#  - registro con hora de cada fase en <salida>/registro_apilado_<grupo>.txt;
#  - vigilante (faulthandler): si en VIGILANTE_S no hay ni un latido, vuelca la pila de TODOS los hilos al registro
#    (lo mismo que un py-spy dump, sin instalar nada) para ver dónde se ha parado.
# 31-dic: con 4 hilos en SASpro 2.3.x se colgó también en la PRIMERA pasada de la sesión (LBN 788, 76 tomas: 0 % de
# CPU nada más empezar el alineado, ninguna toma alineada en 8 min). Se queda en 1. Fuera de SASpro (Python 3.12,
# paquete independiente) el mismo caso da «access violation»: el núcleo numba parallel=True de astroalign (capa omp) y
# el alineado fino no admiten varios hilos a la vez. Con un candado en esas partes no se cae, pero tarda MÁS (3,0 min
# frente a 1,6 en 1 hilo): astroalign ya usa todos los núcleos por dentro. No merece la pena.
HILOS_ALINEADO = 1          # 0 = automático (hasta 4 hilos)
# Calibración (15-dic): la lectura sigue en el hilo principal (ctx.load_image de SASpro), y dark/flat/cosmética,
# debayer, medida de estrellas y guardado van en HILOS_CALIBRADO hilos (numpy/OpenCV/scipy sueltan el GIL). El
# debayer de SASpro va con un candado, de uno en uno. No son procesos: dentro de SASpro (PyInstaller) un proceso nuevo
# arrancaría otro SASpro. 1 = como antes, todo en serie. Mismo resultado bit a bit (probado con 24 tomas de M31).
HILOS_CALIBRADO = 8         # 31-dic: de 3 a 8 (la medida de estrellas era lo que más tardaba; el debayer sigue de uno en uno)
# Candidato por frecuencias: tomas preparadas a la vez (leer, medir la PSF y transformar); misma suma y mismo orden,
# resultado idéntico bit a bit al de 1 (probado con datos sintéticos el 31-dic).
HILOS_FRECUENCIAS = 4
# Alineado fino (29-dic): tras la matriz de astroalign (semejanza con ≤ 50 estrellas) se ajusta con TODAS las estrellas
# medidas un modelo con distorsión y se interpola con ese mapa. En LBN 788 (SQA106, con cambio de meridiano) el error
# sistemático baja de 0,26 px de media (0,76 en esquinas) a 0,03 y la FWHM del master un 0,6 %; con campos anchos o
# varias noches pesa más. Modelos: semejanza, afin, homografia, poli2, poli3, poli4 (alineado.py); None = como antes.
# Por defecto poli3 (29-dic, comparado con las mismas tomas): en LBN 788 (100 × 180 s) poli3 da a²−b² 0,190 frente a
# 0,197 con semejanza (esquina sup. der. 0,240 frente a 0,278); en IC 63 (78 × 120 s) fue al revés, 0,153 frente a
# 0,143, con dos esquinas peores en semejanza. Ninguno gana siempre: semejanza sigue elegible con
# apilado.ALINEADO_MODELO = "semejanza".
ALINEADO_MODELO = "poli3"
# Selección previa de tomas (29-dic): nota conjunta por noche, n = estrellas·(1−exc)·(FWHM_med/FWHM)·(fondo_med/fondo)
# dividida por su mediana; fuera las que queden por debajo de 1 − K_NOTA·1,4826·MAD. En IC 63 (10-oct, 102 tomas de
# 120 s) quita justo las 24 del crepúsculo (20:51–21:44, notas 0,54–0,63 frente a ≥ 0,80 del resto) y es estable entre
# k 1,5 y 2,0; el criterio por métricas sueltas con k 2,5 quitaba 20, 6 de ellas buenas. Se aplica SIEMPRE, también a
# las noches con lista de aprobados (la lista dice qué lights entran, no que sean buenos).
K_NOTA = 2.0
MIN_TOMAS_SELECCION = 6
MAD_NOTA_MIN = 0.05
# Corte fijo además del de MAD: fuera también toda toma cuya nota SIN fondo, estrellas·(1−exc)·(FWHM_med/FWHM) entre su
# mediana, quede por debajo de dos tercios. En LBN 788 (07-dic, 100 × 180 s) la calidad cambia mucho en la noche (MAD de la
# nota 0,35) y el corte por MAD caía en 0,31: entraban las de 01:55–02:40 con FWHM 3,8–4,9 px frente a 2,5. El fondo no
# entra en este corte: un cielo más claro ya lo castigan los pesos 1/σ², y con él salían las 18 de la tarde (fondo ×1,5–1,9).
NOTA_MIN = 0.67
# segunda vuelta, entre noches (30-dic; medidas de 4018 lights de SQA106: IC 63 11-oct a 5,1 px frente a 2,2, M31 7-sep a
# 3,1 frente a 2,1): FWHM frente a la mediana del grupo y tope del total quitado
FWHM_ENTRE_NOCHES = 1.3
MAX_ENTRE_NOCHES = 0.5
AVISO_FRACCION_MALAS = 0.2
# Pesos (29-dic): 1/σ² entre FWHM^p con la FWHM de cada toma. En LBN 788, p = 1 afina un 1,1 % sin subir el ruido;
# p = 2, 1,6 % con +1,4 % de ruido; p = 4, 2,8 % y +4,4 %. 0 = solo 1/σ².
POTENCIA_PESOS = 1.0
# Candidato nítido por frecuencias (frecuencias.py), sobre el primer método de rechazo con pesos: suelo de la MTF.
# 0,1 → FWHM −2,3 %, ruido grueso −0,4 %, por píxel +1 %; 0,05 → −3,0 % y +2,8 %. None = no hacerlo.
FRECUENCIAS_SUELO = 0.10
# Fotositos calientes persistentes (los que el dark no marca): se buscan en una muestra de tomas calibradas.
CALIENTES_MUESTRA = 16
MAX_ESPERA_TOMA_S = 600
VIGILANTE_S = 900


class _Bitacora:
    activa = None

    def __init__(self, ruta):
        import faulthandler
        self._fh = faulthandler
        self.ruta = Path(ruta)
        self.f = open(self.ruta, "a", encoding="utf-8", buffering=1)
        self.t0 = time.time()
        _Bitacora.activa = self
        self.fase("inicio")

    def fase(self, txt):
        self.f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  +{(time.time() - self.t0) / 60:6.1f} min  {txt}\n")
        self.f.flush()
        self.latido()

    def latido(self):
        try:
            self._fh.dump_traceback_later(VIGILANTE_S, repeat=True, file=self.f)
        except Exception:
            pass

    @classmethod
    def cerrar_activa(cls, txt="fin"):
        b, cls.activa = cls.activa, None
        if b is None:
            return
        try:
            b._fh.cancel_dump_traceback_later()
            b.fase(txt)
            b._fh.cancel_dump_traceback_later()
            b.f.close()
        except Exception:
            pass


class _EnLineaCal:
    """Mismo uso que un ThreadPoolExecutor, pero ejecuta en el sitio (HILOS_CALIBRADO = 1)."""
    def submit(self, fn, *a):
        from concurrent.futures import Future
        f = Future()
        try:
            f.set_result(fn(*a))
        except Exception as e:
            f.set_exception(e)
        return f

    def shutdown(self, **k):
        pass


def _ev():
    """Eventos de Qt (cometas._eventos) y latido del vigilante."""
    _C._eventos()
    if _Bitacora.activa is not None:
        _Bitacora.activa.latido()


class _Pasos(list):
    """Lista de pasos que además los apunta con hora en el registro."""
    def append(self, x):
        super().append(x)
        if _Bitacora.activa is not None:
            _Bitacora.activa.fase(str(x)[:300])


def _num(v):
    try:
        return float(str(v).strip().strip("'"))
    except (TypeError, ValueError):
        return None


def _cab_fits(ruta):
    """Cabecera FITS a mano: {clave: [valores]} (sin leer la imagen)."""
    k = defaultdict(list)
    with open(ruta, "rb") as f:
        for _ in range(60):
            b = f.read(2880)
            if len(b) < 2880:
                break
            for i in range(0, 2880, 80):
                c = b[i:i + 80].decode("ascii", "replace")
                n = c[:8].strip()
                if n == "END":
                    return k
                if c[8:10] != "= ":
                    continue
                v = c[10:]
                if v.lstrip().startswith("'"):
                    m = re.match(r"\s*'((?:[^']|'')*)'", v)
                    v = m.group(1).replace("''", "'").strip() if m else v.strip()
                else:
                    v = v.split("/")[0].strip()
                k[n].append(v)
    return k


def _cab_xisf(ruta):
    k = defaultdict(list)
    with open(ruta, "rb") as f:
        c = f.read(16)
        if c[:8] != b"XISF0100":
            return k
        xml = f.read(int.from_bytes(c[8:12], "little")).decode("utf-8", "replace")
    for n, v in re.findall(r'<FITSKeyword name="([^"]+)" value="([^"]*)"', xml):
        v = v.replace("&apos;", "'").replace("&quot;", '"').replace("&amp;", "&").strip()
        k[n.upper()].append(v[1:-1].strip() if v.startswith("'") and v.endswith("'") else v)
    m = re.search(r'<Image\b[^>]*>', xml)
    if m:
        g = re.search(r'geometry="(\d+):(\d+):(\d+)"', m.group(0))
        if g:
            k["NAXIS1"].append(g.group(1))
            k["NAXIS2"].append(g.group(2))
            k["NAXIS3"].append(g.group(3))
        t = re.search(r'imageType="([^"]+)"', m.group(0))
        if t:
            k["IMAGETYP"].append(t.group(1))
    return k


def _cabecera(ruta):
    k = _cab_xisf(ruta) if str(ruta).lower().endswith(".xisf") else _cab_fits(ruta)
    return {n: v[0] for n, v in k.items()}, " ".join(k.get("IMAGETYP", [])).lower()


def _tipo(tipos_txt, ruta):
    nombre = Path(ruta).name.lower()
    master = nombre.startswith("master") or "master" in tipos_txt
    for t, claves in TIPOS:
        if any(c in tipos_txt for c in claves):
            return t, master
    for t, claves in TIPOS:
        if any(c.replace(" ", "") in nombre.replace(" ", "") for c in claves) and master:
            return t, master
    for p in [x.lower() for x in Path(ruta).parts[:-1]][::-1]:
        for t, claves in CARPETAS_TIPO:
            if p in claves:
                return t, master
    return None, master


def _noche(ruta, cab):
    for p in Path(ruta).parts[::-1]:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p):
            return p
    f = cab.get("DATE-OBS") or cab.get("DATE-LOC")
    try:
        return (datetime.fromisoformat(str(f)[:19]) - timedelta(hours=12)).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return "sin_fecha"


def _raiz_noche(ruta, noche):
    for i, p in enumerate(Path(ruta).parts):
        if p == noche:
            return Path(*Path(ruta).parts[:i + 1])
    return Path(ruta).parent


def _filtro(cab):
    return str(cab.get("FILTER") or cab.get("FILTER1") or "sin filtro").strip()


def _ficha(ruta):
    cab, tt = _cabecera(ruta)
    t, master = _tipo(tt, ruta)
    exp = _num(cab.get("EXPTIME") or cab.get("EXPOSURE"))
    return {"ruta": str(ruta), "tipo": t, "master": master, "filtro": _filtro(cab), "exp": exp,
            "gain": _num(cab.get("GAIN")), "offset": _num(cab.get("OFFSET")),
            "tam": (int(_num(cab.get("NAXIS1")) or 0), int(_num(cab.get("NAXIS2")) or 0)),
            "temp": _num(cab.get("CCD-TEMP") or cab.get("SET-TEMP")), "instrumento": str(cab.get("INSTRUME") or ""),
            "bayer": str(cab.get("BAYERPAT") or "").strip().upper() or None, "noche": _noche(ruta, cab), "cab": cab}


def _recorrer(carpeta):
    out = []
    for p in sorted(Path(carpeta).rglob("*")):
        if p.suffix.lower() not in EXT or not p.is_file():
            continue
        rel = [x.lower() for x in p.relative_to(carpeta).parts[:-1]]
        if any(x in CARPETAS_FUERA or x.startswith("_") or x.endswith("_wbpp") for x in rel):
            continue
        try:
            out.append(_ficha(p))
        except OSError:
            continue
    return out


def _clave(f):
    return (f["filtro"], round(f["exp"] or 0, 2), f["gain"], f["offset"], f["tam"], f["bayer"])


def _nombre_grupo(k):
    return f"{k[0]} {k[1]:g}s gain {k[2]:g} offset {k[3]:g} {k[4][0]}x{k[4][1]}" if k[2] is not None else \
        f"{k[0]} {k[1]:g}s {k[4][0]}x{k[4][1]}"


def _mismo_filtro(a, b):
    n = lambda s: re.sub(r"[\s_\-]+", "", str(s).lower())
    return n(a) == n(b) or n(a).startswith(n(b)) or n(b).startswith(n(a))


def _buscar_dark(k, darks, biblioteca):
    """Master dark de la misma exposición (±1 s), gain y tamaño: del árbol primero, luego de la biblioteca."""
    cand = [d for d in darks if d["master"] and d["exp"] is not None and abs(d["exp"] - k[1]) <= 1.0
            and (d["tam"] == k[4] or d["tam"] == (0, 0)) and (d["gain"] is None or k[2] is None or d["gain"] == k[2])]
    if not cand and biblioteca and Path(biblioteca).is_dir():
        lib = [_ficha(p) for p in sorted(Path(biblioteca).glob("*")) if p.suffix.lower() in EXT]
        cand = [d for d in lib if d["tipo"] in ("dark", None) and d["exp"] is not None and abs(d["exp"] - k[1]) <= 1.0
                and d["tam"] == k[4] and (d["gain"] is None or k[2] is None or d["gain"] == k[2])]
    return cand


def _grupos(carpeta, biblioteca=None, aprobados=None):
    fichas = _recorrer(carpeta)
    lights = [f for f in fichas if f["tipo"] == "light" and not f["master"]]
    darks = [f for f in fichas if f["tipo"] == "dark"]
    flats = [f for f in fichas if f["tipo"] == "flat"]
    darkflats = [f for f in fichas if f["tipo"] in ("darkflat",) or (f["tipo"] == "dark" and f["exp"] and f["exp"] < 15)]
    lista, noches_lista = None, set()
    if aprobados:
        txt = Path(aprobados).read_text(encoding="utf-8", errors="replace").splitlines()
        lista = {Path(x.strip().strip('"')).name.lower() for x in txt if x.strip()}
        for f in lights:
            if Path(f["ruta"]).name.lower() in lista:
                noches_lista.add(f["noche"])
    g = defaultdict(list)
    fuera_lista = 0
    for f in lights:
        if lista is not None and f["noche"] in noches_lista and Path(f["ruta"]).name.lower() not in lista:
            fuera_lista += 1
            continue
        g[_clave(f)].append(f)
    grupos = []
    for k, ls in sorted(g.items(), key=lambda kv: str(kv[0])):
        por_noche = defaultdict(list)
        for f in ls:
            por_noche[f["noche"]].append(f)
        dk = _buscar_dark(k, darks, biblioteca)
        noches = []
        for n, fs in sorted(por_noche.items()):
            raiz = _raiz_noche(fs[0]["ruta"], n)
            mf = [x for x in flats if x["master"] and x["noche"] == n and _mismo_filtro(x["filtro"], k[0])
                  and x["tam"] == k[4]]
            if not mf:                                       # masters de flat por nombre en la raíz de la noche
                mf = [x for x in flats if x["master"] and Path(x["ruta"]).parent == raiz
                      and _mismo_filtro(x["filtro"], k[0])]
            brutos = [x for x in flats if not x["master"] and x["noche"] == n and _mismo_filtro(x["filtro"], k[0])]
            noches.append({"noche": n, "raiz": str(raiz), "lights": fs, "flat": mf[0]["ruta"] if mf else None,
                           "flats_brutos": brutos,
                           "darkflats": [x for x in darkflats if x["noche"] == n and not x["master"]],
                           "darkflat_master": [x for x in darkflats if x["noche"] == n and x["master"]]})
        grupos.append({"clave": k, "nombre": _nombre_grupo(k), "filtro": k[0], "exp": k[1], "noches": noches,
                       "dark": dk[0]["ruta"] if dk else None, "n": len(ls)})
    return grupos, {"lights": len(lights), "fuera_de_aprobados": fuera_lista, "noches_con_lista": sorted(noches_lista),
                    "darks": len(darks), "flats": len(flats)}


def _resumen_grupo(g):
    no = []
    if not g["dark"]:
        no.append(f"{g['nombre']}: sin master dark de {g['exp']:g} s (ni en el árbol ni en la biblioteca)")
    for n in g["noches"]:
        if not n["flat"] and not n["flats_brutos"]:
            no.append(f"{g['nombre']}, noche {n['noche']}: sin master flat ni flats brutos de {g['filtro']}")
    return {"grupo": g["nombre"], "filtro": g["filtro"], "exposicion_s": g["exp"], "lights": g["n"],
            "horas": _r(g["n"] * g["exp"] / 3600, 2), "dark": Path(g["dark"]).name if g["dark"] else None,
            "noches": [{"noche": n["noche"], "lights": len(n["lights"]),
                        "flat": Path(n["flat"]).name if n["flat"] else (f"se hará con {len(n['flats_brutos'])} flats brutos"
                                                                        if n["flats_brutos"] else None)}
                       for n in g["noches"]], "no_cumple": no}


def inventarioSubs(ctx, carpeta, aprobados=None, biblioteca_darks=None):
    """L2: grupos de lights (filtro, exposición, gain, offset, tamaño) por noche, con su master dark y su master flat
    por noche. 'aprobados': txt con una ruta por línea; en las noches que salen en la lista solo entran esos lights."""
    if not Path(carpeta).is_dir():
        raise FileNotFoundError(f"No existe la carpeta {carpeta}.")
    grupos, cuenta = _grupos(carpeta, biblioteca_darks or _biblioteca_darks(), aprobados)
    res = [_resumen_grupo(g) for g in grupos]
    return {"carpeta": str(carpeta), "cuenta": cuenta, "grupos": res,
            "no_cumple": [x for g in res for x in g["no_cumple"]],
            "siguiente": "apilarCandidatos con filtro=<filtro> y planSolo=true para comprobar escalas; luego sin planSolo."}


# --- Calibración -------------------------------------------------------------------------------------------------

def _leer(ctx, ruta):
    p, cab, meta = _multicapa._leer(ctx, ruta)
    p = np.asarray(p, np.float32)
    if np.nanmax(p) > 2.0:                                   # ADU: a 0–1 como los lights
        p = p / 65535.0
    return np.ascontiguousarray(p), cab, meta


def _master_flat_bruto(ctx, noche, filtro, salida_raiz):
    """Master flat de una noche desde flats y darkflats brutos (sin probar con datos reales: IC 1805 traía masters)."""
    fl = noche["flats_brutos"]
    texp = fl[0]["exp"] or 0
    dfs = [x for x in noche["darkflats"] if x["exp"] is not None and abs(x["exp"] - texp) <= 0.1]
    mdf = None
    if dfs:
        cubo = np.stack([_leer(ctx, x["ruta"])[0][0] for x in dfs])
        mdf = np.nanmedian(cubo, 0).astype(np.float32)
        del cubo
    elif noche["darkflat_master"]:
        mdf = _leer(ctx, noche["darkflat_master"][0]["ruta"])[0][0]
    cubo = []
    for x in fl:
        a = _leer(ctx, x["ruta"])[0][0]
        if mdf is not None:
            a = a - mdf
        a /= max(float(np.median(a[::3, ::3])), 1e-9)    # ::3 pasa por los cuatro fotositos del Bayer
        cubo.append(a)
        _ev()
    cubo = np.stack(cubo)
    out, _ = _C._reducir_cubo(cubo, "w33")
    ruta = Path(salida_raiz) / f"Master Flat {filtro} {texp:.2f}s {noche['noche']}.fits"
    _C._escribir_fits(ruta, out[np.newaxis], {"IMAGETYP": "Master Flat", "FILTER": filtro, "EXPTIME": texp,
                                              "NCOMBINE": len(fl)})
    return str(ruta), (f"master flat {filtro} de {noche['noche']} hecho con {len(fl)} flats"
                       f"{' y ' + str(len(dfs)) + ' darkflats' if dfs else (' y su master darkflat' if mdf is not None else ' SIN darkflat')}")


def _mapa_defectos(dark, flat_n):
    malos = np.zeros((dark if dark is not None else flat_n).shape[-2:], bool)
    n_cal = n_fri = 0
    if dark is not None:
        d = dark[0]
        med, sd = _C._mad(d[::2, ::2])
        cal = d > med + max(8 * sd, 4.0 / 65535)
        n_cal = int(cal.sum())
        malos |= cal
    if flat_n is not None:
        # fríos respecto a su propio fotosito del Bayer (en mono los cuatro valen lo mismo): un flat OSC tiene
        # cada canal a un nivel y comparar todos con la mediana global marcaba un canal entero.
        fri = np.zeros(flat_n.shape[-2:], bool)
        for a in (0, 1):
            for b in (0, 1):
                v = flat_n[0, a::2, b::2]
                fri[a::2, b::2] = v < 0.3 * float(np.median(v[::4, ::4]))
        n_fri = int(fri.sum())
        malos |= fri
    return malos, n_cal, n_fri


def _residuo_plano(p, mosaico):
    """Lo que sobresale cada fotosito de la mediana 3×3 de sus vecinos del mismo color."""
    cv2 = _C._cv2()
    r = np.empty_like(p)
    for dy, dx in (((0, 0), (0, 1), (1, 0), (1, 1)) if mosaico else ((None, None),)):
        sl = (slice(dy, None, 2), slice(dx, None, 2)) if mosaico else (slice(None), slice(None))
        sub = np.ascontiguousarray(p[sl])
        r[sl] = sub - cv2.medianBlur(sub, 3)
    return r


def _calientes_persistentes(planos, mosaico, k=1.5, frac=0.7):
    """Defectos que el dark no marca: fotositos que sobresalen k sigmas de sus vecinos del mismo color en casi todas
    las tomas (el cielo se mueve con el dithering, el defecto no) y AISLADOS: ningún vecino a 1 px hace lo mismo
    (una estrella que no se mueve enciende también a los de al lado). planos: iterable de (h, w) calibrados."""
    cv2 = _C._cv2()
    cnt, n = None, 0
    for p in planos:
        r = _residuo_plano(np.asarray(p, np.float32), mosaico)
        s = 1.4826 * float(np.median(np.abs(r[::4, ::4])))
        sup = r > k * max(s, 1e-12)
        cnt = sup.astype(np.uint8) if cnt is None else cnt + sup
        n += 1
    if n < 8:
        return None, n
    f = cnt.astype(np.float32) / n
    alto = f >= frac
    cruz = np.array([[0, 1, 0], [1, 0, 1], [0, 1, 0]], np.uint8)
    vecinos = cv2.dilate((f >= 0.4).astype(np.uint8), cruz)
    return alto & (vecinos == 0), n


def _cosmetica(p, malos, mosaico):
    if not malos.any():
        return p
    cv2 = _C._cv2()
    if not mosaico:
        for k in range(p.shape[0]):
            m3 = cv2.medianBlur(np.ascontiguousarray(p[k]), 3)
            p[k][malos] = m3[malos]
        return p
    for dy in (0, 1):
        for dx in (0, 1):
            sub = np.ascontiguousarray(p[0, dy::2, dx::2])
            m3 = cv2.medianBlur(sub, 3)
            mk = malos[dy::2, dx::2]
            sub[mk] = m3[mk]
            p[0, dy::2, dx::2] = sub
    return p


def _calibrar(ctx, ruta, dark, flat_n, malos, mosaico, patron, tiempos=None):
    """Devuelve (calibrada (c,h,w) con debayer en OSC, cabecera, meta, mediana cruda, plano sin interpolar (h,w)): el
    mosaico CFA calibrado en OSC o el plano mono, que es lo que usa el drizzle."""
    tiempos = tiempos if tiempos is not None else defaultdict(float)
    t = time.time()
    p, cab, meta = _leer(ctx, ruta)
    tiempos["leer"] += time.time() - t
    cal, crudo, plano = _calibrar_datos(p, dark, flat_n, malos, mosaico, patron, tiempos)
    return cal, cab, meta, crudo, plano


def _calibrar_datos(p, dark, flat_n, malos, mosaico, patron, tiempos, candado=None):
    """La parte de _calibrar que no toca SASpro salvo el debayer (con candado si se da): (calibrada, crudo, plano)."""
    t = time.time()
    crudo = float(np.median(p[0, ::8, ::8]))
    if dark is not None:
        p = p - dark
    if flat_n is not None:
        p = p / flat_n
    p = _cosmetica(p, malos, mosaico)
    plano = np.ascontiguousarray(p[0], np.float32)
    tiempos["dark_flat_cosmetica"] += time.time() - t
    if mosaico:
        t = time.time()
        if candado is not None:
            with candado:
                p, _ = _C._debayer(p[0], patron or "RGGB")
        else:
            p, _ = _C._debayer(p[0], patron or "RGGB")
        tiempos["debayer"] += time.time() - t
    return np.ascontiguousarray(p, np.float32), crudo, plano


# --- Métricas -----------------------------------------------------------------------------------------------------

def _medir(L, detalle=False):
    """Estrellas detectadas, FWHM, excentricidad, fondo y ruido de una luminancia. FWHM y excentricidad con
    medidor_psf (momentos adaptativos = ajuste gaussiano elíptico; la excentricidad es la común a todo el campo).
    Los segundos momentos sin peso de antes crecían con la relación señal/ruido: 5,8 px en una toma y 3,9 en el master
    de WBPP de LBN 788, que miden 2,7 y 2,6 (29-dic); quedan solo de respaldo. Con detalle añade "pos" (y, x de las
    estrellas medidas, para el alineado fino)."""
    L = np.nan_to_num(np.asarray(L, np.float32), nan=0.0)
    pos, amp, fw, ec, s = TE._estrellas(L, max_n=8000)
    fondo = float(np.median(L[::8, ::8]))
    out = {"estrellas": int(len(pos)), "fwhm": None, "exc": None, "fondo": fondo, "ruido": float(s)}
    if len(pos) < 10:
        return out
    m = None
    try:
        m = MP.medir_psf(L, posiciones=pos[:5000], snr_min=20.0, zonas=False, detalle=detalle)
    except Exception:
        m = None
    if m and m.get("fwhm") and m.get("estrellas", 0) >= 8:
        out.update({"fwhm": float(m["fwhm"]), "exc": float(m["exc"]), "fwhm_moffat": m.get("fwhm_moffat"),
                    "medidas": int(m["estrellas"])})
        if detalle:
            out["pos"] = np.asarray(m["pos"], np.float32)
        return out
    sel = (amp > np.percentile(amp, 30)) & (amp < np.percentile(amp, 95))
    out.update({"fwhm": float(np.median(fw[sel])), "exc": float(np.median(ec[sel])), "medidor": "momentos sin peso"})
    return out


def _ruido_grueso(L, escala=1, b=8):
    """Ruido a escala gruesa: MAD de las diferencias entre bloques vecinos de b×b píxeles nativos (b·escala en un ×2),
    sin los bloques con ceros (bordes sin datos). Las diferencias quitan la señal extensa y el binado quita casi todo
    el efecto del ruido correlacionado (núcleo del drizzle, interpolación del debayer o del alineado), que por píxel
    hace parecer más limpio lo que solo está más suavizado. Es la medida para comparar drizzle y apilado normal."""
    L = np.asarray(L, np.float32)
    bb = int(b * max(1, round(escala or 1)))
    hh, ww = (L.shape[0] // bb) * bb, (L.shape[1] // bb) * bb
    if hh < 2 * bb or ww < 2 * bb:
        return None
    X = L[:hh, :ww].reshape(hh // bb, bb, ww // bb, bb)
    Lb = X.mean(axis=(1, 3))
    ok = (X != 0).all(axis=(1, 3)) & np.isfinite(Lb)
    d = (Lb[:, 1:] - Lb[:, :-1])[ok[:, 1:] & ok[:, :-1]]
    if d.size < 50:
        return None
    return float(1.4826 * np.median(np.abs(d - np.median(d))) / np.sqrt(2))


def _calientes_mp(L, sigma):
    """Píxeles aislados > 10 σ sobre la mediana 3×3 con los 8 vecinos < 3 σ, por megapíxel."""
    cv2 = _C._cv2()
    L = np.nan_to_num(np.asarray(L, np.float32), nan=0.0)
    r = L - cv2.medianBlur(L, 3)
    k = np.ones((3, 3), np.uint8)
    k[1, 1] = 0
    vec = cv2.dilate(r, k)
    n = int(((r > 10 * sigma) & (vec < 3 * sigma)).sum())
    return n / (L.size / 1e6)


def _seleccion(tomas, k, maximo):
    """Por noche: fuera las tomas a más de k MAD en FWHM, excentricidad, estrellas o fondo (las peores primero, como
    mucho 'maximo' de la noche)."""
    fuera = {}
    por = defaultdict(list)
    for t in tomas:
        por[t["noche"]].append(t)
    for n, ts in por.items():
        if len(ts) < 6:
            continue
        pts = []
        for t in ts:
            pts.append(0.0)
        for clave, signo in (("fwhm", 1), ("exc", 1), ("estrellas", -1), ("fondo", 1)):
            v = np.array([t["m"][clave] if t["m"][clave] is not None else np.nan for t in ts], float)
            if not np.isfinite(v).any():
                continue
            med = np.nanmedian(v)
            mad = 1.4826 * np.nanmedian(np.abs(v - med))
            if clave == "fondo":
                mad = max(mad, 0.05 * abs(med))
            elif clave == "exc":
                mad = max(mad, 0.03)
            else:
                mad = max(mad, 0.03 * abs(med))
            z = signo * (v - med) / mad
            for i, t in enumerate(ts):
                if np.isfinite(z[i]) and z[i] > k:
                    pts[i] = max(pts[i], float(z[i]))
                    t.setdefault("motivos", []).append(f"{clave} {z[i]:.1f} MAD")
                elif not np.isfinite(v[i]):
                    pts[i] = max(pts[i], 99.0)
                    t.setdefault("motivos", []).append("sin estrellas medibles")
        orden = sorted([i for i in range(len(ts)) if pts[i] > 0], key=lambda i: -pts[i])
        for i in orden[:int(maximo * len(ts))]:
            fuera[ts[i]["ruta"]] = ts[i]
    return fuera


def _seleccion_nota(tomas, k=K_NOTA, maximo=0.3, avisos=None):
    """Por noche (grupos de al menos MIN_TOMAS_SELECCION tomas): nota conjunta n = estrellas·(1−exc)·(FWHM_med/FWHM)·
    (fondo_med/fondo), dividida por su mediana; fuera si n < 1 − k·1,4826·MAD(n), o si la misma nota sin el término del
    fondo (también entre su mediana) queda por debajo de NOTA_MIN. Sin FWHM o excentricidad la toma sale
    (sin estrellas medibles). Si algún fondo es ≤ 0 (cielo restado), el término del fondo no entra. Como mucho 'maximo'
    de la noche, las peores primero (y aviso si se llega al tope). Deja en cada toma "nota" y, en las que salen, "motivos"."""
    fuera = {}
    por = defaultdict(list)
    for t in tomas:
        por[t["noche"]].append(t)
    for n, ts in por.items():
        if len(ts) < MIN_TOMAS_SELECCION:
            continue
        val = lambda c: np.array([t["m"].get(c) if t["m"].get(c) is not None else np.nan for t in ts], float)
        e, x, f, g = val("estrellas"), val("exc"), val("fwhm"), val("fondo")
        ok = np.isfinite(x) & np.isfinite(f) & (f > 0)
        if ok.sum() < MIN_TOMAS_SELECCION:
            continue
        e = np.where(np.isfinite(e) & (e > 0), e, np.nanmedian(e[ok]) if np.isfinite(e[ok]).any() else 1.0)
        nota = e * (1 - x) * (np.median(f[ok]) / np.where(ok, f, np.nan))
        sin_fondo = nota / np.nanmedian(nota[ok])
        con_fondo = bool(np.isfinite(g[ok]).all() and (g[ok] > 0).all())
        if con_fondo:
            nota = nota * (np.median(g[ok]) / np.where(ok, g, np.nan))
        nota = nota / np.nanmedian(nota[ok])
        # suelo del MAD: con una noche sana (MAD de unos pocos %) el corte no se come la cola normal; hace falta
        # al menos un 10 % menos de nota (IC 63: MAD 0,147, el suelo no actúa)
        mad = max(1.4826 * float(np.nanmedian(np.abs(nota[ok] - 1.0))), MAD_NOTA_MIN)
        umbral = 1.0 - k * mad
        malos = []
        for i, t in enumerate(ts):
            t["nota"] = None if not ok[i] else round(float(nota[i]), 4)
            t["nota_sin_fondo"] = None if not ok[i] else round(float(sin_fondo[i]), 4)
            if not ok[i]:
                malos.append((-1.0, i))
                t.setdefault("motivos", []).append("sin estrellas medibles")
                continue
            datos = f"exc {x[i]:.3f}, FWHM {f[i]:.2f}" + (f", fondo ×{g[i] / np.median(g[ok]):.2f}" if con_fondo else "")
            cae = []
            if sin_fondo[i] < NOTA_MIN:
                cae.append(f"nota sin fondo {sin_fondo[i]:.3f} < {NOTA_MIN:.2f}")
            if nota[i] < umbral:
                cae.append(f"nota {nota[i]:.3f} < {umbral:.3f} (corte por MAD)")
            if cae:
                malos.append((float(min(sin_fondo[i], nota[i])), i))
                t.setdefault("motivos", []).append("; ".join(cae) + f" ({datos})")
        malos.sort()
        tope = int(maximo * len(ts))
        if len(malos) > AVISO_FRACCION_MALAS * len(ts) and avisos is not None:
            avisos.append(f"Selección, noche {n}: {len(malos)} de {len(ts)} tomas fuera por la nota (cortes {NOTA_MIN:.2f} sin fondo y {umbral:.3f} por MAD); con tantas "
                          "tomas malas la mediana de la noche puede ser ya mala y la nota engañar: revisar a ojo.")
        if len(malos) > tope and avisos is not None:
            avisos.append(f"Selección, noche {n}: {len(malos)} tomas fuera por la nota, pero el tope es "
                          f"{tope} ({int(100 * maximo)} %): quito solo las {tope} peores.")
        for _, i in malos[:tope]:
            fuera[ts[i]["ruta"]] = ts[i]
    if len(por) > 1:
        _seleccion_entre_noches(tomas, fuera, avisos)
    return fuera


def _seleccion_entre_noches(tomas, fuera, avisos=None):
    """Segunda vuelta de _seleccion_nota: cada toma que queda frente a TODAS las noches del grupo (mismo filtro y
    exposición). Fuera si su FWHM pasa de FWHM_ENTRE_NOCHES × la mediana Y su nota sin fondo no llega a NOTA_MIN. Caza la
    noche desenfocada entera, que contra sí misma sale normal, y las noches de menos de MIN_TOMAS_SELECCION tomas. Las
    estrellas solas no bastan: entre noches cambian con la altura y la luna aunque la toma sea fina. Tope: entre las dos
    vueltas, MAX_ENTRE_NOCHES del grupo, las peores primero."""
    val = lambda c: np.array([t["m"].get(c) if t["m"].get(c) is not None else np.nan for t in tomas], float)
    e, x, f = val("estrellas"), val("exc"), val("fwhm")
    ok = np.isfinite(e) & (e > 0) & np.isfinite(x) & np.isfinite(f) & (f > 0)
    ok &= np.array([t["ruta"] not in fuera for t in tomas])
    if ok.sum() < MIN_TOMAS_SELECCION:
        return
    nota = np.where(ok, e * (1 - x) / np.where(ok, f, 1.0), np.nan)
    nota = nota / np.nanmedian(nota)
    fr = np.where(ok, f, np.nan) / np.median(f[ok])
    malos = sorted((float(nota[i]), i) for i in np.nonzero(ok)[0] if nota[i] < NOTA_MIN and fr[i] > FWHM_ENTRE_NOCHES)
    for i in np.nonzero(ok)[0]:
        tomas[i]["nota_grupo"] = round(float(nota[i]), 4)
    libres = max(0, int(MAX_ENTRE_NOCHES * len(tomas)) - len(fuera))
    if len(malos) > libres and avisos is not None:
        avisos.append(f"Selección entre noches: {len(malos)} tomas flojas frente al resto, pero el tope deja quitar "
                      f"{libres}: salen solo las peores.")
    por = defaultdict(int)
    for v, i in malos[:libres]:
        t = tomas[i]
        t.setdefault("motivos", []).append(f"floja frente a todas las noches: FWHM {f[i]:.2f} (×{fr[i]:.2f} la mediana), "
                                           f"nota {v:.3f} < {NOTA_MIN:.2f}")
        fuera[t["ruta"]] = t
        por[t["noche"]] += 1
    if por and avisos is not None:
        avisos.append("Selección entre noches: fuera " + ", ".join(f"{k} de la noche {n}" for n, k in sorted(por.items()))
                      + " por FWHM alta frente al resto de noches.")


# --- Integración ------------------------------------------------------------------------------------------------

def _reducir(cubo, tipo, lo, hi, pesos=None):
    """Winsorized (como Siril) o MAD alrededor de la mediana; media (con pesos) de las aceptadas."""
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore", RuntimeWarning)
        med = np.nanmedian(cubo, 0)
        sd = 1.4826 * np.nanmedian(np.abs(cubo - med), 0)
        if tipo == "w":
            for _ in range(3):
                wz = np.clip(cubo, med - 1.5 * sd, med + 1.5 * sd)
                med = np.nanmean(wz, 0)
                sd = 1.134 * np.nanstd(wz, 0)
        sd = np.maximum(sd, 1e-7)
        ok = (cubo >= med - lo * sd) & (cubo <= med + hi * sd)
        if pesos is None:
            n = ok.sum(0)
            out = np.where(n > 0, np.where(ok, cubo, 0.0).sum(0) / np.maximum(n, 1), med)
        else:
            wb = np.asarray(pesos, np.float32).reshape((-1,) + (1,) * (cubo.ndim - 1))
            sw = np.where(ok, wb, 0).sum(0)
            out = np.where(sw > 0, np.where(ok, cubo * wb, 0).sum(0) / np.maximum(sw, 1e-12), med)
        rech = 1.0 - float(ok.sum()) / max(1, int(np.isfinite(cubo).sum()))
    return out.astype(np.float32), rech


METODOS = {"w33": ("w", 3.0, 3.0, "winsorized sigma 3/3"), "mad33": ("mad", 3.0, 3.0, "sigma clip MAD 3/3 (mediana)")}


# Integración compilada (numba, incluido en SASpro): las cuatro variantes (winsorized y MAD, con y sin pesos) en una sola
# pasada por píxel, en todos los núcleos, con la misma aritmética que _reducir (diferencia relativa < 1e-6, mismos
# rechazos). Mediana y MAD por píxel se calculan una vez y las comparten las dos variantes. Sin numba, _reducir.
if _DZ._nb is not None:
    _nb = _DZ._nb

    @_nb.njit(cache=True, inline="always")
    def _mediana_nb(v, m):
        s = np.sort(v[:m])
        if m % 2:
            return s[m // 2]
        return np.float32(0.5) * (s[m // 2 - 1] + s[m // 2])

    @_nb.njit(parallel=True, cache=True)
    def _reducir_nb(cubo, pesos, lim, hacer, out, cuenta):
        """cubo (n, c, f, w); lim (2, 2) = lo, hi de [winsorized, MAD]; hacer (2,) bool; out (4, c, f, w) = w, w con
        pesos, mad, mad con pesos; cuenta (tareas, 3) = finitos, aceptados winsorized, aceptados MAD."""
        n, c, f, w = cubo.shape
        nt = 64
        paso = (w + nt - 1) // nt
        for tarea in _nb.prange(f * nt):
            y = tarea // nt
            xa = (tarea % nt) * paso
            xb = min(w, xa + paso)
            v = np.empty(n, np.float32)
            dv = np.empty(n, np.float32)
            pw = np.empty(n, np.float32)
            fin = 0
            acep = np.zeros(2, np.int64)
            for k in range(c):
                for x in range(xa, xb):
                    m = 0
                    for i in range(n):
                        a = cubo[i, k, y, x]
                        if math.isfinite(a):
                            v[m] = a
                            pw[m] = pesos[i]
                            m += 1
                    fin += m
                    if m == 0:
                        for j in range(4):
                            out[j, k, y, x] = np.nan
                        continue
                    med0 = _mediana_nb(v, m)
                    for i in range(m):
                        dv[i] = abs(v[i] - med0)
                    sd0 = np.float32(1.4826) * _mediana_nb(dv, m)
                    for modo in range(2):
                        if not hacer[modo]:
                            continue
                        med = med0
                        sd = sd0
                        if modo == 0:                          # winsorized: 3 vueltas, como _reducir
                            for _it in range(3):
                                a0 = med - np.float32(1.5) * sd
                                a1 = med + np.float32(1.5) * sd
                                s1 = 0.0
                                for i in range(m):
                                    s1 += min(max(v[i], a0), a1)
                                mu = s1 / m
                                s2 = 0.0
                                for i in range(m):
                                    z = min(max(v[i], a0), a1)
                                    s2 += (z - mu) * (z - mu)
                                med = np.float32(mu)
                                sd = np.float32(1.134 * math.sqrt(s2 / m))
                        sd = max(sd, np.float32(1e-7))
                        b0 = med - lim[modo, 0] * sd
                        b1 = med + lim[modo, 1] * sd
                        su = 0.0
                        nu = 0
                        sp = 0.0
                        wp = 0.0
                        for i in range(m):
                            if v[i] >= b0 and v[i] <= b1:
                                su += v[i]
                                nu += 1
                                sp += v[i] * pw[i]
                                wp += pw[i]
                        out[2 * modo, k, y, x] = su / nu if nu > 0 else med
                        out[2 * modo + 1, k, y, x] = sp / wp if wp > 0 else med
                        acep[modo] += nu
            cuenta[tarea, 0] = fin
            cuenta[tarea, 1] = acep[0]
            cuenta[tarea, 2] = acep[1]
else:
    _reducir_nb = None


def _reducir_variantes(cubo, variantes, wts, wts_nit=None):   # wts_nit: ya sin uso (el candidato nítido es frecuencias.py)
    """Como _reducir_base, más las variantes (cod, "nitidez"): otra pasada con los pesos por nitidez."""
    base = [v for v in variantes if v[1] != "nitidez"]
    res, motor = _reducir_base(cubo, base, wts)
    nit = [(cod, True) for cod, modo in variantes if modo == "nitidez"]
    if nit and wts_nit is not None:
        r2, _ = _reducir_base(cubo, nit, wts_nit)
        for cod, _ in nit:
            res[(cod, "nitidez")] = r2[(cod, True)]
    return res, motor


def _reducir_base(cubo, variantes, wts):
    """{(cod, con_pesos): (salida, rechazo)} de la franja: numba si está y los métodos son uno winsorized y/o uno
    MAD; si no, _reducir por variante."""
    tipos = {METODOS[cod][0]: cod for cod, _ in variantes}
    if _reducir_nb is not None and len(tipos) == len({cod for cod, _ in variantes}):
        n, c, f, w = cubo.shape
        lim = np.ones((2, 2), np.float32)
        hacer = np.zeros(2, np.bool_)
        for j, t in enumerate(("w", "mad")):
            if t in tipos:
                lim[j] = METODOS[tipos[t]][1:3]
                hacer[j] = True
        out = np.empty((4, c, f, w), np.float32)
        cuenta = np.zeros((f * 64, 3), np.int64)
        _reducir_nb(np.ascontiguousarray(cubo, np.float32), np.ascontiguousarray(wts, np.float32), lim, hacer, out,
                    cuenta)
        fin = max(1, int(cuenta[:, 0].sum()))
        res = {}
        for cod, conp in variantes:
            j = 0 if METODOS[cod][0] == "w" else 1
            res[(cod, conp)] = (out[2 * j + (1 if conp else 0)], 1.0 - float(cuenta[:, 1 + j].sum()) / fin)
        return res, "numba"
    res = {}
    for cod, conp in variantes:
        tipo, lo, hi, _ = METODOS[cod]
        res[(cod, conp)] = _reducir(cubo, tipo, lo, hi, wts if conp else None)
    return res, "numpy"


def _cabecera_salida(cab0, g, usadas, extra=None):
    h = {}
    for k in ("TELESCOP", "INSTRUME", "FOCALLEN", "XPIXSZ", "YPIXSZ", "XBINNING", "YBINNING", "GAIN", "OFFSET",
              "CCD-TEMP", "SET-TEMP", "RA", "DEC", "OBJCTRA", "OBJCTDEC", "OBJECT", "SITELAT", "SITELONG", "BAYERPAT"):
        v = cab0.get(k) if cab0 else None
        if v not in (None, ""):
            n = _num(v)
            h[k] = n if n is not None and k not in ("OBJCTRA", "OBJCTDEC", "OBJECT", "TELESCOP", "INSTRUME", "BAYERPAT") else str(v)
    h.update({"IMAGETYP": "Master Light", "FILTER": g["filtro"], "EXPTIME": float(g["exp"]), "NCOMBINE": len(usadas),
              "LIVETIME": float(g["exp"] * len(usadas)),
              "DATE-OBS": str(min((str(t["cab"].get("DATE-OBS") or "") for t in usadas), default="")),
              "STACKCNT": len(usadas)})
    h.update(extra or {})
    return h


def _recomendar(candidatos):
    """Menos ruido con FWHM ≤ 1,03 × la mejor y sin más calientes; un ×2 solo entra si afina ≥ 5 % frente a escala 1 y
    casi no tiene huecos (si no, solo cuesta disco y tiempo)."""
    uno = [x for x in candidatos if (x.get("escala") or 1) == 1]
    f1 = min((x["fwhm_px"] or 99) for x in uno) if uno else 99
    eleg = [x for x in candidatos if (x.get("escala") or 1) == 1
            or ((x["fwhm_px"] or 99) <= 0.95 * f1 and max(x.get("huecos_pct") or [0]) <= 0.5)]
    # drizzle frente a normal: ruido a escala gruesa (por píxel el núcleo del drizzle parece más limpio sin serlo)
    # y candidato por frecuencias frente al normal: por píxel se castiga la nitidez (más fino = más «ruido»)
    clave = "ruido_grueso"
    fmin = min(x["fwhm_px"] or 99 for x in eleg)
    hmin = min(x["calientes_por_mp"] for x in eleg)
    ok = [x for x in eleg if (x["fwhm_px"] or 99) <= 1.03 * fmin and x["calientes_por_mp"] <= max(1.5 * hmin, hmin + 2)]
    return min(ok or eleg, key=lambda x: x.get(clave) or x["ruido_cielo"])


def _drizzle(tomas, base, res, candidatos, drizzle, mosaico, patron, h, w, c, avisos, pasos):
    """Rama de drizzle (drizzle.py) sobre las tomas ya calibradas, seleccionadas, alineadas y normalizadas. Usa los
    pesos y el apilado del mejor candidato normal ('base') como referencia del rechazo. Añade los candidatos a
    'candidatos' y sus imágenes a 'res'. Devuelve el informe (dithering, escalas hechas u omitidas y por qué)."""
    conp = base["clave"][1]
    dith = _DZ.dithering([t["M"] for t in tomas], mosaico, h, w)
    fw = [t["m"]["fwhm"] for t in tomas if t["m"]["fwhm"]]
    fw_med = float(np.median(fw)) if fw else None
    info = {"dithering": dith, "fwhm_mediana_tomas_px": _r(fw_med, 2) if fw_med else None, "tomas": len(tomas),
            "base": base["metodo"], "hechos": []}
    if drizzle == "auto":
        escalas = []
        if mosaico and dith["suficiente"]:
            escalas.append(1)
        if dith["suficiente"] and fw_med and fw_med < 2.0 and len(tomas) >= 50:
            escalas.append(2)
        if not escalas:
            info["omitido"] = (dith["nota"] if not dith["suficiente"] else
                               f"mono con FWHM mediana {info['fwhm_mediana_tomas_px']} px (≥ 2 px) o menos de 50 tomas: "
                               "bien muestreado, el ×2 no aporta")
            return info
    elif drizzle == "ambos":
        escalas = ([1] if mosaico else []) + [2]
    else:
        escalas = [float(drizzle)]
    if not dith["suficiente"]:
        avisos.append(f"drizzle: {dith['nota']}")
    confs = []
    for esc in escalas:
        pfs = (1.0,) if mosaico else ((0.5, 0.7) if esc >= 2 else (0.9,))   # OSC: con menos de 1 quedan huecos de color
        for pf in pfs:
            confs.append((esc, pf, _DZ.Drizzle(c, h, w, esc, pf)))
    canal = _DZ.canal_bayer(patron, *np.load(tomas[0]["plano"], mmap_mode="r").shape) if mosaico else None
    ref = res[base["clave"]]
    t1 = time.time()
    rechazados = 0
    for t in tomas:
        plano = np.load(t["plano"])
        a = np.load(t["npy"], mmap_mode="r")
        sig = t["m"]["ruido"] * t["norm"][0][0]
        rech = _DZ.mascara_rechazo(a, t["norm"], ref, sig)
        peso = t["peso"] if conp else 1.0
        for _, _, dz in confs:
            rechazados += dz.add(plano, t["M"], canal, peso, t["norm"], rech)
        del plano, a, rech
        _ev()
    motor = ("numba en paralelo" if all(dz.rapido for _, _, dz in confs) and _DZ._nb is not None else "numpy")
    for _, _, dz in confs:
        if dz.aviso and dz.aviso not in avisos:
            avisos.append(dz.aviso)
    pasos.append(f"Drizzle ({', '.join(f'×{e:g} pixfrac {p:g}' for e, p, _ in confs)}) con los pesos y el rechazo de "
                 f"{base['metodo']}, {motor}: {_r((time.time() - t1) / 60, 1)} min, {rechazados} píxeles rechazados")
    for esc, pf, dz in confs:
        out, huecos = dz.resultado()
        del dz
        hueco = ~np.isfinite(out)
        if hueco.any():                       # huecos sueltos: del apilado normal (reescalado al ×2)
            relleno = ref if esc == 1 else np.stack([_C._cv2().resize(np.nan_to_num(ref[k], nan=0.0), (out.shape[2], out.shape[1]),
                                                                       interpolation=_C._cv2().INTER_LINEAR) for k in range(c)])
            refin = np.isfinite(ref[0]) if esc == 1 else _C._cv2().resize(np.isfinite(ref[0]).astype(np.uint8),
                                                                           (out.shape[2], out.shape[1]),
                                                                           interpolation=_C._cv2().INTER_NEAREST) > 0
            for k in range(c):
                fill = hueco[k] & refin
                out[k][fill] = relleno[k][fill]
        clave = (f"drz{esc:g}p{pf:g}".replace(".", ""), conp)
        res[clave] = out
        L = _C._lum(np.nan_to_num(out, nan=0.0))
        e = int(round(esc))
        if e > 1:
            hh, ww = (L.shape[0] // e) * e, (L.shape[1] // e) * e
            Lb = L[:hh, :ww].reshape(hh // e, e, ww // e, e).mean(axis=(1, 3))
            m = _medir(Lb)
            mf = _medir(L)
            m["fwhm"] = mf["fwhm"] / e if mf["fwhm"] else None
            m["estrellas"] = mf["estrellas"]
            calientes = _calientes_mp(L, mf["ruido"])
        else:
            m = _medir(L)
            calientes = _calientes_mp(L, m["ruido"])
        fin = np.isfinite(out[0])
        neg = float((L[fin] < 0).mean()) if fin.any() else 0.0
        nombre = f"{'Bayer drizzle' if mosaico else 'drizzle'} ×{esc:g} pixfrac {pf:g} ({base['metodo']})"
        candidatos.append({"metodo": nombre, "clave": clave, "escala": esc, "pixfrac": pf, "huecos_pct": huecos,
                           "ruido_cielo": m["ruido"], "ruido_grueso": _ruido_grueso(L, esc), "fwhm_px": m["fwhm"],
                           "estrellas": m["estrellas"],
                           "calientes_por_mp": _r(calientes, 2), "rechazo_pct": None, "negativos_pct": _r(100 * neg, 3)})
        info["hechos"].append(nombre)
        if max(huecos) > 0.5:
            avisos.append(f"{nombre}: {max(huecos):g} % de huecos en algún canal (pocas tomas o poco dithering); "
                          "rellenados con el apilado normal y fuera de la recomendación")
        _ev()
    return info


def _escala_fotometrica(tomas, Lr, c, n_max=300, r_ap=8, r_in=12, r_out=16):
    """Escala multiplicativa de cada toma por fotometría de estrellas, en la rejilla ya alineada.

    14-dic (LBN 788, Hα de tres noches): escalar por el MAD de la toma igualaba el RUIDO y no la señal. En un campo
    con poca nebulosa el MAD es casi solo ruido, así que una toma de cielo oscuro (ruido 4 ADU frente a 10) se
    multiplicaba ×2,5: su señal quedaba inflada y su peso 1/σ² volvía a ser el mismo que el de las de casa (todos los
    pesos ~0,96–0,99). Aquí la escala sale del flujo de las mismas estrellas en todas las tomas (apertura de r_ap px,
    fondo en el anillo r_in–r_out), frente a la mediana de cada estrella en todas las tomas: así la señal queda igual
    y el peso 1/σ² mide de verdad lo que aporta cada toma. Devuelve (escalas (n, c), estrellas) o None si no hay
    bastantes estrellas (entonces se sigue con el MAD)."""
    from scipy import ndimage as ndi
    L = np.nan_to_num(np.asarray(Lr, np.float32))
    h, w = L.shape
    m0, s0 = _C._mad(L[::4, ::4])
    sm = ndi.gaussian_filter(L, 1.5)
    pico = (ndi.maximum_filter(sm, 2 * r_out + 1) == sm) & (sm > m0 + 20 * max(s0, 1e-12))
    ys, xs = np.nonzero(pico)
    marg = r_out + 80                                  # lejos de los bordes: el dithering deja NaN tras alinear
    ok = (ys > marg) & (ys < h - marg) & (xs > marg) & (xs < w - marg)
    ys, xs = ys[ok], xs[ok]
    orden = np.argsort(sm[ys, xs])[::-1]
    orden = orden[len(orden) // 10:][:n_max]          # fuera el 10 % más brillante (saturadas o casi)
    ys, xs = ys[orden], xs[orden]
    if len(ys) < 20:
        return None
    yy, xx = np.mgrid[-r_out:r_out + 1, -r_out:r_out + 1]
    rr = np.hypot(yy, xx)
    ap, an = rr <= r_ap, (rr >= r_in) & (rr <= r_out)
    F = np.full((len(tomas), c, len(ys)), np.nan)
    for i, t in enumerate(tomas):
        a = np.load(t["npy"], mmap_mode="r")
        for k in range(c):
            for j, (y, x) in enumerate(zip(ys, xs)):
                cut = np.asarray(a[k, y - r_out:y + r_out + 1, x - r_out:x + r_out + 1], np.float64)
                if not np.isfinite(cut).all():
                    continue
                F[i, k, j] = (cut[ap] - np.median(cut[an])).sum()
        _ev()
    with np.errstate(all="ignore"):
        ref = np.nanmedian(F, axis=0)                  # (c, estrellas)
        esc = np.ones((len(tomas), c))
        for i in range(len(tomas)):
            for k in range(c):
                q = F[i, k] / ref[k]
                q = q[np.isfinite(q) & (ref[k] > 0) & (q > 0)]
                if q.size < 15:
                    return None
                esc[i, k] = float(np.median(q))
    return esc, int(len(ys))


def _apilarCandidatos(ctx, carpeta, salida, filtro=None, aprobados=None, referencia=None, planSolo=False,
                     metodos=("w33", "mad33"), pesos=True, seleccion=True, k_seleccion=None, max_descartes=0.3,
                     criterio_seleccion="nota",
                     max_tomas=None, nombre=None, biblioteca_darks=None, abrir=True, drizzle="auto",
                     exposicion=None, lienzo="referencia"):
    """L3–L4 sin Stacking Suite: un grupo de lights (el de 'filtro') calibrado, medido, seleccionado, alineado y
    apilado con varios rechazos, con y sin pesos. 'referencia': master (FITS/XISF) o light al que alinear (para que
    todos los filtros salgan en la misma rejilla). planSolo: grupos, calibración elegida y niveles de la primera
    toma de cada noche, sin apilar. drizzle: 'auto' (por defecto), 'ambos', una escala (1, 2) o False; ver _drizzle.
    lienzo: 'referencia' (por defecto, el marco de la referencia: lo de fuera se pierde) o 'todo' (lienzo ampliado
    que cubre todas las tomas alineadas, con bordes a 0 donde no hay datos; para encuadres distintos que se recortan
    a mano después; Zeta Persei 19-dic: tres encuadres, girados hasta 11,5°)."""
    t0 = time.time()
    if lienzo not in ("referencia", "todo"):
        raise ValueError("lienzo: 'referencia' o 'todo'.")
    if drizzle is True:
        drizzle = "ambos"
    if isinstance(drizzle, str) and drizzle not in ("auto", "ambos"):
        try:
            drizzle = float(drizzle.lower().lstrip("x×"))
        except ValueError:
            raise ValueError("drizzle: 'auto', 'ambos', False o una escala (1, 2…)")
    con_drizzle = drizzle not in (False, None, 0, "no")
    if not Path(carpeta).is_dir():
        raise FileNotFoundError(f"No existe la carpeta {carpeta}.")
    grupos, cuenta = _grupos(carpeta, biblioteca_darks or _biblioteca_darks(), aprobados)
    if filtro:
        grupos = [g for g in grupos if _mismo_filtro(g["filtro"], filtro)]
    if exposicion is not None:
        grupos = [g for g in grupos if abs(float(g["exp"]) - float(exposicion)) < 0.5]
    if not grupos:
        raise ValueError(f"No hay lights del filtro {filtro!r}"
                         + (f" de {exposicion:g} s" if exposicion is not None else "") + f" en {carpeta}.")
    if len(grupos) > 1:
        if planSolo:
            pass
        else:
            raise ValueError("Hay varios grupos para ese filtro (exposición, gain o tamaño distintos): "
                             + "; ".join(g["nombre"] for g in grupos)
                             + ". Apila uno por llamada (con 'exposicion' si sólo cambia la exposición).")
    avisos, pasos = [], _Pasos()
    salida = Path(salida)
    salida.mkdir(parents=True, exist_ok=True)

    if planSolo:
        out = []
        for g in grupos:
            r = _resumen_grupo(g)
            dark = _leer(ctx, g["dark"])[0] if g["dark"] else None
            r["dark_mediana_adu"] = _r(float(np.median(dark[0, ::8, ::8])) * 65535, 1) if dark is not None else None
            for n, rn in zip(g["noches"], r["noches"]):
                p, _, _ = _leer(ctx, n["lights"][0]["ruta"])
                rn["light_mediana_adu"] = _r(float(np.median(p[0, ::8, ::8])) * 65535, 1)
                if dark is not None:
                    rn["light_menos_dark_adu"] = _r(float(np.median((p - dark)[0, ::8, ::8])) * 65535, 1)
                if n["flat"]:
                    f = _leer(ctx, n["flat"])[0]
                    m = float(np.median(f[0, ::3, ::3]))
                    fn = f[0] / m
                    hgt, wid = fn.shape
                    rn["flat_mediana"] = _r(m, 4)
                    rn["flat_esquina_centro"] = _r(float(np.median(fn[50:400, 50:400])), 3)
                    rn["flat_min"] = _r(float(np.min(fn)), 3)
                _ev()
            seg = sum(len(n["lights"]) for n in g["noches"]) * 22
            r["tiempo_estimado_min"] = _r(seg / 60, 0)
            r["disco_trabajo_gb"] = _r(g["n"] * g["clave"][4][0] * g["clave"][4][1] * 4 * ((3 if g["clave"][5] else 1)
                                                                                         + (1 if con_drizzle else 0)) / 1e9, 1)
            if con_drizzle:
                r["drizzle"] = ("Bayer drizzle ×1 si hay dithering (una pasada más por las tomas, ~+30 % de tiempo)"
                                if g["clave"][5] else "×2 solo si la FWHM mediana sale < 2 px y hay ≥ 50 tomas")
            out.append(r)
        return {"plan": out, "cuenta": cuenta, "no_cumple": [x for r in out for x in r["no_cumple"]],
                "duracion_s": _r(time.time() - t0, 1)}

    g = grupos[0]
    no = _resumen_grupo(g)["no_cumple"]
    if no:
        raise RuntimeError("No cumple: " + "; ".join(no))
    objeto = nombre or str(g["noches"][0]["lights"][0]["cab"].get("OBJECT") or Path(carpeta).name).strip()
    etiqueta = f"{objeto}_{g['filtro']}".replace(" ", "_")
    if exposicion is not None:
        etiqueta += f"_{g['exp']:g}s"  # varias exposiciones del mismo filtro: que no se pisen candidatos ni previas
    trab = salida / "_trabajo_apilado" / etiqueta
    if trab.exists():
        shutil.rmtree(trab, ignore_errors=True)
    trab.mkdir(parents=True, exist_ok=True)
    _Bitacora(salida / f"registro_apilado_{etiqueta}.txt").fase(
        f"grupo {g['nombre']}: {sum(len(n['lights']) for n in g['noches'])} lights, referencia {referencia}")

    dark = _leer(ctx, g["dark"])[0]
    pasos.append(f"Master dark: {Path(g['dark']).name}")
    mosaico = bool(g["clave"][5])
    patron = g["clave"][5]

    # --- 1. calibración y medida, noche a noche ---------------------------------------------------------------
    tomas = []
    calibracion = []
    t_cal = defaultdict(float)          # segundos por paso (sumados entre hilos), para ver dónde se va el tiempo
    _C.DEBAYER_USADO.clear()            # recuento de esta pasada: qué debayer se usó en cada toma
    import threading
    from concurrent.futures import ThreadPoolExecutor, TimeoutError as _Agotado
    hilos_cal = max(1, int(HILOS_CALIBRADO or 1))
    candado = threading.Lock()
    import itertools
    numero = itertools.count()
    ex_cal = ThreadPoolExecutor(hilos_cal, thread_name_prefix="calibrado") if hilos_cal > 1 else _EnLineaCal()

    def _esperar(fut):
        t_lim = time.time() + MAX_ESPERA_TOMA_S
        while True:
            try:
                return fut.result(timeout=1.0)
            except _Agotado:
                _ev()
                if time.time() > t_lim:
                    raise RuntimeError(f"calibración de una toma sin terminar en {MAX_ESPERA_TOMA_S} s")
    for n in g["noches"]:
        if n["flat"]:
            ruta_flat = n["flat"]
        else:
            ruta_flat, txt = _master_flat_bruto(ctx, n, g["filtro"], n["raiz"])
            pasos.append(txt)
        f = _leer(ctx, ruta_flat)[0]
        # ::3 y no ::4: en un flat OSC sin debayer ::4 solo lee el fotosito (0,0) (el rojo) y, con un canal mucho más
        # fuerte que otro, el débil quedaba por debajo de 0,3 y salía entero como píxeles fríos (M31 11-13, 13-dic).
        flat_n = f / max(float(np.median(f[:, ::3, ::3])), 1e-9)
        flat_n = np.maximum(flat_n, 0.05).astype(np.float32)
        malos, n_cal, n_fri = _mapa_defectos(dark, flat_n)
        ls = n["lights"]
        if max_tomas:
            ls = ls[::max(1, len(ls) // max(1, int(max_tomas)))][:int(max_tomas)]
        n_per = None
        if CALIENTES_MUESTRA and len(ls) >= 8:
            t1 = time.time()
            try:
                def _muestra():
                    for q in np.unique(np.linspace(0, len(ls) - 1, min(len(ls), int(CALIENTES_MUESTRA))).round().astype(int)):
                        p = _leer(ctx, ls[int(q)]["ruta"])[0]
                        if dark is not None:
                            p = p - dark
                        yield (p / flat_n)[0]
                        _ev()
                per, n_mu = _calientes_persistentes(_muestra(), mosaico)
                if per is not None:
                    per &= ~malos
                    n_per = int(per.sum())
                    if n_per > 0.001 * per.size:
                        avisos.append(f"{n['noche']}: {n_per} fotositos calientes persistentes son demasiados "
                                      "(¿sin dithering?); no se corrigen")
                        n_per = None
                    else:
                        malos = malos | per
                        pasos.append(f"{n['noche']}: {n_per} fotositos calientes persistentes que el dark no marcaba "
                                     f"(sobresalen en ≥ 70 % de {n_mu} tomas y están aislados), corregidos antes del "
                                     f"debayer ({_r(time.time() - t1, 0)} s)")
            except Exception as e:
                avisos.append(f"búsqueda de calientes persistentes: {str(e)[:120]}")
        calibracion.append({"noche": n["noche"], "flat": Path(ruta_flat).name, "calientes_del_dark": n_cal,
                            "frios_del_flat": n_fri, "calientes_persistentes": n_per, "lights": len(n["lights"])})
        def _trabajo(p, li, dst, dst_plano, flat_n, malos):     # flat y defectos de esta noche, como argumentos
            cal, crudo, plano = _calibrar_datos(p, dark, flat_n, malos, mosaico, patron, t_cal, candado)
            del p
            t1 = time.time()
            m = _medir(_C._lum(cal), detalle=bool(ALINEADO_MODELO))
            t_cal["medir"] += time.time() - t1
            t1 = time.time()
            np.save(dst, cal)
            if dst_plano is not None:              # el plano sin interpolar (CFA en OSC) para el drizzle
                np.save(dst_plano, plano)
            t_cal["guardar"] += time.time() - t1
            return m, crudo

        def _recoger(fut, li, dst, dst_plano, cab, meta):
            try:
                m, crudo = _esperar(fut)
            except Exception as e:
                avisos.append(f"{Path(li['ruta']).name}: no se pudo calibrar ({str(e)[:100]})")
                return
            t_ = {"ruta": li["ruta"], "noche": n["noche"], "cab": li["cab"], "meta": meta, "m": m,
                  "crudo_adu": crudo * 65535, "npy": dst, "est": m.pop("pos", None)}
            if dst_plano is not None:
                t_["plano"] = dst_plano
            tomas.append(t_)

        en_vuelo = []                       # (futuro, li, dst, dst_plano, cab, meta), en el orden de lectura
        for li in ls:
            k = next(numero)                 # contador propio: con una toma fallida no se repiten nombres
            dst = trab / f"c_{k:04d}.npy"
            dst_plano = (trab / f"p_{k:04d}.npy") if con_drizzle else None
            t1 = time.time()
            try:
                p, cab, meta = _leer(ctx, li["ruta"])
            except Exception as e:
                avisos.append(f"{Path(li['ruta']).name}: no se pudo leer ({str(e)[:100]})")
                continue
            t_cal["leer"] += time.time() - t1
            en_vuelo.append((ex_cal.submit(_trabajo, p, li, dst, dst_plano, flat_n, malos), li, dst, dst_plano, cab, meta))
            del p
            while len(en_vuelo) > hilos_cal:     # memoria acotada: como mucho hilos+1 tomas a la vez
                _recoger(*en_vuelo.pop(0))
            _ev()
        while en_vuelo:
            _recoger(*en_vuelo.pop(0))
            _ev()
        del flat_n, f
    ex_cal.shutdown(wait=False, cancel_futures=True)
    pasos.append(f"Calibradas y medidas {len(tomas)} tomas en {hilos_cal} hilo{'s' if hilos_cal > 1 else ''} "
                 f"({_r((time.time() - t0) / 60, 1)} min; por paso: "
                 + ", ".join(f"{k} {_r(v / 60, 1)} min" for k, v in t_cal.items()) + ")")
    if mosaico:
        usado = dict(_C.DEBAYER_USADO)
        pasos.append("Debayer: " + "; ".join(f"{k} en {v} tomas" for k, v in usado.items()))
        if any(k.startswith("bilineal") for k in usado):
            avisos.append("Debayer BILINEAL de respaldo en alguna toma (el de SASpro falló): las estrellas salen un "
                          "25 % más gordas. " + "; ".join(k for k in usado if k.startswith("bilineal")))
    resp = sum(1 for t in tomas if t["m"].get("medidor"))
    if resp:
        avisos.append(f"FWHM de {resp} tomas medida con el método de respaldo (momentos sin peso, exagera).")

    # --- 2. selección ------------------------------------------------------------------------------------------
    fuera = {}
    if k_seleccion is None:
        k_seleccion = K_NOTA if criterio_seleccion == "nota" else 2.5
    if seleccion:
        # siempre, también en las noches con lista de aprobados (antes se saltaban: IC 63 entró con sus 24 tomas del
        # crepúsculo y la excentricidad del master subió de ~0,42 a 0,48)
        if criterio_seleccion == "nota":
            fuera = _seleccion_nota(tomas, k_seleccion, max_descartes, avisos)
        else:
            fuera = _seleccion(tomas, k_seleccion, max_descartes)
        if cuenta["noches_con_lista"]:
            pasos.append(f"Noches {', '.join(cuenta['noches_con_lista'])}: lights de la lista de aprobados, con la "
                         "selección por calidad aplicada igual")
    else:
        avisos.append("Selección de tomas desactivada (seleccion=False): entran todas.")
    descartes = [{"toma": Path(t["ruta"]).name, "noche": t["noche"], "nota": t.get("nota"),
                  "motivos": t.get("motivos", [])} for t in fuera.values()]
    for t in tomas:
        if t["ruta"] in fuera:
            for clave_f in ("npy", "plano"):
                try:
                    Path(t[clave_f]).unlink()
                except (OSError, KeyError):
                    pass
    tomas = [t for t in tomas if t["ruta"] not in fuera]
    pasos.append(f"Selección ({'nota conjunta' if criterio_seleccion == 'nota' else 'métricas sueltas'}, k = {k_seleccion} "
                 f"MAD por noche y FWHM ×{FWHM_ENTRE_NOCHES:g} entre noches, máx. por noche {int(100 * max_descartes)} %): {len(descartes)} fuera, {len(tomas)} dentro"
                 + (": " + "; ".join(f"{d['toma'][:19]} ({', '.join(d['motivos'])})" for d in descartes) if descartes else ""))
    if len(tomas) < 3:
        raise RuntimeError(f"Quedan {len(tomas)} tomas tras la selección.")

    # --- 3. referencia y alineado --------------------------------------------------------------------------------
    cv2 = _C._cv2()
    from setiastro.saspro.astroalign import find_transform
    ref_txt = None
    if referencia:
        Lr = _C._lum(_leer(ctx, referencia)[0])
        ref_txt = Path(referencia).name
        iref = None
    else:
        def nota(t):
            m = t["m"]
            return (m["estrellas"] or 0) / max(m["fwhm"] or 99, 0.5) ** 2 / max(m["ruido"], 1e-9)
        iref = int(np.argmax([nota(t) for t in tomas]))
        Lr = _C._lum(np.load(tomas[iref]["npy"], mmap_mode="r"))
        ref_txt = Path(tomas[iref]["ruta"]).name
    # estrellas de la referencia para el alineado fino (las de las tomas se midieron al calibrar)
    pos_ref = None
    if ALINEADO_MODELO and lienzo == "referencia":
        try:
            pos_ref = tomas[iref].get("est") if iref is not None else _medir(Lr, detalle=True).get("pos")
        except Exception:
            pos_ref = None
        if pos_ref is None or len(pos_ref) < 40:
            pos_ref = None
    h, w = Lr.shape
    c = 3 if mosaico else 1
    fallos = []
    t_al = time.time()

    if lienzo == "todo":
        # Primera pasada: solo las transformaciones, para saber cuánto ocupan todas las tomas alineadas. El lienzo es la
        # unión de sus esquinas y la referencia; cada transformación lleva sumado el desplazamiento al lienzo.
        esquinas = [np.array([[0.0, 0.0], [w, 0.0], [0.0, h], [w, h]])]
        for i, t in enumerate(tomas):
            src = np.load(t["npy"], mmap_mode="r")
            hs, ws = src.shape[1:]
            if i == iref and not referencia:
                Mx, emp = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]), None
            else:
                try:
                    T, (s_, _) = find_transform(np.ascontiguousarray(_C._lum(np.asarray(src))), np.ascontiguousarray(Lr))
                except Exception as e:
                    t["fallo_lienzo"] = str(e)[:100]
                    continue
                Mx, emp = np.asarray(T.params, np.float64)[:2], int(len(s_))
            t["M_lienzo"] = (Mx, emp)
            esquinas.append(np.array([[0, 0, 1], [ws, 0, 1], [0, hs, 1], [ws, hs, 1]], np.float64) @ Mx.T)
            del src
            _ev()
        e_ = np.vstack(esquinas)
        x0, y0 = math.floor(e_[:, 0].min()), math.floor(e_[:, 1].min())
        x1, y1 = math.ceil(e_[:, 0].max()), math.ceil(e_[:, 1].max())
        ox, oy = -x0, -y0
        for t in tomas:
            if "M_lienzo" in t:
                Mx, emp = t["M_lienzo"]
                Mx = Mx.copy()
                Mx[0, 2] += ox
                Mx[1, 2] += oy
                t["M_lienzo"] = (Mx, emp)
        Lg = np.full((y1 - y0, x1 - x0), np.nan, np.float32)
        Lg[oy:oy + h, ox:ox + w] = Lr
        pasos.append(f"Lienzo ampliado a todas las tomas: {w}×{h} → {x1 - x0}×{y1 - y0} px (la referencia en x {ox}, "
                     f"y {oy}; {_r((time.time() - t_al) / 60, 1)} min en las transformaciones)")
        Lr = Lg
        h, w = Lr.shape

    def _alinear_una(i, t):                     # en un hilo: astroalign y warpAffine sueltan el GIL en lo pesado
        src = np.load(t["npy"], mmap_mode="r")
        if t.get("fallo_lienzo"):
            raise RuntimeError(t["fallo_lienzo"])
        if "M_lienzo" in t:
            Mx, emp = t["M_lienzo"]
        elif i == iref and not referencia:
            return np.array(src, np.float32, copy=True), np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]), None
        else:
            T, (s_, _) = find_transform(np.ascontiguousarray(_C._lum(np.asarray(src))), np.ascontiguousarray(Lr))
            Mx = np.asarray(T.params, np.float64)[:2]
            emp = int(len(s_))
        a = np.empty((c, h, w), np.float32)
        fino = None
        if pos_ref is not None and t.get("est") is not None and "M_lienzo" not in t:
            # de la matriz de astroalign al modelo con distorsión ajustado con todas las estrellas (alineado.py)
            try:
                _, inv, fino = AL.refinar(t["est"], pos_ref, Mx, (h, w), ALINEADO_MODELO)
                if fino["pares"] < 40 or fino["residuo_px"] > 1.0:      # pocas estrellas o mal ajuste: la matriz
                    raise RuntimeError(f"{fino['pares']} estrellas, residuo {fino['residuo_px']} px")
                mapx, mapy = AL.mapa_inverso(inv, (h, w))
            except Exception as e:
                fino = None
                t["fino_fallo"] = str(e)[:80]
        if fino is not None:
            for k in range(c):
                a[k] = cv2.remap(np.asarray(src[k], np.float32), mapx, mapy, cv2.INTER_LANCZOS4,
                                 borderMode=cv2.BORDER_CONSTANT, borderValue=float("nan"))
            del mapx, mapy
            t["fino"] = {"modelo": fino["modelo"], "pares": fino["pares"], "residuo_px": fino["residuo_px"]}
            return a, np.asarray(fino["M_afin"], np.float64), emp     # la matriz (drizzle, informes): la mejor afín
        for k in range(c):
            a[k] = cv2.warpAffine(np.asarray(src[k], np.float32), Mx, (w, h), flags=cv2.INTER_LANCZOS4,
                                  borderMode=cv2.BORDER_CONSTANT, borderValue=float("nan"))
        return a, Mx, emp

    from concurrent.futures import ThreadPoolExecutor, Future
    # HILOS_ALINEADO = 1: en el hilo principal, sin pool. Con 4 hilos SASpro 2.2.3 se quedó colgado dos veces al
    # empezar el alineado (M31, 13-dic: 0 % de CPU, en el segundo apilado de la misma sesión, tras la integración
    # numba en paralelo del primero); la primera pasada de cada sesión iba bien.
    hilos = HILOS_ALINEADO if HILOS_ALINEADO else max(1, min(4, (os.cpu_count() or 2) // 4))
    ventana = hilos + 2                          # tomas alineadas en memoria a la vez

    class _EnLinea:                              # mismo uso que el pool, pero ejecuta en el sitio
        def submit(self, fn, *a):
            f = Future()
            try:
                f.set_result(fn(*a))
            except Exception as e:
                f.set_exception(e)
            return f

        def shutdown(self, **k):
            pass

    ex = ThreadPoolExecutor(hilos) if hilos > 1 else _EnLinea()   # uno nuevo por trabajo
    pasos.append(f"Alineado: empieza ({hilos} hilo{'s' if hilos > 1 else ''}, {len(tomas)} tomas)")
    try:
        pend = {}
        sig = 0
        for i, t in enumerate(tomas):
            while sig < len(tomas) and sig < i + (ventana if hilos > 1 else 1):
                pend[sig] = ex.submit(_alinear_una, sig, tomas[sig])
                sig += 1
                _ev()
            fut = pend.pop(i)
            t_w = time.time()
            while not fut.done():
                _ev()
                time.sleep(0.05)
                if time.time() - t_w > MAX_ESPERA_TOMA_S:
                    raise TimeoutError(f"El alineado de {Path(t['ruta']).name} lleva más de {MAX_ESPERA_TOMA_S} s "
                                       f"en un hilo: bloqueado. Pon HILOS_ALINEADO = 1 en apilado.py.")
            try:
                a, Mx, emp = fut.result()
            except Exception as e:
                fallos.append(f"{Path(t['ruta']).name}: {str(e)[:100]}")
                t["fallo"] = True
                continue
            t["M"] = Mx
            t["emparejadas"] = emp
            if emp is not None:
                t["giro_grados"] = _r(math.degrees(math.atan2(Mx[1, 0], Mx[0, 0])), 2)
            dst = trab / f"a_{i:04d}.npy"
            np.save(dst, a)
            del a
            try:
                Path(t["npy"]).unlink()
            except OSError:
                pass
            t["npy"] = dst
            _ev()
    finally:
        ex.shutdown(wait=False, cancel_futures=True)   # si algo se cuelga o falla, no esperar a los hilos
    n_tot = len(tomas)
    tomas = [t for t in tomas if not t.get("fallo")]
    n = len(tomas)
    pasos.append(f"Alineadas {n} de {n_tot} con astroalign de SASpro contra {ref_txt} ({hilos} hilos, "
                 f"{_r((time.time() - t_al) / 60, 1)} min)")
    finos = [t["fino"] for t in tomas if t.get("fino")]
    if finos:
        mods = sorted({f_["modelo"] for f_ in finos})
        pasos.append(f"Alineado fino con todas las estrellas ({', '.join(mods)}) en {len(finos)} tomas: mediana de "
                     f"{int(np.median([f_['pares'] for f_ in finos]))} estrellas por toma, residuo mediano "
                     f"{_r(float(np.median([f_['residuo_px'] for f_ in finos])), 3)} px por estrella")
    sin_fino = [t for t in tomas if t.get("fino_fallo")]
    if sin_fino:
        pasos.append(f"Alineado fino no hecho en {len(sin_fino)} tomas (se quedan con la matriz de astroalign): "
                     + "; ".join(f"{Path(t['ruta']).name}: {t['fino_fallo']}" for t in sin_fino[:3]))
    if fallos:
        avisos.append(f"No se alinearon {len(fallos)}: " + "; ".join(fallos[:10]))
    if n < 3:
        raise RuntimeError("Menos de 3 tomas alineadas.")

    # --- 4. normalización y pesos ----------------------------------------------------------------------------------
    estad = []
    for t in tomas:
        a = np.load(t["npy"], mmap_mode="r")
        estad.append([_C._mad(np.asarray(a[k, ::4, ::4])) for k in range(c)])
    if referencia or iref is None:
        est_ref = [(float(np.median([e[k][0] for e in estad])), float(np.median([e[k][1] for e in estad])))
                   for k in range(c)]
    else:
        est_ref = estad[iref]
    try:
        fot = _escala_fotometrica(tomas, Lr, c)
    except Exception as ex:                      # nunca tumbar el apilado por esto: se sigue con el MAD
        fot = None
        avisos.append(f"Escala fotométrica fallida ({ex}); normalizado por MAD")
    if fot is not None:
        esc_f, n_est = fot
        pasos.append(f"Normalización por fotometría de {n_est} estrellas: escalas {_r(float(esc_f.min()), 3)}–"
                     f"{_r(float(esc_f.max()), 3)} (el MAD igualaba el ruido, no la señal)")
    else:
        pasos.append("Normalización por MAD (pocas estrellas para la fotométrica)")
    for i, (t, e) in enumerate(zip(tomas, estad)):
        if fot is not None:
            t["norm"] = [(1.0 / max(float(esc_f[i, k]), 1e-6), e[k][0], est_ref[k][0]) for k in range(c)]
        else:
            t["norm"] = [(est_ref[k][1] / max(e[k][1], 1e-9), e[k][0], est_ref[k][0]) for k in range(c)]
        sig = t["m"]["ruido"] * t["norm"][0][0]
        t["peso"] = 1.0 / max(sig, 1e-9) ** 2
    pmax = max(t["peso"] for t in tomas)
    for t in tomas:
        t["peso"] /= pmax
    # pesos: 1/σ² entre FWHM^p (solo si todas las tomas tienen FWHM del medidor nuevo); el 1/σ² puro se guarda
    con_fwhm = bool(all(t["m"].get("fwhm") and not t["m"].get("medidor") for t in tomas))
    for t in tomas:
        t["peso_ruido"] = t["peso"]
    if con_fwhm and POTENCIA_PESOS:
        fmed = float(np.median([t["m"]["fwhm"] for t in tomas]))
        for t in tomas:
            t["peso"] = t["peso_ruido"] * (fmed / t["m"]["fwhm"]) ** POTENCIA_PESOS
        pmax = max(t["peso"] for t in tomas)
        for t in tomas:
            t["peso"] /= pmax
    txt_pesos = f" con pesos 1/σ²/FWHM{'' if POTENCIA_PESOS == 1 else f'^{POTENCIA_PESOS:g}'}" if con_fwhm and POTENCIA_PESOS else " con pesos 1/σ²"
    con_frec = bool(pesos and FRECUENCIAS_SUELO is not None and con_fwhm and n >= 8)

    # --- 5. integración por franjas -------------------------------------------------------------------------------
    variantes = []
    for cod in metodos:
        if cod not in METODOS:
            raise ValueError(f"Método {cod} no válido: {', '.join(METODOS)}.")
        variantes.append((cod, False))
        if pesos:
            variantes.append((cod, True))
    res = {v: np.empty((c, h, w), np.float32) for v in variantes}
    rech = {v: [] for v in variantes}
    filas = _C._filas_por_franja(n, c, w, 1.2e8)
    t_int = time.time()
    mm = [np.load(t["npy"], mmap_mode="r") for t in tomas]
    wts = np.array([t["peso"] for t in tomas], np.float32)
    for y0 in range(0, h, filas):
        y1 = min(h, y0 + filas)
        cubo = np.empty((n, c, y1 - y0, w), np.float32)
        for i, t in enumerate(tomas):
            b = np.asarray(mm[i][:, y0:y1, :], np.float32)
            for k, (s, m0, m1) in enumerate(t["norm"]):
                cubo[i, k] = (b[k] - m0) * s + m1
        red, motor_int = _reducir_variantes(cubo, variantes, wts)
        for v_ in variantes:
            out, rr = red[v_]
            res[v_][:, y0:y1] = out
            rech[v_].append(rr)
        _ev()
    del cubo
    pasos.append(f"Integración por franjas de {filas} filas ({motor_int}): {len(variantes)} candidatos, "
                 f"{_r((time.time() - t_int) / 60, 1)} min")
    if con_frec:
        # candidato nítido: el mismo apilado con pesos, corregido frecuencia a frecuencia con la PSF de cada toma
        t_fr = time.time()
        try:
            vb = (metodos[0], True)
            mb = MP.medir_psf(_C._lum(np.nan_to_num(res[vb], nan=0.0)), snr_min=30.0, zonas=False, detalle=True)
            if not mb.get("fwhm") or mb["estrellas"] < 30:
                raise RuntimeError("menos de 30 estrellas medibles en el apilado")
            pp = mb["pos"][np.argsort(-mb["snr"])[:1500]]

            def _toma_norm(i):
                b = np.array(mm[i], np.float32)
                for k_, (s_, m0, m1) in enumerate(tomas[i]["norm"]):
                    b[k_] = (b[k_] - m0) * s_ + m1
                return b

            out_f, inf_f = FR.combinar(_toma_norm, n, res[vb], [t["peso_ruido"] for t in tomas],
                                       lambda Lx: MP.medir_psf(Lx, posiciones=pp, snr_min=20.0, zonas=False),
                                       suelo=FRECUENCIAS_SUELO, hilos=max(2, (os.cpu_count() or 4) // 2), latido=_ev,
                                       paralelo=HILOS_FRECUENCIAS)
            vf = (metodos[0], "frecuencias")
            variantes.append(vf)
            res[vf] = out_f
            rech[vf] = rech[vb]
            pasos.append(f"Candidato por frecuencias (PSF de cada toma alineada: FWHM {inf_f['fwhm_min']}–"
                         f"{inf_f['fwhm_max']} px, mediana {inf_f['fwhm_mediana']}; suelo {FRECUENCIAS_SUELO:g}; "
                         f"recortado {inf_f['recortado_pct']} % de píxeles; {inf_f['sin_psf']} tomas sin PSF propia): "
                         f"{_r((time.time() - t_fr) / 60, 1)} min")
        except Exception as e:
            avisos.append(f"candidato por frecuencias no hecho: {str(e)[:200]}")
    del mm

    # --- 6. medidas, recomendación y salida ------------------------------------------------------------------------
    sin_datos = ~np.isfinite(res[variantes[0]][0])
    cab0 = tomas[0]["cab"]
    candidatos = []
    cdir = salida / "candidatos_apilado"
    cdir.mkdir(exist_ok=True)
    for v in variantes:
        p = np.nan_to_num(res[v], nan=0.0)
        L = _C._lum(p)
        m = _medir(L)
        calientes = _calientes_mp(L, m["ruido"])
        neg = float((L[~sin_datos] < 0).mean()) if (~sin_datos).any() else 0.0
        candidatos.append({"metodo": METODOS[v[0]][3] + (f"{txt_pesos} y combinación por frecuencias (suelo {FRECUENCIAS_SUELO:g})"
                                                        if v[1] == "frecuencias" else txt_pesos if v[1] else ""),
                           "clave": v,
                           "ruido_cielo": m["ruido"], "ruido_grueso": _ruido_grueso(L), "fwhm_px": m["fwhm"],
                           "estrellas": m["estrellas"],
                           "calientes_por_mp": _r(calientes, 2), "rechazo_pct": _r(100 * float(np.mean(rech[v])), 2),
                           "negativos_pct": _r(100 * neg, 3)})
        _ev()
    elegido = _recomendar(candidatos)
    info_drz = None
    if con_drizzle:
        try:
            info_drz = _drizzle(tomas, elegido, res, candidatos, drizzle, mosaico, patron, h, w, c, avisos, pasos)
        except Exception as e:
            avisos.append(f"drizzle no hecho: {str(e)[:200]}")
        if any(x.get("escala") for x in candidatos):
            elegido = _recomendar(candidatos)
    rmin = min(x["ruido_cielo"] for x in candidatos)
    usadas = tomas
    rutas = {}
    prev = salida / "prev"
    prev.mkdir(exist_ok=True)
    ps_comun = _C._params(np.nan_to_num(res[elegido["clave"]], nan=0.0))   # mismo estirado para comparar a la vista
    for x in candidatos:
        x["ruido_rel"] = _r(x["ruido_cielo"] / rmin, 4)
        x["fwhm_px"] = _r(x["fwhm_px"], 2) if x["fwhm_px"] else None
        sd_x = ~np.isfinite(res[x["clave"]][0])
        p = np.nan_to_num(res[x["clave"]], nan=0.0)
        extra = {"HISTORY": f"SetiAstroPilot apilarCandidatos: {x['metodo']}"}
        esc = x.get("escala") or 1
        if esc != 1:
            extra["DRIZZLE"] = float(esc)
            for kp in ("XPIXSZ", "YPIXSZ"):
                vp = _num(cab0.get(kp)) if cab0 else None
                if vp:
                    extra[kp] = vp / esc
        neg = x["negativos_pct"] / 100
        if neg > 0.001:
            ped = float(-np.percentile(p[:, ~sd_x], 0.01))
            p = p + ped
            p[:, sd_x] = 0.0
            extra["PEDESTAL"] = _r(ped * 65535, 1)
            x["pedestal_adu"] = extra["PEDESTAL"]
        cab = _cabecera_salida(cab0, g, usadas, extra)
        suf = f"{x['clave'][0]}{'_frecuencias' if x['clave'][1] == 'frecuencias' else '_pesos' if x['clave'][1] else ''}"
        if x is elegido:
            ruta = salida / f"{etiqueta}_{len(usadas)}x{g['exp']:g}s{'' if esc == 1 else f'_drizzle{esc:g}x'}.fits"
        else:
            ruta = cdir / f"{etiqueta}_{suf}.fits"
        _C._escribir_fits(ruta, p, cab)
        rutas[x["metodo"]] = str(ruta)
        x["fichero"] = str(ruta)
        try:
            x["previa"] = _C._previa(p, ps_comun, prev / f"{etiqueta}{'' if x is elegido else '_' + suf}.jpg")
        except Exception as e:
            avisos.append(f"previa de {x['metodo']}: {str(e)[:80]}")
        if x is elegido:
            if abrir:
                try:
                    _C._abrir(ctx, p, f"{etiqueta}_master", tomas[0]["meta"])
                except Exception as e:
                    avisos.append(f"No se pudo abrir el master como vista: {str(e)[:100]}")
        x["ruido_cielo"] = _r(x["ruido_cielo"] * 65535, 3)
        x["ruido_grueso"] = _r(x["ruido_grueso"] * 65535, 4) if x.get("ruido_grueso") else None
        del x["clave"]
    # Soltar los mmap que quedan en variables (el último a_XXXX.npy se quedaba sin borrar en Windows: IC 1805 Ha, 28 nov)
    a = b = src = None
    import gc
    gc.collect()
    shutil.rmtree(trab, ignore_errors=True)
    try:
        (salida / "_trabajo_apilado").rmdir()
    except OSError:
        pass
    tabla_tomas = [{"toma": Path(t["ruta"]).name, "noche": t["noche"], "estrellas": t["m"]["estrellas"],
                    "fwhm": _r(t["m"]["fwhm"], 2) if t["m"]["fwhm"] else None,
                    "exc": _r(t["m"]["exc"], 3) if t["m"]["exc"] else None, "peso": _r(t["peso"], 3),
                    "fondo": t["m"].get("fondo"), "nota": t.get("nota"),
                    "emparejadas": t.get("emparejadas"), "giro": t.get("giro_grados"),
                    "alineado_fino": t.get("fino")} for t in usadas]
    por_noche = defaultdict(int)
    for t in usadas:
        por_noche[t["noche"]] += 1
    return {"grupo": g["nombre"], "objeto": objeto, "recomendado": elegido["metodo"], "master": elegido["fichero"],
            "previa": elegido.get("previa"), "candidatos": candidatos, "usadas": len(usadas),
            "usadas_por_noche": dict(por_noche), "horas": _r(len(usadas) * g["exp"] / 3600, 2),
            "referencia": ref_txt, "calibracion": calibracion, "descartes": descartes, "pasos": pasos, "avisos": avisos,
            "tomas": tabla_tomas, "drizzle": info_drz,
            "criterio": ("menos ruido con FWHM ≤ 1,03 × la mejor y calientes ≤ máx(1,5 × mín, mín + 2); los drizzle ×2 solo "
                         "entran si su FWHM (en píxeles nativos) es ≤ 0,95 × la mejor de escala 1 y casi sin huecos. Con drizzle "
                         "decide ruido_grueso (bloques de 8×8 píxeles nativos), no el ruido por píxel. Previas de todos con el mismo estirado en prev/."),
            "duracion_min": _r((time.time() - t0) / 60, 1)}


import functools as _functools


@_functools.wraps(_apilarCandidatos)
def apilarCandidatos(*a, **k):
    ok = False
    try:
        r = _apilarCandidatos(*a, **k)
        ok = True
        return r
    except BaseException:
        if _Bitacora.activa is not None:                  # la traza completa al registro (el puente solo da el tipo)
            import traceback
            tb = traceback.format_exc()
            if len(tb) > 20000:                           # RecursionError: principio y final
                tb = tb[:8000] + "\n[...]\n" + tb[-8000:]
            _Bitacora.activa.f.write(tb)
        raise
    finally:
        _Bitacora.cerrar_activa("fin" if ok else "fin con error")
apilarCandidatos.__name__ = "apilarCandidatos"


LISTA_APILADO = {"inventarioSubs": inventarioSubs, "apilarCandidatos": apilarCandidatos}

