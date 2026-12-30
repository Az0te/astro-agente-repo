# Anexo M: cómo se hace cada paso en DSPX (Deep Sky Colors)

[← Índice](../SKILL.md)

Bajo demanda: sólo hace falta con DSPX abierto y su servidor MCP conectado (`DSPX.exe --mcp`, en
`claude_desktop_config.json` como `dspx-beta`, que es lo que registra el instalador). Las fichas dicen **qué** hacer y
con **qué criterios**; aquí sólo está **con qué proceso de DSPX** y qué hace falta poner de nuestra parte. Evaluación
completa: `dspx/evaluacion_dspx.md`.

<a id="arranque"></a>
## Arranque en DSPX (leer con SKILL.md)

**Entorno.** DSPX con *Edit > Preferences > Assistants (MCP)* permitiendo la app. En «Pictures of images», *Ask each
time* (con *Never*, `get_preview` da `consent_declined` y no hay previas). DSPX trae su propia guía para asistentes
(`get_guide`: core, linear, nonlinear, objects, traps, checks, files, routes); es compatible con esta y casi igual en
reglas. Donde choquen, manda esta guía, salvo los ids de proceso y ajustes, que salen siempre de `list_processes` y
`describe_process`, nunca inventados.

**Aprobaciones.** Cada cambio (`run_process`, `undo`, `open_image`, `save_image`, máscaras) espera la tarjeta de
Rafael en DSPX: después de proponer, `wait_job` hasta que acabe, sin volver a proponer. Para no pedir una tarjeta por
paso, agrupar los pasos de una imagen en una **ruta** (`propose_plan`, con `slow_ai_ok` en GraXpert, StarNet2, RC Astro
y Deep Star Removal). Una ruta es para **una** imagen, con 3 ejecuciones por paso como mucho; un proceso que crea una
imagen nueva deja la ruta en la imagen original. Archivos y PixelMath siempre preguntan.

**Medidas.** Cada `run_process` trae `report`: los checks de DSPX frente a la imagen anterior, la mediana y el ruido
por canal y `clipped_to_0` / `clipped_to_1` (los negros recortados por canal que pide el dosier). Además:
`check_image` (todos los checks; `compare_step`/`compare_image`), `get_image_statistics` (por región: esquinas,
bordes), `get_scopes` (dominante del cielo en σ, tinte de las estrellas), `test_significance` (¿es real en los datos?)
y `get_depth_report` (mag/arcsec²). Las métricas propias de la guía (`copia_objeto`, `objeto_quitado_pct`,
`gradiente_restante`, bordes, manchas de color, `ruido_rel`, estrellas visibles) **no las da DSPX**: se miden con el
script de candidatos (abajo).

**Candidatos.** DSPX no tiene una herramienta de candidatos. Dos caminos:
1. En la GUI, por la ruta: el mismo proceso con distintos ajustes y salida a **imagen nueva** cuando el proceso la tiene
   (Background Extraction `replaceTarget: false`, Deep Star Removal `outputMode: OutputMode_NewWindow`); los que sólo
   cambian la imagen (GraXpert) se miden y se deshacen (`undo`).
2. Con un **script de Python de DSPX** (`dspx/scripts/*.py`, `import dspx` + numpy) que prueba cada ajuste con
   `dspx.checkpoint` → `dspx.run` → `img.pixels()` → `dspx.undo()`, mide con `medidas.py`/`halo.py` (copiados junto al
   script: el modo seguro no deja leer otras carpetas) y escribe las métricas en el Log. Sin ventana:
   `DSPX.exe --run-script <script> --python <python con numpy> --file <master> --work <carpeta>`.
   Los candidatos propios (numpy) salen como XISF en la carpeta de trabajo y se abren con `open_image`.

**Previas.** `get_preview` (≤ 1024 px; `stretch: auto|screen|none`). Cada previa cuenta como exportación para la
licencia. En lineal con los canales muy descompensados (Triband antes de la SPCC) la previa `auto` sale azul y plana:
para comparar gradientes valen las métricas; las previas, a partir del color calibrado.

**Internet.** DSPX no consulta objetos. La ficha del objeto (L1) sale de nuestros MCP de SAS o Siril (`simbad`,
`wikipedia`, `documentarObjeto`, `imagenCatalogo`, `leerWeb`) con el OBJECT de `get_image_info`; DSPX procesa.

