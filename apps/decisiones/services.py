"""Servicios transaccionales para ejecutar simulaciones, confirmar decisiones con idempotencia/409 y rectificar."""
from decimal import Decimal
from typing import Optional
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from apps.acceso.auditoria import registrar_evento_auditoria
from apps.acceso.models import Planta, Usuario
from apps.acceso.permisos import verificar_pertenencia_planta
from apps.configuracion.models import (
    EquipoSecado,
    EscenarioClimaTipo,
    InstantaneaClima,
    OrigenClimaTipo,
    Tarifa,
    VersionParametros,
)
from apps.configuracion.selectors import (
    evaluar_observacion_ideam,
    obtener_parametros_vigentes,
    obtener_tarifa_vigente,
)
from apps.recepcion.models import EstadoFraccion, Fraccion
from motor import (
    MOTOR_VERSION,
    ConfiguracionPatio,
    ConfiguracionSecador,
    EntradaBalance,
    EscenarioClimatico,
    TarifasVigentes,
    calcular_factor_climatico_continuo,
    ejecutar_simulacion_completa,
)
from .models import Decision, MetodoSecado, ModoClimaSimulacion, ResultadoSimulacion, Simulacion

# Supuestos explícitos para el modo "Probar un escenario predefinido" (escenario hipotético)
SUPUESTOS_ESCENARIO_HIPOTETICO = {
    EscenarioClimaTipo.FAVORABLE: {
        "temperatura_c": Decimal("29.00"),
        "humedad_relativa_pct": Decimal("78.00"),
        "precipitacion_mm": Decimal("0.00"),
        "descripcion": "Escenario hipotético Soleado (supuestos de referencia: 29,00 °C, 78,00 % HR, 0,00 mm).",
    },
    EscenarioClimaTipo.LLUVIOSO: {
        "temperatura_c": Decimal("25.80"),
        "humedad_relativa_pct": Decimal("92.00"),
        "precipitacion_mm": Decimal("14.50"),
        "descripcion": "Escenario hipotético Nublado / Lluvioso (supuestos de referencia: 25,80 °C, 92,00 % HR, 14,50 mm).",
    },
}


class ConflictoConcurrenciaError(Exception):
    """Excepción lanzada cuando otro operador ya confirmó o modificó la decisión vigente (HTTP 409)."""
    def __init__(self, mensaje: str, decision_vigente: Optional[Decision] = None):
        super().__init__(mensaje)
        self.decision_vigente = decision_vigente


