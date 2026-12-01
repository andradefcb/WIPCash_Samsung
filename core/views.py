from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect

from core.models import Papel
from core.permissions import e_admin


@login_required
def home(request):
    if not e_admin(request.user) and request.user.papel == Papel.LIDER:
        return redirect("carteiras:minhas_linhas")
    return redirect("carteiras:painel")
