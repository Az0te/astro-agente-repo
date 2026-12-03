# Paso 16: Sustracción de continuo

[← Índice](../SKILL.md) · Anterior: [Paso 15: Separación de estrellas y reducción de ruido de la capa sin estrellas](15-starx.md) · Siguiente: [Paso 17: Checkpoint](17-checkpoint.md) (o [Paso 10](10-combinacion-rgb-nb.md) si la inyección es manual)

**Orden.** La medida de k se hace con la raya y la RGB calibrada **todavía con estrellas** (antes de separarlas en el Paso 15: k se mide en las estrellas); la resta, después, sobre las dos **sin estrellas**. **En galaxias, la resta va con las dos capas CON estrellas** (vídeo de Seti Astro de M31, 3 dic 2026): las regiones HII lejanas son puntuales y el separador de estrellas se las lleva con las estrellas; con k bien medido las estrellas se van solas en la resta, y lo que quede (k nunca es exacto) se quita con la **mezcla**: la resta con estrellas y, sólo bajo las estrellas de la RGB, la resta sin estrellas. **No** pasar el separador por la emisión restada: también se lleva los nudos. Con el Hα sin continuo se hace la inyección del [Paso 10](10-combinacion-rgb-nb.md), que va aquí detrás. Si el Hα ya se inyectó en la RGB (`combinarCandidatos` mide k y resta el continuo dentro), este paso no aplica: queda para la ruta de paleta.

**Por qué.** Un filtro de banda estrecha no mide sólo la raya: deja pasar continuo (estrellas, polvo, reflejo). Restar ese continuo con la banda ancha calibrada deja la **emisión** y evita que el Hα pinte de rojo el fondo y las estrellas. "Medir k de nuevo con cada combinación de cámaras y filtros: el k = 0,293 de una nebulosa de emisión y reflexión (dual band OSC vs RGB OSC) no vale para un Hα de la mono".

**Teoría (sustracción fotométrica del continuo).** `k = mediana robusta de (N−B_N)/(C−B_C)` en estrellas no saturadas; "buena k = residuos simétricos; k baja deja estrellas positivas; k alta, agujeros negros". Para OIII usar **sólo G** como continuo (B lleva Hβ).

**Versión completa (SHO)**

Cada raya: gradiente → deconvolución → separación de estrellas + ruido; RGB: gradiente → deconvolución de corrección → color → separación de estrellas (R y G con y sin estrellas). k por fotometría de estrellas: SII y Hα con R, OIII con G → S,H,O sin continuo (lineal).

**Versión Hα simplificada**

- Cadena: Hα y RGB calibrada, con estrellas → k (`restarContinuo` en Siril; `medirContinuo` y `restarContinuo` en SASpro) → resta sobre las dos sin estrellas (nebulosas) o sobre las dos con estrellas (galaxias, `tipo: "galaxia"`; con nombres starless avisa).
- **Comparar con y sin estrellas:** `restarContinuo(..., sin_estrellas: {nb, continuo})` hace también la resta con las capas sin estrellas (sin guardarla) y devuelve `comparacion_estrellas`: los nudos HII compactos de la resta con estrellas (máximos del paso alto > 6σ, flujo de apertura r ≤ 3 px > 5σ y mayor que la mitad del continuo restado allí) y cuánto de su flujo queda sin estrellas (mediana, p25 y % perdidos, con < 50 %). Recomienda con estrellas si se pierde más del 20 % de los nudos; sin estrellas si hay menos de 10 nudos o se conservan. Con `sin_estrellas` la capa que sale es la mezcla (con estrellas; bajo la máscara de estrellas de la RGB, con − sin estrellas > 3σ crecida 2 px, la sin estrellas).
- **Prueba en M31** (3 dic 2026, semisintética; cifras en el [detalle](../detalle/lineal-16-continuo.md#prueba-m31)): con estrellas queda el 99–100 % del flujo de los nudos HII; sin estrellas, o pasando el separador por la resta, se pierde el 75–100 % de los nudos; la mezcla por la máscara de estrellas de la RGB conserva el 98,7–100 % sin restos de estrellas, también con k un 10 % bajo.
- Fórmula: `Ha_sub = Hα − k·R − c`.
- Caso medido: "En nebulosa de emisión y reflexión: Ha_sub = Hα − 0,293·R − 0,00155; deja un disco oscuro donde domina el continuo de la estrella brillante (cubrir con la estrella o enmascarar)."
- Con la R de la HDR y fotometría de apertura: "k = 0,332 con la R de la HDR ... **fotometría de apertura en ~3000 estrellas** (r ≤ 7 px, anillo de cielo 10–14 px, mediana de cocientes)".

**Medición de k (procedimiento)**

1. Localizar estrellas no saturadas en la capa de estrellas **por centroide del flujo**, nunca por el píxel máximo.
2. Apertura r ≤ 7 px y anillo de cielo 10–14 px.
3. Cociente `(N − B_N)/(C − B_C)` por estrella; **mediana** de los cocientes.
4. Comprobar simetría de residuos: si quedan estrellas positivas, k baja; si quedan agujeros negros, k alta.

**Cómo hacerlo:** en Siril, [Anexo I](../anexos/I-siril.md); en SASpro, [Anexo K](../anexos/K-saspro.md).

**Control.** Residuos simétricos alrededor de las estrellas (en galaxias, restadas con estrellas: en la mezcla no deben quedar restos de estrellas y los nudos HII deben seguir: `comparacion_estrellas`); sin discos oscuros en zonas de continuo fuerte (enmascarar o cubrir con la estrella); sin fondo negativo. Comparar el Hα original y el restado en una zona dominada por emisión: debe conservar casi todo el brillo (en una nebulosa de emisión y reflexión el continuo sólo quitaba un 2–5 %).
