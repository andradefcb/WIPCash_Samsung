# WIP Cash

## O que é

Carteira digital interna da fábrica. Cada linha de produção tem uma carteira em **US$** com orçamento mensal; o scrap gerado pela linha é debitado dela à medida que é lançado. Quando o saldo fica negativo, supervisor e coordenador recebem um e-mail. Para cobrir o scrap, o líder pode pedir emprestado o saldo de outra linha, com fluxo de aprovação. O scrap entra por planilha exportada do SAP ou por lançamento avulso. O saldo é sempre calculado a partir do extrato (imutável) e não passa para o mês seguinte.

Feito em Python + Django (interface em português do Brasil).

## Como rodar

### Jeito mais fácil: `iniciar_wipcash.bat`

Dê **duplo clique em `iniciar_wipcash.bat`** na pasta do projeto. Ele:

1. na primeira vez, cria o ambiente Python (`.venv`) e instala as dependências (precisa do Python 3.12+ instalado com "Add python.exe to PATH" e de internet);
2. atualiza o banco de dados e desconecta todos os usuários (todo mundo entra de novo com usuário e senha);
3. roda a virada do mês (`abrir_mes`): credita o orçamento do mês atual de cada linha. Pode rodar quantas vezes for preciso — nunca credita em dobro. Linhas sem orçamento cadastrado no mês são avisadas ao administrador por e-mail (uma vez por mês);
4. se ainda não houver nenhum usuário, pede para criar o administrador;
5. abre o navegador em http://localhost:8000 e deixa o sistema rodando.

Para parar, feche a janela preta (ou aperte Ctrl+C nela). Esse inicializador é para uso local e testes; em produção, siga o checklist de deploy abaixo.

### Pelo terminal

No Windows (PowerShell), na pasta do projeto:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser   # ou use os dados de demonstração (abaixo)
python manage.py runserver
```

Abra http://localhost:8000/. Em desenvolvimento os e-mails aparecem no console.

Para o administrador de verdade, crie o superusuário e, no admin (`/admin/`), defina o **papel** dele como Administrador, cadastre usuários, linhas, supervisor/coordenador de cada linha e orçamentos.

### Dados de demonstração

```powershell
$env:WIPCASH_DEMO_SENHA = "uma-senha-de-teste"   # opcional
python manage.py demo
```

Cria (de forma idempotente) `admin`, `sup1`, `sup2`, `coord1`, `coord2` e `lider1`..`lider4` (e-mail `<usuario>@wipcash.local`), as linhas `L01`..`L04` com orçamento de US$ 5.000,00, abre o mês e lança alguns scraps (a `L02` estoura o saldo). Se `WIPCASH_DEMO_SENHA` não estiver definida, uma senha aleatória é gerada e impressa uma única vez. A senha só é definida para usuários criados naquela execução. **O comando se recusa a rodar com `DEBUG=False`.**

## Variáveis de ambiente

| Variável | Padrão | Para quê |
|---|---|---|
| `SECRET_KEY` | chave só de desenvolvimento | Obrigatória com `DEBUG=False` (o sistema não inicia sem ela). |
| `DEBUG` | `True` | Use `False` em produção. |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Nomes do servidor, separados por vírgula. |
| `DATABASE_URL` | SQLite em `db.sqlite3` | Ex.: `postgres://usuario:senha@host:5432/wipcash`. |
| `EMAIL_BACKEND` | console | Em produção: `django.core.mail.backends.smtp.EmailBackend`. |
| `EMAIL_HOST`, `EMAIL_PORT` | `localhost`, `25` | Servidor SMTP. |
| `EMAIL_USER`, `EMAIL_PASSWORD` | vazio | Credenciais SMTP. |
| `EMAIL_USE_TLS` | `False` | `True` para STARTTLS. |
| `DEFAULT_FROM_EMAIL` | `wipcash@localhost` | Remetente dos e-mails. |
| `WIPCASH_TZ` | `America/Sao_Paulo` | Fuso horário (define a virada do mês). |
| `WIPCASH_BASE_URL` | `http://localhost:8000` | Endereço público, usado nos links dos e-mails. |
| `WIPCASH_DEMO_SENHA` | (gerada) | Senha dos usuários do comando `demo`. |
| `WIPCASH_SESSAO_MINUTOS` | `30` | Minutos sem uso até o login cair. O login também cai ao fechar o navegador. |
| `WIPCASH_CSRF_TRUSTED_ORIGINS` | origem de `WIPCASH_BASE_URL` | Origens aceitas pelo CSRF, separadas por vírgula (ex.: `https://wipcash.empresa.local`). Sem ela, usa esquema + host de `WIPCASH_BASE_URL`. |
| `WIPCASH_BEHIND_HTTPS_PROXY` | desligado | `1` quando o app roda atrás de proxy reverso com HTTPS: confia no cabeçalho `X-Forwarded-Proto` e marca os cookies de sessão e CSRF como `Secure`. |
| `EMAIL_TIMEOUT` | `10` | Tempo máximo (segundos) de espera pelo servidor SMTP. |
| `WIPCASH_LOG_DIR` | pasta `logs/` do projeto | Onde fica o `wipcash.log` (arquivo rotativo, 5 × 5 MB; avisos e erros dos apps e erros do Django). A pasta é criada se não existir. |

