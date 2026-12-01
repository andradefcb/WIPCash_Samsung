from datetime import date
from decimal import Decimal

import pytest

from carteiras.models import Lancamento, Linha, TipoLancamento
from carteiras.services import lancar, remover_lider, saldo
from core.models import Papel, Usuario
from emprestimos import services
from emprestimos.models import Decisao, PedidoEmprestimo, StatusPedido
from emprestimos.services import (
    EmprestimoErro,
    aprovadores_necessarios,
    aprovadores_pendentes,
    cancelar,
    cancelar_pendentes_antes_de,
    decidir_chefia,
    pedidos_para_acao,
    pedir,
    responder_credor,
)
from notificacoes.models import EmailEnviado

ORCAMENTO, SCRAP = TipoLancamento.ORCAMENTO, TipoLancamento.SCRAP


@pytest.fixture
def credora_com_saldo(linha_b):
    lancar(linha_b, Decimal("500"), ORCAMENTO, "o")
    return linha_b


@pytest.fixture
def aceito(linha, credora_com_saldo, lider, lider_b):
    p = pedir(linha, credora_com_saldo, Decimal("200"), "cobrir scrap", por=lider)
    responder_credor(p, lider_b, aceita=True)
    return p


def test_fluxo_completo_transfere(db, linha, linha_b, lider, lider_b, supervisor, coordenador,
                                  supervisor_b, coordenador_b):
    lancar(linha_b, Decimal("500"), ORCAMENTO, "o")
    p = pedir(linha, linha_b, Decimal("200"), "cobrir scrap", por=lider)
    responder_credor(p, lider_b, aceita=True)
    for u in (supervisor, coordenador, supervisor_b):
        decidir_chefia(p, u, aprova=True)
    assert saldo(linha) == 0  # ainda falta coordenador_b
    decidir_chefia(p, coordenador_b, aprova=True)
    p.refresh_from_db()
    assert p.status == "APROVADO" and saldo(linha) == Decimal("200.00") and saldo(linha_b) == Decimal("300.00")
    assert p.concluido_em is not None
    lancs = Lancamento.objects.filter(referencia=f"emprestimo:{p.id}")
    assert {(l.linha_id, l.tipo, l.valor) for l in lancs} == {
        (linha_b.id, TipoLancamento.EMPRESTIMO_CONCEDIDO, Decimal("-200.00")),
        (linha.id, TipoLancamento.EMPRESTIMO_RECEBIDO, Decimal("200.00")),
    }
    assert Decisao.objects.filter(pedido=p, etapa="CHEFIA", aprovado=True).count() == 4
    assert Decisao.objects.filter(pedido=p, etapa="CREDOR", aprovado=True).count() == 1


def test_mesma_chefia_aprova_uma_vez(db, linha, linha_b, coordenador, supervisor, supervisor_b, lider, lider_b):
    linha_b.coordenador = coordenador
    linha_b.save()
    lancar(linha_b, Decimal("500"), ORCAMENTO, "o")
    p = pedir(linha, linha_b, Decimal("200"), "m", por=lider)
    responder_credor(p, lider_b, aceita=True)
    assert aprovadores_necessarios(p) == {supervisor, coordenador, supervisor_b}
    decidir_chefia(p, coordenador, aprova=True)
    decidir_chefia(p, supervisor, aprova=True)
    assert aprovadores_pendentes(p) == {supervisor_b}
    decidir_chefia(p, supervisor_b, aprova=True)
    p.refresh_from_db()
    assert p.status == StatusPedido.APROVADO
    assert saldo(linha) == Decimal("200.00")


def test_rejeicao_encerra(db, linha, linha_b, aceito, supervisor, supervisor_b, coordenador):
    decidir_chefia(aceito, supervisor, aprova=True)
    decidir_chefia(aceito, supervisor_b, aprova=False, comentario="sem justificativa")
    aceito.refresh_from_db()
    assert aceito.status == StatusPedido.REJEITADO and aceito.concluido_em is not None
    assert saldo(linha) == 0 and saldo(linha_b) == Decimal("500.00")
    with pytest.raises(EmprestimoErro):
        decidir_chefia(aceito, coordenador, aprova=True)


