# Comparativa de tokens: MCP antiguo, compacto y por pasos (19 dic 2026)

El mismo recorrido, con los mismos datos y en el mismo SASpro (el de Rafael, abierto), en los tres modos del MCP de SAS. Los he lanzado con un cliente MCP de prueba que habla JSON-RPC con `sas/mcp/dist/setiastropilot-mcp.mjs`, no desde Claude Desktop.

- **Imagen:** `D:/Astronomia/Master/master/M31/M31 Master HDR 60s 120s.xisf` (6173×4079). Se abrió como copia y se cerró sin guardar. No se aplicó nada.
- **Recorrido:**
  1. `estado`
  2. `abrirImagen`
  3. `gradienteCandidatos(usar_syqon=false)`
  4. `estirarCandidatos(forzar=true)`
  5. `cerrarVista(sin_guardar=true)`

  En el modo por pasos van además `paso('reglas')` (porque SASpro no contestaba al conectar), `paso('L9')` y `paso('NL1')`.
- **Modos:**

  | Modo | Variables |
  |---|---|
  | ANTIGUO | `SETIASTROPILOT_COMPLETO=1`, `SETIASTROPILOT_INSTRUCCIONES=0`, sin `COMPACTO` (lista larga, como antes del 19 dic) |
  | COMPACTO | `COMPLETO=1` + `COMPACTO=1` + `INSTRUCCIONES=0` (lista completa con resúmenes) |
  | NUEVO | `COMPACTO=1` (por defecto: por pasos + instrucciones) |

- **Cómo se cuenta:** no hay clave de API en el equipo, así que no he podido usar `count_tokens`. Lo estimo así:
  - texto: caracteres / 3,5;
  - imágenes: ancho × alto / 750, la regla de Anthropic.

  Las cifras son aproximadas, pero sirven para comparar entre modos.
