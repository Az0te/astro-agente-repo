# SirilAstroPilot

Equivalente de PiAstroPilot para **Siril**: un servidor MCP que deja a Claude Code, Codex o un modelo local procesar en Siril con herramientas de una lista blanca, siguiendo la misma guía (`guia/`) que PixInsight. Desarrollado por **Rafael Vidal** (2026). Licencia MIT.

> Estado (noviembre de 2026): procesado completo en Siril 1.4.x, desde el apilado hasta la exportación, con 42 herramientas, comparación de candidatos en cada paso y chat dentro de Siril. Probado con procesados reales (una galaxia y una nebulosa de emisión con RGB + dual band) frente a PiAstroPilot: ver la [comparativa PixInsight frente a Siril](../comparativas/dossier_PI_vs_Siril_M31_IC1396.pdf).

## Cómo funciona

```
modelo ──MCP (stdio)──> siril/mcp/dist/sirilastropilot-mcp.mjs ──TCP 127.0.0.1 + token──> puente/SirilAstroPilot.py ──sirilpy──> Siril
```

1. En Siril se lanza una vez el script `SirilAstroPilot` (menú Scripts). Se queda escuchando en `127.0.0.1:48731` y escribe `~/.sirilastropilot/puente.json` (puerto) y `~/.sirilastropilot/token`.
2. El servidor MCP lee el manifiesto (`herramientas/manifiesto.json`) y ofrece sus herramientas. Cada llamada va al puente como una línea JSON `{id, token, herramienta, args}`.
3. El puente comprueba el token, ejecuta la herramienta **solo si está en `herramientas.LISTA`** y la hace en un único hilo, una detrás de otra. No hay `eval` ni código libre.

Las herramientas que tardan más de 45 s devuelven un id de trabajo; el resultado se recoge con `estado(trabajo)`. Las fichas de la guía se ofrecen como recursos MCP (`guia:///...`).

## Herramientas (0.2.0)

| Nivel | Herramientas |
|---|---|
| lectura | `ping`, `imagen`, `estadisticas` (0–1, rect, bordes), `previa` (JPG con el autoestirado de Siril), `analizarMaster`, `estrellas`*, `medirRendimiento`*, `registro` (consola de Siril: últimas líneas, solo errores o filtro) |
| disco | `abrirImagen`, `guardarImagen` (no sobrescribe) |
| vista | `deshacer`, `rehacer`*, `comandoSiril` (lista blanca de comandos de procesado: estirados, fondo, color, ruido, estrellas, geometría; GraXpert no, en Siril 1.4 no hay comandos graxpert_* e irá como herramienta propia) |

\* Ocultas al modelo del chat (siguen en el puente y en el MCP).

Siril tiene una sola imagen cargada: ninguna herramienta lleva `vista`. Coordenadas como en pantalla (0,0 arriba a la izquierda) y valores de píxel en 0–1, igual que en PixInsight.

### Por paso de la guía (`herramientas/pasos.py`)

