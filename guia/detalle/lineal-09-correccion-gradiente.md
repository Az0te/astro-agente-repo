# Detalle del Paso 9 lineal: Corrección de gradiente

[← Ficha del paso](../lineal/09-correccion-gradiente.md) · [Índice](../SKILL.md)

Material de apoyo de la ficha: medidas, funcionamiento de GraXpert y el protocolo para comparar métodos cuando el modelo no convence. La ficha manda. Los nombres de procesos, funciones y ventanas de cada programa están en su anexo.

**Sin método predeterminado** (decisión del usuario, 5 nov 2026): se comparan los candidatos en cada imagen y se aplica el que mejor mida. GraXpert sample_free escala 10 por sustracción fue el mejor en la prueba de la tabla de abajo, pero en una galaxia grande ganó un polinomio de grado 2. **Las herramientas de Siril y SASpro sólo ofrecen GraXpert IA;** sample_free es de la aplicación independiente de GraXpert.

**Cadena de pasos alrededor del gradiente**

Recorte → astrometría → gradiente (conservar la astrometría) → deconvolución "sólo corregir" → comprobar la astrometría → calibración de color. Banda estrecha y sustracción/división: la ficha.

**GraXpert en detalle**

- Programa independiente (Dark Matters); desde la v3.1 también tiene modelos de denoise y deconvolución, que "no sustituyen a NXT/BXT".
- Fondo de cada muestra: sigma-clipping (> 3σ de la mediana y píxeles a < 4 px de ellos, iterando) y mediana del resto.
- **Salida por sustracción:** `resultado = original − modelo + media(modelo)`, con la media **de los tres canales juntos**: además de quitar el gradiente, **neutraliza el color del fondo**. Al comparar, medir el color del fondo después de calibrar el color, no antes.
- **Salida por división:** `original / modelo × media(modelo)` con la media **por canal**.
- Extrae el fondo con un modelo de IA o con métodos clásicos sobre puntos de muestra: splines, funciones de base radial (thin-plate, lineal, cúbica, quíntica, con suavizado), kriging y sample_free.
- Se puede llamar desde el programa (proceso o interfaz propia) o por línea de comandos; los dos dan el mismo resultado. Si cambia la versión de GraXpert, confirmar las opciones con `GraXpert -cli -cmd background-extraction -h`.
- Su denoise "es una alternativa a comparar con NXT, no un sustituto".

**Ajustes de partida (medidos el 29 oct 2026 en galaxia grande, nebulosa oscura, nebulosa dual band y nebulosa de emisión y reflexión)**

| Ajuste | Instrucción |
|---|---|
| Base | sample_free, escala 10, sustracción: el que menos objeto copia en el modelo en los cuatro casos |
| Escala 8 | "si queda gradiente en el cielo: copia un poco más, pero deja el fondo más plano" |
| Escala por defecto de sample_free | **No usarla**: se comió el 18 % de una galaxia grande y copió la estructura de una nebulosa dual band |
| `-sample_free_simplified true` | Peor: 30 % de una galaxia grande |
| `-sample_free_protect` | "no cambia nada" en GraXpert 4.0.0 (resultados idénticos activado o no) |
| IA | El suavizado casi no influye (de 0 a 1: galaxia grande pasó de 21,5 % a 17,9 %); se come objetos extensos (bulbo y halo de una galaxia grande, nubes de una nebulosa dual band, halo de la estrella brillante). Sólo con objetos pequeños en campo amplio, o si sample_free deja un gradiente complejo, y siempre revisando el modelo |
| División | Sólo para viñeteo residual |
| Tiempo | IA ~4 s y sample_free ~14 s en una imagen de 6000×4000 con GPU |
| Gradiente residual liso | "quitarlo con el plano robusto de grado 1 (no puede comerse formas) en vez de bajar la escala" |

**Tabla de resultados de GraXpert 4.0.0** ("copia" = estructura del original copiada en el modelo, `copia_objeto`, correlación entre paréntesis; "come" = señal del objeto en el modelo)

| Objeto | IA s0,1 | IA s1,0 | SF por defecto | SF escala 8 | SF escala 10 |
|---|---|---|---|---|---|
| galaxia grande | come 21 %, copia 6 % (0,56) | come 18 % (0,51) | come 18 % (0,09) | come 6,6 % (0,07) | **come 4 % (0,10)** |
| nebulosa oscura | copia 0,1 % (0,02) | — | copia 2 % (0,18) | copia 1,2 % (0,15) | **copia 0,8 % (0,13)** |
| nebulosa dual band (llena el campo) | copia 48 % (0,79) | IA s0,5: 37 % (0,74) | copia 39 % (0,76) | copia 22 % (0,68) | **copia 14 % (0,61)** |
| nebulosa de emisión y reflexión  | modelo con mancha en la estrella brillante | — | estructura alrededor del fantasma | liso | liso |

