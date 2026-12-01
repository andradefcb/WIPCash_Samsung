from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def usd(valor):
    """Formata Decimal como 'US$ 1.234,56' (milhar com ponto, decimal com vírgula)."""
    valor = Decimal(valor)
    texto = f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"US$ {texto}"
