from decimal import Decimal

import pytest

from carteiras.models import OrcamentoMensal, TipoLancamento
from carteiras.services import competencia_atual, lancar, remover_lider
from core.models import Papel, Usuario

pytestmark = pytest.mark.django_db


def _orcar(linha, valor):
    OrcamentoMensal.objects.create(linha=linha, competencia=competencia_atual(), valor=Decimal(valor))
    lancar(linha, Decimal(valor), TipoLancamento.ORCAMENTO, "Orçamento")


def _scrap(linha, valor):
    lancar(linha, -Decimal(valor), TipoLancamento.SCRAP, "Scrap")


def test_dashboard_mostra_indicadores_e_cartoes(client, coordenador, linha):
    _orcar(linha, "1000"); _scrap(linha, "1100")
    client.force_login(coordenador)
    html = client.get("/gestao/").content.decode()
    for texto in ["Saldo total", "Consumo do mês", "Linhas estouradas", "Aprovações pendentes",
                  "Ranking de consumo", "⚠ estourada", "110%", "1 de 1", f"/linhas/{linha.pk}/"]:
        assert texto in html, texto


def test_estouradas_primeiro_na_grade(client, admin_user, linha, linha_b):
    _orcar(linha, "1000"); _scrap(linha, "100")
    _orcar(linha_b, "100"); _scrap(linha_b, "300")
    client.force_login(admin_user)
    html = client.get("/gestao/").content.decode()
    grade = html.split('id="grade-linhas"', 1)[1].split('id="coluna-lateral"', 1)[0]
    assert grade.index("Linha 2") < grade.index("Linha 1")


def test_linha_sem_orcamento_no_dashboard(client, admin_user, linha):
    _scrap(linha, "10")
    client.force_login(admin_user)
    assert "sem orçamento" in client.get("/gestao/").content.decode()


def test_linha_sem_lider_no_dashboard(client, admin_user, supervisor, linha):
    remover_lider(linha, por=supervisor)
    client.force_login(admin_user)
    assert "sem líder" in client.get("/gestao/").content.decode()


def test_dashboard_vazio(client):
    sup = Usuario.objects.create_user("sup_vazio", email="sv@x.com", password="x", papel=Papel.SUPERVISOR)
    client.force_login(sup)
    r = client.get("/gestao/")
    assert r.status_code == 200
    assert "Nenhuma linha sob sua responsabilidade" in r.content.decode()


def test_pendencia_tem_botao_revisar(client, linha, linha_b, lider, lider_b, coordenador):
    from emprestimos.services import pedir, responder_credor
    _orcar(linha_b, "1000")
    pedido = pedir(linha, linha_b, Decimal("600"), "cobrir scrap", lider)
    responder_credor(pedido, lider_b, aceita=True)
    client.force_login(coordenador)
    html = client.get("/gestao/").content.decode()
    assert "Revisar" in html and f"/emprestimos/{pedido.pk}/" in html
    assert "US$ 600,00 em análise" in html


def test_coluna_lateral_fica_fixa(client, admin_user, linha):
    client.force_login(admin_user)
    html = client.get("/gestao/").content.decode()
    import re
    tag = re.search(r'<div[^>]*id="coluna-lateral"[^>]*>', html).group(0)
    assert "wc-fixo" in tag


def test_indicador_de_estouradas_mostra_nome(client, admin_user, linha):
    _scrap(linha, "10")
    client.force_login(admin_user)
    html = client.get("/gestao/").content.decode()
    indicador = html.split("Linhas estouradas", 1)[1].split("Aprovações pendentes", 1)[0]
    assert "L01 — Linha 1" in indicador
