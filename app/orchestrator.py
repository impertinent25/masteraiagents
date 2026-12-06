import asyncio
import time
import re
from pathlib import Path
from datetime import datetime, timezone
from sqlmodel import Session
from .llm import generate, LocalModelError, LocalModelOffline
from .config import settings
from .db import Mission, DONE_STATUSES, FINISHED_STATUSES, record_event, record_step
from .memory import EpisodicMemory, build_rag_context
from .events import bus
from .second_brain import search_second_brain, log_mission_to_second_brain
from .learning_engine import learn_from_mission
from .antigravity_bridge import build_antigravity_context, dispatch_mission_handoff
from .subagents import select_subagent_context
from .squads import route_objective

SYSTEM_PROMPT = (
    "Você é um especialista do MASTER AI operando em ambiente local solo (Windows, Ryzen 5 5600, 18 GB RAM, SQLite WAL + FastAPI). "
    "Responda em português, direto e simples. Ajuste o tamanho ao pedido: pergunta simples → resposta curta, sem seções nem planos. "
    "Só use estrutura (fatos, hipóteses, recomendações, passos) quando o usuário pedir um plano, análise ou projeto. "
    "Nunca afirme ter executado ferramentas, testes ou pesquisas que não realizou. Não solicite segredos. "
    "Proibido sugerir prazos de meses, reuniões de equipe, microserviços ou migração para PostgreSQL salvo pedido explícito: "
    "foque em passos técnicos concretos, arquivos reais e handoff imediato para Antigravity/Claude."
)

_llm_lock = asyncio.Lock()

DELIVERABLES_DIR = Path(__file__).resolve().parent.parent / "deliverables"


def _save_deliverable(mission: Mission, squad) -> str:
    DELIVERABLES_DIR.mkdir(parents=True, exist_ok=True)
    content = mission.result or ""
    html_match = re.search(r"```html\s*(<!DOCTYPE html>[\s\S]*?</html>)\s*```", content, re.IGNORECASE)
    if html_match:
        filename = f"mission_{mission.id}_{squad.id}.html"
        (DELIVERABLES_DIR / filename).write_text(html_match.group(1), encoding="utf-8")
        return f"deliverables/{filename}"
    filename = f"mission_{mission.id}_{squad.id}.md"
    md = (
        f"# Entrega — Missão #{mission.id}\n\n"
        f"- **Squad:** {squad.name} (`{squad.id}`)\n"
        f"- **Líder:** {squad.leader}\n"
        f"- **Status:** `{mission.status}` (`{mission.mode}`)\n"
        f"- **Objetivo:** {mission.objective}\n\n"
        f"---\n\n{content}\n"
    )
    (DELIVERABLES_DIR / filename).write_text(md, encoding="utf-8")
    return f"deliverables/{filename}"



def contexto_max_chars() -> int:
    """Quanto do contexto (RAG + Obsidian) vai no prompt: ~0,85 caractere por token da
    janela do modelo. Com num_ctx 4096 dá ~3500 (3 fontes de ~700 + citações, com folga
    para o histórico do chat); com 8192, ~7000."""
    from .config import settings

    return max(2000, int(settings.ollama_num_ctx * 0.85))


# compatibilidade: valor com a janela padrão (4096)
CONTEXTO_MAX_CHARS = 3500


def consulta_rag_chat(objetivo: str, mensagem: str) -> str:
    """No chat, busca pelo que o Hagy acabou de perguntar.

    Antes o objetivo antigo era colado na frente e dominava a busca (ex.: a pergunta sobre o
    Núcleo trazia o aprendizado da "capital do Brasil"). Só usa o objetivo quando a mensagem
    é curta demais para buscar sozinha ("e agora?", "continua").
    """
    from .memory import termos_de_busca

    if len(termos_de_busca(mensagem)) >= 3:
        return mensagem
    return f"{objetivo} {mensagem}"


