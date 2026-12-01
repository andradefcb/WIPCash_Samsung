from decimal import Decimal

import pytest

from carteiras.models import Linha, OrcamentoMensal, TipoLancamento
from carteiras.painel import faixa_consumo, linha_painel, resumo_painel
from carteiras.services import competencia_atual, lancar
from core.models import Papel, Usuario

pytestmark = pytest.mark.django_db

ORC, SCRAP, AJUSTE = TipoLancamento.ORCAMENTO, TipoLancamento.SCRAP, TipoLancamento.AJUSTE


def _orcar(linha, valor):
    OrcamentoMensal.objects.create(linha=linha, competencia=competencia_atual(), valor=Decimal(valor))
    lancar(linha, Decimal(valor), ORC, "Orçamento")


def _scrap(linha, valor):
    lancar(linha, -Decimal(valor), SCRAP, "Scrap")


@pytest.mark.parametrize("pct,faixa", [
    (0, "positivo"), (50, "positivo"), (51, "alerta"), (100, "alerta"), (101, "negativo"), (None, "sem"),
])
def test_faixa_consumo(pct, faixa):
    assert faixa_consumo(pct) == faixa


def test_totais_e_estouradas(linha, linha_b, admin_user):
    _orcar(linha, "1000"); _scrap(linha, "1100")
    _orcar(linha_b, "1000"); _scrap(linha_b, "200")
    r = resumo_painel(admin_user)
    assert r.saldo_total == Decimal("700.00")
    assert r.orcamento_total == Decimal("2000.00")
    assert r.consumo_total == Decimal("1300.00")
    assert r.pct_consumo_total == 65 and r.faixa_total == "alerta"
    assert [l.linha for l in r.estouradas] == [linha]
    primeira = r.linhas[0]
    assert primeira.linha == linha and primeira.estourada and primeira.faixa == "negativo"
    assert primeira.pct_consumo == 110 and primeira.lider == linha.lider_atual


def test_consumo_alto_com_saldo_positivo_nao_e_estourada(linha, admin_user):
    _orcar(linha, "1000"); _scrap(linha, "1100")
    lancar(linha, Decimal("500"), AJUSTE, "Ajuste: empréstimo")
    item = linha_painel(linha)
    assert item.pct_consumo == 110 and item.faixa == "negativo"
    assert item.saldo == Decimal("400.00") and not item.estourada
    assert resumo_painel(admin_user).estouradas == []


def test_linha_sem_orcamento(linha, linha_b, admin_user):
    _orcar(linha_b, "1000"); _scrap(linha_b, "100")
    _scrap(linha, "50")
    r = resumo_painel(admin_user)
    sem = next(l for l in r.linhas if l.linha == linha)
    assert sem.orcamento is None and sem.pct_consumo is None and sem.faixa == "sem"
    assert sem.estourada  # saldo -50
    assert r.ranking[-1].linha == linha
    assert r.orcamento_total == Decimal("1000.00")


def test_ranking_por_percentual(linha, linha_b, admin_user, supervisor, coordenador):
    linha_c = Linha.objects.create(nome="Linha 3", codigo_sap="L03", supervisor=supervisor, coordenador=coordenador)
    _orcar(linha, "1000"); _scrap(linha, "200")      # 20%
    _orcar(linha_b, "1000"); _scrap(linha_b, "900")  # 90%
    _scrap(linha_c, "10")                            # sem orçamento
    assert [l.linha for l in resumo_painel(admin_user).ranking] == [linha_b, linha, linha_c]


def test_sem_linhas_visiveis():
    sup = Usuario.objects.create_user("sup_vazio", email="sv@x.com", password="x", papel=Papel.SUPERVISOR)
    r = resumo_painel(sup)
    assert r.linhas == [] and r.ranking == [] and r.estouradas == []
    assert r.saldo_total == r.orcamento_total == r.consumo_total == Decimal("0.00")
    assert r.pct_consumo_total is None and r.faixa_total == "sem"
    assert r.pendentes == [] and r.valor_pendente == Decimal("0.00")


def test_pendentes(linha, linha_b, lider, lider_b, coordenador):
    from emprestimos.services import pedir, responder_credor
    _orcar(linha_b, "1000")
    pedido = pedir(linha, linha_b, Decimal("600"), "cobrir scrap", lider)
    responder_credor(pedido, lider_b, aceita=True)
    r = resumo_painel(coordenador)
    assert [p.pk for p in r.pendentes] == [pedido.pk]
    assert r.valor_pendente == Decimal("600.00")


def test_respeita_visibilidade(linha, linha_b, supervisor):
    assert [l.linha for l in resumo_painel(supervisor).linhas] == [linha]


@pytest.mark.parametrize("pct,largura", [(None, 100), (0, 0), (47, 47), (100, 100), (111, 100)])
def test_largura_barra(pct, largura):
    from core.templatetags.painel import largura_barra
    assert largura_barra(pct) == largura
