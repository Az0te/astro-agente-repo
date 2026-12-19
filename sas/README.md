# SetiAstroPilot

Equivalente de PiAstroPilot y SirilAstroPilot para **Seti Astro Suite Pro (SASpro)**: un servidor MCP que deja a Claude Code, Codex o un modelo local procesar en SASpro con herramientas de una lista blanca, siguiendo la misma guía (`guia/`). Desarrollado por **Rafael Vidal** (2026). Licencia MIT.

> Estado (13 nov 2026): versión 0.1.0. Copia la estructura de `siril/` (puente + MCP + herramientas + manifiesto). Probada con un SASpro simulado (`pruebas/falso`) y **en SASpro 1.24.2.post2 de verdad** con un master de M31 (ASI2600MC, 322 × 60 s), de principio a fin: gradiente (ABE 2), color (Background Neutralization + White Balance), StarNet, estirado MTF, Cosmic Clarity denoise 0,3 (GPU, DirectML), núcleo ×0,25, saturación +0,75, estrellas arcsinh, recombinación por screen, SCNR y exportación.

## Cómo funciona

```
modelo ──MCP (stdio)──> sas/mcp/dist/setiastropilot-mcp.mjs ──TCP 127.0.0.1 + token──> sas/puente/puente.py (dentro de SASpro) ──ctx──> SASpro
```

La diferencia con Siril es que SASpro ejecuta los scripts de usuario **dentro de su propio proceso**, en el hilo de la interfaz (Qt), con un objeto `ctx` (`setiastro/saspro/ops/scripts.py`) que da acceso a los documentos, al deshacer y a `ctx.run_command(id, preset)`.

1. En SASpro se lanza una vez el script **SetiAstroPilot (puente MCP)** (menú Flujos de trabajo > Scripts > AstroPilot; en SASpro 1.x, menú Scripts > AstroPilot). El script vuelve enseguida y el puente se queda escuchando en `127.0.0.1:48733`. Escribe `~/.setiastropilot/puente.json` (puerto) y `~/.setiastropilot/token`.
2. El servidor MCP lee el manifiesto (`herramientas/manifiesto.json`) y ofrece sus herramientas. Cada llamada va al puente como una línea JSON `{id, token, herramienta, args}`.
3. El puente comprueba el token y deja el trabajo en una cola. Un temporizador de Qt en el hilo de la interfaz saca los trabajos y los ejecuta **uno detrás de otro, en el hilo de SASpro**, como si el usuario pulsara el botón. Solo se ejecutan herramientas de `herramientas.LISTA` y procesos de `PROCESOS`. No hay `eval` ni código libre (`function_bundle` queda fuera).

Mientras corre una herramienta larga (GraXpert, Cosmic Clarity, StarNet), la interfaz de SASpro está ocupada igual que si se lanzara a mano. Las que tardan más de 45 s devuelven un id de trabajo: el resultado se recoge con `estado(trabajo)`. Las fichas de la guía se ofrecen como recursos MCP (`guia:///...`).

**Arranque automático del puente (14 dic 2026).** Si el MCP no encuentra el puente (falta `puente.json`/`token` o el puerto no contesta), lo arranca él mismo por el canal de instancia única de SASpro 2.0+ (`\\.\pipe\SASpro-v3-<usuario>-shared` en Windows): pide a SASpro que ejecute `sas/puente/arranque_mcp.py`, que llama a `arrancar(ctx, chat=False)` (sin ventana de chat, porque el canal espera a que se cierren las ventanas que abre el script) y espera hasta 10 s a que conteste `__estado`. Mensajes claros si SASpro no está abierto, es anterior a 2.0 (no contesta por el canal: lanza el script a mano), está ocupado con otro script o el script falla. Tras un fallo espera 5 s antes de reintentar.

**Modo «pedir permiso» (apagado por defecto).** Con `SETIASTROPILOT_PEDIR_PERMISO=1` o `{"pedir_permiso": true}` en `~/.setiastropilot/puente_ajustes.json`, cada herramienta de nivel `vista` (las que cambian una imagen) abre en SASpro un cuadro con la herramienta, sus argumentos y el `motivo` que da el modelo, con **Apply** y **Skip** (Skip es el botón por defecto y el de Escape). Con Skip no se ejecuta y el modelo recibe un error que le dice que pregunte o proponga otra cosa. Las de lectura no preguntan. Con el modo encendido las herramientas `vista` ofrecen el parámetro opcional `motivo`.

