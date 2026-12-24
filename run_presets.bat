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

set "DEPTH_CACHE=%OUT_DIR%\01_contour_auto_depth.png"

echo [1/10] contour - auto step ^(also saves reusable depth map^)
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\01_contour_auto.svg" --style contour --step auto --save-maps
if errorlevel 1 goto :fail

echo [2/10] contour - dense step 5, stronger depth relief
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\02_contour_dense.svg" --style contour --step 5 --depth-weight 0.72 --depth-map "%DEPTH_CACHE%"
if errorlevel 1 goto :fail

echo [3/10] spiral - auto step
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\03_spiral_auto.svg" --style spiral --step auto --depth-map "%DEPTH_CACHE%"
if errorlevel 1 goto :fail

echo [4/10] spiral - dramatic depth warp
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\04_spiral_warp.svg" --style spiral --step 6 --depth-warp 3.5 --gamma 1.15 --depth-map "%DEPTH_CACHE%"
if errorlevel 1 goto :fail

echo [5/10] engraving - auto step ^(soft highlights + double crosshatch^)
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\05_engraving_auto.svg" --style engraving --step auto --depth-map "%DEPTH_CACHE%"
if errorlevel 1 goto :fail

echo [6/10] engraving - fine hairline skin + classic 50 deg angle
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\06_engraving_classic.svg" --style engraving --step 2.2 --cross-angle 50 --hairline-ratio 0.05 --depth-map "%DEPTH_CACHE%"
if errorlevel 1 goto :fail

echo [7/10] engraving - dense triple hatch
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\07_engraving_triple.svg" --style engraving --step 2.8 --cross-angle 44 --triple-hatch --depth-map "%DEPTH_CACHE%"
if errorlevel 1 goto :fail

echo [8/10] plotter - auto step ^(ETF dashes + solid contours^)
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\08_plotter_auto.svg" --style plotter --step auto --depth-map "%DEPTH_CACHE%"
if errorlevel 1 goto :fail

echo [9/10] plotter - dense fine pen
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\09_plotter_dense.svg" --style plotter --step 4.5 --pen-width 1.0 --dash-cycle 1.8 --depth-map "%DEPTH_CACHE%"
if errorlevel 1 goto :fail

echo [10/10] plotter - A4 print scale ^(mm^)
"%PY%" "%SCRIPT_DIR%hatch_svg.py" "%INPUT_IMG%" "%OUT_DIR%\10_plotter_a4_mm.svg" --style plotter --step 5.5 --width-mm 210 --pen-width-mm 0.25 --depth-map "%DEPTH_CACHE%"
if errorlevel 1 goto :fail

echo.
echo [DONE] All 10 SVG presets saved to: "%OUT_DIR%"
pause
exit /b 0

:fail
echo.
echo [ERROR] Script exited with an error. Check output above.
pause
exit /b 1
