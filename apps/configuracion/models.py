"""Modelos versionados e inmutables para parámetros, equipos, tarifas y clima (RF-04, RF-05)."""
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import models
from apps.acceso.models import Planta, Usuario


class VersionParametros(models.Model):
    """
    Parámetros operativos versionados por planta (umbral U y objetivo Hf).
    Inmutabilidad por diseño: cada cambio crea un nuevo registro con version + 1.
    Regla: 0 < Hf <= U < 100 %.
    """
    planta = models.ForeignKey(Planta, on_delete=models.PROTECT, related_name="versiones_parametros")
    version = models.PositiveIntegerField("Versión", default=1)
    umbral_recepcion_pct = models.DecimalField(
        "Umbral de recepción U (%)",
        max_digits=5,
        decimal_places=2,
        default=Decimal("8.00"),
    )
    humedad_objetivo_pct = models.DecimalField(
        "Humedad objetivo Hf (%)",
        max_digits=5,
        decimal_places=2,
        default=Decimal("7.50"),
    )
    fuente = models.CharField("Fuente técnica / Norma", max_length=160, default="NTC 1252 / Caso Chocolate Tumaco")
    aprobado_por_proceso = models.BooleanField("Validado por responsable de proceso", default=True)
    vigente = models.BooleanField("Versión vigente", default=True, db_index=True)
    vigente_desde = models.DateTimeField("Vigente desde (UTC)", auto_now_add=True)
    creado_por = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="parametros_creados",
    )

    class Meta:
        verbose_name = "Versión de Parámetros"
        verbose_name_plural = "Versiones de Parámetros"
        ordering = ["-version", "-vigente_desde"]
        unique_together = [("planta", "version")]

    def clean(self) -> None:
        u = self.umbral_recepcion_pct
        hf = self.humedad_objetivo_pct
        if u is None or hf is None:
            raise ValidationError("El umbral U y la humedad objetivo Hf son obligatorios.")
        if not (Decimal("0") < hf <= u < Decimal("100")):
            raise ValidationError(
                f"Configuración incompatible: se exige 0 < Hf ({hf}%) <= U ({u}%) < 100 %."
            )

    def __str__(self) -> str:
        return f"v{self.version} ({self.planta.codigo}) · U={self.umbral_recepcion_pct}% / Hf={self.humedad_objetivo_pct}%"


class TipoEquipo(models.TextChoices):
    PATIO_SOL = "PATIO_SOL", "Patio / Marquesina de Secado al Sol"
    SECADOR_MECANICO = "SECADOR_MECANICO", "Secador Mecánico"


class EquipoSecado(models.Model):
    """
    Configuración versionada de equipos de secado (patio solar o secador mecánico).
    """
    planta = models.ForeignKey(Planta, on_delete=models.PROTECT, related_name="equipos_secado")
    codigo = models.CharField("Código de equipo", max_length=40)
    nombre = models.CharField("Nombre del equipo / bahía", max_length=140)
    tipo = models.CharField("Tipo de equipo", max_length=24, choices=TipoEquipo.choices)
    version = models.PositiveIntegerField("Versión", default=1)

    capacidad_max_kg = models.DecimalField(
        "Capacidad máxima por tanda (kg)",
        max_digits=10,
        decimal_places=2,
        default=Decimal("450.00"),
    )
    carga_min_kg = models.DecimalField(
        "Carga mínima calibrada (kg)",
        max_digits=10,
        decimal_places=2,
        default=Decimal("10.00"),
    )
    superficie_m2 = models.DecimalField(
        "Superficie útil (m²)",
        max_digits=8,
        decimal_places=2,
        default=Decimal("45.00"),
    )

    # Tasas para patio solar (kg de agua / jornada)
    tasa_sol_favorable_kg_jornada = models.DecimalField(
        "Tasa solar favorable (kg agua/jornada)",
        max_digits=8,
        decimal_places=4,
        default=Decimal("2.5000"),
    )
    tasa_sol_lluvioso_kg_jornada = models.DecimalField(
        "Tasa solar lluvioso (kg agua/jornada)",
        max_digits=8,
        decimal_places=4,
        default=Decimal("1.2500"),
    )
    horas_trabajo_por_jornada = models.DecimalField(
        "Horas de trabajo por jornada iniciada (h)",
        max_digits=6,
        decimal_places=2,
        default=Decimal("1.00"),
    )

    # Tasas y potencia para secador mecánico
    tasa_mecanico_kg_h = models.DecimalField(
        "Tasa de remoción mecánica (kg agua/h)",
        max_digits=8,
        decimal_places=4,
        default=Decimal("1.0000"),
    )
    potencia_kw = models.DecimalField(
        "Potencia eléctrica media (kW)",
        max_digits=8,
        decimal_places=3,
        null=True,
        blank=True,
        default=Decimal("3.000"),
        help_text="Dejar vacío si el equipo carece de medición de potencia (RF-07).",
    )
    horas_atencion_fijas = models.DecimalField(
        "Horas de atención laboral por tanda (h)",
        max_digits=6,
        decimal_places=2,
        default=Decimal("1.00"),
    )
    horas_preparacion_tanda = models.DecimalField(
        "Horas de preparación por tanda (h)",
        max_digits=6,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    usa_combustible = models.BooleanField("Usa combustible adicional", default=False)
    consumo_combustible_h = models.DecimalField(
        "Consumo de combustible por hora",
        max_digits=8,
        decimal_places=3,
        null=True,
        blank=True,
    )
    unidad_combustible = models.CharField("Unidad de combustible", max_length=24, blank=True, default="")

    fuente = models.CharField("Fuente / Ficha técnica", max_length=160, default="Ficha técnica planta Tumaco")
    vigente = models.BooleanField("Equipo vigente", default=True, db_index=True)
    vigente_desde = models.DateTimeField("Vigente desde (UTC)", auto_now_add=True)
    creado_por = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="equipos_creados",
    )

    class Meta:
        verbose_name = "Equipo de Secado"
        verbose_name_plural = "Equipos de Secado"
        ordering = ["tipo", "-version"]

    def __str__(self) -> str:
        return f"{self.nombre} (v{self.version} · {self.get_tipo_display()})"


