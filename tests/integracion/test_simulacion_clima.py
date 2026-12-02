"""
Pruebas de integración para el rediseño del Paso 3 (Simulación):
1. Escenario hipotético lluvioso (PREDEFINIDO + lluvioso).
2. Observación del IDEAM de hoy (hora Colombia).
3. Observación anterior del IDEAM (muestra fecha, exige confirmación explícita, selecciona por fecha de medición).
4. Ausencia de datos utilizables (sin CSV y con CSV incompleto sin variables de clasificación).
5. Inmutabilidad de decisiones y simulaciones tras importar un CSV más reciente, y fidelidad a la observación revisada en pantalla.
"""
from datetime import timedelta
from decimal import Decimal
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.acceso.models import Planta, RolUsuario, Usuario
from apps.configuracion.adaptadores.ideam_csv import TZ_COLOMBIA
from apps.configuracion.models import EquipoSecado, OrigenClimaTipo, TipoEquipo
from apps.configuracion.selectors import obtener_ultima_observacion_ideam
from apps.configuracion.services import (
    importar_clima_desde_csv,
    publicar_nueva_version_parametros,
    publicar_nueva_version_tarifa,
)
from apps.decisiones.models import ModoClimaSimulacion, Simulacion
from apps.decisiones.services import confirmar_o_rectificar_decision
from apps.recepcion.services import registrar_fraccion_y_evaluar_umbral


def _crear_entorno_planta(codigo: str = "TUM-CLIMA"):
    planta = Planta.objects.create(codigo=codigo, nombre=f"Planta {codigo}")
    operador = Usuario.objects.create_user(
        username=f"op_{codigo.lower()}",
        password="pass1234",
        planta=planta,
        rol=RolUsuario.OPERADOR,
    )
    publicar_nueva_version_parametros(
        planta=planta,
        actor=operador,
        umbral_recepcion_pct=Decimal("8.00"),
        humedad_objetivo_pct=Decimal("7.50"),
        fuente="NTC 1252",
    )
    publicar_nueva_version_tarifa(
        planta=planta,
        actor=operador,
        tarifa_electrica_cop_kwh=Decimal("800.00"),
        costo_laboral_cop_h=Decimal("10000.00"),
        fuente="CEDENAR",
    )
    patio = EquipoSecado.objects.create(
        planta=planta,
        codigo="PAT-01",
        nombre="Marquesina Solar",
        tipo=TipoEquipo.PATIO_SOL,
        tasa_sol_favorable_kg_jornada=Decimal("2.5000"),
        tasa_sol_lluvioso_kg_jornada=Decimal("1.2500"),
        horas_trabajo_por_jornada=Decimal("1.00"),
    )
    secador = EquipoSecado.objects.create(
        planta=planta,
        codigo="SEC-01",
        nombre="Secador Eléctrico",
        tipo=TipoEquipo.SECADOR_MECANICO,
        tasa_mecanico_kg_h=Decimal("1.0000"),
        potencia_kw=Decimal("3.000"),
        horas_atencion_fijas=Decimal("1.00"),
    )
    fraccion = registrar_fraccion_y_evaluar_umbral(
        planta=planta,
        actor=operador,
        codigo_lote=f"LOT-{codigo}-001",
        masa_evaluada_kg=Decimal("100.00"),
        humedad_inicial_pct=Decimal("12.00"),
    )
    return planta, operador, patio, secador, fraccion


