# SetiAstroPilot — el registro de comandos de SASpro en vivo (listarComandos) y la ayuda de un proceso con la
# documentación oficial (ayudaProceso con explicar). 14 dic 2026.
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# listarComandos lee COMMAND_REGISTRY de setiastro.saspro.ops.commands (todos los comandos de la SASpro abierta, con
# sus parámetros), marca los que están en la lista blanca de procesoSAS (herramientas.PROCESOS) y, con comparar, lo
# coteja con la foto guardada en comandos_saspro.json para ver qué ha cambiado al actualizar SASpro.
# Sólo lee: no ejecuta ningún comando. guardar_referencia escribe comandos_saspro.json (en el repo).

import json
import re
import time
from pathlib import Path

import herramientas as H
import documentacion as D

AQUI = Path(__file__).resolve().parent
REFERENCIA = AQUI / "comandos_saspro.json"
FICHAS = AQUI.parent.parent / "guia" / "detalle" / "saspro-herramientas-manuales.md"
TEXTO_DOC = 3000          # caracteres de la página oficial en ayudaProceso(explicar=true)


# --- Registro ---------------------------------------------------------------------------------------------------------

def _modulo():
    from setiastro.saspro.ops import commands
    return commands


def _registro():
    """{id: CommandSpec} de la SASpro abierta."""
    c = _modulo()
    reg = getattr(c, "COMMAND_REGISTRY", None)
    if isinstance(reg, dict) and reg:
        return dict(reg)
    if hasattr(c, "list_commands"):                     # por si cambia el nombre del diccionario
        r = {}
        for s in c.list_commands():
            s = s if hasattr(s, "id") else c.get_spec(s)
            if s is not None:
                r[s.id] = s
        return r
    raise RuntimeError("Esta SASpro no expone el registro de comandos (ops/commands.py sin COMMAND_REGISTRY).")


def _alias():
    a = getattr(_modulo(), "ALIASES", None)
    return dict(a) if isinstance(a, dict) else {}


def _jsonable(v):
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    return str(v)


def _parametro(p):
    d = {"clave": getattr(p, "key", None), "tipo": getattr(p, "type", None), "defecto": _jsonable(getattr(p, "default", None))}
    for campo, clave in (("min", "min"), ("max", "max"), ("enum", "valores")):
        v = getattr(p, campo, None)
        if v is not None:
            d[clave] = _jsonable(v)
    if getattr(p, "optional", False):
        d["opcional"] = True
    desc = getattr(p, "desc", "") or getattr(p, "help", "")
    if desc:
        d["descripcion"] = str(desc)
    return d


def _ficha_comando(s, detalle=True):
    cid = s.id
    r = {"id": cid, "nombre": getattr(s, "name", "") or getattr(s, "title", ""), "grupo": getattr(s, "group", ""),
         "permitido": cid in H.PROCESOS}
    usos = [k for k, a in (("mono", "supports_mono"), ("rgb", "supports_rgb"), ("lineal", "supports_linear"),
                           ("no_lineal", "supports_nonlinear")) if getattr(s, a, True)]
    r["sirve_en"] = usos
    if detalle:
        r["parametros"] = [_parametro(p) for p in (getattr(s, "presets", None) or [])]
        sin_ventana = getattr(s, "headless_method", None) or getattr(s, "callable_name", None)
        r["sin_ventana"] = bool(sin_ventana) if hasattr(s, "headless_method") or hasattr(s, "callable_name") else None
        notas = getattr(s, "notes", "") or getattr(s, "summary", "")
        if notas:
            r["notas"] = str(notas)[:400]
        al = sorted(set(getattr(s, "aliases", None) or []) | {k for k, v in _alias().items() if v == cid})
        if al:
            r["alias"] = al
    else:
        r["n_parametros"] = len(getattr(s, "presets", None) or [])
    return r


def _foto():
    """Lo que se guarda y se compara: id → nombre, grupo y parámetros (sin descripciones, que cambian de redacción)."""
    foto = {}
    for cid, s in sorted(_registro().items()):
        f = _ficha_comando(s, detalle=True)
        foto[cid] = {"nombre": f["nombre"], "grupo": f["grupo"],
                     "parametros": {p["clave"]: {k: v for k, v in p.items() if k not in ("clave", "descripcion")}
                                    for p in f["parametros"]}}
    return foto