def test_credor_recusa(db, linha, credora_com_saldo, lider, lider_b, supervisor):
    p = pedir(linha, credora_com_saldo, Decimal("100"), "m", por=lider)
    responder_credor(p, lider_b, aceita=False, comentario="preciso do saldo")
    p.refresh_from_db()
    assert p.status == StatusPedido.RECUSADO and p.concluido_em is not None
    d = Decisao.objects.get(pedido=p)
    assert (d.etapa, d.aprovado, d.usuario, d.comentario) == ("CREDOR", False, lider_b, "preciso do saldo")
    with pytest.raises(EmprestimoErro):
        decidir_chefia(p, supervisor, aprova=True)
    with pytest.raises(EmprestimoErro):
        responder_credor(p, lider_b, aceita=True)


def test_so_lider_da_credora_responde(db, linha, credora_com_saldo, lider, supervisor_b):
    p = pedir(linha, credora_com_saldo, Decimal("100"), "m", por=lider)
    for u in (lider, supervisor_b):
        with pytest.raises(EmprestimoErro):
            responder_credor(p, u, aceita=True)
    p.refresh_from_db()
    assert p.status == StatusPedido.AGUARDANDO_CREDOR
    assert not Decisao.objects.exists()


def test_chefia_nao_aprova_antes_do_credor(db, linha, credora_com_saldo, lider, supervisor):
    p = pedir(linha, credora_com_saldo, Decimal("100"), "m", por=lider)
    with pytest.raises(EmprestimoErro):
        decidir_chefia(p, supervisor, aprova=True)


def test_nao_aprova_duas_vezes(db, aceito, supervisor):
    decidir_chefia(aceito, supervisor, aprova=True)
    with pytest.raises(EmprestimoErro):
        decidir_chefia(aceito, supervisor, aprova=True)
    assert Decisao.objects.filter(pedido=aceito, etapa="CHEFIA").count() == 1


def test_estranho_nao_aprova(db, aceito):
    estranho = Usuario.objects.create_user("estranho", email="estranho@x.com", papel=Papel.SUPERVISOR)
    with pytest.raises(EmprestimoErro):
        decidir_chefia(aceito, estranho, aprova=True)
    assert not Decisao.objects.filter(etapa="CHEFIA").exists()


def test_lider_de_outra_linha_nao_pede(db, linha, credora_com_saldo, lider_b):
    with pytest.raises(EmprestimoErro):
        pedir(linha, credora_com_saldo, Decimal("100"), "m", por=lider_b)
    assert not PedidoEmprestimo.objects.exists()


def test_nao_pede_para_a_propria_linha(db, linha, lider):
    lancar(linha, Decimal("500"), ORCAMENTO, "o")
    with pytest.raises(EmprestimoErro):
        pedir(linha, linha, Decimal("100"), "m", por=lider)


@pytest.mark.parametrize("valor", ["0", "-10", "0.001"])
def test_valor_precisa_ser_positivo(db, linha, credora_com_saldo, lider, valor):
    with pytest.raises(EmprestimoErro):
        pedir(linha, credora_com_saldo, Decimal(valor), "m", por=lider)


def test_valor_arredondado_para_centavos(db, linha, credora_com_saldo, lider):
    p = pedir(linha, credora_com_saldo, Decimal("10.006"), "m", por=lider)
    p.refresh_from_db()
    assert p.valor == Decimal("10.01")


def test_valor_maior_que_saldo_da_credora(db, linha, credora_com_saldo, lider):
    with pytest.raises(EmprestimoErro):
        pedir(linha, credora_com_saldo, Decimal("500.01"), "m", por=lider)
    assert not PedidoEmprestimo.objects.exists()


def test_credora_sem_lider_nao_recebe_pedido(db, linha, credora_com_saldo, lider, admin_user):
    remover_lider(credora_com_saldo, por=admin_user)
    with pytest.raises(EmprestimoErro):
        pedir(linha, credora_com_saldo, Decimal("100"), "m", por=lider)


def test_pedido_guarda_competencia_e_autor(db, linha, credora_com_saldo, lider):
    p = pedir(linha, credora_com_saldo, Decimal("100"), "m", por=lider)
    assert p.competencia == services.competencia_atual()
    assert p.criado_por == lider and p.status == StatusPedido.AGUARDANDO_CREDOR


