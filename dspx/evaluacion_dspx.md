# Evaluación de DSPX (Beta 58) frente a la guía astro-procesado

30-dic-2026. DSPX 1.0.0 Beta 58, licencia de prueba, conectado por MCP («dspx-beta», `DSPX.exe --mcp`).
Fuentes: `get_guide` (todos los temas), `describe_process` de los procesos clave, la documentación de scripts de DSPX
(`app\doc\ai\AI-CHEAT-SHEET.md`, `AI-SCRIPT-GUIDE.md`), `DSPX.exe --help` y pruebas **solo de lectura** sobre el master
`M31 Master HDR 60s 120s.xisf`. No se ha aplicado ningún proceso ni se ha guardado nada.

## 1. Resumen

- **La filosofía es casi la nuestra.** La guía de DSPX para asistentes pide SPCC obligatoria tras la astrometría y sin
  sustitutos, medir antes y después de cada paso, que «no hacer nada» sea una respuesta válida, ofrecer 3–4 candidatos
  con números en los pasos de gusto, no inventar estructura y no rehacer la cadena por una queja. Encaja con nuestras
  reglas sin pelearse.
- **Cubre todos los pasos de la guía** con procesos propios, y además trae RC Astro (BXT/SXT/NXT), GraXpert, StarNet2 y
  SyQon como externos. Solo faltan cosas pequeñas, que se ven en la tabla.
- **Lo nuevo de verdad:** controles de calidad integrados en cada paso (el `report` de `run_process`), test de
  significancia, informe de profundidad en mag/arcsec², rutas aprobadas de una vez (`propose_plan`), edición del
  historial a posteriori (`edit_history`) y **scripts de Python con numpy** que llaman a los procesos de DSPX (y ejecutan
  parte de los scripts de Siril).
- **Lo que choca con nuestro método:**
  1. La previa (`get_preview`) está **desactivada** por una preferencia («Pictures to assistants» en Assistants (MCP)).
     Y cuando se activa, cada previa cuenta como exportación para la licencia.
  2. Cada cambio pide una tarjeta en DSPX, salvo dentro de una ruta aprobada.
  3. **No hay una función de candidatos**: el MCP propone un ajuste cada vez. Los candidatos hay que montarlos con
     salidas a imagen nueva o con un script.
  4. Sus filtros no incluyen el **Antlia Triband RGB Ultra II** ni los **Astrodon**.
- **Propuesta:** un anexo **M-dspx** en la guía más un **script de Python de DSPX** que genere los candidatos, mida con
  nuestras métricas y monte la plancha, todo en una sola pasada. Lo detallo en la sección 6.

## 2. Pruebas hechas (solo lectura, M31 HDR)

| Herramienta | Resultado | Comentario |
|---|---|---|
| `get_image_info` | 6173×4079, RGB float64, ya con astrometría, historial vacío | La cabecera se lee bien (ASI2600MC, Sqa106, Triband) |
| `get_image_statistics` | medianas R 0,000185 · G 0,00242 · B 0,00577; ruido ~2e-5 | Por muestreo, no exacto |
| `check_image` (galaxia) | 4 pasan, 0 avisos, 0 fallos, 17 no aplican (lineal o sin imagen con la que comparar) | FWHM 2,60 px; 8963 estrellas; cielo R a solo 5,8 σ de 0 |
| `get_scopes` | dominante azul («azure», ligera); tinte de estrellas −12 % (verde); T mediana 6917 K | Sirve como métrica de color antes y después de la SPCC |
| `get_depth_report` | **24,05 mag/arcsec²** (3σ, cajas de 10″, R+G+B); puntual G 18,6 a SNR 5; punto cero con 8707 estrellas | En 10 s. Avisa de que la curva del filtro no cuadra (no conoce el Triband) |
| `test_significance` | 22 % de la imagen significativa; detalle más débil ~1,3e-5 a 4–8 px | Útil para la regla 7 (no inventar) y para validar nubes débiles |
| `get_preview` | **consent_declined**: las imágenes a los asistentes están apagadas en Preferencias | Hay que activarlo para trabajar como en SAS/Siril |

**No probado** (necesita tarjetas o licencia): tiempos de GHS, Deep Star Removal y Deep Sharpen en GPU; generar
candidatos en imágenes nuevas; rutas. DSPX usa ONNX Runtime con **DirectML**, así que la 7900 XTX debería servir para su
IA, pero no lo he medido.

## 3. Tabla paso a paso: guía → DSPX

