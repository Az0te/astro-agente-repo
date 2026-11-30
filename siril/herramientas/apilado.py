# SirilAstroPilot — preprocesado y apilado (pasos 2–4 lineales) con comandos de Siril 1.4.
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# inventarioSubs: lee las cabeceras (sin abrir las imágenes) y agrupa lights, darks, flats, bias y darks de flats.
# revisarCalibracion: comprueba que cada grupo de lights tiene su calibración compatible.
# apilarCandidatos: en una carpeta de trabajo propia (~/.sirilastropilot/apilado/<proyecto>, con enlaces a los
#   ficheros del usuario, que no se tocan) hace masters, calibra, debayeriza (OSC), registra, mide cada sub y descarta
#   los peores, y apila comparando métodos de rechazo con y sin pesos. Mide cada master y recomienda; deja el elegido
#   cargado y guardado (sin sobrescribir).
# Comandos (command_list.h de Siril 1.4): cd, convert, calibrate, register, seqapplyreg, stack, load.

import os
import re
import shutil
import time
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

import herramientas as H

APILADO = H.DATOS / "apilado"
EXT_FITS = (".fit", ".fits", ".fts")
EXT_RAW = (".cr2", ".cr3", ".nef", ".arw", ".dng", ".raf", ".orf", ".rw2", ".pef")
_r = H._r


# --- Cabeceras ------------------------------------------------------------------------------------------------

def _cabecera(ruta, max_bloques=40):
    """Cabecera FITS leída a mano (bloques de 2880 bytes, tarjetas de 80): sin dependencias y sin leer la imagen."""
    out = {}
    with open(ruta, "rb") as f:
        for _ in range(max_bloques):
            b = f.read(2880)
            if len(b) < 2880:
                break
            for i in range(0, 2880, 80):
                tarjeta = b[i:i + 80].decode("ascii", "replace")
                clave = tarjeta[:8].strip()
                if clave == "END":
                    return out
                if tarjeta[8:10] != "= ":
                    continue
                v = tarjeta[10:].split("/", 1)[0].strip() if not tarjeta[10:].strip().startswith("'") else tarjeta[10:].lstrip()
                if v.startswith("'"):
                    v = v[1:].split("'", 1)[0].strip()
                else:
                    try:
                        v = float(v) if any(ch in v for ch in ".eE") else int(v)
                    except ValueError:
                        v = v.strip()
                out[clave] = v
    return out


TIPOS_IMG = (("darkflat", ("dark flat", "darkflat", "flatdark", "flat dark")), ("bias", ("bias", "offset")),
             ("flat", ("flat",)), ("dark", ("dark",)), ("light", ("light", "science", "object")))
CARPETAS = (("darkflat", ("darkflat", "flatdark", "dark_flat", "flat_dark", "darkflats", "flatdarks")),
            ("bias", ("bias", "biases", "offset", "offsets")), ("flat", ("flat", "flats")),
            ("dark", ("dark", "darks")), ("light", ("light", "lights")))


def _tipo(cab, ruta):
    it = str(cab.get("IMAGETYP") or cab.get("FRAME") or cab.get("FRAMETYP") or "").lower()
    for t, claves in TIPOS_IMG:
        if any(k in it for k in claves):
            return t
    partes = [p.lower() for p in Path(ruta).parts]
    for t, claves in CARPETAS:
        if any(p in claves or any(p.startswith(k) for k in claves) for p in partes):
            return t
    return None


def _noche(fecha):
    try:
        d = datetime.fromisoformat(str(fecha)[:19])
        return (d - timedelta(hours=12)).strftime("%Y-%m-%d")
    except ValueError:
        return None


def _exif_tiff(ruta):
    """EXIF mínimo de RAW con estructura TIFF (CR2, NEF, ARW, DNG, PEF, ORF, RW2): cámara, exposición, ISO, fecha y
    tamaño. Sin dependencias; lee sólo los primeros 256 kB. Devuelve claves con nombres FITS."""
    import struct
    with open(ruta, "rb") as f:
        b = f.read(262144)
    if b[:2] not in (b"II", b"MM"):
        return {}
    e = "<" if b[:2] == b"II" else ">"
    TAM = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8}
    out = {}

    def valor(tipo, n, off_dato):
        if tipo == 2:
            return b[off_dato:off_dato + n].split(b"\0", 1)[0].decode("ascii", "replace").strip()
        if tipo == 3:
            return struct.unpack_from(e + "H", b, off_dato)[0]
        if tipo == 4:
            return struct.unpack_from(e + "I", b, off_dato)[0]
        if tipo in (5, 10):
            num, den = struct.unpack_from(e + ("II" if tipo == 5 else "ii"), b, off_dato)
            return num / den if den else None
        return None

    def ifd(off, visto):
        if off in visto or off + 2 > len(b):
            return
        visto.add(off)
        n = struct.unpack_from(e + "H", b, off)[0]
        for i in range(min(n, 400)):
            p = off + 2 + 12 * i
            if p + 12 > len(b):
                return
            tag, tipo, cnt = struct.unpack_from(e + "HHI", b, p)
            t = TAM.get(tipo, 1) * cnt
            dato = p + 8 if t <= 4 else struct.unpack_from(e + "I", b, p + 8)[0]
            if dato + max(t, 1) > len(b):
                continue
            v = valor(tipo, cnt, dato)
            if tag == 0x0110 and v:
                out["INSTRUME"] = v
            elif tag == 0x829A and v:
                out["EXPTIME"] = float(v)
            elif tag == 0x8827 and v:
                out["GAIN"] = int(v)                        # ISO: en DSLR hace de gain para agrupar
            elif tag in (0x9003, 0x0132) and v and "DATE-OBS" not in out:
                out["DATE-OBS"] = re.sub(r"^(\d{4}):(\d\d):(\d\d) ", r"\1-\2-\3T", str(v))
            elif tag in (0x8769, 0x014A) and v:             # sub-IFD de EXIF y sub-IFDs de la imagen
                ifd(int(v), visto)
        siguiente = struct.unpack_from(e + "I", b, off + 2 + 12 * min(n, 400))[0] if off + 6 + 12 * n <= len(b) else 0
        if siguiente:
            ifd(siguiente, visto)

    try:
        ifd(struct.unpack_from(e + "I", b, 4)[0], set())
    except struct.error:
        pass
    if out.get("INSTRUME"):
        out.setdefault("BAYERPAT", "RAW")
    return out


