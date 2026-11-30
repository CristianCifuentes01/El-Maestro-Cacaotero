"""Decoradores y funciones de autorización por rol y planta (RF-01, RF-10)."""
from functools import wraps
from typing import Iterable
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest
from .models import Planta, Usuario


def obtener_planta_usuario(user: Usuario) -> Planta:
    """Devuelve la planta asignada al usuario o lanza PermissionDenied si carece de planta."""
    if not user.is_authenticated:
        raise PermissionDenied("Debe iniciar sesión para acceder a una planta.")
    if user.planta_id is None:
        raise PermissionDenied("El usuario no tiene una planta asignada.")
    return user.planta


def verificar_pertenencia_planta(user: Usuario, objeto_planta_id: int) -> None:
    """
    Garantiza en el servidor que el usuario solo acceda a recursos de su propia planta (RF-01).
    Una consulta a un lote ajeno al ámbito del usuario se deniega en el servidor con 403.
    """
    planta = obtener_planta_usuario(user)
    if planta.id != objeto_planta_id:
        raise PermissionDenied("Acceso denegado: este recurso pertenece a otra planta.")


def rol_requerido(roles_permitidos: Iterable[str]):
    """Decorador de vista que exige autenticación, planta asignada y rol dentro de roles_permitidos."""
    roles_set = set(roles_permitidos)

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request: HttpRequest, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if request.user.planta_id is None:
                raise PermissionDenied("Su cuenta no tiene planta asignada.")
            if request.user.rol not in roles_set and not request.user.is_superuser:
                raise PermissionDenied(
                    f"Su perfil ({request.user.get_rol_display()}) no está autorizado para ejecutar esta acción."
                )
            return view_func(request, *args, **kwargs)

        return _wrapped_view

    return decorator
