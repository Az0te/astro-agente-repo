# SetiAstroPilot — herramientas de la lista blanca para Seti Astro Suite Pro (SASpro).
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# Cada herramienta es una función f(ctx, **args) que devuelve algo serializable a JSON. ctx es el ScriptContext de
# SASpro (setiastro/saspro/ops/scripts.py). El puente (sas/puente/puente.py) solo ejecuta las que están en LISTA y
# siempre desde el hilo de la interfaz de SASpro, una detrás de otra.
#
# Convenciones (las mismas que en Siril y PixInsight):
# - Valores de píxel 0–1. En SASpro la imagen de un documento ya es float32 0–1, forma (alto, ancho) o (alto, ancho, 3).
# - Coordenadas como en pantalla: (0, 0) arriba a la izquierda; rect = [x0, y0, x1, y1], x1 e y1 excluidos.
# - SASpro tiene varias vistas abiertas (como PixInsight): casi todas las herramientas llevan 'vista' (nombre, título
#   de la ventana o uid). Sin 'vista' se usa la vista activa.
# - Todo lo que cambia una vista lo hace con deshacer de SASpro (doc.apply_edit / ctx.run_command).

import json
import os
import re
import sys
import time
from pathlib import Path

import numpy as np

import halo as _halo
import cielo as _cielo
import rc as _rc
import syqon as _syqon
import hiperbolico as _hip
import ghs as _ghs
import orton as _orton
import polvo as _polvo
import debil as _debil
import medidas as M
import plancha as _plancha
from medidas import _r

VERSION = "0.1.0"
DATOS = Path(os.environ.get("SETIASTROPILOT_DATOS") or Path.home() / ".setiastropilot")   # otra en las pruebas
PREVIAS = DATOS / "previas"
TRABAJO = DATOS / "trabajo"
CONFIG = DATOS / "config.json"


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

def _config():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _base(doc):
    """Documento base (nunca el envoltorio de una previsualización ROI)."""
    for attr in ("_base", "_parent_doc"):
        d = getattr(doc, attr, None)
        if d is not None:
            doc = d
    return doc


def _activo(ctx):
    """Documento activo. En SASpro 1.24.2 ctx.base_document() falla (llama a active_document con un
    argumento que no acepta), así que cada intento va por separado y, si no hay ventana activa, se usa
    la única vista abierta."""
    for f in ("base_document", "active_document"):
        try:
            d = getattr(ctx, f)()
        except Exception:
            d = None
        if d is not None:
            return d
    docs = _docs(ctx)
    return docs[0] if len(docs) == 1 else None


def _doc(ctx, vista=None):
    if vista:
        d = ctx.get_document(str(vista))
        if d is None:
            d = ctx.get_document_by_view_name(str(vista))
        if d is None:
            nombres = ", ".join(_nombre(x) for x in _docs(ctx)) or "ninguna"
            # IC 434 (29 nov 2026): tres vistas «desaparecidas» sin que ninguna herramienta las cerrara. Para saber si
            # siguen en SASpro sin imagen cargada o con otro nombre, se listan también las ventanas y los documentos sin
            # imagen.
            extra = []
            try:
                dm = getattr(ctx.app, "doc_manager", None)
                sin = [_nombre(x) for x in (dm.all_documents() if dm is not None and hasattr(dm, "all_documents") else [])
                       if getattr(x, "image", None) is None]
                if sin:
                    extra.append(f"documentos sin imagen: {', '.join(sin)}")
                ventanas = [str(v.get("name") or v.get("uid")) for v in ctx.list_views()]
                if ventanas:
                    extra.append(f"ventanas: {', '.join(ventanas)}")
            except Exception:
                pass
            raise RuntimeError(f"No hay ninguna vista '{vista}'. Abiertas: {nombres}."
                               + (f" ({'; '.join(extra)})" if extra else ""))
    else:
        d = _activo(ctx)
        if d is None:
            if _docs(ctx):
                raise RuntimeError("Hay varias vistas abiertas y ninguna activa: indica 'vista'.")
            raise RuntimeError("No hay ninguna imagen abierta en SASpro. Usa abrirImagen.")
    d = _base(d)
    if getattr(d, "image", None) is None:
        raise RuntimeError(f"La vista '{_nombre(d)}' no tiene imagen.")
    return d


def _vista_obligatoria(ctx, vista, nombre):
    """Con varias vistas abiertas, guardar o exportar exige 'vista'. M31 con Qwen4 (17 dic 2026): guardarImagen sin vista
    guardó la capa de ESTRELLAS (la activa) como v7_fondo, v8_nucleo, v9_contraste y v10_saturada; luego abrió esas
    versiones para seguir y estiró la capa de estrellas."""
    if vista:
        return
    abiertas = _docs(ctx)
    if len(abiertas) > 1:
        raise RuntimeError(f"{nombre}: hay {len(abiertas)} vistas abiertas ({', '.join(_nombre(x) for x in abiertas)}): "
                           "indica 'vista' con la que quieres guardar (la activa puede ser otra, p. ej. la de estrellas).")


def _docs(ctx):
    dm = getattr(ctx.app, "doc_manager", None)
    if dm is not None and hasattr(dm, "all_documents"):
        return [d for d in dm.all_documents() if getattr(d, "image", None) is not None]
    vistos, r = set(), []
    for v in ctx.list_views():
        d = ctx.get_document(v.get("uid") or v.get("name"))
        if d is not None and id(d) not in vistos:
            vistos.add(id(d))
            r.append(d)
    return r


def _nombre(doc):
    try:
        return str(doc.display_name())
    except Exception:
        return str(getattr(doc, "metadata", {}).get("display_name", "") or "sin nombre")


def _meta(doc):
    return getattr(doc, "metadata", None) or {}


def _p(img):
    """Imagen de SASpro -> float32 (canales, alto, ancho)."""
    a = np.asarray(img, dtype=np.float32)
    if a.ndim == 2:
        return a[np.newaxis, :, :]
    if a.ndim == 3 and a.shape[2] in (1, 3, 4):
        return np.moveaxis(a[:, :, :3] if a.shape[2] == 4 else a, -1, 0)
    raise ValueError(f"Forma de imagen no esperada: {a.shape}")


def _a_sas(p, como):
    """(canales, alto, ancho) -> forma de SASpro como la del array 'como'."""
    p = np.asarray(p, dtype=np.float32)
    if np.ndim(como) == 2:
        return np.ascontiguousarray(p[0])
    return np.ascontiguousarray(np.moveaxis(p, 0, -1))


def _info(doc):
    img = doc.image
    h, w = img.shape[:2]
    c = 1 if img.ndim == 2 else img.shape[2]
    m = _meta(doc)
    return {"vista": _nombre(doc), "uid": getattr(doc, "uid", None), "ancho": int(w), "alto": int(h),
            "canales": int(c), "fichero": m.get("file_path") or None, "bit_depth": m.get("bit_depth"),
            "deshacer": _n_deshacer(doc), "ultimo_paso": _ultimo_paso(doc)}


def _n_deshacer(doc):
    try:
        return len(doc._undo)
    except Exception:
        return None


def _ultimo_paso(doc):
    try:
        return doc.last_undo_name()
    except Exception:
        return None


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


def _ruta(ruta, campo="fichero"):
    if not ruta or not isinstance(ruta, str):
        raise ValueError(f"Falta {campo} (ruta absoluta).")
    p = Path(os.path.expanduser(ruta))
    if not p.is_absolute():
        raise ValueError(f"{campo} debe ser una ruta absoluta: {ruta}")
    return p


def _nombres_canales(p):
    return M.CANALES if p.shape[0] == 3 else ("K",)


def _cabecera(doc):
    """Palabras clave útiles de la cabecera FITS/XISF original (si la hay)."""
    m = _meta(doc)
    h = m.get("original_header") or m.get("fits_header")
    if h is None:
        return {}
    r = {}
    for k in ("OBJECT", "FILTER", "INSTRUME", "TELESCOP", "BAYERPAT", "EXPTIME", "EXPOSURE", "LIVETIME", "STACKCNT",
              "NCOMBINE", "FOCALLEN", "XPIXSZ", "PIXSIZE", "XBINNING", "GAIN", "OFFSET", "CCD-TEMP", "DATE-OBS",
              "RA", "DEC", "OBJCTRA", "OBJCTDEC", "CRVAL1", "CRVAL2", "CDELT1", "PLTSOLVD"):
        try:
            v = h.get(k) if hasattr(h, "get") else None
        except Exception:
            v = None
        if v not in (None, ""):
            r[k] = _r(v, 6) if isinstance(v, float) else v if isinstance(v, (int, bool)) else str(v)
    return r


def _escala(cab):
    try:
        f, px = float(cab.get("FOCALLEN") or 0), float(cab.get("XPIXSZ") or cab.get("PIXSIZE") or 0)
        b = int(cab.get("XBINNING") or 1)
        if f > 0 and px > 0:
            return 206.265 * px * max(1, b) / f
    except (TypeError, ValueError):
        pass
    # Sin FOCALLEN, de la WCS como _wcs_de_cabecera (CD, PC × CDELT o CDELT): tras el plate solve de SASpro 2.1.3
    # CDELT vale 1 y la escala está en PC (antes salían 3600 "/px).
    h = _cab_dict(cab)
    if h is None:
        return None
    esc = _escala_wcs(h)[0]
    return esc if esc and esc > 0 else None


def _escala_texto(v):
    """Escala dada por el modelo -> ("/px float o None, aviso o None). Acepta número o texto ("1.52", "1,52 \"/px",
    "/px 0.0062"). 30 nov 2026 (SASpro con LFM2.5): llegó "/px 0.0062" (ValueError de float) y luego 0.0062, que son
    grados por píxel o nada. Un número < 0,1 que por 3600 da una escala razonable se toma por °/px y se convierte."""
    if v is None or v == "" or isinstance(v, bool):
        return None, None
    if isinstance(v, (int, float)):
        x, txt = float(v), ""
    else:
        txt = str(v).strip().lower()
        m = re.search(r"\d+(?:[.,]\d+)?(?:e-?\d+)?|[.,]\d+", txt)
        if not m:
            raise ValueError(f"escala {v!r}: no hay ningún número. Pasa la escala en segundos de arco por píxel, p. ej. 1.52.")
        x = float(m.group(0).replace(",", "."))
    aviso = None
    if x > 0 and ("°" in txt or "deg" in txt or "grad" in txt or (x < 0.1 and 0.1 <= x * 3600 <= 30)):
        aviso = f"escala {v!r} parece grados por píxel: se usa {x * 3600:.3f} \"/px (× 3600)."
        x *= 3600
    elif x > 0 and (("'" in txt and '"' not in txt) or "arcmin" in txt) and 0.1 <= x * 60 <= 30:
        aviso = f"escala {v!r} parece minutos de arco por píxel: se usa {x * 60:.3f} \"/px (× 60)."
        x *= 60
    return x, aviso


def _astap_instalado():
    import shutil
    rutas = [shutil.which("astap"), shutil.which("astap_cli")]
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", ""), r"C:\astap"):
        if base:
            rutas += [os.path.join(base, "astap", "astap.exe"), os.path.join(base, "astap.exe"),
                      os.path.join(base, "astap", "astap_cli.exe")]
    if sys.platform != "win32":          # Linux: el .deb de ASTAP deja /opt/astap/astap (y astap_cli si se instala)
        rutas += programas_instalados(("astap/astap", "astap/astap_cli", "astap", "astap_cli"))
    return next((r for r in rutas if r and os.path.isfile(r)), None)


def _cab_dict(h):
    """Cabecera (Header de astropy, dict o texto de tarjetas FITS) -> objeto con .get, o None."""
    if h is None:
        return None
    if hasattr(h, "get"):
        return h
    if isinstance(h, (str, bytes)):
        txt = h.decode("latin-1", "replace") if isinstance(h, bytes) else h
        tarjetas = txt.splitlines() if "\n" in txt else [txt[i:i + 80] for i in range(0, len(txt), 80)]
        d = {}
        for t in tarjetas:
            mm = re.match(r"^([A-Z0-9_\-]{1,8})\s*=\s*('(?:[^']|'')*'|[^/]*)", t)
            if mm:
                v = mm.group(2).strip()
                d[mm.group(1)] = v[1:-1].replace("''", "'").strip() if v.startswith("'") else v
        return d or None
    return None


def _num(h, k):
    try:
        v = float(h.get(k))
        return v if np.isfinite(v) else None
    except (TypeError, ValueError, AttributeError):
        return None


# Marcas que deja un plate solve (SASpro: SOLVRMS/SOLVP95/SOLVNSTR y SIP; PixInsight/ASTAP: PLTSOLVD, A_ORDER).
_MARCAS_SOLVE = ("PLTSOLVD", "SOLVRMS", "SOLVNSTR", "SOLVP95", "A_ORDER", "B_ORDER", "AP_ORDER")


def _escala_wcs(h):
    """Escala de la WCS de una cabecera ("/px): de CD, de PC × CDELT (CDELT = 1 si falta) o de CDELT1 × CDELT2.
    Devuelve (escala o None, matriz 2×2 aplanada o None, "CD" | "PC" | "CDELT" | None)."""
    cd = [_num(h, k) for k in ("CD1_1", "CD1_2", "CD2_1", "CD2_2")]
    pc = [_num(h, k) for k in ("PC1_1", "PC1_2", "PC2_1", "PC2_2")]
    c1, c2 = _num(h, "CDELT1"), _num(h, "CDELT2")
    if any(v is not None for v in cd):
        matriz, tipo = [v or 0.0 for v in cd], "CD"
    elif any(v is not None for v in pc):
        p = [v or 0.0 for v in pc]
        a, b = (c1 if c1 is not None else 1.0), (c2 if c2 is not None else 1.0)
        matriz, tipo = [p[0] * a, p[1] * a, p[2] * b, p[3] * b], "PC"
    elif c1 is not None and c2 is not None:
        return 3600.0 * float(np.sqrt(abs(c1 * c2))), None, "CDELT"
    elif c1:
        return 3600.0 * abs(c1), None, "CDELT"
    else:
        return None, None, None
    return 3600.0 * float(np.sqrt(abs(matriz[0] * matriz[3] - matriz[1] * matriz[2]))), matriz, tipo


def _wcs_de_cabecera(h, ancho=None, alto=None):
    """Mira UNA cabecera. Devuelve (resuelta, motivo). Resuelta = CTYPE/CRVAL, CRPIX dentro de la imagen (con margen),
    escala razonable (CD, o PC × CDELT, o CDELT) y, además, matriz CD/PC o una marca de plate solve. La semilla de la
    captura (NINA/WBPP: CTYPE + CRVAL + CDELT, sin CRPIX ni rotación) NO es astrometría: en IC 1396 (2 dic 2026)
    apuntaba con el campo girado 90° y NBExtract no encontró estrellas."""
    if h is None:
        return False, "sin cabecera"
    if not str(h.get("CTYPE1") or "").strip() or _num(h, "CRVAL1") is None or _num(h, "CRVAL2") is None:
        return False, "sin CTYPE/CRVAL"
    cx, cy = _num(h, "CRPIX1"), _num(h, "CRPIX2")
    if cx is None or cy is None:
        return False, "semilla de captura (CRVAL/CDELT sin CRPIX): sin resolver"
    esc, matriz, tipo = _escala_wcs(h)
    if esc is None:
        return False, "sin escala (ni CD, ni PC, ni CDELT)"
    if not 0.01 <= esc <= 200:
        return False, f"escala incoherente ({esc:.4g} \"/px)"
    if ancho and alto and not (-ancho <= cx <= 2 * ancho and -alto <= cy <= 2 * alto):
        return False, f"CRPIX ({cx:.0f}, {cy:.0f}) fuera de la imagen {ancho}×{alto}"
    marca = None
    for k in _MARCAS_SOLVE:
        v = h.get(k)
        if v not in (None, "", False) and str(v).strip().upper() not in ("F", "FALSE", "0"):
            marca = k
            break
    if matriz is None and marca is None:
        return False, "CRPIX y CDELT sin matriz CD/PC ni marca de plate solve: parece semilla, sin resolver"
    return True, f"resuelta ({tipo}"\
                 f"{', ' + marca if marca else ''}, {esc:.3f} \"/px)"


def _estado_wcs(doc):
    """(resuelta, motivo) de la astrometría de una vista. Mira la cabecera actual (original_header, que SASpro rehace
    tras resolver), la WCS sola (wcs_header) y la del fichero (fits_header). meta['wcs'] no cuenta: SASpro la crea al
    abrir aunque sólo haya semilla."""
    m = _meta(doc)
    try:
        alto, ancho = doc.image.shape[:2]
    except Exception:
        ancho = alto = None
    motivo = "sin cabecera"
    for k in ("original_header", "wcs_header", "fits_header"):
        h = _cab_dict(m.get(k))
        if h is None:
            continue
        ok, mot = _wcs_de_cabecera(h, ancho, alto)
        if ok:
            return True, mot
        if motivo == "sin cabecera" or "CTYPE" in motivo:
            motivo = mot
    return False, motivo


def _tiene_wcs(doc):
    """True sólo con astrometría resuelta de verdad (ver _estado_wcs), no con la semilla de la captura."""
    return _estado_wcs(doc)[0]


def _tiene_coordenadas(doc):
    """Hay centro aproximado (CRVAL, aunque sea la semilla de la captura): basta para saber hacia dónde apunta."""
    m = _meta(doc)
    for k in ("original_header", "wcs_header", "fits_header"):
        h = _cab_dict(m.get(k))
        if h is not None and _num(h, "CRVAL1") is not None and _num(h, "CRVAL2") is not None:
            return True
    return False


def _jpg(p, ruta, calidad=90, lado=None):
    """(canales, alto, ancho) 0–1 -> JPG. PIL (va con SASpro) o, si no está, QImage.
    Con lado, el lado largo queda exactamente en 'lado' px si la imagen es mayor (remuestreo de calidad)."""
    a = (np.clip(p, 0, 1) * 255 + 0.5).astype(np.uint8)
    a = np.ascontiguousarray(a[0] if a.shape[0] == 1 else np.moveaxis(a, 0, -1))
    h, w = a.shape[:2]
    nuevo = None
    if lado and max(h, w) > int(lado):
        f = int(lado) / max(h, w)
        nuevo = (max(1, round(w * f)), max(1, round(h * f)))
    try:
        from PIL import Image
        im = Image.fromarray(a)
        if nuevo:
            im = im.resize(nuevo, Image.LANCZOS)
        im.save(ruta, "JPEG", quality=calidad)
    except ImportError:
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QImage
        fmt = QImage.Format.Format_Grayscale8 if a.ndim == 2 else QImage.Format.Format_RGB888
        qi = QImage(a.data, w, h, a.strides[0], fmt)
        if nuevo:
            qi = qi.scaled(nuevo[0], nuevo[1], Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        qi.save(str(ruta), "JPG", calidad)
    return str(ruta)


def _reducir(p, lado):
    """Promedia bloques enteros sin bajar de 'lado' en el lado largo (el ajuste fino lo hace _jpg)."""
    paso = max(1, int(max(p.shape[1], p.shape[2]) // max(64, int(lado))))
    if paso == 1:
        return p
    h, w = p.shape[1] // paso * paso, p.shape[2] // paso * paso
    return p[:, :h, :w].reshape(p.shape[0], h // paso, paso, w // paso, paso).mean(axis=(2, 4))


def _seguro(nombre):
    return re.sub(r"[^\w\-.]+", "_", nombre).strip("_") or "imagen"


# --- Herramientas: lectura ---------------------------------------------------------------------------------

def _version_sas():
    """Versión de SASpro. El instalador de Windows deja los metadatos del paquete Python atrasados (1.23.2 en una
    1.24.2.post2), así que primero se mira el registro de desinstalación y luego el paquete."""
    try:
        from setiastro.saspro import __version__ as v
        return str(v)
    except Exception:
        pass
    if sys.platform == "win32":
        try:
            import winreg
            for raiz in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                for ruta in (r"Software\Microsoft\Windows\CurrentVersion\Uninstall",
                             r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"):
                    try:
                        k = winreg.OpenKey(raiz, ruta)
                    except OSError:
                        continue
                    for i in range(winreg.QueryInfoKey(k)[0]):
                        try:
                            sk = winreg.OpenKey(k, winreg.EnumKey(k, i))
                            nombre = str(winreg.QueryValueEx(sk, "DisplayName")[0])
                            if "setiastro" in nombre.lower().replace(" ", ""):
                                return str(winreg.QueryValueEx(sk, "DisplayVersion")[0])
                        except OSError:
                            continue
        except Exception:
            pass
    try:
        from importlib.metadata import version
        return version("setiastrosuitepro")
    except Exception:
        return None


def _sas_al_menos(*minimo):
    """True si SASpro es al menos la versión 'minimo' (p. ej. 1, 24, 5). En 1.24.5 llegaron los arreglos que pidió
    Rafael (16 nov 2026): save_document, close_document, stat_stretch y WaveScale sin ventana, ra_deg y halo_b_gon.
    Si no se sabe la versión, False (se usan los caminos de siempre)."""
    v = _version_sas()
    if not v:
        return False
    nums = [int(x) for x in re.findall(r"\d+", str(v))[:3]]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums) >= tuple(minimo)


def ping(ctx):
    """Comprueba que el puente y SASpro responden."""
    v_sas = _version_sas()
    d = _activo(ctx)
    act = _nombre(_base(d)) if d is not None else None
    e = _rc.estado()
    rc = {"version": e.get("version"), "productos": sorted(k for k, v in e["productos"].items() if v["valida"])} \
        if e.get("disponible") else None
    s = _syqon.estado()
    sq = {"version": s.get("version"), "gratis": [m for m in _syqon.GRATIS if m in s["modelos"]]} if s.get("disponible") else None
    return {"herramientas": VERSION, "saspro": v_sas, "vistas_abiertas": len(_docs(ctx)), "vista_activa": act,
            "rc_astro": rc, "syqon": sq, "syqon_saspro": _syqon_sas_instalado()}


def vistas(ctx):
    """Vistas abiertas en SASpro: nombre, uid, tamaño, canales, fichero, pasos de deshacer, si está activa."""
    d = _activo(ctx)
    activa = _base(d) if d is not None else None
    r = []
    for d in _docs(ctx):
        i = _info(d)
        i["activa"] = d is activa
        r.append(i)
    return r


def imagen(ctx, vista=None):
    """Datos de una vista: tamaño, canales, fichero, cabecera útil, astrometría y últimos pasos."""
    d = _doc(ctx, vista)
    i = _info(d)
    i["cabecera"] = _cabecera(d)
    i["astrometria"] = _tiene_wcs(d)
    try:
        i["historial"] = [x[2] for x in d._undo][-10:]
    except Exception:
        pass
    return i


def estadisticas(ctx, vista=None, rect=None, bordes=None):
    """Mediana, MAD, media, mín. y máx. por canal (0–1). Con bordes, franjas de borde frente al centro."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    _, h, w = p.shape
    x0, y0, x1, y1 = _rect(rect, w, h)
    sub = p[:, y0:y1, x0:x1]
    r = {"vista": _nombre(d), "rect": [x0, y0, x1, y1],
         "canales": {n: M.est(sub[i]) for i, n in enumerate(_nombres_canales(p))}}
    if bordes:
        b = int(bordes)
        if b < 2 or 2 * b >= min(x1 - x0, y1 - y0):
            raise ValueError("bordes debe ser > 1 y menor que la mitad del lado menor.")
        zonas = {
            "izquierda": sub[:, :, :b], "derecha": sub[:, :, -b:], "arriba": sub[:, :b, :], "abajo": sub[:, -b:, :],
            "centro": sub[:, (y1 - y0) // 2 - b // 2:(y1 - y0) // 2 + b // 2 + 1,
                             (x1 - x0) // 2 - b // 2:(x1 - x0) // 2 + b // 2 + 1],
        }
        med = {z: [float(np.median(v[i])) for i in range(v.shape[0])] for z, v in zonas.items()}
        r["bordes"] = {z: [_r(m) for m in med[z]] for z in zonas}
        r["caida_vs_centro"] = {z: [_r(m - c) for m, c in zip(med[z], med["centro"])]
                                for z in ("izquierda", "derecha", "arriba", "abajo")}
    return r


def verPrevia(ctx, ficheros=None):
    """Devuelve previas que ya existen (las sueltas de una comparación) para mirarlas en detalle."""
    return _plancha.ver(ficheros)


def previa(ctx, vista=None, lado=1600, rect=None, enlazado=None, fichero=None, candidato=None, estirar=None):
    """JPG para ver la imagen sin tocarla: autoestirado (STF) si es lineal, tal cual si ya está estirada.
    enlazado: por defecto por canal si es lineal (un master sin calibrar sale con dominante con el estirado enlazado).
    Con candidato=<id>, la previa del candidato de la última comparación en vez de la vista."""
    if fichero and Path(str(fichero)).suffix.lower() not in (".jpg", ".jpeg"):
        # IC 405 con Qwen (RDNA, 21 nov 2026): previa(fichero=<capa SII .fit>) para «ver» esa capa escribió el JPG encima
        # del .fit (92 MB → 37 KB) y la capa se perdió; luego abrirImagen falló una y otra vez. fichero es la SALIDA.
        raise ValueError(f"fichero es el JPG de SALIDA de la previa (.jpg), no la imagen que quieres ver: '{Path(str(fichero)).name}' "
                         "no se toca. La previa es de una vista abierta (vista): para ver otro fichero, abrirImagen con él y luego "
                         "previa con esa vista, sin fichero.")
    if candidato:
        p = _p(_cargar_candidato(candidato)[0])
        base = f"candidato_{candidato}"
    else:
        d = _doc(ctx, vista)
        p = _p(d.image)
        base = _seguro(_nombre(d))
    _, h, w = p.shape
    x0, y0, x1, y1 = _rect(rect, w, h)
    q = p[:, y0:y1, x0:x1]
    q = _reducir(q, lado)
    lin = M.lineal(p[:, ::8, ::8]) and not (candidato and _ya_estirado(candidato))
    if estirar is not None:             # a mano: False = tal cual (p. ej. una capa de estrellas ya estirada)
        lin = bool(estirar)
    if enlazado is None:
        enlazado = not lin
    if lin:
        q = M.autoestirar(q, enlazado=bool(enlazado))
    PREVIAS.mkdir(parents=True, exist_ok=True)
    ruta = _ruta(fichero) if fichero else PREVIAS / (f"{base}_{x0}_{y0}.jpg" if rect else f"{base}.jpg")
    ruta.parent.mkdir(parents=True, exist_ok=True)   # carpeta nueva del modelo (M31, 17 dic 2026: FileNotFoundError)
    _jpg(q, ruta, lado=lado)
    hq, wq = int(q.shape[1]), int(q.shape[2])
    if max(hq, wq) > int(lado):
        f = int(lado) / max(hq, wq)
        hq, wq = max(1, round(hq * f)), max(1, round(wq * f))
    return {"fichero": str(ruta), "ancho": wq, "alto": hq, "lineal": bool(lin),
            "autoestirado": bool(lin), "enlazado": bool(enlazado), "escala": _r(wq / (x1 - x0), 3),
            "rect": [x0, y0, x1, y1] if rect else None}


def analizarMaster(ctx, vista=None):
    """Paso 1 lineal: cabecera, escala, estadísticas, saturados, si está lineal, fondo 3×3 y bordes sin datos."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    cab = _cabecera(d)
    escala = _escala(cab)
    canales = {}
    for i, n in enumerate(_nombres_canales(p)):
        e = M.est(p[i])
        e["saturados_pct"] = _r(100.0 * float((p[i] >= 0.999).mean()), 4)
        e["ceros_pct"] = _r(100.0 * float((p[i] <= 0).mean()), 4)
        canales[n] = e
    L = M.lum(p)
    med = float(np.median(L))
    bordes, bordes_max, cunas = M.zonas_vacias(L, med)
    h, w = L.shape
    rejilla = [[_r(np.median(L[f * h // 3:(f + 1) * h // 3, c * w // 3:(c + 1) * w // 3]))
                for c in range(3)] for f in range(3)]
    mad = float(np.median(np.abs(L - med)))
    return {
        "imagen": _info(d), "cabecera": cab,
        "escala_arcsec_px": _r(escala, 3),
        "campo_arcmin": [_r(escala * w / 60, 1), _r(escala * h / 60, 1)] if escala else None,
        "astrometria": _tiene_wcs(d),
        "lineal": all(c["mediana"] < 0.05 for c in canales.values()),
        "canales": canales,
        "fondo_rejilla_3x3": rejilla,
        "senal_pct": _r(100.0 * float((L > med + 5 * 1.4826 * mad).mean()), 2),
        "vacio_por_lado_px": bordes, "vacio_max_px": bordes_max, "cunas_pct": cunas,
        "estrellas_pct": _r(_pct_estrellas(d), 3),
    }


def _textos_registro(ctx):
    """Texto de los paneles de registro de SASpro: «System Log» y «Consola / Estado» (QDockWidget con un QPlainTextEdit,
    QTextEdit o QListWidget dentro). En 1.24.2 no hay atributo directo en la ventana: se buscan los paneles."""
    textos = {}
    for attr in ("console", "log_widget", "_console", "_log_widget", "log_view"):
        w = getattr(ctx.app, attr, None)
        f = getattr(w, "toPlainText", None) if w is not None else None
        if callable(f):
            try:
                textos[attr] = f()
            except Exception:
                pass
    try:
        from PyQt6.QtWidgets import QDockWidget, QListWidget, QPlainTextEdit, QTextEdit
        for dock in ctx.app.findChildren(QDockWidget):
            titulo = dock.windowTitle() or dock.objectName() or "panel"
            if not re.search(r"(?i)log|consola|console|registro", titulo):
                continue
            partes = []
            for w in dock.findChildren(QPlainTextEdit) + dock.findChildren(QTextEdit):
                try:
                    partes.append(w.toPlainText())
                except Exception:
                    pass
            for w in dock.findChildren(QListWidget):
                try:
                    partes.append("\n".join(w.item(i).text() for i in range(w.count())))
                except Exception:
                    pass
            if any(partes):
                textos[titulo] = "\n".join(p for p in partes if p)
    except Exception:
        pass
    return textos


def registro(ctx, n=40, solo_errores=False, filtro=None, panel=None):
    """Últimas líneas de los registros de SASpro (System Log y Consola / Estado). panel: parte del título."""
    textos = _textos_registro(ctx)
    if panel:
        textos = {k: v for k, v in textos.items() if str(panel).lower() in k.lower()}
    texto = "\n".join(textos.values())
    if not texto:
        return {"lineas": [], "aviso": "No he encontrado los paneles de registro de SASpro.", "paneles": list(textos)}
    ls = [l for l in texto.splitlines() if l.strip()]
    if solo_errores:
        ls = [l for l in ls if re.search(r"(?i)error|fail|warn|aviso|traceback|exception", l)]
    if filtro:
        ls = [l for l in ls if str(filtro).lower() in l.lower()]
    return {"paneles": list(textos), "lineas": ls[-max(1, min(500, int(n))):]}


# --- Herramientas: disco -----------------------------------------------------------------------------------

def no_existe(p, patron=None):
    """FileNotFoundError con los ficheros que sí hay y más se parecen. IC 405 con Qwen (20–21 nov 2026, en Siril): el
    modelo se inventaba nombres y repetía el mismo fallo hasta que la herramienta se bloqueaba."""
    import difflib
    p = Path(p)
    carpeta = p.parent if p.parent.is_dir() else None
    ext = {".fit", ".fits", ".fts", ".xisf", ".tif", ".tiff", ".png", ".jpg", ".jpeg"}
    hay = []
    if carpeta:
        try:
            hay = [f for f in carpeta.iterdir() if f.is_file() and f.suffix.lower() in ext]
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


def abrirImagen(ctx, fichero):
    """Abre un fichero (FITS, XISF, TIFF…) en una vista nueva de SASpro y la deja activa."""
    p = _ruta(fichero)
    if not p.exists():
        raise no_existe(p)
    dm = getattr(ctx.app, "doc_manager", None)
    if dm is None:
        raise RuntimeError("SASpro no expone doc_manager.")
    doc = dm.open_path(str(p))
    if doc is None:
        raise RuntimeError(f"SASpro no ha podido abrir {p}")
    try:                                # un master de otro trabajo: la alineación anterior deja de contar (4 dic 2026)
        import multicapa
        aviso_al = multicapa.olvidar_si_ajeno(str(p))
    except Exception:
        aviso_al = None
    try:
        ctx.activate_view(getattr(doc, "uid", None) or _nombre(doc))
    except Exception:
        pass
    r = _info(_base(doc))
    # Una imagen ya estirada (final, TIFF de 8/16 bits estirado) se ve tal cual: sin el autoestirado de pantalla.
    try:
        a = np.asarray(_base(doc).image, dtype=np.float32)
        lineal = float(np.median(a[::7, ::7])) < 0.02
        r["pantalla"] = _pantalla(ctx, doc, estirado=lineal)
    except Exception as e:
        r["pantalla"] = {"aviso": str(e)}
    if aviso_al:
        r["alineacion"] = aviso_al
    return r


_FORMATOS = {".fit": "fits", ".fits": "fits", ".fts": "fits", ".tif": "tif", ".tiff": "tif", ".png": "png",
             ".jpg": "jpg", ".jpeg": "jpg", ".xisf": "xisf"}


def _libre(p: Path) -> Path:
    if not p.exists():
        return p
    n = 2
    while True:
        q = p.with_name(f"{p.stem}_{n}{p.suffix}")
        if not q.exists():
            return q
        n += 1


_CLAVES_WCS = ("CTYPE1", "CTYPE2", "CRVAL1", "CRVAL2", "CRPIX1", "CRPIX2", "CD1_1", "CD1_2", "CD2_1", "CD2_2",
               "CDELT1", "CDELT2", "PC1_1", "PC1_2", "PC2_1", "PC2_2", "A_ORDER", "B_ORDER")


def cabecera(ctx, vista=None, todas=False):
    """Metadatos de una vista: claves de metadata, palabras clave de la cabecera (todas o las principales) y si tiene
    astrometría (y de dónde sale). Solo lectura."""
    d = _doc(ctx, vista)
    m = _meta(d)
    h = m.get("original_header") or m.get("fits_header")
    claves = []
    try:
        claves = list(h.keys()) if h is not None else []
    except Exception:
        pass
    r = {"vista": _nombre(d), "metadata": sorted(str(k) for k in m.keys()), "n_palabras": len(claves),
         "wcs_en_cabecera": [k for k in _CLAVES_WCS if k in claves],
         "wcs_en_metadata": [k for k in ("wcs", "wcs_header", "original_wcs", "sip_wcs") if m.get(k) is not None],
         "astrometria": _tiene_wcs(d), "astrometria_motivo": _estado_wcs(d)[1], "principales": _cabecera(d)}
    if todas and h is not None:
        r["cabecera"] = {k: _r(h.get(k), 6) if isinstance(h.get(k), float) else str(h.get(k)) for k in claves[:400]}
    return r


def _meta_cometa_junto(p, m, fp0=None):
    """Cometa: la trayectoria del núcleo (metadatos 'cometa' de apilarCometa) se guarda en <fichero>.json junto a cada
    FITS/XISF, para que la unión y Larson-Sekanina la tengan al reabrir (Lemmon, 27-nov: se perdía al guardar)."""
    try:
        if p.suffix.lower() not in (".fit", ".fits", ".fts", ".xisf"):
            return
        import json as _json
        tray = m.get("cometa") if isinstance(m.get("cometa"), dict) else None
        fp0 = fp0 or m.get("file_path")
        if tray is None and fp0:
            # 28-nov: vista abierta de un fichero con su .json al lado (sin metadatos 'cometa'): guardada con otro nombre
            # perdía la trayectoria y la unión buscaba el núcleo a ciegas
            fj = Path(fp0).with_suffix(".json")
            if fj.exists() and fj != p.with_suffix(".json"):
                tray = _json.loads(fj.read_text(encoding="utf-8"))
                tray = tray if isinstance(tray, dict) and tray.get("nucleo_ref") else None
        if tray:
            p.with_suffix(".json").write_text(_json.dumps(tray, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def guardarImagen(ctx, fichero, vista=None, sobrescribir=False, bits=None):
    """Guarda una vista (formato por la extensión: .fits, .xisf, .tif, .png, .jpg). No sobrescribe salvo
    sobrescribir: true. bits: '16-bit', '32-bit floating point'… (por defecto 32 bits flotante en FITS/XISF/TIFF)."""
    _vista_obligatoria(ctx, vista, "guardarImagen")
    d = _doc(ctx, vista)
    p = _ruta(fichero)
    fmt = _FORMATOS.get(p.suffix.lower())
    if not fmt:
        raise ValueError(f"Extensión no admitida: {p.suffix}. Usa una de {', '.join(sorted(_FORMATOS))}.")
    if p.exists() and not sobrescribir:
        raise FileExistsError(f"{p} ya existe. Usa otro nombre (v1, v2…) o sobrescribir: true.")
    p.parent.mkdir(parents=True, exist_ok=True)
    # 27-nov (Lemmon): bits "32" no es un nombre de SASpro y guardaba un FITS de 8 bits (78 MB en vez de 314)
    _b = str(bits).strip().lower().replace("-bit", "").replace(" floating point", "").replace("bits", "").strip() if bits is not None else None
    bits = {"32": "32-bit floating point", "32f": "32-bit floating point", "float": "32-bit floating point",
            "16": "16-bit", "8": "8-bit"}.get(_b, bits)
    if bits is None:
        bits = "8-bit" if fmt in ("jpg",) else "16-bit" if fmt == "png" else "32-bit floating point"
    m = _meta(d)
    fp0 = m.get("file_path")                       # antes de guardar: save_document la cambia al fichero nuevo
    img = d.image
    # SASpro 1.24.5: save_document guarda como «Guardar como» (cabecera actual y astrometría). Si no existe, el camino de
    # siempre (cabecera fusionada con wcs_header).
    if hasattr(ctx, "save_document"):
        try:
            ctx.save_document(str(p), doc=d, bit_depth=bits)
            if p.exists():
                _meta_cometa_junto(p, m, fp0)
                try:
                    import multicapa
                    multicapa._anotar_origen(str(p), [x for x in (m.get("file_path"), _nombre(d)) if x])
                except Exception:
                    pass
                return {"fichero": str(p), "formato": fmt, "bits": bits, "bytes": p.stat().st_size, "vista": _nombre(d),
                        "metodo": "save_document"}
        except TypeError:
            pass                                   # firma distinta: camino de siempre
    cab = _cabecera_para_guardar(m, np.shape(img)[:2])
    # En SASpro la cabecera está en metadata["fits_header"] (no en "original_header") y la astrometría en "wcs_header".
    # Antes se pasaba original_header (None) y el fichero salía con 7 palabras clave: sin OBJECT, exposición ni WCS
    # (M31, 13 nov 2026). image_meta no se pasa en XISF: con ella SASpro copia las palabras de la XISF original y
    # descarta la solución astrométrica; sin ella las escribe desde la cabecera, WCS incluido.
    ctx.save_image(img, str(p), original_format=fmt, bit_depth=bits, original_header=cab,
                   is_mono=(np.ndim(img) == 2), image_meta=None if fmt == "xisf" else m.get("xisf_meta"),
                   file_meta=m.get("file_meta"))
    if not p.exists():
        raise RuntimeError(f"SASpro no ha escrito {p}.")
    _meta_cometa_junto(p, m, fp0)
    try:                                # procedencia: el fichero nuevo sale de la vista (y de su fichero de origen)
        import multicapa
        multicapa._anotar_origen(str(p), [x for x in (m.get("file_path"), _nombre(d)) if x])
    except Exception:
        pass
    return {"fichero": str(p), "formato": fmt, "bits": bits, "bytes": p.stat().st_size, "vista": _nombre(d),
            "palabras_cabecera": len(cab) if cab is not None else 0,
            "astrometria_guardada": bool(cab is not None and "CTYPE1" in cab)}


def _sin_starless(h):
    """Copia de la cabecera sin la marca de SASpro 2.2.2 al quitar estrellas (STARLESS = T y la línea HISTORY «SASpro:
    stars removed (…)»), o None si no la lleva. Esa marca va por edición en la cabecera que se guarda; una vista que ya
    tiene las estrellas otra vez (recombinarEstrellas, el final) no debe decir que es starless: Continuum Subtract la
    pondría en el hueco de las starless."""
    if h is None:
        return None
    try:
        claves = list(h.keys())
    except Exception:
        return None
    try:
        hist = [str(x) for x in h["HISTORY"]] if "HISTORY" in claves else []
    except Exception:
        hist = []
    marca = [x for x in hist if "stars removed" in x.lower()]
    if "STARLESS" not in claves and not marca:
        return None
    try:
        n = h.copy()
    except Exception:
        n = dict(h)
    try:
        if "STARLESS" in n:
            del n["STARLESS"]
    except Exception:
        pass
    if marca and hasattr(n, "cards"):
        for x in marca:
            for i, c in enumerate(list(n.cards)):
                if c.keyword == "HISTORY" and str(c.value) == x:
                    del n[i]
                    break
    return n


def _meta_sin_starless(m):
    """Las claves de metadata que cambian para quitar la marca de starless (vacío si no la hay)."""
    out = {}
    for k in ("original_header", "fits_header"):
        n = _sin_starless(m.get(k))
        if n is not None:
            out[k] = n
    if out or m.get("stars_removed"):
        out["stars_removed"] = None
    return out


def _cabecera_para_guardar(m, forma=(0, 0)):
    """Cabecera FITS de la vista (fits_header u original_header) con la astrometría de wcs_header encima, sin tocar el
    original. None si no hay cabecera."""
    h = m.get("original_header") or m.get("fits_header")
    if h is None:
        return None
    try:
        h = h.copy()
    except Exception:
        return h
    w = m.get("wcs_header")
    if w is not None:
        try:
            for k in w.keys():
                if k in ("SIMPLE", "BITPIX", "NAXIS", "NAXIS1", "NAXIS2", "NAXIS3", "EXTEND", "COMMENT", "HISTORY", ""):
                    continue
                h[k] = w[k]
        except Exception:
            pass
    # PLTSOLVD (lo usa Siril para saber si hay astrometría) sólo con un WCS completo: CRPIX dentro de la imagen.
    # Los de WBPP traen RA/DEC sin CRPIX y no valen (14 nov 2026).
    try:
        cx = float(h.get("CRPIX1")) if h.get("CRPIX1") is not None else None
        cy = float(h.get("CRPIX2")) if h.get("CRPIX2") is not None else None
        ancho, alto = forma[1], forma[0]
        if cx is not None and cy is not None and 1 < cx < ancho and 1 < cy < alto and h.get("CTYPE1"):
            h["PLTSOLVD"] = (True, "SetiAstroPilot: WCS completo")
        elif "PLTSOLVD" in h:
            del h["PLTSOLVD"]
    except Exception:
        pass
    return h


# --- Inyección obligatoria (21 nov 2026) ----------------------------------------------------------------------
# Con masters de banda estrecha alineados junto a un RGB de banda ancha, la guía pide inyectar Hα/OIII en el RGB
# (combinarCandidatos). Una pasada exportó el RGB solo tras la negativa de la paleta: exportarFinal lo impide salvo
# forzar. _INYECCION se marca al aplicar un candidato de combinación (o de paleta, si el usuario la pidió).
_INYECCION = {"hecha": False}
_NB_FILTRO = re.compile(r"(ha|o3|oiii|s2|sii|hb|dual|duo|tri|quad|lex|lultimate|nbz|alp|enhance)", re.I)


def _alineados_por_tipo():
    """(banda ancha, banda estrecha) entre los masters alineados (procedencia.json, por el filtro del nombre)."""
    try:
        al = json.loads((Path.home() / ".setiastropilot" / "trabajo" / "procedencia.json").read_text(encoding="utf-8")).get("alineados") or []
    except Exception:
        return [], []
    ancha, estrecha = [], []
    for a in al:
        m = re.search(r"filter[-_]([a-z0-9]+)", str(a), re.I)
        if m:
            (estrecha if _NB_FILTRO.search(m.group(1)) else ancha).append(a)
    return ancha, estrecha


def _mensaje_falta_inyeccion(llamada):
    """Con la ruta de paleta (banda estrecha >= 4 veces la RGB, 24 nov 2026) lo que falta es la paleta, no la inyección."""
    try:
        import multicapa
        ru = multicapa.ruta_paso10() or {}
    except Exception:
        ru = {}
    if ru.get("ruta") == "paleta":
        return (f"Ruta de paleta (×{ru.get('proporcion')} de banda estrecha frente a la RGB) y no se ha aplicado ninguna "
                "paleta: el final saldría sin la nebulosa de banda estrecha. Llama a paletasCandidatos con las capas "
                "estiradas sin estrellas, aplica la recomendada (aplicarCandidato), recombina las estrellas de la RGB y "
                "exporta después. forzar: true sólo si el usuario quiere el RGB solo.")
    return ("Hay masters de banda estrecha alineados junto a un RGB de banda ancha y no se ha aplicado "
            "ninguna inyección: el final saldría sin la señal de Hα y OIII. Llama a " + llamada + ", aplica el recomendado "
            "(aplicarCandidato) y exporta después. forzar: true sólo si el usuario quiere el RGB solo.")


def _falta_inyeccion(fuentes=None):
    """fuentes: de dónde sale la imagen que se exporta; si no sale de la última alineación (otro objeto), no hay nada
    que inyectar (M31, 4 dic 2026: la ruta de paleta de IC 1805 frenó la exportación de una galaxia RGB)."""
    try:
        import multicapa
        if fuentes is not None and multicapa.procede_de_alineados(fuentes) is False:
            return False
    except Exception:
        pass
    ancha, estrecha = _alineados_por_tipo()
    try:                                      # o por los tiempos y filtros de la cabecera (ruta.py; nombres sin FILTER-)
        import multicapa
        ru = multicapa.ruta_paso10() or {}
    except Exception:
        ru = {}
    hay = bool(ancha and estrecha) or ru.get("ruta") in ("paleta", "inyectar")
    return bool(hay and not _INYECCION["hecha"])


# Guardas de la entrega (20 nov 2026: una pasada de SASpro exportó sin recombinar las estrellas que había separado, con
# anillos donde estaban, y tras pedir fondoCandidatos sin aplicar ninguno). Viven mientras el puente está abierto.
_ESTRELLAS = {}          # clave de la vista de estrellas -> {"nombre", "de", "recombinada"}
_FONDO_PENDIENTE = {}    # {"vista": nombre} si se comparó el fondo y no se aplicó ningún candidato


# --- Aviso de color (21 nov 2026) -----------------------------------------------------------------------------
# IC 405 en SASpro con RDNA-FAST (v7b): todo el procedimiento bien y el final con el rojo pasado (R/G 2,74; la v5, 1,88).
# Sin umbral por objeto: la referencia es el R/G del objeto en el lineal recién calibrado (menos el cielo), y el final se
# compara con ella. En las pasadas buenas de IC 405 el final quedó entre −15 % y +12 % del lineal; la v7b, +28 %, y la de
# Siril con RDNA, +69 %. exportarFinal se niega una vez fuera de ±25 %; la segunda vez exporta con el aviso (sin bucles).
_COLOR_REF = {}          # {"rg", "vista", "forma", "negado"}
_COLOR_TOL = 0.25


def _rg_objeto(p, restar_cielo):
    """R/G mediano en la zona del objeto (sin estrellas); en el lineal, menos el cielo de cada canal. p ya reducida."""
    if p.shape[0] != 3:
        return None
    z = M.zonas_objeto_cielo(p, 16)
    o = z["obj_px"]
    if o.sum() < 500:
        return None
    r, g = float(np.median(p[0][o])), float(np.median(p[1][o]))
    if restar_cielo:
        s = M.cielo_por_canal(p, z["medidas"]["_celdas"])
        r, g = r - s[0], g - s[1]
    return r / g if g > 1e-6 and r > 0 else None


def _anotar_color_lineal(ctx, vista):
    try:
        d = _doc(ctx, vista)
        p = _p(d.image)
        q = p[:, ::4, ::4]
        if M.lineal(q):
            rg = _rg_objeto(q, True)
            if rg:
                _COLOR_REF.clear()
                _COLOR_REF.update(rg=rg, vista=_nombre(d), forma=tuple(np.shape(p)[1:]), negado=False)
    except Exception:
        pass                                     # sin referencia no hay aviso; nunca tumba la calibración


def _control_color(p, forzar):
    """None si el color del objeto sigue al del lineal calibrado; si no, el texto del aviso (y la negativa, una vez)."""
    ref = _COLOR_REF.get("rg")
    if not ref or tuple(np.shape(p)[1:]) != _COLOR_REF.get("forma"):
        return None
    # Menos el cielo, como la referencia (29 nov 2026, IC 434: con el cielo en 0,05 sin restar, bajar el punto negro ya
    # subía el R/G medido de una nebulosa roja).
    rg = _rg_objeto(p[:, ::4, ::4], True)
    if rg is None:
        return None
    x = rg / ref
    if abs(x - 1) <= _COLOR_TOL:
        return None
    texto = (f"el R/G del objeto es {rg:.2f} y en {_COLOR_REF.get('donde', 'el lineal calibrado')} "
             f"('{_COLOR_REF.get('vista')}') era {ref:.2f} "
             f"(×{x:.2f}, más de ±{int(_COLOR_TOL * 100)} %): ")
    texto += ("el final está más rojo de lo que dan los datos. Revisa la combinación (un candidato de combinarCandidatos con "
              "menos peso de Hα) o la saturación (saturacionCandidatos más suave)" if x > 1 else
              "el final ha perdido el color del objeto. Revisa la combinación (más peso de Hα) o la saturación")
    if not forzar and not _COLOR_REF.get("negado"):
        _COLOR_REF["negado"] = True
        raise RuntimeError("Aviso de color: " + texto + ", y exporta después.")
    return "Aviso de color: " + texto + "."


def _clave(d):
    return getattr(d, "uid", None) or _nombre(d)


def _anotar_estrellas(ctx, antes, d):
    for x in _docs(ctx):
        if id(x) not in antes:
            _ESTRELLAS[_clave(x)] = {"nombre": _nombre(x), "de": _nombre(d), "recombinada": False}


# 10 dic 2026: M31 con Qwen4 en Strata exportó con un 0,6–0,7 % de píxeles a 0 por canal (fondo bajado de más: el polvo y
# el halo exterior perdidos). Finales buenos: IC 1396 v19k ≤ 0,014 %, LBN 788 v18n ≤ 0,2 %, HDR v1/v2 0 %.
NEGROS_MAX_PCT = 0.3


def _mensaje_negros(negros, cielo):
    return (f"Negros recortados: {', '.join(f'{c} {v:.2f} %' for c, v in zip('RGB', negros))} de píxeles a 0 (máx. "
            f"{NEGROS_MAX_PCT:g} %; cielo {cielo:.3f}). Se pierde el halo exterior y el polvo débil (M31, 7 dic 2026). Sube el "
            "los píxeles a 0 no se recuperan subiendo el cielo: deshaz (deshacer, una vez por paso) hasta antes del último "
            "oscurecimiento (fondo, curva o contraste) y repite fondoCandidatos, o estira menos fuerte. forzar: true sólo si el usuario pide expresamente ese fondo.")


# Planitud del final (17 dic 2026): en galaxias y cúmulos (campo de cielo) el borde o la esquina más desviados del cielo
# no pasan de 0,02 en la imagen final. M31 HDR v2 de Rafael: 0,0045; Sonnet (gradiente a la derecha): 0,034; Qwen3.8
# (esquinas): 0,13. En nebulosas que llenan el campo el borde es nebulosa y sólo se avisa. Se niega una vez, como el color.
PLANITUD_FINAL = 0.020
_PLANITUD = {"negado": None, "tipo": None}


def _control_planitud(p, forzar, tipo):
    tipo = tipo or _PLANITUD.get("tipo")
    try:
        pl = _debil.planitud(p, tope=PLANITUD_FINAL)
    except Exception:
        return None
    if pl["pasa"]:
        return None
    txt = pl["texto"]
    if any(pl["recorte_px"].values()):
        txt += f" rect para recortarVista: {_debil.rect_recorte(p.shape[-2:], pl['recorte_px'])}."
    campo_cielo = bool(re.search(r"(?i)galax|c[uú]mulo", str(tipo or "")))
    clave = (tuple(p.shape), round(pl["peor"]["desvio"], 3))
    if campo_cielo and not forzar and _PLANITUD.get("negado") != clave:
        _PLANITUD["negado"] = clave
        raise RuntimeError(f"{txt} En una galaxia el cielo tiene que quedar plano hasta las esquinas (Rafael, M31 17-dic: "
                           "«gradientes en todas las esquinas»). Arregla con fondoCandidatos (candidatos «aplanado») o el "
                           "recorte; si ya lo intentaste, vuelve a llamar a exportarFinal y saldrá con este aviso.")
    return txt


def _aviso_marco(mf):
    """Texto para el resultado de exportarFinal a partir de debil.marco_final."""
    r = {}
    if mf.get("recorta"):
        r["marco_recortado_px"] = mf["quitado_px"]
    if mf.get("gradiente_borde"):
        r["aviso_borde"] = (f"Gradiente de color o brillo en el borde ({', '.join(mf['gradiente_borde'])}) de más de 48 px: no "
                            "es un marco y no lo recorto. Si se ve, repite el gradiente (gradienteCandidatos) o el fondo.")
    return r


def exportarFinal(ctx, carpeta=None, nombre=None, vista=None, forzar=False, tipo=None):
    """Entrega: TIFF de 16 bits + JPG calidad 95 como <nombre>_final, sin sobrescribir (_2, _3…). Exige el cielo entre
    0,01 y 0,10 (fondo ajustado) salvo forzar; con un cometa, entre 0,01 y 0,13 (objetivo ~0,10, Rafael 28-nov). Con un
    cometa (tipo 'cometa' o trayectoria en la vista) controla además cielo gris (> 0,13), recorte a 0 por canal y coma
    quemada. Recorta el marco de los bordes (debil.marco_final, hasta 48 px por lado) si lo hay."""
    _vista_obligatoria(ctx, vista, "exportarFinal")
    d = _doc(ctx, vista)
    _sub = _p(d.image)[:, ::8, ::8]
    # mediana < 0,05 sola no basta: un final con el cielo en 0,02–0,03 (lo que pide fondoCandidatos) tiene la mediana en
    # 0,03 y se tomaba por lineal (Lemmon SAS, 27-nov). Lineal = mediana baja Y p99 bajo (un apilado lineal casi no pasa
    # de 0,1 salvo estrellas; uno estirado y oscuro tiene el objeto y las estrellas por encima).
    if M.lineal(_sub) and float(np.percentile(M.lum(_sub), 99)) < 0.12:
        raise RuntimeError("La imagen parece lineal (mediana < 0,05 y p99 < 0,12): estírala antes de exportar.")
    cielo = float(M.cielo(_p(d.image)[:, ::4, ::4])["cielo"])
    meta_c = _cometas._meta_cometa(d)
    es_cometa = bool(meta_c or re.search(r"(?i)comet", str(tipo or "")))
    tope = 0.13 if es_cometa else 0.10
    if not forzar and not 0.01 <= cielo <= tope:
        raise RuntimeError(f"Cielo en {cielo:.3f} (fuera de 0,01–{tope:.2f}): ajusta el fondo antes de exportar con fondoCandidatos (cielo oscuro y neutro, 0,015–0,05; sin pasarle cielos) y repasa contraste y saturación. IC 405 (20 nov 2026): Qwen exportó con el cielo gris en Siril y la nebulosa apagada en PixInsight por saltarse ese paso. forzar: true sólo si el usuario quiere ese cielo.")
    negros = M.negros_interior(_p(d.image)[:, ::2, ::2])
    if not forzar and max(negros) > NEGROS_MAX_PCT:
        raise RuntimeError(_mensaje_negros(negros, cielo))
    abiertas = {_clave(x) for x in _docs(ctx)}
    sueltas = [v["nombre"] for k, v in _ESTRELLAS.items() if k in abiertas and not v["recombinada"]]
    if sueltas and not any(v["recombinada"] for v in _ESTRELLAS.values()) and not forzar:
        raise RuntimeError(f"Hay capas de estrellas separadas sin recombinar ({', '.join(sueltas)}): estíralas "
                           "(estirarEstrellas) y únelas a la starless con recombinarEstrellas antes de exportar; si no, el "
                           "final sale sin estrellas (con huecos donde estaban). forzar: true sólo si el usuario pide una "
                           "versión sin estrellas.")
    # 11 dic 2026 (M31, guía en inglés): la pasada reabrió la starless guardada y la exportó; la guarda de arriba no la
    # vio porque esa vista ya no estaba enlazada con su capa de estrellas. Se mira la imagen: < 10 estrellas fuertes/MP.
    nfe = _estrellas_mp(d)
    if nfe < M.ESTRELLAS_MIN_MP and not forzar:
        raise RuntimeError(f"'{_nombre(d)}' está sin estrellas ({nfe:.1f} estrellas fuertes por megapíxel; un final con "
                           "estrellas da más de 150): exportarías la starless. Recombina la capa de estrellas estirada con "
                           "recombinarEstrellas (o abre la última versión guardada con estrellas) y exporta esa. forzar: true "
                           "sólo si el usuario pide una versión sin estrellas.")
    try:
        import multicapa as _mc
        _fuentes = [_mc._fuente(ctx, d), _nombre(d)]
    except Exception:
        _fuentes = None
    if _falta_inyeccion(_fuentes) and not forzar:
        raise RuntimeError(_mensaje_falta_inyeccion("combinarCandidatos(ha=<capa Hα estirada>, oiii=<capa OIII estirada>, vista=<la RGB, ya estirada y con sus estrellas>)"))
    aviso_color = _control_color(_p(d.image), forzar)
    aviso_planitud = _control_planitud(_p(d.image), forzar, tipo)
    import debil as _debil
    mf = {} if es_cometa else _debil.marco_final(_p(d.image))
    if mf.get("recorta"):
        x0, y0, x1, y1 = mf["rect"]
        q = _p(d.image)[:, y0:y1, x0:x1].copy()
        md = {}
        wh = _meta(d).get("wcs_header")
        if hasattr(wh, "get") and wh.get("CRPIX1") is not None:
            try:
                wh2 = wh.copy()
                wh2["CRPIX1"], wh2["CRPIX2"] = float(wh["CRPIX1"]) - x0, float(wh["CRPIX2"]) - y0
                wh2["NAXIS1"], wh2["NAXIS2"] = x1 - x0, y1 - y0
                md["wcs_header"] = wh2
            except Exception:
                pass
        d.apply_edit(np.ascontiguousarray(q[0] if q.shape[0] == 1 else np.moveaxis(q, 0, -1)), metadata=md,
                     step_name=f"SetiAstroPilot: recorte del marco {mf['quitado_px']}")
    fich = _meta(d).get("file_path")
    c = _ruta(carpeta, "carpeta") if carpeta else (Path(fich).parent if fich else DATOS / "exportado")
    base = _seguro(nombre or Path(fich or _nombre(d)).stem) + "_final"
    tif, jpg = _libre(c / f"{base}.tif"), _libre(c / f"{base}.jpg")
    limpia = _meta_sin_starless(_meta(d))
    if limpia and nfe >= M.ESTRELLAS_MIN_MP:     # con estrellas: fuera la marca STARLESS de la cabecera que se guarda
        md = _meta(d)
        for k, v in limpia.items():
            if v is None:
                md.pop(k, None)
            else:
                md[k] = v
    r1 = guardarImagen(ctx, str(tif), vista=vista, bits="16-bit")
    p = _p(d.image)
    c.mkdir(parents=True, exist_ok=True)
    _jpg(p, jpg, calidad=95)
    r = {"tif": r1["fichero"], "jpg": str(jpg), "vista": _nombre(d), **_aviso_marco(mf)}
    if _FONDO_PENDIENTE:
        r["aviso"] = (f"Se comparó el fondo (fondoCandidatos) en '{_FONDO_PENDIENTE.get('vista')}' y no se aplicó ningún "
                      "candidato: si el cielo no quedó como querías, aplica el recomendado (aplicarCandidato) y exporta de nuevo.")
    if aviso_color:
        r["aviso_color"] = aviso_color
    if aviso_planitud:
        r["aviso_planitud"] = aviso_planitud
    if es_cometa:
        r["control_cometa"] = _cometas.control_final(p, meta_c, cielo)
    return r


# --- Herramientas: vista (deshacer, procesos de SASpro) ----------------------------------------------------

def deshacer(ctx, vista=None):
    """Deshace el último paso de la vista."""
    d = _doc(ctx, vista)
    if not d.can_undo():
        raise RuntimeError("No hay nada que deshacer en esta vista.")
    paso = d.undo()
    return {"deshecho": paso, "vista": _nombre(d), "quedan": _n_deshacer(d)}


def rehacer(ctx, vista=None):
    """Rehace el último paso deshecho de la vista."""
    d = _doc(ctx, vista)
    if not d.can_redo():
        raise RuntimeError("No hay nada que rehacer en esta vista.")
    paso = d.redo()
    return {"rehecho": paso, "vista": _nombre(d)}


def duplicarVista(ctx, vista=None, nombre=None):
    """Copia una vista en otra nueva (para probar a mano o guardar una versión intermedia)."""
    d = _doc(ctx, vista)
    nombre = nombre or f"{_nombre(d)}_copia"
    m = dict(_meta(d))
    m.pop("file_path", None)
    m["display_name"] = nombre          # si no, la copia hereda el nombre de la original
    nuevo = ctx.open_new_document(np.array(d.image, copy=True), metadata=m, name=nombre)
    return _info(_base(nuevo)) if nuevo is not None else {"vista": nombre}


# Comandos de SASpro (ops/commands.py) que se pueden lanzar con procesoSAS. Fuera: function_bundle/bundle (cadenas de
# código libre), export_fits (escribe en disco: va por guardarImagen) y los que solo tienen interfaz.
PROCESOS = {
    "abe", "graxpert", "srgc", "background_neutral", "white_balance", "remove_green", "linear_fit",
    "stat_stretch", "star_stretch", "ghs", "curves", "wavescale_hdr", "wavescale_dark_enhance",
    "cosmic_clarity", "convo", "aberration_ai", "syqon_prism", "syqon_starless", "remove_stars", "morphology",
    "extract_luminance", "recombine_luminance", "nbextract", "plate_solve", "debayer",
    "geom_flip_horizontal", "geom_flip_vertical", "geom_rotate_clockwise", "geom_rotate_counterclockwise",
    "geom_rotate_180", "geom_rescale", "geom_invert",
    "halo_b_gon",                      # comando desde SASpro 1.24.5/2.0; antes, función interna (INTERNOS)
    "banding_blaster",                 # comando nuevo en SASpro 2.0
    "rc_bxt", "rc_nxt", "rc_sxt",      # RC Astro con su programa rc-astro (rc.py), no son comandos de SASpro
    "texture_clarity", "satchroma",    # funciones sin ventana de SASpro (INTERNOS)
    "sfcc", "sssc",                    # SPCC y SSSC sin ventana (SASpro 2.1.3+; candidatos de calibrarColor)
}

# Resultado de la última SPCC/SSSC de SASpro (estrellas, modelo, RMS): lo lee calibrarColor(comparar=true).
_ULTIMA_ESPECTRAL = {}


def _correr(ctx, doc, proceso, preset=None):
    try:
        from setiastro.saspro.ops.commands import normalize_cid
        cid = normalize_cid(proceso)
    except Exception:
        cid = str(proceso)
    if cid not in PROCESOS:
        raise ValueError(f"Proceso no permitido: {proceso}. Permitidos: {', '.join(sorted(PROCESOS))}.")
    _comprobar_ia(cid, preset)
    preset = dict(preset or {})
    seg_aviso = float(preset.pop("guardia_segundos", 3.0))
    if preset.pop("comprobar_modelo", True) is not False:
        _comprobar_modelo_syqon_sas(cid, preset)
    if cid in ("sfcc", "sssc"):
        return _espectral_sas(ctx, doc, cid, preset)
    if cid in INTERNOS and not _hay_comando(cid):
        return INTERNOS[cid](doc, preset)
    with _GuardiaAvisos(seg_aviso) as g:
        res = ctx.run_command(cid, preset, target_doc=doc)
    if g.cerrados:
        texto = " | ".join(g.cerrados)
        falta = re.search(r"no est[áa] instalad|not installed|licen|modelo|model", texto, re.I)
        raise _syqon.ErrorSyQon(f"{cid}: SASpro abrió un aviso y lo cerré a los {g.segundos:g} s para no bloquear la cola: "
                                f"«{texto}»", codigo=4 if falta else None)
    return res


def _syqon_sas_instalado():
    """True si SyQon Starless de SASpro tiene algún modelo instalado (nadir es de pago: 16 dic 2026 Rafael no lo tiene),
    False si la carpeta está vacía, None si no se puede saber. Solo mira la carpeta, no abre nada."""
    base = dir_datos_usuario() / "SASpro" / "runtime"
    carpetas = sorted(base.glob("*/models/syqon_starless"))
    if not carpetas:
        return None
    return any(f.is_file() and f.stat().st_size > 1_000_000 for c in carpetas for f in c.rglob("*"))


def _comprobar_modelo_syqon_sas(cid, preset):
    """SyQon Starless de SASpro sin el modelo instalado abre un aviso modal («El modelo de SyQon 'nadir' no está
    instalado...») y el puente se queda esperando con la cola parada (16 dic 2026, 10 min). Se mira la carpeta de
    modelos antes, sin abrir nada; código 4 = se omite como candidato."""
    if cid != "syqon_starless":
        return
    base = dir_datos_usuario() / "SASpro" / "runtime"
    carpetas = sorted(base.glob("*/models/syqon_starless"))
    if not carpetas:
        return                                      # otra instalación: no se puede comprobar; queda la guardia
    variante = str(preset.get("starless_model_kind") or "nadir")
    if _syqon_sas_instalado() is False:
        raise _syqon.ErrorSyQon(
            f"SyQon Starless de SASpro: el modelo '{variante}' no está instalado (carpeta {carpetas[-1]} vacía). En SASpro: "
            "Eliminar estrellas > SyQon Starless > esa variante > Instalar modelo descargado. Mientras, usa motor starx, "
            "starnet, darkstar o syqon_cli (SyQon Studio, solo estirada).", codigo=4)


def _clave_qt(w):
    """Dirección del objeto de Qt: PyQt puede dar un envoltorio de Python nuevo en cada topLevelWidgets() y id() cambia
    (la guardia no veía pasar el tiempo sobre el aviso de SyQon, 16 dic 2026)."""
    try:
        from PyQt6 import sip
        return sip.unwrapinstance(w)
    except Exception:
        return id(w)


class _GuardiaAvisos:
    """Cierra los avisos modales de SASpro (QMessageBox de advertencia o error) que aparezcan durante un proceso y lleven
    más de 'segundos' abiertos, y guarda su texto: un aviso así para el hilo de Qt y con él la cola del puente. Los de
    información y las preguntas (como el Apply/Skip del chat) no se tocan."""

    def __init__(self, segundos=3.0):
        self.segundos = float(segundos)
        self.cerrados = []
        self._t = None

    def __enter__(self):
        try:
            from PyQt6.QtCore import QTimer
            from PyQt6.QtWidgets import QApplication
        except Exception:
            return self
        self._app = QApplication
        self._antes = {_clave_qt(w) for w in QApplication.topLevelWidgets() if w.isVisible()}
        self._vistos = {}
        self._t = QTimer()
        self._t.timeout.connect(self._mirar)
        self._t.start(500)
        return self

    def _mirar(self):
        try:
            from PyQt6.QtWidgets import QMessageBox
            malos = (QMessageBox.Icon.Warning, QMessageBox.Icon.Critical)
            for w in self._app.topLevelWidgets():
                if not (isinstance(w, QMessageBox) and w.isVisible() and _clave_qt(w) not in self._antes and w.icon() in malos):
                    continue
                t0 = self._vistos.setdefault(_clave_qt(w), time.monotonic())
                if time.monotonic() - t0 >= self.segundos:
                    texto = (w.windowTitle() + ": " if w.windowTitle() else "") + w.text()
                    if texto not in self.cerrados:
                        self.cerrados.append(texto)
                    # Su botón (OK) como si se pulsara; si sigue abierta en la vuelta siguiente, se insiste.
                    b = w.escapeButton() or w.defaultButton() or (w.buttons() or [None])[0]
                    if b is not None:
                        b.click()
                    else:
                        w.done(0)
        except Exception:
            pass

    def __exit__(self, *a):
        if self._t is not None:
            self._t.stop()
            self._t.deleteLater()
        return False


def _espectral_sas(ctx, doc, cid, preset):
    """SPCC ('sfcc') o SSSC de SASpro sin ventana. Directamente con run_calibration_via_preset y no con run_command: por
    el comando, un fallo acaba en un aviso de SASpro y aquí no llega nada; así llega la excepción (sin estrellas, curva
    que no existe...) y el resultado (estrellas, modelo, RMS). Resuelve la imagen antes si no lo está."""
    try:
        from setiastro.saspro.spectral_calibration_preset import run_calibration_via_preset
    except ImportError:                       # SASpro < 2.1.3 o el falso de las pruebas: el comando
        _ULTIMA_ESPECTRAL.clear()
        return ctx.run_command(cid, dict(preset or {}), target_doc=doc)
    res = run_calibration_via_preset(cid, ctx.app, doc, dict(preset or {}))
    _ULTIMA_ESPECTRAL.clear()
    _ULTIMA_ESPECTRAL.update({k: v for k, v in dict(res or {}).items()
                              if isinstance(v, (int, float, str, bool)) and k in ("n_stars", "model", "rms", "stage_label")})
    return res


def _hay_comando(cid):
    """True si el registro de comandos de esta SASpro tiene el id (halo_b_gon llegó en 1.24.5)."""
    try:
        from setiastro.saspro.ops.commands import get_spec
        return get_spec(cid) is not None
    except Exception:
        return False


def _halo_b_gon_interno(doc, preset):
    """Halo-B-Gon sin el comando (SASpro < 1.24.5): la misma función de cálculo que usa el comando
    (halobgon.compute_halo_b_gon, presente desde antes), con un paso de deshacer. Preset: reduction 0–3, linear."""
    from setiastro.saspro.halobgon import compute_halo_b_gon
    a = np.asarray(doc.image, dtype=np.float32)
    forma = a.shape
    mono = a.ndim == 2 or (a.ndim == 3 and a.shape[2] == 1)
    rgb = np.repeat(a.reshape(forma[0], forma[1], 1), 3, axis=2) if mono else a
    k = int(max(0, min(3, int(preset.get("reduction", 0)))))
    out = np.asarray(compute_halo_b_gon(np.clip(rgb, 0.0, 1.0), k, bool(preset.get("linear", False))), dtype=np.float32)
    if mono:
        out = out.mean(axis=2).reshape(forma)
    doc.apply_edit(np.clip(out, 0.0, 1.0).astype(np.float32, copy=False), metadata={},
                   step_name=f"Halo-B-Gon (reducción {k})")


def _rc_interno(producto):
    """RC Astro (rc-astro) sobre la vista, con un paso de deshacer. Preset: el de rc.correr (stars, nonstellar,
    correct_only, halos, denoise, color, iteraciones, modelo...). Con sxt deja la starless."""
    def f(doc, preset):
        q = _rc.correr(_p(doc.image), producto, **preset)
        if producto == "sxt":
            q = q[0]
        doc.apply_edit(_a_sas(q, doc.image), metadata={},
                       step_name=f"RC Astro {_rc.PRODUCTOS[producto]} {json.dumps(preset, ensure_ascii=False)}"[:120])
    return f


# Procesos de la lista blanca que no son comandos de SASpro (RC Astro) o que, si la SASpro instalada no los tiene como
# comando, se hacen con su función interna (Halo-B-Gon antes de 1.24.5).
def _texture_clarity(doc, preset):
    """Texture Clarity de SASpro sin ventana (texture_clarity_headless: aplica con apply_edit). Amounts −1–1, radios
    0,1–10 px, umbral 0–0,1, mask_strength 0–1 (1 = solo medios tonos)."""
    from setiastro.saspro.texture_clarity import texture_clarity_headless
    claves = ("texture_amount", "texture_radius", "unsharp_amount", "unsharp_radius", "unsharp_threshold",
              "clarity_amount", "clarity_radius", "mask_strength", "dehaze_amount")
    texture_clarity_headless(doc, **{k: float(v) for k, v in preset.items() if k in claves})


def _satchroma(doc, preset):
    """SatChroma de SASpro sin ventana: points [[tono 0–1, ganancia 0–3], ...], strength, mode 0 (saturación HSV) o 1
    (croma Lab; SASpro lo lee como entero y, con texto, no aplica nada y devuelve False)."""
    from setiastro.saspro.satchroma_tool import apply_satchroma_headless
    preset = dict(preset)
    m = str(preset.get("mode", 0)).lower()
    preset["mode"] = 1 if ("chroma" in m or "lab" in m or m == "1") else 0
    if apply_satchroma_headless(doc, preset, None) is False:
        raise RuntimeError("SatChroma no se aplicó (mira el registro de SASpro).")


INTERNOS = {"halo_b_gon": _halo_b_gon_interno, "rc_bxt": _rc_interno("bxt"), "rc_nxt": _rc_interno("nxt"),
            "rc_sxt": _rc_interno("sxt"), "texture_clarity": _texture_clarity, "satchroma": _satchroma}


# Procesos de SASpro que necesitan el entorno de IA (PyTorch en %LOCALAPPDATA%\SASpro\runtime\...\venv).
PROCESOS_IA = {"cosmic_clarity", "aberration_ai", "syqon_prism", "syqon_starless"}


def _comprobar_ia(proceso, preset=None):
    """Sin PyTorch en el entorno de IA de SASpro, Cosmic Clarity y compañía no terminan nunca en modo sin ventana (SASpro
    1.24.2 solo lo dice en el System Log). Si torch se instaló después de arrancar SASpro, tampoco lo ve hasta reiniciar."""
    if proceso == "remove_stars" and (preset or {}).get("tool") != "darkstar":
        return
    if proceso not in PROCESOS_IA and proceso != "remove_stars":
        return
    base = dir_datos_usuario() / "SASpro" / "runtime"
    if not base.is_dir():
        return                                      # otra plataforma o instalación: no se puede comprobar
    torch = sorted(base.glob("*/venv/Lib/site-packages/torch")) or sorted(base.glob("*/venv/lib/python*/site-packages/torch"))
    if not torch:
        raise RuntimeError(f"{proceso} necesita la aceleración de SASpro (PyTorch) y no está instalada: SASpro > "
                           "Configuración > Preferencias > instalar GPU Acceleration, reiniciar SASpro y volver a "
                           "lanzar el puente.")
    try:
        inicio = json.loads((DATOS / "puente.json").read_text(encoding="utf-8")).get("inicio")
        t_inicio = time.mktime(time.strptime(inicio, "%Y-%m-%dT%H:%M:%S")) if inicio else None
    except Exception:
        t_inicio = None
    if t_inicio and torch[-1].stat().st_mtime > t_inicio + 60:
        raise RuntimeError(f"PyTorch se instaló después de arrancar SASpro y {proceso} no lo verá: reinicia SASpro y "
                           "vuelve a lanzar el puente (Flujos de trabajo > Scripts > AstroPilot).")


# --- Cosmic Clarity 5 (AI5, SASpro ≥ 2.3; licencia de pago de Rafael desde el 16 dic 2026) ---------------------------
# Los términos (setiastro.com/cosmic-clarity-ai5-terms, 14 dic 2026) permiten usar los modelos SOLO dentro de SASpro, con
# la licencia de quien lo ejecuta: aquí solo se llama al comando cosmic_clarity de su SASpro. Nunca se copian modelos ni
# la clave, y lo que sale de AI5 no se usa para entrenar nada. Sin licencia o sin modelos, los candidatos AI5 no salen
# (ready() no abre ninguna ventana; lanzar AI5 bloqueado sí abriría la de la licencia y pararía el puente).
_AI5_ETAPA = {"denoise": "denoise", "sharpen": "sharpen", "dust": "dust", "superres": "superres"}


# Candidatos por defecto, del banco de pruebas del 16 dic 2026 (LBN 788, IC 1805 Hα y M31; lineal y estirada):
# - Ruido lineal: a igual fuerza AI5 «normal» quita lo mismo que NXT pero se lleva más estructura media (2–8 px); walking
#   y frecuencias 0,5/0,5 guardan más. Más de 0,6, freq 1/1 o dos pasadas dejan la imagen de plástico. «banding» no hizo
#   nada en datos con dithering.
# - Ruido estirada: 0,3–0,5; más arriba desplaza el color del cielo en galaxias (M31: 0,016 a 0,8).
# - Nitidez y deconvolución: AI5 no sube el ruido (×1,00–1,03, Cosmic Clarity 4 ×1,1–2,7) ni hace anillos en estrellas
#   brillantes; 0,5 estrecha las estrellas como BXT 0,3 y saca más detalle en el objeto. «solo corrección» ≈ BXT solo
#   corrección, algo más flojo.
AI5_DENOISE_LINEAL = [
    {"ai5_denoise_mode": "normal", "denoise_luma": 0.5, "denoise_color": 0.5},
    {"ai5_denoise_mode": "walking", "denoise_luma": 0.5, "denoise_color": 0.5},
    {"ai5_denoise_mode": "freq", "ai5_dn_fine_luma": 0.5, "ai5_dn_fine_color": 0.5, "ai5_dn_coarse_luma": 0.5,
     "ai5_dn_coarse_color": 0.5}]
AI5_DENOISE_ESTIRADA = [{"ai5_denoise_mode": "normal", "denoise_luma": f, "denoise_color": f} for f in (0.3, 0.5)]
AI5_NITIDEZ = [{"stellar_amount": a, "nonstellar_amount": a} for a in (0.3, 0.5)]
AI5_DECONV = [{"stellar_correct_mode": "correct_only"}] + [{"stellar_amount": a, "nonstellar_amount": a} for a in (0.3, 0.5)]


def _ai5_listo(modo="denoise", preset=None):
    """(True, "") si SASpro ≥ 2.3 y Cosmic Clarity 5 tiene licencia y los modelos que necesita ese modo; si no, (False,
    motivo). Solo lee el estado de la licencia (ai5_engine.ready): no abre diálogos ni lee la clave."""
    if not _sas_al_menos(2, 3, 0):
        return False, "Cosmic Clarity 5 (AI5) necesita SASpro 2.3 o posterior."
    try:
        from setiastro.saspro.cosmicclarity_engines import ai5_engine as E
        ok, por_que = E.ready(E.needs(_AI5_ETAPA.get(modo, modo), preset or {}))
        return bool(ok), ("" if ok else f"Cosmic Clarity 5 no disponible: {por_que}")
    except Exception as e:
        return False, f"Cosmic Clarity 5 no disponible ({type(e).__name__}: {str(e)[:160]})."


def _ai5_preset(base, extra):
    """Preset de cosmic_clarity con AI5: el del modo (base) más los valores pedidos (extra; '_pasadas' y '_mascara' van
    aparte, como en el resto de candidatos)."""
    p = {"ai_version": "AI5", "gpu": True, "create_new_view": False, **base}
    p.update({k: v for k, v in dict(extra or {}).items()})
    return p


def _ai5_nombre(p):
    """Nombre legible de un candidato AI5 a partir de su preset (para que Rafael pueda pedir los valores exactos)."""
    modo = p.get("mode")
    pas = f" ×{p['_pasadas']} pasadas" if int(p.get("_pasadas", 1)) > 1 else ""
    if modo == "denoise":
        op = p.get("ai5_denoise_mode", "normal")
        if op == "freq":
            v = (f"fino {p.get('ai5_dn_fine_luma', 1.0):g}/{p.get('ai5_dn_fine_color', 1.0):g}, grueso "
                 f"{p.get('ai5_dn_coarse_luma', 1.0):g}/{p.get('ai5_dn_coarse_color', 1.0):g}, corte "
                 f"{p.get('ai5_dn_scale', 6.0):g} px, SNR {p.get('ai5_dn_snr', 3.0):g}")
        elif op == "banding":
            v = "solo bandas"
        else:
            v = f"luma {p.get('denoise_luma', 0.5):g}, color {p.get('denoise_color', 0.5):g}"
        return f"Cosmic Clarity 5 denoise {op} ({v}){pas}"
    if modo == "sharpen":
        cm = p.get("stellar_correct_mode", "correct_sharpen")
        if cm == "correct_only":
            return f"Cosmic Clarity 5 solo corrección (aberraciones){pas}"
        extra = " + luz de estrella" if p.get("ai5_star_light") else ""
        return (f"Cosmic Clarity 5 sharpen estelar {p.get('stellar_amount', 0.5):g}, no estelar "
                f"{p.get('nonstellar_amount', 0.5):g}" + (" (sin corrección)" if cm == "sharpen_only" else "")
                + extra + pas)
    if modo == "dust":
        return (f"Cosmic Clarity 5 polvo y donuts fuerza {p.get('dust_strength', 1.0):g} "
                f"({p.get('dust_correction', 'divide')}){pas}")
    return f"Cosmic Clarity 5 {modo}{pas}"


def _ai5_lista(modo, base, valores, defecto):
    """[(nombre, 'cosmic_clarity', preset)] de los candidatos AI5. valores: None = los de defecto (si hay licencia),
    False o [] = ninguno, o una lista de dicts con los parámetros de cada candidato (barridos a mano). Devuelve también
    el aviso si no se puede (None si va bien o si no se pidió)."""
    if valores is False or (valores is not None and len(valores) == 0):
        return [], None
    lista = [_ai5_preset(base, v) for v in (defecto if valores is None else valores)]
    ok, por_que = _ai5_listo(modo, lista[0] if lista else None)
    if not ok:
        return [], (por_que if valores is not None or _sas_al_menos(2, 3, 0) else None)
    return [(_ai5_nombre(p), "cosmic_clarity", p) for p in lista], None


def procesoSAS(ctx, proceso, preset=None, vista=None):
    """Lanza un proceso de SASpro de la lista blanca sobre una vista, con su preset (ver ayudaProceso). Con deshacer."""
    d = _doc(ctx, vista)
    n0, h0 = _n_deshacer(d), M.huella(d.image)
    antes = {id(x) for x in _docs(ctx)}
    t0 = time.perf_counter()
    _correr(ctx, d, proceso, preset)
    cambio = M.huella(d.image) != h0
    nuevas = [_nombre(x) for x in _docs(ctx) if id(x) not in antes]
    r = {"proceso": proceso, "vista": _nombre(d), "segundos": _r(time.perf_counter() - t0, 1), "cambio": cambio,
         "paso": _ultimo_paso(d) if _n_deshacer(d) != n0 else None}
    if cambio and proceso in ("sfcc", "sssc"):
        _anotar_espectral(d, proceso.upper())
    if not cambio and proceso not in ("plate_solve",):
        r["aviso"] = "La imagen no ha cambiado: revisa el preset o el registro."
    if nuevas:      # p. ej. Cosmic Clarity 5 polvo deja siempre el mapa en <vista>_dustmap (16 dic 2026)
        r["vistas_nuevas"] = nuevas
        r["nota_vistas"] = "SASpro ha abierto estas vistas además de cambiar la imagen; ciérralas con cerrarVista si sobran."
    return r


def ayudaProceso(ctx, proceso=None, explicar=False, max_car=None):
    """Lista los procesos permitidos o, con proceso, sus parámetros de preset (tipo, defecto, mín., máx., valores).
    Con explicar, también la página de la documentación de SASpro y nuestra ficha (en comandos.py, 14 dic 2026)."""
    import comandos
    return comandos.ayudaProceso(ctx, proceso, explicar=explicar, max_car=max_car)


# --- Comparar candidatos ------------------------------------------------------------------------------------
# A diferencia de Siril, en SASpro cada candidato se hace sobre la propia vista con su proceso, se copia el resultado
# y se deshace. La vista queda como estaba (se comprueba con la huella) y aplicarCandidato pone exactamente el array
# medido, con un paso de deshacer.

def _probar(ctx, doc, proceso, preset, pasadas=1):
    """Lanza un proceso (pasadas veces seguidas), devuelve el resultado (copia) y deja la vista como estaba."""
    h0, n0, img0 = M.huella(doc.image), _n_deshacer(doc), doc.image
    for _ in range(max(1, int(pasadas))):
        _correr(ctx, doc, proceso, preset)
    if M.huella(doc.image) == h0:
        raise RuntimeError(f"{proceso} no ha cambiado la imagen (¿falta el programa externo o el modelo?).")
    res = np.array(doc.image, dtype=np.float32, copy=True)
    _volver(doc, h0, n0, img0)
    return res


def _volver(doc, h0, n0, img0):
    n1 = _n_deshacer(doc)
    if n0 is not None and n1 is not None and n1 > n0:
        for _ in range(n1 - n0):
            doc.undo()
        _vaciar_rehacer(doc)      # que «rehacer» no traiga un candidato descartado
    if M.huella(doc.image) != h0:
        doc.apply_edit(np.array(img0, copy=True), metadata={}, step_name="SetiAstroPilot: restaurar")
    if M.huella(doc.image) != h0:
        raise RuntimeError("La vista no ha vuelto a como estaba tras la comparación: revisa el historial de deshacer.")


def _vaciar_rehacer(doc):
    """Vacía la pila de rehacer como lo hace ImageDocument.apply_edit: en SASpro cada estado es un fichero de
    intercambio (swap) que hay que soltar y borrar; en el SASpro falso son arrays."""
    pila = getattr(doc, "_redo", None)
    if not pila:
        return
    try:
        from setiastro.saspro.swap_manager import get_swap_manager
        sm = get_swap_manager()
    except Exception:
        sm = None
    for item in list(pila):
        sid = item[0] if isinstance(item, tuple) and item and isinstance(item[0], str) else None
        if sm is not None and sid is not None:
            for f in ("unpin_state", "delete_state"):
                try:
                    getattr(sm, f)(sid)
                except Exception:
                    pass
    pila.clear()


# Numeración de cada grupo: lo que se suma al número del candidato para no pisar los de otra vista (ver _limpiar_grupo).
_DESPLAZA = {}
_VIDA_OTRA_VISTA_S = 3 * 3600


def _limpiar_grupo(grupo, uid=None):
    """Borra los candidatos anteriores del grupo. Con uid (la vista que se va a comparar) sólo borra los de esa vista
    y los de otras con más de 3 h; los de otra vista reciente se conservan y la numeración sigue tras ellos.
    IC 434 (28 nov 2026): pidieron el gradiente de Hα y de RGB a la vez; el modelo lanzó la RGB antes de mirar las
    previas del Hα y la segunda comparación borró los candidatos y las miniaturas de la primera."""
    TRABAJO.mkdir(parents=True, exist_ok=True)
    _DESPLAZA[grupo] = 0
    if uid is None:
        for f in TRABAJO.glob(f"{grupo}_*"):
            try:
                f.unlink()
            except OSError:
                pass
        return
    ahora, quedan, borrar = time.time(), [], []
    for fj in TRABAJO.glob(f"{grupo}_*.json"):
        m = re.fullmatch(rf"{re.escape(grupo)}_(\d+)", fj.stem)
        if not m:
            continue
        try:
            otra = json.loads(fj.read_text(encoding="utf-8")).get("uid") not in (None, uid)
            reciente = ahora - fj.stat().st_mtime < _VIDA_OTRA_VISTA_S
        except Exception:
            otra = reciente = False
        (quedan if (otra and reciente) else borrar).append((int(m.group(1)), fj.stem))
    vivos = {cid for _, cid in quedan}
    for f in TRABAJO.glob(f"{grupo}_*"):
        m = re.match(rf"({re.escape(grupo)}_\d+)(?:_|\.|$)", f.name)
        if m and m.group(1) in vivos:
            continue
        if not m and f.name.startswith(f"{grupo}_original") and uid[:8] not in f.name \
                and ahora - f.stat().st_mtime < _VIDA_OTRA_VISTA_S:
            continue                             # la miniatura de partida de la otra vista
        try:
            f.unlink()
        except OSError:
            pass
    _DESPLAZA[grupo] = max((n for n, _ in quedan), default=0)


# --- Guarda: reducción de ruido lineal antes de estirar (24 nov 2026, como ruido.js f8d2ee7) -------------------------
# En la Paleta7 de IC 1396 (PixInsight) el modelo se saltó el denoise lineal, el igualado de rayas (×2,3–3,8) multiplicó el
# grano y el final quedó con diez veces más grano. Se anota la hora al aplicar un candidato de ruido sobre imagen lineal y
# estirarCandidatos para si no hay ninguno en las últimas 6 h (forzar=True solo si el usuario no quiere ese paso).

def _ruta_ruido_lineal():
    return DATOS / "ruido_lineal.json"


def _anotar_ruido_lineal():
    try:
        DATOS.mkdir(parents=True, exist_ok=True)
        _ruta_ruido_lineal().write_text(json.dumps({"t": time.time()}), encoding="utf-8")
    except OSError:
        pass


def _ultimo_ruido_lineal():
    try:
        f = _ruta_ruido_lineal()
        return float(json.loads(f.read_text(encoding="utf-8")).get("t", 0)) if f.exists() else 0.0
    except (OSError, ValueError):
        return 0.0


def _exigir_ruido_lineal(funcion_ruido):
    if time.time() - _ultimo_ruido_lineal() > 6 * 3600:
        raise RuntimeError(f"Falta la reducción de ruido lineal (pasos 14/15) antes de estirar: {funcion_ruido} sobre la "
                           "imagen lineal y aplicarCandidato del recomendado. Si el usuario no quiere ese paso, forzar=True.")


def _guardar_candidato(grupo, n, a, datos):
    TRABAJO.mkdir(parents=True, exist_ok=True)
    cid = f"{grupo}_{int(n) + _DESPLAZA.get(grupo, 0)}"
    np.save(TRABAJO / f"{cid}.npy", a)
    (TRABAJO / f"{cid}.json").write_text(json.dumps(datos, ensure_ascii=False, default=str), encoding="utf-8")
    return cid


def _marcar_candidatos(r, **campos):
    """Añade campos al .json guardado de cada candidato de r (p. ej. aviso_recorte, que aplicarCandidato respeta)."""
    for c in r.get("candidatos", []):
        try:
            fj = TRABAJO / f"{c['id']}.json"
            d = json.loads(fj.read_text(encoding="utf-8"))
            d.update(campos)
            fj.write_text(json.dumps(d, ensure_ascii=False, default=str), encoding="utf-8")
        except Exception:
            pass


def _cargar_candidato(cid):
    cid = str(cid)
    if not re.fullmatch(r"[A-Za-z0-9_]+", cid):
        raise ValueError("id no válido.")
    fj, fn = TRABAJO / f"{cid}.json", TRABAJO / f"{cid}.npy"
    if not fj.exists() or not fn.exists():
        disp = sorted(f.stem for f in TRABAJO.glob("*.npy")) if TRABAJO.exists() else []
        raise FileNotFoundError(f"No hay candidato {cid}. Disponibles: {', '.join(disp) or 'ninguno'}.")
    return np.load(fn), json.loads(fj.read_text(encoding="utf-8"))


def _params_estirado(q, objetivo=0.25, sombras=-2.8):
    """Punto negro y tonos medios por canal (como el autoestirado), para aplicar el MISMO estirado a varias imágenes.
    Sin fondo medible (capa de solo estrellas) queda en identidad."""
    ps = []
    for c in range(q.shape[0]):
        x = np.asarray(q[c], dtype=np.float32)
        med = float(np.median(x))
        mad = 1.4826 * float(np.median(np.abs(x - med)))
        c0 = min(max(0.0, med + sombras * mad), 0.99)
        mn = (med - c0) / (1 - c0)
        ps.append((c0, float(M.mtf(objetivo, np.float64(mn))) if mn > 0 else 0.5))
    return ps


def _estirar_con(q, ps):
    out = np.empty(q.shape, dtype=np.float32)
    for c in range(q.shape[0]):
        c0, m = ps[min(c, len(ps) - 1)]
        out[c] = M.mtf(m, np.clip((np.asarray(q[c], dtype=np.float32) - c0) / (1 - c0), 0, 1))
    return out


# Comparaciones cuyo resultado YA está estirado: sus previas se ven tal cual. Una capa de estrellas estirada tiene la
# mediana casi en 0 (fondo negro), M.lineal la daba por lineal y la previa la volvía a estirar: salía blanca
# (IC 434, 29 nov 2026: «las previas de la herramienta salen blancas» con estrellas_5 y _6, y el chat se puso a
# escribir scripts para verlas).
_GRUPOS_ESTIRADOS = {"estirado", "estrellas"}


def _ya_estirado(cid):
    return str(cid).rsplit("_", 1)[0] in _GRUPOS_ESTIRADOS


def _galeria(r, base_p, modo=None, lado=800, original=True):
    """Miniaturas de cada candidato (<id>.jpg) y de lo que quita (<id>_quita.jpg), más la imagen de partida
    (r["original"]). Si es lineal, TODAS con el mismo estirado (el de la de partida; en gradiente, el del recomendado,
    porque la de partida tiene otro fondo) para que las diferencias se vean de verdad. Con modo 'diferencia' (ruido,
    nitidez, deconvolución, núcleo, contraste) añade un recorte al 100 % del centro (previa_recorte)."""
    for c in r.get("candidatos", []):            # sin avisos repetidos (19 dic 2026: no_cumple doble en gradiente)
        for k in ("no_cumple", "avisos"):
            if isinstance(c.get(k), list):
                c[k] = list(dict.fromkeys(c[k]))
    b = _reducir(base_p, lado).astype(np.float32)
    cands = r.get("candidatos", [])
    lineal = M.lineal(b)
    zona = None
    if modo == "diferencia":
        h, w = base_p.shape[1], base_p.shape[2]
        y0, x0 = max(0, h // 2 - 300), max(0, w // 2 - 300)
        zona = (slice(y0, y0 + 600), slice(x0, x0 + 600))
    grupo = cands[0]["id"].rsplit("_", 1)[0] if cands and cands[0].get("id") else "galeria"
    try:                                        # por vista: otra comparación del mismo tipo sobre otra vista no la pisa
        suf = "_" + json.loads((TRABAJO / f"{cands[0]['id']}.json").read_text(encoding="utf-8"))["uid"][:8]
    except Exception:
        suf = ""
    ps = ps_orig = None
    try:
        if lineal:
            ps_orig = ps = _params_estirado(b)
            if modo == "modelo" and cands:
                ref = next((c for c in cands if c.get("id") == r.get("recomendado")), cands[0])
                qref = _reducir(_p(np.load(TRABAJO / f"{ref['id']}.npy", mmap_mode="r")), lado)
                ps = _params_estirado(qref)
                med_ref = [float(np.median(qref[c])) for c in range(qref.shape[0])]
        if original:                            # en paletas la de partida no es comparable
            ver = (lambda q: _estirar_con(q, ps_orig)) if lineal else (lambda q: q)
            o = {"metodo": "Original (de partida)", "previa": _jpg(ver(b), TRABAJO / f"{grupo}_original{suf}.jpg", 85)}
            if zona:
                o["previa_recorte"] = _jpg(ver(np.asarray(base_p[:, zona[0], zona[1]], dtype=np.float32)),
                                           TRABAJO / f"{grupo}_original{suf}_100.jpg", 90)
            r["original"] = o
    except Exception as e:
        r["original_error"] = str(e)[:120]
    escala_modelo = None
    for c in cands:
        try:
            completo = _p(np.load(TRABAJO / f"{c['id']}.npy", mmap_mode="r"))
            q = _reducir(completo, lado)
            lin = M.lineal(q) and not _ya_estirado(c["id"])   # tras estirar ya no son lineales: se ven tal cual
            ps_c = ps
            if modo == "modelo" and ps and lin:
                # Gradiente: mismo estirado, pero el negro de cada canal anclado al cielo de ESTE candidato. GraXpert
                # iguala el cielo de los tres canales (resta un pedestal distinto por canal) y con el negro de otro
                # candidato su previa salía roja (R por encima, G/B por debajo) o negra (B33, 15 dic 2026).
                ps_c = [(min(max(0.0, c0 + float(np.median(q[k])) - med_ref[min(k, len(med_ref) - 1)]), 0.99), m)
                        for k, (c0, m) in enumerate(ps[:q.shape[0]])]
            c["previa"] = _jpg(_estirar_con(q, ps_c) if (ps_c and lin) else (M.autoestirar(q) if lin else q),
                               TRABAJO / f"{c['id']}.jpg", 85)
            if zona:
                z = np.asarray(completo[:, zona[0], zona[1]], dtype=np.float32)
                c["previa_recorte"] = _jpg(_estirar_con(z, ps_orig) if (ps_orig and lin) else z, TRABAJO / f"{c['id']}_100.jpg", 90)
            if modo:
                dlt = b - q
                if modo == "modelo":            # misma escala en todos para comparar cuánto quita cada uno
                    # sin el pedestal de cada canal (GraXpert lo cambia por canal): se compara la forma del modelo
                    dlt = dlt - np.median(dlt, axis=(1, 2), keepdims=True)
                    if escala_modelo is None:
                        escala_modelo = (np.percentile(dlt, 1, axis=(1, 2), keepdims=True),
                                         np.percentile(dlt, 99, axis=(1, 2), keepdims=True))
                    lo, hi = escala_modelo
                    v = (dlt - lo) / np.maximum(hi - lo, 1e-9)
                else:
                    s = 1.4826 * float(np.median(np.abs(dlt - np.median(dlt)))) or 1e-6
                    v = 0.5 + dlt / (8 * s)
                c["previa_quita"] = _jpg(v, TRABAJO / f"{c['id']}_quita.jpg", 85)
        except Exception as e:
            c["previa_error"] = str(e)[:120]
        if c.get("id") == r.get("recomendado"):
            c["recomendado"] = True
    try:                                        # plancha para el modelo (19 dic 2026); las sueltas siguen en el JSON
        _plancha.hacer(r, TRABAJO)
    except Exception as e:
        r["plancha_error"] = str(e)[:120]
    return r


# Máscara de la comparación en curso (la pone _con_mascara, la usa _comparar): (m, descripción) o None.
_MASCARA = {"m": None, "desc": None, "ctx": None, "spec": None}


def _mascara_sas_fuera(doc):
    """Si el usuario dejó una máscara de SASpro activa en la vista, los procesos de SASpro la respetarían y los candidatos
    no serían comparables: se desactiva mientras dura la comparación. Devuelve el id para reponerla."""
    mid = getattr(doc, "active_mask_id", None)
    if mid:
        try:
            doc.active_mask_id = None
        except Exception:
            return None
    return mid


def _comparar(ctx, doc, grupo, lista, medir):
    """lista: [(nombre, proceso, preset)]. medir(res_p) -> métricas. Devuelve r con candidatos y errores.
    Con máscara (parámetro 'mascara' de la *Candidatos), cada candidato se mezcla con la imagen de partida a través de
    ella antes de medirlo y guardarlo."""
    h0 = M.huella(doc.image)
    _limpiar_grupo(grupo, getattr(doc, "uid", None))
    r = {"vista": _nombre(doc), "candidatos": [], "errores": [], "recomendado": None, "motivo": ""}
    mk = None
    if _MASCARA["spec"] is not None:
        import mascaras as _mc
        mk, r["mascara"] = _mc.mascara_para(_MASCARA["ctx"] or ctx, doc, _MASCARA["spec"], _MASCARA["fuerza"],
                                            _MASCARA["invertir"])
    mid = _mascara_sas_fuera(doc)
    if mid:
        r["aviso_mascara_sas"] = ("La vista tenía una máscara de SASpro activa: se ha desactivado durante la comparación y se "
                                  "ha vuelto a poner. Para comparar con máscara usa el parámetro 'mascara'.")
    try:
        _comparar_lista(ctx, doc, grupo, lista, medir, h0, r, mk)
    finally:
        if mid:
            try:
                doc.active_mask_id = mid
            except Exception:
                pass
    return r


def _comparar_lista(ctx, doc, grupo, lista, medir, h0, r, mk):
    for n, item in enumerate(lista, 1):
        nombre, proceso, preset = item[:3]
        funcion = item[3] if len(item) > 3 else LOCALES.get(proceso)
        # '_mascara' en el preset: máscara propia de ese candidato (dict de crearMascara), p. ej. denoise solo en el cielo
        preset = dict(preset or {})
        masc_propia = preset.pop("_mascara", None)
        pasadas = int(preset.pop("_pasadas", 1))
        t0 = time.perf_counter()
        try:
            if funcion is not None:           # cálculo propio en numpy: no toca la vista
                # '_pasadas' también aquí: NoiseXTerminator ×2 (rc_nxt es local) salía igual que una pasada (25 nov 2026)
                q = _p(doc.image)
                for _ in range(max(1, pasadas)):
                    q = _p(_a_sas(funcion(q, **preset), doc.image))
                res = _a_sas(q, doc.image)
            else:
                res = _probar(ctx, doc, proceso, preset, pasadas)
            if masc_propia is not None:
                import mascaras as _mc
                mp, _ = _mc.mascara_para(ctx, doc, masc_propia)
                res = _a_sas(_mc.mezclar(_p(doc.image), _p(res), mp), doc.image)
            if mk is not None:
                import mascaras as _mc
                res = _a_sas(_mc.mezclar(_p(doc.image), _p(res), mk), doc.image)
                nombre = f"{nombre} (con máscara)"
            m = medir(_p(res))
            cid = _guardar_candidato(grupo, n, res, {"nombre": nombre, "proceso": proceso, "preset": preset,
                                                     "huella_base": h0, "uid": getattr(doc, "uid", None),
                                                     "metricas": m, "mascara": r.get("mascara")})
            r["candidatos"].append({"id": cid, "metodo": nombre, "proceso": proceso, "preset": preset, "metricas": m,
                                    "segundos": _r(time.perf_counter() - t0, 1)})
        except Exception as e:
            if getattr(e, "codigo", None) == 4:          # SyQon: licencia o modelo no disponible → se omite
                r.setdefault("omitidos", []).append(f"{nombre}: licencia o modelo no disponible en SyQon (código 4).")
            else:
                r["errores"].append(f"{nombre}: {e}")


_HALO_CACHE = {}


def _halo_candidato(p, croma=False, **op):
    """Polinomio fuera del halo (croma=False) o + crominancia (croma=True), con halo.py; los dos salen del mismo cálculo."""
    clave = (p.shape, float(p[:, ::97, ::97].sum()), json.dumps(op, sort_keys=True))
    if clave not in _HALO_CACHE:
        _HALO_CACHE.clear()
        _HALO_CACHE[clave] = _halo.calcular(p, **op)
    poly, cro, info = _HALO_CACHE[clave]
    if croma and cro is None:
        raise RuntimeError(info.get("aviso", "sin crominancia"))
    return cro if croma else poly


def _srgc_survey(p, survey):
    """Referencia de SRGC: la que se pida o, por defecto, NSNS RGB en color y NSNS visual en mono. En capas de banda
    estrecha conviene pasar la de su raya: «NSNS Ha (north) — mono», «NSNS [OIII] (north) — mono»,
    «NSNS [SII] (north) — mono» (nombres exactos; uno desconocido cae en la referencia por defecto de SASpro)."""
    if survey:
        return str(survey)
    return "NSNS RGB continuum (north) — colour" if p.shape[0] >= 3 else "NSNS visual continuum (north) — mono"


def _abe_excluido(q, degree=1, samples=120, frac_dilatar=1, zona=None, auto=True):
    """ABE de SASpro (setiastro.saspro.abe.abe_run) con exclusión automática: fuera las muestras del objeto, según la
    máscara de cielo de cielo.py (cajas de cielo de verdad; se rechaza lo que sube +2σ sobre la superficie, que es objeto
    o halo, y sus vecinas). Las zonas oscuras dentro del objeto que bajan al nivel del cielo SÍ quedan como muestras.
    Vídeo de Seti Astro (25 nov 2026): en el diálogo de ABE dibuja polígonos de exclusión sobre el objeto; el comando sin
    ventana no los admite (exclusion_mask=None), por eso se llama a la función directamente."""
    import inspect
    from setiastro.saspro import abe as A
    fn = getattr(A, "abe_run", None)
    if fn is None:
        raise RuntimeError("setiastro.saspro.abe no tiene abe_run; funciones: "
                           + ", ".join(n for n in dir(A) if not n.startswith("_") and callable(getattr(A, n)))[:600])
    par = inspect.signature(fn).parameters
    Lb = M.binar(M.lum(q), _cielo.B)
    cielo_b, ncc, ntot = _cielo.mascara_cielo(Lb)
    cielo = np.repeat(np.repeat(cielo_b, _cielo.B, 0), _cielo.B, 1)
    H, W = q.shape[1:]
    pad = ((0, max(0, H - cielo.shape[0])), (0, max(0, W - cielo.shape[1])))
    cielo = np.pad(cielo, pad, mode="edge")[:H, :W]
    if not auto:
        cielo = np.ones((H, W), bool)
    if zona is not None:                 # zona dada a mano (trayectoria y cola de un cometa): nunca se toman muestras
        cielo = cielo & ~zona
    if cielo.mean() < 0.05:
        raise RuntimeError(f"Casi no hay cielo libre ({100 * cielo.mean():.1f} %): la exclusión dejaría ABE sin muestras.")
    a = np.ascontiguousarray(np.moveaxis(q, 0, -1) if q.shape[0] == 3 else q[0]).astype(np.float32)
    kw = {"degree": int(degree), "num_samples": int(samples), "downsample": 4, "patch_size": 15, "use_rbf": False,
          "rbf_kernel": "thin_plate", "rbf_smooth": 0.1, "exclusion_mask": cielo.astype(bool)}
    kw = {k: v for k, v in kw.items() if k in par}
    if "exclusion_mask" not in kw:
        raise RuntimeError("abe_run no acepta exclusion_mask; firma: " + str(inspect.signature(fn))[:600])
    out = fn(a, **kw)
    out = out[0] if isinstance(out, tuple) else out
    out = np.asarray(out, dtype=np.float32)
    out = np.moveaxis(out, -1, 0) if out.ndim == 3 else out[None]
    return out, 100.0 * float(cielo.mean())


def _zona_excluida(H, W, excluir):
    """Máscara (H, W) True = zona excluida del modelo del fondo. excluir: lista de formas en píxeles de la vista:
    {"segmento": [x0, y0, x1, y1], "ancho": px} (trayectoria del núcleo en el apilado de estrellas),
    {"circulo": [x, y, r]}, {"poligono": [[x, y], ...]} (cola), {"cono": [x, y, angulo_grados, largo, abertura_grados]}
    (cola desde el núcleo; ángulo 0 = hacia +x, 90 = hacia +y)."""
    import cv2
    if isinstance(excluir, str):         # el cliente puede mandarlo como texto JSON
        excluir = json.loads(excluir)
    if isinstance(excluir, dict):
        excluir = [excluir]
    m = np.zeros((H, W), np.uint8)
    for f in (excluir or []):
        if "segmento" in f:
            x0, y0, x1, y1 = [int(round(v)) for v in f["segmento"]]
            a = max(1, int(round(f.get("ancho", 200))))
            cv2.line(m, (x0, y0), (x1, y1), 1, a)
            cv2.circle(m, (x0, y0), max(1, a // 2), 1, -1)
            cv2.circle(m, (x1, y1), max(1, a // 2), 1, -1)
        elif "circulo" in f:
            x, y, r = f["circulo"]
            cv2.circle(m, (int(round(x)), int(round(y))), max(1, int(round(r))), 1, -1)
        elif "poligono" in f:
            cv2.fillPoly(m, [np.round(np.asarray(f["poligono"], np.float64)).astype(np.int32)], 1)
        elif "cono" in f:
            x, y, ang, largo, ab = [float(v) for v in f["cono"]]
            pts = [(x, y)] + [(x + largo * np.cos(np.radians(a)), y + largo * np.sin(np.radians(a)))
                              for a in np.linspace(ang - ab / 2, ang + ab / 2, 17)]
            cv2.fillPoly(m, [np.round(np.asarray(pts)).astype(np.int32)], 1)
        else:
            raise ValueError(f"forma de exclusión desconocida: {f}")
    return m.astype(bool)


def _polinomio_fuera_zona(q, zona, grado=2, celda=64):
    """Superficie polinómica por canal ajustada en celdas de cielo (percentil 40, poco peso de las estrellas) que no
    tocan la zona excluida, con rechazo asimétrico (+2,5σ / −4σ). Cálculo propio. Para cometas: la cola y la
    trayectoria no entran en el modelo."""
    q = np.asarray(q, dtype=np.float32)
    C, H, W = q.shape
    k = int(celda)
    h, w = H // k, W // k
    zc = zona[:h * k, :w * k].reshape(h, k, w, k).any(axis=(1, 3))

    asp = W / H

    def T(X, Y):
        t = [np.ones_like(X), X, Y]
        if grado == "radial":            # viñeteo sin flats: plano + r², r⁴, r⁶ desde el centro (Lemmon 27-nov, Canon)
            R2 = (X * asp) ** 2 + Y ** 2
            return np.stack(t + [R2, R2 * R2, R2 * R2 * R2], -1)
        if grado >= 2:
            t += [X * X, X * Y, Y * Y]
        if grado >= 3:
            t += [X ** 3, X * X * Y, X * Y * Y, Y ** 3]
        return np.stack(t, -1)

    yy, xx = np.mgrid[0:h, 0:w]
    Tc = T((xx + 0.5) / w - 0.5, (yy + 0.5) / h - 0.5)
    Yf, Xf = np.mgrid[0:H, 0:W].astype(np.float32)
    Tf = T((Xf + 0.5) / W - 0.5, (Yf + 0.5) / H - 0.5).astype(np.float32)
    del Xf, Yf
    out = np.array(q, copy=True)
    for c in range(C):
        a = q[c, :h * k, :w * k].reshape(h, k, w, k).transpose(0, 2, 1, 3).reshape(h, w, -1)
        cel = np.percentile(a, 40, axis=2)
        sel = ~zc & np.isfinite(cel)
        A, z = Tc[sel], cel[sel].astype(np.float64)
        keep = np.ones(len(z), bool)
        for _ in range(8):
            co, *_ = np.linalg.lstsq(A[keep], z[keep], rcond=None)
            r = z - A @ co
            s = 1.4826 * float(np.median(np.abs(r[keep] - np.median(r[keep])))) or 1e-12
            keep = (r < 2.5 * s) & (r > -4 * s)
        mod = Tf @ co.astype(np.float32)
        out[c] = q[c] - mod + np.float32(np.median(mod[::8, ::8]))
    return out


def _suave(x, r):
    k = max(1, int(round(r / 2)))
    return M._caja(M._caja(M._caja(x, k), k), k)


def _membrana(v, fijo, iteraciones=400):
    """Relleno armónico (igual que en Siril): los valores de 'v' en 'fijo' quedan; el resto, Laplace por Jacobi."""
    f = np.where(fijo, v, float(np.mean(v[fijo])) if fijo.any() else float(np.mean(v))).astype(np.float64)
    if fijo.all():
        return f
    for _ in range(int(iteraciones)):
        g = np.pad(f, 1, mode="edge")
        nuevo = 0.25 * (g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:])
        f = np.where(fijo, v, nuevo)
    return f


def _fondo_membrana(p, S=None, iteraciones=400, kappa=2.0, zona=None):
    """Fondo por membrana, sin muestras (el de Siril, 27 nov 2026): mediana por celdas; las celdas con objeto, estrellas
    o en la zona excluida se rellenan con Laplace apoyado en las de cielo; se suaviza, se lleva a píxel y se resta
    dejando el nivel del cielo. Sigue el viñeteo hasta las esquinas (las celdas de las esquinas son cielo y quedan
    fijas), cosa que un polinomio de grado bajo no hace (Lemmon SAS, 27-nov: anillo claro y esquinas negras)."""
    a = np.asarray(p, np.float32)
    C, Hh, Ww = a.shape
    S = int(S or max(8, min(Hh, Ww) // 64))
    gh, gw = Hh // S, Ww // S
    L = a.mean(axis=0)[:gh * S, :gw * S].reshape(gh, S, gw, S)
    cel = np.median(L.transpose(0, 2, 1, 3).reshape(gh, gw, S * S), axis=2)
    libre = (~zona[:gh * S, :gw * S].reshape(gh, S, gw, S).any(axis=(1, 3))) if zona is not None else np.ones_like(cel, bool)
    cielo = libre.copy()
    sup = _suave(cel.astype(np.float32), max(2, max(gh, gw) // 2)).astype(np.float64)
    for _ in range(6):
        d = cel - sup
        sg = 1.4826 * float(np.median(np.abs(d[cielo] - np.median(d[cielo]))))
        ex = ~(d < kappa * max(sg, 1e-12))
        g = np.pad(ex, 1)
        nuevo = ~(ex | g[:-2, 1:-1] | g[2:, 1:-1] | g[1:-1, :-2] | g[1:-1, 2:]) & libre
        if (nuevo == cielo).all():
            break
        cielo = nuevo
        sup = _membrana(cel, cielo, iteraciones)
    if cielo.mean() < 0.15:
        raise RuntimeError(f"Sólo un {100 * cielo.mean():.0f} % del campo es cielo: la membrana no tiene dónde apoyarse.")
    out = np.empty_like(a)
    yy = (np.arange(Hh) + 0.5) / S - 0.5
    xx = (np.arange(Ww) + 0.5) / S - 0.5
    y0 = np.clip(np.floor(yy).astype(int), 0, gh - 1); y1 = np.clip(y0 + 1, 0, gh - 1)
    x0 = np.clip(np.floor(xx).astype(int), 0, gw - 1); x1 = np.clip(x0 + 1, 0, gw - 1)
    fy = np.clip(yy - y0, 0, 1)[:, None].astype(np.float32)
    fx = np.clip(xx - x0, 0, 1)[None, :].astype(np.float32)
    for k in range(C):
        ck = np.median(a[k, :gh * S, :gw * S].reshape(gh, S, gw, S).transpose(0, 2, 1, 3).reshape(gh, gw, S * S), axis=2)
        fk = _suave(_membrana(ck, cielo, iteraciones).astype(np.float32), 2)
        fondo = ((1 - fy) * ((1 - fx) * fk[y0][:, x0] + fx * fk[y0][:, x1]) + fy * ((1 - fx) * fk[y1][:, x0] + fx * fk[y1][:, x1]))
        out[k] = a[k] - fondo + np.float32(np.median(ck[cielo]))
    return np.clip(out, 0, 1).astype(np.float32), {"celda_px": S, "cielo_pct": round(100.0 * float(cielo.mean()), 1)}


def _caja_np(x, k):
    """Media en caja (2k+1)² con bordes reflejados, numpy puro."""
    if k < 1:
        return x
    g = np.pad(np.asarray(x, np.float64), k, mode="reflect")
    c = np.cumsum(np.cumsum(g, 0), 1)
    c = np.pad(c, ((1, 0), (1, 0)))
    n = 2 * k + 1
    s = c[n:, n:] - c[:-n, n:] - c[n:, :-n] + c[:-n, :-n]
    return (s / (n * n)).astype(np.float32)


def _gauss_np(x, s):
    k = max(1, int(round(s)))
    return _caja_np(_caja_np(_caja_np(x, k), k), k)


def _rellenar_huecos(p, zona=None, b=8, kappa=4.0, area_min=12, area_max=6000, iteraciones=300):
    """Huecos oscuros compactos del cielo (sombra de una mota de polvo sin flats, el «hueco» de diagnosticoManchas): en
    la imagen binada b×b por mediana (sin estrellas) se buscan zonas por debajo de su entorno (paso alto de ~15 celdas)
    más de kappa σ, de area_min a area_max celdas y fuera de la zona excluida; dentro se rellena con membrana (Laplace)
    desde el borde, canal a canal, y se SUMA solo el déficit (suave), así las estrellas de dentro no cambian de forma.
    La señal real solo suma luz: un hueco más oscuro que el cielo de alrededor no es señal. Lemmon, 27-nov: mancha de
    −10 % del cielo y ~80 px de radio a la izquierda de la cola (en Siril y en SAS)."""
    a = np.asarray(p, np.float32)
    C, H, W = a.shape
    gh, gw = H // b, W // b
    cel = np.median(a[:, :gh * b, :gw * b].reshape(C, gh, b, gw, b).transpose(0, 1, 3, 2, 4).reshape(C, gh, gw, b * b), axis=3)
    L = _gauss_np(cel.mean(0), 1)
    alto = L - _gauss_np(L, 15)
    sg = 1.4826 * float(np.median(np.abs(alto - np.median(alto))))
    # entorno sin lo brillante (estrellas grandes, cola): con una media simple, el cielo junto a una estrella brillante
    # sale «por debajo de su entorno» y se tomaba por hueco (Lemmon, 27-nov: 21 huecos, casi todos anillos de estrellas)
    for _ in range(2):
        w = (alto < 2 * sg).astype(np.float32)
        bg = _gauss_np(L * w, 15) / np.maximum(_gauss_np(w, 15), 1e-3)
        alto = L - bg
        sg = 1.4826 * float(np.median(np.abs(alto - np.median(alto))))
    brillo = alto > 3 * sg
    for _ in range(4):
        g = np.pad(brillo, 1)
        brillo = brillo | g[:-2, 1:-1] | g[2:, 1:-1] | g[1:-1, :-2] | g[1:-1, 2:]
    malo = (alto < -kappa * max(sg, 1e-12)) & ~brillo
    if zona is not None:
        z = zona[:gh * b, :gw * b].reshape(gh, b, gw, b).any(axis=(1, 3))
        malo &= ~z
    # componentes conexas (4-vecinos) sin scipy ni cv2
    etiq = np.zeros((gh, gw), np.int32)
    huecos, n = [], 0
    ys, xs = np.nonzero(malo)
    for y0, x0 in zip(ys, xs):
        if etiq[y0, x0]:
            continue
        n += 1
        pila, pts = [(y0, x0)], []
        etiq[y0, x0] = n
        while pila:
            y, x = pila.pop()
            pts.append((y, x))
            for yy, xx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= yy < gh and 0 <= xx < gw and malo[yy, xx] and not etiq[yy, xx]:
                    etiq[yy, xx] = n
                    pila.append((yy, xx))
        if area_min <= len(pts) <= area_max:
            huecos.append((n, pts))
    info = {"huecos": [], "celda_px": b}
    if not huecos:
        return a.copy(), info
    m = np.isin(etiq, [k for k, _ in huecos])
    # agrandar 3 celdas: el borde de la sombra es suave y el umbral solo coge el centro
    for _ in range(3):
        g = np.pad(m, 1)
        m = m | g[:-2, 1:-1] | g[2:, 1:-1] | g[1:-1, :-2] | g[1:-1, 2:]
    fijo = ~m
    out = a.copy()
    yy = (np.arange(H) + 0.5) / b - 0.5
    xx = (np.arange(W) + 0.5) / b - 0.5
    y0 = np.clip(np.floor(yy).astype(int), 0, gh - 1); y1 = np.clip(y0 + 1, 0, gh - 1)
    x0 = np.clip(np.floor(xx).astype(int), 0, gw - 1); x1 = np.clip(x0 + 1, 0, gw - 1)
    fy = np.clip(yy - y0, 0, 1)[:, None].astype(np.float32)
    fx = np.clip(xx - x0, 0, 1)[None, :].astype(np.float32)
    for k in range(C):
        ck = _gauss_np(cel[k], 1)
        lleno = _membrana(ck, fijo, iteraciones)
        dfc = _gauss_np(np.clip(lleno - ck, 0, None) * m, 1.5)
        out[k] += ((1 - fy) * ((1 - fx) * dfc[y0][:, x0] + fx * dfc[y0][:, x1])
                   + fy * ((1 - fx) * dfc[y1][:, x0] + fx * dfc[y1][:, x1]))
    for k_, pts in huecos:
        pa = np.asarray(pts)
        cy, cx = pa.mean(0)
        prof = float(np.min(alto[pa[:, 0], pa[:, 1]]))
        cielo = float(np.median(L))
        info["huecos"].append({"centro_px": [int((cx + 0.5) * b), int((cy + 0.5) * b)],
                               "radio_px": int(b * np.sqrt(len(pts) / np.pi)),
                               "profundidad_pct_cielo": round(100 * prof / cielo, 1) if cielo > 0 else None})
    return np.clip(out, 0, 1).astype(np.float32), info


def _cola_en_modelo(base_p, q, zona):
    """Cuánto del objeto que hay en la zona excluida se lleva el modelo: el modelo (base − q) en la zona menos lo que
    predice una superficie de grado 2 ajustada al modelo fuera de la zona, sumado y dividido por la señal de la zona
    sobre el cielo. 0 = el modelo pasa por debajo de la cola sin seguirla; > 5 % = se come cola."""
    Lb, Lq = M.lum(base_p), M.lum(q)
    mod = M.binar(Lb - Lq, 8)
    z = M.binar(zona.astype(np.float32), 8) > 0.5
    h, w = mod.shape
    z = z[:h, :w]
    if z.sum() < 4 or (~z).sum() < 10:
        return None
    yy, xx = np.mgrid[0:h, 0:w]
    X, Y = xx / w - 0.5, yy / h - 0.5
    A = np.stack([np.ones_like(X), X, Y, X * X, X * Y, Y * Y], -1).astype(np.float64)
    co, *_ = np.linalg.lstsq(A[~z], mod[~z].astype(np.float64), rcond=None)
    exceso = mod[z] - A[z] @ co
    lb = M.binar(Lb, 8)[:h, :w]
    senal = lb[z] - float(np.median(lb[~z]))
    s = float(np.sum(np.clip(senal, 0, None)))
    return _r(100.0 * float(np.sum(np.clip(exceso, 0, None))) / s, 2) if s > 0 else None


def _planitud_gradiente(r, base, tipo):
    """Planitud de cada candidato como se verá estirado (debil.planitud sobre un estirado de vista): esquinas y bordes
    frente al cielo. En la comparativa de M31 (17 dic 2026) el gradiente elegido por Qwen3.8 y Qwen4 dejaba las esquinas
    +0,045–0,049 sobre el cielo en el estirado de vista (Sonnet 0,0095, Opus 0,025) y en la final salieron +0,11: el
    estirado multiplica lo que el gradiente_restante lineal no ve. Con objeto pequeño (galaxia, < 40 % del campo), si el
    recomendado no es plano y otro que no se lleva más objeto lo es (o deja ≤ 0,7 × su desvío), se recomienda ese."""
    try:
        for c in r["candidatos"]:
            pl = _debil.planitud_auto(_p(_cargar_candidato(c["id"])[0]))
            c["metricas"]["planitud_estirada"] = pl["peor"]["desvio"]
            c["metricas"]["planitud_zona"] = pl["peor"]["zona"]
        rec = next((c for c in r["candidatos"] if c["id"] == r.get("recomendado")), None)
        gal = bool(re.search(r"(?i)galax|c[uú]mulo", str(tipo or ""))) or base["objeto_campo_pct"] < 40
        if rec is None or not gal or rec["metricas"]["planitud_estirada"] <= _debil.PLANITUD_TOPE:
            return
        q0 = rec["metricas"].get("objeto_quitado_pct") or 0
        pool = [c for c in r["candidatos"] if (c["metricas"].get("objeto_quitado_pct") or 0) <= max(q0 + 2, 5)
                and (c["metricas"].get("copia_objeto") or 0) <= 0.5]
        # Sin no_cumple si hay alguno que lo cumpla todo: en M31 por el MCP (19 dic 2026) se recomendaba por planitud el
        # «fuera del halo + crominancia + cielo con máscara», marcado no_cumple por aplanar, y salía primero con su ✗.
        pool = [c for c in pool if not c.get("no_cumple")] or pool
        mejor = min(pool, key=lambda c: c["metricas"]["planitud_estirada"], default=None)
        if mejor is not None and mejor["id"] != rec["id"] and (
                mejor["metricas"]["planitud_estirada"] <= _debil.PLANITUD_TOPE
                or mejor["metricas"]["planitud_estirada"] <= 0.7 * rec["metricas"]["planitud_estirada"]):
            r["recomendado_antes_de_planitud"] = rec["id"]
            r["recomendado"] = mejor["id"]
            r["motivo"] = (f"Por planitud estirada: {rec['metodo']} deja {rec['metricas']['planitud_estirada']} en "
                           f"{rec['metricas']['planitud_zona']} (máx {_debil.PLANITUD_TOPE}); {mejor['metodo']} deja "
                           f"{mejor['metricas']['planitud_estirada']} sin llevarse más objeto"
                           + (" (OJO: tiene no_cumple; no hay otro más plano que lo cumpla todo)" if mejor.get("no_cumple") else "")
                           + ". Antes: " + str(r.get("motivo") or ""))
            rec = mejor
        if rec["metricas"]["planitud_estirada"] > _debil.PLANITUD_TOPE:
            r["AVISO_PLANITUD"] = (f"Ningún candidato deja el cielo plano al estirar: el recomendado deja "
                                   f"{rec['metricas']['planitud_estirada']} en {rec['metricas']['planitud_zona']} "
                                   f"(máx {_debil.PLANITUD_TOPE}). Encadena un segundo gradiente sobre el aplicado "
                                   "(gradienteCandidatos otra vez) o recorta el borde si la desviación está sólo allí.")
    except Exception as e:
        r.setdefault("errores", []).append(f"planitud estirada: {e}")


def gradienteCandidatos(ctx, vista=None, polinomio=(1, 2), rbf=True, usar_graxpert=True, muestras=120, tipo=None,
                        halo=True, halo_opciones=None, diagnostico=True, srgc=None, srgc_survey=None, cadenas=True,
                        usar_syqon=True, abe_excluir=True, excluir=None):
    """Paso 9 lineal: compara ABE (polinomio 1 y 2, y con RBF), GraXpert IA, SyQon DeepGradient (si está instalado y hay
    internet), el polinomio fuera del halo (+ crominancia), SRGC (si la vista tiene astrometría) y las cadenas con nuestro modelo del cielo con máscara o de
    bordes; mide y recomienda. La vista no cambia.
    excluir: zonas que el modelo no puede tocar (trayectoria y cola de un cometa; formas en _zona_excluida). Con ellas
    se añaden ABE con la zona fuera y un polinomio propio fuera de la zona, cada candidato lleva cola_en_modelo_pct y
    la recomendación se queda entre los que respetan la zona (27 nov 2026, cometa Lemmon)."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    if not M.lineal(p[:, ::8, ::8]):
        raise RuntimeError("La imagen no parece lineal (mediana > 0,05): el gradiente se corrige en lineal (Paso 9).")
    base = M.preparar_gradiente(p)
    if tipo:
        _PLANITUD["tipo"] = tipo
    zona = _zona_excluida(p.shape[1], p.shape[2], excluir) if excluir else None
    lista = [(f"ABE polinomio {int(g)}", "abe", {"degree": int(g), "samples": int(muestras), "rbf": False})
             for g in (polinomio or [])]
    if rbf:
        lista.append(("ABE polinomio 2 + RBF", "abe", {"degree": 2, "samples": int(muestras), "rbf": True}))
    if usar_graxpert:
        lista.append(("GraXpert IA", "graxpert", {"op": "background", "smoothing": 0.1}))
    # 14 nov 2026 (halo.py): objetos grandes y difusos cuya máscara se queda corta; la crominancia quita manchas de color
    # de escala media sin tocar la luminancia. Cálculo propio en numpy.
    if halo and p.shape[0] >= 3:
        op = dict(halo_opciones or {})
        lista.append(("Polinomio fuera del halo", "halo", {**op, "croma": False}, _halo_candidato))
        lista.append(("Polinomio fuera del halo + crominancia", "halo", {**op, "croma": True}, _halo_candidato))
    # SRGC (Survey Reference Gradient Correction de SASpro), como en el vídeo de Seti Astro: 500 muestras y exclusión
    # del 15 % (con el 50 % por defecto estropeaba el color de M31). Necesita astrometría e internet. Comparación del
    # 16 nov 2026: en M31 no se lleva nada de galaxia; en IC 1396 es, con el polinomio 1, lo único que no aplana la nebulosa.
    # Plano en las celdas más oscuras (cielo.plano_oscuras): para nebulosas o polvo que llenan el campo.
    lista.append(("Polinomio celdas oscuras", "oscuras", {"frac": 0.25}, _cielo.plano_oscuras))
    # 25 nov 2026: ABE con exclusión automática del objeto (vídeo de Seti Astro). En un campo sintético (nebulosa
    # gaussiana + gradiente) el polinomio 1 deja 0,10 del gradiente frente a 0,18 sin exclusión, y el 2 no se come nada
    # (sin exclusión, el 9 %). exclusion_mask de abe_run: True = zona donde SÍ se toman muestras (invertida, 0,38).
    if abe_excluir:
        for g in (polinomio or []):
            lista.append((f"ABE polinomio {int(g)} con exclusión del objeto", "abe_excluido",
                          {"degree": int(g), "samples": int(muestras)}, lambda q, **k: _abe_excluido(q, **k)[0]))
    if zona is not None:
        for g in (polinomio or []):
            lista.append((f"ABE polinomio {int(g)} con la zona excluida", "abe_zona",
                          {"degree": int(g), "samples": int(muestras)},
                          lambda q, **k: _abe_excluido(q, zona=zona, auto=False, **k)[0]))
            lista.append((f"ABE polinomio {int(g)} con la zona y el objeto excluidos", "abe_zona_auto",
                          {"degree": int(g), "samples": int(muestras)},
                          lambda q, **k: _abe_excluido(q, zona=zona, auto=True, **k)[0]))
        for g in (1, 2, "radial"):
            lista.append(((f"Polinomio {g}" if g != "radial" else "Viñeteo radial + plano") + " fuera de la zona (propio)",
                          "polinomio_zona", {"grado": g}, lambda q, **k: _polinomio_fuera_zona(q, zona, **k)))
        # membrana (Laplace) con la zona fuera: sigue el viñeteo hasta las esquinas sin muestras
        lista.append(("Fondo por membrana (Laplace) fuera de la zona (propio)", "membrana_zona", {},
                      lambda q, **k: _fondo_membrana(q, zona=zona)[0]))
        # membrana sobre el polinomio 2: sola, dentro de la zona rellena por Laplace y, como el viñeteo es una cúpula
        # (más claro en el centro) y Laplace no tiene máximos dentro, dejaba un pedestal bajo la cola (Lemmon SAS,
        # 27-nov: objeto_quitado −10,8 %). El polinomio quita la cúpula y la membrana sigue lo que queda hasta las esquinas.
        lista.append(("Polinomio 2 + membrana fuera de la zona (propio)", "membrana_zona", {"sobre": "polinomio 2"},
                      lambda q, **k: _fondo_membrana(_polinomio_fuera_zona(q, zona, grado=2), zona=zona)[0]))
        # y los huecos oscuros compactos (mota de polvo sin flats): sobre esa misma membrana y solos (para una imagen ya
        # corregida, p. ej. la unión lineal del cometa)
        lista.append(("Polinomio 2 + membrana + huecos oscuros rellenos (propio)", "membrana_zona", {"sobre": "polinomio 2", "huecos": True},
                      lambda q, **k: _rellenar_huecos(_fondo_membrana(_polinomio_fuera_zona(q, zona, grado=2), zona=zona)[0], zona)[0]))
        lista.append(("Solo huecos oscuros rellenos (propio)", "membrana_zona", {"huecos": True},
                      lambda q, **k: _rellenar_huecos(q, zona)[0]))
    omitidos = []
    if usar_syqon:
        if not _syqon.hay("deep-gradient"):
            omitidos.append("SyQon DeepGradient: SyQon Studio no está instalado.")
        elif (DATOS / "sin-internet").exists():
            omitidos.append("SyQon DeepGradient: necesita internet y la casilla Internet está desmarcada.")
        else:
            lista.append(("SyQon DeepGradient (necesita internet)", "syqon_gradiente", {}))
    usar_srgc = srgc
    if usar_srgc is None or usar_srgc:
        # SRGC coloca la referencia del survey con la astrometría: con la semilla de la captura (sin CRPIX ni
        # rotación) la pondría mal. Se resuelve antes (sólo cambia los metadatos, 3–4 s); si no se puede, se omite.
        resuelta, motivo_wcs = _estado_wcs(d)
        if not resuelta and srgc is None and _sas_al_menos(2, 3, 0):
            # 16 dic 2026: en SASpro 2.3.0 la resolución sin ventana tumbó el programa (ver _solver_sin_ventanita). Hasta
            # comprobarla, sólo se resuelve aquí si se pide SRGC expresamente (srgc=true).
            motivo_wcs += "; en SASpro 2.3 no se resuelve sola: srgc=true o resolverAstrometria antes"
        elif not resuelta:
            try:
                resolverAstrometria(ctx, vista=getattr(d, "uid", None) or _nombre(d))
                resuelta, motivo_wcs = _estado_wcs(d)
            except Exception as e:
                motivo_wcs = f"{motivo_wcs}; resolverAstrometria falló: {str(e)[:200]}"
        if not resuelta:
            omitidos.append(f"SRGC: la vista no tiene astrometría resuelta ({motivo_wcs}). Resuélvela con "
                            "resolverAstrometria y repite.")
            usar_srgc = False
        else:
            usar_srgc = True
    if usar_srgc:
        lista.append(("SRGC (referencia " + _srgc_survey(p, srgc_survey) + ", 500 muestras, exclusión 15 %)", "srgc",
                      {"survey": _srgc_survey(p, srgc_survey), "degree": 1, "work_long_side": 1024, "samples": 500,
                       "exclude": 15}))
    r = _comparar(ctx, d, "gradiente", lista, lambda q: M.medir_gradiente(base, q))
    if omitidos:
        r.setdefault("omitidos", []).extend(omitidos)
    if _HALO_CACHE:
        r["halo"] = next(iter(_HALO_CACHE.values()))[2]
        _HALO_CACHE.clear()
    if usar_srgc and not any(c["proceso"] == "srgc" for c in r["candidatos"]):
        r["errores"].append("SRGC no se pudo probar (¿sin internet o sin astrometría válida?).")
    # Cadenas con nuestro modelo del cielo con máscara / de bordes (cielo.py) sobre los candidatos que respetan el
    # objeto. En M31 empataron con el ganador de PixInsight; en una nebulosa que llena el campo aplanan, y entonces el
    # freno de aplanado (medidas.aplanado_gradiente) las saca de la recomendación.
    if cadenas and r["candidatos"]:
        try:
            masc, ncc, ntot = _cielo.mascara_cielo(M.binar(M.lum(p), _cielo.B))
            r["cielo_cajas"] = f"{ncc} de {ntot} cajas de cielo"
            fuentes = [("Polinomio fuera del halo + crominancia", False), ("ABE polinomio 1", False), ("SRGC", True),
                       ("SRGC", "bordes+mascara"), ("SRGC", "oscuras")]
            n = len(lista)
            for prefijo, bordes in fuentes:
                c0 = next((c for c in r["candidatos"] if c["metodo"].startswith(prefijo)), None)
                if c0 is None:
                    continue
                n += 1
                t0 = time.perf_counter()
                q0 = _p(_cargar_candidato(c0["id"])[0])
                if bordes == "oscuras":      # SRGC + plano en celdas oscuras: lo más cercano a SRGC con algo menos de desnivel
                    q, nombre = _cielo.plano_oscuras(q0), c0["metodo"].split(" (")[0] + " + polinomio celdas oscuras"
                elif bordes == "bordes+mascara":   # equivalente SAS del ganador de PixInsight en M31 (MGC + bordes + cielo con máscara)
                    q = _cielo.corregir(_cielo.corregir(q0, masc, bordes=True), masc, bordes=False)
                    nombre = c0["metodo"].split(" (")[0] + " + bordes + cielo con máscara"
                else:
                    q = _cielo.corregir(q0, masc, bordes=bordes)
                    nombre = c0["metodo"].split(" (")[0] + (" + bordes" if bordes else " + cielo con máscara")
                m = M.medir_gradiente(base, q)
                cid = _guardar_candidato("gradiente", n, _a_sas(q, d.image),
                                         {"nombre": nombre, "proceso": "cielo.py", "preset": {"sobre": c0["id"], "bordes": bordes},
                                          "huella_base": M.huella(d.image), "uid": getattr(d, "uid", None), "metricas": m})
                r["candidatos"].append({"id": cid, "metodo": nombre, "proceso": "cielo.py",
                                        "preset": {"sobre": c0["id"], "bordes": bordes}, "metricas": m,
                                        "segundos": _r(time.perf_counter() - t0, 1)})
        except Exception as e:
            r["errores"].append(f"cadenas con el modelo del cielo: {e}")
    respetan = None
    if zona is not None:
        for c in r["candidatos"]:
            try:
                c["metricas"]["cola_en_modelo_pct"] = _cola_en_modelo(p, _p(_cargar_candidato(c["id"])[0]), zona)
            except Exception as e:
                c["metricas"]["cola_en_modelo_pct"] = None
                r["errores"].append(f"cola_en_modelo de {c['metodo']}: {e}")
        r["zona_excluida_pct"] = _r(100.0 * float(zona.mean()), 1)
        respetan = [c for c in r["candidatos"] if c["proceso"] in ("abe_zona", "abe_zona_auto", "polinomio_zona", "membrana_zona")
                    and (c["metricas"].get("cola_en_modelo_pct") or 0) <= 3]  # GraXpert con 3,6 % tenía la cola en el modelo (Lemmon Siril, 27-nov)
        # nunca uno que deja más gradiente que la imagen sin tocar (> 1), si hay otro: en las estrellas del Lemmon
        # (27-nov) salía el ABE 1 con 1,94 porque el ABE 2 (0,50) se llevaba un 3,1 % «del objeto» (cometa corrido)
        respetan = [c for c in respetan if (c["metricas"].get("gradiente_restante") or 9) <= 1] or respetan
        # y las esquinas: el plano corregido dejaba las de abajo negras (Lemmon SAS, 27-nov). Solo los que dejan la peor
        # esquina cerca de la mejor (≤ 1,5 × la mejor o ≤ 0,25 de la original).
        er = [c["metricas"].get("esquinas_restante") for c in respetan if c["metricas"].get("esquinas_restante") is not None]
        if er:
            tope_e = max(0.25, 1.5 * min(er))
            respetan = [c for c in respetan if (c["metricas"].get("esquinas_restante") or 9) <= tope_e] or respetan
    r["recomendado"], r["criterio"], r["motivo"] = M.elegir_gradiente(respetan or r["candidatos"],
                                                                      base["objeto_campo_pct"], tipo)
    if respetan:
        r["motivo"] = "Entre los que respetan la zona excluida (cola_en_modelo ≤ 5 %): " + str(r["motivo"])
    # Qué es cada mancha que queda en la recomendada: canal, exceso o hueco, si sigue al objeto, y veredicto.
    if diagnostico and r["recomendado"] and p.shape[0] >= 3:
        try:
            r["diagnostico_manchas"] = _halo.diagnosticar(_p(_cargar_candidato(r["recomendado"])[0]))
            # Si las manchas que deja son artefactos de color y la crominancia es segura, se recomienda esa.
            tope = M.tope_gradiente(base["objeto_campo_pct"], tipo)[1]
            # Con zona excluida, el cambio solo entre los que la respetan y sin dejar más gradiente que el elegido: en el
            # Lemmon (27-nov) se iba al «fuera del halo + crominancia», con 1,73 de gradiente restante (peor que sin tocar).
            g0 = next((c["metricas"].get("gradiente_restante") for c in r["candidatos"] if c["id"] == r["recomendado"]), None)
            pool = [c for c in (respetan or r["candidatos"])
                    if g0 is None or (c["metricas"].get("gradiente_restante") or 9) <= max(1.0, 1.5 * g0)]
            # Ni los que el freno de aplanado sacó de la recomendación (nebulosa que llena el campo): el cambio elige
            # ahora el «+ crominancia» que deja mejor cielo, y su cadena con el cielo con máscara aplana esas nebulosas.
            ext = M.tope_gradiente(base["objeto_campo_pct"], tipo)[0]
            gal = bool(re.search(r"(?i)galax", str(tipo or "")))
            fuera = set(M.aplanado_gradiente(pool, ext and not gal))
            pool = [c for c in pool if c["id"] not in fuera] or pool
            cambio = _halo.preferir_por_diagnostico(r["diagnostico_manchas"], pool, r["recomendado"], tope)
            if cambio:
                r["recomendado_por_medidas"] = r["recomendado"]
                r["diagnostico_manchas_por_medidas"] = r["diagnostico_manchas"]
                r["recomendado"], r["motivo"] = cambio[0], cambio[1] + " Por medidas era " + r["motivo"]
                r["diagnostico_manchas"] = _halo.diagnosticar(_p(_cargar_candidato(r["recomendado"])[0]))
        except Exception as e:
            r["errores"].append(f"diagnóstico de manchas: {e}")
    _planitud_gradiente(r, base, tipo)
    r["objeto_campo_pct"] = _r(base["objeto_campo_pct"], 1)
    r["leyenda"] = ("copia_objeto: cuánto se parece el modelo al objeto (cerca de 0 = limpio; > 0,5 se come el objeto). "
                    "objeto_quitado_pct: % de la señal del objeto que se lleva el modelo. gradiente_restante: fracción "
                    "del gradiente del cielo que queda (menor = más plano). La vista NO ha cambiado: aplicarCandidato(id).")
    if base["objeto_campo_pct"] > 40:
        r["aviso_campo"] = (f"El objeto ocupa el {round(base['objeto_campo_pct'])} % del campo: gradiente_restante es "
                            "orientativo. Decide con previa y estadisticas(bordes).")
    # Rafael (16 nov 2026): revisar bien los recortes antes del gradiente. Con varios masters alineados, si esta vista no
    # sale de unos que pasaron revisarRecorte, aviso fuerte (las franjas de cobertura parcial tuercen el modelo).
    try:
        import multicapa
        rv = multicapa.recorte_revisado(multicapa._fuente(ctx, d))
        rv_ok = rv
        if rv is False:
            r["AVISO_RECORTE"] = ("¡ANTES DEL GRADIENTE, revisarRecorte! Esta vista viene de masters alineados sin el recorte "
                                  "revisado: las franjas de los bordes con menos subs tuercen el modelo (IC 1396: esquina "
                                  "cian). Haz revisarRecorte(ficheros de los alineados) y usa los *_rec.")
            r["recomendado"] = None
            r["motivo"] = "Sin recomendación hasta revisar el recorte (AVISO_RECORTE). " + str(r.get("motivo") or "")
        # Y sin alineación (un master de una noche, Hα de LBN 788, 11 dic 2026): si los bordes se apartan, tampoco.
        if rv_ok is not True and r.get("recomendado") is not None:
            malos = M.bordes_sin_recortar(M.lum(p))
            if malos:
                r["AVISO_RECORTE"] = ("¡ANTES DEL GRADIENTE, recorta los bordes! Franjas de borde que se apartan del interior "
                                      f"(σ por píxel, 8 px): {malos}. Entran en el modelo y al estirar salen bandas (Hα de LBN 788). "
                                      "Recorta (revisarRecorte con el master, o recortarVista) y vuelve a comparar.")
                r["bordes_sin_recortar"] = malos
                r["recomendado"] = None
                r["motivo"] = "Sin recomendación hasta recortar los bordes (AVISO_RECORTE). " + str(r.get("motivo") or "")
    except Exception:
        pass
    if r.get("AVISO_RECORTE"):
        _marcar_candidatos(r, aviso_recorte=r["AVISO_RECORTE"])
    return _galeria(r, p, "modelo")


def diagnosticoManchas(ctx, vista=None, escala=1.1, umbral=0.1, zonas=4):
    """Qué es cada mancha que queda en el cielo de una vista en color: R, G, B en % del cielo de cada canal, exceso o
    hueco, distancia al objeto y simetría, y veredicto. La señal real sólo suma luz: un hueco o una mancha en un solo
    canal es un artefacto. No cambia nada."""
    p = _p(_doc(ctx, vista).image)
    if p.shape[0] < 3:
        raise RuntimeError("hace falta una imagen en color")
    r = _halo.diagnosticar(p, escala=float(escala), umbral=float(umbral), zonas=int(zonas))
    r["vista"] = _nombre(_doc(ctx, vista))
    return r


def _estirado_mtf(p, mediana=0.2, enlazado=True):
    """Estirado propio: punto negro a mediana − 2,8 MAD y tonos medios que llevan la mediana a 'mediana' (como el STF
    de las previas). Exacto y repetible; sirve de referencia cuando el estadístico de SASpro no llega a su objetivo."""
    return M.autoestirar(p, objetivo=float(mediana), enlazado=bool(enlazado))


def _estirado_sas_directo(p, mediana=0.2, enlazado=True):
    """Estirado estadístico de SASpro llamando a su función (imageops.stretch.stretch_color_image / stretch_mono_image)
    sin el comando sin ventana, que en 1.24.2 deja algunas imágenes negras a mediana 0,2–0,3."""
    import inspect
    from setiastro.saspro.imageops import stretch as S
    a = np.ascontiguousarray(np.moveaxis(p, 0, -1) if p.shape[0] == 3 else p[0]).astype(np.float32)
    fn = S.stretch_color_image if a.ndim == 3 else S.stretch_mono_image
    kw = {"linked": bool(enlazado), "normalize": False, "apply_curves": False, "curves_boost": 0.0,
          "blackpoint_sigma": 5.0, "no_black_clip": False, "hdr_compress": False}
    acepta = inspect.signature(fn).parameters
    kw = {k: v for k, v in kw.items() if k in acepta}
    out = fn(a, float(mediana), **kw) if "target_median" not in acepta else fn(a, target_median=float(mediana), **kw)
    out = np.asarray(out[0] if isinstance(out, tuple) else out, dtype=np.float32)
    return np.clip(np.moveaxis(out, -1, 0) if out.ndim == 3 else out[None], 0, 1)


LOCALES = {"estirado_mtf": _estirado_mtf, "estirado_sas_directo": _estirado_sas_directo,
           # RC Astro: el cálculo va en rc-astro sobre una copia, así que en las comparaciones no toca la vista
           "rc_bxt": lambda p, **op: _rc.correr(p, "bxt", **op),
           "rc_nxt": lambda p, **op: _rc.correr(p, "nxt", **op),
           # SyQon Studio (syqon-cli, syqon.py): también sobre una copia (22 nov 2026)
           "syqon_gradiente": lambda p, **op: _syqon.gradiente(p)["salida"],
           "syqon_prism": lambda p, **op: _syqon.ruido(p)["salida"],
           "syqon_parallax": lambda p, **op: _syqon.parallax(p, **op)["salida"],
           # Hiperbólico en luminancia que conserva el color (hiperbolico.py, 22 nov 2026)
           "hiperbolico": lambda p, **op: _hip.estirar(p, **op)[0],
           # GHS al fallo por pasadas cortas (ghs.py, port del de Siril; 14 dic 2026, LBN 788)
           "ghs_fallo": lambda p, **op: _ghs.al_fallo(p, **op)[0]}


# Cielo objetivo y límite de ruido del cielo (ruido / cielo) por tipo de objeto, como en Siril (pasos.py, TIPOS)
TIPOS_ESTIRADO = {"galaxia": (0.07, 0.12), "nebulosa": (0.10, 0.15), "cumulo": (0.10, 0.15),
                  "nebulosa_oscura": (0.12, 0.20)}


def estirarCandidatos(ctx, vista=None, medianas=(0.15, 0.2), ghs=True, propio=True, hiperbolico=True, senal_max=0.25,
                      forzar=False, calibrado=None, hiperbolico_cielos=None, ghs_fallo=True, tipo=None,
                      ghs_fracciones=None, sigmas_negro=None):
    """Paso NL1: estirado estadístico de SASpro (enlazado y por canal, varias medianas), GHS, un estirado MTF propio y el
    hiperbólico en luminancia que conserva el color (cielo 0,10 y 0,12),
    medidos con los criterios de la ficha: cielo, ruido relativo, recortes en negro y en blanco. La vista no cambia.
    Un estirado estadístico que no llega a su mediana objetivo se descarta (en SASpro 1.24.2 algunas medianas dejan la
    imagen casi negra). Con el color ya calibrado (calibrado=None: lo sabe si calibrarColor o calibrarColorEspectral se
    aplicaron a una imagen de este tamaño), los estirados por canal no cumplen: cada canal por su cuenta deshace la
    calibración (prueba IC 405, 30 nov 2026: estrellas verdes y nebulosa cian)."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    if not M.lineal(p[:, ::8, ::8]):
        raise RuntimeError("La imagen ya parece estirada (mediana > 0,05).")
    if calibrado is None:
        calibrado = p.shape[0] == 3 and _COLOR_REF.get("forma") == tuple(np.shape(p)[1:])
    calibrado = bool(calibrado) and p.shape[0] == 3
    if not forzar:
        _exigir_ruido_lineal("ruidoCandidatos")
    lista = []
    # SASpro 1.24.5: el estirado estadístico sin ventana ya llega a su mediana si se pasa normalize=False (con Normalize
    # reescala para que el máximo sea 1) y acepta el punto negro; antes dejaba la imagen casi negra o se pasaba.
    nuevo = _sas_al_menos(1, 24, 5)
    extra = {"normalize": False, "no_black_clip": False, "blackpoint_sigma": 5.0} if nuevo else {}
    for m in medianas or []:
        lista.append((f"estirado estadístico enlazado {m}", "stat_stretch", {"target_median": float(m), "linked": True, **extra}))
        if p.shape[0] == 3:
            lista.append((f"estirado estadístico por canal {m}", "stat_stretch",
                          {"target_median": float(m), "linked": False, **extra}))
        if propio:
            lista.append((f"estirado MTF propio enlazado {m}", "estirado_mtf", {"mediana": float(m), "enlazado": True}))
            lista.append((f"estadístico de SASpro, función directa, enlazado {m}", "estirado_sas_directo",
                          {"mediana": float(m), "enlazado": True}))
    # 25 nov 2026 (opciones del estadístico desde 1.24.5, las mismas de su CLI de 1.24.8): en luminancia conservando
    # el color (luma_only, mezcla 0,6) y con compresión de altas luces (núcleos de galaxia, estrellas gordas).
    if nuevo and p.shape[0] == 3 and medianas:
        m1 = float(min(medianas))
        lista.append((f"estirado estadístico en luminancia, color conservado {m1:g}", "stat_stretch",
                      {"target_median": m1, "linked": True, **extra, "luma_only": True, "luma_mode": "rec709",
                       "luma_blend": 0.6}))
        lista.append((f"estirado estadístico enlazado {m1:g} + compresión de altas luces", "stat_stretch",
                      {"target_median": m1, "linked": True, **extra, "hdr_compress": True, "hdr_amount": 0.15,
                       "hdr_knee": 0.75}))
    # 14 dic 2026 (vídeo de Seti Astro, Embrión y Calavera): punto negro más alto (σ 3–4 en vez de 5) para dar contraste
    # al polvo oscuro; el recorte lo vigila la medida de siempre (cero_pct)
    if isinstance(sigmas_negro, str):
        sigmas_negro = json.loads(sigmas_negro)
    if nuevo and sigmas_negro and medianas:
        for m in medianas:
            for sg in sigmas_negro:
                lista.append((f"estirado estadístico enlazado {m} con punto negro a {float(sg):g} σ", "stat_stretch",
                              {"target_median": float(m), "linked": True, **extra, "blackpoint_sigma": float(sg)}))
    if ghs:
        c = M.cielo(p)
        sp = float(c["cielo"])
        lista.append(("GHS (pivote en el cielo)", "ghs", {"alpha": 6.0, "beta": 1.5, "gamma": 1.0,
                                                          "pivot": min(max(sp, 0.0), 0.5), "lp": 0.0, "hp": 0.0}))
    if ghs_fallo:
        # 14 dic 2026 (LBN 788, Rafael: «haces GHS al fallo como en PixInsight?»): el de la ficha, por pasadas cortas
        # hasta que el ruido del cielo pasa del límite del tipo o recorta (port de _ghs_al_fallo de Siril)
        cl, rl = TIPOS_ESTIRADO.get(str(tipo or "nebulosa"), TIPOS_ESTIRADO["nebulosa"])
        # 14 dic 2026 (Rafael: «prueba estirando un poco menos»): el mismo GHS parando antes, a una fracción del límite
        # de ruido (como el GHS suave 0,6 y medio 0,8 de Siril)
        if isinstance(ghs_fracciones, str):
            ghs_fracciones = json.loads(ghs_fracciones)
        if isinstance(ghs_fracciones, (int, float)):
            ghs_fracciones = [ghs_fracciones]
        for fr in [float(x) for x in (ghs_fracciones or (1.0,))]:
            nom = "GHS al fallo" if fr >= 1.0 else f"GHS parando al {int(round(fr * 100))} % del límite de ruido"
            lista.append((f"{nom} en luminancia (cielo {cl}, ruido ≤ {rl * fr:.3g})", "ghs_fallo",
                          {"cielo": cl, "ruido": round(rl * fr, 4), "modo": "luminancia"}))
        if p.shape[0] == 3 and 1.0 in [float(x) for x in (ghs_fracciones or (1.0,))]:
            lista.append((f"GHS al fallo enlazado, misma curva en R, G y B (cielo {cl}, ruido ≤ {rl})", "ghs_fallo",
                          {"cielo": cl, "ruido": rl, "modo": "enlazado"}))
    if hiperbolico:
        # 13-dic (LBN 788): Rafael pidió el hiperbólico "un poco más estirado": cielos a elegir
        if isinstance(hiperbolico_cielos, str):   # un cliente con el esquema viejo lo manda como texto
            hiperbolico_cielos = json.loads(hiperbolico_cielos)
        if isinstance(hiperbolico_cielos, (int, float)):
            hiperbolico_cielos = [hiperbolico_cielos]
        for cl in [float(c) for c in (hiperbolico_cielos or (0.10, 0.12))]:
            lista.append((f"hiperbólico en luminancia, color conservado (cielo {cl})", "hiperbolico",
                          {"cielo": cl, "proteccion": 1.5, "color": 1.0}))
        # 27-nov (Lemmon): con rodilla de luces antes de recortar, la coma no queda en una meseta a 1,0
        lista.append(("hiperbólico con rodilla de luces desde 0,8 (cielo 0.1, sin recortar núcleos)", "hiperbolico",
                      {"cielo": 0.10, "proteccion": 1.5, "color": 1.0, "rodilla": 0.8}))

    def medir(q):
        m = M.cielo(q)
        cp = M.cielo_por_canal(q, m["_celdas"])
        r = M.sin_privado(m)
        if len(cp) == 3:
            r["dominante_cielo"] = _r(max(cp) - min(cp), 4)
        r["mediana_senal"] = _mediana_senal(M.lum(q), float(m["cielo"]), float(m["ruido"]))
        if galaxia and len(cp) == 3:
            z = M.dominante_zonas(q[:, ::2, ::2])
            if z:
                r["dominante_zonas_pct"] = z["max_pct"]
                r["_zona_color"] = f"{z['zona']}, {z['canal_alto']} alto"
        return r

    galaxia = str(tipo or "").lower().startswith("galax")
    r = _comparar(ctx, d, "estirado", lista, medir)
    buenos = []
    for x in r["candidatos"]:
        med, obj = x["metricas"].get("mediana") or 0, (x.get("preset") or {}).get("target_median")
        # Con 1.24.5 el estadístico debe caer en su mediana: se descarta si se desvía más de un 20 %.
        tol = 0.2 if nuevo else 0.5
        if med < 0.02 or (obj and abs(med - obj) > tol * obj):
            r["errores"].append(f"{x['metodo']}: no estira (mediana {med}"
                                + (f", objetivo {obj}" if obj else "") + "); descartado.")
        else:
            buenos.append(x)
    r["candidatos"] = buenos

    def nota(x):
        m = x["metricas"]
        castigo = 0.0
        castigo += max(0.0, (m["cero_pct"] or 0) - 0.05) * 10
        castigo += max(0.0, (m["alto_pct"] or 0) - 0.5) * 5
        castigo += abs((m["cielo"] or 0) - 0.12) * 5
        castigo += (m.get("dominante_cielo") or 0) * 20
        # Techo de la señal (23 nov 2026): por encima de senal_max, castigo grande y proporcional; si todos lo superan,
        # gana el que la deja más baja.
        ms = m.get("mediana_senal")
        if ms is not None and ms > senal_max:
            castigo += 10 + 20 * (ms - senal_max)
        if calibrado and _por_canal(x):
            castigo += 50
        return castigo

    def _por_canal(x):
        return (x.get("preset") or {}).get("linked") is False

    for x in r["candidatos"]:
        ms = x["metricas"].get("mediana_senal")
        x["no_cumple"] = [f"señal demasiado arriba: mediana de la señal {ms} > {senal_max}"] if ms is not None and ms > senal_max else []
        if calibrado and _por_canal(x):
            x["no_cumple"].append("deshace la calibración de color (cada canal por su cuenta): con el color calibrado, "
                                  "estirado enlazado")

    if r["candidatos"]:
        mejor = min(r["candidatos"], key=nota)
        r["recomendado"] = mejor["id"]
        m = mejor["metricas"]
        r["motivo"] = (f"{mejor['metodo']}: cielo {m['cielo']}, ruido relativo {m['ruido_rel']}, "
                       f"{m['cero_pct']} % a negro, {m['alto_pct']} % por encima de 0,95.")
        dz = m.get("dominante_zonas_pct")
        if dz is not None and dz > DOMINANTE_ZONAS_MAX:
            # M31 (17 dic 2026): cielo lineal neutro en las celdas más oscuras pero con restos de color de 1e-5 por zonas;
            # el estirado al fallo los multiplica (Sonnet violeta 22 %, Opus naranja 67 %). Ningún estirado lo arregla.
            r["aviso_color_cielo"] = (
                f"Estirado, el cielo sale teñido por zonas: {dz} % entre canales ({m.get('_zona_color')}); en una galaxia "
                f"el cielo debe quedar neutro (< {DOMINANTE_ZONAS_MAX:g} %). Viene de la lineal: no estires todavía; vuelve "
                "a gradienteCandidatos (con diagnostico) y aplica «Polinomio fuera del halo + crominancia» (o su cadena "
                "con el cielo con máscara), y repite estirarCandidatos.")
    for x in r["candidatos"]:
        x["metricas"].pop("_zona_color", None)
    r["leyenda"] = ("cielo: nivel del fondo (la ficha pide ~0,08–0,15). ruido_rel: ruido / cielo. cero_pct y alto_pct: "
                    "recortes. dominante_cielo: diferencia entre canales en el cielo. La vista NO ha cambiado.")
    r["color_calibrado"] = calibrado
    return _galeria(r, p)


DOMINANTE_ZONAS_MAX = 12.0   # % entre canales en el cielo por zonas, galaxias (M31 SAS v1 aprobada: 7,9; Sonnet 22–44)
RESIDUAL_MAX = 2.0     # residual_estructura: ~1–2 solo ruido (como en PixInsight)
SNR_DEBIL = 8.0        # SNR del objeto por debajo: capa débil (OIII/SII/Hβ de IC 1396: 2,7–4,6; Hα 39)


def ruidoCandidatos(ctx, vista=None, fuerzas=None, usar_graxpert=False, usar_nxt=None, nxt_fuerzas=None, syqon=None,
                    dobles=None, ai5=None):
    """Pasos L14/NL6: Cosmic Clarity denoise a varias fuerzas, NoiseXTerminator (RC Astro, si está), GraXpert denoise y
    SyQon Prism Essential (solo lineal, si está) frente a no hacer nada: ruido del cielo y detalle que se pierde. Gana el
    que MÁS ruido quita perdiendo < 10 % del detalle (regla de Rafael, 25 nov 2026), sin dejar el fondo muerto. La vista
    no cambia."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    lineal = M.lineal(p[:, ::8, ::8])
    if fuerzas is None:                     # en no lineal, más suave (como en Siril)
        fuerzas = (0.3, 0.5, 0.7) if lineal else (0.15, 0.25, 0.35)
    # Rafael (25 nov 2026): mejor dos pasadas de 0,5 o 0,7 que una de 0,9 (y en Siril/PixInsight ya se probaba 0,3×2, 0,5×2).
    if dobles is None:
        dobles = (0.5, 0.7) if lineal else (0.25,)
    c0 = M.cielo(p)
    z = M.zonas_objeto_cielo(p)
    L0 = M.lum(p)
    # Detalle (como en Siril, 10 nov 2026): energía de 2–8 px en la parte brillante del objeto. La medida de 1–4 px en
    # toda la imagen contaba el ruido como detalle y cualquier denoise «perdía» un 30–70 % (M31 en SASpro, 13 nov).
    zb = M.zona_brillante(L0, z)
    cpx = z["cielo_px"]
    e0 = M.energia_brillante(L0, zb, cpx) if zb is not None else None
    # por qué no se mide (para el informe: zona, contraste con el cielo o señal pegada al ruido)
    sin_detalle = (None if e0 is not None else
                   f"no hay zona brillante del objeto ≥ 2000 px sin estrellas (objeto {int(z['obj_px'].sum())} px)")
    if e0 is not None and e0 <= 0:
        sin_detalle = "la energía de 2–8 px de la zona brillante no supera la del cielo"
        e0 = None
    # Capas débiles (OIII, SII, Hβ de dual band; IC 1396, 14 nov 2026): si el detalle de la zona brillante apenas sobresale
    # del ruido del cielo en la misma escala, la «pérdida» es sobre todo ruido quitado y no se aplicaba ningún denoise
    # (35–73 %): la paleta salía granulosa. Entonces no se mide y se recomienda la pasada moderada (como en Siril).
    if e0 is not None and cpx.any() and e0 < 0.5 * M.energia_brillante(L0, cpx):
        sin_detalle = (f"el detalle de 2–8 px de la zona brillante ({e0:.3g}, ya sin el ruido) es menos de la mitad del "
                       f"ruido del cielo en esa escala ({M.energia_brillante(L0, cpx):.3g})")
        e0 = None
    # Capa débil por SNR (25 nov 2026, IC 1396 Natural en SAS): OIII, SII, Hβ (SNR 2,7–4,6) salían del denoise con ~70 %
    # de su ruido, la paleta nacía con grano 0,048 (Rafael 0,029) y el cielo no podía bajar de 0,031. La receta de Rafael:
    # NXT 0,75–0,8 en esas capas. Se detecta por SNR del objeto y se recomienda la limpieza que deja un 25–35 % del ruido.
    snr = None
    if lineal and c0["ruido"] > 0:
        # sin zona de objeto detectable (capa casi vacía): el percentil 95 hace de objeto
        sen = float(np.median(L0[z["obj_px"]])) if z["obj_px"].any() else float(np.percentile(L0[::4, ::4], 95))
        snr = (sen - float(c0["cielo"])) / float(c0["ruido"])
    debil = lineal and snr is not None and snr < SNR_DEBIL
    lista = [(f"Cosmic Clarity denoise {f}", "cosmic_clarity",
              {"mode": "denoise", "denoise_luma": float(f), "denoise_color": float(f), "create_new_view": False,
               "gpu": True}) for f in fuerzas or []]
    lista += [(f"Cosmic Clarity denoise {f} ×2 pasadas", "cosmic_clarity",
               {"mode": "denoise", "denoise_luma": float(f), "denoise_color": float(f), "create_new_view": False,
                "gpu": True, "_pasadas": 2}) for f in dobles or []]
    # Cosmic Clarity 5 (SASpro ≥ 2.3 con licencia): valores por defecto de la prueba del 16 dic 2026 (AI5_DENOISE_*).
    l5, aviso_ai5 = _ai5_lista("denoise", {"mode": "denoise"}, ai5,
                               AI5_DENOISE_LINEAL if lineal else AI5_DENOISE_ESTIRADA)
    lista += l5
    if usar_nxt is None:
        usar_nxt = _rc.hay("nxt")
    if usar_nxt:
        if nxt_fuerzas is None:
            nxt_fuerzas = ((0.3, 0.5, 0.7) + ((0.8,) if debil else ())) if lineal else (0.3, 0.5)
        lista += [(f"NoiseXTerminator {f:g}", "rc_nxt", {"denoise": float(f)}) for f in nxt_fuerzas]
        lista += [(f"NoiseXTerminator {f:g} ×2 pasadas", "rc_nxt", {"denoise": float(f), "_pasadas": 2})
                  for f in (dobles if lineal else (0.3,)) or []]
    # Denoise fuerte solo en el cielo (como «NXT solo en zonas de poca señal» de PixInsight): la fuerza más alta de Cosmic
    # Clarity a través de la máscara de cielo (25 nov 2026).
    if fuerzas:
        fmax = float(max(fuerzas))
        lista.append((f"Cosmic Clarity denoise {fmax:g} solo en el cielo (máscara)", "cosmic_clarity",
                      {"mode": "denoise", "denoise_luma": fmax, "denoise_color": fmax, "create_new_view": False,
                       "gpu": True, "_mascara": {"tipo": "cielo", "gamma": 1.0, "suavizar": 4}}))
    if usar_graxpert:
        lista.append(("GraXpert denoise 0,5", "graxpert", {"op": "denoise", "strength": 0.5}))
    # SyQon Prism Essential (22 nov 2026): solo lineal (en no lineal syqon-cli da código 2).
    if syqon is None:
        syqon = lineal and _syqon.hay("prism-essential")
    omitidos = ["SyQon Prism Essential: solo admite imagen lineal."] if syqon and not lineal else []
    if syqon and lineal:
        lista.append(("SyQon Prism Essential", "syqon_prism", {}))

    def medir(q):
        c = M.cielo(q)
        L = M.lum(q)
        e1 = M.energia_brillante(L, zb, cpx) if zb is not None else None
        perd = max(0.0, 100.0 * (1.0 - e1 / e0)) if e0 and e1 is not None else None
        re_ = M.residual_estructura(L0, L)
        re_obj = M.residual_estructura(L0, L, zona=z["obj_px"]) if z["obj_px"].any() else None
        return {"ruido_rel": c["ruido_rel"], "ruido_vs_antes": _r(c["ruido"] / max(c0["ruido"], 1e-9), 3),
                "detalle_perdido_pct": _r(perd, 1), "residual_estructura": _r(re_, 2),
                "residual_estructura_objeto": _r(re_obj, 2), "cielo": c["cielo"], **M.recortes(q)}

    r = _comparar(ctx, d, "ruido", lista, medir)
    if aviso_ai5:
        omitidos.append(aviso_ai5)
    if omitidos:
        r.setdefault("omitidos", []).extend(omitidos)
    # Recomendación (25 nov 2026, Rafael): el que MÁS ruido quita perdiendo < 10 % del detalle y sin recortar. Antes ganaba
    # el más limpio con ≤ 2 % y en IC 1396 quedó grano ×3 frente a la Natural. En no lineal no bajar de la mitad del ruido
    # (fondo plástico); en lineal, del 25 %.
    minimo = 0.25 if lineal else 0.5
    rec0 = M.recortes(p)
    for x in r["candidatos"]:
        m = x["metricas"]
        x["no_cumple"] = []
        if (m["ruido_vs_antes"] or 1) < minimo:
            x["no_cumple"].append(f"fondo muerto: deja el {round(100 * m['ruido_vs_antes'])} % del ruido (mínimo "
                                  f"{round(100 * minimo)} %)")
        if m["altos_pct"] - rec0["altos_pct"] > 0.01 or m["ceros_pct"] - rec0["ceros_pct"] > 0.01:
            x["no_cumple"].append("recortes nuevos")
    # Residual (25 nov 2026, Rafael): lo quitado debe ser solo ruido (residual_estructura ≤ 2 en la imagen y en el
    # objeto). Pero es una proporción (bloques frente al ruido de la propia residual) y NO baja al bajar el denoise: en la
    # prueba de IC 1396 HaO3 (25 nov) NoiseX 0,3 daba 2,71 y 0,7 daba 1,96, así que como filtro duro dejaba pasar solo los
    # fuertes. Como en PixInsight (ruido.js, 8 nov): es fallo solo si además se pierde detalle medible (> 3 %); si no, aviso y
    # se usa para preferir entre los que cumplen.
    def solo_ruido(x):
        m = x["metricas"]
        return all(v is None or v <= RESIDUAL_MAX for v in (m.get("residual_estructura"), m.get("residual_estructura_objeto")))

    for x in r["candidatos"]:
        if solo_ruido(x):
            continue
        m = x["metricas"]
        txt = (f"residual {m.get('residual_estructura')}, en el objeto {m.get('residual_estructura_objeto')}; "
               f"máx {RESIDUAL_MAX}")
        if m["detalle_perdido_pct"] is not None and m["detalle_perdido_pct"] > 3:
            x["no_cumple"].append(f"lo quitado tiene estructura ({txt}) y se pierde el {m['detalle_perdido_pct']} % del "
                                  "detalle: se lleva señal")
        else:
            x["aviso"] = (f"lo quitado tiene algo de estructura ({txt}) sin pérdida de detalle medible: mira la diferencia "
                          "a ojo; no es fallo solo por esta medida (no baja al bajar el denoise)")

    def preferir(lista):
        """Los de residual solo ruido si hay alguno (como en PixInsight, Tarántula 12 nov); si no, todos."""
        return [x for x in lista if solo_ruido(x)] or lista

    ok = [x for x in r["candidatos"] if not x["no_cumple"] and x["metricas"]["detalle_perdido_pct"] is not None]
    validos = preferir([x for x in ok if x["metricas"]["detalle_perdido_pct"] < 10])
    # a igualdad de ruido (±3 %), el que menos detalle pierde
    mejor = (min(validos, key=lambda x: (round(x["metricas"]["ruido_vs_antes"] / 0.03),
                                         x["metricas"]["detalle_perdido_pct"])) if validos else None)

    if mejor:
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: deja el {round(100 * mejor['metricas']['ruido_vs_antes'])} % del ruido y "
                       f"pierde el {mejor['metricas']['detalle_perdido_pct']} % del detalle de 2–8 px del objeto.")
    else:
        r["motivo"] = ("Ningún candidato baja el ruido sin perder ≥ 10 % del detalle ni dejar el fondo muerto: mejor no "
                       "aplicar o probar más suave.")
    if debil:
        # En una capa débil la medida de detalle cuenta el ruido de fotones como detalle: no se usa. Gana el que deja entre
        # el 25 y el 35 % del ruido (lo más cerca del 30 %) con la residual solo ruido y sin recortes.
        # vale todo lo que no deja el fondo muerto ni recorta (la residual se usa para preferir, no para descartar)
        cand = [x for x in r["candidatos"] if not x["no_cumple"]]
        limpios = [x for x in cand if (x["metricas"].get("residual_estructura") or 0) <= RESIDUAL_MAX + 1.0]
        elegir = limpios or cand
        if elegir:
            mejor = min(elegir, key=lambda x: abs((x["metricas"]["ruido_vs_antes"] or 1) - 0.30))
            r["recomendado"] = mejor["id"]
            r["motivo"] = (f"Capa débil (SNR del objeto {_r(snr, 1)} < {SNR_DEBIL}): {mejor['metodo']} deja el "
                           f"{round(100 * mejor['metricas']['ruido_vs_antes'])} % del ruido (se busca ~30 %, como NXT "
                           "0,75–0,8 en la receta de Rafael). La medida de detalle no vale aquí: cuenta el ruido de "
                           "fotones como detalle. Mira un recorte 1:1 con previa(candidato).")
        r["capa_debil"] = {"snr": _r(snr, 1), "umbral": SNR_DEBIL}
    elif e0 is None:
        r["aviso"] = ("En la parte brillante del objeto no hay detalle de 2–8 px por encima del ruido del cielo (o no hay "
                      "zona brillante): la pérdida de detalle no se puede medir. Mira un recorte 1:1 con previa(candidato).")
        r["detalle_no_medible"] = sin_detalle
        sin_medida = preferir([x for x in r["candidatos"] if not x["no_cumple"]])
        if sin_medida:                     # la pasada moderada: la que deja más cerca del 70 % del ruido
            mejor = min(sin_medida, key=lambda x: abs((x["metricas"]["ruido_vs_antes"] or 1) - 0.7))
            r["recomendado"] = mejor["id"]
            r["motivo"] = (f"{mejor['metodo']}: deja el {round(100 * mejor['metricas']['ruido_vs_antes'])} % del ruido "
                           "(pasada moderada; el detalle no se pudo medir: compruébalo en un recorte 1:1).")
    r["antes"] = {"ruido_rel": c0["ruido_rel"], "fase": "lineal" if lineal else "no lineal"}
    # Recomendación de Rafael (14 dic 2026, LBN 788): antes de estirar, la starless lineal con ~15–20 % del ruido de partida
    # (NoiseX 0,7 y encima otra pasada de NoiseX 0,5). Es una sugerencia, no cambia el recomendado: el control de fondo
    # muerto mide cada pasada frente a su entrada, así que la segunda pasada se compara aparte y la elige el usuario.
    if lineal:
        r["sugerencia"] = ("Recomendación de Rafael antes de estirar: dejar la starless con ~15–20 % del ruido de partida "
                           "(NoiseX 0,7 y, sobre el resultado, otra comparación con nxt_fuerzas [0.5]). Enseñar recorte 1:1 "
                           "antes/después y que elija; en RGB, vigilar el moteado de color.")
    return _galeria(r, p, "diferencia")


def _wavescale_hdr(p, compresion=1.5, escalas=5, gamma_mascara=5.0):
    """WaveScale HDR de SASpro llamando a su función pura (setiastro.saspro.wavescale_hdr.compute_wavescale_hdr). El
    comando sin ventana (run_wavescale_hdr_via_preset) abre un diálogo con exec() que no se cierra tras aplicar y deja
    SASpro colgado (1.24.2)."""
    from setiastro.saspro.wavescale_hdr import compute_wavescale_hdr
    rgb = np.ascontiguousarray(np.moveaxis(p, 0, -1) if p.shape[0] == 3 else np.repeat(np.moveaxis(p, 0, -1), 3, -1))
    out = compute_wavescale_hdr(rgb.astype(np.float32), n_scales=int(escalas), compression_factor=float(compresion),
                                mask_gamma=float(gamma_mascara))
    out = out[0] if isinstance(out, tuple) else out
    q = np.moveaxis(np.asarray(out, dtype=np.float32), -1, 0)
    return np.clip(q if p.shape[0] == 3 else q[:1], 0, 1)


def nucleoCandidatos(ctx, vista=None, fuerzas=(0.25, 0.4, 0.55), hdr=(1.5, 2.5), radio=None, desde=None,
                     brillo_min=0.85, anillos_max=1.5):
    """NL5 núcleo de galaxia (no lineal, antes de saturar): compara comprimir el bulbo (propio, como en Siril) a varias
    fuerzas y WaveScale HDR de SASpro; mide meseta quemada, anillos, brillo y estructura del bulbo. La vista no cambia."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    if M.parece_lineal(p[:, ::8, ::8]):
        raise RuntimeError("La imagen parece lineal: el núcleo se trabaja después de estirar (y antes de saturar).")
    n = M.preparar_nucleo(p, radio, desde)
    m0 = M.medir_nucleo(p, n)
    lista = [(f"comprimir el bulbo ×{k:g}", "nucleo_propio", {"k": float(k)},
              (lambda q, k: M.comprimir_nucleo(q, n, k))) for k in (fuerzas or [])]
    lista += [(f"WaveScale HDR compresión {c:g}", "wavescale_hdr", {"compresion": float(c)},
               (lambda q, compresion: _wavescale_hdr(q, compresion))) for c in (hdr or [])]
    # SASpro 1.24.5: el comando sin ventana ya termina (devuelve True o lanza error). Se añade como candidato más; si el
    # nombre de algún parámetro no coincide, sale en errores y queda el cálculo con la función pura de arriba.
    if _sas_al_menos(1, 24, 5):
        lista += [(f"WaveScale HDR (comando de SASpro) compresión {c:g}", "wavescale_hdr",
                   {"compression_factor": float(c), "n_scales": 5, "mask_gamma": 5.0}) for c in (hdr or [])]
    # Cometa (Lemmon, 27-nov: coma y primer tramo de cola blancos, 13 % de la coma a ≥ 0,98): con la trayectoria en la
    # vista, cada candidato mide la coma quemada y se recomienda el más suave que la deja por debajo del 0,5 %.
    meta_c = _cometas._meta_cometa(d)
    quem = None
    if meta_c and meta_c.get("nucleo_ref"):
        xy, rc_ = meta_c["nucleo_ref"], float(meta_c.get("r_coma") or 30)
        quem = lambda q: _cometas._coma_quemada(q, xy, rc_)
        m0["coma_quemada_pct"] = quem(p)
        # rodilla de luces sobre el máximo de los canales (ver M.comprimir_luces): la que de verdad baja la coma
        for u_ in (0.5, 0.6, 0.7, 0.8):
            lista.append((f"rodilla de luces desde {u_:g} (máximo de canales, color conservado)", "luces_cometa",
                          {"u": u_}, (lambda q, u: M.comprimir_luces(q, u))))
    r = _comparar(ctx, d, "nucleo", lista,
                  (lambda q: {**M.medir_nucleo(q, n), "coma_quemada_pct": quem(q)}) if quem else (lambda q: M.medir_nucleo(q, n)))
    for x in r["candidatos"]:
        m1, fal = x["metricas"], []
        if m0["brillo_bulbo"] and (m1["brillo_bulbo"] or 0) < brillo_min * m0["brillo_bulbo"]:
            fal.append(f"el bulbo se apaga: brillo {m1['brillo_bulbo']} < {brillo_min} × {m0['brillo_bulbo']}")
        if (m1["anillos_pct"] or 0) - (m0["anillos_pct"] or 0) > anillos_max:
            fal.append(f"anillos nuevos: el perfil sube hacia fuera un {m1['anillos_pct']} % (antes {m0['anillos_pct']} %)")
        if (m0["meseta_radio_px"] or 0) > 2 and (m1["meseta_radio_px"] or 0) >= m0["meseta_radio_px"]:
            fal.append("la meseta no baja")
        x["estructura_ganada_pct"] = (_r(100.0 * (m1["estructura_bulbo"] / m0["estructura_bulbo"] - 1), 1)
                                      if m0["estructura_bulbo"] and m1["estructura_bulbo"] else None)
        if quem and (m1.get("coma_quemada_pct") or 0) > 0.5:
            fal.append(f"la coma sigue quemada: {m1.get('coma_quemada_pct')} % a ≥ 0,98 (objetivo < 0,5 %)")
        if quem:   # en un cometa la coma se apaga algo al protegerla: no se pide el 85 % del brillo
            fal = [t for t in fal if not t.startswith("el bulbo se apaga")]
        x["no_cumple"] = fal
    ok = [x for x in r["candidatos"] if not x["no_cumple"]]
    if quem and not ok and r["candidatos"]:
        mejor = min(r["candidatos"], key=lambda x: x["metricas"].get("coma_quemada_pct") or 0)
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: el que menos coma quema ({m0.get('coma_quemada_pct')} → "
                       f"{mejor['metricas'].get('coma_quemada_pct')} %), aunque no llega al 0,5 %: rehaz el estirado con "
                       "menos fuerza o con más rango en las luces y vuelve a probar.")
        ok = []
    elif quem and ok:
        mejor = max(ok, key=lambda x: x["metricas"]["brillo_bulbo"] or 0)
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: el más suave que deja la coma sin quemar ({m0.get('coma_quemada_pct')} → "
                       f"{mejor['metricas'].get('coma_quemada_pct')} % a ≥ 0,98), brillo {m0['brillo_bulbo']} → "
                       f"{mejor['metricas']['brillo_bulbo']}.")
        ok = []
    # M31 con Qwen4 (17 dic 2026): sin meseta (0 px, núcleo sin quemar) la nota por estructura eligió WaveScale HDR 2,5
    # (+96 % de «estructura») y dejó un óvalo rojo con borde duro en el núcleo. Sin nada quemado no se recomienda nada.
    if ok and (m0["meseta_radio_px"] or 0) <= 2:
        suave = max(ok, key=lambda x: x["metricas"]["brillo_bulbo"] or 0)
        r["recomendado"] = None
        r["motivo"] = (f"El núcleo no está quemado (meseta {m0['meseta_radio_px']} px): no hace falta comprimirlo; deja el "
                       f"núcleo como está. Si aun así quieres más detalle en el bulbo, el más suave es {suave['id']} "
                       f"({suave['metodo']}); mira la previa a 1:1 por si deja un borde o un anillo.")
        ok = []
    if ok:
        # La más suave que deja la meseta en su mínimo (M31 en SASpro, 13 nov 2026: las tres llegaban a 0 px y la
        # puntuación por estructura elegía ×0,55, con el bulbo gris y plano). Si ninguna la quita, como en Siril.
        m_min = min(x["metricas"]["meseta_radio_px"] or 0 for x in ok)
        bajan = [x for x in ok if (x["metricas"]["meseta_radio_px"] or 0) <= m_min + 1.0]
        if m_min < (m0["meseta_radio_px"] or 0):
            mejor = max(bajan, key=lambda x: x["metricas"]["brillo_bulbo"] or 0)
        else:
            def nota(x):
                caida = 100.0 * (1 - (x["metricas"]["brillo_bulbo"] or 0) / max(m0["brillo_bulbo"] or 1e-6, 1e-6))
                return (x["estructura_ganada_pct"] or 0) - 2.0 * (x["metricas"]["meseta_radio_px"] or 0) - 1.5 * max(caida, 0)
            mejor = max(ok, key=nota)
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: meseta {m0['meseta_radio_px']} → {mm['meseta_radio_px']} px, estructura del "
                       f"bulbo {mejor['estructura_ganada_pct']:+} %, brillo {m0['brillo_bulbo']} → {mm['brillo_bulbo']}, "
                       "sin anillos nuevos.")
    elif not r.get("recomendado") and not r.get("motivo", "").startswith("El núcleo no está quemado"):
        r["motivo"] = "Ninguno cumple (ver no_cumple): deja el núcleo como está o prueba otro umbral (desde) o radio."
    cy, cx = n["centro"]
    r.update(antes=m0, centro_px=[int(cx), int(cy)], umbral=_r(n["u"], 3), radio_base_px=n["r_b"])
    r["leyenda"] = ("meseta_radio_px: radio equivalente de lo que pasa de 0,95 en el bulbo (menos = menos quemado). "
                    "anillos_pct: mayor subida del perfil radial hacia fuera (halo o anillo artificial). brillo_bulbo: "
                    f"mediana en el bulbo (no debe caer por debajo del {int(brillo_min * 100)} %). estructura_bulbo: "
                    "detalle de 4 px en el bulbo. La vista NO ha cambiado: aplicarCandidato(id).")
    return _galeria(r, p, "diferencia")


PEDESTAL_L = 0.05


def _con_luminancia(p, L1, pedestal=PEDESTAL_L):
    """Pone la luminancia L1 conservando el color (canales × L1/L, sin pasar de 1). Con pedestal (25 nov 2026, vídeo de
    Seti Astro sobre la luminancia; como «noise floor pedestal» de Recombine Luminance de SASpro): sube el negro, escala y
    lo vuelve a bajar. Cerca de 0 el cociente L1/L amplificaba las diferencias entre canales del ruido (R 0,001 / G 0,002
    → un píxel verde): ruido de color en el cielo y en las nubes oscuras. Solo en imagen estirada; en lineal desatura."""
    L = M.lum(p)
    if p.shape[0] == 1:
        return np.clip(L1[None], 0, 1).astype(np.float32)
    k = float(pedestal)
    q = (p + k) * ((L1 + k) / np.maximum(L + k, 1e-6))[None] - k
    mx = q.max(axis=0)
    q = np.where(mx > 1, q / np.maximum(mx, 1e-6), q)
    return np.clip(q, 0, 1).astype(np.float32)


def _croma(p, L1, radio=8):
    """Pone la luminancia L1 y repone el croma: q = L1 + (p − L)·g, con g = suave(L1)/suave(L) a 'radio' px. Conserva la
    saturación (croma/luminancia) a la escala de la estructura sin multiplicar el ruido de color píxel a píxel (vídeo de
    Seti Astro, 25 nov 2026: tras CLAHE o curvas en la luminancia, «chroma restore» devuelve el color que se lavó)."""
    L = M.lum(p)
    if p.shape[0] == 1:
        return np.clip(L1[None], 0, 1).astype(np.float32)
    g = M.suave(L1, radio) / np.maximum(M.suave(L, radio), 1e-4)
    q = L1[None] + (p - L[None]) * np.clip(g, 0, 4)[None]
    mx = q.max(axis=0)
    q = np.where(mx > 1, L1[None] + (q - L1[None]) * ((1 - L1) / np.maximum(mx - L1, 1e-6))[None], q)
    return np.clip(q, 0, 1).astype(np.float32)


def _clahe(p, mezcla=0.25, rejilla=8, limite=0.01, tesela=None, croma=False):
    """CLAHE en la luminancia (skimage, va con SASpro), mezclado con la original. El CLAHE de skimage solo, aun con
    clip_limit bajo, iguala el histograma de cada zona: en IC 1396 subía el cielo de 0,10 a 0,18 y el ruido × 3,3
    (14 nov 2026). Una parte (mezcla) del resultado da el realce local sin levantar el fondo. tesela (px): tamaño fijo de
    la zona como en el vídeo de Seti Astro (128–256 px, 25 nov 2026), en vez de 1/rejilla de la imagen, que en una toma
    de 6000 px daba zonas de 750 px (casi un estirado global). croma: repone el croma tras el contraste (_croma)."""
    from skimage.exposure import equalize_adapthist
    L = np.clip(M.lum(p), 0, 1)
    if tesela:
        k = (int(tesela), int(tesela))
    else:
        k = (max(8, L.shape[0] // int(rejilla)), max(8, L.shape[1] // int(rejilla)))
    C = equalize_adapthist(L, kernel_size=k, clip_limit=float(limite)).astype(np.float32)
    # Sólo la banda de escalas medias (4–64 px) del CLAHE: su fondo grueso cambia el nivel del cielo y su escala fina
    # amplifica el ruido (con toda la banda fina, ruido del cielo × 1,8 a 25 %).
    det_c = M.suave(C, 4) - M.suave(C, 64)
    det_l = M.suave(L, 4) - M.suave(L, 64)
    L1 = L + float(mezcla) * (det_c - det_l)
    return _croma(p, L1) if croma else _con_luminancia(p, L1)


def _ondiculas(p, pesos=(1.0, 1.15, 1.3, 1.3, 1.1)):
    """Realce por escalas (pirámide de cajas, como wavelet + wrecons de Siril): capa i = caja(2^(i-1)) − caja(2^i);
    se multiplica cada capa por su peso y se suma el resto."""
    L = M.lum(p)
    capas, prev = [], L
    for i, _ in enumerate(pesos):
        b = M._caja(L, 2 ** i) if i > 0 else M._caja(L, 1)
        capas.append(prev - b)
        prev = b
    L1 = prev + sum(w * c for w, c in zip(pesos, capas))
    return _con_luminancia(p, L1)


def _enfoque(p, sigma=2.0, cantidad=0.3):
    """Máscara de enfoque en la luminancia (σ en px, cantidad como en Siril)."""
    L = M.lum(p)
    return _con_luminancia(p, L + float(cantidad) * (L - M.suave(L, 2 * float(sigma))))


def _escala_grande(p, cantidad=0.5, fino=16, grueso=256):
    """Contraste de escala grande (propio): realza sólo la banda fino–grueso px de la luminancia (estructura de la
    nebulosa: pilares, bordes, nubes), sin tocar el grano fino ni el nivel medio. Es lo que daba el relieve del final de
    PixInsight de IC 1396: contraste de 32–256 px 0,139 frente a 0,107 con la misma suavidad de grano (15 nov 2026)."""
    L = M.lum(p)
    banda = M.suave(L, fino) - M.suave(L, grueso)
    # Sin máscara oscurecía las nubes oscuras junto a la nebulosa hasta 0 (+0,7 % de píxeles a negro) y teñía el cielo
    # (dominante 5 → 8,6 %): el realce va pesado por la señal suavizada, de 0 en el cielo a 1 un poco por encima.
    s = M.suave(L, 32)
    cielo = float(np.percentile(s[::8, ::8], 10))
    rango = max(float(np.percentile(s[::8, ::8], 60)) - cielo, 1e-4)
    w = np.clip((s - cielo) / rango, 0, 1)
    w = w * w * (3 - 2 * w)
    L1 = L + float(cantidad) * banda * w
    return _con_luminancia(p, np.maximum(L1, 0.6 * L))


CONTRASTE = {
    "clahe_suave": ("CLAHE (25 % del detalle local)", lambda q: _clahe(q, 0.25)),
    "clahe_medio": ("CLAHE (50 % del detalle local)", lambda q: _clahe(q, 0.5)),
    # 25 nov 2026 (vídeo de Seti Astro): zona fija en píxeles y croma repuesto.
    "clahe_128": ("CLAHE zona 128 px (50 %) + croma", lambda q: _clahe(q, 0.5, tesela=128, croma=True)),
    "clahe_180": ("CLAHE zona 180 px (50 %) + croma", lambda q: _clahe(q, 0.5, tesela=180, croma=True)),
    "clahe_256": ("CLAHE zona 256 px (50 %) + croma", lambda q: _clahe(q, 0.5, tesela=256, croma=True)),
    "clahe_180_sin_croma": ("CLAHE zona 180 px (50 %)", lambda q: _clahe(q, 0.5, tesela=180)),
    "ondiculas": ("ondículas: escalas 2–4 × 1,15–1,3", _ondiculas),
    "enfoque": ("máscara de enfoque σ 2, 0,3", _enfoque),
    "grande_suave": ("escala grande 16–256 px × 1,5", lambda q: _escala_grande(q, 0.5)),
    "grande_fuerte": ("escala grande 16–256 px × 2", lambda q: _escala_grande(q, 1.0)),
    # 14 dic 2026, estilo MLT/MMT de PixInsight (capas.py): capas finas por debajo de 1 (ruido), medias por encima,
    # estrellas protegidas por máscara. Pirámide gaussiana σ 1: capas de 1–2, 2–4, 4–8, 8–16 y 16–32 px.
    "mlt_suave": ("estilo MLT: capas 1–5 × 0,6/0,85/1,25/1,25/1,1, estrellas protegidas",
                  lambda q: _capas.aplicar(q, _capas.MLT_SUAVE)[0]),
    "mlt_fuerte": ("estilo MLT: capas 1–5 × 0,6/0,85/1,6/1,6/1,3, estrellas protegidas",
                   lambda q: _capas.aplicar(q, _capas.MLT_FUERTE)[0]),
}


def _multiescala(p, ganancias=(1.0, 1.2, 1.25, 1.15), sigma=1.0):
    """Descomposición multiescala de SASpro (multiscale_decompose / multiscale_reconstruct, funciones puras): capas de
    detalle × ganancia (la primera, la más fina, en 1 para no subir el ruido) y residuo intacto."""
    from setiastro.saspro.multiscale_decomp import multiscale_decompose, multiscale_reconstruct
    img = p[0] if p.shape[0] == 1 else np.moveaxis(p, 0, -1)
    det, res = multiscale_decompose(np.ascontiguousarray(img, dtype=np.float32), len(ganancias), float(sigma))
    det = [np.asarray(x, dtype=np.float32) * float(g) for x, g in zip(det, ganancias)]
    out = np.asarray(multiscale_reconstruct(det, res), dtype=np.float32)
    out = out[np.newaxis] if out.ndim == 2 else np.moveaxis(out, -1, 0)
    return np.clip(out, 0, 1)


LOCALES["multiescala"] = _multiescala

# Contraste con procesos de SASpro sin ventana (se prueban en la vista y se deshacen, como los comandos).
CONTRASTE_SAS = {
    "claridad_suave": ("Texture Clarity: claridad 0,25 (r 3)", "texture_clarity",
                       {"clarity_amount": 0.25, "clarity_radius": 3.0, "mask_strength": 1.0}),
    "claridad_media": ("Texture Clarity: claridad 0,5 (r 3)", "texture_clarity",
                       {"clarity_amount": 0.5, "clarity_radius": 3.0, "mask_strength": 1.0}),
    "textura": ("Texture Clarity: textura 0,3 (r 1)", "texture_clarity",
                {"texture_amount": 0.3, "texture_radius": 1.0, "mask_strength": 1.0}),
    "multiescala": ("multiescala de SASpro: capas 2–4 × 1,2–1,25", "multiescala", {}),
}


def contrasteCandidatos(ctx, vista=None, metodos=("clahe_suave", "clahe_medio", "ondiculas", "enfoque", "grande_suave",
                                                  "grande_fuerte", "claridad_suave", "claridad_media", "multiescala",
                                                  "mlt_suave", "mlt_fuerte"),
                        ruido_max=None, tipo=None, grande_factores=None):
    """Contraste local (no lineal, antes de saturar): compara CLAHE, realce de escalas medias por ondículas y máscara
    de enfoque (propios, como en Siril), y Texture Clarity y la descomposición multiescala de SASpro. Mide el contraste
    local en el objeto (con y sin grano), el ruido del cielo, la dominante y los recortes, y recomienda el de más
    estructura sin grano por ruido añadido. La vista no cambia."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    if M.parece_lineal(p[:, ::8, ::8]):
        raise RuntimeError("La imagen parece lineal: el contraste local va después de estirar.")
    if ruido_max is None:                                  # en galaxias el fondo admite menos ruido nuevo (M31, Siril)
        ruido_max = 1.10 if str(tipo or "") == "galaxia" else 1.25
    z = M.zonas_objeto_cielo(p)
    cel = z["medidas"]["_celdas"]
    obj = z["obj_px"]
    k0 = M.contraste_local(M.lum(p), obj)
    # Estructura sin grano (14 dic 2026): el mismo contraste sobre la luminancia suavizada 4 px. contraste_ganado_pct
    # cuenta el ruido como contraste, así que un realce que además quita grano (multiescala, mlt_*) sale negativo ahí
    # aunque dé más relieve: en LBN 788, mlt_fuerte −23 % de contraste y +35 % de estructura con ruido × 0,64.
    e0 = M.contraste_local(M.suave(M.lum(p), 4), obj)
    r0 = float(z["medidas"]["ruido"])
    rec0 = M.recortes(p)

    def dom(q):
        if q.shape[0] != 3:
            return 0.0
        rgb = M.cielo_por_canal(q, cel)
        return 100.0 * (max(rgb) - min(rgb)) / max(float(np.mean(rgb)), 1e-6)

    dom0 = dom(p)
    o8 = obj[::4, ::4] if obj is not None and getattr(obj, "ndim", 0) == 2 else None

    def croma_obj(q):
        """Saturación media en el objeto: |canal − L| / L (submuestreado ×4)."""
        qs = q[:, ::4, ::4]
        Ls = M.lum(qs)
        s_ = np.abs(qs - Ls[None]).mean(axis=0) / np.maximum(Ls, 0.02)
        return float(s_[o8].mean()) if o8 is not None and o8.shape == s_.shape and o8.any() else float(s_.mean())

    c0 = croma_obj(p) if p.shape[0] == 3 else 0.0

    def medir(q):
        L = M.lum(q)
        k1 = M.contraste_local(L, obj)
        c = M.cielo(q)
        t = M.textura(L, obj)
        e1 = M.contraste_local(M.suave(L, 4), obj)
        return {"contraste_ganado_pct": _r(100 * (k1 / k0 - 1), 1) if k0 and k1 else None,
                "estructura_ganada_pct": _r(100 * (e1 / e0 - 1), 1) if e0 and e1 else None,
                "croma_objeto_rel": _r(croma_obj(q) / max(c0, 1e-9), 3) if q.shape[0] == 3 else None,
                "ruido_rel": _r(float(c["ruido"]) / max(r0, 1e-9), 3), "dominante_cielo_pct": _r(dom(q), 2),
                "cielo": c["cielo"], "grano": t.get("grano"), "contraste_grande": t.get("contraste_grande"),
                "suavidad": t.get("suavidad"), **M.recortes(q)}

    lista = []
    for mt in metodos or []:
        if mt in CONTRASTE:
            nombre, f = CONTRASTE[mt]
            lista.append((nombre, mt, {}, (lambda q, f=f: f(q))))
        elif mt in CONTRASTE_SAS:
            lista.append(CONTRASTE_SAS[mt])
    if isinstance(grande_factores, str):
        grande_factores = json.loads(grande_factores)
    for fg in grande_factores or []:                       # escala grande a otro factor (× 1,5 y × 2 ya en la lista)
        fg = float(fg)
        lista.append((f"escala grande 16–256 px × {fg:g}", "grande", {"factor": fg},
                      (lambda q, a=fg - 1.0, **_: _escala_grande(q, a))))
    r = _comparar(ctx, d, "contraste", lista, medir)
    for x in r["candidatos"]:
        m, fal = x["metricas"], []
        if m["ruido_rel"] > ruido_max:
            fal.append(f"ruido del cielo × {m['ruido_rel']} > {ruido_max}")
        if m["altos_pct"] - rec0["altos_pct"] > 0.01 or m["ceros_pct"] - rec0["ceros_pct"] > 0.05:
            fal.append("recortes nuevos")
        if m["dominante_cielo_pct"] - dom0 > 1.0:
            fal.append(f"el cielo gana color: dominante {_r(dom0, 1)} → {m['dominante_cielo_pct']} %")
        x["no_cumple"] = fal
    # Se elige por estructura sin grano (14 dic 2026, Rafael): contraste_ganado_pct cuenta el grano como contraste y no
    # recomendaba nunca un realce que además suaviza (mlt_fuerte: −22 % ahí, +35 % de estructura con ruido × 0,64).
    # El tope de ruido (ruido_max) sigue en no_cumple; bajar el ruido no puntúa extra (max(ruido_rel, 1)).
    def _estr(x):
        return x["metricas"].get("estructura_ganada_pct") or 0
    ok = [x for x in r["candidatos"] if not x["no_cumple"] and _estr(x) > 0]
    if ok:
        mejor = max(ok, key=lambda x: (_estr(x) / 100.0) / max(x["metricas"]["ruido_rel"], 1.0))
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: +{mm['estructura_ganada_pct']} % de estructura sin grano en el objeto "
                       f"(contraste con grano {mm['contraste_ganado_pct']:+} %) con el ruido del cielo × {mm['ruido_rel']} "
                       "y sin recortes nuevos (la mejor estructura por ruido añadido). Míralo con previa.")
    else:
        r["motivo"] = "Ninguno sube el contraste sin pasarse de ruido o recortar: no aplicar contraste local."
    r["antes"] = {"contraste_objeto": _r(k0, 5), "dominante_cielo_pct": _r(dom0, 2)}
    r["leyenda"] = ("contraste_ganado_pct: estructura de escala media (≈ 33 px) en el objeto, después / antes − 1 (el "
                    "grano cuenta como contraste). estructura_ganada_pct: lo mismo sobre la luminancia suavizada 4 px "
                    "(relieve sin grano; la medida justa para multiescala y mlt_*, que bajan el grano). ruido_rel: "
                    f"ruido del cielo después / antes (límite {ruido_max}). La vista NO ha cambiado: aplicarCandidato(id).")
    return _galeria(r, p, "diferencia")


# --- NL5: efecto Orton (resplandor suave), 29 nov 2026 ----------------------------------------------------------------
# Rafael pidió el Orton glow. Núcleo en orton.py (igual en SirilAstroPilot); aquí, la comparación con _comparar (admite
# máscara) y la galería de previas. Paso opcional: sobre la starless estirada, después del contraste y antes de saturar.

def ortonCandidatos(ctx, vista=None, modos=None, sigmas=None, fuerzas=None, detalle=None, tipo=None):
    """Efecto Orton (no lineal): compara pantalla, luz suave, superponer y multiplicar (Orton clásico) con una copia
    desenfocada de la imagen (sin estrellas), pesada por una puerta de luminancia para no tocar el cielo. Mide brillo
    del objeto, detalle fino conservado, relieve de escala grande, saturación ganada, cielo y recortes. La vista no
    cambia: aplicarCandidato(id)."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    if M.lineal(p[:, ::8, ::8]) and float(np.percentile(M.lum(p[:, ::8, ::8]), 99)) < 0.12:
        raise RuntimeError("La imagen parece lineal: el efecto Orton va después de estirar (y mejor sobre la starless).")
    tipo_s = str(tipo or "").lower()
    z = M.zonas_objeto_cielo(p)
    cel = z["medidas"]["_celdas"]
    obj, cie = z["obj_px"], z["cielo_px"]
    L0 = M.lum(p)
    color = p.shape[0] == 3

    def dom(q):
        if not color:
            return 0.0
        rgb = M.cielo_por_canal(q, cel)
        return 100.0 * (max(rgb) - min(rgb)) / max(float(np.mean(rgb)), 1e-6)

    def sat(q):
        return float(M.saturacion(q)[obj].mean()) if color and obj is not None and obj.any() else None

    s0 = sat(p)
    m0 = {"dominante_cielo_pct": _r(dom(p), 2), **M.recortes(p)}
    prep = _orton.preparar(p, cielo_rgb=M.cielo_por_canal(p, cel), estrellas=z["est_px"])
    detalle_min = 0.92 if tipo_s == "galaxia" else 0.85

    def medir(q):
        m = {k: _r(v, 3) for k, v in _orton.medir(L0, M.lum(q), obj, cie).items()}
        s1 = sat(q)
        m["sat_ganada_pct"] = _r(100.0 * (s1 / s0 - 1), 1) if s0 and s1 is not None else None
        m["dominante_cielo_pct"] = _r(dom(q), 2)
        m.update(M.recortes(q))
        return m

    lista = []
    for modo, sg, f, det in _orton.candidatos(p.shape[1], p.shape[2], modos, sigmas, fuerzas, detalle):
        lista.append((_orton.nombre(modo, sg, f, det), "orton", {"modo": modo, "sigma": sg, "fuerza": f, "detalle": det},
                      (lambda q, **k: _orton.aplicar(prep, **k))))
    r = _comparar(ctx, d, "orton", lista, medir)
    for x in r["candidatos"]:
        x["no_cumple"] = _orton.no_cumple(x["metricas"], m0, detalle_min=detalle_min)
    if tipo_s in ("cumulo", "cúmulo"):
        r["aviso"] = "En un cúmulo el Orton apenas aporta (no hay nebulosa que brille) y ensancha el halo de las estrellas."
    mejor = _orton.elegir(r["candidatos"])
    if mejor:
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: relieve de escala grande × {mm.get('escala_grande_rel')}, detalle fino × "
                       f"{mm.get('detalle_fino_rel')}, brillo del objeto {mm.get('brillo_objeto_pct')} %, cielo sin cambios. "
                       "Es una sugerencia: el Orton es un realce estético; mira las previas de todos (y la de partida) y "
                       "elige a la vista, o no lo apliques.")
    else:
        r["motivo"] = "Ninguno da resplandor sin perder detalle, teñir el cielo o recortar (ver no_cumple): no aplicar Orton."
    r["antes"] = {**m0, "sat_objeto": _r(s0, 4) if s0 is not None else None}
    r["leyenda"] = ("brillo_objeto_pct: mediana del objeto después/antes − 1. detalle_fino_rel: detalle de 1–4 px en el objeto "
                    f"después/antes (≥ {detalle_min:g}). escala_grande_rel: estructura de 32–256 px después/antes (el "
                    "resplandor y el relieve). sat_ganada_pct: saturación del objeto. cielo_sube_pct: nivel del cielo. Mejor "
                    "sobre la starless (las estrellas se recombinan después). La vista NO ha cambiado: aplicarCandidato(id).")
    return _galeria(r, p, "diferencia")


# --- NL5: polvo, nebulosas oscuras e IFN, 30 nov 2026 -----------------------------------------------------------------
# Rafael eligió dos funciones de los cinco tutoriales de nebulosas oscuras (Naztronomy, The Space Koala, DeHaven, Adam
# Block). Núcleo en polvo.py (igual en SirilAstroPilot); aquí, la comparación con _comparar (admite máscara) y la galería.
# Sobre la starless estirada: polvoContrasteCandidatos después de fondoCandidatos y antes de saturacionCandidatos;
# colorSelectivoCandidatos en el paso de color, después de saturacionCandidatos.

def _previa_gris(v, ruta, lado=800):
    """Miniatura en gris de un mapa 2-D (máscara 0–1 o mapa oscuro), del tamaño de las de _galeria."""
    return _jpg(np.clip(np.asarray(v, np.float32), 0, 1)[None], ruta, 85, lado=lado)


def brazosDebilesCandidatos(ctx, vista=None, niveles=None, ruido_max=1.10):
    """Galaxias, NL tras el contraste del disco (sobre la starless): sube la señal débil de los brazos exteriores y del
    halo (justo sobre el cielo) sin tocar el cielo ni el disco brillante, con la luminancia apenas suavizada (no suma
    grano) y un contraste de escala media en la misma banda para el polvo de los brazos (debil.py). Rafael (M31, 17 dic
    2026): «faltaría estirar el polvo suave de los brazos para que realzara más» en los tres mejores; el contraste local
    trabaja en todo el disco y lo débil quedaba igual. Niveles (fuerza, local): suave (0,30, 0,25), medio (0,55, 0,40),
    fuerte (0,85, 0,55) y solo_subir (0,55, 0). La vista no cambia: aplicarCandidato(id)."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    if M.lineal(p[:, ::8, ::8]) and float(np.percentile(M.lum(p[:, ::8, ::8]), 99)) < 0.12:
        raise RuntimeError("La imagen parece lineal: los brazos débiles se realzan después de estirar (sobre la starless).")
    z = M.zonas_objeto_cielo(p)
    L = M.lum(p)
    cie = z["cielo_px"]
    cielo = float(np.median(L[cie])) if cie.any() else float(np.percentile(L, 10))
    ruido = float(z["medidas"]["ruido"])
    banda = _debil.banda_debil(L, cielo, ruido, cie, z.get("obj_px"))
    tabla = dict(_debil.DEBIL_NIVELES)
    if niveles:
        tabla = {k: tabla[k] for k in niveles if k in tabla} or tabla
    lista = [(f"Brazos débiles {k} (fuerza {v['fuerza']:g}, local {v['local']:g})", "brazos_debiles", dict(v),
              (lambda q, **k: _debil.realce_debil(q, cielo, ruido, banda=banda, **k))) for k, v in tabla.items()]
    r = _comparar(ctx, d, "debil", lista, lambda q: _debil.medir_debil(p, q, cielo, ruido, banda))
    for x in r["candidatos"]:
        x["no_cumple"] = _debil.no_cumple_debil(x["metricas"], ruido_max)
    ok = [x for x in r["candidatos"] if not x["no_cumple"]]
    # el que más sube lo débil con la local (no solo_subir) que cumple; la elección final es de Rafael con las previas
    mejor = max([x for x in ok if x["preset"].get("local", 0) > 0] or ok,
                key=lambda x: x["metricas"].get("senal_debil_ganada_pct") or 0, default=None)
    if mejor is not None and len(ok) > 1:
        medio = next((x for x in ok if "medio" in x["metodo"]), None)
        mejor = medio or mejor          # por defecto el medio: fuerte es una opción para elegir a la vista
    if mejor:
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: señal débil +{mm.get('senal_debil_ganada_pct')} %, su contraste "
                       f"+{mm.get('contraste_debil_ganado_pct')} %, cielo {mm.get('cielo_cambio')}, ruido del cielo × "
                       f"{mm.get('ruido_cielo_rel')}, lo brillante {mm.get('brillante_cambio')}. Mira las previas (suave a "
                       "fuerte): es estética.")
    else:
        r["motivo"] = "Ninguno cumple (ver no_cumple): no aplicar."
    r["antes"] = {"cielo": _r(cielo, 4), "ruido": _r(ruido, 5),
                  "banda": {k: _r(v, 4) for k, v in banda.items()}}
    r["leyenda"] = ("senal_debil_ganada_pct: mediana sobre el cielo en la banda débil (de cielo + ini a cielo + fin y "
                    "decae con x0; límites de esta imagen: ruido del cielo suavizado y p10 del objeto), "
                    "después/antes − 1. contraste_debil_ganado_pct: p10–p90 del detalle de escala media en esa banda. "
                    "ruido_cielo_rel ≤ 1,10; cielo_cambio y brillante_cambio (p99,5) cerca de 0.")
    return _galeria(r, p, None)


def polvoContrasteCandidatos(ctx, vista=None, metodos=None, clahe=True, tipo=None):
    """Contraste del polvo (no lineal, mejor sobre la starless): compara la curva en S limitada a un rango de luminancia
    (28–72 %, 30–82 % y el rango medido del polvo), «bajar el fondo y subir la nube», el realce del fondo débil, el de
    estructuras oscuras y un CLAHE suave (límite 2, rejilla 4). Mide el contraste ganado en el polvo, el ruido del cielo
    y del borde débil del polvo, el cielo, su croma y los recortes. La vista no cambia: aplicarCandidato(id)."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    if M.lineal(p[:, ::8, ::8]) and float(np.percentile(M.lum(p[:, ::8, ::8]), 99)) < 0.12:
        raise RuntimeError("La imagen parece lineal: el contraste del polvo va después de estirar (y mejor sobre la starless).")
    tipo_s = str(tipo or "").lower()
    z = M.zonas_objeto_cielo(p)
    L = _polvo.lum(p)
    cie = z["cielo_px"]
    cielo = float(np.median(L[cie])) if cie is not None and cie.any() else float(np.percentile(L, 10))
    ruido = _polvo.ruido_px(L, cie) if cie is not None and cie.any() else None
    if ruido is None:
        ruido = float(z["medidas"]["ruido"])
    polvo = _polvo.zona_polvo(L, cielo, ruido, z["est_px"])
    nube = float(np.median(L[polvo])) if polvo.any() else cielo + 0.05
    extras = {}

    def contraste(q, clave):
        prm = next(x[2] for x in _polvo.contraste_candidatos([clave]))
        out, extras["ultimo"] = _polvo.aplicar_contraste(q, clave, prm, cielo, ruido, nube)
        extras[clave] = extras["ultimo"]
        return out

    def con_clahe(q, clave):
        extras["ultimo"] = extras[clave] = {}
        return _clahe(q, mezcla=0.5, rejilla=4, limite=0.02)

    def medir(q):
        m = _polvo.medir_contraste(p, q, polvo, cie)
        if extras.get("ultimo", {}).get("moteado") is not None:
            m["moteado"] = extras["ultimo"]["moteado"]
        m = {k: _r(v, 4) for k, v in m.items()}
        if extras.get("ultimo", {}).get("mapa_oscuro") is not None:
            m["mapa_en_cielo"] = _r(_polvo.mapa_en_cielo(extras["ultimo"]["mapa_oscuro"], cie, polvo), 3)
        return m

    lista = [(nombre, "polvo", {"clave": clave}, contraste) for clave, nombre, _ in _polvo.contraste_candidatos(metodos)]
    if clahe:
        lista.append(("CLAHE suave, límite 2, rejilla 4", "polvo", {"clave": "clahe"}, con_clahe))
    r = _comparar(ctx, d, "polvo", lista, medir)
    for x in r["candidatos"]:
        ex = extras.get(x["preset"].get("clave"), {})
        x["no_cumple"] = _polvo.no_cumple_contraste(x["metricas"])
        if ex.get("rango"):
            x["rango"] = ex["rango"]
        if ex.get("mapa_oscuro") is not None:           # para ver si el mapa sigue estructuras o es ruido moteado
            D = ex["mapa_oscuro"]
            try:
                x["previa_mapa_oscuro"] = _previa_gris(D / max(float(np.percentile(D, 99.5)), 1e-6),
                                                       TRABAJO / f"{x['id']}_mapa_oscuro.jpg")
            except Exception as e:
                x["previa_error"] = str(e)[:120]
    if tipo_s == "galaxia":
        r["aviso"] = ("En galaxias solo tiene sentido para el IFN alrededor; el disco va con contrasteCandidatos y los "
                      "brazos débiles con brazosDebilesCandidatos.")
    if not polvo.any():
        r["errores"].append("No encuentro polvo entre el cielo + 3 σ y el p95: la medida de contraste no sirve aquí.")
    mejor = _polvo.elegir_contraste(r["candidatos"])
    if mejor:
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: contraste del polvo +{mm.get('contraste_polvo_ganado_pct')} %, ruido del cielo × "
                       f"{mm.get('ruido_cielo_rel')} y del borde débil del polvo × {mm.get('ruido_borde_rel')}, sin recortes "
                       "nuevos. Mira las previas de todos (y la de partida; en estructuras oscuras, también su mapa) antes "
                       "de aplicar.")
    else:
        r["motivo"] = ("Ninguno sube el contraste del polvo ≥ 3 % sin subir el ruido, mover el cielo o recortar (ver "
                       "no_cumple): no aplicar, o mira las previas por si alguno compensa.")
    r["antes"] = {"cielo": _r(cielo, 4), "ruido_cielo": _r(ruido, 5), "nube": _r(nube, 4),
                  "polvo_pct": _r(100.0 * float(polvo.mean()), 1)}
    r["leyenda"] = ("contraste_polvo_ganado_pct: rango p10–p90 en celdas de 64 px del polvo (cielo + 3 σ a p95), después/antes "
                    "− 1 (≥ 3 % para recomendar). ruido_cielo_rel: ruido del cielo después/antes (≤ 1,25). ruido_borde_rel: "
                    "ruido en el 20 % más tenue del polvo (≤ 1,15 veces lo que sube el contraste). croma_cielo_rel ≤ 1,25. "
                    "moteado (estructuras oscuras): energía del mapa oscuro en < 4 px (> 0,5 = ruido). La vista NO ha "
                    "cambiado: aplicarCandidato(id).")
    return _galeria(r, p, "diferencia")


def colorSelectivoCandidatos(ctx, vista=None, tonos=None, niveles=("suave", "medio"), ajustes=None, sombras=None, tipo=None):
    """Color por tono (no lineal, como Selective Color Correction): máscara por tono y croma en Lab (amarillo-pardo del
    polvo, rojo Hα, azul de reflexión…), limitada en sombras para no coger el fondo, y luminosidad, saturación y
    contraste dentro de ella. Mide lo que coge la máscara (y del cielo), croma ganado, giro de tono, croma del cielo y
    recortes. Cada candidato lleva la previa de su máscara. La vista no cambia: aplicarCandidato(id)."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    if M.lineal(p[:, ::8, ::8]) and float(np.percentile(M.lum(p[:, ::8, ::8]), 99)) < 0.12:
        raise RuntimeError("La imagen parece lineal: el color por tono va después de estirar (y mejor sobre la starless).")
    if p.shape[0] != 3:
        raise RuntimeError("El color por tono necesita una imagen en color.")
    tipo_s = str(tipo or "").lower()
    z = M.zonas_objeto_cielo(p)
    cie = z["cielo_px"]
    lab = _polvo.a_lab(p)
    cielo_L = float(lab[0][cie].mean()) if cie is not None and cie.any() else float(np.percentile(lab[0], 10))
    del lab
    try:
        combos = _polvo.color_candidatos(tonos, niveles, ajustes)
    except (KeyError, ValueError) as e:
        raise RuntimeError(f"Tono o nivel desconocido: {e} (tonos: {', '.join(_polvo.TONOS)}; niveles: suave, medio).")
    mascaras = {}

    def color(q, n):
        out, mascaras["ultima"] = _polvo.aplicar_color(q, combos[n][1], cielo_L, sombras)
        mascaras[n] = mascaras["ultima"]
        return out

    def medir(q):
        return {k: _r(v, 3) for k, v in _polvo.medir_color(p, q, mascaras["ultima"], cie).items()}

    lista = [(nombre, "color_tono", {"n": i}, color) for i, (nombre, _) in enumerate(combos)]
    r = _comparar(ctx, d, "colorsel", lista, medir)
    for x in r["candidatos"]:
        x["no_cumple"] = _polvo.no_cumple_color(x["metricas"])
        mk = mascaras.get(x["preset"].get("n"))
        if mk is not None:
            try:
                x["previa_mascara"] = _previa_gris(mk, TRABAJO / f"{x['id']}_mascara.jpg")
            except Exception as e:
                x["previa_error"] = str(e)[:120]
    if tipo_s == "galaxia":
        r["aviso"] = "En galaxias solo para el IFN alrededor; el color del disco va con saturacionCandidatos."
    mejor = _polvo.elegir_color(r["candidatos"])
    if mejor:
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: croma +{mm.get('croma_mascara_pct')} % en su máscara ({mm.get('mascara_pct')} % de "
                       f"la imagen, {mm.get('mascara_en_cielo_pct')} % sobre el cielo), giro de tono {mm.get('giro_tono_grados')}°. "
                       "Es solo una sugerencia: el color es interpretación; mira las previas y sus máscaras (y la de partida) "
                       "y elige a la vista, o no lo apliques.")
    else:
        r["motivo"] = "Ninguno sube el color de su tono sin coger el fondo, girar el tono o recortar (ver no_cumple): no aplicar."
    r["antes"] = {"cielo_L": _r(cielo_L, 2), "sombras": _r(sombras if sombras is not None else cielo_L + 4, 2)}
    r["leyenda"] = ("mascara_pct: % de la imagen con máscara > 0,5 (previa_mascara: la máscara en gris). mascara_en_cielo_pct: "
                    "máscara media en el cielo (≤ 5 %; si no, subir sombras, en L*). croma_mascara_pct: croma ganado dentro. "
                    "giro_tono_grados ≤ 10. croma_cielo_rel ≤ 1,10. La vista NO ha cambiado: aplicarCandidato(id).")
    return _galeria(r, p, "diferencia")


def _pos_estrellas(L):
    """Picos de estrellas aisladas candidatas (más brillante primero, sin el 10 % más brillante): (ys, xs)."""
    hp = L - M._caja(L, 5)
    s = 1.4826 * float(np.median(np.abs(hp[::4, ::4] - np.median(hp[::4, ::4]))))
    cand = hp > 20 * max(s, 1e-9)
    cand[:16, :] = cand[-16:, :] = False
    cand[:, :16] = cand[:, -16:] = False
    ys, xs = np.nonzero(cand)
    v = hp[ys, xs]
    pico = np.ones(len(ys), bool)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dy or dx:
                pico &= v >= hp[ys + dy, xs + dx]
    ys, xs = ys[pico], xs[pico]
    orden = np.argsort(-hp[ys, xs])
    orden = orden[len(orden) // 10:]                        # sin el 10 % más brillante (saturadas, halos)
    return ys[orden], xs[orden]


def _fwhm_estrellas(L, n=300, pos=None):
    """FWHM mediana (px) de estrellas aisladas no saturadas, por momentos de segundo orden en una ventana de 15 px.
    pos: (ys, xs) de _pos_estrellas de OTRA imagen (la de partida) para medir siempre las mismas estrellas; sin pos,
    se detectan en L. Al comparar un antes y un después hay que pasar pos: la deconvolución hace detectables estrellas
    débiles que no lo eran y la mediana de estrellas distintas no baja (BXT 0,3 en LBN 788 salía 4,7 → 5,1 px con
    estrellas distintas y 4,6 → 3,9 con las mismas)."""
    ys, xs = pos if pos is not None else _pos_estrellas(L)
    yy, xx = np.mgrid[-7:8, -7:8]
    f = []
    for y, x in zip(ys, xs):
        w = L[y - 7:y + 8, x - 7:x + 8]
        if w.shape != (15, 15) or w.max() > 0.95:
            continue
        w = np.clip(w - np.median(L[y - 15:y + 16, x - 15:x + 16]), 0, None)
        t = float(w.sum())
        if t <= 0:
            continue
        cy, cx = float((w * yy).sum() / t), float((w * xx).sum() / t)
        var = float((w * ((yy - cy) ** 2 + (xx - cx) ** 2)).sum() / t) / 2
        if var > 0:
            f.append(2.3548 * np.sqrt(var))
        if len(f) >= n:
            break
    return float(np.median(f)) if f else None, len(f)


def _min3(x):
    """Mínimo en 3×3 (erosión en grises) sin scipy."""
    p = np.pad(x, 1, mode="edge")
    h, w = x.shape
    m = p[1:h + 1, 1:w + 1].copy()
    for dy in (0, 1, 2):
        for dx in (0, 1, 2):
            np.minimum(m, p[dy:dy + h, dx:dx + w], out=m)
    return m


def _reducir_estrellas(p, cantidad=0.5, pasadas=1, gamma=1.0, color=1.0):
    """Reducción de estrellas (propia) sobre una capa de SOLO estrellas ya estirada: erosión 3×3 (una o dos pasadas)
    mezclada con la original según 'cantidad', gamma > 1 que apaga los halos y las estrellas débiles, y color > 1 que
    separa los canales de la luminancia (las del RGB salían casi blancas frente a las de PixInsight; 15 nov 2026)."""
    q = np.empty_like(p)
    for i in range(p.shape[0]):
        e = p[i]
        for _ in range(int(pasadas)):
            e = _min3(e)
        c = (1 - float(cantidad)) * p[i] + float(cantidad) * e
        q[i] = np.power(np.clip(c, 0, 1), float(gamma)) if gamma != 1.0 else c
    if color != 1.0 and q.shape[0] == 3:
        L = q.mean(axis=0, keepdims=True)
        q = L + (q - L) * float(color)
    return np.clip(q, 0, 1).astype(np.float32)


LOCALES["reducir_estrellas"] = _reducir_estrellas


def reducirEstrellasCandidatos(ctx, vista=None, fwhm_objetivo=None, area_objetivo=None):
    """NL9: estrellas más pequeñas y discretas (lo que hace BXT en PixInsight) sobre la capa de SOLO estrellas ya
    estirada, antes de recombinar: erosión 3×3 a varias cantidades y gamma que apaga halos y débiles. Mide FWHM, % de
    píxeles de estrella (> 0,05) y brillo p90. Con fwhm_objetivo / area_objetivo (p. ej. los de compararFinales del
    final de PixInsight) recomienda el más cercano; si no, la erosión media. Mide también visibles_pct (de las estrellas
    detectadas, las que llegan a 0,10 sobre el fondo) y no recomienda ninguno que baje del 80 % (la regla de Rafael,
    80–90 %; M31 de Opus, 17 dic 2026: la erosión al 50 % tras un p90 0,25 que daba 83,8 %). La vista no cambia."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    if M.lineal(p[:, ::8, ::8]) and float(np.percentile(p[:, ::8, ::8], 99.9)) < 0.05:
        raise RuntimeError("La capa de estrellas parece lineal: estírala antes (estirarEstrellas).")
    L0 = M.lum(p)
    if float((L0 > 0.05).mean()) > 0.4:
        raise RuntimeError("La vista no parece una capa de SOLO estrellas (> 40 % de píxeles encendidos).")
    objetivo_vis = _debil.VISIBLES_OBJETIVO[None]
    try:
        ys, xs = _debil.picos_estrellas(L0)
    except Exception:
        ys = xs = np.zeros(0, int)
    lista = [
        ("erosión 3×3 al 25 %", "reducir_estrellas", {"cantidad": 0.25}),     # la suave: la del 50 % bajó del 80 %
        ("erosión 3×3 al 50 %", "reducir_estrellas", {"cantidad": 0.5}),
        ("erosión 3×3 al 100 %", "reducir_estrellas", {"cantidad": 1.0}),
        ("erosión 3×3 ×2 al 70 %", "reducir_estrellas", {"cantidad": 0.7, "pasadas": 2}),
        ("erosión 3×3 al 50 % + gamma 1,3", "reducir_estrellas", {"cantidad": 0.5, "gamma": 1.3}),
        ("gamma 1,5 (apaga halos y débiles)", "reducir_estrellas", {"cantidad": 0.0, "gamma": 1.5}),
        ("gamma 1,3 + color ×2,5 (como las de PixInsight)", "reducir_estrellas",
         {"cantidad": 0.0, "gamma": 1.3, "color": 2.5}),
    ]

    def medir(q):
        L = M.lum(q)
        fw, n = _fwhm_estrellas(L)
        on = L > 0.05
        fondo = float(np.median(L[::7, ::7]))
        return {"fwhm_px": _r(fw, 2), "estrellas_medidas": n, "area_pct": _r(100.0 * float(on.mean()), 3),
                "p90_estrellas": _r(float(np.percentile(L[on], 90)), 3) if on.any() else None,
                "visibles_pct": _r(_debil.visibles_pct(L - fondo, ys, xs), 1)}

    r = _comparar(ctx, d, "estrellas_red", lista, medir)
    r["antes"] = medir(p)
    for x in r["candidatos"]:
        v = x["metricas"].get("visibles_pct")
        x["no_cumple"] = ([f"deja visibles el {v} % de las estrellas (< {objetivo_vis:g} %): faltarían estrellas"]
                          if v is not None and v < objetivo_vis else [])

    def dist(x):
        m, s = x["metricas"], 0.0
        if fwhm_objetivo and m["fwhm_px"]:
            s += abs(m["fwhm_px"] / float(fwhm_objetivo) - 1)
        if area_objetivo and m["area_pct"] is not None:
            s += abs(m["area_pct"] / max(float(area_objetivo), 1e-6) - 1)
        return s

    ok = [x for x in r["candidatos"] if not x["no_cumple"]]
    v0 = r["antes"].get("visibles_pct")
    if ok:
        if fwhm_objetivo or area_objetivo:
            mejor = min(ok, key=dist)
            r["motivo"] = f"{mejor['metodo']}: el más cercano al objetivo (FWHM {fwhm_objetivo}, área {area_objetivo} %)."
        else:
            mejor = ok[0]
            r["motivo"] = f"{mejor['metodo']}: reducción moderada (sin objetivo). Mira la previa: sin anillos negros."
        r["motivo"] += (f" Visibles {v0} % → {mejor['metricas'].get('visibles_pct')} % (objetivo "
                        f"{objetivo_vis:g}–{_debil.VISIBLES_TOPE:g} %).")
        r["recomendado"] = mejor["id"]
    elif r["candidatos"]:
        r["recomendado"] = None
        r["motivo"] = (f"Ninguno: todos dejan menos del {objetivo_vis:g} % de las estrellas visibles (antes {v0} %). "
                       "No reduzcas: si las estrellas parecen gordas, estíralas de nuevo con otro p90 (estirarEstrellas) "
                       "en vez de erosionarlas.")
    r["leyenda"] = ("fwhm_px: tamaño de las estrellas no saturadas. area_pct: píxeles de estrella encendidos (> 0,05): "
                    "baja con halos más pequeños y menos débiles. visibles_pct: de las estrellas detectadas en la capa, "
                    "las que llegan a 0,10 sobre el fondo (objetivo 80–90 %). La vista NO ha cambiado: "
                    "aplicarCandidato(id).")
    return _galeria(r, p)


def _anillos_estrellas(L, n_max=400):
    """Máscara de anillo (3–12 px) alrededor de las estrellas brillantes (> p99,9), sin tocar otras estrellas."""
    umbral = float(np.percentile(L[::4, ::4], 99.9))
    nucleo = (L >= umbral).astype(np.float32)
    cerca = M._caja(nucleo, 3) > 0
    lejos = M._caja(nucleo, 12) > 0
    return lejos & ~cerca


def _halo_b_gon_mascara(p, reduction=1, linear=False, crecer=12, suavizar=4):
    """Halo-B-Gon solo alrededor de las estrellas. Su curva oscurece toda la imagen (M31, 16 nov 2026: el cielo de
    0,117 a 0,037 con reducción 1) y en la ventana de SASpro se usa con una máscara de estrellas: aquí, máscara de
    estrellas (paso alto > 5σ) crecida 'crecer' px para cubrir el halo y suavizada."""
    from setiastro.saspro.halobgon import compute_halo_b_gon
    rgb = np.repeat(p[0][..., None], 3, axis=2) if p.shape[0] == 1 else np.moveaxis(p, 0, -1)
    res = np.asarray(compute_halo_b_gon(np.clip(np.ascontiguousarray(rgb), 0, 1), int(reduction), bool(linear)),
                     dtype=np.float32)
    res = res.mean(axis=2)[None] if p.shape[0] == 1 else np.moveaxis(res, -1, 0)
    # La curva baja también el fondo: dentro de la máscara eso deja anillos oscuros (M31: 1–12 % del anillo bajo el
    # cielo). Se le devuelve el fondo de escala grande de la original, así solo baja el exceso de las estrellas y halos.
    res = np.stack([res[c] - M.suave(res[c], 64) + M.suave(p[c], 64) for c in range(p.shape[0])])
    L = M.lum(p)
    hp = L - M._caja(L, 5)
    v = hp[::4, ::4]
    s = 1.4826 * float(np.median(np.abs(v - np.median(v))))
    m = (M._caja((hp > 5 * max(s, 1e-9)).astype(np.float32), int(crecer)) > 0).astype(np.float32)
    m = np.clip(M.suave(m, 2 * int(suavizar)), 0, 1)[None]
    return np.clip(p * (1 - m) + res * m, 0, 1).astype(np.float32)


LOCALES["halo_b_gon_mascara"] = _halo_b_gon_mascara


def halosCandidatos(ctx, vista=None, reducciones=(1, 2, 3), lineal=False, cielo_max_pct=2.0):
    """NL halos de estrellas: Halo-B-Gon de SASpro (su función de cálculo) a varias reducciones (0–3), solo dentro de
    una máscara de estrellas crecida, frente a no hacer nada. Mide el
    brillo del halo en un anillo de 3–12 px alrededor de las estrellas brillantes (sobre el cielo), la FWHM, los anillos
    oscuros (píxeles del anillo por debajo del cielo − 3σ: corrección pasada) y el cambio del cielo. Recomienda la mayor
    reducción sin anillos oscuros nuevos ni cambio del cielo > cielo_max_pct %. La vista no cambia."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    if not lineal and M.lineal(p[:, ::8, ::8]):
        raise RuntimeError("La imagen parece lineal: pasa lineal: true o estírala antes.")
    L0 = M.lum(p)
    anillo = _anillos_estrellas(L0)
    if anillo.sum() < 200:
        raise RuntimeError("No hay estrellas brillantes suficientes para medir halos.")
    c0 = M.cielo(p)

    def medir(q):
        L = M.lum(q)
        c = M.cielo(q)
        cie, rui = float(c["cielo"]), float(c["ruido"])
        fw, _ = _fwhm_estrellas(L)
        halo = float(np.median(L[anillo])) - cie
        oscuro = 100.0 * float((L[anillo] < cie - 3 * max(rui, 1e-6)).mean())
        return {"halo": _r(halo, 5), "fwhm_px": _r(fw, 2), "anillo_oscuro_pct": _r(oscuro, 2), "cielo": c["cielo"]}

    lista = [(f"Halo-B-Gon reducción {int(k)} (máscara de estrellas)", "halo_b_gon_mascara",
              {"reduction": int(k), "linear": bool(lineal)}) for k in (reducciones or [])]
    r = _comparar(ctx, d, "halos", lista, medir)
    m0 = medir(p)
    r["antes"] = m0
    for x in r["candidatos"]:
        m, fal = x["metricas"], []
        if m0["halo"] and m["halo"] is not None:
            m["halo_baja_pct"] = _r(100.0 * (1 - m["halo"] / m0["halo"]), 1) if m0["halo"] > 0 else None
        if (m["anillo_oscuro_pct"] or 0) - (m0["anillo_oscuro_pct"] or 0) > 1.0:
            fal.append(f"anillos oscuros alrededor de las estrellas ({m['anillo_oscuro_pct']} % del anillo bajo el cielo)")
        if c0["cielo"] and abs(float(m["cielo"]) / float(c0["cielo"]) - 1) * 100 > cielo_max_pct:
            fal.append(f"el cielo cambia más de un {cielo_max_pct:g} %")
        x["no_cumple"] = fal
    ok = [x for x in r["candidatos"] if not x["no_cumple"]]
    if ok:
        mejor = max(ok, key=lambda x: (x.get("preset") or {}).get("reduction", 0))
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: el halo baja un {mejor['metricas'].get('halo_baja_pct')} %, sin anillos oscuros "
                       "nuevos ni cambio del cielo. Míralo a 1:1 en estrellas brillantes.")
    else:
        r["recomendado"] = None
        r["motivo"] = "Ninguna reducción cumple (ver no_cumple): deja los halos o prueba reducciones menores."
    r["leyenda"] = ("halo: brillo medio del anillo de 3–12 px alrededor de las estrellas brillantes sobre el cielo. "
                    "anillo_oscuro_pct: parte del anillo por debajo del cielo − 3σ (halo quitado de más). "
                    "La vista NO ha cambiado: aplicarCandidato(id).")
    return _galeria(r, p)


def compararFinales(ctx, vistas):
    """Mide varias vistas ya estiradas (finales de distintos programas o versiones) con los mismos criterios: cielo,
    ruido relativo, dominante del cielo, contraste local y saturación del objeto, recortes, % de píxeles de estrella y
    FWHM de las estrellas. Solo lectura. Para comparar PixInsight / Siril / SASpro."""
    if isinstance(vistas, str):
        vistas = [v.strip() for v in vistas.split(";") if v.strip()]
    filas = []
    for v in vistas:
        d = _doc(ctx, v)
        p = _p(d.image)
        z = M.zonas_objeto_cielo(p)
        c = z["medidas"]
        L = M.lum(p)
        dom = None
        if p.shape[0] == 3:
            rgb = M.cielo_por_canal(p, c["_celdas"])
            dom = _r(100.0 * (max(rgb) - min(rgb)) / max(float(np.mean(rgb)), 1e-6), 2)
        fw, nfw = _fwhm_estrellas(L)
        filas.append({"vista": _nombre(d), "tam": [int(p.shape[2]), int(p.shape[1])], "lineal": M.lineal(p[:, ::8, ::8]),
                      "cielo": c["cielo"], "ruido_rel": c["ruido_rel"], "dominante_cielo_pct": dom,
                      "contraste_local_objeto": _r(M.contraste_local(L, z["obj_px"]), 5),
                      "sat_objeto": _r(float(M.saturacion(p)[z["obj_px"]].mean()), 3) if p.shape[0] == 3 and z["obj_px"].any() else None,
                      "p99": c["p99"], "estrellas_pct": _r(float(z["est_px"].mean() * 100), 2),
                      "fwhm_px": _r(fw, 2), "estrellas_medidas": nfw, **M.recortes(p),
                      **M.textura(L, z["obj_px"])})
    return {"filas": filas,
            "leyenda": "cielo: nivel del fondo. ruido_rel: ruido/cielo. dominante_cielo_pct: diferencia entre canales en el "
                       "cielo. contraste_local_objeto: estructura de escala media en el objeto. fwhm_px: tamaño de las "
                       "estrellas no saturadas (a la escala de cada imagen: un drizzle ×2 da el doble)."}


def _punto_negro(p, bp):
    bp = np.asarray(bp, dtype=np.float32).reshape(-1, 1, 1)
    return np.clip((p - bp) / np.maximum(1 - bp, 1e-6), 0, 1).astype(np.float32)


def _rango(q, cel, blanco=0.40, gmax=2.0):
    """«+ rango» (24 nov 2026, Natural de IC 1396 con Qwen frente a la de referencia de Rafael; igual que fondoCandidatos
    de PixInsight): la «+ medios» teñía la franja débil (la curva sube cada canal distinto), quedaba el punto negro solo
    y la imagen salía comprimida y oscura (p90 0,16 y p98 0,21 frente a 0,27 y 0,37). Punto blanco lineal, recta por
    canal con pivote en el cielo de cada canal: el cielo no se mueve, el color de la franja tampoco, y el p99 de la
    luminancia sube a «blanco» con ganancia ×1–×gmax. Devuelve (imagen, ganancia)."""
    rgb = M.cielo_por_canal(q, cel) if q.shape[0] == 3 else [float(np.median(q))]
    t = float(np.mean(rgb))
    p99 = float(np.percentile(M.lum(q)[::2, ::2], 99))
    g = min(float(gmax), max(1.0, (blanco - t) / (p99 - t))) if p99 > t + 0.02 else 1.0
    s = np.asarray(rgb, dtype=np.float32).reshape(-1, 1, 1)
    return np.clip(s + (q - s) * g, 0, 1).astype(np.float32), g


def _punto_negro_medios(p, bp, t, obj_px, m_obj):
    """Punto negro y después una curva que deja el cielo en t (lo que está por debajo no cambia) y devuelve la mediana
    del objeto a la de antes (MTF sobre el tramo t–1): el fondo se oscurece sin apagar la nebulosa, como el punto negro
    + curva en S de la versión de referencia de IC 1396 (15 nov 2026: el punto negro solo dejaba la nebulosa oscura)."""
    q = _punto_negro(p, bp)
    L = M.lum(q)
    m1 = float(np.median(L[obj_px])) if obj_px.any() else float(np.median(L))
    x, y = (m1 - t) / (1 - t), (m_obj - t) / (1 - t)
    if not (0 < x < y < 1):
        return q
    mt = x * (y - 1) / (2 * x * y - x - y)              # MTF(mt, x) = y
    u = np.clip((q - t) / (1 - t), 0, 1)
    v = (mt - 1) * u / ((2 * mt - 1) * u - mt)
    return np.where(q > t, t + (1 - t) * v, q).astype(np.float32)


def _franja_sobre_cielo(q, cielo_rgb, lo=10, hi=30):
    """Color del fondo débil SOBRE el cielo (23 nov 2026, guia/herramientas/boost.js): medianas de R, G y B de los píxeles
    entre los percentiles 10 y 30 de luminancia menos el cielo de cada canal; devuelve R/G y B/G. Con valores absolutos el
    punto negro solo ya parecía teñir; restando el cielo no cambia (0,2 %) y la curva «+ medios» que tiñe se ve (3–9 %)."""
    if q.shape[0] != 3 or len(cielo_rgb) != 3:
        return None
    s = q[:, ::4, ::4].reshape(3, -1)
    L = s.mean(axis=0)
    a, b = np.percentile(L, [lo, hi])
    sel = (L >= a) & (L <= b)
    if not sel.any():
        return None
    m = np.median(s[:, sel], axis=1) - np.asarray(cielo_rgb, dtype=np.float64)
    if m[1] <= 1e-4:
        return None
    return {"R_G": round(float(m[0] / m[1]), 4), "B_G": round(float(m[2] / m[1]), 4)}


def _tinte_franja(f0, f1):
    if not f0 or not f1:
        return None
    return round(100.0 * max(abs(f1["R_G"] / f0["R_G"] - 1), abs(f1["B_G"] / f0["B_G"] - 1)), 1)


def _mediana_senal(L, cielo, ruido_abs, frac_min=0.05):
    """Mediana de la SEÑAL tras estirar (23 nov 2026, guia/herramientas/estirado.js): píxeles a más de 5 ruidos del cielo.
    En PixInsight un GHS con la simetría en la señal débil dejó la nebulosa en ~0,34–0,39 y el centro se quemó."""
    v = np.asarray(L, dtype=np.float32)[::4, ::4].ravel()
    s = v[v > cielo + 5 * max(ruido_abs, 1e-6)]
    return round(float(np.median(s)), 4) if s.size >= frac_min * v.size else None


def _pie_suave(p, s, t):
    """Baja el cielo (s → t) SIN recortar, sobre la LUMINANCIA y con el color por cociente: primero iguala el cielo de
    los canales (resta la diferencia con el cielo medio), luego f(L): recta por encima del cielo (t + g·(L − s),
    g = (1 − t)/(1 − s), 1 → 1) y por debajo un pie potencia t·(L/s)^γ con γ = g·s/t (misma pendiente en s); cada canal
    × f(L)/L. Nada llega a 0 que no lo estuviera. Para el cometa (Lemmon, 27-nov): el punto negro dejaba el 9 % de R y B
    a 0 (su ruido es el doble que el de G: OSC y el azul ×2,3 del color del cometa); limitado al percentil 0,01 % no
    bajaba el cielo de 0,12; y el pie canal a canal llevaba a ~0 el 2,5 % de R y B."""
    p = np.asarray(p, dtype=np.float32)
    sm = float(np.mean(s))
    if p.shape[0] > 1:
        p = np.clip(p - (np.asarray(s, np.float32) - sm)[:, None, None], 0, None)
    L = p.mean(axis=0)
    sk = float(min(max(sm, 1e-4), 0.999))
    tk = float(min(t, sk))
    g = (1 - tk) / (1 - sk)
    gam = g * sk / max(tk, 1e-6)
    fL = np.where(L >= sk, tk + g * (L - sk), tk * np.power(np.clip(L / sk, 0, 1), gam))
    q = p * (fL / np.maximum(L, 1e-7))[None]
    m = q.max(axis=0)
    q = np.where(m[None] > 1.0, q / np.maximum(m, 1e-7)[None], q)
    return np.clip(q, 0, 1).astype(np.float32)


DEHAZE_NIVELES = (0.2, 0.4, 0.6)


APLANADO_ZONAS = (0.05, 0.10)    # zona del objeto para el aplanado: cielo + frac × (p99 − cielo), crecida 2 celdas


def _planitud_resumen(pl, p):
    """Lo que el modelo necesita de debil.planitud: si pasa, la peor zona, el texto y, si hay banda, el rect del recorte."""
    out = {"pasa": pl["pasa"], "peor": pl["peor"], "tope": pl["tope"], "texto": pl["texto"]}
    if any(pl["recorte_px"].values()):
        out["recorte_rect"] = _debil.rect_recorte(p.shape[-2:], pl["recorte_px"])
    if pl["aplanar"]:
        out["aplanar_lados"] = pl["aplanar"]
    return out


def fondoCandidatos(ctx, vista=None, cielos=None, ceros_max=5.0, tinte_max=3.0, rango=True,
                    blanco=0.40, ganancia_max=2.0, senal=0.10, tipo=None, recorte_canal_max=None, dehaze=True):
    """NL5 fondo: punto negro por canal para dejar el cielo en varios niveles (más oscuro = más profundidad y
    contraste) y neutro; mide píxeles nuevos a 0, cielo y ruido, y recomienda el más oscuro que no recorta más del
    ceros_max % de los píxeles. La vista no cambia. IC 1396 (15 nov 2026): los finales con el cielo en 0,12–0,13
    salían grises y planos frente a la versión de Rafael (cielo ~0,02 con punto negro y curva).
    Cielo final (24 nov 2026, como PixInsight b7a04d7): por defecto niveles 0,05–0,015 y hasta un 5 % de píxeles nuevos
    a 0 (el Natural de referencia de IC 1396 tiene el cielo en 0,013); si el cielo ya está en 0,035 o menos no hace nada.
    La «+ medios» conserva la señal sobre el cielo (mediana del objeto − cielo) o la sube a 0,10, en vez de devolver la
    mediana de entrada (con el cielo en 0,05 dejaba la imagen lavada); se descarta la variante que deja esa señal por
    debajo del 85 % de la de entrada (se come la nebulosa). Gana el cielo más oscuro que cumple; a casi igual cielo
    (±0,005), «+ rango», luego «+ medios», luego el punto negro solo.
    recorte_canal_max (% de píxeles nuevos a 0 en CADA canal; con tipo 'cometa', 0,01 por defecto): el punto negro de
    cada canal no pasa de ese percentil (Lemmon, 27-nov: esquinas negras con 0,12–0,19 % recortado). Con tipo
    'cometa' y sin cielos, el nivel es 0,10 (Rafael, 28-nov).
    dehaze (9 dic 2026, SASpro 2.2.2): añade el Dehaze de Texture Clarity con Amount 0,2, 0,4 y 0,6 (resta un pedestal
    = Amount × p10 de la luminancia con un pie suave, sin recortar, reestira hasta 1 y sube el croma un 30 % × Amount),
    medidos igual que los demás; sólo en estirada."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    if tipo:
        _PLANITUD["tipo"] = tipo
    if M.parece_lineal(p[:, ::8, ::8]):
        raise RuntimeError("La imagen parece lineal: el nivel del fondo se ajusta después de estirar (y de recombinar).")
    z = M.zonas_objeto_cielo(p)
    cel = z["medidas"]["_celdas"]
    s0 = M.cielo_por_canal(p, cel) if p.shape[0] == 3 else [float(z["medidas"]["cielo"])]
    rec0 = M.recortes(p)
    r0 = float(z["medidas"]["ruido"])
    obj_px = z["obj_px"] if z["obj_px"].any() else np.ones(p.shape[1:], bool)
    m_obj = float(np.median(M.lum(p)[obj_px]))
    media0 = float(np.mean(s0))
    # Cometa (Rafael, 28-nov): cielo final ~0,10 para enseñar el polvo de fondo y la cola débil.
    if cielos is None and re.search(r"(?i)comet", str(tipo or "")):
        cielos = (0.10,)
    # Planitud del cielo estirado (17 dic 2026, comparativa de M31: banda azul a la derecha y esquinas claras que Rafael
    # vio en todas menos una). Si no es plano, se añaden candidatos «aplanado» (membrana fuera del objeto y su halo).
    pl0 = _debil.planitud(p)
    aplanar = not pl0["pasa"] and not re.search(r"(?i)comet", str(tipo or ""))
    if cielos is None and media0 <= 0.035 and not aplanar:
        return {"vista": _nombre(d), "candidatos": [], "recomendado": None, "planitud": _planitud_resumen(pl0, p),
                "motivo": f"El cielo ya está oscuro ({_r(media0, 3)} ≤ 0,035) y plano: no se toca."}
    if cielos is None and media0 <= 0.035:
        cielos = ()
    # escalón 0,02 (25 nov 2026, como en Siril ee64e45): entre 0,025 y 0,015 el fondo elegía 0,025 o se pasaba de ceros
    cielos = (0.05, 0.035, 0.025, 0.02, 0.015) if cielos is None else cielos
    senal0 = m_obj - media0
    if recorte_canal_max is None and re.search(r"(?i)comet", str(tipo or "")):
        recorte_canal_max = 0.01
    tope_bp = None
    if recorte_canal_max is not None:
        tope_bp = [float(np.percentile(p[k, ::2, ::2], float(recorte_canal_max))) * 0.999 for k in range(p.shape[0])]
    ceros_canal0 = [100.0 * float((p[k] <= 0).mean()) for k in range(p.shape[0])]
    negros0 = M.negros_interior(p[:, ::2, ::2])

    def rg(q):                                   # color del objeto: R/G mediano en la zona del objeto
        return float(np.median(q[0][obj_px])) / max(float(np.median(q[1][obj_px])), 1e-6) if q.shape[0] == 3 else 1.0
    rg0 = rg(p)
    f0 = _franja_sobre_cielo(p, s0)

    # R/G de lo que el objeto tiene SOBRE el cielo (29 nov 2026, IC 434: con el cielo ya neutro, 0,118/0,120/0,123, un
    # punto negro casi gris subía el R/G bruto de la nebulosa roja ×1,6–×4 y ningún candidato cumplía; quitar un pedestal
    # neutro no cambia el color de la nebulosa). Lo que sí lo cambia es recortar a 0 parte de un canal del objeto.
    def rg_sobre(q, sk):
        if q.shape[0] != 3:
            return 1.0
        rr, gg = float(np.median(q[0][obj_px])) - sk[0], float(np.median(q[1][obj_px])) - sk[1]
        return rr / gg if gg > 1e-6 and rr > 0 else 0.0
    rgs0 = rg_sobre(p, s0)
    # Cielo teñido (dominante > 15 % entre canales): ahí el punto negro por canal sí cambia el color que se ve (IC 405,
    # 20 nov 2026, bp [0,03, 0,12, 0,15]) y se sigue juzgando también el R/G bruto.
    tenido = p.shape[0] == 3 and (max(s0) - min(s0)) / max(float(np.mean(s0)), 1e-6) > 0.15

    def medir(q):
        c = M.cielo(q)
        rgb = M.cielo_por_canal(q, cel) if q.shape[0] == 3 else [c["cielo"]]
        f1 = _franja_sobre_cielo(q, rgb)
        return {"cielo": _r(float(np.mean(rgb)), 4), "cielo_rgb": [_r(x, 4) for x in rgb],
                "franja_p10_p30": f1, "tinte_franja_pct": _tinte_franja(f0, f1),
                "objeto_mediana": _r(float(np.median(M.lum(q)[obj_px])), 4),
                "ruido_rel": _r(float(c["ruido"]) / max(r0, 1e-9), 3), "objeto_rg_x": _r(rg(q) / max(rg0, 1e-6), 3),
                "objeto_rg_sobre_cielo_x": _r(rg_sobre(q, rgb) / max(rgs0, 1e-6), 3) if rgs0 > 0 else None,
                "ceros_canal_nuevos_pct": [_r(100.0 * float((q[k] <= 0).mean()) - ceros_canal0[k], 4) for k in range(q.shape[0])],
                "negros_interior_pct": [_r(v, 3) for v in M.negros_interior(q[:, ::2, ::2])],
                "planitud": _debil.planitud(q)["peor"]["desvio"],
                **M.recortes(q)}

    lista = []
    if aplanar:
        for fr in APLANADO_ZONAS:
            lista.append((f"aplanado (membrana fuera del objeto, zona {fr:g})", "aplanado", {"frac": float(fr)},
                          (lambda q, frac: _fondo_membrana(q, zona=_debil.zona_objeto(q, frac))[0])))
    for t in sorted(cielos or [], reverse=True):
        # Basta con que el cielo medio esté por encima: un canal ya por debajo no se toca (bp 0). Antes se saltaba el
        # nivel si cualquier canal estaba por debajo y con [0,094, 0,075, 0,06] sólo quedaban 0,05 y 0,03 (IC 1396).
        if float(np.mean(s0)) <= t:
            continue
        bp = [max(0.0, (s - t) / (1 - t)) for s in s0]
        if tope_bp is not None:
            bp = [min(b, tb) for b, tb in zip(bp, tope_bp)]
        lista.append((f"cielo a {t:g}", "punto_negro", {"bp": bp}, (lambda q, bp: _punto_negro(q, bp))))
        # Destino de la mediana: la señal sobre el cielo de entrada o 0,10 (no la mediana de entrada: lavaba la imagen).
        m_dest = float(t) + max(senal0, min(float(senal), m_obj - float(t)))
        lista.append((f"cielo a {t:g} + medios", "punto_negro_medios", {"bp": bp, "t": float(t), "m_dest": m_dest},
                      (lambda q, bp, t, m_dest: _punto_negro_medios(q, bp, t, obj_px, m_dest))))
        if rango:
            lista.append((f"cielo a {t:g} + rango", "punto_negro_rango", {"bp": bp},
                          (lambda q, bp: _rango(_punto_negro(q, bp), cel, blanco, ganancia_max)[0])))
        if tope_bp is not None:
            lista.append((f"cielo a {t:g} con pie suave (sin recortar)", "pie_suave", {"s": [float(x) for x in s0], "t": float(t)},
                          (lambda q, s, t: _pie_suave(q, s, t))))
    if any(x[1] != "aplanado" for x in lista) and dehaze and not re.search(r"(?i)comet", str(tipo or "")):
        for a in DEHAZE_NIVELES:
            lista.append((f"Dehaze {a:g} (Texture Clarity)", "texture_clarity", {"dehaze_amount": float(a)}))
    if not lista:
        return {"vista": _nombre(d), "candidatos": [], "recomendado": None,
                "motivo": f"El cielo ya está en {_r(float(np.mean(s0)), 3)}, igual o por debajo de los niveles pedidos."}
    r = _comparar(ctx, d, "fondo", lista, medir)
    _FONDO_PENDIENTE.clear()
    _FONDO_PENDIENTE["vista"] = _nombre(d)
    for x in r["candidatos"]:
        m = x["metricas"]
        # ceros_pct cuenta también los que ya estaban a 0: Qwen lo leyó como recorte del candidato y no aplicó el
        # recomendado (IC 1396, 15 nov 2026). Lo que decide es ceros_nuevos_pct.
        m["ceros_nuevos_pct"] = _r(m["ceros_pct"] - rec0["ceros_pct"], 3)
        x["no_cumple"] = ([f"recorta a 0 un {m['ceros_nuevos_pct']} % más (máx {ceros_max} %)"]
                          if m["ceros_nuevos_pct"] > ceros_max else [])
        # M31 con Qwen4 (17 dic 2026): «cielo a 0,015 + rango» dejaba 1,1–1,5 % de píxeles a 0 por canal; aquí cumplía
        # (máx 5 % de ceros nuevos) y exportarFinal lo rechazaba (máx 0,3 % por canal): el modelo quedó atascado.
        if max(m["negros_interior_pct"]) > max(NEGROS_MAX_PCT, max(negros0) + 0.05):
            x["no_cumple"].append(f"negros a 0 por canal {m['negros_interior_pct']} % (exportarFinal admite {NEGROS_MAX_PCT:g} %)")
        if recorte_canal_max is not None and max(m["ceros_canal_nuevos_pct"]) > 1.5 * float(recorte_canal_max):
            x["no_cumple"].append(f"recorta a 0 en un canal un {max(m['ceros_canal_nuevos_pct'])} % (máx {recorte_canal_max} % por canal)")
        senal1 = m["objeto_mediana"] - m["cielo"]
        m["senal_sobre_cielo"] = _r(senal1, 4)
        m["contraste_objeto_x"] = _r(senal1 / senal0, 3) if senal0 > 1e-6 else None   # señal sobre el cielo, ×entrada
        if senal0 > 0.01 and senal1 < 0.85 * senal0:
            x["no_cumple"].append(f"se come la nebulosa: señal sobre el cielo {_r(senal1, 3)} < 85 % de la de entrada ({_r(senal0, 3)})")
        # Un punto negro muy distinto por canal (cielo teñido) cambia el color del OBJETO: IC 405 (20 nov 2026), bp
        # [0,03, 0,12, 0,15] con el cielo cian se comió el verde y el azul de la nebulosa y el rojo salió R/G ×1,5.
        # La «+ medios» frente al punto negro solo del mismo nivel (sólo lo que tiñe la curva); el punto negro solo no se juzga.
        m["tinte_franja_pct"] = None
        suf = " + medios" if x["metodo"].endswith("+ medios") else " + rango" if x["metodo"].endswith("+ rango") else None
        if suf:
            plano = next((y for y in r["candidatos"] if y["metodo"] == x["metodo"][:-len(suf)]), None)
            if plano is not None:
                m["tinte_franja_pct"] = _tinte_franja(plano["metricas"].get("franja_p10_p30"), m.get("franja_p10_p30"))
        if m.get("tinte_franja_pct") is not None and m["tinte_franja_pct"] > tinte_max:
            x["no_cumple"].append(f"la variante «{suf.strip()}» tiñe el fondo débil (franja p10–p30, color sobre el cielo): "
                                  f"{m['tinte_franja_pct']} % frente al punto negro solo (máx {tinte_max} %)")
        if suf == " + rango" and m["altos_pct"] - rec0["altos_pct"] > 0.05:
            x["no_cumple"].append(f"el punto blanco quema un {_r(m['altos_pct'] - rec0['altos_pct'], 3)} % más de píxeles "
                                  "(máx 0,05 %): baja «blanco»")
        rgs = m.get("objeto_rg_sobre_cielo_x")
        if rgs is not None and abs(rgs - 1) > 0.10:   # 0,15 dejó pasar ×1,146 en la v4 y el rojo se fue con la saturación
            x["no_cumple"].append(f"cambia el color del objeto: R/G sobre el cielo ×{rgs} (recorta un canal de la "
                                  "nebulosa: menos punto negro, o corrige la dominante antes, en lineal)")
        elif tenido and abs(m["objeto_rg_x"] - 1) > 0.10:
            x["no_cumple"].append(f"cambia el color del objeto: R/G ×{m['objeto_rg_x']} (el cielo está teñido: corrige "
                                  "la dominante antes, en lineal, con calibrarColor o neutralizarFondo sobre el cielo)")
        if x["proceso"] == "aplanado" and m["planitud"] > 0.7 * pl0["peor"]["desvio"]:
            x["no_cumple"].append(f"apenas aplana: planitud {m['planitud']} frente a {pl0['peor']['desvio']} de entrada")
    ok = [x for x in r["candidatos"] if not x["no_cumple"]]
    apl = [x for x in ok if x["proceso"] == "aplanado"]
    ok = [x for x in ok if x["proceso"] != "aplanado"]
    # Primero las «+ rango» que cumplen; si no, las «+ medios»; si no, el punto negro solo, que oscurece también la
    # nebulosa (24 nov 2026: el más oscuro dejaba la mediana del objeto en la mitad).
    def _nivel(x):
        if x["metodo"].endswith("+ rango"):
            return 2
        return 1 if x["metodo"].endswith(("+ medios", "(sin recortar)")) or x["metodo"].startswith("Dehaze") else 0
    if ok:
        # 24 nov 2026: el cielo más oscuro que cumple; a casi igual cielo (±0,005), «+ rango», «+ medios», punto negro.
        cmin = min(x["metricas"]["cielo"] for x in ok)
        mejor = max([x for x in ok if x["metricas"]["cielo"] <= cmin + 0.005], key=lambda x: (_nivel(x), -x["metricas"]["cielo"]))
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: el cielo más oscuro (de {_r(float(np.mean(s0)), 3)} a {mejor['metricas']['cielo']}), "
                       f"la mediana del objeto en {mejor['metricas']['objeto_mediana']} (antes {_r(m_obj, 4)}) "
                       f"y neutro (mismo nivel en R, G y B); lleva a 0 sólo un {mejor['metricas']['ceros_nuevos_pct']} % más de "
                       f"los píxeles (ya en porcentaje: menos de {max(1, int(np.ceil(mejor['metricas']['ceros_nuevos_pct'])))} de "
                       f"cada 100; límite {ceros_max} %, la referencia de IC 1396 tiene un 3 % en negro): APLÍCALO salvo que "
                       "la previa muestre la nebulosa débil comida.")
    else:
        r["motivo"] = "Ninguno cumple (recortan, cambian el color del objeto o tiñen el fondo débil: ver no_cumple): deja el fondo como está o pide otros niveles."
    if apl:
        # Primero aplanar y después el nivel: un paso cada vez (sin mezclas). El que menos objeto se come a igual planitud.
        mejor = min(apl, key=lambda x: (round(x["metricas"]["planitud"] / 0.003), -x["metricas"]["senal_sobre_cielo"]))
        r["recomendado_nivel"] = r.get("recomendado")
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"PRIMERO APLANAR: el cielo no es plano tras estirar ({pl0['texto']}). {mejor['metodo']} lo deja "
                       f"en {mejor['metricas']['planitud']} (señal sobre el cielo ×{mejor['metricas']['contraste_objeto_x']}). "
                       "Aplícalo y vuelve a llamar a fondoCandidatos para el nivel del cielo. Si la planitud sigue sin "
                       "bajar de 0,02, el gradiente viene de la parte lineal: vuelve al gradiente con otro candidato.")
    elif not pl0["pasa"]:
        r["AVISO_PLANITUD"] = pl0["texto"]
    r["planitud"] = _planitud_resumen(pl0, p)
    r["antes"] = {"cielo_rgb": [_r(x, 4) for x in s0], "franja_p10_p30": f0}
    if tope_bp is not None:
        r["recorte_canal_max_pct"] = recorte_canal_max
        r["nota_recorte"] = (f"Punto negro limitado al percentil {recorte_canal_max} % de cada canal: el cielo puede quedar "
                             "por encima del nivel pedido (mira 'cielo').")
    r["siguiente"] = "Aplica el recomendado con aplicarCandidato antes de seguir (comparar no cambia la imagen)."
    return _galeria(r, p, None)


# «Color suave» por tonos (25 nov 2026): lo que hizo la imagen objetivo de Rafael (Opus en SASpro, IC 405): bajar el rojo
# (×0,85), subir azules (×1,35) y dorados (×1,3), conservando la luminancia. Ganancia de saturación por tono (grados HSV),
# interpolada; es una opción más para elegir a la vista, no un método fijo.
_TONOS_SUAVE = [(0, 0.85), (20, 0.95), (40, 1.3), (60, 1.2), (120, 1.0), (180, 1.15), (220, 1.35), (260, 1.3),
                (300, 1.0), (340, 0.85), (360, 0.85)]


def _saturar_tonos(p, k=0.5, fondo=None, tonos=None):
    """c' = L + g(tono)·(1 + k·w)·(c − L): g por tono (_TONOS_SUAVE), w la rampa del cielo; ningún canal sale de 0–1."""
    import mascaras as _mc
    tab = np.asarray(tonos or _TONOS_SUAVE, dtype=np.float32)
    h, _s = _mc._tono(p)
    gt = np.interp(h, tab[:, 0], tab[:, 1]).astype(np.float32)
    L = M.lum(p)[None]
    w = np.clip((L - fondo) / 0.1, 0, 1) if fondo is not None else 1.0
    g = (1.0 + (gt[None] * (1.0 + float(k)) - 1.0) * w)
    d = p - L
    with np.errstate(divide="ignore", invalid="ignore"):
        tope = np.where(d < 0, L / np.maximum(-d, 1e-9), np.where(d > 0, (1 - L) / np.maximum(d, 1e-9), np.inf)).min(axis=0)
    g = np.minimum(g, np.maximum(0.98 * tope, 0.0)[None])
    return np.clip(L + g * d, 0, 1).astype(np.float32)


LOCALES["saturar_tonos"] = _saturar_tonos


def _proteger_rojos(p, q, fuerza, s_desde=0.35, s_hasta=0.65):
    """Frena la saturación en los rojos ya intensos (LBN 788, 14 dic 2026: Rafael pidió que los nudos HH en Hα no se
    pasaran): mezcla q con la de partida p con peso fuerza · tono rojo (330–20°, rampas de 15°) · rampa de su
    saturación HSV de s_desde a s_hasta."""
    import mascaras as _mc
    h, s_ = _mc._tono(p)
    dist = np.minimum(np.abs(h - 355.0), 360.0 - np.abs(h - 355.0))          # distancia al rojo (355°)
    wt = np.clip((55.0 - dist) / 15.0, 0, 1)                                 # 1 hasta ±40°, 0 desde ±55° (incluye
    #   el rosa-magenta de los nudos, ~310°: con ±25° se escapaba y el nudo central de LBN 788 se quemó, 14 dic)
    ws = np.clip((s_ - s_desde) / max(s_hasta - s_desde, 1e-6), 0, 1)
    # Freno también por luces: donde la versión saturada lleva un canal por encima de 0,9 (a 1 en 0,98), aunque el
    # tono no sea rojo puro (LBN 788: 832 px del nudo a R = 1 tras saturar).
    wl = np.clip((q.max(axis=0) - 0.9) / 0.08, 0, 1)
    w = (float(fuerza) * np.maximum(wt * ws, wl)).astype(np.float32)[None]
    return (q + w * (p - q)).astype(np.float32)


def saturacionCandidatos(ctx, vista=None, cantidades=(0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 2.5), proteger_cielo=True,
                         dominante_max=5.0, ceros_max=0.5, satchroma=(0.25, 0.5), sat_max=0.80, tipo=None,
                         con_mascara=(0.5, 1.0, 1.5, 2.0, 2.5, 3.0), suave=(0.0, 0.25, 0.5), azul=(),
                         proteger_rojos=0.0):
    """NL5 saturación: satura conservando la luminancia (propio) a varias cantidades, también a través de una máscara
    de luminancia (con_mascara; la recomendada en nebulosas), y con SatChroma de SASpro (croma Lab, ganancia uniforme
    1 + k); mide saturación del objeto y del cielo, dominante del cielo y recortes nuevos, y recomienda la mayor que
    cumple. La vista no cambia."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    if p.shape[0] != 3:
        raise RuntimeError("La saturación necesita una imagen en color.")
    if M.parece_lineal(p[:, ::8, ::8]):
        raise RuntimeError("La imagen parece lineal: la saturación va después de estirar.")
    z = M.zonas_objeto_cielo(p)
    cel = z["medidas"]["_celdas"]
    fondo = float(z["medidas"]["cielo"]) if proteger_cielo else None
    pmax0 = p.max(axis=0)
    cerca = M._caja((pmax0 >= 0.9).astype(np.float32), 3) > 0

    def medir(q):
        s = M.saturacion(q)
        rgb = M.cielo_por_canal(q, cel)
        dom = 100.0 * (max(rgb) - min(rgb)) / max(float(np.mean(rgb)), 1e-6)
        nuevos = (q.max(axis=0) >= 0.999) & (pmax0 < 0.9) & ~cerca
        return {"sat_objeto": _r(float(np.mean(s[z["obj_px"]])), 4) if z["obj_px"].any() else None,
                "sat_cielo": _r(float(np.mean(s[z["cielo_px"]])), 4) if z["cielo_px"].any() else None,
                "dominante_cielo_pct": _r(dom, 2), "recorte_nuevo_pct": _r(100.0 * float(nuevos.mean()), 4),
                **M.recortes(q)}

    m0 = medir(p)
    pr = float(proteger_rojos or 0.0)
    sufr = f", rojos intensos protegidos {pr:g}" if pr > 0 else ""

    def _pr(q, r_):
        return _proteger_rojos(q, r_, pr) if pr > 0 else r_
    lista = [(f"saturar +{k:g}{sufr}", "saturar_propio", {"k": float(k), "fondo": fondo},
              (lambda q, k, fondo: _pr(q, M.saturar(q, k, fondo)))) for k in (cantidades or [])]
    # Nebulosas: también a través de la máscara de luminancia, como en PixInsight (IC 405, 23 nov 2026: sin máscara la
    # saturación paraba antes por el ruido de color del cielo y la nebulosa salía plana; con máscara llegó más lejos y
    # fue la más vistosa). Galaxias: sólo si se pasa con_mascara explícito.
    neb = str(tipo or "nebulosa").lower() != "galaxia"
    masc = list(con_mascara or []) if (neb or tipo is None) else []
    lista += [(f"saturar +{k:g} con máscara de luminancia{sufr}", "saturar_mascara", {"k": float(k), "fondo": fondo},
               (lambda q, k, fondo: _pr(q, M.saturar(q, k, fondo, mascara=True)))) for k in masc]
    # Color suave por tonos (rojo ×0,85, dorado ×1,3, azul ×1,35) a varias cantidades: suave=None para quitarlo.
    lista += [(f"color suave por tonos +{k:g} (rojo ×0,85, dorado ×1,3, azul ×1,35)", "saturar_tonos",
               {"k": float(k), "fondo": fondo}) for k in (suave or [])]
    # Realce solo del azul (IC 63, 26 nov 2026: Rafael pidió resaltar el azul de la reflexión sin tocar el rojo): ganancia
    # de saturación g en los tonos cian, azul y violeta (190–270°), 1 en el resto, con el cielo protegido como el resto.
    # La meseta llega al violeta para que un halo azul que vira a violeta hacia dentro (γ Cas) no gane un anillo.
    lista += [(f"realce del azul por tonos ×{g:g}", "saturar_tonos",
               {"k": 0.0, "fondo": fondo, "tonos": [(0, 1.0), (150, 1.0), (180, 1 + 0.8 * (g - 1)), (200, g), (270, g),
                                                    (300, 1.0), (360, 1.0)]}) for g in (azul or [])]
    lista += [(f"SatChroma croma ×{1 + k:g}", "satchroma",
               {"mode": 1, "strength": 1.0,
                "points": [[i / 6.0, 1.0 + float(k)] for i in range(7)]}) for k in (satchroma or [])]
    r = _comparar(ctx, d, "saturacion", lista, medir)
    for x in r["candidatos"]:
        m, fal = x["metricas"], []
        go = (m["sat_objeto"] / m0["sat_objeto"] - 1) * 100 if m0["sat_objeto"] and m["sat_objeto"] else None
        gc = (m["sat_cielo"] / max(m0["sat_cielo"] or 0, 1e-6) - 1) * 100 if m["sat_cielo"] is not None else 0.0
        m.update(ganancia_objeto_pct=_r(go, 1), ganancia_cielo_pct=_r(gc, 1))
        if m["dominante_cielo_pct"] >= dominante_max:
            fal.append(f"dominante del cielo {m['dominante_cielo_pct']} % ≥ {dominante_max} %")
        if m["recorte_nuevo_pct"] > 0.01:
            fal.append(f"recorte alto nuevo fuera de lo ya brillante {m['recorte_nuevo_pct']} %")
        if m["ceros_pct"] - m0["ceros_pct"] > ceros_max:   # 15 nov 2026: con 0,05 fallaba todo tras bajar el fondo (polvo negro a 0)
            fal.append("canales a 0 nuevos (colores fuera de rango)")
        if go is not None and gc > max(go, 5.0):
            fal.append("el cielo gana más color que el objeto")
        x["no_cumple"] = fal
    ok = [x for x in r["candidatos"] if not x["no_cumple"]]
    # Techo de saturación del objeto (IC 405, 19 nov 2026): «la mayor que cumple» llevó a +1 (sat 0,87) y el rojo salió
    # pasado; las referencias de Rafael quedan en 0,45–0,65 medidas en el JPG y Opus eligió +0,75 (≈ 0,80 aquí).
    if any((x["metricas"]["sat_objeto"] or 0) <= sat_max for x in ok):
        ok = [x for x in ok if (x["metricas"]["sat_objeto"] or 0) <= sat_max]
    # Y como mucho un 35 % más de saturación que antes: en IC 405 v4 (20 nov 2026) +1 quedaba en 0,78 (bajo el techo)
    # pero subía un 46 % y, sumado al punto negro, el rojo salió R/G 4,6. Opus eligió +0,75 (+31 %).
    if any((x["metricas"].get("ganancia_objeto_pct") or 0) <= 35 for x in ok):
        ok = [x for x in ok if (x["metricas"].get("ganancia_objeto_pct") or 0) <= 35]
    # En nebulosas, la recomendada es la de máscara si alguna cumple (como en PixInsight); la sin máscara, discreta.
    if neb and any(x["proceso"] == "saturar_mascara" for x in ok):
        ok = [x for x in ok if x["proceso"] == "saturar_mascara"]
    suaves = [x["id"] for x in r["candidatos"] if x["proceso"] == "saturar_tonos" and not x["no_cumple"]]
    if suaves:
        r["color_suave"] = ("Opciones «color suave por tonos» (como la imagen objetivo): " + ", ".join(suaves) +
                            ". Enséñalas con previa junto a la recomendada para que elija el usuario.")
    if ok:
        mejor = max(ok, key=lambda x: x["metricas"]["sat_objeto"] or 0)
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: el objeto gana un {mm['ganancia_objeto_pct']} % de saturación, el cielo queda "
                       f"con dominante {mm['dominante_cielo_pct']} % y sin recortes nuevos. Es la mayor que cumple"
                       + (" (en nebulosas, con máscara de luminancia si alguna cumple)" if neb else "") +
                       ": mírala con previa antes de aplicarla.")
    else:
        r["motivo"] = "Ninguna cumple (ver no_cumple): no satures más o corrige antes la dominante del cielo."
    r["antes"] = m0
    if m0["dominante_cielo_pct"] >= dominante_max:
        r["aviso"] = (f"El cielo ya tiene una dominante del {m0['dominante_cielo_pct']} %: saturar la amplifica. Corrígela "
                      "antes con fondoCandidatos (cielo oscuro y neutro, 0,015–0,05) y vuelve a saturar; tras una paleta la "
                      "dominante del cielo es normal y fondoCandidatos la quita (IC 405, 19 nov 2026: sin ese paso no se saturó).")
    return _galeria(r, p)



def _campana_medios(x, c, m):
    """0 en el cielo c y en 1, 1 en el medio tono m (curva suave anclada en el cielo, NL5 cálida/fría)."""
    u = np.clip((x - c) / max(1.0 - c, 1e-6), 0, 1)
    um = min(max((m - c) / max(1.0 - c, 1e-6), 0.05), 0.95)
    t = u ** (np.log(0.5) / np.log(um))                     # lleva el medio tono m a t = 0,5
    return np.sin(np.pi * t).astype(np.float32)


def _curva_color(p, rojo, azul, s, c, m, separar=0.0, cruce=None, brillo=0.0, croma=0.0, proteger_rojos=0.0):
    """Curvas de rojo y azul de ±rojo/±azul en los medios tonos y curva S de ±s en la luminancia, ancladas en el cielo.
    separar: virado partido por luminancia (LBN 788, 14 dic 2026, referencia de Rafael: fondo entre nubes azul R/B 0,77 y
    polvo cálido 1,05): por debajo del cruce, azul +separar y rojo −separar; por encima, al revés; 0 en el cielo y en 1."""
    q = p.astype(np.float32).copy()
    if separar:
        L = M.lum(p)
        u = np.clip((L - c) / max(1.0 - c, 1e-6), 0, 1)
        uc = min(max(((cruce or m) - c) / max(1.0 - c, 1e-6), 0.05), 0.95)
        t = u ** (np.log(0.5) / np.log(uc))
        v = float(separar) * np.sin(2 * np.pi * t).astype(np.float32)
        if proteger_rojos:
            # LBN 788, 14 dic: la mitad cálida del virado y el brillo quemaban los nudos Hα ya rojos. Freno donde el
            # rojo ya domina (R − max(G, B) de 0 a 0,15) o está alto (R de 0,6 a 0,9).
            dom = np.clip((p[0] - np.maximum(p[1], p[2])) / 0.15, 0, 1)
            alto = np.clip((p[0] - 0.6) / 0.3, 0, 1)
            w = 1.0 - float(proteger_rojos) * np.maximum(dom, alto)
            v = np.where(v > 0, v * w, v)
        q[0] = q[0] - v
        q[2] = q[2] + v
    if rojo:
        q[0] = q[0] + float(rojo) * _campana_medios(p[0], c, m)
    if azul:
        q[2] = q[2] + float(azul) * _campana_medios(p[2], c, m)
    if s:
        L = M.lum(q)
        u = np.clip((L - c) / max(1.0 - c, 1e-6), 0, 1)
        um = min(max((m - c) / max(1.0 - c, 1e-6), 0.05), 0.95)
        t = u ** (np.log(0.5) / np.log(um))
        L2 = L - float(s) * np.sin(2 * np.pi * t)            # baja por debajo del medio tono, sube por encima
        q = q * (np.clip(L2, 0, 1) / np.maximum(L, 1e-6))[None]
    if croma:
        # Saturación por cromaticidad respecto a la luminancia (+croma = ×(1+croma)), sin mover la luminancia.
        L = M.lum(q)[None]
        q = L + (q - L) * (1.0 + float(croma))
    if brillo:
        # Medios tonos más claros (LBN 788: la referencia de Rafael es más clara; la guía pone el cielo de una nebulosa
        # oscura en 0,12): campana sobre la luminancia con 0 en negro y en blanco y el máximo en el medio tono.
        L = M.lum(q)
        t = np.clip(L, 0, 1) ** (np.log(0.5) / np.log(min(max(m, 0.05), 0.95)))
        L2 = L + float(brillo) * np.sin(np.pi * t)
        k = np.clip(L2, 0, 1) / np.maximum(L, 1e-6)
        if proteger_rojos:
            # La subida se apaga en las luces: entera con el canal más alto ≤ 0,6, nada desde 0,95 (con un tope duro
            # amontonaba el nudo de LBN 788 en 0,90–0,95 y seguía viéndose quemado, 14 dic).
            mx = q.max(axis=0)
            f_ = 1.0 - float(proteger_rojos) * (1.0 - np.clip((0.95 - mx) / 0.35, 0, 1))
            k = np.where(k > 1, 1 + (k - 1) * f_, k)
        q = q * k[None]
    return np.clip(q, 0, 1).astype(np.float32)


def colorCurvasCandidatos(ctx, vista=None, versiones=None, medio=None):
    """NL5 versiones de color (cálida, fría, contraste) que elige el usuario sobre un color ya calibrado: curvas suaves
    de rojo y azul en los medios tonos y curva S en la luminancia, ancladas en el cielo (el cielo no se mueve). LBN 788,
    14 dic 2026: Rafael pidió curvas de color; la guía las describía (±0,015 en medios tonos) pero SASpro no las tenía.
    Mide el cielo por canal, la dominante, el tono del objeto y su giro, la saturación y los recortes. La vista no cambia."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    if p.shape[0] != 3:
        raise RuntimeError("Las versiones de color necesitan una imagen en color.")
    if M.parece_lineal(p[:, ::8, ::8]):
        raise RuntimeError("La imagen parece lineal: las curvas de color van después de estirar.")
    z = M.zonas_objeto_cielo(p)
    cel = z["medidas"]["_celdas"]
    # Ancla un poco por encima del cielo (cielo + 2 σ): con el cielo justo, las celdas oscuras recogían algo de la curva.
    c = float(z["medidas"]["cielo"]) + 2.0 * float(z["medidas"].get("ruido") or 0.0)
    L0 = M.lum(p)
    m = float(medio) if medio else float(np.percentile(L0[::4, ::4], 75))
    cruce = float(np.percentile(L0[::4, ::4], 50))
    obj = L0 >= np.percentile(L0[::4, ::4], 70)
    import mascaras as _mc

    def tono(q):
        # Color medio del objeto en ejes oponentes (rojo-verde, amarillo-azul): el tono sólo tiene sentido si ese
        # vector no es casi nulo (LBN 788: polvo casi neutro, el ángulo saltaba 100° con ±0,015).
        qs = q[:, ::4, ::4]
        o = obj[::4, ::4]
        a = float(np.mean(qs[0][o] - qs[1][o]))
        b = float(np.mean(0.5 * (qs[0][o] + qs[1][o]) - qs[2][o]))
        _, s_ = _mc._tono(qs)
        return a, b, s_

    a0, b0, _ = tono(p)

    def medir(q):
        rgb = M.cielo_por_canal(q, cel)
        dom = 100.0 * (max(rgb) - min(rgb)) / max(float(np.mean(rgb)), 1e-6)
        a, b, s_ = tono(q)
        croma, croma0 = float(np.hypot(a, b)), float(np.hypot(a0, b0))
        giro = None
        if min(croma, croma0) >= 0.02:
            giro = abs((np.degrees(np.arctan2(b, a) - np.arctan2(b0, a0)) + 180) % 360 - 180)
        return {"cielo_rgb": [_r(v, 4) for v in rgb], "dominante_cielo_pct": _r(dom, 2),
                "objeto_rojo_verde": _r(a, 4), "objeto_amarillo_azul": _r(b, 4),
                "giro_tono_grados": _r(giro, 1) if giro is not None else None,
                "sat_media": _r(float(np.mean(s_)), 4),
                "muy_saturados_pct": _r(100.0 * float(np.mean(s_ > 0.8)), 3), **M.recortes(q)}

    if isinstance(versiones, str):
        versiones = json.loads(versiones)
    versiones = versiones or [
        {"nombre": "cálida suave", "rojo": 0.015, "azul": -0.015},
        {"nombre": "cálida media", "rojo": 0.025, "azul": -0.025},
        {"nombre": "cálida suave + S suave", "rojo": 0.015, "azul": -0.015, "s": 0.02},
        {"nombre": "fría suave", "rojo": -0.015, "azul": 0.015},
        {"nombre": "S suave (contraste)", "s": 0.02},
        {"nombre": "S media (contraste)", "s": 0.04},
    ]
    lista = []
    for v in versiones:
        pr = {"rojo": float(v.get("rojo", 0)), "azul": float(v.get("azul", 0)), "s": float(v.get("s", 0)),
              "c": c, "m": m, "separar": float(v.get("separar", 0)), "cruce": cruce,
              "brillo": float(v.get("brillo", 0)), "croma": float(v.get("croma", 0)),
              "proteger_rojos": float(v.get("proteger_rojos", 0))}
        nom = v.get("nombre") or f"R {pr['rojo']:+g}, B {pr['azul']:+g}, S {pr['s']:g}"
        sep = (f", separar ±{pr['separar']:g}" if pr["separar"] else "") + \
              (f", brillo +{pr['brillo']:g}" if pr["brillo"] else "") + (f", croma +{pr['croma']:g}" if pr["croma"] else "") + \
              (f", rojos protegidos {pr['proteger_rojos']:g}" if pr["proteger_rojos"] else "")
        lista.append((f"{nom} (R {pr['rojo']:+g}, B {pr['azul']:+g}, S ±{pr['s']:g}{sep})", "curva_color", pr,
                      (lambda q, **k: _curva_color(q, **k))))
    m0 = medir(p)
    r = _comparar(ctx, d, "colorcurvas", lista, medir)
    for x in r["candidatos"]:
        mm, fal = x["metricas"], []
        if abs(mm["dominante_cielo_pct"] - m0["dominante_cielo_pct"]) > 1.0:
            fal.append("la dominante del cielo cambia más de 1 punto")
        if (mm["giro_tono_grados"] or 0) > 10:
            fal.append(f"el tono del objeto gira {mm['giro_tono_grados']}° (> 10°)")
        if mm["altos_pct"] - m0["altos_pct"] > 0.01 or mm["ceros_pct"] - m0["ceros_pct"] > 0.05:
            fal.append("recortes nuevos")
        x["no_cumple"] = fal
    r["antes"] = m0
    r["anclaje"] = {"cielo": _r(c, 4), "medio_tono": _r(m, 4), "cruce_separar": _r(cruce, 4)}
    r["motivo"] = ("Elección estética: no hay recomendada. Enseña las previas junto a la de partida (versión neutra) y "
                   "que elija el usuario; la neutra sigue guardada.")
    return _galeria(r, p)

def estirarEstrellas(ctx, vista, factores=(3.0, 5.0), color=1.0, p90_objetivo=0.07, p90_variantes=(0.035, 0.05, 0.10),
                     halos=(1, 2), tipo=None):
    """NL estrellas: estira la vista de solo estrellas. Compara Star Stretch de SASpro a varios factores, un arcsinh
    propio que lleva el p90 de los píxeles de estrella a ~p90_objetivo (y variantes más suaves = estrellas más pequeñas)
    y el arcsinh del objetivo + Halo-B-Gon (reducción 'halos') para recoger el halo. Mide el tamaño (área visible y
    FWHM medio) y visibles_pct: de las estrellas detectadas en la capa (picos > 8 σ), cuántas llegan a 0,10 estiradas.
    Todos los tipos: variantes hasta p90 0,30 y se recomienda el de menos área con 80–90 % visibles
    (Rafael, M31 17-dic: «faltan estrellas» en todas; con p90 0,07 se veía la mitad; «como regla general»). La vista no cambia (aplicarCandidato)."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    Lb = M.lum(p)
    mk = M.px_estrella(Lb)
    tipo = tipo or _PLANITUD.get("tipo")
    campo = True     # 17-dic: Rafael, «como regla general esta cantidad de estrellas» → objetivo de visibles en todos los tipos
    if campo and tuple(p90_variantes or ()) == (0.035, 0.05, 0.10):     # el defecto: también más estrellas
        p90_variantes = (0.035, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30)
    objetivo_vis = _debil.objetivo_visibles(tipo)
    try:
        ys, xs = _debil.picos_estrellas(Lb)
    except Exception:
        ys = xs = np.zeros(0, int)

    def asinh(q, p90):
        vals = q[:, mk].mean(axis=0)
        lo, hi = 0.0, float(np.log(1e5))
        for _ in range(30):
            s = float(np.exp((lo + hi) / 2))
            if float(np.percentile(np.arcsinh(s * vals) / np.arcsinh(s), 90)) < p90:
                lo = np.log(s)
            else:
                hi = np.log(s)
        s = float(np.exp((lo + hi) / 2))
        return (np.arcsinh(s * np.clip(q, 0, 1)) / np.arcsinh(s)).astype(np.float32)

    lista = [(f"Star Stretch {f:g}", "star_stretch", {"stretch_factor": float(f), "color_boost": float(color),
                                                      "scnr_green": False}) for f in (factores or [])]
    # IC 1396 (15 nov 2026): Star Stretch 3 y 5 dejaban las estrellas casi invisibles (p90 0,0006–0,006) y el único
    # arcsinh (p90 0,10) hinchaba HD 206267 y daba un 8 % de aporte. Varios arcsinh y el objetivo en 0,07.
    for p90 in sorted({float(p90_objetivo), *[float(x) for x in (p90_variantes or [])]}):
        lista.append((f"arcsinh propio (p90 estrellas {p90:g})", "asinh_propio", {"p90": p90}, asinh))
    # 25 nov 2026 (IC 1396 Natural en SAS: estrellas de 7,0 px frente a 6,4 de la referencia): arcsinh + Halo-B-Gon.
    for red in (halos or []):
        lista.append((f"arcsinh propio (p90 {float(p90_objetivo):g}) + Halo-B-Gon {int(red)}", "asinh_halo",
                       {"p90": float(p90_objetivo), "red": int(red)},
                       (lambda q, p90, red: _halo_b_gon_mascara(asinh(q, p90), reduction=red, crecer=6, suavizar=2))))

    def medir(q):
        L = M.lum(q)
        v = L[mk]
        fondo = float(np.median(L[~mk][::7]))
        return {"p50_estrellas": _r(float(np.percentile(v, 50)), 4), "p90_estrellas": _r(float(np.percentile(v, 90)), 4),
                "fondo": _r(fondo, 5), "area_visible_pct": _r(100.0 * float((L > fondo + 0.1).mean()), 3),
                "visibles_pct": _r(_debil.visibles_pct(L - fondo, ys, xs), 1), **M.recortes(q)}

    r = _comparar(ctx, d, "estrellas", lista, medir)
    r["estrellas_detectadas"] = int(ys.size)
    sanos = [x for x in r["candidatos"] if (x["metricas"].get("altos_pct") or 0) < 0.05
             and x["metricas"].get("visibles_pct") is not None]
    if campo and sanos:
        mejor, en_rango = _debil.elegir_visibles(sanos, lambda x: x["metricas"]["visibles_pct"],
                                                 lambda x: x["metricas"]["area_visible_pct"] or 0, objetivo_vis)
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: se ven el {mejor['metricas']['visibles_pct']} % de las {ys.size} estrellas "
                       f"detectadas (objetivo {objetivo_vis:g}–{_debil.VISIBLES_TOPE:g} %), el de estrellas más pequeñas "
                       f"en el rango; {mejor['metricas']['altos_pct']} % a 1. Mira la previa: estrellas sin halos ni "
                       "núcleos quemados." + ("" if en_rango else " Ninguno cae en el rango: es el más cercano."))
    elif r["candidatos"]:
        mejor = min(r["candidatos"], key=lambda x: abs((x["metricas"]["p90_estrellas"] or 0) - p90_objetivo)
                    + 5 * (x["metricas"]["altos_pct"] or 0))
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: p90 de las estrellas {mejor['metricas']['p90_estrellas']}, "
                       f"{mejor['metricas']['altos_pct']} % a 1. Mira la previa: estrellas sin halos ni núcleos quemados.")
    if r["candidatos"]:
        menores = sorted((x for x in r["candidatos"] if (x["metricas"].get("altos_pct") or 0) < 0.05),
                         key=lambda x: x["metricas"]["area_visible_pct"] or 0)[:3]
        r["mas_pequenas"] = [x["id"] for x in menores]
    r["leyenda"] = ("p50/p90_estrellas: brillo de los píxeles de estrella. fondo: mediana fuera de ellas. area_visible_pct: "
                    "% de la imagen con estrellas visibles (> fondo + 0,1): menos = estrellas más pequeñas. mas_pequenas: "
                    "las tres de menor tamaño sin núcleos quemados, para enseñarlas con previa si las estrellas se ven "
                    "grandes. visibles_pct: % de las estrellas detectadas en la capa (picos > 8 σ) que estiradas llegan "
                    "a 0,10 sobre el fondo (pocas = «faltan estrellas»). La vista NO ha cambiado.")
    return _galeria(r, p)


def _medidas_distintas(ctx, d, e, a, b):
    """M31 Qwen4 (18 dic 2026): quedaba abierta una capa de estrellas de una pasada anterior (6120 px, sin recortar) y el
    modelo la probó 5 veces contra la starless de 6118. El error dice qué capas de estrellas abiertas sí miden igual."""
    t = f"La vista de estrellas '{_nombre(e)}' mide {b.shape[2]}×{b.shape[1]} y la starless {a.shape[2]}×{a.shape[1]}: no son de la misma imagen (no se recorta para encajarlas: las estrellas quedarían desplazadas)."
    iguales = []
    for x in _docs(ctx):
        if x is d or x is e:
            continue
        try:
            q = _p(x.image)
        except Exception:
            continue
        if q.shape[1:] == a.shape[1:] and re.search(r"estr|star(?!less)", _nombre(x), re.I):
            iguales.append(_nombre(x))
    if iguales:
        t += f" Capas de estrellas abiertas con la medida de la starless: {', '.join(iguales)} (la que sacó separarEstrellas de esta imagen)."
    else:
        t += " Ninguna capa de estrellas abierta mide igual: abre la que guardaste al separar (separarEstrellas) esta misma imagen."
    return t


def recombinarEstrellas(ctx, estrellas, vista=None, metodo="screen", factor=1.0, forzar=False, atenuar=0.0):
    """NL9: une la starless (vista) con la vista de estrellas (screen o suma), con deshacer en la starless.
    Ambas deben estar estiradas; si la de estrellas sigue lineal, estírala antes con estirarEstrellas. atenuar (0–0,8):
    baja las estrellas que caen sobre nebulosa brillante (ver estrellasNebulosaCandidatos)."""
    d = _doc(ctx, vista)
    e = _doc(ctx, estrellas)
    if d is e:
        raise ValueError("'estrellas' y 'vista' son la misma vista.")
    a, b = _p(d.image), _p(e.image)
    if a.shape[1:] != b.shape[1:]:
        raise RuntimeError(_medidas_distintas(ctx, d, e, a, b))
    if b.shape[0] != a.shape[0]:
        b = np.repeat(b, a.shape[0], axis=0) if b.shape[0] == 1 else b[:1].repeat(a.shape[0], axis=0)
    if metodo not in ("screen", "suma"):
        raise ValueError("metodo: screen o suma.")
    k = float(factor)
    if not 0 < k <= 2:
        raise ValueError("factor entre 0 y 2 (1 = estrellas tal cual; 0,5–0,6 para estrellas discretas).")
    pct = _pct_estrellas(d)
    # 1 %: una starless con contraste de escala grande daba 0,6 % y se negaba (IC 1396 c7); con estrellas sale > 3 %.
    # 11 dic 2026 (M31, guía en inglés): la starless tras ruido y nitidez daba 1,2 % por los grumos de la galaxia, se
    # negó tres veces y la pasada exportó la starless. Ahora hace falta además que haya estrellas fuertes (≥ 10/MP).
    nfe = _estrellas_mp(d) if pct > 1.0 and not forzar else 0.0
    if pct > 1.0 and nfe >= M.ESTRELLAS_MIN_MP and not forzar:
        # IC 1396 (14 nov 2026): la paleta salía de capas con estrellas y se recombinaron otra vez: estrellas dobles.
        return {"aplicado": False, "estrellas_en_vista_pct": _r(pct, 2), "estrellas_fuertes_mp": _r(nfe, 1),
                "aviso": f"'{_nombre(d)}' ya tiene estrellas ({pct:.1f} % de píxeles de estrella y {nfe:.0f} estrellas fuertes "
                         "por megapíxel; una starless da < 0,5 % y < 10): "
                         "recombinar las duplicaría. No fuerces: la separación no funcionó (IC 405, 19 nov 2026: forzar dio "
                         "estrellas dobles). Vuelve a la vista antes de separar y repite con separarEstrellas motor: starx; "
                         "forzar: true sólo si sabes que esos picos no son estrellas."}
    Lb = M.lum(b)
    # ¿Estrellas lineales? p99,5 de la capa (en una capa de estrellas el ~90 % es 0 y la máscara por MAD no sirve).
    # Pero con pocas estrellas (Hα 3 nm de LBN 788, 11 dic 2026: 61 % de ceros) el p99,5 de una capa ya estirada a
    # p90 0,07 se quedaba en 0,015; el p99,9 (0,099) sí lo distingue: una capa lineal no pasa de ~0,02.
    p995, p999 = (float(v) for v in np.percentile(Lb.ravel()[::7], [99.5, 99.9]))
    if not M.lineal(a[:, ::8, ::8]) and p995 < 0.02 and p999 < 0.05:
        return {"aplicado": False, "p99_5_estrellas": _r(p995, 4),
                "aviso": "La vista de estrellas parece lineal (p99,5 < 0,02) y la starless está estirada: estira antes las "
                         "estrellas (estirarEstrellas)."}
    if not 0 <= float(atenuar) <= 0.8:
        raise ValueError("atenuar entre 0 y 0,8 (0 = todas las estrellas igual).")
    w = _mascara_nebulosa(a) if float(atenuar) > 0 else None
    res = _unir_estrellas(a, b, metodo, k, float(atenuar), w)
    aporte = 100.0 * float((M.lum(res) - M.lum(a)).mean()) / max(float(M.lum(res).mean()), 1e-9)
    # 10 dic 2026: M31 con Qwen4 (Ollama 4-dic y Strata 7-dic) recombinó con un 1,8 % de aporte y el final salió casi sin
    # estrellas; las HDR v1/v2 de Rafael dan un 8,3 y un 7,2 %. Se niega por debajo del 2 % (como no_cumple en IC 1805).
    if aporte < 2.0 and not forzar:
        return {"aplicado": False, "aporte_estrellas_pct": _r(aporte, 2),
                "aviso": f"Las estrellas sólo aportan un {aporte:.2f} % de la luz (< 2 %): el final saldrá casi sin estrellas "
                         "(M31, 7 dic 2026: 1,8 % frente a 7–8 % en las versiones buenas de Rafael). Estira más la capa de "
                         "estrellas (estirarEstrellas con p90_objetivo 0,12–0,18 y aplica ese candidato) o sube factor (1,2–1,5) "
                         "y repite. forzar: true sólo si el usuario pide expresamente estrellas tan discretas."}
    cel = M.cielo(a)["_celdas"]
    f0, f1 = float(np.mean(M.cielo_por_canal(a, cel))), float(np.mean(M.cielo_por_canal(res, cel)))
    rec0, rec1 = M.recortes(a), M.recortes(res)
    # metadata: sin la marca STARLESS de la separación (SASpro 2.2.2); deshacer la devuelve con la starless.
    d.apply_edit(_a_sas(res, d.image), metadata=_meta_sin_starless(_meta(d)),
                 step_name=f"SetiAstroPilot: recombinar estrellas ({metodo} ×{k:g})")
    _ESTRELLAS.setdefault(_clave(e), {"nombre": _nombre(e), "de": None})["recombinada"] = True
    r = {"aplicado": True, "vista": _nombre(d), "estrellas": _nombre(e), "metodo": metodo, "factor": k,
         "atenuar": float(atenuar),
         "aporte_estrellas_pct": _r(aporte, 2),
         "fondo_antes": _r(f0, 5), "fondo_despues": _r(f1, 5), "recortes_antes": rec0, "recortes_despues": rec1,
         "nota": "Con deshacer. Guarda la versión con guardarImagen."}
    if rec1["altos_pct"] - rec0["altos_pct"] > 0.05:
        r["aviso"] = "recorte alto nuevo (núcleos de estrella a 1): deshaz y baja factor"
    return r


def _mascara_nebulosa(a, contraste=2.0):
    """0 en el cielo, 1 en lo más brillante de la starless (p99,5), suavizada a 8 px y con la curva t^contraste: como la
    máscara de luminosidad oscurecida y con contraste en lo brillante del vídeo de Seti Astro (Norteamérica, 2025)."""
    L = M.suave(M.lum(a).astype(np.float32), 8)
    c = float(M.cielo(a)["cielo"])
    hi = float(np.percentile(L[::4, ::4], 99.5))
    t = np.clip((L - c) / max(hi - c, 1e-4), 0, 1)
    return (t ** float(contraste)).astype(np.float32)


def _unir_estrellas(a, b, metodo, k, atenuar=0.0, w=None):
    """Screen o suma de las estrellas b (×k) sobre a; con atenuar, las estrellas se multiplican por (1 − atenuar·w):
    siguen nítidas y enteras, solo menos brillantes donde manda la nebulosa (una máscara en la mezcla las deja
    «transparentes»)."""
    bb = k * b
    if atenuar > 0 and w is not None:
        bb = bb * (1.0 - atenuar * w)[None]
    res = 1.0 - (1.0 - np.clip(a, 0, 1)) * (1.0 - np.clip(bb, 0, 1)) if metodo == "screen" else a + bb
    return np.clip(res, 0, 1).astype(np.float32)


def estrellasNebulosaCandidatos(ctx, estrellas, vista=None, atenuaciones=(0.0, 0.3, 0.5), factor=1.0, metodo="screen",
                                contraste=2.0, forzar=False):
    """NL9 (25 nov 2026, vídeo de Seti Astro): recombina las estrellas atenuando las que caen sobre nebulosa brillante, para
    que allí mande la nebulosa y en el cielo oscuro sigan todas. Compara varias atenuaciones con la misma máscara (lum. de
    la starless suavizada, t^contraste). Mide el brillo que aportan las estrellas en la zona brillante y en la oscura, su
    cociente, y las estrellas de la zona brillante que casi desaparecen (perdidas_pct). La vista no cambia:
    aplicarCandidato(id) en la starless."""
    d = _doc(ctx, vista)
    e = _doc(ctx, estrellas)
    if d is e:
        raise ValueError("'estrellas' y 'vista' son la misma vista.")
    a, b = _p(d.image), _p(e.image)
    if a.shape[1:] != b.shape[1:]:
        raise RuntimeError(_medidas_distintas(ctx, d, e, a, b))
    if b.shape[0] != a.shape[0]:
        b = np.repeat(b, a.shape[0], axis=0) if b.shape[0] == 1 else b[:1].repeat(a.shape[0], axis=0)
    if metodo not in ("screen", "suma"):
        raise ValueError("metodo: screen o suma.")
    pct = _pct_estrellas(d)
    if pct > 1.0 and not forzar and _estrellas_mp(d) >= M.ESTRELLAS_MIN_MP:     # grumos de galaxia: M31, 11 dic 2026
        return {"aviso": f"'{_nombre(d)}' ya tiene estrellas ({pct:.1f} %): recombinar las duplicaría. Si es una starless "
                         "con mucho grumo (nebulosa brillante recortada), forzar=true."}
    if float(np.percentile(M.lum(b).ravel()[::7], 99.5)) < 0.02 and not M.lineal(a[:, ::8, ::8]):
        return {"aviso": "La vista de estrellas parece lineal: estírala antes (estirarEstrellas)."}
    w = _mascara_nebulosa(a, contraste)
    Lb = M.lum(b)
    est = Lb > max(0.1, float(np.percentile(Lb.ravel()[::7], 99.0)))     # cuerpos de estrella
    brill, osc = est & (w > 0.5), est & (w < 0.1)
    La = M.lum(a)
    zona_pct = 100.0 * float((w > 0.5).mean())

    def medir(q):
        sube = M.lum(q) - La
        mb = float(sube[brill].mean()) if brill.sum() > 50 else None
        mo = float(sube[osc].mean()) if osc.sum() > 50 else None
        perd = 100.0 * float((sube[brill] < 0.02).mean()) if brill.sum() > 50 else None
        return {"estrellas_zona_brillante": _r(mb, 4), "estrellas_zona_oscura": _r(mo, 4),
                "cociente_brillante_oscura": _r(mb / mo, 2) if mb is not None and mo else None,
                "perdidas_pct": _r(perd, 1), **M.recortes(q)}

    def hacer(t):
        return lambda q, **_: _unir_estrellas(q, b, metodo, float(factor), t, w)

    lista = [(f"estrellas {metodo} ×{float(factor):g}, atenuación {float(t):g} sobre la nebulosa", "estrellas_nebulosa",
              {}, hacer(float(t))) for t in atenuaciones]
    r = _comparar(ctx, d, "estrellasneb", lista, medir)
    r.update({"estrellas": _nombre(e), "zona_brillante_pct": _r(zona_pct, 1),
              "estrellas_zona_brillante_px": int(brill.sum()), "estrellas_zona_oscura_px": int(osc.sum())})
    for x, t in zip(r["candidatos"], atenuaciones):
        x["atenuar"] = float(t)
    for x in r["candidatos"]:
        m = x["metricas"]
        x["no_cumple"] = []
        if m["perdidas_pct"] is not None and m["perdidas_pct"] > 10:
            x["no_cumple"].append(f"el {m['perdidas_pct']} % de las estrellas de la zona brillante casi desaparece (> 10 %)")
    ok = [x for x in r["candidatos"] if not x["no_cumple"]]
    if zona_pct < 3 or brill.sum() <= 50:
        cero = [x for x in ok if x.get("atenuar") == 0] or ok
        r["recomendado"] = cero[0]["id"] if cero else None
        r["motivo"] = (f"Casi no hay nebulosa brillante ({zona_pct:.1f} % de la imagen) o no tiene estrellas encima: sin "
                       "atenuar.")
    elif ok:
        # la más fuerte que no hace desaparecer estrellas, sin pasar de 0,5 (el vídeo: «algo más tenues»)
        mejor = max([x for x in ok if x.get("atenuar", 0) <= 0.5] or ok, key=lambda x: x.get("atenuar", 0))
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: las estrellas sobre la nebulosa aportan "
                       f"{mejor['metricas']['cociente_brillante_oscura']} veces lo de las del cielo oscuro y casi desaparece el "
                       f"{mejor['metricas']['perdidas_pct'] or 0} % de las de la zona brillante; mira la previa (es gusto: más atenuación = la nebulosa manda más).")
    return _galeria(r, a, "diferencia")


def nitidezCandidatos(ctx, vista=None, cantidades=(0.3, 0.5), modo="Both", superficie=True, ai5=None):
    """L11/NL7 nitidez: compara Cosmic Clarity sharpen a varias cantidades (y Cosmic Clarity 5 si hay licencia). Mide el
    detalle fino del objeto, el ruido del cielo y los recortes. La vista no cambia."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    z = M.zonas_objeto_cielo(p) if not M.lineal(p[:, ::8, ::8]) else None
    c0 = M.cielo(p)
    L0 = M.lum(p)
    obj = z["obj_px"] if z is not None and z["obj_px"].any() else None
    e0 = M.contraste_local(L0, obj, r=2) if obj is not None else M.energia_detalle(L0)
    lista = [(f"Cosmic Clarity sharpen {a:g}", "cosmic_clarity",
              {"mode": "sharpen", "sharpening_mode": modo, "auto_psf": True, "stellar_amount": float(a),
               "nonstellar_amount": float(a), "create_new_view": False}) for a in (cantidades or [])]
    l5, aviso_ai5 = _ai5_lista("sharpen", {"mode": "sharpen"}, ai5, AI5_NITIDEZ)
    lista += l5

    def medir(q):
        c = M.cielo(q)
        L = M.lum(q)
        e = M.contraste_local(L, obj, r=2) if obj is not None else M.energia_detalle(L)
        return {"detalle_ganado_pct": _r(100.0 * (e / max(e0, 1e-12) - 1), 1),
                "ruido_vs_antes": _r(c["ruido"] / max(c0["ruido"], 1e-9), 3), **M.recortes(q)}

    r = _comparar(ctx, d, "nitidez", lista, medir)
    if aviso_ai5:
        r.setdefault("omitidos", []).append(aviso_ai5)
    ok = [x for x in r["candidatos"] if (x["metricas"]["ruido_vs_antes"] or 9) <= 1.15
          and (x["metricas"]["altos_pct"] or 0) - M.recortes(p)["altos_pct"] <= 0.02]
    if ok:
        mejor = max(ok, key=lambda x: x["metricas"]["detalle_ganado_pct"] or 0)
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: +{mejor['metricas']['detalle_ganado_pct']} % de detalle fino con el ruido del "
                       f"cielo a ×{mejor['metricas']['ruido_vs_antes']}. Mira un recorte con previa (anillos, artefactos).")
    else:
        r["motivo"] = "Ninguno gana detalle sin subir el ruido del cielo más de un 15 % o quemar: mejor no aplicar."
    return _galeria(r, p, "diferencia")


# Rangos de partida de BlurXTerminator por tipo de campo (los mismos que bxtCandidatos de PixInsight,
# guia/herramientas/deconvolucion.js).
BXT_RANGOS = {"nebulosa": {"stars": 0.30, "ns": (0.25, 0.45, 0.65)},
              "galaxia": {"stars": 0.18, "ns": (0.20, 0.30, 0.40)},
              "cumulo": {"stars": 0.25, "ns": (0.00, 0.10, 0.20)},
              "snr_bajo": {"stars": 0.15, "ns": (0.10, 0.20, 0.25)}}


def deconvolucionCandidatos(ctx, vista=None, tipo="nebulosa", nonstellar=None, stars=None, halos=0.0,
                            correct_only=True, syqon=None, syqon_aplicacion=0.5, cosmic=(0.5, 0.8), ai5=None):
    """L11/L13 deconvolución con BlurXTerminator (RC Astro, con su programa rc-astro), en lineal: solo corrección y
    una rejilla de nonstellar (rango por tipo de campo, como bxtCandidatos de PixInsight) frente a no hacer nada. Mide
    FWHM de las estrellas, anillos oscuros alrededor de las brillantes (ringing), «gusanos» (alta frecuencia del cielo
    frente a BXT con nonstellar 0) y contraste fino del objeto. Recomienda el nonstellar más alto sin ringing nuevo y
    con gusanos ≤ 1,3. Con SyQon instalado añade Parallax Nano (experimental: corrección + deblur mezclados con
    syqon_aplicacion; se descarta si satura más píxeles que la original). La vista no cambia (aplicarCandidato)."""
    if syqon is None:
        syqon = _syqon.hay("parallax-nano")
    hay_bxt = _rc.hay("bxt")
    # 25 nov 2026: sin BXT ni SyQon, al menos Cosmic Clarity sharpen (la deconvolución por IA gratuita de SASpro, con PSF
    # automática), como candidato más; con BXT también, para comparar.
    l5, aviso_ai5 = _ai5_lista("sharpen", {"mode": "sharpen"}, ai5, AI5_DECONV)
    if not hay_bxt and not syqon and not cosmic and not l5:
        e = _rc.estado()
        raise RuntimeError("BlurXTerminator no está disponible: " + (
            "no encuentro rc-astro (RC Astro CLI)." if not e.get("exe") else "sin licencia válida en rc-astro."))
    d = _doc(ctx, vista)
    p = _p(d.image)
    if not M.lineal(p[:, ::8, ::8]):
        raise RuntimeError("La imagen parece estirada: BlurXTerminator va en lineal (después del color).")
    rg = BXT_RANGOS.get(str(tipo), BXT_RANGOS["nebulosa"])
    ns_lista = [float(x) for x in (nonstellar or rg["ns"])]
    st = float(rg["stars"] if stars is None else stars)
    L0 = M.lum(p)
    z = M.zonas_objeto_cielo(p)
    cpx, obj = z["cielo_px"], (z["obj_px"] if z["obj_px"].any() else None)
    anillo = _anillos_estrellas(L0)
    c0 = M.cielo(p)
    pos0 = _pos_estrellas(L0)                              # las mismas estrellas en todos (16 dic 2026)

    def hf(L, m):
        if m is None or not m.any():
            return None
        return float(np.sqrt(np.mean((L - M._caja(L, 1))[m] ** 2)))

    def medir(q):
        L = M.lum(q)
        c = M.cielo(q)
        cie, rui = float(c["cielo"]), float(c["ruido"])
        fw, nfw = _fwhm_estrellas(L, pos=pos0)
        osc = 100.0 * float((L[anillo] < cie - 3 * max(rui, 1e-9)).mean()) if anillo.any() else None
        return {"fwhm_px": _r(fw, 2), "estrellas_medidas": nfw, "anillo_oscuro_pct": _r(osc, 2),
                "hf_cielo": _r(hf(L, cpx), 7), "hf_objeto": _r(hf(L, obj), 7),
                "ruido_vs_antes": _r(c["ruido"] / max(c0["ruido"], 1e-12), 3), "saturados": _syqon.saturados(q)}

    lista = []
    ref_preset = {"stars": st, "nonstellar": 0.0, "halos": float(halos)}
    if hay_bxt:
        if correct_only:
            lista.append(("BXT solo corrección", "rc_bxt", {"correct_only": True}))
        lista.append((f"BXT estrellas {st:g}, no estelar 0 (referencia)", "rc_bxt", ref_preset))
        lista += [(f"BXT estrellas {st:g}, no estelar {ns:g}", "rc_bxt",
                   {"stars": st, "nonstellar": ns, "halos": float(halos)}) for ns in ns_lista if ns > 0]
    if syqon:
        lista.append((f"SyQon Parallax Nano corrección + deblur, aplicación {float(syqon_aplicacion):g} (experimental)",
                      "syqon_parallax", {"aplicacion": float(syqon_aplicacion), "deblur": True}))
    lista += [(f"Cosmic Clarity sharpen {float(a):g} (PSF automática)", "cosmic_clarity",
               {"mode": "sharpen", "sharpening_mode": "Both", "auto_psf": True, "stellar_amount": float(a),
                "nonstellar_amount": float(a), "create_new_view": False}) for a in (cosmic or [])]
    lista += l5
    if not hay_bxt:
        e = _rc.estado()
        aviso_bxt = ("BlurXTerminator no está disponible (" + ("no encuentro rc-astro" if not e.get("exe") else
                     "sin licencia válida en rc-astro") + "): comparo las alternativas de SASpro.")
    else:
        aviso_bxt = None
    r = _comparar(ctx, d, "deconv", lista, medir)
    if aviso_bxt:
        r["aviso_bxt"] = aviso_bxt
    if aviso_ai5:
        r.setdefault("omitidos", []).append(aviso_ai5)
    m0 = medir(p)
    r["antes"] = m0
    ref = next((x for x in r["candidatos"] if x["preset"] == ref_preset), None)
    for x in r["candidatos"]:
        m, fal = x["metricas"], []
        if ref is not None and not x["preset"].get("correct_only"):
            rm = ref["metricas"]
            m["gusanos"] = _r(m["hf_cielo"] / rm["hf_cielo"], 3) if rm.get("hf_cielo") else None
            m["contraste"] = _r(m["hf_objeto"] / rm["hf_objeto"], 3) if rm.get("hf_objeto") else None
            if (m["gusanos"] or 0) > 1.3:
                fal.append(f"gusanos: alta frecuencia del cielo ×{m['gusanos']} frente a no estelar 0 (máx. 1,3)")
        if m0["anillo_oscuro_pct"] is not None and (m["anillo_oscuro_pct"] or 0) - m0["anillo_oscuro_pct"] > 1.0:
            fal.append(f"ringing: anillos oscuros alrededor de las estrellas ({m['anillo_oscuro_pct']} % del anillo)")
        if m0["fwhm_px"] and m["fwhm_px"] and m["fwhm_px"] > m0["fwhm_px"] * 1.02:
            fal.append("la FWHM no baja")
        if x["proceso"] == "syqon_parallax" and m["saturados"] > m0["saturados"] + max(10, m0["saturados"] // 20):
            fal.append(f"satura {m['saturados']} píxeles (la original {m0['saturados']}): Parallax recorta núcleos a 1,0 "
                       "en lineal; experimental, descartado")
        # 25 nov 2026 (prueba en IC 1396 HaO3): Cosmic Clarity sharpen en lineal recortó 1458 píxeles a 1,0 (la original
        # 0) y la FWHM «bajó» de 3,94 a 1,25 px porque los núcleos planos engañan a la medida: descartado igual.
        elif x["proceso"] != "syqon_parallax" and m["saturados"] > m0["saturados"] + max(100, m0["saturados"] // 10):
            fal.append(f"satura {m['saturados']} píxeles (la original {m0['saturados']}): núcleos recortados a 1,0, la "
                       "FWHM medida no es fiable")
        x["no_cumple"] = fal
    ok = [x for x in r["candidatos"] if not x["no_cumple"]]
    con_ns = [x for x in ok if not x["preset"].get("correct_only") and x["proceso"] == "rc_bxt"]
    if not con_ns:                       # sin BXT (o ningún BXT cumple): Parallax si cumple, antes que solo corrección
        con_ns = [x for x in ok if x["proceso"] == "syqon_parallax"]
    if not con_ns:                       # y si no, Cosmic Clarity sharpen: el de menor FWHM sin ringing
        cc = [x for x in ok if x["proceso"] == "cosmic_clarity"]
        con_ns = [min(cc, key=lambda x: x["metricas"]["fwhm_px"] or 99)] if cc else []
    mejor = (max(con_ns, key=lambda x: x["preset"].get("nonstellar", x["preset"].get("stellar_amount", 0))) if con_ns else
             next((x for x in ok if x["preset"].get("correct_only")), None))
    if mejor:
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: FWHM {m0['fwhm_px']} → {mejor['metricas']['fwhm_px']} px, sin ringing nuevo"
                       + ("" if mejor["preset"].get("correct_only") else
                          f" y gusanos ×{mejor['metricas'].get('gusanos')}")
                       + ". Míralo a 1:1 en el objeto débil (textura «crujiente») y en estrellas brillantes.")
    else:
        r["motivo"] = "Ninguno cumple (ver no_cumple): prueba nonstellar más bajo, o solo corrección, y revisa a ojo."
    r["leyenda"] = ("fwhm_px: FWHM mediana de estrellas aisladas. anillo_oscuro_pct: parte del anillo de 3–12 px alrededor "
                    "de las brillantes por debajo del cielo − 3σ (ringing). gusanos / contraste: alta frecuencia del "
                    "cielo / del objeto frente a BXT con no estelar 0 (> 1,3 en el cielo = textura nueva). Si BXT crea "
                    "gusanos, NoiseX los acentúa: bajar BXT, no subir el denoise. La vista NO ha cambiado: "
                    "aplicarCandidato(id).")
    r["rc_astro"] = {k: v for k, v in _rc.estado().items() if k in ("version", "exe")}
    if syqon:
        r["syqon"] = {k: v for k, v in _syqon.estado().items() if k in ("version", "exe")}
    return _galeria(r, p, "diferencia")


def aplicarCandidato(ctx, id, vista=None, forzar=False):
    """Pone en la vista el candidato 'id' de la última comparación (exactamente el que se midió, con deshacer)."""
    a, datos = _cargar_candidato(id)
    if datos.get("aviso_recorte") and not forzar:
        # M31, 17 dic 2026: Qwen4 aplicó un gradiente pese al aviso y las franjas del drizzle salieron en la final.
        raise RuntimeError("No aplico este gradiente: salió con AVISO_RECORTE (" + str(datos["aviso_recorte"])[:200] +
                           "). Recorta antes (revisarRecorte con los alineados y usa los *_rec, o recortarVista) y vuelve a "
                           "comparar. forzar=true sólo si el usuario lo pide.")
    d = _doc(ctx, vista) if vista else None
    if d is None and datos.get("uid"):
        d = ctx.get_document(datos["uid"])
        d = _base(d) if d is not None else None
    if d is None:
        d = _doc(ctx)
    if M.huella(d.image) != datos.get("huella_base"):
        # IC 1396 (14 nov 2026): Qwen comparó el gradiente de cinco capas seguidas y luego aplicó los cinco; cada comparación
        # del mismo tipo sustituye los candidatos de la anterior y fallaron cuatro.
        otra = datos.get("uid") and getattr(d, "uid", None) and datos.get("uid") != d.uid
        if otra:
            v = ctx.get_document(datos["uid"])
            raise RuntimeError(f"El candidato '{id}' es de la última comparación, hecha sobre "
                               f"'{_nombre(_base(v)) if v is not None else datos['uid']}', no sobre esta vista: y esa "
                               "vista ha cambiado desde entonces (o se volvió a comparar). Usa los candidatos de la "
                               "comparación hecha sobre esta vista, o repítela.")
        raise RuntimeError("La vista ha cambiado desde la comparación (otra imagen o ya se aplicó algo): repite la comparación.")
    lineal_antes = str(id).startswith("ruido_") and M.lineal(_p(d.image)[:, ::8, ::8])
    d.apply_edit(a.astype(np.float32, copy=False), metadata={}, step_name=f"SetiAstroPilot: {datos.get('nombre', id)}")
    if lineal_antes:
        _anotar_ruido_lineal()
    if str(id).startswith("fondo_"):
        _FONDO_PENDIENTE.clear()
    if str(id).startswith("color_"):
        _anotar_color_lineal(ctx, vista)          # referencia del aviso de color de exportarFinal
        if "White Balance" not in str(datos.get("nombre", "")):
            _anotar_espectral(d, str(datos.get("nombre", id)))
    if str(id).startswith(("combinacion_", "paleta_")):
        _INYECCION["hecha"] = True
    if str(id).startswith("combinacion_") and _COLOR_REF.get("rg"):
        # 29 nov 2026 (IC 434 HaRGB): el Hα en el rojo sube el R/G a propósito (×1,3) y exportarFinal lo negaba contra el
        # RGB lineal de antes. La combinación ya controla su R/G (margen por tipo); desde aquí la referencia es la
        # imagen combinada, y el aviso vigila sólo lo que venga después (saturación, contraste…).
        try:
            q = _p(d.image)
            rg = _rg_objeto(q[:, ::4, ::4], True)
            if rg:
                _COLOR_REF.update(rg=rg, vista=_nombre(d), forma=tuple(np.shape(q)[1:]), negado=False,
                                  donde="la imagen recién combinada con el Hα")
        except Exception:
            pass
    if str(id).startswith("paleta_"):
        # 25 nov 2026 (IC 1396 Natural): una paleta cambia el color a propósito; el control de R/G contra el RGB lineal
        # negó la primera exportación (0,52 frente a 1,20). Tras una paleta no hay referencia de color.
        _COLOR_REF.clear()
    m = M.cielo(_p(d.image))
    r = {"aplicado": str(id), "metodo": datos.get("nombre"), "proceso": datos.get("proceso"),
         "preset": datos.get("preset"), "vista": _nombre(d), "medidas": M.sin_privado(m),
         "nota": "Guarda esta versión con guardarImagen (v1, v2…) antes del paso siguiente."}
    vis = (datos.get("metricas") or {}).get("visibles_pct")
    if str(id).startswith("estrellas_red_") and vis is not None and vis < _debil.VISIBLES_OBJETIVO[None]:
        r["aviso"] = (f"Este candidato deja visibles sólo el {vis} % de las estrellas (objetivo 80–90 %, regla de Rafael): "
                      "faltarán estrellas en el final. Dilo en el informe, o deshaz y elige otro.")
    return r


# --- Pasos sencillos (un proceso de SASpro con lo que pide la guía) -----------------------------------------

def quitarPatron2px(ctx, vista=None):
    """L7/L14: quita el patrón fijo de periodo 2 px (filas, columnas y diagonal alternas: resto de la matriz Bayer de un
    master OSC) de cada canal de la vista, con deshacer. Sirve para capas ya separadas o ya sin ruido: tras un denoise
    fuerte la malla pasa del 1 % al 15 % de la escala fina (IC 1396, 15 nov 2026). desmezclarDualBand ya lo hace."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    q = np.empty_like(p)
    pct = []
    for i in range(p.shape[0]):
        pt = M.patron_2px(p[i])
        hp = p[i] - M._caja(p[i], 1)
        pct.append(_r(100.0 * float(np.std(pt[::3, ::3])) / max(float(np.std(hp[::3, ::3])), 1e-12), 2))
        q[i] = np.clip(p[i] - pt, 0, 1)
    d.apply_edit(_a_sas(q, d.image), metadata={}, step_name="SetiAstroPilot: quitar patrón de 2 px")
    return {"vista": _nombre(d), "patron_pct_escala_fina": pct,
            "nota": "Con deshacer. Por encima del ~5 % la malla se ve a 1:1; por debajo del 1 % no se nota."}


def quitarVerde(ctx, vista=None, cantidad=1.0, modo="avg", metodo="propio", forzar=False):
    """NL3 SCNR. metodo 'propio' (por defecto): el SCNR clásico, solo baja G hasta la media (avg) o el máximo (max) de
    R y B; no toca R ni B. metodo 'sas': Remove Green de SASpro con preserve_lightness, que en M31 subió R y B (cielo de
    G +4 % a G −3,5 %, magenta). Con deshacer; devuelve cielo por canal y dominante antes y después."""
    if metodo == "sas":
        return _con_color(ctx, vista, "remove_green", {"amount": float(cantidad), "mode": modo, "preserve_lightness": True})
    d = _doc(ctx, vista)
    p = _p(d.image)
    if p.shape[0] != 3:
        raise RuntimeError("SCNR necesita una imagen en color.")
    k = float(np.clip(cantidad, 0, 1))
    r_, g, b = p
    tope = np.maximum(r_, b) if modo == "max" else np.minimum(r_, b) if modo == "min" else 0.5 * (r_ + b)
    # El exceso de verde se mide suavizado (casi gaussiano, radio ~8 px): píxel a píxel, min(G, media) recorta la mitad
    # positiva del ruido y deja el cielo con G por debajo de R y B (M31: dominante del 2,8 % al 5,9 %, magenta; con caja
    # 5×5 aún 3,7 %). El verde verdadero (dominante o ruido de color grueso) es de escala grande y no se pierde.
    exceso = np.maximum(M.suave((g - tope).astype(np.float32), 16), 0)
    antes0 = _color(d)
    cie = antes0["cielo_RGB"] if antes0 else None
    if cie and cie[1] <= (max(cie[0], cie[2]) if modo == "max" else 0.5 * (cie[0] + cie[2])) and not forzar:
        # IC 1396 (14 nov 2026): el cielo ya tenía G por debajo de R y B y el SCNR subió la dominante de 1,2 a 2,1 %.
        return {"vista": _nombre(d), "aplicado": False, "antes": antes0,
                "aviso": "El cielo no tiene exceso de verde (G ≤ media de R y B): no hace falta SCNR. forzar: true para "
                         "aplicarlo igualmente (p. ej. verde sólo en la nebulosa)."}
    q = p.copy()
    q[1] = np.clip(g - k * exceso, 0, 1)
    antes = _color(d)
    d.apply_edit(_a_sas(q, d.image), metadata={}, step_name=f"SetiAstroPilot: SCNR {modo} {k:g}")
    return {"vista": _nombre(d), "metodo": "propio", "modo": modo, "cantidad": k,
            "verde_bajado_pct": _r(100.0 * float((g - q[1]).mean()) / max(float(g.mean()), 1e-9), 2),
            "antes": antes, "despues": _color(d), "nota": "Con deshacer."}


def _color(d):
    """Cielo por canal (celdas más oscuras), dominante del cielo y medianas por canal: para ver qué hizo un paso de color."""
    p = _p(d.image)[:, ::2, ::2]
    if p.shape[0] < 3:
        return None
    c = M.cielo(p)
    cie = M.cielo_por_canal(p, c["_celdas"])
    m = sum(cie) / 3 or 1e-9
    return {"cielo_RGB": [_r(x, 6) for x in cie], "dominante_cielo_pct": _r(100 * (max(cie) - min(cie)) / m, 1),
            "mediana_RGB": [_r(float(np.median(p[i, ::2, ::2])), 6) for i in range(3)]}


def _con_color(ctx, vista, proceso, preset):
    d = _doc(ctx, vista)
    antes = _color(d)
    r = procesoSAS(ctx, proceso, preset, vista)
    if antes:
        r["antes"], r["despues"] = antes, _color(d)
    return r


def neutralizarFondo(ctx, vista=None, rect=None):
    """Neutraliza el fondo (Background Neutralization). rect opcional [x0, y0, x1, y1] de cielo limpio."""
    d = _doc(ctx, vista)
    preset = {"mode": "auto"}
    if rect:
        h, w = d.image.shape[:2]
        x0, y0, x1, y1 = _rect(rect, w, h)
        preset = {"mode": "rect", "rect_norm": [x0 / w, y0 / h, (x1 - x0) / w, (y1 - y0) / h]}
    return _con_color(ctx, vista, "background_neutral", preset)


_ESTRECHA = ("HA", "H-A", "HALPHA", "H-ALPHA", "OIII", "O3", "SII", "S2", "HB", "HBETA", "DUO", "DUAL", "TRI", "QUAD",
             "EXTREME", "ULTIMATE", "ENHANCE", "ALP", "NBZ", "L-PRO", "LPRO", "3NM", "5NM", "6NM", "7NM", "NARROW")


_RAYAS = ("HA", "H-A", "HALPHA", "H-ALPHA", "OIII", "O3", "SII", "S2", "HB", "HBETA", "3NM", "5NM", "6NM", "7NM",
          "NARROW")


def _filtro_estrecho(cab):
    """El FILTER de la cabecera es de banda estrecha, dual, tri o quad band (None si no hay FILTER). Los «Triband RGB»
    (Antlia Triband RGB Ultra y parecidos: tres bandas anchas R, G y B con los huecos de la contaminación) son de banda
    ancha: 17 dic 2026, M31 con Qwen4, «TRI» los tomaba por banda estrecha y calibrarColor comparar se negaba."""
    f = str(cab.get("FILTER") or "").strip().upper().replace(" ", "").replace("_", "")
    if not f or f in ("NOFILTER", "NONE", "CLEAR", "L", "LUM", "LUMINANCE", "R", "G", "B", "RGB", "UVIR", "UV/IR",
                      "UVIRCUT", "IRCUT"):
        return False if f else None
    if "RGB" in f.replace("-", "") and not any(k in f for k in _RAYAS):
        return False                              # Triband RGB, RGB Ultra…: banda ancha
    return any(k in f for k in _ESTRECHA)


_ESPECTRAL_HECHA = {}     # uid de la vista → (paso, nº de pasos de deshacer tras aplicarla)
_PASO_ESPECTRAL = ("espectrofotom", "SPCC", "SFCC", "SSSC", "Spectral", "Spectro")


def _clave_vista(d):
    return getattr(d, "uid", None) or id(d)


def _anotar_espectral(d, paso):
    try:
        _ESPECTRAL_HECHA[_clave_vista(d)] = (paso, _n_deshacer(d))
    except Exception:
        pass


def _espectral_aplicada(d):
    """Nombre del paso si la vista ya tiene una calibración espectrofotométrica (SPCC, SFCC, SSSC o la propia): por el
    historial de deshacer o por la marca que dejan calibrarColorEspectral, aplicarCandidato color_ y procesoSAS sfcc/sssc
    (que deja de valer si se deshizo). None si no."""
    try:
        for x in reversed([str(x[2]) for x in d._undo]):
            if "White Balance" not in x and any(k.lower() in x.lower() for k in _PASO_ESPECTRAL):
                return x
    except Exception:
        pass
    m = _ESPECTRAL_HECHA.get(_clave_vista(d))
    if m:
        n = _n_deshacer(d)
        if n is None or m[1] is None or n >= m[1]:
            return m[0]
    return None


def calibrarColor(ctx, vista=None, modo="star", umbral=50.0, matriz=False, fuerza_matriz=0.7, forzar=False,
                  comparar=False, filtros=None, sensor="IMX571", blanco="G2V"):
    """L12 color, plan B (10 dic 2026): sólo si calibrarColorEspectral, la obligatoria, falla o no cumple. White Balance
    de SASpro por estrellas (neutraliza el fondo y lleva las estrellas al blanco). En lineal, después del gradiente y antes del ruido. matriz=True: matriz avanzada 3×3 (estrellas mejor
    ajustadas, pero en nebulosas de emisión mueve Hα hacia naranja; nunca con banda estrecha/dual band).
    Prueba IC 405 OSC (30 nov 2026): por estrellas ≈ SFCC tras estirar (ΔE 2,6 en la nebulosa).
    comparar=True (imagen resuelta): candidatos White Balance por estrellas, la espectrofotométrica propia, SPCC y SSSC
    de SASpro (sin ventana desde la 2.1.3), juzgados por el color que queda en estrellas de Gaia que ninguno ha usado
    para calibrar (la propia calibra con la mitad par y se mide con la impar). filtros/sensor/blanco: la cadena, como
    en calibrarColorEspectral. La vista no cambia: aplicarCandidato(id)."""
    d = _doc(ctx, vista)
    p = _p(d.image)
    if p.shape[0] != 3:
        raise RuntimeError("calibrarColor necesita una imagen RGB de tres canales.")
    if not M.lineal(p[:, ::4, ::4]) and not forzar:
        raise RuntimeError("La imagen ya está estirada: el balance de color va en lineal, antes del estirado (corregirlo "
                           "al final queda a medias y recorta más). Calibra la lineal; forzar=true sólo si no la hay.")
    if comparar:
        return _color_candidatos(ctx, d, umbral, filtros, sensor, blanco)
    hecha = _espectral_aplicada(d)
    if hecha and not forzar:
        # 17 dic 2026, M31 con Qwen4: SPCC aplicada, luego el White Balance encima → núcleo rosa (R altos).
        raise RuntimeError(f"Esta vista ya tiene el color calibrado ({hecha}): un White Balance encima deshace la "
                           "calibración espectrofotométrica (M31, 17 dic 2026: núcleo rosa). No hace falta más color "
                           "en lineal; si la anterior salió mal, deshacer primero. forzar=true sólo si el usuario lo pide.")
    preset = {"mode": modo, "threshold": float(umbral)}
    aviso = None
    if matriz:
        est = _filtro_estrecho(_cabecera(d))
        if est:
            raise RuntimeError("Matriz avanzada con un filtro de banda estrecha o dual band: mueve las rayas de emisión. "
                               "Usa el balance por estrellas sin matriz (o ninguno en banda estrecha pura).")
        preset.update(use_color_matrix=True, matrix_strength=float(fuerza_matriz))
        aviso = ("Matriz avanzada: ajusta mejor las estrellas, pero en nebulosas de emisión desplaza Hα hacia naranja y "
                 "puede dejar el cielo rojizo. Compárala con el balance sin matriz antes de quedártela.")
    r = _con_color(ctx, vista, "white_balance", preset)
    neg = _wb_sin_recortar_negros(d, p)
    if neg:
        r["negros"] = neg
        if neg.get("despues"):
            r["despues"] = neg.pop("despues")
    if aviso:
        r["aviso"] = (r.get("aviso") + " " if r.get("aviso") else "") + aviso
    _anotar_color_lineal(ctx, vista)             # referencia del aviso de color de exportarFinal
    r["plan_b"] = ("Balance por estrellas: la guía pide calibrarColorEspectral (SFCC) y éste sólo si aquélla falla o no "
                   "cumple; dilo en el informe.")
    r.setdefault("nota", "Color calibrado en lineal. El estirado, enlazado (el mismo para los tres canales): uno por "
                 "canal deshace la calibración.")
    return r


def _color_candidatos(ctx, d, umbral, filtros, sensor, blanco):
    """calibrarColor(comparar=true). Vara de medir: las ganancias R/G y B/G que la calibración propia aún aplicaría
    con la mitad impar de las estrellas (cruce con Gaia, espectros XP o plantillas, la cadena de filtros × QE). Un
    candidato bien calibrado deja 1 y 1: residuo 0 %. La vara es nuestra fotometría: favorece algo a lo que mide igual
    (la propia, aunque calibra con la otra mitad)."""
    ok_wcs, motivo = _estado_wcs(d)
    if not ok_wcs:
        raise RuntimeError(f"Comparar la calibración de color necesita la imagen resuelta ({motivo}): "
                           "resolverAstrometria primero.")
    CE = _color_esp
    p = _p(d.image).astype(np.float32)
    cab, wcs = _cabecera(d), CE._wcs(d)
    if filtros is None or (isinstance(filtros, str) and not filtros.strip()):
        filtros = CE._cadena_osc(cab) if CE._es_osc(cab) else "astrodon_e"
    fil = CE._cadena(filtros)
    # Con curvas de cámara a color, sin QE aparte (ya la llevan): la propia, el juez y la SPCC de SASpro igual. 27 dic 2026.
    sensor_usado, aviso_qe = CE.sensor_de_cadena(fil, sensor)
    if _filtro_estrecho(cab):
        raise RuntimeError("Banda estrecha o dual band: la calibración espectrofotométrica con filtros de banda ancha no "
                           "vale. Usa calibrarColor sin comparar (o ninguna).")

    def cielo_rgb(q):
        qq = q[:, ::2, ::2]
        return M.cielo_por_canal(qq, M.cielo(qq)["_celdas"])

    def propia(q):
        r = CE._medir_color(q, cab, wcs, fil, sensor, None, blanco, mitad=0)
        if r["no_cumple"]:
            raise RuntimeError("la propia (mitad par) no cumple: " + "; ".join(r["no_cumple"]))
        gR, gB = r["_g"]
        return CE._aplicar_ganancias(q, gR, gB, cielo_rgb(q))[0]

    pre = {"white_reference": blanco, "r_filter": fil[0], "g_filter": fil[1], "b_filter": fil[2],
           "lp_filter": "(None)", "lp_filter2": "(None)", "neutralize": True, "auto_sigma": True}
    pre_sfcc = _preset_cadena_sas(pre, fil, sensor_usado)
    lista = [("White Balance por estrellas (SASpro)", "white_balance", {"mode": "star", "threshold": float(umbral)}),
             ("Espectrofotométrica propia", "espectral_propia", {}, propia),
             ("SPCC de SASpro", "sfcc", pre_sfcc),
             ("SSSC de SASpro", "sssc", {k: v for k, v in pre_sfcc.items() if k != "sensor"})]
    def medir(q):
        sas = dict(_ULTIMA_ESPECTRAL)        # lo que dijo SASpro de la SPCC/SSSC que se acaba de probar
        _ULTIMA_ESPECTRAL.clear()
        r = CE._medir_color(q, cab, wcs, fil, sensor, None, blanco, mitad=1)
        gR, gB = r["_g"]
        rR, rB = 100.0 * (1.0 / gR - 1.0), 100.0 * (1.0 / gB - 1.0)
        cie = cielo_rgb(q)
        m = float(np.mean(cie)) or 1e-9
        return {"residuo_R_pct": _r(rR, 2), "residuo_B_pct": _r(rB, 2), "residuo_pct": _r(max(abs(rR), abs(rB)), 2),
                "dispersion_estrella_pct": r["dispersion_estrella_pct"], "estrellas_juez": r["usadas"],
                "dominante_cielo_pct": _r(100 * (max(cie) - min(cie)) / m, 1), "_no_cumple_juez": r["no_cumple"],
                **({"sasp": sas} if sas else {}), **M.recortes(q)}

    _ULTIMA_ESPECTRAL.clear()
    r = _comparar(ctx, d, "color", lista, medir)
    try:
        r["antes"] = medir(p)
    except Exception as e:
        r["antes"] = {"error": str(e)[:160]}
    for x in r["candidatos"]:
        m = x["metricas"]
        fal = list(m.pop("_no_cumple_juez", []) or [])
        if (m.get("dominante_cielo_pct") or 0) > 5:
            fal.append(f"cielo teñido ({m['dominante_cielo_pct']} % entre canales)")
        x["no_cumple"] = fal
    r.get("antes", {}).pop("_no_cumple_juez", None)
    ok = [x for x in r["candidatos"] if not x["no_cumple"] and x["metricas"].get("residuo_pct") is not None]
    if ok:
        mejor = min(ok, key=lambda x: x["metricas"]["residuo_pct"])
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: el menor color residual en las estrellas de control "
                       f"({mejor['metricas']['residuo_pct']} %). A menos de 1 % de diferencia, todas valen: mira la "
                       "nebulosa en las miniaturas.")
    else:
        r["motivo"] = "Ningún candidato cumple (ver no_cumple y errores): calibrarColor sin comparar."
    r["cadena"] = {"filtros": list(fil), "sensor": sensor_usado or CE.SENSOR_PLANO, "blanco": blanco}
    if "osc_camera" in pre_sfcc:
        r["cadena"]["osc_camera"] = pre_sfcc["osc_camera"]
    if aviso_qe:
        r["aviso"] = (r.get("aviso") + " " if r.get("aviso") else "") + aviso_qe
    r["leyenda"] = ("residuo_R/B_pct: color que aún le queda a las estrellas de control (mitad impar, cruzadas con Gaia) "
                    "frente a su color esperado con esta cadena; 0 = calibrado. La propia calibra con la mitad par. La "
                    "vara es nuestra fotometría: a igualdad, no es prueba de que SASpro lo haga peor. La vista NO ha "
                    "cambiado: aplicarCandidato(id).")
    return _galeria(r, p)


def _preset_cadena_sas(pre, fil, sensor):
    """Preset de la SPCC de SASpro para la cadena fil. SASpro 2.3.5+: osc_camera explícita (la cámara cuyas curvas son
    fil, o "" con filtros mono, que si no se queda la cámara guardada en la ventana). Con una cadena OSC, el sensor
    plano (sus curvas llevan la QE; SASpro < 2.3.5 pide un sensor y con el IMX571 lo contaba dos veces)."""
    CE = _color_esp
    out = dict(pre)
    osc = CE.es_cadena_osc(fil)
    if osc:
        try:
            plano = CE.SENSOR_PLANO in CE._curvas()
        except Exception:                    # sin SASP_data a mano (pruebas): la que tiene toda SASpro reciente
            plano = True
        if plano:
            out["sensor"] = CE.SENSOR_PLANO
        elif sensor:
            out["sensor"] = sensor
    else:
        out["sensor"] = sensor or "IMX571"
    if _sas_al_menos(2, 3, 5):
        if not osc:
            out["osc_camera"] = ""
        else:
            cam = CE.camara_osc(fil)
            if cam:
                out["osc_camera"] = cam      # si no, SASpro la saca de las curvas R, G, B
    return out


def _wb_sin_recortar_negros(d, antes):
    """El White Balance de SASpro resta el fondo hasta dejar el cielo casi en 0 y recorta a 0 la cola negativa del
    ruido: LBN 788 (9 dic 2026), B con el cielo a ~2,5σ de 0 y el 0,57 % de los píxeles a 0 (1 % tras la BXT
    completa). Como el balance es afín por canal (ganancia y resta del fondo), se ajusta a·antes + b en los píxeles
    sin recortar y se rehace desde la imagen de antes con el mismo pedestal en los tres canales (el cielo sigue
    neutro), lo justo para que no quede más del 0,01 % a 0. Devuelve None si no hubo recorte."""
    q = _p(d.image)
    if q.shape != antes.shape or q.shape[0] != 3:
        return None
    ceros = [float((q[i, ::2, ::2] <= 0).mean()) for i in range(3)]
    if max(ceros) < 1e-3:
        return None
    out = np.empty_like(antes)
    ajuste = []
    for i in range(3):
        x = antes[i, ::3, ::3].ravel().astype(np.float64)
        y = q[i, ::3, ::3].ravel().astype(np.float64)
        ok = (y > 1e-7) & (y < 0.98) & (x < 0.98)
        if ok.sum() < 1000:
            return {"aviso": "No se pudo rehacer el balance sin recortar negros (pocos píxeles válidos).",
                    "ceros_pct_RGB": [_r(100 * c, 3) for c in ceros]}
        # lstsq en float64: np.polyfit con millones de píxeles float32 dio una recta falsa en B (a 0,21 en vez de 2,12).
        (a, b), *_ = np.linalg.lstsq(np.c_[x[ok], np.ones(int(ok.sum()))], y[ok], rcond=None)
        res = float(np.std(y[ok] - (a * x[ok] + b)))
        if res > 0.02 * float(np.std(y[ok])) + 1e-7:
            return {"aviso": "El balance no es afín por canal: se deja como lo dejó SASpro, con negros recortados.",
                    "ceros_pct_RGB": [_r(100 * c, 3) for c in ceros]}
        out[i] = a * antes[i] + b
        ajuste.append((float(a), float(b)))
    ped = max(0.0, -min(float(np.quantile(out[i, ::2, ::2], 1e-4)) for i in range(3)))
    out = np.clip(out + ped, 0, 1)
    d.apply_edit(_a_sas(out, d.image), metadata={},
                 step_name=f"SetiAstroPilot: White Balance sin recortar negros (pedestal {ped:.6f})")
    return {"recortados_por_sas_pct_RGB": [_r(100 * c, 3) for c in ceros],
            "pedestal": _r(ped, 6), "ganancias_RGB": [_r(a, 4) for a, _ in ajuste],
            "ceros_pct_RGB": [_r(100 * float((out[i, ::2, ::2] <= 0).mean()), 3) for i in range(3)],
            "nota": "Rehecho desde la imagen de antes con el mismo balance y un pedestal común: sin la cola negativa "
                    "del ruido recortada (deshacer quita este paso y deja el de SASpro).",
            "despues": _color(d)}


def _pct_estrellas(d):
    """% de píxeles de estrella (grupos de picos > 5σ): < 0,5 en una starless (ver medidas.pct_estrellas)."""
    return M.pct_estrellas(_p(d.image)[:, ::2, ::2])


def _estrellas_mp(d):
    """Estrellas fuertes por megapíxel (medidas.estrellas_fuertes_mp): con estrellas 171–835, sin estrellas 0,1–1,3, en
    lineal y estirada. Para decidir si una vista está sin estrellas; el % de píxeles se confunde con los grumos."""
    return M.estrellas_fuertes_mp(_p(d.image)[:, ::2, ::2])


def _gemelas_con_estrellas(ctx, d):
    """Otras vistas abiertas del mismo tamaño y con estrellas. Primero las imágenes completas (master, versiones con
    estrellas) y al final las de sólo estrellas: en M31 el resolvedor Gaia no encontró nada en la capa de estrellas
    lineal y sí en la imagen completa."""
    forma = np.shape(d.image)[:2]
    cands = [x for x in _docs(ctx) if x is not d and np.shape(x.image)[:2] == forma]
    cands = [x for x in cands if _pct_estrellas(x) > 0.5]
    cands.sort(key=lambda x: (1 if ("estrell" in _nombre(x).lower() or "stars" in _nombre(x).lower()) else 0))
    return cands


def _a_grados(v, es_ra):
    """RA/Dec en cualquier formato habitual -> grados (float) o None. Un número va en grados (como RA, DEC y CRVAL en
    FITS); un texto sexagesimal ('00h42m44s', '0 42 44.3', '00:42:44') va en horas para la RA y en grados para la Dec
    ('+41d16m09s', '+41°16′09″'). SASpro rechazaba '00h42m44s' («RA/Dec fields are invalid/empty»)."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().lower()
    try:
        return float(s)
    except ValueError:
        pass
    signo = -1.0 if s.startswith("-") else 1.0
    nums = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", s)]
    if not nums:
        return None
    g = nums[0] + (nums[1] / 60 if len(nums) > 1 else 0) + (nums[2] / 3600 if len(nums) > 2 else 0)
    return g * 15.0 if es_ra else signo * g


def _sexagesimal(grados, es_ra):
    """Grados -> 'HH:MM:SS.ss' (RA, en horas) o '±DD:MM:SS.s' (Dec). SASpro acepta la RA «en horas o grados» y un
    número ≤ 24 lo toma por horas: 10,68° se leía como 10,68 h = 160° y la pasada con semilla fallaba (M31)."""
    v = (grados / 15.0) % 24.0 if es_ra else abs(grados)
    h = int(v)
    m = int((v - h) * 60)
    s = (v - h - m / 60.0) * 3600.0
    if s >= 59.995:
        s, m = 0.0, m + 1
    if m >= 60:
        m, h = 0, h + 1
    if es_ra:
        return f"{h % 24:02d}:{m:02d}:{s:05.2f}"
    return f"{'-' if grados < 0 else '+'}{h:02d}:{m:02d}:{s:04.1f}"


def _copiar_wcs(origen, destino):
    mo, md = _meta(origen), _meta(destino)
    for k in ("wcs", "wcs_header", "sip_wcs", "original_wcs"):
        if mo.get(k) is not None:
            md[k] = mo[k]
    h, w = md.get("fits_header") or md.get("original_header"), mo.get("wcs_header")
    if h is not None and w is not None:
        try:
            for k in w.keys():
                if k not in ("SIMPLE", "BITPIX", "NAXIS", "NAXIS1", "NAXIS2", "NAXIS3", "EXTEND", "COMMENT", "HISTORY", ""):
                    h[k] = w[k]
        except Exception:
            pass


class _solver_sin_ventanita:
    """16 dic 2026 (SASpro 2.3.0.post2): un plate_solve sin ventana sobre un recorte de 600 px tumbó SASpro. La ventanita
    de estado del solucionador (plate_solver._SolveStatusPopup.update_text) llama a processEvents, que atiende la
    siguiente línea de estado del hilo del solucionador, que vuelve a llamar a update_text… hasta desbordar la pila
    (saspro_crash.log: update_text → _on_status → _set_status_ui → _status_popup_open, en bucle). Mientras resolvemos,
    se apaga esa ventanita con el interruptor que trae SASpro para los guiones (set_status_popup_enabled, también en la
    2.2.3): el texto va al registro en vez de a la ventana. Se deja como estaba al terminar."""

    def __enter__(self):
        self.ps = None
        try:
            from setiastro.saspro import plate_solver as ps
            self.ps, self.antes = ps, bool(getattr(ps, "SUPPRESS_STATUS_POPUP", False))
            ps.set_status_popup_enabled(False)
        except Exception:
            self.ps = None
        return self

    def __exit__(self, *exc):
        if self.ps is not None:
            try:
                self.ps.set_status_popup_enabled(not self.antes)
            except Exception:
                pass
        return False


def resolverAstrometria(ctx, vista=None, ra=None, dec=None, escala=None, solucionador="gaia_only", ciega=False,
                        focal=None):
    """L8: plate solve de SASpro. Por defecto con su índice Gaia local (gaia_only): ASTAP y astrometry.net sólo si se
    piden y están configurados en SASpro. Semilla: ra/dec/escala dados, o los de la cabecera (RA/DEC u OBJCTRA/OBJCTDEC,
    FOCALLEN + XPIXSZ); ciega: true sin semilla. Una starless no tiene estrellas: se resuelve la vista gemela con
    estrellas (misma forma) y se copia su astrometría."""
    d = _doc(ctx, vista)
    if solucionador not in ("gaia_only", "both", "astap_only", "astrometry_only"):
        raise ValueError("solucionador: gaia_only, both, astap_only o astrometry_only.")
    # Escala: la de la cabecera (FOCALLEN × XPIXSZ × XBINNING, o CDELT1) manda; la dada se limpia (texto, °/px) y se
    # comprueba. Con focal (mm) y el XPIXSZ de la cabecera también sale.
    cab0 = _cabecera(d)
    esc_cab, avisos = (_escala(cab0) if cab0 else None), []
    if esc_cab is None and focal:
        try:
            px = float(cab0.get("XPIXSZ") or cab0.get("PIXSIZE") or 0) * max(1, int(cab0.get("XBINNING") or 1))
            f = float(re.search(r"\d+(?:[.,]\d+)?", str(focal)).group(0).replace(",", "."))
        except (AttributeError, TypeError, ValueError):
            px = f = 0
        if px > 0 and f > 0:
            esc_cab = 206.265 * px / f
            avisos.append(f"Escala de focal {f:g} mm y píxel {px:g} µm (cabecera): {esc_cab:.3f} \"/px.")
        elif f > 0:
            avisos.append("focal dada pero la cabecera no trae XPIXSZ: pasa escala (\"/px) directamente.")
    esc_dada, aviso = _escala_texto(escala)
    if aviso:
        avisos.append(aviso)
    if esc_dada is not None and not (0.1 <= esc_dada <= 30):
        txt_cab = f" La de la cabecera es {esc_cab:.3f} \"/px: no pases escala." if esc_cab else (
            " La cabecera no trae focal: pide al usuario la focal del telescopio (mm) y pásala en focal, o la escala "
            "en \"/px (206,265 × píxel µm / focal mm).")
        raise ValueError(f"escala {escala!r} = {esc_dada:g} \"/px no es razonable (entre 0,1 y 30 \"/px).{txt_cab}")
    if esc_dada is not None and esc_cab and abs(esc_dada - esc_cab) / esc_cab > 0.15:
        avisos.append(f"escala {esc_dada:.3f} \"/px no cuadra con la de la cabecera ({esc_cab:.3f}): se usa la de la cabecera.")
        esc_dada = None
    pct = _pct_estrellas(d)
    objetivos = [d]
    if pct < 0.5:                 # M31: starless 0,05–0,19 %, con estrellas 3,6–4,7 %
        objetivos = _gemelas_con_estrellas(ctx, d)
        if not objetivos:
            raise RuntimeError(f"'{_nombre(d)}' no tiene estrellas ({pct:.3f} % de píxeles de estrella: ¿starless?) y no hay "
                               "otra vista abierta del mismo tamaño con estrellas: abre la de estrellas o el master y "
                               "resuelve ese (se copia la astrometría).")
    fallos, r, semilla_cab = [], None, False
    for objetivo in objetivos:
        cab = _cabecera(objetivo) or cab0
        esc = esc_dada if esc_dada is not None else (esc_cab or _escala(cab))
        ra1, dec1 = ra, dec
        if not ciega and (ra1 is None or dec1 is None):
            ra1 = ra1 if ra1 is not None else cab.get("RA") or cab.get("OBJCTRA") or cab.get("CRVAL1")
            dec1 = dec1 if dec1 is not None else cab.get("DEC") or cab.get("OBJCTDEC") or cab.get("CRVAL2")
            semilla_cab = ra is None and ra1 is not None
        preset = {"solver": solucionador}
        try:
            ra_g, dec_g = _a_grados(ra1, True), _a_grados(dec1, False)
        except (TypeError, ValueError):
            ra_g = dec_g = None
        if ciega or ra_g is None or dec_g is None:
            preset["seed_mode"] = "none"
        elif _sas_al_menos(1, 24, 5):
            # 1.24.5: unidades explícitas (una RA decimal ≤ 24 sin unidad se sigue leyendo en horas, como en el diálogo).
            preset.update(seed_mode="manual", ra_deg=float(ra_g), dec_deg=float(dec_g))
        else:
            preset.update(seed_mode="manual", ra=_sexagesimal(ra_g, True), dec=_sexagesimal(dec_g, False))
        if esc:
            preset["scale"] = float(esc)
        try:
            with _solver_sin_ventanita():
                r = procesoSAS(ctx, "plate_solve", preset, getattr(objetivo, "uid", None) or _nombre(objetivo))
            break
        except Exception as e:
            fallos.append(f"'{_nombre(objetivo)}' (estrellas {_pct_estrellas(objetivo):.2f} %, semilla "
                          f"{preset.get('seed_mode')}, escala {_r(esc, 3) if esc else None}): {e}")
    if r is None:
        raise RuntimeError("No se ha podido resolver. " + " | ".join(fallos + avisos) + " " +
                           _consejo_astrometria(cab0, esc, esc_dada is not None, preset, solucionador))
    r_extra = {}
    if objetivo is not d:
        r_extra = {"resuelta_en": _nombre(objetivo), "nota": "La vista no tiene estrellas: se resolvió una gemela con "
                                                             "estrellas y se copió su astrometría."}
    if fallos:
        r_extra["intentos_fallidos"] = fallos
    if avisos:
        r_extra["avisos"] = avisos
    if objetivo is not d and _tiene_wcs(objetivo):
        _copiar_wcs(objetivo, d)
    r.update(r_extra, semilla=preset.get("seed_mode") + (" (cabecera)" if semilla_cab else ""),
             escala_usada=_r(esc, 3) if esc else None,
             escala_origen=("dada" if esc_dada is not None else "cabecera") if esc else None,
             vista=_nombre(d), astrometria=_tiene_wcs(d))
    r.pop("aviso", None)
    return r


def _consejo_astrometria(cab, esc, esc_dada, preset, solucionador):
    """Qué hacer cuando el plate solve no encuentra (para el modelo y el usuario)."""
    c = []
    if not esc:
        if cab.get("XPIXSZ") or cab.get("PIXSIZE"):
            c.append("La cabecera no trae FOCALLEN: pide al usuario la focal del telescopio y pásala en focal (mm); la "
                     "escala sale de ella y del XPIXSZ de la cabecera. Sin escala la resolución ciega casi nunca encuentra.")
        else:
            c.append("La cabecera no trae ni focal ni píxel: pide al usuario la escala (\"/px = 206,265 × píxel µm / "
                     "focal mm) y pásala en escala.")
    elif not esc_dada:
        c.append(f"Ya se usó la escala {esc:.3f} \"/px (de la cabecera o de la focal): no la cambies a ciegas.")
    if preset.get("seed_mode") == "none":
        c.append("Sin coordenadas en la cabecera: pasa ra y dec del objeto (de simbad con su nombre; pregunta al "
                 "usuario qué objeto es si no lo sabes).")
    if solucionador == "gaia_only":
        astap = _astap_instalado()
        c.append("Con escala y centro y aun así sin solución: prueba solucionador \"both\"" +
                 (f" (ASTAP está en {astap}; configúralo en SASpro si no lo está)." if astap else
                  "; ASTAP no está instalado: instalarlo (con su base de estrellas D50) y configurarlo en SASpro "
                  "(Preferencias) resuelve casi siempre, también a ciegas."))
    c.append("No repitas la llamada cambiando la escala al azar.")
    return " ".join(c)


def separarEstrellas(ctx, vista=None, motor="auto", lineal=None, unscreen=False, forzar=False, patron=True, ai5=None):
    """L15: separa estrellas con StarNet o DarkStar (remove_stars), SyQon (syqon_starless) o StarXTerminator de RC Astro
    (motor starx). Crea la vista de estrellas aparte y deja la starless en la vista. No separa una imagen que ya está
    sin estrellas (salvo forzar). Con StarX, patron (por defecto) quita antes la malla de 2 px que crece con las
    estrellas brillantes; sin eso StarX deja anillos con malla en su sitio. DarkStar usa los modelos de Cosmic Clarity 5
    si hay licencia (ai5: null = si se puede; false = AI4; motor darkstar_ai5 = AI5 o error)."""
    d = _doc(ctx, vista)
    if not forzar:
        # IC 1396 (25 nov 2026): se volvió a pasar StarX sobre la paleta ya sin estrellas; la capa nueva traía solo
        # restos y se recombinó en lugar de las estrellas buenas del RGB, y quedaron los anillos de las brillantes.
        ya = [v["nombre"] for v in _ESTRELLAS.values() if v.get("de") == _nombre(d)]
        # Estrellas fuertes y no % de píxeles: en lineal el % daba lo mismo con y sin estrellas (prueba en Siril).
        nfe = M.estrellas_fuertes_mp(_p(d.image)[:, ::2, ::2])
        # IC 63 (26 nov 2026): tras deshacer la separación la marca seguía y se negaba con la imagen ya con estrellas:
        # la marca solo vale si las estrellas fuertes no dicen lo contrario.
        # 11 dic 2026: umbral 20σ (con 80 una estirada con estrellas daba 0–1,5/MP y no se separaba).
        if (ya and nfe < 50) or nfe < M.ESTRELLAS_MIN_MP:
            capas = [v["nombre"] for v in _ESTRELLAS.values() if not v.get("recombinada")]
            raise RuntimeError(
                f"'{_nombre(d)}' ya está sin estrellas (" + (f"se separó antes: {', '.join(ya)}; {nfe:.1f} estrellas fuertes por megapíxel" if ya else
                f"{nfe:.1f} estrellas fuertes por megapíxel; una con estrellas da más de 150") + "). Separar otra vez solo saca "
                "restos y ruido. Recombina la capa de estrellas que ya tienes" +
                (f" ({', '.join(capas)})" if capas else "") + " con recombinarEstrellas. forzar: true solo si de verdad "
                "quedan estrellas enteras.")
    if lineal is None:
        lineal = M.lineal(_p(d.image)[:, ::8, ::8])
    antes = {id(x) for x in _docs(ctx)}
    ai5_ok, ai5_motivo = (False, "") if ai5 is False else _ai5_listo("darkstar")
    if motor == "auto":                      # StarX si está RC Astro: StarNet en lineal dejó un 3,9 % de estrellas en la
        # starless de IC 405 (19 nov 2026) y se recombinaron duplicadas. Sin StarX, DarkStar con Cosmic Clarity 5 antes que
        # StarNet (banco del 16 dic 2026, LBN 788 / M31 / IC 1805, lineal y estirada): restos p90 1,5–3,2 % frente a 3,4–6,4 %
        # y halos 0,03–0,15σ frente a 0,11–0,35σ, con la nebulosa y el detalle fino intactos (×1,00).
        motor = "starx" if _rc.hay("sxt") else ("darkstar" if ai5_ok else "starnet")
    nota_motor = None
    if motor == "syqon" and _syqon_sas_instalado() is False:
        # SyQon Starless de SASpro (nadir, de pago) solo si está instalado; si no, el motor por defecto sin avisos (16 dic 2026)
        motor = "starx" if _rc.hay("sxt") else ("darkstar" if ai5_ok else "starnet")
        nota_motor = f"SyQon Starless de SASpro no está instalado (de pago): se usó {motor}."
    if motor == "darkstar_ai5":
        if not ai5_ok:
            raise RuntimeError(ai5_motivo or "Cosmic Clarity 5 no disponible para DarkStar.")
        motor, ai5 = "darkstar", True
    if motor in ("syqon_cli", "axiom"):
        # SyQon Axiom Mini por syqon-cli (SyQon Studio, 22 nov 2026), no el syqon_starless interno de SASpro. Solo sobre
        # imagen ESTIRADA: en lineal la starless salía plana (auto) o con rejilla magenta (identity).
        if lineal:
            raise RuntimeError("SyQon Axiom Mini (syqon_cli) solo funciona sobre imagen estirada: en lineal la starless sale "
                               "plana o con rejilla magenta. Estira primero, o usa motor: starx / starnet en lineal.")
        t0 = time.perf_counter()
        sq = _syqon.estrellas(_p(d.image))
        sl, est = sq["salida"], sq["estrellas"]
        d.apply_edit(_a_sas(sl, d.image), metadata={}, step_name="SyQon Axiom Mini (sin estrellas)")
        m = dict(_meta(d))
        m.pop("file_path", None)
        nombre = f"{_nombre(d)}_estrellas"
        m["display_name"] = nombre
        ctx.open_new_document(_a_sas(est, d.image), metadata=m, name=nombre)
        _anotar_estrellas(ctx, antes, d)
        r = {"proceso": "syqon_cli axiom-mini", "comando": sq["comando"], "vista": _nombre(d),
             "segundos": _r(time.perf_counter() - t0, 1), "cambio": True, "estrellas": "capa de estrellas de SyQon"}
        r["vistas_nuevas"] = [_nombre(x) for x in _docs(ctx) if id(x) not in antes]
        r["vista_activa"] = _reactivar(ctx, d)
        return r
    if motor in ("starx", "sxt", "starxterminator"):
        t0 = time.perf_counter()
        p0 = _p(d.image)
        # IC 1396 Natural9 (25 nov 2026): en las capas de dual band la malla de 2 px crece con la estrella; StarX la
        # tomaba por nebulosa y dejaba en cada estrella brillante un disco con malla y anillo (OIII, SII, Hβ; malla ×3–4).
        # Quitada antes en proporción a la señal, el anillo desaparece. Las estrellas salen del original menos la starless.
        ent = np.stack([M.patron_2px_relativo(c) for c in p0]) if patron else p0
        sl, est = _rc.correr(ent, "sxt", unscreen=bool(unscreen))
        if patron and not unscreen:
            # La malla relativa no sale entera en el perfil de una estrella brillante (σ 2 px): StarX la deja en la
            # starless como un disco de malla fina. Segunda pasada aditiva de ventana 3 sobre la starless, ya plana:
            # malla del anillo 0,015 → 0,0004 y el grano fino cambia un 1,6 % (OIII de IC 1396, 25 nov 2026).
            sl = np.clip(np.stack([c - M.patron_2px(c, 3) for c in np.asarray(sl, dtype=np.float32).reshape(ent.shape)]), 0.0, 1.0)
            # Estrellas = entrada sin malla − starless. NO recortar la starless al original píxel a píxel: el original
            # aún lleva la malla y el ruido, y min(starless, original) volvía a meter la malla junto a las estrellas
            # brillantes (0,002 → 0,14–0,22) y oscurecía el fondo (se capaba el 23–34 % del cielo, el 43–48 % del
            # anillo): anillo oscuro con malla en la paleta final (IC 1396 SASpro, 25 nov 2026).
            est = np.clip(ent - sl, 0.0, 1.0)
        d.apply_edit(_a_sas(sl, d.image), metadata={}, step_name="RC Astro StarXTerminator (sin estrellas)")
        m = dict(_meta(d))
        m.pop("file_path", None)
        nombre = f"{_nombre(d)}_estrellas"
        m["display_name"] = nombre
        ctx.open_new_document(_a_sas(est, d.image), metadata=m, name=nombre)
        _anotar_estrellas(ctx, antes, d)
        r = {"proceso": "rc_sxt", "vista": _nombre(d), "segundos": _r(time.perf_counter() - t0, 1), "cambio": True,
             "patron_2px_relativo": bool(patron),
             "estrellas": "pantalla (unscreen)" if unscreen else ("entrada sin malla − sin estrellas" if patron else "original − sin estrellas")}
        r["vistas_nuevas"] = [_nombre(x) for x in _docs(ctx) if id(x) not in antes]
        r["vista_activa"] = _reactivar(ctx, d)
        if nota_motor:
            r["nota_motor"] = nota_motor
        return r
    if motor == "starnet":
        r = procesoSAS(ctx, "remove_stars", {"tool": motor, "linear": bool(lineal)}, vista)
    elif motor == "darkstar":
        # DarkStar AI4 en lineal subía el fondo 0,2–0,4σ y cambiaba la nebulosa 7–15 veces más que AI5 (detalle fino
        # ×0,77–0,96); AI5 deja ambos como estaban (16 dic 2026). AI5 si hay licencia y no se pide ai5: false.
        usa5 = ai5_ok and ai5 is not False
        r = procesoSAS(ctx, "remove_stars", {"tool": "darkstar", "mode": "unscreen", "ai5": bool(usa5)}, vista)
        r["darkstar"] = "AI5 (Cosmic Clarity 5)" if usa5 else "AI4"
        if not usa5 and ai5 is not False and ai5_motivo:
            r["nota_ai5"] = ai5_motivo + " Se usó DarkStar AI4: en lineal sube el fondo; mejor starx o starnet."
    elif motor == "syqon":
        r = procesoSAS(ctx, "syqon_starless", {"starless_make_stars": True}, vista)
    else:
        raise ValueError("motor: starnet, darkstar (AI5 si hay licencia), darkstar_ai5, syqon (el de SASpro, si tiene el modelo), "
                         "syqon_cli (SyQon Studio, solo estirada) o starx.")
    r["vistas_nuevas"] = [_nombre(x) for x in _docs(ctx) if id(x) not in antes]
    if nota_motor:
        r["nota_motor"] = nota_motor
    _anotar_estrellas(ctx, antes, d)
    # SASpro deja activa la vista nueva de estrellas: sin esto, las llamadas siguientes sin 'vista' irían a ella.
    r["vista_activa"] = _reactivar(ctx, d)
    try:
        pct = _pct_estrellas(d)
        r["estrellas_que_quedan_pct"] = _r(pct, 2)
        if pct > 0.5 and _estrellas_mp(d) >= M.ESTRELLAS_MIN_MP:
            r["aviso"] = (f"La starless conserva un {_r(pct, 1)} % de píxeles de estrella (una buena da < 0,5 %): deshacer y "
                          "repetir con motor: starx" + (" o lineal: true" if not lineal else "") + ". No recombines "
                          "sobre ella: duplicarías las estrellas.")
    except Exception:
        pass
    return r


def cerrarVista(ctx, vista, sin_guardar=False):
    """Cierra una vista. Por seguridad sólo si no tiene pasos de deshacer (sin cambios), salvo sin_guardar: true; aun
    así SASpro podría preguntar si guardar, y un diálogo bloquearía el puente, así que la vista se marca como guardada
    antes. ScriptContext no tiene cerrar: se cierra su subventana."""
    d = _doc(ctx, vista)
    nombre = _nombre(d)
    n = _n_deshacer(d) or 0
    if n and not sin_guardar:
        raise RuntimeError(f"'{nombre}' tiene {n} pasos sin guardar: guárdala (guardarImagen) o pasa sin_guardar: true.")
    # SASpro 1.24.5: ctx.close_document(doc, force). Con force no pregunta (la comprobación de cambios ya está arriba).
    if hasattr(ctx, "close_document"):
        try:
            ctx.close_document(d, force=True)
            return {"cerrada": nombre, "abiertas": [_nombre(x) for x in _docs(ctx)], "metodo": "close_document"}
        except TypeError:
            pass                                   # firma distinta: se sigue con el cierre de la subventana
    sw = None
    for f in ("_find_subwindow_for_doc",):
        try:
            sw = getattr(ctx, f)(d)
        except Exception:
            sw = None
    if isinstance(sw, tuple):                 # SASpro 1.24 devuelve (subventana, vista)
        sw = next((x for x in sw if hasattr(x, "close") and hasattr(x, "widget")), None) or \
            next((x for x in sw if hasattr(x, "close")), None)
    if sw is None:
        raise RuntimeError("No encuentro la ventana de esa vista en SASpro.")
    for marca in ("setModified", "set_modified"):
        try:
            getattr(d, marca)(False)
        except Exception:
            pass
    try:
        d.dirty = False
    except Exception:
        pass
    sw.close()
    abiertas = [_nombre(x) for x in _docs(ctx)]
    return {"cerrada": nombre, "abiertas": abiertas}


def _vista_qt(ctx, d):
    """Widget de la vista (ImageSubWindow) del documento d, o None."""
    try:
        sw = ctx._find_subwindow_for_doc(d)
    except Exception:
        return None
    cand = list(sw) if isinstance(sw, tuple) else [sw]
    for x in list(cand):
        try:
            cand.append(x.widget())
        except Exception:
            pass
    for x in cand:
        if x is not None and any("stretch" in a.lower() for a in dir(x)):
            return x
    return next((x for x in cand if x is not None), None)


def _pantalla(ctx, d, estirado=None):
    """Estirado de pantalla de SASpro en la vista de d. Con estirado False/True lo apaga/enciende (solo pantalla, no
    toca los datos). Lemmon (27 nov 2026): los finales se abrían con «Display-Stretch Applied» y SASpro reestiraba en
    pantalla una imagen ya estirada: cielo gris y ruidoso que no está en el fichero."""
    v = _vista_qt(ctx, d)
    if v is None or not hasattr(v, "set_autostretch"):
        return {"aviso": "no encuentro el estirado de pantalla de esa vista"}
    if isinstance(estirado, str):                 # el MCP puede pasar "false" como texto: bool("false") es True
        estirado = estirado.strip().lower() in ("1", "true", "si", "sí", "yes", "on")
    if estirado is not None:
        v.set_autostretch(bool(estirado))
    return {"estirado_pantalla": bool(getattr(v, "autostretch_enabled", False))}


def activarVista(ctx, vista, estirado_pantalla=None):
    """Pone activa una vista (las llamadas sin 'vista' trabajan sobre la activa). estirado_pantalla false quita el
    autoestirado de pantalla de SASpro (para ver un final ya estirado tal cual)."""
    d = _doc(ctx, vista)
    a = _reactivar(ctx, d)
    if a != _nombre(d):
        raise RuntimeError(f"SASpro no ha activado '{_nombre(d)}' (activa: {a}). Indica 'vista' en cada llamada.")
    return {"vista_activa": a, "pantalla": _pantalla(ctx, d, estirado_pantalla)}


def _reactivar(ctx, d):
    """Vuelve a poner activa la vista d (uid o nombre). Devuelve el nombre de la vista activa al terminar."""
    uid = getattr(d, "uid", None)
    for clave in (uid, _nombre(d)):
        if not clave:
            continue
        try:
            ctx.activate_view(clave)
            break
        except Exception:
            continue
    a = _activo(ctx)
    return _nombre(_base(a)) if a is not None else None


LISTA = {
    "ping": ping,
    "vistas": vistas,
    "imagen": imagen,
    "cabecera": cabecera,
    "estadisticas": estadisticas,
    "previa": previa,
    "verPrevia": verPrevia,
    "analizarMaster": analizarMaster,
    "registro": registro,
    "abrirImagen": abrirImagen,
    "guardarImagen": guardarImagen,
    "exportarFinal": exportarFinal,
    "deshacer": deshacer,
    "rehacer": rehacer,
    "duplicarVista": duplicarVista,
    "activarVista": activarVista,
    "cerrarVista": cerrarVista,
    "procesoSAS": procesoSAS,
    "ayudaProceso": ayudaProceso,
    "gradienteCandidatos": gradienteCandidatos,
    "diagnosticoManchas": diagnosticoManchas,
    "estirarCandidatos": estirarCandidatos,
    "ruidoCandidatos": ruidoCandidatos,
    "nucleoCandidatos": nucleoCandidatos,
    "contrasteCandidatos": contrasteCandidatos,
    "ortonCandidatos": ortonCandidatos,
    "polvoContrasteCandidatos": polvoContrasteCandidatos,
    "brazosDebilesCandidatos": brazosDebilesCandidatos,
    "colorSelectivoCandidatos": colorSelectivoCandidatos,
    "compararFinales": compararFinales,
    "saturacionCandidatos": saturacionCandidatos,
    "colorCurvasCandidatos": colorCurvasCandidatos,
    "fondoCandidatos": fondoCandidatos,
    "nitidezCandidatos": nitidezCandidatos,
    "deconvolucionCandidatos": deconvolucionCandidatos,
    "estirarEstrellas": estirarEstrellas,
    "recombinarEstrellas": recombinarEstrellas,
    "estrellasNebulosaCandidatos": estrellasNebulosaCandidatos,
    "aplicarCandidato": aplicarCandidato,
    "quitarVerde": quitarVerde,
    "quitarPatron2px": quitarPatron2px,
    "reducirEstrellasCandidatos": reducirEstrellasCandidatos,
    "halosCandidatos": halosCandidatos,
    "neutralizarFondo": neutralizarFondo,
    "calibrarColor": calibrarColor,
    "resolverAstrometria": resolverAstrometria,
    "separarEstrellas": separarEstrellas,
}

# Consultas a internet (SIMBAD, Wikipedia, una página): en web.py, como en Siril. Se niegan si la casilla Internet del
# chat está desmarcada (~/.setiastropilot/sin-internet).
import web as _web  # noqa: E402  (web importa este módulo: va al final)

LISTA.update(_web.LISTA_WEB)

# Varios masters (alinear por astrometría, dual band, combinar con el RGB): en multicapa.py, como en Siril.
import multicapa as _multicapa  # noqa: E402

LISTA.update(_multicapa.LISTA_MULTICAPA)

# Máscaras y PixelMath: en mascaras.py.
import mascaras as _mascaras  # noqa: E402

LISTA.update(_mascaras.LISTA_MASCARAS)

# Alinear por estrellas, Cosmetic Correction, pedestal y FWHM: en utilidades.py.
import utilidades as _utilidades  # noqa: E402

LISTA.update(_utilidades.LISTA_UTILIDADES)

# Cometas (27 nov 2026): apilado en estrellas y en el cometa, unión, color y Larson-Sekanina (piezas de comet_stacking).
import cometas as _cometas  # noqa: E402

LISTA.update(_cometas.LISTA_COMETAS)

# Apilado (28 nov 2026): inventario y apilado de subs con candidatos de rechazo, sin el Stacking Suite.
import apilado as _apilado  # noqa: E402

LISTA.update(_apilado.LISTA_APILADO)

# Color espectrofotométrico propio (28 nov 2026): SFCC/SSSC de SASpro 2.0.1 solo tienen ventana.
import color_espectral as _color_esp  # noqa: E402

LISTA.update(_color_esp.LISTA_COLOR)

# Registro de comandos de SASpro en vivo y documentación oficial (14 dic 2026): en comandos.py y documentacion.py.
import comandos as _comandos  # noqa: E402

LISTA.update(_comandos.LISTA_COMANDOS)

# Capas de escala (14 dic 2026): verCapas (ver qué hay en cada capa) y multiescala (ganancias por capa, estilo MLT).
import capas as _capas  # noqa: E402

LISTA.update(_capas.LISTA_CAPAS)
import a_mano as _a_mano   # 14 dic 2026: texto «a mano» en el recomendado (SETIASTROPILOT_A_MANO=0 lo apaga)
_a_mano.envolver(LISTA)


# --- Máscara en las comparaciones (25 nov 2026) ----------------------------------------------------------------------
# Las comparaciones no lineales y la deconvolución aceptan 'mascara' (vista o {tipo, ...}), 'mascara_fuerza' (0–1) y
# 'mascara_invertir'. El estirado y el gradiente no: en lineal, una máscara deja saltos al estirar.
CON_MASCARA = ("ruidoCandidatos", "nucleoCandidatos", "contrasteCandidatos", "ortonCandidatos", "saturacionCandidatos",
               "polvoContrasteCandidatos", "brazosDebilesCandidatos", "colorSelectivoCandidatos", "nitidezCandidatos", "deconvolucionCandidatos",
               "halosCandidatos", "reducirEstrellasCandidatos", "fondoCandidatos")


def _con_mascara(f):
    import functools

    @functools.wraps(f)
    def g(ctx, *a, mascara=None, mascara_fuerza=1.0, mascara_invertir=False, **k):
        if mascara is None:
            return f(ctx, *a, **k)
        _MASCARA.update(spec=mascara, fuerza=mascara_fuerza, invertir=mascara_invertir, ctx=ctx)
        try:
            return f(ctx, *a, **k)
        finally:
            _MASCARA.update(spec=None, ctx=None)

    # functools.wraps deja __wrapped__ y inspect.signature (el filtro de parámetros del puente) vería la firma de f,
    # sin 'mascara': se ignoraba con aviso. La firma de g es la de f más los tres parámetros de la máscara.
    import inspect
    sig = inspect.signature(f)
    ps = [p for p in sig.parameters.values() if p.kind != p.VAR_KEYWORD]
    extra = [inspect.Parameter(n, inspect.Parameter.KEYWORD_ONLY, default=d)
             for n, d in (("mascara", None), ("mascara_fuerza", 1.0), ("mascara_invertir", False))
             if n not in sig.parameters]
    var_kw = [p for p in sig.parameters.values() if p.kind == p.VAR_KEYWORD]
    ps = [p for p in ps if p.kind != p.VAR_POSITIONAL] + extra + var_kw
    g.__signature__ = sig.replace(parameters=ps)
    return g


for _n in CON_MASCARA:
    if _n in LISTA:
        LISTA[_n] = _con_mascara(LISTA[_n])
