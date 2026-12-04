@echo off
setlocal
chcp 65001 >nul
title Reembolsos Jadlog - App

cd /d "%~dp0"

set VENV=.venv\Scripts\activate.bat

if not exist "%VENV%" (
    echo [ERRO] Ambiente virtual nao encontrado em .venv
    echo Crie com: python -m venv .venv
    echo Depois instale: pip install -r requirements.txt
    pause
    exit /b 1
)

call "%VENV%"

if not exist "app.py" (
    echo [ERRO] app.py nao encontrado nesta pasta.
    echo Coloque este .bat na raiz do projeto.
    pause
    exit /b 1
)

echo.
echo Limpando cache do Python...
for /d /r %%d in (__pycache__) do @if exist "%%d" rd /s /q "%%d" 2>nul

echo Iniciando o aplicativo...
echo.
streamlit run app.py

echo.
echo O aplicativo foi encerrado.
pause