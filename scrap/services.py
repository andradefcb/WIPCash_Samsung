"""Ponto único de entrada do scrap: toda entrada (planilha, manual, futuro SAP) passa por aqui."""
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db import IntegrityError, models, transaction
from django.utils import timezone

from carteiras import estouro
from carteiras import services as carteiras_services
from carteiras.models import Linha, TipoLancamento

from .models import ConfiguracaoImportacao, PrecoMaterial, RegistroScrap

_LOTE_CONSULTA = 500  # evita estourar o limite de parâmetros do SQLite em planilhas grandes


def _hoje() -> date:
    return timezone.localdate()


@dataclass
class ScrapEntrada:
    documento_sap: str
    item: str
    data: date
    codigo_linha: str
    material: str
    quantidade: Decimal
    valor: Decimal | None = None
    tipo_movimento: str = ""
    ordem: str = ""
    numero_linha: int | None = None
    # Estorno explícito (ex.: lançamento manual do admin); não depende dos tipos configurados.
    estorno: bool = False


class StatusEntrada(models.TextChoices):
    VALIDA = "VALIDA", "Válida"
    DUPLICADA = "DUPLICADA", "Duplicada"
    ERRO = "ERRO", "Erro"


@dataclass
class ResultadoEntrada:
    entrada: ScrapEntrada
    status: str
    motivo: str = ""
    linha: Linha | None = None
    valor: Decimal | None = None
    estorno: bool = False


@dataclass
class ResumoRegistro:
    importadas: int = 0
    duplicadas: int = 0
    erros: list[ResultadoEntrada] = field(default_factory=list)


def _canonico(s: str) -> str:
    """Tira espaços; se for só dígitos, tira também zeros à esquerda ("0001" == "1")."""
    s = s.strip()
    if s.isascii() and s.isdigit():
        return s.lstrip("0") or "0"
    return s


def _chave(e: ScrapEntrada) -> tuple[str, str]:
    return (_canonico(e.documento_sap), _canonico(e.item))


def _textos(e: ScrapEntrada) -> dict[str, str]:
    """Os campos de texto exatamente como serão gravados no RegistroScrap."""
    doc, item = _chave(e)
    return {
        "documento_sap": doc,
        "item": item,
        "material": e.material.strip(),
        "tipo_movimento": e.tipo_movimento.strip(),
        "ordem": e.ordem.strip(),
    }


def _numero(x, campo: str, invalido: str, fora: str) -> tuple[Decimal | None, str]:
    """Converte para Decimal (float passa por str(), para 10.1 virar 10.1 e não 10.0999...)
    e arredonda (ROUND_HALF_UP) para as casas do campo do RegistroScrap.

    Retorna (número, "") ou (None, motivo) se for inválido ou não couber no campo.
    """
    try:
        d = x if isinstance(x, Decimal) else Decimal(str(x))
    except (InvalidOperation, ValueError, TypeError):
        return None, invalido
    if not d.is_finite():
        return None, invalido
    f = RegistroScrap._meta.get_field(campo)
    limite = Decimal(10) ** (f.max_digits - f.decimal_places)
    if abs(d) >= limite:
        return None, fora
    d = d.quantize(Decimal(1).scaleb(-f.decimal_places), rounding=ROUND_HALF_UP)
    if abs(d) >= limite:
        return None, fora
    return d, ""


def _quantidade(e: ScrapEntrada) -> tuple[Decimal | None, str]:
    return _numero(e.quantidade, "quantidade", "Quantidade inválida", "Quantidade fora do limite")


def _valor(x) -> tuple[Decimal | None, str]:
    return _numero(x, "valor", "Valor inválido", "Valor fora do limite")


def _chaves_existentes(chaves: set[tuple[str, str]]) -> set[tuple[str, str]]:
    docs = sorted({doc for doc, _ in chaves})
    existentes = set()
    for i in range(0, len(docs), _LOTE_CONSULTA):
        existentes.update(
            RegistroScrap.objects.filter(documento_sap__in=docs[i:i + _LOTE_CONSULTA])
            .values_list("documento_sap", "item")
        )
    return existentes


def _preco_vigente(material: str, data: date) -> Decimal | None:
    return (
        PrecoMaterial.objects.filter(material=material, valido_desde__lte=data)
        .order_by("-valido_desde")
        .values_list("preco_unitario", flat=True)
        .first()
    )


def validar(entradas: list[ScrapEntrada]) -> list[ResultadoEntrada]:
    """Classifica cada entrada como VALIDA, DUPLICADA ou ERRO.

    Não grava scrap nem lançamento; o único efeito possível é `ConfiguracaoImportacao.obter()`
    criar a configuração padrão, se ela ainda não existir.

    Documento e item são comparados na forma canônica (`_canonico`). Dentro do lote, só a
    primeira ocorrência VÁLIDA de uma chave conta: se a primeira ocorrência deu ERRO (por
    exemplo, sem preço), uma ocorrência seguinte da mesma chave é avaliada normalmente e
    pode ser VALIDA. Assim, no máximo uma entrada por chave é lançada.

    Quantidade e valor podem vir como Decimal, int ou float (convertido via str()); o que não
    for número, ou não couber no campo do RegistroScrap, vira ERRO da entrada.
    """
    tipos_estorno = ConfiguracaoImportacao.obter().tipos_estorno
    codigos = {e.codigo_linha.strip() for e in entradas}
    linhas = {l.codigo_sap: l for l in Linha.objects.filter(codigo_sap__in=codigos, ativa=True)}
    existentes = _chaves_existentes({_chave(e) for e in entradas})
    hoje = _hoje()
    vistas: set[tuple[str, str]] = set()
    resultados = []
    for e in entradas:
        r = _validar_uma(e, tipos_estorno, linhas, existentes, vistas, hoje)
        if r.status == StatusEntrada.VALIDA:
            vistas.add(_chave(e))
        resultados.append(r)
    return resultados


