"""_tiene_wcs / _estado_wcs: la semilla de la captura no es astrometría (IC 1396, 2 dic 2026).
master_HaO3 traía CTYPE/CRVAL/CDELT de NINA (sin CRPIX ni rotación; el campo real estaba girado 90°), se daba por
resuelta y NBExtract no encontraba estrellas. Cabeceras de semilla y resueltas (las de SASpro 2.1.3, PixInsight con CD,
texto de tarjetas FITS) y casos raros.
Uso: python -X utf8 sas/pruebas/astrometria_semilla.py"""
import sys
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
import herramientas as H  # noqa: E402

W, A = 6248, 4176


class Doc:
    def __init__(self, meta):
        self.image = np.zeros((A, W, 3), np.float32)
        self.metadata = meta


def tarjetas(d):
    out = []
    for k, v in d.items():
        val = f"'{v}'" if isinstance(v, str) else str(v)
        out.append(f"{k:<8}= {val:>20}".ljust(80))
    return "".join(out)


semilla = F.WCS_SEMILLA()
resuelta = F.WCS_RESUELTA(W, A)
pi_cd = {"CTYPE1": "RA---TAN", "CTYPE2": "DEC--TAN", "CRVAL1": 10.68, "CRVAL2": 41.27, "CRPIX1": 3086.5,
         "CRPIX2": 2040.0, "CD1_1": -0.000196, "CD1_2": 0.0000877, "CD2_1": 0.0000877, "CD2_2": 0.000196}
casos = [
    # (nombre, metadata, resuelta esperada)
    ("semilla NINA/WBPP en fits_header", {"fits_header": semilla}, False),
    ("semilla + meta['wcs'] creado al abrir", {"fits_header": semilla, "wcs": object(), "wcs_header": dict(semilla)}, False),
    ("semilla con CRPIX al centro y sin marca", {"fits_header": dict(semilla, CRPIX1=W / 2, CRPIX2=A / 2)}, False),
    ("SASpro 2.1.3 tras resolver (original_header)", {"fits_header": semilla, "original_header": resuelta}, True),
    ("SASpro 2.1.3 sólo wcs_header", {"wcs_header": resuelta}, True),
    ("wcs_header como texto de tarjetas", {"wcs_header": tarjetas(resuelta)}, True),
    ("PixInsight con CD", {"original_header": pi_cd}, True),
    ("CDELT + CRPIX con PLTSOLVD = T", {"original_header": dict(semilla, CRPIX1=3100.2, CRPIX2=2077.9, PLTSOLVD="T")}, True),
    ("CDELT + CRPIX con PLTSOLVD = F", {"original_header": dict(semilla, CRPIX1=3100.2, CRPIX2=2077.9, PLTSOLVD="F")}, False),
    ("CRPIX lejos de la imagen", {"original_header": dict(pi_cd, CRPIX1=90000.0)}, False),
    ("escala absurda (CD en segundos)", {"original_header": dict(pi_cd, CD1_1=-0.7, CD2_2=0.7, CD1_2=0.0, CD2_1=0.0)}, False),
    ("sólo CTYPE1 (falso antiguo)", {"wcs_header": {"CTYPE1": "RA---TAN"}}, False),
    ("sin cabecera", {}, False),
]

bien = True
for nombre, meta, esperado in casos:
    ok, motivo = H._estado_wcs(Doc(meta))
    bien &= ok == esperado and H._tiene_wcs(Doc(meta)) == ok
    print(f"{'ok ' if ok == esperado else 'MAL'} {nombre:<45} resuelta={ok!s:<5} {motivo}")

# Centro aproximado: con la semilla sí (para identificar el objeto), sin cabecera no.
bien &= H._tiene_coordenadas(Doc({"fits_header": semilla})) and not H._tiene_coordenadas(Doc({}))

# _escala sin FOCALLEN: de la WCS como _estado_wcs. Tras el plate solve de SASpro CDELT = 1 y la escala está en PC
# (0,000424° = 1,527 "/px); antes salían 3600 "/px. Con FOCALLEN manda la óptica (509 mm, 3,76 µm → 1,524 "/px).
escalas = [
    ("SASpro resuelta (CDELT 1, PC)", resuelta, 1.527),
    ("SASpro resuelta como texto", tarjetas(resuelta), 1.527),
    ("PixInsight CD", pi_cd, 0.774),
    ("semilla CDELT", semilla, 1.523),
    ("resuelta + FOCALLEN", dict(resuelta, FOCALLEN=509, XPIXSZ=3.76), 1.524),
    ("sin nada", {"OBJECT": "IC 1396"}, None),
]
for nombre, cab, esperado in escalas:
    e = H._escala(H._cab_dict(cab) if isinstance(cab, str) else cab)
    ok = (e is None) if esperado is None else (e is not None and abs(e - esperado) < 0.005)
    bien &= ok
    print(f"{'ok ' if ok else 'MAL'} escala {nombre:<35} {e if e is None else round(e, 4)} (esperada {esperado})")

# El falso de plate_solve deja una WCS resuelta: el camino «resolver y volver a mirar» funciona.
app = F.App()
ctx = F.Ctx(app)
app.doc_manager.open_array(np.zeros((400, 600, 3), np.float32), {"fits_header": semilla}, "semilla")
d = app.doc_manager.activo
antes = H._tiene_wcs(d)
F.run_command(ctx, "plate_solve", {}, target_doc=d)
despues = H._tiene_wcs(d)
print("plate_solve falso:", antes, "->", despues)
bien &= (not antes) and despues

print("OK" if bien else "MAL")
sys.exit(0 if bien else 1)
