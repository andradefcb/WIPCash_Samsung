from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from carteiras.services import competencia_atual, linhas_lideradas, linhas_visiveis, saldo
from core.permissions import e_admin

from .forms import PedidoForm
from .models import PedidoEmprestimo, StatusPedido
from .services import (
    EmprestimoErro, aprovadores_necessarios, aprovadores_pendentes, cancelar, decidir_chefia,
    pedidos_para_acao, pedir, responder_credor,
)

ABAS = (("acao", "Precisam da minha ação"), ("enviados", "Enviados"), ("todos", "Todos"))


def _pedido_visivel(user, pk):
    pedido = get_object_or_404(
        PedidoEmprestimo.objects.select_related(
            "solicitante", "credora", "solicitante__supervisor", "solicitante__coordenador",
            "credora__supervisor", "credora__coordenador",
        ),
        pk=pk,
    )
    if not (
        e_admin(user)
        or pedido.solicitante.lider_atual == user
        or pedido.credora.lider_atual == user
        or user in aprovadores_necessarios(pedido)
    ):
        raise Http404
    return pedido


@login_required
def lista(request):
    aba = request.GET.get("aba")
    if aba not in dict(ABAS):
        aba = "acao"
    base = PedidoEmprestimo.objects.select_related("solicitante", "credora")
    if aba == "acao":
        pedidos = pedidos_para_acao(request.user)
    elif aba == "enviados":
        pedidos = base.filter(solicitante__in=linhas_lideradas(request.user))
    else:
        visiveis = linhas_visiveis(request.user)
        pedidos = base.filter(Q(solicitante__in=visiveis) | Q(credora__in=visiveis))
    return render(request, "emprestimos/lista.html", {
        "pedidos": pedidos, "aba": aba, "abas": ABAS,
    })


@login_required
def novo(request, linha_pk):
    linha = get_object_or_404(linhas_lideradas(request.user), pk=linha_pk)
    form = PedidoForm(request.POST or None, solicitante=linha)
    if request.method == "POST" and form.is_valid():
        try:
            pedido = pedir(
                linha, form.cleaned_data["credora"], form.cleaned_data["valor"],
                form.cleaned_data["motivo"], request.user,
            )
        except EmprestimoErro as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, "Pedido de empréstimo enviado à linha credora.")
            return redirect("emprestimos:detalhe", pk=pedido.pk)
    return render(request, "emprestimos/novo.html", {
        "form": form, "linha": linha, "saldo_linha": saldo(linha),
    })


@login_required
def detalhe(request, pk):
    pedido = _pedido_visivel(request.user, pk)
    u = request.user
    aguardando_credor = pedido.status == StatusPedido.AGUARDANDO_CREDOR
    aguardando_chefia = pedido.status == StatusPedido.AGUARDANDO_APROVACAO
    pendentes = aprovadores_pendentes(pedido) if aguardando_chefia else set()
    # Pedido de mês anterior só pode ser cancelado (o serviço recusa aceite/aprovação).
    do_mes_atual = pedido.competencia == competencia_atual()
    return render(request, "emprestimos/detalhe.html", {
        "pedido": pedido,
        "decisoes": pedido.decisoes.select_related("usuario").order_by("criado_em", "id"),
        "pendentes": sorted(pendentes, key=lambda x: x.get_full_name() or x.username),
        "pode_responder": do_mes_atual and aguardando_credor and pedido.credora.lider_atual == u,
        "pode_decidir": do_mes_atual and aguardando_chefia and u in pendentes,
        "pode_cancelar": (aguardando_credor or aguardando_chefia)
        and pedido.solicitante.lider_atual == u,
    })


@require_POST
@login_required
def acao(request, pk, acao):
    if acao not in ("aceitar", "recusar", "aprovar", "rejeitar", "cancelar"):
        raise Http404
    pedido = _pedido_visivel(request.user, pk)
    comentario = request.POST.get("comentario", "").strip()
    try:
        if acao in ("aceitar", "recusar"):
            responder_credor(pedido, request.user, acao == "aceitar", comentario)
        elif acao in ("aprovar", "rejeitar"):
            decidir_chefia(pedido, request.user, acao == "aprovar", comentario)
        else:
            cancelar(pedido, request.user)
    except EmprestimoErro as e:
        messages.error(request, str(e))
    else:
        messages.success(request, {
            "aceitar": "Pedido aceito; aguarda a aprovação da chefia.",
            "recusar": "Pedido recusado.",
            "aprovar": "Sua aprovação foi registrada.",
            "rejeitar": "Pedido rejeitado.",
            "cancelar": "Pedido cancelado.",
        }[acao])
    return redirect("emprestimos:detalhe", pk=pk)
