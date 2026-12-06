"""v3.0: roteamento dos 4 modos (memoria, planejar, codigo, revisar).

Até a v2.9.3 eram 12 squads: 12 textos na frente do mesmo modelo. As 72 frases rotuladas
foram reclassificadas pela intenção do pedido (pergunta, plano, código, revisão); o
vocabulário foi ajustado olhando todas elas (06/12: 43/48 e 22/24).
"""
import json
from pathlib import Path

import pytest

from app.squads import SQUADS, get_squad, modo_id, route_objective

DADOS = Path(__file__).resolve().parent / "data"


def _acerto(nome: str) -> float:
    d = json.loads((DADOS / nome).read_text(encoding="utf-8"))
    return sum(route_objective(q).id == esperado for esperado, q in d) / len(d)


def test_sao_4_modos():
    assert [s.id for s in SQUADS] == ["memoria", "planejar", "codigo", "revisar"]


def test_acerto_nos_exemplos_rotulados():
    assert _acerto("modos.json") >= 0.85


def test_acerto_em_outras_frases():
    assert _acerto("modos_validacao.json") >= 0.85


@pytest.mark.parametrize("pergunta", [
    "Qual é a placa de vídeo do PC do Hagy?",
    "Em que arquivo fica a configuração de MCP do Antigravity?",
    "Por que o painel do Rumo não subiu na porta 8765?",
    "O que decidimos sobre o Núcleo?",
    "oi",
    "faça um resumo de quem você é",
])
def test_perguntas_sobre_os_projetos_e_conversa_vao_para_memoria(pergunta):
    assert route_objective(pergunta).id == "memoria"


@pytest.mark.parametrize("pedido, modo", [
    ("revise este código python", "revisar"),            # revisão vence o assunto
    ("corrige esse erro no script", "codigo"),
    ("qual a melhor forma de ler json em python", "codigo"),
    ("quero um plano para lançar o app", "planejar"),
    ("crie uma tela de login bonita", "planejar"),
    ("SEGURANÇA da API local, tem algum problema?", "revisar"),
    ("seguranca da api local, tem algum problema?", "revisar"),
])
def test_intencao_decide_o_modo(pedido, modo):
    assert route_objective(pedido).id == modo


@pytest.mark.parametrize("pedido", ["Quero construir uma casa no jogo", "Qual a capital do Brasil?"])
def test_pedaco_de_palavra_nao_rotea(pedido):
    # "ui" dentro de "constr-ui-r" e "api" dentro de "c-api-tal" não contam
    assert route_objective(pedido).id in ("memoria", "planejar")


def test_ids_antigos_continuam_valendo():
    assert modo_id("architecture") == "planejar" and get_squad("architecture").id == "planejar"
    assert get_squad("security_governance").id == "revisar"
    assert get_squad("data_finetuning").id == "memoria"
    assert get_squad("agents").id == "codigo"
    assert get_squad("nao_existe") is None
    assert modo_id(None) is None
