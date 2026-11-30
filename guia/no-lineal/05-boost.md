# Paso 5: Boost (curvas, contraste, saturación)

[← Índice](../SKILL.md) · Anterior: [Paso 4: Máscaras](04-mascaras.md) · Siguiente: [Paso 6: NoiseX](06-noisex.md)

**Por qué.** El boost es la parte estética: subir contraste local y saturación **sin fabricar detalle**. Todo lo que se añade aquí debe existir en los datos. "Más microcontraste no es más resolución; más saturación no es más exactitud de color".

**Curvas y saturación**

- Curva S suave en L; saturación de partida **S 0,5 → 0,6**.
- Método "empujar hasta el rechazo" (aescaffre): clonar y probar el punto medio de la curva S de saturación en pasos **0,58 → 0,63 → 0,68 → 0,73 → 0,78**; quedarse con el último sin bandas de color, tonos antinaturales, ruido de color amplificado, canales > 0,98 ni fondo teñido (sin máscara: **nebulosas 0,70–0,78; galaxias 0,63–0,70**; escala de la curva de saturación de aescaffre, no la de `saturacionCandidatos`). "Anotar el valor ganador en el dossier."
- "No saturar con una dominante de fondo sin resolver (la amplifica); los núcleos de estrella ya recortados no recuperan color. Si el ruido de color del cielo es visible o el objeto llena el campo, mejor saturación selectiva por tono o con máscara que global."
- **En nebulosas, saturar a través de una máscara de luminancia** (0 en el cielo, 1 en lo brillante), probando 0,63 → 0,88: es la versión recomendada. Sin máscara, el ruido de color del cielo para la saturación en 0,63–0,68 y la nebulosa queda plana (en una prueba, con máscara llegó a 0,88 sin fallo y fue la más vistosa). La versión sin máscara queda como opción discreta. Siempre sobre la misma entrada, no sobre la ya saturada, y con el fondo ya bajado (cielo ≤ 0,08).
- Una máscara que se crea en el Paso 4 (p. ej. la de fondo para contraste local) es para usarla en el paso siguiente; si no se va a aplicar contraste local, no se crea.
- Puntos de curva para levantar sombras sin quemar el objeto: `[[0,0.04],[0.04,0.12],[0.10,0.16],[0.20,0.24],[0.50,0.50],[1,1]]`; "las curvas S que hunden sombras matan esa señal". Oscurecer sombras sólo en el fondo verdadero y con transición suave (p. ej. 0,05→0,003, 0,10→0,015, 0,15→0,05).

**Elegir el color entre varias versiones** (Rafael, 11 nov 2026). El color no lineal es en parte estético: en vez de entregar un único resultado, se generan copias y el usuario elige mirando las previas. Todas parten de la misma entrada y se miden igual:

| Versión | Qué cambia |
|---|---|
| Neutra | nada (sin saturar): se guarda siempre como referencia |
| **Equilibrada (recomendada)** | saturación al fallo (arriba) |
| Viva | un paso más de saturación (+0,05) a través de la máscara de luminancia (el cielo no se tiñe) |
| Cálida / fría | equilibrada + curvas suaves de rojo y azul (±0,015 en medios tonos) ancladas en el cielo |
| Contraste suave / medio | equilibrada + curva S (±0,02 / ±0,04) anclada en el cielo |

Medidas de cada una: canales > 0,98, dominante y ruido de color del cielo (los fallos de la saturación al fallo), **tono del objeto y su deriva**, saturación media y **% de píxeles muy saturados**. Una versión que no cumple se puede elegir, pero se dice. Las curvas de equilibrio y contraste no mueven el cielo: la neutralidad del fondo es de la calibración de color (Paso 12 lineal) y no se toca aquí.

**Calibración frente a interpretación.** La calibración de color (lineal) da colores creíbles; el color no lineal es interpretación y tiene que seguir siendo plausible: tonos coherentes con la emisión (Hα rojo, OIII verde azulado, reflexión azul, polvo pardo), estrellas blancas o de su color, sin dominante en el fondo. "Una imagen bonita no es necesariamente una imagen colorimétricamente fiel."

