"""Modelos Simulacion, ResultadoSimulacion y Decision con índice único condicional (RF-06, RF-07, RF-08, RF-09)."""
from decimal import Decimal
from django.db import models
from django.db.models import Q
from apps.acceso.models import Usuario
from apps.configuracion.models import (
    EquipoSecado,
    EscenarioClimaTipo,
    InstantaneaClima,
    OrigenClimaTipo,
    Tarifa,
    VersionParametros,
)
from apps.recepcion.models import Fraccion


class MetodoSecado(models.TextChoices):
    SOL = "sol", "Secado al Sol"
    MECANICO = "mecanico", "Secado Mecánico"


class ModoClimaSimulacion(models.TextChoices):
    PREDEFINIDO = "PREDEFINIDO", "Escenario predefinido (hipotético)"
    IDEAM = "IDEAM", "Última observación disponible del IDEAM"


class Simulacion(models.Model):
    """
    Ejecución de simulación que congela la revisión de fracción, versión del motor,
    modo y escenario climático, observación IDEAM (si aplica), equipos y tarifas vigentes en una transacción.
    """
    fraccion = models.ForeignKey(Fraccion, on_delete=models.CASCADE, related_name="simulaciones")
    motor_version = models.CharField("Versión del motor", max_length=32, default="1.0.0")
    parametros = models.ForeignKey(VersionParametros, on_delete=models.PROTECT, related_name="simulaciones")
    tarifa = models.ForeignKey(Tarifa, on_delete=models.PROTECT, related_name="simulaciones")
    clima = models.ForeignKey(InstantaneaClima, on_delete=models.PROTECT, related_name="simulaciones")
    modo_clima = models.CharField(
        "Modo de clima utilizado",
        max_length=20,
        choices=ModoClimaSimulacion.choices,
        default=ModoClimaSimulacion.PREDEFINIDO,
    )
    escenario_aplicado = models.CharField(
        "Escenario aplicado al cálculo",
        max_length=20,
        choices=EscenarioClimaTipo.choices,
        default=EscenarioClimaTipo.FAVORABLE,
    )
    observacion_ideam = models.ForeignKey(
        InstantaneaClima,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="simulaciones_por_observacion",
        verbose_name="Observación IDEAM referenciada",
    )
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

    @property
    def es_modo_ideam(self) -> bool:
        return self.modo_clima == ModoClimaSimulacion.IDEAM

    @property
    def es_modo_predefinido(self) -> bool:
        return self.modo_clima == ModoClimaSimulacion.PREDEFINIDO

    @property
    def basada_en_una_observacion(self) -> bool:
        snap = self.entradas_congeladas or {}
        if "es_observacion_unica" in snap:
            return bool(snap["es_observacion_unica"])
        if self.es_modo_ideam and self.observacion_ideam_id:
            return bool(self.observacion_ideam.es_observacion_unica)
        return self.es_modo_ideam

    @property
    def resumen_clima_congelado(self) -> dict:
        """
        Devuelve los metadatos climáticos congelados en la simulación para mostrar en
        Comparación, Decisión e Historial sin verse afectados por importaciones CSV posteriores.
        """
        from django.utils import timezone
        from apps.configuracion.adaptadores.ideam_csv import TZ_COLOMBIA, parsear_fecha_hora_colombia

        snap = self.entradas_congeladas or {}
        modo = snap.get("modo_clima") or self.modo_clima
        es_ideam = modo == ModoClimaSimulacion.IDEAM
        esc = snap.get("escenario_aplicado") or self.escenario_aplicado or (self.clima.escenario if self.clima_id else "favorable")
        esc_label = dict(EscenarioClimaTipo.choices).get(esc, esc)

        obs_ref = self.observacion_ideam if self.observacion_ideam_id else (self.clima if es_ideam and self.clima_id else None)
        estacion = snap.get("clima_estacion") or (obs_ref.estacion if obs_ref else "")
        periodo = snap.get("clima_periodo") or (obs_ref.periodo_referencia if obs_ref else "")
        archivo = snap.get("clima_archivo_origen") or (obs_ref.archivo_origen if obs_ref else "")
        regla = snap.get("clima_regla_clasificacion") or (obs_ref.regla_clasificacion if obs_ref else "")

        fecha_iso = snap.get("clima_fecha_medicion")
        dt_med = parsear_fecha_hora_colombia(fecha_iso) if fecha_iso else (
            obs_ref.fecha_medicion.astimezone(TZ_COLOMBIA) if (obs_ref and obs_ref.fecha_medicion) else None
        )
        hoy_col = timezone.now().astimezone(TZ_COLOMBIA).date()
        es_de_hoy = bool(es_ideam and dt_med and dt_med.date() == hoy_col)

        if dt_med:
            fecha_display = (
                f"Observación de hoy ({dt_med:%d/%m/%Y %H:%M} COT)"
                if es_de_hoy
                else f"{dt_med:%d/%m/%Y %H:%M} COT"
            )
        else:
            fecha_display = periodo

        temp = snap.get("clima_temperatura_c")
        hr = snap.get("clima_humedad_relativa_pct")
        prec = snap.get("clima_precipitacion_mm")
        if temp is None and obs_ref and obs_ref.temperatura_media_c is not None:
            temp = str(obs_ref.temperatura_media_c)
        if hr is None and obs_ref and obs_ref.humedad_relativa_pct is not None:
            hr = str(obs_ref.humedad_relativa_pct)
        if prec is None and obs_ref and obs_ref.precipitacion_mm is not None:
            prec = str(obs_ref.precipitacion_mm)

        variables = []
        if temp is not None:
            variables.append({"nombre": "Temperatura media", "valor": temp, "unidad": "°C"})
        if hr is not None:
            variables.append({"nombre": "Humedad relativa media", "valor": hr, "unidad": "%"})
        if prec is not None:
            variables.append({"nombre": "Precipitación acumulada", "valor": prec, "unidad": "mm"})

        factor_str = snap.get("factor_climatico_continuo")
        aplicar_continuo = bool(snap.get("aplicar_ajuste_continuo", False))

        return {
            "modo_clima": modo,
            "modo_clima_label": "Última observación del IDEAM" if es_ideam else "Escenario hipotético",
            "es_ideam": es_ideam,
            "es_hipotetico": not es_ideam,
            "escenario_aplicado": esc,
            "escenario_aplicado_label": esc_label,
            "estacion": estacion,
            "fecha_display": fecha_display,
            "periodo": periodo,
            "es_de_hoy": es_de_hoy,
            "es_observacion_unica": self.basada_en_una_observacion,
            "variables": variables,
            "regla_clasificacion": regla,
            "archivo_origen": archivo,
            "observacion_id": snap.get("observacion_ideam_id") or self.observacion_ideam_id,
            "aplicar_ajuste_continuo": aplicar_continuo,
            "factor_climatico": factor_str,
        }

    def __str__(self) -> str:
        return f"Simulación #{self.id} · {self.fraccion.lote.codigo} ({self.get_escenario_aplicado_display()})"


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
