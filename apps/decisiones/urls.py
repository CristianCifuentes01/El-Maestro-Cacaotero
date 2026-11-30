from django.urls import path
from . import views

app_name = "decisiones"

urlpatterns = [
    path("fracciones/<int:fraccion_id>/simulaciones/", views.simular_view, name="simular"),
    path("simulaciones/<int:simulacion_id>/", views.comparar_view, name="comparar"),
    path("simulaciones/<int:simulacion_id>/confirmar/", views.confirmar_view, name="confirmar"),
    path("decisiones/", views.historial_view, name="historial"),
    path("decisiones/<int:decision_id>/rectificar/", views.rectificar_decision_view, name="rectificar"),
]
