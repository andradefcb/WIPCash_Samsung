from django.contrib import admin

from .models import Decisao, PedidoEmprestimo


class SomenteLeituraAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PedidoEmprestimo)
class PedidoEmprestimoAdmin(SomenteLeituraAdmin):
    list_display = (
        "id", "criado_em", "solicitante", "credora", "valor", "status", "competencia",
        "concluido_em",
    )
    list_filter = ("status", "competencia")


@admin.register(Decisao)
class DecisaoAdmin(SomenteLeituraAdmin):
    list_display = ("criado_em", "pedido", "etapa", "usuario", "aprovado", "comentario")
    list_filter = ("etapa", "aprovado")
