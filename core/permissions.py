from core.models import Papel


def e_admin(usuario):
    return bool(usuario.is_superuser or usuario.papel == Papel.ADMIN)


def papel_requerido(*papeis):
    """Exige login e um dos papéis; admin sempre passa. Caso contrário, 403."""
    from functools import wraps

    from django.contrib.auth.decorators import login_required
    from django.core.exceptions import PermissionDenied

    def decorador(view):
        @wraps(view)
        @login_required
        def interna(request, *args, **kwargs):
            if not (e_admin(request.user) or request.user.papel in papeis):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return interna

    return decorador