def test_saldo_caiu_antes_da_ultima_aprovacao(db, linha, linha_b, aceito, supervisor, coordenador,
                                               supervisor_b, coordenador_b):
    for u in (supervisor, coordenador, supervisor_b):
        decidir_chefia(aceito, u, aprova=True)
    lancar(linha_b, Decimal("-400"), SCRAP, "scrap")  # credora fica com 100
    with pytest.raises(EmprestimoErro, match="Saldo da linha credora insuficiente no momento"):
        decidir_chefia(aceito, coordenador_b, aprova=True)
    aceito.refresh_from_db()
    assert aceito.status == StatusPedido.AGUARDANDO_APROVACAO
    assert saldo(linha) == 0 and saldo(linha_b) == Decimal("100.00")
    assert not Decisao.objects.filter(usuario=coordenador_b).exists()
    assert aprovadores_pendentes(aceito) == {coordenador_b}


def test_aprovacao_com_objeto_desatualizado_nao_transfere_de_novo(
        db, linha, linha_b, aceito, supervisor, coordenador, supervisor_b, coordenador_b):
    for u in (supervisor, coordenador, supervisor_b):
        decidir_chefia(aceito, u, aprova=True)
    copia = PedidoEmprestimo.objects.get(pk=aceito.pk)  # ainda AGUARDANDO_APROVACAO em memória
    decidir_chefia(aceito, coordenador_b, aprova=True)
    assert copia.status == StatusPedido.AGUARDANDO_APROVACAO
    with pytest.raises(EmprestimoErro):
        decidir_chefia(copia, coordenador_b, aprova=True)
    assert Lancamento.objects.filter(referencia=f"emprestimo:{aceito.id}").count() == 2
    assert saldo(linha) == Decimal("200.00") and saldo(linha_b) == Decimal("300.00")


def test_decidir_trava_pedido_e_depois_linhas_em_ordem(db, linha, linha_b, aceito, monkeypatch,
                                                        supervisor, coordenador, supervisor_b, coordenador_b):
    for u in (supervisor, coordenador, supervisor_b):
        decidir_chefia(aceito, u, aprova=True)
    eventos = []
    qs_cls = PedidoEmprestimo.objects.none().__class__
    original = qs_cls.select_for_update

    def espiao(self, *a, **k):
        eventos.append(self.model.__name__)
        return original(self, *a, **k)

    monkeypatch.setattr(qs_cls, "select_for_update", espiao)
    get_original = qs_cls.get

    def get_espiao(self, *a, **k):
        if self.model is Linha and self.query.select_for_update:
            eventos.append(("Linha", k.get("pk")))
        return get_original(self, *a, **k)

    monkeypatch.setattr(qs_cls, "get", get_espiao)
    decidir_chefia(aceito, coordenador_b, aprova=True)
    assert eventos[0] == "PedidoEmprestimo"
    travas = [e for e in eventos if isinstance(e, tuple)]
    assert travas[:2] == [("Linha", min(linha.pk, linha_b.pk)), ("Linha", max(linha.pk, linha_b.pk))]


def test_cancelar_pelo_solicitante(db, linha, credora_com_saldo, lider, lider_b, supervisor):
    p = pedir(linha, credora_com_saldo, Decimal("100"), "m", por=lider)
    with pytest.raises(EmprestimoErro):
        cancelar(p, lider_b)
    cancelar(p, lider)
    p.refresh_from_db()
    assert p.status == StatusPedido.CANCELADO and p.concluido_em is not None
    with pytest.raises(EmprestimoErro):
        cancelar(p, lider)
    with pytest.raises(EmprestimoErro):
        responder_credor(p, lider_b, aceita=True)


def test_cancelar_aguardando_aprovacao(db, aceito, lider, supervisor):
    cancelar(aceito, lider)
    aceito.refresh_from_db()
    assert aceito.status == StatusPedido.CANCELADO
    with pytest.raises(EmprestimoErro):
        decidir_chefia(aceito, supervisor, aprova=True)


def test_nao_cancela_aprovado(db, aceito, lider, supervisor, coordenador, supervisor_b, coordenador_b):
    for u in (supervisor, coordenador, supervisor_b, coordenador_b):
        decidir_chefia(aceito, u, aprova=True)
    with pytest.raises(EmprestimoErro):
        cancelar(aceito, lider)


