from django.urls import path

from . import views

app_name = "scrap"

urlpatterns = [
    path("lancar/", views.lancar, name="lancar"),
    path("importar/", views.importar, name="importar"),
    path("importacoes/", views.historico, name="historico"),
    path("importacoes/<int:pk>/", views.previa, name="previa"),
    path("importacoes/<int:pk>/mapeamento/", views.mapeamento, name="mapeamento"),
    path("importacoes/<int:pk>/confirmar/", views.confirmar, name="confirmar"),
]