def _ficha(ruta):
    suf = ruta.suffix.lower()
    cab = _cabecera(ruta) if suf in EXT_FITS else (_exif_tiff(ruta) if suf in EXT_RAW else {})
    if cab.get("GAIN") is None and cab.get("ISOSPEED") is not None:
        cab["GAIN"] = cab.get("ISOSPEED")                  # FITS de DSLR: ISO en vez de gain
    exp = cab.get("EXPTIME", cab.get("EXPOSURE"))
    temp = cab.get("CCD-TEMP", cab.get("SET-TEMP"))
    return {
        "fichero": str(ruta), "tipo": _tipo(cab, ruta), "filtro": str(cab.get("FILTER") or "").strip() or None,
        "exp": _r(exp, 3) if isinstance(exp, (int, float)) else None,
        "gain": cab.get("GAIN"), "offset": cab.get("OFFSET"), "temp": _r(temp, 1) if isinstance(temp, (int, float)) else None,
        "bin": cab.get("XBINNING", 1), "tam": f"{cab.get('NAXIS1')}x{cab.get('NAXIS2')}" if cab.get("NAXIS1") else None,
        "noche": _noche(cab.get("DATE-OBS")) if cab.get("DATE-OBS") else None,
        "bayer": cab.get("BAYERPAT") or None, "camara": cab.get("INSTRUME"), "raw": ruta.suffix.lower() in EXT_RAW,
        "capas": int(cab.get("NAXIS3", 1) or 1) if cab.get("NAXIS", 2) == 3 else 1,
        "apilados": cab.get("STACKCNT") if isinstance(cab.get("STACKCNT"), (int, float)) else None,
    }


def _clave(f, campos):
    return tuple(f.get(c) for c in campos)


CAMPOS = {"light": ("filtro", "exp", "gain", "offset", "bin", "tam", "capas", "noche"),
          "dark": ("exp", "gain", "offset", "bin", "tam", "capas"), "flat": ("filtro", "gain", "bin", "tam", "capas", "noche"),
          "bias": ("gain", "offset", "bin", "tam", "capas"), "darkflat": ("exp", "gain", "bin", "tam", "capas")}


# Subcarpetas de procesados (de Siril, de otros programas o del usuario) y ficheros que son salidas, no subs.
# Por prefijo: «procesado_siril», «process_old», «stacked_v2»… (11 nov 2026: las versiones guardadas por el chat en
# procesado_siril entraron como lights de 3 capas y calibrate falló).
CARPETAS_PROCESADO = re.compile(r"(?i)^(_|\.|process|procesad|proc$|proc[_\- ]|masters?($|[_\- ])|output|salida|resultado|"
                                r"stack|apilad|integra|calibrat|registr|debayer|logs?$|preview|previa|export|final)")
FICHEROS_SALIDA = re.compile(r"(?i)^(pp_|r_pp_|r_|bkg_|master|stacked|integration|result)|_stacked|_integration|autosave")


def _recorrer(carpeta, excluir=None):
    raiz = H._ruta(carpeta, "carpeta")
    if not raiz.is_dir():
        raise FileNotFoundError(f"No existe la carpeta {raiz}.")
    excl = [str(x).strip().strip("\\/").lower() for x in (excluir or []) if str(x).strip()]
    fichas, saltados, carpetas_saltadas = [], 0, set()
    for p in raiz.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in EXT_FITS + EXT_RAW:
            continue
        rel = p.relative_to(raiz)
        dirs = [x for x in rel.parts[:-1]]
        rel_txt = "/".join(dirs).lower()
        malo = next((d for d in dirs if CARPETAS_PROCESADO.match(d)), None)
        if not malo:
            malo = next((e for e in excl if rel_txt == e.replace("\\", "/") or rel_txt.startswith(e.replace("\\", "/") + "/")
                         or e in [d.lower() for d in dirs]), None)
        if malo or FICHEROS_SALIDA.search(p.stem):
            saltados += 1
            carpetas_saltadas.add(str(Path(*dirs)) if dirs else p.name)
            continue
        try:
            f = _ficha(p)
        except (OSError, ValueError):
            saltados += 1
            continue
        if (f.get("apilados") or 0) > 1:            # un master o una versión procesada (STACKCNT), no un sub
            saltados += 1
            carpetas_saltadas.add(f"{Path(*dirs) if dirs else '.'}/{p.name} (apilado)")
            continue
        fichas.append(f)
    return raiz, fichas, {"n": saltados, "donde": sorted(carpetas_saltadas)[:20]}


def _agrupar(fichas):
    grupos = {}
    for f in fichas:
        if not f["tipo"]:
            continue
        k = (f["tipo"],) + _clave(f, CAMPOS[f["tipo"]])
        g = grupos.setdefault(k, {"tipo": f["tipo"], **{c: f.get(c) for c in CAMPOS[f["tipo"]]}, "n": 0, "temps": [],
                                  "ficheros": []})
        g["n"] += 1
        g["ficheros"].append(f["fichero"])
        if f.get("temp") is not None:
            g["temps"].append(f["temp"])
    out = []
    for g in grupos.values():
        t = g.pop("temps")
        g["temp"] = _r(float(np.median(t)), 1) if t else None
        g["temp_rango"] = _r(max(t) - min(t), 1) if t else None
        out.append(g)
    return sorted(out, key=lambda g: (["light", "flat", "dark", "darkflat", "bias"].index(g["tipo"]), str(g.get("filtro")), -g["n"]))


def _id_grupo(g):
    partes = [g["tipo"], g.get("filtro") or "", f"{g['exp']:g}s" if g.get("exp") else "", g.get("noche") or ""]
    return re.sub(r"[^\w.-]+", "_", "_".join(p for p in partes if p))


