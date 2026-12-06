# MASTER AI — arquitetura (v3.0)

## Papel
- **Claude** é o cérebro que pensa e age (código, arquivos, git, decisões).
- **MASTER AI** é a memória pessoal do Hagy e um assistente local, gratuito e offline.
  O Claude conversa com ele pelo MCP; o Hagy, pelo painel Núcleo.

## Diretrizes
- Local-first: modelo, banco e memória no PC (FastAPI + SQLite + Ollama). Para um usuário num PC,
  SQLite com vetores dá conta; Postgres, Redis, LangGraph e Next.js do plano original não são necessários.
- Toda mudança passa pela medição (`medir_memoria.bat`, `avaliacao/historico.csv`).
- Nada vira verdade sozinho: conhecimento validado vem do 👍 no painel, do registro pelo Claude ou de
  revisão aprovada.
- Responder com fonte ou dizer que não encontrou; nunca inventar.

## Memória
- Entradas: notas do Obsidian (a cada 2 min), sessões e decisões do Claude (Obsidian ou MCP),
  aprendizados de missões com 👍.
- Busca: palavras (SQLite FTS5 + glossário PT→termos técnicos) e significado (bge-m3, um vetor por
  pedaço de ~700 caracteres), fundidas por posição com peso 0,1 para o significado.
- Artigos científicos (arXiv/OpenAlex) são uma coleção à parte: só entram quando a pergunta pede
  pesquisa ou com `pesquisa=true`.

## Modos (eram 12 squads até a v2.9.3)
| Modo | Para quê |
|---|---|
| memoria | perguntas sobre os projetos e notas do Hagy, e perguntas gerais rápidas (padrão) |
| planejar | ideias, projetos, próximos passos, arquitetura, produto, design |
| codigo | programar, depurar, automatizar, servidores, modelos locais |
| revisar | criticar e conferir algo pronto; segurança e riscos |

Os ids antigos dos squads continuam valendo (viram o modo correspondente). Os 12 temas antigos
seguem como temas da coleta de artigos.

## Prompt
O mesmo no chat e nas missões: instrução geral + instrução do modo + referências (memória e Obsidian)
com a regra de citar a fonte ou dizer que não encontrou. Subagentes Xquads, contexto do Antigravity e
memória episódica saíram do prompt na v3.0 (ocupavam espaço e não ajudavam a responder).

## Autonomia
O MASTER AI não executa ações: responde, planeja e registra. Ações (código, arquivos, comandos) ficam
com o Claude. Fila, worker e cadeia de etapas existem, desligados por padrão.
