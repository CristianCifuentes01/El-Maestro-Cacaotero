"""Simulación de secado al sol por jornadas, lluvia y días calendario."""
from decimal import Decimal, ROUND_CEILING
from typing import List
from .costos import calcular_costos_metodo
from .tipos import (
    ConfiguracionPatio,
    EscenarioClimatico,
    ResultadoBalance,
    ResultadoMetodo,
    TarifasVigentes,
)

CERO = Decimal("0")
UNO = Decimal("1")
HORAS_POR_JORNADA_SOLAR = Decimal("8")

# Condiciones de referencia de Tumaco por escenario para el ajuste continuo IDEAM
REFERENCIA_CLIMA_TUMACO = {
    "favorable": {
        "temperatura_c": Decimal("29.00"),
        "humedad_relativa_pct": Decimal("78.00"),
        "precipitacion_mm": Decimal("0.00"),
    },
    "lluvioso": {
        "temperatura_c": Decimal("25.80"),
        "humedad_relativa_pct": Decimal("92.00"),
        "precipitacion_mm": Decimal("14.50"),
    },
}

COEF_TEMPERATURA_POR_C = Decimal("0.03")      # +3% por °C sobre referencia
COEF_HUMEDAD_POR_PCT = Decimal("0.015")       # -1,5% por punto porcentual de HR sobre referencia
COEF_PRECIPITACION_POR_MM = Decimal("0.02")   # -2% por mm de lluvia sobre referencia
FACTOR_MIN = Decimal("0.5000")
FACTOR_MAX = Decimal("1.4000")


def calcular_factor_climatico_continuo(clima: EscenarioClimatico) -> Decimal:
    """
    Calcula el factor multiplicativo continuo (Decimal puro) a partir de las variables observadas
    del IDEAM (temperatura, humedad relativa y precipitación) respecto a la referencia de Tumaco.
    Solo se activa cuando clima.aplicar_ajuste_continuo es True; en escenarios predefinidos retorna 1.0000.
    """
    if not clima.aplicar_ajuste_continuo:
        return Decimal("1.0000")

    ref = REFERENCIA_CLIMA_TUMACO.get(clima.escenario, REFERENCIA_CLIMA_TUMACO["favorable"])
    factor = UNO

    if clima.temperatura_c is not None:
        f_temp = UNO + COEF_TEMPERATURA_POR_C * (Decimal(str(clima.temperatura_c)) - ref["temperatura_c"])
        if f_temp < Decimal("0.60"):
            f_temp = Decimal("0.60")
        elif f_temp > Decimal("1.30"):
            f_temp = Decimal("1.30")
        factor *= f_temp

    if clima.humedad_relativa_pct is not None:
        f_hr = UNO - COEF_HUMEDAD_POR_PCT * (Decimal(str(clima.humedad_relativa_pct)) - ref["humedad_relativa_pct"])
        if f_hr < Decimal("0.65"):
            f_hr = Decimal("0.65")
        elif f_hr > Decimal("1.30"):
            f_hr = Decimal("1.30")
        factor *= f_hr

    if clima.precipitacion_mm is not None:
        f_prec = UNO - COEF_PRECIPITACION_POR_MM * (Decimal(str(clima.precipitacion_mm)) - ref["precipitacion_mm"])
        if f_prec < Decimal("0.60"):
            f_prec = Decimal("0.60")
        elif f_prec > Decimal("1.25"):
            f_prec = Decimal("1.25")
        factor *= f_prec

    if factor < FACTOR_MIN:
        factor = FACTOR_MIN
    elif factor > FACTOR_MAX:
        factor = FACTOR_MAX

    return factor.quantize(Decimal("0.0001"))


def _techo_entero(valor: Decimal) -> int:
    if valor <= CERO:
        return 0
    return int(valor.to_integral_value(rounding=ROUND_CEILING))


