"""
Pruebas del motor Python puro (Sección 4: Ejemplo verificable 100 kg sol vs lluvia,
tandas múltiples, falta de potencia RF-07 y validación de umbral/objetivo).
"""
from decimal import Decimal
import pytest
from motor import (
    MOTOR_VERSION,
    ConfiguracionPatio,
    ConfiguracionSecador,
    EntradaBalance,
    EscenarioClimatico,
    TarifasVigentes,
    calcular_balance,
    ejecutar_simulacion_completa,
)


def _equipos_y_tarifas_base():
    patio = ConfiguracionPatio(
        nombre="Patio Solar Tumaco",
        capacidad_max_kg=Decimal("450"),
        superficie_m2=Decimal("45"),
        carga_min_kg=Decimal("10"),
        tasa_favorable_kg_jornada=Decimal("2.5"),
        tasa_lluvioso_kg_jornada=Decimal("1.25"),
        horas_trabajo_por_jornada=Decimal("1"),
    )
    secador = ConfiguracionSecador(
        nombre="Secador Mecánico Eléctrico",
        capacidad_max_kg=Decimal("300"),
        carga_min_kg=Decimal("10"),
        tasa_remocion_kg_h=Decimal("1.0"),
        potencia_kw=Decimal("3.0"),
        horas_trabajo_fijas=Decimal("1.0"),
    )
    tarifas = TarifasVigentes(
        tarifa_electrica_cop_kwh=Decimal("800"),
        costo_laboral_cop_h=Decimal("10000"),
    )
    return patio, secador, tarifas


def test_caso_verificable_100kg_sol_favorable():
    """
    Valida exactamente los números de la Sección 4 con escenario Sol Favorable:
    - Mi = 100 kg, Hi = 12 %, U = 8 %, Hf = 7,5 %
    - Materia seca = 88 kg
    - Masa final estimada ≈ 95,1351 kg
    - Agua por retirar W ≈ 4,8649 kg
    - Sol favorable (2,5 kg/jornada): 1,946 jornadas eq., finaliza en la 2ª jornada, 0 kWh, 2 h trabajo = 20.000 COP.
    - Mecánico eléctrico (1 kg/h, 3 kW): 4,865 h operación continua, ≈ 14,595 kWh, 1 h atención = ≈ 21.676 COP.
    - Preferencia económica: Sol es más económico (20.000 < 21.676); Mecánico termina antes.
    """
    patio, secador, tarifas = _equipos_y_tarifas_base()
    entrada = EntradaBalance(
        masa_inicial_kg=Decimal("100"),
        humedad_inicial_pct=Decimal("12"),
        umbral_recepcion_pct=Decimal("8"),
        humedad_objetivo_pct=Decimal("7.5"),
    )
    clima_favorable = EscenarioClimatico(
        escenario="favorable",
        fuente="IDEAM",
        estacion="Tumaco",
    )

    res = ejecutar_simulacion_completa(
        entrada_balance=entrada,
        patio=patio,
        secador=secador,
        clima=clima_favorable,
        tarifas=tarifas,
    )

    assert res.motor_version == MOTOR_VERSION
    assert res.balance.requiere_secado is True
    assert res.balance.materia_seca_kg == Decimal("88.00")
    assert res.balance.masa_final_kg.quantize(Decimal("0.0001")) == Decimal("95.1351")
    assert res.balance.agua_por_retirar_kg.quantize(Decimal("0.0001")) == Decimal("4.8649")

    # Sol favorable
    assert res.sol.jornadas_equivalentes.quantize(Decimal("0.001")) == Decimal("1.946")
    assert res.sol.dias_calendario == 2
    assert res.sol.energia_electrica_kwh == Decimal("0")
    assert res.sol.horas_atencion_trabajo == Decimal("2")
    assert res.sol.costos.costo_total_cop.quantize(Decimal("1")) == Decimal("20000")

    # Mecánico eléctrico
    assert res.mecanico.duracion_horas_activas.quantize(Decimal("0.001")) == Decimal("4.865")
    assert res.mecanico.energia_electrica_kwh.quantize(Decimal("0.001")) == Decimal("14.595")
    assert res.mecanico.horas_atencion_trabajo == Decimal("1")
    assert res.mecanico.costos.costo_total_cop.quantize(Decimal("1")) == Decimal("21676")

    # Comparación
    assert res.comparacion_costo_posible is True
    assert res.alternativa_mas_economica == "sol"
    assert res.alternativa_mas_rapida == "mecanico"


def test_caso_verificable_100kg_escenario_lluvioso_cambia_preferencia():
    """
    Valida el escenario lluvioso ilustrativo de la Sección 4 (1,25 kg de agua/jornada):
    - El sol requiere 3,892 jornadas equivalentes y 4 jornadas iniciadas.
    - Con la misma regla laboral cuesta 40.000 COP.
    - Cambia la preferencia económica a favor del secador mecánico (21.676 COP < 40.000 COP).
    """
    patio, secador, tarifas = _equipos_y_tarifas_base()
    entrada = EntradaBalance(
        masa_inicial_kg=Decimal("100"),
        humedad_inicial_pct=Decimal("12"),
        umbral_recepcion_pct=Decimal("8"),
        humedad_objetivo_pct=Decimal("7.5"),
    )
    clima_lluvioso = EscenarioClimatico(
        escenario="lluvioso",
        fuente="IDEAM",
        estacion="Tumaco",
    )

    res = ejecutar_simulacion_completa(
        entrada_balance=entrada,
        patio=patio,
        secador=secador,
        clima=clima_lluvioso,
        tarifas=tarifas,
    )

    assert res.sol.jornadas_equivalentes.quantize(Decimal("0.001")) == Decimal("3.892")
    assert res.sol.dias_calendario == 4
    assert res.sol.costos.costo_total_cop.quantize(Decimal("1")) == Decimal("40000")
    assert res.alternativa_mas_economica == "mecanico"