@transaction.atomic
def ejecutar_simulacion(
    *,
    fraccion: Fraccion,
    planta: Planta,
    actor: Optional[Usuario],
    equipo_patio: EquipoSecado,
    equipo_secador: EquipoSecado,
    modo_clima: str = ModoClimaSimulacion.PREDEFINIDO,
    escenario_predefinido: Optional[str] = None,
    observacion_ideam: Optional[InstantaneaClima] = None,
    confirmar_observacion_anterior: bool = False,
    # Parámetros opcionales de compatibilidad con pruebas previas
    escenario_climatico: Optional[str] = None,
    clima_base: Optional[InstantaneaClima] = None,
    parametros_override: Optional[VersionParametros] = None,
    tarifa_override: Optional[Tarifa] = None,
) -> Simulacion:
    """
    Valida el modo climático en el servidor, congela versiones de parámetros, tarifa, equipos y
    observación/escenario climático, invoca al motor puro `motor/` y persiste Simulacion + resultados.
    """
    if actor is not None:
        verificar_pertenencia_planta(actor, fraccion.lote.planta_id)

    # Normalización de compatibilidad para llamadas heredadas con escenario_climatico
    if modo_clima not in (ModoClimaSimulacion.PREDEFINIDO, ModoClimaSimulacion.IDEAM):
        modo_clima = ModoClimaSimulacion.PREDEFINIDO

    parametros = parametros_override or obtener_parametros_vigentes(planta) or fraccion.parametros_evaluacion
    tarifa = tarifa_override or obtener_tarifa_vigente(planta)
    if tarifa is None:
        tarifa = Tarifa.objects.create(
            planta=planta,
            version=1,
            tarifa_electrica_cop_kwh=Decimal("800.00"),
            costo_laboral_cop_h=Decimal("10000.00"),
            fuente="Tarifa inicial Planta Tumaco",
            vigente=True,
        )

    observacion_ref: Optional[InstantaneaClima] = None

    if modo_clima == ModoClimaSimulacion.IDEAM:
        if observacion_ideam is None:
            raise ValidationError(
                "Debe indicar la observación del IDEAM que revisó en pantalla para simular en modo IDEAM."
            )
        if observacion_ideam.planta_id != planta.id or observacion_ideam.origen != OrigenClimaTipo.IDEAM_CSV:
            raise ValidationError("La observación del IDEAM no pertenece a esta planta o no proviene de un CSV.")

        eval_obs = evaluar_observacion_ideam(observacion_ideam)
        if not eval_obs["utilizable"] or not eval_obs["escenario_aplicado"]:
            raise ValidationError(eval_obs["motivo_no_utilizable"])
        if not eval_obs["es_de_hoy"] and not confirmar_observacion_anterior:
            raise ValidationError(
                "La observación del IDEAM es anterior a hoy en Colombia; requiere confirmación explícita del operador."
            )

        clima = observacion_ideam
        observacion_ref = observacion_ideam
        escenario_aplicado = eval_obs["escenario_aplicado"]
        regla_clasificacion = eval_obs["regla_clasificacion"]
        es_observacion_unica = bool(observacion_ideam.es_observacion_unica)
    else:
        # Modo PREDEFINIDO (Escenario hipotético)
        escenario_aplicado = escenario_predefinido or escenario_climatico or EscenarioClimaTipo.FAVORABLE
        if escenario_aplicado not in (EscenarioClimaTipo.FAVORABLE, EscenarioClimaTipo.LLUVIOSO):
            raise ValidationError("El escenario predefinido debe ser 'favorable' (Soleado) o 'lluvioso' (Nublado / Lluvioso).")

        supuestos = SUPUESTOS_ESCENARIO_HIPOTETICO[escenario_aplicado]
        regla_clasificacion = supuestos["descripcion"]
        es_observacion_unica = False

        clima = InstantaneaClima.objects.create(
            planta=planta,
            origen=OrigenClimaTipo.PREDEFINIDO,
            estacion="",
            escenario=escenario_aplicado,
            fecha_medicion=None,
            periodo_referencia="Escenario hipotético",
            archivo_origen="",
            temperatura_media_c=supuestos["temperatura_c"],
            humedad_relativa_pct=supuestos["humedad_relativa_pct"],
            precipitacion_mm=supuestos["precipitacion_mm"],
            radiacion_kwh_m2=None,
            es_observacion_unica=False,
            regla_clasificacion=regla_clasificacion,
            fundamento_operador="",
            activa=False,
            creado_por=actor if (actor and actor.is_authenticated) else None,
        )

    # Construir dataclasses de entrada para el motor puro (tasas y fórmulas intactas)
    entrada_balance = EntradaBalance(
        masa_inicial_kg=fraccion.masa_evaluada_kg,
        humedad_inicial_pct=fraccion.humedad_inicial_pct,
        umbral_recepcion_pct=parametros.umbral_recepcion_pct,
        humedad_objetivo_pct=parametros.humedad_objetivo_pct,
    )
    cfg_patio = ConfiguracionPatio(
        nombre=equipo_patio.nombre,
        capacidad_max_kg=equipo_patio.capacidad_max_kg,
        superficie_m2=equipo_patio.superficie_m2,
        carga_min_kg=equipo_patio.carga_min_kg,
        tasa_favorable_kg_jornada=equipo_patio.tasa_sol_favorable_kg_jornada,
        tasa_lluvioso_kg_jornada=equipo_patio.tasa_sol_lluvioso_kg_jornada,
        horas_trabajo_por_jornada=equipo_patio.horas_trabajo_por_jornada,
        horas_preparacion_por_tanda=equipo_patio.horas_preparacion_tanda,
    )
    cfg_secador = ConfiguracionSecador(
        nombre=equipo_secador.nombre,
        capacidad_max_kg=equipo_secador.capacidad_max_kg,
        carga_min_kg=equipo_secador.carga_min_kg,
        tasa_remocion_kg_h=equipo_secador.tasa_mecanico_kg_h,
        potencia_kw=equipo_secador.potencia_kw,
        horas_trabajo_fijas=equipo_secador.horas_atencion_fijas,
        horas_preparacion_por_tanda=equipo_secador.horas_preparacion_tanda,
        usa_combustible=equipo_secador.usa_combustible,
        consumo_combustible_por_h=equipo_secador.consumo_combustible_h,
        unidad_combustible=equipo_secador.unidad_combustible,
    )
    aplicar_ajuste_continuo = modo_clima == ModoClimaSimulacion.IDEAM
    cfg_clima = EscenarioClimatico(
        escenario=escenario_aplicado,
        fuente=clima.get_origen_display(),
        estacion=clima.estacion or "Escenario hipotético",
        temperatura_c=clima.temperatura_media_c,
        humedad_relativa_pct=clima.humedad_relativa_pct,
        precipitacion_mm=clima.precipitacion_mm,
        aplicar_ajuste_continuo=aplicar_ajuste_continuo,
    )
    factor_climatico_continuo = calcular_factor_climatico_continuo(cfg_clima)
    cfg_tarifas = TarifasVigentes(
        tarifa_electrica_cop_kwh=tarifa.tarifa_electrica_cop_kwh,
        costo_laboral_cop_h=tarifa.costo_laboral_cop_h,
        precio_combustible_cop_unidad=tarifa.precio_combustible_cop_unidad,
        otros_costos_sol_cop=tarifa.otros_costos_sol_cop,
        otros_costos_mecanico_cop=tarifa.otros_costos_mecanico_cop,
    )

    comparacion = ejecutar_simulacion_completa(
        entrada_balance=entrada_balance,
        patio=cfg_patio,
        secador=cfg_secador,
        clima=cfg_clima,
        tarifas=cfg_tarifas,
    )

    entradas_snapshot = {
        "motor_version": MOTOR_VERSION,
        "masa_inicial_kg": str(fraccion.masa_evaluada_kg),
        "humedad_inicial_pct": str(fraccion.humedad_inicial_pct),
        "umbral_recepcion_pct": str(parametros.umbral_recepcion_pct),
        "humedad_objetivo_pct": str(parametros.humedad_objetivo_pct),
        "parametros_version": parametros.version,
        "tarifa_version": tarifa.version,
        "tarifa_electrica_cop_kwh": str(tarifa.tarifa_electrica_cop_kwh) if tarifa.tarifa_electrica_cop_kwh is not None else None,
        "costo_laboral_cop_h": str(tarifa.costo_laboral_cop_h) if tarifa.costo_laboral_cop_h is not None else None,
        "precio_combustible_cop_unidad": str(tarifa.precio_combustible_cop_unidad) if tarifa.precio_combustible_cop_unidad is not None else None,
        # Datos climáticos congelados con trazabilidad completa
        "modo_clima": modo_clima,
        "escenario_aplicado": escenario_aplicado,
        "es_hipotetico": modo_clima == ModoClimaSimulacion.PREDEFINIDO,
        "es_observacion_unica": es_observacion_unica,
        "observacion_ideam_id": observacion_ref.id if observacion_ref else None,
        "clima_escenario": escenario_aplicado,
        "clima_estacion": clima.estacion,
        "clima_origen": clima.origen,
        "clima_fecha_medicion": clima.fecha_medicion.isoformat() if clima.fecha_medicion else None,
        "clima_periodo": clima.periodo_referencia,
        "clima_archivo_origen": clima.archivo_origen,
        "clima_regla_clasificacion": regla_clasificacion,
        "clima_temperatura_c": str(clima.temperatura_media_c) if clima.temperatura_media_c is not None else None,
        "clima_humedad_relativa_pct": str(clima.humedad_relativa_pct) if clima.humedad_relativa_pct is not None else None,
        "clima_precipitacion_mm": str(clima.precipitacion_mm) if clima.precipitacion_mm is not None else None,
        "aplicar_ajuste_continuo": aplicar_ajuste_continuo,
        "factor_climatico_continuo": str(factor_climatico_continuo),
        # Equipos congelados
        "patio_codigo": equipo_patio.codigo,
        "patio_version": equipo_patio.version,
        "tasa_sol_favorable_kg_jornada": str(equipo_patio.tasa_sol_favorable_kg_jornada),
        "tasa_sol_lluvioso_kg_jornada": str(equipo_patio.tasa_sol_lluvioso_kg_jornada),
        "secador_codigo": equipo_secador.codigo,
        "secador_version": equipo_secador.version,
        "tasa_mecanico_kg_h": str(equipo_secador.tasa_mecanico_kg_h),
        "potencia_kw": str(equipo_secador.potencia_kw) if equipo_secador.potencia_kw is not None else None,
    }

    simulacion = Simulacion.objects.create(
        fraccion=fraccion,
        motor_version=comparacion.motor_version,
        parametros=parametros,
        tarifa=tarifa,
        clima=clima,
        modo_clima=modo_clima,
        escenario_aplicado=escenario_aplicado,
        observacion_ideam=observacion_ref,
        equipo_patio=equipo_patio,
        equipo_secador=equipo_secador,
        materia_seca_kg=comparacion.balance.materia_seca_kg,
        masa_final_kg=comparacion.balance.masa_final_kg,
        agua_por_retirar_kg=comparacion.balance.agua_por_retirar_kg,
        alternativa_mas_rapida=comparacion.alternativa_mas_rapida or "",
        alternativa_mas_economica=comparacion.alternativa_mas_economica or "",
        ahorro_economico_cop=comparacion.ahorro_economico_cop,
        comparacion_costo_posible=comparacion.comparacion_costo_posible,
        advertencias_globales=comparacion.advertencias_globales,
        entradas_congeladas=entradas_snapshot,
        ejecutado_por=actor if (actor and actor.is_authenticated) else None,
    )

    for res_motor in (comparacion.sol, comparacion.mecanico):
        ResultadoSimulacion.objects.create(
            simulacion=simulacion,
            metodo=MetodoSecado.SOL if res_motor.metodo == "sol" else MetodoSecado.MECANICO,
            disponible=res_motor.disponible,
            motivo_indisponibilidad=res_motor.motivo_indisponibilidad,
            tandas=res_motor.tandas,
            tasa_efectiva=res_motor.tasa_efectiva,
            unidad_tasa=res_motor.unidad_tasa,
            duracion_horas_activas=res_motor.duracion_horas_activas,
            jornadas_equivalentes=res_motor.jornadas_equivalentes,
            dias_calendario=res_motor.dias_calendario,
            horas_atencion_trabajo=res_motor.horas_atencion_trabajo,
            energia_electrica_kwh=res_motor.energia_electrica_kwh,
            consumo_combustible=res_motor.consumo_combustible,
            costo_electricidad_cop=res_motor.costos.costo_electricidad_cop,
            costo_combustible_cop=res_motor.costos.costo_combustible_cop,
            costo_mano_obra_cop=res_motor.costos.costo_mano_obra_cop,
            otros_costos_cop=res_motor.costos.otros_costos_cop,
            costo_total_cop=res_motor.costos.costo_total_cop,
            es_comparable=res_motor.costos.es_comparable,
            limitaciones=res_motor.costos.limitaciones,
            advertencias=res_motor.advertencias,
        )

    registrar_evento_auditoria(
        actor=actor,
        planta=planta,
        objeto_tipo="Simulacion",
        objeto_id=simulacion.id,
        accion="EJECUTAR_SIMULACION",
        version=simulacion.motor_version,
        detalle={
            "lote": fraccion.lote.codigo,
            "modo_clima": modo_clima,
            "escenario_aplicado": escenario_aplicado,
            "observacion_ideam_id": observacion_ref.id if observacion_ref else None,
            "comparacion_costo_posible": comparacion.comparacion_costo_posible,
            "mas_economica": comparacion.alternativa_mas_economica,
            "mas_rapida": comparacion.alternativa_mas_rapida,
        },
    )
    return simulacion


