# Anexo L: SyQon Studio en Siril y SASpro

SyQon Studio trae un programa de línea de comandos, `syqon-cli`. Siril y SASpro (`syqon.py`, el mismo fichero en `siril/herramientas` y `sas/herramientas`) lo usan como un candidato más dentro de las comparativas. Nunca va solo: se mide como los demás y se elige por las medidas (regla «comparar siempre»). Si SyQon Studio no está instalado, o el modelo no tiene licencia (código 4), el candidato aparece en `omitidos` y el paso sigue sin él.

`ping` dice si está, su versión y qué modelos gratuitos hay.

| Modelo (gratuito) | Paso | Dónde entra | Cuándo sirve |
|---|---|---|---|
| `deep-gradient` | L9 gradiente | `gradienteCandidatos` en los dos | Solo en lineal. Necesita internet (referencia del cielo de SyQon) y las bases de ASTAP; con la casilla Internet desmarcada va en `omitidos`. Corre en CPU y tarda de 5 s a ~2 min |
| `prism-essential` | L14 / L15 ruido | `ruidoCandidatos` (SASpro) y `reducirRuidoCandidatos` (Siril) | **Solo en lineal**: con imagen estirada `syqon-cli` da código 2 y se omite |
| `axiom-mini` | L15 estrellas | Siril: `estrellasCandidatos`. SASpro: `separarEstrellas(motor: "syqon_cli")` | **Solo con la imagen estirada** (`--domain nonlinear`). En lineal se niega: la starless sale plana (`--axiom-stretch auto`) o con una rejilla magenta y la capa de estrellas solo en verde (`identity`) |
| `parallax-nano` | L11 / L13 deconvolución | `deconvolucionCandidatos` (SASpro) y `nitidezLineal` (Siril), como variante **experimental** | En lineal recorta los núcleos a 1,0 desde la etapa de corrección. Se lanza con corrección + deblur, sin reducción y con `--application 0,5`, y se cuentan los píxeles saturados: si son más que en la original, queda descartado. |

Los modelos de pago (`axiom`, `prism-advanced`/`-ultra`/`-max`, `parallax`) solo se usan si el usuario los pide y la licencia los admite (código distinto de 4).

**Dónde rinde (comparativa con masters enteros de una nebulosa de emisión y reflexión, una galaxia grande y una nebulosa que llena el campo, 22 nov 2026).**
- **DeepGradient: no ganó en ninguno.** En una galaxia grande se la comió: el modelo copia el núcleo y se lleva el 78 % del objeto. En la nebulosa que llena el campo, dejó 3,2 veces el gradiente y el modelo copia la nebulosa. En la nebulosa de emisión y reflexión dejó algo más de gradiente que el polinomio fuera del halo. Si sale recomendado en una galaxia grande o en una nebulosa que llena el campo, desconfiar y mirar su modelo.
- **Prism: cumple siempre y no gana.** Baja el ruido un 38–63 % sin perder contraste, en 4 s, pero TGV y NXT 0,7 bajan más con los mismos controles. Su residual lleva algo de estructura (2–5): mirarla a ojo.
- **Parallax: solo afina en galaxias.** En una galaxia grande dejó la FWHM en 2,78 px a aplicación 0,5, mejor que BXT (3,17) y sin saturar. En las nebulosas no cambió la FWHM. Con aplicación 1,0 satura en los tres objetos: como mucho 0,5.
- **Axiom deja más restos que StarX.** StarX deja de 1,5 a 2,6 veces menos restos de estrellas. Axiom conserva algo más de nebulosa, alisa la starless (ruido ×0,3–0,55) y baja el fondo un 4–17 %. Es la alternativa cuando no hay StarX.
