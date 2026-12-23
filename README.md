# chat-ollama

Um chat no navegador, com cara de Claude, para conversar com **modelos de IA que rodam no seu computador** pelo [Ollama](https://ollama.com). Funciona sem nuvem e sem conta. As conversas ficam salvas no seu navegador.

```
┌──────────────────────────────────────────────────────────────┐
│ Escreva sua mensagem...                                      │
│ ＋  [🌐 Internet ×] [◔ Pensar ×]          ~240 tok   🎤   ↑   │
└──────────────────────────────────────────────────────────────┘
  Professor de inglês ˅                    gemma4:e4b Pensar   🔊 Manual
```

## O que ele faz

| | Recurso | Como |
|---|---|---|
| 💬 | **Chat com histórico** | conversas recentes na lateral, busca, exportar para `.md`, limpar ou excluir |
| 🎭 | **Personas** | Padrão (pt-BR), Professor de inglês e outras. Você cria e edita as suas |
| ◔ | **Pensar** | mostra o raciocínio numa caixa roxa (nos modelos que suportam) |
| 🖼 | **Imagens** | cole, arraste ou anexe (nos modelos com visão) |
| 🌐 | **Pesquisa na internet** | o modelo busca no DuckDuckGo e responde com os resultados |
| 🧠 | **Modo agente** | usa ferramentas, **aprende skills**, guarda lições na memória e pede sua aprovação antes de gravar ([guia](docs/MODO-AGENTE.md)) |
| 🔊 | **Voz** | lê as respostas em português, sob demanda ou automaticamente ([guia](docs/VOZ-E-MICROFONE.md)) |
| 🎤 | **Microfone** | transcreve o que você fala (Whisper local) ([guia](docs/VOZ-E-MICROFONE.md)) |
| 🎨 | **Criar imagens** | descreva em português e ele gera a imagem, ou anexe uma foto para mudar o estilo. Usa a placa de vídeo (~5 s por imagem) ou a CPU (~12 s) ([guia](docs/IMAGENS.md) · [testar outros modelos](docs/IMAGENS.md#testar-outros-modelos-à-mão-com-o-sd-cli)) |
| ⚙ | **Configurável** | tamanho do histórico, contexto, temperatura, busca, comandos e mais |

---

## Começar em 3 passos

### 1. Instale o Ollama e baixe um modelo
- **Linux:** `curl -fsSL https://ollama.com/install.sh | sh`
- **Windows / macOS:** baixe em https://ollama.com/download

Depois, baixe um modelo:
```bash
ollama pull gemma4:e4b
```
> Notebook mais fraco? Use `gemma4:e2b`, que é mais leve e mais rápido. Veja [Qual modelo usar](#qual-modelo-usar).

### 2. Baixe este projeto
```bash
git clone https://github.com/Jhonataww/chat-ollama.git
cd chat-ollama
```

### 3. Rode
**Linux / macOS:**
```bash
./iniciar.sh
```
**Windows:** dê dois cliques em `iniciar.bat`.

Pronto: o navegador abre em **http://localhost:8000/chat-ollama.html**.

Na **primeira vez**, o script cria um ambiente Python separado e instala as dependências. Isso leva alguns minutos e ocupa ~600 MB (mais ~50 MB do gerador de imagens com placa de vídeo, ou ~1,2 GB se as imagens forem feitas na CPU; sem gerador, use `--sem-imagem`). O modelo de imagens (~2,5 GB) só é baixado quando você criar a primeira imagem. Nas próximas vezes, ele abre na hora. Para parar, aperte **Ctrl+C** no terminal.

### Opções do iniciar
| Comando | Para quê |
|---|---|
| `./iniciar.sh` | tudo: chat, internet, agente, voz, microfone e imagens |
| `./iniciar.sh --sem-imagem` | tudo, menos o gerador de imagens |
| `./iniciar.sh --imagem-cpu` | instala também o gerador na CPU, mesmo tendo placa de vídeo |
| `./iniciar.sh --minimo` | instalação leve (~30 MB): só chat e internet |
| `./iniciar.sh --porta 8010` | outra porta (as conversas salvas ficam por porta: use sempre a mesma) |
| `./iniciar.sh --permitir-comandos` | libera comandos de rede (nmap, dig, ping...), sempre com sua confirmação |
| `./iniciar.sh --atualizar` | atualiza as bibliotecas Python |
| `./iniciar.sh --sem-navegador` | não abre o navegador sozinho |

No Windows, as mesmas opções funcionam pelo terminal: `iniciar.bat --minimo`.

---

## Como usar

- **＋** (dentro da caixa): adicionar imagem, ligar **🌐 Pesquisar na internet**, **🎨 Criar imagem** e **🧠 Modo agente**.
- **Pílulas** ao lado do ＋: mostram o que está ligado. O **×** desliga.
- **Persona ˅** (embaixo, à esquerda): escolhe quem responde e como se comporta.
- **Modelo** (embaixo, à direita): troca o modelo e liga ou desliga o **Pensar**.
- **🔊 Manual / Automática** (embaixo, à direita): **Manual** lê quando você clica em 🔊 Ouvir; **Automática** lê toda resposta assim que termina; **Desligada** fica sem voz.
- **🎤** (dentro da caixa): clique, fale, clique de novo. O texto vai para a caixa.
- **⚙ Configurações** (canto inferior esquerdo): personas, internet, agente e skills, voz, histórico, desempenho e modelos.

---

## Qual modelo usar

| Seu computador | Modelo | Comando |
|---|---|---|
| Notebook / só CPU, 8–16 GB de RAM | `gemma4:e2b` (rápido) | `ollama pull gemma4:e2b` |
| 16 GB+ de RAM | `gemma4:e4b` (melhor em português, vê imagens) | `ollama pull gemma4:e4b` |
| Com placa de vídeo (GPU) | modelos maiores, como `qwen3:8b` ou `gemma3:12b` | `ollama pull <modelo>` |

O modo agente pede um modelo bom em seguir instruções: `gemma4:e4b` ou maior.

---

## Dicas de desempenho
- **Continue na mesma conversa.** O Ollama reaproveita o que já processou, e as perguntas seguintes começam em segundos. Trocar de conversa, persona ou modelo faz ele processar tudo de novo.
- **A 1ª mensagem de cada conversa é a mais lenta**, porque processa o prompt da persona.
- **🌐 e Pensar custam tempo:** ligue só quando precisar.
- **Use um modelo menor** (`gemma4:e2b`) num notebook sem placa de vídeo.
- **Placa de vídeo integrada AMD (Vega)?** Pelo Vulkan, o Ollama ficou ~3× mais rápido na leitura num Ryzen 7 3700U. Veja como ligar em [docs/IMAGENS.md](docs/IMAGENS.md#placa-de-vídeo-cpu-vega-ou-rx-540x).
- Detalhes e medições em [docs/COMO-FUNCIONA.md](docs/COMO-FUNCIONA.md#desempenho-por-que-o-começo-da-conversa-nunca-muda).

## Estrutura do projeto

```
chat-ollama/
├── iniciar.sh / iniciar.bat     ← rode um destes
├── chat-ollama.html             ← a página (interface inteira, um arquivo só)
├── chat-ollama-servidor.py      ← servidor local: entrega a página, busca, agente, transcrição
├── chat_ollama_agente.py        ← modo agente (deepagents + LangChain)
├── chat_ollama_imagem.py        ← criar imagens (SD Turbo: placa de vídeo ou CPU)
├── instalar_sdcpp.py            ← baixa o stable-diffusion.cpp (Vulkan) e lista as placas
├── requirements.txt             ← dependências Python (completo)
├── requirements-minimo.txt      ← dependências Python (só busca)
├── requirements-imagem.txt      ← gerador de imagens: parte comum
├── requirements-imagem-cpu.txt  ← gerador de imagens na CPU (torch + diffusers), só sem placa
├── tts/                         ← voz pingo-ptbr-edge (roda no navegador)
├── docs/                        ← guias detalhados
├── agente/                      ← criada sozinha: skills e memória do SEU agente (não vai para o git)
└── imagens/                     ← criada sozinha: as imagens que você gerar (não vai para o git)
```

## Privacidade e segurança
- O servidor escuta **só em 127.0.0.1**: ninguém da sua rede acessa.
- Cada execução gera um **token** aleatório, e o servidor confere **Host** e **Origin**. Assim, outros sites abertos no navegador não conseguem usar a API.
- As conversas ficam no **localStorage** do navegador. A voz roda no navegador e o áudio do microfone vai só para o servidor local.
- As imagens são geradas neste computador e ficam na pasta `imagens/`. O pedido não sai da máquina.
- Só saem para a internet: as pesquisas (DuckDuckGo, quando você liga 🌐) e o download das bibliotecas e modelos (na instalação e na primeira imagem).
- Comandos de rede vêm **desligados**. Mesmo com `--permitir-comandos`, só funciona uma lista fixa de comandos, sem encadear, e cada um pede confirmação. Use apenas em alvos seus ou autorizados.
- No modo agente, o agente só enxerga a pasta `agente/`, e tudo que grava pede sua aprovação.

## Problemas comuns
| Sintoma | Solução |
|---|---|
| "Não consegui falar com o Ollama" | rode `ollama serve` (ou abra o app do Ollama) e recarregue a página |
| Lista de modelos vazia | `ollama pull gemma4:e2b` |
| `Address already in use` | já tem um servidor na porta: feche o outro terminal ou use `--porta 8010` |
| 🧠 / 🎤 / 🎨 cinza ou somem | rode pelo `iniciar.sh` sem `--minimo` (e sem `--sem-imagem`, para o 🎨) |
| `python3-venv` / `ensurepip` | Ubuntu/Debian: `sudo apt install python3-venv` |
| Muito lento | use um modelo menor, desligue **Pensar** e diminua o contexto em ⚙ → Desempenho |

Mais detalhes em [docs/COMO-FUNCIONA.md](docs/COMO-FUNCIONA.md).

## Créditos e licenças de terceiros
- Voz: [pingo-ptbr-edge](https://huggingface.co/semfence/pingo-ptbr-edge), de SemFence (Gustavo Toledo). Pesos sob CC BY 4.0, código sob Apache-2.0 (partes BSD-3 do Xiph/Opus). Veja `tts/NOTICE` e `tts/THIRD_PARTY.md`.
- Transcrição: [faster-whisper](https://github.com/SYSTRAN/faster-whisper) com os modelos Whisper (MIT).
- Agente: [deepagents](https://github.com/langchain-ai/deepagents) e [LangChain](https://www.langchain.com/) (MIT).
- Busca: [ddgs](https://github.com/deedy5/ddgs) (MIT).
- Imagens: [SD Turbo](https://huggingface.co/stabilityai/sd-turbo), da Stability AI (licença não comercial da Stability AI: veja as condições na página do modelo), com [stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp) (MIT), [diffusers](https://github.com/huggingface/diffusers) (Apache-2.0) e o decodificador [TAESD](https://huggingface.co/madebyollin/taesd) (MIT).
