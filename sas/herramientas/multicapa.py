# SetiAstroPilot — varios masters del mismo objeto: alinearlos, separar un dual band y combinar con el RGB.
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# Adaptación de siril/herramientas/multicapa.py a SASpro, con vistas en vez de la imagen cargada:
# alinearMasters: alinea varios masters (ficheros) contra el de referencia por su ASTROMETRÍA (los de WBPP vienen
#   resueltos): cada uno se reproyecta al WCS de la referencia con reproject (va con SASpro), se recorta todo a la zona
#   común con datos y se guarda como XISF nuevo en la carpeta pedida. Los ficheros del usuario no se tocan. SASpro no
#   tiene un comando sin ventana para alinear por estrellas.
# desmezclarDualBand: separa las dos rayas de una vista OSC dual band (HaO3, S2Hb, S2O3) por mínimos cuadrados con la
#   respuesta del IMX571 y con NBExtract de SASpro (matriz medida con Gaia XP), en lineal, como vistas mono nuevas (y
#   ficheros si se pide carpeta), y compara las dos separaciones.
# unirCapas: junta capas de la misma raya de masters distintos (ajuste lineal + media ponderada por ruido).
# Las herramientas de combinación avisan si un master de la última alineación queda sin usar.
# combinarCandidatos: sobre la vista RGB lineal, compara formas de añadir la banda estrecha (exceso de Hα al rojo y,
#   opcional, de OIII a verde y azul) a varias intensidades; mide nebulosa ganada, ruido y dominante del cielo y color
#   de las estrellas. La vista no cambia hasta aplicarCandidato(id). Mismos criterios que en Siril.
# combinarRGB: tres vistas mono alineadas (R, G, B) → vista RGB nueva, en lineal, sin escalar canales.
# lrgbCandidatos: L real (filtro L) en el RGB, los dos estirados; compara perfiles de pesos (Rec.709, sensor, igual),
#   fuerza, pedestal, ruido de color y saturación previa, y Recombine Luminance de SASpro.

import re
import time
from pathlib import Path

import numpy as np

import herramientas as H
import medidas as M

_r = H._r


# --- lectura de ficheros sin abrir vistas -------------------------------------------------------------------

def _leer(ctx, ruta):
    """Fichero -> (array (canales, alto, ancho) float32, cabecera, metadatos). ctx.load_image lee sin abrir vista
    (abrir un master de WBPP abre además sus mapas de rechazo)."""
    r = ctx.load_image(str(ruta), return_metadata=True)
    img = cab = meta = None
    for x in (r if isinstance(r, (tuple, list)) else (r,)):
        if img is None and isinstance(x, np.ndarray):
            img = x
        elif meta is None and isinstance(x, dict):
            meta = x
        elif cab is None and hasattr(x, "keys") and hasattr(x, "get") and not isinstance(x, dict):
            cab = x
    if img is None:
        raise RuntimeError(f"SASpro no ha podido leer {ruta}.")
    meta = meta or {}
    cab = cab if cab is not None else (meta.get("fits_header") or meta.get("original_header"))
    return H._p(img), cab, meta


def _wcs_valido(w, forma):
    """Un WCS resuelto tiene el píxel de referencia dentro (o cerca) de la imagen. Los masters de WBPP traen RA/DEC y
    CDELT pero no CRPIX: SASpro arma un WCS con CRPIX 0 que no vale (IC 1396: CRPIX1 −80; M31 60 s: 354 px de error)."""
    try:
        cx, cy = float(w.wcs.crpix[0]), float(w.wcs.crpix[1])
        h, wd = forma
        return -0.25 * wd < cx < 1.25 * wd and -0.25 * h < cy < 1.25 * h and abs(cx) > 1 and abs(cy) > 1
    except Exception:
        return False


def _wcs(cab, meta, forma=None):
    """WCS celeste de un fichero (el de SASpro o el de la cabecera), sólo si es válido para 'forma'."""
    from astropy.wcs import WCS
    cands = []
    w = meta.get("wcs")
    if w is not None and getattr(w, "has_celestial", False):
        cands.append(w.celestial)
    for h in (meta.get("wcs_header"), cab):
        if h is None:
            continue
        try:
            w = WCS(h, naxis=2)
            if w.has_celestial and "CRPIX1" in h:
                cands.append(w.celestial)
        except Exception:
            continue
    for w in cands:
        if forma is None or _wcs_valido(w, forma):
            return w
    return None


def _desplazar(p, dx, dy):
    """Traslación entera de (canales, alto, ancho) rellenando con 0 (luego se recorta a la zona común)."""
    q = np.zeros_like(p)
    h, w = p.shape[1:]
    dx, dy = int(round(dx)), int(round(dy))
    ys, yd = (slice(0, h - dy), slice(dy, h)) if dy >= 0 else (slice(-dy, h), slice(0, h + dy))
    xs, xd = (slice(0, w - dx), slice(dx, w)) if dx >= 0 else (slice(-dx, w), slice(0, w + dx))
    q[:, yd, xd] = p[:, ys, xs]
    return q


def _mascara_datos(L, b=8):
    """True donde hay datos (como en Siril): bloques b×b planos y bajos conectados con el borde = sin datos."""
    L = np.nan_to_num(np.asarray(L, dtype=np.float64), nan=0.0, posinf=1.0, neginf=0.0)
    H_, W_ = L.shape
    med = float(np.median(L[::4, ::4]))
    d = L[:, 1:] - L[:, :-1]
    ruido = 1.4826 * float(np.median(np.abs(d[::4, ::4]))) / np.sqrt(2)
    hb, wb = H_ // b, W_ // b
    blk = L[:hb * b, :wb * b].reshape(hb, b, wb, b)
    sd, mn = blk.std(axis=(1, 3)), blk.mean(axis=(1, 3))
    vacio = ((sd < 0.2 * max(ruido, 1e-12)) & (mn < 0.5 * med)) | (mn < 1e-6)
    c = np.zeros_like(vacio)
    c[0, :], c[-1, :] = vacio[0, :], vacio[-1, :]
    c[:, 0] |= vacio[:, 0]
    c[:, -1] |= vacio[:, -1]
    for _ in range(hb + wb):
        n = c.copy()
        n[1:] |= c[:-1]; n[:-1] |= c[1:]; n[:, 1:] |= c[:, :-1]; n[:, :-1] |= c[:, 1:]
        n &= vacio
        if (n == c).all():
            break
        c = n
    datos = np.ones((H_, W_), bool)
    datos[:hb * b, :wb * b] = ~np.kron(c, np.ones((b, b), bool))
    return datos


def _rect_con_datos(datos):
    """Mayor rectángulo centrado con datos en todas las filas y columnas (recorte de cuñas)."""
    H_, W_ = datos.shape
    y0, y1, x0, x1 = 0, H_, 0, W_
    for _ in range(4 * max(H_, W_)):
        sub = datos[y0:y1, x0:x1]
        if sub.all() or (y1 - y0) < 16 or (x1 - x0) < 16:
            break
        malos = {"arriba": 1 - sub[0].mean(), "abajo": 1 - sub[-1].mean(),
                 "izq": 1 - sub[:, 0].mean(), "der": 1 - sub[:, -1].mean()}
        lado = max(malos, key=malos.get)
        paso = max(1, int(0.002 * max(H_, W_)))
        if lado == "arriba":
            y0 += paso
        elif lado == "abajo":
            y1 -= paso
        elif lado == "izq":
            x0 += paso
        else:
            x1 -= paso
    return x0, y0, x1, y1


