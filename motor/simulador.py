"""Punto de entrada determinista que orquesta el motor de simulación."""
from decimal import Decimal
from typing import List, Optional
from .balance import calcular_balance
from .secado_mecanico import simular_secado_mecanico
from .secado_sol import simular_secado_sol
from .tipos import (
    ComparacionSimulacion,
    ConfiguracionPatio,
    ConfiguracionSecador,
    EntradaBalance,
    EscenarioClimatico,
    TarifasVigentes,
)
from .version import MOTOR_VERSION


def ejecutar_simulacion_completa(
    *,
    entrada_balance: EntradaBalance,
    patio: ConfiguracionPatio,
    secador: ConfiguracionSecador,
    clima: EscenarioClimatico,
    tarifas: TarifasVigentes,
) -> ComparacionSimulacion:
    """
    Orquesta el cálculo de balance de materia seca, secado al sol y secado mecánico,
    determinando qué alternativa termina antes y cuál cuesta menos cuando ambas son comparables.
    """
    balance = calcular_balance(entrada_balance)
    resultado_sol = simular_secado_sol(balance, patio, clima, tarifas)
    resultado_mecanico = simular_secado_mecanico(balance, secador, tarifas)

    advertencias_globales: List[str] = []

    # Determinar cuál termina antes
    alternativa_mas_rapida: Optional[str] = None
    if resultado_sol.disponible and resultado_mecanico.disponible:
        if resultado_mecanico.duracion_horas_activas < resultado_sol.duracion_horas_activas:
            alternativa_mas_rapida = "mecanico"
        elif resultado_sol.duracion_horas_activas < resultado_mecanico.duracion_horas_activas:
            alternativa_mas_rapida = "sol"
        else:
            alternativa_mas_rapida = "igual"
    elif resultado_sol.disponible:
        alternativa_mas_rapida = "sol"
    elif resultado_mecanico.disponible:
        alternativa_mas_rapida = "mecanico"

    # Determinar cuál cuesta menos cuando ambas son comparables (RF-07)
    comparacion_costo_posible = (
        resultado_sol.disponible
        and resultado_mecanico.disponible
        and resultado_sol.costos.es_comparable
        and resultado_mecanico.costos.es_comparable
        and resultado_sol.costos.costo_total_cop is not None
        and resultado_mecanico.costos.costo_total_cop is not None
    )

    alternativa_mas_economica: Optional[str] = None
    ahorro_economico_cop: Optional[Decimal] = None

    if comparacion_costo_posible:
        costo_sol = resultado_sol.costos.costo_total_cop
        costo_mec = resultado_mecanico.costos.costo_total_cop
        assert costo_sol is not None and costo_mec is not None
        if costo_sol < costo_mec:
            alternativa_mas_economica = "sol"
            ahorro_economico_cop = costo_mec - costo_sol
        elif costo_mec < costo_sol:
            alternativa_mas_economica = "mecanico"
            ahorro_economico_cop = costo_sol - costo_mec
        else:
            alternativa_mas_economica = "igual"
            ahorro_economico_cop = Decimal("0")
    else:
        advertencias_globales.append(
            "Se suprime la comparación de costo total porque al menos una alternativa tiene costos indeterminados o no está disponible."
        )
        for lim in resultado_sol.costos.limitaciones + resultado_mecanico.costos.limitaciones:
            if lim not in advertencias_globales:
                advertencias_globales.append(lim)

    return ComparacionSimulacion(
        motor_version=MOTOR_VERSION,
        balance=balance,
        sol=resultado_sol,
        mecanico=resultado_mecanico,
        alternativa_mas_rapida=alternativa_mas_rapida,
        alternativa_mas_economica=alternativa_mas_economica,
        ahorro_economico_cop=ahorro_economico_cop,
        comparacion_costo_posible=comparacion_costo_posible,
        advertencias_globales=advertencias_globales,
    )
