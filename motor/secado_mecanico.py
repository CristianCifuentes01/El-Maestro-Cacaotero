"""Simulación de secado mecánico por tandas, potencia (kW), combustible y horas activas."""
from decimal import Decimal, ROUND_CEILING
from typing import List, Optional
from .costos import calcular_costos_metodo
from .tipos import (
    ConfiguracionSecador,
    ResultadoBalance,
    ResultadoMetodo,
    TarifasVigentes,
)

CERO = Decimal("0")
HORAS_POR_DIA = Decimal("24")


def _techo_entero(valor: Decimal) -> int:
    if valor <= CERO:
        return 0
    return int(valor.to_integral_value(rounding=ROUND_CEILING))


def simular_secado_mecanico(
    balance: ResultadoBalance,
    secador: ConfiguracionSecador,
    tarifas: TarifasVigentes,
) -> ResultadoMetodo:
    """
    Simula el secado mecánico:
    - En cada tanda, horas activas = agua por retirar en la tanda / tasa efectiva (kg de agua/h).
    - Si la carga supera la capacidad, dividirla en tandas secuenciales y sumar tiempos de operación y preparación.
    - Energía eléctrica (kWh) = suma de potencia media (kW) * horas de uso de cada equipo.
    - Si carece de potencia, su costo eléctrico aparece como indeterminado y se suprime comparación de costo total.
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
            metodo="mecanico",
            disponible=True,
            motivo_indisponibilidad="",
            tandas=0,
            tasa_efectiva=CERO,
            unidad_tasa="kg de agua/h",
            duracion_horas_activas=CERO,
            jornadas_equivalentes=CERO,
            dias_calendario=0,
            horas_atencion_trabajo=CERO,
            energia_electrica_kwh=CERO,
            consumo_combustible=CERO,
            costos=costos,
        )

    # Validar rango calibrado de carga
    if balance.masa_inicial_kg < secador.carga_min_kg:
        costos_nd = calcular_costos_metodo(
            energia_electrica_kwh=None,
            requiere_potencia_electrica=True,
            consumo_combustible=None,
            usa_combustible=secador.usa_combustible,
            horas_atencion_trabajo=CERO,
            otros_costos_cop=CERO,
            tarifas=tarifas,
        )
        return ResultadoMetodo(
            metodo="mecanico",
            disponible=False,
            motivo_indisponibilidad=(
                f"Carga ({balance.masa_inicial_kg} kg) inferior al mínimo calibrado del secador ({secador.carga_min_kg} kg)."
            ),
            tandas=0,
            tasa_efectiva=CERO,
            unidad_tasa="kg de agua/h",
            duracion_horas_activas=CERO,
            jornadas_equivalentes=CERO,
            dias_calendario=0,
            horas_atencion_trabajo=CERO,
            energia_electrica_kwh=None,
            consumo_combustible=None,
            costos=costos_nd,
            advertencias=["Estimación no disponible: carga parcial fuera del rango calibrado."],
        )

    tasa_efectiva = secador.tasa_remocion_kg_h * secador.factor_ambiental
    if tasa_efectiva <= CERO:
        costos_nd = calcular_costos_metodo(
            energia_electrica_kwh=None,
            requiere_potencia_electrica=True,
            consumo_combustible=None,
            usa_combustible=secador.usa_combustible,
            horas_atencion_trabajo=CERO,
            otros_costos_cop=CERO,
            tarifas=tarifas,
        )
        return ResultadoMetodo(
            metodo="mecanico",
            disponible=False,
            motivo_indisponibilidad="La tasa efectiva de secado mecánico es cero o nula.",
            tandas=0,
            tasa_efectiva=CERO,
            unidad_tasa="kg de agua/h",
            duracion_horas_activas=CERO,
            jornadas_equivalentes=CERO,
            dias_calendario=0,
            horas_atencion_trabajo=CERO,
            energia_electrica_kwh=None,
            consumo_combustible=None,
            costos=costos_nd,
            advertencias=["Tasa de remoción mecánica igual a cero."],
        )

    if secador.incertidumbre_declarada:
        advertencias.append(f"Incertidumbre declarada: {secador.incertidumbre_declarada}.")

    if secador.capacidad_max_kg <= CERO:
        tandas = 1
    else:
        tandas = _techo_entero(balance.masa_inicial_kg / secador.capacidad_max_kg)

    if tandas > 1:
        advertencias.append(
            f"La carga ({balance.masa_inicial_kg} kg) supera la capacidad del secador ({secador.capacidad_max_kg} kg); "
            f"se divide en {tandas} tandas secuenciales."
        )

    agua_por_tanda = balance.agua_por_retirar_kg / Decimal(tandas)
    horas_activas_por_tanda = agua_por_tanda / tasa_efectiva
    horas_activas_total = horas_activas_por_tanda * Decimal(tandas)
    horas_preparacion_total = secador.horas_preparacion_por_tanda * Decimal(tandas)
    duracion_total_h = horas_activas_total + horas_preparacion_total

    # Energía eléctrica (kWh) = potencia (kW) * horas activas de uso
    if secador.potencia_kw is None:
        energia_kwh: Optional[Decimal] = None
        advertencias.append("El equipo mecánico no tiene potencia (kW) registrada; energía y costo eléctrico indeterminados.")
    else:
        energia_kwh = secador.potencia_kw * horas_activas_total

    # Combustible si aplica
    if secador.usa_combustible:
        if secador.consumo_combustible_por_h is not None:
            consumo_combustible: Optional[Decimal] = secador.consumo_combustible_por_h * horas_activas_total
        else:
            consumo_combustible = None
    else:
        consumo_combustible = CERO

    horas_atencion = (secador.horas_trabajo_fijas * Decimal(tandas)) + horas_preparacion_total
    dias_calendario = _techo_entero(duracion_total_h / HORAS_POR_DIA)
    jornadas_equivalentes = duracion_total_h / Decimal("8")

    costos = calcular_costos_metodo(
        energia_electrica_kwh=energia_kwh,
        requiere_potencia_electrica=True,
        consumo_combustible=consumo_combustible,
        usa_combustible=secador.usa_combustible,
        horas_atencion_trabajo=horas_atencion,
        otros_costos_cop=tarifas.otros_costos_mecanico_cop,
        tarifas=tarifas,
    )

    return ResultadoMetodo(
        metodo="mecanico",
        disponible=True,
        motivo_indisponibilidad="",
        tandas=tandas,
        tasa_efectiva=tasa_efectiva,
        unidad_tasa="kg de agua/h",
        duracion_horas_activas=duracion_total_h,
        jornadas_equivalentes=jornadas_equivalentes,
        dias_calendario=dias_calendario,
        horas_atencion_trabajo=horas_atencion,
        energia_electrica_kwh=energia_kwh,
        consumo_combustible=consumo_combustible,
        costos=costos,
        advertencias=advertencias,
    )
