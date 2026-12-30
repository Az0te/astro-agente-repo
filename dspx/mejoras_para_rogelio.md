# Mejoras para DSPX (para Rogelio, Deep Sky Colors)

Notas de uso del MCP de DSPX (Beta 58) desde Claude: mejoras 1–38 y R1–R7 (R3 retirada). La numeración es la misma que en la copia del proyecto y en `propuestas_tecnicas_rogelio.md`.

## 1. Casilla «Permitir» en las tarjetas de aprobación (30-dic-2026)

Cada cambio que propone el agente (open_image, run_process, save_image, undo, rename, máscaras…) abre una tarjeta de
aprobación en DSPX. Solo para abrir un master y leerlo ya hay que aprobar a mano, y en un procesado de muchos pasos se
convierte en un clic tras otro.

Propuesta: una casilla en la propia tarjeta, del tipo
«☐ Permitir siempre este tipo de acción a esta conexión (hasta que se desconecte)», separada por tipo de acción
(abrir archivos / aplicar procesos / guardar). Hoy existen «aplicar sin preguntar» y las carpetas de confianza, pero
solo se activan en Preferencias, no desde la tarjeta en el momento.
(Nota: `propose_plan` ya cubre parte, con una ruta aprobada de una vez; pero solo para los pasos de esa ruta y con un
máximo de 3 ejecuciones por paso.)

## 2. Chat integrado y proveedor de IA local (30-dic-2026)

DSPX solo atiende a agentes externos por MCP: no tiene chat propio para pedirle cosas en lenguaje natural ni opción de
IA local. Propuesta: un chat en el panel Asistente de IA con proveedores elegibles: un servidor local
OpenAI-compatible (Ollama, llama-server, LM Studio: URL, modelo y contexto) y, opcionalmente, una clave de API (Claude u
otros). Por dentro, las mismas herramientas y tarjetas que el MCP, con la guía de DSPX como instrucciones del sistema.
Un modelo local hace falta para quien no quiere mandar datos fuera, y con una GPU de 24 GB (7900 XTX) un Qwen de ~30B
cabe entero.

## 3. Información del objeto en la comprobación de la imagen (30-dic-2026)

Una casilla u opción en `check_image` (y en el Image Check) para consultar qué hay en el campo a partir de la
astrometría: Wikipedia, SIMBAD/NED y catálogos de nebulosas (Sh2, LBN, LDN, vdB), además de Messier/NGC/IC, que DSPX ya
usa en el Finding Chart. Así la comprobación sabría qué debería verse: Hα débil, polvo o IFN, nebulosas oscuras, el
tamaño del objeto y las galaxias satélite. Y podría avisar si un gradiente o una separación de estrellas se ha comido
algo que el catálogo dice que está ahí (cruzando con `test_significance`). DSPX ya tiene el solver, Gaia y
`SurveyOverlay` (hips2fits): falta la parte de «qué objetos hay y qué cabe esperar de ellos».

## 4. Candidatos de un proceso en una sola propuesta (30-dic-2026)

Nuestro método compara 4–6 ajustes de un mismo paso (gradiente, estirado, ruido…) con métricas y previas antes de
elegir. Hoy cada ajuste es un `run_process` con su tarjeta, y una ruta solo deja 3 ejecuciones por paso.
Propuesta: `run_candidates(image, process, [settings…])` que genere cada candidato en una imagen nueva (o virtual),
devuelva el `report` de cada uno y una plancha, y deje aplicar el elegido con una sola aprobación.

## 5. Previa: aviso claro y sin coste de licencia (30-dic-2026)

`get_preview` devuelve `consent_declined` porque «Pictures of images» está en *Never* en Preferencias. El mensaje lo
explica, pero sería mejor una tarjeta que ofrezca activarlo. Además, cada previa cuenta como exportación para la
licencia: una miniatura de ≤ 1024 px para el asistente no debería contar.

## 6. Filtros en la biblioteca de curvas (30-dic-2026)