class Tarifa(models.Model):
    """
    Tarifas energéticas y laborales versionadas por planta (RF-04).
    """
    planta = models.ForeignKey(Planta, on_delete=models.PROTECT, related_name="tarifas")
    version = models.PositiveIntegerField("Versión", default=1)
    tarifa_electrica_cop_kwh = models.DecimalField(
        "Tarifa eléctrica (COP/kWh)",
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        default=Decimal("800.00"),
    )
    costo_laboral_cop_h = models.DecimalField(
        "Costo laboral por hora (COP/h)",
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        default=Decimal("10000.00"),
    )
    precio_combustible_cop_unidad = models.DecimalField(
        "Precio combustible por unidad (COP)",
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )
    otros_costos_sol_cop = models.DecimalField(
        "Otros costos directos Sol (COP)",
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    otros_costos_mecanico_cop = models.DecimalField(
        "Otros costos directos Mecánico (COP)",
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    fuente = models.CharField("Procedencia / Factura", max_length=160, default="Factura CEDENAR / Nómina Planta Tumaco")
    moneda = models.CharField("Moneda", max_length=8, default="COP")
    vigente = models.BooleanField("Tarifa vigente", default=True, db_index=True)
    vigente_desde = models.DateTimeField("Vigente desde (UTC)", auto_now_add=True)
    creado_por = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="tarifas_creadas",
    )

    class Meta:
        verbose_name = "Tarifa Vigente"
        verbose_name_plural = "Tarifas Vigentes"
        ordering = ["-version", "-vigente_desde"]
        unique_together = [("planta", "version")]

    def __str__(self) -> str:
        return f"Tarifa v{self.version} ({self.planta.codigo}) · Elec: ${self.tarifa_electrica_cop_kwh}/kWh · MOD: ${self.costo_laboral_cop_h}/h"


class EscenarioClimaTipo(models.TextChoices):
    FAVORABLE = "favorable", "Soleado"
    LLUVIOSO = "lluvioso", "Nublado / Lluvioso"


class OrigenClimaTipo(models.TextChoices):
    IDEAM_CSV = "IDEAM_CSV", "Observación IDEAM (CSV)"
    PREDEFINIDO = "PREDEFINIDO", "Escenario hipotético"
    MANUAL = "MANUAL", "Escenario Manual Declarado"


class InstantaneaClima(models.Model):
    """
    Instantánea climática importada por CSV del IDEAM, escenario hipotético predefinido o registro manual.
    """
    planta = models.ForeignKey(Planta, on_delete=models.PROTECT, related_name="instantaneas_clima")
    origen = models.CharField("Origen de datos", max_length=20, choices=OrigenClimaTipo.choices, default=OrigenClimaTipo.IDEAM_CSV)
    estacion = models.CharField("Estación meteorológica", max_length=140, blank=True, default="")
    escenario = models.CharField(
        "Escenario climático",
        max_length=20,
        choices=EscenarioClimaTipo.choices,
        blank=True,
        default="",
    )
    fecha_medicion = models.DateTimeField(
        "Fecha de medición (UTC)",
        null=True,
        blank=True,
        db_index=True,
    )
    periodo_referencia = models.CharField("Periodo / Fecha de observación", max_length=140, blank=True, default="")
    zona_horaria = models.CharField("Zona horaria de origen", max_length=48, default="America/Bogota")
    resolucion = models.CharField("Resolución temporal", max_length=48, default="Horaria (1h)")
    archivo_origen = models.CharField("Archivo o referencia de origen", max_length=200, blank=True, default="")

    temperatura_media_c = models.DecimalField(
        "Temperatura media (°C)",
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )
    humedad_relativa_pct = models.DecimalField(
        "Humedad relativa media (%)",
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )
    precipitacion_mm = models.DecimalField(
        "Precipitación acumulada (mm)",
        max_digits=7,
        decimal_places=2,
        null=True,
        blank=True,
    )
    radiacion_kwh_m2 = models.DecimalField(
        "Radiación solar estimada (kWh/m²)",
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
    )

    es_observacion_unica = models.BooleanField("Basada en una sola observación o jornada", default=True)
    regla_clasificacion = models.CharField("Regla o procedencia de clasificación", max_length=240, blank=True, default="")
    registro_incompleto = models.BooleanField("Registro con variables faltantes", default=False)
    variables_faltantes = models.JSONField("Variables faltantes o vacíos", default=list, blank=True)
    observaciones_raw = models.JSONField("Serie de observaciones validadas", default=list, blank=True)
    fundamento_operador = models.TextField(
        "Observación / Nota",
        blank=True,
        default="",
    )
    activa = models.BooleanField("Instantánea activa por defecto", default=True)
    creado_en = models.DateTimeField("Fecha de consulta/registro (UTC)", auto_now_add=True)
    creado_por = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="climas_registrados",
    )

    class Meta:
        verbose_name = "Instantánea Climática"
        verbose_name_plural = "Instantáneas Climáticas"
        ordering = ["-fecha_medicion", "-creado_en", "-id"]

    def __str__(self) -> str:
        esc = self.get_escenario_display() if self.escenario else "Sin clasificar"
        return f"{esc} · {self.estacion or 'Escenario hipotético'} ({self.get_origen_display()})"
