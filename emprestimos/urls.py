from django.urls import path

from . import views

app_name = "emprestimos"

urlpatterns = [
    path("", views.lista, name="lista"),
    path("novo/<int:linha_pk>/", views.novo, name="novo"),
    path("<int:pk>/", views.detalhe, name="detalhe"),
    path("<int:pk>/<str:acao>/", views.acao, name="acao"),
]
