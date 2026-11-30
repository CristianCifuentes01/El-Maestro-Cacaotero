from django.urls import path
from . import views

app_name = "recepcion"

urlpatterns = [
    path("", views.crear_fraccion_view, name="crear_fraccion"),
    path("fracciones/", views.crear_fraccion_view, name="post_fracciones"),
    path("fracciones/<int:fraccion_id>/preparacion/", views.preparacion_view, name="preparacion"),
]
