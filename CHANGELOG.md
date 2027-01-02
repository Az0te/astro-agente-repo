# Historial de cambios

## Sin publicar

- **DSPX con una IA local en LM Studio** (2 ene 2027; `dspx/mcp/astropilot-dspx.mjs` nuevo, README, anexo M): LM Studio se conecta al MCP de DSPX y, con este segundo servidor, el modelo recibe la guía (`empezar`, `ficha`) y puede lanzar los candidatos de gradiente, estirado y realces (`lanzar_script`, `trabajo`).
  - Los scripts se ejecutan desde una copia sin `tmp/`, para que no entren ajustes de otro objeto.
  - Probado en LM Studio con DSPX real: la conexión, la guía y las previas (con Qwen4-35B, que llegó a describir dos galaxias borradas a propósito). `lanzar_script`, sólo con un DSPX simulado.

- **Gradiente configurable en DSPX** (31 dic 2026, Rafael: «decirle qué métodos lanzar, añadir y quitar, seleccionar valores», «candidatos diferentes dependiendo del tipo», «exportar importar candidatos»; `dspx/scripts/config_gradiente.py` nuevo, `gradiente_candidatos.py`, `ventana_gradiente.py`, anexo M): antes de empezar se abre una ventana con diez métodos (Background Extraction, GraXpert y los propios), sus valores y pasos encadenados.
  - Pregunta el tipo de objeto y propone una lista distinta para cada uno, con lo que dice `lineal/09`: en galaxia, las cadenas con el cielo con máscara; en nebulosa y polvo, el plano en las zonas oscuras (`cielo.plano_oscuras`, nuevo en DSPX) y la crominancia que respeta el rojo; en cúmulo, modelos más flexibles. La lista de cúmulo es una propuesta sin medidas detrás.
  - Cada tipo tiene su lista: los cambios (marcas, valores, métodos añadidos o quitados) se quedan al cambiar de tipo y también para la próxima vez. Los 28 candidatos están en todos los tipos; los que no se proponen para ese tipo salen detrás, sin marcar.
  - `dspx/gradiente_dspx.zip`: los siete archivos juntos para usarlo sin instalar nada. Hay que rehacerlo si cambia alguno.
  - Importa y exporta candidatos sueltos, los marcados o la lista entera. `gradiente_lista.json` junto al script se carga sola.
  - Desde los resultados se vuelve a la configuración y sólo se calcula lo nuevo. El elegido, o varios, se abren en DSPX como imágenes nuevas con su cabecera y astrometría; guardarlos en XISF es opcional.
  - Si falta el polinomio 1 en una nebulosa, se mide igual como referencia, porque la regla compara con él.
  - Probado con imágenes simuladas y un sustituto del módulo de DSPX; las medidas de la lista anterior salen idénticas. **Sin probar en DSPX real**, tampoco los cuadros de importar y exportar en modo seguro.

- **Crominancia que respeta la nebulosa** (31 dic 2026, Rafael, con IC 1396: «se ha llevado un poco de nebulosidad»; `sas/herramientas/halo.py`, `dspx/scripts/gradiente_candidatos.py`, `ventana_gradiente.py`): en un campo lleno de nebulosa las cajas de «cielo» llevan Hα y la crominancia lo seguía. `objeto_quitado_pct` mide luz y no lo veía.
  - Tres versiones: completa, al 50 % y «sin nebulosa» (`calcular(proteger=True)`: no se apoya en las cajas con exceso de color). Con el RGB de IC 1396 quitan el 64 %, el 32 % y el 1 % del rojo. Sin `proteger`, `halo.py` da lo mismo que antes, así que SASpro no cambia.
  - Medida nueva `rojo_quitado_pct` con «nebulosa» y «oscura», límite del 40 % (elegido con esa sola imagen). La alternativa ya no se elige por la mancha de color, que ahí es en parte nebulosa, y las cadenas parten de la versión «sin nebulosa».
  - Sólo se guardan el recomendado y los candidatos propios que cumplen los límites. Hay que pasar el instalador para actualizar la copia de `halo.py`.

- **Ventana de resultados del gradiente en DSPX** (31 dic 2026, Rafael: «sólo sugiere cuál, no se ven las razones ni las previas»; `dspx/scripts/ventana_gradiente.py` nuevo, `gradiente_candidatos.py`, anexo M): al acabar muestra las previas de todos los candidatos con el mismo estirado, el gradiente que quita cada uno, la tabla de medidas y por qué gana, es alternativa o no cumple. Si no se puede abrir la ventana, las previas salen como una imagen nueva; `ventana=false` para lanzarlo sin nadie delante. Probado con imágenes simuladas y en DSPX real (Beta 58, Windows, RGB de IC 1396 de 6100 × 3990, tipo nebulosa): la ventana se abre en modo seguro.

- **Los scripts de DSPX ya no suponen «galaxia»** (31 dic 2026, tras la prueba real; `dspx/scripts/comun.py`, `gradiente_candidatos.py`, `estirado_candidatos.py`, `final.py`, `separar_fuera.py`, anexo M): DSPX sólo abre la ventana de ajustes desde el panel Scripts o el editor; con *Run Script File…* entraba el valor por defecto sin avisar. Ahora, sin tipo, se paran y dicen cómo indicarlo; también vale escribirlo en los argumentos. El Log muestra el tipo usado. En `separar_fuera.py`, `--tipo` es obligatorio. Probado con el sustituto del módulo de DSPX, no en DSPX real.

- **Gradiente en DSPX: arreglo y recomendación por tipo de objeto** (31 dic 2026, `dspx/scripts/gradiente_candidatos.py`, anexo M), tras la primera prueba real, en un campo lleno de nebulosa:
  - Tras la cadena polinomio 2 + GraXpert sólo se deshacía el último proceso, así que «GraXpert sin muestras» partía de una imagen ya corregida (sus medianas salían iguales que las del polinomio 2). Ahora cada candidato parte de los píxeles originales.
  - Ajuste nuevo `tipo` y línea `RECOMENDADO` con la regla de la guía (`elegir_gradiente`): en nebulosas descarta los modelos que aplanan la estructura grande más de un 5 % respecto al polinomio 1. Propone una alternativa si hay otra igual de segura con bastante menos mancha de color. El recomendado se guarda también si es de DSPX o GraXpert.
  - Probado con imágenes simuladas (galaxia, nebulosa y cúmulo). Probada también en DSPX real con la misma imagen (78 s, tipo sin poner en nebulosa): «GraXpert sin muestras» ya parte de la original y el recomendado se guarda. Falta probar en DSPX real el descarte por nebulosa extensa.

- **AstroPilot para DSPX, para cualquier imagen** (31 dic 2026, Rafael: «los scripts con rutas fijas o zonas concretas no sirven»; `dspx/scripts/`, `guia/SKILL.md`, anexo M, `instalar/instalar.ps1`, `pruebas/guia/indice_tokens.py`, READMEs):
  - Scripts sin rutas, coordenadas ni objetos fijos: `comun.py` (nuevo) mide en cada imagen el cielo, el objeto y su zona más brillante; el tipo de objeto se elige con `tipo` y el nombre de salida con `prefijo`. StarNet2 se busca solo (`STARNET2_EXE` para indicarlo). Retirados los de un solo uso: `estrellas_nucleo.py`, `ruido_candidatos.py`, `separar_candidatos.py`, `limpiar_centro.py`, `plancha_v2.py`, `vis_comun.py`.
  - `separar_fuera.py --tipo galaxia` busca el núcleo principal; las compañeras, con `--nucleos`. `gradiente_candidatos.py` deja la imagen como estaba (antes acababa con el último candidato encima).
  - La skill reconoce DSPX y manda al anexo M; el anexo explica cada script y deja M31 sólo como ejemplo medido.
  - Instalador: con DSPX, copia a `dspx/scripts` los seis ficheros que usan los scripts y prepara `astro-procesado.zip` para subirlo a Claude.
  - Probado con imágenes simuladas y un sustituto del módulo de DSPX. El instalador, probado en Windows; `gradiente_candidatos.py`, en DSPX real con un campo de nebulosas oscuras de 6100 × 3990 (82 s, la imagen queda como estaba). **Los demás scripts, sin probar en DSPX real.** Hay que resubir la skill a claude.ai.

