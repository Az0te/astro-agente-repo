"""Color de M31 con Qwen4 (17 dic 2026): SPCC aplicada, calibrarColor comparar se negó con «Banda estrecha o dual band»
por un filtro Antlia Triband RGB Ultra, y el White Balance encima dejó el núcleo rosa.
- _filtro_estrecho: los Triband RGB son banda ancha; los dual/tri band de rayas siguen siendo estrechos.
- calibrarColor se niega tras SPCC/SFCC/la propia (historial o marca); deja de negarse si se deshace.
Uso: python sas/pruebas/color_tras_spcc.py"""
import sys
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
import herramientas as H  # noqa: E402

fallos = []
for f, esperado in (("ANTLIA TRIBAND RGB ULTRA", False), ("Triband RGB", False), ("Antlia_Triband_RGB_Ultra", False),
                    ("RGB", False), ("L-Pro", True), ("Optolong L-eXtreme", True), ("ALP-T", True),
                    ("Antlia ALP-T Dual Band", True), ("Tri-band Ha OIII SII", True), ("Ha", True), ("", None)):
    if H._filtro_estrecho({"FILTER": f}) is not esperado:
        fallos.append(f"_filtro_estrecho({f!r}) = {H._filtro_estrecho({'FILTER': f})}, esperado {esperado}")

rng = np.random.default_rng(3)
img = np.clip(0.02 + rng.normal(0, 0.002, (3, 120, 160)), 0, 1).astype(np.float32)
app = F.App(); ctx = F.Ctx(app)
app.doc_manager.open_array(np.moveaxis(img, 0, -1), {}, "M31")
d = H._doc(ctx, "M31")
for paso in ("SetiAstroPilot: SPCC de SASpro", "SetiAstroPilot: Espectrofotométrica propia",
             "SetiAstroPilot: color espectrofotométrico astrodon + IMX571 (R×1.100, B×0.900)"):
    d.apply_edit(d.image * 1.0, metadata={}, step_name=paso)
    try:
        H.calibrarColor(ctx, "M31")
        fallos.append(f"calibrarColor no se negó tras «{paso}»")
    except RuntimeError as e:
        if "ya tiene el color calibrado" not in str(e):
            fallos.append(f"tras «{paso}» se negó por otra cosa: {e}")
    d.undo()
if H._espectral_aplicada(d):
    fallos.append(f"tras deshacer sigue marcada: {H._espectral_aplicada(d)}")
d.apply_edit(d.image * 1.0, metadata={}, step_name="SetiAstroPilot: White Balance por estrellas (SASpro)")
if H._espectral_aplicada(d):
    fallos.append("un White Balance cuenta como espectrofotométrica")
# marca sin historial reconocible (procesoSAS sfcc con un nombre de paso de SASpro desconocido)
d.apply_edit(d.image * 1.0, metadata={}, step_name="Color calibration")
H._anotar_espectral(d, "SFCC")
if H._espectral_aplicada(d) != "SFCC":
    fallos.append("la marca de procesoSAS sfcc no cuenta")
d.undo()
if H._espectral_aplicada(d):
    fallos.append("la marca sigue tras deshacer el paso")

print("FALLOS:\n- " + "\n- ".join(fallos) if fallos else "FALLOS: ninguno OK")
sys.exit(1 if fallos else 0)
