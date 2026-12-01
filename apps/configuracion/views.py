"""Vistas para gestión de parámetros versionados, tarifas e importación climática IDEAM CSV / manual."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from apps.acceso.models import RolUsuario
from apps.acceso.permisos import obtener_planta_usuario
from .forms import ClimaManualForm, ImportarClimaCSVForm, TarifaForm, VersionParametrosForm
from .models import InstantaneaClima, Tarifa, VersionParametros
from .selectors import (
    obtener_climas_planta,
    obtener_equipos_vigentes,
    obtener_parametros_vigentes,
    obtener_tarifa_vigente,
)
from .services import (
    importar_clima_desde_csv,
    publicar_nueva_version_parametros,
    publicar_nueva_version_tarifa,
    registrar_clima_manual,
)

def _csv_ejemplo_dhime_hoy() -> str:
    hoy = timezone.localtime(timezone.now()).strftime("%Y-%m-%d")
    return (
        "estacion,fecha_hora,temperatura_c,humedad_relativa_pct,precipitacion_mm\n"
        f"IDEAM-TUMACO-52055010,{hoy}T08:00:00,28.2,81.0,0.0\n"
        f"IDEAM-TUMACO-52055010,{hoy}T11:00:00,29.6,76.5,0.0\n"
        f"IDEAM-TUMACO-52055010,{hoy}T14:00:00,29.1,78.0,0.2"
    )


@login_required
def panel_configuracion_view(request: HttpRequest) -> HttpResponse:
    """
    Panel de Configuración Versionada (Parámetros, Tarifas, Equipos) e Importación Climática CSV/Manual.
    - Administrador: puede publicar nuevas versiones de parámetros, tarifas y clima.
    - Operador / Responsable: puede importar clima CSV o declarar escenario climático manual, y consultar versiones.
    """
    planta = obtener_planta_usuario(request.user)
    parametros_actuales = obtener_parametros_vigentes(planta)
    tarifa_actual = obtener_tarifa_vigente(planta)
    patios, secadores = obtener_equipos_vigentes(planta)

    param_form = VersionParametrosForm(
        initial={
            "umbral_recepcion_pct": parametros_actuales.umbral_recepcion_pct if parametros_actuales else "8.00",
            "humedad_objetivo_pct": parametros_actuales.humedad_objetivo_pct if parametros_actuales else "7.50",
            "fuente": parametros_actuales.fuente if parametros_actuales else "NTC 1252 / Planta Tumaco",
        }
    )
    tarifa_form = TarifaForm(
        initial={
            "tarifa_electrica_cop_kwh": tarifa_actual.tarifa_electrica_cop_kwh if tarifa_actual else "800.00",
            "costo_laboral_cop_h": tarifa_actual.costo_laboral_cop_h if tarifa_actual else "10000.00",
            "precio_combustible_cop_unidad": tarifa_actual.precio_combustible_cop_unidad if tarifa_actual else None,
            "fuente": tarifa_actual.fuente if tarifa_actual else "Factura CEDENAR / Nómina Planta Tumaco",
        }
    )
    csv_form = ImportarClimaCSVForm(initial={"contenido_csv_texto": _csv_ejemplo_dhime_hoy()})
    manual_form = ClimaManualForm()

    if request.method == "POST":
        accion = request.POST.get("accion")

        if accion == "publicar_parametros":
            if request.user.rol != RolUsuario.ADMINISTRADOR and not request.user.is_superuser:
                raise PermissionDenied("Solo el perfil Administrador puede publicar nuevas versiones de parámetros.")
            param_form = VersionParametrosForm(request.POST)
            if param_form.is_valid():
                try:
                    nueva_v = publicar_nueva_version_parametros(
                        planta=planta,
                        actor=request.user,
                        umbral_recepcion_pct=param_form.cleaned_data["umbral_recepcion_pct"],
                        humedad_objetivo_pct=param_form.cleaned_data["humedad_objetivo_pct"],
                        fuente=param_form.cleaned_data["fuente"],
                    )
                    messages.success(
                        request,
                        f"Nueva versión de parámetros v{nueva_v.version} publicada (U={nueva_v.umbral_recepcion_pct}%, Hf={nueva_v.humedad_objetivo_pct}%). Las simulaciones previas conservan su versión original.",
                    )
                    return redirect("configuracion:panel")
                except ValidationError as exc:
                    param_form.add_error(None, exc.message if hasattr(exc, "message") else str(exc))

        elif accion == "publicar_tarifa":
            if request.user.rol != RolUsuario.ADMINISTRADOR and not request.user.is_superuser:
                raise PermissionDenied("Solo el perfil Administrador puede publicar nuevas versiones de tarifas.")
            tarifa_form = TarifaForm(request.POST)
            if tarifa_form.is_valid():
                nueva_t = publicar_nueva_version_tarifa(
                    planta=planta,
                    actor=request.user,
                    tarifa_electrica_cop_kwh=tarifa_form.cleaned_data["tarifa_electrica_cop_kwh"],
                    costo_laboral_cop_h=tarifa_form.cleaned_data["costo_laboral_cop_h"],
                    precio_combustible_cop_unidad=tarifa_form.cleaned_data["precio_combustible_cop_unidad"],
                    fuente=tarifa_form.cleaned_data["fuente"],
                )
                messages.success(
                    request,
                    f"Nueva versión de tarifas v{nueva_t.version} publicada. El historial previo permanece inalterado.",
                )
                return redirect("configuracion:panel")

        elif accion == "importar_csv":
            csv_form = ImportarClimaCSVForm(request.POST, request.FILES)
            if csv_form.is_valid():
                archivo = csv_form.cleaned_data.get("archivo_csv")
                if archivo:
                    contenido = archivo.read().decode("utf-8", errors="replace")
                    nombre_archivo = archivo.name
                else:
                    contenido = csv_form.cleaned_data["contenido_csv_texto"]
                    nombre_archivo = "dhime_tumaco_pegado.csv"
                try:
                    clima = importar_clima_desde_csv(
                        planta=planta,
                        actor=request.user,
                        contenido_csv=contenido,
                        nombre_archivo=nombre_archivo,
                        escenario_elegido=csv_form.cleaned_data.get("escenario_elegido") or None,
                        fundamento_operador=csv_form.cleaned_data.get("fundamento_operador") or "",
                    )
                    aviso_incompleto = (
                        f" Advertencia: variables faltantes detectadas ({', '.join(clima.variables_faltantes)})."
                        if clima.registro_incompleto
                        else ""
                    )
                    messages.success(
                        request,
                        f"Clima IDEAM importado ({clima.estacion} · {clima.get_escenario_display()}).{aviso_incompleto}",
                    )
                    return redirect("configuracion:panel")
                except ValidationError as exc:
                    csv_form.add_error(None, " ".join(exc.messages))

        elif accion == "registrar_manual":
            manual_form = ClimaManualForm(request.POST)
            if manual_form.is_valid():
                try:
                    clima = registrar_clima_manual(
                        planta=planta,
                        actor=request.user,
                        escenario=manual_form.cleaned_data["escenario"],
                        estacion=manual_form.cleaned_data["estacion"],
                        fundamento=manual_form.cleaned_data["fundamento"],
                        temperatura_c=manual_form.cleaned_data.get("temperatura_c"),
                        humedad_relativa_pct=manual_form.cleaned_data.get("humedad_relativa_pct"),
                        precipitacion_mm=manual_form.cleaned_data.get("precipitacion_mm"),
                    )
                    aviso_incompleto = (
                        f" Registro parcial: faltan variables ({', '.join(clima.variables_faltantes)})."
                        if clima.registro_incompleto
                        else ""
                    )
                    messages.success(
                        request,
                        f"Escenario climático manual registrado ({clima.get_escenario_display()}).{aviso_incompleto}",
                    )
                    return redirect("configuracion:panel")
                except ValidationError as exc:
                    manual_form.add_error(None, " ".join(exc.messages))

    historial_parametros = VersionParametros.objects.filter(planta=planta).order_by("-version")[:10]
    historial_tarifas = Tarifa.objects.filter(planta=planta).order_by("-version")[:10]
    historial_climas = obtener_climas_planta(planta)[:10]

    return render(
        request,
        "configuracion/panel.html",
        {
            "parametros_actuales": parametros_actuales,
            "tarifa_actual": tarifa_actual,
            "patios": patios,
            "secadores": secadores,
            "param_form": param_form,
            "tarifa_form": tarifa_form,
            "csv_form": csv_form,
            "manual_form": manual_form,
            "historial_parametros": historial_parametros,
            "historial_tarifas": historial_tarifas,
            "historial_climas": historial_climas,
            "paso_activo": "configuracion",
        },
    )
