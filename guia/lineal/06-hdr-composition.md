# Paso 6: Composición HDR

[← Índice](../SKILL.md) · Anterior: [Paso 5: Alineado y recorte común](05-staralignment-crop.md) · Siguiente: [Paso 7: Extracción de canales (OSC dual band)](07-extraccion-canales.md)

**Por qué.** "En las tomas largas los núcleos de las estrellas brillantes (y núcleos de galaxias o una nebulosa brillante) se saturan y pierden color y forma; en las cortas no, y el halo es menor. Las estrellas son brillantes y no necesitan tiempo largo.". La composición HDR combina exposiciones en lineal; **no** es la compresión multiescala del rango dinámico, que actúa sobre una imagen ya estirada.

**Regla (siempre).** Con **varios masters RGB del mismo objeto y distinta exposición** (por ejemplo 60 s y 120 s de noches distintas), el orden es: **alinear → recortar (Paso 5) → HDR (este paso: `componerHDR` en SASpro; en Siril no hay herramienta: la alternativa del Control) → gradiente (Paso 9) sobre la HDR**. No se quita el gradiente a cada master por separado ni se combinan como el mismo canal. Comprobado con una galaxia grande (13 nov 2026): quitar el gradiente antes y combinar dio un master en gris y sin rango dinámico.

**Cuándo aplica.** Cuando la estrella más brillante del campo (una estrella de magnitud 2–3, el núcleo de una nebulosa brillante) sigue saturada en la exposición corta, o cuando hay grupos de distinta exposición (120 s / 30 s). No en cúmulos ni cuando no hay saturación que recuperar.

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

**Dos composiciones, el usuario elige (SASpro 2.1.2, 1 dic 2026).** `componerHDR` hace por defecto la propia (razón de flujo en estrellas no saturadas y cielo por canal; escala de la corta) y la de **HDR Composition** de SASpro (ajuste lineal robusto por canal larga ≈ a·corta + b en lo no saturado, máscara que crece hacia fuera; escala de la larga y, si el pico recuperado pasa de 1, dividido por él), con el mismo umbral, crecimiento y suavizado (sin umbral, la de SASpro usa su 0,8, o la meseta medida si queda por debajo). Mide en las dos la **costura** en el borde de la máscara, cuánto se aparta el núcleo saturado de la corta, la meseta que queda, el ruido del cielo en la escala de la corta y los píxeles > 1. Regla del recomendado: fallo grave de una composición si tiene > 0,01 % de píxeles sobre 1, el núcleo saturado se aparta > 10 % de la corta (no lo recupera), costura > 5 % o el orden larga/corta al revés; si sólo falla una, gana la otra (si fallan las dos, queda la propia y hay que revisar parámetros o la corta). Si ninguna falla, SASpro pierde con 1 punto más de costura, 2 más de meseta o 2 más de desvío, gana si mejora en algo de eso sin perder en nada, y si no son equivalentes y queda la propia. Pasada final (1 dic 2026, commits 211cfba, 2a8169c, 3a7d0ee, a1487ca). **Razón** en estrellas no saturadas con apertura de **3 × FWHM**: la fija de 4 px se quedaba un 5–10 % corta (IC 63: 3,62 / 3,68 / 3,52). **Tres medidas de costura:** (1) en el borde de la máscara, > 5 % = fallo grave; (2) en un anillo común de 2–8 px alrededor de las estrellas saturadas, con el cielo restado, la que se usa para comparar las dos (> 1 punto de diferencia decide); (3) anillo de 16–64 px, sólo informativo. Sólo cuentan los píxeles donde la corta pasa de 30 × su ruido. Ojo: las alas de la larga traen un +40–80 % de luz a 2–8 px de las estrellas saturadas, así que la costura del anillo nunca es cero.

| Objeto (costura en el borde de la máscara) | Propia | SASpro 2.1.2 | SASpro dev (aec8cd0) | Recomendado |
|---|---|---|---|---|
| M31 OSC 120/60 s | 1,02 % | 8,91 % | 7,54 % | propia |
| B33 A | 0,7 % | 15,4 % | 11,1 % | propia |
| B33 B | — | — | — | empate propia–dev |
| IC 63 OSC 120/30 s | 0,66 % | 7,53 % | 4,12 % (1/7: 2,85 %) | dev |

La 2.1.2 instalada falla en la escala con masters de noches distintas (B33: −11 / −25 %); cuando salga la versión con el arreglo de dev, `componerHDR` puede pasar a usar la de SASpro por defecto.

**Rampa según el ruido de la corta (`rampa="auto"`, 1 dic 2026, con Frank).** Una rampa ancha esconde la costura pero mete la corta escalada en el halo de las estrellas, y la corta escalada es más ruidosa en la proporción r = ruido del cielo (paso alto: imagen − mediana 5×5, MAD) de la corta × su escala / el de la larga, peor canal. `componerHDR` mide r y la FWHM de la larga: con **r ≤ 1,3** usa la **ancha** (crecer ≈ 6 FWHM, bajada en `suavizar` px), si no la **estrecha** (crecer 3, bajada en `suavizar` px), en la propia y en la de SASpro. Medido (costura en el borde de la máscara R/G/B; ruido = media 4–32 px del resultado / la larga, peor canal):

