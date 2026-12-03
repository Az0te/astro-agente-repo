# Detalle del Paso 6 lineal: Composición HDR

[← Ficha del paso](../lineal/06-hdr-composition.md) · [Índice](../SKILL.md)

Material de apoyo de la ficha: cómo compara `componerHDR` la composición propia con HDR Composition de SASpro, la rampa automática y las medidas en M31, B33 e IC 63 (1 dic 2026). La ficha manda.

<a id="comparacion"></a>
**Dos composiciones, el usuario elige (SASpro 2.1.2, 1 dic 2026).** `componerHDR` hace por defecto la propia (razón de flujo en estrellas no saturadas y cielo por canal; escala de la corta) y la de **HDR Composition** de SASpro (ajuste lineal robusto por canal larga ≈ a·corta + b en lo no saturado, máscara que crece hacia fuera; escala de la larga y, si el pico recuperado pasa de 1, dividido por él), con el mismo umbral, crecimiento y suavizado (sin umbral, la de SASpro usa su 0,8, o la meseta medida si queda por debajo). Mide en las dos la **costura** en el borde de la máscara, cuánto se aparta el núcleo saturado de la corta, la meseta que queda, el ruido del cielo en la escala de la corta y los píxeles > 1. Regla del recomendado: fallo grave de una composición si tiene > 0,01 % de píxeles sobre 1, el núcleo saturado se aparta > 10 % de la corta (no lo recupera), costura > 5 % o el orden larga/corta al revés; si sólo falla una, gana la otra (si fallan las dos, queda la propia y hay que revisar parámetros o la corta). Si ninguna falla, SASpro pierde con 1 punto más de costura, 2 más de meseta o 2 más de desvío, gana si mejora en algo de eso sin perder en nada, y si no son equivalentes y queda la propia. Pasada final (1 dic 2026, commits 211cfba, 2a8169c, 3a7d0ee, a1487ca). **Razón** en estrellas no saturadas con apertura de **3 × FWHM**: la fija de 4 px se quedaba un 5–10 % corta (IC 63: 3,62 / 3,68 / 3,52). **Tres medidas de costura:** (1) en el borde de la máscara, > 5 % = fallo grave; (2) en un anillo común de 2–8 px alrededor de las estrellas saturadas, con el cielo restado, la que se usa para comparar las dos (> 1 punto de diferencia decide); (3) anillo de 16–64 px, sólo informativo. Sólo cuentan los píxeles donde la corta pasa de 30 × su ruido. Ojo: las alas de la larga traen un +40–80 % de luz a 2–8 px de las estrellas saturadas, así que la costura del anillo nunca es cero.

| Objeto (costura en el borde de la máscara) | Propia | SASpro 2.1.2 | SASpro dev (aec8cd0) | Recomendado |
|---|---|---|---|---|
| M31 OSC 120/60 s | 1,02 % | 8,91 % | 7,54 % | propia |
| B33 A | 0,7 % | 15,4 % | 11,1 % | propia |
| B33 B | — | — | — | empate propia–dev |
| IC 63 OSC 120/30 s | 0,66 % | 7,53 % | 4,12 % (1/7: 2,85 %) | dev |

La 2.1.2 instalada falla en la escala con masters de noches distintas (B33: −11 / −25 %); cuando salga la versión con el arreglo de dev, `componerHDR` puede pasar a usar la de SASpro por defecto.

**Rampa según el ruido de la corta (`rampa="auto"`, 1 dic 2026, con Frank).** Una rampa ancha esconde la costura pero mete la corta escalada en el halo de las estrellas, y la corta escalada es más ruidosa en la proporción r = ruido del cielo (paso alto: imagen − mediana 5×5, MAD) de la corta × su escala / el de la larga, peor canal. `componerHDR` mide r y la FWHM de la larga: con **r ≤ 1,3** usa la **ancha** (crecer ≈ 6 FWHM, bajada en `suavizar` px), si no la **estrecha** (crecer 3, bajada en `suavizar` px), en la propia y en la de SASpro. Medido (costura en el borde de la máscara R/G/B; ruido = media 4–32 px del resultado / la larga, peor canal):

| Objeto | r | FWHM larga | Rampa | Propia: costura · ruido · s | SASpro dev 994e2b2: costura · ruido · s |
|---|---|---|---|---|---|
| M31 OSC 120/60 s | 0,93 | 2,76 | ancha (17 px) | 1,6/0,9/0,8 % · 0,82 · 27 s | 0,55/0,24/0,20 % · 0,82 · 5,6 s |
| B33 A 60/30 s | 2,04 | 2,26 | estrecha (3 px) | 12,1/4,8/−1,8 % · 1,11 · 23 s | 11,0/5,8/−1,0 % · 1,00 · 3,9 s |
| IC 63 OSC 120/30 s | 3,51 | 4,58 | estrecha (3 px) | −1,1/−0,7/6,5 % · 1,00 · 98 s | −1,9/−0,7/5,1 % · 1,00 · 17 s |

Con la ancha en B33 la costura bajaba al 0,2–0,6 % pero el ruido junto a las estrellas se doblaba (1,95–2,03): es un compromiso. Propia en B33: 3 px 12 % y ruido ×1,1; 6 px 7,5 % y ×1,2; 13 px 1,3 % y ×1,9 (con toda la rampa en 2 FWHM, 1 + 4 px, la costura subía al 18,9 %). Si con la estrecha la costura del borde pasa del 5 %, `rampa.aviso` lo dice y propone un número de px intermedio (`rampa=6`…); mirar las dos a 1:1. `crecer` dado a mano deja la máscara de antes.

**Perfil L/(k·S) junto a los núcleos recortados (IC 63).** Ni joroba azul a 10–20 px ni crecimiento con el brillo de la estrella (no es un reflejo de filtro): B va ~5 % sobre G de 2 a 30 px. El anillo de colores de γ Cas es de la corta (una tanda, un ángulo de rotador: anillos de +3–8 % a 390–700 px con saltos de color de ±6–8 %); en la larga (3 noches, rotador 0° y 196°) quedan emborronados. La costura de la HDR cae dentro de ese halo y se ve como un aro de color: con estrellas de halo grande, mejor sacar las estrellas de la larga o tratar el halo aparte (`halosCandidatos`).

La propia: color del núcleo igual al de la corta; con ella da igual combinar el RGB antes o hacer el HDR por canal. **Razón por canal:** con mono y rueda, la larga y la corta de cada filtro pueden ser de noches distintas (B33: R 1,83, G 2,64, B 2,23 frente a 2,25 en luminancia); con una sola razón la costura llegaba a ±17 % en un canal. `componerHDR` mide la razón de cada canal en estrellas (con < 20, la de luminancia) y da la costura del peor canal. Fallos ya corregidos: la máscara no llegaba a 1 en núcleos de estrella pequeños (M31: desvío 25,5 %). Ver las dos a 1:1 **con el mismo estirado** en el núcleo y en la costura antes de elegir; seguir con una y cerrar la otra.