Leyenda: ✅ se cumple tal cual · 🟡 se puede, con trabajo nuestro · ❌ no se puede o falta.

### Lineal

| Paso | Proceso DSPX | Parámetros clave | Nuestra regla | Estado |
|---|---|---|---|---|
| L1 Análisis | `get_image_info`, `get_image_statistics`, `check_image`, `get_scopes`, `get_depth_report`, `test_significance` | región por rectángulo | estadísticas por canal, bordes, saturados | ✅ y más (profundidad, significancia). La ficha del objeto (SIMBAD, Wikipedia) sigue siendo nuestra |
| L2 Inventario | `plan_session` (lee cabeceras, agrupa, elige masters, biblioteca de darks) | ajustes de la ventana de preprocesado | `no_cumple` | ✅ |
| L3 Selección de subs | `get_frame_metrics` (FWHM, excentricidad, estrellas, SNR, residuo, altitud, trazas) + `review_frames` | expresión de aprobación | nuestro selector por nota, también entre noches | 🟡 las métricas están; nuestra nota (poli3) habría que calcularla aparte y pasar la lista con `review_frames` |
| L4 Preprocesado | `run_session` / `DSPX --run-session` (Calibration, CosmeticCorrection, Debayer, Registration, LocalNormalization, Integration, Drizzle) | los de WBPP/ImageIntegration | comparativa de apiladores | ✅ **candidato a 5.º apilador** en la comparativa (WBPP 9,1 · SAS 8,7 · propio · Siril) |
| L5 Alineado y recorte | `Registration`, `Autocrop`, `DynamicAstroCrop`, `Crop` | — | bordes sin datos | ✅ |
| L6 HDR | `HDRComposition` (archivos) | umbral 0,8, crecimiento, suavidad, escalas grandes | **HDR siempre**, la propia frente a la de SAS, nunca descartar un master | 🟡 es la de PixInsight (sustitución con máscara). La nuestra (`hdr.js`/`hdr_nucleo.py`) habría que portarla a script |
| L7 Desmezcla dual band | `EmissionLineUnmixing` | sensor ASI2600MC (IMX571) en su biblioteca; filtro de la biblioteca o matriz tecleada; Hβ/Hα; imagen de residuo | QE frente a matriz medida | ✅ trae lo mismo que nosotros (curvas o matriz) **más** la imagen de residuo |
| L8 Astrometría | `AstroResolver` (Gaia, con distorsión) + `SolutionCheck` | — | resuelta, escala, centro | ✅ local, sin Internet |
| L9 Gradiente | `BackgroundExtraction` (spline o polinomio, rejilla automática o muestras), `GraXpertBackgroundExtraction`, `PhotometricGlowSubtraction` | `replaceTarget=false` → imagen nueva; `discardModel=false` → guarda el modelo | **candidatos** con `copia_objeto`, `objeto_quitado_pct`, `gradiente_restante` y bordes a varias escalas | 🟡 los candidatos salen en imágenes nuevas, pero las métricas son las nuestras: script. `residual_structure` hace de «objeto quitado» |
| L10 Combinación | `RGBCombination`, `ChannelCombination`, `LRGBCombination`, `LinearFit`, `PSFMatch`, `PixelMath` | — | — | ✅ PixelMath siempre se pregunta |
| L11 BXT corrección | `AISharpen` con Correct only, `BlurXTerminator` (externo) | — | FWHM por canal | ✅ |
| L12 Color | `SpectrophotometricColorCalibration` (+ neutralizar cielo con ROI), `ColorCalibration`, `BackgroundNeutralization` | curvas de filtro, sensor y referencia blanca (galaxia espiral, G2V…) | SPCC obligatoria con sensor y filtro de la cabecera | 🟡 **el Triband y los Astrodon no están en la biblioteca**. Sí está el sensor (curvas IMX571 R/G/B). Hay que meter curvas propias |
| L13 Deconvolución | `AISharpen`, `RLDeconvolution`, `BlurXTerminator`, `GraXpertDeconvolution` | — | **candidatos** de intensidad; ringing, gusanos | 🟡 candidatos con script; `star_dark_rings` y `star_fwhm` ya los mide él |
| L14 Ruido suave | `NoiseReduction`, `MultiscaleTGVDenoise`, `NoiseXTerminator`, `GraXpertDenoise` | — | **candidatos**; `ruido_rel` ~15–20 % | 🟡 candidatos con script |
| L15 Estrellas | `DeepStarRemoval` (lineal, imagen nueva, screen o aditiva, curar huecos, recuperar color), `StarNetStarRemoval`, `StarXTerminator` | `linear`, `outputMode`, `starImageMode` | reconstrucción, nudos HII de galaxias | ✅ y aporta: arreglo de huecos oscuros y recuperación de color. `residual_stars` y `residual_structure` lo controlan |
| L16 Continuo | `ContinuumSubtraction` (escala ajustada por estrellas) | — | k de la sustracción, negativos | ✅ (falta comprobar si da k) |
| L17 Checkpoint | `save_image` | — | — | ✅ pide tarjeta y cuenta para la licencia |