- **Selección de tomas también entre noches** (30 dic 2026, Rafael: «puedes mejorar el nuestro»; `sas/herramientas/apilado.py`, `sas/pruebas/seleccion_tomas.py`, `lineal/04-preprocesado.md`, anexo K):
  - `_seleccion_entre_noches`: tras la vuelta por noche, cada toma que queda se compara con todas las noches de su grupo; fuera si la FWHM pasa de 1,3 veces la mediana y la nota sin fondo no llega a 0,67; tope del 50 % del grupo entre las dos vueltas; aviso con las tomas quitadas por noche. Una noche borrosa entera antes pasaba, porque cada toma solo se comparaba con las de su noche. Idea de las reglas de Blink de SASpro.
  - Comprobado con las medidas de los 4018 lights de SQA106: las mismas 627 de antes y 194 más (M31 60 s del 7-sep, 66; IC 63 del 11-oct, 43, a 5,1 px frente a 2,2; IC 63 del 8-oct, 19; IC 417 Hα del 28-dic, 18). Las estrellas solas no sirven entre noches: quitaban noches finas con menos estrellas.

- **Apilado propio v3 válido y selección previa siempre** (29–30 dic 2026, Rafael: «subimos método v3 como válido y siempre usar un selector de frames antes»; `sas/herramientas/apilado.py`, `alineado.py`, `frecuencias.py`, `medidor_psf.py` nuevos, `cometas.py`, `sas/pruebas/seleccion_tomas.py` y `seleccion_tomas_datos.json` nuevos, `lineal/04-preprocesado.md`, anexo K):
  - v3: debayer RCD de SASpro (antes caía al bilineal sin avisar), calientes persistentes, alineado fino con todas las estrellas (`alineado.py`, poli3 por defecto; semejanza elegible), normalización por fotometría, pesos 1/σ²/FWHM y combinación por frecuencias (`frecuencias.py`), FWHM y excentricidad con momentos adaptativos (`medidor_psf.py`).
  - Selección por nota conjunta por noche (`_seleccion_nota`): fuera si la nota con fondo cae bajo 1 − 2·1,4826·MAD o la nota sin fondo bajo 0,67 de la mediana; tope 30 %; avisos con el tope y con más de un 20 % fuera. Se aplica también a las noches con lista de aprobados (antes se saltaban); `seleccion=False` la apaga; `criterio_seleccion='metricas'` da la antigua. El registro dice por qué cae cada toma; la tabla de tomas lleva fondo y nota.
  - Comprobado con medidas reales: IC 63 (102 × 120 s) quita las 24 del crepúsculo y ninguna más; LBN 788 (100 × 180 s) quita 24, entre ellas las 14 que quitó Rafael a mano. Pasada real de LBN 788 con 76 tomas frente a las 100 (mismo poli3): FWHM 2,47 → 2,40 px, a²−b² de las estrellas 0,190 → 0,169, ruido 8×8 +13 %.
  - Alineado: con las mismas tomas, poli3 gana en LBN 788 (a²−b² 0,190 frente a 0,197, esquinas mejor) y semejanza en IC 63 (0,143 frente a 0,153); queda poli3 por defecto.

- **Revisión del 27 dic 2026** (Rafael, tras actualizar SASpro a 2.3.5; `sas/herramientas/color_espectral.py`, `herramientas.py`, `apilado.py`, `manifiesto.json`, `sas/pruebas/color_candidatos.py`, `guia/SKILL.md`, anexos D y K, `lineal/04-preprocesado.md`):
  - Color con una OSC: las curvas de cámara a color (`SONY_COLOR_SENSOR_*`, `SONY_CMOS_*`, `OSC_*` y las de la tabla OSCINDEX de SASP_data) ya llevan la QE del sensor, y se multiplicaban otra vez por la del IMX571. Ahora `calibrarColorEspectral` y `calibrarColor(comparar)` usan el sensor plano (`100%_QE_CURVE`) con ellas y lo dicen en `aviso`; con filtros mono, el IMX571 como antes. La SPCC de SASpro recibe el sensor plano y, desde la 2.3.5, `osc_camera` explícita (la cámara cuyas curvas son las de la cadena; `""` con filtros mono, para que no se quede la cámara guardada en su ventana). `calibrarColor(comparar)` toma también el filtro delante de la OSC (Antlia Triband, ALP-T), como la espectral. M31 (Antlia Triband, 601 estrellas): R/G 3,035 frente a 3,043 y B/G 0,598 frente a 0,599 con la QE doble (−0,2 %); residuo en las estrellas de control < 0,4 % en los dos.
  - MCP por pasos: `recortarVista`, `quitarPedestal`, `medirEstrellas`, `pixelMath` y `listarComandos` no salían en ningún paso del anexo K y no se ofrecían; ahora en L5/NL10, L9, L2–L4/NL8 y «siempre disponibles». Sección de cometas en el anexo K (como la del I) y `correccionCosmetica`, `alinearPorEstrellas`, `colorCurvasCandidatos` y `listaCurvas` en sus filas; las herramientas de cometa de SAS apuntan al anexo K.
  - `paso('cometa')` trae también el apartado de cometas del anexo del programa (K en SASpro, I en Siril), además del D; `leer_ficha`/`leerFicha` ya no cortan un apartado cuyo título va justo debajo del ancla (devolvían sólo el ancla). `por_paso.py` (sas y siril) y `pasos.ts` de los dos MCP, con `dist` recompilado. `capturaVentana` (captura de la ventana de SASpro desde dentro, `utilidades.py`) en «siempre disponibles».
  - La biblioteca de master darks sale de `SETIASTROPILOT_BIBLIOTECA_DARKS` o de `biblioteca_darks` en `~/.setiastropilot/config.json`; `D:\Astronomia\Master\MASTER DARKS` sólo de respaldo si existe. El trabajo de calibración recibe el flat y los defectos de la noche como argumentos.
  - Guía: el orden lineal del SKILL.md nombra el ruido suave (L14) y el continuo (L16); cometas con pasada propia (Lemmon, 28 nov) en el anexo D y en la ficha L4. Hay que resubir la skill a claude.ai.

- **Linux** (19 dic 2026, Rafael: «¿funcionaría en Linux?»; `instalar/instalar.sh` nuevo, `herramientas.py`, `chat.py`, `panel_local.py` de Siril y SAS, `siril/herramientas/pasos.py`, `cosmic.py`, `sas/herramientas/color_espectral.py`, `documentacion.py`, READMEs). En Windows todo sigue igual:
  - `instalar.sh`: lo mismo que `instalar.ps1` (programas, repositorio, Node, Claude Code/Ollama, MCP en Claude Desktop/Claude Code/Codex, `script_path` de Siril, lanzadores de SASpro, `perfil.md`), con `--simular` y copias `.antes-astropilot`.
  - GraXpert, StarNet2, RC Astro CLI y ASTAP se buscan también en `/opt`, `/usr/local`, `~/Applications`, `~/.local/bin`, `~/bin` y `~` (`programas_instalados`); Gaia local de Siril y runtime de SASpro en `~/.local/share` (`dir_datos_usuario`, la misma carpeta que usan Siril y SASpro).
  - Panel de IA local: VRAM y carga por sysfs (amdgpu) o `nvidia-smi`. Strata arranca en Linux (`STRATA_CONTROL`, `STRATA_PYTHON`); sin `netstat` ni ventanas de Windows.
  - Chat: regla de lectura de Claude CLI con `//home/…` (antes `///home/…`); enlaces a ficheros con el programa del escritorio.

- **Previas en plancha** (19 dic 2026, Rafael eligió la opción C, `sas/herramientas/plancha.py` y `siril/herramientas/plancha.py` nuevos, `herramientas.py`, `siril/herramientas/pasos.py`, `chat.py`, `manifiesto.json`, `index.ts` y `dist/` de los dos MCP, anexos I y K):
  - Cada `…Candidatos` guarda además `<grupo>_plancha.jpg`: la de partida y los 6 mejores (mismo orden que antes), con número, id, método, «RECOMENDADO» y `no_cumple`; en gradiente, resultado y gradiente eliminado. El JSON lleva `plancha` y `plancha_orden`.
  - El MCP y los chats mandan al modelo esa plancha en vez de una imagen por previa: en M31, 13 680 → 2 773 tokens de previas (−80 %). La galería del chat sigue con las sueltas.
  - Las previas sueltas a tamaño completo no cambian (disco y JSON) y sirven para el dosier; `verPrevia(ficheros)` (nueva, de las de siempre) se las enseña al modelo en detalle.
  - `*_PLANCHA=0` vuelve a las sueltas (con `IMAGENES=n`). Si falta PIL o falla la plancha, también.