def _desfase_residual(a, b, lado=1024, centro=None):
    """Desplazamiento (dx, dy) en px de b respecto a a, medido por correlación de fase de las estrellas (paso alto) en un
    recorte (central, o centrado en 'centro' = (x, y)): comprueba el alineado sin fiarse sólo de la astrometría."""
    def prep(x):
        h, w = x.shape
        cx, cy = (w // 2, h // 2) if centro is None else (int(centro[0]), int(centro[1]))
        y0 = min(max(0, cy - lado // 2), max(0, h - lado))
        x0 = min(max(0, cx - lado // 2), max(0, w - lado))
        s = x[y0:y0 + lado, x0:x0 + lado].astype(np.float64)
        s = s - M._caja(s.astype(np.float32), 3)
        s = np.clip(s, 0, None)
        v = np.hanning(s.shape[0])[:, None] * np.hanning(s.shape[1])[None, :]
        return s * v
    A, B = np.fft.fft2(prep(a)), np.fft.fft2(prep(b))
    R = A * np.conj(B)
    R /= np.maximum(np.abs(R), 1e-12)
    c = np.abs(np.fft.ifft2(R))
    iy, ix = np.unravel_index(int(np.argmax(c)), c.shape)
    h, w = c.shape
    dy = iy if iy <= h // 2 else iy - h
    dx = ix if ix <= w // 2 else ix - w
    return -float(dx), -float(dy), float(c.max() / max(c.mean(), 1e-12))


def _cabecera_recortada(cab, w, x0, y0):
    """Cabecera de la referencia con el WCS del recorte (CRPIX desplazado)."""
    from astropy.io.fits import Header
    h = Header()
    if cab is not None:
        try:
            h = cab.copy()
        except Exception:
            pass
    import re as _re
    for k in list(h.keys()):                       # el WCS propio (otro marco, o incompleto como el de WBPP) fuera
        if _re.match(r"^(CTYPE|CRVAL|CRPIX|CUNIT|CD\d_|PC\d_|CDELT|CROTA|A_|B_|AP_|BP_|LONPOLE|LATPOLE|WCSAXES|RADESYS|EQUINOX|PLTSOLVD)", str(k)):
            try:
                del h[k]
            except Exception:
                pass
    if w is not None:
        wc = w.deepcopy()
        wc.wcs.crpix = [wc.wcs.crpix[0] - x0, wc.wcs.crpix[1] - y0]
        for k, v in wc.to_header(relax=True).items():
            h[k] = v
    return h


def _cobertura_comun(arrs, rect, umbral=1.25, minimo=0.7):
    """Franjas de los bordes con menos subs (ruido > umbral × el del centro, M.cobertura_ruido) dentro de rect, lo peor de
    cada lado en todos los masters y canales. M31, 17 dic 2026: Qwen4 alineó los masters originales después de
    revisarRecorte y siguió con ellos; las franjas del drizzle (~100 px abajo, 1–6 px en los otros lados) acabaron azules
    y oscuras en la final. alinearMasters ya las quita él. None si el recorte dejaría menos del 'minimo' del rectángulo."""
    x0, y0, x1, y1 = rect
    lados = {"izquierda": 0, "derecha": 0, "arriba": 0, "abajo": 0}
    for p in arrs:
        sub = p[:, y0:y1, x0:x1]
        for i in range(sub.shape[0]):
            for k, v in M.cobertura_ruido(sub[i], umbral=umbral).items():
                if k in lados:
                    lados[k] = max(lados[k], int(v))
    if (x1 - x0 - lados["izquierda"] - lados["derecha"]) < minimo * (x1 - x0) or \
            (y1 - y0 - lados["arriba"] - lados["abajo"]) < minimo * (y1 - y0):
        return None
    return lados


def _fino_comun(arrs, rect):
    """Tercer cuadrado (debil.borde_fino): lo peor de cada lado en todos los masters, dentro de rect."""
    import debil
    x0, y0, x1, y1 = rect
    lados = {"izquierda": 0, "derecha": 0, "arriba": 0, "abajo": 0}
    for p in arrs:
        for k, v in debil.borde_fino(p[:, y0:y1, x0:x1]).items():
            lados[k] = max(lados[k], int(v))
    return lados


def alinearMasters(ctx, ficheros, carpeta=None, referencia=1):
    """Paso 5 lineal: alinea los masters contra el de 'referencia' (1 = el primero) por su astrometría y los recorta a la
    zona común verificada en tres cuadrados: 1) rectángulo con datos en todos, 2) sin las franjas con menos subs (más
    ruido), 3) sin el borde fino que se aparta del cielo de dentro (debil.borde_fino), y 8 px de margen. Guarda <nombre>_alin.xisf en 'carpeta' (por defecto <carpeta del primero>/alineados_sas)."""
    from reproject import reproject_interp
    if isinstance(ficheros, str):
        ficheros = [x.strip() for x in ficheros.split(";") if x.strip()]
    fs = [H._ruta(f) for f in ficheros]
    if len(fs) < 2:
        raise ValueError("alinearMasters necesita al menos dos ficheros.")
    for f in fs:
        if not f.is_file():
            raise H.no_existe(f)
    destino = H._ruta(carpeta) if carpeta else fs[0].parent / "alineados_sas"
    destino.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    iref = int(referencia) - 1
    pref, cref, mref = _leer(ctx, fs[iref])
    forma = pref.shape[1:]
    wref = _wcs(cref, mref, forma)
    metodo = "reproyección al WCS de la referencia (reproject)"
    if wref is None:
        # Sin WCS válido (p. ej. masters de WBPP: RA/DEC sin CRPIX), alineado por estrellas: traslación medida por
        # correlación de fase. Vale para masters de la misma sesión o con el mismo encuadre; si hay giro, resolver antes.
        metodo = "traslación por estrellas (sin astrometría válida en la referencia)"
    alineados, info, datos = [], [], None
    for i, f in enumerate(fs):
        if i == iref:
            p, cab, w = pref, cref, wref
        else:
            p, cab, meta = _leer(ctx, f)
            if p.shape[1:] != forma and wref is None:
                raise RuntimeError(f"{f.name} mide {p.shape[2]}×{p.shape[1]} y la referencia {forma[1]}×{forma[0]}, y no hay "
                                   "astrometría válida para reproyectar: resuelve los masters antes (resolverAstrometria).")
            w = _wcs(cab, meta, p.shape[1:]) if wref is not None else None
            if wref is not None and w is None:
                raise RuntimeError(f"{f.name} no tiene astrometría válida: resuélvela antes o alinéalos en otro programa.")
            if wref is not None:
                canales = []
                for c in range(p.shape[0]):
                    out, _ = reproject_interp((p[c], w), wref, shape_out=forma, order="bilinear")
                    canales.append(np.nan_to_num(out, nan=0.0).astype(np.float32))
                p = np.stack(canales)
                cen = w.pixel_to_world(p.shape[2] / 2, p.shape[1] / 2)
                x, y = wref.world_to_pixel(cen)
                info.append({"fichero": f.name, "desplazamiento_px": [_r(float(x) - forma[1] / 2, 1),
                                                                      _r(float(y) - forma[0] / 2, 1)]})
            else:
                dx, dy, pico = _desfase_residual(pref.mean(axis=0), p.mean(axis=0))
                if pico < 8:
                    raise RuntimeError(f"{f.name}: no encuentro el desplazamiento por estrellas (confianza {pico:.0f}): "
                                       "resuelve la astrometría de los masters antes.")
                p = _desplazar(p, -dx, -dy)
                info.append({"fichero": f.name, "desplazamiento_px": [_r(-dx, 1), _r(-dy, 1)]})
        if i != iref:
            dx, dy, pico = _desfase_residual(pref.mean(axis=0), p.mean(axis=0))
            info[-1]["residuo_estrellas_px"] = [_r(dx, 1), _r(dy, 1)]
            info[-1]["confianza"] = _r(pico, 1)
            if pico > 8 and max(abs(dx), abs(dy)) > 1.5:
                raise RuntimeError(f"{f.name}: tras reproyectar, las estrellas siguen desplazadas ({dx:+.0f}, {dy:+.0f}) px "
                                   "respecto a la referencia: su astrometría no es buena. Resuélvela de nuevo antes.")
            # El centro no basta: con un giro o una escala pequeños (M31, rotador 330°/150°, 10 dic 2026: ~0,6°) la
            # traslación cuadra en el centro y deja ~30 px en las esquinas. Medir también las cuatro esquinas.
            hh, ww = forma
            esquinas = {}
            for nom, (fx, fy) in {"arriba_izq": (0.12, 0.12), "arriba_der": (0.88, 0.12),
                                  "abajo_izq": (0.12, 0.88), "abajo_der": (0.88, 0.88)}.items():
                ex, ey, ep = _desfase_residual(pref.mean(axis=0), p.mean(axis=0), lado=512, centro=(fx * ww, fy * hh))
                esquinas[nom] = [_r(ex, 1), _r(ey, 1)]
                if ep > 8 and max(abs(ex), abs(ey)) > 1.5:
                    raise RuntimeError(f"{f.name}: alineado en el centro pero las estrellas de la esquina {nom} siguen "
                                       f"desplazadas ({ex:+.0f}, {ey:+.0f}) px: hay giro o cambio de escala. Resuelve la "
                                       "astrometría de los masters (resolverAstrometria + guardarImagen) y vuelve a alinear.")
            info[-1]["residuo_esquinas_px"] = esquinas
        m = _mascara_datos(p.mean(axis=0))
        datos = m if datos is None else (datos & m)
        alineados.append((f, p, cab))
    x0, y0, x1, y1 = _rect_con_datos(datos)
    verif = {"1_rect_con_datos": [x0, y0, x1, y1]}
    cob = _cobertura_comun([q for _, q, _ in alineados], (x0, y0, x1, y1))
    if cob:
        x0, y0, x1, y1 = x0 + cob["izquierda"], y0 + cob["arriba"], x1 - cob["derecha"], y1 - cob["abajo"]
    verif["2_franjas_pocos_subs_px"] = cob or "no medidas (dejarían < 70 %): revisarRecorte"
    fino = _fino_comun([q for _, q, _ in alineados], (x0, y0, x1, y1))
    x0, y0, x1, y1 = x0 + fino["izquierda"], y0 + fino["arriba"], x1 - fino["derecha"], y1 - fino["abajo"]
    verif["3_borde_fino_px"] = fino
    # Margen de seguridad: la interpolación del reproyectado deja 1–3 px mezclados con el relleno en el borde de los
    # datos (IC 1396: línea rojiza fina en el borde de las capas SII/OIII). 8 px fuera.
    m = 8
    x0, y0, x1, y1 = x0 + m, y0 + m, x1 - m, y1 - m
    if (x1 - x0) < forma[1] * 0.5 or (y1 - y0) < forma[0] * 0.5:
        raise RuntimeError(f"La zona común con datos es menor que la mitad ({x1 - x0}×{y1 - y0}): ¿son del mismo campo?")
    salidas = []
    for f, p, cab in alineados:
        rec = np.ascontiguousarray(p[:, y0:y1, x0:x1], dtype=np.float32)
        # Su propia cabecera (filtro, exposición, objeto…) con el WCS de la referencia recortado encima. Con la de la
        # referencia, el HaO3 de IC 1396 salía como «sin filtro» (14 nov 2026).
        h = _cabecera_recortada(cab if cab is not None else cref, wref, x0, y0)
        dst = H._libre(destino / f"{f.stem}_alin.xisf")
        img = rec[0] if rec.shape[0] == 1 else np.moveaxis(rec, 0, -1)
        ctx.save_image(np.ascontiguousarray(img), str(dst), original_format="xisf", bit_depth="32-bit floating point",
                       original_header=h, is_mono=(rec.shape[0] == 1))
        salidas.append(str(dst))
    try:
        import ruta as _ruta
        ruta_p10 = _ruta.calcular(fs)
    except Exception as e:
        ruta_p10 = {"ruta": None, "error": str(e)}
    _anotar_alineados(salidas, ruta_p10)
    r = {"alineados": salidas, "referencia": str(fs[iref]), "metodo": metodo, "ruta_paso10": ruta_p10,
         "desplazamientos": info, "recorte_comun": [x0, y0, x1, y1], "tam_comun": [x1 - x0, y1 - y0],
         "verificacion_bordes": verif,
         "segundos": _r(time.perf_counter() - t0, 1),
         "nota": "Recortados todos al mismo rectángulo con datos en todos. Ábrelos con abrirImagen; el dual band se "
                 "separa con desmezclarDualBand."}
    if wref is None:
        r["aviso"] = ("Sin astrometría válida: los alineados se guardan sin WCS. Resuelve la referencia alineada "
                      "(resolverAstrometria) antes del color por estrellas o de documentarObjeto.")
    # Las vistas de los masters SIN alinear se cierran (si no tienen cambios): con ellas abiertas, un modelo local siguió
    # con el uid del RGB original y la capa de estrellas salió de otro tamaño que la starless (IC 405, 19 nov 2026).
    entradas = {str(f.resolve()).lower() for f in fs}
    cerradas = []
    for d in list(H._docs(ctx)):
        try:
            fp = H._meta(d).get("file_path")
            if fp and str(Path(fp).resolve()).lower() in entradas and not (H._n_deshacer(d) or 0):
                nombre = H._nombre(d)
                H.cerrarVista(ctx, nombre)
                cerradas.append(nombre)
        except Exception:
            pass
    if cerradas:
        r["cerradas_sin_alinear"] = cerradas
        r["nota"] += (" Cerradas las vistas de los masters sin alinear (" + ", ".join(cerradas) + "): sus uids ya no "
                      "valen; usa sólo las de los *_alin (o *_rec tras revisarRecorte).")
    return r


# Respuesta de cada canal del IMX571 (ASI2600MC) a cada raya, la misma que usó el dosier de PixInsight de IC 1396
# (emulando DBXtract). Con dos rayas por filtro y tres canales se separan por mínimos cuadrados (pseudoinversa).
RESPUESTA_IMX571 = {"Ha": (0.80, 0.11, 0.04), "OIII": (0.04, 0.93, 0.50), "SII": (0.74, 0.13, 0.05),
                    "Hb": (0.01, 0.67, 0.70)}
# Rayas de cada filtro dual band: claves que se buscan en el nombre de la vista o en FILTER de la cabecera.
FILTROS_DUAL = [(("s2hb", "shb", "sii-hb", "s2-hb"), ("SII", "Hb")),
                (("s2o3", "so3", "sii-oiii", "s2-o3"), ("SII", "OIII")),
                (("hao3", "ha-o3", "haoiii", "l-extreme", "l-enhance", "alp-t", "dual"), ("Ha", "OIII"))]


def _rayas_del_filtro(d, filtro=None):
    """Rayas (dos) del filtro dual band de la vista: 'filtro' explícito o deducido del nombre y de FILTER."""
    texto = (filtro or "").lower()
    if not texto:
        m = H._meta(d)
        cab = m.get("fits_header") or m.get("original_header") or {}
        try:
            f = cab.get("FILTER", "") if hasattr(cab, "get") else ""
        except Exception:
            f = ""
        texto = f"{H._nombre(d)} {f}".lower()
    texto = texto.replace(" ", "").replace("_", "")
    for claves, rayas in FILTROS_DUAL:
        if any(k.replace("-", "") in texto.replace("-", "") for k in claves):
            return rayas
    return None


def _fondo_por_canal(p):
    """Nivel de fondo de cada canal: percentil 0,2 de la imagen en binning 16×16 (como el dosier de PI), para que la
    separación de rayas no mezcle niveles de cielo con señal."""
    c, h, w = p.shape
    h16, w16 = h // 16 * 16, w // 16 * 16
    b = p[:, :h16, :w16].reshape(c, h16 // 16, 16, w16 // 16, 16).mean(axis=(2, 4))
    return [float(np.percentile(b[i], 0.2)) for i in range(c)]


# NBExtract de SASpro (2.1.2, 30 nov 2026: un clic, sin ventana con run_command('nbextract')): la misma separación,
# pero la matriz canal × raya la MIDE en la propia imagen con los espectros Gaia XP de las estrellas del campo integrados
# en cada filtro (necesita la imagen resuelta y la librería Gaia XP local), y separa por NNLS mezclando con el canal
# bruto según Q (0 = bruto, 1 = NNLS; Q automático por el número de condición). desmezclarDualBand hace las dos y las
# compara; elige el usuario.
NBX_PRESET = {("Ha", "OIII"): "Ha / OIII", ("SII", "OIII"): "SII / OIII", ("SII", "Hb"): "SII / Hβ"}


def _capas_imx571(p, rayas):
    """Separación con la tabla QE del IMX571 (pseudoinversa) tras restar el fondo de cada canal."""
    if rayas is None:
        return ((("Ha", p[0].astype(np.float32)), ("OIII", (0.5 * (p[1] + p[2])).astype(np.float32))),
                "Hα = rojo; OIII = (verde + azul) / 2 (filtro no reconocido: pasa filtro='HaO3', 'S2Hb' o 'S2O3')", None)
    A = np.array([RESPUESTA_IMX571[r] for r in rayas], dtype=np.float64).T      # 3 canales × 2 rayas
    P = np.linalg.pinv(A)                                                        # 2 × 3
    fondo = _fondo_por_canal(p)
    q = p - np.array(fondo, dtype=np.float32)[:, None, None]
    capas = []
    for i, raya in enumerate(rayas):
        c = P[i, 0] * q[0] + P[i, 1] * q[1] + P[i, 2] * q[2]
        c = c - float(np.percentile(c[::8, ::8], 0.1)) + 1e-4        # sin negativos: fondo apenas sobre 0
        capas.append((raya, np.clip(c, 0, 1).astype(np.float32)))
    metodo = "mínimos cuadrados con la respuesta del IMX571 (" + "; ".join(
        f"{r} = " + " ".join(f"{P[i, j]:+.4f}·{'RGB'[j]}" for j in range(3)) for i, r in enumerate(rayas)) + ")"
    return capas, metodo, A


# DBXtract (Raúl Hussein, Astrocitas; https://github.com/rahusga/dbxtract, GPL-3.0): tercer candidato de la desmezcla
# (Rafael, 30 dic 2026). Aquí está REESCRITO desde su descripción y su fórmula 1.7, sin copiar su código (el repo es MIT).
# No es mínimos cuadrados: saca la raya del verde/azul (OIII o Hβ) restando una fracción del rojo y la otra raya del rojo
# restando lo que deja la primera, con escalas empíricas por sensor, pedestal = moda del histograma y sin corregir los
# píxeles casi saturados (rojo > 0,6). Respuesta de cada sensor (QE de los fabricantes, tabla de DBXtract 1.7), por raya
# como (R, G, B); la del IMX571 es la misma que RESPUESTA_IMX571.
SENSORES_DBX = {
    "IMX571": {"OIII": (0.04, 0.93, 0.50), "Ha": (0.80, 0.11, 0.04), "SII": (0.74, 0.13, 0.05), "Hb": (0.01, 0.67, 0.70)},
    "IMX533": {"OIII": (0.04, 0.92, 0.50), "Ha": (0.80, 0.12, 0.04), "SII": (0.71, 0.13, 0.06), "Hb": (0.04, 0.82, 0.67)},
    "IMX585": {"OIII": (0.04, 0.80, 0.40), "Ha": (0.98, 0.14, 0.05), "SII": (0.93, 0.17, 0.06), "Hb": (0.04, 0.72, 0.52)},
    "IMX294": {"OIII": (0.05, 0.92, 0.48), "Ha": (0.90, 0.12, 0.04), "SII": (0.78, 0.13, 0.06), "Hb": (0.04, 0.85, 0.62)},
    "IMX183": {"OIII": (0.05, 0.92, 0.47), "Ha": (0.77, 0.11, 0.04), "SII": (0.66, 0.13, 0.06), "Hb": (0.04, 0.77, 0.64)},
    "IMX071": {"OIII": (0.04, 0.65, 0.50), "Ha": (0.75, 0.09, 0.03), "SII": (0.68, 0.13, 0.04), "Hb": (0.04, 0.50, 0.65)},
    "IMX410": {"OIII": (0.04, 0.92, 0.45), "Ha": (0.80, 0.11, 0.04), "SII": (0.72, 0.13, 0.05), "Hb": (0.04, 0.77, 0.64)},
    "IMX178": {"OIII": (0.05, 0.92, 0.47), "Ha": (0.78, 0.11, 0.05), "SII": (0.66, 0.13, 0.05), "Hb": (0.04, 0.77, 0.64)},
    "IMX455": {"OIII": (0.03, 0.68, 0.40), "Ha": (0.66, 0.06, 0.02), "SII": (0.57, 0.08, 0.03), "Hb": (0.02, 0.57, 0.47)},
    "IMX094": {"OIII": (0.04, 0.66, 0.45), "Ha": (0.79, 0.09, 0.02), "SII": (0.77, 0.11, 0.03), "Hb": (0.04, 0.46, 0.62)},
    "IMX462": {"OIII": (0.05, 0.78, 0.45), "Ha": (0.81, 0.20, 0.09), "SII": (0.76, 0.23, 0.12), "Hb": (0.04, 0.77, 0.64)},
    "IMX662": {"OIII": (0.05, 0.92, 0.40), "Ha": (0.87, 0.36, 0.06), "SII": (0.82, 0.34, 0.07), "Hb": (0.03, 0.85, 0.65)},
    "IMX678": {"OIII": (0.07, 0.85, 0.45), "Ha": (0.93, 0.28, 0.09), "SII": (0.85, 0.30, 0.12), "Hb": (0.05, 0.72, 0.62)},
    "IMX676": {"OIII": (0.05, 0.85, 0.45), "Ha": (0.93, 0.28, 0.10), "SII": (0.85, 0.32, 0.13), "Hb": (0.04, 0.69, 0.60)},
    "IMX366": {"OIII": (0.08, 0.88, 0.47), "Ha": (0.80, 0.13, 0.04), "SII": (0.67, 0.14, 0.05), "Hb": (0.08, 0.75, 0.67)},
    "IMX193": {"OIII": (0.07, 0.60, 0.50), "Ha": (0.15, 0.02, 0.01), "SII": (0.05, 0.01, 0.01), "Hb": (0.07, 0.48, 0.72)},
}


def _sensor_dbx(sensor):
    s = re.sub(r"[^0-9]", "", str(sensor or "571"))
    clave = f"IMX{s.zfill(3)}" if s else "IMX571"
    if clave not in SENSORES_DBX:
        raise ValueError(f"sensor '{sensor}' sin perfil de DBXtract; hay: " + ", ".join(SENSORES_DBX))
    return clave


def _moda_dbx(x):
    """Pedestal de DBXtract: el valor más repetido (histograma de 1024 cajas en [0, 1], sin los ceros)."""
    v = np.asarray(x, dtype=np.float64).ravel()
    v = v[v > 1e-6]
    if not v.size:
        return 0.0
    n = np.bincount(np.minimum(v * 1023, 1023).astype(np.intp), minlength=1024)
    return float(n.argmax()) / 1023


def _capas_dbxtract(p, rayas, sensor="IMX571"):
    """Separación al estilo DBXtract 1.7 (ver SENSORES_DBX). Devuelve (capas, texto del método)."""
    if rayas is None:
        raise ValueError("DBXtract necesita saber el filtro (filtro='HaO3', 'S2O3' o 'S2Hb').")
    sensor = _sensor_dbx(sensor)
    qe, ref = SENSORES_DBX[sensor], SENSORES_DBX["IMX571"]
    r1, g1, b1 = qe["OIII"]
    SG = min(2.0, max(0.5, 1.5 * g1 / ref["OIII"][1]))       # escalas empíricas de DBXtract
    SB = min(1.0, max(0.25, 0.5 * b1 / ref["OIII"][2]))
    ped = [_moda_dbx(p[k]) for k in range(3)]
    r, g, b = (p[k].astype(np.float64) - ped[k] for k in range(3))
    roja = rayas[0]                                           # Ha o SII (siempre la primera en FILTROS_DUAL)
    if rayas[1] == "OIII":
        rj, gj, bj = qe[roja]
        gamma, beta = round(0.9 * min(gj / rj, 0.12), 4), round(0.9 * min(bj / rj, 1.0), 4)
        dg, db = g1 - gj * r1 / rj, b1 - beta * r1
        sat = r > 0.6                                         # casi saturado: sin restar el rojo
        verde = np.where(sat, g / g1, (g - gamma * r) / dg) * SG
        azul = np.where(sat, b / b1, (b - beta * r) / db) * SB
        o3 = np.clip((2 * g1 * verde + b1 * azul) / (2 * g1 + b1) + max(ped[1:]), 0, 1)
        qr, qo = _moda_dbx(r), _moda_dbx(o3)
        lr = np.clip((r - r1 * (o3 - qo)) / rj + qo + qr, 0, 1)
        capas = ((roja, lr.astype(np.float32)), ("OIII", o3.astype(np.float32)))
        txt = (f"DBXtract 1.7 reescrito ({sensor}): OIII = mezcla 2:1 de (G − {gamma:.4f}·R)/{dg:.4f} y "
               f"(B − {beta:.4f}·R)/{db:.4f} (escalas {SG:.2f}/{SB:.2f}); {roja} = (R − {r1}·OIII)/{rj}; "
               "pedestal = moda; rojo > 0,6 sin corregir")
    else:                                                     # S2Hb: Hβ del verde/azul, SII del rojo
        r4 = qe["Hb"][0]
        base = 0.6 * ((2 * g1 * (g / g1) * SG + b1 * (b / b1) * SB) / (2 * g1 + b1) + max(ped[1:]))
        hb = np.clip(np.where(r > 0.98, np.minimum(r, base), base), 0, 1)
        qr, qh = _moda_dbx(r), _moda_dbx(hb)
        s2 = np.clip(0.05 * (r / r4 + qh + qr), 0, 1)
        capas = (("SII", s2.astype(np.float32)), ("Hb", hb.astype(np.float32)))
        txt = (f"DBXtract 1.7 reescrito ({sensor}, SH): Hβ = 0,6 × mezcla 2:1 de G y B escalados; SII = 0,05·R/{r4} "
               "(sin restar el Hβ, como DBXtract); pedestal = moda")
    return capas, txt


def _run_nbextract(ctx, d, preset):
    """NBExtract sin ventana. SASpro 2.1.2 (1 dic 2026): run_nbextract_via_preset toma la ruta de datos de la ventana
    principal, que es None, y no cae a resources.sasp_data_path como SFCC/SSSC → «Empty filename: None»."""
    app = getattr(ctx, "app", None)
    if getattr(app, "_sasp_data_path", None) or getattr(app, "sasp_data_path", None):
        ctx.run_command("nbextract", preset, target_doc=d)
        return
    try:
        from setiastro.saspro.nbextract import NBExtractDialog
        from setiastro.saspro.resources import sasp_data_path
    except ImportError:                      # sin el módulo (SASpro falso de las pruebas): el comando
        ctx.run_command("nbextract", preset, target_doc=d)
        return
    class _DocManagerFijo:                   # NBExtract relee la vista activa en cada paso: que siempre sea d
        def __init__(self, dm):
            self._dm = dm

        def get_active_document(self):
            return d

        def __getattr__(self, n):
            return getattr(self._dm, n)

    dlg = NBExtractDialog(_DocManagerFijo(app.doc_manager), str(sasp_data_path), parent=app)
    try:
        dlg.run_headless(doc=d, preset=preset)
    finally:
        try:
            dlg.close()
        except Exception:
            pass
        try:
            dlg.deleteLater()
        except Exception:
            pass


def _capas_nbextract(ctx, d, rayas, q1=None, q2=None):
    """NBExtract de SASpro sobre la vista d (la activa). Devuelve (capas, info). Las dos vistas que crea NBExtract se
    leen y se cierran: las capas se abren después con el mismo nombre y las mismas medidas que las del IMX571."""
    if not H._hay_comando("nbextract"):
        raise RuntimeError("Esta SASpro no tiene el comando nbextract (llegó sin ventana en la 2.x; un clic en 2.1.2).")
    preset_nbx = NBX_PRESET.get(tuple(rayas or ()))
    if preset_nbx is None:
        raise RuntimeError("NBExtract solo tiene los filtros Ha/OIII, SII/OIII y SII/Hβ: indica filtro='HaO3', 'S2O3' "
                           "o 'S2Hb'.")
    resuelta = None
    ok_wcs, motivo_wcs = H._estado_wcs(d)
    if not ok_wcs:                           # la semilla de la captura no vale: NBExtract no encuentra estrellas
        try:
            resuelta = H.resolverAstrometria(ctx, vista=getattr(d, "uid", None) or H._nombre(d))
        except Exception as e:
            raise RuntimeError(f"NBExtract necesita la imagen resuelta ({motivo_wcs}) y no se ha podido resolver: {e}")
        ok_wcs, motivo2 = H._estado_wcs(d)
        if not ok_wcs:
            raise RuntimeError(f"NBExtract necesita la imagen resuelta: tras resolverAstrometria sigue sin astrometría "
                               f"válida ({motivo2}).")
    preset = {"preset": preset_nbx}
    if q1 is not None:
        preset["q1"] = float(q1)
    if q2 is not None:
        preset["q2"] = float(q2)
    antes = {id(x) for x in H._docs(ctx)}
    H._reactivar(ctx, d)                     # NBExtract sin ventana trabaja sobre la vista ACTIVA
    t0 = time.perf_counter()
    _run_nbextract(ctx, d, preset)
    seg = time.perf_counter() - t0
    nuevas = [x for x in H._docs(ctx) if id(x) not in antes]
    por_raya = {}
    for x in nuevas:
        m = H._meta(x)
        por_raya[str(m.get("NBExtract_line") or H._nombre(x).split(" ")[0])] = x
    falta = [r for r in rayas if r not in por_raya]
    if falta:
        raise RuntimeError(f"NBExtract no ha dejado las capas {', '.join(falta)} (vistas nuevas: "
                           f"{[H._nombre(x) for x in nuevas]}).")
    capas = []
    for r in rayas:
        a = np.asarray(por_raya[r].image, dtype=np.float32)
        capas.append((r, np.ascontiguousarray(a[..., 0] if a.ndim == 3 else a)))
    m1, m2 = H._meta(por_raya[rayas[0]]), H._meta(por_raya[rayas[1]])
    A = m1.get("NBExtract_A_matrix")
    info = {"segundos": _r(seg, 1), "estrellas_calibracion": m1.get("NBExtract_n_cal_stars") or m1.get("NBExtract_wb_stars"),
            "q1": m1.get("NBExtract_Q1", q1), "q2": m2.get("NBExtract_Q2", q2),
            "modo": "respaldo por flujo de estrellas" if m1.get("NBExtract_method") == "wb_fallback" else "Gaia XP",
            "matriz": np.round(np.asarray(A, dtype=float), 4).tolist() if A is not None else None}
    if resuelta is not None:
        info["resuelta_antes"] = True
    for x in nuevas:
        try:
            H.cerrarVista(ctx, getattr(x, "uid", None) or H._nombre(x), sin_guardar=True)
        except Exception:
            pass
    H._reactivar(ctx, d)
    return capas, info, (np.asarray(A, dtype=float) if A is not None else None)


def _cols_norm(A):
    """Columnas (rayas) de una matriz 3×2 normalizadas a suma 1: la parte de cada raya que va a R, G y B."""
    A = np.abs(np.asarray(A, dtype=float))
    if A.shape == (2, 3):
        A = A.T
    return A / np.maximum(A.sum(axis=0, keepdims=True), 1e-12)


def _cruce(capas):
    """Correlación (binado 8×, sin estrellas) entre las dos capas tras quitar el cielo. Orientativa: las rayas reales
    también se parecen; entre dos separaciones de la MISMA imagen, más correlación = más mezcla que quedó sin separar."""
    bs = []
    for _, c in capas:
        h, w = c.shape[0] // 8 * 8, c.shape[1] // 8 * 8
        b = c[:h, :w].reshape(h // 8, 8, w // 8, 8)
        bs.append(np.median(b, axis=(1, 3)))
    a, b = bs
    ok = (a < np.percentile(a, 99.0)) & (b < np.percentile(b, 99.0))      # fuera lo más brillante (estrellas)
    a, b = a[ok] - np.median(a[ok]), b[ok] - np.median(b[ok])
    return _r(float(np.corrcoef(a, b)[0, 1]), 3)


def _medir_capa(capa):
    c = M.cielo(capa[np.newaxis])
    ruido = c["ruido_rel"] * c["cielo"]
    senal = float(np.percentile(capa[::3, ::3], 99.5)) - c["cielo"]
    return {"cielo": c["cielo"], "ruido": _r(ruido, 6), "senal_p995_en_ruidos": _r(senal / max(ruido, 1e-9), 1)}


def _quitar_patron(capas):
    patron, limpias = {}, []
    for etiqueta, capa in capas:                 # malla de 2 px de la matriz Bayer (se ve tras un denoise fuerte)
        pt = M.patron_2px(capa)
        hp = capa - M._caja(capa, 1)
        patron[etiqueta] = _r(100.0 * float(np.std(pt[::3, ::3])) / max(float(np.std(hp[::3, ::3])), 1e-12), 2)
        limpias.append((etiqueta, np.clip(capa - pt, 0, 1).astype(np.float32)))
    return limpias, patron


def _abrir_capas(ctx, d, capas, base, sufijo, carpeta):
    out = {}
    meta = dict(H._meta(d))
    meta.pop("file_path", None)
    for k in [k for k in meta if str(k).startswith("NBExtract_")]:
        meta.pop(k, None)
    for etiqueta, capa in capas:
        nombre = f"{base}_{etiqueta}{sufijo}"
        m = dict(meta)
        m["display_name"] = nombre
        m["mono"] = True
        nuevo = ctx.open_new_document(np.ascontiguousarray(capa), metadata=m, name=nombre)
        out[etiqueta] = {"vista": H._nombre(H._base(nuevo)) if nuevo is not None else nombre, **_medir_capa(capa)}
        if carpeta:
            dst = H._libre(H._ruta(carpeta) / f"{nombre}.xisf")
            dst.parent.mkdir(parents=True, exist_ok=True)
            ctx.save_image(np.ascontiguousarray(capa), str(dst), original_format="xisf",
                           bit_depth="32-bit floating point", original_header=H._cabecera_para_guardar(H._meta(d), capa.shape),
                           is_mono=True)
            out[etiqueta]["fichero"] = str(dst)
        _anotar_origen(out[etiqueta]["vista"], [_fuente(ctx, d)])
    return out


def _debil(capas_out):
    """Señal en ruidos de la capa más débil (la que decide: OIII, SII o Hβ)."""
    return min(v["senal_p995_en_ruidos"] for v in capas_out.values())


def desmezclarDualBand(ctx, vista=None, carpeta=None, filtro=None, quitar_patron=True, metodo="comparar", q1=None,
                       q2=None, sensor="IMX571"):
    """Paso 7 lineal: separa las dos rayas de una vista OSC dual band (HaO3 → Hα y OIII; S2Hb → SII y Hβ; S2O3 → SII y
    OIII), en lineal, como vistas mono nuevas (<vista>_<raya>) y, con carpeta, también como XISF.
    metodo 'imx571': por mínimos cuadrados con la respuesta del IMX571 tras restar el fondo de cada canal (como DBXtract
    y el dosier de PI); si el filtro no se reconoce, Hα = rojo y OIII = (verde + azul)/2.
    metodo 'nbextract': NBExtract de SASpro (matriz medida con Gaia XP en la propia imagen; resuelve antes si hace
    falta), capas <vista>_<raya>_nbx. q1/q2 fijan su Q (0 bruto – 1 NNLS); sin ellos, el automático.
    metodo 'dbxtract': la fórmula de DBXtract 1.7 de Raúl Hussein (reescrita; pedestal = moda, escalas empíricas, perfil
    de 'sensor', IMX571 por defecto), capas <vista>_<raya>_dbx.
    metodo 'comparar' (por defecto): las tres, con sus medidas lado a lado y una recomendación; si NBExtract no se puede
    (sin astrometría, sin Gaia XP, SASpro antigua), quedan las otras dos y se dice por qué."""
    d = H._doc(ctx, vista)
    p = H._p(d.image)
    if p.shape[0] != 3:
        raise RuntimeError("desmezclarDualBand necesita el master dual band en color (3 canales).")
    if not M.lineal(p[:, ::8, ::8]):
        raise RuntimeError("El dual band parece estirado: se separa en lineal (Paso 7, antes del gradiente y del color).")
    if recorte_revisado(_fuente(ctx, d)) is False:
        raise RuntimeError("Este dual band viene de masters alineados sin revisarRecorte: haz antes revisarRecorte(ficheros de los alineados) y desmezcla el *_rec. Si separas antes, las capas quedan con las franjas de borde y hay que recortarlas a mano igual que el RGB (IC 405, 19 nov 2026).")
    metodo = str(metodo or "comparar").lower().replace("-", "").replace(" ", "")
    if metodo not in ("imx571", "nbextract", "dbxtract", "comparar"):
        raise ValueError("metodo: 'imx571', 'nbextract', 'dbxtract' o 'comparar'.")
    rayas = _rayas_del_filtro(d, filtro)
    base = H._seguro(Path(H._nombre(d)).stem)
    res = {"vista_activa": H._nombre(d)}

    if metodo in ("imx571", "comparar"):
        capas, txt, A_imx = _capas_imx571(p, rayas)
        patron = {}
        if quitar_patron:
            capas, patron = _quitar_patron(capas)
            txt += ("; quitado el patrón fijo de 2 px de la matriz Bayer (" +
                    ", ".join(f"{k} {v} % de la escala fina" for k, v in patron.items()) + ")")
        res["imx571"] = {"capas": _abrir_capas(ctx, d, capas, base, "", carpeta), "metodo": txt,
                         "cruce_entre_capas": _cruce(capas)}
    if metodo in ("nbextract", "comparar"):
        try:
            capas, info, A_nbx = _capas_nbextract(ctx, d, rayas, q1, q2)
            if quitar_patron:
                capas, patron = _quitar_patron(capas)
                info["patron_2px_pct"] = patron
            res["nbextract"] = {"capas": _abrir_capas(ctx, d, capas, base, "_nbx", carpeta),
                                "metodo": f"NBExtract de SASpro ({info['modo']}, {info['estrellas_calibracion']} "
                                          f"estrellas, Q1 {info['q1']}, Q2 {info['q2']})",
                                "cruce_entre_capas": _cruce(capas), **info}
            if rayas is not None and A_nbx is not None and A_nbx.size == 6:
                a, b = _cols_norm(A_imx if metodo == "comparar" else
                                  np.array([RESPUESTA_IMX571[r] for r in rayas]).T), _cols_norm(A_nbx)
                res["nbextract"]["reparto_rgb"] = {r: {"imx571": [_r(x, 3) for x in a[:, i]],
                                                      "medido": [_r(x, 3) for x in b[:, i]]}
                                                  for i, r in enumerate(rayas)}
                res["nbextract"]["diferencia_matriz"] = _r(float(np.abs(a - b).max()), 3)
        except Exception as e:
            if metodo == "nbextract":
                raise
            res["nbextract"] = {"error": str(e)}
    if metodo in ("dbxtract", "comparar"):
        try:
            capas, txt = _capas_dbxtract(p, rayas, sensor)
            if quitar_patron:
                capas, patron = _quitar_patron(capas)
                txt += "; quitado el patrón de 2 px (" + ", ".join(f"{k} {v} %" for k, v in patron.items()) + ")"
            res["dbxtract"] = {"capas": _abrir_capas(ctx, d, capas, base, "_dbx", carpeta), "metodo": txt,
                               "cruce_entre_capas": _cruce(capas)}
        except Exception as e:
            if metodo == "dbxtract":
                raise
            res["dbxtract"] = {"error": str(e)}
    H._reactivar(ctx, d)

    if metodo != "comparar":
        r = res[metodo]
        return {"capas": r["capas"], "metodo": r["metodo"], "vista_activa": res["vista_activa"],
                **{k: v for k, v in r.items() if k not in ("capas", "metodo")},
                "nota": "Capas lineales en vistas nuevas. Gradiente de cada capa con gradienteCandidatos(vista); después "
                        "combinarCandidatos(ha, oiii, vista=<RGB lineal ya calibrado de color>)."}

    nb, im = res.get("nbextract", {}), res["imx571"]
    if "error" in nb:
        rec, por = "imx571", "NBExtract no se ha podido usar: " + nb["error"]
    else:
        s_im, s_nb = _debil(im["capas"]), _debil(nb["capas"])
        motivos = []
        if nb.get("modo") != "Gaia XP":
            motivos.append("NBExtract no pudo calibrar con Gaia XP (respaldo por flujo de estrellas)")
        if (nb.get("estrellas_calibracion") or 0) < 30:
            motivos.append(f"pocas estrellas de calibración ({nb.get('estrellas_calibracion')} < 30)")
        if s_nb < 0.8 * s_im:
            motivos.append(f"la capa débil pierde señal ({s_nb} frente a {s_im} ruidos, < 80 %)")
        if nb["cruce_entre_capas"] > im["cruce_entre_capas"] + 0.05:
            motivos.append(f"queda más mezcla entre capas (correlación {nb['cruce_entre_capas']} frente a "
                           f"{im['cruce_entre_capas']})")
        if motivos:
            rec, por = "imx571", "; ".join(motivos)
        else:
            rec = "nbextract"
            por = (f"matriz medida en la propia imagen ({nb.get('estrellas_calibracion')} estrellas Gaia XP), capa débil "
                   f"{s_nb} frente a {s_im} ruidos y correlación entre capas {nb['cruce_entre_capas']} frente a "
                   f"{im['cruce_entre_capas']}")
            if (nb.get("diferencia_matriz") or 0) < 0.03:
                por += ("; la matriz medida casi coincide con la del IMX571 (diferencia máx. "
                        f"{nb.get('diferencia_matriz')}): las dos separaciones son equivalentes")
    dbx = res.get("dbxtract", {})
    if "error" in dbx:
        por += "; DBXtract no se ha podido usar: " + dbx["error"]
    else:
        # DBXtract sólo gana si su capa débil sale claramente mejor (≥ 10 %) sin dejar más mezcla entre capas.
        ganador = res[rec]
        s_g, s_d = _debil(ganador["capas"]), _debil(dbx["capas"])
        if s_d >= 1.1 * s_g and dbx["cruce_entre_capas"] <= ganador["cruce_entre_capas"] + 0.05:
            por = (f"DBXtract: capa débil {s_d} frente a {s_g} ruidos de {rec} (≥ 10 % mejor) y correlación entre capas "
                   f"{dbx['cruce_entre_capas']} frente a {ganador['cruce_entre_capas']}")
            rec = "dbxtract"
        else:
            por += (f"; DBXtract no mejora lo bastante (capa débil {s_d} frente a {s_g} ruidos, correlación "
                    f"{dbx['cruce_entre_capas']} frente a {ganador['cruce_entre_capas']})")
    res.update(recomendado=rec, motivo=por,
               leyenda=("senal_p995_en_ruidos: percentil 99,5 menos el cielo, en ruidos del cielo (manda la capa débil). "
                        "cruce_entre_capas: correlación entre las dos capas (binado 8×, sin lo más brillante); entre dos "
                        "separaciones de la misma imagen, más alta = más mezcla sin separar. reparto_rgb: fracción de "
                        "cada raya que cae en R, G y B (tabla IMX571 frente a la medida por NBExtract). Q: 0 = canal "
                        "bruto, 1 = separación completa."),
               nota=("Quedan abiertas las capas de los tres métodos (<vista>_<raya> del IMX571, <vista>_<raya>_nbx de "
                     "NBExtract, <vista>_<raya>_dbx de DBXtract). Mira la capa débil a 1:1 con previa; sigue con las del método elegido "
                     "(gradienteCandidatos y luego combinarCandidatos) y cierra las otras con cerrarVista."))
    return res


# --- revisión del recorte: obligatoria antes del gradiente ---------------------------------------------------
# Rafael (16 nov 2026): «hay que checkear bien los recortes antes de seguir con los gradientes». En IC 1396 los masters
# alineados tenían franjas de cobertura parcial (más ruido: menos subs) de hasta 128 px a la derecha y 80 abajo; el
# gradiente se ajustaba mal allí y la esquina de arriba a la derecha salió cian en la versión final.

def _esquinas_jpg(p, ruta, lado=256):
    """Mosaico 2×2 de las cuatro esquinas (autoestiradas) para mirar los bordes."""
    from PIL import Image
    q = M.autoestirar(p) if M.lineal(p[:, ::8, ::8]) else p
    c, h, w = q.shape
    L = min(lado, h // 2, w // 2)
    trozos = [q[:, :L, :L], q[:, :L, w - L:], q[:, h - L:, :L], q[:, h - L:, w - L:]]
    lienzo = np.zeros((3, 2 * L + 4, 2 * L + 4), np.float32)
    for k, t in enumerate(trozos):
        t3 = np.repeat(t, 3, axis=0) if t.shape[0] == 1 else t
        y, x = (k // 2) * (L + 4), (k % 2) * (L + 4)
        lienzo[:, y:y + L, x:x + L] = t3
    Image.fromarray((np.clip(np.moveaxis(lienzo, 0, -1), 0, 1) * 255).astype(np.uint8)).save(ruta, quality=90)
    return str(ruta)


def revisarRecorte(ctx, ficheros, carpeta=None, aplicar=True, margen=8, umbral_ruido=1.25):
    """Paso 5b lineal (OBLIGATORIO antes del gradiente): revisa los bordes de los masters alineados. Busca el mayor
    rectángulo con datos (≠ 0 y no NaN) en todos los masters, también con las cuñas diagonales de un master girado, y
    comprueba que sus cuatro esquinas tienen datos. Dentro de él mide en cada canal de cada master la cobertura por el ruido (franjas con menos subs: ruido > umbral × el del centro), la estadística de
    las franjas de 8/32/64 px de cada lado frente al interior (media, σ y dominante de color) y guarda un mosaico de las
    cuatro esquinas. Propone el recorte común (lo peor de cada lado + margen) y, con aplicar, guarda <nombre>_rec.xisf
    recortados igual (WCS desplazado). Sólo después: desmezclarDualBand, gradienteCandidatos…"""
    import json
    if isinstance(ficheros, str):
        ficheros = [x.strip() for x in ficheros.split(";") if x.strip()]
    fs = [H._ruta(f) for f in ficheros]
    datos, lados, por_fichero = [], {"izquierda": 0, "derecha": 0, "arriba": 0, "abajo": 0}, {}
    forma, vacio = None, None
    for f in fs:
        p, cab, meta = _leer(ctx, f)
        if forma is None:
            forma = p.shape[1:]
            vacio = np.zeros(forma, dtype=bool)
        elif p.shape[1:] != forma:
            raise RuntimeError(f"{f.name} mide {p.shape[2]}×{p.shape[1]} y el primero {forma[1]}×{forma[0]}: alinéalos antes.")
        v = M.sin_datos_desde_borde(p)
        por_fichero[f.name] = {"sin_datos_pct": _r(100.0 * float(v.mean()), 3)}
        vacio |= v
        datos.append((f, p, cab, meta))
    h, w = forma
    # 1) Mayor rectángulo con datos en TODOS los masters (cuñas de un master girado incluidas: B33, 1 dic 2026).
    dx0, dy0, dx1, dy1 = M.rect_con_datos(vacio)
    del vacio
    # 2) Dentro de él, la cobertura por el ruido (franjas con menos subs), medida ya sin las zonas sin datos.
    for f, p, cab, meta in datos:
        sub = p[:, dy0:dy1, dx0:dx1]
        cob = {}
        for i in range(sub.shape[0]):
            cr = M.cobertura_ruido(sub[i], umbral=umbral_ruido)
            for k, val in cr.items():
                cob[k] = max(cob.get(k, 0), val)
        for k in lados:
            lados[k] = max(lados[k], cob[k])
        por_fichero[f.name].update(cobertura_ruido_px=cob, franjas_antes=M.franjas_borde(sub))
    # 3) Tercer cuadrado, dentro del segundo: el borde fino (debil.borde_fino).
    cob_lados = dict(lados)
    fino = _fino_comun([q for _, q, _, _ in datos], (dx0 + lados["izquierda"], dy0 + lados["arriba"],
                                                     dx1 - lados["derecha"], dy1 - lados["abajo"]))
    for k in lados:
        lados[k] += fino[k]
    m = int(margen)
    x0, x1 = dx0 + lados["izquierda"] + m, dx1 - lados["derecha"] - m
    y0, y1 = dy0 + lados["arriba"] + m, dy1 - lados["abajo"] - m
    if (x1 - x0) < 0.7 * w or (y1 - y0) < 0.7 * h:
        raise RuntimeError(f"El recorte propuesto deja menos del 70 % ({x1 - x0}×{y1 - y0} de {w}×{h}): revisa los masters "
                           f"(rectángulo con datos {[dx0, dy0, dx1, dy1]}, cobertura por ruido dentro: {lados}).")
    destino = H._ruta(carpeta) if carpeta else fs[0].parent
    if aplicar:
        destino.mkdir(parents=True, exist_ok=True)   # una carpeta nueva fallaba al guardar el primero (1 dic 2026)
    prev = Path.home() / ".setiastropilot" / "previas"
    prev.mkdir(parents=True, exist_ok=True)
    salidas, fallos = [], []
    for f, p, cab, meta in datos:
        rec = np.ascontiguousarray(p[:, y0:y1, x0:x1], dtype=np.float32)
        q = 16
        esq = {"arriba_izquierda": rec[:, :q, :q], "arriba_derecha": rec[:, :q, -q:],
               "abajo_izquierda": rec[:, -q:, :q], "abajo_derecha": rec[:, -q:, -q:]}
        vacias = {k: _r(100.0 * float((~(np.isfinite(t) & (t != 0))).any(axis=0).mean()), 1) for k, t in esq.items()}
        por_fichero[f.name]["esquinas_sin_datos_pct"] = vacias
        for k, val in vacias.items():
            if val > 0:
                fallos.append(f"{f.name}: esquina {k.replace('_', ' ')} con {val} % de píxeles sin datos (0 o NaN)")
        fr = M.franjas_borde(rec)
        por_fichero[f.name]["franjas_despues"] = fr
        por_fichero[f.name]["esquinas_jpg"] = _esquinas_jpg(rec, prev / f"recorte_{H._seguro(f.stem)}.jpg")
        for lado, filas in fr.items():
            d8 = filas["8px"]
            if max(d8["sigma_rel"]) > 1.5:
                fallos.append(f"{f.name}: franja de 8 px {lado} con ruido ×{max(d8['sigma_rel'])}")
            if rec.shape[0] == 3 and d8["dominante_pct"] > 15:
                fallos.append(f"{f.name}: franja de 8 px {lado} con dominante {d8['dominante_pct']} %")
        if aplicar:
            wv = _wcs(cab, meta, p.shape[1:])
            hdr = _cabecera_recortada(cab, wv, x0, y0)
            dst = H._libre(destino / f"{f.stem}_rec.xisf")
            img = rec[0] if rec.shape[0] == 1 else np.moveaxis(rec, 0, -1)
            ctx.save_image(np.ascontiguousarray(img), str(dst), original_format="xisf", bit_depth="32-bit floating point",
                           original_header=hdr, is_mono=(rec.shape[0] == 1))
            salidas.append(str(dst))
            _anotar_origen(str(dst), [str(f)])
    if aplicar:
        e = _estado()
        e["alineados"] = [_raiz(s) for s in salidas]
        e["recorte_ok"] = [_raiz(s) for s in salidas] if not fallos else []
        _guardar_estado(e)
    return {"pasa": not fallos, "fallos": fallos, "rect_con_datos": [dx0, dy0, dx1, dy1],
            "cobertura_por_lado_px": lados, "margen_px": m,
            "verificacion_bordes": {"1_rect_con_datos": [dx0, dy0, dx1, dy1], "2_franjas_pocos_subs_px": cob_lados,
                                    "3_borde_fino_px": fino},
            "recorte": [x0, y0, x1, y1], "quita_px": {"izquierda": x0, "derecha": w - x1, "arriba": y0, "abajo": h - y1},
            "tam": [x1 - x0, y1 - y0], "recortados": salidas, "por_fichero": por_fichero,
            "nota": ("Mira los mosaicos de esquinas (esquinas_jpg) antes de seguir. Usa los *_rec.xisf para todo lo demás "
                     "(desmezclarDualBand, gradiente, color).") if not fallos else
                    "NO PASA: revisa los fallos y las esquinas; sube el margen o recorta a mano antes del gradiente."}


def recorte_revisado(fuente):
    """True si la fuente (vista o fichero) viene de unos masters que pasaron revisarRecorte; None si no hay alineación."""
    try:
        e = _estado()
        if not e.get("alineados"):
            return None
        raices = _raices(fuente, e)
        ok = e.get("recorte_ok") or []
        if any(a in r for r in raices for a in ok):
            return True
        # Sólo es «sin revisar» si viene de los masters de la última alineación (no de otro trabajo).
        return False if any(a in r for r in raices for a in e["alineados"]) else None
    except Exception:
        return None


# --- procedencia: qué masters alineados acaban en cada capa ------------------------------------------------
# IC 1396 (14 nov 2026): las versiones de SASpro y de Siril usaron sólo el RGB y el HaO3; el SHb y el SO3 (4,9 h de
# señal) quedaron fuera sin que nada avisara, y PixInsight los usó todos. Se guarda qué alineó alinearMasters y de qué
# vistas sale cada capa nueva, y las herramientas de combinación avisan del master alineado que no entra.

def _estado_ruta():
    return Path.home() / ".setiastropilot" / "trabajo" / "procedencia.json"


def _estado():
    import json
    try:
        return json.loads(_estado_ruta().read_text(encoding="utf-8"))
    except Exception:
        return {"alineados": [], "origen": {}}


# Guarda inyección frente a paleta (20 nov 2026): con un master RGB de banda ancha alineado, la guía pide inyectar la banda
# estrecha en el RGB (combinarCandidatos); dos pasadas eligieron paleta igualmente aunque el prompt lo decía. Se decide por
# el filtro del nombre del master alineado (FILTER-NoFilter, L, RGB… frente a Ha, OIII, HaO3, SiO3, dual band…).
_NB = __import__("re").compile(r"(ha|o3|oiii|s2|sii|hb|dual|duo|tri|quad|lex|lultimate|nbz|alp|enhance)", __import__("re").I)


def _rgb_banda_ancha():
    import re
    for a in (_estado().get("alineados") or []):
        m = re.search(r"filter[-_]([a-z0-9]+)", str(a), re.I)
        f = m.group(1) if m else ""
        if f and not _NB.search(f):
            return a
    return None


# 4 dic 2026 (M31 con Qwen4 en SASpro): exportarFinal se negó con la «ruta de paleta» que había dejado el alineado de
# IC 1805 tres horas antes, y el modelo volvió al Paso 7 con el master de M31. La alineación y su ruta sólo cuentan para
# imágenes que salen de esos masters (procedencia, nombre o prefijo del objeto), y se olvidan al abrir un master ajeno.
def _clave_proc(t):
    """Nombre sin mayúsculas, separadores, tiempos (55x300s) ni sufijos de alineado o de capa."""
    t = re.sub(r"_?(alin(_rec)?|rec|starless|estrellas|stars|estirad[oa]|lineal)(?=_|$)", "", str(t).lower())
    t = re.sub(r"\d+x\d+(\.\d+)?s", "", t)
    return re.sub(r"[^a-z0-9]", "", t)


def _prefijo_objeto(alineados):
    """Prefijo común de los masters alineados (el objeto: «ic1805» de ic_1805_ha…, ic1805_r…), o '' si no lo hay."""
    import os
    c = [_clave_proc(a) for a in alineados if a]
    p = os.path.commonprefix(c) if len(c) > 1 else ""
    return p if len(p) >= 3 else ""


def procede_de_alineados(fuentes, e=None):
    """True si alguna de las fuentes (vistas o ficheros) sale de la última alineación; False si no; None si no la hay."""
    e = e if e is not None else _estado()
    al = e.get("alineados") or []
    if not al:
        return None
    raices = set()
    for f in fuentes or []:
        if f:
            raices |= _raices(f, e)
    if any(a in r for r in raices for a in al):
        return True
    claves = {_clave_proc(r) for r in raices}
    if any(len(_clave_proc(a)) >= 4 and any(_clave_proc(a) in c for c in claves) for a in al):
        return True
    pre = _prefijo_objeto(al)
    return bool(pre and any(c.startswith(pre) for c in claves))


def ruta_paso10(fuentes=None):
    """Ruta del Paso 10 anotada por alinearMasters (ruta.py) en las últimas 24 h, o None. Con fuentes, None también si
    la imagen no sale de los masters de esa alineación (otro objeto u otro trabajo)."""
    import time as _t
    e = _estado()
    ru = e.get("ruta_paso10")
    if not (isinstance(ru, dict) and _t.time() - float(ru.get("t") or 0) < 86400):
        return None
    if fuentes is not None and procede_de_alineados(fuentes, e) is False:
        return None
    return ru


def olvidar_si_ajeno(fichero):
    """Al abrir un fichero que no sale de la última alineación (ni de nada hecho con estas herramientas), la alineación,
    su revisión de recorte y su ruta del Paso 10 se olvidan (quedan en «anterior»). Devuelve un aviso o None."""
    try:
        e = _estado()
        if not (e.get("alineados") or e.get("ruta_paso10")) or not fichero:
            return None
        if _raiz(fichero) in (e.get("origen") or {}) or procede_de_alineados([fichero], e) is not False:
            return None
        n = len(e.get("alineados") or [])
        e["anterior"] = {k: e.get(k) for k in ("alineados", "recorte_ok", "ruta_paso10")}
        e["anterior"]["t"] = time.time()
        e["alineados"], e["recorte_ok"], e["ruta_paso10"] = [], [], None
        _guardar_estado(e)
        return (f"Este fichero no sale de los {n} masters de la última alineación: esa alineación (y su ruta del Paso 10) "
                "ya no cuenta para esta imagen.")
    except Exception:
        return None


def _negar_inyeccion(motivo=None, forzar=False, tipo=None):
    """Con mucha más banda estrecha que RGB (ruta de paleta), en nebulosas no se inyecta salvo motivo."""
    ru = ruta_paso10()
    if ru and ru.get("ruta") == "paleta" and not motivo and not forzar and str(tipo or "").lower() != "galaxia":
        import ruta as _ruta
        raise RuntimeError(_ruta.mensaje_inyeccion(ru))


def _negar_paleta(forzar, ha=None, oiii=None, vista=None):
    ru = ruta_paso10()
    if ru and ru.get("ruta") == "paleta":
        return                                # 24 nov 2026: banda estrecha >= 4 veces la RGB: paleta obligatoria
    rgb = _rgb_banda_ancha()
    if rgb and not forzar:
        # 21 nov 2026: tras la negativa genérica el modelo rehízo las capas desde cero y exportó el RGB solo. Se le da
        # la llamada exacta con los mismos ids que acaba de pasar.
        llamada = "combinarCandidatos(ha='" + str(ha) + "', oiii='" + str(oiii) + "', vista='" + str(vista or "<la RGB>") + "')"
        raise RuntimeError(f"Hay un master RGB de banda ancha alineado ({rgb}): con RGB que aporta color real la guía pide "
                           "inyectar la banda estrecha en el RGB, no componer una paleta (pierde el azul de reflexión y el "
                           "color real). Tus capas ya están listas: NO las rehagas (ni desmezclar, ni gradiente, ni ruido, ni "
                           f"estirado otra vez). Llama ahora a {llamada} y después aplicarCandidato con el recomendado; "
                           "luego estrellas, fondo y exportar. forzar: true sólo si el usuario ha pedido una paleta.")


def _guardar_estado(e):
    import json
    r = _estado_ruta()
    r.parent.mkdir(parents=True, exist_ok=True)
    r.write_text(json.dumps(e, ensure_ascii=False, indent=1), encoding="utf-8")


def _raiz(nombre):
    s = Path(str(nombre)).name
    for ext in (".xisf", ".fits", ".fit", ".fts", ".tif", ".tiff"):
        if s.lower().endswith(ext):
            s = s[: -len(ext)]
    return s.lower()


def _anotar_alineados(ficheros, ruta_p10=None):
    e = _estado()
    e["alineados"] = [_raiz(f) for f in ficheros]
    e["recorte_ok"] = []                      # alineación nueva: falta revisarRecorte
    e["ruta_paso10"] = ruta_p10
    _guardar_estado(e)


def _anotar_origen(vista, fuentes):
    try:
        e = _estado()
        e.setdefault("origen", {})[_raiz(vista)] = [_raiz(f) for f in fuentes]
        _guardar_estado(e)
    except Exception:
        pass


def _fuente(ctx, v):
    """Nombre de origen de una vista: su fichero si lo tiene (SASpro titula algunas vistas con OBJECT y FILTER de la
    cabecera, no con el nombre del fichero), si no su nombre."""
    if not v:
        return None
    try:
        d = H._doc(ctx, v) if isinstance(v, str) else v
        fp = (H._meta(d) or {}).get("file_path")
        return fp or H._nombre(d)
    except Exception:
        return v if isinstance(v, str) else None


def _raices(nombre, e, prof=0):
    r = _raiz(nombre)
    fuentes = e.get("origen", {}).get(r)
    if not fuentes or prof > 8:
        return {r}
    out = {r}
    for f in fuentes:
        out |= _raices(f, e, prof + 1)
    return out


def _aviso_sin_usar(usadas):
    """Aviso si algún master de la última alineación no entra (directa o indirectamente) en las vistas usadas."""
    try:
        e = _estado()
        if not e.get("alineados"):
            return None
        raices = set()
        for v in usadas:
            if v:
                raices |= _raices(v, e)
        # IC 434 (29 nov 2026): la capa «IC_434_Ha_3nm» (título de SASpro con OBJECT y FILTER), ya sin estrellas y
        # estirada, salía de ic_434_ha_3nm_55x300s_alin_rec y el aviso decía que ese master no entraba. Además del
        # nombre exacto se compara una clave sin mayúsculas, separadores, tiempos (55x300s) ni sufijos de alineado.
        def _clave(t):
            t = re.sub(r"_?(alin(_rec)?|rec|starless|estrellas|stars|estirad[oa]|lineal)(?=_|$)", "", str(t).lower())
            t = re.sub(r"\d+x\d+(\.\d+)?s", "", t)
            return re.sub(r"[^a-z0-9]", "", t)
        claves = {_clave(r) for r in raices}
        usados = [a for a in e["alineados"]
                  if any(a in r for r in raices) or (len(_clave(a)) >= 4 and any(_clave(a) in c for c in claves))]
        if not usados:                  # no se sabe de dónde salen (otra sesión, ficheros sueltos): sin aviso
            return None
        faltan = [a for a in e["alineados"] if a not in usados]
    except Exception:
        return None
    if not faltan:
        return None
    return ("Masters alineados que NO entran en esta combinación: " + ", ".join(faltan) + ". Si llevan señal de estas "
            "rayas, sepáralos (desmezclarDualBand) y júntalos con la capa de la misma raya (unirCapas): más señal, "
            "textura más suave.")


def _ruido_fino(x):
    """σ del ruido por la escala fina (x − caja 5×5), MAD sobre una muestra: casi no lo afecta la nebulosa."""
    hp = (x - M._caja(x, 2))[::3, ::3]
    return 1.4826 * float(np.median(np.abs(hp - np.median(hp))))


def unirCapas(ctx, vistas, nombre=None):
    """Paso 7 lineal: junta capas mono alineadas de la MISMA raya que salen de masters distintos (p. ej. OIII del HaO3 y
    del S2O3; SII del S2Hb y del S2O3). Cada una se lleva a la escala y el nivel de la de menos ruido (ajuste lineal en
    los píxeles sin estrellas ni recortes) y se promedian con pesos 1/σ² del ruido. Vista nueva; las de entrada no
    cambian. Es lo que hizo el dosier de PixInsight (LinearFit + media ponderada por ruido)."""
    if not vistas or len(vistas) < 2:
        raise RuntimeError("unirCapas necesita al menos dos vistas de la misma raya.")
    docs = [H._doc(ctx, v) for v in vistas]
    datos = [H._p(d.image).astype(np.float32) for d in docs]
    # Masters RGB del mismo filtro alineados (p. ej. dos noches con la misma exposición): se unen
    # canal a canal y la salida es RGB. Antes se promediaban los tres canales y salía una vista MONO (Qwen4 en M31,
    # 17 dic 2026). Mezcla de mono y color: se niega.
    color = [x.shape[0] == 3 for x in datos]
    if all(color):
        exps = set()
        for d in docs:
            try:
                cab = H._cabecera(d)
                e = float(cab.get("EXPTIME") or cab.get("EXPOSURE") or 0)
            except Exception:
                e = 0.0
            if e > 0:
                exps.add(round(e, 1))
        if len(exps) > 1:
            raise RuntimeError(f"unirCapas: masters RGB de distinta exposición ({', '.join(f'{x:g} s' for x in sorted(exps))}). "
                               "La regla es HDR siempre: componerHDR(larga, corta), aunque la larga no sature.")
    if any(color) and not all(color):
        raise RuntimeError("unirCapas: mezcla de vistas mono y RGB. Une sólo capas mono de la misma raya o masters RGB "
                           "del mismo filtro.")
    forma = datos[0].shape
    for d, x in zip(docs, datos):
        if x.shape != forma:
            raise RuntimeError(f"'{H._nombre(d)}' mide {x.shape[2]}×{x.shape[1]} y la primera {forma[2]}×{forma[1]}: "
                               "alinéalas antes (alinearMasters).")
        if not M.lineal(x[:, ::8, ::8]):
            raise RuntimeError(f"'{H._nombre(d)}' parece estirada: las capas se juntan en lineal.")
    nombres = [H._nombre(d) for d in docs]
    if all(color):
        canales, infos, bajas, irefs = [], [], [], []
        for c in range(3):
            o, inf, ir, bj = _unir_planos([x[c] for x in datos], nombres)
            canales.append(o); infos.append(inf); bajas.append(bj); irefs.append(ir)
        out = np.stack(canales)
        iref = max(set(irefs), key=irefs.count)
        info = infos[1]                                         # verde para el resumen; por canal en «canales»
        baja = float(np.mean(bajas))
    else:
        out, info, iref, baja = _unir_planos([x[0] for x in datos], nombres)
    nombre = H._seguro(nombre or f"{Path(H._nombre(docs[iref])).stem}_unida")
    meta = dict(H._meta(docs[iref]))
    meta.pop("file_path", None)
    meta.update(display_name=nombre, mono=not all(color))
    img = np.moveaxis(out, 0, -1) if all(color) else out
    nuevo = ctx.open_new_document(np.ascontiguousarray(img), metadata=meta, name=nombre)
    vista = H._nombre(H._base(nuevo)) if nuevo is not None else nombre
    _anotar_origen(vista, [_fuente(ctx, d) for d in docs])
    res = {"vista": vista, "referencia": H._nombre(docs[iref]), "capas": info,
           "ruido_baja_pct": _r(baja, 1),
           "nota": "Capa unida en lineal (vista nueva). Úsala en lugar de las sueltas en combinarCandidatos o paletas."}
    if all(color):
        res["canales"] = {k: [{"vista": x["vista"], "escala": x["escala"], "peso_pct": x["peso_pct"]} for x in inf]
                          for k, inf in zip("RGB", infos)}
        res["nota"] = ("Masters RGB unidos canal a canal en lineal (vista nueva RGB, escala de la de mejor señal). "
                       "Sigue con el gradiente (Paso 9) sobre ésta y cierra las sueltas.")
    return res


def _unir_planos(capas, nombres):
    """Núcleo de unirCapas para planos 2-D: ajuste ortogonal a la de mejor señal/ruido y media con pesos 1/σ².
    Devuelve (salida, info, índice de la referencia, bajada del ruido en %)."""
    forma = capas[0].shape
    # Señal/ruido de cada una: la de referencia es la de mejor relación (p99,5 − mediana) / ruido.
    snr = []
    for c in capas:
        s = c[::4, ::4]
        snr.append((float(np.percentile(s, 99.5)) - float(np.median(s))) / max(_ruido_fino(c), 1e-12))
    iref = int(np.argmax(snr))
    ref = capas[iref]
    hp = ref - M._caja(ref, 5)
    shp = 1.4826 * float(np.median(np.abs(hp[::4, ::4])))
    lim_hi = float(np.percentile(ref[::4, ::4], 99.8))
    util = (np.abs(hp) < 5 * max(shp, 1e-12)) & (ref < lim_hi)          # sin estrellas ni lo más brillante
    util = M._caja(util.astype(np.float32), 6) > 0.999                  # lejos de las estrellas
    util[::2, :] = False
    util[:, ::2] = False
    # El ajuste se hace sobre las capas SUAVIZADAS: con el ruido de píxel en la x la pendiente sale corta (dilución por
    # regresión) y la capa con menos señal parecía la de menos ruido (OIII del S2O3 ×0,38 y 75 % del peso; 14 nov 2026).
    ref_s = M.suave(ref, 16)
    ajustadas, info = [], []
    for i, (nm, c) in enumerate(zip(nombres, capas)):
        if i == iref:
            a, b = 1.0, 0.0
        else:
            c_s = M.suave(c, 16)
            m = util & (c < float(np.percentile(c[::4, ::4], 99.8)))
            x, y = c_s[m].astype(np.float64), ref_s[m].astype(np.float64)
            # Recta por mínimos cuadrados ortogonales (total least squares): sin sesgo aunque las dos tengan ruido.
            mx, my = x.mean(), y.mean()
            sxx, syy, sxy = ((x - mx) ** 2).mean(), ((y - my) ** 2).mean(), ((x - mx) * (y - my)).mean()
            a = (syy - sxx + np.sqrt((syy - sxx) ** 2 + 4 * sxy ** 2)) / (2 * sxy) if sxy > 0 else 1.0
            b = my - a * mx
        q = (a * c + b).astype(np.float32)
        ajustadas.append(q)
        info.append({"vista": nm, "escala": _r(float(a), 4), "nivel": _r(float(b), 6),
                     "snr": _r(snr[i], 1), "ruido": _ruido_fino(q)})
    w = np.array([1.0 / max(x["ruido"], 1e-12) ** 2 for x in info])
    w = w / w.sum()
    out = np.zeros(forma, np.float32)
    for wi, q in zip(w, ajustadas):
        out += np.float32(wi) * q
    out = np.clip(out, 0, 1)
    r_out = _ruido_fino(out)
    baja = 100.0 * (1 - r_out / max(info[iref]["ruido"], 1e-12))
    for x, wi in zip(info, w):
        x["peso_pct"] = _r(100.0 * float(wi), 1)
        x["ruido"] = _r(x["ruido"], 7)
    return out, info, iref, baja


# --- combinar la banda estrecha con el RGB (criterios de Siril) --------------------------------------------

def _peso_senal(nb, mn, sn):
    """Peso 0–1 de dónde la banda estrecha tiene señal, medido sobre la capa SUAVIZADA (radio ~6 px) y con una rampa
    de 1 a 4 σ del ruido suavizado. Píxel a píxel, el umbral seguía el ruido y la máscara salía a manchas de borde duro
    que se veían con intensidad ×2 (IC 1396, 14 nov 2026)."""
    s = M.suave(np.asarray(nb, dtype=np.float32), 12)
    ss = max(sn / 6.0, 1e-9)          # ruido de la media en ~36 px
    return np.clip(((s - mn) / ss - 1.0) / 3.0, 0, 1).astype(np.float32)


def _rellenar_estrellas(ex, mascara):
    """Exceso de banda estrecha DENTRO de la máscara de estrellas, rellenado con el de alrededor (convolución
    normalizada: caja(ex·w)/caja(w), w = fuera de la máscara, con radios crecientes hasta cubrir las estrellas grandes).
    5 dic 2026, B33 (tercera vez): con ex[estrellas] = 0, al quitar las estrellas (StarX) la nebulosa de debajo se
    quedaba sin el Hα y salían cuadrados oscuros (la máscara es una caja dilatada 5×5) en la zona roja.
    Devuelve (ex, razón media dentro / anillo de 6 px): < 0,7 es que el relleno no llega (no_cumple)."""
    mascara = np.asarray(mascara, dtype=bool)
    if not mascara.any():
        return ex, None
    ex = np.asarray(ex, dtype=np.float32)
    w = (~mascara).astype(np.float32)
    exw = np.where(mascara, 0.0, ex).astype(np.float32)
    out = exw.copy()
    falta = mascara.copy()
    for r in (3, 6, 12, 24, 48, 96):
        den = M._caja(w, r)
        ok = falta & (den > 0.2)
        if ok.any():
            num = M._caja(exw, r)
            out[ok] = num[ok] / den[ok]
            falta &= ~ok
        if not falta.any():
            break
    out[falta] = 0.0
    anillo = (M._caja(mascara.astype(np.float32), 6) > 0) & ~mascara
    fuera = float(out[anillo].mean()) if anillo.any() else 0.0
    dentro = float(out[mascara].mean())
    return out, (dentro / fuera if fuera > 1e-12 else None)


def _excesos(base, nb, cielo_px, estrellas_px, obj_px):
    mb, mn = float(np.median(base[cielo_px])), float(np.median(nb[cielo_px]))
    sn = 1.4826 * float(np.median(np.abs(nb[cielo_px] - mn)))
    zona = obj_px & ~estrellas_px & ((nb - mn) > 3 * max(sn, 1e-9))
    if zona.sum() < 500:
        zona = ~estrellas_px & ((nb - mn) > 3 * max(sn, 1e-9))
    k = float(np.median((base[zona] - mb) / np.maximum(nb[zona] - mn, 1e-9))) if zona.sum() >= 100 else 1.0
    k = float(np.clip(k, 0.05, 20))
    ex = np.clip((nb - mn) * k - (base - mb), 0, None)
    ex = ex * _peso_senal(nb, mn, sn)
    ex, _ = _rellenar_estrellas(ex, estrellas_px)
    return ex, _r(k, 4)


def _picos_estrellas(nb, borde=12):
    """Picos de estrella (máximos locales > 15 σ del paso alto) a más de `borde` px del marco: (ys, xs, altura)."""
    hp = nb - M._caja(nb, 5)
    s = 1.4826 * float(np.median(np.abs(hp[::4, ::4] - np.median(hp[::4, ::4]))))
    cand = hp > 15 * max(s, 1e-12)
    cand[:borde, :] = cand[-borde:, :] = False
    cand[:, :borde] = cand[:, -borde:] = False
    ys, xs = np.nonzero(cand)
    v = hp[ys, xs]
    pico = np.ones(len(ys), bool)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dy or dx:
                pico &= v >= hp[ys + dy, xs + dx]
    ys, xs = ys[pico], xs[pico]
    return ys, xs, hp[ys, xs]


def _fwhm_estrellas(img, ys, xs, tope, n=300):
    """FWHM mediana (px) de las estrellas dadas no recortadas: área por encima de la mitad del pico, con el fondo en un
    anillo de 10–15 px (FWHM = 2·√(área/π))."""
    R = 15
    yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
    rr = np.hypot(yy, xx)
    an, dentro = (rr >= 10) & (rr <= R), rr <= 9
    f = []
    for y, x in zip(ys, xs):
        if y < R or x < R or y + R >= img.shape[0] or x + R >= img.shape[1]:
            continue
        st = img[y - R:y + R + 1, x - R:x + R + 1]
        if st.max() > tope:
            continue
        st = st - np.median(st[an])
        pk = float(st[R - 1:R + 2, R - 1:R + 2].max())
        if pk <= 0:
            continue
        a = int(((st > 0.5 * pk) & dentro).sum())
        f.append(2.0 * np.sqrt(a / np.pi))
        if len(f) >= n:
            break
    return float(np.median(f)) if len(f) >= 10 else None


def _flujos_estrellas_fwhm(base, nb, max_n=800, radio=None, fwhms=None):
    """Flujos de estrellas en las dos tomas con apertura según el seeing: radio 3 × FWHM de la más ancha de las dos
    (como HDR Composition de SASpro dev, 1 dic 2026), fondo local en anillo de r+2 a r+2+máx(4, 2·FWHM), fuera las
    estrellas recortadas en cualquiera de las dos y las que tienen otra estrella dentro del anillo. Con 4 px fijos la
    razón larga/corta salía corta cuando el seeing cambia entre noches (IC 63 120/30 s: 3,28 frente a 3,61 con 12 px;
    M31 120/60 s: ~5 % corta). radio: el de otra medida (para los canales). fwhms (dict): si se da, guarda en él la
    FWHM de cada toma ('base', 'nb'). Devuelve (fb, fn, radio, fwhm)."""
    tb, tn = 0.8 * float(base.max()), 0.8 * float(nb.max())
    ys, xs, v = _picos_estrellas(nb)
    orden = np.argsort(-v)
    ys, xs = ys[orden], xs[orden]
    fwhm = None
    if radio is None:
        fb_, fn_ = _fwhm_estrellas(base, ys, xs, tb), _fwhm_estrellas(nb, ys, xs, tn)
        if fwhms is not None:
            fwhms.update(base=fb_, nb=fn_)
        if fb_ is None or fn_ is None:
            return np.array([]), np.array([]), None, None
        fwhm = max(fb_, fn_)
        radio = float(np.clip(3.0 * fwhm, 4.0, 30.0))
    r_in = radio + 2.0
    r_out = r_in + max(4.0, 2.0 * (fwhm if fwhm else radio / 3.0))
    R = int(np.ceil(r_out))
    yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
    rr = np.hypot(yy, xx)
    ap, an = rr <= radio, (rr >= r_in) & (rr <= r_out)
    # vecinas: picos a menos de r_out (con su propio pico ≥ 5 % del de la estrella medida)
    from scipy.spatial import cKDTree
    arbol = cKDTree(np.c_[ys, xs]) if len(ys) else None
    vs = v[orden]
    fb, fn = [], []
    for j in range(min(len(ys), 6 * max_n)):
        y, x = ys[j], xs[j]
        if y < R or x < R or y + R >= base.shape[0] or x + R >= base.shape[1]:
            continue
        cerca = [i for i in arbol.query_ball_point((y, x), r_out) if i != j]
        if any(vs[i] >= 0.05 * vs[j] for i in cerca):
            continue
        bb, nn = base[y - R:y + R + 1, x - R:x + R + 1], nb[y - R:y + R + 1, x - R:x + R + 1]
        if bb.max() > tb or nn.max() > tn:
            continue
        f1 = float((bb[ap] - np.median(bb[an])).sum())
        f2 = float((nn[ap] - np.median(nn[an])).sum())
        if f1 > 0 and f2 > 0:
            fb.append(f1); fn.append(f2)
        if len(fb) >= max_n:
            break
    return np.array(fb), np.array(fn), radio, fwhm


def _flujos_estrellas(base, nb, max_n=600):
    ys, xs, v = _picos_estrellas(nb)
    orden = np.argsort(-v)[: 4 * max_n]
    yy, xx = np.mgrid[-9:10, -9:10]
    rr = np.hypot(yy, xx)
    ap, an = rr <= 4, (rr >= 6) & (rr <= 9)
    fb, fn = [], []
    for j in orden:
        y, x = ys[j], xs[j]
        bb, nn = base[y - 9:y + 10, x - 9:x + 10], nb[y - 9:y + 10, x - 9:x + 10]
        if bb.max() > 0.9:
            continue
        f1 = float((bb[ap] - np.median(bb[an])).sum())
        f2 = float((nn[ap] - np.median(nn[an])).sum())
        if f1 > 0 and f2 > 0:
            fb.append(f1); fn.append(f2)
        if len(fb) >= max_n:
            break
    return np.array(fb), np.array(fn)


def _tope_exceso(ex, base, cielo_px, estrellas_px, obj_px):
    """Tope: ×1 como mucho duplica la nebulosa sobre el cielo del canal de banda ancha (mediana en la zona del objeto sin
    estrellas). 25 nov 2026: sólo se aplicaba con el escalado por estrellas; con capas sin estrellas (starless) se caía a
    _excesos, sin tope, y en IC 405 (Siril, el mismo código) el Hα subió la nebulosa roja un 41 000 % (rojo puro)."""
    mb = float(np.median(base[cielo_px]))
    zona = obj_px & ~estrellas_px
    s_base = float(np.median(base[zona])) - mb if zona.any() else 0.0
    s_ex = float(np.median(ex[zona])) if zona.any() else 0.0
    if s_ex <= 0 and zona.any():
        s_ex = float(np.percentile(ex[zona], 75))
    tope = 1.0
    if s_base > 0 and s_ex > s_base:
        tope = s_base / s_ex
        ex = ex * tope
    elif s_base <= 0 and s_ex > 0:
        tope = 0.0                                     # el canal no tiene nebulosa medible: no hay a qué escalar
        ex = ex * 0.0
    return ex, tope, (_r(s_ex / s_base, 2) if s_base > 0 else None)


def _excesos_estrellas(base, nb, cielo_px, estrellas_px, obj_px, sin_estrellas=False):
    fb, fn = (np.array([]), np.array([])) if sin_estrellas else _flujos_estrellas(base, nb)
    if len(fb) < 20:
        ex, k = _excesos(base, nb, cielo_px, estrellas_px, obj_px)
        ex, tope, puro = _tope_exceso(ex, base, cielo_px, estrellas_px, obj_px)
        return ex, {"k_nebulosa": k, "exceso_puro_sobre_rgb": puro, "tope": _r(tope, 3),
                    "aviso": "capa sin estrellas: escalada por la nebulosa (mejor la capa lineal CON estrellas)"}
    k = float(np.median(fb / fn))
    mb, mn = float(np.median(base[cielo_px])), float(np.median(nb[cielo_px]))
    sn = 1.4826 * float(np.median(np.abs(nb[cielo_px] - mn)))
    ex = np.clip((nb - mn) * k - (base - mb), 0, None)
    with np.errstate(over="ignore", invalid="ignore"):
        ex = ex * _peso_senal(nb, mn, sn)
    ex, relleno = _rellenar_estrellas(ex, estrellas_px)
    ex, tope, puro = _tope_exceso(ex, base, cielo_px, estrellas_px, obj_px)
    return ex, {"k_estrellas": _r(k, 3), "exceso_puro_sobre_rgb": puro, "tope": _r(tope, 3),
                "relleno_estrellas_x": _r(relleno, 2) if relleno is not None else None}


def _capa(ctx, vista, forma):
    d = H._doc(ctx, vista)
    c = H._p(d.image)
    c = c[0] if c.shape[0] == 1 else c.mean(axis=0)
    if c.shape != forma:
        raise RuntimeError(f"La vista '{H._nombre(d)}' mide {c.shape[1]}×{c.shape[0]} y el RGB {forma[1]}×{forma[0]}: "
                           "alinéalos antes (alinearMasters).")
    return c.astype(np.float32)


_MARGEN_RG = {"emision": 1.8, "galaxia": 1.3, "reflexion": 1.2, "cumulo": 1.2}


def _tipo_amplio(tipo):
    t = str(tipo or "").lower()
    for clave, palabras in (("galaxia", ("galax",)), ("reflexion", ("reflex",)), ("cumulo", ("cúmulo", "cumulo")),
                            ("emision", ("emisi", "hii", "nebulosa", "remanente", "planetaria"))):
        if any(p in t for p in palabras):
            return clave
    return None


def combinarCandidatos(ctx, ha, oiii=None, vista=None, intensidades=(0.5, 0.75, 1.0), con_oiii=True, ruido_max=1.25,
                       tipo=None, motivo=None, forzar=False, sin_estrellas=False):
    """Paso 10 lineal: compara cómo añadir Hα (y OIII), vistas mono alineadas, al RGB lineal 'vista'. La vista no
    cambia: aplicarCandidato(id).
    Con la ruta de paleta anotada por alinearMasters (banda estrecha >= 4 veces la RGB) se niega en nebulosas salvo
    'motivo' (nebulosa de emisión y reflexión, o el usuario pide color RGB): 24 nov 2026, IC 1396.
    sin_estrellas: el RGB y la banda estrecha son lineales SIN estrellas; no se busca escala ni prueba en las estrellas
    y el Hα se escala por la nebulosa (con el mismo tope).
    """
    _negar_inyeccion(motivo, forzar, tipo)
    d = H._doc(ctx, vista)
    p = H._p(d.image)
    if p.shape[0] != 3:
        raise RuntimeError("combinarCandidatos necesita el RGB en color (vista).")
    if not M.lineal(p[:, ::8, ::8]):
        raise RuntimeError("El RGB parece estirado: la banda estrecha se combina en lineal, tras el color (Paso 10).")
    Ha = _capa(ctx, ha, p.shape[1:])
    O = _capa(ctx, oiii, p.shape[1:]) if oiii else None
    # 25 nov 2026, IC 405 en Siril: el modelo pasó las capas YA ESTIRADAS sobre el RGB lineal; la escala salía al mínimo
    # del recorte (0,05, ~150 veces de más) y el final quedó rojo puro.
    for nom, capa, v in (("Hα", Ha, ha), ("OIII", O, oiii)):
        if capa is not None and float(np.median(capa[::4, ::4])) >= 0.05:
            raise RuntimeError(f"La capa {nom} ('{v}') está estirada (mediana {_r(float(np.median(capa[::4, ::4])), 3)}) "
                               "y el RGB es lineal: la banda estrecha se combina en lineal. Pasa la capa lineal tras "
                               "gradiente (y ruido), con estrellas si la tienes, no la estirada.")
    z = M.zonas_objeto_cielo(p)
    cielo_px, obj_px, est_px = z["cielo_px"], z["obj_px"], z["est_px"]
    _, k_neb = _excesos(p[0], Ha, cielo_px, est_px, obj_px)
    # 29 nov 2026, IC 434: con las dos capas sin estrellas, los picos que quedan (restos de halos, bordes de filamentos
    # tras NoiseX) daban la misma relación nebulosa/«estrellas» en el RGB y en el Hα (×1,24) y la prueba del dual band
    # saltaba en falso. Con sin_estrellas se salta esa prueba y se escala por la nebulosa.
    fb, fn = (np.array([]), np.array([])) if sin_estrellas else _flujos_estrellas(p[0], Ha)
    if len(fb) >= 20 and k_neb:
        contraste = float(np.median(fb / fn)) / max(float(k_neb), 1e-9)
        if contraste < 1.5:
            raise RuntimeError(f"El RGB ('{H._nombre(d)}') y la capa Hα tienen la misma relación nebulosa/estrellas "
                               f"(×{_r(contraste, 2)}): parece el propio dual band, no el RGB de banda ancha.")
    exH, kH = _excesos_estrellas(p[0], Ha, cielo_px, est_px, obj_px, sin_estrellas)
    exO, kO = (_excesos_estrellas(0.5 * (p[1] + p[2]), O, cielo_px, est_px, obj_px, sin_estrellas)
               if O is not None else (None, None))
    cel = z["medidas"]["_celdas"]

    def medir(q):
        rgb = M.cielo_por_canal(q, cel)
        dom = 100.0 * (max(rgb) - min(rgb)) / max(float(np.mean(rgb)), 1e-9)
        L = q.mean(axis=0)
        cie = float(np.median(L[cielo_px]))
        ruido = 1.4826 * float(np.median(np.abs(L[cielo_px] - cie)))
        neb = float(np.median(q[0][obj_px])) - float(np.median(q[0][cielo_px])) if obj_px.any() else 0.0
        neb_o = float(np.median(q[2][obj_px])) - float(np.median(q[2][cielo_px])) if obj_px.any() else 0.0
        rg = float(np.median(q[0][est_px] / np.maximum(q[1][est_px], 1e-6))) if est_px.any() else None
        zo = obj_px & ~est_px
        rg_obj = None
        if zo.any():
            cr, cg = float(np.median(q[0][cielo_px])), float(np.median(q[1][cielo_px]))
            sr, sg = float(np.median(q[0][zo])) - cr, float(np.median(q[1][zo])) - cg
            rg_obj = sr / sg if sg > 1e-9 else None
        return {"nebulosa_rojo": neb, "nebulosa_azul": neb_o, "ruido_cielo": ruido, "dominante_cielo_pct": _r(dom, 1),
                "color_estrellas_rg": rg, "objeto_rg": rg_obj}

    m0 = medir(p)
    variantes = [(f"Hα en el rojo ×{a:g}", a, 0.0) for a in intensidades]
    if O is not None and con_oiii:
        variantes += [(f"Hα en el rojo ×{a:g} + OIII en verde y azul ×{a:g}", a, a) for a in intensidades]

    def hacer(a, b):
        def f(q):
            q = q.copy()
            q[0] = q[0] + a * exH
            if b and exO is not None:
                q[1] = q[1] + b * exO
                q[2] = q[2] + b * exO
            return np.clip(q, 0, 1)
        return f

    def metricas(q):
        m = medir(q)
        return {k: (v if k == "objeto_rg" else _r(v, 6) if isinstance(v, float) else v) for k, v in m.items()}

    lista = [(n, "combinar_propio", {}, (lambda q, f=hacer(a, b): f(q))) for n, a, b in variantes]
    r = H._comparar(ctx, d, "combinacion", lista, metricas)
    for x, (_, a, b) in zip(r["candidatos"], variantes):
        m = x["metricas"]
        gan_h = 100.0 * (m["nebulosa_rojo"] / max(m0["nebulosa_rojo"], 1e-9) - 1)
        gan_o = 100.0 * (m["nebulosa_azul"] / max(m0["nebulosa_azul"], 1e-9) - 1) if b else 0.0
        ruido_x = m["ruido_cielo"] / max(m0["ruido_cielo"], 1e-12)
        cambio = (100.0 * (m["color_estrellas_rg"] / m0["color_estrellas_rg"] - 1)
                  if m0["color_estrellas_rg"] and m["color_estrellas_rg"] else 0.0)
        fal = []
        if ruido_x > ruido_max:
            fal.append(f"el ruido del cielo sube ×{_r(ruido_x, 2)} (> ×{ruido_max})")
        if m["dominante_cielo_pct"] >= 5 and m["dominante_cielo_pct"] > m0["dominante_cielo_pct"] + 1:
            fal.append(f"dominante del cielo {m['dominante_cielo_pct']} % (antes {m0['dominante_cielo_pct']} %)")
        # 5 dic 2026, B33: bajo las estrellas el exceso debe seguir al de alrededor (si no, cuadrados oscuros al
        # quitar las estrellas). Relleno < 70 % del anillo: no_cumple.
        for nom_c, kk in (("Hα", kH), ("OIII", kO if b else None)):
            rel = (kk or {}).get("relleno_estrellas_x")
            if rel is not None and rel < 0.7:
                fal.append(f"el {nom_c} bajo las estrellas es el {_r(100 * rel, 0)} % del de alrededor (< 70 %): huecos al quitar las estrellas")
        if abs(cambio) > 10:
            fal.append(f"el color de las estrellas cambia un {_r(cambio, 1)} %")
        # 25 nov 2026: topes duros (IC 405 en Siril: +41 000 % y R/G del objeto ~160 sin ningún no_cumple).
        rg_x = (m["objeto_rg"] / m0["objeto_rg"]) if m0["objeto_rg"] and m.get("objeto_rg") and m0["objeto_rg"] > 0 else None
        if rg_x is not None and (rg_x > 2.5 or rg_x < 0.4):
            fal.append(f"el R/G de la nebulosa cambia ×{_r(rg_x, 2)} (máx ×2,5): el Hα domina el color")
        if gan_h > 250 or gan_o > 250:
            fal.append(f"la nebulosa sube un {_r(max(gan_h, gan_o), 0)} % (máx 250 %): banda estrecha mal escalada")
        x["metricas"] = {"nebulosa_halfa_ganada_pct": _r(gan_h, 1), "nebulosa_oiii_ganada_pct": _r(gan_o, 1),
                         "ruido_cielo_x": _r(ruido_x, 3), "dominante_cielo_pct": m["dominante_cielo_pct"],
                         "color_estrellas_cambio_pct": _r(cambio, 1),
                         "objeto_rg_x": _r(rg_x, 2) if rg_x is not None else None,
                         "objeto_rg": _r(m["objeto_rg"], 2) if m.get("objeto_rg") is not None else None}
        x["no_cumple"] = fal
    ok = [x for x in r["candidatos"] if not x["no_cumple"]
          and x["metricas"]["nebulosa_halfa_ganada_pct"] + x["metricas"]["nebulosa_oiii_ganada_pct"] >= 5]
    fuerza = {x['id']: a for x, (_, a, _b) in zip(r["candidatos"], variantes)}
    if any(fuerza.get(x["id"], 0) <= 1.0 for x in ok):
        # Por encima de ×1 se exagera el Hα frente a lo que dicen las estrellas: en IC 405 (19 nov 2026) Qwen eligió
        # ×1,5, la mayor ganancia, y el rojo salió R/G 6 frente a 1,8–2,5 de las referencias. Se recomienda hasta ×1.
        ok = [x for x in ok if fuerza.get(x["id"], 0) <= 1.0]
    # 25 nov 2026 (IC 405 en SAS, v7b: R/G 2,74, demasiado roja; la imagen objetivo es un color «suave»): margen de
    # cambio del R/G del objeto por tipo. Por encima se puede elegir, pero no se recomienda.
    margen = _MARGEN_RG.get(_tipo_amplio(tipo), 1.6)
    suaves = [x for x in ok if (x["metricas"].get("objeto_rg_x") or 1.0) <= margen]
    for x in ok:
        if x not in suaves:
            x["aviso"] = f"el R/G del objeto cambia ×{x['metricas']['objeto_rg_x']} (margen ×{margen} para este tipo)"
    if suaves:
        ok = suaves
    r["margen_rg_x"] = margen
    if ok:
        mejor = max(ok, key=lambda x: x["metricas"]["nebulosa_halfa_ganada_pct"] + x["metricas"]["nebulosa_oiii_ganada_pct"])
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: la nebulosa gana un {mm['nebulosa_halfa_ganada_pct']} % en Hα"
                       + (f" y un {mm['nebulosa_oiii_ganada_pct']} % en OIII" if mm["nebulosa_oiii_ganada_pct"] else "")
                       + f", con el ruido del cielo ×{mm['ruido_cielo_x']} y las estrellas sin cambiar de color.")
    else:
        r["recomendado"] = None
        r["motivo"] = "Ninguna cumple o ninguna aporta (≥ 5 % de nebulosa): ver no_cumple; sigue con el RGB tal cual."
    r.update(antes={k: (_r(v, 6) if isinstance(v, float) else v) for k, v in m0.items()}, escala_ha=kH, escala_oiii=kO)
    r["leyenda"] = ("Se suma sólo el EXCESO de la banda estrecha sobre el canal de banda ancha, escalada por las estrellas "
                    "y sin ellas (salen del RGB). La vista NO ha cambiado: aplicarCandidato(id).")
    aviso = _aviso_sin_usar([_fuente(ctx, d), _fuente(ctx, ha), _fuente(ctx, oiii)])
    if aviso:
        r["aviso_masters"] = aviso
    return H._galeria(r, p, "diferencia")


def combinarEstiradoCandidatos(ctx, ha=None, oiii=None, vista=None, mezclas=(0.5, 0.7, 0.85), verde=0.0, maximo=True,
                               igualar="ambos", tipo=None, motivo=None, forzar=False, ruido_max=1.25, pantalla=None,
                               paleta=None, cromas=(1.0, 1.5, 2.0), tope_cielo=1.0):
    """Hα (y OIII) en el RGB YA ESTIRADO, sin estrellas (29 nov 2026, «Combine Ha with RGB» del esquema HaRGB v2.2E de
    Bernhard): las capas estiradas por separado se igualan al canal que reciben (mismo cielo y mismo recorrido
    cielo→p99) y se mezclan: R' = (1−k)·R + k·Hα, y con verde > 0 también G' = (1−verde·k)·G + verde·k·Hα (el naranja
    del esquema); con OIII, G y B igual con k/2 y k. Con maximo, además R' = max(R, Hα). Con pantalla (por defecto en
    galaxias o con 'paleta'), la emisión sin continuo en modo pantalla con los negros recortados hasta que el cielo sube
    ≤ tope_cielo % y el croma ×cromas (3 dic 2026, vídeo de Seti Astro de M31, pantalla_nb.py); con 'paleta' y sin 'ha'
    sólo pantalla. La vista no cambia: aplicarCandidato(id)."""
    import pantalla_nb as PN
    _negar_inyeccion(motivo, forzar, tipo)
    d = H._doc(ctx, vista)
    p = H._p(d.image)
    if p.shape[0] != 3:
        raise RuntimeError("combinarEstiradoCandidatos necesita el RGB en color (vista).")
    if M.lineal(p[:, ::8, ::8]):
        raise RuntimeError("El RGB parece lineal: en lineal se usa combinarCandidatos; esta herramienta es para el RGB y "
                           "el Hα ya estirados (cada uno con estirarCandidatos).")
    Pal = None
    if paleta:
        dp = H._doc(ctx, paleta)
        Pal = H._p(dp.image).astype(np.float32)
        if Pal.shape[1:] != p.shape[1:]:
            raise RuntimeError(f"La paleta '{H._nombre(dp)}' mide {Pal.shape[2]}×{Pal.shape[1]} y el RGB "
                               f"{p.shape[2]}×{p.shape[1]}: alinéalas antes (alinearMasters).")
        if M.lineal(Pal[:, ::8, ::8]):
            raise RuntimeError("La paleta parece lineal: estírala antes (va en pantalla sobre el RGB estirado).")
    if ha is None and Pal is None:
        raise ValueError("Falta ha (capa Hα estirada) o paleta (la HOO sin continuo y estirada, para pantalla).")
    solo_pantalla = ha is None
    if pantalla is None:
        pantalla = Pal is not None or _tipo_amplio(tipo) == "galaxia"
    if solo_pantalla and not pantalla:
        raise ValueError("Sin 'ha' sólo hay modo pantalla: quita pantalla=false o pasa ha.")
    Ha = _capa(ctx, ha, p.shape[1:]) if ha else Pal[0]
    O = _capa(ctx, oiii, p.shape[1:]) if oiii else None
    for nom, capa in (("Hα", Ha), ("OIII", O)):
        if capa is not None and M.lineal(capa[None, ::8, ::8]):
            raise RuntimeError(f"La capa {nom} parece lineal: estírala antes (estirarCandidatos) o usa combinarCandidatos "
                               "con todo lineal.")
    z = M.zonas_objeto_cielo(p)
    cielo_px, obj_px = z["cielo_px"], z["obj_px"]
    # IC 434 (29 nov 2026): igualado al rojo por cielo y p99, el Hα de 4,5 h quedaba tan brillante como el R y la mezcla
    # ganaba −2 a +1 % de nebulosa. Por defecto ahora sólo se lleva su cielo al del rojo (cada capa ya viene estirada por
    # su lado, como en el esquema de Bernhard) y conserva su brillo; "p99" deja el igualado anterior (más señal/ruido,
    # casi sin brillo); "ambos" (por defecto) saca las dos.
    _m = cielo_px if cielo_px.any() else np.ones(Ha.shape, bool)
    HR = {"p99": _igualar(Ha, p[0], cielo_px).astype(np.float32),
          "cielo": np.clip(Ha - float(np.median(Ha[_m])) + float(np.median(p[0][_m])), 0, 1).astype(np.float32)}
    modos = ["cielo", "p99"] if igualar not in ("cielo", "p99") else [igualar]
    Hr = HR["p99"]
    Ob = _igualar(O, p[2], cielo_px).astype(np.float32) if O is not None else None
    Og = _igualar(O, p[1], cielo_px).astype(np.float32) if O is not None else None
    cel = z["medidas"]["_celdas"]
    # max(R, Hα) con el cielo protegido (29 nov 2026, IC 434: el máximo de dos capas con ruido sube el cielo del rojo y la
    # dominante pasó del 2,9 al 12,3 %). El exceso del Hα sobre el R sólo entra donde el Hα supera su cielo en más de
    # 1σ, con rampa hasta 3σ; en el cielo queda el R.
    _cm = cielo_px if cielo_px.any() else np.ones(Hr.shape, bool)
    _hc = float(np.median(Hr[_cm]))
    _hs = max(1.4826 * float(np.median(np.abs(Hr[_cm] - _hc))), 1e-5)
    peso_max = np.clip((Hr - _hc - _hs) / (2 * _hs), 0, 1).astype(np.float32)

    def medir(q):
        # IC 434 (29 nov 2026): con las celdas de cielo del RGB de partida la dominante salía 2,3 % y fondoCandidatos midió
        # 15 % en la mezcla (las celdas más oscuras ya eran otras, en el polvo teñido). Se mide también con las celdas de
        # cielo de la imagen mezclada, como fondoCandidatos, y vale la peor.
        def _dom(v):
            return 100.0 * (max(v) - min(v)) / max(float(np.mean(v)), 1e-9)
        rgb = M.cielo_por_canal(q, cel)
        try:
            rgb2 = M.cielo_por_canal(q, M.cielo(q)["_celdas"])
        except Exception:
            rgb2 = rgb
        dom = max(_dom(rgb), _dom(rgb2))
        L = q.mean(axis=0)
        cie = float(np.median(L[cielo_px]))
        ruido = 1.4826 * float(np.median(np.abs(L[cielo_px] - cie)))
        zo = obj_px if obj_px.any() else np.ones(L.shape, bool)
        sr, sg = (float(np.median(q[c][zo])) - rgb[c] for c in (0, 1))
        sb = float(np.median(q[2][zo])) - rgb[2]
        t_obj, c_obj = PN.tono(q[:, ::2, ::2], zo[::2, ::2])
        return {"cielo_rgb": [round(v, 4) for v in (rgb2 if _dom(rgb2) >= _dom(rgb) else rgb)], "nebulosa_rojo": sr, "nebulosa_azul": sb, "ruido_cielo": ruido, "dominante_cielo_pct": dom,
                "objeto_rg": sr / sg if sg > 1e-6 else None, "sat_objeto": float(M.saturacion(q)[zo].mean()),
                "cielo_l": float(np.median(L[cielo_px])) if cielo_px.any() else cie, "tono_objeto": t_obj,
                "croma_objeto": c_obj}

    m0 = medir(p)

    # IC 434 (29 nov 2026): donde el Hα es mucho más oscuro que el R (polvo, halo de Alnitak, que es luz de estrella en
    # banda ancha) cambiar el rojo por el Hα dejaba G+B: cian. Primero se limitó la bajada a 2σ por píxel (bb05d17) y no
    # bastó: en el polvo la diferencia es pequeña pero sistemática (R 0,133 frente a Hα 0,124, RGB neutro). Ahora se
    # compara a gran escala (suave, radio 24 px): donde el Hα es en promedio más oscuro que el R se sube lo que falta. El
    # rojo no baja a gran escala en ningún sitio; la diferencia píxel a píxel (ruido) sigue promediándose.
    _base = {}

    def _hr_sin_cian(modo):
        if modo not in _base:
            h = HR[modo]
            _base[modo] = np.clip(h + np.maximum(-M.suave(h - p[0], 24), 0), 0, 1).astype(np.float32)
        return _base[modo]

    def hacer(k, g, b, mx, modo="p99"):
        Hr = _hr_sin_cian(modo)

        def f(q):
            q = q.astype(np.float32).copy()
            r0 = q[0].copy()
            q[0] = (1 - k) * r0 + k * Hr
            if mx:   # el máximo, siempre con el Hα igualado por p99 (con el de «cielo» sería casi todo Hα)
                Hp = HR["p99"]
                q[0] = q[0] + peso_max * np.maximum(Hp - q[0], 0)
            if g:
                q[1] = (1 - g * k) * q[1] + g * k * Hr
            if b and Ob is not None:
                q[1] = (1 - 0.5 * b) * q[1] + 0.5 * b * Og
                q[2] = (1 - b) * q[2] + b * Ob
            return np.clip(q, 0, 1)
        return f

    variantes = []
    _et = {"cielo": "Hα con su brillo", "p99": "Hα igualado al R (p99)"}
    for modo in (modos if not solo_pantalla else []):
        et = _et[modo] + ", " if len(modos) > 1 else "Hα "
        variantes += [(f"{et}mezcla {k:g} en el rojo" + (f" y en el verde ×{verde:g}" if verde else ""), k, verde, 0.0,
                       False, modo) for k in mezclas]
        if verde:
            # Sin verde (IC 434: con el verde del esquema el rojo de la nebulosa se volvió marrón anaranjado).
            kt = sorted(mezclas)[len(mezclas) // 2]
            variantes.append((f"{et}mezcla {kt:g} en el rojo, sin verde", kt, 0.0, 0.0, False, modo))
    if maximo and not solo_pantalla:
        variantes.append(("Hα en el rojo por máximo (max(R, Hα) fuera del cielo)", 0.0, 0.0, 0.0, True, "p99"))
    if O is not None and not solo_pantalla:
        variantes += [(f"Hα mezcla {k:g} + OIII en verde y azul {k:g}", k, verde, k, False, modos[-1]) for k in mezclas]
    lista = [(n, "combinar_estirado", {}, (lambda q, f=hacer(k, g, b, mx, mo): f(q))) for n, k, g, b, mx, mo in variantes]
    pant = {}
    if pantalla:
        capa = PN.capa_emision(Ha, O, Pal)
        que = "paleta" if Pal is not None else ("HOO" if O is not None else "Hα")
        negro, sube_b, sube_0 = PN.negro_para_cielo(p, capa, cielo_px, float(tope_cielo))
        con_azul = Pal is not None or O is not None
        # Cada croma con su negro: con más croma el ruido del cielo de la capa se separa por canales, el recorte a 0 sube
        # su media y con el negro del ×1 el cielo subía 1,1–1,2 % (prueba sintética, 3 dic 2026).
        negros = {float(s_): (PN.negro_para_cielo(p, capa, cielo_px, float(tope_cielo), s=float(s_))[0]
                              if abs(float(s_) - 1.0) > 1e-6 else negro) for s_ in cromas}
        r_pant = {"emision": que, "negro": _r(negro, 4), "cielo_sube_sin_recorte_pct": _r(sube_0, 2),
                  "cielo_sube_con_negro_pct": _r(sube_b, 2), "tope_cielo_pct": float(tope_cielo),
                  "negro_por_croma": {f"{s_:g}": _r(b_, 4) for s_, b_ in negros.items()}}
        pv = [(f"Pantalla de la {que} sin recortar negros (como sale)", 0.0, 1.0)] if negro > 0 else []
        pv += [(f"Pantalla de la {que}, negros en {b_:.3f}, croma ×{s_:g}", b_, s_) for s_, b_ in negros.items()]
        for nombre_, b_, s_ in pv:
            pant[len(variantes)] = (b_, s_)
            variantes.append((nombre_, 0.0, 0.0, 1.0 if con_azul else 0.0, False, "pantalla"))
            lista.append((nombre_, "combinar_pantalla", {}, (lambda q, b_=b_, s_=s_: PN.hacer(q, capa, b_, s_))))

    def metricas(q):
        return {k: (_r(v, 6) if isinstance(v, float) else v) for k, v in medir(q).items()}

    r = H._comparar(ctx, d, "combinacion", lista, metricas)
    _idx = {v[0]: i for i, v in enumerate(variantes)}
    for x, (_, k, g, b, mx) in zip(r["candidatos"], [v[:5] for v in variantes]):
        m = x["metricas"]
        es_pant = _idx.get(x["metodo"].replace(" (con máscara)", "")) in pant
        gan_h = 100.0 * (m["nebulosa_rojo"] / max(m0["nebulosa_rojo"], 1e-9) - 1)
        gan_o = 100.0 * (m["nebulosa_azul"] / max(m0["nebulosa_azul"], 1e-9) - 1) if b else 0.0
        ruido_x = m["ruido_cielo"] / max(m0["ruido_cielo"], 1e-12)
        rg_x = (m["objeto_rg"] / m0["objeto_rg"]) if m0["objeto_rg"] and m.get("objeto_rg") and m0["objeto_rg"] > 0 else None
        fal = []
        if ruido_x > ruido_max:
            fal.append(f"el ruido del cielo sube ×{_r(ruido_x, 2)} (> ×{ruido_max})")
        if m["dominante_cielo_pct"] >= 5 and m["dominante_cielo_pct"] > m0["dominante_cielo_pct"] + 1:
            fal.append(f"dominante del cielo {_r(m['dominante_cielo_pct'], 1)} % (antes {_r(m0['dominante_cielo_pct'], 1)} %)")
        if rg_x is not None and (rg_x > 2.5 or rg_x < 0.4):
            fal.append(f"el R/G de la nebulosa cambia ×{_r(rg_x, 2)} (máx ×2,5): el Hα domina el color")
        sube = 100.0 * (m["cielo_l"] / max(m0["cielo_l"], 1e-6) - 1)
        if es_pant and sube > float(tope_cielo) + 0.05:
            fal.append(f"el cielo sube un {_r(sube, 2)} % (máx {float(tope_cielo):g} %): recorta los negros de la capa")
        giro = (abs((m["tono_objeto"] - m0["tono_objeto"] + 180) % 360 - 180)
                if m.get("tono_objeto") is not None and m0.get("tono_objeto") is not None else None)
        x["metricas"] = {"nebulosa_halfa_ganada_pct": _r(gan_h, 1), "nebulosa_oiii_ganada_pct": _r(gan_o, 1),
                         "ruido_cielo_x": _r(ruido_x, 3), "dominante_cielo_pct": _r(m["dominante_cielo_pct"], 1),
                         "objeto_rg_x": _r(rg_x, 2) if rg_x is not None else None,
                         "sat_objeto": _r(m["sat_objeto"], 3), "cielo_rgb": m.get("cielo_rgb"),
                         "cielo_sube_pct": _r(sube, 2), "tono_objeto": _r(m.get("tono_objeto"), 1),
                         "croma_objeto": _r(m.get("croma_objeto"), 1), "giro_tono_objeto": _r(giro, 1)}
        x["no_cumple"] = fal
        if es_pant:
            x["pantalla"] = {"negro": _r(pant[_idx[x["metodo"].replace(" (con máscara)", "")]][0], 4),
                             "croma": pant[_idx[x["metodo"].replace(" (con máscara)", "")]][1]}
        at = PN.aviso_tono({"giro_tono_objeto": giro, "croma_objeto": m.get("croma_objeto"),
                            "tono_objeto_antes": m0.get("tono_objeto"), "tono_objeto": m.get("tono_objeto")})
        if at:
            x["aviso"] = at
    margen = _MARGEN_RG.get(_tipo_amplio(tipo), 1.6)
    # Aporta si sube la nebulosa (≥ 5 %) o si baja el ruido del cielo (≤ ×0,90): igualado al rojo, el Hα de banda estrecha
    # mejora sobre todo la señal/ruido (IC 434, 29 nov 2026: k 0,7 bajó el ruido ×0,70 con +1,3 % de nebulosa).
    def _valor(x):
        mm = x["metricas"]
        return mm["nebulosa_halfa_ganada_pct"] + mm["nebulosa_oiii_ganada_pct"] + 50.0 * (1.0 - mm["ruido_cielo_x"])

    ok = [x for x in r["candidatos"] if not x["no_cumple"]
          and (x["metricas"]["nebulosa_halfa_ganada_pct"] + x["metricas"]["nebulosa_oiii_ganada_pct"] >= 5
               or x["metricas"]["ruido_cielo_x"] <= 0.90)]
    suaves = [x for x in ok if (x["metricas"].get("objeto_rg_x") or 1.0) <= margen]
    for x in ok:
        if x not in suaves:
            x["aviso"] = f"el R/G del objeto cambia ×{x['metricas']['objeto_rg_x']} (margen ×{margen} para este tipo)"
    ok = suaves or ok
    # IC 434 (29 nov 2026): con verde ×0,5 el R/G del objeto bajó a ×0,96–0,98 y se recomendó una versión naranja parda.
    # En una nebulosa (emisión Hα), meter Hα no debe dejar el objeto MENOS rojo que el RGB: se prefieren las que no lo hacen.
    if O is None and _tipo_amplio(tipo) in (None, "emision"):
        rojas = [x for x in ok if (x["metricas"].get("objeto_rg_x") or 1.0) >= 1.0]
        for x in ok:
            if x not in rojas:
                x["aviso"] = (f"el R/G del objeto baja ×{x['metricas']['objeto_rg_x']}: el verde vuelve naranja la nebulosa "
                              "de Hα")
        ok = rojas or ok
    r["margen_rg_x"] = margen
    if ok:
        mejor = max(ok, key=_valor)
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: la nebulosa gana un {mm['nebulosa_halfa_ganada_pct']} % en el rojo"
                       + (f" y un {mm['nebulosa_oiii_ganada_pct']} % en el azul" if mm["nebulosa_oiii_ganada_pct"] else "")
                       + f", ruido del cielo ×{mm['ruido_cielo_x']}, R/G del objeto ×{mm['objeto_rg_x']}. Mírala en la "
                       "galería: la cantidad de Hα es estética.")
    else:
        r["recomendado"] = None
        r["motivo"] = ("Ninguna cumple o ninguna aporta (≥ 5 % de nebulosa o ruido del cielo ≤ ×0,90): ver no_cumple; sigue "
                       "con el RGB tal cual.")
    r["leyenda"] = ("Mezcla en NO lineal (esquema HaRGB de Bernhard): Hα y RGB estirados por separado y sin estrellas; " +
                    ("«con su brillo»: el Hα sólo se lleva al cielo del rojo y sube la nebulosa (vigila el R/G); «igualado al R "
                     "(p99)»: mismo cielo y p99 que el rojo, apenas sube la nebulosa y sobre todo baja el ruido; ") +
                    "se recomienda por nebulosa ganada + 50 × (1 − ruido). El máximo sólo actúa "
                    "fuera del cielo (> 1–3σ del Hα). Las estrellas RGB se recombinan al final. "
                    "La vista NO ha cambiado: aplicarCandidato(id).")
    if pantalla:
        r["pantalla"] = r_pant
        r["leyenda"] += " " + PN.LEYENDA
    aviso = _aviso_sin_usar([_fuente(ctx, d)] + [_fuente(ctx, v) for v in (ha, oiii, paleta) if v])
    if aviso:
        r["aviso_masters"] = aviso
    return H._galeria(r, p, "diferencia")


def combinarRGB(ctx, r, g, b, nombre="RGB"):
    """Paso 10 lineal (mono con rueda): tres vistas mono alineadas (rojo, verde, azul) -> vista RGB nueva, en lineal y
    sin escalar ningún canal (el color lo pone después calibrarColor)."""
    dr = H._doc(ctx, r)
    forma = H._p(dr.image).shape[1:]
    canales = [_capa(ctx, v, forma) for v in (r, g, b)]
    q = np.stack(canales).astype(np.float32)
    m = dict(H._meta(dr))
    m.pop("file_path", None)
    m["display_name"], m["mono"] = nombre, False
    nuevo = ctx.open_new_document(np.ascontiguousarray(np.moveaxis(q, 0, -1)), metadata=m, name=nombre)
    vista = H._nombre(H._base(nuevo)) if nuevo is not None else nombre
    fuentes = [_fuente(ctx, v) for v in (r, g, b)]
    _anotar_origen(vista, fuentes)
    res = {"vista": vista, "mediana_por_canal": [_r(float(np.median(c[::4, ::4])), 6) for c in canales],
           "nota": "RGB lineal sin calibrar. Siguiente: gradiente, neutralizarFondo y calibrarColor."}
    aviso = _aviso_sin_usar(fuentes)
    if aviso:
        res["aviso_masters"] = aviso
    return res


# --- NL2: paletas de banda estrecha (criterios de Siril) ---------------------------------------------------

def _igualar(o, ha, cielo_px=None):
    """Capa débil (OIII, SII) llevada al mismo cielo y al mismo recorrido cielo→p99 que Hα."""
    m = cielo_px if cielo_px is not None and cielo_px.any() else np.ones(o.shape, bool)
    mo, mh = float(np.median(o[m])), float(np.median(ha[m]))
    so = float(np.percentile(o[::4, ::4], 99)) - mo
    sh = float(np.percentile(ha[::4, ::4], 99)) - mh
    f = sh / max(so, 1e-6)
    # IC 1805 (28 nov 2026): OIII débil (×5) con el fondo más oscuro que el cielo del Hα en el polvo; el OIII realzado
    # salía a 0 en el 32 % de la imagen. Por debajo del cielo, tramo más suave (continuo y monótono): el p1 de la raya
    # no baja de la mitad del cielo del Hα; por encima, el factor entero (con un tope único el OIII quedaba sin realce).
    p1 = float(np.percentile(o[::4, ::4], 1))
    fb = min(f, 0.5 * mh / (mo - p1)) if p1 < mo else f
    d = o - mo
    return np.clip(mh + np.where(d >= 0, d * f, d * fb), 0, 1)


def _igualar_difusa(o, ha, cielo_px=None):
    """Natural (24 nov 2026, como componerPaleta de PixInsight): con la nebulosa llenando el campo (mediana del Hα ≥ cielo
    + 0,03) la raya se iguala al Hα por la señal difusa (mediana − cielo) y no por el p99, que lo marca el borde brillante
    del Hα y deja corto el OIII difuso (Paleta4 de IC 1396: final rojizo, medias 0,114/0,093/0,086 frente a
    0,110/0,140/0,145 del Natural de Rafael; con las rayas del 15 nov el OIII pasa de ×1,0 a ×1,64). Factor entre 0,5 y 2
    y sin llevar el p99 de la raya por encima de 0,95. Objeto pequeño: el p99, como _igualar.
    El cielo de cada raya se mide en SUS celdas más oscuras (p5 de las medianas de celdas de 32 px, en la imagen a 1/4):
    en IC 1396 las celdas oscuras del Hα son de las más brillantes en OIII (cielo 0,206 > mediana 0,200) y el factor salía
    negativo."""
    o4, h4 = o[::4, ::4], ha[::4, ::4]

    def _cielo(a):
        b = 32
        hh, ww = (a.shape[0] // b) * b, (a.shape[1] // b) * b
        if hh < b or ww < b:
            return float(np.percentile(a, 5))
        return float(np.percentile(np.median(a[:hh, :ww].reshape(hh // b, b, ww // b, b).swapaxes(1, 2).reshape(-1, b * b), axis=1), 5))

    mo, mh = _cielo(o4), _cielo(h4)
    sh = float(np.median(h4)) - mh
    if sh < 0.03:
        return _igualar(o, ha, cielo_px)
    # Hasta ×4 (Paleta6 de PixInsight, 24 nov 2026: con el tope en ×2 un OIII poco estirado dejó el final rojizo).
    f = min(4.0, max(0.5, sh / max(float(np.median(o4)) - mo, 1e-4)))
    p99 = float(np.percentile(o4, 99))
    if p99 > mo:
        f = min(f, (0.95 - mh) / (p99 - mo))
    return np.clip(mh + (o - mo) * f, 0, 1)


def _puerta_foraxx(x):
    """x^(1−x), la «puerta» de la Foraxx (PixInsight: x^~x; SASpro: _foraxx_gate con x en [1e-6, 1])."""
    x = np.clip(np.nan_to_num(np.asarray(x, np.float32)), 1e-6, 1.0)
    return np.power(x, 1.0 - x)


def foraxx(H_, O_, S_=None):
    """Foraxx dinámica, como en PixInsight (bandaestrecha.js) y en el Perfect Palette Picker de SASpro. Sin SII, la
    bicolor: R = H, G = ho·H + (1−ho)·O, B = O con ho = (H·O)^(1−H·O): donde hay mucho Hα y OIII el verde lo da el Hα
    (amarillo/dorado) y donde no, el OIII (turquesa). Con SII, la clásica: además R = o·S + (1−o)·H con o = O^(1−O).
    Capas estiradas 0–1 (alto, ancho); devuelve (R, G, B)."""
    ho = _puerta_foraxx(H_ * O_)
    G = ho * H_ + (1.0 - ho) * O_
    if S_ is None:
        R = H_
    else:
        o = _puerta_foraxx(O_)
        R = o * S_ + (1.0 - o) * H_
    return np.clip(R, 0, 1), np.clip(G, 0, 1), np.clip(O_, 0, 1)


def _tonos(p, m):
    """Separación de tonos: desviación circular del tono (grados), ponderada por saturación, en la máscara m."""
    R, G, B = p[0][m], p[1][m], p[2][m]
    h = np.arctan2(np.sqrt(3) * (G - B), 2 * R - G - B)
    w = (np.maximum(np.maximum(R, G), B) - np.minimum(np.minimum(R, G), B)) + 1e-9
    rb = abs(np.sum(w * np.exp(1j * h))) / np.sum(w)
    return float(np.degrees(np.sqrt(-2 * np.log(min(max(rb, 1e-9), 1.0)))))


def _nbn_sas(Ha, O, S, escenario, modo, **kw):
    """Narrowband Normalization de SASpro (port de las fórmulas de Bill Blanshan y Mike Cranfield, ruta V2 por
    defecto): mono 2-D en 0–1 → RGB (3, H, W). modo 0 = lineal (ganancia con rodilla suave, sin curva de medios),
    1 = estirada. None si esta versión de SASpro no la trae."""
    try:
        from setiastro.saspro.imageops.narrowband_normalization import NBNParams, normalize_narrowband
    except Exception:
        return None
    pr = NBNParams(scenario=escenario, mode=int(modo), lightness=0, blackpoint=0.25, hlrecover=1.0, hlreduct=1.0,
                   brightness=1.0, **kw)
    out = normalize_narrowband(np.asarray(Ha, np.float32), np.asarray(O, np.float32),
                               None if S is None else np.asarray(S, np.float32), pr)
    return np.clip(np.moveaxis(np.asarray(out, np.float32), -1, 0), 0, 1)


def _nbn_disponible():
    try:
        from setiastro.saspro.imageops.narrowband_normalization import normalize_narrowband  # noqa: F401
        return True
    except Exception:
        return False


def _normalizar_lineal(o, ha, cielo_px=None, obj_px=None, modo="p99"):
    """Normalización de banda estrecha EN LINEAL (la idea de NarrowbandNormalization de los esquemas de Bernhard):
    la raya débil se lleva al cielo del Hα y se escala para que su señal (p99 o mediana del objeto, menos el cielo) sea
    la del Hα. Es afín: la mezcla sigue lineal y se estira una sola vez después. Factor entre 0,5 y 8."""
    m = cielo_px if cielo_px is not None and cielo_px.any() else np.ones(o.shape, bool)
    mo, mh = float(np.median(o[m])), float(np.median(ha[m]))
    if modo == "difusa" and obj_px is not None and obj_px.any():
        so, sh = float(np.median(o[obj_px])) - mo, float(np.median(ha[obj_px])) - mh
    else:
        so = float(np.percentile(o[::4, ::4], 99)) - mo
        sh = float(np.percentile(ha[::4, ::4], 99)) - mh
    f = min(8.0, max(0.5, sh / max(so, 1e-7)))
    return np.clip(mh + (o - mo) * f, 0, 1).astype(np.float32), f


def _hsbo(Ha, S, Hb, O):
    """HSBO: la SBO con el Hα de luminancia (media de los tres canales = Hα; el color de la SBO se queda)."""
    d = Ha - (S + Hb + O) / 3.0
    return tuple(np.clip(c + d, 0, 1).astype(np.float32) for c in (S, Hb, O))


def paletasCandidatos(ctx, ha, oiii, sii=None, vista=None, paletas=None, dominante_max=5.0, verde_max=5.0, hb=None,
                      forzar=False, normalizar="p99"):
    """NL2: compone paletas de banda estrecha con capas YA ESTIRADAS (vistas mono alineadas: ha, oiii y opcionales sii
    y hb) y las compara. La paleta se pone en 'vista' (RGB del mismo tamaño) o, si no se da o es mono, en una vista RGB
    nueva «paleta». La vista no cambia hasta aplicarCandidato(id).
    Con capas LINEALES (29 nov 2026, esquema HOO v4.1E de Bernhard): las rayas se normalizan en lineal al Hα
    (normalizar: p99 o difusa) y la paleta sale lineal, para estirarla UNA vez con estirarCandidatos (GHS)."""
    _negar_paleta(forzar, ha, oiii, vista)
    dh = H._doc(ctx, ha)
    Ha = H._p(dh.image)
    Ha = Ha[0] if Ha.shape[0] == 1 else Ha.mean(axis=0)
    forma = Ha.shape
    O = _capa(ctx, oiii, forma)
    S = _capa(ctx, sii, forma) if sii else None
    lin_h, lin_o = M.lineal(Ha[None, ::8, ::8]), M.lineal(O[None, ::8, ::8])
    if lin_h != lin_o:
        raise RuntimeError("Hα y OIII deben estar las dos lineales (mezcla lineal y un estirado) o las dos estiradas: "
                           f"Hα {'lineal' if lin_h else 'estirada'}, OIII {'lineal' if lin_o else 'estirada'}.")
    if lin_h:
        return _paletas_lineales(ctx, dh, Ha, O, S, vista, paletas, dominante_max, normalizar, ha, oiii, sii)
    d = H._doc(ctx, vista) if vista else None
    if d is None or H._p(d.image).shape[0] != 3 or H._p(d.image).shape[1:] != forma:
        m = dict(H._meta(dh))
        m.pop("file_path", None)
        m.update(display_name="paleta", mono=False)
        base = np.ascontiguousarray(np.repeat(Ha[:, :, None], 3, axis=2))
        d = H._base(ctx.open_new_document(base, metadata=m, name="paleta"))
    p3 = np.stack([Ha, Ha, Ha])
    z = M.zonas_objeto_cielo(p3)
    cpx = z["cielo_px"]
    Oa = _igualar(O, Ha, cpx)
    t = np.clip((Oa - float(np.median(Oa[cpx])) if cpx.any() else Oa) * 4, 0, 1)
    todas = {
        "HOO": ("HOO", lambda: (Ha, O, O)),
        "HOO_suave": ("HOO suave (G = 0,6·Hα + 0,4·OIII)", lambda: (Ha, 0.6 * Ha + 0.4 * O, O)),
        "HOO_realzado": ("HOO con OIII realzado", lambda: (Ha, Oa, Oa)),
        "HOO_dinamica": ("HOO dinámica (G mezcla Hα y OIII según OIII)", lambda: (Ha, t * Oa + (1 - t) * Ha, Oa)),
        # 3 dic 2026 (vídeo de Seti Astro de NGC 7000: la que elige en el Perfect Palette Picker con Hα y OIII).
        "Foraxx_bicolor": ("Foraxx bicolor dinámica (R = Hα, G = ho·Hα + ~ho·OIII, B = OIII; ho = (H·O)^~(H·O))",
                           lambda: foraxx(Ha, Oa)),
    }
    if S is not None:
        Sa = _igualar(S, Ha, cpx)
        todas["SHO"] = ("SHO", lambda: (Sa, Ha, Oa))
        # 3 dic 2026: la Foraxx clásica dinámica, la de PixInsight (bandaestrecha.js) y la del Perfect Palette Picker de
        # SASpro (_foraxx_gate). Antes era fija: R = (S+H)/2, G = √(H·O).
        todas["Foraxx"] = ("Foraxx clásica (R = o·SII + ~o·Hα, G = ho·Hα + ~ho·OIII, B = OIII; o = O^~O, ho = (H·O)^~(H·O))",
                           lambda: foraxx(Ha, Oa, Sa))
        # 25 nov 2026: dos más de las habituales (Perfect Palette Picker de SASpro las lista): HSO y SHO suave (verde
        # menos dominante, el dorado sale solo sin SCNR fuerte).
        todas["HSO"] = ("HSO (R = Hα, G = SII, B = OIII)", lambda: (Ha, Sa, Oa))
        todas["SHO_suave"] = ("SHO suave (G = 0,7·Hα + 0,3·OIII)", lambda: (Sa, 0.7 * Ha + 0.3 * Oa, Oa))
    # Natural (IC 1396, 26 oct 2026, la mejor versión de Rafael): las cuatro rayas con su color aproximado. Hα y SII rojos,
    # OIII y Hβ turquesa (el Hβ da señal limpia donde el OIII es flojo). Sin Hβ, el OIII hace su papel; sin SII, el Hα.
    Oan = _igualar_difusa(O, Ha, cpx)
    San = _igualar_difusa(S, Ha, cpx) if S is not None else None
    Rn = (0.85 * Ha + 0.15 * San) if S is not None else Ha
    Hbn = _igualar_difusa(_capa(ctx, hb, forma), Ha, cpx) if hb else None
    if Hbn is not None:
        todas["Natural"] = ("Natural (R = 0,85·Hα + 0,15·SII; G = 0,6·OIII + 0,25·Hβ + 0,15·Hα; B = 0,7·OIII + 0,3·Hβ)",
                            lambda: (Rn, 0.6 * Oan + 0.25 * Hbn + 0.15 * Ha, 0.7 * Oan + 0.3 * Hbn))
    else:
        todas["Natural"] = ("Natural sin Hβ (R = 0,85·Hα + 0,15·SII; G = 0,85·OIII + 0,15·Hα; B = OIII)",
                            lambda: (Rn, 0.85 * Oan + 0.15 * Ha, Oan))
    # 30 dic 2026 (DBXtract de Raúl Hussein, galería NGC 281): con SII, Hβ y OIII, SBO (R = SII, G = Hβ, B = OIII) y HSBO,
    # la misma con el Hα de luminancia (él usa LRGBCombination; aquí, desplazando los tres canales hasta que su media es
    # el Hα, que guarda las diferencias de color de la SBO).
    if S is not None and Hbn is not None:
        todas["SBO"] = ("SBO (R = SII, G = Hβ, B = OIII)", lambda: (San, Hbn, Oan))
        todas["HSBO"] = ("HSBO (SBO con el Hα de luminancia)", lambda: _hsbo(Ha, San, Hbn, Oan))
    # 29 nov 2026: Narrowband Normalization de SASpro (Blanshan/Cranfield), modo estirado, si esta versión la trae.
    if _nbn_disponible():
        todas["NBN_HOO"] = ("Narrowband Normalization de SASpro HOO", lambda: tuple(_nbn_sas(Ha, O, None, "HOO", 1)))
        if S is not None:
            todas["NBN_SHO"] = ("Narrowband Normalization de SASpro SHO", lambda: tuple(_nbn_sas(Ha, O, S, "SHO", 1)))
    # Nombres flexibles (25 nov 2026: «SHO suave» con espacio se perdía en silencio): sin distinguir mayúsculas, con
    # espacio o guion como «_»; los que no existen se dicen en el resultado.
    claves = {k.lower(): k for k in todas}
    elegir, desconocidas = [], []
    for k in (paletas or list(todas)):
        kk = claves.get(str(k).strip().lower().replace(" ", "_").replace("-", "_"))
        if kk and kk not in elegir:
            elegir.append(kk)
        elif not kk:
            desconocidas.append(str(k))
    # Qwen pasa a menudo la lista entera de paletas que conoce: la Natural, con Hβ, entra siempre (IC 1396, 15 nov 2026:
    # el enum del manifiesto no la tenía y la lista de Qwen la dejaba fuera).
    if hb and "Natural" in todas and "Natural" not in elegir:
        elegir.append("Natural")
    cel = z["medidas"]["_celdas"]
    mo = z["obj_px"] if z["obj_px"].any() else np.ones(forma, bool)
    # 25 nov 2026: cada raya se estira por su cuenta y la paleta salía con el cielo teñido (Natural de IC 1396: 20 % en SAS,
    # 27 % en Siril); la puerta de «cielo teñido» la descartaba siempre aunque fondoCandidatos lo neutraliza después
    # (PixInsight no tiene esa puerta y elige la Natural). Cada candidato lleva el cielo de cada canal a la media de los
    # tres sin mover el blanco (cielo_c → media, 1 → 1).
    antes = {}

    def neutra(nombre, q):
        rgb = M.cielo_por_canal(q, cel)
        antes[nombre] = 100.0 * (max(rgb) - min(rgb)) / max(float(np.mean(rgb)), 1e-6)
        mc = float(np.mean(rgb))
        out = np.empty_like(q)
        for c in range(q.shape[0]):
            out[c] = mc + (q[c] - rgb[c]) * ((1.0 - mc) / max(1.0 - rgb[c], 1e-6))
        return np.clip(out, 0, 1).astype(np.float32)

    def medir(q):
        rgb = M.cielo_por_canal(q, cel)
        dom = 100.0 * (max(rgb) - min(rgb)) / max(float(np.mean(rgb)), 1e-6)
        Lo = float(M.lum(q)[mo].mean())
        verde = 100.0 * float(np.maximum(q[1] - np.maximum(q[0], q[2]), 0)[mo].mean()) / max(Lo, 1e-6)
        return {"dominante_cielo_pct": _r(dom, 1), "verde_residual_pct": _r(verde, 1),
                "sat_objeto": _r(float(M.saturacion(q)[mo].mean()), 3), "separacion_tonos_grados": _r(_tonos(q, mo), 1),
                **M.recortes(q)}

    lista = [(todas[k][0], f"paleta_{k}", {},
              (lambda q, fn=todas[k][1], nom=todas[k][0]: neutra(nom, np.clip(np.stack(fn()).astype(np.float32), 0, 1))))
             for k in elegir]
    r = H._comparar(ctx, d, "paleta", lista, medir)
    for x in r["candidatos"]:
        m, fal = x["metricas"], []
        if x["metodo"] in antes:
            m["dominante_cielo_antes_pct"] = _r(antes[x["metodo"]], 1)
        if m["dominante_cielo_pct"] >= dominante_max:
            fal.append(f"cielo teñido: dominante {m['dominante_cielo_pct']} % ≥ {dominante_max} %")
        if m["verde_residual_pct"] >= verde_max:
            fal.append(f"verde residual {m['verde_residual_pct']} % ≥ {verde_max} % (quitarVerde después)")
        x["no_cumple"] = fal
    # El verde residual se arregla con quitarVerde: una paleta que sólo falla por verde vale, con ese paso después
    # (IC 1396, 14 nov 2026: sin esto ganaba una HOO oliva de 7,7° frente a Foraxx con 47,8° y un 7 % de verde).
    def solo_verde(x):
        return x["no_cumple"] and all(f.startswith("verde residual") for f in x["no_cumple"])
    ok = [x for x in r["candidatos"] if not x["no_cumple"] or solo_verde(x)]
    # Con Hβ (las cuatro rayas), la Natural es la que usa toda la señal y la de la mejor versión de IC 1396 (Rafael, 14 nov
    # 2026): se recomienda si cumple (o sólo falla por verde). Por separación de tonos ganaba siempre la SHO.
    nat = [x for x in ok if x["metodo"].startswith("Natural (")]
    if nat:
        mejor = nat[0]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: usa las cuatro rayas (el Hβ refuerza el turquesa donde el OIII es flojo) con el "
                       "cielo neutro; es la recomendada cuando hay Hβ" + (" — después quitarVerde (forzar: true)"
                       if solo_verde(mejor) else "") + ". Las demás quedan en la galería: la elección es estética.")
    elif r["candidatos"]:
        mejor = max(ok or r["candidatos"], key=lambda x: x["metricas"]["separacion_tonos_grados"] or 0)
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: la que más separa los tonos ({mejor['metricas']['separacion_tonos_grados']}°) "
                       "con el cielo neutro" + ("" if ok else " (NINGUNA cumple: ver no_cumple)")
                       + (" — después quitarVerde (forzar: true) por el verde residual" if solo_verde(mejor) else "")
                       + ". Una paleta es una convención, no el color real: la elección es estética; mírala en la galería.")
    r["vista_paleta"] = H._nombre(d)
    if desconocidas:
        r["paletas_desconocidas"] = (f"No existen: {', '.join(desconocidas)}. Disponibles: "
                                     f"{', '.join(todas)}.")
    r["leyenda"] = ("separacion_tonos_grados: variedad de tonos en el objeto (más = más zonas distinguibles). "
                    "verde_residual_pct: verde por encima de rojo y azul en el objeto. dominante_cielo_pct: el cielo debe "
                    "quedar neutro (cada candidato ya lleva el cielo neutralizado por canal; dominante_cielo_antes_pct es "
                    "el tinte de las capas tal cual). La vista NO ha cambiado: aplicarCandidato(id).")
    aviso = _aviso_sin_usar([_fuente(ctx, ha), _fuente(ctx, oiii), _fuente(ctx, sii), _fuente(ctx, hb)])
    if aviso:
        r["aviso_masters"] = aviso + " (El RGB de banda ancha puede entrar después, para las estrellas.)"
    # 20 nov 2026: una pasada eligió paleta en una nebulosa de emisión con reflexión y perdió el azul real del RGB.
    r["regla_guia"] = ("Paleta sólo si el usuario la pide o si no hay RGB útil. Si hay RGB que aporta color real (nebulosa de "
                       "emisión con reflexión: polvo azul junto a estrellas brillantes, que sólo da el RGB), la guía pide "
                       "inyectar la banda estrecha en el RGB calibrado con combinarCandidatos, no paleta.")
    return H._galeria(r, H._p(d.image), original=False)


def _paletas_lineales(ctx, dh, Ha, O, S, vista, paletas, dominante_max, normalizar, ha, oiii, sii):
    """Paletas en LINEAL (esquema HOO v4.1E de Bernhard): normalización lineal de las rayas al Hα, mezcla, cielo
    neutro restando el cielo de cada canal hasta la media, y la paleta queda lineal para estirarla una vez."""
    forma = Ha.shape
    d = H._doc(ctx, vista) if vista else None
    if d is None or H._p(d.image).shape[0] != 3 or H._p(d.image).shape[1:] != forma:
        m = dict(H._meta(dh))
        m.pop("file_path", None)
        m.update(display_name="paleta_lineal", mono=False)
        base = np.ascontiguousarray(np.repeat(Ha[:, :, None], 3, axis=2))
        d = H._base(ctx.open_new_document(base, metadata=m, name="paleta_lineal"))
    z = M.zonas_objeto_cielo(np.stack([Ha, Ha, Ha]))
    cpx, opx = z["cielo_px"], z["obj_px"]
    modo = "difusa" if str(normalizar).lower().startswith("dif") else "p99"
    Oa, fo = _normalizar_lineal(O, Ha, cpx, opx, modo)
    factores = {"oiii": _r(fo, 2)}
    todas = {
        "HOO": ("HOO lineal (R = Hα, G = B = OIII normalizado)", lambda: (Ha, Oa, Oa)),
        "HOO_suave": ("HOO lineal suave (G = 0,6·Hα + 0,4·OIII)", lambda: (Ha, 0.6 * Ha + 0.4 * Oa, Oa)),
        "HOO_bernhard": ("HOO lineal de Bernhard (G = 0,3·Hα + 0,7·OIII)", lambda: (Ha, 0.3 * Ha + 0.7 * Oa, Oa)),
    }
    if S is not None:
        Sa, fs = _normalizar_lineal(S, Ha, cpx, opx, modo)
        factores["sii"] = _r(fs, 2)
        todas["SHO"] = ("SHO lineal", lambda: (Sa, Ha, Oa))
        todas["SHO_suave"] = ("SHO lineal suave (G = 0,7·Hα + 0,3·OIII)", lambda: (Sa, 0.7 * Ha + 0.3 * Oa, Oa))
    # 29 nov 2026: SASpro 2.x trae Narrowband Normalization (Blanshan/Cranfield; la que usa el esquema de Bernhard).
    # Modo lineal: ganancia con rodilla suave, sin curva de medios; puede dejar la paleta fuera de lineal (se avisa).
    nbn = _nbn_disponible()
    if nbn:
        todas["NBN_HOO"] = ("Narrowband Normalization de SASpro HOO (lineal)", lambda: tuple(_nbn_sas(Ha, O, None, "HOO", 0)))
        todas["NBN_HOO_oiii"] = ("Narrowband Normalization de SASpro HOO, OIII realzado (lineal, azul 0,6)",
                                 lambda: tuple(_nbn_sas(Ha, O, None, "HOO", 0, green_boost=0.6, blue_boost=0.6)))
        if S is not None:
            todas["NBN_SHO"] = ("Narrowband Normalization de SASpro SHO (lineal)", lambda: tuple(_nbn_sas(Ha, O, S, "SHO", 0)))
    claves = {k.lower(): k for k in todas}
    elegir, desconocidas = [], []
    for k in (paletas or list(todas)):
        kk = claves.get(str(k).strip().lower().replace(" ", "_").replace("-", "_"))
        if kk and kk not in elegir:
            elegir.append(kk)
        elif not kk:
            desconocidas.append(str(k))
    if not elegir:
        elegir = list(todas)
    cel = z["medidas"]["_celdas"]
    mo = opx if opx.any() else np.ones(forma, bool)

    def neutra(q):
        rgb = M.cielo_por_canal(q, cel)
        mc = float(np.mean(rgb))
        return np.clip(np.stack([q[c] - rgb[c] + mc for c in range(q.shape[0])]), 0, 1).astype(np.float32)

    def medir(q):
        rgb = M.cielo_por_canal(q, cel)
        dom = 100.0 * (max(rgb) - min(rgb)) / max(float(np.mean(rgb)), 1e-9)
        sr = [float(np.median(q[c][mo])) - rgb[c] for c in range(3)]
        return {"dominante_cielo_pct": _r(dom, 1),
                "senal_objeto_rgb": [_r(x, 6) for x in sr],
                "oiii_frente_ha": _r(sr[2] / max(sr[0], 1e-9), 2), **M.recortes(q)}

    lista = [(todas[k][0], f"paleta_{k}", {},
              (lambda q, fn=todas[k][1]: neutra(np.clip(np.stack(fn()).astype(np.float32), 0, 1)))) for k in elegir]
    r = H._comparar(ctx, d, "paleta", lista, medir)
    for x in r["candidatos"]:
        x["no_cumple"] = ([f"cielo teñido: dominante {x['metricas']['dominante_cielo_pct']} % >= {dominante_max} %"]
                          if x["metricas"]["dominante_cielo_pct"] >= dominante_max else [])
    ok = [x for x in r["candidatos"] if not x["no_cumple"]] or r["candidatos"]
    if ok:
        # Sin tonos que medir en lineal: se recomienda la de Bernhard (o la primera elegida); la elección es estética.
        mejor = next((x for x in ok if "Bernhard" in x["metodo"]), ok[0])
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: la del esquema. Es lineal: tras aplicarCandidato, estirar UNA vez la paleta "
                       "con estirarCandidatos (GHS) y seguir con ruido, contraste y saturación. La elección es estética.")
    for x in r["candidatos"]:
        try:
            q = np.load(H.TRABAJO / f"{x['id']}.npy", mmap_mode="r")
            q = H._p(q)
            x["sigue_lineal"] = bool(M.lineal(np.asarray(q[:, ::8, ::8])))
        except Exception:
            pass
        if x.get("sigue_lineal") is False:
            x.setdefault("aviso", "ya no es lineal (la normalización la ha subido): estirarCandidatos con forzar o un "
                                  "estirado suave; o elige otra")
    r.update(lineal=True, normalizacion=modo, factores_normalizacion=factores, vista_paleta=H._nombre(d),
             nbn_sas=nbn)
    if desconocidas:
        r["paletas_desconocidas"] = f"No existen en lineal: {', '.join(desconocidas)}. Disponibles: {', '.join(todas)}."
    r["leyenda"] = ("Mezcla lineal (esquema HOO de Bernhard): cada raya normalizada al Hα (factores_normalizacion), cielo "
                    "neutro por canal. oiii_frente_ha: señal del azul / señal del rojo en el objeto. La vista NO ha "
                    "cambiado: aplicarCandidato(id) y luego estirarCandidatos.")
    aviso = _aviso_sin_usar([_fuente(ctx, ha), _fuente(ctx, oiii), _fuente(ctx, sii)])
    if aviso:
        r["aviso_masters"] = aviso + " (El RGB de banda ancha entra después, para las estrellas.)"
    return H._galeria(r, H._p(d.image), original=False)


# --- L6: composición HDR con tomas cortas (alternativa propia de la ficha) ----------------------------------

# HDR Composition de SASpro 2.1.2 (1 dic 2026, leído en su código): compose_hdr(images, threshold=0.8, growth=1,
# smoothness=7.0, names, exposures, auto_order=True) -> (result HxW[xC], mask, steps), sin vistas ni ventana. Ordena
# por la exposición MEDIDA en los píxeles (la cabecera sólo desempata), la más larga es la base (su escala), cambia lo
# que en la larga pasa del umbral por la corta escalada con un ajuste lineal robusto por canal (larga ≈ a·corta + b)
# con una máscara que crece hacia fuera, y si el pico recuperado pasa de 1 divide todo por él (steps[0]['rescaled_by']).
# componerHDR hace las dos y las compara; elige el usuario.
SAS_HDR_UMBRAL = 0.8


def _suave_valido(x, valido, r):
    """Suavizado normalizado sólo con los píxeles válidos: suave(x·m)/suave(m). Junto a un núcleo recortado, el
    suavizado normal mete en el anillo píxeles pegados a la meseta de la larga y falsea la costura (Frank, 1 dic 2026)."""
    m = valido.astype(np.float32)
    return M.suave(x.astype(np.float32) * m, r) / np.maximum(M.suave(m, r), 1e-6)


def _razones_hdr(L, C):
    """Razón de flujo larga/corta en estrellas no saturadas comunes (luminancia y por canal) y la FWHM de la larga.
    Devuelve un dict: k, ks, dispersion, n, radio, fwhm (la de las dos), fwhm_larga."""
    fw = {}
    fb, fs, radio, fwhm = _flujos_estrellas_fwhm(L.mean(axis=0), C.mean(axis=0), max_n=800, fwhms=fw)
    if len(fb) < 20:                     # pocas estrellas aisladas: apertura fija de 4 px, como antes
        fb, fs = _flujos_estrellas(L.mean(axis=0), C.mean(axis=0), max_n=800)
        radio = fwhm = None
    if len(fb) < 20:
        raise RuntimeError(f"Sólo {len(fb)} estrellas no saturadas comunes: no puedo medir la razón larga/corta.")
    razones = fb / fs
    k = float(np.median(razones))
    dispersion = float(1.4826 * np.median(np.abs(razones - k)) / k)
    # Razón por canal: con mono y rueda, la larga y la corta de cada filtro pueden ser de noches distintas (otra
    # transparencia, otra altura). B33 60 s / 30 s: R 1,83, G 2,64, B 2,23 frente a 2,25 de la luminancia; con una sola
    # razón el borde de la máscara quedaba un ±17 % por canal (anillo de color) aunque la luminancia casaba al 0,4 %.
    ks = [k] * L.shape[0]
    if L.shape[0] > 1:
        for c in range(L.shape[0]):
            fbc, fsc = (_flujos_estrellas_fwhm(L[c], C[c], max_n=800, radio=radio)[:2] if radio
                        else _flujos_estrellas(L[c], C[c], max_n=800))
            if len(fbc) >= 20:
                ks[c] = float(np.median(fbc / fsc))
    return {"k": k, "ks": ks, "dispersion": dispersion, "n": int(len(fb)), "radio": radio, "fwhm": fwhm,
            "fwhm_larga": fw.get("base")}


# Rampa de la máscara según el ruido de la corta (Frank, 1 dic 2026). r = ruido del paso alto (imagen − mediana 5×5,
# MAD) en el cielo de la corta ESCALADA a la larga / el de la larga, peor canal. Si la corta escalada no es más ruidosa
# (r ≤ umbral_ruido) una rampa ancha (crecer ≈ 6 FWHM) esconde la costura sin meter ruido; si lo es, la rampa estrecha
# (crecer 3, bajada en suavizar px) mete la corta sólo donde hace falta. M31 120/60 s: r 0,93; B33 60/30 s:
# 1,75–2,05; IC 63 120/30 s: 3,3–3,5. Con r ~2 la ancha ya dobla el ruido junto a las estrellas (B33).
HDR_UMBRAL_RUIDO = 1.3


def _ruido_relativo_corta(L, C, ks, max_celdas=300):
    """r por canal: σ(paso alto de ks·C) / σ(paso alto de L) en las celdas de cielo de la corta. Devuelve (r_max, lista)."""
    from scipy.ndimage import median_filter
    ys, xs, S = M.cielo(C)["_celdas"]
    if len(ys) > max_celdas:
        sel = np.random.default_rng(0).choice(len(ys), max_celdas, replace=False)
        ys, xs = ys[sel], xs[sel]
    r = []
    for c in range(L.shape[0]):
        hl, hc = [], []
        for y, x in zip(ys, xs):
            bl = L[c, y * S:(y + 1) * S, x * S:(x + 1) * S].astype(np.float32)
            bc = C[c, y * S:(y + 1) * S, x * S:(x + 1) * S].astype(np.float32) * float(ks[c])
            hl.append((bl - median_filter(bl, 5))[3:-3, 3:-3].ravel())
            hc.append((bc - median_filter(bc, 5))[3:-3, 3:-3].ravel())
        sl, sc = _sigma_mad(np.concatenate(hl)), _sigma_mad(np.concatenate(hc))
        r.append(float(sc / sl) if sl > 0 else None)
    validos = [x for x in r if x is not None]
    return (max(validos) if validos else None), r


def _elegir_rampa(rampa, crecer, suavizar, umbral_ruido, r, fwhm):
    """Rampa de la máscara para las dos HDR. Devuelve un dict con modo, crecer_sas (growth de SASpro) y propia
    ({crecer, ancho}: máscara por distancia a lo saturado, la misma forma que la de SASpro; None = la de antes, dilatar
    y desenfocar) y el motivo."""
    sv = float(suavizar)
    F = float(fwhm) if fwhm else None
    Fu = F or 3.0
    nota_f = "" if F else " (FWHM de la larga sin medir: se toma 3 px)"
    modo = str(rampa if rampa is not None else "auto").strip().lower()
    if modo == "auto" and crecer is not None:
        return {"modo": "manual", "crecer_sas": int(crecer), "propia": None,
                "motivo": f"crecer={int(crecer)} dado a mano: máscara de antes (dilatar crecer y desenfocar suavizar)"}
    if modo == "auto":
        if r is None:
            modo, mot = "estrecha", "r sin medir: se usa la estrecha (la que no mete ruido)"
        elif r <= umbral_ruido:
            modo, mot = "ancha", (f"r = {_r(r, 2)} ≤ {umbral_ruido}: la corta escalada apenas es más ruidosa que la "
                                  "larga, la rampa ancha esconde la costura sin subir el ruido")
        else:
            modo, mot = "estrecha", (f"r = {_r(r, 2)} > {umbral_ruido}: la corta escalada es más ruidosa, la rampa "
                                     "estrecha la mete sólo junto al núcleo")
    else:
        mot = "pedida a mano"
    if modo == "ancha":
        cs = max(3, int(round(6 * Fu)))
        pro = {"crecer": cs, "ancho": max(1, int(round(sv)))}
    elif modo == "estrecha":
        cs = 3
        # la propia, como la de SASpro: crecer 3 (o 2 FWHM si es menos) y la bajada en suavizar px. Con todo dentro de
        # 2 FWHM (B33: 1 + 4 px) la costura en el borde subía al 18,9 % en R (12,1 % con 3 + 8)
        pro = {"crecer": min(3, max(1, int(round(2 * Fu)))), "ancho": max(1, int(round(sv)))}
    else:
        try:
            cs = max(0, int(round(float(modo))))
        except ValueError:
            raise ValueError("rampa: 'auto', 'ancha', 'estrecha' o un número de px (crecer de las dos).")
        modo, mot = "px", f"crecer = {cs} px pedido a mano"
        pro = {"crecer": cs, "ancho": max(1, int(round(sv)))}
    return {"modo": modo, "crecer_sas": cs, "propia": pro, "motivo": mot + nota_f}


def _mascara_rampa(sat, crecer, ancho):
    """w = 1 en lo saturado y hasta `crecer` px; luego bajada smoothstep en `ancho` px (como _feather de SASpro dev)."""
    from scipy.ndimage import distance_transform_edt, find_objects
    w = np.zeros(sat.shape, np.float32)
    caja = find_objects(sat.astype(np.int8))
    if not caja:
        return w
    m = int(crecer) + int(ancho) + 2
    y0, y1 = max(caja[0][0].start - m, 0), min(caja[0][0].stop + m, sat.shape[0])
    x0, x1 = max(caja[0][1].start - m, 0), min(caja[0][1].stop + m, sat.shape[1])
    d = distance_transform_edt(~sat[y0:y1, x0:x1]).astype(np.float32)
    t = np.clip((d - float(crecer)) / max(float(ancho), 1e-6), 0, 1)
    u = 1 - t
    w[y0:y1, x0:x1] = u * u * (3 - 2 * u)
    w[sat] = 1.0
    return w


def _hdr_propio(L, C, umbral, crecer, suavizar, razones=None, rampa=None):
    """La HDR propia con arrays (canales, alto, ancho). Devuelve (out, w, sat, info); si no hace falta HDR,
    (None, None, None, info) con 'aplicado': False y el aviso. rampa: la 'propia' de _elegir_rampa ({crecer, ancho},
    máscara por distancia) o None (dilatar crecer y desenfocar suavizar, la de antes)."""
    rz = razones or _razones_hdr(L, C)
    k, ks, dispersion, radio, fwhm = rz["k"], rz["ks"], rz["dispersion"], rz["radio"], rz["fwhm"]
    # Meseta de saturación de cada canal de la larga: píxeles pegados a su máximo (con normalización local no llega a 1:
    # guía, Paso 6). Umbral = 85 % de la meseta (la guía usó 0,80 con mesetas de 0,89–0,96). Sin meseta: no hace falta.
    mesetas = []
    for c in range(L.shape[0]):
        mx = float(L[c].max())
        # ≥ 20 px a menos del 2 % del máximo: en un drizzle ×2 los núcleos saturados no quedan planos del todo
        # (IC 63: con el 0,5 % no detectaba ninguna meseta)
        mesetas.append(mx if int((L[c] >= 0.98 * mx).sum()) >= 20 else None)
    sin_meseta = False
    if umbral is None:
        if not any(mesetas):
            # HDR siempre (Rafael, 17 dic 2026): sin meseta de saturación se compone igual, con el umbral en el 85 % del
            # máximo de cada canal: lo más brillante (núcleo, estrellas) sale de la corta, que no satura ni hincha.
            sin_meseta = True
            umbrales = [0.85 * float(L[c].max()) for c in range(L.shape[0])]
        else:
            umbrales = [0.85 * m if m else 1.01 for m in mesetas]
    else:
        umbrales = [float(umbral)] * L.shape[0]
    sat = np.zeros(L.shape[1:], bool)
    for c in range(L.shape[0]):
        sat |= L[c] >= umbrales[c]
    if not sat.any():
        return None, None, None, {"aplicado": False, "razon_larga_corta": _r(k, 3),
                                  "umbrales": [_r(u, 3) for u in umbrales],
                                  "aviso": "La larga no tiene píxeles saturados por encima del umbral: no hace falta HDR."}
    # Máscara que crece hacia fuera (como la de SASpro): se dilata crecer + el alcance del desenfoque (3 cajas de radio
    # suavizar) y luego se desenfoca, así dentro de lo saturado w = 1 y la rampa queda fuera. Antes se desenfocaba la
    # dilatación de crecer y en núcleos de estrella pequeños w no pasaba de ~0,5: se colaba la meseta de la larga (M31
    # 120/60 s: el núcleo se apartaba un 25,5 % de la corta). Con rampa (componerHDR, rampa auto): por distancia, la
    # misma forma que la de SASpro dev.
    if rampa:
        w = _mascara_rampa(sat, rampa["crecer"], rampa["ancho"])
    else:
        kr = max(1, int(round(int(suavizar))))
        rd = int(crecer if crecer is not None else 3) + 3 * kr
        w = (M._caja(sat.astype(np.float32), rd) > 0.1 / (2 * rd + 1) ** 2).astype(np.float32)
        w = np.clip(M.suave(w, 2 * int(suavizar)), 0, 1)
        w[sat] = 1.0
    # La larga se lleva a la escala de la corta con su fondo: (L − cielo_L)/k + cielo_C por canal. Sólo dividir por k
    # dejaba el pedestal de la larga (otra noche, otro cielo) y un escalón que crecía hacia fuera (M31: 9–17 %).
    cel = M.cielo(C)["_celdas"]
    bL, bC = M.cielo_por_canal(L, cel), M.cielo_por_canal(C, cel)
    Lk = np.stack([(L[c] - bL[c]) / ks[c] + bC[c] for c in range(L.shape[0])]).astype(np.float32)
    out = (1 - w)[None] * Lk + w[None] * C
    out = np.clip(out, 0, 1).astype(np.float32)
    # Escalón: en el borde exterior de la máscara (0,02 < w < 0,2) la larga aún es lineal y larga/k debe coincidir con
    # la corta; una diferencia ahí se ve como un anillo tras estirar. (Dentro de la transición la larga ya satura.)
    anillo = (w > 0.02) & (w < 0.2) & ~sat
    escalon = None
    if anillo.sum() > 50:
        # suavizado (radio ~6 px): las dos tomas pueden ser de noches con distinto seeing y, píxel a píxel junto al
        # núcleo, el perfil no coincide aunque el flujo sí (M31 120 s / 60 s: 18 % sin suavizar)
        # por canal y el peor: un escalón de color no se ve en la media de los canales
        # suavizado sólo con píxeles sin recortar en la larga (los recortados del núcleo bajaban la larga en el anillo)
        for c in range(L.shape[0]):
            a = _suave_valido(Lk[c], ~sat, 12)[anillo]
            b = _suave_valido(C[c], ~sat, 12)[anillo]
            e = float(np.median(a / np.maximum(b, 1e-6)) - 1)
            if escalon is None or abs(e) > abs(escalon):
                escalon = e
    info = {"aplicado": True, "razon_larga_corta": _r(k, 3), "dispersion_razon_pct": _r(100 * dispersion, 1),
            "razon_por_canal": [_r(x, 3) for x in ks] if L.shape[0] > 1 else None,
            "estrellas_medidas": rz["n"], "fwhm_px": _r(fwhm, 2) if fwhm else None,
            "apertura_px": _r(radio, 1) if radio else 4, "umbrales": [_r(u, 3) for u in umbrales],
            "mesetas": [_r(m, 3) if m else None for m in mesetas],
            **({"sin_meseta": "La larga no tiene mesetas de saturación: HDR igualmente (regla: siempre), umbral en el "
                              "85 % del máximo de cada canal."} if sin_meseta else {}),
            "sustituido_pct": _r(100.0 * float((w > 0.5).mean()), 3),
            "escalon_transicion_pct": _r(100 * escalon, 1) if escalon is not None else None,
            "mascara": ({"tipo": "distancia", "crecer_px": int(rampa["crecer"]), "rampa_px": int(rampa["ancho"])} if rampa
                        else {"tipo": "dilatar_y_desenfocar", "crecer_px": int(crecer if crecer is not None else 3),
                              "suavizar": suavizar}),
            "_razon": k, "_mapa_l": ([1.0 / x for x in ks], [bC[c] - bL[c] / ks[c] for c in range(L.shape[0])])}
    return out, w, sat, info


def _hdr_saspro(L, C, umbral, crecer, suavizar, nombres, exposiciones):
    """compose_hdr de SASpro (2.1.2) con arrays (canales, alto, ancho), sin vistas. Devuelve (out, mascara, info)."""
    try:
        from setiastro.saspro.hdr_composition import compose_hdr
    except ImportError as e:
        raise RuntimeError(f"Esta SASpro no tiene HDR Composition sin ventana (setiastro.saspro.hdr_composition, "
                           f"2.1.2 o posterior): {e}")
    imgs = [np.ascontiguousarray(np.moveaxis(x, 0, -1)) if x.shape[0] > 1 else np.ascontiguousarray(x[0])
            for x in (L, C)]
    kw = dict(threshold=float(umbral), growth=int(crecer), smoothness=float(suavizar), names=list(nombres))
    if all(exposiciones):
        kw["exposures"] = [float(e) for e in exposiciones]
    t0 = time.perf_counter()
    reintento = None
    try:
        res, mask, steps = compose_hdr(imgs, **kw)
    except ValueError as e:
        # 2.2.2: HDRCompositionError (subclase de ValueError) cuando no puede medir la escala; trae retry_threshold, el
        # umbral MÁS ALTO con el que sí podría (sólo mide píxeles por debajo del 90 % del umbral: bajarlo deja menos).
        # Se reintenta una vez con ése, nunca con uno más bajo; sin propuesta, el error sigue hacia arriba.
        if type(e).__name__ != "HDRCompositionError":
            raise
        nuevo = getattr(e, "retry_threshold", None)
        if nuevo is None:
            try:
                from setiastro.saspro.hdr_composition import suggest_threshold
                lh = imgs[0] if imgs[0].ndim == 3 else imgs[0][..., None]
                ch = imgs[1] if imgs[1].ndim == 3 else imgs[1][..., None]
                nuevo = suggest_threshold(lh, ch, float(umbral))
            except Exception:
                nuevo = None
        if nuevo is None or not float(nuevo) > float(umbral):
            raise RuntimeError(f"HDR Composition de SASpro no pudo medir la escala con umbral {float(umbral):.3f} y no "
                               f"propone otro más alto: {e}")
        reintento = {"umbral_pedido": _r(float(umbral), 3), "umbral_usado": _r(float(nuevo), 3),
                     "motivo": str(e)[:300]}
        kw["threshold"] = umbral = float(nuevo)
        res, mask, steps = compose_hdr(imgs, **kw)
    seg = time.perf_counter() - t0
    out = H._p(res)
    m = np.asarray(mask, dtype=np.float32)
    if m.ndim == 3:
        m = m.mean(axis=-1) if m.shape[-1] in (1, 3) else m.mean(axis=0)
    s0 = dict(steps[0]) if steps else {}
    orden = s0.get("order_names") or s0.get("order")
    rep = s0.get("replaced")
    info = {"segundos": _r(seg, 1), "umbral": _r(float(umbral), 3), "crecer": int(crecer), "suavizar": _r(float(suavizar), 2),
            "orden_larga_a_corta": [str(x) for x in orden] if orden is not None else None,
            "orden_medido": s0.get("order_measured", s0.get("measured")),
            "escalas_corta_a_larga": [_r(float(x), 4) for x in (s0.get("scales") or [])],
            "desplazamientos": [_r(float(x), 5) for x in (s0.get("offsets") or [])],
            "sustituido_pct": _r(float(rep), 3) if rep is not None else _r(100.0 * float((m > 0.5).mean()), 3),
            "reescalado_por": _r(float(s0["rescaled_by"]), 4) if s0.get("rescaled_by") else None}
    if s0.get("size_note"):
        info["recorte"] = str(s0["size_note"])
    if reintento:
        info["reintento"] = reintento
    if s0.get("params"):                              # 2.2.2: lo que usó de verdad
        info["parametros_sas"] = {k: (_r(float(v), 3) if isinstance(v, float) else v)
                                  for k, v in dict(s0["params"]).items()}
    if s0.get("clipped_px") is not None:
        info["pixeles_saturados"] = int(s0["clipped_px"])
    ap = s0.get("aperture")
    if ap:
        try:
            info["apertura_px"] = {"r": _r(float(ap[0]), 2), "anillo": [_r(float(x), 2) for x in ap[1]],
                                   "fwhm": _r(float(ap[2]), 2)}
        except Exception:
            pass
    if s0.get("clipped_below"):
        cb = s0["clipped_below"]
        info["nucleos_bajo_umbral"] = {"nucleos": cb.get("cores"), "mas_bajo": cb.get("lowest")}
    if s0.get("order_names") and len(orden) == 2 and str(orden[0]) != str(nombres[0]):
        info["aviso_orden"] = (f"ha medido como más larga «{orden[0]}» (no la que se pasó como larga): su base es la "
                               "corta. Revisa los masters")
    return out, m, info


def _anillo_comun(sat, L, C, dentro=2, fuera=8, lejos=(16, 64)):
    """Anillo de costura COMÚN a todos los métodos: de `dentro` a `fuera` px de la zona saturada, sin estrellas vecinas
    (manchas del paso alto de la corta > 5 σ, dilatadas 2 px, que no tocan lo saturado), con el cielo por canal de las
    dos tomas y el ruido de la corta; y otro lejano (`lejos`, informativo). Cada método medía en el borde de SU máscara
    (la propia, ~27 px fuera, casi sólo cielo; la de SASpro pegada al núcleo): las cifras no se podían comparar. Ojo:
    junto al núcleo pesan las alas de las estrellas, distintas entre noches (M31 120/60 s: la larga +50–90 % a 2–8 px,
    +30 % a 8–16, +5–12 % a 16–64, igual con cualquier escala), así que sirve para comparar métodos, no como umbral
    (1 dic 2026)."""
    from scipy import ndimage as ndi
    sf = sat.astype(np.float32)
    d_in = M._caja(sf, dentro) > 0.5 / (2 * dentro + 1) ** 2
    d_out = M._caja(sf, fuera) > 0.5 / (2 * fuera + 1) ** 2
    l_in = M._caja(sf, lejos[0]) > 0.5 / (2 * lejos[0] + 1) ** 2
    l_out = M._caja(sf, lejos[1]) > 0.5 / (2 * lejos[1] + 1) ** 2
    Cm = C.mean(axis=0)
    hp = Cm - M._caja(Cm, 5)
    s = 1.4826 * float(np.median(np.abs(hp[::4, ::4] - np.median(hp[::4, ::4]))))
    est = M._caja((hp > 5 * max(s, 1e-12)).astype(np.float32), 2) > 0.5 / 25
    lab, _ = ndi.label(est)
    toca = np.unique(lab[d_in & (lab > 0)])
    vecinas = est & ~np.isin(lab, toca)
    cel = M.cielo(C)["_celdas"]
    return {"anillo": d_out & ~d_in & ~vecinas, "lejano": l_out & ~l_in & ~vecinas, "vecinas": vecinas,
            "cielo_l": M.cielo_por_canal(L, cel),
            "cielo_c": M.cielo_por_canal(C, cel), "ruido_c": float(M.cielo(C)["ruido"])}


def _costura_anillo(an, L, C, sat, aL, aC, comun, r=4):
    """Costura por canal en el anillo `an`: larga y corta con el cielo restado, a la escala del resultado (aL, aC por
    canal), suavizadas sólo con píxeles sin recortar, donde la corta pasa de 30 × su ruido (con 3 × pesaban los píxeles
    débiles, donde un error del cielo de cada noche cambia mucho el cociente: M31 a 16–64 px, +25/+29/+56 % con 3 ×,
    +3/+1/+2 % con 30 ×). (por_canal, dispersión) o None."""
    if an.sum() <= 50:
        return None
    por_canal, disp = [], []
    for c in range(L.shape[0]):
        Ls = _suave_valido(L[c] - comun["cielo_l"][c], ~sat, r)[an] * float(aL[c])
        Cs = _suave_valido(C[c] - comun["cielo_c"][c], ~sat, r)[an] * float(aC[c])
        ok = Cs > 30 * comun["ruido_c"] * float(aC[c])
        if ok.sum() < 20:
            return None
        q = Ls[ok] / Cs[ok] - 1
        med = float(np.median(q))
        por_canal.append(med)
        disp.append(1.4826 * float(np.median(np.abs(q - med))))
    return por_canal, disp


ANILLOS_RUIDO = ((0, 2), (2, 4), (4, 8), (8, 16), (16, 32), (32, 64))


def _sigma_mad(x):
    return 1.4826 * float(np.median(np.abs(x - np.median(x))))


def _ruido_anillos(R, L, C, sat, aL, bL, comun, anillos=ANILLOS_RUIDO, area=(6, 600), max_estrellas=1500, min_px=8,
                   semilla=0):
    """Ruido junto a la costura (Frank, 1 dic 2026: costura y ruido se compensan; una rampa ancha baja la costura pero
    mete la corta escalada, varias veces más ruidosa, y deja un disco granuloso alrededor de cada estrella brillante).
    Alrededor de cada núcleo saturado MEDIANO (componente de `sat` con área entre area[0] y area[1] px; los grandes y
    sus 64 px se dejan fuera porque sus alas y su estructura llenan el paso alto), en anillos por distancia al borde del
    núcleo (`anillos`, px), ruido robusto del paso alto (imagen − mediana 5×5, σ por MAD) del resultado R dividido por
    el de la larga llevada a la escala de R (aL·L + bL por canal), en los MISMOS píxeles: los más cercanos a ese núcleo
    que a otro, sin los que pasan de 30 σ en la corta con su cielo restado (alas brillantes: la señal infla el paso
    alto), sin recortados (núcleo, R ≥ 0,9999, corta ≥ 0,98) y sin estrellas vecinas (comun["vecinas"]). Razón 1 = el
    ruido de la larga; en lo sustituido por la corta, ~ el ruido de la corta escalada frente al de la larga. Por anillo
    y canal, la mediana de las razones de cada estrella (mínimo `min_px` píxeles). None si no hay núcleos medianos.
    Ojo: a 0–4 px casi todo pasa de 30 σ en la corta (queda vacío o con pocos píxeles en la pendiente del ala, donde la
    señal, igual en las dos, tira de la razón hacia 1: sintético con corta 4×, 1,2–1,4 a 2–4 px y 3,9–4,2 a 4–16 px)."""
    from scipy import ndimage as ndi
    lab, n = ndi.label(sat)
    if n == 0:
        return None
    areas = np.bincount(lab.ravel(), minlength=n + 1)
    ids = np.nonzero((areas >= area[0]) & (areas <= area[1]))[0]
    ids = ids[ids > 0]
    if len(ids) == 0:
        return None
    if len(ids) > max_estrellas:
        ids = np.sort(np.random.default_rng(semilla).choice(ids, max_estrellas, replace=False))
    fuera = int(max(b for _, b in anillos))
    grandes = areas > area[1]
    grandes[0] = False
    excl = np.zeros(sat.shape, bool)
    if grandes.any():
        g = grandes[lab].astype(np.float32)
        excl |= M._caja(g, fuera) > 0.5 / (2 * fuera + 1) ** 2
    excl |= (R >= 0.9999).any(axis=0) | (C >= 0.98).any(axis=0)
    for c in range(C.shape[0]):
        excl |= (C[c] - float(comun["cielo_c"][c])) > 30 * float(comun["ruido_c"])
    if comun.get("vecinas") is not None:
        excl |= comun["vecinas"]
    objs = ndi.find_objects(lab)
    nc, (H_, W_) = R.shape[0], R.shape[1:]
    m = fuera + 3
    razones = [[[] for _ in anillos] for _ in range(nc)]
    for k in ids:
        sl = objs[k - 1]
        y0, y1 = max(sl[0].start - m, 0), min(sl[0].stop + m, H_)
        x0, x1 = max(sl[1].start - m, 0), min(sl[1].stop + m, W_)
        lb = lab[y0:y1, x0:x1]
        propio = lb == k
        d = ndi.distance_transform_edt(~propio)
        d_todos = ndi.distance_transform_edt(lb == 0)
        ok = (d > 0) & (d <= fuera) & (d <= d_todos + 0.5) & ~excl[y0:y1, x0:x1]
        if ok.sum() < min_px:
            continue
        bandas = [ok & (d > a) & (d <= b) for a, b in anillos]
        for c in range(nc):
            r_ = R[c, y0:y1, x0:x1]
            l_ = L[c, y0:y1, x0:x1]
            hr = r_ - ndi.median_filter(r_, size=5)
            hl = float(aL[c]) * (l_ - ndi.median_filter(l_, size=5))
            for i, b in enumerate(bandas):
                if b.sum() < min_px:
                    continue
                sL = _sigma_mad(hl[b])
                if sL > 0:
                    razones[c][i].append(_sigma_mad(hr[b]) / sL)
    por_canal = [[_r(float(np.median(x)), 3) if len(x) else None for x in rc] for rc in razones]
    estrellas = [len(x) for x in razones[0]]
    i4 = [i for i, (a, b) in enumerate(anillos) if a >= 4 and b <= 32]
    medias = []
    for rc in por_canal:
        v = [rc[i] for i in i4 if rc[i] is not None]
        medias.append(_r(float(np.mean(v)), 3) if v else None)
    validas = [x for x in medias if x is not None]
    return {"anillos_px": [f"{a}-{b}" for a, b in anillos], "razon_por_canal": por_canal, "estrellas_por_anillo": estrellas,
            "nucleos_medianos": int(len(ids)), "media_4_32_por_canal": medias,
            "media_4_32": _r(max(validas), 3) if validas else None}


def _medir_hdr(R, L, C, w, sat, mapa_l, mapa_c, valido=None, comun=None):
    """Medidas comunes de una HDR R (canales, alto, ancho) con su máscara de sustitución w (0 larga – 1 corta), la zona
    saturada de la larga y cómo lleva cada método la larga y la corta a su escala (por canal: a·x + b). Ruido en la
    escala de la CORTA (cada método deja la suya). valido: píxeles sin recortar en la larga con el umbral del método
    (por defecto ~sat); la costura se suaviza sólo con ellos. comun (_anillo_comun): costura_pct en el anillo común,
    con el cielo restado en las dos tomas; la del borde de la máscara de cada método queda en costura_mascara_*."""
    if valido is None:
        valido = ~sat
    aL, bL = (np.asarray(v, np.float32)[:, None, None] for v in mapa_l)
    aC, bC = (np.asarray(v, np.float32)[:, None, None] for v in mapa_c)
    Rl = R.mean(axis=0)
    Lm, Cm = (aL * L + bL).mean(axis=0), (aC * C + bC).mean(axis=0)
    c = M.cielo(R)
    mx = float(R.max())
    a_corta = float(aC.mean())
    m = {"maximo": _r(mx, 4), "px_sobre_1_pct": _r(100.0 * float((R > 1.0).mean()), 4),
         "px_recortados_pct": _r(100.0 * float((R >= 0.9999).mean()), 4), "cielo": c["cielo"],
         "escala_vs_corta": _r(a_corta, 4), "ruido_cielo_escala_corta": _r(c["ruido"] / max(a_corta, 1e-9), 7),
         "rango_dinamico": _r((mx - c["cielo"]) / max(c["ruido"], 1e-9), 0)}
    if sat.sum() >= 20:
        nl, cl, ll = Rl[sat], Cm[sat], Lm[sat]
        m["nucleo_px"] = int(sat.sum())
        # lo saturado de la larga sólo tiene datos buenos en la corta: cuánto se aparta el resultado de ella
        m["nucleo_desvio_corta_pct"] = _r(100.0 * float(np.median(np.abs(nl - cl) / np.maximum(cl, 1e-6))), 2)
        # meseta que queda: donde la larga recortada y la corta ya no coinciden (> 5 %), píxeles más cerca de la larga
        dif = np.abs(ll - cl) > 0.05 * np.maximum(cl, 1e-6)
        if dif.sum() >= 10:
            m["nucleo_meseta_pct"] = _r(100.0 * float((np.abs(nl - ll) < np.abs(nl - cl))[dif].mean()), 2)
    anillo = (w > 0.02) & (w < 0.5) & ~sat
    if anillo.sum() > 50:
        # por canal: un escalón de color (razón larga/corta distinta por filtro) no se ve en la media de los canales
        # (B33 mono 60/30 s: luminancia 0,4 %, canales ±17 %). costura_pct es la del peor canal.
        Lc, Cc = aL * L + bL, aC * C + bC
        por_canal, disp = [], []
        for c in range(L.shape[0]):
            q = (_suave_valido(Lc[c], valido, 12)[anillo] /
                 np.maximum(_suave_valido(Cc[c], valido, 12)[anillo], 1e-6) - 1)
            med = float(np.median(q))
            por_canal.append(med)
            # un escalón que cambia de signo alrededor de los núcleos no se ve en la mediana
            disp.append(1.4826 * float(np.median(np.abs(q - med))))
        i = int(np.argmax(np.abs(por_canal)))
        m["costura_mascara_pct"] = _r(100.0 * por_canal[i], 2)
        m["costura_mascara_dispersion_pct"] = _r(100.0 * max(disp), 2)
        if L.shape[0] > 1:
            m["costura_mascara_por_canal_pct"] = [_r(100.0 * x, 2) for x in por_canal]
    if comun is None:
        for k in ("pct", "dispersion_pct", "por_canal_pct"):
            if f"costura_mascara_{k}" in m:
                m[f"costura_{k}"] = m[f"costura_mascara_{k}"]
        return m
    # costura comparable: el mismo anillo para todos, cielo restado en las dos tomas (el pedestal no cuenta), suavizado
    # sólo con píxeles sin recortar y sólo donde la corta tiene señal (> 3 × su ruido)
    a_l, a_c = aL[:, 0, 0], aC[:, 0, 0]
    for clave, an, r in (("costura", comun["anillo"], 4), ("costura_lejana", comun.get("lejano"), 12)):
        x = _costura_anillo(an, L, C, sat, a_l, a_c, comun, r) if an is not None else None
        if x is None:
            continue
        por_canal, disp = x
        i = int(np.argmax(np.abs(por_canal)))
        m[f"{clave}_pct"] = _r(100.0 * por_canal[i], 2)
        m[f"{clave}_dispersion_pct"] = _r(100.0 * max(disp), 2)
        m[f"{clave}_px"] = int(an.sum())
        if L.shape[0] > 1:
            m[f"{clave}_por_canal_pct"] = [_r(100.0 * x, 2) for x in por_canal]
    ra = _ruido_anillos(R, L, C, sat, a_l, bL[:, 0, 0], comun)
    if ra is not None:
        m["ruido_anillos"] = ra
    return m


def _abrir_hdr(ctx, dl, out, nombre):
    m = dict(H._meta(dl))
    m.pop("file_path", None)
    m.update(display_name=nombre, mono=out.shape[0] == 1)
    img = out[0] if out.shape[0] == 1 else np.moveaxis(out, 0, -1)
    nuevo = ctx.open_new_document(np.ascontiguousarray(img), metadata=m, name=nombre)
    return H._nombre(H._base(nuevo)) if nuevo is not None else nombre


def _recomendar_hdr(pr, sa):
    """Reglas. Fallo grave de una HDR: > 0,01 % de píxeles sobre 1, desvío del núcleo frente a la corta > 10 % (no
    recupera los núcleos, que es el objetivo), costura > 5 % en el borde de SU máscara (donde se mezclan las tomas: anillo
    visible) u orden larga/corta al revés (SASpro). Si sólo una falla, gana la otra; si fallan las dos, gana la de menos
    costura (borde de su máscara y luego anillo común) sin más ruido 4–32 px (_hdr_ambas_fallan). Si no, SASpro pierde con 1 punto
    más de costura en el anillo COMÚN (el mismo para las dos, cielo restado), 2 más de meseta o 2 más de desvío, y gana
    si mejora en algo de eso sin perder en nada; si no, equivalentes y queda la propia. El anillo común no sirve de
    umbral: junto al núcleo pesan las alas de las estrellas, distintas entre noches (M31: +40 % con cualquier escala)."""
    if not pr.get("aplicado", True) or "vista" not in pr:
        if "vista" not in sa:
            return "ninguna", ("la propia dice que no hace falta HDR (" + pr.get("aviso", "") + ")" +
                               (f"; SASpro: {sa['error']}" if "error" in sa else ""))
        if (sa.get("sustituido_pct") or 0) > 0.001:
            return "saspro", (f"la propia no ve mesetas de saturación, pero SASpro con umbral {sa.get('umbral')} cambia "
                              f"el {sa.get('sustituido_pct')} %: mira los núcleos a 1:1 antes de usarla")
        return "ninguna", "ninguna de las dos encuentra zonas saturadas: no hace falta HDR"
    if "error" in sa:
        return "propia", "HDR Composition de SASpro no se ha podido usar: " + sa["error"]
    mp, ms = pr["medidas"], sa["medidas"]

    def graves(m, x):
        g = []
        if (m.get("px_sobre_1_pct") or 0) > 0.01:
            g.append(f"{m['px_sobre_1_pct']} % de píxeles por encima de 1 (máx. {m['maximo']})")
        if (m.get("nucleo_desvio_corta_pct") or 0) > 10:
            g.append(f"el núcleo saturado se aparta un {m['nucleo_desvio_corta_pct']} % de la corta (> 10 %: no lo "
                     "recupera)")
        cm = m.get("costura_mascara_pct", m.get("costura_pct"))
        if abs(cm or 0) > 5:
            g.append(f"costura del {cm} % en el borde de su máscara (> 5 %)")
        if x.get("aviso_orden"):
            g.append(x["aviso_orden"])
        return g

    gp, gs = graves(mp, pr), graves(ms, sa)
    cp, cs = abs(mp.get("costura_pct") or 0), abs(ms.get("costura_pct") or 0)
    mtp, mts = mp.get("nucleo_meseta_pct") or 0, ms.get("nucleo_meseta_pct") or 0
    dp, ds = mp.get("nucleo_desvio_corta_pct") or 0, ms.get("nucleo_desvio_corta_pct") or 0
    contra, a_favor = [], []
    if cs > cp + 1.0:
        contra.append(f"tiene más costura en el anillo común ({ms.get('costura_pct')} % frente a "
                      f"{mp.get('costura_pct')} %, > 1 punto)")
    if mts > mtp + 2.0:
        contra.append(f"deja más meseta de la larga en el núcleo ({mts} % frente a {mtp} %)")
    if ds > dp + 2.0:
        contra.append(f"se aparta más de la corta en el núcleo ({ds} % frente a {dp} %)")
    if cs < cp - 1.0:
        a_favor.append(f"menos costura en el anillo común ({ms.get('costura_pct')} % frente a "
                       f"{mp.get('costura_pct')} %)")
    if mts < mtp - 2.0:
        a_favor.append(f"menos meseta de la larga en el núcleo ({mts} % frente a {mtp} %)")
    if ds < dp - 2.0:
        a_favor.append(f"sigue mejor a la corta en el núcleo ({ds} % de desvío frente a {dp} %)")
    if gs and not gp:
        rec, por = "propia", "SASpro: " + "; ".join(gs)
    elif gp and not gs:
        rec, por = "saspro", ("la propia: " + "; ".join(gp) + ". SASpro, sin fallos graves" +
                              (", aunque " + "; ".join(contra) if contra else ""))
    elif gp and gs:
        rec, por = _hdr_ambas_fallan(mp, ms, gp, gs)
    elif contra:
        rec, por = "propia", "SASpro " + "; ".join(contra)
    elif a_favor:
        rec, por = "saspro", "SASpro: " + "; ".join(a_favor)
    else:
        rec, por = "propia", (f"equivalentes (costura en el anillo común {mp.get('costura_pct')} % la propia y {ms.get('costura_pct')} % "
                              f"SASpro; desvío del núcleo {dp} y {ds} %; meseta {mtp} y {mts} %): queda la propia, "
                              "en la escala de la corta como el resto de la guía")
    d = sa.get("escala_vs_razon_estrellas_pct")
    if d is not None and abs(d) > 10:
        por += (f". Ojo: la escala de SASpro difiere un {d} % de la razón medida en estrellas (seeing o pedestal "
                "distintos entre noches)")
    return rec, por


HDR_EMPATE_MASCARA = 0.5     # puntos de costura en el borde de la máscara por debajo de los que se mira el anillo común
HDR_EMPATE_ANILLO = 1.0      # puntos de costura en el anillo común por debajo de los que es empate
HDR_RUIDO_PEOR = 0.05        # media_4_32 (ruido / el de la larga) que hace «peor» a una HDR


def _hdr_ambas_fallan(mp, ms, gp, gs):
    """Las dos HDR tienen fallos graves. Antes quedaba la propia sin más; en IC 63 (2 dic 2026, SASpro 2.1.3) SASpro
    tenía menos costura en todo (borde 5,11 frente a 6,47 %, anillo común 26,4 frente a 29,1) con el mismo ruido.
    Ahora: si sólo una tiene fallos que no son de costura (píxeles > 1, núcleo sin recuperar, orden), gana la otra; si
    no, gana la de menos costura en el borde de su máscara (> HDR_EMPATE_MASCARA puntos) y, si empatan, en el anillo
    común (> HDR_EMPATE_ANILLO), siempre que su ruido 4–32 px no sea peor (> HDR_RUIDO_PEOR); con empate, la propia
    (escala de la corta, como el resto de la guía). Devuelve (rec, motivo)."""
    nombre = {"propia": "la propia", "saspro": "SASpro"}
    otros_p = [g for g in gp if "borde de su máscara" not in g]
    otros_s = [g for g in gs if "borde de su máscara" not in g]
    base = "las dos fallan (propia: " + "; ".join(gp) + "; SASpro: " + "; ".join(gs) + ")"
    consejo = "; revisa umbral/crecer/suavizar o la toma corta"
    if otros_s and not otros_p:
        return "propia", base + ": queda la propia, la de SASpro tiene además " + "; ".join(otros_s) + consejo
    if otros_p and not otros_s:
        return "saspro", base + ": queda SASpro, la propia tiene además " + "; ".join(otros_p) + consejo

    def ruido(m):
        v = (m.get("ruido_anillos") or {}).get("media_4_32")
        return float(v) if v is not None else None

    cm = {"propia": abs(mp.get("costura_mascara_pct", mp.get("costura_pct")) or 0),
          "saspro": abs(ms.get("costura_mascara_pct", ms.get("costura_pct")) or 0)}
    ca = {"propia": abs(mp.get("costura_pct") or 0), "saspro": abs(ms.get("costura_pct") or 0)}
    rd = {"propia": ruido(mp), "saspro": ruido(ms)}
    gana, por = None, ""
    if abs(cm["propia"] - cm["saspro"]) > HDR_EMPATE_MASCARA:
        gana = min(cm, key=cm.get)
        por = f"menos costura en el borde de su máscara ({cm[gana]:g} % frente a {max(cm.values()):g} %)"
        otra = "saspro" if gana == "propia" else "propia"
        if ca[gana] < ca[otra]:
            por += f" y en el anillo común ({ca[gana]:g} % frente a {ca[otra]:g} %)"
    elif abs(ca["propia"] - ca["saspro"]) > HDR_EMPATE_ANILLO:
        gana = min(ca, key=ca.get)
        por = (f"costura parecida en el borde de la máscara ({cm['propia']:g} y {cm['saspro']:g} %) y menos en el "
               f"anillo común ({ca[gana]:g} % frente a {max(ca.values()):g} %)")
    if gana is None:
        return "propia", (base + f": empatan en costura (borde {cm['propia']:g} y {cm['saspro']:g} %, anillo común "
                          f"{ca['propia']:g} y {ca['saspro']:g} %): queda la propia, en la escala de la corta" + consejo)
    otra = "saspro" if gana == "propia" else "propia"
    if rd[gana] is not None and rd[otra] is not None and rd[gana] > rd[otra] + HDR_RUIDO_PEOR:
        return otra, (base + f": {nombre[gana]} tiene {por}, pero más ruido junto a los núcleos (4–32 px: "
                      f"{rd[gana]:g} frente a {rd[otra]:g}); queda {nombre[otra]}" + consejo)
    txt_ruido = (f", con el ruido 4–32 px no peor ({rd[gana]:g} frente a {rd[otra]:g})"
                 if rd[gana] is not None and rd[otra] is not None else "")
    return gana, base + f": gana {nombre[gana]} por {por}{txt_ruido}" + consejo


def componerHDR(ctx, larga, corta, umbral=None, crecer=None, suavizar=8, nombre="HDR", metodo="comparar", rampa="auto",
                umbral_ruido=HDR_UMBRAL_RUIDO):
    """L6: combina en lineal un master largo y uno corto (vistas alineadas, mismo tamaño).
    metodo 'propia': mide la razón de flujo larga/corta en estrellas no saturadas, sustituye en la larga lo que satura
    (cualquier canal ≥ umbral; por defecto el 85 % de la meseta medida de cada canal) por la corta escalada, con una
    máscara dilatada y suavizada, y crea una vista nueva en la escala de la corta (HDR ≈ larga / razón: lineal y sin
    pasar de 1). Comprueba el escalón en la transición.
    metodo 'saspro': HDR Composition de SASpro 2.1.2 (ajuste lineal robusto por canal, base y escala de la larga;
    umbral 0,8 si no se da), vista <nombre>_sas.
    metodo 'comparar' (por defecto): las dos, con sus medidas lado a lado y una recomendación; si la de SASpro falla,
    queda la propia y se dice por qué.
    rampa (las dos): 'auto' (por defecto) mide r = ruido del cielo de la corta escalada / el de la larga (paso alto, peor
    canal) y la FWHM de la larga; r ≤ umbral_ruido (1,3): 'ancha' (crecer ≈ 6 FWHM, bajada en suavizar px); si no,
    'estrecha' (crecer 3, o 2 FWHM si es menos, y bajada en suavizar px). También 'ancha', 'estrecha' o un número de px.
    Con crecer dado y rampa 'auto', la máscara de antes con ese crecer."""
    metodo = str(metodo or "comparar").lower().replace("-", "").replace(" ", "")
    metodo = {"propio": "propia", "sas": "saspro"}.get(metodo, metodo)
    if metodo not in ("propia", "saspro", "comparar"):
        raise ValueError("metodo: 'propia', 'saspro' o 'comparar'.")
    dl, dc = H._doc(ctx, larga), H._doc(ctx, corta)
    L, C = H._p(dl.image), H._p(dc.image)
    if L.shape != C.shape:
        raise RuntimeError(f"La larga mide {L.shape[2]}×{L.shape[1]} y la corta {C.shape[2]}×{C.shape[1]}: alinéalas antes "
                           "(alinearMasters).")
    if not M.lineal(L[:, ::8, ::8]) or not M.lineal(C[:, ::8, ::8]):
        raise RuntimeError("La HDR se compone en lineal: las dos vistas deben estar sin estirar.")
    try:
        exp_l = float(H._cabecera(dl).get("EXPTIME") or H._cabecera(dl).get("EXPOSURE") or 0) or None
        exp_c = float(H._cabecera(dc).get("EXPTIME") or H._cabecera(dc).get("EXPOSURE") or 0) or None
    except (TypeError, ValueError):
        exp_l = exp_c = None
    nota = ("Revisa con previa un recorte de la estrella o núcleo más brillante (sin escalón ni anillo de color). Las "
            "estrellas, mejor de esta HDR.")
    res, info, k = {}, {}, None
    out = w = sat = sat_p = mapa_l = comun = None
    try:
        rz = _razones_hdr(L, C)
    except RuntimeError:
        if metodo != "saspro":
            raise
        rz = None
    try:
        r_max, r_can = _ruido_relativo_corta(L, C, rz["ks"]) if rz else (None, None)
    except Exception:
        r_max, r_can = None, None
    ram = _elegir_rampa(rampa, crecer, suavizar, float(umbral_ruido), r_max, rz["fwhm_larga"] if rz else None)
    inf_rampa = {"modo": ram["modo"], "r": _r(r_max, 2) if r_max is not None else None,
                 "r_por_canal": [_r(x, 2) if x is not None else None for x in r_can] if r_can else None,
                 "fwhm_larga_px": _r(rz["fwhm_larga"], 2) if rz and rz["fwhm_larga"] else None,
                 "umbral_ruido": float(umbral_ruido), "crecer_sas": ram["crecer_sas"], "propia": ram["propia"],
                 "motivo": ram["motivo"]}
    if metodo in ("propia", "comparar"):
        out, w, sat, info = _hdr_propio(L, C, umbral, crecer, suavizar, razones=rz, rampa=ram["propia"])
        k, mapa_l = info.pop("_razon", None), info.pop("_mapa_l", None)
        if out is None:
            res["propia"] = info
            if metodo == "propia":
                return {**info, "siguiente": "No ha salido HDR: NO descartes la corta. Repite componerHDR con un "
                        "umbral más bajo (p. ej. 0,8 × el máximo de la larga) o con metodo='saspro'."}
        else:
            pr = {"vista": _abrir_hdr(ctx, dl, out, nombre), **info,
                  "corta_satura_pct": _r(100.0 * float((C.max(axis=0) >= 0.98).mean()), 4)}
            if info["escalon_transicion_pct"] is not None and abs(info["escalon_transicion_pct"]) > 5:
                pr["aviso"] = (f"Escalón del {info['escalon_transicion_pct']} % en la transición: sube suavizar/crecer "
                               "o revisa el umbral.")
            if metodo == "propia":
                return {**pr, "rampa": inf_rampa, "razon_exposiciones": _r(exp_l / exp_c, 3) if exp_l and exp_c else None,
                        "nota": "HDR lineal en la escala de la corta (se ve más oscura: es normal). " + nota}
            pr["metodo"] = "propia: razón de flujo en estrellas y cielo por canal; escala de la corta"
            res["propia"] = pr
    if metodo in ("saspro", "comparar"):
        u_sas, nota_u = (float(umbral) if umbral is not None else SAS_HDR_UMBRAL), None
        validos = [u for u in info.get("umbrales") or [] if u <= 1.0]
        if umbral is None and validos and min(validos) < u_sas:      # la meseta medida de la larga no llega a su 0,8
            u_sas = float(min(validos))
            nota_u = f"umbral bajado de 0,8 a {_r(u_sas, 3)}: la meseta medida de la larga no llega a 0,8"
        try:
            out_s, m_s, inf_s = _hdr_saspro(L, C, u_sas, ram["crecer_sas"], suavizar, [H._nombre(dl), H._nombre(dc)],
                                            [exp_l, exp_c])
            sa = {"vista": _abrir_hdr(ctx, dl, out_s, f"{nombre}_sas"), **inf_s}
            if inf_s.get("reintento"):              # SASpro pidió un umbral más alto: la zona saturada es la de ése
                u_sas = float(inf_s["reintento"]["umbral_usado"])
                nota_u = None
            if nota_u:
                sa["nota_umbral"] = nota_u
            esc = inf_s.get("escalas_corta_a_larga") or []
            if k and esc:
                sa["escala_vs_razon_estrellas_pct"] = _r(100.0 * (float(np.mean(esc)) / k - 1), 1)
            if metodo == "saspro":
                return {**sa, "rampa": inf_rampa, "nota": "HDR lineal en la escala de la larga (la de SASpro). " + nota}
            sat_s = np.zeros(L.shape[1:], bool)
            for c in range(L.shape[0]):
                sat_s |= L[c] >= u_sas
            sa["metodo"] = "HDR Composition de SASpro 2.1.2: ajuste lineal robusto por canal; escala de la larga"
            pk = float(inf_s.get("reescalado_por") or 1.0)
            nc = L.shape[0]
            esc_s = (inf_s.get("escalas_corta_a_larga") or [k or 1.0] * nc)[:nc]
            des_s = (inf_s.get("desplazamientos") or [0.0] * nc)[:nc]
            valido_s = ~sat_s                    # sin recortar con el umbral de SASpro (para suavizar la costura)
            if out is not None:                  # las dos con la MISMA zona saturada (cada una tiene su umbral)
                sat_p = sat
                sat_s = sat_s | sat
                sat = sat_s
            comun = _anillo_comun(sat_s, L, C)
            sa["medidas"] = _medir_hdr(out_s, L, C, m_s, sat_s, ([1.0 / pk] * nc, [0.0] * nc),
                                       ([e / pk for e in esc_s], [d / pk for d in des_s]), valido=valido_s,
                                       comun=comun)
        except Exception as e:
            if metodo == "saspro":
                raise
            sa = {"error": f"{type(e).__name__}: {e}"}
        res["saspro"] = sa
    if out is not None:
        if comun is None:
            comun = _anillo_comun(sat, L, C)
        res["propia"]["medidas"] = _medir_hdr(out, L, C, w, sat, mapa_l, ([1.0] * L.shape[0], [0.0] * L.shape[0]),
                                              valido=~(sat_p if sat_p is not None else sat), comun=comun)
    H._reactivar(ctx, dl)
    cm = [abs(x["medidas"].get("costura_mascara_pct") or 0) for x in (res["propia"], res["saspro"]) if "medidas" in x]
    if ram["modo"] == "estrecha" and cm and max(cm) > 5:
        f6 = max(3, int(round(6 * (rz["fwhm_larga"] if rz and rz["fwhm_larga"] else 3.0))))
        inf_rampa["aviso"] = (f"Con la rampa estrecha la costura en el borde de la máscara pasa del 5 % ({_r(max(cm), 1)} %). "
                              f"Es el precio de no meter el ruido de la corta (r = {inf_rampa['r']}): un número entre 3 y "
                              f"{f6} px en rampa la baja a cambio de más ruido junto a las estrellas (B33 60/30 s, propia: "
                              "3 px 12 % y ruido ×1,1; 6 px 7,5 % y ×1,2; 13 px 1,3 % y ×1,9). Mira las dos a 1:1.")
    rec, por = _recomendar_hdr(res["propia"], res["saspro"])
    res.update(rampa=inf_rampa, razon_exposiciones=_r(exp_l / exp_c, 3) if exp_l and exp_c else None,
               recomendado=rec, motivo=por,
               leyenda=("costura_pct: en un anillo COMÚN a las dos (2–8 px fuera de lo saturado, sin estrellas vecinas), "
                        "larga y corta con el cielo restado, llevadas a la escala del resultado y suavizadas sólo con "
                        "píxeles sin recortar, donde la corta pasa de 30 × su ruido, en el peor canal "
                        "(costura_por_canal_pct: los tres). Sólo para comparar las dos: junto al núcleo pesan las alas "
                        "de las estrellas, distintas entre noches. costura_lejana_*: lo mismo a 16–64 px (informativo: "
                        "separa las alas de la escala). costura_mascara_*: con cielo, en el borde de la máscara de cada "
                        "una (0,02 < máscara < 0,5), donde se mezclan las tomas; > 5 % es fallo grave (anillo visible); "
                        "0 = sin escalón "
                        "(pasado de ~3 % se ve como anillo; distinto por canal, anillo de color). razon_por_canal: "
                        "razón larga/corta en estrellas de cada canal (con mono y rueda cambia por filtro). "
                        "costura_dispersion_pct: cuánto cambia alrededor de los núcleos. nucleo_desvio_corta_pct: en lo "
                        "saturado de la larga, cuánto se aparta el resultado de la corta (lo único bueno allí; > 0 si "
                        "se cuela la meseta de la larga). nucleo_meseta_pct: donde la larga recortada y la corta "
                        "difieren > 5 %, píxeles que siguen más cerca de la larga (meseta sin recuperar). Las dos se "
                        "miden con la misma zona saturada. "
                        "ruido_anillos: alrededor de los núcleos saturados medianos, por anillos de distancia "
                        "(0–2 … 32–64 px), ruido del paso alto del resultado / el de la larga en los mismos píxeles (sin "
                        "los > 30 σ de la corta): 1 = ruido de la larga; una rampa ancha mete la corta escalada, más "
                        "ruidosa (media_4_32: peor canal). Costura y ruido se compensan: mirar los dos. "
                        "ruido_cielo_escala_corta: ruido del cielo pasado a la escala de la corta (comparable entre las "
                        "dos). rango_dinamico: (máximo − cielo)/ruido. px_sobre_1_pct y px_recortados_pct: lo que pasa "
                        "de 1 o queda pegado a 1. escalas_corta_a_larga (SASpro) frente a razon_larga_corta (propia, "
                        "en estrellas). rampa: r = ruido del cielo (paso alto) de la corta escalada / el de la larga, "
                        "peor canal; r ≤ umbral_ruido → ancha (crecer ≈ 6 FWHM de la larga), si no estrecha (crecer 3). "
                        "rampa.aviso: con la estrecha la costura del borde pasa del 5 % (compromiso ruido/costura)."),
               nota=(f"Quedan abiertas las dos HDR ({res['propia'].get('vista', '—')}: propia, escala de la corta; "
                     f"{res['saspro'].get('vista', '—')}: SASpro, escala de la larga). Míralas con el MISMO estirado en "
                     "el núcleo y en la costura (previa con recorte), sigue con la elegida y cierra la otra con "
                     "cerrarVista."))
    if rec == "ninguna":
        # HDR siempre (Rafael, 17 dic 2026): no debería pasar (sin meseta se compone con el 85 % del máximo); si pasa,
        # nunca se descarta la corta ni se juntan con unirCapas.
        res["siguiente"] = ("No ha salido HDR: NO descartes la corta. Repite componerHDR con un umbral más bajo (p. ej. "
                            "0,8 × el máximo de la larga).")
        res["nota"] = res["siguiente"]
    return res


# --- Paso 16 lineal: resta del continuo (port de medirContinuo / restarContinuo de guia/herramientas/bandaestrecha.js) --

def _canal(ctx, vista, canal=None, forma=None):
    """Una capa (alto, ancho) de una vista: el canal pedido (0 R, 1 G, 2 B) o, en mono, la única."""
    d = H._doc(ctx, vista)
    p = H._p(d.image)
    if p.shape[0] == 1:
        c = p[0]
    else:
        if canal is None:
            raise ValueError(f"'{H._nombre(d)}' es en color: indica canal (0 R, 1 G, 2 B).")
        if int(canal) not in (0, 1, 2):
            raise ValueError("canal debe ser 0, 1 o 2.")
        c = p[int(canal)]
    if forma is not None and c.shape != forma:
        raise RuntimeError(f"La vista '{H._nombre(d)}' mide {c.shape[1]}×{c.shape[0]} y la otra {forma[1]}×{forma[0]}: "
                           "alinéalas antes (alinearMasters).")
    return d, c.astype(np.float32)


def _fotometria_continuo(N, C, pico_max=0.80, max_estrellas=3000):
    """Razón de flujos N/C en estrellas aisladas no saturadas de C: apertura r ≤ 7 px, fondo en el anillo 10–14 px,
    centroide del flujo. Como medirContinuo de PixInsight."""
    R0, R1, R2 = 7, 10, 14
    v = C[::13, ::13].ravel()
    med = float(np.median(v))
    sig = 1.4826 * float(np.median(np.abs(v - med)))
    thr = med + 30 * max(sig, 1e-9)
    cand = (C >= thr) & (C <= pico_max)
    cand[:R2 + 3, :] = cand[-R2 - 3:, :] = False
    cand[:, :R2 + 3] = cand[:, -R2 - 3:] = False
    ys, xs = np.nonzero(cand)
    v = C[ys, xs]
    pico = np.ones(len(ys), bool)
    for dy in (-2, -1, 0, 1, 2):                      # máximo local en 5×5
        for dx in (-2, -1, 0, 1, 2):
            if dy or dx:
                pico &= v >= C[ys + dy, xs + dx]
    ys, xs = ys[pico], xs[pico]
    orden = np.argsort(-C[ys, xs])
    yy, xx = np.mgrid[-R2:R2 + 1, -R2:R2 + 1]
    rr = np.hypot(yy, xx)
    ap, an = rr <= R0, (rr >= R1) & (rr <= R2)
    y3, x3 = np.mgrid[-3:4, -3:4]
    usados = np.zeros(C.shape, bool)
    razones = []
    for j in orden:
        y, x = int(ys[j]), int(xs[j])
        if usados[y, x]:
            continue
        w = np.clip(C[y - 3:y + 4, x - 3:x + 4] - med, 0, None)
        if w.sum() <= 0:
            continue
        cy = y + int(round(float((w * y3).sum() / w.sum())))
        cx = x + int(round(float((w * x3).sum() / w.sum())))
        if cy < R2 or cx < R2 or cy >= C.shape[0] - R2 or cx >= C.shape[1] - R2:
            continue
        usados[max(0, cy - R2):cy + R2 + 1, max(0, cx - R2):cx + R2 + 1] = True
        bc, bn = C[cy - R2:cy + R2 + 1, cx - R2:cx + R2 + 1], N[cy - R2:cy + R2 + 1, cx - R2:cx + R2 + 1]
        fC = float((bc[ap] - np.median(bc[an])).sum())
        fN = float((bn[ap] - np.median(bn[an])).sum())
        if fC > 0:
            razones.append(fN / fC)
        if len(razones) >= max_estrellas:
            break
    return np.array(razones, dtype=np.float64)


# Guardas del Paso 16 (23 nov 2026, pasadas C1 de IC 405 en PixInsight con Qwen: k medido sobre starless con 34 restos
# de estrellas, k inventado, doble resta y el OIII restado con el R). Igual que en guia/herramientas/bandaestrecha.js.
_K_MEDIDOS = []          # {"k", "canal", "nb", "continuo", "t"} de medirContinuo; restarContinuo sólo acepta éstos
_RESTADAS = set()        # vistas que salen de restarContinuo (además del _CS del nombre)
_ES_CS = re.compile(r"_CS(_|\d|$)")


def _es_oiii(nombre):
    """¿La raya es OIII? Por el nombre: «OIII…» (también OIII_raw_S2O3), nunca Hα, SII, Hβ ni un dual band HaO3/S2O3."""
    s = str(nombre or "")
    if re.search(r"(^|[^a-z])oiii", s, re.I):
        return True
    if re.match(r"(ha|h_?alpha|sii|s2|hb|hbeta)([^a-z]|$)", s, re.I):
        return False
    return bool(re.search(r"(^|[^a-z0-9])o3([^a-z]|$)", s, re.I)) and not re.search(r"(ha|sii|s2|si)[^a-z]*o3", s, re.I)


def _num_canal(c):
    """Canal como número o como texto («G», «verde», «1»…); un texto que no se entiende es un error, no el R."""
    m = {"0": 0, "r": 0, "rojo": 0, "red": 0, "1": 1, "g": 1, "verde": 1, "green": 1, "2": 2, "b": 2, "azul": 2, "blue": 2}
    k = str(int(c)) if isinstance(c, (int, float)) and not isinstance(c, bool) and float(c).is_integer() else str(c).strip().lower()
    if k not in m:
        raise ValueError(f"canal {c!r} no se entiende: 0 (R), 1 (G) o 2 (B)")
    return m[k]


def _canal_continuo(nombre, canal, forzar):
    """Canal del continuo: con OIII el G (1) por defecto y nunca el R salvo forzar (el B lleva Hβ); el resto, el R (0)."""
    oiii = _es_oiii(nombre)
    if canal is None:
        return 1 if oiii else 0
    canal = _num_canal(canal)
    if oiii and canal == 0 and not forzar:
        raise ValueError(f"'{nombre}' es OIII: su continuo se mide y se resta con el G (canal 1), no con el R; el B lleva Hβ. "
                         "Quita canal (con OIII ya es 1) o pon canal 1.")
    return canal


def _raya_sas(nombre):
    """Nombre de la raya para continuum_calibration de SASpro: Ha, SII u OIII (por el nombre de la vista)."""
    if _es_oiii(nombre):
        return "OIII"
    return "SII" if re.search(r"(^|[^a-z])(sii|s2)([^a-z]|$)", str(nombre or ""), re.I) else "Ha"


def _k_sas(N, C, raya, cab, canal, osc):
    """k de Continuum Subtract de SASpro 2.2.2 (imageops.continuum_calibration.calibrate_pair), sin ventana ni vistas:
    fotometría de todas las estrellas con microalineado y PSF igualada y, con astrometría y la biblioteca Gaia XP, el
    árbitro por estrella (las que tienen emisión no cuentan) y el k del continuo de galaxia. Curvas: la del canal de
    banda ancha (sensor color con UV/IR-cut o Astrodon serie E) y la raya como filtro de 3 nm (7 nm si es OSC dual band);
    sin sensor, como hace SASpro. Devuelve un dict con k y lo que midió, o lanza RuntimeError."""
    try:
        from setiastro.saspro.imageops import continuum_calibration as CC
    except ImportError as e:
        raise RuntimeError(f"Esta SASpro no tiene continuum_calibration (2.2.2 o posterior): {e}")
    import color_espectral as CE
    curvas, nota_curvas = None, None
    try:
        bb = CE._cadena("osc" if osc else "astrodon_e")[int(canal)]
        curvas = CC.load_curves([CE._sasp_data()], "(None)", [bb], [], raya, 7.0 if osc else 3.0,
                                bb_fallback=[CC.GENERIC_BANDS_NM["RGB"[int(canal)]]])
    except Exception as e:
        nota_curvas = f"sin curvas ({e}): sin Gaia"
    t0 = time.perf_counter()
    cal = CC.calibrate_pair(np.ascontiguousarray(N, np.float32), [np.ascontiguousarray(C, np.float32)], line=raya,
                            header=cab, curves=curvas, use_gaia=True, per_star=False, log=lambda *a, **k: None)
    inf = cal.info or {}
    g = inf.get("gaia") or {}
    r = {"k": _r(float(cal.k), 4), "estrellas": int(inf.get("n_fit", 0)), "utiles": int(inf.get("n_usable", 0)),
         "saturadas": int(inf.get("n_saturated", 0)),
         "dispersion_pct": _r(100 * float(inf.get("scatter_measured", float("nan"))), 2),
         "k_medido_estrellas": _r(float(inf.get("k_measured", cal.k)), 4),
         "desenfoque_px": {"nb": _r(float(cal.blur_nb), 2), "continuo": [_r(float(x), 2) for x in cal.blur_bb]},
         "alineado_px": [(_r(float(a["shift_px"]), 2) if isinstance(a, dict) and a.get("shift_px") is not None else None)
                         for a in (inf.get("align") or [])],
         "gaia": ({"usada": True, "estrellas": g.get("n_fit"), "con_emision": g.get("n_emission"),
                   "residuo_pct": _r(100 * float(g.get("residual", float("nan"))), 2)}
                  if g.get("used") else {"usada": False, "motivo": g.get("why")}),
         "segundos": _r(time.perf_counter() - t0, 1)}
    if np.isfinite(cal.k_galaxy):
        r["k_galaxia"] = _r(float(cal.k_galaxy), 4)
    if cal.eps:
        r["raya_en_continuo_pct"] = _r(100 * float(cal.eps), 2)
    if nota_curvas:
        r["nota"] = nota_curvas
    return r


def medirContinuo(ctx, nb, continuo, canal=None, forzar=False, comparar=True):
    """Paso 16 lineal: mide k, la parte de continuo de la banda ancha que hay en la capa de banda estrecha, por
    fotometría de estrellas (las dos vistas CON estrellas, alineadas y del mismo tamaño). nb: Hα, OIII o SII (mono);
    continuo: la RGB o el canal de banda ancha (canal 0 R para Hα y SII, 1 G para OIII). Solo lectura.
    comparar (9 dic 2026): mide también el k de Continuum Subtract de SASpro 2.2.2 (_k_sas) y da los dos; restarContinuo
    acepta cualquiera de ellos y mide la resta con el otro para comparar."""
    canal = _canal_continuo(nb, canal, forzar)
    dn, N = _canal(ctx, nb, 0)
    dc, C = _canal(ctx, continuo, canal, N.shape)
    k = _fotometria_continuo(N, C)
    # 100 estrellas, no 20: con una starless (o la vista que separarEstrellas dejó sin estrellas) quedan unos pocos
    # restos y daban k absurdos (k 3,14 con 34 restos en PixInsight). Sin 100, no hay k.
    if len(k) < 100:
        nombres = f"{H._nombre(dn)} {H._nombre(dc)}"
        raise RuntimeError(f"Pocas estrellas medidas ({len(k)}, hacen falta 100): no hay k. El continuo se mide con las estrellas, así que las dos "
                           "vistas tienen que tenerlas (la raya y la RGB de ANTES de separarEstrellas, ya alineadas; nunca "
                           "una starless)" + (". Una de ellas parece una starless" if "starless" in nombres.lower() else "")
                           + ". Si el Hα ya se inyectó en la RGB (combinarCandidatos), el Paso 16 no aplica: sáltalo.")
    q1, q2, q3 = (float(np.percentile(k, x)) for x in (25, 50, 75))
    t = time.time()
    _K_MEDIDOS.append({"k": _r(q2, 4), "canal": canal, "nb": H._nombre(dn), "continuo": H._nombre(dc), "t": t,
                       "fuente": "propia"})
    extra = {}
    if comparar:
        try:
            cab = H._cabecera_para_guardar(H._meta(dn), N.shape)
            ks = _k_sas(N, C, _raya_sas(H._nombre(dn)), cab, canal, H._p(dc.image).shape[0] == 3)
            _K_MEDIDOS.append({"k": ks["k"], "canal": canal, "nb": H._nombre(dn), "continuo": H._nombre(dc), "t": t,
                               "fuente": "saspro"})
            dif = 100.0 * (ks["k"] / q2 - 1) if q2 else None
            extra["k_saspro"] = ks
            extra["comparacion_k"] = {
                "diferencia_pct": _r(dif, 1) if dif is not None else None,
                "nota": ("Dos k: el propio (mediana de estrellas aisladas, apertura fija) y el de Continuum Subtract de "
                         "SASpro (todas las estrellas, PSF igualada y, con Gaia XP, sin las que tienen emisión). "
                         + ("Casi iguales (< 3 %): usa el propio. " if dif is not None and abs(dif) < 3 else
                            "Difieren: resta con uno y mira comparacion_k de restarContinuo (negativos y emisión "
                            "conservada con el otro). ")
                         + ("En galaxias, k_galaxia es el del continuo de la galaxia (más rojo que las estrellas del "
                            "campo)." if "k_galaxia" in ks else ""))}
        except Exception as e:
            extra["k_saspro"] = {"error": f"{type(e).__name__}: {e}"[:300]}
    return {**extra, "k": _r(q2, 4), "estrellas": int(len(k)), "rango_intercuartil": [_r(q1, 4), _r(q3, 4)],
            "nb": H._nombre(dn), "continuo": H._nombre(dc), "canal_continuo": canal,
            "control": {"medido": {"estrellas_suficientes": len(k) >= 100},
                        "nota": "Mediana de (N − fondo)/(C − fondo) en apertura r ≤ 7 px con anillo 10–14 px. Siguiente: "
                                "restarContinuo con las capas SIN estrellas y este k."}}


def restarContinuo(ctx, nb, continuo, k, canal=None, c=0.0, nombre=None, forzar=False, tipo=None, sin_estrellas=None):
    """Paso 16 lineal: nb − k·continuo[canal] − c en una vista nueva (k de medirContinuo, medido con estrellas). En
    nebulosas, sobre las capas SIN estrellas; en galaxias, sobre las capas CON estrellas (3 dic 2026, vídeo de Seti Astro
    de M31: las regiones HII lejanas son puntuales y el separador de estrellas se las lleva) y los restos de estrellas se
    quitan con sin_estrellas = {"nb": vista, "continuo": vista}: hace también la resta con las capas sin estrellas,
    compara los nudos HII compactos (nudos_hii.py) y abre la MEZCLA (con estrellas; bajo las estrellas de la RGB, la de
    sin estrellas). NO separarEstrellas sobre la emisión: en M31 se llevaba los nudos. Mide los
    negativos antes de recortar (sobre-resta) y cuánto brillo conserva la emisión."""
    if k is None:
        raise ValueError("Falta k: mídelo antes con medirContinuo sobre las capas con estrellas.")
    canal = _canal_continuo(nb, canal, forzar)
    if not forzar and (_ES_CS.search(str(nb)) or str(nb) in _RESTADAS):
        raise RuntimeError(f"'{nb}' ya tiene el continuo restado (viene de restarContinuo): no se resta dos veces. Si le "
                           "faltan las estrellas fuera, separarEstrellas sobre ella; si hay que repetir la resta, sobre la "
                           "raya de antes (sin _CS).")
    medida = next((x for x in reversed(_K_MEDIDOS) if x["canal"] == canal
                   and abs(x["k"] - float(k)) <= 0.0005 + 0.001 * abs(x["k"]) and time.time() - x["t"] < 86400), None)
    if not forzar and medida is None:
        raise RuntimeError(f"k = {k} no lo ha medido medirContinuo (canal {canal}): no se inventa ni se retoca. Si el "
                           "resultado no convence, mídelo otra vez con medirContinuo (raya y RGB CON estrellas) y pasa el k "
                           "que devuelva.")
    dn, N = _canal(ctx, nb, 0)
    dc, C = _canal(ctx, continuo, canal, N.shape)
    out = N - float(k) * C - float(c)
    comparacion = None
    if sin_estrellas:
        import nudos_hii as NH
        if not isinstance(sin_estrellas, dict) or not sin_estrellas.get("nb") or not sin_estrellas.get("continuo"):
            raise ValueError('sin_estrellas = {"nb": vista de la raya sin estrellas, "continuo": vista de la RGB sin estrellas}.')
        _, Ns = _canal(ctx, sin_estrellas["nb"], 0, N.shape)
        _, Cs = _canal(ctx, sin_estrellas["continuo"], canal, N.shape)
        out_sin = Ns - float(k) * Cs - float(c)
        comparacion = NH.comparar(out, out_sin, float(k) * C, cont_bruto=C)
        comparacion = {a: (_r(b, 1) if isinstance(b, float) else b) for a, b in comparacion.items()}
        out, pct_m = NH.mezcla(out, out_sin, C, Cs)
        comparacion["mezcla_mascara_estrellas_pct"] = _r(pct_m, 2)
        comparacion["vista_es"] = "mezcla: con estrellas; bajo las estrellas de la RGB, la resta sin estrellas"
    zN = M.zonas_objeto_cielo(N[np.newaxis])
    cie0 = float(zN["medidas"]["cielo"])
    obj = zN["obj_px"]

    def _juzgar(o):
        ng = 100.0 * float((o[::3, ::3] < -0.001).mean())
        cs = None
        if obj.any():
            s0 = float(np.median(N[obj])) - cie0
            cie1 = float(np.median(o[zN["cielo_px"]])) if zN["cielo_px"].any() else 0.0
            cs = (float(np.median(o[obj])) - cie1) / s0 if s0 > 0 else None
        return ng, cs
    neg, conserva = _juzgar(out)
    comparacion_k = None
    if medida is not None:                 # el otro k de la misma medida (propio ↔ SASpro), sólo para comparar
        otro = next((x for x in _K_MEDIDOS if x is not medida and x["t"] == medida["t"] and x["canal"] == canal
                     and x["nb"] == medida["nb"] and x["continuo"] == medida["continuo"]), None)
        if otro is not None:
            ng2, cs2 = _juzgar(N - float(otro["k"]) * C - float(c))
            comparacion_k = {
                medida.get("fuente", "propia"): {"k": float(k), "negativos_pct": _r(neg, 3),
                                                 "emision_conservada_pct": round(100 * conserva) if conserva is not None else None},
                otro.get("fuente", "saspro"): {"k": otro["k"], "negativos_pct": _r(ng2, 3),
                                               "emision_conservada_pct": round(100 * cs2) if cs2 is not None else None},
                "nota": "La vista es la del k pasado; la otra fila es la misma resta con el otro k (sin abrirla)."}
    out = np.clip(out, 0.0, 1.0).astype(np.float32)
    nombre = nombre or f"{H._nombre(dn)}_CS"
    m = dict(H._meta(dn))
    m.pop("file_path", None)
    m.update(display_name=nombre, mono=True)
    nuevo = ctx.open_new_document(np.ascontiguousarray(out), metadata=m, name=nombre)
    vista = H._nombre(H._base(nuevo)) if nuevo is not None else nombre
    _anotar_origen(vista, [_fuente(ctx, dn), _fuente(ctx, dc)])
    _RESTADAS.add(vista)
    no = []
    if neg > 0.5:
        no.append(f"{_r(neg, 3)} % de píxeles negativos antes de recortar: k o c demasiado altos, o zonas de continuo "
                  "fuerte (enmascarar)")
    if conserva is not None and conserva < 0.80:
        no.append(f"la emisión conserva solo el {round(100 * conserva)} % del brillo: ¿k demasiado alta o es reflexión?")
    avisos = []
    galaxia = _tipo_amplio(tipo) == "galaxia"
    if galaxia and re.search(r"starless|sin_?estrellas", f"{H._nombre(dn)} {H._nombre(dc)}", re.I) and not sin_estrellas:
        avisos.append("Galaxia restada con capas SIN estrellas: el separador de estrellas se lleva las regiones HII "
                      "puntuales. Resta con las capas CON estrellas (o compara con sin_estrellas) y quita los restos "
                      "después.")
    extra = {}
    if comparacion is not None:
        extra["comparacion_estrellas"] = comparacion
    if comparacion_k is not None:
        extra["comparacion_k"] = comparacion_k
    if avisos:
        extra["avisos"] = avisos
    if galaxia or comparacion is not None:
        extra["siguiente"] = "Con sin_estrellas, la vista es la MEZCLA: la resta con estrellas y, bajo las estrellas de la RGB (con − sin estrellas > 3σ, crecida 2 px), la resta sin estrellas; quita los restos de estrellas sin tocar los nudos HII. NO pases separarEstrellas por la emisión: en la prueba de M31 (3 dic 2026) se llevaba el 99–100 % de los nudos compactos. Sin sin_estrellas quedan restos donde k no es exacto: repite con sin_estrellas para la mezcla."
    return {**extra, "vista": vista, "nb": H._nombre(dn), "continuo": f"{H._nombre(dc)}[{canal}]", "k": k, "c": c,
            "cielo_antes": _r(cie0, 5), "cielo_despues": _r(float(M.cielo(out[np.newaxis])["cielo"]), 5),
            "negativos_pct": _r(neg, 3), "emision_conservada_pct": round(100 * conserva) if conserva is not None else None,
            "no_cumple": no,
            "control": {"revisar_a_ojo": ["residuos simétricos alrededor de estrellas",
                                          "discos oscuros en zonas de continuo fuerte"],
                        "nota": "En nebulosas de emisión con reflexión el continuo suele quitar solo un 2–5 %."}}


def haLuminanciaCandidatos(ctx, ha, vista=None, mezclas=(0.2, 0.3, 0.4), suavizar=2.0, saturar=0.0, croma=True,
                           brillante=0.6):
    """Hα como luminancia en las afueras (25 nov 2026, vídeos de Seti Astro): en una paleta o un RGB ya estirados, la
    nebulosa débil de las afueras sale con poco contraste; el Hα (mucha más señal) se mezcla en la LUMINANCIA solo allí,
    con una máscara de rango invertida (1 en lo débil y el cielo, 0 desde 'brillante' del recorrido cielo→p99), y el color
    se conserva. Pasos: Hα igualado a la luminancia de la vista (mismo cielo y recorrido), con reducción de ruido extra
    (suavizar, px) porque en las afueras el Hα también es débil; saturar (opcional, 0–1) sube antes el croma bajo la misma
    máscara; croma repone el croma tras cambiar la luminancia (si no, el rojo se lava). Compara las mezclas y mide el
    contraste ganado en la zona débil, el croma de la zona débil (desaturación del rojo), el ruido del cielo y si la zona
    brillante cambia (no debe). La vista no cambia: aplicarCandidato(id)."""
    d = H._doc(ctx, vista)
    e = H._doc(ctx, ha)
    if d is e:
        raise ValueError("'ha' y 'vista' son la misma vista.")
    p, h = H._p(d.image), H._p(e.image)
    if p.shape[0] != 3:
        raise RuntimeError("La vista tiene que ser en color (paleta o RGB estirados).")
    if h.shape[1:] != p.shape[1:]:
        raise RuntimeError(f"El Hα mide {h.shape[2]}×{h.shape[1]} y la vista {p.shape[2]}×{p.shape[1]}: alinéalos antes.")
    if M.lineal(p[:, ::8, ::8]) or M.lineal(h[:, ::8, ::8]):
        raise RuntimeError("La vista y el Hα tienen que estar estirados (esto va en no lineal, como en el vídeo).")
    for m_ in mezclas:
        if not 0 < float(m_) <= 0.8:
            raise ValueError("mezclas entre 0 y 0,8.")
    hm = M.lum(h).astype(np.float32)
    L = M.lum(p).astype(np.float32)
    z = M.zonas_objeto_cielo(p)
    cielo_px = z["cielo_px"]
    he = _igualar(hm, L, cielo_px)
    if float(suavizar) > 0:
        he = M.suave(he, float(suavizar))
    Ls = M.suave(L, 8)
    c = float(np.median(L[cielo_px])) if cielo_px.any() else float(np.percentile(Ls[::4, ::4], 5))
    hi = float(np.percentile(Ls[::4, ::4], 99))
    t = np.clip((Ls - c) / max(hi - c, 1e-4), 0, 1)
    u = np.clip(t / float(brillante), 0, 1)
    w = (1.0 - u * u * (3 - 2 * u)).astype(np.float32)          # máscara de rango invertida y suave
    # Zona débil: por encima del cielo (t > 0,08) y en la mitad baja de la máscara. No con obj_px: en una nebulosa que
    # llena el campo el «objeto» es solo lo brillante y la zona débil salía vacía (IC 1396, 25 nov 2026).
    debil = (t > 0.08) & (w > 0.5)
    brill = t >= float(brillante)
    if debil.sum() < 500:
        return {"aviso": "Casi no hay nebulosa débil fuera de lo brillante: no hace falta Hα en las afueras."}
    k0 = M.contraste_local(L, debil)
    r0 = float(z["medidas"]["ruido"])

    def croma_debil(q):
        Lq = M.lum(q)
        sat = np.abs(q - Lq[None]).mean(axis=0) / np.maximum(Lq, 0.02)
        rojo = (q[0] - Lq) / np.maximum(Lq, 0.02)
        return float(sat[debil].mean()), float(rojo[debil].mean())

    s0, rj0 = croma_debil(p)

    def medir(q):
        Lq = M.lum(q)
        k1 = M.contraste_local(Lq, debil)
        s1, rj1 = croma_debil(q)
        return {"contraste_debil_ganado_pct": _r(100 * (k1 / k0 - 1), 1) if k0 and k1 else None,
                "croma_debil_rel": _r(s1 / max(s0, 1e-9), 3),
                "rojo_debil_rel": _r(rj1 / rj0, 3) if rj0 > 0.02 else None,     # solo si lo débil es rojo
                "ruido_rel": _r(float(M.cielo(q)["ruido"]) / max(r0, 1e-9), 3),
                "cambio_brillante": _r(float(np.abs(Lq - L)[brill].mean()), 5) if brill.any() else None,
                **M.recortes(q)}

    def hacer(mz):
        def f(q, **_):
            L1 = L + float(mz) * w * (he - L)
            q2 = q
            if float(saturar) > 0:
                q2 = np.clip(L[None] + (q - L[None]) * (1.0 + float(saturar) * w)[None], 0, 1)
            return H._croma(q2, L1) if croma else H._con_luminancia(q2, L1)
        return f

    lista = [(f"Hα en la luminancia de las afueras {int(round(100 * float(mz)))} %"
              + (f", croma +{float(saturar):g}" if float(saturar) > 0 else "") + (" + croma" if croma else ""),
              "ha_luminancia", {}, hacer(mz)) for mz in mezclas]
    r = H._comparar(ctx, d, "haluminancia", lista, medir)
    r.update({"ha": H._nombre(e), "zona_debil_pct": _r(100.0 * float(debil.mean()), 1),
              "zona_brillante_pct": _r(100.0 * float(brill.mean()), 1)})
    for x in r["candidatos"]:
        m, fal = x["metricas"], []
        if m["ruido_rel"] > 1.25:
            fal.append(f"ruido del cielo × {m['ruido_rel']} > 1,25 (más suavizar o menos mezcla)")
        if m["cambio_brillante"] is not None and m["cambio_brillante"] > 0.005:
            fal.append(f"la zona brillante cambia {m['cambio_brillante']} (> 0,005)")
        if m["croma_debil_rel"] < 0.85:
            fal.append(f"la zona débil pierde color (croma × {m['croma_debil_rel']}; croma=true o saturar)")
        x["no_cumple"] = fal
    ok = [x for x in r["candidatos"] if not x["no_cumple"] and (x["metricas"]["contraste_debil_ganado_pct"] or 0) > 0]
    if ok:
        mejor = max(ok, key=lambda x: (x["metricas"]["contraste_debil_ganado_pct"] / 100.0) / max(x["metricas"]["ruido_rel"], 1.0))
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: +{mm['contraste_debil_ganado_pct']} % de contraste en la nebulosa débil, ruido del "
                       f"cielo × {mm['ruido_rel']}, croma de lo débil × {mm['croma_debil_rel']} y lo brillante sin tocar.")
    else:
        r["recomendado"] = None
        r["motivo"] = "Ninguna mezcla sube el contraste de lo débil sin ruido, sin lavar el color o sin tocar lo brillante."
    r["leyenda"] = ("contraste_debil_ganado_pct: estructura de ≈ 33 px en la nebulosa débil (máscara de rango invertida > 0,5), "
                    "después / antes − 1. croma_debil_rel / rojo_debil_rel: saturación y exceso de rojo de esa zona, después "
                    "/ antes. cambio_brillante: |ΔL| medio en lo brillante. La vista NO ha cambiado: aplicarCandidato(id).")
    return H._galeria(r, p, "diferencia")


def oiiiColorCandidatos(ctx, oiii, vista=None, azul=(0.05, 0.10, 0.15), cian=(0.10,), suavizar=3.0, topes=None):
    """Color del OIII con máscara de OIII (3 dic 2026, vídeo de Seti Astro de NGC 7000, 8:37–10:10): en la paleta YA
    estirada (vista), la capa OIII estirada (vista o fichero), suavizada y con el cielo a 0, hace de máscara; una curva
    por canal anclada en el cielo de ese canal (sin cambio por debajo, subida suave por encima) sube el azul +Δ en la
    mediana de la zona de OIII, y la variante cian sube además el verde la mitad. Mide el azul ganado, el giro de tono,
    el cambio del cielo, la fuga fuera de la máscara y los recortes; recomienda el mayor que no rompe los topes.
    En lineal se niega. La vista no cambia: aplicarCandidato(id)."""
    import oiii_color as OC
    d = H._doc(ctx, vista)
    p = H._p(d.image)
    if p.shape[0] != 3:
        raise RuntimeError("La vista tiene que ser la paleta en color (estirada).")
    O, nombre_o, e = _l_de(ctx, oiii)
    if e is d:
        raise ValueError("'oiii' y 'vista' son la misma vista: pasa la capa OIII estirada (mono).")
    if O.shape != p.shape[1:]:
        raise RuntimeError(f"El OIII mide {O.shape[1]}×{O.shape[0]} y la paleta {p.shape[2]}×{p.shape[1]}: alinéalos antes.")
    lin_p, lin_o = M.lineal(p[:, ::8, ::8]), M.lineal(O[None, ::8, ::8])
    if lin_p or lin_o:
        cual = " y ".join(x for x, s in (("la paleta", lin_p), ("el OIII", lin_o)) if s)
        raise RuntimeError(f"{cual[0].upper() + cual[1:]} está{'n' if lin_p and lin_o else ''} en lineal (mediana < 0,05). "
                           "El color del OIII va en no lineal, con la paleta y el OIII ya estirados (como en el vídeo): "
                           "estira primero.")
    if not 1.0 <= float(suavizar) <= 6.0:
        raise ValueError("suavizar entre 1 y 6 px (2–4 es lo normal).")
    z = M.zonas_objeto_cielo(p)
    cielo_px = z["cielo_px"]
    prep = OC.preparar(p, O, cielo_px, float(suavizar))
    if float(prep["zona"].mean()) < OC.TOPES["zona_min_pct"] / 100.0:
        return {"aviso": f"El OIII casi no tiene zona brillante ({_r(100 * float(prep['zona'].mean()), 2)} % de la imagen): "
                         "no hace falta realzar su color.", "oiii": nombre_o}
    cands = OC.lista(azul, cian)
    deltas = {n: (da, dg) for n, da, dg in cands}

    def medir(q):
        return {k: _r(v, 4) for k, v in OC.medir(p, q, prep, cielo_px).items()}

    lista = [(n, "oiii_color", {}, (lambda q, da=da, dg=dg: OC.hacer(q, prep, da, dg))) for n, da, dg in cands]
    r = H._comparar(ctx, d, "oiiicolor", lista, medir)
    for x in r["candidatos"]:
        base = next((n for n in deltas if x["metodo"].startswith(n)), None)
        x["d_azul"], x["d_verde"] = deltas.get(base, (0.0, 0.0))
        x["no_cumple"] = OC.no_cumple(x["metricas"], topes)
    mejor = OC.elegir(r["candidatos"])
    if mejor:
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: el que más sube sin romper los topes; b* −{mm.get('azul_ganado_lab')} en la zona "
                       f"de OIII, tono {mm.get('giro_tono_grados')}° girado, cielo {mm.get('cambio_cielo_pct')} %, fuga "
                       f"{mm.get('fuga_pct')} %. El color es interpretación: mira la galería.")
    else:
        r["recomendado"] = None
        r["motivo"] = "Ninguno sube el azul del OIII sin mover el cielo, fugarse fuera de la máscara, girar el tono o recortar."
    niv = prep["niveles"]
    r.update({"oiii": nombre_o, "suavizar_px": float(suavizar),
              "mascara": {"cielo_oiii": _r(niv["cielo_oiii"], 4), "base": _r(niv["base"], 4), "p99": _r(niv["p99"], 4)},
              "anclas_cielo_rgb": [_r(v, 4) for v in prep["cielos"]],
              "medianas_zona_rgb": [_r(v, 4) if v is not None else None for v in prep["medianas"]],
              "leyenda": OC.LEYENDA + " La vista NO ha cambiado: aplicarCandidato(id)."})
    if z["est_px"].mean() > 0.002:
        r["nota"] = "Mejor sobre la paleta sin estrellas: las estrellas brillantes en OIII también se azulan."
    return H._galeria(r, p, "diferencia")


# --- LRGB: luminancia real (filtro L) en un RGB, en no lineal -----------------------------------------------------
# 3 dic 2026, vídeo de Seti Astro «What the Heck Is Luminance Anyways?» y ayuda de Recombine Luminance de SASpro.
# Pesos de la luminancia: Rec.709 (estándar), Rec.601 (el antiguo 0,299/0,587/0,114), igual y los perfiles de sensor de
# SASpro (tabla de su ayuda, § 8.7). Con Rec.709 la luminancia calculada del RGB casi no cuenta el azul (0,07) y cuenta
# poco el rojo: al poner una L real, el cociente L/Y sube mucho donde el RGB es azul o rojo y esos colores se lavan.
PERFILES_LUMA = {"rec709": (0.2126, 0.7152, 0.0722), "rec601": (0.299, 0.587, 0.114), "rec2020": (0.2627, 0.6780, 0.0593),
                 "igual": (1 / 3, 1 / 3, 1 / 3)}
SENSORES_LUMA = {"IMX571": (0.2944, 0.5021, 0.2035), "IMX455": (0.2987, 0.5001, 0.2013),
                 "IMX585": (0.3431, 0.4822, 0.1747), "IMX224": (0.3402, 0.4765, 0.1833),
                 "IMX462": (0.3333, 0.4866, 0.1801)}
# Cámaras por texto de INSTRUME/CAMERA (en minúsculas) → sensor.
_CAMARA_SENSOR = (("2600", "IMX571"), ("268", "IMX571"), ("571", "IMX571"), ("6200", "IMX455"), ("600m", "IMX455"),
                  ("455", "IMX455"), ("585", "IMX585"), ("224", "IMX224"), ("seestar", "IMX462"), ("462", "IMX462"))


def _sensor_de(cab, sensor=None):
    """Sensor pedido o, si no, el de la cabecera (INSTRUME/CAMERA). Devuelve (nombre, pesos, de_donde)."""
    if sensor:
        s = str(sensor).upper().replace(" ", "")
        if s not in SENSORES_LUMA:
            raise ValueError(f"sensor desconocido: {sensor}. Conocidos: {', '.join(SENSORES_LUMA)}.")
        return s, SENSORES_LUMA[s], "pedido"
    txt = " ".join(str(cab.get(k) or "") for k in ("INSTRUME", "CAMERA", "CAMNAME")).lower()
    for clave, s in _CAMARA_SENSOR:
        if clave in txt:
            return s, SENSORES_LUMA[s], f"cabecera ({txt.strip()})"
    return "IMX571", SENSORES_LUMA["IMX571"], "por defecto (la cabecera no dice la cámara)"


def _luma(p, pesos):
    w = np.asarray(pesos, np.float32)
    return np.tensordot(w / w.sum(), p, axes=1).astype(np.float32)


def _saturar_hsv(p, a):
    """Saturación HSV × (1 + a) con el tono y el valor (máximo) intactos, como el «saturation boost» de SASpro."""
    if not a:
        return p
    v = p.max(axis=0)
    s = np.where(v > 1e-6, (v - p.min(axis=0)) / np.maximum(v, 1e-6), 0.0)
    s1 = np.clip(s * (1.0 + float(a)), 0, 1)
    k = np.where(s > 1e-6, s1 / np.maximum(s, 1e-6), 1.0)
    return np.clip(v[None] - (v[None] - p) * k[None], 0, 1).astype(np.float32)


def _croma_nr(p, sigma):
    """Reducción del ruido de color: desenfoque gaussiano de Cb y Cr (YCbCr BT.601) con Y intacta."""
    if not sigma:
        return p
    from scipy.ndimage import gaussian_filter
    r, g, b = p
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = gaussian_filter(-0.168736 * r - 0.331264 * g + 0.5 * b, float(sigma))
    cr = gaussian_filter(0.5 * r - 0.418688 * g - 0.081312 * b, float(sigma))
    return np.clip(np.stack([y + 1.402 * cr, y - 0.344136 * cb - 0.714136 * cr, y + 1.772 * cb]), 0, 1).astype(np.float32)


def _recombinar_l(p, L1, pesos, pedestal=0.05, fuerza=1.0, saturar=0.0, croma_nr=0.0):
    """L real en el RGB estirado, en el orden de SASpro: saturación → ruido de color → recombinar → mezcla. Recombinar:
    los canales y la L se suben por el pedestal, se escalan por L/Y (Y con los pesos del perfil) y se vuelve a bajar; el
    tono se conserva porque los tres canales llevan el mismo factor. Donde un canal pasaría de 1, se escala el píxel
    entero (como _con_luminancia) en vez de recortar el canal, que giraría el tono."""
    q = _croma_nr(_saturar_hsv(p, saturar), croma_nr)
    k = float(pedestal)
    qp, Lp = (q + k) / (1 + k), (L1 + k) / (1 + k)
    s = Lp / np.maximum(_luma(qp, pesos), 1e-6)
    out = (qp * s[None]) * (1 + k) - k
    mx = out.max(axis=0)
    out = np.where(mx > 1, out / np.maximum(mx, 1e-6), out)
    out = np.clip(out, 0, 1)
    f = float(fuerza)
    return ((1 - f) * p + f * out).astype(np.float32) if f < 1 else out.astype(np.float32)


def _igualar_niveles(L, Y, n=4):
    """La L llevada a la luminancia del RGB por niveles: misma mediana y misma dispersión (1,4826 · MAD)."""
    a, b = L[::n, ::n], Y[::n, ::n]
    ma, mb = float(np.median(a)), float(np.median(b))
    sa = 1.4826 * float(np.median(np.abs(a - ma)))
    sb = 1.4826 * float(np.median(np.abs(b - mb)))
    f = sb / max(sa, 1e-6)
    return np.clip(mb + (L - ma) * f, 0, 1).astype(np.float32), {"mediana": [_r(ma, 4), _r(mb, 4)], "factor": _r(f, 4)}


def _desplazamiento(a, b, lado=1024):
    """Desplazamiento (dy, dx) en px que hay que aplicar a b para llevarla sobre a: correlación de fase en el centro
    (paso alto), con el pico afinado por una parábola en cada eje."""
    h, w = a.shape
    n = min(lado, h, w)
    y0, x0 = (h - n) // 2, (w - n) // 2
    za, zb = a[y0:y0 + n, x0:x0 + n], b[y0:y0 + n, x0:x0 + n]
    za, zb = za - M.suave(za, 16), zb - M.suave(zb, 16)
    v = np.hanning(n).astype(np.float32)
    ven = v[:, None] * v[None, :]
    Fa, Fb = np.fft.fft2(za * ven), np.fft.fft2(zb * ven)
    R = Fa * np.conj(Fb)
    c = np.fft.ifft2(R / np.maximum(np.abs(R), 1e-12)).real
    py, px = np.unravel_index(int(np.argmax(c)), c.shape)

    def fino(m1, m0, p1):
        den = m1 - 2 * m0 + p1
        return 0.5 * (m1 - p1) / den if abs(den) > 1e-12 else 0.0
    dy = py + fino(c[(py - 1) % n, px], c[py, px], c[(py + 1) % n, px])
    dx = px + fino(c[py, (px - 1) % n], c[py, px], c[py, (px + 1) % n])
    dy = dy - n if dy > n / 2 else dy
    dx = dx - n if dx > n / 2 else dx
    return float(dy), float(dx)


def _l_de(ctx, l):
    """La L como (alto, ancho): vista abierta o fichero (sin abrir vista). Devuelve (L, nombre, doc o None)."""
    ruta = Path(str(l))
    if ruta.suffix and ruta.is_file():
        a, _, _ = _leer(ctx, ruta)
        return (a[0] if a.shape[0] == 1 else a.mean(axis=0)).astype(np.float32), ruta.name, None
    e = H._doc(ctx, l)
    a = H._p(e.image)
    return (a[0] if a.shape[0] == 1 else a.mean(axis=0)).astype(np.float32), H._nombre(e), e


def lrgbCandidatos(ctx, l, vista=None, sensor=None, alinear=True, recombinar_sas=True):
    """L real (filtro L) en un RGB, los dos YA ESTIRADOS (en lineal desatura y no se recupera: se niega). Comprueba el
    tamaño y el desplazamiento (lo corrige si es de menos de 20 px), iguala la L a la luminancia del RGB por niveles
    (mediana y dispersión) con los pesos de cada perfil y compara una rejilla de recombinaciones: perfil Rec.709, sensor
    e igual; fuerza 1,0 y 0,7; pedestal 0,05 y 0,10; reducción del ruido de color 0 y 1,5 px; saturación previa 0 y 0,3;
    más Recombine Luminance de SASpro (comando sin ventana: pesos del sensor y Rec.709). Mide el croma de los azules y de
    los rojos frente al RGB, el ruido de color del cielo, el detalle ganado y la SNR de la L. La vista no cambia:
    aplicarCandidato(id)."""
    d = H._doc(ctx, vista)
    p = H._p(d.image)
    if p.shape[0] != 3:
        raise RuntimeError("La vista tiene que ser el RGB en color (estirado).")
    L, nombre_l, e = _l_de(ctx, l)
    if e is d:
        raise ValueError("'l' y 'vista' son la misma vista.")
    if L.shape != p.shape[1:]:
        raise RuntimeError(f"La L mide {L.shape[1]}×{L.shape[0]} y el RGB {p.shape[2]}×{p.shape[1]}: alinéalas antes "
                           "(alinearMasters con los masters, o alinearPorEstrellas).")
    lin_rgb, lin_l = M.lineal(p[:, ::8, ::8]), M.lineal(L[None, ::8, ::8])
    if lin_rgb or lin_l:
        cual = " y ".join(x for x, s in (("el RGB", lin_rgb), ("la L", lin_l)) if s)
        raise RuntimeError(f"{cual[0].upper() + cual[1:]} está{'n' if lin_rgb and lin_l else ''} en lineal (mediana < "
                           "0,05). La L se recombina SIEMPRE en no lineal: en lineal el cociente L/Y desatura el color y "
                           "no se recupera. Calibra el color, estira los dos (mismo tipo de estirado) y vuelve a probar.")
    aviso = []
    Lm = M.lum(p)
    dy, dx = _desplazamiento(Lm, L)
    alineada = None
    if not alinear:
        # Quien llama asegura que ya están alineadas (p. ej. salen de alinearMasters): en capas sin estrellas de polvo
        # extenso la correlación de fase da desplazamientos falsos de decenas de px.
        if max(abs(dy), abs(dx)) > 0.5:
            aviso.append(f"Medido {dx:+.1f}, {dy:+.1f} px sin estrellas, ignorado (alinear=false): sin estrellas la "
                         "medida no es fiable; comprueba la alineación con las estrellas si dudas.")
    elif max(abs(dy), abs(dx)) > 0.5:
        if max(abs(dy), abs(dx)) > 20:
            raise RuntimeError(f"La L está desplazada {dx:+.1f}, {dy:+.1f} px respecto del RGB: alinéalas antes "
                               "(alinearMasters o alinearPorEstrellas).")
        from scipy.ndimage import shift as _shift
        L = np.clip(_shift(L, (dy, dx), order=1, mode="nearest"), 0, 1).astype(np.float32)
        alineada = [_r(dx, 2), _r(dy, 2)]
        aviso.append(f"La L venía desplazada {dx:+.1f}, {dy:+.1f} px: se ha movido (solo traslación). Si hay giro, "
                     "alinéalas antes.")
    cab = H._cabecera(d) or (H._cabecera(e) if e is not None else {})
    sen, w_sen, de_donde = _sensor_de(cab, sensor)
    perfiles = {"rec709": PERFILES_LUMA["rec709"], "sensor": w_sen, "igual": PERFILES_LUMA["igual"]}
    nombre_perfil = {"rec709": "Rec.709", "sensor": f"sensor {sen}", "igual": "igual"}
    Le, niveles = {}, {}
    for k_, w_ in perfiles.items():
        Le[k_], niveles[k_] = _igualar_niveles(L, _luma(p, w_))

    z = M.zonas_objeto_cielo(p)
    cielo_px, obj = z["cielo_px"], z["obj_px"]
    Ls = M.suave(Lm, 4)
    c0 = float(np.median(Lm[cielo_px])) if cielo_px.any() else float(np.percentile(Ls[::4, ::4], 5))
    sobre = (Ls > c0 + 0.04) & ~z["est_px"]
    dev = p - Lm[None]
    azul = sobre & (dev[2] > 0.015) & (p[2] >= p[0]) & (p[2] >= p[1])
    rojo = sobre & (dev[0] > 0.015) & (p[0] > 1.1 * p[1]) & (p[0] >= p[2])

    def sat_media(q, m):
        if m.sum() < 300:
            return None
        return float(M.saturacion(q[:, m][:, :, None]).mean())

    def ruido_color(q):
        if cielo_px.sum() < 1000:
            return None
        rg, bg = q[0] - q[1], q[2] - q[1]
        s = 0.0
        for c in (rg, bg):
            v = (c - M.suave(c, 16))[cielo_px][::3]
            s += (1.4826 * float(np.median(np.abs(v - np.median(v))))) ** 2
        return float(np.sqrt(s))

    def ruido_l(Lq):
        if cielo_px.sum() < 1000:
            return None
        v = (Lq - M.suave(Lq, 8))[cielo_px][::3]
        return 1.4826 * float(np.median(np.abs(v - np.median(v))))

    zona_det = obj if obj.sum() > 1000 else sobre
    def detalle(Lq):
        return float(np.mean(np.abs(M._caja(Lq, 1) - M._caja(Lq, 4))[zona_det])) if zona_det.sum() > 1000 else None

    sa0, sr0, rc0, rl0, de0 = sat_media(p, azul), sat_media(p, rojo), ruido_color(p), ruido_l(Lm), detalle(Lm)

    def snr(Lq):
        rl = ruido_l(Lq)
        if rl is None or not zona_det.any():
            return None
        return float(np.median(Lq[zona_det]) - np.median(Lq[cielo_px])) / max(rl, 1e-7)

    snr_rgb, snr_l = snr(Lm), snr(Le["igual"])

    def rel(a, b):
        return _r(a / b, 3) if a is not None and b else None

    def medir(q):
        Lq = M.lum(q)
        rl, de = ruido_l(Lq), detalle(Lq)
        return {"croma_azules_rel": rel(sat_media(q, azul), sa0), "croma_rojos_rel": rel(sat_media(q, rojo), sr0),
                "ruido_color_rel": rel(ruido_color(q), rc0), "ruido_lum_rel": rel(rl, rl0),
                "detalle_ganado_pct": _r(100 * (de / de0 - 1), 1) if de is not None and de0 else None,
                "detalle_sobre_ruido_pct": _r(100 * ((de / rl) / (de0 / rl0) - 1), 1)
                if None not in (de, de0, rl, rl0) and rl and rl0 else None,
                **M.recortes(q)}

    def hacer(perfil, fuerza, ped, nr, sat):
        def f(q, **_):
            return _recombinar_l(q, Le[perfil], perfiles[perfil], ped, fuerza, sat, nr)
        return f

    rejilla = [("rec709", 1.0, 0.05, 0.0, 0.0), ("sensor", 1.0, 0.05, 0.0, 0.0), ("igual", 1.0, 0.05, 0.0, 0.0),
               ("sensor", 0.7, 0.05, 0.0, 0.0), ("sensor", 1.0, 0.10, 0.0, 0.0), ("sensor", 1.0, 0.05, 1.5, 0.0),
               ("sensor", 1.0, 0.05, 0.0, 0.3), ("sensor", 1.0, 0.10, 1.5, 0.3), ("rec709", 1.0, 0.10, 1.5, 0.3)]
    lista = []
    for perfil, fz, ped, nr, sat in rejilla:
        txt = f"L {nombre_perfil[perfil]}, fuerza {fz:g}, pedestal {ped:g}"
        txt += f", ruido de color {nr:g} px" if nr else ""
        txt += f", saturación previa +{sat:g}" if sat else ""
        lista.append((txt, "lrgb", {"perfil": perfil, "fuerza": fz, "pedestal": ped, "croma_nr": nr, "saturar": sat},
                      hacer(perfil, fz, ped, nr, sat)))
    temps = []
    if recombinar_sas:
        # Recombine Luminance de SASpro sin ventana: necesita la L como vista abierta. Se abre una temporal por perfil con
        # la L igualada a la luminancia de ese perfil (la misma que usan los propios) y se cierran al acabar.
        try:
            m0 = {k: v for k, v in dict(H._meta(d)).items() if k not in ("file_path", "original_header", "fits_header")}
            for perfil, preset, txt in (("sensor", {"weights": list(w_sen)}, f"pesos del sensor {sen}"),
                                        ("rec709", {"method": "rec709"}, "Rec.709")):
                t = f"{H._nombre(d)}_L_{perfil}_lrgb_tmp"
                m = dict(m0, display_name=t, mono=True)
                nuevo = ctx.open_new_document(np.ascontiguousarray(Le[perfil]), metadata=m, name=t)
                t = H._nombre(H._base(nuevo)) if nuevo is not None else t
                temps.append(t)
                lista.append((f"Recombine Luminance de SASpro, {txt}", "recombine_luminance",
                              dict(preset, source_title=t, blend=1.0)))
        except Exception as ex:
            aviso.append(f"No se ha podido preparar Recombine Luminance de SASpro: {ex}")
    try:
        r = H._comparar(ctx, d, "lrgb", lista, medir)
    finally:
        for t in temps:
            try:
                H.cerrarVista(ctx, t, sin_guardar=True)
            except Exception as ex:
                aviso.append(f"No se ha podido cerrar la vista temporal {t}: ciérrala a mano ({ex}).")
        if temps:
            try:
                ctx.activate_view(H._nombre(d))          # las temporales se abrieron como activas
            except Exception:
                pass
    r.update({"l": nombre_l, "sensor": {"nombre": sen, "pesos": list(w_sen), "de_donde": de_donde},
              "niveles_l": niveles, "desplazamiento_corregido_px": alineada,
              "snr_l": _r(snr_l, 1), "snr_rgb": _r(snr_rgb, 1),
              "snr_l_frente_rgb": _r(snr_l / snr_rgb, 2) if snr_l and snr_rgb else None,
              "zona_azul_pct": _r(100.0 * float(azul.mean()), 2), "zona_roja_pct": _r(100.0 * float(rojo.mean()), 2)})
    if snr_l and snr_rgb and snr_l < snr_rgb:
        aviso.append(f"La L tiene menos SNR que la luminancia del RGB ({snr_l:.1f} frente a {snr_rgb:.1f}): no aporta; "
                     "mejor seguir sin L o con más tiempo de L.")
    for x in r["candidatos"]:
        m, fal = x["metricas"], []
        for clave, nombre_ in (("croma_azules_rel", "los azules"), ("croma_rojos_rel", "los rojos")):
            if m[clave] is not None and m[clave] < 0.85:
                fal.append(f"{nombre_} se desaturan (croma × {m[clave]} < 0,85: perfil del sensor o saturación previa)")
        if m["ruido_color_rel"] is not None and m["ruido_color_rel"] > 1.15:
            fal.append(f"ruido de color del cielo × {m['ruido_color_rel']} > 1,15 (pedestal 0,1 o ruido de color 1,5 px)")
        if (m["altos_pct"] or 0) > 0.5:
            fal.append(f"{m['altos_pct']} % de píxeles a 1")
        x["no_cumple"] = fal
    ok = [x for x in r["candidatos"] if not x["no_cumple"] and (x["metricas"]["detalle_sobre_ruido_pct"] or 0) > 0]

    def nota(x):
        m = x["metricas"]
        cro = min(v for v in (m["croma_azules_rel"], m["croma_rojos_rel"], 1.0) if v is not None)
        return ((m["detalle_sobre_ruido_pct"] or 0) / 100.0 + 1.0 * min(cro, 1.0)
                - 1.0 * max((m["ruido_color_rel"] or 1) - 1, 0) - 0.5 * max(cro - 1.15, 0))
    if ok:
        mejor = max(ok, key=nota)
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: detalle/ruido {mm['detalle_sobre_ruido_pct']:+} % frente al RGB, croma de los "
                       f"azules × {mm['croma_azules_rel']} y de los rojos × {mm['croma_rojos_rel']}, ruido de color del "
                       f"cielo × {mm['ruido_color_rel']}.")
    else:
        r["recomendado"] = None
        r["motivo"] = ("Ninguno gana detalle sin desaturar o sin ruido de color: revisa que la L y el RGB tengan un estirado "
                       "parecido, o sigue sin L.")
    if aviso:
        r["avisos"] = aviso
    r["leyenda"] = ("croma_azules_rel / croma_rojos_rel: saturación HSV media de las zonas azules (reflexión) y rojas (Hα) "
                    "del RGB, después / antes (< 1 = se lava). ruido_color_rel: ruido de R−G y B−G en el cielo, después / "
                    "antes. detalle_ganado_pct: energía de 1–4 px en el objeto frente al RGB; detalle_sobre_ruido_pct: la "
                    "misma, dividida por el ruido de la luminancia del cielo. snr_l / snr_rgb: (objeto − cielo) / ruido de "
                    "la L igualada y de la luminancia del RGB. La vista NO ha cambiado: aplicarCandidato(id).")
    return H._galeria(r, p, "diferencia")


LISTA_MULTICAPA = {"alinearMasters": alinearMasters, "revisarRecorte": revisarRecorte,
                   "medirContinuo": medirContinuo, "restarContinuo": restarContinuo,
                   "desmezclarDualBand": desmezclarDualBand,
                   "combinarCandidatos": combinarCandidatos, "combinarEstiradoCandidatos": combinarEstiradoCandidatos, "combinarRGB": combinarRGB, "unirCapas": unirCapas,
                   "paletasCandidatos": paletasCandidatos, "componerHDR": componerHDR,
                   "haLuminanciaCandidatos": haLuminanciaCandidatos, "oiiiColorCandidatos": oiiiColorCandidatos,
                   "lrgbCandidatos": lrgbCandidatos}