### No lineal

| Paso | Proceso DSPX | Nuestra regla | Estado |
|---|---|---|---|
| N1 Estirado | `HyperbolicStretch` (GHS), `ArcsinhStretch`, `MaskedStretch` (ROI + `targetBackground`), `StretchFusion` (`skyTarget`, `shadowSigmas`), `AdaptiveStretch`, `Histogram` | **estirado al fallo** con cielo 0,10 (nebulosa) / 0,07 (galaxia), candidatos | ✅ **sus objetivos de cielo coinciden con los nuestros** (galaxia 0,07, emisión 0,10) y `sky_level` lo juzga. «Al fallo» como búsqueda hay que hacerlo con script |
| N2 LRGB / paleta | `LRGBCombination`, `BrightnessAwarePalette`, `LineColorizer`, `DecorrelationStretch` | Triband como RGB; recetas de Bernhard; Foraxx | 🟡 Foraxx dinámica y oiiiColor serían script (PixelMath ≤ 4000 caracteres) |
| N3 SCNR | `SCNR` | solo con exceso medido | ✅ |
| N4 Máscaras | `RangeMask`, `ToneMask` (lado oscuro de bordes), `ColorMask`, `SignificanceMap`, `DeepStarMask`; `set_mask` | — | ✅ y aporta: la máscara de significancia y la del lado oscuro |
| N5 Realce | `HDRCompression`, `LocalContrast`, `LocalEqualization` (CLAHE), `Wavelets`, `FaintSignalLift`, `DarkStructures`, `Curves`, `Saturation`, `ReferenceMatch` | núcleo, contraste, orton, fondo; `manchas_color` | 🟡 nuestros orton, polvo y nudos HII serían script; `ReferenceMatch` es nuevo (igualar a una imagen de referencia: útil para el objetivo «textura de PixInsight») |
| N6 Ruido final | `NoiseReduction`, `MultiscaleTGVDenoise`, NXT | — | ✅ |
| N7 Nitidez | `MultiscaleSharpen`, `TextureSharpen`, `FlowSharpen`, `Clarity`, `FilamentSharpen`, `UnsharpMask` | candidatos, sin halos | ✅ más variedad que la nuestra; candidatos con script |
| N8 Estrellas | `DeepMorphology`, `CatalogStarColor`, estirar la capa | **estrellas visibles 80–90 %**, halos StarX | 🟡 la regla 80–90 % es métrica nuestra (script). `CatalogStarColor` (color de Gaia) es nuevo |
| N9 Recombinación | `StarRecombination` (screen, suma, aclarar; escala; capas) | — | ✅ |
| N10 Recorte y exportación | `Crop`, `ICCProfileTransformation`, `save_image` (XISF, FITS, TIFF, PNG, JPEG) | negros recortados por canal en el dosier | ✅ `channel_clip` y `gamut_clip` lo dan directamente |
| N11 Dosier | — | formato de dosier | ❌ fuera de DSPX; sigue con nuestras plantillas, alimentado con sus `report` |

### Otras reglas nuestras

| Regla | En DSPX |
|---|---|
| Comparar candidatos con las **previas de todos** | ❌ ahora mismo (previa apagada). Con la previa activada, 1 previa por imagen y llamada (≤ 1024 px). La plancha tendría que montarla un script (receta 9 de su guía: «contact sheet of variants») |
| Bordes a varias escalas, `manchas_color` | 🟡 métricas nuestras → script numpy |
| Hα tras calibrar el color | ✅ el orden de su guía es el mismo (inyección después de la SPCC) |
| HDR con varias exposiciones | 🟡 `HDRComposition` (sustitución, la de PI); la nuestra por script |
| Negros recortados por canal en el dosier | ✅ `clipped_to_0` en cada `report` |
| Sin mezclas, rehacer el paso | ✅ `edit_history` cambia un paso antiguo y recalcula: mejor que lo que tenemos |
| Comprobar el estado lineal | ✅ `check_image` decide lineal o estirada por el historial o por los píxeles |

