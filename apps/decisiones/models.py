"""Modelos Simulacion, ResultadoSimulacion y Decision con índice único condicional (RF-06, RF-07, RF-08, RF-09)."""
from decimal import Decimal
from django.db import models
from django.db.models import Q
from apps.acceso.models import Usuario
from apps.configuracion.models import (
    EquipoSecado,
    InstantaneaClima,
    Tarifa,
    VersionParametros,
)
from apps.recepcion.models import Fraccion


class MetodoSecado(models.TextChoices):
    SOL = "sol", "Secado al Sol"
    MECANICO = "mecanico", "Secado Mecánico"


class Simulacion(models.Model):
    """
    Ejecución de simulación que congela la revisión de fracción, versión del motor,
    instantánea climática, equipos y tarifas vigentes en una transacción (RF-04, RF-06).
    """
    fraccion = models.ForeignKey(Fraccion, on_delete=models.CASCADE, related_name="simulaciones")
    motor_version = models.CharField("Versión del motor", max_length=32, default="1.0.0")
    parametros = models.ForeignKey(VersionParametros, on_delete=models.PROTECT, related_name="simulaciones")
    tarifa = models.ForeignKey(Tarifa, on_delete=models.PROTECT, related_name="simulaciones")
    clima = models.ForeignKey(InstantaneaClima, on_delete=models.PROTECT, related_name="simulaciones")
    equipo_patio = models.ForeignKey(
        EquipoSecado,
        on_delete=models.PROTECT,
        related_name="simulaciones_patio",
    )
    equipo_secador = models.ForeignKey(
        EquipoSecado,
        on_delete=models.PROTECT,
        related_name="simulaciones_secador",
    )

    # Resultados de balance congelados en la ejecución
    materia_seca_kg = models.DecimalField("Materia seca (kg)", max_digits=12, decimal_places=4)
    masa_final_kg = models.DecimalField("Masa final estimada (kg)", max_digits=12, decimal_places=4)
    agua_por_retirar_kg = models.DecimalField("Agua por retirar W (kg)", max_digits=12, decimal_places=4)

    # Resumen comparativo
    alternativa_mas_rapida = models.CharField("Alternativa más rápida", max_length=24, blank=True, default="")
    alternativa_mas_economica = models.CharField("Alternativa más económica", max_length=24, blank=True, default="")
    ahorro_economico_cop = models.DecimalField(
        "Ahorro económico entre alternativas (COP)",
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )
    comparacion_costo_posible = models.BooleanField("Ambas alternativas tienen costo comparable", default=True)
    advertencias_globales = models.JSONField("Advertencias globales", default=list, blank=True)

    # Snapshot completo de entradas para reproducción exacta de trazabilidad
    entradas_congeladas = models.JSONField("Snapshot de entradas congeladas", default=dict, blank=True)

    ejecutado_por = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="simulaciones_ejecutadas",
    )
    creado_en = models.DateTimeField("Fecha de ejecución (UTC)", auto_now_add=True)

    class Meta:
        verbose_name = "Simulación"
        verbose_name_plural = "Simulaciones"
        ordering = ["-creado_en", "-id"]

    @property
    def resultado_sol(self):
        for r in self.resultados.all():
            if r.metodo == MetodoSecado.SOL:
                return r
        return None

    @property
    def resultado_mecanico(self):
        for r in self.resultados.all():
            if r.metodo == MetodoSecado.MECANICO:
                return r
        return None

    def __str__(self) -> str:
        return f"Simulación #{self.id} · {self.fraccion.lote.codigo} ({self.clima.get_escenario_display()})"


