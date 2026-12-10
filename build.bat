@echo off

cd /d "%~dp0"

if not exist venv (
    python -m venv venv
)

call venv\Scripts\activate

python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller

echo.
echo === Limpando build/dist anteriores (com retentativa p/ locks do OneDrive) ===
powershell -NoProfile -ExecutionPolicy Bypass -File clean_build.ps1

echo.
echo === Gerando executavel com PyInstaller ===
pyinstaller SmithPy.spec
if errorlevel 1 (
    echo ERRO: PyInstaller falhou.
    echo Se o erro for de acesso negado numa pasta build\..., o OneDrive provavelmente
    echo esta sincronizando esses arquivos. Pause a sincronizacao do OneDrive pelo
    echo icone na bandeja - opcao Pausar sincronizacao - e rode build.bat novamente,
    echo ou mova este projeto para fora de uma pasta sincronizada pelo OneDrive.
    pause
    exit /b 1
)

echo.
echo === Gerando instalador com Inno Setup ===
set INNO=
if exist "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" set INNO="C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if exist "C:\Program Files\Inno Setup 6\ISCC.exe"       set INNO="C:\Program Files\Inno Setup 6\ISCC.exe"
if exist "C:\Program Files (x86)\Inno Setup 7\ISCC.exe" set INNO="C:\Program Files (x86)\Inno Setup 7\ISCC.exe"
if exist "C:\Program Files\Inno Setup 7\ISCC.exe"       set INNO="C:\Program Files\Inno Setup 7\ISCC.exe"

if defined INNO (
    %INNO% installer.iss
    echo.
    echo Instalador gerado em: installer_output\SmithPy_Setup.exe
) else (
    echo Inno Setup nao encontrado. Pulando geracao do instalador.
    echo Para gerar o instalador, instale o Inno Setup em:
    echo https://jrsoftware.org/isdl.php
)

echo.
echo Concluido.
pause
