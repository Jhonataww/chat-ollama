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
                                                      └─ /api/stt     → faster-whisper (🎤)
```

- A **página** é um arquivo só (HTML + CSS + JS, sem build e sem bibliotecas externas). Ela fala **direto com o Ollama** (`http://localhost:11434`) para conversar, listar modelos (`/api/tags`), ver capacidades (`/api/show`) e ver quais estão carregados (`/api/ps`).
- O **servidor Python** (biblioteca padrão + extras opcionais) faz o que o navegador não consegue sozinho. Sem ele, a página ainda conversa com o Ollama se for aberta por outro servidor local, mas fica sem busca, agente e microfone.

## Chat normal
1. A página monta as mensagens: o prompt da **persona** (mais a data, se ligado), o histórico cortado pelas regras de ⚙ → Histórico (número de mensagens e de caracteres) e a mensagem nova. Se a persona tiver "lembrete", ele vai no fim da última mensagem.
2. Chama `POST /api/chat` com `stream: true` e lê o NDJSON. `message.thinking` vai para a caixa roxa e `message.content`, para a resposta.
3. `think: true/false` só é enviado quando o modelo tem a capacidade `thinking`.
4. A API do Ollama não guarda estado: a página **reenvia o histórico** a cada pergunta. O medidor `~N / num_ctx tok` estima quanto do contexto isso ocupa.

## Pesquisa na internet (🌐)
O prompt ensina o modelo a escrever `BUSCAR: termo`. A página detecta esse marcador, chama `POST /api/search` e faz uma segunda chamada **sem** as instruções de ferramenta, com os resultados e a pergunta original repetida. Modelos pequenos respondem muito melhor assim. A opção "forçar busca" pesquisa antes mesmo da primeira resposta.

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