## Agendar a virada do mês

O comando `abrir_mes` credita o orçamento do mês em cada linha ativa, cancela empréstimos pendentes do mês anterior e avisa os administradores sobre linhas sem orçamento. Ele é **idempotente**: rodar duas vezes não credita em dobro. Por isso o mais simples e seguro é agendá-lo **todo dia** às 00:10; no dia 1º ele abre o mês e nos outros dias não faz nada (e ainda cobre um dia em que o servidor esteve desligado).

No Agendador de Tarefas do Windows (ajuste os caminhos):

```powershell
schtasks /Create /TN "WIPCash abrir_mes" /SC DAILY /ST 00:10 /RU SYSTEM `
  /TR "cmd /c cd /d C:\WIPCash && .venv\Scripts\python.exe manage.py abrir_mes >> abrir_mes.log 2>&1"
```

Defina as variáveis de ambiente (`DATABASE_URL` etc.) no nível da máquina para que a tarefa as enxergue.

O Agendador roda no **horário do sistema operacional**, mas o `abrir_mes` decide o mês pelo fuso de `WIPCASH_TZ`. Se o fuso do servidor for outro, ajuste o horário da tarefa para que ela rode depois da meia-noite em `WIPCASH_TZ` (rodando todo dia, no pior caso o mês abre na execução do dia seguinte). Para abrir um mês específico: `python manage.py abrir_mes --competencia 2026-12`.

## Deploy (checklist para a TI)

- [ ] **PostgreSQL**: criar o banco e definir `DATABASE_URL`; instalar o driver (`pip install "psycopg[binary]"`). SQLite serve só para desenvolvimento.
- [ ] `DEBUG=False` **definido explicitamente** (o padrão, sem a variável, é `True`).
- [ ] `SECRET_KEY` longa e aleatória, guardada fora do repositório.
- [ ] `ALLOWED_HOSTS` com o nome do servidor (ex.: `wipcash.empresa.local`).
- [ ] `WIPCASH_BASE_URL` com o endereço que os usuários acessam.
- [ ] E-mail: `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend` e `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USER`, `EMAIL_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL`.
- [ ] `python manage.py migrate` e `python manage.py createsuperuser`.
- [ ] `python manage.py collectstatic --noinput` (gera `staticfiles/`, definido em `STATIC_ROOT`); servir essa pasta em `/static/` pelo IIS/nginx (o servidor WSGI não serve estáticos).
- [ ] Servidor WSGI no Windows, por exemplo waitress (não está no `requirements.txt`; instale na hora do deploy):
  ```powershell
  pip install waitress
  waitress-serve --listen=127.0.0.1:8000 --trusted-proxy=127.0.0.1 `
    --trusted-proxy-headers=x-forwarded-proto wipcash.wsgi:application
  ```
  de preferência atrás de um proxy reverso com HTTPS, rodando como serviço do Windows. Com `--trusted-proxy` o waitress só aceita `X-Forwarded-*` vindos do proxy (ajuste o IP se o proxy estiver em outra máquina).