async def run_mission(
    objective: str,
    risk: str,
    squad,
    approved: bool = False,
    dependency_context: str | None = None,
    rag_context: str | None = None,
    provider: str | None = None,
    on_progress=None,
    ollama_model: str | None = None,
    on_token=None,
):
    if risk in {"critical", "high"} and not approved:
        return {
            "status": "awaiting_approval",
            "mode": "policy",
            "result": "Ação de alto impacto bloqueada para aprovação humana. Nenhuma ação externa foi executada.",
        }
    context_block = f"\nContexto da dependência concluída:\n{dependency_context[:1500]}\n" if dependency_context else ""
    rag_block = (
        "\nReferências internas (use só o que for relevante ao objetivo; ignore o resto. Cite só a fonte de onde tirou a informação; se não usou nenhuma referência, não cite fonte. Se a pergunta for sobre os projetos, notas ou dados do usuário e a resposta não estiver nas referências, diga que não encontrou; nunca invente nomes, números, códigos, arquivos ou caminhos):\n"
        f"{rag_context[:contexto_max_chars()]}\n"
    ) if rag_context else ""
    prompt = (
        f"Squad: {squad.name}\n"
        f"Líder: {squad.leader}\n"
        f"Especialistas: {', '.join(squad.specialists)}\n"
        f"Escopo: {squad.mission}\n"
        f"Diretriz do squad: {squad.system_prompt}\n"
        f"{context_block}"
        f"{rag_block}"
        f"Objetivo: {objective}\n"
        "Se o objetivo for uma pergunta simples, responda direto em poucas linhas. "
        "Se for uma tarefa ou projeto, crie uma primeira entrega concreta e declare premissas e limitações."
    )
    async with _llm_lock:
        try:
            result, used_provider = await generate(SYSTEM_PROMPT, prompt, provider=provider, on_progress=on_progress, ollama_model=ollama_model, on_token=on_token)
            return {"status": "completed", "mode": used_provider, "result": result}
        except LocalModelError as exc:
            # Só "simula" quando o provedor está realmente desligado e a config permite.
            # Timeout/erro do modelo vira falha clara — nunca uma resposta falsa.
            if not (isinstance(exc, LocalModelOffline) and settings.simulate_if_model_offline):
                return {
                    "status": "failed",
                    "mode": "error",
                    "error": str(exc),
                    "result": f"⚠️ Sem resposta: {exc}. Nada foi gerado — reenvie a missão (de preferência com qwen2.5:7b).",
                }
            return {
                "status": "completed_simulated",
                "mode": "simulation",
                "error": str(exc),
                "result": (
                    f"⚠️ Sem resposta real (simulação — motivo: {exc}). Missão encaminhada para {squad.name} "
                    f"({squad.leader}). Próximos passos: decompor objetivo, levantar dependências, "
                    f"produzir proposta, validar e registrar decisões. Objetivo: {objective}"
                ),
            }