def _comparar(foto, ref):
    viejos, nuevos = ref.get("comandos", {}), foto
    r = {"referencia": {"version_saspro": ref.get("version_saspro"), "fecha": ref.get("fecha")},
         "nuevos": sorted(set(nuevos) - set(viejos)), "quitados": sorted(set(viejos) - set(nuevos)), "cambiados": {}}
    for cid in sorted(set(nuevos) & set(viejos)):
        a, b = viejos[cid].get("parametros", {}), nuevos[cid].get("parametros", {})
        c = {}
        if set(b) - set(a):
            c["parametros_nuevos"] = sorted(set(b) - set(a))
        if set(a) - set(b):
            c["parametros_quitados"] = sorted(set(a) - set(b))
        dif = {k: {"antes": a[k], "ahora": b[k]} for k in sorted(set(a) & set(b)) if a[k] != b[k]}
        if dif:
            c["parametros_cambiados"] = dif
        if viejos[cid].get("nombre") != nuevos[cid].get("nombre"):
            c["nombre"] = {"antes": viejos[cid].get("nombre"), "ahora": nuevos[cid].get("nombre")}
        if c:
            r["cambiados"][cid] = c
    return r


def _revisar_lista_blanca(registro, ref=None):
    """Ids de procesoSAS que esta SASpro no tiene como comando (y no hacemos nosotros), y ids de comando conocidos
    (lista blanca o referencia guardada) que el manifiesto cita en sus descripciones y ya no existen."""
    faltan = sorted(c for c in H.PROCESOS if c not in registro and c not in H.INTERNOS)
    conocidos = set(H.PROCESOS) | set((ref or {}).get("comandos", {}))
    citados = set()
    try:
        m = json.loads((AQUI / "manifiesto.json").read_text(encoding="utf-8"))
        for f in m.get("funciones", []):
            citados |= set(re.findall(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b", f.get("descripcion", ""))) & conocidos
    except (OSError, ValueError):
        pass
    alias = _alias()
    raros = sorted(c for c in citados if c not in registro and c not in alias and c not in H.INTERNOS)
    return {"permitidos_sin_comando": faltan, "citados_en_manifiesto_sin_comando": raros}


def listarComandos(ctx, grupo=None, buscar=None, solo_permitidos=False, detalle=False, comparar=False,
                   guardar_referencia=False):
    """Todos los comandos del registro de la SASpro abierta (COMMAND_REGISTRY), con sus parámetros y si procesoSAS
    los admite (permitido)."""
    reg = _registro()
    out = []
    for cid, s in sorted(reg.items()):
        if solo_permitidos and cid not in H.PROCESOS:
            continue
        if grupo and str(grupo).lower() not in str(getattr(s, "group", "")).lower():
            continue
        if buscar:
            t = f"{cid} {getattr(s, 'name', '')} {getattr(s, 'notes', '')}".lower()
            if str(buscar).lower() not in t:
                continue
        out.append(_ficha_comando(s, detalle=bool(detalle)))
    r = {"version_saspro": H._version_sas(), "total_registro": len(reg), "mostrados": len(out),
         "permitidos_en_registro": sum(1 for c in reg if c in H.PROCESOS),
         "procesos_propios": sorted(c for c in H.PROCESOS if c in H.INTERNOS and c not in reg),
         "comandos": out}
    if comparar or guardar_referencia:
        foto = _foto()
        if comparar:
            ref = None
            try:
                ref = json.loads(REFERENCIA.read_text(encoding="utf-8"))
                r["comparacion"] = _comparar(foto, ref)
            except (OSError, ValueError):
                r["comparacion"] = {"aviso": f"No hay referencia en {REFERENCIA.name}: guárdala con guardar_referencia=true."}
            r["comparacion"].update(_revisar_lista_blanca(reg, ref))
        if guardar_referencia:
            REFERENCIA.write_text(json.dumps({"version_saspro": H._version_sas(), "fecha": time.strftime("%Y-%m-%d"),
                                              "comandos": foto}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            r["referencia_guardada"] = str(REFERENCIA)
    if not detalle:
        r["nota"] = "detalle=true da los parámetros (tipo, defecto, mín., máx., valores). ayudaProceso(proceso, explicar=true) añade la documentación."
    return r


# --- Ayuda de un proceso con la documentación ---------------------------------------------------------------------------

def _ficha_propia(cid, pagina):
    """Sección «## <id>» (o de la página) de guia/detalle/saspro-herramientas-manuales.md, si existe."""
    try:
        t = FICHAS.read_text(encoding="utf-8")
    except OSError:
        return None
    for clave in [c for c in (cid, pagina) if c]:
        m = re.search(rf"^## {re.escape(clave)}\b.*?$(.*?)(?=^## |\Z)", t, re.M | re.S)
        if m:
            return (m.group(0).strip())[:4000]
    return None


def ayudaProceso(ctx, proceso=None, explicar=False, max_car=None):
    """Sin proceso: los procesos permitidos. Con proceso: sus parámetros. Con explicar: además la página de la
    documentación oficial de SASpro (resumida) y nuestra ficha didáctica, también para herramientas que no son
    comandos (multiscale_decomp, clahe, selective_color...)."""
    from setiastro.saspro.ops.commands import get_spec, normalize_cid
    if not proceso:
        r = {}
        for cid in sorted(H.PROCESOS):
            s = get_spec(cid)
            if s is not None:
                r[cid] = {"nombre": s.name, "grupo": s.group, "lineal": s.supports_linear,
                          "no_lineal": s.supports_nonlinear, "mono": s.supports_mono}
        return r
    try:
        cid = normalize_cid(proceso)
    except Exception:
        cid = str(proceso)
    s = get_spec(cid)
    if s is None and not explicar:
        if cid in H.INTERNOS:
            return {"id": cid, "permitido": True, "notas": (H.INTERNOS[cid].__doc__ or "").strip()}
        raise ValueError(f"Proceso desconocido: {proceso}. Para herramientas sin comando (Multiscale, CLAHE...) usa "
                         "explicar=true; listarComandos da todos los comandos.")
    r = {"id": s.id if s is not None else cid, "permitido": (s.id if s is not None else cid) in H.PROCESOS}
    if s is not None:
        r.update(nombre=s.name, notas=s.notes,
                 preset=[{"clave": p.key, "tipo": p.type, "defecto": p.default, "min": p.min, "max": p.max,
                          "valores": p.enum, "descripcion": p.desc} for p in s.presets],
                 ejemplos=list(getattr(s, "examples", None) or [])[:3])
        if not r["permitido"]:
            r["aviso"] = "No está en la lista blanca de procesoSAS: sólo informativo."
    elif cid in H.INTERNOS:
        r["notas"] = (H.INTERNOS[cid].__doc__ or "").strip()
    else:
        r["comando"] = None
        r["aviso"] = "No es un comando de SASpro: se usa desde su ventana (o con una herramienta nuestra, mira la ficha)."
    if explicar:
        pagina = D.pagina_de(r["id"], getattr(s, "name", None) if s is not None else None)
        if D.carpeta_docs() is None:
            r["documentacion"] = {"aviso": "No encuentro la carpeta de documentación de SASpro (setiastro/saspro/docs). "
                                            "Define SETIASTROPILOT_DOCS con su ruta. Sin red no se consulta la web."}
        elif pagina is None:
            r["documentacion"] = {"aviso": f"La documentación instalada no tiene página para {r['id']}."}
        else:
            d = D.leer(pagina, int(max_car or TEXTO_DOC))
            r["documentacion"] = {k: d[k] for k in ("pagina", "titulo", "resumen", "secciones", "texto", "recortado") if k in d}
        f = _ficha_propia(r["id"], pagina)
        if f:
            r["ficha"] = f
        if s is None and pagina is None and not f and cid not in H.INTERNOS:
            raise ValueError(f"No conozco {proceso}: ni comando, ni página de la documentación, ni ficha.")
    return r


LISTA_COMANDOS = {"listarComandos": listarComandos}
