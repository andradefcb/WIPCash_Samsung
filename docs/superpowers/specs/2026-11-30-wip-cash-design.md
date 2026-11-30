# WIP Cash — Documento de Design

**Data:** 2026-11-30
**Status:** aguardando aprovação

Legenda: itens marcados com *(decisão do Claude)* foram decididos por Claude sem confirmação explícita do usuário. O resto foi dito ou aprovado pelo usuário.

---

## 1. Intenção

O WIP Cash é uma carteira digital interna da fábrica. Cada **linha de produção** tem uma carteira com um orçamento mensal, sob a responsabilidade de um **líder**. O scrap gerado pela linha é "pago" com esse saldo, de forma dinâmica, à medida que é lançado. Quando o saldo estoura, o supervisor e o coordenador recebem um e-mail. Para cobrir o scrap, o líder pode pegar emprestado o saldo de outras linhas, mas o empréstimo precisa ser aprovado antes.

**Por quê** *(decisão do Claude: não confirmado)*: dar ao líder a sensação de que o scrap custa dinheiro, com consequência visível, e dar à gestão visibilidade de quem está consumindo além do orçamento.

## 2. Objetivos

- O líder vê o saldo e o extrato do mês de cada linha sob sua responsabilidade.
- O scrap entra no sistema e é debitado da carteira da linha que o gerou.
- Quando o saldo fica negativo, o supervisor e o coordenador da linha recebem um e-mail automático.
- O líder pode pedir empréstimo de saldo a outras linhas, com fluxo de aprovação e histórico.
- O supervisor e o coordenador veem as carteiras das suas linhas, aprovam empréstimos e associam líderes às linhas.

## 3. Não-objetivos (por enquanto)

- **Integração direta com o SAP.** Nesta fase o scrap entra de forma manual (ver 6.4). A arquitetura já fica preparada para a integração.
- Dinheiro real ou integração financeira/contábil.
- Devolução de empréstimo: empréstimos **não** são devolvidos.
- App mobile nativo. O site deve funcionar razoavelmente bem no celular.
- Login corporativo (AD/SSO) na primeira versão *(decisão do Claude)*.
- Conversão de moeda: tudo é em dólar.

## 4. Anti-objetivos (o que tornaria o sistema um fracasso, mesmo funcionando)

- **Cobrança duplicada:** reimportar a mesma planilha do SAP, ou importar um scrap que já foi lançado à mão, não pode debitar o mesmo scrap duas vezes.
- **Saldo que não bate:** o saldo precisa ser explicável linha a linha pelo extrato. Nada é apagado; correções viram lançamentos de estorno ou ajuste.
- **Aprovação contornável:** nenhum empréstimo cai na carteira sem todas as aprovações exigidas.
- **Spam de e-mail:** supervisor e coordenador não podem receber um e-mail a cada scrap depois do estouro.

## 5. Restrições

- Stack: **Python + Django**.
- Fonte do scrap no futuro: **SAP**. Versão, layout do relatório e forma de acesso ainda desconhecidos.
- Orçamento: **mensal**, por linha.
- Moeda: **dólar (US$)**, que é a moeda em que o SAP informa o scrap.
- Interface em **português (Brasil)**.
- Vai rodar num servidor interno da empresa. O ambiente de hospedagem ainda não está definido.

## 6. Design

### 6.1 Carteira é da linha

- Cada **linha de produção** tem **uma carteira**.
- O **líder é o responsável atual** pela linha. Um líder pode ser responsável por várias linhas e vê todas as carteiras dele.
- Se o líder for trocado, o saldo e o histórico continuam com a linha. O sistema guarda o **histórico de responsáveis**: quem era o líder, de quando até quando, e quem fez a troca.
- Cada linha tem um **supervisor** e um **coordenador**.

### 6.2 Papéis

| Papel | O que faz |
|---|---|
| **Líder** | Vê as carteiras e os extratos das suas linhas; pede empréstimo para uma das suas linhas; aceita ou recusa pedidos recebidos em uma das suas linhas. Não lança scrap. |
| **Supervisor** | Vê as carteiras das linhas que supervisiona; **associa líderes às linhas**; aprova ou rejeita empréstimos; recebe e-mail de estouro; lança scrap avulso. |
| **Coordenador** | Igual ao supervisor, nas linhas sob sua coordenação. |
| **Administrador** | Cadastra usuários, linhas, supervisor e coordenador de cada linha e orçamentos; sobe a planilha do SAP; lança scrap avulso; faz ajustes e estornos. |

*(decisão do Claude)* O supervisor e o coordenador só associam líderes às linhas pelas quais eles respondem. Quem cria linhas e define o supervisor e o coordenador de cada uma é o administrador.

### 6.3 Modelo de dados (conceitual)