- **Arreglos del MCP por pasos y comparativa de tokens** (19 dic 2026, Rafael, `sas/herramientas/medidas.py`, `sas/herramientas/herramientas.py`, `siril/herramientas/pasos.py`, `sas/puente/puente.py`, `siril/puente/SirilAstroPilot.py`, `index.ts` y `dist/` de los dos MCP, `pruebas/comparativa-tokens-2026-12-19.md` nuevo):
  - `gradienteCandidatos` repetía cada `no_cumple` (se medía dos veces el aplanado); ahora una vez, y las galerías de todas las `…Candidatos` quitan repetidos.
  - La planitud estirada ya no cambia el recomendado a uno con `no_cumple`; si no queda otro, el motivo lo dice. En M31 recomendaba un candidato que se llevaba un 9,5 % de estructura; ahora SRGC + bordes.
  - Trabajos largos tras reconectar: el puente guarda las últimas 40 respuestas (`respuestas/<id>.json`) y `estado(trabajo)` las recoge con `__recoger` aunque el MCP se haya reiniciado; espera como con un trabajo propio.
  - El puente relanzado en el mismo SASpro cargaba las herramientas viejas de `sys.modules`; ahora las descarta.
  - Con SAS y Siril configurados, el resumen de reglas sólo lo manda el MCP del programa abierto al conectar (antes, dos copias: ~3 900 tokens); el otro, una línea, y `paso('reglas')`.
  - Comparativa en el SASpro real, mismo recorrido en los modos antiguo, compacto y por pasos: ≈ 73 200 / 61 450 / 35 650 tokens de contexto al final, 44 440 / 32 680 / 600 fijos por petición; resultados idénticos y sin errores. Reconexión a mitad de gradiente probada. **Siril sin probar dentro del programa; Claude Desktop sin probar** (pasos para Rafael en la comparativa).

- **Previas de cada paso y de los candidatos en las tres interfaces** (19 dic 2026, Rafael, `sas/mcp/src/index.ts`, `siril/mcp/src/index.ts` y sus `dist/`, `sas/herramientas/chat.py`, `siril/herramientas/chat.py`, `siril/herramientas/pasos.py`, `guia/SKILL.md`):
  - El MCP de SAS y el de Siril adjuntan las previas como imágenes en el resultado: en una comparación, la de partida y los 6 mejores candidatos (recomendado primero, luego por número de `no_cumple`), cada uno con su etiqueta y dos imágenes (previa y gradiente eliminado o recorte al 100 %); en un paso, sus JPG. Antes sólo devolvían texto. `*_IMAGENES` cambia el tope (6).
  - Los chats con Claude (CLI) o Codex no pintaban la galería: el resultado llega como «nombre (x s):» + JSON y no se leía. Ahora se lee, la galería enseña los 6 mejores y avisa de los ocultos; a la IA local le llegan las previas en ese orden.
  - Galerías de Siril: el estirado común estaba detrás de un `raise` desde 785f2cf; ahora todos los candidatos lineales con el mismo estirado y, en gradiente, el negro de cada canal anclado al cielo de cada candidato (como en SASpro).
  - Guía (regla 6): enseñar siempre las previas; con más de 6 candidatos, los 6 mejores. Hay que resubir la skill a claude.ai.
  - Probado con un puente falso (9 candidatos) y con datos sintéticos; **sin probar todavía dentro de Siril ni de SASpro**.

- **Instrucciones de conexión en los MCP** (19 dic 2026, `pasos.ts` `instrucciones()`, `index.ts`, `dist/`): al conectarse, el MCP de SAS y el de Siril mandan al cliente (campo `instructions`) un resumen de `guia/SKILL.md` sacado al arrancar: los apartados Principio, Reglas, Imágenes e ids, Siguiente paso y Entorno, con una cabecera que explica `paso()` y `ejecutar()`. 6 878 car. (~1 970 tokens). Con el modo por pasos, Claude Desktop ya no necesita la skill subida (~6 500 tokens menos); lo que falta de SKILL.md (qué se compara, trampas, mapa de decisión) llega en parte con cada `paso()`. No va en los chats (`*_SIEMPRE=1`, que ya llevan la guía); `*_INSTRUCCIONES=0` las quita. Probado con el cliente de prueba (initialize). **Sin probar en Claude Desktop.**

- **MCP por pasos, por defecto** (19 dic 2026, `sas/mcp/src/pasos.ts` y `siril/mcp/src/pasos.ts` nuevos, `index.ts`, `dist/`, `guia/SKILL.md`): con el puente abierto el cliente ve sólo `estado`, `paso` y `ejecutar` (1 745 caracteres, ~500 tokens fijos, frente a 91 800 de SAS y 60 200 de Siril con la lista compacta). `paso(<código>)` trae la ficha, la fila del anexo y las herramientas del paso con sus esquemas (el reparto de `por_paso.py`, pasado a TypeScript; ~18 000 car. por paso, sólo cuando se pide); también `paso('siempre')`, `paso('lineal'|'no_lineal'|'todas')` y `paso('<herramienta>')`. `ejecutar(funcion, args)` lanza cualquier herramienta de la lista blanca validando los argumentos contra su esquema (obligatorios, desconocidos, tipos, enum, mínimos) y devuelve lo mismo, con las previas. `*_COMPLETO=1` vuelve a la lista entera; los chats siguen con la lista entera (`*_SIEMPRE=1`). SKILL.md: con MCP por pasos, `paso()` en vez de leer la ficha. Probado con el puente falso en SAS y Siril (L9, NL1, siempre, cometa, lineal, una herramienta, código malo; `ejecutar` de `gradienteCandidatos` con 8 candidatos → cabecera, original y los 6 mejores con 2 imágenes; argumento inventado rechazado sin llegar al puente). **Sin probar en Claude Desktop ni con Siril/SASpro reales.**

- **MCP según el programa abierto** (19 dic 2026, `sas/mcp/src/index.ts`, `siril/mcp/src/index.ts` y sus `dist/`, chats): con el programa cerrado el MCP sólo ofrece `estado` (~200 tokens en vez de 15 000–35 000); en cuanto el puente contesta (al pedir la lista o al llamar a `estado`, que en SAS arranca el puente si SASpro está abierto) da la lista completa y manda `tools/list_changed`. `*_SIEMPRE=1` lo desactiva; los chats de Siril y SAS lo ponen. Probado con un puente falso (cerrado → 1 herramienta, abrir → aviso y 86/64 herramientas); **sin comprobar si Claude Desktop recarga la lista con el aviso**: si no, abrir el programa antes de empezar la conversación.

- **Tokens fijos por interfaz** (19 dic 2026, `pruebas/tokens-por-interfaz.md` nuevo): qué guía lee cada interfaz y cuánto pesa cada pieza (chat de SAS ~41 000 tokens fijos por mensaje, Siril ~32 000, Claude Desktop sin `COMPACTO` 45 000–70 000+). En el Claude Desktop de Rafael se puso `COMPACTO=1` a SAS y Siril (~22 000 tokens menos); el instalador (`instalar/instalar.ps1`) lo pone al registrar los MCP en Claude Desktop, mezclando `env` con lo que ya hubiera.

