from datetime import date

from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import Papel


class _CompetenciaNormalizada(models.Model):
    """Garante que `competencia` seja sempre o dia 1 do mês (no clean e no save)."""

    class Meta:
        abstract = True

    def _normalizar_competencia(self):
        valor = self._meta.get_field("competencia").to_python(self.competencia)
        if valor is not None:
            self.competencia = date(valor.year, valor.month, 1)

    def clean(self):
        super().clean()
        self._normalizar_competencia()

    def save(self, *args, **kwargs):
        self._normalizar_competencia()
        super().save(*args, **kwargs)


class Linha(models.Model):
    nome = models.CharField("nome", max_length=120)
    codigo_sap = models.CharField("código SAP", max_length=40, unique=True)
    supervisor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="linhas_supervisionadas", verbose_name="supervisor",
        limit_choices_to={"papel": Papel.SUPERVISOR},
    )
    coordenador = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="linhas_coordenadas", verbose_name="coordenador",
        limit_choices_to={"papel": Papel.COORDENADOR},
    )
    ativa = models.BooleanField("ativa", default=True)

    class Meta:
        ordering = ["codigo_sap"]

    def __str__(self):
        return f"{self.codigo_sap} - {self.nome}"

    @property
    def lider_atual(self):
        resp = (
            self.responsaveis.filter(fim__isnull=True)
            .select_related("lider")
            .order_by("-inicio", "-id")
            .first()
        )
        return resp.lider if resp else None


class ResponsavelLinha(models.Model):
    linha = models.ForeignKey(Linha, on_delete=models.CASCADE, related_name="responsaveis")
    lider = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="responsabilidades"
    )
    inicio = models.DateTimeField("início", default=timezone.now)
    fim = models.DateTimeField("fim", null=True, blank=True)
    associado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-inicio", "-id"]

    def __str__(self):
        return f"{self.lider} em {self.linha}"


class OrcamentoMensal(_CompetenciaNormalizada):
    linha = models.ForeignKey(Linha, on_delete=models.CASCADE, related_name="orcamentos")
    competencia = models.DateField("competência")
    valor = models.DecimalField("valor (US$)", max_digits=14, decimal_places=2)

    class Meta:
        unique_together = [("linha", "competencia")]
        ordering = ["-competencia"]

    def __str__(self):
        return f"{self.linha} {self.competencia:%m/%Y}"


class TipoLancamento(models.TextChoices):
    ORCAMENTO = "orcamento", "Orçamento"
    SCRAP = "scrap", "Scrap"
    ESTORNO_SCRAP = "estorno_scrap", "Estorno de scrap"
    EMPRESTIMO_RECEBIDO = "emprestimo_recebido", "Empréstimo recebido"
    EMPRESTIMO_CONCEDIDO = "emprestimo_concedido", "Empréstimo concedido"
    AJUSTE = "ajuste", "Ajuste"


class Lancamento(_CompetenciaNormalizada):
    linha = models.ForeignKey(Linha, on_delete=models.PROTECT, related_name="lancamentos")
    competencia = models.DateField("competência", db_index=True)
    valor = models.DecimalField("valor (US$)", max_digits=14, decimal_places=2)
    tipo = models.CharField("tipo", max_length=30, choices=TipoLancamento.choices)
    descricao = models.CharField("descrição", max_length=255)
    referencia = models.CharField("referência", max_length=60, blank=True)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name="+",
    )
    criado_em = models.DateTimeField("criado em", default=timezone.now)

    class Meta:
        ordering = ["-criado_em", "-id"]

    def __str__(self):
        return f"{self.linha} {self.tipo} {self.valor}"
