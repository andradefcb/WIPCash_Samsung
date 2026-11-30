"""Empréstimos entre linhas: pedido, aceite da credora, aprovação da chefia e transferência."""
import logging
from datetime import date
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from carteiras.models import Linha, TipoLancamento
from carteiras.services import CENTAVOS, competencia_atual, lancar, linhas_lideradas, saldo
from core.templatetags.dinheiro import usd
from notificacoes.services import enviar_email

from .models import Decisao, EtapaDecisao, PedidoEmprestimo, STATUS_PENDENTES, StatusPedido

logger = logging.getLogger(__name__)

COMENTARIO_VIRADA = "Cancelado na virada do mês"


class EmprestimoErro(Exception):
    """Regra de negócio violada; a mensagem (pt-br) é mostrada ao usuário."""


# ---------- e-mail ----------

def _corpo(pedido, introducao, comentario=""):
    sol, cred = pedido.solicitante, pedido.credora
    texto = (
        f"{introducao}\n\n"
        f"Linha solicitante: {sol.nome} ({sol.codigo_sap})\n"
        f"Linha credora: {cred.nome} ({cred.codigo_sap})\n"
        f"Valor: {usd(pedido.valor)}\n"
        f"Motivo: {pedido.motivo}\n"
    )
    if comentario:
        texto += f"Comentário: {comentario}\n"
    return texto + f"\nDetalhes: {settings.WIPCASH_BASE_URL}/emprestimos/{pedido.id}/\n"


def _agendar_email(pedido, assunto, usuarios, corpo, motivo):
    """Envia depois do commit; falha de e-mail nunca desfaz a operação."""
    destinatarios = sorted(u.email for u in usuarios if u is not None)
    assunto = f"[WIP Cash] {assunto}"

    def enviar():
        try:
            enviar_email(assunto, destinatarios, corpo, motivo=motivo)
        except Exception:
            logger.exception("Falha ao enviar e-mail (%s) do empréstimo %s", motivo, pedido.pk)

    transaction.on_commit(enviar)


def _solicitante_para_aviso(pedido):
    return pedido.solicitante.lider_atual or pedido.criado_por


# ---------- consultas ----------

def aprovadores_necessarios(pedido) -> set:
    sol, cred = pedido.solicitante, pedido.credora
    return {sol.supervisor, sol.coordenador, cred.supervisor, cred.coordenador}


def aprovadores_pendentes(pedido) -> set:
    ja_aprovaram = set(
        Decisao.objects.filter(
            pedido=pedido, etapa=EtapaDecisao.CHEFIA, aprovado=True
        ).values_list("usuario_id", flat=True)
    )
    return {u for u in aprovadores_necessarios(pedido) if u.pk not in ja_aprovaram}


def pedidos_para_acao(u):
    aguardando_credor = Q(
        status=StatusPedido.AGUARDANDO_CREDOR, credora__in=linhas_lideradas(u)
    )
    e_chefia = (
        Q(solicitante__supervisor=u) | Q(solicitante__coordenador=u)
        | Q(credora__supervisor=u) | Q(credora__coordenador=u)
    )
    ja_aprovou = Decisao.objects.filter(
        usuario=u, etapa=EtapaDecisao.CHEFIA, aprovado=True
    ).values("pedido_id")
    aguardando_chefia = (
        Q(status=StatusPedido.AGUARDANDO_APROVACAO) & e_chefia & ~Q(pk__in=ja_aprovou)
    )
    return (
        PedidoEmprestimo.objects.filter(aguardando_credor | aguardando_chefia)
        .select_related("solicitante", "credora")
        .order_by("criado_em", "id")
    )


# ---------- operações ----------

def _travar(pedido) -> PedidoEmprestimo:
    """Relê o pedido sob lock (chamar dentro de transaction.atomic)."""
    return PedidoEmprestimo.objects.select_for_update().get(pk=pedido.pk)


def _sincronizar(pedido, atual) -> PedidoEmprestimo:
    pedido.status = atual.status
    pedido.concluido_em = atual.concluido_em
    return pedido


