# Detalle del Paso 7 lineal: Extracción de canales

[← Ficha del paso](../lineal/07-extraccion-canales.md) · [Índice](../SKILL.md)

Material de apoyo de la ficha: cómo mide NBExtract de SASpro la matriz de la desmezcla y qué compara `desmezclarDualBand`. La ficha manda.

<a id="nbextract"></a>
**Matriz medida frente a tabla (SASpro 2.1.2, dic 2026).** La tabla QE de arriba es la del sensor: no sabe nada del filtro real, de sus bandas ni de unos flats que no conserven la escala de cada canal. NBExtract de SASpro mide la matriz en la propia imagen: integra los espectros Gaia XP de las estrellas del campo en la banda de cada raya y ajusta cuánto deja pasar cada canal. Separa por mínimos cuadrados no negativos y mezcla con el canal bruto según Q (0 = bruto, 1 = separación completa; automático por el número de condición). Necesita la imagen resuelta y la librería Gaia XP local. En SASpro, `desmezclarDualBand` hace las dos separaciones y compara:
- señal en ruidos de la capa débil (OIII, SII o Hβ), que es la que decide;
- correlación entre las dos capas (binado 8×, sin estrellas): entre dos separaciones de la misma imagen, más alta = más mezcla sin separar;
- reparto RGB de cada raya, tabla frente a medido: si casi coinciden (diferencia < 0,03), las dos separaciones son equivalentes.

Recomienda NBExtract si calibró con Gaia XP, con 30 estrellas o más, sin perder más de un 20 % de señal en la capa débil y sin subir la correlación más de 0,05; si no, la tabla. Enseñar los valores de los dos y que elija el usuario.
