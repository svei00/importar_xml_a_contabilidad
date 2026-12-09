@echo off
REM Trabajar siempre en la carpeta de este archivo (si se abre como administrador,
REM Windows arranca en System32 y no encontraria venv ni main.py).
cd /d "%~dp0"
echo Iniciando Procesador SAT a ContpaqI...

REM Revisar si Python esta instalado
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo Error: Python no esta instalado o no esta en el PATH.
    pause
    exit /b
)

REM Crear entorno virtual e instalar librerias SOLO la primera vez.
REM Uso normal: ImportarXML.vbs (sin consola). Este .bat queda para depurar
REM con la consola visible; ya no reinstala en cada arranque.
if not exist "venv\" (
    echo Creando entorno virtual...
    python -m venv venv
    call venv\Scripts\activate
    echo Instalando librerias de requirements.txt...
    pip install -r requirements.txt
) else (
    call venv\Scripts\activate
)

echo Ejecutando la aplicacion...
python main.py

pause