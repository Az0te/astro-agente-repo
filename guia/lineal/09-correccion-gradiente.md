# Paso 9: Corrección de Gradiente

[← Índice](../SKILL.md) · Anterior: [Paso 8: Plate solve](08-plate-solve.md) · Siguiente: [Paso 10: Combinación RGB / NB](10-combinacion-rgb-nb.md) · Medidas y protocolo de comparativa: [detalle](../detalle/lineal-09-correccion-gradiente.md)

El gradiente es un offset de gran escala que no es del objeto: contamina la calibración de color, aplasta el polvo y el IFN y sale como velo al estirar. Se corrige **en lineal, por canal si los canales vienen de noches, filtros o cámaras distintos**, y antes de combinar (Paso 10: canales de filtros distintos, L, RGB, banda estrecha) y de la deconvolución de corrección.

**Manchas en el cielo (medidas, no a ojo).** Un candidato que no se come el objeto puede dejar manchas de color de gran escala (en una galaxia grande, 13 nov 2026, el polinomio de grado 2 se llevaba un 0,1 % de la galaxia pero dejaba manchas verdes y violetas que salían al estirar). `gradienteCandidatos` trae `diagnostico_manchas` de la recomendada (canal, exceso o hueco, si sigue al objeto, veredicto) y `diagnosticoManchas` lo mide en cualquier imagen: leerlo antes de seguir. Si quedan manchas que se verán, probar otro candidato (p. ej. GraXpert IA encima del polinomio) antes de seguir, nunca continuar con ellas.

**Excepción: varios masters RGB de distinta exposición** (60 s y 120 s, por ejemplo). Esos no se combinan en el Paso 10: van a la HDR (Paso 6) y el gradiente se quita **una vez, sobre la HDR**, no en cada master (`gradienteCandidatos` sobre la HDR, no sobre cada master). Orden: alinear → recortar → HDR → gradiente.

**Sin método fijo: se comparan siempre los candidatos y se aplica el que mejor funcione en esa imagen**: el que quita el gradiente copiando menos el objeto en su modelo. Ningún método gana siempre:
- un modelo por muestras automáticas (escala 10) copió poco objeto en una nebulosa oscura, una nebulosa dual band y una nebulosa de emisión y reflexión;
- en una galaxia grande ganó un polinomio de grado 2: el modelo por muestras se comía el 8,5 % de la galaxia;
- en polvo e IFN, un modelo con base de gradientes de referencia se comió el 75 % del contraste.

| Caso | Qué probar |
|---|---|
| Galaxias y nebulosas compactas | Polinomio robusto 1–2 fuera del objeto, modelo por muestras (GraXpert IA, RBF, SyQon), membrana (Siril) o ABE con exclusión (SASpro) |
| Nebulosas oscuras, IFN, polvo extenso | Plano robusto grado 1 o muestras manuales; desconfiar de la IA |
| Banda estrecha | Polinomio sobre rejilla de medianas con rechazo sigma: grado 2 en OIII; en Hα sólo plano grado 1 en los bordes |

**Ajustes**

- **Sustracción** para contaminación lumínica (aditiva); **división** sólo para viñeteo residual. Ante la duda, probar las dos y comparar el modelo.
- Queda gradiente en el cielo → escala algo menor (copia algo más, fondo más plano) o, si el residuo es liso, plano robusto grado 1 encima (no puede comerse formas).
- Modelos de IA de fondo: sólo objetos pequeños en campo amplio; se comen objetos extensos. Aun así entran en la comparativa: las medidas deciden.
- Comparar el color del fondo después de la calibración de color: algunos métodos neutralizan además el color del fondo y otros no.
- Píxeles a 0 de los bordes del registro: recortar primero (Paso 5); un modelo que intente ajustarlos falsea todo.

**Medidas** (las mismas en todos los programas):

