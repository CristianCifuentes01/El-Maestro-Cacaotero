"""
Prueba de integración RF-08 y RF-09:
- Doble clic con misma clave de idempotencia produce un único registro.
- Conflicto entre dos operadores sobre la misma fracción retorna 409 Conflict y muestra la decisión vigente.
- Una rectificación crea una decisión nueva con motivo obligatorio y vínculo a la anterior, dejando solo una vigente.
"""
from decimal import Decimal
import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from apps.acceso.models import Planta, RolUsuario, Usuario
from apps.configuracion.models import EquipoSecado, InstantaneaClima, TipoEquipo
from apps.decisiones.models import Decision
from apps.decisiones.services import (
    ConflictoConcurrenciaError,
    confirmar_o_rectificar_decision,
    ejecutar_simulacion,
)
from apps.recepcion.services import registrar_fraccion_y_evaluar_umbral


@pytest.mark.django_db
def test_doble_clic_idempotencia_y_conflicto_409_y_rectificacion(client):
    planta = Planta.objects.create(codigo="TUM-C", nombre="Planta Tumaco")
    op1 = Usuario.objects.create_user(username="op1", password="p", planta=planta, rol=RolUsuario.OPERADOR)
    op2 = Usuario.objects.create_user(username="op2", password="p", planta=planta, rol=RolUsuario.OPERADOR)

    patio = EquipoSecado.objects.create(
        planta=planta,
        codigo="P1",
        nombre="Patio Solar",
        tipo=TipoEquipo.PATIO_SOL,
    )
    secador = EquipoSecado.objects.create(
        planta=planta,
        codigo="S1",
        nombre="Secador Mecánico",
        tipo=TipoEquipo.SECADOR_MECANICO,
    )
    clima = InstantaneaClima.objects.create(planta=planta, estacion="Tumaco", escenario="favorable")

    fraccion = registrar_fraccion_y_evaluar_umbral(
        planta=planta,
        actor=op1,
        codigo_lote="LOT-CONC-01",
        masa_evaluada_kg=Decimal("100.0"),
        humedad_inicial_pct=Decimal("12.0"),
    )
    sim = ejecutar_simulacion(
        fraccion=fraccion,
        planta=planta,
        actor=op1,
        equipo_patio=patio,
        equipo_secador=secador,
        escenario_climatico="favorable",
        clima_base=clima,
    )
    version_inicial = fraccion.version_concurrencia

    # 1. Operador 1 confirma (y hace doble clic con la misma clave_idempotencia)
    dec1 = confirmar_o_rectificar_decision(
        fraccion_id=fraccion.id,
        resultado_id=sim.resultado_sol.id,
        actor=op1,
        clave_idempotencia="clic-unico-op1",
        version_esperada=version_inicial,
        motivo="Primera confirmación al sol",
    )
    dec1_doble_clic = confirmar_o_rectificar_decision(
        fraccion_id=fraccion.id,
        resultado_id=sim.resultado_sol.id,
        actor=op1,
        clave_idempotencia="clic-unico-op1",
        version_esperada=version_inicial,
        motivo="Primera confirmación al sol",
    )
    assert dec1.id == dec1_doble_clic.id
    assert Decision.objects.filter(fraccion=fraccion).count() == 1

    # 2. Operador 2 intenta confirmar con la versión desactualizada (version_inicial) -> 409 Conflict
    with pytest.raises(ConflictoConcurrenciaError):
        confirmar_o_rectificar_decision(
            fraccion_id=fraccion.id,
            resultado_id=sim.resultado_mecanico.id,
            actor=op2,
            clave_idempotencia="clic-op2-tardio",
            version_esperada=version_inicial,
            motivo="Intento concurrente de op2",
        )

    # También verificamos que la vista HTTP devuelva status 409 Conflict
    client.force_login(op2)
    url_confirmar = reverse("decisiones:confirmar", args=[sim.id])
    resp_409 = client.post(
        url_confirmar,
        {
            "resultado_id": sim.resultado_mecanico.id,
            "clave_idempotencia": "http-409-key",
            "version_esperada": version_inicial,
            "motivo": "Intento vía vista con versión obsoleta",
        },
    )
    assert resp_409.status_code == 409

    # 3. Rectificación sin motivo debe fallar (RF-09)
    fraccion.refresh_from_db()
    with pytest.raises(ValidationError):
        confirmar_o_rectificar_decision(
            fraccion_id=fraccion.id,
            resultado_id=sim.resultado_mecanico.id,
            actor=op2,
            clave_idempotencia="rect-sin-motivo",
            version_esperada=fraccion.version_concurrencia,
            motivo="   ",
            es_rectificacion=True,
        )

    # 4. Rectificación válida con motivo obligatorio vincula la decisión anterior y deja solo 1 vigente
    dec2 = confirmar_o_rectificar_decision(
        fraccion_id=fraccion.id,
        resultado_id=sim.resultado_mecanico.id,
        actor=op2,
        clave_idempotencia="rect-valida-op2",
        version_esperada=fraccion.version_concurrencia,
        motivo="Cambio repentino a lluvia intensa en Tumaco",
        es_rectificacion=True,
    )
    dec1.refresh_from_db()
    assert dec1.vigente is False
    assert dec2.vigente is True
    assert dec2.decision_previa_id == dec1.id
    assert Decision.objects.filter(fraccion=fraccion, vigente=True).count() == 1
