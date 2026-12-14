# Paso 15: Separación de estrellas y reducción de ruido de la capa sin estrellas

[← Índice](../SKILL.md) · Anterior: [Paso 14: Reducción de ruido suave (opcional)](14-noisex-suave.md) · Siguiente: [Paso 16: Sustracción de continuo](16-linearfit-continuo.md)

**Por qué.** Separar estrellas permite estirar la nebulosa a fondo sin hinchar las estrellas y procesar cada capa con su propia receta. "SXT: lo antes posible en lineal (no arcsinh/GHS/estirado multiescala/HDR multiescala antes, deforman perfiles)". En lineal la separación es exacta: estrellas = original − starless.

**Reglas**

- **Con banda estrecha que se va a inyectar en la RGB:** antes de separar, medir k del continuo con las dos capas aún con estrellas ([Paso 16](16-linearfit-continuo.md)); después separar la RGB y cada raya, restar el continuo y hacer la inyección ([Paso 10](10-combinacion-rgb-nb.md)). Con `combinarCandidatos` todo eso va dentro de la herramienta y se hace antes de este paso (ver Paso 10).
- En lineal, separación **por suma exacta** (sin "unscreen"): starless + estrellas = original. Generar siempre la capa de estrellas.
- Overlap: 0,20 normal; 0,50 sólo con estrellas muy grandes, campos densos o costuras (unas ×2–3 de tiempo).
- No aplicar una visualización automática a la capa de estrellas.
- "No separar estrellas en cúmulos (abiertos o globulares): las estrellas son el objeto."
- "SXT rinde peor con aberraciones fuertes, sobremuestreo (p. ej. drizzle 2x) y estirados extremos tipo GHS/arcsinh (RC-Astro); puede quitar núcleos de galaxias, núcleos de planetarias, comas de cometas y cruces de filamentos (proteger con máscara)."
- "En galaxias espirales grandes SXT confunde regiones HII y nudos con estrellas: el estirado de estrellas amplifica esos residuos; usar screen, estirado moderado o no separar estrellas."
- Donde haya varios motores (StarX, StarNet), compararlos: restos de estrellas, agujeros y objeto quitado. Orientación (astroimagetw): con focal larga suele rendir mejor StarX y además quita píxeles calientes; con focal corta y estrellas pequeñas, StarNet; StarX conserva mejor las galaxias pequeñas del fondo. Si en lineal sale una cuadrícula en el fondo, más solape.
- SyQon Axiom Mini (SyQon Studio) solo sirve sobre la imagen ya estirada: en lineal sale rota. Para compararlo, separar después de estirar ([Anexo L](../anexos/L-syqon.md)).
- **Cuadrícula de 2 px o anillo alrededor de las estrellas brillantes en la starless:** suele venir de la malla fija del patrón Bayer. Las herramientas la quitan por defecto en lineal, con un estimador que no la inventa junto a las estrellas brillantes, y sacan la capa de estrellas como entrada sin malla − starless (`patron: false` lo desactiva). **No** recortar la starless al original píxel a píxel (`min(starless, original)`): vuelve a meter la malla y oscurece el cielo.
- **No separar dos veces.** Sobre una imagen ya sin estrellas (una paleta hecha con starless, una capa que salió de una separación) StarX solo saca restos, ruido y anillos; si esa capa se recombina en lugar de la buena, las estrellas salen pocas y difusas. Recombinar la capa de estrellas de la primera separación. Para saberlo: **estrellas fuertes por megapíxel**, máximos locales del paso alto más de 20 veces por encima del ruido de su entorno. El % de píxeles de estrella no sirve en lineal (la starless lineal da lo mismo que con estrellas) ni en una galaxia estirada (los grumos cuentan como estrellas); con estrellas salen ~170–830 por MP, lineal o estirada, y las starless, 0–1,3. Por debajo de 10 por MP las herramientas se niegan a separar y `exportarFinal` a entregar (sería la starless), salvo `forzar: true`.
- La capa de estrellas sirve después como **máscara de estrellas** (coge las grandes mejor que la detección de estructuras): guardarla ([Paso 4 no lineal](../no-lineal/04-mascaras.md)).

**Cómo hacerlo:** en Siril, [Anexo I](../anexos/I-siril.md); en SASpro, [Anexo K](../anexos/K-saspro.md).

**Control.** "Una starless 'limpia' no prueba que la separación sea buena: revisar la diferencia original − starless." Esa diferencia debe contener **sólo** estrellas y sus halos, no filamentos, polvo ni núcleos de galaxia. Comprobar el recuento de estrellas de la capa frente al original. Y la suma `starless + stars` debe reproducir el original píxel a píxel (en lineal es exacta).

