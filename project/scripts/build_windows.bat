@echo off
setlocal

set ROOT_DIR=%~dp0..
cd /d %ROOT_DIR%

if not exist .venv (
  py -3.11 -m venv .venv
)

call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt

pyinstaller --noconsole --clean --name BrokerPdfExtractor --add-data "README.md;." src/app_gui.py

if not exist dist\BrokerPdfExtractor mkdir dist\BrokerPdfExtractor
copy /Y README_QUICKSTART.md dist\BrokerPdfExtractor\README_QUICKSTART.md >nul
if not exist dist\BrokerPdfExtractor\out mkdir dist\BrokerPdfExtractor\out

echo Build completo: dist\BrokerPdfExtractor
endlocal
