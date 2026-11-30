from django.contrib import admin
from .models import Fraccion, Lote


@admin.register(Lote)
class LoteAdmin(admin.ModelAdmin):
    list_display = ("codigo", "planta", "fecha_recepcion", "masa_total_kg", "tipo_grano")
    list_filter = ("planta", "tipo_grano")
    search_fields = ("codigo",)


@admin.register(Fraccion)
class FraccionAdmin(admin.ModelAdmin):
    list_display = ("lote", "revision", "masa_evaluada_kg", "humedad_inicial_pct", "requiere_secado", "agua_por_retirar_kg", "estado")
    list_filter = ("requiere_secado", "estado", "lote__planta")
    search_fields = ("lote__codigo",)
