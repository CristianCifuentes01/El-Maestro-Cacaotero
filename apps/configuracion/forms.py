"""Formularios de validación para parámetros versionados, tarifas e importación climática CSV/manual."""
from decimal import Decimal
from django import forms
from .models import EscenarioClimaTipo


class VersionParametrosForm(forms.Form):
    umbral_recepcion_pct = forms.DecimalField(
        label="Umbral de recepción U (%)",
        min_value=Decimal("0.01"),
        max_value=Decimal("99.99"),
        decimal_places=2,
        max_digits=5,
    )
    humedad_objetivo_pct = forms.DecimalField(
        label="Humedad objetivo Hf (%)",
        min_value=Decimal("0.01"),
        max_value=Decimal("99.99"),
        decimal_places=2,
        max_digits=5,
    )
    fuente = forms.CharField(
        label="Fuente técnica / Norma",
        max_length=160,
        initial="NTC 1252 / Ajuste Operativo Planta Tumaco",
    )

    def clean(self):
        cleaned = super().clean()
        u = cleaned.get("umbral_recepcion_pct")
        hf = cleaned.get("humedad_objetivo_pct")
        if u is not None and hf is not None:
            if not (Decimal("0") < hf <= u < Decimal("100")):
                self.add_error(
                    "humedad_objetivo_pct",
                    f"El objetivo Hf ({hf}%) debe ser menor o igual al umbral U ({u}%) y mayor que 0%.",
                )
        return cleaned


class TarifaForm(forms.Form):
    tarifa_electrica_cop_kwh = forms.DecimalField(
        label="Tarifa eléctrica (COP/kWh)",
        min_value=Decimal("0.00"),
        decimal_places=2,
        max_digits=12,
        required=False,
    )
    costo_laboral_cop_h = forms.DecimalField(
        label="Costo laboral por hora (COP/h)",
        min_value=Decimal("0.00"),
        decimal_places=2,
        max_digits=12,
        required=False,
    )
    precio_combustible_cop_unidad = forms.DecimalField(
        label="Precio combustible por unidad (COP)",
        min_value=Decimal("0.00"),
        decimal_places=2,
        max_digits=12,
        required=False,
    )
    fuente = forms.CharField(
        label="Procedencia / Factura",
        max_length=160,
        initial="Factura CEDENAR / Tarifa Planta Tumaco",
    )


class ImportarClimaCSVForm(forms.Form):
    archivo_csv = forms.FileField(label="Archivo CSV (Portal DHIME IDEAM)", required=False)
    contenido_csv_texto = forms.CharField(
        label="O pegar contenido CSV DHIME directamente",
        widget=forms.Textarea(attrs={"rows": 4}),
        required=False,
    )
    escenario_elegido = forms.ChoiceField(
        label="Escenario clasificado",
        choices=[("", "Automático según umbrales CSV")] + list(EscenarioClimaTipo.choices),
        required=False,
    )
    fundamento_operador = forms.CharField(
        label="Fundamento de clasificación",
        max_length=250,
        required=False,
    )

    def clean(self):
        cleaned = super().clean()
        archivo = cleaned.get("archivo_csv")
        texto = (cleaned.get("contenido_csv_texto") or "").strip()
        if not archivo and not texto:
            raise forms.ValidationError("Debe adjuntar un archivo CSV o pegar las filas CSV del IDEAM.")
        return cleaned


class ClimaManualForm(forms.Form):
    escenario = forms.ChoiceField(label="Escenario climático", choices=EscenarioClimaTipo.choices)
    estacion = forms.CharField(
        label="Estación o punto de observación",
        max_length=140,
        initial="Observación Directa Patio Tumaco",
    )
    temperatura_c = forms.DecimalField(
        label="Temperatura (°C)",
        max_digits=5,
        decimal_places=2,
        required=False,
    )
    humedad_relativa_pct = forms.DecimalField(
        label="Humedad relativa (%)",
        min_value=Decimal("0"),
        max_value=Decimal("100"),
        max_digits=5,
        decimal_places=2,
        required=False,
    )
    precipitacion_mm = forms.DecimalField(
        label="Precipitación (mm)",
        min_value=Decimal("0"),
        max_digits=7,
        decimal_places=2,
        required=False,
    )
    fundamento = forms.CharField(
        label="Fundamento técnico del escenario (obligatorio)",
        max_length=300,
    )
