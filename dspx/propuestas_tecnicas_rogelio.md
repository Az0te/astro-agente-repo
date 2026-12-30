# DSPX: propuestas técnicas (para el Claude de Rogelio)

Versión técnica de `mejoras_para_rogelio.md`: misma numeración (1–38 y R1–R7), agrupadas por área. Cada una lleva el
problema y cómo reproducirlo, la métrica con su fórmula, lo medido, la propuesta (con firma JSON cuando es una
herramienta MCP), un criterio de aceptación numérico y, cuando aplica, código de referencia numpy (anexo final).

## Contexto

- **Programa:** DSPX 1.0 Beta 58 en Windows 11, usado desde Claude por el MCP `dspx-beta` y con scripts headless
  (`DSPX.exe --run-script x.py --python …\Python312\python.exe --file img --work carpeta --timeout N`).
- **GPU:** AMD Radeon 7900 XTX (24 GB).
- **Datos:** M31 HDR, 60 s + 120 s, con SQA106 + ASI2600MC + Antlia Triband RGB Ultra II, en Bortle 8–9 (Valencia
  ciudad). Master de 6 173 × 4 079 px en color (~300 MB en float32).
  - Comparaciones de gradiente: también IC 1396 en banda estrecha.
  - Imagen de referencia: `M31_HDR_v2` (procesada en PixInsight), girada 180° respecto a las de DSPX.
- **Cómo se ha medido:** con numpy sobre los archivos (XISF/TIFF) y dentro de DSPX con `dspx.image().pixels()`. Las
  fórmulas están en cada punto.
  - Coordenadas (x, y) en px de la imagen sin girar: M31 (3022, 2047), M32 (3502, 2869), M110 (3452, 673).
  - Notación: `L = (R+G+B)/3`; `MAD(x) = 1,4826·median(|x − median(x)|)`.
  - `box(x, r)`: media en caja de (2r+1)²; `blur3(x, r)`: tres pasadas de `box`, casi gaussiana.
- **Licencia del código incluido:** MIT. Fichero `LICENSE` del repositorio astro-agente-repo:
  «Copyright (c) 2026 Alain Escaffre, Copyright (c) 2026 Rafael Vidal». Se puede reutilizar en DSPX conservando el aviso
  de copyright y de licencia.

---

## A. MCP y aprobaciones

### 1. Casilla «Permitir siempre» en las tarjetas

- **Problema:** cada `open_image`, `run_process`, `save_image`, `undo`, `rename_image` o `set_mask` abre una tarjeta.
  «Aplicar sin preguntar» y las carpetas de confianza sólo se activan en Preferencias.
- **Reproducir:** abrir un master y guardar 3 candidatos da 1 + 3×(proceso + guardar + deshacer) = 10 tarjetas.
- **Medido:** la pasada de M31 hasta el lineal duró ~90 min; los procesos tardaron segundos y el resto fue aprobar.
- **Propuesta:** en la tarjeta, `☐ Permitir siempre <tipo> a esta conexión (hasta desconectar)`, con los tipos
  `open`, `process`, `save`, `undo`, `mask`. El permiso es de sesión y caduca al desconectar el cliente.
- **Aceptación:** la misma pasada con ≤ 5 tarjetas.

### 4. `run_candidates`: varios ajustes de un proceso en una sola propuesta

- **Problema:** comparar 4–6 ajustes cuesta una tarjeta por ajuste, y `propose_plan` limita a 3 ejecuciones por paso.
- **Propuesta:**

```json
{"name": "run_candidates",
 "input": {"image": "id|name", "process": "NoiseXTerminator",
           "candidates": [{"label": "0.3", "settings": {"denoise": 0.3}},
                          {"label": "0.5x2", "settings": {"denoise": 0.5}, "repeat": 2}],
           "zones": [{"name": "core", "x": 3022, "y": 2047, "r": 150}, {"name": "sky", "auto": true}],
           "output": "virtual|new_images"},
 "output": {"job_id": "…", "candidates": [{"label": "0.3", "image_id": 21, "report": {"…": "check_image"}}],
            "sheet": "png 100 % por zona"}}
```

  Una tarjeta para lanzar los candidatos y otra para aplicar el elegido (`apply_candidate(job_id, label)`).
- **Aceptación:** 6 candidatos con 2 aprobaciones; cada candidato con `report` y una plancha.

### 5. Previa: tarjeta para dar permiso, y sin coste de licencia

- **Problema:** `get_preview` devuelve `consent_declined` cuando «Pictures of images» está en *Never*.
- **Propuesta:** en ese caso, una tarjeta que ofrezca activarlo. Además, que las miniaturas de ≤ 1024 px para el
  asistente no cuenten como exportación.

### 7. `duplicate_image` (y `Image.copy` en los scripts)

```json
{"name": "duplicate_image", "input": {"image": "id|name", "name": "copia", "virtual": true},
 "output": {"image_id": 22}}
```

- **Detalles:** sin tarjeta, o con la misma tarjeta que `new_image`. `virtual: true` significa copia en memoria que no
  sale en la lista hasta que se guarda.
- **Aceptación:** la copia conserva cabecera, WCS e historia.

### 13. Rutas que siguen a la imagen nueva de un paso

- **Problema:** si un paso de `propose_plan` crea una imagen (`replaceTarget:false`, *New image*), los pasos siguientes
  sobre ella quedan fuera de la ruta. En M31 hicieron falta 3 rutas para llegar al lineal.
- **Propuesta:** en el paso, `"target": "$prev.new_image"`; o bien que la ruta herede el permiso para las imágenes que
  ella misma crea.

### 15. `close_image`

```json
{"name": "close_image", "input": {"image": "id|name", "discard": true}, "output": {"closed": true}}
```

- **Detalles:** pide tarjeta sólo si la imagen tiene cambios sin guardar.
- **Medido:** en M31 quedaron 8 imágenes abiertas, unos 2,4 GB.

### 17. «Aprobar todos»

- **Reproducir:** un plan de 7 pasos de NoiseXTerminator llega con 6 casillas y 6 desplegables de modo. Además, el
  guardar y el deshacer de cada candidato piden su propia tarjeta aunque el plan esté aprobado.
- **Propuesta:**
  - Una casilla maestra y un modo de grupo (Auto/Ask/Review) que se aplique a todos sus pasos.
  - El botón «Aprobar todas las pendientes de este asistente», enseñando la lista antes.
  - Que un plan en Auto incluya sus guardados en la carpeta de trabajo y sus deshacer.

  ```json
  {"name": "approve_all", "input": {"scope": "plan|connection", "plan_id": "…", "mode": "auto"}}
  ```

  Esta herramienta sólo prepara la tarjeta: la aprobación la da siempre el usuario en DSPX.
- **Aceptación:** el plan de 7 pasos con 1 clic.

### 28. Comparar quitaestrellas en una sola propuesta

Detalle en la sección D (estrellas).

---

## B. Scripts y API `dspx`

### 12. `dspx.new(like=img)` / `Image.copy_metadata(img)`

- **Problema:** `dspx.new(w, h, c)` crea la imagen sin palabras clave FITS ni WCS. El candidato de gradiente guardado
  así no pudo ir a la SPCC.