- `copia_objeto`: cuánto se parece el modelo al objeto (correlación de la estructura de gran escala, sin estrellas ni gradiente liso). **< 0,15 limpio; > 0,5 se come el objeto.**
- `objeto_quitado_pct`: % de la señal del objeto que se lleva el modelo.
- `planitud_estirada`: lo que más se aparta del cielo una esquina o un borde en un estirado de vista (máx 0,010). El estirado multiplica lo que la cifra lineal no ve: en M31 (17 dic 2026) los gradientes con 0,045–0,049 aquí salieron +0,11 en las esquinas de la final. En galaxias, si el recomendado no es plano y otro lo es sin llevarse más objeto, se recomienda ese; si ninguno, encadenar un segundo gradiente o recortar el borde.
- `gradiente_restante`: gradiente del **cielo** que queda (después / antes), medido fuera del objeto. Si el objeto llena el campo, el cielo más oscuro también es nebulosa y la cifra no es fiable: decidir por `copia_objeto`, `diagnostico_manchas` y mirando.
- Gradiente visible (ninguna herramienta lo devuelve; estimarlo con `previa` y `estadisticas` con `bordes`): lo que se **verá** del gradiente que queda. Plano robusto sobre las medianas de una rejilla 12×8 (se rechazan las celdas que quedan por encima, que son objeto) y sus esquinas pasadas por un estirado automático (cielo a 0,10): diferencia entre la esquina más clara y la más oscura. < 0,008 plano; 0,008–0,015 leve; > 0,015 se verá al estirar. Entre los candidatos que no se comen el objeto se prefiere uno que no se vea.
- Contraste objeto−cielo en cajas de 300 px (≥ 90 % en polvo e IFN).

Se recomienda, entre los que no se comen el objeto (`objeto_quitado_pct` ≤ 3 % y |`copia_objeto`| < 0,3) y no dejan manchas visibles, el que menos objeto quita; si todos dejan manchas, el que deja el cielo más plano. En una galaxia grande (nov 2026) eso reprodujo la decisión hecha a mano: el modelo por muestras se llevaba el 8,5 %, el de referencia el 1,8 % y el polinomio de grado 2 el 0 % con el cielo igual de plano (13 % del gradiente). Medir el gradiente que queda en toda la imagen, en vez de fuera del objeto, medía la galaxia y daba por bueno al que se la comía.

**Revisar el modelo siempre**, antes de aceptarlo: liso, sin la forma del objeto, sin bordes ni anillo oscuro, y **con el color de la luz parásita** (Jon Rista): pardo si es airglow, dorado o anaranjado si es contaminación lumínica. Manchas azules, magenta o rojas en el modelo = se está llevando el objeto (reflexión, OIII, Hα): quitar muestras de esa zona o subir el suavizado. Si tras corregir el fondo queda más desigual, revisar muestras y máscara en vez de encadenar más pasadas; y no usar el gradiente para tapar una calibración (flats) mala.

