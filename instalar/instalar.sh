#!/usr/bin/env bash
# Instalador de AstroPilot para Linux (SirilAstroPilot y SetiAstroPilot) / AstroPilot installer for Linux.
# Copyright (c) 2026 Rafael Vidal. Licencia MIT / MIT licence. https://github.com/Az0te/astro-agente-repo
#
# El mismo trabajo que instalar.ps1 en Windows (19 dic 2026) / Same job as instalar.ps1 on Windows:
#   1. Busca Siril y Seti Astro Suite Pro / Finds Siril and Seti Astro Suite Pro.
#   2. Descarga o actualiza el repositorio (git o ZIP) / Downloads or updates the repo (git or ZIP).
#   3. Comprueba Node.js 18+ (dice cómo instalarlo; no usa sudo) / Checks Node.js 18+ (says how to install it; no sudo).
#   4. IA: Claude Code y Ollama con sus instaladores oficiales, si dices que sí / AI: Claude Code and Ollama, if you say yes.
#   5. Servidores MCP en Claude Desktop, Claude Code y Codex; Siril (carpeta de scripts) y SASpro (lanzadores).
#   6. Crea guia/perfil.md desde perfil-ejemplo.md / Creates guia/perfil.md from the example.
# Copia de cada fichero de configuración tocado con .antes-astropilot / Backup of each config file touched: .antes-astropilot.
#
# Uso / Usage:
#   bash instalar/instalar.sh [--carpeta <ruta>] [--simular] [--sin-preguntas] [--solo-mcp] [--sin-configurar]
#                             [--sin-git] [--idioma es|en]
# Sin el repo / without the repo:
#   curl -fsSL https://raw.githubusercontent.com/Az0te/astro-agente-repo/main/instalar/instalar.sh | bash

set -u

REPO_URL="https://github.com/Az0te/astro-agente-repo"
ZIP_URL="$REPO_URL/archive/refs/heads/main.zip"
SUFIJO=".antes-astropilot"
CARPETA="" SIMULAR=0 SIN_PREGUNTAS=0 SOLO_MCP=0 SIN_CONFIGURAR=0 SIN_GIT=0 IDIOMA=""
AVISOS=()

while [ $# -gt 0 ]; do
  case "$1" in
    --carpeta) CARPETA="${2:-}"; shift ;;
    --simular) SIMULAR=1 ;;
    --sin-preguntas) SIN_PREGUNTAS=1 ;;
    --solo-mcp) SOLO_MCP=1 ;;
    --sin-configurar) SIN_CONFIGURAR=1 ;;
    --sin-git) SIN_GIT=1 ;;
    --idioma) IDIOMA="${2:-}"; shift ;;
    -h|--help) sed -n '2,18p' "$0"; exit 0 ;;
    *) echo "Opción desconocida / unknown option: $1"; exit 2 ;;
  esac
  shift
done

if [ -z "$IDIOMA" ]; then case "${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}" in es*) IDIOMA=es ;; *) IDIOMA=en ;; esac; fi
T() { if [ "$IDIOMA" = "es" ]; then printf '%s' "$1"; else printf '%s' "$2"; fi; }

# Colores solo en terminal / colours only on a terminal.
if [ -t 1 ]; then C_T=$'\e[36m' C_OK=$'\e[32m' C_AV=$'\e[33m' C_GR=$'\e[90m' C_0=$'\e[0m'; else C_T="" C_OK="" C_AV="" C_GR="" C_0=""; fi
titulo() { printf '\n%s== %s ==%s\n' "$C_T" "$1" "$C_0"; }
ok()     { printf '  %s[ok]%s %s\n' "$C_OK" "$C_0" "$1"; }
info()   { printf '  %s\n' "$1"; }
aviso()  { printf '  %s[!] %s%s\n' "$C_AV" "$1" "$C_0"; AVISOS+=("$1"); }
nota()   { AVISOS+=("$1"); }
haria()  { printf '  %s[%s] %s%s\n' "$C_GR" "$(T "simulación" "dry run")" "$1" "$C_0"; }

