"""Ponto único de entrada do scrap: toda entrada (planilha, manual, futuro SAP) passa por aqui."""
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.db import IntegrityError, models, transaction
from django.utils import timezone

from carteiras import estouro
from carteiras import services as carteiras_services
from carteiras.models import Linha, TipoLancamento

from .models import ConfiguracaoImportacao, PrecoMaterial, RegistroScrap

CENTAVOS = Decimal("0.01")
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


def _chave(e: ScrapEntrada) -> tuple[str, str]:
    return (e.documento_sap.strip(), e.item.strip())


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
    """Classifica cada entrada como VALIDA, DUPLICADA ou ERRO. Não grava nada."""
    tipos_estorno = ConfiguracaoImportacao.obter().tipos_estorno
    codigos = {e.codigo_linha.strip() for e in entradas}
    linhas = {l.codigo_sap: l for l in Linha.objects.filter(codigo_sap__in=codigos, ativa=True)}
    existentes = _chaves_existentes({_chave(e) for e in entradas})
    hoje = _hoje()
    vistas: set[tuple[str, str]] = set()
    resultados = []

    def erro(e, motivo):
        return ResultadoEntrada(e, StatusEntrada.ERRO, motivo)

    for e in entradas:
        chave = _chave(e)
        codigo = e.codigo_linha.strip()
        if not all(chave):
            resultados.append(erro(e, "Documento SAP e item são obrigatórios"))
            continue
        linha = linhas.get(codigo)
        if linha is None:
            resultados.append(erro(e, f"Linha '{codigo}' não cadastrada"))
            continue
        if e.data > hoje:
            resultados.append(erro(e, "Data do scrap no futuro"))
            continue
        if chave in existentes or chave in vistas:
            resultados.append(ResultadoEntrada(e, StatusEntrada.DUPLICADA, linha=linha))
            continue
        estorno = (
            e.tipo_movimento.strip() in tipos_estorno
            or e.quantidade < 0
            or (e.valor or 0) < 0
        )
        if e.valor is not None:
            valor = abs(Decimal(e.valor))
        else:
            material = e.material.strip()
            preco = _preco_vigente(material, e.data)
            if preco is None:
                resultados.append(erro(e, f"Material '{material}' sem preço cadastrado"))
                continue
            valor = abs(e.quantidade) * preco
        valor = valor.quantize(CENTAVOS, rounding=ROUND_HALF_UP)
        if valor == 0:
            # `lancar` recusa valor zero; sem esta regra a importação inteira cairia.
            resultados.append(erro(e, "Valor do scrap igual a zero"))
            continue
        # Só a primeira ocorrência VÁLIDA de uma chave conta; as seguintes viram duplicadas.
        vistas.add(chave)
        resultados.append(
            ResultadoEntrada(e, StatusEntrada.VALIDA, linha=linha, valor=valor, estorno=estorno)
        )
    return resultados


def _registrar(r: ResultadoEntrada, origem, por, importacao, competencia_atual: date) -> None:
    e = r.entrada
    doc, item = _chave(e)
    material = e.material.strip()
    reg = RegistroScrap.objects.create(
        documento_sap=doc, item=item, data=e.data, linha=r.linha, material=material,
        quantidade=e.quantidade, valor=r.valor, estorno=r.estorno,
        tipo_movimento=e.tipo_movimento.strip(), ordem=e.ordem.strip(),
        origem=origem, lancado_por=por, importacao=importacao,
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
