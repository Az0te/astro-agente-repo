# Instalador de los plugins de DSPX / Installer for the DSPX plugins.
# Copyright (c) 2026 Rafael Vidal. Licencia MIT / MIT licence. https://github.com/Az0te/astro-agente-repo
#
# Copia los plugins a Documentos\DSPX Scripts. Si no están junto a este fichero, los descarga de GitHub.
# Copies the plugins to Documents\DSPX Scripts. If they are not next to this file, downloads them from GitHub.
# No toca DSPX: la carpeta se añade una vez en su panel Scripts / DSPX itself is not touched: add the folder once in its Scripts panel.
#
# Uso / Usage: instalar-plugins.ps1 [-Destino <ruta>] [-Origen <ruta>] [-Simular] [-Idioma es|en]
#   -Destino  otra carpeta / another folder.
#   -Origen   carpeta con los plugins / folder holding the plugins (lo usa / used by instalar\instalar.ps1).
#   -Simular  no cambia nada / changes nothing.

[CmdletBinding()]
param(
  [string]$Destino = "",
  [string]$Origen = "",
  [switch]$Simular,
  [string]$Idioma = ""
)

$ErrorActionPreference = "Stop"
$PLUGINS = @("mascara_por_rango.py")
$RAW = "https://raw.githubusercontent.com/Az0te/astro-agente-repo/main/dspx/plugins"
$SUFIJO = ".antes-astropilot"

if (-not $Idioma) { $Idioma = if ((Get-UICulture).TwoLetterISOLanguageName -eq "es") { "es" } else { "en" } }
$Ingles = ($Idioma.ToLower() -ne "es")
function T($es, $en) { if ($Ingles) { return $en } else { return $es } }

if (-not $Destino) {
  $docs = [Environment]::GetFolderPath("MyDocuments")
  if (-not $docs) { $docs = Join-Path $HOME "Documents" }
  $Destino = Join-Path $docs "DSPX Scripts"
}
if (-not $Origen) { $Origen = $PSScriptRoot }   # vacío si se ejecuta desde la web / empty when run from the web

$tmp = $null
try {
  foreach ($n in $PLUGINS) {
    $fuente = if ($Origen) { Join-Path $Origen $n } else { "" }
    $final = Join-Path $Destino $n
    if (-not $fuente -or -not (Test-Path -LiteralPath $fuente)) {
      if ($Simular) { Write-Host ("  [" + (T "simulación" "dry run") + "] $RAW/$n -> $final") -ForegroundColor DarkGray; continue }
      [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
      if (-not $tmp) {
        $tmp = Join-Path ([System.IO.Path]::GetTempPath()) ("dspx_plugins_" + [guid]::NewGuid().ToString("N"))
        New-Item -ItemType Directory -Path $tmp | Out-Null
      }
      $fuente = Join-Path $tmp $n
      Invoke-WebRequest -Uri "$RAW/$n" -OutFile $fuente -UseBasicParsing
    }
    $nuevo = [System.IO.File]::ReadAllText($fuente) -replace "`r`n", "`n"
    $hay = Test-Path -LiteralPath $final
    if ($hay -and (([System.IO.File]::ReadAllText($final) -replace "`r`n", "`n") -ceq $nuevo)) {
      Write-Host ("  DSPX: $n " + (T "ya está al día." "is up to date.")); continue
    }
    if ($Simular) { Write-Host ("  [" + (T "simulación" "dry run") + "] DSPX: $n -> $Destino") -ForegroundColor DarkGray; continue }
    if (-not (Test-Path -LiteralPath $Destino)) { New-Item -ItemType Directory -Path $Destino -Force | Out-Null }
    if ($hay) { Copy-Item -LiteralPath $final -Destination ($final + $SUFIJO) -Force }
    Copy-Item -LiteralPath $fuente -Destination $final -Force
    Write-Host ("  [ok] DSPX: $n -> $Destino") -ForegroundColor Green
  }
} finally {
  if ($tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue }
}

Write-Host ("  " + (T "En DSPX, la primera vez: panel Scripts > Add Folder... y elige" "In DSPX, the first time: Scripts panel > Add Folder... and pick") + " $Destino")
Write-Host ("  " + (T "Si ya la añadiste: panel Scripts > Refresh." "If you already added it: Scripts panel > Refresh."))