# Con «curl | bash» la entrada es el propio script: las preguntas se leen de la terminal.
preguntar() {   # preguntar "texto" s|n
  local def="$2" r=""
  if [ "$SIN_PREGUNTAS" = 1 ]; then [ "$def" = s ]; return; fi
  local op; op=$([ "$def" = s ] && T "[S/n]" "[Y/n]" || T "[s/N]" "[y/N]")
  if [ -r /dev/tty ]; then read -r -p "  $1 $op " r < /dev/tty || r=""; else r=""; fi
  r=$(printf '%s' "$r" | tr '[:upper:]' '[:lower:]')
  [ -z "$r" ] && { [ "$def" = s ]; return; }
  case "$r" in s|si|sí|y|yes) return 0 ;; *) return 1 ;; esac
}

copia() { [ -f "$1" ] && [ "$SIMULAR" = 0 ] && cp -p "$1" "$1$SUFIJO"; return 0; }
hay() { command -v "$1" >/dev/null 2>&1; }

DATOS_USR="${XDG_DATA_HOME:-$HOME/.local/share}"
CONFIG_USR="${XDG_CONFIG_HOME:-$HOME/.config}"

# --- 1. Programas / Programs ----------------------------------------------------------------------------------------

titulo "$(T "Programas" "Programs")"
SIRIL="" SIRIL_FLATPAK=0 SAS=""
if hay siril; then SIRIL=$(command -v siril)
elif hay flatpak && flatpak info org.siril.Siril >/dev/null 2>&1; then SIRIL="flatpak org.siril.Siril"; SIRIL_FLATPAK=1
else
  for f in "$HOME"/Applications/Siril*.AppImage "$HOME"/Siril*.AppImage /opt/Siril*.AppImage /opt/siril/bin/siril; do
    [ -x "$f" ] && { SIRIL="$f"; break; }
  done
fi
[ -z "$SIRIL" ] && [ -d "$CONFIG_USR/siril" ] && SIRIL="($(T "sin ejecutable localizado" "executable not located"))"
if hay setiastrosuitepro; then SAS=$(command -v setiastrosuitepro)
else
  for f in /opt/SetiAstroSuitePro/setiastrosuitepro "$HOME"/SetiAstroSuitePro/setiastrosuitepro "$HOME"/Applications/SetiAstro*.AppImage; do
    [ -x "$f" ] && { SAS="$f"; break; }
  done
fi
[ -z "$SAS" ] && [ -d "$DATOS_USR/SASpro" ] && SAS="($(T "sin ejecutable localizado" "executable not located"))"
SAS_SCRIPTS="$DATOS_USR/SASpro/scripts"     # lo que usa SASpro en Linux (setiastro/saspro/ops/scripts.py)

NO="$(T "no encontrado" "not found")"
if [ -n "$SIRIL" ]; then ok "Siril: $SIRIL"; else info "Siril: $NO"; fi
if [ -n "$SAS" ]; then ok "Seti Astro Suite Pro: $SAS"; else info "Seti Astro Suite Pro: $NO"; fi
[ -z "$SIRIL$SAS" ] && aviso "$(T "No encuentro Siril ni SASpro. Se puede descargar el repositorio igualmente, pero no habrá nada que configurar." \
                                  "Siril and SASpro not found. The repository can still be downloaded, but there will be nothing to configure.")"

# --- 2. Repositorio / Repository ------------------------------------------------------------------------------------

es_repo() { [ -f "$1/guia/SKILL.md" ] && [ -d "$1/siril/mcp" ]; }
AQUI="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
if [ -z "$CARPETA" ]; then
  if [ -n "$AQUI" ] && es_repo "$AQUI/.."; then CARPETA="$(cd "$AQUI/.." && pwd)"; else CARPETA="$HOME/astro-agente-repo"; fi
  if [ "$SIN_PREGUNTAS" = 0 ] && [ "$SOLO_MCP" = 0 ] && [ -r /dev/tty ]; then
    read -r -p "  $(T "Carpeta del repositorio" "Repository folder") [$CARPETA]: " r < /dev/tty || r=""
    [ -n "$r" ] && CARPETA="${r/#\~/$HOME}"
  fi
