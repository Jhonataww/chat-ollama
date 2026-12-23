@echo off
REM ───────────────────────────────────────────────────────────────────────────
REM  chat-ollama: inicia o projeto (Windows)
REM
REM  Uso:   iniciar.bat                       chat completo (agente, voz, microfone, imagens)
REM         iniciar.bat --minimo              so chat + internet (instalacao leve)
REM         iniciar.bat --sem-imagem          tudo, menos o gerador de imagens
REM         iniciar.bat --imagem-cpu          instala tambem o gerador na CPU (mesmo tendo placa)
REM         iniciar.bat --porta 8010          outra porta
REM         iniciar.bat --atualizar           atualiza as bibliotecas Python
REM
REM  Na primeira vez cria um ambiente Python (venv) em %LOCALAPPDATA%\chat-ollama
REM  e instala o requirements.txt. Nas proximas, so confere e ja abre.
REM ───────────────────────────────────────────────────────────────────────────
setlocal EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

set "VENV=%LOCALAPPDATA%\chat-ollama\venv"
if defined CHAT_OLLAMA_VENV set "VENV=%CHAT_OLLAMA_VENV%"
set "REQ=requirements.txt"
set "PORTA=8000"
set "ATUALIZAR=0"
set "IMAGEM=1"
set "IMAGEM_CPU=0"
set "ARGS="

:args
if "%~1"=="" goto fimargs
if /i "%~1"=="--minimo" ( set "REQ=requirements-minimo.txt" & set "IMAGEM=0" & shift & goto args )
if /i "%~1"=="--sem-imagem" ( set "IMAGEM=0" & shift & goto args )
if /i "%~1"=="--imagem-cpu" ( set "IMAGEM_CPU=1" & shift & goto args )
if /i "%~1"=="--atualizar" ( set "ATUALIZAR=1" & shift & goto args )
if /i "%~1"=="--porta" ( set "PORTA=%~2" & set "ARGS=!ARGS! --porta %~2" & shift & shift & goto args )
set "ARGS=!ARGS! %1"
shift
goto args
:fimargs

echo.
echo chat-ollama - chat local com Ollama
echo.

echo ^> Conferindo o Python
set "PY="
where py >nul 2>nul && ( py -3 -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" 2>nul && set "PY=py -3" )
if not defined PY ( where python >nul 2>nul && ( python -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" 2>nul && set "PY=python" ) )
if not defined PY (
  echo Preciso do Python 3.10 ou mais novo: https://www.python.org/downloads/
  echo Na instalacao, marque "Add python.exe to PATH".
  pause & exit /b 1
)

echo ^> Conferindo o Ollama
curl -fs http://localhost:11434/api/tags >nul 2>nul
if errorlevel 1 (
  where ollama >nul 2>nul
  if errorlevel 1 (
    echo O Ollama nao esta instalado. Baixe em https://ollama.com/download e rode de novo.
    pause & exit /b 1
  )
  echo   Iniciando o Ollama...
  start "" /min ollama serve
  timeout /t 5 >nul
)
curl -fs http://localhost:11434/api/tags | findstr /c:"\"name\"" >nul
if errorlevel 1 (
  echo   Nenhum modelo instalado. Rode em outro terminal:  ollama pull gemma4:e4b
)

echo ^> Preparando o ambiente Python
if not exist "%VENV%\Scripts\python.exe" (
  echo   Criando o venv em %VENV% ^(so na primeira vez^)
  %PY% -m venv "%VENV%" || ( echo Nao consegui criar o venv. & pause & exit /b 1 )
)
set "VPY=%VENV%\Scripts\python.exe"
REM copia do requirements usada na ultima instalacao: se mudou, instala de novo
set "CARIMBO=%VENV%\.chat-ollama-%REQ%"
set "INSTALAR=0"
if "%ATUALIZAR%"=="1" set "INSTALAR=1"
fc /b "%REQ%" "%CARIMBO%" >nul 2>nul || set "INSTALAR=1"
if "!INSTALAR!"=="1" (
  echo   Instalando dependencias de %REQ% ^(a primeira vez demora alguns minutos^)...
  "%VPY%" -m pip install --upgrade pip -q
  if "%ATUALIZAR%"=="1" ( "%VPY%" -m pip install --upgrade -r "%REQ%" ) else ( "%VPY%" -m pip install -r "%REQ%" )
  if errorlevel 1 ( echo Falha ao instalar dependencias. & pause & exit /b 1 )
  copy /y "%REQ%" "%CARIMBO%" >nul
) else (
  echo   Dependencias ja instaladas
)

REM gerador de imagens: com placa de video (Vulkan) usa o stable-diffusion.cpp (~31 MB);
REM sem placa (ou com --imagem-cpu), torch + diffusers na CPU (~1 GB). Se falhar, o chat funciona igual.
if "%IMAGEM%"=="1" (
  "%VPY%" -m pip install -q -r requirements-imagem.txt
  set "GPU=GPU=nao"
  for /f "delims=" %%L in ('"%VPY%" instalar_sdcpp.py') do ( echo %%L & set "GPU=%%L" )
  set "PRECISA_CPU=0"
  if not "!GPU!"=="GPU=sim" ( set "PRECISA_CPU=1" & echo   Sem placa de video com Vulkan: as imagens vao ser feitas na CPU. )
  if "%IMAGEM_CPU%"=="1" set "PRECISA_CPU=1"
  if "!PRECISA_CPU!"=="1" (
    set "CARIMBO_IMG=%VENV%\.chat-ollama-requirements-imagem-cpu.txt"
    set "INSTALAR_IMG=0"
    if "%ATUALIZAR%"=="1" set "INSTALAR_IMG=1"
    fc /b "requirements-imagem-cpu.txt" "!CARIMBO_IMG!" >nul 2>nul || set "INSTALAR_IMG=1"
    if "!INSTALAR_IMG!"=="1" (
      echo   Instalando o gerador na CPU ^(torch + diffusers, ~1 GB; so na primeira vez^)...
      "%VPY%" -c "import torch" >nul 2>nul || "%VPY%" -m pip install torch
      "%VPY%" -m pip install -r requirements-imagem-cpu.txt
      if errorlevel 1 ( echo   Nao consegui instalar o gerador na CPU. O chat funciona sem ele. ) else ( copy /y "requirements-imagem-cpu.txt" "!CARIMBO_IMG!" >nul )
    )
  )
)

echo ^> Iniciando o servidor (feche esta janela ou Ctrl+C para parar)
start "" "http://localhost:%PORTA%/chat-ollama.html"
"%VPY%" chat-ollama-servidor.py %ARGS%
pause
