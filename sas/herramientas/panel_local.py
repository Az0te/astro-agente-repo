"""Panel de IA local para los chats de Siril y SASpro (23 nov 2026; el mismo que el del Lite de PixInsight).

Sólo con Ollama, Strata o Pyroclast (API de llama-server). Muestra el modelo cargado (cuantización, parámetros, tamaño, contexto), el %
del modelo en la GPU (size_vram / size de /api/ps), la memoria dedicada de la gráfica y su carga (contadores de Windows
con Get-Counter; con Ollama y llama-server en la RX 7900 la carga sale en el motor «compute 0»), el contexto usado
(tokens de la última respuesta) frente al contexto del modelo y al tope del historial, el estado y los tok/s.
Avisos: parte del modelo en la CPU, dos modelos cargados, Ollama cargado a la vez que Strata, contexto casi lleno.
Botón «Descargar modelo» (keep_alive 0). Al final, el cambio automático Ollama ⇄ Strata ⇄ Pyroclast (preparar_local).

Las lecturas van en un hilo aparte (urllib con 2 s de plazo y un PowerShell cada ~5 s) y el panel sólo pinta lo último
leído: nunca frena ni rompe el chat; lo que no se puede leer sale como «—». No carga modelos.
Variable de entorno ASTROPILOT_PANEL=0: panel apagado. Con Ollama, elegir_ctx sube el contexto según la VRAM libre
(ASTROPILOT_CTX_AUTO=0 lo apaga) y el panel enseña el elegido y por qué. Antes de las herramientas de IA en la GPU
(Cosmic Clarity, StarNet, GraXpert, SyQon), liberar_para descarga el modelo de Ollama si queda poca VRAM
(ASTROPILOT_LIBERAR_VRAM=0 lo apaga; umbral ASTROPILOT_VRAM_HERRAMIENTA_GB, 4 por defecto). El fichero es idéntico en siril/herramientas y sas/herramientas.
"""
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QGridLayout, QGroupBox, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

GIB = 1024 ** 3
ULTIMO = {}            # última respuesta local: {proveedor, modelo, entrada, salida, tps, hora}

PS_GPU = r"""$ErrorActionPreference = 'SilentlyContinue'
$inv = [Globalization.CultureInfo]::InvariantCulture
$s = (Get-Counter -Counter '\GPU Engine(*)\Utilization Percentage','\GPU Adapter Memory(*)\Dedicated Usage').CounterSamples
$mem = @{}; $eng = @{}
foreach ($c in $s) {
  $p = $c.Path
  if ($p -match 'adapter memory\((luid_[^)]*?)_phys') { $mem[$matches[1]] = [double]$c.CookedValue }
  elseif ($p -match '(luid_\w+?_\w+?)_phys.*engtype_([^)]+)\)') { $k = $matches[1] + '|' + $matches[2]; $eng[$k] = [double]$eng[$k] + $c.CookedValue }
}
$luid = ($mem.GetEnumerator() | Sort-Object Value -Descending | Select-Object -First 1).Key
$uso = 0.0; $tipo = ''
foreach ($e in $eng.GetEnumerator()) { $l, $t = $e.Key -split '\|'; if ($l -eq $luid -and $e.Value -gt $uso) { $uso = $e.Value; $tipo = $t } }
$tot = 0.0
Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0*' | ForEach-Object { $q = $_.'HardwareInformation.qwMemorySize'; if ($q -and [double]$q -gt $tot) { $tot = [double]$q } }
'{"gpu":' + ([math]::Round([math]::Min(100.0, $uso), 1)).ToString($inv) + ',"motor":"' + $tipo + '","vram":' + ([double]$mem[$luid]).ToString('0', $inv) + ',"total":' + $tot.ToString('0', $inv) + '}'
"""


def anotar(proveedor, modelo, entrada, salida, tps=0.0):
    """Lo llama el motor tras cada respuesta local (Ollama: prompt_eval_count/eval_count; llama-server: usage)."""
    try:
        tps = float(tps or 0)
    except (TypeError, ValueError):
        tps = 0.0
    ULTIMO.clear()
    ULTIMO.update(proveedor=proveedor, modelo=str(modelo or ""), entrada=int(entrada or 0), salida=int(salida or 0),
                  tps=tps if tps > 0 else 0.0, hora=time.time())


def _get(url, timeout=2.0):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as f:
            return f.read().decode("utf-8") if f.status == 200 else None
    except Exception:
        return None


def _gpu_linux():
    """Linux (19 dic 2026): la gráfica con más VRAM. AMD por sysfs del driver amdgpu (sin programas aparte; la RX 7900
    da mem_info_vram_used/total y gpu_busy_percent) y, si no hay AMD, NVIDIA por nvidia-smi. Mismo dict que en Windows."""
    import glob
    mejor = None
    for d in glob.glob("/sys/class/drm/card*/device"):
        try:
            with open(os.path.join(d, "mem_info_vram_total")) as f:
                tot = float(f.read().strip())
            with open(os.path.join(d, "mem_info_vram_used")) as f:
                uso_mem = float(f.read().strip())
            try:
                with open(os.path.join(d, "gpu_busy_percent")) as f:
                    carga = float(f.read().strip())
            except (OSError, ValueError):
                carga = 0.0
        except (OSError, ValueError):
            continue
        if tot > 0 and (mejor is None or tot > mejor["total"]):
            mejor = {"gpu": round(min(100.0, carga), 1), "motor": "amdgpu", "vram": uso_mem, "total": tot}
    if mejor:
        return mejor
    try:
        p = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=8)
        filas = [[float(x) for x in ln.split(",")] for ln in (p.stdout or "").splitlines() if ln.count(",") == 2]
        if filas:
            c, u, tot = max(filas, key=lambda r: r[2])
            return {"gpu": round(min(100.0, c), 1), "motor": "nvidia", "vram": u * 1024 ** 2, "total": tot * 1024 ** 2}
    except Exception:
        pass
    return None


def _gpu():
    if sys.platform.startswith("linux"):
        try:
            d = _gpu_linux()
            return d if d and d.get("vram", 0) > 0 else None
        except Exception:
            return None
    if sys.platform != "win32":
        return None
    try:
        p = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", PS_GPU],
                           capture_output=True, text=True, timeout=8, creationflags=0x08000000)   # CREATE_NO_WINDOW
        m = re.search(r"\{[^{}]*\}", p.stdout or "")
        d = json.loads(m.group(0)) if m else None
        return d if d and d.get("vram", 0) > 0 else None
    except Exception:
        return None


def _n(x, d=0, en=False):
    s = f"{x:.{d}f}"
    return s if en else s.replace(".", ",")


def _miles(n, en=False):
    s = f"{int(round(n)):,}"
    return s if en else s.replace(",", ".")


