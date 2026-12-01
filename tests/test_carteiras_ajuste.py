from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.messages import get_messages

from carteiras.ciclo import abrir_mes
from carteiras.models import Lancamento, OrcamentoMensal, TipoLancamento
from carteiras.services import atualizar_orcamento, competencia_atual, saldo

AJUSTE, ORCAMENTO = TipoLancamento.AJUSTE, TipoLancamento.ORCAMENTO


def _mes_seguinte(c):
    return (c + timedelta(days=32)).replace(day=1)


def _mes_anterior(c):
    return (c - timedelta(days=1)).replace(day=1)


# ---------- página de ajuste ----------

def test_admin_lanca_ajuste(client, admin_user, linha):
    client.force_login(admin_user)
    assert client.get("/gestao/ajuste/").status_code == 200
    r = client.post("/gestao/ajuste/", {
        "linha": linha.pk, "valor": "-25.50", "justificativa": "Correção de lançamento duplicado",
    })
    assert r.status_code == 302 and r["Location"] == "/gestao/ajuste/"
    lanc = Lancamento.objects.get()
    assert lanc.tipo == AJUSTE and lanc.valor == Decimal("-25.50")
    assert lanc.descricao == "Ajuste: Correção de lançamento duplicado"
    assert lanc.criado_por == admin_user and lanc.competencia == competencia_atual()
    assert saldo(linha) == Decimal("-25.50")
    assert any("Ajuste lançado" in str(m) for m in get_messages(r.wsgi_request))


@pytest.mark.parametrize("dados,campo", [
    ({"valor": "0", "justificativa": "Justificativa ok"}, "valor"),
    ({"valor": "10", "justificativa": "abc"}, "justificativa"),
    ({"valor": "10", "justificativa": "     "}, "justificativa"),
])
def test_ajuste_invalido_nao_lanca(client, admin_user, linha, dados, campo):
    client.force_login(admin_user)
    r = client.post("/gestao/ajuste/", {"linha": linha.pk, **dados})
    assert r.status_code == 200
    assert r.context["form"].errors.get(campo)
    assert not Lancamento.objects.exists()


def test_ajuste_em_linha_inativa_e_invalido(client, admin_user, linha):
    linha.ativa = False
    linha.save()
    client.force_login(admin_user)
    r = client.post("/gestao/ajuste/", {"linha": linha.pk, "valor": "10", "justificativa": "Justificativa"})
    assert r.status_code == 200 and r.context["form"].errors.get("linha")
    assert not Lancamento.objects.exists()


@pytest.mark.parametrize("usuario", ["supervisor", "coordenador", "lider"])
def test_so_admin_acessa_ajuste(client, request, linha, usuario):
    client.force_login(request.getfixturevalue(usuario))
    assert client.get("/gestao/ajuste/").status_code == 403
    r = client.post("/gestao/ajuste/", {"linha": linha.pk, "valor": "10", "justificativa": "Justificativa"})
    assert r.status_code == 403
    assert not Lancamento.objects.exists()


def test_menu_mostra_ajuste_so_para_admin(client, admin_user, supervisor, linha):
    client.force_login(admin_user)
    assert 'href="/gestao/ajuste/"' in client.get("/gestao/").content.decode()
    client.force_login(supervisor)
    assert 'href="/gestao/ajuste/"' not in client.get("/gestao/").content.decode()


# ---------- atualizar_orcamento ----------

def test_aumentar_orcamento_de_mes_aberto_gera_ajuste(db, linha, admin_user):
    atual = competencia_atual()
    OrcamentoMensal.objects.create(linha=linha, competencia=atual, valor=Decimal("1000"))
    abrir_mes(atual)
    orc = atualizar_orcamento(linha, atual, Decimal("1200"), por=admin_user)
    assert orc.valor == Decimal("1200.00")
    assert OrcamentoMensal.objects.get().valor == Decimal("1200.00")
    aj = Lancamento.objects.get(tipo=AJUSTE)
    assert aj.valor == Decimal("200.00") and aj.criado_por == admin_user
    assert aj.descricao == "Ajuste de orçamento (de US$ 1.000,00 para US$ 1.200,00)"
    assert saldo(linha) == Decimal("1200.00")


def test_reduzir_orcamento_de_mes_aberto_gera_ajuste_negativo(db, linha, admin_user):
    atual = competencia_atual()
    OrcamentoMensal.objects.create(linha=linha, competencia=atual, valor=Decimal("1000"))
    abrir_mes(atual)
    atualizar_orcamento(linha, atual, Decimal("700"), por=admin_user)
    atualizar_orcamento(linha, atual, Decimal("750"), por=admin_user)
    assert list(
        Lancamento.objects.filter(tipo=AJUSTE).order_by("id").values_list("valor", flat=True)
    ) == [Decimal("-300.00"), Decimal("50.00")]
    assert saldo(linha) == Decimal("750.00")


def test_mesmo_valor_nao_lanca(db, linha, admin_user):
    atual = competencia_atual()
    OrcamentoMensal.objects.create(linha=linha, competencia=atual, valor=Decimal("1000"))
    abrir_mes(atual)
    atualizar_orcamento(linha, atual, Decimal("1000.00"), por=admin_user)
    assert not Lancamento.objects.filter(tipo=AJUSTE).exists()


