#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
#  chat-ollama: inicia o projeto (Linux e macOS)
#
#  Uso:   ./iniciar.sh                       chat completo (agente, voz, microfone, imagens)
#         ./iniciar.sh --minimo              só chat + internet (instalação leve)
#         ./iniciar.sh --sem-imagem          tudo, menos o gerador de imagens (~1,2 GB a menos)
#         ./iniciar.sh --porta 8010          outra porta
#         ./iniciar.sh --permitir-comandos   libera nmap/dig/ping... (com aprovação)
#         ./iniciar.sh --atualizar           atualiza as bibliotecas Python
#         ./iniciar.sh --sem-navegador       não abre o navegador sozinho
#
#  Na primeira vez ele cria um ambiente Python separado (venv) e instala as
#  dependências do requirements.txt. Nas próximas, só confere e já abre.
#  Para trocar onde o venv fica:  CHAT_OLLAMA_VENV=/outro/lugar ./iniciar.sh
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

PASTA="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="${CHAT_OLLAMA_VENV:-${XDG_DATA_HOME:-$HOME/.local/share}/chat-ollama/venv}"
OLLAMA_URL="${OLLAMA_HOST_URL:-http://localhost:11434}"
REQ="$PASTA/requirements.txt"
PORTA=8000
ABRIR=1
ATUALIZAR=0
IMAGEM=1
ARGS=()

verde() { printf '\033[32m%s\033[0m\n' "$*"; }
amarelo() { printf '\033[33m%s\033[0m\n' "$*"; }
vermelho() { printf '\033[31m%s\033[0m\n' "$*" >&2; }
passo() { printf '\033[1m▸ %s\033[0m\n' "$*"; }

while [ $# -gt 0 ]; do
  case "$1" in
    --minimo) REQ="$PASTA/requirements-minimo.txt"; IMAGEM=0 ;;
    --sem-imagem) IMAGEM=0 ;;
    --atualizar) ATUALIZAR=1 ;;
    --sem-navegador) ABRIR=0 ;;
    --porta) PORTA="${2:?informe o número da porta}"; ARGS+=("--porta" "$2"); shift ;;
    --porta=*) PORTA="${1#*=}"; ARGS+=("$1") ;;
    -h|--help) sed -n '3,15p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) ARGS+=("$1") ;;
  esac
  shift
done

echo
verde "chat-ollama — chat local com Ollama"
echo

# 1) Python 3.10+
passo "Conferindo o Python"
PY=""
for c in python3 python; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
  vermelho "Preciso do Python 3.10 ou mais novo."
  echo "  Ubuntu/Debian: sudo apt install python3 python3-venv"
  echo "  Fedora:        sudo dnf install python3"
  echo "  macOS:         brew install python"
  exit 1
fi
echo "  $("$PY" --version)"

# 2) Ollama
passo "Conferindo o Ollama"
if ! command -v ollama >/dev/null 2>&1 && ! curl -fs "$OLLAMA_URL/api/tags" >/dev/null 2>&1; then
  vermelho "O Ollama não está instalado."
  echo "  Instale com:  curl -fsSL https://ollama.com/install.sh | sh"
  echo "  (ou baixe em https://ollama.com/download) e rode este script de novo."
  exit 1
fi
if ! curl -fs "$OLLAMA_URL/api/tags" >/dev/null 2>&1; then
  amarelo "  O Ollama não está rodando. Iniciando 'ollama serve' em segundo plano..."
  (ollama serve >/dev/null 2>&1 &)
  for _ in $(seq 1 20); do curl -fs "$OLLAMA_URL/api/tags" >/dev/null 2>&1 && break; sleep 0.5; done
fi
if ! curl -fs "$OLLAMA_URL/api/tags" >/dev/null 2>&1; then
  vermelho "Não consegui falar com o Ollama em $OLLAMA_URL. Rode 'ollama serve' em outro terminal e tente de novo."
  exit 1
