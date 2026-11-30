from django.conf import settings
from django.db import models
from django.utils import timezone

from carteiras.models import Linha


class StatusPedido(models.TextChoices):
    AGUARDANDO_CREDOR = "AGUARDANDO_CREDOR", "Aguardando a linha credora"
    AGUARDANDO_APROVACAO = "AGUARDANDO_APROVACAO", "Aguardando aprovação da chefia"
    APROVADO = "APROVADO", "Aprovado"
    RECUSADO = "RECUSADO", "Recusado pela linha credora"
    REJEITADO = "REJEITADO", "Rejeitado pela chefia"
    CANCELADO = "CANCELADO", "Cancelado"


STATUS_PENDENTES = (StatusPedido.AGUARDANDO_CREDOR, StatusPedido.AGUARDANDO_APROVACAO)


class EtapaDecisao(models.TextChoices):
    CREDOR = "CREDOR", "Linha credora"
    CHEFIA = "CHEFIA", "Chefia"
    CANCELAMENTO = "CANCELAMENTO", "Cancelamento"


class PedidoEmprestimo(models.Model):
    solicitante = models.ForeignKey(
        Linha, on_delete=models.PROTECT, related_name="emprestimos_pedidos",
        verbose_name="linha solicitante",
    )
    credora = models.ForeignKey(
        Linha, on_delete=models.PROTECT, related_name="emprestimos_solicitados_a",
        verbose_name="linha credora",
    )
    valor = models.DecimalField("valor (US$)", max_digits=14, decimal_places=2)
    motivo = models.TextField("motivo")
    status = models.CharField(
        "status", max_length=30, choices=StatusPedido.choices,
        default=StatusPedido.AGUARDANDO_CREDOR, db_index=True,
    )
    competencia = models.DateField("competência", db_index=True)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+",
        verbose_name="criado por",
    )
    criado_em = models.DateTimeField("criado em", default=timezone.now)
    concluido_em = models.DateTimeField("concluído em", null=True, blank=True)

    class Meta:
        verbose_name = "pedido de empréstimo"
        verbose_name_plural = "pedidos de empréstimo"
        ordering = ["-criado_em", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(valor__gt=0), name="emprestimo_valor_positivo"
            ),
            models.CheckConstraint(
                condition=~models.Q(solicitante=models.F("credora")),
                name="emprestimo_linhas_distintas",
            ),
        ]

    def __str__(self):
        return f"Empréstimo #{self.pk}: {self.credora} → {self.solicitante}"


class Decisao(models.Model):
    pedido = models.ForeignKey(
        PedidoEmprestimo, on_delete=models.PROTECT, related_name="decisoes"
    )
    # Nulo só no cancelamento automático da virada do mês.
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="+", verbose_name="usuário",
    )
    etapa = models.CharField("etapa", max_length=20, choices=EtapaDecisao.choices)
    aprovado = models.BooleanField("aprovado")
    comentario = models.TextField("comentário", blank=True)
    criado_em = models.DateTimeField("criado em", default=timezone.now)

    class Meta:
        verbose_name = "decisão"
        verbose_name_plural = "decisões"
        ordering = ["criado_em", "id"]

    def __str__(self):
        return f"{self.get_etapa_display()} — {self.usuario or 'sistema'} — pedido #{self.pedido_id}"
