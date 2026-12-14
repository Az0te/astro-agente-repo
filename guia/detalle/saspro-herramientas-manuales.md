# SASpro: fichas de herramientas de detalle y color

[← Anexo K](../anexos/K-saspro.md) · [Documentación de SASpro](saspro-documentacion.md) · [Índice](../SKILL.md)

Fichas para explicar al usuario cinco herramientas de SASpro que se usan sobre todo a mano: qué hacen, cuándo, con qué números empezar, cómo acercarse al aspecto de PixInsight (textura suave y contraste fuerte, como el IC 1396 de referencia) y si el agente puede hacerlo solo. `ayudaProceso(proceso=<id>, explicar=true)` devuelve la sección de cada una junto a la página oficial. Valores de las páginas de SASpro 2.2.3 y medidas propias del 14 dic 2026 (recorte de 1400 px de LBN 788, LRGB starless estirada).

## multiscale_decomp

**Qué es.** Multiscale Decomposition parte la imagen en capas de detalle por tamaño y un residuo. Usa una pirámide gaussiana: la capa 1 es la imagen menos su desenfoque de σ 1, la capa 2 lo que se pierde de σ 1 a σ 2, y así doblando. Con σ base 1, la capa 1 recoge estructuras de 1–2 px, la 2 de 2–4 px, la 3 de 4–8 px, la 4 de 8–16 px y la 5 de 16–32 px. El residuo es el fondo y las formas grandes. Al sumar todo vuelve la imagen exacta, así que tocar una capa sólo cambia ese tamaño. Es lo más parecido en SASpro a MultiscaleLinearTransform (MLT) y MultiscaleMedianTransform de PixInsight.

**Cuándo.** En no lineal, sobre la starless estirada, antes de saturar (paso de contraste local, [05-boost](../no-lineal/05-boost.md)). Con estrellas, sólo con una máscara que las proteja: si no, salen anillos.

**Controles.** Por capa:
- **Gain**: 1 = igual, < 1 suaviza, > 1 realza.
- **Thr (σ)** y **Amt**: umbral suave en múltiplos del ruido de esa capa, medido por MAD.
- **NR**: reducción de ruido por escala, 0–1.

Globales:
- **Layers**: 1–10, 4 por defecto.
- **Base sigma**: 0,3–5, 1 por defecto.
- **Mode**: μ–σ o Linear (sólo ganancias).

**Valores de partida** (página oficial):
- Cielo profundo: σ 1 y 5 capas.
  - Capa 1: Gain 1, Thr 2 con Amt 0,8, NR 0,3.
  - Capa 2: Gain 1,15, Thr 1,5 con Amt 0,6, NR 0,2.
  - Capas 3–4: Gain 1,3–1,6.
  - Capa 5: Gain 1.
- Sólo ruido: NR 0,25–0,45 en las capas 1–2 y 0,15 en la 3, con todas las ganancias a 1.

**Aspecto PixInsight (medido).** Bajar las capas finas y subir las medias da la textura suave con relieve. Medidas en LBN 788:

| Ganancias capas 1–5 | Estructura sin grano | Ruido del cielo | Suavidad (antes 1,09) |
|---|---|---|---|
| 0,6 / 0,85 / 1,25 / 1,25 / 1,1 (`mlt_suave`) | +12 % | × 0,63 | 1,76 |
| **0,6 / 0,85 / 1,6 / 1,6 / 1,3 (`mlt_fuerte`)** | **+35 %** | **× 0,64** | **1,78** |
| 0,7 / 0,9 / 1,8 / 1,7 / 1,3 | +44 % | × 0,73 | 1,54 |
| 1 / 1 / 1,25 / 1,25 / 1,1 (sólo realce) | +16 % | × 1,00 | 1,10 |
| 0,5 / 0,8 / 1 / 1 / 1 (sólo suavizar) | −4 % | × 0,54 | 2,06 |

La mejor relación fue `mlt_fuerte`: un 35 % más de estructura con el ruido a dos tercios y sin recortes. Si se quiere más relieve y se acepta algo más de grano, 0,7/0,9/1,8/1,7/1,3.

