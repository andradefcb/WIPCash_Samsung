import io
from datetime import date, datetime
from decimal import Decimal

import openpyxl
import pytest

from scrap.planilha import ErroLeitura, ler_cabecalho, ler_planilha, parse_data, parse_decimal

MAP = {
    "documento_sap": "Documento",
    "item": "Item",
    "data": "Data",
    "codigo_linha": "Linha",
    "material": "Material",
    "quantidade": "Qtd",
}
CAB = ["Documento", "Item", "Data", "Linha", "Material", "Qtd", "Valor"]


def _xlsx(tmp_path, linhas, nome="s.xlsx"):
    wb = openpyxl.Workbook()
    ws = wb.active
    for l in linhas:
        ws.append(l)
    p = tmp_path / nome
    wb.save(p)
    return p


def _csv(tmp_path, texto, encoding="utf-8", nome="s.csv"):
    p = tmp_path / nome
    p.write_bytes(texto.encode(encoding))
    return p


@pytest.mark.parametrize("txt,esperado", [
    ("1.234,56", "1234.56"), ("1,234.56", "1234.56"), ("1234,5", "1234.5"),
    ("10-", "-10"), (12.5, "12.5"), ("1.000", "1000"), ("1.5", "1.5"), ("12.50", "12.5"),
    ("-10", "-10"), (7, "7"), ("1.234.567", "1234567"), ("1.234.567,89", "1234567.89"),
    ("1,234,567.89", "1234567.89"), ("0.500", "0.5"), (" 1234.56 ", "1234.56"),
])
def test_parse_decimal(txt, esperado):
    assert parse_decimal(txt) == Decimal(esperado)


@pytest.mark.parametrize("ruim", ["abc", "", None, "1,2,3x", "1.2,3", "1.23,4", "1,23.4", "1,2,3", "1.2.3", "1,234,567"])
def test_parse_decimal_invalido(ruim):
    with pytest.raises(ValueError):
        parse_decimal(ruim)


@pytest.mark.parametrize("v,esperado", [
    ("31/10/2026", date(2026, 10, 31)), ("31.10.2026", date(2026, 10, 31)),
    ("2026-10-31", date(2026, 10, 31)), (" 31/10/2026 ", date(2026, 10, 31)),
    (datetime(2026, 10, 31, 14, 30), date(2026, 10, 31)), (date(2026, 10, 31), date(2026, 10, 31)),
])
def test_parse_data(v, esperado):
    assert parse_data(v) == esperado


@pytest.mark.parametrize("ruim", ["abc", "", None, "32/13/2026"])
def test_parse_data_invalida(ruim):
    with pytest.raises(ValueError):
        parse_data(ruim)


def test_le_xlsx_com_data_excel(tmp_path):
    p = _xlsx(tmp_path, [CAB, [4900001, 10.0, datetime(2026, 10, 31), "L1", "MAT1", 2.5, 12.5]])
    with open(p, "rb") as f:
        assert ler_cabecalho(f, "S.XLSX") == CAB
        entradas, erros = ler_planilha(f, "S.XLSX", {**MAP, "valor": "valor"})
    assert erros == []
    assert entradas[0].documento_sap == "4900001"
    assert entradas[0].item == "10"
    assert entradas[0].data == date(2026, 10, 31)
    assert entradas[0].quantidade == Decimal("2.5")
    assert entradas[0].valor == Decimal("12.5")
    assert entradas[0].numero_linha == 2


def test_le_csv_ponto_e_virgula_cp1252(tmp_path):
    p = _csv(tmp_path, "Documento;Item;Data;Linha;Material;Qtd\n"
                       "4900001;0010;31/10/2026;L1;Parafuso ação;1.234,50\n", encoding="cp1252")
    with open(p, "rb") as f:
        entradas, erros = ler_planilha(f, "s.csv", MAP)
    assert erros == []
    assert entradas[0].material == "Parafuso ação"
    assert entradas[0].quantidade == Decimal("1234.50")
    assert entradas[0].item == "0010"


def test_csv_virgula_utf8_bom_e_cabecalho(tmp_path):
    p = _csv(tmp_path, "Documento,Item,Data,Linha,Material,Qtd\n1,2,2026-10-31,L1,M,3\n", encoding="utf-8-sig")
    with open(p, "rb") as f:
        assert ler_cabecalho(f, "s.csv")[0] == "Documento"
        entradas, _ = ler_planilha(f, "s.csv", MAP)
    assert len(entradas) == 1


def test_mapeamento_ignora_caixa_e_espacos(tmp_path):
    p = _xlsx(tmp_path, [[" documento ", "ITEM", "data", "linha", "material", "qtd"],
                         ["1", "2", "31/10/2026", "L1", "M", "3"]])
    with open(p, "rb") as f:
        entradas, erros = ler_planilha(f, "s.xlsx", MAP)
    assert erros == [] and len(entradas) == 1


def test_linha_ruim_vira_erro_e_continua(tmp_path):
    p = _xlsx(tmp_path, [CAB,
                         ["1", "1", "31/10/2026", "L1", "M", "1", None],
                         ["2", "1", "abc", "L1", "M", "1", None],
                         ["3", "1", "31/10/2026", "L1", "M", "1", None]])
    with open(p, "rb") as f:
        entradas, erros = ler_planilha(f, "s.xlsx", MAP)
    assert len(entradas) == 2
    assert erros == [ErroLeitura(3, "Linha 3: valor inválido em 'Data'")]


