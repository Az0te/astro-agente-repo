# SirilAstroPilot — herramientas compuestas por paso de la guía (fase 2).
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# Siril tiene una sola imagen cargada, así que "comparar candidatos" se hace así:
#   1. se guarda la imagen tal como está (numpy, tipo de Siril),
#   2. cada candidato se aplica con un comando de Siril (o un programa externo), se mide y se guarda en
#      ~/.sirilastropilot/trabajo/<id>.npy,
#   3. la imagen vuelve a como estaba (set_image_pixeldata),
#   4. aplicarCandidato(id) pone el candidato elegido, con su estado de deshacer.
# Así lo que se aplica es exactamente lo que se midió, y la imagen no cambia hasta que el modelo (o el usuario) elige.
#
# Las medidas siguen los criterios de la guía (fichas de los pasos 9 lineal y 1 no lineal), escritos aquí desde cero
# en Python/numpy sin código de PixInsight, para que los umbrales de la guía sigan valiendo: cielo = mediana de las celdas de 64 px más
# oscuras (10 %), ruido del cielo por diferencias entre vecinos, fallo de estirado = ruido > 15 % del cielo, > 0,05 % de píxeles a 0 o > 0,95, etc.

import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import numpy as np

import herramientas as H
import halo as _halo
import syqon as _syqon
import hiperbolico as _hip
import orton as _orton
import polvo as _polvo
import debil as _debil

TRABAJO = H.DATOS / "trabajo"
CONFIG = H.DATOS / "config.json"
_r = H._r


# --- Utilidades ---------------------------------------------------------------------------------------------

def _config():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _crudo(siril):
    """Píxeles tal cual los da Siril (tipo y orden de filas de Siril), para poder devolverlos después."""
    a = siril.get_image_pixeldata()
    return a


def _pantalla(a, info):
    """Array de Siril -> float32 0–1, (canales, alto, ancho), fila 0 arriba."""
    if a.ndim == 2:
        a = a[np.newaxis, :, :]
    a = a.astype(np.float32, copy=False)
    k = H._escala(info)
    if k != 1.0:
        a = a / np.float32(k)
    if not info["top_down"]:
        a = a[:, ::-1, :]
    return a


def _huella(a):
    """Huella rápida de la imagen para saber si ha cambiado desde una comparación."""
    v = np.ascontiguousarray(a.reshape(-1)[:: max(1, a.size // 200000)])
    return hashlib.sha1(v.tobytes()).hexdigest()[:16] + f"_{a.shape}_{a.dtype}"


def _poner(siril, a, nota):
    """Sustituye los píxeles de la imagen cargada, dejando un estado de deshacer con 'nota'."""
    with siril.image_lock():
        try:
            siril.undo_save_state(nota[:70])
        except Exception:
            pass
        siril.set_image_pixeldata(a)
    H._apilar(siril, nota[:70])                 # deshacer sabrá qué deshace (Siril no lo pone en su historial)


def _restaurar(siril, a):
    with siril.image_lock():
        siril.set_image_pixeldata(a)


# --- Guarda: reducción de ruido lineal antes de estirar (24 nov 2026, como ruido.js f8d2ee7) -------------------------
# En la Paleta7 de IC 1396 (PixInsight) el modelo se saltó el denoise lineal, el igualado de rayas (×2,3–3,8) multiplicó el
# grano y el final quedó con diez veces más grano. Se anota la hora al aplicar un candidato de ruido sobre imagen lineal y
# estirarCandidatos para si no hay ninguno en las últimas 6 h (forzar=True solo si el usuario no quiere ese paso).

def _ruta_ruido_lineal():
    return H.DATOS / "ruido_lineal.json"


def _anotar_ruido_lineal():
    try:
        H.DATOS.mkdir(parents=True, exist_ok=True)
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
    cid = f"{grupo}_{n}"
    np.save(TRABAJO / f"{cid}.npy", a)
    (TRABAJO / f"{cid}.json").write_text(json.dumps(datos, ensure_ascii=False, default=str),
                                         encoding="utf-8")
    return cid


def _mtf(m, x):
    """Función de tonos medios: lleva m a 0,5 (0 → 0, 1 → 1)."""
    return np.where(x <= 0, 0.0, np.where(x >= 1, 1.0, (m - 1) * x / ((2 * m - 1) * x - m)))


def _autoestirar(q, objetivo=0.25, sombras=-2.8):
    """Autoestirado por canal (fondo neutro aunque falte calibrar el color): punto negro a mediana − 2,8 MAD y
    tonos medios para que la mediana quede en 'objetivo'."""
    out = np.empty_like(q, dtype=np.float32)
    for c in range(q.shape[0]):
        x = q[c]
        med = float(np.median(x))
        mad = 1.4826 * float(np.median(np.abs(x - med)))
        c0 = min(max(0.0, med + sombras * mad), 0.99)
        y = np.clip((x - c0) / (1 - c0), 0, 1)
        mn = (med - c0) / (1 - c0)
        out[c] = _mtf(float(_mtf(objetivo, np.float64(mn))) if mn > 0 else 0.5, y)
    return out


def _jpg(q, ruta):
    from PIL import Image
    a = (np.clip(q, 0, 1) * 255 + 0.5).astype(np.uint8)
    img = Image.fromarray(a[0] if a.shape[0] == 1 else np.ascontiguousarray(np.moveaxis(a, 0, -1)))
    img.save(ruta, "JPEG", quality=85)
    return str(ruta)


def _asegurar_restaurado(siril, crudo, huella, r):
    """Tras una comparación la imagen tiene que ser la de partida (si no, aplicarCandidato se niega). En M31 (10 nov 2026)
    una vez no lo era sin causa clara: se comprueba y se repone, avisando."""
    for _ in range(3):
        if _huella(_crudo(siril)) == huella:
            return
        _restaurar(siril, crudo)
        time.sleep(0.5)
    r.setdefault("errores", []).append("La imagen no ha vuelto a como estaba tras la comparación: abre de nuevo la de partida.")


def _params_estirado(q, objetivo=0.25, sombras=-2.8):
    """Punto negro y tonos medios por canal de _autoestirar, para aplicar el MISMO estirado a varias imágenes."""
    ps = []
    for c in range(q.shape[0]):
        x = q[c]
        med = float(np.median(x))
        mad = 1.4826 * float(np.median(np.abs(x - med)))
        c0 = min(max(0.0, med + sombras * mad), 0.99)
        mn = (med - c0) / (1 - c0)
        ps.append((c0, float(_mtf(objetivo, np.float64(mn))) if mn > 0 else 0.5))
    return ps


def _estirar_con(q, ps):
    out = np.empty_like(q, dtype=np.float32)
    for c in range(q.shape[0]):
        c0, m = ps[min(c, len(ps) - 1)]
        out[c] = _mtf(m, np.clip((q[c] - c0) / (1 - c0), 0, 1))
    return out


def _galeria(r, info, base, modo=None, lado=800, original=True):
    """Miniaturas de cada candidato junto a su .npy: el resultado (<id>.jpg) y lo que quita (<id>_quita.jpg), más la
    imagen de partida (r["original"]). Si es lineal, TODAS con el mismo estirado (el de la de partida; en gradiente y
    estrellas, el del recomendado, porque la de partida tiene otro fondo) para que las diferencias se vean de verdad.
    modo: 'modelo' (gradiente), 'estrellas', 'diferencia' (ruido, contraste, saturación, núcleo: añade un recorte al
    100 % del centro, previa_recorte) o None. Marca el recomendado. Si algo falla, la comparación sigue sin galería."""
    for c in r.get("candidatos", []):            # sin avisos repetidos (19 dic 2026: no_cumple doble en gradiente)
        for k in ("no_cumple", "avisos"):
            if isinstance(c.get(k), list):
                c[k] = list(dict.fromkeys(c[k]))
    paso = max(1, int(np.ceil(max(info["alto"], info["ancho"]) / lado)))
    b = base[:, ::paso, ::paso].astype(np.float32)
    cands = r.get("candidatos", [])
    lineal = _lineal(b)
    zona = None
    if modo == "diferencia":
        h, w = base.shape[1], base.shape[2]
        y0, x0 = max(0, h // 2 - 300), max(0, w // 2 - 300)
        zona = (slice(y0, y0 + 600), slice(x0, x0 + 600))
    ps = ps_orig = med_ref = None
    grupo = cands[0]['id'].rsplit('_', 1)[0] if cands and cands[0].get('id') else 'galeria'
    try:
        if lineal:
            # 19 dic 2026: estas líneas estaban detrás del raise (código muerto desde 785f2cf): ps quedaba en None y cada
            # candidato lineal salía con su propio autoestirado, no con el común. Ahora como en SASpro.
            ps_orig = ps = _params_estirado(b)
            if modo in ("modelo", "estrellas") and cands:
                ref = next((c for c in cands if c.get("id") == r.get("recomendado")), cands[0])
                qr = _pantalla(np.load(TRABAJO / f"{ref['id']}.npy", mmap_mode="r"), info)[:, ::paso, ::paso].astype(np.float32)
                ps = _params_estirado(qr)
                med_ref = [float(np.median(qr[k])) for k in range(qr.shape[0])]
        if not original:                        # paletas: la de partida no es comparable
            raise StopIteration
        ver = (lambda q, p: _estirar_con(q, p)) if lineal else (lambda q, p: q)
        o = {"metodo": "Original (de partida)", "previa": _jpg(ver(b, ps_orig), TRABAJO / f"{grupo}_original.jpg")}
        if zona:
            o["previa_recorte"] = _jpg(ver(base[:, zona[0], zona[1]].astype(np.float32), ps_orig),
                                       TRABAJO / f"{grupo}_original_100.jpg")
        r["original"] = o
    except StopIteration:
        pass
    except Exception as e:
        r["original_error"] = str(e)[:120]
    escala_modelo = None
    for c in cands:
        try:
            completo = _pantalla(np.load(TRABAJO / f"{c['id']}.npy", mmap_mode="r"), info)
            q = completo[:, ::paso, ::paso].astype(np.float32)
            lin = _lineal(q)                    # tras estirar, los candidatos ya no son lineales: se ven tal cual
            ps_c = ps
            if modo == "modelo" and ps and lin and med_ref:
                # Gradiente: mismo estirado, con el negro de cada canal anclado al cielo de ESTE candidato. GraXpert
                # iguala el cielo de los canales (pedestal distinto por canal) y con el negro de otro candidato la previa
                # sale roja o negra (SASpro, B33, 15 dic 2026).
                ps_c = [(min(max(0.0, c0 + float(np.median(q[k])) - med_ref[min(k, len(med_ref) - 1)]), 0.99), m)
                        for k, (c0, m) in enumerate(ps[:q.shape[0]])]
            c["previa"] = _jpg(_estirar_con(q, ps_c) if (ps_c and lin) else (_autoestirar(q) if lin else q),
                               TRABAJO / f"{c['id']}.jpg")
            if zona:
                z = completo[:, zona[0], zona[1]].astype(np.float32)
                c["previa_recorte"] = _jpg(_estirar_con(z, ps_orig) if (ps_orig and lin) else z, TRABAJO / f"{c['id']}_100.jpg")
            if modo:
                d = b - q
                if modo == "modelo":            # el fondo restado, con la misma escala en todos para comparar cuánto quita
                    d = d - np.median(d, axis=(1, 2), keepdims=True)   # sin el pedestal de cada canal: la forma del modelo
                    if escala_modelo is None:
                        escala_modelo = (np.percentile(d, 1, axis=(1, 2), keepdims=True), np.percentile(d, 99, axis=(1, 2), keepdims=True))
                    lo, hi = escala_modelo
                    v = (d - lo) / np.maximum(hi - lo, 1e-9)
                elif modo == "estrellas":
                    v = _autoestirar(np.clip(d, 0, 1), objetivo=0.08)
                else:                           # diferencia amplificada sobre gris
                    s = 1.4826 * float(np.median(np.abs(d - np.median(d)))) or 1e-6
                    v = 0.5 + d / (8 * s)
                c["previa_quita"] = _jpg(v, TRABAJO / f"{c['id']}_quita.jpg")
        except Exception as e:
            c["previa_error"] = str(e)[:120]
        if c.get("id") == r.get("recomendado"):
            c["recomendado"] = True
    try:                                        # plancha para el modelo (19 dic 2026); las sueltas siguen en el JSON
        import plancha as _plancha
        _plancha.hacer(r, TRABAJO)
    except Exception as e:
        r["plancha_error"] = str(e)[:120]
    return r


def _limpiar_grupo(grupo):
    TRABAJO.mkdir(parents=True, exist_ok=True)
    for f in TRABAJO.glob(f"{grupo}_*"):
        try:
            f.unlink()
        except OSError:
            pass


def _lum(p):
    return p.mean(axis=0) if p.shape[0] > 1 else p[0]


def _binar(x, b):
    h, w = x.shape[0] // b * b, x.shape[1] // b * b
    return x[:h, :w].reshape(h // b, b, w // b, b).mean(axis=(1, 3))


def _celdas(L, S=64):
    """Medianas de celdas S×S (submuestreadas a 1 de cada 2 píxeles)."""
    h, w = L.shape[0] // S * S, L.shape[1] // S * S
    c = L[:h:2, :w:2].reshape(h // S, S // 2, w // S, S // 2).transpose(0, 2, 1, 3).reshape(h // S, w // S, -1)
    return np.median(c, axis=2)


def _cielo(p, S=64):
    """Criterios de la ficha de estirado: cielo, ruido relativo, percentiles y píxeles a 0 / > 0,95."""
    L = _lum(p)
    m = _celdas(L, S)
    ys, xs = np.nonzero(m > 1e-6)                     # fuera bordes negros del registro o recorte
    vals = m[ys, xs]
    orden = np.argsort(vals)
    k = max(5, int(len(vals) * 0.10))
    sel = orden[:k]
    cielo = float(np.median(vals[sel]))
    dif = []
    for j in sel:
        y0, x0 = ys[j] * S, xs[j] * S
        blk = L[y0:y0 + S, x0:x0 + S]
        dif.append(np.abs(blk[:, 1::2] - blk[:, 0:-1:2]).ravel())
    ruido = float(np.median(np.concatenate(dif))) / (0.6745 * np.sqrt(2)) if dif else 0.0
    muestra = L.ravel()[::17]
    pc = np.percentile(muestra, [50, 90, 99, 99.9])
    n = p.size
    return {
        "cielo": _r(cielo, 4), "ruido_rel": _r(ruido / max(cielo, 1e-6), 3),
        "mediana": _r(pc[0], 4), "p90": _r(pc[1], 4), "p99": _r(pc[2], 4), "p999": _r(pc[3], 4),
        "cero_pct": _r(100.0 * float((p <= 0.0001).sum()) / n, 4), "alto_pct": _r(100.0 * float((p >= 0.95).sum()) / n, 4),
        "_celdas": (ys[sel], xs[sel], S),
    }


def _cielo_por_canal(p, celdas):
    ys, xs, S = celdas
    r = []
    for c in range(p.shape[0]):
        v = np.concatenate([p[c, y * S:(y + 1) * S:2, x * S:(x + 1) * S:2].ravel() for y, x in zip(ys, xs)])
        r.append(float(np.median(v)))
    return r


def _dominante_zonas(p, S=64, fraccion=0.4):
    """Color del cielo por zonas (3×3): en cada zona, las celdas de cielo (el 40 % más oscuro de la imagen) por canal, y
    (máx − mín) / media en %. La dominante de siempre mira sólo el 10 % más oscuro y no ve un cielo neutro en los huecos
    y teñido en el resto (M31, 17 dic 2026: Sonnet B/G 1,15–1,27 y Opus R/G 1,8 en las esquinas con dominante 0)."""
    if p.shape[0] != 3:
        return None
    L = _lum(p)
    m = _celdas(L, S)
    ys, xs = np.nonzero(m > 1e-6)
    if ys.size < 9:
        return None
    vals = m[ys, xs]
    sel = vals <= np.percentile(vals, 100 * fraccion)
    ys, xs = ys[sel], xs[sel]
    H, W = m.shape
    nomY, nomX = ["arriba", "centro", "abajo"], ["izquierda", "centro", "derecha"]
    zonas = []
    for zy in range(3):
        for zx in range(3):
            k = (ys * 3 // H == zy) & (xs * 3 // W == zx)
            if k.sum() < 3:
                continue
            c = [float(np.median(np.concatenate([p[ch, y * S:(y + 1) * S:2, x * S:(x + 1) * S:2].ravel()
                                                 for y, x in zip(ys[k], xs[k]) ]))) for ch in range(3)]
            med = sum(c) / 3
            if med <= 1e-6:
                continue
            zonas.append({"zona": f"{nomY[zy]}-{nomX[zx]}" if (zy, zx) != (1, 1) else "centro",
                          "RGB": [_r(v, 4) for v in c], "dominante_pct": _r(100 * (max(c) - min(c)) / med, 1),
                          "canal_alto": "RGB"[int(np.argmax(c))]})
    if not zonas:
        return None
    peor = max(zonas, key=lambda z: z["dominante_pct"])
    return {"max_pct": peor["dominante_pct"], "zona": peor["zona"], "canal_alto": peor["canal_alto"],
            "zonas": sorted(zonas, key=lambda z: -z["dominante_pct"])[:3]}


def _sin_privado(d):
    return {k: v for k, v in d.items() if not k.startswith("_")}


def _lineal(p):
    return float(np.median(_lum(p))) < 0.05


def _lineal_final(p):
    """Para exportar: mediana < 0,05 sola no basta, un final con el cielo en 0,02–0,03 (lo que pide fondoCandidatos) se
    tomaba por lineal y se saltaba los controles del cometa (Lemmon SAS, 27-nov). Lineal = mediana baja Y p99 bajo."""
    sub = p[:, ::8, ::8] if p.ndim == 3 else p[::8, ::8]
    return _lineal(sub) and float(np.percentile(_lum(sub), 99)) < 0.12


def _log_nuevo(siril, antes):
    """Líneas del registro de Siril escritas después de 'antes' (texto completo anterior)."""
    t = siril.get_siril_log() or ""
    nuevo = t[len(antes):] if t.startswith(antes[:200]) else t[-4000:]
    ls = []
    for l in nuevo.splitlines():
        l = _HORA.sub("", l.replace("\x00", "").strip()).strip()
        if l and not l.startswith(("Ejecutando comando", "Running command")):
            ls.append(l)
    return ls


_HORA = re.compile(r"^\d{1,2}:\d{2}:\d{2}:\s*")


def _comprobar_bordes(p, ignorar):
    L = _lum(p)
    med = float(np.median(L))
    p95, _, cunas = H._zonas_vacias(L, med)
    # Un par de columnas sueltas (0,006 % tras alinearMasters, IC 1396 14 nov 2026) no son cuñas: recortar sólo el RGB
    # lo dejaba de otro tamaño que las capas y la paleta ya no se podía montar.
    if not ignorar and ((max(p95.values()) > 2 and cunas > 0.05) or cunas > 0.2):
        raise RuntimeError(
            f"La imagen tiene zonas sin datos (cuñas del registrado: {cunas} % del campo; p95 por lado {p95}). "
            "Recórtalas antes con recortarBordes (Paso 5): el modelo de fondo intentaría ajustar el relleno y falsearía todo.")


# --- L5: recortar bordes sin datos --------------------------------------------------------------------------

def _rect_con_datos(datos, ancho, alto, margen=8, tolerancia_pct=0.01, b=4):
    """Rectángulo más grande (x0, y0, x1, y1) sin cuñas a partir de una máscara de píxeles con datos: se van quitando
    filas o columnas del borde peor hasta que lo que queda tiene menos de 'tolerancia_pct' % sin datos."""
    malo = 1.0 - _binar(datos.astype(np.float32), b)
    h, w = malo.shape
    y0, y1, x0, x1 = 0, h, 0, w
    tol = tolerancia_pct / 100.0
    for _ in range(h + w):
        sub = malo[y0:y1, x0:x1]
        if sub.size == 0:
            raise RuntimeError("No queda ninguna zona con datos: revisa la imagen.")
        if sub.mean() <= tol:
            break
        bordes = {"arriba": sub[0, :].mean(), "abajo": sub[-1, :].mean(), "izquierda": sub[:, 0].mean(), "derecha": sub[:, -1].mean()}
        lado = max(bordes, key=bordes.get)
        if lado == "arriba":
            y0 += 1
        elif lado == "abajo":
            y1 -= 1
        elif lado == "izquierda":
            x0 += 1
        else:
            x1 -= 1
    m = int(margen)
    return x0 * b + m, y0 * b + m, min(ancho, x1 * b) - m, min(alto, y1 * b) - m


def recortarBordes(siril, margen=8, tolerancia_pct=0.01, aplicar=True):
    """Busca el rectángulo más grande sin cuñas sin datos y recorta (comando crop de Siril, con deshacer)."""
    info = H._info(siril)
    p = H._pixeles(siril, info)
    L = _lum(p)
    med = float(np.median(L))
    datos = H._con_datos(L, med)
    b = 4
    malo = 1.0 - _binar(datos.astype(np.float32), b)          # fracción sin datos por celda b×b
    # Sólo cuenta lo vacío conectado con el borde (las cuñas de alinear entran desde fuera). Con el cielo bajo (0,05),
    # el polvo oscuro del interior recortado a 0 parecía «sin datos» y, como la tolerancia es sobre toda la imagen,
    # IC 1396 c6 pasaba de 3568 a 2236 px de alto (15 nov 2026).
    vacio = malo > 0.5
    con = np.zeros_like(vacio)
    con[0, :], con[-1, :] = vacio[0, :], vacio[-1, :]
    con[:, 0] |= vacio[:, 0]
    con[:, -1] |= vacio[:, -1]
    for _ in range(sum(vacio.shape)):
        n = con.copy()
        n[1:] |= con[:-1]; n[:-1] |= con[1:]; n[:, 1:] |= con[:, :-1]; n[:, :-1] |= con[:, 1:]
        n &= vacio
        if (n == con).all():
            break
        con = n
    malo = malo * con
    h, w = malo.shape
    y0, y1, x0, x1 = 0, h, 0, w
    tol = tolerancia_pct / 100.0
    for _ in range(h + w):
        sub = malo[y0:y1, x0:x1]
        if sub.size == 0:
            raise RuntimeError("No queda ninguna zona con datos: revisa la imagen.")
        if sub.mean() <= tol:
            break
        bordes = {"arriba": sub[0, :].mean(), "abajo": sub[-1, :].mean(), "izquierda": sub[:, 0].mean(), "derecha": sub[:, -1].mean()}
        lado = max(bordes, key=bordes.get)
        if lado == "arriba":
            y0 += 1
        elif lado == "abajo":
            y1 -= 1
        elif lado == "izquierda":
            x0 += 1
        else:
            x1 -= 1
    m = int(margen)
    X0, Y0 = x0 * b + m, y0 * b + m
    X1, Y1 = min(info["ancho"], x1 * b) - m, min(info["alto"], y1 * b) - m
    W, Hh = X1 - X0, Y1 - Y0
    if W < info["ancho"] * 0.5 or Hh < info["alto"] * 0.5:
        raise RuntimeError(f"El recorte dejaría menos de la mitad de la imagen ({W}×{Hh}): revisa las cuñas con previa antes de recortar.")
    r = {"antes": [info["ancho"], info["alto"]], "rect": [X0, Y0, X1, Y1], "despues": [W, Hh],
         "quita_px": {"izquierda": X0, "derecha": info["ancho"] - X1, "arriba": Y0, "abajo": info["alto"] - Y1}}
    if not aplicar:
        r["aplicado"] = False
        return r
    # crop de Siril: x, y de la esquina superior izquierda como se ve en pantalla.
    siril.cmd("crop", str(X0), str(Y0), str(W), str(Hh))
    info2 = H._info(siril)
    p2 = H._pixeles(siril, info2)
    L2 = _lum(p2)
    p95, _, cunas = H._zonas_vacias(L2, float(np.median(L2)))
    r.update(aplicado=True, imagen=info2, cunas_pct_despues=cunas, bordes_p95_despues=p95)
    if cunas > 0.05:
        r["aviso"] = "Siguen quedando zonas sin datos después de recortar: comprueba con previa (¿orientación del recorte?)."
    return r


# --- L8: astrometría ----------------------------------------------------------------------------------------

def _sexa(v, horas):
    """'hh:mm:ss' (AR, horas) o 'dd:mm:ss' (Dec) o grados decimales → grados."""
    v = str(v).strip()
    if ":" not in v:
        return float(v)
    signo = -1.0 if v.startswith("-") else 1.0
    partes = [abs(float(x)) for x in v.lstrip("+-").split(":")]
    g = sum(x / 60 ** i for i, x in enumerate(partes))
    return signo * g * (15.0 if horas else 1.0)


def _normalizar_centro(centro):
    """'5h28m36s,+33d59m49s', '5h58m +44°', '5:28:36 +33:59:49' → '5:28:36,+33:59:49' (lo que entiende platesolve)."""
    c = str(centro).strip().replace("′", "'").replace("″", '"').replace("º", "°")
    c = re.sub(r"(\d)\s*[hd°]\s*", r"\1:", c, flags=re.I)
    c = re.sub(r"(\d)\s*(?:m|'(?!'))\s*", r"\1:", c, flags=re.I)
    c = re.sub(r"(\d(?:\.\d+)?)\s*(?:s|\"|'')", r"\1", c, flags=re.I)
    c = re.sub(r":+(?=[\s,]|$)", "", c)
    c = re.sub(r"\s*,\s*|\s+", ",", c.strip())
    return c


def _distancia_grados(a1, d1, a2, d2):
    a1, d1, a2, d2 = map(np.radians, (a1, d1, a2, d2))
    c = np.sin(d1) * np.sin(d2) + np.cos(d1) * np.cos(d2) * np.cos(a1 - a2)
    return float(np.degrees(np.arccos(np.clip(c, -1, 1))))


def _numero_texto(v, nombre):
    """Número de un parámetro que el modelo pudo mandar como texto ("530 mm", "3,76 µm", "/px 1.52")."""
    if v is None or v == "" or isinstance(v, bool):
        return None, ""
    if isinstance(v, (int, float)):
        return float(v), ""
    txt = str(v).strip().lower()
    m = re.search(r"\d+(?:[.,]\d+)?(?:e-?\d+)?|[.,]\d+", txt)
    if not m:
        raise ValueError(f"{nombre} {v!r}: no hay ningún número.")
    return float(m.group(0).replace(",", ".")), txt


def _escala_texto(v):
    """Escala dada por el modelo -> ("/px float o None, aviso o None). Acepta número o texto ("1.52", "1,52 \"/px",
    "/px 0.0062"). 30 nov 2026 (SASpro con LFM2.5): llegó "/px 0.0062" y luego 0.0062, que son grados por píxel o nada.
    Un número < 0,1 que por 3600 da una escala razonable se toma por °/px y se convierte."""
    x, txt = _numero_texto(v, "escala")
    if x is None:
        return None, None
    aviso = None
    if x > 0 and ("°" in txt or "deg" in txt or "grad" in txt or (x < 0.1 and 0.1 <= x * 3600 <= 30)):
        aviso = f"escala {v!r} parece grados por píxel: se usa {x * 3600:.3f} \"/px (× 3600)."
        x *= 3600
    elif x > 0 and (("'" in txt and '"' not in txt) or "arcmin" in txt) and 0.1 <= x * 60 <= 30:
        aviso = f"escala {v!r} parece minutos de arco por píxel: se usa {x * 60:.3f} \"/px (× 60)."
        x *= 60
    return x, aviso


def _wcs(siril):
    """Astrometría de la imagen cargada: {"wcs": bool, "escala": "/px o None}. Siril sólo pone PLTSOLVD cuando resuelve
    él: un master con WCS válida en la cabecera (de otro programa) daba pltsolvd falso y SPCC se negaba (IC 405 de
    SetiAstro, 19 nov 2026). Se prueba también convirtiendo dos píxeles a coordenadas."""
    k = None
    try:
        k = siril.get_image_keywords()
    except Exception:
        pass
    out = {"wcs": bool(getattr(k, "pltsolvd", False)) if k else False, "escala": None}
    try:
        info = H._info(siril)
        cx, cy = info["ancho"] / 2.0, info["alto"] / 2.0
        a = siril.pix2radec(cx, cy)
        b = siril.pix2radec(cx + 100.0, cy)
        if a and b:
            out["wcs"] = True
            out["escala"] = _r(_distancia_grados(a[0], a[1], b[0], b[1]) * 3600.0 / 100.0, 4)
    except Exception:
        pass
    return out


def resolverAstrometria(siril, forzar=False, focal=None, pixel=None, centro=None, catalogo=None, astrometrynet=False,
                        reducir=False, escala=None):
    """Plate solve con platesolve de Siril. No cambia los píxeles (-noflip)."""
    H._hay_imagen(siril)
    focal, _ = _numero_texto(focal, "focal")
    pixel, _ = _numero_texto(pixel, "pixel")
    # Píxel y focal: los de la cabecera mandan. 11 nov 2026: un modelo local pasó 2,35 µm para una cámara de 3,76 µm.
    try:
        k0 = siril.get_image_keywords()
        px_cab = float(k0.pixel_size_x or 0) * max(1, int(k0.binning_x or 1)) if k0 else 0.0
        fo_cab = float(k0.focal_length or 0) if k0 else 0.0
    except Exception:
        px_cab = fo_cab = 0.0
    # Escala ("/px): platesolve no la toma directa; se pasa como focal = 206,265 × píxel / escala. La de la cabecera
    # (FOCALLEN × XPIXSZ) manda; una dada fuera de 0,1–30 "/px se rechaza.
    esc_cab = 206.265 * px_cab / fo_cab if px_cab and fo_cab else None
    avisos = []
    esc_dada, aviso = _escala_texto(escala)
    if aviso:
        avisos.append(aviso)
    if esc_dada is not None:
        if not (0.1 <= esc_dada <= 30):
            raise ValueError(f"escala {escala!r} = {esc_dada:g} \"/px no es razonable (entre 0,1 y 30 \"/px)." + (
                f" La de la cabecera es {esc_cab:.3f} \"/px: no pases escala." if esc_cab else
                " La cabecera no trae focal: pide al usuario la focal del telescopio (mm) y pásala en focal."))
        if esc_cab and abs(esc_dada - esc_cab) / esc_cab > 0.15:
            avisos.append(f"escala {esc_dada:.3f} \"/px no cuadra con la de la cabecera ({esc_cab:.3f}): se usa la de la cabecera.")
        elif not focal:
            px_e = pixel or px_cab
            if not px_e:
                raise ValueError("Para usar escala hace falta el píxel: la cabecera no trae XPIXSZ; pasa pixel (µm) o focal (mm).")
            focal = round(206.265 * px_e / esc_dada, 1)
            fo_cab = 0.0 if not esc_cab else fo_cab          # sin FOCALLEN no hay con qué comparar
            avisos.append(f"escala {esc_dada:.3f} \"/px con píxel {px_e:g} µm: focal {focal} mm.")
    if pixel and px_cab and abs(float(pixel) - px_cab) / px_cab > 0.05:
        raise ValueError(f"La cabecera dice píxel {px_cab:g} µm (XPIXSZ × binning) y has pasado {float(pixel):g}: no pases pixel "
                         "(se toma de la cabecera) salvo que el usuario diga que la cabecera está mal.")
    if focal and fo_cab and abs(float(focal) - fo_cab) / fo_cab > 0.10:
        raise ValueError(f"La cabecera dice focal {fo_cab:g} mm y has pasado {float(focal):g}: no pases focal salvo que el "
                         "usuario diga que la cabecera está mal (reductor o corrector nuevos).")
    args = []
    # -force va al final: Siril espera el centro como primer argumento («Argument error» con -force delante; 16 nov 2026).
    # Centro: el de la cabecera manda. 11 nov 2026: el modelo se inventó 2h19m para un objeto que está a 21h39m (la
    # cabecera lo traía bien) y la astrometría no resolvió. Un centro a más de 2° de la cabecera se ignora con aviso.
    try:
        ar_cab = float(k0.ra) if k0 and k0.ra is not None else None
        de_cab = float(k0.dec) if k0 and k0.dec is not None else None
    except Exception:
        ar_cab = de_cab = None
    if ar_cab is not None and de_cab is not None and ar_cab == 0 and de_cab == 0:
        ar_cab = de_cab = None
    aviso_centro = None
    if centro:
        c = _normalizar_centro(centro)
        if not all(ch.isdigit() or ch in ".,:+-" for ch in c) or c.count(",") != 1:
            # IC 405 (20–21 nov 2026): Qwen pasó «5h58m,+44d» y «5h28m36s,+33:59:49»; con la cabecera se sigue sin él.
            if ar_cab is None:
                raise ValueError("centro: 'AR,Dec' en grados o 'hh:mm:ss,+dd:mm:ss' (o no lo pases: se usa el de la cabecera).")
            aviso_centro = f"Centro {centro} no se entiende ('AR,Dec' en grados o 'hh:mm:ss,+dd:mm:ss'): se usa el de la cabecera."
            c = ""
        ar, de = c.split(",")
        if de and de[0] not in "+-":                    # Siril 1.4.5 rechazó "324.7,57.5" (sin signo en la Dec)
            c = f"{ar},+{de}"
            de = "+" + de
        if ar_cab is not None:
            try:
                ar_m, de_m = _sexa(ar, horas=True), _sexa(de, horas=False)
                d = _distancia_grados(ar_m, de_m, ar_cab, de_cab)
            except Exception:
                d = None
            if d is None or d > 2.0:
                aviso_centro = (f"Centro {centro} ignorado: está a {_r(d, 1) if d is not None else '?'}° del de la cabecera "
                                f"(AR {_r(ar_cab, 4)}°, Dec {_r(de_cab, 4)}°). Se usa el de la cabecera.")
                c = None
        if c:
            args.append(c)
    if ar_cab is not None and not any(a and a[0].isdigit() for a in args):
        args.append(f"{ar_cab:.5f},{de_cab:+.5f}")
    # La escala de una WCS que ya trae la imagen manda sobre focal × píxel de la cabecera. IC 405 de SetiAstro (19 nov
    # 2026): FOCALLEN 507 mm y 3,76 µm dan 1,53"/px, pero la WCS (y PixInsight) dicen 2,01"/px; platesolve buscaba a
    # una escala equivocada y no resolvía nunca.
    w0 = _wcs(siril)
    if w0["wcs"] and not forzar:
        return {"resuelta": True, "ya_tenia": True, "escala_arcsec_px": w0["escala"],
                "nota": "La imagen ya trae astrometría válida (WCS de la cabecera): no hace falta resolver. Sigue con el color."}
    aviso_escala = None
    px_uso = float(pixel) if pixel else px_cab
    if not focal and w0["escala"]:
        if not px_uso:                 # sin píxel en la cabecera Siril toma el de Preferencias (que no vemos): para la
            px_uso = pixel = 3.76      # escala sólo cuenta focal/píxel, así que se pasan los dos
        f_wcs = 206.265 * px_uso / w0["escala"]
        if not fo_cab or abs(f_wcs - fo_cab) / f_wcs > 0.10:
            focal = round(f_wcs, 1)
            aviso_escala = (f"Focal de la cabecera {fo_cab:g} mm no cuadra con la escala de la WCS ({w0['escala']}\"/px): "
                            f"se usa {focal} mm.")
    if focal:
        args.append(f"-focal={float(focal)}")
    if pixel:
        args.append(f"-pixelsize={float(pixel)}")
    if catalogo:
        if not str(catalogo).isalnum():
            raise ValueError("catalogo no válido.")
        args.append(f"-catalog={catalogo}")
    if astrometrynet:
        args.append("-localasnet")
    if reducir:
        args.append("-downscale")
    # -noflip: sin él, Siril voltea en vertical la imagen resuelta si la ve «al revés» y deja de casar con las capas
    # de banda estrecha ya separadas (IC 405, 19 nov 2026: RGB y Hα con correlación 0,00, 0,77 volteando; combinar
    # se negó y Qwen acabó en una paleta HOO).
    args.append("-noflip")
    if forzar:
        args.append("-force")
    antes = siril.get_siril_log() or ""
    t0 = time.perf_counter()
    try:
        siril.cmd("platesolve", *args)
        ok = True
    except Exception as e:
        ok, err = False, str(e)
    k = siril.get_image_keywords()
    r = {"resuelta": ok and (bool(getattr(k, "pltsolvd", False)) or _wcs(siril)["wcs"]), "segundos": _r(time.perf_counter() - t0, 1),
         "comando": " ".join(["platesolve", *args])}
    if k:
        r.update(ar=_r(k.ra, 5) if k.ra is not None else None, dec=_r(k.dec, 5) if k.dec is not None else None,
                 focal=_r(k.focal_length, 1), pixel=_r(k.pixel_size_x, 2))
    r["registro"] = [l for l in _log_nuevo(siril, antes) if "[SirilAstroPilot]" not in l][-12:]
    if aviso_centro:
        r["aviso"] = aviso_centro
    if aviso_escala:
        r["aviso_escala"] = aviso_escala
    if avisos:
        r["avisos"] = avisos
    if esc_cab:
        r["escala_cabecera"] = _r(esc_cab, 3)
    if not ok:
        r["error"] = err
    if not r["resuelta"] and any("remote catalogue" in l or "libcurl" in l for l in r["registro"]):
        r["consejo"] = ("No se ha podido descargar el catálogo de estrellas (servidor VizieR caído o sin conexión): no es "
                        "problema de la imagen. Repite más tarde o instala en Siril el catálogo local de Gaia "
                        "(script Catalog_Installer) y usa catalogo: \"localgaia\".")
        r["registro"] = [l[:300] for l in r["registro"]]
    elif not r["resuelta"]:
        c = []
        if not fo_cab and not focal:
            c.append("La cabecera no trae FOCALLEN: pide al usuario la focal del telescopio (mm) y pásala en focal (o la "
                     "escala en \"/px en escala); sin ella Siril busca a una escala equivocada.")
        elif esc_cab and not focal:
            c.append(f"Ya se usó la escala de la cabecera ({esc_cab:.3f} \"/px): no la cambies a ciegas.")
        if not px_cab and not pixel:
            c.append("La cabecera no trae XPIXSZ: pasa pixel (µm) de la cámara.")
        if not any(a[:1].isdigit() for a in args):
            c.append("Sin coordenadas en la cabecera: pasa centro (AR,Dec) del objeto (de simbad con su nombre; pregunta "
                     "al usuario qué objeto es si no lo sabes).")
        c.append("Con focal, píxel y centro correctos y aun así sin solución: astrometrynet: true (Astrometry.net local, "
                 "si está instalado) resuelve a ciegas. No repitas cambiando la escala al azar.")
        r["consejo"] = " ".join(c)
    return r


# --- L9: gradiente ------------------------------------------------------------------------------------------

def _ajuste_poli(Z, mascara, grado=2):
    """Polinomio 2D de 'grado' ajustado en los píxeles de 'mascara' (mínimos cuadrados). Devuelve la superficie."""
    h, w = Z.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    xx, yy = xx / w - 0.5, yy / h - 0.5
    terminos = [np.ones_like(xx)]
    for g in range(1, grado + 1):
        for i in range(g + 1):
            terminos.append(xx ** (g - i) * yy ** i)
    A = np.stack([t[mascara] for t in terminos], axis=1)
    coef, *_ = np.linalg.lstsq(A, Z[mascara].astype(np.float64), rcond=None)
    return sum(c * t for c, t in zip(coef, terminos))


def _rango_rejilla(Z, cielo):
    """Rango de las medianas del cielo en una rejilla 4×3 (gradiente que queda)."""
    h, w = Z.shape
    m = []
    for f in range(3):
        for c in range(4):
            sub = Z[f * h // 3:(f + 1) * h // 3, c * w // 4:(c + 1) * w // 4]
            mk = cielo[f * h // 3:(f + 1) * h // 3, c * w // 4:(c + 1) * w // 4]
            if mk.sum() > 20:
                m.append(float(np.median(sub[mk])))
    return (max(m) - min(m)) if len(m) >= 2 else float("nan")



def _esquinas(Z, valido, obj):
    """Cuatro esquinas frente al centro (27 nov 2026, Lemmon: esquinas de abajo negras por un viñeteo mal corregido):
    mediana de una caja de 1/10 del lado en cada esquina (sin objeto) menos la del centro, en σ del ruido fino del
    cielo (paso alto de la imagen binada). Devuelve ([si, sd, ii, id], σ)."""
    h, w = Z.shape
    k = max(4, min(h, w) // 10)
    ok = valido & ~obj
    def med(ys, xs):
        a, m = Z[ys, xs], ok[ys, xs]
        return float(np.median(a[m])) if m.sum() >= 8 else float(np.median(a))
    c = med(slice(h // 2 - k, h // 2 + k), slice(w // 2 - k, w // 2 + k))
    hp = (Z - _caja(Z, 2))[ok]
    s = 1.4826 * float(np.median(np.abs(hp - np.median(hp)))) if hp.size else 0.0
    e = [med(slice(0, k), slice(0, k)) - c, med(slice(0, k), slice(w - k, w)) - c,
         med(slice(h - k, h), slice(0, k)) - c, med(slice(h - k, h), slice(w - k, w)) - c]
    return e, s


def _bordes(Z, valido, obj):
    """Cuatro bordes enteros frente al centro (11 dic 2026, Hα de LBN 788: el flat dejaba los dos lados un 1 % más
    claros, el ABE 1 los dejó y al estirar salieron dos bandas verticales; las esquinas no lo veían). Mediana de una
    franja de 1/16 del lado (sin el 1 % del filo ni las esquinas, sin objeto) menos la del centro, en σ del ruido fino
    como _esquinas. Devuelve ([izq., dcha., arriba, abajo], σ)."""
    h, w = Z.shape
    kx, ky = max(4, w // 16), max(4, h // 16)
    mx, my = max(1, w // 100), max(1, h // 100)
    ok = valido & ~obj
    def med(ys, xs):
        a, m = Z[ys, xs], ok[ys, xs]
        return float(np.median(a[m])) if m.sum() >= 8 else float(np.median(a))
    k = max(4, min(h, w) // 10)
    c = med(slice(h // 2 - k, h // 2 + k), slice(w // 2 - k, w // 2 + k))
    hp = (Z - _caja(Z, 2))[ok]
    s = 1.4826 * float(np.median(np.abs(hp - np.median(hp)))) if hp.size else 0.0
    fy, fx = slice(ky, h - ky), slice(kx, w - kx)
    e = [med(fy, slice(mx, mx + kx)) - c, med(fy, slice(w - mx - kx, w - mx)) - c,
         med(slice(my, my + ky), fx) - c, med(slice(h - my - ky, h - my), fx) - c]
    return e, s

def _preparar_gradiente(p, b=8):
    L = _binar(_lum(p), b)
    med = float(np.median(L))
    valido = L > max(1e-6, 0.25 * med)
    v = L[valido]
    m2 = float(np.median(v))
    sig = 1.4826 * float(np.median(np.abs(v - m2)))
    # Objeto: lo que sobresale del fondo después de quitar un plano grueso (el gradiente no cuenta como objeto).
    plano = _ajuste_poli(L, valido & (L < m2 + 2 * sig), 1)
    res = L - plano
    s2 = 1.4826 * float(np.median(np.abs(res[valido] - np.median(res[valido]))))
    obj = valido & (res > 3 * s2)
    # dilatar el objeto un poco (vecinos 3×3) para que los bordes no cuenten como cielo
    o = obj.copy()
    o[1:, :] |= obj[:-1, :]; o[:-1, :] |= obj[1:, :]; o[:, 1:] |= obj[:, :-1]; o[:, :-1] |= obj[:, 1:]
    # Cielo: el 25 % de las celdas de 64 px (enteras con datos, sin cuñas) con menor residuo tras el plano.
    # "Todo lo que no supera 3σ" metía la nebulosa débil cuando el objeto llena el campo y el gradiente
    # restante salía alto aunque el fondo quedara plano.
    k = max(1, 64 // b)
    hc, wc = res.shape[0] // k, res.shape[1] // k
    rc = res[:hc * k, :wc * k].reshape(hc, k, wc, k).transpose(0, 2, 1, 3).reshape(hc, wc, -1)
    vc = valido[:hc * k, :wc * k].reshape(hc, k, wc, k).all(axis=(1, 3))
    medc = np.median(rc, axis=2)
    cel = np.zeros_like(vc)
    if vc.sum() >= 8:
        umbral = np.percentile(medc[vc], 25)
        cel = vc & (medc <= umbral)
    oscuras = np.zeros_like(valido)
    oscuras[:hc * k, :wc * k] = np.repeat(np.repeat(cel, k, 0), k, 1)
    cielo = oscuras & valido
    if cielo.sum() < 50:                                  # imagen muy pequeña: criterio anterior
        cielo = valido & ~o
    # Cuánto del campo tiene señal: celdas cuyo residuo supera al cuarto más oscuro en más de 5 veces su dispersión.
    lleno = None
    if cel.any():
        q = medc[cel]
        s_q = 1.4826 * float(np.median(np.abs(q - np.median(q))))
        lleno = 100.0 * float((medc[vc] > float(np.max(q)) + 5 * max(s_q, 1e-9)).mean())
    O2 = _ajuste_poli(L, cielo, 2)
    return {"L": L, "valido": valido, "obj": o, "cielo": cielo, "rango0": _rango_rejilla(L, cielo), "esq0": _esquinas(L, valido, o),
            "plano0": _amplitud_plano(L, cielo, valido),
            "objeto_campo_pct": lleno if lleno is not None else 100.0 * float(o.sum()) / max(int(valido.sum()), 1),
            "senal_obj": float((L - O2)[o].sum()), "O_hp": L - O2, "b": b}


def _amplitud_plano(Z, cielo, valido):
    """Gradiente del cielo = recorrido (p98 − p2) del plano ajustado a las celdas de cielo. Un gradiente es liso y casi
    plano; la estructura de una nebulosa que llena el campo apenas entra en un plano y sí en el rango de una rejilla."""
    P = _ajuste_poli(Z, cielo, 1)[valido]
    return float(np.percentile(P, 98) - np.percentile(P, 2))


def _medir_gradiente(base, pc):
    """Criterios de la ficha de gradiente: copia_objeto, objeto_quitado_pct, gradiente_restante."""
    C = _binar(_lum(pc), base["b"])
    M = base["L"] - C                                    # modelo de fondo que se ha restado
    v, cielo, obj = base["valido"], base["cielo"], base["obj"]
    # Algunos programas reescalan toda la imagen al corregir (el ABE de SASpro normaliza a máximo 1: × 0,998). Ese
    # factor uniforme deja en M una copia α·L de la imagen, estrellas incluidas, y la correlación sale ≈ 1 aunque el
    # modelo sea un polinomio limpio. α se mide en la escala de las estrellas y se quita antes de correlacionar.
    alfa = _escala_uniforme(M, base["L"], v)
    Ms = M - alfa * base["L"]
    M2 = _ajuste_poli(Ms, v, 2)                          # lo liso del modelo (un gradiente lo es)
    m_hp = (Ms - M2)[v]
    o_hp = base["O_hp"][v]
    corr = float(np.corrcoef(m_hp, o_hp)[0, 1]) if m_hp.std() > 1e-12 and o_hp.std() > 1e-12 else 0.0
    exceso = M - _ajuste_poli(M, cielo, 2)               # lo que el modelo tiene de más sobre el objeto
    come = 100.0 * float(exceso[obj].sum()) / base["senal_obj"] if base["senal_obj"] > 0 and obj.any() else float("nan")
    irreg = _rango_rejilla(C, cielo) / base["rango0"] if base["rango0"] and base["rango0"] > 0 else float("nan")
    resid = _amplitud_plano(C, cielo, v) / base["plano0"] if base["plano0"] > 0 else float("nan")
    # Estructura de escala grande que queda (igual que medidas.medir_gradiente de SetiAstroPilot): un modelo que se come
    # la nebulosa extensa la baja (IC 1396 c8: el polinomio 2 dejó el OIII un 23 % más plano y con más grano al estirar).
    rc = C - _ajuste_poli(C, v, 1)
    est = 1.4826 * float(np.median(np.abs(rc[v] - np.median(rc[v])))) if v.any() else float("nan")
    return {"copia_objeto": _r(corr, 3), "objeto_quitado_pct": _r(come, 1), "gradiente_restante": _r(resid, 3),
            "irregularidad_cielo": _r(irreg, 3), "negativos_pct": _r(100.0 * float((pc < 0).mean()), 3),
            "escala_pct": _r(100.0 * alfa, 2), "estructura_grande": _r(est, 8), **_medir_esquinas(base, C)}


def _bordes_sin_recortar(L, anchos=(8, 64), interior=(200, 400), umbral8=0.5, salto=0.3):
    """Franjas de borde de un master sin recortar (11 dic 2026, Hα de LBN 788: master de una sola noche, sin
    alinearMasters, así que la guarda de revisarRecorte no saltó; los bordes a +0,7/+1,2/−2,0 σ entraron en el modelo
    del gradiente y quedaron bandas). Por lado: mediana de los 8 y de los 64 px del borde menos la de la franja
    200–400 px, en σ del ruido por píxel. Es borde malo si la de 8 px se aparta ≥ 0,5 σ y ≥ 0,3 σ más que la de 64 px
    (un gradiente liso las mueve igual). Ese master recortado [80, 20, 6168, 4060] daba ≤ 0,22. Devuelve {lado: σ 8 px}."""
    L = np.asarray(L, dtype=np.float32)
    hp = L - _caja(L, 1)
    vs = {"izquierda": (L, hp), "derecha": (L[:, ::-1], hp[:, ::-1]), "arriba": (L.T, hp.T), "abajo": (L[::-1, :].T, hp[::-1, :].T)}
    malos = {}
    for lado, (a, ah) in vs.items():
        i0, i1 = min(interior[0], a.shape[1] // 3), min(interior[1], a.shape[1] // 2)
        x = ah[:, i0:i1]
        s = 1.4826 * float(np.median(np.abs(x - np.median(x))))
        if s <= 0:
            continue
        ref = float(np.median(a[:, i0:i1]))
        v8, v64 = ((float(np.median(a[:, :n])) - ref) / s for n in anchos)
        if abs(v8) >= umbral8 and abs(v8 - v64) >= salto:
            malos[lado] = round(v8, 2)
    return malos


def _medir_esquinas(base, C):
    """esquinas_sigma: las cuatro esquinas menos el centro (σ del ruido fino; sup. izq., sup. dcha., inf. izq., inf.
    dcha.); esquinas_restante: la peor esquina frente a la de la imagen sin tocar (menor = mejor; > 1, peor que antes);
    bordes_sigma: los cuatro bordes enteros menos el centro (izq., dcha., arriba, abajo) y peor_borde_sigma, el peor."""
    if "esq0" not in base:
        return {}
    e, s = _esquinas(C, base["valido"], base["obj"])
    e0, s0 = base["esq0"]
    peor0 = max(abs(x) for x in e0)
    bo = [_r(x / max(s0, 1e-12), 1) for x in _bordes(C, base["valido"], base["obj"])[0]]
    return {"esquinas_sigma": [_r(x / max(s0, 1e-12), 1) for x in e],
            "esquinas_restante": _r(max(abs(x) for x in e) / peor0, 3) if peor0 > 0 else None,
            "bordes_sigma": bo, "peor_borde_sigma": max(abs(x) for x in bo) if bo else None}


def _aplanado_gradiente(c, extenso, umbral=5.0):
    """Cuánto más aplana cada modelo la estructura grande que el polinomio 1; en campos extensos, los que aplanan
    > 'umbral' % más no se recomiendan (igual que medidas.aplanado_gradiente)."""
    ref = next((x for x in c if re.search(r"polinomio 1\b", str(x.get("metodo", ""))) and
                x["metricas"].get("estructura_grande")), None)
    fuera = []
    if ref is None:
        return fuera
    e0 = float(ref["metricas"]["estructura_grande"])
    for x in c:
        e = x["metricas"].get("estructura_grande")
        if e is None or e0 <= 0:
            continue
        ap = 100.0 * (1.0 - float(e) / e0)
        x["metricas"]["aplanado_vs_p1_pct"] = _r(ap, 1)
        if extenso and ap > umbral:
            fuera.append(x["id"])
            t = f"aplana la estructura grande un {_r(ap, 1)} % más que el polinomio 1 (> {umbral:g} %): se lleva nebulosa extensa"
            if t not in x.setdefault("no_cumple", []):  # sin repetir si se llama dos veces (como en SASpro)
                x["no_cumple"].append(t)
    return fuera


def _escala_uniforme(M, L, valido):
    """Reescalado uniforme α que el programa aplica a toda la imagen, medido SOLO en las escalas de las estrellas
    (L − media en caja 5×5): un modelo de fondo, aunque se coma el halo del objeto, es liso a esa escala y no entra
    en α; un factor global sí, porque copia cada estrella. Se limita a |α| ≤ 5 %."""
    sl = (L - _caja(L, 2))[valido].astype(np.float64)
    sm = (M - _caja(M, 2))[valido].astype(np.float64)
    den = float((sl * sl).sum())
    return float(np.clip((sl * sm).sum() / den, -0.05, 0.05)) if den > 0 else 0.0


def _graxpert_exe():
    c = _config().get("graxpert")
    cands = [c] if c else []
    for raiz in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("LOCALAPPDATA", "")):
        if raiz:
            cands += glob.glob(os.path.join(raiz, "GraXpert*", "GraXpert*.exe"))
            cands += glob.glob(os.path.join(raiz, "Programs", "GraXpert*", "GraXpert*.exe"))
    cands += [shutil.which("GraXpert") or "", "/Applications/GraXpert.app/Contents/MacOS/GraXpert"]
    if os.name != "nt":                  # Linux: AppImage o carpeta descomprimida en /opt, ~/Applications, ~...
        cands += [shutil.which("graxpert") or "", shutil.which("GraXpert-linux") or ""]
        cands += H.programas_instalados(("GraXpert*.AppImage", "graxpert*.AppImage", "GraXpert*/GraXpert*",
                                         "graxpert*/graxpert*", "GraXpert-linux"))
    for x in cands:
        if x and os.path.isfile(x) and (os.name == "nt" or not x.lower().endswith((".py", ".txt", ".md", ".json"))):
            return x
    return None


def _graxpert_ia(siril, info, crudo, suavizado=0.0, timeout=900):
    """GraXpert IA por su CLI sobre una copia en disco; devuelve el array corregido (tipo y orden de Siril)."""
    exe = _graxpert_exe()
    if not exe:
        raise RuntimeError("No encuentro GraXpert. Pon su ruta en ~/.sirilastropilot/config.json: {\"graxpert\": \"C:/.../GraXpert.exe\"} "
                           "(en Linux, por ejemplo {\"graxpert\": \"/opt/GraXpert/GraXpert-linux\"}).")
    TRABAJO.mkdir(parents=True, exist_ok=True)
    ent = TRABAJO / "gx_entrada.fits"
    sal = TRABAJO / "gx_salida"
    for f in TRABAJO.glob("gx_*"):
        f.unlink()
    cab = siril.get_image_fits_header() or ""
    a = crudo if crudo.dtype == np.float32 else (crudo.astype(np.float32) / 65535.0)
    siril.save_image_file(a, cab, str(ent))
    cmd = [exe, str(ent), "-cli", "-cmd", "background-extraction", "-output", str(sal),
           "-correction", "Subtraction", "-smoothing", str(float(suavizado))]
    pr = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    hechos = [f for f in TRABAJO.glob("gx_salida*") if f.suffix.lower() in (".fits", ".fit", ".fts", ".xisf", ".tif", ".tiff")]
    if not hechos:
        raise RuntimeError(f"GraXpert no ha dejado resultado (código {pr.returncode}): {(pr.stderr or pr.stdout)[-400:]}")
    f = siril.load_image_from_file(str(hechos[0]))
    d = np.asarray(f.data, dtype=np.float32)
    if d.ndim == 3 and d.shape[0] not in (1, 3) and d.shape[-1] in (1, 3):
        d = np.moveaxis(d, -1, 0)
    if d.shape != a.shape:
        raise RuntimeError(f"GraXpert devolvió {d.shape} y la imagen es {a.shape}.")
    if crudo.dtype != np.float32:
        d = np.clip(d * 65535.0, 0, 65535).astype(np.uint16)
    return d, " ".join(Path(c).name if i == 0 else c for i, c in enumerate(cmd))


def _graxpert_denoise(siril, crudo, fuerza=0.5, timeout=1800):
    """Denoise de GraXpert (IA) por su CLI sobre una copia FITS; devuelve el array en el tipo de Siril."""
    exe = _graxpert_exe()
    if not exe:
        raise RuntimeError("No encuentro GraXpert.")
    d = TRABAJO / "gxd"
    d.mkdir(parents=True, exist_ok=True)
    for x in d.glob("*"):
        x.unlink()
    ent, sal = d / "entrada.fits", d / "salida"
    a = np.clip(_de_siril(crudo), 0, 1).astype(np.float32)
    siril.save_image_file(a if crudo.ndim == 3 else a[0], siril.get_image_fits_header() or "", str(ent))
    cmd = [exe, str(ent), "-cli", "-cmd", "denoising", "-output", str(sal), "-strength", f"{float(fuerza):.2f}"]
    pr = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    hechos = [x for x in d.glob("salida*") if x.suffix.lower() in (".fits", ".fit", ".fts", ".xisf", ".tif", ".tiff")]
    if not hechos:
        raise RuntimeError(f"GraXpert no ha dejado resultado (código {pr.returncode}): {(pr.stderr or pr.stdout)[-300:]}")
    x = np.asarray(siril.load_image_from_file(str(hechos[0])).data)
    if x.ndim == 3 and x.shape[0] not in (1, 3) and x.shape[-1] in (1, 3):
        x = np.moveaxis(x, -1, 0)
    return _a_siril(np.clip(_de_siril(x), 0, 1), crudo.dtype).reshape(crudo.shape), " ".join(["GraXpert", *cmd[2:4], "denoising", "-strength", f"{float(fuerza):.2f}"])


def _sin_internet():
    return (H.DATOS / "sin-internet").exists()


def _syqon_en(crudo, fn, **k):
    """Lanza una variante de syqon.py (ruido, gradiente, estrellas, parallax) sobre 'crudo' y devuelve el dict de syqon con
    los arrays ya en el tipo y el orden de Siril (salida, estrellas, gradiente)."""
    out = fn(np.clip(_de_siril(crudo), 0, 1), **k)
    for c in ("salida", "estrellas", "gradiente"):
        if c in out:
            x = out[c] if c != "gradiente" else out[c] - min(0.0, float(out[c].min()))
            out[c] = _a_siril(np.clip(x, 0, 1), crudo.dtype).reshape(crudo.shape)
    return out


def _syqon_error(r, nombre, e):
    """Errores de SyQon en los *Candidatos: con código 4 (licencia o modelo no disponible) el candidato se omite con su
    motivo; lo demás va a errores. Nunca para el paso."""
    if getattr(e, "codigo", None) == 4:
        r.setdefault("omitidos", []).append(f"{nombre}: licencia o modelo no disponible en SyQon (código 4).")
    else:
        r["errores"].append(f"{nombre}: {e}")


def _lum_fichero(siril, ruta, info):
    """Luminancia (alto, ancho) de un fichero, sin cambiar la imagen cargada."""
    return _leer_fichero(siril, H.ruta_legible(Path(ruta))[0], info).mean(axis=0)


def _tiene_bordes_vacios(L):
    p95, _, cunas = H._zonas_vacias(L, float(np.median(L)))
    return max(p95.values()) > 2 or cunas > 0.2


def _estrellas_coinciden(a, b):
    """Correlación de fase de la luminancia binada ×2 en el centro (1024×1024 binados como mucho): el pico tiene que caer
    en desplazamiento 0 (≤ 1 px) y destacar claramente sobre el resto. Si están giradas o a otra escala no hay pico limpio."""
    def prep(L):
        h, w = (L.shape[0] // 2) * 2, (L.shape[1] // 2) * 2
        x = L[:h, :w].reshape(h // 2, 2, w // 2, 2).mean(axis=(1, 3))
        n = 1024
        cy, cx = x.shape[0] // 2, x.shape[1] // 2
        x = x[max(0, cy - n // 2):cy + n // 2, max(0, cx - n // 2):cx + n // 2]
        x = x - np.median(x)
        return np.clip(x, 0, np.percentile(x, 99.9))      # pesan las estrellas, sin que una saturada lo domine
    A, B = prep(a), prep(b)
    if A.shape != B.shape:
        return False, None
    R = np.fft.fft2(A) * np.conj(np.fft.fft2(B))
    r = np.fft.ifft2(R / np.maximum(np.abs(R), 1e-12)).real
    iy, ix = np.unravel_index(int(np.argmax(r)), r.shape)
    dy = iy if iy <= r.shape[0] // 2 else iy - r.shape[0]
    dx = ix if ix <= r.shape[1] // 2 else ix - r.shape[1]
    pico = float(r[iy, ix])
    resto = np.abs(r.copy())
    resto[np.ix_([(iy + k) % r.shape[0] for k in range(-3, 4)], [(ix + k) % r.shape[1] for k in range(-3, 4)])] = 0
    nitido = pico > 4 * float(resto.max())
    return bool(nitido and abs(dy) <= 0 and abs(dx) <= 0), {"desplazamiento_px": [2 * int(dx), 2 * int(dy)],
                                                            "pico": _r(pico, 3), "pico_sobre_resto": _r(pico / max(float(resto.max()), 1e-9), 1)}


def _exigir_alineado(siril, info, sin_alinear=False):
    """Paso 5 (Rafael, 12 nov 2026): con dos o más masters abiertos en la sesión sin pasar por alinearMasters, se para
    antes del gradiente. Todo lo que viene después (desmezcla, combinación, paletas) necesita la misma rejilla y el mismo
    recorte, y un borde de apilado dentro del recorte se convierte en gradiente. Se puede saltar (Rafael) si ya vienen
    alineados: mismo tamaño, sin bordes vacíos y estrellas en el mismo sitio; eso se comprueba aquí y entonces sigue.
    Devuelve None o la comprobación hecha."""
    if sin_alinear:
        return None
    actual = str(info.get("fichero") or "")
    if not actual or H._es_alineado(actual):
        return None
    yo = H.master_de(actual) or os.path.normpath(actual)   # una versión guardada cuenta como su master
    otros = sorted({v for v in H.MASTERS_ABIERTOS.values() if H._clave(v) != H._clave(yo) and Path(v).is_file()})
    if not otros:
        return None
    todos = [yo] + otros
    motivos, detalle = [], {}
    try:
        L0 = _lum_fichero(siril, actual, info)
        if _tiene_bordes_vacios(L0):
            motivos.append(f"{Path(yo).name} tiene bordes sin datos")
        for o in otros:
            L = _lum_fichero(siril, o, info)
            if L.shape != L0.shape:
                motivos.append(f"{Path(o).name} tiene otro tamaño ({L.shape[1]}×{L.shape[0]} frente a {L0.shape[1]}×{L0.shape[0]})")
                continue
            if _tiene_bordes_vacios(L):
                motivos.append(f"{Path(o).name} tiene bordes sin datos")
            ok, d = _estrellas_coinciden(L0, L)
            detalle[Path(o).name] = d
            if not ok:
                motivos.append(f"las estrellas de {Path(o).name} no coinciden con las de {Path(yo).name} ({d})")
            del L
    except Exception as e:
        motivos.append(f"no se pudo comprobar si ya están alineados ({e})")
    if not motivos:
        return {"masters": todos, "ya_alineados": True, "detalle": detalle,
                "nota": "Mismo tamaño, sin bordes vacíos y estrellas en el mismo sitio: se salta el alineado (Paso 5)."}
    raise RuntimeError(
        f"Hay {len(todos)} masters abiertos en esta sesión sin alinear ({', '.join(Path(x).name for x in todos)}): "
        + "; ".join(motivos) + ". Primero el Paso 5: alinearMasters con todos ellos (" + "; ".join(todos) + "), y después "
        "todo sobre los ficheros _alin que devuelve (abrirImagen del _alin). Si el otro master es de otro proyecto y el "
        "usuario lo confirma, repetir con sin_alinear: true.")


# --- Zona excluida del modelo del fondo (cometas; 27 nov 2026, Lemmon, igual que SetiAstroPilot) ---------------------

def _zona_excluida(H_, W_, excluir):
    """Máscara (alto, ancho) True = zona que el modelo del fondo no puede tocar, en píxeles de pantalla ((0,0) arriba a
    la izquierda, como las previas). excluir: lista de {"segmento": [x0, y0, x1, y1], "ancho": px} (trayectoria del
    núcleo en el apilado de estrellas), {"circulo": [x, y, r]}, {"poligono": [[x, y], ...]} o {"cono": [x, y,
    angulo_grados, largo, abertura_grados]} (cola desde el núcleo; 0 = hacia +x, 90 = hacia abajo)."""
    import cv2
    if isinstance(excluir, str):
        excluir = json.loads(excluir)
    if isinstance(excluir, dict):
        excluir = [excluir]
    m = np.zeros((H_, W_), np.uint8)
    for fz in (excluir or []):
        if "segmento" in fz:
            x0, y0, x1, y1 = [int(round(v)) for v in fz["segmento"]]
            a = max(1, int(round(fz.get("ancho", 200))))
            cv2.line(m, (x0, y0), (x1, y1), 1, a)
            cv2.circle(m, (x0, y0), max(1, a // 2), 1, -1)
            cv2.circle(m, (x1, y1), max(1, a // 2), 1, -1)
        elif "circulo" in fz:
            x, y, rr = fz["circulo"]
            cv2.circle(m, (int(round(x)), int(round(y))), max(1, int(round(rr))), 1, -1)
        elif "poligono" in fz:
            cv2.fillPoly(m, [np.round(np.asarray(fz["poligono"], np.float64)).astype(np.int32)], 1)
        elif "cono" in fz:
            x, y, ang, largo, ab = [float(v) for v in fz["cono"]]
            pts = [(x, y)] + [(x + largo * np.cos(np.radians(t)), y + largo * np.sin(np.radians(t)))
                              for t in np.linspace(ang - ab / 2, ang + ab / 2, 17)]
            cv2.fillPoly(m, [np.round(np.asarray(pts)).astype(np.int32)], 1)
        else:
            raise ValueError(f"forma de exclusión desconocida: {fz}")
    return m.astype(bool)


def _polinomio_fuera_zona(q, zona, grado=2, celda=64):
    """Superficie por canal ajustada en celdas de cielo (percentil 40) que no tocan la zona, con rechazo +2,5σ / −4σ.
    grado 1, 2, 3 o "radial" (plano + r², r⁴, r⁶ desde el centro: viñeteo sin flats). Cálculo propio."""
    q = np.asarray(q, dtype=np.float32)
    C, Hh, Ww = q.shape
    k = int(celda)
    h, w = Hh // k, Ww // k
    zc = zona[:h * k, :w * k].reshape(h, k, w, k).any(axis=(1, 3))
    asp = Ww / Hh

    def T(X, Y):
        t = [np.ones_like(X), X, Y]
        if grado == "radial":
            R2 = (X * asp) ** 2 + Y ** 2
            return np.stack(t + [R2, R2 * R2, R2 * R2 * R2], -1)
        if grado >= 2:
            t += [X * X, X * Y, Y * Y]
        if grado >= 3:
            t += [X ** 3, X * X * Y, X * Y * Y, Y ** 3]
        return np.stack(t, -1)

    yy, xx = np.mgrid[0:h, 0:w]
    Tc = T((xx + 0.5) / w - 0.5, (yy + 0.5) / h - 0.5)
    Yf, Xf = np.mgrid[0:Hh, 0:Ww].astype(np.float32)
    Tf = T((Xf + 0.5) / Ww - 0.5, (Yf + 0.5) / Hh - 0.5).astype(np.float32)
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
            rr = z - A @ co
            sg = 1.4826 * float(np.median(np.abs(rr[keep] - np.median(rr[keep])))) or 1e-12
            keep = (rr < 2.5 * sg) & (rr > -4 * sg)
        mod = Tf @ co.astype(np.float32)
        out[c] = q[c] - mod + np.float32(np.median(mod[::8, ::8]))
    return np.clip(out, 0, 1).astype(np.float32)


def _binar8(a):
    h, w = a.shape[0] // 8, a.shape[1] // 8
    return a[:h * 8, :w * 8].reshape(h, 8, w, 8).mean(axis=(1, 3))


def _cola_en_modelo(base_p, q, zona):
    """% de la señal de la zona excluida que se lleva el modelo (base − q) por encima de una superficie de grado 2
    ajustada al modelo fuera de la zona. 0 = el modelo pasa por debajo de la cola; > 5 % = se come cola."""
    Lb, Lq = np.asarray(base_p, np.float32).mean(0), np.asarray(q, np.float32).mean(0)
    mod = _binar8(Lb - Lq)
    h, w = mod.shape
    z = (_binar8(zona.astype(np.float32)) > 0.5)[:h, :w]
    if z.sum() < 4 or (~z).sum() < 10:
        return None
    yy, xx = np.mgrid[0:h, 0:w]
    X, Y = xx / w - 0.5, yy / h - 0.5
    A = np.stack([np.ones_like(X), X, Y, X * X, X * Y, Y * Y], -1).astype(np.float64)
    co, *_ = np.linalg.lstsq(A[~z], mod[~z].astype(np.float64), rcond=None)
    exceso = mod[z] - A[z] @ co
    lb = _binar8(Lb)[:h, :w]
    senal = lb[z] - float(np.median(lb[~z]))
    sm = float(np.sum(np.clip(senal, 0, None)))
    return _r(100.0 * float(np.sum(np.clip(exceso, 0, None))) / sm, 2) if sm > 0 else None


_PLANITUD = {"negado": None, "tipo": None}
PLANITUD_FINAL = 0.020


def _planitud_gradiente(r, base, tipo, info):
    """Planitud de cada candidato como se verá estirado (debil.planitud sobre un estirado de vista), como en SASpro.
    M31 (17 dic 2026): el gradiente elegido por Qwen3.8 y Qwen4 dejaba las esquinas +0,045–0,049 en el estirado de vista
    y +0,11 en la final; gradiente_restante (lineal) no lo veía. Con objeto pequeño (galaxia, < 40 % del campo), si el
    recomendado no es plano y otro que no se lleva más objeto lo es (o deja ≤ 0,7 × su desvío), se recomienda ese."""
    try:
        for c in r["candidatos"]:
            q = _pantalla(np.load(TRABAJO / f"{c['id']}.npy"), info)
            pl = _debil.planitud_auto(q)
            c["metricas"]["planitud_estirada"] = pl["peor"]["desvio"]
            c["metricas"]["planitud_zona"] = pl["peor"]["zona"]
        rec = next((c for c in r["candidatos"] if c["id"] == r.get("recomendado")), None)
        gal = bool(re.search(r"(?i)galax|c[uú]mulo", str(tipo or ""))) or base["objeto_campo_pct"] < 40
        if rec is None or not gal or rec["metricas"]["planitud_estirada"] <= _debil.PLANITUD_TOPE:
            return
        q0 = rec["metricas"].get("objeto_quitado_pct") or 0
        pool = [c for c in r["candidatos"] if abs(c["metricas"].get("objeto_quitado_pct") or 0) <= max(q0 + 2, 5)
                and abs(c["metricas"].get("copia_objeto") or 0) <= 0.5]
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


def _planitud_resumen(pl):
    out = {"pasa": pl["pasa"], "peor": pl["peor"], "tope": pl["tope"], "texto": pl["texto"]}
    if pl.get("recorte_px"):
        out["recorte_px"] = pl["recorte_px"]
    if pl.get("aplanar"):
        out["aplanar_lados"] = pl["aplanar"]
    return out


def gradienteCandidatos(siril, polinomio=(1, 2), rbf=(0.5,), usar_graxpert=True, muestras=20, tolerancia=1.0,
                        ignorar_cunas=False, tipo=None, sin_alinear=False, halo=True, halo_opciones=None, diagnostico=True,
                        usar_syqon=True, membrana=True, excluir=None):
    """Paso 9 lineal: compara subsky (polinomio y RBF), GraXpert IA, SyQon DeepGradient (si está instalado y hay internet)
    y el polinomio fuera del halo (+ crominancia), mide y recomienda. La imagen no cambia.
    excluir: zonas que el modelo no puede tocar (cola y trayectoria de un cometa; formas en _zona_excluida). Con ellas
    se añaden el polinomio propio fuera de la zona (1, 2 y viñeteo radial) y la membrana con la zona fuera, cada
    candidato lleva cola_en_modelo_pct y la recomendación se queda entre los que respetan la zona (27 nov 2026)."""
    info = H._info(siril)
    alineado = _exigir_alineado(siril, info, sin_alinear)
    crudo = _crudo(siril)
    p = _pantalla(crudo, info)
    if not _lineal(p):
        raise RuntimeError("La imagen no parece lineal (mediana > 0,05): el gradiente se corrige en lineal (Paso 9).")
    _comprobar_bordes(p, ignorar_cunas)
    huella = _huella(crudo)
    base = _preparar_gradiente(p)
    zona = _zona_excluida(p.shape[1], p.shape[2], excluir) if excluir else None
    grupo = "gradiente"
    _limpiar_grupo(grupo)
    r = {"candidatos": [], "errores": [], "recomendado": None, "motivo": ""}
    if alineado:
        r["alineado"] = alineado
    lista = [("subsky", f"polinomio {g}", ["subsky", str(int(g)), f"-samples={int(muestras)}", f"-tolerance={float(tolerancia)}"])
             for g in (polinomio or [])]
    lista += [("subsky", f"RBF suavizado {s}", ["subsky", "-rbf", f"-samples={int(muestras)}", f"-tolerance={float(tolerancia)}",
                                                  f"-smooth={float(s)}"]) for s in (rbf or [])]
    if usar_graxpert:
        lista.append(("graxpert", "GraXpert IA", None))
    if usar_syqon:
        if not _syqon.hay("deep-gradient"):
            r.setdefault("omitidos", []).append("SyQon DeepGradient: SyQon Studio no está instalado.")
        elif _sin_internet():
            r.setdefault("omitidos", []).append("SyQon DeepGradient: necesita internet y la casilla Internet está desmarcada.")
        else:
            lista.append(("syqon", "SyQon DeepGradient", None))
    n = 0
    try:
        for metodo, nombre, cmd in lista:
            n += 1
            t0 = time.perf_counter()
            try:
                if cmd:
                    siril.cmd(*cmd)
                    res = _crudo(siril)
                    texto = " ".join(cmd)
                elif metodo == "syqon":
                    try:
                        sq = _syqon_en(crudo, _syqon.gradiente)
                    except _syqon.ErrorSyQon as e:
                        _syqon_error(r, nombre, e)
                        continue
                    res, texto = sq["salida"], sq["comando"] + " (necesita internet)"
                else:
                    res, texto = _graxpert_ia(siril, info, crudo)
                m = _medir_gradiente(base, _pantalla(res, info))
                cid = _guardar_candidato(grupo, n, res, {"nombre": nombre, "comando": texto, "huella_base": huella,
                                                         "metricas": m})
                r["candidatos"].append({"id": cid, "metodo": nombre, "comando": texto, "metricas": m,
                                        "segundos": _r(time.perf_counter() - t0, 1)})
            except Exception as e:
                r["errores"].append(f"{nombre}: {e}")
            finally:
                if cmd:
                    _restaurar(siril, crudo)
    finally:
        _restaurar(siril, crudo)
    # Polinomio fuera del halo y + crominancia (14 nov 2026, halo.py): para objetos grandes y difusos cuya máscara se queda
    # corta; quita manchas de color de escala media sin tocar la luminancia. Cálculo propio en numpy: no toca la imagen.
    if halo and p.shape[0] >= 3:
        t0 = time.perf_counter()
        try:
            poly, cro, hinfo = _halo.calcular(p, **(halo_opciones or {}))
            r["halo"] = hinfo
            for nombre, q in (("polinomio fuera del halo", poly), ("polinomio fuera del halo + crominancia", cro)):
                if q is None:
                    continue
                n += 1
                m = _medir_gradiente(base, q)
                qq = q if info["top_down"] else q[:, ::-1, :]
                res = _a_siril(qq, crudo.dtype).reshape(crudo.shape)
                cid = _guardar_candidato(grupo, n, res, {"nombre": nombre, "comando": "halo.py " + json.dumps(hinfo, default=str),
                                                         "huella_base": huella, "metricas": m})
                r["candidatos"].append({"id": cid, "metodo": nombre, "comando": "cálculo propio (halo.py)", "metricas": m,
                                        "segundos": _r(time.perf_counter() - t0, 1)})
            if hinfo.get("aviso"):
                r["errores"].append("polinomio fuera del halo: " + hinfo["aviso"])
        except Exception as e:
            r["errores"].append(f"polinomio fuera del halo: {e}")

    # Fondo por membrana (27 nov 2026, Rafael; idea de VeraLux Nox, escrito desde cero): sin muestras. Se marcan las celdas
    # con objeto o estrellas y el fondo se rellena ahí resolviendo la ecuación de Laplace (lo más liso que encaja con el
    # cielo de alrededor), en vez de ajustar un polinomio o colocar muestras.
    # Con zona: también polinomio 2 + membrana. Sola, Laplace rellena la zona sin máximos dentro y el viñeteo es una
    # cúpula: dejaba un pedestal bajo la cola. El polinomio quita la cúpula y la membrana sigue el resto hasta las
    # esquinas (Lemmon SAS, 27-nov: esquinas 0,065 y cola en el modelo 0,13 % frente a 0,158 y 1,47 % de la sola).
    variantes = [("fondo por membrana (Laplace, sin muestras)", None, False)]
    if zona is not None:
        variantes.append(("polinomio 2 + membrana fuera de la zona", 2, False))
        # huecos oscuros compactos (mota de polvo sin flats; Lemmon 27-nov, −10 % a la izquierda de la cola): sobre la
        # membrana y solos (para una imagen ya corregida, como la unión lineal del cometa)
        variantes.append(("polinomio 2 + membrana + huecos oscuros rellenos", 2, True))
        variantes.append(("solo huecos oscuros rellenos", "nada", True))
    for nombre_m, g_m, con_huecos in (variantes if membrana else []):
        t0 = time.perf_counter()
        try:
            if g_m == "nada":
                q, minfo = np.asarray(p, np.float32), {}
            else:
                q, minfo = _fondo_membrana(_polinomio_fuera_zona(p, zona, grado=g_m) if g_m else p, zona=zona)
            if con_huecos:
                q, hinfo = _rellenar_huecos(q, zona)
                minfo = {**minfo, **hinfo}
            n += 1
            m = _medir_gradiente(base, q)
            qq = q if info["top_down"] else q[:, ::-1, :]
            res = _a_siril(qq if qq.shape[0] > 1 else qq[0], crudo.dtype).reshape(crudo.shape)
            texto = ("polinomio 2 fuera de la zona + " if g_m else "") + "membrana (Laplace) " + json.dumps(minfo)
            cid = _guardar_candidato(grupo, n, res, {"nombre": nombre_m, "comando": texto,
                                                     "huella_base": huella, "metricas": m})
            r["candidatos"].append({"id": cid, "metodo": nombre_m,
                                    "comando": "cálculo propio", "metricas": m, "segundos": _r(time.perf_counter() - t0, 1)})
        except Exception as e:
            r["errores"].append(f"{nombre_m}: {e}")

    # Zona excluida (cometa): polinomios propios fuera de ella y, para todos, cuánta cola se lleva el modelo.
    if zona is not None:
        r["zona_excluida_pct"] = _r(100.0 * float(zona.mean()), 1)
        for g in (1, 2, "radial"):
            t0 = time.perf_counter()
            nombre = (f"polinomio {g}" if g != "radial" else "viñeteo radial + plano") + " fuera de la zona (propio)"
            try:
                q = _polinomio_fuera_zona(p, zona, grado=g)
                n += 1
                m = _medir_gradiente(base, q)
                qq = q if info["top_down"] else q[:, ::-1, :]
                res = _a_siril(qq if qq.shape[0] > 1 else qq[0], crudo.dtype).reshape(crudo.shape)
                cid = _guardar_candidato(grupo, n, res, {"nombre": nombre, "comando": f"polinomio_zona grado={g}",
                                                         "huella_base": huella, "metricas": m})
                r["candidatos"].append({"id": cid, "metodo": nombre, "comando": "cálculo propio", "metricas": m,
                                        "segundos": _r(time.perf_counter() - t0, 1)})
            except Exception as e:
                r["errores"].append(f"{nombre}: {e}")
        for x in r["candidatos"]:
            try:
                q = _pantalla(np.load(TRABAJO / f"{x['id']}.npy"), info)
                x["metricas"]["cola_en_modelo_pct"] = _cola_en_modelo(p, q, zona)
            except Exception as e:
                r["errores"].append(f"cola en el modelo de {x['id']}: {e}")

    def absc(x): return abs(x["metricas"]["copia_objeto"] or 0)
    def resid(x):
        v = x["metricas"]["gradiente_restante"]
        v = v if v is not None else 9
        # Con zona (cometa con DSLR sin flats, Lemmon 27-nov): gradiente_restante sólo mide el plano y el polinomio 1
        # ganaba con 0,14 dejando la cúpula del viñeteo (irregularidad 0,81, huecos en las 4 esquinas). Ahí manda el peor.
        if zona is not None and x["metricas"].get("irregularidad_cielo") is not None:
            v = max(v, x["metricas"]["irregularidad_cielo"])
        # y las esquinas (Lemmon, 27-nov: esquinas de abajo negras con el plano «corregido»)
        if zona is not None and x["metricas"].get("esquinas_restante") is not None:
            v = max(v, x["metricas"]["esquinas_restante"])
        return v
    def eat(x):
        v = x["metricas"]["objeto_quitado_pct"]
        if v is None:
            return 100
        # Con zona (cometa) la cola la vigila cola_en_modelo_pct; un negativo es el modelo pasando por debajo del objeto
        # (devuelve señal) y no comerse nada: la membrana del Lemmon (−9,8, 27-nov) quedaba fuera por el abs().
        return max(v, 0.0) if zona is not None else abs(v)
    c = r["candidatos"]
    # Campos de nebulosa o polvo extenso: lo que se lleva el modelo es señal débil que no vuelve (11 nov 2026: el ★ era
    # un RBF que se llevaba el 2,4 % de la nebulosa). Ahí se tolera ≤ 1 % y, a gradiente parecido, gana el que menos se lleva.
    extenso = base["objeto_campo_pct"] > 25 or bool(re.search(r"(?i)nebul|polvo|dust|ifn|oscur|extens|molecular", str(tipo or "")))
    tope = 1.0 if extenso else 3.0
    fuera = set(_aplanado_gradiente(c, extenso))
    c = [x for x in c if x["id"] not in fuera] or c
    if zona is not None:
        # sólo los que no se comen la cola (≤ 3 %) y, si hay alguno, que dejen menos gradiente que la imagen sin tocar
        c = [x for x in c if (x["metricas"].get("cola_en_modelo_pct") or 0) <= 3] or c  # 3,6 % (GraXpert, Lemmon 27-nov) ya llevaba la cola: bulto dentro del cono
        c = [x for x in c if resid(x) <= 1] or c
    seguros = [x for x in c if eat(x) <= tope and absc(x) < 0.3]
    limpios = [x for x in c if absc(x) < 0.3]
    if seguros:
        r0 = min(resid(x) for x in seguros)
        margen = 0.15 if extenso else 0.05
        cerca = [x for x in seguros if resid(x) <= r0 + margen]
        # A «se lleva» parecido (≤ 0,5 puntos) gana el que deja menos gradiente: en M31 el polinomio 1 (0 %) ganaba por
        # el orden de la lista dejando el 22 % del gradiente frente al 8 % del de fuera del halo (14 nov 2026).
        e0 = min(eat(x) for x in cerca)
        mejor = min([x for x in cerca if eat(x) <= e0 + 0.5], key=resid)
    else:
        mejor = min(limpios, key=eat) if limpios else min(c, key=absc) if c else None
    # Bordes (11 dic 2026, Hα de LBN 788): el ABE 1 dejaba los dos lados a 1,1–1,5 σ del centro, que al estirar salen
    # como dos bandas verticales; el ABE 2 con exclusión, igual de seguro y con el mismo gradiente, los dejaba a ≤ 1,0.
    # Si el elegido deja un borde ≥ 1 σ, gana otro seguro con gradiente parecido que lo deje en ≤ 0,75 de eso.
    def pborde(x): v = x["metricas"].get("peor_borde_sigma"); return v if v is not None else 0.0
    aviso_bordes = ""
    if mejor and seguros and pborde(mejor) >= 1.0:
        # Borde muy marcado (≥ 3 σ): vale cualquier otro seguro (se lleva ≤ el tope del objeto). M31 con Qwen3.8 (17
        # dic 2026): el elegido dejaba el borde de abajo a 14,3 σ y el ABE 2 (6,4 σ, 1,3 % del objeto) quedaba fuera por +0,5.
        tol_eat = 0.5 if pborde(mejor) < 3.0 else 100.0
        alt = [x for x in seguros if resid(x) <= resid(mejor) + (0.15 if extenso else 0.05)
               and eat(x) <= eat(mejor) + tol_eat and pborde(x) <= 0.75 * pborde(mejor)]
        if alt:
            antes, mejor = mejor, min(alt, key=pborde)
            aviso_bordes = (f" Elegido en vez de {antes['metodo']}, que dejaba un borde a {pborde(antes):g} σ del centro "
                            f"(banda al estirar).")
    if mejor and pborde(mejor) >= 1.0:
        lados = ("izquierdo", "derecho", "de arriba", "de abajo")
        bo = mejor["metricas"].get("bordes_sigma") or []
        i = max(range(len(bo)), key=lambda k: abs(bo[k])) if bo else 0
        otro = min(c, key=pborde) if c else None
        aviso_bordes += (f" Ojo: deja el borde {lados[i]} a {bo[i] if bo else pborde(mejor):g} σ del centro, que al estirar "
                         f"se ve como una banda")
        if otro is not None and otro is not mejor and pborde(otro) < 0.75 * pborde(mejor):
            aviso_bordes += (f"; el que menos deja es {otro['metodo']} ({pborde(otro):g} σ, se lleva el "
                             f"{otro['metricas']['objeto_quitado_pct']} % del objeto): compararlos a ojo")
        aviso_bordes += "."
    r["criterio"] = (f"campo con objeto extenso o polvo: se tolera que el modelo se lleve ≤ {tope:g} % del objeto"
                     if extenso else f"se tolera que el modelo se lleve ≤ {tope:g} % del objeto")
    if mejor:
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: deja {round(100 * resid(mejor))} % del gradiente del cielo, se lleva el "
                       f"{mm['objeto_quitado_pct']} % del objeto, corr {mm['copia_objeto']} "
                       f"({'modelo limpio' if absc(mejor) < 0.15 else 'copia el objeto: revisar' if absc(mejor) > 0.5 else 'intermedio: revisar el modelo'}).") + aviso_bordes
    else:
        r["motivo"] = "Ningún candidato se pudo medir: ver errores."
    if tipo:
        _PLANITUD["tipo"] = tipo
    _planitud_gradiente(r, base, tipo, info)
    r["objeto_campo_pct"] = _r(base["objeto_campo_pct"], 1)
    r["leyenda"] = ("copia_objeto: cuánto se parece el modelo al objeto (cerca de 0 = limpio; > 0,5 se come el objeto). "
                    "objeto_quitado_pct: % de la señal del objeto que se lleva el modelo. gradiente_restante: fracción del gradiente "
                    "del cielo que queda (plano ajustado a las celdas de cielo, después / antes; menor = más plano). "
                    "irregularidad_cielo: lo mismo con el rango de una rejilla 4×3 (incluye estructura que no es gradiente). "
                    "planitud_estirada: lo que más se aparta del cielo una esquina o un borde en un estirado de vista "
                    "(máx 0,010; el estirado multiplica lo que gradiente_restante no ve). "
                    "La imagen NO ha cambiado: aplicarCandidato(id).")
    if base["objeto_campo_pct"] > 40:
        r["aviso_campo"] = (f"El objeto ocupa el {round(base['objeto_campo_pct'])} % del campo: casi no hay cielo libre y las celdas "
                            "de cielo llevan nebulosa débil. gradiente_restante es orientativo (lo que queda puede ser nebulosa, "
                            "no gradiente); irregularidad_cielo no sirve aquí. Decide con previa y estadisticas(bordes).")
    # Qué es cada mancha que queda en la recomendada: canal, exceso o hueco, si sigue al objeto, y veredicto.
    if diagnostico and r["recomendado"] and p.shape[0] >= 3:
        try:
            q = _pantalla(np.load(TRABAJO / f"{r['recomendado']}.npy"), info)
            r["diagnostico_manchas"] = _halo.diagnosticar(q)
            # Si las manchas que deja son artefactos de color y la crominancia es segura, se recomienda esa.
            # con zona, el cambio sólo entre los que la respetan y sin dejar mucho más gradiente (Lemmon 27-nov en SAS)
            g0 = next((resid(x) for x in c if x["id"] == r["recomendado"]), None)
            pool = c if zona is None else [x for x in c if g0 is None or resid(x) <= max(1.0, 1.5 * g0)]
            cambio = _halo.preferir_por_diagnostico(r["diagnostico_manchas"], pool, r["recomendado"], tope)
            if cambio:
                r["recomendado_por_medidas"] = r["recomendado"]
                r["diagnostico_manchas_por_medidas"] = r["diagnostico_manchas"]
                r["recomendado"], r["motivo"] = cambio[0], cambio[1] + " Por medidas era " + r["motivo"]
                q = _pantalla(np.load(TRABAJO / f"{r['recomendado']}.npy"), info)
                r["diagnostico_manchas"] = _halo.diagnosticar(q)
        except Exception as e:
            r["errores"].append(f"diagnóstico de manchas: {e}")
    # Rafael (16 nov 2026): revisar bien los recortes antes del gradiente (igual que SetiAstroPilot).
    try:
        import multicapa
        rv_ok = multicapa.recorte_revisado(info.get("fichero"))
        if rv_ok is False:
            r["AVISO_RECORTE"] = ("¡ANTES DEL GRADIENTE, revisarRecorte! Esta imagen viene de masters alineados sin el recorte "
                                  "revisado: las franjas de los bordes con menos subs tuercen el modelo (IC 1396: esquina "
                                  "cian). Haz revisarRecorte(ficheros de los alineados) y usa los *_rec.")
            r["recomendado"] = None
            r["motivo"] = "Sin recomendación hasta revisar el recorte (AVISO_RECORTE). " + str(r.get("motivo") or "")
        # Y sin alineación (un master de una noche, Hα de LBN 788, 11 dic 2026): si los bordes se apartan, tampoco.
        if rv_ok is not True and r.get("recomendado") is not None:
            malos = _bordes_sin_recortar(_lum(p))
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
        # aplicarCandidato se niega con estos (M31, 17 dic 2026: Qwen4 aplicó uno en SASpro pese al aviso).
        for c in r.get("candidatos", []):
            try:
                fj = TRABAJO / f"{c['id']}.json"
                dd = json.loads(fj.read_text(encoding="utf-8"))
                dd["aviso_recorte"] = r["AVISO_RECORTE"]
                fj.write_text(json.dumps(dd, ensure_ascii=False, default=str), encoding="utf-8")
            except Exception:
                pass
    _asegurar_restaurado(siril, crudo, huella, r)
    _galeria(r, info, p, "modelo")
    return r


def diagnosticoManchas(siril, escala=1.1, umbral=0.1, zonas=4):
    """Qué es cada mancha que queda en el cielo de la imagen cargada (en color): R, G, B en % del cielo de cada canal,
    exceso o hueco, distancia al objeto y simetría, y veredicto. La señal real sólo suma luz: un hueco o una mancha en un
    solo canal es un artefacto. No cambia nada."""
    info = H._info(siril)
    p = _pantalla(_crudo(siril), info)
    if p.shape[0] < 3:
        raise RuntimeError("hace falta una imagen en color")
    return _halo.diagnosticar(p, escala=float(escala), umbral=float(umbral), zonas=int(zonas))


# --- Aplicar un candidato -----------------------------------------------------------------------------------

def aplicarCandidato(siril, id, forzar=False):
    """Pone en la imagen cargada el candidato 'id' de la última comparación (con deshacer). Se niega con un gradiente que
    salió con AVISO_RECORTE (bordes sin recortar) salvo forzar."""
    cid = str(id)
    if not cid.replace("_", "").isalnum():
        raise ValueError("id no válido.")
    fj, fn = TRABAJO / f"{cid}.json", TRABAJO / f"{cid}.npy"
    if not fj.exists() or not fn.exists():
        disp = sorted(f.stem for f in TRABAJO.glob("*.npy")) if TRABAJO.exists() else []
        raise FileNotFoundError(f"No hay candidato {cid}. Disponibles: {', '.join(disp) or 'ninguno'}.")
    datos = json.loads(fj.read_text(encoding="utf-8"))
    if datos.get("aviso_recorte") and not forzar:
        raise RuntimeError("No aplico este gradiente: salió con AVISO_RECORTE (" + str(datos["aviso_recorte"])[:200] +
                           "). Recorta antes (revisarRecorte con los alineados y usa los *_rec, o recortarBordes) y vuelve "
                           "a comparar. forzar=true sólo si el usuario lo pide.")
    actual = _crudo(siril)
    if _huella(actual) != datos.get("huella_base"):
        raise RuntimeError("La imagen ha cambiado desde la comparación (otra imagen o ya se aplicó algo): repite la comparación.")
    a = np.load(fn)
    lineal_antes = cid.startswith("ruido_") and _lineal(_pantalla(actual, H._info(siril)))
    _poner(siril, a, f"SirilAstroPilot: {datos.get('nombre', cid)}")
    if lineal_antes:
        _anotar_ruido_lineal()
    info = H._info(siril)
    m = _cielo(H._pixeles(siril, info))
    r = {"aplicado": cid, "metodo": datos.get("nombre"), "comando": datos.get("comando"), "medidas": _sin_privado(m),
         "nota": "Guarda esta versión con guardarImagen (v1, v2…) antes del paso siguiente."}
    if datos.get("estrellas"):
        r["estrellas"] = datos["estrellas"]
        r["nota"] += " La capa de estrellas de este candidato es 'estrellas' (para recombinarEstrellas)."
    if cid.startswith("gradiente_") and info.get("canales", 3) >= 3:
        # Regla de la guía (13 nov 2026): tras el gradiente, medir siempre las manchas de color que quedan. Ninguna de
        # las 13 sesiones de Qwen (19–25 nov) llamó a diagnosticoManchas: gradienteCandidatos sólo diagnostica su
        # recomendado, así que si el modelo aplica otro, se diagnostica aquí.
        try:
            d = _halo.diagnosticar(_pantalla(_crudo(siril), info))
            r["diagnostico_manchas"] = d
            if any(z.get("tipo") in ("hueco", "exceso en un canal") for z in d.get("zonas", [])):
                r["nota"] += (" Quedan manchas de color que son artefactos (diagnostico_manchas): deshacer y aplicar el "
                              "candidato «fuera del halo + crominancia», o una segunda pasada con GraXpert IA "
                              "(gradienteCandidatos con polinomio: [], rbf: []).")
        except Exception as e:
            r["diagnostico_manchas_error"] = str(e)[:160]
    return r


# --- L12: color con SPCC ------------------------------------------------------------------------------------

def _nombre_spcc(v, campo):
    v = str(v)
    if '"' in v or "\n" in v:
        raise ValueError(f"{campo} no puede llevar comillas.")
    return v


def listaSPCC(siril, tipo="oscsensor"):
    """Nombres que acepta SPCC (sensores, filtros, blanco de referencia), tal como los escribe Siril."""
    tipos = ("oscsensor", "monosensor", "redfilter", "greenfilter", "bluefilter", "oscfilter", "osclpf", "whiteref")
    if tipo not in tipos:
        raise ValueError(f"tipo debe ser uno de {', '.join(tipos)}.")
    antes = siril.get_siril_log() or ""
    siril.cmd("spcc_list", tipo)
    ls = [l for l in _log_nuevo(siril, antes) if "[SirilAstroPilot]" not in l and not l.startswith("spcc_list")
          and not re.fullmatch(r"(?i)(osc|mono|red|green|blue)?\s*(sensors?|filters?|lpf.*|white.*)", l)]
    return {"tipo": tipo, "nombres": ls[:300]}


GUIA_DIR = Path(__file__).resolve().parents[2] / "guia"
# Modelo de cámara → sensor (para cuando la cabecera trae INSTRUME y no hay sensor).
CAMARA_SENSOR = {"2600": "IMX571", "6200": "IMX455", "533": "IMX533", "294": "IMX294", "585": "IMX585", "678": "IMX678",
                 "715": "IMX715", "462": "IMX462", "662": "IMX662", "183": "IMX183", "071": "IMX071", "410": "IMX410",
                 "571": "IMX571", "455": "IMX455", "224": "IMX224", "385": "IMX385", "482": "IMX482", "676": "IMX676"}


def _sensores_spcc(siril, tipo="oscsensor"):
    antes = siril.get_siril_log() or ""
    siril.cmd("spcc_list", tipo)
    return [l for l in _log_nuevo(siril, antes) if "[SirilAstroPilot]" not in l and not l.startswith("spcc_list")]


MARCAS_DSLR = r"(?i)\b(canon|nikon|sony\s+(?:ilce|slt|nex|dsc|alpha|α)|pentax|ricoh|fujifilm|olympus|om\s?system|panasonic)"


def _norm_cam(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower().replace("mark", "mk"))


def _sensor_de_texto(texto):
    m = re.search(r"IMX\s?(\d{3})", texto)
    if m:
        return f"Sony IMX{m.group(1)}"
    m = re.search(r"(?i)(?:ASI|QHY|POA|Player\w*|Touptek\w*)\s?(\d{3,4})\s?(?:MC|MM|C)\b", texto)
    if m and m.group(1) in CAMARA_SENSOR:
        return f"Sony {CAMARA_SENSOR[m.group(1)]}"
    return None


def _camara_cabecera(k):
    return str(getattr(k, "instrume", "") or "").strip()


def _sensor_por_defecto(siril, k, ignorar_perfil=False):
    """Sensor de SPCC sin preguntar al modelo. Manda la cámara de la cabecera (INSTRUME) de ESTA imagen; el perfil
    (guia/perfil.md) sólo si la cabecera no dice nada y no se pide ignorarlo (fotos de otro equipo).
    Devuelve (sensor | None, origen, dslr_sin_curva). Nunca uno inventado: el 10 nov 2026 Qwen eligió «OmniVision
    OS08B10» para una ASI2600MC (IMX571); el 11 nov el perfil (IMX571) se habría aplicado a una Canon EOS 6D."""
    cam = _camara_cabecera(k)
    if cam:
        s = _sensor_de_texto(cam)
        if s:
            return s, f"cabecera INSTRUME ({cam})", None
        if re.search(MARCAS_DSLR, cam):
            disp = _sensores_spcc(siril)
            igual = [d for d in disp if _norm_cam(d) == _norm_cam(cam)]
            if igual:
                return igual[0], f"cabecera INSTRUME ({cam}, DSLR)", None
            return None, f"cabecera INSTRUME ({cam}, DSLR)", cam
    if not ignorar_perfil:
        try:
            s = _sensor_de_texto((GUIA_DIR / "perfil.md").read_text(encoding="utf-8"))
            if s:
                return s, "perfil.md", None
        except OSError:
            pass
    return None, None, None


def _gaia_local(siril=None):
    """¿Está instalado el Gaia astrométrico local de Siril (siril_cat_healpix8_astro.dat)? Lo usan platesolve y pcc."""
    cands = []
    if siril is not None:
        try:
            cands.append(siril.get_siril_config("core", "catalogue_gaia_astro"))
        except Exception:
            pass
    cands.append(os.path.join(os.environ.get("LOCALAPPDATA", ""), "siril", "siril_cat_healpix8_astro.dat"))
    if os.name != "nt":                  # Linux (~/.local/share/siril) y Siril de Flatpak
        cands += [str(H.dir_datos_usuario() / "siril" / "siril_cat_healpix8_astro.dat"),
                  str(Path.home() / ".var" / "app" / "org.siril.Siril" / "data" / "siril" / "siril_cat_healpix8_astro.dat")]
    return any(c and os.path.isfile(str(c)) for c in cands)


FALLO_CATALOGO = re.compile(r"(?i)libcurl|remote catalogue|catalogue server|catalog error|no stars identified|"
                            r"unable to retrieve|could not download|cannot create catalogue")


def _estrellas_color(q, L, sigma, max_n=3000, caja=3):
    """Estrellas no saturadas para equilibrar el blanco: máximos locales de L por encima de 30 σ, lejos del borde, sin
    ningún canal cerca de la saturación. Devuelve el flujo por canal (caja (2·caja+1)² sin fondo) de cada estrella."""
    h, w = L.shape
    alto = L > 30 * max(sigma, 1e-7)
    alto[:caja + 2, :] = alto[-caja - 2:, :] = False
    alto[:, :caja + 2] = alto[:, -caja - 2:] = False
    ys, xs = np.nonzero(alto)
    if len(ys) == 0:
        return np.zeros((0, 3))
    v = L[ys, xs]
    pico = np.ones(len(ys), bool)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dy or dx:
                pico &= v >= L[ys + dy, xs + dx]
    ys, xs, v = ys[pico], xs[pico], v[pico]
    tope = float(np.percentile(q.max(axis=0)[::7, ::7], 99.99))
    orden = np.argsort(-v)
    flujos = []
    for j in orden:
        y, x = ys[j], xs[j]
        blk = q[:, y - caja:y + caja + 1, x - caja:x + caja + 1]
        if blk.max() >= 0.9 * max(tope, 1e-6) or blk.max() > 0.95 or blk.min(axis=(1, 2)).min() < -5 * sigma:
            continue                                    # saturada o pegada a otra cosa rara
        flujos.append(blk.sum(axis=(1, 2)))
        if len(flujos) >= max_n:
            break
    return np.array(flujos) if flujos else np.zeros((0, 3))


def _color_ya_calibrado(siril):
    """El paso del historial de Siril si la imagen ya lleva una SPCC/PCC (deshacer la quita del historial); None si no."""
    try:
        hist = list(siril.get_image_history() or [])
    except Exception:
        return None
    for x in reversed(hist):
        if re.search(r"(?i)\bs?pcc\b|photometric|spectro", str(x)):
            return str(x)
    return None


def equilibrarColor(siril, referencia="estrellas", forzar=False, **_):
    """Paso 12, el de por defecto (30 nov 2026: tras estirar queda casi igual que la fotométrica; SPCC con calibrarColor
    sólo si el usuario la pide). También sin catálogo (sin internet o cámara sin curvas). Neutraliza el fondo (cada canal a la
    misma mediana del cielo) y equilibra el blanco para que el color medio de las estrellas no saturadas sea neutro
    (referencia «objeto»: el de las zonas brillantes). No es una calibración fotométrica: las estrellas de campo son de
    media algo amarillentas, así que el blanco queda un poco frío respecto a una SPCC. Deja deshacer."""
    info = H._info(siril)
    if info["canales"] != 3:
        raise RuntimeError("equilibrarColor necesita una imagen en color (3 canales).")
    hecha = None if forzar else _color_ya_calibrado(siril)
    if hecha:
        # 17 dic 2026 (M31 en SASpro con Qwen4): SPCC aplicada y después un balance encima → núcleo rosa.
        raise RuntimeError(f"La imagen ya tiene el color calibrado («{hecha[:80]}» en el historial): un balance encima "
                           "deshace la SPCC. No hace falta más color en lineal; si salió mal, deshacer primero. forzar: true "
                           "sólo si el usuario lo pide.")
    crudo = siril.get_image_pixeldata()             # orden de filas de Siril: la operación es por píxel
    p = _de_siril(crudo)
    if not _lineal(p):
        raise RuntimeError("La imagen no parece lineal (mediana > 0,05): el color se equilibra en lineal, antes de estirar.")
    c0 = _cielo(p)
    cielo = np.array(_cielo_por_canal(p, c0["_celdas"]), dtype=np.float32)
    q = p - cielo[:, None, None]
    L = q.mean(axis=0)
    ys, xs, S = c0["_celdas"]
    muestra = np.concatenate([L[y * S:(y + 1) * S:2, x * S:(x + 1) * S:2].ravel() for y, x in zip(ys, xs)])
    sigma = 1.4826 * float(np.median(np.abs(muestra - np.median(muestra))))
    if referencia == "objeto":
        umbral = float(np.percentile(L[::4, ::4], 99.5))
        m = (L > umbral) & (p.max(axis=0) < 0.9)
        n_ref = int(m.sum())
        if n_ref < 500:
            raise RuntimeError("No hay bastante objeto brillante sin saturar para tomarlo como blanco: usa referencia «estrellas».")
        medio = np.array([float(np.median(q[c][m])) for c in range(3)])
        dispersion = None
    else:
        fl = _estrellas_color(q, L, sigma)
        fl = fl[(fl > 0).all(axis=1)]
        n_ref = len(fl)
        if n_ref < 20:
            raise RuntimeError(f"Sólo {n_ref} estrellas útiles (no saturadas, sobre 30 σ): no se puede equilibrar el blanco "
                               "con fiabilidad.")
        lr = np.log(fl / fl[:, 1:2])                  # color de cada estrella respecto al verde
        medio = np.exp(np.median(lr, axis=0))
        dispersion = _r(float(1.4826 * np.median(np.abs(lr[:, [0, 2]] - np.median(lr[:, [0, 2]], axis=0)))), 3)
    factores = 1.0 / np.maximum(medio, 1e-6)
    factores = factores / factores[1]
    nivel = float(np.median(cielo))
    out = np.clip(q * factores[:, None, None].astype(np.float32) + nivel, 0, 1).astype(np.float32)
    _poner(siril, _a_siril(out, crudo.dtype).reshape(crudo.shape), "equilibrarColor")
    despues = _cielo_por_canal(out, c0["_celdas"])
    dom0 = 100.0 * (cielo.max() - cielo.min()) / max(float(cielo.mean()), 1e-9)
    dom1 = 100.0 * (max(despues) - min(despues)) / max(float(np.mean(despues)), 1e-9)
    return {"metodo": f"equilibrado sin catálogo (fondo neutro + blanco medio {'de las estrellas' if referencia != 'objeto' else 'del objeto'})",
            "aproximado": True, "referencia": referencia, "n_referencia": n_ref,
            "factores_rgb": [_r(float(x), 4) for x in factores], "cielo_por_canal_antes": [_r(float(x), 5) for x in cielo],
            "cielo_por_canal_despues": [_r(x, 5) for x in despues], "dominante_cielo_antes_pct": _r(dom0, 1),
            "dominante_cielo_pct": _r(dom1, 1), "dispersion_color_estrellas": dispersion,
            "nota": "Color aproximado, no fotométrico: dilo en el informe. Con internet (o el catálogo local) es mejor PCC/SPCC."}


def _con_respaldo(siril, lanzar, que):
    """Lanza pcc/spcc; si falla por el catálogo (sin conexión, servidor caído), cae a equilibrarColor avisando."""
    log0 = siril.get_siril_log() or ""
    try:
        lanzar()
        return None
    except Exception as e:
        texto = str(e) + "\n" + "\n".join(_log_nuevo(siril, log0))
        if not FALLO_CATALOGO.search(texto):
            raise
        r = equilibrarColor(siril)
        r["aviso"] = (f"{que} no pudo leer el catálogo de estrellas (servidor sin respuesta o sin internet): se ha aplicado "
                      "el equilibrado sin catálogo, que es aproximado. No repitas la misma llamada: si quieres PCC/SPCC, "
                      "instala el catálogo local o espera a que vuelva el servidor y pásalo con deshacer antes.")
        r["fallo_catalogo"] = [l for l in _log_nuevo(siril, log0) if FALLO_CATALOGO.search(l)][:3]
        return r


def _calibrar_pcc(siril, info, p, limitmag, catalogo):
    """PCC de Siril: color por fotometría de estrellas del catálogo, sin curvas de sensor ni filtro."""
    if limitmag is not None and not re.fullmatch(r"[+-]?\d+(\.\d+)?", str(limitmag).strip()):
        raise ValueError("limitmag: un número o un ajuste relativo con signo (+1, -1).")
    c0 = _cielo(p)
    antes_canal = _cielo_por_canal(p, c0["_celdas"])
    args = []
    if limitmag is not None:
        args.append(f"-limitmag={str(limitmag).strip()}")
    cat = str(catalogo or "").strip().lower()
    if not cat and _gaia_local():
        cat = "localgaia"                   # sin pedirlo: el Gaia local si está (sin internet y sin colas de VizieR)
    if cat:
        if cat not in ("nomad", "apass", "gaia", "localgaia"):
            raise ValueError("catalogo para PCC: nomad, apass, gaia o localgaia.")
        args.append(f"-catalog={cat}")
    log0 = siril.get_siril_log() or ""
    t0 = time.perf_counter()
    r_resp = _con_respaldo(siril, lambda: siril.cmd("pcc", *args), "PCC")
    if r_resp:
        return r_resp
    despues_canal = _cielo_por_canal(H._pixeles(siril, info), c0["_celdas"])
    medias = np.mean(despues_canal)
    dom = 100.0 * (max(despues_canal) - min(despues_canal)) / medias if medias > 0 else 0
    registro = [l for l in _log_nuevo(siril, log0) if "[SirilAstroPilot]" not in l]
    r = {"comando": " ".join(["pcc", *args]), "metodo": "PCC (fotométrica, sin curvas de sensor)",
         "segundos": _r(time.perf_counter() - t0, 1),
         "cielo_por_canal_antes": [_r(x, 5) for x in antes_canal], "cielo_por_canal_despues": [_r(x, 5) for x in despues_canal],
         "dominante_cielo_pct": _r(dom, 1), "registro": registro[-15:]}
    desv = [float(x) for x in re.findall(r"deviation:\s*([\d.]+)", "\n".join(registro))]
    m_est = re.search(r"using (\d+) stars", "\n".join(registro))
    if desv:
        r["dispersion_factores"] = [_r(x, 3) for x in desv]
    if m_est:
        r["estrellas_usadas"] = int(m_est.group(1))
    if any("imprecise" in l.lower() for l in registro):
        r["aviso_pcc"] = ("Siril dice que la solución es imprecisa (dispersión de factores "
                          + (f"hasta {max(desv):.2f}" if desv else "alta")
                          + ") y sugiere quitar el gradiente, aunque ya esté quitado: es su mensaje genérico cuando las "
                          "estrellas dan colores muy distintos entre sí. Causas habituales: viñeteo sin flats (cada canal cae "
                          "distinto hacia los bordes), campo muy amplio con extinción o color variable, o gradiente residual. "
                          "Dilo en el informe; el color sale de cientos de estrellas y suele ser bueno en el centro. Comprueba "
                          "la dominante del cielo y, si hay viñeteo de color hacia los bordes, revísalo antes de estirar.")
    if dom >= 5:
        r["aviso"] = (f"El cielo queda con una dominante del {round(dom, 1)} %: suele venir del gradiente; revisa el Paso 9 "
                      "o neutraliza el fondo antes de estirar.")
    return r


# ignorar_perfil se recuerda (12 h, sólo en la misma carpeta de trabajo o sus subcarpetas): IC 405 con Qwen (24 nov 2026, v7) lo pasó dos veces, le faltó el sensor, y a la
# tercera llamó sin él: salió SPCC con el IMX571 del perfil sobre datos de SetiAstro (otra cámara).
_IGNORAR_PERFIL = {"t": 0.0, "carpeta": ""}


def _misma_obra(a, b):
    """Dos carpetas de la misma pasada: iguales, o una dentro de la otra (…/siril y …/siril/capas)."""
    a, b = os.path.normcase(os.path.normpath(a or "")), os.path.normcase(os.path.normpath(b or ""))
    return bool(a and b) and (a == b or a.startswith(b + os.sep) or b.startswith(a + os.sep))


# 27 nov 2026 (Rafael): SPCC en modo banda estrecha para un dual band procesado SOLO (sin RGB con el que combinarlo). Con
# RGB, el dual band se desmezcla y su color lo pone la paleta o la inyección; un tri/quad band como única imagen se procesa
# como RGB con SPCC de banda ancha (regla de la guía, 13 nov 2026). Anchos de banda de los filtros más corrientes (nm).
_DUAL_BAND = [
    (r"l-?ultimate|ultimate", 3.0), (r"alp-?t.*3|3\s*nm", 3.0), (r"alp-?t|5\s*nm", 5.0), (r"l-?extreme|lextreme", 7.0),
    (r"nbz|ha-?o3|hao3|dual|duo", 7.0),
]


def _dual_band_spcc(filtro):
    """{rwl, rbw, gwl, gbw, bwl, bbw} para un filtro dual band Hα+OIII de OSC por su nombre; None si no lo es (o es
    tri/quad band, L-eNhance, o lleva SII)."""
    f = str(filtro or "").lower()
    if not f or re.search(r"tri|quad|enhance|s2|sii|hb|hbeta", f):
        return None
    for patron, ancho in _DUAL_BAND:
        if re.search(patron, f):
            return {"rwl": 656.3, "rbw": ancho, "gwl": 500.7, "gbw": ancho, "bwl": 500.7, "bbw": ancho}
    return None


def calibrarColor(siril, sensor=None, mono=False, forzar_sensor=False, filtro=None, lpf=None, filtros_rgb=None, blanco=None,
                  limitmag=None, catalogo=None, banda_estrecha=None, ignorar_perfil=False, fotometrica=False):
    """Paso 12 lineal: SPCC sobre la imagen cargada (lineal y con astrometría), con el cielo por canal antes y después.
    ignorar_perfil: la foto no es del equipo del perfil (no se usa su sensor). fotometrica: PCC (sin curvas de sensor)
    cuando la cámara no está en la base de SPCC (p. ej. muchas DSLR)."""
    info = H._info(siril)
    if info["canales"] != 3:
        raise RuntimeError("SPCC necesita una imagen en color (3 canales).")
    k = siril.get_image_keywords()
    if not _wcs(siril)["wcs"]:
        raise RuntimeError("La imagen no tiene astrometría: resolverAstrometria primero (Paso 8).")
    p = H._pixeles(siril, info)
    if not _lineal(p):
        raise RuntimeError("La imagen no parece lineal (mediana > 0,05): SPCC va en lineal, antes de estirar.")
    # Argumentos comprobados antes de lanzar spcc (Siril sólo responde «Argument error»).
    if limitmag is not None and not re.fullmatch(r"[+-]?\d+(\.\d+)?", str(limitmag).strip()):
        raise ValueError("limitmag: un número (magnitud límite, p. ej. 12) o un ajuste relativo con signo (+1, -1).")
    recordado = False
    carpeta = os.path.dirname(str(info.get("fichero") or ""))
    if ignorar_perfil:
        _IGNORAR_PERFIL.update(t=time.time(), carpeta=carpeta)
    elif not sensor and time.time() - _IGNORAR_PERFIL["t"] < 12 * 3600 and _misma_obra(carpeta, _IGNORAR_PERFIL["carpeta"]):
        ignorar_perfil, recordado = True, True
    if fotometrica:
        return _calibrar_pcc(siril, info, p, limitmag, catalogo)
    origen_sensor = "pedido"
    dslr = None
    if sensor and not mono and not forzar_sensor:
        esperado, origen, _ = _sensor_por_defecto(siril, k, ignorar_perfil)
        if esperado and esperado != sensor:
            raise ValueError(f"Según {origen}, el sensor es {esperado}, no «{sensor}». Usa {esperado} (o pasa "
                             "forzar_sensor: true si de verdad es otra cámara; ignorar_perfil: true si la foto es de otro equipo).")
    if not sensor and not mono:
        sensor, origen_sensor, dslr = _sensor_por_defecto(siril, k, ignorar_perfil)
        if dslr:
            raise ValueError(f"La cámara es una DSLR ({dslr}) que no está en la base de SPCC de Siril (sólo trae algunas "
                             "Canon y Nikon). No uses otra parecida: o calibrarColor con fotometrica: true (PCC, sin curvas "
                             "de sensor), o un sensor exacto de listaSPCC(oscsensor) que el usuario confirme como equivalente.")
        if not sensor and ignorar_perfil:
            # Otro equipo y cámara desconocida: no hay sensor que el modelo pueda saber; PCC directamente (antes el error
            # lo decía y el modelo repetía la llamada igual o quitaba ignorar_perfil y salía el sensor del perfil).
            r = _calibrar_pcc(siril, info, p, limitmag, catalogo)
            r["aviso"] = ((r.get("aviso") + " ") if r.get("aviso") else "") + (
                "Sin sensor conocido (la cabecera no lo dice y la foto no es del equipo del perfil"
                + (", recordado de una llamada anterior" if recordado else "") + "): hecho PCC, sin curvas de sensor. "
                "Si el usuario sabe la cámara, repite con sensor de listaSPCC(oscsensor).")
            return r
        if not sensor:
            raise ValueError("Falta el sensor de la cámara: la cabecera no lo dice"
                             + (" y se pidió ignorar el perfil" if ignorar_perfil else "")
                             + ". Pídeselo al usuario o mira listaSPCC(oscsensor); si no está, fotometrica: true (PCC). "
                             "No uses uno parecido: un sensor equivocado da un color equivocado.")
    if sensor and not mono and not lpf and re.search(MARCAS_DSLR, str(sensor)):
        if re.search(r"(?i)canon", str(sensor)):
            lpf = "Canon LPF"               # filtro de serie de las Canon sin modificar (curva medida en una 350D)
        elif re.search(r"(?i)nikon", str(sensor)) and str(sensor) in _sensores_spcc(siril, "osclpf"):
            lpf = str(sensor)               # la base trae el filtro de serie de algunas Nikon con el nombre del modelo
    if sensor and not mono:
        disp = _sensores_spcc(siril)
        if disp and sensor not in disp:
            cerca = [d for d in disp if any(tok in d for tok in re.findall(r"\d{3,4}", sensor))]
            raise ValueError(f"El sensor «{sensor}» no está en la lista de SPCC de este Siril. "
                             + (f"Parecidos: {', '.join(cerca)}. " if cerca else "") + "Usa un nombre exacto de listaSPCC.")
    c0 = _cielo(p)
    antes_canal = _cielo_por_canal(p, c0["_celdas"])
    args = []
    if limitmag is not None:
        args.append(f"-limitmag={str(limitmag).strip()}")
    if catalogo:
        args.append(f"-catalog={'localgaia' if str(catalogo) == 'localgaia' else 'gaia'}")
    filtro_cab = str(getattr(k, "filter", "") or "") if k else ""
    nb_auto = _dual_band_spcc(filtro_cab)
    if not nb_auto and not filtro_cab:          # 27 nov 2026: masters sin FILTER que lo llevan en el nombre (FILTER-HaO3)
        try:
            nombre = os.path.basename(str(siril.get_image_filename() or ""))
        except Exception:
            nombre = ""
        m = re.search(r"filter[-_]([^_.]+)", nombre, re.I)
        nb_auto = _dual_band_spcc(m.group(1) if m else nombre)
        if nb_auto:
            filtro_cab = f"{m.group(1) if m else nombre} (del nombre del fichero)"
    if isinstance(banda_estrecha, str) and banda_estrecha.strip().startswith("{"):
        banda_estrecha = json.loads(banda_estrecha)
    if isinstance(banda_estrecha, str) and banda_estrecha.strip().lower() in ("false", "no", ""):
        banda_estrecha = None
    if banda_estrecha is True or str(banda_estrecha).lower() in ("auto", "true", "si", "sí"):
        if not nb_auto:
            raise ValueError(f"banda_estrecha: no sé las rayas del filtro «{filtro_cab or 'sin FILTER en la cabecera'}». "
                             "Pásalas en nm: {rwl, rbw, gwl, gbw, bwl, bbw} (Hα 656,3; OIII 500,7; SII 672,4; Hβ 486,1).")
        banda_estrecha = nb_auto
    if isinstance(banda_estrecha, dict) and banda_estrecha:
        args.append("-narrowband")
        for clave in ("rwl", "rbw", "gwl", "gbw", "bwl", "bbw"):
            if clave in banda_estrecha:
                args.append(f"-{clave}={float(banda_estrecha[clave])}")
    if sensor:
        args.append(f'"-{"monosensor" if mono else "oscsensor"}={_nombre_spcc(sensor, "sensor")}"')
    if mono and filtros_rgb:
        for clave, nombre in zip(("rfilter", "gfilter", "bfilter"), filtros_rgb):
            args.append(f'"-{clave}={_nombre_spcc(nombre, "filtros_rgb")}"')
    if not mono and filtro:
        args.append(f'"-oscfilter={_nombre_spcc(filtro, "filtro")}"')
    if not mono and lpf:
        args.append(f'"-osclpf={_nombre_spcc(lpf, "lpf")}"')
    if blanco:
        args.append(f'"-whiteref={_nombre_spcc(blanco, "blanco")}"')
    log0 = siril.get_siril_log() or ""
    t0 = time.perf_counter()
    r_resp = _con_respaldo(siril, lambda: siril.cmd("spcc", *args), "SPCC")
    if r_resp:
        return r_resp
    p2 =H._pixeles(siril, info)
    c1 = _cielo(p2)
    despues_canal = _cielo_por_canal(p2, c0["_celdas"])
    medias = np.mean(despues_canal)
    dom = 100.0 * (max(despues_canal) - min(despues_canal)) / medias if medias > 0 else 0
    r = {"comando": " ".join(["spcc", *args]), "segundos": _r(time.perf_counter() - t0, 1),
         "cielo_por_canal_antes": [_r(x, 5) for x in antes_canal], "cielo_por_canal_despues": [_r(x, 5) for x in despues_canal],
         "dominante_cielo_pct": _r(dom, 1),
         "registro": [l for l in _log_nuevo(siril, log0) if "[SirilAstroPilot]" not in l][-15:]}
    if dom >= 5:
        r["aviso"] = (f"El cielo queda con una dominante del {round(dom, 1)} %: suele venir del gradiente; revisa el Paso 9 "
                      "o neutraliza el fondo antes de estirar.")
    if nb_auto and "-narrowband" not in args:
        r["nota_banda_estrecha"] = (f"El filtro de la cabecera («{filtro_cab}») es un dual band Hα+OIII. Si esta imagen se "
                                    "procesa SOLA (sin un RGB con el que combinarla), repite con banda_estrecha: true (SPCC "
                                    "en modo banda estrecha con las rayas del filtro). Con un RGB alineado no hace falta: "
                                    "se desmezcla y se inyecta.")
    if origen_sensor != "pedido":
        r["nota_sensor"] = f"Sensor {sensor} tomado de: {origen_sensor} (no lo indicaste)."
    if lpf and re.search(MARCAS_DSLR, str(sensor or "")):
        r["nota_lpf"] = (f"DSLR con filtro de serie «{lpf}». Si la cámara está modificada (sin filtro IR), repite con "
                         "lpf: «Generic / None» (nombre exacto en listaSPCC(osclpf)).")
    return r


# --- L15: separar estrellas con StarNet ---------------------------------------------------------------------

def _starnet2_exe(siril):
    """starnet2.exe (StarNet2 2.5+ por línea de comandos): config.json, preferencia de Siril, PATH o carpeta de instalación."""
    cands = [_config().get("starnet2")]
    try:
        cands.append(siril.get_siril_config("core", "starnet_exe"))
    except Exception:
        pass
    cands += [shutil.which("starnet2") or "",
              os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "StarNet2", "bin", "starnet2.exe")]
    if os.name != "nt":                  # Linux: el zip de StarNet2 deja «starnet2» en su carpeta
        cands += H.programas_instalados(("starnet2", "*[Ss]tar[Nn]et*/starnet2", "*[Ss]tar[Nn]et*/bin/starnet2"))
    for x in cands:
        if x and os.path.isfile(str(x)) and Path(str(x)).name.lower().startswith("starnet2"):
            return str(x)
    return None


def _separar_starnet2(siril, info, crudo, lineal, upscale, timeout=1800):
    """StarNet2 por su ejecutable sobre una copia FITS. Devuelve (starless, estrellas, texto) en el tipo de Siril."""
    exe = _starnet2_exe(siril)
    if not exe:
        raise RuntimeError("No encuentro starnet2.exe. Ponlo en Siril (Preferencias > Misceláneo > StarNet) o en "
                           "~/.sirilastropilot/config.json: {\"starnet2\": \"D:/.../starnet2.exe\"} (en Linux, la ruta de starnet2).")
    TRABAJO.mkdir(parents=True, exist_ok=True)
    for f in TRABAJO.glob("sn_*"):
        f.unlink()
    ent, sal, est = TRABAJO / "sn_entrada.fits", TRABAJO / "sn_starless.fits", TRABAJO / "sn_estrellas.fits"
    a = np.clip(_de_siril(crudo), 0, 1).astype(np.float32)
    siril.save_image_file(a if crudo.ndim == 3 else a[0], siril.get_image_fits_header() or "", str(ent))
    cmd = [exe, "-i", str(ent), "-o", str(sal), "-m", str(est), "-q"] + (["--linear"] if lineal else []) + \
          (["-u"] if upscale else [])
    pr = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if pr.returncode != 0 or not sal.exists():
        raise RuntimeError(f"StarNet2 falló (código {pr.returncode}): {(pr.stderr or pr.stdout)[-400:]}")

    def leer(f):
        d = np.asarray(siril.load_image_from_file(str(f)).data, dtype=np.float32)
        if d.ndim == 3 and d.shape[0] not in (1, 3) and d.shape[-1] in (1, 3):
            d = np.moveaxis(d, -1, 0)
        d = d.reshape(crudo.shape)
        return _a_siril(np.clip(_de_siril(d) if d.dtype != np.float32 else d, 0, 1), crudo.dtype).reshape(crudo.shape)

    sl = leer(sal)
    st = leer(est) if est.exists() else None
    texto = " ".join(Path(c).name if i == 0 or c.startswith(str(TRABAJO)) else c for i, c in enumerate(cmd))
    return sl, st, texto


def _reparar_nucleos(siril, aplicar=False):
    """unclipstars de Siril (27 nov 2026, Rafael): rehace el perfil de las estrellas con el núcleo saturado y baja toda la
    imagen lo justo para que nada pase de 1. Sólo si Siril ve estrellas saturadas. Devuelve (píxeles nuevos, detalle o None);
    sin aplicar, la imagen cargada vuelve a como estaba."""
    crudo = _crudo(siril)
    e0 = H._estrellas(siril)
    sat0 = int(e0.get("saturadas") or 0)
    if sat0 == 0:
        return crudo, None
    siril.cmd("unclipstars")
    nuevo = _crudo(siril)
    e1 = H._estrellas(siril)
    if not aplicar:
        _restaurar(siril, crudo)
    return nuevo, {"comando": "unclipstars", "saturadas_antes": sat0, "saturadas_despues": e1.get("saturadas"),
                   "nota": "Núcleos saturados rehechos antes de separar (la imagen se ha bajado un poco para que quepan)."}


def separarEstrellas(siril, estirar=None, upscale=False, motor="auto", forzar=False, nucleos=True):
    """Paso 15 lineal: StarNet. Deja la starless cargada y la capa de estrellas en un fichero.
    motor: siril (comando starnet), starnet2 (ejecutable StarNet2 2.5+ directo) o auto (Siril y, si falla, starnet2).
    No separa una imagen que ya está sin estrellas (salvo forzar)."""
    info = H._info(siril)
    p = H._pixeles(siril, info)
    _no_separar_dos_veces(p, forzar)
    lineal = _lineal(p)
    reparados = None
    if nucleos and lineal:                    # deja un estado de deshacer propio (comando de Siril)
        try:
            _, reparados = _reparar_nucleos(siril, aplicar=True)
        except Exception as e:
            reparados = {"error": f"unclipstars: {str(e)[:150]}"}
        if reparados and not reparados.get("error"):
            p = H._pixeles(siril, info)
    forzado = False
    if estirar is None:
        estirar = lineal
    elif lineal and not estirar:
        # StarNet necesita la imagen estirada; -stretch la estira, quita las estrellas y deshace el estirado (sigue
        # lineal). Sin él, en lineal la starless salía casi negra (mediana 0, máx 0,03): IC 1396 v4 en Siril, 15 nov 2026.
        estirar, forzado = True, True
    if motor not in ("auto", "siril", "starnet2"):
        raise ValueError("motor: auto, siril o starnet2.")
    wd = siril.get_siril_wd()
    if motor == "starnet2":
        r = _separar_directo(siril, info, p, lineal, upscale, wd)
        if reparados:
            r["nucleos"] = reparados
        return r
    antes = {f: os.path.getmtime(f) for f in glob.glob(os.path.join(wd, "starmask*"))}
    args = (["-stretch"] if estirar else []) + (["-upscale"] if upscale else [])
    t0 = time.perf_counter()
    try:
        siril.cmd("starnet", *args)
    except Exception as e:
        if motor == "auto" and _starnet2_exe(siril):
            r = _separar_directo(siril, info, p, lineal, upscale, wd)
            r["nota_motor"] = f"El comando starnet de Siril falló ({str(e)[:120]}); hecho con starnet2 directo."
            return r
        if "not found" in str(e).lower():
            raise RuntimeError("Siril no encuentra StarNet: indica la carpeta de StarNet en Preferencias > Misceláneo "
                               "(o el ejecutable) y vuelve a probar.") from e
        raise
    nuevos = [f for f in glob.glob(os.path.join(wd, "starmask*")) if os.path.getmtime(f) != antes.get(f)]
    info2 = H._info(siril)
    p2 = H._pixeles(siril, info2)
    quitado = float(np.mean(_lum(p) - _lum(p2)))
    r = {"comando": " ".join(["starnet", *args]), "segundos": _r(time.perf_counter() - t0, 1), "lineal": lineal,
         "starless": "cargada en Siril (sin guardar)", "estrellas": max(nuevos, key=os.path.getmtime) if nuevos else None,
         "senal_quitada_media": _r(quitado, 6), "imagen": info2,
         "nota": "Guarda la starless con guardarImagen. La capa de estrellas se abre luego con abrirImagen."}
    if reparados:
        r["nucleos"] = reparados
    if forzado:
        r["nota_estirar"] = ("La imagen es lineal: se ha usado -stretch aunque pediste estirar: false (sin él StarNet deja la "
                             "starless casi negra). La starless sigue lineal.")
    if quitado <= 0:
        r["aviso"] = "La starless no tiene menos señal que la original: ¿ha funcionado StarNet? Mira registro."
    m_antes, m_despues = float(np.median(_lum(p))), float(np.median(_lum(p2)))
    if m_antes > 0 and m_despues < 0.5 * m_antes:
        r["aviso_starless"] = (f"La starless ha perdido la nebulosa: mediana {m_despues:.6f} frente a {m_antes:.6f} antes. "
                               "No la uses: deshacer y repetir con estirar: true.")
    if not nuevos:
        r["aviso_estrellas"] = "No encuentro el fichero starmask en la carpeta de trabajo de Siril."
    return r


def _carpeta_capas(siril, info):
    """Carpeta para las capas de estrellas: la del fichero cargado (junto a las versiones), o trabajo/ si no se puede.
    Antes iban a la carpeta de trabajo de Siril (en M31 era Imágenes del usuario, 10 nov 2026)."""
    try:
        d = Path(info["fichero"]).parent
        if info["fichero"] and d.is_dir() and os.access(d, os.W_OK):
            return str(d)
    except Exception:
        pass
    TRABAJO.mkdir(parents=True, exist_ok=True)
    return str(TRABAJO)


def _separar_directo(siril, info, p, lineal, upscale, wd):
    wd = _carpeta_capas(siril, info)
    """separarEstrellas con starnet2.exe: pone la starless (con deshacer) y guarda las estrellas en la carpeta de Siril."""
    crudo = _crudo(siril)
    t0 = time.perf_counter()
    sl, st, texto = _separar_starnet2(siril, info, crudo, lineal, upscale)
    _poner(siril, sl, "SirilAstroPilot: StarNet2 starless")
    f_est = None
    if st is not None:
        base = Path(info["fichero"] or "imagen").stem
        f_est = os.path.join(wd, f"starmask_{base}.fit")
        n = 2
        while os.path.exists(f_est):
            f_est = os.path.join(wd, f"starmask_{base}_{n}.fit")
            n += 1
        siril.save_image_file(st if st.ndim == 3 and st.shape[0] > 1 else st.reshape(st.shape[-2:]),
                              siril.get_image_fits_header() or "", f_est)
    info2 = H._info(siril)
    p2 = H._pixeles(siril, info2)
    quitado = float(np.mean(_lum(p) - _lum(p2)))
    r = {"comando": texto, "motor": "starnet2", "segundos": _r(time.perf_counter() - t0, 1), "lineal": lineal,
         "starless": "cargada en Siril (sin guardar)", "estrellas": f_est, "senal_quitada_media": _r(quitado, 6),
         "imagen": info2, "nota": "Guarda la starless con guardarImagen. Capa de estrellas = original − starless "
                                 "(lineal si la imagen lo era): recombinarEstrellas con estirar_estrellas: true tras estirar."}
    if quitado <= 0:
        r["aviso"] = "La starless no tiene menos señal que la original: ¿ha funcionado StarNet2?"
    return r


# --- Herramientas de IA de RC Astro por su programa de línea de comandos (rc-astro) ---------------------------
# Productos: sxt (quitar estrellas), nxt (ruido), bxt (deconvolución). Se llaman sobre una copia FITS 0–1; la salida
# FITS conserva el orden de filas de la entrada (README-DEVS del CLI, sección 17), así que vuelve tal cual a Siril.

def _rcastro_exe():
    cands = [_config().get("rcastro"), shutil.which("rc-astro") or "",
             os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "RC-Astro", "CLI", "rc-astro.exe"),
             "/Applications/RC-Astro/CLI/rc-astro"]
    if os.name != "nt":
        cands += H.programas_instalados(("RC-Astro/CLI/rc-astro", "RC-Astro/rc-astro", "rc-astro/rc-astro", "rc-astro"))
    for x in cands:
        if x and os.path.isfile(str(x)):
            return str(x)
    return None


def _rcastro(siril, crudo, producto, args=(), timeout=1800, reescalar_alto=False):
    """Ejecuta 'rc-astro <producto>' sobre la imagen 'crudo'. Devuelve ({nombre: array tipo Siril}, texto del comando).
    reescalar_alto: si la salida pasa de 1 (la deconvolución concentra el flujo en núcleos más pequeños), se divide toda la
    imagen por su máximo en vez de recortar: recortar crea núcleos planos que cuentan como estrellas saturadas (11 nov 2026:
    327 → 1596 tras --correct-only). Sólo para salidas únicas (no para starless + estrellas, que deben sumar)."""
    exe = _rcastro_exe()
    if not exe:
        raise RuntimeError("No encuentro rc-astro (CLI de RC Astro). Instálalo o pon su ruta en ~/.sirilastropilot/config.json: "
                           "{\"rcastro\": \"C:/Program Files/RC-Astro/CLI/rc-astro.exe\"}.")
    d = TRABAJO / f"rc_{producto}"
    d.mkdir(parents=True, exist_ok=True)
    for f in d.glob("*"):
        f.unlink()
    ent, sal = d / "entrada.fits", d / "salida.fits"
    a = np.clip(_de_siril(crudo), 0, 1).astype(np.float32)
    holgura = 0.5 if reescalar_alto else 1.0          # rc-astro recorta su salida a 1: margen para núcleos que suben
    if holgura != 1.0:
        a = a * np.float32(holgura)
    siril.save_image_file(a if crudo.ndim == 3 else a[0], siril.get_image_fits_header() or "", str(ent))
    cmd = [exe, producto, str(ent), "-o", str(sal), "--overwrite", *[str(x) for x in args]]
    pr = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if pr.returncode != 0 or not sal.exists():
        raise RuntimeError(f"rc-astro {producto} falló (código {pr.returncode}): {(pr.stderr or pr.stdout)[-400:]}")
    out = {}
    for f in d.glob("*.fits"):
        if f.name == ent.name:
            continue
        x = np.asarray(siril.load_image_from_file(str(f)).data)
        if x.ndim == 3 and x.shape[0] not in (1, 3) and x.shape[-1] in (1, 3):
            x = np.moveaxis(x, -1, 0)
        x = _de_siril(x)
        if holgura != 1.0:
            x = x / np.float32(holgura)                   # vuelta a la escala original
            # núcleos por encima de 1: se recortan solo ellos (Lemmon 27-nov: bajar toda la imagen por el máximo,
            # ×0,5 con un núcleo a 2, oscurecía el cielo y daba «anillos oscuros 100 %» y una FWHM falsa)
            sobre = int((x > 1.0).sum())
            if sobre:
                out["_recortados_px"] = sobre
            # sin recortar canal a canal: el canal mayor pasa por una rodilla suave y los otros se escalan igual, así el
            # núcleo conserva el color de la estrella (Lemmon 27-nov: recortar dejaba un píxel rosado en el centro)
            if x.ndim == 3 and x.shape[0] == 3:
                # 28-nov (Lemmon): BlurX sube cada canal del núcleo a su manera (hueco en el verde, centro rojo); donde
                # pasa de 0,9 el núcleo toma el color de la entrada y una rodilla sin meseta (si no, anillos al calibrar)
                if producto == "bxt" and a.ndim == 3 and a.shape == x.shape:
                    try:
                        import tomas_estrellas as _TE
                        x, npn = _TE.proteger_nucleos_deconv(a / np.float32(holgura), x)
                        if npn:
                            out["_nucleos_protegidos"] = npn
                    except Exception as ex:  # noqa: BLE001
                        out["_nucleos_protegidos"] = f"error: {ex}"
                m = x.max(0)
                k = 0.9
                s_ = m > k
                if s_.any():
                    m2 = np.where(s_, k + (1 - k) * np.tanh((m - k) / (1 - k)), m)
                    x = x * np.where(s_, m2 / np.maximum(m, 1e-9), 1.0)[None].astype(np.float32)
        if producto == "nxt" and holgura == 1.0 and x.ndim == 3 and x.shape == a.shape:
            # 28-nov (Lemmon): NXT rehace los núcleos brillantes (0,9 → 1,0–2,0, cada canal distinto): vuelven a la entrada
            try:
                import tomas_estrellas as _TE
                x, npn = _TE.proteger_nucleos_nxt(a, x)
                if npn:
                    out["_nucleos_protegidos_nxt"] = npn
            except Exception as ex:  # noqa: BLE001
                out["_nucleos_protegidos_nxt"] = f"error: {ex}"
        x = np.clip(x, 0, 1)
        out["salida" if f.name == sal.name else f.stem] = _a_siril(x, crudo.dtype).reshape(crudo.shape)
    texto = " ".join(["rc-astro", producto, *[str(x) for x in args]])
    return out, texto


# --- L15: comparar motores para quitar estrellas ---------------------------------------------------------------

def _medir_starless(base, z, sl, est):
    """Criterios neutros: restos de estrellas, agujeros donde había estrellas, objeto quitado, aporte de la capa."""
    L0, L1 = _lum(base), _lum(sl)
    nucleos = z["est_px"]
    hp0 = z["hp"]
    hp1 = L1 - _caja(L1, 5)
    s = max(z["ruido"], 1e-9)
    picos = nucleos & (hp0 > 5 * s)
    restos = 100.0 * float(np.clip(hp1[picos], 0, None).sum()) / max(float(hp0[picos].sum()), 1e-12) if picos.any() else None
    loc = _caja(L1, 6)
    agujeros = 100.0 * float((L1[picos] < loc[picos] - 3 * s).mean()) if picos.any() else None
    # Objeto quitado con medianas de celdas de 64 px: la mediana no ve las estrellas (ocupan poco de cada celda),
    # así que solo cuenta lo que el motor quita de la nebulosa. Con píxeles, en un campo de Vía Láctea las estrellas
    # débiles fuera de los núcleos contaban como objeto (IC 1396: 15–19 % para los dos motores).
    S = z["S"]
    obj_c = z["obj_c"]
    cielo = z["medidas"]["cielo"]
    if obj_c.any():
        m0, m1 = _celdas(L0, S)[obj_c], _celdas(L1, S)[obj_c]
        senal = float((m0 - cielo).sum())
        quitado = 100.0 * float((m0 - m1).sum()) / senal if senal > 0 else None
    else:
        quitado = None
    return {"restos_estrellas_pct": _r(restos, 2), "agujeros_pct": _r(agujeros, 2), "objeto_quitado_pct": _r(quitado, 2),
            "capa_estrellas_media": _r(float(_lum(est).mean()), 6) if est is not None else None}


def estrellasCandidatos(siril, motores=None, objeto_max=2.0, tipo=None, forzar=False, patron=True, nucleos=True):
    """Paso 15 lineal: quita las estrellas con StarNet y con StarX (los que estén instalados) y, sobre imagen ESTIRADA,
    también con SyQon Axiom Mini; mide y recomienda. La imagen no cambia: aplicarCandidato(id) pone la starless elegida y
    devuelve su capa de estrellas. No separa una imagen que ya está sin estrellas (salvo forzar). patron (por defecto
    true): con StarX quita antes la malla de 2 px que crece con las estrellas brillantes (anillos con malla en dual band)."""
    info = H._info(siril)
    crudo = _crudo(siril)
    p = _pantalla(crudo, info)
    _no_separar_dos_veces(p, forzar)
    lineal = _lineal(p)
    huella = _huella(crudo)
    crudo_orig = crudo
    reparados = None
    if nucleos and lineal:
        # Todos los motores separan la imagen con los núcleos rehechos (unclipstars); la imagen cargada no cambia hasta
        # aplicarCandidato, que pone la starless de esa versión y da su capa de estrellas.
        try:
            crudo, reparados = _reparar_nucleos(siril)
            if reparados:
                p = _pantalla(crudo, info)
        except Exception as e:
            crudo, reparados = crudo_orig, {"error": f"unclipstars: {str(e)[:150]}"}
    z = _zonas(p)
    grupo = "estrellas"
    _limpiar_grupo(grupo)
    wd = _carpeta_capas(siril, info)
    base = Path(info["fichero"] or "imagen").stem
    r = {"lineal": lineal, "candidatos": [], "errores": []}
    if reparados:
        r["nucleos"] = reparados
    import cosmic as _cosmic
    if motores is None:
        motores = ("starnet", "starx") + (("syqon",) if not lineal and _syqon.hay("axiom-mini") else ())
        # 27 nov 2026 (Rafael): Darkstar de Cosmic Clarity, motor gratis más, si está instalado
        if lineal:                               # prueba real 27-nov: en lineal se llevó el 36,5 % del objeto
            r.setdefault("omitidos", []).append("Cosmic Clarity Darkstar: sólo sobre imagen estirada (en lineal quitó el 36 % "
                                                "del objeto en la prueba); motores=[\"cosmic\"] para forzarlo.")
        elif _cosmic.hay("estrellas"):
            motores += ("cosmic",)
        else:
            r.setdefault("omitidos", []).append("Cosmic Clarity Darkstar: " + str(_cosmic.falta("estrellas")) + ".")
    if isinstance(motores, str):
        motores = tuple(x.strip() for x in motores.split(",") if x.strip())
    if lineal and "syqon" in motores:
        motores = tuple(m for m in motores if m != "syqon")
        r.setdefault("omitidos", []).append("SyQon Axiom Mini: solo sobre imagen estirada (en lineal la starless sale plana "
                                            "o con rejilla magenta). Separa después de estirar para compararlo.")
    n = 0
    for m in motores:
        n += 1
        t0 = time.perf_counter()
        try:
            if m == "syqon":
                try:
                    sq = _syqon_en(crudo, _syqon.estrellas)
                except _syqon.ErrorSyQon as e:
                    _syqon_error(r, "SyQon Axiom Mini", e)
                    continue
                sl, st, texto, nombre = sq["salida"], sq.get("estrellas"), sq["comando"], "SyQon Axiom Mini"
            elif m == "cosmic":
                try:
                    cc = _cosmic.sin_estrellas(np.clip(_de_siril(crudo), 0, 1))
                except _cosmic.ErrorCosmic as e:
                    r["errores"].append(str(e))
                    continue
                sl = _a_siril(cc["salida"], crudo.dtype).reshape(crudo.shape)
                st, texto, nombre = None, cc["comando"], "Cosmic Clarity Darkstar"
            elif m == "starnet":
                sl, st, texto = _separar_starnet2(siril, info, crudo, lineal, False)
                nombre = "StarNet2"
            elif m == "starx":
                # IC 1396 (25 nov 2026): en las capas de dual band la malla de 2 px crece con las estrellas brillantes y
                # StarX deja un disco con malla y un anillo. Se quita antes (relativa a la señal) y las estrellas salen
                # como original − starless.
                ent = crudo
                if patron:
                    a0 = _de_siril(crudo)
                    ent = _a_siril(np.stack([_patron_2px_relativo(c) for c in a0]), crudo.dtype).reshape(crudo.shape)
                out, texto = _rcastro(siril, ent, "sxt", ["--stars"])
                sl = out.pop("salida")
                st = next(iter(out.values())) if out else None
                if patron:
                    # La malla relativa no sale entera en el perfil de una estrella brillante: StarX la deja en la
                    # starless como un disco de malla fina. Segunda pasada aditiva de ventana 3 sobre la starless, ya
                    # plana: malla del anillo 0,015 → 0,0004, grano fino −1,6 % (OIII de IC 1396 en SASpro, 25 nov 2026).
                    s0 = _de_siril(sl).reshape(np.shape(_de_siril(ent)))
                    s0 = np.clip(np.stack([c - _patron_2px(c, 3) for c in s0.reshape(-1, *s0.shape[-2:])]), 0, 1)
                    sl = _a_siril(s0, crudo.dtype).reshape(crudo.shape)
                    # estrellas = entrada sin malla − starless. NO recortar la starless al original: el original
                    # lleva la malla y el ruido, y min(starless, original) volvía a meter la malla junto a las estrellas
                    # brillantes y oscurecía el cielo (anillo oscuro con malla; IC 1396 SASpro, 25 nov 2026).
                    st = _a_siril(np.clip(_de_siril(ent) - _de_siril(sl), 0, 1), crudo.dtype).reshape(crudo.shape)
                nombre = "StarX"
            else:
                raise ValueError("motor desconocido (starnet, starx, syqon, cosmic)")
            if st is None:                                  # capa = original − starless
                st = _a_siril(np.clip(_de_siril(crudo) - _de_siril(sl), 0, 1), crudo.dtype).reshape(crudo.shape)
            f_est = os.path.join(wd, f"starmask_{base}_{m}.fit")
            k = 2
            while os.path.exists(f_est):
                f_est = os.path.join(wd, f"starmask_{base}_{m}_{k}.fit")
                k += 1
            siril.save_image_file(st if st.ndim == 3 and st.shape[0] > 1 else st.reshape(st.shape[-2:]),
                                  siril.get_image_fits_header() or "", f_est)
            met = _medir_starless(p, z, _pantalla(sl, info), _pantalla(st, info))
            cid = _guardar_candidato(grupo, n, sl, {"nombre": nombre, "comando": texto, "huella_base": huella,
                                                    "metricas": met, "estrellas": f_est})
            r["candidatos"].append({"id": cid, "metodo": nombre, "comando": texto, "estrellas": f_est, "metricas": met,
                                    "segundos": _r(time.perf_counter() - t0, 1)})
        except Exception as e:
            r["errores"].append(f"{m}: {e}")
    c = r["candidatos"]

    def v(x, k, d=1e9):
        y = x["metricas"][k]
        return d if y is None else y
    ok = [x for x in c if v(x, "objeto_quitado_pct", 0) <= objeto_max]
    mejor = min(ok or c, key=lambda x: (v(x, "restos_estrellas_pct") + v(x, "agujeros_pct", 0))) if c else None
    if mejor:
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: deja {mm['restos_estrellas_pct']} % de restos de estrellas, {mm['agujeros_pct']} % de "
                       f"agujeros y se lleva el {mm['objeto_quitado_pct']} % del objeto"
                       + ("" if ok else f" (todos se llevan más del {objeto_max} % del objeto: revisar con previa)") + ".")
    else:
        r["motivo"] = "Ningún motor ha funcionado: ver errores."
    r["leyenda"] = ("restos_estrellas_pct: energía de los picos de estrella que queda en la starless (menos es mejor). agujeros_pct: "
                    "% de núcleos que quedan por debajo del fondo de alrededor (huecos oscuros). objeto_quitado_pct: señal del "
                    "objeto (fuera de estrellas y halos) que se lleva el motor. La imagen NO ha cambiado: aplicarCandidato(id) "
                    "pone la starless y devuelve la ruta de su capa de estrellas.")
    _asegurar_restaurado(siril, crudo_orig, huella, r)
    _galeria(r, info, p, "estrellas")
    return r


# --- L11/L13: deconvolución comparada --------------------------------------------------------------------------
# 27 nov 2026 (Rafael): nitidezLineal sólo usaba BlurX, así que no comparaba nada y sin licencia de RC Astro no había
# deconvolución. Ahora compara, con los que estén instalados: BlurX (rc-astro bxt), Richardson-Lucy y Wiener de Siril con
# la PSF medida en las estrellas (makepsf stars), SyQon Parallax y Cosmic Clarity. Como el resto de *Candidatos, la imagen
# NO cambia: aplicarCandidato(id).

def _medir_nitidez(siril, a, escala, z0, cielo0, info):
    """Estrellas (Siril, sobre los píxeles 'a' puestos un momento), ruido del cielo y anillos oscuros junto a las estrellas."""
    _restaurar(siril, a)
    e = H._estrellas(siril, escala)
    q = _pantalla(a, info)
    L = _lum(q)
    c = _cielo(q)
    anillo = _dilatar(z0["est_px"], 4) & ~z0["est_px"]
    # Anillo oscuro (Gibbs): píxeles del anillo de 4 px alrededor de las estrellas que quedan más de 4 ruidos del cielo por
    # DEBAJO de como estaban en la de partida (la deconvolución no debería oscurecer el fondo junto a las estrellas).
    sigma = max(cielo0["ruido_rel"] * cielo0["cielo"], 1e-7)
    oscuros = (100.0 * float((L[anillo] < z0["L0"][anillo] - 4 * sigma).mean()) if anillo.any() and "L0" in z0 else None)
    return {"n": e.get("n"), "fwhm_px": e.get("fwhm_px_mediana"), "redondez": e.get("redondez_mediana"),
            "saturadas": e.get("saturadas"), "ruido_rel": c["ruido_rel"], "anillos_oscuros_pct": _r(oscuros, 3)}


def _dilatar(m, r):
    """Máscara agrandada r px (caja), sin scipy."""
    return _caja(m.astype(np.float32), r) > 0


def nitidezLineal(siril, solo_corregir=False, estrellas=0.5, nebulosa=0.5, halos=0.0, motores=None, iteraciones=10):
    """Pasos 11/13 lineales: compara deconvoluciones y recomienda. solo_corregir: sólo corregir la forma de las estrellas
    (BlurX --correct-only y SyQon Parallax sin deblur; Siril no tiene «sólo corregir»). La imagen NO cambia."""
    info = H._info(siril)
    crudo = _crudo(siril)
    p = _pantalla(crudo, info)
    if not _lineal(p):
        raise RuntimeError("La imagen no parece lineal: la deconvolución va en lineal (Pasos 11 y 13).")
    k = siril.get_image_keywords()
    escala = (206.265 * k.pixel_size_x * max(1, k.binning_x or 1) / k.focal_length
              if k and k.focal_length and k.pixel_size_x else None)
    huella = _huella(crudo)
    grupo = "nitidez"
    _limpiar_grupo(grupo)
    z0 = dict(_zonas(p), L0=_lum(p))
    c0 = _cielo(p)
    antes = _medir_nitidez(siril, crudo, escala, z0, c0, info)
    r = {"solo_corregir": bool(solo_corregir), "antes": antes, "candidatos": [], "errores": []}
    import cosmic as _cosmic
    if motores is None:
        motores = ["bxt", "parallax"] if solo_corregir else ["bxt", "rl", "wiener", "parallax", "cosmic"]
    if "bxt" in motores and not _rcastro_exe():
        motores = [m for m in motores if m != "bxt"]
        r.setdefault("omitidos", []).append("BlurX: no está el CLI de RC Astro (rc-astro).")
    if "parallax" in motores and not _syqon.hay("parallax-nano"):
        motores = [m for m in motores if m != "parallax"]
        r.setdefault("omitidos", []).append("SyQon Parallax: SyQon Studio no está instalado.")
    if "cosmic" in motores and not _cosmic.hay("nitidez"):
        motores = [m for m in motores if m != "cosmic"]
        r.setdefault("omitidos", []).append("Cosmic Clarity: " + str(_cosmic.falta("nitidez")) + ".")
    psf_lista = False
    n = 0
    try:
        for m in motores:
            n += 1
            t0 = time.perf_counter()
            try:
                extra = {}
                if m == "bxt":
                    args = (["--correct-only"] if solo_corregir else
                            [f"--ss={float(estrellas):.2f}", f"--sn={float(nebulosa):.2f}", f"--ash={float(halos):.2f}"])
                    out, texto = _rcastro(siril, crudo, "bxt", args, reescalar_alto=True)
                    res, nombre = out["salida"], "BlurX" + (" (sólo corregir)" if solo_corregir else "")
                    if out.get("_recortados_px"):
                        extra["nucleos_recortados_a_1_px"] = out["_recortados_px"]
                    if out.get("_nucleos_protegidos"):
                        extra["nucleos_protegidos"] = out["_nucleos_protegidos"]
                elif m in ("rl", "wiener"):
                    if solo_corregir:
                        raise ValueError("Siril no tiene «sólo corregir»: pasa solo_corregir: false")
                    _restaurar(siril, crudo)
                    if not psf_lista:
                        siril.cmd("makepsf", "stars", "-sym")
                        psf_lista = True
                    if m == "rl":
                        cmd = ["rl", f"-iters={int(iteraciones)}", "-tv"]
                        nombre = f"Richardson-Lucy de Siril ({int(iteraciones)} iteraciones, PSF de las estrellas)"
                    else:
                        cmd = ["wiener"]
                        nombre = "Wiener de Siril (PSF de las estrellas)"
                    siril.cmd(*cmd)
                    res = _crudo(siril)
                    texto = "makepsf stars -sym; " + " ".join(cmd)
                elif m == "parallax":
                    try:
                        sq = _syqon_en(crudo, _syqon.parallax, aplicacion=0.5, deblur=not solo_corregir)
                    except _syqon.ErrorSyQon as e:
                        _syqon_error(r, "SyQon Parallax", e)
                        continue
                    if sq.get("descartar"):
                        r.setdefault("omitidos", []).append("SyQon Parallax: " + sq["descartar"])
                        continue
                    res, texto, nombre = sq["salida"], sq["comando"], "SyQon Parallax Nano"
                elif m == "cosmic":
                    if solo_corregir:
                        raise ValueError("Cosmic Clarity no tiene «sólo corregir»")
                    try:
                        cc = _cosmic.nitidez(np.clip(_de_siril(crudo), 0, 1), estrellas=estrellas, nebulosa=nebulosa)
                    except _cosmic.ErrorCosmic as e:
                        r["errores"].append(str(e))
                        continue
                    res = _a_siril(cc["salida"], crudo.dtype).reshape(crudo.shape)
                    texto, nombre = cc["comando"], "Cosmic Clarity (nitidez)"
                else:
                    raise ValueError("motor desconocido (bxt, rl, wiener, parallax, cosmic)")
                met = _medir_nitidez(siril, res, escala, z0, c0, info)
                if antes.get("fwhm_px") and met.get("fwhm_px"):
                    met["fwhm_cambio_pct"] = _r(100.0 * (met["fwhm_px"] / antes["fwhm_px"] - 1), 1)
                if antes.get("ruido_rel") and met.get("ruido_rel") is not None:
                    met["ruido_cambio_pct"] = _r(100.0 * (met["ruido_rel"] / max(antes["ruido_rel"], 1e-9) - 1), 1)
                cid = _guardar_candidato(grupo, n, res, {"nombre": nombre, "comando": texto, "huella_base": huella,
                                                         "metricas": met})
                r["candidatos"].append({"id": cid, "metodo": nombre, "comando": texto, "metricas": met, **extra,
                                        "segundos": _r(time.perf_counter() - t0, 1)})
            except Exception as e:
                r["errores"].append(f"{m}: {e}")
    finally:
        _restaurar(siril, crudo)
    c = r["candidatos"]

    def g(x, k, d):
        v = x["metricas"].get(k)
        return d if v is None else v
    sat0 = antes.get("saturadas") or 0
    osc0 = antes.get("anillos_oscuros_pct") or 0
    # Sin artefactos: no más de un 25 % de ruido, ni más de un 2 % del anillo oscurecido, ni un 20 % más de saturadas.
    ok = [x for x in c if g(x, "ruido_cambio_pct", 0) <= 25 and g(x, "anillos_oscuros_pct", 0) <= osc0 + 2.0
          and g(x, "saturadas", 0) <= sat0 * 1.2 + 5]
    for x in c:
        if x not in ok:
            x["no_cumple"] = "más ruido (+25 %), anillos oscuros o estrellas saturadas nuevas"
    mejor = min(ok, key=lambda x: g(x, "fwhm_px", 99)) if ok else None
    if mejor:
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: FWHM {antes.get('fwhm_px')} → {mm.get('fwhm_px')} px "
                       f"({mm.get('fwhm_cambio_pct')} %), ruido {mm.get('ruido_cambio_pct')} %, sin anillos oscuros nuevos.")
    else:
        r["recomendado"] = None
        r["motivo"] = ("Ninguno mejora sin artefactos: sigue sin deconvolución o mira los candidatos al 100 %."
                       if c else "Ningún motor ha funcionado: ver errores y omitidos.")
    r["leyenda"] = ("fwhm_px: tamaño mediano de las estrellas (menor = más nítido). ruido_cambio_pct: ruido del cielo frente a "
                    "la de partida (la deconvolución lo sube). anillos_oscuros_pct: % del anillo de 4 px alrededor de las estrellas "
                    "que queda más de 4 ruidos por debajo de la de partida (anillos de Gibbs). La imagen NO ha cambiado: aplicarCandidato(id). "
                    "En Paso 11 (sólo corregir) mira sobre todo la redondez; en Paso 13, la FWHM y un recorte al 100 %.")
    _asegurar_restaurado(siril, crudo, huella, r)
    _galeria(r, info, p, "diferencia")
    return r


# --- NL1: estirado -------------------------------------------------------------------------------------------

TIPOS = {"galaxia": (0.07, 0.12), "nebulosa": (0.10, 0.15), "cumulo": (0.10, 0.15), "nebulosa_oscura": (0.12, 0.20)}


def _fallos(c, lim):
    f = []
    if c["ruido_rel"] > lim["ruido"]:
        f.append(f"ruido del cielo {c['ruido_rel']} > {lim['ruido']}")
    if c["cero_pct"] > lim["cero"]:
        f.append(f"sombras a 0 {c['cero_pct']} % > {lim['cero']} %")
    if c["alto_pct"] > lim["alto"]:
        f.append(f"luces > 0,95 {c['alto_pct']} % > {lim['alto']} %")
    return f


def _medir(siril, info):
    return _cielo(H._pixeles(siril, info))


def _punto_negro(siril, info, c, cielo, por_canal=False):
    """Lleva el cielo medido c['cielo'] a 'cielo' con un punto negro lineal (linstretch).
    por_canal: un punto negro por canal (numpy), para que el cielo de cada canal quede en 'cielo'. Con uno común,
    una diferencia pequeña entre canales en lineal (1,5 % en IC 1396) se hace grande al restar mucho fondo (8,7 %)."""
    if por_canal and info["canales"] > 1:
        crudo = _crudo(siril)
        rgb = _cielo_por_canal(_pantalla(crudo, info), c["_celdas"])
        bps = [max(0.0, (s - cielo) / (1 - cielo)) for s in rgb]
        if max(bps) <= 0:
            return 0.0, c
        a = _de_siril(crudo)
        for k, bp in enumerate(bps):
            a[k] = (a[k] - bp) / (1 - bp)
        _restaurar(siril, _a_siril(np.clip(a, 0, 1), crudo.dtype).reshape(crudo.shape))
        return float(np.mean(bps)), _medir(siril, info)
    if c["cielo"] <= cielo:
        return 0.0, c
    bp = (c["cielo"] - cielo) / (1 - cielo)
    siril.cmd("linstretch", f"-BP={bp:.6f}", "-clipmode=clip")
    return bp, _medir(siril, info)


def _ghs_al_fallo(siril, info, crudo, cielo, lim, maxp=25):
    m0 = float(np.median(_lum(_pantalla(crudo, info))))
    modo = lim.get("modo", "-even")
    siril.cmd("ght", "-D=2.5", "-B=12", f"-SP={max(m0, 1e-5):.6f}", "-LP=0", "-HP=0.95", modo)
    c = _medir(siril, info)
    pasadas = [{"n": 1, "D": 2.5, "B": 12, "SP": _r(m0, 5), "cielo": c["cielo"], "ruido_rel": c["ruido_rel"]}]
    D, motivo, desc = 1.0, "máximo de pasadas", 0
    for n in range(2, maxp + 1):
        prev = _crudo(siril)
        sp = c["cielo"]
        if lim.get("celdas_debil") is not None:          # variante «señal débil»: SP en el nivel del disco débil
            sp = _nivel_debil(_pantalla(prev, info), lim["celdas_debil"]) or sp
        siril.cmd("ght", f"-D={D:.3f}", "-B=6", f"-SP={max(sp, 1e-5):.6f}", "-LP=0", "-HP=0.92", modo)
        c1 = _medir(siril, info)
        bp, c1 = _punto_negro(siril, info, c1, cielo, lim.get("por_canal"))
        f = _fallos(c1, lim)
        if f:
            _restaurar(siril, prev)
            desc += 1
            if D / 2 < 0.03:
                motivo = f"fallo con la pasada más corta (D {D}): {'; '.join(f)}; se queda la anterior"
                break
            D /= 2
            continue
        pasadas.append({"n": n, "D": D, "B": 6, "SP": _r(c["cielo"], 4), "punto_negro": _r(bp, 5),
                        "cielo": c1["cielo"], "ruido_rel": c1["ruido_rel"]})
        c = c1
    if c["cielo"] < cielo - 0.02:
        motivo += f" (el cielo se queda en {c['cielo']}, por debajo del objetivo)"
    return c, {"pasadas": len(pasadas), "descartadas": desc, "parada": motivo, "detalle": pasadas[-6:]}


def _asinh_al_fallo(siril, info, crudo, cielo, lim):
    """Arcsinh: el factor más alto que no falla (búsqueda en escala log), después punto negro al cielo objetivo."""
    tope = 100000.0
    lo, hi, mejor = np.log(2.0), np.log(tope), None
    for _ in range(12):
        mid = (lo + hi) / 2
        s = float(np.exp(mid))
        _restaurar(siril, crudo)
        siril.cmd("asinh", f"{s:.2f}")
        c = _medir(siril, info)
        _, c = _punto_negro(siril, info, c, cielo, lim.get("por_canal"))
        if _fallos(c, lim):
            hi = mid
        else:
            mejor, lo = (s, c), mid
    if not mejor:
        raise RuntimeError("ningún factor de arcsinh cumple los límites")
    s, _ = mejor
    _restaurar(siril, crudo)
    siril.cmd("asinh", f"{s:.2f}")
    c = _medir(siril, info)
    bp, c = _punto_negro(siril, info, c, cielo, lim.get("por_canal"))
    d = {"factor": _r(s, 1), "punto_negro": _r(bp, 5)}
    if s > tope * 0.9:
        d["parada"] = f"tope del factor ({int(tope)}) sin llegar al fallo"
    return c, d


def _hiperbolico(siril, info, crudo, cielo, lim, proteccion=1.5, color=1.0, rodilla=None):
    """Hiperbólico en luminancia que conserva el color (hiperbolico.py), con el cielo en el objetivo y luego el punto negro
    como los demás. rodilla: luces comprimidas antes de recortar (cometas, núcleos de galaxia)."""
    q, d = _hip.estirar(np.clip(_de_siril(crudo), 0, 1), cielo=cielo, proteccion=proteccion, color=color, rodilla=rodilla)
    _restaurar(siril, _a_siril(q, crudo.dtype).reshape(crudo.shape))
    c = _medir(siril, info)
    bp, c = _punto_negro(siril, info, c, cielo, lim.get("por_canal"))
    d["punto_negro_final"] = _r(bp, 5)
    return c, d


def _autoghs(siril, info, crudo, cielo, lim):
    """autoghs de Siril 1.4 (GHS enlazado con el punto de simetría a k sigmas de la mediana): se busca la intensidad D
    que deja el cielo en el objetivo (27 nov 2026, Rafael: un candidato más). Prueba real 27-nov (IC 405): con -2,8 el
    punto de simetría caía bajo 0 tras restar el negro lineal (SP=-0,000013) y no estiraba; D no pasa de 10 en Siril.
    Por eso k=0 (simetría en la mediana del cielo) y, si D=10 no llega, otra pasada desde lo ya estirado (máx. 4)."""
    pasos, c = [], None
    _restaurar(siril, crudo)
    for _ in range(4):
        base = np.array(siril.get_image_pixeldata(), dtype=np.float32, copy=True)
        siril.cmd("autoghs", "-linked", "0", "10", "-b=0")
        c = _medir(siril, info)
        if c["cielo"] < cielo:                  # ni con D=10 llega: se queda esta pasada y se sigue
            pasos.append(10.0)
            continue
        lo, hi, D = 0.05, 10.0, 10.0
        for _ in range(8):
            D = (lo * hi) ** 0.5
            _restaurar(siril, base)
            siril.cmd("autoghs", "-linked", "0", f"{D:.3f}", "-b=0")
            c = _medir(siril, info)
            if c["cielo"] < cielo:
                lo = D
            else:
                hi = D
        _restaurar(siril, base)
        siril.cmd("autoghs", "-linked", "0", f"{hi:.3f}", "-b=0")
        c = _medir(siril, info)
        pasos.append(hi)
        break
    bp, c = _punto_negro(siril, info, c, cielo, lim.get("por_canal"))
    cmd = "; ".join(f"autoghs -linked 0 {D:.3f} -b=0" for D in pasos)
    return c, {"comando": cmd, "pasadas": len(pasos), "D": [_r(D, 3) for D in pasos], "punto_negro": _r(bp, 5)}


def _autostretch(siril, info, crudo, cielo, lim):
    siril.cmd("autostretch", "-linked", "-2.8", f"{min(0.5, cielo * 2):.3f}")
    c = _medir(siril, info)
    bp, c = _punto_negro(siril, info, c, cielo, lim.get("por_canal"))
    return c, {"punto_negro": _r(bp, 5)}


def _negro_lineal(p, margen=3.0):
    """Punto negro por canal EN LINEAL, antes de estirar: resta a cada canal su cielo menos 'margen' ruidos (sin bajar del
    percentil 0,02 de los píxeles con datos, para no mandar a 0 las nebulosas oscuras). GHS en modo luminancia (-even) y
    arcsinh conservan las proporciones entre canales; si el pedestal del cielo sigue dentro, domina esas proporciones y todo
    sale gris y lavado (11 nov 2026, IC 1396 con DSLR: el fondo de Vía Láctea sin resolver lo cubría todo). Devuelve la
    imagen y los puntos negros."""
    c = _cielo(p)
    ys, xs, S = c["_celdas"]
    out, bps = np.empty_like(p), []
    # El pedestal que queda es el MISMO en los tres canales (margen × σ de la luminancia): con la σ de cada canal
    # (distinta en una DSLR) quedaban pedestales distintos y el cielo salía teñido (NGC1396, 11 nov 2026: 33–51 %).
    Lp = p.mean(axis=0)
    vL = np.concatenate([Lp[y * S:(y + 1) * S:2, x * S:(x + 1) * S:2].ravel() for y, x in zip(ys, xs)])
    dL = vL[1:] - vL[:-1]
    sigma = 1.4826 * float(np.median(np.abs(dL - np.median(dL)))) / np.sqrt(2)
    cielos, qs = [], []
    for k in range(p.shape[0]):
        v = np.concatenate([p[k, y * S:(y + 1) * S:2, x * S:(x + 1) * S:2].ravel() for y, x in zip(ys, xs)])
        cielos.append(float(np.median(v)))
        datos = p[k, ::3, ::3]
        qs.append(float(np.percentile(datos[datos > 1e-6], 0.02)) if (datos > 1e-6).any() else 0.0)
    # Un solo pedestal para los tres: el mayor de (margen·σ) y lo que pide el percentil 0,02 de cada canal (no mandar a 0
    # las nebulosas oscuras). Con un tope distinto por canal también quedaban pedestales distintos.
    ped = max([margen * sigma] + [ck - qk for ck, qk in zip(cielos, qs)])
    for k in range(p.shape[0]):
        bp = max(0.0, cielos[k] - ped)
        bps.append(bp)
        out[k] = np.clip((p[k] - bp) / max(1.0 - bp, 1e-6), 0, 1)
    return out.astype(np.float32), bps


def _celdas_debiles(p, S=64, lo=60, hi=85):
    """Celdas de la señal débil del objeto (brazos, disco exterior): las de rango entre los percentiles 'lo' y 'hi' de
    las medianas de celda de la imagen de partida (fuera el cielo y el núcleo). Fijas para comparar candidatos."""
    m = _celdas(_lum(p), S)
    v = m > 1e-6
    a, b = np.percentile(m[v], lo), np.percentile(m[v], hi)
    return (v & (m >= a) & (m <= b), S)


def _nivel_debil(q, celdas):
    sel, S = celdas
    m = _celdas(_lum(q), S)
    return float(np.median(m[sel])) if sel.any() else None


def _ghs_debil(siril, info, crudo, cielo, lim):
    """GHS por pasadas con el punto de simetría en el nivel de la señal débil (más contraste en los brazos)."""
    return _ghs_al_fallo(siril, info, crudo, cielo, lim)


def _ghs_canal(siril, info, crudo, cielo, lim):
    """GHS al fallo con la misma curva en R, G y B (ght -independent), como el estirado enlazado de PixInsight (STF, MAS)
    o el estadístico de SASpro. IC 405 (20 nov 2026): con GHS en luminancia (-even) el R/G del objeto pasó del lineal al
    estirado sin cambiar (4,05 → 4,09) y la saturación lo llevó a 7: núcleo rojo. En PixInsight el MAS lo bajó de 2,84 a
    1,89 y en SASpro de 3,80 a 2,37: una curva por canal comprime las diferencias de color en las luces medias."""
    return _ghs_al_fallo(siril, info, crudo, cielo, dict(lim, modo="-independent"))


def _rg_sobre_cielo(q, m, bg):
    """R/G del objeto sobre el cielo: mediana de cada canal en la máscara del objeto menos la del cielo."""
    if q.shape[0] != 3 or not m.any() or not bg.any():
        return None
    R, G = (float(np.median(q[k][m])) - float(np.median(q[k][bg])) for k in (0, 1))
    return _r(R / G, 2) if G > 1e-6 else None


def _ghs_parcial(fraccion):
    """GHS por pasadas que para antes: al 'fraccion' del límite de ruido (suave 0,6, medio 0,8; fuerte = al fallo)."""
    def f(siril, info, crudo, cielo, lim):
        return _ghs_al_fallo(siril, info, crudo, cielo, dict(lim, ruido=lim["ruido"] * fraccion))
    return f


def _luces_neutras(q, desde=0.55, hasta=0.97, fuerza=0.75):
    """Altas luces hacia neutro: los estirados en luminancia (GHS -even, arcsinh) conservan las proporciones de color hasta
    el blanco, así que un núcleo apenas cálido en lineal (M31: R/G 1,10) sale salmón (R 0,99 · G 0,86 · B 0,80) y el rojo
    se recorta. Un estirado por canal comprime esa diferencia en las luces; aquí se hace lo mismo sólo por encima de
    'desde': el color se acerca a la luminancia con un peso suave (0 en 'desde', 'fuerza' en 'hasta'). El cielo y la
    señal débil no cambian. Además ningún canal pasa de 1 (se escala el píxel entero: el tono no se tuerce)."""
    if q.shape[0] != 3:
        return q
    L = q.mean(axis=0)
    t = np.clip((L - desde) / max(hasta - desde, 1e-6), 0, 1)
    w = (t * t * (3 - 2 * t)) * fuerza
    out = L + (q - L) * (1 - w)
    m = out.max(axis=0)
    out = np.where(m > 1, out / np.maximum(m, 1e-6), out)
    return np.clip(out, 0, 1).astype(np.float32)


def _sat_nucleo(q):
    """Saturación (max − min) / max y R/G del 0,1 % más brillante (el núcleo, en una starless)."""
    if q.shape[0] != 3:
        return None
    L = _caja(q.mean(axis=0), 3)
    m = L >= np.percentile(L[::3, ::3], 99.9)
    rgb = [float(np.median(q[k][m])) for k in range(3)]
    return {"rgb": [_r(x, 3) for x in rgb], "saturacion": _r((max(rgb) - min(rgb)) / max(max(rgb), 1e-6), 3),
            "r_sobre_g": _r(rgb[0] / max(rgb[1], 1e-6), 3)}


def _suave(x, r):
    """Desenfoque casi gaussiano (tres cajas de radio r/2): la base sin los bordes cuadrados de una caja, que dejaban
    un anillo oscuro alrededor del núcleo al separar base y detalle (M31, 11 nov 2026)."""
    k = max(1, int(round(r / 2)))
    return _caja(_caja(_caja(x, k), k), k)


def _escalas(siril, info, crudo, cielo, lim, radio=None, gamma=0.7, tope_ganancia=2.0):
    """Estirado adaptativo por escalas (propio): la luminancia se parte en base (media en ventana grande) y detalle
    (lo que queda). La base se estira con una curva arcsinh de factor s; el detalle se multiplica por una ganancia que
    en el cielo es la pendiente de la curva (mismo ruido que un estirado global) y en lo brillante cae más despacio que
    ella (pendiente^gamma): el rango grande se comprime (núcleo sin quemar) y la estructura del disco y del núcleo se
    conserva. Color: los canales se escalan por L'/L, sin pasar de 1, y luces hacia neutro. El factor s es el más alto
    que no falla (búsqueda como arcsinh) y el cielo se lleva al objetivo con el mismo punto negro por canal."""
    x = _de_siril(crudo).astype(np.float32)
    L = x.mean(axis=0) if x.shape[0] > 1 else x[0]
    c0 = _cielo(x)
    sky = float(c0["cielo"])
    r = int(radio or max(12, round(max(L.shape) / 100)))
    B = _suave(L, r)
    D = L - B
    Bp = np.maximum(B - sky * 0.5, 0)            # la curva arranca algo por debajo del cielo (el punto negro lo ajusta)
    v0 = sky * 0.5

    def hacer(s):
        a = float(np.arcsinh(s))
        T = np.arcsinh(s * Bp) / a
        dT = s / (a * np.sqrt(1 + (s * Bp) ** 2))
        g0 = s / (a * np.sqrt(1 + (s * v0) ** 2))
        # ganancia del detalle: la pendiente de la curva, multiplicada en lo brillante por (g0/pendiente)^(1−gamma) con
        # tope: sin tope, el detalle del núcleo se disparaba y quedaba un punto blanco con un anillo oscuro
        g = dT * np.minimum((g0 / np.maximum(dT, 1e-12)) ** (1 - gamma), tope_ganancia)
        Lo = np.maximum(T + g * D, 0)
        f = Lo / np.maximum(L, 1e-7)
        out = x * f[None] if x.shape[0] > 1 else (Lo[None])
        m = out.max(axis=0)
        out = np.where(m > 1, out / np.maximum(m, 1e-6), out)
        return _luces_neutras(np.clip(out, 0, 1).astype(np.float32))

    def poner(s):
        _restaurar(siril, _a_siril(hacer(s), crudo.dtype).reshape(crudo.shape))
        c = _medir(siril, info)
        return _punto_negro(siril, info, c, cielo, lim.get("por_canal"))

    lo, hi, mejor = np.log(2.0), np.log(100000.0), None
    for _ in range(11):
        mid = (lo + hi) / 2
        s = float(np.exp(mid))
        _, c = poner(s)
        if _fallos(c, lim) or c["p999"] > 0.92:
            hi = mid
        else:
            mejor, lo = s, mid
    if not mejor:
        raise RuntimeError("ningún factor del estirado por escalas cumple los límites")
    bp, c = poner(mejor)
    return c, {"factor": _r(mejor, 1), "radio_base_px": r, "gamma_detalle": gamma, "tope_ganancia": tope_ganancia,
               "punto_negro": _r(bp, 5)}


def _con_luces_neutras(fn):
    """Envuelve un estirado en luminancia: al final, altas luces hacia neutro (sin núcleo salmón ni rojo recortado)."""
    def f(siril, info, crudo, cielo, lim):
        c, d = fn(siril, info, crudo, cielo, lim)
        if info["canales"] != 3:
            return c, d
        q = _de_siril(_crudo(siril))
        antes = _sat_nucleo(q)
        q2 = _luces_neutras(q)
        res = _crudo(siril)
        _restaurar(siril, _a_siril(q2, res.dtype).reshape(res.shape))
        d = dict(d, luces_neutras={"nucleo_antes": antes, "nucleo_despues": _sat_nucleo(q2)})
        return _medir(siril, info), d
    return f


def _dominante_aditiva(p, celdas_px=None, S=64):
    """Dominante del cielo que distingue un tinte (aditivo: igual en todas las celdas oscuras) del color propio de una
    nebulosa o de la Vía Láctea (crece con la señal). En el 30 % de celdas más oscuras se ajusta cada canal contra la
    luminancia: canal = a + b·L. El tinte es la diferencia de los términos a (en L = cielo); el color propio, la de las
    pendientes b. Además se mira la textura: las celdas planas (poca diferencia entre sub-bloques) son cielo de verdad.
    Devuelve (tinte %, color propio %, n de celdas)."""
    if p.shape[0] != 3:
        return 0.0, 0.0, 0
    L = _lum(p)
    m = _celdas(L, S)
    v = m > 1e-6
    if v.sum() < 20:
        return 0.0, 0.0, 0
    lim = np.percentile(m[v], 30)
    sel = v & (m <= lim)
    ys, xs = np.nonzero(sel)
    # textura: σ de las medianas de 4×4 sub-bloques dentro de la celda (estructura de 16 px)
    tex = []
    for y, x in zip(ys, xs):
        blk = L[y * S:(y + 1) * S, x * S:(x + 1) * S]
        tex.append(float(np.std(_binar(blk, S // 4))))
    tex = np.array(tex)
    planas = tex <= np.percentile(tex, 50)
    ys, xs = ys[planas], xs[planas]
    if len(ys) < 10:
        return 0.0, 0.0, int(len(ys))
    canales = np.array([[float(np.median(p[k, y * S:(y + 1) * S:2, x * S:(x + 1) * S:2])) for y, x in zip(ys, xs)] for k in range(3)])
    Lc = canales.mean(axis=0)
    l0 = float(np.median(Lc))
    a, b = [], []
    for k in range(3):
        A = np.stack([np.ones_like(Lc), Lc - l0], 1)
        coef, *_ = np.linalg.lstsq(A, canales[k], rcond=None)
        a.append(coef[0]); b.append(coef[1])
    tinte = 100.0 * (max(a) - min(a)) / max(float(np.mean(a)), 1e-9)
    propio = 100.0 * (max(b) - min(b)) / max(float(np.mean(np.abs(b))), 1e-9)
    return _r(tinte, 2), _r(propio, 1), int(len(ys))


DOMINANTE_ZONAS_MAX = 12.0   # % entre canales en el cielo por zonas, galaxias (M31 SAS v1 aprobada: 7,9)


def estirarCandidatos(siril, tipo=None, cielo=None, ruido_max=None,
                      metodos=("ghs_suave", "ghs_medio", "ghs", "ghs_debil", "ghs_canal", "asinh", "escalas", "autostretch",
                               "autoghs", "hiperbolico", "hiperbolico_rodilla"),
                      negro_por_canal=True, negro_lineal=True, neutralizar=True, luces_neutras=True, senal_max=0.25,
                      forzar=False):
    """Paso 1 no lineal: compara GHS al fallo, arcsinh, estirado por escalas y autostretch con el cielo en el mismo
    objetivo. No cambia la imagen.
    negro_lineal: punto negro por canal en lineal antes de estirar (el pedestal del cielo fuera), ver _negro_lineal.
    luces_neutras: en los estirados en luminancia, altas luces hacia neutro (sin núcleo salmón), ver _luces_neutras."""
    info = H._info(siril)
    crudo_original = _crudo(siril)
    p = _pantalla(crudo_original, info)
    if not _lineal(p):
        raise RuntimeError("La imagen ya parece estirada (mediana > 0,05): el estirado parte de la starless lineal.")
    if not forzar:
        _exigir_ruido_lineal("reducirRuidoCandidatos")
    galaxia = str(tipo or "").lower().startswith("galax")
    crudo = crudo_original
    bps_lineal = None
    neutro = None
    if neutralizar and info["canales"] == 3:
        # Cielo de la starless igualado en LINEAL antes de estirar: a cada canal se le suma lo que le falta para llegar al
        # más alto, medido en las mismas celdas de cielo que mide luego el estirado (aditivo: el objeto no cambia). 11 nov
        # 2026: neutralizado sobre la imagen con estrellas antes de separarlas, la starless seguía teñida al estirar.
        c_n = _cielo(p)
        rgb_n = _cielo_por_canal(p, c_n["_celdas"])
        dom_n = 100.0 * (max(rgb_n) - min(rgb_n)) / max(float(np.mean(rgb_n)), 1e-9)
        if dom_n > 0.5:
            d = np.array([max(rgb_n) - x for x in rgb_n], dtype=np.float32)
            base = _de_siril(crudo)
            crudo = _a_siril(np.clip(base + d[:, None, None], 0, 1), crudo.dtype).reshape(crudo.shape)
            neutro = {"dominante_lineal_antes_pct": _r(dom_n, 2), "sumado_por_canal": [_r(float(x), 7) for x in d],
                      "nota": "cielo de la starless igualado en lineal antes de estirar (aditivo; el objeto no cambia)"}
    if negro_lineal:
        # Se deja un cielo de 2/límite_de_ruido sigmas (galaxia 0,12 → 17 σ; nebulosa 0,15 → 13 σ): con 3 σ el ruido
        # relativo del cielo empieza en 0,33 y ningún estirado baja al límite (M31, 11 nov 2026), y con 1/límite el GHS
        # se paraba por ruido antes de llegar al cielo objetivo (IC 1396). Aun así se quita casi todo el pedestal.
        r_lim = float(ruido_max or TIPOS.get(str(tipo or "nebulosa"), TIPOS["nebulosa"])[1])
        sin_pedestal, bps_lineal = _negro_lineal(_de_siril(crudo), margen=max(3.0, 2.0 / max(r_lim, 1e-3)))
        crudo = _a_siril(sin_pedestal, crudo_original.dtype).reshape(crudo_original.shape)
    c_def, r_def = TIPOS.get(str(tipo or "nebulosa"), TIPOS["nebulosa"])
    cielo = float(cielo or c_def)
    lim = {"ruido": float(ruido_max or r_def), "cero": 0.05, "alto": 0.05, "por_canal": bool(negro_por_canal)}
    huella = _huella(crudo_original)          # aplicarCandidato comprueba contra la imagen cargada (la original)
    debiles = _celdas_debiles(p)
    # Máscara fija del objeto (3 % más brillante de la starless de partida, suavizada) y del cielo, para el R/G del objeto.
    if info["canales"] == 3:
        Lm = _caja(_lum(p), 2)
        m_obj, m_cielo = Lm >= np.percentile(Lm[::3, ::3], 97), Lm <= np.percentile(Lm[::3, ::3], 20)
    else:
        m_obj = m_cielo = None
    grupo = "estirado"
    _limpiar_grupo(grupo)
    ln = _con_luces_neutras if luces_neutras else (lambda f: f)
    funcs = {"ghs_suave": ("GHS suave (60 % del ruido límite)", ln(_ghs_parcial(0.6))),
             "ghs_medio": ("GHS medio (80 % del ruido límite)", ln(_ghs_parcial(0.8))),
             "ghs": ("GHS al fallo", ln(_ghs_al_fallo)),
             "ghs_debil": ("GHS al fallo, simetría en la señal débil", ln(_ghs_debil)),
             "ghs_canal": ("GHS al fallo por canal (misma curva en R, G y B, como PixInsight), simetría en la señal débil", _ghs_canal),
             "asinh": ("arcsinh al fallo", ln(_asinh_al_fallo)),
             "escalas": ("por escalas (base comprimida, detalle conservado)", _escalas),
             "autostretch": ("autostretch enlazado", _autostretch),
             "autoghs": ("autoghs de Siril (GHS automático, enlazado)", _autoghs),
             "hiperbolico": ("hiperbólico en luminancia, color conservado", _hiperbolico),
             "hiperbolico_rodilla": ("hiperbólico con rodilla de luces desde 0,8 (sin recortar núcleos)",
                                     lambda s, i, c, cl, li: _hiperbolico(s, i, c, cl, li, rodilla=0.8))}
    r = {"cielo_objetivo": cielo, "limites": {k: v for k, v in lim.items() if k != "por_canal"},
         "punto_negro": "por canal" if negro_por_canal else "común", "candidatos": [], "errores": []}
    if bps_lineal is not None:
        r["negro_lineal"] = [_r(x, 6) for x in bps_lineal]
    if neutro:
        r["cielo_neutralizado"] = neutro
    n = 0
    try:
        for m in metodos:
            if m not in funcs:
                r["errores"].append(f"{m}: método desconocido ({', '.join(funcs)})")
                continue
            n += 1
            nombre, fn = funcs[m]
            t0 = time.perf_counter()
            try:
                _restaurar(siril, crudo)
                c, detalle = fn(siril, info, crudo, cielo, dict(lim, celdas_debil=debiles) if m in ("ghs_debil", "ghs_canal") else lim)
                res = _crudo(siril)
                sep = (c["p90"] - c["cielo"]) / max(c["ruido_rel"] * c["cielo"], 1e-6)
                pp = H._pixeles(siril, info)
                nd = _nivel_debil(pp, debiles)
                senal_debil = (nd - c["cielo"]) if nd is not None else None
                dom_canal = _cielo_por_canal(pp, c["_celdas"]) if info["canales"] == 3 else []
                dom = 100.0 * (max(dom_canal) - min(dom_canal)) / np.mean(dom_canal) if dom_canal else 0.0
                # La dominante de las celdas más oscuras mezcla tinte y color propio (polvo, Vía Láctea, nebulosa): se
                # separan (tinte = parte aditiva en celdas planas) y sólo el tinte hace fallar.
                tinte, propio, n_planas = _dominante_aditiva(pp) if info["canales"] == 3 else (0.0, 0.0, 0)
                fal = _fallos(c, lim)
                # Topes de luces (M31, 10 nov 2026: p99 0,80 y p999 0,93 dieron disco lavado y núcleo quemado) y estirado
                # insuficiente (arcsinh con p99 0,09: apenas se ve el objeto).
                if c["p99"] > 0.80:
                    fal.append(f"luces demasiado altas: p99 {c['p99']} > 0,80 (disco lavado)")
                if c["p999"] > 0.92:
                    fal.append(f"núcleo o zonas brillantes quemadas: p999 {c['p999']} > 0,92")
                if c["p99"] < c["cielo"] + 0.10:
                    fal.append(f"apenas estira: p99 {c['p99']} a menos de 0,10 del cielo")
                if abs(c["cielo"] - cielo) > 0.02:
                    fal.append(f"cielo {c['cielo']} fuera del objetivo {cielo}")
                med_sen = _mediana_senal(_lum(pp), c["cielo"], c["ruido_rel"] * c["cielo"])
                if med_sen is not None and med_sen > senal_max:
                    fal.append(f"señal demasiado arriba: mediana de la señal {med_sen} > {senal_max}")
                if dom >= 5 and tinte >= 5:
                    fal.append(f"tinte del cielo {tinte} % (dominante de las celdas oscuras {_r(dom, 1)} %) aun con el cielo "
                               "neutralizado en lineal: se combinó banda estrecha antes del color o el color no está calibrado "
                               "(rehacer: color de la RGB sola y combinar después). quitarVerde sólo corrige verde")
                cid = _guardar_candidato(grupo, n, res, {"nombre": nombre, "comando": nombre, "huella_base": huella})
                r["candidatos"].append({"id": cid, "metodo": nombre, "medidas": _sin_privado(c), "separacion": _r(sep, 2),
                                        "senal_debil": _r(senal_debil, 4), "mediana_senal": med_sen,
                                        "dominante_cielo_pct": _r(dom, 1), "tinte_cielo_pct": tinte,
                                        "color_propio_fondo_pct": propio,
                                        "dominante_zonas": (_dominante_zonas(pp[:, ::2, ::2])
                                                            if galaxia and info["canales"] == 3 else None),
                                        "nucleo": _sat_nucleo(pp) if info["canales"] == 3 else None,
                                        "objeto_rg": _rg_sobre_cielo(pp, m_obj, m_cielo) if m_obj is not None else None,
                                        "no_cumple": fal, "detalle": detalle,
                                        "segundos": _r(time.perf_counter() - t0, 1)})
            except Exception as e:
                r["errores"].append(f"{nombre}: {e}")
    finally:
        _restaurar(siril, crudo_original)
    ok = [x for x in r["candidatos"] if not x["no_cumple"]]
    pool = ok or (sorted(r["candidatos"], key=lambda x: len(x["no_cumple"]))[:1] if r["candidatos"] else [])
    alta = lambda x: any(f.startswith("señal demasiado arriba") for f in x["no_cumple"])
    otros = lambda x: len([f for f in x["no_cumple"] if not f.startswith("señal demasiado arriba")])
    if not ok and r["candidatos"] and all(alta(x) for x in r["candidatos"]):
        # Todos dejan la señal por encima del techo: el que la deja más baja (entre los de menos fallos de otro tipo).
        menos = min(otros(x) for x in r["candidatos"])
        pool = [min((x for x in r["candidatos"] if otros(x) == menos), key=lambda x: x.get("mediana_senal") or 9)]
        r["aviso"] = (f"Todos los métodos dejan la señal por encima de {senal_max}: se recomienda el que la deja más baja "
                      f"({pool[0]['metodo']}, {pool[0].get('mediana_senal')}). Contraste, saturación y nitidez suaves.")
    mejor = None
    if pool:
        smax = max(x["separacion"] or 0 for x in pool)
        # Separaciones a menos de un 3 % se tratan como empate: gana el que más levanta la señal débil (en M31, 10 nov
        # 2026, «suave» ganó por 0,2 de separación y dejó los brazos apagados). En galaxias decide siempre la señal débil.
        cerca = pool if str(tipo or "") == "galaxia" else [x for x in pool if (x["separacion"] or 0) >= 0.97 * smax]
        mejor = max(cerca, key=lambda x: (x.get("senal_debil") if x.get("senal_debil") is not None else -1, x["separacion"] or 0))
    extra_color = ""
    if mejor and str(tipo or "nebulosa") == "nebulosa":
        # En nebulosas, el color del objeto como en PixInsight: si el recomendado (en luminancia) deja el R/G del objeto
        # un 30 % por encima del GHS por canal, y éste separa casi igual (≥ 85 %) o levanta igual la señal débil, gana el
        # GHS por canal (IC 405, 20 nov 2026: el núcleo salió rojo en Siril con R/G 4 tras estirar frente a 1,9 en
        # PixInsight; con la starless de aquella pasada el GHS por canal deja 2,55 y separa 10,2 frente a 11,6).
        canal = next((x for x in pool if x["metodo"].startswith("GHS al fallo por canal")), None)
        if canal and canal is not mejor and canal.get("objeto_rg") and mejor.get("objeto_rg")                 and mejor["objeto_rg"] > 1.3 * canal["objeto_rg"]                 and ((canal["separacion"] or 0) >= 0.85 * (mejor["separacion"] or 0)
                     or (canal.get("senal_debil") or 0) >= (mejor.get("senal_debil") or 0)):
            extra_color = (f" Elegido por el color: {mejor['metodo']} dejaba el R/G del objeto en {mejor['objeto_rg']} y éste "
                           f"en {canal['objeto_rg']} (el estirado en luminancia conserva las proporciones lineales y la "
                           "nebulosa sale roja; PixInsight y SASpro estiran cada canal con la misma curva).")
            mejor = canal
    if mejor and (mejor.get("dominante_zonas") or {}).get("max_pct", 0) > DOMINANTE_ZONAS_MAX:
        # M31 (17 dic 2026, SASpro): cielo lineal neutro en las celdas más oscuras pero con restos de color de 1e-5 por
        # zonas; el estirado al fallo los multiplica (Sonnet violeta 22 %, Opus naranja 67 %). Ningún estirado lo arregla.
        z = mejor["dominante_zonas"]
        r["aviso_color_cielo"] = (
            f"Estirado, el cielo sale teñido por zonas: {z['max_pct']} % entre canales ({z['zona']}, {z['canal_alto']} "
            f"alto); en una galaxia el cielo debe quedar neutro (< {DOMINANTE_ZONAS_MAX:g} %). Viene de la lineal: no "
            "estires todavía; vuelve a gradienteCandidatos y aplica el de crominancia (o neutraliza el cielo por zonas), "
            "y repite estirarCandidatos.")
    if mejor:
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: señal débil del objeto {mejor.get('senal_debil')} sobre el cielo, separa "
                       f"{mejor['separacion']} ruidos, cielo en {mejor['medidas']['cielo']}"
                       + ("" if ok else " (NINGUNO cumple: revisar no_cumple)") + "." + extra_color)
    r["leyenda"] = ("separacion = (p90 − cielo) / ruido del cielo: más es mejor. senal_debil = nivel de la zona débil del "
                    "objeto (celdas entre los percentiles 60 y 85 de la imagen de partida: brazos, disco exterior) sobre el cielo: "
                    "más = más se ve. En galaxias, y en empates de separación, decide la señal débil, siempre dentro de los límites. "
                    "tinte_cielo_pct: parte aditiva de la dominante en las celdas oscuras y planas (un tinte: falla a partir del 5 %); "
                    "color_propio_fondo_pct: la que crece con la señal (polvo, Vía Láctea, nebulosa: no es un fallo). "
                    "nucleo: color del 0,1 % más brillante (saturación y R/G; con luces neutras el núcleo no sale salmón). "
                    "objeto_rg: R/G del 3 % más brillante sobre el cielo; en nebulosas, si el recomendado lo deja un 30 % por "
                    "encima del GHS por canal, se recomienda éste (color como PixInsight). "
                    "La imagen NO ha cambiado: aplicarCandidato(id). "
                    "Mira el recomendado con previa antes de seguir.")
    _asegurar_restaurado(siril, crudo_original, huella, r)
    _galeria(r, info, p, None)
    return r


# --- NL3: quitar verde ---------------------------------------------------------------------------------------

def quitarPatron2px(siril):
    """L7/L14: quita de cada canal de la imagen cargada el patrón fijo de periodo 2 px (resto de la matriz Bayer de un
    master OSC), con deshacer. Para capas ya separadas o ya sin ruido (tras un denoise fuerte la malla pasa del 1 % al
    15 % de la escala fina; IC 1396, 15 nov 2026). desmezclarDualBand ya lo hace. Igual que en SetiAstroPilot."""
    info = H._info(siril)
    crudo = _crudo(siril)
    p = _de_siril(crudo)
    q = np.empty_like(p)
    pct = []
    for i in range(p.shape[0]):
        pt = _patron_2px(p[i])
        hp = p[i] - _caja(p[i], 1)
        pct.append(_r(100.0 * float(np.std(pt[::3, ::3])) / max(float(np.std(hp[::3, ::3])), 1e-12), 2))
        q[i] = np.clip(p[i] - pt, 0, 1)
    _poner(siril, _a_siril(q, crudo.dtype).reshape(crudo.shape), "SirilAstroPilot: quitar patrón de 2 px")
    return {"patron_pct_escala_fina": pct, "imagen": info.get("fichero"),
            "nota": "Con deshacer. Por encima del ~5 % la malla se ve a 1:1; por debajo del 1 % no se nota."}


def quitarVerde(siril, umbral=3.0, forzar=False, tipo=0):
    """Paso 3 no lineal: SCNR (rmgreen) solo si el verde del cielo supera en > umbral % a rojo y azul."""
    info = H._info(siril)
    if info["canales"] != 3:
        raise RuntimeError("quitarVerde necesita una imagen en color.")
    p = H._pixeles(siril, info)
    c = _cielo(p)
    rgb = _cielo_por_canal(p, c["_celdas"])
    exceso = 100.0 * (rgb[1] - max(rgb[0], rgb[2])) / max(max(rgb[0], rgb[2]), 1e-6)
    r = {"cielo_rgb_antes": [_r(x, 5) for x in rgb], "exceso_verde_pct": _r(exceso, 1)}
    if exceso <= umbral and not forzar:
        r.update(aplicado=False, motivo=f"El verde no supera en más de {umbral} % a rojo y azul: no hace falta.")
        return r
    t = int(tipo)
    if t not in (0, 1, 2, 3):
        raise ValueError("tipo: 0 neutro promedio, 1 neutro máximo, 2 máscara máxima, 3 máscara aditiva.")
    siril.cmd("rmgreen", str(t))
    p2 = H._pixeles(siril, info)
    rgb2 = _cielo_por_canal(p2, c["_celdas"])
    r.update(aplicado=True, comando=f"rmgreen {t}", cielo_rgb_despues=[_r(x, 5) for x in rgb2])
    return r


# --- Utilidades de la fase 3: zonas, detalle, tipos -----------------------------------------------------------

def _caja(x, r):
    """Media en ventana (2r+1)² con sumas acumuladas (bordes por repetición)."""
    k = 2 * r + 1
    c = np.cumsum(np.pad(x.astype(np.float64), ((r + 1, r), (0, 0)), mode="edge"), axis=0)
    y = c[k:] - c[:-k]
    c = np.cumsum(np.pad(y, ((0, 0), (r + 1, r)), mode="edge"), axis=1)
    return ((c[:, k:] - c[:, :-k]) / (k * k)).astype(np.float32)


def _celdas_a_px(m, S, forma):
    """Máscara de celdas S×S -> máscara de píxeles (lo que no llena una celda entera queda fuera)."""
    out = np.zeros(forma, dtype=bool)
    out[:m.shape[0] * S, :m.shape[1] * S] = np.repeat(np.repeat(m, S, 0), S, 1)
    return out


def _zonas(p, S=64):
    """Celdas de cielo (las más oscuras, como en _cielo) y de objeto (cuartil alto y > cielo + 5 ruidos)."""
    c = _cielo(p, S)
    L = _lum(p)
    m = _celdas(L, S)
    ys, xs, _ = c["_celdas"]
    cielo_c = np.zeros(m.shape, dtype=bool)
    cielo_c[ys, xs] = True
    ruido = _ruido_en(L, c["_celdas"])
    validas = m > 1e-6
    # Las medianas de celda promedian ~1000 píxeles: superar el cielo en 1 σ de píxel ya es señal clara.
    obj_c = validas & (m >= np.percentile(m[validas], 75)) & (m > c["cielo"] + ruido) & ~cielo_c
    # Fuera las estrellas (y un margen): si la imagen aún las tiene, dominan la energía fina y el color,
    # y el denoise las respeta, así que taparían la pérdida de detalle de la nebulosa.
    # Núcleos: picos compactos por encima de 5σ y del percentil 99,5 del paso alto (los filamentos finos de la
    # nebulosa también superan 5σ y no deben salir: son justo el detalle a medir); margen de 2 px.
    hp = L - _caja(L, 5)
    est = hp > max(5 * max(ruido, 1e-6), float(np.percentile(hp.ravel()[::7], 99.5)))
    est = _caja(est.astype(np.float32), 2) > 0
    return {"medidas": c, "ruido": ruido, "cielo_c": cielo_c, "obj_c": obj_c, "S": S, "est_px": est, "hp": hp,
            "estrellas_pct": _r(100.0 * float(est.mean()), 2),
            "cielo_px": _celdas_a_px(cielo_c, S, L.shape) & ~est, "obj_px": _celdas_a_px(obj_c, S, L.shape) & ~est}


def _ruido_en(L, celdas):
    """Ruido (σ) por diferencias entre vecinos en las celdas dadas: mismo criterio que _cielo."""
    ys, xs, S = celdas
    dif = []
    for y, x in zip(ys, xs):
        blk = L[y * S:(y + 1) * S, x * S:(x + 1) * S]
        dif.append(np.abs(blk[:, 1::2] - blk[:, 0:-1:2]).ravel())
    return float(np.median(np.concatenate(dif))) / (0.6745 * np.sqrt(2)) if dif else 0.0


def _ruido_grueso(L, celdas, b=4):
    """σ de bloques b×b dentro de las celdas de cielo (moteado de baja frecuencia que el denoise deja)."""
    ys, xs, S = celdas
    v = []
    for y, x in zip(ys, xs):
        blk = _binar(L[y * S:(y + 1) * S, x * S:(x + 1) * S], b)
        v.append((blk - np.median(blk)).ravel())
    if not v:
        return 0.0
    v = np.concatenate(v)
    return 1.4826 * float(np.median(np.abs(v)))


def _energia_detalle(L, z, banda=(1, 4)):
    """Energía de una banda de escalas (por defecto 1–4 px: caja 3 − caja 9) en el objeto menos la del cielo (ruido).
    La banda 2–8 px (caja 5 − caja 17) promedia el ruido 25 veces: sirve en starless estiradas donde la fina no se ve."""
    if not z["obj_px"].any():
        return None
    D = _caja(L, banda[0]) - _caja(L, banda[1])
    e_obj = float(np.mean(D[z["obj_px"]] ** 2))
    if not z["cielo_px"].any():
        return e_obj
    # Se descuenta el ruido con el del cielo. Tras estirar, el ruido del objeto suele ser menor que el del cielo
    # (la curva comprime las luces) y la pérdida sale algo por debajo de la real; por eso un valor negativo es «0».
    # (Escalar con σ objeto / σ cielo por vecinos no sirve: el detalle fino también entra en esa σ.)
    e_cielo = float(np.mean(D[z["cielo_px"]] ** 2))
    return max(e_obj - e_cielo, 0.0)


def _zona_brillante(L, z):
    """Píxeles de la parte brillante del objeto (celdas de objeto entre la mediana y el p97: disco, sin núcleo) sin
    estrellas. Ahí el detalle de 2–8 px domina sobre el ruido, así que su energía no necesita descontar el cielo."""
    m = _celdas(L, z["S"])
    oc = z["obj_c"]
    if not oc.any():
        return None
    v = m[oc]
    sel = oc & (m >= np.percentile(v, 50)) & (m <= np.percentile(v, 97))
    px = _celdas_a_px(sel, z["S"], L.shape) & ~z["est_px"]
    return px if px.sum() > 2000 else None


def _ruido_ondiculas(x, fuerza=1.0, sombras=1.0):
    """Reducción de ruido por ondículas (à trous B3), escrita desde cero (27 nov 2026): en cada escala, umbral suave de
    k_j·σ_j (σ_j por MAD de la escala, k_j baja con la escala: el ruido vive en las finas) y en las sombras el umbral se
    multiplica hasta por 1 + 'sombras' (máscara suave de la luminancia grande: 1 en el cielo, 0 en lo brillante). La
    escala residual no se toca. Vale en lineal y en estirado. x: (canales, alto, ancho) o (alto, ancho)."""
    import nucleo as _nucleo
    a = np.asarray(x, np.float32)
    plano = a.ndim == 2
    a = a[None] if plano else a
    L = a.mean(axis=0)
    _, base = _nucleo._atrous(L, 5)
    lo, hi = float(np.percentile(base[::4, ::4], 20)), float(np.percentile(base[::4, ::4], 90))
    t = np.clip((base - lo) / max(hi - lo, 1e-9), 0, 1)
    sombra = 1.0 + float(sombras) * (1.0 - t * t * (3 - 2 * t))
    ks = (1.0, 0.7, 0.5, 0.3, 0.2)
    out = []
    for c in a:
        capas, res = _nucleo._atrous(c, len(ks))
        acc = res.copy()
        for w, k in zip(capas, ks):
            sig = 1.4826 * float(np.median(np.abs(w[::3, ::3] - np.median(w[::3, ::3]))))
            u = float(fuerza) * k * sig * sombra
            acc += np.sign(w) * np.maximum(np.abs(w) - u, 0)
        out.append(acc)
    q = np.clip(np.stack(out), 0, 1).astype(np.float32)
    return q[0] if plano else q


def _fondo_membrana(p, S=None, iteraciones=400, kappa=2.0, zona=None):
    """Fondo de cielo sin muestras (27 nov 2026): mediana por celdas de S px; las celdas con objeto o estrellas (por encima
    de una superficie lisa del cielo + kappa σ, en varias vueltas) se rellenan resolviendo Laplace (Jacobi con las celdas
    de cielo fijas, empezando por la media del cielo); se suaviza, se lleva a píxel (bilineal) y se resta dejando el nivel
    medio del cielo. p: (canales, alto, ancho) en orden de pantalla. Devuelve la imagen corregida y un resumen."""
    a = np.asarray(p, np.float32)
    C, Hh, Ww = a.shape
    S = int(S or max(8, min(Hh, Ww) // 64))
    gh, gw = Hh // S, Ww // S
    L = a.mean(axis=0)[:gh * S, :gw * S].reshape(gh, S, gw, S)
    cel = np.median(L.transpose(0, 2, 1, 3).reshape(gh, gw, S * S), axis=2)
    # Primera superficie: las celdas suavizadas a gran escala (siguen un gradiente fuerte); luego vueltas de membrana
    # apoyada sólo en el cielo y recorte de lo que sobresale.
    cielo = np.ones_like(cel, bool)
    # zona excluida (cometa): sus celdas nunca son cielo
    libre = (~zona[:gh * S, :gw * S].reshape(gh, S, gw, S).any(axis=(1, 3))) if zona is not None else np.ones_like(cielo)
    cielo &= libre
    sup = _suave(cel.astype(np.float32), max(2, max(gh, gw) // 2)).astype(np.float64)
    for _ in range(6):
        d = cel - sup
        sg = 1.4826 * float(np.median(np.abs(d[cielo] - np.median(d[cielo]))))
        nuevo = d < kappa * max(sg, 1e-12)
        # el borde difuso del objeto también fuera: se amplía lo excluido una celda
        ex = ~nuevo
        g = np.pad(ex, 1)
        nuevo = ~(ex | g[:-2, 1:-1] | g[2:, 1:-1] | g[1:-1, :-2] | g[1:-1, 2:])
        nuevo &= libre
        if (nuevo == cielo).all():
            break
        cielo = nuevo
        sup = _membrana(cel, cielo, iteraciones)
    if cielo.mean() < 0.15:
        raise RuntimeError(f"Sólo un {100 * cielo.mean():.0f} % del campo es cielo: el objeto lo llena y la membrana no tiene "
                           "dónde apoyarse.")
    out = np.empty_like(a)
    yy = (np.arange(Hh) + 0.5) / S - 0.5
    xx = (np.arange(Ww) + 0.5) / S - 0.5
    y0 = np.clip(np.floor(yy).astype(int), 0, gh - 1); y1 = np.clip(y0 + 1, 0, gh - 1)
    x0 = np.clip(np.floor(xx).astype(int), 0, gw - 1); x1 = np.clip(x0 + 1, 0, gw - 1)
    fy = np.clip(yy - y0, 0, 1)[:, None].astype(np.float32)
    fx = np.clip(xx - x0, 0, 1)[None, :].astype(np.float32)
    niveles = []
    for k in range(C):
        ch = a[k, :gh * S, :gw * S].reshape(gh, S, gw, S).transpose(0, 2, 1, 3).reshape(gh, gw, S * S)
        ck = np.median(ch, axis=2)
        f = _membrana(ck, cielo, iteraciones)
        f = _suave(f.astype(np.float32), 2)
        fondo = ((1 - fy) * ((1 - fx) * f[y0][:, x0] + fx * f[y0][:, x1]) + fy * ((1 - fx) * f[y1][:, x0] + fx * f[y1][:, x1]))
        nivel = float(np.median(ck[cielo]))
        niveles.append(nivel)
        out[k] = a[k] - fondo + nivel
    return np.clip(out, 0, 1).astype(np.float32), {"celda_px": S, "cielo_pct": round(100.0 * float(cielo.mean()), 1),
                                                   "niveles": [round(v, 6) for v in niveles]}


def _membrana(v, fijo, iteraciones=400):
    """Relleno armónico: los valores de 'v' en 'fijo' quedan; el resto es la solución de Laplace (Jacobi, bordes por
    reflexión). Rejilla pequeña (celdas), así que unas cientos de vueltas bastan."""
    f = np.where(fijo, v, float(np.mean(v[fijo])) if fijo.any() else float(np.mean(v))).astype(np.float64)
    if fijo.all():
        return f
    for _ in range(int(iteraciones)):
        g = np.pad(f, 1, mode="edge")
        nuevo = 0.25 * (g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:])
        f = np.where(fijo, v, nuevo)
    return f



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

def _energia_brillante(L, px):
    D = _caja(L, 2) - _caja(L, 8)
    return float(np.mean(D[px] ** 2))


def _a_siril(x, dtype):
    """float 0–1 -> tipo de Siril (float32 o uint16)."""
    if dtype == np.float32:
        return np.ascontiguousarray(x, dtype=np.float32)
    return np.clip(np.round(x * 65535.0), 0, 65535).astype(np.uint16)


def _de_siril(a):
    """Array de Siril -> float32 0–1 sin cambiar el orden de filas."""
    a = a[np.newaxis] if a.ndim == 2 else a
    return a.astype(np.float32) / (65535.0 if a.dtype == np.uint16 else 1.0)


def _recortes(p):
    n = p.size
    return {"altos_pct": _r(100.0 * float((p >= 0.999).sum()) / n, 4), "ceros_pct": _r(100.0 * float((p <= 0.0).sum()) / n, 4)}


# --- L14 / NL6: reducción de ruido ---------------------------------------------------------------------------

SNR_CAPA_DEBIL = 15.0        # parte brillante del objeto / ruido del cielo, en lineal (Hα de IC 1396: 39; OIII 4, SII 2,7)


def reducirRuidoCandidatos(siril, mods=None, da3d=None, perdida_max=10.0, ia=None, graxpert=None,
                           perdida_limpia=2.0, tipo=None, syqon=None, cosmic=None, ondiculas=None):   # tipo: se admite (el modelo lo pasa) y no cambia nada
    """Paso 14 lineal / 6 no lineal: compara denoise de Siril a varias fuerzas (y DA3D), NoiseX, GraXpert y SyQon Prism
    (solo lineal) con 'nada'. No cambia la imagen."""
    info = H._info(siril)
    crudo = _crudo(siril)
    p = _pantalla(crudo, info)
    lineal = _lineal(p)
    z = _zonas(p)
    L0 = _lum(p)
    r0, g0 = z["ruido"], _ruido_grueso(L0, z["medidas"]["_celdas"])
    # Detalle: energía de 2–8 px en la parte brillante del objeto. La medida anterior (1–4 px menos el cielo) daba 0 %
    # de pérdida a todo NoiseX, también a 0,9 con el ruido al 10 % (M31, 10 nov 2026).
    zb = _zona_brillante(L0, z)
    banda = (2, 8)
    # Capas débiles (SII, Hβ de un dual band, IC 1396 14 nov 2026): en la zona brillante la energía de 2–8 px es casi toda
    # ruido, y cualquier denoise «perdía» un 10–30 % de «detalle»: no se aplicaba ninguno y la paleta salía granulosa.
    # Se descuenta la energía de la misma escala en el cielo (ruido puro); si lo que queda es poco, no hay detalle medible.
    zc = z.get("cielo_px")
    zc = zc & ~z["est_px"] if zc is not None and zc.sum() > 2000 else None

    def energia_senal(L):
        eb = _energia_brillante(L, zb)
        return eb - (_energia_brillante(L, zc) if zc is not None else 0.0)
    e0 = energia_senal(L0) if zb is not None else None
    if e0 is not None and zc is not None and e0 < 0.5 * _energia_brillante(L0, zc):
        e0 = None
        r_aviso_debil = ("Capa débil: en la zona brillante el detalle de 2–8 px no sobresale del ruido del cielo; la pérdida "
                         "de detalle no se puede medir y se recomienda por el ruido.")
    else:
        r_aviso_debil = None
    if mods is None:                                      # denoise de Siril: en no lineal, más suave
        mods = (0.5, 0.7, 1.0) if lineal else (0.3, 0.5)
    if ia is None:                                        # NoiseX por defecto si está el CLI de RC Astro
        # Lineal: 0,5, 0,3 ×2 y 0,5 ×2. No lineal, mucho más suave (Rafael, 10 nov 2026): 0,3, 0,5 y 0,3 ×2.
        # 0,75 (25 nov 2026): la fuerza de la receta de Rafael para capas débiles.
        # 25 nov 2026 (Rafael): las mismas fuerzas que en PixInsight y SASpro, 0,3/0,5/0,7 y dos pasadas de 0,5 o 0,7 (mejor
        # que una de 0,9 o más). Se queda 0,75 para la capa débil.
        ia = (("0.3", "0.5", "0.7", "0.75", "0.5x2", "0.7x2") if lineal else ("0.3", "0.5", "0.3x2")) if _rcastro_exe() else ()
    huella = _huella(crudo)
    grupo = "ruido"
    _limpiar_grupo(grupo)
    r = {"fase": "lineal" if lineal else "no lineal", "ruido_cielo_antes": _r(r0, 6),
         "zona_objeto_pct": _r(100.0 * float(z["obj_px"].mean()), 1), "estrellas_excluidas_pct": z["estrellas_pct"],
         "candidatos": [], "errores": [],
         "referencia": {"metodo": "nada", "ruido_rel": 1.0, "detalle_perdido_pct": 0.0}}
    if r_aviso_debil:
        r["aviso"] = r_aviso_debil
    elif e0 is None:
        r["aviso"] = "No encuentro zonas con señal clara: la pérdida de detalle no se puede medir."
    elif e0 <= 0:
        e0 = None
        r["aviso"] = ("En las zonas con señal no hay detalle (ni de 1–4 ni de 2–8 px) por encima del ruido del cielo: la pérdida "
                      "de detalle no se puede medir.")
    r["escala_detalle_px"] = f"{banda[0]}–{banda[1]}" if e0 else None
    # Capa débil por señal (IC 1396 Natural, 25 nov 2026): OIII, SII y Hβ de un dual band tienen la parte brillante a 3–5
    # ruidos del cielo (Hα, 39). Ahí la «pérdida de detalle» de 2–8 px es ruido de fotones de la propia señal: NoiseX
    # «perdía» un 25–70 % y se elegía denoise 0,7 (ruido al 35–50 %). Luego se estiran al fallo y la paleta sale con el
    # doble de grano que la de Rafael (NXT 0,75–0,8 en esas capas) y el cielo no se puede bajar sin recortar.
    snr = None
    if zb is not None:
        snr = (float(np.median(L0[zb])) - float(z["medidas"]["cielo"])) / max(r0, 1e-9)
        r["snr_objeto"] = _r(snr, 1)
    debil = lineal and (snr is None or snr < SNR_CAPA_DEBIL)
    if debil:
        r["capa_debil"] = (f"Señal débil (la parte brillante del objeto a {_r(snr, 1)} ruidos del cielo; < {SNR_CAPA_DEBIL})"
                           if snr is not None else "Sin zona de objeto clara") +                           (": se recomienda la limpieza más fuerte que no deje el fondo muerto (como NXT 0,75–0,8 en "
                           "estas capas); la medida de detalle cuenta parte del ruido de fotones como detalle: solo decide si pasa del "
                           "10 % (perdida_max) o en empates de ruido (±0,02).")

    def medir(res_crudo, nombre, texto, t0, n):
        q = _pantalla(res_crudo, info)
        L = _lum(q)
        r1 = _ruido_en(L, z["medidas"]["_celdas"])
        e1 = energia_senal(L) if zb is not None else None
        perd = max(0.0, 100.0 * (1.0 - e1 / e0)) if e0 and e1 is not None else None
        m = {"ruido_rel": _r(r1 / max(r0, 1e-9), 3), "ruido_grueso_rel": _r(_ruido_grueso(L, z["medidas"]["_celdas"]) / max(g0, 1e-9), 3),
             "detalle_perdido_pct": _r(perd, 1), **_recortes(q)}
        cid = _guardar_candidato(grupo, n, res_crudo, {"nombre": nombre, "comando": texto, "huella_base": huella, "metricas": m})
        r["candidatos"].append({"id": cid, "metodo": nombre, "comando": texto, "metricas": m,
                                "segundos": _r(time.perf_counter() - t0, 1)})

    n = 0
    try:
        t0 = time.perf_counter()
        siril.cmd("denoise")                                  # -mod=1: el resto se mezcla con la original
        den = _crudo(siril)
        _restaurar(siril, crudo)
        t_den = time.perf_counter() - t0
        orig_f, den_f = _de_siril(crudo), _de_siril(den)
        for mo in sorted({float(x) for x in mods}):
            if not 0 < mo <= 1:
                r["errores"].append(f"mod {mo}: fuera de 0–1")
                continue
            n += 1
            t1 = time.perf_counter()
            mezcla = den if mo == 1.0 else _a_siril(mo * den_f + (1 - mo) * orig_f, crudo.dtype).reshape(crudo.shape)
            medir(mezcla, f"denoise mod {mo}", f"denoise -mod={mo}", t1 - (t_den if mo == 1.0 else 0), n)
        for dn in (ia or ()):                               # denoise con IA (CLI de RC Astro, nxt), por pasadas
            n += 1
            t1 = time.perf_counter()
            try:
                fuerza, _, veces = str(dn).lower().partition("x")
                fuerza, veces = float(fuerza), max(1, min(4, int(veces or 1)))
                act = crudo
                for _ in range(veces):
                    out, texto = _rcastro(siril, act, "nxt", [f"--dn={fuerza:.2f}"])
                    act = out["salida"]
                etiqueta = f"NoiseX {fuerza:g}" + (f" ×{veces}" if veces > 1 else "")
                medir(act, etiqueta, texto + (f" ({veces} pasadas)" if veces > 1 else ""), t1, n)
            except Exception as e:
                r["errores"].append(f"NoiseX {dn}: {e}")
        # GraXpert denoise sólo si se pide (graxpert: [0.5]); por defecto no entra (Rafael, 10 nov 2026).
        for gf in (graxpert or ()):
            n += 1
            t1 = time.perf_counter()
            try:
                res, texto = _graxpert_denoise(siril, crudo, gf)
                medir(res, f"GraXpert denoise {float(gf):g}", texto, t1, n)
            except Exception as e:
                r["errores"].append(f"GraXpert denoise {gf}: {e}")
        # SyQon Prism Essential (22 nov 2026): solo lineal (en no lineal syqon-cli da código 2). Por defecto si está.
        if syqon is None:
            syqon = lineal and _syqon.hay("prism-essential")
        if syqon and not lineal:
            r.setdefault("omitidos", []).append("SyQon Prism: solo admite imagen lineal.")
        elif syqon:
            n += 1
            t1 = time.perf_counter()
            try:
                sq = _syqon_en(crudo, _syqon.ruido)
                medir(sq["salida"], "SyQon Prism Essential", sq["comando"], t1, n)
            except _syqon.ErrorSyQon as e:
                _syqon_error(r, "SyQon Prism Essential", e)
        # 27 nov 2026 (Rafael): filtro que conserva los bordes de Siril (epf, guiado por la propia imagen) y Cosmic Clarity
        # (IA gratis de SetiAstro, si está instalado) como candidatos más.
        for nombre_epf, cmd_epf in (("filtro que conserva bordes (epf guiado)", ["epf", "-guided", "-d=5", "-mod=0.8"]),):
            n += 1
            t1 = time.perf_counter()
            try:
                siril.cmd(*cmd_epf)
                medir(_crudo(siril), nombre_epf, " ".join(cmd_epf), t1, n)
            except Exception as e:
                r["errores"].append(f"epf: {e}")
            finally:
                _restaurar(siril, crudo)
        # 27 nov 2026 (Rafael, idea de VeraLux Silentium; escrito desde cero): ondículas con umbral suave por escala y más
        # fuerza en las sombras, donde el ruido manda y no hay detalle que perder.
        for fz in (ondiculas if ondiculas is not None else ((0.5, 0.8) if lineal else (0.4,))):
            n += 1
            t1 = time.perf_counter()
            try:
                q = _ruido_ondiculas(_de_siril(crudo), float(fz))
                medir(_a_siril(q, crudo.dtype).reshape(crudo.shape), f"ondículas con sombras {float(fz):g}",
                      f"ondículas (umbral suave por escala, sombras ×2) fuerza {float(fz):g}", t1, n)
            except Exception as e:
                r["errores"].append(f"ondículas {fz}: {e}")
        import cosmic as _cosmic
        if cosmic is None:
            cosmic = _cosmic.hay("ruido")
            if not cosmic:
                r.setdefault("omitidos", []).append("Cosmic Clarity: " + str(_cosmic.falta("ruido")) + ".")
        for fz in ((0.5, 0.8) if cosmic is True else (cosmic or ())):
            n += 1
            t1 = time.perf_counter()
            try:
                x0 = np.clip(_de_siril(crudo), 0, 1)
                cc = _cosmic.ruido(x0, fuerza=float(fz))
                q = np.asarray(cc["salida"], dtype=np.float32)
                if q.size == x0.size:
                    # Prueba real 27-nov (IC 405 lineal): Cosmic saturaba núcleos de estrellas (+0,03 % de píxeles ≥ 0,999)
                    # y quedaba fuera por recorte; donde satura y el original no, se deja el original (núcleo sin ruido).
                    q = q.reshape(x0.shape)
                    q = np.where((q >= 0.999) & (x0 < 0.999), x0, q)
                medir(_a_siril(q, crudo.dtype).reshape(crudo.shape), f"Cosmic Clarity {float(fz):g}",
                      cc["comando"] + " (núcleos saturados por la IA repuestos del original)", t1, n)
            except Exception as e:
                r["errores"].append(f"Cosmic Clarity {fz}: {e}")
        if da3d is None:
            # En IC 1396 (25 MP) el normal tardó 12 s y DA3D 268 s (~20×): por defecto solo si el normal es muy rápido.
            da3d = t_den < 5
            if not da3d:
                r["nota_da3d"] = (f"DA3D no probado: el denoise normal tardó {round(t_den)} s y DA3D tarda unas 20 veces más "
                                  f"(~{round(20 * t_den / 60)} min); da3d: true para probarlo.")
        if da3d:
            n += 1
            t1 = time.perf_counter()
            try:
                siril.cmd("denoise", "-da3d")
                medir(_crudo(siril), "denoise DA3D", "denoise -da3d", t1, n)
            except Exception as e:
                r["errores"].append(f"denoise DA3D: {e}")
            finally:
                _restaurar(siril, crudo)
    except Exception as e:
        r["errores"].append(f"denoise: {e}")
    finally:
        _restaurar(siril, crudo)

    # Recomendación (Rafael, M31, 10 nov 2026): el que MÁS ruido quita sin perder prácticamente detalle (≤ perdida_limpia %)
    # ni añadir recortes, en lineal y en no lineal. «Mejor dos pasadas suaves que una fuerte» vale sólo si la fuerte pierde
    # detalle. Si ninguno queda por debajo, el que menos detalle pierde entre los que bajan el ruido ≥ 20 % (y < perdida_max).
    c = r["candidatos"]
    rec0 = _recortes(p)
    def rr(x): return x["metricas"]["ruido_rel"]
    def dp(x): return x["metricas"]["detalle_perdido_pct"]
    def sin_recorte(x):
        m = x["metricas"]
        return m["altos_pct"] - rec0["altos_pct"] <= 0.01 and m["ceros_pct"] - rec0["ceros_pct"] <= 0.01
    # Fondo muerto: una pasada que deja menos del 25 % del ruido da aspecto plástico (M31: NoiseX 0,9 al 10 % y luego
    # denoise 1,0 al 6 %). Y si el cielo ya está limpio (ruido < 1,5 % del nivel del cielo), no se insiste.
    minimo = 0.25 if lineal else 0.5          # en no lineal no bajar de la mitad del ruido (Rafael, 10 nov 2026)
    for x in c:
        if rr(x) < minimo:
            x.setdefault("no_cumple", []).append(f"fondo muerto: deja el {round(100 * rr(x))} % del ruido "
                                                 f"(mínimo {round(100 * minimo)} % en esta fase)")
    for x in c:
        if not sin_recorte(x):                 # 27-nov: antes se descartaban en silencio
            m = x["metricas"]
            x.setdefault("no_cumple", []).append(
                f"recorta: altos +{_r(m['altos_pct'] - rec0['altos_pct'], 4)} %, ceros +{_r(m['ceros_pct'] - rec0['ceros_pct'], 4)} % "
                "(máximo +0,01 %)")
    c_ok = [x for x in c if rr(x) >= minimo]
    ya_limpio = (not lineal) and (r0 / max(z["medidas"]["cielo"], 1e-9)) < 0.015   # sólo tiene sentido estirada
    if ya_limpio:
        r["aviso_cielo"] = "El ruido del cielo ya es muy bajo: como mucho una pasada suave (o ninguna)."
    medibles = [x for x in c_ok if e0 is not None and dp(x) is not None and sin_recorte(x)]
    mejor, regla = None, ""
    limpios = [x for x in medibles if dp(x) <= perdida_limpia]
    fuertes = [x for x in c_ok if rr(x) <= 0.8 and sin_recorte(x)
               and (dp(x) is None or dp(x) < perdida_max)] if debil else []
    if debil:                                   # 27-nov: Cosmic 0,8 ganaba por 0,001 de ruido perdiendo 20,9 % de detalle
        for x in c_ok:
            if dp(x) is not None and dp(x) >= perdida_max:
                x.setdefault("no_cumple", []).append(f"pierde el {dp(x)} % del detalle (máximo {perdida_max} %)")
    if ya_limpio and medibles:
        mejor, regla = max(medibles, key=rr), "el cielo ya está limpio: la pasada más suave"
    elif fuertes:
        # ruido efectivo: el mayor de grano fino y moteado de 4 px (Lemmon, 27-nov: epf guiado ganaba con 0,27 de grano
        # y 0,77 de moteado frente a NoiseX 0,30 / 0,31: cambiaba el grano por manchas)
        def ef(x):
            return max(rr(x), x["metricas"].get("ruido_grueso_rel") or 0.0)
        for x in fuertes:
            g = x["metricas"].get("ruido_grueso_rel") or 0.0
            if g > rr(x) + 0.3:
                x.setdefault("avisos", []).append(f"moteado: el grano baja al {round(100 * rr(x))} % pero las manchas "
                                                  f"de 4 px solo al {round(100 * g)} %")
        b = min(ef(x) for x in fuertes)         # empates de ruido (± 0,02): la que menos detalle pierde
        mejor = min([x for x in fuertes if ef(x) <= b + 0.02],
                    key=lambda x: (dp(x) if dp(x) is not None else 0.0, x["metricas"]["ruido_grueso_rel"]))
        regla = "capa débil: la que más ruido quita sin dejar el fondo muerto"
    elif limpios:
        mejor, regla = min(limpios, key=rr), f"la que más baja el ruido sin perder más del {perdida_limpia} % de detalle ni recortar"
    else:
        cand = [x for x in medibles if dp(x) < perdida_max and rr(x) <= 0.8]
        if cand:
            mejor, regla = min(cand, key=dp), f"ninguna queda por debajo del {perdida_limpia} % de detalle: la que menos pierde bajando el ruido ≥ 20 %"
        elif c and e0 is None:
            cand = [x for x in c_ok if rr(x) <= 0.8 and sin_recorte(x)]
            if cand:
                mejor, regla = min(cand, key=lambda x: abs(rr(x) - 0.5)), "sin medida de detalle: la más cercana a la mitad del ruido"
    if mejor:
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: {regla}. Ruido del cielo al {round(100 * mm['ruido_rel'])} %"
                       + (f", detalle perdido {max(0.0, mm['detalle_perdido_pct'])} %" if mm["detalle_perdido_pct"] is not None else "")
                       + ". Aplica el recomendado salvo razón concreta (míralo en la galería).")
    else:
        r["recomendado"] = None
        r["motivo"] = (f"Ninguno baja el ruido sin perder ≥ {perdida_max} % del detalle: mejor no reducir ruido aquí."
                       if c else "Ningún candidato se pudo medir: ver errores.")
    r["leyenda"] = ("ruido_rel: ruido del cielo después / antes (menos es mejor; 1 = nada). ruido_grueso_rel: lo mismo para el "
                    "moteado de bloques de 4 px (si no baja, el denoise solo cambia el grano por manchas). detalle_perdido_pct: "
                    "energía de la escala 2–8 px en la parte brillante del objeto (sin núcleo ni estrellas) que se pierde. "
                    "no_cumple «fondo muerto» si deja menos del 25 % del ruido. no_cumple «recorta» si añade más del 0,01 % "
                    "de píxeles altos o a cero; en capa débil, «pierde el X % del detalle» si pasa de perdida_max. "
                    "capa_debil: en lineal, si la parte brillante "
                    "está a menos de 15 ruidos del cielo se recomienda la más fuerte que no deje el fondo muerto. El recomendado ya tiene en cuenta la fase "
                    "(la que más baja el ruido sin perder más del 2 % de detalle ni recortar, en las dos fases). IA nxt: NoiseX por el CLI de RC Astro. "
                    "mod 0,5 y 0,7 son la mezcla del denoise completo con la original (lo mismo que hace -mod). "
                    "La imagen NO ha cambiado: aplicarCandidato(id).")
    # Recomendación de Rafael (14 dic 2026, LBN 788): antes de estirar, la starless lineal con ~15–20 % del ruido de partida
    # (NoiseX 0,7 y encima otra pasada de 0,5). Sugerencia: no cambia el recomendado; la segunda pasada se compara aparte.
    if lineal:
        r["sugerencia"] = ("Recomendación de Rafael antes de estirar: dejar la starless con ~15–20 % del ruido de partida "
                           "(NoiseX 0,7 y, sobre el resultado, otra comparación con ia ['0.5']). Enseñar recorte 1:1 "
                           "antes/después y que elija; en RGB, vigilar el moteado de color.")
    _asegurar_restaurado(siril, crudo, huella, r)
    _galeria(r, info, p, "diferencia")
    return r


# --- NL5: saturación -----------------------------------------------------------------------------------------

def _saturacion(p):
    mx, mn = p.max(axis=0), p.min(axis=0)
    return np.where(mx > 1e-6, (mx - mn) / np.maximum(mx, 1e-6), 0.0).astype(np.float32)


def _mascara_luminancia(p):
    """Máscara de luminancia como la de PixInsight (guia/herramientas/boost.js, bsMascara): luminancia reescalada de
    mediana − 1,5 σ (0) al máximo (1) y raíz cuadrada. 0 en el cielo, 1 en lo brillante, suave entre medias. En IC 405
    con Qwen (23 nov 2026) la saturación a través de ella llegó a 0,88 sin fallo; sin máscara paraba en 0,63–0,68 por
    el ruido de color del cielo y la nebulosa salía plana."""
    L = _lum(p)
    s = L[::4, ::4]
    med = float(np.median(s))
    sig = 1.4826 * float(np.median(np.abs(s - med)))
    a = max(0.0, med - 1.5 * sig)
    b = max(a + 1e-3, float(L.max()))
    return np.sqrt(np.clip((L - a) / (b - a), 0, 1)).astype(np.float32)


def _saturar_propio(p, k, fondo=None, mascara=False):
    """Satura conservando la luminancia: c' = L + (1 + k)·(c − L); con fondo (nivel del cielo) el aumento se reduce en el
    cielo (peso de 0 en el cielo a 1 en cielo + 0,1); con mascara=True el peso es además la máscara de luminancia
    (_mascara_luminancia, como en PixInsight), multiplicada por esa rampa. Igual que medidas.saturar de SetiAstroPilot."""
    L = _lum(p)[None]
    g = 1.0 + float(k)
    # Máscara × rampa del cielo (24 nov 2026, previas Natural y SHO de IC 1396 a igual ganancia del objeto, +35 %): la
    # máscara sola subía la saturación del cielo un 6–8 % (en el cielo vale ~0,2); la rampa sola, un 1,8 %; las dos
    # juntas, un 0,9 %, y llevan más saturación a lo brillante.
    if mascara:
        w = _mascara_luminancia(p)
        if fondo is not None:
            w = w * np.clip((L[0] - fondo) / 0.1, 0, 1)
        g = 1.0 + float(k) * w[None]
    elif fondo is not None:
        g = 1.0 + float(k) * np.clip((L - fondo) / 0.1, 0, 1)
    # Tope por píxel: ningún canal sale de 0–1 (a +2,5 el canal débil iba a 0 en el 1,9 % de IC 1396; 15 nov 2026).
    d = p - L
    with np.errstate(divide="ignore", invalid="ignore"):
        tope = np.where(d < 0, L / np.maximum(-d, 1e-9), np.where(d > 0, (1 - L) / np.maximum(d, 1e-9), np.inf)).min(axis=0)
    g = np.minimum(g, np.maximum(0.98 * tope, 1.0)[None])
    return np.clip(L + g * d, 0, 1).astype(np.float32)


def _saturar_tonos(p, k, fondo=None, ancho=45.0):
    """Saturación por tonos (27 nov 2026, Rafael; idea de VeraLux Vectra, escrita desde cero): sólo suben los dos tonos
    dominantes del objeto (histograma de tono ponderado por croma en lo que pasa del cielo + 0,05, picos separados ≥ 60°),
    con una ventana coseno de ±'ancho' grados; el resto de tonos (y el cielo, con la rampa de _saturar_propio) no cambia.
    La luminancia se conserva y ningún canal sale de 0–1. Devuelve la imagen y los tonos elegidos (grados)."""
    L = _lum(p)[None]
    d = p - L
    a = d[0] - d[1]
    b = 0.5 * (d[0] + d[1]) - d[2]
    h = np.degrees(np.arctan2(b, a)) % 360.0
    cr = np.hypot(a, b)
    obj = (L[0] > (fondo if fondo is not None else float(np.median(L))) + 0.05)
    if obj.sum() < 500:
        obj = L[0] > float(np.percentile(L[0], 80))
    hist, _ = np.histogram(h[obj], bins=72, range=(0, 360), weights=cr[obj])
    hist = np.convolve(np.r_[hist[-3:], hist, hist[:3]], np.ones(5) / 5, "same")[3:-3]
    picos = []
    for i in np.argsort(-hist):
        c = (i + 0.5) * 5.0
        if all(min(abs(c - q), 360 - abs(c - q)) >= 60 for q in picos):
            picos.append(c)
        if len(picos) == 2:
            break
    w = np.zeros_like(h)
    for c in picos:
        dist = np.minimum(np.abs(h - c), 360 - np.abs(h - c))
        w = np.maximum(w, np.where(dist < ancho, 0.5 * (1 + np.cos(np.pi * dist / ancho)), 0))
    if fondo is not None:
        w = w * np.clip((L[0] - fondo) / 0.1, 0, 1)
    g = 1.0 + float(k) * w[None]
    with np.errstate(divide="ignore", invalid="ignore"):
        tope = np.where(d < 0, L / np.maximum(-d, 1e-9), np.where(d > 0, (1 - L) / np.maximum(d, 1e-9), np.inf)).min(axis=0)
    g = np.minimum(g, np.maximum(0.98 * tope, 1.0)[None])
    return np.clip(L + g * d, 0, 1).astype(np.float32), [round(float(c)) for c in picos]


def _matriz_saturacion(k, pesos=(0.2126, 0.7152, 0.0722)):
    """Nueve valores para el comando ccm de Siril: saturación ×k que conserva la luminancia (Rec. 709),
    M = k·I + (1 − k)·[pesos en cada fila]. 27 nov 2026 (Rafael): un candidato más de saturación."""
    k = float(k)
    return [f"{(k if i == j else 0.0) + (1.0 - k) * pesos[j]:.5f}" for i in range(3) for j in range(3)]


def saturacionCandidatos(siril, cantidades=(0.25, 0.5, 0.75, 1.0, 1.5), fondo=1.0, dominante_max=5.0, tipo=None, ceros_max=0.5,
                         propia=(0.25, 0.5, 1.0, 1.5), sat_max=0.80, con_mascara=(0.5, 1.0, 1.5, 2.0, 2.5, 3.0),
                         matriz=(1.25, 1.5), tonos=(0.5, 1.0)):
    """Paso 5 no lineal: compara satu de Siril, la saturación propia y (en nebulosas) la propia a través de una máscara
    de luminancia; mide saturación en objeto y cielo y recortes."""
    info = H._info(siril)
    if info["canales"] != 3:
        raise RuntimeError("La saturación necesita una imagen en color.")
    crudo = _crudo(siril)
    p = _pantalla(crudo, info)
    # _lineal_final y no _lineal: un cometa estirado con el cielo ya en 0,025 tiene la mediana < 0,05 (Lemmon, 27-nov)
    if _lineal_final(p):
        raise RuntimeError("La imagen parece lineal (mediana < 0,05 y p99 < 0,12): la saturación va después de estirar (Paso 5 no lineal).")
    z = _zonas(p)
    cel = z["medidas"]["_celdas"]

    def medir(q):
        s = _saturacion(q)
        rgb = _cielo_por_canal(q, cel)
        dom = 100.0 * (max(rgb) - min(rgb)) / max(float(np.mean(rgb)), 1e-6)
        o = z["obj_px"]
        rg = (float(np.median(q[0][o])) / max(float(np.median(q[1][o])), 1e-6)) if o.any() else None   # sin restar el cielo: el
        # verde del objeto queda casi al nivel del cielo y la resta daba cocientes de miles
        return {"sat_objeto": _r(float(np.mean(s[o])), 4) if o.any() else None,
                "sat_cielo": _r(float(np.mean(s[z["cielo_px"]])), 4), "dominante_cielo_pct": _r(dom, 2),
                "objeto_rg": _r(rg, 3) if rg is not None else None, **_recortes(q)}

    m0 = medir(p)
    # Recorte nuevo «de verdad»: píxeles que ahora tienen un canal ≥ 0,999 y antes estaban lejos (máx < 0,9) y no al lado
    # de algo ya brillante (núcleos, estrellas y sus bordes, que al saturar siempre tocan el techo). 11 nov 2026: con el
    # criterio global (cualquier ≥ 0,999 nuevo > 0,01 %) 0,25/0,5/0,75 salían todos «recortan» en una nebulosa de Cefeo.
    pmax0 = p.max(axis=0)
    cerca_brillante = _caja((pmax0 >= 0.9).astype(np.float32), 3) > 0
    huella = _huella(crudo)
    grupo = "saturacion"
    _limpiar_grupo(grupo)
    r = {"antes": m0, "candidatos": [], "errores": []}
    if m0["dominante_cielo_pct"] >= dominante_max:
        r["aviso"] = (f"El cielo ya tiene una dominante del {m0['dominante_cielo_pct']} % antes de saturar: saturar la amplifica. "
                      "Corrígela antes con fondoCandidatos (cielo oscuro y neutro, 0,015–0,05) y vuelve a saturar; tras una paleta "
                      "la dominante del cielo es normal y fondoCandidatos la quita (IC 405, 19 nov 2026: sin ese paso no se saturó).")
    n = 0
    # Además de satu, la saturación propia de SetiAstroPilot (conserva la luminancia y no satura el cielo: peso de 0 en
    # el cielo a 1 en cielo + 0,1). En IC 1396 satu llegaba a 0,34 de saturación del objeto antes de teñir el cielo;
    # PixInsight tiene 0,49 (15 nov 2026).
    cielo_L = float(np.median(_lum(p)[z["cielo_px"]])) if z["cielo_px"].any() else 0.0
    # Nebulosas: también a través de la máscara de luminancia, como en PixInsight (IC 405, 23 nov 2026: sin máscara la
    # saturación paraba antes por el ruido de color del cielo y la nebulosa salía plana). Galaxias: sólo si se pasa.
    neb = str(tipo or "nebulosa").lower() != "galaxia"
    masc = [float(k) for k in (con_mascara or ())] if neb else []
    trabajos = ([("satu", float(q)) for q in cantidades] + [("propia", float(k)) for k in (propia or ())]
                + [("mascara", k) for k in masc] + [("ccm", float(k)) for k in (matriz or ())]
                + [("tonos", float(k)) for k in (tonos or ())])
    try:
        for tipo_s, q in trabajos:
            n += 1
            t0 = time.perf_counter()
            args = (["satu", f"{q:g}", f"{float(fondo):g}"] if tipo_s == "satu" else ["ccm", *_matriz_saturacion(q)]
                    if tipo_s == "ccm" else
                    ["saturación propia", f"+{q:g}"] + (["con máscara de luminancia"] if tipo_s == "mascara" else []))
            try:
                if tipo_s in ("satu", "ccm"):
                    siril.cmd(*args)
                    res = _crudo(siril)
                    pq = _pantalla(res, info)
                elif tipo_s == "tonos":
                    pq, picos = _saturar_tonos(p, q, cielo_L)
                    args = ["saturación por tonos", f"+{q:g}", f"(tonos {picos} grados)"]
                    x = pq if info["top_down"] else pq[:, ::-1, :]
                    res = _a_siril(x, crudo.dtype).reshape(crudo.shape)
                else:
                    pq = _saturar_propio(p, q, cielo_L, mascara=(tipo_s == "mascara"))
                    x = pq if info["top_down"] else pq[:, ::-1, :]
                    res = _a_siril(x, crudo.dtype).reshape(crudo.shape)
                m = medir(pq)
                nuevos = (pq.max(axis=0) >= 0.999) & (pmax0 < 0.9) & ~cerca_brillante
                m["recorte_nuevo_pct"] = _r(100.0 * float(nuevos.mean()), 4)
                gan_obj = (m["sat_objeto"] / m0["sat_objeto"] - 1) * 100 if m0["sat_objeto"] else None
                gan_cielo = (m["sat_cielo"] / max(m0["sat_cielo"], 1e-6) - 1) * 100
                m.update(ganancia_objeto_pct=_r(gan_obj, 1), ganancia_cielo_pct=_r(gan_cielo, 1))
                fal = []
                if m["dominante_cielo_pct"] >= dominante_max:
                    fal.append(f"dominante del cielo {m['dominante_cielo_pct']} % ≥ {dominante_max} %")
                if m["recorte_nuevo_pct"] > 0.01:
                    fal.append(f"recorte alto nuevo fuera de lo ya brillante {m['recorte_nuevo_pct']} %")
                if m["ceros_pct"] - m0["ceros_pct"] > ceros_max:   # 15 nov 2026: con 0,05 fallaba todo tras bajar el fondo (polvo negro a 0)
                    fal.append(f"canales a 0 nuevos {_r(m['ceros_pct'] - m0['ceros_pct'], 3)} % (colores fuera de rango)")
                # satu no conserva el tono: en IC 405 v5 (20 nov 2026) «satu 0,25» llevó el R/G del objeto de 3,9 a 7,2 y
                # la nebulosa salió roja pura. Más de ×1,35 en R/G = cambia el color, no sólo lo intensifica.
                if m0.get("objeto_rg") and m.get("objeto_rg") and m["objeto_rg"] / m0["objeto_rg"] > 1.35:
                    fal.append(f"cambia el tono del objeto: R/G ×{_r(m['objeto_rg'] / m0['objeto_rg'], 2)} (usa la saturación propia)")
                if gan_obj is not None and gan_cielo > max(gan_obj, 5.0):
                    fal.append("el cielo gana más color que el objeto")
                elif gan_cielo > 10.0:
                    fal.append(f"el cielo gana un {_r(gan_cielo, 1)} % de saturación (> 10 %)")
                texto = " ".join(args)
                nombre = (f"satu {q:g}" if tipo_s == "satu" else f"saturación propia +{q:g} (cielo protegido)" if tipo_s == "propia"
                          else f"matriz de color ×{q:g} (ccm, luminancia conservada)" if tipo_s == "ccm"
                          else f"saturación de los tonos del objeto +{q:g} (cielo protegido)" if tipo_s == "tonos"
                          else f"saturación propia +{q:g} con máscara de luminancia")
                cid = _guardar_candidato(grupo, n, res, {"nombre": nombre, "comando": texto, "huella_base": huella, "metricas": m})
                r["candidatos"].append({"id": cid, "metodo": nombre, "comando": texto, "tipo": tipo_s, "metricas": m, "no_cumple": fal,
                                        "segundos": _r(time.perf_counter() - t0, 1)})
            except Exception as e:
                r["errores"].append(f"{tipo_s} {q:g}: {e}")
            finally:
                _restaurar(siril, crudo)
    finally:
        _restaurar(siril, crudo)
    ok = [x for x in r["candidatos"] if not x["no_cumple"]]
    # Techo de saturación del objeto (IC 405, 19 nov 2026): «la mayor que cumple» llevó a +1 (sat 0,87) y el rojo salió
    # pasado; las referencias de Rafael quedan en 0,45–0,65 medidas en el JPG y Opus eligió +0,75 (≈ 0,80 aquí).
    if any((x["metricas"]["sat_objeto"] or 0) <= sat_max for x in ok):
        ok = [x for x in ok if (x["metricas"]["sat_objeto"] or 0) <= sat_max]
    # Y como mucho un 35 % más de saturación que antes: en IC 405 v4 (20 nov 2026) +1 quedaba en 0,78 (bajo el techo)
    # pero subía un 46 % y, sumado al punto negro, el rojo salió R/G 4,6. Opus eligió +0,75 (+31 %).
    if any((x["metricas"].get("ganancia_objeto_pct") or 0) <= 35 for x in ok):
        ok = [x for x in ok if (x["metricas"].get("ganancia_objeto_pct") or 0) <= 35]
    # En nebulosas, la recomendada es la de máscara si alguna cumple (como en PixInsight); las otras, discretas.
    if neb and any(x.get("tipo") == "mascara" for x in ok):
        ok = [x for x in ok if x.get("tipo") == "mascara"]
    if ok:
        mejor = max(ok, key=lambda x: x["metricas"]["sat_objeto"] or 0)
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: el objeto gana un {mm['ganancia_objeto_pct']} % de saturación, el cielo queda con "
                       f"dominante {mm['dominante_cielo_pct']} % y sin recortes nuevos. Es la mayor que cumple"
                       + (" (en nebulosas, con máscara de luminancia si alguna cumple)" if neb else "") +
                       ": mírala con previa (bandas de color, tonos raros, ruido de color) antes de aplicarla.")
    else:
        r["recomendado"] = None
        r["motivo"] = "Ninguna cumple (ver no_cumple): no saturar o resolver antes la dominante del cielo."
    r["leyenda"] = ("sat_*: saturación media (máx − mín) / máx en las zonas de objeto y de cielo. El cielo no debe ganar color "
                    f"(dominante < {dominante_max} %). altos_pct: píxeles con algún canal ≥ 0,999. "
                    "La imagen NO ha cambiado: aplicarCandidato(id).")
    _asegurar_restaurado(siril, crudo, huella, r)
    _galeria(r, info, p, "diferencia")
    return r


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


def _rango(q, cel, blanco=0.40, gmax=2.0):
    """«+ rango» (24 nov 2026, Natural de IC 1396 con Qwen frente a la de referencia de Rafael; igual que fondoCandidatos
    de PixInsight): la «+ medios» teñía la franja débil (la curva sube cada canal distinto), quedaba el punto negro solo
    y la imagen salía comprimida y oscura (p90 0,16 y p98 0,21 frente a 0,27 y 0,37). Punto blanco lineal, recta por
    canal con pivote en el cielo de cada canal: el cielo no se mueve, el color de la franja tampoco, y el p99 de la
    luminancia sube a «blanco» con ganancia ×1–×gmax. Devuelve (imagen, ganancia)."""
    rgb = _cielo_por_canal(q, cel) if q.shape[0] == 3 else [float(np.median(q))]
    t = float(np.mean(rgb))
    p99 = float(np.percentile(_lum(q)[::2, ::2], 99))
    g = min(float(gmax), max(1.0, (blanco - t) / (p99 - t))) if p99 > t + 0.02 else 1.0
    s = np.asarray(rgb, dtype=np.float32).reshape(-1, 1, 1)
    return np.clip(s + (q - s) * g, 0, 1).astype(np.float32), g


def _pie_suave(p, s, t):
    """Baja el cielo (s → t) SIN recortar, sobre la LUMINANCIA y con el color por cociente: iguala el cielo de los
    canales, luego f(L) = t + g·(L − s) por encima del cielo (g = (1 − t)/(1 − s)) y t·(L/s)^γ por debajo (γ = g·s/t, misma
    pendiente); cada canal × f(L)/L. Para el cometa (Lemmon, 27-nov): el punto negro dejaba el 9 % de R y B a 0 (su ruido
    es el doble que el de G) y limitado al percentil 0,01 % no bajaba el cielo de 0,12."""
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


def fondoCandidatos(siril, cielos=None, ceros_max=5.0, tipo=None, tinte_max=3.0, rango=True,
                    blanco=0.40, ganancia_max=2.0, senal=0.10, recorte_canal_max=None):
    """Paso 5 no lineal (fondo): punto negro por canal para dejar el cielo en varios niveles, neutro; mide píxeles
    nuevos a 0, cielo y ruido y recomienda el más oscuro que no recorta más del ceros_max %. La imagen no cambia.
    IC 1396 (15 nov 2026): los finales con el cielo en 0,12–0,13 salían grises y planos frente a la versión de
    Rafael (cielo ~0,02, punto negro y curva). Igual que fondoCandidatos de SetiAstroPilot.
    Cielo final (24 nov 2026, como PixInsight b7a04d7): por defecto niveles 0,05–0,015 (con 0,02 desde el 25 nov) y hasta un 5 % de píxeles nuevos
    a 0 (el Natural de referencia de IC 1396 tiene el cielo en 0,013); si el cielo ya está en 0,035 o menos no hace nada.
    La «+ medios» conserva la señal sobre el cielo (mediana del objeto − cielo) o la sube a 0,10, en vez de devolver la
    mediana de entrada (con el cielo en 0,05 dejaba la imagen lavada); se descarta la variante que deja esa señal por
    debajo del 85 % de la de entrada (se come la nebulosa). Gana el cielo más oscuro que cumple; a casi igual cielo
    (±0,005), «+ rango», luego «+ medios», luego el punto negro solo.
    recorte_canal_max (% de píxeles nuevos a 0 en CADA canal; con tipo 'cometa', 0,01 por defecto): el punto negro de
    cada canal no pasa de ese percentil (Lemmon, 27-nov: cielo con un 0,1–0,2 % recortado). Con tipo 'cometa' y
    sin cielos, el nivel es 0,10 (Rafael, 28-nov)."""
    info = H._info(siril)
    crudo = _crudo(siril)
    p = _pantalla(crudo, info)
    if _lineal_final(p):
        raise RuntimeError("La imagen parece lineal: el nivel del fondo se ajusta después de estirar (y de recombinar).")
    z = _zonas(p)
    cel = z["medidas"]["_celdas"]
    s0 = _cielo_por_canal(p, cel) if p.shape[0] == 3 else [float(z["medidas"]["cielo"])]
    rec0 = _recortes(p)
    r0 = float(z["ruido"])
    huella = _huella(crudo)
    grupo = "fondo"
    _limpiar_grupo(grupo)
    f0 = _franja_sobre_cielo(p, s0)
    f_plano = {}
    r = {"antes": {"cielo_rgb": [_r(x, 4) for x in s0], "franja_p10_p30": f0}, "candidatos": [], "errores": []}
    n = 0
    obj_px = z["obj_px"] if z["obj_px"].any() else np.ones(p.shape[1:], bool)
    m_obj = float(np.median(_lum(p)[obj_px]))
    media0 = float(np.mean(s0))
    # Cometa (Rafael, 28-nov): cielo final ~0,10 para enseñar el polvo de fondo y la cola débil.
    if cielos is None and re.search(r"(?i)comet", str(tipo or "")):
        cielos = (0.10,)
    if tipo:
        _PLANITUD["tipo"] = tipo
    # Planitud (17 dic 2026, M31): esquinas y bordes frente al cielo; si no es plano se aplana antes del nivel.
    try:
        pl0 = _debil.planitud(p)
    except Exception as e:
        pl0 = {"pasa": True, "peor": None, "tope": _debil.PLANITUD_TOPE, "texto": f"no se pudo medir: {e}"}
        r["errores"].append(f"planitud: {e}")
    r["planitud"] = _planitud_resumen(pl0)
    aplanar = not pl0["pasa"] and not re.search(r"(?i)comet", str(tipo or ""))
    if cielos is None and media0 <= 0.035 and not aplanar:
        r["recomendado"] = None
        r["motivo"] = f"El cielo ya está oscuro ({_r(media0, 3)} ≤ 0,035) y plano: no se toca."
        return r
    if cielos is None and media0 <= 0.035:
        cielos = ()
    # 0,02 (25 nov 2026): con las capas débiles bien limpias, la Natural de IC 1396 pasaba 0,025 con un 3,9 % de ceros y
    # 0,015 se quedaba en el 5,1 %: faltaba el escalón de en medio (0,02, 4,5 %).
    cielos = (0.05, 0.035, 0.025, 0.02, 0.015) if cielos is None else cielos
    senal0 = m_obj - media0
    if recorte_canal_max is None and re.search(r"(?i)comet", str(tipo or "")):
        recorte_canal_max = 0.01
    tope_bp = None
    if recorte_canal_max is not None:
        tope_bp = [float(np.percentile(p[k, ::2, ::2], float(recorte_canal_max))) * 0.999 for k in range(p.shape[0])]
        r["recorte_canal_max_pct"] = recorte_canal_max
    ceros_canal0 = [100.0 * float((p[k] <= 0).mean()) for k in range(p.shape[0])]
    negros0 = _negros_interior(p[:, ::2, ::2])
    variantes = []
    for t in sorted(cielos or [], reverse=True):
        variantes += [(float(t), False), (float(t), True)] + ([(float(t), "rango")] if rango else [])                      + ([(float(t), "pie")] if tope_bp is not None else [])
    for t, var in variantes:
        medios, es_rango, es_pie = var is True, var == "rango", var == "pie"
        if float(np.mean(s0)) <= t:   # un canal ya por debajo no se toca (bp 0)
            continue
        n += 1
        t0 = time.perf_counter()
        try:
            bp_l = [max(0.0, (s - t) / (1 - t)) for s in s0]
            if tope_bp is not None:
                bp_l = [min(b, tb) for b, tb in zip(bp_l, tope_bp)]
            bp = np.array(bp_l, dtype=np.float32).reshape(-1, 1, 1)
            q = np.clip((p - bp) / np.maximum(1 - bp, 1e-6), 0, 1).astype(np.float32)
            if es_pie:
                q = _pie_suave(p, s0, t)
            if medios:
                # Curva que deja el cielo en t y devuelve la mediana del objeto a la de antes (MTF sobre t–1): el fondo
                # baja sin apagar la nebulosa (15 nov 2026: el punto negro solo la oscurecía; la referencia usa curva).
                m1 = float(np.median(_lum(q)[obj_px]))
                m_dest = t + max(senal0, min(float(senal), m_obj - t))
                x, y = (m1 - t) / (1 - t), (m_dest - t) / (1 - t)
                if 0 < x < y < 1:
                    mt = x * (y - 1) / (2 * x * y - x - y)
                    u = np.clip((q - t) / (1 - t), 0, 1)
                    q = np.where(q > t, t + (1 - t) * ((mt - 1) * u / ((2 * mt - 1) * u - mt)), q).astype(np.float32)
            g_rango = None
            if es_rango:
                q, g_rango = _rango(q, cel, blanco, ganancia_max)
                if g_rango <= 1.02:
                    continue   # ya llega al blanco: sería igual que el punto negro solo
            rgb = _cielo_por_canal(q, cel) if q.shape[0] == 3 else [float(np.median(q))]
            m = {"cielo": _r(float(np.mean(rgb)), 4), "cielo_rgb": [_r(x, 4) for x in rgb],
                 "objeto_mediana": _r(float(np.median(_lum(q)[obj_px])), 4),
                 "ruido_rel": _r(_ruido_en(_lum(q), cel) / max(r0, 1e-9), 3), **_recortes(q)}
            m["ceros_nuevos_pct"] = _r(m["ceros_pct"] - rec0["ceros_pct"], 3)   # lo que decide (ceros_pct incluye los de antes)
            fal = ([f"recorta a 0 un {m['ceros_nuevos_pct']} % más (máx {ceros_max} %)"]
                   if m["ceros_nuevos_pct"] > ceros_max else [])
            m["ceros_canal_nuevos_pct"] = [_r(100.0 * float((q[k] <= 0).mean()) - ceros_canal0[k], 4) for k in range(q.shape[0])]
            if recorte_canal_max is not None and max(m["ceros_canal_nuevos_pct"]) > 1.5 * float(recorte_canal_max):
                fal.append(f"recorta a 0 en un canal un {max(m['ceros_canal_nuevos_pct'])} % (máx {recorte_canal_max} % por canal)")
            # M31 con Qwen4 (17 dic 2026, SASpro): «cielo a 0,015 + rango» dejaba 1,1–1,5 % de píxeles a 0 por canal; aquí
            # cumplía (máx 5 % de ceros nuevos) y exportarFinal lo rechazaba (máx 0,3 % por canal): atasco.
            m["negros_interior_pct"] = [_r(v, 3) for v in _negros_interior(q[:, ::2, ::2])]
            if max(m["negros_interior_pct"]) > max(NEGROS_MAX_PCT, max(negros0) + 0.05):
                fal.append(f"negros a 0 por canal {m['negros_interior_pct']} % (exportarFinal admite {NEGROS_MAX_PCT:g} %)")
            senal1 = m["objeto_mediana"] - m["cielo"]
            m["senal_sobre_cielo"] = _r(senal1, 4)
            if senal0 > 0.01 and senal1 < 0.85 * senal0:
                fal.append(f"se come la nebulosa: señal sobre el cielo {_r(senal1, 3)} < 85 % de la de entrada ({_r(senal0, 3)})")
            if es_rango:
                m["ganancia_rango"] = _r(g_rango, 3)
                if m["altos_pct"] - rec0["altos_pct"] > 0.05:
                    fal.append(f"el punto blanco quema un {_r(m['altos_pct'] - rec0['altos_pct'], 3)} % más de píxeles (máx 0,05 %): "
                               "baja «blanco»")
            f1 = _franja_sobre_cielo(q, rgb)
            # La «+ medios» frente al punto negro solo del mismo nivel (sólo lo que tiñe la curva); el punto negro solo no se
            # juzga: en paletas recortaba parte de la franja a 0 en un canal y parecía teñir.
            if not medios and not es_rango and not es_pie:
                f_plano[t] = f1
            m["franja_p10_p30"], m["tinte_franja_pct"] = f1, (_tinte_franja(f_plano.get(t), f1) if (medios or es_rango) else None)
            if m["tinte_franja_pct"] is not None and m["tinte_franja_pct"] > tinte_max:
                fal.append(f"la variante «{'+ rango' if es_rango else '+ medios'}» tiñe el fondo débil (franja p10–p30, color sobre el cielo): {m['tinte_franja_pct']} % "
                           f"frente al punto negro solo (máx {tinte_max} %)")
            res = q if info["top_down"] else q[:, ::-1, :]
            res = _a_siril(res, crudo.dtype).reshape(crudo.shape)
            nombre = f"cielo a {t:g}" + (" + medios" if medios else " + rango" if es_rango else " con pie suave (sin recortar)" if es_pie else "")
            cid = _guardar_candidato(grupo, n, res, {"nombre": nombre, "comando": (f"pie suave en luminancia, cielo {[round(float(x), 4) for x in s0]} → {t:g}" if es_pie else f"punto negro por canal {bp.ravel().round(4).tolist()}") + (" + curva de medios" if medios else f" + punto blanco ×{g_rango:.2f}" if es_rango else ""),
                                                     "huella_base": huella, "metricas": m})
            r["candidatos"].append({"id": cid, "metodo": nombre, "metricas": m, "no_cumple": fal,
                                    "segundos": _r(time.perf_counter() - t0, 1)})
        except Exception as e:
            r["errores"].append(f"cielo {t:g}{' + medios' if medios else ' + rango' if es_rango else ''}: {e}")
    aplanados = []
    if aplanar:
        for frac in (0.05, 0.10):
            n += 1
            t0 = time.perf_counter()
            nombre = f"aplanado (membrana fuera del objeto, zona {frac:g})"
            try:
                q = np.clip(_fondo_membrana(p, zona=_debil.zona_objeto(p, frac))[0], 0, 1).astype(np.float32)
                pl = _debil.planitud(q)
                rgb = _cielo_por_canal(q, cel) if q.shape[0] == 3 else [float(np.median(q))]
                m = {"cielo": _r(float(np.mean(rgb)), 4), "cielo_rgb": [_r(x, 4) for x in rgb],
                     "planitud": pl["peor"]["desvio"], "planitud_zona": pl["peor"]["zona"],
                     "objeto_mediana": _r(float(np.median(_lum(q)[obj_px])), 4), **_recortes(q)}
                fal = []
                if pl["peor"]["desvio"] > 0.7 * pl0["peor"]["desvio"]:
                    fal.append(f"apenas aplana: {pl['peor']['desvio']} frente a {pl0['peor']['desvio']} de entrada")
                res = q if info["top_down"] else q[:, ::-1, :]
                res = _a_siril(res, crudo.dtype).reshape(crudo.shape)
                cid = _guardar_candidato(grupo, n, res, {"nombre": nombre, "comando": f"membrana fuera del objeto (zona {frac:g})",
                                                         "huella_base": huella, "metricas": m})
                c = {"id": cid, "metodo": nombre, "metricas": m, "no_cumple": fal, "segundos": _r(time.perf_counter() - t0, 1)}
                r["candidatos"].append(c)
                aplanados.append(c)
            except Exception as e:
                r["errores"].append(f"{nombre}: {e}")
    ok = [x for x in r["candidatos"] if not x["no_cumple"] and x not in aplanados]
    # Primero las «+ rango» que cumplen; si no, las «+ medios»; si no, el punto negro solo, que oscurece también la
    # nebulosa (24 nov 2026: el más oscuro dejaba la mediana del objeto en la mitad).
    def _nivel(x):
        return 2 if x["metodo"].endswith("+ rango") else 1 if x["metodo"].endswith(("+ medios", "(sin recortar)")) else 0
    if ok:
        # 24 nov 2026: el cielo más oscuro que cumple (antes, primero el grupo «+ rango»: en PixInsight la Paleta5 se quedó
        # con el cielo en 0,065); a casi igual cielo (±0,005), «+ rango», luego «+ medios», luego el punto negro solo.
        cmin = min(x["metricas"]["cielo"] for x in ok)
        mejor = max([x for x in ok if x["metricas"]["cielo"] <= cmin + 0.005], key=lambda x: (_nivel(x), -x["metricas"]["cielo"]))
        r["recomendado"] = mejor["id"]
        # Qwen leyó «ceros_pct 0,9778» como un 97,78 % y aplicó el más claro (IC 1396, 15 nov 2026): se dice en palabras.
        r["motivo"] = (f"{mejor['metodo']}: el cielo más oscuro (de {_r(float(np.mean(s0)), 3)} a {mejor['metricas']['cielo']}) y "
                       f"neutro; lleva a 0 sólo un {mejor['metricas']['ceros_nuevos_pct']} % más de los píxeles (ya en "
                       f"porcentaje: menos de {max(1, int(np.ceil(mejor['metricas']['ceros_nuevos_pct'])))} de cada 100; límite "
                       f"{ceros_max} %). APLÍCALO salvo que la previa muestre la nebulosa débil comida.")
    else:
        r["recomendado"] = None
        r["motivo"] = ("El cielo ya está igual o por debajo de los niveles pedidos." if not r["candidatos"]
                       else "Ninguno cumple (recortan demasiado o tiñen el fondo débil: ver no_cumple): deja el fondo como está o pide otros niveles.")
    ap_ok = [x for x in aplanados if not x["no_cumple"]]
    if ap_ok:
        mejor_ap = min(ap_ok, key=lambda x: x["metricas"]["planitud"])
        r["recomendado_nivel"] = r.get("recomendado")
        r["recomendado"] = mejor_ap["id"]
        r["motivo"] = (f"PRIMERO APLANAR: el cielo no es plano ({pl0['texto']}). {mejor_ap['metodo']} lo deja en "
                       f"{mejor_ap['metricas']['planitud']} (máx {_debil.PLANITUD_TOPE}). Aplícalo y vuelve a llamar a "
                       "fondoCandidatos para el nivel; si no baja de 0,02, vuelve al gradiente lineal. "
                       + (f"Nivel sin aplanar: {r['motivo']}" if r.get("motivo") else ""))
    elif aplanar:
        r["AVISO_PLANITUD"] = (f"El cielo no es plano ({pl0['texto']}) y el aplanado no lo arregla: recorta el borde "
                               f"(recorte_px) o vuelve al gradiente lineal.")
    r["leyenda"] = "cielo: nivel medio del cielo por canal tras el punto negro. tinte_franja_pct: cambio de color del fondo débil (sobre el cielo) frente a la entrada. planitud: lo que más se aparta del cielo una esquina o un borde (máx 0,010). La imagen NO ha cambiado: aplicarCandidato(id)."
    _asegurar_restaurado(siril, crudo, huella, r)
    _galeria(r, info, p, None)
    return r


# --- NL5/NL7: contraste local --------------------------------------------------------------------------------

def _contraste_local(L, m, r=16):
    """σ de la estructura de escala media (L − caja de 33 px) dentro de la máscara."""
    if not m.any():
        return None
    d = (L - _caja(L, r))[m]
    return float(np.sqrt(np.mean(d ** 2)))


def _cobertura_ruido(x, b=16, umbral=1.25, pct=98.0, max_bloques=40):
    """Cobertura por el RUIDO, en lineal y antes del gradiente (igual que medidas.cobertura_ruido de SetiAstroPilot):
    con menos subs el ruido sube; por borde, píxeles con ruido local > umbral × el del centro."""
    x = np.asarray(x, dtype=np.float32)
    # Binado 2×2 antes de medir: el remuestreo del alineado (bilineal o Lanczos con un giro) suaviza el ruido de píxel
    # distinto en cada zona del campo, y el ruido a escala de 1 px cambiaba del ×1,56 arriba al ×0,87 abajo en un
    # master alineado sin franjas (IC 405, 19 nov 2026). Binado, la cobertura sale como en el master sin alinear.
    x = x[:x.shape[0] // 2 * 2, :x.shape[1] // 2 * 2].reshape(x.shape[0] // 2, 2, x.shape[1] // 2, 2).mean(axis=(1, 3))
    b2, b = b, max(1, b // 2)
    hp = x - _caja(x, 1)
    h, w = hp.shape
    hb, wb = h // b, w // b
    blk = np.abs(hp[:hb * b, :wb * b]).reshape(hb, b, wb, b)
    m = np.median(blk, axis=(1, 3)) * 1.4826
    m = m / max(float(np.median(m[hb // 4:3 * hb // 4, wb // 4:3 * wb // 4])), 1e-12)
    vistas = {"izquierda": m, "derecha": m[:, ::-1], "arriba": m.T, "abajo": m[::-1, :].T}
    out = {}
    for lado, a in vistas.items():
        alto = a[:, :max_bloques] > umbral
        corr = np.where(alto.all(axis=1), max_bloques, np.argmin(alto, axis=1))
        # Filas con ruido alto en todo el tramo (640 px) son señal, no cobertura: nebulosa brillante o el halo de una
        # estrella que llega al borde (ruido de la propia señal). IC 405 (19 nov 2026): un 2–3 % de filas así daba 640 px
        # por lado (el tope) y el recorte salía <70 %; sin ellas, 96/176/192/128 px, como se ve en el perfil de ruido.
        llenas = corr >= max_bloques
        uso = corr[~llenas] if llenas.mean() < 0.5 else corr
        out[lado] = int(np.percentile(uso, pct)) * b2
    return out


def _franjas_borde(p, anchos=(8, 32, 64), interior=(200, 400)):
    """Media y σ por canal en franjas de 8/32/64 px de cada lado frente al interior, y dominante de cada franja (igual
    que medidas.franjas_borde)."""
    p = np.asarray(p, dtype=np.float32)
    c, h, w = p.shape
    # σ = ruido robusto (MAD del paso alto), no la desviación típica: las estrellas y la nebulosa la inflaban (16 nov 2026).
    hp = np.stack([p[i] - _caja(p[i], 1) for i in range(c)])
    vistas = {"izquierda": (p, hp), "derecha": (p[:, :, ::-1], hp[:, :, ::-1]),
              "arriba": (np.swapaxes(p, 1, 2), np.swapaxes(hp, 1, 2)),
              "abajo": (np.swapaxes(p[:, ::-1, :], 1, 2), np.swapaxes(hp[:, ::-1, :], 1, 2))}

    def mad(x):
        return 1.4826 * np.median(np.abs(x - np.median(x, axis=1, keepdims=True)), axis=1)

    out = {}
    for lado, (a, ah) in vistas.items():
        i0, i1 = min(interior[0], a.shape[2] // 3), min(interior[1], a.shape[2] // 2)
        mr = np.median(a[:, :, i0:i1].reshape(c, -1), axis=1)
        sr = mad(ah[:, :, i0:i1].reshape(c, -1))
        filas = {}
        for an in anchos:
            mf = np.median(a[:, :, :an].reshape(c, -1), axis=1)
            sf = mad(ah[:, :, :an].reshape(c, -1))
            dom = 100.0 * float(np.ptp(mf / np.maximum(mr, 1e-9))) if c == 3 else 0.0
            filas[f"{an}px"] = {"media_rel": [_r(float(v), 3) for v in mf / np.maximum(mr, 1e-9)],
                                "sigma_rel": [_r(float(v), 3) for v in sf / np.maximum(sr, 1e-9)],
                                "dominante_pct": _r(dom, 1)}
        out[lado] = filas
    return out


def _cuna_cobertura(L, r=16, banda=(300, 600), umbral=0.5, max_px=600, pct=98.0):
    """Cuñas de cobertura parcial en cada borde (zona donde un master tiene menos subs o un canal no llega: la señal cae
    pero no a 0, así que la máscara de datos no la ve). Por cada fila/columna, píxeles desde el borde en que la imagen
    suavizada está por debajo de 'umbral' × su nivel en la banda 300–600 px hacia dentro; por lado, el percentil 'pct'.
    IC 1396 c7 de Siril (16 nov 2026): el HaO3 caía a la mitad en 62–83 px arriba a la derecha y la esquina salía cian.
    Igual que medidas.cuna_cobertura de SetiAstroPilot. Devuelve {lado: px} en la orientación del array."""
    s = _suave(np.asarray(L, dtype=np.float32), r)
    vistas = {"izquierda": s, "derecha": s[:, ::-1], "arriba": s.T, "abajo": s[::-1, :].T}
    out = {}
    for lado, a in vistas.items():
        n = a.shape[1]
        b0, b1 = min(banda[0], n // 3), min(banda[1], n // 2)
        ref = np.median(a[:, b0:b1], axis=1)
        mp = min(max_px, b0)
        bajo = a[:, :mp] < umbral * np.maximum(ref, 1e-9)[:, None]
        corrida = np.where(bajo.all(axis=1), mp, np.argmin(bajo, axis=1))
        out[lado] = int(np.percentile(corrida, pct))
    return out


def _patron_2px(x, r=12):
    """Patrón fijo de periodo 2 px (resto de la matriz Bayer de un master OSC debayerizado), igual que medidas.patron_2px
    de SetiAstroPilot: segunda diferencia por filas, columnas y diagonal, promediada en una ventana. Se resta.
    Media ponderada sin los píxeles con segunda diferencia > 4σ (y 2 px alrededor): junto a las estrellas brillantes la
    media simple restaba una malla FALSA (IC 1396, 25 nov 2026: capa desmezclada razón de Nyquist 1 → 2043 en Siril)."""
    x = np.asarray(x, dtype=np.float32)
    h, w = x.shape
    sx = np.where(np.arange(w) % 2, -1.0, 1.0)[None, :].astype(np.float32)
    sy = np.where(np.arange(h) % 2, -1.0, 1.0)[:, None].astype(np.float32)
    total = np.zeros_like(x)
    for m, eje in ((sx, 1), (sy, 0), (sx * sy, None)):
        if eje is None:
            d = x - 0.25 * (np.roll(x, 1, 0) + np.roll(x, -1, 0) + np.roll(x, 1, 1) + np.roll(x, -1, 1))
        else:
            d = x - 0.5 * (np.roll(x, 1, eje) + np.roll(x, -1, eje))
        dm = d[::3, ::3]
        sig = 1.4826 * float(np.median(np.abs(dm - np.median(dm)))) + 1e-12
        malo = (np.abs(d) > 4.0 * sig).astype(np.float32)
        peso = (_caja(malo, 2) < 1e-3).astype(np.float32)
        num = _suave(d * m * peso, 2 * r)
        den = _suave(peso, 2 * r)
        est = np.where(den > 0.25, num / np.maximum(den, 1e-6), 0.0).astype(np.float32)
        total += est * 0.5 * m
    return total


def _gauss(x, s=2.0):
    """Gaussiana separable de σ s (núcleo ±3σ, bordes por repetición), sin scipy."""
    x = np.asarray(x, dtype=np.float32)
    k = int(np.ceil(3 * s))
    w = np.exp(-0.5 * (np.arange(-k, k + 1) / s) ** 2).astype(np.float32)
    w /= w.sum()
    for eje in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[eje] = (k, k)
        xp = np.pad(x, pad, mode="edge")
        n = x.shape[eje]
        x = sum(w[i] * (xp[i:i + n] if eje == 0 else xp[:, i:i + n]) for i in range(2 * k + 1)).astype(np.float32)
    return x


def _patron_2px_relativo(x, r=3):
    """x sin la malla de 2 px que crece con la señal (igual que medidas.patron_2px_relativo de SetiAstroPilot). Alrededor
    de las estrellas brillantes de una capa de dual band (OSC) la malla sube con la estrella y _patron_2px (aditivo,
    ventana de 12 px) no la ve; StarX la toma por nebulosa y deja un disco con malla y un anillo. Se estima sobre
    x / fondo suave y se vuelve a multiplicar (IC 1396, 25 nov 2026: anillo 0,03–0,18 → 0,01–0,02)."""
    x = np.asarray(x, dtype=np.float32)
    s = _gauss(x, 2.0) + 1e-5
    y = x / s
    return np.clip((y - _patron_2px(y, r)) * s, 0.0, 1.0).astype(np.float32)


def _max5(x):
    """Máximo en ventana 5×5 (separable, bordes por repetición)."""
    a = np.pad(x, ((0, 0), (2, 2)), mode="edge")
    m = np.maximum.reduce([a[:, i:i + x.shape[1]] for i in range(5)])
    a = np.pad(m, ((2, 2), (0, 0)), mode="edge")
    return np.maximum.reduce([a[i:i + x.shape[0]] for i in range(5)])


def _estrellas_fuertes_mp(p):
    """Estrellas fuertes por megapíxel, para saber si la imagen ya está sin estrellas: máximos locales (5×5) del paso
    alto (L − caja₅) más de 80 veces por encima del ruido LOCAL (σ desde |diferencia de vecinos| en 31 px), sobre la
    luminancia submuestreada 1 de cada 2. Vale en lineal y estirada. Prueba en vivo en Siril (IC 1396, 25 nov 2026): el
    % de píxeles de estrella de antes daba 2,1 % en la starless lineal de StarX (igual que con estrellas) y no paraba
    nada. Medido así: con estrellas 175–255/MP (Hα y RGB lineales, capa de estrellas); starless lineales (StarX, tras
    NXT) y estiradas 0.
    11 dic 2026: con 80 las estiradas CON estrellas daban 0–1,5/MP (finales de M31, C9, LBN 788) y se negaba a separarlas;
    con 20: con estrellas 171–835/MP, sin estrellas 0,1–1,3/MP (como medidas.estrellas_fuertes_mp de SASpro)."""
    q = p[:, ::2, ::2]
    L = _lum(q).astype(np.float32)
    hp = L - _caja(L, 5)
    d = np.abs(np.diff(hp, axis=1))
    d = np.concatenate([d, d[:, -1:]], axis=1)
    z = hp / (_caja(d, 15) * (0.8862 / np.sqrt(2)) + 1e-9)
    n = int(((hp >= _max5(hp)) & (z > 20)).sum())
    return n / (L.size * 4 / 1e6)


def _no_separar_dos_veces(p, forzar):
    """IC 1396 (25 nov 2026, SetiAstroPilot): se volvió a quitar estrellas a la paleta ya sin estrellas; la capa nueva
    solo traía restos y se recombinó en lugar de las estrellas buenas del RGB. Se para salvo forzar."""
    if forzar:
        return
    n = _estrellas_fuertes_mp(p)
    if n < 10:
        raise RuntimeError(
            f"La imagen cargada ya parece sin estrellas ({n:.1f} estrellas fuertes por megapíxel; una con estrellas da "
            "más de 150). "
            "Separar otra vez solo saca restos y ruido. Recombina la capa de estrellas que ya tienes (starmask_*.fit de la "
            "separación anterior) con recombinarEstrellas. forzar: true solo si de verdad quedan estrellas enteras.")


def _textura(L, obj):
    """Textura del objeto en una imagen estirada, por escalas (igual que medidas.textura de SASpro): grano = σ de la
    escala fina (L − caja 3×3) relativo al nivel del objeto; contraste_medio = σ de la banda 4–32 px; contraste_grande =
    σ de la banda 32–256 px; suavidad = contraste_grande / grano. Meta: el final de PixInsight de IC 1396 (suavidad 5,0,
    grano 0,027; 14 nov 2026)."""
    if obj is None or not obj.any():
        return {}
    nivel = max(float(np.median(L[obj])), 1e-6)
    g = float(np.std((L - _caja(L, 1))[obj])) / nivel
    s4, s32, s256 = _suave(L, 8), _suave(L, 64), _suave(L, 512)
    cm = float(np.std((s4 - s32)[obj])) / nivel
    cg = float(np.std((s32 - s256)[obj])) / nivel
    return {"grano": _r(g, 4), "contraste_medio": _r(cm, 4), "contraste_grande": _r(cg, 4),
            "suavidad": _r(cg / max(g, 1e-9), 2)}


def _escala_grande(p, cantidad=0.5, fino=16, grueso=256):
    """Contraste de escala grande (propio, igual que en SetiAstroPilot): realza sólo la banda fino–grueso px de la
    luminancia (pilares, bordes, nubes), pesada por la señal suavizada (0 en el cielo), sin tocar el grano fino. Es lo
    que daba el relieve del final de PixInsight de IC 1396 (contraste de 32–256 px 0,139; 15 nov 2026)."""
    L = _lum(p)
    banda = _suave(L, fino) - _suave(L, grueso)
    s = _suave(L, 32)
    cielo = float(np.percentile(s[::8, ::8], 10))
    rango = max(float(np.percentile(s[::8, ::8], 60)) - cielo, 1e-4)
    w = np.clip((s - cielo) / rango, 0, 1)
    w = w * w * (3 - 2 * w)
    L1 = np.maximum(L + float(cantidad) * banda * w, 0.6 * L)
    if p.shape[0] == 1:
        return np.clip(L1[None], 0, 1).astype(np.float32)
    # pedestal 0,05 (25 nov 2026, como Recombine Luminance de SASpro): el cociente L1/L amplificaba el ruido de color
    # del cielo y de las nubes oscuras
    q = (p + 0.05) * ((L1 + 0.05) / np.maximum(L + 0.05, 1e-6))[None] - 0.05
    mx = q.max(axis=0)
    q = np.where(mx > 1, q / np.maximum(mx, 1e-6), q)
    return np.clip(q, 0, 1).astype(np.float32)


CONTRASTE = {
    "clahe_suave": (["clahe", "1.5", "8"], "CLAHE límite 1,5"),
    "clahe_medio": (["clahe", "2.5", "8"], "CLAHE límite 2,5"),
    # 25 nov 2026 (vídeo de Seti Astro): zona fija en píxeles. El segundo número de clahe es la rejilla (zonas por lado),
    # no los píxeles: con 8 en una toma de 6000 px cada zona medía 750 px, casi un estirado global.
    "clahe_128": (("clahe_px", 2.5, 128), "CLAHE límite 2,5, zona ≈ 128 px"),
    "clahe_180": (("clahe_px", 2.5, 180), "CLAHE límite 2,5, zona ≈ 180 px"),
    "clahe_256": (("clahe_px", 2.5, 256), "CLAHE límite 2,5, zona ≈ 256 px"),
    "ondiculas": ("ondiculas", "ondículas: escalas 2–4 × 1,15–1,3"),
    "enfoque": (["unsharp", "2.0", "0.3"], "máscara de enfoque σ 2, 0,3"),
    "grande_suave": (("escala_grande", 0.5), "escala grande 16–256 px × 1,5"),
    "grande_fuerte": (("escala_grande", 1.0), "escala grande 16–256 px × 2"),
    # 27 nov 2026 (Rafael; idea de VeraLux Curves, escrito desde cero): curva en S monótona (Hermite de Fritsch–Carlson,
    # sin rebotes) con los puntos puestos por zonas: cielo fijo, cuartiles del objeto separados, luces fijas.
    "curva_suave": (("curva", 0.5), "curva S por zonas del objeto, suave"),
    "curva_media": (("curva", 1.0), "curva S por zonas del objeto, media"),
}


def _hermite_monotona(xs, ys, x):
    """Interpolación cúbica monótona (Fritsch–Carlson): pasa por los puntos y no rebota entre ellos."""
    xs, ys = np.asarray(xs, float), np.asarray(ys, float)
    h = np.diff(xs)
    dlt = np.diff(ys) / h
    m = np.r_[dlt[0], (dlt[:-1] + dlt[1:]) / 2, dlt[-1]]
    for i in range(len(dlt)):
        if dlt[i] == 0:
            m[i] = m[i + 1] = 0
        else:
            a, b = m[i] / dlt[i], m[i + 1] / dlt[i]
            t = a * a + b * b
            if t > 9:
                tau = 3 / np.sqrt(t)
                m[i], m[i + 1] = tau * a * dlt[i], tau * b * dlt[i]
    i = np.clip(np.searchsorted(xs, x) - 1, 0, len(h) - 1)
    t = (x - xs[i]) / h[i]
    t2, t3 = t * t, t * t * t
    return ((2 * t3 - 3 * t2 + 1) * ys[i] + (t3 - 2 * t2 + t) * h[i] * m[i] + (-2 * t3 + 3 * t2) * ys[i + 1]
            + (t3 - t2) * h[i] * m[i + 1])


def _curva_zonas(p, z, fuerza):
    """Curva S en la luminancia: cielo (mediana) y 1 fijos; el cuartil bajo del objeto baja y el alto sube
    fuerza × 15 % de la distancia entre ellos. Color por cociente con pedestal 0,05 (como nucleoCandidatos)."""
    L = _lum(p)
    c = float(np.median(L[z["cielo_px"]])) if z["cielo_px"].any() else float(np.percentile(L, 10))
    v = L[z["obj_px"]] if z["obj_px"].any() else L.ravel()
    q1, q3, alto = (float(np.percentile(v, x)) for x in (25, 75, 99.5))
    q1, q3 = max(q1, c + 0.01), max(q3, c + 0.03)
    alto = max(alto, q3 + 0.02)
    a = 0.15 * float(fuerza) * (q3 - q1)
    xs = [0.0, c, q1, q3, alto, 1.0] if alto < 0.999 else [0.0, c, q1, q3, 1.0]
    ys = [0.0, c, q1 - a, q3 + a, alto, 1.0] if alto < 0.999 else [0.0, c, q1 - a, q3 + a, 1.0]
    if not all(x2 > x1 for x1, x2 in zip(xs, xs[1:])) or not all(y2 > y1 for y1, y2 in zip(ys, ys[1:])):
        raise RuntimeError("Los puntos de la curva no son crecientes (objeto casi al nivel del cielo).")
    Lo = np.clip(_hermite_monotona(xs, ys, L), 0, 1).astype(np.float32)
    if p.shape[0] == 3:
        f = (Lo + 0.05) / np.maximum(L + 0.05, 1e-6)
        q = (p + 0.05) * f[None] - 0.05
        mx = q.max(axis=0)
        q = np.where(mx > 1, q / np.maximum(mx, 1e-6), q)
    else:
        q = Lo[None]
    return np.clip(q, 0, 1).astype(np.float32), [round(x, 4) for x in xs], [round(y, 4) for y in ys]


def contrasteCandidatos(siril, metodos=("clahe_suave", "clahe_medio", "ondiculas", "enfoque", "grande_suave", "grande_fuerte",
                                          "curva_suave", "curva_media"),
                        ruido_max=None, tipo=None):
    """Paso de contraste local (no lineal): compara CLAHE, realce de escalas medias con ondículas y máscara de enfoque.
    Mide el contraste local en el objeto, el ruido del cielo y los recortes; recomienda. La imagen no cambia."""
    info = H._info(siril)
    crudo = _crudo(siril)
    p = _pantalla(crudo, info)
    if _lineal_final(p):
        raise RuntimeError("La imagen parece lineal: el contraste local va después de estirar.")
    if ruido_max is None:                                   # en galaxias el fondo admite menos ruido nuevo (M31)
        ruido_max = 1.10 if str(tipo or "") == "galaxia" else 1.25
    z = _zonas(p)
    L0 = _lum(p)
    k0 = _contraste_local(L0, z["obj_px"])
    def dom(q):
        if q.shape[0] != 3:
            return 0.0
        rgb = _cielo_por_canal(q, z["medidas"]["_celdas"])
        return 100.0 * (max(rgb) - min(rgb)) / max(float(np.mean(rgb)), 1e-6)
    dom0 = dom(p)
    r0 = z["ruido"]
    rec0 = _recortes(p)
    huella = _huella(crudo)
    grupo = "contraste"
    _limpiar_grupo(grupo)
    r = {"contraste_objeto_antes": _r(k0, 5), "candidatos": [], "errores": []}
    n = 0
    try:
        for mt in metodos:
            if mt not in CONTRASTE:
                r["errores"].append(f"{mt}: método desconocido ({', '.join(CONTRASTE)})")
                continue
            n += 1
            cmd, nombre = CONTRASTE[mt]
            t0 = time.perf_counter()
            try:
                if isinstance(cmd, tuple) and cmd[0] == "escala_grande":
                    q = _escala_grande(p, cmd[1])
                    x = q if info["top_down"] else q[:, ::-1, :]
                    res = _a_siril(x, crudo.dtype).reshape(crudo.shape)
                    texto = f"escala grande propia (banda 16–256 px × {1 + cmd[1]:g}, pesada por la señal)"
                elif isinstance(cmd, tuple) and cmd[0] == "curva":
                    q, xs, ys = _curva_zonas(p, z, cmd[1])
                    x = q if info["top_down"] else q[:, ::-1, :]
                    res = _a_siril(x if x.shape[0] > 1 else x[0], crudo.dtype).reshape(crudo.shape)
                    texto = f"curva S monótona por zonas: puntos {list(zip(xs, ys))}"
                elif isinstance(cmd, tuple) and cmd[0] == "clahe_px":
                    rejilla = max(2, int(round(max(p.shape[1:]) / float(cmd[2]))))
                    siril.cmd("clahe", f"{cmd[1]:g}", str(rejilla))
                    texto = f"clahe {cmd[1]:g} {rejilla}"
                    res = _crudo(siril)
                    q = _pantalla(res, info)
                else:
                    if cmd == "ondiculas":
                        siril.cmd("wavelet", "6", "2")
                        pesos = ["1", "1.15", "1.3", "1.3", "1.1", "1"]
                        siril.cmd("wrecons", *pesos)
                        texto = "wavelet 6 2; wrecons " + " ".join(pesos)
                    else:
                        siril.cmd(*cmd)
                        texto = " ".join(cmd)
                    res = _crudo(siril)
                    q = _pantalla(res, info)
                L = _lum(q)
                k1 = _contraste_local(L, z["obj_px"])
                rr = _ruido_en(L, z["medidas"]["_celdas"]) / max(r0, 1e-9)
                rec = _recortes(q)
                d1 = dom(q)
                t = _textura(L, z["obj_px"])
                m = {"contraste_ganado_pct": _r(100 * (k1 / k0 - 1), 1) if k0 and k1 else None, "ruido_rel": _r(rr, 3),
                     "dominante_cielo_pct": _r(d1, 2),
                     "cielo": _r(float(np.median(L[z["cielo_px"]])), 4) if z["cielo_px"].any() else None,
                     "grano": t.get("grano"), "contraste_grande": t.get("contraste_grande"), "suavidad": t.get("suavidad"),
                     **rec}
                fal = []
                if rr > ruido_max:
                    fal.append(f"ruido del cielo × {round(rr, 2)} > {ruido_max}")
                if rec["altos_pct"] - rec0["altos_pct"] > 0.01 or rec["ceros_pct"] - rec0["ceros_pct"] > 0.05:
                    fal.append("recortes nuevos")
                if d1 - dom0 > 1.0:
                    fal.append(f"el cielo gana color: dominante {_r(dom0, 1)} → {_r(d1, 1)} %")
                cid = _guardar_candidato(grupo, n, res, {"nombre": nombre, "comando": texto, "huella_base": huella, "metricas": m})
                r["candidatos"].append({"id": cid, "metodo": nombre, "comando": texto, "metricas": m, "no_cumple": fal,
                                        "segundos": _r(time.perf_counter() - t0, 1)})
            except Exception as e:
                r["errores"].append(f"{nombre}: {e}")
            finally:
                _restaurar(siril, crudo)
    finally:
        _restaurar(siril, crudo)
    ok = [x for x in r["candidatos"] if not x["no_cumple"] and (x["metricas"]["contraste_ganado_pct"] or 0) > 0]
    if ok:
        # más contraste por unidad de ruido añadido
        def nota(x):
            g = x["metricas"]["contraste_ganado_pct"] / 100.0
            return g / max(x["metricas"]["ruido_rel"], 1.0)
        mejor = max(ok, key=nota)
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: +{mm['contraste_ganado_pct']} % de contraste local en el objeto con el ruido del cielo × "
                       f"{mm['ruido_rel']} y sin recortes nuevos (el mejor contraste por ruido añadido). Míralo con previa.")
    else:
        r["recomendado"] = None
        r["motivo"] = "Ninguno sube el contraste sin pasarse de ruido o recortar: no aplicar contraste local."
    r["leyenda"] = ("contraste_ganado_pct: estructura de escala media (≈ 33 px) en el objeto, después / antes − 1. ruido_rel: ruido del "
                    f"cielo después / antes (límite {ruido_max}). La imagen NO ha cambiado: aplicarCandidato(id).")
    _asegurar_restaurado(siril, crudo, huella, r)
    _galeria(r, info, p, "diferencia")
    return r


# --- NL2: paletas de banda estrecha --------------------------------------------------------------------------

def _canal_fichero(siril, ruta, info, nombre):
    d = _leer_fichero(siril, H._ruta(ruta, nombre), info)
    d = d.mean(axis=0) if d.shape[0] > 1 else d[0]
    if d.shape != (info["alto"], info["ancho"]):
        raise RuntimeError(f"{nombre} mide {d.shape[1]}×{d.shape[0]} y la imagen {info['ancho']}×{info['alto']}.")
    return d if info["top_down"] else d[::-1, :]


def _igualar(o, ha, cielo_px=None):
    """OIII realzado: el mismo cielo y el mismo recorrido cielo→p99 que Hα (el OIII suele ser mucho más débil). El cielo
    se mide en las celdas de cielo: con la mediana de toda la imagen el cielo quedaba teñido (dominante 90 %)."""
    m = cielo_px if cielo_px is not None and cielo_px.any() else np.ones(o.shape, bool)
    mo, mh = float(np.median(o[m])), float(np.median(ha[m]))
    so = float(np.percentile(o[::4, ::4], 99)) - mo
    sh = float(np.percentile(ha[::4, ::4], 99)) - mh
    return np.clip(mh + (o - mo) * (sh / max(so, 1e-6)), 0, 1)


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


def _neutralizar_cielo(q, rgb):
    """Lleva el cielo de cada canal a la media de los tres sin mover el blanco (cielo_c → media, 1 → 1). 25 nov 2026: cada
    raya se estira por su cuenta y la paleta salía con el cielo teñido (Natural de IC 1396: 27 % en Siril, 20 % en SAS); la
    puerta de «cielo teñido» la descartaba siempre, aunque fondoCandidatos lo neutraliza después (PixInsight no tiene
    esa puerta y elige la Natural)."""
    m = float(np.mean(rgb))
    out = np.empty_like(q)
    for c in range(q.shape[0]):
        out[c] = m + (q[c] - rgb[c]) * ((1.0 - m) / max(1.0 - rgb[c], 1e-6))
    return np.clip(out, 0, 1)


def _puerta_foraxx(x):
    """x^(1−x), la «puerta» de la Foraxx (PixInsight: x^~x; SASpro: _foraxx_gate con x en [1e-6, 1])."""
    x = np.clip(np.nan_to_num(np.asarray(x, np.float32)), 1e-6, 1.0)
    return np.power(x, 1.0 - x)


def _foraxx(H_, O_, S_=None):
    """Foraxx dinámica, como en PixInsight (bandaestrecha.js) y en el Perfect Palette Picker de SASpro. Sin SII, la
    bicolor: R = H, G = ho·H + (1−ho)·O, B = O con ho = (H·O)^(1−H·O): donde hay mucho Hα y OIII el verde lo da el Hα
    (amarillo/dorado) y donde no, el OIII (turquesa). Con SII, la clásica: además R = o·S + (1−o)·H con o = O^(1−O)."""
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


def _hsbo(Ha, S, Hb, O):
    """HSBO: la SBO con el Hα de luminancia (media de los tres canales = Hα; el color de la SBO se queda)."""
    d = Ha - (S + Hb + O) / 3.0
    return tuple(np.clip(c + d, 0, 1).astype(np.float32) for c in (S, Hb, O))


def paletasCandidatos(siril, ha=None, oiii=None, sii=None, paletas=None, dominante_max=5.0, verde_max=5.0, tipo=None, hb=None,
                      forzar=False):
    """Paso 2 no lineal: compone paletas de banda estrecha desde capas ya estiradas (de la imagen dual band cargada:
    Hα = R, OIII = media de G y B; o de ficheros) y las compara. La imagen no cambia: aplicarCandidato(id)."""
    import multicapa as _mc                 # aquí: multicapa importa pasos (import circular a nivel de módulo)
    _mc._negar_paleta(forzar, ha, oiii)
    info = H._info(siril)
    crudo = _crudo(siril)
    p = _pantalla(crudo, info)
    if _lineal_final(p):
        raise RuntimeError("La imagen parece lineal: las paletas se componen con capas ya estiradas (Paso 1 no lineal).")
    if ha:
        Ha = _canal_fichero(siril, ha, info, "ha")
    elif info["canales"] == 3:
        Ha = p[0]
    else:
        raise RuntimeError("Imagen en blanco y negro: pasa ha y oiii (ficheros de las capas estiradas).")
    if oiii:
        O = _canal_fichero(siril, oiii, info, "oiii")
    elif info["canales"] == 3:
        O = 0.5 * (p[1] + p[2])
    else:
        raise RuntimeError("Falta oiii.")
    S = _canal_fichero(siril, sii, info, "sii") if sii else None
    z = _zonas(p)
    Oa = _igualar(O, Ha, z["cielo_px"])
    t = np.clip((Oa - float(np.median(Oa[z["cielo_px"]])) if z["cielo_px"].any() else Oa) * 4, 0, 1)   # peso: OIII sobre el cielo
    todas = {
        "HOO": ("HOO", lambda: (Ha, O, O)),
        "HOO_suave": ("HOO suave (G = 0,6·Hα + 0,4·OIII)", lambda: (Ha, 0.6 * Ha + 0.4 * O, O)),
        "HOO_realzado": ("HOO con OIII realzado", lambda: (Ha, Oa, Oa)),
        "HOO_dinamica": ("HOO dinámica (G mezcla Hα y OIII según OIII)", lambda: (Ha, t * Oa + (1 - t) * Ha, Oa)),
        # 3 dic 2026 (vídeo de Seti Astro de NGC 7000: la que elige en el Perfect Palette Picker con Hα y OIII).
        "Foraxx_bicolor": ("Foraxx bicolor dinámica (R = Hα, G = ho·Hα + ~ho·OIII, B = OIII; ho = (H·O)^~(H·O))",
                           lambda: _foraxx(Ha, Oa)),
    }
    if S is not None:
        # 12 nov 2026 (Tarántula): el SII es la raya más débil y, estirado por su cuenta, quedaba por debajo del Hα (p90 0,21
        # frente a 0,33): la SHO salía verde y apagada. Igual que el OIII, se lleva al mismo cielo y recorrido que el Hα.
        Sa = _igualar(S, Ha, z["cielo_px"])
        todas["SHO"] = ("SHO", lambda: (Sa, Ha, Oa))
        # 3 dic 2026: la Foraxx clásica dinámica de PixInsight (bandaestrecha.js) y del Perfect Palette Picker de SASpro.
        todas["Foraxx"] = ("Foraxx clásica (R = o·SII + ~o·Hα, G = ho·Hα + ~ho·OIII, B = OIII; o = O^~O, ho = (H·O)^~(H·O))",
                           lambda: _foraxx(Ha, Oa, Sa))
    # Natural (IC 1396, 26 oct 2026, la mejor versión de Rafael): las cuatro rayas con su color aproximado. Hα y SII rojos,
    # OIII y Hβ turquesa (el Hβ da señal limpia donde el OIII es flojo). Sin Hβ, el OIII hace su papel; sin SII, el Hα.
    Oan = _igualar_difusa(O, Ha, z["cielo_px"])
    San = _igualar_difusa(S, Ha, z["cielo_px"]) if S is not None else None
    Rn = (0.85 * Ha + 0.15 * San) if S is not None else Ha
    Hbn = _igualar_difusa(_canal_fichero(siril, hb, info, "hb"), Ha, z["cielo_px"]) if hb else None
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
    elegir = list(paletas) if paletas else list(todas)
    cel = z["medidas"]["_celdas"]
    huella = _huella(crudo)
    grupo = "paleta"
    _limpiar_grupo(grupo)
    r = {"fuente": {"ha": ha or "R de la imagen", "oiii": oiii or "media de G y B de la imagen", "sii": sii, "hb": hb},
         "candidatos": [], "errores": []}
    n = 0
    for k in elegir:
        if k not in todas:
            r["errores"].append(f"{k}: paleta desconocida o sin SII ({', '.join(todas)})")
            continue
        n += 1
        nombre, fn = todas[k]
        t0 = time.perf_counter()
        try:
            q = np.clip(np.stack(fn()).astype(np.float32), 0, 1)
            rgb0 = _cielo_por_canal(q, cel)
            dom0 = 100.0 * (max(rgb0) - min(rgb0)) / max(float(np.mean(rgb0)), 1e-6)
            q = _neutralizar_cielo(q, rgb0).astype(np.float32)
            rgb = _cielo_por_canal(q, cel)
            dom = 100.0 * (max(rgb) - min(rgb)) / max(float(np.mean(rgb)), 1e-6)
            mo = z["obj_px"] if z["obj_px"].any() else np.ones(q.shape[1:], bool)
            Lo = float(_lum(q)[mo].mean())
            verde = 100.0 * float(np.maximum(q[1] - np.maximum(q[0], q[2]), 0)[mo].mean()) / max(Lo, 1e-6)
            m = {"dominante_cielo_pct": _r(dom, 1), "dominante_cielo_antes_pct": _r(dom0, 1), "verde_residual_pct": _r(verde, 1),
                 "sat_objeto": _r(float(_saturacion(q)[mo].mean()), 3), "separacion_tonos_grados": _r(_tonos(q, mo), 1),
                 **_recortes(q)}
            fal = []
            if dom >= dominante_max:
                fal.append(f"cielo teñido: dominante {m['dominante_cielo_pct']} % ≥ {dominante_max} %")
            if verde >= verde_max:
                fal.append(f"verde residual {m['verde_residual_pct']} % ≥ {verde_max} % (SCNR suave después)")
            res = q if info["top_down"] else q[:, ::-1, :]
            # 12 nov 2026 (Tarántula, mono): con una capa mono cargada y las rayas en ficheros, la paleta es RGB y no cabe
            # en la forma de la imagen cargada («cannot reshape»): se guarda con 3 canales.
            forma = crudo.shape if (crudo.ndim == 3 and crudo.shape[0] == 3) else (3,) + tuple(crudo.shape[-2:])
            res = _a_siril(res, crudo.dtype).reshape(forma)
            cid = _guardar_candidato(grupo, n, res, {"nombre": nombre, "comando": f"paleta {k}", "huella_base": huella, "metricas": m})
            r["candidatos"].append({"id": cid, "metodo": nombre, "metricas": m, "no_cumple": fal,
                                    "segundos": _r(time.perf_counter() - t0, 1)})
        except Exception as e:
            r["errores"].append(f"{nombre}: {e}")
    ok = [x for x in r["candidatos"] if not x["no_cumple"]]
    # Con Hβ (las cuatro rayas), la Natural es la que usa toda la señal y la de la mejor versión de IC 1396 (Rafael, 14 nov
    # 2026): se recomienda si cumple (o sólo falla por verde). Por separación de tonos ganaba siempre la SHO.
    nat = [x for x in r["candidatos"] if x["metodo"].startswith("Natural (")
           and all(f.startswith("verde residual") for f in x["no_cumple"])]
    if nat:
        mejor = nat[0]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: usa las cuatro rayas (el Hβ refuerza el turquesa donde el OIII es flojo) con el "
                       "cielo neutro; es la recomendada cuando hay Hβ. Las demás quedan en la galería: una paleta es una "
                       "convención y la elección es estética.")
    elif r["candidatos"]:
        mejor = max(ok or r["candidatos"], key=lambda x: x["metricas"]["separacion_tonos_grados"] or 0)
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: la que más separa los tonos ({mejor['metricas']['separacion_tonos_grados']}°) con el "
                       f"cielo neutro" + ("" if ok else " (NINGUNA cumple: ver no_cumple)") + ". Una paleta es una convención, "
                       "no el color real: la elección es estética; mírala en la galería.")
    r["leyenda"] = ("separacion_tonos_grados: variedad de tonos en el objeto (desviación circular del tono ponderada por "
                    "saturación; más = más zonas distinguibles). verde_residual_pct: verde por encima de rojo y azul en el objeto. "
                    "dominante_cielo_pct: el cielo debe quedar neutro (cada candidato ya lleva el cielo neutralizado por "
                    "canal; dominante_cielo_antes_pct es el tinte de las capas tal cual). La imagen NO ha cambiado: "
                    "aplicarCandidato(id).")
    _asegurar_restaurado(siril, crudo, huella, r)
    try:
        import multicapa
        aviso = multicapa.aviso_sin_usar([ha or info.get("fichero"), oiii, sii, hb])
        if aviso:
            r["aviso_masters"] = aviso + " (El RGB de banda ancha puede entrar después, para las estrellas.)"
    except Exception:
        pass
    _galeria(r, info, p, None, original=False)
    return r


# --- NL9: recombinar estrellas -------------------------------------------------------------------------------

def _leer_fichero(siril, ruta, info):
    """Lee un fichero con sirilpy y lo devuelve como float32 0–1 (canales, alto, ancho) en el orden de filas de Siril."""
    f = siril.load_image_from_file(str(ruta))
    d = np.asarray(f.data)
    if d.ndim == 3 and d.shape[0] not in (1, 3) and d.shape[-1] in (1, 3):
        d = np.moveaxis(d, -1, 0)
    d = d[np.newaxis] if d.ndim == 2 else d
    k = 65535.0 if d.dtype == np.uint16 else (255.0 if d.dtype == np.uint8 else 1.0)
    if d.dtype == np.uint16 and Path(str(ruta)).suffix.lower() in (".jpg", ".jpeg", ".png") and int(d.max()) <= 255:
        k = 255.0                           # Siril carga los JPG/PNG de 8 bits como USHORT con valores 0–255 (bitpix 8)
    d = d.astype(np.float32) / np.float32(k)
    td = getattr(f, "top_down", None)
    # FITS de SASpro: van de arriba abajo y lo dicen con ROWORDER = 'TOP-DOWN' (el autor, 16 nov 2026). Si la cabecera lo
    # dice y sirilpy no lo ha marcado, manda la cabecera (antes se veían volteados).
    try:
        cab = str(getattr(f, "header", "") or "")
        m = re.search(r"ROWORDER\s*=\s*'\s*(TOP-DOWN|BOTTOM-UP)", cab, re.I)
        if m:
            td = m.group(1).upper() == "TOP-DOWN"
    except Exception:
        pass
    if td is not None and bool(td) != bool(info["top_down"]):
        d = d[:, ::-1, :]
    return d


def _px_estrella(Lb):
    """Píxeles de estrella de la capa de estrellas: > mediana + 5σ (MAD); al menos el 0,5 % más brillante."""
    v = Lb.ravel()[::7]
    med = float(np.median(v))
    sig = 1.4826 * float(np.median(np.abs(v - med)))
    umbral = med + 5 * max(sig, 1e-6)
    m = Lb > umbral
    if m.mean() < 0.005:
        m = Lb >= np.percentile(v, 99.5)
    return m


def _mascara_nebulosa(a, contraste=2.0):
    """0 en el cielo, 1 en lo más brillante de la starless (p99,5), suavizada a 8 px y con la curva t^contraste (como en
    SetiAstroPilot: máscara de luminosidad oscurecida del vídeo de Seti Astro, 25 nov 2026)."""
    L = _suave(_lum(a).astype(np.float32), 8)
    c = float(_cielo(a)["cielo"])
    hi = float(np.percentile(L[::4, ::4], 99.5))
    return (np.clip((L - c) / max(hi - c, 1e-4), 0, 1) ** float(contraste)).astype(np.float32)


def recombinarEstrellas(siril, fichero, metodo="screen", factor=1.0, estirar_estrellas=None, gamma=1.0, color=1.0,
                        atenuar=0.0, dureza=1.0, sinteticas=False, forzar=False, tipo=None):
    """Paso 9 no lineal: une la starless cargada con la capa de estrellas de 'fichero' (screen o suma), con deshacer.
    atenuar (0–0,8): baja las estrellas que caen sobre nebulosa brillante (máscara de luminosidad de la starless); en
    SetiAstroPilot 0,5 dejó las de la nebulosa a la mitad de las del cielo oscuro sin perder ninguna (IC 1396).
    estirar_estrellas (capa lineal sobre starless estirada): true o "arcsinh", "racional" (curva racional acotada en la
    luminancia que conserva el color de cada estrella; dureza > 1 estrellas más compactas) o "comparar" (las tres variantes
    como candidatos, sin aplicar: aplicarCandidato). sinteticas: synthstar de Siril sobre la capa (estrellas redondas
    sintéticas en lugar de las deformadas por coma o seguimiento)."""
    info = H._info(siril)
    ruta = H._ruta(fichero)
    if not ruta.is_file():
        # La capa de estrellas es el starmask_*.fit que devuelve separarEstrellas (IC 405, 20 nov 2026: Qwen probó siete
        # nombres inventados seguidos).
        raise H.no_existe(ruta, "starmask_*")
    if metodo not in ("screen", "suma"):
        raise ValueError("metodo: screen o suma.")
    k = float(factor)
    if not 0 < k <= 2:
        raise ValueError("factor entre 0 y 2 (1 = estrellas tal cual; 0,5–0,6 para estrellas discretas).")
    crudo = _crudo(siril)
    a = _de_siril(crudo)
    b = _leer_fichero(siril, ruta, info)
    if b.shape[1:] != a.shape[1:]:
        raise RuntimeError(f"La capa de estrellas mide {b.shape[2]}×{b.shape[1]} y la imagen {a.shape[2]}×{a.shape[1]}.")
    if b.shape[0] != a.shape[0]:
        if b.shape[0] == 1:
            b = np.repeat(b, a.shape[0], axis=0)
        else:
            raise RuntimeError("La capa de estrellas es en color y la imagen cargada en blanco y negro.")
    La, Lb = _lum(a), _lum(b)
    # Una capa de estrellas tiene el fondo casi a 0. 15 nov 2026 (IC 1396): Qwen guardó la imagen cargada tras
    # separarEstrellas (la STARLESS del RGB) como «estrellas_RGB.fit» y la sumó a la paleta: aporte 36 %, fondo de 0,057 a
    # 0,141 y la imagen gris verdosa. Se para y dice dónde está la capa de estrellas.
    muestra_b = Lb.ravel()[::7]
    fondo_b = float(np.percentile(muestra_b, 20))
    if fondo_b > max(1e-4, 0.05 * float(np.percentile(muestra_b, 99.9))):
        raise RuntimeError(
            f"'{ruta.name}' no parece una capa de estrellas: su fondo (p20 {_r(fondo_b, 4)}) no está cerca de 0, como el de una "
            "imagen con nebulosa o una starless. La capa de estrellas es el fichero starmask_*.fit que devuelve separarEstrellas "
            "(campo «estrellas» de su resultado); tras separarEstrellas la imagen CARGADA es la starless.")
    star_lineal = float(np.median(Lb)) < 0.05 and float(np.percentile(Lb.ravel()[::7], 99)) < 0.05
    starless_estirada = not _lineal(a)
    r = {"metodo": metodo, "factor": k, "estrellas": str(ruta),
         "capa_estrellas": {"mediana": _r(float(np.median(Lb)), 5), "p99": _r(float(np.percentile(Lb.ravel()[::7], 99)), 4)}}
    b_ref = None
    if sinteticas:
        # 27 nov 2026 (Rafael): synthstar de Siril sobre la capa de estrellas (se pone un momento en Siril y se repone la
        # starless): cambia cada estrella que Siril detecta por una sintética redonda con su flujo y su color.
        try:
            b_ref = b                 # prueba real 27-nov: calibrar el estirado sobre la synthstar dejaba D=15 (vs 144) y
            _restaurar(siril, _a_siril(np.clip(b, 0, 1), crudo.dtype).reshape(crudo.shape))   # aporte 0,4 %: se calibra
            e0 = H._estrellas(siril)                                      # sobre la capa original y se aplica igual
            siril.cmd("synthstar")
            b = _de_siril(_crudo(siril)).reshape(b.shape)
            e1 = H._estrellas(siril)
            r["sinteticas"] = {"comando": "synthstar", "redondez_antes": e0.get("redondez_mediana"),
                               "redondez_despues": e1.get("redondez_mediana"), "fwhm_antes": e0.get("fwhm_px_mediana"),
                               "fwhm_despues": e1.get("fwhm_px_mediana")}
        finally:
            _restaurar(siril, crudo)
        Lb = _lum(b)
    mascara = _px_estrella(Lb)
    ref = (b_ref, _px_estrella(_lum(b_ref))) if b_ref is not None else None
    if not 0 <= float(atenuar) <= 0.8:
        raise ValueError("atenuar entre 0 y 0,8 (0 = todas las estrellas igual).")
    modo = str(estirar_estrellas).lower() if estirar_estrellas not in (None, False) else None
    if modo in ("false", "no", "0", ""):
        modo = None
    if modo in ("true", "1", "si", "sí"):
        modo = "arcsinh"
    if modo not in (None, "arcsinh", "racional", "comparar"):
        raise ValueError("estirar_estrellas: true/arcsinh, racional o comparar.")
    if star_lineal and starless_estirada and not modo:
        r.update(aplicado=False, aviso=(
            "La capa de estrellas parece lineal (mediana < 0,05 y p99 < 0,05) y la starless está estirada: juntarlas así "
            "da estrellas apagadas o «círculos enormes». Repite con estirar_estrellas: true (arcsinh hasta que el p90 de "
            "los píxeles de estrella sea ≈ 0,10), \"racional\" o \"comparar\", o estira la capa antes."))
        return r
    if not (star_lineal and starless_estirada):
        modo = None
        if metodo == "suma" and starless_estirada:
            r["aviso_suma"] = "La guía reserva la suma para capas lineales; con la starless estirada, mejor screen."

    def componer(estirado, dur, objetivo=0.10):
        bb, det = b, {}
        if estirado == "arcsinh":
            bb, det = _estirar_estrellas_arcsinh(b, mascara, objetivo=objetivo, ref=ref)
        elif estirado == "racional":
            bb, det = _estirar_estrellas_racional(b, mascara, dureza=dur, ref=ref)
        # Estrellas como las de PixInsight (15 nov 2026): gamma > 1 apaga halos y núcleos; color > 1 separa los canales de
        # la luminancia (las del RGB salían casi blancas). gamma 1,3 + color 2,5 se acercó al final de PI de IC 1396.
        if gamma != 1.0:
            bb = np.power(np.clip(bb, 0, 1), float(gamma)).astype(np.float32)
        if color != 1.0 and bb.shape[0] == 3:
            Lm = bb.mean(axis=0, keepdims=True)
            bb = np.clip(Lm + (bb - Lm) * float(color), 0, 1).astype(np.float32)
        if float(atenuar) > 0:
            bb = (bb * (1.0 - float(atenuar) * _mascara_nebulosa(a))[None]).astype(np.float32)
        if metodo == "screen":
            res = 1.0 - (1.0 - np.clip(a, 0, 1)) * (1.0 - np.clip(k * bb, 0, 1))
        else:
            res = a + k * bb
        return np.clip(res, 0, 1).astype(np.float32), det

    La = _lum(a)
    cel = _cielo(a)["_celdas"]
    fondo_a = np.mean(_cielo_por_canal(a, cel))
    rec0 = _recortes(a)

    def medir_rec(res):
        Lr = _lum(res)
        aporte = 100.0 * float((Lr - La).mean()) / max(float(Lr.mean()), 1e-9)
        fondo_r = np.mean(_cielo_por_canal(res, cel))
        rec1 = _recortes(res)
        m = {"aporte_estrellas_pct": _r(aporte, 2), "fondo_antes": _r(fondo_a, 5), "fondo_despues": _r(fondo_r, 5),
             "recortes_antes": rec0, "recortes_despues": rec1}
        if res.shape[0] == 3 and mascara.any():
            m["saturacion_estrellas"] = _r(float(_saturacion(res)[mascara].mean()), 3)
        # tamaño: píxeles donde las estrellas suben la luminancia más de 0,05 (halos gordos = más)
        m["area_estrellas_pct"] = _r(100.0 * float(((Lr - La) > 0.05).mean()), 3)
        # Cuántas de las estrellas detectadas en la capa se ven (suben ≥ 0,10): M31 (17 dic 2026) «faltan estrellas».
        if picos[0].size:
            m["visibles_pct"] = _r(_debil.visibles_pct(Lr - La, *picos), 1)
        avisos = []
        if aporte < 0.5:
            avisos.append(f"las estrellas aportan solo el {round(aporte, 2)} % (< 0,5 %): ¿capa vacía, lineal o factor bajo?")
        elif aporte < 2.0:      # 10 dic 2026 (M31): con < 2 % el final sale casi sin estrellas; no se recomienda
            avisos.append(f"las estrellas aportan solo el {round(aporte, 2)} % (< 2 %): final casi sin estrellas; sube factor")
        if fondo_r < fondo_a - 1e-5:
            avisos.append("el fondo baja tras recombinar: hay un error en otro sitio (no debería pasar)")
        if rec1["altos_pct"] - rec0["altos_pct"] > 0.05:
            avisos.append(f"recorte alto nuevo {_r(rec1['altos_pct'] - rec0['altos_pct'], 3)} % (núcleos de estrella a 1): baja factor")
        if avisos:
            m["avisos"] = avisos
        return m

    if gamma != 1.0 or color != 1.0:
        r["estrellas_ajuste"] = {"gamma": gamma, "color": color}
    if float(atenuar) > 0:
        r["atenuar"] = float(atenuar)
    tipo = tipo or _PLANITUD.get("tipo")
    campo = True     # 17-dic: Rafael, «como regla general» → más estrellas visibles en todos los tipos
    try:
        picos = _debil.picos_estrellas(Lb) if modo == "comparar" else (np.zeros(0, int), np.zeros(0, int))
    except Exception:
        picos = (np.zeros(0, int), np.zeros(0, int))
    if modo == "comparar":
        grupo = "recombinar"
        _limpiar_grupo(grupo)
        huella = _huella(crudo)
        r["candidatos"], r["errores"] = [], []
        variantes = [("arcsinh", 1.0, 0.10, "arcsinh (p90 de las estrellas ≈ 0,10)"),
                     ("racional", 1.0, 0.10, "racional, color conservado"),
                     ("racional", 1.4, 0.10, "racional, más compactas (dureza 1,4)")]
        if campo:   # todos los tipos: más estrellas visibles (M31 17-dic: con p90 0,07 se veía la mitad)
            variantes += [("arcsinh", 1.0, 0.15, "arcsinh (p90 ≈ 0,15, más estrellas)"),
                          ("arcsinh", 1.0, 0.25, "arcsinh (p90 ≈ 0,25, muchas más estrellas)"),
                          ("arcsinh", 1.0, 0.30, "arcsinh (p90 ≈ 0,30, todavía más estrellas)")]
        r["estrellas_detectadas"] = int(picos[0].size)
        for n, (est, dur, obj, nombre) in enumerate(variantes, 1):
            try:
                res, det = componer(est, dur, obj)
                m = medir_rec(res)
                cid = _guardar_candidato(grupo, n, _a_siril(res, crudo.dtype).reshape(crudo.shape),
                                         {"nombre": nombre, "comando": f"{metodo} ×{k:g}, {est}", "huella_base": huella,
                                          "metricas": m})
                r["candidatos"].append({"id": cid, "metodo": nombre, "estirado": det, "metricas": m})
            except Exception as e:
                r["errores"].append(f"{nombre}: {e}")
        c = [x for x in r["candidatos"] if not x["metricas"].get("avisos")] or r["candidatos"]
        if c:
            # Las estrellas con más color sin halos más grandes que las de arcsinh.
            area0 = r["candidatos"][0]["metricas"]["area_estrellas_pct"] if r["candidatos"] else 0
            buenos = [x for x in c if x["metricas"]["area_estrellas_pct"] <= area0 * 1.1 + 0.01] or c
            mejor = max(buenos, key=lambda x: x["metricas"].get("saturacion_estrellas") or 0)
            r["recomendado"] = mejor["id"]
            r["motivo"] = (f"{mejor['metodo']}: estrellas con más color ({mejor['metricas'].get('saturacion_estrellas')}) sin "
                           f"más área que las de arcsinh ({mejor['metricas']['area_estrellas_pct']} %).")
            obj_vis = _debil.objetivo_visibles(tipo)
            v0 = mejor["metricas"].get("visibles_pct")
            if campo and v0 is not None and not (obj_vis <= v0 <= _debil.VISIBLES_TOPE):
                alt, _ = _debil.elegir_visibles(c, lambda x: x["metricas"].get("visibles_pct"),
                                                lambda x: x["metricas"]["area_estrellas_pct"], obj_vis)
                if alt is not None and alt is not mejor:
                    r["recomendado"] = alt["id"]
                    r["motivo"] = (f"{alt['metodo']}: se ven el {alt['metricas'].get('visibles_pct')} % de las "
                                   f"{picos[0].size} estrellas detectadas (objetivo {obj_vis:g}–{_debil.VISIBLES_TOPE:g} %; "
                                   f"{mejor['metodo']} sólo el {mejor['metricas'].get('visibles_pct')} %). Mira la previa: "
                                   "sin halos ni núcleos quemados.")
        r["leyenda"] = ("aporte_estrellas_pct: luz que suman las estrellas. area_estrellas_pct: % de la imagen donde suben más "
                        "de 0,05 (halos gordos = más). saturacion_estrellas: color medio en las estrellas. visibles_pct: % de "
                        "las estrellas detectadas en la capa (picos > 8 σ) que suben ≥ 0,10 (objetivo 80–90 %). "
                        "La imagen NO ha cambiado: aplicarCandidato(id).")
        r["aplicado"] = False
        _galeria(r, info, _pantalla(crudo, info), "diferencia")
        return r
    res, det = componer(modo, float(dureza))
    if det:
        r["estirado_estrellas"] = det
    r.update(medir_rec(res))
    # 10 dic 2026: M31 con Qwen4 (SAS, 4 y 7 dic) recombinó con un 1,8 % de aporte y el final salió casi sin estrellas; las
    # HDR v1/v2 de Rafael dan un 8,3 y un 7,2 %. Se niega por debajo del 2 % (como en SetiAstroPilot).
    if r["aporte_estrellas_pct"] < 2.0 and not forzar:
        r.update(aplicado=False, aviso=(
            f"Las estrellas sólo aportan un {r['aporte_estrellas_pct']} % de la luz (< 2 %): el final saldrá casi sin estrellas "
            "(M31, 7 dic 2026: 1,8 % frente a 7–8 % en las versiones buenas de Rafael). La imagen no ha cambiado. Repite con "
            "estirar_estrellas: \"comparar\" y aplica el candidato con más aporte, sube factor (1,2–1,5) o estira más la capa. "
            "forzar: true sólo si el usuario pide expresamente estrellas tan discretas."))
        return r
    _poner(siril, _a_siril(res, crudo.dtype).reshape(crudo.shape),
           f"SirilAstroPilot: estrellas {metodo} x{k:g}")
    r.update(aplicado=True, nota="Hecho con deshacer. Mira con previa (y un recorte al 100 % en estrellas) y guarda con guardarImagen.")
    return r


# --- Reducción de estrellas (no lineal, con estrellas) ----------------------------------------------------------
# 27 nov 2026 (Rafael revisó los scripts de SyQon de Siril): Parallax trae reducción de estrellas. syqon-cli (SyQon
# Studio, ya instalado) la tiene en parallax-nano --reduction, así que no hace falta el script de Siril ni PyTorch. Junto a
# ella, una reducción morfológica propia (mínimo local dentro de una máscara suave de estrellas, como la transformación
# morfológica clásica), para comparar. Como el resto de *Candidatos, la imagen NO cambia: aplicarCandidato(id).

def _reduccion_morfologica(x, pasadas=1, k=4.0):
    """Erosión parcial (mitad hacia el mínimo 3×3) 'pasadas' veces, sólo dentro de la máscara de estrellas (paso alto > k σ,
    ampliada y suavizada). x: (canales, alto, ancho). Prueba real 27-nov: con el mínimo entero desaparecían las débiles
    (17 798 → 6 261 estrellas con 1 pasada); a mitad encoge sin borrarlas."""
    L = x.mean(axis=0)
    hp = L - _suave(L, 8)
    s = 1.4826 * float(np.median(np.abs(hp[::3, ::3] - np.median(hp[::3, ::3]))))
    m = (hp > k * max(s, 1e-9)).astype(np.float32)
    m = np.clip(_caja(m, 2) * 3.0, 0, 1)
    m = _suave(m, 2)
    e = x.copy()
    for _ in range(int(pasadas)):
        g = np.pad(e, ((0, 0), (1, 1), (1, 1)), mode="edge")
        mn = np.min(np.stack([g[:, 1 + dy:g.shape[1] - 1 + dy, 1 + dx:g.shape[2] - 1 + dx]
                              for dy in (-1, 0, 1) for dx in (-1, 0, 1)]), axis=0)
        e = 0.5 * (e + mn)
    return np.clip(x * (1 - m[None]) + e * m[None], 0, 1).astype(np.float32), m


def _filtro_ext(x, r, fn):
    """Mínimo o máximo en ventana cuadrada (2r+1), separable. x: (..., alto, ancho)."""
    for eje in (-2, -1):
        n = x.shape[eje]
        pad = [(0, 0)] * x.ndim
        pad[eje] = (r, r)
        g = np.pad(x, pad, mode="edge")
        sl = lambda k: tuple(slice(None) if d != x.ndim + eje else slice(k, k + n) for d in range(x.ndim))
        acc = g[sl(0)]
        for k in range(1, 2 * r + 1):
            acc = fn(acc, g[sl(k)])
        x = acc
    return x

def _contraer_estrellas(x, g=1.5, r=6):
    """Contracción de estrellas: fondo = apertura morfológica (mín. y luego máx. de radio r, quita lo más pequeño que r);
    estrella = x − fondo; cada estrella se lleva a pico·(s/pico)^g con su propio pico (máximo local), así el núcleo no
    cambia y las alas caen antes: un perfil gaussiano estrecha su FWHM en 1/√g sin que desaparezcan las débiles."""
    fondo = _filtro_ext(_filtro_ext(x, r, np.minimum), r, np.maximum)
    s = np.clip(x - fondo, 0, None)
    pico = _filtro_ext(s, r, np.maximum)
    q = fondo + pico * np.power(np.clip(s / np.maximum(pico, 1e-9), 0, 1), g)
    return np.clip(q, 0, 1).astype(np.float32)


def reducirEstrellasCandidatos(siril, syqon=(0.5, 1.0), contraccion=(1.5, 2.0), morfologica=(), tipo=None,
                               objeto_max=1.0):
    """No lineal, imagen estirada CON estrellas (o tras recombinar): compara reducir las estrellas con SyQon Parallax
    (si está) y con la contracción de perfiles propia (27-nov: la morfológica, sólo si se pide, subía la FWHM). Mide FWHM y número de estrellas de Siril, área de estrellas y cuánto
    cambia el objeto fuera de ellas. Mide también visibles_pct (de las estrellas detectadas, las que suben 0,10 sobre su
    fondo local) y no recomienda ninguna que baje del 80 % (regla de Rafael, 80–90 %; M31 de Opus en SASpro, 17 dic
    2026: la erosión bajó del 83,8 % a menos del 70 %). La imagen no cambia: aplicarCandidato(id)."""
    info = H._info(siril)
    crudo = _crudo(siril)
    p = _pantalla(crudo, info)
    if _lineal_final(p):
        raise RuntimeError("La imagen parece lineal: las estrellas se reducen sobre la imagen estirada (o al recombinar).")
    x = np.clip(_de_siril(crudo), 0, 1).astype(np.float32)
    x = x if x.ndim == 3 else x[None]
    huella = _huella(crudo)
    grupo = "reducir_estrellas"
    _limpiar_grupo(grupo)
    e0 = H._estrellas(siril)
    _, m_est = _reduccion_morfologica(x, 0)
    fuera = m_est < 0.05
    L0 = x.mean(axis=0)
    area0 = float((m_est > 0.5).mean())
    # fondo local sin estrellas (media de la caja de 15 px sólo con los píxeles fuera de la máscara)
    w_f = fuera.astype(np.float32)
    fondo_loc = _debil._caja(L0 * w_f, 7) / np.maximum(_debil._caja(w_f, 7), 1e-3)
    try:
        picos = _debil.picos_estrellas(L0 - fondo_loc)
    except Exception:
        picos = (np.zeros(0, int), np.zeros(0, int))
    objetivo_vis = _debil.VISIBLES_OBJETIVO[None]

    def visibles(L):
        v = _debil.visibles_pct(L - fondo_loc, *picos)
        return _r(v, 1) if v is not None else None

    r = {"antes": {"estrellas": e0.get("n"), "fwhm_px": e0.get("fwhm_px_mediana"), "area_estrellas_pct": _r(100 * area0, 2),
                   "visibles_pct": visibles(L0)},
         "candidatos": [], "errores": []}
    # Sobre la imagen entera la medida no es la de la capa de estrellas (sobre el disco brillante una estrella sube menos):
    # si ya sale por debajo del 80 %, el límite es no perder más de 3 puntos.
    v0 = r["antes"]["visibles_pct"]
    limite_vis = objetivo_vis if v0 is None or v0 >= objetivo_vis else round(v0 - 3.0, 1)
    if v0 is not None and v0 < objetivo_vis:
        r["aviso_visibles"] = (f"Antes de reducir ya se ven sólo el {v0} % de las estrellas (objetivo 80–90 %): mejor no "
                               "reducirlas; si faltan, recombina con un estirado de estrellas más fuerte.")
    trabajos = ([("contraccion", v) for v in (contraccion or ())] +
                [("morfologica", v) for v in (morfologica or ())])
    if syqon:
        if _syqon.hay("parallax-nano"):
            trabajos = [("syqon", v) for v in syqon] + trabajos
        else:
            r.setdefault("omitidos", []).append("SyQon Parallax (reducción): SyQon Studio no está instalado.")
    n = 0
    try:
        for tipo_r, v in trabajos:
            n += 1
            t0 = time.perf_counter()
            try:
                if tipo_r == "syqon":
                    sq = _syqon.reducir(x, aplicacion=float(v))
                    q, texto, nombre = np.clip(sq["salida"], 0, 1).astype(np.float32), sq["comando"], f"SyQon Parallax reducción {float(v):g}"
                elif tipo_r == "contraccion":
                    rr_ = int(np.clip(round(2 * (e0.get("fwhm_px_mediana") or 3.0)), 4, 12))
                    qc = _contraer_estrellas(x, float(v), rr_)
                    q = np.clip(x * (1 - m_est[None]) + qc * m_est[None], 0, 1).astype(np.float32)
                    texto = (f"contracción de perfiles propia: pico·(s/pico)^{float(v):g} sobre apertura de radio {rr_} px, "
                             "en máscara de estrellas")
                    nombre = f"contracción de estrellas {float(v):g}"
                else:
                    q, _ = _reduccion_morfologica(x, int(v))
                    texto = f"reducción morfológica propia: mínimo 3×3 ×{int(v)} en máscara de estrellas"
                    nombre = f"reducción morfológica ×{int(v)}"
                res = _a_siril(q if crudo.ndim == 3 else q[0], crudo.dtype).reshape(crudo.shape)
                _restaurar(siril, res)
                e1 = H._estrellas(siril)
                L1 = q.mean(axis=0)
                cambio = 100.0 * float(np.abs(L1[fuera] - L0[fuera]).mean()) / max(float(L0[fuera].mean()), 1e-9)
                met = {"estrellas": e1.get("n"), "fwhm_px": e1.get("fwhm_px_mediana"),
                       "brillo_estrellas_pct": _r(100.0 * float((L1 * m_est).sum()) / max(float((L0 * m_est).sum()), 1e-9), 1),
                       "objeto_cambio_pct": _r(cambio, 2), "visibles_pct": visibles(L1)}
                if e0.get("fwhm_px_mediana") and e1.get("fwhm_px_mediana"):
                    met["fwhm_cambio_pct"] = _r(100.0 * (e1["fwhm_px_mediana"] / e0["fwhm_px_mediana"] - 1), 1)
                fal = []
                if cambio > objeto_max:
                    fal.append(f"cambia el objeto fuera de las estrellas un {_r(cambio, 2)} % (> {objeto_max} %)")
                if e0.get("n") and e1.get("n") is not None and e1["n"] < 0.6 * e0["n"]:
                    fal.append(f"se pierden estrellas: {e1['n']} de {e0['n']} (las débiles desaparecen)")
                if met.get("fwhm_cambio_pct") is not None and met["fwhm_cambio_pct"] >= 0:
                    fal.append(f"no baja la FWHM ({met['fwhm_cambio_pct']} %)")
                if met["visibles_pct"] is not None and met["visibles_pct"] < limite_vis:
                    fal.append(f"deja visibles el {met['visibles_pct']} % de las estrellas (< {_r(limite_vis, 1):g} %): "
                               "faltarían estrellas")
                cid = _guardar_candidato(grupo, n, res, {"nombre": nombre, "comando": texto, "huella_base": huella,
                                                         "metricas": met, "limite_visibles": limite_vis})
                r["candidatos"].append({"id": cid, "metodo": nombre, "comando": texto, "metricas": met, "no_cumple": fal,
                                        "segundos": _r(time.perf_counter() - t0, 1)})
            except Exception as e:
                r["errores"].append(f"{tipo_r} {v}: {e}")
            finally:
                _restaurar(siril, crudo)
    finally:
        _restaurar(siril, crudo)
    ok = [c for c in r["candidatos"] if not c["no_cumple"] and c["metricas"].get("fwhm_cambio_pct") is not None]
    if ok:
        mejor = min(ok, key=lambda c: c["metricas"]["fwhm_cambio_pct"])
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: FWHM {r['antes']['fwhm_px']} → {mejor['metricas']['fwhm_px']} px "
                       f"({mejor['metricas']['fwhm_cambio_pct']} %), objeto fuera de estrellas {mejor['metricas']['objeto_cambio_pct']} %, "
                       f"visibles {r['antes']['visibles_pct']} → {mejor['metricas']['visibles_pct']} % (objetivo 80–90 %).")
    else:
        r["recomendado"] = None
        r["motivo"] = "Ninguno cumple o no se pudo medir la FWHM: deja las estrellas como están o baja el factor al recombinar."
        if any(any("visibles" in f for f in c["no_cumple"]) for c in r["candidatos"]):
            r["motivo"] += (f" Reducir deja menos del {_r(limite_vis, 1):g} % de las estrellas visibles (antes "
                            f"{r['antes']['visibles_pct']} %): si parecen gordas, recombina con otro estirado en vez de reducir.")
    r["leyenda"] = ("fwhm_px: mediana de Siril (menos = estrellas más pequeñas). brillo_estrellas_pct: brillo que queda "
                    "dentro de la máscara de estrellas. objeto_cambio_pct: cambio medio fuera de las estrellas (debe ser ~0). "
                    "visibles_pct: de las estrellas detectadas, las que suben 0,10 sobre su fondo local (objetivo 80–90 %). "
                    "La imagen NO ha cambiado: aplicarCandidato(id).")
    _asegurar_restaurado(siril, crudo, huella, r)
    _galeria(r, info, p, "diferencia")
    return r


def _estirar_estrellas_arcsinh(b, mascara, objetivo=0.10, ref=None):
    """arcsinh hasta que el p90 de los píxeles de estrella sea 'objetivo' (el estirado que ya había). ref = (capa, máscara)
    sobre la que se calibra la intensidad (la capa original cuando 'b' es la de synthstar)."""
    rb, rm = ref if ref is not None else (b, mascara)
    vals = rb[:, rm].mean(axis=0)
    lo, hi = 0.0, np.log(1e5)
    for _ in range(30):
        s = float(np.exp((lo + hi) / 2))
        p90 = float(np.percentile(np.arcsinh(s * vals) / np.arcsinh(s), 90))
        if p90 < objetivo:
            lo = np.log(s)
        else:
            hi = np.log(s)
    s = float(np.exp((lo + hi) / 2))
    q = (np.arcsinh(s * np.clip(b, 0, 1)) / np.arcsinh(s)).astype(np.float32)
    return q, {"arcsinh": _r(s, 1), "p90_estrellas": _r(float(np.percentile(_lum(q)[mascara], 90)), 3)}


def _estirar_estrellas_racional(b, mascara, objetivo=0.10, dureza=1.0, color=1.0, ref=None):
    """Estirado de la capa de estrellas lineal con una curva racional acotada, f(x) = ((1 + D)·x / (1 + D·x))^dureza
    (0 → 0, 1 → 1), aplicada a la luminancia; cada canal se multiplica por el mismo factor f(L)/L, así que el color de cada
    estrella (las proporciones entre canales) no cambia y los núcleos no se blanquean. D se busca para que el p90 de los
    píxeles de estrella quede en 'objetivo'; dureza > 1 baja los halos (estrellas más compactas). Idea pública inspirada en
    el planteamiento de VeraLux StarComposer (Riccardo Paterniti, GPL-3), del que NO se ha copiado código ni constantes
    (27 nov 2026)."""
    b = np.clip(np.asarray(b, dtype=np.float32), 0, 1)
    L = b.mean(axis=0)
    vals = np.clip(ref[0], 0, 1).mean(axis=0)[ref[1]] if ref is not None else L[mascara]
    d = float(dureza)

    def f(x, D):
        return np.power((1.0 + D) * x / (1.0 + D * x), d)
    lo, hi = np.log(1e-2), np.log(1e7)
    for _ in range(50):
        D = float(np.exp((lo + hi) / 2))
        if float(np.percentile(f(vals, D), 90)) < objetivo:
            lo = np.log(D)
        else:
            hi = np.log(D)
    D = float(np.exp((lo + hi) / 2))
    fl = f(L, D)
    q = b * (fl / np.maximum(L, 1e-7))[None]
    if color < 1.0 and b.shape[0] > 1:
        q = color * q + (1.0 - color) * f(b, D)
    m = q.max(axis=0)
    q = np.where(m[None] > 1.0, q / np.maximum(m, 1e-7)[None], q).astype(np.float32)
    return q, {"racional_D": _r(D, 2), "dureza": d, "p90_estrellas": _r(float(np.percentile(_lum(q)[mascara], 90)), 3)}


# --- NL10: exportar ------------------------------------------------------------------------------------------

def _libre(carpeta, base):
    """<base>_final, o _final_2, _final_3... si ya existe el .tif o el .jpg."""
    n = 1
    while True:
        nombre = f"{base}_final" + (f"_{n}" if n > 1 else "")
        if not any((carpeta / (nombre + e)).exists() for e in (".tif", ".tiff", ".jpg", ".jpeg")):
            return carpeta / nombre
        n += 1


# 10 dic 2026: M31 con Qwen4 (SAS, Strata) exportó con un 0,6–0,7 % de píxeles a 0 por canal (fondo bajado de más).
# Finales buenos: IC 1396 v19k ≤ 0,014 %, LBN 788 v18n ≤ 0,2 %, HDR v1/v2 de M31 0 %.
NEGROS_MAX_PCT = 0.3


def _negros_interior(p, margen=0.03):
    """% de píxeles a 0 por canal sin el 3 % de cada borde (los bordes sin datos de la alineación no cuentan)."""
    h, w = p.shape[-2:]
    m = int(margen * min(h, w))
    q = p[..., m:h - m, m:w - m] if m and h > 2 * m and w > 2 * m else p
    q = q if q.ndim == 3 else q[None]
    return [_r(100.0 * float((c <= 0.0).mean()), 3) for c in q]


def _control_planitud(p, forzar, tipo):
    """Cielo plano hasta las esquinas en galaxias y cúmulos (como SASpro): se niega UNA vez si una esquina o un borde se
    aparta del cielo más de 0,02; la segunda exporta con aviso_planitud. En nebulosas sólo avisa (los bordes suelen ser
    nebulosa real)."""
    tipo = tipo or _PLANITUD.get("tipo")
    try:
        pl = _debil.planitud(p, tope=PLANITUD_FINAL)
    except Exception:
        return None
    if pl["pasa"]:
        return None
    txt = pl["texto"]
    if any(pl["recorte_px"].values()):
        x0, y0, x1, y1 = _debil.rect_recorte(p.shape[-2:], pl["recorte_px"])
        txt += f" Recorte: comandoSiril crop {x0} {y0} {x1 - x0} {y1 - y0} (x y ancho alto, fila 0 arriba)."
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


def exportarFinal(siril, carpeta, nombre=None, calidad=95, forzar=False, tipo=None):
    """Paso 10 no lineal: TIFF 16 bits y JPG en 'carpeta' como <nombre>_final.tif/.jpg, sin sobrescribir. Exige el cielo
    entre 0,01 y 0,10 (fondo ajustado) salvo forzar; con un cometa, entre 0,01 y 0,13 (objetivo ~0,10, Rafael 28-nov).
    Con un cometa (tipo 'cometa' o .json de trayectoria junto al fichero) controla además cielo gris (> 0,13), recorte a
    0 por canal y coma quemada. Recorta el marco de los bordes (debil.marco_final, hasta 48 px por lado) si lo hay."""
    info = H._info(siril)
    p0 = H._pixeles(siril, info)
    meta_c = None
    try:
        if info.get("fichero"):
            fj = Path(info["fichero"]).with_suffix(".json")
            if fj.exists():
                meta_c = json.loads(fj.read_text(encoding="utf-8"))
                meta_c = meta_c if isinstance(meta_c, dict) and meta_c.get("nucleo_ref") else None
    except (OSError, ValueError):
        meta_c = None
    es_cometa = bool(meta_c or re.search(r"(?i)comet", str(tipo or "")))
    if not _lineal_final(p0):
        cielo = float(_cielo(p0[:, ::4, ::4])["cielo"])
        tope = 0.13 if es_cometa else 0.10
        if not forzar and not 0.01 <= cielo <= tope:
            raise RuntimeError(f"Cielo en {cielo:.3f} (fuera de 0,01–{tope:.2f}): ajusta el fondo antes de exportar con fondoCandidatos (cielo oscuro y neutro, 0,015–0,05; sin pasarle cielos) y repasa contraste y saturación. IC 405 (20 nov 2026): Qwen exportó con el cielo gris en Siril y la nebulosa apagada en PixInsight por saltarse ese paso. forzar: true sólo si el usuario quiere ese cielo.")
        negros = _negros_interior(p0[:, ::2, ::2])
        if not forzar and max(negros) > NEGROS_MAX_PCT:
            raise RuntimeError(
                f"Negros recortados: {', '.join(f'{c} {v:.2f} %' for c, v in zip('RGB', negros))} de píxeles a 0 (máx. "
                f"{NEGROS_MAX_PCT:g} %; cielo {cielo:.3f}). Se pierde el halo exterior y el polvo débil (M31, 7 dic 2026). "
                "Los píxeles a 0 no se recuperan subiendo el cielo: deshaz (deshacer, una vez por paso) hasta antes del "
                "último oscurecimiento (fondo, curva o contraste) y repite fondoCandidatos, o estira menos fuerte. forzar: true sólo si el usuario pide expresamente ese fondo.")
    aviso_pl = None if es_cometa or _lineal_final(p0) else _control_planitud(p0, forzar, tipo)
    dest = H._ruta(carpeta, "carpeta")
    base = str(nombre or Path(info["fichero"] or "imagen").stem)
    if not re.fullmatch(r"[\w .\-]+", base) or base.strip(". ") == "":
        raise ValueError("nombre: solo letras, números, espacios, _ . -")
    dest.mkdir(parents=True, exist_ok=True)
    raiz = _libre(dest, base)
    p = H._pixeles(siril, info)
    r = {"control": {**_recortes(p), "lineal": _lineal_final(p)}}
    import debil as _debil
    mf = {} if es_cometa or r["control"]["lineal"] else _debil.marco_final(p if info["top_down"] else p[:, ::-1, :])
    r.update(_aviso_marco(mf))
    if es_cometa and not r["control"]["lineal"]:
        import cometas as _cm
        r["control_cometa"] = _cm.control_final(p, meta_c, float(_cielo(p[:, ::4, ::4])["cielo"]))
    if r["control"]["lineal"]:
        r["aviso"] = "La imagen parece lineal: en TIFF/JPG se verá casi negra. ¿Falta estirar?"
    if aviso_pl:
        r["aviso_planitud"] = aviso_pl
    q = max(1, min(100, int(calidad)))
    t0 = time.perf_counter()
    # 15 nov 2026 (IC 1396): tras recombinarEstrellas con estirar_estrellas, savetif/savejpg escribieron una imagen negra
    # aunque los píxeles estaban bien (exportando de nuevo tras cargar el FITS guardado salía bien). Se guarda y se recarga
    # antes de exportar para que Siril parta de un estado limpio.
    tmp = H.DATOS / "trabajo" / "exportar_tmp"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    # 25 nov 2026: Siril guarda ahora .fits y quedaba un exportar_tmp.fit del 20 nov; se cargaba el .fit (el primero de la
    # lista) y TODAS las exportaciones desde entonces salían con aquella imagen vieja (Paleta8 y Natural9 de IC 1396, el
    # mismo JPG byte a byte). Sólo vale el fichero que acaba de escribirse.
    t_save = time.time() - 2
    siril.cmd("save", H._arg_cmd(tmp))
    nuevos = [Path(str(tmp) + e) for e in (".fit", ".fits", ".fts")
              if Path(str(tmp) + e).exists() and os.path.getmtime(str(tmp) + e) >= t_save]
    if not nuevos:
        raise RuntimeError(f"Siril no ha escrito {tmp}.fit(s) para exportar: mira registro.")
    hecho_tmp = max(nuevos, key=lambda f: os.path.getmtime(f))
    siril.cmd("load", H._arg_cmd(hecho_tmp))
    if mf.get("recorta"):
        # crop de Siril: x, y de la esquina superior izquierda como se ve en pantalla (rect medido en esa orientación).
        x0, y0, x1, y1 = mf["rect"]
        siril.cmd("crop", str(x0), str(y0), str(x1 - x0), str(y1 - y0))
    # Los datos ya están estirados (codificados para verse): se marcan como sRGB para que Siril no les aplique la curva
    # sRGB al guardar. IC 405 (20 nov 2026): el cielo en 0,054 salía a 0,26 en el JPG (gris) por esa conversión.
    try:
        siril.cmd("icc_assign", "sRGB")
    except Exception as e:
        r["aviso_icc"] = f"icc_assign sRGB falló ({str(e)[:120]}): el JPG puede salir más claro que la imagen."
    siril.cmd("savetif", H._arg_cmd(raiz))
    siril.cmd("savejpg", H._arg_cmd(raiz), str(q))
    H._pila_sigue(siril)
    hechos = []
    for e in (".tif", ".tiff", ".jpg", ".jpeg"):
        f = Path(str(raiz) + e)
        if f.exists():
            hechos.append({"fichero": str(f), "bytes": os.path.getsize(f)})
    if len(hechos) < 2:
        raise RuntimeError(f"Siril no ha escrito los dos ficheros ({[h['fichero'] for h in hechos]}): mira registro.")
    # Lemmon (27 nov 2026): Siril se quedaba con «exportar_tmp.fits» cargado y Rafael veía el temporal. Se carga el TIFF
    # final, que es lo que se entrega.
    try:
        tif = next(Path(h["fichero"]) for h in hechos if h["fichero"].lower().endswith((".tif", ".tiff")))
        siril.cmd("load", H._arg_cmd(tif))
        H._pila_sigue(siril)
        r["cargado"] = str(tif)
    except Exception as e:
        r["aviso_carga"] = f"no he podido cargar el TIFF final ({str(e)[:120]}): sigue cargado el temporal."
    r.update(ficheros=hechos, segundos=_r(time.perf_counter() - t0, 1), calidad_jpg=q,
             nota="TIFF de 16 bits y JPG con el perfil de color que tenga la imagen en Siril (para web, sRGB). "
                  "Guarda también la versión FITS 32 bits con guardarImagen si no lo has hecho.")
    return r


# --- Comparar finales ------------------------------------------------------------------------------------------

def compararFinales(siril, ficheros=None):
    """Mide la imagen cargada y/o varios ficheros ya estirados (finales de distintos programas o versiones) con los
    mismos criterios: cielo, ruido relativo, dominante del cielo, contraste local, saturación del objeto, recortes,
    % de estrellas y textura por escalas (grano, contraste medio y grande, suavidad). Solo lectura."""
    info = H._info(siril)
    if isinstance(ficheros, str):
        ficheros = [f.strip() for f in ficheros.split(";") if f.strip()]
    fuentes = [("(cargada)", None)] if not ficheros else []
    for f in ficheros or []:
        ruta = H._ruta(f)
        if not ruta.is_file():
            raise H.no_existe(ruta)
        fuentes.append((ruta.name, ruta))
    filas, errores = [], []
    for nombre, ruta in fuentes:
        try:
            p = _pantalla(_crudo(siril), info) if ruta is None else _leer_fichero(siril, ruta, info)
            z = _zonas(p)
            c = z["medidas"]
            L = _lum(p)
            dom = None
            if p.shape[0] == 3:
                rgb = _cielo_por_canal(p, c["_celdas"])
                dom = _r(100.0 * (max(rgb) - min(rgb)) / max(float(np.mean(rgb)), 1e-6), 2)
            obj = z["obj_px"]
            fila = {"imagen": nombre, "tam": [int(p.shape[2]), int(p.shape[1])], "lineal": bool(_lineal(p)),
                    "cielo": c["cielo"], "ruido_rel": c["ruido_rel"], "dominante_cielo_pct": dom,
                    "contraste_local_objeto": _r(_contraste_local(L, obj), 5),
                    "sat_objeto": _r(float(_saturacion(p)[obj].mean()), 3) if p.shape[0] == 3 and obj.any() else None,
                    "p99": c["p99"], "estrellas_pct": z["estrellas_pct"], **_recortes(p), **_textura(L, obj)}
            if fila["lineal"]:
                fila["aviso"] = "parece lineal: la comparación es para imágenes ya estiradas"
            filas.append(fila)
        except Exception as e:                              # un fichero ilegible no tumba la comparación
            errores.append(f"{nombre}: {e}")
    return {"filas": filas, "errores": errores,
            "leyenda": "cielo: nivel del fondo. ruido_rel: ruido/cielo. dominante_cielo_pct: diferencia entre canales en "
                       "el cielo. contraste_local_objeto: estructura de escala media en el objeto. grano: escala fina "
                       "relativa al objeto (menor = más limpio); suavidad = contraste_grande / grano (mayor = estructura "
                       "grande sin grano). Comparar imágenes a la misma escala (un drizzle ×2 cambia grano y contraste)."}


# --- NL5: efecto Orton (resplandor suave), 29 nov 2026 ----------------------------------------------------------------
# Rafael pidió el Orton glow. Núcleo en orton.py (igual en SetiAstroPilot); aquí, la comparación con las medidas y la
# galería de previas de siempre. Paso opcional: sobre la starless estirada, después del contraste y antes de saturar.

def ortonCandidatos(siril, modos=None, sigmas=None, fuerzas=None, detalle=None, tipo=None):
    """Efecto Orton (no lineal): compara pantalla, luz suave, superponer y multiplicar (Orton clásico) con una copia
    desenfocada de la imagen (sin estrellas), pesada por una puerta de luminancia para no tocar el cielo. Mide brillo
    del objeto, detalle fino conservado, relieve de escala grande, saturación ganada, cielo y recortes. La imagen no
    cambia: aplicarCandidato(id)."""
    info = H._info(siril)
    crudo = _crudo(siril)
    p = _pantalla(crudo, info)
    if _lineal_final(p):
        raise RuntimeError("La imagen parece lineal: el efecto Orton va después de estirar (y mejor sobre la starless).")
    tipo_s = str(tipo or "").lower()
    z = _zonas(p)
    cel = z["medidas"]["_celdas"]
    L0 = _lum(p)
    obj, cie = z["obj_px"], z["cielo_px"]
    color = p.shape[0] == 3

    def dom(q):
        if not color:
            return 0.0
        rgb = _cielo_por_canal(q, cel)
        return 100.0 * (max(rgb) - min(rgb)) / max(float(np.mean(rgb)), 1e-6)

    def sat(q):
        return float(_saturacion(q)[obj].mean()) if color and obj.any() else None

    s0 = sat(p)
    m0 = {"dominante_cielo_pct": _r(dom(p), 2), **_recortes(p)}
    prep = _orton.preparar(p, cielo_rgb=_cielo_por_canal(p, cel), estrellas=z["est_px"])
    lista = _orton.candidatos(info["alto"], info["ancho"], modos, sigmas, fuerzas, detalle)
    detalle_min = 0.92 if tipo_s == "galaxia" else 0.85
    huella = _huella(crudo)
    grupo = "orton"
    _limpiar_grupo(grupo)
    r = {"antes": {**m0, "sat_objeto": _r(s0, 4) if s0 is not None else None}, "candidatos": [], "errores": []}
    if tipo_s in ("cumulo", "cúmulo"):
        r["aviso"] = "En un cúmulo el Orton apenas aporta (no hay nebulosa que brille) y ensancha el halo de las estrellas."
    for n, (modo, sg, f, det) in enumerate(lista, 1):
        nombre = _orton.nombre(modo, sg, f, det)
        t0 = time.perf_counter()
        try:
            q = _orton.aplicar(prep, modo, sg, f, det)
            L1 = _lum(q)
            m = {k: _r(v, 3) for k, v in _orton.medir(L0, L1, obj, cie).items()}
            s1 = sat(q)
            m["sat_ganada_pct"] = _r(100.0 * (s1 / s0 - 1), 1) if s0 and s1 is not None else None
            m["dominante_cielo_pct"] = _r(dom(q), 2)
            m.update(_recortes(q))
            fal = _orton.no_cumple(m, m0, detalle_min=detalle_min)
            x = q if info["top_down"] else q[:, ::-1, :]
            res = _a_siril(x if x.shape[0] > 1 else x[0], crudo.dtype).reshape(crudo.shape)
            texto = f"orton modo={modo} sigma={sg} fuerza={f:g} detalle={det}"
            cid = _guardar_candidato(grupo, n, res, {"nombre": nombre, "comando": texto, "huella_base": huella, "metricas": m})
            r["candidatos"].append({"id": cid, "metodo": nombre, "comando": texto, "metricas": m, "no_cumple": fal,
                                    "segundos": _r(time.perf_counter() - t0, 1)})
        except Exception as e:
            r["errores"].append(f"{nombre}: {e}")
    mejor = _orton.elegir(r["candidatos"])
    if mejor:
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: relieve de escala grande × {mm.get('escala_grande_rel')}, detalle fino × "
                       f"{mm.get('detalle_fino_rel')}, brillo del objeto {mm.get('brillo_objeto_pct')} %, cielo sin cambios. "
                       "Es una sugerencia: el Orton es un realce estético; mira las previas de todos (y la de partida) y "
                       "elige a la vista, o no lo apliques.")
    else:
        r["recomendado"] = None
        r["motivo"] = "Ninguno da resplandor sin perder detalle, teñir el cielo o recortar (ver no_cumple): no aplicar Orton."
    r["leyenda"] = ("brillo_objeto_pct: mediana del objeto después/antes − 1. detalle_fino_rel: detalle de 1–4 px en el objeto "
                    "después/antes (≥ " + f"{detalle_min:g}" + "). escala_grande_rel: estructura de 32–256 px después/antes "
                    "(el resplandor y el relieve). sat_ganada_pct: saturación del objeto. cielo_sube_pct: nivel del cielo. "
                    "Mejor sobre la starless (las estrellas se recombinan después). La imagen NO ha cambiado: aplicarCandidato(id).")
    _asegurar_restaurado(siril, crudo, huella, r)
    _galeria(r, info, p, "diferencia")
    return r


# --- NL5: polvo, nebulosas oscuras e IFN, 30 nov 2026 -----------------------------------------------------------------
# Rafael eligió dos funciones de los cinco tutoriales de nebulosas oscuras (Naztronomy, The Space Koala, DeHaven, Adam
# Block). Núcleo en polvo.py (igual en SetiAstroPilot); aquí, la comparación con las medidas y la galería de siempre.
# Sobre la starless estirada: polvoContrasteCandidatos después de fondoCandidatos y antes de saturacionCandidatos;
# colorSelectivoCandidatos en el paso de color, después de saturacionCandidatos.

def _previa_gris(v, info, ruta, lado=800):
    """Miniatura en gris de un mapa 2-D (máscara 0–1 o mapa oscuro) con el mismo paso que _galeria."""
    paso = max(1, int(np.ceil(max(info["alto"], info["ancho"]) / lado)))
    return _jpg(np.clip(np.asarray(v, np.float32)[::paso, ::paso], 0, 1)[None], ruta)


def brazosDebilesCandidatos(siril, niveles=None, ruido_max=1.10):
    """Galaxias, NL tras el contraste del disco (sobre la starless): sube la señal débil de los brazos exteriores y del
    halo (justo sobre el cielo) sin tocar el cielo ni el disco brillante, con la luminancia apenas suavizada (no suma
    grano) y un contraste de escala media en la misma banda para el polvo de los brazos (debil.py, igual que en SASpro).
    Rafael (M31, 17 dic 2026): «faltaría estirar el polvo suave de los brazos». Niveles (fuerza, local): suave (0,30,
    0,25), medio (0,55, 0,40), fuerte (0,85, 0,55) y solo_subir (0,55, 0). La imagen no cambia: aplicarCandidato(id)."""
    info = H._info(siril)
    crudo = _crudo(siril)
    p = _pantalla(crudo, info)
    if _lineal_final(p):
        raise RuntimeError("La imagen parece lineal: los brazos débiles se realzan después de estirar (sobre la starless).")
    z = _zonas(p)
    L = _polvo.lum(p)
    cie = z["cielo_px"]
    cielo = float(np.median(L[cie])) if cie.any() else float(np.percentile(L, 10))
    ruido = _polvo.ruido_px(L, cie) if cie.any() else None
    if ruido is None:
        ruido = float(z["ruido"])
    banda = _debil.banda_debil(L, cielo, ruido, cie, z.get("obj_px"))
    huella = _huella(crudo)
    grupo = "debil"
    _limpiar_grupo(grupo)
    r = {"antes": {"cielo": _r(cielo, 4), "ruido": _r(ruido, 5), "banda": {k: _r(v, 4) for k, v in banda.items()}},
         "candidatos": [], "errores": []}
    tabla = dict(_debil.DEBIL_NIVELES)
    if niveles:
        tabla = {k: tabla[k] for k in niveles if k in tabla} or tabla
    for n, (k, v) in enumerate(tabla.items(), 1):
        nombre = f"Brazos débiles {k} (fuerza {v['fuerza']:g}, local {v['local']:g})"
        t0 = time.perf_counter()
        try:
            q = _debil.realce_debil(p, cielo, ruido, banda=banda, **v)
            m = {a: _r(b, 4) for a, b in _debil.medir_debil(p, q, cielo, ruido, banda).items()}
            fal = _debil.no_cumple_debil(m, ruido_max)
            x = q if info["top_down"] else q[:, ::-1, :]
            res = _a_siril(x if x.shape[0] > 1 else x[0], crudo.dtype).reshape(crudo.shape)
            texto = f"brazos_debiles {k} fuerza={v['fuerza']} local={v['local']}"
            cid = _guardar_candidato(grupo, n, res, {"nombre": nombre, "comando": texto, "huella_base": huella,
                                                     "metricas": m})
            r["candidatos"].append({"id": cid, "metodo": nombre, "comando": texto, "preset": dict(v), "metricas": m,
                                    "no_cumple": fal, "segundos": _r(time.perf_counter() - t0, 1)})
        except Exception as e:
            r["errores"].append(f"{nombre}: {e}")
    ok = [x for x in r["candidatos"] if not x["no_cumple"]]
    mejor = next((x for x in ok if "medio" in x["metodo"]), None) or max(
        [x for x in ok if x["preset"].get("local", 0) > 0] or ok,
        key=lambda x: x["metricas"].get("senal_debil_ganada_pct") or 0, default=None)
    if mejor:
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: señal débil +{mm.get('senal_debil_ganada_pct')} %, su contraste "
                       f"+{mm.get('contraste_debil_ganado_pct')} %, cielo {mm.get('cielo_cambio')}, ruido del cielo × "
                       f"{mm.get('ruido_cielo_rel')}, lo brillante {mm.get('brillante_cambio')}. Mira las previas (suave a "
                       "fuerte): es estética.")
    else:
        r["recomendado"] = None
        r["motivo"] = "Ninguno cumple (ver no_cumple): no aplicar."
    r["leyenda"] = ("senal_debil_ganada_pct: mediana sobre el cielo en la banda débil (de cielo + ini a cielo + fin y "
                    "decae con x0; límites de esta imagen: ruido del cielo suavizado y p10 del objeto), "
                    "después/antes − 1. contraste_debil_ganado_pct: p10–p90 del detalle de escala media en esa banda. "
                    "ruido_cielo_rel ≤ 1,10; cielo_cambio y brillante_cambio (p99,5) cerca de 0. La imagen NO ha "
                    "cambiado: aplicarCandidato(id).")
    _asegurar_restaurado(siril, crudo, huella, r)
    _galeria(r, info, p, "diferencia")
    return r


def polvoContrasteCandidatos(siril, metodos=None, clahe=True, tipo=None):
    """Contraste del polvo (no lineal, mejor sobre la starless): compara la curva en S limitada a un rango de luminancia
    (28–72 %, 30–82 % y el rango medido del polvo), «bajar el fondo y subir la nube», el realce del fondo débil, el de
    estructuras oscuras y un CLAHE suave (límite 2, rejilla 4). Mide el contraste ganado en el polvo, el ruido del cielo
    y del borde débil del polvo, el cielo, su croma y los recortes. La imagen no cambia: aplicarCandidato(id)."""
    info = H._info(siril)
    crudo = _crudo(siril)
    p = _pantalla(crudo, info)
    if _lineal_final(p):
        raise RuntimeError("La imagen parece lineal: el contraste del polvo va después de estirar (y mejor sobre la starless).")
    tipo_s = str(tipo or "").lower()
    z = _zonas(p)
    L = _polvo.lum(p)
    cie = z["cielo_px"]
    cielo = float(np.median(L[cie])) if cie.any() else float(np.percentile(L, 10))
    ruido = _polvo.ruido_px(L, cie) if cie.any() else None
    if ruido is None:
        ruido = float(z["ruido"])
    polvo = _polvo.zona_polvo(L, cielo, ruido, z["est_px"])
    nube = float(np.median(L[polvo])) if polvo.any() else cielo + 0.05
    huella = _huella(crudo)
    grupo = "polvo"
    _limpiar_grupo(grupo)
    r = {"antes": {"cielo": _r(cielo, 4), "ruido_cielo": _r(ruido, 5), "nube": _r(nube, 4),
                   "polvo_pct": _r(100.0 * float(polvo.mean()), 1)}, "candidatos": [], "errores": []}
    if tipo_s == "galaxia":
        r["aviso"] = "En galaxias solo tiene sentido para el IFN alrededor; el disco va con contrasteCandidatos."
    if not polvo.any():
        r["errores"].append("No encuentro polvo entre el cielo + 3 σ y el p95: la medida de contraste no sirve aquí.")

    def guardar(n, nombre, texto, q, m, fal, extra, t0):
        x = q if info["top_down"] else q[:, ::-1, :]
        res = _a_siril(x if x.shape[0] > 1 else x[0], crudo.dtype).reshape(crudo.shape)
        cid = _guardar_candidato(grupo, n, res, {"nombre": nombre, "comando": texto, "huella_base": huella, "metricas": m})
        c = {"id": cid, "metodo": nombre, "comando": texto, "metricas": m, "no_cumple": fal,
             "segundos": _r(time.perf_counter() - t0, 1)}
        if extra.get("rango"):
            c["rango"] = extra["rango"]
        if extra.get("mapa_oscuro") is not None:        # para ver si el mapa sigue estructuras o es ruido moteado
            D = extra["mapa_oscuro"]
            try:
                c["previa_mapa_oscuro"] = _previa_gris(D / max(float(np.percentile(D, 99.5)), 1e-6), info,
                                                       TRABAJO / f"{cid}_mapa_oscuro.jpg")
            except Exception as e:
                c["previa_error"] = str(e)[:120]
        r["candidatos"].append(c)

    def medir(q, extra):
        m = _polvo.medir_contraste(p, q, polvo, cie)
        if extra.get("moteado") is not None:
            m["moteado"] = extra["moteado"]
        m = {k: _r(v, 4) for k, v in m.items()}
        if extra.get("mapa_oscuro") is not None:
            m["mapa_en_cielo"] = _r(_polvo.mapa_en_cielo(extra["mapa_oscuro"], cie, polvo), 3)
        return m, _polvo.no_cumple_contraste(m)

    n = 0
    try:
        lista = _polvo.contraste_candidatos(metodos)
    except ValueError as e:
        r["errores"].append(str(e))
        lista = []
    for clave, nombre, prm in lista:
        n += 1
        t0 = time.perf_counter()
        try:
            q, extra = _polvo.aplicar_contraste(p, clave, prm, cielo, ruido, nube)
            m, fal = medir(q, extra)
            texto = f"polvo {clave} " + " ".join(f"{k}={v}" for k, v in prm.items())
            guardar(n, nombre, texto, q, m, fal, extra, t0)
        except Exception as e:
            r["errores"].append(f"{nombre}: {e}")
    if clahe:
        n += 1
        nombre = "CLAHE suave, límite 2, rejilla 4"
        t0 = time.perf_counter()
        try:
            try:
                siril.cmd("clahe", "2.0", "4")
                q = _pantalla(_crudo(siril), info)
            finally:
                _restaurar(siril, crudo)
            m, fal = medir(q, {})
            guardar(n, nombre, "clahe 2.0 4", q, m, fal, {}, t0)
        except Exception as e:
            r["errores"].append(f"{nombre}: {e}")
    mejor = _polvo.elegir_contraste(r["candidatos"])
    if mejor:
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: contraste del polvo +{mm.get('contraste_polvo_ganado_pct')} %, ruido del cielo × "
                       f"{mm.get('ruido_cielo_rel')} y del borde débil del polvo × {mm.get('ruido_borde_rel')}, sin recortes "
                       "nuevos. Mira las previas de todos (y la de partida; en estructuras oscuras, también su mapa) antes "
                       "de aplicar.")
    else:
        r["recomendado"] = None
        r["motivo"] = ("Ninguno sube el contraste del polvo ≥ 3 % sin subir el ruido, mover el cielo o recortar (ver "
                       "no_cumple): no aplicar, o mira las previas por si alguno compensa.")
    r["leyenda"] = ("contraste_polvo_ganado_pct: rango p10–p90 en celdas de 64 px del polvo (cielo + 3 σ a p95), después/antes "
                    "− 1 (≥ 3 % para recomendar). ruido_cielo_rel: ruido del cielo después/antes (≤ 1,25). ruido_borde_rel: "
                    "ruido en el 20 % más tenue del polvo (≤ 1,15 veces lo que sube el contraste). croma_cielo_rel ≤ 1,25. "
                    "moteado (estructuras oscuras): energía del mapa oscuro en < 4 px (> 0,5 = ruido). La imagen NO ha "
                    "cambiado: aplicarCandidato(id).")
    _asegurar_restaurado(siril, crudo, huella, r)
    _galeria(r, info, p, "diferencia")
    return r


def colorSelectivoCandidatos(siril, tonos=None, niveles=("suave", "medio"), ajustes=None, sombras=None, tipo=None):
    """Color por tono (no lineal, como Selective Color Correction): máscara por tono y croma en Lab (amarillo-pardo del
    polvo, rojo Hα, azul de reflexión…), limitada en sombras para no coger el fondo, y luminosidad, saturación y
    contraste dentro de ella. Mide lo que coge la máscara (y del cielo), croma ganado, giro de tono, croma del cielo y
    recortes. Cada candidato lleva la previa de su máscara. La imagen no cambia: aplicarCandidato(id)."""
    info = H._info(siril)
    crudo = _crudo(siril)
    p = _pantalla(crudo, info)
    if _lineal_final(p):
        raise RuntimeError("La imagen parece lineal: el color por tono va después de estirar (y mejor sobre la starless).")
    if p.shape[0] != 3:
        raise RuntimeError("El color por tono necesita una imagen en color.")
    tipo_s = str(tipo or "").lower()
    z = _zonas(p)
    cie = z["cielo_px"]
    lab = _polvo.a_lab(p)
    cielo_L = float(lab[0][cie].mean()) if cie.any() else float(np.percentile(lab[0], 10))
    del lab
    huella = _huella(crudo)
    grupo = "colorsel"
    _limpiar_grupo(grupo)
    r = {"antes": {"cielo_L": _r(cielo_L, 2), "sombras": _r(sombras if sombras is not None else cielo_L + 4, 2)},
         "candidatos": [], "errores": []}
    if tipo_s == "galaxia":
        r["aviso"] = "En galaxias solo para el IFN alrededor; el color del disco va con saturacionCandidatos."
    try:
        lista = _polvo.color_candidatos(tonos, niveles, ajustes)
    except (KeyError, ValueError) as e:
        r["errores"].append(f"tono o nivel desconocido: {e} (tonos: {', '.join(_polvo.TONOS)}; niveles: suave, medio)")
        lista = []
    for n, (nombre, ajs) in enumerate(lista, 1):
        t0 = time.perf_counter()
        try:
            q, mk = _polvo.aplicar_color(p, ajs, cielo_L, sombras)
            m = {k: _r(v, 3) for k, v in _polvo.medir_color(p, q, mk, cie).items()}
            fal = _polvo.no_cumple_color(m)
            x = q if info["top_down"] else q[:, ::-1, :]
            res = _a_siril(x, crudo.dtype).reshape(crudo.shape)
            texto = "color por tono " + "; ".join(f"{t} " + " ".join(f"{k}={v:g}" for k, v in a.items()) for t, a in ajs)
            cid = _guardar_candidato(grupo, n, res, {"nombre": nombre, "comando": texto, "huella_base": huella, "metricas": m})
            c = {"id": cid, "metodo": nombre, "comando": texto, "metricas": m, "no_cumple": fal,
                 "segundos": _r(time.perf_counter() - t0, 1)}
            try:
                c["previa_mascara"] = _previa_gris(mk, info, TRABAJO / f"{cid}_mascara.jpg")
            except Exception as e:
                c["previa_error"] = str(e)[:120]
            r["candidatos"].append(c)
        except Exception as e:
            r["errores"].append(f"{nombre}: {e}")
    mejor = _polvo.elegir_color(r["candidatos"])
    if mejor:
        mm = mejor["metricas"]
        r["recomendado"] = mejor["id"]
        r["motivo"] = (f"{mejor['metodo']}: croma +{mm.get('croma_mascara_pct')} % en su máscara ({mm.get('mascara_pct')} % de "
                       f"la imagen, {mm.get('mascara_en_cielo_pct')} % sobre el cielo), giro de tono {mm.get('giro_tono_grados')}°. "
                       "Es solo una sugerencia: el color es interpretación; mira las previas y sus máscaras (y la de partida) "
                       "y elige a la vista, o no lo apliques.")
    else:
        r["recomendado"] = None
        r["motivo"] = "Ninguno sube el color de su tono sin coger el fondo, girar el tono o recortar (ver no_cumple): no aplicar."
    r["leyenda"] = ("mascara_pct: % de la imagen con máscara > 0,5 (previa_mascara: la máscara en gris). mascara_en_cielo_pct: "
                    "máscara media en el cielo (≤ 5 %; si no, subir sombras, en L*). croma_mascara_pct: croma ganado dentro. "
                    "giro_tono_grados ≤ 10. croma_cielo_rel ≤ 1,10. La imagen NO ha cambiado: aplicarCandidato(id).")
    _asegurar_restaurado(siril, crudo, huella, r)
    _galeria(r, info, p, "diferencia")
    return r


def oiiiColorCandidatos(siril, oiii, azul=(0.05, 0.10, 0.15), cian=(0.10,), suavizar=3.0, topes=None, tipo=None):
    """Color del OIII con máscara de OIII (3 dic 2026, vídeo de Seti Astro de NGC 7000, 8:37–10:10): en la paleta YA
    estirada (la imagen cargada), la capa OIII estirada (fichero), suavizada y con el cielo a 0, hace de máscara; una
    curva por canal anclada en el cielo de ese canal (sin cambio por debajo, subida suave por encima) sube el azul +Δ en
    la mediana de la zona de OIII, y la variante cian sube además el verde la mitad. Mide el azul ganado, el giro de tono,
    el cambio del cielo, la fuga fuera de la máscara y los recortes; recomienda el mayor que no rompe los topes. En lineal
    se niega. La imagen no cambia: aplicarCandidato(id)."""
    import oiii_color as OC
    info = H._info(siril)
    crudo = _crudo(siril)
    p = _pantalla(crudo, info)
    if p.shape[0] != 3:
        raise RuntimeError("La imagen cargada tiene que ser la paleta en color (estirada); el OIII va en 'oiii' (fichero).")
    if not oiii:
        raise RuntimeError("Falta oiii: el fichero de la capa OIII estirada (mono, alineada con la paleta).")
    O = _canal_fichero(siril, oiii, info, "oiii")
    lin_p, lin_o = _lineal(p[:, ::8, ::8]), _lineal(O[None, ::8, ::8])
    if lin_p or lin_o:
        cual = " y ".join(x for x, s in (("la paleta", lin_p), ("el OIII", lin_o)) if s)
        raise RuntimeError(f"{cual[0].upper() + cual[1:]} está{'n' if lin_p and lin_o else ''} en lineal (mediana < 0,05). "
                           "El color del OIII va en no lineal, con la paleta y el OIII ya estirados (como en el vídeo): "
                           "estira primero.")
    if not 1.0 <= float(suavizar) <= 6.0:
        raise ValueError("suavizar entre 1 y 6 px (2–4 es lo normal).")
    z = _zonas(p)
    cie = z["cielo_px"]
    prep = OC.preparar(p, O, cie, float(suavizar))
    if float(prep["zona"].mean()) < OC.TOPES["zona_min_pct"] / 100.0:
        return {"aviso": f"El OIII casi no tiene zona brillante ({_r(100 * float(prep['zona'].mean()), 2)} % de la imagen): "
                         "no hace falta realzar su color.", "oiii": str(oiii)}
    huella = _huella(crudo)
    grupo = "oiiicolor"
    _limpiar_grupo(grupo)
    niv = prep["niveles"]
    r = {"oiii": str(oiii), "suavizar_px": float(suavizar),
         "mascara": {"cielo_oiii": _r(niv["cielo_oiii"], 4), "base": _r(niv["base"], 4), "p99": _r(niv["p99"], 4)},
         "anclas_cielo_rgb": [_r(v, 4) for v in prep["cielos"]],
         "medianas_zona_rgb": [_r(v, 4) if v is not None else None for v in prep["medianas"]],
         "candidatos": [], "errores": []}
    for n, (nombre, da, dg) in enumerate(OC.lista(azul, cian), 1):
        t0 = time.perf_counter()
        try:
            q = OC.hacer(p, prep, da, dg)
            m = {k: _r(v, 4) for k, v in OC.medir(p, q, prep, cie).items()}
            fal = OC.no_cumple(m, topes)
            x = q if info["top_down"] else q[:, ::-1, :]
            res = _a_siril(x, crudo.dtype).reshape(crudo.shape)
            texto = f"oiii color azul +{da:g} verde +{dg:g} suavizar {float(suavizar):g}"
            cid = _guardar_candidato(grupo, n, res, {"nombre": nombre, "comando": texto, "huella_base": huella, "metricas": m})
            r["candidatos"].append({"id": cid, "metodo": nombre, "comando": texto, "metricas": m, "no_cumple": fal,
                                    "d_azul": da, "d_verde": dg, "segundos": _r(time.perf_counter() - t0, 1)})
        except Exception as e:
            r["errores"].append(f"{nombre}: {e}")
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
    r["leyenda"] = OC.LEYENDA + " La imagen NO ha cambiado: aplicarCandidato(id)."
    if z.get("est_px") is not None and z["est_px"].mean() > 0.002:
        r["nota"] = "Mejor sobre la paleta sin estrellas: las estrellas brillantes en OIII también se azulan."
    _asegurar_restaurado(siril, crudo, huella, r)
    _galeria(r, info, p, "diferencia")
    return r


LISTA_PASOS = {
    "oiiiColorCandidatos": oiiiColorCandidatos,
    "reducirEstrellasCandidatos": reducirEstrellasCandidatos,
    "reducirRuidoCandidatos": reducirRuidoCandidatos,
    "estrellasCandidatos": estrellasCandidatos,
    "nitidezLineal": nitidezLineal,
    "saturacionCandidatos": saturacionCandidatos,
    "fondoCandidatos": fondoCandidatos,
    "contrasteCandidatos": contrasteCandidatos,
    "ortonCandidatos": ortonCandidatos,
    "brazosDebilesCandidatos": brazosDebilesCandidatos,
    "polvoContrasteCandidatos": polvoContrasteCandidatos,
    "colorSelectivoCandidatos": colorSelectivoCandidatos,
    "paletasCandidatos": paletasCandidatos,
    "recombinarEstrellas": recombinarEstrellas,
    "exportarFinal": exportarFinal,
    "recortarBordes": recortarBordes,
    "resolverAstrometria": resolverAstrometria,
    "gradienteCandidatos": gradienteCandidatos,
    "diagnosticoManchas": diagnosticoManchas,
    "aplicarCandidato": aplicarCandidato,
    "listaSPCC": listaSPCC,
    "calibrarColor": calibrarColor,
    "equilibrarColor": equilibrarColor,
    "separarEstrellas": separarEstrellas,
    "estirarCandidatos": estirarCandidatos,
    "quitarVerde": quitarVerde,
    "quitarPatron2px": quitarPatron2px,
    "compararFinales": compararFinales,
}


# --- Guardas de la entrega (20 nov 2026, como en SASpro: una pasada exportó sin recombinar las estrellas separadas y tras
# pedir fondoCandidatos sin aplicar ninguno). Envuelven las herramientas sin cambiarlas; viven mientras el puente está abierto.
_ENTREGA = {"estrellas_sueltas": False, "fondo_pendiente": False}

# --- Inyección obligatoria (21 nov 2026) ----------------------------------------------------------------------
# Con masters de banda estrecha alineados junto a un RGB de banda ancha, la guía pide inyectar Hα/OIII en el RGB
# (combinarCandidatos). Una pasada exportó el RGB solo tras la negativa de la paleta: exportarFinal lo impide salvo
# forzar. _INYECCION se marca al aplicar un candidato de combinación (o de paleta, si el usuario la pidió).
_INYECCION = {"hecha": False}
_NB_FILTRO = re.compile(r"(ha|o3|oiii|s2|sii|hb|dual|duo|tri|quad|lex|lultimate|nbz|alp|enhance)", re.I)


def _alineados_por_tipo():
    """(banda ancha, banda estrecha) entre los masters alineados (procedencia.json, por el filtro del nombre)."""
    try:
        al = json.loads((Path.home() / ".sirilastropilot" / "trabajo" / "procedencia.json").read_text(encoding="utf-8")).get("alineados") or []
    except Exception:
        return [], []
    ancha, estrecha = [], []
    for a in al:
        m = re.search(r"filter[-_]([a-z0-9]+)", str(a), re.I)
        if m:
            (estrecha if _NB_FILTRO.search(m.group(1)) else ancha).append(a)
    return ancha, estrecha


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



# --- Aviso de color (21 nov 2026, como en SASpro) ---------------------------------------------------------------
# IC 405 con RDNA-FAST: el final salió con R/G 4,67 cuando el lineal calibrado daba 2,77 (+69 %). Sin umbral por objeto:
# la referencia es el R/G del objeto en el lineal recién calibrado (menos el cielo). En las pasadas buenas el final quedó
# entre −15 % y +12 % del lineal. exportarFinal se niega una vez fuera de ±25 %; la segunda vez exporta con el aviso.
_COLOR_REF = {}          # {"rg", "forma", "negado", "aviso"}
_COLOR_TOL = 0.25
_ACTUAL = {}             # el objeto siril de la llamada en curso (las guardas de antes sólo reciben los argumentos)


def _rg_objeto(p, restar_cielo):
    """R/G mediano en la zona del objeto (sin estrellas); en el lineal, menos el cielo de cada canal. p ya reducida."""
    if p.shape[0] != 3:
        return None
    z = _zonas(p, 16)
    o = z["obj_px"]
    if o.sum() < 500:
        return None
    r, g = float(np.median(p[0][o])), float(np.median(p[1][o]))
    if restar_cielo:
        s = _cielo_por_canal(p, z["medidas"]["_celdas"])
        r, g = r - s[0], g - s[1]
    return r / g if g > 1e-6 and r > 0 else None


def _anotar_color_lineal(r, k):
    try:
        p = H._pixeles(_ACTUAL["siril"])
        q = p[:, ::4, ::4]
        if _lineal(q):
            rg = _rg_objeto(q, True)
            if rg:
                _COLOR_REF.clear()
                _COLOR_REF.update(rg=rg, forma=tuple(p.shape[1:]), negado=False)
    except Exception:
        pass                                     # sin referencia no hay aviso; nunca tumba la calibración


def _control_color(k):
    _COLOR_REF.pop("aviso", None)
    ref = _COLOR_REF.get("rg")
    if not ref:
        return
    try:
        p = H._pixeles(_ACTUAL["siril"])
    except Exception:
        return
    if tuple(p.shape[1:]) != _COLOR_REF.get("forma") or _lineal(p[:, ::8, ::8]):
        return
    rg = _rg_objeto(p[:, ::4, ::4], False)
    if rg is None:
        return
    x = rg / ref
    if abs(x - 1) <= _COLOR_TOL:
        return
    texto = (f"el R/G del objeto es {rg:.2f} y en el lineal calibrado era {ref:.2f} (×{x:.2f}, más de "
             f"±{int(_COLOR_TOL * 100)} %): ")
    texto += ("el final está más rojo de lo que dan los datos. Revisa la combinación (un candidato de combinarCandidatos con "
              "menos peso de Hα) o la saturación (saturacionCandidatos más suave)" if x > 1 else
              "el final ha perdido el color del objeto. Revisa la combinación (más peso de Hα) o la saturación")
    if not k.get("forzar") and not _COLOR_REF.get("negado"):
        _COLOR_REF["negado"] = True
        raise RuntimeError("Aviso de color: " + texto + ", y exporta después. Si el color es el buscado, exporta la MISMA "
                           "imagen otra vez (el aviso sólo frena una vez); no abras una versión anterior.")
    _COLOR_REF["aviso"] = "Aviso de color: " + texto + "."


def _guarda(nombre, antes=None, despues=None):
    import functools
    f = LISTA_PASOS[nombre]

    @functools.wraps(f)                          # el puente lee los parámetros con inspect.signature (sigue __wrapped__)
    def g(siril, *a, **k):
        _ACTUAL["siril"] = siril
        if antes:
            antes(k)
        r = f(siril, *a, **k)
        if despues:
            despues(r, k)
        return r
    LISTA_PASOS[nombre] = g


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


def _al_recombinar(r, k):
    if isinstance(r, dict) and r.get("aplicado") is False:
        return
    _ENTREGA.update(estrellas_sueltas=False, recombinada=time.time(), con_estrellas=set(), carpeta=None,
                    abierta_sin_estrellas=None)


def _al_guardar(fichero):
    """25 nov 2026 (Natural9 de IC 1396): tras el aviso de color, Qwen abrió NL_v5_ruido (anterior a recombinar las
    estrellas) y exportó esa: final sin estrellas. Se anotan las versiones guardadas tras recombinar."""
    if _ENTREGA.get("recombinada") and not _ENTREGA.get("abierta_sin_estrellas"):
        _ENTREGA.setdefault("con_estrellas", set()).add(Path(str(fichero)).stem.lower())
        _ENTREGA["carpeta"] = os.path.normcase(str(Path(str(fichero)).parent))


def _al_abrir(fichero):
    """Sólo cuenta una versión de la misma carpeta y anterior a la recombinación (otra imagen u otro proyecto no)."""
    _ENTREGA["abierta_sin_estrellas"] = None
    if not (_ENTREGA.get("recombinada") and _ENTREGA.get("carpeta")):
        return
    f = Path(str(fichero))
    try:
        vieja = os.path.getmtime(f) < _ENTREGA["recombinada"]
    except OSError:
        return
    if vieja and os.path.normcase(str(f.parent)) == _ENTREGA["carpeta"] and f.stem.lower() not in _ENTREGA["con_estrellas"]:
        _ENTREGA["abierta_sin_estrellas"] = f.name


def _antes_exportar(k):
    if _ENTREGA.get("abierta_sin_estrellas") and not k.get("forzar"):
        buenas = sorted(_ENTREGA.get("con_estrellas") or [])
        raise RuntimeError(f"Has abierto {_ENTREGA['abierta_sin_estrellas']}, una versión anterior a recombinarEstrellas: el "
                           "final saldría sin estrellas. " + (f"Abre la última guardada con estrellas ({buenas[-1]}) y "
                           "exporta esa. " if buenas else "Recombina las estrellas otra vez y exporta. ")
                           + "Un aviso de color no se arregla cambiando de versión: si el color es el buscado, exporta la "
                           "misma imagen otra vez (el aviso frena una sola vez). forzar: true sólo si el usuario pide una "
                           "versión sin estrellas.")
    try:
        _fuentes = [_ACTUAL["siril"].get_image_filename()]
    except Exception:
        _fuentes = None
    if _falta_inyeccion(_fuentes) and not k.get("forzar"):
        raise RuntimeError(_mensaje_falta_inyeccion("combinarCandidatos(ha=<fichero de la capa Hα estirada>, oiii=<fichero de la capa OIII estirada>), con la RGB estirada cargada"))
    if _ENTREGA["estrellas_sueltas"] and not k.get("forzar"):
        raise RuntimeError("Hay una capa de estrellas separada sin recombinar: estírala y únela a la starless con "
                           "recombinarEstrellas antes de exportar; si no, el final sale sin estrellas. forzar: true sólo si el "
                           "usuario pide una versión sin estrellas.")
    # 11 dic 2026 (M31 en SASpro, guía en inglés): se reabrió la starless guardada y se exportó sin que las marcas de arriba
    # lo vieran. Se mira la imagen: < 10 estrellas fuertes por megapíxel es una starless.
    if not k.get("forzar"):
        try:
            n = _estrellas_fuertes_mp(H._pixeles(_ACTUAL["siril"]))
        except Exception:
            n = None
        if n is not None and n < 10:
            raise RuntimeError(f"La imagen cargada está sin estrellas ({n:.1f} estrellas fuertes por megapíxel; un final con "
                               "estrellas da más de 150): exportarías la starless. Recombina la capa de estrellas con "
                               "recombinarEstrellas (o abre la última versión guardada con estrellas) y exporta esa. forzar: "
                               "true sólo si el usuario pide una versión sin estrellas.")
    _control_color(k)


def _despues_exportar(r, k):
    if _COLOR_REF.get("aviso") and isinstance(r, dict):
        r["aviso_color"] = _COLOR_REF.pop("aviso")
    if _ENTREGA["fondo_pendiente"] and isinstance(r, dict):
        r["aviso_fondo"] = ("Se comparó el fondo (fondoCandidatos) y no se aplicó ningún candidato: si el cielo no quedó como "
                            "querías, aplica el recomendado (aplicarCandidato) y exporta de nuevo.")


def _despues_aplicar(r, k):
    cid = str(k.get("id", ""))
    if cid.startswith("reducir_estrellas") and isinstance(r, dict):
        try:
            datos = json.loads((TRABAJO / f"{cid}.json").read_text(encoding="utf-8"))
            vis = (datos.get("metricas") or {}).get("visibles_pct")
            lim = datos.get("limite_visibles", _debil.VISIBLES_OBJETIVO[None])
        except Exception:
            vis = lim = None
        if vis is not None and lim is not None and vis < lim:
            r["aviso_estrellas"] = (f"Este candidato deja visibles sólo el {vis} % de las estrellas (objetivo 80–90 %, "
                                    "regla de Rafael): faltarán estrellas en el final. Dilo en el informe, o deshaz y "
                                    "elige otro.")
    if cid.startswith("fondo"):
        _ENTREGA["fondo_pendiente"] = False
    elif cid.startswith("estrellas"):
        _ENTREGA["estrellas_sueltas"] = True
    elif cid.startswith("recombinar"):
        _al_recombinar({}, k)
    elif cid.startswith(("combinacion", "paleta")):
        _INYECCION["hecha"] = True
        if cid.startswith("paleta"):
            # Una paleta cambia el color a propósito (la Natural es turquesa: R/G ~0,5 frente a 1,6 del RGB): el R/G del
            # lineal calibrado deja de ser referencia (Natural9 de IC 1396, 25 nov 2026: el aviso frenó la exportación).
            _COLOR_REF.clear()


_guarda("separarEstrellas", despues=lambda r, k: _ENTREGA.update(estrellas_sueltas=True))
_guarda("recombinarEstrellas", despues=_al_recombinar)
_guarda("fondoCandidatos", despues=lambda r, k: _ENTREGA.update(fondo_pendiente=True))
_guarda("aplicarCandidato", despues=_despues_aplicar)
_guarda("exportarFinal", antes=_antes_exportar, despues=_despues_exportar)
_guarda("calibrarColor", despues=_anotar_color_lineal)
_guarda("equilibrarColor", despues=_anotar_color_lineal)
