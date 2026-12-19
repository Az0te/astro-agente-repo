# AstroPilot: agente de astrofotografía para Siril y Seti Astro Suite Pro

> **English: full README in [README.en.md](README.en.md).** An AI assistant (Claude, Codex, a local model through Ollama, or free APIs) that processes deep-sky images in **Siril** and **Seti Astro Suite Pro (SASpro)** with you, following a detailed processing guide in Spanish (the assistant answers in the language you write in). Independent project, not affiliated with Anthropic or with the authors of Siril or SASpro.

> [!WARNING]
> **La parte de PixInsight está retirada** (PiAstroPilot, PiAstroPilot Lite y su servidor MCP).
> La licencia PCL 3.0 (sección 4.d) no permite que un agente externo ejecute funciones en PixInsight, y Pleiades Astrophoto ha confirmado que no concede excepciones. No habrá más versiones ni soporte. AstroPilot continúa con Siril y Seti Astro Suite Pro.

Funciona en **Windows** y, en beta sin probar, en **[Linux](#instalación-en-linux-beta-sin-probar)**. Este proyecto permite que un asistente de IA procese astrofotografías de cielo profundo en Siril y en SASpro **trabajando contigo**: tú decides y supervisas, la IA ejecuta, mide y propone.

Incluye estas partes:

- **[SirilAstroPilot](siril/README.md)** (`siril/`): el asistente para **Siril**, con chat dentro del programa y servidor MCP. Ver [SirilAstroPilot](#sirilastropilot).
- **[SetiAstroPilot](sas/README.md)** (`sas/`): el asistente para **Seti Astro Suite Pro (SASpro)**, con chat dentro del programa y servidor MCP. Ver [SetiAstroPilot](#setiastropilot).
- **Guía de procesado** (`guia/`): un manual detallado, en español, que Claude carga como *skill*. El asistente responde en el idioma en que se le pregunte (inglés o cualquier otro), aunque la guía esté en español. Está ordenada como el flujo de trabajo: 17 pasos de la fase lineal, 11 de la no lineal y anexos (controles de calidad, anti-patrones, flujos por tipo de objeto, glosario, y el cómo de cada programa); cada paso es un fichero con el porqué, los parámetros, la función que lo hace y el control para comprobarlo. Es la parte principal: recoge técnicas, trampas, valores de partida y controles de calidad aprendidos en sesiones reales de procesado.

## Principio

**Ceñirse a los datos, no inventar nada.** La guía obliga a confirmar cualquier estructura débil antes de realzarla, a comparar cada paso con la versión sin tocar y a medir (ringing, núcleos quemados, estrellas) en vez de fiarse sólo de la vista.

## Instalación rápida en Windows

El [instalador](instalar/README.md) lo deja todo listo con un solo script (habla español o inglés según el idioma de Windows; `-Idioma es` o `-Idioma en` para elegirlo). Si aún no tienes el repositorio, abre PowerShell y pega:

```
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/Az0te/astro-agente-repo/main/instalar/instalar.ps1).TrimStart([char]0xFEFF)))
```

Si ya lo tienes, haz doble clic en `instalar\Instalar.cmd`. El script:

- busca Siril y SASpro;
- descarga o actualiza el repositorio en la carpeta que elijas (con Git o con el ZIP);
- comprueba Node.js y, si falta, lo instala con `winget`;
- **te guía para instalar la IA** que elijas, una o varias: **Claude** (la app Claude Desktop, que vale con una cuenta gratis, y Claude Code si tienes suscripción), **Codex**, **local con Ollama** (propone el modelo Qwen según la memoria de tu gráfica) o **Gemini** (abre la página de la clave gratuita y la guarda);
- configura los servidores MCP en Claude Desktop, Claude Code y Codex, la carpeta de scripts de Siril y los lanzadores de SASpro.

Antes de tocar un fichero de configuración guarda una copia `.antes-astropilot`, y con `-Simular` dice lo que haría sin cambiar nada. Para actualizar más adelante, vuelve a ejecutarlo. Opciones y detalles en [`instalar/README.md`](instalar/README.md).

## Instalación en Linux (beta sin probar)

> [!CAUTION]
> **Beta sin probar.** El instalador y el soporte de Linux se han probado solo en un entorno simulado, sin Siril, SASpro ni Claude Desktop reales. Puede fallar. Si lo pruebas, cuéntanos qué pasa en una [issue](https://github.com/Az0te/astro-agente-repo/issues). En Windows nada cambia.

**Antes de empezar**, instala con el gestor de paquetes de tu distribución:

- **Siril 1.4.x** (paquete, Flatpak `org.siril.Siril` o AppImage) y/o **Seti Astro Suite Pro**. Ábrelos una vez y ciérralos, para que creen su configuración.
- **Node.js 18 o superior**, **git** y **curl**. Por ejemplo, Ubuntu/Debian: `sudo apt install nodejs git curl`; Fedora: `sudo dnf install nodejs git curl`; Arch: `sudo pacman -S nodejs git curl`.

**Pasos:**

1. Cierra Siril y SASpro: Siril guarda su configuración al salir y borraría el cambio.
2. Abre una terminal y pega:

   ```
   curl -fsSL https://raw.githubusercontent.com/Az0te/astro-agente-repo/main/instalar/instalar.sh | bash
   ```

   Si ya tienes el repositorio, entra en su carpeta y ejecuta `bash instalar/instalar.sh`. Para ver lo que haría sin cambiar nada, añade `--simular`.
3. El script pregunta la carpeta del repositorio (por defecto `~/astro-agente-repo`) y si quieres instalar **Claude Code** (de pago) y **Ollama** (IA local gratis; con AMD usa ROCm). Después:
   - registra los servidores MCP en Claude Desktop (`~/.config/Claude/claude_desktop_config.json`), Claude Code y Codex;
   - añade `siril/puente` a las carpetas de scripts de Siril (`~/.config/siril/config.*.ini`);
   - copia los lanzadores de SASpro a `~/.local/share/SASpro/scripts`;
   - crea `guia/perfil.md` para que pongas tu equipo.

   Antes de tocar un fichero de configuración guarda una copia `.antes-astropilot`.
4. Si el repositorio no está en `~/astro-agente-repo`, **cierra la sesión y vuelve a entrar**, para que SASpro vea la variable `SETIASTROPILOT_REPO`.
5. **Claude Desktop** (opcional): instala la [beta para Linux](https://claude.com/download), ábrela y vuelve a ejecutar `bash instalar/instalar.sh --solo-mcp`.
6. Abre Siril y lanza **Scripts > SirilAstroPilot**. En SASpro, ve a **Flujos de trabajo > Scripts > Reload Scripts** y lanza **AstroPilot > SetiAstroPilot (chat)**.

**Programas externos** (opcionales): GraXpert, StarNet2, RC Astro CLI y ASTAP se buscan solos en `/opt`, `/usr/local`, `~/Applications`, `~/.local/bin`, `~/bin` y `~`. Si están en otro sitio, pon su ruta en `~/.sirilastropilot/config.json`, por ejemplo:

```json
{ "graxpert": "/opt/GraXpert/GraXpert-linux", "starnet2": "/opt/starnet2/starnet2", "rcastro": "/opt/rc-astro/rc-astro" }
```

**Diferencias con Windows:** no hay dictado por voz (la lectura de respuestas usa `spd-say`). El panel de IA local lee la gráfica por sysfs (AMD) o `nvidia-smi`. Strata se busca en `~/.local/share/Strata/control`, o en otra carpeta con la variable `STRATA_CONTROL`. Opciones del instalador en [`instalar/README.md`](instalar/README.md#linux).

## SirilAstroPilot

El asistente para **Siril** (`siril/`). Es un puente escrito desde cero con sirilpy, más un chat dentro de Siril. Funciona con un modelo local de Ollama (p. ej. Qwen), con Claude o con APIs gratuitas con clave (Gemini, OpenRouter; menos fiables). Sigue la guía común, con el cómo de Siril en el Anexo I. Las herramientas son de una lista blanca y comparan candidatos en cada paso, del apilado a la exportación.

1. Requisitos: Siril 1.4.x (con Python y sirilpy), en Windows o Linux.
2. En Siril, Preferencias > Scripts: añade la carpeta `siril/puente`.
3. Lanza **Scripts > SirilAstroPilot**: arranca el puente y abre el chat.

Detalles e instalación del MCP (Claude Code, Codex) en [`siril/README.md`](siril/README.md).

## SetiAstroPilot

El asistente para **Seti Astro Suite Pro (SASpro)** (`sas/`). El puente corre dentro de SASpro, que ejecuta los scripts de usuario en su propio proceso, y lleva un chat igual que el de Siril: IA local, Claude, Codex o APIs con clave. Sigue la guía común, con el cómo de SASpro en el Anexo K y herramientas de una lista blanca que comparan candidatos en cada paso. Probado de principio a fin en SASpro 1.24.2 con un master de M31.

1. Requisitos: Seti Astro Suite Pro reciente (con el menú Flujos de trabajo > Scripts) y Node.js 18 o superior si se usa por MCP desde Claude Code o Codex.
2. En SASpro, **Scripts > Open Scripts Folder** (en Windows `%LOCALAPPDATA%\SASpro\scripts`, en Linux `~/.local/share/SASpro/scripts`): copia allí `sas/puente/SetiAstroPilot.py` y `sas/puente/SetiAstroPilot_Chat.py`. Si el repositorio no está en `~/astro-agente-repo`, define la variable `SETIASTROPILOT_REPO`.
3. Recarga los scripts y lanza **Flujos de trabajo > Scripts > AstroPilot > SetiAstroPilot (chat)** (en SASpro 1.x, menú Scripts > AstroPilot): arranca el puente y abre el chat.

Detalles, herramientas e instalación del MCP en [`sas/README.md`](sas/README.md).

## Qué IA usar y cómo configurarla

Los chats de Siril y SASpro siguen la misma guía con el modelo que elijas. El [instalador](#instalación-rápida-en-windows) instala Claude, Codex, Ollama con su modelo o la clave de Gemini por ti; abajo está cómo hacerlo a mano.

| IA | Coste | Qué necesitas | Dónde funciona | Fiabilidad con la guía |
|---|---|---|---|---|
| **Claude Desktop** (Anthropic, app) | **gratis** con cuenta de claude.ai, solo con **Sonnet**, cuota pequeña | la app y los servidores MCP en su configuración (el instalador lo hace) | Siril y SASpro hablando con Claude en la app (no en los chats) | la mejor, mientras dure la cuota |
| **Claude Code** (Anthropic) | suscripción o API de pago | Claude Code instalado y con sesión | chats y MCP | la mejor (referencia de la guía) |
| **Codex** (OpenAI) | suscripción de ChatGPT o API | `npm install -g @openai/codex` y `codex login` | chats y MCP | buena |
| **Local con Strata** (Qwen4-35B-A3B, recomendado) | gratis | gráfica AMD RDNA3 con 16–24 GB, 32–64 GB de RAM y un NVMe | chats (proveedor *Strata*) | la mejor de las locales probadas; 128k de contexto en ~11 GB de VRAM |
| **Local con Ollama** (p. ej. Qwen) | gratis | una gráfica con VRAM suficiente (unos 16–24 GB para Qwen de 27–32B) | chats | buena con los modelos grandes; sin enviar nada fuera del PC |
| **Gemini** (Google, API) | **gratis** con límites diarios | una clave de Google AI Studio | chats | **menor**: para probar |
| **OpenRouter** (API) | nivel gratuito con límites | una clave de su web | chats | **menor**; sin probar a fondo |

> **Las APIs gratuitas no son tan fiables como la IA local o las de pago.** Sirven para probar el asistente sin gráfica ni suscripción, pero eligen peor y se saltan reglas. En la prueba del 18 nov 2026 (IC 1396, Siril, «Hasta el final»), Gemini Flash-Lite hizo de principio a fin la parte lineal casi como en el procesado de referencia, pero en la no lineal dejó la nebulosa con un tono lavanda, las estrellas casi apagadas y sin contraste, e inventó tiempos en el informe. Úsalas con **«Elegir yo»** marcado y revisa cada paso. Además, en el nivel gratuito el proveedor puede usar lo que se envía (las medidas y las miniaturas de tus imágenes) para mejorar sus modelos.

### Claude Desktop (gratis)

Para quien no tiene suscripción: **Claude Code no tiene plan gratuito** (si escribes `claude` en una terminal te pedirá suscripción o clave de API), pero la app **Claude Desktop** sí funciona con una cuenta gratis de claude.ai y habla con Siril y SASpro por MCP.

1. Instala [Claude Desktop](https://claude.ai/download) (en Linux, la beta oficial) e inicia sesión (o usa el [instalador](#instalación-rápida-en-windows), opción 1, y responde que no tienes suscripción).
2. Registra los servidores en `%APPDATA%\Claude\claude_desktop_config.json` (en Linux, `~/.config/Claude/claude_desktop_config.json`; el instalador lo hace solo, y `instalar\Claude-MCP.cmd` o `bash instalar/instalar.sh --solo-mcp` hacen solo este paso; los dos guardan una copia `.antes-astropilot`):

   ```json
   {
     "mcpServers": {
       "sirilastropilot": { "command": "node", "args": ["C:/Users/<tu_usuario>/astro-agente-repo/siril/mcp/dist/sirilastropilot-mcp.mjs"],
                            "env": { "SIRILASTROPILOT_COMPACTO": "1" } },
       "setiastropilot": { "command": "node", "args": ["C:/Users/<tu_usuario>/astro-agente-repo/sas/mcp/dist/setiastropilot-mcp.mjs"],
                           "env": { "SETIASTROPILOT_COMPACTO": "1" } }
     }
   }
   ```

   Cierra la app del todo (también en la bandeja) y ábrela otra vez.
3. Con la cuenta gratis, elige **Sonnet** en el selector de modelo de la app y usa solo ese.
4. Abre el programa (con el puente arrancado) antes de empezar la conversación y pide el paso que quieras. **No hace falta añadir `SKILL.md`**: el MCP manda las reglas al conectarse y la ficha de cada paso con `paso()` (ver [Ahorro de tokens](#ahorro-de-tokens-con-el-mcp)).

> **La cuota gratuita es pequeña y puede agotarse a mitad de un procesado**: cada paso manda medidas y miniaturas, y un procesado completo usa muchos mensajes. Cuando se agota hay que esperar unas horas. Para trabajar sin cortes, sigue con [Gemini](#gemini-gratis-con-clave) (gratis con clave, menos fiable) o con [Qwen local](#local-con-ollama) si tu gráfica da, o pasa a una suscripción.

### Claude Code

1. Instala [Claude Code](https://claude.com/claude-code) e inicia sesión (suscripción Pro/Max o clave de API).
2. **Chats de Siril/SASpro**: modelo *Claude (CLI)*. También se puede usar desde una terminal con el MCP (ver `siril/README.md` y `sas/README.md`).

### Codex

1. `npm install -g @openai/codex` y después `codex login`.
2. **Chats de Siril/SASpro**: modelo *Codex (CLI)*. También se puede usar desde una terminal con el MCP (ver `siril/README.md` y `sas/README.md`).

### Local con Ollama

1. Instala [Ollama](https://ollama.com) y descarga un modelo, por ejemplo `ollama pull qwen3:32b`.
2. **Chats de Siril/SASpro**: tus modelos de Ollama salen solos en la lista.

### Modelo local recomendado: Qwen4-35B-A3B con Strata

Es la configuración local que mejor ha ido, medida en una AMD RX 7900 XTX (24 GB) con 64 GB de RAM y pasadas completas de M31 en SASpro (diciembre de 2026). El modelo es **Qwen4-35B-A3B UD-IQ4_XS** (pesos de Unsloth) servido con **Strata**, un motor para gráficas AMD RDNA3 que mantiene en la tarjeta sólo los expertos más usados.

| Motor | Escribe (tok/s) | Contexto | VRAM | Notas |
|---|---|---|---|---|
| **Strata, caché de expertos de 4 GB** (recomendado) | 86–98 | **128k** | **~10,7 GB** | deja media tarjeta libre para SASpro, StarNet o GraXpert |
| Strata, caché automática | ~115 (hasta 150 a 40k) | 128k | ~21,7 GB | llena la tarjeta: sólo si no procesas a la vez |
| llama-server ROCm (RDNA-FAST), todo en la tarjeta | 100–118 | 40k (a 64k ya desborda) | ~22 GB | lee el prompt más rápido (~3000 tok/s a 8k) |
| llama-server con los expertos en RAM | 26–47 | 128k | 12–17 GB | demasiado lento |
| Ollama (`qwen4` a 32k) | ~87 | 32k | — | el más fácil de instalar |

**Configuración recomendada de Strata** (argumentos del motor):

- `--max-context 131072` y `--expert-cache 2520`: 128k de contexto con 4 GB de expertos en la tarjeta (un *slot* ≈ 1,6 MiB; 5040 = 8 GB, unos 13,6 GB de VRAM y 103–114 tok/s). Escribe un 20 % más lento que con la caché automática, pero gasta la mitad de VRAM.
- Tabla *engram* (PLE) **Q8_0** con `--ple-gguf <ruta>\Qwen4-35B-A3B-engram-Q8_0.gguf_file` y **`--ple-io direct`**: la tabla se lee del disco en vez de cargarla en RAM. Misma velocidad, **Strata baja de 38 a 18 GB de RAM** y arranca en 25 s en vez de 57. Hace falta un NVMe. `--ple-io mmap` va casi igual, pero la RAM crece con el uso.
- `--spec 2` (MTP con borrador 2: acierta ~80 %), `--kv int8` y `--prefill 4096`.
- Si el PC tiene gráfica integrada, comprueba que la config dice `"gpu": 0`: el instalador puede elegir la integrada y el motor no arranca.

**En el chat de Siril o SASpro:** proveedor *Strata (local, Qwen4)*. Va a `http://127.0.0.1:8080/v1` sin configurar nada (otra dirección: variable `STRATA_URL`). Al elegirlo, el chat descarga el modelo de Ollama y, si Strata no está en marcha, lo arranca sin ventana con su config (`%LOCALAPPDATA%\Strata\strata-qwen4-35b-a3b-ud-iq4_xs.json`, en Linux `~/.local/share/Strata/…`; otra: variable `STRATA_CONFIG`; en Linux la carpeta del servidor va en `STRATA_CONTROL`); al volver a Ollama, Strata descarga su modelo. El modelo, el contexto y la memoria los fija esa config, no el chat. (Hasta el 17 de diciembre de 2026 este proveedor era *RDNA-FAST*, el llama-server del puerto 1234; se quitó porque Strata va mejor.)

**Requisitos con esta configuración:** con SASpro trabajando a la vez se midieron 15,4 GB de VRAM como máximo (Strata 10,7 + SASpro 2,1) y unos 35 GB de RAM en total. En una gráfica de 16 GB cabe; con 32 GB de RAM va muy justo y necesita un archivo de paginación grande (16 GB o más).

**Resultado:** M31 de principio a fin en SASpro en 67 min, 93 llamadas, exportado sin negros recortados y con las estrellas bien recombinadas (las guardas de `exportarFinal` y `recombinarEstrellas` hicieron rectificar al modelo dos veces).

**Trampas:**
- Nunca dos modelos cargados a la vez (descarga el de Ollama antes de arrancar Strata o llama-server): la VRAM se llena y todo va varias veces más lento.
- Con llama-server, lotes `-b 2048 -ub 2048` leen un 5 % más rápido; con 4096 o más desborda la VRAM y lee a ~400 tok/s.

### Gemini (gratis, con clave)

1. Saca una clave gratis en [aistudio.google.com/apikey](https://aistudio.google.com/apikey), con tu cuenta de Google y sin tarjeta. **No la compartas ni la pegues en chats.**
2. **Chats de Siril y SASpro**: elige *Gemini Flash-Lite (API gratis, rápido)* y pulsa **Clave…** para pegarla. Se guarda solo en tu PC, como variable de entorno de usuario `GEMINI_API_KEY`.
3. **Flash-Lite** responde en segundos. **Flash** razona algo mejor, pero en el nivel gratuito puede tardar minutos por respuesta. Si Google retira un modelo, los chats cambian solos al que indique la API.

Para crear la variable a mano: Inicio > «variables de entorno» > *Editar las variables de entorno de esta cuenta* > **Nueva**, con el nombre `GEMINI_API_KEY` y tu clave como valor.

### OpenRouter (gratis, con clave)

1. Saca la clave en [openrouter.ai/keys](https://openrouter.ai/keys).
2. **Chats de Siril y SASpro**: elige *OpenRouter (API)* y pulsa **Clave…**. Se guarda en `OPENROUTER_API_KEY`.
3. El modelo se cambia con la variable `OPENROUTER_MODELO`, y para Gemini con `GEMINI_MODELO`. El de OpenRouter no ve las previas: trabaja solo con las medidas.

## Ahorro de tokens con el MCP

Desde el 19 dic 2026 el MCP gasta mucho menos por defecto. Medido en SASpro con el mismo recorrido de M31 (abrir, candidatos de gradiente, candidatos de estirado, cerrar), con resultados idénticos en los tres modos ([comparativa](pruebas/comparativa-tokens-2026-12-19.md)):

| Modo | Fijo en cada mensaje | Contexto al final |
|---|---:|---:|
| Antiguo: lista larga de 86 herramientas + skill subida | ~44 400 tokens | ~73 200 |
| Lista completa compacta + skill subida | ~32 700 | ~61 500 |
| Por pasos, previas sueltas (`PLANCHA=0`) | ~600 | ~35 700 |
| **Por pasos + plancha de previas (por defecto)** | **~600** | **~25 000** |

Previas de ese recorrido: 13 680 tokens sueltas (20 imágenes) → 2 793 en plancha (2 imágenes), −80 %. En total, −66 % frente a la forma antigua (≈ 24 970 tokens, contando el resumen de reglas de ~1 965 que llega al conectar).

Cómo funciona:

- **Por pasos.** Con el programa abierto el cliente sólo ve tres herramientas: `estado`, `paso` y `ejecutar`. `paso('L9')` trae la ficha del paso, su fila del anexo y las herramientas del paso con sus parámetros; `ejecutar(funcion, args)` las lanza.
- **Instrucciones al conectar.** El MCP manda un resumen de las reglas de `SKILL.md` (~2 000 tokens), así que **en Claude Desktop ya no hace falta añadir la skill**. Si están configurados los MCP de Siril y de SASpro, sólo lo manda el del programa abierto; el otro, una línea, y las reglas con `paso('reglas')`.
- **Según el programa abierto.** Con el programa cerrado, su MCP sólo ofrece `estado` (~290 tokens).
- **Trabajos largos.** Si el cliente se reinicia a mitad de una herramienta larga, `estado(trabajo=<id>)` recoge el resultado igualmente (el puente guarda las últimas 40 respuestas).
- **Previas en plancha.** En una comparación el modelo recibe **una sola imagen** con la de partida y los 6 mejores candidatos numerados (método, «RECOMENDADO», `no_cumple`; en gradiente, también el gradiente eliminado): en M31, 13 680 → 2 773 tokens de previas (−80 %). Las previas sueltas a tamaño completo se siguen guardando en disco y van en el JSON (`previa`, `previa_quita`, `previa_recorte`) para el dosier y la galería del chat; el modelo ve una en detalle con `verPrevia` (en SASpro también `previa(candidato, rect)` para un recorte nuevo).

Variables del `env` de cada MCP (prefijo `SETIASTROPILOT_` para SASpro, `SIRILASTROPILOT_` para Siril):

| Variable | Por defecto | Qué hace |
|---|---|---|
| (ninguna) | — | Por pasos, instrucciones al conectar y sólo `estado` con el programa cerrado. **Lo recomendado.** |
| `COMPACTO=1` | apagada (el instalador la pone en Claude Desktop) | Descripciones cortas de las herramientas. |
| `COMPLETO=1` | apagada | Lista entera de herramientas en vez de `estado` + `paso` + `ejecutar` (la forma antigua). |
| `SIEMPRE=1` | apagada | Lista entera aunque el programa esté cerrado y sin instrucciones (la usan los chats de Siril y SASpro). |
| `INSTRUCCIONES=0` | encendidas | Sin el resumen de reglas al conectar (entonces hay que añadir la skill). |
| `PLANCHA=0` | encendida | Previas sueltas (una imagen por previa) en vez de la plancha. También en el entorno del programa para su chat. |
| `IMAGENES=n` | 6 | Con `PLANCHA=0`, cuántos candidatos enseñar con previa; 0 quita todas las previas (también la plancha). |

Ejemplo en `%APPDATA%\Claude\claude_desktop_config.json` (Linux: `~/.config/Claude/`; reinicia Claude Desktop del todo después):

```json
"setiastropilot": { "command": "node", "args": ["C:/Users/<tu_usuario>/astro-agente-repo/sas/mcp/dist/setiastropilot-mcp.mjs"],
                    "env": { "SETIASTROPILOT_COMPACTO": "1", "SETIASTROPILOT_IMAGENES": "4" } }
```

Para volver a la forma antigua: `COMPLETO=1` e `INSTRUCCIONES=0`, y añadir `SKILL.md` a la conversación.

## Cargar la guía en tu agente

Los chats de Siril y SASpro ya la cargan solos. Si usas el MCP desde otro cliente:

1. El punto de entrada es `guia/SKILL.md` (núcleo común de reglas e índice, ~4.000 tokens; skill `astro-procesado`) junto con el arranque del anexo del programa (Anexo I para Siril, Anexo K para SASpro); el resto se lee paso a paso.
   - Claude: la carpeta `guia/` como *skill* (con el MCP por pasos no hace falta: ver [Ahorro de tokens](#ahorro-de-tokens-con-el-mcp)).
   - ChatGPT u otro cliente con MCP: [`guia/envolturas/chatgpt.md`](guia/envolturas/chatgpt.md).
   - Modelo local (Ollama): [`guia/envolturas/local.md`](guia/envolturas/local.md).
2. Copia `guia/perfil-ejemplo.md` como `guia/perfil.md` y rellénalo con tu equipo, tu cielo, tus rutas y tus gustos. Ese fichero está excluido de Git.

## Limitaciones conocidas

- La guía se ha probado con una cámara OSC (IMX571) y varios filtros (sin filtro, tribanda y dual band Hα/OIII, SII/OIII y SII/Hβ) y con **cámara monocromo y banda estrecha**: la Nebulosa de la Tarántula (KAF-11000 con rueda de filtros, LRGB + Hα, OIII y SII de 7–8,5 nm, SHO con estrellas de la RGB). Para otros equipos, sus valores son puntos de partida.
## ⚠️ Seguridad

Los puentes de Siril y SASpro no ejecutan código arbitrario: escuchan solo en `127.0.0.1`, cada petición lleva un token (`~/.sirilastropilot/token` o `~/.setiastropilot/token`) y solo el nombre de una herramienta de su lista blanca con sus parámetros. **Ningún modelo escribe ni ejecuta código.** Aun así:

- no compartas ni sincronices las carpetas `~/.sirilastropilot` y `~/.setiastropilot` con servicios en la nube;
- revisa lo que hace la IA, sobre todo antes de guardar o sobrescribir ficheros.

## Cómo contribuir

Lo que más ayuda ahora son **datos y resultados de otros equipos, cielos y tipos de objeto**; no hace falta programar:

- **Casos de prueba**: masters o recortes de tipos de objeto poco probados, con equipo, filtro y cámara.
- **Fallos** con el registro del chat o de la consola.
- **Comparativas** de tu procesado manual frente al del asistente, para calibrar umbrales.
- **Pruebas** con otros modelos de IA, GPU, sistemas o telescopios inteligentes.
- **Mejoras de la guía** por *pull request*: siempre reglas por **tipo de objeto**, nunca para un objeto concreto.

Abre una [*issue*](https://github.com/Az0te/astro-agente-repo/issues/new/choose) con la plantilla que corresponda, o comenta ideas y resultados en [*Discussions*](https://github.com/Az0te/astro-agente-repo/discussions). Los ficheros grandes, mejor con un enlace a Drive o WeTransfer. Todos los detalles (también en inglés) están en [`CONTRIBUTING.md`](CONTRIBUTING.md).

*Contributions are welcome in English too: see [`CONTRIBUTING.md`](CONTRIBUTING.md#how-to-contribute).*

## Créditos

- **Alain Escaffre**, [pixinsight-mcp](https://github.com/aescaffre/pixinsight-mcp) (MIT): diseño del primer puente del proyecto (retirado) y muchas ideas de la guía (barreras de calidad, taxonomía de objetos).
- **Jeff Henry**, [NOVA](https://github.com/measurethepixels/nova) (MIT): artículos con evidencia medida que se citan en la guía.
- Las demás fuentes están en [`guia/FUENTES.md`](guia/FUENTES.md).
- Proyecto desarrollado en colaboración con Claude (Anthropic) a partir de sesiones reales de procesado, revisado y probado por el autor.

## Licencias

- Código (`siril/`, `sas/`): **MIT**. Copyright (c) 2026 Rafael Vidal. Ver [`LICENSE`](LICENSE).
- Guía (`guia/`): **CC BY-SA 4.0**. Ver [`guia/LICENSE.md`](guia/LICENSE.md).

PixInsight es una marca de Pleiades Astrophoto S.L. Claude es una marca de Anthropic. Este es un proyecto independiente, sin relación ni respaldo de ninguna de las dos empresas.

## Autor

Rafael Vidal ([@Az0te](https://github.com/Az0te))