- **Drizzle en el apilado de Siril y SASpro** (30 nov 2026, Rafael, `siril/herramientas/apilado.py`, `sas/herramientas/apilado.py`, `sas/herramientas/drizzle.py` nuevo, manifiestos, ficha 04-preprocesado, Anexos I y K). `apilarCandidatos` compara ahora el drizzle en vez de dejarlo a petición:
  - `drizzle='auto'` por defecto: en OSC con dithering suficiente, Bayer drizzle ×1 (cada fotosito a su canal, sin debayer; pixfrac 1, núcleo cuadrado) frente al debayer normal; ×2 solo con FWHM mediana de las tomas < 2 px y ≥ 50 tomas (mono con pixfrac 0,5 y 0,7). Usa el rechazo y los pesos del mejor apilado normal. También `'ambos'`, una escala o `false`.
  - Mide el dithering tras el registro (ocupación de las posiciones subpíxel en el periodo Bayer de 2 px en OSC o en el píxel en mono, y amplitud) y no hace drizzle en `'auto'` si no llega (< 15 tomas u ocupación < 0,5).
  - Un ×2 solo se recomienda si afina la FWHM ≥ 5 % en píxeles nativos; entre drizzle y normal decide el ruido a escala gruesa (`ruido_grueso`: diferencias entre bloques vecinos de 8×8 píxeles nativos), porque por píxel el ruido correlacionado del núcleo hace parecer más limpio el drizzle (prueba con IC 1805 Hα, 16 tomas: −25 % por píxel que no era ruido real).
  - Siril: segunda calibración sin `-debayer` en `process_drz` (sin repetir masters) y `seqapplyreg -drizzle -kernel=square -prefix=`. SASpro: drizzle propio (núcleo cuadrado alineado con los ejes, media ponderada por área, rechazo contra el apilado normal ganador, huecos rellenados con él y avisados), previas de todos los candidatos con el mismo estirado. Probado fuera de SASpro con datos sintéticos (posición y flujo conservados, sin huecos con 30 tomas, trazo de satélite rechazado). **Sin probar todavía dentro de Siril ni de SASpro.**

- **Cometas: primera pasada real con el Lemmon (33 CR3 sin flats) en SASpro y Siril** (27–28 nov 2026, Rafael, `cometas.py`, `tomas_estrellas.py` y `limpieza_tomas.py` nuevos en `sas/` y `siril/`, `rc.py`, `hiperbolico.py`, `medidas.py`, `herramientas.py`, `pasos.py`, `apilado.py`, `nucleo.py`, guía). Arreglos de lo que Rafael vio en los finales:
  - **Estrellas redondas y sin pares** (`tomas_estrellas.py`): detecta tomas desdobladas, pesos por toma, R y B alineados al verde y la zona sin datos enmascarada (antes daba pares falsos a 4 px). La capa de estrellas sale de esas variantes; el cometa va con todas las tomas.
  - **Tomas sin flats** (`limpieza_tomas.py`): bandas por toma, motas de polvo con flat local (el cielo debe ser más claro en las 8 direcciones, ya no confunde el viñeteo de las esquinas), recorte a la zona cubierta y desfase del campo en la unión.
  - **Unión** (`combinarCometaEstrellas`): modo `mascara`, medida de trazos y cuña de ±50° en la cola; `nucleos_grandes` (por defecto en lineal, sólo SAS): los núcleos quemados de las estrellas grandes, que la calibración deja verdes, rosas o azules porque cada canal satura a un nivel distinto, toman el tono del anillo no quemado, el brillo de un Moffat ajustado a las alas y, hasta 3·r + 8 px, un tono simétrico anillo a anillo (quita también el arco verde bajo las estrellas). En el Lemmon: 15 estrellas, cambio de tono núcleo–anillo 0,059 → 0,006.
  - **Núcleos tras NoiseXTerminator y BlurX**: `proteger_nucleos_nxt` (NXT rehacía núcleos de 0,85–0,91 a 1–2 distinto por canal), cúpula en `reparar_nucleos` y `proteger_nucleos_deconv`.
  - **Fondo y estirado**: trayectoria y núcleo en un json junto a cada paso (`guardarImagen` lo copia), membrana con relleno de huecos, candidato `pie_suave`, tope del punto negro por canal y rodilla dentro del estirado hiperbólico (después dejaba una meseta).
  - **Cielo final 0,10 en cometas** (elegido por Rafael): `fondoCandidatos` tipo cometa, `exportarFinal` (tope 0,13, avisos por encima de 0,13 y por debajo de 0,06, coma quemada y recorte por canal) y la guía (Anexos D, I, K, 05-boost).
  - Otros: `abrirImagen`/`activarVista` de SAS sin estirado de pantalla en imágenes ya estiradas; `guardarImagen` de SAS con bits "32" guardaba en 8; `nitidezLineal` de Siril recorta los núcleos > 1 en vez de dividir la imagen por 2; el ruido de Siril elige por el máximo entre ruido fino y grueso.
  - Probado en SASpro hasta el final v8 (cielo 0,101, coma quemada 0 %, trazos 0). En Siril se probó hasta la v4; lo de después (limpieza de tomas en `apilarCometa`, `proteger_nucleos_nxt` en `_rcastro`, cielo 0,10) **no se ha probado en Siril**. Pendiente: motas verdes junto a la coma y `nucleos_grandes` en Siril.

- **Herramientas de cometas en SASpro y Siril** (27 nov 2026, Rafael, `sas/herramientas/cometas.py`, `siril/herramientas/cometas.py`, manifiestos, README, Anexo I). Escritas desde cero, con los mismos nombres y criterios en los dos:
  - `apilarCometa`: registro por estrellas (N de N), apilado de estrellas, núcleo en cada toma y recta en el tiempo (`DATE-OBS` + `EXPTIME`/2), apilado en el núcleo comparando rechazos y mediana / media con máscara de estrellas por toma; métodos A (quitaestrellas con el núcleo protegido) y B (sin estrellas por toma) opcionales. Mide ruido, restos de estrellas fuera de la coma y señal de coma y cola; recomienda y deja cargado el cometa. `planSolo` sin tocar el programa.
  - En Siril: calibración compartida con `apilarCandidatos` (`_preparar` en `apilado.py`); como no hay comando de script para el registro de cometas, la traslación va en el `.seq` con `seqapplyreg`, con el signo comprobado en 3 tomas (correlación de fase) y numpy si no cuadra.
  - `combinarCometaEstrellas` (pantalla con el mismo estirado o suma lineal; estrellas apagadas en la trayectoria del núcleo; `cola_tapada_pct`), `transferirColorCometa` (ajuste lineal por canal del apilado de estrellas, se niega con R² < 0,98) y `larsonSekanina` (solo análisis).
  - Probadas fuera de los programas con datos sintéticos (10 tomas, cometa que se mueve 39 px): alineado 10 de 10, recta a 0,29 px rms, signo de la traslación acertado con las dos convenciones, color recuperado con R² = 1. Arreglados en la prueba: comprobación del desplazamiento engañada por una estrella cercana, banda oscura en la unión (ruido del cielo en la capa de estrellas) y bordes falsos en Larson-Sekanina. Falta la prueba en SASpro y en Siril reales.

- **Cometas en la guía** (27 nov 2026, Rafael, guía: Anexo D, lineal 04/09/12, no lineal 01/03/05/08/09, Anexo I, SKILL). Nuevo tipo de objeto, general (sin cometas concretos), sacado de tutoriales y sin pasada propia todavía.
  - Flujo completo en el Anexo D.
  - En el Paso 4 lineal, los **dos apilados**: estrellas, alineado en estrellas; cometa, alineado en el núcleo. Candidatos A (el rechazo quita las estrellas) y B (estrellas fuera en cada fotograma, sólo con cola), con rechazos winsorized 3/3, 1/1 y MAD 1/1, y la comprobación de N de N fotogramas.
  - Reglas cortas en los pasos:
    - gradiente: muestras fuera de la trayectoria, por fotograma si el cometa está bajo, modelo sin cola, viñeteo sin flats;
    - color: en el apilado de estrellas y pasado al del cometa, nunca en un fotograma suelto;
    - estirado: cometa y estrellas por separado;
    - SCNR: nunca en la coma, porque el verde del C2 es real;
    - realce: compresión multiescala de 5 y 4 capas, contraste local suave y Larson-Sekanina sólo como análisis;
    - estrellas y recombinación: las estrellas salen del apilado de estrellas.
  - Procesos concretos en Siril (registro de cometas, `seqstarnet`). PixInsight queda fuera.

- **Instalador: Claude gratis con Claude Desktop** (23 nov 2026, Rafael, `instalar/instalar.ps1`, README). A un compañero, al escribir `claude` en la terminal, Claude Code le pidió suscripción: no tiene plan gratuito. La opción 1 del instalador explica ahora las dos vías: la app Claude Desktop con cuenta gratis (servidores MCP en `claude_desktop_config.json`, guía con **+** > `SKILL.md`, solo con Sonnet, aviso de que la cuota puede agotarse a mitad de un procesado y de Gemini o Qwen local como alternativa) y Claude Code solo si se tiene suscripción o API (pregunta antes de instalarlo; con `-SinPreguntas` no lo instala). Claude Desktop recién instalado y sin abrir también queda configurado (crea `%APPDATA%\Claude`) y, si existe la copia del paquete MSIX, se configura igual. README con la sección «Claude Desktop (gratis)». Tras instalar Claude Code: `claude --version`, `~\.local\bin` al PATH del usuario (sin estropear las entradas con `%VARIABLES%`) y `claude` en otra ventana para iniciar sesión. Nuevo `instalar\Claude-MCP.cmd` (`-SoloMCP`): doble clic y solo registra los MCP en Claude Desktop y Claude Code.

