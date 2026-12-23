"""Geração de imagens local para o chat-ollama (SD Turbo).

Dois motores, escolhidos sozinhos:
  1) PLACA DE VÍDEO: stable-diffusion.cpp (sd-server, Vulkan), instalado pelo iniciar.sh / iniciar.bat
     com o instalar_sdcpp.py. Prefere a placa dedicada; se não houver, a integrada.
  2) CPU (reserva): diffusers + torch. Usado quando não há placa com Vulkan, ou se a placa falhar.

Medido num Ryzen 7 3700U + Radeon RX 540X (2 GB) + Vega 10, imagem 512×512 com 1 passo:
  RX 540X ~4 s · Vega 10 ~6–7 s · CPU (diffusers + TAESD) ~12 s.

- Texto → imagem: 1 a 4 passos.
- Imagem → imagem: recebe uma foto e cria uma versão nova (outro estilo), mantendo composição e cores.

O modelo (~2,5 GB) é baixado do Hugging Face na primeira imagem e fica no cache (~/.cache/huggingface).
Os dois motores usam os MESMOS arquivos. Tudo roda nesta máquina (só o download do modelo usa a internet).
"""
import atexit
import base64
import gc
import io
import json
import os
import queue
import secrets
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import instalar_sdcpp as sdcpp

MODELO_PADRAO = "stabilityai/sd-turbo"
VAE_RAPIDO = "madebyollin/taesd"   # decodificador mini (~10 MB): na CPU, 25 s → ~1 s por imagem, quase a mesma qualidade
ARQUIVOS = ["model_index.json", "*/*.json", "*/*.txt", "*/*.fp16.safetensors"]   # só os pesos fp16 (metade do tamanho)
TAMANHO_APROX = 2.6e9      # usado se não der para perguntar o tamanho ao Hugging Face
MAX_LADO = 768             # maior lado aceito (mais que isso fica lento demais)
OCIOSO_S = 600             # depois disso sem uso, o modelo sai da memória (RAM e placa)


def diffusers_ok() -> bool:
    try:
        import diffusers  # noqa: F401
        import torch  # noqa: F401
        return True
    except ImportError:
        return False


def hub_ok() -> bool:
    try:
        import huggingface_hub  # noqa: F401
        return True
    except ImportError:
        return False


def bibliotecas_ok() -> bool:
    """Há algum motor? (placa com sd.cpp ou CPU com diffusers) e como baixar o modelo."""
    return hub_ok() and (sdcpp.instalado() or diffusers_ok())


def _tamanho_pasta(p: Path) -> int:
    """Bytes dos arquivos de verdade (links não contam duas vezes)."""
    total = 0
    for raiz, _, nomes in os.walk(p):
        for n in nomes:
            caminho = os.path.join(raiz, n)
            try:
                if not os.path.islink(caminho):
                    total += os.lstat(caminho).st_size
            except OSError:
                pass
    return total


def _gb(b: float) -> str:
    return f"{b / 1e9:.1f}".replace(".", ",") + " GB"