- **Ficheros:** `D:\Astronomia\Master\master\M31\Pruebas_mcp_por_pasos_2026-12-19\comparativa\`. Hay una respuesta por llamada y modo, y además `medidas_3modos.json` y `medidas_nuevo.json`. La subcarpeta `nuevo_fallo_reconexion\` guarda la pasada en la que falló la reconexión (ver más abajo).

## Tokens

| | ANTIGUO | COMPACTO | NUEVO |
|---|---:|---:|---:|
| Herramientas que ve el cliente | 86 | 86 | 3 |
| Lista de herramientas (`tools/list`) | 133 011 car. · **38 000** | 91 834 car. · **26 240** | 1 775 car. · **510** |
| Instrucciones al conectar | — | — | 90 (SASpro cerrado al conectar; con SASpro abierto, 1 965) |
| `SKILL.md` subida a Desktop | 6 440 | 6 440 | — (no hace falta) |
| **Fijo (va en cada petición)** | **44 440** | **32 680** | **600** |
| Reglas (`paso('reglas')`) | (en la skill) | (en la skill) | 1 965 |
| Fichas de L9 y NL1 (leídas aparte / en `paso()`) | 6 530 | 6 530 | 10 700 (ficha + fila del anexo + esquemas) |
| Respuestas de texto de las herramientas | 8 580 | 8 580 | 8 710 |
| Previas (13 + 7 imágenes) | 13 680 | 13 680 | 13 680 |
| **Contexto al final del recorrido** | **≈ 73 200** | **≈ 61 450** | **≈ 35 650** |

Notas sobre la tabla:

- **NUEVO frente a ANTIGUO:** se queda en menos de la mitad de contexto al final del recorrido (−51 %). La parte fija baja de 44 400 a 600 tokens.
- **La parte fija se paga en cada petición.** Una conversación entera de procesado tiene unos 28 pasos y docenas de llamadas, así que ahí el ahorro se multiplica. Con el caché de prompts de Claude esa parte cuesta menos, pero sigue ocupando la ventana de contexto.
- **Si además está configurado el MCP de Siril** (Desktop con los dos):
  - antes sumaba otros ~28 600 tokens (lista larga) o ~17 200 (compacta);
  - ahora, con Siril cerrado, son 1 022 car. (~290 tokens): sólo `estado` y una línea de instrucciones.
- **Lo que no baja:** las previas pesan lo mismo en los tres modos (~13 700 tokens en este recorrido) y son ya la parte más grande de lo que no es fijo. Si hiciera falta recortar más, se puede bajar el tope `*_IMAGENES` (6 por defecto) o el tamaño de las previas.
- **Por qué NUEVO gasta más en fichas:** cada `paso()` trae, además de la ficha, los esquemas de las herramientas del paso. En el modo antiguo esos esquemas ya iban en la lista fija.

## ¿Funciona igual?

Sí. He comparado candidato a candidato, en las tres pasadas, el método, todas las métricas y el número de `no_cumple`. También he comparado el recomendado y el orden de las previas.

| | ANTIGUO = COMPACTO | ANTIGUO = NUEVO |
|---|---|---|
| `gradienteCandidatos`: 15 candidatos, métricas, `no_cumple` | sí | sí |
| Recomendado de gradiente (SRGC + bordes) | sí | sí |
| Orden de las 6 previas de gradiente | sí | sí |
| `estirarCandidatos`: 11 candidatos, métricas | sí | sí |
| Recomendado de estirado | sí | sí |
| Orden de las 6 previas de estirado | sí | sí |
| Errores (`isError` o `errores` en el JSON) | ninguno | ninguno |

Las únicas diferencias son de forma, no de contenido:

- los números de los ids (`gradiente_46` frente a `gradiente_91`), porque SASpro los cuenta por sesión;
- los segundos de cada llamada.

Tiempos de las llamadas largas: gradiente 80–87 s y estirado 100–102 s en los tres modos. El MCP devuelve «sigue en marcha (trabajo …)» a los 45–50 s y `estado(trabajo)` recoge el resultado.

## Errores arreglados antes de comparar

1. **`no_cumple` repetidos en gradiente.**
   - **Qué pasaba:** cada candidato llevaba cada aviso dos veces, porque `aplanado_gradiente` se llamaba desde `elegir_gradiente` y otra vez desde el diagnóstico de manchas.
   - **Arreglo:** el aviso se añade sólo si no está (`medidas._anadir_una_vez` en SAS, y lo mismo en `siril/herramientas/pasos.py`). Además, las galerías quitan repetidos de `no_cumple` y `avisos` en todas las herramientas `…Candidatos`.
   - **Comprobado** con el SASpro real: un aviso por candidato.
2. **Recomendado con `no_cumple`.**
   - **Qué pasaba:** el criterio de planitud estirada cambiaba el recomendado al más plano aunque tuviera `no_cumple`. En M31 recomendaba «Polinomio fuera del halo + crominancia + cielo con máscara», que se lleva un 9,5 % de estructura.
   - **Arreglo:** ahora sólo elige entre los que cumplen. Si ninguno cumple, el motivo lo dice explícitamente («OJO: tiene no_cumple…»).
   - **Comprobado** con el SASpro real: recomienda SRGC + bordes (planitud 0,0049, sin `no_cumple`).
3. **Trabajos largos perdidos al reconectar.**
   - **Qué pasaba:** si el cliente se reiniciaba (Claude Desktop reiniciado, MCP relanzado) a mitad de una herramienta larga, el resultado se perdía, porque los trabajos sólo vivían en la memoria del proceso del MCP.
   - **Arreglo:**
     - El puente guarda las últimas 40 respuestas en `~/.setiastropilot/respuestas/<id>.json` (`~/.sirilastropilot/…` en Siril).
     - `estado(trabajo)` pregunta al puente (`__recoger`) cuando el trabajo no es suyo, y espera hasta 50 s como con uno propio.
   - **Primera prueba: fallo.** Con el cliente cerrado y vuelto a abrir a mitad del gradiente, la primera versión dijo «desconocido». La respuesta se guardaba después de soltar «trabajo actual» y había un hueco entre las dos cosas. Ahora se guarda antes.
   - **Comprobado** con el SASpro real: cerré el cliente a mitad de `gradienteCandidatos`, abrí otro y `estado(trabajo)` devolvió el resultado entero con sus 13 previas.
4. **Herramientas viejas al relanzar el puente.**
   - **Qué pasaba:** al relanzar el puente dentro del mismo SASpro, `import herramientas` daba el código de la vez anterior (seguía en `sys.modules`) y no se recargaba, porque el sello ya era el de los ficheros nuevos.
   - **Arreglo:** el puente descarta esos módulos al cargarse.
5. **Instrucciones dos veces con SAS y Siril.**
   - **Qué pasaba:** con los dos MCP configurados, el cliente recibía dos copias del resumen de reglas (~3 900 tokens).
   - **Arreglo:** ahora el resumen entero lo manda sólo el MCP cuyo programa contesta al conectar. El otro manda una línea (~90 tokens). Las reglas se piden con `paso('reglas')` y `estado` lo recuerda si no llegaron.

Siril: los arreglos 1, 2, 3 y 5 están también en Siril. Las funciones de guardar y recoger respuestas están probadas sueltas, pero **no los he probado dentro de Siril**.

## Prueba en Claude Desktop (para Rafael)

No la he hecho yo. Con Claude Desktop reiniciado y SASpro abierto con el puente (si no lo está, `estado` lo arranca), en una conversación nueva:

1. «Llama a estado del MCP de SAS y dime cuántas herramientas ves.» Deben salir `estado`, `paso` y `ejecutar`, y nada más de SAS. En el MCP de Siril, con Siril cerrado, sólo `estado`.
2. «Abre `D:/Astronomia/Master/master/M31/M31 Master HDR 60s 120s.xisf` con ejecutar(abrirImagen).»
3. «paso('L9') y luego ejecuta gradienteCandidatos con usar_syqon=false. Enséñame las previas.» Deben salir la de partida y 6 candidatos con dos imágenes cada uno. El recomendado tiene que ser SRGC + bordes y llevar cada aviso una sola vez.
4. A mitad del gradiente (antes de 80 s), **cierra Claude Desktop del todo** (también desde la bandeja), ábrelo y en una conversación nueva di: «Llama a estado con trabajo=<el id que dio>.» Tiene que devolver el resultado.
5. «paso('NL1') y estirarCandidatos con forzar=true.»
6. «Cierra la vista sin guardar.»
7. Para ver los tokens, el contador de uso de la conversación (o `/cost` si lo hay) tras el paso 3. Si quieres comparar, hazlo otra vez con `"SETIASTROPILOT_COMPLETO": "1"` en el `env` de `setiastropilot` en `%APPDATA%\Claude\claude_desktop_config.json` y Desktop reiniciado.

Lo que falta por comprobar ahí:

- si Desktop lee las `instructions` (debería);
- si recarga la lista con `tools/list_changed` cuando se abre el programa después de empezar la conversación. Si no la recarga, hay que abrir SASpro antes de empezar.

## Con la plancha de previas (19 dic 2026, tarde, 9fa2357)

Mismo recorrido por pasos en el SASpro real, con la plancha (opción C elegida por Rafael):

| | Por pasos, previas sueltas | Por pasos + plancha |
|---|---:|---:|
| Imágenes de previas | 20 (13 680 tokens) | 2 (2 793 tokens: gradiente 1 553, estirado 1 240) |
| Texto de las llamadas | 74 816 car. | 68 970 car. |
| Contexto al final | ≈ 35 650 | **≈ 24 970** |

Resultados iguales: 15 candidatos de gradiente y 11 de estirado, recomendados SRGC + bordes y estadístico por canal 0,15. `verPrevia` de un gradiente eliminado suelto: 684 tokens. Frente a la forma antigua (≈ 73 200), −66 %. El contexto incluye el resumen de reglas (1 965 tokens), que con SASpro abierto llega al conectar en vez de con `paso('reglas')`; la primera versión de esta nota daba ≈ 23 100 porque no lo sumaba. Medidas en `D:\Astronomia\Master\master\M31\Pruebas_mcp_por_pasos_2026-12-19\plancha\medidas.json`.