- **Aceptación:** `dspx.new(like=img).save()` lleva las mismas palabras clave y la misma WCS que `img`, y la SPCC
  funciona sobre ella.

### 14. Memoria para deshacer dentro de un script

- **Problema:** con un tope de 2 GiB, un barrido de 7 candidatos sobre 300 MB por copia avisa «the oldest were
  dropped».
- **Propuesta:** que el tope sea un ajuste en Preferences > Scripts, o un `dspx.checkpoint(keep=1)` que guarde sólo el
  estado de partida.

### 18 y 31. RC Astro y StarNet2 desde `dspx.run`

- **Reproducir:**
  - `dspx.run("NoiseXTerminator", …)` y `dspx.run("StarXTerminator", …)` devuelven `DSPX has no process …`, aunque el
    MCP sí los tiene.
  - `dspx.run("StarNetStarRemoval")` falla si StarNet2 no está configurado.
  - El CLI de StarNet2 2.6.2 sólo acepta TIFF de 8 o 16 bit; con 32 bit da «Unsupported image bit depth».
- **Rodeo actual:** lanzar `rc-astro.exe` y `starnet2.exe` fuera, desde Python. StarNet2 se usa con un estirado MTF
  reversible a 16 bit (código H); tarda 45 s en 6 173 × 4 079 con stride 128.
- **Propuesta:**
  - Exponer en `dspx.run` los procesos de RC Astro; DSPX ya verifica el SHA-256 de `rc-astro.exe`.
  - Autodetectar el StarNet2 de Siril (`…\Siril\starnet2_*\starnet2.exe`) y hacer DSPX mismo el estirado reversible.
- **Nota para NoiseX:** `--denoise` junto con `--denoise-color` da error («both control the color high-frequency
  band»). Para separar luminancia y color hay que usar las bandas: `--dihf --dilf` para la intensidad y
  `--dchf --dclf` para el color.

### 22. Ajustes de curva en `dspx.run`

- **Reproducir:** `dspx.run("Saturation", HS=[{"x":0,"y":0.3},{"x":1,"y":0.3}])` da `TypeError: a setting cannot be a
  dict`. Con `[[0,0.3],[1,0.3]]` sí funciona.
- **Propuesta:** aceptar la forma que devuelve `describe_process`, o que el error diga cuál es la forma válida.

### 26. Abrir una segunda imagen en un script (modo seguro)

- **Problema:** para recombinar starless y estrellas hay que pasar la capa como `.npy` de 300 MB a la carpeta del
  script.
- **Propuesta:** `dspx.open(path)`, de sólo lectura, para rutas dentro de la carpeta `--work` o de las carpetas de
  confianza.

### 29. `--run-script` corre en otra instancia

- **Problema:** el usuario, con DSPX abierto, no ve nada. Nos pasó: «¿se colgó?», «no me sale nada».
- **Propuesta:** `--attach`, que encola el script en la instancia abierta con barra de progreso en el panel; o, al
  terminar, abrir los resultados en la ventana del usuario con una sola tarjeta.

---

## C. Gradiente

Medidas comunes (M31, tras cada extractor):

- **Irregularidad del cielo** = `std(medianas de celdas de 64 px de cielo) / MAD-ruido`, contando sólo las celdas de la
  máscara de cielo (código B, `mascara_cielo`).
- **Objeto quitado (%)** = `100·(1 − median(L_obj después)/median(L_obj antes))`, con `L_obj` la elipse del objeto.
- **Manchas de color** = máx. por zonas 4×4 de `|median(R−G)| + |median(B−G)|` en cielo, dividido entre la mediana de
  L del cielo.

### 9. «Polinomio fuera del halo + crominancia» (código A)

- **Método:**
  1. Elipse del objeto por momentos del mayor trozo con señal, ×1,1; también las galaxias compañeras.
  2. Polinomio de grado 2 por canal, ajustado sólo fuera de las elipses y restado en todo el campo.
  3. R−G y B−G medianas en cajas de cielo, ajustadas con un TPS robusto (λ 0,005, rechazo 2,5σ) y restadas de R y B.
- **Medido:**

| Método (M31) | Manchas de color |
|---|---|
| Polinomio grado 1 (DSPX) | 0,047 |
| Fuera del halo + croma | 0,015 |

- **Aceptación:** manchas ≤ 0,02 y objeto quitado ≤ 1 % en M31.

### 10. Cadena polinomio + segunda pasada suave, y bordes por máscara

**Es uno de los gradientes que más usa Rafael en Bortle alto, 8 o 9 (Valencia ciudad).**

Texto de Rafael:

> «Importante: es uno de los extractores que más uso con cielos muy contaminados, Bortle 8–9 (en mi caso, Valencia
> ciudad). Con ese gradiente tan fuerte, un solo método nunca basta: el polinomio quita lo grueso sin comerse la galaxia
> y la segunda pasada limpia lo que queda en bordes y esquinas.»

- **Propuesta:** una receta de Background Extraction con dos etapas:
  1. Polinomio de grado 1–2 con la exclusión del punto 9.
  2. A elegir: GraXpert IA con fuerza ≤ 0,5, o «bordes + cielo con máscara» (punto 19).

  Después, comprobar los bordes a 3 escalas (64/128/256 px).

### 11. Diagnóstico de manchas de color

- **Regla:** una mancha en un solo canal (por ejemplo, B baja y R y G no) es artefacto. La señal real suma luz en todos
  los canales.
- **Métrica por zona:** `R, G, B` del cielo de la zona en % del cielo global de cada canal. Es artefacto si
  `max − min > 10 %` y un solo canal se desvía.
- **Código de referencia:** `halo.diagnosticar` (no incluido; se puede enviar si hace falta).

### 19. «Gradiente de bordes» y «cielo con máscara» (código B)

- **Bordes:** modelo `blur3` a 1/16 del lado, ajustado sólo con cielo. Peso 1 hasta el 4 % del lado menor y 0 desde el
  20 %, con rampa coseno.
- **Cielo con máscara:**
  1. Cajas de 1/40 del lado.
  2. En cada una, la mediana sin estrellas.
  3. Superficie de grado 3 con rechazo asimétrico (+2σ, −4σ); se quitan también las vecinas de las cajas rechazadas.
  4. `blur(a·m)/blur(m)` a 1/15 del lado, restado en todo el campo.
- **Medido (M31, tras «fuera del halo + croma»):**

| Segunda pasada | Objeto quitado | Irregularidad |
|---|---|---|
| ninguna | −0,3 % | 0,111 |
| + bordes | 0,3 % | 0,050 |
| + cielo con máscara | 0,7 % | 0,051 |
| + bordes + cielo con máscara | 0,9 % | 0,042 |

  Tras GraXpert IA 0,5, «+ bordes + cielo con máscara» baja la irregularidad de 0,092 a 0,040.
- **Cuándo no usarlo:** si `cajas_cielo / cajas_totales < 0,3`, la nebulosa llena el campo. En IC 1396 aplanó el
  18–63 % de la nebulosa.
- **Aceptación:** irregularidad ≤ 0,05 y objeto quitado ≤ 1 %.

### 20. Plano en las celdas más oscuras (código C)

- **Método:** plano de grado 1 por canal, sin término constante, ajustado en el 25 % de celdas de 64 px más oscuras con
  rechazo a 3σ.