- **WBPP: plan antes de lanzar y modo sesiones automático** (16 nov 2026, Rafael, `preproceso.js`, Lite, guía). Segunda pasada de PiAstroPilot con IC 1805: el modelo llamó a `lanzarWBPP` sin `sesiones` y WBPP rechazó los 12 masters en FITS y calibró sin flats.
  - `lanzarWBPP` sin `confirmar: true` ya no lanza: devuelve el plan (`esperando_confirmacion`) para que el usuario lo vea; se lanza repitiendo la llamada con `confirmar: true`. Sin parar sólo si el usuario pidió el procesado completo. **Las llamadas a `lanzarWBPP` de antes sin `confirmar` ya no lanzan.**
  - Con lights en varias carpetas o masters en FITS pasa sola a `sesiones: "auto"` (lo dice en `control.medido`).
  - `seleccionarSubs` acepta `lista: true` / `csv: true` (antes, error «String expected»).
  - Lite: la serie de pasos para sola con el plan de WBPP salvo «procesado completo» / «hasta el final». En el módulo para el modelo con «PARO:» (lo pide el resultado y el manifiesto); el texto del prompt del módulo no cambia hasta la próxima build.
  - Guía: «Plan antes de apilar» en el Paso 4 y `confirmar` en el Anexo J.

- **Apilado de mono con varios filtros por noche** (16 nov 2026, Rafael, `preproceso.js`, `web.js`). Lo que falló en la primera pasada de PiAstroPilot (build109, Qwen) con IC 1805 (ATR2600M, Hα/OIII/SII de 3 nm, masters de NINA junto a `LIGHT` en cada noche):
  - **`lanzarWBPP` con salida `.../masters` dejaba fuera todos los lights**: con `detectMasterIncludingFullPath` WBPP los tomó por masters en FITS y los rechazó (0 operaciones). La salida ya no puede contener «master» (tampoco en plural) y se avisa antes del plan.
  - `lanzarWBPP`: un flat por noche Y por filtro (`flatJuegos`), los masters de flat que están en la carpeta de la noche, darks de flats por tipo (`ppTipoCal`, `ppCalRecursivo`) y masters en FITS copiados como `.xisf` en `_entrada`. Si todos los flats son masters (ya calibrados), no se pasan darks de flats.
  - `revisarCalibracion`: cada fichero por su tipo y no por la carpeta (los master darkflat ya no salen como flats «muy oscuros»); cada grupo de lights sólo con los flats de su filtro; cámara mono, un canal `L` en lugar de R, G y B repetidos; con master flats, los darks de flats no hacen falta.
  - `seleccionarSubs`: sólo lights (con la carpeta del objeto medía el master dark de la raíz) y, si junto a los lights hay una carpeta de rechazados, lo que rebasa un umbral queda como dudoso en vez de rechazarse otra vez (`reseleccionar: true` para lo contrario).
  - `simbad`: un cúmulo con Sharpless, RCW o Gum entre sus identificadores es también una región HII (`nebulosa_asociada`, `nota`); IC 1805 salía sólo como cúmulo abierto y el modelo concluyó que en 3 nm no habría señal. `documentarObjeto` usa entonces la emisión de una región HII.

- **WBPP con varias noches y un flat por noche** (12 nov 2026, Rafael, `preproceso.js`). `lanzarWBPP` acepta `sesiones` (`"auto"` o lista), `referencia`, `agrupar` (`"global"` por defecto o `"noche"`), `planSolo`, `copiar` y `forzar`. Monta `<salida>/_entrada` con enlaces duros y pone en la ruta el tipo, la noche (`NOCHE_…`, palabra clave de agrupación) y el filtro, que WBPP lee cuando la cabecera no los trae (DWARF). `estadoWBPP` comprueba el flat de cada noche (`flats_por_noche`). `seleccionarSubs` devuelve `mejor_sub`. Nueva `drizzleWBPP` (sólo si se pide): DrizzleIntegration ×2 sobre los `.xdrz` y `.xnml` que deja WBPP, Bayer drizzle en OSC. Siril: `drizzle` acepta la escala (`true` = ×2) y en OSC hace Bayer drizzle.
  - `ppHeader` tumbaba PixInsight al leer una propiedad XISF que no existe (master flat de la DWARF): ahora sólo lee las que están.
  - `ExternalProcess.startDetached` con lista de argumentos falla en la versión actual ("String expected"): la segunda instancia se arranca con un `.cmd` y `start`.

- **Probada con cámara monocromo y banda estrecha** (12 nov 2026, Rafael). Nebulosa de la Tarántula: KAF-11000 con rueda, LRGB + Hα, OIII y SII, paleta SHO con estrellas de la RGB. Lo aprendido:
  - **NXT ignoraba el nivel** (`ruido.js`): con sólo `denoise` y `denoise_intensity`, 0,1 y 0,95 daban lo mismo. Ahora `rdNXT` pone también la intensidad por frecuencia (0,1 → −8 %, 0,95 → −67 %). Las comparaciones de niveles de NXT anteriores no valen.
  - `ruidoCandidatos` prefiere los candidatos cuya residual es sólo ruido (`residual_estructura` ≤ 2); antes ganaba TGV 1,0 con 2,98.
  - **`prepararEstrellas` cambiaba el color** de las estrellas débiles: el suelo por canal exageraba su tono (azul/rojo medio de 1,23 a 1,82 en un campo denso). Ahora, por defecto, un suelo común sobre el máximo de R, G y B (`suelo: "color"`; `"canal"` = antiguo). `saturacion` acepta un número (antes se ignoraba). Mensaje para campos muy densos.
  - `calibrarColor`: con más del 60 % del campo con señal, el «cielo no neutro» pasa a `aviso`.
  - `alinearMasters`: los `_alin` se guardan con id `<nombre>_alin` (antes `alCROP`, `alCROP1`…). Sin probar en una alineación nueva.
  - Fichas: datos de terceros y campos densos (Paso 1 lineal), filtros mono sin QE del sensor, campo lleno de nebulosa y dos RGB que no coinciden (Paso 12), meseta del núcleo en nebulosas: el mismo GHS con `altoMax` más estricto, no otro método, porque MAS cambió los colores de la SHO (Paso 1 no lineal), suelo común y campos densos (Paso 8 no lineal), cinco anti-patrones nuevos (Anexo F), notas de NXT y SPCC mono (Anexo J). README: probado con mono y banda estrecha.

- **Estrellas, color y nitidez para elegir** (11 nov 2026, Rafael).
  - **Estrellas en el Paso 8 no lineal.** El Paso 1 sólo estira la starless; la capa de estrellas se queda lineal y se estira justo antes de recombinar. Nueva `estirarEstrellasCandidatos` (estrellas.js): estirado de la guía (galaxias, el mismo que la starless; resto, arcsinh k 3000) y tres candidatos para elegir: recomendada, +20 % de tamaño y +10 % de saturación, +50 % y +20 %. Tamaño por área de estrellas (subiendo las alas débiles, sin dilatar); previa combinada con la starless terminada, recorte al 100 % y aporte.
  - `estirarCapas` ya no estira las estrellas (`estrellas_pendientes`; `estirarEstrellas: true` = modo antiguo) y la capa de estrellas es opcional. El registro del GHS al fallo se guarda también en un fichero temporal (el MCP arranca un script nuevo en cada llamada) con lo sumado al neutralizar el cielo.
  - **Color para elegir** (Paso 5): `colorCandidatos` (neutra, saturación al fallo, viva, cálida, fría, contraste suave y medio, con miniaturas), `saturarTono` (un solo tono) y `derivaColor` (giro del tono del objeto, % de píxeles muy saturados). Regla 2 aclarada (cálida y fría son elección del usuario sobre color calibrado) y regla 6: en color, nitidez y estrellas elige el usuario.
  - **Nitidez para elegir** (Paso 7): `nitidezCandidatos` (UnsharpMask suave, equilibrada y acentuada con máscara sobre la starless).
  - Máscara por color (`crearMascara` `tipo: "color"`), recorte del gamut al pasar a sRGB en `exportarFinal`, limpieza cosmética antes de exportar, tabla de diagnóstico de halos y artefactos ópticos (detalle del Paso 8) y controles nuevos en el Anexo B. De las láminas de color, contraste, gamut, nitidez y artefactos que pasó Rafael.
  - Lite: los pasos de elegir paran con «PARO:»; miniaturas con recorte al 100 % y resumen. Módulo: pistas de los pasos 1, 4, 5, 7 y 8 al día (necesita build nueva). Siril: anotado como pendiente en el Anexo I.

