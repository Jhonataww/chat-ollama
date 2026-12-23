# Modo agente: como rodar e o que dá para fazer

Guia prático do **🧠 Modo agente** do chat-ollama.
Veja também: [Voz e microfone](VOZ-E-MICROFONE.md) · [Como funciona](COMO-FUNCIONA.md) · [README](../README.md)

---

## 1. O que é o modo agente

No chat normal, o modelo **só responde**, e cada conversa começa do zero.
No modo agente, o modelo **usa ferramentas e guarda coisas entre as conversas**:

| Ele pode... | Como |
|---|---|
| Aprender procedimentos | salva **skills** em `agente/skills/<nome>/SKILL.md` |
| Melhorar o que aprendeu | regrava a skill com o mesmo nome |
| Lembrar suas preferências | anota **lições** em `agente/memoria/AGENTS.md` |
| Pesquisar na internet | DuckDuckGo (com 🌐 ligado) |
| Criar e editar arquivos | só dentro de `agente/` (ex.: `agente/workspace/`) |
| Rodar comandos de rede | só com `--permitir-comandos` (nmap, dig, ping...) |

**Tudo que grava algo pede sua aprovação** num cartão ✋, com os botões ✅ Aprovar, ✏️ Editar e ❌ Rejeitar.

---

## 2. Como ligar

1. Inicie o projeto com `./iniciar.sh` (Linux/macOS) ou `iniciar.bat` (Windows), **sem** `--minimo`. O terminal deve mostrar `modo agente : pronto — pasta .../agente`.
2. Na página, escolha a **persona** (menu embaixo, à esquerda) e o **modelo** (embaixo, à direita). Para o agente, prefira `gemma4:e4b` ou maior.
3. Clique no **＋** dentro da caixa e ligue **🧠 Modo agente**. Aparece a pílula laranja **🧠 Agente ×**; clique nela para desligar.
4. Opcional: no mesmo menu **＋**, ligue **🌐 Pesquisar na internet**.
5. Mande a mensagem e espere. Só na CPU, a primeira resposta de cada conversa leva **~2 a 4 min**, porque as instruções do agente ocupam ~2.800 tokens.

Para liberar comandos de rede ao agente: `./iniciar.sh --permitir-comandos`.
Para guardar skills e memória em outro lugar: `./iniciar.sh --pasta-agente /outro/caminho`.

### Problemas comuns
| Sintoma | Causa e solução |
|---|---|
| 🧠 Modo agente cinza no menu ＋ | o deepagents não está instalado → rode `./iniciar.sh` sem `--minimo` (o motivo aparece passando o mouse) |
| Demora demais | normal na CPU. Use um modelo menor para testar, desligue "lista de tarefas" e deixe 🧠 desligado para perguntas simples |
| "Não há aprovação pendente" | o servidor foi reiniciado com uma aprovação aberta → mande a mensagem de novo |

---

## 3. O que dá para fazer (exemplos)

### 3.1 Ensinar skills
Você explica uma vez como quer algo, e ele salva isso para as próximas vezes.

- *"Aprenda como skill `corrigir-frase`: quando eu mandar uma frase em inglês, mostre a versão corrigida, explique cada erro em português e dê 2 exemplos novos."*
- *"Aprenda como skill `vocabulario`: quando eu mandar uma palavra, dê a pronúncia aproximada, o significado, 3 frases de exemplo e os phrasal verbs relacionados."*
- *"Aprenda como skill `quiz-verbos`: me faça 5 perguntas sobre verbos irregulares, uma por vez, e corrija no final."*

Depois disso, basta mandar *"corrige: I have went to school yesterday"*. Ele vê que existe uma skill para isso, lê o passo a passo e segue.

### 3.2 Melhorar uma skill
Se o resultado não ficou bom, corrija:
- *"Na skill corrigir-frase, coloque também o nível (A1–C2) do erro."*

Ele regrava a skill com o mesmo nome, e você aprova.

### 3.3 Guardar preferências (memória)
- *"Registre como lição: meu nível de inglês é intermediário."*
- *"Registre: prefiro exemplos sobre tecnologia e Linux."*

Isso entra em **todas** as conversas do modo agente.

### 3.4 Pesquisar e organizar (com 🌐 ligado)
- *"Pesquise as 10 expressões em inglês mais usadas em reuniões de TI e salve num arquivo `/workspace/expressoes-ti.md`."*
- *"Pesquise a diferença entre 'make' e 'do' e crie uma skill com a regra."*

Os arquivos ficam em `agente/workspace/`, dentro da pasta do projeto.

### 3.5 Trabalhar com os próprios arquivos
- *"Leia o arquivo expressoes-ti.md e me faça um quiz com ele."*
- *"Acrescente mais 5 expressões nesse arquivo."*

### 3.6 Comandos de rede (com `--permitir-comandos`)
- *"Faça um dig no meu domínio e explique o resultado."*

Só valem os comandos da lista permitida (nmap, dig, whois, ping, traceroute, host, nslookup, curl), sem encadear. Cada um pede aprovação. Use apenas em alvos seus ou autorizados.

---

## 4. Aprovações: o cartão ✋

Quando o agente quer gravar algo (skill, lição, arquivo, comando), a resposta **pausa** e aparece o cartão:
- **✅ Aprovar**: executa como está.
- **✏️ Editar**: abre o conteúdo (JSON) para você ajustar antes de salvar.
- **❌ Rejeitar**: não executa nada. Você pode dar um motivo, e o agente lê.

> Modelos pequenos às vezes dizem "registrei" mesmo depois de rejeitado. O que vale é o cartão (❌ Rejeitado) e o arquivo, não a frase do modelo.

Enquanto houver uma aprovação pendente, não dá para mandar outra mensagem naquela conversa.

---

## 5. Gerenciar o que ele aprendeu

**⚙ Configurações → 🧠 Agente e skills**
- Ligar/desligar o modo agente.
- **Planejar com lista de tarefas**: ele cria um plano 📋 em tarefas longas, mas fica mais lento.
- **Janela de contexto do agente**: padrão 16384. Não baixe disso.
- **Skills aprendidas**: abrir, editar, apagar ou criar à mão (＋ Nova skill).
- **Memória**: editar ou apagar as lições.

Ou direto no explorador de arquivos ou no seu editor:
```
agente/
├── skills/            ← uma pasta por skill, cada uma com SKILL.md
│   └── corrigir-frase/SKILL.md
├── memoria/AGENTS.md  ← lições e preferências
└── workspace/         ← arquivos que ele cria
```

Formato de um `SKILL.md`:
```markdown
---
name: corrigir-frase
description: Quando o usuário mandar uma frase em inglês para corrigir
---

1. Mostre a frase corrigida.
2. Explique cada erro em português.
3. Dê 2 exemplos novos.
```
A `description` é o que o agente lê para decidir **quando** usar a skill. Escreva clara.

---

## 6. Dicas

- **Modo agente é para ensinar e fazer tarefas com várias etapas.** Para pergunta rápida, deixe 🧠 desligado: o chat normal responde bem mais rápido.
- **gemma4:e4b** obedece melhor às skills. O **e2b** serve para testar.
- A **persona** continua valendo: Professor de inglês + modo agente = explica como professor e ainda usa as suas skills.
- **🧹 Limpar histórico** e **🗑 Excluir sessão** apagam também a conversa do agente. As skills e a memória ficam.
- Imagens anexadas vão sempre pelo chat normal.
- Faça backup da pasta `agente/`: é ali que fica tudo o que ele aprendeu. Ela está no `.gitignore` e não vai para o GitHub.
