import pytest

from core.models import Papel, Usuario


def _criar(username, papel, **extra):
    return Usuario.objects.create_user(
        username, email=f"{username}@x.com", password="senha-teste", papel=papel, **extra
    )


@pytest.fixture
def admin_user(db):
    return _criar("admin", Papel.ADMIN, is_staff=True, is_superuser=True)


@pytest.fixture
def supervisor(db):
    return _criar("supervisor", Papel.SUPERVISOR)


@pytest.fixture
def coordenador(db):
    return _criar("coordenador", Papel.COORDENADOR)


@pytest.fixture
def supervisor_b(db):
    return _criar("supervisor_b", Papel.SUPERVISOR)


@pytest.fixture
def coordenador_b(db):
    return _criar("coordenador_b", Papel.COORDENADOR)


@pytest.fixture
def lider(db):
    return _criar("lider", Papel.LIDER)


@pytest.fixture
def lider_b(db):
    return _criar("lider_b", Papel.LIDER)


@pytest.fixture
def linha(db, supervisor, coordenador, lider, admin_user):
    from carteiras.models import Linha
    from carteiras.services import associar_lider

    obj = Linha.objects.create(
        nome="Linha 1", codigo_sap="L01", supervisor=supervisor, coordenador=coordenador
    )
    associar_lider(obj, lider, por=admin_user)
    return obj


@pytest.fixture
def linha_b(db, supervisor_b, coordenador_b, lider_b, admin_user):
    from carteiras.models import Linha
    from carteiras.services import associar_lider

    obj = Linha.objects.create(
        nome="Linha 2", codigo_sap="L02", supervisor=supervisor_b, coordenador=coordenador_b
    )
    associar_lider(obj, lider_b, por=admin_user)
    return obj
