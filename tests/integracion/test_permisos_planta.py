"""
Prueba de integración RF-01: Autenticar y aplicar roles por planta.
Una consulta a un lote/fracción ajeno al ámbito del usuario se deniega también en el servidor (403).
"""
from decimal import Decimal
import pytest
from django.urls import reverse
from apps.acceso.models import Planta, RolUsuario, Usuario
from apps.recepcion.services import registrar_fraccion_y_evaluar_umbral


@pytest.mark.django_db
def test_acceso_lote_otra_planta_denegado_en_servidor(client):
    planta_tumaco = Planta.objects.create(codigo="TUM", nombre="Planta Tumaco")
    planta_arauca = Planta.objects.create(codigo="ARA", nombre="Planta Arauca")

    user_tumaco = Usuario.objects.create_user(
        username="op_tumaco",
        password="pass1234",
        planta=planta_tumaco,
        rol=RolUsuario.OPERADOR,
    )
    user_arauca = Usuario.objects.create_user(
        username="op_arauca",
        password="pass1234",
        planta=planta_arauca,
        rol=RolUsuario.OPERADOR,
    )

    fraccion_arauca = registrar_fraccion_y_evaluar_umbral(
        planta=planta_arauca,
        actor=user_arauca,
        codigo_lote="LOT-ARA-999",
        masa_evaluada_kg=Decimal("100.0"),
        humedad_inicial_pct=Decimal("12.0"),
    )

    # El usuario de Tumaco intenta consultar la fracción de Arauca directamente por URL
    client.force_login(user_tumaco)
    url_prep_ajena = reverse("recepcion:preparacion", args=[fraccion_arauca.id])
    response = client.get(url_prep_ajena)
    assert response.status_code == 403

    url_sim_ajena = reverse("decisiones:simular", args=[fraccion_arauca.id])
    response_sim = client.get(url_sim_ajena)
    assert response_sim.status_code == 403