Faltan el **Antlia Triband RGB Ultra II** (la cabecera FILTER ya lo nombra y `get_depth_report` avisa de que la curva no
cuadra) y los **Astrodon** LRGB serie E y Ha/OIII/SII de 3 nm. Añadirlos a SPCC, EmissionLineUnmixing y DepthReport.

## 7. Copia de imagen desde el MCP (30-dic-2026)

No hay un `duplicate_image` en el MCP (ni `Image.copy` en los scripts). Para probar candidatos sobre copias hay que
abusar de PixelMath (que siempre pregunta) o de las salidas a «imagen nueva» de cada proceso. Una copia ligera
(clonar documento) sin tarjeta, o con una sola, ayudaría.

## 8. Métricas propias en `check_image` (30-dic-2026)

Poder registrar checks propios (un script que devuelva valor, límite y veredicto) para que salgan en el `report` de
cada `run_process`: por ejemplo, bordes a varias escalas, manchas de color o el porcentaje de estrellas visibles.

## 9. Background Extraction «polinomio fuera del halo + crominancia» (30-dic-2026)

Nuestro extractor que mejor funciona en galaxias grandes: una elipse del objeto calculada por momentos, el halo
excluido del ajuste del polinomio y una segunda pasada solo de crominancia (R−G y B−G) con un spline de placa delgada
suave. En M31 deja `manchas_color` en 0,015, frente a 0,047 con un polinomio de grado 1. Propuesta: añadirlo como modo
de Background Extraction.

## 10. Cadena polinomio + segunda pasada suave, y bordes por máscara (30-dic-2026)

Un modo o receta que encadene un polinomio de grado bajo con una segunda pasada suave (GraXpert IA con poca fuerza, o
cielo con máscara fuera del objeto y de los bordes), y que después compruebe los bordes a varias escalas.

**Importante (Rafael): es uno de los gradientes que más uso en Bortle alto, 8 o 9 (en mi caso, Valencia ciudad).**
Con un gradiente tan fuerte, un solo método nunca basta: el polinomio quita lo grueso sin comerse la galaxia y la segunda pasada limpia lo que queda en bordes y esquinas.

## 11. Diagnóstico de manchas de color tras el gradiente (30-dic-2026)

Un check en `check_image` que, tras quitar el gradiente, busque manchas de color y distinga artefacto de señal (por
ejemplo, un hueco en un solo canal frente a una nebulosa real que aparece en todos).

## 12. `dspx.new` con la cabecera y la astrometría de otra imagen (30-dic-2026)

Ahora: una imagen hecha en un script con `dspx.new(w, h, c)` sale sin palabras clave FITS ni solución astrométrica. El
candidato de gradiente de M31 que guardamos así no pudo ir a la SPCC: hubo que repetir el script escribiendo sobre la
propia imagen para que conservara la cabecera.
Propuesta: `dspx.new(like=img)` o `Image.copy_metadata(img)`, que copie las palabras clave, las propiedades y la
solución astrométrica.
Por qué: cualquier script que genere variantes, para candidatos o para comparar, las necesita listas para la SPCC, el
Plate Solve o la profundidad.

## 13. Rutas que siguen a la imagen nueva de un paso (30-dic-2026)

Ahora: una ruta (`propose_plan`) es para una sola imagen. Si un paso crea una imagen nueva (Background Extraction con
`replaceTarget: false`, Deep Sharpen o Deep Star Removal con *New image*), los pasos siguientes sobre esa imagen
quedan fuera de la ruta y hay que proponer otra. En M31 han hecho falta 3 rutas para llegar al lineal.
Propuesta: que un paso de la ruta pueda decir «sigue sobre la imagen que crea este paso», o que la ruta herede el
permiso para las imágenes que crea.
Por qué: es la forma natural de comparar candidatos (cada uno en su imagen) y seguir con el elegido.

## 14. Más memoria para deshacer dentro de un script (30-dic-2026)

