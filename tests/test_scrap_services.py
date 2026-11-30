from datetime import date
from decimal import Decimal

import pytest

from carteiras import services as carteiras_services
from carteiras.models import Lancamento, OrcamentoMensal, TipoLancamento
from carteiras.services import lancar, saldo
from scrap import services as scrap_services
from scrap.models import (
    ConfiguracaoImportacao,
    Importacao,
    OrigemScrap,
    PrecoMaterial,
    RegistroScrap,
)
from scrap.services import ScrapEntrada, StatusEntrada, registrar_scraps, validar

NOV, DEZ = date(2026, 11, 1), date(2026, 12, 1)


def fixar_hoje(monkeypatch, hoje):
    monkeypatch.setattr(scrap_services, "_hoje", lambda: hoje)
    monkeypatch.setattr(carteiras_services, "competencia_atual", lambda: date(hoje.year, hoje.month, 1))


@pytest.fixture(autouse=True)
def hoje_fixo(monkeypatch):
    fixar_hoje(monkeypatch, date(2026, 11, 20))


def entrada(doc="4900001", item="1", data=date(2026, 11, 10), linha="L01", material="MAT-1",
            quantidade=Decimal("1"), valor=None, tipo_movimento="", ordem=""):
    return ScrapEntrada(
        documento_sap=doc, item=item, data=data, codigo_linha=linha, material=material,
        quantidade=quantidade, valor=valor, tipo_movimento=tipo_movimento, ordem=ordem,
    )


def test_debita_scrap(db, linha, admin_user):
    r = registrar_scraps([entrada(valor=Decimal("120.50"))], OrigemScrap.PLANILHA, admin_user)
    assert r.importadas == 1 and saldo(linha) == Decimal("-120.50")
    reg = RegistroScrap.objects.get()
    assert reg.valor == Decimal("120.50") and reg.estorno is False
    assert reg.origem == OrigemScrap.PLANILHA and reg.lancado_por == admin_user
    lanc = Lancamento.objects.get()
    assert lanc.tipo == TipoLancamento.SCRAP and lanc.valor == Decimal("-120.50")
    assert lanc.competencia == NOV and lanc.criado_por == admin_user
    assert lanc.referencia == f"scrap:{reg.pk}"
    assert lanc.descricao == "Scrap MAT-1 — doc 4900001/1"


def test_reimportar_nao_cobra_de_novo(db, linha, admin_user):
    registrar_scraps([entrada(doc="4900001", item="1", valor=Decimal("10"))], OrigemScrap.MANUAL, admin_user)
    r = registrar_scraps([entrada(doc="4900001", item="1", valor=Decimal("10"))], OrigemScrap.PLANILHA, admin_user)
    assert r.duplicadas == 1 and saldo(linha) == Decimal("-10.00")
    assert r.importadas == 0 and r.erros == []


def test_repetido_no_mesmo_lote(db, linha, admin_user):
    e = entrada(valor=Decimal("10"))
    r = registrar_scraps([e, entrada(valor=Decimal("10"))], OrigemScrap.PLANILHA, admin_user)
    assert r.importadas == 1 and r.duplicadas == 1
    assert saldo(linha) == Decimal("-10.00")


def test_documento_e_item_normalizados_com_strip(db, linha, admin_user):
    registrar_scraps([entrada(doc=" 4900001 ", item=" 1", valor=Decimal("10"))], OrigemScrap.MANUAL, admin_user)
    reg = RegistroScrap.objects.get()
    assert (reg.documento_sap, reg.item) == ("4900001", "1")
    r = registrar_scraps([entrada(doc="4900001", item="1 ", valor=Decimal("10"))], OrigemScrap.PLANILHA, admin_user)
    assert r.duplicadas == 1 and saldo(linha) == Decimal("-10.00")


def test_valor_pela_tabela_de_precos(db, linha, admin_user):
    PrecoMaterial.objects.create(material="MAT-1", preco_unitario=Decimal("2.0"), valido_desde=date(2026, 9, 1))
    PrecoMaterial.objects.create(material="MAT-1", preco_unitario=Decimal("3.0"), valido_desde=date(2026, 11, 1))
    r = registrar_scraps(
        [entrada(quantidade=Decimal("4"), data=date(2026, 10, 15))], OrigemScrap.PLANILHA, admin_user
    )
    assert r.importadas == 1
    assert RegistroScrap.objects.get().valor == Decimal("8.00")
    assert saldo(linha) == Decimal("-8.00")


