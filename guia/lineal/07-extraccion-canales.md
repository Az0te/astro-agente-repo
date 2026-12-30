# Paso 7: Extracción de canales (OSC dual band)

[← Índice](../SKILL.md) · Anterior: [Paso 6: Composición HDR](06-hdr-composition.md) · Siguiente: [Paso 8: Plate solve](08-plate-solve.md)

**Por qué.** Con un filtro dual band, el sensor no mide Hα y OIII por separado: mide una mezcla lineal. "Con el Antlia HO el verde es ≈ 0,11·Hα + 0,93·OIII (QE del IMX571): no es SII". Si no se desmezcla, toda paleta con S se construye sobre un canal inventado.

**Requisitos, literales** (modelo `C = A·L + P`, Raúl Hussein / DBXtract):

- Lineal, **sin estirar**.
- **Sin SCNR, sin SPCC ni balance de blancos** (el modelo usa la respuesta bruta del sensor).
- Canales sin saturar.
- Perfil de cámara correcto.
- Flats calibrados conservando la escala relativa de cada canal CFA (si el programa iguala los canales del flat, decirlo: cambia los coeficientes de la desmezcla; Siril: `apilarCandidatos` calibra con `-equalize_cfa`, decirlo en el informe y comprobar los ratios G/R y B/R).

**Coeficientes QE del IMX571 (ASI2600MC)**

| Raya | λ | R | G | B |
|---|---|---|---|---|
| Hα | 656 nm | 0,80 | 0,11 | 0,04 |
| OIII | 501 nm | 0,04 | 0,93 | 0,50 |
| SII | 672 nm | 0,74 | 0,13 | 0,05 |
| Hβ | 486 nm | 0,01 | 0,67 | 0,70 |

El Antlia Hα/OIII 5 nm no deja pasar Hβ ni SII.

**Emulación para el Antlia HO** (modelo de DBXtract). Restar a cada canal su fondo (pedestales pR, pG, pB = mediana de un trozo de cielo limpio tras corregir el gradiente) y resolver por mínimos cuadrados las 3 ecuaciones con 2 incógnitas (sistema bien condicionado, número de condición 1,4). Con R, G, B ya sin pedestal:

- `Ha = 1.2563*R - 0.0293*G - 0.0460*B`
- `OIII = -0.1378*R + 0.8370*G + 0.4542*B`
- Variante ponderando G ×2 (doble de píxeles verdes en la matriz Bayer, menos ruido): `Ha = 1.2565*R - 0.0330*G - 0.0391*B`; `OIII = -0.1425*R + 0.9430*G + 0.2574*B`.

Recortar a ≥ 0 **sólo al final** y vigilar sobre-restas (zonas negras) en señal débil. **Sumar un pedestal antes de recortar.** Al restar el cielo, la mitad del ruido del fondo queda por debajo de 0. Recortado a 0, medio cielo se queda a cero: sesga el fondo, estropea el gradiente y el denoise, y parece una cuña sin datos (nebulosa dual band, nov 2026). La desmezcla suma a la salida la media de los pedestales de entrada. Comprobación en una zona dominada por Hα: `(G−pG)/(R−pR) ≈ 0,14` y `(B−pB)/(R−pR) ≈ 0,05`; si se aparta mucho, el balance de canales no es el bruto (SPCC, flats) o hay continuo.

**Limitación del modelo:** "supone sólo rayas. El continuo que entra por las bandas de 5 nm (estrellas, nebulosa de reflexión, galaxias) también se reparte como 'Hα' y 'OIII': restar después el continuo con la RGB (sustracción de continuo) y, en objetos de reflexión como una nebulosa de emisión y reflexión, no interpretar ese 'OIII' como emisión."

**Cómo hacerlo:** en Siril, [Anexo I](../anexos/I-siril.md); en SASpro, [Anexo K](../anexos/K-saspro.md).

