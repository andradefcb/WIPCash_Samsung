from django import template

from emprestimos.services import pedidos_para_acao

register = template.Library()


@register.simple_tag
def pendencias_emprestimo(user):
    """Quantidade de pedidos que aguardam ação do usuário (para o selo do menu)."""
    return pedidos_para_acao(user).count()
