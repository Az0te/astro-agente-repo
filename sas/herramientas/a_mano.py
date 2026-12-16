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
            elif not any(x in " ".join(camino) for x in ("recientes", "Recent", "Historial", "History")):
                out.setdefault(_norm(t.rstrip(".…")), " > ".join(camino + [t.rstrip(".…")]))

    for w in app.topLevelWidgets():
        if isinstance(w, QMainWindow) and w.menuBar() is not None:
            for a in w.menuBar().actions():
                if a.menu() is not None:
                    recorrer(a.menu(), [a.text().replace("&", "").strip()])
    return out


# Títulos de la interfaz en español (SASpro 2.2.3, leídos del menú el 14 dic 2026)
ESPANOL = {
    "Automatic Background Extraction": ("ADBE",), "GraXpert": ("Eliminar gradiente (GraXpert)",),
    "Background Neutralization": ("Neutralización de fondo",), "Cosmic Clarity": ("Interfaz Cosmic Clarity",),
    "Remove Green (SCNR)": ("Eliminar verde (SCNR)",), "Hyperbolic Stretch": ("Estiramiento hiperbólico",),
    "Morphological Operations": ("Operaciones morfológicas",), "Saturation / Chroma Tool": ("Saturación / Croma",),
    "Selective Color Correction": ("Corrección de color selectiva",), "Curves Editor": ("Editor de curvas",),
    "Multiscale Decomposition": ("Descomposición multiescala",), "Texture and Clarity": ("Textura y claridad",),
    "Mask Creation": ("Crear máscara",), "RC Astro": ("Herramientas de RC-Astro",), "SyQon": ("Herramientas de SyQon",),
}


