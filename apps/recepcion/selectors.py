"""Selectores de lectura de lotes y fracciones exigiendo siempre el parámetro planta del usuario (RF-01)."""
from django.shortcuts import get_object_or_404
from apps.acceso.models import Planta
from apps.acceso.permisos import verificar_pertenencia_planta
from .models import Fraccion


def obtener_fraccion_por_planta( *, fraccion_id: int, planta: Planta, usuario) -> Fraccion:
    """
    Recupera una fracción verificando explícitamente que pertenezca a la planta del usuario.
    Si el registro existe pero pertenece a otra planta, lanza PermissionDenied (403) según RF-01.
    """
    fraccion = get_object_or_404(
        Fraccion.objects.select_related("lote", "lote__planta", "parametros_evaluacion", "creado_por"),
        pk=fraccion_id,
    )
    verificar_pertenencia_planta(usuario, fraccion.lote.planta_id)
    return fraccion


def listar_fracciones_recientes_planta(planta: Planta, limite: int = 8):
    return (
        Fraccion.objects.select_related("lote", "parametros_evaluacion")
        .filter(lote__planta=planta)
        .order_by("-creado_en", "-id")[:limite]
    )
