# 🎨 Criar imagens

A página cria imagens **neste computador**, sem placa de vídeo, com o **SD Turbo** (Stability AI) e a biblioteca **diffusers**. São dois modos:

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
- **torch** (versão só CPU, ~200 MB no Linux) e **diffusers** + **transformers**: ~1,2 GB no venv;
- o **modelo** (~2,5 GB) é baixado só quando você cria a **primeira imagem**, com a barra de progresso na própria conversa. Ele fica em `~/.cache/huggingface`.

Para não instalar o gerador: `./iniciar.sh --sem-imagem` (ou `--minimo`).

## Tempo e memória (medido num Ryzen 7 3700U, 24 GB, só CPU)
| Etapa | Tempo |
|---|---|
| Reescrever o pedido (gemma4:e2b) | ~5–10 s |
| Carregar o modelo de imagens (só na 1ª imagem depois de abrir o servidor) | ~5–10 s |
| Gerar 512×512, 1 passo | **~11–12 s** |
| Foto → imagem | ~18 s |
| Com "qualidade máxima" (decodificador completo) | +25 s |

- O que pesava era o **decodificador** (VAE): 25 s dos 35 s. Por isso o padrão usa o **TAESD**, um decodificador mini (~10 MB) com quase a mesma qualidade, que leva ~1 s.
- Usa **~7 GB de RAM** enquanto está carregado. Depois de 10 minutos sem uso, ele sai da memória sozinho e devolve a RAM para o Ollama.
- 4 threads foi mais rápido que 8 (os 4 núcleos físicos).

## Ajustes (⚙ → 🎨 Criar imagens)
| Opção | Padrão | Para quê |
|---|---|---|
| Passos | 1 | 2–4 dão um pouco mais de detalhe; cada passo soma ~10 s |
| Tamanho | 512×512 | o tamanho nativo; maior fica lento e pode deformar |
| Qualidade máxima | desligado | decodificador completo: um pouco melhor, +25 s |
| Quanto mudar a foto | 0.55 | 0.3 = parecida com a original · 0.8 = muda bastante |
| Melhorar o pedido com o modelo do chat | ligado | traduz e detalha o pedido; desligue para mandar seu texto direto (em inglês) |
| Semente fixa | vazia | um número repete a mesma imagem para o mesmo pedido |

## O que ele faz bem e mal
- **Bem:** paisagens, objetos, animais, comida e estilos (foto, pintura, anime, aquarela, 3D, pixel art).
- **Mal:** texto dentro da imagem, mãos e rostos de perto, cenas com muitos elementos, pessoas ou personagens específicos.
- **Foto → imagem** não faz cópia fiel: mantém a composição, mas não a mesma pessoa nem os detalhes.
- **Licença:** o SD Turbo é de uso **não comercial** (veja as condições em https://huggingface.co/stabilityai/sd-turbo).

## Placa de vídeo: CPU, Vega ou RX 540X?
Testado com o gemma4:e2b neste notebook (Ryzen 7 3700U, Radeon Vega 10 integrada e Radeon RX 540X de 2 GB), lendo ~1.080 tokens e respondendo 60:

| Onde roda | Leitura da conversa | Resposta |
|---|---|---|
| CPU (padrão) | 23 tokens/s (47 s) | 6–7 tokens/s |
| **Vega 10 (Vulkan)** | **72 tokens/s (15 s)** | **12–13 tokens/s** |
| RX 540X (Vulkan) | não funciona: o Ollama trava ao carregar (o modelo não cabe nos 2 GB) | — |

**Para o chat, a Vega integrada é ~3× mais rápida na leitura e ~2× na resposta, com as respostas corretas.** Com o `gemma4:e4b`, ela quase não ajudou no teste (27 tokens/s de leitura), porque a memória estava no limite (swap cheio). Use a Vega com o `e2b` e um modelo carregado por vez.

O gerador de imagens continua na CPU: o torch não usa Vulkan, e o ROCm não suporta mais essas placas.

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
