#!/usr/bin/env python3
"""Servidor local do chat-ollama.html.

Faz o que o navegador sozinho não consegue:
  1) entregar a página e a pasta tts/ (voz pingo-ptbr-edge, que roda no navegador);
  2) oferecer BUSCA NA INTERNET (DuckDuckGo via ddgs) e EXECUÇÃO DE COMANDOS de rede;
  3) MODO AGENTE (deepagents + LangChain) e TRANSCRIÇÃO DE VOZ (faster-whisper, tudo local);
  4) GERAR IMAGENS (SD Turbo): na placa de vídeo (stable-diffusion.cpp, Vulkan) ou na CPU (diffusers).

Uso: o jeito fácil é o ./iniciar.sh (Linux/macOS) ou iniciar.bat (Windows), que cria o
ambiente Python, instala as dependências (requirements.txt) e chama este arquivo. Direto:
    python chat-ollama-servidor.py
    python chat-ollama-servidor.py --permitir-comandos --porta 8000

Sem as bibliotecas opcionais, o que depende delas fica indisponível e o resto funciona:
sem ddgs = sem busca; sem deepagents = sem modo agente; sem faster-whisper = sem 🎤;
sem stable-diffusion.cpp e sem torch/diffusers = sem gerar imagens.

Segurança (mesmas travas do bot):
  - escuta SÓ em 127.0.0.1 (ninguém da rede alcança);
  - cada execução da página recebe um TOKEN aleatório; sem ele a API recusa;
  - confere os cabeçalhos Host e Origin (impede que outro site aberto no navegador use a API);
  - comandos: desligados por padrão (precisa de --permitir-comandos), só binários da
    allowlist, sem shell (shlex + lista), caracteres de encadeamento proibidos, com timeout.
"""
import argparse
import json
import secrets
import shlex
import subprocess
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:   # modo agente (deepagents + langchain). Sem as bibliotecas, o resto do chat continua funcionando.
    from chat_ollama_agente import GerenciadorAgente
    AGENTE_ERRO = ""
except Exception as e:  # ImportError ou erro de versão
    GerenciadorAgente = None
    AGENTE_ERRO = f"{type(e).__name__}: {e}"

try:   # gerar imagens (torch + diffusers). Opcional, como o agente.
    from chat_ollama_imagem import GeradorImagens, bibliotecas_ok as imagem_ok
except Exception:
    GeradorImagens = None
    imagem_ok = lambda: False  # noqa: E731

AQUI = Path(__file__).resolve().parent
HTML = AQUI / "chat-ollama.html"
PASTA_TTS = AQUI / "tts"
TIPOS = {".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8", ".wasm": "application/wasm",
         ".json": "application/json; charset=utf-8", ".tsv": "text/plain; charset=utf-8", ".md": "text/plain; charset=utf-8"}

# Transcrição (faster-whisper). O modelo é carregado na primeira gravação e fica na memória.
MODELOS_WHISPER = ("tiny", "base", "small", "medium", "large-v3-turbo")
WHISPER_PADRAO = "base"
MAX_AUDIO = 25 * 1024 * 1024
_whisper: dict = {}
_whisper_lock = threading.Lock()


def whisper_disponivel() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        return False


def wav_para_float(audio: bytes):
    """WAV PCM 16 bits, mono, 16 kHz -> numpy float32. Devolve None se não for esse formato.
    (Lemos com a biblioteca padrão: o PyAV 19 não é compatível com o faster-whisper 1.2.1.)"""
    import io
    import wave
    import numpy as np
    if audio[:4] != b"RIFF":
        return None
    with wave.open(io.BytesIO(audio)) as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2 or w.getframerate() != 16000:
            return None
        return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0


