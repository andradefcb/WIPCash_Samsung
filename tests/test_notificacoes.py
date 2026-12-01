from notificacoes.models import EmailEnviado
from notificacoes.services import enviar_email


def test_envia_e_registra(db, mailoutbox):
    r = enviar_email("Assunto", ["a@x.com", "a@x.com", ""], "corpo", motivo="teste", cc=["c@x.com"])
    assert len(mailoutbox) == 1 and mailoutbox[0].to == ["a@x.com"] and mailoutbox[0].cc == ["c@x.com"]
    assert EmailEnviado.objects.get(pk=r.pk).motivo == "teste"


def test_sem_destinatario_nao_envia(db, mailoutbox):
    assert enviar_email("A", [""], "c", motivo="x") is None and mailoutbox == []
    assert EmailEnviado.objects.count() == 0
