# SetiAstroPilot — puente entre el servidor MCP y Seti Astro Suite Pro (SASpro).
# Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
#
# Mismo diseño que el puente de Siril (siril/puente/SirilAstroPilot.py), adaptado a SASpro:
# - SASpro ejecuta los scripts DENTRO de su proceso, en el hilo de la interfaz (Qt). El script lanzador
#   (SetiAstroPilot.py, en la carpeta de scripts de SASpro) llama a arrancar(ctx) y vuelve enseguida.
# - Un servidor TCP en 127.0.0.1 recibe las peticiones en hilos aparte y las deja en una cola.
# - Un QTimer en el hilo de la interfaz saca los trabajos de la cola y los ejecuta uno detrás de otro: todo lo que
#   toca documentos, vistas o ctx.run_command se hace en el hilo de Qt, como cuando el usuario pulsa un botón.
# - Cada petición lleva un token y el nombre de una herramienta: solo se ejecutan las de herramientas.LISTA.
#   No hay eval ni código libre.

import json
import os
import queue
import secrets
import socketserver
import sys
import threading
import time
import traceback
from pathlib import Path

VERSION = "0.1.0"
AQUI = Path(__file__).resolve().parent
CARPETA_H = AQUI.parent / "herramientas"
if str(CARPETA_H) not in sys.path:
    sys.path.insert(0, str(CARPETA_H))

# Puente relanzado en el mismo SASpro (arranque_mcp.py carga este fichero de nuevo): las herramientas de la vez anterior
# siguen en sys.modules y «import herramientas» daba el código viejo, sin recargar porque el sello ya era el de los
# ficheros nuevos (19 dic 2026: los arreglos de gradiente no se veían tras reiniciar el puente). Se descartan antes.
for _n, _m in list(sys.modules.items()):
    if _n != "chat" and str(getattr(_m, "__file__", "") or "").lower().startswith(str(CARPETA_H.resolve()).lower()):
        del sys.modules[_n]

import herramientas as H  # noqa: E402  (después de ajustar sys.path)

DATOS = Path(os.environ.get("SETIASTROPILOT_DATOS") or Path.home() / ".setiastropilot")   # otra en las pruebas
PUERTO = int(os.environ.get("SETIASTROPILOT_PUERTO", "48733"))
HIST_MAX = 50
AJUSTES = DATOS / "puente_ajustes.json"     # {"pedir_permiso": true} (o SETIASTROPILOT_PEDIR_PERMISO=1)
ATRIBUTO_APP = "_setiastropilot_puente"     # el puente vivo se guarda en la ventana principal de SASpro


# Registro local (5 dic 2026): <repo>/registro/registro_trazas.py, fuera de git. Si no está, el puente no registra.
class _SinRegistro:
    aviso = None

    def registrar(self, *a, **k):
        pass

    def cerrar_sesion(self, *a, **k):
        return {"cerrada": None, "nota": "sin registro local"}

    def sesion_abierta(self):
        return None

    def detener(self):
        return None


def _registro_local(fuente, programa, carpeta_prog):
    try:
        import importlib.util as ilu
        f = carpeta_prog.parent / "registro" / "registro_trazas.py"
        if not f.is_file():
            return _SinRegistro()
        spec = ilu.spec_from_file_location("astropilot_registro_trazas", f)
        mod = ilu.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.RegistroTrazas(fuente, programa, carpeta_prog.parent, VERSION,
                                  manifiesto=carpeta_prog / "herramientas" / "manifiesto.json")
    except Exception as e:                       # el registro nunca impide arrancar el puente
        r = _SinRegistro()
        r.aviso = f"registro local desactivado: {type(e).__name__}: {e}"
        return r


def preparar_datos() -> str:
    DATOS.mkdir(exist_ok=True)
    (DATOS / "previas").mkdir(exist_ok=True)
    (DATOS / "trabajo").mkdir(exist_ok=True)
    rt = DATOS / "token"
    if not rt.exists():
        rt.write_text(secrets.token_hex(24), encoding="utf-8")
    return rt.read_text(encoding="utf-8").strip()