class ResultadoSimulacion(models.Model):
    """
    Resultado individual de cada método ('sol' o 'mecanico'), único por (simulacion, metodo).
    Guarda estado, duración, energía y partidas de costo distinguiendo 0 de None (indeterminado).
    """
    simulacion = models.ForeignKey(Simulacion, on_delete=models.CASCADE, related_name="resultados")
    metodo = models.CharField("Método evaluado", max_length=20, choices=MetodoSecado.choices)
    disponible = models.BooleanField("Estimación disponible", default=True)
    motivo_indisponibilidad = models.CharField("Motivo de indisponibilidad", max_length=260, blank=True, default="")

    tandas = models.PositiveIntegerField("Número de tandas", default=1)
    tasa_efectiva = models.DecimalField("Tasa efectiva de remoción", max_digits=10, decimal_places=4, default=Decimal("0"))
    unidad_tasa = models.CharField("Unidad de tasa", max_length=32, default="kg de agua/h")

    duracion_horas_activas = models.DecimalField("Horas activas de operación", max_digits=10, decimal_places=4, default=Decimal("0"))
    jornadas_equivalentes = models.DecimalField("Jornadas equivalentes", max_digits=10, decimal_places=4, default=Decimal("0"))
    dias_calendario = models.PositiveIntegerField("Días calendario / Jornadas iniciadas", default=0)
    horas_atencion_trabajo = models.DecimalField("Horas de atención laboral (h)", max_digits=10, decimal_places=4, default=Decimal("0"))

    energia_electrica_kwh = models.DecimalField(
        "Energía eléctrica (kWh)",
        max_digits=12,
        decimal_places=4,
        null=True,
        blank=True,
    )
    consumo_combustible = models.DecimalField(
        "Consumo de combustible",
        max_digits=12,
        decimal_places=4,
        null=True,
        blank=True,
    )

    # Partidas de costo en COP (None = indeterminado; 0.00 = inaplicable/cero)
    costo_electricidad_cop = models.DecimalField(
        "Costo de electricidad (COP)",
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )
    costo_combustible_cop = models.DecimalField(
        "Costo de combustible (COP)",
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )
    costo_mano_obra_cop = models.DecimalField(
        "Costo laboral (COP)",
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )
    otros_costos_cop = models.DecimalField(
        "Otros costos directos (COP)",
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    costo_total_cop = models.DecimalField(
        "Costo directo total (COP)",
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )
    es_comparable = models.BooleanField("Costo comparable", default=True)
    limitaciones = models.JSONField("Limitaciones del cálculo", default=list, blank=True)
    advertencias = models.JSONField("Advertencias del método", default=list, blank=True)

    class Meta:
        verbose_name = "Resultado de Simulación"
        verbose_name_plural = "Resultados de Simulación"
        unique_together = [("simulacion", "metodo")]
        ordering = ["metodo"]

    def __str__(self) -> str:
        return f"{self.get_metodo_display()} (Sim #{self.simulacion_id}) -> ${self.costo_total_cop} COP"


class AlternativaElegida(models.TextChoices):
    SOL = "sol", "Secado al Sol (Marquesina)"
    MECANICO = "mecanico", "Secado Mecánico"
    SIN_SECADO = "sin_secado", "Sin secado adicional (Conforme en recepción)"


class Decision(models.Model):
    """
    Decisión operativa registrada sobre una fracción (RF-08, RF-09).
    - Referencia la fracción, la simulación (con sus dos resultados), el resultado elegido,
      el usuario y la decisión previa si es una rectificación.
    - Restringe a una única decisión vigente por fracción con índice único condicional (vigente=True).
    """
    fraccion = models.ForeignKey(Fraccion, on_delete=models.CASCADE, related_name="decisiones")
    simulacion = models.ForeignKey(
        Simulacion,
        on_delete=models.PROTECT,
        related_name="decisiones",
        null=True,
        blank=True,
    )
    resultado_elegido = models.ForeignKey(
        ResultadoSimulacion,
        on_delete=models.PROTECT,
        related_name="decisiones_como_elegido",
        null=True,
        blank=True,
    )
    alternativa = models.CharField("Alternativa confirmada", max_length=20, choices=AlternativaElegida.choices)
    motivo = models.TextField("Motivo u observación del operador", blank=True, default="")
    es_rectificacion = models.BooleanField("Es rectificación de decisión anterior", default=False)
    decision_previa = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="rectificaciones_posteriores",
    )
    version_decision = models.PositiveIntegerField("Versión de decisión en la fracción", default=1)
    clave_idempotencia = models.CharField("Clave de idempotencia", max_length=100, db_index=True)
    vigente = models.BooleanField("Decisión vigente", default=True, db_index=True)
    confirmado_por = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="decisiones_confirmadas",
    )
    confirmado_en = models.DateTimeField("Fecha de confirmación (UTC)", auto_now_add=True)

    class Meta:
        verbose_name = "Decisión Operativa"
        verbose_name_plural = "Decisiones Operativas"
        ordering = ["-confirmado_en", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["fraccion"],
                condition=Q(vigente=True),
                name="unica_decision_vigente_por_fraccion",
            )
        ]

    @property
    def resultado_descartado(self):
        if not self.simulacion:
            return None
        for r in self.simulacion.resultados.all():
            if self.resultado_elegido_id and r.id != self.resultado_elegido_id:
                return r
        return None

    def __str__(self) -> str:
        estado_str = "VIGENTE" if self.vigente else "SUSTITUIDA"
        return f"Decisión v{self.version_decision} [{estado_str}] · {self.fraccion.lote.codigo} -> {self.get_alternativa_display()}"
