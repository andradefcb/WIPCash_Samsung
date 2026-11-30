from django.contrib import admin

from .models import Lancamento, Linha, OrcamentoMensal, ResponsavelLinha


class OrcamentoMensalInline(admin.TabularInline):
    model = OrcamentoMensal
    extra = 0


@admin.register(Linha)
class LinhaAdmin(admin.ModelAdmin):
    list_display = ("codigo_sap", "nome", "supervisor", "coordenador", "ativa")
    search_fields = ("codigo_sap", "nome")
    inlines = [OrcamentoMensalInline]


@admin.register(ResponsavelLinha)
class ResponsavelLinhaAdmin(admin.ModelAdmin):
    list_display = ("linha", "lider", "inicio", "fim", "associado_por")


@admin.register(Lancamento)
class LancamentoAdmin(admin.ModelAdmin):
    list_display = ("criado_em", "linha", "competencia", "tipo", "valor", "descricao")
    list_filter = ("tipo", "competencia")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
