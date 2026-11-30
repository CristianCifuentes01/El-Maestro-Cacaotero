from django.contrib import admin
from .models import EquipoSecado, InstantaneaClima, Tarifa, VersionParametros


@admin.register(VersionParametros)
class VersionParametrosAdmin(admin.ModelAdmin):
    list_display = ("planta", "version", "umbral_recepcion_pct", "humedad_objetivo_pct", "vigente", "vigente_desde")
    list_filter = ("planta", "vigente")


@admin.register(EquipoSecado)
class EquipoSecadoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "codigo", "planta", "tipo", "version", "capacidad_max_kg", "potencia_kw", "vigente")
    list_filter = ("planta", "tipo", "vigente")


@admin.register(Tarifa)
class TarifaAdmin(admin.ModelAdmin):
    list_display = ("planta", "version", "tarifa_electrica_cop_kwh", "costo_laboral_cop_h", "vigente", "vigente_desde")
    list_filter = ("planta", "vigente")


@admin.register(InstantaneaClima)
class InstantaneaClimaAdmin(admin.ModelAdmin):
    list_display = ("estacion", "planta", "origen", "escenario", "temperatura_media_c", "humedad_relativa_pct", "registro_incompleto", "activa")
    list_filter = ("planta", "origen", "escenario", "registro_incompleto")
