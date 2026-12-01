from decimal import Decimal

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.models import Papel
from core.permissions import papel_requerido

from .forms import ImportarArquivoForm, MapeamentoForm, ScrapManualForm
from .models import ConfiguracaoImportacao, Importacao, OrigemScrap, StatusImportacao
from .planilha import CAMPOS_OBRIGATORIOS, ler_cabecalho, ler_planilha
from .services import StatusEntrada, registrar_scraps, validar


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


def _norm(s):
    return s.strip().casefold()


def _mapeamento_efetivo(cabecalho):
    """Mapeamento salvo, só com as colunas que existem no cabeçalho do arquivo."""
    presentes = {_norm(c) for c in cabecalho}
    salvo = ConfiguracaoImportacao.obter().mapeamento or {}
    return {
        campo: coluna for campo, coluna in salvo.items()
        if coluna and _norm(coluna) in presentes
    }


def _cobre(cabecalho):
    efetivo = _mapeamento_efetivo(cabecalho)
    return all(campo in efetivo for campo in CAMPOS_OBRIGATORIOS)


def _ler(imp):
    """Relê o arquivo da importação. Levanta ValueError (formato, corrupção, colunas)."""
    with imp.arquivo.open("rb") as f:
        cabecalho = ler_cabecalho(f, imp.nome_original)
        return ler_planilha(f, imp.nome_original, _mapeamento_efetivo(cabecalho))


@papel_requerido(Papel.ADMIN)
def importar(request):
    erro = ""
    if request.method == "POST":
        form = ImportarArquivoForm(request.POST, request.FILES)
        if form.is_valid():
            arquivo = form.cleaned_data["arquivo"]
            try:
                cabecalho = ler_cabecalho(arquivo, arquivo.name)
            except ValueError as e:
                erro = str(e)
            else:
                arquivo.seek(0)
                imp = Importacao.objects.create(
                    arquivo=arquivo, nome_original=arquivo.name, enviado_por=request.user
                )
                destino = "scrap:previa" if _cobre(cabecalho) else "scrap:mapeamento"
                return redirect(destino, pk=imp.pk)
    else:
        form = ImportarArquivoForm()
    return render(request, "scrap/importar.html", {"form": form, "erro": erro})


@papel_requerido(Papel.ADMIN)
def mapeamento(request, pk):
    imp = get_object_or_404(Importacao, pk=pk)
    try:
        with imp.arquivo.open("rb") as f:
            cabecalho = ler_cabecalho(f, imp.nome_original)
    except ValueError as e:
        messages.error(request, str(e))
        return redirect("scrap:importar")
    config = ConfiguracaoImportacao.obter()
    if request.method == "POST":
        form = MapeamentoForm(request.POST, cabecalho=cabecalho, salvo=config.mapeamento or {})
        if form.is_valid():
            config.mapeamento = {k: v for k, v in form.cleaned_data.items() if v}
            config.save()
            return redirect("scrap:previa", pk=imp.pk)
    else:
        form = MapeamentoForm(cabecalho=cabecalho, salvo=config.mapeamento or {})
    return render(request, "scrap/mapeamento.html", {"form": form, "importacao": imp})


@papel_requerido(Papel.ADMIN)
def previa(request, pk):
    imp = get_object_or_404(Importacao, pk=pk)
    try:
        entradas, erros_leitura = _ler(imp)
    except ValueError as e:
        messages.error(request, str(e))
        return redirect("scrap:importar")
    resultados = validar(entradas)
    validas = [r for r in resultados if r.status == StatusEntrada.VALIDA]
    duplicadas = [r for r in resultados if r.status == StatusEntrada.DUPLICADA]
    erros = [(e.numero_linha, e.motivo) for e in erros_leitura] + [
        (r.entrada.numero_linha, r.motivo) for r in resultados if r.status == StatusEntrada.ERRO
    ]
    erros.sort(key=lambda x: (x[0] is None, x[0] or 0))
    totais = {}
    for r in validas:
        t = totais.setdefault(
            r.linha.pk, {"linha": r.linha, "debito": Decimal("0"), "credito": Decimal("0")}
        )
        t["credito" if r.estorno else "debito"] += r.valor
    return render(request, "scrap/previa.html", {
        "importacao": imp,
        "n_validas": len(validas),
        "n_duplicadas": len(duplicadas),
        "n_erros": len(erros),
        "totais": sorted(totais.values(), key=lambda t: t["linha"].nome),
        "erros": [{"numero_linha": n, "motivo": m} for n, m in erros],
        "duplicadas": duplicadas,
        "pode_confirmar": bool(validas) and imp.status == StatusImportacao.PREVIA,
    })


@papel_requerido(Papel.ADMIN)
@require_POST
def confirmar(request, pk):
    with transaction.atomic():
        imp = get_object_or_404(Importacao.objects.select_for_update(), pk=pk)
        if imp.status == StatusImportacao.CONFIRMADA:
            messages.info(request, "Importação já confirmada: nada foi lançado de novo.")
            return redirect("scrap:previa", pk=imp.pk)
        try:
            entradas, erros_leitura = _ler(imp)
        except ValueError as e:
            messages.error(request, str(e))
            return redirect("scrap:importar")
        resumo = registrar_scraps(entradas, OrigemScrap.PLANILHA, request.user, importacao=imp)
        erros = [{"numero_linha": e.numero_linha, "motivo": e.motivo} for e in erros_leitura] + [
            {"numero_linha": r.entrada.numero_linha, "motivo": r.motivo} for r in resumo.erros
        ]
        imp.resumo = {"importadas": resumo.importadas, "duplicadas": resumo.duplicadas, "erros": erros}
        imp.status = StatusImportacao.CONFIRMADA
        imp.save(update_fields=["resumo", "status"])
    messages.success(
        request,
        f"Importação confirmada: {resumo.importadas} lançada(s), "
        f"{resumo.duplicadas} duplicada(s), {len(erros)} com erro.",
    )
    return redirect("scrap:historico")


@papel_requerido(Papel.ADMIN)
def historico(request):
    return render(
        request, "scrap/historico.html",
        {"importacoes": Importacao.objects.select_related("enviado_por")},
    )
