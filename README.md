# img2hatch-svg

Инструмент командной строки на Python для конвертации растровых изображений в векторную графику SVG с перекрёстной штриховкой (*crosshatch*).

Скрипт пакетного запуска [run_presets.bat](https://www.google.com/search?q=run_presets.bat) автоматически берёт первое найденное изображение (`.jpg`, `.jpeg`, `.png` или `.webp`) из папки `docs/`, выполняет 14 пресетов генерации с помощью `hatch_svg.py` и сохраняет результаты в папку [output/](https://www.google.com/search?q=output%2F). На первом шаге (`--save-maps`) заполняется кэш и сохраняются отладочные карты глубины `output/01_contour_auto_depth.png` и тона `output/01_contour_auto_tone.png`.

## Результаты генерации

### 1. Contour — auto step

Автоматический шаг штриховки с заполнением кэша и сохранением отладочных карт (`--save-maps`).

**Команда CLI:**

```bash
python hatch_svg.py docs/image1.png output/01_contour_auto.svg --style contour --step auto --save-maps
```

<p align="center"> <img src="./docs/image1.png" alt="docs/image1.png" width="480"> </p>

<p align="center"> <img src="./output/01_contour_auto.svg" alt="output/01_contour_auto.svg" width="480"> </p>

**Сохранённые карты (`--save-maps`):**

| Карта глубины (`output/01_contour_auto_depth.png`) | Карта тона (`output/01_contour_auto_tone.png`) |
| --- | --- |
|  |  |

### 2. Contour — dense step 5, stronger depth relief

Плотный контурный шаг `5` и усиленный рельеф глубины (`--depth-weight 0.72`).

**Команда CLI:**

```bash
python hatch_svg.py docs/image1.png output/02_contour_dense.svg --style contour --step 5 --depth-weight 0.72
```

<p align="center"> <img src="./output/02_contour_dense.svg" alt="output/02_contour_dense.svg" width="480"> </p>

### 3. Spiral — auto step

Спиральная штриховка с автоматическим выбором шага.

**Команда CLI:**

```bash
python hatch_svg.py docs/image1.png output/03_spiral_auto.svg --style spiral --step auto
```

<p align="center"> <img src="./output/03_spiral_auto.svg" alt="output/03_spiral_auto.svg" width="480"> </p>

### 4. Spiral — dramatic depth warp

Выраженное искажение спирали по карте глубины (`--depth-warp 3.5`) и коррекция гаммы (`--gamma 1.15`).

**Команда CLI:**

```bash
python hatch_svg.py docs/image1.png output/04_spiral_warp.svg --style spiral --step 6 --depth-warp 3.5 --gamma 1.15
```

<p align="center"> <img src="./output/04_spiral_warp.svg" alt="output/04_spiral_warp.svg" width="480"> </p>

### 5. Engraving — auto step

Гравюрная штриховка: непрерывные линии и двойная перекрёстная штриховка при автоматическом шаге.

**Команда CLI:**

```bash
python hatch_svg.py docs/image1.png output/05_engraving_auto.svg --style engraving --step auto
```

<p align="center"> <img src="./output/05_engraving_auto.svg" alt="output/05_engraving_auto.svg" width="480"> </p>

### 6. Engraving — fine hairline skin + classic 50 deg angle

Тонкие линии (`--hairline-ratio 0.05`), малый шаг (`--step 2.2`) и классический угол перекрёстной штриховки `50°`.

**Команда CLI:**

```bash
python hatch_svg.py docs/image1.png output/06_engraving_classic.svg --style engraving --step 2.2 --cross-angle 50 --hairline-ratio 0.05
```

<p align="center"> <img src="./output/06_engraving_classic.svg" alt="output/06_engraving_classic.svg" width="480"> </p>

### 7. Engraving — dense triple hatch

Плотная тройная штриховка (`--triple-hatch`) с шагом `2.8` и углом `44°`.

**Команда CLI:**

```bash
python hatch_svg.py docs/image1.png output/07_engraving_triple.svg --style engraving --step 2.8 --cross-angle 44 --triple-hatch
```

<p align="center"> <img src="./output/07_engraving_triple.svg" alt="output/07_engraving_triple.svg" width="480"> </p>

### 8. Engraving — optional sharp-bend breaks

Гравюрная штриховка с разрывами линий на резких изгибах (`--break-angle 45`) и шагом `2.4`.

**Команда CLI:**

```bash
python hatch_svg.py docs/image1.png output/08_engraving_break45.svg --style engraving --step 2.4 --break-angle 45
```

<p align="center"> <img src="./output/08_engraving_break45.svg" alt="output/08_engraving_break45.svg" width="480"> </p>

### 9. Plotter — auto step

Стиль для перьевого плоттера: штрихи по полю направлений (ETF) и основные контуры с автоматическим шагом.

**Команда CLI:**

```bash
python hatch_svg.py docs/image1.png output/09_plotter_auto.svg --style plotter --step auto
```

<p align="center"> <img src="./output/09_plotter_auto.svg" alt="output/09_plotter_auto.svg" width="480"> </p>

### 10. Plotter — dense fine pen

Плотный вариант для тонкого пера с шагом `4.5`, толщиной `1.0` и циклом штриха `1.8`.

**Команда CLI:**

```bash
python hatch_svg.py docs/image1.png output/10_plotter_dense.svg --style plotter --step 4.5 --pen-width 1.0 --dash-cycle 1.8
```

<p align="center"> <img src="./output/10_plotter_dense.svg" alt="output/10_plotter_dense.svg" width="480"> </p>

### 11. Plotter — A4 print scale (mm)

Масштаб для печати на листе A4 с указанием размеров в миллиметрах: ширина `210` мм и толщина пера `0.25` мм.

**Команда CLI:**

```bash
python hatch_svg.py docs/image1.png output/11_plotter_a4_mm.svg --style plotter --step 5.5 --width-mm 210 --pen-width-mm 0.25
```

<p align="center"> <img src="./output/11_plotter_a4_mm.svg" alt="output/11_plotter_a4_mm.svg" width="480"> </p>

### 12. Color pencil — engraving crosshatch (24 colors)

Цветная гравюрная перекрёстная штриховка в режиме карандаша (`--color-mode pencil`, палитра `24` цвета) с шагом `2.8`.

**Команда CLI:**

```bash
python hatch_svg.py docs/image1.png output/12_color_pencil_engraving.svg --style engraving --step 2.8 --color-mode pencil --palette-size 24
```

<p align="center"> <img src="./output/12_color_pencil_engraving.svg" alt="output/12_color_pencil_engraving.svg" width="480"> </p>

### 13. Color marker — contour ribbons (18 colors)

Цветная контурная штриховка лентами в режиме маркера (`--color-mode marker`, палитра `18` цветов) с шагом `5.5`.

**Команда CLI:**

```bash
python hatch_svg.py docs/image1.png output/13_color_marker_contour.svg --style contour --step 5.5 --color-mode marker --palette-size 18
```

<p align="center"> <img src="./output/13_color_marker_contour.svg" alt="output/13_color_marker_contour.svg" width="480"> </p>

### 14. Color marker — plotter strokes (18 colors)

Цветной стиль для перьевого плоттера в режиме маркера (`--color-mode marker`, палитра `18` цветов) с шагом `5.0`.

**Команда CLI:**

```bash
python hatch_svg.py docs/image1.png output/14_color_marker_plotter.svg --style plotter --step 5.0 --color-mode marker --palette-size 18
```

<p align="center"> <img src="./output/14_color_marker_plotter.svg" alt="output/14_color_marker_plotter.svg" width="480"> </p>

### 14. Color marker — plotter strokes (18 colors)

Цветной стиль для перьевого плоттера в режиме маркера (`--color-mode marker`, палитра `18` цветов) с шагом `5.0`.

**Команда CLI:**

```bash
python hatch_svg.py docs/image1.png output/14_color_marker_plotter.svg --style plotter --step 5.0 --color-mode marker --palette-size 18
```

<p align="center"> <img src="./output/14_color_marker_plotter.svg" alt="output/14_color_marker_plotter.svg" width="480"> </p>

### 15. Процедурный режим --style detailed.

* Чистые светлые участки: яркие участки ниже порога --detail-highlight-cut (по умолчанию 0.16) остаются чистой бумагой без фоновой штриховки.
* Адаптивный шаг и стоп-границы: гладкие формы штрихуются более редкими длинными дугами (layer-1-form), зоны с высокой детализацией получают отдельный плотный проход (layer-1b-fine-detail), перекрёстные тени ложатся в полутенях и глубоких тенях (layer-2-cross, layer-3-deep-cross), а линии останавливаются на сильных границах.
* Отдельные кривые по хребтам и бороздам (Hessian): поверх штриховки строятся самостоятельные сужающиеся дуги для морщин, ресниц, прядей, травинок и шерсти (layer-4-valleys), а в монохроме — также светлые пряди поверх тёмных теней (layer-5-light-ridges, отключается через --no-light-ridges). Чувствительность регулируется параметром --detail-ridge-strength.

**Команда CLI:**

```bash
python hatch_svg.py docs/image1.png output/15_detailed_auto.svg  --style detailed --step auto
```

<p align="center"> <img src="./output/15_detailed_auto.svg" alt="output/15_detailed_auto.svg" width="480"> </p>

**Команда CLI:**

```bash
python hatch_svg.py docs/image1.png output/16_detailed_crisp.svg --style detailed --step 2.8 --detail-highlight-cut 0.22 --detail-ridge-strength 0.85
```

<p align="center"> <img src="./output/16_detailed_crisp.svg" alt="output/16_detailed_crisp.svg" width="480"> </p>

**Команда CLI:**

```bash
python hatch_svg.py docs/image1.png docs/17_detailed_color_pencil.svg --style detailed --step 3.0 --color-mode pencil --palette-size 24
```

<p align="center"> <img src="./output/17_detailed_color_pencil.svg" alt="output/17_detailed_color_pencil.svg" width="480"> </p>

## Лицензия

Проект распространяется под лицензией [GNU General Public License v3+](https://www.google.com/search?q=LICENSE).

---

## Support / Поддержать проект

**USDT (TRC-20):**

```text
TG7fET9fATyShXwY9So7EBYbzN7htwf5nz
```

**TON / USDT (TON):**

```text
UQB550MBpr2IXxBz9seAm7N9kLqOiFGOJWIx4AqB7C3p-MkE
```

**Bitcoin (BTC):**

```text
bc1pqr3ds2yrt2z7z94q5js3sat6q5cf3uzlelsz2fkkqyuhlxr7us0smvf0ch