**Medidas de color** (de las láminas de color; umbrales orientativos, sin calibrar con varios casos):

- **Deriva de tono.** La saturación y las curvas de contraste cambian la croma pero no deberían girar el tono del objeto: un giro de más de 10° entre dos pasos no lineales es una deriva (curvas por canal, máscara mal hecha, dominante). Del lineal al estirado algo de cambio es normal salvo con estirados que conservan el color. Se mide en los píxeles del objeto (percentiles 70–99,5 de la luminancia).
- **Mapa de saturación.** % de píxeles con señal y croma > 0,8: los colores que se van al borde del gamut. Si se dispara (más del 5 % o el doble que la neutra), la saturación se ha pasado aunque los canales no recorten.
- **Saturación selectiva por tono.** Cuando falta un solo color (Hα rojo, OIII cian) y la global ya para por el cielo o por otro color, subir sólo ese tono con una campana de ±30° alrededor (cantidad 0,3; negativa para desaturar un tono que se sale del gamut al exportar), con máscara de luminancia si el cielo tiene ese tono.

**Núcleo de galaxias, antes de saturar.** Si el estirado deja el núcleo como una meseta de más de 3 px de radio (la que mide `nucleoCandidatos`) o se ve plano, comprimir el rango dinámico sólo dentro de una máscara de bulbo (luminancia de gran escala > 0,35, rampa de 0,25), mezclado al 60 %, y medir la meseta antes y después, anillos oscuros nuevos en el perfil radial y cuánto brillo pierde el bulbo. A pleno, o con contraste local de radio grande sobre el bulbo, salen anillo oscuro y bulbo plano; sin este paso (galaxia grande, 7 nov 2026) el núcleo y la satélite quedaron como una meseta de 22 px, con él, 1 px. El contraste local del disco, si se usa, va después y con máscara galaxia × (1 − bulbo).

**Núcleo blanco: recuperar su color** (en una galaxia grande, 13 nov 2026, la saturación del núcleo pasó de 0,02 a 0,08 sin meseta; ni Siril ni SASpro tienen herramienta para esto: no improvisar código, y preferir en el estirado y en el núcleo los candidatos que conservan el color, el hiperbólico en luminancia y, en Siril, `hdrCandidatos`). Los estirados de medios tonos (y la compresión fuerte) dejan blanco el núcleo brillante de una galaxia aunque no recorte. Medida: saturación mediana de los píxeles del núcleo; < 0,04 = núcleo blanco; en galaxias de referencia, 0,06–0,18. Se mide junto con la meseta, y la compresión del núcleo no debe dejarlo blanco si antes tenía color.

**Comparar compresiones del núcleo** con la misma máscara de bulbo y la misma mezcla (SASpro: la propia frente a WaveScale HDR, en `nucleoCandidatos`; Siril: `hdrCandidatos`), y quedarse con la que deja menos meseta sin anillos nuevos ni bulbo plano.

