import os
import secrets
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from carteiras.ciclo import abrir_mes
from carteiras.models import Linha, OrcamentoMensal
from carteiras.services import associar_lider, competencia_atual
from core.models import Papel, Usuario
from scrap.models import OrigemScrap
from scrap.services import ScrapEntrada, registrar_scraps

LINHAS = [
    ("L01", "Linha 01 — Montagem", "sup1", "coord1", "lider1"),
    ("L02", "Linha 02 — SMT", "sup1", "coord1", "lider2"),
    ("L03", "Linha 03 — Embalagem", "sup2", "coord2", "lider3"),
    ("L04", "Linha 04 — Teste", "sup2", "coord2", "lider4"),
]
USUARIOS = [
    ("admin", Papel.ADMIN), ("sup1", Papel.SUPERVISOR), ("sup2", Papel.SUPERVISOR),
    ("coord1", Papel.COORDENADOR), ("coord2", Papel.COORDENADOR),
    ("lider1", Papel.LIDER), ("lider2", Papel.LIDER),
    ("lider3", Papel.LIDER), ("lider4", Papel.LIDER),
]
# (linha, valor US$) — L02 soma mais que o orçamento de 5.000 (estouro).
SCRAPS = [
    ("L01", "350.00"), ("L01", "820.50"), ("L01", "140.25"),
    ("L02", "2400.00"), ("L02", "1900.00"), ("L02", "1250.75"),
    ("L03", "610.00"), ("L03", "95.90"),
    ("L04", "1800.00"),
]


class Command(BaseCommand):
    help = "Cria dados de demonstração (usuários, linhas, orçamento e scraps). Só com DEBUG=True."

    @transaction.atomic
    def handle(self, *args, **opts):
        if not settings.DEBUG:
            raise CommandError("O comando demo só roda com DEBUG=True (nunca em produção).")

        senha = os.environ.get("WIPCASH_DEMO_SENHA")
        gerada = not senha
        if gerada:
            senha = secrets.token_urlsafe(12)

        usuarios = {}
        criados = 0
        for username, papel in USUARIOS:
            u, novo = Usuario.objects.get_or_create(
                username=username,
                defaults={
                    "email": f"{username}@wipcash.local", "papel": papel,
                    "is_staff": papel == Papel.ADMIN, "is_superuser": papel == Papel.ADMIN,
                },
            )
            if novo:
                u.set_password(senha)  # só para usuários criados agora
                u.save()
                criados += 1
            usuarios[username] = u

        competencia = competencia_atual()
        admin = usuarios["admin"]
        for codigo, nome, sup, coord, lider in LINHAS:
            linha, _ = Linha.objects.get_or_create(
                codigo_sap=codigo,
                defaults={"nome": nome, "supervisor": usuarios[sup], "coordenador": usuarios[coord]},
            )
            OrcamentoMensal.objects.get_or_create(
                linha=linha, competencia=competencia, defaults={"valor": Decimal("5000.00")}
            )
            associar_lider(linha, usuarios[lider], por=admin)

        abrir_mes()

        ontem = timezone.localdate() - timedelta(days=1)
        entradas = [
            ScrapEntrada(
                documento_sap=f"DEMO-{n}", item="1", data=ontem, codigo_linha=codigo,
                material="DEMO", quantidade=Decimal("1"), valor=Decimal(valor),
            )
            for n, (codigo, valor) in enumerate(SCRAPS, start=1)
        ]
        resumo = registrar_scraps(entradas, OrigemScrap.MANUAL, admin)

        self.stdout.write(
            f"Demonstração pronta: {criados} usuários criados, "
            f"{resumo.importadas} scraps lançados, {resumo.duplicadas} já existentes."
        )
        if criados:
            if gerada:
                self.stdout.write(f"Senha de demonstração (mostrada só desta vez): {senha}")
            else:
                self.stdout.write("Senha de demonstração: valor de WIPCASH_DEMO_SENHA.")
