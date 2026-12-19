# SirilAstroPilot — herramientas de la lista blanca.
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# Cada herramienta es una función f(siril, **args) que devuelve algo serializable a JSON.
# El puente (puente/SirilAstroPilot.py) solo ejecuta las que están en LISTA, desde un único hilo.
# Siril tiene una sola imagen cargada: no hay parámetro "vista" como en PixInsight.
#
# Convenciones:
# - Valores de píxel normalizados a 0–1 (16 bits se dividen entre 65535).
# - Coordenadas como se ven en pantalla: (0, 0) arriba a la izquierda; rect = [x0, y0, x1, y1], x1 e y1 excluidos.
# - Nada de image_lock() alrededor de siril.cmd(): el comando no podría tomar el hilo de proceso.

import math
import os
import re
import shutil
import sys
import time
from pathlib import Path

import numpy as np

try:
    import sirilpy as s
except ImportError:          # pruebas fuera de Siril (pruebas/simulador.py)
    s = None

VERSION = "0.1.0"
DATOS = Path.home() / ".sirilastropilot"
PREVIAS = DATOS / "previas"
CANALES = ("R", "G", "B")
PROGRESO = {"texto": "", "desde": 0.0}   # lo rellenan los trabajos largos (apilado); el puente lo enseña en __estado


# --- Rutas por sistema (19 dic 2026, Rafael: «¿funcionaría en Linux?»). En Windows dan lo mismo que antes. ---------

def dir_datos_usuario():
    """Carpeta de datos del usuario, la misma que usan Siril y SASpro: %LOCALAPPDATA% en Windows,
    ~/Library/Application Support en macOS y $XDG_DATA_HOME o ~/.local/share en Linux."""
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def carpetas_programas():
    """Dónde se suelen instalar a mano los programas externos (GraXpert, StarNet2, RC Astro, ASTAP...)."""
    h = Path.home()
    if sys.platform == "win32":
        loc = os.environ.get("LOCALAPPDATA", "")
        return [Path(p) for p in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramW6432"),
                                  os.environ.get("ProgramFiles(x86)"), loc, loc and os.path.join(loc, "Programs")) if p]
    if sys.platform == "darwin":
        return [Path("/Applications"), h / "Applications", Path("/usr/local/bin"), Path("/opt/homebrew/bin")]
    return [Path("/opt"), Path("/usr/local"), Path("/usr/local/bin"), h / "Applications", h / ".local" / "bin",
            h / "bin", h / "opt", h]


def es_ejecutable(ruta):
    """Fichero que se puede lanzar (en Linux y macOS, con permiso de ejecución)."""
    try:
        return bool(ruta) and os.path.isfile(ruta) and (sys.platform == "win32" or os.access(ruta, os.X_OK))
    except (TypeError, ValueError, OSError):
        return False


def programas_instalados(patrones):
    """Ejecutables que casan con los patrones glob (relativos a carpetas_programas), sin repetir y en orden."""
    import glob as _glob
    vistos = []
    for base in carpetas_programas():
        for pat in patrones:
            for x in sorted(_glob.glob(str(base / pat))):
                if x not in vistos and es_ejecutable(x):
                    vistos.append(x)
    return vistos


# --- Utilidades --------------------------------------------------------------------------------------------

def _r(x, n=6):
    """Redondea floats (y numpy) para que el JSON sea corto."""
    try:
        x = float(x)
    except (TypeError, ValueError):
        return x
    if math.isnan(x) or math.isinf(x):
        return None
    return round(x, n)


def _hay_imagen(siril):
    if not siril.is_image_loaded():
        raise RuntimeError("No hay ninguna imagen cargada en Siril. Usa abrirImagen.")


def _info(siril):
    """Metadatos sin píxeles: tamaño, canales, bitpix, orden de filas."""
    _hay_imagen(siril)
    f = siril.get_image(with_pixels=False)
    c, h, w = siril.get_image_shape()
    bitpix = int(f.bitpix) if f is not None and f.bitpix is not None else None
    return {
        "ancho": w, "alto": h, "canales": c,
        "bitpix": bitpix,
        "tipo": "float32" if bitpix in (-32, -64) else "uint16",
        "top_down": bool(getattr(f, "top_down", False)),
        "fichero": siril.get_image_filename(),
    }


def _escala(info):
    """Divisor para pasar a 0–1 según el tipo de datos de Siril (USHORT o FLOAT)."""
    return 1.0 if info["tipo"] == "float32" else 65535.0


def _pixeles(siril, info=None):
    """Píxeles reales como float32 0–1, forma (canales, alto, ancho), fila 0 arriba."""
    info = info or _info(siril)
    a = siril.get_image_pixeldata()
    if a.ndim == 2:
        a = a[np.newaxis, :, :]
    a = a.astype(np.float32, copy=False)
    k = _escala(info)
    if k != 1.0:
        a = a / np.float32(k)
    if not info["top_down"]:
        a = a[:, ::-1, :]
    return a


def _rect(rect, w, h):
    if rect is None:
        return 0, 0, w, h
    if not isinstance(rect, (list, tuple)) or len(rect) != 4:
        raise ValueError("rect debe ser [x0, y0, x1, y1].")
    x0, y0, x1, y1 = (int(round(v)) for v in rect)
    x0, x1 = max(0, min(x0, w)), max(0, min(x1, w))
    y0, y1 = max(0, min(y0, h)), max(0, min(y1, h))
    if x1 - x0 < 2 or y1 - y0 < 2:
        raise ValueError(f"rect vacío o fuera de la imagen ({w}×{h}).")
    return x0, y0, x1, y1