Antes de elegir, `verCapas` dice qué hay en cada capa. En LBN 788, las capas 1–3 dieron una señal/ruido de 1,0, 1,5 y 1,9 (grano), y las capas 4–5 de 4,1 y 14 (filamentos y nubes). Por eso se bajan las 1–2 y se suben las 3–5.

**Ojo.** `contraste_ganado_pct` cuenta el grano como contraste, así que un realce que además suaviza sale negativo ahí: −22 % en `mlt_fuerte`. La medida justa es `estructura_ganada_pct`. Con ganancias > 1,5 en las capas 4–5, mira los bordes de las nebulosas brillantes por si aparecen halos oscuros.

**¿Automatizable?** Sí:
- `verCapas` hace una lámina y mide cada capa.
- `multiescala(ganancias, suavizado, proteger_estrellas)` aplica con deshacer.
- `contrasteCandidatos` compara `mlt_suave` y `mlt_fuerte` con CLAHE, ondículas y Texture Clarity.

La ventana de SASpro no es un comando: el agente usa la misma descomposición (`multiscale_decompose`) por dentro.

## texture_clarity

**Qué es.** Texture and Clarity hace cuatro pasadas sobre la luminancia, manteniendo el color. Van en este orden:
1. **Texture**: diferencia de gaussianas σ y 2σ, para el detalle fino.
2. **Unsharp Mask**: con un umbral que no afila el ruido.
3. **Clarity**: contraste local con filtro bilateral, que no hace halos en los bordes, y una máscara de medios tonos.
4. **Dehaze**: resta el velo.

**Cuándo.** En no lineal, sobre la starless, al final del contraste local o como último toque. Va después de multiescala o CLAHE, no en lugar de ellos.

**Valores de partida** (página oficial):
- Texture: 0,3–0,6 con radio 1–2. Por encima de 0,7 sube el ruido. Valores negativos suavizan esa banda.
- USM: 0,5–1 con radio 2–4. El umbral va justo por encima del ruido del fondo, 0,003–0,010 en un apilado. Por encima de 1,5 aparecen anillos en las estrellas.
- Clarity: 0,3–0,5 con radio 2–4 y medios tonos 1. Bajar los medios tonos hacia 0 lo aplica en todas partes.
- Dehaze: 0–1, apagado por defecto.

**Aspecto PixInsight.** Clarity 0,25–0,35 con radio 3 da relieve sin halos. Para la textura suave, Texture en negativo (−0,2 a −0,3, radio 1) baja el grano fino sin tocar las formas. En LBN 788, Clarity 0,25 sola dio +3 % de estructura con el ruido × 1,04: poca cosa en polvo débil. Rinde más en nebulosas de emisión con bordes.

**¿Automatizable?** Sí. `contrasteCandidatos` compara `claridad_suave` (0,25), `claridad_media` (0,5) y `textura` (0,3, radio 1). `procesoSAS("texture_clarity", {...})` aplica cualquier combinación de `texture_amount`, `texture_radius`, `unsharp_amount`, `unsharp_radius`, `unsharp_threshold`, `clarity_amount`, `clarity_radius` y `mask_strength`, con deshacer.

## clahe

**Qué es.** CLAHE ecualiza el histograma por zonas (teselas) con un tope, el *clip limit*, que evita disparar el ruido en zonas planas. Saca la textura del polvo y separa los filamentos del fondo. Trabaja en la luminancia (L* de Lab).

**Cuándo.** En no lineal, sobre la starless, en el paso de contraste local. Con poca señal levanta el fondo y el grano: mejor con una máscara de luminancia o con poca mezcla.

**Valores de partida** (página oficial; por defecto clip 2, tesela 128 px, mezcla 100 %):
- **Clip**:
  - 0,1–1: efecto suave, seguro con ruido.
  - 2: visible.
  - Más de 2,5: sólo con datos limpios.
- **Tesela**:
  - 16–64 px: microcontraste, con riesgo de ruido.
  - 128 px: uso normal.
  - 256–1024 px: casi global.
- **Mezcla**: 50–80 % si el carácter gusta pero sobra fuerza. Es mejor bajar la mezcla que el clip, porque el clip cambia qué se realza.

