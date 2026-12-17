# Paso 6: Composición HDR

[← Índice](../SKILL.md) · Anterior: [Paso 5: Alineado y recorte común](05-staralignment-crop.md) · Siguiente: [Paso 7: Extracción de canales (OSC dual band)](07-extraccion-canales.md)

**Por qué.** "En las tomas largas los núcleos de las estrellas brillantes (y núcleos de galaxias o una nebulosa brillante) se saturan y pierden color y forma; en las cortas no, y el halo es menor. Las estrellas son brillantes y no necesitan tiempo largo.". La composición HDR combina exposiciones en lineal; **no** es la compresión multiescala del rango dinámico, que actúa sobre una imagen ya estirada.

**Regla (siempre).** Con **dos o más masters del mismo objeto, filtro, cámara y encuadre y distinta exposición** (por ejemplo 60 s y 120 s de noches distintas), el orden es: **alinear → recortar (Paso 5) → HDR (este paso: `componerHDR` en SASpro; en Siril no hay herramienta: la alternativa del Control) → gradiente (Paso 9) sobre la HDR**. No se quita el gradiente a cada master por separado ni se combinan como el mismo canal. Comprobado con una galaxia grande (13 nov 2026): quitar el gradiente antes y combinar dio un master en gris y sin rango dinámico.

**Nunca se descarta un master** (17 dic 2026: un modelo midió el núcleo de M31 sin recortar, cerró el de 60 s y siguió sólo con el de 120 s; se perdieron 5 h de señal). Dos ramas, y las decide `componerHDR`, no el ojo:

- **Hay saturación** (alguna meseta en la larga: estrella de magnitud 2–3, núcleo de galaxia o nebulosa brillante): HDR, como sigue en este paso.
- **No hay saturación** (`componerHDR` responde «no hace falta HDR» y trae `siguiente`): **`unirCapas` con los dos masters RGB** (ajuste lineal canal a canal a la de mejor señal y media con pesos 1/σ² del ruido; salida RGB lineal). Ejemplo, M31 344 × 120 s + 309 × 60 s: pesos ≈ 0,69 / 0,31. El gradiente va después, sobre la unida.

No en cúmulos abiertos con una sola exposición. Con grupos de distinta exposición pensados para HDR (120 s / 30 s) la rama es siempre la primera.

**Adquisición**

- Grupos integrados por separado con los mismos parámetros, registrados sobre la misma referencia y recortados igual (ideal: el mismo preprocesado con la misma referencia).
- **Razón entre exposiciones moderada:** Tombolini, con 300 s → 30 s (10×), vio una transición visible y recomienda un escalón intermedio de 1–2 min. El 120 s / 30 s (4×) es cómodo. Si la estrella más brillante sigue saturada en 30 s, añadir un grupo de 5 s (o menos); en una nebulosa brillante se sugieren 30, 10, 5 y 1 s.

**Parámetros y diagnóstico**

| Elemento | Instrucción |
|---|---|
| Orden | Dos masters cada vez, larga y corta (con tres exposiciones, larga + media y luego + corta) |
| Trabajo | En lineal; resultado lineal, que se ve muy oscuro: verlo con `previa` |
| **Umbral** (`umbral`) | Parámetro clave: a partir de qué nivel se considera saturado (por defecto, el 85 % de la meseta medida) |
| Rampa de la máscara (`rampa`, `suavizar`, `crecer`) | Por defecto `rampa="auto"` la elige según el ruido de la corta (ver abajo): ancha si la corta escalada no mete ruido, estrecha si lo mete. `suavizar` es el ancho de la bajada; `crecer` a mano deja la máscara de antes. Transición visible con la estrecha = añadir un escalón intermedio antes que ensanchar |
| OSC | Los canales se saturan a distinto nivel: sustituir en cuanto se satura **cualquier** canal; bajar el umbral para evitar anillos de color |
| Gradientes | Se corrigen **después**, sobre la HDR (Paso 9). Sólo si un master tiene un gradiente muy distinto de los otros (otra luna, otra contaminación) y la HDR muestra el escalón de fondo, se le quita antes a ese master, y se dice por qué |
| Máscara | Conservar la primera máscara (zonas sustituidas): sirve para proteger o tratar núcleos |

**Caso medido (nebulosa de emisión y reflexión).** Masters de 120 s y 30 s. **Los masters no saturan a 1**: el verde de 120 s se quedaba en 0,89–0,92 y R/B en 0,93–0,96; medir la meseta por canal y poner el umbral por debajo (**se usó 0,80, suavizado 7, crecimiento 1**). La salida queda reescalada (HDR ≈ 0,275 × M120, sin pedestal): normal, es lineal. La razón 120/30 en estrellas fue 3,66–3,93, pero en las alas de la estrella brillante ≈ 4,1, lo que dejó un escalón del −6 % a 28 px dentro del núcleo saturado: invisible tras estirar, pero comprobarlo con el perfil HDR/M120 y HDR/M30.

