"""Cálculo de costos directos en COP distinguiendo 0 (inaplicable) de None (indeterminado)."""
from decimal import Decimal
from typing import List, Optional
from .tipos import DesgloseCosto, TarifasVigentes

CERO = Decimal("0")


def calcular_costos_metodo(
    *,
    energia_electrica_kwh: Optional[Decimal],
    requiere_potencia_electrica: bool,
    consumo_combustible: Optional[Decimal],
    usa_combustible: bool,
    horas_atencion_trabajo: Decimal,
    otros_costos_cop: Decimal,
    tarifas: TarifasVigentes,
) -> DesgloseCosto:
    """
    Calcula el costo total directo en COP:
    Costo total directo = electricidad + combustible aplicable + horas efectivas de trabajo * costo laboral/h + otros costos.
    Si un método carece de potencia o tarifa requerida, su costo aparece como indeterminado (None)
    y se marca es_comparable=False para suprimir la comparación de costo total (RF-07).
    """
    limitaciones: List[str] = []
    es_comparable = True

    # 1. Electricidad
    if not requiere_potencia_electrica:
        costo_electricidad: Optional[Decimal] = CERO
    else:
        if energia_electrica_kwh is None:
            costo_electricidad = None
            es_comparable = False
            limitaciones.append("El equipo carece de potencia eléctrica registrada; costo eléctrico indeterminado.")
        elif tarifas.tarifa_electrica_cop_kwh is None:
            costo_electricidad = None
            es_comparable = False
            limitaciones.append("No hay tarifa eléctrica vigente configurada; costo eléctrico indeterminado.")
        else:
            costo_electricidad = energia_electrica_kwh * tarifas.tarifa_electrica_cop_kwh

    # 2. Combustible
    if not usa_combustible:
        costo_combustible: Optional[Decimal] = CERO
    else:
        if consumo_combustible is None:
            costo_combustible = None
            es_comparable = False
            limitaciones.append("El secador usa combustible pero carece de tasa de consumo por hora.")
        elif tarifas.precio_combustible_cop_unidad is None:
            costo_combustible = None
            es_comparable = False
            limitaciones.append("El secador usa combustible pero carece de precio por unidad vigente.")
        else:
            costo_combustible = consumo_combustible * tarifas.precio_combustible_cop_unidad

    # 3. Mano de obra
    if tarifas.costo_laboral_cop_h is None:
        costo_mano_obra: Optional[Decimal] = None
        es_comparable = False
        limitaciones.append("No hay tarifa laboral vigente configurada.")
    else:
        costo_mano_obra = horas_atencion_trabajo * tarifas.costo_laboral_cop_h

    # Total
    if es_comparable and costo_electricidad is not None and costo_combustible is not None and costo_mano_obra is not None:
        costo_total: Optional[Decimal] = (
            costo_electricidad + costo_combustible + costo_mano_obra + otros_costos_cop
        )
    else:
        costo_total = None

    return DesgloseCosto(
        costo_electricidad_cop=costo_electricidad,
        costo_combustible_cop=costo_combustible,
        costo_mano_obra_cop=costo_mano_obra,
        otros_costos_cop=otros_costos_cop,
        costo_total_cop=costo_total,
        es_comparable=es_comparable,
        limitaciones=limitaciones,
    )