Ahora: dentro de un script, `dspx.undo()` guarda como mucho 2 GiB de estados. Con un master de 6173×4079 en color
(~300 MB por copia) se pierden estados en un barrido de 7 candidatos (aviso «the oldest were dropped»).
Propuesta: el límite como ajuste en Preferences > Scripts, o un `dspx.checkpoint(keep=1)` que solo guarde el estado
de partida.
Por qué: los barridos de candidatos siempre vuelven al mismo punto de partida.

## 15. Cerrar imágenes desde el MCP (30-dic-2026)

Ahora: el MCP abre y crea imágenes (`open_image`, procesos con imagen nueva), pero no las puede cerrar. En la pasada de
M31 quedaron abiertas 8 entre candidatos y versiones descartadas.
Propuesta: `close_image(image, discard: true)`, con tarjeta si la imagen tiene cambios sin guardar.
Por qué: comparar candidatos llena el espacio de trabajo y gasta memoria (~300 MB por imagen).

## 16. Deep Star Removal: proteger el núcleo de la galaxia (30-dic-2026)

Ahora: en M31 lineal, Deep Star Removal toma el núcleo por una estrella. Con «Heal large star areas» activado (por
defecto) lo cambia por un disco plano de relleno; en una caja de 130×120 px del núcleo la mediana R baja de 0,0061 a
0,0011. Desactivado, deja un hueco al nivel del cielo (0,00024). La recombinación screen lo devuelve, pero la starless no
se puede estirar ni limpiar sola sin ese defecto. También curó una estrella falsa al sur del núcleo, que dejó una mancha
redonda.
Propuesta: una casilla «Proteger el objeto»: no quitar ni curar lo que esté por encima de un nivel de significancia a
gran escala (la Significance Map ya lo calcula), o usar el contorno de la galaxia de la astrometría (PGC/NGC) como
máscara. Como mínimo, no curar áreas que sean más anchas que el PSF por un factor grande, como núcleos o galaxias
pequeñas (M32).
Por qué: en galaxias es el fallo más común de cualquier quitaestrellas (StarNet hace lo mismo). Nuestra guía lo
resuelve con una máscara del núcleo hecha a mano.
Dato añadido (30-dic): también se comió **M32** (mediana 0,00046 → 0,00027): una galaxia compacta y entera, no solo un
núcleo. Rafael lo vio en la starless como «agujero oscuro en el núcleo» y una mancha bajo la galaxia. Con una máscara
automática (círculo con el radio hasta donde el DSR quitó luz extensa: 180 px en M31, 56 en M32) y las estrellas de
delante quitadas aparte, el núcleo queda entero: mediana 0,00612 frente a 0,00615 del lineal, el mismo pico (0,0705) y
ningún hueco en 40 estrellas grandes. El script está en dspx/scripts/estrellas_nucleo.py. Lo útil sería que esa
protección viniera de serie en Deep Star Removal: una casilla «Proteger galaxias» que use el catálogo (PGC/NGC), con la
astrometría que la imagen ya tiene.

## Ruido (denoise)

Revisado con describe_process de NoiseXTerminator, Noise Reduction, Multiscale TGV Denoise y GraXpert Denoise
(30-dic-2026).

**R1. Candidatos de ruido en una propuesta.** Ahora ninguno de los cuatro tiene salida *New image*: cada candidato es
aplicar, medir y deshacer, con una tarjeta en cada paso. En M31 hicieron falta 6 tarjetas para 3 candidatos. Propuesta:
salida *New image* en los cuatro y un paso de ruta con variantes (0,3/0,5/0,7, 0,5×2, 0,7×2; preajustes distintos en
lineal y estirada) y una plancha al 100 % de cielo y detalle.

