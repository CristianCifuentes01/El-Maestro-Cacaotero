"""Vistas delgadas para Pantallas 3 (Simulación), 4 (Comparación), 5 (Decisión) y 6 (Historial)."""
import uuid
from decimal import Decimal
from typing import Optional
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from apps.acceso.models import RolUsuario
from apps.acceso.permisos import obtener_planta_usuario
from apps.configuracion.models import InstantaneaClima, OrigenClimaTipo
from apps.configuracion.selectors import (
    evaluar_observacion_ideam,
    obtener_equipos_vigentes,
    obtener_parametros_vigentes,
    obtener_tarifa_vigente,
    obtener_ultima_observacion_ideam,
)
from apps.recepcion.selectors import obtener_fraccion_por_planta
from motor import (
    ConfiguracionPatio,
    ConfiguracionSecador,
    EntradaBalance,
    EscenarioClimatico,
    TarifasVigentes,
    ejecutar_simulacion_completa,
)
from .forms import (
    ConfirmarDecisionForm,
    EjecutarSimulacionForm,
    FiltroHistorialForm,
    RectificarDecisionForm,
)
from .models import ModoClimaSimulacion, ResultadoSimulacion
from .selectors import (
    buscar_historial_decisiones,
    obtener_decision_por_planta,
    obtener_decision_vigente_fraccion,
    obtener_simulacion_por_planta,
)
from .services import (
    ConflictoConcurrenciaError,
    confirmar_o_rectificar_decision,
    ejecutar_simulacion,
)


