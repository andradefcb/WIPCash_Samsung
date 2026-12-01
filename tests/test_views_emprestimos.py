from decimal import Decimal

import pytest
from django.contrib.messages import get_messages

from carteiras.models import TipoLancamento
from carteiras.services import lancar, saldo
from emprestimos.models import PedidoEmprestimo, StatusPedido
from emprestimos.services import pedir

pytestmark = pytest.mark.django_db


@pytest.fixture
def com_saldo(linha, linha_b, admin_user):
    lancar(linha_b, Decimal("500.00"), TipoLancamento.ORCAMENTO, "Orçamento", por=admin_user)
    lancar(linha, Decimal("100.00"), TipoLancamento.ORCAMENTO, "Orçamento", por=admin_user)


@pytest.fixture
def pedido(com_saldo, linha, linha_b, lider):
    return pedir(linha, linha_b, Decimal("50.00"), "Falta verba", lider)


def test_lider_pede_emprestimo(client, lider, linha, linha_b, com_saldo):
    client.force_login(lider)
    r = client.get(f"/emprestimos/novo/{linha.pk}/")
    assert r.status_code == 200
    assert "Linha 2 — saldo US$ 500,00" in r.content.decode()
    r = client.post(f"/emprestimos/novo/{linha.pk}/", {
        "credora": linha_b.pk, "valor": "50.00", "motivo": "Falta verba"})
    p = PedidoEmprestimo.objects.get()
    assert p.status == StatusPedido.AGUARDANDO_CREDOR
    assert r.status_code == 302 and r["Location"] == f"/emprestimos/{p.pk}/"


def test_lider_nao_pede_por_linha_alheia(client, lider, linha_b):
    client.force_login(lider)
    assert client.get(f"/emprestimos/novo/{linha_b.pk}/").status_code == 404
    r = client.post(f"/emprestimos/novo/{linha_b.pk}/", {"credora": 1, "valor": "1", "motivo": "x"})
    assert r.status_code == 404
    assert not PedidoEmprestimo.objects.exists()


def test_erro_de_servico_no_formulario(client, lider, linha, linha_b, com_saldo):
    client.force_login(lider)
    r = client.post(f"/emprestimos/novo/{linha.pk}/", {
        "credora": linha_b.pk, "valor": "900.00", "motivo": "x"})
    assert r.status_code == 200
    assert "saldo suficiente" in r.content.decode()
    assert not PedidoEmprestimo.objects.exists()


def test_credora_nao_inclui_a_propria_linha(client, lider, linha):
    client.force_login(lider)
    r = client.post(f"/emprestimos/novo/{linha.pk}/", {
        "credora": linha.pk, "valor": "1", "motivo": "x"})
    assert r.status_code == 200 and not PedidoEmprestimo.objects.exists()


def test_fluxo_pelas_telas_ate_aprovado(
    client, pedido, linha, linha_b, lider, lider_b, supervisor, coordenador, supervisor_b, coordenador_b
):
    base = f"/emprestimos/{pedido.pk}/"
    client.force_login(lider_b)
    assert client.post(base + "aceitar/").status_code == 302
    for u in (supervisor, coordenador, supervisor_b, coordenador_b):
        client.force_login(u)
        assert client.get(base).status_code == 200
        assert client.post(base + "aprovar/", {"comentario": "ok"}).status_code == 302
    pedido.refresh_from_db()
    assert pedido.status == StatusPedido.APROVADO
    assert saldo(linha) == Decimal("150.00") and saldo(linha_b) == Decimal("450.00")
    client.force_login(lider)
    html = client.get(base).content.decode()
    assert "Sistema" not in html and "ok" in html


def test_estranho_nao_ve_detalhe(client, pedido, admin_user, supervisor, coordenador):
    from conftest import _criar
    outro = _criar("outro", "lider")
    client.force_login(outro)
    base = f"/emprestimos/{pedido.pk}/"
    assert client.get(base).status_code == 404
    assert client.post(base + "cancelar/").status_code == 404
    client.force_login(admin_user)
    assert client.get(base).status_code == 200
    client.force_login(supervisor)
    assert client.get(base).status_code == 200


def test_erro_de_servico_vira_mensagem(client, pedido, lider_b, supervisor):
    client.force_login(lider_b)
    client.post(f"/emprestimos/{pedido.pk}/aceitar/")
    client.force_login(supervisor)
    url = f"/emprestimos/{pedido.pk}/aprovar/"
    client.post(url)
    r = client.post(url)
    assert r.status_code == 302 and r["Location"] == f"/emprestimos/{pedido.pk}/"
    msgs = [(m.level_tag, str(m)) for m in get_messages(r.wsgi_request)]
    assert any(t == "error" and "já aprovou" in m for t, m in msgs)


def test_get_em_acao_nao_altera(client, pedido, lider_b):
    client.force_login(lider_b)
    assert client.get(f"/emprestimos/{pedido.pk}/aceitar/").status_code == 405
    pedido.refresh_from_db()
    assert pedido.status == StatusPedido.AGUARDANDO_CREDOR


def test_acao_desconhecida_404(client, pedido, lider_b):
    client.force_login(lider_b)
    assert client.post(f"/emprestimos/{pedido.pk}/apagar/").status_code == 404


