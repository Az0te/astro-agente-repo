"""preferir_por_diagnostico (halo.py, 2 dic 2026): si la recomendada deja artefactos de color, se cambia al «+ crominancia»
que deja mejor cielo (máx. de gradiente_restante e irregularidad_cielo), no al primero de la lista. En M31 se iba al
«fuera del halo + crominancia» (0,078 / 0,111) teniendo su cadena «+ cielo con máscara» (0,084 / 0,051).
Uso: python sas/pruebas/gradiente_crominancia.py"""
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent / "herramientas"))
import halo  # noqa: E402

ART = {"zonas": [{"tipo": "exceso en un canal"}] * 3}


def cand(i, metodo, come, g, ir, corr=0.05):
    return {"id": i, "metodo": metodo, "metricas": {"objeto_quitado_pct": come, "copia_objeto": corr,
                                                    "gradiente_restante": g, "irregularidad_cielo": ir}}


C = [cand("a", "SRGC + bordes + cielo con máscara", -0.2, 0.082, 0.061),
     cand("b", "Polinomio fuera del halo + crominancia", -0.3, 0.078, 0.111),
     cand("c", "Polinomio fuera del halo + crominancia + cielo con máscara", 0.7, 0.084, 0.051),
     cand("d", "Otro + crominancia que se come el objeto", 6.0, 0.01, 0.01)]

r = halo.preferir_por_diagnostico(ART, C, "a", 3)
assert r and r[0] == "c", r
assert halo.preferir_por_diagnostico({"zonas": [{"tipo": "halo"}]}, C, "a", 3) is None
assert halo.preferir_por_diagnostico(ART, C[:1], "a", 3) is None
r = halo.preferir_por_diagnostico(ART, C[:2], "a", 3)          # solo el de crominancia sin cadena: ese
assert r and r[0] == "b", r
print("gradiente_crominancia: OK")
