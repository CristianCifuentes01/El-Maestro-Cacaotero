"""Servicios transaccionales para registrar recepción de fracción y evaluar contra umbral U (RF-02, RF-03)."""
from datetime import datetime
from decimal import Decimal
from typing import Optional
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from apps.acceso.auditoria import registrar_evento_auditoria
from apps.acceso.models import Planta, Usuario
from apps.configuracion.selectors import obtener_parametros_vigentes
from apps.configuracion.services import publicar_nueva_version_parametros
from motor import EntradaBalance, calcular_balance
from .models import EstadoFraccion, Fraccion, Lote


@transaction.atomic
def registrar_fraccion_y_evaluar_umbral(
    *,
    planta: Planta,
    actor: Optional[Usuario],
    codigo_lote: str,
    masa_evaluada_kg: Decimal,
    humedad_inicial_pct: Decimal,
    es_lote_completo: bool = True,
    masa_total_lote_kg: Optional[Decimal] = None,
    tipo_grano: str = "FERMENTADO",
    fecha_recepcion: Optional[datetime] = None,
    observaciones: str = "",
) -> Fraccion:
    """
    Registra o actualiza un lote y crea una nueva revisión de fracción evaluada contra el umbral vigente U.
    - Si Hi <= U (incluyendo igualdad con el umbral): registra conformidad "sin secado adicional" y crea
      automáticamente la decisión de conformidad en el historial (Pantalla 2 / RF-03).
    - Si Hi > U: habilita el cálculo y simulación (EstadoFraccion.REQUIERE_SECADO).
    """
    if tipo_grano != "FERMENTADO":
        raise ValidationError("Solo se admite cacao fermentado para simulación de secado.")

    if masa_evaluada_kg <= Decimal("0"):
        raise ValidationError("La masa evaluada debe ser mayor que cero.")
    if not (Decimal("0") < humedad_inicial_pct < Decimal("100")):
        raise ValidationError("La humedad inicial debe estar en el rango (0, 100).")
    if masa_total_lote_kg is not None and masa_evaluada_kg > masa_total_lote_kg:
        raise ValidationError("La masa de la fracción no puede superar la masa total del lote.")

    parametros = obtener_parametros_vigentes(planta)
    if parametros is None:
        # Crear versión inicial por defecto si la planta aún no tiene una
        parametros = publicar_nueva_version_parametros(
            planta=planta,
            actor=actor,
            umbral_recepcion_pct=Decimal("8.00"),
            humedad_objetivo_pct=Decimal("7.50"),
            fuente="Configuración inicial por defecto (Caso Chocolate Tumaco)",
        )

    balance = calcular_balance(
        EntradaBalance(
            masa_inicial_kg=masa_evaluada_kg,
            humedad_inicial_pct=humedad_inicial_pct,
            umbral_recepcion_pct=parametros.umbral_recepcion_pct,
            humedad_objetivo_pct=parametros.humedad_objetivo_pct,
        )
    )

    fecha_rec = fecha_recepcion or timezone.now()
    masa_total_final = masa_evaluada_kg if es_lote_completo else (masa_total_lote_kg or masa_evaluada_kg)

    lote, creado = Lote.objects.select_for_update().get_or_create(
        planta=planta,
        codigo=codigo_lote.strip().upper(),
        defaults={
            "fecha_recepcion": fecha_rec,
            "masa_total_kg": masa_total_final,
            "tipo_grano": tipo_grano,
            "creado_por": actor if (actor and actor.is_authenticated) else None,
        },
    )
    if not creado:
        lote.masa_total_kg = masa_total_final
        lote.save(update_fields=["masa_total_kg"])

    ultima_fraccion = lote.fracciones.order_by("-revision").first()
    nueva_revision = (ultima_fraccion.revision + 1) if ultima_fraccion else 1

    estado = (
        EstadoFraccion.REQUIERE_SECADO
        if balance.requiere_secado
        else EstadoFraccion.CONFORME_SIN_SECADO
    )

    fraccion = Fraccion.objects.create(
        lote=lote,
        revision=nueva_revision,
        es_lote_completo=es_lote_completo,
        masa_evaluada_kg=masa_evaluada_kg,
        humedad_inicial_pct=humedad_inicial_pct,
        fecha_medicion=fecha_rec,
        fecha_prevista_inicio=fecha_rec,
        parametros_evaluacion=parametros,
        requiere_secado=balance.requiere_secado,
        estado=estado,
        materia_seca_kg=balance.materia_seca_kg,
        masa_final_estimada_kg=balance.masa_final_kg,
        agua_por_retirar_kg=balance.agua_por_retirar_kg,
        observaciones=observaciones,
        creado_por=actor if (actor and actor.is_authenticated) else None,
    )

    # Si cumple el umbral (Hi <= U), registramos "sin secado adicional" también en Decisiones para trazabilidad
    if not balance.requiere_secado:
        from apps.decisiones.models import AlternativaElegida, Decision
        Decision.objects.filter(fraccion=fraccion, vigente=True).update(vigente=False)
        Decision.objects.create(
            fraccion=fraccion,
            simulacion=None,
            resultado_elegido=None,
            alternativa=AlternativaElegida.SIN_SECADO,
            motivo=(
                f"Conformidad en recepción: humedad medida ({fraccion.humedad_inicial_pct}%) "
                f"menor o igual al umbral vigente ({parametros.umbral_recepcion_pct}%). Sin secado adicional."
            ),
            clave_idempotencia=f"conforme-fraccion-{fraccion.id}",
            vigente=True,
            confirmado_por=actor if (actor and actor.is_authenticated) else None,
        )

    registrar_evento_auditoria(
        actor=actor,
        planta=planta,
        objeto_tipo="Fraccion",
        objeto_id=fraccion.id,
        accion="REGISTRAR_RECEPCION_FRACCION",
        version=f"rev-{fraccion.revision}",
        detalle={
            "lote": lote.codigo,
            "masa_evaluada_kg": str(masa_evaluada_kg),
            "humedad_inicial_pct": str(humedad_inicial_pct),
            "umbral_vigente_pct": str(parametros.umbral_recepcion_pct),
            "requiere_secado": balance.requiere_secado,
            "agua_por_retirar_kg": str(balance.agua_por_retirar_kg),
        },
    )
    return fraccion