**R2. Ruido quitado frente a detalle perdido.** Ahora residual_structure da un solo número (en M31: NXT 0,5 → 0,47σ;
NXT 0,7 → 0,67σ; Noise Reduction 0,6 → 0,19σ) y no dice dónde. Propuesta: en el informe, % de ruido quitado en el cielo,
% de detalle perdido en la galaxia y test_significance sobre la imagen diferencia (lo que salga significativo es señal
quitada). Nuestra medida simple daba 0 % hasta con NXT 0,9.

**R3 (retirada). Separar luminancia y color, y color de baja frecuencia.** *Ya existe*: NoiseXTerminator tiene «Intensity/Color
Separation» y «Frequency Separation» (con Denoise LF Color), Noise Reduction tiene «Chrominance» y TGV tiene
«Chrominance». La retiro.

**R4. Denoise con máscara de señal automática.** *Existe en parte*: Multiscale TGV Denoise tiene «Local Support» en modo
Significance (umbral en σ y rampa); Noise Reduction tiene «Noise map», protección de estrellas y de detalle. Hacerlo a
mano para NoiseX o GraXpert también se puede (Significance Map → set_mask). Ajustada: solo falta la misma casilla de
máscara de significancia en NoiseXTerminator y GraXpert Denoise, con la rampa «fuerte en el cielo y 0 desde cielo+20σ».

**R5. Preajustes de lineal y de estirada.** No existen. Propuesta: lineal con 0,5–0,7 o 2 pasadas; estirada con
0,3/0,5/0,3×2. Elegir el preajuste según la etapa que DSPX ya detecta (judged_as).

## 17. «Aprobar todos» en rutas y tarjetas (30-dic-2026)

Ahora: en una ruta, cada paso se marca a mano y se elige su modo (Auto/Ask/Review) uno a uno. Las tarjetas sueltas del
mismo asistente se aprueban una por una: abrir, deshacer, guardar.
Propuesta:
- Una casilla maestra «Marcar todos» con un modo para todo el grupo (Auto/Ask/Review).
- Un botón «Aprobar todas las pendientes» para las tarjetas sueltas del mismo asistente, mostrando la lista antes.
Por qué: la pasada de M31 hasta el lineal duró unos 90 min y casi todo fue aprobar tarjetas; los procesos tardan
segundos.
Caso real (30-dic, captura de Rafael): un plan de 7 pasos de NoiseXTerminator sobre M31 venía con las 6 casillas y 6
desplegables de modo uno por uno. Además, «Aprobar plan» no cubría el guardar ni el deshacer de cada candidato, que
seguían pidiendo su propia tarjeta. Propuesta concreta: el desplegable del grupo («Noise») debe cambiar el modo de
todos sus pasos de una vez, y un plan aprobado en Auto debe incluir sus guardados en la carpeta de trabajo y sus
deshacer.

## 18. RC Astro (NoiseX, BlurX, StarX) desde los scripts (30-dic-2026)

Ahora: un script en modo seguro puede lanzar GraXpert con `dspx.run`, pero no NoiseXTerminator, que responde «DSPX has
no process NoiseXTerminator». Desde el MCP sí funciona.
Propuesta: los procesos de RC Astro disponibles también en `dspx.run`. DSPX ya comprueba el SHA-256 de rc-astro.exe.
Por qué: los candidatos de ruido (NXT 0,5 / 0,7 / 0,5×2 / 0,7×2) son justo lo que conviene medir en un script, con una
sola aprobación. Sin esto son 4 aplicaciones, 4 copias guardadas y 4 deshacer.

## 19. «Gradiente de bordes» y «modelo del cielo con máscara» como segunda pasada de Background Extraction (30-dic-2026)

Ahora: Background Extraction ajusta un único modelo (polinomio o spline) en todo el campo. No hay forma de corregir
solo los bordes y las esquinas, ni de rehacer el cielo después con una máscara de cielo verdadero.
Propuesta: dos modos nuevos, pensados para encadenarse después del primer extractor:
- **Gradiente de bordes.** Un modelo liso (suavizado a 1/16 del lado) ajustado solo con cielo, que se aplica con peso 1
  hasta el 4 % del lado menor y baja a 0 en el 20 %. No toca el centro del campo.
