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


# Vocabulário de roteamento (v2.7). Sem acento e em minúsculas; termo terminado em "*"
# casa pelo começo da palavra ("integra*" pega integrar/integração). Palavra forte (peso 2)
# indica a intenção do pedido; fraca (peso 1) só ajuda a desempatar. Antes o roteamento
# contava pedaços de palavra ("ui" casava dentro de "construir", "api" dentro de
# "capital") e acertava 56% dos pedidos de teste (21% em frases novas).
ROTEAMENTO: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "ai_llm": (
        ("llm*", "transformer*", "quantiza*", "rede neural", "redes neurais", "machine learning", "deep learning",
         "ollama", "qwen*", "llama*", "mistral", "deepseek*", "gguf", "modelo local", "modelos locais", "inferencia",
         "placa de video", "vram", "gpu", "parametros", "bilhoes de parametros", "raciocinio"),
        ("modelo*", "embedding*", "atencao", "ia"),
    ),
    "apis_prompting": (
        ("prompt*", "ocr", "multimodal*", "tokens", "latencia", "few-shot", "template*", "chaining", "alucina*",
         "inventar", "instrucoes de sistema", "instrucao de sistema", "system prompt", "demorando", "custo de tokens"),
        ("api", "apis", "openai", "anthropic", "gemini", "custo*", "resposta*", "assistente"),
    ),
    "mcp": (
        ("mcp", "model context protocol", "conector*", "conectar", "integra*", "crm", "erp", "webhook*", "oauth"),
        ("servidor", "tool*", "ferramenta*", "google drive", "notion", "slack", "telegram", "planilha*", "api"),
    ),
    "agents": (
        ("multiagente*", "multi-agente*", "langgraph", "react", "planner", "executor", "loop*", "orquestra*", "autonom*",
         "reflection", "crewai", "autogen",),
        ("agente*", "memoria*", "etapas", "missao", "missoes"),
    ),
    "ux_ui": (
        ("ux", "ui", "interface*", "frontend", "figma", "usabilidade", "layout*", "tela", "telas", "botao", "botoes",
         "prototip*", "acessibilidade", "contraste", "wireframe*", "design system", "responsiv*", "tema escuro",
         "dashboard*", "arte*", "assets", "logo*", "interativ*", "intuitiv*", "animac*", "icone*"),
        ("pagina*", "site", "formulario*", "visual*", "cores", "design", "bonito", "celular", "painel", "react.js", "reactjs"),
    ),
    "devops_aiops": (
        ("devops", "kubernetes", "k8s", "terraform", "ci/cd", "docker*", "deploy*", "observabilidade", "monitora*",
         "logs", "alerta*", "vercel", "github actions", "infraestrutura", "producao", "caiu", "fora do ar", "rollback",
         "backup*", "uptime", "travar", "reinicio"),
        ("servidor", "nuvem", "cloud", "no ar", "automatiz*"),
    ),
    "project_management": (
        ("backlog", "roadmap", "cronograma*", "okr*", "rice", "wsjf", "prioriz*", "sprint*",
         "quebre", "prazo*", "risco*", "historias", "estime", "entregas", "planejar"),
        ("projeto*", "planej*", "ideias", "proxima versao", "feature", "requisito*", "melhoria*", "tarefa*"),
    ),
    "architecture": (
        ("arquitetura*", "system design", "trade-off*", "trade off", "monolito", "microsservi*", "escal*",
         "componentes"),
        ("design", "componente*", "banco", "fila*", "sistema", "backend"),
    ),
    "data_finetuning": (
        ("rag", "dataset*", "jsonl", "fine-tuning", "finetun*", "lora", "pgvector", "embedding*", "busca semantica",
         "recuperacao", "dedupl*", "vetor*", "vetorial", "chunk*", "pedacos", "indexar", "treinar o modelo",
         "obsidian", "segundo cerebro", "base de conhecimento", "ingest*", "aprend*", "aliment*"),
        ("dados", "trein*", "indice*", "busca", "pipeline", "conhecimento", "notas"),
    ),
    "security_governance": (
        ("seguranc*", "governanc*", "compliance", "conformidade", "lgpd", "gdpr", "rbac", "privacidade", "auditoria",
         "guardrail*", "senha*", "vazad*", "vazamento", "segredo*", "permiss*", "proteg*", "invad*", "invas*",
         "ataque*", "criptograf*", "tunel"),
        ("acesso", "acessar", "de fora", "chave*"),
    ),
    "product_saas": (
        ("saas", "microsaas", "micro-saas", "mvp", "assinatura*", "cobrar", "monetiz*", "mercado", "cliente*",
         "pagantes", "preco*", "pricing", "plano premium", "lancar", "negocio*"),
        ("produto*", "app", "vender", "valide", "ideia", "aplicativo*"),
    ),
    "research_career": (
        ("pesquis*", "artigo*", "paper*", "carreira", "portfolio", "curriculo", "emprego", "documentacao",
         "documente", "readme", "referencia*", "cientific*", "arxiv", "estado da arte", "linkedin"),
        ("github", "resum*", "texto", "recentes"),
    ),
}

_ROTA_PADRAO = "agents"


def _sem_acento(texto: str) -> str:
    import unicodedata

    t = unicodedata.normalize("NFKD", (texto or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _padrao(termo: str):
    import re

    prefixo = termo.endswith("*")
    base = re.escape(termo.rstrip("*"))
    return re.compile(r"(?<![\w/-])" + base + (r"[\w-]*" if prefixo else r"(?![\w-])"))


_PADROES = {
    sid: ([_padrao(t) for t in fortes], [_padrao(t) for t in fracas]) for sid, (fortes, fracas) in ROTEAMENTO.items()
}


def pontuar_rotas(objective: str) -> dict[str, float]:
    """Nota de cada squad para o pedido: 2 por palavra forte e 1 por fraca (cada termo conta uma vez)."""
    texto = _sem_acento(objective)
    notas = {}
    for sid, (fortes, fracas) in _PADROES.items():
        notas[sid] = 2.0 * sum(bool(p.search(texto)) for p in fortes) + sum(bool(p.search(texto)) for p in fracas)
    return notas


def route_objective(objective: str) -> Squad:
    notas = pontuar_rotas(objective)
    melhor = max(notas.values()) if notas else 0
    por_id = {s.id: s for s in SQUADS}
    # uma palavra fraca sozinha (ex.: "resumo") não basta para tirar do squad padrão
    if melhor < 2:
        return por_id[_ROTA_PADRAO]
    empatados = [sid for sid, n in notas.items() if n == melhor]
    # empate: fica com o squad que tem mais palavras fortes; depois, a ordem da lista
    if len(empatados) > 1:
        texto = _sem_acento(objective)
        fortes = {sid: sum(bool(p.search(texto)) for p in _PADROES[sid][0]) for sid in empatados}
        empatados.sort(key=lambda sid: -fortes[sid])
    return por_id[empatados[0]]
