import io
from datetime import date
from decimal import Decimal

import openpyxl
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from carteiras.services import saldo
from scrap.models import ConfiguracaoImportacao, Importacao, RegistroScrap, StatusImportacao

CAB = ["Doc", "Item", "Data", "Linha", "Material", "Qtd", "Valor"]
MAP = {
    "documento_sap": "Doc", "item": "Item", "data": "Data", "codigo_linha": "Linha",
    "material": "Material", "quantidade": "Qtd", "valor": "Valor",
}


@pytest.fixture(autouse=True)
def midia(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def xlsx(linhas, nome="scrap.xlsx"):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(CAB)
    for l in linhas:
        ws.append(l)
    buf = io.BytesIO()
    wb.save(buf)
    return SimpleUploadedFile(nome, buf.getvalue())


def linhas_ok():
    hoje = date.today()
    return [
        ["4900001", "1", hoje, "L01", "MAT-1", 1, 100],
        ["4900002", "1", hoje, "L01", "MAT-1", 1, 50],
        ["4900003", "1", hoje, "L99", "MAT-1", 1, 10],
    ]


@pytest.fixture
def adm(client, admin_user):
    client.force_login(admin_user)
    return client


def salvar_mapeamento(m=MAP):
    c = ConfiguracaoImportacao.obter()
    c.mapeamento = m
    c.save()


def enviar(client, linhas=None, nome="scrap.xlsx"):
    return client.post(reverse("scrap:importar"), {"arquivo": xlsx(linhas_ok() if linhas is None else linhas, nome)})


def test_upload_sem_mapeamento_pede_mapeamento(adm, linha):
    r = enviar(adm)
    imp = Importacao.objects.get()
    assert r.status_code == 302 and r["Location"] == reverse("scrap:mapeamento", args=[imp.pk])
    assert imp.status == StatusImportacao.PREVIA


def test_upload_com_mapeamento_vai_para_previa(adm, linha):
    salvar_mapeamento()
    r = enviar(adm)
    imp = Importacao.objects.get()
    assert r["Location"] == reverse("scrap:previa", args=[imp.pk])


def test_mapeamento_salva_e_segue(adm, linha):
    enviar(adm)
    imp = Importacao.objects.get()
    url = reverse("scrap:mapeamento", args=[imp.pk])
    html = adm.get(url).content.decode()
    assert html.count("<select") == 9 and "Doc" in html
    r = adm.post(url, {k: v for k, v in MAP.items()})
    assert r["Location"] == reverse("scrap:previa", args=[imp.pk])
    assert ConfiguracaoImportacao.obter().mapeamento["documento_sap"] == "Doc"


def test_mapeamento_obrigatorio_faltando(adm, linha):
    enviar(adm)
    imp = Importacao.objects.get()
    dados = {k: v for k, v in MAP.items() if k != "material"}
    r = adm.post(reverse("scrap:mapeamento", args=[imp.pk]), dados)
    assert r.status_code == 200 and "obrigat" in r.content.decode().lower()
    assert ConfiguracaoImportacao.obter().mapeamento == {}


def test_previa_nao_grava_nada(adm, linha):
    salvar_mapeamento()
    enviar(adm)
    imp = Importacao.objects.get()
    r = adm.get(reverse("scrap:previa", args=[imp.pk]))
    html = r.content.decode()
    assert r.status_code == 200 and "Confirmar importação" in html
    assert "L99" in html or "não cadastrada" in html
    assert "US$ 150,00" in html
    assert RegistroScrap.objects.count() == 0 and saldo(linha) == Decimal("0")


def test_confirmar_debita_e_registra_resumo(adm, linha):
    salvar_mapeamento()
    enviar(adm)
    imp = Importacao.objects.get()
    r = adm.post(reverse("scrap:confirmar", args=[imp.pk]))
    assert r["Location"] == reverse("scrap:historico")
    imp.refresh_from_db()
    assert imp.status == StatusImportacao.CONFIRMADA
    assert imp.resumo["importadas"] == 2 and imp.resumo["duplicadas"] == 0
    assert len(imp.resumo["erros"]) == 1 and imp.resumo["erros"][0]["numero_linha"] == 4
    assert saldo(linha) == Decimal("-150.00")
    assert "scrap.xlsx" in adm.get(reverse("scrap:historico")).content.decode()


def test_confirmar_duas_vezes_nao_duplica(adm, linha):
    salvar_mapeamento()
    enviar(adm)
    imp = Importacao.objects.get()
    adm.post(reverse("scrap:confirmar", args=[imp.pk]))
    r = adm.post(reverse("scrap:confirmar", args=[imp.pk]), follow=True)
    assert saldo(linha) == Decimal("-150.00") and RegistroScrap.objects.count() == 2
    assert "já confirmada" in r.content.decode()


def test_confirmar_exige_post(adm, linha):
    salvar_mapeamento()
    enviar(adm)
    imp = Importacao.objects.get()
    assert adm.get(reverse("scrap:confirmar", args=[imp.pk])).status_code == 405


def test_mesmo_arquivo_em_nova_importacao_tudo_duplicado(adm, linha):
    salvar_mapeamento()
    enviar(adm)
    adm.post(reverse("scrap:confirmar", args=[Importacao.objects.get().pk]))
    enviar(adm)
    imp2 = Importacao.objects.order_by("-id").first()
    html = adm.get(reverse("scrap:previa", args=[imp2.pk])).content.decode()
    assert "Confirmar importação" not in html
    adm.post(reverse("scrap:confirmar", args=[imp2.pk]))
    imp2.refresh_from_db()
    assert imp2.resumo["duplicadas"] == 2 and imp2.resumo["importadas"] == 0
    assert saldo(linha) == Decimal("-150.00")


def test_formato_invalido_mostra_erro(adm, linha):
    r = adm.post(reverse("scrap:importar"), {"arquivo": SimpleUploadedFile("a.txt", b"x")})
    assert r.status_code == 200 and "Formato não suportado" in r.content.decode()
    assert Importacao.objects.count() == 0


def test_arquivo_corrompido_mostra_erro(adm, linha):
    r = adm.post(reverse("scrap:importar"), {"arquivo": SimpleUploadedFile("a.xlsx", b"lixo")})
    assert "corrompido" in r.content.decode() and Importacao.objects.count() == 0


def test_erro_de_leitura_aparece_na_previa(adm, linha):
    salvar_mapeamento()
    enviar(adm, [["4900001", "1", "xx", "L01", "MAT-1", 1, 100]])
    imp = Importacao.objects.get()
    html = adm.get(reverse("scrap:previa", args=[imp.pk])).content.decode()
    assert "Linha 2" in html and "Confirmar importação" not in html


def test_supervisor_nao_importa(client, supervisor, admin_user, linha):
    imp = Importacao.objects.create(arquivo="x.xlsx", nome_original="x.xlsx", enviado_por=admin_user)
    client.force_login(supervisor)
    for nome, args in [("importar", []), ("historico", []), ("mapeamento", [imp.pk]), ("previa", [imp.pk])]:
        assert client.get(reverse(f"scrap:{nome}", args=args)).status_code == 403
    assert client.post(reverse("scrap:confirmar", args=[imp.pk])).status_code == 403