fi
MODELOS="$(curl -fs "$OLLAMA_URL/api/tags" | "$PY" -c 'import json,sys; print(" ".join(m["name"] for m in json.load(sys.stdin).get("models", [])))')"
if [ -z "$MODELOS" ]; then
  amarelo "  Nenhum modelo instalado no Ollama."
  echo "  Recomendado para começar:  ollama pull gemma4:e4b   (6,6 GB, bom em português)"
  echo "  Mais leve e rápido:        ollama pull gemma4:e2b"
  if [ -t 0 ]; then
    read -r -p "  Baixar o gemma4:e4b agora? [s/N] " r
    case "$r" in [sS]*) ollama pull gemma4:e4b ;; esac
  fi
else
  echo "  Modelos: $MODELOS"
fi

# 3) Ambiente Python (venv) e dependências
passo "Preparando o ambiente Python"
VPY="$VENV/bin/python"
if [ ! -x "$VPY" ]; then
  echo "  Criando o venv em $VENV (só na primeira vez)"
  mkdir -p "$(dirname "$VENV")"
  if ! "$PY" -m venv "$VENV"; then
    vermelho "Não consegui criar o venv."
    echo "  Ubuntu/Debian: sudo apt install python3-venv   e rode de novo."
    exit 1
  fi
fi
CARIMBO="$VENV/.chat-ollama-$(basename "$REQ").sha"
HASH="$("$VPY" -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$REQ")"
if [ "$ATUALIZAR" = 1 ] || [ ! -f "$CARIMBO" ] || [ "$(cat "$CARIMBO")" != "$HASH" ]; then
  echo "  Instalando dependências de $(basename "$REQ") (a primeira vez demora alguns minutos)..."
  "$VPY" -m pip install --upgrade pip -q
  if [ "$ATUALIZAR" = 1 ]; then "$VPY" -m pip install --upgrade -r "$REQ"; else "$VPY" -m pip install -r "$REQ"; fi
  echo "$HASH" > "$CARIMBO"
else
  echo "  Dependências já instaladas ($VENV)"
fi

# 3b) Gerador de imagens (torch só CPU + diffusers). Se falhar, o resto do chat funciona igual.
if [ "$IMAGEM" = 1 ]; then
  REQ_IMG="$PASTA/requirements-imagem.txt"
  CARIMBO_IMG="$VENV/.chat-ollama-imagem.sha"
  HASH_IMG="$("$VPY" -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$REQ_IMG")"
  if [ "$ATUALIZAR" = 1 ] || [ ! -f "$CARIMBO_IMG" ] || [ "$(cat "$CARIMBO_IMG")" != "$HASH_IMG" ]; then
    echo "  Instalando o gerador de imagens (torch + diffusers, ~1,2 GB; só na primeira vez)..."
    ok=1
    if ! "$VPY" -c 'import torch' >/dev/null 2>&1; then
      if [ "$(uname -s)" = Linux ]; then   # versão só CPU: ~200 MB em vez de ~3 GB da versão com CUDA
        "$VPY" -m pip install torch --index-url https://download.pytorch.org/whl/cpu || ok=0
      else
        "$VPY" -m pip install torch || ok=0
      fi
    fi
    [ "$ok" = 1 ] && { "$VPY" -m pip install -r "$REQ_IMG" || ok=0; }
    if [ "$ok" = 1 ]; then echo "$HASH_IMG" > "$CARIMBO_IMG"
    else amarelo "  Não consegui instalar o gerador de imagens. O chat funciona sem ele (tente de novo com --atualizar)."; fi
  fi
fi

# 4) Abrir o navegador quando o servidor responder
URL="http://localhost:$PORTA/chat-ollama.html"
if [ "$ABRIR" = 1 ]; then
  (
    for _ in $(seq 1 40); do curl -fs -o /dev/null "http://localhost:$PORTA/" 2>/dev/null && break; sleep 0.5; done
    if command -v xdg-open >/dev/null 2>&1; then xdg-open "$URL" >/dev/null 2>&1
    elif command -v open >/dev/null 2>&1; then open "$URL"
    fi
  ) &
fi

# 5) Servidor (fica neste terminal; Ctrl+C para parar)
passo "Iniciando o servidor"
cd "$PASTA"
exec "$VPY" "$PASTA/chat-ollama-servidor.py" ${ARGS[@]+"${ARGS[@]}"}