def inventarioSubs(siril, carpeta, excluir=None):
    """Paso 2 lineal: lee las cabeceras de una carpeta (y subcarpetas) y agrupa lights, darks, flats, bias y darks de
    flats por filtro, exposición, gain, offset, binning, tamaño y noche. No abre imágenes ni cambia nada. Se saltan las
    subcarpetas de procesados (_*, process, masters, output…), las salidas (pp_, r_, master, stacked…) y las de 'excluir'."""
    raiz, fichas, saltados = _recorrer(carpeta, excluir)
    grupos = _agrupar(fichas)
    sin_tipo = [f["fichero"] for f in fichas if not f["tipo"]]
    filtros = sorted({g["filtro"] for g in grupos if g["tipo"] == "light" and g.get("filtro")})
    avisos = []
    if sin_tipo:
        avisos.append(f"{len(sin_tipo)} ficheros sin tipo (ni IMAGETYP ni carpeta reconocible): p. ej. {Path(sin_tipo[0]).name}")
    for g in grupos:
        if g.get("temp_rango") and g["temp_rango"] > 2 and g["tipo"] in ("light", "dark"):
            avisos.append(f"{_id_grupo(g)}: la temperatura varía {g['temp_rango']} °C dentro del grupo")
    raros = [f for f in filtros if not re.fullmatch(r"(?i)(L|R|G|B|Ha|H-?alpha|OIII|O3|SII|S2|Hb|UVIR|UV-?IR|IR-?cut|"
                                                     r"no ?filter|none|clear|dual.*|tri.*|quad.*|L-?\w+|\w*band\w*)", f)]
    if raros:
        avisos.append(f"nombres de filtro poco habituales (revisa que no sean el mismo con otro nombre): {', '.join(raros)}")
    camaras = sorted({str(f["camara"]) for f in fichas if f.get("camara")})
    return {"carpeta": str(raiz), "ficheros": len(fichas), "saltados": saltados, "camaras": camaras,
            "osc": any(f.get("bayer") for f in fichas), "filtros": filtros,
            "grupos": [{"id": _id_grupo(g), **{k: v for k, v in g.items() if k != "ficheros"}} for g in grupos],
            "avisos": avisos}


# --- Revisión de la calibración -------------------------------------------------------------------------------

def _compatibles(light, grupos):
    def igual(a, b, tol=0.01):
        return a is None or b is None or abs(float(a) - float(b)) <= tol * max(1.0, abs(float(a)))
    darks = [g for g in grupos if g["tipo"] == "dark" and igual(g.get("exp"), light.get("exp")) and g.get("gain") == light.get("gain")
             and g.get("bin") == light.get("bin") and g.get("tam") == light.get("tam")]
    if light.get("temp") is not None:
        darks = sorted(darks, key=lambda g: abs((g.get("temp") if g.get("temp") is not None else 99) - light["temp"]))
    flats = [g for g in grupos if g["tipo"] == "flat" and g.get("filtro") == light.get("filtro") and g.get("bin") == light.get("bin")
             and g.get("tam") == light.get("tam")]
    flats = sorted(flats, key=lambda g: (g.get("noche") != light.get("noche"), -g["n"]))
    bias = [g for g in grupos if g["tipo"] == "bias" and g.get("gain") == light.get("gain") and g.get("bin") == light.get("bin")]
    dflats = [g for g in grupos if g["tipo"] == "darkflat" and flats and igual(g.get("exp"), flats[0].get("exp"))]
    return darks, flats, bias, dflats


def revisarCalibracion(siril, carpeta, excluir=None):
    """Paso 4 lineal: para cada grupo de lights, qué darks, flats y bias (o darks de flats) le corresponden y qué falta
    o no encaja (otra exposición, otro filtro, otra temperatura, otra noche)."""
    raiz, fichas, saltados = _recorrer(carpeta, excluir)
    grupos = _agrupar(fichas)
    out = []
    for lg in [g for g in grupos if g["tipo"] == "light"]:
        darks, flats, bias, dflats = _compatibles(lg, grupos)
        faltas, avisos = [], []
        if not darks:
            faltas.append(f"darks de {lg.get('exp')} s, gain {lg.get('gain')}")
        elif lg.get("temp") is not None and darks[0].get("temp") is not None and abs(darks[0]["temp"] - lg["temp"]) > 2:
            avisos.append(f"darks a {darks[0]['temp']} °C y lights a {lg['temp']} °C (> 2 °C)")
        if not flats:
            faltas.append(f"flats del filtro {lg.get('filtro')}")
        elif flats[0].get("noche") and lg.get("noche") and flats[0]["noche"] != lg["noche"]:
            avisos.append(f"flats de otra noche ({flats[0]['noche']}): vale si no se tocó el tren óptico")
        if flats and not bias and not dflats:
            faltas.append("bias o darks de flats para calibrar los flats")
        if darks and darks[0]["n"] < 15:
            avisos.append(f"pocos darks ({darks[0]['n']}; mejor ≥ 20)")
        if flats and flats[0]["n"] < 15:
            avisos.append(f"pocos flats ({flats[0]['n']}; mejor ≥ 20)")
        out.append({"lights": _id_grupo(lg), "n": lg["n"], "darks": _id_grupo(darks[0]) if darks else None,
                    "flats": _id_grupo(flats[0]) if flats else None, "bias": _id_grupo(bias[0]) if bias else None,
                    "darks_de_flats": _id_grupo(dflats[0]) if dflats else None, "faltan": faltas, "avisos": avisos,
                    "listo": not faltas})
    return {"carpeta": str(raiz), "saltados": saltados, "grupos_lights": out,
            "resumen": f"{sum(1 for x in out if x['listo'])} de {len(out)} grupos de lights con calibración completa."}


# --- Apilado ----------------------------------------------------------------------------------------------------

def _enlazar(ficheros, destino, base, ordenar=True):
    """Enlaces duros a los ficheros del usuario (mismo disco: sin copiar ni tocar los originales); si no se puede, copia."""
    destino.mkdir(parents=True, exist_ok=True)
    for i, f in enumerate(sorted(ficheros) if ordenar else list(ficheros), 1):
        d = destino / f"{base}_{i:05d}{Path(f).suffix.lower()}"
        if d.exists():
            continue
        try:
            os.link(f, d)
        except OSError:
            shutil.copy2(f, d)


INTERMEDIOS = re.compile(r"(?i)^((process|unidos)(_drz)?|(light|dark|flat|bias|darkflat)\d+)$")


def _limpiar_intermedios(trabajo, tambien_masters=False):
    """Borra lo que genera la propia herramienta dentro de su carpeta de trabajo (~/.sirilastropilot/apilado/<proyecto>):
    enlaces y copias de los subs, secuencias, calibradas y registradas. Deja el master final y los candidatos. Nunca
    toca nada fuera de APILADO. Devuelve los GB liberados."""
    trabajo = Path(trabajo).resolve()
    if APILADO.resolve() not in trabajo.parents or not trabajo.is_dir():
        return 0.0
    libres = 0
    subs = [d for d in trabajo.iterdir() if d.is_dir() and (INTERMEDIOS.match(d.name) or (tambien_masters and d.name == "masters"))]
    for d in subs:
        libres += sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
        shutil.rmtree(d, ignore_errors=True)
    return round(libres / 1e9, 1)