def a_json(o):
    """numpy y otros tipos raros a algo serializable."""
    if hasattr(o, "item"):
        try:
            return o.item()
        except Exception:
            pass
    if hasattr(o, "tolist"):
        return o.tolist()
    return str(o)


def _resumen(r, n=1500):
    try:
        t = json.dumps(r, default=a_json, ensure_ascii=False)
    except Exception:
        t = str(r)
    return t if len(t) <= n else t[:n] + "…"


# Respuestas guardadas (19 dic 2026): si el cliente se cierra con una herramienta larga en marcha (Claude Desktop
# reiniciado, el script de prueba del MCP), la respuesta se perdía. Ahora cada una se guarda en <DATOS>/respuestas/<id>.json
# (las 40 últimas) y __recoger(id) la devuelve, o dice si sigue en marcha o en cola.
RESPUESTAS_MAX = 40


def guardar_respuesta(d):
    try:
        if not d.get("id"):
            return
        carpeta = DATOS / "respuestas"
        carpeta.mkdir(parents=True, exist_ok=True)
        (carpeta / f"{d['id']}.json").write_text(json.dumps(d, default=a_json, ensure_ascii=False), encoding="utf-8")
        viejas = sorted(carpeta.glob("*.json"), key=lambda f: f.stat().st_mtime)[:-RESPUESTAS_MAX]
        for f in viejas:
            f.unlink(missing_ok=True)
    except Exception as e:
        print(f"[respuestas] no se pudo guardar: {e}", flush=True)


def recoger_respuesta(id_, actual, cola):
    id_ = str(id_ or "")
    if not id_ or "/" in id_ or "\\" in id_ or ".." in id_:
        return {"encontrado": False}
    f = DATOS / "respuestas" / f"{id_}.json"
    if f.exists():
        return {"encontrado": True, "respuesta": json.loads(f.read_text(encoding="utf-8"))}
    if actual is not None and actual.id == id_:
        return {"encontrado": False, "en_marcha": True, "herramienta": actual.nombre,
                "desde_s": round(time.time() - actual.inicio, 1)}
    if any(getattr(t, "id", None) == id_ for t in list(cola.queue)):
        return {"encontrado": False, "en_cola": True}
    return {"encontrado": False}


class Trabajo:
    def __init__(self, id_, nombre, args):
        self.id = id_
        self.nombre = nombre
        self.args = args or {}
        self.inicio = None
        self.hecho = threading.Event()
        self.respuesta = None


# Parámetros que son enumeraciones: minúsculas, sin acentos y con «_» por espacios (igual que en Siril).
ENUMS = {"tipo", "metodo", "metodos", "modo", "motor", "referencia", "catalogo", "motores"}


def _normalizar_enum(v):
    if isinstance(v, str):
        import unicodedata
        s = "".join(c for c in unicodedata.normalize("NFD", v.strip().lower()) if unicodedata.category(c) != "Mn")
        return "_".join(s.split())
    if isinstance(v, (list, tuple)):
        return [_normalizar_enum(x) for x in v]
    return v


# Nombres que los modelos usan por otros (sólo si la herramienta no tiene el suyo propio con ese nombre).
SINONIMOS = {"ruta": "fichero", "archivo": "fichero", "path": "fichero", "file": "fichero", "salida": "fichero"}


def _a_numero(v, defecto):
    """«0.15» → 0.15 cuando el parámetro es numérico (Sonnet, M31 17 dic 2026: estirarEstrellas(p90_objetivo="0.15")
    falló con «unsupported operand type(s) for -: 'float' and 'str'»). También dentro de listas."""
    def num(x):
        if isinstance(x, str):
            try:
                f = float(x.strip().replace(",", "."))
            except ValueError:
                return x
            return int(f) if isinstance(defecto, int) and not isinstance(defecto, bool) and f.is_integer() else f
        return x
    if isinstance(defecto, bool) or defecto is None:
        return v
    if isinstance(defecto, (int, float)):
        return num(v)
    if isinstance(defecto, (list, tuple)) and defecto and all(isinstance(x, (int, float)) and not isinstance(x, bool)
                                                              for x in defecto):
        return [num(x) for x in v] if isinstance(v, (list, tuple)) else num(v)
    return v