- **Medido:** distancia a SRGC en IC 1396.

| Canal | Plano en lo más oscuro | Plano en cajas de cielo |
|---|---|---|
| Hα | 2,6 | 10,4 |
| OIII | 0,88 | 1,07 |
| SII | 1,18 | 2,08 |
| Hβ | 1,02 | 1,73 |

### 21. Referencia de survey (como SRGC)

- **Método:** con la WCS, pedir NSNS o DSS/Pan-STARRS (DSPX ya tiene hips2fits en `SurveyOverlay`), reproyectar,
  calcular el cociente o diferencia de gran escala (blur a 1/10) y restarlo.
- **Medido:**
  - M31: 0 % de galaxia quitada, desnivel 0,008.
  - Con 500 muestras y exclusión del 15 % va bien; con la exclusión por defecto del 50 % estropeaba el color.

---

## D. Estrellas

Métricas de separación (código F, de `separar_fuera.py`):

- **`nucleo_en_starless_pct`** = `100·median(S[caja 40×40 en el núcleo]) / median(P[misma caja])`, sobre L.
- **`perfil_starless_pct_r`:** lo mismo en anillos de 4 px, a r = 1, 3, 6, 10, 20, 40, 80, 120 y 160 anillos.
- **`salto_max_sigma`** = máx. de `|Δ median(S) entre anillos consecutivos|` (anillos de 4 px) dividido entre el MAD del
  cielo de S.
- **Halo residual (σ)** = `median(S en el anillo de 6–20 px) − median(S en el anillo de 30–45 px)`, dividido entre el
  MAD del cielo. Se mide en las 40 estrellas más brillantes; en las medias, con anillos de 3–8 px y 14–20 px.

### 16 y 27. Deep Star Removal se come los núcleos y las galaxias compactas

- **Reproducir:** DSR sobre M31 en lineal tras BlurX correctOnly, SPCC y AISharpen 0,7, con `healLargeAreas:false`.

| Lineal, M31 | Núcleo M31 | M32 | M110 | Salto máx. (σ) | Halo brillantes |
|---|---|---|---|---|---|
| Deep Star Removal | 9 % | 1 % | 71 % | 1 359 | −0,08 |
| DSR + máscara de núcleos | 100 % | 59 % | 89 % | 1 079 | −0,08 |
| StarXTerminator | 99 % | 92 % | 99 % | 140 (M32) | 0,01 |
| StarNet2 | 100 % | 102 % | 100 % | — | −0,05 |

  - Con `healLargeAreas` activado (por defecto), el núcleo se cambia por un disco plano: la mediana de R baja de
    0,0061 a 0,0011.
  - Al recombinar, M32 y M110 parecen estrellas. La máscara de rescate deja un anillo de grano de color en M110 y un
    disco con borde en M32. Rafael lo vio a simple vista.
- **Propuesta:**
  - Antes de quitar, detectar los objetos extensos:
    1. Por perfil: FWHM > 4× la PSF mediana, o un perfil que no ajusta a una Moffat.
    2. Por catálogo: HyperLEDA/PGC/NGC con la WCS de la imagen, con su elipse (D25, PA).
  - Lo detectado no se toca, o al menos se avisa en el `report`.
- **Aceptación:** núcleo en la starless ≥ 95 % en M31, M32 y M110, y salto radial < 0,5σ en el borde de la protección.

### 28. «Comparar separación»

- **Propuesta:** un proceso o herramienta que corra los quitaestrellas disponibles sobre la misma imagen.

  ```json
  {"name": "run_candidates", "input": {"image": 3, "process": "*StarRemoval",
   "candidates": [{"label":"DSR","process":"DeepStarRemoval"},{"label":"SXT","process":"StarXTerminator"},
                  {"label":"SN2","process":"StarNetStarRemoval","settings":{"linear":true}}],
   "zones": [{"name":"M31","object":"M31"},{"name":"M32","object":"M32"},{"name":"M110","object":"M110"},
             {"name":"stars_bright","auto":"brightest:3"}]}}
  ```

  Devuelve una plancha por zona (fila de starless y fila de estrellas, mismo estirado arcsinh) y las métricas de
  arriba.
- **Resultado en M31:** gana StarNet2 sin máscara.

### 32. Estirado de la capa de estrellas conservando el color (código G)

- **Problema:** el arcsinh por canal deja las estrellas medias con poco color. El arcsinh en luminancia, con el mismo
  factor en los tres canales, conserva el color, pero en las estrellas recortadas deja un anillo de color puro alrededor
  del centro blanco.
- **Métricas** (`estrellas_final_medir.py`), sobre las 150 estrellas más brillantes y 300 medias:
  - Radio a media altura: `sqrt(#px con (L − fondo) > A/2 / π)`, con `A` el pico menos el fondo.
  - Radio visible: el mismo cálculo con umbral `(L − fondo) > 0,05`.
  - Saturación: `(max − min)/max` de las medianas por canal en el anillo de 1,5–4 px.
- **Medido** (radio a media altura / radio visible / saturación):

| | v2 (referencia) | v1e, arcsinh por canal | v1f, color + transición |
|---|---|---|---|
| Medias | 3,24 / 6,45 / 0,77 | 4,22 / 8,96 / 0,36 | 3,95 / 6,98 / 0,44 |
| Brillantes | 6,3 / 14,1 / 0,09 | 4,77 / 20,6 / 0,08 | 4,30 / 17,1 / 0,24 |

- **Propuesta:** modo «Conservar color» en el estirado de estrellas, con transición `smoothstep((Lt − 0,35)/0,5)` hacia
  el estirado por canal.
- **Aceptación:** ningún píxel de estrella con un canal = 1 y los otros < 0,6 en un anillo alrededor de un centro
  recortado.

---

## E. Estirado y color

### 23. Stretch Fusion quema el núcleo con `highlightTarget` 0,85

- **Métrica de meseta:**
  - **`meseta_nucleo_px`:** número de píxeles conexos al pico, en r < 120 px del núcleo, con `max(R,G,B) ≥ 0,98`
    (código E).
  - Medirla con L no basta (ver punto 30).
- **Medido (M31):**

| `highlightTarget` | Meseta | Brazos |
|---|---|---|
| 0,85 | 18 px | 0,221 |
| 0,70 | 2 px | — |
| 0,60 | 0 px (pico 0,88) | 0,199 |

- **Propuesta:** bajar las luces hasta que la meseta sea 0, o avisar en el `report`.
- **Aceptación:** meseta ≤ 2 px por defecto.

### 24. Saturation con protección del cielo y tope en el núcleo

- **Fórmula** (`medidas.saturar`): `c' = L + g·(c − L)`.
  - `g = 1 + k·w`.
  - `w = mascara_luminancia · clip((L − cielo)/0,1, 0, 1)`.
  - Tope por píxel: ningún canal sale de [0, 1].
- **Medido:**
  - Saturation de DSPX +30 % / +60 % lleva la saturación del cielo de 0,28 a 0,34 / 0,40.
  - Con la fórmula, la misma ganancia en los brazos deja el cielo en +0,003.
  - En la v1f, k 1,5 deja el cielo en +0,0004 y los brazos en 0,130 (v2: 0,112).