| Objeto | r | FWHM larga | Rampa | Propia: costura · ruido · s | SASpro dev 994e2b2: costura · ruido · s |
|---|---|---|---|---|---|
| M31 OSC 120/60 s | 0,93 | 2,76 | ancha (17 px) | 1,6/0,9/0,8 % · 0,82 · 27 s | 0,55/0,24/0,20 % · 0,82 · 5,6 s |
| B33 A 60/30 s | 2,04 | 2,26 | estrecha (3 px) | 12,1/4,8/−1,8 % · 1,11 · 23 s | 11,0/5,8/−1,0 % · 1,00 · 3,9 s |
| IC 63 OSC 120/30 s | 3,51 | 4,58 | estrecha (3 px) | −1,1/−0,7/6,5 % · 1,00 · 98 s | −1,9/−0,7/5,1 % · 1,00 · 17 s |

Con la ancha en B33 la costura bajaba al 0,2–0,6 % pero el ruido junto a las estrellas se doblaba (1,95–2,03): es un compromiso. Propia en B33: 3 px 12 % y ruido ×1,1; 6 px 7,5 % y ×1,2; 13 px 1,3 % y ×1,9 (con toda la rampa en 2 FWHM, 1 + 4 px, la costura subía al 18,9 %). Si con la estrecha la costura del borde pasa del 5 %, `rampa.aviso` lo dice y propone un número de px intermedio (`rampa=6`…); mirar las dos a 1:1. `crecer` dado a mano deja la máscara de antes.

**Perfil L/(k·S) junto a los núcleos recortados (IC 63).** Ni joroba azul a 10–20 px ni crecimiento con el brillo de la estrella (no es un reflejo de filtro): B va ~5 % sobre G de 2 a 30 px. El anillo de colores de γ Cas es de la corta (una tanda, un ángulo de rotador: anillos de +3–8 % a 390–700 px con saltos de color de ±6–8 %); en la larga (3 noches, rotador 0° y 196°) quedan emborronados. La costura de la HDR cae dentro de ese halo y se ve como un aro de color: con estrellas de halo grande, mejor sacar las estrellas de la larga o tratar el halo aparte (`halosCandidatos`).

La propia: color del núcleo igual al de la corta; con ella da igual combinar el RGB antes o hacer el HDR por canal. **Razón por canal:** con mono y rueda, la larga y la corta de cada filtro pueden ser de noches distintas (B33: R 1,83, G 2,64, B 2,23 frente a 2,25 en luminancia); con una sola razón la costura llegaba a ±17 % en un canal. `componerHDR` mide la razón de cada canal en estrellas (con < 20, la de luminancia) y da la costura del peor canal. Fallos ya corregidos: la máscara no llegaba a 1 en núcleos de estrella pequeños (M31: desvío 25,5 %). Ver las dos a 1:1 **con el mismo estirado** en el núcleo y en la costura antes de elegir; seguir con una y cerrar la otra.

**De dónde salen las estrellas después** (orden de preferencia): (1) capa de estrellas de la **HDR** (larga + corta); (2) capa de estrellas de la **RGB corta** sola (más limpia y con menos halo, pero pierde las más débiles: comprobar el recuento); (3) RGB larga sólo si no hay corta. **Nunca de L, Hα ni banda estrecha.** Si se usa la corta sola: calibrarla igual que la larga (calibración de color, deconvolución de corrección y completa) y escalarla a la larga por la razón de flujo medida en estrellas no saturadas antes de combinar en lineal, o estirarla aparte y recombinar en screen. La nebulosa (starless) sale de la larga o de la HDR, que tienen la SNR.

**HDR sólo en el núcleo (`hdr_core_blend`, NOVA).** "Cuando sólo una zona pequeña (0,3–3 % del campo) necesita compresión, aplicar la compresión HDR multiescala y mezclarla sólo bajo una máscara de luminancia del núcleo suavizada (**umbral ~0,72 nebulosas / 0,80 galaxias, σ 6 px, difuminado 20 px**). En nebulosas brillantes y galaxias grandes el HDR global hacía legible el núcleo pero apagaba la señal débil del resto. Revisar el borde de la máscara (escalones, halos, costuras de color). No en cúmulos. El color de un núcleo blanco rellenado con el de alrededor es una reconstrucción, no color medido."

**Núcleos saturados que quedan.** Lo mejor es una HDR con tomas cortas. Si aun así queda alguno, rellenarlo con la continuación de su ley de potencias medida (Paso 8 no lineal), nunca con un disco plano.