**Herramientas por paso**

| Paso | DSPX |
|---|---|
| L1 Análisis | `get_image_info`, `get_image_statistics` (bordes y esquinas por región), `check_image`, `get_scopes`, `get_depth_report`, `test_significance`; ficha del objeto con nuestro MCP |
| L2–L4 Inventario, selección y apilado | `plan_session` → `get_frame_metrics` → `review_frames` (las que quita nuestro selector por nota, pasadas a mano) → `run_session`; sin ventana, `DSPX --run-session` |
| L5 Alineado y recorte | `Registration`, `Autocrop` (archivos); en la imagen, `Crop` / `DynamicAstroCrop` |
| L6 HDR | `HDRComposition` (archivos; sustitución con máscara, como PixInsight). La HDR propia, por script. HDR siempre, igual que en SAS |
| L7 Dual band | `EmissionLineUnmixing` (sensor `ZWO ASI2600MC (IMX571)`; filtro de la biblioteca o matriz tecleada; `residual: true` para ver dónde no cuadra) |
| L8 Astrometría | `AstroResolver` (Gaia local, con distorsión); `SolutionCheck` |
| L9 Gradiente | Candidatos: `BackgroundExtraction` (polinomio 1 y 2, spline) con `replaceTarget: false` y `normalize: true`; `GraXpertBackgroundExtraction` (IA, sobre la imagen; se deshace si no gana); los propios «fuera del halo» y «+ crominancia» y la cadena polinomio 2 + GraXpert suave, con el script `gradiente_candidatos.py`. `PhotometricGlowSubtraction` para el resplandor de estrellas brillantes, después |
| L10 Combinación | `RGBCombination`, `ChannelCombination`, `LRGBCombination`, `LinearFit`, `PSFMatch`, `ContinuumSubtraction`; `PixelMath` (≤ 4000 caracteres, siempre pregunta) |
| L11 Deconvolución de corrección | `AISharpen` (Deep Sharpen) con *Correct only*, o `BlurXTerminator` correct only, antes del color |
| L12 Color | `SpectrophotometricColorCalibration` obligatoria tras `AstroResolver`; curvas: sensor `ZWO ASI2600MC (IMX571) R/G/B` (OSC: sin QE aparte); **el Triband RGB Ultra II no está en la biblioteca**: hasta meter su curva, sólo el sensor y decirlo. Blanco: espiral media para galaxias. `neutralizeBackground` con ROI de cielo |
| L13 Deconvolución completa | Candidatos de `AISharpen`, `RLDeconvolution`, `BlurXTerminator`; vigilar `star_dark_rings`, `star_fwhm` |
| L14 Ruido suave | `NoiseXTerminator`, `NoiseReduction`, `MultiscaleTGVDenoise`, `GraXpertDenoise`; `ruido_rel` con el script |
| L15 Estrellas | `DeepStarRemoval` (`linear: true`, imagen nueva, `starImageMode` screen), `StarXTerminator`, `StarNetStarRemoval`; `residual_structure` frente a la anterior; en galaxias, mirar la diferencia (nudos HII) |
| L16 Continuo | `ContinuumSubtraction` |
| L17 Checkpoint | `save_image` en una carpeta nueva (nunca sobre los masters) |
| NL1 Estirado | `HyperbolicStretch` (GHS), `ArcsinhStretch`, `MaskedStretch` (`useROI` + `targetBackground`), `StretchFusion` (`skyTarget` 0,07 galaxia / 0,10 nebulosa); `sky_level` con `object_type`. «Al fallo», por script |
| NL2 Paletas / LRGB | `LRGBCombination`, `BrightnessAwarePalette`, `LineColorizer`, `DecorrelationStretch`; Foraxx y oiiiColor, por script |
| NL3 Verde | `SCNR` sólo con exceso medido (`get_scopes`) |
| NL4 Máscaras | `RangeMask`, `ToneMask` (lado oscuro de bordes), `ColorMask`, `SignificanceMap`, `DeepStarMask`; `set_mask` / `clear_mask` |
| NL5 Realces | `HDRCompression` (núcleo antes que contraste), `LocalContrast`, `LocalEqualization` (CLAHE), `FaintSignalLift`, `DarkStructures`, `Curves`, `Saturation`, `ReferenceMatch` (igualar a una referencia) |
| NL6 Ruido | `NoiseXTerminator`, `NoiseReduction`, `MultiscaleTGVDenoise` |
| NL7 Nitidez | `MultiscaleSharpen`, `TextureSharpen`, `FlowSharpen`, `Clarity`, `FilamentSharpen`, `UnsharpMask`; `ringing` |
| NL8 Estrellas | Estirar la capa (GHS/Arcsinh), `DeepMorphology`, `CatalogStarColor`; estrellas visibles 80–90 % por script |
| NL9 Recombinación | `StarRecombination` (screen) |
| NL10 Exportación | `ICCProfileTransformation` → `save_image`; `gamut_clip`, `channel_clip` |
| NL11 Dosier | Fuera de DSPX (plantillas de la guía), con sus `report` como datos |

