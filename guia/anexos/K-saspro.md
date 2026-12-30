# Anexo K: cómo se hace cada paso en Seti Astro Suite Pro (SASpro)

[← Índice](../SKILL.md)

Bajo demanda: sólo hace falta con el servidor **setiastropilot** conectado (SASpro 1.24 o posterior con el script SetiAstroPilot lanzado desde el menú Flujos de trabajo > Scripts > AstroPilot (en 1.x, Scripts > AstroPilot)). Las fichas dicen **qué** hacer y con **qué criterios**; aquí sólo está **con qué herramienta o proceso de SASpro**. Los nombres de las medidas son los mismos que en las fichas.

<a id="arranque"></a>
## Arranque en SASpro (leer con SKILL.md)

**Entorno.** SASpro con el script SetiAstroPilot lanzado (puente dentro de SASpro) y el servidor MCP `setiastropilot`, o el chat de SetiAstroPilot (se abre con el mismo script). Cada herramienta es una entrada del manifiesto (`sas/herramientas/manifiesto.json`). El agente no escribe código: los procesos de SASpro sólo con `procesoSAS` (lista blanca) y sus parámetros con `ayudaProceso`. **Explicar al usuario:** si un resultado trae `a_mano` (ventana de SASpro, números y qué significa), dilo en una o dos frases al aplicar; para más, `ayudaProceso(proceso, explicar: true)`.

**Varias vistas.** Hay varias imágenes abiertas: `vistas` las lista y casi todas las herramientas llevan `vista` (nombre o uid). Sin `vista` se usa la activa. Tras `separarEstrellas` hay dos: la starless (queda activa) y la de estrellas.

**Herramientas por paso** (en negrita las que comparan sin cambiar la vista; el elegido se pone con `aplicarCandidato`)