def test_orcamento_novo_do_mes_corrente_nao_aberto_e_creditado(db, linha, admin_user):
    atual = competencia_atual()
    abrir_mes(atual)  # linha estava sem orçamento: nada creditado
    atualizar_orcamento(linha, atual, Decimal("800"), por=admin_user)
    lanc = Lancamento.objects.get()
    assert lanc.tipo == ORCAMENTO and lanc.valor == Decimal("800.00")
    assert lanc.referencia == f"orcamento:{atual:%Y-%m}"
    assert saldo(linha) == Decimal("800.00")
    # abrir_mes de novo não credita em dobro
    abrir_mes(atual)
    assert saldo(linha) == Decimal("800.00")


def test_orcamento_de_mes_futuro_so_e_salvo(db, linha, admin_user):
    futuro = _mes_seguinte(competencia_atual())
    atualizar_orcamento(linha, futuro, Decimal("500"), por=admin_user)
    assert OrcamentoMensal.objects.get(competencia=futuro).valor == Decimal("500.00")
    assert not Lancamento.objects.exists()
    abrir_mes(futuro)
    assert saldo(linha, futuro) == Decimal("500.00")


def test_orcamento_de_mes_anterior_nao_aberto_e_creditado_no_proprio_mes(db, linha, admin_user):
    anterior = _mes_anterior(competencia_atual())
    atualizar_orcamento(linha, anterior, Decimal("300"), por=admin_user)
    assert saldo(linha, anterior) == Decimal("300.00")
    assert saldo(linha) == Decimal("0.00")


def test_orcamento_zero_nao_aberto_nao_lanca(db, linha, admin_user):
    atualizar_orcamento(linha, competencia_atual(), Decimal("0"), por=admin_user)
    assert OrcamentoMensal.objects.exists() and not Lancamento.objects.exists()


def test_linha_inativa_nao_aberta_nao_e_creditada(db, linha, admin_user):
    linha.ativa = False
    linha.save()
    atualizar_orcamento(linha, competencia_atual(), Decimal("300"), por=admin_user)
    assert not Lancamento.objects.exists()


# ---------- admin do Django ----------

def _post_linha(linha, orcamentos):
    dados = {
        "nome": linha.nome, "codigo_sap": linha.codigo_sap,
        "supervisor": linha.supervisor_id, "coordenador": linha.coordenador_id, "ativa": "on",
        "orcamentos-TOTAL_FORMS": str(len(orcamentos)),
        "orcamentos-INITIAL_FORMS": str(sum(1 for o in orcamentos if o.get("id"))),
        "orcamentos-MIN_NUM_FORMS": "0", "orcamentos-MAX_NUM_FORMS": "1000",
    }
    for i, o in enumerate(orcamentos):
        dados[f"orcamentos-{i}-id"] = o.get("id", "")
        dados[f"orcamentos-{i}-linha"] = linha.pk
        dados[f"orcamentos-{i}-competencia"] = o["competencia"]
        dados[f"orcamentos-{i}-valor"] = o["valor"]
    return dados


def test_admin_altera_orcamento_de_mes_aberto_gera_ajuste(client, admin_user, linha):
    atual = competencia_atual()
    orc = OrcamentoMensal.objects.create(linha=linha, competencia=atual, valor=Decimal("1000"))
    abrir_mes(atual)
    client.force_login(admin_user)
    r = client.post(
        f"/admin/carteiras/linha/{linha.pk}/change/",
        _post_linha(linha, [{"id": orc.pk, "competencia": atual.isoformat(), "valor": "1100.00"}]),
    )
    assert r.status_code == 302, r.content.decode()[:2000]
    assert OrcamentoMensal.objects.get().valor == Decimal("1100.00")
    aj = Lancamento.objects.get(tipo=AJUSTE)
    assert aj.valor == Decimal("100.00") and aj.criado_por == admin_user
    assert saldo(linha) == Decimal("1100.00")


def test_admin_cria_orcamento_do_mes_corrente_credita(client, admin_user, linha):
    atual = competencia_atual()
    client.force_login(admin_user)
    r = client.post(
        f"/admin/carteiras/linha/{linha.pk}/change/",
        _post_linha(linha, [{"competencia": atual.isoformat(), "valor": "900.00"}]),
    )
    assert r.status_code == 302, r.content.decode()[:2000]
    assert Lancamento.objects.get().tipo == ORCAMENTO
    assert saldo(linha) == Decimal("900.00")


def test_admin_nao_muda_competencia_de_orcamento_existente(client, admin_user, linha):
    atual = competencia_atual()
    orc = OrcamentoMensal.objects.create(linha=linha, competencia=atual, valor=Decimal("1000"))
    client.force_login(admin_user)
    futuro = _mes_seguinte(atual)
    r = client.post(
        f"/admin/carteiras/linha/{linha.pk}/change/",
        _post_linha(linha, [{"id": orc.pk, "competencia": futuro.isoformat(), "valor": "1000.00"}]),
    )
    assert r.status_code == 200
    orc.refresh_from_db()
    assert orc.competencia == atual


def test_orcamento_nao_pode_ser_apagado_pelo_admin():
    from django.contrib import admin as django_admin

    from carteiras.admin import OrcamentoMensalInline
    from carteiras.models import Linha

    inline = OrcamentoMensalInline(Linha, django_admin.site)
    assert inline.can_delete is False