**Límites conocidos (Beta 58).** Sin herramienta de candidatos ni copia de imagen en el MCP; tarjeta por cambio fuera
de las rutas; previas y guardados cuentan para la licencia; los scripts no tienen red y sólo leen su carpeta; sin
filtros Triband ni Astrodon en la biblioteca; sin chat propio ni IA local (mejoras anotadas en
`dspx/mejoras_para_rogelio.md`).

## Experiencia: M31 HDR 60/120 s hasta el lineal (30-dic-2026)

Cadena (unos 20 min con las tarjetas; los procesos tardan segundos):

| Paso | Qué se usó | Resultado |
|---|---|---|
| Gradiente | 9 candidatos medidos en un script de DSPX (63 s, sin red) | gana **propio fuera del halo + crominancia**: objeto quitado −0,3 %, gradiente restante 0,078, 0 manchas de color |
| Corrección de estrellas | Deep Sharpen, Correct only | redondez de 0,92–0,95 a 0,96–0,98, 12 s en GPU |
| Color | SPCC con las curvas del IMX571 (sin Triband), blanco galaxia espiral, cielo neutro con ROI | 2833 estrellas, σ 0,014; cielo neutro; tinte de las estrellas −8,8 % |
| Deconvolución | Deep Sharpen 0,5 / 0,7 / 0,9, cada uno en una imagen nueva | elegido **0,7**: FWHM de 2,60 a 1,65 px, sin anillos, el que más estrellas detecta (13 593) |
| Estrellas | Deep Star Removal lineal **con máscara de núcleos** (`dspx/scripts/estrellas_nucleo.py`) | sin máscara, el DSR se come los núcleos de M31 (mediana 0,0061 → 0,0010) y de M32 (0,00046 → 0,00027): con «Heal large star areas» un disco plano, sin ella un hueco. Con la máscara el núcleo queda entero en la starless (mediana 0,00612, pico 0,0705 = el lineal), las estrellas de delante del núcleo salen igual y en 40 estrellas grandes no hay ningún hueco |
| Ruido | NoiseX 0,3 / 0,5 / 0,7 / 0,5×2 / 0,7×2 (rc-astro, `dspx/scripts/ruido_rc.py`), con el criterio de Rafael | ruido al 75 / 50 / 31 / 25 / 6 %; detalle perdido 4,7 / **9,2** / 14,8 / 10,2 / 15,7 %; residual 1,5 en todos. Gana **NoiseX 0,5**: es el que más ruido quita con menos del 10 % de detalle perdido. 0,7×2 deja el fondo muerto. La Noise Reduction de DSPX (0,6, croma 0,5) pierde el 17,7 % y no cumple |

Gradiente, todos los candidatos con nuestras medidas (`medir_gradiente` + `halo.diagnosticar` con el cielo nivelado):

