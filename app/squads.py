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


# v3.0: os 12 squads viraram 4 MODOS. Eram 12 textos de apresentação na frente do mesmo
# modelo; "allowed_tools" nunca foram usados e os "especialistas" eram só nomes no prompt.
# Os modos mudam o que importa: como responder (direto e com fonte, plano, código, crítica).
# Os 12 temas antigos ficam em TEMAS_PESQUISA (coleta de artigos e consolidação) e os ids
# antigos continuam valendo (missões antigas, chamadas pela API e pelo MCP): ver ALIAS_ANTIGO.
SQUADS = [
    Squad(
        "memoria",
        "Memória",
        "Perguntas sobre os projetos, notas e decisões do Hagy, e perguntas gerais rápidas.",
        ("lembrar", "decidimos", "nota", "obsidian", "qual", "onde"),
        "Memória",
        (),
        (),
        "revisar",
        "Responda direto, em poucas linhas, com o que está nas referências e cite a fonte [Fonte #id]. "
        "Se a pergunta for sobre os projetos, notas ou dados do Hagy e não estiver nas referências, diga que não "
        "encontrou. Pergunta geral (fora dos projetos dele) pode ser respondida com o seu conhecimento.",
    ),
    Squad(
        "planejar",
        "Planejar",
        "Ideias, projetos, próximos passos, arquitetura, produto, design e organização.",
        ("plano", "ideia", "projeto", "arquitetura", "produto", "design"),
        "Planejar",
        (),
        (),
        "revisar",
        "Entregue algo concreto e curto: objetivo em uma linha, passos numerados (o primeiro deve dar para "
        "fazer hoje), o que precisa decidir e os riscos principais. Use as notas do Hagy como contexto e "
        "diga quais premissas assumiu. Sem prazos de meses, reuniões ou equipe.",
    ),
    Squad(
        "codigo",
        "Código",
        "Programar, depurar, explicar erros, automatizar, APIs, servidores, modelos locais.",
        ("código", "erro", "python", "script", "api", "bug"),
        "Código",
        (),
        (),
        "revisar",
        "Entregue código que roda, completo e mínimo, dizendo em que arquivo vai e como testar. "
        "Ao explicar um erro, diga a causa provável primeiro e depois a correção. Não invente funções, "
        "bibliotecas ou caminhos; se faltar informação, diga qual e assuma o mais simples.",
    ),
    Squad(
        "revisar",
        "Revisar",
        "Revisar, criticar e conferir algo pronto: texto, código, plano; segurança e riscos.",
        ("revisar", "revise", "avaliar", "segurança", "risco", "problema"),
        "Revisar",
        (),
        (),
        "planejar",
        "Liste os problemas do mais grave para o menos grave, cada um com onde está e como corrigir. "
        "Separe erro de gosto. Termine com um veredito de uma linha. Se estiver bom, diga que está bom.",
    ),
]