Relanzar el script detiene el puente anterior y arranca uno nuevo. Si cambia algún fichero de `herramientas/`, el puente lo recarga solo entre dos trabajos.

**Chat dentro de SASpro** (`herramientas/chat.py`, igual que el de Siril). Puedes elegir entre:
- un modelo local de Ollama;
- **Claude (CLI)** o **Codex (CLI)** (`codex exec` con el MCP setiastropilot; hace falta `npm install -g @openai/codex` y `codex login`);
- una API con clave: **Gemini Flash-Lite / Flash** (gratis), **OpenRouter** o **Groq**.

Con una API aparece el botón **Clave…** para pegar la clave, que se guarda sólo en el PC como variable de usuario. Las APIs gratuitas son **menos fiables** que la IA local o las de pago: sirven para probar, mejor con *Elegir yo* marcado. Más en [Qué IA usar](../README.md#qué-ia-usar-y-cómo-configurarla).

## Herramientas (0.1.0)

SASpro tiene **varias vistas abiertas**, como PixInsight. Casi todas las herramientas llevan `vista` (nombre, título de la ventana o uid). Sin `vista` se usa la activa. Coordenadas como en pantalla (0,0 arriba a la izquierda) y valores de píxel en 0–1, igual que en PixInsight y Siril.

| Nivel | Herramientas |
|---|---|
| lectura | `ping`, `vistas`, `imagen`, `cabecera`, `estadisticas` (0–1, rect, bordes), `previa` (JPG con autoestirado STF si es lineal, o de un candidato), `analizarMaster`, `registro`, `ayudaProceso` (con `explicar: true`, también la página de la documentación de SASpro y nuestra ficha de [guia/detalle/saspro-herramientas-manuales.md](../guia/detalle/saspro-herramientas-manuales.md); avisa si falta la carpeta de documentación), `listarComandos` (el `COMMAND_REGISTRY` vivo de SASpro con parámetros y si está en la lista blanca; `comparar` lo contrasta con `herramientas/comandos_saspro.json`, la referencia de la 2.2.3, y `guardar_referencia` la renueva), `verCapas` (lámina JPG y medidas de cada capa de escala) |
| disco | `abrirImagen`, `guardarImagen` (no sobrescribe), `exportarFinal` |
| vista | `deshacer`, `rehacer`, `duplicarVista`, `activarVista`, `cerrarVista`, `procesoSAS` (lista blanca de procesos de SASpro con su preset), `multiescala` (ganancias y suavizado por capa de escala, estrellas protegidas; `mlt_suave` y `mlt_fuerte` en `contrasteCandidatos`) |

| internet | `documentarObjeto`, `simbad`, `wikipedia`, `leerWeb` (como en Siril; se niegan con la casilla Internet del chat desmarcada) |

### Por paso de la guía

| Paso | Herramienta | Con qué |
|---|---|---|
| L2–L4 Apilado | `inventarioSubs`, `apilarCandidatos` (con `planSolo`) | apilado propio (no el Stacking Suite): master dark del árbol o de la biblioteca, master flat por noche y filtro, píxeles calientes del dark, selección por noche (k MAD), astroalign de SASpro, winsorized 3/3 y MAD 3/3 con y sin pesos 1/σ² por franjas; `referencia` para alinear todos los filtros al mismo master |
| L8 Astrometría | `resolverAstrometria` | plate_solve (ASTAP / astrometry.net según SASpro) |
| L9 Gradiente | `gradienteCandidatos` → `aplicarCandidato` | ABE polinomio 1 y 2, ABE con RBF, GraXpert IA |
| L12 Color | `calibrarColorEspectral`, `listaCurvas`, `neutralizarFondo`, `calibrarColor` | color espectrofotométrico propio (Gaia DR3 local: espectros XP de `gaia_library` de SASpro y catálogo `siril_cat_healpix8_astro.dat` de Siril; si no, ESA/VizieR) con las curvas de SASP_data; Background Neutralization, White Balance (estrellas); devuelven cielo por canal y dominante antes y después |
| L11 / L13 Deconvolución | `deconvolucionCandidatos` → `aplicarCandidato` | BlurXTerminator (RC Astro): solo corrección y nonstellar por tipo de campo; FWHM, ringing, gusanos ≤ 1,3 |
| L15 Estrellas | `separarEstrellas` | StarXTerminator (`motor: starx`, por defecto si está), DarkStar con Cosmic Clarity 5 si hay licencia (si no, StarNet), SyQon (solo con su modelo instalado; si no, se omite sin ventana); deja activa la starless (SASpro activaba la de estrellas) |
| L16 Continuo | `medirContinuo`, `restarContinuo` | k por fotometría de estrellas (capas con estrellas); resta en las starless, negativos ≤ 0,5 % y emisión ≥ 80 % |
| NL Halos | `halosCandidatos` → `aplicarCandidato` | Halo-B-Gon (comando en 1.24.5; antes, su función interna) |
| NL4 Máscaras | `crearMascara`, `aplicarConMascara`, `pixelMath` | máscara de luminancia, cielo, estrellas, color o estructura difusa de SASpro; aplicar un candidato u otra vista a través de ella (efecto, fuga, bordes); PixelMath de SASpro (`img` o `$T`) |
| Utilidades | `alinearPorEstrellas`, `correccionCosmetica`, `quitarPedestal`, `medirEstrellas` | astroalign de SASpro (sin astrometría), Cosmetic Correction, pedestal por canal, FWHM y excentricidad con SEP |
| Cometas | `apilarCometa` (con `planSolo`) → `aplicarCandidato`, `transferirColorCometa`, `combinarCometaEstrellas`, `larsonSekanina` | apilado propio por franjas en estrellas y en el cometa (núcleo seguido y ajustado en el tiempo, estrellas fuera con máscara, varios rechazos), piezas de `comet_stacking` de SASpro (núcleo, máscara del núcleo, pantalla) y `convo.larson_sekanina` (solo análisis), con alternativa propia |
| NL1 Estirado | `estirarCandidatos` → `aplicarCandidato` | estirado estadístico enlazado y por canal, GHS con pivote en el cielo y un estirado MTF propio; descarta los que no llegan a su mediana |
| NL3 SCNR | `quitarVerde` | Remove Green conservando la luminosidad |
| Núcleo (galaxias) | `nucleoCandidatos` → `aplicarCandidato` | compresor del bulbo propio (como en Siril); WaveScale HDR solo si se pide; meseta, anillos, brillo y estructura del bulbo |
| Contraste local | `contrasteCandidatos` → `aplicarCandidato` | CLAHE (sólo escalas medias, 25/50 %), ondículas y máscara de enfoque, propios; Texture Clarity (claridad) y multiescala de SASpro; contraste ganado por ruido añadido |
| NL5 Saturación | `saturacionCandidatos` → `aplicarCandidato` | saturación propia que conserva la luminancia, cielo protegido, en nebulosas también con máscara de luminancia (la recomendada si cumple), y SatChroma de SASpro (croma Lab); dominante < 5 %, sin recortes nuevos |
| L11 / NL7 Nitidez | `nitidezCandidatos` → `aplicarCandidato` | Cosmic Clarity sharpen (y Cosmic Clarity 5 0,3 / 0,5 con licencia); detalle ganado y ruido del cielo ≤ ×1,15 |
| L14 / NL6 Ruido | `ruidoCandidatos` → `aplicarCandidato` | Cosmic Clarity denoise a varias fuerzas, Cosmic Clarity 5 (con licencia), NoiseXTerminator (RC Astro), GraXpert denoise; detalle perdido < 10 % |
| NL8 Estrellas | `estirarEstrellas` → `aplicarCandidato` | Star Stretch y arcsinh propio sobre la vista de estrellas |
| NL9 Recombinar | `recombinarEstrellas` | starless + vista de estrellas por screen (o suma), con deshacer |
| L5 Varios masters | `alinearMasters` | por astrometría (reproject), recorte común, comprobación por estrellas |
| L6 HDR | `componerHDR` | larga + corta: razón de flujo en estrellas, meseta de saturación, fondo igualado, escalón < 5 % |
| L7 Dual band | `desmezclarDualBand` | Hα y OIII en vistas nuevas |
| L10 Combinación | `combinarCandidatos` → `aplicarCandidato`, `combinarRGB` | exceso de Hα / OIII sobre el RGB (criterios de Siril) |
| NL2 Paletas | `paletasCandidatos` → `aplicarCandidato` | HOO (4 variantes), SHO y Foraxx con capas estiradas |
| NL10 Exportación | `exportarFinal` | TIFF 16 bits + JPG 95 como `<nombre>_final`, sin sobrescribir; cielo 0,01–0,10, con un cometa hasta 0,13 (objetivo ~0,10) |

Los candidatos pueden ser procesos de SASpro o cálculos propios en numpy (el cuarto elemento de la lista de `_comparar`); los dos se miden igual y se aplican con `aplicarCandidato`.

**RC Astro** (`rc.py`): BlurX, NoiseX y StarX se lanzan con su programa de línea de comandos `rc-astro` (el mismo que usa SASpro), sin la ventana de SASpro: FITS temporal de 32 bits, producto y lectura del resultado. Busca el programa en `RCASTRO_EXE`, en la ruta que guardó SASpro y en `C:\Program Files\RC-Astro\CLI`. `ping` dice si está y qué licencias tiene. En `procesoSAS` son `rc_bxt`, `rc_nxt` y `rc_sxt`.

### Lo que se aprendió en SASpro 1.24.2 (13 nov 2026)

- El **ABE** normaliza el resultado a máximo 1 (× 0,998). Ese factor copiaba toda la imagen en el «modelo» y `copia_objeto` salía 0,999 en polinomios limpios: ahora se mide en la escala de las estrellas, se quita y se informa como `escala_pct` (también en Siril).
- `ctx.base_document()` falla dentro (llama a `active_document` con un argumento que no acepta): se usa `active_document()` y, si hay una sola vista, esa.
- `remove_stars` deja **activa la vista nueva de estrellas**: `separarEstrellas` vuelve a activar la starless.
- El **estirado estadístico** a mediana 0,2–0,3 deja algunas imágenes casi negras (0,15 sí funciona; reproducible). `estirarCandidatos` comprueba la mediana de cada candidato y añade el MTF propio.
- **Cosmic Clarity, SyQon, aberration_ai y DarkStar** necesitan el entorno de IA (PyTorch en `%LOCALAPPDATA%\SASpro\runtime\py312\venv`; en Linux `~/.local/share/SASpro/runtime`). Sin él, el comando sin ventana no termina nunca y solo lo dice el System Log. `procesoSAS` lo comprueba antes y da un error claro; si PyTorch se instaló después de arrancar SASpro, pide reiniciar. Con una AMD, SASpro instala torch-directml (DirectML).
- **WaveScale HDR** sin ventana se queda colgado (0 % de CPU, más de 30 min) en M31: fuera de los candidatos por defecto de `nucleoCandidatos` (se puede pedir con `hdr: [1.5]`). Hubo que cerrar SASpro.
- Cosmic Clarity denoise con DirectML en una RX 7900 XTX: unos 67 s por pasada en 6248 × 4176.
- **Cosmic Clarity 5 (AI5)**, de pago, en SASpro ≥ 2.3: `ruidoCandidatos`, `nitidezCandidatos` y `deconvolucionCandidatos` lo añaden solos si hay licencia y modelos (parámetro `ai5`: `false` lo quita, una lista de presets hace un barrido). La comprobación no abre ninguna ventana. La licencia permite usarlo solo dentro de SASpro: el repositorio no lleva modelos ni clave. Valores y medidas en el [Anexo K](../guia/anexos/K-saspro.md#ai5).
- Los metadatos del paquete dicen 1.23.2 en una 1.24.2.post2: `ping` lee la versión del registro de Windows.

Comparar en SASpro: cada candidato se hace **sobre la propia vista** con su proceso, se copia el resultado, se mide y se guarda en `~/.setiastropilot/trabajo/`, y se deshace. La vista vuelve a como estaba (se comprueba con una huella de los píxeles) y la pila de rehacer queda vacía. `aplicarCandidato(id)` pone el elegido, exactamente el que se midió, con un paso de deshacer. Las métricas (`herramientas/medidas.py`) son las mismas que en Siril, copiadas de `siril/herramientas`: si se cambia un criterio, hay que cambiarlo en los dos sitios.

GraXpert, Cosmic Clarity, StarNet y los modelos de SyQon usan las rutas que ya tenga configuradas SASpro.

Para añadir una herramienta: la función en `herramientas/herramientas.py`, su línea en `LISTA` y su entrada en `herramientas/manifiesto.json`. Para permitir otro proceso de SASpro: su id en `PROCESOS`.

## Instalar

Requisitos: Seti Astro Suite Pro reciente (con el menú Flujos de trabajo > Scripts y `ctx.run_command`) y Node.js 18 o superior.

1. En SASpro: menú Flujos de trabajo > Scripts > *Open Scripts Folder* (en 1.x, menú Scripts) (en Windows `%LOCALAPPDATA%\SASpro\scripts`, en Linux `~/.local/share/SASpro/scripts`). Copia allí `sas/puente/SetiAstroPilot.py`. Si el repo no está en `~/astro-agente-repo`, cambia `REPO` en esa copia o define la variable `SETIASTROPILOT_REPO`. Recarga los scripts: aparece *AstroPilot > SetiAstroPilot (puente MCP)*.
2. Registra el MCP (no hace falta `npm install`, `dist/` lleva todo dentro):

```
claude mcp add setiastropilot -- node C:/ruta/al/repo/sas/mcp/dist/setiastropilot-mcp.mjs
```

Codex (`~/.codex/config.toml`):

```toml
[mcp_servers.setiastropilot]
command = "node"
args = ["C:/ruta/al/repo/sas/mcp/dist/setiastropilot-mcp.mjs"]
```

Variables opcionales: `SETIASTROPILOT_PUERTO` (puente, por defecto 48733; hay que ponerla igual en SASpro y en el MCP), `SETIASTROPILOT_ESPERA_S`, `SETIASTROPILOT_COMPACTO=1`, `SETIASTROPILOT_INSTRUCCIONES=0` (sin el resumen de SKILL.md que el servidor manda al conectarse), `SETIASTROPILOT_COMPLETO=1` (lista completa de herramientas con SASpro abierto, en vez del modo por pasos `estado` + `paso` + `ejecutar`), `SETIASTROPILOT_PLANCHA=0` (previas sueltas en vez de una plancha con la de partida y los 6 mejores; las sueltas siguen en disco y `verPrevia` las enseña), `SETIASTROPILOT_IMAGENES=n` (con `PLANCHA=0`, candidatos con previa por comparación, 6 por defecto; 0, ninguna), `SETIASTROPILOT_SIEMPRE=1` (lista completa de herramientas aunque SASpro esté cerrado; sin ella, con SASpro cerrado sólo se ofrece `estado`, y al contestar el puente se carga la lista y se avisa al cliente), `SETIASTROPILOT_FASE=lineal|no-lineal`, `SETIASTROPILOT_GUIA`, `SETIASTROPILOT_REPO`, `SETIASTROPILOT_DATOS` (carpeta de datos, por defecto `~/.setiastropilot`).

Arranque automático y permiso: `SETIASTROPILOT_AUTOARRANQUE=0` lo apaga; `SETIASTROPILOT_ARRANQUE_SCRIPT` (otro script de arranque), `SETIASTROPILOT_ARRANQUE_ESPERA_S` (10), `SETIASTROPILOT_CANAL` (ruta exacta del canal; si no, `SASPRO_INSTANCE` y el usuario como SASpro, y en Windows cualquier `SASpro-v3-*`); `SETIASTROPILOT_PEDIR_PERMISO=1` (o `puente_ajustes.json`).

Texto «a mano»: el candidato recomendado de `gradienteCandidatos`, `ruidoCandidatos`, `deconvolucionCandidatos`, `nitidezCandidatos`, `estirarCandidatos`, `estirarEstrellas`, `halosCandidatos`, `reducirEstrellasCandidatos`, `contrasteCandidatos`, `saturacionCandidatos`, `colorSelectivoCandidatos` y `colorCurvasCandidatos` (y lo aplicado por `quitarVerde`) trae `a_mano`, dos o tres frases (unos 60–100 tokens) con la herramienta de SASpro que lo hace a mano (ruta del menú leída en vivo, también con la interfaz en español; copia en `~/.setiastropilot/menus_saspro.json`), los valores y qué significan; lo hace `herramientas/a_mano.py`. `SETIASTROPILOT_A_MANO=0` lo apaga (en el entorno de SASpro, que es donde corre el puente). `contrasteCandidatos` recomienda por `estructura_ganada_pct` (estructura sin grano) por cada unidad de ruido añadido, con el tope `ruido_max` del cielo (1,25; 1,10 en galaxias); `contraste_ganado_pct` sigue en las métricas. El chat local pone delante `recomendado`, `motivo` y `a_mano` antes de recortar un resultado largo.

## Validar en el PC

1. Abre un master en SASpro y lanza el script. En la consola de SASpro debe salir «escuchando en 127.0.0.1:48733. Herramientas: 41».
2. Desde la raíz del repo: `node sas/pruebas/prueba-mcp.mjs ping` y luego `node sas/pruebas/prueba-mcp.mjs vistas`. El recorrido completo (`node sas/pruebas/prueba-mcp.mjs` sin argumentos) **cambia la vista activa** (aplica gradiente, estirado y SCNR): úsalo con una copia.
3. Mientras corre una comparación, comprueba que SASpro termina cada proceso sin abrir diálogos que esperen un clic. Si alguno lo hace, anota cuál.

Sin SASpro (solo para desarrollo): `python sas/pruebas/puente_falso.py` lanza el puente con un SASpro falso (imagen sintética, unos pocos procesos hechos en numpy) y después `node sas/pruebas/prueba-mcp.mjs`. `SAS_FALSO_TAM=1600x1100` cambia el tamaño; `SAS_FALSO_SIN_GRAXPERT=1` simula que falta GraXpert. El puente falso usa su propia carpeta (`~/.setiastropilot/prueba_falso`, puerto 48799) y no pisa el `puente.json` del de verdad; `prueba-mcp.mjs` va a esa carpeta y sin arranque automático salvo con `PRUEBA_REAL=1` (contra el SASpro abierto). `PRUEBA_LARGO=1` imprime las respuestas enteras. `SAS_FALSO_PERMISO=apply|skip` enciende el modo pedir permiso y contesta solo; con la misma variable, `prueba-mcp.mjs` comprueba el parámetro `motivo` y el Skip. `node sas/pruebas/canal_falso.mjs` simula el canal de SASpro (`MODO=bien|antiguo|ocupado`) para probar el arranque automático con `SETIASTROPILOT_CANAL=\\.\pipe\SetiAstroPilot-canal-falso`.

## Pendiente

- Fallos de SASpro 1.24.2 encontrados, con borradores para su autor en `notas/bugs_saspro.md` (no publicados): `base_document`, `stat_stretch` sin ventana (en M31 deja negro a 0,2–0,3; en IC 1396 se pasa: 0,15 → 0,245), WaveScale HDR sin ventana, Cosmic Clarity sin PyTorch, guardar XISF sin WCS. Las herramientas los esquivan.
- SFCC/SSSC (color por espectros Gaia): sólo tienen ventana. Desde el 28 nov 2026 lo hace `calibrarColorEspectral` (color_espectral.py) sin ventana; `calibrarColor` (White Balance) queda para cuando no hay catálogo.
- Halo-B-Gon: no existe en la rama main de GitHub ni hay comando; sin herramienta.
- Apilado (Stacking Suite): SASpro no tiene comando sin ventana para apilar ni para registrar por estrellas (`star_align` sólo aparece como alias). Se apila con WBPP en PixInsight o con `apilarCandidatos` de SirilAstroPilot; aquí se empieza desde el master. `alinearMasters` alinea por astrometría.
- Probar `componerHDR` con una toma corta de verdad corta (30 s frente a 120–300 s, p. ej. IC 63): en M31 120/60 s la larga apenas satura (sustituido < 0,01 %).
- FITS guardado por SASpro: filas de arriba abajo; Siril (estándar FITS) lo ve volteado en vertical.
- SirilAstroPilot sin ventana (siril-cli): el puente va, pero resolverAstrometria y calibrarColor leen el registro de Siril y fallan («Log only available in GUI mode»).
- Comparación de IC 1396 SASpro / Siril / PixInsight (`notas/IC1396_comparacion_PI_Siril_SASpro.md`): el resultado de SASpro está en `D:\Astronomia\Master\master\IC1396\SetiAstroPilot_20261114` (13–14 nov 2026).

## Desarrollo

```
cd sas/mcp
npm install
npm run check   # tipos
npm run build   # regenera dist/setiastropilot-mcp.mjs
```

`src/index.ts` es el de Siril con otros nombres (variables `SETIASTROPILOT_*`, carpeta `~/.setiastropilot`).
