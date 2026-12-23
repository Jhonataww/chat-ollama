"""Geração de imagens local para o chat-ollama (SD Turbo via diffusers, só CPU).

- Texto → imagem: 1 a 4 passos, 512×512 (≈ segundos por imagem num notebook sem placa de vídeo).
- Imagem → imagem: recebe uma foto e cria uma versão nova (outro estilo), mantendo composição e cores.
- Medido num Ryzen 7 3700U (só CPU): ~12 s por imagem 512×512 com 1 passo e o decodificador mini (TAESD).
  Com o decodificador completo do modelo, ~35 s (opção "qualidade máxima").

O modelo (~2,5 GB) é baixado do Hugging Face na primeira imagem e fica no cache
(~/.cache/huggingface). Depois de um tempo sem uso, sai da memória sozinho.
Tudo roda nesta máquina: o pedido e as imagens não saem dela (só o download do modelo, uma vez).
"""
import base64
import gc
import io
import os
import queue
import secrets
import threading
import time
from pathlib import Path

MODELO_PADRAO = "stabilityai/sd-turbo"
VAE_RAPIDO = "madebyollin/taesd"   # decodificador mini (~10 MB): na CPU, 25 s → ~1 s por imagem, quase a mesma qualidade
ARQUIVOS = ["model_index.json", "*/*.json", "*/*.txt", "*/*.fp16.safetensors"]   # só os pesos fp16 (metade do tamanho)
TAMANHO_APROX = 2.6e9      # usado se não der para perguntar o tamanho ao Hugging Face
MAX_LADO = 768             # maior lado aceito (mais que isso fica lento demais na CPU)


def bibliotecas_ok() -> bool:
    try:
        import diffusers  # noqa: F401
        import torch  # noqa: F401
        return True
    except ImportError:
        return False


def _tamanho_pasta(p: Path) -> int:
    """Bytes dos arquivos de verdade (links não contam duas vezes)."""
    total = 0
    for raiz, _, nomes in os.walk(p):
        for n in nomes:
            try:
                st = os.lstat(os.path.join(raiz, n))
                if not os.path.islink(os.path.join(raiz, n)):
                    total += st.st_size
            except OSError:
                pass
    return total


def _gb(b: float) -> str:
    return f"{b / 1e9:.1f}".replace(".", ",") + " GB"


