@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
set "PYTHONUTF8=1"

set "SCRIPT_DIR=%~dp0"
set "DOCS_DIR=%SCRIPT_DIR%docs"
set "OUT_DIR=%SCRIPT_DIR%output"

set "PY=python"
if exist "%SCRIPT_DIR%venv\Scripts\python.exe" set "PY=%SCRIPT_DIR%venv\Scripts\python.exe"
if exist "%SCRIPT_DIR%.venv\Scripts\python.exe" set "PY=%SCRIPT_DIR%.venv\Scripts\python.exe"

if not exist "%DOCS_DIR%" (
  echo [ERROR] Folder "docs" not found next to script: "%DOCS_DIR%"
  echo Create folder "docs" and place a test image ^(jpg/jpeg/png/webp^) inside it.
  pause
  exit /b 1
)

set "INPUT_IMG="
for %%F in ("%DOCS_DIR%\*.jpg" "%DOCS_DIR%\*.jpeg" "%DOCS_DIR%\*.png" "%DOCS_DIR%\*.webp") do (
  if not defined INPUT_IMG if exist "%%~fF" set "INPUT_IMG=%%~fF"
)

if not defined INPUT_IMG (
  echo [ERROR] No test image found in "%DOCS_DIR%".
  echo Put any JPG, JPEG, PNG or WebP image into the "docs" folder and run again.
  pause
  exit /b 1
)

if not exist "%OUT_DIR%" mkdir "%OUT_DIR%"

echo.
echo Using Python : "%PY%"
echo Test image   : "%INPUT_IMG%"
echo Output folder: "%OUT_DIR%"
echo.

echo [1/17] contour - auto step ^(populates cache + saves debug maps^)
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\01_contour_auto.svg" --style contour --step auto --save-maps
if errorlevel 1 goto :fail

echo [2/17] contour - dense step 5, stronger depth relief
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\02_contour_dense.svg" --style contour --step 5 --depth-weight 0.72
if errorlevel 1 goto :fail

echo [3/17] spiral - auto step
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\03_spiral_auto.svg" --style spiral --step auto
if errorlevel 1 goto :fail

echo [4/17] spiral - dramatic depth warp
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\04_spiral_warp.svg" --style spiral --step 6 --depth-warp 3.5 --gamma 1.15
if errorlevel 1 goto :fail

echo [5/17] engraving - auto step ^(continuous lines, double crosshatch^)
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\05_engraving_auto.svg" --style engraving --step auto
if errorlevel 1 goto :fail

echo [6/17] engraving - fine hairline skin + classic 50 deg angle
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\06_engraving_classic.svg" --style engraving --step 2.2 --cross-angle 50 --hairline-ratio 0.05
if errorlevel 1 goto :fail

echo [7/17] engraving - dense triple hatch
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\07_engraving_triple.svg" --style engraving --step 2.8 --cross-angle 44 --triple-hatch
if errorlevel 1 goto :fail

echo [8/17] engraving - optional sharp-bend breaks ^(--break-angle 45^)
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\08_engraving_break45.svg" --style engraving --step 2.4 --break-angle 45
if errorlevel 1 goto :fail

echo [9/17] plotter - auto step ^(ETF dashes + major contours^)
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\09_plotter_auto.svg" --style plotter --step auto
if errorlevel 1 goto :fail

echo [10/17] plotter - dense fine pen
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\10_plotter_dense.svg" --style plotter --step 4.5 --pen-width 1.0 --dash-cycle 1.8
if errorlevel 1 goto :fail

echo [11/17] plotter - A4 print scale ^(mm^)
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\11_plotter_a4_mm.svg" --style plotter --step 5.5 --width-mm 210 --pen-width-mm 0.25
if errorlevel 1 goto :fail

echo [12/17] color pencil - engraving crosshatch ^(24 colors^)
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\12_color_pencil_engraving.svg" --style engraving --step 2.8 --color-mode pencil --palette-size 24
if errorlevel 1 goto :fail

echo [13/17] color marker - contour ribbons ^(18 colors^)
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\13_color_marker_contour.svg" --style contour --step 5.5 --color-mode marker --palette-size 18
if errorlevel 1 goto :fail

echo [14/17] color marker - plotter strokes ^(18 colors^)
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\14_color_marker_plotter.svg" --style plotter --step 5.0 --color-mode marker --palette-size 18
if errorlevel 1 goto :fail

echo [15/17] detailed - auto step ^(clean highlights + Hessian ridges + edge-stop^)
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\15_detailed_auto.svg" --style detailed --step auto
if errorlevel 1 goto :fail

echo [16/17] detailed - crisp editorial ink ^(stronger white paper + fine ridges^)
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\16_detailed_crisp.svg" --style detailed --step 2.8 --detail-highlight-cut 0.22 --detail-ridge-strength 0.85
if errorlevel 1 goto :fail

echo [17/17] detailed - color pencil ^(24 colors^)
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\17_detailed_color_pencil.svg" --style detailed --step 3.0 --color-mode pencil --palette-size 24
if errorlevel 1 goto :fail

echo.
echo [DONE] All 17 SVG presets saved to: "%OUT_DIR%"
pause
exit /b 0

:fail
echo.
echo [ERROR] Script exited with an error. Check output above.
pause
exit /b 1
