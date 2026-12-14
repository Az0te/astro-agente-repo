"""«A mano» (14 dic 2026, idea de Seti Astro): en el candidato recomendado, 2–3 líneas con la ventana de SASpro que hace
lo mismo, qué ajustar y con qué números, y qué significa. Sirve para aprender la herramienta, repetirlo a mano y los
dosieres. Sólo en el recomendado para no gastar contexto (~60–100 tokens); SETIASTROPILOT_A_MANO=0 lo apaga.

La ruta del menú se busca en la barra de menús de la SASpro abierta (está en el idioma de su interfaz); sin Qt (SASpro
falso) sale sólo el nombre de la ventana."""
import functools
import os

_MENUS = {}


def activo():
    return os.environ.get("SETIASTROPILOT_A_MANO", "1").strip().lower() not in ("0", "no", "false", "off")


def _norm(s):
    return "".join(ch for ch in str(s).replace("&", "").lower() if ch.isalnum())


def _leer_menus():
    """{texto normalizado: 'Menú > Sub > Acción'} de la ventana principal de SASpro. Vacío si no hay Qt."""
    try:
        from PyQt6.QtWidgets import QApplication, QMainWindow
    except Exception:
        return {}
    app = QApplication.instance()
    if app is None:
        return {}
    out = {}

    def recorrer(menu, camino):
        for a in menu.actions():
            t = a.text().replace("&", "").strip()
            if not t or a.isSeparator():
                continue
            sub = a.menu()
            if sub is not None:
                recorrer(sub, camino + [t])
            else:
                out.setdefault(_norm(t.rstrip(".…")), " > ".join(camino + [t.rstrip(".…")]))

    for w in app.topLevelWidgets():
        if isinstance(w, QMainWindow) and w.menuBar() is not None:
            for a in w.menuBar().actions():
                if a.menu() is not None:
                    recorrer(a.menu(), [a.text().replace("&", "").strip()])
    return out


def ruta(ventana):
    """Ruta de menú de una ventana de SASpro por su título (en inglés, como en la ayuda) o el título solo."""
    if not _MENUS:
        try:
            _MENUS.update(_leer_menus() or {"": ""})
        except Exception:
            _MENUS[""] = ""
    n = _norm(ventana)
    if n in _MENUS:
        return _MENUS[n]
    for k, v in _MENUS.items():
        if k and (k.startswith(n) or n.startswith(k)) and min(len(k), len(n)) >= 4:
            return v
    return ventana


def _g(x):
    return f"{float(x):.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _mlt(ganancias):
    gs = " / ".join(_g(g) for g in ganancias)
    return (f"{ruta('Multiscale Decomposition')}: {len(ganancias)} capas, base sigma 1, modo Linear; Gain de las capas 1–"
            f"{len(ganancias)}: {gs}; residuo 1. Capas 1–2 (1–4 px) son grano: bajarlas suaviza; capas 3–5 (4–32 px) son "
            "filamentos y nubes: subirlas da relieve. Sobre la starless o con máscara de estrellas (si no, anillos).")


def contraste(c):
    pr, pre = c.get("proceso"), c.get("preset") or {}
    if pr in ("mlt_suave", "mlt_fuerte"):
        import capas
        return _mlt(capas.MLT_SUAVE if pr == "mlt_suave" else capas.MLT_FUERTE)
    if pr == "multiescala":
        return _mlt((1.0, 1.2, 1.25, 1.15))
    if pr and pr.startswith("clahe"):
        mezcla = 25 if pr == "clahe_suave" else 50
        tes = {"clahe_128": "128 px", "clahe_180": "180 px", "clahe_256": "256 px",
               "clahe_180_sin_croma": "180 px"}.get(pr, "1/8 del lado de la imagen")
        return (f"{ruta('CLAHE')}: clip ≈ 2,5, tesela {tes}, mezcla (Blend) {mezcla} %. Ecualiza el contraste por "
                "zonas: sube el relieve del polvo y los filamentos; el grano que ya hay se queda igual (no lo limpia). Con más mezcla sube también el fondo.")
    if pr == "texture_clarity":
        partes = []
        if pre.get("clarity_amount"):
            partes.append(f"Clarity {_g(pre['clarity_amount'])} con radio {_g(pre.get('clarity_radius', 3))}")
        if pre.get("texture_amount"):
            partes.append(f"Texture {_g(pre['texture_amount'])} con radio {_g(pre.get('texture_radius', 1))}")
        return (f"{ruta('Texture and Clarity')}: " + ", ".join(partes) + "; el resto a 0, medios tonos 1. Clarity da "
                "contraste local sin halos (filtro bilateral) en los medios tonos; Texture realza el detalle fino de 1–2 px.")
    if pr == "ondiculas":
        return (f"Equivale a {ruta('Multiscale Decomposition')}: 4 capas, base sigma 1, Gain 1 / 1,15 / 1,3 / 1,15. "
                "Realza las estructuras de 2–16 px (filamentos) sin tocar el grano de 1–2 px.")
    if pr == "enfoque":
        return (f"Equivale a {ruta('Texture and Clarity')}: sólo Unsharp Mask 0,3 con radio 2 y umbral 0,005. Afila el "
                "detalle pequeño; por encima de 1 deja anillos en las estrellas.")
    if pr == "grande":
        f = pre.get("factor") or 1.5
        return (f"Equivale a {ruta('Multiscale Decomposition')}: 8 capas, Gain 1 en las capas 1–4 y {_g(f)} en las 5–8 "
                "(16–256 px). Da volumen a las nubes grandes sin tocar el detalle ni el grano.")
    return None


