# Detalle del Paso 2 no lineal: LRGB / Paleta

[← Ficha del paso](../no-lineal/02-lrgb-paleta.md) · [Índice](../SKILL.md)

Material de apoyo de la ficha: pesos de luminancia, `lrgbCandidatos` de SASpro, la Foraxx dinámica, la normalización de banda estrecha y el color del OIII con su máscara (`oiiiColorCandidatos`). La ficha manda.

<a id="lrgb"></a>
**Pesos de luminancia y `lrgbCandidatos`**

| Perfil | wR / wG / wB | Cuándo |
|---|---|---|
| Rec.601 | 0,299 / 0,587 / 0,114 | El antiguo (vídeo de definición estándar, el «perceptual 0,30/0,59/0,11»); no usarlo en lugar del 709 |
| Max (máximo de los canales) | — | Solo paletas de banda estrecha (cada canal es una raya): en RGB de banda ancha falsea la luminancia |

- En SASpro, `lrgbCandidatos` compara perfiles (Rec.709, sensor, igual), fuerza, pedestal, ruido de color y saturación previa, y el Recombine Luminance de SASpro; mide cuánto se lavan los azules y los rojos, el ruido de color del cielo, el detalle ganado y la SNR de la L frente a la del RGB (si la L tiene menos SNR, no aporta).

<a id="foraxx"></a>
**Foraxx dinámica**

- **Foraxx dinámica** en `paletasCandidatos` de los dos programas (3 dic 2026, la de PixInsight y del Perfect Palette Picker de SASpro): la **bicolor** (`Foraxx_bicolor`) sólo con Hα y OIII, siempre entre las candidatas HOO: R = H, G = ho·H + ~ho·O, B = O. Donde hay mucho Hα y OIII el verde lo da el Hα (dorado) y donde sólo hay OIII, el OIII (turquesa): transiciones oro → azul sin SII sintético. Con SII real, la **clásica** (`Foraxx`): además R = o·S + ~o·H. (En SASpro, la `Foraxx` con SII era hasta el 3 dic una fija, R = (S+H)/2, G = √(H·O); ahora es la dinámica.)

<a id="normalizacion"></a>
**Normalización de banda estrecha** (proceso de normalización por rayas)

- Equilibra la intensidad de los canales con **Hα siempre como referencia**: aplica a cada canal una MTF para que su desviación positiva media sobre la mediana iguale la del Hα, sólo por encima del punto de sombra (**shadowpoint 1 = desde la mediana; 0 = toda la imagen**). "Es un ajuste estético: cambia las proporciones entre rayas (documentarlo)."
- "Vale en lineal o no lineal, pero con **Lightness = Off en lineal**."
- Paleta: SHO, HOO, HSO, HOS (dual band OSC → HOO). En HOO toma el OIII del canal verde (más SNR en OSC); R = Hα, B = OIII normalizado y G = (1−amount)·base + amount·mezcla, con Mode1 = Hα original sobre OIII normalizado, Mode2 = OIII normalizado sobre OIII original, Mode3 = Hα original sobre OIII original.
- Otros: quitar verde (`G = min(G, (R+B)/2)`, no en HOO), OIII boost y SII boost, Highlight reduction, Brightness. Orden interno: normalización → SCNR → Lightness → Highlight reduction → Brightness.

<a id="oiii"></a>
**Color del OIII con su máscara** (opcional, después de elegir la paleta; vídeo de Seti Astro de NGC 7000, 3 dic 2026)

- Cuándo: paleta HOO/SHO/Foraxx ya estirada en la que el OIII sale turquesa apagado o se pierde contra el Hα. Sobre la paleta **estirada** y mejor sin estrellas; en lineal se niega.
- Qué hace `oiiiColorCandidatos(oiii: <OIII estirada, vista o fichero>)`: la capa OIII estirada, suavizada (σ 2–4 px, 3 por defecto) y con el cielo a 0 (cielo del OIII + 2 ruidos), es la máscara; una curva por canal **anclada en el cielo de ese canal** (no lo mueve) sube el azul +0,05 / +0,10 / +0,15 en la mediana de la zona de OIII, y la variante **cian** sube además el verde la mitad (+0,10 / +0,05). La curva sube suave desde el cielo, llega a +Δ en la mediana y vuelve a 0 en el blanco: no recorta. Un Δ que no cabe (mediana ya alta) sale en errores.
- Medidas y topes: `azul_ganado_lab` (lo que baja b* en la zona de OIII, > 0,3), `croma_zona_pct`, `giro_tono_grados` (≤ 90°: el turquesa, tono Lab ~200–230°, pasa a azul, ~300°) y que el tono **no acabe en violeta/magenta** (≥ 305°: pasa si el OIII está dentro del Hα rosa; entonces mejor la variante cian o nada; giro y violeta sólo cuentan si el color medio de la zona tiene croma ≥ 5: en un OIII casi gris, como el de IC 1396 en HOO, el tono no dice nada), `cambio_cielo_pct` (< 0,5 %), `fuga_pct` fuera de la máscara (≤ 10 %) y recortes nuevos. Recomienda el **mayor** que cumple; el color es interpretación: enseñar la galería.
