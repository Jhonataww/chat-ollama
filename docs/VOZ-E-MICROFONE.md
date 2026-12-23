# Voz e microfone no chat local

Nesta etapa, o chat local (`chat-ollama.html`) ganhou duas coisas:
- **🔊 Ela fala**: lê as respostas em voz alta em português do Brasil.
- **🎤 Você fala**: transcreve o que você diz para a caixa de mensagem.

Tudo roda **no seu computador**, sem nuvem.

Veja também: [Modo agente](MODO-AGENTE.md) · [Como funciona](COMO-FUNCIONA.md) · [README](../README.md)

---

## 1. O que foi instalado

| Peça | Para quê | Onde fica | Tamanho |
|---|---|---|---|
| **pingo-ptbr-edge** (SemFence) | voz (texto → fala), roda **no navegador** em WebAssembly | `tts/` (no projeto) | 1,3 MB |
| **faster-whisper 1.2.1** + ctranslate2, onnxruntime, PyAV | transcrição (fala → texto), roda **no servidor Python** | venv criado pelo `iniciar` | o venv completo tem ~600 MB |
| **Modelo Whisper `base`** (Systran/faster-whisper-base) | o "cérebro" da transcrição | `~/.cache/huggingface/hub/models--Systran--faster-whisper-base` | 142 MB |


