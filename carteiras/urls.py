from django.urls import path

from . import views

app_name = "carteiras"

urlpatterns = [
    path("linhas/", views.minhas_linhas, name="minhas_linhas"),
    path("linhas/<int:pk>/", views.extrato, name="extrato"),
    path("gestao/", views.painel, name="painel"),
    path("gestao/associacao/", views.associacao, name="associacao"),
    path("gestao/associacao/<int:pk>/", views.associar, name="associar"),
    path("gestao/ajuste/", views.ajuste, name="ajuste"),
]
