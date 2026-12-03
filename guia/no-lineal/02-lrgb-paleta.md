# Paso 2: LRGB / Paleta

[← Índice](../SKILL.md) · Anterior: [Paso 1: Estirado de la starless](01-estirado.md) · Siguiente: [Paso 3: SCNR](03-scnr.md)

**Por qué.** Aquí se decide la estructura de color de la imagen final: si la luminancia viene de una L (LRGB) o de la propia RGB, y si el color es natural (RGB), una convención de paleta (HOO/SHO/Foraxx) o una mezcla de ambas (Hα+RGB, SHO+RGB). "LRGB siempre después de estirar L y RGB por separado, en CIE L*a*b*".

**LRGB**

- **Nunca recombinar la L en lineal.** La L entra por un cociente L/Y por píxel: en lineal desatura el color y no se recupera. Orden: calibrar el color del RGB, estirar L y RGB (el mismo tipo de estirado, sin estrellas) y después recombinar.
- Antes, igualar brillo: llevar la L a la luminancia de la RGB (mediana y dispersión, o ajuste lineal; aescaffre: evita velo) y estirados comparables (el mismo estirado enlazado: el que gane en `estirarCandidatos`).
- Un píxel no admite a la vez brillo y saturación máximos: si el color se lava al meter la L, bajar el peso de la L (fuerza 0,7) o dar algo de saturación antes de recombinar (saturación previa 0,3).
- "La RGB sólo aporta color: se puede reducir su ruido de crominancia con más fuerza (incluso suavizarla) porque el detalle lo pone la L." La reducción del ruido de color (desenfoque de la crominancia con la luminancia intacta) va de 0,5 a 3 px; 1,5 px de partida.
- **Pedestal** (suelo de ruido): 0,05. Sin él, el cociente L/Y amplifica en lo oscuro la diferencia entre canales del ruido y salen motas de color en el cielo y en las nubes oscuras. Si aun así sale ruido de color, 0,1 y reducción del ruido de color; si el color sale lavado, saturación previa.
- **Pesos de la luminancia del RGB** (la Y con la que se compara la L): `Y = wR·R + wG·G + wB·B` con Σw = 1.

| Perfil | wR / wG / wB | Cuándo |
|---|---|---|
| Rec.709 | 0,2126 / 0,7152 / 0,0722 | Estándar actual (monitores, sRGB); banda ancha sin azules ni rojos dominantes |
| Rec.601 | 0,299 / 0,587 / 0,114 | El antiguo (vídeo de definición estándar, el «perceptual 0,30/0,59/0,11»); no usarlo en lugar del 709 |
| Sensor de tu cámara | Los de su perfil en SASpro (respuesta del sensor) | Con azules de reflexión o mucho Hα: Rec.709 casi no cuenta el azul (0,07) y cuenta poco el rojo, el cociente L/Y se dispara allí y esos colores se lavan |
| Igual | 1/3 / 1/3 / 1/3 | Canales con señal parecida; el que menos ruido de color deja |
| Max (máximo de los canales) | — | Solo paletas de banda estrecha (cada canal es una raya): en RGB de banda ancha falsea la luminancia |
| Por SNR | `w ∝ 1/σ²` | Canales con ruido muy distinto |

- Luminancia sintética (sin L real): la misma fórmula con uno de esos perfiles (o alta resolución 0,4/0,4/0,2).
- En SASpro, `lrgbCandidatos` compara perfiles (Rec.709, sensor, igual), fuerza, pedestal, ruido de color y saturación previa, y el Recombine Luminance de SASpro; mide cuánto se lavan los azules y los rojos, el ruido de color del cielo, el detalle ganado y la SNR de la L frente a la del RGB (si la L tiene menos SNR, no aporta).

**Composición natural Hα/OIII + RGB (OSC; la que gustó en una nebulosa de emisión y reflexión)**

