import re

import pytest

pytestmark = pytest.mark.django_db


def _nav(html):
    return html.split("<nav", 1)[1].split("</nav>", 1)[0]


def _link_ativo(nav):
    m = re.search(r'<a[^>]*aria-current="page"[^>]*>(.*?)</a>', nav, flags=re.S)
    return re.sub(r"<[^>]+>", "", m.group(1)).strip() if m else None


def test_lider_ve_so_suas_opcoes_e_pagina_ativa(client, lider, linha):
    client.force_login(lider)
    nav = _nav(client.get("/linhas/").content.decode())
    assert "Minhas linhas" in _link_ativo(nav)
    assert "Empréstimos" in nav
    for texto in ["Painel", "Associação", "Lançar scrap", "Administração"]:
        assert texto not in nav


def test_extrato_mantem_minhas_linhas_ativo(client, lider, linha):
    client.force_login(lider)
    nav = _nav(client.get(f"/linhas/{linha.pk}/").content.decode())
    assert "Minhas linhas" in _link_ativo(nav)


def test_chefia_ve_painel_ativo_e_sem_menu_admin(client, coordenador, linha):
    client.force_login(coordenador)
    nav = _nav(client.get("/gestao/").content.decode())
    assert "Painel" in _link_ativo(nav)
    for texto in ["Associação", "Lançar scrap", "Empréstimos"]:
        assert texto in nav
    assert "Administração" not in nav and "Importar scrap" not in nav


def test_admin_tem_menu_administracao_agrupado(client, admin_user, linha):
    client.force_login(admin_user)
    nav = _nav(client.get("/scrap/importar/").content.decode())
    menu = nav.split('id="menu-admin"', 1)[1].split("</ul>", 1)[0]
    for texto in ["Importar scrap", "Ajuste de saldo", "Painel técnico"]:
        assert texto in menu
    assert "Administração" in _link_ativo(nav)  # a seção ativa é a do menu suspenso


def test_usuario_mostra_iniciais_nome_e_papel(client, coordenador, linha):
    coordenador.first_name, coordenador.last_name = "Ana", "Souza"
    coordenador.save()
    client.force_login(coordenador)
    nav = _nav(client.get("/gestao/").content.decode())
    assert 'class="wc-avatar' in nav and ">A<" in nav
    assert "Ana Souza" in nav and "Coordenador" in nav
    assert 'action="/conta/logout/"' in nav