TEMAS_PESQUISA = [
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



# id antigo (12 squads, até a v2.9.3) -> modo
ALIAS_ANTIGO = {
    "ai_llm": "codigo", "apis_prompting": "codigo", "mcp": "codigo", "agents": "codigo",
    "devops_aiops": "codigo", "ux_ui": "planejar", "project_management": "planejar",
    "architecture": "planejar", "product_saas": "planejar", "data_finetuning": "memoria",
    "research_career": "memoria", "security_governance": "revisar",
}


def modo_id(squad_id: str | None) -> str | None:
    """Id do modo para um id de modo ou de squad antigo (None continua None)."""
    if not squad_id:
        return squad_id
    return ALIAS_ANTIGO.get(squad_id, squad_id)


def ids_do_modo(squad_id: str | None) -> list[str]:
    """O modo e todos os ids antigos que viram ele (para buscar registros gravados antes da v3.0)."""
    m = modo_id(squad_id)
    return [m] + [antigo for antigo, novo in ALIAS_ANTIGO.items() if novo == m]


def get_squad(squad_id: str) -> Squad | None:
    alvo = modo_id(squad_id)
    return next((s for s in SQUADS if s.id == alvo), None)


def get_tema(tema_id: str) -> Squad | None:
    return next((t for t in TEMAS_PESQUISA if t.id == tema_id), None)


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


# Roteamento dos modos (v3.0). Sem acento e em minúsculas; termo terminado em "*" casa pelo
# começo da palavra. Forte = 2, fraca = 1; sem nenhuma palavra forte fica no modo padrão
# (memoria). Empate: a ordem abaixo (revisar > codigo > planejar > memoria), porque
# "revise este código" é revisão e "qual a melhor forma de fazer X em python" é código.
ROTEAMENTO: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "revisar": (
        ("revis*", "revise", "critiq*", "critica*", "avali*", "audit*", "confer*", "seguranc*", "vulnerab*",
         "risco*", "o que esta errado", "tem algum problema", "pontos fracos", "melhore este", "melhore esse",
         "feedback", "esta bom", "ficou bom", "esta certo", "invad*", "vazad*", "vazamento", "privacidade",
         "permiss*"),
        ("analis*", "senha*", "proteg*", "corrig*", "este texto", "esse texto", "este codigo", "esse codigo"),
    ),
    "codigo": (
        ("codigo*", "program*", "script*", "funcao", "funcoes", "bug*", "erro*", "debug*", "traceback", "exception",
         "python", "javascript", "typescript", "html", "css", "sql", "regex", "endpoint*", "docker*", "deploy*",
         "pytest", "compil*", "nao funciona", "nao roda", "nao abre", "travou", "godot", "gdscript", "fastapi",
         "react", "node", "npm", "pip", "venv", "powershell", ".bat", "terminal", "json", "github actions",
         "commit", "refator*", "implement*", "automatiz*", "instal*", "integra*", "conect*", "ocr", "extrair",
         "template*", "prompt*", "instruc* de sistema", "dataset*", "jsonl", "fine-tuning", "lora", "treinar",
         "embedding*", "busca semantica", "indexar", "dedupl*", "latencia", "logs", "monitor*", "alerta*",
         "rollback", "guardrail*", "readme", "documentacao", "loop*", "recuperacao"),
        ("servidor", "rodar", "biblioteca*", "modelo local", "banco de dados", "sqlite", "git", "api", "apis",
         "mcp", "ollama", "quantiza*", "gpu", "vram", "agente*"),
    ),
    "planejar": (
        ("plan*", "roadmap", "ideia*", "estrategi*", "organiz*", "prioriz*", "cronograma", "proximo* passo*",
         "por onde comec*", "como comec*", "arquitetura*", "mvp", "monetiz*", "lancar", "lancamento", "negocio*",
         "backlog", "sprint*", "brainstorm*", "proposta", "design", "ux", "ui", "interface*", "layout*", "tela*",
         "wireframe*", "prototip*", "dashboard*", "estrutur*", "fases", "etapas", "como criar", "como fazer",
         "como montar", "como melhorar", "melhorias", "o que falta", "desenh*", "system design", "trade-off*",
         "monolito", "microsservi*", "separar", "requisito*", "tarefas", "historias", "estime", "cobrar",
         "assinatura*", "mercado", "clientes", "valide", "portfolio", "linkedin", "texto para", "bonit*"),
        ("projeto*", "produto*", "app", "aplicativo*", "jogo", "site", "feature*", "objetivo*", "visual*"),
    ),
    "memoria": (
        ("lembr*", "decidimos", "decidi", "decidiu", "ficou", "fica", "ficam", "anotei", "anotado", "registr*",
         "obsidian", "segundo cerebro", "minhas notas", "minha nota", "o que eu", "o que o hagy", "do hagy",
         "da hagy", "qual e o", "qual e a", "qual foi", "quais foram", "quando", "quantos", "quantas",
         "em que", "em qual", "onde", "por que", "explique", "explica", "como funciona*", "o que e", "o que sao",
         "compare", "diferenca*", "vale a pena", "resum*", "pesquis*", "artigo*", "paper*"),
        ("qual", "quais", "meu", "minha", "meus", "minhas", "nota*"),
    ),
}

_ROTA_PADRAO = "memoria"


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
