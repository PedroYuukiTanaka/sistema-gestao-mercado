@echo off
REM Entra na pasta onde este arquivo .bat esta salvo.
cd /d "%~dp0"

REM Mostra uma mensagem simples para o usuario.
echo Iniciando o Sistema de Gestao de Mercado...
echo.
echo O navegador sera aberto em http://127.0.0.1:5000
echo.

REM Usa o Python do ambiente virtual local, se ele existir.
if exist ".venv\Scripts\python.exe" (
  set "PYTHON_CMD=.venv\Scripts\python.exe"
) else (
  REM Se nao existir .venv, tenta usar o Python instalado no Windows.
  set "PYTHON_CMD=python"
  where python >nul 2>nul
  if errorlevel 1 (
    REM Em algumas instalacoes do Windows, o comando do Python e "py".
    set "PYTHON_CMD=py"
    where py >nul 2>nul
    if errorlevel 1 (
      echo Python nao encontrado. Rode ATUALIZAR_DEPENDENCIAS.bat depois de instalar o Python.
      pause
      exit /b 1
    )
  )
)

REM Confere se as bibliotecas principais ja estao instaladas.
REM Este arquivo NAO baixa nada; ele so avisa se precisar atualizar dependencias.
%PYTHON_CMD% -c "import flask, flask_sqlalchemy, serial" >nul 2>nul
if errorlevel 1 (
  echo Dependencias nao encontradas.
  echo Rode ATUALIZAR_DEPENDENCIAS.bat uma vez e depois abra este inicializador novamente.
  pause
  exit /b 1
)

REM Inicia o sistema Flask.
%PYTHON_CMD% aplicativo.py

REM Mantem a janela aberta se o sistema fechar com alguma mensagem.
pause
