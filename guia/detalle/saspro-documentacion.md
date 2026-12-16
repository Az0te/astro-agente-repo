# SASpro: índice de la documentación oficial

[← Anexo K](../anexos/K-saspro.md) · [Índice](../SKILL.md)

Las 89 páginas de ayuda que trae SASpro 2.3.0 (carpeta `_internal/setiastro/saspro/docs` de la instalación), agrupadas por paso. Para leer una: `ayudaProceso(proceso=<id>, explicar=true)` (resumen, secciones y texto; con nuestra ficha si la hay en [saspro-herramientas-manuales.md](saspro-herramientas-manuales.md)). Tras los dos puntos, la herramienta de SetiAstroPilot que lo hace o lo compara; «procesoSAS» = comando de SASpro que se puede lanzar tal cual; «—» = sólo a mano en SASpro (14 dic 2026; 2.3.0 el 16 dic: Image Compare nueva y cambios en Cosmic Clarity, Remove Stars y Blemish Blaster).

**Apilado y preparación de subs.**

- `stacking_suite` Stacking Suite: `apilarCandidatos`, `apilarCometa`
- `quick_stack` Quick Stack: —
- `live_stacking` Live Stacking: —
- `debayer` Debayer: procesoSAS
- `cosmetic_correction` Cosmetic Correction: `correccionCosmetica`
- `blink` Blink Comparator: —
- `dither_analysis` Dither Analysis: —
- `star_registration` Star Registration: `alinearPorEstrellas`
- `star_alignment` Stellar Alignment: `alinearMasters`
- `mosaic_master` Mosaic Master: —
- `rgb_align` RGB Align: —

**Fondo y gradientes (lineal).**

- `abe` Automatic (Dynamic) Background Extraction — ADBE: `gradienteCandidatos`, procesoSAS
- `graxpert` GraXpert: `gradienteCandidatos`, `ruidoCandidatos`, procesoSAS
- `srgc` Survey Reference Gradient Correction — SRGC: `gradienteCandidatos`, procesoSAS
- `background_neutral` Background Neutralization: `neutralizarFondo`, procesoSAS
- `pedestal` Remove Pedestal: `quitarPedestal`
- `banding_blaster` Banding Blaster: procesoSAS
- `linear_fit` Linear Fit: procesoSAS

**Color y calibración.**

- `sfcc` Spectral Flux Color Calibration (SFCC): `calibrarColorEspectral`, `calibrarColor`, procesoSAS
- `sssc` Spectrophotometric Standard Star Calibration (SSSC): `calibrarColor`, procesoSAS
- `white_balance` White Balance: `calibrarColor`, procesoSAS
- `remove_green` Remove Green (SCNR): `quitarVerde`, procesoSAS
- `curve_manager` Filter / Sensor Curve Manager: `listaCurvas`
- `gaia_database` Gaia Local Library: —

**Astrometría y catálogos.**

- `plate_solver` Plate Solver: `resolverAstrometria`, procesoSAS (`plate_solve`)
- `unwarp` Astrometric Unwarp: —
- `whats_in_my_image` What's In My Image: `documentarObjeto`
- `whats_in_my_sky` What's In My Sky: —
- `finder_chart` Finder Chart: —
- `magnitude_tool` Magnitude / Surface Brightness Tool: —
- `snr_tool` Object SNR Tool: —
- `psf_viewer` PSF Viewer: `medirEstrellas`
- `lunar_solver` Lunar Solver: —

**Ruido, deconvolución, nitidez y detalle por escalas.**

- `cosmic_clarity` Cosmic Clarity: `ruidoCandidatos`, `nitidezCandidatos`, procesoSAS. Desde 2.3.0 elige modelos AI4 (gratis, los que usamos) o AI5 (Cosmic Clarity 5, de pago: Denoise por frecuencias, bandas y walking noise, Super Resolution, Dust and Donut Remover)
- `cosmic_clarity_satellite` Cosmic Clarity — Satellite Removal: —
- `convo` Convolution / Deconvolution: `deconvolucionCandidatos`, procesoSAS
- `aberration_ai` R.A.'s Aberration Correction (AI): procesoSAS
- `texture_clarity` Texture and Clarity: `contrasteCandidatos`, procesoSAS (sin ventana)
- `frequency_separation` Frequency Separation: `multiescala`
- `multiscale_decomp` Multiscale Decomposition: `verCapas`, `multiescala`, `contrasteCandidatos`

**Estrellas.**

- `remove_stars` Remove Stars: `separarEstrellas`, procesoSAS. Desde 2.3.0, Dark Star con los modelos AI5 (de pago)
- `add_stars` Add Stars: `recombinarEstrellas`
- `star_stretch` Star Stretch: `estirarEstrellas`, procesoSAS
- `halo_b_gon` Halo-B-Gon: `halosCandidatos`, procesoSAS
- `nb_rgb_stars` NB→RGB Stars: —
- `star_spikes` Diffraction Spikes: —
- `morphology` Morphological Operations: `reducirEstrellasCandidatos`, procesoSAS