def test_preco_arredonda_half_up(db, linha, admin_user):
    PrecoMaterial.objects.create(material="MAT-1", preco_unitario=Decimal("2.0050"), valido_desde=date(2026, 1, 1))
    registrar_scraps([entrada(quantidade=Decimal("1"))], OrigemScrap.PLANILHA, admin_user)
    assert RegistroScrap.objects.get().valor == Decimal("2.01")


def test_preco_valido_desde_o_proprio_dia(db, linha, admin_user):
    PrecoMaterial.objects.create(material="MAT-1", preco_unitario=Decimal("2"), valido_desde=date(2026, 9, 1))
    PrecoMaterial.objects.create(material="MAT-1", preco_unitario=Decimal("5"), valido_desde=date(2026, 11, 10))
    registrar_scraps([entrada(quantidade=Decimal("2"), data=date(2026, 11, 10))], OrigemScrap.PLANILHA, admin_user)
    assert RegistroScrap.objects.get().valor == Decimal("10.00")


def test_sem_preco_e_erro(db, linha, admin_user):
    PrecoMaterial.objects.create(material="MAT-1", preco_unitario=Decimal("2"), valido_desde=date(2026, 1, 1))
    r = registrar_scraps([entrada(material="MAT-9")], OrigemScrap.PLANILHA, admin_user)
    assert r.importadas == 0 and len(r.erros) == 1
    assert r.erros[0].status == StatusEntrada.ERRO
    assert r.erros[0].motivo == "Material 'MAT-9' sem preço cadastrado"
    assert saldo(linha) == Decimal("0.00")
    assert RegistroScrap.objects.count() == 0


def test_preco_so_futuro_e_erro(db, linha, admin_user):
    PrecoMaterial.objects.create(material="MAT-1", preco_unitario=Decimal("2"), valido_desde=date(2026, 11, 15))
    r = registrar_scraps([entrada(data=date(2026, 11, 10))], OrigemScrap.PLANILHA, admin_user)
    assert r.erros[0].motivo == "Material 'MAT-1' sem preço cadastrado"


def test_estorno_por_tipo_movimento(db, linha, admin_user):
    r = registrar_scraps(
        [entrada(tipo_movimento="552", valor=Decimal("50"))], OrigemScrap.PLANILHA, admin_user
    )
    assert r.importadas == 1 and saldo(linha) == Decimal("50.00")
    reg = RegistroScrap.objects.get()
    assert reg.estorno is True and reg.valor == Decimal("50.00") and reg.tipo_movimento == "552"
    lanc = Lancamento.objects.get()
    assert lanc.tipo == TipoLancamento.ESTORNO_SCRAP
    assert lanc.descricao == "Estorno de scrap MAT-1 — doc 4900001/1"


def test_estorno_por_tipo_configurado(db, linha, admin_user):
    cfg = ConfiguracaoImportacao.obter()
    cfg.tipos_movimento_estorno = " 552 , 562,"
    cfg.save()
    registrar_scraps([entrada(tipo_movimento="562", valor=Decimal("5"))], OrigemScrap.PLANILHA, admin_user)
    assert saldo(linha) == Decimal("5.00")


def test_estorno_explicito_independe_da_configuracao(db, linha, admin_user):
    cfg = ConfiguracaoImportacao.obter()
    cfg.tipos_movimento_estorno = ""
    cfg.save()
    e = entrada(valor=Decimal("40"))
    e.estorno = True
    r = registrar_scraps([e], OrigemScrap.MANUAL, admin_user)
    assert r.importadas == 1 and saldo(linha) == Decimal("40.00")
    assert RegistroScrap.objects.get().estorno is True
    assert Lancamento.objects.get().tipo == TipoLancamento.ESTORNO_SCRAP


def test_entrada_sem_flag_nao_e_estorno(db, linha, admin_user):
    assert ScrapEntrada("1", "1", date(2026, 11, 10), "L01", "M", Decimal("1")).estorno is False


