"""Dataclasses de entrada y salida del motor (cero imports de Django, solo Decimal)."""
from dataclasses import dataclass, field
from decimal import Decimal
from typing import List, Optional


@dataclass(frozen=True)
class EntradaBalance:
    """Datos de entrada para el balance de materia."""
    masa_inicial_kg: Decimal
    humedad_inicial_pct: Decimal
    umbral_recepcion_pct: Decimal
    humedad_objetivo_pct: Decimal


@dataclass(frozen=True)
class ResultadoBalance:
    """Resultado del balance de conservación de materia seca."""
    masa_inicial_kg: Decimal
    humedad_inicial_fraccion: Decimal
    humedad_objetivo_fraccion: Decimal
    umbral_recepcion_fraccion: Decimal
    requiere_secado: bool
    materia_seca_kg: Decimal
    masa_final_kg: Decimal
    agua_por_retirar_kg: Decimal


@dataclass(frozen=True)
class ConfiguracionPatio:
    """Configuración del patio de secado solar."""
    nombre: str
    capacidad_max_kg: Decimal
    superficie_m2: Decimal
    carga_min_kg: Decimal
    tasa_favorable_kg_jornada: Decimal
    tasa_lluvioso_kg_jornada: Decimal
    horas_trabajo_por_jornada: Decimal
    horas_preparacion_por_tanda: Decimal = Decimal("0")


@dataclass(frozen=True)
class ConfiguracionSecador:
    """Configuración del secador mecánico."""
    nombre: str
    capacidad_max_kg: Decimal
    carga_min_kg: Decimal
    tasa_remocion_kg_h: Decimal
    potencia_kw: Optional[Decimal]
    horas_trabajo_fijas: Decimal
    horas_preparacion_por_tanda: Decimal = Decimal("0")
    usa_combustible: bool = False
    consumo_combustible_por_h: Optional[Decimal] = None
    unidad_combustible: str = ""
    factor_ambiental: Decimal = Decimal("1.0")
    incertidumbre_declarada: str = "Tasa nominal identificada de equipo"


@dataclass(frozen=True)
class EscenarioClimatico:
    """Condiciones climáticas aplicables a la simulación."""
    escenario: str  # 'favorable' o 'lluvioso'
    fuente: str
    estacion: str
    temperatura_c: Optional[Decimal] = None
    humedad_relativa_pct: Optional[Decimal] = None
    precipitacion_mm: Optional[Decimal] = None
    aplicar_ajuste_continuo: bool = False
    jornadas_disponibles: Optional[List[str]] = None  # Lista opcional de estados por día ('favorable', 'lluvioso', 'sin_exposicion')


@dataclass(frozen=True)
class TarifasVigentes:
    """Tarifas aplicables en COP para el cálculo de costos directos."""
    tarifa_electrica_cop_kwh: Optional[Decimal]
    costo_laboral_cop_h: Optional[Decimal]
    precio_combustible_cop_unidad: Optional[Decimal] = None
    otros_costos_sol_cop: Decimal = Decimal("0")
    otros_costos_mecanico_cop: Decimal = Decimal("0")


@dataclass(frozen=True)
class DesgloseCosto:
    """Partidas de costo directo en COP (distingue 0 de None/indeterminado)."""
    costo_electricidad_cop: Optional[Decimal]
    costo_combustible_cop: Optional[Decimal]
    costo_mano_obra_cop: Optional[Decimal]
    otros_costos_cop: Decimal
    costo_total_cop: Optional[Decimal]
    es_comparable: bool
    limitaciones: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class ResultadoMetodo:
    """Resultado completo de un método de secado ('sol' o 'mecanico')."""
    metodo: str
    disponible: bool
    motivo_indisponibilidad: str
    tandas: int
    tasa_efectiva: Decimal
    unidad_tasa: str
    duracion_horas_activas: Decimal
    jornadas_equivalentes: Decimal
    dias_calendario: int
    horas_atencion_trabajo: Decimal
    energia_electrica_kwh: Optional[Decimal]
    consumo_combustible: Optional[Decimal]
    costos: DesgloseCosto
    advertencias: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class ComparacionSimulacion:
    """Resultado consolidado de la simulación comparativa."""
    motor_version: str
    balance: ResultadoBalance
    sol: ResultadoMetodo
    mecanico: ResultadoMetodo
    alternativa_mas_rapida: Optional[str]
    alternativa_mas_economica: Optional[str]
    ahorro_economico_cop: Optional[Decimal]
    comparacion_costo_posible: bool
    advertencias_globales: List[str] = field(default_factory=list)
