from datetime import date

from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render

from core.models import Papel
from core.permissions import papel_requerido

from .models import Lancamento, OrcamentoMensal
from .services import (
    competencia_atual, consumido, linhas_lideradas, linhas_visiveis, saldo,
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
    })


@papel_requerido(Papel.SUPERVISOR, Papel.COORDENADOR)
def painel(request):
    competencia = competencia_atual()
    cartoes = [_resumo(l, competencia) for l in linhas_visiveis(request.user)]
    return render(request, "carteiras/painel.html", {
        "cartoes": cartoes, "competencia": competencia,
    })