def _validar_uma(e, tipos_estorno, linhas, existentes, vistas, hoje) -> ResultadoEntrada:
    def erro(motivo):
        return ResultadoEntrada(e, StatusEntrada.ERRO, motivo)

    chave = _chave(e)
    if not all(chave):
        return erro("Documento SAP e item são obrigatórios")
    for campo, texto in _textos(e).items():
        f = RegistroScrap._meta.get_field(campo)
        if len(texto) > f.max_length:
            return erro(f"Campo '{f.verbose_name}' excede {f.max_length} caracteres")
    quantidade, motivo = _quantidade(e)
    if motivo:
        return erro(motivo)
    valor_informado = None
    if e.valor is not None:
        valor_informado, motivo = _valor(e.valor)
        if motivo:
            return erro(motivo)
    codigo = e.codigo_linha.strip()
    linha = linhas.get(codigo)
    if linha is None:
        return erro(f"Linha '{codigo}' não cadastrada")
    if e.data > hoje:
        return erro("Data do scrap no futuro")
    if chave in existentes or chave in vistas:
        return ResultadoEntrada(e, StatusEntrada.DUPLICADA, linha=linha)
    estorno = (
        e.estorno
        or e.tipo_movimento.strip() in tipos_estorno
        or quantidade < 0
        or (valor_informado or 0) < 0
    )
    if valor_informado is not None:
        valor = abs(valor_informado)
    else:
        material = e.material.strip()
        preco = _preco_vigente(material, e.data)
        if preco is None:
            return erro(f"Material '{material}' sem preço cadastrado")
        valor, motivo = _valor(abs(quantidade) * preco)
        if motivo:
            return erro(motivo)
    if valor == 0:
        # `lancar` recusa valor zero; sem esta regra a importação inteira cairia.
        return erro("Valor do scrap igual a zero")
    return ResultadoEntrada(e, StatusEntrada.VALIDA, linha=linha, valor=valor, estorno=estorno)


def _registrar(r: ResultadoEntrada, origem, por, importacao, competencia_atual: date) -> None:
    e = r.entrada
    textos = _textos(e)
    doc, item, material = textos["documento_sap"], textos["item"], textos["material"]
    quantidade, _ = _quantidade(e)
    reg = RegistroScrap.objects.create(
        **textos, data=e.data, linha=r.linha, quantidade=quantidade, valor=r.valor,
        estorno=r.estorno, origem=origem, lancado_por=por, importacao=importacao,
    )
    if r.estorno:
        tipo, valor = TipoLancamento.ESTORNO_SCRAP, r.valor
        descricao = f"Estorno de scrap {material} — doc {doc}/{item}"
    else:
        tipo, valor = TipoLancamento.SCRAP, -r.valor
        descricao = f"Scrap {material} — doc {doc}/{item}"
    competencia = carteiras_services.competencia_de(e.data)
    if competencia < competencia_atual:
        # Mês já fechado: cobra no mês atual, mantendo a data original visível no extrato.
        competencia = competencia_atual
        descricao += f" (scrap de {e.data:%d/%m/%Y})"
    carteiras_services.lancar(
        r.linha, valor, tipo, descricao, por=por,
        referencia=f"scrap:{reg.pk}", competencia=competencia,
    )


def registrar_scraps(entradas: list[ScrapEntrada], origem, por, importacao=None) -> ResumoRegistro:
    """Valida de novo (nunca confia numa prévia antiga) e lança as entradas válidas."""
    resumo = ResumoRegistro()
    with transaction.atomic(), estouro.lote():
        resultados = validar(entradas)
        ids = sorted({r.linha.pk for r in resultados if r.status == StatusEntrada.VALIDA})
        # Trava todas as linhas envolvidas de uma vez, em ordem crescente de id (evita deadlock).
        list(Linha.objects.select_for_update().filter(pk__in=ids).order_by("pk"))
        competencia_atual = carteiras_services.competencia_atual()
        for r in resultados:
            if r.status == StatusEntrada.ERRO:
                resumo.erros.append(r)
            elif r.status == StatusEntrada.DUPLICADA:
                resumo.duplicadas += 1
            else:
                try:
                    with transaction.atomic():  # savepoint por entrada
                        _registrar(r, origem, por, importacao, competencia_atual)
                except IntegrityError:
                    # Corrida com outro envio que gravou a mesma chave depois da validação.
                    doc, item = _chave(r.entrada)
                    if not RegistroScrap.objects.filter(documento_sap=doc, item=item).exists():
                        raise
                    resumo.duplicadas += 1
                else:
                    resumo.importadas += 1
    return resumo
