from decimal import Decimal

import logging

import pytest
from django.db import transaction

from carteiras import estouro
from carteiras.models import OrcamentoMensal, TipoLancamento
from carteiras.services import competencia_atual, lancar, remover_lider

ORC, SCRAP = TipoLancamento.ORCAMENTO, TipoLancamento.SCRAP


def test_envia_ao_cruzar_zero(db, linha, mailoutbox, django_capture_on_commit_callbacks):
    OrcamentoMensal.objects.create(linha=linha, competencia=competencia_atual(), valor=Decimal("100"))
    with django_capture_on_commit_callbacks(execute=True):
        lancar(linha, Decimal("100"), ORC, "o")
        lancar(linha, Decimal("-150"), SCRAP, "s")
    assert len(mailoutbox) == 1
    m = mailoutbox[0]
    assert set(m.to) == {linha.supervisor.email, linha.coordenador.email}
    assert m.cc == [linha.lider_atual.email]
    assert m.subject == "[WIP Cash] Saldo estourado — Linha 1"
    assert "US$ -50,00" in m.body
    assert "| s |" in m.body
    assert "US$ 100,00" in m.body
    assert f"/linhas/{linha.pk}/" in m.body
    assert "Líder: lider (lider@x.com)" in m.body


def test_nao_reenvia_enquanto_negativo(db, linha, mailoutbox, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        lancar(linha, Decimal("100"), ORC, "o")
        lancar(linha, Decimal("-150"), SCRAP, "s")
        lancar(linha, Decimal("-10"), SCRAP, "s2")
    assert len(mailoutbox) == 1


def test_reenvia_apos_recuperar_e_estourar_de_novo(db, linha, mailoutbox, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        lancar(linha, Decimal("100"), ORC, "o")
        lancar(linha, Decimal("-150"), SCRAP, "s")
        lancar(linha, Decimal("200"), ORC, "o2")
        lancar(linha, Decimal("-300"), SCRAP, "s3")
    assert len(mailoutbox) == 2


def test_lote_envia_uma_vez(db, linha, mailoutbox, django_capture_on_commit_callbacks):
    lancar(linha, Decimal("100"), ORC, "o")
    with django_capture_on_commit_callbacks(execute=True):
        with estouro.lote():
            for i in range(5):
                lancar(linha, Decimal("-30"), SCRAP, f"scrap-{i}")
    assert len(mailoutbox) == 1
    for i in range(5):
        assert f"scrap-{i}" in mailoutbox[0].body


def test_lote_aninhado_junta_ao_de_fora(db, linha, mailoutbox, django_capture_on_commit_callbacks):
    lancar(linha, Decimal("100"), ORC, "o")
    with django_capture_on_commit_callbacks(execute=True):
        with estouro.lote():
            lancar(linha, Decimal("-80"), SCRAP, "a")
            with estouro.lote():
                lancar(linha, Decimal("-80"), SCRAP, "b")
            assert mailoutbox == []
    assert len(mailoutbox) == 1


def test_lote_que_termina_positivo_nao_envia(db, linha, mailoutbox, django_capture_on_commit_callbacks):
    lancar(linha, Decimal("100"), ORC, "o")
    with django_capture_on_commit_callbacks(execute=True):
        with estouro.lote():
            lancar(linha, Decimal("-150"), SCRAP, "s")
            lancar(linha, Decimal("200"), ORC, "o2")
    assert len(mailoutbox) == 0


def test_lote_com_excecao_nao_envia_e_nao_vaza(db, linha, mailoutbox, django_capture_on_commit_callbacks):
    lancar(linha, Decimal("100"), ORC, "o")
    with django_capture_on_commit_callbacks(execute=True):
        with pytest.raises(RuntimeError):
            with estouro.lote():
                lancar(linha, Decimal("-150"), SCRAP, "s")
                raise RuntimeError("falha")
    assert len(mailoutbox) == 0
    assert estouro._lote.get() is None


def test_sem_lider_envia_sem_cc(db, linha, admin_user, mailoutbox, django_capture_on_commit_callbacks):
    remover_lider(linha, por=admin_user)
    with django_capture_on_commit_callbacks(execute=True):
        lancar(linha, Decimal("100"), ORC, "o")
        lancar(linha, Decimal("-150"), SCRAP, "s")
    assert len(mailoutbox) == 1
    assert mailoutbox[0].cc == []
    assert "Líder: sem líder" in mailoutbox[0].body


def test_rollback_nao_envia(db, linha, mailoutbox, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        with pytest.raises(RuntimeError):
            with transaction.atomic():
                lancar(linha, Decimal("100"), ORC, "o")
                lancar(linha, Decimal("-150"), SCRAP, "s")
                raise RuntimeError("rollback")
    assert mailoutbox == []


def test_falha_no_envio_nao_quebra_lancar(
    db, linha, monkeypatch, caplog, django_capture_on_commit_callbacks
):
    from carteiras.models import Lancamento

    def falha(*a, **k):
        raise OSError("smtp fora do ar")

    monkeypatch.setattr(estouro, "enviar_email", falha)
    lancar(linha, Decimal("100"), ORC, "o")
    with caplog.at_level(logging.CRITICAL, logger="carteiras.estouro"):
        with django_capture_on_commit_callbacks(execute=True):
            lanc = lancar(linha, Decimal("-150"), SCRAP, "s")
    assert Lancamento.objects.filter(pk=lanc.pk).exists()


def test_horario_do_email_no_fuso_local(db, linha, mailoutbox, django_capture_on_commit_callbacks):
    from django.utils import timezone

    from carteiras.models import Lancamento

    with django_capture_on_commit_callbacks(execute=True):
        lancar(linha, Decimal("-10"), SCRAP, "s")
    lanc = Lancamento.objects.get(descricao="s")
    esperado = f"{timezone.localtime(lanc.criado_em):%d/%m/%Y %H:%M} | Scrap | s |"
    assert esperado in mailoutbox[0].body