def _medidas(largura, altura) -> tuple:
    m = lambda v: max(256, min(int(v) // 8 * 8, MAX_LADO))  # noqa: E731
    return m(largura), m(altura)


def _porta_livre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ───────────────────────── motor 1: placa de vídeo (stable-diffusion.cpp) ─────────────────────────
class MotorPlaca:
    """Mantém um sd-server rodando (só em 127.0.0.1, com chave) e fala com ele pela API estilo Automatic1111."""

    def __init__(self):
        self.proc = None
        self.porta = 0
        self.chave = ""
        self.config = None          # (índice da placa, qualidade máxima)
        self.log = None

    def parar(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None
        self.config = None

    def rodando(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def _pedir(self, caminho: str, corpo=None, timeout=600):
        req = urllib.request.Request(f"http://127.0.0.1:{self.porta}{caminho}",
                                     json.dumps(corpo).encode() if corpo is not None else None,
                                     {"Content-Type": "application/json", "X-Api-Key": self.chave})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)

    def iniciar(self, indice: int, qualidade_max: bool, pasta_modelo: Path, taesd: Path, cache_hf: Path):
        if self.rodando() and self.config == (indice, qualidade_max):
            return
        self.parar()
        self.porta, self.chave = _porta_livre(), secrets.token_urlsafe(24)
        saida = sdcpp.pasta_base() / "saida"
        saida.mkdir(parents=True, exist_ok=True)
        cmd = [str(sdcpp.executavel("sd-server")), "-m", str(pasta_modelo),
               "--model-dir", str(pasta_modelo), "--model-dir", str(cache_hf),
               "--listen-ip", "127.0.0.1", "--listen-port", str(self.porta), "--api-key", self.chave,
               "--output-dir", str(saida), "--weight-residency-ttl", str(OCIOSO_S), "--no-media-view"]
        if not qualidade_max:
            cmd += ["--taesd", str(taesd)]
        env = sdcpp.ambiente()
        env["GGML_VK_VISIBLE_DEVICES"] = str(indice)   # só a placa escolhida
        self.log = open(sdcpp.pasta_base() / "sd-server.log", "w", encoding="utf-8", errors="replace")
        self.proc = subprocess.Popen(cmd, stdout=self.log, stderr=subprocess.STDOUT, env=env, cwd=sdcpp.pasta_versao())
        self.config = (indice, qualidade_max)
        fim = time.time() + 90
        while time.time() < fim:
            if self.proc.poll() is not None:
                raise RuntimeError(f"o stable-diffusion.cpp fechou ao iniciar (veja {sdcpp.pasta_base() / 'sd-server.log'})")
            try:
                self._pedir("/sdapi/v1/sd-models", timeout=3)
                return
            except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
                time.sleep(0.5)
        self.parar()
        raise RuntimeError("o stable-diffusion.cpp não respondeu a tempo")

    def gerar(self, eventos: queue.Queue, prompt, passos, w, h, seed, imagem_b64, forca) -> bytes:
        corpo = {"prompt": prompt, "steps": passos, "cfg_scale": 1.0, "width": w, "height": h,
                 "seed": seed, "sampler_name": "euler_a", "batch_size": 1}
        rota = "/sdapi/v1/txt2img"
        if imagem_b64:
            rota = "/sdapi/v1/img2img"
            corpo.update({"init_images": [imagem_b64.split(",")[-1]], "denoising_strength": forca})
        res, erro = {}, {}

        def faz():
            try:
                res["r"] = self._pedir(rota, corpo)
            except Exception as e:  # noqa: BLE001
                erro["e"] = e
        t = threading.Thread(target=faz, daemon=True)
        t.start()
        while t.is_alive():
            t.join(0.8)
            try:
                p = self._pedir("/sdapi/v1/progress", timeout=2)
                frac = float(p.get("progress") or 0)
                if 0 < frac < 1:
                    eventos.put({"type": "progress", "step": max(1, round(frac * passos)), "total": passos, "frac": frac})
            except Exception:  # noqa: BLE001
                pass
        if "e" in erro:
            raise erro["e"]
        imgs = res["r"].get("images") or []
        if not imgs:
            raise RuntimeError("o stable-diffusion.cpp não devolveu imagem")
        return base64.b64decode(imgs[0])


# ───────────────────────── motor 2: CPU (diffusers + torch) ─────────────────────────
class MotorCPU:
    def __init__(self):
        self.t2i = self.i2i = self.vae_completo = self.vae_rapido = None

    def carregado(self) -> bool:
        return self.t2i is not None

    def descarregar(self):
        self.t2i = self.i2i = self.vae_completo = self.vae_rapido = None
        gc.collect()

    def carregar(self, local: str):
        import torch
        from diffusers import AutoencoderTiny, AutoPipelineForImage2Image, AutoPipelineForText2Image
        from diffusers.utils import logging as dlog
        dlog.set_verbosity_error()
        # threads: o padrão do torch (núcleos físicos) foi o mais rápido; o dobro só piorou.
        pipe = AutoPipelineForText2Image.from_pretrained(local, variant="fp16", dtype=torch.float32)
        pipe.set_progress_bar_config(disable=True)
        self.vae_completo = pipe.vae
        self.vae_rapido = AutoencoderTiny.from_pretrained(VAE_RAPIDO, dtype=torch.float32)
        self.t2i = pipe
        self.i2i = AutoPipelineForImage2Image.from_pipe(pipe)     # mesmos pesos (não dobra a memória)
        self.i2i.set_progress_bar_config(disable=True)

    def gerar(self, eventos: queue.Queue, prompt, passos, w, h, seed, imagem_b64, forca, qualidade_max) -> bytes:
        import torch
        from PIL import Image
        self.t2i.vae = self.i2i.vae = self.vae_completo if qualidade_max else self.vae_rapido
        gen = torch.Generator().manual_seed(seed)

        def ao_passo(pipe, i, t, kw):
            eventos.put({"type": "progress", "step": i + 1, "total": passos})
            return kw
        if imagem_b64:
            base = Image.open(io.BytesIO(base64.b64decode(imagem_b64.split(",")[-1]))).convert("RGB").resize((w, h))
            img = self.i2i(prompt=prompt, image=base, num_inference_steps=passos, strength=forca, guidance_scale=0.0,
                           generator=gen, callback_on_step_end=ao_passo).images[0]
        else:
            img = self.t2i(prompt=prompt, num_inference_steps=passos, guidance_scale=0.0, width=w, height=h,
                           generator=gen, callback_on_step_end=ao_passo).images[0]
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return buf.getvalue()


# ───────────────────────── o gerador que o servidor usa ─────────────────────────
class GeradorImagens:
    def __init__(self, pasta_saida: Path, modelo: str = MODELO_PADRAO):
        self.pasta = Path(pasta_saida)
        self.modelo = modelo
        self._lock = threading.Lock()
        self._ultimo_uso = 0.0
        self._local = None              # pasta do modelo no cache, depois de baixado
        self._taesd = None
        self.placas = sdcpp.listar_placas()
        self._falhou = set()            # placas que deram erro nesta execução (não tenta de novo)
        self.placa = MotorPlaca()
        self.cpu = MotorCPU() if diffusers_ok() else None
        self.ultimo_motor = ""
        atexit.register(self.placa.parar)
        threading.Thread(target=self._vigia, daemon=True).start()

    # ---- estado (para a página) ----
    def opcoes(self) -> list:
        ops = [{"id": "auto", "nome": "Automático"}]
        ops += [{"id": p["id"], "nome": p["nome"] + (" (integrada)" if p["integrada"] else " (dedicada)")} for p in self.placas]
        if self.cpu:
            ops.append({"id": "cpu", "nome": "CPU (mais lento)"})
        return ops

    def escolher(self, pedido: str) -> str:
        """'auto' → dedicada, depois integrada, depois CPU. Devolve o id ('Vulkan1', 'cpu'...)."""
        vivas = [p for p in self.placas if p["id"] not in self._falhou]
        if pedido and pedido != "auto":
            if pedido == "cpu" and self.cpu:
                return "cpu"
            if any(p["id"] == pedido for p in vivas):
                return pedido
        for p in sorted(vivas, key=lambda p: p["integrada"]):
            return p["id"]
        if self.cpu:
            return "cpu"
        raise RuntimeError("nenhum motor de imagens disponível (sem placa com Vulkan e sem torch/diffusers)")

    def nome_motor(self, ident: str) -> str:
        if ident == "cpu":
            return "CPU"
        return next((p["nome"].split(" (")[0] for p in self.placas if p["id"] == ident), ident)

    def baixado(self) -> bool:
        if self._local and self._taesd:
            return True
        try:
            from huggingface_hub import snapshot_download
            self._taesd = Path(snapshot_download(VAE_RAPIDO, local_files_only=True)) / "diffusion_pytorch_model.safetensors"
            self._local = snapshot_download(self.modelo, allow_patterns=ARQUIVOS, local_files_only=True)
            return True
        except Exception:  # noqa: BLE001
            return False

    def carregado(self) -> bool:
        return self.placa.rodando() or bool(self.cpu and self.cpu.carregado())

    def _vigia(self):
        """A CPU tira o modelo da memória depois de um tempo sem uso (o sd-server faz isso sozinho)."""
        while True:
            time.sleep(30)
            if self.cpu and self.cpu.carregado() and time.time() - self._ultimo_uso > OCIOSO_S and self._lock.acquire(blocking=False):
                try:
                    self.cpu.descarregar()
                    print("  [imagem] modelo da CPU descarregado da memória (sem uso)")
                finally:
                    self._lock.release()

    # ---- download ----
    def _baixar(self, eventos: queue.Queue):
        from fnmatch import fnmatch
        from huggingface_hub import snapshot_download
        try:
            from huggingface_hub import HfApi
            info = HfApi().model_info(self.modelo, files_metadata=True)
            total = sum(s.size or 0 for s in info.siblings if any(fnmatch(s.rfilename, p) for p in ARQUIVOS)) or TAMANHO_APROX
        except Exception:  # noqa: BLE001
            total = TAMANHO_APROX
        try:   # o cache inteiro: nas versões novas os arquivos ficam numa pasta comum (hub/blobs), não na do modelo
            from huggingface_hub.constants import HF_HUB_CACHE
            pasta_cache = Path(HF_HUB_CACHE)
        except Exception:  # noqa: BLE001
            pasta_cache = None
        antes = _tamanho_pasta(pasta_cache) if pasta_cache and pasta_cache.exists() else 0
        res, erro = {}, {}

        def baixa():
            try:
                res["t"] = Path(snapshot_download(VAE_RAPIDO)) / "diffusion_pytorch_model.safetensors"
                res["p"] = snapshot_download(self.modelo, allow_patterns=ARQUIVOS)
            except Exception as e:  # noqa: BLE001
                erro["e"] = e
        t = threading.Thread(target=baixa, daemon=True)
        t.start()
        while t.is_alive():
            feito = max((_tamanho_pasta(pasta_cache) - antes) if pasta_cache and pasta_cache.exists() else 0, 0)
            eventos.put({"type": "status", "text": f"Baixando o modelo de imagens (só na primeira vez): {_gb(feito)} de ~{_gb(total)}",
                         "progress": min(feito / total, 0.99)})
            t.join(1.5)
        if "e" in erro:
            raise RuntimeError(f"não consegui baixar o modelo {self.modelo}: {erro['e']}")
        self._local, self._taesd = res["p"], res["t"]

    def _pasta_sdcpp(self) -> Path:
        """O sd.cpp lê o formato diffusers, mas com os nomes sem '.fp16'. Monta uma pasta de links para os
        mesmos arquivos do cache (não duplica os 2,5 GB). No Windows sem permissão de link: link físico ou cópia."""
        destino = sdcpp.pasta_base() / ("modelo-" + self.modelo.replace("/", "--"))
        origem = Path(self._local)
        pares = [("model_index.json", "model_index.json")]
        for d in ("scheduler", "tokenizer", "text_encoder", "unet", "vae"):
            for f in (origem / d).iterdir():
                pares.append((f"{d}/{f.name}", f"{d}/{f.name.replace('.fp16.safetensors', '.safetensors')}"))
        for de, para in pares:
            alvo, fonte = destino / para, (origem / de).resolve()
            if alvo.exists() and alvo.resolve() == fonte:
                continue
            alvo.parent.mkdir(parents=True, exist_ok=True)
            if alvo.exists() or alvo.is_symlink():
                alvo.unlink()
            try:
                alvo.symlink_to(fonte)
            except OSError:
                try:
                    os.link(fonte, alvo)
                except OSError:
                    shutil.copy2(fonte, alvo)
        return destino

    # ---- geração (gerador de eventos NDJSON) ----
    def gerar(self, prompt: str, passos: int = 1, largura: int = 512, altura: int = 512, semente=None,
              imagem_b64: str = "", forca: float = 0.6, qualidade_max: bool = False, dispositivo: str = "auto"):
        eventos: queue.Queue = queue.Queue()
        FIM = object()

        def trabalho():
            try:
                with self._lock:   # um por vez: duas em paralelo só deixam as duas lentas
                    self._ultimo_uso = time.time()
                    if not self.baixado():
                        self._baixar(eventos)
                    seed = int(semente) if semente not in (None, "") else secrets.randbelow(2**31)
                    w, h = _medidas(largura, altura)
                    n = max(1, min(int(passos), 8))
                    forca_ = max(0.1, min(float(forca), 1.0))
                    alvo = self.escolher(dispositivo)
                    if imagem_b64:   # SD Turbo: passos × força precisa dar ≥ 2 (com 1 a imagem muda demais ou nada)
                        n = max(n, int(2 / forca_ + 0.999))
                    inicio = time.time()
                    while True:
                        try:
                            png = self._gerar_em(alvo, eventos, prompt, n, w, h, seed, imagem_b64, forca_, qualidade_max)
                            break
                        except Exception as e:  # noqa: BLE001
                            if alvo == "cpu":
                                raise
                            print(f"  [imagem] {self.nome_motor(alvo)} falhou: {type(e).__name__}: {e}")
                            self._falhou.add(alvo)
                            self.placa.parar()
                            alvo_antigo, alvo = alvo, self.escolher("auto")
                            eventos.put({"type": "status", "text": f"A placa {self.nome_motor(alvo_antigo)} falhou; tentando com {self.nome_motor(alvo)}…"})
                            inicio = time.time()
                    segs = time.time() - inicio
                    self.pasta.mkdir(parents=True, exist_ok=True)
                    nome = time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3) + ".png"
                    (self.pasta / nome).write_bytes(png)
                    self._ultimo_uso = time.time()
                    self.ultimo_motor = self.nome_motor(alvo)
                    print(f"  [imagem] {nome} em {segs:.1f}s · {self.ultimo_motor} · {n} passo(s), {w}×{h}")
                    eventos.put({"type": "image", "url": f"/imagens/{nome}", "file": nome, "secs": round(segs, 1),
                                 "seed": seed, "steps": n, "width": w, "height": h, "engine": self.ultimo_motor})
            except Exception as e:  # noqa: BLE001
                eventos.put({"type": "error", "message": f"{type(e).__name__}: {e}"})
            finally:
                eventos.put(FIM)

        threading.Thread(target=trabalho, daemon=True).start()
        while True:
            ev = eventos.get()
            if ev is FIM:
                return
            yield ev

    def _gerar_em(self, alvo, eventos, prompt, n, w, h, seed, imagem_b64, forca, qualidade_max) -> bytes:
        acao = "Criando a nova versão da imagem" if imagem_b64 else "Gerando a imagem"
        if alvo == "cpu":
            if not self.cpu.carregado():
                eventos.put({"type": "status", "text": "Carregando o modelo de imagens na memória (CPU)…"})
                self.cpu.carregar(self._local)
            eventos.put({"type": "status", "text": f"{acao} na CPU…"})
            return self.cpu.gerar(eventos, prompt, n, w, h, seed, imagem_b64, forca, qualidade_max)
        indice = next(p["indice"] for p in self.placas if p["id"] == alvo)
        if not (self.placa.rodando() and self.placa.config == (indice, qualidade_max)):
            eventos.put({"type": "status", "text": f"Ligando o gerador na placa {self.nome_motor(alvo)}…"})
            from huggingface_hub.constants import HF_HUB_CACHE
            self.placa.iniciar(indice, qualidade_max, self._pasta_sdcpp(), self._taesd, Path(HF_HUB_CACHE))
            if self.cpu and self.cpu.carregado():
                self.cpu.descarregar()   # não guarda os dois na memória
        eventos.put({"type": "status", "text": f"{acao} na placa {self.nome_motor(alvo)}…"})
        return self.placa.gerar(eventos, prompt, n, w, h, seed, imagem_b64, forca)
