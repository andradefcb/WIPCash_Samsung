import importlib.util
from pathlib import Path

import pytest

from wipcash.settings import montar_logging, origens_csrf

ARQUIVO_SETTINGS = Path(__file__).resolve().parent.parent / "wipcash" / "settings.py"


def _carregar_settings(monkeypatch, tmp_path, **env):
    """Executa settings.py como um módulo novo, com o ambiente dado (não mexe no Django ativo)."""
    for nome in ("WIPCASH_BEHIND_HTTPS_PROXY", "WIPCASH_CSRF_TRUSTED_ORIGINS", "EMAIL_TIMEOUT",
                 "WIPCASH_BASE_URL"):
        monkeypatch.delenv(nome, raising=False)
    monkeypatch.setenv("WIPCASH_LOG_DIR", str(tmp_path / "logs"))
    for nome, valor in env.items():
        monkeypatch.setenv(nome, valor)
    spec = importlib.util.spec_from_file_location("wipcash._settings_teste", ARQUIVO_SETTINGS)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.mark.parametrize("lista,base,esperado", [
    ("", "https://wipcash.empresa.local", ["https://wipcash.empresa.local"]),
    ("", "https://wipcash.empresa.local:8443/app/", ["https://wipcash.empresa.local:8443"]),
    ("", "http://localhost:8000", ["http://localhost:8000"]),
    ("", "", []),
    ("", "sem-esquema", []),
    ("https://a.local, https://b.local/ ,", "https://ignorado", ["https://a.local", "https://b.local"]),
])
def test_origens_csrf(lista, base, esperado):
    assert origens_csrf(lista, base) == esperado


def test_settings_padrao_sem_proxy(monkeypatch, tmp_path):
    s = _carregar_settings(monkeypatch, tmp_path, WIPCASH_BASE_URL="https://wipcash.empresa.local/")
    assert s.CSRF_TRUSTED_ORIGINS == ["https://wipcash.empresa.local"]
    assert not hasattr(s, "SECURE_PROXY_SSL_HEADER")
    assert not getattr(s, "SESSION_COOKIE_SECURE", False)
    assert s.EMAIL_TIMEOUT == 10


def test_settings_atras_de_proxy_https(monkeypatch, tmp_path):
    s = _carregar_settings(
        monkeypatch, tmp_path, WIPCASH_BEHIND_HTTPS_PROXY="1", EMAIL_TIMEOUT="25",
        WIPCASH_CSRF_TRUSTED_ORIGINS="https://wipcash.empresa.local,https://wipcash",
    )
    assert s.SECURE_PROXY_SSL_HEADER == ("HTTP_X_FORWARDED_PROTO", "https")
    assert s.SESSION_COOKIE_SECURE is True and s.CSRF_COOKIE_SECURE is True
    assert s.CSRF_TRUSTED_ORIGINS == ["https://wipcash.empresa.local", "https://wipcash"]
    assert s.EMAIL_TIMEOUT == 25


def test_logging_com_arquivo_cria_pasta_e_cobre_os_apps(tmp_path):
    pasta = tmp_path / "logs"
    cfg = montar_logging(pasta)
    assert pasta.is_dir()
    assert Path(cfg["handlers"]["arquivo"]["filename"]) == pasta / "wipcash.log"
    for nome in ("carteiras", "emprestimos", "scrap", "notificacoes", "django"):
        assert set(cfg["loggers"][nome]["handlers"]) == {"console", "arquivo"}
        assert cfg["loggers"][nome]["propagate"] is True  # caplog e handlers da raiz continuam vendo
    assert cfg["loggers"]["carteiras"]["level"] == "WARNING"
    assert cfg["loggers"]["django"]["level"] == "ERROR"


def test_logging_sem_arquivo(tmp_path):
    # Usado pelos testes (settings_test); o Django aplica esta configuração no setup.
    cfg = montar_logging(None)
    assert "arquivo" not in cfg["handlers"]
    assert cfg["loggers"]["scrap"]["handlers"] == ["console"]
