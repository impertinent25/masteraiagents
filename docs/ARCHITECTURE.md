# MASTER AI — arquitetura

## Diretrizes
- Local-first: inferência e persistência no ambiente do usuário.
- Modelos abertos servidos inicialmente pelo Ollama.
- Supervisor central mantém o estado e encaminha missões.
- Squads especializadas compartilham memória coletiva com proveniência.
- Eventos e decisões devem ser auditáveis.
- Autonomia limitada por políticas, escopo, tempo, tentativas e permissões.

## Squads
1. Fundamentos de IA e LLMs
2. APIs de IA e Prompt Engineering
3. MCP e Integrações
4. Agentes Autônomos e Multiagentes
5. UX/UI com IA
6. DevOps e AIOps
7. Gestão de Projetos
8. Arquitetura de Sistemas com IA
9. Dados, RAG e Fine-tuning
10. Segurança e Governança
11. Produto e Micro-SaaS
12. Pesquisa Técnica e Carreira

## Evolução arquitetural
MVP: FastAPI + SQLite + Ollama + roteamento determinístico + auditoria.
Fase seguinte: LangGraph com nós planner/router/specialist/reviewer/memory-writer, PostgreSQL e pgvector.
Depois: Redis para filas, RAG com fontes versionadas, MCP com permissões por ferramenta, Next.js, OpenTelemetry/Grafana e workflows duráveis.

## Memória
- Operacional: estado das missões.
- Episódica: experiências e resultados.
- Semântica: conhecimento validado via RAG/pgvector.
- Procedural: playbooks aprovados.
- Coletiva: conhecimento compartilhado entre squads, com versão e proveniência.

## Política de autonomia
Leitura/análise dentro do workspace: permitida.
Escrita: apenas workspace autorizado, com diff.
Comandos: allowlist, timeout, sandbox e log.
Deploy, exclusão, credenciais, pagamentos, publicação externa e mudanças críticas: aprovação humana.
Dry-run, circuit breaker e limite de passos antes de ação de impacto.
