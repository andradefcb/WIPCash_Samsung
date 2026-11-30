from datetime import date

from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.models import Papel
from core.permissions import papel_requerido

from emprestimos.services import pedidos_para_acao

from .forms import AjusteForm, AssociarLiderForm
from .models import Lancamento, OrcamentoMensal, TipoLancamento
from .services import (
    associar_lider, competencia_atual, consumido, lancar, linhas_lideradas, linhas_visiveis,
    remover_lider, saldo,
)


def _resumo(linha, competencia):
    orc = OrcamentoMensal.objects.filter(linha=linha, competencia=competencia).first()
    return {
        "linha": linha,
        "saldo": saldo(linha, competencia),
        "orcamento": orc.valor if orc else None,
        "consumido": consumido(linha, competencia),
    }


def _parse_competencia(texto):
    try:
        ano, mes = texto.split("-")
        if len(ano) != 4 or len(mes) != 2:
            raise ValueError
        return date(int(ano), int(mes), 1)
    except (ValueError, AttributeError):
        return None


@login_required
def minhas_linhas(request):
    competencia = competencia_atual()
    cartoes = [_resumo(l, competencia) for l in linhas_lideradas(request.user)]
    return render(request, "carteiras/minhas_linhas.html", {
        "cartoes": cartoes, "competencia": competencia,
    })


@login_required
def extrato(request, pk):
    linha = get_object_or_404(linhas_visiveis(request.user), pk=pk)
    atual = competencia_atual()
    competencia = _parse_competencia(request.GET.get("competencia", "")) or atual
    existentes = set(
        Lancamento.objects.filter(linha=linha).values_list("competencia", flat=True).distinct()
    )
    competencias = sorted(existentes | {atual, competencia}, reverse=True)
    lancamentos = Lancamento.objects.filter(linha=linha, competencia=competencia).order_by(
        "-criado_em", "-id"
    )
    return render(request, "carteiras/extrato.html", {
        "linha": linha,
        "resumo": _resumo(linha, competencia),
        "competencia": competencia,
        "competencias": competencias,
        "lancamentos": lancamentos,
        "lider_atual": linha.lider_atual,
        "pode_pedir": linha.ativa and linha.lider_atual == request.user,
    })


@papel_requerido(Papel.SUPERVISOR, Papel.COORDENADOR)
def painel(request):
    competencia = competencia_atual()
    resumos = [_resumo(l, competencia) for l in linhas_visiveis(request.user)]
    for r in resumos:
        r["lider"] = r["linha"].lider_atual
    resumos.sort(key=lambda r: (r["saldo"] >= 0, r["linha"].nome))
    pedidos = pedidos_para_acao(request.user).select_related("solicitante", "credora")
    return render(request, "carteiras/painel.html", {
        "cartoes": resumos, "competencia": competencia, "pedidos": pedidos,
    })


@papel_requerido(Papel.SUPERVISOR, Papel.COORDENADOR)
def associacao(request):
    itens = [
        {
            "linha": l,
            "lider": l.lider_atual,
            "historico": l.responsaveis.select_related("lider").order_by("-inicio", "-id"),
            "form": AssociarLiderForm(),
        }
        for l in linhas_visiveis(request.user)
    ]
    return render(request, "carteiras/associacao.html", {"itens": itens})


@require_POST
@papel_requerido(Papel.SUPERVISOR, Papel.COORDENADOR)
def associar(request, pk):
    linha = get_object_or_404(linhas_visiveis(request.user), pk=pk)
    acao = request.POST.get("acao")
    try:
        if acao == "remover":
            remover_lider(linha, request.user)
            messages.success(request, f"Líder removido de {linha.nome}.")
        elif acao == "associar":
            form = AssociarLiderForm(request.POST)
            if form.is_valid():
                associar_lider(linha, form.cleaned_data["lider"], request.user)
                messages.success(request, f"Líder associado a {linha.nome}.")
            else:
                messages.error(request, "Selecione um líder válido.")
        else:
            messages.error(request, "Ação inválida.")
    except ValidationError as e:
        messages.error(request, "; ".join(e.messages))
    return redirect("carteiras:associacao")


@papel_requerido(Papel.ADMIN)
def ajuste(request):
    if request.method == "POST":
        form = AjusteForm(request.POST)
        if form.is_valid():
            d = form.cleaned_data
            lancar(
                d["linha"], d["valor"], TipoLancamento.AJUSTE,
                f"Ajuste: {d['justificativa']}", por=request.user,
            )
            messages.success(request, f"Ajuste lançado em {d['linha'].nome}.")
            return redirect("carteiras:ajuste")
    else:
        form = AjusteForm()
    return render(request, "carteiras/ajuste.html", {"form": form})
