from datetime import date

from django.core.management.base import BaseCommand, CommandError

from carteiras.ciclo import abrir_mes


def _competencia(texto):
    try:
        ano, mes = texto.split("-")
        if len(ano) != 4 or len(mes) != 2:
            raise ValueError
        return date(int(ano), int(mes), 1)
    except ValueError:
        raise CommandError(f"Competência inválida: '{texto}'. Use o formato AAAA-MM.")


class Command(BaseCommand):
    help = "Abre o mês: credita o orçamento de cada linha ativa."

    def add_arguments(self, parser):
        parser.add_argument("--competencia", help="Competência no formato AAAA-MM (padrão: mês atual).")

    def handle(self, *args, **opts):
        competencia = _competencia(opts["competencia"]) if opts["competencia"] else None
        r = abrir_mes(competencia)
        self.stdout.write(f"Linhas creditadas: {len(r.creditadas)}")
        self.stdout.write(f"Linhas sem orçamento: {len(r.sem_orcamento)}")
        for linha in r.sem_orcamento:
            self.stdout.write(f"  - {linha.nome} ({linha.codigo_sap})")
        if not r.aviso_enviado:
            self.stderr.write("ERRO: não foi possível enviar o aviso de linhas sem orçamento aos admins.")
        self.stdout.write(f"Empréstimos pendentes cancelados: {r.emprestimos_cancelados}")
