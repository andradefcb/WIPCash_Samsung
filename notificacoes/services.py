from django.conf import settings
from django.core.mail import EmailMessage

from .models import EmailEnviado


def _limpar(enderecos):
    vistos = []
    for e in enderecos or []:
        e = (e or "").strip()
        if e and e not in vistos:
            vistos.append(e)
    return vistos


def enviar_email(assunto, destinatarios, corpo, motivo, cc=None):
    """Envia o e-mail e o registra em EmailEnviado.

    Remove vazios e duplicados de destinatarios e cc. Se não sobrar nenhum
    destinatário, não envia nada e retorna None.
    """
    para = _limpar(destinatarios)
    if not para:
        return None
    copia = [e for e in _limpar(cc) if e not in para]
    EmailMessage(
        subject=assunto,
        body=corpo,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=para,
        cc=copia,
    ).send()
    return EmailEnviado.objects.create(
        assunto=assunto,
        destinatarios=", ".join(para + copia),
        corpo=corpo,
        motivo=motivo,
    )