| Paso | Herramientas |
|---|---|
| L1 Análisis | `analizarMaster`, `cabecera`, `estadisticas`, `previa`; con internet `documentarObjeto`, `simbad`, `wikipedia`, `leerWeb` |
| L2–L4 Inventario, selección y apilado | `inventarioSubs` (grupos por filtro, exposición y noche; master dark del árbol o de la biblioteca, master flat de cada noche) → **`apilarCandidatos`** (un filtro por llamada; primero `planSolo`; calibra, mide, **descarta por noche con la nota conjunta (estrellas, excentricidad, FWHM y fondo; corte por MAD k 2 o nota sin fondo < 0,67; máx. 30 %) y después entre noches (FWHM > 1,3 × la mediana del grupo y nota < 0,67; máx. 50 % en total), también con lista de aprobados**; `seleccion: false` la apaga; alinea por estrellas con alineado fino poli3 (semejanza elegible en el código; según el equipo gana una u otra) y apila winsorized 3/3 y MAD 3/3 con y sin pesos 1/σ²; recomienda como Siril; con `drizzle` `'auto'` por defecto añade Bayer drizzle ×1 propio en OSC con dithering y ×2 solo con submuestreo, con previas de todos en `prev/`). Apilado propio, no el Stacking Suite; para que todos los filtros salgan en la misma rejilla, `referencia` = el master del primer filtro. Sueltos: `correccionCosmetica` (píxeles calientes y fríos de un master o una toma) y `medirEstrellas` (FWHM y excentricidad de una toma o un master). Cometas: [abajo](#cometas) |
| L5 Alineado | `alinearMasters` (por astrometría; recorte común; sin astrometría, `alinearPorEstrellas`) → `revisarRecorte` (obligatorio antes del gradiente, **también con un solo master sin alinear**; seguir con los `_rec`). `recortarVista` saca un trozo en una vista nueva para probar procesos lentos (no conserva la astrometría: no sustituye a `revisarRecorte`) |
| L6 HDR | `componerHDR` (larga + corta, en lineal; compara la propia, vista `HDR`, con HDR Composition de SASpro, vista `HDR_sas`; el usuario elige y se cierra la otra; si la de SASpro pide un umbral más alto, un reintento). HDR siempre: sin meseta en la larga compone igual con el umbral al 85 % del máximo (`sin_meseta`); nunca se descarta un master ni se juntan con `unirCapas` |
| L7 Dual band | `desmezclarDualBand` de cada dual band (por defecto compara la tabla del IMX571 con NBExtract de SASpro y el usuario elige); `unirCapas` para las capas de la misma raya (OIII de HaO3 + SO3, SII de SHb + SO3) |
| L8 Astrometría | `resolverAstrometria` (resolvedor de SASpro con su índice Gaia; ASTAP o astrometry.net si están configurados) |
| L9 Gradiente | Si el master trae pedestal (cielo muy por encima de 0 en los tres canales), antes `quitarPedestal` (con deshacer; dice lo restado por canal). **`gradienteCandidatos`** (ABE polinomio 1 y 2, ABE con RBF, GraXpert IA, SyQon DeepGradient) → `aplicarCandidato` |
| L10 Combinación | `combinarRGB` (mono con rueda) en su sitio; la inyección, **`combinarCandidatos`** → `aplicarCandidato`, con la RGB ya calibrada (tras L12) y antes de separar estrellas: como en Siril, la herramienta mide el continuo en las estrellas y las deja fuera ([Anexo I](I-siril.md)). **Ruta de paleta**: `alinearMasters` lee el tiempo total y el filtro de cada master (PCL:TotalExposureTime, LIVETIME o EXPTIME × NCOMBINE) y devuelve `ruta_paso10`; con la banda estrecha ≥ 4 veces la RGB, `combinarCandidatos` se niega en nebulosas salvo `motivo` (emisión y reflexión, o el usuario pide color RGB), `paletasCandidatos` deja de negarse y `exportarFinal` pide la paleta aplicada. En NO lineal (RGB y Hα estirados y sin estrellas, [receta HaRGB](#flujos-bernhard)): **`combinarEstiradoCandidatos`**. |
| L11 Deconvolución de corrección | **`deconvolucionCandidatos`** → `aplicarCandidato` con el candidato **«solo corrección»** (BXT *correct only*; sin BXT, el de Cosmic Clarity 5), no el recomendado: va **antes del color** para que la calibración mida estrellas corregidas. En la RGB y en cada capa de banda estrecha, por su lado |
| L12 Color | **`calibrarColorEspectral`** obligatoria (SFCC sin ventana, con astrometría; filtros de la cabecera, también el que lleva delante una OSC; con una OSC sin QE aparte: las curvas de la cámara ya la llevan; `listaCurvas` para ver las curvas de SASP_data). En un cometa, sólo en el apilado de estrellas y luego `transferirColorCometa` ([cometas](#cometas)). `calibrarColor` (balance por estrellas) sólo si la espectral falla o da `no_cumple`, y se dice; **`calibrarColor(comparar: true)`** compara la espectral propia con SPCC y SSSC de SASpro; `calibrarColor(matriz: true)`, nunca con banda estrecha. Después, el estirado va **enlazado** ([notas](#notas-tabla)) |
| L13 Deconvolución completa | **`deconvolucionCandidatos(correct_only: false)`** (BXT, Parallax y, con licencia, Cosmic Clarity 5 0,3 / 0,5: [AI5](#ai5)) sobre la versión ya corregida y calibrada → `aplicarCandidato` con el recomendado (o ninguno, si no gana a no hacer nada). En la RGB y en cada capa de banda estrecha |
| L14 Ruido suave | **`ruidoCandidatos(fuerzas: [0.2, 0.3], nxt_fuerzas: [0.2, 0.3], dobles: [])`** antes de separar estrellas, solo si la capa es ruidosa (RGB corta, p. ej. ≤ 30 min por canal) → `aplicarCandidato`; la pasada principal es la de L15 sobre la starless. Nunca antes de la deconvolución |
| L15 Estrellas | `separarEstrellas` (StarX si está; si no DarkStar AI5 con licencia ([AI5](#ai5)) o StarNet; SyQon de SASpro (nadir, de pago) solo si su modelo está instalado, si no se usa el de `auto` sin avisos; `syqon_cli` = SyQon Axiom Mini de SyQon Studio, solo estirada) |
| L16 Continuo | Con `combinarCandidatos` (L10) va dentro. Capas separadas: `medirContinuo` (capas **con** estrellas; da también el k de SASpro) → `restarContinuo` en las starless; en galaxias, con estrellas (`tipo: "galaxia"`; no `separarEstrellas` sobre la emisión). En no lineal, `combinarEstiradoCandidatos(..., tipo: "galaxia")` ([notas](#notas-tabla)) |
| NL1 Estirado | **`estirarCandidatos`** (estadístico, GHS y MTF propio) → `aplicarCandidato` |
| NL2 Paletas | **`paletasCandidatos`** (capas estiradas; ha, oiii, sii y hb; Foraxx dinámica bicolor o clásica; con capas lineales sin estrellas: [receta HOO](#flujos-bernhard)) → `aplicarCandidato` |
| NL2 Color del OIII (opcional) | **`oiiiColorCandidatos(oiii: <OIII estirada>, vista: <paleta estirada>)`** → `aplicarCandidato`; en lineal se niega ([notas](#notas-tabla)) |
| NL2 LRGB | **`lrgbCandidatos(l: <L estirada>, vista: <RGB estirado>)`** → `aplicarCandidato`; los dos estirados y sin estrellas; enseñar la galería. Hα como luminancia de las afueras: `haLuminanciaCandidatos` ([notas](#notas-tabla)) |
| NL3 Verde | `quitarVerde` (SCNR propio que sólo baja el verde; `metodo: sas` para el de SASpro) |
| NL4 Máscaras | `crearMascara` (luminancia, cielo, estrellas, color, estructura, objeto, rango, crominancia; `fuente` para sacarla de otra vista), `combinarMascaras`, `ajustarMascara`, `aplicarConMascara`; y el parámetro `mascara` en las comparaciones (ver abajo) |
| NL5 Realces | **`nucleoCandidatos`** (galaxias), **`contrasteCandidatos`**, (galaxias) **`brazosDebilesCandidatos`** (brazos débiles y halo, con previa), (opcional) **`ortonCandidatos`** (efecto Orton: resplandor suave sobre la starless; compara pantalla, luz suave, superponer y multiplicar con previa), **`saturacionCandidatos`** → `aplicarCandidato`, en ese orden; versiones de color cálida / fría / contraste para que elija el usuario, sobre el color ya calibrado: **`colorCurvasCandidatos`**; opcionales con polvo, IFN o nebulosa oscura: **`polvoContrasteCandidatos`** (antes de saturar) y **`colorSelectivoCandidatos`** (después) |
| L15 / NL6 Ruido | **`ruidoCandidatos`** (Cosmic Clarity y NoiseX a 0,3 / 0,5 / 0,7 y en dos pasadas 0,5×2 / 0,7×2; Cosmic Clarity fuerte solo en el cielo, SyQon Prism en lineal, GraXpert si se pide; Cosmic Clarity 5 con licencia, [AI5](#ai5); gana el que más quita con < 10 % de detalle perdido; en capas débiles, el que deja ~30 % del ruido; ver [criterios](#ruido)) → `aplicarCandidato` |
| NL7 Nitidez | **`nitidezCandidatos`** (Cosmic Clarity sharpen; con licencia, Cosmic Clarity 5 0,3 / 0,5, que no sube el ruido: [AI5](#ai5)) → `aplicarCandidato` |
| NL8 Estrellas | **`estirarEstrellas`** (de la vista de estrellas; arcsinh a varios p90 y + Halo-B-Gon; `mas_pequenas` si se ven grandes; el más pequeño con `visibles_pct` 80–90 %, en todos los tipos) → `aplicarCandidato`; `medirEstrellas` (número, FWHM y excentricidad, sólo lectura) para comparar antes y después |
| NL9 Recombinación | `recombinarEstrellas` (starless + vista de estrellas, screen) |
| NL10 Exportación | `exportarFinal` (cielo 0,01–0,10; en galaxias, esquinas y bordes a ≤ 0,02 del cielo; con un cometa hasta 0,13, objetivo ~0,10: [Anexo D](D-flujos-por-tipo-objeto.md#cometas)); `recortarVista` si el usuario quiere otro encuadre (en una vista nueva) |
| Sin herramienta | L17, NL11: la ficha, con las de siempre (`guardarImagen` en el checkpoint) |

**Orden en SASpro con RGB + Hα (u OIII) inyectado** (el de la tabla del SKILL.md, con sus herramientas; un paso que no
gana a no hacer nada se salta y se dice):

1. `combinarRGB` → `resolverAstrometria` (si la RGB no la trae).
2. RGB y cada raya, por su lado: `gradienteCandidatos` → `aplicarCandidato`.
3. RGB y cada raya: `deconvolucionCandidatos` → el candidato **solo corrección** (L11).
4. RGB sola: `calibrarColorEspectral` (si falla, `calibrarColor`, avisando) (L12).
5. RGB y cada raya: `deconvolucionCandidatos(correct_only: false)` (L13).
6. `combinarCandidatos(ha, vista: <RGB>, motivo…)` con las capas **con** estrellas (mide el continuo en ellas) (L10/L16).
7. Si la combinada es ruidosa: `ruidoCandidatos` suave (L14).
8. `separarEstrellas` → `ruidoCandidatos` en la starless lineal (L15) → `guardarImagen` (checkpoint L17).
9. No lineal: `estirarCandidatos` → `fondoCandidatos` → `contrasteCandidatos` → (opcional) `ortonCandidatos` → `saturacionCandidatos` → estrellas
   (`estirarEstrellas`, `halosCandidatos` si hay estrellas muy brillantes) → `recombinarEstrellas` → `exportarFinal`.

Para el HaRGB y el HOO de Bernhard (combinación en no lineal o paleta lineal), sus recetas: [flujos de Bernhard](#flujos-bernhard).

**Siempre disponibles:** `ping`, `vistas`, `imagen`, `cabecera`, `estadisticas`, `previa` (también de un candidato y de un recorte), `verPrevia` (previas sueltas de una comparación en detalle), `registro`, `abrirImagen`, `guardarImagen`, `duplicarVista`, `activarVista`, `cerrarVista`, `deshacer`, `rehacer`, `procesoSAS`, `ayudaProceso`, `estado` (trabajos largos), `diagnosticoManchas`, `compararFinales`, `pixelMath` (PixelMath de SASpro, sólo para una operación que la guía pide y ninguna herramienta hace: nunca para sustituir un paso esencial), `listarComandos` (comandos de la SASpro abierta; `comparar: true` tras una actualización), `capturaVentana` (captura de la ventana de SASpro y sus subventanas, para ver lo que ve el usuario).

**Guardar.** Las versiones van en `.xisf` (32 bits en coma flotante) con nombre nuevo, en una carpeta nueva junto al master. Nunca sobre el master.

**SyQon Studio (`syqon-cli`).** Aparte del SyQon interno de SASpro, si SyQon Studio está instalado los `*Candidatos` añaden sus modelos gratuitos (ver [Anexo L](L-syqon.md)): DeepGradient en el gradiente, Prism en el ruido (solo lineal), Parallax Nano experimental en `deconvolucionCandidatos` y Axiom Mini con `separarEstrellas(motor: "syqon_cli")` (solo estirada). `ping` dice si está.

**Aceleración.** Cosmic Clarity, SyQon, DarkStar y aberration_ai necesitan el entorno de IA de SASpro (PyTorch; con una AMD, torch-directml). Si falta, o se instaló después de arrancar SASpro, la herramienta lo dice: hay que instalarlo en Preferencias y reiniciar SASpro.

<a id="cometas"></a>
## Cometas: dos apilados (`apilarCometa`)

Ficha: [lineal/04-preprocesado.md](../lineal/04-preprocesado.md#cometas) y [Anexo D](D-flujos-por-tipo-objeto.md#cometas). Las herramientas se cargan con `paso('cometa')`; mismos nombres y criterios que en Siril ([Anexo I](I-siril.md#cometas)). Pasada real: C/2025 A6 Lemmon (28 nov 2026).

- **`apilarCometa(carpeta)`**, sin el Stacking Suite:
  - Primero `planSolo: true`: tomas, horas, disco y tiempo, sin apilar.
  - Calibra con `master_dark` / `master_flat` si se dan y hace el debayer de RAW/OSC. Alinea por estrellas (astroalign) y dice **N de N**. Apila las estrellas (winsorized 3/3).
  - Sigue el núcleo toma a toma y lo ajusta a una recta en el tiempo (`DATE-OBS` + `EXPTIME`/2). Candidatos del cometa con varios rechazos y las estrellas fuera con máscara.
  - Abre `<nombre>_estrellas` y `<nombre>_cometa` (el recomendado: menos restos de estrellas sin perder cola), con previas con el mismo estirado, y guarda FITS en `<carpeta>/apilado_cometa`.
- Después, cada apilado por la fase lineal:
  - `gradienteCandidatos` en cada uno, revisando que el modelo no se coma la cola;
  - `resolverAstrometria` y `calibrarColorEspectral` **sólo en el de estrellas**, guardándolo antes y después de calibrar;
  - **`transferirColorCometa`**: ajuste lineal por canal (después = a·antes + b) entre el apilado de estrellas sin calibrar y calibrado, aplicado al cometa con deshacer. Se niega si R² < 0,98 salvo `forzar`.
- `quitarVerde` no se usa en la coma (el verde del C2 es real). El cometa se estira sin separar estrellas.
- Fondo y entrega: `fondoCandidatos(tipo='cometa')` deja el cielo en ~0,10 (sin Dehaze); `exportarFinal(tipo='cometa')` lo acepta hasta 0,13.
- **`combinarCometaEstrellas(cometa, estrellas)`**: estrellas del apilado de estrellas (StarX: original − starless, salvo `estrellas_solo`) sobre el cometa, sin pegarlas alrededor del núcleo. `modo` pantalla (los dos con el mismo estirado; por defecto), suma (lineal) o `pantalla_sas`. Mide la cola tapada por estrellas y los recortes.
- **`larsonSekanina`**: sólo análisis (chorros, envolturas, estructura de la cola); previas por ángulo, la vista no cambia. No es para la imagen final.

<a id="notas-tabla"></a>
## Notas de la tabla de herramientas

Lo que las filas de la tabla del arranque dicen en corto, entero (texto de las filas hasta el 3 dic 2026):

- **L6 HDR.** `componerHDR` (larga + corta, en lineal; por defecto compara la propia, vista `HDR`, con HDR Composition de SASpro 2.1.2, vista `HDR_sas`: costura, núcleo, ruido y píxeles > 1 lado a lado; el usuario elige y se cierra la otra)
- **L6 HDR (SASpro 2.2.2, 9 dic 2026).** Si HDR Composition se niega con un umbral bajo (`HDRCompositionError`), `componerHDR` reintenta una vez con el umbral que propone, **sólo si es más alto** (nunca lo baja por su cuenta), y lo dice en `reintento`; informa de los parámetros usados, píxeles saturados y apertura (r, anillo, FWHM)
- **L12 Color.** **`calibrarColorEspectral`**, obligatoria (10 dic 2026, vuelta atrás del 30 nov), en lineal y antes del ruido (el cálculo del SFCC sin ventana: Gaia DR3 local, espectros XP de la biblioteca de SASpro hasta G 11,5 y, si no bastan, el catálogo de Siril con plantilla por Teff, que no lleva el enrojecimiento; filtros de la cabecera: en una OSC, las curvas del sensor color y, si FILTER nombra uno con curva en SASP_data (Antlia Triband, ALP-T), esas; `no_cumple` con pocas estrellas o dispersión > 25 %). Sólo si falla o no cumple: `calibrarColor` (White Balance de SASpro por estrellas), y se dice en el informe. **Opcional** `calibrarColor(matriz: true)` (matriz avanzada): en nebulosas de emisión mueve Hα hacia naranja; compararla y nunca con banda estrecha. **`calibrarColor(comparar: true, filtros, sensor)`** (9 dic 2026) compara sobre copias el White Balance, la espectral propia, SPCC y SSSC de SASpro (sin ventana) y los juzga con la mitad de estrellas que la propia no usa: residuo de color de las estrellas y dominante del cielo; recomienda el menor residuo que cumple → `aplicarCandidato`. Después, el estirado va **enlazado**: el de NL1 marca `no_cumple` los estirados por canal. Todas devuelven el cielo por canal antes y después
- **L16 Continuo.** Con `combinarCandidatos` (L10) el continuo se mide dentro, en las estrellas: no hace falta otro paso. Con capas separadas (HOO, paleta): `medirContinuo` con las capas **con** estrellas → `restarContinuo` en las starless; **en galaxias** con las capas con estrellas (`tipo: "galaxia"`; `sin_estrellas: {nb, continuo}` compara los nudos HII compactos y abre la mezcla, que quita los restos; no `separarEstrellas` sobre la emisión, que se lleva los nudos). En NO lineal, la emisión en pantalla sobre el RGB: `combinarEstiradoCandidatos(paleta: <HOO sin continuo estirada>, vista: <RGB estirada>, tipo: "galaxia")` (negros recortados hasta +1 % de cielo, croma ×1 / ×1,5 / ×2). `medirContinuo` da además `k_saspro` (Continuum Subtract de SASpro 2.2.2: todas las estrellas, PSF igualada y, con astrometría y Gaia XP, sin las que tienen emisión; `k_galaxia` en galaxias) y la diferencia; `restarContinuo` acepta cualquiera de los dos y mide la resta con el otro (`comparacion_k`: negativos y emisión conservada)
- **NL5 Fondo.** `fondoCandidatos` añade el **Dehaze** de Texture Clarity a 0,2 / 0,4 / 0,6 (sólo estirada, no en cometas): baja el pedestal del cielo y sube algo el croma; mirar `contraste_objeto_x`, recortes y el color, no sólo el cielo
- **NL2 Paletas.** **`paletasCandidatos`** (capas estiradas; pasa ha, oiii, sii y hb: la Natural usa las cuatro. Con capas lineales sin estrellas, mezcla lineal normalizada para estirar una vez: [receta HOO](#flujos-bernhard)) → `aplicarCandidato`. Con sólo Hα y OIII entra la **Foraxx bicolor dinámica** (`Foraxx_bicolor`); con SII, la **Foraxx clásica dinámica** (la de PixInsight y del Perfect Palette Picker; antes del 3 dic era fija)
- **NL2 Color del OIII (opcional).** **`oiiiColorCandidatos(oiii: <OIII estirada, vista o fichero>, vista: <paleta estirada>)`** → `aplicarCandidato`. Máscara = OIII suavizado 3 px con el cielo a 0; curva anclada en el cielo de cada canal: azul +0,05/+0,10/+0,15 en la mediana de la zona de OIII y cian +0,10 (verde +0,05). Topes: cielo < 0,5 %, fuga ≤ 10 %, giro ≤ 90° y sin acabar en violeta (tono ≥ 305°), sin recortes; recomienda el mayor que cumple. En lineal se niega
- **NL2 LRGB.** **`lrgbCandidatos(l: <L estirada, vista o fichero>, vista: <RGB estirado>)`** → `aplicarCandidato`. Los dos estirados y sin estrellas (en lineal se niega). Iguala la L a la luminancia del RGB y compara perfil Rec.709, sensor de tu cámara (de la cabecera o `sensor`) e igual; fuerza 1,0/0,7; pedestal 0,05/0,10; ruido de color 0/1,5 px; saturación previa 0/0,3, y Recombine Luminance de SASpro (abre y cierra vistas temporales con la L). Mide croma de azules y rojos, ruido de color del cielo, detalle/ruido y la SNR de la L frente al RGB (con menos SNR, la L no aporta). Enseñar la galería antes de aplicar. Hα como luminancia de las afueras: `haLuminanciaCandidatos`.

## Notas de SASpro

- Las herramientas miran la versión de SASpro al ejecutarse y se adaptan (1.24 o posterior).
- El Stacking Suite se queda sin herramienta por decisión del autor (el apilado es `apilarCandidatos`). SPCC y SSSC sólo como candidatos de `calibrarColor(comparar: true)`. Halo-B-Gon sólo dentro de `estirarEstrellas` y `halosCandidatos`.
- SASpro 2.2.2 marca `STARLESS` y una línea HISTORY al quitar estrellas: `recombinarEstrellas` y `exportarFinal` las quitan de una imagen con estrellas (una starless exportada a propósito las conserva). Los espectros Gaia XP de DR4 (XPH1) se leen y se avisa de lo descartado.
- `resolverAstrometria`: una RA decimal de 24 o menos sin unidad se lee en horas; en grados, decirlo.
- Los FITS que guarda SASpro van de arriba abajo con `ROWORDER = 'TOP-DOWN'` y el WCS volteado: son coherentes. Un
  programa que no lea ROWORDER los verá volteados.


<a id="mascaras"></a>
## Máscaras en las comparaciones

Las máscaras sirven en casi todos los pasos no lineales: dejan el efecto donde hace falta y protegen el resto. En SASpro
cada comparación que la acepta (`ruidoCandidatos`, `nucleoCandidatos`, `contrasteCandidatos`, `ortonCandidatos`, `saturacionCandidatos`,
`nitidezCandidatos`, `deconvolucionCandidatos`, `halosCandidatos`, `reducirEstrellasCandidatos`, `fondoCandidatos`)
lleva tres parámetros:

- `mascara`: el nombre de una vista de máscara (de `crearMascara`, `combinarMascaras` o `ajustarMascara`) o un objeto con
  los parámetros de `crearMascara` para hacerla al vuelo, p. ej. `{"tipo": "cielo", "gamma": 1.5}`.
- `mascara_fuerza` (0–1) y `mascara_invertir`.

Cada candidato se mezcla con la imagen de partida a través de la máscara **antes** de medirlo y de guardarlo: lo que se
compara y lo que pone `aplicarCandidato` es lo mismo. El resultado trae `mascara` con su cobertura (media en el cielo, el
objeto y las estrellas) para comprobar que protege lo que debe. El estirado y el gradiente no la aceptan (en lineal deja
saltos al estirar).

Usos típicos, por tipo de efecto (no por objeto):

| Efecto | Máscara | Por qué |
|---|---|---|
| Ruido fuerte solo en el fondo | `{"tipo": "cielo"}` | el fondo admite más denoise que el objeto |
| Contraste y nitidez del objeto | `{"tipo": "objeto"}` o `luminancia` × (1 − estrellas) con `combinarMascaras(a_sin_b)` | sin realzar estrellas ni ruido del cielo |
| Saturación sin teñir el cielo | `luminancia` o `crominancia` | el color va donde ya hay señal |
| Un solo tono (OIII, polvo dorado) | `{"tipo": "color", "tono": "cian"}` | sube o baja un tono sin tocar los otros |
| Núcleo o zonas brillantes | `{"tipo": "rango", "bajo": 0.6}` | solo actúa por encima del nivel, con rampa suave |
| Halos y estrellas | `{"tipo": "estrellas", "crecer": 3}` (las brillantes crecen ×3) | cubre el halo de las grandes |
| Desde otra capa | `{"tipo": "luminancia", "fuente": "<starless o Hα>"}` | la máscara sin estrellas o donde hay Hα |

Si la vista tenía una máscara de SASpro activa (de la ventana Mask), la comparación la desactiva mientras dura y la
vuelve a poner (`aviso_mascara_sas`): los procesos de SASpro la respetarían y los candidatos no serían comparables.

<a id="ruido"></a>
**Criterios de `ruidoCandidatos`:** los de su descripción (residual_estructura, detalle_no_medible, capa débil ~30 % del ruido). En imágenes estiradas, NoiseX suele ganar a Cosmic Clarity, que pierde detalle; Cosmic Clarity en lineal se descarta solo si deja recortes. `estrellasNebulosaCandidatos` es cuestión de gusto: enseñar la previa. Una máscara de estrellas sacada de una capa de estrellas estirada cubre demasiado: `crecer` bajo o umbral más alto.

<a id="flujos-bernhard"></a>
## Flujos HaRGB y HOO con estrellas RGB (esquemas de Philippe Bernhard, 29 nov 2026)

Dos recetas para seguir **tal cual** cuando el usuario pide «flujo HaRGB» o «flujo HOO» (o «flujo de Bernhard»). Vienen
de los esquemas *Simplified processing of HaRGB images with RGB stars v2.2E* y *Complete processing of HOO images with
RGB stars – linear combination v4.1E*, hechos para otro programa; aquí cada paso lleva su herramienta de SASpro. **Sustituyen
el orden general de la guía** (como los flujos del [Anexo D](D-flujos-por-tipo-objeto.md)): no se añaden los pasos que
el esquema no tiene. Cada paso dice en qué cambia frente al orden general (*Guía:*), para poder comparar las dos rutas
con los mismos datos. Siguen valiendo los criterios de las fichas: en los `*Candidatos` se compara y se elige con
`aplicarCandidato`, y los valores son de partida. Se guarda un `.xisf` al cerrar cada rama.

**Ruta de paleta.** Con la banda estrecha ≥ 4 veces la RGB (`ruta_paso10` de `alinearMasters`), la receta HaRGB pide
`motivo: "receta HaRGB de Bernhard pedida por el usuario"` en las combinaciones y `exportarFinal(forzar: true)`. La HOO
compone una paleta: con un master RGB alineado, `paletasCandidatos` pide `forzar: true` (el usuario pidió la paleta).

### Receta 1: HaRGB con estrellas RGB (v2.2E)

Rama RGB, en lineal:

1. `combinarRGB` (R, G, B mono) si no viene ya en color.
2. `gradienteCandidatos` → `aplicarCandidato`.
3. `neutralizarFondo` (*Guía:* va dentro del color, L12, después de la deconvolución de corrección; aquí, antes).
4. `deconvolucionCandidatos` solo corrección (BXT *correct only*) → `aplicarCandidato`.
5. `resolverAstrometria` → `calibrarColorEspectral` (sin catálogo, `calibrarColor`) (*Guía:* igual: la espectral obligatoria, el balance por estrellas sólo si falla).
6. `deconvolucionCandidatos` completa → `aplicarCandidato`.
7. `separarEstrellas` → RGB starless + **estrellas RGB**, que se guardan para el final (*Guía:* se combina antes con
   la banda estrecha y se separa una sola vez).
8. `ruidoCandidatos` en la RGB starless (NXT 0,3–0,5) → `aplicarCandidato` (*Guía:* hay además una pasada suave antes de
   separar, L14; aquí no).
9. `estirarCandidatos` (GHS en el esquema; comparar con el estadístico) → `aplicarCandidato`.

Rama Hα, en lineal y por su lado:

10. `gradienteCandidatos` → `deconvolucionCandidatos` → `separarEstrellas` (sus estrellas se tiran: las estrellas son
    las RGB) → `ruidoCandidatos` (0,3–0,5; capa débil, el que deja ~30 % del ruido) → `estirarCandidatos`. No se resta
    continuo (*Guía:* L16 o la medida en estrellas de `combinarCandidatos`).

Combinación, en NO lineal (*Guía:* en lineal con `combinarCandidatos`; sin checkpoint L17 en el esquema):

11. **Hα en la RGB estirada**: `combinarEstiradoCandidatos(ha: <Hα estirado>, vista: <RGB estirada>, verde: 0,
    mezclas: [0.7, 0.85, 1.0], tipo: "nebulosa")`: R' = (1−k)·R + k·Hα → `aplicarCandidato`. En una nebulosa de
    emisión roja **sin verde**: con el G = 0,3–0,7·Hα del esquema quedó naranja parda (nebulosa sobre el cielo
    R : G : B = 1 : 0,63 : 0,32); sin verde, roja (k 1,0: nebulosa +29,5 %, ruido del cielo ×0,77, R/G ×1,29).
    `verde: 0,3–0,7` sólo si se busca el naranja del esquema a propósito. Salen dos series: Hα **con su brillo** (sólo se
    iguala el cielo; es la que sube la nebulosa) e Hα **igualado al R por p99** (apenas sube la nebulosa, sobre todo baja
    el ruido); el máximo max(R, Hα) subió la dominante del cielo (`maximo: false`). La saturación del paso 12
    no cambia el tono: si sale naranja, se arregla aquí. Opcional, HaLRGB: `haLuminanciaCandidatos` (0,2 / 0,3 / 0,4).
    En una pasada completa sin verde: la recomendada fue k 1,0 con su brillo, nebulosa +50 %, ruido
    del cielo ×1,06, R/G ×1,5, sin cian en el polvo (mirarlo a 1:1 en la zona del polvo antes de aplicar).
12. `ruidoCandidatos` (NXT suave, 0,15–0,35 en estirada) → `fondoCandidatos` → `contrasteCandidatos` →
    `saturacionCandidatos` (el *boost*).
    - Ruido: se recomendó Cosmic Clarity 0,25 ×2 (deja el 57 %, pierde el 4,5 % del detalle) y se aplicó
      **NXT 0,3 ×2** (deja el 67 %, pierde el 0 %): a 1:1 Cosmic Clarity ×2 empastaba los bordes finos.
      Si el recomendado pierde más del 2 % del detalle y un NXT suave pierde ~0 %, el NXT es el de la receta.
    - Fondo (*no está en el esquema*): con el cielo estirado en ~0,12, `exportarFinal` lo pide (0,01–0,10). Va aquí,
      antes del contraste, sobre la starless; cielo a ~0,05. `fondoCandidatos` juzga el color de
      la nebulosa sobre el cielo.
    - Saturación: en una nebulosa roja de emisión la recomendada (+2,5 con máscara) dejó el rojo plano; se eligió
      «color suave por tonos» +0,5 (+12,9 % en el objeto). Enseñar las dos.
13. Estrellas RGB: `estirarEstrellas` (Star Stretch 3–5 del esquema ≈ arcsinh p90 0,07–0,10; `mas_pequenas` si se ven
    grandes) → `aplicarCandidato`.
14. `recombinarEstrellas` (screen, factor 1; 1,5 solo si se ven apagadas) →
    `exportarFinal` (con `forzar: true` sólo por la ruta de paleta, no por el color).

### Receta 2: HOO con estrellas RGB, combinación lineal (v4.1E)

Rama RGB: pasos 1–8 de la receta 1, sin estirar (paso 9 no): la RGB solo da las estrellas y la medida del continuo.

Ramas Hα y OIII, en lineal y cada una por su lado:

1. `gradienteCandidatos` → `deconvolucionCandidatos` → `medirContinuo` **con estrellas** (Hα frente al canal R de la RGB,
   OIII frente al G) → `separarEstrellas` (estrellas fuera) → `ruidoCandidatos` (0,3–0,5).
2. `restarContinuo` en las capas starless con el factor medido (OIII con canal G); en una galaxia, con las capas con estrellas (`tipo: "galaxia"`). Si hace falta una vista mono de R o G
   de la RGB: `pixelMath`.

Mezcla HOO en lineal y un solo estirado (*Guía:* se estira cada capa y la paleta se compone estirada):

3. `paletasCandidatos(ha: <Hα lineal starless>, oiii: <OIII lineal starless>, forzar: true)`: con las capas lineales hace
   la **normalización lineal** (la idea de *NarrowbandNormalization*: el OIII al cielo del Hα y escalado a su señal,
   `normalizar: p99`, o `difusa` si el OIII débil queda corto; el factor sale en `factores_normalizacion`) y compone HOO,
   HOO suave y **HOO de Bernhard** (R = Hα, G = 0,3·Hα + 0,7·OIII, B = OIII; la recomendada) con el cielo neutro. La
   paleta queda **lineal** → `aplicarCandidato`.
4. `estirarCandidatos` **una vez** sobre la paleta (GHS) → `aplicarCandidato`.
5. `ruidoCandidatos` → `contrasteCandidatos` → `saturacionCandidatos`.
6. Estrellas RGB: `estirarEstrellas` → `recombinarEstrellas` (screen, factor 1) → `exportarFinal`.

**Narrowband Normalization.** SASpro 2.x la trae (Procesar > Narrowband Normalization: port de las fórmulas de Bill
Blanshan y Mike Cranfield, las mismas que usa el esquema). `paletasCandidatos` la añade sola como candidatos
`NBN_HOO` y `NBN_HOO_oiii` (azul y verde 0,6) en modo lineal, y `NBN_SHO` con SII; `nbn_sas` dice si está. Su modo
lineal es una ganancia con rodilla suave: si un candidato sale con `sigue_lineal: false`, estirarlo suave o elegir la
HOO de Bernhard propia. Comparar las dos en la galería.
El GHS de `estirarCandidatos` es un candidato con pivote en el cielo; el del esquema se ajusta a mano.

<a id="ai5"></a>
## Cosmic Clarity 5 (AI5)

Motor de pago de Cosmic Clarity en SASpro ≥ 2.3 (licencia de Rafael desde el 16 dic 2026). **Licencia:** uso personal y
**solo dentro de SASpro**: las herramientas llaman al comando `cosmic_clarity` del SASpro de quien tiene la licencia;
nunca se copian los modelos ni la clave al repositorio ni a otro programa, y lo que sale de AI5 no se usa para entrenar
nada. Las imágenes procesadas sí se pueden publicar y vender. Sin licencia o sin modelos los candidatos AI5 no salen
(van en `omitidos`), sin abrir ninguna ventana.

Banco del 16 dic 2026 (recortes de 700–800 px de LBN 788, IC 1805 Hα y M31, lineal y estirada; mosaicos en
`<objeto>\Pruebas\AI5_20261216\`):

| Paso | AI5 por defecto | Medido frente a lo de siempre |
|---|---|---|
| L11 solo corrección | `stellar_correct_mode: correct_only` | Como BXT *correct only*, algo más flojo (FWHM IC 1805 4,83 → 4,64; BXT → 4,48). Con BXT, BXT |
| L13 deconvolución | estelar = no estelar 0,3 y 0,5 | 0,5 estrecha las estrellas como BXT estrellas 0,3 (LBN 4,57 → 3,81; BXT 3,88), saca más detalle en el objeto (2–8 px ×1,3–1,55; BXT ×1,1–1,3) y sube el flujo de las estrellas un 8–10 % (BXT 2–6 %). Ruido ×1,00–1,03, sin anillos en estrellas brillantes. Cosmic Clarity 4 sube el ruido ×1,5–1,9 y quema núcleos |
| L15 / NL6 ruido lineal | normal 0,5, walking 0,5, frecuencias 0,5/0,5 | A igual fuerza quita lo mismo que NXT, pero se lleva más estructura media (2–8 px: IC 1805 0,83 frente a 0,91 de NXT). Walking y frecuencias 0,5 guardan más. Más de 0,6, frecuencias 1/1 o dos pasadas: plástico. *Banding* no hace nada en datos con dithering. Cosmic Clarity 4 en lineal quema píxeles |
| NL6 ruido estirada | normal 0,3 y 0,5 | 0,5 ≈ NXT 0,5 en nebulosa; en galaxias desplaza el color del cielo (M31: 0,008 a 0,5, 0,016 a 0,8; NXT 0,004) |
| NL7 nitidez | estelar = no estelar 0,3 y 0,5 | Ruido ×1,00–1,01 y sin quemados hasta 0,5 (0,9 quema 72 px en LBN); en estirada baja el brillo de las estrellas (M31 0,78 a 0,5): mejor sobre la starless |
| Polvo y donuts | a mano: `procesoSAS(cosmic_clarity, {mode: dust, ai_version: AI5, dust_strength: 1, dust_correction: divide})` | En lineal, antes del gradiente, si quedan donuts que los flats no quitaron. Donuts sintéticos de 3 % y 1,9 %: quedan 0,3 % y 0,7 %; 0,5 deja la mitad. Fuera de los donuts no cambia nada (M31 sin donuts: igual). Deja siempre una vista `<vista>_dustmap`: cerrarla |
| L15 estrellas | `separarEstrellas`: sin StarX, `auto` usa DarkStar AI5 (`motor: darkstar_ai5` lo exige; `ai5: false`, AI4) | Restos de estrellas (p90 de lo que queda en el núcleo) 1,5–3,2 % frente a StarNet 3,4–6,4 % y StarX 1,2–2,3 %; halo 0,03–0,15σ (StarNet 0,11–0,35σ, StarX 0,02–0,15σ). Toca algo más la nebulosa que StarNet o StarX (cambio medio 0,08–0,22σ frente a 0,05–0,15σ) sin perder detalle fino (×1,00) ni mover el fondo. DarkStar AI4 en lineal sube el fondo 0,2–0,4σ y cambia la nebulosa 7 veces más; SyQon Axiom Mini (estirada) suaviza: detalle fino ×0,66–0,89. 3–4 s, 1–2 s más que StarNet. Orden: StarX > DarkStar AI5 > StarNet |
| «Ambos» (sharpen + denoise) | no se usa | SASpro hace sharpen y luego denoise: en lineal sale **idéntico bit a bit** a los dos pasos por separado (LBN y M31, 0,3/0,3 y 0,5/0,5), en el mismo tiempo (5,7–7,7 s), también en IC 1805 Hα. En estirada la guía va al revés (ruido y luego nitidez): la diferencia media es < 0,1 % y el orden de la guía guarda un 1–3 % más de detalle fino. No añade nada y quita la elección por separado: mejor `deconvolucionCandidatos` y `ruidoCandidatos` |
| Superresolución | no se usa | ×2 en 2 s (256 px); estrellas un 2 % más estrechas que una bicúbica, el mismo grano; un píxel quemado en el borde. Sólo para recortes de presentación |

Tiempos por recorte de 700–800 px (RX 7900 XTX, DirectML): denoise 2,5–2,8 s (frecuencias ~5 s), sharpen ~4 s; NXT ~1 s,
BXT ~1,6 s. Lo que dice el vídeo de presentación (no medido): 0,6 en lineal y 0,7–0,8 después; estrellas 0,4–0,5
normalmente, 0,9 solo con estrellas muy malas; *banding* para sensores con bandas, *walking* sin dithering; polvo con
«divide».

## Documentación de SASpro y herramientas a mano

- **Índice de las 89 páginas de ayuda** de SASpro, agrupadas por paso, con la herramienta nuestra que hace cada una y los 4 flujos predefinidos del Workflow Assistant: [saspro-documentacion.md](../detalle/saspro-documentacion.md). `ayudaProceso(proceso, explicar: true)` lee la página y nuestra ficha; `listarComandos` da los comandos que hay de verdad en la versión instalada.
- **Fichas** de Multiscale Decomposition, Texture and Clarity, CLAHE, Selective Color, Frequency Separation, Curves, Saturation / Chroma, Hyperbolic Stretch, SCNR, Halo-B-Gon y Cosmic Clarity (números de partida, aspecto PixInsight, si se automatiza): [saspro-herramientas-manuales.md](../detalle/saspro-herramientas-manuales.md).
- **Capas de escala:** `verCapas` enseña y mide cada capa (qué es grano, qué filamento); `multiescala` aplica ganancias por capa con las estrellas protegidas. En LBN 788, 0,6/0,85/1,6/1,6/1,3 (`mlt_fuerte` en `contrasteCandidatos`) dio +35 % de estructura sin grano con el ruido × 0,64.
