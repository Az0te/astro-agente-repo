# /// script
# dependencies = ["numpy"]
# [tool.dspx]
# name = "AstroPilot: escribir píxeles de un .npy sobre la imagen y guardarla"
# ///
"""Escribe tmp/guardar.npy (mismo tamaño) sobre la imagen abierta, que conserva su cabecera y astrometría, y la guarda
con el nombre de tmp/guardar.txt. Sirve para devolver a DSPX un resultado calculado fuera (p. ej. NoiseX por rc-astro)."""
import os
import numpy as np
import dspx

d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tmp")
img = dspx.image()
img.write(np.ascontiguousarray(np.load(os.path.join(d, "guardar.npy")), dtype=np.float32))
nombre = open(os.path.join(d, "guardar.txt"), encoding="utf-8").read().strip()
img.save(nombre)
dspx.log("Guardado " + nombre)
