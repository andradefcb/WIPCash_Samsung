from datetime import date

from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.models import Papel
from core.permissions import papel_requerido
from core.templatetags.dinheiro import usd

from .forms import AjusteForm, AssociarLiderForm
from .models import Lancamento, TipoLancamento
from .painel import linha_painel, resumo_painel
from .services import (
    associar_lider, competencia_atual, lancar, linhas_lideradas, linhas_visiveis, remover_lider,
)


def _anotar_data(lancamentos):
    """Data a exibir no extrato: a data do scrap (referência "scrap:<id>") ou a do lançamento."""
    from scrap.models import RegistroScrap  # local: scrap depende de carteiras

    ids = {
        int(l.referencia.split(":", 1)[1])
        for l in lancamentos
        if l.tipo in (TipoLancamento.SCRAP, TipoLancamento.ESTORNO_SCRAP)
        and l.referencia.startswith("scrap:") and l.referencia[6:].isdigit()
    }
    datas = dict(RegistroScrap.objects.filter(pk__in=ids).values_list("pk", "data")) if ids else {}
    for l in lancamentos:
        ref = l.referencia[6:] if l.referencia.startswith("scrap:") else ""
        l.data_scrap = datas.get(int(ref)) if ref.isdigit() else None
        l.data_exibida = l.data_scrap or timezone.localtime(l.criado_em).date()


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
    carteiras = []
    for linha in linhas_lideradas(request.user):
        ultimas = list(
            Lancamento.objects.filter(linha=linha, competencia=competencia).order_by("-criado_em", "-id")[:5]
        )
        _anotar_data(ultimas)
        carteiras.append({
            "item": linha_painel(linha, competencia),
            "pode_pedir": linha.ativa,  # linhas_lideradas já garante que é o líder atual
            "ultimas": ultimas,
        })
    return render(request, "carteiras/minhas_linhas.html", {
        "carteiras": carteiras, "competencia": competencia,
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
    lancamentos = list(
        Lancamento.objects.filter(linha=linha, competencia=competencia).order_by(
            "-criado_em", "-id"
        )
    )
    _anotar_data(lancamentos)
    return render(request, "carteiras/extrato.html", {
        "linha": linha,
        "resumo": linha_painel(linha, competencia),
        "competencia": competencia,
        "competencias": competencias,
        "lancamentos": lancamentos,
        "lider_atual": linha.lider_atual,
        "pode_pedir": linha.ativa and linha.lider_atual == request.user,
    })


@papel_requerido(Papel.SUPERVISOR, Papel.COORDENADOR)
def painel(request):
    atual = competencia_atual()
    competencia = _parse_competencia(request.GET.get("competencia", "")) or atual
    r = resumo_painel(request.user, competencia)
    existentes = set(
        Lancamento.objects.filter(linha__in=linhas_visiveis(request.user))
        .values_list("competencia", flat=True).distinct()
    )
    competencias = sorted(existentes | {atual, competencia}, reverse=True)
    nomes = [f"{i.linha.codigo_sap} — {i.linha.nome}" for i in r.estouradas]
    apoio_estouradas = ", ".join(nomes[:3]) + (f" +{len(nomes) - 3}" if len(nomes) > 3 else "")
    return render(request, "carteiras/painel.html", {
        "r": r,
        "competencias": competencias,
        "e_mes_atual": competencia == atual,
        "e_mes_anterior": competencia < atual,
        "apoio_saldo": f"de {usd(r.orcamento_total)} orçados",
        "valor_estouradas": f"{len(r.estouradas)} de {len(r.linhas)}",
        "apoio_estouradas": apoio_estouradas or "nenhuma",
        "variante_estouradas": "perigo" if r.estouradas else "",
        "apoio_pendentes": f"{usd(r.valor_pendente)} em análise" if r.pendentes else "nada aguardando você",
        "variante_pendentes": "alerta" if r.pendentes else "",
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
