import time

import pytest
from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.management import call_command

pytestmark = pytest.mark.django_db


def test_sessao_cai_ao_fechar_o_navegador_e_apos_30_minutos(client, lider):
    client.force_login(lider)
    client.get("/linhas/")
    assert client.session.get_expire_at_browser_close() is True
    assert client.session.get_expiry_age() == 30 * 60
    cookie = client.cookies[settings.SESSION_COOKIE_NAME]
    assert not cookie["expires"] and not cookie["max-age"]  # cookie de sessão: some ao fechar o navegador


def test_cada_acesso_renova_a_inatividade(client, lider):
    client.force_login(lider)
    client.get("/linhas/")
    s = Session.objects.get()
    expira_antes = s.expire_date
    time.sleep(1.1)
    client.get("/linhas/")
    assert Session.objects.get().expire_date > expira_antes


def test_sessao_expirada_pede_login(client, lider):
    client.force_login(lider)
    Session.objects.update(expire_date="2000-01-01T00:00:00Z")
    r = client.get("/linhas/")
    assert r.status_code == 302 and "/conta/login/" in r["Location"]


def test_encerrar_sessoes_desconecta_todos(client, lider):
    client.force_login(lider)
    assert client.get("/linhas/").status_code == 200
    call_command("encerrar_sessoes")
    assert Session.objects.count() == 0
    assert client.get("/linhas/").status_code == 302