| Paso | Herramienta | Con qué |
|---|---|---|
| L5 Recorte | `recortarBordes` | crop del rectángulo sin cuñas sin datos |
| L5/L6/L7/L10 Varios masters | `alinearMasters`, `componerHDR` (HDR larga + corta), `desmezclarDualBand`, `unirCapas`, `combinarCandidatos` → `aplicarCandidato` | alinear y recortar a la zona común (`multicapa.py`; XISF con lectura propia, `xisf.py`), separar Hα y OIII del dual band (`extract_HaOIII` si el master está sin debayer), juntar capas de la misma raya, combinar con el RGB lineal calibrado |
| L16 Continuo | `restarContinuo` | banda estrecha − k·canal RGB con k por fotometría de estrellas; FITS nuevo `_CS` |
| L8 Astrometría | `resolverAstrometria` | platesolve |
| L9 Gradiente | `gradienteCandidatos` → `aplicarCandidato` | subsky polinomio 1 y 2, subsky RBF, GraXpert IA (CLI), SyQon DeepGradient, polinomio fuera del halo, fondo por membrana (Laplace); al aplicar, diagnóstico de manchas |
| L12 Color | `calibrarColor` (`listaSPCC`*) | spcc; `-narrowband` automático con filtro dual band (cabecera o nombre) |
| L11/L13 Deconvolución | `nitidezLineal` → `aplicarCandidato` | compara BlurX (`rc-astro bxt`), Richardson-Lucy y Wiener de Siril (`makepsf`), SyQon Parallax y Cosmic Clarity: FWHM, ruido, anillos oscuros |
| L15 Estrellas | `separarEstrellas` | starnet de Siril o, si falla, StarNet2 (2.5+) directo |
| L15 Estrellas | `estrellasCandidatos` → `aplicarCandidato` | `unclipstars` y StarNet2, StarX (`rc-astro sxt`), Darkstar de Cosmic Clarity y SyQon Axiom Mini (los dos con la imagen estirada): restos de estrellas, agujeros, objeto quitado |
| NL1 Estirado | `estirarCandidatos` → `aplicarCandidato` | GHS al fallo (ght + linstretch; también con la simetría en la señal débil, y por canal como PixInsight), arcsinh al fallo, por escalas, hiperbólico, `autoghs`, autostretch; punto negro en lineal y altas luces hacia neutro |
| L3–L4 Cometas | `apilarCometa`, `transferirColorCometa`, `combinarCometaEstrellas`, `larsonSekanina` | apilado de estrellas y en el núcleo (`cometas.py`): núcleo por toma y recta en el tiempo, traslación en el .seq + `seqapplyreg` (o numpy), rechazos de Siril y con máscara de estrellas por toma; color de las estrellas al cometa; unión suma o pantalla; Larson-Sekanina solo análisis |
| NL5 Núcleo (galaxias) | `nucleoCandidatos` → `aplicarCandidato` | comprimir el bulbo con máscara suave (`nucleo.py`): meseta, anillos, brillo |
| NL5 HDR | `hdrCandidatos` → `aplicarCandidato` | compresión multiescala (à trous) de las zonas brillantes: quemado (no cumple si sube), estructura, brillo |
| NL5 Contraste | `contrasteCandidatos` → `aplicarCandidato` | CLAHE, ondículas, máscara de enfoque, escala grande, curva en S monótona por zonas |
| NL3 SCNR | `quitarVerde` | rmgreen |
| L14 / NL6 Ruido | `reducirRuidoCandidatos` → `aplicarCandidato` | denoise (fuerza 0,5/0,7/1,0 y DA3D), NoiseX (`rc-astro nxt`), SyQon Prism, `epf`, ondículas propias con sombras y Cosmic Clarity frente a nada: ruido del cielo y pérdida de detalle (< 10 %) |
| NL5 Saturación | `saturacionCandidatos` → `aplicarCandidato` | satu 0,25/0,5/0,75 (fondo 1), saturación propia y, en nebulosas, con máscara de luminancia (la recomendada si cumple), `ccm` y saturación por tonos: saturación en objeto y cielo, dominante del cielo < 5 %, recortes |
| NL9 Recombinación | `recombinarEstrellas` | starless cargada + fichero de estrellas, screen o suma con factor; capa lineal estirada con arcsinh o curva racional (o `comparar`); `synthstar` opcional |
| NL9 Estrellas | `reducirEstrellasCandidatos` → `aplicarCandidato` | SyQon Parallax (reducción) frente a contracción de perfiles propia (pico·(s/pico)^g sobre fondo por apertura): FWHM, estrellas, objeto |
| NL10 Exportación | `exportarFinal` | savetif (16 bits) + savejpg 95 como `<nombre>_final`, sin sobrescribir (_2, _3…); cielo 0,01–0,10, con un cometa hasta 0,13 (objetivo ~0,10) |

Comparar en Siril (una sola imagen): se guarda la imagen, cada candidato se aplica, se mide y se guarda en `~/.sirilastropilot/trabajo/`, y la imagen vuelve a como estaba. `aplicarCandidato(id)` pone el elegido, exactamente el que se midió, con deshacer. GraXpert: si no lo encuentra, poner su ruta en `~/.sirilastropilot/config.json` (`{"graxpert": "C:/…/GraXpert.exe"}`). Igual con `starnet2` (si no está en la preferencia de StarNet de Siril) y `rcastro` (por defecto `C:\Program Files\RC-Astro\CLI\rc-astro.exe`; vale la licencia de RC Astro que ya se tenga).

Todo está escrito desde cero con sirilpy y comandos de Siril: no se usa código de PixInsight. Solo se comparten los criterios de la guía (umbrales y qué medir).

Para añadir una herramienta: la función en `herramientas/herramientas.py`, su línea en `LISTA` y su entrada en `herramientas/manifiesto.json`.

## Chat dentro de Siril (`herramientas/chat.py`)

Ventana de chat (PyQt6) para procesar hablando con un modelo, sin salir de Siril. **Un solo script**: Scripts > **SirilAstroPilot** arranca el puente y abre el chat en el mismo proceso (la ventana en el hilo principal, el puente en los suyos: no se bloquean entre sí ni bloquean Siril).

- Cerrar la ventana **no** para el puente: sigue para Claude Code u otro cliente MCP. Para volver a abrir el chat, relanzar el script (el puente nuevo detiene al anterior).
- Sólo puente, sin ventana: desmarcar *Abrir el chat al lanzar* en el chat (se guarda en `~/.sirilastropilot/chat.json`) o `SIRILASTROPILOT_SOLO_PUENTE=1`.