- **Usuário**: nome, e-mail, papel.
- **Linha de produção** (= carteira): nome, código da linha no SAP (por exemplo, o centro de trabalho), supervisor, coordenador, ativa/inativa.
- **Responsável pela linha**: linha, líder, início, fim (vazio = atual), quem associou.
- **Orçamento mensal**: linha, mês, valor em US$.
- **Lançamento (extrato)**: o registro imutável de tudo que mexe no saldo de uma linha. Cada lançamento tem linha, mês de competência, valor (+/−), tipo, referência à origem e quem o gerou. Tipos:
  - `ORCAMENTO`: crédito do orçamento do mês.
  - `SCRAP`: débito de um scrap.
  - `ESTORNO_SCRAP`: crédito vindo de um estorno do SAP.
  - `EMPRESTIMO_RECEBIDO` / `EMPRESTIMO_CONCEDIDO`.
  - `AJUSTE`: correção do administrador, sempre com justificativa.
- **Registro de scrap**: data do scrap, linha, material, quantidade, valor em US$, documento SAP + item (**obrigatório**), tipo de movimento (opcional), ordem de produção (opcional), origem (`PLANILHA` ou `MANUAL`), quem lançou.
- **Preço de material** *(decisão do Claude, usado só se a planilha não trouxer valor)*: material, preço unitário em US$, válido a partir de.
- **Importação**: arquivo, quem enviou, quando, e o resultado (importadas, duplicadas, com erro, cada uma com o motivo).
- **Pedido de empréstimo**: linha solicitante, linha credora, valor, motivo, status e o histórico de cada decisão (quem, papel, quando, decisão, comentário).
- **Registro de e-mail**: o que foi enviado, para quem, quando e por quê.

**Saldo** = soma dos lançamentos da linha no mês corrente. O saldo é sempre calculado a partir do extrato e nunca editado diretamente.

### 6.4 Entrada de scrap (manual, nesta fase)

1. **Upload da planilha exportada do SAP** (`.xlsx` ou `.csv`), feito pelo administrador:
   - Mapeamento das colunas configurável, porque o layout do relatório ainda não é conhecido. As colunas mínimas são: documento SAP, item, data, código da linha, material e quantidade. **Valor (US$)** é opcional.
   - *(decisão do Claude)* **Sem coluna de valor:** valor = quantidade × preço do material vigente na data do scrap. Material sem preço cadastrado = erro, e a linha não é importada. A tabela de preços é mantida pelo administrador e pode ser enviada também por planilha.
   - **Prévia antes de confirmar:** mostra as linhas válidas, as duplicadas e as com erro, cada uma com o motivo.
   - **Deduplicação** pela chave documento SAP + item, valendo tanto para scrap importado quanto para scrap lançado à mão.
   - Código de linha desconhecido = erro.
   - *(decisão do Claude)* **Estornos:** uma lista configurável de tipos de movimento de estorno (ou valor/quantidade negativos) faz a linha virar um `ESTORNO_SCRAP`, que é um crédito na carteira. Se for possível identificar o documento original, os dois ficam ligados.
2. **Lançamento avulso** por formulário, feito por **administrador, supervisor ou coordenador** (o líder não lança):
   - O **número do documento SAP + item é obrigatório**. Assim, quando a mesma planilha for importada depois, o scrap é reconhecido como já lançado.
   - O supervisor e o coordenador só lançam nas linhas deles.

**Preparação para o SAP:** toda entrada de scrap passa por um único serviço de importação, que recebe registros já normalizados. A planilha e o formulário são "adaptadores". Depois entra um adaptador SAP (OData, RFC ou arquivo automático) sem mudar as regras.

### 6.5 Ciclo mensal

- No 1º dia do mês, cada linha ativa recebe o crédito `ORCAMENTO` daquele mês. Isso roda por uma rotina agendada: um comando do Django, disparado pelo Agendador de Tarefas do Windows ou pelo cron. A rotina é idempotente, então rodar duas vezes não credita em dobro.
- Linha sem orçamento cadastrado no mês começa com zero, e o administrador é avisado.
- **O saldo não passa para o mês seguinte:** sobra e dívida ficam no histórico, e o mês novo começa só com o orçamento.
- *(decisão do Claude)* **Scrap de mês já fechado:** é cobrado no **mês atual**, com a data original visível no extrato (por exemplo, "scrap de 28/10/2026"). Senão, ele não teria efeito em nenhum saldo.

### 6.6 Estouro de saldo e e-mail

- Quando um lançamento faz o saldo de uma linha passar de **≥ 0 para < 0**, o sistema envia um e-mail ao **supervisor e ao coordenador** da linha, com cópia para o líder responsável.
- Envia **uma vez** por estouro. Se o saldo voltar a ficar ≥ 0 e estourar de novo, envia outro e-mail.
- Numa importação com vários scraps, a verificação é feita uma vez por linha, no fim da importação.
- Conteúdo: linha, líder, saldo atual, orçamento do mês, os scraps que causaram o estouro e um link para a carteira.
- E-mail via SMTP corporativo, configurável. Em desenvolvimento, os e-mails aparecem no console.

