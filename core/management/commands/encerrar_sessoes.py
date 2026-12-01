from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Desconecta todos os usuários (apaga todas as sessões). Usado ao iniciar o sistema."

    def handle(self, *args, **options):
        total, _ = Session.objects.all().delete()
        self.stdout.write(f"{total} sessão(ões) encerrada(s).")
