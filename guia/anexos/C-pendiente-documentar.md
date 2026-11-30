# Anexo C: Pendiente de documentar

[← Índice](../SKILL.md) · Anterior: [Anexo B: Controles de calidad y checklist de entrega](B-checklist-entrega.md) · Siguiente: [Anexo D: Flujos por tipo de objeto](D-flujos-por-tipo-objeto.md)

Puntos que el flujo necesita y que todavía no están medidos ni comprobados. No se rellenan con conocimiento general: cuando se resuelva uno, se pasa al paso que corresponda y se quita de aquí.

| Punto | Estado |
|---|---|
| Corrección de gradiente antes de la deconvolución de corrección | Es el orden del flujo; la tabla de gradientes ([detalle](../detalle/lineal-09-correccion-gradiente.md)) se midió con la deconvolución de corrección previa. Comprobar en un objeto que el ganador no cambia |
| Comparativa de gradientes en nebulosas que llenan el campo | `gradienteCandidatos`: sin criterio cerrado |
| Receta de sharpening no lineal (proceso, radio, amount) | Tres niveles de partida sin calibrar (σ 1,5/2/2,5, amount 0,3/0,5/0,7, con máscara, sobre la starless); falta medirlos con casos |
| Calidad y tamaño de los JPG de entrega | Sólo está el orden: ICC sRGB y redimensionar al final |
| Plantilla formal de inventario | Sólo están los campos (Paso 2 lineal) |
| Límite de iteraciones antes de dar un paso por perdido | El criterio es comparar contra no hacer nada (Anexo F) |