fi
REPO="$CARPETA"

if [ "$SOLO_MCP" = 0 ]; then
  titulo "$(T "Repositorio" "Repository")"
  if [ -d "$REPO/.git" ] && hay git && [ "$SIN_GIT" = 0 ]; then
    if [ "$SIMULAR" = 1 ]; then haria "git -C $REPO pull --ff-only"
    elif git -C "$REPO" pull --ff-only -q; then ok "$(T "Actualizado" "Updated") (git pull): $REPO"
    else aviso "$(T "git pull no pudo avanzar (¿cambios locales?); sigo con lo que hay." "git pull could not fast-forward (local changes?); carrying on with what is there.")"; fi
  elif es_repo "$REPO" && [ ! -d "$REPO/.git" ] || [ "$SIN_GIT" = 1 ] || ! hay git; then
    if [ "$SIMULAR" = 1 ]; then haria "$(T "descargar" "download") $ZIP_URL -> $REPO"
    elif ! hay unzip || ! hay curl; then aviso "$(T "Faltan curl o unzip para descargar el ZIP; instala git o esos dos." "curl or unzip missing to download the ZIP; install git or both.")"
    else
      tmp=$(mktemp -d)
      if curl -fsSL "$ZIP_URL" -o "$tmp/repo.zip" && unzip -q "$tmp/repo.zip" -d "$tmp"; then
        mkdir -p "$REPO"
        # Encima de lo que haya, sin borrar los ficheros propios (guia/perfil.md...) / over what is there, keeping own files.
        cp -a "$tmp"/astro-agente-repo-main/. "$REPO"/ && ok "$(T "Descargado (ZIP)" "Downloaded (ZIP)"): $REPO"
      else aviso "$(T "No pude descargar" "Could not download") $ZIP_URL"; fi
      rm -rf "$tmp"
    fi
  else
    if [ "$SIMULAR" = 1 ]; then haria "git clone $REPO_URL $REPO"
    elif git clone -q "$REPO_URL" "$REPO"; then ok "git clone: $REPO"
    else aviso "$(T "git clone falló" "git clone failed")"; fi
  fi
fi
if ! es_repo "$REPO" && [ "$SIMULAR" = 0 ]; then
  aviso "$(T "En $REPO no está el repositorio: no puedo configurar nada más." "$REPO does not hold the repository: nothing else can be configured.")"
  SIN_CONFIGURAR=1
fi

# --- 3. Node.js -----------------------------------------------------------------------------------------------------

NODE=""
if [ "$SIN_CONFIGURAR" = 0 ]; then
  titulo "Node.js"
  if hay node; then
    v=$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)
    if [ "${v:-0}" -ge 18 ]; then NODE=$(command -v node); ok "Node.js $(node --version)"
    else aviso "$(T "Node.js $(node --version) es viejo: hace falta 18 o superior." "Node.js $(node --version) is too old: 18 or later is needed.")"; fi
  fi
  if [ -z "$NODE" ]; then
    aviso "$(T "Instala Node.js 18+ con tu gestor de paquetes (Ubuntu/Debian: sudo apt install nodejs; Fedora: sudo dnf install nodejs; Arch: sudo pacman -S nodejs) o desde https://nodejs.org y vuelve a ejecutar este instalador." \
              "Install Node.js 18+ with your package manager (Ubuntu/Debian: sudo apt install nodejs; Fedora: sudo dnf install nodejs; Arch: sudo pacman -S nodejs) or from https://nodejs.org and run this installer again.")"
  fi
fi

# --- 4. Inteligencia artificial / AI --------------------------------------------------------------------------------

vram_gb() {   # la gráfica con más memoria: AMD por sysfs, NVIDIA por nvidia-smi
  local m=0 t
  for f in /sys/class/drm/card*/device/mem_info_vram_total; do
    [ -r "$f" ] && t=$(( $(cat "$f") / 1073741824 )) && [ "$t" -gt "$m" ] && m=$t
  done
  if [ "$m" = 0 ] && hay nvidia-smi; then
    t=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -1)
    [ -n "$t" ] && m=$(( t / 1024 ))
  fi
  echo "$m"
}