def transcrever(audio: bytes, modelo: str, idioma: str):
    """Devolve (ok, dados). Áudio em qualquer formato que o PyAV abra (webm/opus, ogg, wav, mp3)."""
    if not whisper_disponivel():
        return False, {"erro": "falta a biblioteca faster-whisper no Python que roda o servidor"}
    from faster_whisper import WhisperModel
    modelo = modelo if modelo in MODELOS_WHISPER else WHISPER_PADRAO
    inicio = time.time()
    with _whisper_lock:   # um por vez: na CPU, dois em paralelo só deixam os dois lentos
        if modelo not in _whisper:
            _whisper.clear()   # mantém só um modelo carregado (economiza RAM)
            _whisper[modelo] = WhisperModel(modelo, device="cpu", compute_type="int8")
        carga = time.time() - inicio
        pcm = wav_para_float(audio)   # a página manda WAV 16 kHz mono; outros formatos vão pelo PyAV
        if pcm is not None:
            segs, info = _whisper[modelo].transcribe(pcm, language=idioma or None, vad_filter=True, beam_size=1)
            texto = " ".join(s.text.strip() for s in segs).strip()
        else:
            with tempfile.NamedTemporaryFile(suffix=".audio") as f:
                f.write(audio); f.flush()
                segs, info = _whisper[modelo].transcribe(f.name, language=idioma or None, vad_filter=True, beam_size=1)
                texto = " ".join(s.text.strip() for s in segs).strip()
    return True, {"text": texto, "lang": info.language, "dur": round(info.duration, 1),
                  "secs": round(time.time() - inicio, 1), "load": round(carga, 1), "model": modelo}

FERRAMENTAS_PERMITIDAS = {"nmap", "dig", "whois", "ping", "traceroute", "host", "nslookup", "curl"}
CARACTERES_PROIBIDOS = set(";|&`$><\n\\")
TIMEOUT_COMANDO = 60       # segundos até matar o processo
MAX_SAIDA_COMANDO = 6000   # caracteres devolvidos (protege o contexto do modelo)

TOKEN = secrets.token_urlsafe(24)
PORTA = 8000
PERMITIR_COMANDOS = False
AGENTE = None   # GerenciadorAgente, criado no main()
IMAGENS = None  # GeradorImagens, criado no main()
PASTA_IMAGENS = AQUI / "imagens"
MAX_CORPO = 2_000_000          # JSON comum
MAX_CORPO_IMAGEM = 15_000_000  # pedido de imagem → imagem (a foto vai junto, em base64)


def ddgs_disponivel() -> bool:
    try:
        import ddgs  # noqa: F401
        return True
    except ImportError:
        return False


def buscar_web(query: str, max_resultados: int, max_chars: int, regiao: str, timeout: int):
    """Devolve (ok, texto). Corpo de cada resultado é truncado em max_chars."""
    try:
        from ddgs import DDGS
    except ImportError:
        return False, "a biblioteca `ddgs` não está instalada neste Python. Rode: pip install ddgs"
    try:
        with DDGS(timeout=timeout) as d:
            resultados = d.text(query, region=regiao, max_results=max_resultados)
    except Exception as e:  # rate limit, timeout, "No results found"...
        return False, f"{type(e).__name__}: {e}"
    if not resultados:
        return False, "nenhum resultado encontrado"
    linhas = []
    for i, r in enumerate(resultados, 1):
        titulo = (r.get("title") or "").strip()
        corpo = (r.get("body") or "").strip()
        if len(corpo) > max_chars:
            corpo = corpo[:max_chars].rstrip() + "…"
        link = (r.get("href") or "").strip()
        linhas.append(f"{i}. {titulo}\n{corpo}\n{link}")
    return True, "\n\n".join(linhas)


def executar_comando(linha: str):
    """Roda UM comando de uma ferramenta permitida. Devolve (ok, texto)."""
    if not PERMITIR_COMANDOS:
        return False, "execução de comandos desativada no servidor (inicie com --permitir-comandos)"
    if any(c in CARACTERES_PROIBIDOS for c in linha):
        return False, "recusado: contém caracteres de shell perigosos (; | & ` $ > < \\)"
    try:
        partes = shlex.split(linha)
    except ValueError as e:
        return False, f"não consegui interpretar o comando: {e}"
    if not partes:
        return False, "comando vazio"
    if partes[0] not in FERRAMENTAS_PERMITIDAS:
        return False, f"'{partes[0]}' não está na lista permitida. Permitidas: {', '.join(sorted(FERRAMENTAS_PERMITIDAS))}"
    try:
        proc = subprocess.run(partes, capture_output=True, text=True, timeout=TIMEOUT_COMANDO)
    except subprocess.TimeoutExpired:
        return False, f"estourou o tempo limite ({TIMEOUT_COMANDO}s)"
    except FileNotFoundError:
        return False, f"'{partes[0]}' não está instalado nesta máquina"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"
    saida = ((proc.stdout or "") + (proc.stderr or "")).strip() or "(sem saída)"
    if len(saida) > MAX_SAIDA_COMANDO:
        saida = saida[:MAX_SAIDA_COMANDO] + "\n...(saída cortada)"
    return True, f"$ {linha}\n(exit code: {proc.returncode})\n\n{saida}"


