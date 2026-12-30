# Paso 4: Preprocesado

[← Índice](../SKILL.md) · Anterior: [Paso 3: Selección de subs](03-blink-subframeselector.md) · Siguiente: [Paso 5: Alineado y recorte común](05-staralignment-crop.md)

**Por qué.** "Los errores aquí no se arreglan después": un master con flats mal calibrados, darks incompatibles o grupos mezclados no se recupera en postprocesado. Todo lo que sigue en esta guía asume que el master es correcto.

**Revisión previa al preprocesado** — antes de medir subs:

- **Flats por canal Bayer:** mediana y % de píxeles a 65535 en R, G1, G2, B de varios flats de cada tanda (no sólo el primero); relación esquina/centro del master flat (un master flat plano = flats saturados).
- **Un grupo por filtro:** leer la lista de subs integrados en el historial del master.
- **Cobertura entre sesiones:** registrar un sub de cada sesión sobre la referencia y contar la fracción de píxeles con datos.
- **Darks:** comprobar en el log qué master dark usó cada grupo; la biblioteca de darks de lights puede estar en otra carpeta.
- Las sesiones con flats inservibles no se integran; si interesan, repetir flats con el mismo rotador, foco y filtro.

**Parámetros de calibración e integración**

| Elemento | Ajuste documentado |
|---|---|
| Masters bias/dark | Integración por promedio, sin normalización, pesos = 1, rechazo Winsorized Sigma Clipping, sin evaluación de señal/ruido, sin restar pedestales |
| Darks | **Nunca precalibrar los darks con el bias** (se truncan negativos y la calibración queda mal) |
| Calibración de lights | Sin optimización de dark: `(Light − MD)/MF` sin master bias; con amp glow o refrigerada, la optimización apenas aporta |
| Flats | Calibrar con master bias (o dark de flats de la misma exposición si la corriente de oscuridad no es despreciable); promedio, normalización multiplicativa, rechazo igualando flujos |
| OSC en flats | Factores de escala del flat separados por canal CFA (evita el cambio de color de la corrección de flat) |
| Recorte en bajas luces | Pedestal de salida si muchos píxeles quedan a 0 |
| Corrección cosmética | OSC en modo CFA, juzgada tras debayer; sigma de píxeles calientes alto (Landmann usa 13 en su ASI2600MC; 3 daña estrellas débiles) |
| Debayer | VNG |
| Integración | Promedio, pesos por calidad (FWHM o ruido), rechazo según número de subs; revisar el mapa de rechazo alto |
| Drizzle | **Comparar, no fijar.** OSC con dithering: Bayer drizzle ×1 (escala 1, pixfrac 1,0, núcleo cuadrado) frente al debayer normal; cada fotosito va a su canal y se salta la interpolación del color (ruido y color más limpios; la FWHM apenas cambia, unos pocos %). ×2 solo con submuestreo real: FWHM mediana de las tomas < ~2 px y ≥ 50 tomas bien "ditherizadas"; mono ×2 con pixfrac 0,5–0,7, OSC ×2 con pixfrac 1. Un ×2 se queda solo si afina la FWHM ≥ 5 % en píxeles nativos (el ruido entre drizzle y normal se compara a escala gruesa, en bloques de 8×8 píxeles nativos: por píxel, el ruido correlacionado del núcleo del drizzle parece más bajo sin serlo; en una prueba mono salía un 25 % «menos ruido» que era solo eso). No reducir el master a la mitad justo después de un ×2 (deshace lo ganado); si hace falta, reducir solo al exportar. Requisitos: dithering cada 1–3 tomas de 3–5 px (cada toma si hay < 60 tomas y se quiere ×2) y ≥ 15 tomas; la herramienta mide la ocupación de las posiciones subpíxel y avisa si no llega. El mapa de pesos del drizzle debe ser uniforme |
| Varios masters alineados | Registrarlos todos con la misma referencia común, misma escala de drizzle y recorte automático: salen alineados y recortados igual |

**Diagnóstico de flats en el master** (para no culpar al postprocesado): viñeteo residual = subcorrección (flats sin calibrar o bias y dark restados a la vez); "viñeteo negativo" = lights sin dark; motas de polvo en relieve = rotación movida, polvo desplazado, filtro mal posicionado en la rueda (usar movimiento unidireccional) o luz parásita (probar sky flats).

**Medidas por sub.** Las métricas sobre los FITS crudos CFA ordenan bien, pero los valores absolutos están sesgados (en debayerizado VNG el FWHM sale ~15–20 % mayor y la excentricidad ~0,06 menor). Para umbrales absolutos, debayerizar una muestra. Fondo por sub = mediana − bias (bias con offset 50 ≈ 500 ADU). Gradiente por sub = rejilla 4×4 de medianas; en crudo incluye el viñeteo (~2,4 %). Un velo fino se ve como fondo +5–8 % con 15–18 % menos estrellas respecto a sus vecinos.

**Plan antes de apilar.** El apilado tarda y ocupa disco: antes de lanzarlo, enseñar al usuario el plan (noches, subs, el flat de cada noche y filtro, darks y carpeta de salida) y esperar su visto bueno. Sólo se lanza sin parar si pidió el procesado completo hasta el final.

