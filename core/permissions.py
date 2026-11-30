from core.models import Papel


def e_admin(usuario):
    return bool(usuario.is_superuser or usuario.papel == Papel.ADMIN)
