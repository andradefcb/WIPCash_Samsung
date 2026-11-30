"""Leitura de planilhas de scrap exportadas do SAP (.xlsx ou .csv, formato brasileiro).

Função pura: não acessa o banco. Converte cada linha em `ScrapEntrada`; linhas que não
puderem ser lidas viram `ErroLeitura` e a leitura continua nas seguintes.
"""
import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import openpyxl

from .services import ScrapEntrada

CAMPOS_OBRIGATORIOS = ("documento_sap", "item", "data", "codigo_linha", "material", "quantidade")
CAMPOS_OPCIONAIS = ("valor", "tipo_movimento", "ordem")

_CAMPOS_TEXTO = ("documento_sap", "item", "codigo_linha", "material", "tipo_movimento", "ordem")
_AMOSTRA_CSV = 4096
_RE_NUMERO = re.compile(r"\d+(\.\d+)?")
_RE_INTEIRO_PONTO_ZERO = re.compile(r"(\d+)\.0+")


@dataclass
class ErroLeitura:
    numero_linha: int
    motivo: str


def parse_decimal(v) -> Decimal:
    """Converte número ou texto (formato BR ou US, sinal à direita do SAP) em Decimal.

    Regras para texto:
    - Se `,` e `.` aparecem, o último dos dois é o separador decimal ("1.234,56", "1,234.56").
    - Se só a vírgula aparece, ela é o decimal ("1234,5").
    - Se só o ponto aparece: vários pontos são milhar ("1.234.567"); um ponto sozinho seguido
      de exatamente 3 dígitos também é milhar, pois é o formato brasileiro do SAP ("1.000"
      vale 1000; exceção: parte inteira "0", como em "0.500", é decimal). Nos demais casos
      o ponto é decimal ("1.5", "12.50").
    - Sinal "-" à esquerda ou à direita ("10-").
    Valores numéricos (int/float) passam por `Decimal(str(v))`. Falha -> ValueError.
    """
    if isinstance(v, bool) or v is None:
        raise ValueError(f"número inválido: {v!r}")
    if isinstance(v, Decimal):
        d = v
    elif isinstance(v, (int, float)):
        d = Decimal(str(v))
    elif isinstance(v, str):
        d = _decimal_de_texto(v)
    else:
        raise ValueError(f"número inválido: {v!r}")
    if not d.is_finite():
        raise ValueError(f"número inválido: {v!r}")
    return d


def _decimal_de_texto(texto: str) -> Decimal:
    s = re.sub(r"\s+", "", texto)
    negativo = False
    if s.endswith("-"):
        negativo, s = True, s[:-1]
    elif s.startswith("-"):
        negativo, s = True, s[1:]
    elif s.startswith("+"):
        s = s[1:]
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        if s.count(",") > 1:
            raise ValueError(f"número inválido: {texto!r}")
        s = s.replace(",", ".")
    elif "." in s:
        inteiro, _, frac = s.partition(".")
        if s.count(".") > 1 or (len(frac) == 3 and inteiro != "0"):
            s = s.replace(".", "")
    if not _RE_NUMERO.fullmatch(s):
        raise ValueError(f"número inválido: {texto!r}")
    try:
        d = Decimal(s)
    except InvalidOperation:
        raise ValueError(f"número inválido: {texto!r}") from None
    return -d if negativo else d


def parse_data(v) -> date:
    """Aceita datetime/date, "dd/mm/aaaa", "dd.mm.aaaa" e "aaaa-mm-dd". Falha -> ValueError."""
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str):
        s = v.strip()
        for formato in ("%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(s, formato).date()
            except ValueError:
                continue
    raise ValueError(f"data inválida: {v!r}")


def _texto(v) -> str:
    """Texto de uma célula; números inteiros não ganham ".0" (4900001.0 -> "4900001")."""
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, str):
        s = v.strip()
        m = _RE_INTEIRO_PONTO_ZERO.fullmatch(s)
        return m.group(1) if m else s
    return str(v)