def _filtrar_args(fn, args):
    """Parámetros desconocidos: error con sugerencia si parecen una errata; si no, se ignoran con aviso."""
    import difflib
    import inspect
    sig = inspect.signature(fn)
    if any(p.kind == p.VAR_KEYWORD for p in sig.parameters.values()):
        return args, []
    validos = [n for n in sig.parameters if n != "ctx"]
    buenos, ignorados = {}, []
    for k, v in (args or {}).items():
        if k not in validos and isinstance(k, str):
            k2 = _normalizar_enum(k)
            if k2 in validos and k2 not in (args or {}):
                k = k2
        if k not in validos and SINONIMOS.get(k) in validos and SINONIMOS[k] not in (args or {}):
            k = SINONIMOS[k]       # «ruta» por «fichero» (Sonnet, M31 17 dic 2026: guardarImagen sin fichero)
        if k in validos:
            buenos[k] = _normalizar_enum(v) if k in ENUMS else _a_numero(v, sig.parameters[k].default)
            continue
        parecido = difflib.get_close_matches(k, validos, n=1, cutoff=0.8)
        if parecido:
            raise TypeError(f"parámetro desconocido '{k}': ¿quisiste decir '{parecido[0]}'?")
        ignorados.append(k)
    return buenos, [f"parámetro '{k}' ignorado (esta herramienta no lo usa)" for k in ignorados]


# --- Modo «pedir permiso» (14 dic 2026) ------------------------------------------------------------------------------
# Desactivado por defecto. Con SETIASTROPILOT_PEDIR_PERMISO=1 (en el entorno de SASpro) o "pedir_permiso": true en
# ~/.setiastropilot/puente_ajustes.json, antes de cada herramienta que cambia la imagen (nivel "vista" del manifiesto)
# SASpro enseña un cuadro con la vista, la herramienta, los argumentos y el motivo, con Apply y Skip (Skip por defecto).
# Vale para el MCP y para el chat (los dos llegan por aquí). El modelo no puede apagarlo: no hay herramienta para eso.

def pedir_permiso_activo():
    if os.environ.get("SETIASTROPILOT_PEDIR_PERMISO", "").strip().lower() in ("1", "true", "si", "sí", "yes"):
        return True
    try:
        return bool(json.loads(AJUSTES.read_text(encoding="utf-8")).get("pedir_permiso", False))
    except (OSError, ValueError, AttributeError):
        return False


_NIVELES = {"sello": None, "niveles": {}}


def niveles_manifiesto():
    """{herramienta: nivel} del manifiesto; se relee si el fichero cambia."""
    f = CARPETA_H / "manifiesto.json"
    try:
        sello = f.stat().st_mtime
        if sello != _NIVELES["sello"]:
            m = json.loads(f.read_text(encoding="utf-8"))
            _NIVELES.update(sello=sello, niveles={x["nombre"]: x.get("nivel") for x in m.get("funciones", [])})
    except (OSError, ValueError, KeyError):
        pass
    return _NIVELES["niveles"]


def texto_permiso(nombre, args, vista, motivo):
    """Texto plano del cuadro de permiso (sin HTML: QMessageBox lo pinta tal cual)."""
    a = json.dumps(args or {}, ensure_ascii=False, default=a_json, indent=1)
    if len(a) > 1200:
        a = a[:1200] + "…"
    return (f"SetiAstroPilot va a cambiar la imagen.\n\nVista: {vista or '(la activa)'}\nHerramienta: {nombre}\n"
            f"Argumentos:\n{a}\n\nMotivo: {motivo or '(el modelo no ha dado motivo)'}\n\n"
            "Apply la ejecuta; Skip (por defecto) no la ejecuta y se lo dice al modelo.")


