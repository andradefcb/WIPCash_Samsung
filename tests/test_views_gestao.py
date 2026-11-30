from decimal import Decimal

import pytest

from django.utils import timezone

from carteiras.models import TipoLancamento
from carteiras.services import lancar, saldo
from scrap.models import ConfiguracaoImportacao, RegistroScrap


def _dados(linha, **extra):
    d = {
        "linha": linha.pk, "documento_sap": "4900001", "item": "1",
        "data": timezone.localdate().isoformat(), "material": "MAT1",
        "quantidade": "2", "valor": "100.00",
    }
    d.update(extra)
    return d


def test_lider_nao_acessa_painel(client, lider, linha):
    client.force_login(lider)
    assert client.get("/gestao/").status_code == 403


def test_painel_mostra_estouradas_primeiro(client, admin_user, linha, linha_b):
    lancar(linha, Decimal("100"), TipoLancamento.ORCAMENTO, "orc")
    lancar(linha_b, Decimal("-80"), TipoLancamento.SCRAP, "y")
    client.force_login(admin_user)
    r = client.get("/gestao/")
    assert r.status_code == 200
    # Linha 2 estourada vem antes de Linha 1, apesar da ordem por nome
    assert [c["linha"].nome for c in r.context["cartoes"]] == ["Linha 2", "Linha 1"]
    assert "Aprovações pendentes" in r.content.decode()


def test_painel_sem_estouro_ordena_por_nome(client, admin_user, linha, linha_b):
    client.force_login(admin_user)
    r = client.get("/gestao/")
    assert [c["linha"].nome for c in r.context["cartoes"]] == ["Linha 1", "Linha 2"]


def test_supervisor_associa_lider(client, supervisor, linha, lider_b):
    client.force_login(supervisor)
    r = client.post(f"/gestao/associacao/{linha.pk}/", {"acao": "associar", "lider": lider_b.pk})
    assert r.status_code == 302
    assert linha.lider_atual == lider_b


def test_supervisor_remove_lider(client, supervisor, linha):
    client.force_login(supervisor)
    client.post(f"/gestao/associacao/{linha.pk}/", {"acao": "remover"})
    assert linha.lider_atual is None


def test_associar_lider_invalido_nao_quebra(client, supervisor, linha, coordenador):
    client.force_login(supervisor)
    r = client.post(f"/gestao/associacao/{linha.pk}/", {"acao": "associar", "lider": coordenador.pk})
    assert r.status_code == 302
    assert linha.lider_atual.username == "lider"


def test_supervisor_nao_associa_em_linha_alheia(client, supervisor, linha_b, lider):
    client.force_login(supervisor)
    r = client.post(f"/gestao/associacao/{linha_b.pk}/", {"acao": "associar", "lider": lider.pk})
    assert r.status_code == 404
    assert linha_b.lider_atual.username == "lider_b"


def test_associacao_get_na_url_de_post_405(client, supervisor, linha):
    client.force_login(supervisor)
    assert client.get(f"/gestao/associacao/{linha.pk}/").status_code == 405


def test_pagina_associacao(client, supervisor, linha):
    client.force_login(supervisor)
    r = client.get("/gestao/associacao/")
    assert r.status_code == 200 and "Linha 1" in r.content.decode()


def test_lider_nao_acessa_associacao(client, lider, linha):
    client.force_login(lider)
    assert client.get("/gestao/associacao/").status_code == 403


def test_lancamento_manual_exige_documento(client, supervisor, linha):
    client.force_login(supervisor)
    r = client.post("/scrap/lancar/", _dados(linha, documento_sap=""))
    assert r.status_code == 200
    assert not RegistroScrap.objects.exists()


def test_lancamento_manual_debita(client, supervisor, linha):
    lancar(linha, Decimal("500"), TipoLancamento.ORCAMENTO, "orc")
    client.force_login(supervisor)
    r = client.post("/scrap/lancar/", _dados(linha), follow=True)
    assert "Scrap lançado" in r.content.decode()
    assert saldo(linha) == Decimal("400.00")


def test_lancamento_manual_duplicado_avisa(client, supervisor, linha):
    client.force_login(supervisor)
    client.post("/scrap/lancar/", _dados(linha))
    r = client.post("/scrap/lancar/", _dados(linha), follow=True)
    assert "já lançado" in r.content.decode()
    assert RegistroScrap.objects.count() == 1


def test_lancamento_manual_erro_mostra_motivo(client, supervisor, linha):
    client.force_login(supervisor)
    r = client.post("/scrap/lancar/", _dados(linha, valor="", material="SEMPRECO"))
    assert r.status_code == 200
    assert "sem preço cadastrado" in r.content.decode()


def test_estorno_credita(client, admin_user, linha):
    lancar(linha, Decimal("500"), TipoLancamento.ORCAMENTO, "orc")
    client.force_login(admin_user)
    client.post("/scrap/lancar/", _dados(linha, estorno="on"))
    assert saldo(linha) == Decimal("600.00")


def test_estorno_do_admin_nao_depende_da_configuracao(client, admin_user, linha):
    cfg = ConfiguracaoImportacao.obter()
    cfg.tipos_movimento_estorno = ""
    cfg.save()
    lancar(linha, Decimal("500"), TipoLancamento.ORCAMENTO, "orc")
    client.force_login(admin_user)
    client.post("/scrap/lancar/", _dados(linha, estorno="on"))
    assert saldo(linha) == Decimal("600.00")
    reg = RegistroScrap.objects.get()
    assert reg.estorno is True and reg.tipo_movimento == ""


def test_supervisor_nao_ve_campo_estorno(client, supervisor, linha):
    client.force_login(supervisor)
    r = client.get("/scrap/lancar/")
    assert "estorno" not in r.context["form"].fields
    assert 'name="estorno"' not in r.content.decode()


def test_admin_ve_campo_estorno(client, admin_user, linha):
    client.force_login(admin_user)
    assert 'name="estorno"' in client.get("/scrap/lancar/").content.decode()


def test_supervisor_nao_consegue_estornar(client, supervisor, linha):
    lancar(linha, Decimal("500"), TipoLancamento.ORCAMENTO, "orc")
    client.force_login(supervisor)
    client.post("/scrap/lancar/", _dados(linha, estorno="on"))
    assert saldo(linha) == Decimal("400.00")
    assert RegistroScrap.objects.get().estorno is False


@pytest.mark.parametrize("campo,valor", [
    ("quantidade", "-2"), ("quantidade", "0"), ("valor", "-100.00"), ("valor", "0"),
])
def test_quantidade_e_valor_negativos_ou_zero_sao_invalidos(client, supervisor, linha, campo, valor):
    lancar(linha, Decimal("500"), TipoLancamento.ORCAMENTO, "orc")
    client.force_login(supervisor)
    r = client.post("/scrap/lancar/", _dados(linha, **{campo: valor}))
    assert r.status_code == 200
    assert r.context["form"].errors.get(campo)
    assert not RegistroScrap.objects.exists()
    assert saldo(linha) == Decimal("500.00")


def test_supervisor_nao_lanca_em_linha_alheia(client, supervisor, linha_b):
    client.force_login(supervisor)
    r = client.post("/scrap/lancar/", _dados(linha_b))
    assert r.status_code == 200
    assert not RegistroScrap.objects.exists()


def test_lider_nao_lanca_scrap(client, lider, linha):
    client.force_login(lider)
    assert client.get("/scrap/lancar/").status_code == 403
    assert client.post("/scrap/lancar/", _dados(linha)).status_code == 403