@login_required
def simular_view(request: HttpRequest, fraccion_id: int) -> HttpResponse:
    """
    Pantalla 3 · Simulación (GET y POST /fracciones/{id}/simulaciones):
    Pregunta inicial: «¿Qué clima quieres usar para esta simulación?»
      1) Probar un escenario predefinido (Escenario hipotético: Soleado o Nublado/Lluvioso)
      2) Usar la última observación disponible del IDEAM (por fecha de medición)
    Valida en el servidor y usa exactamente la observación que el operador revisó en pantalla.
    """
    planta = obtener_planta_usuario(request.user)
    fraccion = obtener_fraccion_por_planta(fraccion_id=fraccion_id, planta=planta, usuario=request.user)
    patios, secadores = obtener_equipos_vigentes(planta)
    tarifa = obtener_tarifa_vigente(planta)
    parametros = obtener_parametros_vigentes(planta) or fraccion.parametros_evaluacion

    ultima_obs_ideam = obtener_ultima_observacion_ideam(planta)
    observacion_revisada = ultima_obs_ideam

    if request.method == "POST":
        if request.user.rol not in (RolUsuario.OPERADOR, RolUsuario.ADMINISTRADOR) and not request.user.is_superuser:
            raise PermissionDenied("Solo el Operador de planta o Administrador puede ejecutar simulaciones.")

        # Conservar la referencia a la misma observación que el operador revisó en pantalla
        obs_post_id = request.POST.get("observacion_ideam_id")
        if obs_post_id and str(obs_post_id).isdigit():
            obs_en_pantalla = InstantaneaClima.objects.filter(
                pk=int(obs_post_id),
                planta=planta,
                origen=OrigenClimaTipo.IDEAM_CSV,
            ).first()
            if obs_en_pantalla is not None:
                observacion_revisada = obs_en_pantalla

        form = EjecutarSimulacionForm(
            request.POST,
            patios_qs=patios,
            secadores_qs=secadores,
            planta=planta,
        )
        if form.is_valid():
            try:
                simulacion = ejecutar_simulacion(
                    fraccion=fraccion,
                    planta=planta,
                    actor=request.user,
                    equipo_patio=form.cleaned_data["patio_id"],
                    equipo_secador=form.cleaned_data["secador_id"],
                    modo_clima=form.cleaned_data["modo_clima"],
                    escenario_predefinido=form.cleaned_data.get("escenario_predefinido"),
                    observacion_ideam=form.cleaned_data.get("observacion_ideam_obj"),
                    confirmar_observacion_anterior=bool(form.cleaned_data.get("confirmar_observacion_anterior")),
                )
                return redirect("decisiones:comparar", simulacion_id=simulacion.id)
            except ValidationError as exc:
                form.add_error(None, " ".join(exc.messages))
    else:
        modo_param = request.GET.get("modo")
        if modo_param in (ModoClimaSimulacion.PREDEFINIDO, ModoClimaSimulacion.IDEAM):
            modo_inicial = modo_param
        else:
            modo_inicial = ModoClimaSimulacion.PREDEFINIDO

        escenario_inicial = request.GET.get("escenario")
        if escenario_inicial not in ("favorable", "lluvioso"):
            escenario_inicial = "favorable"

        form = EjecutarSimulacionForm(
            patios_qs=patios,
            secadores_qs=secadores,
            planta=planta,
            initial={
                "modo_clima": modo_inicial,
                "escenario_predefinido": escenario_inicial,
                "observacion_ideam_id": observacion_revisada.id if observacion_revisada else None,
            },
        )

    eval_ideam = evaluar_observacion_ideam(observacion_revisada)
    patio_preview = patios.first()
    tasa_ideam_ajustada = None
    tasa_ideam_base = None
    if patio_preview and eval_ideam.get("utilizable") and eval_ideam.get("factor_climatico") is not None:
        tasa_ideam_base = (
            patio_preview.tasa_sol_lluvioso_kg_jornada
            if eval_ideam["escenario_aplicado"] == "lluvioso"
            else patio_preview.tasa_sol_favorable_kg_jornada
        )
        tasa_ideam_ajustada = (tasa_ideam_base * eval_ideam["factor_climatico"]).quantize(Decimal("0.0001"))
        if eval_ideam["escenario_aplicado"] == "lluvioso" and patio_preview.tasa_sol_favorable_kg_jornada > Decimal("0"):
            techo = (patio_preview.tasa_sol_favorable_kg_jornada * Decimal("0.95")).quantize(Decimal("0.0001"))
            if tasa_ideam_ajustada > techo:
                tasa_ideam_ajustada = techo

    return render(
        request,
        "decisiones/simular.html",
        {
            "fraccion": fraccion,
            "form": form,
            "patios": patios,
            "secadores": secadores,
            "tarifa": tarifa,
            "parametros": parametros,
            "eval_ideam": eval_ideam,
            "tasa_ideam_base": tasa_ideam_base,
            "tasa_ideam_ajustada": tasa_ideam_ajustada,
            "paso_activo": 3,
        },
    )


@login_required
def comparar_view(request: HttpRequest, simulacion_id: int) -> HttpResponse:
    """
    Pantalla 4 · Comparación (GET /simulaciones/{id}):
    Presentar lado a lado agua por retirar, duración calendario, tiempo activo, energía y costo desglosado.
    Indicar qué alternativa termina antes y cuál cuesta menos cuando ambas son comparables.
    """
    planta = obtener_planta_usuario(request.user)
    simulacion = obtener_simulacion_por_planta(
        simulacion_id=simulacion_id,
        planta=planta,
        usuario=request.user,
    )
    decision_vigente = obtener_decision_vigente_fraccion(simulacion.fraccion_id)

    return render(
        request,
        "decisiones/comparar.html",
        {
            "simulacion": simulacion,
            "fraccion": simulacion.fraccion,
            "sol": simulacion.resultado_sol,
            "mecanico": simulacion.resultado_mecanico,
            "decision_vigente": decision_vigente,
            "paso_activo": 4,
        },
    )


