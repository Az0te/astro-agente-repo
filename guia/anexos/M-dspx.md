# Anexo M: cómo se hace cada paso en DSPX (Deep Sky Colors)

[← Índice](../SKILL.md)

Bajo demanda: sólo hace falta con DSPX abierto y su servidor MCP conectado (`DSPX.exe --mcp`, en
`claude_desktop_config.json` como `dspx-beta`, que es lo que registra el instalador). Las fichas dicen **qué** hacer y
con **qué criterios**; aquí sólo está **con qué proceso de DSPX** y qué hace falta poner de nuestra parte.

<a id="arranque"></a>
## Arranque en DSPX (leer con SKILL.md)

**Entorno.** DSPX con *Edit > Preferences > Assistants (MCP)* permitiendo la app. En «Pictures of images», *Ask each
time* (con *Never*, `get_preview` da `consent_declined` y no hay previas). DSPX trae su propia guía para asistentes
(`get_guide`: core, linear, nonlinear, objects, traps, checks, files, routes); es compatible con esta y casi igual en
reglas. Donde choquen, manda esta guía, salvo los ids de proceso y ajustes, que salen siempre de `list_processes` y
`describe_process`, nunca inventados.

**Aprobaciones.** Cada cambio (`run_process`, `undo`, `open_image`, `save_image`, máscaras) espera que el
usuario acepte la tarjeta en DSPX: después de proponer, `wait_job` hasta que acabe, sin volver a proponer. Para no pedir una tarjeta por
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
   `dspx.checkpoint` → `dspx.run` → `img.pixels()` → `dspx.undo()`, mide y escribe las
   métricas en el Log. Cuáles hay y cómo se lanzan: [Scripts](#scripts).
   Los candidatos propios (numpy) salen como XISF en la carpeta de trabajo y se abren con `open_image`.

**Previas.** `get_preview` (≤ 1024 px; `stretch: auto|screen|none`). Cada previa cuenta como exportación para la
licencia. En lineal con los canales muy descompensados (Triband antes de la SPCC) la previa `auto` sale azul y plana:
para ver el objeto, `set_screen_stretch` con `auto_unlinked` (sólo cambia la pantalla) y `get_preview` con `screen`. Sus
colores no son reales: para comparar gradientes valen las métricas, y el color se juzga ya calibrado, con `auto_linked`.

**No describir de memoria.** Con una M31 a la que se le habían borrado M32 y M110, dos modelos las dieron por presentes. Antes
de describir, `get_history` (CloneStamp, recortes). Cada objeto difuso que se diga ver se comprueba con `get_image_statistics`:
la mediana de un cuadro de ~120 px ahí tiene que superar a la de los cuatro cuadros vecinos, a ~200 px. Donde se borró M32 no
la supera. Falta probarlo con una compañera que sí esté.

**Internet.** DSPX no consulta objetos. La ficha del objeto (L1) sale de nuestros MCP de SAS o Siril (`simbad`,
`wikipedia`, `documentarObjeto`, `imagenCatalogo`, `leerWeb`) con el OBJECT de `get_image_info`; DSPX procesa.

**Herramientas por paso**

| Paso | DSPX |
|---|---|
| L1 Análisis | `get_image_info`, `get_image_statistics` (bordes y esquinas por región), `check_image`, `get_scopes`, `get_depth_report`, `test_significance`; ficha del objeto con nuestro MCP |
| L2–L4 Inventario, selección y apilado | `plan_session` → `get_frame_metrics` → `review_frames` (las que quita nuestro selector por nota, pasadas a mano) → `run_session`; sin ventana, `DSPX --run-session` |
| L5 Alineado y recorte | `Registration`, `Autocrop` (archivos); en la imagen, `Crop` / `DynamicAstroCrop` |
| L6 HDR | `HDRComposition` (archivos; sustitución con máscara, como PixInsight). HDR siempre, igual que en SAS; la HDR propia de la guía aún no tiene script para DSPX |
| L7 Dual band | `EmissionLineUnmixing` (sensor de la cabecera o del perfil; filtro de la biblioteca o matriz tecleada; `residual: true` para ver dónde no cuadra) |
| L8 Astrometría | `AstroResolver` (Gaia local, con distorsión); `SolutionCheck` |
| L9 Gradiente | Candidatos: `BackgroundExtraction` (polinomio 1 y 2, spline) con `replaceTarget: false` y `normalize: true`; `GraXpertBackgroundExtraction` (IA, sobre la imagen; se deshace si no gana); los propios «fuera del halo» y «+ crominancia» y la cadena polinomio 2 + GraXpert suave, con el script `gradiente_candidatos.py`. `PhotometricGlowSubtraction` para el resplandor de estrellas brillantes, después |
| L10 Combinación | `RGBCombination`, `ChannelCombination`, `LRGBCombination`, `LinearFit`, `PSFMatch`, `ContinuumSubtraction`; `PixelMath` (≤ 4000 caracteres, siempre pregunta) |
| L11 Deconvolución de corrección | `AISharpen` (Deep Sharpen) con *Correct only*, o `BlurXTerminator` correct only, antes del color |
| L12 Color | `SpectrophotometricColorCalibration` obligatoria tras `AstroResolver`; curvas del sensor de la cabecera (en una OSC, las R/G/B de la cámara, sin QE aparte) y del filtro; **si el filtro no está en la biblioteca** (los Triband y los Astrodon no están), meter su curva o usar sólo el sensor y decirlo. Blanco: espiral media para galaxias. `neutralizeBackground` con ROI de cielo |
| L13 Deconvolución completa | Candidatos de `AISharpen`, `RLDeconvolution`, `BlurXTerminator`; vigilar `star_dark_rings`, `star_fwhm` |
| L14 Ruido suave | `NoiseXTerminator`, `NoiseReduction`, `MultiscaleTGVDenoise`, `GraXpertDenoise`; candidatos medidos con `ruido_rc.py` y `medir_ruido_archivos.py` |
| L15 Estrellas | Comparar siempre `StarXTerminator`, `StarNetStarRemoval` y `DeepStarRemoval` (`linear: true`, imagen nueva, `starImageMode` screen), o los tres a la vez con `separar_fuera.py`; `residual_structure` frente a la anterior. En galaxias, medir los núcleos ([abajo](#galaxias)) y mirar la diferencia (nudos HII) |
| L16 Continuo | `ContinuumSubtraction` |
| L17 Checkpoint | `save_image` en una carpeta nueva (nunca sobre los masters) |
| NL1 Estirado | `HyperbolicStretch` (GHS), `ArcsinhStretch`, `MaskedStretch` (`useROI` + `targetBackground`), `StretchFusion` (`skyTarget` 0,07 galaxia / 0,10 nebulosa); `sky_level` con `object_type`. «Al fallo» y la comparación, con `estirado_candidatos.py` |
| NL2 Paletas / LRGB | `LRGBCombination`, `BrightnessAwarePalette`, `LineColorizer`, `DecorrelationStretch`; Foraxx y oiiiColor aún no tienen script para DSPX |
| NL3 Verde | `SCNR` sólo con exceso medido (`get_scopes`) |
| NL4 Máscaras | `RangeMask`, `ToneMask` (lado oscuro de bordes), `ColorMask`, `SignificanceMap`, `DeepStarMask`; `set_mask` / `clear_mask` |
| NL5 Realces | `HDRCompression` (núcleo antes que contraste), `LocalContrast`, `LocalEqualization` (CLAHE), `FaintSignalLift`, `DarkStructures`, `Curves`, `Saturation`, `ReferenceMatch` (igualar a una referencia); candidatos con `realces.py` |
| NL6 Ruido | `NoiseXTerminator`, `NoiseReduction`, `MultiscaleTGVDenoise` |
| NL7 Nitidez | `MultiscaleSharpen`, `TextureSharpen`, `FlowSharpen`, `Clarity`, `FilamentSharpen`, `UnsharpMask`; `ringing` |
| NL8 Estrellas | Estirar la capa (GHS/Arcsinh), `DeepMorphology`, `CatalogStarColor`; estrellas visibles 80–90 % con `final.py` |
| NL9 Recombinación | `StarRecombination` (screen) |
| NL10 Exportación | `ICCProfileTransformation` → `save_image`; `gamut_clip`, `channel_clip`; recorte y medidas con `exportar_comparar.py` |
| NL11 Dosier | Fuera de DSPX (plantillas de la guía), con sus `report` como datos |

**Límites conocidos (Beta 58).** Los scripts de DSPX no pueden lanzar otros programas (RC Astro y StarNet2 por línea de
comandos van fuera). Sin herramienta de candidatos ni copia de imagen en el MCP; tarjeta por cambio fuera
de las rutas; previas y guardados cuentan para la licencia; los scripts no tienen red y sólo leen su carpeta; sin
filtros Triband ni Astrodon en la biblioteca; sin chat ni IA local propios (un modelo local entra por MCP desde LM Studio: README, «DSPX con una IA local»).

<a id="scripts"></a>
## Scripts

Están en `dspx/scripts/` y valen para cualquier imagen: buscan solos el cielo, el objeto y su zona más brillante, y las
distancias van en proporción al tamaño de la imagen. Lo que depende del objeto se elige con `tipo` (`galaxia`,
`nebulosa`, `oscura`, `cumulo`). No traen rutas ni coordenadas: todo se da al lanzarlos.

**Dentro de DSPX**, desde *Scripts > Scripts...*: la primera vez, *Add Folder...* con `dspx\scripts` (así no pide permiso
cada vez que cambian). Al pulsar *Run* sale la ventana de ajustes, donde se elige el tipo. *Run Script File...* no la abre:
ahí hay que escribir el tipo (`nebulosa`) en los argumentos. Sin tipo, el script se para y lo dice. Sin ventana:

`DSPX.exe --run-script <script> --python <python con numpy> --file <imagen> --work <carpeta> --param tipo=nebulosa`

El modo seguro sólo deja leer la carpeta del script. El instalador copia allí `cielo.py`, `debil.py`, `ghs.py`, `halo.py`,
`medidas.py` y `orton.py`; si un script dice que falta alguno, volver a pasar el instalador o copiarlos de
`sas/herramientas/`. Los datos de entrada van en `dspx/scripts/tmp/` y los resultados salen en la carpeta de trabajo.

| Paso | Script | Imagen abierta | Parámetros y ficheros |
|---|---|---|---|
| L9 | `gradiente_candidatos.py` | lineal en color | `tipo`, `configurar`, `graxpert`, `guardar`, `ventana`, `prefijo`. Primero abre una ventana: al elegir el tipo de objeto marca los candidatos propuestos (los demás salen sin marcar), cada tipo recuerda sus cambios de una vez a otra, y ahí se añaden, quitan, duplican, encadenan o cambian de valores; se importan y exportan sueltos o en lista (JSON). Al acabar abre otra con las previas (imagen corregida y gradiente eliminado), las medidas y por qué gana o no cada uno; desde ella se abren en DSPX, como imágenes nuevas, el elegido o varios (y se guardan en XISF si se pide), y se vuelve a la configuración, sin repetir lo ya calculado. Sin nadie delante, `--param ventana=false` y `tipo`: prueba la lista propuesta (o `gradiente_lista.json`, exportada y puesta junto al script) y el Log lleva las mismas razones y la línea `RECOMENDADO`. En nebulosa que llena el campo, elegir `nebulosa` u `oscura`: mide también el rojo (Hα) que quita cada uno. Ahí la crominancia sale al 50 % y «sin nebulosa», y no se proponen las cadenas con «cielo con máscara», que la aplanan |
| L15 | `dsr_npy.py` | lineal | deja `dsr.npy` para `separar_fuera.py` |
| NL1 | `estirado_candidatos.py` | lineal sin estrellas | `tipo`, `prefijo`; opcional `tmp/estirado.json` |
| NL5 | `realces.py` | estirada sin estrellas | `prefijo`; opcional `tmp/objetivo.json` |
| NL7–NL9 | `final.py` | estirada sin estrellas, con el ruido final hecho | `tipo`, `prefijo`; necesita `tmp/estrellas.npy` (la capa lineal elegida en L15, con ese nombre) |
| cualquiera | `guardar_npy.py` | la imagen de la que se partió | escribe `tmp/guardar.npy` sobre ella, con su cabecera y astrometría, y la guarda con el nombre de `tmp/guardar.txt` |

**Fuera de DSPX**, con un Python que tenga numpy, scipy, xisf, tifffile y Pillow (y RC Astro o StarNet2 instalados):

| Paso | Orden |
|---|---|
| L15 | `python separar_fuera.py lineal.xisf carpeta --tipo galaxia [--nucleos x,y x,y] [--dsr dsr.npy]` |
| L15, ruido | `python ruido_rc.py sin_estrellas.xisf salida.npy` (compara fuerzas y pasadas y elige) |
| L15, ruido de color | `python ruido_croma.py sin_estrellas.npy carpeta '[["suave", [[0.5, 0.8]]]]'` (luminancia, color) |
| L14, L15 | `python medir_ruido_archivos.py base.xisf candidato1.xisf …` |
| NL8 | `python bxt_estrellas.py lineal.xisf carpeta 0.3` (capa de estrellas más compacta) y `alinear_canales.py` |
| NL10 | `python exportar_comparar.py final_sin_recorte.npy carpeta nombre [referencia.tif]` |
| NL10 | `python estrellas_final_medir.py final.tif [otra.tif]` |

En cada paso se comparan varios candidatos con sus métricas y con previas al 100 % de las mismas zonas (núcleo, estrellas
brillantes y medias, zona débil), nunca uno solo.

## Reglas aprendidas en DSPX

- **Cabecera de un script:** textos cortos (nombre y `label` hasta 60 caracteres). Con un `label` de 87, DSPX (Beta 58) no
  reconoció ningún parámetro y el script falló con «declares no parameter»; con 78 sí los leía.
- **Guardar un candidato:** escribirlo sobre `dspx.image()` y guardar con `img.save(...)`. Con `dspx.new` sale sin
  cabecera ni astrometría y la SPCC no lo acepta.
- **Manchas de color:** nivelar antes el cielo de los tres canales. Sin calibrar, un canal muy débil infla los porcentajes.
- **Ruido en lineal:** el que más ruido quita con menos del 10 % de detalle perdido y sin bajar del 25 % del ruido (fondo
  muerto). El usuario puede elegir otro sabiendo lo que pierde. En `rc-astro`, `--denoise` y `--denoise-color` juntos dan
  error: usar luminancia y color por bandas (`--dihf/--dilf` y `--dchf/--dclf`).
- **Estirado:** el GHS al fallo se para pronto si la lineal conserva mucho ruido; entonces comparar con Stretch Fusion.
  Con objetos de núcleo brillante, preferir el modo enlazado: en luminancia un canal puede llegar a 1 sin que la L lo
  muestre. La meseta se mide con el canal más alto (≥ 0,98).
- **Estrellas:** arcsinh en luminancia con el mismo factor en los tres canales conserva el color; en el centro de las
  brillantes, pasar poco a poco a arcsinh por canal evita el anillo de color.

<a id="galaxias"></a>
### Galaxias: proteger los núcleos al separar estrellas

Todo quitaestrellas puede tomar un núcleo (el de la galaxia o el de una compañera) por una estrella. Medir en cada método
cuánta luz del núcleo queda en la imagen sin estrellas: debe ser casi el 100 %, sin huecos, sin escalón y sin el núcleo en
la capa de estrellas. `separar_fuera.py --tipo galaxia` busca el núcleo principal; las compañeras se dan con `--nucleos`.
Compara cada método con y sin máscara de núcleos. Si uno sin máscara conserva los núcleos, preferirlo: la máscara puede
dejar anillos. Picos juntos en el centro de la capa de estrellas suelen ser el propio núcleo.

## Ejemplo medido: una galaxia grande con compañeras (M31, HDR 60/120 s, OSC con filtro tri band, 30-dic-2026)

Son cifras de **una** imagen, para saber qué esperar. No son valores que copiar: en otra imagen se comparan los candidatos
otra vez. Se midieron con la primera versión de los scripts, que tenía las zonas puestas a mano.

| Gradiente | Objeto quitado | Gradiente restante | Irregularidad | Manchas |
|---|---|---|---|---|
| DSPX polinomio 1 | 0 % | 0,170 | 0,159 | 4 |
| DSPX polinomio 2 | 0 % | 0,086 | 0,143 | 1 |
| DSPX spline 0,5 | 3,6 % | 0,041 | 0,098 | 0 |
| GraXpert IA 0,5 | 3,4 % | 0,116 | 0,092 | 0 |
| Polinomio 2 + GraXpert 0,9 | 2,6 % | 0,109 | 0,079 | 0 |
| Propio fuera del halo | 0 % | 0,087 | 0,139 | 0 |
| Propio fuera del halo + crominancia | −0,3 % | 0,078 | 0,111 | 0 |
| **Halo + crominancia + bordes** | 0,3 % | 0,086 | 0,050 | 0 |

| Separación (luz del núcleo que queda) | Principal | Compañera pequeña | Compañera difusa |
|---|---|---|---|
| **StarNet2** | 100 % | 101 % | 100 % |
| StarXTerminator | 99 % | 92 % | 99 % |
| Deep Star Removal | 9 % | 1 % | 71 % |

| Otros pasos | Resultado |
|---|---|
| Deep Sharpen, sólo corrección | redondez de 0,92–0,95 a 0,96–0,98 |
| Deep Sharpen 0,7 | FWHM de 2,60 a 1,65 px, sin anillos |
| NoiseX 0,5 | queda el 47–50 % del ruido, pierde un 9 % de detalle |
| NoiseX 0,5 × 2 | queda el 23,5 % del ruido, pierde un 10,3 % (elección del usuario) |
| Estirado con 47 % del ruido | gana Stretch Fusion (cielo 0,07, luces 0,60) |
| Estirado con 23,5 % del ruido | gana el GHS al fallo enlazado |
| Contraste | Local Equalization 0,5, límite 2: ×1,5 con el ruido del cielo igual |
| Estrellas | arcsinh p90 0,30: 81 % visibles, aporte del 11 % |