- **Skill neutra `astro-procesado`** (10 nov 2026), válida igual para PixInsight y Siril (antes `astro-procesado-pixinsight`).
  - `SKILL.md` reescrito sin nombres propios de un programa: reglas, «Imágenes e ids», tabla «Qué se compara en cada paso» (paso → qué se decide → medidas), Internet, Siguiente paso, Entorno y Trampas en neutro. Se lee junto con el **arranque** del anexo del programa.
  - Anexo J: sección «Arranque en PixInsight» con la tabla «Funciones por paso» (antes en `SKILL.md`), «Siempre disponibles», entorno MCP/panel/Lite, Internet, trabajos largos, tabla de nombres de PixInsight de las técnicas neutras y trampas propias. Anexo I: «Arranque en Siril» con las herramientas por paso de SirilAstroPilot y las siempre disponibles.
  - Fichas lineales y no lineales sin nombres exclusivos de PixInsight (PixelMath, STF, MAS, LHE, HDRMT, MGC, WBPP, LinearFit, ScreenStars, funciones JS…): lo específico pasa a la sección del paso en `J-pixinsight/lineal.md` y `no-lineal.md` (nueva sección del Paso 11 no lineal). Títulos neutros en los pasos 3, 5, 6, 14, 15 y 16 lineales (los ficheros no cambian de nombre).
  - Sin objetos concretos en reglas y ejemplos (por tipo de objeto). Anexos B, D, F y G revisados con el mismo criterio.
- **Una sola guía para varios programas** (10 nov 2026). Las fichas (`lineal/`, `no-lineal/`) dicen qué hacer, por qué y con qué criterios, con nombres neutros; el cómo de cada programa pasa a anexos bajo demanda.
  - Nuevo **Anexo J (PixInsight)**: `anexos/J-pixinsight.md` (índice y tabla de nombres neutros ↔ nombres de PixInsight) y `anexos/J-pixinsight/lineal.md` y `no-lineal.md` con lo que antes iba en las fichas: los bloques «A mano en PixInsight», «En una llamada» con sus ejemplos de llamada y los párrafos de funciones concretas. En las fichas queda una línea «Cómo hacerlo» con los enlaces a los anexos.
  - Nuevo **Anexo I (Siril)**: herramientas de sirilastropilot y comandos de Siril por paso.
  - Ficha 9 (gradiente) reescrita con nombres neutros; párrafos de las fichas 12, 14, 1 y 5 no lineales, 2 y 9 no lineales cambiados por su criterio neutro.
  - `SKILL.md`: una línea con el anexo de cada programa, I y J en la lista de anexos, `copia_objeto` en vez de `gcStructCopy` y tokens del índice recalculados.
  - Nombres neutros en los resultados (los mismos que en Siril): `gradienteCandidatos` devuelve `copia_objeto`, `objeto_quitado_pct` y `gradiente_restante`; `estirarCandidatos`, `separacion`; `reducirRuido` y `ruidoCandidatos`, `ruido_rel`; `contrasteCandidatos`, `contraste_ganado_pct` y `ruido_rel`. Los nombres antiguos (`gcStructCopy`/`corr`, `come_objeto_pct`, `fondoResidual`, `senal_debil_en_ruidos`) siguen como alias durante una versión.
  - PiAstroPilot Lite y el módulo leen los nombres neutros (con los antiguos de respaldo); el prompt del módulo manda al Anexo J para las llamadas y Lite explica los nombres. El módulo necesita build nueva.

- **PiCopilot pasa a llamarse PiAstroPilot** (9 nov 2026): ya existe otro producto «PI Copilot». Cambian la carpeta (`piastropilot/`), los ficheros y clases del módulo (`PiAstroPilot*.cpp`, `PiAstroPilot-pxm`), el script (`PiAstroPilotLite.js`, menú *Script > PiAstroPilot*), el servidor MCP (`piastropilot-mcp`, herramientas `mcp__piastropilot__*`, runner `piastropilot-runner.js`, datos en `~/.piastropilot`), las variables `PIASTROPILOT_*` y las claves de ajustes (los ajustes guardados con el nombre antiguo no se leen).

- **Sin código generado por el modelo** (9 nov 2026, licencia PCL cláusula c): los modelos sólo proponen llamadas a funciones de la guía, validadas contra el manifiesto; fuera `run_script`, el contrato de la API PJSR y los bloques PJSR de las fichas. En Lite, fuera «Ejecutar sin preguntar» y «Procesado completo».

- **SKILL.md revisado** (9 nov 2026).
  - Tabla única «Funciones por paso» con todas las herramientas del manifiesto (en negrita las que comparan) en lugar del párrafo largo por fichero; secciones nuevas «Vistas e ids», «Internet» y «Siguiente paso», que antes sólo llevaban los prompts de Lite y del módulo.
  - Regla 3 con ArcsinhStretch (lo compara `estirarCandidatos`), el STF y el tipo de objeto antes de estirar; nueva regla «Comparar siempre»; aclarado que el `run_script` retirado es el del MCP antiguo y no el de `picopilot`.
  - Trampas nuevas: ids inventados, `Clase.prototype.CONSTANTE`, `w.isNull`, `console.log`, repetir un script fallido, internet como dato.
  - «Modelo por paso» (regla N) pasa al nuevo `anexos/H-modelo-por-paso.md`: no sirve con un modelo local y ocupaba ~700 tokens.
  - `manifiesto.json`: `revisarCalibracion` es del Paso 4 y `seleccionarSubs` del 3 (estaban cruzados); `starStretch`, `backgroundEnhance` y `darkStructureEnhance` con su paso. `envolturas/local.md` y `chatgpt.md` al día.

- **MCP picopilot: correcciones y modo compacto** (9 nov 2026).
  - `gradienteVarias` estaba en `manifiesto.json` pero no en la `LISTA` del runner: el MCP la ofrecía y el runner la rechazaba. Añadida.
  - `screenStarsCombine` y `screenStarsExtract` (realces.js) son ahora herramientas MCP, como decía `SKILL.md`.
  - Nuevo campo `resumen` en el manifiesto (20 herramientas con descripción larga). `PICOPILOT_COMPACTO=1` lo usa en vez de la descripción y `PICOPILOT_FASE=lineal|no-lineal` ofrece sólo las herramientas de esa fase: la lista baja de ~10.900 tokens a ~6.600 (lineal) o ~4.700 (no lineal). Sin las variables, todo igual que antes.
  - PiCopilot Lite usa el `resumen` cuando existe al listar las funciones para el modelo.

- **Lo aprendido comparando LDN 1235 de Qwen (build89) con la v1 de Opus** (7 nov 2026, datos de Dominic Gareau). Qwen dejó el polvo casi pegado al cielo (cuerpo 0,009 por encima frente a 0,051), estrellas hinchadas (9,5 % del campo frente a 1,8 %) y llamó al objeto IC 63. Cambios:
  - `estrellas.js`: si la limpieza < 0,005 se lleva > 10 % del brillo, prueba < 0,002; si tampoco, sólo avisa (ya no manda a `extraer`). `no_cumple` nuevo si la capa pasa del 10 % de píxeles > 0,02 (hinchada).
  - `estirado.js`: `estrellas: "extraer"` da `no_cumple` si la capa pasa del 10 % (es sólo para galaxias); nuevo `tipo: "nebulosa_oscura"` (cielo 0,15, ruidoMax 0,20; sin calibrar).
  - `bandaestrecha.js`: `medirContinuo` explica que el canal es 0/1/2 y que con un solo master RGB el Paso 16 no aplica (antes fallaba con un error de getSamples).
  - PiCopilot (prompt): `extraer` sólo en galaxias, `nebulosa_oscura` para polvo, no inventar el nombre del objeto ni la carpeta, continuo sólo con banda estrecha, NXT 0,50 en el Paso 15 tras el 14.