**Aspecto PixInsight.** Hacen falta teselas grandes (180–256 px) y mezcla de 25–50 %. CLAHE al 100 % iguala demasiado: en IC 1396 subió el cielo de 0,10 a 0,18 y el ruido × 3,3. En LBN 788, CLAHE al 25 % dio +101 % de estructura con el ruido × 1,00, el mayor relieve de la comparación, pero con menos suavidad (1,26) que `mlt_fuerte` (1,78). Si se quieren las dos cosas, compara `mlt_fuerte` y luego `clahe_suave` en otra pasada sobre el resultado.

**¿Automatizable?** Sí, con un CLAHE propio (skimage) con el mismo algoritmo. `contrasteCandidatos` compara `clahe_suave` (25 %), `clahe_medio` (50 %), `clahe_128`, `clahe_180` y `clahe_256` (tesela fija, 50 %, croma repuesto) y `clahe_180_sin_croma`. La ventana de SASpro no es un comando.

## selective_color

**Qué es.** Selective Color Correction hace una máscara por tono (un preset o un arco de la rueda) y la afina con estos filtros:
- croma mínimo (0,05 por defecto);
- banda de luminosidad;
- sombras y luces;
- suavizado de bordes del tono (10° por defecto);
- desenfoque de la máscara (0–150 px);
- lazo o máscara importada.

Dentro de la máscara mueve CMY, RGB, luminancia, croma, saturación y contraste.

**Cuándo.** En no lineal, sobre la starless estirada, después de saturar, para ajustar un color concreto. Ejemplos: el pardo del polvo, el rojo Hα, el azul de reflexión o el verde que sobra.

**Valores de partida:**
- Croma mínimo 0,05–0,10, para no coger el gris del cielo.
- Suavizado 10–20°.
- Desenfoque 2–5 px.
- Sombras 0,1–0,2, para no teñir el fondo.
- Ajustes pequeños: saturación +15–30 %, luminosidad ±3–6 L*, contraste +15–30 %.

Activa *Show mask overlay* mientras se elige el tono.

**Aspecto PixInsight.** Separar el color del polvo (pardo-amarillo) del rojo Hα, sin saturar todo a la vez. Suele bastar con +15 % de saturación y +3 L* en el polvo.

**¿Automatizable?** Sí, con `colorSelectivoCandidatos`, propio y con el mismo enfoque. Hace la máscara por tono y croma en Lab, con el croma mínimo medido en el ruido del cielo y la luminosidad limitada a L* del cielo + 4. Compara suave (L* +3, saturación +15 %, contraste +15 %) y medio (+6, +30 %, +30 %) en amarillo-pardo, rojo y azul. La ventana de SASpro no es un comando.

## frequency_separation

**Qué es.** Frequency Separation parte la imagen en baja frecuencia (LF, un desenfoque) y alta (HF, el resto), las trata por separado y las vuelve a unir. El desenfoque puede ser gaussiano, de mediana (respeta bordes) o bilateral (con tolerancia).

**Cuándo.** En no lineal: para reducir el ruido sin tocar la nebulosa débil, o para afilar sólo lo pequeño.

**Valores de partida** (página oficial; por defecto gaussiano, radio 10, tolerancia 50 %):
- Radio 0,1–2: sólo grano en la HF.
- Radio 5–20: estrellas y estructura pequeña en la HF, brillo y gradientes en la LF.
- Sharpen de la HF: 0,1–3.
- Wavelet: niveles 1–5, refuerzo 1,2.
- Denoise de la HF: 0–5, 3 por defecto.
- Receta de ruido: gaussiano, radio ~5, denoise de la HF 2–3.

**Aspecto PixInsight.** Es una multiescala de dos capas, así que `multiescala` con más capas lo hace mejor y con un solo paso. El equivalente al radio 5 + denoise de la HF es `multiescala(ganancias=[0.7, 0.85, 1, 1, 1], suavizado=[0.5, 0.3])`.

**¿Automatizable?** No tal cual: la ventana no es un comando y combina pasos a mano. El agente usa `multiescala` (ganancias y suavizado por capa) o `ruidoCandidatos` para lo mismo.
