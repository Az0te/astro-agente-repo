# SirilAstroPilot — varios masters del mismo objeto: alinearlos, separar un dual band y combinar con el RGB.
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# alinearMasters: registra varios masters (de noches o filtros distintos) contra el primero con los comandos de
#   secuencia de Siril (convert, setref, register, seqapplyreg -framing=min) y deja copias alineadas y recortadas a la
#   zona común en la carpeta pedida. Los ficheros del usuario no se tocan.
# desmezclarDualBand: de un master OSC con filtro dual band (Hα + OIII), capa Hα = canal rojo y capa OIII = media de
#   verde y azul (los dos ven OIII en una matriz Bayer), en lineal, como ficheros FITS mono.
# combinarCandidatos: sobre el RGB lineal cargado, compara formas de añadir la banda estrecha (sumar el exceso de Hα al
#   rojo, y opcionalmente el de OIII al azul y al verde) con varias intensidades; mide el contraste ganado en la
#   nebulosa, el ruido y la dominante del cielo y el cambio de color de las estrellas; recomienda. Patrón de candidatos
#   de pasos.py: la imagen no cambia hasta aplicarCandidato(id).

import re
import shutil
import time
from pathlib import Path

import numpy as np

import herramientas as H
import pasos as P

ALINEADO = H.DATOS / "alineado"
_r = H._r


def _a_crudo(q, info, crudo):
    """Pantalla (fila 0 arriba) → array de Siril con el tipo y la forma del original."""
    x = q if info["top_down"] else q[:, ::-1, :]
    return P._a_siril(np.clip(x, 0, 1), crudo.dtype).reshape(crudo.shape)


def _transformaciones(ruta_seq):
    """Matriz de registro (líneas «R… H a b c d e f g h i») de cada imagen: desplazamiento y giro respecto a la referencia."""
    out = []
    for linea in Path(ruta_seq).read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"R\d+\s+(?:\S+\s+){6}H\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)", linea)
        if m:
            a, b, c, d, e, f = (float(x) for x in m.groups())
            out.append({"dx_px": _r(c, 1), "dy_px": _r(f, 1), "giro_grados": _r(float(np.degrees(np.arctan2(d, a))), 2),
                        "escala": _r(float(np.hypot(a, d)), 4)})
    return out


def _mascara_datos(L, b=8):
    """True donde hay datos. Sin datos = bloques b×b planos (sin ruido: relleno constante del apilado o del registro), por
    debajo de media mediana y conectados con el borde. Así no cuentan las nebulosas oscuras (tienen ruido), los núcleos
    saturados (planos pero altos) ni manchas interiores. 11 nov 2026: con «< 2 % de la mediana» no se veía el relleno de
    un apilado (un valor bajo pero no 0) y con «< 25 %» se marcaban nebulosas oscuras del interior."""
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
    for _ in range(hb + wb):                           # crecer desde el borde por bloques vacíos contiguos
        n = c.copy()
        n[1:] |= c[:-1]; n[:-1] |= c[1:]; n[:, 1:] |= c[:, :-1]; n[:, :-1] |= c[:, 1:]
        n &= vacio
        if (n == c).all():
            break
        c = n
    datos = np.ones((H_, W_), bool)
    datos[:hb * b, :wb * b] = ~np.kron(c, np.ones((b, b), bool))
    return datos


def _cobertura_comun(arrs, rect, umbral=1.25, minimo=0.7):
    """Franjas de los bordes con menos subs (P._cobertura_ruido) dentro de rect, lo peor de cada lado en todos los masters
    y canales; None si el recorte dejaría menos del 'minimo' del rectángulo (entonces, revisarRecorte)."""
    x0, y0, x1, y1 = rect
    lados = {"izquierda": 0, "derecha": 0, "arriba": 0, "abajo": 0}
    for p in arrs:
        sub = p[:, y0:y1, x0:x1]
        for i in range(sub.shape[0]):
            for k, v in P._cobertura_ruido(sub[i], umbral=umbral).items():
                if k in lados:
                    lados[k] = max(lados[k], int(v))
    if (x1 - x0 - lados["izquierda"] - lados["derecha"]) < minimo * (x1 - x0) or \
            (y1 - y0 - lados["arriba"] - lados["abajo"]) < minimo * (y1 - y0):
        return None
    return lados


def _fino_comun(arrs, rect):
    """Tercer cuadrado (debil.borde_fino): lo peor de cada lado en todos los masters, dentro de rect (filas como en arrs)."""
    import debil
    x0, y0, x1, y1 = rect
    lados = {"izquierda": 0, "derecha": 0, "arriba": 0, "abajo": 0}
    for p in arrs:
        for k, v in debil.borde_fino(p[:, y0:y1, x0:x1]).items():
            lados[k] = max(lados[k], int(v))
    return lados


def alinearMasters(siril, ficheros, carpeta=None, referencia=1):
    """Paso 5 lineal: alinea los masters contra el de 'referencia' (1 = el primero) y los recorta a la zona común con
    datos en todos, verificada en tres cuadrados: 1) rectángulo con datos, 2) sin las franjas con menos subs (más ruido),
    3) sin el borde fino que se aparta del cielo de dentro (debil.borde_fino), y 8 px de margen."""
    if isinstance(ficheros, str):
        ficheros = [x.strip() for x in ficheros.split(";") if x.strip()]
    fs = [H._ruta(f, "ficheros") for f in ficheros]
    if len(fs) < 2:
        raise ValueError("alinearMasters necesita al menos dos ficheros.")
    for f in fs:
        if not f.is_file():
            raise H.no_existe(f)
    destino = H._ruta(carpeta, "carpeta") if carpeta else fs[0].parent / "alineados"
    destino.mkdir(parents=True, exist_ok=True)
    trabajo = ALINEADO / time.strftime("%Y%m%d_%H%M%S")
    ent, proc = trabajo / "entrada", trabajo / "proc"
    ent.mkdir(parents=True, exist_ok=True)
    proc.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    for i, f in enumerate(fs, 1):                      # FITS de trabajo m_0000N (XISF leídos con lectura propia)
        siril.cmd("load", H._arg_cmd(H.ruta_legible(f)[0]))
        siril.cmd("save", H._arg_cmd(ent / f"m_{i:05d}"))
    siril.cmd("cd", H._arg_cmd(ent))
    siril.cmd("convert", "m", "-out=../proc")
    siril.cmd("cd", H._arg_cmd(proc))
    siril.cmd("setref", "m", str(int(referencia)))
    siril.cmd("register", "m")
    siril.cmd("seqapplyreg", "m", "-framing=min")
    hechos = sorted(proc.glob("r_m_*.fit*"))
    if len(hechos) != len(fs):
        raise RuntimeError(f"Sólo se alinearon {len(hechos)} de {len(fs)} masters: alguno no tiene estrellas suficientes en "
                           "común con la referencia. Mira el registro de Siril.")
    salidas = []
    for f, h in zip(fs, hechos):
        dst = destino / f"{f.stem}_alin.fit"
        k = 2
        while dst.exists():
            dst = destino / f"{f.stem}_alin_{k}.fit"
            k += 1
        shutil.copy2(h, dst)
        salidas.append(str(dst))
    try:
        from apilado import _fichero_seq
        tr = _transformaciones(_fichero_seq(proc, "m"))
    except Exception:
        tr = []
    # Recorte común con datos en TODOS: seqapplyreg deja el marco común, pero cada master puede traer sus propias cuñas
    # de apilado (11 nov 2026: el RGB tenía 84/36/32/120 px sin datos y el dual band 8; quedaban dentro y el gradiente las
    # detectaba). Máscara de datos de cada uno, intersección, rectángulo sin cuñas y mismo recorte para todos.
    siril.cmd("load", H._arg_cmd(Path(salidas[0])))
    info0 = H._info(siril)
    datos, cabeceras, arrs = None, [], []
    for s in salidas:
        siril.cmd("load", H._arg_cmd(Path(s)))
        cabeceras.append(siril.get_image_fits_header() or "")
        a = P._leer_fichero(siril, Path(s), info0)
        arrs.append(a)
        m = _mascara_datos(a.mean(axis=0))
        datos = m if datos is None else (datos & m)
    x0, y0, x1, y1 = P._rect_con_datos(datos, info0["ancho"], info0["alto"])
    # Franjas de los bordes con menos subs (más ruido), lo peor de cada lado en todos (M31, 17 dic 2026: en SASpro Qwen4
    # alineó los originales tras revisarRecorte y las franjas del drizzle salieron azules y oscuras en la final).
    verif = {"1_rect_con_datos": [x0, y0, x1, y1]}
    cob = _cobertura_comun(arrs, (x0, y0, x1, y1))
    if cob:
        x0, y0, x1, y1 = x0 + cob["izquierda"], y0 + cob["arriba"], x1 - cob["derecha"], y1 - cob["abajo"]
    verif["2_franjas_pocos_subs_px"] = cob or "no medidas (dejarían < 70 %): revisarRecorte"
    fino = _fino_comun(arrs, (x0, y0, x1, y1))
    verif["3_borde_fino_px"] = fino
    m = {k: (cob.get(k, 0) if cob else 0) + fino[k] for k in fino}
    m = {k: (8 if v else 0) for k, v in m.items()}            # _rect_con_datos ya deja 8 px; otros 8 tras recortar más
    x0, y0, x1, y1 = (x0 + fino["izquierda"] + m["izquierda"], y0 + fino["arriba"] + m["arriba"],
                      x1 - fino["derecha"] - m["derecha"], y1 - fino["abajo"] - m["abajo"])
    if (x1 - x0) < info0["ancho"] * 0.5 or (y1 - y0) < info0["alto"] * 0.5:
        raise RuntimeError(f"La zona común con datos es menor que la mitad ({x1 - x0}×{y1 - y0}): ¿están bien alineados?")
    for s, a, cab in zip(salidas, arrs, cabeceras):
        rec = np.ascontiguousarray(a[:, y0:y1, x0:x1], dtype=np.float32)
        siril.save_image_file(rec if rec.shape[0] > 1 else rec[0], cab, str(s))
    siril.cmd("load", H._arg_cmd(Path(salidas[0])))
    # Los originales ya tienen su versión alineada: dejan de contar como «masters abiertos sin alinear» (IC 1396, 14 nov
    # 2026: el RGB abierto para analizarlo frenaba el gradiente de las capas unidas después de alinear).
    for f in fs:
        for k in [k for k, v in H.MASTERS_ABIERTOS.items() if H._clave(v) == H._clave(f) or k == H._clave(f)]:
            H.MASTERS_ABIERTOS.pop(k, None)
    info = H._info(siril)
    if (info["ancho"], info["alto"]) != (x1 - x0, y1 - y0):
        raise RuntimeError(f"El recorte común no se aplicó ({info['ancho']}×{info['alto']} en vez de {x1 - x0}×{y1 - y0}).")
    try:
        import ruta as _ruta
        ruta_p10 = _ruta.calcular(fs)
    except Exception as e:
        ruta_p10 = {"ruta": None, "error": str(e)}
    _anotar_alineados(salidas, ruta_p10)
    return {"alineados": salidas, "ruta_paso10": ruta_p10, "referencia": str(fs[int(referencia) - 1]), "transformaciones": tr,
            "recorte_comun": {"rect_en_el_alineado": [x0, y0, x1, y1], "quita_px": {"izquierda": x0, "arriba": y0,
                              "derecha": info0["ancho"] - x1, "abajo": info0["alto"] - y1}},
            "tam_comun": [info["ancho"], info["alto"]], "segundos": _r(time.perf_counter() - t0, 1),
            "verificacion_bordes": verif,
            "nota": "Alineados y recortados todos al mismo rectángulo con datos en todos (sin cuñas): no hace falta "
                    "recortarBordes en ninguno. Queda cargado el primero. Sigue con cada master por su fase lineal; el dual "
                    "band, separado con desmezclarDualBand."}


