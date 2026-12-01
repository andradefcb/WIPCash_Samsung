# WIP Cash — Interface estilo banco (Design)

**Data:** 2026-12-01
**Status:** aguardando aprovação
**Mockups aprovados:** `2026-12-01-interface-banco/mockup-carteira-lider.html` (**só a parte de cima**, "Carteira do líder — Industrial escuro"; as opções "1 · Grade" e "2 · Gráfico" embaixo foram superadas) e `2026-12-01-interface-banco/mockup-dashboard.html` (o dashboard final). Abra no navegador; são a referência visual obrigatória. Os valores dos mockups são ilustrativos.

Legenda: *(decisão do Claude)* = escolhido por Claude, sem confirmação explícita do usuário.

---

## 1. Intenção

Dar ao WIP Cash uma **identidade visual própria, inspirada em app de banco**: saldo em destaque num "cartão", ações rápidas (pedir empréstimo, extrato), extrato como lista de movimentações. Para a **coordenação, que analisa na mesa**, o painel vira um **dashboard geral** com o saldo de cada linha de uma vez.

## 2. Objetivos

- Tema único **"Industrial escuro"**: fundo escuro (do estilo A), cartão azul com chip âmbar, botões âmbar, faixa âmbar sob a barra superior (do estilo C).
- Carteira do líder com cara de app de banco (mockup da carteira).
- Dashboard da coordenação = **grade de cartões + coluna com ranking e aprovações** (mockup do dashboard).
- **Todas as telas** do sistema no novo visual, coerentes entre si.

## 3. Não-objetivos

- Mudar regras de negócio, permissões, URLs ou serviços (só o que o dashboard precisa para calcular os números).
- Modo claro ou botão de alternar tema *(decisão do Claude)*.
- Restilizar o `/admin/` técnico do Django.
- Gráficos com biblioteca JavaScript: barras e ranking são HTML/CSS.
- Atualização automática do dashboard (é análise na mesa, não TV).

## 4. Anti-objetivos

- Visual bonito com número errado: todo valor exibido vem dos serviços já testados (`saldo`, `consumido`, `OrcamentoMensal`).
- Perder legibilidade: contraste de texto adequado no fundo escuro; vermelho/verde nunca são o único sinal (sempre há texto, ex.: "⚠ estourada", "111%").
- Quebrar alguma tela existente: os 292 testes continuam passando.

## 5. Restrições

- Abordagem **A** (escolhida pelo usuário): tema próprio sobre o **Bootstrap 5.3.3** (CDN, já usado), templates do Django renderizados no servidor, sem nova ferramenta de build nem dependência.
- Bootstrap no modo escuro nativo (`data-bs-theme="dark"`) + variáveis CSS do WIP Cash.
- O CSS do tema fica em **`templates/_tema.css` incluído inline** num `<style>` do `base.html` *(decisão do Claude)*: evita configurar arquivos estáticos em produção (hoje não há `STATICFILES_DIRS` nem servidor de estáticos), sem dependência nova.
- Interface em pt-br; dinheiro sempre via filtro `|usd`.
- Deve funcionar em tela de notebook (≥ 1280 px) e continuar usável em celular (cartões empilham).

## 6. Design

### 6.1 Tema (tokens)

| Token | Valor | Uso |
|---|---|---|
| `--wc-bg` | `#0e1525` | fundo da página |
| `--wc-topo` | `#0a1020` | barra superior |
| `--wc-superficie` | `#151f35` | caixas/indicadores |
| `--wc-superficie-2` | `#121b2f` | listas, painéis laterais |
| `--wc-borda` | `#24314f` | bordas |
| `--wc-texto` | `#e8ecf4` | texto principal |
| `--wc-ambar` | `#f59e0b` | ação primária, faixa do topo, chip |
| `--wc-cartao` | `linear-gradient(120deg,#123a7a,#1e5bb8)` | cartão de linha saudável |
| `--wc-cartao-estouro` | `linear-gradient(120deg,#5b1020,#8b1a2e)` | cartão de linha estourada |
| `--wc-positivo` | `#4ade80` | créditos, consumo ≤ 50% |
| `--wc-alerta` | `#fcd34d` | consumo 50–100% |
| `--wc-negativo` | `#f87171` / texto `#fca5a5` | débitos, estouro, consumo > 100% |

Fonte: pilha do sistema (`Segoe UI, system-ui, sans-serif`). Bordas arredondadas 10–16 px. Botão primário = âmbar com texto escuro.

### 6.2 Componentes reutilizáveis (includes de template)

- **Barra superior** (`base.html`): marca "WIP Cash | <subtítulo>", menu por papel (o mesmo de hoje), badge âmbar de pendências, usuário e "Sair". Faixa âmbar de 2 px embaixo.
- **Cartão de linha** (`_cartao_linha.html`): chip âmbar, "Código — Nome · líder", saldo grande, barra de consumo, "N% consumido" e "orç. X". Variante estourada (fundo vermelho + selo "⚠ estourada"). Todo o cartão é link para o extrato.
- **Indicador** (`_indicador.html`): rótulo, valor grande, linha de apoio; variantes neutra, alerta (âmbar) e perigo (vermelho).
- **Barra de consumo**: largura = min(% consumido, 100); cor pela faixa: **≤ 50% verde, ≤ 100% âmbar, > 100% vermelho** *(decisão do Claude, aprovada no mockup)*.
- **Lista de movimentações**: linhas com marcador colorido, descrição, data e valor (vermelho débito, verde crédito), sem cara de tabela.
- **Botões de ação rápida**: primário âmbar, secundário contornado.