def simular_secado_sol(
    balance: ResultadoBalance,
    patio: ConfiguracionPatio,
    clima: EscenarioClimatico,
    tarifas: TarifasVigentes,
) -> ResultadoMetodo:
    """
    Simula el secado al sol acumulando remoción jornada a jornada hasta alcanzar W.
    Distingue jornadas equivalentes, días calendario y horas de atención.
    """
    advertencias: List[str] = []

    if not balance.requiere_secado or balance.agua_por_retirar_kg <= CERO:
        costos = calcular_costos_metodo(
            energia_electrica_kwh=CERO,
            requiere_potencia_electrica=False,
            consumo_combustible=CERO,
            usa_combustible=False,
            horas_atencion_trabajo=CERO,
            otros_costos_cop=CERO,
            tarifas=tarifas,
        )
        return ResultadoMetodo(
            metodo="sol",
            disponible=True,
            motivo_indisponibilidad="",
            tandas=0,
            tasa_efectiva=CERO,
            unidad_tasa="kg de agua/jornada",
            duracion_horas_activas=CERO,
            jornadas_equivalentes=CERO,
            dias_calendario=0,
            horas_atencion_trabajo=CERO,
            energia_electrica_kwh=CERO,
            consumo_combustible=CERO,
            costos=costos,
        )

    # Validar rango calibrado de carga
    if balance.masa_inicial_kg < patio.carga_min_kg:
        costos_nd = calcular_costos_metodo(
            energia_electrica_kwh=None,
            requiere_potencia_electrica=True,
            consumo_combustible=CERO,
            usa_combustible=False,
            horas_atencion_trabajo=CERO,
            otros_costos_cop=CERO,
            tarifas=tarifas,
        )
        return ResultadoMetodo(
            metodo="sol",
            disponible=False,
            motivo_indisponibilidad=(
                f"Carga ({balance.masa_inicial_kg} kg) inferior al mínimo calibrado del patio ({patio.carga_min_kg} kg)."
            ),
            tandas=0,
            tasa_efectiva=CERO,
            unidad_tasa="kg de agua/jornada",
            duracion_horas_activas=CERO,
            jornadas_equivalentes=CERO,
            dias_calendario=0,
            horas_atencion_trabajo=CERO,
            energia_electrica_kwh=CERO,
            consumo_combustible=CERO,
            costos=costos_nd,
            advertencias=["Estimación no disponible: carga fuera del rango calibrado."],
        )

    # Tasa base según escenario climático + ajuste continuo si proviene de observación IDEAM
    if clima.escenario == "lluvioso":
        tasa_base = patio.tasa_lluvioso_kg_jornada
        advertencias.append("Escenario lluvioso aplicado: menor tasa de evaporación solar por jornada.")
    else:
        tasa_base = patio.tasa_favorable_kg_jornada

    factor_continuo = calcular_factor_climatico_continuo(clima)
    tasa_efectiva = (tasa_base * factor_continuo).quantize(Decimal("0.0001"))

    # Garantizar monotonicidad física: un día lluvioso ajustado nunca supera el 95% de la tasa soleada nominal
    if clima.escenario == "lluvioso" and patio.tasa_favorable_kg_jornada > CERO:
        techo_lluvioso = (patio.tasa_favorable_kg_jornada * Decimal("0.95")).quantize(Decimal("0.0001"))
        if tasa_efectiva > techo_lluvioso:
            tasa_efectiva = techo_lluvioso

    if clima.aplicar_ajuste_continuo:
        advertencias.append(
            f"Ajuste climático continuo IDEAM aplicado: factor ×{factor_continuo} "
            f"(tasa base {tasa_base} → tasa efectiva {tasa_efectiva} kg de agua/jornada)."
        )

    if tasa_efectiva <= CERO:
        costos_nd = calcular_costos_metodo(
            energia_electrica_kwh=None,
            requiere_potencia_electrica=True,
            consumo_combustible=CERO,
            usa_combustible=False,
            horas_atencion_trabajo=CERO,
            otros_costos_cop=CERO,
            tarifas=tarifas,
        )
        return ResultadoMetodo(
            metodo="sol",
            disponible=False,
            motivo_indisponibilidad="La tasa de secado solar configurada es cero o nula.",
            tandas=0,
            tasa_efectiva=CERO,
            unidad_tasa="kg de agua/jornada",
            duracion_horas_activas=CERO,
            jornadas_equivalentes=CERO,
            dias_calendario=0,
            horas_atencion_trabajo=CERO,
            energia_electrica_kwh=CERO,
            consumo_combustible=CERO,
            costos=costos_nd,
            advertencias=["Tasa de evaporación solar igual a cero."],
        )

    # Dividir en tandas si supera la capacidad del patio
    if patio.capacidad_max_kg <= CERO:
        tandas = 1
    else:
        tandas = _techo_entero(balance.masa_inicial_kg / patio.capacidad_max_kg)
    if tandas > 1:
        advertencias.append(
            f"La carga ({balance.masa_inicial_kg} kg) supera la capacidad del patio ({patio.capacidad_max_kg} kg); "
            f"se divide en {tandas} tandas secuenciales."
        )

    agua_por_tanda = balance.agua_por_retirar_kg / Decimal(tandas)

    # Si hay serie de jornadas explícitas con posibles días sin exposición
    if clima.jornadas_disponibles:
        agua_restante = balance.agua_por_retirar_kg
        dias_calendario = 0
        jornadas_iniciadas = 0
        jornadas_eq = CERO
        for estado_dia in clima.jornadas_disponibles:
            if agua_restante <= CERO:
                break
            dias_calendario += 1
            if estado_dia == "sin_exposicion":
                continue
            tasa_dia = (
                patio.tasa_lluvioso_kg_jornada
                if estado_dia == "lluvioso"
                else patio.tasa_favorable_kg_jornada
            )
            if tasa_dia <= CERO:
                continue
            jornadas_iniciadas += 1
            if agua_restante >= tasa_dia:
                agua_restante -= tasa_dia
                jornadas_eq += UNO
            else:
                fraccion_dia = agua_restante / tasa_dia
                jornadas_eq += fraccion_dia
                agua_restante = CERO
        if agua_restante > CERO:
            # Proyección con escenario declarado al agotar horizonte climático
            advertencias.append(
                "Horizonte climático agotado; se completó con proyección del escenario declarado."
            )
            jornadas_extra = agua_restante / tasa_efectiva
            dias_extra = _techo_entero(jornadas_extra)
            jornadas_eq += jornadas_extra
            dias_calendario += dias_extra
            jornadas_iniciadas += dias_extra
    else:
        jornadas_eq_por_tanda = agua_por_tanda / tasa_efectiva
        dias_por_tanda = _techo_entero(jornadas_eq_por_tanda)
        jornadas_eq = jornadas_eq_por_tanda * Decimal(tandas)
        dias_calendario = dias_por_tanda * tandas
        jornadas_iniciadas = dias_calendario

    horas_activas = jornadas_eq * HORAS_POR_JORNADA_SOLAR
    horas_preparacion_total = patio.horas_preparacion_por_tanda * Decimal(tandas)
    horas_atencion = (Decimal(jornadas_iniciadas) * patio.horas_trabajo_por_jornada) + horas_preparacion_total

    costos = calcular_costos_metodo(
        energia_electrica_kwh=CERO,
        requiere_potencia_electrica=False,
        consumo_combustible=CERO,
        usa_combustible=False,
        horas_atencion_trabajo=horas_atencion,
        otros_costos_cop=tarifas.otros_costos_sol_cop,
        tarifas=tarifas,
    )

    return ResultadoMetodo(
        metodo="sol",
        disponible=True,
        motivo_indisponibilidad="",
        tandas=tandas,
        tasa_efectiva=tasa_efectiva,
        unidad_tasa="kg de agua/jornada",
        duracion_horas_activas=horas_activas,
        jornadas_equivalentes=jornadas_eq,
        dias_calendario=dias_calendario,
        horas_atencion_trabajo=horas_atencion,
        energia_electrica_kwh=CERO,
        consumo_combustible=CERO,
        costos=costos,
        advertencias=advertencias,
    )