def test_coluna_obrigatoria_faltando(tmp_path):
    p = _xlsx(tmp_path, [CAB, ["1", "1", "31/10/2026", "L1", "M", "1", None]])
    with open(p, "rb") as f:
        with pytest.raises(ValueError, match="material"):
            ler_planilha(f, "s.xlsx", {k: v for k, v in MAP.items() if k != "material"})
        with pytest.raises(ValueError, match="Inexistente"):
            ler_planilha(f, "s.xlsx", {**MAP, "quantidade": "Inexistente"})


def test_formato_nao_suportado():
    with pytest.raises(ValueError, match="Formato não suportado"):
        ler_planilha(io.BytesIO(b""), "s.txt", MAP)


def test_ignora_linhas_vazias_mas_conta_fisicas(tmp_path):
    p = _csv(tmp_path, "Documento;Item;Data;Linha;Material;Qtd\n;;;;;\n"
                       "1;1;31/10/2026;L1;M;1\n\n1;2;31/10/2026;L1;M;x\n")
    with open(p, "rb") as f:
        entradas, erros = ler_planilha(f, "s.csv", MAP)
    assert [e.numero_linha for e in entradas] == [3]
    assert erros == [ErroLeitura(5, "Linha 5: valor inválido em 'Qtd'")]


def test_opcionais_valor_vazio_e_nao_mapeado(tmp_path):
    p = _csv(tmp_path, "Documento;Item;Data;Linha;Material;Qtd;Valor;Mov;Ordem\n"
                       "1;1;31/10/2026;L1;M;1;;261;OP1\n")
    with open(p, "rb") as f:
        e1, er1 = ler_planilha(f, "s.csv", {**MAP, "valor": "Valor", "tipo_movimento": "Mov", "ordem": "Ordem"})
        e2, _ = ler_planilha(f, "s.csv", {**MAP, "valor": "", "tipo_movimento": "Mov"})
    assert er1 == [] and e1[0].valor is None and e1[0].tipo_movimento == "261" and e1[0].ordem == "OP1"
    assert e2[0].valor is None and e2[0].ordem == ""


def test_valor_invalido_vira_erro(tmp_path):
    p = _csv(tmp_path, "Documento;Item;Data;Linha;Material;Qtd;Valor\n1;1;31/10/2026;L1;M;1;xx\n")
    with open(p, "rb") as f:
        entradas, erros = ler_planilha(f, "s.csv", {**MAP, "valor": "Valor"})
    assert entradas == [] and erros[0].motivo == "Linha 2: valor inválido em 'Valor'"


def test_quantidade_vazia_e_erro_e_documento_vazio_passa(tmp_path):
    p = _csv(tmp_path, "Documento;Item;Data;Linha;Material;Qtd\n;1;31/10/2026;L1;M;1\n1;1;31/10/2026;L1;M;\n")
    with open(p, "rb") as f:
        entradas, erros = ler_planilha(f, "s.csv", MAP)
    assert entradas[0].documento_sap == ""
    assert erros == [ErroLeitura(3, "Linha 3: valor inválido em 'Qtd'")]


def test_csv_ponto_e_virgula_com_decimais_em_virgula(tmp_path):
    linhas = "".join(f"{i};1;31/10/2026;L1;M;{i},50\n" for i in range(1, 6))
    p = _csv(tmp_path, "Documento;Item;Data;Linha;Material;Qtd\n" + linhas)
    with open(p, "rb") as f:
        entradas, erros = ler_planilha(f, "s.csv", MAP)
    assert erros == [] and [e.quantidade for e in entradas] == [Decimal(f"{i}.50") for i in range(1, 6)]


def test_material_nao_perde_ponto_zero_mas_documento_sim(tmp_path):
    p = _csv(tmp_path, "Documento;Item;Data;Linha;Material;Qtd\n4900001.0;1.0;31/10/2026;L1;1.0;1\n")
    with open(p, "rb") as f:
        e, _ = ler_planilha(f, "s.csv", MAP)
    assert (e[0].documento_sap, e[0].item, e[0].material) == ("4900001", "1", "1.0")


def test_xlsx_material_numerico_preserva_float(tmp_path):
    p = _xlsx(tmp_path, [CAB, [4900001, 1, "31/10/2026", "L1", 1.5, 1], [4900002, 1, "31/10/2026", "L1", 7, 1]])
    with open(p, "rb") as f:
        e, _ = ler_planilha(f, "s.xlsx", MAP)
    assert (e[0].documento_sap, e[0].material, e[1].material) == ("4900001", "1.5", "7")


def test_xlsx_dimensao_errada_nao_trunca(tmp_path):
    p = _xlsx(tmp_path, [CAB] + [[i, 1, "31/10/2026", "L1", "M", 1] for i in range(1, 6)])
    import zipfile
    novo = tmp_path / "d.xlsx"
    with zipfile.ZipFile(p) as zin, zipfile.ZipFile(novo, "w") as zout:
        for item in zin.infolist():
            dados = zin.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                import re
                dados = re.sub(rb'<dimension ref="[^"]*"', b'<dimension ref="A1:G2"', dados)
            zout.writestr(item, dados)
    with open(novo, "rb") as f:
        e, _ = ler_planilha(f, "d.xlsx", MAP)
    assert len(e) == 5


def test_arquivo_corrompido():
    with pytest.raises(ValueError, match="Arquivo inválido ou corrompido"):
        ler_cabecalho(io.BytesIO(b"not a zip"), "x.xlsx")
    with pytest.raises(ValueError, match="Arquivo inválido ou corrompido"):
        ler_planilha(io.BytesIO(b"a;b\n\x81\x8d\n"), "x.csv", MAP)
