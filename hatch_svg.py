#!/usr/bin/env python3
"""
Vector engraving, hatching & colored pencil/marker SVG generator.

Unified line-spacing parameter across all styles: --step (alias --spacing).
Supports pixel values (e.g. --step 5.5) or automatic selection (--step auto).

SVG coordinates default to pixels (1 SVG unit = 1 px).
Pass --width-mm 210 to export in millimeters for print/plotter workflows.

Styles (--style):
  1. contour    — Radially monotonic depth isolines (variable-width filled ribbons).
  2. spiral     — Continuous depth-warped Archimedean spiral with bounded turn gaps.
  3. engraving  — Classical acute-angle double/triple cross-hatching (continuous by default;
                  pass --break-angle to split sharp bends).
  4. plotter    — Fixed stroke width ETF hatching with dashing, deep shadow accents,
                  and selective major contours.

Color modes (--color-mode):
  - mono    — Classic monochrome SVG (default).
  - pencil  — Layered colored pencil strokes with quantized palette and soft opacity.
  - marker  — Broad overlapping alcohol-marker strokes painted light-to-dark.

CLI help defaults to English and switches to Russian automatically on ru locales
(or explicitly via --lang en / --lang ru).
"""

from __future__ import annotations

import argparse
from collections import deque
import ctypes
import hashlib
import json
import locale
import math
import os
import pickle
import random
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
from xml.sax.saxutils import quoteattr

import numpy as np
from PIL import Image, ImageChops, ImageColor, ImageDraw
from scipy.ndimage import convolve, gaussian_filter, gaussian_filter1d, map_coordinates, maximum_filter

Point = Tuple[float, float]
Polyline = List[Point]
RibbonGeom = Tuple[Polyline, List[float], bool]


