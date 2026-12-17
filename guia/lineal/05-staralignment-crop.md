# Paso 5: Alineado y recorte común

[← Índice](../SKILL.md) · Anterior: [Paso 4: Preprocesado](04-preprocesado.md) · Siguiente: [Paso 6: Composición HDR](06-hdr-composition.md)

**Por qué.** Todos los masters (RGB y banda estrecha) tienen que estar en la misma rejilla de píxeles antes de combinarse; y hay que recortar los bordes de apilado antes de corregir gradientes, porque un borde negro se convierte en un gradiente artificial. "Las tomas RGB y NB pueden estar giradas entre sí y a escala distinta".

**Regla (Rafael, 12 nov 2026).** Con dos o más masters, alinear y recortar **siempre** antes del gradiente. Se puede saltar sólo si ya vienen alineados: **mismo tamaño, sin bordes sin datos y las estrellas en el mismo sitio** (p. ej., registrados sobre la misma referencia en el mismo apilado). Las herramientas paran el gradiente si hay varios masters abiertos sin alinear.

**Registro**

- Registrar los masters como ficheros, con una carpeta de salida.
- **Una sola referencia común**, la imagen con mejor resolución y SNR (normalmente la L o el Hα de la mono).
- "Cada remuestreo suaviza la PSF y el ruido: **interpolar una sola vez** (Lanczos-3, en 32 bits) y no encadenar resize + registro + rotación si se puede evitar."
- Si las escalas difieren: un único remuestreo previo (Lanczos-3, con la razón de escalas astrométricas) y luego registrar.
- Mejor aún: que salgan ya alineados del preprocesado, registrados sobre la misma referencia (Paso 4).

**Recorte**

- "Recortar todos los masters a la región común antes de procesar (astro-photographie: 'Cropped' es siempre el primer paso). Si los campos difieren mucho (otro telescopio), la imagen final sólo cubre la intersección."
- Calcular el rectángulo válido de todos. "Sin datos" es 0 **o el relleno constante del preprocesado**, igual en los tres canales, que a ojo parece cielo oscuro.
- Recortar también las **franjas con menos cobertura de apilado**: no están vacías, pero su fondo o su ruido se apartan del interior (en una nebulosa dual band, una franja un 21 % más oscura de ~60 px y esquinas más claras y ruidosas de hasta ~100 px).
- **Astrometría:** recortar o remuestrear puede perder o invalidar la solución astrométrica según el programa y la versión; comprobarla después y, si se ha perdido, volver a resolver (Paso 8).

**Cómo hacerlo:** en Siril, [Anexo I](../anexos/I-siril.md); en SASpro, [Anexo K](../anexos/K-saspro.md).

Con las franjas, una nebulosa dual band conservó el 86 % del campo, con las esquinas limpias al estirar fuerte.

**Bordes en tres cuadrados** (Rafael, 17 dic 2026): `alinearMasters` y `revisarRecorte` miran 1) el rectángulo con datos, 2) dentro, las franjas con menos subs y 3) dentro, el borde fino columna a columna frente al cielo de 64–160 px hacia dentro; el resultado trae `verificacion_bordes` con lo que quitó cada uno. **Usa siempre los recortados (`*_rec`) y nunca vuelvas a alinear los originales después** (M31, 17 dic 2026: las franjas del drizzle salieron azules en la final; `alinearMasters` ya quita las franjas con menos subs y `aplicarCandidato` no aplica un gradiente con `AVISO_RECORTE`). **Revisión del recorte, obligatoria antes del gradiente, siempre** (Rafael, 11 dic 2026: también con **un solo master** sin alinear; el Hα de una noche de LBN 788 llegó al gradiente con bordes de +1,2 y −2,0 σ y salieron bandas al estirar). Con un master, `revisarRecorte` con ese fichero; con dos o más, tras alinear y antes de separar capas o corregir gradientes, `revisarRecorte` (cobertura por el ruido, franjas de 8/32/64 px y mosaico de esquinas: mirarlo) y seguir sólo con los recortados; se salta sólo si ya coinciden. Franjas con menos subs (no vacías, con **más ruido**) que el recorte por «sin datos» no ve ajustan mal el gradiente y salen con color en la versión final. Una caída suave de la señal hacia el borde **sin** subida del ruido es gradiente o nebulosa (lo corrige el Paso 9), no cobertura. `gradienteCandidatos` no recomienda nada sobre capas de masters alineados sin ese paso, ni sobre una imagen cuyas franjas de 8 px se apartan del interior (AVISO_RECORTE). **Masters girados:** un master alineado por estrellas con giro (B33, 30 s girado −172°, 6,55 % sin datos, 1 dic 2026) deja **cuñas diagonales** sin datos que un recorte por filas y columnas no ve; el recorte es el mayor rectángulo con datos en todos los masters (0 y NaN cuentan como vacío) y se comprueba que las cuatro esquinas tienen datos.

**Control.** Abrir los registrados y comparar la posición de 3–4 estrellas en las esquinas; comprobar que el recorte no deja bandas sin datos (la medida de bordes sin datos del análisis debe dar que no hay). La mediana de una franja de borde no basta: el relleno del preprocesado no es 0. Tras recortar, comprobar que sigue la solución astrométrica.
