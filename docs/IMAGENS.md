# 🎨 Criar imagens

A página cria imagens **neste computador** com o **SD Turbo** (Stability AI). Ela usa a **placa de vídeo** quando há uma com Vulkan (motor **stable-diffusion.cpp**) e a **CPU** como reserva (motor **diffusers**). São dois modos:

- **Texto → imagem:** você descreve em português, e o modelo do chat reescreve o pedido como um prompt em inglês, que o SD Turbo entende melhor.
- **Foto → imagem:** você anexa uma foto, e ele cria uma versão nova. Mantém a composição e as cores, mas muda o estilo (aquarela, anime, pintura...).

## Como usar
1. Clique em **＋ → 🎨 Criar imagem**. Aparece a pílula **🎨 Imagem** na caixa.
2. Escreva o que quer ver, por exemplo: *um gato laranja astronauta flutuando no espaço, estilo aquarela*.
3. Para mudar uma foto, anexe a foto (📎, colar ou arrastar) com o modo ligado e diga o estilo: *agora em estilo anime*.

Embaixo de cada imagem:
- **⬇ Baixar:** salva o arquivo.
- **🔁 Outra versão:** gera o mesmo pedido com outra semente.
- **🖌 Usar como base:** anexa a imagem para criar uma variação.
- **📋 Copiar prompt:** copia o prompt em inglês.

Pedidos de continuação funcionam: depois de uma imagem, *agora com fundo vermelho* reaproveita o prompt anterior com a mudança.

As imagens ficam na pasta `imagens/` do projeto, que não vai para o git.

## Instalação (automática)
O `iniciar.sh` / `iniciar.bat` instala tudo sozinho na primeira vez:
1. **stable-diffusion.cpp** com Vulkan (~46 MB no Linux, ~31 MB no Windows), pelo `instalar_sdcpp.py`. A versão é fixa e o arquivo só é usado se o **SHA-256** conferir. Fica fora do projeto, em `~/.local/share/chat-ollama/sdcpp` (Windows: `%LOCALAPPDATA%\chat-ollama\sdcpp`).
2. Se **não houver placa com Vulkan** (ou com `--imagem-cpu`), instala também a reserva na CPU: **torch** (só CPU, ~200 MB no Linux) + **diffusers**, ~1,2 GB no venv.
3. O **modelo** (~2,5 GB) é baixado só na **primeira imagem**, com barra de progresso na conversa, e fica em `~/.cache/huggingface`. Os dois motores usam os mesmos arquivos: o sd.cpp lê por uma pasta de links, sem duplicar os 2,5 GB.

Para não instalar o gerador: `./iniciar.sh --sem-imagem` (ou `--minimo`). No macOS ainda não há versão pronta do sd.cpp com Vulkan, então ele usa a CPU.

## Onde gerar (⚙ → 🎨 Criar imagens → Onde gerar)
- **Automático** (padrão): placa **dedicada**, depois a **integrada**, depois a **CPU**.
- Se a placa falhar, ele avisa na conversa e tenta a próxima sozinho.
- Também dá para escolher uma placa específica ou a CPU.
- Embaixo de cada imagem aparece onde ela foi feita (ex.: "5.1s na AMD Radeon 540X Series").

## Tempo (medido num Ryzen 7 3700U + RX 540X 2 GB + Vega 10, 512×512)
| Onde | 1ª imagem (liga o gerador) | Próximas | Foto → imagem | Qualidade máxima |
|---|---|---|---|---|
| **RX 540X** (dedicada, Vulkan) | ~11 s | **~4–5 s** | ~10 s | ~10 s |
| **Vega 10** (integrada, Vulkan) | ~9,5 s | **~5 s** | — | ~22 s |
| CPU (diffusers + TAESD) | ~19 s | ~11–12 s | ~18 s | ~35 s |

Reescrever o pedido com o gemma4:e2b soma ~5–10 s (mais com foto). Desligue em "Melhorar o pedido" se escrever direto em inglês.

**Por que a RX 540X de 2 GB serve aqui, se no Ollama ela trava?** O SD Turbo cabe nos 2 GB, e o modelo de chat (~2–7 GB) não. Bônus: com o chat na Vega e as imagens na RX 540X, as duas tarefas não disputam a mesma placa.

**Memória:** na placa, o sd-server usa ~2,4 GB de RAM. Na CPU, o diffusers usa ~7 GB. Os dois saem da memória depois de 10 minutos sem uso.

**Como os tempos foram medidos:**
- Na CPU, o que pesava era o **decodificador** (VAE): 25 s dos 35 s. Por isso o padrão usa o **TAESD**, um decodificador mini (~10 MB) com quase a mesma qualidade.
- 4 threads foi mais rápido que 8.
- O stable-diffusion.cpp na CPU ficou mais lento (~33 s) que o diffusers, por isso a reserva na CPU continua com o diffusers.