- **Propuesta:** casilla «Proteger el cielo» y tope de saturación en el núcleo: `sat_nucleo ≤ 1,25 × base`, o un
  objetivo.

---

## F. Ruido

Métricas comunes (`ruido_rc.py`, `ruido_croma.py`):

- **`ruido_vs_antes`** = `ruido(después)/ruido(antes)`, con `ruido = median(|L[:,1::2] − L[:,0:-1:2]|)/(0,6745·√2)` en el
  10 % de celdas de 64 px más oscuras.
- **`detalle_perdido_pct`** = `100·(1 − E1/E0)`, con `E` la energía de la banda de 2–8 px
  (`box(L,1) − box(L,4)`, RMS) en la zona brillante del objeto.
- **`residual_estructura`** = `std(medias de bloques de 16 px de L0−L1) / (std(L0−L1)/16)`. Vale ~1–2 si sólo se ha
  quitado ruido; más alto, si se ha quitado forma.
- **Croma:** `(MAD(hp(R−G)) + MAD(hp(B−G)))/2`, con `hp(x) = x − blur3(x, 8)`, en el cielo y en una caja del bulbo.
- **Regla de Rafael (lineal):** quitar todo el ruido posible con `detalle_perdido_pct < 10`, `residual_estructura ≤ 2` y
  sin «fondo muerto» (`ruido_vs_antes ≥ 0,25`). Prefiere 2 pasadas.

### R1. Candidatos de ruido en una propuesta

- **Problema:** ningún proceso de ruido tiene salida *New image*. En M31, 3 candidatos costaron 6 tarjetas.
- **Propuesta:** `run_candidates` (punto 4), con preajustes distintos para lineal y estirada.

### R2. Ruido quitado frente a detalle perdido en el `report`

- **Medido:** residual_structure de DSPX: NXT 0,5 → 0,47σ, NXT 0,7 → 0,67σ, Noise Reduction 0,6 → 0,19σ.
- **Propuesta:** añadir al `report`:
  - `noise_removed_pct` (cielo);
  - `detail_lost_pct` (banda de 2–8 px en el objeto);
  - `test_significance` sobre la imagen diferencia.

### R3 (retirada) y R4. Máscara de significancia en NoiseXTerminator y GraXpert Denoise

- **R3:** retirada, porque la separación de luminancia y color ya existe en NoiseX, Noise Reduction y TGV.
- **R4, propuesta:** la casilla «Local Support (Significance)» que ya tiene TGV, también en NoiseXTerminator y GraXpert
  Denoise: fuerza completa en el cielo y rampa a 0 desde cielo + 20σ.

### R5. Preajustes por etapa

Según `judged_as`:

- **Lineal:** 0,5×2 o 0,7.
- **Estirada:** 0,3, 0,5 o 0,3×2.

### R6. Igualar el ruido de los canales

- **Medido:** Noise Reduction 0,6 con crominancia 0,5 dejó R y G al 40 % y B al 56 %. La relación brazo/ruido salió 9
  en B y 15,7 en R.
- **Aceptación:** `ruido_rel` de los tres canales a ±10 % entre sí.

### R7. Fuerza por objetivo

- **Propuesta:** `target: {"noise_left": 0.25}` o `{"detail_lost_max": 10}`. DSPX busca la fuerza por bisección con 2–3
  pruebas en un recorte de 1024 px.
- **Medido:**

| Prueba | Ruido que queda | Detalle perdido |
|---|---|---|
| NXT 0,5 | 50 % | — |
| NXT 0,7 | 31 % | — |
| NXT 0,5×2, lineal | 23,5 % | 10,3 % |

### Croma (nuevo, v1f)

- **Resultado:** NXT 0,5×2 en lineal con la intensidad a 0,5 y el color a 0,8, por bandas.

| Color | Croma del cielo | Croma del bulbo | Luminancia |
|---|---|---|---|
| 0,5 (igual que la intensidad) | 25 % | 29 % | 25 % |
| 0,8 | 4,2 % | 12,5 % | 25 % (sin cambio) |
| 0,95 | 0,7 % | 8,4 % | 25 % (sin cambio) |

  Así desaparece el «arcoíris» del núcleo de M31.
- **Propuesta:** que el preajuste lineal de NoiseX suba el color por encima de la intensidad por defecto.

### 25. Multiscale Sharpen tras el denoise

- **Medido:**
  - Capas 2–4 a 1,6 / 1,35 / 1,1 con umbral 3σ: +0,3 % de detalle fino.
  - Local Contrast textura 20: +28 % de detalle, pero también +29 % de ruido del cielo.
- **Propuesta:** opción de medir el ruido de referencia en el cielo (o antes del denoise), o avisar si el cambio es
  menor del 1 %.

---

## G. `check_image` y métricas

### 3. Qué objetos hay en el campo

- **Propuesta:** `object_info`, a partir de la WCS.

  ```json
  {"name": "object_info", "input": {"image": 3, "sources": ["simbad","ned","wikipedia","sh2","lbn","ldn","vdb"]},
   "output": {"objects": [{"id":"M32","type":"E2","x":3502,"y":2869,"d25_px":[180,140],"pa":170,"expect":"núcleo compacto"}]}}
  ```

  `check_image` lo cruzaría con `test_significance` para avisar de que se ha quitado algo que el catálogo dice que
  está ahí (por ejemplo, M32 en la capa de estrellas).

### 8. Checks propios registrables

- **Propuesta:**

  ```python
  dspx.register_check(name, fn)   # fn(img) -> {"value", "limit", "verdict"}
  ```

  Que aparezcan en el `report` de cada `run_process`.

### 30. Meseta y recortes por canal (código E)

- **Reproducir:** GHS en modo luminancia sobre M31 (v1e). El canal R del bulbo queda a 1 en 71 px conexos y L queda por
  debajo de 0,95, así que `check_image` no avisa.
- **Medido:** con la meseta medida en L, el modo luminancia daba 0 px; medida en el canal máximo, 67,7 px. El modo
  enlazado da 0 px en ambos casos.
- **Aceptación:** aviso cuando hay > 5 px conexos con `max(R,G,B) ≥ 0,98` dentro de un objeto.

---

## H. Filtros

### 6. Curvas que faltan

- Antlia **Triband RGB Ultra II**: la cabecera `FILTER` ya lo nombra y `get_depth_report` avisa de que la curva no
  cuadra.
- **Astrodon** LRGB serie E (36 mm).
- **Astrodon** Hα, OIII y SII de 3 nm.

Hacen falta en SPCC, EmissionLineUnmixing y DepthReport.

---

## I. Chat e IA local

### 2. Chat integrado con proveedor local

- **Propuesta:** un panel de chat con proveedor elegible:
  - un servidor OpenAI-compatible (Ollama, llama-server o LM Studio, con URL, modelo y contexto);
  - o una clave de API.
- **Por dentro:** las mismas herramientas y tarjetas que el MCP, con la guía de DSPX como instrucciones de sistema.
#### Métricas con IA local (nuestro proyecto)

Medido en la misma 7900 XTX (24 GB), en Windows. Fuentes: `RDNA-FAST\medicion\pyroclast_qwen4_20261228.md`,
`heretic_qwen4_pyroclast_20261228.md` y `bonsai_20261230.md`, y `pruebas/tokens-por-interfaz.md` del repositorio.

