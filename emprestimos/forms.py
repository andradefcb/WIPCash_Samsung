from decimal import Decimal

from django import forms

from carteiras.models import Linha
from carteiras.services import saldo
from core.templatetags.dinheiro import usd


class CredoraChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.nome} — saldo {usd(saldo(obj))}"


class PedidoForm(forms.Form):
    credora = CredoraChoiceField(queryset=Linha.objects.none(), label="Linha credora")
    valor = forms.DecimalField(
        label="Valor (US$)", max_digits=14, decimal_places=2, min_value=Decimal("0.01")
    )
    motivo = forms.CharField(label="Motivo", widget=forms.Textarea(attrs={"rows": 3}))

    def __init__(self, *args, solicitante, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["credora"].queryset = (
            Linha.objects.filter(ativa=True).exclude(pk=solicitante.pk).order_by("nome")
        )
