from django.contrib import admin

from .models import ConfiguracaoImportacao, Importacao, PrecoMaterial, RegistroScrap


class SomenteLeituraAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PrecoMaterial)
class PrecoMaterialAdmin(admin.ModelAdmin):
    list_display = ("material", "preco_unitario", "valido_desde")
    search_fields = ("material",)
    list_filter = ("valido_desde",)


@admin.register(ConfiguracaoImportacao)
class ConfiguracaoImportacaoAdmin(admin.ModelAdmin):
    list_display = ("__str__", "tipos_movimento_estorno")

    def has_add_permission(self, request):
        return not ConfiguracaoImportacao.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RegistroScrap)
class RegistroScrapAdmin(SomenteLeituraAdmin):
    list_display = (
        "criado_em", "documento_sap", "item", "data", "linha", "material",
        "quantidade", "valor", "estorno", "origem", "lancado_por",
    )
    list_filter = ("origem", "estorno", "linha")
    search_fields = ("documento_sap", "material", "ordem")


@admin.register(Importacao)
class ImportacaoAdmin(SomenteLeituraAdmin):
    list_display = ("criado_em", "nome_original", "enviado_por", "status")
    list_filter = ("status",)