**Modelos**

- Qwen4 35B-A3B (MoE) en IQ4_XS con Pyroclast (`--reserve 13 --table disk`):
  - 12,4 GiB de VRAM propios (14,4 con el escritorio) y 20–22 GB de RAM;
  - escritura a 159–185 tok/s y lectura a 5 330–6 100 tok/s, con 8k–40k de contexto;
  - un prompt de 120k se lee en ~20 s.
- Qwen3.8 27B en IQ4_XS con llama-server.
- Tarjeta de 8 GB (simulación en la 7900 XTX, no tarjeta real de 8 GB; 30-dic, hilo de Ternary Bonsai, sin informe guardado):
  - configuración: Pyroclast `--card 8 --reserve 4.4 --kv int8 --table disk`, con SASpro (4,3 GB) y Windows (1,4 GB) en
    la misma VRAM; 477 de 10 240 expertos en GPU;
  - escritura a 58–67 tok/s, lectura a ~1 860 tok/s, contexto máximo de 40k;
  - 3 llamadas reales a herramientas, todas correctas, de 1 a 3 s por turno;
  - necesita ~32 GB de RAM.

**Velocidad de la pasada**

| Pasada | Tiempo | Llamadas / errores |
|---|---|---|
| Fase lineal de M31 en SASpro, Qwen4 (Pyroclast) | 44 min | 56 / 0 |
| Ídem, Ternary Bonsai 2.5 27B (Q2_0) | 91 min | 54 / 2 |
| Ídem, Qwen3.8 27B | 100 min | 41 / 1 |
| IC 405 en PixInsight, Qwen3.8: llama-server ROCm (RDNA-FAST) frente a Ollama | 22 frente a 46 min | — |
| IC 405 en Siril, Qwen3.8: RDNA-FAST frente a Ollama | 23 frente a 32 min | — |

En las dos de IC 405 la calidad salió parecida.

**Calidad**

- Con candidatos y una métrica de veredicto, Qwen3.8 eligió en el gradiente de M31 lo mismo que Opus: «fuera del halo
  + croma», `manchas_color` 0,0153 en Siril y en SASpro. Los registros de sesión del 20-nov lo recogen.
- Notas de Rafael en la comparativa de M31 en SASpro (17-dic):

| Modelo | 1.ª pasada | 2.ª pasada (tras arreglar la guía) |
|---|---|---|
| Sonnet | 8,5–9 | — |
| Qwen3.8 | 7,5 | — |
| Opus | 6 | 9,5 |
| Qwen4 | 3 | 7 |

**Tokens fijos por mensaje** (instrucciones + herramientas, 19-dic):

| Interfaz | Tokens fijos |
|---|---|
| Chat de SASpro | ~41k |
| Chat de Siril | ~32k |
| MCP «por pasos» | ~0,6k |

En la pasada real, el contexto final bajó de 73k a 36k con los mismos resultados.

**Conclusión:** a un modelo local lo que más le ayuda son las métricas en el `report`: R2 (ruido quitado frente a
detalle perdido), 8 (checks propios) y 30 (meseta por canal). Con un veredicto numérico elige como un modelo grande;
sin él, se equivoca más en lo que hay que mirar.

---

---

## J. Añadidas el 30-dic por la noche (33–38)

### 33. Alinear canales: dispersión atmosférica

- **Medido:** centroide por canal en ~4 000 estrellas de la capa StarNet2. El desplazamiento R−G en y va de −0,27 px
  arriba a −0,16 px abajo; B−G de +0,12 a +0,07.
- **Método:** plano por componente (`a + b·x + c·y`) con rechazo a 3σ, y R y B desplazados con
  `scipy.ndimage.map_coordinates(order=3)`. Deja 0,002 px.
- **Aceptación:** mediana de |Δcentroide| < 0,05 px, y ningún borde de color a un lado en estrellas medias estiradas.

### 34. Tarjetas pendientes visibles al asistente

```json
{"name": "get_status", "output": {"pending_cards": [{"job_id": "job-44", "kind": "open", "visible": false, "age_s": 3900}]}}
```

- **Reproducir:** `open_image` (job-44) quedó en `waiting` más de 60 min y el usuario no veía la tarjeta. Tras
  `cancel_job` y un `open_image` igual (job-45), la nueva sí se vio.
- **Aceptación:** una tarjeta pendiente siempre está a la vista; con `ttl_s` caduca y el asistente recibe `expired`.

### 35. Bloque `stars` en el `report`

Fórmulas del punto 32, más:

- **`visible_pct`:** pico 3×3 menos mediana del anillo de 8–12 px ≥ 0,10, sobre una lista de picos de la capa de
  estrellas.
- **`halo`:** `median(anillo 8–20) − median(anillo 30–45)` en las 40 más brillantes, y `5–10` frente a `15–22` en las
  medias.
- **`channel_shift_px`:** el del punto 33.
- **Medido:**

| | v1e | v1h | v2 |
|---|---|---|---|
| Visibles | — | 86 % | 76 % |
| Halo, medias | 0,082 | 0,009 | 0,021 |
| Halo, brillantes | 0,167 | 0,119 | 0,093 |

### 36. `match_reference`

```json
{"name": "match_reference", "input": {"image": 16, "reference": 15, "align": "wcs|rotate180|none"},
 "output": {"diff": {"sky": [0.070, 0.052], "arms_saturation": [0.131, 0.112], "core_RG": [1.08, 1.13],
                     "stars_mid_radius_px": [3.61, 3.24], "stars_colour": [0.71, 0.77], "contrast_noise": [4.7, 6.4]},
            "suggest": [{"process": "Saturation", "settings": {"…": "…"}, "expected": {"arms_saturation": 0.115}}]}}
```

- **Método que seguimos:** en cada paso, el candidato que minimiza
  `Σ |m − m_ref| / m_ref` sobre las métricas del paso, respetando antes las reglas del usuario (por ejemplo, 80–90 % de
  estrellas visibles).

### 37. AISharpen: estrellas y no estelar por separado

- **Medido:** BlurX en el lineal con estrellas 0,6 y no estelar 0, antes de StarNet2, con el mismo estirado de
  estrellas.

| | Sin BlurX | BlurX estrellas 0,6 |
|---|---|---|
| Visibles (en la capa) | 77 % | 73 % |
| Estrellas medias: radio / color | 4,26 px / 0,35 | 3,59 px / 0,71 |
| Desplazamiento entre canales | 0,21 px | 0,045 px |

- **Propuesta:** en AISharpen, `sharpenStars` y `sharpenNonstellar` (con 0 permitido) y `alignChannels`.

### 38. Hyperbolic Stretch: `colourPreserving` con tope por canal

- **Fórmula:** `q = c · T(L)/L`. Si `max(q) > 1`, `q /= max(q)`. Cerca del recorte, transición por smoothstep hacia el
  estirado por canal (código G).
- **Aceptación:** meseta por canal ≤ 2 px y saturación del objeto ≥ la del modo enlazado.

---

## Resumen por impacto y esfuerzo

