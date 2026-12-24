# img2hatch-svg

Инструмент командной строки на Python для конвертации растровых изображений в векторную графику SVG с перекрёстной штриховкой (*crosshatch*).

Скрипт пакетного запуска [run_presets.bat](https://www.google.com/search?q=run_presets.bat) автоматически берёт первое найденное изображение (`.jpg`, `.jpeg`, `.png` или `.webp`) из папки `docs/`, выполняет 10 пресетов генерации с помощью `hatch_svg.py` и сохраняет результаты в папку [output/](https://www.google.com/search?q=output%2F). На первом шаге (`--save-maps`) создаются карта глубины `output/01_contour_auto_depth.png` и карта тона `output/01_contour_auto_tone.png`; карта глубины затем переиспользуется остальными пресетами через флаг `--depth-map`.

## Результаты генерации

### 1. Contour — auto step

Автоматический шаг штриховки с сохранением переиспользуемых карт глубины и тона (`--save-maps`).

**Команда CLI:**

```bash
python hatch_svg.py <input_image> output/01_contour_auto.svg --style contour --step auto --save-maps
```

**Результат:** [output/01_contour_auto.svg](https://www.google.com/search?q=output%2F01_contour_auto.svg)

**Сохранённые карты (`--save-maps`):**

| Карта глубины (`output/01_contour_auto_depth.png`) | Карта тона (`output/01_contour_auto_tone.png`) |
| --- | --- |
|  |  |

### 2. Contour — dense step 5, stronger depth relief

Плотный контурный шаг `5` и усиленный рельеф глубины (`--depth-weight 0.72`).

**Команда CLI:**

```bash
python hatch_svg.py <input_image> output/02_contour_dense.svg --style contour --step 5 --depth-weight 0.72 --depth-map output/01_contour_auto_depth.png
```

**Результат:** [output/02_contour_dense.svg](https://www.google.com/search?q=output%2F02_contour_dense.svg)

### 3. Spiral — auto step

Спиральная штриховка с автоматическим выбором шага.

**Команда CLI:**

```bash
python hatch_svg.py <input_image> output/03_spiral_auto.svg --style spiral --step auto --depth-map output/01_contour_auto_depth.png
```

**Результат:** [output/03_spiral_auto.svg](https://www.google.com/search?q=output%2F03_spiral_auto.svg)

### 4. Spiral — dramatic depth warp

Выраженное искажение спирали по карте глубины (`--depth-warp 3.5`) и коррекция гаммы (`--gamma 1.15`).

**Команда CLI:**

```bash
python hatch_svg.py <input_image> output/04_spiral_warp.svg --style spiral --step 6 --depth-warp 3.5 --gamma 1.15 --depth-map output/01_contour_auto_depth.png
```

**Результат:** [output/04_spiral_warp.svg](https://www.google.com/search?q=output%2F04_spiral_warp.svg)

### 5. Engraving — auto step

Гравюрная штриховка с мягкими светами и двойной перекрёстной штриховкой при автоматическом шаге.

**Команда CLI:**

```bash
python hatch_svg.py <input_image> output/05_engraving_auto.svg --style engraving --step auto --depth-map output/01_contour_auto_depth.png
```

**Результат:** [output/05_engraving_auto.svg](https://www.google.com/search?q=output%2F05_engraving_auto.svg)

### 6. Engraving — fine hairline skin + classic 50 deg angle

Тонкие линии (`--hairline-ratio 0.05`), малый шаг (`--step 2.2`) и классический угол перекрёстной штриховки `50°`.

**Команда CLI:**

```bash
python hatch_svg.py <input_image> output/06_engraving_classic.svg --style engraving --step 2.2 --cross-angle 50 --hairline-ratio 0.05 --depth-map output/01_contour_auto_depth.png
```

**Результат:** [output/06_engraving_classic.svg](https://www.google.com/search?q=output%2F06_engraving_classic.svg)

### 7. Engraving — dense triple hatch

Плотная тройная штриховка (`--triple-hatch`) с шагом `2.8` и углом `44°`.

**Команда CLI:**

```bash
python hatch_svg.py <input_image> output/07_engraving_triple.svg --style engraving --step 2.8 --cross-angle 44 --triple-hatch --depth-map output/01_contour_auto_depth.png
```

**Результат:** [output/07_engraving_triple.svg](https://www.google.com/search?q=output%2F07_engraving_triple.svg)

### 8. Plotter — auto step

Стиль для перьевого плоттера: штрихи по полю направлений (ETF) и сплошные контуры с автоматическим шагом.

**Команда CLI:**

```bash
python hatch_svg.py <input_image> output/08_plotter_auto.svg --style plotter --step auto --depth-map output/01_contour_auto_depth.png
```

**Результат:** [output/08_plotter_auto.svg](https://www.google.com/search?q=output%2F08_plotter_auto.svg)

### 9. Plotter — dense fine pen

Плотный вариант для тонкого пера с шагом `4.5`, толщиной `1.0` и циклом штриха `1.8`.

**Команда CLI:**

```bash
python hatch_svg.py <input_image> output/09_plotter_dense.svg --style plotter --step 4.5 --pen-width 1.0 --dash-cycle 1.8 --depth-map output/01_contour_auto_depth.png
```

**Результат:** [output/09_plotter_dense.svg](https://www.google.com/search?q=output%2F09_plotter_dense.svg)

### 10. Plotter — A4 print scale (mm)

Масштаб для печати на листе A4 с указанием размеров в миллиметрах: ширина `210` мм и толщина пера `0.25` мм.

**Команда CLI:**

```bash
python hatch_svg.py <input_image> output/10_plotter_a4_mm.svg --style plotter --step 5.5 --width-mm 210 --pen-width-mm 0.25 --depth-map output/01_contour_auto_depth.png
```

**Результат:** [output/10_plotter_a4_mm.svg](https://www.google.com/search?q=output%2F10_plotter_a4_mm.svg)

## Лицензия

Проект распространяется под лицензией [GNU General Public License v3+](https://www.google.com/search?q=LICENSE).