class PanelLocal(QGroupBox):
    """proveedor() → "ollama" | "rdna" (Strata) | "pyro" (Pyroclast) | None (otro: panel oculto); modelo() → modelo elegido;
    ocupado() → el chat espera al modelo; tope() → tokens máximos del historial; en() → textos en inglés."""

    def __init__(self, proveedor, modelo, ocupado, tope, url_ollama, url_rdna, en=lambda: False, parent=None, url_pyro=""):
        super().__init__(parent)
        self.f_prov, self.f_modelo, self.f_ocupado, self.f_tope, self.f_en = proveedor, modelo, ocupado, tope, en
        self.url_ollama = url_ollama.rstrip("/")
        self.url_rdna = re.sub(r"/v1$", "", url_rdna.rstrip("/"))
        self.url_pyro = re.sub(r"/v1$", "", (url_pyro or "").rstrip("/"))
        self.apagado = os.environ.get("ASTROPILOT_PANEL", "") == "0"
        self.datos, self.gpu, self.cargados = {}, None, []
        self.hilo, self.t_gpu, self.fallos_gpu = None, 0.0, 0

        self.l_modelo = QLabel()
        self.l_modelo.setWordWrap(True)
        self.l_modelo.setTextFormat(Qt.TextFormat.RichText)
        self.l_gpu = QLabel()
        self.l_gpu.setTextFormat(Qt.TextFormat.RichText)
        self.l_gpu.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.l_gpu.setMinimumWidth(110)
        f1 = QHBoxLayout()
        f1.addWidget(self.l_modelo, 1)
        f1.addWidget(self.l_gpu)

        rejilla = QGridLayout()                         # rejilla: las dos barras empiezan y acaban igual
        rejilla.setColumnStretch(1, 1)

        def fila(i):
            t, b, v = QLabel(), QProgressBar(), QLabel()
            b.setRange(0, 1000)
            b.setTextVisible(False)
            b.setFixedHeight(10)
            rejilla.addWidget(t, i, 0)
            rejilla.addWidget(b, i, 1)
            rejilla.addWidget(v, i, 2)
            return t, b, v
        self.t_mem, self.b_mem, self.v_mem = fila(0)
        self.t_ctx, self.b_ctx, self.v_ctx = fila(1)
        self.l_carga = QLabel()
        self.l_carga.setTextFormat(Qt.TextFormat.RichText)
        self.b_descargar = QPushButton()
        self.b_descargar.clicked.connect(self.descargar)
        f4 = QHBoxLayout()
        f4.addWidget(self.l_carga, 1)
        f4.addWidget(self.b_descargar)
        caja = QVBoxLayout()
        caja.setContentsMargins(8, 4, 8, 4)
        caja.setSpacing(3)
        for f in (f1, rejilla, f4):
            caja.addLayout(f)
        self.setLayout(caja)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.setVisible(self.local() is not None)
        if not self.apagado:
            self.timer.start(2500)
            self.tick()

    def tx(self, es, en):
        return en if self.f_en() else es

    def local(self):
        if self.apagado:
            return None
        try:
            return self.f_prov()
        except Exception:
            return None

    # --- lecturas (hilo aparte)
    def _leer(self, prov):
        d = {"prov": prov, "ps": _get(self.url_ollama + "/api/ps")}
        if prov == "rdna":
            d["props"] = _get(self.url_rdna + "/props")
            d["slots"] = _get(self.url_rdna + "/slots")
        elif prov == "pyro" and self.url_pyro:              # Pyroclast: /props como llama-server; /status en vez de /slots
            d["props"] = _get(self.url_pyro + "/props")
            d["status"] = _get(self.url_pyro + "/status")
        self.datos = d
        if self.fallos_gpu < 3 and time.time() - self.t_gpu >= 4.5:
            self.t_gpu = time.time()
            g = _gpu()
            if g:
                g["hora"] = time.time()
                self.gpu, self.fallos_gpu = g, 0
            else:
                self.fallos_gpu += 1

    def tick(self):
        prov = self.local()
        if self.isVisible() != (prov is not None):
            self.setVisible(prov is not None)
        if prov is None:
            return
        if self.hilo is None or not self.hilo.is_alive():
            self.hilo = threading.Thread(target=self._leer, args=(prov,), daemon=True)
            self.hilo.start()
        try:
            self.pintar(prov)
        except Exception as e:
            self.l_carga.setText("—")
            print(f"[panel local] {type(e).__name__}: {e}")

    def pintar(self, prov):
        tx, en = self.tx, self.f_en()
        n = lambda x, d=0: _n(x, d, en)
        gb = lambda b: n(b / GIB, 1) + " GB"
        esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        rojo, ambar, verde = "#e0453a", "#d99a20", "#3fa34d"
        D = self.datos if self.datos.get("prov") == prov else {}
        G = self.gpu if self.gpu and time.time() - self.gpu["hora"] < 20 else None
        ocupado = bool(self.f_ocupado())
        avisos, partes, nombre, ctx, pct, estado = [], [], "", 0, None, ""
        elegido = ELEGIDO.get(str(self.f_modelo() or "")) if prov == "ollama" else None
        try:
            ps = (json.loads(D["ps"]).get("models") or []) if D.get("ps") else None
        except Exception:
            ps = None
        self.cargados = [x.get("name") or x.get("model") for x in ps or []]
        en_vram = sum(x.get("size_vram") or 0 for x in ps or [])
        if prov == "ollama":
            self.setTitle(tx("IA local · Ollama", "Local AI · Ollama"))
            quiero = str(self.f_modelo() or "")
            m = next((x for x in ps or [] if (x.get("name") or "") in (quiero, quiero + ":latest")
                      or (x.get("name") or "").split(":")[0] == quiero), None)
            if ps is None:
                nombre = esc(quiero or "—")
                avisos.append((rojo, tx("Ollama no responde en ", "Ollama does not answer at ") + self.url_ollama))
            elif m is None and ps:
                m = ps[0]
                avisos.append((ambar, tx("El cargado no es el elegido (", "The loaded model is not the chosen one (") + esc(quiero) + ")"))
            if m:
                nombre = esc(m.get("name") or m.get("model"))
                det = m.get("details") or {}
                for k in ("quantization_level", "parameter_size"):
                    if det.get(k):
                        partes.append(esc(det[k]))
                ctx = m.get("context_length") or 0
                if m.get("size"):
                    partes.append(gb(m["size"]))
                    pct = round(100 * (m.get("size_vram") or 0) / m["size"])
                if pct is not None and pct < 100:
                    avisos.append((rojo, n(100 - pct) + tx(" % del modelo va en la CPU: será lento",
                                                           " % of the model runs on the CPU: it will be slow")))
                estado = tx("generando", "generating") if ocupado else tx("en reposo", "idle")
                try:
                    exp = datetime.fromisoformat(re.sub(r"(\.\d{6})\d+", r"\1", m.get("expires_at") or ""))
                    mins = (exp.timestamp() - time.time()) / 60
                    if not ocupado and mins > 525600:
                        estado += tx(" · no se descarga", " · never unloads")
                    elif not ocupado and mins > 0:
                        estado += tx(" · se descarga en ", " · unloads in ") + f"{int(mins) + 1} min"
                except Exception:
                    pass
            elif ps is not None:
                nombre = esc(quiero or "—")
                estado = tx("cargando el modelo…", "loading the model…") if ocupado else \
                    tx("sin modelo cargado (se carga al enviar)", "no model loaded (loads on send)")
            if not ctx:
                mk = re.search(r"(\d+)k\b", nombre, re.I)
                ctx = int(mk.group(1)) * 1024 if mk else 0
            if ps and len(ps) >= 2:
                avisos.append((rojo, tx(f"Hay {len(ps)} modelos cargados (", f"There are {len(ps)} models loaded (") +
                               esc(", ".join(self.cargados)) + tx("): no caben juntos; descarga uno",
                                                                  "): they do not fit together; unload one")))
        else:
            motor = "Pyroclast" if prov == "pyro" else "Strata"
            url_motor = self.url_pyro if prov == "pyro" else self.url_rdna
            self.setTitle(motor)
            try:
                pr = json.loads(D["props"]) if D.get("props") else None
            except Exception:
                pr = None
            try:
                sl = json.loads(D["slots"]) if D.get("slots") else None
            except Exception:
                sl = None
            ruta = str((pr or {}).get("model_path") or "")
            base = re.sub(r"^.*[\\/]", "", ruta)
            nombre = esc(str(self.f_modelo() or "") or re.sub(r"(-\d{5}-of-\d{5})?\.gguf$", "", base, flags=re.I) or motor)
            q = re.search(r"(?:^|[-_.])((?:UD-)?(?:I?Q\d(?:_[A-Z0-9]+)*|BF16|F16|F32))(?=[-_.]|$)", base, re.I)
            if q:
                partes.append(esc(q.group(1).upper()))
            try:
                if ruta and os.path.isfile(ruta):
                    partes.append(gb(os.path.getsize(ruta)))
            except OSError:
                pass
            if pr:
                ctx = (pr.get("default_generation_settings") or {}).get("n_ctx") or pr.get("n_ctx") or 0
            if isinstance(sl, list) and sl and isinstance(sl[0], dict) and sl[0].get("n_ctx"):
                ctx = sl[0]["n_ctx"]
            procesando = isinstance(sl, list) and any(isinstance(s, dict) and s.get("is_processing") for s in sl)
            try:
                procesando = procesando or bool(json.loads(D["status"]).get("busy")) if D.get("status") else procesando
            except Exception:
                pass
            if not pr:
                avisos.append((rojo, tx(f"{motor} no responde en ", f"{motor} does not answer at ") + url_motor))
                estado = "—"
            else:
                estado = tx("generando", "generating") if procesando or ocupado else tx("en reposo", "idle")
            if ps:
                avisos.append((rojo, tx("Ollama tiene cargado ", "Ollama has loaded ") + esc(", ".join(self.cargados)) +
                               tx(": no caben los dos en la gráfica", ": both do not fit in the GPU")))
        if ctx:
            partes.append(tx("contexto ", "context ") + f"{round(ctx / 1024)}k")
        # /api/ps no dice si el modelo trabaja: con la GPU cargada y el chat sin esperar, es otra petición u otro programa.
        if not ocupado and G and G.get("gpu", 0) >= 30 and estado.startswith(("en reposo", "idle")):
            estado = tx("GPU ocupada por otra petición u otro programa", "GPU busy with another request or program")

        # Contexto: tokens de la última respuesta (entrada con la caché + salida) frente al contexto y al tope del historial.
        U = ULTIMO if ULTIMO.get("proveedor") == prov else {}
        usados = U.get("entrada", 0) + U.get("salida", 0)
        try:
            tope = int((elegido or {}).get("limite") or self.f_tope() or 0)
        except Exception:
            tope = 0
        fc = usados / ctx if ctx and usados else 0.0
        ft = U.get("entrada", 0) / tope if tope else 0.0
        self.b_ctx.setValue(int(min(1.0, fc) * 1000))
        self._color(self.b_ctx, rojo if fc > 0.95 else ambar if fc > 0.8 or ft > 0.8 else verde)
        self.v_ctx.setText((_miles(usados, en) if usados else "—") + tx(" de ", " of ") + (f"{round(ctx / 1024)}k" if ctx else "—") +
                           (f" ({n(100 * fc)} %)" if fc else "") +
                           (tx(" · tope historial ", " · history cap ") + f"{round(tope / 1000)}k" if tope else ""))
        self.v_ctx.setToolTip(tx("Tokens de la última respuesta (entrada con la caché + salida) frente al contexto del modelo. "
                                 "Al pasar el tope del historial, el chat compacta los mensajes viejos.",
                                 "Tokens of the last reply (input incl. cache + output) against the model context. Past the "
                                 "history cap, the chat compacts old messages."))
        if fc > 0.8 or ft > 0.8:
            avisos.append((ambar, tx("Contexto casi lleno: pronto se compacta el historial",
                                     "Context nearly full: the history will be compacted soon")))

        # Memoria dedicada de la gráfica (todos los programas); sin contador, la de los modelos de Ollama.
        usada = G["vram"] if G else en_vram
        total = G["total"] if G and G.get("total", 0) > 4 * GIB else 24 * GIB
        self.b_mem.setValue(int(min(1.0, usada / total) * 1000))
        self._color(self.b_mem, ambar if usada / total > 0.98 else verde)
        self.v_mem.setText((gb(usada) if G or usada else "—") + tx(" de ", " of ") + n(total / GIB) + " GB" +
                           ("" if G else tx(" (sólo modelos)", " (models only)")))
        self.v_mem.setToolTip(tx("Memoria dedicada usada en la gráfica (todos los programas), del contador de Windows.",
                                 "Dedicated GPU memory in use (all programs), from the Windows counter."))

        nota_ctx = ""
        if elegido:
            nota_ctx = (f'<br><span style="color:#888888">' + tx("Contexto elegido ", "Chosen context ") +
                        f'{round(elegido["ctx"] / 1024)}k: {esc(elegido["motivo"])}</span>')
        self.l_modelo.setText(f"<b>{nombre or '—'}</b>" + (" · " + " · ".join(partes) if partes else "") + nota_ctx +
                              "".join(f'<br><span style="color:{c}">⚠ {t}</span>' for c, t in avisos))
        color = "#888888" if pct is None else verde if pct >= 100 else rojo
        self.l_gpu.setText(f'<div align="right"><span style="font-size:20pt; font-weight:600; color:{color}">'
                           f'{"—" if pct is None else n(pct) + " %"}</span><br>{tx("en la GPU", "on the GPU")}</div>')
        self.l_gpu.setToolTip(tx("Parte del modelo cargada en la gráfica (size_vram / size de /api/ps).",
                                 "Part of the model loaded on the GPU (size_vram / size from /api/ps).") if prov == "ollama" else
                              tx(f"{'Pyroclast' if prov == 'pyro' else 'Strata'} no lo dice (expertos entre la gráfica y la RAM según su caché).",
                                 f"{'Pyroclast' if prov == 'pyro' else 'Strata'} does not report it (experts split between GPU and RAM by its cache)."))
        carga = [tx("Carga: ", "Load: ") + (f"GPU {n(G['gpu'])} %" + (f" ({esc(G['motor'])})" if G.get("motor") else "")
                                            if G else "GPU —"), estado]
        if U.get("tps"):
            carga.append(n(U["tps"], 1) + tx(" tok/s en la última respuesta", " tok/s in the last reply"))
        self.l_carga.setText(" · ".join(s for s in carga if s))
        self.t_mem.setText(tx("Memoria", "Memory"))
        self.t_ctx.setText(tx("Contexto", "Context"))
        self.b_descargar.setVisible(bool(self.cargados))
        self.b_descargar.setEnabled(not ocupado)
        self.b_descargar.setText(tx("Descargar modelos" if len(self.cargados) > 1 else "Descargar modelo",
                                    "Unload models" if len(self.cargados) > 1 else "Unload model"))
        self.b_descargar.setToolTip(tx("Saca de la gráfica lo que tiene cargado Ollama (keep_alive 0): ",
                                       "Unloads what Ollama has loaded (keep_alive 0): ") + ", ".join(self.cargados))

    @staticmethod
    def _color(barra, color):
        barra.setStyleSheet("QProgressBar{border:0;background:rgba(128,128,128,80)}"
                            f"QProgressBar::chunk{{background:{color}}}")

    def descargar(self):
        """Botón: descarga de Ollama lo que tenga cargado (keep_alive 0), en un hilo. No con una petición en marcha."""
        if self.f_ocupado():
            return
        nombres = list(self.cargados)
        self.b_descargar.setEnabled(False)

        def hacer():
            for nm in nombres:
                try:
                    req = urllib.request.Request(self.url_ollama + "/api/generate",
                                                 data=json.dumps({"model": nm, "keep_alive": 0}).encode("utf-8"),
                                                 headers={"Content-Type": "application/json"})
                    urllib.request.urlopen(req, timeout=30).read()
                except Exception:
                    pass
        threading.Thread(target=hacer, daemon=True).start()

    def parar(self):
        self.timer.stop()