def _est(a):
    """Estadísticas de un canal (array 2D 0–1). MAD sin normalizar, como en la guía."""
    v = a.ravel()
    med = float(np.median(v))
    return {
        "mediana": _r(med), "mad": _r(np.median(np.abs(v - med))),
        "media": _r(v.mean()), "min": _r(v.min()), "max": _r(v.max()),
    }


def _ruta(ruta, campo="fichero"):
    if not ruta or not isinstance(ruta, str):
        raise ValueError(f"Falta {campo} (ruta absoluta).")
    p = Path(os.path.expanduser(ruta))
    if not p.is_absolute():
        raise ValueError(f"{campo} debe ser una ruta absoluta: {ruta}")
    return p


def _arg_cmd(p: Path) -> str:
    """Ruta como argumento de un comando de Siril: barras normales y entre comillas."""
    t = str(p).replace("\\", "/")
    if '"' in t:
        raise ValueError("La ruta no puede llevar comillas.")
    return f'"{t}"'


# --- Herramientas: lectura ---------------------------------------------------------------------------------

def ping(siril):
    """Comprueba que el puente y Siril responden."""
    r = {"herramientas": VERSION, "sirilpy": getattr(s, "__version__", None) if s else None,
         "imagen_cargada": bool(siril.is_image_loaded()), "directorio": siril.get_siril_wd()}
    if r["imagen_cargada"]:
        r["imagen"] = _info(siril)
    try:
        import syqon
        sq = syqon.estado()      # no «s»: es el módulo sirilpy en este fichero (UnboundLocalError en ping)
        r["syqon"] = {"version": sq.get("version"), "gratis": [m for m in syqon.GRATIS if m in sq["modelos"]]} \
            if sq.get("disponible") else None
    except Exception:
        r["syqon"] = None
    return r


def imagen(siril):
    """Datos de la imagen cargada (equivalente a 'vistas' de PixInsight, con una sola imagen)."""
    i = _info(siril)
    k = siril.get_image_keywords()
    i["astrometria"] = bool(getattr(k, "pltsolvd", False)) if k else False
    if not i["astrometria"]:                      # WCS de la cabecera de otro programa (Siril no pone PLTSOLVD)
        try:
            i["astrometria"] = bool(siril.pix2radec(i["ancho"] / 2.0, i["alto"] / 2.0))
        except Exception:
            pass
    i["historial"] = (siril.get_image_history() or [])[-10:]
    return i