def _progreso(texto):
    H.PROGRESO["texto"] = texto
    H.PROGRESO["desde"] = time.time()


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


def _medir_master(siril, ruta, escala=1):
    """Ruido del fondo, estrellas (número, FWHM) y píxeles calientes sueltos del master, cargándolo en Siril.
    Con escala > 1 (drizzle ×2) el ruido se mide tras binar escala×escala y la FWHM se da en píxeles nativos: así se
    compara con los apilados a escala 1 (el ruido por píxel de un ×2 no es comparable)."""
    siril.cmd("load", H._arg_cmd(Path(ruta)))
    info = H._info(siril)
    p = H._pixeles(siril, info)
    L = p.mean(axis=0)
    e = int(round(escala or 1))
    if e > 1:
        hh, ww = (L.shape[0] // e) * e, (L.shape[1] // e) * e
        Lb = L[:hh, :ww].reshape(hh // e, e, ww // e, e).mean(axis=(1, 3))
    else:
        Lb = L
    med = float(np.median(Lb[::4, ::4]))
    mad = 1.4826 * float(np.median(np.abs(Lb[::4, ::4] - med)))
    d = L[1:-1, 1:-1]
    vec = np.median(np.stack([L[:-2, 1:-1], L[2:, 1:-1], L[1:-1, :-2], L[1:-1, 2:]]), axis=0)
    calientes = int(((d - vec) > 10 * max(mad, 1e-7)).sum())
    est = H._estrellas(siril)
    fw = est.get("fwhm_px_mediana")
    if fw and e > 1:
        fw = _r(fw / e, 3)
    rg = _ruido_grueso(L, e)
    return {"ruido_fondo": _r(mad, 7), "ruido_grueso": _r(rg, 8) if rg else None, "fondo": _r(med, 6),
            "estrellas": est.get("n"), "fwhm_px": fw,
            "calientes_por_mp": _r(calientes / (L.size / 1e6), 1)}


def _fichero_seq(carpeta, seq):
    for nombre in (f"{seq}.seq", f"{seq}_.seq", f"{seq.rstrip('_')}_.seq"):
        if (Path(carpeta) / nombre).exists():
            return Path(carpeta) / nombre
    raise RuntimeError(f"No encuentro el fichero de secuencia de «{seq}» en {carpeta}")


def _regdata_seq(ruta):
    """Lee del .seq (texto) los datos de registro de cada imagen: líneas «R<capa> fwhm wfwhm redondez calidad fondo n H …».
    Los comandos por script no dejan la secuencia cargada en Siril, así que get_seq() no sirve aquí."""
    por_capa = {}
    for linea in Path(ruta).read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"R(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)", linea)
        if m:
            capa = int(m.group(1))
            v = [float(x) for x in m.group(2, 3, 4, 5, 6)] + [int(float(m.group(7)))]
            por_capa.setdefault(capa, []).append(v)
    for capa in (1, 0, 2):                    # verde en OSC; la que tenga FWHM medidas
        filas = por_capa.get(capa) or []
        if filas and any(f[0] > 0 for f in filas):
            return filas
    return []


def _dithering(ruta_seq, osc, excluidos=()):
    """Desplazamientos entre tomas tras el registro (traslación de la homografía de cada toma: líneas «R<capa> … H h00
    h01 h02 h10 h11 h12 …» del .seq) y cuánto cubren las posiciones subpíxel. El drizzle solo rellena bien la rejilla
    si las tomas caen en sitios distintos de ella: de la rejilla Bayer de 2 px en OSC, del píxel en mono. Con el
    dithering normal (cada 1–3 tomas, 3–5 px) la ocupación sale alta; sin dithering y con guiado fino, baja."""
    por_capa = {}
    for linea in Path(ruta_seq).read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"R(\d+)\s.*?\sH\s+(.+)$", linea)
        if m:
            v = [float(x) for x in m.group(2).split()[:9]]
            if len(v) >= 6:
                por_capa.setdefault(int(m.group(1)), []).append((v[2], v[5]))
    filas = []
    for capa in (1, 0, 2):
        filas = por_capa.get(capa) or []
        if filas:
            break
    fuera = set(excluidos or ())
    xy = np.array([f for i, f in enumerate(filas) if i not in fuera], float)
    if len(xy) < 3:
        return {"tomas": int(len(xy)), "ocupacion": 0.0, "amplitud_px": 0.0, "suficiente": False,
                "nota": "sin desplazamientos legibles en el .seq"}
    per = 2.0 if osc else 1.0
    celdas = {(int(a), int(b)) for a, b in np.floor(np.mod(xy, per) / per * 4).clip(0, 3)}
    ocup = len(celdas) / 16
    d = np.hypot(*(xy - np.median(xy, axis=0)).T)
    amp = float(np.percentile(d, 90))
    ok = len(xy) >= 15 and ocup >= 0.5
    return {"tomas": int(len(xy)), "ocupacion": _r(ocup, 2), "amplitud_px": _r(amp, 1), "suficiente": ok,
            "nota": ("posiciones subpíxel bien repartidas" if ok else
                     f"{'pocas tomas (<15)' if len(xy) < 15 else 'posiciones subpíxel poco repartidas (¿sin dithering?)'}: "
                     "el drizzle dejaría huecos o motivos de rejilla")}


def _excluir_en_seq(ruta, indices):
    """Marca como no incluidas las imágenes (índices 0..n-1 en orden del .seq) y corrige el nº de seleccionadas."""
    lineas = Path(ruta).read_text(encoding="utf-8", errors="replace").splitlines()
    i_img, incl = 0, 0
    fuera = set(indices)
    for j, linea in enumerate(lineas):
        m = re.match(r"I\s+(\d+)\s+(\d+)(.*)$", linea)
        if m:
            sel = "0" if i_img in fuera else m.group(2)
            incl += sel == "1"
            lineas[j] = f"I {m.group(1)} {sel}{m.group(3)}"
            i_img += 1
    for j, linea in enumerate(lineas):
        if linea.startswith("S "):
            p = linea.split(" ")
            p[4] = str(incl)                      # S 'nombre' inicio n_imagenes n_seleccionadas …
            lineas[j] = " ".join(p)
            break
    Path(ruta).write_text("\n".join(lineas) + "\n", encoding="utf-8")


