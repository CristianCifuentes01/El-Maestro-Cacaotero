"""Formularios para configurar simulación, confirmar decisión, rectificar y filtrar historial."""
from django import forms
from apps.configuracion.models import (
    EquipoSecado,
    EscenarioClimaTipo,
    InstantaneaClima,
    OrigenClimaTipo,
)
from apps.configuracion.selectors import evaluar_observacion_ideam
from .models import ModoClimaSimulacion


class EjecutarSimulacionForm(forms.Form):
    patio_id = forms.ModelChoiceField(
        label="Configuración de patio solar",
        queryset=EquipoSecado.objects.none(),
    )
    secador_id = forms.ModelChoiceField(
        label="Configuración de secador mecánico",
        queryset=EquipoSecado.objects.none(),
    )
    modo_clima = forms.ChoiceField(
        label="¿Qué clima quieres usar para esta simulación?",
        choices=[
            (ModoClimaSimulacion.PREDEFINIDO, "Probar un escenario predefinido"),
            (ModoClimaSimulacion.IDEAM, "Usar la última observación disponible del IDEAM"),
        ],
        initial=ModoClimaSimulacion.PREDEFINIDO,
    )
    escenario_predefinido = forms.ChoiceField(
        label="Escenario predefinido (hipotético)",
        choices=EscenarioClimaTipo.choices,
        initial=EscenarioClimaTipo.FAVORABLE,
        required=False,
    )
    observacion_ideam_id = forms.IntegerField(
        required=False,
        widget=forms.HiddenInput(),
    )
    confirmar_observacion_anterior = forms.BooleanField(
        label="Confirmar uso de observación anterior",
        required=False,
    )

    def __init__(self, *args, patios_qs=None, secadores_qs=None, planta=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.planta = planta
        if patios_qs is not None:
            self.fields["patio_id"].queryset = patios_qs
            if patios_qs.exists():
                self.fields["patio_id"].initial = patios_qs.first()
        if secadores_qs is not None:
            self.fields["secador_id"].queryset = secadores_qs
            if secadores_qs.exists():
                self.fields["secador_id"].initial = secadores_qs.first()

    def clean(self):
        cleaned = super().clean()
        modo = cleaned.get("modo_clima")

        if modo == ModoClimaSimulacion.PREDEFINIDO:
            esc = cleaned.get("escenario_predefinido")
            if esc not in (EscenarioClimaTipo.FAVORABLE, EscenarioClimaTipo.LLUVIOSO):
                self.add_error(
                    "escenario_predefinido",
                    "Selecciona «Soleado» o «Nublado / Lluvioso» para el escenario predefinido.",
                )
            cleaned["observacion_ideam_obj"] = None
            cleaned["evaluacion_ideam"] = None

        elif modo == ModoClimaSimulacion.IDEAM:
            obs_id = cleaned.get("observacion_ideam_id")
            if not obs_id:
                raise forms.ValidationError(
                    "No hay una observación del IDEAM disponible para esta simulación. "
                    "Importa un CSV en «Parámetros & Clima» o cambia explícitamente a «Probar un escenario predefinido»."
                )

            qs = InstantaneaClima.objects.filter(
                pk=obs_id,
                origen=OrigenClimaTipo.IDEAM_CSV,
            )
            if self.planta is not None:
                qs = qs.filter(planta=self.planta)

            obs = qs.first()
            if obs is None:
                raise forms.ValidationError(
                    "La observación del IDEAM seleccionada no corresponde a esta planta o no es válida."
                )

            eval_obs = evaluar_observacion_ideam(obs)
            if not eval_obs["utilizable"]:
                raise forms.ValidationError(
                    f"{eval_obs['motivo_no_utilizable']} "
                    "Si deseas continuar ahora, cambia explícitamente a «Probar un escenario predefinido»."
                )

            if not eval_obs["es_de_hoy"] and not cleaned.get("confirmar_observacion_anterior"):
                fecha_txt = (
                    f"{eval_obs['fecha_medicion_local']:%d/%m/%Y %H:%M} COT"
                    if eval_obs["fecha_medicion_local"]
                    else "una fecha anterior"
                )
                self.add_error(
                    "confirmar_observacion_anterior",
                    f"La última observación del IDEAM corresponde a {fecha_txt} (anterior a hoy). "
                    "Marca la confirmación si deseas usarla o cambia a «Probar un escenario predefinido».",
                )

            cleaned["observacion_ideam_obj"] = obs
            cleaned["evaluacion_ideam"] = eval_obs

        return cleaned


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
        error_messages={"required": "Una rectificación exige un motivo técnico obligatorio."},
    )

    def clean_motivo(self) -> str:
        motivo = (self.cleaned_data.get("motivo") or "").strip()
        if not motivo:
            raise forms.ValidationError("Una rectificación exige un motivo técnico obligatorio.")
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