## 4. Lo que aporta DSPX que no tenemos en Siril/SAS

1. **Informe de control en cada paso**: `run_process` devuelve el check frente a la imagen anterior, el veredicto del
   propósito, «no hacer nada» y el recorte por canal. Nos ahorra medir a mano.
2. **`test_significance`**: si una estructura es real en los datos, por escala y por región, también sobre una imagen
   estirada (la mide en su estado lineal). Sirve para la regla de no inventar y para el polvo y la IFN.
3. **`get_depth_report`**: profundidad en mag/arcsec² y estrella límite, por canal. Es un dato objetivo nuevo para el
   dosier y las comparativas de apiladores (M31 HDR: 24,05 mag/arcsec²).
4. **`get_scopes`**: dominante del cielo en sigmas y tinte de las estrellas frente a cuerpo negro: métrica de color
   antes y después de la SPCC.
5. **Rutas (`propose_plan`)**: se aprueba una cadena una vez; se para sola si falla un check. Con `slow_ai_ok` puede
   incluir IA lenta.
6. **`edit_history`**: cambiar un paso de hace cinco pasos y recalcular el resto (con dry_run).
7. **Scripts de Python con numpy** (`import dspx`, `dspx.run(...)`), también sin ventana (`DSPX --run-script`), y
   compatibilidad parcial con sirilpy 1.0.25: lectura y escritura de píxeles, estadísticas, estrellas, `load` y `save`,
   recorte, `pm`, `rgbcomp`, `platesolve`. **No** admite secuencias ni comandos de proceso de Siril (`ght`, `spcc`,
   `starnet`, `rl`…, que pasan a `dspx.run`).
8. Procesos sin equivalente nuestro: `StretchFusion`, `ReferenceMatch`, `PhotometricGlowSubtraction`,
   `CatalogStarColor`, `SignificanceMap`, `PSFMatch`, `InstrumentFusion`, `CometStudio`, `DustDistance`,
   `LightCurve` y `FieldPhotometry`, entre otros.
9. Preprocesado completo con biblioteca de darks y métricas por toma, sin ventana (`--run-session`).

## 5. Lo que falta o no se puede (o aún no)

1. **Previas desactivadas** por defecto; y cada previa y cada guardado cuentan como exportación de la licencia (prueba).
2. **No hay una herramienta de candidatos**: un ajuste por propuesta. Una ruta permite como mucho 3 ejecuciones por
   paso, así que no sirve para 5–6 candidatos.
3. **Tarjeta por cambio** fuera de rutas (anotado para Rogelio). Las carpetas de confianza solo evitan la tarjeta de los
   archivos, no la de los procesos.
4. **Filtros**: faltan el Triband RGB Ultra II (el del M31) y los Astrodon LRGB y 3 nm de la ATR2600M. Hay que meter
   curvas propias. El informe de profundidad ya avisa de que la curva no cuadra.
5. **Nuestras métricas** (`copia_objeto`, `gradiente_restante`, bordes multiescala, `manchas_color`, `ruido_rel`,
   estrellas visibles 80–90 %, moteado) no existen en DSPX: hay que portarlas a script.
6. **Nuestros algoritmos propios** (HDR propia, orton, polvo, nudos HII, halos StarX, Foraxx dinámica, oiiiColor,
   apilado v3 y selector por nota) solo entrarían como scripts.
7. Sin Internet en los scripts (sandbox) → la ficha del objeto (SIMBAD/Wikipedia) se queda en nuestro MCP.
8. Licencia: sin licencia o con la prueba caducada, los scripts no pueden escribir ni ejecutar procesos.

9. **No tiene chat propio ni IA local.** Lo he comprobado en el manual (13.7 Assistants (MCP)) y en el binario: no hay
   rastro de Ollama, OpenAI ni Anthropic. El «panel Asistente de IA» solo muestra y aprueba lo que propone un agente
   externo conectado por MCP (Claude Desktop, Claude Code…). Lo que sí ofrece a ese agente: recursos `dspx://` con
   avisos de cambios (abrir o cerrar una imagen, nuevo paso en el historial, fin de un trabajo) y 5 prompts («Suggest
   the next step», «Process with the guide», «Revise a step»…). Las previas se gobiernan en Preferencias con «Ask each
   time / Never», y ahora está en **Never**.

### El hueco que nuestro proyecto sí cubre: un chat con IA local para DSPX

