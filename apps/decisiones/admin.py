from django.contrib import admin
from .models import Decision, ResultadoSimulacion, Simulacion


@admin.register(Simulacion)
class SimulacionAdmin(admin.ModelAdmin):
    list_display = ("id", "fraccion", "motor_version", "clima", "tarifa", "alternativa_mas_economica", "alternativa_mas_rapida", "creado_en")
    list_filter = ("comparacion_costo_posible", "motor_version")


@admin.register(ResultadoSimulacion)
class ResultadoSimulacionAdmin(admin.ModelAdmin):
    list_display = ("simulacion", "metodo", "disponible", "duracion_horas_activas", "jornadas_equivalentes", "energia_electrica_kwh", "costo_total_cop")
    list_filter = ("metodo", "disponible", "es_comparable")


@admin.register(Decision)
class DecisionAdmin(admin.ModelAdmin):
    list_display = ("id", "fraccion", "alternativa", "version_decision", "es_rectificacion", "vigente", "confirmado_por", "confirmado_en")
    list_filter = ("vigente", "alternativa", "es_rectificacion")