def _guardar_menus():
    """Copia del mapa de menús en ~/.setiastropilot/menus_saspro.json, para ver qué nombres tiene la interfaz."""
    try:
        import json
        from pathlib import Path
        d = Path(os.environ.get("SETIASTROPILOT_DATOS") or Path.home() / ".setiastropilot")
        if len(_MENUS) > 1 and d.is_dir():
            (d / "menus_saspro.json").write_text(json.dumps(_MENUS, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def ruta(ventana, *otros):
    """Ruta de menú de una ventana de SASpro por su título (en inglés, como en la ayuda, y en ESPANOL[ventana] el de la
    interfaz en español) o el título solo."""
    if not _MENUS:
        try:
            _MENUS.update(_leer_menus() or {"": ""})
            _guardar_menus()
        except Exception:
            _MENUS[""] = ""
    import re
    titulos = [ventana, *otros, *ESPANOL.get(ventana, ())]
    nombres = [_norm(t) for t in titulos] + [_norm(re.sub(r"\s*\(.*?\)", "", t)) for t in titulos]
    for n in nombres:
        if n in _MENUS:
            return _MENUS[n]
    # parecido: la entrada más cercana en largo («Cosmic Clarity», no «Cosmic Clarity Satellite»; 14 dic 2026)
    for n in nombres:
        cerca = [k for k in _MENUS if k and (k.startswith(n) or n.startswith(k)) and min(len(k), len(n)) >= 4]
        if cerca:
            return _MENUS[min(cerca, key=lambda k: abs(len(k) - len(n)))]
    return ventana


def _g(x, nd=2):
    return f"{float(x):.{nd}f}".rstrip("0").rstrip(".").replace(".", ",")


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
        extra = (f" a través de una máscara de luminancia ({ruta('Mask Creation')}, tipo luminancia), para que satures lo brillante "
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


# --- Gradiente, ruido, nitidez, estirado y estrellas (14 dic 2026, segunda tanda) -----------------------------------

def _abe(grado=2, muestras=None, rbf=False):
    m = f", {int(muestras)} muestras" if muestras else ""
    return (f"{ruta('Automatic Background Extraction')}: grado {int(grado)}{m}{' con RBF' if rbf else ''}, muestras sólo en "
            "el cielo (fuera del objeto) y modo restar (Subtract)")


def gradiente(c):
    pr, pre, m = c.get("proceso"), c.get("preset") or {}, str(c.get("metodo") or "")
    if pr == "abe":
        return (_abe(pre.get("degree", 2), pre.get("samples"), pre.get("rbf")) + ". Ajusta una superficie suave al cielo y "
                "la resta; un grado más alto sigue gradientes más curvos, pero si una muestra cae en nebulosa débil se la "
                "lleva.")
    if pr == "graxpert" and (pre.get("op") or "background") == "background":
        return (f"{ruta('GraXpert')}: Background Extraction, Smoothing {_g(pre.get('smoothing', 0.1))}. La IA modela el "
                "fondo y lo resta; más Smoothing da un fondo más liso (respeta más la nebulosa grande, deja más gradiente "
                "pequeño).")
    if pr in ("halo", "oscuras", "cielo.py"):
        extra = (f"; después, {ruta('Background Neutralization')} para el color del cielo" if "crominancia" in m else "")
        return (f"Ajuste propio (polinomio sobre el cielo{' fuera del halo del objeto' if 'halo' in m else ''}); a mano, lo "
                f"más parecido es {_abe(2)}{extra}. Quita el gradiente ancho; no toca la nebulosa si no hay muestras en ella.")
    return None


def ruido(c):
    pr, pre, m = c.get("proceso"), c.get("preset") or {}, str(c.get("metodo") or "")
    dos = ", dos pasadas seguidas" if "×2" in m else ""
    cielo = (f", sólo en el cielo: con una máscara ({ruta('Mask Creation')}) que tape el objeto" if "máscara" in m else "")
    if pr == "cosmic_clarity" and pre.get("ai_version") == "AI5":
        op = pre.get("ai5_denoise_mode", "normal")
        if op == "freq":
            v = (f"modo Frequency, fino {_g(pre.get('ai5_dn_fine_luma', 1.0))} y grueso "
                 f"{_g(pre.get('ai5_dn_coarse_luma', 1.0))}")
        elif op == "banding":
            v = "modo Banding (sólo bandas del sensor)"
        else:
            v = (f"modo {'Walking Noise' if op == 'walking' else 'Normal'}, luminancia "
                 f"{_g(pre.get('denoise_luma', 0.5))} y color {_g(pre.get('denoise_color', 0.5))}")
        return (f"{ruta('Cosmic Clarity')}: motor AI5 (Cosmic Clarity 5, con licencia), Denoise, {v}{dos}{cielo}. Quita "
                "grano con IA; pasado de 0,6 en lineal deja la nebulosa de plástico: compáralo al 100 %.")
    if pr == "cosmic_clarity":
        return (f"{ruta('Cosmic Clarity')}: modo Denoise, luminancia {_g(pre.get('denoise_luma', 0.5))} y color "
                f"{_g(pre.get('denoise_color', 0.5))}{dos}{cielo}. Quita grano con IA; cuanto más alto, más limpio pero "
                "también más plano el detalle fino: compáralo al 100 %.")
    if pr == "rc_nxt":
        return (f"{ruta('RC Astro')} > NoiseXTerminator (RC Astro): Denoise "
                f"{_g(pre.get('denoise', 0.5))}{dos}. Quita ruido con IA; cuanto más alto, más limpio pero más plano el "
                "detalle fino.")
    if pr == "graxpert":
        return (f"{ruta('GraXpert')}: Denoise, Strength {_g(pre.get('strength', 0.5))}. Quita ruido con IA; más fuerza, "
                "más liso.")
    if pr and pr.startswith("syqon"):
        return (f"{ruta('SyQon')} > Prism, modelo Essential, en lineal. Quita ruido con IA; cuanto más fuerte, más "
                "liso.")
    return None


def nitidez(c):
    pr, pre = c.get("proceso"), c.get("preset") or {}
    if pr == "cosmic_clarity" and pre.get("ai_version") == "AI5":
        cm = pre.get("stellar_correct_mode", "correct_sharpen")
        if cm == "correct_only":
            v = "sólo corrección (arregla la forma de las estrellas, como BXT Correct Only)"
        else:
            v = (f"estelar {_g(pre.get('stellar_amount', 0.5))} y no estelar {_g(pre.get('nonstellar_amount', 0.5))}"
                 + (", sin corrección" if cm == "sharpen_only" else ", con corrección"))
        return (f"{ruta('Cosmic Clarity')}: motor AI5 (Cosmic Clarity 5, con licencia), Sharpen, {v}. Afila con IA sin "
                "subir el ruido; más de 0,5 estrecha más las estrellas pero endurece la nebulosa.")
    if pr == "cosmic_clarity":
        return (f"{ruta('Cosmic Clarity')}: modo Sharpen, {pre.get('sharpening_mode', 'Both')} (estrellas y nebulosa), PSF "
                f"automática, estelar {_g(pre.get('stellar_amount', 0.5))} y no estelar "
                f"{_g(pre.get('nonstellar_amount', 0.5))}. Corrige con IA el desenfoque del seeing y la óptica; demasiado "
                "deja bordes duros y anillos en las estrellas.")
    if pr == "rc_bxt":
        if pre.get("correct_only"):
            qué = "Correct Only (sólo arregla la forma de las estrellas: coma, inclinación, desenfoque de bordes)"
        else:
            qué = (f"Sharpen Stars {_g(pre.get('stars', 0.25))}, Sharpen Nonstellar {_g(pre.get('nonstellar', 0))}, "
                   f"Adjust Halos {_g(pre.get('halos', 0))} (Stars encoge las estrellas; Nonstellar afila la nebulosa)")
        return (f"{ruta('RC Astro')} > BlurXTerminator (RC Astro), en lineal: "
                f"{qué}.")
    if pr == "syqon_parallax":
        return f"{ruta('SyQon')} > Parallax, en lineal: deconvolución con IA (afila estrellas y nebulosa)."
    return None


def estirado(c):
    pr, pre = c.get("proceso"), c.get("preset") or {}
    if pr == "stat_stretch":
        enl = pre.get("linked", True)
        return (f"{ruta('Statistical Stretch')}: Target median {_g(pre.get('target_median', 0.15))}, "
                f"{'Linked marcado' if enl else 'Linked sin marcar (cada canal por separado)'}. Lleva el fondo a ese "
                "brillo; enlazado conserva el color tal cual, por canal además quita la dominante del cielo.")
    if pr == "estirado_mtf":
        return (f"Lo más parecido a mano: {ruta('Statistical Stretch')} con Target median {_g(pre.get('mediana', 0.15))} y "
                "Linked marcado (la misma curva de medios tonos en R, G y B). Lleva el fondo a ese brillo sin cambiar el "
                "color.")
    if pr == "ghs":
        return (f"{ruta('Hyperbolic Stretch')}: α {_g(pre.get('alpha', 6))}, β {_g(pre.get('beta', 1.5))}, γ "
                f"{_g(pre.get('gamma', 1))}, SP {_g(pre.get('pivot', 0), 3)} (el nivel del cielo; doble clic en el fondo lo "
                f"pone), LP {_g(pre.get('lp', 0))}, HP {_g(pre.get('hp', 0))}. Estira sobre todo los tonos justo encima del "
                "cielo, que es donde está la nebulosa débil; α más alto estira más.")
    if pr == "ghs_fallo":
        return (f"{ruta('Hyperbolic Stretch')} varias veces seguidas, con el SP en el cielo cada vez, hasta que el fondo "
                f"llegue a {_g(pre.get('cielo', 0.1))} sin que el ruido pase del {int(round(float(pre.get('ruido', 0.15)) * 100))} % "
                f"del brillo del cielo ({'sólo la luminancia' if pre.get('modo') == 'luminancia' else 'la misma curva en R, G y B'}). "
                "Varias pasadas suaves estiran más limpio que una fuerte.")
    if pr == "hiperbolico":
        rod = f", y una rodilla desde {_g(pre['rodilla'])} para no quemar los núcleos" if pre.get("rodilla") else ""
        return (f"Estirado propio (no hay ventana igual); lo más parecido es {ruta('Hyperbolic Stretch')} sobre la "
                f"luminancia, con el SP en el cielo, hasta que el fondo llegue a {_g(pre.get('cielo', 0.1))}{rod}. Estira "
                "el brillo sin cambiar el color.")
    return None


_HBG = {0: "Extra Low", 1: "Low", 2: "Medium", 3: "High"}


def _halo_b_gon(nivel, lineal=False):
    return (f"{ruta('Halo-B-Gon')}: Reduction {int(nivel)} ({_HBG.get(int(nivel), '')}), Linear "
            f"{'marcado' if lineal else 'sin marcar'}, sobre la capa de sólo estrellas")


def estrellas(c):
    pr, pre = c.get("proceso"), c.get("preset") or {}
    if pr == "star_stretch":
        return (f"{ruta('Star Stretch')}: Stretch Amount {_g(pre.get('stretch_factor', 5))}, Color Boost "
                f"{_g(pre.get('color_boost', 1))}, sin SCNR, sobre la imagen de sólo estrellas. Más cantidad saca más "
                "estrellas débiles y agranda las brillantes.")
    if pr in ("asinh_propio", "asinh_halo"):
        t = (f"Estirado arcsinh propio hasta que las estrellas lleguen a {_g(pre.get('p90', 0.07))} (el 90 % de su brillo); "
             f"a mano, {ruta('Star Stretch')} subiendo Stretch Amount hasta ver las débiles sin que crezcan las brillantes")
        if pr == "asinh_halo":
            t += f"; después {_halo_b_gon(pre.get('red', 1))}"
        return t + "."
    if pr == "halo_b_gon_mascara":
        return (_halo_b_gon(pre.get("reduction", 1), pre.get("linear")) + ". Oscurece el halo difuso alrededor de las "
                "estrellas y deja el núcleo; un nivel más alto apaga también estrellas medianas.")
    if pr == "reducir_estrellas":
        partes = []
        if pre.get("cantidad"):
            partes.append(f"{ruta('Morphological Operations')}: Erosion, kernel 3, {int(pre.get('pasadas', 1))} "
                          f"iteración{'es' if int(pre.get('pasadas', 1)) > 1 else ''}, mezclado con la original al "
                          f"{int(round(float(pre['cantidad']) * 100))} %")
        if pre.get("gamma", 1) != 1:
            partes.append(f"{ruta('Pixel Math')}: elevar a la potencia {_g(pre['gamma'])} (apaga los halos y las estrellas "
                          "débiles; las brillantes casi no cambian)")
        if pre.get("color", 1) != 1:
            partes.append(f"saturación de las estrellas ×{_g(pre['color'])}")
        if not partes:
            return None
        aviso = (" La erosión encoge las estrellas; al 100 % o con dos iteraciones pueden salir anillos negros."
                 if pre.get("cantidad") else "")
        return "; ".join(partes) + ", sobre la capa de sólo estrellas." + aviso
    return None


def scnr(r):
    """quitarVerde no tiene candidatos: el texto sale de lo aplicado."""
    if not r.get("cantidad") or r.get("aplicado") is False:
        return None
    neutro = {"max": "Maximum", "min": "Minimum"}.get(r.get("modo"), "Average")
    return (f"{ruta('Remove Green (SCNR)')}: Target Green, Amount {_g(r['cantidad'])}, Neutral mode {neutro}, Preserve "
            "lightness marcado. Baja el verde sólo donde pasa de la media de rojo y azul; lo gris sigue gris.")


def separar(r):
    """separarEstrellas no tiene candidatos: el texto sale del motor usado (16 dic 2026)."""
    pr = str(r.get("proceso") or "")
    menu = ruta("Remove Stars", "Eliminar estrellas")
    if pr == "remove_stars" and r.get("darkstar"):
        ai5 = str(r["darkstar"]).startswith("AI5")
        return (f"{menu}: motor DarkStar, modo Unscreen, {'marcada la casilla de Cosmic Clarity 5 (AI5)' if ai5 else 'modelos AI4'}"
                ", mostrar estrellas extraídas. Deja la starless en la imagen y abre la de sólo estrellas."
                + (" AI5 deja el fondo y la nebulosa como estaban; AI4 en lineal sube el fondo." if ai5 else ""))
    if pr == "remove_stars":
        return (f"{menu}: motor StarNet, con «estirar temporalmente» marcado si la imagen es lineal. Deja algo más de "
                "halo en las estrellas brillantes que StarX o DarkStar AI5.")
    if pr == "rc_sxt":
        return ("StarXTerminator (RC Astro) sobre la imagen: genera estrellas aparte"
                + (", modo unscreen" if "pantalla" in str(r.get("estrellas")) else "") + ". Si es una capa de banda "
                "estrecha con malla de 2 px, quitar antes esa malla o quedan anillos.")
    if pr.startswith("syqon_cli"):
        return ("SyQon Studio > Axiom Mini sobre la imagen estirada (no lineal). Suaviza también el fondo: el detalle "
                "fino baja un 10–35 %.")
    if pr == "syqon_starless":
        return f"{menu}: motor SyQon Starless (necesita el modelo instalado en SASpro)."
    return None


POR_HERRAMIENTA = {"contrasteCandidatos": contraste, "saturacionCandidatos": saturacion,
                   "colorSelectivoCandidatos": color_tono, "colorCurvasCandidatos": curvas,
                   "gradienteCandidatos": gradiente, "ruidoCandidatos": ruido, "nitidezCandidatos": nitidez,
                   "deconvolucionCandidatos": nitidez, "estirarCandidatos": estirado, "estirarEstrellas": estrellas,
                   "halosCandidatos": estrellas, "reducirEstrellasCandidatos": estrellas}
SIN_CANDIDATOS = {"quitarVerde": scnr, "separarEstrellas": separar}


def anadir(nombre, r):
    """Pone r['a_mano'] con el texto del candidato recomendado (si lo hay y el modo está encendido)."""
    if not activo() or not isinstance(r, dict):
        return r
    if nombre in SIN_CANDIDATOS:
        try:
            t = SIN_CANDIDATOS[nombre](r)
        except Exception:
            t = None
        if t:
            r["a_mano"] = t
        return r
    f = POR_HERRAMIENTA.get(nombre)
    if f is None or not r.get("recomendado"):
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
    for nombre in (*POR_HERRAMIENTA, *SIN_CANDIDATOS):
        f = lista.get(nombre)
        if f is None or getattr(f, "_a_mano", False):
            continue

        @functools.wraps(f)
        def g(*a, _f=f, _n=nombre, **k):
            return anadir(_n, _f(*a, **k))
        g._a_mano = True
        lista[nombre] = g
