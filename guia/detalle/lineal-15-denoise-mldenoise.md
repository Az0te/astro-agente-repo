# Detalle del Paso 15 lineal: ruido de la starless medido con una referencia independiente

[← Ficha del paso](../lineal/15-starx.md) · [Índice](../SKILL.md)

Material de apoyo de la ficha: cómo medir un denoise sin confundir ruido quitado con señal borrada, y lo medido con NoiseXTerminator (NXT). La ficha manda. Los parámetros de cada programa están en su anexo. (Se midieron también un denoise ML y la variación total multiescala de otro programa, sin equivalente en Siril ni SASpro: un híbrido ML fino + NXT grueso puntuó algo más que NXT 0,95.)

**Cómo se midió (nebulosa dual band, refractor 106 mm + OSC dual band, 3–4 nov 2026).** Medir sólo cuánto baja σ no distingue ruido quitado de señal borrada. Por eso se usó una referencia independiente:

- **A** = 1 de cada 4 subs registrados (24 de Hα, 29 de OIII y de SII), integrados aparte: la imagen ruidosa que se filtra.
- **B** = el resto de subs de esas sesiones más otra sesión (122 / 148 subs), sin ningún sub en común con A: la "verdad" con ~4× menos ruido.
- Escala A→B por fotometría de 400–550 estrellas (el ajuste por regresión o por contraste falla con señal débil: en OIII dio 0,21 y 2,04 frente a 1,36). Se quita la diferencia de gradiente entre sesiones (escalas > ~64 px).
- Error = RMS de (A filtrada − B) por zonas sin estrellas (cielo, medio, nebulosa) a 1, 4 y 16 px. El ruido de B suma igual a todas las variantes: no cambia el orden.
- Detalle = pendiente del error frente a la estructura de escala media de B en la nebulosa (más negativa = más detalle real borrado).
- Puntuación por canal: ruido 70 % (media de los 9 errores, 100 = el mejor en cada uno) + detalle 30 % (100 = original, 0 = el que más borra).

Este método (dos integraciones independientes de los mismos datos) sirve para comparar cualquier denoise en cualquier programa.

**Puntuaciones de NXT (total 0–100, comparables sólo dentro de un canal)**

| Variante | Hα | OIII | SII |
|---|---|---|---|
| NXT 0,95 | 78,6 | 78,6 | 69,7 |
| NXT 0,85 | 79,2 | 71,4 | 66,8 |
| NXT 0,70 | 77,7 | 58,6 | 59,3 |

**Trampa:** con NXT, fijar todos sus parámetros en cada prueba (también la intensidad), y usar una imagen nueva por prueba.