class GeradorImagens:
    def __init__(self, pasta_saida: Path, modelo: str = MODELO_PADRAO, minutos_ociosos: float = 10):
        self.pasta = Path(pasta_saida)
        self.modelo = modelo
        self.ocioso = minutos_ociosos * 60
        self._t2i = None
        self._i2i = None
        self._lock = threading.Lock()
        self._ultimo_uso = 0.0
        self._local = None          # pasta do modelo no cache, depois de baixado
        self._vae_completo = None
        self._vae_rapido = None
        threading.Thread(target=self._vigia, daemon=True).start()

    # ---- estado ----
    def baixado(self) -> bool:
        if self._local:
            return True
        try:
            from huggingface_hub import snapshot_download
            snapshot_download(VAE_RAPIDO, local_files_only=True)
            self._local = snapshot_download(self.modelo, allow_patterns=ARQUIVOS, local_files_only=True)
            return True
        except Exception:
            return False

    def carregado(self) -> bool:
        return self._t2i is not None

    def _vigia(self):
        """Tira o modelo da memória depois de um tempo sem uso (libera ~5 GB de RAM para o Ollama)."""
        while True:
            time.sleep(30)
            if self._t2i is not None and time.time() - self._ultimo_uso > self.ocioso and self._lock.acquire(blocking=False):
                try:
                    self._t2i = self._i2i = self._vae_completo = self._vae_rapido = None
                    gc.collect()
                    print("  [imagem] modelo descarregado da memória (sem uso)")
                finally:
                    self._lock.release()

    # ---- etapas ----
    def _baixar(self, eventos: queue.Queue):
        from huggingface_hub import snapshot_download
        try:
            from huggingface_hub import HfApi
            info = HfApi().model_info(self.modelo, files_metadata=True)
            from fnmatch import fnmatch
            total = sum(s.size or 0 for s in info.siblings if any(fnmatch(s.rfilename, p) for p in ARQUIVOS)) or TAMANHO_APROX
        except Exception:
            total = TAMANHO_APROX
        try:   # o cache inteiro: nas versões novas os arquivos ficam numa pasta comum (hub/blobs), não na do modelo
            from huggingface_hub.constants import HF_HUB_CACHE
            pasta_cache = Path(HF_HUB_CACHE)
        except Exception:
            pasta_cache = None
        antes = _tamanho_pasta(pasta_cache) if pasta_cache and pasta_cache.exists() else 0
        res, erro = {}, {}

        def baixa():
            try:
                snapshot_download(VAE_RAPIDO)
                res["p"] = snapshot_download(self.modelo, allow_patterns=ARQUIVOS)
            except Exception as e:
                erro["e"] = e
        t = threading.Thread(target=baixa, daemon=True)
        t.start()
        while t.is_alive():
            feito = (_tamanho_pasta(pasta_cache) - antes) if pasta_cache and pasta_cache.exists() else 0
            eventos.put({"type": "status", "text": f"Baixando o modelo de imagens (só na primeira vez): {_gb(max(feito, 0))} de ~{_gb(total)}",
                         "progress": min(max(feito, 0) / total, 0.99)})
            t.join(1.5)
        if "e" in erro:
            raise RuntimeError(f"não consegui baixar o modelo {self.modelo}: {erro['e']}")
        self._local = res["p"]

    def _carregar(self):
        import torch
        from diffusers import AutoPipelineForImage2Image, AutoPipelineForText2Image
        from diffusers import AutoencoderTiny
        from diffusers.utils import logging as dlog
        dlog.set_verbosity_error()
        # threads: o padrão do torch (núcleos físicos) foi o mais rápido; o dobro só piorou.
        pipe = AutoPipelineForText2Image.from_pretrained(self._local, variant="fp16", dtype=torch.float32)
        self._vae_completo = pipe.vae
        self._vae_rapido = AutoencoderTiny.from_pretrained(VAE_RAPIDO, dtype=torch.float32)
        pipe.set_progress_bar_config(disable=True)
        self._t2i = pipe
        self._i2i = AutoPipelineForImage2Image.from_pipe(pipe)     # usa os mesmos pesos (não dobra a memória)
        self._i2i.set_progress_bar_config(disable=True)

    # ---- geração (gerador de eventos NDJSON) ----
    def gerar(self, prompt: str, passos: int = 1, largura: int = 512, altura: int = 512, semente=None,
              imagem_b64: str = "", forca: float = 0.6, qualidade_max: bool = False):
        eventos: queue.Queue = queue.Queue()
        FIM = object()

        def trabalho():
            try:
                with self._lock:   # um por vez: na CPU, duas em paralelo só deixam as duas lentas
                    self._ultimo_uso = time.time()
                    if not self.baixado():
                        self._baixar(eventos)
                    if self._t2i is None:
                        eventos.put({"type": "status", "text": "Carregando o modelo de imagens na memória…"})
                        t0 = time.time()
                        self._carregar()
                        print(f"  [imagem] modelo carregado em {time.time() - t0:.1f}s")
                    import torch
                    from PIL import Image
                    vae = self._vae_completo if qualidade_max else self._vae_rapido
                    self._t2i.vae = self._i2i.vae = vae
                    seed = int(semente) if semente not in (None, "") else secrets.randbelow(2**31)
                    gen = torch.Generator().manual_seed(seed)
                    n = max(1, min(int(passos), 8))

                    def ao_passo(pipe, i, t, kw):
                        eventos.put({"type": "progress", "step": i + 1, "total": total_passos})
                        return kw

                    inicio = time.time()
                    if imagem_b64:
                        base = Image.open(io.BytesIO(base64.b64decode(imagem_b64.split(",")[-1]))).convert("RGB")
                        base = _redimensionar(base, MAX_LADO if max(largura, altura) > 512 else 512)
                        forca_ = max(0.1, min(float(forca), 1.0))
                        n = max(n, int(1 / forca_ + 0.999))         # SD Turbo: passos × força precisa dar ≥ 1
                        total_passos = max(1, int(n * forca_))
                        eventos.put({"type": "status", "text": "Criando a nova versão da imagem…"})
                        img = self._i2i(prompt=prompt, image=base, num_inference_steps=n, strength=forca_, guidance_scale=0.0,
                                        generator=gen, callback_on_step_end=ao_passo).images[0]
                    else:
                        total_passos = n
                        w, h = _multiplo8(largura), _multiplo8(altura)
                        eventos.put({"type": "status", "text": "Gerando a imagem…"})
                        img = self._t2i(prompt=prompt, num_inference_steps=n, guidance_scale=0.0, width=w, height=h,
                                        generator=gen, callback_on_step_end=ao_passo).images[0]
                    segs = time.time() - inicio
                    self.pasta.mkdir(parents=True, exist_ok=True)
                    nome = time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3) + ".png"
                    img.save(self.pasta / nome)
                    self._ultimo_uso = time.time()
                    print(f"  [imagem] {nome} em {segs:.1f}s ({total_passos} passo(s), {img.width}×{img.height})")
                    eventos.put({"type": "image", "url": f"/imagens/{nome}", "file": nome, "secs": round(segs, 1),
                                 "seed": seed, "steps": total_passos, "width": img.width, "height": img.height})
            except Exception as e:
                eventos.put({"type": "error", "message": f"{type(e).__name__}: {e}"})
            finally:
                eventos.put(FIM)

        threading.Thread(target=trabalho, daemon=True).start()
        while True:
            ev = eventos.get()
            if ev is FIM:
                return
            yield ev


def _multiplo8(v) -> int:
    return max(256, min(int(v) // 8 * 8, MAX_LADO))


def _redimensionar(img, lado: int):
    """Mantém a proporção, maior lado = `lado`, medidas múltiplas de 8 (exigência do modelo)."""
    w, h = img.size
    f = lado / max(w, h)
    return img.resize((max(8, int(w * f) // 8 * 8), max(8, int(h * f) // 8 * 8)))