def estadisticas(siril, rect=None, bordes=None):
    """Mediana, MAD, media, mín. y máx. por canal (0–1). Con bordes, franjas de borde frente al centro."""
    info = _info(siril)
    w, h = info["ancho"], info["alto"]
    if rect is None and not bordes:
        # Rápido: estadísticas que ya calcula Siril.
        # Si Siril aún no las ha calculado devuelve -999999 (recién cargada): entonces se calculan con numpy.
        k = _escala(info)
        r = {}
        validas = True
        for c in range(info["canales"]):
            st = siril.get_image_stats(c)
            if st is None or min(st.median, st.mad, st.mean) <= -999000:
                validas = False
                break
            r[CANALES[c] if info["canales"] == 3 else "K"] = {
                "mediana": _r(st.median / k), "mad": _r(st.mad / k), "media": _r(st.mean / k),
                "min": _r(st.min / k), "max": _r(st.max / k), "ruido_fondo": _r(st.bgnoise / k),
            }
        if validas and r:
            return {"ancho": w, "alto": h, "canales": r}
    a = _pixeles(siril, info)
    x0, y0, x1, y1 = _rect(rect, w, h)
    nombres = CANALES if info["canales"] == 3 else ("K",)
    sub = a[:, y0:y1, x0:x1]
    r = {"rect": [x0, y0, x1, y1], "canales": {n: _est(sub[i]) for i, n in enumerate(nombres)}}
    if bordes:
        b = int(bordes)
        if b < 2 or 2 * b >= min(x1 - x0, y1 - y0):
            raise ValueError("bordes debe ser > 1 y menor que la mitad del lado menor.")
        zonas = {
            "izquierda": sub[:, :, :b], "derecha": sub[:, :, -b:],
            "arriba": sub[:, :b, :], "abajo": sub[:, -b:, :],
            "centro": sub[:, (y1 - y0) // 2 - b // 2:(y1 - y0) // 2 + b // 2 + 1,
                             (x1 - x0) // 2 - b // 2:(x1 - x0) // 2 + b // 2 + 1],
        }
        med = {z: [float(np.median(v[i])) for i in range(v.shape[0])] for z, v in zonas.items()}
        r["bordes"] = {z: [_r(m) for m in med[z]] for z in zonas}
        r["caida_vs_centro"] = {z: [_r(m - c) for m, c in zip(med[z], med["centro"])]
                                for z in ("izquierda", "derecha", "arriba", "abajo")}
    return r


def verPrevia(siril, ficheros=None):
    """Devuelve previas que ya existen (las sueltas de una comparación) para mirarlas en detalle."""
    import plancha as _plancha
    return _plancha.ver(ficheros)


def previa(siril, lado=1600, rect=None, enlazado=None, fichero=None):
    """JPG con el autoestirado de Siril (sin tocar la imagen). Con rect, recorte al 100 % si cabe en 'lado'.
    enlazado: por defecto, por canal si la imagen es lineal (un master sin calibrar sale azul o verde con el estirado
    enlazado: M31, 10 nov 2026) y enlazado si ya está estirada (para ver el color real)."""
    from PIL import Image
    if fichero and Path(str(fichero)).suffix.lower() not in (".jpg", ".jpeg"):
        # IC 405 con Qwen (RDNA, 21 nov 2026): previa(fichero=<capa SII .fit>) para «ver» esa capa escribió el JPG encima
        # del .fit (92 MB → 37 KB) y la capa se perdió; luego abrirImagen falló una y otra vez. fichero es la SALIDA.
        raise ValueError(f"fichero es el JPG de SALIDA de la previa (.jpg), no la imagen que quieres ver: '{Path(str(fichero)).name}' "
                         "no se toca. La previa es de la imagen CARGADA: para ver otro fichero, abrirImagen con él y luego previa "
                         "sin fichero.")
    info = _info(siril)
    w, h = info["ancho"], info["alto"]
    if enlazado is None:
        try:
            st = [siril.get_image_stats(c) for c in range(info["canales"])]
            med = [x.median / _escala(info) for x in st if x is not None and x.median > -999000]
        except Exception:
            med = []
        if not med:
            med = [float(np.median(_pixeles(siril, info)[:, ::8, ::8]))]
        enlazado = max(med) >= 0.05
    a = siril.get_image_pixeldata(preview=True, linked=bool(enlazado))   # uint8, ya estirada
    if a.ndim == 2:
        a = a[np.newaxis, :, :]
    if not info["top_down"]:
        a = a[:, ::-1, :]
    x0, y0, x1, y1 = _rect(rect, w, h)
    a = a[:, y0:y1, x0:x1]
    img = Image.fromarray(np.ascontiguousarray(a[0] if a.shape[0] == 1 else np.moveaxis(a, 0, -1)))
    lado = max(64, int(lado))
    if max(img.size) > lado:
        img.thumbnail((lado, lado), Image.LANCZOS)
    PREVIAS.mkdir(parents=True, exist_ok=True)
    if fichero:
        p = _ruta(fichero)
    else:
        base = Path(info["fichero"] or "imagen").stem
        p = PREVIAS / (f"{base}_{x0}_{y0}.jpg" if rect else f"{base}.jpg")
    p.parent.mkdir(parents=True, exist_ok=True)   # carpeta nueva del modelo (M31, 17 dic 2026: FileNotFoundError)
    img.save(p, "JPEG", quality=90)
    return {"fichero": str(p), "ancho": img.size[0], "alto": img.size[1], "enlazado": bool(enlazado),
            "escala": _r(img.size[0] / (x1 - x0), 3), "rect": [x0, y0, x1, y1] if rect else None}


def _con_datos(lum, mediana):
    """Píxeles con datos: sobre el 25 % de la mediana, o con ruido (distintos de sus vecinos). El relleno de una cuña es
    plano; el polvo oscuro de una capa con el fondo restado (desmezclarDualBand: cielo ≈ 0) no lo es (IC 1396, 14 nov
    2026: salían 0,66 % de «cuñas» y recortarBordes quería dejar 5184×384)."""
    datos = lum > max(1e-6, 0.25 * mediana)
    ruido = np.zeros_like(datos)
    ruido[:, :-1] |= np.abs(np.diff(lum, axis=1)) > 1e-7
    ruido[:-1, :] |= np.abs(np.diff(lum, axis=0)) > 1e-7
    return datos | (ruido & (lum > 1e-6))


def _zonas_vacias(lum, mediana):
    """Ancho de las zonas sin datos (cuñas tras alinear) en cada lado: por cada fila (izquierda/derecha) o
    columna (arriba/abajo), píxeles desde el borde hasta el primer dato; por lado, percentil 95 y máximo.
    Las cuñas no siempre son cero exacto pero quedan muy por debajo del fondo: umbral relativo a la mediana."""
    datos = _con_datos(lum, mediana)
    h, w = datos.shape

    def hasta_dato(m, eje):
        # argmax da el primer True. Las filas/columnas sin ningún dato ya las cuenta el lado perpendicular
        # (son la banda de arriba/abajo o izquierda/derecha): se dejan fuera para no medir todo el ancho.
        hay = m.any(axis=eje)
        n = np.argmax(m, axis=eje)[hay]
        return n if n.size else np.zeros(1, dtype=int)

    medidas = {
        "izquierda": hasta_dato(datos, 1), "derecha": hasta_dato(datos[:, ::-1], 1),
        "arriba": hasta_dato(datos, 0), "abajo": hasta_dato(datos[::-1, :], 0),
    }
    p95 = {lado: int(np.percentile(v, 95)) for lado, v in medidas.items()}
    maximo = {lado: int(v.max()) for lado, v in medidas.items()}
    return p95, maximo, _r(100.0 * float((~datos).mean()), 3)


def analizarMaster(siril, estrellas=True):
    """Paso 1 lineal: cabecera, escala, estadísticas, saturados, si está lineal, estrellas y bordes sin datos."""
    info = _info(siril)
    k = siril.get_image_keywords()
    cab = {}
    if k:
        for campo in ("object", "filter", "instrume", "telescop", "bayer_pattern", "exposure", "livetime",
                      "stackcnt", "focal_length", "pixel_size_x", "binning_x", "gain", "offset", "ccd_temp",
                      "ra", "dec", "pltsolvd"):
            v = getattr(k, campo, None)
            if v not in (None, "", 0, 0.0):
                cab[campo] = _r(v, 5) if isinstance(v, float) else v
        if getattr(k, "date_obs", None):
            cab["date_obs"] = str(k.date_obs)
    escala = None
    if k and k.focal_length and k.pixel_size_x:
        escala = 206.265 * k.pixel_size_x * max(1, k.binning_x or 1) / k.focal_length
    a = _pixeles(siril, info)
    nombres = CANALES if info["canales"] == 3 else ("K",)
    canales = {}
    for i, n in enumerate(nombres):
        e = _est(a[i])
        e["saturados_pct"] = _r(100.0 * float((a[i] >= 0.999).mean()), 4)
        e["ceros_pct"] = _r(100.0 * float((a[i] <= 0).mean()), 4)
        canales[n] = e
    lum = a.mean(axis=0)
    med = float(np.median(lum))
    bordes, bordes_max, cunas_pct = _zonas_vacias(lum, med)
    # Fondo en una rejilla 3×3 (medianas): primera idea del gradiente, sin interpretar.
    h, w = lum.shape
    rejilla = [[_r(np.median(lum[f * h // 3:(f + 1) * h // 3, c * w // 3:(c + 1) * w // 3]))
                for c in range(3)] for f in range(3)]
    mad = float(np.median(np.abs(lum - med)))
    senal_pct = _r(100.0 * float((lum > med + 5 * 1.4826 * mad).mean()), 2)
    r = {
        "imagen": info, "cabecera": cab,
        "escala_arcsec_px": _r(escala, 3),
        "campo_arcmin": [_r(escala * info["ancho"] / 60, 1), _r(escala * info["alto"] / 60, 1)] if escala else None,
        "lineal": all(c["mediana"] < 0.05 for c in canales.values()),
        "canales": canales,
        "fondo_rejilla_3x3": rejilla,
        "senal_pct": senal_pct,
        "vacio_por_lado_px": bordes,
        "vacio_max_px": bordes_max,
        "cunas_pct": cunas_pct,
    }
    if estrellas:
        r["estrellas"] = _estrellas(siril, escala)
    return r


def _estrellas(siril, escala=None):
    try:
        lista = siril.get_image_stars() or []
    except Exception as e:      # sin estrellas detectables no es un fallo del análisis
        return {"error": str(e)}
    if not lista:
        return {"n": 0}
    fw = np.array([(p.fwhmx + p.fwhmy) / 2 for p in lista if p.fwhmx > 0])
    red = np.array([p.fwhmy / p.fwhmx for p in lista if p.fwhmx > 0])
    br = max(lista, key=lambda p: p.A)
    r = {
        "n": len(lista),
        "fwhm_px_mediana": _r(np.median(fw), 2) if fw.size else None,
        "redondez_mediana": _r(np.median(red), 3) if red.size else None,
        "saturadas": sum(1 for p in lista if p.has_saturated),
        "mas_brillante": {"x": _r(br.xpos, 1), "y": _r(br.ypos, 1), "fwhm_px": _r((br.fwhmx + br.fwhmy) / 2, 2),
                          "saturada": bool(br.has_saturated)},
    }
    if escala and r["fwhm_px_mediana"]:
        r["fwhm_arcsec_mediana"] = _r(r["fwhm_px_mediana"] * escala, 2)
    return r


def estrellas(siril):
    """Detecta estrellas con la configuración actual de Siril: número, FWHM, redondez, saturadas."""
    _hay_imagen(siril)
    k = siril.get_image_keywords()
    escala = (206.265 * k.pixel_size_x * max(1, k.binning_x or 1) / k.focal_length
              if k and k.focal_length and k.pixel_size_x else None)
    return _estrellas(siril, escala)


def medirRendimiento(siril, repeticiones=3, estrellas=False):
    """Tiempos del puente con la imagen cargada: metadatos, estadísticas, píxeles a numpy, previa y estrellas."""
    info = _info(siril)
    rep = max(1, min(10, int(repeticiones)))
    mp = info["ancho"] * info["alto"] / 1e6
    mb = info["ancho"] * info["alto"] * info["canales"] * (4 if info["tipo"] == "float32" else 2) / 2**20

    def medir(fn):
        t = []
        for _ in range(rep):
            t0 = time.perf_counter()
            fn()
            t.append((time.perf_counter() - t0) * 1000)
        return {"ms_mediana": _r(np.median(t), 1), "ms_min": _r(min(t), 1)}

    r = {"imagen": {"mp": _r(mp, 1), "mb": _r(mb, 1), **info}, "repeticiones": rep, "pruebas": {}}
    p = r["pruebas"]
    p["forma"] = medir(siril.get_image_shape)
    p["metadatos"] = medir(lambda: siril.get_image(with_pixels=False))
    p["estadisticas_siril"] = medir(lambda: [siril.get_image_stats(c) for c in range(info["canales"])])
    p["pixeles_numpy"] = medir(siril.get_image_pixeldata)
    p["pixeles_numpy"]["mb_s"] = _r(mb / (p["pixeles_numpy"]["ms_mediana"] / 1000), 0)
    p["previa_8bits"] = medir(lambda: siril.get_image_pixeldata(preview=True))
    a = _pixeles(siril, info)
    p["mediana_numpy"] = medir(lambda: np.median(a[0]))
    if estrellas:
        p["estrellas"] = medir(siril.get_image_stars)
    return r


def registro(siril, lineas=80, filtro=None, solo_errores=False):
    """Últimas líneas del registro (consola) de Siril. Con solo_errores, solo las que parecen errores o avisos."""
    t = siril.get_siril_log() or ""
    ls = [l for l in t.splitlines() if l.strip()]
    if solo_errores:
        claves = ("error", "fail", "fall", "no se", "cannot", "can't", "unable", "warning", "aviso", "traceback",
                  "exception")
        ls = [l for l in ls if any(c in l.lower() for c in claves)]
    if filtro:
        ls = [l for l in ls if str(filtro).lower() in l.lower()]
    n = max(1, min(500, int(lineas)))
    return {"total": len(ls), "lineas": ls[-n:]}


# --- Herramientas: disco -----------------------------------------------------------------------------------

EXT_ABRIR = {".fit", ".fits", ".fts", ".fz", ".tif", ".tiff", ".xisf", ".png", ".jpg", ".jpeg", ".cr2", ".cr3",
             ".nef", ".arw", ".dng", ".raf", ".orf", ".rw2", ".pef", ".ser", ".avi"}


def ruta_legible(p):
    """Para .xisf: FITS propio en ~/.sirilastropilot/xisf (reutilizado si es más nuevo que el XISF), porque Siril 1.4 leyó
    algún XISF desplazado 1440 px (11 nov 2026). Devuelve (ruta a abrir, aviso o None)."""
    p = Path(p)
    if p.suffix.lower() != ".xisf":
        return p, None
    from xisf import xisf_a_fits
    conv = DATOS / "xisf"
    conv.mkdir(parents=True, exist_ok=True)
    dst = conv / (p.stem + ".fit")
    try:
        if dst.exists() and dst.stat().st_mtime >= p.stat().st_mtime:
            fits = dst
        else:
            if dst.exists():
                dst.unlink()
            fits = xisf_a_fits(p, dst)
    except Exception as e:
        return p, f"no se pudo pasar el XISF a FITS ({e}): abierto tal cual"
    if not fits:
        return p, "XISF comprimido o con un formato que no leo: abierto tal cual con Siril"
    return Path(fits), f"XISF leído como FITS propio ({fits}); guarda las versiones en .fit"


# Paso 5 (Rafael, 12 nov 2026): masters abiertos en esta sesión con abrirImagen, para que el gradiente se pare si hay dos
# o más sin alinear. Siril sólo tiene una imagen cargada, así que se recuerdan aquí (sobrevive a la recarga del módulo).
# Clave: _clave(ruta); valor: ruta original. Al recargar el puente o el módulo se vacía. Los ficheros con «_alin» (salida de alinearMasters) no cuentan.
MASTERS_ABIERTOS = globals().get("MASTERS_ABIERTOS", {})
GUARDADOS = globals().get("GUARDADOS", set())   # versiones guardadas en esta sesión: al reabrirlas no son otro master
# Versión guardada -> master del que sale (18 nov 2026, pasada de Gemini en IC 1396: el recorte guardado del master
# se tomaba por un segundo master «de otro tamaño» y el gradiente pedía alinearlos).
DERIVADAS = globals().get("DERIVADAS", {})


def master_de(ruta):
    """Master del que sale una ruta (ella misma si es un master abierto); None si no se sabe."""
    k = _clave(ruta)
    return MASTERS_ABIERTOS.get(k) or DERIVADAS.get(k)


def _clave(ruta):
    """Misma clave para la misma ruta escrita con / o \\ y en mayúsculas o minúsculas (Siril devuelve /)."""
    return os.path.normcase(os.path.normpath(str(ruta)))


def _es_alineado(nombre):
    return bool(re.search(r"(?i)_alin", str(nombre or "")))


def _a_32_bits(siril, info):
    """JPG/PNG/TIF de 8 bits: Siril los carga como USHORT con valores 0–255 (bitpix 8) y todas las herramientas
    dividen entre 65535, así que la imagen salía casi negra (~0,0006) y se tomaba por lineal (24 nov 2026, la Natural
    de IC 1396 en JPG). Se pasa a float32 0–1 al abrirla, como hace PixInsight."""
    a = siril.get_image_pixeldata()
    with siril.image_lock():
        siril.set_image_pixeldata((a.astype(np.float32) / np.float32(255.0)))
    r = _info(siril)
    if r.get("bitpix") in (-32, -64):
        r["aviso_8_bits"] = "El fichero es de 8 bits: se ha pasado a 32 bits en coma flotante (0–1) al abrirlo."
    else:
        raise RuntimeError(f"El fichero es de 8 bits y Siril no lo ha pasado a 32 bits (bitpix {r.get('bitpix')}).")
    return r


def no_existe(p, patron=None):
    """FileNotFoundError con los ficheros que sí hay y más se parecen. IC 405 con Qwen (20–21 nov 2026): el modelo se
    inventaba nombres («starx_estrellas.fit», «…_SII_2.fit») y repetía el mismo fallo hasta que la herramienta se bloqueaba
    (abrirImagen 5 veces seguidas, y después previa); con la lista corrige a la primera."""
    import difflib
    p = Path(p)
    carpeta = p.parent if p.parent.is_dir() else None
    hay = []
    if carpeta:
        try:
            hay = [f for f in carpeta.iterdir() if f.is_file() and f.suffix.lower() in EXT_ABRIR]
        except OSError:
            hay = []
    elegidos = []
    if patron:
        elegidos = sorted((f for f in hay if f.match(patron)), key=lambda f: f.stat().st_mtime, reverse=True)[:8]
    if not elegidos:
        nombres = {f.name: f for f in hay}
        elegidos = [nombres[n] for n in difflib.get_close_matches(p.name, list(nombres), n=6, cutoff=0.5)]
    msj = f"No existe: {p}"
    if elegidos:
        msj += ". En esa carpeta hay: " + "; ".join(f.name for f in elegidos) + ". Usa uno de esos nombres tal cual."
    elif carpeta is None:
        msj += ". Tampoco existe la carpeta."
    return FileNotFoundError(msj)


# Parámetros que son ficheros de ENTRADA (los de salida, como guardarImagen.fichero o previa.fichero, no se tocan).
CLAVES_ENTRADA = {"fichero", "ficheros", "ha", "oiii", "sii", "hb", "rgb", "l", "estrellas", "starless", "referencia",
                  "mascara", "capa", "capas", "imagen", "base"}
NO_RESOLVER = {"guardarImagen", "exportarFinal", "previa"}
_EXT_FITS = (".fit", ".fits", ".fts")


def _alternativa(p: Path):
    """El único fichero que existe y es «el mismo» que p salvo la extensión FITS (.fit/.fits/.fts) o las mayúsculas.
    IC 405 con Qwen (24 nov 2026, v7): pedía «…_gradiente.fit» cuando se había guardado «…_gradiente.fits», o el nombre
    en minúsculas; abrirImagen daba la lista, pero combinarCandidatos y unirCapas pasaban la ruta a Siril, que sólo
    contestaba «file does not exist or is not accessible» (8 de los 23 errores de la pasada)."""
    carpeta = p.parent
    if not carpeta.is_dir():
        return None
    base, ext = p.stem.lower(), p.suffix.lower()
    exts = _EXT_FITS if ext in _EXT_FITS else (ext,)
    try:
        cand = [f for f in carpeta.iterdir() if f.is_file() and f.stem.lower() == base and f.suffix.lower() in exts]
    except OSError:
        return None
    return cand[0] if len(cand) == 1 else None


def resolver_rutas(nombre, args):
    """Antes de ejecutar una herramienta: las rutas de entrada que no existen se cambian por su única alternativa
    (extensión FITS o mayúsculas); si no hay ninguna, error con los nombres parecidos (no_existe) en lugar del error
    opaco de Siril. Devuelve (args, correcciones)."""
    if nombre in NO_RESOLVER or not isinstance(args, dict):
        return args, []
    fuera, corregidas = dict(args), []

    def una(v):
        if not isinstance(v, str) or not v.strip():
            return v
        p = Path(os.path.expanduser(v.strip()))
        if not p.is_absolute() or p.suffix.lower() not in EXT_ABRIR or p.exists():
            return v
        alt = _alternativa(p)
        if alt is None:
            raise no_existe(p)
        corregidas.append(f"{p.name} → {alt.name}")
        return str(alt)

    for k, v in args.items():
        if k not in CLAVES_ENTRADA:
            continue
        if isinstance(v, list):
            fuera[k] = [una(x) for x in v]
        elif isinstance(v, str) and ";" in v and k == "ficheros":
            fuera[k] = ";".join(una(x.strip()) for x in v.split(";") if x.strip())
        else:
            fuera[k] = una(v)
    return fuera, corregidas


def abrirImagen(siril, fichero):
    """Carga un fichero en Siril (sustituye la imagen cargada). Devuelve sus datos."""
    p = _ruta(fichero)
    if not p.is_file():
        raise no_existe(p)
    if p.suffix.lower() not in EXT_ABRIR:
        raise ValueError(f"Extensión no admitida: {p.suffix}")
    original = p
    p, aviso = ruta_legible(p)
    siril.cmd("load", _arg_cmd(p))
    r = _info(siril)
    if r.get("bitpix") == 8:
        r = _a_32_bits(siril, r)
    if aviso:
        r["aviso"] = aviso
    if (r.get("ancho") or 0) > 1000 and not _es_alineado(original) and _clave(original) not in GUARDADOS \
            and original.suffix.lower() in (".fit", ".fits", ".fts", ".xisf"):
        MASTERS_ABIERTOS[_clave(original)] = os.path.normpath(str(original))
        MASTERS_ABIERTOS[_clave(p)] = os.path.normpath(str(original))   # el FITS propio de un XISF es el mismo master
    _avisar_pasos("_al_abrir", original)
    try:                                        # un master de otro trabajo: la alineación anterior deja de contar
        import multicapa
        aviso_al = multicapa.olvidar_si_ajeno(str(original))
        if aviso_al:
            r["alineacion"] = aviso_al
    except Exception:
        pass
    return r


def _avisar_pasos(nombre, fichero):
    """Entrega: pasos sigue qué versiones tienen las estrellas recombinadas (25 nov 2026)."""
    try:
        import pasos
        getattr(pasos, nombre)(fichero)
    except Exception:
        pass


# extensión -> (comando de Siril, extensiones que puede producir)
GUARDAR = {
    ".fit": ("save", (".fit", ".fits", ".fts")), ".fits": ("save", (".fit", ".fits", ".fts")),
    ".fts": ("save", (".fit", ".fits", ".fts")),
    ".tif": ("savetif", (".tif", ".tiff")), ".tiff": ("savetif", (".tif", ".tiff")),
    ".png": ("savepng", (".png",)), ".jpg": ("savejpg", (".jpg", ".jpeg")), ".jpeg": ("savejpg", (".jpg", ".jpeg")),
}


def guardarImagen(siril, fichero, sobrescribir=False):
    """Guarda la imagen cargada (formato por la extensión). No sobrescribe salvo sobrescribir: true."""
    _hay_imagen(siril)
    p = _ruta(fichero)
    ext = p.suffix.lower()
    if ext == ".xisf":
        raise ValueError("Siril puede abrir XISF pero no guardarlo: usa .fit (32 bits en coma flotante, como el original).")
    if ext not in GUARDAR:
        raise ValueError(f"Extensión no admitida: {ext}. Usa {', '.join(sorted(GUARDAR))}.")
    cmd, posibles = GUARDAR[ext]
    base = p.with_suffix("")
    existentes = [str(base) + e for e in posibles if Path(str(base) + e).exists()]
    if existentes and not sobrescribir:
        raise FileExistsError(f"Ya existe {existentes[0]}. No lo sobrescribo (usa sobrescribir: true).")
    p.parent.mkdir(parents=True, exist_ok=True)
    antes = {e: os.path.getmtime(e) for e in existentes}
    try:
        previo = siril.get_image_filename()
    except Exception:
        previo = None
    siril.cmd(cmd, _arg_cmd(base))
    hechos = [str(base) + e for e in posibles if Path(str(base) + e).exists()
              and os.path.getmtime(str(base) + e) != antes.get(str(base) + e)]
    if not hechos:
        raise RuntimeError(f"Siril no ha escrito {base}{ext}.")
    GUARDADOS.update(_clave(h) for h in hechos)
    if previo:                                  # cometa: la trayectoria del núcleo (.json de apilarCometa) va con cada
        try:                                    # versión; sin ella la unión buscaba el núcleo a ciegas (Lemmon, 27-nov)
            js = Path(previo).with_suffix(".json")
            if js.is_file() and "trayectoria" in js.read_text(encoding="utf-8"):
                for h_ in hechos:
                    if Path(h_).suffix.lower() in (".fit", ".fits", ".fts") and Path(h_).with_suffix(".json") != js:
                        shutil.copyfile(js, Path(h_).with_suffix(".json"))
        except OSError:
            pass
    origen = master_de(previo) if previo else None
    if origen:
        DERIVADAS.update({_clave(h): origen for h in hechos})
    if previo and Path(previo).stem.lower() != Path(hechos[0]).stem.lower():
        try:                                    # procedencia: la versión guardada sale de la que estaba cargada
            import multicapa
            multicapa._anotar_origen(hechos[0], [previo])
        except Exception:
            pass
    _pila_sigue(siril)                          # guardar cambia el nombre de la imagen, pero es la misma
    _avisar_pasos("_al_guardar", hechos[0])
    return {"fichero": hechos[0], "bytes": os.path.getsize(hechos[0])}


# --- Herramientas: cambian la imagen (con deshacer) --------------------------------------------------------

# Pila de lo que aplican las herramientas con set_image_pixeldata (aplicarCandidato, starless...): Siril sí lo deshace
# (undo_save_state), pero get_image_history() no lo registra. Sin esto, deshacer respondía {"historial": []} aunque
# hubiera quitado el gradiente, y el modelo guardaba la imagen sin corregir (14 nov 2026, M31 con qwen38-32k).
# Se pierde si el puente recarga las herramientas; entonces deshacer dice «desconocido» pero sigue sabiendo si cambió.
PILA = {"fichero": None, "hechos": [], "deshechos": []}
ESPERA_DESHACER_S = 5.0


def _pila_de(siril):
    f = siril.get_image_filename()
    if PILA["fichero"] != f:                 # otra imagen cargada: lo apilado era de la anterior
        PILA.update(fichero=f, hechos=[], deshechos=[])
    return PILA


def _pila_sigue(siril):
    """Tras guardar con save/savetif el nombre de la imagen cambia, pero sigue siendo la misma: conserva la pila."""
    try:
        PILA["fichero"] = siril.get_image_filename()
    except Exception:
        pass


def _apilar(siril, nota):
    """Lo llama pasos._poner tras cambiar los píxeles con un estado de deshacer."""
    try:
        p = _pila_de(siril)
        p["hechos"] = (p["hechos"] + [nota])[-30:]
        p["deshechos"] = []
    except Exception:
        pass


def _huella_imagen(siril):
    """Huella de los píxeles: muestra regular (sha1) más la suma total, para saber si deshacer/rehacer cambió algo."""
    import hashlib
    a = siril.get_image_pixeldata()
    v = np.ascontiguousarray(a.reshape(-1)[:: max(1, a.size // 400000)])
    return hashlib.sha1(v.tobytes()).hexdigest() + f"_{float(np.sum(a, dtype=np.float64))!r}_{a.shape}"


def _deshacer_rehacer(siril, rehacer):
    _hay_imagen(siril)
    p = _pila_de(siril)
    hist0 = list(siril.get_image_history() or [])
    antes = _huella_imagen(siril)
    siril.redo() if rehacer else siril.undo()
    # undo()/redo() vuelven antes de que Siril cambie los píxeles (lo hace después, en su hilo): se espera al cambio.
    t0, cambio = time.time(), False
    while not cambio and time.time() - t0 < ESPERA_DESHACER_S:
        time.sleep(0.25)
        cambio = _huella_imagen(siril) != antes
    hist1 = list(siril.get_image_history() or [])
    r = {"cambio": cambio}
    if not cambio:
        r["paso"] = None
        r["aviso"] = (f"No había nada que {'rehacer' if rehacer else 'deshacer'}: la imagen NO ha cambiado.")
    else:
        origen, destino = (p["deshechos"], p["hechos"]) if rehacer else (p["hechos"], p["deshechos"])
        if not rehacer and len(hist1) < len(hist0):
            paso = hist0[-1]                 # comando de Siril (sí está en su historial)
        elif rehacer and len(hist1) > len(hist0):
            paso = hist1[-1]
        elif origen:
            paso = origen.pop()
            destino.append(paso)
        else:
            paso = "desconocido"
        r["paso"] = paso
        r["aviso"] = (f"Rehecho «{paso}»: la imagen vuelve a tenerlo aplicado." if rehacer else
                      f"Deshecho «{paso}»: la imagen ha vuelto al estado de ANTES de ese paso. Si quieres guardar el "
                      "resultado con el paso aplicado, usa rehacer antes de guardar.")
    r["aplicados_por_herramientas"] = p["hechos"][-5:]
    r["historial"] = hist1[-5:]
    return r


def deshacer(siril):
    """Deshace la última operación y dice si la imagen cambió de verdad y qué se deshizo."""
    return _deshacer_rehacer(siril, False)


def rehacer(siril):
    """Rehace la última operación deshecha y dice si la imagen cambió de verdad."""
    return _deshacer_rehacer(siril, True)


# Comandos de Siril de procesado de la imagen cargada. Nada que cargue, guarde, cambie de carpeta,
# ejecute scripts o toque preferencias (load, save*, cd, pyscript, script, set*, requires, exit...).
COMANDOS = {
    # estirados y curvas
    "asinh", "autostretch", "ght", "invght", "modasinh", "invmodasinh", "linstretch", "mtf", "invmtf", "autoghs",
    "clahe", "satu", "neg", "offset",
    # fondo, color y calibración
    "subsky", "rmgreen", "ccm", "pcc", "spcc", "platesolve", "linear_match", "fixbanding",
    # ruido, nitidez, deconvolución, estrellas
    "denoise", "fmedian", "gauss", "epf", "unsharp", "wiener", "rl", "sb", "starnet", "synthstar", "unclipstars",
    "findstar",
    # geometría
    "crop", "binxy", "resample", "rotate", "rotatepi", "mirrorx", "mirrory",
    # medidas (solo escriben en el registro)
    "stat", "bgnoise", "bg",
}
_ARG_OK = re.compile(r"^[A-Za-z0-9_.,:=+\-]+$")


def comandoSiril(siril, comando, args=None):
    """Ejecuta un comando de procesado de Siril de la lista blanca sobre la imagen cargada (con deshacer)."""
    c = str(comando).strip().lower()
    if c not in COMANDOS:
        raise ValueError(f"Comando no permitido: {comando}. Permitidos: {', '.join(sorted(COMANDOS))}.")
    _hay_imagen(siril)
    args = [str(a) for a in (args or [])]
    for a in args:
        if not _ARG_OK.match(a):
            raise ValueError(f"Argumento no permitido: {a!r} (solo letras, números y _ . , : = + -).")
    t0 = time.perf_counter()
    try:
        siril.cmd(c, *args)
    except Exception as e:
        ayuda = {"crop": "sintaxis: crop x y ancho alto (cuatro números posicionales, en píxeles, esquina superior izquierda; "
                         "sin -x= ni -w=). Para quitar cuñas sin datos usa recortarBordes; con varios masters, alinearMasters "
                         "ya los deja recortados al mismo marco."}.get(c)
        raise RuntimeError(f"{e}" + (f" — {ayuda}" if ayuda else "")) from None
    return {"comando": " ".join([c, *args]), "ms": _r((time.perf_counter() - t0) * 1000, 0),
            "imagen": _info(siril)}


# --- Lista blanca ------------------------------------------------------------------------------------------

LISTA = {
    "ping": ping,
    "imagen": imagen,
    "estadisticas": estadisticas,
    "previa": previa,
    "verPrevia": verPrevia,
    "analizarMaster": analizarMaster,
    "estrellas": estrellas,
    "medirRendimiento": medirRendimiento,
    "registro": registro,
    "abrirImagen": abrirImagen,
    "guardarImagen": guardarImagen,
    "deshacer": deshacer,
    "rehacer": rehacer,
    "comandoSiril": comandoSiril,
}

# Herramientas compuestas por paso de la guía (pasos.py).
from pasos import LISTA_PASOS  # noqa: E402
LISTA.update(LISTA_PASOS)

# Consultas a internet (web.py): se niegan si la casilla «Internet» del chat está desmarcada.
from web import LISTA_WEB  # noqa: E402
LISTA.update(LISTA_WEB)

# Preprocesado y apilado (apilado.py).
from apilado import LISTA_APILADO  # noqa: E402
LISTA.update(LISTA_APILADO)

# Varios masters: alinear, separar el dual band y combinar con el RGB (multicapa.py).
from multicapa import LISTA_MULTICAPA  # noqa: E402
LISTA.update(LISTA_MULTICAPA)

# Núcleo de galaxias (nucleo.py): comprimir el bulbo tras estirar, antes de saturar.
from nucleo import LISTA_NUCLEO  # noqa: E402
LISTA.update(LISTA_NUCLEO)

# Cometas (cometas.py): apilado en las estrellas y en el núcleo, unión, color y Larson-Sekanina (análisis).
from cometas import LISTA_COMETAS  # noqa: E402
LISTA.update(LISTA_COMETAS)


# Rutas de entrada mal escritas (.fit/.fits, mayúsculas): se resuelven en todas las herramientas antes de llamar a
# Siril (resolver_rutas). Va aquí, envolviendo la lista, para que la recarga en caliente del puente lo recoja sin
# reiniciarlo; functools.wraps conserva la firma que lee _filtrar_args.
def _con_rutas(nombre, fn):
    import functools

    @functools.wraps(fn)
    def envuelta(siril, **args):
        args, corregidas = resolver_rutas(nombre, args)
        r = fn(siril, **args)
        if corregidas and isinstance(r, dict):
            r["rutas_corregidas"] = corregidas + ["usa estos nombres tal cual a partir de ahora"]
        return r
    return envuelta


LISTA = {k: _con_rutas(k, f) for k, f in LISTA.items()}