1. Estirar por separado con el mismo estirado (el que gane en `estirarCandidatos`, al mismo cielo) la RGB sin estrellas y el Hα (sin su saturación propia).
2. `hx = max(Has − mediana(Has), 0)`, anulado cerca de estrellas muy brillantes. R += ~1,5·hx, G += ~0,2·hx, B += ~0,45·hx (rosa natural Hα + Hβ). En nebulosa de emisión y reflexión se eligió un rojo de 1,40–1,49 frente a 1,65: más rojo tapa los blancos.
3. La suma satura el rojo en las zonas brillantes: calcular sin truncar y aplicar la **rodilla suave** sobre el máximo de los tres canales (Anexo E).
4. El Hα de un dual band OSC sale de la desmezcla (Paso 7 lineal) con el continuo restado (Paso 16 lineal). Alternativa: la inyección en tres partes de aescaffre (R condicional + realce de luminancia + capa de detalle) con máscara de nebulosa derivada del Hα (clipLow 0,04, blur 8; fuerza ~0,65, umbral 0,3).
5. Blancos y azules de reflexión, nebulosidad de fondo en Hα y compresión de altas luces: Anexo E. Curvas y saturación: Paso 5. NXT tras los realces: Paso 6.
6. Ajustar el nivel del fondo al final con una curva de L* o de la luminancia (el valor objetivo está en el perfil), no con una curva K: la K aplica la misma curva a R, G y B y cambia el tono y la saturación.
7. El OIII de un dual band en una nebulosa sin OIII sólo aporta continuo de reflexión y ruido: medirlo y descartarlo si no añade señal (NOVA descarta la paleta bicolor si Hα/OIII > 20). Una nebulosa de reflexión captada con dual band no pasa por una paleta: su color es continuo de banda ancha (RGB). Lo mismo una nebulosa de **emisión y reflexión** (polvo azul junto a estrellas brillantes): Hα inyectado en el RGB, no paleta, aunque la banda estrecha tenga más horas; la paleta pierde el azul de reflexión (nebulosa de emisión y reflexión, 19 nov 2026).

**Paleta: cuándo y cómo se elige**

- "**Cuándo:** nebulosa de emisión (región HII, nebulosa difusa), resto de supernova o nebulosa planetaria con datos de banda estrecha o dual band, y el usuario no ha dicho qué paleta quiere. Antes de componer el color final, generar previews pequeñas de varias paletas y pedirle que elija (pregunta de una palabra, con una recomendada). Mientras contesta, seguir con lo que no depende de la paleta (estrellas, máscaras). No aplicar a reflexión, nebulosas oscuras ni galaxias... Sin banda estrecha no hay paletas: RGB o LHa-RHaGB."
- Previas: capas Hα y OIII (y SII si hay) **sin estrellas**, con gradiente corregido, continuo restado si procede, registradas y estiradas **con el mismo estirado**; la galería la da `paletasCandidatos`: enseñarla y preguntar (pregunta de una palabra, con una recomendada).

**Fórmulas de referencia**

| Paleta | Fórmula |
|---|---|
| Classic HOO | R = H, G = O (o la mezcla del Blend), B = O |
| Classic SHO | R = S, G = H, B = O |
| Classic Hubble (HSO) | R = H, G = S, B = O |
| Foraxx Classic bicolor (sin SII) | R = H; G = ho·H + ~ho·O; B = O |
| Foraxx Classic (con SII real) | R = o·S + ~o·H; G = ho·H + ~ho·O; B = O |
| Foraxx HOS sin SII (subtle) | R = H; G = 0,88·(ho·H + ~ho·O) + 0,12·O; B = o·S′ + ~o·O, con S′ = 0,78·O + 0,22·(ho·H + ~ho·max(0, H − 0,22·O)) en Soft |
| HOO con límite al OIII (NOVA) | `O = min(OIII, 0,85·Hα)`, R = Hα, G = 0,15·Hα + 0,90·O, B = O |
| Natural (cuatro rayas) | R = 0,85·Hα + 0,15·SII; G = 0,6·OIII + 0,25·Hβ + 0,15·Hα; B = 0,7·OIII + 0,3·Hβ. Sin Hβ: G = 0,85·OIII + 0,15·Hα, B = OIII; sin SII, R = Hα |