def _vazia(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def _extensao(nome: str) -> str:
    ext = nome.rsplit(".", 1)[-1].lower() if "." in nome else ""
    if ext not in ("xlsx", "csv"):
        raise ValueError("Formato não suportado: use .xlsx ou .csv")
    return ext


def _linhas(arquivo, nome: str):
    """Gera as linhas físicas (cabeçalho = primeira) como listas de valores."""
    ext = _extensao(nome)
    arquivo.seek(0)
    if ext == "xlsx":
        wb = openpyxl.load_workbook(arquivo, read_only=True, data_only=True)
        try:
            for row in wb.worksheets[0].iter_rows(values_only=True):
                yield list(row)
        finally:
            wb.close()
        return
    bruto = arquivo.read()
    try:
        texto = bruto.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = bruto.decode("cp1252")
    try:
        delimitador = csv.Sniffer().sniff(texto[:_AMOSTRA_CSV], delimiters=";,").delimiter
    except csv.Error:
        delimitador = ";"
    yield from csv.reader(io.StringIO(texto, newline=""), delimiter=delimitador)


def _norm(s) -> str:
    return _texto(s).casefold()


def ler_cabecalho(arquivo, nome: str) -> list[str]:
    """Nomes das colunas da primeira linha (para montar o mapeamento)."""
    gen = _linhas(arquivo, nome)
    try:
        primeira = next(gen, [])
    finally:
        gen.close()
        arquivo.seek(0)
    return [_texto(c) for c in primeira]


class _CelulaInvalida(Exception):
    def __init__(self, coluna: str):
        self.coluna = coluna


def _montar(n: int, row: list, colunas: dict[str, tuple[int, str]]) -> ScrapEntrada:
    def celula(campo):
        pos, _ = colunas[campo]
        return row[pos] if pos < len(row) else None

    def converter(campo, fn):
        try:
            return fn(celula(campo))
        except ValueError:
            raise _CelulaInvalida(colunas[campo][1]) from None

    dados: dict = {"numero_linha": n}
    for campo in _CAMPOS_TEXTO:
        dados[campo] = _texto(celula(campo)) if campo in colunas else ""
    dados["data"] = converter("data", parse_data)
    dados["quantidade"] = converter("quantidade", parse_decimal)
    if "valor" in colunas and not _vazia(celula("valor")):
        dados["valor"] = converter("valor", parse_decimal)
    return ScrapEntrada(**dados)


def ler_planilha(arquivo, nome: str, mapeamento: dict[str, str]) -> tuple[list[ScrapEntrada], list[ErroLeitura]]:
    """Lê a planilha e devolve (entradas, erros). `mapeamento`: campo -> nome da coluna."""
    gen = _linhas(arquivo, nome)
    try:
        cabecalho = next(gen, [])
        indice: dict[str, int] = {}
        for i, c in enumerate(cabecalho):
            if not _vazia(c):
                indice.setdefault(_norm(c), i)

        colunas: dict[str, tuple[int, str]] = {}  # campo -> (posição, nome da coluna no arquivo)
        faltam = []
        for campo in CAMPOS_OBRIGATORIOS + CAMPOS_OPCIONAIS:
            alvo = (mapeamento.get(campo) or "").strip()
            obrigatorio = campo in CAMPOS_OBRIGATORIOS
            if not alvo:
                if obrigatorio:
                    faltam.append(campo)
                continue
            pos = indice.get(_norm(alvo))
            if pos is None:
                if obrigatorio:
                    faltam.append(alvo)
                continue
            colunas[campo] = (pos, _texto(cabecalho[pos]))
        if faltam:
            raise ValueError("Colunas obrigatórias ausentes: " + ", ".join(faltam))

        entradas: list[ScrapEntrada] = []
        erros: list[ErroLeitura] = []
        for n, row in enumerate(gen, start=2):
            if all(_vazia(c) for c in row):
                continue
            try:
                entradas.append(_montar(n, row, colunas))
            except _CelulaInvalida as e:
                erros.append(ErroLeitura(n, f"Linha {n}: valor inválido em '{e.coluna}'"))
        return entradas, erros
    finally:
        gen.close()
        arquivo.seek(0)
