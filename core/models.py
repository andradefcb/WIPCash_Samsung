from django.contrib.auth.models import AbstractUser
from django.db import models


class Papel(models.TextChoices):
    LIDER = "lider", "Líder"
    SUPERVISOR = "supervisor", "Supervisor"
    COORDENADOR = "coordenador", "Coordenador"
    ADMIN = "admin", "Administrador"


class Usuario(AbstractUser):
    email = models.EmailField("e-mail", unique=True)
    papel = models.CharField("papel", max_length=20, choices=Papel.choices, default=Papel.LIDER)

    REQUIRED_FIELDS = ["email"]

    def __str__(self):
        return self.get_full_name() or self.username