| Prioridad | Puntos | Impacto | Esfuerzo |
|---|---|---|---|
| 1 | 16/27 proteger galaxias en DSR; 30 meseta por canal | Alto: defectos visibles sin aviso | Medio / bajo |
| 2 | 17 aprobar todos; 1 permitir siempre; 15 close_image; 7 duplicate_image | Alto: 90 min → ~15 | Bajo |
| 3 | 18/31 RC Astro y StarNet2 en scripts; 22 curvas; 12 metadatos | Alto para automatizar | Bajo / medio |
| 4 | 4/R1/28 run_candidates | Alto | Medio |
| 5 | 19 bordes + cielo con máscara; 9 halo + croma; 10 receta | Alto en Bortle 8–9 | Medio (código A y B) |
| 6 | 23 Stretch Fusion luces; 24 saturación protegida; 32 estrellas con color | Medio | Bajo |
| 7 | R2/R7 métricas y fuerza por objetivo; R6; croma por defecto | Medio | Medio |
| 8 | 29 --attach; 26 dspx.open; 14 deshacer | Medio | Medio |
| 9 | 20 plano oscuro; 21 survey; 11 manchas | Medio, caso concreto | Bajo / medio |
| 9b | 33 alinear canales; 35 métricas de estrellas; 37 AISharpen estrellas; 38 estirado color | Medio-alto (estrellas como en la referencia) | Bajo / medio |
| 9c | 34 tarjetas pendientes; 36 match_reference | Alto (fallos invisibles; más opciones) | Bajo / medio |
| 10 | 3 object_info; 8 checks propios; 2 chat local; 6 filtros; 5 previa; 13 rutas; 25 sharpen | Variable | Variable |

---

## Anexo: código de referencia (numpy, MIT)

Copyright (c) 2026 Alain Escaffre, Rafael Vidal. Licencia MIT (ver `LICENSE`). Las imágenes son `(C, H, W)` float32 en
0–1, con la fila 0 arriba.

### Comunes

```python
import numpy as np

def mad(x):
    return 1.4826 * float(np.median(np.abs(x - np.median(x))))

def box(x, r):
    """Media en caja (2r+1)² con sumas acumuladas; los bordes se repiten."""
    if r <= 0:
        return x
    p = np.pad(x.astype(np.float64), r, mode="edge")
    c = np.pad(p.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    k = 2 * r + 1
    return ((c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)).astype(np.float32)

def blur3(x, r):
    for _ in range(3):
        x = box(x, r)
    return x

def dilate(m, it=1):
    for _ in range(it):
        o = m.copy()
        o[1:] |= m[:-1]; o[:-1] |= m[1:]; o[:, 1:] |= m[:, :-1]; o[:, :-1] |= m[:, 1:]
        m = o
    return m

def binmean(x, b=8):
    h, w = x.shape[0] // b * b, x.shape[1] // b * b
    return x[:h, :w].reshape(h // b, b, w // b, b).mean(axis=(1, 3))

def upsample(m, H, W):
    """Rejilla gruesa → tamaño completo, bilineal con centros de píxel alineados."""
    hc, wc = m.shape
    ys = np.clip((np.arange(H) + .5) * hc / H - .5, 0, hc - 1)
    xs = np.clip((np.arange(W) + .5) * wc / W - .5, 0, wc - 1)
    y0, x0 = ys.astype(int), xs.astype(int)
    y1, x1 = np.minimum(y0 + 1, hc - 1), np.minimum(x0 + 1, wc - 1)
    fy, fx = (ys - y0)[:, None], (xs - x0)[None]
    return ((m[y0][:, x0] * (1 - fx) + m[y0][:, x1] * fx) * (1 - fy)
            + (m[y1][:, x0] * (1 - fx) + m[y1][:, x1] * fx) * fy).astype(np.float32)
```

### A. Elipse por momentos, polinomio fuera del halo y crominancia con TPS

```python
def ellipse_from_mask(mask):
    """Elipse por momentos de segundo orden de una máscara booleana (el mayor trozo con señal)."""
    y, x = np.nonzero(mask)
    cx, cy = x.mean(), y.mean()
    vxx, vyy, vxy = ((x - cx) ** 2).mean(), ((y - cy) ** 2).mean(), ((x - cx) * (y - cy)).mean()
    tr, d = (vxx + vyy) / 2, np.sqrt(max(0.0, (vxx - vyy) ** 2 / 4 + vxy ** 2))
    return dict(cx=cx, cy=cy, a=2 * np.sqrt(tr + d), b=2 * np.sqrt(max(1e-6, tr - d)),
                ang=0.5 * np.arctan2(2 * vxy, vxx - vyy))

def inside(e, H, W, k=1.1):
    Y, X = np.mgrid[0:H, 0:W]
    dx, dy = X - e["cx"], Y - e["cy"]
    u = dx * np.cos(e["ang"]) + dy * np.sin(e["ang"])
    v = -dx * np.sin(e["ang"]) + dy * np.cos(e["ang"])
    return (u / (e["a"] * k)) ** 2 + (v / (e["b"] * k)) ** 2 <= 1

def poly2_terms(X, Y):
    return np.stack([np.ones_like(X), X, Y, X * X, X * Y, Y * Y], -1)

def fit_poly2(z, excl, gx=32, gy=22):
    """Polinomio de grado 2 ajustado a las medianas de una rejilla gx×gy, sólo en las celdas > 50 % fuera de excl."""
    h, w = z.shape
    P, V = [], []
    for j in range(gy):
        for i in range(gx):
            sl = (slice(j * h // gy, (j + 1) * h // gy), slice(i * w // gx, (i + 1) * w // gx))
            ok = ~excl[sl]
            if ok.mean() > 0.5:
                P.append(((i + .5) / gx - .5, (j + .5) / gy - .5)); V.append(np.median(z[sl][ok]))
    P, V = np.array(P), np.array(V)
    keep = np.ones(len(V), bool)
    for _ in range(4):                       # rechazo de cajas a 2,5σ
        c, *_ = np.linalg.lstsq(poly2_terms(*P[keep].T), V[keep], rcond=None)
        r = V - poly2_terms(*P.T) @ c
        keep = np.abs(r - np.median(r[keep])) < 2.5 * mad(r[keep])
    return c

def eval_poly2(c, H, W):
    Y, X = np.mgrid[0:H, 0:W].astype(np.float32)
    return (poly2_terms((X + .5) / W - .5, (Y + .5) / H - .5) @ c).astype(np.float32)

def tps(P, z, lam):
    """Thin-plate spline suavizado (λ); devuelve f(Q)."""
    n = len(z)
    D2 = ((P[:, None] - P[None]) ** 2).sum(-1)
    with np.errstate(divide="ignore", invalid="ignore"):
        K = np.where(D2 > 0, 0.5 * D2 * np.log(D2), 0.0)
    A = np.zeros((n + 3, n + 3)); A[:n, :n] = K + lam * np.eye(n)
    A[:n, n] = A[n, :n] = 1; A[:n, n + 1] = A[n + 1, :n] = P[:, 0]; A[:n, n + 2] = A[n + 2, :n] = P[:, 1]
    c = np.linalg.solve(A, np.concatenate([z, np.zeros(3)]))
    def f(Q):
        d2 = ((Q[:, None] - P[None]) ** 2).sum(-1)
        with np.errstate(divide="ignore", invalid="ignore"):
            k = np.where(d2 > 0, 0.5 * d2 * np.log(d2), 0.0)
        return k @ c[:n] + c[n] + Q[:, 0] * c[n + 1] + Q[:, 1] * c[n + 2]
    return f

def halo_poly_chroma(p, obj_mask, stars_mask, k=1.1, lam=0.005, boxes=21):
    """p (3,H,W). obj_mask: máscara del objeto (mayor trozo con señal). Devuelve la imagen corregida."""
    C, H, W = p.shape
    e = ellipse_from_mask(obj_mask)
    excl = inside(e, H, W, k)
    out = np.empty_like(p)
    coefs = []
    for c in range(3):
        co = fit_poly2(p[c], excl)
        coefs.append(co)
        out[c] = p[c] - eval_poly2(co, H, W) + np.float32(co[0])     # conserva el nivel
    lado = max(4, round(min(H, W) / boxes))
    pts, zR, zB = [], [], []
    for y0 in range(0, H - lado + 1, lado):
        for x0 in range(0, W - lado + 1, lado):
            sl = (slice(y0, y0 + lado), slice(x0, x0 + lado))
            ok = ~excl[sl] & ~stars_mask[sl]
            if (~excl[sl]).mean() >= 0.6 and ok.mean() >= 0.25:
                r, g, b = (np.median(out[c][sl][ok]) for c in range(3))
                pts.append((x0 + lado / 2, y0 + lado / 2)); zR.append(r - g); zB.append(b - g)
    if len(pts) < 15:
        return out
    esc = 1.5 / max(H, W)
    P = np.array(pts) * esc
    gx, gy = np.meshgrid((np.arange(W // 32) + .5) * 32, (np.arange(H // 32) + .5) * 32)
    Q = np.stack([gx.ravel(), gy.ravel()], -1) * esc
    for ch, z in ((0, np.array(zR)), (2, np.array(zB))):
        keep = np.ones(len(z), bool)
        for _ in range(3):                                        # TPS robusta, rechazo a 2,5σ
            f = tps(P[keep], z[keep], lam)
            r = z - f(P)
            keep = np.abs(r - np.median(r[keep])) < 2.5 * max(mad(r[keep]), 1e-12)
        Mz = f(Q).reshape(gy.shape); Mz -= np.median(Mz)
        out[ch] -= upsample(Mz, H, W)
    return out
```