1. Lanza el script **SirilAstroPilot** desde el menú Scripts.
2. Elige el modelo: uno local de Ollama (por defecto `qwen38-32k`; arranca Ollama antes), **Claude (CLI)** (usa `claude` con el MCP sirilastropilot; casilla *Internet* para dejarle buscar en la web), **Codex (CLI)** (`codex exec` con el mismo MCP; hace falta `npm install -g @openai/codex` y `codex login`) o una API con clave: **Gemini Flash-Lite / Flash** (gratis), **OpenRouter** o **Groq**. Con una API aparece el botón **Clave…** para pegar la clave (se guarda sólo en el PC, como variable de usuario). Las APIs gratuitas son **menos fiables** que la IA local o las de pago: para probar, mejor con *Elegir yo* marcado. Más en [Qué IA usar](../README.md#qué-ia-usar-y-cómo-configurarla).
3. Escribe (Ctrl+Intro envía) o pulsa **🎤 Dictar**: abre el dictado de Windows (Win+H) sobre la caja de texto (en Linux no hay dictado del sistema; la voz de las respuestas usa `spd-say`); hablas y el texto aparece; para terminar calla o vuelve a pulsar. El idioma del dictado es el de Windows (Configuración > Hora e idioma > Voz).

- Solo conversación: ningún botón por herramienta. El modelo usa las herramientas del puente (lista blanca); en el chat se ven en gris (⚙ llamada, ✓/✗ resultado y tiempo) y las previas como miniaturas (clic para abrir).
- Tokens de entrada y salida por respuesta y en total; con Claude, coste en $ (cada turno con el CLI cuesta al menos ~0,3 $ por el arranque de Claude Code; con el modelo local, 0).
- Idioma de la interfaz y de las respuestas: Español / English (se guarda en `~/.sirilastropilot/chat.json`, con el modelo y la casilla Internet). Cambiarlo empieza conversación nueva.
- **Limpiar** empieza una conversación nueva; **Detener** corta el turno (no deshace lo hecho en Siril).
- El modelo local recibe las herramientas con su `resumen` y lee las fichas de la guía con la herramienta local `ficha` (solo lectura de `guia/`).

## Instalar

Requisitos: Siril 1.4 o superior (con Python y sirilpy) y Node.js 18 o superior.

1. Siril > Preferencias > Scripts: añade la carpeta `…/astro-agente-repo/siril/puente` a las carpetas de scripts y refresca. Aparece `SirilAstroPilot` en el menú Scripts.
2. Registra el MCP (no hace falta `npm install`, `dist/` lleva todo dentro):

```
claude mcp add sirilastropilot -- node C:/ruta/al/repo/siril/mcp/dist/sirilastropilot-mcp.mjs
```

Codex (`~/.codex/config.toml`):

```toml
[mcp_servers.sirilastropilot]
command = "node"
args = ["C:/ruta/al/repo/siril/mcp/dist/sirilastropilot-mcp.mjs"]
```

Variables opcionales: `SIRILASTROPILOT_PUERTO` (puente, por defecto 48731), `SIRILASTROPILOT_ESPERA_S`, `SIRILASTROPILOT_COMPACTO=1`, `SIRILASTROPILOT_INSTRUCCIONES=0` (sin el resumen de SKILL.md que el servidor manda al conectarse), `SIRILASTROPILOT_COMPLETO=1` (lista completa de herramientas con Siril abierto, en vez del modo por pasos `estado` + `paso` + `ejecutar`), `SIRILASTROPILOT_PLANCHA=0` (previas sueltas en vez de una plancha con la de partida y los 6 mejores; las sueltas siguen en disco y `verPrevia` las enseña), `SIRILASTROPILOT_IMAGENES=n` (con `PLANCHA=0`, candidatos con previa por comparación, 6 por defecto; 0, ninguna), `SIRILASTROPILOT_SIEMPRE=1` (lista completa de herramientas aunque Siril esté cerrado; sin ella, con Siril cerrado sólo se ofrece `estado`, y al contestar el puente se carga la lista y se avisa al cliente), `SIRILASTROPILOT_FASE=lineal|no-lineal`, `SIRILASTROPILOT_GUIA`.

## Validar en el PC

1. Abre un master en Siril y lanza el script `SirilAstroPilot`. En la consola debe salir «escuchando en 127.0.0.1:48731. Herramientas: 42». El puente recarga solo las herramientas si cambia algún fichero de `herramientas/`.
2. Desde la raíz del repo: `node siril/pruebas/prueba-mcp.mjs`. Hace ping, imagen, estadísticas, analizarMaster, previa, comprueba que rechaza `load` y termina con `medirRendimiento`.
3. Mientras corre, comprueba que la interfaz de Siril sigue respondiendo (zoom, desplazar la imagen).

Sin Siril (solo para desarrollo): `PYTHONPATH=siril/pruebas/falso python siril/puente/SirilAstroPilot.py` lanza el puente con un sirilpy falso (imagen sintética de 26 MP). `SIRIL_FALSO_TAM=1600x1100` la reduce; `SIRIL_FALSO_NEB=grande` pone una nebulosa que llena el campo, con textura fina (para probar el gradiente y la pérdida de detalle del denoise).

## Desarrollo

```
cd siril/mcp
npm install
npm run check   # tipos
npm run build   # regenera dist/sirilastropilot-mcp.mjs
```