def test_cancelar_pendentes_antes_de(db, linha, credora_com_saldo, lider, lider_b, supervisor, coordenador,
                                     supervisor_b, coordenador_b):
    antigo_credor = pedir(linha, credora_com_saldo, Decimal("10"), "a", por=lider)
    antigo_aprov = pedir(linha, credora_com_saldo, Decimal("20"), "b", por=lider)
    responder_credor(antigo_aprov, lider_b, aceita=True)
    antigo_aprovado = pedir(linha, credora_com_saldo, Decimal("30"), "c", por=lider)
    responder_credor(antigo_aprovado, lider_b, aceita=True)
    for u in (supervisor, coordenador, supervisor_b, coordenador_b):
        decidir_chefia(antigo_aprovado, u, aprova=True)
    atual = pedir(linha, credora_com_saldo, Decimal("40"), "d", por=lider)
    PedidoEmprestimo.objects.exclude(pk=atual.pk).update(competencia=date(2026, 10, 1))
    atual.competencia = date(2026, 11, 1)
    atual.save()

    assert cancelar_pendentes_antes_de(date(2026, 11, 1)) == 2

    status = dict(PedidoEmprestimo.objects.values_list("pk", "status"))
    assert status[antigo_credor.pk] == status[antigo_aprov.pk] == StatusPedido.CANCELADO
    assert status[antigo_aprovado.pk] == StatusPedido.APROVADO
    assert status[atual.pk] == StatusPedido.AGUARDANDO_CREDOR
    cancelados = Decisao.objects.filter(etapa="CANCELAMENTO")
    assert {d.pedido_id for d in cancelados} == {antigo_credor.pk, antigo_aprov.pk}
    assert all(d.comentario == "Cancelado na virada do mês" and d.usuario is None for d in cancelados)
    assert cancelar_pendentes_antes_de(date(2026, 11, 1)) == 0


def test_pedidos_para_acao(db, linha, credora_com_saldo, lider, lider_b, supervisor, coordenador,
                           supervisor_b, coordenador_b):
    p1 = pedir(linha, credora_com_saldo, Decimal("10"), "a", por=lider)
    p2 = pedir(linha, credora_com_saldo, Decimal("20"), "b", por=lider)
    responder_credor(p2, lider_b, aceita=True)
    decidir_chefia(p2, supervisor, aprova=True)

    def ids(u):
        qs = pedidos_para_acao(u)
        assert hasattr(qs, "filter")
        return set(qs.values_list("pk", flat=True))

    assert ids(lider_b) == {p1.pk}
    assert ids(lider) == set()
    assert ids(supervisor) == set()  # já aprovou p2
    assert ids(coordenador) == ids(supervisor_b) == ids(coordenador_b) == {p2.pk}
    decidir_chefia(p2, coordenador, aprova=False)
    assert ids(supervisor_b) == set()


# ---------- e-mails ----------

def test_email_pedido_vai_ao_lider_da_credora(db, linha, linha_b, lider, lider_b, mailoutbox,
                                               django_capture_on_commit_callbacks):
    lancar(linha_b, Decimal("2000"), ORCAMENTO, "o")
    with django_capture_on_commit_callbacks(execute=True):
        p = pedir(linha, linha_b, Decimal("1234.5"), "cobrir scrap", por=lider)
    assert len(mailoutbox) == 1
    m = mailoutbox[0]
    assert m.to == [lider_b.email]
    assert m.subject.startswith("[WIP Cash]")
    assert "US$ 1.234,50" in m.body and "cobrir scrap" in m.body
    assert "Linha 1" in m.body and "Linha 2" in m.body
    assert f"/emprestimos/{p.id}/" in m.body
    assert EmailEnviado.objects.get().motivo == "emprestimo_pedido"


def test_email_aceite_vai_aos_aprovadores(db, linha, credora_com_saldo, lider, lider_b, supervisor,
                                          coordenador, supervisor_b, coordenador_b, mailoutbox,
                                          django_capture_on_commit_callbacks):
    p = pedir(linha, credora_com_saldo, Decimal("100"), "m", por=lider)
    with django_capture_on_commit_callbacks(execute=True):
        responder_credor(p, lider_b, aceita=True)
    assert len(mailoutbox) == 1
    assert set(mailoutbox[0].to) == {u.email for u in (supervisor, coordenador, supervisor_b, coordenador_b)}
    assert EmailEnviado.objects.get().motivo == "emprestimo_aprovacao"


def test_email_recusa_vai_ao_solicitante(db, linha, credora_com_saldo, lider, lider_b, mailoutbox,
                                         django_capture_on_commit_callbacks):
    p = pedir(linha, credora_com_saldo, Decimal("100"), "m", por=lider)
    with django_capture_on_commit_callbacks(execute=True):
        responder_credor(p, lider_b, aceita=False, comentario="não dá")
    assert mailoutbox[0].to == [lider.email]
    assert "não dá" in mailoutbox[0].body
    assert EmailEnviado.objects.get().motivo == "emprestimo_recusado"