if [ "$SIN_CONFIGURAR" = 0 ] && [ "$SOLO_MCP" = 0 ]; then
  titulo "$(T "Inteligencia artificial" "Artificial intelligence")"
  if [ -d "$CONFIG_USR/Claude" ]; then ok "Claude Desktop"
  else info "$(T "Claude Desktop para Linux (beta): https://claude.com/download . Si lo instalas después, vuelve a ejecutar con --solo-mcp." \
                 "Claude Desktop for Linux (beta): https://claude.com/download . If you install it later, run again with --solo-mcp.")"; fi
  if hay claude || [ -x "$HOME/.local/bin/claude" ]; then ok "Claude Code"
  elif preguntar "$(T "¿Instalar Claude Code (de pago: suscripción Pro/Max o clave de API)?" "Install Claude Code (paid: Pro/Max subscription or API key)?")" n; then
    if [ "$SIMULAR" = 1 ]; then haria "curl -fsSL https://claude.ai/install.sh | bash"
    else curl -fsSL https://claude.ai/install.sh | bash && ok "Claude Code" && nota "$(T "Claude Code: ejecuta «claude» una vez para iniciar sesión." "Claude Code: run «claude» once to sign in.")"; fi
  fi
  if hay codex; then ok "Codex"; fi
  VRAM=$(vram_gb)
  [ "$VRAM" -gt 0 ] && info "$(T "Tu gráfica tiene unos $VRAM GB." "Your graphics card has about $VRAM GB.")"
  if [ "$VRAM" -ge 20 ]; then MODELO="qwen3:32b"; elif [ "$VRAM" -ge 12 ]; then MODELO="qwen3:14b"; else MODELO="qwen3:8b"; fi
  if hay ollama; then ok "Ollama"
  elif preguntar "$(T "¿Instalar Ollama (IA local gratis; en AMD usa ROCm)?" "Install Ollama (free local AI; uses ROCm on AMD)?")" n; then
    if [ "$SIMULAR" = 1 ]; then haria "curl -fsSL https://ollama.com/install.sh | sh"
    else curl -fsSL https://ollama.com/install.sh | sh && ok "Ollama"; fi
  fi
  if hay ollama && [ "$SIMULAR" = 0 ] && ! ollama list 2>/dev/null | grep -q '^qwen'; then
    if preguntar "$(T "¿Descargar ahora el modelo $MODELO (varios GB)?" "Download the $MODELO model now (several GB)?")" s; then
      ollama pull "$MODELO" && ok "$(T "Modelo $MODELO descargado" "Model $MODELO downloaded")" || aviso "ollama pull $MODELO"
    fi
  fi
  [ -n "${GEMINI_API_KEY:-}" ] && ok "GEMINI_API_KEY"
fi

# --- 5. Servidores MCP / MCP servers --------------------------------------------------------------------------------

declare -A SERVIDORES=()
[ -n "$SIRIL" ] && SERVIDORES[sirilastropilot]="$REPO/siril/mcp/dist/sirilastropilot-mcp.mjs"
[ -n "$SAS" ] && SERVIDORES[setiastropilot]="$REPO/sas/mcp/dist/setiastropilot-mcp.mjs"

