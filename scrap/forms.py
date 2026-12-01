from decimal import Decimal

from django import forms

from carteiras.services import linhas_visiveis
from core.permissions import e_admin

from .services import ScrapEntrada


class ScrapManualForm(forms.Form):
    linha = forms.ModelChoiceField(label="Linha", queryset=None)
    documento_sap = forms.CharField(label="Documento SAP", max_length=40)
    item = forms.CharField(label="Item", max_length=20)
    data = forms.DateField(label="Data", widget=forms.DateInput(attrs={"type": "date"}))
    material = forms.CharField(label="Material", max_length=60)
    quantidade = forms.DecimalField(
        label="Quantidade", max_digits=14, decimal_places=3, min_value=Decimal("0.001"),
    )
    valor = forms.DecimalField(
        label="Valor (US$)", max_digits=14, decimal_places=2, required=False,
        min_value=Decimal("0.01"),
        help_text="Opcional: se vazio, usa o preço cadastrado do material.",
    )
    ordem = forms.CharField(label="Ordem", max_length=40, required=False)
    # Só existe para o admin (ajustes e estornos são dele); removido no __init__ para os demais.
    estorno = forms.BooleanField(label="Estorno", required=False)

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["linha"].queryset = linhas_visiveis(usuario).filter(ativa=True)
        if not e_admin(usuario):
            del self.fields["estorno"]
        for nome, campo in self.fields.items():
            if nome != "estorno":
                campo.widget.attrs.setdefault("class", "form-control")
        self.fields["linha"].widget.attrs["class"] = "form-select"
        if self.permite_estorno:
            self.fields["estorno"].widget.attrs["class"] = "form-check-input"

    @property
    def permite_estorno(self) -> bool:
        return "estorno" in self.fields

    def para_entrada(self) -> ScrapEntrada:
        d = self.cleaned_data
        return ScrapEntrada(
            documento_sap=d["documento_sap"], item=d["item"], data=d["data"],
            codigo_linha=d["linha"].codigo_sap, material=d["material"],
            quantidade=d["quantidade"], valor=d["valor"], ordem=d["ordem"],
            estorno=bool(self.permite_estorno and d.get("estorno")),
        )


class ImportarArquivoForm(forms.Form):
    arquivo = forms.FileField(label="Planilha do SAP (.xlsx ou .csv)")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["arquivo"].widget.attrs["class"] = "form-control"


ROTULOS_CAMPOS = {
    "documento_sap": "Documento SAP", "item": "Item", "data": "Data",
    "codigo_linha": "Código da linha", "material": "Material",
    "quantidade": "Quantidade", "valor": "Valor", "tipo_movimento": "Tipo de movimento",
    "ordem": "Ordem",
}


class MapeamentoForm(forms.Form):
    """Um select por campo, com as colunas do arquivo como opções."""

    def __init__(self, *args, cabecalho, salvo, **kwargs):
        from .planilha import CAMPOS_OBRIGATORIOS, CAMPOS_OPCIONAIS

        super().__init__(*args, **kwargs)
        colunas = [c for c in cabecalho if c.strip()]
        presentes = {c.strip().casefold(): c for c in colunas}
        for campo in CAMPOS_OBRIGATORIOS + CAMPOS_OPCIONAIS:
            obrigatorio = campo in CAMPOS_OBRIGATORIOS
            opcoes = [(c, c) for c in colunas]
            opcoes.insert(0, ("", "— escolha —" if obrigatorio else "— não mapear —"))
            self.fields[campo] = forms.ChoiceField(
                label=ROTULOS_CAMPOS[campo], choices=opcoes, required=obrigatorio,
                initial=presentes.get((salvo.get(campo) or "").strip().casefold(), ""),
                error_messages={"required": "Campo obrigatório: escolha uma coluna."},
                widget=forms.Select(attrs={"class": "form-select"}),
            )
