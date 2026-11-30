"""Formularios para configurar simulación, confirmar decisión, rectificar y filtrar historial."""
from django import forms
from apps.configuracion.models import EquipoSecado, EscenarioClimaTipo


class EjecutarSimulacionForm(forms.Form):
    patio_id = forms.ModelChoiceField(
        label="Configuración de patio solar",
        queryset=EquipoSecado.objects.none(),
    )
    secador_id = forms.ModelChoiceField(
        label="Configuración de secador mecánico",
        queryset=EquipoSecado.objects.none(),
    )
    escenario_climatico = forms.ChoiceField(
        label="Escenario climático",
        choices=EscenarioClimaTipo.choices,
        initial=EscenarioClimaTipo.FAVORABLE,
    )
    modo_clima = forms.ChoiceField(
        label="Fuente climática",
        choices=[
            ("ESTACION", "Instantánea IDEAM Activa de Planta"),
            ("MANUAL", "Declarar Escenario Manual en esta Ejecución"),
        ],
        initial="ESTACION",
        required=False,
    )
    fundamento_clima = forms.CharField(
        label="Fundamento del escenario climático",
        required=False,
        max_length=250,
    )

    def __init__(self, *args, patios_qs=None, secadores_qs=None, **kwargs):
        super().__init__(*args, **kwargs)
        if patios_qs is not None:
            self.fields["patio_id"].queryset = patios_qs
            if patios_qs.exists():
                self.fields["patio_id"].initial = patios_qs.first()
        if secadores_qs is not None:
            self.fields["secador_id"].queryset = secadores_qs
            if secadores_qs.exists():
                self.fields["secador_id"].initial = secadores_qs.first()


class ConfirmarDecisionForm(forms.Form):
    resultado_id = forms.IntegerField(widget=forms.HiddenInput())
    clave_idempotencia = forms.CharField(max_length=100, widget=forms.HiddenInput())
    version_esperada = forms.IntegerField(widget=forms.HiddenInput())
    motivo = forms.CharField(
        label="Motivo u observación del operador",
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={"rows": 3}),
    )


class RectificarDecisionForm(forms.Form):
    resultado_id = forms.IntegerField(label="Nueva alternativa seleccionada")
    clave_idempotencia = forms.CharField(max_length=100, widget=forms.HiddenInput())
    version_esperada = forms.IntegerField(widget=forms.HiddenInput())
    motivo = forms.CharField(
        label="Motivo obligatorio de rectificación",
        required=True,
        max_length=500,
        widget=forms.Textarea(attrs={"rows": 3}),
        error_messages={"required": "Una rectificación exige un motivo técnico obligatorio (RF-09)."},
    )

    def clean_motivo(self) -> str:
        motivo = (self.cleaned_data.get("motivo") or "").strip()
        if not motivo:
            raise forms.ValidationError("Una rectificación exige un motivo técnico obligatorio (RF-09).")
        return motivo


class FiltroHistorialForm(forms.Form):
    codigo = forms.CharField(label="Código de lote", required=False, max_length=60)
    fecha_desde = forms.DateField(
        label="Desde",
        required=False,
        input_formats=["%Y-%m-%d", "%d/%m/%Y"],
    )
    fecha_hasta = forms.DateField(
        label="Hasta",
        required=False,
        input_formats=["%Y-%m-%d", "%d/%m/%Y"],
    )
    metodo = forms.ChoiceField(
        label="Método elegido",
        required=False,
        choices=[
            ("", "Todos"),
            ("sol", "Secado al Sol"),
            ("mecanico", "Secado Mecánico"),
            ("sin_secado", "Sin secado adicional"),
        ],
    )
    estado = forms.ChoiceField(
        label="Estado de decisión",
        required=False,
        choices=[
            ("vigentes", "Vigentes"),
            ("todas", "Todas (incluye sustituidas)"),
            ("rectificadas", "Rectificadas"),
        ],
        initial="vigentes",
    )
