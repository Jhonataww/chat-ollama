#!/usr/bin/env python3
"""Baixa o stable-diffusion.cpp (versão oficial com Vulkan) para criar imagens na placa de vídeo.

Chamado pelo iniciar.sh / iniciar.bat. Também dá para rodar à mão:
    python instalar_sdcpp.py            instala (se ainda não estiver) e lista as placas
    python instalar_sdcpp.py --placas   só lista as placas

- Versão fixa e conferida por SHA-256 (o arquivo só é usado se o hash bater).
- Fica fora do projeto: ~/.local/share/chat-ollama/sdcpp (Linux/macOS) ou %LOCALAPPDATA%\\chat-ollama\\sdcpp (Windows).
- Saída na última linha: "GPU=sim" se achou uma placa com Vulkan, "GPU=nao" se não achou.
  O iniciador usa isso para decidir se ainda precisa instalar o torch (reserva na CPU).
"""
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

VERSAO = "master-1294-d47b15f"
BASE = f"https://github.com/leejet/stable-diffusion.cpp/releases/download/{VERSAO}/"
ARQUIVOS = {   # (sistema, máquina) -> (arquivo, sha256)
    ("Linux", "x86_64"): ("sd-master-d47b15f-bin-Linux-Ubuntu-24.04-x86_64-vulkan.zip",
                          "cb07abfa7a1ac0a5a9a175c9c066a6d67b05cf2867a26502675adf7e710ae65b"),
    ("Windows", "AMD64"): ("sd-master-d47b15f-bin-win-vulkan-x64.zip",
                           "8a1ff2ffa8db3fd2890d8827f8dafb7d56f9c05959bada33bfbb93a27306f301"),
}


def pasta_base() -> Path:
    if os.environ.get("CHAT_OLLAMA_SDCPP"):
        return Path(os.environ["CHAT_OLLAMA_SDCPP"])
    if platform.system() == "Windows":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "chat-ollama" / "sdcpp"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "chat-ollama" / "sdcpp"


def pasta_versao() -> Path:
    return pasta_base() / VERSAO


def executavel(nome: str = "sd-server") -> Path:
    return pasta_versao() / (nome + (".exe" if platform.system() == "Windows" else ""))


def instalado() -> bool:
    return executavel("sd-server").exists() and executavel("sd-cli").exists()


def ambiente() -> dict:
    """Variáveis para rodar os executáveis (as bibliotecas .so ficam na mesma pasta)."""
    env = dict(os.environ)
    if platform.system() == "Linux":
        env["LD_LIBRARY_PATH"] = str(pasta_versao()) + os.pathsep + env.get("LD_LIBRARY_PATH", "")
    return env


def listar_placas() -> list:
    """[{'id': 'Vulkan1', 'indice': 1, 'nome': 'AMD Radeon 540X', 'integrada': False}, ...] (vazio se não houver)."""
    if not instalado():
        return []
    try:
        p = subprocess.run([str(executavel("sd-cli")), "--list-devices"], capture_output=True, text=True,
                           timeout=60, env=ambiente(), cwd=pasta_versao())
    except Exception:
        return []
    saida = p.stdout + "\n" + p.stderr
    integrada = {}
    for linha in saida.splitlines():   # ggml_vulkan: 0 = AMD Radeon Vega 10 ... | uma: 1 | ...
        if linha.startswith("ggml_vulkan:") and " = " in linha and "uma:" in linha:
            try:
                i = int(linha.split(":", 1)[1].split("=")[0].strip())
                integrada[i] = linha.split("uma:")[1].split("|")[0].strip() == "1"
            except ValueError:
                pass
    placas = []
    for linha in saida.splitlines():   # Vulkan0<TAB>AMD Radeon Vega 10 Graphics (RADV RAVEN)
        if linha.startswith("Vulkan") and "\t" in linha:
            ident, nome = linha.split("\t", 1)
            try:
                i = int(ident[len("Vulkan"):])
            except ValueError:
                continue
            placas.append({"id": ident, "indice": i, "nome": nome.strip(), "integrada": integrada.get(i, False)})
    return placas


def instalar() -> bool:
    chave = (platform.system(), platform.machine())
    if chave not in ARQUIVOS:
        print(f"  stable-diffusion.cpp: sem versão pronta para {chave[0]} {chave[1]}; as imagens ficam na CPU.")
        return False
    if instalado():
        return True
    nome, sha = ARQUIVOS[chave]
    print(f"  Baixando o stable-diffusion.cpp ({nome}, ~46 MB, só na primeira vez)...")
    destino = pasta_versao()
    with tempfile.TemporaryDirectory() as tmp:
        zip_ = Path(tmp) / nome
        with urllib.request.urlopen(BASE + nome, timeout=120) as r, open(zip_, "wb") as f:
            shutil.copyfileobj(r, f)
        h = hashlib.sha256(zip_.read_bytes()).hexdigest()
        if h != sha:
            print(f"  ERRO: o arquivo baixado não confere (sha256 {h[:12]}…). Nada foi instalado.")
            return False
        temp_dest = Path(tmp) / "x"
        with zipfile.ZipFile(zip_) as z:
            for item in z.infolist():   # não deixa o zip escrever fora da pasta
                alvo = (temp_dest / item.filename).resolve()
                if not alvo.is_relative_to(temp_dest.resolve()):
                    print("  ERRO: zip com caminho inválido. Nada foi instalado.")
                    return False
            z.extractall(temp_dest)
        raiz = temp_dest
        filhos = [c for c in temp_dest.iterdir()]
        if len(filhos) == 1 and filhos[0].is_dir():
            raiz = filhos[0]
        if destino.exists():
            shutil.rmtree(destino)
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(raiz, destino, symlinks=True)
    if platform.system() != "Windows":
        for n in ("sd-server", "sd-cli"):
            p = destino / n
            p.chmod(p.stat().st_mode | 0o111)
    print(f"  stable-diffusion.cpp instalado em {destino}")
    return True


def main():
    so_placas = "--placas" in sys.argv
    ok = instalado() if so_placas else instalar()
    placas = listar_placas() if ok else []
    for p in placas:
        print(f"  placa: {p['id']} = {p['nome']} ({'integrada' if p['integrada'] else 'dedicada'})")
    print("GPU=" + ("sim" if placas else "nao"))


if __name__ == "__main__":
    main()