class Handler(BaseHTTPRequestHandler):
    server_version = "ChatOllama/1.0"

    def log_message(self, fmt, *args):  # log curto, sem poluir
        print("  ", fmt % args)

    # ---- helpers ----
    def _origem_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        if host not in ("localhost", "127.0.0.1"):
            return False  # protege contra DNS rebinding
        origin = self.headers.get("Origin")
        if origin and origin not in (f"http://localhost:{PORTA}", f"http://127.0.0.1:{PORTA}"):
            return False  # outro site tentando usar a API
        return True

    def _json(self, codigo: int, obj) -> None:
        corpo = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def _stream(self, eventos) -> None:
        """Envia eventos como NDJSON (uma linha JSON por evento), aos poucos."""
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            for ev in eventos:
                self.wfile.write((json.dumps(ev, ensure_ascii=False) + "\n").encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            return   # a página cancelou (botão parar)
        except Exception as e:
            try:
                self.wfile.write((json.dumps({"type": "error", "message": f"{type(e).__name__}: {e}"}, ensure_ascii=False) + "\n").encode("utf-8"))
            except Exception:
                pass
        finally:
            if hasattr(eventos, "close"):
                eventos.close()

    def _rota_agente(self, dados: dict) -> None:
        if AGENTE is None:
            return self._json(200, {"ok": False, "erro": f"modo agente indisponível: {AGENTE_ERRO}"})
        params = dados.get("params") or {}
        thread = str(dados.get("thread", ""))[:100]
        if self.path == "/api/agent/chat":
            historico = dados.get("history") or []
            return self._stream(AGENTE.conversar(thread, str(dados.get("message", ""))[:20000], historico[-200:], params))
        if self.path == "/api/agent/resume":
            return self._stream(AGENTE.continuar(thread, list(dados.get("decisions") or []), params))
        if self.path == "/api/agent/reset":
            AGENTE.esquecer_conversa(thread)
            return self._json(200, {"ok": True})
        if self.path == "/api/agent/skills":
            return self._json(200, {"ok": True, "skills": AGENTE.listar_skills()})
        if self.path == "/api/agent/skill":
            acao, nome = dados.get("acao"), str(dados.get("nome", ""))
            try:
                if acao == "ler":
                    return self._json(200, {"ok": True, "conteudo": AGENTE.ler_skill(nome)})
                if acao == "salvar":
                    return self._json(200, {"ok": True, "nome": AGENTE.gravar_skill_bruta(nome, str(dados.get("conteudo", "")))})
                if acao == "apagar":
                    return self._json(200, {"ok": AGENTE.apagar_skill(nome)})
            except Exception as e:
                return self._json(200, {"ok": False, "erro": str(e)})
            return self._json(400, {"erro": "ação inválida"})
        if self.path == "/api/agent/memoria":
            if dados.get("acao") == "salvar":
                AGENTE.gravar_memoria(str(dados.get("conteudo", "")))
                return self._json(200, {"ok": True})
            return self._json(200, {"ok": True, "conteudo": AGENTE.ler_memoria()})
        return self._json(404, {"erro": "não encontrado"})

    def _autorizado(self) -> bool:
        return self._origem_ok() and secrets.compare_digest(self.headers.get("X-Token", ""), TOKEN)

    # ---- rotas ----
    def do_GET(self):
        caminho = self.path.split("?")[0]
        if caminho in ("/", "/chat-ollama.html"):
            if not self._origem_ok():
                return self._json(403, {"erro": "origem não permitida"})
            if not HTML.exists():
                return self._json(404, {"erro": f"não achei {HTML.name} ao lado do servidor"})
            corpo = HTML.read_text(encoding="utf-8").replace("__TOKEN__", TOKEN).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(corpo)
        elif caminho.startswith("/tts/"):
            if not self._origem_ok():
                return self._json(403, {"erro": "origem não permitida"})
            alvo = (PASTA_TTS / caminho[len("/tts/"):]).resolve()
            if not alvo.is_relative_to(PASTA_TTS.resolve()) or not alvo.is_file() or alvo.suffix not in TIPOS:
                return self._json(404, {"erro": "não encontrado"})
            corpo = alvo.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", TIPOS[alvo.suffix])
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "max-age=3600")
            self.end_headers()
            self.wfile.write(corpo)
        elif caminho.startswith("/imagens/"):
            if not self._origem_ok():
                return self._json(403, {"erro": "origem não permitida"})
            alvo = (PASTA_IMAGENS / caminho[len("/imagens/"):]).resolve()
            if not alvo.is_relative_to(PASTA_IMAGENS.resolve()) or not alvo.is_file() or alvo.suffix != ".png":
                return self._json(404, {"erro": "não encontrado"})
            corpo = alvo.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "max-age=86400")
            self.end_headers()
            self.wfile.write(corpo)
        elif caminho == "/api/status":
            if not self._autorizado():
                return self._json(403, {"erro": "não autorizado"})
            self._json(200, {
                "search": ddgs_disponivel(),
                "shell": PERMITIR_COMANDOS,
                "tools": sorted(FERRAMENTAS_PERMITIDAS),
                "agent": AGENTE is not None,
                "agentError": AGENTE_ERRO,
                "agentDir": str(AGENTE.pasta) if AGENTE else "",
                "tts": (PASTA_TTS / "assets" / "pingo_edge.wasm").exists(),
                "stt": whisper_disponivel(),
                "sttModels": list(MODELOS_WHISPER),
                "sttLoaded": list(_whisper),
                "image": IMAGENS is not None,
                "imageModel": IMAGENS.modelo if IMAGENS else "",
                "imageReady": bool(IMAGENS and IMAGENS.baixado()),
                "imageLoaded": bool(IMAGENS and IMAGENS.carregado()),
                "imageDevices": IMAGENS.opcoes() if IMAGENS else [],
                "imageAuto": IMAGENS.nome_motor(IMAGENS.escolher("auto")) if IMAGENS else "",
            })
        else:
            self._json(404, {"erro": "não encontrado"})

    def do_POST(self):
        if not self._autorizado():
            return self._json(403, {"erro": "não autorizado"})
        if self.path.startswith("/api/stt"):
            tamanho = int(self.headers.get("Content-Length") or 0)
            if not 0 < tamanho <= MAX_AUDIO:
                return self._json(413, {"ok": False, "erro": "áudio vazio ou maior que 25 MB"})
            audio = self.rfile.read(tamanho)
            q = parse_qs(urlparse(self.path).query)
            try:
                ok, dados = transcrever(audio, q.get("model", [WHISPER_PADRAO])[0], q.get("lang", ["pt"])[0][:5])
            except Exception as e:
                ok, dados = False, {"erro": f"{type(e).__name__}: {e}"}
            return self._json(200, {"ok": ok, **dados})
        try:
            tamanho = int(self.headers.get("Content-Length") or 0)
            limite = MAX_CORPO_IMAGEM if self.path == "/api/image" else MAX_CORPO
            if tamanho > limite:
                return self._json(413, {"ok": False, "erro": "pedido grande demais"})
            dados = json.loads(self.rfile.read(tamanho) or b"{}")
        except Exception:
            return self._json(400, {"erro": "JSON inválido"})

        if self.path.startswith("/api/agent/"):
            return self._rota_agente(dados)
        if self.path == "/api/image":
            if IMAGENS is None:
                return self._json(200, {"ok": False, "erro": "gerar imagens indisponível: falta torch/diffusers (rode o iniciar.sh / iniciar.bat)"})
            prompt = str(dados.get("prompt", "")).strip()[:1000]
            if not prompt:
                return self._json(200, {"ok": False, "erro": "descreva a imagem"})
            return self._stream(IMAGENS.gerar(
                prompt, passos=int(dados.get("steps", 1) or 1),
                largura=int(dados.get("width", 512) or 512), altura=int(dados.get("height", 512) or 512),
                semente=dados.get("seed"), imagem_b64=str(dados.get("image", "") or ""), forca=float(dados.get("strength", 0.6) or 0.6),
                qualidade_max=bool(dados.get("hq")), dispositivo=str(dados.get("device", "auto"))[:20]))
        if self.path == "/api/search":
            query = str(dados.get("query", "")).strip()[:300]
            if not query:
                return self._json(200, {"ok": False, "text": "busca vazia"})
            ok, texto = buscar_web(
                query,
                max(1, min(int(dados.get("max", 5)), 10)),
                max(50, min(int(dados.get("chars", 220)), 2000)),
                str(dados.get("region", "br-pt"))[:10],
                max(3, min(int(dados.get("timeout", 15)), 60)),
            )
            self._json(200, {"ok": ok, "text": texto})
        elif self.path == "/api/exec":
            ok, texto = executar_comando(str(dados.get("line", "")).strip()[:500])
            self._json(200, {"ok": ok, "text": texto})
        else:
            self._json(404, {"erro": "não encontrado"})