def _seleccion(ruta_seq, k=2.5, tramos=None):
    """Tras registrar: mide cada sub (FWHM ponderada, redondez, nº de estrellas, fondo) y excluye los que se alejan de la
    mediana más de k MAD hacia lo malo. Con varias noches (tramos = [(inicio, fin), …] en el orden del .seq) cada noche se
    juzga contra su propia mediana: si no, la noche de peor seeing entera saldría como «mala» (pasó el 11 nov 2026: 30 de
    43 subs de una noche fuera). Las diferencias entre noches ya las reparten los pesos. Devuelve la tabla y los índices."""
    datos = _regdata_seq(ruta_seq)
    if tramos and len(tramos) > 1:
        tablas, fuera_total = [], []
        for n, (a, b) in enumerate(tramos, 1):
            t, f = _seleccion_filas([(i, datos[i]) for i in range(a, min(b, len(datos)))], k)
            t["noche"] = n
            tablas.append(t)
            fuera_total += f
        return {"medidos": sum(t["medidos"] for t in tablas), "por_noche": tablas,
                "excluidos": [x for t in tablas for x in t["excluidos"]]}, fuera_total
    return _seleccion_filas(list(enumerate(datos)), k)


def _seleccion_filas(pares, k):
    filas = []
    for i, (fw, wfw, ro, _cal, bg, ne) in pares:
        if fw <= 0:
            continue
        filas.append({"i": i, "wfwhm": wfw or fw, "redondez": ro, "estrellas": ne, "fondo": bg})
    if len(filas) < 5:
        return {"medidos": len(filas), "excluidos": [], "nota": "pocos subs medidos: no se descarta ninguno"}, []

    def lim(campo, malo_alto):
        v = np.array([f[campo] for f in filas])
        m = float(np.median(v))
        s = 1.4826 * float(np.median(np.abs(v - m))) or 1e-9
        return (m + k * s) if malo_alto else (m - k * s), m

    l_fw, m_fw = lim("wfwhm", True)
    l_ro, m_ro = lim("redondez", False)
    l_ne, m_ne = lim("estrellas", False)
    l_bg, m_bg = lim("fondo", True)
    fuera = []
    for f in filas:
        motivos = []
        if f["wfwhm"] > l_fw:
            motivos.append("FWHM")
        if f["redondez"] < l_ro:
            motivos.append("redondez")
        if f["estrellas"] < l_ne:
            motivos.append("pocas estrellas (¿nubes?)")
        if f["fondo"] > l_bg:
            motivos.append("fondo alto (¿luna, nubes?)")
        if motivos:
            fuera.append({"sub": f["i"] + 1, "motivo": ", ".join(motivos), "wfwhm": _r(f["wfwhm"], 2),
                          "estrellas": f["estrellas"], "fondo": _r(f["fondo"], 5)})
    if len(fuera) > 0.3 * len(filas):              # nunca más de un 30 %: se quedan los peores por FWHM
        fuera = sorted(fuera, key=lambda x: -x["wfwhm"])[: int(0.3 * len(filas))]
    return {"medidos": len(filas), "medianas": {"wfwhm": _r(m_fw, 2), "redondez": _r(m_ro, 3), "estrellas": int(m_ne),
                                                 "fondo": _r(m_bg, 5)},
            "limites": {"wfwhm_max": _r(l_fw, 2), "redondez_min": _r(l_ro, 3), "estrellas_min": int(l_ne), "fondo_max": _r(l_bg, 5)},
            "excluidos": fuera}, [x["sub"] - 1 for x in fuera]


def _preparar(siril, trabajo, elegidos, grupos, osc, drizzle, r, cmd, cd, proc="process", hechos=None):
    """Pasos 1–2 de apilarCandidatos (también los usa apilarCometa): masters, calibración de cada noche con lo suyo
    (debayer en OSC) y, con varias noches, una sola secuencia con todas las calibradas. Devuelve (secuencia, tramos).
    proc: carpeta de las calibradas («process_drz» para la rama de Bayer drizzle, que calibra otra vez sin debayer);
    hechos: masters ya hechos (para no repetirlos en esa segunda rama)."""
    hechos = {} if hechos is None else hechos   # master ya hecho por grupo de calibración (darks compartidos entre noches)
    unidos = "unidos" + proc[len("process"):]

    def master(g, tipo, extra=()):
        gid = _id_grupo(g)
        if gid in hechos:
            return hechos[gid]
        base = re.sub(r"\W+", "", f"{tipo}{len(hechos) + 1}")
        _progreso(f"{tipo}: master ({g['n']})")
        _enlazar(g["ficheros"], trabajo / base, base)
        cd(trabajo / base); cmd("convert", base, f"-out=../{proc}"); cd(trabajo / proc)
        seq = base
        if extra:
            cmd("calibrate", base, *extra)
            seq = "pp_" + base
        norma = "-norm=mul" if tipo == "flat" else "-nonorm"
        cmd("stack", seq, "rej", "3", "3", norma, f"-out=../masters/{base}_stacked")
        hechos[gid] = f"../masters/{base}_stacked"
        return hechos[gid]

    # 1) cada noche con su calibración
    for n_noche, lg in enumerate(elegidos, 1):
        darks, flats, bias, dflats = _compatibles(lg, grupos)
        cal = {"grupo": _id_grupo(lg), "darks": _id_grupo(darks[0]) if darks else None,
               "flats": _id_grupo(flats[0]) if flats else None}
        cal_flat = ()
        if dflats:
            cal_flat = (f"-dark={master(dflats[0], 'darkflat')}",)
        elif bias:
            cal_flat = (f"-bias={master(bias[0], 'bias')}",)
        args = []
        if darks:
            args += [f"-dark={master(darks[0], 'dark')}", "-cc=dark"]
            dt = (abs(darks[0]["temp"] - lg["temp"]) if darks[0].get("temp") is not None and lg.get("temp") is not None
                  else None)
            if dt is not None and dt > 2:
                if bias:                    # sin refrigerar: Siril escala el dark (necesita el bias para separar el offset)
                    args += [f"-bias={master(bias[0], 'bias')}", "-opt"]
                    cal["dark_escalado"] = f"-opt (darks {dt:g} °C más {'calientes' if darks[0]['temp'] > lg['temp'] else 'fríos'})"
                else:
                    r["avisos"].append(f"{cal['grupo']}: darks a {dt:g} °C de los lights y sin bias: no se pueden escalar "
                                       "(-opt); la corrección cosmética (-cc=dark) quita los calientes que queden")
        else:
            r["avisos"].append(f"{cal['grupo']}: sin darks")
        if flats:
            if not cal_flat:
                r["avisos"].append(f"{cal['grupo']}: flats sin bias ni darks de flats")
            args.append(f"-flat={master(flats[0], 'flat', cal_flat)}")
        else:
            r["avisos"].append(f"{cal['grupo']}: sin flats (viñeteo y polvo quedan en el master)")
        if osc:
            # Con drizzle, Bayer drizzle: las calibradas siguen CFA y el drizzle reparte cada fotosito en su canal
            # (más resolución de color que hacer drizzle sobre las ya debayerizadas).
            args += ["-cfa", "-equalize_cfa"] + ([] if drizzle else ["-debayer"])
        base = f"light{n_noche}"
        _progreso(f"noche {n_noche}/{len(elegidos)}: calibrar {lg['n']} lights")
        _enlazar(lg["ficheros"], trabajo / base, base)
        cd(trabajo / base); cmd("convert", base, f"-out=../{proc}"); cd(trabajo / proc)
        cmd("calibrate", base, *args)
        r["calibracion"].append(cal)
    # 2) una sola secuencia con todas las calibradas (enlaces + convert), registro contra una referencia común
    seq = "pp_light1"
    tramos = None
    if len(elegidos) > 1:
        calibradas, tramos = [], []
        for n_noche in range(1, len(elegidos) + 1):     # en orden de noche: los tramos de la selección salen de aquí
            de_noche = sorted((trabajo / proc).glob(f"pp_light{n_noche}_*.fit*"))
            tramos.append((len(calibradas), len(calibradas) + len(de_noche)))
            calibradas += de_noche
        if not calibradas:
            raise RuntimeError("No encuentro las calibradas de cada noche (pp_lightN_*.fit) para unirlas.")
        _enlazar([str(p) for p in calibradas], trabajo / unidos, "todas", ordenar=False)
        cd(trabajo / unidos); cmd("convert", "todas", f"-out=../{proc}"); cd(trabajo / proc)
        seq = "todas"
    return seq, tramos