### 6.7 Empréstimo entre linhas

O pedido é sempre de uma **linha solicitante** (A) para uma **linha credora** (B).

```
Líder de A pede US$ X à linha B (com motivo)
  → Líder de B aceita ou recusa
  → Aprovação da chefia de A: supervisor E coordenador de A
  → Aprovação da chefia de B: supervisor E coordenador de B
  → Sistema transfere de uma vez: débito em B, crédito em A
```

- **A chefia de cada linha precisa autorizar.** As aprovações das chefias podem acontecer em qualquer ordem. *(decisão do Claude)* Se a mesma pessoa for chefia das duas linhas (por exemplo, o mesmo coordenador), uma única aprovação vale para as duas.
- Status: `AGUARDANDO_CREDOR` → `AGUARDANDO_APROVACAO` → `APROVADO` | `RECUSADO` (pelo líder credor) | `REJEITADO` (por alguma chefia) | `CANCELADO` (pelo solicitante, enquanto estiver pendente).
- Qualquer recusa ou rejeição encerra o pedido.
- A linha credora não pode emprestar mais do que o seu saldo positivo. Isso é checado no pedido e **de novo na última aprovação**, dentro da mesma transação que move o dinheiro.
- Cada etapa dispara um e-mail para quem precisa agir em seguida.
- O empréstimo **não é devolvido** e pode ser pedido a qualquer momento.
- *(decisão do Claude)* Um pedido que ainda estiver pendente na virada do mês é cancelado automaticamente, porque os saldos zeram.

### 6.8 Telas

- **Minhas linhas (líder):** um cartão por linha com o saldo em destaque (verde/vermelho), o orçamento do mês e quanto já foi consumido. Ao entrar numa linha: extrato e botão "Pedir empréstimo".
- **Painel da gestão (supervisor e coordenador):** todas as linhas sob sua responsabilidade, com saldo e consumo e as estouradas em destaque; fila de aprovações pendentes.
- **Associação de líderes (supervisor e coordenador):** lista das suas linhas com o líder atual de cada uma; trocar ou associar um líder; histórico de responsáveis.
- **Lançar scrap avulso (admin, supervisor, coordenador).**
- **Empréstimos:** pedidos enviados, recebidos e aguardando aprovação.
- **Importar scrap (admin):** upload, mapeamento de colunas, prévia e confirmação; histórico de importações.
- **Cadastros (admin):** usuários, linhas, orçamentos e preços de material. O admin do Django serve na primeira versão.

### 6.9 Stack técnica

- Python 3.12+, Django 5.x.
- Banco: SQLite em desenvolvimento, PostgreSQL em produção.
- Templates do Django + Bootstrap, renderizados no servidor. Sem SPA.
- Leitura de planilhas: `openpyxl` / `csv`.
- Login: autenticação padrão do Django (usuário e senha).
- Valores em `Decimal`, com 2 casas, nunca `float`.
- Testes automatizados com `pytest-django`, com foco em saldo, importação, deduplicação, estouro, empréstimo e ciclo mensal.
- Toda operação que mexe em saldo roda em **transação atômica**, com trava na linha da carteira para evitar condição de corrida.

## 7. Abordagens consideradas

| Abordagem | Prós | Contras | Decisão |
|---|---|---|---|
| **A) Sistema web em Python/Django** | Controle total das regras; fácil evoluir para a integração com o SAP; construível e testável; o usuário conhece Python. | Precisa de um servidor interno e da liberação da TI. | **Escolhida pelo usuário.** |
| B) Power Apps + SharePoint + Power Automate | Login corporativo, aprovações e e-mails prontos, sem servidor. | Regras espalhadas em configurações; licença premium para o conector SAP; Claude não consegue construir nem testar. | Descartada. |
| C) Excel com macros | Rápido e familiar. | Sem controle de acesso, aprovação confiável ou auditoria. | Descartada. |

## 8. Pontos em aberto (não bloqueiam a construção)

- Layout real do relatório SAP. Resolvido pelo mapeamento configurável, mas um exemplo do relatório (mesmo com dados fictícios) é necessário para validar.
- Se o relatório traz ou não o valor em US$, e como os estornos aparecem. As duas situações são cobertas (ver 6.4).
- O motivo de negócio do WIP Cash (seção 1).

## 9. Deixado para o construtor

- Layout visual das telas, cores e biblioteca de gráficos.
- Estrutura de apps e pastas do Django.
- Formato exato dos e-mails.
- Estratégia de deploy (fica documentada, mas é executada pela TI).