# Mismo JS que instalar.ps1: mezcla los servidores, repara un JSON al que le falte el cierre y quita los viejos.
JS_DESKTOP='
const fs = require("fs");
const f = process.env.AP_CFG, simular = process.env.AP_SIMULAR === "1";
const srv = JSON.parse(process.env.AP_SRV);
let txt = fs.existsSync(f) ? fs.readFileSync(f, "utf8").replace(/^\uFEFF/, "").trim() : "{}";
if (!txt) txt = "{}";
let cfg = null, reparado = false;
for (const t of [txt, txt + "}", txt + "}}", txt + "]}", txt + "}]}"]) {
  try { cfg = JSON.parse(t); reparado = t !== txt; break; } catch (e) {}
}
if (!cfg || typeof cfg !== "object") { console.log("ROTO"); process.exit(2); }
if (reparado) console.log("REPARADO");
cfg.mcpServers = cfg.mcpServers || {};
for (const viejo of ["pixinsight", "picopilot", "piastropilot"]) {
  const s = cfg.mcpServers[viejo];
  if (s && Array.isArray(s.args) && s.args.length && !fs.existsSync(s.args[s.args.length - 1])) {
    delete cfg.mcpServers[viejo]; console.log("QUITADO " + viejo);
  }
}
for (const k of Object.keys(srv)) {
  const antes = JSON.stringify(cfg.mcpServers[k] || null);
  const viejo = cfg.mcpServers[k] || {};
  cfg.mcpServers[k] = Object.assign({}, viejo, srv[k]);
  if (srv[k].env) cfg.mcpServers[k].env = Object.assign({}, viejo.env || {}, srv[k].env);
  console.log((antes === JSON.stringify(cfg.mcpServers[k]) ? "IGUAL " : "PUESTO ") + k);
}
if (!simular) { fs.mkdirSync(require("path").dirname(f), { recursive: true }); fs.writeFileSync(f, JSON.stringify(cfg, null, 2) + "\n", "utf8"); }
'

