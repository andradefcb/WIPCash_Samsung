from django.contrib import admin

from .forms import OrcamentoMensalInlineForm
from .models import Lancamento, Linha, OrcamentoMensal, ResponsavelLinha
from .services import atualizar_orcamento


class OrcamentoMensalInline(admin.TabularInline):
    model = OrcamentoMensal
    form = OrcamentoMensalInlineForm
    extra = 0


@admin.register(Linha)
class LinhaAdmin(admin.ModelAdmin):
    list_display = ("codigo_sap", "nome", "supervisor", "coordenador", "ativa")
    search_fields = ("codigo_sap", "nome")
    inlines = [OrcamentoMensalInline]

    def save_formset(self, request, form, formset, change):
        if formset.model is not OrcamentoMensal:
            return super().save_formset(request, form, formset, change)
        # Orçamento de mês já aberto não pode mudar "por fora" do saldo: a diferença
        # vira AJUSTE (ou ORCAMENTO, se o mês corrente ainda não foi creditado).
        for orc in formset.save(commit=False):
            atualizar_orcamento(orc.linha, orc.competencia, orc.valor, por=request.user)
        for orc in formset.deleted_objects:
            orc.delete()


@admin.register(ResponsavelLinha)
class ResponsavelLinhaAdmin(admin.ModelAdmin):
    """Histórico de responsáveis: só leitura (a associação é feita em /gestao/associacao/)."""

    list_display = ("linha", "lider", "inicio", "fim", "associado_por")
    list_filter = ("linha",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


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
