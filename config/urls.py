from django.conf import settings
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("", include("core.urls")),
    path("expedientes/", include("expedientes.urls")),
]
if settings.ERP_MODULO_AGENTE:
    urlpatterns.append(path("agente/", include("agente.urls")))
