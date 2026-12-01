from carteiras.models import Linha, ResponsavelLinha


def test_responsavel_linha_e_somente_leitura_no_admin(client, admin_user, linha):
    resp = ResponsavelLinha.objects.get()
    client.force_login(admin_user)
    assert client.get("/admin/carteiras/responsavellinha/").status_code == 200
    assert client.get("/admin/carteiras/responsavellinha/add/").status_code == 403
    assert client.post(f"/admin/carteiras/responsavellinha/{resp.pk}/delete/", {"post": "yes"}).status_code == 403
    r = client.post(f"/admin/carteiras/responsavellinha/{resp.pk}/change/", {"fim": "2026-01-01 00:00"})
    assert r.status_code == 403
    resp.refresh_from_db()
    assert resp.fim is None


def test_supervisor_e_coordenador_so_aceitam_o_papel_certo(db, supervisor, coordenador, lider):
    from django.forms import modelform_factory

    form = modelform_factory(Linha, fields=["supervisor", "coordenador"])()
    assert list(form.fields["supervisor"].queryset) == [supervisor]
    assert list(form.fields["coordenador"].queryset) == [coordenador]
    invalido = modelform_factory(Linha, fields=["nome", "codigo_sap", "supervisor", "coordenador"])(
        {"nome": "X", "codigo_sap": "X1", "supervisor": lider.pk, "coordenador": supervisor.pk}
    )
    assert set(invalido.errors) == {"supervisor", "coordenador"}
