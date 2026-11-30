from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from carteiras.ciclo import abrir_mes
from carteiras.models import Lancamento, OrcamentoMensal, TipoLancamento
from carteiras import ciclo
from carteiras.services import competencia_atual, lancar, saldo
from notificacoes.models import EmailEnviado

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
    assert EmailEnviado.objects.get().motivo == "sem_orcamento"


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


def test_checagem_de_idempotencia_ocorre_sob_lock(db, linha, monkeypatch):
    orc(linha, NOV, "1000")
    eventos = []
    original = ciclo.Linha.objects.__class__.select_for_update

    def espiao(self, *a, **k):
        if self.model is ciclo.Linha:  # o QuerySet é compartilhado; ignora o lock dos empréstimos
            eventos.append("lock")
        return original(self, *a, **k)

    monkeypatch.setattr(ciclo.Linha.objects.__class__, "select_for_update", espiao)
    exists_original = ciclo.Lancamento.objects.__class__.filter

    def filtro(self, *a, **k):
        if k.get("referencia"):
            eventos.append("checagem")
        return exists_original(self, *a, **k)

    monkeypatch.setattr(ciclo.Lancamento.objects.__class__, "filter", filtro)
    abrir_mes(NOV)
    assert eventos[:2] == ["lock", "checagem"]


def test_falha_de_email_nao_quebra_abertura(db, linha, linha_b, admin_user, monkeypatch, caplog):
    orc(linha, NOV, "1000")

    def falha(*a, **k):
        raise RuntimeError("smtp fora")

    monkeypatch.setattr(ciclo, "enviar_email", falha)
    r = abrir_mes(NOV)
    assert r.aviso_enviado is False
    assert r.sem_orcamento == [linha_b]
    assert saldo(linha, NOV) == Decimal("1000.00")
    assert "Falha ao enviar aviso" in caplog.text


def _mes_anterior(c):
    return (c - timedelta(days=1)).replace(day=1)


def _mes_seguinte(c):
    return (c + timedelta(days=32)).replace(day=1)


def test_abertura_cancela_emprestimos_pendentes_de_meses_anteriores(db, linha, linha_b, lider, lider_b):
    from emprestimos.models import PedidoEmprestimo, StatusPedido
    from emprestimos.services import pedir, responder_credor

    atual = competencia_atual()
    lancar(linha_b, Decimal("500"), TipoLancamento.ORCAMENTO, "o")
    antigo = pedir(linha, linha_b, Decimal("10"), "a", por=lider)
    antigo_aceito = pedir(linha, linha_b, Decimal("20"), "b", por=lider)
    responder_credor(antigo_aceito, lider_b, aceita=True)
    do_mes = pedir(linha, linha_b, Decimal("30"), "c", por=lider)
    PedidoEmprestimo.objects.exclude(pk=do_mes.pk).update(competencia=_mes_anterior(atual))

    r = abrir_mes(atual)

    assert r.emprestimos_cancelados == 2
    status = dict(PedidoEmprestimo.objects.values_list("pk", "status"))
    assert status[antigo.pk] == status[antigo_aceito.pk] == StatusPedido.CANCELADO
    assert status[do_mes.pk] == StatusPedido.AGUARDANDO_CREDOR


def test_abrir_mes_futuro_nao_cancela_pedidos_do_mes_atual(db, linha, linha_b, lider, lider_b):
    from emprestimos.models import StatusPedido
    from emprestimos.services import pedir, responder_credor

    lancar(linha_b, Decimal("500"), TipoLancamento.ORCAMENTO, "o")
    aguardando_credor = pedir(linha, linha_b, Decimal("10"), "a", por=lider)
    aguardando_aprovacao = pedir(linha, linha_b, Decimal("20"), "b", por=lider)
    responder_credor(aguardando_aprovacao, lider_b, aceita=True)

    r = abrir_mes(_mes_seguinte(competencia_atual()))

    assert r.emprestimos_cancelados == 0
    aguardando_credor.refresh_from_db()
    aguardando_aprovacao.refresh_from_db()
    assert aguardando_credor.status == StatusPedido.AGUARDANDO_CREDOR
    assert aguardando_aprovacao.status == StatusPedido.AGUARDANDO_APROVACAO


def test_aviso_sem_orcamento_so_uma_vez_por_competencia(db, linha, admin_user, mailoutbox):
    abrir_mes(NOV)
    r = abrir_mes(NOV)
    assert r.sem_orcamento == [linha]  # continua listada no resultado do comando
    assert len(mailoutbox) == 1
    assert "2026-11" in mailoutbox[0].subject
    abrir_mes(DEZ)  # outra competência avisa de novo
    assert len(mailoutbox) == 2
    assert EmailEnviado.objects.filter(motivo="sem_orcamento").count() == 2