# --- Contexto de Ollama según la VRAM libre (1 dic 2026, Rafael con LFM2.5 24B-A2B: 17,2 GB de 24 con 48k y «contexto
# casi lleno» con el tope del historial en 24k). El chat pedía el num_ctx justo para la guía y las herramientas; ahora,
# con Ollama, se sube en saltos de 8k hasta dejar MARGEN_VRAM libres en la gráfica, sin pasar del contexto del modelo ni
# de CTX_TECHO. Memoria por token de la caché KV, de /api/show: capas con atención × cabezas KV × (key + value) × bytes
# del tipo de caché (OLLAMA_KV_CACHE_TYPE: q8_0, q4_0 o f16). LFM2.5 sólo tiene atención en 10 de 40 capas (las demás
# son convoluciones sin caché) y Qwen 3.8 en una de cada 4. Se elige una vez por carga del modelo: mientras Ollama lo
# tenga cargado con ese contexto se repite (cambiarlo recarga el modelo). ASTROPILOT_CTX_AUTO=0 lo apaga.
CTX_TECHO = 131072
MARGEN_VRAM = 1.5 * GIB
MARGEN_MEDIDO = 0.5 * GIB         # con una medida real (ctx, tamaño): ya incluye buffers; sólo un colchón
MARGEN_VRAM_PARCIAL = 3.5 * GIB   # modelos con pesos en la RAM (Qwen4 35B-A3B): llama.cpp desborda capas antes
SOBRECARGA = 1.0 * GIB            # buffers de cálculo de Ollama además de pesos y caché (sólo sin el modelo cargado)
ELEGIDO = {}                      # modelo → {ctx, motivo, limite, minimo}
BYTES_KV = {"f16": 2.0, "q8_0": 34 / 32, "q4_0": 18 / 32}
# Medidas: tamaño del modelo cargado (size de /api/ps) con cada contexto, por modelo. Con dos contextos separados ≥ 16k
# la memoria por token sale de la pendiente (× 1,25: la VRAM sube algo más al llenar el contexto) y manda sobre la
# estimación. Qwen 3.8 (qwen35) en Ollama/Vulkan: la fórmula da 36 KB/token y lo medido son ~5 KB (64k → 16,43 GB,
# 128k → 16,74 GB; 128k con 98k tokens dentro: 22,1 GB de 24 en total, 100 % en la GPU, 1 dic 2026).
MEDIDAS = os.path.join(os.path.expanduser("~"), ".astropilot", "ctx_medido.json")


