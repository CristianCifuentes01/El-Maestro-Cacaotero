from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import EventoAuditoria, Planta, Usuario


@admin.register(Planta)
class PlantaAdmin(admin.ModelAdmin):
    list_display = ("codigo", "nombre", "municipio", "activa", "creado_en")
    search_fields = ("codigo", "nombre")


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    list_display = ("username", "first_name", "last_name", "rol", "planta", "is_active")
    list_filter = ("rol", "planta", "is_active")
    fieldsets = UserAdmin.fieldsets + (
        ("Asignación de Planta y Rol", {"fields": ("planta", "rol", "cargo")}),
    )


@admin.register(EventoAuditoria)
class EventoAuditoriaAdmin(admin.ModelAdmin):
    list_display = ("fecha_hora", "planta", "actor", "accion", "objeto_tipo", "objeto_id", "version")
    list_filter = ("planta", "accion", "objeto_tipo")
    readonly_fields = ("fecha_hora", "planta", "actor", "accion", "objeto_tipo", "objeto_id", "version", "detalle")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