RECHAZOS = {"w": "winsorized sigma", "g": "ESD generalizado", "l": "ajuste lineal", "s": "sigma", "p": "percentil", "a": "MAD"}


def _compatibles_entre_si(gs):
    return len({(g.get("filtro"), g.get("exp"), g.get("gain"), g.get("offset"), g.get("bin"), g.get("tam"), g.get("capas"))
                for g in gs}) == 1


def apilarCandidatos(siril, carpeta, grupo=None, proyecto=None, rechazos=("w", "g", "l"), pesos=(False, True),
                     seleccionar=True, k=2.5, drizzle="auto", excluir=None, conservar_intermedios=False):
    """Pasos 3–4 lineales: masters, calibración, debayer (OSC), registro, selección de subs y apilado comparando métodos
    de rechazo con y sin pesos. Varias noches juntas: cada una se calibra con lo suyo, se unen las calibradas y se
    registran y apilan contra una referencia común. Trabaja en ~/.sirilastropilot/apilado/<proyecto> con enlaces a los
    ficheros (los del usuario no se tocan). Deja cargado el master recomendado y lo guarda allí sin sobrescribir.
    drizzle: 'auto' (por defecto) añade Bayer drizzle ×1 en OSC si hay dithering y ×2 solo con submuestreo; 'ambos',
    una escala (1, 2) o false (ver _candidatos_drizzle)."""
    t0 = time.perf_counter()
    raiz, fichas, saltados = _recorrer(carpeta, excluir)
    grupos = _agrupar(fichas)
    lights = [g for g in grupos if g["tipo"] == "light"]
    if not lights:
        raise RuntimeError("No encuentro lights (IMAGETYP o carpeta «lights»). Mira inventarioSubs.")
    ids = {_id_grupo(g): g for g in lights}
    if isinstance(grupo, str) and grupo not in ("todos", "todas"):
        grupo = [grupo]
    if isinstance(grupo, (list, tuple)):
        falta = [x for x in grupo if x not in ids]
        if falta:
            raise ValueError(f"No hay grupo de lights «{falta[0]}». Grupos: {', '.join(ids)}")
        elegidos = [ids[x] for x in grupo]
    else:                                   # sin grupo (o «todos»): todas las noches si son compatibles entre sí
        elegidos = lights
    if not _compatibles_entre_si(elegidos):
        familias = {}
        for g in elegidos:
            familias.setdefault((g.get("filtro"), g.get("exp"), g.get("gain")), []).append(_id_grupo(g))
        raise ValueError("Los grupos de lights no se pueden apilar juntos (otro filtro, exposición o gain). Apila cada familia "
                         "por separado con 'grupo': " + " | ".join(", ".join(v) for v in familias.values()))
    osc = any(f.get("bayer") or f.get("raw") for f in fichas if any(f["fichero"] in g["ficheros"] for g in elegidos))
    base_nombre = _id_grupo(elegidos[0]) if len(elegidos) == 1 else f"{_id_grupo(elegidos[0]).rsplit('_', 1)[0]}_{len(elegidos)}noches"
    nombre = re.sub(r"[^\w.-]+", "_", proyecto or f"{raiz.name}_{base_nombre}")[:80]
    trabajo = APILADO / nombre
    _limpiar_intermedios(trabajo, tambien_masters=True)     # restos de un intento anterior (cortado o con otros subs)
    for sub in ("process", "masters", "candidatos", "unidos"):
        (trabajo / sub).mkdir(parents=True, exist_ok=True)
    r = {"grupos": [_id_grupo(g) for g in elegidos], "lights": sum(g["n"] for g in elegidos), "osc": osc, "trabajo": str(trabajo),
         "saltados": saltados, "pasos": [], "avisos": [], "calibracion": [], "candidatos": [], "errores": []}

    def cmd(*a):
        siril.cmd(*a)
        r["pasos"].append(" ".join(a))

    def cd(p):
        siril.cmd("cd", H._arg_cmd(Path(p)))

    if drizzle is True:                     # compatibilidad: true era «×2»
        drizzle = 2
    if isinstance(drizzle, str) and drizzle not in ("auto", "ambos"):
        try:
            drizzle = float(drizzle.lower().lstrip("x×"))
        except ValueError:
            raise ValueError("drizzle: 'auto', 'ambos', false o una escala (1, 2…)")
    hechos = {}
    seq, tramos = _preparar(siril, trabajo, elegidos, grupos, osc, False, r, cmd, cd, hechos=hechos)
    _progreso("registrar (dos pasadas)")
    cmd("register", seq, "-2pass")
    sel = {"excluidos": []}
    fuera = []
    ruta_seq = None
    if seleccionar:
        _progreso("medir y seleccionar subs")
        try:
            ruta_seq = _fichero_seq(trabajo / "process", seq)
            sel, fuera = _seleccion(ruta_seq, k, tramos)
            if fuera:
                _excluir_en_seq(ruta_seq, fuera)
        except Exception as e:
            r["avisos"].append(f"selección no hecha: {str(e)[:150]}")
    r["seleccion"] = sel
    _progreso("aplicar el registro")
    cmd("seqapplyreg", seq, "-filter-incl")
    # 3) candidatos a escala 1 (debayer normal en OSC)
    n = 0
    for rej in rechazos:
        for peso in pesos:
            n += 1
            et = f"{RECHAZOS.get(rej, rej)}" + (" + pesos" if peso else "")
            x = _apilar_candidato(siril, trabajo, "process", f"r_{seq}", rej, peso, osc, f"apilado_{n}_{rej}{'_w' if peso else ''}",
                                  f"apilado_{n}", et, 1, r, cmd)
            if x:
                r["candidatos"].append(x)
    normales = list(r["candidatos"])
    # 4) drizzle: Bayer drizzle ×1 en OSC (se salta el debayer) y ×2 solo con submuestreo; mismos rechazo y pesos que
    #    el mejor apilado normal, para que la comparación sea sólo del drizzle
    if normales and drizzle not in (False, None, 0, "no"):
        try:
            _candidatos_drizzle(siril, trabajo, elegidos, grupos, osc, r, cmd, cd, seq, fuera, drizzle, normales, hechos)
        except Exception as e:
            r["errores"].append(f"drizzle: {str(e)[:300]}")
    c = r["candidatos"]
    if c:
        mejor, criterio = _recomendar(c)
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: el ruido más bajo ({mejor['metricas']['ruido_fondo']} por píxel, "
                       f"{mejor['metricas'].get('ruido_grueso')} a escala gruesa) con la FWHM a menos "
                       f"de un 3 % de la mejor y sin más píxeles calientes sueltos que los demás." + criterio)
        siril.cmd("load", H._arg_cmd(Path(mejor["fichero"])))
        final = trabajo / f"master_{nombre}.fit"
        k2 = 2
        while final.exists():
            final = trabajo / f"master_{nombre}_{k2}.fit"
            k2 += 1
        siril.cmd("save", H._arg_cmd(final.with_suffix("")))
        r["master"] = str(final)
        if not conservar_intermedios:           # calibradas y registradas: decenas de GB que ya no hacen falta
            cd(trabajo)
            r["intermedios_borrados_gb"] = _limpiar_intermedios(trabajo)
    else:
        r["motivo"] = "Ningún apilado salió: ver errores y pasos."
    r["segundos"] = _r(time.perf_counter() - t0, 0)
    r["leyenda"] = ("ruido_fondo: MAD del fondo (menos es mejor); ruido_grueso: el de bloques de 8×8 píxeles nativos, el que "
                    "decide entre drizzle y normal; fwhm_px y estrellas: del master; calientes_por_mp: píxeles sueltos "
                    "muy por encima de sus vecinos (restos de calientes o de rayos). seleccion: subs descartados por FWHM, redondez, "
                    "estrellas o fondo (k MAD de la mediana; como mucho un 30 %), sobre todas las noches juntas. escala: 1 normal o "
                    "Bayer drizzle ×1, 2 drizzle ×2 (su FWHM en píxeles nativos, para compararlo con los de escala 1). drizzle.dithering: ocupación de las posiciones subpíxel (0–1) y amplitud de los "
                    "desplazamientos. El master elegido queda cargado y guardado en la carpeta de trabajo; los ficheros del "
                    "usuario no se tocan.")
    _progreso("")
    return r