<a id="cometas"></a>
**Cometas: dos apilados** (27 nov 2026, de tutoriales; pasada propia en SASpro con C/2025 A6 Lemmon, 28 nov 2026). El cometa se mueve contra las estrellas, así que se hacen dos apilados de los mismos fotogramas calibrados. Flujo completo: [Anexo D, Cometas](../anexos/D-flujos-por-tipo-objeto.md#cometas).

- **Estrellas.** Alineado en las estrellas y rechazo normal. El cometa sale corrido y no importa: de este apilado sólo se usan las estrellas (y la calibración de color).
- **Cometa.** Alineado en el **núcleo**. Se marca el núcleo, aproximado, en el primer y en el último fotograma. El movimiento (píxeles por hora) sale de la hora de cada toma (`DATE-OBS`), y se afina con un ajuste de la PSF del núcleo en cada fotograma si el programa lo tiene.
  - Según el programa, se alinea sobre los fotogramas sin registrar (una sola interpolación) o sobre los ya registrados en estrellas (sólo desplazamiento).
  - Programas: [Anexo I](../anexos/I-siril.md#cometas) (Siril) y [Anexo K](../anexos/K-saspro.md#cometas) (SASpro).
- **Comprobar N de N.** En los dos apilados, contar los fotogramas registrados frente a los de entrada. Algún registro deja fuera la referencia sin avisar.

**Selección siempre antes de apilar.** Por noche, nota conjunta de cada toma: estrellas × (1 − excentricidad) × (FWHM mediana / FWHM) × (fondo mediano / fondo), dividida por su mediana. Una toma sale por cualquiera de dos cortes: la nota por debajo de 1 − 2 × 1,4826 × MAD (lo que destaca en una noche casi toda buena), o la misma nota **sin el fondo** por debajo de 0,67, dos tercios de la mediana (lo francamente peor en una noche que cambia mucho, donde el corte por MAD cae demasiado bajo). El fondo no entra en el corte fijo: un cielo más claro ya lo castigan los pesos 1/σ². Como mucho sale un 30 % de la noche, las peores primero; hay aviso si se llega al tope o si sale más de un 20 % (con tantas malas la mediana engaña: revisar a ojo). Con varias noches hay una segunda vuelta **entre noches**: sale la toma cuya FWHM pasa de 1,3 veces la mediana de todas las noches del mismo filtro y exposición y cuya nota sin fondo tampoco llega a 0,67; caza la noche borrosa entera, que comparada consigo misma parece normal. Menos estrellas sin más FWHM no basta (cambian con la altura y la luna). Tope entre las dos vueltas: la mitad del grupo. Se aplica también cuando hay lista de aprobados: la lista dice qué lights entran, no que sean buenos. Un criterio por métricas sueltas se deja tomas malas en las que todo empeora un poco a la vez (crepúsculo, nubes finas, viento) y quita tomas redondas con seeing algo peor. Se quita también lo que la nota no ve y sí se ve a ojo (trazas, nubes en una esquina). En el informe, cuántas salen, cuáles y su nota.

**Apilado propio de SASpro (v3).** Es un método de apilado válido: en las comparativas (LBN 788 e IC 63, dic 2026) quedó cerca de WBPP y del Stacking Suite de SASpro, por delante en detalle y algo por detrás en redondez: calibración con dark y flat de la noche, debayer RCD, calientes persistentes, selección por nota, alineado fino con todas las estrellas y rechazo winsorized o MAD con pesos. Alineado fino con todas las estrellas por un polinomio de tercer grado (poli3, por defecto), que corrige la distorsión del campo; la semejanza (giro, escala y desplazamiento) queda elegible. Con las mismas tomas ninguno gana siempre: en LBN 788 poli3 dejó las esquinas más redondas, y en IC 63, con cambio de meridiano, ganó la semejanza en el conjunto y perdió en dos esquinas. Si la redondez importa, comparar los dos.

**Candidatos del apilado del cometa** (se comparan con previas de la cola y de un recorte de restos de estrellas; ninguno se elige solo):

| Candidato | Cómo | Cuándo |
|---|---|---|
| A | Alinear en el núcleo; el rechazo se lleva las estrellas, que se mueven entre tomas. Los restos que queden, con el separador de estrellas y una máscara que proteja el núcleo y la coma | Siempre; el único posible en un cometa sin cola |
| B | Quitar las estrellas en **cada** fotograma (separador de estrellas) y después alinear en el núcleo | Sólo si el cometa tiene cola: una coma redonda se la lleva como si fuera una estrella. Tarda mucho y ocupa mucho disco |

Rechazo, en los dos (promedio, normalización aditiva con escalado):

| Rechazo | Resultado |
|---|---|
| winsorized 3 / 3 | más cola, más restos de estrellas |
| winsorized 1 / 1 | menos restos, algo menos de cola |
| MAD 1 / 1 | pocos restos y la cola casi entera |

Las trazas de satélite y de avión se van con el rechazo en los tres. **Cola frente a restos:** se elige mirando la cola débil a 100 % y los restos en el fondo, no por el ruido.

**Sesiones largas.** La cola iónica cambia en minutos: comparar el apilado de toda la sesión con tramos cortos (la mitad, un cuarto) y elegir mirando la cola.

**Cómo hacerlo:** en Siril, [Anexo I](../anexos/I-siril.md); en SASpro, [Anexo K](../anexos/K-saspro.md).

Si flats y lights llevan nombres de filtro distintos para el mismo filtro (renombrado en el programa de captura), emparejarlos con un alias o corregir `FILTER` en copias de los flats.

**Auditoría.** Con los masters hechos, se audita el resultado: en el historial del master deben estar la calibración, el debayer (OSC), el registro, la integración y, si se usó, el drizzle. Si falta alguno, se anota como «FALTA» y se revisa el preprocesado antes de seguir.

**Control.** Si falta la calibración, el debayer o la integración, el "master" no es un master. Antes de seguir, comprobar el % de píxeles saturados por grupo y que la exposición más corta no esté saturada en lo que debe aportar.
