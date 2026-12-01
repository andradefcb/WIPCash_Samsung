"""Alerta de estouro: e-mail quando o saldo de uma linha cruza de >= 0 para < 0."""
import contextvars
import logging
from contextlib import contextmanager

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from core.templatetags.dinheiro import usd
from notificacoes.services import enviar_email

# None fora de um lote; dentro, {(linha_id, competencia): {"linha", "antes", "lancamentos"}}.
logger = logging.getLogger(__name__)

_lote = contextvars.ContextVar("estouro_lote", default=None)


def registrar_mudanca(linha, saldo_antes, saldo_depois, lancamento) -> None:
    """Gancho chamado por `lancar` após criar o lançamento."""
    estado = _lote.get()
    if estado is None:
        if saldo_antes >= 0 and saldo_depois < 0:
            _agendar_envio(linha, lancamento.competencia, saldo_depois, [lancamento])
        return
    item = estado.setdefault(
        (linha.pk, lancamento.competencia),
        {"linha": linha, "antes": saldo_antes, "lancamentos": []},
    )
    item["lancamentos"].append(lancamento)


@contextmanager
def lote():
    """Agrupa lançamentos: avalia uma vez por linha ao sair sem exceção.

    Compara o primeiro saldo_antes da linha no lote com o saldo recalculado na
    saída. Lotes aninhados se juntam ao de fora; com exceção, o estado é descartado.
    """
    if _lote.get() is not None:
        yield
        return
    estado = {}
    token = _lote.set(estado)
    try:
        yield
    finally:
        _lote.reset(token)
    # Só chega aqui sem exceção (o finally re-propaga a exceção antes).
    # Import local: services importa este módulo (import circular). O saldo final
    # é recalculado sem lock; aceitável (informativo, só decide o e-mail).
    from .services import saldo

    for (_, competencia), item in estado.items():
        final = saldo(item["linha"], competencia)
        if item["antes"] >= 0 and final < 0:
            _agendar_envio(item["linha"], competencia, final, item["lancamentos"])


def _agendar_envio(linha, competencia, saldo_atual, lancamentos) -> None:
    from .models import OrcamentoMensal  # local: evita import circular

    orc = OrcamentoMensal.objects.filter(linha=linha, competencia=competencia).first()
    orcamento = orc.valor if orc else 0
    linhas_lanc = "\n".join(
        f"- {timezone.localtime(l.criado_em):%d/%m/%Y %H:%M} | {l.get_tipo_display()} | {l.descricao} | {usd(l.valor)}"
        for l in lancamentos
    )
    lider = linha.lider_atual
    nome_lider = (
        f"{lider.get_full_name() or lider.username} ({lider.email})" if lider else "sem líder"
    )
    corpo = (
        f"A linha {linha.nome} ({linha.codigo_sap}) estourou o saldo.\n\n"
        f"Líder: {nome_lider}\n"
        f"Saldo atual: {usd(saldo_atual)}\n"
        f"Orçamento da competência {competencia:%m/%Y}: {usd(orcamento)}\n\n"
        f"Lançamentos que causaram o estouro:\n{linhas_lanc}\n\n"
        f"Detalhes: {settings.WIPCASH_BASE_URL}/linhas/{linha.pk}/\n"
    )
    assunto = f"[WIP Cash] Saldo estourado — {linha.nome}"
    destinatarios = [linha.supervisor.email, linha.coordenador.email]
    cc = [lider.email] if lider else []

    def enviar():
        # Falha de e-mail não pode quebrar a operação já confirmada (evita cobrança em dobro).
        try:
            enviar_email(assunto, destinatarios, corpo, motivo="estouro", cc=cc)
        except Exception:
            logger.exception("Falha ao enviar e-mail de estouro da linha %s", linha.pk)

    transaction.on_commit(enviar)