def _exigir_competencia_atual(atual) -> None:
    """Pedido de mês já encerrado não anda mais: só o cancelamento da virada o encerra."""
    if atual.competencia != competencia_atual():
        raise EmprestimoErro("Pedido de competência anterior; aguarde o cancelamento automático.")


def _concluir(atual, status):
    atual.status = status
    atual.concluido_em = timezone.now()
    atual.save(update_fields=["status", "concluido_em"])


def pedir(solicitante: Linha, credora: Linha, valor: Decimal, motivo: str, por) -> PedidoEmprestimo:
    if solicitante.lider_atual != por:
        raise EmprestimoErro("Só o líder atual da linha solicitante pode pedir empréstimo.")
    if solicitante.pk == credora.pk:
        raise EmprestimoErro("A linha não pode pedir empréstimo a si mesma.")
    if not solicitante.ativa:
        raise EmprestimoErro("A linha solicitante está inativa.")
    if not credora.ativa:
        raise EmprestimoErro("A linha credora está inativa.")
    try:
        valor = Decimal(valor).quantize(CENTAVOS)
    except (InvalidOperation, TypeError, ValueError):
        raise EmprestimoErro("Valor inválido.")
    if not valor > 0:
        raise EmprestimoErro("O valor do empréstimo precisa ser maior que zero.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise EmprestimoErro("Informe o motivo do empréstimo.")
    lider_credora = credora.lider_atual
    if lider_credora is None:
        raise EmprestimoErro("A linha credora está sem líder no momento.")
    if saldo(credora) < valor:
        raise EmprestimoErro("A linha credora não tem saldo suficiente para este valor.")

    pedido = PedidoEmprestimo.objects.create(
        solicitante=solicitante, credora=credora, valor=valor, motivo=motivo,
        competencia=competencia_atual(), criado_por=por,
    )
    _agendar_email(
        pedido, f"Pedido de empréstimo — {solicitante.nome}", [lider_credora],
        _corpo(pedido, f"A linha {solicitante.nome} pediu um empréstimo à sua linha."),
        "emprestimo_pedido",
    )
    return pedido


def responder_credor(pedido, por, aceita: bool, comentario="") -> PedidoEmprestimo:
    with transaction.atomic():
        atual = _travar(pedido)
        if atual.status != StatusPedido.AGUARDANDO_CREDOR:
            raise EmprestimoErro("Este pedido não está aguardando a resposta da linha credora.")
        _exigir_competencia_atual(atual)
        if atual.credora.lider_atual != por:
            raise EmprestimoErro("Só o líder atual da linha credora pode responder a este pedido.")
        Decisao.objects.create(
            pedido=atual, usuario=por, etapa=EtapaDecisao.CREDOR, aprovado=aceita,
            comentario=comentario,
        )
        if aceita:
            atual.status = StatusPedido.AGUARDANDO_APROVACAO
            atual.save(update_fields=["status"])
            _agendar_email(
                atual, f"Empréstimo aguardando aprovação — {atual.solicitante.nome}",
                aprovadores_pendentes(atual),
                _corpo(atual, "A linha credora aceitou o empréstimo abaixo. "
                              "Ele aguarda a sua aprovação."),
                "emprestimo_aprovacao",
            )
        else:
            _concluir(atual, StatusPedido.RECUSADO)
            _agendar_email(
                atual, f"Empréstimo recusado — {atual.credora.nome}",
                [_solicitante_para_aviso(atual)],
                _corpo(atual, "A linha credora recusou o seu pedido de empréstimo.", comentario),
                "emprestimo_recusado",
            )
    return _sincronizar(pedido, atual)


def decidir_chefia(pedido, por, aprova: bool, comentario="") -> PedidoEmprestimo:
    with transaction.atomic():
        # Ordem fixa de locks: pedido, depois as linhas em ordem crescente de id.
        # Duas aprovações simultâneas se serializam aqui; a segunda relê o status.
        atual = _travar(pedido)
        for pk in sorted({atual.solicitante_id, atual.credora_id}):
            Linha.objects.select_for_update().get(pk=pk)
        if atual.status != StatusPedido.AGUARDANDO_APROVACAO:
            raise EmprestimoErro("Este pedido não está aguardando aprovação da chefia.")
        _exigir_competencia_atual(atual)
        pendentes = aprovadores_pendentes(atual)
        if por not in pendentes:
            if por in aprovadores_necessarios(atual):
                raise EmprestimoErro("Você já aprovou este pedido.")
            raise EmprestimoErro("Você não é aprovador deste pedido.")

        if not aprova:
            Decisao.objects.create(
                pedido=atual, usuario=por, etapa=EtapaDecisao.CHEFIA, aprovado=False,
                comentario=comentario,
            )
            _concluir(atual, StatusPedido.REJEITADO)
            _agendar_email(
                atual, f"Empréstimo rejeitado — {atual.solicitante.nome}",
                [_solicitante_para_aviso(atual)],
                _corpo(atual, "A chefia rejeitou o pedido de empréstimo.", comentario),
                "emprestimo_rejeitado",
            )
            return _sincronizar(pedido, atual)

        ultima = not (pendentes - {por})
        if ultima and saldo(atual.credora) < atual.valor:
            # Nada é gravado: a exceção desfaz o atomic e o pedido segue pendente.
            raise EmprestimoErro("Saldo da linha credora insuficiente no momento")
        Decisao.objects.create(
            pedido=atual, usuario=por, etapa=EtapaDecisao.CHEFIA, aprovado=True,
            comentario=comentario,
        )
        if ultima:
            sol, cred = atual.solicitante, atual.credora
            referencia = f"emprestimo:{atual.id}"
            lancar(
                cred, -atual.valor, TipoLancamento.EMPRESTIMO_CONCEDIDO,
                f"Empréstimo #{atual.id} para {sol.nome} ({sol.codigo_sap})",
                por=por, referencia=referencia,
            )
            lancar(
                sol, atual.valor, TipoLancamento.EMPRESTIMO_RECEBIDO,
                f"Empréstimo #{atual.id} de {cred.nome} ({cred.codigo_sap})",
                por=por, referencia=referencia,
            )
            _concluir(atual, StatusPedido.APROVADO)
            _agendar_email(
                atual, f"Empréstimo aprovado — {sol.nome}",
                [sol.lider_atual, cred.lider_atual],
                _corpo(atual, "O empréstimo foi aprovado e o valor já foi transferido."),
                "emprestimo_aprovado",
            )
    return _sincronizar(pedido, atual)


def cancelar(pedido, por) -> PedidoEmprestimo:
    """Cancelamento pelo líder da solicitante; grava Decisao de etapa CANCELAMENTO."""
    with transaction.atomic():
        atual = _travar(pedido)
        if atual.status not in STATUS_PENDENTES:
            raise EmprestimoErro("Só é possível cancelar pedidos pendentes.")
        if atual.solicitante.lider_atual != por:
            raise EmprestimoErro("Só o líder atual da linha solicitante pode cancelar o pedido.")
        Decisao.objects.create(
            pedido=atual, usuario=por, etapa=EtapaDecisao.CANCELAMENTO, aprovado=False,
            comentario="Cancelado pelo solicitante",
        )
        _concluir(atual, StatusPedido.CANCELADO)
    return _sincronizar(pedido, atual)


def cancelar_pendentes_antes_de(competencia: date) -> int:
    with transaction.atomic():
        pedidos = list(
            PedidoEmprestimo.objects.select_for_update()
            .filter(status__in=STATUS_PENDENTES, competencia__lt=competencia)
            .order_by("id")
        )
        Decisao.objects.bulk_create(
            Decisao(
                pedido=p, usuario=None, etapa=EtapaDecisao.CANCELAMENTO, aprovado=False,
                comentario=COMENTARIO_VIRADA,
            )
            for p in pedidos
        )
        PedidoEmprestimo.objects.filter(pk__in=[p.pk for p in pedidos]).update(
            status=StatusPedido.CANCELADO, concluido_em=timezone.now()
        )
    return len(pedidos)
