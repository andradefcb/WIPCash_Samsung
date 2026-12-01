"""Configurações do WIP Cash. Segredos e ambiente vêm de variáveis de ambiente."""

import os
from pathlib import Path
from urllib.parse import urlsplit

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def _bool(nome, padrao):
    return os.environ.get(nome, str(padrao)).strip().lower() in ("1", "true", "yes", "sim")


_SECRET_KEY_DEV = "dev-only-insecure-key-nao-usar-em-producao"


def checar_seguranca(debug, secret_key):
    """Em produção (DEBUG desligado) a SECRET_KEY de desenvolvimento é proibida."""
    if not debug and secret_key == _SECRET_KEY_DEV:
        raise ImproperlyConfigured("Defina SECRET_KEY em produção")


def origens_csrf(lista: str, base_url: str) -> list[str]:
    """Origens confiáveis para o CSRF: a lista explícita (vírgulas) ou a origem da base URL."""
    explicitas = [o.strip().rstrip("/") for o in (lista or "").split(",") if o.strip()]
    if explicitas:
        return explicitas
    partes = urlsplit((base_url or "").strip())
    if partes.scheme and partes.netloc:
        return [f"{partes.scheme}://{partes.netloc}"]
    return []


APPS_COM_LOG = ("carteiras", "emprestimos", "scrap", "notificacoes")


def montar_logging(pasta: Path | None) -> dict:
    """Console sempre; com `pasta`, também arquivo rotativo em <pasta>/wipcash.log (cria a pasta)."""
    handlers = {"console": {"class": "logging.StreamHandler", "formatter": "padrao"}}
    if pasta is not None:
        pasta = Path(pasta)
        pasta.mkdir(parents=True, exist_ok=True)
        handlers["arquivo"] = {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(pasta / "wipcash.log"),
            "maxBytes": 5 * 1024 * 1024,
            "backupCount": 5,
            "encoding": "utf-8",
            "delay": True,
            "formatter": "padrao",
        }
    nomes = list(handlers)
    loggers = {app: {"handlers": nomes, "level": "WARNING", "propagate": True} for app in APPS_COM_LOG}
    loggers["django"] = {"handlers": nomes, "level": "ERROR", "propagate": True}
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"padrao": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
        "handlers": handlers,
        "loggers": loggers,
    }


# Padrão claramente só para desenvolvimento; em produção defina SECRET_KEY.
SECRET_KEY = os.environ.get("SECRET_KEY", _SECRET_KEY_DEV)
DEBUG = _bool("DEBUG", True)
checar_seguranca(DEBUG, SECRET_KEY)
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "core",
    "notificacoes",
    "carteiras",
    "scrap",
    "emprestimos",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "wipcash.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "wipcash.wsgi.application"

DATABASES = {
    "default": dj_database_url.config(
        env="DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}"
    )
}

AUTH_USER_MODEL = "core.Usuario"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "pt-br"
TIME_ZONE = os.environ.get("WIPCASH_TZ", "America/Sao_Paulo")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "/"

# Sessão: o login cai ao fechar o navegador e após N minutos sem uso (cada acesso renova o prazo).
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_AGE = int(os.environ.get("WIPCASH_SESSAO_MINUTOS", "30")) * 60
SESSION_SAVE_EVERY_REQUEST = True
LOGOUT_REDIRECT_URL = "login"

EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = os.environ.get("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "25"))
EMAIL_HOST_USER = os.environ.get("EMAIL_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_PASSWORD", "")
EMAIL_USE_TLS = _bool("EMAIL_USE_TLS", False)
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "wipcash@localhost")
# Sem timeout, um SMTP travado prenderia a requisição (o e-mail sai depois do commit).
EMAIL_TIMEOUT = int(os.environ.get("EMAIL_TIMEOUT", "10"))

WIPCASH_BASE_URL = os.environ.get("WIPCASH_BASE_URL", "http://localhost:8000").rstrip("/")

# Atrás de proxy reverso com HTTPS, o Django precisa confiar na origem pública para o CSRF.
CSRF_TRUSTED_ORIGINS = origens_csrf(
    os.environ.get("WIPCASH_CSRF_TRUSTED_ORIGINS", ""), WIPCASH_BASE_URL
)
if _bool("WIPCASH_BEHIND_HTTPS_PROXY", False):
    # Só ligue se o app for acessível apenas pelo proxy (que define X-Forwarded-Proto).
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

LOGGING = montar_logging(Path(os.environ.get("WIPCASH_LOG_DIR", BASE_DIR / "logs")))
