"""Comprueba que cada herramienta del manifiesto está en LISTA (lo que el puente deja ejecutar) y al revés.

29 nov 2026: combinarEstiradoCandidatos estaba en el manifiesto pero no en LISTA_MULTICAPA y el puente la rechazaba
(«Herramienta no permitida»). Uso: python sas/pruebas/manifiesto_y_lista.py
"""
import json
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import herramientas as H  # noqa: E402

nombres = {f["nombre"] for f in json.loads((AQUI.parent / "herramientas" / "manifiesto.json").read_text("utf-8"))["funciones"]}
faltan, sobran = sorted(nombres - set(H.LISTA)), sorted(set(H.LISTA) - nombres)
if faltan:
    print("En el manifiesto y no en LISTA (el puente las rechaza):", ", ".join(faltan))
if sobran:
    print("En LISTA y no en el manifiesto (el modelo no las ve):", ", ".join(sobran))
print("ok" if not (faltan or sobran) else "MAL")
sys.exit(1 if faltan or sobran else 0)