@login_required
def confirmar_view(request: HttpRequest, simulacion_id: int) -> HttpResponse:
    """
    Pantalla 5 · Decisión (GET /simulaciones/{id}/confirmar y POST /decisiones):
    El operador elige el método (provisional hasta confirmar), revisa el resumen y confirma.
    Ante conflicto concurrente responde HTTP 409 Conflict y muestra la decisión vigente.
    """
    planta = obtener_planta_usuario(request.user)
    simulacion = obtener_simulacion_por_planta(
        simulacion_id=simulacion_id,
        planta=planta,
        usuario=request.user,
    )
    fraccion = simulacion.fraccion
    decision_vigente = obtener_decision_vigente_fraccion(fraccion.id)

    metodo_param = request.GET.get("metodo") or (simulacion.alternativa_mas_economica or "sol")
    resultado_provisional = (
        simulacion.resultado_mecanico
        if metodo_param == "mecanico"
        else simulacion.resultado_sol
    )
    resultado_descartado = (
        simulacion.resultado_sol
        if metodo_param == "mecanico"
        else simulacion.resultado_mecanico
    )

    clave_idempotencia = request.POST.get("clave_idempotencia") or f"dec-{simulacion.id}-{uuid.uuid4().hex[:12]}"
    status_code = 200
    conflicto_mensaje = None

    if request.method == "POST":
        form = ConfirmarDecisionForm(request.POST)
        if form.is_valid():
            res_id = form.cleaned_data["resultado_id"]
            resultado_provisional = get_object_or_404(ResultadoSimulacion, pk=res_id, simulacion=simulacion)
            resultado_descartado = (
                simulacion.resultado_sol
                if resultado_provisional.metodo == "mecanico"
                else simulacion.resultado_mecanico
            )
            try:
                es_rect = decision_vigente is not None
                decision = confirmar_o_rectificar_decision(
                    fraccion_id=fraccion.id,
                    resultado_id=res_id,
                    actor=request.user,
                    clave_idempotencia=form.cleaned_data["clave_idempotencia"],
                    version_esperada=form.cleaned_data["version_esperada"],
                    motivo=form.cleaned_data.get("motivo") or "",
                    es_rectificacion=es_rect,
                )
                return redirect(f"/decisiones/?detalle={decision.id}")
            except ConflictoConcurrenciaError as exc:
                status_code = 409
                conflicto_mensaje = str(exc)
                decision_vigente = exc.decision_vigente or obtener_decision_vigente_fraccion(fraccion.id)
            except ValidationError as exc:
                form.add_error(None, " ".join(exc.messages))
    else:
        form = ConfirmarDecisionForm(
            initial={
                "resultado_id": resultado_provisional.id if resultado_provisional else None,
                "clave_idempotencia": clave_idempotencia,
                "version_esperada": fraccion.version_concurrencia,
                "motivo": "",
            }
        )

    return render(
        request,
        "decisiones/confirmar.html",
        {
            "simulacion": simulacion,
            "fraccion": fraccion,
            "resultado_provisional": resultado_provisional,
            "resultado_descartado": resultado_descartado,
            "decision_vigente": decision_vigente,
            "form": form,
            "conflicto_mensaje": conflicto_mensaje,
            "paso_activo": 5,
        },
        status=status_code,
    )


@login_required
def rectificar_decision_view(request: HttpRequest, decision_id: int) -> HttpResponse:
    """
    Permite rectificar una decisión vigente creando una nueva decisión con motivo obligatorio
    y vínculo a la decisión sustituida (RF-09). Responde 409 ante conflicto concurrente.
    """
    planta = obtener_planta_usuario(request.user)
    decision_actual = obtener_decision_por_planta(
        decision_id=decision_id,
        planta=planta,
        usuario=request.user,
    )
    fraccion = decision_actual.fraccion
    simulacion = decision_actual.simulacion or fraccion.simulaciones.first()
    if simulacion is None:
        messages.error(request, "Esta fracción no cuenta con una simulación asociada para rectificar.")
        return redirect("decisiones:historial")

    status_code = 200
    conflicto_mensaje = None

    if request.method == "POST":
        form = RectificarDecisionForm(request.POST)
        if form.is_valid():
            try:
                nueva = confirmar_o_rectificar_decision(
                    fraccion_id=fraccion.id,
                    resultado_id=form.cleaned_data["resultado_id"],
                    actor=request.user,
                    clave_idempotencia=form.cleaned_data["clave_idempotencia"],
                    version_esperada=form.cleaned_data["version_esperada"],
                    motivo=form.cleaned_data["motivo"],
                    es_rectificacion=True,
                )
                return redirect(f"/decisiones/?detalle={nueva.id}")
            except ConflictoConcurrenciaError as exc:
                status_code = 409
                conflicto_mensaje = str(exc)
            except ValidationError as exc:
                form.add_error(None, " ".join(exc.messages))
    else:
        otro_res = decision_actual.resultado_descartado or decision_actual.resultado_elegido
        form = RectificarDecisionForm(
            initial={
                "resultado_id": otro_res.id if otro_res else None,
                "clave_idempotencia": f"rect-{fraccion.id}-{uuid.uuid4().hex[:10]}",
                "version_esperada": fraccion.version_concurrencia,
            }
        )

    return render(
        request,
        "decisiones/rectificar.html",
        {
            "decision_actual": decision_actual,
            "fraccion": fraccion,
            "simulacion": simulacion,
            "resultados_disponibles": simulacion.resultados.all(),
            "form": form,
            "conflicto_mensaje": conflicto_mensaje,
            "paso_activo": 6,
        },
        status=status_code,
    )


