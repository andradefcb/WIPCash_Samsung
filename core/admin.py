from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from core.models import Usuario


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    list_display = ("username", "email", "first_name", "last_name", "papel", "is_active")
    list_filter = ("papel", "is_active")
    fieldsets = UserAdmin.fieldsets + (("Papel", {"fields": ("papel",)}),)
    add_fieldsets = UserAdmin.add_fieldsets + ((None, {"fields": ("email", "papel")}),)