### 1.1 Sobre o pingo-ptbr-edge
- Página: https://huggingface.co/semfence/pingo-ptbr-edge
- É um modelo de voz em português do Brasil **minúsculo** (~380 mil parâmetros), feito para rodar até em microcontrolador. Aqui usamos a versão **WebAssembly** (o código em C compilado para o navegador).
- Duas vozes: **F_s4** (feminina) e **M_sm4** (masculina). Áudio 16 kHz mono.
- O som é de "chamada telefônica", um pouco metálico. Isso é do próprio modelo.
- **Só lê português.** Palavras em inglês saem com pronúncia brasileira ("to be" vira "tubê"). Para ouvir a pronúncia certa do inglês, ele não serve.
- Licença: pesos **CC BY 4.0** (crédito: SemFence, Gustavo Toledo, https://semfence.com). Código **Apache-2.0**, com partes **BSD-3** (Xiph/Opus). Os arquivos `NOTICE`, `THIRD_PARTY.md` e `LEIA-ME.md` estão em `tts/`.
- Revisei o código JavaScript baixado: ele só lê os arquivos da própria pasta `tts/`, não acessa internet nem cookies, e o `.wasm` roda sem acesso a nada do navegador.

### 1.2 Sobre o faster-whisper
- É o **Whisper** (reconhecimento de fala da OpenAI) numa versão otimizada para CPU (int8).
- O navegador grava o áudio, converte para WAV 16 kHz e manda **só para o servidor local** (127.0.0.1). O áudio não sai do computador.
- Não foi usado o reconhecimento do próprio navegador: no Chrome, ele manda o áudio para o Google.

---

## 2. Instalação

Já vem tudo pronto: a pasta `tts/` faz parte do projeto, e o `./iniciar.sh` / `iniciar.bat` instala o faster-whisper (do `requirements.txt`).
Na **primeira gravação**, o modelo Whisper escolhido é baixado sozinho para o cache do Hugging Face (`~/.cache/huggingface`). O `base` tem 142 MB.

Para baixar o modelo antes (opcional), troque `base` por `tiny` ou `small` se quiser outro:
```bash
~/.local/share/chat-ollama/venv/bin/python -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8'); print('ok')"
```
(No Windows: `%LOCALAPPDATA%\chat-ollama\venv\Scripts\python.exe -c "..."`.)

Para baixar de novo os arquivos da voz (se a pasta `tts/` se perder), rode da pasta do projeto:
```bash
B=https://huggingface.co/semfence/pingo-ptbr-edge/resolve/main/web/public && for f in pingo.js tokens.js worker.js assets/model.json assets/pingo_edge.wasm assets/dizione/engine.js assets/dizione/g2p.js assets/dizione/index.js assets/dizione/normalize.js assets/dizione/symbols.js assets/dizione/data/lexicon.tsv assets/dizione/data/open_table.json assets/dizione/data/LICENSE.mfa-dictionary.md; do mkdir -p "tts/$(dirname $f)"; curl -sfL "$B/$f" -o "tts/$f" || echo "falhou: $f"; done
```

## 3. Como rodar
Rode `./iniciar.sh` (ou `iniciar.bat`). O terminal deve mostrar:
```
  voz (🔊 pingo)     : pronta
  transcrição (🎤)   : pronta (faster-whisper; modelo carrega na 1ª gravação)
```
A voz funciona até com `--minimo`, porque roda no navegador. O 🎤 precisa da instalação completa.

---

## 4. Como usar

### 4.1 🔊 Ouvir as respostas
- No canto direito, embaixo da caixa de mensagem, fica o menu **Leitura em voz** (mostra `🔊 Manual`, `🔊 Automática` ou `🔇 Sem voz`):
  - **Manual**: cada resposta ganha o botão **🔊 Ouvir**; ela só fala quando você clica (como antes).
  - **Automática**: toda resposta é lida em voz assim que termina de ser gerada. O botão vira **⏹ Parar** para interromper.
  - **Desligada**: sem voz e sem o botão.
- Embaixo de cada resposta aparecem **📋 Copiar** e **🔊 Ouvir** (no modo Manual ou Automática).
- Clique em **🔊 Ouvir**. Na primeira vez, aparece "⏳ Carregando voz" (menos de 1 s). Depois o botão vira **⏹ Parar**: clique para interromper.
- Ela lê frase por frase e já começa a falar enquanto gera o resto.
- Antes de ler, a página limpa o texto: tira a marcação (`**`, `#`, listas, tabelas), emojis e endereços (fala "link"). Blocos de código viram "trecho de código", a menos que você ligue a opção de ler código.

### 4.2 🎤 Falar em vez de digitar
1. Clique no ícone de **microfone** (dentro da caixa de mensagem, à direita, ao lado do botão de enviar).
2. Na primeira vez, o navegador pede permissão para o microfone de `localhost`: **permita**.
3. Fale. O botão mostra **⏺ 0:05**, o tempo gravando.
4. Clique de novo para parar. Aparece **⏳** enquanto transcreve.
5. O texto aparece na caixa. Revise e envie, ou ligue o envio automático.

Passe o mouse no 🎤 depois da transcrição para ver quanto tempo levou.

### 4.3 Para estudar inglês
- Em ⚙ → 🔊 Voz e microfone → **Idioma da fala: Inglês**. Fale uma frase em inglês e veja o que o Whisper entendeu: se ele entendeu certo, sua pronúncia está boa.
- Depois mande para o **Professor de inglês** corrigir.
- A voz (🔊) continua lendo só português. As explicações em português saem bem, e os exemplos em inglês saem com sotaque brasileiro.

---

## 5. Configurações

**⚙ Configurações → 🔊 Voz e microfone**

| Opção | O que faz | Padrão |
|---|---|---|
| Mostrar botão 🔊 Ouvir | mostra/esconde o botão nas respostas (= modo Desligada quando desmarcado) | ligado |
| Ler as respostas automaticamente | fala sozinho quando a resposta termina (= modo Automática) | desligado |

Essas duas opções são as mesmas do menu **Leitura em voz** embaixo da caixa; mudar em um lugar muda no outro.
| Voz | Feminina (F_s4) ou Masculina (M_sm4) | Feminina |
| Velocidade | 1 = normal · 0.8 mais devagar · 1.3 mais rápido | 1 |
| Ler blocos de código | ligado: lê o código; desligado: diz "trecho de código" | desligado |
| ▶ Testar voz | toca uma frase de exemplo | — |
| Modelo do Whisper | tiny / base / small / medium / large-v3-turbo | base |
| Idioma da fala | Português / Inglês / Detectar sozinho | Português |
| Enviar sozinho depois de transcrever | manda a mensagem sem você revisar | desligado |

Qual modelo do Whisper usar (medido num notebook Ryzen 7 3700U, só CPU):

| Modelo | Download | Velocidade | Qualidade |
|---|---|---|---|
| tiny | ~75 MB | muito rápido | erra bastante |
| **base** | ~145 MB | **~3 s para 5 s de fala** (medido) | **boa (recomendado)** |
| small | ~480 MB | ~2 a 3× mais lento que o base | melhor, principalmente em inglês |
| medium / large-v3-turbo | ~1,5 GB | lentos demais para conversa nesta CPU | ótima |

Cada modelo é baixado automaticamente na **primeira vez** que você grava com ele. Só um modelo fica na memória por vez.

---

## 6. Problemas comuns

| Sintoma | Causa e solução |
|---|---|
| 🎤 não aparece | o faster-whisper não está instalado → rode `./iniciar.sh` sem `--minimo` |
| "Não consegui acessar o microfone" | o navegador bloqueou. Clique no cadeado da barra de endereço → Microfone → Permitir, e recarregue |
| 🎤 mostra 🤷 | não detectou fala: gravação curta demais ou silenciosa. Fale mais perto e grave pelo menos 1 s |
| Primeira transcrição demora | está carregando (ou baixando) o modelo. Da segunda em diante fica mais rápido |
| 🔊 não aparece | menu Leitura em voz está em **Desligada**, ou falta a pasta `tts/` ao lado do servidor (veja o terminal: `voz (🔊 pingo)`) |
| "⚠ Voz indisponível" | a pasta `tts/` está incompleta → baixe de novo (2.3) |
| Erro `metadata_errors` | o PyAV 19 não é compatível com o faster-whisper 1.2.1. A página já evita isso convertendo para WAV antes de enviar. Se aparecer, recarregue a página com Ctrl+Shift+R para pegar a versão nova |
| A voz pronuncia inglês errado | limitação do modelo: só português |

---

## 7. Como funciona por dentro

### 🔊 Voz
1. A página cria um *Web Worker* (`/tts/worker.js`) que carrega o dicionário (`lexicon.tsv`) e o modelo (`pingo_edge.wasm`). O navegador guarda esses arquivos em cache.
2. Ao clicar em Ouvir, o texto passa por `textoParaFala()`, que limpa markdown, emojis e links.
3. O worker divide em frases. Para cada uma, ele converte texto → fonemas (dizione) → áudio (wasm) e devolve um `Float32Array` 16 kHz.
4. A página toca cada frase em sequência com a Web Audio API, já começando pela primeira.

Medido aqui: 5,6 s de áudio gerados em 0,28 s (~20× mais rápido que o tempo real).

### 🎤 Transcrição
1. `MediaRecorder` grava em webm/opus.
2. `paraWav16k()` decodifica e reamostra para WAV 16 kHz mono 16 bits, no próprio navegador.
3. `POST /api/stt?model=base&lang=pt` (com o token da página) manda o WAV.
4. O servidor lê o WAV com o módulo `wave` do Python, roda o `WhisperModel(..., device="cpu", compute_type="int8")` com filtro de voz (VAD) e devolve `{ok, text, secs, dur, model}`.

Rotas novas do servidor:
- `GET /tts/...`: serve só arquivos `.js`, `.wasm`, `.json`, `.tsv` e `.md` de dentro de `tts/`. Testado: `../` e `%2e%2e` são recusados.
- `POST /api/stt`: exige o token e o Host/Origin certos, como as outras rotas. Limite de 25 MB.
- `GET /api/status` agora informa `tts` e `stt`.

---

## 8. Testes feitos
- Voz no navegador: carregou em 0,26 s, e 4 frases (5,6 s de áudio) foram geradas em 0,28 s. Botão Ouvir → Parar → volta a Ouvir no fim. Leitura automática depois de uma resposta real do gemma4:e2b.
- Limpeza do texto: "## Teste / **voz** / 🎉" virou "Teste. Olá! Eu sou a voz..." sem símbolos.
- Ida e volta: a voz do pingo foi gravada pelo `MediaRecorder` (webm/opus, o mesmo caminho do microfone), convertida para WAV e transcrita pelo Whisper base **sem nenhum erro**, em 2,8 s ("Quero praticar inglês todos os dias de manhã.").
- Primeira transcrição: 6 s, incluindo 1,4 s para carregar o modelo. As seguintes: ~3 s.
- **Não testado:** gravar com um microfone de verdade (o navegador de testes não tem microfone). O caminho é o mesmo do teste acima, só muda a fonte do áudio.