def preguntar_qt(ctx, titulo, texto):
    """QMessageBox modal en el hilo de Qt. True = Apply. Skip es el botón por defecto y el de Escape."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QMessageBox
    padre = getattr(ctx, "app", None)
    caja = QMessageBox(padre)
    caja.setWindowTitle(titulo)
    caja.setIcon(QMessageBox.Icon.Question)
    caja.setTextFormat(Qt.TextFormat.PlainText)
    caja.setText(texto)
    aplicar = caja.addButton("Apply", QMessageBox.ButtonRole.AcceptRole)
    saltar = caja.addButton("Skip", QMessageBox.ButtonRole.RejectRole)
    caja.setDefaultButton(saltar)
    caja.setEscapeButton(saltar)
    caja.exec()
    return caja.clickedButton() is aplicar


def _sello_herramientas():
    try:
        return max(f.stat().st_mtime for f in list(CARPETA_H.glob("*.py")) + [CARPETA_H / "manifiesto.json"]
                   if f.exists())
    except ValueError:
        return 0.0


class Puente:
    """Servidor + cola + temporizador de Qt. Uno por proceso de SASpro."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.token = preparar_datos()
        self.cola: "queue.Queue[Trabajo]" = queue.Queue()
        self.parar = threading.Event()
        self.actual = None
        self.ocupado = False          # evita reentrar si una herramienta abre un QEventLoop propio
        self.historial: list = []
        self.sello = _sello_herramientas()
        self.H = H
        self.trazas = _registro_local("SASpro", "setiastropilot", AQUI.parent)
        self.srv = None
        self.timer = None
        self.preguntar = preguntar_qt     # el puente falso de las pruebas lo cambia (no hay Qt)

    # --- registro en la consola de SASpro ---
    def log(self, msg):
        try:
            self.ctx.log(f"[SetiAstroPilot] {msg}")
        except Exception:
            print("[SetiAstroPilot]", msg, flush=True)

    # --- servidor TCP (hilos aparte: nunca tocan Qt) ---
    def _manejador(self):
        puente = self

        class Manejador(socketserver.StreamRequestHandler):
            def enviar(self, d):
                try:
                    self.wfile.write((json.dumps(d, default=a_json, ensure_ascii=False) + "\n").encode("utf-8"))
                except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                    print("[SetiAstroPilot] el cliente cerró antes de recibir la respuesta (queda en el historial)",
                          flush=True)

            def handle(self):
                try:
                    p = json.loads(self.rfile.readline(1 << 20).decode("utf-8"))
                except Exception:
                    return self.enviar({"estado": "error", "error": "Petición no válida (JSON)."})
                if not secrets.compare_digest(str(p.get("token", "")), puente.token):
                    return self.enviar({"estado": "error", "error": "Token incorrecto."})
                nombre = str(p.get("herramienta", ""))
                if nombre == "__estado":
                    t = puente.actual
                    return self.enviar({"estado": "ok", "resultado": {
                        "version": VERSION,
                        "ejecutando": {"herramienta": t.nombre, "id": t.id,
                                       "desde_s": round(time.time() - t.inicio, 1)} if t else None,
                        "en_cola": puente.cola.qsize(),
                        "sesion_mcp": puente.trazas.sesion_abierta(),   # registro (5 dic 2026)
                    }})
                if nombre == "__recoger":
                    return self.enviar({"estado": "ok", "resultado": recoger_respuesta(
                        (p.get("args") or {}).get("id"), puente.actual, puente.cola)})
                if nombre == "__historial":
                    n = max(1, min(HIST_MAX, int((p.get("args") or {}).get("n", 20) or 20)))
                    return self.enviar({"estado": "ok", "resultado": puente.historial[-n:]})
                if nombre == "__cerrarSesion":   # registro (5 dic 2026): con «sesion» cierra solo esa
                    return self.enviar({"estado": "ok", "resultado": puente.trazas.cerrar_sesion(
                        (p.get("args") or {}).get("sesion"))})
                if nombre == "__detener":
                    puente.parar.set()
                    return self.enviar({"estado": "ok", "resultado": "El puente se detiene."})
                # Una herramienta recién añadida aún no está en la LISTA cargada: si los ficheros han cambiado, se deja
                # pasar y _ejecutar recarga y vuelve a comprobar la lista en el hilo de Qt.
                if nombre not in puente.H.LISTA and _sello_herramientas() <= puente.sello:
                    return self.enviar({"estado": "error", "error": f"Herramienta no permitida: {nombre}"})
                t = Trabajo(p.get("id"), nombre, p.get("args"))
                t.traza = {k: p.get(k) for k in ("origen", "modelo", "tool_call_id", "sesion") if p.get(k)}   # opcional (chat)
                puente.cola.put(t)
                t.hecho.wait()
                self.enviar({"id": t.id, **t.respuesta})

        return Manejador

    def _servidor(self):
        import socket

        class Servidor(socketserver.ThreadingTCPServer):
            daemon_threads = True
            # En Windows SO_REUSEADDR deja abrir dos puentes en el mismo puerto: allí, puerto en exclusiva. En macOS y
            # Linux sí hace falta, o el puerto queda ocupado (TIME_WAIT) un rato tras relanzar el puente.
            allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")

            def server_bind(self):
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                super().server_bind()

        return Servidor(("127.0.0.1", PUERTO), self._manejador())

    # --- recarga en caliente de herramientas/ (como en Siril) ---
    def _recargar_si_cambio(self):
        global H
        sello = _sello_herramientas()
        if sello <= self.sello:
            return
        carpeta = str(CARPETA_H.resolve()).lower()
        viejos = {n: m for n, m in sys.modules.items()            # el chat no: su ventana sigue abierta
                  if n != "chat" and str(getattr(m, "__file__", "") or "").lower().startswith(carpeta)}
        for n in viejos:
            del sys.modules[n]
        try:
            import herramientas as nuevo
            H = self.H = nuevo
            self.sello = sello
            self.log(f"Herramientas recargadas ({len(nuevo.LISTA)}) tras un cambio en los ficheros.")
        except Exception as e:
            sys.modules.update(viejos)
            self.sello = sello
            self.log(f"No he podido recargar las herramientas ({type(e).__name__}: {e}); sigue el código anterior.")

    # --- ejecución en el hilo de Qt ---
    def _tic(self):
        if self.parar.is_set():
            self.detener()
            return
        if self.ocupado:
            return
        try:
            t = self.cola.get_nowait()
        except queue.Empty:
            return
        self.ocupado = True
        try:
            self._ejecutar(t)
        finally:
            self.ocupado = False

    def _ejecutar(self, t: Trabajo):
        t.inicio = time.time()
        self.actual = t
        try:
            self._recargar_si_cambio()
            fn = self.H.LISTA.get(t.nombre)
            if fn is None:
                raise ValueError(f"Herramienta no permitida: {t.nombre}")
            # «motivo» no es un parámetro de ninguna herramienta: lo añade el MCP en modo pedir permiso.
            motivo = t.args.pop("motivo", None) if isinstance(t.args, dict) else None
            self.log(f"{t.nombre} {json.dumps(t.args, ensure_ascii=False, default=a_json)[:300]}")
            if not self._permitido(t, motivo):
                t.respuesta = {"estado": "error", "error": (
                    f"El usuario ha pulsado Skip en SASpro: {t.nombre} NO se ha ejecutado (modo pedir permiso). "
                    "No la repitas igual: pregunta al usuario o propón otra cosa.")}
                self.log(f"{t.nombre}: omitida por el usuario (Skip).")
            else:
                args, ignorados = _filtrar_args(fn, t.args)
                r = fn(self.ctx, **args)
                if ignorados and isinstance(r, dict):
                    r["parametros_ignorados"] = ignorados
                t.respuesta = {"estado": "ok", "resultado": r}
        except TypeError as e:
            t.respuesta = {"estado": "error", "error": f"Parámetros no válidos para {t.nombre}: {e}"}
            self.log(f"{t.nombre}: {e}")
        except (RuntimeError, ValueError, FileNotFoundError, FileExistsError, KeyError) as e:
            t.respuesta = {"estado": "error", "error": f"{type(e).__name__}: {e}"}
            self.log(f"{t.nombre}: {e}")
        except Exception as e:
            t.respuesta = {"estado": "error", "error": f"{type(e).__name__}: {e}"}
            self.log(f"{t.nombre}: {e}\n{traceback.format_exc()}")
        t.respuesta.update(herramienta=t.nombre, duracion_ms=int((time.time() - t.inicio) * 1000))
        if getattr(t, "permiso", None):
            t.respuesta["permiso"] = t.permiso
        self.historial.append({"hora": time.strftime("%H:%M:%S", time.localtime(t.inicio)), "herramienta": t.nombre,
                               "args": _resumen(t.args, 300), "estado": t.respuesta.get("estado"),
                               "duracion_s": round(t.respuesta["duracion_ms"] / 1000, 1),
                               "resultado": _resumen(t.respuesta.get("resultado", t.respuesta.get("error")))})
        del self.historial[:-HIST_MAX]
        self.trazas.registrar(t.id, t.nombre, t.args, t.respuesta, t.inicio, **getattr(t, "traza", {}))
        if self.trazas.aviso:
            self.log(self.trazas.aviso)
            self.trazas.aviso = None
        # La respuesta se guarda antes de soltar «actual»: si no, estado(trabajo) tras reconectar caía en el hueco entre
        # los dos y daba el trabajo por desconocido (19 dic 2026).
        guardar_respuesta({"id": t.id, **t.respuesta})
        self.actual = None
        t.hecho.set()

    def _permitido(self, t, motivo):
        """Modo pedir permiso: True si se puede ejecutar (modo apagado, herramienta que no cambia la imagen o Apply)."""
        if not pedir_permiso_activo() or niveles_manifiesto().get(t.nombre) != "vista":
            return True
        vista = (t.args or {}).get("vista") if isinstance(t.args, dict) else None
        if not vista:
            try:
                d = self.H._activo(self.ctx)
                vista = self.H._nombre(self.H._base(d)) if d is not None else None
            except Exception:
                vista = None
        try:
            ok = bool(self.preguntar(self.ctx, "SetiAstroPilot: ¿aplicar?", texto_permiso(t.nombre, t.args, vista, motivo)))
        except Exception as e:                       # sin cuadro no se ejecuta nada: es un modo de seguridad
            self.log(f"No he podido enseñar el cuadro de permiso ({type(e).__name__}: {e}): {t.nombre} no se ejecuta.")
            return False
        t.permiso = "apply" if ok else "skip"       # va en la respuesta (registrar() no admite claves nuevas)
        return ok

    # --- arranque y parada ---
    def arrancar(self, temporizador=True):
        self.srv = self._servidor()
        threading.Thread(target=self.srv.serve_forever, daemon=True, name="SetiAstroPilot-servidor").start()
        (DATOS / "puente.json").write_text(json.dumps({
            "version": VERSION, "puerto": PUERTO, "pid": os.getpid(), "inicio": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }), encoding="utf-8")
        if temporizador:
            from PyQt6.QtCore import QTimer
            self.timer = QTimer(self.ctx.app)
            self.timer.setInterval(50)
            self.timer.timeout.connect(self._tic)
            self.timer.start()
        self.log(f"{VERSION} escuchando en 127.0.0.1:{PUERTO}. Herramientas: {len(self.H.LISTA)}."
                 + (" Modo pedir permiso: activado." if pedir_permiso_activo() else ""))

    def detener(self):
        self.parar.set()
        try:
            self.trazas.detener()                # registro: cierra la sesión del MCP abierta
        except Exception:
            pass
        if self.timer is not None:
            try:
                self.timer.stop()
            except Exception:
                pass
            self.timer = None
        # Libera a los que esperan en la cola.
        while True:
            try:
                t = self.cola.get_nowait()
            except queue.Empty:
                break
            t.respuesta = {"estado": "error", "error": "El puente se ha detenido."}
            t.hecho.set()
        if self.srv is not None:
            threading.Thread(target=self._cerrar_servidor, args=(self.srv,), daemon=True).start()
            self.srv = None
        try:
            pj = DATOS / "puente.json"
            if json.loads(pj.read_text(encoding="utf-8")).get("pid") == os.getpid():
                pj.unlink()
        except (OSError, ValueError):
            pass
        self.log("Puente detenido.")

    @staticmethod
    def _cerrar_servidor(srv):
        srv.shutdown()          # no se puede llamar desde el hilo de serve_forever ni bloquear el de Qt
        srv.server_close()