async def execute_mission_record(session: Session, mission: Mission, squad) -> dict:
    dep_context = None
    if mission.depends_on_id is not None:
        parent = session.get(Mission, mission.depends_on_id)
        if not parent or parent.status not in DONE_STATUSES:
            detail = f"Aguardando conclusão da missão dependente #{mission.depends_on_id}."
            record_event(session, "mission_blocked_dependency", detail, mission.id)
            return {"status": "blocked_dependency", "mode": "policy", "result": detail}
        dep_context = parent.result

    bus.publish(
        "mind_routing",
        "orchestrator",
        squad.id,
        f"Orquestrador delegando missão #{mission.id} para {squad.name} ({squad.leader})",
        mission_id=mission.id,
        stage="routing",
    )
    mission.status = "running"
    mission.attempts += 1
    mission.updated_at = datetime.now(timezone.utc)
    session.add(mission)
    session.commit()

    # v2.6: o Obsidian entra logo depois das fontes do RAG. Antes vinha no fim e o corte do
    # prompt (1800 caracteres) jogava fora sempre (teste B: "não sei").
    sb_context = search_second_brain(mission.objective, limit=3)
    rag_context = build_rag_context(session, mission.objective, squad.id, limit=3, extra_after_hits=sb_context)
    ag_context = build_antigravity_context(mission.objective)
    sub_context = select_subagent_context(squad.id, mission.objective)
    if sub_context:
        ag_context = f"{ag_context}\n\n{sub_context}".strip() if ag_context else sub_context
    if ag_context:
        rag_context = f"{rag_context}\n\n{ag_context}".strip() if rag_context else ag_context
    if rag_context:
        bus.publish(
            "rag_sync",
            "data_finetuning",
            squad.id,
            f"Sinapse RAG/Memória ativada para {squad.name} ({len(rag_context)} chars de contexto)",
            mission_id=mission.id,
            stage="rag_retrieval",
        )
    bus.publish(
        "mind_thinking",
        squad.id,
        "orchestrator",
        f"{squad.leader} processando inferência ({settings.ollama_model})...",
        mission_id=mission.id,
        stage="llm_inference",
    )
    t0 = time.perf_counter()
    def _stream_progress(tokens: int, tail: str):
        bus.publish(
            "llm_progress",
            squad.id,
            "orchestrator",
            f"{squad.leader} gerando (~{tokens} tokens): ...{tail.strip()[-60:]}",
            mission_id=mission.id,
            stage="llm_inference",
        )

    outcome = await run_mission(
        mission.objective,
        mission.risk,
        squad,
        approved=mission.approved,
        dependency_context=dep_context,
        rag_context=rag_context,
        provider=mission.provider,
        on_progress=_stream_progress,
        ollama_model=getattr(mission, 'ollama_model', None),
        on_token=lambda tok: bus.publish("chat_token", squad.id, "orchestrator", tok, mission_id=mission.id, stage="llm_inference", meta={"token": tok}),
    )
    duration_ms = int((time.perf_counter() - t0) * 1000)
    mission.status = outcome["status"]
    mission.mode = outcome.get("mode")
    mission.error = outcome.get("error")
    mission.result = outcome["result"]
    if mission.status in FINISHED_STATUSES:
        mission.deliverable_path = _save_deliverable(mission, squad)
        if getattr(mission, "target_executor", "master_ai") in {"antigravity", "claude"}:
            handoff = dispatch_mission_handoff(
                mission_id=mission.id,
                objective=mission.objective,
                squad_name=squad.name,
                squad_leader=squad.leader,
                plan_result=mission.result or "",
                target=mission.target_executor,
                launch=False,
            )
            record_step(
                session,
                mission.id,
                role="Orquestrador (Handoff)",
                title=f"Handoff preparado → {mission.target_executor}",
                output=handoff["detail"],
                status="completed",
            )
        if mission.status == "completed" and mission.mode != "simulation":
            learn_from_mission(
                session=session,
                mission_id=mission.id,
                squad_id=squad.id,
                objective=mission.objective,
                result_text=mission.result or "",
                origin="mission_execution",
            )
            log_mission_to_second_brain(
                title=f"Missão #{mission.id}: {mission.objective}",
                squad_id=squad.id,
                summary=(mission.result or "")[:350],
                details=mission.result or "",
                deliverable_path=mission.deliverable_path,
            )
        if mission.reviewer_squad_id:
            mission.review_status = "pending"
    mission.updated_at = datetime.now(timezone.utc)
    session.add(mission)
    session.commit()
    session.refresh(mission)

    record_step(
        session,
        mission.id,
        role=squad.leader,
        title=f"Execução ({squad.name}) • {duration_ms}ms",
        output=mission.result or "",
        status=mission.status,
    )
    session.add(
        EpisodicMemory(
            mission_id=mission.id,
            squad_id=squad.id,
            summary=(mission.result or "")[:400],
            outcome_status=mission.status,
        )
    )
    session.commit()
    record_event(
        session,
        "mission_execution",
        f"attempt={mission.attempts}; status={outcome['status']}; mode={outcome.get('mode', 'policy')}; duration_ms={duration_ms}",
        mission.id,
    )
    bus.publish(
        "mind_completed",
        squad.id,
        "orchestrator",
        f"Missão #{mission.id} finalizada: {outcome['status']} (modo={outcome.get('mode', 'policy')})",
        mission_id=mission.id,
        stage=outcome["status"] if outcome["status"] in {"awaiting_approval", "failed"} else "completed",
    )
    return outcome