- **Cielo con máscara.** Busca las cajas de cielo de verdad: fuera las estrellas y el halo, rechazo asimétrico (+2σ
  arriba, −4σ abajo) frente a una superficie de grado 3, y fuera también las vecinas de las rechazadas. Rellena el
  objeto con la media local de ese cielo, suavizada a 1/15, y lo resta en todo el campo para que no quede escalón en el
  borde del objeto.
Datos (M31 HDR, 30-dic, medidos dentro de DSPX con un script):
| Tras «fuera del halo + croma» | Objeto quitado | Irregularidad del cielo |
|---|---|---|
| nada más | −0,3 % | 0,111 |
| + bordes | 0,3 % | 0,050 |
| + cielo con máscara | 0,7 % | 0,051 |
| + bordes + cielo con máscara | 0,9 % | 0,042 |

Tras GraXpert IA 0,5, «+ bordes + cielo con máscara» baja la irregularidad de 0,092 a 0,040. En PixInsight y SASpro
(16-nov) el ganador en M31 fue también «extractor + bordes + cielo con máscara».
Cuándo no: si la nebulosa llena el campo (IC 1396), las «cajas de cielo» son nebulosa y el modelo la aplana un 18–63 %.
Por eso solo se encadena cuando el objeto deja cielo libre: DSPX ya lo sabe por la proporción de cajas rechazadas.
Código de referencia (numpy, MIT): sas/herramientas/cielo.py del repositorio astro-agente-repo.

## 20. Plano en las celdas más oscuras, para nebulosas que llenan el campo (30-dic-2026)

Ahora: si la nebulosa o el polvo llenan el campo, el muestreo automático no encuentra cielo. La spline o el polinomio
acaban ajustando la propia nebulosa y la aplanan.
Propuesta: un modo «Plano en lo más oscuro». Un plano por canal, solo de grado 1 y sin término constante (conserva el
nivel), ajustado en el 25 % de celdas de 64 px más oscuras con rechazo a 3σ.
Datos (IC 1396 banda estrecha, 16-nov): fue lo que más se pareció a SRGC, la corrección con referencia de survey. La
distancia a SRGC en Hα fue 2,6, frente a 10,4 del plano en cajas de cielo; en OIII 0,88 frente a 1,07, en SII 1,18
frente a 2,08 y en Hβ 1,02 frente a 1,73. No aplanó nada de la nebulosa.
Por qué: es el caso en que fallan todos los extractores automáticos (también GraXpert IA). Es sencillo de añadir: unas
20 líneas en cielo.plano_oscuras.

## 21. Corrección con referencia de survey (como SRGC de SASpro) (30-dic-2026)

Ahora: no existe. Con la astrometría que la imagen ya tiene, se puede pedir un mosaico de referencia (NSNS, o
DSS/Pan-STARRS) del mismo campo y quedarse con la diferencia de gran escala como gradiente.
Datos (16-nov, nuestra comparación): en M31 no se llevó nada de galaxia (0 %; desnivel 0,008). En IC 1396 fue, con el
polinomio 1, lo único que no aplanó la nebulosa. Se usó con 500 muestras y exclusión del 15 %: con el 50 % por defecto
estropeaba el color de M31.
Por qué: es la única referencia externa de qué es gradiente y qué es señal. Necesita red (la tiene DSPX, no los
scripts).

**R6. Noise Reduction que iguale el ruido de los canales.** En M31 lineal, Noise Reduction 0,6 con crominancia 0,5
dejó el ruido al 40 % en R y G pero al 56 % en B. La relación brazo/ruido en B salió 9, frente a 15,7 en R. El propio
registro de DSPX ya mide un ruido de banda distinto por canal (B ×2,26–3,53, frente a ×1,56–2,26 en R). Propuesta: una
opción «Igualar canales» que use esa medida para dar más fuerza al canal más ruidoso, de modo que los tres acaben con
el mismo ruido relativo.

