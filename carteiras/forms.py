from decimal import Decimal

from django import forms

from core.models import Papel, Usuario

from .models import Linha, OrcamentoMensal
from .services import competencia_de


class _LiderChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return obj.get_full_name() or obj.username


class AssociarLiderForm(forms.Form):
    lider = _LiderChoiceField(
        label="Líder",
        queryset=Usuario.objects.filter(papel=Papel.LIDER, is_active=True).order_by(
            "first_name", "username"
        ),
    )


class AjusteForm(forms.Form):
    linha = forms.ModelChoiceField(
        label="Linha", queryset=Linha.objects.filter(ativa=True).order_by("nome"),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    valor = forms.DecimalField(
        label="Valor (US$)", max_digits=14, decimal_places=2,
        help_text="Positivo credita a carteira; negativo debita.",
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
    )
    justificativa = forms.CharField(
        label="Justificativa", min_length=5, max_length=240,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )

    def clean_valor(self):
        valor = self.cleaned_data["valor"]
        if valor == Decimal("0"):
            raise forms.ValidationError("O valor do ajuste não pode ser zero.")
        return valor


class OrcamentoMensalInlineForm(forms.ModelForm):
    """Form do orçamento no admin: a competência de um orçamento existente não muda."""

    class Meta:
        model = OrcamentoMensal
        fields = ["competencia", "valor"]

    def clean_competencia(self):
        competencia = competencia_de(self.cleaned_data["competencia"])
        if self.instance.pk and competencia != competencia_de(self.instance.competencia):
            raise forms.ValidationError(
                "Não é possível mudar a competência de um orçamento existente; "
                "cadastre um novo orçamento para o outro mês."
            )
        return competencia
