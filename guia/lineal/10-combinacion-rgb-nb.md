# Paso 10: Combinación RGB / NB

[← Índice](../SKILL.md) · Anterior: [Paso 9: Corrección de Gradiente](09-correccion-gradiente.md) · Siguiente: [Paso 11: BlurX correct only](11-bxt-correct-only.md)

**Cuándo se ejecuta: la inyección en la RGB va después del Paso 16, aunque se numere 10.** Hα u OIII sumados antes de la calibración sesgan los factores de color y dejan el cielo teñido (azul o rojo) al estirar, y la inyección pide la RGB y la raya **sin estrellas** y la raya **sin continuo**. Hay dos partes:

1. **Juntar masters en su sitio** (tras el gradiente, antes del 11): dos masters del mismo canal (pesos 1/σ²) y R, G y B mono en una RGB. Nada de inyectar todavía.
2. **Inyectar Hα/OIII en la RGB, tras el Paso 16.** Secuencia de llamadas con RGB + dual band: alinear (5) → desmezclar (7) → astrometría (8) → gradiente de cada capa (9) → deconvolución de corrección de la RGB (11) → color de la RGB sola (12) → deconvolución completa (13) de la RGB y de cada raya → medir k del continuo con la RGB y la raya **todavía con estrellas** (16, medida) → separar estrellas de la RGB y de cada raya, con su reducción de ruido (15) → restar el continuo a cada raya sin estrellas (16, resta; el OIII con el G) → **inyectar (10)** sobre la starless de la RGB con el Hα sin continuo → checkpoint (17). La cadena de la raya (gradiente → deconvolución → separación de estrellas → ruido) ya incluye su deconvolución: la combinada no vuelve al 13. **Con `combinarCandidatos` (Siril y SASpro)** la medida de k, la resta del continuo y la exclusión de estrellas van dentro de la herramienta: se llama con la RGB calibrada y la raya **con** estrellas, antes del Paso 15; la secuencia manual de arriba (16 aparte) queda para la ruta de paleta.

Cada programa da su secuencia exacta en su anexo. Con la **ruta de paleta** (abajo) no se inyecta: el Paso 10 sólo junta masters.

**Por qué.** Combinar es decidir **qué canal aporta qué**: el color natural y las estrellas vienen de la banda ancha; el detalle y la emisión, de la banda estrecha. Hacerlo mal (Hα sin restar continuo, o mezclado antes de calibrar) produce el síntoma clásico: fondo rojo y regiones HII "pegadas" por diferencia de textura.

**Cuándo aplica.** Sólo cuando hay **masters separados que juntar**:
- Mono: L, R, G, B por separado (LRGB), o Hα, OIII, SII, Hβ.
- Banda estrecha + RGB de banda ancha, aunque sea OSC: p. ej. RGB sin filtro + Hα/OIII extraídos del dual band (Paso 7). Con dual band OSC, el exceso de Hα sobre el R aporta poco (nebulosa dual band: el R cambió un 0,6 %). Por eso en nebulosas se suma la señal del Hα (abajo). Antes de combinar, comprobar que la «RGB» es de verdad el master de banda ancha y no el dual band: si las estrellas guardan con el Hα la misma proporción que la nebulosa, es el propio dual band.
- Dos masters del mismo canal (Hα de la mono + Hα del dual band).

**Inyectar o paleta.** La inyección en el RGB sirve cuando el RGB es el grueso de los datos (galaxias, nebulosas mixtas con buena banda ancha). En una **nebulosa de emisión con mucha más banda estrecha que RGB** (p. ej. 20 h de dual band frente a 26 min de RGB) la nebulosa sale de las capas de banda estrecha como **paleta** (Natural, HOO, SHO, Foraxx, Paso 2 no lineal) y el RGB sólo aporta las estrellas: inyectada en un RGB corto quedó rojiza, apagada y sin el turquesa del OIII (SASpro con Qwen, 14 nov 2026). En ese caso no se combina aquí: cada capa sigue sola (gradiente, estrellas fuera, ruido, estirado) y el RGB pasa por su color y su separación de estrellas. **Umbral:** banda estrecha ≥ 4 veces el tiempo de la RGB = ruta de paleta. `alinearMasters` mide los tiempos (`ruta_paso10`) y `combinarCandidatos` se niega en nebulosas con esa proporción, salvo que se diga por qué (nebulosa de emisión y reflexión, o el usuario pide color RGB).