- **Lo aprendido comparando M31 de Qwen (PiCopilot build88) con M31 v7 de Opus** (7 nov 2026, mismo master). Qwen salió casi sin estrellas (269 detectables frente a 13 721), con el núcleo y M32 quemados (meseta de 22 px) y el fondo manchado. Cambios:
  - `estirado.js`: `estrellas: "extraer"` saca la capa de estrellas con el mismo estirado que la starless (se repiten las pasadas de GHS y los puntos negros sobre starless + estrellas y se separa con `screenStarsExtract`); `tipo: "galaxia"` lo usa por defecto. Nueva medida `meseta_nucleo` con `no_cumple` si pasa de 3 px.
  - Nuevo `nucleo.js`: `comprimirNucleo` (HDRMT 7 capas al 60 % con máscara de bulbo, la receta de Opus) y `medirMeseta`. Añadido al runner y al manifiesto del MCP.
  - `estrellas.js`: la limpieza < 0,005 sólo se aplica si quita ≤ 10 % del brillo; `no_cumple` si la capa queda casi vacía; corregido el control del p90 (pedía 0,15–0,35 y la ficha 0,08–0,13).
  - `recombinacion.js`: `no_cumple` (no existía) con `aporte_estrellas_pct` < 0,5 % (Qwen: 0,19 %), fondo que sube o baja y recorte nuevo.
  - `ruido.js`: en no lineal, el moteado > 1,5 ya no sugiere subir el NXT (no lo arregla); aviso si un denoise sube el moteado más de 0,5; Paso 15 en RGB a 0,50 si ya hubo NXT suave en el 14.
  - `lineal.js`: el cielo no neutro del checkpoint dice que no se pase a no lineal sin `neutralizarCielo`.
  - Fichas 1, 5, 6, 8 y 9 no lineales, Anexo D (cadena de M31) y trampas de `SKILL.md`.
  - PiCopilot (prompt de Qwen): `tipo: "galaxia"` obligatorio en galaxias, `comprimirNucleo` en el orden, no seguir con `no_cumple` sin resolver y no inventar umbrales.

- **Idioma**: el asistente responde ahora en el idioma en que se le pregunte (inglés o cualquier otro), no sólo en español; la guía sigue escrita en español. Actualizadas las envolturas de ChatGPT y de modelos locales y el README.

- Guía: **MLDenoise frente a NoiseX**, medido en IC 1396 (Hα, OIII, SII) con una referencia de subs independientes. Nueva ficha `guia/detalle/lineal-15-denoise-mldenoise.md` (método, puntuaciones, parámetros de MLDenoise y receta híbrida ML fino + NXT grueso, que gana en los tres canales) y resumen en el Paso 15 lineal. Trampa documentada: NXT repetido sobre el mismo id de ventana devuelve el mismo resultado.
- Guía: el **denoise principal por defecto** (Paso 15 lineal) pasa a ser el híbrido MLDenoise + NXT 0,95, la mejor opción medida; NXT solo (0,95, ya no 0,70–0,80) queda como alternativa si no hay modelo de MLDenoise. Actualizados SKILL.md (orden lineal) y el Paso 6 no lineal.

- Guía: nueva sección **"Modelo por paso: rápido o potente"** en `SKILL.md`, válida para Claude (Sonnet/Opus, % medidos) y ChatGPT (nivel estándar / máximo razonamiento, % provisionales), con la regla N.

- **Guía optimizada para gastar menos contexto con cualquier modelo** (Claude, ChatGPT, local):
  - `guia/SKILL.md` es ahora el núcleo común: reglas, orden, sesiones por fase, funciones del watcher, entorno, trampas más frecuentes, mapa e índice. Arranque de ~6.150 a ~2.460 tokens: `00-perfil-y-entorno.md` sólo se lee para configurar y el Anexo F completo cuando algo falla.
  - **Sesión por fase**: el checkpoint lineal (Paso 17) escribe `estado.md` y la fase no lineal empieza en una sesión nueva leyéndolo.
  - **Fichas en dos capas** (piloto en Gradiente, Estirado y Estrellas): la ficha lleva lo necesario para ejecutar y controlar; el porqué, las medidas y las recetas largas pasan a `guia/detalle/`. Esos tres pasos bajan de ~9.340 a ~3.450 tokens.
  - Cuándo, por qué y cómo de las funciones de `realces.js`, en sus pasos (1, 5, 8 y 9 no lineales) en vez del índice.
  - Nuevas envolturas `guia/envolturas/chatgpt.md` y `guia/envolturas/local.md` (prompt de sistema y parámetros de Ollama).
  - Corregido: el código de MGC del Paso 9 lineal lo aplicaba dos veces; el Anexo F prohibía el mapa de estructuras oscuras que ahora implementa `darkStructureEnhance` (vale si su máscara sigue estructuras reales).

### Watcher v0.5.1-v8 (2026-10-31)
- Nuevo `guia/herramientas/realces.js`, incluido en el watcher v8: **Star Stretch** (`starStretch`), **ScreenStars** (`screenStarsCombine`, `screenStarsExtract`), **DarkStructureEnhance** (`darkStructureEnhance`) y **BackgroundEnhance** (`backgroundEnhance`), que no se podían lanzar desde el watcher. Son reimplementaciones de sus algoritmos con los mismos procesos y parámetros (créditos a sus autores en el fichero); comparadas con los originales en PixInsight 1.9.6, la diferencia máxima es 0 en todos los casos probados. Guía actualizada: Anexo A, `00` y pasos 1, 5, 8 y 9 no lineales.

- Guía **reestructurada como flujo de trabajo** (propuesta del autor, revisada): `guia/referencia/` se sustituye por `lineal/` (17 pasos), `no-lineal/` (11 pasos) y `anexos/` (A–G), con un fichero por paso (por qué, parámetros, código PJSR y control). `SKILL.md` queda como índice ligero con las reglas y el mapa de decisión. Se incorporó el contenido que faltaba de los temas anteriores (composición natural Hα/OIII + RGB, protocolo de paletas, blue bloat, controles de calidad, rejilla BXT/NXT, flujo OSC5) y se corrigió: orden único gradiente → BXT Correct Only → SPCC; NXT principal sobre la starless en lineal; umbrales del checkpoint lineal; mezclas y restas con PixelMath usando otras imágenes por su id (sin iconos inventados); variable que tapaba el constructor de SCNR.

- Guía: la astrometría para SPCC, SPFC y MGC se resuelve con `blindSolve("<vista>")` desde el watcher v8, sin pedir al usuario que lance ImageSolver. Tras recortar, rotar, BXT o GraXpert se puede volver a resolver en vez de trasladar la solución a mano. Corregido además que para lanzar un script del menú no basta con pausar el watcher: hay que pararlo. Cambios en `SKILL.md`, `00`, `01`, `06`, `07`, `12`, `21` y el README.

### Watcher v0.5.0-v8 (2026-10-30)
- Nuevo `watcher/pixinsight-mcp-watcher-v8.js` para **PixInsight 1.9.6+**, con el motor JavaScript v8 (`let`/`const`, flechas y clases en `run_script`). El watcher clásico v0.4.14 se mantiene para versiones anteriores.
- **BlindSolver integrado**: `blindSolve("<vista>", opciones)` desde `run_script` (y comando `blind_solve`) resuelve la astrometría a ciegas con el índice de Gaia, sin parar el watcher y sin diálogos (≈1 s en 2427×1894 y 3008×3008). Opciones: escala (`minScale`/`maxScale`, ″/px), diagonal (`minField`/`maxField`, grados), región del cielo (`regionRA`, `regionDec`, `regionRadius`) y `timeLimit`. Si la imagen ya tenía solución, la conserva y devuelve la comparación (desplazamiento del centro, escala, rotación, paridad).
- Quitados los includes del ImageSolver antiguo de AdP, que no usaba ningún comando.
- `File.searchDirectory` y `System.msleep` en lugar de las funciones obsoletas, con respaldo para versiones que no las tengan.

