@echo off
rem WIP Cash - inicia o sistema neste computador (uso local / teste).
rem Duplo clique para abrir. Para parar, feche esta janela ou aperte Ctrl+C.
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title WIP Cash

rem 1. Ambiente Python (.venv) - criado so na primeira vez
if not exist ".venv\Scripts\python.exe" (
    echo [WIP Cash] Primeira execucao: criando o ambiente Python...
    where py >nul 2>nul && (py -3 -m venv .venv) || (python -m venv .venv)
    if not exist ".venv\Scripts\python.exe" (
        echo.
        echo [ERRO] Python nao encontrado. Instale o Python 3.12 ou mais novo em
        echo        https://www.python.org/downloads/ marcando "Add python.exe to PATH".
        pause
        exit /b 1
    )
    echo [WIP Cash] Instalando dependencias...
    ".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt
    if errorlevel 1 (
        echo [ERRO] Falha ao instalar as dependencias. Verifique a conexao com a internet.
        pause
        exit /b 1
    )
)
set "PY=.venv\Scripts\python.exe"

rem 2. Banco de dados atualizado
echo [WIP Cash] Atualizando o banco de dados...
"%PY%" manage.py migrate --noinput -v 0
if errorlevel 1 (
    echo [ERRO] Falha ao atualizar o banco de dados.
    pause
    exit /b 1
)

rem Ao iniciar, todo mundo precisa entrar de novo com usuario e senha.
"%PY%" manage.py encerrar_sessoes -v 0 >nul

rem Virada do mes: credita o orcamento do mes atual (pode rodar varias vezes; nunca credita em dobro).
echo [WIP Cash] Conferindo o orcamento do mes...
"%PY%" manage.py abrir_mes
if errorlevel 1 echo [AVISO] Nao foi possivel abrir o mes agora. O sistema vai subir mesmo assim.

rem 3. Sem nenhum usuario? Cria o administrador agora.
"%PY%" manage.py shell -c "import sys; from core.models import Usuario; sys.exit(0 if Usuario.objects.exists() else 3)" >nul 2>nul
if errorlevel 3 (
    echo.
    echo [WIP Cash] Nenhum usuario cadastrado. Crie o usuario administrador:
    "%PY%" manage.py createsuperuser
)

rem 4. Abre o navegador e sobe o servidor
echo.
echo [WIP Cash] Sistema em http://localhost:8000  (feche esta janela para parar)
if not defined WIPCASH_SEM_NAVEGADOR start "" cmd /c "timeout /t 3 /nobreak >nul & start http://localhost:8000"
"%PY%" manage.py runserver 8000
pause