**Gradiente general y gradiente de bordes** ([detalle](../detalle/lineal-09-correccion-gradiente.md#bordes)). El polinomio quita el general perdiendo muy poca señal pero no sigue el resto junto a los bordes; GraXpert sí, llevándose algo más de objeto. Por eso `gradienteCandidatos` de SASpro prueba también, sobre la salida del polinomio (Siril compara la membrana y el polinomio fuera del halo + crominancia): (1) **buscar manchas** (`diagnosticoManchas`, estirada, en bordes y centro por separado: brillo < 0,03 no se ve, > 0,06 se ve; color < 0,02 / > 0,04; no son las unidades del gradiente visible); (2) **modelo del cielo con máscara**, liso, medido en cajas de cielo (sin objeto, halo, vecinas ni estrellas) e interpolado bajo el objeto, **sólo en los bordes** (peso 1 en el borde que baja a 0 hacia dentro; segunda pasada más fina si siguen manchas) y **en todo el campo**; (3) volver a buscar manchas y comparar con polinomio + GraXpert IA.

Si las manchas aparecen tras el polinomio y no estaban en el original, **las crea el polinomio** (se curva donde no tiene cielo, típico si el objeto llena casi el campo): el modelo sólo de bordes no llega; probar el de todo el campo.

**Qué es cada mancha: medirlo antes de decidir.** Para cada mancha que quede, mirar en qué canal está, si es un exceso o un hueco respecto al cielo y si sigue al objeto (cerca de él y repetida al otro lado). **La señal real sólo suma luz**: un hueco, o una mancha casi en un solo canal, es un artefacto (luz parásita, planos) y se corrige; un exceso en los tres canales, cerca del objeto y simétrico, es halo real y no se quita (agrandar la máscara del objeto). No llamar «halo» a una mancha sin estos números.

**Objetos grandes y difusos** (galaxia grande, nebulosa extensa): la máscara del objeto suele quedarse corta, el halo exterior entra como «cielo» y el polinomio se curva y deja manchas de color alrededor. Probar el **polinomio ajustado fuera del objeto agrandado** y, encima, la **corrección de crominancia** (superficie suave de R−G y B−G medida en cajas de cielo y restada de R y B; la luminancia no se toca). En una galaxia grande bajó las manchas de color de 0,038 a 0,016 sin quitar objeto. [Detalle](../detalle/lineal-09-correccion-gradiente.md).

**Máscaras.** Una máscara sirve para **ajustar** el modelo sin el objeto, nunca para **aplicar** la corrección sólo en el cielo: restar a través de una máscara deja el gradiente debajo del objeto y un escalón en su borde. Con `halo_opciones` (elipse del objeto y círculos a excluir) o `excluir` (zonas en píxeles) esa zona sale del ajuste del modelo; útil cuando el objeto llena el campo o tiene halos débiles que la máscara automática toma por cielo.

**Encadenar dos métodos** puede ganar a cualquiera solo: uno automático de base y otro de acabado (en una toma con mucha contaminación y sin flats, astroimagetw obtuvo lo mejor con un modelo automático seguido de otro de acabado, que además quitó la sombra que dejó el primero). Medir la cadena como un candidato más. Si no convence, hacer la comparativa de candidatos del detalle.

**Galaxia con cielo libre o nebulosa que llena el campo: métodos distintos** (16 nov y 2 dic 2026; medidas en el [detalle](../detalle/lineal-09-correccion-gradiente.md#galaxia-o-nebulosa)):
- **Galaxia con cielo libre:** gana el **modelo del cielo con máscara** encima del **polinomio fuera del halo + crominancia**; la IA que sólo aplana se lleva 3–4 % del halo. Con astrometría e internet, la cadena **SRGC + bordes + cielo con máscara** casi empata sin llevarse nada de galaxia.
- **Nebulosa o polvo que llena el campo:** no hay cielo de verdad y el cielo con máscara la aplana (18–63 %, también sobre SRGC). Sólo no aplanan el **polinomio de grado 1** y **SRGC** (con la referencia de cada raya); sin survey, el plano en el **25 % de celdas de 64 px más oscuras** (con SRGC, SRGC + ese plano). No aceptar modelos que aplanen la estructura grande > 5 % más que el polinomio 1: el estirado lo convierte en grano.
- **SRGC:** 500 muestras y exclusión del 15 % (la del 50 % por defecto estropeó el color de una galaxia grande). Necesita astrometría e internet.

**SyQon DeepGradient** (si está SyQon Studio) entra como un candidato más en las dos herramientas. Necesita internet; ver [Anexo L](../anexos/L-syqon.md).

**Cometas** ([Anexo D](../anexos/D-flujos-por-tipo-objeto.md#cometas)). Muestras fuera de toda la trayectoria del cometa en los dos apilados: en el de estrellas, el cometa es un borrón a lo largo de su recorrido; en el del cometa, las estrellas son trazos. Si el cometa estaba bajo, el gradiente cambia durante la sesión: quitarlo por fotograma antes de apilar (grado bajo) y, si hace falta, otra vez después. Enseñar siempre el modelo quitado y comprobar que no lleva la cola. Sin flats, el modelo tiene que llevarse el viñeteo: comparar grados y RBF, y mirar las esquinas.

**Cómo hacerlo:** en Siril, [Anexo I](../anexos/I-siril.md); en SASpro, [Anexo K](../anexos/K-saspro.md).

**Control.** Modelo liso y sin objeto; fondo no aplastado con la misma visualización antes y después; contraste objeto−cielo ≥ 90 % en polvo/IFN; la astrometría sigue al terminar. Anillo oscuro alrededor de un objeto extenso = se ha comido el halo: volver atrás y usar plano robusto o muestras manuales.
