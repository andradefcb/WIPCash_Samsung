"""Ciclo mensal: abertura da competência e crédito do orçamento de cada linha."""
import logging
from dataclasses import dataclass, field
from datetime import date

from django.db import transaction
from django.db.models import Q

from core.models import Papel, Usuario
from notificacoes.models import EmailEnviado
from notificacoes.services import enviar_email

from .models import Lancamento, Linha, OrcamentoMensal, TipoLancamento
from .services import competencia_atual, competencia_de, lancar, referencia_orcamento

logger = logging.getLogger(__name__)


@dataclass
class ResultadoAbertura:
    creditadas: list = field(default_factory=list)
    sem_orcamento: list = field(default_factory=list)
    emprestimos_cancelados: int = 0
    aviso_enviado: bool = True


def _emails_admin():
    admins = Usuario.objects.filter(is_active=True).filter(
        Q(papel=Papel.ADMIN) | Q(is_superuser=True)
    )
    return [u.email for u in admins]


def abrir_mes(competencia: date | None = None) -> ResultadoAbertura:
    competencia = competencia_de(competencia) if competencia else competencia_atual()
    resultado = ResultadoAbertura()

    # Import local: carteiras não depende de emprestimos ao carregar (emprestimos depende de carteiras).
    from emprestimos.services import cancelar_pendentes_antes_de

    # Abrir um mês futuro (ex.: --competencia do mês seguinte) não pode cancelar os
    # pedidos do mês corrente: só caem os de competências já encerradas.
    resultado.emprestimos_cancelados = cancelar_pendentes_antes_de(
        min(competencia, competencia_atual())
    )

    referencia = referencia_orcamento(competencia)
    for linha in Linha.objects.filter(ativa=True).order_by("id"):
        # A checagem de idempotência fica sob o lock da linha: duas execuções
        # concorrentes não podem passar pelo exists() e creditar em dobro.
        with transaction.atomic():
            Linha.objects.select_for_update().get(pk=linha.pk)
            if Lancamento.objects.filter(
                linha=linha, competencia=competencia, referencia=referencia
            ).exists():
                continue
            orcamento = OrcamentoMensal.objects.filter(
                linha=linha, competencia=competencia
            ).first()
            if orcamento is None:
                resultado.sem_orcamento.append(linha)
                continue
            if orcamento.valor == 0:
                continue
            lancar(
                linha, orcamento.valor, TipoLancamento.ORCAMENTO,
                f"Orçamento {competencia:%m/%Y}", referencia=referencia,
                competencia=competencia,
            )
            resultado.creditadas.append(linha)

    # O comando roda todo dia: o aviso sai no máximo uma vez por competência.
    assunto = f"[WIP Cash] Linhas sem orçamento — {competencia:%Y-%m}"
    ja_avisado = EmailEnviado.objects.filter(
        motivo="sem_orcamento", assunto__contains=f"{competencia:%Y-%m}"
    ).exists()
    if resultado.sem_orcamento and not ja_avisado:
        nomes = chr(10).join(f"- {l.nome} ({l.codigo_sap})" for l in resultado.sem_orcamento)
        # Falha de e-mail não pode quebrar a abertura já confirmada.
        try:
            enviar_email(
                assunto,
                _emails_admin(),
                f"As linhas abaixo não têm orçamento cadastrado para {competencia:%m/%Y} "
                f"e não foram creditadas:{chr(10)}{chr(10)}{nomes}{chr(10)}",
                motivo="sem_orcamento",
            )
        except Exception:
            logger.exception("Falha ao enviar aviso de linhas sem orçamento")
            resultado.aviso_enviado = False
    return resultado