@pytest.mark.django_db
def test_escenario_hipotetico_lluvioso(client):
    """
    Caso 1: Probar un escenario predefinido -> Nublado / Lluvioso.
    - Retira 'Procedencia del escenario' y 'Observación validada'.
    - Identifica claramente los valores (14,50 mm) como Escenario hipotético.
    - Conserva las tasas y fórmulas actuales ($40.000 Sol vs $21.676 Mecánico).
    """
    planta, operador, patio, secador, fraccion = _crear_entorno_planta("HIP")
    client.force_login(operador)
    url_sim = reverse("decisiones:simular", args=[fraccion.id])

    resp_get = client.get(url_sim)
    assert resp_get.status_code == 200
    html_get = resp_get.content.decode("utf-8")
    assert "¿Qué clima quieres usar para esta simulación?" in html_get
    assert "Probar un escenario predefinido" in html_get
    assert "Usar la última observación disponible del IDEAM" in html_get
    assert "Escenario hipotético" in html_get
    assert "14,50 mm" in html_get
    assert "Procedencia del escenario" not in html_get
    assert "Observación validada" not in html_get

    resp_post = client.post(
        url_sim,
        {
            "patio_id": patio.id,
            "secador_id": secador.id,
            "modo_clima": ModoClimaSimulacion.PREDEFINIDO,
            "escenario_predefinido": "lluvioso",
        },
    )
    assert resp_post.status_code == 302
    sim = Simulacion.objects.get(fraccion=fraccion)
    assert sim.modo_clima == ModoClimaSimulacion.PREDEFINIDO
    assert sim.escenario_aplicado == "lluvioso"
    assert sim.observacion_ideam is None
    assert sim.clima.origen == OrigenClimaTipo.PREDEFINIDO
    assert sim.resultado_sol.costo_total_cop == Decimal("40000.00")
    assert round(sim.resultado_mecanico.costo_total_cop) == 21676
    assert sim.alternativa_mas_economica == "mecanico"

    resp_comp = client.get(reverse("decisiones:comparar", args=[sim.id]))
    assert resp_comp.status_code == 200
    html_comp = resp_comp.content.decode("utf-8")
    assert "Escenario hipotético" in html_comp
    assert "Nublado / Lluvioso" in html_comp
    assert "Supuestos del escenario hipotético" in html_comp
    assert "14.50 mm" in html_comp or "14,50 mm" in html_comp


@pytest.mark.django_db
def test_observacion_ideam_de_hoy_y_nota_varios_dias(client):
    """
    Caso 2: Observación del IDEAM del día actual en Colombia.
    - Muestra 'Observación de hoy', estación, periodo, variables con unidades y escenario separado.
    - Al simular 100 kg @ 12% en sol favorable (2 días) con una sola observación,
      muestra 'Duración estimada si se mantienen estas condiciones'.
    """
    planta, operador, patio, secador, fraccion = _crear_entorno_planta("HOY")
    hoy_col = timezone.now().astimezone(TZ_COLOMBIA).strftime("%Y-%m-%d")

    csv_hoy = (
        "estacion,fecha_hora,temperatura_c,humedad_relativa_pct,precipitacion_mm\n"
        f"IDEAM-TUMACO-52055010,{hoy_col}T08:00:00,28.5,80.0,0.0\n"
        f"IDEAM-TUMACO-52055010,{hoy_col}T11:00:00,29.5,78.0,0.2\n"
    )
    obs_hoy = importar_clima_desde_csv(
        planta=planta,
        actor=operador,
        contenido_csv=csv_hoy,
        nombre_archivo="tumaco_hoy.csv",
    )

    client.force_login(operador)
    url_sim = reverse("decisiones:simular", args=[fraccion.id])

    resp_get = client.get(url_sim + "?modo=IDEAM")
    assert resp_get.status_code == 200
    html_get = resp_get.content.decode("utf-8")
    assert "Observación de hoy" in html_get
    assert "IDEAM-TUMACO-52055010" in html_get
    assert "Datos observados (IDEAM CSV)" in html_get
    assert "Escenario que el modelo aplicará al cálculo" in html_get
    assert "Soleado" in html_get

    # Ejecutar sin necesidad de marcar confirmación de observación anterior (porque es de hoy)
    resp_post = client.post(
        url_sim,
        {
            "patio_id": patio.id,
            "secador_id": secador.id,
            "modo_clima": ModoClimaSimulacion.IDEAM,
            "observacion_ideam_id": obs_hoy.id,
        },
    )
    assert resp_post.status_code == 302
    sim = Simulacion.objects.get(fraccion=fraccion)
    assert sim.modo_clima == ModoClimaSimulacion.IDEAM
    assert sim.observacion_ideam_id == obs_hoy.id
    assert sim.escenario_aplicado == "favorable"
    assert sim.resultado_sol.dias_calendario == 2
    assert sim.resultado_sol.costo_total_cop == Decimal("20000.00")

    resp_comp = client.get(reverse("decisiones:comparar", args=[sim.id]))
    html_comp = resp_comp.content.decode("utf-8")
    assert "Observación de hoy" in html_comp
    assert "IDEAM-TUMACO-52055010" in html_comp
    assert "Duración estimada si se mantienen estas condiciones" in html_comp


