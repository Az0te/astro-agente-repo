# Anexo E: Parámetros y detalles complementarios

[← Índice](../SKILL.md) · Anterior: [Anexo D: Flujos por tipo de objeto](D-flujos-por-tipo-objeto.md) · Siguiente: [Anexo F: Anti-patrones y criterio de parada](F-anti-patrones.md)

Material que no encaja en un paso concreto del flujo. Se consulta cuando el paso correspondiente se queda corto.

**Muestreo y escala de trabajo**. "Muestreo óptimo ≈ FWHM/2. Con un seeing típico de ciudad (FWHM ~2,5–3,5") 1,2–1,7"/px está bien muestreado; 0,76"/px (drizzle 2x) es sobremuestreo (más ruido por píxel, BXT eficaz, NXT algo más fuerte). Elegir la escala común por la cámara de mejor resolución y no subir de escala datos que no tienen ese detalle."

**Fidelidad de las proporciones entre rayas**. "Las proporciones Hα/OIII/SII son información física (orientativo: regiones HII Hα/OIII > 2–5, SII/Hα < 0,3; planetarias Hα/OIII < 1; restos de supernova SII/Hα > 0,5). Estirar cada canal por separado, saturar o reducir ruido sólo en un canal las cambia. Para mantenerse 'fiel a los datos': combinar en lineal o aplicar el mismo estirado a todos los canales; si se usa un mapeo estético, decirlo en el dossier."
OIII débil: "confirmar cualquier estructura antes de realzarla (aparece en varias sesiones independientes, es coherente con la morfología Hα, no es grano de ruido, sobrevive a un estirado inverso o a la imagen diferencia, tiene sentido físico). Gradiente bien corregido antes de interpretar; denoise moderado; restar continuo si procede. 'Revelar, no inventar'."

**Compresión de altas luces y rodilla**. "Comprimir altas luces (K: 0,9→0,875, 1→0,955) y comprobar % saturado. Dejar margen antes de la compresión HDR multiescala (aescaffre: máximo ~0,93–0,97): no recupera núcleos ya recortados."
Rodilla sobre el máximo, para que la suma no sature el rojo: "`m = max(r,g,b)`; si m > k, escalar los tres por `(k + (1−k)(1−exp(−(m−k)/(1−k))))/m`, k = 0,72", que conserva el tono; "en una nebulosa de emisión y reflexión bajó a 0,06 %" los píxeles ≥ 0,98.

**Azules y saturación selectiva por tono**. "`Ldet = max(L − L_suave(σ≈300 px), 0)`; azulidad `bl = clip((B−R)/max*4)`; sumar Ldet·(0,8 neutro / R 0,4, G 0,72, B 1,25 en zonas azules). Saturación selectiva por tono (aescaffre `hue_boost`): `lum + f·(canal − lum)` con f distinto para azules (~1,3), rosas (~1,25) y neutros/dorados (1,0), mejor que una curva global."

**Nebulosidad de fondo en Hα**. "Hα de gran escala (bin 4 + gauss σ 8 + reescalar) sumado ~0,8 en R, 0,14 G, 0,34 B; levantar tonos bajos con curva sin mover el negro."

**Dominante verde en las esquinas tras la calibración de color y el gradiente**. "G/R hasta 1,67 en una nebulosa de emisión y reflexión: la corrección de NOVA (sección Blue bloat) con máscara de cielo `clip((med + 5σ − L_s)/(3,5σ))` sobre los canales suavizados a ~48 px y amount 0,85 funcionó sin tocar la nebulosa."

**Combinar varios masters de la misma raya** (DBXtract). Modos: "Adaptive with scaling (normalizar cada uno por media y sigma y combinar en escala común; cuando difieren fondo, exposición o calibración), SNR-weighted average, Average, Minimum (rechaza gradientes y ruido residual) y Maximum (realza lo que sólo está en uno)." La fórmula de color por defecto de DBXtract reconstruye el RGB a partir de las rayas con los mismos coeficientes de QE; "se puede editar para HOO/SHO".

**AutoPalette Studio: normalización**. "None (defecto, canales tal cual); Ha/SII/OIII as reference = LinearFit (rejectHigh 0,92) de los otros canales al de referencia; Auto = puntúa cada canal con (p90 − p25)/(0,01 + σ), penaliza saturación (p98 > 0,94) y fondo alto, y se queda con Hα si su puntuación es ≥ 0,7 de la mejor." Los "Boosted, Advanced (Gold Accent, Structure Lift), Cosmetic Presets y Masks" son retoques estéticos: no usarlos en las previews de elección.

**GHS por pasadas.** En `estirarCandidatos`; tras cada pasada, volver a medir la mediana (SP adaptativo = mediana actual).

**CLAHE**. "Trabaja en 8 bits y su parámetro de rejilla es el número de teselas, no su tamaño."

<a id="blue-bloat-y-halos-azules"></a>
## Blue bloat y halos azules

- Causas: dispersión o aberración cromática residual en el azul-violeta (refractores), scatter mayor en el canal azul, microlentes; en filtros duales, **reflexiones internas del filtro** (bloqueo fuera de banda < OD4), peores con óptica rápida y con estrellas muy calientes o muy frías. Arreglo óptico: UV/IR-cut delante del dual band, filtros con OD > 4 y antirreflejo en el lado de la cámara.
- Diagnóstico: comparar los canales por separado; si las estrellas son más grandes en el azul, hay blue bloat. En SASpro, `medirEstrellas` da la FWHM de cada vista.
- Tratamiento: BXT Correct Only antes de la calibración de color y, sólo si hace falta, segunda pasada con "Adjust star halos" ≈ −0,30 vigilando el ringing. Con mono, el foco por filtro (o filtros parafocales) evita gran parte.
- Reducción de estrellas: estirar menos las estrellas. En galaxias, aescaffre la desactiva (crea anillos).

**Halos: curvas entre canales y máscaras.** Halo-B-Gon sin máscara y a ciegas no (en SASpro, sólo a través de `halosCandidatos` o `estirarEstrellas`, que lo miden): NOVA midió que sin máscara oscurece toda la imagen (gamma global) y que en campos densos dispara el ruido (+129 %).
Ajustes BXT como diagnóstico: "anillos negros = fuerza estelar/PSF/halos excesivos; núcleos duros = sobrecorrección; textura plástica = no estelar excesivo; franjas de color = mala alineación de canales."

**VeraLux StarComposer (Siril)**. "LogD controla presencia, protección b de estrellas brillantes, Color Grip, Shadow Convergence; Screen o Linear Add."

**Procesos largos** (apilado, gradiente con IA, NXT): pasan de 45 s: el MCP devuelve un id de trabajo; esperar con `estado(trabajo)`. En SASpro, cerrar vistas grandes con `cerrarVista`.

**GraXpert no siempre gana**. "En un hilo de AstroBin (jul 2026) no pudo quitar un gradiente alrededor de una galaxia grande ni subiendo el suavizado; la recomendación fue un modelo con muestras escogidas a mano." (En Siril, `subsky -rbf`; en SASpro, ABE con exclusión.) " Con objetos que se difuminan en el fondo (galaxia grande, nebulosas extensas, polvo) cualquier extractor puede tomar el halo del objeto por fondo y dejar un **anillo oscuro**." Más control en la aplicación independiente: "permite colocar las muestras a mano (útil cuando el objeto llena el campo o hay halos extensos). Exportar 32 bits y volver al programa de procesado."
