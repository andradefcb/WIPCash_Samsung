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
