from django.urls import path
from . import views

app_name = "acceso"

urlpatterns = [
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("cambiar-perfil/", views.cambiar_usuario_demo, name="cambiar_perfil"),
    path("auditoria/", views.bitacora_auditoria_view, name="auditoria"),
]