def arrancar(ctx, chat=True):
    """Lo llama el lanzador desde el menú Scripts de SASpro. Vuelve enseguida: el puente sigue vivo con SASpro.
    chat=False (arranque automático desde el MCP, arranque_mcp.py): sin la ventana del chat."""
    app = ctx.app
    viejo = getattr(app, ATRIBUTO_APP, None)
    if viejo is not None:
        try:
            viejo.detener()
            time.sleep(0.3)
        except Exception:
            pass
        ctx.log("[SetiAstroPilot] Había un puente anterior: se ha detenido y se arranca el nuevo.")
    p = Puente(ctx)
    try:
        p.arrancar()
    except OSError as e:
        ctx.log(f"[SetiAstroPilot] El puerto {PUERTO} está ocupado ({e}). ¿Hay otro SASpro con el puente abierto?")
        raise RuntimeError(f"SetiAstroPilot: el puerto {PUERTO} está ocupado ({e}).")
    setattr(app, ATRIBUTO_APP, p)
    if chat:
        abrir_chat(ctx)
    return p


def abrir_chat(ctx, forzar=False):
    """Abre la ventana del chat (herramientas/chat.py) en el hilo de Qt de SASpro, si está activado en
    ~/.setiastropilot/chat.json (casilla «Abrir el chat al lanzar») o se fuerza. Una sola ventana: si ya está abierta,
    se trae al frente. El modelo trabaja en hilos aparte y las herramientas van por TCP al puente: no bloquea SASpro."""
    app = ctx.app
    try:
        import importlib
        chat = sys.modules.get("chat") or importlib.import_module("chat")
        if not forzar and not chat.abrir_chat_al_lanzar():
            ctx.log("[SetiAstroPilot] Sólo puente (el chat está desactivado en ~/.setiastropilot/chat.json).")
            return None
        v = getattr(app, "_setiastropilot_chat", None)
        try:
            if v is not None and v.isVisible():
                v.raise_()
                v.activateWindow()
                return v
        except RuntimeError:                       # la ventana de Qt ya no existe
            v = None
        # 1 dic 2026: reabrir el chat dentro del mismo SASpro reutilizaba el módulo ya importado (sys.modules) y seguía
        # el código viejo (sin elegir_ctx). Con la ventana cerrada, si herramientas/*.py cambió desde que se cargó, se
        # recarga chat (que vuelve a cargar panel_local, por_paso…). Si falla, sigue el de antes.
        sello = max((f.stat().st_mtime for f in Path(CARPETA_H).glob("*.py")), default=0.0)
        if getattr(chat, "_sello_puente", None) is None:
            chat._sello_puente = sello
        elif sello > chat._sello_puente:
            try:
                chat = importlib.reload(chat)
                chat._sello_puente = sello
                ctx.log("[SetiAstroPilot] Chat recargado: había cambios en herramientas/.")
            except Exception as e:
                chat = sys.modules.get("chat") or chat
                ctx.log(f"[SetiAstroPilot] No he podido recargar el chat ({type(e).__name__}: {e}); sigue el anterior.")
        # Encima de SASpro salvo que se quite en ~/.setiastropilot/chat.json ("encima_de_sas": false)
        padre = app if chat.leer_ajustes().get("encima_de_sas", True) else None
        v = chat.Ventana(padre)
        setattr(app, "_setiastropilot_chat", v)    # que no la recoja el recolector
        v.show()
        return v
    except Exception as e:
        ctx.log(f"[SetiAstroPilot] Sin chat ({type(e).__name__}: {e}); el puente sigue para el MCP.")
        return None
