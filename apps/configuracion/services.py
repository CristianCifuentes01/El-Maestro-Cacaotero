"""Servicios transaccionales para publicar nuevas versiones inmutables de parámetros, tarifas y clima (RF-04, RF-05)."""
from decimal import Decimal
from typing import Optional
from django.core.exceptions import ValidationError
from django.db import transaction
from apps.acceso.auditoria import registrar_evento_auditoria
from apps.acceso.models import Planta, Usuario
from .adaptadores.ideam_csv import validar_y_procesar_csv_ideam
from .adaptadores.manual import construir_datos_escenario_manual
from .models import EquipoSecado, InstantaneaClima, OrigenClimaTipo, Tarifa, VersionParametros


@transaction.atomic
def publicar_nueva_version_parametros(
    *,
    planta: Planta,
    actor: Optional[Usuario],
    umbral_recepcion_pct: Decimal,
    humedad_objetivo_pct: Decimal,
    fuente: str,
    aprobado_por_proceso: bool = True,
) -> VersionParametros:
    """
    Crea una nueva versión de parámetros (version + 1) sin sobrescribir la anterior (RF-04).
    Valida 0 < Hf <= U < 100 %.
    """
    if not (Decimal("0") < humedad_objetivo_pct <= umbral_recepcion_pct < Decimal("100")):
        raise ValidationError(
            f"El objetivo Hf ({humedad_objetivo_pct}%) debe ser mayor que 0 y menor o igual al umbral U ({umbral_recepcion_pct}%)."
        )

    ultima = (
        VersionParametros.objects.select_for_update()
        .filter(planta=planta)
        .order_by("-version")
        .first()
    )
    nueva_version_num = (ultima.version + 1) if ultima else 1

    VersionParametros.objects.filter(planta=planta, vigente=True).update(vigente=False)

    nueva = VersionParametros(
        planta=planta,
        version=nueva_version_num,
        umbral_recepcion_pct=umbral_recepcion_pct,
        humedad_objetivo_pct=humedad_objetivo_pct,
        fuente=fuente,
        aprobado_por_proceso=aprobado_por_proceso,
        vigente=True,
        creado_por=actor if (actor and actor.is_authenticated) else None,
    )
    nueva.full_clean()
    nueva.save()

    registrar_evento_auditoria(
        actor=actor,
        planta=planta,
        objeto_tipo="VersionParametros",
        objeto_id=nueva.id,
        accion="PUBLICAR_VERSION_PARAMETROS",
        version=f"v{nueva.version}",
        detalle={
            "umbral_recepcion_pct": str(umbral_recepcion_pct),
            "humedad_objetivo_pct": str(humedad_objetivo_pct),
            "fuente": fuente,
        },
    )
    return nueva


@transaction.atomic
def publicar_nueva_version_tarifa(
    *,
    planta: Planta,
    actor: Optional[Usuario],
    tarifa_electrica_cop_kwh: Optional[Decimal],
    costo_laboral_cop_h: Optional[Decimal],
    fuente: str,
    precio_combustible_cop_unidad: Optional[Decimal] = None,
    otros_costos_sol_cop: Decimal = Decimal("0.00"),
    otros_costos_mecanico_cop: Decimal = Decimal("0.00"),
) -> Tarifa:
    """
    Crea una nueva versión de tarifa con version + 1 sin modificar las anteriores (RF-04).
    """
    ultima = (
        Tarifa.objects.select_for_update()
        .filter(planta=planta)
        .order_by("-version")
        .first()
    )
    nueva_version_num = (ultima.version + 1) if ultima else 1

    Tarifa.objects.filter(planta=planta, vigente=True).update(vigente=False)

    nueva = Tarifa.objects.create(
        planta=planta,
        version=nueva_version_num,
        tarifa_electrica_cop_kwh=tarifa_electrica_cop_kwh,
        costo_laboral_cop_h=costo_laboral_cop_h,
        precio_combustible_cop_unidad=precio_combustible_cop_unidad,
        otros_costos_sol_cop=otros_costos_sol_cop,
        otros_costos_mecanico_cop=otros_costos_mecanico_cop,
        fuente=fuente,
        vigente=True,
        creado_por=actor if (actor and actor.is_authenticated) else None,
    )

    registrar_evento_auditoria(
        actor=actor,
        planta=planta,
        objeto_tipo="Tarifa",
        objeto_id=nueva.id,
        accion="PUBLICAR_VERSION_TARIFA",
        version=f"v{nueva.version}",
        detalle={
            "tarifa_electrica_cop_kwh": str(tarifa_electrica_cop_kwh) if tarifa_electrica_cop_kwh is not None else None,
            "costo_laboral_cop_h": str(costo_laboral_cop_h) if costo_laboral_cop_h is not None else None,
            "fuente": fuente,
        },
    )
    return nueva