| Candidato | Objeto quitado | Gradiente restante | Irregularidad | Peor borde | Manchas |
|---|---|---|---|---|---|
| DSPX polinomio 1 | 0 % | 0,170 | 0,159 | 12,8σ | 4 artefactos |
| DSPX polinomio 2 | 0 % | 0,086 | 0,143 | 9,0σ | 1 |
| DSPX spline 0,5 | 3,6 % | 0,041 | 0,098 | 8,2σ | 0 |
| GraXpert IA 0,5 | 3,4 % | 0,116 | 0,092 | 7,9σ | 0 |
| Polinomio 2 + GraXpert 0,9 | 2,6 % | 0,109 | 0,079 | 8,2σ | 0 |
| GraXpert sin muestras grado 1 | 7,5 % | 0,068 | 0,043 | 5,4σ | 2 |
| Propio fuera del halo | 0 % | 0,087 | 0,139 | 10,1σ | 0 |
| **Propio fuera del halo + crominancia** | **−0,3 %** | **0,078** | 0,111 | 10,8σ | **0** |
| Halo + croma + cielo con máscara | 0,7 % | 0,084 | 0,051 | 10,5σ | 0 |
| Halo + croma + bordes | 0,3 % | 0,086 | 0,050 | 10,5σ | 0 |
| Halo + croma + bordes + cielo con máscara | 0,9 % | 0,078 | **0,042** | 10,4σ | 0 |
| GraXpert IA 0,5 + bordes + cielo con máscara | 3,6 % | 0,083 | 0,040 | 8,0σ | 0 |

Las cadenas con nuestro «gradiente de bordes» y el «cielo con máscara» (`cielo.py`, el port de gradbordes.js) dividen
entre 2 y 2,6 la irregularidad del cielo, a cambio de un 0,3–0,9 % de galaxia. Es lo que se vio en PI y SASpro el 16
de noviembre. La v1c sigue con halo + croma solo. Si se quiere el cielo más liso, el siguiente candidato es
**halo + croma + bordes** (0,3 %, irregularidad 0,050).

Notas para la próxima vez:

- Un script que guarde un candidato debe escribirlo sobre `dspx.image()` y guardarlo con `img.save(...)`. Con
  `dspx.new` sale sin cabecera ni astrometría y la SPCC no lo acepta.
- Para comparar las manchas, nivela antes el cielo de los tres canales. Sin nivelar, el cielo R del Triband sin
  calibrar es unas 13 veces menor que el G e infla los porcentajes.
- Antes de la SPCC, las previas lineales «auto» de los candidatos no sirven: la imagen sale azul y plana.
- **Regla: en galaxias, la separación de estrellas se hace con una máscara de los núcleos** (galaxia principal y
  compañeras: en M31, también M32 y M110). Todo quitaestrellas toma un núcleo por una estrella. Dentro de la máscara
  se devuelve lo que quitó el quitaestrellas menos las estrellas, que se buscan en el original y no en lo quitado: el
  borde del hueco deja un escalón que se marcaba como estrella y salía un anillo oscuro. La capa de estrellas no lleva
  el núcleo. Comprobación: la mediana y el pico del núcleo en la starless deben ser los del lineal, y no debe quedar
  ningún mínimo local en los núcleos ni en las estrellas grandes.
- Con el núcleo dentro de la máscara, el detalle perdido se mide bien: con el hueco, NXT 0,5 daba un 18 % porque la
  zona brillante caía en él.
- Comparada con M31_HDR_v2 de PI (starless lineal), con la misma caja de cielo y una caja en el brazo, la relación
  brazo/ruido sale 13,3 / 12,3 / 10 en R/G/B (v1c, NXT 0,5) frente a 20,4 / 19 / 15,7 en v2. La diferencia está en
  el ruido: v2 usó NXT 0,7 con 2 pasadas, que con el criterio de detalle de aquí no cumple. El núcleo sale igual que
  en v2 (0,0061).
- La v1b (Noise Reduction y núcleo hueco) daba 17 / 15,7 / 9, pero su elección de ruido no cumplía el criterio de
  detalle.