def test_cancelar_e_recusar(client, pedido, lider, lider_b):
    client.force_login(lider)
    client.post(f"/emprestimos/{pedido.pk}/cancelar/")
    pedido.refresh_from_db()
    assert pedido.status == StatusPedido.CANCELADO
    html = client.get(f"/emprestimos/{pedido.pk}/").content.decode()
    assert "Cancelado" in html


def test_lista_abas_e_badge(client, pedido, lider, lider_b, supervisor):
    client.force_login(lider_b)
    r = client.get("/emprestimos/")
    assert r.status_code == 200
    assert f"/emprestimos/{pedido.pk}/" in r.content.decode()
    assert 'wc-selo wc-selo--alerta">1<' in r.content.decode()  # contador de pendências no menu
    client.force_login(lider)
    html = client.get("/emprestimos/?aba=enviados").content.decode()
    assert f"/emprestimos/{pedido.pk}/" in html
    html = client.get("/emprestimos/").content.decode()
    assert f"/emprestimos/{pedido.pk}/" not in html  # nada para a ação do solicitante
    client.force_login(supervisor)
    assert f"/emprestimos/{pedido.pk}/" in client.get("/emprestimos/?aba=todos").content.decode()


def test_painel_linka_pedido(client, pedido, lider_b, supervisor):
    client.force_login(lider_b)
    client.post(f"/emprestimos/{pedido.pk}/aceitar/")
    client.force_login(supervisor)
    assert f"/emprestimos/{pedido.pk}/" in client.get("/gestao/").content.decode()


def test_anonimo_vai_para_login(client):
    assert client.get("/emprestimos/").status_code == 302


def _forms(html):
    import re
    return re.findall(r"(<form method=\"post\"[^>]*>.*?</form>)", html, flags=re.S)


@pytest.mark.parametrize("etapa", ["credor", "chefia"])
def test_comentario_e_textarea_e_enter_nao_aprova(client, pedido, lider_b, supervisor, etapa):
    if etapa == "chefia":
        client.force_login(lider_b)
        client.post(f"/emprestimos/{pedido.pk}/aceitar/")
        client.force_login(supervisor)
    else:
        client.force_login(lider_b)
    html = client.get(f"/emprestimos/{pedido.pk}/").content.decode()
    assert 'type="text" name="comentario"' not in html
    acoes = [f for f in _forms(html) if "comentario" in f]
    assert acoes, "o formulário de decisão precisa ter o campo de comentário"
    for f in acoes:
        assert '<textarea name="comentario"' in f
        assert "csrfmiddlewaretoken" in f


def test_cancelar_fica_em_formulario_proprio(client, pedido, lider):
    client.force_login(lider)
    html = client.get(f"/emprestimos/{pedido.pk}/").content.decode()
    form_cancelar = [f for f in _forms(html) if "/cancelar/" in f]
    assert len(form_cancelar) == 1
    assert "/aceitar/" not in form_cancelar[0] and "/aprovar/" not in form_cancelar[0]


@pytest.mark.parametrize("etapa", ["credor", "chefia"])
def test_pedido_de_mes_anterior_nao_mostra_aceitar_nem_aprovar(
        client, pedido, lider, lider_b, supervisor, etapa):
    from datetime import date

    from emprestimos.services import responder_credor

    if etapa == "chefia":
        responder_credor(pedido, lider_b, aceita=True)
    PedidoEmprestimo.objects.filter(pk=pedido.pk).update(competencia=date(2020, 1, 1))
    client.force_login(lider_b if etapa == "credor" else supervisor)
    html = client.get(f"/emprestimos/{pedido.pk}/").content.decode()
    assert "Aceitar" not in html and "Aprovar" not in html
    client.force_login(lider)
    assert "Cancelar" in client.get(f"/emprestimos/{pedido.pk}/").content.decode()


def test_novo_pedido_no_estilo_transferencia(client, lider, linha, linha_b, com_saldo):
    client.force_login(lider)
    html = client.get(f"/emprestimos/novo/{linha.pk}/").content.decode()
    assert "Sua linha (recebe)" in html and "Pedir à linha (empresta)" in html
    assert "US$ 100,00" in html  # saldo da linha solicitante
    assert "wc-btn-primario" in html


def test_detalhe_aprovado_mostra_selo_verde(client, pedido, lider, lider_b, supervisor, coordenador,
                                            supervisor_b, coordenador_b):
    from emprestimos.services import decidir_chefia, responder_credor
    responder_credor(pedido, lider_b, aceita=True)
    for u in (supervisor, coordenador, supervisor_b, coordenador_b):
        decidir_chefia(pedido, u, aprova=True)
    client.force_login(lider)
    html = client.get(f"/emprestimos/{pedido.pk}/").content.decode()
    assert 'wc-selo wc-selo--ok">Aprovado' in html
    assert 'class="wc-tempo' in html


def test_lista_em_itens_de_extrato(client, pedido, lider):
    client.force_login(lider)
    html = client.get("/emprestimos/?aba=enviados").content.decode()
    assert 'class="wc-lista__item' in html and "US$ 50,00" in html
