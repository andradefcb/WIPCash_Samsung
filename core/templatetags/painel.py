from django import template

from carteiras.painel import faixa_consumo as _faixa_consumo

register = template.Library()


@register.filter
def faixa_consumo(pct):
    """{{ pct|faixa_consumo }} → "positivo" | "alerta" | "negativo" | "sem"."""
    return _faixa_consumo(pct)



@register.filter
def largura_barra(pct):
    """Largura da barra de consumo em %, limitada a 0–100 (sem orçamento = 100, barra cinza)."""
    if pct is None:
        return 100
    return max(0, min(int(pct), 100))
