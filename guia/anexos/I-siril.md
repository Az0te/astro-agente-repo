# Anexo I: cómo se hace cada paso en Siril

[← Índice](../SKILL.md)

Bajo demanda: sólo hace falta con el servidor **sirilastropilot** conectado (Siril 1.4 con el script SirilAstroPilot lanzado). Las fichas dicen **qué** hacer y con **qué criterios**; aquí sólo está **con qué herramienta o comando de Siril**. Los nombres de las medidas son los mismos que en las fichas.

<a id="arranque"></a>
## Arranque en Siril (leer con SKILL.md)

**Entorno.** Siril 1.4 con el script SirilAstroPilot lanzado (puente) y el servidor MCP `sirilastropilot`, o el chat de SirilAstroPilot. Cada herramienta es una entrada del manifiesto de Siril, con sus parámetros. El agente no escribe comandos de Siril salvo con `comandoSiril` (lista blanca).

**Herramientas por paso** (en negrita las que comparan; el elegido se pone con `aplicarCandidato`)

| Paso | Herramientas |
|---|---|
| L1 Análisis | `analizarMaster`; con internet, `documentarObjeto` siempre (y `simbad`, `wikipedia`, `leerWeb` si hace falta) |
| L2 Inventario | `inventarioSubs` (sólo cabeceras) |
| L3–L4 Selección, calibración y apilado | `revisarCalibracion` → **`apilarCandidatos`** (deja el master cargado) |
| L5 Alineado y recorte | con 2 o más masters, `alinearMasters` (alinea y recorta todos; después se trabaja con los `_alin`); con uno, `recortarBordes`. Después, **siempre** (con uno o con varios) `revisarRecorte` (obligatorio antes del gradiente; seguir con los `_rec`). `gradienteCandidatos` se para si se han abierto varios masters sin alinear, salvo que ya coincidan (mismo tamaño, sin bordes vacíos, estrellas en el mismo sitio) |
| L7 Dual band | `desmezclarDualBand`; `unirCapas` para capas de la misma raya |
| L8 Astrometría | `resolverAstrometria` |
| L9 Gradiente | **`gradienteCandidatos`** → `aplicarCandidato` |
| L11 / L13 Deconvolución | **`nitidezLineal`** (solo corregir o completa) → `aplicarCandidato` |
| L12 Color | **`calibrarColor`** (SPCC, obligatoria; PCC si la cámara no está en la base); `equilibrarColor` (balance por estrellas) sólo si falla |
| L10 Combinación | `combinarRGB` (R, G, B mono); inyección: **`combinarCandidatos`** → `aplicarCandidato` (tras L13, antes de L15) |
| L14 Ruido suave | **`reducirRuidoCandidatos`** → `aplicarCandidato` |
| L15 Estrellas | **`estrellasCandidatos`** → `aplicarCandidato`, o `separarEstrellas` |
| L16 Continuo | `restarContinuo` (sólo capas que siguen solas: ruta de paleta; en galaxias con las capas con estrellas, `tipo: "galaxia"`, y `sin_estrellas: {nb, continuo}` para comparar los nudos HII). En NO lineal, la emisión en pantalla sobre el RGB estirado cargado: `combinarEstiradoCandidatos(paleta: <fichero>)` o `(ha, oiii)` |
| NL1 Estirado | **`estirarCandidatos`** → `aplicarCandidato` |
| NL2 Paleta (banda estrecha) | **`paletasCandidatos`** → `aplicarCandidato`; (opcional) **`oiiiColorCandidatos(oiii: <fichero OIII estirado>)`** → `aplicarCandidato` |
| NL3 Verde | `quitarVerde` |
| NL5 Realces | **`fondoCandidatos`** (fondo, antes del contraste), **`nucleoCandidatos`** (galaxias, antes de saturar), **`hdrCandidatos`** (zonas quemadas, cualquier objeto), **`contrasteCandidatos`**, (galaxias) **`brazosDebilesCandidatos`** (brazos débiles y halo, con previa), (opcional) **`ortonCandidatos`**, **`saturacionCandidatos`** → `aplicarCandidato`; opcionales con polvo, IFN o nebulosa oscura: **`polvoContrasteCandidatos`** (antes de saturar) y **`colorSelectivoCandidatos`** (después) |
| NL6 Ruido final | **`reducirRuidoCandidatos`** → `aplicarCandidato` |
| NL8 Estrellas | `recombinarEstrellas` con `estirar_estrellas` (estira la capa lineal: arcsinh, `"racional"` o `"comparar"`; `"comparar"` y el de 80–90 % `visibles_pct`, en todos los tipos); si las estrellas dominan, **`reducirEstrellasCandidatos`** → `aplicarCandidato` |
| NL9 Recombinación | `recombinarEstrellas`; después, si las estrellas dominan, **`reducirEstrellasCandidatos`** → `aplicarCandidato` |
| NL10 Exportación | `exportarFinal` (en galaxias, esquinas y bordes a ≤ 0,02 del cielo: si no, `fondoCandidatos` con su «aplanado» o el crop que propone) |
| L6 HDR | **`componerHDR`** (larga + corta, FITS alineados, en lineal; la HDR propia de SetiAstroPilot, sin la de SASpro) → FITS nuevo en la escala de la corta → `abrirImagen` y `previa` del núcleo. HDR siempre con distinta exposición, aunque la larga no sature (`sin_meseta`); nunca se descarta un master ni se juntan con `unirCapas` |
| Sin herramienta | L17, NL4, NL7, NL11: la ficha, con `comandoSiril` para lo que esté en la lista blanca |

