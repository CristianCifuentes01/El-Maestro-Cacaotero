"""Selectores de lectura de configuración, tarifas, equipos y última observación IDEAM por fecha de medición."""
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
from django.db.models import F, QuerySet
from django.utils import timezone
from apps.acceso.models import Planta
from motor import EscenarioClimatico, calcular_factor_climatico_continuo
from .adaptadores.ideam_csv import (
    ETIQUETAS_VARIABLES,
    TZ_COLOMBIA,
    clasificar_por_regla_proyecto,
)
from .models import (
    EquipoSecado,
    EscenarioClimaTipo,
    InstantaneaClima,
    OrigenClimaTipo,
    Tarifa,
    TipoEquipo,
    VersionParametros,
)


def obtener_parametros_vigentes(planta: Planta) -> Optional[VersionParametros]:
    return (
        VersionParametros.objects.filter(planta=planta, vigente=True)
        .order_by("-version", "-id")
        .first()
    )


def obtener_tarifa_vigente(planta: Planta) -> Optional[Tarifa]:
    return (
        Tarifa.objects.filter(planta=planta, vigente=True)
        .order_by("-version", "-id")
        .first()
    )


def obtener_equipos_vigentes(planta: Planta) -> Tuple[QuerySet[EquipoSecado], QuerySet[EquipoSecado]]:
    patios = EquipoSecado.objects.filter(
        planta=planta,
        tipo=TipoEquipo.PATIO_SOL,
        vigente=True,
    ).order_by("-version", "id")
    secadores = EquipoSecado.objects.filter(
        planta=planta,
        tipo=TipoEquipo.SECADOR_MECANICO,
        vigente=True,
    ).order_by("-version", "id")
    return patios, secadores


def obtener_climas_planta(planta: Planta) -> QuerySet[InstantaneaClima]:
    return InstantaneaClima.objects.filter(planta=planta).order_by(
        F("fecha_medicion").desc(nulls_last=True),
        "-creado_en",
        "-id",
    )


def obtener_ultima_observacion_ideam(planta: Planta) -> Optional[InstantaneaClima]:
    """
    Devuelve la observación importada por CSV del IDEAM más reciente por fecha de medición
    para la estación correspondiente a la planta.
    """
    return (
        InstantaneaClima.objects.filter(
            planta=planta,
            origen=OrigenClimaTipo.IDEAM_CSV,
        )
        .order_by(
            F("fecha_medicion").desc(nulls_last=True),
            "-creado_en",
            "-id",
        )
        .first()
    )


