"""Modelos Lote y Fraccion con control de revisiones y precisión DecimalField (RF-02, RF-03)."""
from decimal import Decimal
from django.db import models
from django.utils import timezone
from apps.acceso.models import Planta, Usuario
from apps.configuracion.models import VersionParametros


class TipoGrano(models.TextChoices):
    FERMENTADO = "FERMENTADO", "Cacao Fermentado (Apto para secado)"
    EN_BABA = "EN_BABA", "Cacao en Baba (Requiere fermentación previa)"


class EstadoFraccion(models.TextChoices):
    CONFORME_SIN_SECADO = "CONFORME_SIN_SECADO", "Sin secado adicional (Conforme en recepción)"
    REQUIERE_SECADO = "REQUIERE_SECADO", "Supera umbral · Requiere simulación de secado"
    DECISION_CONFIRMADA = "DECISION_CONFIRMADA", "Decisión de secado confirmada"


class Lote(models.Model):
    planta = models.ForeignKey(Planta, on_delete=models.PROTECT, related_name="lotes")
    codigo = models.CharField("Código de lote", max_length=60)
    fecha_recepcion = models.DateTimeField("Fecha de recepción (UTC)", default=timezone.now)
    masa_total_kg = models.DecimalField(
        "Masa total del lote (kg)",
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
    )
    tipo_grano = models.CharField(
        "Estado / Tipo de grano",
        max_length=24,
        choices=TipoGrano.choices,
        default=TipoGrano.FERMENTADO,
    )
    creado_por = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="lotes_registrados",
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Lote"
        verbose_name_plural = "Lotes"
        ordering = ["-fecha_recepcion", "-id"]
        unique_together = [("planta", "codigo")]

    def __str__(self) -> str:
        return f"{self.codigo} ({self.planta.codigo})"


class Fraccion(models.Model):
    """
    Fracción evaluada de un lote con control de revisión y resultados de balance inicial.
    """
    lote = models.ForeignKey(Lote, on_delete=models.CASCADE, related_name="fracciones")
    revision = models.PositiveIntegerField("Revisión de fracción", default=1)
    es_lote_completo = models.BooleanField("La fracción es el lote completo", default=True)
    masa_evaluada_kg = models.DecimalField("Masa evaluada Mi (kg)", max_digits=10, decimal_places=2)
    humedad_inicial_pct = models.DecimalField("Humedad medida en base húmeda Hi (%)", max_digits=5, decimal_places=2)
    fecha_medicion = models.DateTimeField("Fecha de medición (UTC)", default=timezone.now)
    fecha_prevista_inicio = models.DateTimeField("Fecha prevista de inicio de secado (UTC)", default=timezone.now)

    parametros_evaluacion = models.ForeignKey(
        VersionParametros,
        on_delete=models.PROTECT,
        related_name="fracciones_evaluadas",
    )
    requiere_secado = models.BooleanField("Supera umbral y requiere secado", default=True)
    estado = models.CharField(
        "Estado operativo",
        max_length=32,
        choices=EstadoFraccion.choices,
        default=EstadoFraccion.REQUIERE_SECADO,
    )

    # Valores pre-calculados con el motor para trazabilidad rápida
    materia_seca_kg = models.DecimalField("Materia seca (kg)", max_digits=12, decimal_places=4, default=Decimal("0"))
    masa_final_estimada_kg = models.DecimalField("Masa final estimada (kg)", max_digits=12, decimal_places=4, default=Decimal("0"))
    agua_por_retirar_kg = models.DecimalField("Agua por retirar W (kg)", max_digits=12, decimal_places=4, default=Decimal("0"))

    observaciones = models.TextField("Observaciones del grano", blank=True, default="")
    version_concurrencia = models.PositiveIntegerField("Versión de control de concurrencia", default=1)
    creado_por = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="fracciones_creadas",
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Fracción Evaluada"
        verbose_name_plural = "Fracciones Evaluadas"
        ordering = ["-creado_en", "-id"]

    @property
    def codigo_compuesto(self) -> str:
        if self.revision == 1:
            return self.lote.codigo
        return f"{self.lote.codigo}-R{self.revision}"

    @property
    def exceso_humedad_pct(self) -> Decimal:
        diff = self.humedad_inicial_pct - self.parametros_evaluacion.umbral_recepcion_pct
        return diff if diff > Decimal("0") else Decimal("0.00")

    def __str__(self) -> str:
        return f"{self.lote.codigo} (Rev {self.revision} · {self.masa_evaluada_kg} kg @ {self.humedad_inicial_pct}%)"