**R7. Fuerza por objetivo («deja el X % del ruido» o «pierde como mucho el Y % del detalle»).** Ahora se da una
fuerza (0,5, 0,7…) y el resultado depende de la imagen. En M31, NXT 0,5 dejó el 50 % del ruido y NXT 0,7 el 31 %. Una
fuerza fija no garantiza nada: en el lineal, nuestra regla es no bajar del 25 % del ruido ni perder más del 10 % del
detalle. Propuesta: un modo de objetivo que busque la fuerza (bisección con 2–3 pruebas en una zona de la imagen)
hasta cumplirlo. Detalle medido como en R2.

## 22. Ajustes de curva desde los scripts (Saturation, Curves) (30-dic-2026)

Ahora: `dspx.run("Saturation", HS=[{"x": 0, "y": 0.3}, ...])` falla con «a setting cannot be a dict». La primera vez
el script se paró a medias, y el paso quedó en el historial. Con pares `[[x, y], ...]` sí funciona.
Propuesta: aceptar en `dspx.run` la misma forma que devuelve `describe_process` (lista de objetos con x e y), o decir en
el error cuál es la forma válida.

## 23. Stretch Fusion: proteger el núcleo de una galaxia por defecto (30-dic-2026)

Ahora: con el nivel de luces por defecto (highlightTarget 0,85), el núcleo de M31 se quema: meseta de 18 px a 1,0.
Con 0,70 quedan 2 px y con 0,60, 0 px (pico 0,88), y los brazos apenas bajan (0,221 → 0,199).
Propuesta: medir la meseta del objeto más brillante antes de fusionar y bajar el nivel de luces hasta que no quede
meseta, o avisar en el informe («núcleo quemado: N px a 1,0»).
Dato extra: con el mismo ruido del cielo (≈ 0,27 relativo), Stretch Fusion 0,60 ganó a nuestro GHS al fallo: 0,01 %
de negros nuevos frente a 0,06–0,23 %, y núcleo sin quemar frente a 3,4 px. Es un buen proceso.

## 24. Saturation con protección del cielo (30-dic-2026)

Ahora: Saturation sube por igual el cielo y el objeto. En M31 estirada, +30 % subió la saturación del cielo de 0,28 a
0,34, y +60 % a 0,40 (ruido de color). Nuestra saturación con máscara de luminancia y rampa sobre el cielo, con la misma
ganancia en los brazos, deja el cielo en +0,003.
Propuesta: una casilla «Proteger el cielo», con el nivel de cielo medido y la máscara de luminancia
(medidas.saturar, MIT), y un tope para el núcleo de galaxia. En M31, a partir de k 0,5 el bulbo salía salmón (0,32–0,38
de saturación, frente a 0,16 en la HDR_v2).

## 25. Multiscale Sharpen tras reducir ruido (30-dic-2026)

Ahora: el umbral se mide por capa con sus propios coeficientes. Tras NoiseX, las capas finas tienen tan poco ruido que
el umbral de 3σ apenas deja pasar nada: capas 2–4 a 1,6/1,35/1,1 dieron +0,3 % de detalle fino. Local Contrast textura
20 dio +28 %, pero también +29 % de ruido del cielo.
Propuesta: opción de medir el ruido de referencia en el cielo (o en la imagen antes del denoise), o un aviso en el
informe cuando el resultado casi no cambia la imagen.

## 26. Abrir una segunda imagen dentro de un script (30-dic-2026)

Ahora: en modo seguro un script solo lee su carpeta. Para recombinar la starless con su capa de estrellas tuve que
pasar la capa a un .npy dentro de la carpeta del script (300 MB).
Propuesta: `dspx.open(ruta)` (solo lectura) para las imágenes ya abiertas en DSPX o para las de la carpeta de trabajo
(--work), sin salir del modo seguro.