def ctx_auto():
    return os.environ.get("ASTROPILOT_CTX_AUTO", "1").strip().lower() not in ("0", "no", "false", "off")


def _entorno(nombre):
    """Variable de entorno del proceso o, si el chat se abrió antes de crearla, la del registro de Windows (la que ve
    Ollama al arrancar)."""
    v = os.environ.get(nombre)
    if v or sys.platform != "win32":
        return v
    try:
        import winreg
        for raiz, ruta in ((winreg.HKEY_CURRENT_USER, "Environment"),
                           (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
            try:
                with winreg.OpenKey(raiz, ruta) as k:
                    return str(winreg.QueryValueEx(k, nombre)[0])
            except OSError:
                pass
    except Exception:
        pass
    return None


def _json(url, cuerpo=None, timeout=5.0):
    try:
        req = urllib.request.Request(url, data=json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else None,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as f:
            return json.loads(f.read().decode("utf-8"))
    except Exception:
        return None


def kv_por_token(url_ollama, modelo):
    """(bytes de caché KV por token, tipo de caché) del modelo, o (None, tipo) si /api/show no da lo necesario."""
    tipo = (_entorno("OLLAMA_KV_CACHE_TYPE") or "f16").strip().lower()
    if tipo != "f16" and (_entorno("OLLAMA_FLASH_ATTENTION") or "").strip().lower() in ("0", "false"):
        tipo = "f16"                                   # sin flash attention Ollama no cuantiza la caché
    b = BYTES_KV.get(tipo, 2.0)
    s = _json(url_ollama + "/api/show", {"model": modelo})
    mi = (s or {}).get("model_info") or {}
    arq = mi.get("general.architecture") or ""
    g = lambda k: mi.get(f"{arq}.{k}")
    capas, cabezas, kv = g("block_count"), g("attention.head_count"), g("attention.head_count_kv")
    emb = g("embedding_length")
    try:
        dim_k = g("attention.key_length") or (emb // (cabezas[0] if isinstance(cabezas, list) else cabezas))
        dim_v = g("attention.value_length") or dim_k
        if isinstance(kv, list):                       # por capa (0 = capa sin atención: LFM2)
            suma = sum(int(x) for x in kv)
        else:
            n = int(capas)
            intervalo = g("full_attention_interval")   # Qwen 3.5/3.8: atención completa en 1 de cada N capas
            if intervalo:
                n = -(-n // int(intervalo))
            suma = n * int(kv)
        return suma * (int(dim_k) + int(dim_v)) * b, tipo
    except (TypeError, ValueError, ZeroDivisionError):
        return None, tipo


def _medidas():
    try:
        with open(MEDIDAS, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def anotar_medida(modelo, ctx, tam, tam_vram=None):
    """Guarda el tamaño cargado con ese contexto. 4 dic 2026 (qwen4-32k): sólo si el modelo está entero en la GPU; con
    parte en la CPU el tamaño mezcla RAM y VRAM (36 GB a 128k) y la pendiente salía de 175 KB/token."""
    if tam_vram is not None and int(tam_vram) < int(tam) * 0.98:
        return
    d = _medidas()
    m = d.setdefault(str(modelo).removesuffix(":latest"), {})
    if m.get(str(ctx)) == int(tam):
        return
    m[str(ctx)] = int(tam)
    try:
        os.makedirs(os.path.dirname(MEDIDAS), exist_ok=True)
        with open(MEDIDAS, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1)
    except OSError:
        pass


def _puntos(modelo, total=None):
    """Medidas (ctx, tamaño) del modelo, sin las que no caben en la gráfica (guardadas antes del 4 dic 2026 con parte del
    modelo en la CPU)."""
    p = sorted((int(c), int(t)) for c, t in _medidas().get(str(modelo).removesuffix(":latest"), {}).items())
    return [x for x in p if not total or x[1] < total]


def kv_medido(modelo, total=None):
    """Bytes por token medidos (pendiente del tamaño cargado entre contextos), o None con menos de dos medidas."""
    p = _puntos(modelo, total)
    if len(p) < 2 or p[-1][0] - p[0][0] < 16384:
        return None
    return max(256.0, (p[-1][1] - p[0][1]) / (p[-1][0] - p[0][0])) * 1.25


def elegir_ctx(url_ollama, modelo, minimo, tope_modelo, en=False, suelo=None):
    """num_ctx para 'modelo' según la VRAM libre: (ctx, motivo). Lo normal es no bajar de 'minimo' (la guía, las
    herramientas, la respuesta y un mínimo de historial); el motivo se enseña en el panel.
    4 dic 2026 (qwen4-32k, Qwen4 35B-A3B en la RX 7900 XTX): sus 36 GB llevan 13,4 GB de tabla per-layer que Ollama deja
    en la RAM (mmap). Se contaban los 36 GB como VRAM y el contexto salía mal; a 48k ya no cabía y el 39 % del modelo
    pasaba a la CPU (escritura a la mitad). Ahora: (1) sin cargar, se parte de la última medida entera en la GPU en vez
    del peso del disco; (2) si el modelo tiene pesos fuera de la gráfica (peso en disco > tamaño cargado), el margen es
    MARGEN_VRAM_PARCIAL, porque el ajuste de llama.cpp saca capas a la CPU antes de llenar la VRAM; (3) si ni 'minimo'
    cabe y se da 'suelo' (sistema + herramientas + respuesta + algo de historial), se baja hasta lo que cabe sin pasar
    de 'suelo': se recorta historial antes que mandar parte del modelo a la CPU."""
    tx = (lambda es, en_: en_) if en else (lambda es, en_: es)
    tope = int(min(tope_modelo or minimo, CTX_TECHO))
    if not ctx_auto():
        return minimo, tx("ASTROPILOT_CTX_AUTO=0: el justo para la guía y las herramientas",
                          "ASTROPILOT_CTX_AUTO=0: just enough for the guide and the tools")
    ps = (_json(url_ollama + "/api/ps") or {}).get("models")
    m = next((x for x in ps or [] if (x.get("name") or "") in (modelo, modelo + ":latest")), None)
    e = ELEGIDO.get(modelo)
    fuera = bool(m is not None and m.get("size") and m.get("size_vram") is not None
                 and m["size_vram"] < m["size"] * 0.98)          # parte del modelo ya en la CPU
    if e and e["minimo"] >= minimo and (m is None and time.time() - e["t"] < 60 or
                                        m is not None and m.get("context_length") == e["ctx"] and not fuera):
        return e["ctx"], e["motivo"]
    if m is not None and m.get("context_length") and m.get("size"):
        anotar_medida(modelo, m["context_length"], m["size"], m.get("size_vram"))
    gpu = _gpu()
    total = (gpu or {}).get("total")
    bpt, tipo = kv_por_token(url_ollama, modelo)
    medido = kv_medido(modelo, total)
    if medido:
        bpt, tipo = medido, tipo + tx(" medido", " measured")
    if not gpu or not gpu.get("total") or not bpt:
        motivo = tx("sin lectura de la VRAM o de la memoria por token: el justo",
                    "no VRAM or per-token memory reading: just enough")
        ELEGIDO[modelo] = dict(ctx=minimo, motivo=motivo, minimo=minimo, t=time.time())
        return minimo, motivo
    libre = gpu["total"] - gpu["vram"]
    peso = next((x.get("size") for x in (_json(url_ollama + "/api/tags") or {}).get("models") or []
                 if (x.get("name") or "") in (modelo, modelo + ":latest")), None) or 0
    puntos = _puntos(modelo, total)
    ref = puntos[-1] if puntos else None                 # (ctx, tamaño) medido con el modelo entero en la GPU
    parcial = bool(peso and ((m is not None and m.get("size") and peso > m["size"] * 1.1)
                             or (ref and peso > ref[1] * 1.1)))
    margen = MARGEN_VRAM_PARCIAL if parcial else MARGEN_VRAM
    if m is not None and m.get("context_length"):
        c0 = int(m["context_length"])
        maximo = c0 + (libre - margen) / bpt
        if fuera:                                        # ya tiene parte en la CPU: bajar, no subir
            maximo = min(maximo, c0 - 8192)
        else:                                            # cabe entero con c0: no hace falta bajar
            maximo = max(maximo, c0)
        base = tx(f"cargado a {round(c0 / 1024)}k, {libre / GIB:.1f} GB libres".replace(".", ","),
                  f"loaded at {round(c0 / 1024)}k, {libre / GIB:.1f} GB free")
        if fuera:
            base += tx(", parte en la CPU", ", partly on the CPU")
    elif ref:                                            # medido entero en la GPU: con eso cabe; el margen, sólo para subir
        holgura = libre - ref[1]
        maximo = ref[0] + (max(0.0, holgura - margen) if holgura >= MARGEN_MEDIDO else holgura - MARGEN_MEDIDO) / bpt
        base = tx(f"{libre / GIB:.1f} GB libres, medido {ref[1] / GIB:.1f} GB a {round(ref[0] / 1024)}k".replace(".", ","),
                  f"{libre / GIB:.1f} GB free, measured {ref[1] / GIB:.1f} GB at {round(ref[0] / 1024)}k")
    else:
        maximo = (libre - margen - peso - SOBRECARGA) / bpt if peso else 0
        base = tx(f"{libre / GIB:.1f} GB libres, pesos {peso / GIB:.1f} GB".replace(".", ","),
                  f"{libre / GIB:.1f} GB free, weights {peso / GIB:.1f} GB")
    if parcial:
        base += tx(", pesos en parte en la RAM", ", weights partly in RAM")
    cabe = int(maximo // 8192) * 8192
    if suelo and cabe < minimo and (m is not None or ref):
        ctx = max(int(suelo), cabe)                      # recorta historial antes que mandar capas a la CPU
    else:
        ctx = max(minimo, min(tope, cabe))
    porque = (tx("tope del modelo", "model limit") if tope == tope_modelo else tx("tope 128k", "128k cap")) \
        if ctx == tope else tx(f"deja ~{margen / GIB:.1f} GB libres".replace(".", ","),
                               f"leaves ~{margen / GIB:.1f} GB free") if ctx > minimo else \
        tx("no cabe el justo: menos historial", "just enough does not fit: less history") if ctx < minimo else \
        tx("no cabe más: el justo", "no room for more: just enough")
    motivo = f"{base}, KV {tipo} {bpt / 1024:.1f} KB/token → {round(ctx / 1024)}k ({porque})"
    if not en:
        motivo = motivo.replace(f"{bpt / 1024:.1f}", f"{bpt / 1024:.1f}".replace(".", ","))
    ELEGIDO[modelo] = dict(ctx=ctx, motivo=motivo, minimo=minimo, t=time.time())
    return ctx, motivo


# --- Cambio automático Ollama ⇄ Strata (30 nov 2026, Rafael: «cuando se selecciona uno u otro, ¿no se puede hacer
# un stop automático del otro?»; 17 dic 2026: Strata en lugar del llama-server de RDNA-FAST). Los dos no caben a la vez
# en la RX 7900: al elegir Strata se descarga lo que tenga Ollama en la gráfica (keep_alive 0) y, si Strata no responde,
# se arranca (sin ventana, con su config); al elegir Ollama, Strata descarga su modelo (POST /unload) sin cerrar el
# servidor. Si la URL de Strata no es la de este PC en el puerto 8080 no se arranca ni se descarga nada: sólo Ollama.
# Lo llaman el desplegable (en un hilo) y el motor justo antes de cada turno local. ASTROPILOT_CAMBIO_AUTO=0 lo apaga.
# Config: variable STRATA_CONFIG, o "strata_config" en ~/.sirilastropilot/config.json (o en el de ~/.setiastropilot), o
# %LOCALAPPDATA%\Strata\strata-qwen4-35b-a3b-ud-iq4_xs.json. Salida en ~/.sirilastropilot/strata.log.
_CAMBIO = threading.Lock()
PUERTO_RDNA = 8080                          # Strata
_SIN_VENTANA = 0x08000000                   # CREATE_NO_WINDOW
_GRUPO_NUEVO = 0x00000200                   # CREATE_NEW_PROCESS_GROUP
LOG_RDNA = os.path.join(os.path.expanduser("~"), ".sirilastropilot", "strata.log")
if sys.platform == "win32":
    _LOCAL = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    _STRATA_CONTROL = os.path.join(_LOCAL, "Programs", "Strata", "control")
else:                                       # Linux (19 dic 2026): ~/.local/share/Strata, o STRATA_CONTROL
    _LOCAL = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    _STRATA_CONTROL = os.path.join(_LOCAL, "Strata", "control")
STRATA_CONTROL = os.environ.get("STRATA_CONTROL") or _STRATA_CONTROL


def cambio_auto():
    return os.environ.get("ASTROPILOT_CAMBIO_AUTO", "1").strip().lower() not in ("0", "no", "false", "off")


def _raiz(url):
    from urllib.parse import urlsplit
    u = urlsplit(url)
    return f"{u.scheme}://{u.netloc}", (u.hostname or ""), u.port


def rdna_gestionable(url_rdna):
    """Sólo se arranca o descarga Strata si la URL es la de este PC en el puerto 8080."""
    _, host, puerto = _raiz(url_rdna)
    return host in ("127.0.0.1", "localhost", "::1") and puerto == PUERTO_RDNA


def rdna_sano(url_rdna, timeout=2.0):
    """Strata responde /health 200 cuando está listo (como llama-server)."""
    return _get(_raiz(url_rdna)[0] + "/health", timeout) is not None


def ollama_cargados(url_ollama):
    try:
        modelos = json.loads(_get(url_ollama + "/api/ps") or "{}").get("models") or []
        return [m.get("name") or m.get("model") for m in modelos if isinstance(m, dict)]
    except Exception:
        return []


def descargar_ollama(url_ollama, espera=15.0):
    """keep_alive 0 a cada modelo cargado y espera a que /api/ps quede vacío. Devuelve los descargados ([] si no había
    nada o si Ollama no está arrancado)."""
    nombres = [n for n in ollama_cargados(url_ollama) if n]
    for nm in nombres:
        try:
            req = urllib.request.Request(url_ollama + "/api/generate",
                                         data=json.dumps({"model": nm, "keep_alive": 0}).encode("utf-8"),
                                         headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=espera).read()
        except Exception:
            pass
    t0 = time.time()
    while nombres and ollama_cargados(url_ollama) and time.time() - t0 < espera:
        time.sleep(0.5)
    return nombres


# --- La gráfica para las herramientas de IA del programa (4 dic 2026, M31 en SASpro con qwen4-32k: la deconvolución de
# Cosmic Clarity necesitó VRAM, Windows pasó 5,7 GB del modelo a la memoria compartida y Qwen escribía a 20 tok/s en vez
# de 45; Rafael: «¿podríamos descargar algo cuando SAS use procesos que necesiten VRAM?»). Antes de mandar al puente una
# herramienta que usa la GPU (Cosmic Clarity, StarNet, GraXpert, SyQon), si quedan menos de VRAM_HERRAMIENTA libres, se
# descarga el modelo de Ollama (keep_alive 0); la petición siguiente lo vuelve a cargar (~15–25 s con los pesos en la
# caché de Windows). Sólo con Ollama: RDNA-FAST perdería su caché de prompt. ASTROPILOT_LIBERAR_VRAM=0 lo apaga;
# ASTROPILOT_VRAM_HERRAMIENTA_GB cambia el umbral.
HERRAMIENTAS_GPU = {
    # SASpro
    "gradienteCandidatos", "ruidoCandidatos", "nitidezCandidatos", "deconvolucionCandidatos", "separarEstrellas",
    "combinarCometaEstrellas",
    # Siril (gradienteCandidatos y separarEstrellas, arriba)
    "estrellasCandidatos", "nitidezLineal", "reducirRuidoCandidatos", "reducirEstrellasCandidatos", "apilarCometa",
}


def liberar_vram():
    return os.environ.get("ASTROPILOT_LIBERAR_VRAM", "1").strip().lower() not in ("0", "no", "false", "off")


def vram_herramienta():
    try:
        return float(os.environ.get("ASTROPILOT_VRAM_HERRAMIENTA_GB", "4").replace(",", ".")) * GIB
    except ValueError:
        return 4.0 * GIB


def liberar_para(url_ollama, nombre, args=None, aviso=None, en=False):
    """Descarga el modelo de Ollama si 'nombre' usa la GPU y queda poca VRAM libre. Devuelve los descargados ([] si
    nada). Nunca lanza: si no puede leer la VRAM, no hace nada."""
    if nombre not in HERRAMIENTAS_GPU or not liberar_vram():
        return []
    if nombre == "gradienteCandidatos" and isinstance(args, dict) and args.get("usar_graxpert") is False:
        return []
    try:
        if not ollama_cargados(url_ollama):
            return []
        gpu = _gpu()
        if not gpu or not gpu.get("total"):
            return []
        libre = gpu["total"] - gpu["vram"]
        if libre >= vram_herramienta():
            return []
        fuera = descargar_ollama(url_ollama)
        if fuera and aviso:
            l = f"{libre / GIB:.1f}"
            aviso((f"{nombre} uses the GPU and only {l} GB were free: unloaded {', '.join(fuera)} from the GPU; it "
                   "reloads on the next request.") if en else
                  (f"{nombre} usa la GPU y sólo quedaban {l.replace('.', ',')} GB libres: descargo {', '.join(fuera)} "
                   "de la gráfica; se vuelve a cargar en la petición siguiente."))
        return fuera
    except Exception:
        return []


PUERTO_STRATA = 8080


def es_strata(url_local):
    """El motor local de la API (RDNA_FAST_URL) es Strata: este PC, puerto 8080 (7 dic 2026)."""
    from urllib.parse import urlsplit
    try:
        u = urlsplit(url_local or "")
        return u.hostname in ("127.0.0.1", "localhost", "::1") and u.port == PUERTO_STRATA
    except Exception:
        return False


def liberar_strata(url_local, nombre, args=None, aviso=None, en=False):
    """Como liberar_para, para Strata (7 dic 2026, pasada M31 con Qwen4): Strata deja ~0,6 GB libres de la RX 7900.
    Antes de una herramienta de GPU, POST /unload: descarga el modelo sin cerrar el servidor y la petición siguiente
    lo vuelve a cargar sola (~40 s, y relee el historial). Sólo con Strata en este PC; RDNA-FAST y Ollama, igual que
    antes. Devuelve True si lo descargó. Nunca lanza."""
    if not es_strata(url_local) or nombre not in HERRAMIENTAS_GPU or not liberar_vram():
        return False
    if nombre == "gradienteCandidatos" and isinstance(args, dict) and args.get("usar_graxpert") is False:
        return False
    try:
        gpu = _gpu()
        if gpu and gpu.get("total") and gpu["total"] - gpu["vram"] >= vram_herramienta():
            return False
        base = url_local.rstrip("/")
        base = base[:-3] if base.endswith("/v1") else base
        req = urllib.request.Request(base + "/unload", data=b"{}", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as f:
            estado = json.loads(f.read().decode("utf-8") or "{}").get("status")
        if estado != "unloaded":
            return False
        if aviso:
            aviso((f"{nombre} uses the GPU: Strata unloaded its model; it reloads on the next request (~40 s).") if en else
                  (f"{nombre} usa la GPU: Strata descarga el modelo; se vuelve a cargar en la petición siguiente (~40 s)."))
        return True
    except Exception:
        return False


def _pid_en_puerto(puerto):
    """PID del proceso que escucha en localhost:puerto (netstat -ano), o None. Fuera de Windows sólo se sabe si hay
    alguien escuchando: devuelve -1 (verdadero) en ese caso."""
    if sys.platform != "win32":
        import socket
        try:
            socket.create_connection(("127.0.0.1", puerto), timeout=0.5).close()
            return -1
        except OSError:
            return None
    try:
        p = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, timeout=10,
                           encoding="oem", errors="replace", creationflags=_SIN_VENTANA)   # consola en cp850
    except Exception:
        return None
    for ln in (p.stdout or "").splitlines():
        c = ln.split()
        if len(c) >= 5 and c[0].upper() == "TCP" and c[1].rsplit(":", 1)[-1] == str(puerto) \
                and c[1].rsplit(":", 1)[0] in ("127.0.0.1", "0.0.0.0") and c[4].isdigit() \
                and c[3].upper() in ("LISTENING", "ESCUCHANDO"):
            return int(c[4])
    return None


def _nombre_proceso(pid):
    if sys.platform != "win32":
        return None
    try:
        p = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, timeout=10,
                           encoding="oem", errors="replace", creationflags=_SIN_VENTANA)
        m = re.match(r'"([^"]+)","(\d+)"', (p.stdout or "").strip())
        return m.group(1) if m and int(m.group(2)) == pid else None
    except Exception:
        return None


def parar_rdna(url_rdna):
    """Strata descarga su modelo (POST /unload) y deja libre la gráfica sin cerrar el servidor; la petición siguiente lo
    vuelve a cargar. True si lo descargó."""
    if not rdna_gestionable(url_rdna):
        return False
    try:
        req = urllib.request.Request(_raiz(url_rdna)[0] + "/unload", data=b"{}",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as f:
            return json.loads(f.read().decode("utf-8") or "{}").get("status") == "unloaded"
    except Exception:
        return False


def config_strata():
    """Config de Strata (variable, config.json de Siril o de SASpro, o la de siempre); None si no existe."""
    cands = [os.environ.get("STRATA_CONFIG", "")]
    for d in (".sirilastropilot", ".setiastropilot"):
        try:
            with open(os.path.join(os.path.expanduser("~"), d, "config.json"), encoding="utf-8") as f:
                cands.append(str(json.load(f).get("strata_config") or ""))
        except Exception:
            pass
    cands.append(os.path.join(_LOCAL, "Strata", "strata-qwen4-35b-a3b-ud-iq4_xs.json"))
    return next((c for c in cands if c and os.path.isfile(c)), None)


def python_strata():
    """Python con la que se lanza Strata: STRATA_PYTHON, la que trae su carpeta (python/python.exe en Windows;
    python/bin/python3 o .venv/bin/python en Linux) o, fuera de Windows, python3 del sistema. None si no hay."""
    import shutil
    cands = [os.environ.get("STRATA_PYTHON", "")]
    if sys.platform == "win32":
        cands.append(os.path.join(STRATA_CONTROL, "python", "python.exe"))
    else:
        cands += [os.path.join(STRATA_CONTROL, "python", "bin", "python3"), os.path.join(STRATA_CONTROL, ".venv", "bin", "python"),
                  os.path.join(STRATA_CONTROL, "venv", "bin", "python")]
        if os.path.isfile(os.path.join(STRATA_CONTROL, "serve", "server.py")):
            cands.append(shutil.which("python3") or "")
    return next((c for c in cands if c and os.path.isfile(c)), None)


def arrancar_rdna(url_rdna, avisar, en=False, espera=240.0):
    """Si Strata no está sano, lo arranca (proceso aparte sin ventana) y espera a /health 200. True si queda sano.
    Si ya hay alguien en el puerto (Strata cargando), sólo espera."""
    if rdna_sano(url_rdna):
        return True
    if not rdna_gestionable(url_rdna):
        return False
    if not _pid_en_puerto(PUERTO_RDNA):
        cfg = config_strata()
        py = python_strata()
        if not cfg or not py:
            avisar("No encuentro Strata o su config (STRATA_CONFIG o «strata_config» en config.json)."
                   if not en else "Strata or its config not found (STRATA_CONFIG or \"strata_config\" in config.json).")
            return False
        env = dict(os.environ, PYTHONUTF8="1")
        for v in ("HIP_VISIBLE_DEVICES", "ROCR_VISIBLE_DEVICES"):   # -1 en alguna de las dos no deja arrancar el motor
            env.pop(v, None)
        try:
            os.makedirs(os.path.dirname(LOG_RDNA), exist_ok=True)
            with open(LOG_RDNA, "ab") as salida:
                subprocess.Popen([py, os.path.join("serve", "server.py"), "--engine", "strata", "--config", cfg,
                                  "--port", str(PUERTO_RDNA)], stdin=subprocess.DEVNULL, stdout=salida,
                                 stderr=subprocess.STDOUT, cwd=STRATA_CONTROL, env=env,
                                 **({"creationflags": _SIN_VENTANA | _GRUPO_NUEVO} if sys.platform == "win32"
                                    else {"start_new_session": True}))
        except Exception as e:
            avisar(f"No pude arrancar Strata: {e}" if not en else f"Could not start Strata: {e}")
            return False
    avisar("Cargando Strata…" if not en else "Loading Strata…")
    t0 = time.time()
    while time.time() - t0 < espera:
        if rdna_sano(url_rdna):
            avisar(f"Strata listo ({time.time() - t0:.0f} s)." if not en
                   else f"Strata ready ({time.time() - t0:.0f} s).")
            return True
        time.sleep(2)
    avisar(f"Strata no respondió en {espera:.0f} s (salida en {LOG_RDNA})." if not en
           else f"Strata did not answer in {espera:.0f} s (output in {LOG_RDNA}).")
    return False


# --- Pyroclast (28 dic 2026, Rafael: «conecta»): motor HIP de Qwen4 en este PC, puerto 8083, API compatible con OpenAI.
# Medido el 28 dic (RDNA-FAST\medicion\pyroclast_qwen4_20261228.md): con --reserve 13 --table disk lee ~3× y escribe
# ~1,8× que Strata con 12,4 GiB de VRAM y 20–22 GB de RAM. No tiene /unload: para dejar la gráfica a Ollama o a Strata
# se cierra el proceso (sólo si el puerto lo tiene pyroclast.exe), y al volver a elegirlo se arranca (~20 s).
# HIP_VISIBLE_DEVICES=0 sólo en su proceso: con la variable de usuario -1 (o sin ella, viendo la gráfica integrada)
# HIP falla con el error 719. Config: PYROCLAST_EXE, PYROCLAST_GGUF, PYROCLAST_PLE, PYROCLAST_ARGS, o "pyroclast"
# {exe, gguf, ple, args} en ~/.sirilastropilot/config.json (o en el de ~/.setiastropilot). Salida en ~/.sirilastropilot/pyroclast.log.
# 28 dic 2026: el plugin de LM Studio (Video IA\Qwen4\pyroclast-lmstudio) usa su propio Pyroclast en 8084 con la Heretic.
# Aquí sólo vale el modelo de config_pyro (el original de D:): si en 8083 hay otro, se cierra; y antes de arrancar el
# nuestro se cierra cualquier otro pyroclast.exe, porque dos no caben en la gráfica (el plugin hace lo mismo con éste).
PUERTO_PYRO = 8083
LOG_PYRO = os.path.join(os.path.expanduser("~"), ".sirilastropilot", "pyroclast.log")
PYRO_ARGS = "--reserve 13 --table disk"
_QWEN4 = os.path.join("D:" + os.sep, "IA", "modelos", "qwen4")
PYRO_DEFECTO = {
    "exe": os.path.join(os.path.expanduser("~"), "Pyroclast", "target", "release",
                        "pyroclast.exe" if sys.platform == "win32" else "pyroclast"),
    "gguf": os.path.join(_QWEN4, "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf"),
    "ple": os.path.join(_QWEN4, "engram", "Qwen4-35B-A3B-engram-Q8_0.gguf_file"),
    "args": PYRO_ARGS,
}


def pyro_gestionable(url_pyro):
    """Sólo se arranca o se cierra Pyroclast si la URL es la de este PC en el puerto 8083."""
    if not url_pyro:
        return False
    _, host, puerto = _raiz(url_pyro)
    return host in ("127.0.0.1", "localhost", "::1") and puerto == PUERTO_PYRO


def pyro_sano(url_pyro, timeout=2.0):
    """/health 200 cuando ha cargado (503 mientras carga, como llama-server)."""
    return _get(_raiz(url_pyro)[0] + "/health", timeout) is not None


def pyro_modelo(url_pyro, timeout=2.0):
    """Nombre del modelo que sirve Pyroclast (/health «model»: el GGUF sin «-00001-of-0000N»), o "" si no lo dice."""
    try:
        return str(json.loads(_get(_raiz(url_pyro)[0] + "/health", timeout) or "{}").get("model") or "")
    except Exception:
        return ""


def nombre_servido(gguf):
    """El nombre con que Pyroclast sirve un GGUF (como served_name de Pyroclast)."""
    n = os.path.basename(gguf or "")
    n = n[:-5] if n.lower().endswith(".gguf") else n
    return n.split("-00001-of-")[0]


def cerrar_todos_pyro():
    """28 dic 2026 (Rafael: «que el LM Studio use la Heretic … y el AstroPilot la de D:»): el plugin de LM Studio tiene su
    Pyroclast en 8084 con la Heretic; no caben dos en la gráfica. Cierra cualquier pyroclast.exe (sólo en Windows).
    True si había alguno."""
    if sys.platform != "win32":
        return False
    try:
        p = subprocess.run(["taskkill", "/IM", "pyroclast.exe", "/T", "/F"], capture_output=True, timeout=20,
                           creationflags=_SIN_VENTANA)
    except Exception:
        return False
    if p.returncode == 0:
        time.sleep(3)
        return True
    return False


def config_pyro():
    """exe, gguf, ple y args de Pyroclast: variables, "pyroclast" en config.json de Siril o de SASpro, o lo medido."""
    c = dict(PYRO_DEFECTO)
    for d in (".setiastropilot", ".sirilastropilot"):          # el de Siril manda si están los dos
        try:
            with open(os.path.join(os.path.expanduser("~"), d, "config.json"), encoding="utf-8") as f:
                j = json.load(f).get("pyroclast")
            if isinstance(j, dict):
                c.update({k: str(v) for k, v in j.items() if k in c and v is not None})
        except Exception:
            pass
    for k, var in (("exe", "PYROCLAST_EXE"), ("gguf", "PYROCLAST_GGUF"), ("ple", "PYROCLAST_PLE"), ("args", "PYROCLAST_ARGS")):
        if os.environ.get(var) is not None:
            c[k] = os.environ[var]
    return c


def _puerto_abierto(puerto):
    import socket
    try:
        socket.create_connection(("127.0.0.1", puerto), timeout=0.5).close()
        return True
    except OSError:
        return False


def arrancar_pyro(url_pyro, avisar, en=False, espera=240.0):
    """Si Pyroclast no está sano, lo arranca (sin ventana) y espera a /health 200. True si queda sano. Si ya hay
    alguien en el puerto (cargando), sólo espera."""
    c = config_pyro()
    if pyro_sano(url_pyro):
        modelo, quiero = pyro_modelo(url_pyro), nombre_servido(c["gguf"])
        if not modelo or modelo == quiero or not pyro_gestionable(url_pyro):
            return True
        avisar((f"En el puerto {PUERTO_PYRO} hay otro modelo ({modelo}); lo cierro y arranco {quiero}." if not en
                else f"Port {PUERTO_PYRO} serves another model ({modelo}); closing it and starting {quiero}."))
        cerrar_todos_pyro()
    if not pyro_gestionable(url_pyro):
        return False
    if not _puerto_abierto(PUERTO_PYRO):
        if cerrar_todos_pyro():                                    # el de LM Studio (8084, Heretic)
            avisar("Pyroclast de LM Studio cerrado (no caben dos en la gráfica)." if not en
                   else "LM Studio's Pyroclast closed (two do not fit in the GPU).")
        falta = [c[k] for k in ("exe", "gguf") if not os.path.isfile(c[k])]
        if c.get("ple") and not os.path.isfile(c["ple"]):
            falta.append(c["ple"])
        if falta:
            avisar(("No encuentro lo que necesita Pyroclast: " if not en else "Pyroclast files not found: ") + ", ".join(falta))
            return False
        orden = [c["exe"], "serve", "--model", c["gguf"]] + (["--ple", c["ple"]] if c.get("ple") else []) + \
                ["--port", str(PUERTO_PYRO)] + (c.get("args") or "").split()
        env = dict(os.environ, HIP_VISIBLE_DEVICES="0")             # la RX 7900; -1 o la integrada: error 719
        env.pop("ROCR_VISIBLE_DEVICES", None)
        try:
            os.makedirs(os.path.dirname(LOG_PYRO), exist_ok=True)
            with open(LOG_PYRO, "ab") as salida:
                salida.write(("\n=== " + time.strftime("%Y-%m-%d %H:%M:%S") + " " + " ".join(orden) + "\n").encode("utf-8"))
                salida.flush()
                subprocess.Popen(orden, stdin=subprocess.DEVNULL, stdout=salida, stderr=subprocess.STDOUT,
                                 cwd=os.path.dirname(os.path.dirname(os.path.dirname(c["exe"]))) or None, env=env,
                                 **({"creationflags": _SIN_VENTANA | _GRUPO_NUEVO} if sys.platform == "win32"
                                    else {"start_new_session": True}))
        except Exception as e:
            avisar(f"No pude arrancar Pyroclast: {e}" if not en else f"Could not start Pyroclast: {e}")
            return False
    avisar("Cargando Pyroclast…" if not en else "Loading Pyroclast…")
    t0 = time.time()
    while time.time() - t0 < espera:
        if pyro_sano(url_pyro):
            avisar(f"Pyroclast listo ({time.time() - t0:.0f} s)." if not en
                   else f"Pyroclast ready ({time.time() - t0:.0f} s).")
            return True
        time.sleep(2)
    avisar(f"Pyroclast no respondió en {espera:.0f} s (salida en {LOG_PYRO})." if not en
           else f"Pyroclast did not answer in {espera:.0f} s (output in {LOG_PYRO}).")
    return False


def parar_pyro(url_pyro):
    """Cierra Pyroclast para dejar la gráfica (no tiene /unload). Sólo en Windows y sólo si el puerto 8083 lo tiene
    pyroclast.exe. True si lo cerró."""
    if not pyro_gestionable(url_pyro) or sys.platform != "win32" or not _puerto_abierto(PUERTO_PYRO):
        return False
    pid = _pid_en_puerto(PUERTO_PYRO)
    if not pid or pid < 0 or (_nombre_proceso(pid) or "").lower() != "pyroclast.exe":
        return False
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=20,
                       creationflags=_SIN_VENTANA)
    except Exception:
        return False
    t0 = time.time()
    while _puerto_abierto(PUERTO_PYRO) and time.time() - t0 < 15:
        time.sleep(0.5)
    return not _puerto_abierto(PUERTO_PYRO)


def preparar_local(proveedor, url_ollama, url_rdna, avisar, en=False, url_pyro=""):
    """Deja la gráfica para 'proveedor' ("rdna" = Strata, "pyro" = Pyroclast u "ollama"): descarga o cierra los otros
    y, con Strata o Pyroclast, lo arranca si hace falta. Con el cerrojo, el desplegable y el turno no lo hacen a la vez
    (el turno espera a que acabe la carga). 'avisar(texto)' pinta en el chat. Nunca lanza: lo que falle se avisa y el
    turno sigue como antes."""
    if not cambio_auto() or proveedor not in ("rdna", "ollama", "pyro"):
        return
    para = {"rdna": "Strata", "pyro": "Pyroclast", "ollama": "Ollama"}[proveedor]
    with _CAMBIO:
        try:
            if proveedor != "ollama":
                fuera = descargar_ollama(url_ollama)
                if fuera:
                    avisar(("Ollama descargado: " if not en else "Ollama unloaded: ") + ", ".join(fuera) + ".")
            if proveedor != "rdna" and rdna_gestionable(url_rdna) and _puerto_abierto(PUERTO_RDNA):
                if parar_rdna(url_rdna):
                    avisar(f"Strata ha descargado su modelo (la gráfica queda para {para})." if not en
                           else f"Strata unloaded its model (the GPU is left for {para}).")
            if proveedor != "pyro" and (parar_pyro(url_pyro) | cerrar_todos_pyro()):   # también el de LM Studio
                avisar(f"Pyroclast cerrado (la gráfica queda para {para})." if not en
                       else f"Pyroclast closed (the GPU is left for {para}).")
            if proveedor == "rdna":
                arrancar_rdna(url_rdna, avisar, en)
            elif proveedor == "pyro":
                arrancar_pyro(url_pyro, avisar, en)
        except Exception as e:
            avisar(f"Cambio automático de motor local: {type(e).__name__}: {e}")
