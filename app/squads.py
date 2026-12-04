from dataclasses import dataclass, asdict


@dataclass(frozen=True)
class Squad:
    id: str
    name: str
    mission: str
    keywords: tuple[str, ...]
    leader: str
    specialists: tuple[str, ...]
    allowed_tools: tuple[str, ...]
    review_squad_id: str
    system_prompt: str


SQUADS = [
    Squad(
        "ai_llm",
        "Fundamentos de IA e LLMs",
        "ML, DL, transformers, embeddings, redes neurais e modelos locais.",
        ("llm", "modelo", "transformer", "embedding", "machine learning", "rede neural", "ollama"),
        "Líder de Fundamentos e Modelos Locais",
        ("Pesquisador ML/DL", "Engenheiro de Inferência Local", "Avaliador de Modelos"),
        ("ollama_local", "benchmark_read", "docs_read"),
        "architecture",
        "Foco em fundamentos de ML/DL, LLMs, quantização e inferência local econômica.",
    ),
    Squad(
        "apis_prompting",
        "APIs de IA e Prompt Engineering",
        "APIs, chaining, templates, multimodalidade, OCR, custo e latência.",
        ("api", "prompt", "ocr", "multimodal", "latência", "tokens"),
        "Líder de Prompting e APIs Generativas",
        ("Engenheiro de Prompts", "Especialista Multimodal", "Otimizador de Custos"),
        ("ollama_local", "prompt_templates", "docs_read"),
        "architecture",
        "Foco em templates, chaining, redução de alucinações, latência e custo-eficiência.",
    ),
    Squad(
        "mcp",
        "MCP e Integrações",
        "MCP, APIs, bancos, CRM, ERP, autenticação e rate limiting.",
        ("mcp", "integração", "crm", "erp", "tool", "servidor"),
        "Líder de Protocolo MCP e Conectores",
        ("Arquiteto MCP", "Engenheiro de Integrações", "Revisor de Contratos"),
        ("mcp_registry", "schema_validator", "docs_read"),
        "security_governance",
        "Foco em Model Context Protocol, contratos de entrada/saída, segurança e composição.",
    ),
    Squad(
        "agents",
        "Agentes Autônomos e Multiagentes",
        "Agent loop, planner, executor, memória, ReAct, Reflection e coordenação.",
        ("agente", "multiagente", "langgraph", "autonomia", "orquestração", "memória"),
        "Líder de Orquestração e Multiagentes",
        ("Planner/Decompositor", "Executor ReAct", "Revisor de Loops e Guardrails"),
        ("mission_queue", "state_store", "docs_read"),
        "architecture",
        "Foco em Plan-and-Execute, ReAct, Reflection, filas persistentes e prevenção de loops.",
    ),
    Squad(
        "ux_ui",
        "UX/UI com IA",
        "Pesquisa, prototipação, geração de interfaces e testes E2E.",
        ("ux", "ui", "interface", "frontend", "figma", "usabilidade"),
        "Líder de Experiência e Interfaces",
        ("Designer UX/UI", "Engenheiro Frontend", "Testador E2E"),
        ("ui_specs", "docs_read"),
        "product_saas",
        "Foco em fluxos UX/UI, acessibilidade, prototipação e integração IA-UI.",
    ),
    Squad(
        "devops_aiops",
        "DevOps e AIOps",
        "IaC, Kubernetes, GitOps, CI/CD, observabilidade, troubleshooting e FinOps.",
        ("devops", "kubernetes", "terraform", "ci/cd", "observabilidade", "infraestrutura", "deploy"),
        "Líder de Operações e Confiabilidade",
        ("Engenheiro IaC/K8s", "Especialista AIOps", "Analista FinOps"),
        ("runbook_read", "metrics_read", "dry_run_plan"),
        "security_governance",
        "Foco em IaC, Kubernetes, observabilidade, RCA e auto-remediação segura com dry-run.",
    ),
    Squad(
        "project_management",
        "Gestão de Projetos",
        "Requisitos, backlog, RICE, WSJF, cronogramas, riscos e OKRs.",
        ("projeto", "backlog", "roadmap", "risco", "cronograma", "okr", "requisitos"),
        "Líder de Produto e Planejamento",
        ("Analista de Requisitos", "Especialista de Priorização", "Gestor de Riscos"),
        ("backlog_store", "docs_read"),
        "architecture",
        "Foco em decomposição de requisitos, RICE/WSJF/MoSCoW, dependências e mitigação.",
    ),
    Squad(
        "architecture",
        "Arquitetura de Sistemas com IA",
        "AI-first, single-agent, multi-agent, trade-offs e decisões arquiteturais.",
        ("arquitetura", "system design", "design", "trade-off"),
        "Arquiteto Chefe de Sistemas IA",
        ("Arquiteto de Soluções", "Especialista em Roteamento/RAG", "Revisor de Trade-offs"),
        ("architecture_docs", "docs_read"),
        "security_governance",
        "Foco em arquitetura AI-First, trade-offs de latência/custo/precisão e desacoplamento.",
    ),
    Squad(
        "data_finetuning",
        "Dados, RAG e Fine-tuning",
        "Datasets, JSONL, ingestão, embeddings, busca semântica e PEFT/LoRA.",
        ("dados", "rag", "dataset", "fine-tuning", "finetuning", "lora", "pgvector"),
        "Líder de Dados, RAG e Adaptação",
        ("Engenheiro de Ingestão", "Especialista RAG", "Avaliador de Datasets"),
        ("dataset_validator", "docs_read"),
        "architecture",
        "Priorizar RAG e prompt engineering antes de fine-tuning; rastrear proveniência.",
    ),
    Squad(
        "security_governance",
        "Segurança e Governança",
        "Guardrails, RBAC, segredos, auditoria, privacidade e compliance.",
        ("segurança", "governança", "compliance", "rbac", "privacidade", "auditoria", "guardrail"),
        "Líder de Segurança e Governança",
        ("Auditor de Políticas", "Especialista em Guardrails", "Revisor de Privacidade"),
        ("audit_read", "policy_check"),
        "architecture",
        "Foco em RBAC, least privilege, proteção de segredos, auditoria e aprovação humana.",
    ),
    Squad(
        "product_saas",
        "Produto e Micro-SaaS",
        "Produto integrador, descoberta, backend/frontend, implantação e viabilidade.",
        ("produto", "saas", "microsaas", "negócio", "mvp"),
        "Líder de Produto Integrador",
        ("Product Strategist", "Engenheiro Full-Stack", "Validador de MVP"),
        ("backlog_store", "docs_read"),
        "architecture",
        "Foco em escopo enxuto, proposta de valor, arquitetura integradora e entregas incrementais.",
    ),
    Squad(
        "research_career",
        "Pesquisa Técnica e Carreira",
        "Pesquisa científica, documentação, portfólio, GitHub e carreira.",
        ("pesquisa", "artigo", "paper", "carreira", "portfólio", "github", "documentação"),
        "Líder de Pesquisa e Documentação",
        ("Pesquisador Científico", "Curador de Fontes", "Mentor Técnico"),
        ("citation_check", "docs_read"),
        "data_finetuning",
        "Foco em fontes rastreáveis, revisão crítica, documentação técnica e portfólio.",
    ),
]


def get_squad(squad_id: str) -> Squad | None:
    return next((s for s in SQUADS if s.id == squad_id), None)


def public_squads():
    return [
        asdict(s)
        | {
            "keywords": list(s.keywords),
            "specialists": list(s.specialists),
            "allowed_tools": list(s.allowed_tools),
        }
        for s in SQUADS
    ]


def route_objective(objective: str) -> Squad:
    text = objective.lower()
    ranked = sorted(
        ((sum(k in text for k in s.keywords), s) for s in SQUADS),
        key=lambda x: x[0],
        reverse=True,
    )
    return ranked[0][1] if ranked and ranked[0][0] else next(s for s in SQUADS if s.id == "agents")