**No aplica** con una sola OSC sin filtro (p. ej. galaxia grande), ni con sólo dual band: la paleta HOO/SHO se monta en el Paso 2 no lineal. Si no aplica, decirlo y pasar al Paso 11 sin pedir ninguna llamada. Si sólo falta la inyección, pasar al 11 y volver aquí tras el 16.

**Regla previa.** "Antes de procesar: alinear todos los stacks entre sí y recortar bordes negros a la misma dimensión" (flujo OSC5 de astro-photographie). Si los canales vienen de cámaras o noches distintas, **normalizar antes de combinar**: cada noche y cámara cambia fondo, transparencia y FWHM: normalización local o ajuste lineal antes de combinar, ponderar por calidad, flats por configuración, no mezclar filtros ni material incompatible en una integración.

**Qué aporta cada cámara**

| Fuente | Aporta | Uso preferente |
|---|---|---|
| Mono | Todo el sensor en cada filtro: más SNR y resolución por canal | Detalle (L) y banda estrecha |
| OSC sin filtro | Color natural de estrellas y continuo (polvo, reflexión, galaxias), calibración de color sencilla | Color y estrellas (tomas cortas + HDR) |
| OSC dual band | Hα/OIII con menos SNR y resolución (¼ o ½ de los píxeles por raya) | Sumar tiempo a la banda estrecha de la mono, o cuando falta ese filtro |

Nunca mezclar subs de cámaras distintas en una integración: cada cámara y filtro da su propio master. La astrometría de cada master (RGB y banda estrecha) se resuelve en el Paso 8.

**Combinar dos masters del mismo canal** (p. ej. Hα mono + Hα de dual band)

- Registrar, **ajuste lineal del peor al mejor** (mismo nivel de fondo y escala de señal) y combinar en lineal pesando por ruido: `w ∝ 1/σ²` (integración de los dos masters sin rechazo con pesos por ruido, o una suma pesada con los pesos medidos).
- Avisar si el ruido apenas baja (< 2 %) o si las estrellas empeoran más de un 10 %. En una nebulosa dual band, Hα de 24 frente a 122 subs: pesos 0,05 / 0,95 y ruido −2,4 %, lo que predice 1/σ² con esa diferencia de ruido.
- "Si un master tiene peor FWHM, añadirlo sólo si su SNR compensa: comparar el resultado con el mejor master solo al 100 %. Si empeora la nitidez, usarlo sólo para la señal difusa de gran escala (máscara o separación por escalas)."

**Hα de la mono con RGB (lineal)**