def test_email_rejeicao_vai_ao_solicitante(db, aceito, lider, supervisor, mailoutbox,
                                           django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        decidir_chefia(aceito, supervisor, aprova=False, comentario="sem motivo")
    assert mailoutbox[0].to == [lider.email]
    assert "sem motivo" in mailoutbox[0].body
    assert EmailEnviado.objects.get().motivo == "emprestimo_rejeitado"


def test_email_aprovado_vai_aos_dois_lideres(db, aceito, lider, lider_b, supervisor, coordenador,
                                             supervisor_b, coordenador_b, mailoutbox,
                                             django_capture_on_commit_callbacks):
    for u in (supervisor, coordenador, supervisor_b):
        decidir_chefia(aceito, u, aprova=True)
    with django_capture_on_commit_callbacks(execute=True):
        decidir_chefia(aceito, coordenador_b, aprova=True)
    assert len(mailoutbox) == 1
    assert set(mailoutbox[0].to) == {lider.email, lider_b.email}
    assert "US$ 200,00" in mailoutbox[0].body
    assert EmailEnviado.objects.get().motivo == "emprestimo_aprovado"


def test_falha_de_email_nao_desfaz_aprovacao(db, linha, linha_b, aceito, supervisor, coordenador,
                                             supervisor_b, coordenador_b, monkeypatch, caplog,
                                             django_capture_on_commit_callbacks):
    for u in (supervisor, coordenador, supervisor_b):
        decidir_chefia(aceito, u, aprova=True)

    def falha(*a, **k):
        raise RuntimeError("smtp fora")

    monkeypatch.setattr(services, "enviar_email", falha)
    with django_capture_on_commit_callbacks(execute=True):
        decidir_chefia(aceito, coordenador_b, aprova=True)
    aceito.refresh_from_db()
    assert aceito.status == StatusPedido.APROVADO
    assert saldo(linha) == Decimal("200.00") and saldo(linha_b) == Decimal("300.00")
    assert "Falha ao enviar e-mail" in caplog.text


def _mes_anterior():
    from datetime import timedelta

    return (services.competencia_atual() - timedelta(days=1)).replace(day=1)


@pytest.mark.parametrize("aceita", [True, False])
def test_credor_nao_responde_pedido_de_competencia_anterior(db, linha, credora_com_saldo, lider,
                                                            lider_b, aceita):
    p = pedir(linha, credora_com_saldo, Decimal("100"), "x", por=lider)
    PedidoEmprestimo.objects.filter(pk=p.pk).update(competencia=_mes_anterior())
    with pytest.raises(EmprestimoErro, match="competência anterior"):
        responder_credor(p, lider_b, aceita=aceita)
    p.refresh_from_db()
    assert p.status == StatusPedido.AGUARDANDO_CREDOR
    assert not Decisao.objects.filter(pedido=p).exists()


@pytest.mark.parametrize("aprova", [True, False])
def test_chefia_nao_decide_pedido_de_competencia_anterior(db, linha, linha_b, aceito, supervisor,
                                                          coordenador, supervisor_b, coordenador_b,
                                                          aprova):
    for u in (supervisor, coordenador, supervisor_b):
        decidir_chefia(aceito, u, aprova=True)
    PedidoEmprestimo.objects.filter(pk=aceito.pk).update(competencia=_mes_anterior())
    with pytest.raises(EmprestimoErro, match="competência anterior"):
        decidir_chefia(aceito, coordenador_b, aprova=aprova)
    aceito.refresh_from_db()
    assert aceito.status == StatusPedido.AGUARDANDO_APROVACAO
    assert not Lancamento.objects.filter(referencia=f"emprestimo:{aceito.id}").exists()
    assert saldo(linha) == 0 and saldo(linha_b) == Decimal("500.00")


@pytest.mark.parametrize("inativa", ["solicitante", "credora"])
def test_pedir_recusa_linha_inativa(db, linha, credora_com_saldo, lider, inativa):
    alvo = linha if inativa == "solicitante" else credora_com_saldo
    Linha.objects.filter(pk=alvo.pk).update(ativa=False)
    alvo.refresh_from_db()
    with pytest.raises(EmprestimoErro, match="inativa"):
        pedir(linha, credora_com_saldo, Decimal("10"), "x", por=lider)
    assert not PedidoEmprestimo.objects.exists()