configurar_claude_desktop() {
  local dir="$CONFIG_USR/Claude" cfg srv="{" k sep="" salida codigo
  if [ ! -d "$dir" ] && ! hay claude-desktop && ! ls /usr/share/applications/claude*.desktop \
       "$DATOS_USR"/applications/claude*.desktop /var/lib/flatpak/exports/share/applications/*laude*.desktop >/dev/null 2>&1; then info "$(T "Claude Desktop: no está instalado." "Claude Desktop: not installed.")"; return; fi
  [ -z "$NODE" ] && { aviso "$(T "Claude Desktop: sin Node.js no puedo editar su configuración." "Claude Desktop: without Node.js its settings cannot be edited.")"; return; }
  cfg="$dir/claude_desktop_config.json"
  for k in "${!SERVIDORES[@]}"; do
    # COMPACTO=1: descripciones cortas de las herramientas (las mismas que usan los chats de Siril y SASpro).
    srv+="$sep\"$k\":{\"command\":\"node\",\"args\":[\"${SERVIDORES[$k]}\"],\"env\":{\"${k^^}_COMPACTO\":\"1\"}}"; sep=","
  done
  srv+="}"
  salida=$(AP_CFG="$cfg" AP_SRV="$srv" AP_SIMULAR=1 node -e "$JS_DESKTOP" 2>&1); codigo=$?
  if [ "$codigo" = 0 ] && [ "$SIMULAR" = 0 ] && printf '%s\n' "$salida" | grep -qE '^(PUESTO|QUITADO|REPARADO)'; then
    copia "$cfg"
    salida=$(AP_CFG="$cfg" AP_SRV="$srv" AP_SIMULAR=0 node -e "$JS_DESKTOP" 2>&1); codigo=$?
  fi
  if [ "$codigo" != 0 ]; then
    aviso "$(T "Claude Desktop: $cfg no es un JSON válido y no sé repararlo; no lo toco." "Claude Desktop: $cfg is not valid JSON and cannot be repaired; left untouched.")"; return
  fi
  while IFS= read -r l; do
    case "$l" in
      REPARADO) if [ "$SIMULAR" = 1 ]; then haria "$(T "Claude Desktop: su configuración está rota (JSON incompleto); la repararía." "Claude Desktop: its settings are broken (incomplete JSON); would repair them.")"
                else aviso "$(T "Claude Desktop: su configuración estaba rota (JSON incompleto); reparada (copia en $cfg$SUFIJO)." "Claude Desktop: its settings were broken (incomplete JSON); repaired (backup in $cfg$SUFIJO).")"; fi ;;
      QUITADO\ *) [ "$SIMULAR" = 1 ] && haria "Claude Desktop: - ${l#QUITADO }" || ok "Claude Desktop: $(T "quitado el servidor viejo" "removed the old server") ${l#QUITADO }" ;;
      PUESTO\ *) [ "$SIMULAR" = 1 ] && haria "Claude Desktop: ${l#PUESTO }" || ok "Claude Desktop: $(T "servidor" "server") ${l#PUESTO }" ;;
      IGUAL\ *) info "Claude Desktop: ${l#IGUAL } $(T "ya estaba bien" "already correct")" ;;
    esac
  done <<< "$salida"
  # «claude» también es Claude Code: no se mira si la app está abierta, se avisa siempre que cambie algo.
  if [ "$SIMULAR" = 0 ] && printf '%s\n' "$salida" | grep -qE '^(PUESTO|QUITADO|REPARADO)'; then
    nota "$(T "Claude Desktop: si estaba abierto, ciérralo del todo y vuelve a abrirlo para que vea los servidores." "Claude Desktop: if it was open, quit it completely and reopen it so it sees the servers.")"
  fi
}

configurar_claude_code() {
  local claude k
  claude=$(command -v claude || true); [ -z "$claude" ] && [ -x "$HOME/.local/bin/claude" ] && claude="$HOME/.local/bin/claude"
  [ -z "$claude" ] && { info "$(T "Claude Code: no está instalado." "Claude Code: not installed.")"; return; }
  for k in "${!SERVIDORES[@]}"; do
    if [ "$SIMULAR" = 1 ]; then haria "claude mcp add --scope user $k -- node ${SERVIDORES[$k]}"; continue; fi
    "$claude" mcp remove --scope user "$k" >/dev/null 2>&1
    if "$claude" mcp add --scope user "$k" -- node "${SERVIDORES[$k]}" >/dev/null 2>&1; then ok "Claude Code: $(T "servidor" "server") $k"
    else aviso "$(T "Claude Code: no pude registrar $k. A mano:" "Claude Code: could not register $k. By hand:") claude mcp add --scope user $k -- node ${SERVIDORES[$k]}"; fi
  done
}

configurar_codex() {
  local f="$HOME/.codex/config.toml" k tmp
  [ -d "$HOME/.codex" ] || { info "$(T "Codex: no está instalado." "Codex: not installed.")"; return; }
  if [ "$SIMULAR" = 1 ]; then haria "Codex: ${!SERVIDORES[*]} (config.toml)"; return; fi
  copia "$f"; tmp=$(mktemp)
  # Quita las secciones [mcp_servers.<k>] y [mcp_servers.<k>.*] de antes y añade las nuevas.
  awk -v nombres="${!SERVIDORES[*]}" 'BEGIN{n=split(nombres,a," ")}
    /^[[:space:]]*\[/{salta=0; for(i=1;i<=n;i++){ if($0 ~ "^[[:space:]]*\\[mcp_servers\\." a[i] "(\\.|\\])") salta=1 } }
    !salta{print}' "$f" 2>/dev/null | sed -e :a -e '/^\n*$/{$d;N;ba' -e '}' > "$tmp"
  for k in "${!SERVIDORES[@]}"; do printf '\n[mcp_servers.%s]\ncommand = "node"\nargs = ["%s"]\n' "$k" "${SERVIDORES[$k]}" >> "$tmp"; done
  mv "$tmp" "$f" && ok "Codex: ${!SERVIDORES[*]} (config.toml)"
}

if [ "$SIN_CONFIGURAR" = 0 ] && [ "${#SERVIDORES[@]}" -gt 0 ]; then
  titulo "$(T "Servidores MCP" "MCP servers")"
  for k in "${!SERVIDORES[@]}"; do [ -f "${SERVIDORES[$k]}" ] || [ "$SIMULAR" = 1 ] || aviso "$(T "Falta" "Missing") ${SERVIDORES[$k]}"; done
  configurar_claude_desktop
  configurar_claude_code
  [ "$SOLO_MCP" = 0 ] && configurar_codex
elif [ "$SOLO_MCP" = 1 ]; then
  aviso "$(T "No encuentro Siril ni SASpro: no hay ningún MCP que registrar." "Siril and SASpro not found: there is no MCP server to register.")"
fi

# --- 6. Cada programa / Each program --------------------------------------------------------------------------------

configurar_siril() {
  local dir ini puente="$REPO/siril/puente"
  if [ "$SIRIL_FLATPAK" = 1 ]; then dir="$HOME/.var/app/org.siril.Siril/config/siril"; else dir="$CONFIG_USR/siril"; fi
  ini=$(ls "$dir"/config.*.ini 2>/dev/null | sort -V | tail -1)
  if [ -z "$ini" ]; then
    aviso "$(T "Siril: no encuentro su configuración (¿no se ha abierto nunca?). Ábrelo una vez y repite, o en Preferencias > Scripts añade $puente." \
              "Siril: its settings were not found (never opened?). Open it once and run again, or add $puente in Preferences > Scripts.")"; return
  fi
  if [ "$SIMULAR" = 0 ] && pgrep -x siril >/dev/null 2>&1; then
    aviso "$(T "Siril está abierto y guarda su configuración al cerrarse. Ciérralo y repite, o añade $puente en Preferencias > Scripts." \
              "Siril is open and saves its settings on exit. Close it and run again, or add $puente in Preferences > Scripts.")"; return
  fi
  if grep -E '^[[:space:]]*script_path=' "$ini" | cut -d= -f2- | tr ';' '\n' | sed 's|/$||' | grep -qxF "$puente"; then
    info "$(T "Siril: $puente ya está en las carpetas de scripts." "Siril: $puente is already in the script folders.")"; return
  fi
  local t; t="$(T "Siril: añadido $puente a las carpetas de scripts" "Siril: added $puente to the script folders") ($(basename "$ini"))"
  [ "$SIMULAR" = 1 ] && { haria "$t"; return; }
  copia "$ini"
  # En [gui]: script_path=<lista separada por ;>; quita copias del puente que ya no existan (repo movido).
  P="$puente" awk '
    function limpia(lista,   n, a, i, s, r) { n = split(lista, a, ";"); r = "";
      for (i = 1; i <= n; i++) { s = a[i]; if (s == "") continue
        if (s ~ /siril\/puente\/?$/ && system("test -d \"" s "\"") != 0) continue; r = r s ";" } return r }
    /^[[:space:]]*\[.*\][[:space:]]*$/ { if (engui && !hecho) { print "script_path=" ENVIRON["P"] ";"; hecho = 1 }
      engui = ($0 ~ /^\[gui\]/); print; next }
    engui && /^[[:space:]]*script_path=/ && !hecho { sub(/^[[:space:]]*script_path=/, ""); print "script_path=" limpia($0) ENVIRON["P"] ";"; hecho = 1; next }
    { print }
    END { if (!hecho) { if (!engui) print "[gui]"; print "script_path=" ENVIRON["P"] ";" } }' "$ini" > "$ini.tmp" && mv "$ini.tmp" "$ini" && ok "$t"
}

# SETIASTROPILOT_REPO para SASpro abierto desde el menú del escritorio (environment.d) y desde una terminal (~/.profile).
poner_variable() {
  local n="$1" v="$2" ed="$CONFIG_USR/environment.d/astropilot.conf"
  if grep -qsxF "$n=$v" "$ed" && grep -qsxF "export $n=\"$v\"" "$HOME/.profile"; then info "$n = $v $(T "(ya estaba)" "(already set)")"; return; fi
  [ "$SIMULAR" = 1 ] && { haria "$(T "variable de usuario" "user variable") $n = $v"; return; }
  mkdir -p "$(dirname "$ed")"
  { grep -sv "^$n=" "$ed"; echo "$n=$v"; } > "$ed.tmp"; mv "$ed.tmp" "$ed"
  if ! grep -qs "^export $n=" "$HOME/.profile"; then copia "$HOME/.profile"; echo "export $n=\"$v\"" >> "$HOME/.profile"
  else sed -i "s|^export $n=.*|export $n=\"$v\"|" "$HOME/.profile"; fi
  ok "$(T "Variable de usuario" "User variable") $n = $v ($(T "vale tras volver a iniciar sesión" "takes effect after logging in again"))"
}

configurar_sas() {
  [ "$REPO" != "$HOME/astro-agente-repo" ] && poner_variable SETIASTROPILOT_REPO "$REPO"
  local n
  for n in SetiAstroPilot.py SetiAstroPilot_Chat.py; do
    if cmp -s "$REPO/sas/puente/$n" "$SAS_SCRIPTS/$n"; then info "$(T "SASpro: $n ya está al día." "SASpro: $n is up to date.")"; continue; fi
    [ "$SIMULAR" = 1 ] && { haria "$(T "SASpro: copiar" "SASpro: copy") $n -> $SAS_SCRIPTS"; continue; }
    mkdir -p "$SAS_SCRIPTS"; copia "$SAS_SCRIPTS/$n"
    cp "$REPO/sas/puente/$n" "$SAS_SCRIPTS/$n" && ok "$(T "SASpro: copiado $n a" "SASpro: copied $n to") $SAS_SCRIPTS"
  done
  info "$(T "En SASpro, Flujos de trabajo > Scripts > Reload Scripts: aparece AstroPilot > SetiAstroPilot." "In SASpro, Workflows > Scripts > Reload Scripts: AstroPilot > SetiAstroPilot appears.")"
}

if [ "$SIN_CONFIGURAR" = 0 ] && [ "$SOLO_MCP" = 0 ]; then
  [ -n "$SIRIL" ] && { titulo "Siril"; configurar_siril; }
  [ -n "$SAS" ] && { titulo "Seti Astro Suite Pro"; configurar_sas; }
  # Programas externos: en Linux se buscan en /opt, /usr/local, ~/Applications, ~/.local/bin, ~/bin y ~; si no los
  # encuentra, sus rutas van en ~/.sirilastropilot/config.json o ~/.setiastropilot/config.json.
  falta=""
  for p in GraXpert starnet2 rc-astro astap; do
    hay "$p" || hay "${p,,}" || ls -d /opt/"$p"* /opt/"${p,,}"* "$HOME"/Applications/"$p"* "$HOME"/"$p"* "$HOME"/"${p,,}"* >/dev/null 2>&1 || falta+=" $p"
  done
  [ -n "$falta" ] && nota "$(T "Programas externos que no veo (opcionales):$falta. Si los tienes en otra carpeta, pon su ruta en ~/.sirilastropilot/config.json, por ejemplo {\"graxpert\": \"/opt/GraXpert/GraXpert-linux\", \"starnet2\": \"/opt/starnet2/starnet2\"}." \
                               "External programs not seen (optional):$falta. If you have them elsewhere, put their path in ~/.sirilastropilot/config.json, e.g. {\"graxpert\": \"/opt/GraXpert/GraXpert-linux\", \"starnet2\": \"/opt/starnet2/starnet2\"}.")"
fi

# --- 7. Perfil / Profile --------------------------------------------------------------------------------------------

if [ "$SIN_CONFIGURAR" = 0 ] && [ "$SOLO_MCP" = 0 ] && [ ! -f "$REPO/guia/perfil.md" ] && [ -f "$REPO/guia/perfil-ejemplo.md" ]; then
  titulo "$(T "Perfil" "Profile")"
  t="$(T "Creado guia/perfil.md: rellénalo con tu equipo, tu cielo y tus rutas." "Created guia/perfil.md: fill it in with your equipment, sky and paths.")"
  if [ "$SIMULAR" = 1 ]; then haria "$t"; else cp "$REPO/guia/perfil-ejemplo.md" "$REPO/guia/perfil.md" && ok "$t"; fi
fi

# --- Resumen / Summary ----------------------------------------------------------------------------------------------

titulo "$(T "Resumen" "Summary")"
info "$(T "Repositorio" "Repository"): $REPO"
[ "$SIMULAR" = 1 ] && info "$(T "Simulación: no se ha cambiado nada." "Dry run: nothing has been changed.")"
for a in "${AVISOS[@]}"; do printf '  %s- %s%s\n' "$C_AV" "$a" "$C_0"; done
info "$(T "Para actualizar más adelante, vuelve a ejecutar este instalador." "To update later, run this installer again.")"
info "$(T "Las copias de los ficheros de configuración tocados terminan en $SUFIJO." "Backups of the config files touched end in $SUFIJO.")"