def _reproducir_trazabilidad_motor(decision) -> Optional[dict]:
    """
    Reproduce la ejecución histórica con sus entradas congeladas y versión del motor (Sección 6: Trazabilidad).
    Compara el resultado recalculado contra el almacenado para demostrar inmutabilidad.
    """
    sim = decision.simulacion
    if not sim or not sim.entradas_congeladas:
        return None
    snap = sim.entradas_congeladas
    try:
        comp = ejecutar_simulacion_completa(
            entrada_balance=EntradaBalance(
                masa_inicial_kg=Decimal(snap["masa_inicial_kg"]),
                humedad_inicial_pct=Decimal(snap["humedad_inicial_pct"]),
                umbral_recepcion_pct=Decimal(snap["umbral_recepcion_pct"]),
                humedad_objetivo_pct=Decimal(snap["humedad_objetivo_pct"]),
            ),
            patio=ConfiguracionPatio(
                nombre=sim.equipo_patio.nombre,
                capacidad_max_kg=sim.equipo_patio.capacidad_max_kg,
                superficie_m2=sim.equipo_patio.superficie_m2,
                carga_min_kg=sim.equipo_patio.carga_min_kg,
                tasa_favorable_kg_jornada=Decimal(snap["tasa_sol_favorable_kg_jornada"]),
                tasa_lluvioso_kg_jornada=Decimal(snap["tasa_sol_lluvioso_kg_jornada"]),
                horas_trabajo_por_jornada=sim.equipo_patio.horas_trabajo_por_jornada,
                horas_preparacion_por_tanda=sim.equipo_patio.horas_preparacion_tanda,
            ),
            secador=ConfiguracionSecador(
                nombre=sim.equipo_secador.nombre,
                capacidad_max_kg=sim.equipo_secador.capacidad_max_kg,
                carga_min_kg=sim.equipo_secador.carga_min_kg,
                tasa_remocion_kg_h=Decimal(snap["tasa_mecanico_kg_h"]),
                potencia_kw=Decimal(snap["potencia_kw"]) if snap.get("potencia_kw") is not None else None,
                horas_trabajo_fijas=sim.equipo_secador.horas_atencion_fijas,
                horas_preparacion_por_tanda=sim.equipo_secador.horas_preparacion_tanda,
            ),
            clima=EscenarioClimatico(
                escenario=snap["clima_escenario"],
                fuente=snap.get("clima_origen", "IDEAM_CSV"),
                estacion=snap["clima_estacion"],
                temperatura_c=Decimal(snap["clima_temperatura_c"]) if snap.get("clima_temperatura_c") is not None else None,
                humedad_relativa_pct=Decimal(snap["clima_humedad_relativa_pct"]) if snap.get("clima_humedad_relativa_pct") is not None else None,
                precipitacion_mm=Decimal(snap["clima_precipitacion_mm"]) if snap.get("clima_precipitacion_mm") is not None else None,
                aplicar_ajuste_continuo=bool(snap.get("aplicar_ajuste_continuo", False)),
            ),
            tarifas=TarifasVigentes(
                tarifa_electrica_cop_kwh=Decimal(snap["tarifa_electrica_cop_kwh"]) if snap.get("tarifa_electrica_cop_kwh") is not None else None,
                costo_laboral_cop_h=Decimal(snap["costo_laboral_cop_h"]) if snap.get("costo_laboral_cop_h") is not None else None,
            ),
        )
        agua_ok = comp.balance.agua_por_retirar_kg.quantize(Decimal("0.0001")) == sim.agua_por_retirar_kg.quantize(Decimal("0.0001"))
        return {
            "reproducible": agua_ok,
            "motor_version_original": sim.motor_version,
            "motor_version_actual": comp.motor_version,
            "agua_recalculada_kg": comp.balance.agua_por_retirar_kg,
            "costo_sol_recalculado": comp.sol.costos.costo_total_cop,
            "costo_mecanico_recalculado": comp.mecanico.costos.costo_total_cop,
        }
    except Exception:
        return None