**Siempre disponibles:** `ping`, `imagen` (datos de la imagen cargada), `estadisticas`, `previa`, `verPrevia` (previas sueltas de una comparación en detalle), `registro` (consola de Siril), `abrirImagen`, `guardarImagen`, `deshacer`, `comandoSiril`, `estado` (trabajos largos), `diagnosticoManchas` (manchas del cielo), `compararFinales` (finales estirados). El puente tiene además `rehacer`, `estrellas`, `listaSPCC`, `quitarPatron2px` y `medirRendimiento`, que el chat no ofrece al modelo (depuración o casos raros).

**Internet.** `documentarObjeto` (identifica el objeto por OBJECT o por la astrometría y junta tipo, señal esperada, resumen y estrellas brillantes del campo), `simbad`, `wikipedia` y `leerWeb` (sólo https). Sólo con la casilla Internet del chat marcada; si no, se niegan: no reintentar.

**Guardar.** Siril abre XISF pero no lo guarda: las versiones van en `.fit` (32 bits en coma flotante, como el master).

## Cómo funciona

- Siril tiene **una sola imagen cargada**: no hay vistas ni ids. Las herramientas trabajan siempre sobre ella; valores en 0–1, coordenadas como en pantalla.
- Las herramientas **…Candidatos** comparan sin tocar la imagen: aplican cada candidato, lo miden, lo guardan aparte (con una miniatura del resultado y otra de lo que quita, para la galería del chat) y dejan la imagen como estaba. El elegido se pone con `aplicarCandidato(id)` (exactamente el que se midió, con deshacer). Si la imagen cambió entre medias, se niega.
- Las que cambian la imagen dejan deshacer (`deshacer`, `rehacer`). Guardar cada versión con `guardarImagen` (nunca sobre el master) antes del paso siguiente.
- `previa` da un JPG con el autoestirado de Siril (o un recorte al 100 % con `rect`) para mirar; en lineal, por canal (un master sin calibrar sale azul o verde con el enlazado); `estadisticas` mide; `registro` enseña la consola de Siril cuando algo falla.
- `comandoSiril` ejecuta un comando de procesado de una lista blanca (nada que cargue, guarde o lance scripts). Sólo para lo que no tenga herramienta.
- Programas externos que se usan si están instalados: GraXpert (fondo), StarNet2 y StarX (estrellas), y la IA de RC Astro por su programa de línea de comandos (`rc-astro`: StarX, NoiseX, BlurX, con la licencia que ya se tenga).

## Preprocesado y apilado

| Paso | Herramienta | Con qué en Siril | Medidas que devuelve |
|---|---|---|---|
| 2 Inventario | `inventarioSubs` | cabeceras FITS (IMAGETYP o carpeta) | grupos por tipo, filtro, exposición, gain, offset, binning, tamaño y noche; avisos |
| 4 Calibración | `revisarCalibracion` | — | darks, flats y bias (o darks de flats) de cada grupo de lights; qué falta o no encaja |
| 3–4 Apilado | `apilarCandidatos` | `convert`, `stack` (masters), `calibrate` (`-cc=dark`, y `-cfa -equalize_cfa -debayer` en OSC), `register -2pass`, `seqapplyreg -filter-incl`, `stack … rej` con rechazo winsorized, ESD generalizado o ajuste lineal, con y sin `-weight=wfwhm`; con `drizzle` (por defecto `'auto'`): en OSC otra calibración sin `-debayer` (carpeta `process_drz`) y `seqapplyreg -drizzle -scale=1 -pixfrac=1 -kernel=square` (Bayer drizzle ×1), y ×2 (`-scale=2`, pixfrac 1 OSC, 0,5 y 0,7 mono) solo con FWHM mediana < 2 px y ≥ 50 tomas; apila con el rechazo y los pesos del mejor normal | por sub: FWHM ponderada, redondez, estrellas y fondo (se descartan los que pasan de k MAD, como mucho un 30 %); por master: ruido de fondo, FWHM, estrellas, píxeles calientes sueltos |