def evaluar_observacion_ideam(
    observacion: Optional[InstantaneaClima],
    *,
    ahora_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Evalúa una observación del IDEAM para su uso en el Paso 3 (Simulación):
    - Determina si corresponde a 'observación de hoy' en hora de Colombia (America/Bogota).
    - Lista las variables disponibles con sus unidades y las faltantes.
    - Reutiliza una clasificación existente solo si tiene procedencia comprobable (regla_clasificacion),
      o aplica la regla documentada del proyecto sobre los valores observados.
    - Si faltan datos o no es clasificable, explica exactamente qué falta sin cambiar de modo automáticamente.
    """
    if observacion is None:
        return {
            "observacion": None,
            "disponible": False,
            "utilizable": False,
            "es_de_hoy": False,
            "fecha_medicion_local": None,
            "etiqueta_fecha": "",
            "periodo_display": "",
            "variables_disponibles": [],
            "variables_faltantes_nombres": [],
            "escenario_aplicado": None,
            "escenario_aplicado_label": None,
            "regla_clasificacion": "",
            "motivo_no_utilizable": (
                "No hay ninguna observación del IDEAM importada por CSV para esta planta. "
                "Puedes importar un archivo CSV en «Parámetros & Clima» o cambiar al modo predefinido."
            ),
        }

    ref_utc = ahora_utc or timezone.now()
    hoy_colombia = ref_utc.astimezone(TZ_COLOMBIA).date()

    fecha_local = (
        observacion.fecha_medicion.astimezone(TZ_COLOMBIA)
        if observacion.fecha_medicion is not None
        else None
    )
    es_de_hoy = bool(fecha_local and fecha_local.date() == hoy_colombia)

    if fecha_local is None:
        etiqueta_fecha = "Fecha de medición no registrada"
    elif es_de_hoy:
        etiqueta_fecha = f"Observación de hoy ({fecha_local:%d/%m/%Y %H:%M} COT)"
    else:
        etiqueta_fecha = f"Observación del {fecha_local:%d/%m/%Y %H:%M} COT (anterior a hoy)"

    periodo_display = observacion.periodo_referencia or (
        f"{fecha_local:%d/%m/%Y %H:%M} COT" if fecha_local else "Sin periodo registrado"
    )

    variables_disponibles: List[Dict[str, Any]] = []
    variables_faltantes_nombres: List[str] = []

    if observacion.temperatura_media_c is not None:
        variables_disponibles.append(
            {"codigo": "temperatura_c", "nombre": "Temperatura media", "valor": observacion.temperatura_media_c, "unidad": "°C"}
        )
    else:
        variables_faltantes_nombres.append(ETIQUETAS_VARIABLES["temperatura_c"])

    if observacion.humedad_relativa_pct is not None:
        variables_disponibles.append(
            {"codigo": "humedad_relativa_pct", "nombre": "Humedad relativa media", "valor": observacion.humedad_relativa_pct, "unidad": "%"}
        )
    else:
        variables_faltantes_nombres.append(ETIQUETAS_VARIABLES["humedad_relativa_pct"])

    if observacion.precipitacion_mm is not None:
        variables_disponibles.append(
            {"codigo": "precipitacion_mm", "nombre": "Precipitación acumulada", "valor": observacion.precipitacion_mm, "unidad": "mm"}
        )
    else:
        variables_faltantes_nombres.append(ETIQUETAS_VARIABLES["precipitacion_mm"])

    # Determinar escenario aplicable:
    # 1) Si ya existe una clasificación con procedencia comprobable (regla_clasificacion explícita), reutilizarla.
    # 2) De lo contrario, aplicar la regla documentada del proyecto sobre las variables observadas.
    escenario_aplicado: Optional[str] = None
    regla_usada = ""
    motivo_no_utilizable = ""

    if not variables_disponibles:
        motivo_no_utilizable = (
            "La observación del IDEAM no contiene valores numéricos utilizables (faltan Temperatura, "
            "Humedad relativa y Precipitación). Importa un CSV completo o cambia al modo predefinido."
        )
    elif fecha_local is None:
        motivo_no_utilizable = (
            "La observación del IDEAM no tiene fecha de medición registrada, por lo que no se puede verificar "
            "su vigencia. Importa un CSV con fecha/hora válida o cambia al modo predefinido."
        )
    elif observacion.escenario in (EscenarioClimaTipo.FAVORABLE, EscenarioClimaTipo.LLUVIOSO) and observacion.regla_clasificacion:
        escenario_aplicado = observacion.escenario
        regla_usada = observacion.regla_clasificacion
    else:
        clasif = clasificar_por_regla_proyecto(
            precipitacion_mm=observacion.precipitacion_mm,
            humedad_relativa_pct=observacion.humedad_relativa_pct,
        )
        if clasif.clasificable and clasif.escenario:
            escenario_aplicado = clasif.escenario
            regla_usada = clasif.regla_aplicada
        else:
            motivo_no_utilizable = clasif.motivo_no_clasificable

    utilizable = escenario_aplicado in (EscenarioClimaTipo.FAVORABLE, EscenarioClimaTipo.LLUVIOSO)
    escenario_label = (
        dict(EscenarioClimaTipo.choices).get(escenario_aplicado)
        if escenario_aplicado
        else None
    )

    factor_climatico: Optional[Decimal] = None
    variacion_pct: Optional[Decimal] = None
    if utilizable and escenario_aplicado:
        factor_climatico = calcular_factor_climatico_continuo(
            EscenarioClimatico(
                escenario=escenario_aplicado,
                fuente=observacion.get_origen_display(),
                estacion=observacion.estacion,
                temperatura_c=observacion.temperatura_media_c,
                humedad_relativa_pct=observacion.humedad_relativa_pct,
                precipitacion_mm=observacion.precipitacion_mm,
                aplicar_ajuste_continuo=True,
            )
        )
        variacion_pct = ((factor_climatico - Decimal("1")) * Decimal("100")).quantize(Decimal("0.1"))

    return {
        "observacion": observacion,
        "disponible": True,
        "utilizable": utilizable,
        "es_de_hoy": es_de_hoy,
        "fecha_medicion_local": fecha_local,
        "etiqueta_fecha": etiqueta_fecha,
        "periodo_display": periodo_display,
        "variables_disponibles": variables_disponibles,
        "variables_faltantes_nombres": variables_faltantes_nombres,
        "escenario_aplicado": escenario_aplicado,
        "escenario_aplicado_label": escenario_label,
        "regla_clasificacion": regla_usada,
        "factor_climatico": factor_climatico,
        "variacion_pct": variacion_pct,
        "motivo_no_utilizable": motivo_no_utilizable,
    }