## 27. Deep Star Removal convierte las galaxias satélite en estrellas (30-dic-2026)

Ahora: en M31 (lineal tras deconvolución), Deep Star Removal deja en la starless sólo el 9 % del núcleo de M31, el 1 %
del de M32 y el 71 % del de M110; el resto se va a la capa de estrellas. Al recombinar, M32 y M110 parecen estrellas
(punto sobre un disco) y la máscara que hace falta para devolver la luz deja anillos y un disco con borde marcado
(salto radial de hasta 1 000 σ). StarNet2 y StarXTerminator, con los mismos datos, dejan los tres núcleos al 92–101 %.

Propuesta: que Deep Star Removal detecte los objetos extensos antes de quitar (perfil radial que no es una PSF, o
catálogo: con la astrometría, las galaxias de HyperLEDA/NGC del campo) y no los toque, o al menos que lo avise.

## 28. Comparar quitaestrellas en una sola propuesta (30-dic-2026)

Ahora: para elegir entre Deep Star Removal, StarXTerminator y StarNet2 hay que lanzar cada uno, guardar y comparar a
mano. Propuesta: un proceso «Comparar separación» que corra los disponibles sobre la misma imagen y enseñe una plancha
(starless y estrellas por zona: núcleos, estrellas brillantes y medias) con métricas: núcleo que queda en la starless,
halos residuales (anillo 6–20 px frente a 30–45 px, en σ) y salto radial en los bordes. El usuario elige uno.

## 29. `--run-script` en otra instancia: el usuario no ve nada (30-dic-2026)

Ahora: un script lanzado con `DSPX.exe --run-script` corre en una instancia aparte; el usuario, con DSPX abierto, no ve
el progreso ni el resultado, y parece que se ha colgado (nos pasó: «¿se colgó?», «no me sale nada»). Propuesta: opción
para que el script corra en la ventana del usuario (como cola de trabajos, con su barra de progreso en el panel) o, al
menos, que al acabar se abran sus resultados en la ventana del usuario con una sola aprobación.

## 30. `check_image`: meseta y recortes por canal (30-dic-2026)

Ahora: `check_image` mide recortes en luminancia. En la v1e de M31 el estirado GHS en modo luminancia llevó el canal R
del bulbo a 1 en 71 px (una meseta plana) sin ningún aviso, porque la luminancia quedaba por debajo de 0,95. Propuesta:
medir la meseta y los recortes por canal (píxeles con el canal máximo ≥ 0,98, conexos, en el objeto) y avisar en cuanto
un canal se aplana aunque la luminancia no.

## 31. StarNet2 desde los scripts y aviso si no está configurado (30-dic-2026)

Ahora: `dspx.run("StarNetStarRemoval", …)` falla si StarNet2 no está configurado en Preferencias, y el CLI de StarNet2
2.6.2 sólo acepta TIFF de 8/16 bit (los de 32 bit dan «Unsupported image bit depth»). Propuesta: que DSPX encuentre el
StarNet2 que ya tiene instalado Siril (por ejemplo `…\Siril\starnet2_*\starnet2.exe`) y, en lineal, haga él el
estirado MTF reversible a 16 bit (lo hicimos así: sombras −2,8 MAD, fondo 0,25, inverso exacto; 45 s en 6 173×4 079).

## 32. Estirado de estrellas que conserve el color sin anillos en los núcleos saturados (30-dic-2026)

Ahora: el arcsinh por canal deja las estrellas medias con poco color (saturación 0,36 frente a 0,77 en la referencia).
Un arcsinh en luminancia con el mismo factor en los tres canales conserva el color, pero en las estrellas brillantes
recortadas deja un anillo de color puro (rojo) alrededor del centro blanco. Lo resolvimos pasando del uno al otro con un
smoothstep sobre la luminancia estirada (0,35 → 0,85): centro blanco, borde con su color. Propuesta: que el estirado de
la capa de estrellas tenga un modo «conservar color» con esa transición.

