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