Nuestros chats de Siril y SAS (`chat.py`, `por_paso.py`, `panel_local.py`; Strata, Qwen o Pyroclast local en
8080/8083/8084, o Claude por API) son justo lo que DSPX no tiene. Qué haría falta para un «chat DSPX»:

- **Transporte**: lanzar `DSPX.exe --mcp` como subproceso y hablarle JSON-RPC (MCP) por stdio desde Python. DSPX lo
  reenvía a la instancia abierta. Es el camino limpio: todo lo que hace Claude, con las mismas tarjetas de aprobación.
  La alternativa, la librería `dspx` de scripts, solo vive dentro de un script que lanza DSPX: no sirve como canal de
  chat, pero sí para la capa de candidatos (B).
- **Herramientas para el modelo**: traducir las 37 herramientas MCP a funciones OpenAI-compatibles (llama-server,
  Ollama, LM Studio) y añadir las nuestras (`paso()` de la guía, candidatos con el script B, SIMBAD/Wikipedia). Para
  Qwen local conviene la carga por paso, como en `por_paso.py`, y no las 37 de golpe.
- **Esperas**: cada cambio devuelve `pending` + `job_id` → el bucle del chat debe llamar a `wait_job` hasta que Rafael
  apruebe. Mejor con una ruta (`propose_plan`) para no tener una tarjeta por paso.
- **Previas**: hace falta poner «Pictures of images» en *Ask each time* (o permitir a la conexión) para que el modelo
  con visión vea las planchas.
- **Identidad**: DSPX guarda los permisos por nombre de app y programa que la lanza; nuestro chat aparecería como otra
  app («AstroPilot chat») con su tarjeta de conexión la primera vez.
- **Esfuerzo**: reutilizando `chat.py` y `panel_local.py` con un cliente MCP en lugar del puente de Siril o SAS,
  ~2–3 días hasta una primera pasada real con Qwen, más la capa B si se quieren candidatos.

### Información del objeto al comprobar la imagen

DSPX no consulta qué objeto hay en el campo ni qué cabe esperar de él: `check_image` juzga la imagen sin saber si
debería haber Hα débil, polvo o IFN, ni de qué tamaño es el objeto (mejora n.º 3 para Rogelio). Lo único que hace con
el cielo es la astrometría (Gaia), el Finding Chart (Messier, NGC, IC) y `SurveyOverlay` (hips2fits).

**Se puede combinar con lo nuestro: nuestro MCP consulta y DSPX procesa.**
- `simbad`, `wikipedia`, `leerWeb`, `documentarObjeto` e `imagenCatalogo` ya están en el MCP de SAS y Siril
  (`siril/herramientas/web.py`: SIMBAD vía Sesame y TAP, VizieR TAP, Wikipedia). Son llamadas de red en Python que
  apenas dependen del programa: se reutilizan tal cual en el chat DSPX (E) o desde Claude con los dos MCP conectados a
  la vez.
- Flujo: `get_image_info` de DSPX (OBJECT, astrometría resuelta) → `documentarObjeto` / `simbad` nuestro (tipo,
  tamaño, señal esperada según el tipo, que es el criterio del paso L1) → elegir `object_type` para `check_image` y
  `sky_level` → tras el gradiente o la separación de estrellas, `test_significance` con `region` sobre la zona que el
  catálogo dice que tiene señal, para ver si sigue ahí.
- Para buscar por coordenadas falta sacar el centro del campo de DSPX. El MCP no da RA/DEC en `get_image_info`, pero un
  script sí (`img.wcs`), y también se puede leer la cabecera del XISF. Los catálogos Sh2/LBN/LDN/vdB entran por VizieR
  TAP, que ya usamos.
- Dentro de un script de DSPX no se puede: el sandbox corta la red, así que la consulta tiene que vivir en nuestro MCP
  o en el chat.

## 6. Propuesta de adaptación

**A. Anexo M-dspx en la guía** (la L ya es SyQon). ~0,5 día.
Tabla de los pasos L1–L17 y N1–N11 → ids de proceso DSPX y ajustes de partida (la tabla de arriba, ya con parámetros),
las reglas que DSPX hace por nosotros (checks, `report`, `sky_level`) y las que no. Uso del MCP de DSPX tal cual para
leer y para los pasos sin gusto (astrometría, SPCC, desmezcla, recombinación, exportación), agrupados en una
**ruta** para que Rafael apruebe una vez.