**Matriz medida frente a tabla (SASpro 2.1.2, dic 2026; cómo mide y qué compara, en el [detalle](../detalle/lineal-07-extraccion-canales.md#nbextract)).** La tabla QE de arriba es la del sensor y no sabe nada del filtro real ni de unos flats que no conserven la escala de cada canal; NBExtract de SASpro mide la matriz en la propia imagen con los espectros Gaia XP de las estrellas (necesita astrometría y la librería Gaia XP local). En SASpro, `desmezclarDualBand` hace las dos y compara la señal de la capa débil (la que decide), la correlación entre capas (más alta = más mezcla sin separar) y el reparto RGB de cada raya (diferencia < 0,03 = equivalentes). Recomienda NBExtract si calibró con Gaia XP, con 30 estrellas o más, sin perder más de un 20 % de señal en la capa débil y sin subir la correlación más de 0,05; si no, la tabla. Enseñar los valores de los dos y que elija el usuario.

**Tercer candidato: la fórmula de DBXtract (dic 2026).** DBXtract 1.7 ([repositorio](https://github.com/rahusga/dbxtract), Raúl Hussein, GPL) no resuelve por mínimos cuadrados: saca el OIII (o el Hβ) del verde y el azul restándoles una fracción del rojo, y la raya roja del rojo restándole lo que deja el OIII, con escalas empíricas por sensor, el pedestal en la moda del histograma y sin corregir los píxeles con rojo > 0,6. `desmezclarDualBand` la tiene reescrita (sin su código) como candidato `dbxtract` (capas `_dbx`, perfiles de 16 sensores con `sensor`) y la compara con las otras. Con la respuesta exacta del IMX571 (imagen sintética) deja en el OIII un 2,4 % del Hα (resta 0,108·R en vez de 0,1375·R) y en el Hβ del S2Hb un 17,6 % del SII (no lo resta); los mínimos cuadrados, 0 %. En datos reales la tabla no es la respuesta exacta del montaje: manda la medida. Sólo se recomienda si su capa débil sale al menos un 10 % mejor sin más correlación entre capas; enseñar los valores de todos y que elija el usuario.

**Otros filtros dual band (S2O3, S2Hb).** La desmezcla lee el filtro de la palabra clave FILTER (o se le indica) y resuelve las dos rayas con la tabla QE de arriba por mínimos cuadrados. Con HaO3 da los mismos coeficientes de arriba:
- S2O3: `SII = 1.3602·R − 0.0300·G − 0.0530·B` y `OIII = −0.1780·R + 0.8377·G + 0.4562·B`.
- S2Hb: `SII = 1.3450·R + 0.0685·G − 0.0847·B` y `Hβ = −0.1748·R + 0.7041·G + 0.7572·B`.

Da una imagen por raya. El control de ratios sólo se aplica con Hα: con SII la zona más roja es OIII o continuo.

**Orden: desmezclar pronto (medido, nebulosa dual band, nov 2026).** Frente a procesar en color y desmezclar al final, con las mismas operaciones: misma señal y detalle; OIII algo mejor desmezclando antes (señal/ruido 14,8 frente a 13,5), porque la reducción de ruido limpia mejor una raya en mono. La calibración fotométrica de las rayas ya desmezcladas apenas cambia nada (factores 0,89–0,99: los coeficientes QE ya las dejan comparables); hecha antes de desmezclar, cambia los canales 0,74–0,86 y la desmezcla deja de ser exacta. Tampoco iguala filtros distintos (SII de 3 nm frente a 5 nm): eso lo hace el ajuste lineal del Paso 10. Se mantiene desmezclar pronto y calibrar el color sólo en el RGB.

**Dónde están los mejores datos (nebulosa dual band).** Señal/ruido de la nebulosa (binado ×8):
- SII: 9,2 del S2Hb frente a 6,1 del S2O3.
- OIII: 14,8 del HaO3 frente a 10,1 del S2O3.

Las dos medidas de una misma raya coinciden (correlación 0,92 en SII y 0,95 en OIII). Se combinaron en el Paso 10 (ajuste lineal y pesos 1/σ²), midiendo en bruto tras el gradiente:
- SII: pesos 0,70 para S2Hb y 0,30 para S2O3. El ruido por píxel baja un 14,5 % frente al S2Hb solo; la señal/ruido a 8 px pasa de 6,5 a 6,7. **Combinar.**
- OIII: tras igualar escalas, el del S2O3 tiene 3× el ruido del HaO3 (peso 0,10). El ruido sólo baja un 0,4 % y la función lo marca. **Usar el del HaO3 solo.**

Hay que medirlo en cada proyecto: la herramienta dice si compensa.

**Control.** Ratios G/R y B/R en una zona de Hα ≈ 0,14 y 0,05. Revisar que no hay zonas negras por sobre-resta y que el OIII no está lleno de continuo (comparar con la R de la RGB).
