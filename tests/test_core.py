from decimal import Decimal

import pytest

from core.models import Papel, Usuario
from core.permissions import e_admin
from core.templatetags.dinheiro import usd


def test_usuario_tem_papel(db):
    u = Usuario.objects.create_user("ana", email="ana@x.com", password="x", papel=Papel.LIDER)
    assert u.papel == "lider"


def test_e_admin(db, admin_user, lider):
    assert e_admin(admin_user) and not e_admin(lider)


@pytest.mark.parametrize("valor,esperado", [
    (Decimal("1234.5"), "US$ 1.234,50"),
    (Decimal("-0.1"), "US$ -0,10"),
    (Decimal("0"), "US$ 0,00"),
    (Decimal("-1234.5"), "US$ -1.234,50"),
])
def test_filtro_usd(valor, esperado):
    assert usd(valor) == esperado
