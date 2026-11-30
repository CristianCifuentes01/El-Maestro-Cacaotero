"""Adaptador para construir escenarios climáticos manuales declarados por el operador (RF-05)."""
from decimal import Decimal
from typing import List, Optional


def construir_datos_escenario_manual(
    *,
    escenario: str,
    estacion: str,
    fundamento: str,
    temperatura_c: Optional[Decimal] = None,
    humedad_relativa_pct: Optional[Decimal] = None,
    precipitacion_mm: Optional[Decimal] = None,
) -> dict:
    """
    Normaliza un escenario manual declarado e identifica si alguna variable meteorológica quedó sin informar.
    """
    if escenario not in ("favorable", "lluvioso"):
        raise ValueError("El escenario climático manual debe ser 'favorable' o 'lluvioso'.")
    if not fundamento or not fundamento.strip():
        raise ValueError("Debe registrar el fundamento técnico al declarar un escenario climático manual.")

    faltantes: List[str] = []
    if temperatura_c is None:
        faltantes.append("temperatura_c")
    if humedad_relativa_pct is None:
        faltantes.append("humedad_relativa_pct")
    if precipitacion_mm is None:
        faltantes.append("precipitacion_mm")

    radiacion_def = Decimal("4.80") if escenario == "favorable" else Decimal("2.40")

    return {
        "origen": "MANUAL",
        "estacion": estacion.strip() or "Declaración Operativa Planta Tumaco",
        "escenario": escenario,
        "temperatura_media_c": temperatura_c,
        "humedad_relativa_pct": humedad_relativa_pct,
        "precipitacion_mm": precipitacion_mm,
        "radiacion_kwh_m2": radiacion_def,
        "registro_incompleto": bool(faltantes),
        "variables_faltantes": faltantes,
        "fundamento_operador": fundamento.strip(),
    }