### B. Cielo con máscara y gradiente de bordes

```python
def sky_mask(L):
    """Máscara de cielo verdadero: cajas de 1/40 del lado, superficie de grado 3 con rechazo +2σ/−4σ, sin vecinas."""
    h, w = L.shape
    hp = L - box(L, 4)
    s = mad(hp) or 1e-12
    st = dilate(hp > 6 * s, 1)
    lado = max(4, round(min(w, h) / 40))
    nx, ny = max(8, round(w / lado)), max(6, round(h / lado))
    Z = np.full((ny, nx), np.nan)
    for j in range(ny):
        for i in range(nx):
            y0, y1, x0, x1 = j * h // ny, (j + 1) * h // ny, i * w // nx, (i + 1) * w // nx
            v = L[y0:y1, x0:x1][~st[y0:y1, x0:x1]]
            if v.size >= 0.3 * (y1 - y0) * (x1 - x0):
                Z[j, i] = np.median(v)
    usable = ok = np.isfinite(Z)
    yy, xx = np.mgrid[0:ny, 0:nx]
    X, Y = (xx + .5) / nx - .5, (yy + .5) / ny - .5
    T = np.stack([np.ones_like(X), X, Y, X*X, X*Y, Y*Y, X**3, X*X*Y, X*Y*Y, Y**3], -1)
    for _ in range(12):
        c, *_ = np.linalg.lstsq(T[ok], Z[ok], rcond=None)
        e = Z - T @ c
        sd = mad(e[ok])
        new = usable & (e <= 2 * sd) & (e >= -4 * sd)
        if (new == ok).all():
            break
        ok = new
    boxes = ok & ~dilate(usable & ~ok, 1)
    ys = np.minimum(np.arange(h) * ny // h, ny - 1); xs = np.minimum(np.arange(w) * nx // w, nx - 1)
    return boxes[ys][:, xs] & ~st              # a la resolución de L (binada ×8 en la práctica)

def norm_blur(a, m, r):
    mf = m.astype(np.float32)
    A, Wt = blur3(a * mf, r), blur3(mf, r)
    return np.where(Wt > 0.02, A / np.maximum(Wt, 1e-9), np.median(a[m]))

def edge_weight(h, w, width=0.20, full=0.04):
    Yp, Xp = np.mgrid[0:h, 0:w]
    d = np.minimum(np.minimum(Xp + .5, w - Xp - .5), np.minimum(Yp + .5, h - Yp - .5))
    L = min(w, h); d1 = max(1.0, width * L); d0 = min(full * L, d1 - 1)
    return np.where(d <= d0, 1.0, np.where(d >= d1, 0.0, 0.5 * (1 + np.cos(np.pi * (d - d0) / (d1 - d0)))))

def sky_correct(q, edges=False, b=8):
    """q (C,H,W) lineal. edges=False: cielo con máscara (1/15, en todo el campo). edges=True: bordes (1/16, peso)."""
    qb = np.stack([binmean(q[c], b) for c in range(q.shape[0])])
    m = sky_mask(qb.mean(0))
    h, w = qb.shape[1:]
    r = max(3, round(min(w, h) / (16 if edges else 15)))
    Wb = edge_weight(h, w) if edges else np.ones((h, w))
    out = q.copy()
    for c in range(q.shape[0]):
        S = norm_blur(qb[c], m, r)
        sel = ((Wb < 0.01) & m) if edges else m
        ref = float(np.median(S[sel if sel.sum() >= 20 else m]))
        out[c] = q[c] - upsample(((S - ref) * Wb).astype(np.float32), *q.shape[1:])
    return out
```

### C. Plano en las celdas más oscuras

```python
def plane_darkest(p, frac=0.25, cell=64):
    C, H, W = p.shape
    out = p.copy()
    for c in range(C):
        h, w = H // cell, W // cell
        cel = np.median(p[c, :h*cell, :w*cell].reshape(h, cell, w, cell).transpose(0, 2, 1, 3).reshape(h, w, -1), 2)
        yy, xx = np.mgrid[0:h, 0:w]
        X, Y = (xx + .5) / w - .5, (yy + .5) / h - .5
        sel = cel <= np.percentile(cel, 100 * frac)
        A = np.stack([np.ones(sel.sum()), X[sel], Y[sel]], 1); z = cel[sel].astype(np.float64)
        keep = np.ones(len(z), bool)
        for _ in range(6):
            co, *_ = np.linalg.lstsq(A[keep], z[keep], rcond=None)
            r = z - A @ co
            keep = np.abs(r) < 3 * max(mad(r[keep]), 1e-12)
        Yf, Xf = np.mgrid[0:H, 0:W].astype(np.float32)
        out[c] = p[c] - (co[1] * ((Xf + .5) / W - .5) + co[2] * ((Yf + .5) / H - .5))   # sin el término constante
    return out
```

### D. Ruido, detalle, residual y croma