def _apilar_candidato(siril, trabajo, proc, seq_r, rej, peso, osc, nombre_fich, ident, etiqueta, escala, r, cmd):
    """Un apilado de la secuencia registrada seq_r (en trabajo/proc) a candidatos/, medido. None si falla."""
    salida = f"../candidatos/{nombre_fich}"
    _progreso(f"apilar: {etiqueta}")
    try:
        umbrales = ("0.3", "0.05") if rej == "g" else ("3", "3")   # ESD: fracción de atípicos y significación
        st = ["stack", seq_r, "rej", rej, *umbrales, "-norm=addscale", "-output_norm", "-32b"]
        if osc:
            st.append("-rgb_equal")
        if peso:
            st.append("-weight=wfwhm")
        st.append(f"-out={salida}")
        t1 = time.perf_counter()
        cmd(*st)
        ruta = (trabajo / proc / salida).resolve().with_suffix(".fit")
        m = _medir_master(siril, ruta, escala)
        return {"id": ident, "metodo": etiqueta, "fichero": str(ruta), "metricas": m, "escala": escala,
                "rechazo": rej, "pesos": bool(peso), "segundos": _r(time.perf_counter() - t1, 0)}
    except Exception as e:
        r["errores"].append(f"{etiqueta}: {e}")
        return None


def _mejor_normal(c, clave_ruido="ruido_fondo"):
    fw = [x["metricas"]["fwhm_px"] for x in c if x["metricas"]["fwhm_px"]]
    fmin = min(fw) if fw else None
    hmin = min(x["metricas"]["calientes_por_mp"] for x in c)
    ok = [x for x in c if (fmin is None or (x["metricas"]["fwhm_px"] or 99) <= 1.03 * fmin)
          and x["metricas"]["calientes_por_mp"] <= max(1.5 * hmin, hmin + 2)]
    return min(ok or c, key=lambda x: x["metricas"].get(clave_ruido) or x["metricas"]["ruido_fondo"] or 1)