Trabaja en una carpeta propia (`~/.sirilastropilot/apilado/<proyecto>`) con enlaces a los subs: los ficheros del usuario no se tocan. Con varios grupos de lights se apila uno cada vez (`grupo`); combinarlos es el Paso 10. Es un trabajo largo: el estado del puente enseña el progreso.

<a id="cometas"></a>
### Cometas: dos apilados (`apilarCometa`)

Ficha: [lineal/04-preprocesado.md](../lineal/04-preprocesado.md#cometas) y [Anexo D](D-flujos-por-tipo-objeto.md#cometas). Herramientas de `cometas.py`, con los mismos nombres y criterios que en SASpro:

- **`apilarCometa(carpeta)`**:
  - Primero `planSolo: true`: devuelve tomas, calibración, disco y tiempo, y no toca Siril.
  - Calibra como `apilarCandidatos`. Ficheros sin tipo (CR3 sueltos, sin IMAGETYP ni carpeta «lights») se toman como lights.
  - Registra por estrellas (`register -2pass` + `seqapplyreg`) y dice **N de N**. Apila las estrellas (winsorized 3/3).
  - Busca el núcleo en cada toma (cada toma menos la mediana de todas) y ajusta una recta x(t), y(t) con `DATE-OBS` + `EXPTIME`/2.
    - Si no lo encuentra, pasar `nucleo` (primera toma registrada) y `nucleo_final` (última).
    - Avisa de las tomas fuera de la recta y si el cometa se mueve menos que una estrella: entonces basta el apilado normal.
  - Desplaza cada toma al núcleo de la toma central. Siril no tiene comando de script para su registro de cometas, así que:
    - escribe la traslación en el `.seq` y lanza `seqapplyreg -prefix=cm_`;
    - antes comprueba el signo con 3 tomas (correlación de fase sobre las estrellas);
    - si no cuadra, desplaza cada toma con numpy (Lanczos4).
  - Candidatos del cometa:
    - de Siril: winsorized 3/3 y 1/1, MAD 1/1, mediana;
    - propios: mediana y media 1/1 con las estrellas de cada toma fuera (`mascara_estrellas`, por defecto sí);
    - opcionales: método A (`quitar_restos`: StarX, StarNet2 o propio sobre el mejor, con el núcleo protegido) y método B (`metodo_b`: `seqstarnet` en cada toma; lento).
  - Mide ruido de fondo, restos de estrellas fuera de la coma (por MP) y señal de coma y cola. ★ = menos restos entre los que conservan ≥ 95 % de la señal; empate → menos ruido.
  - Deja cargado el cometa recomendado. Guarda `master_cometa_…` y `master_estrellas_…` con un `.json` de la trayectoria, que usan las otras herramientas. Previas de todos con el mismo estirado y un recorte del núcleo.
- Después, cada apilado por la fase lineal:
  - `gradienteCandidatos` en cada uno, revisando que el modelo no se coma la cola;
  - `resolverAstrometria` y `calibrarColor` **sólo en el de estrellas**, guardándolo antes y después de calibrar;
  - **`transferirColorCometa(estrellas_antes, estrellas_despues, cometa)`**: ajuste lineal por canal entre los dos apilados de estrellas, aplicado al cometa. Se niega si R² < 0,98 (algo más que una calibración lineal).
- `quitarVerde` no se usa en la coma (el verde del C2 es real). El cometa se estira sin separar estrellas.
- Fondo y entrega: `fondoCandidatos(tipo='cometa')` deja el cielo en ~0,10 sin más del 0,01 % de un canal a 0; `exportarFinal(tipo='cometa')` lo acepta hasta 0,13.
- **`combinarCometaEstrellas(cometa, estrellas)`**: capa de estrellas del apilado de estrellas (original − starless, sin el ruido del cielo), apagada a lo largo de la trayectoria del núcleo. `modo` pantalla (los dos con el mismo estirado, por defecto) o suma (lineal). Mide `cola_tapada_pct` y avisa si pasa del 5 %. Resultado cargado y guardado sin sobrescribir.
- **`larsonSekanina`**: sólo análisis (chorros, capas de la coma, estructura de la cola); previas por ángulo, la imagen no cambia.

A mano en la interfaz de Siril, el camino equivalente:
1. Registro por estrellas (`r_`).
2. Gradiente por fotograma si el cometa estaba bajo, con las muestras fuera de la trayectoria.
3. Pestaña de registro «Cometas/asteroides»: núcleo en la primera y en la última imagen (prefijo `comet_`, canal verde en OSC).
4. Apilar `comet_` con cada rechazo y `r_` con winsorized 3/3.
5. Comprobar **N de N** en la consola: alguna versión de Siril 1.4 deja fuera la referencia; si pasa, reconvertir los `r_*.fit` en una secuencia nueva.

## Fase lineal

| Paso | Herramienta | Con qué en Siril | Medidas que devuelve |
|---|---|---|---|
| 1 Análisis | `analizarMaster` | cabecera, estadísticas, detección de estrellas | escala, lineal, fondo 3×3, bordes sin datos (p95 por lado, `cunas_pct`), FWHM y redondez |
| 5 Recorte | `recortarBordes` | `crop` | rectángulo sin cuñas, píxeles quitados por lado |
| 5 Alinear masters | `alinearMasters` | `convert`, `setref`, `register`, `seqapplyreg -framing=min` sobre copias FITS de los masters (RGB primero, de referencia) | desplazamiento y giro de cada uno, tamaño común |
| 7 Dual band OSC | `desmezclarDualBand` de cada dual band; `unirCapas` para las capas de la misma raya | HaO3 → Hα y OIII, S2Hb → SII y Hβ, S2O3 → SII y OIII, por mínimos cuadrados con la respuesta del IMX571 (Hα = rojo, OIII = (verde + azul) / 2 si el filtro no se reconoce); en lineal, FITS mono. Capas de la misma raya de dos filtros: `unirCapas` (ajuste lineal y pesos 1/σ²) | señal de cada capa en ruidos; pesos y bajada del ruido |
| 8 Astrometría | `resolverAstrometria` | `platesolve` (catálogo local de Gaia si está instalado: `catalogo: "localgaia"`) | resuelta, AR/Dec, focal, píxel |
| 9 Gradiente | `gradienteCandidatos` → `aplicarCandidato` | `subsky` polinomio 1 y 2, `subsky -rbf`, GraXpert IA, SyQon DeepGradient (necesita internet), fondo por membrana (Laplace, sin muestras, propio) | `copia_objeto`, `objeto_quitado_pct`, `gradiente_restante`, `irregularidad_cielo`, `objeto_campo_pct` |
| 11/13 Deconvolución | `nitidezLineal` → `aplicarCandidato` | Completa: BlurX (`rc-astro bxt`), `makepsf stars` + `rl` (Richardson-Lucy) y `wiener` de Siril, SyQon Parallax y Cosmic Clarity, los que estén. Solo corregir: BlurX `--correct-only` y Parallax sin deblur | FWHM, redondez, saturadas, `ruido_cambio_pct`, `anillos_oscuros_pct`; ★ = menor FWHM sin artefactos |
| 12 Color | `calibrarColor` (obligatoria), `equilibrarColor` (sólo si falla) | `spcc` (sensor de la cabecera o del perfil, filtro y blanco con los nombres que da `listaSPCC`); `pcc` con `fotometrica: true`; si fallan, fondo neutro + blanco medio de las estrellas no saturadas | cielo por canal antes y después, `dominante_cielo_pct`; en el equilibrado, `factores_rgb`, estrellas usadas y su dispersión de color |
| 10 RGB + banda estrecha | `combinarCandidatos` → `aplicarCandidato` | sobre el RGB lineal calibrado: exceso de Hα en el rojo (y de OIII en verde y azul a partes iguales) escalado por las estrellas (el continuo) y con tope (×1 como mucho duplica la nebulosa), sólo donde la banda estrecha tiene señal y sin las estrellas; se niega si lo cargado parece el propio dual band | nebulosa ganada en Hα y OIII, ruido y dominante del cielo, color de las estrellas. **Ruta de paleta**: `alinearMasters` lee el tiempo total y el filtro de cada master (PCL:TotalExposureTime, LIVETIME o EXPTIME × NCOMBINE) y devuelve `ruta_paso10`; con la banda estrecha ≥ 4 veces la RGB, `combinarCandidatos` se niega en nebulosas salvo `motivo` (emisión y reflexión, o el usuario pide color RGB), `paletasCandidatos` deja de negarse y `exportarFinal` pide la paleta aplicada. |
| 14 Ruido suave | `reducirRuidoCandidatos` | `denoise` a 0,5 / 0,7 / 1,0 (DA3D sólo si es rápido o se pide) y NoiseX 0,3, 0,5, 0,7, 0,75, 0,5 ×2 y 0,7 ×2 por `rc-astro nxt` (si está; no lineal 0,3, 0,5 y 0,3 ×2); SyQon Prism en lineal (si está SyQon Studio) | `ruido_rel`, `ruido_grueso_rel`, `detalle_perdido_pct`; ★ = la que más ruido quita con ≤ 2 % de detalle perdido y sin recortes |
| 15 Estrellas | `estrellasCandidatos` → `aplicarCandidato` | `unclipstars` si hay estrellas saturadas (núcleos rehechos); StarNet2 (ejecutable directo), StarX (`rc-astro sxt`), y, con la imagen estirada, Darkstar de Cosmic Clarity (si está; en lineal se llevaba objeto) y SyQon Axiom Mini | `restos_estrellas_pct`, `agujeros_pct`, `objeto_quitado_pct`; ruta de la capa de estrellas |
| 15 Estrellas (uno solo) | `separarEstrellas` | `unclipstars` si hay estrellas saturadas; `starnet` de Siril o StarNet2 directo | starless cargada, capa de estrellas en fichero |

Notas de la fase lineal:

- **Varios masters (RGB + dual band).** Orden: `alinearMasters([rgb, dualband])` → `desmezclarDualBand(dualband_alin)` → cada capa por su fase lineal (gradiente en el RGB y en las capas Hα y OIII; astrometría, color y deconvolución en el RGB) → con el RGB lineal y calibrado cargado, `combinarCandidatos(ha, oiii)` y `aplicarCandidato` → separar estrellas del RGB combinado y seguir. Si ninguna combinación aporta, seguir con el RGB y componer paleta con las capas en no lineal (`paletasCandidatos(ha, oiii)`). La combinación va siempre después del color de la RGB sola: antes, sesga los factores y tiñe el cielo. Es la misma secuencia de la guía (color → continuo → combinar sin estrellas), no otro orden: en Siril se combina antes de separar estrellas porque `combinarCandidatos` ya hace las dos cosas por dentro: escala el exceso por el continuo medido en las estrellas y deja las estrellas fuera de la inyección. No hay Paso 16 aparte.
- **Cielo neutro.** `estirarCandidatos` iguala el cielo de la starless en lineal antes de estirar (aditivo, en las mismas celdas que mide; `cielo_neutralizado` en el resultado). Después quita el pedestal del cielo, también en lineal (`negro_lineal`, por defecto): deja el mismo resto en los tres canales, de 2/límite de ruido sigmas de la luminancia. Así sale el color real, que en campos de Vía Láctea el pedestal lavaba. Si aun así sale dominante, el resultado la separa en `tinte_cielo_pct` (aditiva en las celdas oscuras y planas: falla a partir del 5 %) y `color_propio_fondo_pct` (crece con la señal: polvo o nebulosa, no es un fallo). `quitarVerde` sólo corrige verde.
- **Varios masters, imagen cargada.** `desmezclarDualBand` deja cargada la imagen que había (`imagen_cargada`); antes de cada paso del RGB, comprobar que la cargada es el RGB.

- **Gradiente.** `gradiente_restante` es la inclinación del plano del cielo que queda (después / antes). Cuando la nebulosa ocupa casi todo el campo, el cielo más oscuro también es nebulosa y la cifra no es fiable (en una nebulosa de emisión grande: 0,55–0,75 con modelos limpios): decide por `copia_objeto` y mirando la previa. Con objeto extenso o polvo (más de un 25 % del campo, o `tipo` nebulosa/polvo) el ★ sólo admite modelos que se lleven ≤ 1 % del objeto y, a gradiente parecido, el que menos se lleve.
- **Color.** `calibrarColor` (SPCC; PCC si la cámara no está), obligatoria, en lineal y antes del ruido; `equilibrarColor` sólo si falla, diciéndolo en el informe. Después, estirado enlazado: los candidatos de `estirarCandidatos` usan la misma curva en los tres canales (GHS, autoestirado y autoGHS enlazados; los ajustes por canal son desplazamientos del negro), así que no deshacen el color. No pases sensor a `calibrarColor`: lo toma de la cabecera de la imagen y, si no lo dice, del perfil; sólo si el usuario lo dice (un sensor deducido del modelo de cámara puede ser otro: ASI2600MC es IMX571, no IMX533). Si la foto es de otro equipo, `ignorar_perfil: true`. SPCC necesita la astrometría.
  - **DSLR.** La base de SPCC de Siril sólo trae algunas Canon y Nikon (no la EOS 6D, por ejemplo). Si la cámara no está, `fotometrica: true` (PCC: fotometría de estrellas, sin curvas de sensor). Las Canon que sí están llevan el filtro de serie «Canon LPF»; una cámara modificada, «Generic / None».
  - **Sin catálogo.** PCC usa el Gaia local (`siril_cat_healpix8_astro.dat`) si está instalado; SPCC necesita además el catálogo local de espectros (Gaia DR3 xp_sampled), y sirve para sensores como el IMX571, no para cámaras que no están en la base. Si el catálogo en línea no responde, `calibrarColor` aplica solo `equilibrarColor` (fondo neutro + blanco medio de las estrellas no saturadas) y lo avisa: el color es aproximado y hay que decirlo en el informe. No repitas la llamada que falló.
- **Dual band solo (sin RGB).** `calibrarColor` con `banda_estrecha: "true"` usa SPCC en modo banda estrecha con las rayas y el ancho del filtro de la cabecera (Hα 656,3 en rojo, OIII 500,7 en verde y azul). Si hay un RGB alineado no hace falta: el dual band se desmezcla y se inyecta en el RGB calibrado. Un tri/quad band como única imagen se calibra como RGB (banda ancha).
- **Deconvolución.** `nitidezLineal` compara y no cambia la imagen. Richardson-Lucy y Wiener de Siril usan la PSF medida en las estrellas de la propia imagen (`makepsf stars -sym`); suben el ruido del cielo y pueden dejar anillos oscuros: por eso `ruido_cambio_pct` y `anillos_oscuros_pct`.
- **Cosmic Clarity.** Si está el script «Cosmic Clarity Native» de los scripts de Siril con sus modelos descargados (se descargan abriéndolo una vez desde el menú Scripts), `nitidezLineal` y `reducirRuidoCandidatos` lo añaden como candidato; si no, va en `omitidos`.
- **Dual band sin debayer.** Un master CFA (1 canal con BAYERPAT) se separa con `extract_HaOIII` de Siril (sin interpolar, a la resolución de Hα); los masters debayerizados siguen por mínimos cuadrados.
- **SyQon Studio.** Si está instalado, `gradienteCandidatos`, `nitidezLineal`, `reducirRuidoCandidatos` y `estrellasCandidatos` añaden sus modelos gratuitos por `syqon-cli` ([Anexo L](L-syqon.md)); si no, van en `omitidos` y el paso sigue.
- **Estrellas.** En campos de Vía Láctea `objeto_quitado_pct` sale alto en todos los motores (quitan también estrellas débiles sin resolver): compara motores entre sí y mira un recorte.

## Fase no lineal

| Paso | Herramienta | Con qué en Siril | Medidas que devuelve |
|---|---|---|---|
| 1 Estirado | `estirarCandidatos` → `aplicarCandidato` | `ght -even` (conserva el color) por pasadas cortas (suave y medio: al 60 y 80 % del ruido límite; fuerte: al fallo; y con la simetría en la señal débil), `ght -independent` (la misma curva en R, G y B, como el estirado enlazado de SASpro; en nebulosas gana si el de luminancia deja el R/G del objeto un 30 % por encima), `asinh` al fallo, por escalas (base con curva arcsinh, detalle con su ganancia), `autostretch`, `autoghs`; punto negro en lineal y por canal; altas luces hacia neutro en GHS y arcsinh | `cielo`, `ruido_rel`, `separacion`, `senal_debil`, `dominante_cielo_pct`, `tinte_cielo_pct`, `nucleo` (color del 0,1 % más brillante), `objeto_rg` (R/G del objeto sobre el cielo), `cero_pct`, `alto_pct`, `no_cumple` |
| 2 Paleta | `paletasCandidatos` → `aplicarCandidato` | desde la dual band cargada (Hα = R, OIII = media de G y B) o desde ficheros de capas estiradas: HOO, HOO suave, HOO con OIII realzado, HOO dinámica, Foraxx bicolor dinámica (R = H, G = ho·H + ~ho·O, B = O; sólo Hα y OIII), SHO y Foraxx clásica dinámica con SII y Natural (cuatro rayas, con hb) | `separacion_tonos_grados`, `verde_residual_pct`, `sat_objeto`, `dominante_cielo_pct` |
| 2 Color del OIII (opcional) | `oiiiColorCandidatos` → `aplicarCandidato` | numpy (`oiii_color.py`) sobre la paleta estirada cargada: máscara = fichero OIII estirado, suavizado (σ 3 px) y con el cielo a 0; curva anclada en el cielo de cada canal que sube el azul +0,05/+0,10/+0,15 en la mediana de la zona de OIII, y cian (+0,10 azul, +0,05 verde). En lineal se niega | `azul_ganado_lab`, `croma_zona_pct`, `giro_tono_grados` (≤ 90°, sin acabar en violeta ≥ 305°), `cambio_cielo_pct` (< 0,5 %), `fuga_pct` (≤ 10 %), `altos_nuevos_pct` |
| 3 SCNR | `quitarVerde` | `rmgreen` (sólo si el verde del cielo sobra) | cielo RGB antes y después |
| 5 Núcleo (galaxias) | `nucleoCandidatos` → `aplicarCandidato` | numpy: base casi gaussiana del tamaño del bulbo; dentro de una máscara suave desde el umbral se resta parte de la base y se refuerza el detalle, a tres fuerzas | `meseta_radio_px`, `anillos_pct`, `brillo_bulbo`, `estructura_bulbo` antes y después |
| 5 Contraste | `contrasteCandidatos` → `aplicarCandidato` | `clahe` 1,5 y 2,5; `wavelet` + `wrecons` (escalas medias); `unsharp`; curva en S monótona por zonas (cielo fijo, cuartiles del objeto separados) | `contraste_ganado_pct`, `ruido_rel`, recortes |
| 5 Orton (opcional) | `ortonCandidatos` → `aplicarCandidato` | numpy (`orton.py`): copia desenfocada sin estrellas (σ ≈ lado corto / 160 y ×2,5) en pantalla, luz suave, superponer o multiplicar, pesada por una puerta de luminancia (cielo intacto), con el detalle fino repuesto; variante con la luminancia original repuesta. Sobre la starless, después del contraste y antes de la saturación | `brillo_objeto_pct`, `detalle_fino_rel`, `escala_grande_rel`, `sat_ganada_pct`, `cielo_sube_pct`, `dominante_cielo_pct`, recortes |
| 5 Saturación | `saturacionCandidatos` → `aplicarCandidato` | `satu` 0,25 / 0,5 / 0,75 con factor de fondo 1; saturación propia (cielo protegido) y, en nebulosas, la propia con máscara de luminancia (la recomendada si cumple); `ccm` con matriz de saturación que conserva la luminancia, ×1,25 y ×1,5; saturación sólo de los dos tonos dominantes del objeto (+0,5 y +1, cielo protegido) | `sat_objeto`, `sat_cielo`, `dominante_cielo_pct`, recortes |
| 6 Ruido | `reducirRuidoCandidatos` | como en el Paso 14 lineal, pero mucho más suave: `denoise` 0,3 / 0,5 y NoiseX 0,3, 0,5 y 0,3 ×2; en las dos fases también `epf -guided`, ondículas propias con más fuerza en las sombras y Cosmic Clarity 0,5 y 0,8 (si está) | mismo criterio, y ninguna puede dejar menos del 50 % del ruido del cielo (fondo muerto) |
| 9 Recombinación | `recombinarEstrellas` | screen 1 − (1 − a)(1 − k·b) o suma, con la capa de estrellas del Paso 15; capa lineal: `estirar_estrellas` arcsinh, racional (color de cada estrella conservado; `dureza`) o `comparar` (candidatos); `sinteticas: true` = `synthstar` sobre la capa | `aporte_estrellas_pct`, fondo antes y después, recortes |
| 10 Exportación | `exportarFinal` | `savetif` (16 bits) y `savejpg` 95 | rutas y tamaños; no sobrescribe (_2, _3…). Cielo entre 0,01 y 0,10; con un cometa (`tipo='cometa'` o `.json` de trayectoria) hasta 0,13, objetivo ~0,10, con control de canales a 0 y coma quemada |

Notas de la fase no lineal:

- **Estirado.** El punto negro por canal (`negro_por_canal`, por defecto) evita que una dominante pequeña del lineal se haga grande al restar mucho fondo (nebulosa de emisión grande: de 1,5 % a 8,7 % con un punto negro común; 0,0 % por canal).
- **Núcleo salmón.** Los estirados en luminancia (`ght -even`, `asinh`) conservan las proporciones de color hasta el blanco: un núcleo apenas cálido en lineal (R/G 1,10) sale salmón y con el rojo recortado. Con `luces_neutras` (por defecto), por encima de 0,55 el color se acerca a la luminancia como haría un estirado por canal. En una galaxia grande, la saturación del núcleo bajó de 0,14 a 0,10 (R/G 1,11 → 1,07) sin tocar el cielo ni el disco.
- **Por escalas.** Comprime el rango grande y conserva la estructura; en una galaxia grande deja el núcleo más contenido pero separa menos el disco débil que GHS. Es un candidato más: decide la comparación.
- **Núcleo de galaxias.** `nucleoCandidatos` va después de estirar y antes de contraste y saturación. ★ = más estructura en el bulbo sin anillos nuevos y apagándolo lo menos posible (se penaliza la caída de brillo; con fuerzas altas el bulbo quedaba gris y plano).
- **Recombinación.** La capa de estrellas sale lineal del Paso 15: con la starless ya estirada, `recombinarEstrellas` avisa y, con `estirar_estrellas: true`, la estira con arcsinh hasta que el p90 de los píxeles de estrella sea ≈ 0,10; con `"racional"`, con una curva racional acotada en la luminancia que conserva el color de cada estrella (núcleos sin blanquear; `dureza` 1,2–1,6 = más compactas); con `"comparar"`, las tres como candidatos (★ = más color sin más área que arcsinh). Es lo más parecido que hay hoy al Paso 8 nuevo (abajo).
- **Herramientas propias (sin código de scripts de Siril).** `restarContinuo` (Paso 16 lineal): banda estrecha menos k·(canal de la RGB), con k medido por fotometría de las mismas estrellas en las dos capas, lineales y CON estrellas; guarda `<nb>_CS.fit`, se niega con menos de 100 estrellas y con una capa ya restada; en galaxias es la resta que toca (las HII lejanas son puntuales y el separador se las lleva) y `sin_estrellas` compara con la resta sin estrellas y guarda la mezcla (restos de estrellas fuera sin perder nudos). `combinarEstiradoCandidatos` (sólo pantalla en Siril): la emisión sin continuo estirada en screen sobre el RGB estirado y sin estrellas cargado, con los negros recortados hasta +1 % de cielo y el croma ×1 / ×1,5 / ×2. `hdrCandidatos`: compresión de rango multiescala (à trous) en las zonas brillantes de cualquier objeto, tras estirar y antes de saturar (en galaxias, compárala con `nucleoCandidatos`); no cumple si quema más de lo que había. `reducirEstrellasCandidatos`: SyQon Parallax nano sólo reducción (por `syqon-cli`) frente a una contracción de perfiles propia (cada estrella a pico·(s/pico)^g sobre el fondo de una apertura morfológica; no borra las débiles; la erosión morfológica sólo si se pide y no se recomienda si la FWHM no baja); ★ = más FWHM reducida sin cambiar el objeto (> 1 %) ni perder estrellas (> 40 %). Los scripts de SyQon para Siril (Prism, Starless, Parallax) no se llaman: necesitan PyTorch y sustituyen la imagen abierta; los modelos gratuitos de SyQon ya se usan por `syqon-cli`.
- **Sin herramienta en Siril:** estrellas con tres candidatos para elegir (NL8; mientras, `recombinarEstrellas` con `estirar_estrellas: "comparar"`), versiones de color cálida/fría para elegir (NL5), nitidez para elegir (NL7), máscaras (NL4) y recorte del gamut al pasar a sRGB (NL10): seguir la ficha con `comandoSiril`. La saturación de un solo tono es `colorSelectivoCandidatos`.
- **Contraste.** CLAHE da mucho contraste pero sube el ruido del cielo (nebulosa de emisión grande: ×1,3–1,55); el límite por defecto es ×1,25.