**Nivel del fondo.** El estirado deja el cielo en ~0,10 para comparar métodos, pero entregado así la imagen queda gris y plana. Justo después de montar la paleta (o de estirar la starless) y **antes del contraste y la saturación** —con el cielo teñido la saturación se bloquea por la dominante—, `fondoCandidatos` (Siril y SASpro) baja el cielo a **0,015–0,05**, neutro y sin llevar a 0 más de un 5 % de píxeles nuevos, con las variantes «+ medios» (conserva la señal sobre el cielo) y «+ rango» (abre el rango de una imagen oscura y plana: p99 ~0,40); descarta la que tiñe la franja débil (p10–p30 de luminancia) más de un 3 %. No se le pasan `cielos` ni `ceros_max`, y se llama una vez. **Cometas**: cielo ~0,10, `fondoCandidatos(tipo='cometa')` ([Anexo D](../anexos/D-flujos-por-tipo-objeto.md#cometas)).

**Cómo hacerlo:** en Siril, [Anexo I](../anexos/I-siril.md); en SASpro, [Anexo K](../anexos/K-saspro.md).

**Realce del fondo débil y de las estructuras oscuras**

- **Realce del fondo débil.** Cuándo: sobre la starless, antes del contraste local y del denoise final, con nebulosidad débil extensa, IFN, polvo o colas de nebulosa apagadas **y señal confirmada** (Paso 1 lineal, Anexo D). Por qué: suma la gran escala de la imagen a través de una máscara invertida de luminancia; levanta lo débil y extenso sin quemar lo brillante ni realzar el ruido fino. No usarlo si el fondo es sólo ruido o queda gradiente residual: lo amplifica.
- **Realce de estructuras oscuras.** Cuándo: sobre la starless (con estrellas crea anillos oscuros), en nebulosas oscuras, bandas de polvo de galaxias o filamentos oscuros sobre emisión, con buena SNR. Por qué: oscurece sólo lo que es más oscuro que su entorno de gran escala, sin tocar el resto. Mirar antes la máscara: si sigue estructuras reales, vale; si es ruido moteado o rodea bordes brillantes, deshacer y usar contraste local con máscara.

**Qué rompe cada operación** (estudio de perturbación en una galaxia): la compresión multiescala es la principal fuente de **moteado** (+57 %); la máscara de enfoque sube el **grano un 50 %**. Consecuencias: el NXT va **después** de cada contraste local o nitidez; la saturación se juzga **después** del tono y del contraste local (la mueven entre −17 % y +20 %); y el punto negro del cielo «mejora» la separación un 21 % sin añadir nada: medir siempre también el nivel del cielo. Si hay L, reducir su ruido antes e inyectarla a ≤ 0,15.

**Levantar lo débil sin escalón.** Un realce a través de una máscara umbralizada deja meseta y borde con forma de máscara en el disco exterior. Mejor que la imagen sea su propia máscara: `$T + k·(gran escala de $T)` o una curva por intensidades (GHS con SP en el nivel de lo débil y LP en el cielo); si se usa máscara, difuminada más allá del borde del objeto. En el disco exterior de una galaxia no subir saturación en lo muy oscuro (ganancia de la curva ≤ ×2,5 por debajo de 0,06): allí sólo hay croma de ruido y sale una «cúpula» parda.

**Contraste local**

- **Comparar.** `contrasteCandidatos`: CLAHE, ondículas, máscara de enfoque y escala grande (Siril, además, curvas en S por zonas; SASpro, además, Texture Clarity y su descomposición multiescala). Medir el contraste local (rango p10–p90 en celdas de 64 px con señal), el ruido y el nivel del cielo y los quemados. Gana el que más sube el contraste (`contraste_ganado_pct`) sin subir el ruido del cielo más de un 25 %, sin mover el cielo más de 0,03 ni quemar; si ninguno cumple, no tocar la imagen. En una nebulosa de emisión y reflexión ganó el radio 64 (contraste +15 %, ruido ×1,18); el 128 subía el ruido ×1,35. **Escala grande** (24 nov 2026, el mismo de Siril y SetiAstro): entra también un realce sólo de la banda de 16–256 px de la luminancia, pesado por la señal suavizada (0 en el cielo), ×1,5 y ×2, sin tocar el grano fino.
- "**No usar un mapa de 'estructuras oscuras' por diferencia de escalas** (`max(L_suave − L, 0)`): en una nebulosa de emisión y reflexión salía dominado por ruido moteado y creaba bordes oscuros alrededor de los bordes brillantes del fantasma." El realce de estructuras oscuras es la misma técnica: vale sólo si su máscara sigue estructuras reales.
- Límites prácticos (aescaffre): amount > 0,5 ya parece artificial; límite de pendiente ~1,5–1,8 (≥ 2,0 artefactos); una sola pasada suele bastar; contraste local + compresión multiescala juntos dan aspecto 'diseñado': usar uno u otro.
- Radios: NOVA, ~1/12 del lado corto de la imagen (32–128 px), amount 0,5, pendiente 1,5 en nebulosas y 2,0–2,5 en galaxias. Galaxias: [Anexo D](../anexos/D-flujos-por-tipo-objeto.md).
- Radios pequeños crean anillos oscuros alrededor de estrellas: aplicar siempre sobre la starless o con máscara de estrellas. La compresión multiescala con transformada mediana evita anillos oscuros en campos ricos en estrellas.

**Efecto Orton (resplandor suave), opcional** (29 nov 2026)

- **Qué es.** Se mezcla con la imagen una copia muy desenfocada de ella misma: lo brillante gana un brillo suave y luminoso (la nube parece más volumétrica), el relieve de escala grande sube y, según el modo, también la saturación, sin subir el grano (la copia desenfocada no tiene ruido). El precio: algo de nitidez fina y, si se pasa, aspecto «soñador» o sobresaturado. Es un realce **estético**, no una corrección.
- **Cuándo.** Opcional: si el usuario lo pide, o en nebulosas difusas (emisión, reflexión) que quedan duras tras el contraste. En galaxias, sólo suave (halo y brazos exteriores). En cúmulos, planetarias, restos de supernova e IFN no se recomienda. Casos y modo por tipo de objeto en el [Anexo D](../anexos/D-flujos-por-tipo-objeto.md#efecto-orton).
- **Dónde.** En no lineal, sobre la **starless** estirada (si no, a cada estrella le crece un halo), **después del contraste local y antes de la saturación** (luz suave y superponer ya saturan; la saturación se juzga después). Las estrellas se recombinan al final.
- **Comparar.** Modos: pantalla (aclara y rellena los huecos junto a lo brillante: el más etéreo), luz suave y superponer (con la copia aclarada, como el Orton de la fotografía: más relieve y color; superponer, más fuerte) y multiplicar (el Orton clásico: lo oscuro sigue oscuro, lo brillante brilla más, sin cambiar el tono). σ del desenfoque ≈ lado corto / 160 (25 px en una toma de 4000 px) y ×2,5; opacidad 0,5 (0,4–0,7 en luz suave). La mezcla va pesada por una puerta de luminancia (0 en el cielo, como el «blend if» de Photoshop) y se repone el detalle de < 4 px que el resplandor tapa; variante con toda la luminancia original repuesta (sólo resplandor de color). Puntos de partida de los tutoriales: pantalla 50 % y luz suave o superponer 70 % con σ 25 px; cada imagen prefiere un modo distinto, por eso se comparan todos con previa.
- **Medir.** Brillo del objeto, detalle fino conservado (≥ 0,85 de la entrada; 0,92 en galaxias), relieve de escala grande (32–256 px), saturación ganada (≤ +40 %: más es trabajo del paso de saturación), nivel y dominante del cielo (sin cambios) y recortes. Si ninguno cumple, no aplicar. Aunque uno cumpla, se elige a la vista con las previas (también la de partida).

**Mínimos siempre relativos a la entrada.** Un mínimo fijo de contraste o de estructura («el núcleo debe tener al menos X») lleva a sobreprocesar hasta alcanzarlo (textura en celdas y gusanos en el núcleo). Todo mínimo se expresa frente a lo que traía la imagen de entrada (p. ej. «≥ 0,75 de la estructura de la entrada»), y se acompaña de un máximo de amplificación (textura del núcleo ≤ ×3 la de la entrada: mediana de |L − media 3×3| en el núcleo, después / antes; > 3 = núcleo cocinado).

**Cometas** ([Anexo D](../anexos/D-flujos-por-tipo-objeto.md#cometas)).
- Coma interior y núcleo: compresión multiescala de 5 y de 4 capas, con máscara de luminancia. Se comparan las dos.
- Cola iónica: contraste local con límite de contraste alto y cantidad baja.
- Larson-Sekanina (filtro rotacional), sólo como variante de análisis con su nombre: nunca es la final.

**Control.** Tono del objeto sin girar más de 10° y píxeles muy saturados sin dispararse (versión neutra guardada); 100 % y en negativo (imagen invertida): bandas de color, anillos alrededor de estrellas, ruido moteado, bordes de máscara. Porcentaje de píxeles > 0,98 antes y después. Textura en altas luces: "conservar ≥ 60 %; < 40 % = textura aplastada". "Señales de sobreprocesado: aspecto 'diseñado' en vez de 'observado', transiciones nebulosa–fondo demasiado limpias, bordes 'ilustrados', pérdida de grano en zonas débiles → bajar el contraste local, quitar la compresión multiescala, curvas más suaves."