@transaction.atomic
def importar_clima_desde_csv(
    *,
    planta: Planta,
    actor: Optional[Usuario],
    contenido_csv: str,
    nombre_archivo: str = "dhime_ideam.csv",
    escenario_elegido: Optional[str] = None,
    fundamento_operador: str = "",
) -> InstantaneaClima:
    """
    Importa y valida un archivo CSV del portal DHIME del IDEAM (RF-05).
    """
    resultado = validar_y_procesar_csv_ideam(contenido_csv)
    if not resultado.valido:
        registrar_evento_auditoria(
            actor=actor,
            planta=planta,
            objeto_tipo="InstantaneaClima",
            objeto_id="FALLO_CSV",
            accion="FALLO_IMPORTACION_CLIMA_CSV",
            detalle={"archivo": nombre_archivo, "errores": resultado.errores},
        )
        raise ValidationError(" | ".join(resultado.errores))

    if escenario_elegido in ("favorable", "lluvioso"):
        escenario_final = escenario_elegido
        etiqueta_esc = "Soleado" if escenario_final == "favorable" else "Nublado / Lluvioso"
        regla_final = (
            f"Clasificación explícita registrada al importar CSV ({nombre_archivo}): {etiqueta_esc}."
        )
    elif resultado.clasificable and resultado.escenario_sugerido:
        escenario_final = resultado.escenario_sugerido
        regla_final = resultado.regla_clasificacion
    else:
        escenario_final = ""
        regla_final = ""

    InstantaneaClima.objects.filter(planta=planta, activa=True).update(activa=False)

    clima = InstantaneaClima.objects.create(
        planta=planta,
        origen=OrigenClimaTipo.IDEAM_CSV,
        estacion=resultado.estacion,
        escenario=escenario_final,
        fecha_medicion=resultado.fecha_medicion_mas_reciente,
        periodo_referencia=resultado.periodo_observado,
        archivo_origen=nombre_archivo,
        temperatura_media_c=resultado.temperatura_media_c,
        humedad_relativa_pct=resultado.humedad_relativa_pct,
        precipitacion_mm=resultado.precipitacion_total_mm,
        radiacion_kwh_m2=None,
        es_observacion_unica=resultado.dias_distintos_observados <= 1,
        regla_clasificacion=regla_final,
        registro_incompleto=resultado.registro_incompleto,
        variables_faltantes=resultado.variables_faltantes,
        observaciones_raw=resultado.observaciones,
        fundamento_operador=fundamento_operador or "",
        activa=True,
        creado_por=actor if (actor and actor.is_authenticated) else None,
    )

    registrar_evento_auditoria(
        actor=actor,
        planta=planta,
        objeto_tipo="InstantaneaClima",
        objeto_id=clima.id,
        accion="IMPORTAR_CLIMA_CSV",
        detalle={
            "estacion": clima.estacion,
            "escenario": clima.escenario,
            "registro_incompleto": clima.registro_incompleto,
            "variables_faltantes": clima.variables_faltantes,
        },
    )
    return clima


@transaction.atomic
def registrar_clima_manual(
    *,
    planta: Planta,
    actor: Optional[Usuario],
    escenario: str,
    estacion: str,
    fundamento: str,
    temperatura_c: Optional[Decimal] = None,
    humedad_relativa_pct: Optional[Decimal] = None,
    precipitacion_mm: Optional[Decimal] = None,
) -> InstantaneaClima:
    """
    Registra un escenario climático manual declarado (RF-05).
    """
    try:
        datos = construir_datos_escenario_manual(
            escenario=escenario,
            estacion=estacion,
            fundamento=fundamento,
            temperatura_c=temperatura_c,
            humedad_relativa_pct=humedad_relativa_pct,
            precipitacion_mm=precipitacion_mm,
        )
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    clima = InstantaneaClima.objects.create(
        planta=planta,
        origen=OrigenClimaTipo.MANUAL,
        estacion=datos["estacion"],
        escenario=datos["escenario"],
        periodo_referencia="Declaración Manual Operativa",
        archivo_origen="Declaración Manual en Planta",
        temperatura_media_c=datos["temperatura_media_c"],
        humedad_relativa_pct=datos["humedad_relativa_pct"],
        precipitacion_mm=datos["precipitacion_mm"],
        radiacion_kwh_m2=datos["radiacion_kwh_m2"],
        registro_incompleto=datos["registro_incompleto"],
        variables_faltantes=datos["variables_faltantes"],
        fundamento_operador=datos["fundamento_operador"],
        activa=True,
        creado_por=actor if (actor and actor.is_authenticated) else None,
    )

    registrar_evento_auditoria(
        actor=actor,
        planta=planta,
        objeto_tipo="InstantaneaClima",
        objeto_id=clima.id,
        accion="REGISTRAR_CLIMA_MANUAL",
        detalle={
            "escenario": clima.escenario,
            "fundamento": clima.fundamento_operador,
            "variables_faltantes": clima.variables_faltantes,
        },
    )
    return clima
