@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================================
echo  MEB Fatih Agi Uyumlu YouTube Indirici v2.2.1 - Baslatiliyor
echo ============================================================

if exist ".venv\Scripts\python.exe" goto check_deps

echo [*] Sanal ortam olusturuluyor...
where py >nul 2>&1
if not errorlevel 1 (
    py -3 -m venv .venv
) else (
    python -m venv .venv
)
if errorlevel 1 goto python_missing

:check_deps
".venv\Scripts\python.exe" -c "import yt_dlp, selenium, truststore, PIL" >nul 2>&1
if not errorlevel 1 goto launch_app

echo [*] Gerekli kutuphaneler kuruluyor, lutfen bekleyin...
".venv\Scripts\python.exe" -m pip install --upgrade pip --trusted-host pypi.org --trusted-host files.pythonhosted.org
".venv\Scripts\pip.exe" install -r requirements.txt --trusted-host pypi.org --trusted-host files.pythonhosted.org
if errorlevel 1 goto install_failed

:launch_app
set "PYTHONPATH=%~dp0src"
echo [*] Uygulama baslatiliyor...
start "" ".venv\Scripts\pythonw.exe" -m meb_ytd
goto done

:python_missing
echo [X] Python 3.10+ bulunamadi. Lutfen python.org adresinden Python kurun ve "Add Python to PATH" secenegini isaretleyin.
pause
exit /b 1

:install_failed
echo [X] Kutuphaneler kurulurken hata olustu. Internet veya MEB ag baglantinizi kontrol edip tekrar deneyin.
pause
exit /b 1

:done
endlocal
