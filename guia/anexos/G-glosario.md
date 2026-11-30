# Anexo G: Glosario

[← Índice](../SKILL.md) · Anterior: [Anexo F: Anti-patrones y criterio de parada](F-anti-patrones.md) · Siguiente: [Anexo H: Modelo por paso](H-modelo-por-paso.md)

Términos que la guía usa sin explicar. Las definiciones son de uso común en astrofotografía; los valores concretos están en los pasos, no aquí. Las fichas usan nombres neutros; cada anexo de programa ([I](I-siril.md), [K](K-saspro.md)) dice qué herramienta los hace.

| Término | Qué es |
|---|---|
| **ABE** | Extracción de fondo automática (polinomio o RBF; en SASpro, con exclusión). Nunca con muestras sobre nebulosa. |
| **Astrometría / WCS** | Solución que sitúa la imagen en el cielo (RA, Dec, escala, rotación). La necesita la calibración de color fotométrica. |
| **Cielo / mediana / fondo** | Ver SKILL.md, «Niveles». |
| **Bayer / CFA / debayer** | Mosaico de filtros sobre el sensor (OSC) y su reconstrucción a color por interpolación (VNG en esta guía). |
| **BXT** | BlurXTerminator (RC-Astro): deconvolución por IA. "Correct Only" corrige la óptica sin tocar lo no estelar. |
| **DBXtract** | Script de Raúl Hussein que separa Hα y OIII de un OSC dual band con un modelo lineal `C = A·L + P`; la guía usa su emulación (`desmezclarDualBand`). |
| **Drizzle** | Remuestreo que reparte cada píxel de entrada entre varios de salida; en OSC con dithering se compara con el apilado normal (Paso 4). |
| **Estirado / stretch** | Pasar de lineal (señal ∝ flujo) a rango de pantalla. Irreversible en la práctica. |
| **Excentricidad** | Desviación de la forma de una estrella respecto a un círculo; mide el error de guiado/óptica. |
| **FWHM** | Anchura a media altura de la PSF; en estrellas, mide el seeing y el enfoque. |
| **GHS** | GeneralizedHyperbolicStretch: estirado con parámetros D, b, SP, LP, HP. |
| **HF / LF** | Alta y baja frecuencia. En NXT, el moteado de fondo es LF; el detalle fino, HF. |
| **ICC / sRGB** | Perfil de color de salida; sin conversión a sRGB los colores cambian fuera del programa de procesado. |
| **IFN** | Integrated Flux Nebula: polvo galáctico muy débil; señal de bajo contraste que cualquier extractor agresivo se come. |
| **k (continuo)** | Coeficiente de la sustracción de continuo: cuánto se resta de la banda ancha a la estrecha. Se mide por fotometría de estrellas. |
| **Lineal** | Imagen sin estirar (mediana del orden de 0,001–0,02; con pedestal puede pasar de 0,01). Es donde se calibra el color y se deconvoluciona. |
| **MAD** | Desviación absoluta mediana; medida de ruido robusta frente a estrellas. |
| **MTF** | Midtone Transfer Function: la curva de la transformación de histograma y de los estirados automáticos. |
| **NXT** | NoiseXTerminator (RC-Astro): reducción de ruido por IA. |
| **OSC** | One Shot Color: cámara de color con matriz de Bayer, sin rueda de filtros. |
| **Pedestal** | Nivel añadido a la imagen para que no haya negativos; distinto por canal en un master sin calibrar. |
| **PSF** | Point Spread Function: cómo reparte la luz un punto (estrella). La deconvolución la restaura. |
| **Ringing** | Anillos alrededor de una estrella por deconvolución, compresión multiescala o compresión excesiva. |
| **ROI** | Región de interés; se usa para medir fondo, muestras o máscaras. |
| **Screen** | `1 − (1−A)(1−B)`: recombinación de estrellas sobre starless sin endurecerlas. |
| **Sigma-clipping** | Rechazo iterativo de valores alejados de la mediana; usado en fondos y en integración. |
| **SNR** | Relación señal/ruido. Más integración la sube con √N. |
| **SPCC / SFCC** | Calibración de color fotométrica de Siril / espectral de SASpro (`calibrarColorEspectral`). Necesitan WCS y datos lineales; sólo si se pide la fotométrica. |
| **Starless** | Imagen sin estrellas. La capa de estrellas es original − starless (en lineal, exacto). |
| **SXT** | StarXTerminator: separación de estrellas por IA. |
| **Viñeteo** | Caída de iluminación hacia las esquinas; se corrige con flats (multiplicativo), no con sustracción. |

## Medidas que devuelven las herramientas

| Medida | Qué mide |
|---|---|
| `copia_objeto` | Parecido del modelo de fondo con el objeto (< 0,15 limpio; > 0,5 se lo come) |
| `objeto_quitado_pct` | % de la señal del objeto que se lleva el modelo de fondo |
| `gradiente_restante` | Gradiente del cielo que queda, después / antes |
| `separacion` | (p90 − cielo) / ruido del cielo tras estirar |
| `ruido_rel` | Ruido del cielo después / antes (0,5 = la mitad) |
| `contraste_ganado_pct` | Contraste local ganado en el objeto, en % |
| `dominante_cielo_pct` | Dominante de color del cielo, en % |
| `aporte_estrellas_pct` | Cuánto suben las estrellas la imagen al recombinar (≥ 2 %) |
| `no_cumple` | Lista de controles que fallan; se corrige en el paso que dice el mensaje |
