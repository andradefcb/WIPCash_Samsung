from .settings import *  # noqa: F401,F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# Nos testes, só console (nada de arquivo de log no repositório).
LOGGING = montar_logging(None)  # noqa: F405
