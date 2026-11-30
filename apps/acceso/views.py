"""Vistas de login, logout, cambio rápido de usuario demo y bitácora de auditoría."""
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from .auditoria import registrar_evento_auditoria
from .models import EventoAuditoria, Usuario
from .permisos import obtener_planta_usuario


def login_view(request: HttpRequest) -> HttpResponse:
    if request.user.is_authenticated:
        return redirect("recepcion:crear_fraccion")

    error_msg = None
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            registrar_evento_auditoria(
                actor=user,
                planta=user.planta,
                objeto_tipo="Sesion",
                objeto_id=user.id,
                accion="LOGIN",
                detalle={"username": user.username, "rol": user.rol},
            )
            next_url = request.GET.get("next") or "recepcion:crear_fraccion"
            return redirect(next_url)
        error_msg = "Credenciales inválidas. Verifique su usuario y contraseña o use un perfil rápido de prueba."

    usuarios_disponibles = Usuario.objects.select_related("planta").filter(is_active=True).order_by("-planta__codigo", "id")
    return render(
        request,
        "acceso/login.html",
        {
            "error_msg": error_msg,
            "usuarios_disponibles": usuarios_disponibles,
        },
    )


def logout_view(request: HttpRequest) -> HttpResponse:
    if request.user.is_authenticated:
        registrar_evento_auditoria(
            actor=request.user,
            planta=request.user.planta,
            objeto_tipo="Sesion",
            objeto_id=request.user.id,
            accion="LOGOUT",
        )
    logout(request)
    return redirect("acceso:login")


@require_POST
def cambiar_usuario_demo(request: HttpRequest) -> HttpResponse:
    """Permite cambiar rápidamente entre perfiles (Operador, Responsable, Administrador, Otra Planta) para pruebas."""
    user_id = request.POST.get("usuario_id")
    next_url = request.POST.get("next") or "recepcion:crear_fraccion"
    target_user = get_object_or_404(Usuario, pk=user_id, is_active=True)
    login(request, target_user, backend="django.contrib.auth.backends.ModelBackend")
    registrar_evento_auditoria(
        actor=target_user,
        planta=target_user.planta,
        objeto_tipo="Sesion",
        objeto_id=target_user.id,
        accion="CAMBIO_PERFIL_DEMO",
        detalle={"username": target_user.username, "rol": target_user.rol, "planta": target_user.planta.codigo if target_user.planta else None},
    )
    messages.info(
        request,
        f"Sesión activa como {target_user.nombre_completo} ({target_user.get_rol_display()} · {target_user.planta.nombre if target_user.planta else 'Sin planta'}).",
    )
    return redirect(next_url)


@login_required
def bitacora_auditoria_view(request: HttpRequest) -> HttpResponse:
    """Consulta de eventos de auditoría filtrados por la planta del usuario (RF-10)."""
    planta = obtener_planta_usuario(request.user)
    eventos = (
        EventoAuditoria.objects.select_related("actor", "planta")
        .filter(planta=planta)
        .order_by("-fecha_hora", "-id")[:150]
    )
    return render(
        request,
        "acceso/auditoria.html",
        {
            "eventos": eventos,
            "paso_activo": "auditoria",
        },
    )
