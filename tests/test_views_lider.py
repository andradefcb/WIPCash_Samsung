from datetime import date
from decimal import Decimal

import pytest
from django.utils import timezone

from carteiras.models import OrcamentoMensal, TipoLancamento
from carteiras.services import competencia_atual, lancar, remover_lider
from core.permissions import papel_requerido


def test_anonimo_vai_para_login(client):
    r = client.get("/linhas/")
    assert r.status_code == 302 and "/conta/login/" in r["Location"]


def test_home_anonimo_vai_para_login(client):
    assert client.get("/").status_code == 302


def test_login_renderiza(client):
    assert client.get("/conta/login/").status_code == 200


def test_logout_via_post(client, lider):
    client.force_login(lider)
    assert client.post("/conta/logout/").status_code == 302


def test_lider_ve_suas_linhas(client, lider, linha, linha_b):
    comp = competencia_atual()
    OrcamentoMensal.objects.create(linha=linha, competencia=comp, valor=Decimal("1000"))
    lancar(linha, Decimal("1000"), TipoLancamento.ORCAMENTO, "orç")
    lancar(linha, Decimal("-250"), TipoLancamento.SCRAP, "s")
    client.force_login(lider)
    r = client.get("/linhas/")
    assert r.status_code == 200
    html = r.content.decode()
    assert linha.nome in html and "US$" in html
    assert linha_b.nome not in html
    assert "US$ 750,00" in html and "wc-valor-positivo" in html
    assert "US$ 250,00" in html
    assert "25% consumido" in html


def test_saldo_negativo_text_danger(client, lider, linha):
    lancar(linha, Decimal("-10"), TipoLancamento.SCRAP, "s")
    client.force_login(lider)
    html = client.get("/linhas/").content.decode()
    assert "wc-valor-negativo" in html and "⚠ estourada" in html


def test_lider_nao_ve_extrato_de_outra_linha(client, lider, linha_b):
    client.force_login(lider)
    assert client.get(f"/linhas/{linha_b.pk}/").status_code == 404


def test_supervisor_ve_extrato_da_sua_linha(client, supervisor, linha):
    client.force_login(supervisor)
    r = client.get(f"/linhas/{linha.pk}/")
    assert r.status_code == 200 and linha.nome in r.content.decode()


def test_extrato_filtra_competencia(client, lider, linha):
    lancar(linha, Decimal("100"), TipoLancamento.ORCAMENTO, "DESC-NOV", competencia=date(2026, 11, 1))
    lancar(linha, Decimal("200"), TipoLancamento.ORCAMENTO, "DESC-DEZ", competencia=date(2026, 12, 1))
    client.force_login(lider)
    html = client.get(f"/linhas/{linha.pk}/?competencia=2026-11").content.decode()
    assert "DESC-NOV" in html and "DESC-DEZ" not in html
    assert 'value="2026-12"' in html


def test_extrato_ordem_mais_novo_primeiro(client, lider, linha):
    comp = competencia_atual()
    lancar(linha, Decimal("100"), TipoLancamento.ORCAMENTO, "PRIMEIRO", competencia=comp)
    lancar(linha, Decimal("-1"), TipoLancamento.SCRAP, "SEGUNDO", competencia=comp)
    client.force_login(lider)
    html = client.get(f"/linhas/{linha.pk}/").content.decode()
    assert html.index("SEGUNDO") < html.index("PRIMEIRO")


@pytest.mark.parametrize("valor", ["lixo", "2026-13", "", "2026-1-1"])
def test_competencia_invalida_cai_na_atual(client, lider, linha, valor):
    lancar(linha, Decimal("100"), TipoLancamento.ORCAMENTO, "ATUAL")
    client.force_login(lider)
    r = client.get(f"/linhas/{linha.pk}/", {"competencia": valor})
    assert r.status_code == 200 and "ATUAL" in r.content.decode()


def test_home_redireciona_por_papel(client, lider, supervisor, coordenador, admin_user):
    for u, destino in [
        (lider, "/linhas/"), (supervisor, "/gestao/"),
        (coordenador, "/gestao/"), (admin_user, "/gestao/"),
    ]:
        client.force_login(u)
        r = client.get("/")
        assert r.status_code == 302 and r["Location"] == destino, u