- Primero decidir **si el Hα aporta de verdad**: "no integrarlo es un resultado válido" (aescaffre). ¿Añade estructura real?, ¿al color, a la luminancia o a ambos?, ¿global o por regiones?, ¿su ruido y textura casan con los de la banda ancha?
- Cadena del Hα: "Hα → Gradient → BXT → SXT → NXT". Después **ajuste lineal con R como referencia** y **sustracción de continuo con R** (k medido con las dos capas aún con estrellas; resta sobre las dos sin estrellas, con la RGB ya calibrada) → Hα CS (Paso 16), y sólo entonces la inyección.
- Rojo enriquecido: `R' = (1−α)·R + α·Hα`, **α ≈ 0,2–0,6** (galaxias bajo, nebulosas de emisión más alto; objetos mixtos con máscara). Recetas de Bernhard: [Anexo K](../anexos/K-saspro.md).
- Valores de aescaffre (inyección condicional en R sobre starless, Hα estirado a mediana ~0,15): "galaxias fuerza 0,25 con límite de brillo 0,25 + luminancia 0,15; nebulosas de emisión 0,30–0,60".
- Luminancia enriquecida: `L_Hα = L + k·Hα`, empezar con k = 0,1–0,3 y subir poco a poco.
- **La inyección de Hα siempre a través de máscara** de luminancia/nebulosa (clipLow 0,04–0,08): "sin máscara el fondo se vuelve rojo". La máscara se refiere al cielo (celdas más oscuras), no a la mediana: en nebulosas que llenan el campo, la mediana ya es nebulosa.
- En **galaxias, modo suma**: `R' = R + α·M·max(0, Hα − R)` con α 0,3, que añade sólo la emisión que el R no tiene. En **nebulosas que llenan el campo, modo señal**: `R' = R + α·M·max(0, Hα − cielo)` con α 0,6. Con el Hα ajustado a la nebulosa, el exceso sobre el R es ≈ 0 y la nebulosa no sube (RGB + dual band: 3,9 ruidos sobre el cielo con la suma). El exceso puro, con la escala del continuo (las estrellas), es unas 10–15 veces la nebulosa del RGB y la tapa. Por eso conviene un tope: ×1 como mucho duplica la nebulosa.
- **Emisión en pantalla sobre el RGB estirado** (vídeo de Seti Astro de M31, 3 dic 2026): la HOO (o el Hα) sin continuo, sin estrellas y estirada se pone en modo pantalla, `1 − (1 − RGB)(1 − capa)`. Su fondo (~0,1) aclara todo el cielo (en una prueba, +89 %), así que antes se **recortan los negros de la capa** hasta que el cielo sube como mucho un 1 %, y como el screen lava el color se **sube el croma** de la capa (×1,5–×2; cada croma con su negro). Una paleta saturada vale aquí: en pantalla sólo suma luz donde hay emisión. Vigilar el tono de la galaxia (en el vídeo, Foraxx la volvía naranja-amarilla). `combinarEstiradoCandidatos` con `paleta` (o `ha` y `oiii`) lo compara: [Anexo K](../anexos/K-saspro.md), [Anexo I](../anexos/I-siril.md).
- **OIII con RGB** (nebulosas): igual que el Hα, en **verde y azul a partes iguales** (como HOO; el OIII de 501 nm es turquesa) y con su propia máscara. Con la mitad en el verde, sobre un Hα fuerte sale lavanda. La fórmula clásica `R' = (1 − α·M)·R + α·M·Hα`, con el Hα ajustado globalmente, en una nebulosa dual band **apagó el rojo de la nebulosa**, que quedó grisácea: el Hα ajustado es más bajo que el R en buena parte de la emisión.
- Medir la dominante del cielo antes y después (aviso si enrojece más de un 3 %), el % del campo bajo la máscara y cuánto sube el R donde más cambia (percentil 95). En una nebulosa dual band (Hα del dual band con la RGB sin filtro): máscara sobre el 60 % del campo, cielo +0,8 %; en el 5 % de la nebulosa donde más cambia, el R sube un 1,6 % en lineal, visible tras estirar.

**Errores típicos** (lista literal): "inyección excesiva (imagen roja artificial, estrellas rojas), desalineación o muestreo distinto entre capas, combinar antes de calibrar color, olvidar máscaras en estrellas y núcleos, bordes de máscara visibles. Comparar siempre con la RGB sola."

**HOO / SHO de la mono con estrellas RGB** (si hay banda estrecha): "cada canal Gradient → BXT → SXT → NXT". El continuo se resta con la RGB starless calibrada: **R sobre Hα, R sobre SII, G sobre OIII**; "OIII nunca con B si se quiere evitar Hβ". Estrellas siempre de la RGB (preferentemente la corta/HDR); "nunca de L ni de Hα/banda estrecha: tienen otra PSF y otro tamaño y dan estrellas hinchadas o de color de paleta".

**Cómo hacerlo:** en Siril, [Anexo I](../anexos/I-siril.md); en SASpro, [Anexo K](../anexos/K-saspro.md).

**Control.** Comparar la combinación con la RGB sola al 100 % en una zona de Hα y en el fondo: sin dominante roja en el cielo, sin textura distinta entre la nebulosa y la banda ancha, sin bordes de máscara. El fondo de la combinación debe seguir neutro (medir medianas R/G/B en un ROI de cielo). Comprobar que la máscara existe y está puesta: un proceso aplicado con una máscara que no existe actúa sin máscara.