def test_estorno_por_valor_negativo(db, linha, admin_user):
    r = registrar_scraps([entrada(valor=Decimal("-30"))], OrigemScrap.PLANILHA, admin_user)
    assert r.importadas == 1 and saldo(linha) == Decimal("30.00")
    reg = RegistroScrap.objects.get()
    assert reg.estorno is True and reg.valor == Decimal("30.00")


def test_estorno_por_quantidade_negativa(db, linha, admin_user):
    PrecoMaterial.objects.create(material="MAT-1", preco_unitario=Decimal("2.5"), valido_desde=date(2026, 1, 1))
    registrar_scraps([entrada(quantidade=Decimal("-2"))], OrigemScrap.PLANILHA, admin_user)
    reg = RegistroScrap.objects.get()
    assert reg.estorno is True and reg.valor == Decimal("5.00")
    assert saldo(linha) == Decimal("5.00")


def test_linha_desconhecida_e_erro(db, linha, admin_user):
    r = registrar_scraps([entrada(linha="L99", valor=Decimal("10"))], OrigemScrap.PLANILHA, admin_user)
    assert r.importadas == 0 and r.erros[0].motivo == "Linha 'L99' não cadastrada"
    assert RegistroScrap.objects.count() == 0 and Lancamento.objects.count() == 0


def test_linha_inativa_e_erro(db, linha, admin_user):
    linha.ativa = False
    linha.save()
    r = registrar_scraps([entrada(valor=Decimal("10"))], OrigemScrap.PLANILHA, admin_user)
    assert r.erros[0].motivo == "Linha 'L01' não cadastrada"
    assert RegistroScrap.objects.count() == 0


def test_documento_ou_item_vazio_e_erro(db, linha, admin_user):
    r = registrar_scraps(
        [entrada(doc="  ", valor=Decimal("10")), entrada(item="", valor=Decimal("10"))],
        OrigemScrap.PLANILHA, admin_user,
    )
    assert [e.motivo for e in r.erros] == ["Documento SAP e item são obrigatórios"] * 2
    assert RegistroScrap.objects.count() == 0


def test_data_futura_e_erro(db, linha, admin_user):
    r = registrar_scraps([entrada(data=date(2026, 11, 21), valor=Decimal("10"))], OrigemScrap.PLANILHA, admin_user)
    assert r.erros[0].motivo == "Data do scrap no futuro"
    assert RegistroScrap.objects.count() == 0


def test_data_de_hoje_e_valida(db, linha, admin_user):
    r = registrar_scraps([entrada(data=date(2026, 11, 20), valor=Decimal("10"))], OrigemScrap.PLANILHA, admin_user)
    assert r.importadas == 1


def test_valor_zero_e_erro_sem_derrubar_o_lote(db, linha, admin_user):
    r = registrar_scraps(
        [entrada(doc="1", valor=Decimal("0")), entrada(doc="2", valor=Decimal("7"))],
        OrigemScrap.PLANILHA, admin_user,
    )
    assert r.importadas == 1 and r.erros[0].motivo == "Valor do scrap igual a zero"
    assert saldo(linha) == Decimal("-7.00")


def test_mes_fechado_cobra_no_mes_atual(db, linha, admin_user, monkeypatch):
    fixar_hoje(monkeypatch, date(2026, 12, 5))
    registrar_scraps([entrada(data=date(2026, 10, 28), valor=Decimal("10"))], OrigemScrap.PLANILHA, admin_user)
    lanc = Lancamento.objects.get()
    assert lanc.competencia == DEZ
    assert lanc.descricao == "Scrap MAT-1 — doc 4900001/1 (scrap de 28/10/2026)"
    assert RegistroScrap.objects.get().data == date(2026, 10, 28)


def test_lote_misto_registra_validas_e_lista_erros(db, linha, linha_b, admin_user):
    r = registrar_scraps(
        [
            entrada(doc="1", valor=Decimal("10")),
            entrada(doc="2", linha="L02", valor=Decimal("20")),
            entrada(doc="3", linha="LX", valor=Decimal("30")),
            entrada(doc="1", valor=Decimal("10")),
        ],
        OrigemScrap.PLANILHA, admin_user,
    )
    assert (r.importadas, r.duplicadas, len(r.erros)) == (2, 1, 1)
    assert r.erros[0].entrada.documento_sap == "3"
    assert saldo(linha) == Decimal("-10.00") and saldo(linha_b) == Decimal("-20.00")


