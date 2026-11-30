import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError

from carteiras.models import Linha
from carteiras.services import saldo
from core.models import Usuario
from scrap.models import RegistroScrap
from wipcash.settings import checar_seguranca


@pytest.mark.django_db
def test_demo_idempotente_e_estoura_l02(monkeypatch, settings):
    settings.DEBUG = True
    monkeypatch.setenv("WIPCASH_DEMO_SENHA", "senha-demo-123")
    call_command("demo")
    scraps = RegistroScrap.objects.count()
    lancamentos = Linha.objects.get(codigo_sap="L02").lancamentos.count()
    call_command("demo")
    assert Linha.objects.count() == 4
    assert Usuario.objects.count() == 9
    assert RegistroScrap.objects.count() == scraps > 0
    l02 = Linha.objects.get(codigo_sap="L02")
    assert l02.lancamentos.count() == lancamentos
    assert saldo(l02) < 0
    assert saldo(Linha.objects.get(codigo_sap="L01")) > 0
    assert Usuario.objects.get(username="lider2").check_password("senha-demo-123")
    assert l02.lider_atual.username == "lider2"


@pytest.mark.django_db
def test_demo_gera_senha_quando_nao_definida(monkeypatch, settings, capsys):
    settings.DEBUG = True
    monkeypatch.delenv("WIPCASH_DEMO_SENHA", raising=False)
    call_command("demo")
    assert "Senha de demonstração" in capsys.readouterr().out


@pytest.mark.django_db
def test_demo_recusa_sem_debug(settings):
    settings.DEBUG = False
    with pytest.raises(CommandError):
        call_command("demo")
    assert Usuario.objects.count() == 0


def test_checar_seguranca():
    with pytest.raises(ImproperlyConfigured, match="Defina SECRET_KEY em produção"):
        checar_seguranca(False, "dev-only-insecure-key-nao-usar-em-producao")
    checar_seguranca(True, "dev-only-insecure-key-nao-usar-em-producao")
    checar_seguranca(False, "uma-chave-real")