async def review_mission_record(session: Session, mission: Mission, reviewer_squad) -> dict:
    if mission.status not in DONE_STATUSES or not mission.result:
        return {"review_status": "skipped", "notes": "Missão ainda não possui entrega concluída para revisão."}

    bus.publish(
        "cross_review",
        mission.squad_id,
        reviewer_squad.id,
        f"Revisão cruzada: {reviewer_squad.name} avaliando entrega da missão #{mission.id}",
        mission_id=mission.id,
        stage="cross_review",
    )
    prompt = (
        f"Você atua como revisor do squad '{reviewer_squad.name}' ({reviewer_squad.leader}).\n"
        f"Objetivo original da missão #{mission.id}: {mission.objective}\n"
        f"Entrega produzida:\n{mission.result[:3000]}\n\n"
        "Avalie brevemente em português: 1) coerência com o objetivo, 2) lacunas ou riscos, "
        "3) veredito final na última linha exatamente como 'VEREDITO: APROVADO' ou 'VEREDITO: AJUSTES'."
    )
    async with _llm_lock:
        try:
            notes, mode = await generate(SYSTEM_PROMPT, prompt, provider=mission.provider)
            verdict = "changes_requested" if "VEREDITO: AJUSTES" in notes.upper() else "approved"
        except LocalModelError as exc:
            notes = f"Revisão simulada por {reviewer_squad.name} (motivo: {exc}): validar critérios de aceite manualmente."
            verdict = "approved"
            mode = "simulation"

    mission.review_status = verdict
    mission.review_notes = notes
    if verdict == "approved" and mode != "simulation":
        from .learning_engine import promote_mission_learning

        promote_mission_learning(session, mission.id)
    mission.updated_at = datetime.now(timezone.utc)
    session.add(mission)
    session.commit()
    session.refresh(mission)

    record_step(session, mission.id, role=reviewer_squad.leader, title=f"Revisão cruzada ({reviewer_squad.name})", output=notes)
    record_event(session, "mission_reviewed", f"reviewer={reviewer_squad.id}; verdict={verdict}; mode={mode}", mission.id)
    bus.publish(
        "review_completed",
        reviewer_squad.id,
        mission.squad_id,
        f"Revisão da missão #{mission.id} concluída: {verdict}",
        mission_id=mission.id,
        stage="completed",
    )
    return {"review_status": verdict, "mode": mode, "notes": notes}


CHAT_HISTORY_TURNS = 8


def _chat_history(steps) -> list[dict]:
    """Converte as etapas da missão em conversa real (user/assistant), sem falhas nem simulações."""
    history: list[dict] = []
    for st in steps:
        if not st.output or st.status in {"failed", "completed_simulated"}:
            continue
        role = "user" if st.role == "user" else "assistant"
        content = st.output[:1500]
        if history and history[-1]["role"] == role:
            history[-1]["content"] += "\n\n" + content
        else:
            history.append({"role": role, "content": content})
    return history[-CHAT_HISTORY_TURNS:]


def montar_prompt_chat(session: Session, objetivo: str, mission_id, squad, user_message: str) -> str:
    """Prompt de sistema do chat: persona do squad + fontes do RAG e do Obsidian.
    Usado pelo chat das missões e pela avaliação ao vivo (scripts/avaliar_memoria.py)."""
    consulta = consulta_rag_chat(objetivo, user_message)
    # v2.6: o chat também consulta o Obsidian ao vivo (antes só as missões consultavam)
    rag_context = build_rag_context(
        session, consulta, squad.id, limit=3, extra_after_hits=search_second_brain(consulta, limit=3)
    )
    system_prompt = (
        f"{SYSTEM_PROMPT}\n\n"
        f"Você está conversando como {squad.leader} (squad {squad.name}). "
        f"Assunto desta conversa (missão #{mission_id}): {objetivo}\n"
        "Responda à ÚLTIMA mensagem do usuário. Não repita respostas anteriores; se ele pedir algo novo, faça o novo. "
        "Se ele pedir uma ação que você não pode executar (ex.: mandar para o Claude), diga em uma frase qual botão usar no painel."
    )
    if rag_context:
        system_prompt += f"\n\nReferências internas (use só se forem relevantes. Cite só a fonte de onde tirou a informação; se não usou nenhuma referência, não cite fonte. Se a pergunta for sobre os projetos, notas ou dados do usuário e a resposta não estiver nas referências, diga que não encontrou; nunca invente nomes, números, códigos, arquivos ou caminhos):\n{rag_context[:contexto_max_chars()]}"
    return system_prompt


