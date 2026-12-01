from django.conf import settings
from django.db import models
from django.utils import timezone

from carteiras.models import Linha


class PrecoMaterial(models.Model):
    material = models.CharField("material", max_length=60)
    preco_unitario = models.DecimalField("preço unitário (US$)", max_digits=14, decimal_places=4)
    valido_desde = models.DateField("válido desde")

    class Meta:
        verbose_name = "preço de material"
        verbose_name_plural = "preços de material"
        ordering = ["material", "-valido_desde"]
        constraints = [
            models.UniqueConstraint(
                fields=["material", "valido_desde"], name="preco_material_unico_por_data"
            ),
        ]

    def __str__(self):
        return f"{self.material} desde {self.valido_desde:%d/%m/%Y}"


class ConfiguracaoImportacao(models.Model):
    """Singleton (pk=1): mapeamento de colunas da planilha e tipos de movimento de estorno."""

    mapeamento = models.JSONField("mapeamento (campo → coluna)", default=dict, blank=True)
    tipos_movimento_estorno = models.CharField(
        "tipos de movimento de estorno", max_length=200, default="552", blank=True,
        help_text="Lista separada por vírgula, por exemplo: 552, 562",
    )

    class Meta:
        verbose_name = "configuração de importação"
        verbose_name_plural = "configuração de importação"

    def __str__(self):
        return "Configuração de importação"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def obter(cls) -> "ConfiguracaoImportacao":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def tipos_estorno(self) -> set[str]:
        return {t.strip() for t in self.tipos_movimento_estorno.split(",") if t.strip()}


class StatusImportacao(models.TextChoices):
    PREVIA = "PREVIA", "Prévia"
    CONFIRMADA = "CONFIRMADA", "Confirmada"


class Importacao(models.Model):
    arquivo = models.FileField("arquivo", upload_to="importacoes/")
    nome_original = models.CharField("nome original", max_length=255)
    enviado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+",
        verbose_name="enviado por",
    )
    criado_em = models.DateTimeField("criado em", default=timezone.now)
    status = models.CharField(
        "status", max_length=20, choices=StatusImportacao.choices, default=StatusImportacao.PREVIA
    )
    resumo = models.JSONField("resumo", default=dict, blank=True)

    class Meta:
        verbose_name = "importação"
        verbose_name_plural = "importações"
        ordering = ["-criado_em", "-id"]

    def __str__(self):
        return f"{self.nome_original} ({self.criado_em:%d/%m/%Y %H:%M})"


class OrigemScrap(models.TextChoices):
    PLANILHA = "PLANILHA", "Planilha"
    MANUAL = "MANUAL", "Manual"


class RegistroScrap(models.Model):
    documento_sap = models.CharField("documento SAP", max_length=40)
    item = models.CharField("item", max_length=20)
    data = models.DateField("data do scrap")
    linha = models.ForeignKey(
        Linha, on_delete=models.PROTECT, related_name="scraps", verbose_name="linha"
    )
    material = models.CharField("material", max_length=60)
    quantidade = models.DecimalField("quantidade", max_digits=14, decimal_places=3)
    valor = models.DecimalField("valor (US$)", max_digits=14, decimal_places=2)
    estorno = models.BooleanField("estorno", default=False)
    tipo_movimento = models.CharField("tipo de movimento", max_length=20, blank=True)
    ordem = models.CharField("ordem de produção", max_length=40, blank=True)
    origem = models.CharField("origem", max_length=20, choices=OrigemScrap.choices)
    lancado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+",
        verbose_name="lançado por",
    )
    importacao = models.ForeignKey(
        Importacao, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="registros", verbose_name="importação",
    )
    criado_em = models.DateTimeField("criado em", default=timezone.now)

    class Meta:
        verbose_name = "registro de scrap"
        verbose_name_plural = "registros de scrap"
        ordering = ["-criado_em", "-id"]
        constraints = [
            # A chave que impede cobrar o mesmo scrap duas vezes.
            models.UniqueConstraint(
                fields=["documento_sap", "item"], name="scrap_documento_item_unico"
            ),
            models.CheckConstraint(condition=models.Q(valor__gt=0), name="scrap_valor_positivo"),
        ]

    def __str__(self):
        return f"doc {self.documento_sap}/{self.item} — {self.material}"
