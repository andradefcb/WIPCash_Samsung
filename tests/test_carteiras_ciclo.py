from datetime import date
from decimal import Decimal

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from carteiras.ciclo import abrir_mes
from carteiras.models import Lancamento, OrcamentoMensal, TipoLancamento
from carteiras.services import lancar, saldo

NOV, DEZ = date(2026, 11, 1), date(2026, 12, 1)


def orc(linha, comp, valor):
    return OrcamentoMensal.objects.create(linha=linha, competencia=comp, valor=Decimal(valor))


def test_credita_orcamento(db, linha):
    orc(linha, NOV, "1000")
    r = abrir_mes(NOV)
    assert r.creditadas == [linha] and r.sem_orcamento == []
    assert saldo(linha, NOV) == Decimal("1000.00")


def test_idempotente(db, linha):
    orc(linha, NOV, "1000")
    abrir_mes(NOV)
    r = abrir_mes(NOV)
    assert r.creditadas == []
    assert saldo(linha, NOV) == Decimal("1000.00")
    assert Lancamento.objects.filter(tipo=TipoLancamento.ORCAMENTO).count() == 1


def test_sem_orcamento_avisa_admin(db, linha, admin_user, mailoutbox):
    r = abrir_mes(NOV)
    assert r.sem_orcamento == [linha]
    assert len(mailoutbox) == 1
    assert mailoutbox[0].to == [admin_user.email]


def test_ignora_linha_inativa(db, linha, mailoutbox):
    linha.ativa = False
    linha.save()
    r = abrir_mes(NOV)
    assert r.creditadas == [] and r.sem_orcamento == []
    assert mailoutbox == []


def test_orcamento_zero_nao_credita_nem_avisa(db, linha, mailoutbox):
    orc(linha, NOV, "0")
    r = abrir_mes(NOV)
    assert r.creditadas == [] and r.sem_orcamento == []
    assert not Lancamento.objects.exists()
    assert mailoutbox == []


def test_saldo_nao_carrega(db, linha):
    orc(linha, NOV, "1000")
    orc(linha, DEZ, "800")
    abrir_mes(NOV)
    lancar(linha, Decimal("-1500"), TipoLancamento.SCRAP, "s", competencia=NOV)
    abrir_mes(DEZ)
    assert saldo(linha, NOV) == Decimal("-500.00")
    assert saldo(linha, DEZ) == Decimal("800.00")


def test_comando_roda_e_imprime(db, linha, capsys):
    orc(linha, DEZ, "300")
    call_command("abrir_mes", competencia="2026-12")
    assert "Linhas creditadas: 1" in capsys.readouterr().out
    assert saldo(linha, DEZ) == Decimal("300.00")


@pytest.mark.parametrize("valor", ["2026/12", "abc", "2026-13", "26-12"])
def test_comando_competencia_invalida(db, valor):
    with pytest.raises(CommandError, match="AAAA-MM"):
        call_command("abrir_mes", competencia=valor)
