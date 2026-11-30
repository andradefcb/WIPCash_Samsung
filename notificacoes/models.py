from django.db import models


class EmailEnviado(models.Model):
    assunto = models.CharField("assunto", max_length=255)
    destinatarios = models.TextField("destinatários", help_text="Separados por vírgula.")
    corpo = models.TextField("corpo")
    motivo = models.CharField("motivo", max_length=100)
    criado_em = models.DateTimeField("criado em", auto_now_add=True)

    class Meta:
        verbose_name = "e-mail enviado"
        verbose_name_plural = "e-mails enviados"
        ordering = ["-criado_em", "-id"]

    def __str__(self):
        return f"{self.assunto} ({self.motivo})"