def test_rf07_sin_potencia_suprime_comparacion_costo_total():
    """
    RF-07: Si un método carece de potencia, su costo eléctrico aparece como indeterminado (None)
    y se suprime la comparación de costo total.
    """
    patio, _, tarifas = _equipos_y_tarifas_base()
    secador_sin_potencia = ConfiguracionSecador(
        nombre="Secador sin medidor de potencia",
        capacidad_max_kg=Decimal("300"),
        carga_min_kg=Decimal("10"),
        tasa_remocion_kg_h=Decimal("1.0"),
        potencia_kw=None,
        horas_trabajo_fijas=Decimal("1.0"),
    )
    entrada = EntradaBalance(
        masa_inicial_kg=Decimal("100"),
        humedad_inicial_pct=Decimal("12"),
        umbral_recepcion_pct=Decimal("8"),
        humedad_objetivo_pct=Decimal("7.5"),
    )
    clima = EscenarioClimatico(escenario="favorable", fuente="IDEAM", estacion="Tumaco")

    res = ejecutar_simulacion_completa(
        entrada_balance=entrada,
        patio=patio,
        secador=secador_sin_potencia,
        clima=clima,
        tarifas=tarifas,
    )

    assert res.mecanico.costos.costo_electricidad_cop is None
    assert res.mecanico.costos.costo_total_cop is None
    assert res.comparacion_costo_posible is False
    assert res.alternativa_mas_economica is None


def test_igualdad_con_umbral_no_requiere_secado():
    """RF-03: En igualdad con el umbral U, registrar conformidad (requiere_secado=False, agua=0)."""
    balance = calcular_balance(
        EntradaBalance(
            masa_inicial_kg=Decimal("100"),
            humedad_inicial_pct=Decimal("8.0"),
            umbral_recepcion_pct=Decimal("8.0"),
            humedad_objetivo_pct=Decimal("7.5"),
        )
    )
    assert balance.requiere_secado is False
    assert balance.agua_por_retirar_kg == Decimal("0")


def test_validacion_incompatible_objetivo_mayor_a_umbral():
    """Si se adopta un umbral del 7% con objetivo 7.5%, el motor rechaza la configuración."""
    with pytest.raises(ValueError):
        calcular_balance(
            EntradaBalance(
                masa_inicial_kg=Decimal("100"),
                humedad_inicial_pct=Decimal("12"),
                umbral_recepcion_pct=Decimal("7.0"),
                humedad_objetivo_pct=Decimal("7.5"),
            )
        )


def test_ajuste_continuo_ideam_varia_tasa_y_duracion_respecto_a_predefinido():
    """
    El ajuste continuo IDEAM (aplicar_ajuste_continuo=True) modifica la tasa solar según
    temperatura, humedad relativa y precipitación observadas, produciendo resultados distintos
    al escenario predefinido hipotético.
    """
    patio, secador, tarifas = _equipos_y_tarifas_base()
    entrada = EntradaBalance(
        masa_inicial_kg=Decimal("100"),
        humedad_inicial_pct=Decimal("12"),
        umbral_recepcion_pct=Decimal("8"),
        humedad_objetivo_pct=Decimal("7.5"),
    )

    # Predefinido Soleado (sin ajuste continuo) -> 2,50 kg/jornada -> 1,946 jornadas -> 2 días -> $20.000
    res_pred = ejecutar_simulacion_completa(
        entrada_balance=entrada,
        patio=patio,
        secador=secador,
        clima=EscenarioClimatico(
            escenario="favorable",
            fuente="Escenario hipotético",
            estacion="",
            aplicar_ajuste_continuo=False,
        ),
        tarifas=tarifas,
    )

    # IDEAM Tumaco 28,40 °C / 82,00 % HR / 0,00 mm -> factor < 1 -> tasa < 2,50 -> > 2 jornadas -> 3 días -> $30.000
    res_ideam_humedo = ejecutar_simulacion_completa(
        entrada_balance=entrada,
        patio=patio,
        secador=secador,
        clima=EscenarioClimatico(
            escenario="favorable",
            fuente="Observación IDEAM (CSV)",
            estacion="Tumaco",
            temperatura_c=Decimal("28.40"),
            humedad_relativa_pct=Decimal("82.00"),
            precipitacion_mm=Decimal("0.00"),
            aplicar_ajuste_continuo=True,
        ),
        tarifas=tarifas,
    )

    # IDEAM muy soleado y seco 31,00 °C / 70,00 % HR / 0,00 mm -> factor > 1 -> tasa > 2,50 -> menos jornadas
    res_ideam_caluroso = ejecutar_simulacion_completa(
        entrada_balance=entrada,
        patio=patio,
        secador=secador,
        clima=EscenarioClimatico(
            escenario="favorable",
            fuente="Observación IDEAM (CSV)",
            estacion="Tumaco",
            temperatura_c=Decimal("31.00"),
            humedad_relativa_pct=Decimal("70.00"),
            precipitacion_mm=Decimal("0.00"),
            aplicar_ajuste_continuo=True,
        ),
        tarifas=tarifas,
    )

    assert res_ideam_humedo.sol.tasa_efectiva < res_pred.sol.tasa_efectiva < res_ideam_caluroso.sol.tasa_efectiva
    assert res_ideam_humedo.sol.jornadas_equivalentes > res_pred.sol.jornadas_equivalentes > res_ideam_caluroso.sol.jornadas_equivalentes
    assert res_pred.sol.dias_calendario == 2
    assert res_ideam_humedo.sol.dias_calendario == 3
    assert res_ideam_humedo.sol.costos.costo_total_cop == Decimal("30000.00")
