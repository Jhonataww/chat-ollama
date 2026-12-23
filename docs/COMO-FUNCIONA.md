# Como o chat-ollama funciona

Guia para quem quer entender ou mexer no código. Para usar, o [README](../README.md) basta.

## Visão geral

```
 Navegador (chat-ollama.html)                       Seu computador
 ┌───────────────────────────────┐
 │ interface, histórico          │──── /api/chat ───▶ Ollama :11434  (modelos de IA)
 │ (localStorage), personas      │
 │ voz 🔊 (tts/, WebAssembly)    │
 │                               │──── /api/... ────▶ chat-ollama-servidor.py :8000 (só 127.0.0.1)
 └───────────────────────────────┘                    ├─ entrega a página e a pasta tts/
                                                      ├─ /api/search  → DuckDuckGo (ddgs)
                                                      ├─ /api/exec    → comandos de rede (lista fixa)
                                                      ├─ /api/agent/* → chat_ollama_agente.py (deepagents)
                                                      ├─ /api/stt     → faster-whisper (🎤)
                                                      └─ /api/image   → SD Turbo: sd-server na placa ou diffusers na CPU (🎨)
```

- A **página** é um arquivo só (HTML + CSS + JS, sem build e sem bibliotecas externas). Ela fala **direto com o Ollama** (`http://localhost:11434`) para conversar, listar modelos (`/api/tags`), ver capacidades (`/api/show`) e ver quais estão carregados (`/api/ps`).
- O **servidor Python** (biblioteca padrão + extras opcionais) faz o que o navegador não consegue sozinho. Sem ele, a página ainda conversa com o Ollama se for aberta por outro servidor local, mas fica sem busca, agente e microfone.

## Chat normal
1. A página monta as mensagens: o prompt da **persona** (mais a data, se ligado), o histórico cortado pelas regras de ⚙ → Histórico (número de mensagens e de caracteres) e a mensagem nova. Se a persona tiver "lembrete", ele vai no fim da última mensagem.
2. Chama `POST /api/chat` com `stream: true` e lê o NDJSON. `message.thinking` vai para a caixa roxa e `message.content`, para a resposta.
3. `think: true/false` só é enviado quando o modelo tem a capacidade `thinking`.
4. A API do Ollama não guarda estado: a página **reenvia o histórico** a cada pergunta. O medidor `~N / num_ctx tok` estima quanto do contexto isso ocupa.

## Desempenho: por que o começo da conversa nunca muda
Só na CPU, o Ollama processa a entrada a ~25 tokens/s. Por isso, **reaproveitar o cache** é o que mais pesa no tempo de resposta. Ele reaproveita tudo o que é **igual ao pedido anterior, desde o começo**. Medido com o gemma4:e2b num Ryzen 7 3700U:

| Situação | Tempo para começar a responder (~1.800 tokens de conversa) |
|---|---|
| Conversa só cresceu no fim (cache aproveitado) | **0,7 s** |
| Algo mudou no começo (ex.: a hora no prompt do sistema) | **76 s**, reprocessa tudo |
| `num_ctx` diferente do pedido anterior | **84 s**, recarrega o modelo e reprocessa tudo |

Com o gemma4 (que usa janela deslizante em parte das camadas), **qualquer troca no meio** da conversa já obriga a reprocessar tudo. Só "crescer no fim" é garantido. Por isso a página segue estas regras:
1. **Prompt do sistema fixo:** persona + **data do dia**, sem a hora e sem instruções de ferramenta.
2. **Cada pergunta é guardada exatamente como foi enviada** (`m.sent`, com o lembrete da persona e, se 🌐 estava ligado, as instruções de busca e a hora no fim). Nas próximas perguntas ela é reenviada igual.
3. **A busca só acrescenta no fim:** pergunta (+ instruções) → `BUSCAR: …` do modelo → resultados → resposta. O pedido de busca e os resultados ficam guardados junto da resposta (`m.pre`) e são reenviados iguais depois. Bônus: o modelo lembra dos resultados nas perguntas seguintes ("e quanto dá 100 dólares?" responde sem buscar de novo).
4. **O histórico é cortado em blocos:** cada conversa guarda onde o envio começa (`chat.inicio`). Quando passa do limite de mensagens ou caracteres, corta de uma vez até ~60% do limite, e esse começo fica parado por várias perguntas. Em 30 perguntas, o começo muda 4 a 9 vezes, em vez de toda vez.
5. **O agente usa o mesmo `num_ctx` do chat** (`0` = igual ao chat), para não recarregar o modelo ao alternar.

Resultado medido: numa conversa de 3 perguntas, a 2ª e a 3ª processaram só o que era novo (2,3 s em vez de ~25 s). Com 🌐 ligado, as perguntas seguintes a uma busca processaram só ~220 tokens novos, em vez da conversa inteira.

**O que ainda custa tempo (e como reduzir):**
- A **primeira mensagem** de cada conversa processa o prompt da persona inteiro. Personas longas (ex.: o Cleyvison, ~660 tokens) demoram mais nessa primeira vez.
- Com 🌐 ligado, cada pergunta leva as instruções de busca (~140 tokens). Cada busca acrescenta os resultados (~400–600 tokens). Para diminuir, baixe **Resultados por busca** e **Caracteres por resultado** em ⚙ → Internet.
- **Trocar de conversa, de persona ou de modelo** perde o cache (o Ollama guarda uma conversa por vez).
- **Pensar** gera muitos tokens antes da resposta: deixe desligado quando não precisar.
- Ajustes do Ollama testados nesta CPU (`num_thread`, `num_batch`) não aceleraram nada e ainda obrigaram a recarregar o modelo. Os padrões já são os melhores.