### 6.3 Telas

| Tela | Como fica |
|---|---|
| Login | Cartão central escuro com a marca e a faixa âmbar. |
| Minhas linhas (líder) | Um **cartão de linha** por linha que lidera; ao lado, orçamento e consumido (mockup da carteira). |
| Extrato | Topo = cartão grande da linha + caixas Orçamento/Consumido + ações rápidas ("Pedir empréstimo" só para o líder atual, como hoje; o seletor de competência substitui o "Extrato completo" do mockup — é a mesma página, outro mês *(decisão do Claude)*). Lista de movimentações do mês. Na tela "Minhas linhas", o "Extrato completo" é o link para este extrato. |
| **Painel (dashboard)** | Ver 6.4. |
| Empréstimos — lista | Abas no estilo escuro; cada pedido como linha de lista com status em selo colorido e valor. |
| Empréstimos — novo | Estilo "transferência": de (linha do líder) → para (linha credora com saldo), valor grande, motivo, botão âmbar. |
| Empréstimos — detalhe | Cabeçalho com valor e status; linha do tempo vertical; formulários de ação como hoje (um por grupo). |
| Associação, Lançar scrap, Ajuste, Importar/Mapeamento/Prévia/Histórico | Mesmos campos e fluxos; formulários e tabelas no tema escuro (Bootstrap dark + tokens). |

### 6.4 Dashboard da coordenação (`/gestao/`)

Visível como hoje: supervisor/coordenador veem **as linhas deles**; admin vê todas.

**Cabeçalho:** "Visão geral · <Mês>/<Ano>" (competência atual, mês por extenso). O "atualizado agora" do mockup é omitido *(decisão do Claude)*. O menu continua o atual, por papel (o mockup mostra só um exemplo).

**Definição de "estourada" (vale para tudo nesta tela):** **saldo < 0** — a mesma regra do e-mail de estouro e da ordenação atual. O **% de consumo** (scrap ÷ orçamento) é uma informação separada: uma linha pode ter consumido 111% e estar positiva por ter recebido empréstimo; ela **não** é estourada, mas sua barra fica vermelha.

**Indicadores (4):**
1. **Saldo total** = soma dos **saldos** das linhas visíveis (inclui orçamento, scrap, estornos, empréstimos e ajustes); apoio "de US$ X orçados" (soma dos `OrcamentoMensal` da competência; linhas sem orçamento contam 0). Os dois números não precisam fechar entre si.
2. **Consumo do mês**: número grande em **US$** = soma de `consumido`; barra = consumo ÷ orçamento total, com o % ao lado *(decisão do Claude)*. Se o orçamento total for 0: barra cinza e "sem orçamento".
3. **Linhas estouradas** = "N de M" (saldo < 0); apoio com os nomes (até 3, depois "+K"). Variante perigo se N > 0.
4. **Aprovações pendentes** = quantidade de `pedidos_para_acao(usuário)`, sem filtro extra; apoio "US$ X em análise" (soma dos valores). Variante alerta se > 0.

**Grade (≈ 2/3 da largura):** cartões de linha, **estouradas primeiro**, depois por nome (regra atual). Clique abre o extrato.

**Coluna direita (≈ 1/3, fixa ao rolar em telas largas):**
- **Ranking de consumo:** linhas ordenadas por **% do orçamento consumido**, decrescente *(decisão do Claude, aprovada no mockup)*; posição, nome, barra de consumo e %. Linha sem orçamento aparece no fim com "sem orçamento".
- **Aprovações pendentes:** os pedidos de `pedidos_para_acao`, cada um com "#id · solicitante ← credora", valor e botão "Revisar" (link para o detalhe).

**Cálculo:** um serviço novo em `carteiras/services.py`, por exemplo `resumo_painel(usuario, competencia)`, que devolve os indicadores e a lista de linhas com `saldo`, `orcamento`, `consumido` e `pct_consumo` — testado com testes de unidade. A view só monta o contexto.

### 6.5 Casos de borda

- Linha sem orçamento no mês: % de consumo indefinido → barra cinza e texto "sem orçamento"; vai para o fim do ranking.
- Nenhuma linha visível: estado vazio amigável ("Nenhuma linha sob sua responsabilidade").
- Linha sem líder: cartão mostra "sem líder".
- Valores longos (ex.: US$ -1.234.567,89): o saldo do cartão não pode estourar o layout (fonte reduz/quebra).

## 7. Abordagens consideradas

| Abordagem | Prós | Contras | Decisão |
|---|---|---|---|
| **A) Tema próprio sobre o Bootstrap** | Menor mudança; regras e testes intactos; nada novo para a TI. | O visual depende do CSS escrito à mão. | **Escolhida pelo usuário.** |
| B) Trocar Bootstrap por Tailwind | Mais liberdade de desenho. | Exige build com Node em produção; mesmo resultado visual. | Descartada. |
| C) Front-end separado (React) | — | Reescrita de telas, login e permissões só pelo visual. | Descartada. |

## 8. Verificação

- Os testes atuais continuam passando; testes novos para `resumo_painel` (totais, estouradas, % de consumo, ordem do ranking, linha sem orçamento, pendências) e para o dashboard renderizar indicadores, cartões e ranking.
- Conferência visual no navegador com os dados de demonstração, por papel (líder, supervisor/coordenador, admin), comparando com os mockups.

## 9. Deixado para o construtor

- Detalhes de espaçamento, ícones (caracteres Unicode ou SVG inline; sem biblioteca nova) e responsividade fina.
- Organização interna dos includes e do CSS.
- Estilo exato de abas, tabelas e formulários dentro do tema.
