# Paso 12: Calibración de color

[← Índice](../SKILL.md) · Anterior: [Paso 11: BlurX correct only](11-bxt-correct-only.md) · Siguiente: [Paso 13: BlurX completo](13-bxt-completo.md)

**Por qué.** El color no se inventa ni se pone a ojo: sale de las estrellas del propio campo. Se calibra **en lineal**, después del gradiente y de la deconvolución de corrección y **antes de la reducción de ruido** (el ruido cambia el color de las estrellas débiles). Calibrar sí se nota en la foto final aunque luego se estire, se sature y se realce (prueba del 30 nov 2026 en una nebulosa de emisión y reflexión OSC: sin calibrar, el 54 % de las estrellas fuera de color y la nebulosa naranja; calibrado, la nebulosa roja y estrellas de su color).

**Obligatoria: calibración espectrofotométrica (SPCC / SFCC).** Compara cada estrella con su espectro de catálogo a través de las curvas de filtros y sensor; necesita astrometría, catálogo y las curvas correctas: en una OSC, las del sensor color y, si lleva un filtro delante (tri band, antipolución), las de ese filtro; nunca los filtros de la rueda del perfil. SASpro: `calibrarColorEspectral` (lee sensor y filtro de la cabecera); Siril: `calibrarColor` (SPCC). Requisitos en la tabla de abajo. (Del 30 nov al 10 dic 2026 la guía puso por defecto el balance por estrellas; se volvió atrás porque los colores finales salían peor: con un filtro delante, el balance por estrellas no sabe qué parte del espectro corta el filtro.)

**Sólo si la espectrofotométrica no se puede hacer: balance de blancos por estrellas.** Neutralizar el fondo y llevar el color medio de las estrellas no saturadas al blanco (SASpro: `calibrarColor`; Siril: `equilibrarColor`). Sin catálogo, curvas ni astrometría. Decirlo en el informe. **Nunca encima de una SPCC/SFCC ya aplicada**: la deshace (M31, 17 dic 2026: núcleo rosa); las dos herramientas se niegan.

**Opcional: matriz avanzada de color.** Ajusta mejor las estrellas (3×3 en vez de tres ganancias), pero en nebulosas de emisión desplaza Hα hacia naranja y puede dejar el cielo rojizo. Sólo como opción y comparándola con el balance sin matriz. **Nunca con banda estrecha ni dual band.**

**Qué no se hace.**
- **Nunca un estirado por canal después de calibrar**: cada canal con su propia curva deshace la calibración (en la prueba, estrellas verdes y nebulosa cian). El estirado de una imagen calibrada es **enlazado** (la misma curva para los tres canales); las paletas de banda estrecha siguen con su propia regla.
- **No corregir el color sólo al final**, sobre la imagen ya estirada: queda a medias y recorta más.
- **No calibrar por estrellas ni por catálogo una imagen de banda estrecha pura**: sus colores son de paleta, no de estrellas.

**Requisitos de la espectrofotométrica (SPCC / SFCC), uno por uno**

| Requisito | Detalle |
|---|---|
| Solución astrométrica | Sin ella falla |
| Datos lineales | "SPCC sólo sobre datos lineales. Nunca calibrar una imagen ya estirada" |
| Curvas de cámara y filtros | Cargar las curvas por su nombre desde la base de filtros del programa. Los nombres de filtro y QE de cada equipo están en el perfil |
| Sin curvas indicadas | Calibrar sin indicar las curvas usa curvas genéricas, no las de la cámara |
| Referencia de blanco | "Average Spiral Galaxy" (valor por defecto) |
| OSC | Curvas del sensor color (la cabecera dice BAYERPAT), multiplicadas por las del filtro que diga FILTER si la base lo tiene (p. ej. Antlia Triband, ALP-T); nunca los filtros de la rueda del perfil. Con dual band, elegir bien el filtro |
| Mono | Curva QE real del sensor y los filtros de la rueda. Si el sensor no está en la base (p. ej. KAF-11000), «Ideal QE curve» y los filtros reales (Astrodon: «Astrodon E-series R/G/B» o «I-series»); decirlo en el informe |
| Narrowband | No se calibra por estrellas: es paleta. Sólo el modo banda estrecha de la fotométrica, con longitud de onda y ancho de cada filtro, cuando un dual band va solo |

**Filtro Triband (Antlia Triband RGB).** Es antipolución y de banda estrecha (tres bandas de 20–35 nm). **Si es la única imagen (galaxia o nebulosa), se procesa como RGB**, también el color: espectrofotométrica de banda ancha con las curvas RGB de la cámara **por las del tri band** (SASpro trae «SONY_CMOS_R/G/B-UVIRCUT / ANTLIA_TRIBAND», y `calibrarColorEspectral` las elige solo si FILTER dice Antlia Triband). Sólo cuando se combina con otros datos se calibra con sus bandas (656/30, 501/35, 496/35 nm y la QE del sensor): en Siril, `calibrarColor` con `banda_estrecha` en nm (`{"rwl":656,"rbw":30,"gwl":501,"gbw":35,"bwl":496,"bbw":35}`); SASpro no calibra por bandas (`calibrarColor` se niega con banda estrecha): decirlo en el dossier.

