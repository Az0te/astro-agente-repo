# Paso 5: Boost (curvas, contraste, saturación)

[← Índice](../SKILL.md) · Anterior: [Paso 4: Máscaras](04-mascaras.md) · Siguiente: [Paso 6: NoiseX](06-noisex.md)

**Por qué.** El boost es la parte estética: subir contraste local y saturación **sin fabricar detalle**. Todo lo que se añade aquí debe existir en los datos. "Más microcontraste no es más resolución; más saturación no es más exactitud de color".

**Curvas y saturación**

- Curva S suave en L; saturación de partida **S 0,5 → 0,6**.
- Método "empujar hasta el rechazo" (aescaffre): clonar y probar el punto medio de la curva S de saturación en pasos **0,58 → 0,63 → 0,68 → 0,73 → 0,78**; quedarse con el último sin bandas de color, tonos antinaturales, ruido de color amplificado, canales > 0,98 ni fondo teñido (sin máscara: **nebulosas 0,70–0,78; galaxias 0,63–0,70**; escala de aescaffre, no la de `saturacionCandidatos`). Anotar el valor ganador en el dossier.
- "No saturar con una dominante de fondo sin resolver (la amplifica); los núcleos de estrella ya recortados no recuperan color. Si el ruido de color del cielo es visible o el objeto llena el campo, mejor saturación selectiva por tono o con máscara que global."
- **En nebulosas, saturar a través de una máscara de luminancia** (0 en el cielo, 1 en lo brillante), probando 0,63 → 0,88: es la versión recomendada. Sin máscara, el ruido de color del cielo para la saturación en 0,63–0,68 y la nebulosa queda plana (con máscara llegó a 0,88 sin fallo). Siempre sobre la misma entrada, no sobre la ya saturada, y con el fondo ya bajado (cielo ≤ 0,08).
- Puntos de curva para levantar sombras sin quemar el objeto: `[[0,0.04],[0.04,0.12],[0.10,0.16],[0.20,0.24],[0.50,0.50],[1,1]]`; "las curvas S que hunden sombras matan esa señal". Oscurecer sombras sólo en el fondo verdadero y con transición suave (p. ej. 0,05→0,003, 0,10→0,015, 0,15→0,05).

**Elegir el color entre varias versiones** (Rafael, 11 nov 2026). El color no lineal es en parte estético: se generan copias desde la misma entrada, se miden igual y el usuario elige mirando las previas:

| Versión | Qué cambia |
|---|---|
| Neutra | nada (sin saturar): se guarda siempre como referencia |
| **Equilibrada (recomendada)** | saturación al fallo (arriba) |
| Viva | un paso más de saturación (+0,05) a través de la máscara de luminancia (el cielo no se tiñe) |
| Cálida / fría | equilibrada + curvas suaves de rojo y azul (±0,015 en medios tonos) ancladas en el cielo |
| Contraste suave / medio | equilibrada + curva S (±0,02 / ±0,04) anclada en el cielo |

Medidas de cada una: canales > 0,98, dominante y ruido de color del cielo, **tono del objeto y su deriva**, saturación media y **% de píxeles muy saturados**. Una versión que no cumple se puede elegir, pero se dice. Las curvas no mueven el cielo: su neutralidad es de la calibración de color (Paso 12 lineal). El color no lineal es interpretación, pero plausible: Hα rojo, OIII verde azulado, reflexión azul, polvo pardo, estrellas blancas o de su color, sin dominante en el fondo.

**Medidas de color** (umbrales orientativos):

- **Deriva de tono.** Saturación y curvas cambian la croma, no deberían girar el tono del objeto: más de 10° entre dos pasos no lineales es una deriva (curvas por canal, máscara mal hecha, dominante). Se mide en los píxeles del objeto (percentiles 70–99,5 de la luminancia).
- **Mapa de saturación.** % de píxeles con señal y croma > 0,8. Si se dispara (más del 5 % o el doble que la neutra), la saturación se ha pasado aunque los canales no recorten.
- **Saturación selectiva por tono.** Cuando falta un solo color (Hα rojo, OIII cian) y la global ya para, subir sólo ese tono con una campana de ±30° (cantidad 0,3; negativa para desaturar un tono que se sale del gamut), con máscara de luminancia si el cielo tiene ese tono.