# Respuesta de cada canal del IMX571 (ASI2600MC) a cada raya, la misma que SetiAstroPilot y el dosier de PixInsight de
# IC 1396 (emulando DBXtract). Con dos rayas por filtro y tres canales se separan por mínimos cuadrados (pseudoinversa).
RESPUESTA_IMX571 = {"Ha": (0.80, 0.11, 0.04), "OIII": (0.04, 0.93, 0.50), "SII": (0.74, 0.13, 0.05),
                    "Hb": (0.01, 0.67, 0.70)}
FILTROS_DUAL = [(("s2hb", "shb", "siihb", "s2-hb"), ("SII", "Hb")),
                (("s2o3", "so3", "siioiii", "s2-o3"), ("SII", "OIII")),
                (("hao3", "ha-o3", "haoiii", "l-extreme", "l-enhance", "alp-t", "dual"), ("Ha", "OIII"))]


def _rayas_del_filtro(texto):
    t = (texto or "").lower().replace(" ", "").replace("_", "").replace("/", "").replace("-", "")
    for claves, rayas in FILTROS_DUAL:
        if any(k.replace("-", "") in t for k in claves):
            return rayas
    return None


def _fondo_por_canal(p):
    """Percentil 0,2 de cada canal en binning 16×16: fondo que se resta antes de separar las rayas."""
    c, h, w = p.shape
    h16, w16 = h // 16 * 16, w // 16 * 16
    b = p[:, :h16, :w16].reshape(c, h16 // 16, 16, w16 // 16, 16).mean(axis=(2, 4))
    return [float(np.percentile(b[i], 0.2)) for i in range(c)]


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



def _cruce_dbx(capas):
    """Correlación (binado 8×, sin lo más brillante) entre las dos capas tras quitar el cielo, como en SetiAstroPilot:
    entre dos separaciones de la MISMA imagen, más correlación = más mezcla que quedó sin separar."""
    bs = []
    for _, c in capas:
        h, w = c.shape[0] // 8 * 8, c.shape[1] // 8 * 8
        bs.append(np.median(c[:h, :w].reshape(h // 8, 8, w // 8, 8), axis=(1, 3)))
    a, b = bs
    ok = (a < np.percentile(a, 99.0)) & (b < np.percentile(b, 99.0))
    a, b = a[ok] - np.median(a[ok]), b[ok] - np.median(b[ok])
    return _r(float(np.corrcoef(a, b)[0, 1]), 3)


def _extraer_cfa(siril, info, fichero, carpeta, nombre, previa, crudo_previo, huella_previa):
    """Master CFA sin debayer (1 canal con BAYERPAT): extract_HaOIII de Siril, que saca Hα de los píxeles rojos y OIII de los
    verdes y azules sin interpolar (27 nov 2026, Rafael). Sale a la resolución de la capa Hα (la mitad), con -resample=ha.
    Los masters debayerizados (los de WBPP o Siril con debayer) siguen por mínimos cuadrados."""
    wd = Path(siril.get_siril_wd())
    t0 = time.time() - 2
    siril.cmd("extract_HaOIII", "-resample=ha")
    nuevos = {}
    for raya, patron in (("Ha", "Ha_*"), ("OIII", "OIII_*")):
        fs = [f for f in wd.glob(patron) if f.suffix.lower() in (".fit", ".fits", ".fts") and f.stat().st_mtime >= t0]
        if not fs:
            raise RuntimeError(f"extract_HaOIII no ha escrito {patron} en {wd}: mira registro.")
        nuevos[raya] = max(fs, key=lambda f: f.stat().st_mtime)
    base = Path(fichero).stem if fichero else (nombre or Path(info.get("fichero") or "dualband").stem)
    destino = H._ruta(carpeta, "carpeta") if carpeta else (Path(fichero).parent if fichero else H.DATOS / "capas")
    destino.mkdir(parents=True, exist_ok=True)
    out = {}
    for raya, f in nuevos.items():
        ruta = destino / f"{base}_{raya}{f.suffix}"
        k = 2
        while ruta.exists():
            ruta = destino / f"{base}_{raya}_{k}{f.suffix}"
            k += 1
        shutil.move(str(f), str(ruta))
        H.GUARDADOS.add(H._clave(ruta))
        out[raya] = {"fichero": str(ruta)}
        _anotar_origen(ruta, [fichero or info.get("fichero")])
    if previa:
        siril.cmd("load", H._arg_cmd(Path(previa)))
    return {"metodo": "extract_HaOIII de Siril (master CFA, sin interpolar; a la resolución de Hα)", "capas": out,
            "nota": "Las capas son la mitad de grandes que un master debayerizado: alinéalas (alinearMasters) antes de "
                    "combinarlas con un RGB."}


def desmezclarDualBand(siril, fichero=None, carpeta=None, nombre=None, filtro=None, quitar_patron=True, metodo="comparar",
                       sensor="IMX571"):
    """Paso 7 lineal: separa las dos rayas de un master OSC dual band (HaO3 → Hα y OIII; S2Hb → SII y Hβ; S2O3 → SII y
    OIII), en lineal, como FITS mono. Con el filtro reconocido (nombre, FILTER o 'filtro'), por mínimos cuadrados con la
    respuesta del IMX571 tras restar el fondo de cada canal (como DBXtract); si no, Hα = rojo y OIII = (verde + azul)/2.
    Con 'fichero', al terminar vuelve a dejar cargada la imagen que había (11 nov 2026: dejaba cargado el dual band, el
    modelo creyó que seguía el RGB y le hizo gradiente, astrometría, color y estirado al dual band).
    metodo 'imx571': sólo mínimos cuadrados; 'dbxtract': sólo la fórmula de DBXtract 1.7 de Raúl Hussein (reescrita;
    pedestal = moda, escalas empíricas, perfil de 'sensor'), capas <base>_<raya>_dbx; 'comparar' (por defecto): las dos,
    con sus medidas y una recomendación (DBXtract sólo si su capa débil sale ≥ 10 % mejor sin más mezcla entre capas)."""
    metodo = str(metodo or "comparar").lower().replace("-", "").replace(" ", "")
    if metodo not in ("imx571", "dbxtract", "comparar"):
        raise ValueError("metodo: 'imx571', 'dbxtract' o 'comparar'.")
    previa, crudo_previo, huella_previa = None, None, None
    if fichero:
        try:
            previa = siril.get_image_filename()
            crudo_previo = P._crudo(siril)
            huella_previa = P._huella(crudo_previo)
        except Exception:
            previa = None
        siril.cmd("load", H._arg_cmd(H._ruta(fichero, "fichero")))
    if fichero and recorte_revisado(str(H._ruta(fichero, "fichero"))) is False:
        if previa:
            siril.cmd("load", H._arg_cmd(Path(previa)))
        raise RuntimeError("Este dual band viene de masters alineados sin revisarRecorte: haz antes revisarRecorte(ficheros de los alineados) y desmezcla el *_rec.fit. Si separas antes, las capas quedan con las franjas de borde y hay que recortarlas a mano igual que el RGB (IC 405, 19 nov 2026).")
    info = H._info(siril)
    if info["canales"] == 1 and re.search(r"BAYERPAT\s*=", siril.get_image_fits_header() or ""):
        return _extraer_cfa(siril, info, fichero, carpeta, nombre, previa, crudo_previo, huella_previa)
    if info["canales"] != 3:
        raise RuntimeError("desmezclarDualBand necesita el master dual band en color (3 canales) o un master CFA sin "
                           "debayer (1 canal con BAYERPAT).")
    crudo = P._crudo(siril)
    p = P._de_siril(crudo)                             # orden de filas de Siril: se guarda igual
    if not P._lineal(P._pantalla(crudo, info)):
        raise RuntimeError("El dual band parece estirado: se separa en lineal (Paso 7, antes del gradiente y del color).")
    cab = siril.get_image_fits_header() or ""
    mf = re.search(r"FILTER\s*=\s*'([^']*)'", cab)
    rayas = _rayas_del_filtro(filtro or f"{Path(fichero or info.get('fichero') or '').stem} {mf.group(1) if mf else ''}")
    juegos = []
    if rayas is None:
        capas = (("Ha", p[0].astype(np.float32)), ("OIII", (0.5 * (p[1] + p[2])).astype(np.float32)))
        txt = "Hα = rojo; OIII = (verde + azul) / 2 (filtro no reconocido: pasa filtro='HaO3', 'S2Hb' o 'S2O3')"
        juegos.append(("imx571", "", capas, txt))
    else:
        A = np.array([RESPUESTA_IMX571[x] for x in rayas], dtype=np.float64).T
        Pi = np.linalg.pinv(A)
        q = p - np.array(_fondo_por_canal(p), dtype=np.float32)[:, None, None]
        capas = []
        for i, raya in enumerate(rayas):
            c = Pi[i, 0] * q[0] + Pi[i, 1] * q[1] + Pi[i, 2] * q[2]
            c = c - float(np.percentile(c[::8, ::8], 0.1)) + 1e-4
            capas.append((raya, np.clip(c, 0, 1).astype(np.float32)))
        txt = "mínimos cuadrados con la respuesta del IMX571 (" + "; ".join(
            f"{x} = " + " ".join(f"{Pi[i, j]:+.4f}·{'RGB'[j]}" for j in range(3)) for i, x in enumerate(rayas)) + ")"
        if metodo in ("imx571", "comparar"):
            juegos.append(("imx571", "", capas, txt))
        if metodo in ("dbxtract", "comparar"):
            try:
                capas_d, txt_d = _capas_dbxtract(p, rayas, sensor)
                juegos.append(("dbxtract", "_dbx", capas_d, txt_d))
            except Exception as e:
                if metodo == "dbxtract":
                    raise
                juegos.append(("dbxtract", None, str(e), None))
    if metodo == "dbxtract" and rayas is None:
        raise ValueError("DBXtract necesita saber el filtro (filtro='HaO3', 'S2O3' o 'S2Hb').")
    base = Path(fichero).stem if fichero else (nombre or "dualband")
    destino = H._ruta(carpeta, "carpeta") if carpeta else (Path(fichero).parent if fichero else H.DATOS / "capas")
    destino.mkdir(parents=True, exist_ok=True)
    res = {}
    for clave, sufijo, capas, txt in juegos:
        if sufijo is None:
            res[clave] = {"error": capas}
            continue
        if quitar_patron:                  # malla de 2 px de la matriz Bayer (se ve tras un denoise fuerte; 15 nov 2026)
            limpias, pct = [], []
            for etiqueta, capa in capas:
                pt = P._patron_2px(capa)
                hp = capa - P._caja(capa, 1)
                pct.append(f"{etiqueta} {_r(100.0 * float(np.std(pt[::3, ::3])) / max(float(np.std(hp[::3, ::3])), 1e-12), 2)} %")
                limpias.append((etiqueta, np.clip(capa - pt, 0, 1).astype(np.float32)))
            capas = limpias
            txt += "; quitado el patrón fijo de 2 px de la matriz Bayer (" + ", ".join(pct) + " de la escala fina)"
        out = {}
        for etiqueta, capa in capas:
            ruta = destino / f"{base}_{etiqueta}{sufijo}.fit"
            k = 2
            while ruta.exists():
                ruta = destino / f"{base}_{etiqueta}{sufijo}_{k}.fit"
                k += 1
            siril.save_image_file(capa, cab, str(ruta))
            H.GUARDADOS.add(H._clave(ruta))             # capa de un master, no otro master (freno del Paso 5)
            c = P._cielo(capa[np.newaxis])
            ruido = c["ruido_rel"] * c["cielo"]
            senal = float(np.percentile(capa[::3, ::3], 99.5)) - c["cielo"]
            out[etiqueta] = {"fichero": str(ruta), "cielo": c["cielo"], "ruido": _r(ruido, 6),
                             "senal_p995_en_ruidos": _r(senal / max(ruido, 1e-9), 1)}
            _anotar_origen(ruta, [fichero or info.get("fichero")])
        res[clave] = {"capas": out, "metodo": txt, "cruce_entre_capas": _cruce_dbx(capas)}
    cargada = H._info(siril).get("fichero")
    if previa and Path(previa).is_file():
        siril.cmd("load", H._arg_cmd(Path(previa)))
        if crudo_previo is not None and P._huella(P._crudo(siril)) != huella_previa:
            P._restaurar(siril, crudo_previo)              # tenía cambios sin guardar: se reponen
        cargada = previa
    comparado = {}
    if len(res) > 1:
        im, dbx = res["imx571"], res["dbxtract"]
        if "error" in dbx:
            rec, por = "imx571", "DBXtract no se ha podido usar: " + dbx["error"]
        else:
            s_i = min(v["senal_p995_en_ruidos"] for v in im["capas"].values())
            s_d = min(v["senal_p995_en_ruidos"] for v in dbx["capas"].values())
            if s_d >= 1.1 * s_i and dbx["cruce_entre_capas"] <= im["cruce_entre_capas"] + 0.05:
                rec = "dbxtract"
                por = (f"DBXtract: capa débil {s_d} frente a {s_i} ruidos (≥ 10 % mejor) y correlación entre capas "
                       f"{dbx['cruce_entre_capas']} frente a {im['cruce_entre_capas']}")
            else:
                rec = "imx571"
                por = (f"mínimos cuadrados: DBXtract no mejora lo bastante (capa débil {s_d} frente a {s_i} ruidos, "
                       f"correlación {dbx['cruce_entre_capas']} frente a {im['cruce_entre_capas']})")
        comparado = {"candidatos": {k: v for k, v in res.items()}, "recomendado": rec, "motivo": por,
                     "leyenda": "senal_p995_en_ruidos: percentil 99,5 menos el cielo, en ruidos del cielo (manda la capa "
                                "débil). cruce_entre_capas: correlación entre las dos capas (binado 8×, sin lo más "
                                "brillante); más alta = más mezcla sin separar. Mira la capa débil de los dos a 1:1 y "
                                "sigue con las del método elegido (las _dbx son de DBXtract)."}
        elegido = res[rec]
    else:
        elegido = next(iter(res.values()))
        if "error" in elegido:
            raise RuntimeError(elegido["error"])
    return {"capas": elegido["capas"], "metodo": elegido["metodo"], **comparado,
            "imagen_cargada": cargada,
            "nota": f"Queda cargada: {Path(cargada).name if cargada else '¿?'}. Capas lineales: cada una sigue la fase "
                    "lineal (gradiente, ruido suave) abriéndola con abrirImagen. Con varios dual band, las capas de la misma "
                    "raya se juntan con unirCapas. Para combinar con el RGB: combinarCandidatos(ha, oiii) con el RGB lineal "
                    "cargado y ya calibrado de color; para una paleta, paletasCandidatos con todas las rayas."}


# --- revisión del recorte: obligatoria antes del gradiente (igual que SetiAstroPilot) ---------------------------
# Rafael (16 nov 2026): «hay que checkear bien los recortes antes de seguir con los gradientes». IC 1396: franjas de
# cobertura parcial (más ruido, menos subs) de hasta 128 px; el gradiente se ajustaba mal y la esquina salió cian.

def _esquinas_jpg(p, ruta, lado=256):
    from PIL import Image
    q = p
    if P._lineal(p[:, ::8, ::8]):
        med = np.median(p[:, ::8, ::8], axis=(1, 2), keepdims=True)
        mad = np.median(np.abs(p[:, ::8, ::8] - med), axis=(1, 2), keepdims=True) * 1.4826
        q = np.clip((p - (med - 2.8 * mad)) / np.maximum(12 * mad, 1e-9), 0, 1)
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


def revisarRecorte(siril, ficheros, carpeta=None, aplicar=True, margen=8, umbral_ruido=1.25):
    """Paso 5b lineal (OBLIGATORIO antes del gradiente): revisa los bordes de los masters alineados (cobertura por el
    ruido en cada canal, franjas de 8/32/64 px frente al interior, mosaico de esquinas), propone el recorte común (lo
    peor de cada lado + margen) y, con aplicar, guarda <nombre>_rec.fit recortados igual. La imagen cargada no cambia.
    Igual que revisarRecorte de SetiAstroPilot."""
    if isinstance(ficheros, str):
        ficheros = [x.strip() for x in ficheros.split(";") if x.strip()]
    fs = [H._ruta(f, "ficheros") for f in ficheros]
    previa = None
    try:
        previa = siril.get_image_filename()
    except Exception:
        pass
    if not previa:
        siril.cmd("load", H._arg_cmd(H.ruta_legible(fs[0])[0]))
    info = H._info(siril)
    lados = {"izquierda": 0, "derecha": 0, "arriba": 0, "abajo": 0}
    datos, por_fichero, forma = [], {}, None
    for f in fs:
        d = P._leer_fichero(siril, H.ruta_legible(f)[0], info)          # orden de filas de Siril
        disp = d if info["top_down"] else d[:, ::-1, :]                    # fila 0 arriba
        if forma is None:
            forma = disp.shape[1:]
        elif disp.shape[1:] != forma:
            raise RuntimeError(f"{f.name} mide {disp.shape[2]}×{disp.shape[1]} y el primero {forma[1]}×{forma[0]}: alinéalos antes.")
        cob = {}
        for i in range(disp.shape[0]):
            for k, v in P._cobertura_ruido(disp[i], umbral=umbral_ruido).items():
                cob[k] = max(cob.get(k, 0), v)
        for k in lados:
            lados[k] = max(lados[k], cob[k])
        por_fichero[f.name] = {"cobertura_ruido_px": cob, "franjas_antes": P._franjas_borde(disp)}
        try:
            cab = siril.load_image_from_file(str(H.ruta_legible(f)[0])).header or ""
        except Exception:
            cab = ""
        datos.append((f, d, disp, cab))
    h, w = forma
    # 3) Tercer cuadrado, dentro del segundo: el borde fino (debil.borde_fino).
    cob_lados = dict(lados)
    fino = _fino_comun([disp for _, _, disp, _ in datos], (lados["izquierda"], lados["arriba"], w - lados["derecha"],
                                                         h - lados["abajo"]))
    for k in lados:
        lados[k] += fino[k]
    m = int(margen)
    x0, x1 = lados["izquierda"] + m, w - lados["derecha"] - m
    y0, y1 = lados["arriba"] + m, h - lados["abajo"] - m
    if (x1 - x0) < 0.7 * w or (y1 - y0) < 0.7 * h:
        raise RuntimeError(f"El recorte propuesto deja menos del 70 % ({x1 - x0}×{y1 - y0} de {w}×{h}): revisa los masters "
                           f"(cobertura por lado: {lados}).")
    destino = H._ruta(carpeta, "carpeta") if carpeta else fs[0].parent
    destino.mkdir(parents=True, exist_ok=True)
    prev = H.DATOS / "previas"
    prev.mkdir(parents=True, exist_ok=True)
    salidas, fallos = [], []
    for f, d, disp, cab in datos:
        rec_disp = np.ascontiguousarray(disp[:, y0:y1, x0:x1], dtype=np.float32)
        fr = P._franjas_borde(rec_disp)
        por_fichero[f.name]["franjas_despues"] = fr
        por_fichero[f.name]["esquinas_jpg"] = _esquinas_jpg(rec_disp, prev / f"recorte_{re.sub(r'[^\w.-]', '_', f.stem)}.jpg")
        for lado, filas in fr.items():
            d8 = filas["8px"]
            if max(d8["sigma_rel"]) > 1.5:
                fallos.append(f"{f.name}: franja de 8 px {lado} con ruido ×{max(d8['sigma_rel'])}")
            if rec_disp.shape[0] == 3 and d8["dominante_pct"] > 15:
                fallos.append(f"{f.name}: franja de 8 px {lado} con dominante {d8['dominante_pct']} %")
        if aplicar:
            rec = rec_disp if info["top_down"] else rec_disp[:, ::-1, :]
            dst = destino / f"{f.stem}_rec.fit"
            k = 2
            while dst.exists():
                dst = destino / f"{f.stem}_rec_{k}.fit"
                k += 1
            if not str(cab).strip():
                cab = "SIMPLE  =                    T\nBITPIX  =                  -32\nNAXIS   =                    2\nEND"
            siril.save_image_file(np.ascontiguousarray(rec if rec.shape[0] > 1 else rec[0]), cab, str(dst))
            H.GUARDADOS.add(H._clave(dst))
            salidas.append(str(dst))
            _anotar_origen(dst, [f])
    if aplicar:
        e = _estado()
        e["alineados"] = [_raiz(s) for s in salidas]
        e["recorte_ok"] = [_raiz(s) for s in salidas] if not fallos else []
        _guardar_estado(e)
    return {"pasa": not fallos, "fallos": fallos, "cobertura_por_lado_px": lados, "margen_px": m,
            "verificacion_bordes": {"2_franjas_pocos_subs_px": cob_lados, "3_borde_fino_px": fino},
            "recorte": [x0, y0, x1, y1], "quita_px": {"izquierda": x0, "derecha": w - x1, "arriba": y0, "abajo": h - y1},
            "tam": [x1 - x0, y1 - y0], "recortados": salidas, "por_fichero": por_fichero,
            "nota": ("Mira los mosaicos de esquinas (esquinas_jpg) antes de seguir. Usa los *_rec.fit para todo lo demás. "
                     "Si los masters llevaban astrometría, vuelve a resolver el RGB recortado antes del color.") if not fallos else
                    "NO PASA: revisa los fallos y las esquinas; sube el margen o recorta a mano antes del gradiente."}


def recorte_revisado(fuente):
    """True si la fuente viene de masters que pasaron revisarRecorte; False si viene de la última alineación sin revisar;
    None si no se sabe (otro trabajo)."""
    try:
        e = _estado()
        if not e.get("alineados") or not fuente:
            return None
        raices = _raices(fuente, e)
        if any(a in r for r in raices for a in (e.get("recorte_ok") or [])):
            return True
        return False if any(a in r for r in raices for a in e["alineados"]) else None
    except Exception:
        return None


# --- procedencia: qué masters alineados acaban en cada capa (igual que SetiAstroPilot) ---------------------
# IC 1396 (14 nov 2026): las versiones de Siril y SASpro usaron sólo el RGB y el HaO3; el SHb y el SO3 quedaron fuera
# sin que nada avisara. alinearMasters guarda qué alineó; desmezclar y unirCapas, de qué ficheros sale cada capa; y
# combinar, combinarRGB y paletas avisan del master alineado que no entra.

def _estado_ruta():
    return H.DATOS / "trabajo" / "procedencia.json"


def _estado():
    import json
    try:
        return json.loads(_estado_ruta().read_text(encoding="utf-8"))
    except Exception:
        return {"alineados": [], "origen": {}}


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
        llamada = "combinarCandidatos(ha='" + str(ha) + "', oiii='" + str(oiii) + "') con la RGB estirada cargada"
        raise RuntimeError(f"Hay un master RGB de banda ancha alineado ({rgb}): con RGB que aporta color real la guía pide "
                           "inyectar la banda estrecha en el RGB, no componer una paleta (pierde el azul de reflexión y el "
                           "color real). Tus capas ya están listas: NO las rehagas (ni desmezclar, ni gradiente, ni ruido, ni "
                           f"estirado otra vez). Llama ahora a {llamada} y después aplicarCandidato con el recomendado; "
                           "luego estrellas, fondo y exportar. forzar: true sólo si el usuario ha pedido una paleta.")


def _anotar_alineados(ficheros, ruta_p10=None):
    try:
        e = _estado()
        e["alineados"] = [_raiz(f) for f in ficheros]
        e["recorte_ok"] = []                  # alineación nueva: falta revisarRecorte
        e["ruta_paso10"] = ruta_p10
        _guardar_estado(e)
    except Exception:
        pass


def _anotar_origen(fichero, fuentes):
    try:
        e = _estado()
        e.setdefault("origen", {})[_raiz(fichero)] = [_raiz(f) for f in fuentes if f]
        _guardar_estado(e)
    except Exception:
        pass


def _raices(nombre, e, prof=0):
    r = _raiz(nombre)
    fuentes = e.get("origen", {}).get(r)
    if not fuentes or prof > 8:
        return {r}
    out = {r}
    for f in fuentes:
        out |= _raices(f, e, prof + 1)
    return out


def aviso_sin_usar(usadas):
    """Aviso si algún master de la última alineación no entra (directa o indirectamente) en los ficheros usados."""
    try:
        e = _estado()
        if not e.get("alineados"):
            return None
        raices = set()
        for v in usadas:
            if v:
                raices |= _raices(v, e)
        usados = [a for a in e["alineados"] if any(a in r for r in raices)]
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
    hp = (x - P._caja(x, 2))[::3, ::3]
    return 1.4826 * float(np.median(np.abs(hp - np.median(hp))))


def unirCapas(siril, ficheros, nombre=None, carpeta=None):
    """Paso 7 lineal: junta capas mono lineales y alineadas de la MISMA raya que salen de masters distintos (OIII del HaO3 y
    del S2O3; SII del S2Hb y del S2O3). Cada una se lleva a la escala y nivel de la de mejor señal/ruido (ajuste ortogonal
    sobre las capas suavizadas, sin estrellas) y se promedian con pesos 1/σ². Guarda un FITS nuevo; la imagen cargada no
    cambia. Igual que unirCapas de SetiAstroPilot (14 nov 2026)."""
    if isinstance(ficheros, str):
        ficheros = [x.strip() for x in ficheros.split(";") if x.strip()]
    fs = [H._ruta(f, "ficheros") for f in ficheros]
    if len(fs) < 2:
        raise ValueError("unirCapas necesita al menos dos ficheros de la misma raya.")
    info = H._info(siril)
    datos = [P._leer_fichero(siril, f, info).astype(np.float32) for f in fs]
    # Masters RGB del mismo filtro: canal a canal, salida RGB (antes promediaba los tres canales y salía MONO; 17 dic
    # 2026). Con distinta exposición se niega: HDR siempre (componerHDR, Paso 6). Mono con RGB: se niega.
    color = [d.shape[0] == 3 for d in datos]
    if any(color) and not all(color):
        raise RuntimeError("unirCapas: mezcla de ficheros mono y RGB. Une sólo capas mono de la misma raya o masters RGB "
                           "del mismo filtro.")
    if all(color):
        exps = {round(e, 1) for e in (_exposicion(siril, f) for f in fs) if e}
        if len(exps) > 1:
            raise RuntimeError(f"unirCapas: masters RGB de distinta exposición ({', '.join(f'{x:g} s' for x in sorted(exps))}). "
                               "La regla es HDR siempre: componerHDR(larga, corta), aunque la larga no sature.")
    forma = datos[0].shape
    for f, d in zip(fs, datos):
        if d.shape != forma:
            raise RuntimeError(f"{f.name} mide {d.shape[2]}×{d.shape[1]} y {fs[0].name} {forma[2]}×{forma[1]}: alinéalas antes.")
        if not P._lineal(d[:, ::8, ::8]):
            raise RuntimeError(f"{f.name} parece estirada: las capas se juntan en lineal.")
    nombres = [str(f) for f in fs]
    if all(color):
        canales, infos, bajas, irefs = [], [], [], []
        for c in range(3):
            o, inf, ir, bj = _unir_planos([d[c] for d in datos], nombres)
            canales.append(o); infos.append(inf); bajas.append(bj); irefs.append(ir)
        out = np.stack(canales)
        iref = max(set(irefs), key=irefs.count)
        info_c, baja = infos[1], float(np.mean(bajas))
    else:
        out, info_c, iref, baja = _unir_planos([d[0] for d in datos], nombres)
    destino = H._ruta(carpeta, "carpeta") if carpeta else fs[iref].parent
    destino.mkdir(parents=True, exist_ok=True)
    ruta = destino / f"{nombre or (fs[iref].stem + '_unida')}.fit"
    k = 2
    while ruta.exists():
        ruta = destino / f"{nombre or (fs[iref].stem + '_unida')}_{k}.fit"
        k += 1
    # Con cabecera vacía Siril no contesta y sirilpy corta por tiempo (14 nov 2026): la de la capa de referencia.
    try:
        cab = siril.load_image_from_file(str(fs[iref])).header or ""
    except Exception:
        cab = ""
    if not cab.strip():
        cab = "SIMPLE  =                    T\nBITPIX  =                  -32\nNAXIS   =                    2\nEND"
    siril.save_image_file(out.astype(np.float32), cab, str(ruta))
    H.GUARDADOS.add(H._clave(ruta))
    _anotar_origen(ruta, fs)
    res = {"fichero": str(ruta), "referencia": str(fs[iref]), "capas": info_c, "ruido_baja_pct": _r(baja, 1),
           "nota": "Capa unida (lineal). Sigue con su gradiente (abrirImagen + gradienteCandidatos) como cualquier capa; "
                   "la imagen cargada no ha cambiado."}
    if all(color):
        res["canales"] = {k: [{"fichero": x["fichero"], "escala": x["escala"], "peso_pct": x["peso_pct"]} for x in inf]
                          for k, inf in zip("RGB", infos)}
        res["nota"] = ("Masters RGB unidos canal a canal en lineal (FITS RGB nuevo, escala del de mejor señal). Ábrelo y "
                       "sigue con el gradiente (Paso 9) sobre él.")
    return res


def _unir_planos(capas, nombres):
    """Núcleo de unirCapas para planos 2-D: ajuste ortogonal al de mejor señal/ruido y media con pesos 1/σ²."""
    forma = capas[0].shape
    snr = [(float(np.percentile(c[::4, ::4], 99.5)) - float(np.median(c[::4, ::4]))) / max(_ruido_fino(c), 1e-12)
           for c in capas]
    iref = int(np.argmax(snr))
    ref = capas[iref]
    hp = ref - P._caja(ref, 5)
    shp = 1.4826 * float(np.median(np.abs(hp[::4, ::4])))
    util = (np.abs(hp) < 5 * max(shp, 1e-12)) & (ref < float(np.percentile(ref[::4, ::4], 99.8)))
    util = P._caja(util.astype(np.float32), 6) > 0.999
    util[::2, :] = False
    util[:, ::2] = False
    ref_s = P._suave(ref, 16)
    ajustadas, info_c = [], []
    for i, (f, c) in enumerate(zip(nombres, capas)):
        if i == iref:
            a, b = 1.0, 0.0
        else:
            c_s = P._suave(c, 16)
            m = util & (c < float(np.percentile(c[::4, ::4], 99.8)))
            x, y = c_s[m].astype(np.float64), ref_s[m].astype(np.float64)
            mx, my = x.mean(), y.mean()
            sxx, syy, sxy = ((x - mx) ** 2).mean(), ((y - my) ** 2).mean(), ((x - mx) * (y - my)).mean()
            a = (syy - sxx + np.sqrt((syy - sxx) ** 2 + 4 * sxy ** 2)) / (2 * sxy) if sxy > 0 else 1.0
            b = my - a * mx
        q = (a * c + b).astype(np.float32)
        ajustadas.append(q)
        info_c.append({"fichero": str(f), "escala": _r(float(a), 4), "nivel": _r(float(b), 6), "snr": _r(snr[i], 1),
                       "ruido": _ruido_fino(q)})
    w = np.array([1.0 / max(x["ruido"], 1e-12) ** 2 for x in info_c])
    w = w / w.sum()
    out = np.zeros(forma, np.float32)
    for wi, q in zip(w, ajustadas):
        out += np.float32(wi) * q
    out = np.clip(out, 0, 1)
    baja = 100.0 * (1 - _ruido_fino(out) / max(info_c[iref]["ruido"], 1e-12))
    for x, wi in zip(info_c, w):
        x["peso_pct"] = _r(100.0 * float(wi), 1)
        x["ruido"] = _r(x["ruido"], 7)
    return out, info_c, iref, baja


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
        den = P._caja(w, r)
        ok = falta & (den > 0.2)
        if ok.any():
            num = P._caja(exw, r)
            out[ok] = num[ok] / den[ok]
            falta &= ~ok
        if not falta.any():
            break
    out[falta] = 0.0
    anillo = (P._caja(mascara.astype(np.float32), 6) > 0) & ~mascara
    fuera = float(out[anillo].mean()) if anillo.any() else 0.0
    dentro = float(out[mascara].mean())
    return out, (dentro / fuera if fuera > 1e-12 else None)


def _excesos(base, nb, cielo_px, estrellas_px, obj_px):
    """Banda estrecha llevada a la escala del canal de banda ancha (cielo restado y ajuste en la nebulosa: mediana del
    cociente canal / banda estrecha donde ésta tiene señal clara, sin estrellas) y exceso sobre el canal: sólo lo que la
    banda estrecha tiene de más, con su mejor relación señal/ruido. Escalar por el ruido del cielo lo multiplicaba por 20
    y quemaba la nebulosa (prueba del 11 nov 2026)."""
    mb, mn = float(np.median(base[cielo_px])), float(np.median(nb[cielo_px]))
    sn = 1.4826 * float(np.median(np.abs(nb[cielo_px] - mn)))
    zona = obj_px & ~estrellas_px & ((nb - mn) > 3 * max(sn, 1e-9))
    if zona.sum() < 500:
        zona = ~estrellas_px & ((nb - mn) > 3 * max(sn, 1e-9))
    k = float(np.median((base[zona] - mb) / np.maximum(nb[zona] - mn, 1e-9))) if zona.sum() >= 100 else 1.0
    k = float(np.clip(k, 0.05, 20))
    nb_n = (nb - mn) * k
    ex = np.clip(nb_n - (base - mb), 0, None)
    # Sólo donde la banda estrecha tiene señal: en el cielo el «exceso» es ruido y sumarlo sesga el fondo (rampa suave
    # entre 1,5 y 3 σ para que no quede borde).
    peso = np.clip(((nb - mn) / max(sn, 1e-9) - 1.5) / 1.5, 0, 1)
    ex = ex * peso
    ex, _ = _rellenar_estrellas(ex, estrellas_px)      # las estrellas, del RGB; debajo, el Hα de alrededor
    return ex, _r(k, 4)


def _flujos_estrellas(base, nb, max_n=600):
    """Flujo de apertura (radio 4 px, fondo en el anillo 6–9 px) de las mismas estrellas en el canal de banda ancha y en
    la banda estrecha. Estrellas: máximos locales compactos de la banda estrecha > 15 σ, no saturados en la banda ancha."""
    hp = nb - P._caja(nb, 5)
    s = 1.4826 * float(np.median(np.abs(hp[::4, ::4] - np.median(hp[::4, ::4]))))
    cand = hp > 15 * max(s, 1e-12)
    cand[:12, :] = cand[-12:, :] = False
    cand[:, :12] = cand[:, -12:] = False
    ys, xs = np.nonzero(cand)
    v = hp[ys, xs]
    pico = np.ones(len(ys), bool)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dy or dx:
                pico &= v >= hp[ys + dy, xs + dx]
    ys, xs = ys[pico], xs[pico]
    orden = np.argsort(-hp[ys, xs])[: 4 * max_n]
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
    _excesos, sin tope, y en IC 405 el Hα subió la nebulosa roja un 41 000 % (final rojo puro, R/G ~160)."""
    mb = float(np.median(base[cielo_px]))
    zona = obj_px & ~estrellas_px
    s_base = float(np.median(base[zona])) - mb if zona.any() else 0.0
    s_ex = float(np.median(ex[zona])) if zona.any() else 0.0
    # Con la mediana a 0 (exceso sólo en parte de la zona) se mira el p75 para no dejar pasar una nebulosa pequeña quemada.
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


def _excesos_estrellas(base, nb, cielo_px, estrellas_px, obj_px):
    """Banda estrecha escalada por las ESTRELLAS (continuo: en las dos capas las estrellas son el mismo continuo, en la
    banda estrecha recortado por el filtro): así lo que la banda estrecha tiene de más en la nebulosa es emisión, y se
    suma con toda su relación señal/ruido. 11 nov 2026: escalada por la propia nebulosa (_excesos), el Hα de un dual band
    en una nebulosa de emisión no aportaba nada (+0–1 %) y la herramienta recomendaba no combinar."""
    fb, fn = _flujos_estrellas(base, nb)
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
        ex = ex * np.clip(((nb.astype(np.float64) - mn) / max(sn, 1e-9) - 1.5) / 1.5, 0, 1).astype(np.float32)
    ex, relleno = _rellenar_estrellas(ex, estrellas_px)
    # Tope: el exceso puro de un filtro de 5 nm es ~10 veces la nebulosa del RGB (IC 1396: +566 % a ×0,5) y la tapa.
    # Se normaliza para que ×1 como mucho duplique la nebulosa sobre el cielo (×0,5 ≈ +50 %): aporta la estructura y la
    # relación señal/ruido de la banda estrecha sin que domine.
    ex, tope, puro = _tope_exceso(ex, base, cielo_px, estrellas_px, obj_px)
    return ex, {"k_estrellas": _r(k, 3), "exceso_puro_sobre_rgb": puro, "tope": _r(tope, 3),
                "relleno_estrellas_x": _r(relleno, 2) if relleno is not None else None}


def combinarCandidatos(siril, ha, oiii=None, intensidades=(0.5, 1.0), con_oiii=True, ruido_max=1.25, tipo=None,
                       motivo=None, forzar=False):
    """Paso 10 lineal: compara cómo añadir Hα (y OIII) al RGB lineal cargado. La imagen no cambia: aplicarCandidato(id).
    Con la ruta de paleta anotada por alinearMasters (banda estrecha >= 4 veces la RGB) se niega en nebulosas salvo
    'motivo' (nebulosa de emisión y reflexión, o el usuario pide color RGB): 24 nov 2026, IC 1396.
    """
    _negar_inyeccion(motivo, forzar, tipo)
    info = H._info(siril)
    if info["canales"] != 3:
        raise RuntimeError("combinarCandidatos necesita el RGB en color cargado.")
    crudo = P._crudo(siril)
    p = P._pantalla(crudo, info)
    if not P._lineal(p):
        raise RuntimeError("El RGB parece estirado: la banda estrecha se combina en lineal, tras el color (Paso 10).")
    Ha = P._canal_fichero(siril, ha, info, "ha")
    O = P._canal_fichero(siril, oiii, info, "oiii") if oiii else None
    # 25 nov 2026, IC 405: el modelo pasó las capas YA ESTIRADAS (…_v4_estirada) sobre el RGB lineal; la escala salía al
    # mínimo del recorte (0,05, ~150 veces de más) y el final quedó rojo puro.
    for nom, capa, ruta in (("Hα", Ha, ha), ("OIII", O, oiii)):
        if capa is not None and float(np.median(capa[::4, ::4])) >= 0.05:
            raise RuntimeError(f"La capa {nom} ({Path(str(ruta)).name}) está estirada (mediana "
                               f"{_r(float(np.median(capa[::4, ::4])), 3)}) y el RGB es lineal: la banda estrecha se "
                               "combina en lineal. Pasa la capa lineal tras gradiente (y ruido), con estrellas si la "
                               "tienes (…_v1_gradiente / …_v3_ruido), no la estirada.")
    z = P._zonas(p)
    cielo_px, obj_px = z["cielo_px"], z["obj_px"]
    est_px = z.get("est_px", np.zeros(p.shape[1:], bool))
    # ¿Es de verdad banda ancha contra banda estrecha? En la estrecha la nebulosa tiene mucho más contraste sobre las
    # estrellas (dual band 5 nm sobre RGB sin filtro: ×13,7). Si sale ≈ ×1, lo cargado es el propio dual band (11 nov
    # 2026: el modelo procesó el dual band creyendo que era el RGB y combinarlo consigo mismo no aportaba nada).
    def _corr(a, b):
        a, b = a[::8, ::8], b[::8, ::8]
        a, b = (a - a.mean()) / max(float(a.std()), 1e-12), (b - b.mean()) / max(float(b.std()), 1e-12)
        return float((a * b).mean())
    c0, cv = _corr(p[0], Ha), _corr(p[0], Ha[::-1])
    if cv > 0.3 and cv > 3 * max(c0, 0.0):
        raise RuntimeError(f"El RGB cargado está volteado en vertical respecto a la capa Hα (correlación {_r(c0, 2)} directa, "
                           f"{_r(cv, 2)} volteando): un platesolve sin -noflip lo dio la vuelta. Vuelve al RGB de antes de "
                           "resolver (o voltéalo con comandoSiril mirrorx) y repite.")
    _, k_neb = _excesos(p[0], Ha, cielo_px, est_px, obj_px)
    fb, fn = _flujos_estrellas(p[0], Ha)
    if len(fb) >= 20 and k_neb:
        contraste = float(np.median(fb / fn)) / max(float(k_neb), 1e-9)
        if contraste < 1.5:
            raise RuntimeError(
                f"La imagen cargada ({Path(info.get('fichero') or '?').name}) y la capa Hα tienen la misma relación "
                f"nebulosa/estrellas (×{_r(contraste, 2)}): parece el propio dual band, no el RGB de banda ancha. Abre el "
                "RGB (abrirImagen) y comprueba que es el que llevas procesado.")
    exH, kH = _excesos_estrellas(p[0], Ha, cielo_px, est_px, obj_px)
    exO, kO = (_excesos_estrellas(0.5 * (p[1] + p[2]), O, cielo_px, est_px, obj_px) if O is not None
               else (None, None))

    def medir(q):
        rgb = P._cielo_por_canal(q, z["medidas"]["_celdas"])
        dom = 100.0 * (max(rgb) - min(rgb)) / max(float(np.mean(rgb)), 1e-9)
        L = q.mean(axis=0)
        cie = float(np.median(L[cielo_px]))
        ruido = 1.4826 * float(np.median(np.abs(L[cielo_px] - cie)))
        neb = float(np.median(q[0][obj_px])) - float(np.median(q[0][cielo_px])) if obj_px.any() else 0.0
        neb_o = (float(np.median(q[2][obj_px])) - float(np.median(q[2][cielo_px]))) if obj_px.any() else 0.0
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
    huella = P._huella(crudo)
    grupo = "combinacion"
    P._limpiar_grupo(grupo)
    r = {"antes": {k: _r(v, 6) if isinstance(v, float) else v for k, v in m0.items()},
         "escala_ha": kH, "escala_oiii": kO, "candidatos": [], "errores": []}
    variantes = [(f"Hα en el rojo ×{a:g}", a, 0.0) for a in intensidades]
    if O is not None and con_oiii:
        variantes += [(f"Hα en el rojo ×{a:g} + OIII en verde y azul ×{a:g}", a, a) for a in intensidades]
    for n, (nombre, a, b) in enumerate(variantes, 1):
        try:
            q = p.copy()
            q[0] = q[0] + a * exH
            if b and exO is not None:                  # verde y azul a partes iguales: turquesa, como HOO (con 0,5 en
                q[2] = q[2] + b * exO                  # el verde salía lavanda sobre el Hα, 11 nov 2026)
                q[1] = q[1] + b * exO
            q = np.clip(q, 0, 1)
            m = medir(q)
            gan_h = 100.0 * (m["nebulosa_rojo"] / max(m0["nebulosa_rojo"], 1e-9) - 1)
            gan_o = 100.0 * (m["nebulosa_azul"] / max(m0["nebulosa_azul"], 1e-9) - 1) if b else 0.0
            ruido_x = m["ruido_cielo"] / max(m0["ruido_cielo"], 1e-12)
            cambio_est = (100.0 * (m["color_estrellas_rg"] / m0["color_estrellas_rg"] - 1)
                          if m0["color_estrellas_rg"] and m["color_estrellas_rg"] else 0.0)
            fal = []
            if ruido_x > ruido_max:
                fal.append(f"el ruido del cielo sube ×{_r(ruido_x, 2)} (> ×{ruido_max})")
            if m["dominante_cielo_pct"] >= 5 and m["dominante_cielo_pct"] > m0["dominante_cielo_pct"] + 1:
                fal.append(f"dominante del cielo {m['dominante_cielo_pct']} % (antes {_r(m0['dominante_cielo_pct'], 1)} %)")
            # 5 dic 2026, B33: bajo las estrellas el exceso debe seguir al de alrededor (si no, cuadrados oscuros al
            # quitar las estrellas). Relleno < 70 % del anillo: no_cumple.
            for nom_c, kk in (("Hα", kH), ("OIII", kO if b else None)):
                rel = (kk or {}).get("relleno_estrellas_x")
                if rel is not None and rel < 0.7:
                    fal.append(f"el {nom_c} bajo las estrellas es el {_r(100 * rel, 0)} % del de alrededor (< 70 %): huecos al quitar las estrellas")
            if abs(cambio_est) > 10:
                fal.append(f"el color de las estrellas cambia un {_r(cambio_est, 1)} %")
            # 25 nov 2026: topes duros (IC 405: +41 000 % y R/G del objeto ~160 sin ningún no_cumple).
            rg_x = (m["objeto_rg"] / m0["objeto_rg"]) if m0["objeto_rg"] and m["objeto_rg"] and m0["objeto_rg"] > 0 else None
            if rg_x is not None and (rg_x > 2.5 or rg_x < 0.4):
                fal.append(f"el R/G de la nebulosa cambia ×{_r(rg_x, 2)} (máx ×2,5): el Hα domina el color")
            if gan_h > 250 or gan_o > 250:
                fal.append(f"la nebulosa sube un {_r(max(gan_h, gan_o), 0)} % (máx 250 %): banda estrecha mal escalada")
            res = _a_crudo(q, info, crudo)
            cid = P._guardar_candidato(grupo, n, res, {"nombre": nombre, "comando": nombre, "huella_base": huella})
            r["candidatos"].append({"id": cid, "metodo": nombre,
                                    "metricas": {"nebulosa_halfa_ganada_pct": _r(gan_h, 1), "nebulosa_oiii_ganada_pct": _r(gan_o, 1),
                                                 "ruido_cielo_x": _r(ruido_x, 3), "dominante_cielo_pct": m["dominante_cielo_pct"],
                                                 "color_estrellas_cambio_pct": _r(cambio_est, 1),
                                                 "objeto_rg_x": _r(rg_x, 2) if rg_x is not None else None},
                                    "no_cumple": fal})
        except Exception as e:
            r["errores"].append(f"{nombre}: {e}")
    ok = [x for x in r["candidatos"] if not x["no_cumple"]
          and x["metricas"]["nebulosa_halfa_ganada_pct"] + x["metricas"]["nebulosa_oiii_ganada_pct"] >= 5]
    # Por encima de ×1 se exagera el Hα frente a lo que dicen las estrellas: en IC 405 (19 nov 2026) Qwen eligió
    # ×1,5, la mayor ganancia, y el rojo salió R/G 6 frente a 1,8–2,5 de las referencias. Se recomienda hasta ×1.
    fuerza = {x['id']: a for x, (_, a, _b) in zip(r["candidatos"], variantes)}
    if any(fuerza.get(x["id"], 0) <= 1.0 for x in ok):
        ok = [x for x in ok if fuerza.get(x["id"], 0) <= 1.0]
    if not ok and r["candidatos"] and not any(x["no_cumple"] for x in r["candidatos"]):
        r["recomendado"] = None
        r["motivo"] = ("Ninguna combinación aporta (< 5 % de nebulosa ganada): la banda estrecha no tiene más señal que el RGB "
                       "en estas zonas. Sigue con el RGB tal cual o compón una paleta con las capas (paletasCandidatos).")
    elif ok:
        mejor = max(ok, key=lambda x: (x["metricas"]["nebulosa_halfa_ganada_pct"] + x["metricas"]["nebulosa_oiii_ganada_pct"]))
        r["recomendado"] = mejor["id"]
        mm = mejor["metricas"]
        r["motivo"] = (f"{mejor['metodo']}: la nebulosa gana un {mm['nebulosa_halfa_ganada_pct']} % en Hα"
                       + (f" y un {mm['nebulosa_oiii_ganada_pct']} % en OIII" if mm["nebulosa_oiii_ganada_pct"] else "")
                       + f", con el ruido del cielo ×{mm['ruido_cielo_x']} y las estrellas sin cambiar de color.")
    else:
        r["recomendado"] = None
        r["motivo"] = "Ninguna cumple (ver no_cumple): bajar intensidades o revisar el gradiente y el color de las capas."
    r["leyenda"] = ("Se suma sólo el EXCESO de la banda estrecha sobre el canal de banda ancha, escalada por el ruido del cielo "
                    "y sin las estrellas (que salen del RGB). nebulosa_*_ganada_pct: subida de la nebulosa sobre el cielo en "
                    "rojo (Hα) y azul (OIII). La imagen NO ha cambiado: aplicarCandidato(id).")
    P._asegurar_restaurado(siril, crudo, huella, r)
    aviso = aviso_sin_usar([info.get("fichero"), ha, oiii])
    if aviso:
        r["aviso_masters"] = aviso
    P._galeria(r, info, p, "diferencia")
    return r


def combinarRGB(siril, r, g, b):
    """Paso 10 lineal (mono con rueda): compone una imagen RGB con tres masters mono ya alineados (rojo, verde y azul),
    en lineal y sin escalar ningún canal: el color lo pone después la calibración (SPCC). Sustituye la imagen cargada
    (con deshacer), que debe ser uno de ellos o una imagen del mismo tamaño (para conservar su cabecera y astrometría).
    12 nov 2026 (Tarántula, mono): antes no había forma de componer RGB desde mono con las herramientas de la guía."""
    info = H._info(siril)
    crudo = P._crudo(siril)
    canales = [P._canal_fichero(siril, f, info, n) for f, n in ((r, "rojo"), (g, "verde"), (b, "azul"))]
    q = np.stack(canales).astype(np.float32)
    x = q if info["top_down"] else q[:, ::-1, :]
    P._poner(siril, P._a_siril(np.clip(x, 0, 1), crudo.dtype).reshape((3,) + tuple(crudo.shape[-2:])), "SirilAstroPilot: combinarRGB")
    med = [float(np.median(c[::4, ::4])) for c in canales]
    res = {"rojo": r, "verde": g, "azul": b, "mediana_por_canal": [_r(m, 6) for m in med],
           "nota": "RGB lineal sin calibrar (cada canal tal cual). Siguiente: gradiente, astrometría y calibrarColor (SPCC con los "
                   "filtros de la rueda, mono: true). Guárdala con guardarImagen."}
    aviso = aviso_sin_usar([r, g, b])
    if aviso:
        res["aviso_masters"] = aviso
    return res


def restarContinuo(siril, nb, continuo, canal=None, carpeta=None, nombre=None, forzar=False, tipo=None,
                   sin_estrellas=None):
    """Paso 16 lineal: banda estrecha sin continuo, NB_CS = NB − k·(canal − su cielo), con k medido por fotometría de
    apertura de las MISMAS estrellas en las dos capas (las estrellas son continuo puro: en la banda estrecha salen
    recortadas por el filtro en la proporción k). Guarda un FITS nuevo (…_CS); la imagen cargada no cambia.
    27 nov 2026 (Rafael activó ContinuumSubtraction de Siril, GPL): escrito desde cero con la misma medida de estrellas que
    combinarCandidatos (_flujos_estrellas), no con el método de ese script. Como medirContinuo + restarContinuo de PI.
    Las dos capas CON estrellas: en galaxias es además lo que hay que hacer (3 dic 2026, vídeo de Seti Astro de M31: las
    regiones HII lejanas son puntuales y el separador de estrellas se las lleva). sin_estrellas = {"nb": fichero,
    "continuo": fichero}: resta también las capas sin estrellas con el mismo k (sin guardarla) y compara los nudos HII
    compactos (nudos_hii.py): comparacion_estrellas."""
    f_nb, f_bb = H._ruta(nb, "nb"), H._ruta(continuo, "continuo")
    if re.search(r"_cs\b|_cs_|sin_?continuo", f_nb.stem, re.I) and not forzar:
        raise RuntimeError(f"{f_nb.name} ya parece sin continuo (_CS): nunca dos restas. forzar=true sólo si no lo es.")
    info = H._info(siril)
    a_nb, a_bb = P._leer_fichero(siril, f_nb, info), P._leer_fichero(siril, f_bb, info)
    n = (a_nb.mean(axis=0) if a_nb.shape[0] > 1 else a_nb[0]).astype(np.float32)
    if n.shape != a_bb.shape[1:]:
        raise RuntimeError(f"{f_nb.name} mide {n.shape[1]}×{n.shape[0]} y {f_bb.name} {a_bb.shape[2]}×{a_bb.shape[1]}: "
                           "alinéalas antes (alinearMasters).")
    if not P._lineal(n[None, ::8, ::8]) or not P._lineal(a_bb[:, ::8, ::8]):
        raise RuntimeError("Las dos capas tienen que estar LINEALES (antes de estirar).")
    if canal is None and not forzar and (a_nb.shape[0] > 1 or re.search(r"ha.?o(3|iii)|dual|hoo", f_nb.stem, re.I)):
        raise RuntimeError(f"{f_nb.name} parece dual band (Hα y OIII juntos): sepáralo antes (desmezclarDualBand) y resta "
                           "cada raya por su lado, o di canal='r' (Hα) o 'g' (OIII).")
    if canal is None:
        canal = 1 if re.search(r"o3|oiii", f_nb.stem, re.I) else 0
    canal = {"r": 0, "g": 1, "b": 2}.get(str(canal).lower(), canal)
    canal = int(canal) if a_bb.shape[0] == 3 else 0
    b = a_bb[canal].astype(np.float32)
    fb, fn = _flujos_estrellas(b, n)
    if len(fb) < 100 and not forzar:
        raise RuntimeError(f"Sólo {len(fb)} estrellas medibles en las dos capas (mínimo 100). ¿Alguna es starless? Usa "
                           "las capas CON estrellas, antes de separarEstrellas.")
    if len(fb) < 20:
        raise RuntimeError(f"Sólo {len(fb)} estrellas medibles: no se puede medir el continuo.")
    q = fn / fb
    k = float(np.median(q))
    disp = 1.4826 * float(np.median(np.abs(q - k))) / max(k, 1e-12)
    cielo_b = float(np.median(b[::4, ::4]))
    out = n - np.float32(k) * (b - np.float32(cielo_b))
    comparacion = None
    if sin_estrellas:
        import nudos_hii as NH
        if not isinstance(sin_estrellas, dict) or not sin_estrellas.get("nb") or not sin_estrellas.get("continuo"):
            raise ValueError('sin_estrellas = {"nb": fichero de la raya sin estrellas, "continuo": fichero de la RGB sin '
                             'estrellas}.')
        s_nb = P._leer_fichero(siril, H._ruta(sin_estrellas["nb"], "nb sin estrellas"), info)
        s_bb = P._leer_fichero(siril, H._ruta(sin_estrellas["continuo"], "continuo sin estrellas"), info)
        ns = (s_nb.mean(axis=0) if s_nb.shape[0] > 1 else s_nb[0]).astype(np.float32)
        bs = (s_bb[canal] if s_bb.shape[0] == 3 else s_bb[0]).astype(np.float32)
        if ns.shape != n.shape or bs.shape != n.shape:
            raise RuntimeError("Las capas sin estrellas tienen que medir lo mismo que las otras (mismo recorte y alineado).")
        cs_sin = ns - np.float32(k) * (bs - np.float32(float(np.median(bs[::4, ::4]))))
        comparacion = NH.comparar(out, cs_sin, np.float32(k) * (b - np.float32(cielo_b)), cont_bruto=b)
        comparacion = {a: (_r(v, 1) if isinstance(v, float) else v) for a, v in comparacion.items()}
        out, pct_m = NH.mezcla(out, cs_sin, b, bs)
        comparacion["mezcla_mascara_estrellas_pct"] = _r(pct_m, 2)
        comparacion["fichero_es"] = "mezcla: con estrellas; bajo las estrellas de la RGB, la resta sin estrellas"
    L = n[::4, ::4]
    sig = 1.4826 * float(np.median(np.abs(L - np.median(L))))
    senal = (n - float(np.median(L))) > 5 * max(sig, 1e-12)
    retenida = 100.0 * float((out[senal] - np.median(out[::4, ::4])).sum()) / max(
        float((n[senal] - np.median(L)).sum()), 1e-12) if senal.any() else None
    negativos = 100.0 * float((out < 0).mean())
    out = np.clip(out - min(0.0, float(np.percentile(out[::4, ::4], 0.02))), 0, 1).astype(np.float32)
    destino = H._ruta(carpeta, "carpeta") if carpeta else f_nb.parent
    destino.mkdir(parents=True, exist_ok=True)
    base = nombre or f"{f_nb.stem}_CS"
    ruta, j = destino / f"{base}.fit", 2
    while ruta.exists():
        ruta, j = destino / f"{base}_{j}.fit", j + 1
    try:
        cab = siril.load_image_from_file(str(f_nb)).header or ""
    except Exception:
        cab = ""
    if not cab.strip():
        cab = "SIMPLE  =                    T\nBITPIX  =                  -32\nNAXIS   =                    2\nEND"
    siril.save_image_file(out, cab, str(ruta))
    H.GUARDADOS.add(H._clave(ruta))
    _anotar_origen(ruta, [f_nb, f_bb])
    r = {"fichero": str(ruta), "k": _r(k, 5), "estrellas": int(len(fb)), "dispersion_k_pct": _r(100 * disp, 1),
         "canal": "RGB"[canal] if a_bb.shape[0] == 3 else "L", "emision_retenida_pct": _r(retenida, 1),
         "negativos_pct": _r(negativos, 3),
         "nota": "Banda estrecha sin continuo (lineal). La imagen cargada no ha cambiado. Úsala en paletas o para inyectar "
                 "sólo la emisión; con OSC el canal también lleva algo de la raya, así que una parte pequeña de la emisión "
                 "se resta con el continuo (emision_retenida_pct)."}
    avisos = []
    if disp > 0.25:
        avisos.append(f"k poco fiable: las estrellas dan una dispersión del {_r(100 * disp, 0)} % (¿capas mal alineadas, "
                      "gradiente o estrellas saturadas?)")
    if negativos > 5:
        avisos.append(f"{_r(negativos, 1)} % de píxeles negativos antes de recolocar el negro: el continuo se resta de más")
    if retenida is not None and retenida < 40:
        avisos.append(f"sólo queda el {_r(retenida, 0)} % de la señal: casi todo era continuo (¿objeto de reflexión o "
                      "galaxia?)")
    if comparacion is not None:
        r["comparacion_estrellas"] = comparacion
    galaxia = "galax" in str(tipo or "").lower()
    if galaxia and re.search(r"starless|sin_?estrellas", f"{f_nb.stem} {f_bb.stem}", re.I) and not sin_estrellas:
        avisos.append("Galaxia restada con capas SIN estrellas: el separador de estrellas se lleva las regiones HII "
                      "puntuales. Resta con las capas CON estrellas (o compara con sin_estrellas).")
    if galaxia or comparacion is not None:
        r["siguiente"] = "Con sin_estrellas, la vista es la MEZCLA: la resta con estrellas y, bajo las estrellas de la RGB (con − sin estrellas > 3σ, crecida 2 px), la resta sin estrellas; quita los restos de estrellas sin tocar los nudos HII. NO pases separarEstrellas por la emisión: en la prueba de M31 (3 dic 2026) se llevaba el 99–100 % de los nudos compactos. Sin sin_estrellas quedan restos donde k no es exacto: repite con sin_estrellas para la mezcla."
    if avisos:
        r["avisos"] = avisos
    return r


def combinarEstiradoCandidatos(siril, ha=None, oiii=None, paleta=None, cromas=(1.0, 1.5, 2.0), tope_cielo=1.0,
                               ruido_max=1.25, tipo=None, motivo=None, forzar=False):
    """Emisión en modo pantalla sobre el RGB YA estirado y sin estrellas (la imagen cargada), 3 dic 2026, vídeo de Seti
    Astro de M31 (19:31–21:34): la paleta sin continuo y estirada (fichero 'paleta') o, con capas mono, HOO (R = Hα,
    G = B = OIII) o Hα en el rojo, con los negros recortados hasta que el cielo sube como mucho tope_cielo % y el croma
    ×cromas (el screen lava el color). Mide nebulosa ganada, cielo, ruido, R/G y tono del objeto (aviso si gira al
    naranja, como Foraxx en la galaxia del vídeo). La imagen no cambia: aplicarCandidato(id)."""
    import pantalla_nb as PN
    _negar_inyeccion(motivo, forzar, tipo)
    info = H._info(siril)
    crudo = P._crudo(siril)
    p = P._pantalla(crudo, info)
    if p.shape[0] != 3:
        raise RuntimeError("La imagen cargada tiene que ser el RGB en color, estirado y sin estrellas.")
    if P._lineal(p[:, ::8, ::8]):
        raise RuntimeError("El RGB cargado parece lineal: estíralo antes (en lineal se usa combinarCandidatos).")
    if not paleta and not ha:
        raise ValueError("Falta la emisión: paleta (fichero en color, sin continuo y estirada) o ha (y oiii).")
    Pal = Ha = O = None
    if paleta:
        a = P._leer_fichero(siril, H._ruta(paleta, "paleta"), info)
        if a.shape[1:] != p.shape[1:]:
            raise RuntimeError(f"La paleta mide {a.shape[2]}×{a.shape[1]} y la imagen {p.shape[2]}×{p.shape[1]}: "
                               "alinéalas antes.")
        Pal = a if info["top_down"] else a[:, ::-1, :]
    else:
        Ha = P._canal_fichero(siril, ha, info, "ha")
        O = P._canal_fichero(siril, oiii, info, "oiii") if oiii else None
    for nom, x in (("La paleta", Pal), ("El Hα", Ha), ("El OIII", O)):
        if x is not None and P._lineal((x if x.ndim == 3 else x[None])[:, ::8, ::8]):
            raise RuntimeError(f"{nom} parece lineal: estíralo antes (va en pantalla sobre el RGB estirado).")
    z = P._zonas(p)
    cielo_px, obj_px = z["cielo_px"], z["obj_px"]
    capa = PN.capa_emision(Ha, O, Pal)
    que = "paleta" if Pal is not None else ("HOO" if O is not None else "Hα")
    negro, sube_b, sube_0 = PN.negro_para_cielo(p, capa, cielo_px, float(tope_cielo))
    huella = P._huella(crudo)
    grupo = "pantalla"
    P._limpiar_grupo(grupo)
    # Cada croma con su negro: con más croma el ruido del cielo de la capa se separa por canales y el recorte a 0 sube su
    # media (con el negro del ×1 el cielo subía 1,1–1,2 % en la prueba sintética, 3 dic 2026).
    negros = {float(s): (PN.negro_para_cielo(p, capa, cielo_px, float(tope_cielo), s=float(s))[0]
                         if abs(float(s) - 1.0) > 1e-6 else negro) for s in cromas}
    r = {"emision": que, "negro": _r(negro, 4), "cielo_sube_sin_recorte_pct": _r(sube_0, 2),
         "cielo_sube_con_negro_pct": _r(sube_b, 2), "tope_cielo_pct": float(tope_cielo),
         "negro_por_croma": {f"{s:g}": _r(b, 4) for s, b in negros.items()}, "candidatos": [], "errores": []}
    lista = [(f"Pantalla de la {que} sin recortar negros (como sale)", 0.0, 1.0)] if negro > 0 else []
    lista += [(f"Pantalla de la {que}, negros en {b:.3f}, croma ×{s:g}", b, s) for s, b in negros.items()]
    topes = {"cielo_max_pct": float(tope_cielo)}
    for n, (nombre, b, s) in enumerate(lista, 1):
        t0 = time.perf_counter()
        try:
            q = PN.hacer(p, capa, b, s)
            m = {k: _r(v, 3) for k, v in PN.medir(p, q, cielo_px, obj_px).items()}
            fal = PN.no_cumple(m, ruido_max, topes)
            x = q if info["top_down"] else q[:, ::-1, :]
            res = P._a_siril(x, crudo.dtype).reshape(crudo.shape)
            texto = f"pantalla {que} negro {b:.4f} croma {s:g}"
            cid = P._guardar_candidato(grupo, n, res, {"nombre": nombre, "comando": texto, "huella_base": huella,
                                                       "metricas": m})
            c = {"id": cid, "metodo": nombre, "comando": texto, "metricas": m, "no_cumple": fal, "negro": _r(b, 4),
                 "croma": s, "segundos": _r(time.perf_counter() - t0, 1)}
            av = PN.aviso_tono(m, topes)
            if av:
                c["aviso"] = av
            r["candidatos"].append(c)
        except Exception as e:
            r["errores"].append(f"{nombre}: {e}")
    mejor = PN.elegir(r["candidatos"])
    if mejor:
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: la nebulosa gana un {mm['nebulosa_roja_ganada_pct']} % en rojo y un "
                       f"{mm['nebulosa_azul_ganada_pct']} % en azul, cielo +{mm['cielo_sube_pct']} %, ruido "
                       f"×{mm['ruido_cielo_x']}. El croma es estética: mira la galería.")
    else:
        r["recomendado"] = None
        r["motivo"] = "Ninguna cumple o ninguna aporta (≥ 5 % de nebulosa): ver no_cumple; sigue con el RGB tal cual."
    r["leyenda"] = PN.LEYENDA + " La imagen NO ha cambiado: aplicarCandidato(id)."
    P._asegurar_restaurado(siril, crudo, huella, r)
    P._galeria(r, info, p, "diferencia")
    return r


# --- L6 HDR: componerHDR (port de SetiAstroPilot, 17 dic 2026) -------------------------------------------------------
def _exposicion(siril, ruta):
    """EXPTIME (o EXPOSURE) de la cabecera del fichero, en s; None si no la hay."""
    try:
        cab = str(getattr(siril.load_image_from_file(str(ruta)), "header", "") or "")
    except Exception:
        return None
    m = re.search(r"^(?:EXPTIME|EXPOSURE)\s*=\s*([-+0-9.eE]+)", cab, re.M)
    try:
        return float(m.group(1)) if m and float(m.group(1)) > 0 else None
    except ValueError:
        return None


def componerHDR(siril, larga, corta, umbral=None, crecer=None, suavizar=8, nombre=None, carpeta=None, rampa="auto",
                umbral_ruido=None):
    """L6: combina en lineal un master largo y uno corto (FITS alineados con alinearMasters, mismo tamaño). La HDR propia
    de SetiAstroPilot, el mismo código (hdr_nucleo.py): razón de flujo larga/corta en estrellas no saturadas (por canal),
    sustituye en la larga lo que satura (85 % de la meseta de cada canal; sin meseta, 85 % del máximo: HDR siempre) por
    la corta escalada con una máscara con rampa (auto: ancha si la corta escalada no es más ruidosa, estrecha si lo es),
    y guarda un FITS nuevo en la escala de la corta. Mide costura, núcleo y ruido junto a la costura. La imagen cargada
    no cambia. Siril no tiene HDR Composition de SASpro: sólo la propia."""
    import hdr_nucleo as HN
    fl, fc = H._ruta(larga, "larga"), H._ruta(corta, "corta")
    info = H._info(siril)
    L = P._leer_fichero(siril, fl, info).astype(np.float32)
    C = P._leer_fichero(siril, fc, info).astype(np.float32)
    if L.shape != C.shape:
        raise RuntimeError(f"La larga mide {L.shape[2]}×{L.shape[1]} y la corta {C.shape[2]}×{C.shape[1]}: alinéalas antes "
                           "(alinearMasters).")
    if not HN.lineal(L[:, ::8, ::8]) or not HN.lineal(C[:, ::8, ::8]):
        raise RuntimeError("La HDR se compone en lineal: los dos ficheros deben estar sin estirar.")
    exp_l, exp_c = _exposicion(siril, fl), _exposicion(siril, fc)
    if exp_l and exp_c and exp_l < exp_c:
        raise RuntimeError(f"La «larga» ({exp_l:g} s) es más corta que la «corta» ({exp_c:g} s): dales la vuelta.")
    ur = float(umbral_ruido if umbral_ruido is not None else HN.HDR_UMBRAL_RUIDO)
    rz = HN._razones_hdr(L, C)
    try:
        r_max, r_can = HN._ruido_relativo_corta(L, C, rz["ks"])
    except Exception:
        r_max, r_can = None, None
    ram = HN._elegir_rampa(rampa, crecer, suavizar, ur, r_max, rz["fwhm_larga"])
    inf_rampa = {"modo": ram["modo"], "r": HN._r(r_max, 2) if r_max is not None else None,
                 "r_por_canal": [HN._r(x, 2) if x is not None else None for x in r_can] if r_can else None,
                 "fwhm_larga_px": HN._r(rz["fwhm_larga"], 2) if rz["fwhm_larga"] else None,
                 "umbral_ruido": ur, "propia": ram["propia"], "motivo": ram["motivo"]}
    out, w, sat, inf = HN._hdr_propio(L, C, umbral, crecer, suavizar, razones=rz, rampa=ram["propia"])
    inf.pop("_razon", None)
    mapa_l = inf.pop("_mapa_l", None)
    if out is None:
        return {**inf, "rampa": inf_rampa, "siguiente": "No ha salido HDR: NO descartes la corta. Repite componerHDR con "
                "un umbral más bajo (p. ej. 0,8 × el máximo de la larga)."}
    comun = HN._anillo_comun(sat, L, C)
    medidas = HN._medir_hdr(out, L, C, w, sat, mapa_l, ([1.0] * L.shape[0], [0.0] * L.shape[0]), comun=comun)
    destino = H._ruta(carpeta, "carpeta") if carpeta else fl.parent
    destino.mkdir(parents=True, exist_ok=True)
    base = nombre or (fl.stem + "_HDR")
    ruta = destino / f"{base}.fit"
    k = 2
    while ruta.exists():
        ruta = destino / f"{base}_{k}.fit"
        k += 1
    # cabecera de la corta: el resultado queda en su escala (la astrometría es la misma, están alineadas)
    try:
        cab = siril.load_image_from_file(str(fc)).header or ""
    except Exception:
        cab = ""
    if not str(cab).strip():
        cab = "SIMPLE  =                    T\nBITPIX  =                  -32\nNAXIS   =                    2\nEND"
    siril.save_image_file(out.astype(np.float32), cab, str(ruta))
    H.GUARDADOS.add(H._clave(ruta))
    _anotar_origen(ruta, [fl, fc])
    res = {"fichero": str(ruta), **inf, "medidas": medidas, "rampa": inf_rampa,
           "corta_satura_pct": HN._r(100.0 * float((C.max(axis=0) >= 0.98).mean()), 4),
           "razon_exposiciones": HN._r(exp_l / exp_c, 3) if exp_l and exp_c else None}
    avisos = []
    if inf.get("escalon_transicion_pct") is not None and abs(inf["escalon_transicion_pct"]) > 5:
        avisos.append(f"Escalón del {inf['escalon_transicion_pct']} % en la transición: sube suavizar/crecer o revisa el "
                      "umbral.")
    cm = medidas.get("costura_mascara_pct")
    if cm is not None and abs(cm) > 5:
        avisos.append(f"Costura del {cm} % en el borde de la máscara (> 5 %: anillo visible). Prueba rampa='ancha' o un "
                      "número de px entre 3 y 6 FWHM (menos costura, algo más de ruido junto a las estrellas).")
    if medidas.get("px_sobre_1_pct"):
        avisos.append(f"{medidas['px_sobre_1_pct']} % de píxeles sobre 1.")
    if avisos:
        res["aviso"] = " ".join(avisos)
    res["nota"] = ("HDR lineal en la escala de la corta (se ve más oscura: es normal). FITS nuevo; la imagen cargada no ha "
                   "cambiado. Ábrelo (abrirImagen) y revisa con previa un recorte del núcleo o la estrella más brillante "
                   "(sin escalón ni anillo de color); luego el gradiente sobre la HDR. Leyenda de las medidas: la de "
                   "componerHDR de SetiAstroPilot (costura_pct en el anillo común 2–8 px, nucleo_desvio_corta_pct, "
                   "ruido_anillos.media_4_32 = ruido / el de la larga).")
    return res


LISTA_MULTICAPA = {"restarContinuo": restarContinuo, "alinearMasters": alinearMasters, "revisarRecorte": revisarRecorte,
                   "desmezclarDualBand": desmezclarDualBand, "unirCapas": unirCapas, "componerHDR": componerHDR,
                   "combinarCandidatos": combinarCandidatos, "combinarRGB": combinarRGB,
                   "combinarEstiradoCandidatos": combinarEstiradoCandidatos}