**Si la espectrofotométrica falla.** El balance por estrellas de arriba, diciéndolo. SCNR ("SCNR como recurso (aescaffre 0,65 en verde; nosotros preferimos suave)") no es una alternativa a la calibración: es un recurso estético posterior.

**Si no es posible.** En este orden:

1. **Cámara sin curvas en la base de filtros** (muchas DSLR): calibración fotométrica sin curvas (PCC), que sólo necesita el catálogo de estrellas. No usar las curvas de otra cámara "parecida".
2. **Catálogo inaccesible** (sin internet, servidor caído): el catálogo instalado en local si lo hay.
3. **Ni catálogo ni curvas:** el balance por estrellas de arriba (o, en una galaxia espiral grande, el blanco de sus zonas brillantes). Se aplica en lineal, con deshacer, y se dice en el informe que no es la espectrofotométrica. De media las estrellas de campo son algo amarillentas, así que el blanco queda un poco más frío que con SPCC. Comprobar la dispersión de color de las estrellas y la dominante del cielo después.

Lo que no se hace en ningún caso es ajustar el color a ojo, ni copiar la calibración de otra foto.

**Cometas** ([Anexo D](../anexos/D-flujos-por-tipo-objeto.md#cometas)).
- El color se calibra en el **apilado de estrellas**, con blanco G2V o medio de estrellas: el cometa refleja la luz del Sol.
- Se pasa al apilado del cometa con las mismas ganancias por canal, porque los dos salen de los mismos fotogramas. Si se normalizaron distinto, con un ajuste lineal sobre la cabeza.
- Nunca se calibra con un fotograma suelto: el resto de la secuencia queda sin calibrar.

**Cómo hacerlo:** en Siril, [Anexo I](../anexos/I-siril.md); en SASpro, [Anexo K](../anexos/K-saspro.md).

**Dónde neutralizar.** Sobre la **starless lineal** (la que se va a estirar) y midiendo en las mismas celdas que mide el estirado: hecho sobre la imagen con estrellas antes de separarlas, la dominante vuelve al estirar la starless. Las funciones de estirado lo hacen solas por defecto (desplazamiento aditivo, no cambia el objeto). Una dominante azul o roja no se arregla con SCNR, que sólo quita verde.

**Cielo descompensado tras la calibración de color.** Si el cielo por canal queda a más de 0,5 sigmas, o el estirado sale con dominante en el cielo (> 5 %), neutralizar el fondo en lineal de forma **aditiva**: sumar a cada canal lo que le falta para igualar su cielo al del canal más alto (no resta, no recorta sombras y no cambia el balance más que ese desplazamiento constante). Medir en el 10 % de celdas de 64 px más oscuras; si son polvo o nebulosa oscura con color propio, usar un trozo de cielo limpio. Vale sobre la starless lineal, sin rehacer la deconvolución ni la separación de estrellas. No es un apaño de color: es la neutralización de fondo que la guía ya admite junto a la calibración.

**Campo lleno de nebulosa.** Si más del 60 % del campo tiene señal sobre el cielo (galaxias cercanas resueltas en estrellas, regiones HII extensas), las celdas «más oscuras» siguen siendo emisión y el cielo sale con dominante (roja de Hα) después de la calibración: es señal, no un fallo. La herramienta lo da como aviso, no como `no_cumple`. No neutralizar sin un trozo de cielo limpio; si de esa RGB sólo se usan las estrellas (paleta de banda estrecha), da igual.

**Dos RGB del mismo campo que no coinciden.** Si hay dos juegos (largo y corto) y, calibrados igual, dan colores de estrella distintos (nebulosa con un núcleo muy brillante, nov 2026: relación azul/rojo media de la capa de estrellas ×1,36 en la larga y ×0,64 en la corta), fiarse del que tenga los canales **equilibrados**: un número de subs parecido por canal y FWHM iguales entre canales tras la deconvolución de corrección. La larga tenía 5 subs de azul frente a 56 de rojo y FWHM de 6,0–6,5 px; la corta, 30/30/30 y 5,4–5,5 px.

**Control.** Medianas de R, G y B en zonas de cielo limpio parecidas tras la calibración; si un canal se aparta, revisar la referencia de fondo antes de seguir. Un fondo más azul que rojo **después** de calibrar ya no es "color del cielo sin calibrar": es un problema a investigar (gradiente, flats, extinción).
