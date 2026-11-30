from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from carteiras.models import ResponsavelLinha, TipoLancamento
from carteiras.services import (
    associar_lider,
    lancar,
    linhas_lideradas,
    linhas_visiveis,
    remover_lider,
)


def test_supervisor_troca_lider_e_guarda_historico(db, linha, supervisor, lider, lider_b):
    associar_lider(linha, lider_b, por=supervisor)
    assert linha.lider_atual == lider_b
    antigo = ResponsavelLinha.objects.get(linha=linha, lider=lider)
    assert antigo.fim is not None


def test_supervisor_de_outra_linha_nao_associa(db, linha, supervisor_b, lider_b):
    with pytest.raises(PermissionDenied):
        associar_lider(linha, lider_b, por=supervisor_b)


def test_so_lider_pode_ser_associado(db, linha, supervisor, coordenador):
    with pytest.raises(ValidationError):
        associar_lider(linha, coordenador, por=supervisor)


def test_lider_pode_ter_duas_linhas(db, linha, linha_b, lider, coordenador_b):
    associar_lider(linha_b, lider, por=coordenador_b)
    assert set(linhas_lideradas(lider)) == {linha, linha_b}


def test_linha_sem_lider(db, linha, supervisor):
    remover_lider(linha, por=supervisor)
    assert linha.lider_atual is None
    lancar(linha, Decimal("-10"), TipoLancamento.SCRAP, "s")


def test_associar_mesmo_lider_nao_faz_nada(db, linha, supervisor, lider):
    atual = ResponsavelLinha.objects.get(linha=linha, lider=lider)
    assert associar_lider(linha, lider, por=supervisor) == atual
    assert ResponsavelLinha.objects.filter(linha=linha).count() == 1


def test_remover_sem_permissao(db, linha, lider, supervisor_b):
    with pytest.raises(PermissionDenied):
        remover_lider(linha, por=supervisor_b)
    with pytest.raises(PermissionDenied):
        remover_lider(linha, por=lider)


def test_linhas_visiveis(db, linha, linha_b, admin_user, supervisor, coordenador, lider):
    assert set(linhas_visiveis(admin_user)) == {linha, linha_b}
    assert set(linhas_visiveis(supervisor)) == {linha}
    assert set(linhas_visiveis(coordenador)) == {linha}
    assert set(linhas_visiveis(lider)) == {linha}