## Ajustes (⚙ → 🎨 Criar imagens)
| Opção | Padrão | Para quê |
|---|---|---|
| Onde gerar | Automático | placa dedicada → integrada → CPU |
| Passos | 1 | 2–4 dão um pouco mais de detalhe; cada passo soma ~3 s na placa e ~10 s na CPU |
| Tamanho | 512×512 | o tamanho nativo; maior fica lento e pode deformar |
| Qualidade máxima | desligado | decodificador completo: um pouco melhor e mais lento |
| Quanto mudar a foto | 0.45 | 0.3 = parecida com a original · 0.7 = muda bastante. Ele usa passos suficientes para passos × força ≥ 2 (com menos, a foto muda demais ou nada) |
| Melhorar o pedido com o modelo do chat | ligado | traduz e detalha o pedido; desligue para mandar seu texto direto (em inglês) |
| Semente fixa | vazia | um número repete a mesma imagem para o mesmo pedido |

## O que ele faz bem e mal
- **Bem:** paisagens, objetos, animais, comida e estilos (foto, pintura, anime, aquarela, 3D, pixel art).
- **Mal:** texto dentro da imagem, mãos e rostos de perto, cenas com muitos elementos, pessoas ou personagens específicos.
- **Foto → imagem** não faz cópia fiel: mantém a composição, mas não a mesma pessoa nem os detalhes.
- **Licença:** o SD Turbo é de uso **não comercial** (veja as condições em https://huggingface.co/stabilityai/sd-turbo).

## Motor e modelo: quem é quem
É a mesma ideia do Ollama: um **programa** roda um **modelo** (o arquivo com os pesos).

| | Programa que roda (motor) | O que ele roda (modelo) | Onde baixar o modelo |
|---|---|---|---|
| **Chat** | Ollama | gemma4:e2b, qwen3… | `ollama pull gemma4:e2b` |
| **Imagens na placa de vídeo** | **stable-diffusion.cpp** (`sd-cli` / `sd-server`) | **SD Turbo** (padrão), SDXL Turbo, SD 1.5… | Hugging Face ou Civitai (arquivo `.safetensors` ou `.gguf`) |
| **Imagens na CPU (reserva)** | diffusers (biblioteca Python) | os mesmos modelos | Hugging Face |

A diferença: o motor de imagens **não tem um comando de baixar** como o `ollama pull`. Você baixa o arquivo do modelo e passa o caminho dele.

## Testar outros modelos (à mão, com o `sd-cli`)
O `sd-cli` faz para imagens o que o `ollama run` faz para o chat. O `iniciar.sh` já o instala em `~/.local/share/chat-ollama/sdcpp/<versão>/` (Windows: `%LOCALAPPDATA%\chat-ollama\sdcpp\<versão>\`).

**1. Baixe um modelo**, por exemplo o SDXL Turbo: https://huggingface.co/stabilityai/sdxl-turbo, arquivo `sd_xl_turbo_1.0_fp16.safetensors` (~7 GB). Confira o nome exato do arquivo na aba "Files" da página.

**2. Gere uma imagem com ele (Linux).** Entre na pasta do motor:
```bash
cd ~/.local/share/chat-ollama/sdcpp/master-1294-d47b15f
```
Veja as placas disponíveis:
```bash
LD_LIBRARY_PATH=. ./sd-cli --list-devices
```
Gere a imagem:
```bash
LD_LIBRARY_PATH=. GGML_VK_VISIBLE_DEVICES=0 ./sd-cli -m ~/Downloads/sd_xl_turbo_1.0_fp16.safetensors -p "a lighthouse at sunset, oil painting" --steps 1 --cfg-scale 1 -W 512 -H 512 -o ~/teste.png
```
- `GGML_VK_VISIBLE_DEVICES`: qual placa usar (o número que aparece no `--list-devices`; neste notebook, `0` = Vega, `1` = RX 540X).
- `-p`: o pedido, em inglês. `-o`: onde salvar.
- No Windows, rode `sd-cli.exe` na pasta do motor, sem o `LD_LIBRARY_PATH=.` (para escolher a placa: `set GGML_VK_VISIBLE_DEVICES=0` antes).

**3. Ajuste os passos e o `--cfg-scale` ao tipo de modelo.** É o que mais muda de um modelo para outro:

| Tipo de modelo | `--steps` | `--cfg-scale` | Cabe numa placa de 2 GB? |
|---|---|---|---|
| **Turbo** (SD Turbo, SDXL Turbo) | 1–4 | 1 | SD Turbo sim; SDXL Turbo não |
| **LCM** (ex.: DreamShaper LCM) | 4–8, com `--sampling-method lcm` | 1–2 | versões SD 1.5 sim |
| **Normal** (SD 1.5, SDXL e os finetunes do Civitai) | 20–30 | 5–7 | SD 1.5 sim; SDXL não |

Modelos normais, com 20–30 passos, levam bem mais tempo. Devem ficar perto de 1 minuto por imagem numa placa como a RX 540X (estimativa, não medido). Se faltar memória na placa dedicada, use a integrada (que usa a RAM do sistema) ou acrescente `--offload-to-cpu`.

## Usar outro modelo no chat
**Hoje:** o servidor aceita outro modelo do Hugging Face ao iniciar:
```bash
./iniciar.sh --modelo-imagem <usuario/repositorio>
```
Para trocar, pare com Ctrl+C e inicie de novo. Sem a opção, ele volta para o SD Turbo.

**Limitações:** o chat foi feito para o SD Turbo, então só modelos parecidos com ele funcionam bem por esse caminho:
- ele manda passos e cfg de modelo **Turbo** (1–4 passos, cfg 1). Um modelo normal sairia borrado;
- ele baixa só a versão **fp16** dos pesos (`*.fp16.safetensors`), que nem todo modelo tem;
- na placa de vídeo, ele monta a pasta com as subpastas do SD 2.x. O SDXL tem pastas a mais (`text_encoder_2`, `tokenizer_2`) e não funciona assim.

**Planejado:** uma lista de modelos em ⚙ → 🎨 Criar imagens (SD Turbo, SDXL Turbo, SD 1.5 LCM…), com os passos e o cfg certos de cada um. Também um campo para apontar um arquivo `.safetensors` próprio, a troca sem reiniciar e um aviso quando o modelo não couber na placa.

## Filtro de conteúdo e uso responsável
- O projeto **não aplica filtro de conteúdo** nas imagens. Nem o stable-diffusion.cpp nem o diffusers, do jeito que estão configurados aqui, usam o "safety checker". O que sai depende do modelo e do pedido.
- Modelos da comunidade (Hugging Face, Civitai) variam muito no que geram. Cada um tem a **sua licença** e as suas regras de uso: leia antes de usar.
- **Não use para:** qualquer conteúdo sexual envolvendo menores (crime em praticamente todo o mundo), imagens íntimas ou difamatórias de **pessoas reais** sem consentimento (deepfakes), ou qualquer coisa ilegal onde você mora.
- Tudo roda localmente e fica na pasta `imagens/`. A responsabilidade pelo que é gerado e compartilhado é de quem usa.

## Placa de vídeo: CPU, Vega ou RX 540X?
### No chat (Ollama)
Testado com o gemma4:e2b neste notebook (Ryzen 7 3700U, Radeon Vega 10 integrada e Radeon RX 540X de 2 GB), lendo ~1.080 tokens e respondendo 60:

| Onde roda | Leitura da conversa | Resposta |
|---|---|---|
| CPU (padrão) | 23 tokens/s (47 s) | 6–7 tokens/s |
| **Vega 10 (Vulkan)** | **72 tokens/s (15 s)** | **12–13 tokens/s** |
| RX 540X (Vulkan) | não funciona: o Ollama trava ao carregar (o modelo não cabe nos 2 GB) | — |

**Para o chat, a Vega integrada é ~3× mais rápida na leitura e ~2× na resposta, com as respostas corretas.** Com o `gemma4:e4b`, ela quase não ajudou no teste (27 tokens/s de leitura), porque a memória estava no limite (swap cheio). Use a Vega com o `e2b` e um modelo carregado por vez.

Para **imagens**, as duas placas funcionam pelo stable-diffusion.cpp (veja a tabela de **Tempo** acima). A melhor combinação neste notebook é **chat na Vega e imagens na RX 540X**.

### Como ligar a Vega no Ollama (Linux, precisa de sudo)
Por padrão, o Ollama ignora placas integradas. Neste computador, ele também está com o Vulkan desligado em `/etc/systemd/system/ollama.service.d/override.conf`. Para ligar só a Vega:

```bash
sudo systemctl edit ollama
```
Na parte editável, deixe assim:
```ini
[Service]
Environment="OLLAMA_VULKAN=1"
Environment="OLLAMA_IGPU_ENABLE=1"
Environment="GGML_VK_VISIBLE_DEVICES=0"
```
`GGML_VK_VISIBLE_DEVICES=0` escolhe só a Vega (no Vulkan desta máquina, a 0 é a Vega e a 1 é a RX 540X, que trava). Depois:
```bash
sudo systemctl restart ollama
```
Para conferir, rode `ollama ps` com um modelo carregado: deve aparecer `GPU` em vez de `100% CPU`. Para desfazer, volte `OLLAMA_VULKAN=0` e reinicie o serviço.