**Cómo hacerlo:** en Siril, [Anexo I](../anexos/I-siril.md); en SASpro, [Anexo K](../anexos/K-saspro.md).



**Control.** Perfil de la relación HDR/M120 y HDR/M30 en la estrella brillante (sin escalones); bordes de la sustitución revisados al 100 % en estrellas y núcleos; sin anillos de color en OSC. Alternativa propia si la composición no convence: medir la razón de flujo larga/corta en estrellas no saturadas y mezclar con una máscara de saturación dilatada y suavizada, comprobando que no queda escalón ni anillo.

**Dos composiciones, el usuario elige (SASpro 2.1.2, 1 dic 2026; reglas completas y medidas de M31, B33 e IC 63 en el [detalle](../detalle/lineal-06-hdr.md#comparacion)).** `componerHDR` hace por defecto la propia (razón de flujo por canal en estrellas no saturadas, apertura 3 × FWHM; escala de la corta) y la de **HDR Composition** de SASpro (ajuste lineal robusto por canal; escala de la larga), con el mismo umbral, crecimiento y suavizado, y mide en las dos la costura, el desvío del núcleo saturado frente a la corta, la meseta, el ruido del cielo y los píxeles > 1.

- **Fallo grave:** > 0,01 % de píxeles sobre 1, núcleo saturado > 10 % lejos de la corta, costura en el borde de la máscara > 5 % u orden larga/corta al revés. Si sólo falla una, gana la otra; si fallan las dos, la propia, y revisar parámetros o la corta.
- **Sin fallos:** SASpro pierde con 1 punto más de costura (anillo común de 2–8 px alrededor de las estrellas saturadas, cielo restado; sólo píxeles con la corta > 30 × su ruido), 2 más de meseta o 2 más de desvío; gana si mejora en algo sin perder en nada; si no, la propia. Las alas de la larga traen luz a 2–8 px: esa costura nunca es cero.
- Medido: gana la propia en M31 y B33 y la dev de SASpro en IC 63; la 2.1.2 instalada falla en la escala con masters de noches distintas (cuando salga el arreglo, la de SASpro puede pasar a ser la de defecto).
- **Rampa `auto`:** r = ruido del cielo de la corta escalada / el de la larga (paso alto, peor canal). r ≤ 1,3 → **ancha** (crecer ≈ 6 FWHM); si no, **estrecha** (crecer 3). La ancha esconde la costura pero mete el ruido de la corta en el halo (en B33 lo doblaba): es un compromiso. Con la estrecha y costura > 5 %, `rampa.aviso` propone px intermedios (`rampa=6`…); `crecer` a mano deja la máscara de antes.
- **Razón por canal** (mono y rueda, noches distintas): con una sola razón la costura llegaba a ±17 % en un canal; con < 20 estrellas, la de luminancia. Se da la costura del peor canal.
- Estrellas de halo grande (anillos de color de la corta): la costura cae en el halo y se ve como un aro de color; sacar las estrellas de la larga o tratar el halo aparte (`halosCandidatos`).
- La propia da al núcleo el color de la corta. Ver las dos a 1:1 **con el mismo estirado** en el núcleo y en la costura; seguir con una y cerrar la otra.

**De dónde salen las estrellas después** (orden de preferencia): (1) capa de estrellas de la **HDR** (larga + corta); (2) capa de estrellas de la **RGB corta** sola (más limpia y con menos halo, pero pierde las más débiles: comprobar el recuento); (3) RGB larga sólo si no hay corta. **Nunca de L, Hα ni banda estrecha.** Si se usa la corta sola: calibrarla igual que la larga (calibración de color, deconvolución de corrección y completa) y escalarla a la larga por la razón de flujo medida en estrellas no saturadas antes de combinar en lineal, o estirarla aparte y recombinar en screen. La nebulosa (starless) sale de la larga o de la HDR, que tienen la SNR.

**HDR sólo en el núcleo (`hdr_core_blend`, NOVA).** "Cuando sólo una zona pequeña (0,3–3 % del campo) necesita compresión, aplicar la compresión HDR multiescala y mezclarla sólo bajo una máscara de luminancia del núcleo suavizada (**umbral ~0,72 nebulosas / 0,80 galaxias, σ 6 px, difuminado 20 px**). En nebulosas brillantes y galaxias grandes el HDR global hacía legible el núcleo pero apagaba la señal débil del resto. Revisar el borde de la máscara (escalones, halos, costuras de color). No en cúmulos. El color de un núcleo blanco rellenado con el de alrededor es una reconstrucción, no color medido."

**Núcleos saturados que quedan.** Lo mejor es una HDR con tomas cortas. Si aun así queda alguno, rellenarlo con la continuación de su ley de potencias medida (Paso 8 no lineal), nunca con un disco plano.
