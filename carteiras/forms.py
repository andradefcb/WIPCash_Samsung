from django import forms

from core.models import Papel, Usuario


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
