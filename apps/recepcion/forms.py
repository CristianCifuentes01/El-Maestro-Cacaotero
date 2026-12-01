"""Formulario de recepción de lote o fracción con validaciones estrictas (RF-02)."""
from decimal import Decimal
from django import forms
from django.utils import timezone
from .models import TipoGrano


class CrearFraccionForm(forms.Form):
    codigo_lote = forms.CharField(
        label="Código de lote",
        max_length=60,
        initial="LOT-TUM-2026-042",
    )
    fecha_recepcion = forms.DateTimeField(
        label="Fecha y hora de recepción",
        required=False,
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"],
    )
    tipo_grano = forms.ChoiceField(
        label="Tipo y estado del grano",
        choices=TipoGrano.choices,
        initial=TipoGrano.FERMENTADO,
        required=False,
    )
    masa_evaluada_kg = forms.DecimalField(
        label="Masa de la fracción evaluada (kg)",
        max_digits=10,
        decimal_places=2,
        initial=Decimal("100.0"),
    )
    humedad_inicial_pct = forms.DecimalField(
        label="Humedad medida en base húmeda (%)",
        max_digits=5,
        decimal_places=2,
        initial=Decimal("12.0"),
    )
    es_lote_completo = forms.BooleanField(
        label="La fracción corresponde al lote completo",
        required=False,
        initial=True,
    )
    masa_total_lote_kg = forms.DecimalField(
        label="Masa total del lote (kg)",
        max_digits=10,
        decimal_places=2,
        required=False,
    )
    observaciones = forms.CharField(
        label="Observaciones del grano (opcional)",
        required=False,
        max_length=400,
        initial="Variedad Forastero/Trinitario Tumaco. Fermentación completa verificada.",
    )

    def clean_codigo_lote(self) -> str:
        codigo = (self.cleaned_data.get("codigo_lote") or "").strip().upper()
        if not codigo:
            raise forms.ValidationError("El código de lote es obligatorio.")
        return codigo

    def clean_tipo_grano(self) -> str:
        tipo = self.cleaned_data.get("tipo_grano") or TipoGrano.FERMENTADO
        if tipo != TipoGrano.FERMENTADO:
            raise forms.ValidationError(
                "El aplicativo trabaja únicamente con cacao fermentado."
            )
        return tipo

    def clean_masa_evaluada_kg(self) -> Decimal:
        masa = self.cleaned_data.get("masa_evaluada_kg")
        if masa is None or masa <= Decimal("0"):
            raise forms.ValidationError("La masa evaluada en kg debe ser un valor positivo mayor que cero.")
        return masa

    def clean_humedad_inicial_pct(self) -> Decimal:
        humedad = self.cleaned_data.get("humedad_inicial_pct")
        if humedad is None or not (Decimal("0") < humedad < Decimal("100")):
            raise forms.ValidationError("La humedad medida en base húmeda (%) debe estar estrictamente dentro de (0, 100).")
        return humedad

    def clean(self):
        cleaned = super().clean()
        masa_fraccion = cleaned.get("masa_evaluada_kg")
        es_completo = cleaned.get("es_lote_completo")
        masa_total = cleaned.get("masa_total_lote_kg")

        if not cleaned.get("fecha_recepcion"):
            cleaned["fecha_recepcion"] = timezone.now()

        if masa_fraccion is not None and masa_fraccion > Decimal("0"):
            if es_completo:
                if masa_total is not None and masa_fraccion > masa_total:
                    self.add_error(
                        "masa_evaluada_kg",
                        f"La masa de la fracción ({masa_fraccion} kg) no puede superar la masa total informada ({masa_total} kg).",
                    )
                else:
                    cleaned["masa_total_lote_kg"] = masa_fraccion
            else:
                if masa_total is None:
                    self.add_error(
                        "masa_total_lote_kg",
                        "Cuando la fracción es parcial, debe indicar la masa total del lote.",
                    )
                elif masa_total <= Decimal("0"):
                    self.add_error("masa_total_lote_kg", "La masa total del lote debe ser mayor que cero.")
                elif masa_fraccion > masa_total:
                    self.add_error(
                        "masa_evaluada_kg",
                        f"La fracción evaluada ({masa_fraccion} kg) no puede ser superior al total del lote informado ({masa_total} kg).",
                    )
        return cleaned
