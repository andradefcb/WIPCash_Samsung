from django import forms

from carteiras.services import linhas_visiveis

from .models import ConfiguracaoImportacao
from .services import ScrapEntrada


class ScrapManualForm(forms.Form):
    linha = forms.ModelChoiceField(label="Linha", queryset=None)
    documento_sap = forms.CharField(label="Documento SAP", max_length=40)
    item = forms.CharField(label="Item", max_length=20)
    data = forms.DateField(label="Data", widget=forms.DateInput(attrs={"type": "date"}))
    material = forms.CharField(label="Material", max_length=60)
    quantidade = forms.DecimalField(label="Quantidade", max_digits=14, decimal_places=3)
    valor = forms.DecimalField(
        label="Valor (US$)", max_digits=14, decimal_places=2, required=False,
        help_text="Opcional: se vazio, usa o preço cadastrado do material.",
    )
    ordem = forms.CharField(label="Ordem", max_length=40, required=False)
    estorno = forms.BooleanField(label="Estorno", required=False)

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["linha"].queryset = linhas_visiveis(usuario).filter(ativa=True)
        for nome, campo in self.fields.items():
            if nome != "estorno":
                campo.widget.attrs.setdefault("class", "form-control")
        self.fields["linha"].widget.attrs["class"] = "form-select"
        self.fields["estorno"].widget.attrs["class"] = "form-check-input"

    def para_entrada(self) -> ScrapEntrada:
        d = self.cleaned_data
        tipo = ""
        if d["estorno"]:
            tipos = [
                t.strip()
                for t in ConfiguracaoImportacao.obter().tipos_movimento_estorno.split(",")
                if t.strip()
            ]
            tipo = tipos[0] if tipos else "552"
        return ScrapEntrada(
            documento_sap=d["documento_sap"], item=d["item"], data=d["data"],
            codigo_linha=d["linha"].codigo_sap, material=d["material"],
            quantidade=d["quantidade"], valor=d["valor"], tipo_movimento=tipo,
            ordem=d["ordem"],
        )