## Pesquisa na internet (🌐)
As instruções vão no **fim da pergunta** (não no prompt do sistema) e ensinam o modelo a escrever `BUSCAR: termo`. A página detecta esse marcador, chama `POST /api/search` e acrescenta os resultados no fim da conversa, junto com a pergunta original repetida (modelos pequenos perdem o fio sem isso) e um aviso para não dizer "não tenho acesso à internet". Depois pede a resposta. A opção "forçar busca" pesquisa antes mesmo da primeira resposta.

## Modo agente (🧠)
`chat_ollama_agente.py` usa `create_deep_agent` (deepagents, sobre LangChain/LangGraph) com `ChatOllama`:
- **Ferramentas próprias:** `salvar_skill`, `registrar_aprendizado`, `buscar_na_internet` e `executar_comando` (opcional), mais as de arquivo do deepagents (`ls`, `read_file`, `write_file`, `edit_file`, `delete`) e `write_todos` (opcional).
- **Skills:** `agente/skills/<nome>/SKILL.md`, com frontmatter `name`/`description`. A lista entra no prompt a cada mensagem (`skills_metadata: None` força recarregar).
- **Memória:** `agente/memoria/AGENTS.md` entra no prompt do sistema.
- **Arquivos:** `FilesystemBackend(virtual_mode=True)` confina o agente à pasta `agente/`. Testado: `../` e caminhos absolutos são bloqueados.
- **Aprovações:** `interrupt_on` pausa antes de gravar. A página mostra o cartão e responde com `POST /api/agent/resume {decisions:[{type:"approve"|"reject"|"edit"}]}`.
- **Perfil enxuto para modelos locais:** sem subagente `task`, sem `glob/grep/execute` e com prompt-base curto. O prompt cai de ~4.100 para ~2.800 tokens.
- **Estado:** fica em `InMemorySaver`, com `thread_id` = id da conversa. Se o servidor reiniciar, a página reenvia o histórico.
- **Streaming:** `POST /api/agent/chat` devolve NDJSON com eventos `token`, `thinking`, `tool_call`, `tool_result`, `todos`, `interrupt`, `done` e `error`.

## Voz (🔊) e microfone (🎤)
- **Voz:** um Web Worker carrega `tts/worker.js` (pingo-ptbr-edge: fonemizador em JS e modelo em WebAssembly), gera áudio 16 kHz frase por frase, e a Web Audio API toca. Antes, `textoParaFala()` tira markdown, emojis e links.
- **Microfone:** `MediaRecorder` (webm/opus) → `paraWav16k()` no navegador → `POST /api/stt?model=base&lang=pt` → o servidor lê o WAV com `wave` e transcreve com `WhisperModel(device="cpu", compute_type="int8")`. A conversão no navegador evita o PyAV, que na versão 19 é incompatível com o faster-whisper 1.2.1.
- **Imagens (🎨):** com o modo ligado, a página pede ao modelo do chat um prompt em inglês (`/api/chat` com `think: false`, até 120 tokens; com foto, a foto vai junto se o modelo tem visão). Depois chama `POST /api/image`, que responde em NDJSON: `status` (download/carregando), `progress` (passos) e `image` (endereço em `/imagens/…png`). O `chat_ollama_imagem.py` escolhe o motor: com placa de vídeo, mantém um **sd-server** do stable-diffusion.cpp (só em 127.0.0.1, com chave aleatória, `GGML_VK_VISIBLE_DEVICES` = a placa escolhida) e fala com ele por `/sdapi/v1/txt2img` e `img2img`, lendo o progresso em `/sdapi/v1/progress`. Sem placa, ou se ela falhar, usa o diffusers (`AutoPipelineForText2Image` + `AutoPipelineForImage2Image.from_pipe`, mesmos pesos). Os dois usam o decodificador TAESD por padrão. A conversa guarda só o endereço e o prompt (`m.gen`), e o modelo do chat vê uma linha de texto ("Imagem criada… Prompt usado: …"). Detalhes e medições em [IMAGENS.md](IMAGENS.md).

## Segurança do servidor
- Escuta só em `127.0.0.1`.
- **Token** aleatório por execução: o servidor troca `__TOKEN__` dentro da página, e toda rota `/api/*` exige o cabeçalho `X-Token`.
- Confere **Host** (contra DNS rebinding) e **Origin** (contra outros sites abertos no navegador).
- `/tts/*` serve só alguns tipos de arquivo, só de dentro de `tts/` (`../` é recusado).
- `/api/exec` vem desligado sem `--permitir-comandos`. Usa uma lista fixa (nmap, dig, whois, ping, traceroute, host, nslookup, curl), roda sem shell (`shlex` + lista), recusa caracteres de encadeamento (`; | & $ > <` …), tem timeout de 60 s, limita a saída a 6.000 caracteres e pede confirmação na página.

## Dados salvos
| O quê | Onde |
|---|---|
| Conversas, configurações, personas | `localStorage` do navegador (por origem: `localhost:PORTA`) |
| Skills e memória do agente | `agente/` na pasta do projeto (fora do git) |
| Ambiente Python | `~/.local/share/chat-ollama/venv` (Windows: `%LOCALAPPDATA%\chat-ollama\venv`) |
| Modelos Whisper | `~/.cache/huggingface/hub` |
| Arquivos da voz | cache do navegador, depois da 1ª vez |

## Rodar o servidor sem o iniciar
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python chat-ollama-servidor.py --porta 8000
```
Argumentos: `--porta`, `--permitir-comandos`, `--pasta-agente CAMINHO` e `--ollama URL` (endereço do Ollama para o agente).