def test_linha_sem_lider_renderiza(client, admin_user, linha):
    remover_lider(linha, admin_user)
    client.force_login(admin_user)
    r = client.get(f"/linhas/{linha.pk}/")
    assert r.status_code == 200
    assert "Pedir empréstimo" not in r.content.decode()


def test_botao_pedir_emprestimo_so_para_o_lider_atual(client, lider, lider_b, supervisor, admin_user, linha):
    url = f"/linhas/{linha.pk}/"
    client.force_login(lider)
    assert f"/emprestimos/novo/{linha.pk}/" in client.get(url).content.decode()
    for u in (supervisor, admin_user):
        client.force_login(u)
        assert "Pedir empréstimo" not in client.get(url).content.decode()


def test_painel_lista_linhas_e_bloqueia_lider(client, lider, supervisor, linha):
    client.force_login(lider)
    assert client.get("/gestao/").status_code == 403
    client.force_login(supervisor)
    r = client.get("/gestao/")
    assert r.status_code == 200 and linha.nome in r.content.decode()


def test_navbar_por_papel(client, lider, supervisor):
    client.force_login(lider)
    assert "/gestao/" not in client.get("/linhas/").content.decode()
    client.force_login(supervisor)
    assert "/gestao/" in client.get("/gestao/").content.decode()


def test_papel_requerido_admin_passa(rf, admin_user, lider):
    from django.core.exceptions import PermissionDenied

    @papel_requerido("supervisor")
    def v(request):
        return "ok"

    req = rf.get("/")
    req.user = admin_user
    assert v(req) == "ok"
    req.user = lider
    with pytest.raises(PermissionDenied):
        v(req)


def test_linha_inativa_nao_mostra_pedir_emprestimo(client, lider, linha):
    client.force_login(lider)
    assert "Pedir empréstimo" in client.get(f"/linhas/{linha.pk}/").content.decode()
    linha.ativa = False
    linha.save()
    assert "Pedir empréstimo" not in client.get(f"/linhas/{linha.pk}/").content.decode()


def test_extrato_mostra_data_do_scrap(client, lider, linha, admin_user):
    from scrap.models import OrigemScrap
    from scrap.services import ScrapEntrada, registrar_scraps

    hoje = timezone.localdate()
    data_scrap = hoje.replace(day=1) if hoje.day != 1 else hoje
    registrar_scraps(
        [ScrapEntrada("4900009", "1", data_scrap, linha.codigo_sap, "M", Decimal("1"), Decimal("5"))],
        OrigemScrap.MANUAL, admin_user,
    )
    lancar(linha, Decimal("10"), TipoLancamento.AJUSTE, "AJ")
    client.force_login(lider)
    r = client.get(f"/linhas/{linha.pk}/")
    lancs = {l.descricao: l for l in r.context["lancamentos"]}
    scrap = next(l for d, l in lancs.items() if d.startswith("Scrap"))
    assert scrap.data_exibida == data_scrap
    assert lancs["AJ"].data_exibida == timezone.localtime(lancs["AJ"].criado_em).date()
    assert data_scrap.strftime("%d/%m/%Y") in r.content.decode()


def test_extrato_lista_movimentacoes_no_estilo_banco(client, lider, linha):
    lancar(linha, Decimal("500"), TipoLancamento.ORCAMENTO, "ORC-X")
    lancar(linha, Decimal("-120.5"), TipoLancamento.SCRAP, "SCRAP-X")
    client.force_login(lider)
    html = client.get(f"/linhas/{linha.pk}/").content.decode()
    assert html.count('class="wc-lista__item') == 2
    assert "US$ -120,50" in html and "US$ 500,00" in html
    assert "wc-marcador--debito" in html and "wc-marcador--credito" in html
    assert 'class="wc-cartao' in html


def test_minhas_linhas_tem_acoes_rapidas(client, lider, linha):
    client.force_login(lider)
    html = client.get("/linhas/").content.decode()
    assert "Pedir empréstimo" in html and f"/emprestimos/novo/{linha.pk}/" in html
    assert "Extrato" in html and f"/linhas/{linha.pk}/" in html