def detect_cli_lang(requested: str = "auto") -> str:
    req = str(requested or "auto").strip().lower()
    if req in ("en", "ru"):
        return req
    for key in ("HATCH_LANG", "LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        val = os.environ.get(key, "").strip().lower()
        if val.startswith("ru"):
            return "ru"
    if os.name == "nt":
        try:
            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()  # type: ignore[attr-defined]
            if (int(lang_id) & 0x3FF) == 0x19:
                return "ru"
        except Exception:
            pass
    try:
        loc_info = locale.getlocale()
        if loc_info and loc_info[0] and str(loc_info[0]).lower().startswith("ru"):
            return "ru"
    except Exception:
        pass
    return "en"


def _tr(lang: str, en_text: str, ru_text: str) -> str:
    return ru_text if lang == "ru" else en_text


class _HelpFormatter(argparse.RawDescriptionHelpFormatter):
    def __init__(self, prog: str) -> None:
        super().__init__(prog, max_help_position=34, width=98)


def parse_args() -> argparse.Namespace:
    # Pre-parse --lang so --help / -h prints in the selected/detected language immediately
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--lang", type=str, default="auto", choices=["auto", "en", "ru"])
    pre_ns, _ = pre.parse_known_args()
    lang = detect_cli_lang(pre_ns.lang)

    def t(en_s: str, ru_s: str) -> str:
        return _tr(lang, en_s, ru_s)

    description = t(
        """Vector engraving, hatching & colored pencil/marker SVG generator from a photo.

Estimates monocular depth with a single neural model (no second normal model),
computes a structure tensor flow (ETF) / depth-normal field, and exports a clean
layered SVG with uniform line density.

Coordinates default to pixels (1 SVG unit = 1 px).
Pass --width-mm to export physical millimeter dimensions for print or plotters.

Styles (--style):
  contour    Radially monotonic depth isolines (<path fill> ribbons).
             Eliminates empty oval islands and stretched white slope gaps.
  spiral     Continuous depth-warped spiral (<path fill> ribbons) with bounded
             turn gaps and non-crossing ring-buffer guard.
  engraving  Classical acute-angle double/triple cross-hatching (<path fill>).
             Continuous ribbons by default; optional --break-angle splits kinks.
  plotter    Fixed stroke width (<path stroke>), ETF dashed shading, tight shadow
             cross-hatching in eyes/lashes/brows, and selective major contours.
  detailed   Procedural pen-and-ink etching: pure white highlights, adaptive
             macro/fine spacing, edge-stopping boundaries, and dedicated
             multi-scale Hessian ridge/valley curves (wrinkles, hair, grass, fur).

Color modes (--color-mode):
  mono       Classic monochrome output (default).
  pencil     Soft layered colored pencil strokes with palette quantization.
  marker     Broad overlapping alcohol-marker strokes layered light-to-dark.
""",
        """Генератор векторной гравюры, штриховки и цветного рисунка (карандаш/маркер) в SVG.

Скрипт оценивает карту глубины одной нейросетью (без второй модели нормалей),
строит градиентное поле/структурный тензор изображения (ETF) и создаёт готовый
многослойный SVG с равномерной частотой заполнения.

Координаты по умолчанию задаются в пикселях (1 ед. SVG = 1 px).
Чтобы получить физический масштаб в миллиметрах (печать/плоттер), укажите --width-mm.

Режимы (--style):
  contour    Радиально-монотонные изолинии глубины (ленты <path fill>).
             Без «островков» и пустых белых пятен на склонах.
  spiral     Непрерывная спираль с рельефной деформацией (ленты <path fill>).
             Двустороннее ограничение зазора между витками без пересечений.
  engraving  Классическая двойная/тройная гравюра (ленты <path fill>).
             Цельные линии по умолчанию; опциональный --break-angle режет заломы.
  plotter    Фиксированная толщина линии (<path stroke>), ETF + штрих-пунктир,
             перекрёстные акценты в глубоких тенях и крупные контуры.
  detailed   Процедурный рисунок пером: чистые света (бумага), адаптивный шаг,
             стоп-границы и отдельные кривые по хребтам/бороздам (морщины,
             пряди волос, травинки, шерсть) поверх штриховки.

Цветовые режимы (--color-mode):
  mono       Классический монохромный SVG (по умолчанию).
  pencil     Слоистый цветной карандаш с квантованной палитрой и мягкой прозрачностью.
  marker     Широкие перекрывающиеся мазки спиртового маркера (от светлых к тёмным).
""",
    )

    epilog = t(
        """Examples:
  1) Auto step + save depth map for fast re-runs:
     python hatch_svg.py photo.jpg out.svg --style contour --step auto --save-maps

  2) Automatic cache reuses depth, fields, isolines & streamlines by image hash:
     python hatch_svg.py photo.jpg out_dense.svg --style contour --step 4.8
     python hatch_svg.py photo.jpg spiral.svg --style spiral --step 5.5 --depth-warp 3.0
     (override with --depth-map FILE, disable with --no-cache, wipe with --clear-cache)

  3) Classical engraving (continuous by default, or opt-in sharp-bend break):
     python hatch_svg.py photo.jpg eng.svg --style engraving --step auto
     python hatch_svg.py photo.jpg eng_brk.svg --style engraving --step 2.4 --break-angle 45

  4) Colored pencil & alcohol marker output:
     python hatch_svg.py photo.jpg pencil.svg --style engraving --step 2.8 --color-mode pencil --palette-size 24
     python hatch_svg.py photo.jpg marker.svg --style contour --step 5.5 --color-mode marker --palette-size 18
     python hatch_svg.py photo.jpg marker_pen.svg --style plotter --step 5.0 --color-mode marker

  5) Plotter / fineliner A4 export (mm):
     python hatch_svg.py photo.jpg pen.svg --style plotter --step 5.0 --width-mm 210 --pen-width-mm 0.25

  6) Switch to lighter Intel DPT model / force help language:
     python hatch_svg.py photo.jpg out.svg --model Intel/dpt-swinv2-tiny-256 --device auto
     python hatch_svg.py --lang ru --help

Tip on --step (alias --spacing, in pixels at ~1024 px side):
  • contour / spiral: 4.5–7.0 px
  • engraving:        2.0–3.5 px
  • plotter:          4.0–6.0 px
""",
        """Примеры запуска:
  1) Автоматический шаг + сохранение карты глубины для быстрых повторов:
     python hatch_svg.py photo.jpg out.svg --style contour --step auto --save-maps

  2) Автокэш переиспользует глубину, поля, изолинии и линии по хэшу фото:
     python hatch_svg.py photo.jpg out_dense.svg --style contour --step 4.8
     python hatch_svg.py photo.jpg spiral.svg --style spiral --step 5.5 --depth-warp 3.0
     (ручная карта: --depth-map FILE, без кэша: --no-cache, очистка: --clear-cache)

  3) Классическая гравюра (цельные линии по умолчанию или опциональный разрыв изгиба):
     python hatch_svg.py photo.jpg eng.svg --style engraving --step auto
     python hatch_svg.py photo.jpg eng_brk.svg --style engraving --step 2.4 --break-angle 45

  4) Цветной карандаш и маркер:
     python hatch_svg.py photo.jpg pencil.svg --style engraving --step 2.8 --color-mode pencil --palette-size 24
     python hatch_svg.py photo.jpg marker.svg --style contour --step 5.5 --color-mode marker --palette-size 18
     python hatch_svg.py photo.jpg marker_pen.svg --style plotter --step 5.0 --color-mode marker

  5) Плоттер / перо с экспортом под A4 (в миллиметрах):
     python hatch_svg.py photo.jpg pen.svg --style plotter --step 5.0 --width-mm 210 --pen-width-mm 0.25

  6) Смена модели на Intel DPT / ручной выбор языка справки:
     python hatch_svg.py photo.jpg out.svg --model Intel/dpt-swinv2-tiny-256 --device auto
     python hatch_svg.py --lang en --help

Подсказка по --step (алиас --spacing, в пикселях при стороне ~1024 px):
  • contour / spiral: 4.5–7.0 px
  • engraving:        2.0–3.5 px
  • detailed:         2.5–3.8 px
  • plotter:          4.0–6.0 px
""",
    )

    parser = argparse.ArgumentParser(
        prog="hatch_svg.py",
        description=description,
        epilog=epilog,
        formatter_class=_HelpFormatter,
    )

    g_io = parser.add_argument_group(t("Core (input, output, mode, language)", "Основные параметры (ввод, вывод, режим, язык)"))
    g_io.add_argument("input", type=str, help=t("Input image path (JPG, PNG, WebP).", "Входное изображение (JPG, PNG, WebP)."))
    g_io.add_argument("output", type=str, help=t("Output SVG path.", "Путь для сохранения итогового SVG."))
    g_io.add_argument(
        "--style",
        type=str,
        default="contour",
        choices=["contour", "spiral", "engraving", "plotter", "detailed"],
        help=t("Generation style (default: contour).", "Режим генерации SVG (по умолчанию: contour)."),
    )
    g_io.add_argument(
        "--step",
        "--spacing",
        dest="step",
        type=str,
        default="auto",
        help=t("Base line spacing in pixels (>= 1.2) or 'auto' (default: auto).", "Базовый шаг между линиями в пикселях (>= 1.2) либо 'auto' (по умолчанию: auto)."),
    )
    g_io.add_argument(
        "--lang",
        type=str,
        default="auto",
        choices=["auto", "en", "ru"],
        help=t("CLI help & log language (default: auto — English, Russian on ru locales).", "Язык справки и логов CLI (по умолчанию: auto — английский, русский при локали ru)."),
    )

    g_color = parser.add_argument_group(t("Color mode (colored pencil & alcohol marker)", "Цветной режим (карандаш и маркер)"))
    g_color.add_argument(
        "--color-mode",
        type=str,
        default="mono",
        choices=["mono", "pencil", "marker"],
        help=t("Color rendering mode: mono, pencil, or marker (default: mono).", "Режим окраски: mono, pencil или marker (по умолчанию: mono)."),
    )
    g_color.add_argument(
        "--palette-size",
        type=int,
        default=None,
        help=t("Quantized palette size (2..64, or 0 for continuous colors; auto: 24 pencil, 18 marker).", "Размер палитры (2..64, или 0 без квантования; авто: 24 pencil, 18 marker)."),
    )
    g_color.add_argument(
        "--color-split-delta",
        type=float,
        default=None,
        help=t("RGB distance (0..1) before splitting a line into a new colored stroke (auto: 0.16 pencil, 0.13 marker).", "Порог разницы цвета RGB (0..1) для деления линии на мазки (авто: 0.16 pencil, 0.13 marker)."),
    )
    g_color.add_argument(
        "--brush-opacity",
        type=float,
        default=None,
        help=t("Stroke/ribbon opacity in color modes, 0.1..1.0 (auto: 0.68 pencil, 0.78 marker).", "Прозрачность мазков в цветном режиме, 0.1..1.0 (авто: 0.68 pencil, 0.78 marker)."),
    )
    g_color.add_argument(
        "--marker-width-mult",
        type=float,
        default=1.22,
        help=t("Width overlap multiplier for marker strokes (default: 1.22).", "Множитель толщины для перекрытия мазков маркера (по умолчанию: 1.22)."),
    )
    g_color.add_argument(
        "--color-saturation",
        type=float,
        default=None,
        help=t("Color saturation boost compensating white paper gap (auto: 1.08 pencil, 1.14 marker).", "Усиление насыщенности цвета (авто: 1.08 pencil, 1.14 marker)."),
    )
    g_color.add_argument(
        "--no-color-ink",
        action="store_true",
        help=t("Disable subtle dark ink accents in deep shadow details (pupils/lashes/nostrils).", "Отключить тонкие тёмные акценты в глубоких тенях (зрачки/ресницы/ноздри)."),
    )

    g_depth = parser.add_argument_group(t("Depth model & caching", "Модель глубины и кэширование карт"))
    g_depth.add_argument(
        "--model",
        type=str,
        default="depth-anything/Depth-Anything-V2-Small-hf",
        help=t(
            "Hugging Face depth model ID (default: depth-anything/Depth-Anything-V2-Small-hf; lighter: Intel/dpt-swinv2-tiny-256).",
            "ID модели глубины Hugging Face (по умолчанию: depth-anything/Depth-Anything-V2-Small-hf; легче: Intel/dpt-swinv2-tiny-256).",
        ),
    )
    g_depth.add_argument(
        "--depth-map",
        type=str,
        default=None,
        help=t("Path to a precomputed grayscale depth map PNG/JPG (skips neural inference).", "Путь к готовой ч/б карте глубины PNG/JPG (пропускает запуск нейросети)."),
    )
    g_depth.add_argument(
        "--invert-depth",
        action="store_true",
        help=t("Invert depth values (use if dark = near, bright = far).", "Инвертировать глубину (если чёрный = близко, белый = далеко)."),
    )
    g_depth.add_argument(
        "--save-maps",
        action="store_true",
        help=t("Save *_depth.png, *_tone.png (and *_normals.png in plotter) next to output.", "Сохранить *_depth.png, *_tone.png (и *_normals.png в plotter) рядом с SVG."),
    )
    g_depth.add_argument(
        "--device",
        type=str,
        default="auto",
        choices=["auto", "cpu", "cuda", "mps"],
        help=t("Compute device for depth estimation (default: auto).", "Устройство вычисления глубины (по умолчанию: auto)."),
    )

    g_svg = parser.add_argument_group(t("SVG canvas & colors", "Размер холста и цвета SVG"))
    g_svg.add_argument(
        "--max-size",
        type=int,
        default=1024,
        help=t("Max processed image side in pixels (default: 1024).", "Максимальная сторона фото при обработке, px (по умолчанию: 1024)."),
    )
    g_svg.add_argument(
        "--width-mm",
        type=float,
        default=None,
        help=t("Physical SVG width in mm (omitted = pixel coordinates 1:1).", "Физическая ширина SVG в мм (без ключа — пиксели 1:1)."),
    )
    g_svg.add_argument(
        "--stroke-color",
        type=str,
        default="#111111",
        help=t("Line/ribbon HEX color for mono mode (default: #111111).", "Цвет линий/лент HEX для монохрома (по умолчанию: #111111)."),
    )
    g_svg.add_argument(
        "--bg-color",
        type=str,
        default="#ffffff",
        help=t("SVG background HEX color (default: #ffffff).", "Цвет фона SVG, HEX (по умолчанию: #ffffff)."),
    )
    g_svg.add_argument(
        "--transparent-bg",
        action="store_true",
        help=t("Do not emit a background <rect> element.", "Не добавлять фоновый прямоугольник <rect> в SVG."),
    )
    g_svg.add_argument(
        "--save-png",
        "--png",
        dest="save_png",
        action="store_true",
        help=t("Also render a raster PNG file next to the SVG (for sharing in messengers/social media).", "Также сохранить растровый PNG рядом с SVG (для соцсетей и мессенджеров)."),
    )
    g_svg.add_argument(
        "--png-scale",
        type=float,
        default=2.0,
        help=t("PNG resolution multiplier relative to processed size (default: 2.0).", "Множитель разрешения PNG относительно рабочего размера (по умолчанию: 2.0)."),
    )

    g_cache = parser.add_argument_group(t("Disk cache (automatic by image SHA-256)", "Дисковый кэш (авто по SHA-256 изображения)"))
    g_cache.add_argument(
        "--cache-dir",
        type=str,
        default=None,
        help=t("Cache folder path (default: <output_dir>/.hatch_cache).", "Папка кэша (по умолчанию: <папка_вывода>/.hatch_cache)."),
    )
    g_cache.add_argument(
        "--no-cache",
        action="store_true",
        help=t("Disable reading and writing cached depth, fields and geometry.", "Отключить чтение и запись кэша глубины, полей и геометрии."),
    )
    g_cache.add_argument(
        "--clear-cache",
        action="store_true",
        help=t("Clear cache entries for this image before running.", "Очистить кэш для этого изображения перед запуском."),
    )

    g_tone = parser.add_argument_group(t("Tone, contrast & curve geometry (shared)", "Тон, контраст и геометрия кривых (общие)"))
    g_tone.add_argument(
        "--depth-sigma",
        type=float,
        default=None,
        help=t("Depth smoothing sigma (auto: 6.0 contour/spiral, ~2%% side engraving, 3.0 plotter).", "Сглаживание карты глубины (авто: 6.0 contour/spiral, ~2%% стороны engraving, 3.0 plotter)."),
    )
    g_tone.add_argument(
        "--gamma",
        type=float,
        default=None,
        help=t("Darkness gamma; lower = denser midtones (auto: 1.02 contour/spiral, 0.92 engraving, 0.95 plotter).", "Гамма темноты; ниже = плотнее полутона (авто: 1.02 contour/spiral, 0.92 engraving, 0.95 plotter)."),
    )
    g_tone.add_argument(
        "--contrast",
        type=float,
        default=None,
        help=t("Luminance contrast (auto: 1.04 contour/spiral, 1.00 engraving, 1.08 plotter).", "Контраст яркости (авто: 1.04 contour/spiral, 1.00 engraving, 1.08 plotter)."),
    )
    g_tone.add_argument(
        "--edge-boost",
        type=float,
        default=None,
        help=t("Depth-edge darkening boost (auto: 0.0 contour/spiral, 0.12 engraving/plotter).", "Подчёркивание стыков глубины (авто: 0.0 contour/spiral, 0.12 engraving/plotter)."),
    )
    g_tone.add_argument(
        "--tone-sigma",
        type=float,
        default=0.45,
        help=t("Micro-smoothing before tone sampling; 0 = off (default: 0.45).", "Микро-сглаживание яркости перед расчётом тона; 0 = выкл. (по умолчанию: 0.45)."),
    )
    g_tone.add_argument(
        "--sharpen",
        type=float,
        default=0.35,
        help=t("Local detail sharpening for eyes/brows/lips (default: 0.35).", "Усиление локальной резкости деталей (по умолчанию: 0.35)."),
    )
    g_tone.add_argument(
        "--simplify-tol",
        type=float,
        default=None,
        help=t("RDP simplification tolerance in pixels (default: auto from step).", "Допуск упрощения контуров RDP, px (по умолчанию: авто от шага)."),
    )
    g_tone.add_argument(
        "--min-length",
        type=float,
        default=None,
        help=t("Minimum stroke/isoline length in pixels (default: auto from step).", "Минимальная длина штриха/изолинии, px (по умолчанию: авто от шага)."),
    )
    g_tone.add_argument(
        "--seed",
        type=int,
        default=42,
        help=t("Random seed for reproducible output (default: 42).", "Seed генератора случайных чисел (по умолчанию: 42)."),
    )

    g_cs = parser.add_argument_group(t("contour & spiral options", "Режимы contour и spiral"))
    g_cs.add_argument(
        "--center",
        type=str,
        default=None,
        help=t("Focal center 'x,y' as frame fraction (e.g. 0.50,0.48) or pixels. Auto = closest central region.", "Центр опоры/спирали 'x,y' в долях кадра (напр. 0.50,0.48) или px. Авто = по лицу."),
    )
    g_cs.add_argument(
        "--min-width-ratio",
        type=float,
        default=0.17,
        help=t("Min ribbon width in highlights as fraction of local gap (default: 0.17).", "Мин. толщина ленты в светах как доля локального зазора (по умолчанию: 0.17)."),
    )
    g_cs.add_argument(
        "--max-width-ratio",
        type=float,
        default=None,
        help=t("Max ribbon width in shadows as fraction of local gap (auto: 0.81 contour/spiral, 0.76 engraving).", "Макс. толщина ленты в тенях как доля локального зазора (авто: 0.81 contour/spiral, 0.76 engraving)."),
    )
    g_cs.add_argument(
        "--depth-weight",
        type=float,
        default=0.55,
        help=t("Monotonic relief bend strength for contour (default: 0.55).", "Сила монотонного рельефного изгиба в contour (по умолчанию: 0.55)."),
    )
    g_cs.add_argument(
        "--depth-warp",
        type=float,
        default=2.6,
        help=t("Spiral turn warp amplitude in steps (default: 2.6).", "Амплитуда рельефного смещения витков спирали в шагах (по умолчанию: 2.6)."),
    )
    g_cs.add_argument(
        "--invert-warp",
        action="store_true",
        help=t("Invert spiral relief warp sign.", "Инвертировать знак рельефной деформации спирали."),
    )

    g_eng = parser.add_argument_group(t("engraving options (double/triple cross-hatch)", "Режим engraving (двойная/тройная гравюра)"))
    g_eng.add_argument(
        "--cross-angle",
        type=float,
        default=46.0,
        help=t("Angle between primary & secondary hatch layers in degrees, 15..75 (default: 46).", "Угол между 1-м и 2-м семейством штрихов, 15..75 град. (по умолчанию: 46)."),
    )
    g_eng.add_argument(
        "--primary-threshold",
        type=float,
        default=0.015,
        help=t("Darkness threshold (0..1) for primary hatch layer (default: 0.015).", "Порог темноты (0..1) появления 1-го слоя (по умолчанию: 0.015)."),
    )
    g_eng.add_argument(
        "--cross-threshold",
        type=float,
        default=0.38,
        help=t("Darkness threshold (0..1) for secondary cross-hatch layer (default: 0.38).", "Порог темноты (0..1) включения 2-го слоя (по умолчанию: 0.38)."),
    )
    g_eng.add_argument(
        "--hairline-ratio",
        type=float,
        default=0.045,
        help=t("Minimum hairline width in light skin as fraction of step; 0 = off (default: 0.045).", "Минимальная волосяная толщина в светах, доля шага; 0 = выкл. (по умолчанию: 0.045)."),
    )
    g_eng.add_argument(
        "--triple-hatch",
        action="store_true",
        help=t("Add a 3rd hatch family in deepest shadows.", "Добавить 3-й слой штриховки в самых глубоких тенях."),
    )
    g_eng.add_argument(
        "--flow-mix",
        type=float,
        default=0.50,
        help=t("Orientation blend: 0 = image ETF only, 1 = depth only (default: 0.50).", "Баланс поля: 0 = только изображение (ETF), 1 = только глубина (по умолчанию: 0.50)."),
    )
    g_eng.add_argument(
        "--break-angle",
        type=float,
        default=0.0,
        help=t(
            "Optional sharp-bend break angle in degrees (e.g. 30–50) to split hairline kinks; 0 = continuous lines (default: 0).",
            "Порог угла для разрыва острых изгибов в градусах (напр. 30–50); 0 = цельные линии (по умолчанию: 0).",
        ),
    )

    g_plt = parser.add_argument_group(t("plotter options (fixed pen, dashing & contours)", "Режим plotter (фиксированное перо, пунктир и контуры)"))
    g_plt.add_argument(
        "--pen-width",
        type=float,
        default=1.2,
        help=t("Fixed stroke width in pixels (default: 1.2).", "Фиксированная толщина линии в пикселях (по умолчанию: 1.2)."),
    )
    g_plt.add_argument(
        "--pen-width-mm",
        type=float,
        default=None,
        help=t("Fixed pen width in mm (used with --width-mm).", "Фиксированная толщина пера в мм (вместе с --width-mm)."),
    )
    g_plt.add_argument(
        "--flow-sigma",
        type=float,
        default=None,
        help=t("Direction field smoothing sigma (auto: 3.0 plotter, ~2.2%% side engraving).", "Сглаживание поля направлений (авто: 3.0 plotter, ~2.2%% стороны engraving)."),
    )
    g_plt.add_argument(
        "--dash-cycle",
        type=float,
        default=2.2,
        help=t("Dash cycle length as multiplier of step (default: 2.2).", "Длина цикла штрих-пунктира как множитель шага (по умолчанию: 2.2)."),
    )
    g_plt.add_argument(
        "--solid-threshold",
        type=float,
        default=0.68,
        help=t("Darkness threshold (0..1) where dashes merge into solid strokes (default: 0.68).", "Порог темноты (0..1), выше которого пунктир становится сплошным (по умолчанию: 0.68)."),
    )
    g_plt.add_argument(
        "--no-contours",
        action="store_true",
        help=t("Disable major contour rim layer (layer-3-contours).", "Отключить слой крупных контуров (layer-3-contours)."),
    )
    g_plt.add_argument(
        "--contour-percentile",
        type=float,
        default=95.0,
        help=t("Gradient percentile for major contour extraction, 50..99.5 (default: 95).", "Перцентиль градиента для отбора крупных контуров, 50..99.5 (по умолчанию: 95)."),
    )
    g_plt.add_argument(
        "--no-shadow-fill",
        action="store_true",
        help=t("Disable tight shadow fill and deep cross-hatch accents.", "Отключить плотную штриховку и перекрёстные акценты в глубоких тенях."),
    )
    g_plt.add_argument(
        "--no-sort",
        action="store_true",
        help=t("Disable nearest-neighbor stroke ordering.", "Отключить сортировку линий по ближайшему соседу."),
    )
    g_plt.add_argument(
        "--max-steps",
        type=int,
        default=None,
        help=t("Max streamline integration steps per direction (default: auto from diagonal).", "Макс. шагов интегрирования в одну сторону (по умолчанию: авто от диагонали)."),
    )

    g_det = parser.add_argument_group(t("detailed mode options (clean highlights, ridges & edge-stop)", "Режим detailed (чистые света, хребты и стоп-границы)"))
    g_det.add_argument(
        "--detail-highlight-cut",
        type=float,
        default=0.16,
        help=t("Darkness cutoff (0..0.45) below which paper stays pure white (default: 0.16).", "Порог темноты (0..0.45), ниже которого бумага остаётся чистой (по умолчанию: 0.16)."),
    )
    g_det.add_argument(
        "--detail-ridge-strength",
        type=float,
        default=1.0,
        help=t("Threshold multiplier for Hessian ridge/valley curves; lower = more fine lines (default: 1.0).", "Множитель порога кривых по хребтам/бороздам; ниже = больше мелких линий (по умолчанию: 1.0)."),
    )
    g_det.add_argument(
        "--no-light-ridges",
        action="store_true",
        help=t("Disable bright highlight hair/fur/grass strands drawn over dark shadows.", "Отключить светлые пряди/травинки поверх тёмных теней."),
    )
    args = parser.parse_args()
    args.resolved_lang = lang
    return args


def resolve_style_defaults(args: argparse.Namespace) -> None:
    st = args.style
    if args.depth_sigma is None and st not in ("engraving", "detailed"):
        args.depth_sigma = 3.0 if st == "plotter" else 6.0

    if args.gamma is None:
        if st == "plotter":
            args.gamma = 0.95
        elif st == "engraving":
            args.gamma = 0.92
        elif st == "detailed":
            args.gamma = 1.00
        else:
            args.gamma = 1.02

    if args.contrast is None:
        if st == "engraving":
            args.contrast = 1.00
        elif st == "plotter":
            args.contrast = 1.08
        elif st == "detailed":
            args.contrast = 1.06
        else:
            args.contrast = 1.04

    if args.edge_boost is None:
        if st in ("contour", "spiral"):
            args.edge_boost = 0.0
        elif st == "detailed":
            args.edge_boost = 0.14
        else:
            args.edge_boost = 0.12

    if args.max_width_ratio is None:
        if st == "engraving":
            args.max_width_ratio = 0.76
        elif st == "detailed":
            args.max_width_ratio = 0.70
        else:
            args.max_width_ratio = 0.81

    if args.flow_sigma is None and st not in ("engraving", "detailed"):
        args.flow_sigma = 3.0


def estimate_auto_step(lum: np.ndarray, depth: np.ndarray, style: str) -> Tuple[float, str]:
    """
    Автоподбор шага (в пикселях) с откалиброванной базой под каждый режим.
    """
    h, w = lum.shape
    min_dim = float(min(w, h))

    # Базовая частота линий под визуальный характер каждого стиля
    divisor = {
        "engraving": 340.0,  # ~3.0 px при 1024 px — тонкая резцовая гравюра
        "detailed": 310.0,   # ~3.3 px при 1024 px — адаптивный шаг (плотнее на деталях)
        "contour": 185.0,    # ~5.5 px при 1024 px
        "spiral": 185.0,     # ~5.5 px при 1024 px
        "plotter": 205.0,    # ~5.0 px при 1024 px
    }.get(style, 200.0)
    base = min_dim / divisor

    g_fine = gaussian_filter(lum, sigma=0.9)
    g_mid = gaussian_filter(lum, sigma=3.2)
    dog = np.abs(g_fine - g_mid)
    gx, gy = scharr_gradients(g_fine)
    grad = np.hypot(gx, gy)

    fg_thr = float(np.percentile(depth, 45.0))
    fg_mask = depth >= fg_thr
    if int(np.sum(fg_mask)) < 64:
        fg_mask = np.ones_like(depth, dtype=bool)

    dog_fg = dog[fg_mask]
    grad_fg = grad[fg_mask]
    detail_density = float(np.mean(dog_fg > 0.032))
    grad_energy = float(np.percentile(grad_fg, 85.0))
    score = 0.65 * min(1.0, detail_density / 0.35) + 0.35 * min(1.0, grad_energy / 0.16)

    # Умеренная коррекция: гладкая кожа не раздувает шаг до грубых полос
    if score >= 0.72:
        detail_mult = 0.84
        label = "высокая"
    elif score >= 0.48:
        detail_mult = 0.94
        label = "средняя"
    elif score >= 0.28:
        detail_mult = 1.02
        label = "умеренная"
    else:
        detail_mult = 1.10
        label = "низкая (гладкие формы)"

    raw_step = base * detail_mult
    min_bound = 1.5 if style == "engraving" else 2.5
    max_bound = max(6.0, min_dim / (150.0 if style == "engraving" else 70.0))
    final_step = round(max(min_bound, min(max_bound, raw_step)), 1)
    return final_step, label


def resolve_step_value(args: argparse.Namespace, lum: np.ndarray, depth: np.ndarray) -> float:
    raw = str(args.step).strip().lower()
    if raw == "auto":
        step_val, label = estimate_auto_step(lum, depth, args.style)
        print(f"Автоподбор шага: {step_val:.1f} px (детализация: {label})")
    else:
        try:
            step_val = max(1.2, float(raw))
        except ValueError as exc:
            raise ValueError(
                f"Неверное значение --step '{args.step}'. Укажите число в пикселях или 'auto'."
            ) from exc
    if args.simplify_tol is None:
        args.simplify_tol = max(0.06, min(0.28, step_val * 0.03))
    if args.min_length is None:
        args.min_length = max(4.0, step_val * 1.4)
    return step_val


def select_device(requested: str) -> str:
    import torch

    if requested != "auto":
        return requested
    if torch.cuda.is_available():
        return "cuda"
    if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def load_image_resized(path: str, max_size: int) -> Image.Image:
    img = Image.open(path).convert("RGB")
    w, h = img.size
    scale = max_size / max(w, h)
    if scale < 1.0:
        new_w = max(16, int(round(w * scale)))
        new_h = max(16, int(round(h * scale)))
        img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    return img


def normalize_depth(raw: np.ndarray, invert: bool = False) -> np.ndarray:
    arr = raw.astype(np.float32)
    low, high = np.percentile(arr, [1.0, 99.0])
    if high - low < 1e-6:
        norm = np.full_like(arr, 0.5, dtype=np.float32)
    else:
        norm = np.clip((arr - low) / (high - low), 0.0, 1.0)
    if invert:
        norm = 1.0 - norm
    return norm


def estimate_depth(image: Image.Image, model_id: str, device_pref: str) -> np.ndarray:
    import torch
    from transformers import AutoImageProcessor, AutoModelForDepthEstimation

    device = select_device(device_pref)
    print(f"[1/4] Загрузка модели глубины '{model_id}' ({device})...")
    processor = AutoImageProcessor.from_pretrained(model_id)
    model = AutoModelForDepthEstimation.from_pretrained(model_id)
    model.to(device)
    model.eval()

    inputs = processor(images=image, return_tensors="pt")
    inputs = {k: v.to(device) for k, v in inputs.items()}

    with torch.no_grad():
        outputs = model(**inputs)
        predicted_depth = outputs.predicted_depth

    w, h = image.size
    prediction = torch.nn.functional.interpolate(
        predicted_depth.unsqueeze(1),
        size=(h, w),
        mode="bicubic",
        align_corners=False,
    )
    return prediction.squeeze().cpu().numpy()


def load_depth_map(path: str, size: Tuple[int, int]) -> np.ndarray:
    depth_img = Image.open(path).convert("L")
    if depth_img.size != size:
        depth_img = depth_img.resize(size, Image.Resampling.BICUBIC)
    return np.asarray(depth_img, dtype=np.float32) / 255.0


# ---------------------------------------------------------------------------
# Content-hashed disk cache (keyed by image SHA-256 + stage parameters)
# ---------------------------------------------------------------------------

CACHE_SCHEMA_VER = 1


def hash_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def hash_array_sha256(arr: np.ndarray) -> str:
    contig = np.ascontiguousarray(arr)
    h = hashlib.sha256()
    h.update(str(contig.shape).encode("ascii"))
    h.update(str(contig.dtype).encode("ascii"))
    h.update(contig.tobytes())
    return h.hexdigest()[:16]


def _cache_key(prefix: str, params: dict) -> str:
    payload = json.dumps(
        {"v": CACHE_SCHEMA_VER, **params},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    return f"{prefix}_{digest}"


class DiskCache:
    """Persistent disk cache for depth maps, fields, palettes, isolines and streamlines."""

    def __init__(self, root_dir: Path, img_hash: str, enabled: bool = True, lang: str = "en") -> None:
        self.root_dir = root_dir
        self.img_hash = img_hash
        self.dir = root_dir / img_hash[:16]
        self.enabled = enabled
        self.lang = lang
        self.hits = 0
        self.writes = 0
        if self.enabled:
            try:
                self.dir.mkdir(parents=True, exist_ok=True)
            except OSError:
                self.enabled = False

    def clear_image(self) -> None:
        if self.dir.exists():
            shutil.rmtree(self.dir, ignore_errors=True)
        if self.enabled:
            try:
                self.dir.mkdir(parents=True, exist_ok=True)
            except OSError:
                self.enabled = False

    def _path(self, key: str, ext: str) -> Path:
        return self.dir / f"{key}{ext}"

    def _atomic_write(self, target: Path, writer) -> None:
        if not self.enabled:
            return
        tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            writer(tmp)
            os.replace(tmp, target)
            self.writes += 1
        except Exception:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass

    def load_npz(self, key: str) -> Optional[Dict[str, np.ndarray]]:
        if not self.enabled:
            return None
        path = self._path(key, ".npz")
        if not path.is_file():
            return None
        try:
            with np.load(path, allow_pickle=False) as data:
                out = {k: data[k].copy() for k in data.files}
            self.hits += 1
            return out
        except Exception:
            return None

    def save_npz(self, key: str, arrays: Dict[str, np.ndarray]) -> None:
        if not self.enabled:
            return
        path = self._path(key, ".npz")

        def _write(tmp: Path) -> None:
            with tmp.open("wb") as f:
                np.savez(f, **arrays)

        self._atomic_write(path, _write)

    def load_pkl(self, key: str):
        if not self.enabled:
            return None
        path = self._path(key, ".pkl")
        if not path.is_file():
            return None
        try:
            with path.open("rb") as f:
                obj = pickle.load(f)
            self.hits += 1
            return obj
        except Exception:
            return None

    def save_pkl(self, key: str, obj) -> None:
        if not self.enabled:
            return
        path = self._path(key, ".pkl")

        def _write(tmp: Path) -> None:
            with tmp.open("wb") as f:
                pickle.dump(obj, f, protocol=pickle.HIGHEST_PROTOCOL)

        self._atomic_write(path, _write)

    def log_hit(self, en_name: str, ru_name: str) -> None:
        print(_tr(self.lang, f"      [cache] reused {en_name}", f"      [кэш] загружено: {ru_name}"))



def scharr_gradients(arr: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    kx = np.array([[-3.0, 0.0, 3.0], [-10.0, 0.0, 10.0], [-3.0, 0.0, 3.0]], dtype=np.float32) / 32.0
    ky = np.array([[-3.0, -10.0, -3.0], [0.0, 0.0, 0.0], [3.0, 10.0, 3.0]], dtype=np.float32) / 32.0
    gx = convolve(arr, kx, mode="nearest")
    gy = convolve(arr, ky, mode="nearest")
    return gx, gy


def compute_depth_edge(depth_smooth: np.ndarray) -> np.ndarray:
    dx, dy = scharr_gradients(depth_smooth)
    edge_mag = np.hypot(dx, dy)
    edge_p98 = float(np.percentile(edge_mag, 98.0))
    if edge_p98 > 1e-6:
        return np.clip(edge_mag / edge_p98, 0.0, 1.0).astype(np.float32)
    return np.zeros_like(edge_mag, dtype=np.float32)


def compute_luminance(image: Image.Image) -> np.ndarray:
    rgb = np.asarray(image, dtype=np.float32) / 255.0
    return (0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]).astype(
        np.float32
    )


def compute_sharp_darkness(
    lum: np.ndarray,
    depth_edge: np.ndarray,
    tone_sigma: float,
    sharpen: float,
    contrast: float,
    gamma: float,
    edge_boost: float,
    tone_corridor: bool = False,
) -> np.ndarray:
    work = lum.copy()
    if sharpen > 1e-4:
        blurred = gaussian_filter(work, sigma=1.1)
        work = work + sharpen * (work - blurred)
    if tone_sigma > 1e-4:
        work = gaussian_filter(work, sigma=tone_sigma)

    if tone_corridor:
        # Мягкая перцентильная нормализация p2..p98 удерживает полутона и не дает уходить в «провалы»
        p2, p98 = np.percentile(work, [2.0, 98.0])
        if float(p98 - p2) > 0.12:
            stretched = np.clip((work - float(p2)) / float(p98 - p2), 0.0, 1.0)
            work = 0.65 * work + 0.35 * stretched

    work = np.clip((work - 0.5) * contrast + 0.5, 0.0, 1.0)
    darkness = np.power(np.clip(1.0 - work, 0.0, 1.0), max(0.1, gamma))
    if edge_boost > 1e-4:
        darkness = np.clip(darkness + edge_boost * depth_edge, 0.0, 1.0)

    if tone_corridor:
        # Компрессия светов и теней (soft-knee): без выбитых белых пятен и слипшихся чёрных зон
        compressed = darkness / (1.0 + 0.16 * darkness) * 1.09
        compressed = np.clip(compressed, 0.0, 1.0)
        darkness = 0.08 + 0.86 * compressed
    return darkness.astype(np.float32)


def compute_structure_tensor_flow(
    lum: np.ndarray,
    flow_sigma: float,
    grad_sigma: float = 0.85,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    lum_s = gaussian_filter(lum, sigma=max(0.3, grad_sigma))
    gx, gy = scharr_gradients(lum_s)
    jxx = gaussian_filter(gx * gx, sigma=max(0.8, flow_sigma))
    jxy = gaussian_filter(gx * gy, sigma=max(0.8, flow_sigma))
    jyy = gaussian_filter(gy * gy, sigma=max(0.8, flow_sigma))

    diff = jxx - jyy
    cross = 2.0 * jxy
    aniso = np.hypot(diff, cross)
    trace = jxx + jyy

    coherence = np.clip(aniso / (trace + 1e-7), 0.0, 1.0).astype(np.float32)
    phi_grad = np.arctan2(cross, diff)
    theta_etf = (0.5 * phi_grad + math.pi * 0.5).astype(np.float32)

    raw_energy = np.sqrt(np.maximum(trace, 0.0))
    p95 = float(np.percentile(raw_energy, 95.0))
    energy = np.clip(raw_energy / (p95 + 1e-6), 0.0, 1.0).astype(np.float32)
    return theta_etf, coherence, energy, gx, gy


def compute_depth_contour_field(
    depth: np.ndarray,
    depth_sigma: float,
    smooth_sigma: float = 4.5,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    d_smooth = gaussian_filter(depth, sigma=max(0.8, depth_sigma))
    dx, dy = scharr_gradients(d_smooth)
    sx = -dx * 6.0
    sy = -dy * 6.0
    sz = np.ones_like(sx, dtype=np.float32)
    nlen = np.sqrt(sx * sx + sy * sy + sz * sz) + 1e-8
    nx_scr, ny_scr, nz = sx / nlen, sy / nlen, sz / nlen

    slope_mag = np.hypot(nx_scr, ny_scr)
    raw_theta = np.arctan2(ny_scr, nx_scr) + math.pi * 0.5

    fb = math.radians(38.0)
    weight = slope_mag * slope_mag
    reg = float(np.percentile(weight, 50.0)) * 0.45 + 1e-4
    u = gaussian_filter(weight * np.cos(2.0 * raw_theta) + reg * math.cos(2.0 * fb), sigma=smooth_sigma)
    v = gaussian_filter(weight * np.sin(2.0 * raw_theta) + reg * math.sin(2.0 * fb), sigma=smooth_sigma)
    theta_d = (0.5 * np.arctan2(v, u)).astype(np.float32)
    depth_edge = compute_depth_edge(d_smooth)
    return theta_d, nx_scr, -ny_scr, nz, depth_edge


def blend_orientation_fields_with_strength(
    theta_a: np.ndarray,
    theta_b: np.ndarray,
    weight_a: np.ndarray,
    smooth_sigma: float = 2.0,
) -> Tuple[np.ndarray, np.ndarray]:
    wa = np.clip(weight_a, 0.0, 1.0)
    wb = 1.0 - wa
    u = wa * np.cos(2.0 * theta_a) + wb * np.cos(2.0 * theta_b)
    v = wa * np.sin(2.0 * theta_a) + wb * np.sin(2.0 * theta_b)
    if smooth_sigma > 0.2:
        u = gaussian_filter(u, sigma=smooth_sigma)
        v = gaussian_filter(v, sigma=smooth_sigma)
    strength = np.clip(np.hypot(u, v), 0.0, 1.0).astype(np.float32)
    theta = (0.5 * np.arctan2(v, u)).astype(np.float32)
    return theta, strength


def blend_orientation_fields(
    theta_a: np.ndarray,
    theta_b: np.ndarray,
    weight_a: np.ndarray,
    smooth_sigma: float = 2.0,
) -> np.ndarray:
    theta, _ = blend_orientation_fields_with_strength(theta_a, theta_b, weight_a, smooth_sigma)
    return theta


def detect_focal_center(depth: np.ndarray, center_arg: Optional[str]) -> Tuple[float, float]:
    h, w = depth.shape
    if center_arg:
        parts = center_arg.split(",")
        if len(parts) != 2:
            raise ValueError("Аргумент --center должен быть в формате 'x,y', например '0.5,0.48'.")
        fx = float(parts[0].strip())
        fy = float(parts[1].strip())
        if 0.0 <= fx <= 1.0 and 0.0 <= fy <= 1.0:
            return fx * (w - 1), fy * (h - 1)
        return max(0.0, min(w - 1.0, fx)), max(0.0, min(h - 1.0, fy))

    d_smooth = gaussian_filter(depth, sigma=max(2.0, min(w, h) * 0.025))
    # Мягкий приоритет центральной области, чтобы фокус не уходил на макушку/челку
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx0, cy0 = (w - 1) * 0.5, (h - 1) * 0.50
    sx, sy = max(1.0, w * 0.32), max(1.0, h * 0.28)
    center_prior = np.exp(-0.5 * (((xx - cx0) / sx) ** 2 + ((yy - cy0) / sy) ** 2))
    score = d_smooth * (0.25 + 0.75 * center_prior)
    thr = float(np.percentile(score, 93.0))
    mask = score >= thr
    if not np.any(mask):
        return cx0, cy0
    ys, xs = np.nonzero(mask)
    weights = np.maximum(score[ys, xs] - thr + 1e-4, 1e-4)
    return (
        float(np.sum(xs * weights) / np.sum(weights)),
        float(np.sum(ys * weights) / np.sum(weights)),
    )


def save_debug_maps(
    base_output: Path,
    depth: np.ndarray,
    tone: np.ndarray,
    nx: Optional[np.ndarray] = None,
    ny: Optional[np.ndarray] = None,
    nz: Optional[np.ndarray] = None,
) -> None:
    base_output.parent.mkdir(parents=True, exist_ok=True)
    stem = base_output.with_suffix("")
    Image.fromarray((np.clip(depth, 0.0, 1.0) * 255.0).astype(np.uint8), mode="L").save(
        f"{stem}_depth.png"
    )
    Image.fromarray((np.clip(tone, 0.0, 1.0) * 255.0).astype(np.uint8), mode="L").save(
        f"{stem}_tone.png"
    )
    saved = [f"{stem}_depth.png", f"{stem}_tone.png"]
    if nx is not None and ny is not None and nz is not None:
        norm_rgb = np.stack(
            [
                np.clip(0.5 + 0.5 * nx, 0.0, 1.0),
                np.clip(0.5 + 0.5 * ny, 0.0, 1.0),
                np.clip(0.5 + 0.5 * nz, 0.0, 1.0),
            ],
            axis=-1,
        )
        Image.fromarray((norm_rgb * 255.0).astype(np.uint8), mode="RGB").save(
            f"{stem}_normals.png"
        )
        saved.append(f"{stem}_normals.png")
    print("      Сохранены карты: " + ", ".join(saved))


def sample_bilinear(arr: np.ndarray, x: float, y: float) -> float:
    h, w = arr.shape
    x = 0.0 if x < 0.0 else (w - 1.0 if x > w - 1.0 else x)
    y = 0.0 if y < 0.0 else (h - 1.0 if y > h - 1.0 else y)
    ix = int(x)
    iy = int(y)
    ix1 = min(ix + 1, w - 1)
    iy1 = min(iy + 1, h - 1)
    fx = x - ix
    fy = y - iy
    v00 = float(arr[iy, ix])
    v01 = float(arr[iy, ix1])
    v10 = float(arr[iy1, ix])
    v11 = float(arr[iy1, ix1])
    return (v00 * (1.0 - fx) + v01 * fx) * (1.0 - fy) + (v10 * (1.0 - fx) + v11 * fx) * fy


def sample_bilinear_list(data: List[List[float]], w: int, h: int, x: float, y: float) -> float:
    x = 0.0 if x < 0.0 else (w - 1.0 if x > w - 1.0 else x)
    y = 0.0 if y < 0.0 else (h - 1.0 if y > h - 1.0 else y)
    ix = int(x)
    iy = int(y)
    ix1 = ix + 1 if ix + 1 < w else w - 1
    iy1 = iy + 1 if iy + 1 < h else h - 1
    fx = x - ix
    fy = y - iy
    r0 = data[iy]
    r1 = data[iy1]
    return (r0[ix] * (1.0 - fx) + r0[ix1] * fx) * (1.0 - fy) + (
        r1[ix] * (1.0 - fx) + r1[ix1] * fx
    ) * fy


def rdp_simplify(points: Polyline, epsilon: float) -> Polyline:
    if epsilon <= 0.0 or len(points) <= 2:
        return points

    eps2 = epsilon * epsilon
    keep = [False] * len(points)
    keep[0] = True
    keep[-1] = True
    stack = [(0, len(points) - 1)]

    while stack:
        start, end = stack.pop()
        if end - start <= 1:
            continue
        x1, y1 = points[start]
        x2, y2 = points[end]
        dx = x2 - x1
        dy = y2 - y1
        seg_len2 = dx * dx + dy * dy

        max_d2 = -1.0
        index = -1
        for i in range(start + 1, end):
            px, py = points[i]
            if seg_len2 < 1e-12:
                d2 = (px - x1) ** 2 + (py - y1) ** 2
            else:
                t = ((px - x1) * dx + (py - y1) * dy) / seg_len2
                t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                d2 = (px - (x1 + t * dx)) ** 2 + (py - (y1 + t * dy)) ** 2
            if d2 > max_d2:
                max_d2 = d2
                index = i

        if max_d2 > eps2 and index != -1:
            keep[index] = True
            stack.append((start, index))
            stack.append((index, end))

    return [pt for pt, flag in zip(points, keep) if flag]


def smooth_polyline(points: Polyline, closed: bool, passes: int = 1) -> Polyline:
    n = len(points)
    if n < 4 or passes <= 0:
        return points
    pts = list(points)
    for _ in range(passes):
        nxt: Polyline = []
        if closed:
            for i in range(n):
                p0, p1, p2 = pts[(i - 1) % n], pts[i], pts[(i + 1) % n]
                nxt.append(
                    (
                        0.2 * p0[0] + 0.6 * p1[0] + 0.2 * p2[0],
                        0.2 * p0[1] + 0.6 * p1[1] + 0.2 * p2[1],
                    )
                )
        else:
            nxt.append(pts[0])
            for i in range(1, n - 1):
                p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
                nxt.append(
                    (
                        0.2 * p0[0] + 0.6 * p1[0] + 0.2 * p2[0],
                        0.2 * p0[1] + 0.6 * p1[1] + 0.2 * p2[1],
                    )
                )
            nxt.append(pts[-1])
        pts = nxt
    return pts


def resample_polyline(points: Polyline, closed: bool, step: float) -> Polyline:
    n = len(points)
    if n < 2:
        return points
    step = max(0.5, step)
    work = points + [points[0]] if closed else points
    cum = [0.0]
    for i in range(1, len(work)):
        cum.append(cum[-1] + math.hypot(work[i][0] - work[i - 1][0], work[i][1] - work[i - 1][1]))
    total = cum[-1]
    if total < step:
        return points

    num_samples = max(2, int(round(total / step)))
    targets = (
        [total * i / num_samples for i in range(num_samples)]
        if closed
        else [total * i / (num_samples - 1) for i in range(num_samples)]
    )

    out: Polyline = []
    seg = 0
    max_seg = len(work) - 2
    for s in targets:
        while seg < max_seg and cum[seg + 1] < s:
            seg += 1
        d = cum[seg + 1] - cum[seg]
        t = (s - cum[seg]) / d if d > 1e-8 else 0.0
        out.append(
            (
                work[seg][0] + t * (work[seg + 1][0] - work[seg][0]),
                work[seg][1] + t * (work[seg + 1][1] - work[seg][1]),
            )
        )
    return out


# ---------------------------------------------------------------------------
# Общий построитель лент переменной толщины <path fill="...">
# ---------------------------------------------------------------------------

def widths_to_ribbon_d(
    clean: Polyline,
    widths: Sequence[float],
    closed: bool,
    scale: float,
    simplify_tol: float,
) -> Optional[str]:
    n = len(clean)
    if n < (3 if closed else 2):
        return None

    half_w: List[float] = []
    for i in range(n):
        if closed:
            wv = 0.2 * widths[(i - 1) % n] + 0.6 * widths[i] + 0.2 * widths[(i + 1) % n]
        elif 0 < i < n - 1:
            wv = 0.2 * widths[i - 1] + 0.6 * widths[i] + 0.2 * widths[i + 1]
        else:
            wv = widths[i]
        half_w.append(0.5 * max(0.0, wv))

    left_pts: Polyline = []
    right_pts: Polyline = []

    for i in range(n):
        if closed:
            p_prev, p_cur, p_next = clean[(i - 1) % n], clean[i], clean[(i + 1) % n]
        else:
            p_prev = clean[i - 1] if i > 0 else clean[i]
            p_cur = clean[i]
            p_next = clean[i + 1] if i < n - 1 else clean[i]

        vx1, vy1 = p_cur[0] - p_prev[0], p_cur[1] - p_prev[1]
        vx2, vy2 = p_next[0] - p_cur[0], p_next[1] - p_cur[1]
        l1, l2 = math.hypot(vx1, vy1), math.hypot(vx2, vy2)

        tx, ty = p_next[0] - p_prev[0], p_next[1] - p_prev[1]
        tlen = math.hypot(tx, ty)
        if tlen < 1e-8:
            tx, ty = 1.0, 0.0
        else:
            tx /= tlen
            ty /= tlen
        nx, ny = -ty, tx
        hw_l = hw_r = half_w[i]

        if l1 > 1e-5 and l2 > 1e-5:
            ux1, uy1 = vx1 / l1, vy1 / l1
            ux2, uy2 = vx2 / l2, vy2 / l2
            cross = ux1 * uy2 - uy1 * ux2
            avg_l = 0.5 * (l1 + l2)
            if cross > 1e-4:
                hw_l = min(hw_l, 0.68 * avg_l / cross)
            elif cross < -1e-4:
                hw_r = min(hw_r, 0.68 * avg_l / (-cross))

        left_pts.append((p_cur[0] + nx * hw_l, p_cur[1] + ny * hw_l))
        right_pts.append((p_cur[0] - nx * hw_r, p_cur[1] - ny * hw_r))

    if closed:
        l_simp = rdp_simplify(left_pts, simplify_tol) if simplify_tol > 0 else left_pts
        r_simp = rdp_simplify(right_pts, simplify_tol) if simplify_tol > 0 else right_pts
        if len(l_simp) < 3 or len(r_simp) < 3:
            return None
        r_rev = list(reversed(r_simp))
        l_str = " L ".join(f"{x * scale:.2f} {y * scale:.2f}" for x, y in l_simp)
        r_str = " L ".join(f"{x * scale:.2f} {y * scale:.2f}" for x, y in r_rev)
        return f"M {l_str} Z M {r_str} Z"

    l_simp = rdp_simplify(left_pts, simplify_tol) if simplify_tol > 0 else left_pts
    r_simp = rdp_simplify(right_pts, simplify_tol) if simplify_tol > 0 else right_pts
    outline = l_simp + list(reversed(r_simp))
    if len(outline) < 3:
        return None
    coords = " L ".join(f"{x * scale:.2f} {y * scale:.2f}" for x, y in outline)
    return f"M {coords} Z"


def polyline_to_ribbon_d(
    points: Polyline,
    closed: bool,
    dark_data: List[List[float]],
    img_w: int,
    img_h: int,
    min_w: float,
    max_w: float,
    scale: float,
    simplify_tol: float,
) -> Optional[str]:
    if len(points) < 2:
        return None
    clean: Polyline = [points[0]]
    for pt in points[1:]:
        if math.hypot(pt[0] - clean[-1][0], pt[1] - clean[-1][1]) > 1e-3:
            clean.append(pt)
    if closed and len(clean) > 2:
        if math.hypot(clean[-1][0] - clean[0][0], clean[-1][1] - clean[0][1]) < 1e-3:
            clean.pop()
    raw_w = [
        min_w + (max_w - min_w) * sample_bilinear_list(dark_data, img_w, img_h, x, y)
        for x, y in clean
    ]
    return widths_to_ribbon_d(clean, raw_w, closed, scale, simplify_tol)


# ---------------------------------------------------------------------------
# Пространственная хеш-сетка и трассировка линий тока (без зазоров по краям)
# ---------------------------------------------------------------------------

class SpatialHash:
    def __init__(self, width: int, height: int, cell_size: float) -> None:
        self.cell_size = max(1.0, float(cell_size))
        self.inv_cell = 1.0 / self.cell_size
        self.cols = int(math.ceil(width * self.inv_cell)) + 1
        self.rows = int(math.ceil(height * self.inv_cell)) + 1
        self.cells: List[List[Tuple[float, float]]] = [[] for _ in range(self.cols * self.rows)]

    def _index(self, x: float, y: float) -> Tuple[int, int]:
        cx = int(x * self.inv_cell)
        cy = int(y * self.inv_cell)
        cx = 0 if cx < 0 else (self.cols - 1 if cx >= self.cols else cx)
        cy = 0 if cy < 0 else (self.rows - 1 if cy >= self.rows else cy)
        return cx, cy

    def is_clear(self, x: float, y: float, min_dist: float) -> bool:
        d2 = min_dist * min_dist
        cx, cy = self._index(x, y)
        r = max(1, int(math.ceil(min_dist * self.inv_cell)))
        x0 = max(0, cx - r)
        x1 = min(self.cols - 1, cx + r)
        y0 = max(0, cy - r)
        y1 = min(self.rows - 1, cy + r)
        cols = self.cols
        cells = self.cells
        for gy in range(y0, y1 + 1):
            row_offset = gy * cols
            for gx in range(x0, x1 + 1):
                for px, py in cells[row_offset + gx]:
                    dx = x - px
                    dy = y - py
                    if dx * dx + dy * dy < d2:
                        return False
        return True

    def insert(self, x: float, y: float) -> None:
        cx, cy = self._index(x, y)
        self.cells[cy * self.cols + cx].append((x, y))


def sample_field_vec(
    cos2_t: List[List[float]],
    sin2_t: List[List[float]],
    x: float,
    y: float,
    w: int,
    h: int,
) -> Tuple[float, float]:
    """Непрерывная билинейная интерполяция в пространстве двойного угла (без скачков на седлах)."""
    ix = int(x)
    iy = int(y)
    ix = 0 if ix < 0 else (w - 2 if ix >= w - 1 else ix)
    iy = 0 if iy < 0 else (h - 2 if iy >= h - 1 else iy)
    fx = x - ix
    fy = y - iy

    w00, w01 = (1.0 - fx) * (1.0 - fy), fx * (1.0 - fy)
    w10, w11 = (1.0 - fx) * fy, fx * fy

    u = (
        w00 * cos2_t[iy][ix]
        + w01 * cos2_t[iy][ix + 1]
        + w10 * cos2_t[iy + 1][ix]
        + w11 * cos2_t[iy + 1][ix + 1]
    )
    v = (
        w00 * sin2_t[iy][ix]
        + w01 * sin2_t[iy][ix + 1]
        + w10 * sin2_t[iy + 1][ix]
        + w11 * sin2_t[iy + 1][ix + 1]
    )
    if u * u + v * v < 1e-12:
        return 1.0, 0.0
    ang = 0.5 * math.atan2(v, u)
    return math.cos(ang), math.sin(ang)


def hits_self(x: float, y: float, min_dist: float, own_pts: Sequence[Point], ignore_tail: int) -> bool:
    limit = len(own_pts) - ignore_tail
    if limit <= 0:
        return False
    d2 = min_dist * min_dist
    for i in range(limit):
        px, py = own_pts[i]
        dx = x - px
        dy = y - py
        if dx * dx + dy * dy < d2:
            return True
    return False


def _generate_edge_and_grid_seeds(
    w: int,
    h: int,
    spacing: float,
    mask_data: Optional[List[List[float]]],
    mask_threshold: float,
    rng: random.Random,
) -> List[Point]:
    seed_step = max(2.0, spacing * 0.68)
    seeds: List[Point] = []
    y = 0.75
    while y <= h - 1.25:
        x = 0.75
        while x <= w - 1.25:
            jx = max(0.5, min(w - 1.25, x + rng.uniform(-0.35, 0.35) * seed_step))
            jy = max(0.5, min(h - 1.25, y + rng.uniform(-0.35, 0.35) * seed_step))
            if mask_data is None or mask_data[int(jy)][int(jx)] >= mask_threshold:
                seeds.append((jx, jy))
            x += seed_step
        y += seed_step

    # Явные стартовые точки по всем 4 границам кадра — убирает пустые полосы у краев
    border_step = max(2.0, spacing * 0.75)
    bx = 0.75
    while bx <= w - 1.25:
        for by in (0.75, h - 1.5):
            if mask_data is None or mask_data[int(by)][int(bx)] >= mask_threshold:
                seeds.append((bx, by))
        bx += border_step
    by = 0.75
    while by <= h - 1.25:
        for bx in (0.75, w - 1.5):
            if mask_data is None or mask_data[int(by)][int(bx)] >= mask_threshold:
                seeds.append((bx, by))
        by += border_step

    rng.shuffle(seeds)
    return seeds


def trace_uniform_streamlines(
    theta: np.ndarray,
    spacing: float,
    grid: SpatialHash,
    seed_points: Optional[Sequence[Point]],
    mask_data: Optional[List[List[float]]],
    mask_threshold: float,
    seed_ratio: float,
    test_ratio: float,
    step_size: float,
    min_length: float,
    max_steps: int,
    rng: random.Random,
    strength_data: Optional[List[List[float]]] = None,
    min_strength: float = 0.0,
    max_turn_deg: Optional[float] = None,
    turn_window_px: float = 5.5,
    stop_data: Optional[List[List[float]]] = None,
    stop_threshold: float = 1.0,
    stop_after_steps: int = 2,
) -> List[Polyline]:
    h, w = theta.shape
    cos_t = np.cos(2.0 * theta).tolist()
    sin_t = np.sin(2.0 * theta).tolist()

    if seed_points is None:
        seeds = _generate_edge_and_grid_seeds(w, h, spacing, mask_data, mask_threshold, rng)
    else:
        seeds = list(seed_points)

    seed_dist = spacing * seed_ratio
    test_dist = spacing * test_ratio
    ignore_tail = max(6, int(math.ceil((test_dist * 2.2) / step_size)))
    cos_max_turn = math.cos(math.radians(max_turn_deg)) if max_turn_deg is not None else -2.0
    turn_win_steps = max(2, int(round(turn_window_px / max(0.3, step_size))))
    use_strength = strength_data is not None and min_strength > 0.0
    use_stop = stop_data is not None
    lines: List[Polyline] = []

    def integrate(
        sx: float,
        sy: float,
        sign: float,
        dir0: Tuple[float, float],
        existing: Sequence[Point],
    ) -> Polyline:
        pts: Polyline = []
        recent_dirs: deque[Tuple[float, float]] = deque(maxlen=turn_win_steps)
        cx, cy = sx, sy
        pdx, pdy = dir0[0] * sign, dir0[1] * sign
        recent_dirs.append((pdx, pdy))
        for _ in range(max_steps):
            vx1, vy1 = sample_field_vec(cos_t, sin_t, cx, cy, w, h)
            if vx1 * pdx + vy1 * pdy < 0.0:
                vx1, vy1 = -vx1, -vy1
            mx = cx + 0.5 * step_size * vx1
            my = cy + 0.5 * step_size * vy1
            if mx < 0.25 or mx > w - 1.25 or my < 0.25 or my > h - 1.25:
                break
            vx2, vy2 = sample_field_vec(cos_t, sin_t, mx, my, w, h)
            if vx2 * vx1 + vy2 * vy1 < 0.0:
                vx2, vy2 = -vx2, -vy2
            nx = cx + step_size * vx2
            ny = cy + step_size * vy2
            if nx < 0.25 or nx > w - 1.25 or ny < 0.25 or ny > h - 1.25:
                break
            if mask_data is not None and mask_data[int(ny)][int(nx)] < mask_threshold:
                break
            if use_stop and len(pts) >= stop_after_steps and stop_data[int(ny)][int(nx)] >= stop_threshold:  # type: ignore[index]
                break
            if use_strength and sample_bilinear_list(strength_data, w, h, nx, ny) < min_strength:  # type: ignore[arg-type]
                break
            if max_turn_deg is not None:
                if len(recent_dirs) >= turn_win_steps:
                    odx, ody = recent_dirs[0]
                    if vx2 * odx + vy2 * ody < cos_max_turn:
                        break
                elif vx2 * pdx + vy2 * pdy < 0.72:
                    break
            if not grid.is_clear(nx, ny, test_dist):
                break
            if hits_self(nx, ny, test_dist, pts, ignore_tail):
                break
            if existing and hits_self(nx, ny, test_dist, existing, ignore_tail):
                break
            pts.append((nx, ny))
            recent_dirs.append((vx2, vy2))
            cx, cy = nx, ny
            pdx, pdy = vx2, vy2
        return pts

    for sx, sy in seeds:
        if not (0.25 <= sx <= w - 1.25 and 0.25 <= sy <= h - 1.25):
            continue
        if mask_data is not None and mask_data[int(sy)][int(sx)] < mask_threshold:
            continue
        if use_strength and sample_bilinear_list(strength_data, w, h, sx, sy) < min_strength:  # type: ignore[arg-type]
            continue
        if not grid.is_clear(sx, sy, seed_dist):
            continue

        dir0 = sample_field_vec(cos_t, sin_t, sx, sy, w, h)
        fwd = integrate(sx, sy, 1.0, dir0, ())
        bwd = integrate(sx, sy, -1.0, dir0, fwd)
        bwd.reverse()
        poly = bwd + [(sx, sy)] + fwd
        if (len(poly) - 1) * step_size < min_length or len(poly) < 2:
            continue
        for px, py in poly:
            grid.insert(px, py)
        lines.append(poly)

    return lines


# ---------------------------------------------------------------------------
# Режим 1: Изолинии глубины + мягкая радиальная опора (Marching Squares)
# ---------------------------------------------------------------------------

def _interp_edge(
    x0: float, y0: float, v0: float, x1: float, y1: float, v1: float, level: float
) -> Point:
    dv = v1 - v0
    if abs(dv) < 1e-8:
        t = 0.5
    else:
        t = (level - v0) / dv
        t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    return x0 + t * (x1 - x0), y0 + t * (y1 - y0)


def marching_squares_level(
    field: np.ndarray,
    level: float,
    step_px: float,
) -> List[Tuple[Polyline, bool]]:
    """Извлекает открытые и замкнутые изолинии `field == level` с точной топологической сцепкой."""
    rows, cols = field.shape
    vals = field.tolist()
    EdgeKey = Tuple[int, int, int]
    edge_pts: Dict[EdgeKey, Point] = {}
    adj: Dict[EdgeKey, List[EdgeKey]] = {}

    def connect(a: EdgeKey, b: EdgeKey) -> None:
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)

    case_table: Dict[int, List[Tuple[int, int]]] = {
        1: [(3, 2)],
        2: [(2, 1)],
        3: [(3, 1)],
        4: [(0, 1)],
        6: [(0, 2)],
        7: [(3, 0)],
        8: [(0, 3)],
        9: [(0, 2)],
        11: [(0, 1)],
        12: [(3, 1)],
        13: [(2, 1)],
        14: [(3, 2)],
    }

    for r in range(rows - 1):
        row0, row1 = vals[r], vals[r + 1]
        y0, y1 = r * step_px, (r + 1) * step_px
        for c in range(cols - 1):
            v_tl, v_tr, v_br, v_bl = row0[c], row0[c + 1], row1[c + 1], row1[c]
            idx = 0
            if v_tl >= level:
                idx |= 8
            if v_tr >= level:
                idx |= 4
            if v_br >= level:
                idx |= 2
            if v_bl >= level:
                idx |= 1
            if idx == 0 or idx == 15:
                continue

            if idx == 5:
                center = 0.25 * (v_tl + v_tr + v_br + v_bl)
                pairs = [(0, 3), (2, 1)] if center >= level else [(0, 1), (3, 2)]
            elif idx == 10:
                center = 0.25 * (v_tl + v_tr + v_br + v_bl)
                pairs = [(0, 1), (3, 2)] if center >= level else [(0, 3), (2, 1)]
            else:
                pairs = case_table[idx]

            x0, x1 = c * step_px, (c + 1) * step_px
            keys = ((0, c, r), (1, c + 1, r), (0, c, r + 1), (1, c, r))

            for e_a, e_b in pairs:
                ka, kb = keys[e_a], keys[e_b]
                if ka not in edge_pts:
                    if e_a == 0:
                        edge_pts[ka] = _interp_edge(x0, y0, v_tl, x1, y0, v_tr, level)
                    elif e_a == 1:
                        edge_pts[ka] = _interp_edge(x1, y0, v_tr, x1, y1, v_br, level)
                    elif e_a == 2:
                        edge_pts[ka] = _interp_edge(x0, y1, v_bl, x1, y1, v_br, level)
                    else:
                        edge_pts[ka] = _interp_edge(x0, y0, v_tl, x0, y1, v_bl, level)
                if kb not in edge_pts:
                    if e_b == 0:
                        edge_pts[kb] = _interp_edge(x0, y0, v_tl, x1, y0, v_tr, level)
                    elif e_b == 1:
                        edge_pts[kb] = _interp_edge(x1, y0, v_tr, x1, y1, v_br, level)
                    elif e_b == 2:
                        edge_pts[kb] = _interp_edge(x0, y1, v_bl, x1, y1, v_br, level)
                    else:
                        edge_pts[kb] = _interp_edge(x0, y0, v_tl, x0, y1, v_bl, level)
                connect(ka, kb)

    visited = set()
    contours: List[Tuple[Polyline, bool]] = []

    def trace_from(start_key: EdgeKey) -> Tuple[Polyline, bool]:
        chain = [start_key]
        visited.add(start_key)
        cur = start_key
        prev: Optional[EdgeKey] = None
        closed = False
        while True:
            nxt: Optional[EdgeKey] = None
            for nb in adj.get(cur, []):
                if nb == prev:
                    continue
                if nb == start_key and len(chain) >= 3:
                    closed = True
                    nxt = None
                    break
                if nb not in visited:
                    nxt = nb
                    break
            if nxt is None:
                break
            visited.add(nxt)
            chain.append(nxt)
            prev = cur
            cur = nxt
        return [edge_pts[k] for k in chain], closed

    for k, nbs in adj.items():
        if len(nbs) == 1 and k not in visited:
            pts, is_closed = trace_from(k)
            if len(pts) >= 2:
                contours.append((pts, is_closed))
    for k in adj:
        if k not in visited:
            pts, is_closed = trace_from(k)
            if len(pts) >= 3:
                contours.append((pts, is_closed))
    return contours


def _compute_local_ribbon_width(
    tone: float,
    local_step: float,
    min_r: float,
    max_r: float,
    gap_ratio: float = 0.16,
    min_gap_px: float = 0.20,
) -> float:
    """
    Переводит тон (0..1) в толщину ленты строго пропорционально фактическому
    локальному расстоянию между соседними линиями (убирает и белые провалы,
    и слипание в монолитный чёрный).
    """
    local_min = max(0.20, local_step * min_r)
    gap_reserve = max(min_gap_px, local_step * gap_ratio)
    local_max = min(local_step * max_r, max(local_min, local_step - gap_reserve))
    return local_min + (local_max - local_min) * tone


def _build_monotonic_relief_field(
    d_smooth: np.ndarray,
    xs: np.ndarray,
    ys: np.ndarray,
    grid_step: int,
    cx: float,
    cy: float,
    relief_amp: float,
    depth_weight: float,
) -> np.ndarray:
    """
    Строит скалярное поле f(x, y) = -r + u(r, θ) с гарантированной радиальной
    монотонностью (∂f/∂r < 0 везде). Это математически исключает локальные
    максимумы/минимумы (пустые белые «островки» внутри петель) и седловые
    провалы между волнами волос.
    """
    h, w = d_smooth.shape
    rows, cols = len(ys), len(xs)
    gs = float(grid_step)

    # Строим регулярную сетку с постоянным шагом grid_step для точной интерполяции в полярные координаты
    n_reg_y = int(math.ceil((h - 1) / gs)) + 1
    n_reg_x = int(math.ceil((w - 1) / gs)) + 1
    ry = np.minimum(np.arange(n_reg_y, dtype=np.float32) * gs, float(h - 1))
    rx = np.minimum(np.arange(n_reg_x, dtype=np.float32) * gs, float(w - 1))
    d_reg = d_smooth[np.ix_(np.round(ry).astype(int), np.round(rx).astype(int))]
    d_center = sample_bilinear(d_smooth, cx, cy)
    u_cart = relief_amp * (d_reg - d_center)

    r_max = max(
        math.hypot(cx, cy),
        math.hypot(w - 1.0 - cx, cy),
        math.hypot(cx, h - 1.0 - cy),
        math.hypot(w - 1.0 - cx, h - 1.0 - cy),
    ) + 4.0
    n_r = max(32, int(math.ceil(r_max / gs)) + 2)
    dr = r_max / float(n_r - 1)
    n_theta = 720
    thetas = np.linspace(0.0, 2.0 * math.pi, n_theta, endpoint=False, dtype=np.float32)
    rs = np.linspace(0.0, r_max, n_r, dtype=np.float32)
    cos_t = np.cos(thetas)[None, :]
    sin_t = np.sin(thetas)[None, :]

    px = cx + rs[:, None] * cos_t
    py = cy + rs[:, None] * sin_t
    u_polar = map_coordinates(
        u_cart,
        [py / gs, px / gs],
        order=1,
        mode="nearest",
    ).astype(np.float32)
    # Мягкое круговое сглаживание перед ограничением наклона убирает лучевые микро-ступеньки
    u_polar = gaussian_filter1d(u_polar, sigma=1.8, axis=1, mode="wrap")

    dw = max(0.0, min(1.5, depth_weight))
    # Ограничение производной ∂u/∂r гарантирует ∂f/∂r ∈ [-(1+neg_slope), -(1-pos_slope)] < 0
    pos_slope = min(0.54, 0.22 + 0.44 * dw)
    neg_slope = min(0.70, 0.28 + 0.56 * dw)
    du = np.diff(u_polar, axis=0)
    du = np.clip(du, -neg_slope * dr, pos_slope * dr)

    u_mono = np.zeros_like(u_polar)
    u_mono[1:, :] = np.cumsum(du, axis=0)
    # Повторное круговое сглаживание сохраняет границу производной по выпуклости и убирает шов 0/2π
    u_mono = gaussian_filter1d(u_mono, sigma=1.4, axis=1, mode="wrap")

    grid_x, grid_y = np.meshgrid(xs, ys)
    rr = np.hypot(grid_x - cx, grid_y - cy)
    ang = np.mod(np.arctan2(grid_y - cy, grid_x - cx), 2.0 * math.pi)
    u_pad = np.pad(u_mono, ((0, 0), (2, 2)), mode="wrap")
    ir = rr / dr
    it = ang * (float(n_theta) / (2.0 * math.pi)) + 2.0
    u_back = map_coordinates(u_pad, [ir, it], order=1, mode="nearest").astype(np.float32)
    field = (-rr + u_back).astype(np.float32)
    assert field.shape == (rows, cols)
    return field


def build_contour_ribbons(
    depth: np.ndarray,
    darkness: np.ndarray,
    center: Tuple[float, float],
    step_px: float,
    depth_sigma: float,
    depth_weight: float,
    min_width_ratio: float,
    max_width_ratio: float,
    min_length: float,
    simplify_tol: float,
    scale: float,
    geoms_out: Optional[List[RibbonGeom]] = None,
    cache: Optional[DiskCache] = None,
    depth_sig: str = "",
) -> List[str]:
    h, w = depth.shape
    cx, cy = center
    grid_step = max(1, min(3, int(round(step_px * 0.28))))
    sample_step = max(0.8, min(1.8, step_px * 0.18))
    inv_gs = 1.0 / float(grid_step)

    min_r = max(0.04, min(0.60, min_width_ratio))
    max_r = max(min_r + 0.08, min(0.85, max_width_ratio))

    field_key = _cache_key(
        "contour_field",
        {
            "depth": depth_sig,
            "w": w,
            "h": h,
            "grid_step": grid_step,
            "depth_sigma": round(float(depth_sigma), 4),
            "depth_weight": round(float(depth_weight), 4),
            "cx": round(float(cx), 2),
            "cy": round(float(cy), 2),
        },
    )
    iso_key = _cache_key(
        "contour_iso",
        {
            "field": field_key,
            "step_px": round(float(step_px), 4),
            "sample_step": round(float(sample_step), 4),
            "min_length": round(float(min_length), 4),
        },
    )

    cached_iso = cache.load_pkl(iso_key) if cache is not None else None
    isolines: List[Tuple[Polyline, List[float], bool]]
    if cached_iso is not None:
        isolines = cached_iso
        if cache is not None:
            cache.log_hit("contour isolines", "изолинии contour")
    else:
        cached_field = cache.load_npz(field_key) if cache is not None else None
        if cached_field is not None and "field" in cached_field and "grad_mag" in cached_field:
            field = cached_field["field"]
            grad_mag = cached_field["grad_mag"]
            if cache is not None:
                cache.log_hit("contour relief field", "рельефное поле contour")
        else:
            d_smooth = gaussian_filter(depth, sigma=max(0.5, depth_sigma))
            ys = np.arange(0, h, grid_step, dtype=np.float32)
            xs = np.arange(0, w, grid_step, dtype=np.float32)
            if ys[-1] != h - 1:
                ys = np.append(ys, float(h - 1))
            if xs[-1] != w - 1:
                xs = np.append(xs, float(w - 1))

            relief_amp = depth_weight * (max(w, h) * 0.22)
            field = _build_monotonic_relief_field(
                d_smooth=d_smooth,
                xs=xs,
                ys=ys,
                grid_step=grid_step,
                cx=cx,
                cy=cy,
                relief_amp=relief_amp,
                depth_weight=depth_weight,
            )

            # Local isoline density |∇field| scales ribbon width across both compressed and stretched slopes
            grad_y, grad_x = np.gradient(field, ys, xs)
            grad_mag = np.hypot(grad_x, grad_y).astype(np.float32)
            grad_mag = gaussian_filter(grad_mag, sigma=0.9)
            if cache is not None:
                cache.save_npz(field_key, {"field": field, "grad_mag": grad_mag})

        g_rows, g_cols = grad_mag.shape
        grad_data = grad_mag.tolist()
        s_min, s_max = float(np.min(field)), float(np.max(field))
        levels = np.arange(s_min + step_px * 0.5, s_max, step_px)
        isolines = []
        for lvl in levels:
            for pts, is_closed in marching_squares_level(field, float(lvl), float(grid_step)):
                total_len = sum(
                    math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
                    for i in range(1, len(pts))
                )
                if is_closed and len(pts) >= 3:
                    total_len += math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1])
                if total_len < min_length:
                    continue

                smoothed = smooth_polyline(pts, is_closed, passes=1)
                resampled = resample_polyline(smoothed, is_closed, step=sample_step)
                clean: Polyline = [resampled[0]]
                for pt in resampled[1:]:
                    if math.hypot(pt[0] - clean[-1][0], pt[1] - clean[-1][1]) > 1e-3:
                        clean.append(pt)
                if is_closed and len(clean) > 2:
                    if math.hypot(clean[-1][0] - clean[0][0], clean[-1][1] - clean[0][1]) < 1e-3:
                        clean.pop()
                local_steps = [
                    min(
                        step_px * 2.3,
                        step_px / max(0.38, sample_bilinear_list(grad_data, g_cols, g_rows, x * inv_gs, y * inv_gs)),
                    )
                    for x, y in clean
                ]
                isolines.append((clean, local_steps, is_closed))
        if cache is not None:
            cache.save_pkl(iso_key, isolines)

    dark_data = darkness.tolist()
    paths: List[str] = []
    for clean, local_steps, is_closed in isolines:
        widths = [
            _compute_local_ribbon_width(sample_bilinear_list(dark_data, w, h, x, y), ls, min_r, max_r)
            for (x, y), ls in zip(clean, local_steps)
        ]
        if geoms_out is not None:
            geoms_out.append((clean, widths, is_closed))
        else:
            d_attr = widths_to_ribbon_d(clean, widths, is_closed, scale, simplify_tol)
            if d_attr:
                paths.append(d_attr)
    return paths


# ---------------------------------------------------------------------------
# Режим 2: Спираль с рельефной деформацией по глубине
# ---------------------------------------------------------------------------

def build_spiral_ribbons(
    depth: np.ndarray,
    darkness: np.ndarray,
    center: Tuple[float, float],
    step_px: float,
    depth_sigma: float,
    depth_warp: float,
    invert_warp: bool,
    min_width_ratio: float,
    max_width_ratio: float,
    min_length: float,
    simplify_tol: float,
    scale: float,
    geoms_out: Optional[List[RibbonGeom]] = None,
    cache: Optional[DiskCache] = None,
    depth_sig: str = "",
) -> List[str]:
    h, w = depth.shape
    cx, cy = center
    min_r = max(0.04, min(0.60, min_width_ratio))
    max_r = max(min_r + 0.08, min(0.85, max_width_ratio))
    sample_step = max(0.8, min(1.8, step_px * 0.18))

    spiral_key = _cache_key(
        "spiral_base",
        {
            "depth": depth_sig,
            "w": w,
            "h": h,
            "cx": round(float(cx), 2),
            "cy": round(float(cy), 2),
            "step_px": round(float(step_px), 4),
            "depth_sigma": round(float(depth_sigma), 4),
            "depth_warp": round(float(depth_warp), 4),
            "invert_warp": bool(invert_warp),
            "max_r": round(float(max_r), 4),
            "sample_step": round(float(sample_step), 4),
            "min_length": round(float(min_length), 4),
        },
    )

    cached_spiral = cache.load_pkl(spiral_key) if cache is not None else None
    clean_segments: List[Tuple[Polyline, List[float]]]
    if cached_spiral is not None:
        clean_segments = cached_spiral
        if cache is not None:
            cache.log_hit("spiral geometry", "геометрия spiral")
    else:
        d_smooth = gaussian_filter(depth, sigma=max(0.5, depth_sigma))
        d_center = sample_bilinear(d_smooth, cx, cy)
        d_data = d_smooth.tolist()

        corners = [(0.0, 0.0), (w - 1.0, 0.0), (0.0, h - 1.0), (w - 1.0, h - 1.0)]
        max_corner = max(math.hypot(px - cx, py - cy) for px, py in corners)
        warp_px = max(0.0, depth_warp) * step_px
        warp_sign = 1.0 if invert_warp else -1.0
        max_radius = max_corner + warp_px + step_px * 2.0

        angle_bins = 360
        prev_turn_r = [-1e9] * angle_bins
        pending: deque[Tuple[float, int, float]] = deque()
        min_gap = max(step_px * 0.52, step_px * max_r * 0.62)
        max_gap = step_px * 1.72

        margin = step_px * 1.5
        two_pi = 2.0 * math.pi
        commit_lag = 0.85 * two_pi
        r_base = max(0.8, step_px * 0.35)
        b_step = step_px / two_pi
        phi = r_base / b_step
        last_bin: Optional[int] = None
        last_r = r_base

        segments: List[Tuple[Polyline, List[float]]] = []
        current: Polyline = []
        current_gaps: List[float] = []

        while True:
            rb = b_step * phi
            if rb > max_radius:
                break

            while pending and (phi - pending[0][0]) >= commit_lag:
                _, pbi, pr = pending.popleft()
                if pr > prev_turn_r[pbi]:
                    prev_turn_r[pbi] = pr

            cos_p, sin_p = math.cos(phi), math.sin(phi)
            d_val = sample_bilinear_list(d_data, w, h, cx + rb * cos_p, cy + rb * sin_p)
            r_warped = rb + warp_sign * warp_px * (d_val - d_center)

            bin_idx = int((phi % two_pi) / two_pi * angle_bins) % angle_bins
            prev_r = prev_turn_r[bin_idx]
            if prev_r > -1e8:
                if r_warped < prev_r + min_gap:
                    r_warped = prev_r + min_gap
                elif r_warped > prev_r + max_gap:
                    r_warped = prev_r + max_gap
                turn_gap = max(min_gap, min(max_gap, r_warped - prev_r))
            else:
                turn_gap = step_px

            if last_bin is None:
                pending.append((phi, bin_idx, r_warped))
            else:
                span = (bin_idx - last_bin) % angle_bins
                if span == 0 or span >= angle_bins // 2:
                    pending.append((phi, bin_idx, r_warped))
                else:
                    for step_b in range(1, span + 1):
                        t_b = step_b / float(span)
                        bi = (last_bin + step_b) % angle_bins
                        pending.append((phi, bi, last_r + t_b * (r_warped - last_r)))

            last_bin = bin_idx
            last_r = r_warped

            x = cx + r_warped * cos_p
            y = cy + r_warped * sin_p
            if -margin <= x <= (w - 1.0 + margin) and -margin <= y <= (h - 1.0 + margin):
                current.append((x, y))
                current_gaps.append(turn_gap)
            elif len(current) >= 2:
                segments.append((current, current_gaps))
                current = []
                current_gaps = []

            phi += max(0.0008, min(0.18, sample_step / max(r_warped, step_px * 0.5)))

        if len(current) >= 2:
            segments.append((current, current_gaps))

        clean_segments = []
        for seg, gaps in segments:
            total_len = sum(
                math.hypot(seg[i][0] - seg[i - 1][0], seg[i][1] - seg[i - 1][1])
                for i in range(1, len(seg))
            )
            if total_len < min_length:
                continue
            smoothed = smooth_polyline(seg, closed=False, passes=1)
            clean: Polyline = []
            clean_gaps: List[float] = []
            for idx, pt in enumerate(smoothed):
                if not clean or math.hypot(pt[0] - clean[-1][0], pt[1] - clean[-1][1]) > 1e-3:
                    clean.append(pt)
                    clean_gaps.append(gaps[idx])
            clean_segments.append((clean, clean_gaps))
        if cache is not None:
            cache.save_pkl(spiral_key, clean_segments)

    dark_data = darkness.tolist()
    paths: List[str] = []
    for clean, clean_gaps in clean_segments:
        widths = [
            _compute_local_ribbon_width(
                sample_bilinear_list(dark_data, w, h, x, y),
                local_step,
                min_r,
                max_r,
            )
            for (x, y), local_step in zip(clean, clean_gaps)
        ]
        if geoms_out is not None:
            geoms_out.append((clean, widths, False))
        else:
            d_attr = widths_to_ribbon_d(clean, widths, False, scale, simplify_tol)
            if d_attr:
                paths.append(d_attr)
    return paths


# ---------------------------------------------------------------------------
# Режим 3: Классическая двойная штриховка (без выбивания светлых зон кожи)
# ---------------------------------------------------------------------------

def engraving_line_to_ribbons(
    line: Polyline,
    dark_data: List[List[float]],
    img_w: int,
    img_h: int,
    threshold: float,
    hairline_w: float,
    max_w: float,
    gamma: float,
    min_vis_w: float,
    sample_step: float,
    scale: float,
    simplify_tol: float,
    break_angle_deg: float = 0.0,
    geoms_out: Optional[List[RibbonGeom]] = None,
) -> List[str]:
    """
    Splits a streamline into variable-width ribbons.
    Lines remain continuous by default; passing break_angle_deg > 0 splits
    only sharp hairpin bends exceeding that angle over a short arc window.
    """
    pts = resample_polyline(line, closed=False, step=sample_step)
    if len(pts) < 2:
        return []

    denom = max(0.08, 1.0 - threshold)
    widths: List[float] = []
    for x, y in pts:
        d = sample_bilinear_list(dark_data, img_w, img_h, x, y)
        if d <= threshold:
            widths.append(0.0)
        else:
            t = min(1.0, (d - threshold) / denom)
            w_val = hairline_w + (max_w - hairline_w) * (t ** max(0.25, gamma))
            widths.append(w_val)

    out_paths: List[str] = []
    n = len(pts)
    break_mask = [False] * n

    # Optional sharp-bend break (disabled when break_angle_deg <= 0)
    if break_angle_deg > 0.0 and sample_step > 0.0 and n >= 6:
        eff_angle = max(5.0, min(120.0, break_angle_deg))
        win_px = max(4.5, min(8.5, sample_step * 6.0))
        half_w = max(2, int(round(0.5 * win_px / max(0.35, sample_step))))
        cos_bend = math.cos(math.radians(eff_angle))
        dirs: List[Tuple[float, float]] = []
        for idx in range(n - 1):
            dx = pts[idx + 1][0] - pts[idx][0]
            dy = pts[idx + 1][1] - pts[idx][1]
            ln = math.hypot(dx, dy)
            dirs.append((dx / ln, dy / ln) if ln > 1e-6 else (1.0, 0.0))
        if len(dirs) > 2 * half_w:
            for idx in range(half_w, len(dirs) - half_w):
                d1 = dirs[idx - half_w]
                d2 = dirs[idx + half_w]
                if d1[0] * d2[0] + d1[1] * d2[1] < cos_bend:
                    break_mask[idx] = True
            for idx in range(n):
                if break_mask[idx]:
                    widths[idx] = 0.0

    i = 0
    while i < n:
        if widths[i] < min_vis_w:
            i += 1
            continue
        j = i
        while j < n and widths[j] >= min_vis_w:
            j += 1
        s_idx = max(0, i - 1)
        e_idx = min(n, j + 1)
        sub_pts = pts[s_idx:e_idx]
        sub_w = list(widths[s_idx:e_idx])
        if len(sub_pts) >= 3:
            at_start_break = break_mask[s_idx]
            at_end_break = break_mask[e_idx - 1]
            start_taper = min(2 if at_start_break else 4, len(sub_w) // 2)
            end_taper = min(2 if at_end_break else 4, len(sub_w) // 2)
            for k in range(start_taper):
                factor = math.sin((k + 0.15) / float(start_taper + 0.5) * (math.pi * 0.5))
                sub_w[k] *= factor
            for k in range(end_taper):
                factor = math.sin((k + 0.15) / float(end_taper + 0.5) * (math.pi * 0.5))
                sub_w[-(k + 1)] *= factor
            if s_idx > 0 or not (
                sub_pts[0][0] <= 1.2
                or sub_pts[0][0] >= img_w - 2.2
                or sub_pts[0][1] <= 1.2
                or sub_pts[0][1] >= img_h - 2.2
            ):
                sub_w[0] = 0.0
            if e_idx < n or not (
                sub_pts[-1][0] <= 1.2
                or sub_pts[-1][0] >= img_w - 2.2
                or sub_pts[-1][1] <= 1.2
                or sub_pts[-1][1] >= img_h - 2.2
            ):
                sub_w[-1] = 0.0
            if geoms_out is not None:
                geoms_out.append((sub_pts, sub_w, False))
            else:
                d_attr = widths_to_ribbon_d(sub_pts, sub_w, False, scale, simplify_tol)
                if d_attr:
                    out_paths.append(d_attr)
        i = j + 1
    return out_paths


def build_engraving_ribbons(
    lum: np.ndarray,
    depth: np.ndarray,
    darkness: np.ndarray,
    step_px: float,
    depth_sigma: float,
    flow_sigma: float,
    flow_mix: float,
    cross_angle_deg: float,
    primary_threshold: float,
    cross_threshold: float,
    hairline_ratio: float,
    triple_hatch: bool,
    max_w_ratio: float,
    gamma: float,
    min_length: float,
    max_steps: int,
    simplify_tol: float,
    scale: float,
    rng: random.Random,
    break_angle_deg: float = 0.0,
    geoms_by_layer: Optional[List[Tuple[str, List[RibbonGeom]]]] = None,
    cache: Optional[DiskCache] = None,
    depth_sig: str = "",
    darkness_sig: str = "",
    seed_val: int = 42,
) -> List[Tuple[str, List[str]]]:
    h, w = lum.shape
    eff_flow = max(8.0, flow_sigma)
    eff_depth = max(8.0, depth_sigma)
    cross_rad = math.radians(max(15.0, min(75.0, cross_angle_deg)))

    field_key = _cache_key(
        "engraving_field",
        {
            "depth": depth_sig,
            "w": w,
            "h": h,
            "eff_depth": round(float(eff_depth), 4),
            "eff_flow": round(float(eff_flow), 4),
            "flow_mix": round(float(flow_mix), 4),
            "cross_angle_deg": round(float(cross_angle_deg), 4),
        },
    )
    cached_field = cache.load_npz(field_key) if cache is not None else None
    if cached_field is not None and "theta_1" in cached_field:
        theta_1 = cached_field["theta_1"]
        theta_2 = (theta_1 + cross_rad).astype(np.float32)
        if cache is not None:
            cache.log_hit("engraving flow field", "поле направлений engraving")
    else:
        theta_etf, _, _, _, _ = compute_structure_tensor_flow(lum, flow_sigma=eff_flow)
        theta_depth, _, _, _, _ = compute_depth_contour_field(
            depth, depth_sigma=eff_depth, smooth_sigma=max(12.0, eff_flow * 1.15)
        )
        macro_smooth = max(10.0, min(42.0, eff_flow * 0.9))
        theta_1, field_strength = blend_orientation_fields_with_strength(
            theta_depth,
            theta_etf,
            np.full_like(lum, float(np.clip(flow_mix, 0.0, 1.0))),
            smooth_sigma=macro_smooth,
        )
        low_coh = np.clip((0.42 - field_strength) / 0.42, 0.0, 1.0)
        if float(np.max(low_coh)) > 1e-3:
            theta_1 = blend_orientation_fields(
                theta_1, theta_depth, 1.0 - 0.85 * low_coh, smooth_sigma=4.0
            )
        theta_2 = (theta_1 + cross_rad).astype(np.float32)
        if cache is not None:
            cache.save_npz(field_key, {"theta_1": theta_1.astype(np.float32)})

    step_size = max(0.75, min(2.4, step_px * 0.32))
    sample_step = max(0.65, min(1.8, step_px * 0.25))
    max_w = step_px * max(0.2, min(0.95, max_w_ratio))
    hairline_w = step_px * max(0.0, min(0.25, hairline_ratio))
    min_vis_w = max(0.06, step_px * 0.018)
    dark_data = darkness.tolist()

    specs: List[Tuple[str, np.ndarray, float, float, float, Optional[List[List[float]]]]] = [
        ("layer-1-primary", theta_1, primary_threshold, 1.0, hairline_w, None),
        ("layer-2-secondary", theta_2, cross_threshold, 1.05, 0.0, dark_data),
    ]
    if triple_hatch:
        theta_3 = (theta_1 - cross_rad).astype(np.float32)
        specs.append(
            ("layer-3-tertiary", theta_3, min(0.88, cross_threshold + 0.34), 1.15, 0.0, dark_data)
        )

    layers_out: List[Tuple[str, List[str]]] = []
    for layer_id, field, thr, sp_mult, layer_hairline, mask_src in specs:
        layer_spacing = step_px * sp_mult
        trace_mask_thr = max(0.0, thr - 0.06) if mask_src is not None else 0.0
        lines_key = _cache_key(
            "engraving_lines",
            {
                "field": field_key,
                "layer": layer_id,
                "spacing": round(float(layer_spacing), 4),
                "step_size": round(float(step_size), 4),
                "min_length": round(float(max(min_length, step_px * 1.4)), 4),
                "max_steps": int(max_steps),
                "mask_thr": round(float(trace_mask_thr), 4) if mask_src is not None else None,
                "darkness": darkness_sig if mask_src is not None else None,
                "seed": int(seed_val),
            },
        )
        raw_lines = cache.load_pkl(lines_key) if cache is not None else None
        if raw_lines is not None:
            if cache is not None:
                cache.log_hit(f"{layer_id} streamlines", f"линии {layer_id}")
        else:
            layer_offset = {"layer-1-primary": 11, "layer-2-secondary": 29, "layer-3-tertiary": 47}.get(layer_id, 71)
            layer_rng = random.Random(seed_val + layer_offset)
            grid = SpatialHash(w, h, max(2.0, layer_spacing))
            raw_lines = trace_uniform_streamlines(
                theta=field,
                spacing=layer_spacing,
                grid=grid,
                seed_points=None,
                mask_data=mask_src,
                mask_threshold=trace_mask_thr,
                seed_ratio=0.82,
                test_ratio=0.56,
                step_size=step_size,
                min_length=max(min_length, step_px * 1.4),
                max_steps=max_steps,
                rng=layer_rng,
            )
            if mask_src is None:
                gap_lines = trace_uniform_streamlines(
                    theta=field,
                    spacing=layer_spacing,
                    grid=grid,
                    seed_points=None,
                    mask_data=None,
                    mask_threshold=0.0,
                    seed_ratio=0.78,
                    test_ratio=0.52,
                    step_size=step_size,
                    min_length=max(2.2, step_px * 0.9),
                    max_steps=max_steps,
                    rng=layer_rng,
                )
                raw_lines.extend(gap_lines)
            if cache is not None:
                cache.save_pkl(lines_key, raw_lines)

        ribbons: List[str] = []
        layer_geoms: Optional[List[RibbonGeom]] = [] if geoms_by_layer is not None else None
        for ln in raw_lines:
            ribbons.extend(
                engraving_line_to_ribbons(
                    line=ln,
                    dark_data=dark_data,
                    img_w=w,
                    img_h=h,
                    threshold=thr,
                    hairline_w=layer_hairline,
                    max_w=max_w,
                    gamma=gamma if layer_hairline > 0 else max(0.95, gamma + 0.15),
                    min_vis_w=min_vis_w,
                    sample_step=sample_step,
                    scale=scale,
                    simplify_tol=simplify_tol,
                    break_angle_deg=break_angle_deg,
                    geoms_out=layer_geoms,
                )
            )
        count_val = len(layer_geoms) if layer_geoms is not None else len(ribbons)
        print(f"      {layer_id}: {count_val}")
        if geoms_by_layer is not None and layer_geoms is not None:
            geoms_by_layer.append((layer_id, layer_geoms))
        layers_out.append((layer_id, ribbons))

    return layers_out


# ---------------------------------------------------------------------------
# Mode 5: Detailed procedural etching (clean highlights, adaptive spacing,
# edge-stopping boundaries & multi-scale Hessian ridge/valley curves)
# ---------------------------------------------------------------------------

def compute_hessian_ridges(
    lum: np.ndarray,
    sigmas: Sequence[float] = (1.0, 1.9, 3.2),
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Returns (valley_strength, valley_theta, ridge_strength, ridge_theta).
    Valleys = dark troughs (wrinkles, lashes, dark hair strands, grass blades).
    Ridges  = bright strands (light hair/fur/grass highlights over dark zones).
    """
    h, w = lum.shape
    best_val = np.zeros((h, w), dtype=np.float32)
    best_val_theta = np.zeros((h, w), dtype=np.float32)
    best_rid = np.zeros((h, w), dtype=np.float32)
    best_rid_theta = np.zeros((h, w), dtype=np.float32)

    for s in sigmas:
        s2 = float(s * s)
        hxx = (gaussian_filter(lum, sigma=s, order=(0, 2)) * s2).astype(np.float32)
        hyy = (gaussian_filter(lum, sigma=s, order=(2, 0)) * s2).astype(np.float32)
        hxy = (gaussian_filter(lum, sigma=s, order=(1, 1)) * s2).astype(np.float32)

        tr = hxx + hyy
        diff = hxx - hyy
        disc = np.sqrt(diff * diff + 4.0 * hxy * hxy)
        eig_a = 0.5 * (tr + disc)
        eig_b = 0.5 * (tr - disc)
        use_a = np.abs(eig_a) >= np.abs(eig_b)
        l1 = np.where(use_a, eig_a, eig_b)
        l2 = np.where(use_a, eig_b, eig_a)

        # Tangent along ridge/valley is perpendicular to max-curvature eigenvector
        theta_tan = (0.5 * np.arctan2(2.0 * hxy, diff) + (math.pi * 0.5)).astype(np.float32)

        val_s = np.maximum(0.0, l1 - 0.55 * np.abs(l2))
        rid_s = np.maximum(0.0, -l1 - 0.55 * np.abs(l2))

        mask_v = val_s > best_val
        best_val = np.where(mask_v, val_s, best_val)
        best_val_theta = np.where(mask_v, theta_tan, best_val_theta)

        mask_r = rid_s > best_rid
        best_rid = np.where(mask_r, rid_s, best_rid)
        best_rid_theta = np.where(mask_r, theta_tan, best_rid_theta)

    p_val = max(0.025, float(np.percentile(best_val, 98.5)))
    p_rid = max(0.025, float(np.percentile(best_rid, 98.5)))
    val_norm = np.clip(best_val / p_val, 0.0, 1.0).astype(np.float32)
    rid_norm = np.clip(best_rid / p_rid, 0.0, 1.0).astype(np.float32)
    return val_norm, best_val_theta, rid_norm, best_rid_theta


def extract_ridge_seeds(
    strength: np.ndarray,
    threshold: float,
    limit: int = 12000,
    mask_data: Optional[np.ndarray] = None,
    mask_threshold: float = 0.0,
) -> List[Point]:
    local_max = maximum_filter(strength, size=3)
    cond = (strength >= threshold) & (strength >= local_max - 1e-6)
    if mask_data is not None:
        cond &= mask_data >= mask_threshold
    ys, xs = np.nonzero(cond)
    if ys.size == 0:
        return []
    vals = strength[ys, xs]
    order = np.argsort(vals)[::-1]
    if order.size > limit:
        order = order[:limit]
    return [(float(xs[i]), float(ys[i])) for i in order]


def _ridge_line_to_ribbon(
    line: Polyline,
    strength_data: List[List[float]],
    img_w: int,
    img_h: int,
    min_w: float,
    max_w: float,
    sample_step: float,
    scale: float,
    simplify_tol: float,
    geoms_out: Optional[List[RibbonGeom]] = None,
) -> Optional[str]:
    pts = resample_polyline(line, closed=False, step=sample_step)
    n = len(pts)
    if n < 3:
        return None
    widths: List[float] = []
    for x, y in pts:
        st = sample_bilinear_list(strength_data, img_w, img_h, x, y)
        widths.append(min_w + (max_w - min_w) * min(1.0, max(0.0, st)))
    taper = min(4, n // 2)
    for k in range(taper):
        f = math.sin((k + 0.2) / float(taper + 0.6) * (math.pi * 0.5))
        widths[k] *= f
        widths[-(k + 1)] *= f
    widths[0] = 0.0
    widths[-1] = 0.0
    if geoms_out is not None:
        geoms_out.append((pts, widths, False))
        return None
    return widths_to_ribbon_d(pts, widths, False, scale, simplify_tol)


def build_detailed_ribbons(
    lum: np.ndarray,
    depth: np.ndarray,
    darkness: np.ndarray,
    step_px: float,
    depth_sigma: float,
    flow_sigma: float,
    cross_angle_deg: float,
    highlight_cut: float,
    ridge_strength_mult: float,
    include_light_ridges: bool,
    max_w_ratio: float,
    gamma: float,
    min_length: float,
    max_steps: int,
    simplify_tol: float,
    scale: float,
    geoms_by_layer: Optional[List[Tuple[str, List[RibbonGeom]]]] = None,
    cache: Optional[DiskCache] = None,
    depth_sig: str = "",
    darkness_sig: str = "",
    seed_val: int = 42,
) -> List[Tuple[str, List[str]]]:
    h, w = lum.shape
    eff_depth = max(5.0, depth_sigma)
    eff_flow = max(5.0, flow_sigma)
    cross_rad = math.radians(max(20.0, min(72.0, cross_angle_deg)))
    hl_cut = max(0.02, min(0.45, highlight_cut))
    r_mult = max(0.35, min(2.2, ridge_strength_mult))

    field_key = _cache_key(
        "detailed_fields",
        {
            "depth": depth_sig,
            "w": w,
            "h": h,
            "eff_depth": round(float(eff_depth), 4),
            "eff_flow": round(float(eff_flow), 4),
        },
    )
    cached_f = cache.load_npz(field_key) if cache is not None else None
    if cached_f is not None and "theta_macro" in cached_f:
        theta_macro = cached_f["theta_macro"]
        theta_fine = cached_f["theta_fine"]
        detail_energy = cached_f["detail_energy"]
        barrier = cached_f["barrier"]
        val_str = cached_f["val_str"]
        val_theta = cached_f["val_theta"]
        rid_str = cached_f["rid_str"]
        rid_theta = cached_f["rid_theta"]
        if cache is not None:
            cache.log_hit("detailed fields & Hessian ridges", "поля и хребты Гессиана (detailed)")
    else:
        theta_etf_macro, _, _, _, _ = compute_structure_tensor_flow(
            lum, flow_sigma=max(9.0, eff_flow * 1.45), grad_sigma=1.2
        )
        theta_etf_fine, coh_fine, ene_fine, fgx, fgy = compute_structure_tensor_flow(
            lum, flow_sigma=max(2.6, eff_flow * 0.42), grad_sigma=0.9
        )
        theta_depth, _, _, _, _ = compute_depth_contour_field(
            depth, depth_sigma=eff_depth, smooth_sigma=max(8.0, eff_flow * 1.1)
        )
        theta_macro, f_str = blend_orientation_fields_with_strength(
            theta_depth, theta_etf_macro, np.full_like(lum, 0.58), smooth_sigma=max(6.0, eff_flow * 0.9)
        )
        low_c = np.clip((0.36 - f_str) / 0.36, 0.0, 1.0)
        if float(np.max(low_c)) > 1e-3:
            theta_macro = blend_orientation_fields(theta_macro, theta_depth, 1.0 - 0.8 * low_c, smooth_sigma=3.5)

        w_fine = np.clip(ene_fine * 1.35, 0.0, 1.0) * (0.3 + 0.7 * coh_fine)
        theta_fine = blend_orientation_fields(theta_macro, theta_etf_fine, w_fine, smooth_sigma=1.4)

        edge_mag = np.hypot(fgx, fgy).astype(np.float32)
        p94 = max(1e-5, float(np.percentile(edge_mag, 94.0)))
        barrier = np.clip(edge_mag / p94, 0.0, 1.0).astype(np.float32)

        dog = np.abs(gaussian_filter(lum, sigma=0.8) - gaussian_filter(lum, sigma=2.8)).astype(np.float32)
        dog_p90 = max(1e-5, float(np.percentile(dog, 90.0)))
        detail_energy = np.clip(
            0.55 * (dog / dog_p90) + 0.45 * barrier, 0.0, 1.0
        )
        detail_energy = gaussian_filter(detail_energy, sigma=1.4).astype(np.float32)

        val_str, val_theta, rid_str, rid_theta = compute_hessian_ridges(lum, sigmas=(1.0, 1.9, 3.2))
        if cache is not None:
            cache.save_npz(
                field_key,
                {
                    "theta_macro": theta_macro.astype(np.float32),
                    "theta_fine": theta_fine.astype(np.float32),
                    "detail_energy": detail_energy,
                    "barrier": barrier,
                    "val_str": val_str,
                    "val_theta": val_theta,
                    "rid_str": rid_str,
                    "rid_theta": rid_theta,
                },
            )

    dark_data = darkness.tolist()
    barrier_data = barrier.tolist()
    val_data = val_str.tolist()
    rid_data = rid_str.tolist()

    # Pre-smoothed dark surroundings mask so bright knockout strands only appear over dark zones
    bg_dark_mask = gaussian_filter(darkness, sigma=2.6).astype(np.float32)

    step_size = max(0.7, min(2.0, step_px * 0.28))
    sample_step = max(0.6, min(1.6, step_px * 0.22))
    min_vis_w = max(0.06, step_px * 0.018)
    max_w_base = step_px * max(0.22, min(0.88, max_w_ratio))

    layers_out: List[Tuple[str, List[str]]] = []

    def _get_or_trace_lines(
        tag: str,
        field: np.ndarray,
        spacing: float,
        mask_src: Optional[List[List[float]]],
        mask_thr: float,
        seed_pts: Optional[Sequence[Point]],
        stop_src: Optional[List[List[float]]],
        stop_thr: float,
        min_len: float,
        max_st: int,
        seed_ratio: float,
        test_ratio: float,
        max_turn: Optional[float],
        turn_win: float,
        seed_off: int,
        uses_darkness: bool,
    ) -> List[Polyline]:
        l_key = _cache_key(
            "detailed_lines",
            {
                "field": field_key,
                "tag": tag,
                "sp": round(float(spacing), 4),
                "mthr": round(float(mask_thr), 4) if mask_src is not None else None,
                "dark": darkness_sig if uses_darkness else None,
                "sthr": round(float(stop_thr), 4) if stop_src is not None else None,
                "mlen": round(float(min_len), 4),
                "mst": int(max_st),
                "rmult": round(float(r_mult), 3) if seed_pts is not None else None,
                "seed": int(seed_val),
            },
        )
        cached_ln = cache.load_pkl(l_key) if cache is not None else None
        if cached_ln is not None:
            if cache is not None:
                cache.log_hit(f"{tag} lines", f"линии {tag}")
            return cached_ln
        grid = SpatialHash(w, h, max(1.6, spacing))
        res = trace_uniform_streamlines(
            theta=field,
            spacing=spacing,
            grid=grid,
            seed_points=seed_pts,
            mask_data=mask_src,
            mask_threshold=mask_thr,
            seed_ratio=seed_ratio,
            test_ratio=test_ratio,
            step_size=max(0.6, min(step_size, spacing * 0.34)),
            min_length=min_len,
            max_steps=max_st,
            rng=random.Random(seed_val + seed_off),
            max_turn_deg=max_turn,
            turn_window_px=turn_win,
            stop_data=stop_src,
            stop_threshold=stop_thr,
            stop_after_steps=3,
        )
        if cache is not None:
            cache.save_pkl(l_key, res)
        return res

    # 1) Macro form shading: airy sweeping arcs, clean pure white highlights, stops at strong boundaries
    macro_sp = step_px * 1.15
    macro_lines = _get_or_trace_lines(
        tag="layer-1-form",
        field=theta_macro,
        spacing=macro_sp,
        mask_src=dark_data,
        mask_thr=max(0.02, hl_cut - 0.03),
        seed_pts=None,
        stop_src=barrier_data,
        stop_thr=0.88,
        min_len=max(min_length, step_px * 1.6),
        max_st=max_steps,
        seed_ratio=0.84,
        test_ratio=0.58,
        max_turn=46.0,
        turn_win=max(6.0, step_px * 2.0),
        seed_off=101,
        uses_darkness=True,
    )
    ribbons_1: List[str] = []
    geoms_1: Optional[List[RibbonGeom]] = [] if geoms_by_layer is not None else None
    for ln in macro_lines:
        ribbons_1.extend(
            engraving_line_to_ribbons(
                ln, dark_data, w, h, hl_cut, 0.0, max_w_base * 0.92,
                gamma, min_vis_w, sample_step, scale, simplify_tol, 0.0, geoms_1
            )
        )
    print(f"      layer-1-form: {len(geoms_1) if geoms_1 is not None else len(ribbons_1)}")
    if geoms_by_layer is not None and geoms_1 is not None:
        geoms_by_layer.append(("layer-1-form", geoms_1))
    layers_out.append(("layer-1-form", ribbons_1))

    # 2) Adaptive fine detail pass: tight strokes strictly inside textured/detailed zones
    fine_mask = ((detail_energy >= 0.42) & (darkness >= hl_cut * 0.85)).astype(np.float32).tolist()
    fine_sp = max(1.5, step_px * 0.58)
    fine_lines = _get_or_trace_lines(
        tag="layer-1b-fine-detail",
        field=theta_fine,
        spacing=fine_sp,
        mask_src=fine_mask,
        mask_thr=0.5,
        seed_pts=None,
        stop_src=barrier_data,
        stop_thr=0.94,
        min_len=max(2.6, step_px * 0.9),
        max_st=max(36, int(round(max_steps * 0.35))),
        seed_ratio=0.82,
        test_ratio=0.56,
        max_turn=50.0,
        turn_win=max(4.5, step_px * 1.3),
        seed_off=202,
        uses_darkness=True,
    )
    ribbons_1b: List[str] = []
    geoms_1b: Optional[List[RibbonGeom]] = [] if geoms_by_layer is not None else None
    for ln in fine_lines:
        ribbons_1b.extend(
            engraving_line_to_ribbons(
                ln, dark_data, w, h, max(0.06, hl_cut * 0.92), 0.0, fine_sp * 0.68,
                max(0.88, gamma), min_vis_w, sample_step, scale, simplify_tol, 0.0, geoms_1b
            )
        )
    print(f"      layer-1b-fine-detail: {len(geoms_1b) if geoms_1b is not None else len(ribbons_1b)}")
    if geoms_by_layer is not None and geoms_1b is not None:
        geoms_by_layer.append(("layer-1b-fine-detail", geoms_1b))
    layers_out.append(("layer-1b-fine-detail", ribbons_1b))

    # 3) Mid-deep shadow cross-hatch with edge-stopping
    theta_cross = (theta_macro + cross_rad).astype(np.float32)
    cross_thr = max(0.46, min(0.72, hl_cut + 0.38))
    cross_sp = step_px * 1.05
    cross_lines = _get_or_trace_lines(
        tag="layer-2-cross",
        field=theta_cross,
        spacing=cross_sp,
        mask_src=dark_data,
        mask_thr=max(0.35, cross_thr - 0.06),
        seed_pts=None,
        stop_src=barrier_data,
        stop_thr=0.88,
        min_len=max(min_length, step_px * 1.1),
        max_st=max_steps,
        seed_ratio=0.84,
        test_ratio=0.58,
        max_turn=45.0,
        turn_win=max(5.5, step_px * 1.8),
        seed_off=303,
        uses_darkness=True,
    )
    ribbons_2: List[str] = []
    geoms_2: Optional[List[RibbonGeom]] = [] if geoms_by_layer is not None else None
    for ln in cross_lines:
        ribbons_2.extend(
            engraving_line_to_ribbons(
                ln, dark_data, w, h, cross_thr, 0.0, max_w_base * 0.78,
                max(0.95, gamma + 0.12), min_vis_w, sample_step, scale, simplify_tol, 0.0, geoms_2
            )
        )
    print(f"      layer-2-cross: {len(geoms_2) if geoms_2 is not None else len(ribbons_2)}")
    if geoms_by_layer is not None and geoms_2 is not None:
        geoms_by_layer.append(("layer-2-cross", geoms_2))
    layers_out.append(("layer-2-cross", ribbons_2))

    # 4) Deep shadow core accent hatch
    theta_deep = (theta_macro - cross_rad).astype(np.float32)
    deep_thr = max(0.70, min(0.88, cross_thr + 0.24))
    deep_sp = max(1.9, step_px * 0.90)
    deep_lines = _get_or_trace_lines(
        tag="layer-3-deep-cross",
        field=theta_deep,
        spacing=deep_sp,
        mask_src=dark_data,
        mask_thr=max(0.60, deep_thr - 0.05),
        seed_pts=None,
        stop_src=barrier_data,
        stop_thr=0.94,
        min_len=max(3.0, step_px * 0.9),
        max_st=max(40, int(round(max_steps * 0.45))),
        seed_ratio=0.84,
        test_ratio=0.58,
        max_turn=45.0,
        turn_win=max(5.0, step_px * 1.5),
        seed_off=404,
        uses_darkness=True,
    )
    ribbons_3: List[str] = []
    geoms_3: Optional[List[RibbonGeom]] = [] if geoms_by_layer is not None else None
    for ln in deep_lines:
        ribbons_3.extend(
            engraving_line_to_ribbons(
                ln, dark_data, w, h, deep_thr, 0.0, max_w_base * 0.68,
                max(1.0, gamma + 0.18), min_vis_w, sample_step, scale, simplify_tol, 0.0, geoms_3
            )
        )
    print(f"      layer-3-deep-cross: {len(geoms_3) if geoms_3 is not None else len(ribbons_3)}")
    if geoms_by_layer is not None and geoms_3 is not None:
        geoms_by_layer.append(("layer-3-deep-cross", geoms_3))
    layers_out.append(("layer-3-deep-cross", ribbons_3))

    # 5) Dedicated dark Hessian valley curves (wrinkles, lashes, dark hair strands, grass blades, fur)
    val_thr = max(0.14, min(0.68, 0.30 * r_mult))
    val_seeds = extract_ridge_seeds(val_str, threshold=val_thr, limit=14000)
    val_sp = max(1.6, step_px * 0.72)
    val_lines = _get_or_trace_lines(
        tag="layer-4-valleys",
        field=val_theta,
        spacing=val_sp,
        mask_src=val_data,
        mask_thr=max(0.08, val_thr * 0.58),
        seed_pts=val_seeds,
        stop_src=None,
        stop_thr=1.0,
        min_len=max(4.5, step_px * 1.3),
        max_st=max(60, int(round(max_steps * 0.65))),
        seed_ratio=0.80,
        test_ratio=0.52,
        max_turn=38.0,
        turn_win=max(4.5, step_px * 1.35),
        seed_off=505,
        uses_darkness=False,
    )
    ribbons_4: List[str] = []
    geoms_4: Optional[List[RibbonGeom]] = [] if geoms_by_layer is not None else None
    val_min_w = max(0.22, step_px * 0.08)
    val_max_w = max(0.85, step_px * 0.42)
    for ln in val_lines:
        d_attr = _ridge_line_to_ribbon(
            ln, val_data, w, h, val_min_w, val_max_w, sample_step, scale, simplify_tol, geoms_4
        )
        if d_attr:
            ribbons_4.append(d_attr)
    print(f"      layer-4-valleys: {len(geoms_4) if geoms_4 is not None else len(ribbons_4)}")
    if geoms_by_layer is not None and geoms_4 is not None:
        geoms_by_layer.append(("layer-4-valleys", geoms_4))
    layers_out.append(("layer-4-valleys", ribbons_4))

    # 6) Bright highlight hair/fur/grass strands drawn over dark shadows (mono mode only)
    if include_light_ridges and geoms_by_layer is None:
        rid_thr = max(0.18, min(0.72, 0.36 * r_mult))
        rid_seeds = extract_ridge_seeds(
            rid_str, threshold=rid_thr, limit=8000, mask_data=bg_dark_mask, mask_threshold=0.56
        )
        rid_sp = max(2.2, step_px * 0.95)
        rid_lines = _get_or_trace_lines(
            tag="layer-5-light-ridges",
            field=rid_theta,
            spacing=rid_sp,
            mask_src=rid_data,
            mask_thr=max(0.10, rid_thr * 0.52),
            seed_pts=rid_seeds,
            stop_src=None,
            stop_thr=1.0,
            min_len=max(5.5, step_px * 1.8),
            max_st=max(60, int(round(max_steps * 0.55))),
            seed_ratio=0.82,
            test_ratio=0.55,
            max_turn=38.0,
            turn_win=max(4.5, step_px * 1.35),
            seed_off=606,
            uses_darkness=True,
        )
        ribbons_5: List[str] = []
        r_min_w = max(0.24, step_px * 0.08)
        r_max_w = max(0.75, step_px * 0.32)
        for ln in rid_lines:
            # Verify strand sits on a genuinely dark surround so it reads as bright hair/fur over shadow
            mid_pt = ln[len(ln) // 2]
            if sample_bilinear(bg_dark_mask, mid_pt[0], mid_pt[1]) < 0.54:
                continue
            d_attr = _ridge_line_to_ribbon(
                ln, rid_data, w, h, r_min_w, r_max_w, sample_step, scale, simplify_tol, None
            )
            if d_attr:
                ribbons_5.append(d_attr)
        print(f"      layer-5-light-ridges: {len(ribbons_5)}")
        layers_out.append(("layer-5-light-ridges", ribbons_5))

    return layers_out


# ---------------------------------------------------------------------------
# Режим 4: Плоттерный (ETF + штрих-пунктирная модуляция + контуры)
# ---------------------------------------------------------------------------

def extract_contour_seeds(
    grad_x: np.ndarray,
    grad_y: np.ndarray,
    percentile: float,
) -> List[Point]:
    h, w = grad_x.shape
    mag = np.hypot(grad_x, grad_y)
    thr = float(np.percentile(mag, max(50.0, min(99.5, percentile))))
    if thr < 1e-6:
        return []

    candidates: List[Tuple[float, float, float]] = []
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            m = float(mag[y, x])
            if m < thr:
                continue
            gx, gy = float(grad_x[y, x]), float(grad_y[y, x])
            ang = (math.degrees(math.atan2(gy, gx)) + 180.0) % 180.0
            if ang < 22.5 or ang >= 157.5:
                m1, m2 = float(mag[y, x - 1]), float(mag[y, x + 1])
            elif ang < 67.5:
                m1, m2 = float(mag[y - 1, x - 1]), float(mag[y + 1, x + 1])
            elif ang < 112.5:
                m1, m2 = float(mag[y - 1, x]), float(mag[y + 1, x])
            else:
                m1, m2 = float(mag[y - 1, x + 1]), float(mag[y + 1, x - 1])
            if m >= m1 and m >= m2:
                candidates.append((m, float(x), float(y)))

    candidates.sort(key=lambda item: item[0], reverse=True)
    return [(x, y) for _, x, y in candidates]


def dash_modulate_line(
    line: Polyline,
    dark_data: List[List[float]],
    img_w: int,
    img_h: int,
    cycle_len: float,
    solid_threshold: float,
    min_dash_len: float,
    rng: random.Random,
    detail_data: Optional[List[List[float]]] = None,
) -> List[Polyline]:
    pts = resample_polyline(line, closed=False, step=1.0)
    if len(pts) < 2:
        return []

    out: List[Polyline] = []
    pen_down = rng.random() < 0.5
    accum = rng.random() * (cycle_len * 0.6)
    cur_seg: Polyline = []

    for i, (x, y) in enumerate(pts):
        d = sample_bilinear_list(dark_data, img_w, img_h, x, y)
        det = sample_bilinear_list(detail_data, img_w, img_h, x, y) if detail_data is not None else 0.0
        # В деталях укорачиваем цикл штрихов на коже, но не осветляем глубокие тени (зрачок, ресницы, брови)
        local_cycle = cycle_len / (1.0 + 1.15 * det)
        local_min_dash = max(0.9, min_dash_len / (1.0 + 0.55 * det))
        eff_solid = max(0.45, solid_threshold - (0.04 if d > 0.74 else 0.0))

        if d >= eff_solid:
            if not pen_down:
                pen_down = True
                accum = 0.0
            cur_seg.append((x, y))
            continue

        ratio = max(0.0, min(1.0, d / max(0.1, eff_solid)))
        dash_target = max(local_min_dash, local_cycle * (0.14 + 0.78 * (ratio ** 0.9)))
        gap_floor = max(1.1, 1.6 / (1.0 + 0.4 * det))
        gap_target = max(gap_floor, local_cycle * (0.86 - 0.70 * (ratio ** 0.9)))
        step_d = math.hypot(x - pts[i - 1][0], y - pts[i - 1][1]) if i > 0 else 0.0
        accum += step_d

        if pen_down:
            cur_seg.append((x, y))
            if accum >= dash_target:
                if len(cur_seg) >= 2:
                    out.append(cur_seg)
                cur_seg = []
                pen_down = False
                accum = 0.0
        elif accum >= gap_target:
            pen_down = True
            accum = 0.0
            cur_seg = [(x, y)]

    if len(cur_seg) >= 2:
        out.append(cur_seg)
    return out


def sort_polylines_nearest(lines: List[Polyline]) -> List[Polyline]:
    n = len(lines)
    if n <= 2:
        return lines
    remaining = list(range(n))
    starts = [ln[0] for ln in lines]
    ends = [ln[-1] for ln in lines]
    ordered: List[Polyline] = []
    cur_idx = remaining.pop(0)
    ordered.append(lines[cur_idx])
    cur_x, cur_y = ends[cur_idx]

    while remaining:
        best_pos = 0
        best_reverse = False
        best_d2 = float("inf")
        for pos, idx in enumerate(remaining):
            sx, sy = starts[idx]
            ds = (sx - cur_x) ** 2 + (sy - cur_y) ** 2
            if ds < best_d2:
                best_d2 = ds
                best_pos = pos
                best_reverse = False
            ex, ey = ends[idx]
            de = (ex - cur_x) ** 2 + (ey - cur_y) ** 2
            if de < best_d2:
                best_d2 = de
                best_pos = pos
                best_reverse = True
        nxt_idx = remaining.pop(best_pos)
        ln = lines[nxt_idx]
        if best_reverse:
            ln = list(reversed(ln))
        ordered.append(ln)
        cur_x, cur_y = ln[-1]
    return ordered


def build_plotter_layers(
    lum: np.ndarray,
    depth: np.ndarray,
    darkness: np.ndarray,
    step_px: float,
    depth_sigma: float,
    flow_sigma: float,
    dash_cycle_mult: float,
    solid_threshold: float,
    use_contours: bool,
    contour_percentile: float,
    use_shadow_fill: bool,
    use_sort: bool,
    min_length: float,
    max_steps: int,
    simplify_tol: float,
    rng: random.Random,
    cache: Optional[DiskCache] = None,
    depth_sig: str = "",
    darkness_sig: str = "",
    seed_val: int = 42,
) -> Tuple[List[Tuple[str, List[Polyline]]], np.ndarray, np.ndarray, np.ndarray]:
    h, w = lum.shape
    field_key = _cache_key(
        "plotter_field",
        {
            "depth": depth_sig,
            "w": w,
            "h": h,
            "depth_sigma": round(float(depth_sigma), 4),
            "flow_sigma": round(float(flow_sigma), 4),
        },
    )
    cached_field = cache.load_npz(field_key) if cache is not None else None
    if cached_field is not None and "theta_flow" in cached_field:
        theta_flow = cached_field["theta_flow"]
        theta_contour_etf = cached_field["theta_contour_etf"]
        cgx = cached_field["cgx"]
        cgy = cached_field["cgy"]
        edge_mag = cached_field["edge_mag"]
        detail_norm = cached_field["detail_norm"]
        nx = cached_field["nx"]
        ny = cached_field["ny"]
        nz = cached_field["nz"]
        if cache is not None:
            cache.log_hit("plotter ETF + depth field", "поле направлений plotter")
    else:
        theta_shade_etf, coherence, energy, _, _ = compute_structure_tensor_flow(
            lum, flow_sigma=max(2.6, flow_sigma * 1.35), grad_sigma=1.15
        )
        theta_contour_etf, _, _, cgx, cgy = compute_structure_tensor_flow(
            lum, flow_sigma=max(2.0, flow_sigma), grad_sigma=1.6
        )
        theta_depth, nx, ny, nz, _ = compute_depth_contour_field(
            depth, depth_sigma=max(1.2, depth_sigma), smooth_sigma=4.8
        )

        w_img = np.clip(energy * 1.15, 0.0, 1.0) * (0.20 + 0.80 * coherence) * coherence
        theta_flow = blend_orientation_fields(theta_shade_etf, theta_depth, w_img, smooth_sigma=2.2)

        edge_mag = np.hypot(cgx, cgy).astype(np.float32)
        det_p92 = float(np.percentile(edge_mag, 92.0))
        detail_norm = np.clip(edge_mag / (det_p92 + 1e-6), 0.0, 1.0)
        detail_norm = gaussian_filter(detail_norm, sigma=1.2).astype(np.float32)
        if cache is not None:
            cache.save_npz(
                field_key,
                {
                    "theta_flow": theta_flow.astype(np.float32),
                    "theta_contour_etf": theta_contour_etf.astype(np.float32),
                    "cgx": cgx.astype(np.float32),
                    "cgy": cgy.astype(np.float32),
                    "edge_mag": edge_mag,
                    "detail_norm": detail_norm,
                    "nx": nx.astype(np.float32),
                    "ny": ny.astype(np.float32),
                    "nz": nz.astype(np.float32),
                },
            )

    dark_data = darkness.tolist()
    detail_data = detail_norm.tolist()

    step_size = max(0.8, min(1.8, step_px * 0.25))
    cycle_len = max(4.0, step_px * max(1.1, dash_cycle_mult))
    min_dash_len = max(1.0, step_px * 0.20)

    layers_out: List[Tuple[str, List[Polyline]]] = []

    print(_tr(cache.lang if cache else "en", "[3/4] Tracing ETF lines, shadow cross-hatch and major contours...", "[3/4] Трассировка линий ETF, теневой перекрёстный штрих и крупные контуры..."))
    base_key = _cache_key(
        "plotter_base",
        {
            "field": field_key,
            "step_px": round(float(step_px), 4),
            "step_size": round(float(step_size), 4),
            "min_length": round(float(min_length), 4),
            "max_steps": int(max_steps),
            "use_sort": bool(use_sort),
            "seed": int(seed_val),
        },
    )
    base_lines = cache.load_pkl(base_key) if cache is not None else None
    if base_lines is not None:
        if cache is not None:
            cache.log_hit("layer-1-etf-shading base lines", "базовые линии layer-1-etf-shading")
    else:
        primary_grid = SpatialHash(w, h, max(2.0, step_px))
        base_lines = trace_uniform_streamlines(
            theta=theta_flow,
            spacing=step_px,
            grid=primary_grid,
            seed_points=None,
            mask_data=None,
            mask_threshold=0.0,
            seed_ratio=0.80,
            test_ratio=0.56,
            step_size=step_size,
            min_length=max(min_length, step_px * 1.0),
            max_steps=max_steps,
            rng=random.Random(seed_val + 101),
        )
        if use_sort and len(base_lines) <= 4000:
            base_lines = sort_polylines_nearest(base_lines)
        if cache is not None:
            cache.save_pkl(base_key, base_lines)

    dashed_primary: List[Polyline] = []
    for ln in base_lines:
        for seg in dash_modulate_line(
            ln, dark_data, w, h, cycle_len, solid_threshold, min_dash_len, rng, detail_data=detail_data
        ):
            dashed_primary.append(rdp_simplify(seg, simplify_tol))
    print(f"      layer-1-etf-shading: {len(dashed_primary)}")
    layers_out.append(("layer-1-etf-shading", dashed_primary))

    if use_shadow_fill:
        shadow_key = _cache_key(
            "plotter_shadow",
            {
                "field": field_key,
                "darkness": darkness_sig,
                "step_px": round(float(step_px), 4),
                "solid_threshold": round(float(solid_threshold), 4),
                "max_steps": int(max_steps),
                "simplify_tol": round(float(simplify_tol), 4),
                "use_sort": bool(use_sort),
                "seed": int(seed_val),
            },
        )
        cached_sh = cache.load_pkl(shadow_key) if cache is not None else None
        if cached_sh is not None:
            shadow_simp, deep_simp = cached_sh
            if cache is not None:
                cache.log_hit("shadow fill & deep cross-hatch", "теневой слой и перекрёстный штрих")
        else:
            shadow_sp = max(1.7, step_px * 0.44)
            shadow_grid = SpatialHash(w, h, shadow_sp)
            shadow_thr = max(0.56, solid_threshold - 0.10)
            shadow_lines = trace_uniform_streamlines(
                theta=theta_flow,
                spacing=shadow_sp,
                grid=shadow_grid,
                seed_points=None,
                mask_data=dark_data,
                mask_threshold=shadow_thr,
                seed_ratio=0.84,
                test_ratio=0.58,
                step_size=max(0.65, step_size * 0.78),
                min_length=max(2.6, step_px * 0.65),
                max_steps=max_steps,
                rng=random.Random(seed_val + 202),
            )
            shadow_simp = [rdp_simplify(ln, simplify_tol) for ln in shadow_lines]
            if use_sort and len(shadow_simp) <= 3500:
                shadow_simp = sort_polylines_nearest(shadow_simp)

            deep_sp = max(1.8, step_px * 0.50)
            deep_grid = SpatialHash(w, h, deep_sp)
            theta_cross = (theta_flow + math.radians(52.0)).astype(np.float32)
            deep_lines = trace_uniform_streamlines(
                theta=theta_cross,
                spacing=deep_sp,
                grid=deep_grid,
                seed_points=None,
                mask_data=dark_data,
                mask_threshold=min(0.88, max(0.72, solid_threshold + 0.08)),
                seed_ratio=0.84,
                test_ratio=0.58,
                step_size=max(0.65, step_size * 0.78),
                min_length=max(2.4, step_px * 0.6),
                max_steps=max(40, int(round(max_steps * 0.35))),
                rng=random.Random(seed_val + 303),
            )
            deep_simp = [rdp_simplify(ln, simplify_tol) for ln in deep_lines]
            if use_sort and len(deep_simp) <= 3000:
                deep_simp = sort_polylines_nearest(deep_simp)
            if cache is not None:
                cache.save_pkl(shadow_key, (shadow_simp, deep_simp))

        print(f"      layer-2-shadow-fill: {len(shadow_simp)}")
        layers_out.append(("layer-2-shadow-fill", shadow_simp))
        print(f"      layer-2b-deep-cross: {len(deep_simp)}")
        layers_out.append(("layer-2b-deep-cross", deep_simp))

    if use_contours:
        cnt_key = _cache_key(
            "plotter_contours",
            {
                "field": field_key,
                "step_px": round(float(step_px), 4),
                "pct": round(float(contour_percentile), 3),
                "max_steps": int(max_steps),
                "simplify_tol": round(float(simplify_tol), 4),
                "use_sort": bool(use_sort),
                "seed": int(seed_val),
            },
        )
        contour_simp = cache.load_pkl(cnt_key) if cache is not None else None
        if contour_simp is not None:
            if cache is not None:
                cache.log_hit("layer-3-contours", "контуры layer-3-contours")
        else:
            edge_seeds = extract_contour_seeds(cgx, cgy, contour_percentile)
            edge_thr = float(np.percentile(edge_mag, max(50.0, contour_percentile - 4.0)))
            edge_mask = (edge_mag / (edge_thr + 1e-6)).tolist()
            contour_spacing = max(2.8, step_px * 0.95)
            contour_grid = SpatialHash(w, h, contour_spacing)
            contour_lines = trace_uniform_streamlines(
                theta=theta_contour_etf,
                spacing=contour_spacing,
                grid=contour_grid,
                seed_points=edge_seeds[:14000],
                mask_data=edge_mask,
                mask_threshold=0.82,
                seed_ratio=0.88,
                test_ratio=0.64,
                step_size=max(0.8, step_size * 0.85),
                min_length=max(7.0, step_px * 1.6),
                max_steps=max_steps,
                rng=random.Random(seed_val + 404),
                max_turn_deg=32.0,
                turn_window_px=max(5.0, step_px * 1.3),
            )
            contour_simp = [rdp_simplify(ln, simplify_tol) for ln in contour_lines]
            if use_sort and len(contour_simp) <= 3000:
                contour_simp = sort_polylines_nearest(contour_simp)
            if cache is not None:
                cache.save_pkl(cnt_key, contour_simp)

        print(f"      layer-3-contours: {len(contour_simp)}")
        layers_out.append(("layer-3-contours", contour_simp))

    return layers_out, nx, ny, nz


# ---------------------------------------------------------------------------
# Запись SVG (пиксели по умолчанию, миллиметры при указании --width-mm)
# ---------------------------------------------------------------------------

def _svg_header_dims(img_w: int, img_h: int, width_mm: Optional[float]) -> Tuple[str, str, float, float]:
    if width_mm is not None and width_mm > 0:
        scale = width_mm / float(img_w)
        h_val = img_h * scale
        return f"{width_mm:.2f}mm", f"{h_val:.2f}mm", scale, h_val
    return f"{img_w}", f"{img_h}", 1.0, float(img_h)


def write_ribbon_svg(
    output_path: Path,
    layers: Sequence[Tuple[str, Sequence[str]]],
    img_w: int,
    img_h: int,
    width_mm: Optional[float],
    fill_color: str,
    bg_color: str,
    transparent_bg: bool,
    layer_colors: Optional[Dict[str, str]] = None,
) -> int:
    w_attr, h_attr, scale, h_view = _svg_header_dims(img_w, img_h, width_mm)
    w_view = img_w * scale
    total = 0

    out: List[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{w_attr}" height="{h_attr}" '
            f'viewBox="0 0 {w_view:.2f} {h_view:.2f}">'
        ),
        "  <defs>",
        (
            f'    <clipPath id="frame">'
            f'<rect x="0" y="0" width="{w_view:.2f}" height="{h_view:.2f}"/>'
            f"</clipPath>"
        ),
        "  </defs>",
    ]
    if not transparent_bg:
        out.append(
            f'  <rect x="0" y="0" width="{w_view:.2f}" height="{h_view:.2f}" '
            f"fill={quoteattr(bg_color)}/>"
        )
    out.append(
        f'  <g clip-path="url(#frame)" fill={quoteattr(fill_color)} '
        f'fill-rule="evenodd" stroke="none">'
    )
    for layer_id, paths in layers:
        if not paths:
            continue
        if layer_colors and layer_id in layer_colors:
            out.append(f"    <g id={quoteattr(layer_id)} fill={quoteattr(layer_colors[layer_id])}>")
        else:
            out.append(f"    <g id={quoteattr(layer_id)}>")
        for d_attr in paths:
            out.append(f'      <path d="{d_attr}"/>')
            total += 1
        out.append("    </g>")
    out.append("  </g>")
    out.append("</svg>")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return total


def write_plotter_svg(
    output_path: Path,
    layers: Sequence[Tuple[str, List[Polyline]]],
    img_w: int,
    img_h: int,
    width_mm: Optional[float],
    pen_width: float,
    pen_width_mm: Optional[float],
    stroke_color: str,
    bg_color: str,
    transparent_bg: bool,
) -> Tuple[int, int]:
    w_attr, h_attr, scale, h_view = _svg_header_dims(img_w, img_h, width_mm)
    w_view = img_w * scale
    if width_mm is not None and width_mm > 0 and pen_width_mm is not None:
        stroke_w = pen_width_mm
    else:
        stroke_w = pen_width * scale

    total_paths = 0
    total_points = 0
    out: List[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{w_attr}" height="{h_attr}" '
            f'viewBox="0 0 {w_view:.2f} {h_view:.2f}">'
        ),
    ]
    if not transparent_bg and width_mm is None:
        out.append(
            f'  <rect x="0" y="0" width="{w_view:.2f}" height="{h_view:.2f}" '
            f"fill={quoteattr(bg_color)}/>"
        )
    out.append(
        f'  <g fill="none" stroke={quoteattr(stroke_color)} '
        f'stroke-width="{stroke_w:.3f}" '
        f'stroke-linecap="round" stroke-linejoin="round">'
    )
    for layer_id, polylines in layers:
        if not polylines:
            continue
        out.append(f"    <g id={quoteattr(layer_id)}>")
        for poly in polylines:
            if len(poly) < 2:
                continue
            coords = [f"{px * scale:.2f} {py * scale:.2f}" for px, py in poly]
            out.append(f'      <path d="M {" L ".join(coords)}"/>')
            total_paths += 1
            total_points += len(poly)
        out.append("    </g>")
    out.append("  </g>")
    out.append("</svg>")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return total_paths, total_points


_SVG_SUBPATH_RE = re.compile(r"M([^M]+)")
_SVG_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")


def _parse_svg_color_rgb(color_str: Optional[str]) -> Optional[Tuple[int, int, int]]:
    if not color_str:
        return None
    s = color_str.strip().lower()
    if not s or s == "none":
        return None
    try:
        rgb = ImageColor.getrgb(s)
        return int(rgb[0]), int(rgb[1]), int(rgb[2])
    except Exception:
        return (17, 17, 17)


def _parse_svg_path_subpaths(d_attr: str, sx: float, sy: float) -> List[List[Tuple[float, float]]]:
    subpaths: List[List[Tuple[float, float]]] = []
    for match in _SVG_SUBPATH_RE.finditer(d_attr):
        nums = _SVG_NUM_RE.findall(match.group(1))
        if len(nums) >= 4:
            pts = [
                (float(nums[i]) * sx, float(nums[i + 1]) * sy)
                for i in range(0, len(nums) - 1, 2)
            ]
            subpaths.append(pts)
    return subpaths


def _draw_evenodd_subpaths(
    mask: Image.Image,
    draw: ImageDraw.ImageDraw,
    subpaths: List[List[Tuple[float, float]]],
) -> None:
    if len(subpaths) == 1:
        pts = subpaths[0]
        if len(pts) >= 3:
            draw.polygon(pts, fill=255)
        return

    mw, mh = mask.size
    xs = [p[0] for sp in subpaths for p in sp]
    ys = [p[1] for sp in subpaths for p in sp]
    if not xs or not ys:
        return
    x0 = max(0, int(math.floor(min(xs))) - 1)
    y0 = max(0, int(math.floor(min(ys))) - 1)
    x1 = min(mw, int(math.ceil(max(xs))) + 2)
    y1 = min(mh, int(math.ceil(max(ys))) + 2)
    bw, bh = x1 - x0, y1 - y0
    if bw <= 0 or bh <= 0:
        return

    acc = Image.new("1", (bw, bh), 0)
    tmp = Image.new("1", (bw, bh), 0)
    tdraw = ImageDraw.Draw(tmp)
    for sp in subpaths:
        if len(sp) < 3:
            continue
        tdraw.rectangle((0, 0, bw - 1, bh - 1), fill=0)
        shifted = [(px - x0, py - y0) for px, py in sp]
        tdraw.polygon(shifted, fill=1)
        acc = ImageChops.logical_xor(acc, tmp)
    mask.paste(255, (x0, y0), acc)


def render_svg_to_png(
    svg_path: Path,
    png_path: Path,
    img_w: int,
    img_h: int,
    png_scale: float = 2.0,
    transparent_bg: bool = False,
    bg_color: str = "#ffffff",
) -> Tuple[int, int]:
    """
    Pure-Pillow supersampled SVG-to-PNG exporter (no Cairo native DLLs required).
    Supports evenodd ring holes, translucent pencil/marker layers, round-cap strokes,
    per-layer colors (e.g. bright hair highlights) and transparent RGBA backgrounds.
    """
    out_scale = max(0.25, min(6.0, float(png_scale)))
    tw = max(16, int(round(img_w * out_scale)))
    th = max(16, int(round(img_h * out_scale)))
    ss = 2 if max(tw, th) * 2 <= 4200 else 1
    rw, rh = tw * ss, th * ss

    tree = ET.parse(svg_path)
    root = tree.getroot()
    vb = root.attrib.get("viewBox", "")
    vb_nums = _SVG_NUM_RE.findall(vb)
    if len(vb_nums) == 4:
        vb_w = max(1e-6, float(vb_nums[2]))
        vb_h = max(1e-6, float(vb_nums[3]))
    else:
        vb_w = float(img_w)
        vb_h = float(img_h)
    sx = rw / vb_w
    sy = rh / vb_h
    sw_scale = 0.5 * (sx + sy)

    if transparent_bg:
        canvas = Image.new("RGBA", (rw, rh), (0, 0, 0, 0))
    else:
        bg_rgb = _parse_svg_color_rgb(bg_color) or (255, 255, 255)
        canvas = Image.new("RGBA", (rw, rh), (bg_rgb[0], bg_rgb[1], bg_rgb[2], 255))

    def _tag(el: ET.Element) -> str:
        t = el.tag
        return t.split("}", 1)[1] if "}" in t else t

    def _walk(node: ET.Element, style: Dict[str, str]) -> None:
        nonlocal canvas
        cur = dict(style)
        for key in ("fill", "fill-opacity", "stroke", "stroke-opacity", "stroke-width"):
            if key in node.attrib:
                cur[key] = node.attrib[key]

        path_elems = [ch for ch in node if _tag(ch) == "path"]
        if path_elems:
            fill_rgb = _parse_svg_color_rgb(cur.get("fill"))
            try:
                fill_op = max(0.0, min(1.0, float(cur.get("fill-opacity", "1"))))
            except ValueError:
                fill_op = 1.0
            stroke_rgb = _parse_svg_color_rgb(cur.get("stroke"))
            try:
                stroke_op = max(0.0, min(1.0, float(cur.get("stroke-opacity", "1"))))
            except ValueError:
                stroke_op = 1.0
            try:
                stroke_w = max(1, int(round(float(cur.get("stroke-width", "1")) * sw_scale)))
            except ValueError:
                stroke_w = 1

            if fill_rgb is not None and fill_op > 0.004:
                mask = Image.new("L", (rw, rh), 0)
                mdraw = ImageDraw.Draw(mask)
                for p_el in path_elems:
                    d_attr = p_el.attrib.get("d", "")
                    if not d_attr:
                        continue
                    subpaths = _parse_svg_path_subpaths(d_attr, sx, sy)
                    if subpaths:
                        _draw_evenodd_subpaths(mask, mdraw, subpaths)
                if fill_op < 0.996:
                    lut = [int(round(v * fill_op)) for v in range(256)]
                    mask = mask.point(lut)
                layer_img = Image.new("RGBA", (rw, rh), (fill_rgb[0], fill_rgb[1], fill_rgb[2], 0))
                layer_img.putalpha(mask)
                canvas = Image.alpha_composite(canvas, layer_img)

            if stroke_rgb is not None and stroke_op > 0.004:
                mask = Image.new("L", (rw, rh), 0)
                mdraw = ImageDraw.Draw(mask)
                cap_r = stroke_w * 0.5
                draw_caps = stroke_w >= 2
                for p_el in path_elems:
                    d_attr = p_el.attrib.get("d", "")
                    if not d_attr:
                        continue
                    for sp in _parse_svg_path_subpaths(d_attr, sx, sy):
                        if len(sp) < 2:
                            continue
                        mdraw.line(sp, fill=255, width=stroke_w, joint="curve")
                        if draw_caps:
                            for ex, ey in (sp[0], sp[-1]):
                                mdraw.ellipse((ex - cap_r, ey - cap_r, ex + cap_r, ey + cap_r), fill=255)
                if stroke_op < 0.996:
                    lut = [int(round(v * stroke_op)) for v in range(256)]
                    mask = mask.point(lut)
                layer_img = Image.new("RGBA", (rw, rh), (stroke_rgb[0], stroke_rgb[1], stroke_rgb[2], 0))
                layer_img.putalpha(mask)
                canvas = Image.alpha_composite(canvas, layer_img)

        for ch in node:
            if _tag(ch) == "g":
                _walk(ch, cur)

    base_style = {
        "fill": "none",
        "fill-opacity": "1",
        "stroke": "none",
        "stroke-opacity": "1",
        "stroke-width": "1",
    }
    for child in root:
        if _tag(child) == "g":
            _walk(child, base_style)

    if ss > 1:
        canvas = canvas.resize((tw, th), Image.Resampling.LANCZOS)

    png_path.parent.mkdir(parents=True, exist_ok=True)
    if transparent_bg:
        canvas.save(png_path, format="PNG", optimize=True)
    else:
        canvas.convert("RGB").save(png_path, format="PNG", optimize=True)
    return tw, th


# ---------------------------------------------------------------------------
# Color engine: colored pencil & alcohol marker with palette quantization
# ---------------------------------------------------------------------------

def prepare_color_array(image: Image.Image, saturation: float) -> np.ndarray:
    rgb = np.asarray(image.convert("RGB"), dtype=np.float32) / 255.0
    if abs(saturation - 1.0) > 1e-3:
        luma = (0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2])[:, :, None]
        rgb = np.clip(luma + saturation * (rgb - luma), 0.0, 1.0)
    return rgb.astype(np.float32)


def quantize_palette_kmeans(rgb: np.ndarray, k: int, seed: int) -> Optional[np.ndarray]:
    if k <= 0:
        return None
    k = max(2, min(64, int(k)))
    flat = rgb.reshape(-1, 3)
    n_total = flat.shape[0]
    if n_total == 0:
        return None
    max_samples = 8000
    stride = max(1, n_total // max_samples)
    pts = flat[::stride]
    if pts.shape[0] <= k:
        centers = pts.copy()
    else:
        rng = np.random.default_rng(seed)
        centers = np.empty((k, 3), dtype=np.float32)
        first = int(rng.integers(0, pts.shape[0]))
        centers[0] = pts[first]
        d2 = np.sum((pts - centers[0]) ** 2, axis=1)
        for ci in range(1, k):
            s = float(np.sum(d2))
            if s <= 1e-12:
                idx = int(rng.integers(0, pts.shape[0]))
            else:
                probs = d2 / s
                idx = int(rng.choice(pts.shape[0], p=probs))
            centers[ci] = pts[idx]
            new_d2 = np.sum((pts - centers[ci]) ** 2, axis=1)
            d2 = np.minimum(d2, new_d2)
        for _ in range(12):
            dists = np.sum((pts[:, None, :] - centers[None, :, :]) ** 2, axis=2)
            labels = np.argmin(dists, axis=1)
            for ci in range(k):
                mask = labels == ci
                if np.any(mask):
                    centers[ci] = np.mean(pts[mask], axis=0)
    # Sort light -> dark so alcohol markers & colored pencils layer naturally
    luma = 0.2126 * centers[:, 0] + 0.7152 * centers[:, 1] + 0.0722 * centers[:, 2]
    order = np.argsort(-luma)
    return centers[order].astype(np.float32)


def _rgb_to_hex(r: float, g: float, b: float) -> str:
    ri = max(0, min(255, int(round(r * 255.0))))
    gi = max(0, min(255, int(round(g * 255.0))))
    bi = max(0, min(255, int(round(b * 255.0))))
    return f"#{ri:02x}{gi:02x}{bi:02x}"


def _snap_rgb_hex(
    rgb_val: Tuple[float, float, float],
    palette: Optional[np.ndarray],
) -> Tuple[str, float]:
    r, g, b = rgb_val
    if palette is not None and palette.shape[0] > 0:
        best_i = 0
        best_d2 = 1e9
        for i in range(palette.shape[0]):
            pr, pg, pb = float(palette[i, 0]), float(palette[i, 1]), float(palette[i, 2])
            d2 = (r - pr) ** 2 + (g - pg) ** 2 + (b - pb) ** 2
            if d2 < best_d2:
                best_d2 = d2
                best_i = i
        cr, cg, cb = float(palette[best_i, 0]), float(palette[best_i, 1]), float(palette[best_i, 2])
    else:
        # 5-bit per channel bucketing for compact continuous-color SVG grouping
        cr = round(r * 31.0) / 31.0
        cg = round(g * 31.0) / 31.0
        cb = round(b * 31.0) / 31.0
    luma = 0.2126 * cr + 0.7152 * cg + 0.0722 * cb
    return _rgb_to_hex(cr, cg, cb), luma


def _split_indices_by_color(
    pts: Polyline,
    r_data: List[List[float]],
    g_data: List[List[float]],
    b_data: List[List[float]],
    img_w: int,
    img_h: int,
    split_delta: float,
) -> List[Tuple[int, int, Tuple[float, float, float]]]:
    n = len(pts)
    if n < 2:
        return []
    thr2 = split_delta * split_delta
    out: List[Tuple[int, int, Tuple[float, float, float]]] = []
    start = 0
    r0 = sample_bilinear_list(r_data, img_w, img_h, pts[0][0], pts[0][1])
    g0 = sample_bilinear_list(g_data, img_w, img_h, pts[0][0], pts[0][1])
    b0 = sample_bilinear_list(b_data, img_w, img_h, pts[0][0], pts[0][1])
    sr, sg, sb = r0, g0, b0
    cnt = 1

    for i in range(1, n):
        x, y = pts[i]
        rc = sample_bilinear_list(r_data, img_w, img_h, x, y)
        gc = sample_bilinear_list(g_data, img_w, img_h, x, y)
        bc = sample_bilinear_list(b_data, img_w, img_h, x, y)
        d2 = (rc - r0) ** 2 + (gc - g0) ** 2 + (bc - b0) ** 2
        if d2 > thr2 and i - start >= 1:
            out.append((start, i + 1, (sr / cnt, sg / cnt, sb / cnt)))
            start = i
            r0, g0, b0 = rc, gc, bc
            sr, sg, sb = rc, gc, bc
            cnt = 1
        else:
            sr += rc
            sg += gc
            sb += bc
            cnt += 1
    if n - start >= 2:
        out.append((start, n, (sr / cnt, sg / cnt, sb / cnt)))
    return out


def build_ink_accent_strokes(
    lum: np.ndarray,
    darkness: np.ndarray,
    step_px: float,
    max_steps: int,
    simplify_tol: float,
    rng: random.Random,
) -> List[Polyline]:
    h, w = lum.shape
    theta_etf, _, _, _, _ = compute_structure_tensor_flow(lum, flow_sigma=2.4, grad_sigma=1.0)
    sp = max(2.2, step_px * 0.72)
    grid = SpatialHash(w, h, sp)
    raw = trace_uniform_streamlines(
        theta=theta_etf,
        spacing=sp,
        grid=grid,
        seed_points=None,
        mask_data=darkness.tolist(),
        mask_threshold=0.78,
        seed_ratio=0.84,
        test_ratio=0.58,
        step_size=max(0.7, min(1.5, step_px * 0.25)),
        min_length=max(2.6, step_px * 0.8),
        max_steps=max(45, int(round(max_steps * 0.4))),
        rng=rng,
    )
    return [rdp_simplify(ln, simplify_tol) for ln in raw]


def colorize_ribbons_to_layers(
    geom_groups: Sequence[Tuple[str, Sequence[RibbonGeom]]],
    rgb: np.ndarray,
    palette: Optional[np.ndarray],
    color_mode: str,
    step_px: float,
    split_delta: float,
    marker_width_mult: float,
    scale: float,
    simplify_tol: float,
    seed: int,
) -> List[Tuple[str, float, List[str]]]:
    h, w, _ = rgb.shape
    r_data = rgb[:, :, 0].tolist()
    g_data = rgb[:, :, 1].tolist()
    b_data = rgb[:, :, 2].tolist()
    rng = random.Random(seed + 137)
    is_marker = color_mode == "marker"
    buckets: Dict[str, List[str]] = {}
    luma_map: Dict[str, float] = {}

    for _, geoms in geom_groups:
        for pts, widths, is_closed in geoms:
            if len(pts) < 2:
                continue
            work_pts = list(pts) + [pts[0]] if is_closed else list(pts)
            work_w = list(widths) + [widths[0]] if is_closed else list(widths)
            spans = _split_indices_by_color(work_pts, r_data, g_data, b_data, w, h, split_delta)
            for s_idx, e_idx, avg_rgb in spans:
                seg_pts = work_pts[s_idx:e_idx]
                if len(seg_pts) < 2:
                    continue
                seg_w = work_w[s_idx:e_idx]
                if is_marker:
                    adj_w = [
                        (0.82 * wv + 0.18 * step_px * 0.75) * marker_width_mult
                        for wv in seg_w
                    ]
                else:
                    # Slight deterministic graphite grain for colored pencil strokes
                    adj_w = [
                        max(0.18, wv * 0.94 * (0.93 + 0.14 * rng.random()))
                        for wv in seg_w
                    ]
                    if len(adj_w) >= 4:
                        adj_w[0] *= 0.45
                        adj_w[-1] *= 0.45
                d_attr = widths_to_ribbon_d(seg_pts, adj_w, False, scale, simplify_tol)
                if not d_attr:
                    continue
                hex_c, luma = _snap_rgb_hex(avg_rgb, palette)
                buckets.setdefault(hex_c, []).append(d_attr)
                luma_map[hex_c] = luma

    ordered = sorted(buckets.keys(), key=lambda c: luma_map[c], reverse=True)
    return [(hex_c, luma_map[hex_c], buckets[hex_c]) for hex_c in ordered]


def colorize_strokes_to_layers(
    stroke_layers: Sequence[Tuple[str, Sequence[Polyline]]],
    rgb: np.ndarray,
    palette: Optional[np.ndarray],
    split_delta: float,
    simplify_tol: float,
) -> List[Tuple[str, float, List[Polyline]]]:
    h, w, _ = rgb.shape
    r_data = rgb[:, :, 0].tolist()
    g_data = rgb[:, :, 1].tolist()
    b_data = rgb[:, :, 2].tolist()
    buckets: Dict[str, List[Polyline]] = {}
    luma_map: Dict[str, float] = {}

    for layer_id, lines in stroke_layers:
        if layer_id == "layer-3-contours":
            continue
        for ln in lines:
            if len(ln) < 2:
                continue
            spans = _split_indices_by_color(ln, r_data, g_data, b_data, w, h, split_delta)
            for s_idx, e_idx, avg_rgb in spans:
                seg = ln[s_idx:e_idx]
                if len(seg) < 2:
                    continue
                simp = rdp_simplify(seg, simplify_tol)
                if len(simp) < 2:
                    continue
                hex_c, luma = _snap_rgb_hex(avg_rgb, palette)
                buckets.setdefault(hex_c, []).append(simp)
                luma_map[hex_c] = luma

    ordered = sorted(buckets.keys(), key=lambda c: luma_map[c], reverse=True)
    return [(hex_c, luma_map[hex_c], buckets[hex_c]) for hex_c in ordered]


def write_color_ribbon_svg(
    output_path: Path,
    color_layers: Sequence[Tuple[str, float, Sequence[str]]],
    img_w: int,
    img_h: int,
    width_mm: Optional[float],
    brush_opacity: float,
    bg_color: str,
    transparent_bg: bool,
    ink_accents: Optional[Sequence[Polyline]] = None,
    ink_width_px: float = 0.75,
) -> int:
    w_attr, h_attr, scale, h_view = _svg_header_dims(img_w, img_h, width_mm)
    w_view = img_w * scale
    total = 0
    out: List[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{w_attr}" height="{h_attr}" '
            f'viewBox="0 0 {w_view:.2f} {h_view:.2f}">'
        ),
        "  <defs>",
        f'    <clipPath id="frame"><rect x="0" y="0" width="{w_view:.2f}" height="{h_view:.2f}"/></clipPath>',
        "  </defs>",
    ]
    if not transparent_bg:
        out.append(
            f'  <rect x="0" y="0" width="{w_view:.2f}" height="{h_view:.2f}" fill={quoteattr(bg_color)}/>'
        )
    out.append('  <g clip-path="url(#frame)" fill-rule="evenodd" stroke="none">')
    for idx, (hex_c, _, paths) in enumerate(color_layers, start=1):
        if not paths:
            continue
        lid = f"color-{idx:02d}-{hex_c[1:]}"
        out.append(f'    <g id="{lid}" fill="{hex_c}" fill-opacity="{brush_opacity:.2f}">')
        for d_attr in paths:
            out.append(f'      <path d="{d_attr}"/>')
            total += 1
        out.append("    </g>")
    if ink_accents:
        sw = ink_width_px * scale
        out.append(
            f'    <g id="layer-ink-accent" fill="none" stroke="#1c1715" '
            f'stroke-opacity="0.72" stroke-width="{sw:.3f}" '
            f'stroke-linecap="round" stroke-linejoin="round">'
        )
        for poly in ink_accents:
            if len(poly) < 2:
                continue
            coords = [f"{px * scale:.2f} {py * scale:.2f}" for px, py in poly]
            out.append(f'      <path d="M {" L ".join(coords)}"/>')
            total += 1
        out.append("    </g>")
    out.append("  </g>")
    out.append("</svg>")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return total


def write_color_stroke_svg(
    output_path: Path,
    color_layers: Sequence[Tuple[str, float, Sequence[Polyline]]],
    img_w: int,
    img_h: int,
    width_mm: Optional[float],
    stroke_w_px: float,
    brush_opacity: float,
    bg_color: str,
    transparent_bg: bool,
    ink_accents: Optional[Sequence[Polyline]] = None,
    ink_width_px: float = 0.75,
) -> Tuple[int, int]:
    w_attr, h_attr, scale, h_view = _svg_header_dims(img_w, img_h, width_mm)
    w_view = img_w * scale
    stroke_w = stroke_w_px * scale
    total_paths = 0
    total_points = 0
    out: List[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{w_attr}" height="{h_attr}" '
            f'viewBox="0 0 {w_view:.2f} {h_view:.2f}">'
        ),
        "  <defs>",
        f'    <clipPath id="frame"><rect x="0" y="0" width="{w_view:.2f}" height="{h_view:.2f}"/></clipPath>',
        "  </defs>",
    ]
    if not transparent_bg:
        out.append(
            f'  <rect x="0" y="0" width="{w_view:.2f}" height="{h_view:.2f}" fill={quoteattr(bg_color)}/>'
        )
    out.append(
        f'  <g clip-path="url(#frame)" fill="none" stroke-width="{stroke_w:.3f}" '
        f'stroke-linecap="round" stroke-linejoin="round">'
    )
    for idx, (hex_c, _, polylines) in enumerate(color_layers, start=1):
        if not polylines:
            continue
        lid = f"color-{idx:02d}-{hex_c[1:]}"
        out.append(f'    <g id="{lid}" stroke="{hex_c}" stroke-opacity="{brush_opacity:.2f}">')
        for poly in polylines:
            if len(poly) < 2:
                continue
            coords = [f"{px * scale:.2f} {py * scale:.2f}" for px, py in poly]
            out.append(f'      <path d="M {" L ".join(coords)}"/>')
            total_paths += 1
            total_points += len(poly)
        out.append("    </g>")
    if ink_accents:
        sw_ink = ink_width_px * scale
        out.append(
            f'    <g id="layer-ink-accent" stroke="#1c1715" stroke-opacity="0.72" '
            f'stroke-width="{sw_ink:.3f}">'
        )
        for poly in ink_accents:
            if len(poly) < 2:
                continue
            coords = [f"{px * scale:.2f} {py * scale:.2f}" for px, py in poly]
            out.append(f'      <path d="M {" L ".join(coords)}"/>')
            total_paths += 1
            total_points += len(poly)
        out.append("    </g>")
    out.append("  </g>")
    out.append("</svg>")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return total_paths, total_points


def _resolve_color_defaults(args: argparse.Namespace) -> Tuple[int, float, float, float]:
    is_marker = args.color_mode == "marker"
    palette_size = args.palette_size if args.palette_size is not None else (18 if is_marker else 24)
    split_delta = args.color_split_delta if args.color_split_delta is not None else (0.13 if is_marker else 0.16)
    opacity = args.brush_opacity if args.brush_opacity is not None else (0.78 if is_marker else 0.68)
    sat = args.color_saturation if args.color_saturation is not None else (1.14 if is_marker else 1.08)
    opacity = max(0.1, min(1.0, float(opacity)))
    split_delta = max(0.03, min(0.8, float(split_delta)))
    sat = max(0.5, min(2.0, float(sat)))
    return int(palette_size), split_delta, opacity, sat


def main() -> None:
    args = parse_args()
    lang = getattr(args, "resolved_lang", "en")

    def t(en_s: str, ru_s: str) -> str:
        return _tr(lang, en_s, ru_s)

    resolve_style_defaults(args)

    input_path = Path(args.input)
    output_path = Path(args.output)
    if not input_path.is_file():
        print(t(f"Error: file '{input_path}' not found.", f"Ошибка: файл '{input_path}' не найден."), file=sys.stderr)
        sys.exit(1)

    img_hash = hash_file_sha256(input_path)
    cache_root = Path(args.cache_dir) if args.cache_dir else (output_path.parent / ".hatch_cache")
    cache = DiskCache(cache_root, img_hash, enabled=not args.no_cache, lang=lang)
    if args.clear_cache:
        cache.clear_image()
        print(t(f"Cleared cache for image hash {img_hash[:12]}.", f"Очищен кэш для изображения {img_hash[:12]}."))

    image = load_image_resized(str(input_path), args.max_size)
    w, h = image.size
    _, _, scale, _ = _svg_header_dims(w, h, args.width_mm)

    if args.depth_map:
        print(t(f"[1/4] Loading explicit depth map '{args.depth_map}'...", f"[1/4] Загрузка готовой карты глубины '{args.depth_map}'..."))
        raw_depth = load_depth_map(args.depth_map, (w, h))
    else:
        depth_key = _cache_key("depth", {"max_size": int(args.max_size), "model": args.model})
        cached_depth = cache.load_npz(depth_key)
        if cached_depth is not None and "raw_depth" in cached_depth:
            raw_depth = cached_depth["raw_depth"]
            print(t(f"[1/4] Reused cached depth map (hash {img_hash[:12]})...", f"[1/4] Карта глубины загружена из кэша (хэш {img_hash[:12]})..."))
        else:
            raw_depth = estimate_depth(image, args.model, args.device)
            cache.save_npz(depth_key, {"raw_depth": np.asarray(raw_depth, dtype=np.float32)})
    depth = normalize_depth(raw_depth, invert=args.invert_depth)
    depth_sig = hash_array_sha256(depth)

    lum = compute_luminance(image)
    step_px = resolve_step_value(args, lum, depth)

    min_dim = float(min(w, h))
    if args.depth_sigma is None:
        args.depth_sigma = max(6.0, min_dim * 0.012) if args.style == "detailed" else max(12.0, min_dim * 0.020)
    if args.flow_sigma is None:
        args.flow_sigma = max(6.0, min_dim * 0.014) if args.style == "detailed" else max(14.0, min_dim * 0.022)
    if args.max_steps is None:
        diag = math.hypot(w, h)
        if args.style in ("engraving", "detailed"):
            est_step_size = max(0.75, min(2.4, step_px * 0.30))
            args.max_steps = max(260, int(math.ceil(0.85 * diag / est_step_size)))
        else:
            est_step_size = max(0.8, min(1.8, step_px * 0.25))
            args.max_steps = max(220, int(math.ceil(0.55 * diag / est_step_size)))

    print(
        t(
            f"Style: {args.style} | Color: {args.color_mode} | Step: {step_px:.1f} px | Size: {w}x{h} px",
            f"Режим: {args.style} | Цвет: {args.color_mode} | Шаг: {step_px:.1f} px | Размер: {w}x{h} px",
        )
    )

    depth_smooth = gaussian_filter(depth, sigma=max(0.5, args.depth_sigma))
    depth_edge = compute_depth_edge(depth_smooth)
    darkness = compute_sharp_darkness(
        lum=lum,
        depth_edge=depth_edge,
        tone_sigma=args.tone_sigma,
        sharpen=args.sharpen,
        contrast=args.contrast,
        gamma=args.gamma,
        edge_boost=args.edge_boost,
        tone_corridor=(args.style in ("contour", "spiral")),
    )
    darkness_sig = hash_array_sha256(darkness)
    rng = random.Random(args.seed)
    use_color = args.color_mode in ("pencil", "marker")
    palette: Optional[np.ndarray] = None
    rgb_arr: Optional[np.ndarray] = None
    palette_size, split_delta, brush_opacity, color_sat = _resolve_color_defaults(args)
    if use_color:
        rgb_arr = prepare_color_array(image, color_sat)
        if palette_size > 0:
            pal_key = _cache_key(
                "palette",
                {
                    "max_size": int(args.max_size),
                    "sat": round(float(color_sat), 4),
                    "k": int(palette_size),
                    "seed": int(args.seed),
                },
            )
            cached_pal = cache.load_npz(pal_key)
            if cached_pal is not None and "palette" in cached_pal:
                palette = cached_pal["palette"]
                cache.log_hit(f"palette ({palette.shape[0]} colors)", f"палитра ({palette.shape[0]} цветов)")
            else:
                palette = quantize_palette_kmeans(rgb_arr, palette_size, args.seed)
                cache.save_npz(pal_key, {"palette": palette})
                print(t(f"      Quantized palette: {palette.shape[0]} colors", f"      Квантованная палитра: {palette.shape[0]} цветов"))

    ink_accents: Optional[List[Polyline]] = None
    ink_w_px = max(0.55, min(1.6, step_px * 0.20))

    def _get_ink_accents() -> List[Polyline]:
        ink_key = _cache_key(
            "ink_accents",
            {
                "darkness": darkness_sig,
                "step_px": round(float(step_px), 4),
                "max_steps": int(args.max_steps),
                "simplify_tol": round(float(args.simplify_tol), 4),
                "seed": int(args.seed),
            },
        )
        cached_ink = cache.load_pkl(ink_key)
        if cached_ink is not None:
            cache.log_hit("ink accent strokes", "акценты туши")
            return cached_ink
        res = build_ink_accent_strokes(lum, darkness, step_px, args.max_steps, args.simplify_tol, random.Random(args.seed + 707))
        cache.save_pkl(ink_key, res)
        return res

    def _print_cache_summary() -> None:
        if cache.enabled and (cache.hits > 0 or cache.writes > 0):
            print(t(f"Cache: {cache.hits} hit(s), {cache.writes} saved ({cache.dir}).", f"Кэш: попаданий {cache.hits}, записано {cache.writes} ({cache.dir})."))

    if args.style in ("contour", "spiral"):
        center = detect_focal_center(depth, args.center)
        print(t(f"[2/4] Preparing field & focal center ({center[0]:.1f}, {center[1]:.1f})...", f"[2/4] Подготовка поля и фокуса ({center[0]:.1f}, {center[1]:.1f})..."))
        if args.save_maps:
            save_debug_maps(output_path, depth, darkness)

        geoms_buf: Optional[List[RibbonGeom]] = [] if use_color else None
        if args.style == "contour":
            print(t("[3/4] Extracting monotonic depth isolines...", "[3/4] Извлечение монотонных изолиний глубины..."))
            paths = build_contour_ribbons(
                depth=depth,
                darkness=darkness,
                center=center,
                step_px=step_px,
                depth_sigma=args.depth_sigma,
                depth_weight=args.depth_weight,
                min_width_ratio=args.min_width_ratio,
                max_width_ratio=args.max_width_ratio,
                min_length=args.min_length,
                simplify_tol=args.simplify_tol,
                scale=scale,
                geoms_out=geoms_buf,
                cache=cache,
                depth_sig=depth_sig,
            )
            layers = [("layer-contour", paths)]
        else:
            print(t("[3/4] Building depth-warped spiral ribbons...", "[3/4] Построение спирали с рельефной деформацией..."))
            paths = build_spiral_ribbons(
                depth=depth,
                darkness=darkness,
                center=center,
                step_px=step_px,
                depth_sigma=args.depth_sigma,
                depth_warp=args.depth_warp,
                invert_warp=args.invert_warp,
                min_width_ratio=args.min_width_ratio,
                max_width_ratio=args.max_width_ratio,
                min_length=args.min_length,
                simplify_tol=args.simplify_tol,
                scale=scale,
                geoms_out=geoms_buf,
                cache=cache,
                depth_sig=depth_sig,
            )
            layers = [("layer-spiral", paths)]

        print(t(f"[4/4] Saving SVG to '{output_path}'...", f"[4/4] Сохранение SVG в '{output_path}'..."))
        if use_color and rgb_arr is not None and geoms_buf is not None:
            color_layers = colorize_ribbons_to_layers(
                [(args.style, geoms_buf)],
                rgb_arr,
                palette,
                args.color_mode,
                step_px,
                split_delta,
                args.marker_width_mult,
                scale,
                args.simplify_tol,
                args.seed,
            )
            if not args.no_color_ink:
                ink_accents = _get_ink_accents()
            total = write_color_ribbon_svg(
                output_path, color_layers, w, h, args.width_mm, brush_opacity, args.bg_color, args.transparent_bg, ink_accents, ink_w_px
            )
        else:
            total = write_ribbon_svg(
                output_path, layers, w, h, args.width_mm, args.stroke_color, args.bg_color, args.transparent_bg
            )
        size_kb = os.path.getsize(output_path) / 1024.0
        print(t(f"Done: {total} ribbons, {size_kb:.1f} KB.", f"Готово: {total} лент, {size_kb:.1f} КБ."))
        if args.save_png:
            png_path = output_path.with_suffix(".png")
            pw, ph = render_svg_to_png(output_path, png_path, w, h, args.png_scale, args.transparent_bg, args.bg_color)
            pkb = os.path.getsize(png_path) / 1024.0
            print(t(f"PNG saved: '{png_path}' ({pw}x{ph} px, {pkb:.1f} KB).", f"PNG сохранён: '{png_path}' ({pw}x{ph} px, {pkb:.1f} КБ)."))
        _print_cache_summary()
        return

    if args.style == "engraving":
        print(t("[2/4] Computing hybrid engraving flow field...", "[2/4] Расчет гибридного поля для гравюрной штриховки..."))
        if args.save_maps:
            save_debug_maps(output_path, depth, darkness)

        if args.break_angle > 0.0:
            print(t(f"[3/4] Tracing cross-hatch ribbons (break angle: {args.break_angle:.1f} deg)...", f"[3/4] Построение штрихов (разрыв изгибов > {args.break_angle:.1f} град.)..."))
        else:
            print(t("[3/4] Tracing continuous cross-hatch ribbons...", "[3/4] Построение цельных двухслойных штрихов..."))
        geoms_by_layer: Optional[List[Tuple[str, List[RibbonGeom]]]] = [] if use_color else None
        layers = build_engraving_ribbons(
            lum=lum,
            depth=depth,
            darkness=darkness,
            step_px=step_px,
            depth_sigma=args.depth_sigma,
            flow_sigma=args.flow_sigma,
            flow_mix=args.flow_mix,
            cross_angle_deg=args.cross_angle,
            primary_threshold=args.primary_threshold,
            cross_threshold=args.cross_threshold,
            hairline_ratio=args.hairline_ratio,
            triple_hatch=args.triple_hatch,
            max_w_ratio=args.max_width_ratio,
            gamma=args.gamma,
            min_length=args.min_length,
            max_steps=args.max_steps,
            simplify_tol=args.simplify_tol,
            scale=scale,
            rng=rng,
            break_angle_deg=args.break_angle,
            geoms_by_layer=geoms_by_layer,
            cache=cache,
            depth_sig=depth_sig,
            darkness_sig=darkness_sig,
            seed_val=args.seed,
        )
        print(t(f"[4/4] Saving SVG to '{output_path}'...", f"[4/4] Сохранение SVG в '{output_path}'..."))
        if use_color and rgb_arr is not None and geoms_by_layer is not None:
            color_layers = colorize_ribbons_to_layers(
                geoms_by_layer,
                rgb_arr,
                palette,
                args.color_mode,
                step_px,
                split_delta,
                args.marker_width_mult,
                scale,
                args.simplify_tol,
                args.seed,
            )
            if not args.no_color_ink:
                ink_accents = _get_ink_accents()
            total = write_color_ribbon_svg(
                output_path, color_layers, w, h, args.width_mm, brush_opacity, args.bg_color, args.transparent_bg, ink_accents, ink_w_px
            )
        else:
            total = write_ribbon_svg(
                output_path, layers, w, h, args.width_mm, args.stroke_color, args.bg_color, args.transparent_bg
            )
        size_kb = os.path.getsize(output_path) / 1024.0
        print(t(f"Done: {total} strokes, {size_kb:.1f} KB.", f"Готово: {total} штрихов, {size_kb:.1f} КБ."))
        if args.save_png:
            png_path = output_path.with_suffix(".png")
            pw, ph = render_svg_to_png(output_path, png_path, w, h, args.png_scale, args.transparent_bg, args.bg_color)
            pkb = os.path.getsize(png_path) / 1024.0
            print(t(f"PNG saved: '{png_path}' ({pw}x{ph} px, {pkb:.1f} KB).", f"PNG сохранён: '{png_path}' ({pw}x{ph} px, {pkb:.1f} КБ)."))
        _print_cache_summary()
        return

    if args.style == "detailed":
        print(t("[2/4] Computing multi-scale flow, barrier & Hessian ridges...", "[2/4] Расчёт многомасштабного поля, барьеров и хребтов Гессиана..."))
        if args.save_maps:
            save_debug_maps(output_path, depth, darkness)

        print(t("[3/4] Tracing adaptive etching & ridge/valley curves...", "[3/4] Построение адаптивной штриховки и отдельных кривых по хребтам..."))
        geoms_det: Optional[List[Tuple[str, List[RibbonGeom]]]] = [] if use_color else None
        layers_det = build_detailed_ribbons(
            lum=lum,
            depth=depth,
            darkness=darkness,
            step_px=step_px,
            depth_sigma=args.depth_sigma,
            flow_sigma=args.flow_sigma,
            cross_angle_deg=args.cross_angle,
            highlight_cut=args.detail_highlight_cut,
            ridge_strength_mult=args.detail_ridge_strength,
            include_light_ridges=(not args.no_light_ridges and not args.transparent_bg),
            max_w_ratio=args.max_width_ratio,
            gamma=args.gamma,
            min_length=args.min_length,
            max_steps=args.max_steps,
            simplify_tol=args.simplify_tol,
            scale=scale,
            geoms_by_layer=geoms_det,
            cache=cache,
            depth_sig=depth_sig,
            darkness_sig=darkness_sig,
            seed_val=args.seed,
        )
        print(t(f"[4/4] Saving SVG to '{output_path}'...", f"[4/4] Сохранение SVG в '{output_path}'..."))
        if use_color and rgb_arr is not None and geoms_det is not None:
            color_layers = colorize_ribbons_to_layers(
                geoms_det,
                rgb_arr,
                palette,
                args.color_mode,
                step_px,
                split_delta,
                args.marker_width_mult,
                scale,
                args.simplify_tol,
                args.seed,
            )
            if not args.no_color_ink:
                ink_accents = _get_ink_accents()
            total = write_color_ribbon_svg(
                output_path, color_layers, w, h, args.width_mm, brush_opacity, args.bg_color, args.transparent_bg, ink_accents, ink_w_px
            )
        else:
            total = write_ribbon_svg(
                output_path,
                layers_det,
                w,
                h,
                args.width_mm,
                args.stroke_color,
                args.bg_color,
                args.transparent_bg,
                layer_colors={"layer-5-light-ridges": args.bg_color},
            )
        size_kb = os.path.getsize(output_path) / 1024.0
        print(t(f"Done: {total} ribbons, {size_kb:.1f} KB.", f"Готово: {total} лент, {size_kb:.1f} КБ."))
        if args.save_png:
            png_path = output_path.with_suffix(".png")
            pw, ph = render_svg_to_png(output_path, png_path, w, h, args.png_scale, args.transparent_bg, args.bg_color)
            pkb = os.path.getsize(png_path) / 1024.0
            print(t(f"PNG saved: '{png_path}' ({pw}x{ph} px, {pkb:.1f} KB).", f"PNG сохранён: '{png_path}' ({pw}x{ph} px, {pkb:.1f} КБ)."))
        _print_cache_summary()
        return

    # Mode 4: plotter (ETF + dashes + shadow cross-hatch + major contours)
    print(t("[2/4] Building ETF + depth orientation field & contours...", "[2/4] Построение поля направлений (ETF + глубина) и контуров..."))
    layers_p, nx, ny, nz = build_plotter_layers(
        lum=lum,
        depth=depth,
        darkness=darkness,
        step_px=step_px,
        depth_sigma=args.depth_sigma,
        flow_sigma=args.flow_sigma,
        dash_cycle_mult=args.dash_cycle,
        solid_threshold=args.solid_threshold,
        use_contours=not args.no_contours,
        contour_percentile=args.contour_percentile,
        use_shadow_fill=not args.no_shadow_fill,
        use_sort=not args.no_sort,
        min_length=args.min_length,
        max_steps=args.max_steps,
        simplify_tol=args.simplify_tol,
        rng=rng,
        cache=cache,
        depth_sig=depth_sig,
        darkness_sig=darkness_sig,
        seed_val=args.seed,
    )
    if args.save_maps:
        save_debug_maps(output_path, depth, darkness, nx, ny, nz)

    print(t(f"[4/4] Saving SVG to '{output_path}'...", f"[4/4] Сохранение SVG в '{output_path}'..."))
    if use_color and rgb_arr is not None:
        color_strokes = colorize_strokes_to_layers(
            layers_p, rgb_arr, palette, split_delta, args.simplify_tol
        )
        if args.color_mode == "marker":
            brush_w_px = max(args.pen_width * 1.9, step_px * 0.78 * args.marker_width_mult)
        else:
            brush_w_px = max(0.85, args.pen_width * 1.05)
        if not args.no_color_ink:
            ink_accents = _get_ink_accents()
        total_paths, total_points = write_color_stroke_svg(
            output_path=output_path,
            color_layers=color_strokes,
            img_w=w,
            img_h=h,
            width_mm=args.width_mm,
            stroke_w_px=brush_w_px,
            brush_opacity=brush_opacity,
            bg_color=args.bg_color,
            transparent_bg=args.transparent_bg,
            ink_accents=ink_accents,
            ink_width_px=ink_w_px,
        )
    else:
        total_paths, total_points = write_plotter_svg(
            output_path=output_path,
            layers=layers_p,
            img_w=w,
            img_h=h,
            width_mm=args.width_mm,
            pen_width=args.pen_width,
            pen_width_mm=args.pen_width_mm,
            stroke_color=args.stroke_color,
            bg_color=args.bg_color,
            transparent_bg=args.transparent_bg,
        )
    size_kb = os.path.getsize(output_path) / 1024.0
    print(t(f"Done: {total_paths} lines, {total_points} nodes, {size_kb:.1f} KB.", f"Готово: {total_paths} линий, {total_points} узлов, {size_kb:.1f} КБ."))
    if args.save_png:
        png_path = output_path.with_suffix(".png")
        pw, ph = render_svg_to_png(output_path, png_path, w, h, args.png_scale, args.transparent_bg, args.bg_color)
        pkb = os.path.getsize(png_path) / 1024.0
        print(t(f"PNG saved: '{png_path}' ({pw}x{ph} px, {pkb:.1f} KB).", f"PNG сохранён: '{png_path}' ({pw}x{ph} px, {pkb:.1f} КБ)."))
    _print_cache_summary()


if __name__ == "__main__":
    main()