- Archivos en `D:\Astronomia\Master\master\M31\DSPX_v1\`:
  - **`M31_DSPX_v1c_lineal_starless.xisf` (con NXT 0,5) y `M31_DSPX_v1c_lineal_estrellas.xisf`: el checkpoint
    bueno.** Junto a ellos están `_starless_sinruido` y `_prestar` (el lineal antes de separar estrellas).
  - Los `v1b_` tienen el núcleo hueco.
  - Los `v1_` tienen el núcleo como disco plano.
  - `wd\` guarda los candidatos de gradiente del script.

## Experiencia: M31 v1d, lineal con bordes y parte no lineal (30-dic-2026)

Lineal v1d: la misma cadena que la v1c, pero con el gradiente **halo + croma + bordes**. Núcleos protegidos: la
mediana de M31 queda en 0,0061 y hay 0 huecos en 40 estrellas grandes. NXT 0,5 deja el 47 % del ruido y pierde un
9,3 % de detalle.

No lineal, todo por scripts de DSPX sin tarjeta (`dspx/scripts/`: `estirado_candidatos.py`, `realces.py`,
`ruido_rc.py`, `final.py`, `exportar_comparar.py`):

| Paso | Candidatos | Elegido y por qué |
|---|---|---|
| NL1 Estirado | GHS al fallo propio (luminancia o enlazado; ruido ≤ 0,12, 0,20 o 0,28), el mismo GHS con Hyperbolic Stretch de DSPX y Stretch Fusion (luces 0,85, 0,70 o 0,60) | **Stretch Fusion: cielo 0,07, luces 0,60.** Con ruido ≤ 0,12 el GHS se para enseguida y la galaxia sale apagada (brazos 0,138), porque la lineal conserva el 47 % del ruido. Con el mismo ruido (≈ 0,27), Stretch Fusion 0,60 recorta un 0,01 % de negros, frente a 0,06–0,23 % del GHS, y no quema el núcleo (0 px, frente a 3,4 px). Con luces 0,85 quema 18 px. |
| NL5 Contraste | Local Equalization (0,3/0,5; límite 2 o 1,5), Local Contrast clarity 20/40 | **CLAHE de DSPX 0,5, límite 2**: contraste de los brazos ×1,5 con el ruido del cielo ×1,00. Clarity 40 sube el ruido ×1,19 y los negros a 0,35 %. |
| NL5 Saturación | Propia con máscara (k 0,25–1,0), Saturation de DSPX +30/+60 % | **Propia k 0,25.** Tope nuevo: el bulbo no pasa de ×1,25 su saturación. Con k 1,0 salía salmón (0,40, frente a 0,16 en la HDR_v2). Saturation de DSPX tiñe el cielo (0,28 → 0,34/0,40). |
| NL6 Ruido final | NXT 0,3, 0,5 y 0,3 ×2 | **0,3 ×2** (queda el 49 %) |
| NL7 Nitidez | Multiscale Sharpen suave o media; textura 20/40 | **Multiescala media**, aunque casi no cambia nada (+0,3 %; mejora 25). La textura sube el ruido del cielo ×1,29–1,58. |
| NL8 Estrellas | arcsinh p90 0,05–0,30 | **p90 0,30**: el 81 % de 36 310 estrellas visibles, aporte del 11,7 % |
| NL10 | `debil.marco_final` | Recorte de 6 px a la derecha y 4 abajo |

Final en `D:\Astronomia\Master\master\M31\DSPX_v1\M31_DSPX_v1d_final.tif` y `.jpg`. La variante k 1,0 está en
`NL\k100\`, y las previas de cada candidato en `previas\v1d\`.

Comparada con la final de M31_HDR_v2 (PI):

| Medida | v1d DSPX | HDR_v2 |
|---|---|---|
| Cielo | 0,073 (R/G/B 0,070 / 0,071 / 0,071) | 0,052 |
| Ruido relativo del cielo | 0,169 | 0,072 |
| Negros recortados por canal | 0 / 0 / 0 % | 0 / 0 / 0 % |
| Núcleo | pico 0,94, meseta 0 px | pico 0,99, meseta 4,5 px |
| Color del bulbo (R/G, B/G) | 1,28 / 0,91 | 1,13 / 0,95 |
| Mediana de los brazos | 0,242 | 0,184 |
| Saturación de los brazos | 0,165 | 0,112 |
| Contraste de los brazos / ruido | 2,3 | 6,4 |

La v1d tiene el núcleo sin quemar, más brazos y más color. La v2 sale más limpia: tiene menos de la mitad de ruido en
el cielo y estrellas más finas y de color. Para acercarse habría que bajar el ruido antes de estirar (lineal al ~20 %;
ver la recomendación «ruido antes de estirar»). Esto choca con el criterio de detalle < 10 % en el lineal. En el
centro del bulbo quedan algunas estrellas de la capa como puntos juntos. Son estrellas de la máscara del núcleo, que
se detectan en el original (r ≥ 20 px).

### v1e: NXT 0,5 ×2 en lineal (elección de Rafael, 30-dic-2026)

Misma cadena con el lineal más limpio: queda el 23,5 % del ruido y se pierde un 10,3 % de detalle, algo por encima
del criterio. Rafael lo eligió así.

- **Estirado.** Con menos ruido, el GHS al fallo de la guía ya funciona: con ruido ≤ 0,12, los brazos quedan en
  0,200. Stretch Fusion no baja su ruido relativo (0,26) y queda descartado.
  - **Usar el modo enlazado, no el de luminancia.** En luminancia, el canal R del bulbo llega a 1 con L 0,85 y sale
    una mancha plana de 71 px de radio, con borde dentado tras CLAHE y saturación. La meseta medida por L no la veía.
  - Por eso la meseta se mide ahora con el canal más alto (≥ 0,98), en `estirado_candidatos.py` y `realces.py`.
- **Puntitos del centro del bulbo.** En r < 50 px la capa de estrellas tenía 19 picos (2,4 por kpx², frente a
  0,8–1,6 alrededor). Son el propio núcleo tomado por estrellas. `limpiar_centro.py` apaga la capa con una rampa de
  r 50 a 90 px antes de recombinar.

| Medida | v1e | v1d | HDR_v2 |
|---|---|---|---|
| Ruido relativo del cielo | **0,099** | 0,169 | 0,072 |
| Contraste de los brazos / ruido | **3,5** | 2,3 | 6,4 |
| Mediana de los brazos | 0,245 | 0,242 | 0,184 |
| Saturación de los brazos / del bulbo | 0,121 / 0,052 | 0,165 / 0,287 | 0,112 / 0,159 |
| Color del bulbo (R/G, B/G) | 1,04 / 0,99 | 1,28 / 0,91 | 1,13 / 0,95 |
| Núcleo: pico; L ≥ 0,95; canal ≥ 0,98 | 0,98; 13 px; 1,7 px | 0,94; 0 px | 0,99; 4,5 px |
| Negros por canal | 0 / 0 / 0 % | 0 / 0 / 0 % | 0 / 0 / 0 % |
| Estrellas visibles; aporte | 81 %; 11,2 % | 81 %; 11,7 % | — |

Final: `DSPX_v1\M31_DSPX_v1e_final.tif`/`.jpg`. Los pasos intermedios están en `NLe\`, y la variante descartada (GHS
en luminancia, con la mancha) en `NLe\descartado_luminancia\`.

### Comparar candidatos con previas: obligatorio en cada paso

En cada paso (separación de estrellas, contraste, saturación, nitidez, estirado de estrellas, recombinación) se comparan
varios candidatos con previas a 100 % de las mismas zonas (núcleos, galaxias satélite, bulbo, estrellas brillantes y
medias) y con métricas, nunca uno solo. En la separación de estrellas, siempre SXT, StarNet2 y Deep Star Removal.

### v1f (30-dic): StarNet2 gana la separación en galaxias

| Separación (lineal tras BXT) | Núcleo M31 en starless | M32 | M110 |
|---|---|---|---|
| StarNet2 (CLI, 16 bit MTF reversible) | 100 % | 101 % | 100 % |
| StarXTerminator (rc-astro) | 99 % | 92 % (mancha del bulbo en estrellas) | 99 % |
| Deep Star Removal | 9 % | 1 % | 71 % |

- DSR convierte M32/M110 en estrellas y la máscara para devolver la luz deja anillos: no usarlo en galaxias.
- Ruido de color: NXT con luminancia y color por bandas (`--dihf/--dilf` y `--dchf/--dclf`; `--denoise` y
  `--denoise-color` juntos dan error). Color 0,8: croma del cielo al 4 %, bulbo al 12 %, luminancia igual.
- Estrellas: arcsinh en luminancia con el mismo factor en los tres canales (conserva el color) y paso a arcsinh por canal
  en el centro (smoothstep 0,35–0,85) para evitar el anillo de color puro en las brillantes.