**Estirado, tono y contraste.**

- `stat_stretch` Statistical Stretch: `estirarCandidatos`, procesoSAS
- `ghs` Hyperbolic Stretch: `estirarCandidatos`, procesoSAS
- `curves` Curves Editor: `colorCurvasCandidatos`, procesoSAS
- `levels` Levels (Histogram Transform): —
- `histogram` Histogram Viewer: —
- `hdr_composition` HDR Composition: `componerHDR`
- `wavescale_hdr` WaveScale HDR: `nucleoCandidatos`, procesoSAS
- `wavescale_dark_enhance` WaveScale Dark Enhancer: procesoSAS
- `clahe` CLAHE: `contrasteCandidatos`
- `luminance_recombine` Recombine Luminance: `lrgbCandidatos`

**Banda estrecha y combinación de canales.**

- `nbextract` Narrowband Channel Extractor (NBExtract): `desmezclarDualBand`, procesoSAS
- `narrowband_integration` Narrowband Integration: —
- `nb_normalization` Narrowband Normalization: —
- `perfect_palette_picker` Perfect Palette Picker: `paletasCandidatos`
- `continuum_subtract` Continuum Subtraction: `restarContinuo`, `medirContinuo`
- `rgb_combination` LRGB Combination: `combinarRGB`, `lrgbCandidatos`
- `image_combine` Image Combine: `combinarCandidatos`
- `pixel_math` Pixel Math: `pixelMath`

**Color selectivo y saturación.**

- `selective_color` Selective Color Correction: `colorSelectivoCandidatos`
- `selective_luma` Selective Luminance Correction: —
- `satchroma` Saturation / Chroma Tool: `saturacionCandidatos`, procesoSAS (sin ventana)

**Máscaras, capas y retoque.**

- `mask_creation` Mask Creation: `crearMascara`, `ajustarMascara`
- `layers` Layers Dock: —
- `clone_stamp` Clone Stamp: —
- `blemish_blaster` Blemish Blaster: —. Desde 2.3.0, Halo Blaster: mide un halo o un reflejo fantasma y lo resta
- `crop` Crop Tool: `recortarVista`
- `fx` FX Module: —
- `signature_insert` Signature / Insert: —

**Automatización y espacio de trabajo.**

- `workflow_assistant` Workflow Assistant: —
- `function_bundles` Function Bundles: —
- `view_bundles` View Bundles: —
- `image_view` The Image View: —
- `image_peeker` Image Peeker: —
- `image_compare` Image Compare: — (2.3.0: cortinilla entre dos imágenes abiertas; nosotros comparamos con `compararFinales`)

**Planetaria, Luna y Sol.**

- `planetary_stacker` Planetary Stacker: —
- `planetary_batch` Batch Planetary Stacker: —
- `surface_mosaic` Surface Mosaic: —
- `planet_projection` 3D Projection: —

**Ciencia y extras.**

- `exoplanet` Variable Stars & Exoplanets: —
- `supernova_asteroid_hunter` Supernova / Asteroid Hunter: —
- `glimr` GLIMR — GaLaxy Isophote Modeler & Residual Revealer: —
- `flythrough` Nebula Flythrough: —

<a id="workflow-assistant"></a>
**Flujos predefinidos del Workflow Assistant** (menú *Canned Workflows*; cada uno sustituye al flujo abierto y trae notas por paso). Sirven de referencia del orden que propone el autor; nuestra guía añade las comparaciones y controles de cada paso.

1. **Beginner OSC** (14 pasos, 4 carriles). Principal: Crop → ADBE → Background Neutralization → White Balance → Cosmic Clarity Sharpen → Cosmic Clarity Denoise → Remove Stars → separar. Starless: Statistical Stretch → Curves → Selective Color → Texture and Clarity. Estrellas: Star Stretch. Unir: Add Stars.
2. **Beginner Mono RGB** (16 pasos): igual que OSC, pero empieza con Crop (R, G y B con el mismo recorte: *Batch Crop*) → nota → LRGB Combination sólo con R, G y B → ADBE. La L se añade después, ya en no lineal tras Statistical Stretch.
3. **Beginner Mono Narrowband** (21 pasos, 6 carriles). Ha, OIII y SII, cada uno: Crop → ADBE → CC Sharpen → CC Denoise → Remove Stars. Starless: Perfect Palette Picker → Curves → Selective Color → Texture and Clarity. Estrellas: NB→RGB Stars. Unir: Add Stars. Sin SII se borra su carril.
4. **Cosmic Clarity Cleanup** (5 pasos, un carril): repaso con Cosmic Clarity de una imagen ya procesada, con recorte y limpieza de gradiente alrededor.

Diferencias con nuestra guía: calibramos el color con SFCC/SPCC (White Balance sólo de plan B), comparamos varios gradientes y estirados en vez de fijar uno, y medimos ruido y contraste antes de dar un paso por bueno.