@transaction.atomic
def confirmar_o_rectificar_decision(
    *,
    fraccion_id: int,
    resultado_id: int,
    actor: Usuario,
    clave_idempotencia: str,
    version_esperada: int,
    motivo: str = "",
    es_rectificacion: bool = False,
) -> Decision:
    """
    Confirma o rectifica la decisión operativa sobre una fracción (RF-08, RF-09):
    - Bloquea la fila de Fraccion con `select_for_update()`.
    - Comprueba permisos por planta (RF-01).
    - Verifica clave de idempotencia: un doble clic con la misma clave devuelve el mismo registro único sin error ni duplicado.
    - Verifica que la comparación/resultado esté completo y disponible antes de confirmar (RF-08).
    - Verifica `version_concurrencia == version_esperada`. Si otro operador ya registró una decisión,
      lanza `ConflictoConcurrenciaError` para responder HTTP 409 Conflict mostrando la decisión vigente.
    - Si `es_rectificacion=True`, exige motivo obligatorio, desactiva la decisión previa y vincula `decision_previa`.
    """
    fraccion = (
        Fraccion.objects.select_for_update()
        .select_related("lote", "lote__planta")
        .get(pk=fraccion_id)
    )
    verificar_pertenencia_planta(actor, fraccion.lote.planta_id)

    if not actor.puede_rectificar:
        raise PermissionDenied("Su rol no tiene permisos para confirmar o rectificar decisiones.")

    # 1. Idempotencia: si ya existe una decisión en esta fracción con la misma clave_idempotencia, devolverla (doble clic seguro)
    existente_idempotente = (
        Decision.objects.select_related("resultado_elegido", "simulacion", "confirmado_por")
        .filter(fraccion=fraccion, clave_idempotencia=clave_idempotencia)
        .first()
    )
    if existente_idempotente is not None:
        return existente_idempotente

    # 2. Validar el resultado elegido y pertenencia a la misma fracción
    resultado = (
        ResultadoSimulacion.objects.select_related("simulacion", "simulacion__fraccion")
        .get(pk=resultado_id)
    )
    if resultado.simulacion.fraccion_id != fraccion.id:
        raise ValidationError("El resultado elegido no pertenece a la fracción evaluada.")

    # Validar que la comparación / resultado esté completo antes de confirmar (RF-08)
    resultados_sim = list(resultado.simulacion.resultados.all())
    if len(resultados_sim) < 2:
        raise ValidationError("La simulación está incompleta: se requieren los dos resultados comparados antes de confirmar.")
    if not resultado.disponible or not resultado.es_comparable or resultado.costo_total_cop is None:
        raise ValidationError(
            "No se puede confirmar esta alternativa porque sus datos o costos están incompletos o indeterminados. Complete los parámetros de potencia o tarifa primero."
        )

    decision_vigente_actual = (
        Decision.objects.select_related("resultado_elegido", "confirmado_por")
        .filter(fraccion=fraccion, vigente=True)
        .first()
    )

    # 3. Control de concurrencia por versión esperada (RF-08)
    if fraccion.version_concurrencia != version_esperada:
        raise ConflictoConcurrenciaError(
            "Conflicto de concurrencia (409): otro operador ya registró o modificó la decisión vigente para esta fracción.",
            decision_vigente=decision_vigente_actual,
        )

    if not es_rectificacion and decision_vigente_actual is not None:
        raise ConflictoConcurrenciaError(
            "Ya existe una decisión vigente para esta fracción. Para cambiarla debe realizar una rectificación con motivo obligatorio.",
            decision_vigente=decision_vigente_actual,
        )

    motivo_limpio = (motivo or "").strip()
    if es_rectificacion and not motivo_limpio:
        raise ValidationError("Una rectificación exige registrar un motivo obligatorio.")

    nueva_version_dec = 1
    if decision_vigente_actual is not None:
        nueva_version_dec = decision_vigente_actual.version_decision + 1
        decision_vigente_actual.vigente = False
        decision_vigente_actual.save(update_fields=["vigente"])

    try:
        nueva_decision = Decision.objects.create(
            fraccion=fraccion,
            simulacion=resultado.simulacion,
            resultado_elegido=resultado,
            alternativa=resultado.metodo,
            motivo=motivo_limpio,
            es_rectificacion=es_rectificacion or (decision_vigente_actual is not None),
            decision_previa=decision_vigente_actual,
            version_decision=nueva_version_dec,
            clave_idempotencia=clave_idempotencia,
            vigente=True,
            confirmado_por=actor,
        )
    except IntegrityError as exc:
        vigente_Actual = Decision.objects.filter(fraccion=fraccion, vigente=True).first()
        raise ConflictoConcurrenciaError(
            "Conflicto de concurrencia en base de datos: ya existe una decisión vigente para esta fracción.",
            decision_vigente=vigente_Actual,
        ) from exc

    fraccion.estado = EstadoFraccion.DECISION_CONFIRMADA
    fraccion.version_concurrencia += 1
    fraccion.save(update_fields=["estado", "version_concurrencia"])

    registrar_evento_auditoria(
        actor=actor,
        planta=fraccion.lote.planta,
        objeto_tipo="Decision",
        objeto_id=nueva_decision.id,
        accion="RECTIFICAR_DECISION" if nueva_decision.es_rectificacion else "CONFIRMAR_DECISION",
        version=f"v{nueva_decision.version_decision}",
        detalle={
            "lote": fraccion.lote.codigo,
            "alternativa": nueva_decision.alternativa,
            "costo_total_cop": str(resultado.costo_total_cop),
            "motivo": motivo_limpio,
            "decision_previa_id": decision_vigente_actual.id if decision_vigente_actual else None,
        },
    )
    return nueva_decision
