"""Plancha de previas de una comparación (19 dic 2026).

Una sola imagen con la de partida y los N mejores candidatos, cada uno con su número, id, método, «RECOMENDADO» y sus
no_cumple, y en gradiente también el gradiente eliminado. Es lo que se manda al MODELO (Claude, Qwen…) en vez de una
imagen por previa: en M31, 13 680 tokens de previas → 2 773 (−80 %), con las mismas previas.

Las previas sueltas a tamaño completo siguen en disco y en el JSON (previa, previa_quita, previa_recorte) para el
dosier, para la galería del chat y para que el modelo pida una en detalle con verPrevia. La plancha es un fichero
aparte, junto a ellas (<grupo>_plancha.jpg).

Mismo fichero en sas/herramientas y en siril/herramientas: si cambias uno, copia el otro.
"""
from pathlib import Path

MAX_PLANCHA = 6
COLUMNAS = 4                    # huecos de imagen por fila
ANCHO_DOBLE = 294               # ancho de cada imagen si los candidatos llevan dos (resultado + lo que quita)
ANCHO_SIMPLE = 380              # si llevan una
ETIQUETA = 40


def orden(cs, recomendado=None):
    """Los mejores primero: el recomendado, luego por número de no_cumple; a igualdad, el orden de la herramienta.
    Igual que ordenCandidatos del MCP y _orden_candidatos del chat."""
    def clave(ic):
        i, c = ic
        rec = c.get("recomendado") is True or (recomendado is not None and c.get("id") == recomendado)
        nc = c.get("no_cumple") or []
        return (0 if rec else 1, len(nc) if isinstance(nc, list) else 1, i)
    return [c for _, c in sorted(enumerate(cs), key=clave)]


def _fuente(n, negrita=False):
    from PIL import ImageFont
    for nombre in (("arialbd.ttf", "DejaVuSans-Bold.ttf") if negrita else ("arial.ttf", "DejaVuSans.ttf")):
        for ruta in (Path(r"C:\Windows\Fonts") / nombre, Path("/usr/share/fonts/truetype/dejavu") / nombre, Path(nombre)):
            try:
                return ImageFont.truetype(str(ruta), n)
            except Exception:
                pass
    try:
        return ImageFont.load_default(size=n)
    except TypeError:
        return ImageFont.load_default()


def _existe(p):
    return isinstance(p, str) and p.lower().endswith((".jpg", ".jpeg")) and Path(p).is_file()


def hacer(r, destino, n=MAX_PLANCHA):
    """Pone r["plancha"] (ruta del JPG) y r["plancha_orden"] (ids en el orden de la plancha). Sin PIL o sin previas,
    no pone nada y el MCP y el chat mandan las previas sueltas como antes."""
    from PIL import Image, ImageDraw
    cs = [c for c in r.get("candidatos", []) if isinstance(c, dict) and c.get("id") and _existe(c.get("previa"))]
    if not cs:
        return r
    top = orden(cs, r.get("recomendado"))[:n]
    celdas = []
    o = r.get("original") if isinstance(r.get("original"), dict) else {}
    if _existe(o.get("previa")):
        celdas.append(("De partida", "imagen original", 0, False,
                       [p for p in (o.get("previa"), o.get("previa_recorte")) if _existe(p)]))
    for i, c in enumerate(top, 1):
        rec = c.get("recomendado") is True or c.get("id") == r.get("recomendado")
        nc = c.get("no_cumple") or []
        segunda = c.get("previa_quita") if _existe(c.get("previa_quita")) else c.get("previa_recorte")
        celdas.append((f"{i}. {c['id']}", str(c.get("metodo") or ""), len(nc) if isinstance(nc, list) else 1, rec,
                       [p for p in (c["previa"], segunda) if _existe(p)]))
    doble = any(len(x[4]) > 1 for x in celdas)
    tw = ANCHO_DOBLE if doble else ANCHO_SIMPLE
    with Image.open(celdas[0][4][0]) as im0:
        th = max(1, round(tw * im0.height / max(1, im0.width)))
    filas, fila, usados = [], [], 0
    for c in celdas:
        k = len(c[4])
        if fila and usados + k > COLUMNAS:
            filas.append(fila)
            fila, usados = [], 0
        fila.append(c)
        usados += k
    if fila:
        filas.append(fila)
    pad = 6
    W = COLUMNAS * tw + (COLUMNAS + 1) * pad
    H = len(filas) * (th + ETIQUETA + pad) + pad
    img = Image.new("RGB", (W, H), (18, 18, 22))
    dr = ImageDraw.Draw(img)
    f1, f2 = _fuente(15, True), _fuente(13)
    y = pad
    for fila in filas:
        x = pad
        for etq, met, nc, rec, rutas in fila:
            ancho = len(rutas) * tw + (len(rutas) - 1) * pad
            dr.text((x + 2, y + 1), etq + (" · RECOMENDADO" if rec else "") + (f"   x {nc} no_cumple" if nc else ""),
                    font=f1, fill=(255, 214, 90) if rec else (235, 235, 235))
            if dr.textlength(met, font=f2) > ancho - 4:
                while met and dr.textlength(met + "…", font=f2) > ancho - 4:
                    met = met[:-1]
                met += "…"
            dr.text((x + 2, y + 20), met, font=f2, fill=(170, 170, 180))
            for k, p in enumerate(rutas):
                with Image.open(p) as im:
                    im = im.convert("RGB")
                    im.thumbnail((tw, th), Image.LANCZOS)
                    img.paste(im, (x + k * (tw + pad), y + ETIQUETA))
            if rec:
                dr.rectangle([x - 3, y - 2, x + ancho + 2, y + ETIQUETA + th + 2], outline=(255, 214, 90), width=2)
            x += ancho + pad
        y += th + ETIQUETA + pad
    grupo = str(top[0]["id"]).rsplit("_", 1)[0]
    ruta = Path(destino) / f"{grupo}_plancha.jpg"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    img.save(ruta, quality=90)
    r["plancha"] = str(ruta)
    r["plancha_orden"] = [c["id"] for c in top]
    return r


def ver(ficheros):
    """verPrevia: devuelve JPG que ya existen (previa, previa_quita, previa_recorte, plancha… de un resultado) para que
    el modelo los mire en detalle. No crea ni toca nada."""
    if isinstance(ficheros, str):
        ficheros = [ficheros]
    out, faltan = {}, []
    for i, f in enumerate(list(ficheros or [])[:6], 1):
        if _existe(str(f)):
            out[f"previa_{i}"] = str(Path(str(f)))
        else:
            faltan.append(str(f))
    if not out:
        raise ValueError("Ninguno de esos ficheros es un JPG que exista. Usa las rutas previa, previa_quita o "
                         "previa_recorte del resultado de la comparación.")
    if faltan:
        out["no_encontrados"] = faltan
    return out