**Núcleo de galaxias, antes de saturar.** Si el estirado deja el núcleo como una meseta de más de 3 px de radio (la que mide `nucleoCandidatos`) o se ve plano, comprimir el rango dinámico sólo dentro de una máscara de bulbo (luminancia de gran escala > 0,35, rampa de 0,25), mezclado al 60 %; medir la meseta, anillos oscuros nuevos en el perfil radial y el brillo que pierde el bulbo. A pleno, o con contraste local de radio grande sobre el bulbo, salen anillo oscuro y bulbo plano; sin este paso, en una galaxia grande quedó una meseta de 22 px, con él, 1 px. El contraste local del disco va después, con máscara galaxia × (1 − bulbo). Comparar compresiones con la misma máscara y mezcla (SASpro: la propia frente a WaveScale HDR, en `nucleoCandidatos`; Siril: `hdrCandidatos`) y quedarse con la de menos meseta sin anillos ni bulbo plano.

**Núcleo blanco.** Los estirados de medios tonos y la compresión fuerte dejan blanco el núcleo aunque no recorte. Medida: saturación mediana del núcleo; < 0,04 = blanco; en galaxias de referencia, 0,06–0,18. La compresión no debe dejarlo blanco si antes tenía color. Sin herramienta para recuperarlo: no improvisar código; preferir candidatos que conservan el color (hiperbólico en luminancia; en Siril, `hdrCandidatos`).

**Nivel del fondo.** El estirado deja el cielo en ~0,10 para comparar métodos, pero entregado así queda gris y plano. Justo después de montar la paleta (o de estirar la starless) y **antes del contraste y la saturación** (con el cielo teñido la saturación se bloquea), `fondoCandidatos` baja el cielo a **0,015–0,05**, neutro y sin llevar a 0 más de un 5 % de píxeles nuevos, con las variantes «+ medios» (conserva la señal sobre el cielo) y «+ rango» (abre una imagen oscura y plana: p99 ~0,40); descarta la que tiñe la franja débil (p10–p30) más de un 3 %. No se le pasan `cielos` ni `ceros_max`, y se llama una vez. **Planitud** (esquinas y bordes frente al cielo, máx 0,010): si no es plano, recomienda antes un «aplanado» (membrana fuera del objeto) o el recorte del borde y se vuelve a llamar; si no baja de 0,02, volver al gradiente lineal (Paso 9). **Cometas**: cielo ~0,10, `fondoCandidatos(tipo='cometa')`.

**Cómo hacerlo:** en Siril, [Anexo I](../anexos/I-siril.md); en SASpro, [Anexo K](../anexos/K-saspro.md).

**Realce del fondo débil y de las estructuras oscuras**

- **Fondo débil.** Sobre la starless, antes del contraste local y del denoise final, con nebulosidad débil extensa, IFN, polvo o colas apagadas **y señal confirmada** (Paso 1 lineal, Anexo D). Suma la gran escala a través de una máscara invertida de luminancia: levanta lo débil sin quemar lo brillante ni realzar el ruido fino. No usarlo si el fondo es sólo ruido o queda gradiente: lo amplifica.
- **Estructuras oscuras.** Sobre la starless (con estrellas crea anillos), en nebulosas oscuras, bandas de polvo o filamentos oscuros sobre emisión, con buena SNR: oscurece sólo lo más oscuro que su entorno de gran escala. Mirar antes la máscara: si es ruido moteado o rodea bordes brillantes ("en una nebulosa de emisión y reflexión salía dominado por ruido moteado y creaba bordes oscuros"), deshacer y usar contraste local con máscara.

**Qué rompe cada operación** (estudio de perturbación en una galaxia): la compresión multiescala es la principal fuente de **moteado** (+57 %); la máscara de enfoque sube el **grano un 50 %**. Consecuencias: el NXT va **después** de cada contraste local o nitidez; la saturación se juzga **después** del tono y del contraste local (la mueven entre −17 % y +20 %); y el punto negro del cielo «mejora» la separación un 21 % sin añadir nada: medir siempre también el nivel del cielo. Si hay L, reducir su ruido antes e inyectarla a ≤ 0,15.

**Levantar lo débil sin escalón.** Un realce a través de una máscara umbralizada deja meseta y borde con forma de máscara. Mejor que la imagen sea su propia máscara: `$T + k·(gran escala de $T)` o una curva por intensidades (GHS con SP en el nivel de lo débil y LP en el cielo); si se usa máscara, difuminada más allá del borde. En el disco exterior de una galaxia no subir saturación en lo muy oscuro (ganancia ≤ ×2,5 por debajo de 0,06): sale una «cúpula» parda.