@pytest.mark.django_db
def test_observacion_ideam_anterior_exige_decision_y_selecciona_por_fecha_medicion(client):
    """
    Caso 3: Observación anterior a hoy en Colombia.
    - Nunca muestra 'Observación de hoy'; muestra su fecha real.
    - El servidor rechaza si el operador no confirma explícitamente que desea usarla.
    - Al confirmar explícitamente, ejecuta la simulación con esa observación.
    - Selecciona la observación más reciente por fecha_medicion aunque se importe una más vieja después.
    """
    planta, operador, patio, secador, fraccion = _crear_entorno_planta("ANT")
    hace_2_dias = (timezone.now().astimezone(TZ_COLOMBIA) - timedelta(days=2)).strftime("%Y-%m-%d")
    hace_5_dias = (timezone.now().astimezone(TZ_COLOMBIA) - timedelta(days=5)).strftime("%Y-%m-%d")

    csv_hace_2 = (
        "estacion,fecha_hora,temperatura_c,humedad_relativa_pct,precipitacion_mm\n"
        f"IDEAM-TUMACO-RECIENTE,{hace_2_dias}T10:00:00,26.1,91.0,11.5\n"
    )
    obs_reciente = importar_clima_desde_csv(
        planta=planta,
        actor=operador,
        contenido_csv=csv_hace_2,
        nombre_archivo="hace_2_dias.csv",
    )

    # Importamos después un CSV de hace 5 días: el selector debe seguir eligiendo el de hace 2 días por fecha de medición
    csv_hace_5 = (
        "estacion,fecha_hora,temperatura_c,humedad_relativa_pct,precipitacion_mm\n"
        f"IDEAM-TUMACO-VIEJA,{hace_5_dias}T10:00:00,29.0,75.0,0.0\n"
    )
    importar_clima_desde_csv(
        planta=planta,
        actor=operador,
        contenido_csv=csv_hace_5,
        nombre_archivo="hace_5_dias.csv",
    )

    ultima = obtener_ultima_observacion_ideam(planta)
    assert ultima.id == obs_reciente.id

    client.force_login(operador)
    url_sim = reverse("decisiones:simular", args=[fraccion.id])

    resp_get = client.get(url_sim + "?modo=IDEAM")
    html_get = resp_get.content.decode("utf-8")
    assert "Observación de hoy" not in html_get
    assert "Observación anterior" in html_get
    assert "IDEAM-TUMACO-RECIENTE" in html_get
    assert "Nublado / Lluvioso" in html_get

    # POST sin confirmar observación anterior -> el servidor rechaza con error de validación (200)
    resp_sin_conf = client.post(
        url_sim,
        {
            "patio_id": patio.id,
            "secador_id": secador.id,
            "modo_clima": ModoClimaSimulacion.IDEAM,
            "observacion_ideam_id": obs_reciente.id,
        },
    )
    assert resp_sin_conf.status_code == 200
    assert Simulacion.objects.filter(fraccion=fraccion).count() == 0
    assert "anterior a hoy" in resp_sin_conf.content.decode("utf-8")

    # POST con confirmación explícita -> éxito (302) usando lluvia observada ($40.000 Sol vs $21.676 Mecánico)
    resp_ok = client.post(
        url_sim,
        {
            "patio_id": patio.id,
            "secador_id": secador.id,
            "modo_clima": ModoClimaSimulacion.IDEAM,
            "observacion_ideam_id": obs_reciente.id,
            "confirmar_observacion_anterior": "on",
        },
    )
    assert resp_ok.status_code == 302
    sim = Simulacion.objects.get(fraccion=fraccion)
    assert sim.observacion_ideam_id == obs_reciente.id
    assert sim.escenario_aplicado == "lluvioso"
    assert sim.resultado_sol.costo_total_cop == Decimal("40000.00")


