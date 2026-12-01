import pytest

pytestmark = pytest.mark.django_db


def test_base_usa_tema_escuro(client, lider):
    client.force_login(lider)
    html = client.get("/linhas/").content.decode()
    assert 'data-bs-theme="dark"' in html
    assert "--wc-ambar: #f59e0b" in html
    assert 'class="wc-topo' in html


def test_login_tem_marca(client):
    html = client.get("/conta/login/").content.decode()
    assert "WIP Cash" in html and 'data-bs-theme="dark"' in html


@pytest.mark.parametrize("url", [
    "/gestao/associacao/", "/gestao/ajuste/", "/scrap/lancar/", "/scrap/importar/", "/scrap/importacoes/",
])
def test_demais_telas_no_tema(client, admin_user, linha, url):
    client.force_login(admin_user)
    r = client.get(url)
    assert r.status_code == 200
    html = r.content.decode()
    corpo = html.split("<main", 1)[1]
    assert 'class="wc-caixa' in corpo or 'class="wc-painel' in corpo
    assert "wc-btn-primario" in corpo or "/scrap/importacoes/" in r.request["PATH_INFO"]