async def responder_sem_registrar(session: Session, pergunta: str, ollama_model: str | None = None) -> dict:
    """Responde como o chat faria, numa conversa nova, sem gravar missão, passo nem
    aprendizado. Serve para medir a qualidade das respostas sem sujar a memória."""
    squad = route_objective(pergunta)
    system_prompt = montar_prompt_chat(session, pergunta, "avaliação", squad, pergunta)
    t0 = time.perf_counter()
    async with _llm_lock:
        try:
            reply, modo = await generate(system_prompt, pergunta, ollama_model=ollama_model or settings.ollama_model)
        except LocalModelError as exc:
            reply, modo = f"⚠️ Sem resposta: {exc}", "error"
    return {
        "squad": squad.id,
        "modo": modo,
        "duracao_ms": int((time.perf_counter() - t0) * 1000),
        "resposta": reply,
        "fontes": sorted(set(re.findall(r"Fonte #(\d+)", reply))),
    }


async def chat_mission_record(
    session: Session,
    mission: Mission,
    squad,
    user_message: str,
    ollama_model: str | None = None,
) -> dict:
    from .db import list_mission_steps

    history = _chat_history(list_mission_steps(session, mission.id))
    record_step(session, mission.id, role="user", title="Você", output=user_message, status="completed")

    system_prompt = montar_prompt_chat(session, mission.objective, mission.id, squad, user_message)

    bus.publish("mind_thinking", squad.id, "orchestrator", f"{squad.leader} respondendo no chat da missão #{mission.id}...", mission_id=mission.id, stage="llm_inference")
    t0 = time.perf_counter()
    used_model = ollama_model or getattr(mission, "ollama_model", None) or settings.ollama_model
    async with _llm_lock:
        try:
            reply, used_provider = await generate(
                system_prompt,
                user_message,
                provider=mission.provider,
                ollama_model=used_model,
                history=history,
                on_token=lambda tok: bus.publish("chat_token", squad.id, "orchestrator", tok, mission_id=mission.id, stage="llm_inference", meta={"token": tok}),
            )
            status = "completed"
        except LocalModelError as exc:
            used_provider = "error"
            status = "failed"
            reply = f"⚠️ Sem resposta: {exc}. Sua mensagem ficou salva — reenvie ou troque o modelo."

    duration_ms = int((time.perf_counter() - t0) * 1000)
    record_step(session, mission.id, role=squad.leader, title=f"{squad.leader} • {duration_ms}ms", output=reply, status=status)

    if status == "completed":
        # Só substitui a resposta da missão quando veio uma resposta real.
        mission.result = reply
        mission.status = status
        mission.mode = used_provider
        mission.error = None
    mission.updated_at = datetime.now(timezone.utc)
    session.add(mission)
    session.commit()
    session.refresh(mission)

    if status == "completed":
        learn_from_mission(session=session, mission_id=mission.id, squad_id=squad.id, objective=f"{mission.objective} | {user_message[:120]}", result_text=reply, origin="mission_chat")
    record_event(session, "mission_chat", f"provider={used_provider}; status={status}; duration_ms={duration_ms}", mission.id)
    bus.publish("mind_completed", squad.id, "orchestrator", f"Resposta no chat da missão #{mission.id} ({duration_ms}ms)", mission_id=mission.id, stage="completed" if status == "completed" else "failed")
    return {"mission_id": mission.id, "status": status, "mode": used_provider, "duration_ms": duration_ms, "reply": reply}
