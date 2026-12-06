"""v2.7: roteamento dos 12 squads por palavra inteira, sem acento, com peso por intenção.

Medido em 06/12: o roteamento antigo acertava 56% dos pedidos de exemplo, 21% de frases
novas e 57% dos pedidos reais do Hagy; o novo, 98%, 88% e 90%.
"""
import json
from pathlib import Path

import pytest

from app.squads import pontuar_rotas, route_objective

DADOS = Path(__file__).resolve().parent / "data"


def _acerto(nome: str) -> float:
    d = json.loads((DADOS / nome).read_text(encoding="utf-8"))
    return sum(route_objective(q).id == esperado for esperado, q in d) / len(d)


def test_acerto_nos_exemplos_rotulados():
    assert _acerto("roteamento.json") >= 0.90


def test_acerto_em_frases_novas():
    assert _acerto("roteamento_validacao.json") >= 0.80


@pytest.mark.parametrize("pedido, errado", [
    ("Quero construir uma casa no jogo", "ux_ui"),          # "ui" dentro de "constr-ui-r"
    ("Qual a capital do Brasil?", "apis_prompting"),       # "api" dentro de "c-api-tal"
    ("Me conta uma piada", "research_career"),
])
def test_pedaco_de_palavra_nao_rotea(pedido, errado):
    assert route_objective(pedido).id != errado


def test_sem_intencao_clara_vai_para_o_padrao():
    assert route_objective("faça um resumo de quem você é").id == "agents"
    assert route_objective("oi").id == "agents"


def test_acento_e_variacao_de_palavra():
    assert route_objective("Integrar o painel com o Notion").id == "mcp"
    assert route_objective("integração com o Notion").id == "mcp"
    assert route_objective("SEGURANÇA da API local").id == "security_governance"
    assert route_objective("seguranca da api local").id == "security_governance"


def test_intencao_pesa_mais_que_assunto():
    # fala de agente, mas o pedido é de segurança
    assert route_objective("Crie guardrails para o agente não apagar arquivos").id == "security_governance"
    # fala de RAG, mas o pedido é pesquisa
    assert route_objective("Ache artigos científicos sobre RAG híbrido").id == "research_career"
    notas = pontuar_rotas("Ache artigos científicos sobre RAG híbrido")
    assert notas["research_career"] > notas["data_finetuning"]
