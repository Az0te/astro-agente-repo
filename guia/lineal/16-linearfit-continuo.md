# Paso 16: Sustracción de continuo

[← Índice](../SKILL.md) · Anterior: [Paso 15: Separación de estrellas y reducción de ruido de la capa sin estrellas](15-starx.md) · Siguiente: [Paso 17: Checkpoint](17-checkpoint.md) (o [Paso 10](10-combinacion-rgb-nb.md) si la inyección es manual)

**Orden.** La medida de k se hace con la raya y la RGB calibrada **todavía con estrellas** (antes de separarlas en el Paso 15: k se mide en las estrellas); la resta, después, sobre las dos **sin estrellas**. Con el Hα sin continuo se hace la inyección del [Paso 10](10-combinacion-rgb-nb.md), que va aquí detrás. Si el Hα ya se inyectó en la RGB (`combinarCandidatos` mide k y resta el continuo dentro), este paso no aplica: queda para la ruta de paleta.

**Por qué.** Un filtro de banda estrecha no mide sólo la raya: deja pasar continuo (estrellas, polvo, reflejo). Restar ese continuo con la banda ancha calibrada deja la **emisión** y evita que el Hα pinte de rojo el fondo y las estrellas. "Medir k de nuevo con cada combinación de cámaras y filtros: el k = 0,293 de una nebulosa de emisión y reflexión (dual band OSC vs RGB OSC) no vale para un Hα de la mono".

**Teoría (sustracción fotométrica del continuo).** `k = mediana robusta de (N−B_N)/(C−B_C)` en estrellas no saturadas; "buena k = residuos simétricos; k baja deja estrellas positivas; k alta, agujeros negros". Para OIII usar **sólo G** como continuo (B lleva Hβ).

**Versión completa (SHO)**

Cada raya: gradiente → deconvolución → separación de estrellas + ruido; RGB: gradiente → deconvolución de corrección → color → separación de estrellas (R y G con y sin estrellas). k por fotometría de estrellas: SII y Hα con R, OIII con G → S,H,O sin continuo (lineal).

**Versión Hα simplificada**

- Cadena: Hα y RGB calibrada, con estrellas → k (`restarContinuo` en Siril; `medirContinuo` y `restarContinuo` en SASpro) → resta sobre las dos sin estrellas.
- Fórmula: `Ha_sub = Hα − k·R − c`.
- Caso medido: "En nebulosa de emisión y reflexión: Ha_sub = Hα − 0,293·R − 0,00155; deja un disco oscuro donde domina el continuo de la estrella brillante (cubrir con la estrella o enmascarar)."
- Con la R de la HDR y fotometría de apertura: "k = 0,332 con la R de la HDR ... **fotometría de apertura en ~3000 estrellas** (r ≤ 7 px, anillo de cielo 10–14 px, mediana de cocientes)".

**Medición de k (procedimiento)**

1. Localizar estrellas no saturadas en la capa de estrellas **por centroide del flujo**, nunca por el píxel máximo.
2. Apertura r ≤ 7 px y anillo de cielo 10–14 px.
3. Cociente `(N − B_N)/(C − B_C)` por estrella; **mediana** de los cocientes.
4. Comprobar simetría de residuos: si quedan estrellas positivas, k baja; si quedan agujeros negros, k alta.

**Cómo hacerlo:** en Siril, [Anexo I](../anexos/I-siril.md); en SASpro, [Anexo K](../anexos/K-saspro.md).

**Control.** Residuos simétricos alrededor de las estrellas; sin discos oscuros en zonas de continuo fuerte (enmascarar o cubrir con la estrella); sin fondo negativo. Comparar el Hα original y el restado en una zona dominada por emisión: debe conservar casi todo el brillo (en una nebulosa de emisión y reflexión el continuo sólo quitaba un 2–5 %).