def test_registra_importacao_e_dados_opcionais(db, linha, admin_user):
    imp = Importacao.objects.create(nome_original="sap.xlsx", enviado_por=admin_user)
    registrar_scraps(
        [entrada(valor=Decimal("10"), ordem=" OP-77 ", tipo_movimento="551")],
        OrigemScrap.PLANILHA, admin_user, importacao=imp,
    )
    reg = RegistroScrap.objects.get()
    assert reg.importacao == imp and reg.ordem == "OP-77" and reg.tipo_movimento == "551"
    assert reg.estorno is False


def test_corrida_conta_como_duplicada(db, linha, admin_user, monkeypatch):
    """Outro envio grava o mesmo documento entre a validação e o INSERT."""
    validar_real = scrap_services.validar

    def validar_e_concorrer(entradas):
        resultados = validar_real(entradas)
        RegistroScrap.objects.create(
            documento_sap="4900001", item="1", data=date(2026, 11, 10), linha=linha,
            material="MAT-1", quantidade=Decimal("1"), valor=Decimal("10"),
            origem=OrigemScrap.MANUAL, lancado_por=admin_user,
        )
        return resultados

    monkeypatch.setattr(scrap_services, "validar", validar_e_concorrer)
    r = registrar_scraps(
        [entrada(valor=Decimal("10")), entrada(doc="4900002", valor=Decimal("5"))],
        OrigemScrap.PLANILHA, admin_user,
    )
    assert (r.importadas, r.duplicadas) == (1, 1)
    assert saldo(linha) == Decimal("-5.00")
    assert Lancamento.objects.count() == 1


def test_validar_nao_grava_nada(db, linha):
    res = validar([entrada(valor=Decimal("10")), entrada(valor=Decimal("10"))])
    assert [x.status for x in res] == [StatusEntrada.VALIDA, StatusEntrada.DUPLICADA]
    assert res[0].linha == linha and res[0].valor == Decimal("10.00") and res[0].estorno is False
    assert RegistroScrap.objects.count() == 0 and Lancamento.objects.count() == 0


def test_configuracao_obter_cria_padrao(db):
    cfg = ConfiguracaoImportacao.obter()
    assert cfg.pk == 1 and cfg.tipos_movimento_estorno == "552" and cfg.mapeamento == {}
    assert ConfiguracaoImportacao.obter().pk == 1
    assert ConfiguracaoImportacao.objects.count() == 1


def test_lote_com_estouro_envia_um_email(db, linha, admin_user, mailoutbox, django_capture_on_commit_callbacks):
    OrcamentoMensal.objects.create(linha=linha, competencia=NOV, valor=Decimal("100"))
    lancar(linha, Decimal("100"), TipoLancamento.ORCAMENTO, "orçamento")
    with django_capture_on_commit_callbacks(execute=True):
        r = registrar_scraps(
            [entrada(doc=str(i), valor=Decimal("50")) for i in range(1, 4)],
            OrigemScrap.PLANILHA, admin_user,
        )
    assert r.importadas == 3 and saldo(linha) == Decimal("-50.00")
    assert len(mailoutbox) == 1
    for i in range(1, 4):
        assert f"doc {i}/1" in mailoutbox[0].body


def test_campo_longo_e_erro_sem_derrubar_o_lote(db, linha, admin_user):
    res = validar([entrada(doc="4" * 41, valor=Decimal("10")), entrada(ordem="X" * 41, valor=Decimal("10"))])
    assert [x.motivo for x in res] == [
        "Campo 'documento SAP' excede 40 caracteres",
        "Campo 'ordem de produção' excede 40 caracteres",
    ]
    r = registrar_scraps(
        [entrada(doc="1", material="M" * 61, valor=Decimal("10")), entrada(doc="2", valor=Decimal("7"))],
        OrigemScrap.PLANILHA, admin_user,
    )
    assert r.importadas == 1 and r.erros[0].motivo == "Campo 'material' excede 60 caracteres"
    assert saldo(linha) == Decimal("-7.00")


