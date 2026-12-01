# Interface estilo banco — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Aplicar a todas as telas do WIP Cash o tema "Industrial escuro" com cara de app de banco e transformar `/gestao/` num dashboard (indicadores + grade de cartões + ranking + aprovações).

**Architecture:** Tema próprio (variáveis CSS `--wc-*`) sobre o Bootstrap 5.3.3 em modo escuro, com o CSS em `templates/_tema.css` incluído inline no `base.html`. Componentes visuais viram includes de template. Os números do dashboard vêm de um serviço novo `resumo_painel` testado em unidade; as views só montam contexto. Regras de negócio, URLs e permissões não mudam.

**Tech Stack:** Django 5.2 templates, Bootstrap 5.3.3 (CDN), CSS próprio, pytest-django.

**Spec:** `docs/superpowers/specs/2026-12-01-interface-banco-design.md` (mockups em `docs/superpowers/specs/2026-12-01-interface-banco/` — referência visual obrigatória: topo de `mockup-carteira-lider.html` e `mockup-dashboard.html`).

## Global Constraints

- Sem dependência nova e sem build: Bootstrap 5.3.3 via jsDelivr (já usado), nenhuma lib JS/CSS adicional; ícones = caracteres Unicode ou SVG inline.
- `<html ... data-bs-theme="dark">`; só modo escuro.
- Tokens exatos (spec 6.1): `--wc-bg #0e1525`, `--wc-topo #0a1020`, `--wc-superficie #151f35`, `--wc-superficie-2 #121b2f`, `--wc-borda #24314f`, `--wc-texto #e8ecf4`, `--wc-ambar #f59e0b`, `--wc-cartao linear-gradient(120deg,#123a7a,#1e5bb8)`, `--wc-cartao-estouro linear-gradient(120deg,#5b1020,#8b1a2e)`, `--wc-positivo #4ade80`, `--wc-alerta #fcd34d`, `--wc-negativo #f87171`, texto negativo `#fca5a5`.
- Faixas de consumo: **≤ 50% positivo (verde), ≤ 100% alerta (âmbar), > 100% negativo (vermelho), sem orçamento = "sem" (cinza)**.
- "Estourada" = **saldo < 0** (independente do % de consumo).
- Vermelho/verde nunca são o único sinal: sempre há texto ("⚠ estourada", "111%", "sem orçamento").
- Dinheiro sempre via `|usd`; interface em pt-br.
- `/admin/` do Django não é restilizado. URLs, nomes de rota, permissões e serviços existentes não mudam.
- Testes: `.venv/Scripts/python -m pytest -W error -q` (≈ 5 s). Os 292 testes atuais continuam passando; testes que checam classe CSS de cor (`text-success`/`text-danger`) passam a checar as classes novas `wc-valor-positivo`/`wc-valor-negativo` — nenhuma asserção de comportamento pode ser removida.
- Commits terminam com `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Linha sem orçamento no mês** → cartão e ranking mostram "sem orçamento", barra cinza, vai para o fim do ranking; nenhum erro de divisão. *(Task 2 e 3)*
2. **Linha que consumiu > 100% mas tem saldo positivo (recebeu empréstimo)** → barra vermelha "N%", mas **não** conta como estourada nem recebe o cartão vermelho. *(Task 2 e 3)*
3. **Supervisor/coordenador sem nenhuma linha** → dashboard mostra estado vazio e indicadores zerados, sem erro. *(Task 3)*
4. **Saldo muito grande ou muito negativo (ex.: US$ -1.234.567,89)** → o número cabe no cartão (fonte encolhe/quebra), sem estourar o layout. *(Task 1: regra CSS; conferido visualmente)*
5. **Linha sem líder** → cartão mostra "sem líder". *(Task 3)*

---

## File Structure

```
templates/_tema.css                   # NOVO: tokens + componentes (inline no base)
templates/base.html                   # tema escuro, barra superior com faixa âmbar
templates/registration/login.html     # login com a marca
templates/componentes/_cartao_linha.html   # NOVO: cartão de linha (chip, saldo, barra)
templates/componentes/_indicador.html      # NOVO: caixa de indicador
templates/componentes/_barra_consumo.html  # NOVO: barra de consumo por faixa
templates/carteiras/painel.html       # dashboard
templates/carteiras/minhas_linhas.html, extrato.html, _cartoes.html (removido ou reescrito)
templates/emprestimos/lista.html, novo.html, detalhe.html
templates/carteiras/associacao.html, ajuste.html; templates/scrap/*.html
carteiras/painel.py                   # NOVO: resumo_painel + dataclasses
core/templatetags/painel.py           # NOVO: filtro faixa_consumo
carteiras/views.py                    # painel usa resumo_painel
tests/test_painel_resumo.py           # NOVO
tests/test_views_painel.py            # NOVO
```

---

### Task 1: Tema base, barra superior e login

**Files:**
- Create: `templates/_tema.css`
- Modify: `templates/base.html`, `templates/registration/login.html`
- Test: `tests/test_tema.py`

**Interfaces:**
- Produces: classes CSS usadas pelas próximas tasks — `.wc-topo` (barra), `.wc-cartao`, `.wc-cartao--estouro`, `.wc-chip`, `.wc-saldo` (número grande, `font-size: clamp(...)` + `overflow-wrap:anywhere`), `.wc-caixa` (superfície com borda), `.wc-lista` / `.wc-lista__item` (movimentações), `.wc-barra` / `.wc-barra__fill--positivo|alerta|negativo|sem`, `.wc-btn-primario` (âmbar, texto escuro), `.wc-btn-secundario` (contornado), `.wc-selo` (badge), `.wc-valor-positivo` / `.wc-valor-negativo`, `.wc-indicador` + `--alerta` / `--perigo`.
- `base.html` mantém os blocos `title` e `content`, o menu por papel atual, o badge de pendências e o logout via POST.

- [ ] **Step 1: Teste que falha** (`tests/test_tema.py`)

```python
def test_base_usa_tema_escuro(client, lider):
    client.force_login(lider)
    html = client.get("/linhas/").content.decode()
    assert 'data-bs-theme="dark"' in html
    assert "--wc-ambar: #f59e0b" in html
    assert 'class="wc-topo' in html

def test_login_tem_marca(client):
    html = client.get("/conta/login/").content.decode()
    assert "WIP Cash" in html and 'data-bs-theme="dark"' in html
```

- [ ] **Step 2:** Rodar `.venv/Scripts/python -m pytest tests/test_tema.py -q` → FAIL.
- [ ] **Step 3:** Escrever `_tema.css` (tokens exatos da Global Constraints em `:root`, `body{background:var(--wc-bg);color:var(--wc-texto)}`, sobrescrever `--bs-body-bg`, `--bs-border-color` etc. para os tokens, e as classes listadas em Interfaces). `base.html`: `<html lang="pt-br" data-bs-theme="dark">`, `<style>{% include "_tema.css" %}</style>`, barra `.wc-topo` com "WIP Cash" + subtítulo `{% block subtitulo %}{% endblock %}` e `border-bottom: 2px solid var(--wc-ambar)`; mensagens como alertas no tema. Login: cartão central `.wc-caixa` com a marca.
- [ ] **Step 4:** Rodar a suíte inteira → PASS (ajustar só asserções de classe de cor, se alguma quebrar, conforme Global Constraints).
- [ ] **Step 5:** Commit `feat: tema industrial escuro, barra superior e login`.

---

### Task 2: Serviço `resumo_painel` e filtro de faixa

**Files:**
- Create: `carteiras/painel.py`, `core/templatetags/painel.py`
- Test: `tests/test_painel_resumo.py`

**Interfaces:**
- Consumes: `carteiras.services.linhas_visiveis(u)`, `saldo(linha, competencia)`, `consumido(linha, competencia)`, `competencia_atual()`; `OrcamentoMensal`; `emprestimos.services.pedidos_para_acao(u)` (importar dentro da função — `emprestimos` depende de `carteiras`).
- Produces:

```python
@dataclass
class LinhaPainel:
    linha: Linha
    lider: Usuario | None
    saldo: Decimal
    orcamento: Decimal | None
    consumido: Decimal
    pct_consumo: int | None      # round(consumido / orcamento * 100), ROUND_HALF_UP; None se sem orçamento ou orçamento 0
    estourada: bool              # saldo < 0
    faixa: str                   # "positivo" | "alerta" | "negativo" | "sem"

@dataclass
class ResumoPainel:
    competencia: date
    linhas: list[LinhaPainel]    # grade: estouradas primeiro, depois por linha.nome
    ranking: list[LinhaPainel]   # pct_consumo desc; None no fim; empate por linha.nome
    saldo_total: Decimal
    orcamento_total: Decimal     # soma dos orçamentos existentes (sem orçamento = 0)
    consumo_total: Decimal
    pct_consumo_total: int | None  # None se orcamento_total == 0
    faixa_total: str
    estouradas: list[LinhaPainel]
    pendentes: list[PedidoEmprestimo]  # pedidos_para_acao(usuario), com select_related("solicitante", "credora")
    valor_pendente: Decimal

def faixa_consumo(pct: int | None) -> str   # em carteiras/painel.py; ≤50 positivo, ≤100 alerta, >100 negativo, None "sem"
def linha_painel(linha: Linha, competencia: date | None = None) -> LinhaPainel   # cálculo de uma linha; usado por resumo_painel e pela Task 4
def resumo_painel(usuario, competencia: date | None = None) -> ResumoPainel
```

- Filtro de template `{% load painel %}` → `{{ pct|faixa_consumo }}` (reexporta `carteiras.painel.faixa_consumo`).

- [ ] **Step 1: Testes que falham** (dados com `OrcamentoMensal` + `lancar` na competência atual; fixtures `linha`, `linha_b`, `admin_user`, `coordenador`)

```python
@pytest.mark.parametrize("pct,faixa", [(0,"positivo"),(50,"positivo"),(51,"alerta"),(100,"alerta"),(101,"negativo"),(None,"sem")])
def test_faixa_consumo(pct, faixa): assert faixa_consumo(pct) == faixa

def test_totais_e_estouradas(db, linha, linha_b, admin_user):
    # linha: orç 1000, scrap 1100 → saldo -100, 110% ; linha_b: orç 1000, scrap 200 → saldo 800, 20%
    r = resumo_painel(admin_user)
    assert r.saldo_total == Decimal("700.00") and r.orcamento_total == Decimal("2000.00")
    assert r.consumo_total == Decimal("1300.00") and r.pct_consumo_total == 65 and r.faixa_total == "alerta"
    assert [l.linha for l in r.estouradas] == [linha]
    assert r.linhas[0].linha == linha and r.linhas[0].estourada and r.linhas[0].faixa == "negativo"

def test_consumo_alto_com_saldo_positivo_nao_e_estourada(...)   # orç 1000, scrap 1100, ajuste +500 → pct 110, faixa negativo, estourada False, fora de r.estouradas
def test_linha_sem_orcamento(...)        # sem OrcamentoMensal, scrap 50 → orcamento None, pct None, faixa "sem", último no ranking; orcamento_total ignora
def test_ranking_por_percentual(...)     # 3 linhas 20%/90%/sem → ordem [90%, 20%, sem]
def test_sem_linhas_visiveis(db): ...    # criar no teste um Usuario papel SUPERVISOR sem linhas → linhas [], totais 0, pct_consumo_total None
def test_pendentes(...)                  # pedido aguardando aprovação do coordenador → len(pendentes)==1, valor_pendente == valor
def test_respeita_visibilidade(db, linha, linha_b, supervisor): ...   # supervisor só vê linha
```

- [ ] **Step 2:** Rodar → FAIL. **Step 3:** Implementar (um query por linha é aceitável). **Step 4:** Rodar → PASS.
- [ ] **Step 5:** Commit `feat: resumo do painel com indicadores, ranking e faixas de consumo`.

---

### Task 3: Componentes e dashboard `/gestao/`

**Files:**
- Create: `templates/componentes/_cartao_linha.html`, `_indicador.html`, `_barra_consumo.html`
- Modify: `templates/carteiras/painel.html`, `carteiras/views.py` (view `painel`)
- Test: `tests/test_views_painel.py` (e ajustar `tests/test_views_gestao.py` só onde checa marcação antiga do painel)

**Interfaces:**
- Consumes: `resumo_painel`, `LinhaPainel` (Task 2); classes da Task 1.
- Produces (includes reutilizados nas Tasks 4–5):
  - `{% include "componentes/_cartao_linha.html" with item=<LinhaPainel> link=True %}` — chip, "CÓDIGO — Nome · líder" (ou "sem líder"), saldo `.wc-saldo` com classe `wc-valor-negativo` se estourada, `_barra_consumo`, rodapé "N% consumido" (ou "sem orçamento") e "orç. X"; estourada → `.wc-cartao--estouro` + selo "⚠ estourada"; `link=True` envolve em `<a href="{% url 'carteiras:extrato' item.linha.pk %}">`.
  - `{% include "componentes/_indicador.html" with rotulo=... valor=... apoio=... variante="alerta|perigo|" %}`
  - `{% include "componentes/_barra_consumo.html" with pct=... faixa=... %}` — largura `min(pct,100)%`, classe da faixa.
- View `painel(request)`: contexto `{"r": resumo_painel(request.user)}`; mesma permissão de hoje.

Layout (mockup-dashboard): cabeçalho "Visão geral · {{ r.competencia|date:"F"|capfirst }}/{{ r.competencia|date:"Y" }}"; 4 indicadores conforme spec 6.4 (Estouradas: "N de M", apoio até 3 nomes + "+K", variante perigo se N>0; Aprovações: variante alerta se >0, apoio "US$ X em análise"); grade `col-lg-8` com cartões (2 por linha em ≥ lg); coluna `col-lg-4` `position-sticky top-0` com "Ranking de consumo" (posição, nome, barra, "N%" ou "sem orçamento") e "Aprovações pendentes" (cada pedido: "#id · solicitante ← credora", valor, botão "Revisar" → `emprestimos:detalhe`). Estado vazio: "Nenhuma linha sob sua responsabilidade".

- [ ] **Step 1: Testes que falham** (`tests/test_views_painel.py`)

```python
def test_dashboard_mostra_indicadores_e_cartoes(client, coordenador, linha):   # orç 1000, scrap 1100
    client.force_login(coordenador); html = client.get("/gestao/").content.decode()
    for t in ["Saldo total", "Consumo do mês", "Linhas estouradas", "Aprovações pendentes",
              "Ranking de consumo", "⚠ estourada", "110%", "1 de 1", f"/linhas/{linha.pk}/"]:
        assert t in html

def test_estouradas_primeiro_na_grade(...)          # posição do nome da estourada < posição da saudável
def test_linha_sem_orcamento_no_dashboard(...)      # "sem orçamento" no html
def test_linha_sem_lider_no_dashboard(...)          # "sem líder"
def test_dashboard_vazio(...)                       # supervisor sem linhas → "Nenhuma linha sob sua responsabilidade", 200
def test_pendencia_tem_botao_revisar(...)           # pedido aguardando aprovação → "Revisar" e f"/emprestimos/{p.pk}/"
```

- [ ] **Step 2:** Rodar → FAIL. **Step 3:** Implementar includes, template e view (remover uso de `_resumo` no painel; `_resumo` continua para as telas do líder até a Task 4). **Step 4:** Suíte inteira → PASS.
- [ ] **Step 5:** Commit `feat: dashboard da coordenação com cartões, ranking e aprovações`.

---

### Task 4: Carteira do líder e extrato

**Files:**
- Modify: `templates/carteiras/minhas_linhas.html`, `templates/carteiras/extrato.html`, `carteiras/views.py` (`minhas_linhas`, `extrato` passam `LinhaPainel` em vez de dict de `_resumo`), remover `templates/carteiras/_cartoes.html` e `_resumo` se ficarem sem uso.
- Test: `tests/test_views_lider.py` (atualizar asserções de classe de cor; acrescentar novas)

**Interfaces:**
- Consumes: `_cartao_linha`, `_barra_consumo`, classes da Task 1; `carteiras.painel.linha_painel(linha, competencia)` (Task 2).

Layout (topo do mockup-carteira-lider): **Minhas linhas** = para cada linha liderada, cartão grande (sem link no cartão inteiro; título linka ao extrato) + caixas "Orçamento" e "Consumido (N%)" + botões "⇄ Pedir empréstimo" (`.wc-btn-primario`, só se `pode_pedir` — mesma regra atual) e "≡ Extrato" (`.wc-btn-secundario`). **Extrato** = mesmo topo + seletor de competência + lista `.wc-lista` (marcador âmbar para scrap, verde para crédito; descrição; data já anotada por `_anotar_data`; valor com `wc-valor-positivo`/`wc-valor-negativo`).

- [ ] **Step 1:** Atualizar/adicionar testes: saldo positivo tem `wc-valor-positivo`, negativo `wc-valor-negativo`; cartão mostra "N% consumido"; "Pedir empréstimo" continua aparecendo só para o líder atual de linha ativa (testes existentes); extrato lista lançamentos com valor formatado.
- [ ] **Step 2:** Rodar → FAIL. **Step 3:** Implementar. **Step 4:** Suíte inteira → PASS.
- [ ] **Step 5:** Commit `feat: carteira do líder e extrato no estilo banco`.

---

### Task 5: Telas de empréstimo

**Files:**
- Modify: `templates/emprestimos/lista.html`, `novo.html`, `detalhe.html`
- Test: `tests/test_views_emprestimos.py` (só acrescentar)

Layout: **Lista** = abas (nav-pills no tema), cada pedido como item `.wc-lista__item` com "#id · solicitante → credora", selo de status colorido (aguardando = âmbar, aprovado = verde, recusado/rejeitado/cancelado = cinza/vermelho) e valor. **Novo** = "transferência": bloco "De" (linha do líder, com saldo via `|usd`) → "Para" (select de credora, que já mostra saldo) → valor em campo grande → motivo → botão âmbar "Enviar pedido". **Detalhe** = cabeçalho com valor grande e selo de status; dados; linha do tempo vertical (marcador por decisão, "Sistema" quando sem usuário); "Falta aprovar"; formulários de ação **exatamente como hoje** (um por grupo, `textarea` de comentário, `csrf_token`) — só classes visuais mudam.

- [ ] **Step 1:** Teste novo: detalhe aprovado mostra selo com "Aprovado"; novo pedido mostra "De" e "Para" e o saldo da linha do solicitante. Testes existentes (Enter não aprova, formulário de cancelar separado, botões por papel) continuam passando sem alteração.
- [ ] **Step 2:** Rodar → FAIL. **Step 3:** Implementar. **Step 4:** Suíte inteira → PASS.
- [ ] **Step 5:** Commit `feat: telas de empréstimo no estilo banco`.

---

### Task 6: Demais telas no tema

**Files:**
- Modify: `templates/carteiras/associacao.html`, `ajuste.html`, `templates/scrap/lancar.html`, `importar.html`, `mapeamento.html`, `previa.html`, `historico.html`
- Test: `tests/test_tema.py` (acrescentar)

Mesmos campos, fluxos e textos; trocar cartões/tabelas/botões pelas classes do tema (`.wc-caixa`, tabelas `table` no modo escuro com bordas `--wc-borda`, botão de submit principal `.wc-btn-primario`). Valores em US$ nas tabelas de prévia com `wc-valor-positivo`/`wc-valor-negativo`.

- [ ] **Step 1:** Teste parametrizado: para cada URL (`/gestao/associacao/`, `/gestao/ajuste/`, `/scrap/lancar/`, `/scrap/importar/`, `/scrap/importacoes/`) logado como admin → 200 e `wc-btn-primario` ou `wc-caixa` no HTML.
- [ ] **Step 2:** Rodar → FAIL. **Step 3:** Implementar. **Step 4:** Suíte inteira → PASS.
- [ ] **Step 5:** Commit `feat: demais telas no tema industrial escuro`.