@login_required
def historial_view(request: HttpRequest) -> HttpResponse:
    """
    Pantalla 6 · Historial (GET /decisiones):
    Buscar por código, intervalo de fechas o método.
    Abrir el detalle con los valores originales congelados, incluso después de actualizar tarifas o parámetros,
    mostrando la decisión vigente y permitiendo recuperar la decisión sustituida, su autor y su motivo (RF-04, RF-09).
    """
    planta = obtener_planta_usuario(request.user)
    filtro_form = FiltroHistorialForm(request.GET or None)

    codigo = ""
    fecha_desde = None
    fecha_hasta = None
    metodo = ""
    estado = "vigentes"

    if filtro_form.is_valid():
        codigo = filtro_form.cleaned_data.get("codigo") or ""
        fecha_desde = filtro_form.cleaned_data.get("fecha_desde")
        fecha_hasta = filtro_form.cleaned_data.get("fecha_hasta")
        metodo = filtro_form.cleaned_data.get("metodo") or ""
        estado = filtro_form.cleaned_data.get("estado") or "vigentes"

    decisiones = buscar_historial_decisiones(
        planta=planta,
        codigo=codigo,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        metodo=metodo,
        estado=estado,
    )

    detalle_id = request.GET.get("detalle")
    decision_seleccionada = None
    if detalle_id and detalle_id.isdigit():
        decision_seleccionada = obtener_decision_por_planta(
            decision_id=int(detalle_id),
            planta=planta,
            usuario=request.user,
        )
    elif decisiones.exists():
        decision_seleccionada = decisiones.first()

    cadena_rectificaciones = []
    verificacion_trazabilidad = None
    if decision_seleccionada:
        cadena_rectificaciones = list(
            decision_seleccionada.fraccion.decisiones.select_related("confirmado_por", "resultado_elegido")
            .order_by("-version_decision")
        )
        verificacion_trazabilidad = _reproducir_trazabilidad_motor(decision_seleccionada)

    # Totales de resumen del listado filtrado
    total_masa_kg = sum((d.fraccion.masa_evaluada_kg for d in decisiones), Decimal("0.00"))
    total_costo_cop = sum(
        (d.resultado_elegido.costo_total_cop for d in decisiones if d.resultado_elegido and d.resultado_elegido.costo_total_cop is not None),
        Decimal("0.00"),
    )

    return render(
        request,
        "decisiones/historial.html",
        {
            "filtro_form": filtro_form,
            "decisiones": decisiones,
            "decision_seleccionada": decision_seleccionada,
            "cadena_rectificaciones": cadena_rectificaciones,
            "verificacion_trazabilidad": verificacion_trazabilidad,
            "total_masa_kg": total_masa_kg,
            "total_costo_cop": total_costo_cop,
            "estado_filtro": estado,
            "metodo_filtro": metodo,
            "paso_activo": 6,
        },
    )
