"""
Prueba de integración RF-04 y RF-05:
- Versionar parámetros, tarifas, vigencias y procedencia.
- Una modificación genera una versión nueva (version + 1).
- Una simulación anterior conserva su tarifa y parámetros originales.
- Importación CSV IDEAM detecta variables faltantes y rechaza duplicados conflictivos.
"""
from decimal import Decimal
import pytest
from django.core.exceptions import ValidationError
from apps.acceso.models import Planta, RolUsuario, Usuario
from apps.configuracion.adaptadores.ideam_csv import validar_y_procesar_csv_ideam
from apps.configuracion.models import (
    EquipoSecado,
    InstantaneaClima,
    Tarifa,
    TipoEquipo,
    VersionParametros,
)
from apps.configuracion.services import (
    publicar_nueva_version_parametros,
    publicar_nueva_version_tarifa,
)
from apps.decisiones.services import ejecutar_simulacion
from apps.recepcion.services import registrar_fraccion_y_evaluar_umbral


@pytest.mark.django_db
def test_nueva_tarifa_no_altera_simulacion_historica():
    planta = Planta.objects.create(codigo="TUM-V", nombre="Planta Tumaco")
    admin = Usuario.objects.create_user(
        username="admin_v",
        password="pass1234",
        planta=planta,
        rol=RolUsuario.ADMINISTRADOR,
    )

    v_param1 = publicar_nueva_version_parametros(
        planta=planta,
        actor=admin,
        umbral_recepcion_pct=Decimal("8.00"),
        humedad_objetivo_pct=Decimal("7.50"),
        fuente="NTC 1252 v1",
    )
    tarifa_v1 = publicar_nueva_version_tarifa(
        planta=planta,
        actor=admin,
        tarifa_electrica_cop_kwh=Decimal("800.00"),
        costo_laboral_cop_h=Decimal("10000.00"),
        fuente="Factura v1",
    )
    patio = EquipoSecado.objects.create(
        planta=planta,
        codigo="PAT-1",
        nombre="Patio 1",
        tipo=TipoEquipo.PATIO_SOL,
        tasa_sol_favorable_kg_jornada=Decimal("2.5"),
        tasa_sol_lluvioso_kg_jornada=Decimal("1.25"),
        horas_trabajo_por_jornada=Decimal("1.0"),
    )
    secador = EquipoSecado.objects.create(
        planta=planta,
        codigo="SEC-1",
        nombre="Secador 1",
        tipo=TipoEquipo.SECADOR_MECANICO,
        tasa_mecanico_kg_h=Decimal("1.0"),
        potencia_kw=Decimal("3.0"),
        horas_atencion_fijas=Decimal("1.0"),
    )
    clima = InstantaneaClima.objects.create(
        planta=planta,
        estacion="Tumaco",
        escenario="favorable",
    )

    fraccion = registrar_fraccion_y_evaluar_umbral(
        planta=planta,
        actor=admin,
        codigo_lote="LOT-HIST-001",
        masa_evaluada_kg=Decimal("100.0"),
        humedad_inicial_pct=Decimal("12.0"),
    )
    sim_historica = ejecutar_simulacion(
        fraccion=fraccion,
        planta=planta,
        actor=admin,
        equipo_patio=patio,
        equipo_secador=secador,
        escenario_climatico="favorable",
        clima_base=clima,
    )
    costo_sol_original = sim_historica.resultado_sol.costo_total_cop
    costo_mec_original = sim_historica.resultado_mecanico.costo_total_cop

    assert sim_historica.tarifa.version == 1
    assert costo_sol_original == Decimal("20000.00")
    assert round(costo_mec_original) == 21676

    # Publicamos una nueva tarifa v2 mucho más alta
    tarifa_v2 = publicar_nueva_version_tarifa(
        planta=planta,
        actor=admin,
        tarifa_electrica_cop_kwh=Decimal("1500.00"),
        costo_laboral_cop_h=Decimal("25000.00"),
        fuente="Factura v2 actualizada",
    )
    assert tarifa_v2.version == 2
    assert Tarifa.objects.filter(planta=planta).count() == 2

    # La simulación histórica sigue referenciando la tarifa v1 y conserva sus valores originales
    sim_historica.refresh_from_db()
    assert sim_historica.tarifa.version == 1
    assert sim_historica.tarifa.tarifa_electrica_cop_kwh == Decimal("800.00")
    assert sim_historica.resultado_sol.costo_total_cop == Decimal("20000.00")

    # Validar restricción 0 < Hf <= U < 100 al intentar activar umbral 7.0% con objetivo 7.5%
    with pytest.raises(ValidationError):
        publicar_nueva_version_parametros(
            planta=planta,
            actor=admin,
            umbral_recepcion_pct=Decimal("7.00"),
            humedad_objetivo_pct=Decimal("7.50"),
            fuente="Intento inválido",
        )
    assert VersionParametros.objects.filter(planta=planta, vigente=True).first().id == v_param1.id


def test_csv_ideam_variables_faltantes_y_duplicados_conflictivos():
    # CSV con variable faltante (precipitacion_mm vacía)
    csv_incompleto = (
        "estacion,fecha_hora,temperatura_c,humedad_relativa_pct,precipitacion_mm\n"
        "TUMACO,2026-11-30T08:00,28.5,80.0,\n"
    )
    res_inc = validar_y_procesar_csv_ideam(csv_incompleto)
    assert res_inc.valido is True
    assert res_inc.registro_incompleto is True
    assert "precipitacion_mm" in res_inc.variables_faltantes

    # CSV con duplicado conflictivo en la misma fecha_hora
    csv_conflictivo = (
        "estacion,fecha_hora,temperatura_c,humedad_relativa_pct,precipitacion_mm\n"
        "TUMACO,2026-11-30T08:00,28.5,80.0,0.0\n"
        "TUMACO,2026-11-30T08:00,31.0,65.0,5.0\n"
    )
    res_conf = validar_y_procesar_csv_ideam(csv_conflictivo)
    assert res_conf.valido is False
    assert any("duplicado conflictivo" in e for e in res_conf.errores)