- [ ] Atrás do proxy HTTPS: `WIPCASH_BEHIND_HTTPS_PROXY=1`, o proxy enviando `X-Forwarded-Proto: https`, e o app **acessível só pelo proxy** (escutando em `127.0.0.1` ou com firewall); sem isso, um cliente poderia forjar o cabeçalho. Confira `WIPCASH_CSRF_TRUSTED_ORIGINS` (ou `WIPCASH_BASE_URL` com `https://`): sem a origem certa, todo formulário falha com erro 403 de CSRF.
- [ ] `EMAIL_TIMEOUT` (padrão 10 s) e a pasta de log (`WIPCASH_LOG_DIR`, padrão `logs/`) com permissão de escrita para o serviço.
- [ ] Pasta `media/` (planilhas importadas, `MEDIA_ROOT`) com permissão de escrita para o serviço e **sem acesso público**: não servir `/media/` pelo proxy.
- [ ] Agendar `abrir_mes` (seção acima).
- [ ] Backup diário do banco e da pasta `media/`, com teste de restauração.

## Papéis e telas

| Papel | O que faz | Telas |
|---|---|---|
| Líder | Vê saldo e extrato das suas linhas; pede empréstimo; aceita ou recusa pedidos recebidos. | `/linhas/`, `/emprestimos/` |
| Supervisor / Coordenador | Vê as linhas sob sua responsabilidade; associa líderes; aprova empréstimos; recebe e-mail de estouro; lança scrap avulso. | `/gestao/`, `/gestao/associacao/`, `/scrap/lancar/`, `/emprestimos/` |
| Administrador | Tudo acima, mais cadastros (usuários, linhas, orçamentos, preços), importação da planilha do SAP, ajustes de saldo (com justificativa) e estornos de scrap avulsos. | `/scrap/importar/`, `/gestao/ajuste/`, `/admin/` |

O login fica em `/conta/login/`.

### Ajustes e orçamento alterado no meio do mês

O extrato nunca é editado. Correções viram lançamentos:

- **Ajuste manual** (`/gestao/ajuste/`, só administrador): linha, valor (positivo credita, negativo debita) e justificativa obrigatória; entra como `AJUSTE` na competência atual.
- **Orçamento alterado no admin** depois que o mês já foi aberto: a diferença (novo − já creditado) é lançada automaticamente como `AJUSTE` ("Ajuste de orçamento (de X para Y)"). Orçamento cadastrado para o mês corrente (ou um mês passado) que ainda não tinha sido creditado é creditado na hora como `ORCAMENTO`, e o `abrir_mes` não credita de novo. Orçamento de mês futuro só é creditado pelo `abrir_mes` na virada. A competência de um orçamento existente não pode ser trocada; cadastre outro.
- **Estorno de scrap avulso** (`/scrap/lancar/`, caixa "Estorno"): só aparece para o administrador.

## Integração SAP (futuro)

Toda entrada de scrap passa por um único ponto: `scrap.services.registrar_scraps`. A planilha e o formulário são apenas adaptadores. Para integrar direto com o SAP (OData, RFC ou arquivo automático), escreva um adaptador novo que leia os dados do SAP, gere uma lista de `scrap.services.ScrapEntrada` e chame `registrar_scraps(entradas, OrigemScrap.<ORIGEM>, por=usuario)`. A deduplicação (documento SAP + item), os estornos, o débito na carteira e o e-mail de estouro continuam valendo sem mudança.

## Testes

```powershell
.venv/Scripts/python -m pytest
```
