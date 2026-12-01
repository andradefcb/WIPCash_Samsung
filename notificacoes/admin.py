from django.contrib import admin

from .models import EmailEnviado


@admin.register(EmailEnviado)
class EmailEnviadoAdmin(admin.ModelAdmin):
    list_display = ("criado_em", "assunto", "motivo", "destinatarios")
    list_filter = ("motivo",)
    search_fields = ("assunto", "destinatarios")
    readonly_fields = ("assunto", "destinatarios", "corpo", "motivo", "criado_em")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