**Usar todas las rayas.** Con varios masters de banda estrecha o dual band (p. ej. HaO3 + SII/Hβ + SII/OIII), **todas** entran en la paleta: cada dual band se desmezcla (Paso 7 lineal), las capas de la misma raya se unen pesando por ruido (OIII de HaO3 + SO3, SII de SHb + SO3) y el Hβ del SII/Hβ entra en la Natural, que es la que más señal aprovecha cuando el Hα domina: el Hβ es el mismo gas que el Hα, ~3 veces más débil, y da señal limpia al turquesa donde el OIII es flojo (nebulosa de emisión, 26 oct 2026: la mejor versión hasta hoy, 20,7 h). Dejar un master sin usar es tirar señal: decirlo si se hace.

con `~x = 1 − x`, `o = p(O)`, `ho = p(H·O)`, `p(x) = x^~x`.

- "Con sólo Hα y OIII no hay SHO real: llamarlo pseudo-SHO."
- "Sin SII real crea un SII sintético: 0,6·Hα + 0,4·OIII con Blend Soft (Neutral 0,5/0,5, Hard 0,7/0,3); para las Foraxx usa otro más cercano a Hα (0,85·Hα + 0,15·OIII en Soft). Cualquier paleta S con sólo Hα/OIII es pseudo-SHO: decirlo."

**Herramientas**

- Las fórmulas de paleta vienen de **AutoPalette Studio v1.2.0** (Raúl Hussein, Suite Astrocitas), leídas de su código; aquí se aplican sobre capas estiradas con el mismo estirado.
- Blend mode (mezcla del canal compartido): Neutral 50/50, **Soft 60/40 (defecto)**, Hard 70/30. HOO: G = b·Hα + (1−b)·OIII. SHO: R = b·S + (1−b)·H, G = b·H + (1−b)·O.
- Familias Foraxx (SHO, HOS, OHS, HOO, HSO, OSH, SOH, 6 variantes cada una). Exigen SII real; en SASpro entran en `paletasCandidatos`, en Siril no.
- **Foraxx dinámica** en `paletasCandidatos` de los dos programas (3 dic 2026, la de PixInsight y del Perfect Palette Picker de SASpro): la **bicolor** (`Foraxx_bicolor`) sólo con Hα y OIII, siempre entre las candidatas HOO: R = H, G = ho·H + ~ho·O, B = O. Donde hay mucho Hα y OIII el verde lo da el Hα (dorado) y donde sólo hay OIII, el OIII (turquesa): transiciones oro → azul sin SII sintético. Con SII real, la **clásica** (`Foraxx`): además R = o·S + ~o·H. (En SASpro, la `Foraxx` con SII era hasta el 3 dic una fija, R = (S+H)/2, G = √(H·O); ahora es la dinámica.)
- Con dual band, el canal "SII" no existe: un G sin desmezclar es ≈ 0,11·Hα + 0,93·OIII. Usar siempre la desmezcla del Paso 7 lineal.

Sin SII real, las paletas con S son pseudo: marcarlas.
- Con la elegida: la misma fórmula a resolución completa y **sin estrellas**; después saturar, preparar la capa de estrellas RGB estirada (nunca sobre la paleta) y recombinar. Si domina el verde (casi siempre la raya de Hα en G), quitar verde suave y medir G/max(R,B) antes y después. Sin SII real, las paletas con S usan un SII sintético y se dicen «pseudo».
- Avisos: no hay fórmula Foraxx oficial única (la ficha C10-34 de astro-photographie no coincide con AutoPalette Studio: usar la de AutoPalette); en SHO sin equilibrar sale verde entero porque domina Hα (nebulosa de emisión grande, 8 nov 2026: G/max(R,B) ≈ 1,36); quitar verde en el cielo no lo corrige porque mira sólo el cielo: lo hace la composición de la paleta.

**Normalización de banda estrecha** (proceso de normalización por rayas)

