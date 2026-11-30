"""Context processor para inyectar datos de planta, clima activo y selector rápido de perfiles."""
from typing import Any, Dict
from django.http import HttpRequest
from .models import Usuario


def contexto_operativo(request: HttpRequest) -> Dict[str, Any]:
    usuarios_demo = Usuario.objects.select_related("planta").filter(is_active=True).order_by("-planta__codigo", "id")
    planta_actual = getattr(request.user, "planta", None) if request.user.is_authenticated else None

    clima_activo = None
    parametros_activos = None
    if planta_actual:
        try:
            from apps.configuracion.models import InstantaneaClima, VersionParametros
            clima_activo = (
                InstantaneaClima.objects.filter(planta=planta_actual, activa=True)
                .order_by("-creado_en")
                .first()
            )
            parametros_activos = (
                VersionParametros.objects.filter(planta=planta_actual, vigente=True)
                .order_by("-version")
                .first()
            )
        except Exception:
            pass

    return {
        "usuarios_demo": usuarios_demo,
        "planta_actual": planta_actual,
        "clima_barra": clima_activo,
        "parametros_barra": parametros_activos,
    }
