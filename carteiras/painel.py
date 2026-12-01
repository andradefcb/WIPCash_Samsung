"""Números do dashboard da coordenação e dos cartões de linha.

"Estourada" é sempre saldo < 0. O % de consumo (scrap ÷ orçamento) é uma
informação separada: uma linha pode passar de 100% e continuar positiva por
ter recebido empréstimo.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .models import Linha, OrcamentoMensal
from .services import competencia_atual, consumido, linhas_visiveis, saldo

ZERO = Decimal("0.00")


def faixa_consumo(pct: int | None) -> str:
    """Faixa visual do consumo: ≤50 positivo, ≤100 alerta, >100 negativo, sem orçamento = "sem"."""
    if pct is None:
        return "sem"
    if pct <= 50:
        return "positivo"
    if pct <= 100:
        return "alerta"
    return "negativo"


def _percentual(parte: Decimal, total: Decimal | None) -> int | None:
    if not total:
        return None
    return int((parte / total * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


@dataclass
class LinhaPainel:
    linha: Linha
    lider: object | None
    saldo: Decimal
    orcamento: Decimal | None
    consumido: Decimal
    pct_consumo: int | None
    estourada: bool
    faixa: str


@dataclass
class ResumoPainel:
    competencia: date
    linhas: list[LinhaPainel] = field(default_factory=list)
    ranking: list[LinhaPainel] = field(default_factory=list)
    saldo_total: Decimal = ZERO
    orcamento_total: Decimal = ZERO
    consumo_total: Decimal = ZERO
    pct_consumo_total: int | None = None
    faixa_total: str = "sem"
    estouradas: list[LinhaPainel] = field(default_factory=list)
    pendentes: list = field(default_factory=list)
    valor_pendente: Decimal = ZERO


def linha_painel(linha: Linha, competencia: date | None = None) -> LinhaPainel:
    competencia = competencia or competencia_atual()
    orc = OrcamentoMensal.objects.filter(linha=linha, competencia=competencia).first()
    orcamento = orc.valor if orc else None
    s = saldo(linha, competencia)
    c = consumido(linha, competencia)
    pct = _percentual(c, orcamento)
    return LinhaPainel(
        linha=linha, lider=linha.lider_atual, saldo=s, orcamento=orcamento, consumido=c,
        pct_consumo=pct, estourada=s < 0, faixa=faixa_consumo(pct),
    )


def resumo_painel(usuario, competencia: date | None = None) -> ResumoPainel:
    from emprestimos.services import pedidos_para_acao  # local: emprestimos depende de carteiras

    competencia = competencia or competencia_atual()
    itens = [linha_painel(l, competencia) for l in linhas_visiveis(usuario)]
    r = ResumoPainel(competencia=competencia)
    r.linhas = sorted(itens, key=lambda i: (not i.estourada, i.linha.nome))
    r.ranking = sorted(
        itens, key=lambda i: (i.pct_consumo is None, -(i.pct_consumo or 0), i.linha.nome))
    r.saldo_total = sum((i.saldo for i in itens), ZERO)
    r.orcamento_total = sum((i.orcamento for i in itens if i.orcamento is not None), ZERO)
    r.consumo_total = sum((i.consumido for i in itens), ZERO)
    r.pct_consumo_total = _percentual(r.consumo_total, r.orcamento_total)
    r.faixa_total = faixa_consumo(r.pct_consumo_total)
    r.estouradas = [i for i in r.linhas if i.estourada]
    r.pendentes = list(pedidos_para_acao(usuario).select_related("solicitante", "credora"))
    r.valor_pendente = sum((p.valor for p in r.pendentes), ZERO)
    return r