**B. Capa fina de candidatos como script de DSPX** (`dspx/scripts/candidatos.py`). ~2–3 días.
Un script con parámetros (paso, lista de ajustes) que, en una sola ejecución (un único deshacer):
1. lanza el proceso de DSPX con cada ajuste sobre copias (`dspx.run` con salida a imagen nueva, o una lectura y
   escritura por candidato);
2. mide cada candidato con **nuestras métricas portadas a numpy** (las de `analisis`, `gradcompare`, `ruido`,
   `estrellas`);
3. monta la **plancha de previas** como imagen nueva y escribe un JSON o CSV de métricas en la carpeta de trabajo;
4. no deja aplicado nada: el elegido lo aplica luego el MCP con `run_process` (una tarjeta), o una ruta.
Probarlo sin ventana con `DSPX --run-script ... --file <master>`.

**C. (Opcional) Puente MCP propio «dspxastropilot»**, como `setiastropilot`, que exponga `paso()` y `ejecutar()` de la
guía y por debajo hable con el MCP de DSPX (`DSPX.exe --mcp` por stdio) y lance el script B. Unos 2 días más. Solo
merece la pena si queremos el mismo flujo «paso a paso» de SAS y Siril para Qwen o los chats locales.

**D. Primera prueba real**: M31 HDR en DSPX hasta el checkpoint lineal (gradiente → SPCC con curvas propias → BXT/Deep
Sharpen → NXT → separar estrellas) y comparar con M31 SAS v1 y con la HDR de PI. Necesita: activar las previas, las
curvas del Triband, y que Rafael apruebe la ruta (≈ 8–10 tarjetas sin ruta; 1–2 con ruta).

**E. Chat DSPX con IA local** (ver «El hueco que nuestro proyecto sí cubre», en la sección 5). Sustituye a C y la
mejora: ~2–3 días sobre `chat.py`, `panel_local.py` y `por_paso.py`.

Esfuerzo total estimado: A + B + D ≈ 4 días; con E (chat local), ≈ 6–7.

## 7. Pasada real de M31 hasta el lineal (30-dic-2026)

Hecha. El detalle está en `guia/anexos/M-dspx.md`, sección «Experiencia». En resumen:

- **Script de DSPX con nuestros extractores: funciona.**
  - El modo seguro deja leer su carpeta y Python, lanzar GraXpert y escribir en la carpeta de trabajo.
  - Midió 9 candidatos con `medidas.py` y `halo.py` en 63 s.
  - Gana nuestro «fuera del halo + crominancia»: 0 % de objeto quitado, gradiente restante 0,078, sin manchas.
  - Lo más cercano de DSPX: el spline (3,6 % de objeto quitado) y GraXpert (3,4 %).
- **SPCC**: buena aun sin el filtro Triband (σ 0,014 con 2833 estrellas).
- **Deep Sharpen**: rápido (29 s en GPU) y sin anillos. Se eligió 0,7.
- **Deep Star Removal**: no protege los núcleos de galaxia. En M31 se comió el núcleo y también M32: con la opción de
  curar deja un disco plano y sin ella un hueco. Se arregla con un script (`estrellas_nucleo.py`) que actúa como una
  máscara de núcleos, y la v1c ya lo usa. Es la mejora 16.
- **Ruido**, con el criterio de Rafael (el que más ruido quita con menos del 10 % de detalle perdido): gana
  **NoiseX 0,5** (ruido al 50 %, 9,2 % de detalle). 0,7 pierde el 14,8 % y 0,5×2 el 10,2 %. La Noise Reduction de DSPX
  pierde el 17,7 %, así que la elección de la v1b estaba mal. NoiseX no se puede lanzar desde un script de DSPX
  (mejora 18): se lanzó el mismo rc-astro desde Python y el resultado se guardó con un script de DSPX que conserva la
  cabecera.
- **Comparación con M31_HDR_v2 de PI**: la relación brazo/ruido sale 13,3 / 12,3 / 10, frente a 20,4 / 19 / 15,7 en
  v2. v2 limpió más (NXT 0,7×2), algo que con este criterio no cumple. El núcleo sale igual (0,0061).
- **Gradientes de bordes**: nuestras cadenas «+ bordes» y «+ cielo con máscara» funcionan dentro de DSPX y dividen
  entre 2 y 2,6 la irregularidad del cielo, a cambio de un 0,3–0,9 % de galaxia. Las M31_SAS_v1–v3 se borraron el 29-dic, así que no entran.
- **Coste en tarjetas**: unas 25 aprobaciones (3 rutas, deshacer, abrir, guardar). Las mejoras 13, 15 y R1 lo reducirían.
