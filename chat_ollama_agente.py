"""Modo agente do chat-ollama: deepagents + LangChain rodando no seu Ollama local.

O agente pode:
  - pesquisar na internet (DuckDuckGo, reaproveita a busca do servidor);
  - APRENDER skills: salva procedimentos reutilizáveis em skills/<nome>/SKILL.md;
  - SE APRIMORAR: atualiza as próprias skills e registra lições em memoria/AGENTS.md;
  - ler e escrever arquivos SÓ dentro da pasta dele (modo virtual: não enxerga o resto do disco);
  - planejar com lista de tarefas (opcional) e rodar comandos de rede (opcional).

Tudo que grava algo (skill, lição, arquivo, apagar, comando) passa por APROVAÇÃO do usuário na página.

Este arquivo é importado pelo chat-ollama-servidor.py. Precisa de:
    pip install deepagents langchain langchain-ollama langgraph ddgs
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterator

from deepagents import create_deep_agent
from deepagents.backends.filesystem import FilesystemBackend
from deepagents.profiles import GeneralPurposeSubagentProfile, HarnessProfile, register_harness_profile
from langchain.agents.middleware import TodoListMiddleware
from langchain.tools import tool
from langchain_ollama import ChatOllama
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

# Perfil enxuto para modelos locais: sem o subagente padrão (ferramenta `task`), sem glob/grep/execute
# e com um prompt-base curto. Nos testes, isso cortou o prompt de ~4.100 para ~2.800 tokens.
register_harness_profile("ollama", HarnessProfile(
    general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
    excluded_tools=frozenset({"glob", "grep", "execute"}),
    base_system_prompt="Você é um agente útil que roda no computador do usuário. Use as ferramentas quando ajudarem e responda de forma objetiva.",
))

INSTRUCOES_AGENTE = """## Como você trabalha (modo agente)
- Responda SEMPRE em português do Brasil.
- Use ferramentas só quando ajudarem. Se já souber responder, responda direto.
{busca}- SKILLS: as suas skills aparecem listadas neste prompt. Antes de uma tarefa, veja se alguma se aplica; se sim, leia o SKILL.md dela com read_file e siga as instruções.
- APRENDER: quando o usuário te ensinar um procedimento, pedir para você aprender algo, ou quando você resolver uma tarefa que provavelmente vai se repetir, salve com `salvar_skill` (nome curto em minúsculas com hífens, descrição de QUANDO usar, instruções passo a passo).
- MELHORAR: se uma skill estiver incompleta ou errada, ou se o usuário te corrigir, atualize a skill com `salvar_skill` usando o MESMO nome.
- LIÇÕES: quando aprender uma preferência do usuário ou algo que deveria fazer diferente da próxima vez, registre com `registrar_aprendizado` em uma frase curta.
- Arquivos: você só enxerga a sua pasta (/skills, /memoria, /workspace). Guarde trabalhos em /workspace.
- Toda gravação (skill, lição, arquivo, comando) passa pela aprovação do usuário. Se ele rejeitar, aceite e siga sem insistir.
"""

FERRAMENTAS_COM_APROVACAO = ("salvar_skill", "registrar_aprendizado", "write_file", "edit_file", "delete", "executar_comando")
MAX_SAIDA_FERRAMENTA = 4000  # caracteres enviados à página por resultado de ferramenta


def _texto(conteudo: Any) -> str:
    """Conteúdo de mensagem do LangChain (str ou lista de partes) -> texto."""
    if isinstance(conteudo, str):
        return conteudo
    if isinstance(conteudo, list):
        return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in conteudo)
    return str(conteudo or "")


def _nome_skill(nome: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", nome.lower().strip()).strip("-")[:64]


class GerenciadorAgente:
    def __init__(self, pasta: Path, ollama_url: str,
                 buscar: Callable[..., tuple[bool, str]], executar: Callable[[str], tuple[bool, str]],
                 comandos_liberados: Callable[[], bool]):
        self.pasta = pasta.resolve()
        for sub in ("skills", "memoria", "workspace"):
            (self.pasta / sub).mkdir(parents=True, exist_ok=True)
        self.memoria = self.pasta / "memoria" / "AGENTS.md"
        if not self.memoria.exists():
            self.memoria.write_text("# Lições aprendidas\n\n", encoding="utf-8")
        self.ollama_url = ollama_url
        self._buscar, self._executar, self._comandos_liberados = buscar, executar, comandos_liberados
        self.checkpointer = InMemorySaver()   # conversa do agente por sessão (thread = id da conversa na página)
        self._cache: dict[str, Any] = {}
        self._lock = threading.Lock()

    # ───────── skills e memória (também usados pelo painel da página) ─────────
    def listar_skills(self) -> list[dict]:
        out = []
        for f in sorted((self.pasta / "skills").glob("*/SKILL.md")):
            txt = f.read_text(encoding="utf-8", errors="replace")
            m = re.search(r"^description:\s*(.+)$", txt, re.M)
            out.append({"nome": f.parent.name, "descricao": m.group(1).strip() if m else "",
                        "alterada": datetime.fromtimestamp(f.stat().st_mtime).strftime("%d/%m/%Y %H:%M")})
        return out

    def ler_skill(self, nome: str) -> str:
        f = self.pasta / "skills" / _nome_skill(nome) / "SKILL.md"
        return f.read_text(encoding="utf-8") if f.exists() else ""

    def gravar_skill_bruta(self, nome: str, conteudo: str) -> str:
        n = _nome_skill(nome)
        if not n:
            raise ValueError("nome de skill inválido")
        if not conteudo.lstrip().startswith("---"):
            conteudo = f"---\nname: {n}\ndescription: (sem descrição)\n---\n\n{conteudo}"
        d = self.pasta / "skills" / n
        d.mkdir(parents=True, exist_ok=True)
        (d / "SKILL.md").write_text(conteudo, encoding="utf-8")
        return n

    def apagar_skill(self, nome: str) -> bool:
        d = self.pasta / "skills" / _nome_skill(nome)
        f = d / "SKILL.md"
        if not f.exists():
            return False
        f.unlink()
        try:
            d.rmdir()   # só remove a pasta se ficou vazia
        except OSError:
            pass
        return True

    def ler_memoria(self) -> str:
        return self.memoria.read_text(encoding="utf-8")

    def gravar_memoria(self, texto: str) -> None:
        self.memoria.write_text(texto, encoding="utf-8")

    def esquecer_conversa(self, thread: str) -> None:
        try:
            self.checkpointer.delete_thread(thread)
        except Exception:
            pass

    # ───────── montagem do agente ─────────
    def _ferramentas(self, p: dict) -> list:
        g = self

        @tool
        def salvar_skill(nome: str, descricao: str, instrucoes: str) -> str:
            """Cria ou ATUALIZA uma skill reutilizável. nome: curto, minúsculas e hífens (ex.: resumir-artigo).
            descricao: QUANDO usar a skill. instrucoes: o passo a passo em markdown. Use o mesmo nome para melhorar uma skill existente."""
            n = _nome_skill(nome)
            if not n:
                return "Nome inválido. Use letras minúsculas, números e hífens."
            existia = (g.pasta / "skills" / n / "SKILL.md").exists()
            desc = " ".join(descricao.split())[:1000]
            g.gravar_skill_bruta(n, f"---\nname: {n}\ndescription: {desc}\n---\n\n{instrucoes.strip()}\n")
            return f"Skill '{n}' {'atualizada' if existia else 'criada'} em /skills/{n}/SKILL.md."

        @tool
        def registrar_aprendizado(licao: str) -> str:
            """Registra uma lição ou preferência do usuário na sua memória permanente (uma frase curta)."""
            licao = " ".join(licao.split())[:500]
            with g.memoria.open("a", encoding="utf-8") as f:
                f.write(f"- ({datetime.now():%d/%m/%Y}) {licao}\n")
            return "Lição registrada na memória."

        ferramentas = [salvar_skill, registrar_aprendizado]

        if p.get("web"):
            @tool
            def buscar_na_internet(consulta: str) -> str:
                """Pesquisa na internet (DuckDuckGo). Use para informação atual, recente ou quando não tiver certeza."""
                ok, texto = g._buscar(consulta, int(p.get("webMax", 5)), int(p.get("webChars", 220)),
                                      str(p.get("webRegion", "br-pt")), int(p.get("webTimeout", 15)))
                return texto if ok else f"A busca falhou: {texto}"
            ferramentas.append(buscar_na_internet)

        if p.get("shell") and self._comandos_liberados():
            @tool
            def executar_comando(linha: str) -> str:
                """Executa UM comando de rede/diagnóstico na máquina do usuário (nmap, dig, whois, ping, traceroute, host, nslookup, curl). Sem encadear comandos."""
                ok, texto = g._executar(linha)
                return texto if ok else f"Comando recusado/falhou: {texto}"
            ferramentas.append(executar_comando)
        return ferramentas

    def _prompt(self, p: dict) -> str:
        persona = str(p.get("persona") or "").strip()
        busca = "- Informação atual, recente ou que muda com o tempo (notícias, preços, versões): use `buscar_na_internet`.\n" if p.get("web") else ""
        licoes = self.ler_memoria().strip()
        partes = [persona, INSTRUCOES_AGENTE.format(busca=busca)]
        if licoes and licoes != "# Lições aprendidas":
            partes.append("## Sua memória (lições aprendidas e preferências do usuário)\n" + licoes)
        return "\n\n".join(x for x in partes if x)

    def _agente(self, p: dict):
        prompt = self._prompt(p)
        chave = json.dumps([p.get("model"), prompt, bool(p.get("web")), bool(p.get("shell")), bool(p.get("todo")),
                            p.get("think"), p.get("numCtx"), p.get("numPredict"), p.get("temperature"), p.get("keepAlive"),
                            p.get("webMax"), p.get("webChars"), p.get("webRegion"), p.get("webTimeout")], ensure_ascii=False)
        with self._lock:
            if chave in self._cache:
                return self._cache[chave]
            modelo = ChatOllama(
                model=str(p.get("model") or "gemma4:e4b"), base_url=self.ollama_url,
                num_ctx=int(p.get("numCtx", 16384)), num_predict=int(p.get("numPredict", 1536)),
                temperature=float(p.get("temperature", 0.7)), keep_alive=str(p.get("keepAlive", "30m")),
                reasoning=p.get("think") if isinstance(p.get("think"), bool) else None,
            )
            ferramentas = self._ferramentas(p)
            nomes = {getattr(t, "name", "") for t in ferramentas} | {"write_file", "edit_file", "delete"}
            agente = create_deep_agent(
                model=modelo, tools=ferramentas, system_prompt=prompt,
                backend=FilesystemBackend(root_dir=self.pasta, virtual_mode=True),
                skills=["/skills/"],
                middleware=[TodoListMiddleware()] if p.get("todo") else (),
                checkpointer=self.checkpointer,
                interrupt_on={n: True for n in FERRAMENTAS_COM_APROVACAO if n in nomes},
            )
            if len(self._cache) > 8:
                self._cache.clear()
            self._cache[chave] = agente
            return agente

    # ───────── execução com streaming de eventos ─────────
    def conversar(self, thread: str, mensagem: str, historico: list[dict], p: dict) -> Iterator[dict]:
        agente = self._agente(p)
        cfg = {"configurable": {"thread_id": thread}}
        estado = agente.get_state(cfg)
        if estado.interrupts:   # há uma aprovação esperando: mostra de novo em vez de rodar
            yield self._evento_interrupcao(estado.interrupts[0], pendente=True)
            return
        msgs = [] if estado.values.get("messages") else [
            {"role": m["role"], "content": m["content"]} for m in historico if m.get("role") in ("user", "assistant") and m.get("content")]
        msgs.append({"role": "user", "content": mensagem})
        yield from self._rodar(agente, {"messages": msgs, "skills_metadata": None}, cfg)

    def continuar(self, thread: str, decisoes: list[dict], p: dict) -> Iterator[dict]:
        agente = self._agente(p)
        cfg = {"configurable": {"thread_id": thread}}
        if not agente.get_state(cfg).interrupts:
            yield {"type": "error", "message": "Não há aprovação pendente nesta conversa (o servidor pode ter sido reiniciado)."}
            return
        yield from self._rodar(agente, Command(resume={"decisions": decisoes}), cfg)

    @staticmethod
    def _evento_interrupcao(itr, pendente: bool = False) -> dict:
        v = itr.value if isinstance(itr.value, dict) else {}
        return {"type": "interrupt", "id": getattr(itr, "id", ""), "pendente": pendente,
                "actions": [{"name": a.get("name"), "args": a.get("args", {})} for a in v.get("action_requests", [])],
                "allowed": [r.get("allowed_decisions", ["approve", "reject"]) for r in v.get("review_configs", [])]}

    def _rodar(self, agente, entrada, cfg) -> Iterator[dict]:
        nomes_por_id: dict[str, str] = {}
        for modo, pedaco in agente.stream(entrada, cfg, stream_mode=["messages", "updates"]):
            if modo == "messages":
                msg, meta = pedaco
                if meta.get("langgraph_node") != "model":
                    continue
                pensamento = (getattr(msg, "additional_kwargs", None) or {}).get("reasoning_content")
                if pensamento:
                    yield {"type": "thinking", "text": pensamento}
                texto = _texto(getattr(msg, "content", ""))
                if texto:
                    yield {"type": "token", "text": texto}
                continue
            for no, upd in (pedaco or {}).items():
                if no == "__interrupt__":
                    if upd:
                        yield self._evento_interrupcao(upd[0])
                    continue
                if not isinstance(upd, dict):
                    continue
                if isinstance(upd.get("todos"), list):
                    yield {"type": "todos", "todos": [{"content": t.get("content", ""), "status": t.get("status", "")} for t in upd["todos"]]}
                msgs = upd.get("messages")
                msgs = msgs if isinstance(msgs, list) else ([msgs] if msgs else [])
                for m in msgs:
                    for tc in getattr(m, "tool_calls", None) or []:
                        nomes_por_id[tc.get("id", "")] = tc.get("name", "")
                        yield {"type": "tool_call", "id": tc.get("id", ""), "name": tc.get("name", ""), "args": tc.get("args", {})}
                    if getattr(m, "type", "") == "tool":
                        conteudo = _texto(m.content)
                        yield {"type": "tool_result", "id": getattr(m, "tool_call_id", ""),
                               "name": getattr(m, "name", "") or nomes_por_id.get(getattr(m, "tool_call_id", ""), ""),
                               "ok": getattr(m, "status", "success") != "error",
                               "text": conteudo[:MAX_SAIDA_FERRAMENTA]}
        estado = agente.get_state(cfg)
        if estado.interrupts:
            return  # a página mostra os botões de aprovação; a resposta continua em /api/agent/resume
        final = ""
        for m in reversed(estado.values.get("messages", [])):
            if getattr(m, "type", "") == "ai" and not getattr(m, "tool_calls", None):
                final = _texto(m.content).strip()
                break
        yield {"type": "done", "text": final}