def main():
    global PORTA, PERMITIR_COMANDOS, AGENTE, AGENTE_ERRO, IMAGENS, PASTA_IMAGENS
    ap = argparse.ArgumentParser(description="Servidor local do chat-ollama.html")
    ap.add_argument("--porta", type=int, default=8000)
    ap.add_argument("--permitir-comandos", action="store_true",
                    help="libera a execução de comandos de rede (nmap, dig, ping...)")
    ap.add_argument("--pasta-agente", default=str(AQUI / "agente"),
                    help="pasta do modo agente (skills, memória e arquivos). Padrão: ./agente")
    ap.add_argument("--ollama", default="http://localhost:11434", help="endereço do Ollama para o modo agente")
    ap.add_argument("--pasta-imagens", default=str(AQUI / "imagens"), help="onde salvar as imagens geradas. Padrão: ./imagens")
    ap.add_argument("--modelo-imagem", default="stabilityai/sd-turbo", help="modelo do Hugging Face para gerar imagens")
    args = ap.parse_args()
    PORTA = args.porta
    PERMITIR_COMANDOS = args.permitir_comandos
    if GerenciadorAgente is not None:
        try:
            AGENTE = GerenciadorAgente(Path(args.pasta_agente), args.ollama, buscar_web, executar_comando,
                                       lambda: PERMITIR_COMANDOS)
        except Exception as e:
            AGENTE_ERRO = f"{type(e).__name__}: {e}"

    PASTA_IMAGENS = Path(args.pasta_imagens)
    if GeradorImagens is not None and imagem_ok():
        IMAGENS = GeradorImagens(PASTA_IMAGENS, args.modelo_imagem)

    import signal
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))   # kill = Ctrl+C (fecha o sd-server)
    srv = ThreadingHTTPServer(("127.0.0.1", PORTA), Handler)
    print(f"Chat Ollama: http://localhost:{PORTA}/chat-ollama.html")
    print(f"  busca na internet : {'pronta' if ddgs_disponivel() else 'INDISPONÍVEL (falta a biblioteca ddgs)'}")
    print(f"  executar comandos : {'LIBERADO' if PERMITIR_COMANDOS else 'desativado (use --permitir-comandos)'}")
    print(f"  modo agente       : {('pronto — pasta ' + str(AGENTE.pasta)) if AGENTE else 'INDISPONÍVEL (' + AGENTE_ERRO + ')'}")
    print(f"  voz (🔊 pingo)     : {'pronta' if (PASTA_TTS / 'assets' / 'pingo_edge.wasm').exists() else 'INDISPONÍVEL (falta a pasta tts/ ao lado do servidor)'}")
    print(f"  transcrição (🎤)   : {'pronta (faster-whisper; modelo carrega na 1ª gravação)' if whisper_disponivel() else 'INDISPONÍVEL (falta faster-whisper)'}")
    if IMAGENS:
        print(f"  gerar imagens (🎨) : pronto, na {IMAGENS.nome_motor(IMAGENS.escolher('auto'))} "
              f"({'modelo já baixado' if IMAGENS.baixado() else 'baixa ~2,5 GB na 1ª imagem'})")
    else:
        print("  gerar imagens (🎨) : INDISPONÍVEL (rode o iniciar.sh sem --minimo nem --sem-imagem)")
    print("  Ctrl+C para parar.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrado.")


if __name__ == "__main__":
    main()