- Equilibra la intensidad de los canales con **Hα siempre como referencia**: aplica a cada canal una MTF para que su desviación positiva media sobre la mediana iguale la del Hα, sólo por encima del punto de sombra (**shadowpoint 1 = desde la mediana; 0 = toda la imagen**). "Es un ajuste estético: cambia las proporciones entre rayas (documentarlo)."
- "Vale en lineal o no lineal, pero con **Lightness = Off en lineal**."
- Paleta: SHO, HOO, HSO, HOS (dual band OSC → HOO). En HOO toma el OIII del canal verde (más SNR en OSC); R = Hα, B = OIII normalizado y G = (1−amount)·base + amount·mezcla, con Mode1 = Hα original sobre OIII normalizado, Mode2 = OIII normalizado sobre OIII original, Mode3 = Hα original sobre OIII original.
- Otros: quitar verde (`G = min(G, (R+B)/2)`, no en HOO), OIII boost y SII boost, Highlight reduction, Brightness. Orden interno: normalización → SCNR → Lightness → Highlight reduction → Brightness.


**Qué recomendar**

| Objeto | Recomendación |
|---|---|
| Región HII / nebulosa difusa | HOO (simple, rojo/cian) o Foraxx (transiciones oro → azul más suaves); con Hβ (dual band SII/Hβ) o varias rayas, la Natural entre las candidatas |
| Con SII real | SHO/Hubble para separar zonas de ionización |
| Resto de supernova | SHO o Foraxx (HOO con dual band); filamentos finos; validar el OIII débil antes de realzarlo |
| Planetaria | Colores próximos a los reales (OIII azul-verde, Hα/NII rojo), HOO o RGB + banda estrecha; núcleo con HDR o tomas cortas |
| OIII débil | Mezcla no lineal o HOS; OIII boost moderado, nunca hasta llenar el campo de cian |

**Cómo hacerlo:** en Siril, [Anexo I](../anexos/I-siril.md); en SASpro, [Anexo K](../anexos/K-saspro.md).

**Color del OIII con su máscara** (opcional, después de elegir la paleta; vídeo de Seti Astro de NGC 7000, 3 dic 2026)

- Cuándo: paleta HOO/SHO/Foraxx ya estirada en la que el OIII sale turquesa apagado o se pierde contra el Hα. Sobre la paleta **estirada** y mejor sin estrellas; en lineal se niega.
- Qué hace `oiiiColorCandidatos(oiii: <OIII estirada, vista o fichero>)`: la capa OIII estirada, suavizada (σ 2–4 px, 3 por defecto) y con el cielo a 0 (cielo del OIII + 2 ruidos), es la máscara; una curva por canal **anclada en el cielo de ese canal** (no lo mueve) sube el azul +0,05 / +0,10 / +0,15 en la mediana de la zona de OIII, y la variante **cian** sube además el verde la mitad (+0,10 / +0,05). La curva sube suave desde el cielo, llega a +Δ en la mediana y vuelve a 0 en el blanco: no recorta. Un Δ que no cabe (mediana ya alta) sale en errores.
- Medidas y topes: `azul_ganado_lab` (lo que baja b* en la zona de OIII, > 0,3), `croma_zona_pct`, `giro_tono_grados` (≤ 90°: el turquesa, tono Lab ~200–230°, pasa a azul, ~300°) y que el tono **no acabe en violeta/magenta** (≥ 305°: pasa si el OIII está dentro del Hα rosa; entonces mejor la variante cian o nada; giro y violeta sólo cuentan si el color medio de la zona tiene croma ≥ 5: en un OIII casi gris, como el de IC 1396 en HOO, el tono no dice nada), `cambio_cielo_pct` (< 0,5 %), `fuga_pct` fuera de la máscara (≤ 10 %) y recortes nuevos. Recomienda el **mayor** que cumple; el color es interpretación: enseñar la galería.

**Control.** Comparar la paleta elegida con la composición natural (Hα/OIII + RGB) como referencia. Vigilar: fondo teñido, OIII que inunda el campo de cian, estrellas de color de paleta (deben venir de la RGB), transiciones de máscara. "Una paleta es una convención, no el color real: decirlo en el dosier."
