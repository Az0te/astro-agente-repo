# /// script
# dependencies = ["numpy"]
# [tool.dspx]
# name = "AstroPilot: Deep Star Removal lineal a .npy"
# ///
"""Deep Star Removal en lineal (sin curar áreas grandes) sobre la imagen abierta; deja la starless en dsr.npy."""
import numpy as np
import dspx

dspx.run("DeepStarRemoval", linear=True, createStarImage=False, healLargeAreas=False, fixDarkStars=True,
         darkMinDiameter=20, highOverlap=True)
np.save("dsr.npy", dspx.image().pixels().astype(np.float32))
dspx.undo()
