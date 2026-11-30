# Paso 3: Selección de subs

[← Índice](../SKILL.md) · Anterior: [Paso 2: Inventario](02-inventario.md) · Siguiente: [Paso 4: Preprocesado](04-preprocesado.md)

**Por qué.** Las métricas no lo detectan todo: "las métricas no detectan errores de guiado concretos ni **halos alrededor de estrellas brillantes por nubes finas o calima**; quitar esos subs antes de integrar (si no, el halo queda en el master)". Y al contrario: quitar subs buenos cuesta señal (√N), así que el criterio no puede ser "descartar por debajo de un número".

**Revisión visual en parpadeo (obligatoria, no sustituible por métricas)**

- Quitar subs con halos por nubes finas o calima.
- **No** quitar subs con trazas de satélite: "las elimina el rechazo".
- Mover los descartes **fuera de las carpetas LIGHT** (`<objeto>/_rechazados/<noche>/`) y guardar la lista de movimientos.

**Métricas de subs (umbrales de partida, orientativos)**

| Métrica | Excelente | Quitar |
|---|---|---|
| FWHM | < 2,2" | > 3,5" |
| Excentricidad | < 0,42 | > 0,65 |
| Estrellas detectadas | — | < ½ del mejor sub = nube fina (puede dar FWHM engañosamente bueno) |

Escala del sub: [Paso 2](02-inventario.md).

**Criterio NOVA:** "descartar primero por pocas estrellas (< 20), excentricidad > 0,66, gradiente fuerte o cielo > 3× el de la sesión, y luego ordenar por `FWHM·(1 + excentricidad)` y quitar el ~10 % peor; son valores de ingeniería, no óptimos". No mezclar en un mismo ranking paneles, filtros o exposiciones distintas.

**«Los subs aprobados».** Si el usuario pide apilar los subs aprobados (buenos, seleccionados) y no da una lista o carpeta concreta, son los que aprueba este paso: hacer la selección sobre las carpetas de lights y apilar con su lista de aprobados, sin preguntar dónde están.

**Cómo hacerlo:** en Siril, [Anexo I](../anexos/I-siril.md); en SASpro, [Anexo K](../anexos/K-saspro.md).

**Índice de halo por sub** (para localizar los subs que forman halos). Receta probada en una nebulosa de emisión y reflexión, la estrella brillante, 379 subs RGB en ~3 min:

1. Abrir el FITS bruto (CFA) y binarlo ×2 por promedio como luminancia.
2. Localizar la estrella en una copia reducida a 1/16 y centroide de píxeles > 0,5·máx.
3. Anillos en píxeles binados: **interno 15–25, medio 40–70, externo 80–170, cielo 330–400**.
4. Estadístico de cada anillo = **media recortada entre los percentiles 20 y 60** (la mediana de enteros ADU sale cuantizada).
5. Índice = (externo − cielo)/(interno − cielo).

| Resultado | Valor |
|---|---|
| Subs limpios | ≈ 0,017 (muy estable) |
| Umbral en 120 s | 0,022 (≈ +30 %) |
| Umbral en 30 s | 0,03 |
| Casos encontrados | 69/330 subs de 120 s y 2/49 de 30 s con nube fina (hasta ×9) |

En dual band la estrella es débil y la detección falla: usar el **cielo del sub (mediana) > 1,25× la mediana de la sesión** junto con la caída del ala interna.

**Expectativa realista, literal:** "El preprocesado con pesos por calidad ya daba poco peso a los subs nublados. Al reintegrar sin ellos, el halo de la estrella brillante bajó sólo un 5 % a 6′ y un 35 % a 15′. El halo que queda está en todos los subs limpios (dispersión de óptica/atmósfera + reflexión real): se trata en el procesado, no quitando más subs."


**Control.** Comparar los dudosos con una plancha de recortes de la estrella con el mismo estirado. En los subs cortos (30 s), que son los que darán las estrellas, ser especialmente exigente con halos y FWHM. Revisar en el log del apilado cuántos subs integró cada grupo (`apilarCandidatos` puede descartar subs por su cuenta).
