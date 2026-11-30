from datetime import date
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from core.models import Papel
from core.permissions import e_admin

from . import estouro
from .models import Lancamento, Linha, ResponsavelLinha, TipoLancamento

CENTAVOS = Decimal("0.01")


def competencia_de(d: date) -> date:
    return date(d.year, d.month, 1)


def competencia_atual() -> date:
    return competencia_de(timezone.localdate())


def saldo(linha: Linha, competencia: date | None = None) -> Decimal:
    competencia = competencia or competencia_atual()
    total = Lancamento.objects.filter(linha=linha, competencia=competencia).aggregate(
        t=Sum("valor")
    )["t"]
    return (total or Decimal("0")).quantize(CENTAVOS)


def consumido(linha: Linha, competencia: date | None = None) -> Decimal:
    """Custo líquido de scrap (scrap menos estornos) da competência, como número positivo."""
    competencia = competencia or competencia_atual()
    total = Lancamento.objects.filter(
        linha=linha, competencia=competencia,
        tipo__in=[TipoLancamento.SCRAP, TipoLancamento.ESTORNO_SCRAP],
    ).aggregate(t=Sum("valor"))["t"]
    return (-(total or Decimal("0"))).quantize(CENTAVOS)


def lancar(linha, valor, tipo, descricao, por=None, referencia="", competencia=None) -> Lancamento:
    valor = Decimal(valor).quantize(CENTAVOS)
    if valor == 0:
        raise ValueError("O valor do lançamento não pode ser zero.")
    competencia = competencia_de(competencia) if competencia else competencia_atual()
    with transaction.atomic():
        Linha.objects.select_for_update().get(pk=linha.pk)
        antes = saldo(linha, competencia)
        lanc = Lancamento.objects.create(
            linha=linha, competencia=competencia, valor=valor, tipo=tipo,
            descricao=descricao, referencia=referencia, criado_por=por,
        )
        estouro.registrar_mudanca(linha, antes, antes + valor, lanc)
    return lanc


def _pode_gerir(linha, por) -> bool:
    return e_admin(por) or por.pk in (linha.supervisor_id, linha.coordenador_id)


def associar_lider(linha, lider, por) -> ResponsavelLinha:
    if lider.papel != Papel.LIDER:
        raise ValidationError("Só é possível associar usuários com papel de líder.")
    if not _pode_gerir(linha, por):
        raise PermissionDenied("Sem permissão para alterar o responsável desta linha.")
    with transaction.atomic():
        Linha.objects.select_for_update().get(pk=linha.pk)
        atual = linha.responsaveis.filter(fim__isnull=True).first()
        if atual and atual.lider_id == lider.pk:
            return atual
        agora = timezone.now()
        linha.responsaveis.filter(fim__isnull=True).update(fim=agora)
        return ResponsavelLinha.objects.create(
            linha=linha, lider=lider, inicio=agora, associado_por=por
        )


def remover_lider(linha, por) -> None:
    if not _pode_gerir(linha, por):
        raise PermissionDenied("Sem permissão para alterar o responsável desta linha.")
    with transaction.atomic():
        Linha.objects.select_for_update().get(pk=linha.pk)
        linha.responsaveis.filter(fim__isnull=True).update(fim=timezone.now())


def linhas_lideradas(u):
    return Linha.objects.filter(responsaveis__lider=u, responsaveis__fim__isnull=True).distinct()


def linhas_visiveis(u):
    if e_admin(u):
        return Linha.objects.all()
    return Linha.objects.filter(
        Q(supervisor=u)
        | Q(coordenador=u)
        | Q(responsaveis__lider=u, responsaveis__fim__isnull=True)
    ).distinct()
