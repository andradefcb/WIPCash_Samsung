from datetime import date
from decimal import Decimal

import pytest

from carteiras.models import TipoLancamento
from carteiras.services import competencia_de, lancar, saldo


def test_saldo_soma_somente_competencia(db, linha):
    lancar(linha, Decimal("1000"), TipoLancamento.ORCAMENTO, "orç", competencia=date(2026, 11, 1))
    lancar(linha, Decimal("-200"), TipoLancamento.SCRAP, "s", competencia=date(2026, 11, 1))
    lancar(linha, Decimal("500"), TipoLancamento.ORCAMENTO, "orç", competencia=date(2026, 12, 1))
    assert saldo(linha, date(2026, 11, 1)) == Decimal("800.00")
    assert saldo(linha, date(2026, 12, 1)) == Decimal("500.00")


def test_saldo_vazio_e_zero(db, linha):
    assert saldo(linha) == Decimal("0.00")


def test_competencia_de():
    assert competencia_de(date(2026, 10, 31)) == date(2026, 10, 1)


def test_lancar_zero_e_invalido(db, linha):
    with pytest.raises(ValueError):
        lancar(linha, Decimal("0"), TipoLancamento.AJUSTE, "x")


def test_lancar_quantiza_e_chama_gancho(db, linha, monkeypatch):
    chamadas = []
    monkeypatch.setattr("carteiras.estouro.registrar_mudanca", lambda *a: chamadas.append(a))
    lanc = lancar(linha, Decimal("10.456"), TipoLancamento.AJUSTE, "x")
    assert lanc.valor == Decimal("10.46")
    assert len(chamadas) == 1
    assert chamadas[0][1:3] == (Decimal("0.00"), Decimal("10.46"))


def test_consumido_e_scrap_liquido_de_estornos(db, linha):
    from carteiras.services import consumido

    c = date(2026, 11, 1)
    lancar(linha, Decimal("1000"), TipoLancamento.ORCAMENTO, "orç", competencia=c)
    lancar(linha, Decimal("-200"), TipoLancamento.SCRAP, "s", competencia=c)
    lancar(linha, Decimal("-50.50"), TipoLancamento.SCRAP, "s2", competencia=c)
    lancar(linha, Decimal("30"), TipoLancamento.ESTORNO_SCRAP, "e", competencia=c)
    lancar(linha, Decimal("-99"), TipoLancamento.SCRAP, "outro mês", competencia=date(2026, 12, 1))
    assert consumido(linha, c) == Decimal("220.50")
    assert consumido(linha, date(2026, 10, 1)) == Decimal("0.00")


def test_orcamento_competencia_normalizada_para_dia_1(db, linha):
    from carteiras.models import OrcamentoMensal

    orc = OrcamentoMensal.objects.create(linha=linha, competencia=date(2026, 11, 15), valor=Decimal("1"))
    assert orc.competencia == date(2026, 11, 1)
    orc.refresh_from_db()
    assert orc.competencia == date(2026, 11, 1)
    orc.competencia = "2026-12-31"
    orc.save()
    orc.refresh_from_db()
    assert orc.competencia == date(2026, 12, 1)


def test_orcamento_clean_normaliza_competencia(db, linha):
    from carteiras.models import OrcamentoMensal

    orc = OrcamentoMensal(linha=linha, competencia=date(2026, 11, 30), valor=Decimal("1"))
    orc.full_clean()
    assert orc.competencia == date(2026, 11, 1)


def test_lancamento_competencia_normalizada_para_dia_1(db, linha):
    from carteiras.models import Lancamento

    lanc = Lancamento.objects.create(
        linha=linha, competencia=date(2026, 11, 20), valor=Decimal("1"),
        tipo=TipoLancamento.AJUSTE, descricao="x",
    )
    lanc.refresh_from_db()
    assert lanc.competencia == date(2026, 11, 1)
    assert saldo(linha, date(2026, 11, 1)) == Decimal("1.00")