```python
def sky_noise(L, S=64):
    """Ruido en el 10 % de celdas más oscuras (diferencias de píxeles vecinos), y nivel del cielo."""
    h, w = L.shape[0] // S, L.shape[1] // S
    cel = np.median(L[:h*S, :w*S].reshape(h, S, w, S), axis=(1, 3))
    idx = np.argsort(cel.ravel())[:max(5, cel.size // 10)]
    dif = [np.abs(L[j//w*S:(j//w+1)*S, j%w*S:(j%w+1)*S][:, 1::2] - L[j//w*S:(j//w+1)*S, j%w*S:(j%w+1)*S][:, 0:-1:2]).ravel()
           for j in idx]
    return float(np.median(np.concatenate(dif))) / (0.6745 * np.sqrt(2)), float(np.median(cel.ravel()[idx]))

def detail_energy(L, zone):
    """RMS de la banda de 2–8 px dentro de la zona brillante del objeto."""
    d = box(L, 1) - box(L, 4)
    return float(np.sqrt(np.mean(d[zone] ** 2)))

def detail_lost_pct(L0, L1, zone):
    return max(0.0, 100 * (1 - detail_energy(L1, zone) / detail_energy(L0, zone)))

def residual_structure(L0, L1, b=16):
    """~1–2: lo quitado es ruido; > 2: se lleva forma."""
    d = L0 - L1
    h, w = d.shape[0] // b * b, d.shape[1] // b * b
    means = d[:h, :w].reshape(h // b, b, w // b, b).mean(axis=(1, 3))
    return float(means.std()) / (float(d[:h:4, :w:4].std()) / b)

def chroma_noise(p, sl):
    hp = lambda x: x - blur3(x, 8)
    return (mad(hp(p[0][sl] - p[1][sl])) + mad(hp(p[2][sl] - p[1][sl]))) / 2
```

### E. Meseta por canal

```python
def plateau_px(p, cx, cy, r=120, thr=0.98):
    """Píxeles conexos al pico con max(R,G,B) ≥ thr, dentro de r px del núcleo."""
    sub = p[:, cy - r:cy + r, cx - r:cx + r].max(0)
    m = sub >= thr
    if not m.any():
        return 0
    seed = np.unravel_index(np.argmax(sub), sub.shape)
    reg = np.zeros_like(m); reg[seed] = True
    while True:                                   # crecimiento de región por dilatación
        n = dilate(reg, 1) & m
        if n.sum() == reg.sum():
            return int(reg.sum())
        reg = n
```

### F. Máscara de núcleos tras un quitaestrellas (estrellas_nucleo.py)

```python
def core_radius(D, cx, cy, noise, rmax=700):
    """D = original − starless (lo quitado). Radio hasta donde se quitó luz extensa: mediana en anillos de 4 px; se para
    cuando baja de 5σ del ruido del cielo durante 3 anillos seguidos."""
    ya, yb, xa, xb = max(0, cy - rmax), cy + rmax, max(0, cx - rmax), cx + rmax
    yy, xx = np.mgrid[ya:yb, xa:xb]; rr = np.hypot(xx - cx, yy - cy); d = D[ya:yb, xa:xb]
    low = 0
    for r0 in range(0, rmax, 4):
        sel = (rr >= r0) & (rr < r0 + 4)
        low = low + 1 if np.median(d[sel]) < 5 * noise else 0
        if low >= 3:
            return max(8, r0 - 8)
    return rmax

def protect_cores(P, S, cores, noise):
    """P, S (C,H,W) lineales. cores [(cx, cy)]. Devuelve la starless con los núcleos devueltos sin estrellas."""
    C, H, W = P.shape
    L, Dl = P.mean(0), (P - S).mean(0)
    S2 = S.copy()
    for cx, cy in cores:
        R = core_radius(Dl, cx, cy, noise) * 1.25
        f = max(6.0, 0.35 * R)
        pad = int(R + f + 30)
        ya, yb, xa, xb = max(0, cy - pad), min(H, cy + pad), max(0, cx - pad), min(W, cx + pad)
        yy, xx = np.mgrid[ya:yb, xa:xb]
        d = np.hypot(xx - cx, yy - cy)
        t = np.clip((R + f - d) / f, 0, 1); m = t * t * (3 - 2 * t)          # smoothstep
        Pl = L[ya:yb, xa:xb]; hi = Pl - blur3(Pl, 6)                         # estrellas en el original, no en D
        st = dilate((hi > 5 * mad(hi)) & (d >= 20), 3)                       # el centro (r < 20) es señal
        for c in range(C):
            E = P[c, ya:yb, xa:xb] - S[c, ya:yb, xa:xb]
            fill = blur3(np.where(st, 0, E), 4) / np.maximum(blur3((~st).astype(np.float32), 4), 1e-3)
            S2[c, ya:yb, xa:xb] = S[c, ya:yb, xa:xb] + m * np.where(st, fill, E)
    return S2
```

Nota: en M31 esta máscara no basta con DSR (M32 queda al 59 %, salto de 672σ), porque el DSR ya ha deformado lo que
deja. Con StarNet2 no hace falta. Por eso la propuesta 27 es detectar antes, no rescatar después.

### G. Estirado de estrellas que conserva el color

```python
def asinh_per_channel(E, s):
    return np.arcsinh(s * E) / np.arcsinh(s)

def asinh_colour(E, s, lo=0.35, width=0.5):
    """E (3,H,W) capa de estrellas lineal. Mismo factor en los tres canales (conserva el color); cerca del centro
    recortado pasa al estirado por canal (centro blanco, borde con su color, sin anillo de color puro)."""
    L = np.maximum(E.mean(0), 1e-7)
    Lt = np.arcsinh(s * L) / np.arcsinh(s)
    q = E * (Lt / L)[None]
    mx = q.max(0)
    q = np.where(mx > 1, q / np.maximum(mx, 1e-6)[None], q)
    t = np.clip((Lt - lo) / width, 0, 1); w = (t * t * (3 - 2 * t))[None]
    return (1 - w) * q + w * asinh_per_channel(E, s)

def screen(S, Es):
    return 1 - (1 - S) * (1 - Es)
```

`s` se elige por bisección para que el p90 de la capa estirada (en los píxeles de estrella) sea el objetivo: 0,05–0,30.

### H. StarNet2 (CLI de 16 bit) sobre una imagen lineal

```python
def mtf(x, m):
    return ((m - 1) * x) / ((2 * m - 1) * x - m)

def starnet_linear(p, run_cli):
    """run_cli(uint16 HWC) -> uint16 HWC starless. Estirado MTF enlazado, reversible."""
    s = p[:, ::4, ::4]; med = float(np.median(s)); c0 = max(0.0, med - 2.8 * mad(s))
    x = np.clip((p - c0) / (1 - c0), 0, 1)
    m = float(mtf((med - c0) / (1 - c0), 0.25))       # el cielo queda en 0,25
    y = mtf(x, m)
    out = run_cli((np.moveaxis(y, 0, -1) * 65535 + .5).astype(np.uint16)).astype(np.float32) / 65535
    xs = mtf(np.clip(np.moveaxis(out, -1, 0), 0, 1), 1 - m)   # MTF(·, 1−m) es la inversa de MTF(·, m)
    return xs * (1 - c0) + c0
```