@pytest.mark.django_db
def test_ausencia_de_datos_utilizables_ideam(client):
    """
    Caso 4:
    - Sin CSV importado: explica que no hay datos, ofrece cambio explícito a modo predefinido y el servidor rechaza IDEAM.
    - Con CSV incompleto sin variables suficientes para clasificar (falta precipitacion_mm con HR < 88%):
      explica qué falta, no cambia de modo automáticamente y el servidor rechaza IDEAM.
    """
    planta, operador, patio, secador, fraccion = _crear_entorno_planta("VACIO")
    client.force_login(operador)
    url_sim = reverse("decisiones:simular", args=[fraccion.id])

    # 4a) Sin ningún CSV en la planta
    resp_get = client.get(url_sim + "?modo=IDEAM")
    html_vacio = resp_get.content.decode("utf-8")
    assert "No hay ninguna observación del IDEAM importada por CSV" in html_vacio
    assert "Cambiar a «Probar un escenario predefinido»" in html_vacio

    resp_post_vacio = client.post(
        url_sim,
        {
            "patio_id": patio.id,
            "secador_id": secador.id,
            "modo_clima": ModoClimaSimulacion.IDEAM,
            "observacion_ideam_id": "",
        },
    )
    assert resp_post_vacio.status_code == 200
    assert Simulacion.objects.filter(fraccion=fraccion).count() == 0

    # 4b) Con CSV incompleto (sin precipitacion_mm y HR=80% -> no clasificable automáticamente)
    hoy_col = timezone.now().astimezone(TZ_COLOMBIA).strftime("%Y-%m-%d")
    csv_incompleto = (
        "estacion,fecha_hora,temperatura_c,humedad_relativa_pct,precipitacion_mm\n"
        f"IDEAM-INCOMPLETA,{hoy_col}T09:00:00,28.0,80.0,\n"
    )
    obs_inc = importar_clima_desde_csv(
        planta=planta,
        actor=operador,
        contenido_csv=csv_incompleto,
        nombre_archivo="incompleto.csv",
    )
    assert obs_inc.escenario == ""

    resp_get_inc = client.get(url_sim + "?modo=IDEAM")
    html_inc = resp_get_inc.content.decode("utf-8")
    assert "Precipitación (mm)" in html_inc
    assert "No es posible clasificar la observación automáticamente" in html_inc

    resp_post_inc = client.post(
        url_sim,
        {
            "patio_id": patio.id,
            "secador_id": secador.id,
            "modo_clima": ModoClimaSimulacion.IDEAM,
            "observacion_ideam_id": obs_inc.id,
        },
    )
    assert resp_post_inc.status_code == 200
    assert Simulacion.objects.filter(fraccion=fraccion).count() == 0


@pytest.mark.django_db
def test_decision_conserva_observacion_original_tras_importar_csv_mas_reciente(client):
    """
    Caso 5:
    - Ejecuta simulación con observación IDEAM #1 (revisada en pantalla, incluso si #2 se importa justo antes del POST).
    - Confirma la decisión con observación #1.
    - Importa posteriormente un CSV #3 aún más reciente con otra estación y lluvia fuerte.
    - Verifica que al consultar la decisión en el Historial y en Comparación,
      se conservan intactos la estación, fecha, valores y escenario de la observación #1.
    """
    planta, operador, patio, secador, fraccion = _crear_entorno_planta("INMUT")
    hoy_col = timezone.now().astimezone(TZ_COLOMBIA).strftime("%Y-%m-%d")

    # Observación #1 (08:00, soleado, 0.0 mm)
    obs_1 = importar_clima_desde_csv(
        planta=planta,
        actor=operador,
        contenido_csv=(
            "estacion,fecha_hora,temperatura_c,humedad_relativa_pct,precipitacion_mm\n"
            f"IDEAM-ESTACION-ORIG,{hoy_col}T08:00:00,29.4,77.0,0.0\n"
        ),
        nombre_archivo="obs1_manana.csv",
    )

    client.force_login(operador)
    url_sim = reverse("decisiones:simular", args=[fraccion.id])

    # El operador abre Step 3 y revisa obs_1
    resp_get = client.get(url_sim + "?modo=IDEAM")
    assert f'value="{obs_1.id}"' in resp_get.content.decode("utf-8")

    # Antes de que el operador haga POST, alguien importa obs_2 (12:00, lluvioso, 18.0 mm)
    obs_2 = importar_clima_desde_csv(
        planta=planta,
        actor=operador,
        contenido_csv=(
            "estacion,fecha_hora,temperatura_c,humedad_relativa_pct,precipitacion_mm\n"
            f"IDEAM-ESTACION-NUEVA,{hoy_col}T12:00:00,25.0,94.0,18.0\n"
        ),
        nombre_archivo="obs2_tarde.csv",
    )

    # El operador envía el formulario que tenía en pantalla (con obs_1.id) -> debe usar obs_1, NO obs_2
    resp_post = client.post(
        url_sim,
        {
            "patio_id": patio.id,
            "secador_id": secador.id,
            "modo_clima": ModoClimaSimulacion.IDEAM,
            "observacion_ideam_id": obs_1.id,
        },
    )
    assert resp_post.status_code == 302
    sim = Simulacion.objects.get(fraccion=fraccion)
    assert sim.observacion_ideam_id == obs_1.id
    assert sim.escenario_aplicado == "favorable"
    assert sim.resultado_sol.costo_total_cop == Decimal("20000.00")

    # Confirmamos la decisión
    decision = confirmar_o_rectificar_decision(
        fraccion_id=fraccion.id,
        resultado_id=sim.resultado_sol.id,
        actor=operador,
        clave_idempotencia="dec-inmut-obs1",
        version_esperada=fraccion.version_concurrencia,
        motivo="Decisión basada en observación de la mañana.",
    )

    # Importamos un tercer CSV posterior (16:00, lluvia torrencial 35.0 mm)
    obs_3 = importar_clima_desde_csv(
        planta=planta,
        actor=operador,
        contenido_csv=(
            "estacion,fecha_hora,temperatura_c,humedad_relativa_pct,precipitacion_mm\n"
            f"IDEAM-ESTACION-TORMENTA,{hoy_col}T16:00:00,24.2,97.0,35.0\n"
        ),
        nombre_archivo="obs3_tormenta.csv",
    )
    assert obtener_ultima_observacion_ideam(planta).id == obs_3.id

    # Consultar la decisión en el historial debe conservar intactos los valores de obs_1
    resp_hist = client.get(reverse("decisiones:historial") + f"?detalle={decision.id}")
    assert resp_hist.status_code == 200
    html_hist = resp_hist.content.decode("utf-8")
    assert "IDEAM-ESTACION-ORIG" in html_hist
    assert "29.40 °C" in html_hist or "29,40 °C" in html_hist
    assert "77.00 %" in html_hist or "77,00 %" in html_hist
    assert "0.00 mm" in html_hist or "0,00 mm" in html_hist
    assert "Soleado" in html_hist
    assert "IDEAM-ESTACION-TORMENTA" not in html_hist
    assert "35.00 mm" not in html_hist
    assert "Duración estimada si se mantienen estas condiciones" in html_hist


