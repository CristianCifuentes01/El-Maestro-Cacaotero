"""Enrutamiento principal de El Maestro Cacaotero."""
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("acceso/", include("apps.acceso.urls", namespace="acceso")),
    path("configuracion/", include("apps.configuracion.urls", namespace="configuracion")),
    path("", include("apps.recepcion.urls", namespace="recepcion")),
    path("", include("apps.decisiones.urls", namespace="decisiones")),
    path("inicio/", RedirectView.as_view(pattern_name="recepcion:crear_fraccion", permanent=False)),
]