Masters lineales sin tocar (nebulosa dual band, nebulosa oscura y una nebulosa de emisión y reflexión binados ×2), luminancia binada ×8, con deconvolución "sólo corregir" previa. En nebulosa de emisión y reflexión la medida está dominada por el halo de la estrella brillante: se juzgó a la vista. Conclusión: **sample_free escala 10 como punto de partida**; en nebulosas que llenan el campo (nebulosa dual band) aún copia algo: revisar el modelo y, si hace falta, comparar con el plano robusto o RBF con muestras propias.

Resultados anteriores, sin GraXpert: nebulosa oscura → ganó el plano de grado 1; un modelo con base de referencia (otro programa) se comió el 75 % del contraste del polvo: **en nebulosas oscuras, IFN y polvo extenso, desconfiar de los modelos de gran escala.**

**Manchas de color que deja el modelo en objetos grandes y difusos** (nov 2026, galaxia grande)

- Diagnosticar antes de corregir: ver la ficha («Qué es cada mancha») y `diagnostico_manchas`.
- Causa frecuente: la máscara del objeto se queda corta. El halo exterior entra como «cielo», el polinomio se curva para seguirlo y deja manchas alrededor.
- Remedio que ganó: **polinomio de grado 2 por canal ajustado sólo fuera del objeto agrandado** (elipse del objeto ×1,1; las compañeras, fuera también) y, después, **corrección de crominancia**: medianas de R−G y B−G en cajas de cielo (~1/21 del lado menor, ≥ 60 % de cielo, con rechazo de estrellas), una superficie suave (thin-plate con suavizado y rechazo de cajas a 2,5σ) y restarla de R y de B. La luminancia sólo recibe el polinomio, así que no se lleva halo débil ni IFN. Manchas de color de 0,038 a 0,016 con el objeto intacto, mejor que spline por canal o un término de halo en el ajuste (0,023–0,025).
- Trampas: la elipse para las cajas de color no debe llevar margen extra (con ×1,25 se perdían las cajas de las esquinas, la superficie extrapolaba allí y no mejoraba nada). Bajo el objeto la corrección es interpolada: no se puede verificar.

**Extracción por muestras manuales:** pocas muestras (gradiente = gran escala), nunca sobre nebulosa.

**Plano robusto (control conservador).** "Plano robusto de grado 1 (rejilla 24×16 de medianas, mínimos cuadrados con rechazo iterativo a 2σ) restado por canal. No puede crear ni borrar formas; antes, confirmar en una vista binada con mediana que el gradiente es liso (en una nebulosa oscura, brillo verdoso hacia arriba a la derecha)."

**Protocolo de comparativa** (cuando el modelo de GraXpert no convence: correlación de `copia_objeto` alta o forma del objeto visible en el modelo). Las herramientas `gradienteCandidatos` de cada programa hacen casi todo esto en una llamada.

1. Entrada común: el mismo master lineal, recortado y con astrometría, en el punto del flujo en que se va a corregir (antes de la deconvolución "sólo corregir"). Guardar una copia intacta.
2. Candidatos, cada uno a una vista o fichero nuevo: los de `gradienteCandidatos`; si el objeto llena el campo, RBF con muestras manuales (Siril `subsky -rbf`, SASpro ABE con exclusión); plano robusto grado 1 (y 2 si el gradiente es curvo). Guardar también el modelo de cada uno.
3. Métricas:
   - **Forma del objeto en el modelo** (`copia_objeto`): correlación entre el modelo (sin su ajuste de grado 1) y una máscara del objeto (luminancia suavizada por encima de cielo + 3σ). Cerca de 0 = bien; positiva = se come el objeto; negativa = lo infla. **< 0,15 = limpio; > 0,5 = se come el objeto.**
   - **Contraste objeto−cielo:** medianas en 4–6 cajas fijas (300 px) sobre el objeto y sobre cielo cercano, % conservado respecto al original. Penalizar < 90 % en polvo/IFN.
   - **Planitud del fondo:** rejilla 8×8 de medianas sigma-clipped sólo en cajas de cielo; rango y σ por canal.
   - **Color del fondo:** R/G y B/G en la rejilla, medido **después de calibrar el color** en todos.
   - **Anillo oscuro:** perfil radial alrededor del objeto (objetos extensos): mínimo por debajo del cielo lejano = sobrecorrección.
   - **Ruido:** σ en cajas de cielo antes y después.
4. Vista: tríptico original / corregido / modelo con la misma visualización, más una plancha con los modelos de todos los candidatos; comprobar también con un estirado agresivo.
5. Decisión: gana el que conserva el contraste del objeto con el fondo más plano y sin anillo; en empate, el más simple (menos grados de libertad).
6. Registrar el resultado (objeto, tipo, ganador, métricas clave, notas) y guardar también el modelo de cada candidato.

**Revisión y control:** los de la ficha.

> **Orden.** El gradiente se corrige antes de la deconvolución "sólo corregir", como en los flujos de astro-photographie (gradiente → deconvolución sólo corregir → color; la astrometría ya está del Paso 8). La tabla de GraXpert se midió con la deconvolución previa; como el modelo de fondo es de gran escala y "sólo corregir" sólo cambia el perfil de las estrellas, no se espera que el orden cambie el resultado, pero no está medido (Anexo C).
