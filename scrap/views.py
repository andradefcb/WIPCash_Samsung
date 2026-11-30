from django.contrib import messages
from django.shortcuts import redirect, render

from core.models import Papel
from core.permissions import papel_requerido

from .forms import ScrapManualForm
from .models import OrigemScrap
from .services import registrar_scraps


@papel_requerido(Papel.SUPERVISOR, Papel.COORDENADOR)
def lancar(request):
    erro = ""
    if request.method == "POST":
        form = ScrapManualForm(request.POST, usuario=request.user)
        if form.is_valid():
            resumo = registrar_scraps(
                [form.para_entrada()], OrigemScrap.MANUAL, request.user
            )
            if resumo.erros:
                erro = resumo.erros[0].motivo
            else:
                if resumo.importadas:
                    messages.success(request, "Scrap lançado.")
                else:
                    messages.warning(request, "Scrap já lançado (duplicado): nada foi cobrado de novo.")
                return redirect("scrap:lancar")
    else:
        form = ScrapManualForm(usuario=request.user)
    return render(request, "scrap/lancar.html", {"form": form, "erro": erro})
