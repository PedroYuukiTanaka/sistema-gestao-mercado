@echo off
REM Entra na pasta onde este arquivo .bat esta salvo.
cd /d "%~dp0"

REM Este arquivo serve apenas para instalar ou atualizar dependencias.
REM Use ele quando for preparar o computador ou depois de mudar dependencias.txt.
echo Atualizando dependencias do Sistema de Gestao de Mercado...
echo.

REM Procura uma instalacao do Python no Windows.
set "PYTHON_BASE=python"
where python >nul 2>nul
if errorlevel 1 (
  REM Em algumas instalacoes do Windows, o comando do Python e "py".
  set "PYTHON_BASE=py"
  where py >nul 2>nul
  if errorlevel 1 (
    echo Python nao encontrado. Instale o Python e rode este arquivo novamente.
    pause
    exit /b 1
  )
)

REM Cria o ambiente virtual .venv se ele ainda nao existir.
if not exist ".venv\Scripts\python.exe" (
  echo Criando ambiente virtual local...
  %PYTHON_BASE% -m venv .venv
  if errorlevel 1 (
    echo Nao foi possivel criar o ambiente virtual.
    pause
    exit /b 1
  )
)

REM A partir daqui, usa sempre o Python da .venv do projeto.
set "PYTHON_CMD=.venv\Scripts\python.exe"

REM Atualiza o pip dentro da .venv.
%PYTHON_CMD% -m pip install --upgrade pip
if errorlevel 1 (
  echo Falha ao atualizar o pip.
  pause
  exit /b 1
)

REM Instala ou atualiza as bibliotecas listadas em dependencias.txt.
%PYTHON_CMD% -m pip install -r dependencias.txt
if errorlevel 1 (
  echo Falha ao instalar as dependencias.
  pause
  exit /b 1
)

echo.
echo Dependencias atualizadas com sucesso.
echo Agora abra INICIAR_SISTEMA.bat para usar o sistema.
pause