**Brazos débiles de galaxias** (17 dic 2026). Lo débil (brazos exteriores, halo, polvo suave sobre el cielo) no lo sube el contraste local: en M31 Rafael lo pidió en las tres mejores. Después del contraste, `brazosDebilesCandidatos`: sube esa señal ×1,3–×1,85 y le da contraste de escala media, con un peso 0 en el cielo que decae suave hacia el disco (sin invertir el brillo; la banda sale del ruido del cielo y del objeto de cada imagen). Límites: ruido del cielo ≤ ×1,10, cielo ±0,004, lo brillante ±0,01. Suave, medio y fuerte con previa: elige el usuario.

**Contraste local**

- **Comparar.** `contrasteCandidatos`: CLAHE, ondículas, máscara de enfoque y escala grande (banda de 16–256 px de la luminancia, pesada por la señal, ×1,5 y ×2; Siril, además, curvas en S por zonas; SASpro, Texture Clarity y su descomposición multiescala). Gana el que más sube el contraste (`contraste_ganado_pct`) sin subir el ruido del cielo más de un 25 %, sin mover el cielo más de 0,03 ni quemar; si ninguno cumple, no tocar la imagen. En una nebulosa de emisión y reflexión ganó el radio 64 (contraste +15 %, ruido ×1,18); el 128 subía el ruido ×1,35.
- Límites prácticos (aescaffre): amount > 0,5 ya parece artificial; pendiente ~1,5–1,8 (≥ 2,0 artefactos); una sola pasada suele bastar; contraste local y compresión multiescala juntos dan aspecto 'diseñado': uno u otro.
- Radios: NOVA, ~1/12 del lado corto (32–128 px), amount 0,5, pendiente 1,5 en nebulosas y 2,0–2,5 en galaxias. Galaxias: [Anexo D](../anexos/D-flujos-por-tipo-objeto.md).
- Radios pequeños crean anillos oscuros alrededor de estrellas: siempre sobre la starless o con máscara de estrellas.

**Efecto Orton (resplandor suave), opcional** (29 nov 2026)

- **Qué es.** Mezclar la imagen con una copia muy desenfocada de ella misma: lo brillante gana brillo suave y volumen, sube el relieve de escala grande sin subir el grano; cuesta algo de nitidez fina y, si se pasa, aspecto «soñador». Realce **estético**, no corrección.
- **Cuándo.** Si el usuario lo pide, o en nebulosas difusas que quedan duras tras el contraste; en galaxias, sólo suave. Casos y modo por tipo de objeto: [Anexo D](../anexos/D-flujos-por-tipo-objeto.md#efecto-orton).
- **Dónde.** Sobre la **starless** estirada (si no, cada estrella gana un halo), **después del contraste local y antes de la saturación**.
- **Comparar** con `ortonCandidatos` los modos pantalla (etéreo), luz suave y superponer (más relieve y color) y multiplicar (lo brillante brilla más sin cambiar el tono), con previa de todos y de la de partida.
- **Medir.** Detalle fino conservado (≥ 0,85 de la entrada; 0,92 en galaxias), relieve de escala grande, saturación ganada (≤ +40 %), cielo sin cambios y recortes. Si ninguno cumple, no aplicar; aunque uno cumpla, elige el usuario a la vista.

**Mínimos siempre relativos a la entrada.** Un mínimo fijo («el núcleo debe tener al menos X») lleva a sobreprocesar hasta alcanzarlo (textura en celdas y gusanos en el núcleo). Todo mínimo se expresa frente a la entrada (p. ej. «≥ 0,75 de la estructura de la entrada»), con un máximo de amplificación (textura del núcleo ≤ ×3 la de la entrada: mediana de |L − media 3×3| en el núcleo, después / antes; > 3 = núcleo cocinado).

**Cometas:** [Anexo D](../anexos/D-flujos-por-tipo-objeto.md#cometas), punto 8.

**Control.** Tono del objeto sin girar más de 10° y píxeles muy saturados sin dispararse (versión neutra guardada); 100 % y en negativo: bandas de color, anillos alrededor de estrellas, ruido moteado, bordes de máscara. Porcentaje de píxeles > 0,98 antes y después. Textura en altas luces: "conservar ≥ 60 %; < 40 % = textura aplastada". "Señales de sobreprocesado: aspecto 'diseñado' en vez de 'observado', transiciones nebulosa–fondo demasiado limpias, bordes 'ilustrados', pérdida de grano en zonas débiles → bajar el contraste local, quitar la compresión multiescala, curvas más suaves."
