"""Selectores de lectura de configuración, tarifas, equipos y clima siempre filtrados por planta."""
from typing import Optional, Tuple
from django.db.models import QuerySet
from apps.acceso.models import Planta
from .models import EquipoSecado, InstantaneaClima, Tarifa, TipoEquipo, VersionParametros


def obtener_parametros_vigentes(planta: Planta) -> Optional[VersionParametros]:
    return (
        VersionParametros.objects.filter(planta=planta, vigente=True)
        .order_by("-version", "-id")
        .first()
    )


def obtener_tarifa_vigente(planta: Planta) -> Optional[Tarifa]:
    return (
        Tarifa.objects.filter(planta=planta, vigente=True)
        .order_by("-version", "-id")
        .first()
    )


def obtener_equipos_vigentes(planta: Planta) -> Tuple[QuerySet[EquipoSecado], QuerySet[EquipoSecado]]:
    patios = EquipoSecado.objects.filter(
        planta=planta,
        tipo=TipoEquipo.PATIO_SOL,
        vigente=True,
    ).order_by("-version", "id")
    secadores = EquipoSecado.objects.filter(
        planta=planta,
        tipo=TipoEquipo.SECADOR_MECANICO,
        vigente=True,
    ).order_by("-version", "id")
    return patios, secadores


def obtener_climas_planta(planta: Planta) -> QuerySet[InstantaneaClima]:
    return InstantaneaClima.objects.filter(planta=planta).order_by("-activa", "-creado_en", "-id")
