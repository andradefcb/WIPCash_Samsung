from django.urls import path

from . import views

app_name = "scrap"

urlpatterns = [
    path("lancar/", views.lancar, name="lancar"),
]