- Guía: **prueba medida de GraXpert 4.0.0** en M31, LDN 1235, IC 1396 e IC 63. El método predeterminado pasa a ser **sample_free con escala 10** (antes IA): la IA se comió el 18–21 % de M31 y copió las nubes de IC 1396 en el modelo; su suavizado y la protección de estructuras de sample_free casi no influyen. Tabla de resultados en `20`; `SKILL.md`, `06`, `07` y `21` actualizados.
- Herramientas: `graxpertBGE()` usa sample_free escala 10 por defecto (opción `scale`); `gradcompare.js` añade `gcStructCopy`, la medida más fiable de cuánto objeto copia un modelo de fondo.
- Guía: **GraXpert IA pasa a ser el método predeterminado de corrección de gradientes**; la comparativa con MGC, plano robusto y DBE queda para cuando su modelo no convence o en objetos de riesgo (nebulosas oscuras, polvo/IFN, objetos que llenan el campo). Cambios en `SKILL.md`, `00`, `06`, `07`, `20`, `21` y el perfil de ejemplo.
- Guía: nueva herramienta `guia/herramientas/gradcompare.js` con métricas para comparar correcciones de gradiente sobre la luminancia binada: señal del objeto que se come el modelo (abombamiento frente a un polinomio de grado 2 ajustado en el cielo), señal conservada, gradiente residual del cielo y anillo oscuro. Validada con casos sintéticos; pendiente de probar en PixInsight.
- Guía: nueva herramienta `guia/herramientas/graxpert.js` para usar GraXpert desde el watcher llamando a su ejecutable por línea de comandos (el script de PixInsight no se puede lanzar): fondo con IA, RBF, Kriging, Splines o sample_free, modelo de fondo, denoise, y astrometría copiada del original.
- Guía: regla de orden lineal en `SKILL.md` y `00-reglas-y-api-basica.md`: nunca NXT antes de BXT; el NXT principal (0,70–0,80) sólo sobre la capa sin estrellas en lineal.
- Guía: nuevo tema `00-reglas-y-api-basica.md`, de lectura obligatoria (reglas de parar en vez de improvisar, prohibido ajustar el color a mano, API básica de PJSR, proceso frente a script, requisitos que hacen fallar SPCC), a partir de los fallos de un procesado de M31 hecho por un agente local; las reglas clave también en `SKILL.md`.
- Guía: nuevo tema `20-graxpert-comparativa-gradientes.md` (cómo funciona GraXpert y protocolo con métricas para comparar MGC, GraXpert, plano robusto y DBE en cada objeto).
- Guía: nuevo tema `21-bxt-nxt.md` (orden lineal con BXT Correct Only antes de SPCC, ajustes por tipo de objeto, PSF manual, iteraciones y separación HF/LF de NXT, rejilla de variantes con medidas).
- Guía: quitado el NXT ligero antes de BXT (RC-Astro desaconseja reducir ruido antes de deconvolucionar); `05`, `06`, `07` y `SKILL.md` enlazan los temas nuevos.
- Caso práctico de IC 63 en `docs/casos/IC63/` (selección de subs, HDR con tomas cortas, gradiente, continuo, estrellas), enlazado desde el README.

### Watcher v0.4.14 (2026-10-28)
- `run_script` acepta `return` fuera de una función (lo envuelve en una función; el valor devuelto es la respuesta) en vez de fallar con "return not in function".
- Pista para errores de fichero (`Unable to open file`): no hace falta escribir ficheros para devolver datos.

### Watcher v0.4.13 (2026-10-28)
- Pista general para cualquier método inexistente (p. ej. `img.getChannelData`), con los métodos reales de `Image`.

### Watcher v0.4.12 (2026-10-28)
- Pistas para `view.processing[i]` (es un contenedor: `.at(i)`) y para SPCC con `whiteReferenceSpectrum` puesto a un nombre.

### Watcher v0.4.11 (2026-10-28)
- Corregida la pista de `.image`: salía con cualquier error que mencionara `.image` (p. ej. `vista.image.clone`) y daba un consejo equivocado. Nueva pista para duplicar una imagen (no existe `.clone()`).

### Watcher v0.4.10 (2026-10-28)
- Pista para `vista.copyAstrometricSolution`: el método es de la ventana, y SPCC necesita que la imagen siga lineal.

### Watcher v0.4.9 (2026-10-28)
- `stretch_image` con `method: "stf"` aplica de verdad el autoestirado a la imagen (HistogramTransformation con punto negro por canal y medios comunes, fondo objetivo 0,25 o `targetBackground`). Antes sólo cambiaba la visualización y respondía "success", y el agente seguía como si la imagen estuviera estirada. Se niega si la imagen ya no es lineal.
- Pista también para `.execute()`, `.run()` y `.apply()`, que no existen en los procesos de PixInsight.

### Watcher v0.4.8 (2026-10-28)
- Corregido `deconvolve`: usaba parámetros que no existen en PixInsight 1.9.5 (`psfGaussianSigma`, `iterations` como número). Ahora usa `psfMode` paramétrico, `psfSigma` y `numberOfIterations`, valida los rangos y activa el deringing por defecto.

### Watcher v0.4.7 (2026-10-28)
- Todas las herramientas comprueban si el proceso se ejecutó: si PixInsight devuelve `false` (p. ej. SPCC sin solución astrométrica), responden con error en vez de "success".
- `color_calibrate` (SPCC/PCC) comprueba antes que la imagen tenga solución astrométrica y explica cómo conseguirla.
- `describe_process`: ante un nombre desconocido sugiere el proceso real para abreviaturas y nombres frecuentes (GHS → GeneralizedHyperbolicStretch, BXT, NXT, SXT, MAS, MGC…).

### Watcher v0.4.6 (2026-10-28)
- `run_script`: los errores típicos de PJSR escrito de memoria (`.process()`, funciones inventadas, `ventana.image`, comprobar null, sintaxis ES6) añaden una pista con la forma correcta y las vistas abiertas.

### Watcher v0.4.5 (2026-10-28)
- `save_image`: crea la carpeta de destino si no existe y comprueba que el fichero se ha escrito. Antes, con una carpeta inexistente, PixInsight fallaba y el watcher respondía "success".

### Watcher v0.4.4 (2026-10-27)
- Si una herramienta recibe un `viewId` que no existe, el error lista las vistas abiertas para que el agente use el ID correcto (antes sólo decía "Image not found").

### Watcher v0.4.3 (2026-10-27)
- `sharpen`: valida `amount` (0,1–1,0) y `sigma` (0,1–250), los rangos de UnsharpMask, con un mensaje claro en vez del error de PixInsight.

### Watcher v0.4.2 (2026-10-27)
- Corregido `denoise`: la columna de iteraciones de `MultiscaleLinearTransform.layers` era `false` en vez de un número (error "numeric value expected"), y el parámetro `strength` se ignoraba; ahora fija el amount de cada capa (0–1).
- Corregido `stretch_image` en modo manual: las filas de `HistogramTransformation.H` tenían el orden equivocado (error "numeric value out of range" y los medios se usaban como punto de luces). Ahora valida los rangos y rechaza un punto negro por encima de la mediana de algún canal.

## v0.4.1 (2026-10-26)

Primera versión publicada. Derivada de [pixinsight-mcp](https://github.com/aescaffre/pixinsight-mcp) de Alain Escaffre.

### Watcher
- Botón Pause/Abort de la consola activo (`console.abortEnabled`).
- Pausa y parada mediante ficheros `pause` y `shutdown` en el bridge, con scripts `mcp-pause.bat`, `mcp-resume.bat` y `mcp-stop.bat`.
- Corregido: la señal de parada se consumía dentro de un bucle interno y el watcher no se detenía.
- Fichero `current.json` con el comando en curso, para detectar cuelgues.
- PixelMath comprueba que la imagen ha cambiado y da un error claro si no.
- Nueva herramienta `describe_process`.
- Rutas de ImageSolver para Windows.
- Parada opcional por inactividad (`IDLE_TIMEOUT_MIN`).

### Servidor MCP
- Herramienta `watcher_status` y avisos de comandos bloqueados.
- Dependencias reducidas a `@modelcontextprotocol/sdk` y `zod`.
- `zod` actualizado a la versión 4 (corrige la vulnerabilidad GHSA-mrhx-c7xc-m3w5).

### Guía de procesado
- Primera versión pública, dividida en 19 temas, con plantilla de perfil de usuario.
