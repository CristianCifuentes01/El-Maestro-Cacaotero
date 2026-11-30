"""Función central para registrar eventos inmutables de auditoría (RF-10)."""
from typing import Any, Dict, Optional
from .models import EventoAuditoria, Planta, Usuario


def registrar_evento_auditoria(
    *,
    actor: Optional[Usuario],
    planta: Optional[Planta],
    objeto_tipo: str,
    objeto_id: Any,
    accion: str,
    version: str = "1.0",
    detalle: Optional[Dict[str, Any]] = None,
) -> EventoAuditoria:
    """Crea un evento de auditoría conservando actor, hora, objeto, acción y versión."""
    if planta is None and actor is not None:
        planta = actor.planta
    return EventoAuditoria.objects.create(
        actor=actor if (actor and actor.is_authenticated) else None,
        planta=planta,
        objeto_tipo=objeto_tipo,
        objeto_id=str(objeto_id),
        accion=accion,
        version=str(version),
        detalle=detalle or {},
    )