def _recomendar(c):
    """Regla de siempre (menos ruido con FWHM ≤ 1,03 × la mejor y sin más calientes) sobre los de escala 1 y los ×2 que
    afinan de verdad: un ×2 solo entra si su FWHM (en píxeles nativos) es ≤ 0,95 × la mejor de escala 1; si no, el
    ×2 sólo cuesta disco y tiempo."""
    uno = [x for x in c if (x.get("escala") or 1) == 1]
    fw1 = [x["metricas"]["fwhm_px"] for x in uno if x["metricas"]["fwhm_px"]]
    f1 = min(fw1) if fw1 else None
    elegibles = list(uno)
    fuera = []
    for x in c:
        if (x.get("escala") or 1) == 1:
            continue
        fw = x["metricas"]["fwhm_px"]
        if f1 and fw and fw <= 0.95 * f1:
            elegibles.append(x)
        else:
            fuera.append(x["id"])
    nota = (f" Los ×2 ({', '.join(fuera)}) no afinan las estrellas al menos un 5 % frente a escala 1: no se recomiendan."
            if fuera else "")
    hay_drz = any(x.get("drizzle") for x in c)
    if hay_drz:                 # drizzle frente a normal: ruido a escala gruesa (el ruido por píxel premia lo más suavizado)
        nota += (" Con drizzle se compara el ruido a escala gruesa (ruido_grueso: bloques de 8×8 píxeles nativos), no el de "
                 "cada píxel, que sale más bajo solo por el ruido correlacionado del núcleo.")
    return _mejor_normal(elegibles or c, "ruido_grueso" if hay_drz else "ruido_fondo"), nota


def _candidatos_drizzle(siril, trabajo, elegidos, grupos, osc, r, cmd, cd, seq, fuera, drizzle, normales, hechos):
    """Rama de drizzle. 'auto': en OSC Bayer drizzle ×1 (pixfrac 1, núcleo square) si hay dithering suficiente; ×2 si
    además la FWHM mediana de las tomas es < 2 px y hay ≥ 50 tomas (submuestreo de verdad). 'ambos': ×1 (OSC) y ×2.
    Un número: esa escala aunque el dithering no llegue (con aviso). En OSC se calibra otra vez sin debayer (carpeta
    process_drz, los masters no se repiten) y se registra; en mono se reaplica el registro de la rama normal.
    Ref.: documentación de Siril 1.4/1.5, «Drizzle» (Bayer drizzle ×1 ≈ RCD en detalle con ruido y fondo mejores)."""
    base = _mejor_normal(normales)
    rej, peso = base["rechazo"], base["pesos"]
    ruta_seq = _fichero_seq(trabajo / "process", seq)
    dith = _dithering(ruta_seq, osc, fuera)
    regs = _regdata_seq(ruta_seq)
    fw = [f[1] or f[0] for i, f in enumerate(regs) if f[0] > 0 and i not in set(fuera)]
    fw_med = float(np.median(fw)) if fw else None
    n_tomas = len(fw) if fw else dith["tomas"]
    info = {"dithering": dith, "fwhm_mediana_tomas_px": _r(fw_med, 2) if fw_med else None, "tomas": n_tomas,
            "base": f"{base['metodo']} (el mejor apilado normal)", "hechos": []}
    r["drizzle"] = info
    if drizzle == "auto":
        escalas = []
        if osc and dith["suficiente"]:
            escalas.append(1)
        if dith["suficiente"] and fw_med and fw_med < 2.0 and n_tomas >= 50:
            escalas.append(2)
        if not escalas:
            motivo = []
            if not dith["suficiente"]:
                motivo.append(dith["nota"])
            elif not osc:
                motivo.append(f"mono con FWHM mediana {info['fwhm_mediana_tomas_px']} px (≥ 2 px) o menos de 50 tomas: "
                              "bien muestreado, el ×2 no aporta")
            info["omitido"] = "; ".join(motivo) or "sin motivo para drizzle"
            return
    elif drizzle == "ambos":
        escalas = ([1] if osc else []) + [2]
    else:
        escalas = [float(drizzle)]
    if not dith["suficiente"]:
        r["avisos"].append(f"drizzle: {dith['nota']}")
    n = len(r["candidatos"])
    if osc:
        # Bayer drizzle: calibradas CFA (sin -debayer), registro propio y la misma selección de tomas (mismo orden)
        for sub in ("process_drz", "unidos_drz"):
            (trabajo / sub).mkdir(parents=True, exist_ok=True)
        r2 = {"avisos": [], "calibracion": [], "pasos": r["pasos"]}
        _progreso("drizzle: calibrar otra vez sin debayer (Bayer drizzle)")
        seq_d, _ = _preparar(siril, trabajo, elegidos, grupos, osc, True, r2, cmd, cd, proc="process_drz", hechos=hechos)
        _progreso("drizzle: registrar las CFA")
        cmd("register", seq_d, "-2pass")
        if fuera:
            _excluir_en_seq(_fichero_seq(trabajo / "process_drz", seq_d), fuera)
        proc, seq_base = "process_drz", seq_d
        pixfracs = {1: (1.0,), 2: (1.0,)}          # OSC: con menos de 1 quedan huecos de color (R y B son 1 de cada 4)
    else:
        proc, seq_base = "process", seq
        pixfracs = {1: (0.9,), 2: (0.5, 0.7)}      # mono ×2: pixfrac ≈ 1/escala o algo más (documentación de Siril)
    cd(trabajo / proc)
    for esc in escalas:
        for pf in pixfracs.get(int(esc), (1.0 if osc else 0.7,)):
            pref = f"d{int(round(esc * 10))}p{int(round(pf * 10))}_"
            et = (f"{'Bayer drizzle' if osc else 'drizzle'} ×{esc:g} pixfrac {pf:g} ({base['metodo']})")
            _progreso(f"drizzle ×{esc:g} pixfrac {pf:g}: aplicar el registro")
            try:
                cmd("seqapplyreg", seq_base, "-filter-incl", "-drizzle", f"-scale={esc:g}", f"-pixfrac={pf:g}",
                    "-kernel=square", f"-prefix={pref}")
            except Exception as e:
                r["errores"].append(f"{et}: {e}")
                continue
            n += 1
            x = _apilar_candidato(siril, trabajo, proc, f"{pref}{seq_base}", rej, peso, osc,
                                  f"apilado_{n}_drz{esc:g}_p{pf:g}".replace(".", ""), f"apilado_{n}", et, esc, r, cmd)
            if x:
                x["drizzle"] = {"escala": esc, "pixfrac": pf, "nucleo": "square", "bayer": osc}
                r["candidatos"].append(x)
                info["hechos"].append(x["id"])


LISTA_APILADO = {"inventarioSubs": inventarioSubs, "revisarCalibracion": revisarCalibracion, "apilarCandidatos": apilarCandidatos}