## 33. Alinear canales (dispersión atmosférica) antes de estirar estrellas (30-dic-2026)

Ahora: en M31 la capa de estrellas tenía R desplazado −0,16…−0,27 px en vertical respecto a G y B +0,07…+0,12 px
(variación suave en el campo, típica de dispersión atmosférica a poca altura). Al estirar conservando el color, las
estrellas medias salían con un borde rojo a un lado. Propuesta: un proceso «Alinear canales» que mida el centroide por
canal en miles de estrellas, ajuste un plano por componente y desplace R y B con interpolación cúbica (lo hicimos así:
de 0,21 px a 0,002). BlurX con sharpen de estrellas 0,6 ya lo reduce a 0,045 px.

## 34. Tarjeta de `open_image` que se queda colgada (30-dic-2026)

Ahora: una tarjeta de abrir (job-44, v1f de M31) se quedó en «waiting» más de una hora. Rafael no la veía («ábrela»,
dos veces) y `list_images` mostraba que no se había abierto nada. Al retirarla y proponer otra igual, la segunda sí le
salió y la aprobó. `get_status` no dice cuántas tarjetas hay pendientes ni si están a la vista. Propuesta:
`get_status.pending_cards` (con id y si está visible), que la tarjeta pendiente salga siempre arriba en el panel, y una
caducidad configurable con un aviso al asistente.

## 35. Métricas de estrellas en `check_image` (30-dic-2026)

Ahora: `check_image` no dice nada de las estrellas de una imagen final. Lo que nos sirvió para acercarnos a la imagen
que le gusta a Rafael: el % de estrellas visibles (pico − anillo de 8–12 px ≥ 0,10), el radio a media altura y el radio
visible de las medias y las brillantes, la saturación de color en el anillo de 1,5–4 px, el halo (anillo cercano frente
a lejano) y el desplazamiento de centroide entre canales. Propuesta: un bloque `stars` en el `report`, con estas
medidas y avisos (halo > X, desplazamiento R/B > 0,15 px).

## 36. «Igualar a una imagen de referencia» (30-dic-2026)

Ahora: si al usuario le gusta otra versión (en M31, la HDR_v2 de PixInsight), no hay forma de pedir «déjala como
esta». Lo hicimos a mano, midiendo en las dos imágenes el cielo, el ruido, la saturación de brazos y núcleo, el R/G del
núcleo, el contraste y el tamaño y el color de las estrellas, y eligiendo en cada paso el candidato más cercano.
Propuesta: `match_reference(image, reference)`, que mida las dos (con la referencia alineada por WCS o girada), dé la
tabla de diferencias y proponga los ajustes que las acercan (por ejemplo: saturación −15 %, núcleo +5 % R/G, estrellas
p90 0,40). Así el usuario tiene más opciones que «aplicar o no».

## 37. Opciones del enfoque IA: sólo estrellas (30-dic-2026)

Ahora: AISharpen de DSPX se usó en modo «correctOnly» y a 0,7, sobre todo. Lo que dejó las estrellas finas fue BlurX
con estrellas 0,6 y no estelar 0, antes de separar: radio a media altura de 4,26 a 3,6 px y color de 0,35 a 0,71, y de
paso corrige casi todo el desplazamiento entre canales (de 0,21 a 0,045 px). Propuesta: en AISharpen, fuerzas separadas
para estrellas y para lo no estelar (con no estelar 0 permitido), y la alineación de canales como opción.

## 38. Hyperbolic Stretch: modo «color con tope por canal» (30-dic-2026)

Ahora: en modo luminancia el canal R del bulbo se va a 1 (punto 30); en modo enlazado/RGB los colores se lavan.
Propuesta: un modo que estire la luminancia y aplique el mismo factor a los tres canales, con un tope que baje el
factor cuando un canal llega a 1 (como el estirado de estrellas del punto 32). Conserva el color sin aplanar núcleos.