def saturacion(c):
    pr, pre = c.get("proceso"), c.get("preset") or {}
    k = float(pre.get("k") or 0)
    sat = ruta("Saturation / Chroma Tool")
    if pr in ("saturar_propio", "saturar_mascara"):
        extra = (" a través de una máscara de luminancia (Mask Creation, tipo luminancia), para que satures lo brillante "
                 "y no el cielo" if pr == "saturar_mascara" else ", con el cielo protegido (curva a 1 en el tono del fondo)")
        return (f"{sat}: modo croma, curva plana en ×{_g(1 + k)}{extra}. Sube el color sin cambiar el brillo; si el cielo "
                "coge color o salen manchas, baja el valor.")
    if pr == "saturar_tonos":
        return (f"{sat}: modo croma con curva por tono (rojo ×0,85, dorado ×1,3, azul ×1,35, escaladas por {_g(k)}). Da "
                "color a los tonos débiles sin quemar el rojo Hα.")
    if pr == "satchroma":
        return f"{sat}: los mismos puntos de la curva que este candidato (ver preset). Sube el croma sin cambiar el brillo."
    return None


_TONO_SAS = {"rojo": "Red", "amarillo_pardo": "Yellow", "verde": "Green", "cian": "Cyan", "azul": "Blue",
             "magenta": "Magenta"}


def color_tono(c):
    import polvo
    m = str(c.get("metodo") or "")
    tono = next((t for t in polvo.TONOS if t.replace("_", "-") in m), None)
    if not tono:
        return None
    nivel = "medio" if "medio" in m else "suave"
    a = polvo.AJUSTES[nivel]
    c0, ancho = polvo.TONOS[tono]
    return (f"{ruta('Selective Color Correction')}: preset {_TONO_SAS[tono]} (tono {c0}° ± {ancho}°), croma mínimo 0,05, "
            f"suavizado 10°, desenfoque 3 px, sombras 0,15; luminosidad +{_g(a['luminosidad'])} L*, saturación "
            f"+{int(a['saturacion'] * 100)} %, contraste +{int(a['contraste'] * 100)} %. Activa Show mask overlay para ver "
            "qué coge: sólo debe tocar ese color, no el fondo.")


def curvas(c):
    pre = c.get("preset") or {}
    partes = []
    if pre.get("rojo"):
        partes.append(f"canal R: punto de medios tonos {_g(pre['rojo'] * 100)} centésimas {'arriba' if pre['rojo'] > 0 else 'abajo'}")
    if pre.get("azul"):
        partes.append(f"canal B: {_g(abs(pre['azul']) * 100)} centésimas {'arriba' if pre['azul'] > 0 else 'abajo'}")
    if pre.get("s"):
        partes.append(f"luminancia: S suave (punto en ¼ {_g(pre['s'] * 100)} centésimas abajo y en ¾ arriba)")
    if not partes:
        return None
    return (f"{ruta('Curves Editor')}: " + "; ".join(partes) + ", con el negro y el cielo fijos (un punto en el nivel del "
            "cielo). Cálido = más rojo y menos azul en los medios tonos; la S da contraste sin mover el fondo.")


POR_HERRAMIENTA = {"contrasteCandidatos": contraste, "saturacionCandidatos": saturacion,
                   "colorSelectivoCandidatos": color_tono, "colorCurvasCandidatos": curvas}


def anadir(nombre, r):
    """Pone r['a_mano'] con el texto del candidato recomendado (si lo hay y el modo está encendido)."""
    f = POR_HERRAMIENTA.get(nombre)
    if f is None or not activo() or not isinstance(r, dict) or not r.get("recomendado"):
        return r
    c = next((x for x in r.get("candidatos") or [] if x.get("id") == r["recomendado"]), None)
    if c is None:
        return r
    try:
        t = f(c)
    except Exception:
        t = None
    if t:
        r["a_mano"] = t
    return r


def envolver(lista):
    """Envuelve en LISTA las herramientas de POR_HERRAMIENTA para añadir a_mano a su resultado."""
    for nombre in POR_HERRAMIENTA:
        f = lista.get(nombre)
        if f is None or getattr(f, "_a_mano", False):
            continue

        @functools.wraps(f)
        def g(*a, _f=f, _n=nombre, **k):
            return anadir(_n, _f(*a, **k))
        g._a_mano = True
        lista[nombre] = g