**Denoise principal sobre la starless (lineal)**

Es el denoise fuerte del flujo: va aquí, sobre la capa sin estrellas y todavía en lineal, no antes de BXT ni sobre la imagen con estrellas. Comparar candidatos (fuerzas y métodos) y preferir el que más baja el ruido cumpliendo los controles (sin dejar menos del 25 %: fondo muerto).

**En Siril y SASpro:** NXT solo, denoise 0,70 en **dos pasadas** (detail 0,15, iterations 2), o el mejor candidato de `reducirRuidoCandidatos` (Siril) / `ruidoCandidatos` (SASpro). Preferencia de Rafael (25 nov 2026): nada de una pasada de 0,9 o más, mejor dos de 0,5 o 0,7. Medido en canales mono contra una referencia de subs independientes ([detalle](../detalle/lineal-15-denoise-mldenoise.md)): una pasada de 0,95 puntuó 78,6 (Hα 0,85: 79,2; 0,70: 77,7); las dos pasadas de 0,7 aún no se han medido contra ella. Sin NXT: la reducción de ruido propia del programa y Cosmic Clarity, comparadas.

**Recomendación de Rafael (14 dic 2026, LBN 788 con mono LRGB + Hα):** antes de estirar, dejar la starless con un **15–20 % del ruido de partida**: NoiseX 0,7 y, sobre el resultado, otra pasada de NoiseX 0,5 (el RGB quedó en ~20 % y la L en ~15 %; "se notan más los detalles de las nubes y queda más limpio sin estar lavado"). Prefirió NoiseX a Cosmic Clarity a igual ruido (grano más fino). Es una recomendación, no un umbral: las herramientas la devuelven en `sugerencia`, sin cambiar el recomendado. El control de fondo muerto (25 %) mide cada pasada frente a su entrada, así que la segunda pasada se compara aparte con su recorte 1:1, y elige el usuario. En RGB OSC sigue mandando el moteado de color (abajo).

**En las herramientas** (24 nov 2026): sobre una capa mono **lineal y sin estrellas**, NXT solo no siempre baja el ruido un 50 % (en un recorte de Hα, NXT 0,50 / 0,75 / 0,95 bajaron un 27 / 38 / 44 %); las fuerzas que comparan las herramientas están en su anexo. Con NXT 0,50 por defecto en cada capa de una paleta, las capas débiles llegaron tras el estirado con el doble de grano que la versión de referencia.

| Parámetro NXT (variantes) | Valor |
|---|---|
| Separación de color (RGB) | [Paso 14](14-noisex-suave.md); 0,75 por igual dio aspecto plástico |
| Variante "full" (RC-Astro) | separación intensidad/color y de frecuencia: HF y LF 0,80 en intensidad y color, escala HF/LF 5, iterations 5 |

- En una rejilla, cada prueba de NXT sobre una imagen **nueva**, y fijar también `denoise_intensity`: sobre la misma imagen NXT llegó a devolver el mismo resultado aunque cambiara `denoise`.
- Bajar σ del cielo sin referencia no distingue ruido quitado de señal borrada.

**RGB (OSC): no 0,95.** Lo de arriba se midió en canales mono. En RGB, quitar casi todo el grano deja a la vista el moteado de color de gran escala del cielo (manchas verdes y moradas de 100–300 px) que el grano tapaba, y sale al estirar. Galaxia grande OSC (7 nov 2026): NXT 0,95 bajó el ruido un 90 % y la starless quedó con manchas muy visibles; NXT 0,50 (50 %) quedó limpia, con `moteado_color` 0,36 → 0,65. El moteado sube en proporción a lo que baja el grano, así que con 0,95 rondaba 3,5. Regla: el denoise que deje `moteado_color_despues` por debajo de ~1 (en esa galaxia grande, quitar como mucho un 65–70 % del ruido); por encima de 1,5 es `no_cumple`. En RGB, NXT 0,70 o menos mirando el moteado, y como candidato la separación de frecuencias con croma de baja frecuencia 1,0 (manual de RC-Astro: quita las manchas de color; [Paso 14](14-noisex-suave.md)). Si hace falta más limpieza, en la fase no lineal (Paso 6) con separación de color, no subiendo aquí el denoise.

**Control del denoise.** σ del cielo (que quede al menos el 25 % del ruido: fondo muerto), contraste de una zona débil (no bajar más de ~5 %) e imagen residual (antes − después): sólo ruido, sin filamentos ni bordes. Con el híbrido, revisar además que no aparezca moteado a 4–16 px en el cielo.
