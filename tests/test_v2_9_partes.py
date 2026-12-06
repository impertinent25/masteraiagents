"""v2.9: um vetor por pedaço da nota, e o trecho mostrado vem do pedaço que bateu.

No PC (06/12), com um vetor só por nota, "qual placa de vídeo eu tenho?" deixava a nota
de hardware em 7º lugar: o "RX 580" ficava no meio de uma nota longa sobre outra coisa.
"""
from app import vetores
from app.memory import KnowledgeItem, add_knowledge_item, search_knowledge, trecho_relevante
from tests.test_v2_8_vetores import _fake_embed, banco  # noqa: F401  (fixture)

ENCHIMENTO = " ".join(f"A fila sequencial do worker processa a missão {i} e grava a trilha de auditoria." for i in range(60))


def _nota_longa(s):
    return add_knowledge_item(s, KnowledgeItem(
        title="[Obsidian] Arquitetura do MASTER AI", source_type="obsidian_hagy", domain="architecture",
        scope="collective", validated=True,
        content="Origem: Obsidian\n\n" + ENCHIMENTO + " O PC tem Ryzen 5 5600 e RX 580 8GB, um modelo por vez. " + ENCHIMENTO,
    ))


def test_pedacos_cobrem_o_corpo_com_sobreposicao():
    corpo = "palavra " * 400
    partes = vetores.partes_do_item("Título", corpo)
    assert len(partes) > 3
    assert partes[0][0] == 0 and partes[-1][1] >= len(corpo.strip()) - 1
    for (a_ini, a_fim, _), (b_ini, _, _) in zip(partes, partes[1:]):
        assert b_ini < a_fim  # sobreposição: nenhuma frase fica sem um pedaço inteiro
    assert all(t.startswith("Título\n") for _, _, t in partes)
    assert all(len(t) <= vetores.PARTE_CHARS + 20 for _, _, t in partes)
    assert vetores.partes_do_item("Só título", "") == [(0, 0, "Só título")]


def test_nota_longa_e_achada_pelo_pedaco_certo(banco):
    s, ids = banco
    nid = _nota_longa(s).id
    r = vetores.indexar_pendentes(s)
    assert r["faltam"] == 0 and r["partes"] > 4
    achados = vetores.busca_vetorial_partes(s, "qual placa de vídeo eu tenho?", k=5)
    assert nid in [a[0] for a in achados[:2]]  # junto com a nota curta de hardware
    inicio = next(a[2] for a in achados if a[0] == nid)
    assert inicio > 1000  # o pedaço que bateu está no meio da nota, não no começo
    st = vetores.status(s)
    assert st["com_vetor"] == 4 and st["partes"] > st["com_vetor"]


def test_trecho_mostrado_e_o_pedaco_que_bateu(banco):
    s, ids = banco
    nid = _nota_longa(s).id
    vetores.indexar_pendentes(s)
    res = search_knowledge(s, "qual placa de vídeo eu tenho?", limit=5, modo="hibrido")
    nota = next(r for r in res if r["id"] == nid)
    assert "RX 580" in nota["snippet"]
    # só por palavras não há o que achar nessa nota: o trecho seria o começo dela
    assert "RX 580" not in trecho_relevante(s.get(KnowledgeItem, nid).content, ["placa", "vídeo"])


def test_texto_mudado_refaz_todos_os_pedacos_do_item(banco):
    s, ids = banco
    it = _nota_longa(s)
    vetores.indexar_pendentes(s)
    antes = vetores.status(s)["partes"]
    it.content = "Origem: Obsidian\n\nNota curta agora: RX 580."
    s.add(it)
    s.commit()
    assert vetores.indexar_pendentes(s)["indexados"] == 1
    assert antes > 4 and vetores.status(s)["partes"] == 4  # 4 itens, 1 pedaço cada


def test_localhost_vira_127_0_0_1(monkeypatch):
    """No Windows "localhost" tenta o IPv6 antes e cada chamada ao Ollama perdia ~2 s."""
    from app.config import ollama_url, settings

    for antes, depois in [("http://localhost:11434/", "http://127.0.0.1:11434"),
                          ("http://LOCALHOST:11434", "http://127.0.0.1:11434"),
                          ("http://127.0.0.1:11434", "http://127.0.0.1:11434"),
                          ("http://192.168.0.10:11434", "http://192.168.0.10:11434"),
                          ("http://localhostx:11434", "http://localhostx:11434")]:
        monkeypatch.setattr(settings, "ollama_base_url", antes)
        assert ollama_url() == depois
