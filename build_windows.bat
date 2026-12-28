@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================================
echo  MEB Fatih Agi Uyumlu YouTube Indirici v2.2.1 - EXE Derleyici
echo ============================================================

if exist ".venv\Scripts\python.exe" goto install_dev

echo [*] Sanal ortam olusturuluyor...
where py >nul 2>&1
if not errorlevel 1 (
    py -3 -m venv .venv
) else (
    python -m venv .venv
)
if errorlevel 1 goto python_missing

:install_dev
echo [*] Gelistirme bagimliliklari ve PyInstaller kuruluyor...
".venv\Scripts\python.exe" -m pip install --upgrade pip --trusted-host pypi.org --trusted-host files.pythonhosted.org
".venv\Scripts\pip.exe" install -r requirements-dev.txt --trusted-host pypi.org --trusted-host files.pythonhosted.org
if errorlevel 1 goto build_failed

echo [*] Birim ve entegrasyon testleri calistiriliyor...
set "PYTHONPATH=%~dp0src"
".venv\Scripts\python.exe" -m unittest discover -s tests -v
if errorlevel 1 goto tests_failed

echo [*] PyInstaller ile Windows EXE derleniyor...
".venv\Scripts\pyinstaller.exe" --clean --noconfirm meb_ytd.spec
if errorlevel 1 goto build_failed

echo.
for %%F in (dist\MEB-YouTube-Indirici-*.exe) do echo [OK] Derleme basarili! Cikti dosyasi: %%F
pause
goto done

:python_missing
echo [X] Python 3.10+ bulunamadi. Lutfen python.org adresinden kurun.
pause
exit /b 1

:tests_failed
echo [X] Testler basarisiz oldu! Derleme durduruldu.
pause
exit /b 1

:build_failed
echo [X] Derleme sirasinda hata olustu!
pause
exit /b 1

:done
endlocal