@pytest.mark.django_db
def test_integracion_ideam_continuo_difiere_de_predefinido_soleado(client):
    """
    Verifica de extremo a extremo que para la observación IDEAM de Tumaco (28,4 °C, 82 % HR, 0 mm),
    el ajuste continuo produce una tasa solar, duración y costo distintos al escenario predefinido Soleado.
    """
    planta, operador, patio, secador, fraccion = _crear_entorno_planta("CONT")
    hoy_col = timezone.now().astimezone(TZ_COLOMBIA).strftime("%Y-%m-%d")

    obs_tumaco = importar_clima_desde_csv(
        planta=planta,
        actor=operador,
        contenido_csv=(
            "estacion,fecha_hora,temperatura_c,humedad_relativa_pct,precipitacion_mm\n"
            f"IDEAM-TUMACO-52055010,{hoy_col}T11:00:00,28.4,82.0,0.0\n"
        ),
        nombre_archivo="tumaco_28_4_82.csv",
    )

    client.force_login(operador)
    url_sim = reverse("decisiones:simular", args=[fraccion.id])

    # 1. Ejecutar Predefinido -> Soleado (2,50 kg/jornada -> 2 días -> $20.000)
    resp_pred = client.post(
        url_sim,
        {
            "patio_id": patio.id,
            "secador_id": secador.id,
            "modo_clima": ModoClimaSimulacion.PREDEFINIDO,
            "escenario_predefinido": "favorable",
        },
    )
    assert resp_pred.status_code == 302
    sim_pred = Simulacion.objects.filter(fraccion=fraccion).order_by("-id").first()

    # 2. Ejecutar IDEAM -> Observación 28,4 °C / 82 % HR / 0 mm (factor 0.9231 -> 2,3078 kg/jornada -> 3 días -> $30.000)
    resp_ideam = client.post(
        url_sim,
        {
            "patio_id": patio.id,
            "secador_id": secador.id,
            "modo_clima": ModoClimaSimulacion.IDEAM,
            "observacion_ideam_id": obs_tumaco.id,
        },
    )
    assert resp_ideam.status_code == 302
    sim_ideam = Simulacion.objects.filter(fraccion=fraccion).order_by("-id").first()

    assert sim_pred.resultado_sol.tasa_efectiva == Decimal("2.5000")
    assert sim_ideam.resultado_sol.tasa_efectiva == Decimal("2.3078")
    assert sim_pred.resultado_sol.dias_calendario == 2
    assert sim_ideam.resultado_sol.dias_calendario == 3
    assert sim_pred.resultado_sol.costo_total_cop == Decimal("20000.00")
    assert sim_ideam.resultado_sol.costo_total_cop == Decimal("30000.00")

    resp_comp = client.get(reverse("decisiones:comparar", args=[sim_ideam.id]))
    html_comp = resp_comp.content.decode("utf-8")
    assert "0.9231" in html_comp
    assert "Ajuste continuo aplicado por variables IDEAM" in html_comp