def test_campo_no_limite_e_valido(db, linha):
    res = validar([entrada(doc="4" * 40, item="9" * 20, valor=Decimal("10"))])
    assert res[0].status == StatusEntrada.VALIDA


def test_numeros_fora_do_limite_sao_erro(db, linha):
    PrecoMaterial.objects.create(material="MAT-1", preco_unitario=Decimal("100"), valido_desde=date(2026, 1, 1))
    res = validar([
        entrada(doc="1", quantidade=Decimal("1e11"), valor=Decimal("10")),
        entrada(doc="2", valor=Decimal("1e12")),
        entrada(doc="3", valor=Decimal("-999999999999.995")),
        entrada(doc="4", quantidade=Decimal("99999999999")),  # 99999999999 × 100 não cabe em (14,2)
        entrada(doc="5", quantidade=Decimal("99999999999.999"), valor=Decimal("999999999999.99")),
    ])
    assert [x.motivo for x in res] == [
        "Quantidade fora do limite", "Valor fora do limite", "Valor fora do limite",
        "Valor fora do limite", "",
    ]
    assert res[4].status == StatusEntrada.VALIDA


def test_quantidade_arredondada_para_3_casas(db, linha, admin_user):
    registrar_scraps([entrada(quantidade=Decimal("1.2345"), valor=Decimal("10"))], OrigemScrap.PLANILHA, admin_user)
    assert RegistroScrap.objects.get().quantidade == Decimal("1.235")


def test_float_convertido_via_str(db, linha, admin_user):
    PrecoMaterial.objects.create(material="MAT-1", preco_unitario=Decimal("2"), valido_desde=date(2026, 1, 1))
    registrar_scraps(
        [entrada(doc="1", valor=10.1), entrada(doc="2", quantidade=2.5)], OrigemScrap.PLANILHA, admin_user
    )
    assert [r.valor for r in RegistroScrap.objects.order_by("documento_sap")] == [Decimal("10.10"), Decimal("5.00")]
    assert RegistroScrap.objects.get(documento_sap="2").quantidade == Decimal("2.500")


def test_numero_invalido_e_erro(db, linha):
    res = validar([
        entrada(doc="1", valor="abc"),
        entrada(doc="2", quantidade=Decimal("NaN"), valor=Decimal("10")),
        entrada(doc="3", valor=float("inf")),
    ])
    assert [x.motivo for x in res] == ["Valor inválido", "Quantidade inválida", "Valor inválido"]


def test_zeros_a_esquerda_sao_o_mesmo_item(db, linha, admin_user):
    registrar_scraps([entrada(doc="4900001", item="1", valor=Decimal("10"))], OrigemScrap.MANUAL, admin_user)
    r = registrar_scraps([entrada(doc="0004900001", item="0001", valor=Decimal("10"))], OrigemScrap.PLANILHA, admin_user)
    assert r.duplicadas == 1 and r.importadas == 0
    assert saldo(linha) == Decimal("-10.00")


def test_canonicaliza_o_que_e_gravado(db, linha, admin_user):
    registrar_scraps(
        [
            entrada(doc=" 0004900001 ", item="0010", valor=Decimal("10")),
            entrada(doc="4900002", item="000", valor=Decimal("10")),
            entrada(doc="0A1", item="01", valor=Decimal("10")),
            entrada(doc="A1", item="1", valor=Decimal("10")),
        ],
        OrigemScrap.PLANILHA, admin_user,
    )
    chaves = set(RegistroScrap.objects.values_list("documento_sap", "item"))
    assert chaves == {("4900001", "10"), ("4900002", "0"), ("0A1", "1"), ("A1", "1")}
    assert Lancamento.objects.filter(descricao="Scrap MAT-1 — doc 4900001/10").exists()


def test_primeira_ocorrencia_com_erro_nao_bloqueia_a_seguinte(db, linha):
    res = validar([entrada(), entrada(valor=Decimal("10"))])  # 1ª sem preço, 2ª com valor
    assert [x.status for x in res] == [StatusEntrada.ERRO, StatusEntrada.VALIDA]
