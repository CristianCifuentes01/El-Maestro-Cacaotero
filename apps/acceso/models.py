"""Modelos transversales: Planta, Usuario (por planta y rol) y EventoAuditoria inmutable."""
from django.contrib.auth.models import AbstractUser
from django.db import models


class Planta(models.Model):
    codigo = models.CharField("Código de planta", max_length=32, unique=True)
    nombre = models.CharField("Nombre de planta", max_length=150)
    municipio = models.CharField("Municipio / Ubicación", max_length=120, default="Tumaco, Nariño")
    activa = models.BooleanField("Planta activa", default=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Planta"
        verbose_name_plural = "Plantas"
        ordering = ["nombre"]

    def __str__(self) -> str:
        return f"{self.nombre} ({self.codigo})"


class RolUsuario(models.TextChoices):
    OPERADOR = "OPERADOR", "Operador de planta"
    RESPONSABLE = "RESPONSABLE", "Responsable de proceso"
    ADMINISTRADOR = "ADMINISTRADOR", "Administrador"


class Usuario(AbstractUser):
    planta = models.ForeignKey(
        Planta,
        on_delete=models.PROTECT,
        related_name="usuarios",
        null=True,
        blank=True,
        verbose_name="Planta asignada",
    )
    rol = models.CharField(
        "Rol operativo",
        max_length=24,
        choices=RolUsuario.choices,
        default=RolUsuario.OPERADOR,
    )
    cargo = models.CharField("Cargo / Título", max_length=100, default="Operador de Secado")

    class Meta:
        verbose_name = "Usuario"
        verbose_name_plural = "Usuarios"

    @property
    def nombre_completo(self) -> str:
        full = self.get_full_name().strip()
        return full if full else self.username

    @property
    def puede_operar(self) -> bool:
        return self.rol in (RolUsuario.OPERADOR, RolUsuario.ADMINISTRADOR)

    @property
    def puede_rectificar(self) -> bool:
        return self.rol in (RolUsuario.OPERADOR, RolUsuario.RESPONSABLE, RolUsuario.ADMINISTRADOR)

    @property
    def puede_configurar(self) -> bool:
        return self.rol == RolUsuario.ADMINISTRADOR or self.is_superuser

    @property
    def puede_aprobar_modelo(self) -> bool:
        return self.rol in (RolUsuario.RESPONSABLE, RolUsuario.ADMINISTRADOR)


class EventoAuditoria(models.Model):
    """Registro inmutable de auditoría de configuraciones y decisiones (RF-10)."""
    planta = models.ForeignKey(
        Planta,
        on_delete=models.PROTECT,
        related_name="eventos_auditoria",
        null=True,
        blank=True,
    )
    actor = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name="eventos_auditoria",
        null=True,
        blank=True,
    )
    fecha_hora = models.DateTimeField("Fecha y hora UTC", auto_now_add=True, db_index=True)
    objeto_tipo = models.CharField("Tipo de objeto", max_length=80)
    objeto_id = models.CharField("ID de objeto", max_length=64)
    accion = models.CharField("Acción ejecutada", max_length=80)
    version = models.CharField("Versión asociada", max_length=40, default="1.0")
    detalle = models.JSONField("Detalle del evento", default=dict, blank=True)

    class Meta:
        verbose_name = "Evento de Auditoría"
        verbose_name_plural = "Eventos de Auditoría"
        ordering = ["-fecha_hora", "-id"]

    def __str__(self) -> str:
        actor_str = self.actor.username if self.actor else "sistema"
        return f"[{self.fecha_hora:%Y-%m-%d %H:%M}] {actor_str} -> {self.accion} ({self.objeto_tipo}:{self.objeto_id})"
