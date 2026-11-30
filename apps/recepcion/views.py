"""Vistas delgadas para Pantalla 1 (Recepción) y Pantalla 2 (Preparación)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from apps.acceso.models import RolUsuario
from apps.acceso.permisos import obtener_planta_usuario
from apps.configuracion.selectors import obtener_parametros_vigentes
from .forms import CrearFraccionForm
from .selectors import listar_fracciones_recientes_planta, obtener_fraccion_por_planta
from .services import registrar_fraccion_y_evaluar_umbral


@login_required
def crear_fraccion_view(request: HttpRequest) -> HttpResponse:
    """
    Pantalla 1 · Recepción (GET / y POST /fracciones):
    Ingresar código de lote, fecha, masa evaluada en kg y humedad medida en base húmeda (%).
    Indicar si la fracción es el lote completo. Si se registra masa total, la fracción debe ser menor o igual.
    """
    planta = obtener_planta_usuario(request.user)
    parametros = obtener_parametros_vigentes(planta)
    fracciones_recientes = listar_fracciones_recientes_planta(planta, limite=6)

    if request.method == "POST":
        if request.user.rol not in (RolUsuario.OPERADOR, RolUsuario.ADMINISTRADOR) and not request.user.is_superuser:
            raise PermissionDenied("Solo el Operador de planta o Administrador puede registrar recepciones.")

        form = CrearFraccionForm(request.POST)
        if form.is_valid():
            try:
                fraccion = registrar_fraccion_y_evaluar_umbral(
                    planta=planta,
                    actor=request.user,
                    codigo_lote=form.cleaned_data["codigo_lote"],
                    masa_evaluada_kg=form.cleaned_data["masa_evaluada_kg"],
                    humedad_inicial_pct=form.cleaned_data["humedad_inicial_pct"],
                    es_lote_completo=form.cleaned_data["es_lote_completo"],
                    masa_total_lote_kg=form.cleaned_data.get("masa_total_lote_kg"),
                    tipo_grano=form.cleaned_data["tipo_grano"],
                    fecha_recepcion=form.cleaned_data.get("fecha_recepcion"),
                    observaciones=form.cleaned_data.get("observaciones") or "",
                )
                if fraccion.requiere_secado:
                    messages.warning(
                        request,
                        f"Fracción {fraccion.codigo_compuesto} evaluada: humedad ({fraccion.humedad_inicial_pct}%) supera el umbral ({fraccion.parametros_evaluacion.umbral_recepcion_pct}%). Simulación habilitada.",
                    )
                else:
                    messages.success(
                        request,
                        f"Fracción {fraccion.codigo_compuesto} conforme ({fraccion.humedad_inicial_pct}% ≤ {fraccion.parametros_evaluacion.umbral_recepcion_pct}%): registrada 'Sin secado adicional'.",
                    )
                return redirect("recepcion:preparacion", fraccion_id=fraccion.id)
            except ValidationError as exc:
                form.add_error(None, " ".join(exc.messages))
    else:
        ahora_local = timezone.localtime(timezone.now()).strftime("%Y-%m-%dT%H:%M")
        form = CrearFraccionForm(initial={"fecha_recepcion": ahora_local})

    return render(
        request,
        "recepcion/crear_fraccion.html",
        {
            "form": form,
            "parametros": parametros,
            "fracciones_recientes": fracciones_recientes,
            "paso_activo": 1,
        },
    )


@login_required
def preparacion_view(request: HttpRequest, fraccion_id: int) -> HttpResponse:
    """
    Pantalla 2 · Preparación:
    Mostrar umbral vigente, objetivo y fecha prevista de inicio.
    Si la medición supera el umbral, habilitar la simulación.
    Si lo cumple, mostrar registro "sin secado adicional".
    """
    planta = obtener_planta_usuario(request.user)
    fraccion = obtener_fraccion_por_planta(
        fraccion_id=fraccion_id,
        planta=planta,
        usuario=request.user,
    )
    return render(
        request,
        "recepcion/preparacion.html",
        {
            "fraccion": fraccion,
            "parametros": fraccion.parametros_evaluacion,
            "paso_activo": 2,
        },
    )
