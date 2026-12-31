# Plugins para DSPX

*English: [README.en.md](README.en.md).*

Plugins con ventana propia para [DSPX](https://deepskycolors.com). No necesitan IA, ni el resto de AstroPilot.

## Máscara por Rango (`mascara_por_rango.py`, 0.1.0, beta)

![Ventana del plugin](mascara_por_rango.jpg)

*Imagen inventada, con el plugin funcionando fuera de DSPX.*

Crea una máscara por luminosidad, por color o por las dos a la vez, y la aplica a la imagen con un botón.

> **Beta sin probar en DSPX.** Hasta ahora solo se ha probado con el módulo simulado que trae DSPX. Lo que falta por confirmar en el programa real es **Aplicar como máscara**. Si ese paso falla, la máscara se abre como imagen nueva y se pone con *Mask > Select Mask*.

### Instalar

**Solo el plugin**, sin descargar el repositorio. Abre PowerShell y pega:

```
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/Az0te/astro-agente-repo/main/dspx/plugins/instalar-plugins.ps1).TrimStart([char]0xFEFF)))
```

**Con el repositorio descargado**, doble clic en `dspx\plugins\Instalar-Plugins.cmd`. El [instalador general](../../instalar/README.md) también lo copia si encuentra DSPX.

Los dos lo dejan en `Documentos\DSPX Scripts`. La primera vez, en DSPX: panel **Scripts > Add Folder...** y elige esa carpeta. DSPX pide confirmarlo, porque los scripts de una carpeta añadida se ejecutan después sin preguntar.

Para probarlo sin instalar nada: **Scripts > Run Script File...** y elige `mascara_por_rango.py`.

Para actualizar, repite la instalación. Si habías modificado el plugin, tu versión queda al lado con la extensión `.antes-astropilot`. Para desinstalar, borra el fichero de la carpeta.

### Usar

1. Abre una imagen en DSPX y lanza el plugin.
2. Marca **Luminosidad**, **Color** o las dos. Con las dos, se selecciona lo que cumple ambas.
3. Ajusta cada barra:
   - los tiradores de arriba son el inicio y el final del rango;
   - los triángulos de abajo suavizan el borde;
   - arrastrar la propia barra mueve el rango entero.
4. Pulsa **Aplicar como máscara**, o **Crear solo la imagen de la máscara**.

La selección se ve en verde mientras arrastras, dentro de la ventana del plugin. También hay:

- **Clic en la imagen**: centra en ese punto los rangos marcados. **Clic derecho**: ver al 100 % o la imagen entera.
- **Botones rápidos**: sombras, medios y luces, de menos (1) a más restrictivo (3), y ocho colores.
- **Saturación mínima**: deja fuera los grises al seleccionar por color.
- **Suavizar máscara** e **Invertir**.
- **Imagen lineal**: estira la imagen solo para leerla. Se marca sola si la imagen es oscura.

### Requisitos y límites

- DSPX con la API de scripts 0.3 o posterior. El instalador es para Windows.
- El Python que use DSPX necesita `numpy` y `tkinter`. Si falta `tkinter`, el plugin lo avisa.
- No usa la red ni escribe ficheros.
- La API de DSPX no deja crear máscaras directamente. Al aplicarla, el plugin copia la máscara un momento sobre la imagen, la convierte con `ToneMask` y recupera los píxeles originales.
- DSPX exige una licencia o prueba activa para crear la máscara.
