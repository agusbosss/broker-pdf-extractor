# Broker PDF Extractor (MVP)

App Windows (GUI) para demo que extrae informacion desde PDF de broker (template fijo), por ahora con soporte para Balanz.

## Stack

- Python 3.11+
- GUI: PySide6
- Extraccion: pdfplumber
- Datos/Excel: pandas + openpyxl
- Build: pyinstaller

## Estructura

- `src/balanz_extractor.py`: parser Balanz reusable
- `src/app_gui.py`: GUI principal
- `src/utils_paths.py`: paths de app/salida/fallback
- `scripts/build_windows.bat`: build one-folder con PyInstaller
- `README_QUICKSTART.md`: instrucciones para usuario final del EXE
- `samples/`: PDFs de ejemplo para pruebas manuales

## Ejecutar en desarrollo

```bash
python -m venv .venv
# PowerShell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python src/app_gui.py
```

## Flujo de uso (GUI)

1. Elegir broker (`Balanz`).
2. Arrastrar y soltar PDF en la zona de drop o usar `Seleccionar PDF...`.
3. Click en `Procesar`.
4. Click en `Abrir archivo` para abrir el `.xlsx` generado.

## Reglas de input

- Solo acepta archivos `.pdf`.
- Si el PDF no tiene texto extraible: `El archivo no se reconoce como resumen de cuenta`.
- Si el template no matchea: `El archivo no se reconoce como resumen de cuenta`.

## Salida

- Formato: `.xlsx`
- Hojas: `positions` y `summary`
- Nombre sugerido: `balanz_extract_{report_date}_{comitente}.xlsx`
- Si faltan datos: `balanz_extract_{YYYYMMDD_HHMMSS}.xlsx`
- Path: misma carpeta del `.exe`
- Fallback por permisos: `Documents\BrokerPdfExtractor`

## Logs

- Archivo: `out/log.txt` en el directorio de salida activo.
- Incluye: PDF path, broker, cantidad de posiciones, warnings y excepciones.

## Build Windows (one-folder)

```bat
scripts\build_windows.bat
```

Salida esperada:
- `dist\BrokerPdfExtractor\BrokerPdfExtractor.exe`
- `dist\BrokerPdfExtractor\README_QUICKSTART.md`
- `dist\BrokerPdfExtractor\out\`
