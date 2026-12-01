"""Selectores de simulaciones, decisiones e historial siempre filtrados por la planta del usuario (RF-01, RF-09)."""
from datetime import date, datetime, time
from typing import Optional
from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from django.utils import timezone
from apps.acceso.models import Planta
from apps.acceso.permisos import verificar_pertenencia_planta
from .models import Decision, Simulacion


def obtener_simulacion_por_planta(*, simulacion_id: int, planta: Planta, usuario) -> Simulacion:
    """
    Recupera una simulación verificando que pertenezca a la planta del usuario.
    Deniega con 403 PermissionDenied si pertenece a otra planta (RF-01).
    """
    sim = get_object_or_404(
        Simulacion.objects.select_related(
            "fraccion",
            "fraccion__lote",
            "fraccion__lote__planta",
            "parametros",
            "tarifa",
            "clima",
            "observacion_ideam",
            "equipo_patio",
            "equipo_secador",
            "ejecutado_por",
        ).prefetch_related("resultados"),
        pk=simulacion_id,
    )
    verificar_pertenencia_planta(usuario, sim.fraccion.lote.planta_id)
    return sim


def obtener_decision_por_planta(*, decision_id: int, planta: Planta, usuario) -> Decision:
    decision = get_object_or_404(
        Decision.objects.select_related(
            "fraccion",
            "fraccion__lote",
            "fraccion__lote__planta",
            "simulacion",
            "simulacion__parametros",
            "simulacion__tarifa",
            "simulacion__clima",
            "simulacion__observacion_ideam",
            "simulacion__equipo_patio",
            "simulacion__equipo_secador",
            "resultado_elegido",
            "decision_previa",
            "decision_previa__confirmado_por",
            "confirmado_por",
        ).prefetch_related("simulacion__resultados", "fraccion__decisiones"),
        pk=decision_id,
    )
    verificar_pertenencia_planta(usuario, decision.fraccion.lote.planta_id)
    return decision


def obtener_decision_vigente_fraccion(fraccion_id: int) -> Optional[Decision]:
    return (
        Decision.objects.select_related(
            "resultado_elegido",
            "simulacion",
            "confirmado_por",
            "decision_previa",
        )
        .filter(fraccion_id=fraccion_id, vigente=True)
        .first()
    )


def buscar_historial_decisiones(
    *,
    planta: Planta,
    codigo: str = "",
    fecha_desde: Optional[date] = None,
    fecha_hasta: Optional[date] = None,
    metodo: str = "",
    estado: str = "vigentes",
) -> QuerySet[Decision]:
    """
    Filtra el historial de decisiones exclusivamente dentro de la planta del usuario (RF-01, RF-09).
    Permite buscar por código de lote, intervalo de fechas, método y estado (vigentes / rectificadas / todas).
    """
    qs = (
        Decision.objects.select_related(
            "fraccion",
            "fraccion__lote",
            "fraccion__parametros_evaluacion",
            "simulacion",
            "simulacion__parametros",
            "simulacion__tarifa",
            "simulacion__clima",
            "simulacion__observacion_ideam",
            "simulacion__equipo_patio",
            "simulacion__equipo_secador",
            "resultado_elegido",
            "decision_previa",
            "decision_previa__confirmado_por",
            "confirmado_por",
        )
        .prefetch_related("simulacion__resultados")
        .filter(fraccion__lote__planta=planta)
    )

    if estado == "vigentes":
        qs = qs.filter(vigente=True)
    elif estado == "rectificadas":
        qs = qs.filter(vigente=True, es_rectificacion=True)

    if codigo:
        qs = qs.filter(fraccion__lote__codigo__icontains=codigo.strip())

    if metodo:
        qs = qs.filter(alternativa=metodo)

    tz = timezone.get_current_timezone()
    if fecha_desde:
        dt_inicio = timezone.make_aware(datetime.combine(fecha_desde, time.min), tz)
        qs = qs.filter(confirmado_en__gte=dt_inicio)
    if fecha_hasta:
        dt_fin = timezone.make_aware(datetime.combine(fecha_hasta, time.max), tz)
        qs = qs.filter(confirmado_en__lte=dt_fin)

    return qs.order_by("-confirmado_en", "-id")
