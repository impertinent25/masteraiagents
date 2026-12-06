# MASTER AI — Guia para instalar, usar e aprimorar

Versão 3.0.0 · 06/12/2026 · https://github.com/impertinent25/masteraiagents

> Este arquivo e o `GUIA_MASTER_AI.pdf` saem do mesmo conteúdo.

## 1. O que é o MASTER AI

O MASTER AI é um assistente de inteligência artificial que roda inteiro no seu computador. O centro dele é a memória: as suas notas do Obsidian, o que o Claude registrou e as decisões dos seus projetos. Você pergunta num chat e ele responde com um modelo de linguagem local, servido pelo Ollama, citando de onde tirou a informação, ou diz que não encontrou.

Nada sai da máquina: o modelo, o banco de dados e a memória ficam no seu PC. Por isso uma máquina mais forte faz diferença direta: dá para usar modelos maiores, que respondem melhor, e com menos espera.

### O que ele faz

- **4 modos:** memória, planejar, código e revisar. Ele escolhe pelo pedido, ou você fixa um.
- **Memória com fontes:** busca nas notas do Obsidian, nas sessões do Claude e nas missões passadas, e cita a fonte usada no formato [Fonte #id]. Acha por palavra e por significado: “placa de vídeo” encontra a nota que só diz “RX 580”. Artigos científicos ficam à parte e só entram quando você pede pesquisa.
- **Não inventa:** quando a resposta não está na memória, ele diz que não encontrou.
- **Aprende com o Obsidian:** lê as notas do cofre a cada 2 minutos. Nota nova entra, nota editada atualiza e nota apagada é esquecida.
- **Cadeia de 3 etapas:** quebra um pedido grande em diagnóstico, plano e validação, o que ajuda modelos pequenos (7B).
- **Você ensina:** o botão “aprender” transforma o que a resposta trouxe em conhecimento validado; o botão “esquecer” tira da memória.
- **Medição:** medir_memoria.bat mostra quantas perguntas sobre os seus projetos ele acerta e quanto tempo leva, com histórico.
- **Segurança:** pedidos de risco alto ou crítico ficam parados até alguém aprovar.
- **Painel Núcleo:** chat no estilo ChatGPT com um cérebro 3D no centro.
- **Ponte com o Claude (MCP):** o Claude busca na sua memória, pergunta ao modelo local e registra decisões direto nela.

### Os 4 modos

| Modo | Para quê | Como responde |
|---|---|---|
| memória (padrão) | perguntas sobre os seus projetos e notas, e perguntas gerais rápidas | curto, com a fonte, ou “não encontrei” |
| planejar | ideias, projetos, próximos passos, arquitetura, produto, design | objetivo, passos numerados, decisões e riscos |
| código | programar, depurar, automatizar, servidores, modelos locais | código que roda, onde colocar e como testar |
| revisar | criticar e conferir algo pronto; segurança e riscos | problemas do mais grave ao menos grave e um veredito |

Até a versão 2.9.3 eram 12 “squads”. Na prática eram o mesmo modelo com 12 apresentações diferentes; os 4 modos mudam o que importa, que é o jeito de responder. Conversas antigas continuam abrindo (cada squad antigo virou o modo mais próximo).

## 2. O que precisa ter na máquina

| Item | Para quê | Onde baixar |
|---|---|---|
| Windows 10 ou 11 | os scripts .bat são para Windows (Linux e Mac: veja a seção 9) | — |
| Python 3.11 ou mais novo | roda o servidor | python.org/downloads (marque “Add python.exe to PATH”) |
| Ollama | roda o modelo de IA local | ollama.com/download |
| Git (opcional) | baixar e mandar melhorias pelo GitHub | git-scm.com |
| Obsidian (opcional) | para ele aprender com as suas notas | obsidian.md |

### Qual modelo usar

O padrão é o qwen2.5:7b, que roda em máquina modesta. Numa máquina forte, vale testar um maior. Os tamanhos abaixo são aproximados e servem de ponto de partida.

| Modelo no Ollama | Download | Máquina sugerida |
|---|---|---|
| qwen2.5:7b (padrão) | ≈ 4,7 GB | 16 GB de RAM ou GPU com 8 GB |
| qwen2.5:14b | ≈ 9 GB | 32 GB de RAM ou GPU com 12–16 GB |
| qwen2.5:32b | ≈ 20 GB | GPU com 24 GB ou 64 GB de RAM |
| qwen2.5-coder:14b | ≈ 9 GB | para pedidos de código |
| bge-m3 (busca por significado) | ≈ 1,2 GB | qualquer máquina; o instalador já baixa |

Para trocar o padrão: baixe o modelo com `ollama pull qwen2.5:14b`, mude a linha `OLLAMA_MODEL` no arquivo `.env` e reinicie. O painel também deixa escolher o modelo por pedido. Modelo maior aguenta mais contexto: suba `OLLAMA_NUM_CTX` no .env (padrão 4096) e o espaço para fontes no prompt cresce junto. Depois de trocar, rode medir_memoria.bat para comparar com o histórico.

## 3. Instalar

1. **Baixe o projeto.** Pelo zip: extraia numa pasta sem acento no caminho, se possível (ex.: C:\MASTER_AI). Pelo Git: `git clone https://github.com/impertinent25/masteraiagents`.
2. **Instale o Python e o Ollama** (seção 2) e abra o Ollama uma vez para ele ficar rodando.
3. **Dê dois cliques em instalar_master_ai.bat.** Ele confere o Python, cria o ambiente .venv, instala as dependências, cria o .env, baixa os modelos qwen2.5:7b e bge-m3, roda os testes e abre o painel.
4. **O painel abre em http://127.0.0.1:8000/**. Nas próximas vezes, use só iniciar_master_ai.bat.
5. **Encha a memória** (a instalação nova começa vazia): com o painel ligado, rode `.venv\Scripts\python.exe scripts\popular_conhecimento.py`. Ele busca artigos no arXiv e no OpenAlex para 12 temas (até 20 por tema em cada rodada; use --rodadas 3 para mais). Os artigos ficam numa coleção à parte e só entram quando você pede pesquisa; o que mais importa é ligar o seu Obsidian (seção 5).

> O banco master_ai.db não vem no projeto de propósito: ele guarda as conversas e as notas pessoais de quem usa. Cada instalação cria o seu.

## 4. Usar o painel

- **Escreva no chat** e envie. O cérebro do centro mostra qual modo pegou o pedido, e a resposta chega aos poucos (streaming).
- **Modo:** “auto” escolhe pelo pedido; fixe um em modo: no rodapé ou com /modo planejar.
- **Etapas internas:** o que aconteceu por dentro (busca, modelo, votos) fica num bloco recolhível junto da resposta.
- **Modelo:** escolha por pedido. “padrão” usa o que está no .env.
- **Executor:** master_ai responde aqui mesmo. claude e antigravity preparam um pacote de tarefa (handoff) para outra ferramenta; na máquina de outra pessoa, deixe em master_ai.
- **Cadeia 3x:** liga a quebra do pedido em 3 etapas. Começa desligada; com modelo grande, quase nunca é necessária.
- **Resposta simulada:** se o Ollama estiver fechado, o MASTER AI avisa em vermelho que a resposta é simulada. Abra o Ollama e reenvie.
- **Botões “aprender” e “esquecer”:** na última resposta de cada conversa. O voto fica registrado e o último é o que vale.
- **Entregáveis:** cada missão concluída grava um arquivo em deliverables/.

### Dicas de uso

- Peça uma coisa por vez e diga o formato: “em 5 tópicos”, “com exemplo de código”.
- Para saber de onde veio a resposta, peça “cite a fonte”.
- Se ele não souber, o certo é dizer “não sei”. Quando inventar, isso é um bug útil para anotar.

## 5. Memória e Obsidian

Toda resposta é montada com duas fontes, nesta ordem: a memória (notas, sessões do Claude e aprendizados; artigos só quando você pede pesquisa) e a busca ao vivo no Obsidian. O mesmo contexto vale no chat e nas missões.

### Como ele acha as coisas

- **Por palavra** (SQLite FTS5), com um glossário de termos técnicos: “configuração” também procura “config”, “repositório” procura “repo” e “github”.
- **Por significado** (modelo bge-m3 no Ollama): cada nota é cortada em pedaços de ~700 caracteres e cada pedaço vira um vetor. O trecho mostrado ao modelo é o pedaço que bateu.
- **As duas juntas:** a busca por palavra manda; o significado entra com peso menor (0,1), para achar o que as palavras não acham sem bagunçar o que elas já acham. Valor medido com scripts\ajustar_hibrido.py.
- **Sem o bge-m3 ou com o Ollama fechado,** a busca volta sozinha a ser só por palavra. Situação em http://127.0.0.1:8000/knowledge/vetores.

- **Para ligar o seu Obsidian:** no .env, descomente `OBSIDIAN_VAULT=` e coloque a pasta do seu cofre. Reinicie. Em até 2 minutos as notas entram.
- **O que ele ignora:** índices, modelos de nota, desenhos do Excalidraw, arquivos de instrução para IA (CLAUDE.md, AGENTS.md, GEMINI.md) e os registros que o próprio MASTER AI escreve (para não aprender com o próprio eco).
- **De quem é cada nota:** o que o Claude registrou aparece como [Claude]; o resto como [Obsidian]. Só as pastas que começam com A0 (A00 Inbox, A04 Daily Notes…) contam como notas pessoais de quem usa.
- **Para conferir:** abra http://127.0.0.1:8000/learning/claude-status — mostra quantas notas entraram e quando foi a última leitura.
- **Aprendizado automático:** o que o modelo responde em missões fica guardado só para aquele modo. Vira conhecimento de todos com o botão “aprender” no painel ou quando uma revisão cruzada aprova; “esquecer” apaga.

## 6. API, MCP e testes

- **API:** http://127.0.0.1:8000/docs lista todas as rotas em português, com botão para testar.
- **MCP:** o servidor MCP roda com `.venv\Scripts\python.exe -m app.mcp_server` dentro da pasta do projeto. Ele expõe 13 ferramentas, entre elas: buscar na memória, perguntar ao modelo local (sem gravar nada), registrar e esquecer memória, criar e rodar missão, handoffs e aprender com o Obsidian.
- **Testes:** `.venv\Scripts\python.exe -m pytest -q`. São 87 e precisam passar antes de qualquer envio. Eles usam um banco temporário e não mexem nos seus dados.

### Medir a memória

Os testes conferem o código; a medição confere se ele acerta de verdade. Dê dois cliques em **medir_memoria.bat** (com o Ollama aberto). Ele faz dois testes:

- **Busca:** perguntas tiradas das próprias notas e as suas perguntas de `avaliacao\perguntas.json`; confere se a nota certa vem entre as 3 primeiras e se a resposta está no trecho.
- **Ao vivo:** faz as suas perguntas ao modelo, sem gravar nada, e confere a resposta. Inclui perguntas sem resposta na memória, para ver se ele admite que não sabe.
- O relatório vai para deliverables/ e uma linha nova entra em `avaliacao\historico.csv`. Essa pasta fica fora do git porque fala dos seus projetos.

## 7. Como aprimorar e mandar de volta

O código está no GitHub e é público: https://github.com/impertinent25/masteraiagents.

### Pelo GitHub (recomendado)

1. Na página do repositório, clique em **Fork** para ter a sua cópia.
2. Clone o seu fork, crie um ramo para cada melhoria: `git checkout -b melhoria-modelo-14b`.
3. Faça a mudança, rode os testes e escreva um teste novo para o que mudou.
4. Envie o ramo para o seu fork e abra um **Pull Request** para o repositório do Hagy, contando o que mudou e como testou.

### Sem GitHub

Compacte a pasta do projeto **sem** .venv, .env, master_ai.db (e os arquivos -wal e -shm), backups/ e deliverables/, e mande o zip para o Hagy com um texto curto do que mudou.

### Boas primeiras melhorias

| Ideia | Por que vale |
|---|---|
| Comparar modelos (7b, 14b, 32b) com medir_memoria.bat | mostra quanto a máquina forte melhora a qualidade e o tempo |
| Escrever 20–30 perguntas suas em avaliacao/perguntas.json | a medição passa a refletir o que você usa |
| Rodar scripts/ajustar_hibrido.py na sua memória | os ajustes da busca foram medidos na memória do Hagy |
| Scripts de instalação para Linux e Mac | hoje só existem os .bat do Windows |

## 8. Problemas comuns

| O que aparece | O que fazer |
|---|---|
| “Host não autorizado” | abra pelo endereço http://127.0.0.1:8000/. Outra porta ou outro nome é bloqueado de propósito. |
| Resposta marcada como simulada | o Ollama está fechado ou o modelo não foi baixado. Abra o Ollama e rode ollama pull do modelo. |
| Demora e erro de tempo limite | modelo grande demais para a máquina. Use um menor ou aumente OLLAMA_TIMEOUT_SECONDS no .env. |
| Painel não abre | rode iniciar_master_ai.bat de novo; se a janela fechar, rode instalar_master_ai.bat e veja o erro. |
| Memória vazia, respostas sem fonte | rode scripts\popular_conhecimento.py com o painel ligado. |
| Busca por significado desligada | rode ollama pull bge-m3 e reinicie; o servidor gera os vetores sozinho. |
| Cada resposta demora 2 s a mais | no .env, use OLLAMA_BASE_URL=http://127.0.0.1:11434 (no Windows “localhost” atrasa cada conexão). A v2.9.1 já troca sozinha. |

### Segurança

O MASTER AI só aceita acesso da própria máquina, na porta 8000. Não abra essa porta para a internet. Nunca mande o arquivo .env para ninguém (ele pode ter chaves de API) nem o master_ai.db (tem as suas conversas).

## 9. Linux e Mac (manual)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt pytest
cp .env.example .env
ollama pull qwen2.5:7b
ollama pull bge-m3
python -m pytest -q
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Depois abra http://127.0.0.1:8000/ no navegador.

## 10. Onde fica cada coisa

| Pasta ou arquivo | O que tem |
|---|---|
| app/main.py | API e rotas |
| app/orchestrator.py | monta o contexto, chama o modelo, chat e revisão |
| app/squads.py | os 4 modos, o roteamento pelo pedido e os 12 temas de pesquisa |
| app/memory.py | base de conhecimento, busca por palavra, fusão e trechos das fontes |
| app/vetores.py | busca por significado (vetores por pedaço de nota) |
| app/claude_sync.py | leitura do Obsidian |
| app/learning_engine.py | aprendizado com as missões, botões aprender e esquecer |
| app/llm.py | conexão com o Ollama e provedores externos |
| app/static/index.html | o painel Núcleo |
| app/mcp_server.py | servidor MCP |
| subagents/ | catálogo dos 183 subagentes Xquads (fora do prompt desde a v3.0) |
| tests/ | os 87 testes |
| scripts/ | popular a memória, gerar vetores, medir e ajustar a busca, reler o Obsidian |
| iniciar / reiniciar / instalar / medir_memoria .bat | atalhos do dia a dia |
