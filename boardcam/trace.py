# -*- coding: utf-8 -*-
"""boardcam.trace — детерминированная трассировка эскизов деревянных досок.

OpenCV извлекает внешний контур и контур кармана из фотографии эскиза;
LLM читает только надписи и размеры.
"""

from dataclasses import dataclass, field
import base64
import json
import math
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from pydantic import BaseModel, Field as PydanticField
import shapely
from shapely.geometry import Polygon
import shapely.validation

from . import i18n, photo


# =============================================================================
# 1. Pydantic-схема ответа LLM и структуры данных
# =============================================================================

class OtherFeature(BaseModel):
    type: str
    x_mm: Optional[float] = None
    y_mm: Optional[float] = None
    d_mm: Optional[float] = None
    depth_mm: Optional[float] = None


class TranscriptionItem(BaseModel):
    label: str
    meaning: str


class LLMSketchSpec(BaseModel):
    rotate_deg: int = PydanticField(default=0)
    outline_size_mm: Optional[List[Optional[float]]] = None
    units_detected: str = PydanticField(default="mm")
    thickness_mm: Optional[float] = None
    pocket_depth_mm: Optional[float] = None
    other_features: List[OtherFeature] = PydanticField(default_factory=list)
    transcription: List[TranscriptionItem] = PydanticField(default_factory=list)
    confidence: float = PydanticField(default=1.0)
    assumptions: List[str] = PydanticField(default_factory=list)


@dataclass
class SketchSpec:
    rotate_deg: int = 0
    size_mm: List[float] = field(default_factory=lambda: [200.0, 200.0])
    thickness_mm: float = 22.0
    pocket_depth_mm: float = 12.0
    min_wall_mm: float = 10.0
    bowl_r_mm: float = 6.35
    threshold_method: str = "otsu"  # "otsu" или "adaptive"
    smoothing_strength: float = 1.0
    rdp_tolerance_mm: float = 0.3
    max_contour_points: int = 400
    units_detected: str = "mm"
    other_features: List[Dict[str, Any]] = field(default_factory=list)
    transcription: List[Dict[str, str]] = field(default_factory=list)
    confidence: float = 1.0
    assumptions: List[str] = field(default_factory=list)
    guessed: List[str] = field(default_factory=list)    # чего нет на рисунке: "size", "thickness", "pocket_depth"
    outer: bool = False     # доска - внешний прямоугольник рисунка, а не фигура внутри него
    stretch: bool = False   # обе стороны точно по size_mm; иначе один масштаб по большей
    margin: float = 0.0     # поле вокруг тесно обрезанного фото, доля стороны: у края кадра штрих не читается


@dataclass
class TraceResult:
    outline_pts: List[List[float]] = field(default_factory=list)
    pocket_pts: List[List[float]] = field(default_factory=list)
    scale_px_per_mm: float = 1.0
    scale_mm_per_px: float = 1.0
    size_mm: List[float] = field(default_factory=lambda: [0.0, 0.0])
    bbox_mm: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0, 0.0])
    warnings: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)
    outer_found: bool = False   # вокруг обведённой фигуры есть прямоугольник: рамка заготовки или сама доска
    image_px: List[int] = field(default_factory=lambda: [0, 0])     # размер повёрнутого фото без поля
    to_px: List[float] = field(default_factory=list)    # [kx, ky, x0, y0]: точка фото = (x0 + x*kx, y0 - y*ky)
    success: bool = True
    scad_code: str = ""
    scad_path: Optional[str] = None
    json_path: Optional[str] = None
    debug_path: Optional[str] = None


# =============================================================================
# 2. Предобработка изображения и OpenCV конвейер
# =============================================================================

def get_exif_orientation(image_path: str) -> Optional[int]:
    """Чтение тега Orientation (0x0112) из JPEG без внешних зависимостей."""
    try:
        with open(image_path, "rb") as f:
            data = f.read(65536)
        idx = data.find(b"Exif\x00\x00")
        if idx == -1:
            return None
        tiff = data[idx + 6:]
        endian = "<" if tiff[:2] == b"II" else ">"
        import struct
        magic = struct.unpack(endian + "H", tiff[2:4])[0]
        if magic != 42:
            return None
        ifd0_offset = struct.unpack(endian + "I", tiff[4:8])[0]
        num_entries = struct.unpack(endian + "H", tiff[ifd0_offset:ifd0_offset + 2])[0]
        for i in range(num_entries):
            entry = tiff[ifd0_offset + 2 + i * 12:ifd0_offset + 2 + (i + 1) * 12]
            tag, typ, cnt, val = struct.unpack(endian + "HHI4s", entry)
            if tag == 0x0112:
                return struct.unpack(endian + "H", val[:2])[0]
    except Exception:
        pass
    return None


def rotate_image(img: np.ndarray, deg: int) -> np.ndarray:
    """Поворот изображения.

    90 градусов CCW (или 270 CW) делает фото IMG_2472 вертикальным с черешком внизу.
    deg нормализуется по модулю 360.
    """
    deg = int(deg) % 360
    if deg == 0:
        return img
    elif deg == 90:
        return cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)
    elif deg == 180:
        return cv2.rotate(img, cv2.ROTATE_180)
    elif deg == 270:
        return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    else:
        # Произвольный угол
        h, w = img.shape[:2]
        center = (w / 2.0, h / 2.0)
        M = cv2.getRotationMatrix2D(center, deg, 1.0)
        return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def load_image(image_path: str, rotate_deg: int = 0, lang: str = None) -> np.ndarray:
    """Загрузка изображения, учёт EXIF и поворот по rotate_deg."""
    if not os.path.isfile(image_path):
        raise FileNotFoundError(i18n.t("errors.trace.image_not_found", lang, path=image_path))

    img = cv2.imread(image_path)
    if img is None:
        raise ValueError(i18n.t("errors.trace.image_read", lang, path=image_path))

    # В OpenCV 4+ IMREAD_COLOR обычно уже применяет EXIF orientation.
    # Дополнительно поворачиваем по spec.rotate_deg:
    if rotate_deg:
        img = rotate_image(img, rotate_deg)
    return img


def extract_ink_mask(img: np.ndarray, thresh_method: str = "otsu", debug: bool = False) -> Tuple[np.ndarray, np.ndarray]:
    """Устранение неравномерного освещения и бинаризация карандашного штриха."""
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # Деление на фон: медиана, в отличие от среднего, не темнеет от штриховки и стола за листом
    k = max(3, int(max(h, w) * 0.0375) | 1)
    small = cv2.resize(gray, (max(1, w // 4), max(1, h // 4)), interpolation=cv2.INTER_AREA)
    bg = cv2.resize(cv2.medianBlur(small, k), (w, h))
    norm = cv2.divide(gray, bg, scale=255)

    if thresh_method == "adaptive":
        block_size = int(max(h, w) * 0.05) | 1
        ink = cv2.adaptiveThreshold(norm, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                    cv2.THRESH_BINARY_INV, block_size, 10)
    else:
        # Otsu по умолчанию
        _, ink = cv2.threshold(norm, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        # Чёрный стол сдвигает порог, и бледный карандаш пропадает: считаем порог ещё раз без него
        paper = norm[dark_edges(ink) == 0]
        if paper.size:
            level, _ = cv2.threshold(paper.reshape(-1, 1), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            ink = (norm <= level).astype(np.uint8) * 255

    ink = cv2.bitwise_and(ink, cv2.bitwise_not(ruled_lines(img, ink)))
    return cv2.bitwise_and(ink, cv2.bitwise_not(dark_edges(ink))), norm


def ruled_lines(img: np.ndarray, ink: np.ndarray) -> np.ndarray:
    """Синие линейки тетради: они синее бумаги, карандаш нет. Рисунок синей ручкой не трогаем."""
    b = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)[:, :, 2].astype(np.float32)
    k = int(max(img.shape[:2]) * 0.15) | 1
    bluer = cv2.GaussianBlur(b, (k, k), 0) - cv2.GaussianBlur(b, (3, 3), 0)
    share = np.count_nonzero((bluer > 5) & (ink > 0)) / max(1, np.count_nonzero(ink))
    if not 0.08 < share < 0.5:
        return np.zeros_like(ink)
    return ((bluer > 4) & (ink > 0)).astype(np.uint8) * 255


def dark_edges(ink: np.ndarray) -> np.ndarray:
    """Стол или фон за листом: сплошное тёмное пятно у края кадра. Штрих намного тоньше."""
    h, w = ink.shape[:2]
    k = max(9, int(max(h, w) * 0.025)) | 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    solid = cv2.morphologyEx(cv2.copyMakeBorder(ink, k, k, k, k, cv2.BORDER_REPLICATE), cv2.MORPH_OPEN, kernel)[k:-k, k:-k]
    n, labels, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    m = int(max(h, w) * 0.01)
    out = np.zeros_like(ink)
    for i in range(1, n):
        x, y, bw, bh = stats[i, :4]
        if x <= m or y <= m or x + bw >= w - m or y + bh >= h - m:
            out[labels == i] = 255
    return cv2.dilate(out, kernel)


def filter_junk(ink: np.ndarray, debug: bool = False) -> np.ndarray:
    """Маскирование краёв изображения (~3%), штрихкода и мелкого шума."""
    h, w = img_shape = ink.shape[:2]
    clean_ink = ink.copy()

    # 1. Обнуляем поля по периметру (~3%)
    m_x = max(2, int(w * 0.03))
    m_y = max(2, int(h * 0.03))
    clean_ink[:m_y, :] = 0
    clean_ink[-m_y:, :] = 0
    clean_ink[:, :m_x] = 0
    clean_ink[:, -m_x:] = 0

    # 2. Мелкий шум и штрихкод. Прямые линии не трогаем: ими нарисованы и края доски
    ret, labels, stats, centroids = cv2.connectedComponentsWithStats(clean_ink, connectivity=8)
    filtered = np.zeros_like(clean_ink)

    for i in range(1, ret):
        area = int(stats[i, cv2.CC_STAT_AREA])
        bx = int(stats[i, cv2.CC_STAT_LEFT])
        by = int(stats[i, cv2.CC_STAT_TOP])
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])

        # Отдельные точки. Короткий штрих бледной линии нужен, чтобы контур замкнулся
        if area < 5:
            continue

        # Проверка на полосы штрихкода (высокое соотношение сторон на краю)
        aspect = max(bw, bh) / (min(bw, bh) + 1e-3)
        if (bx > w * 0.85 or by > h * 0.85 or bx < w * 0.15 or by < h * 0.15) and aspect > 8 and area < 400:
            continue

        filtered[labels == i] = 255

    return filtered


MIN_BOARD_SHARE = 0.02     # доска занимает не меньше этой доли кадра; цифры и глаза мельче
HATCH_LEVEL = 232         # яркость (бумага — 255), темнее которой пиксель может быть штриховкой
MIN_POCKET_SHARE = 0.05    # карман — не меньше этой доли доски; толстый штрих мельче


def _closed_regions(ink: np.ndarray, k_close: int, k_open: int) -> List[np.ndarray]:
    """Наружные границы замкнутых фигур; одиночные линии (хвост штриха, выноска, размер) отброшены."""
    h, w = ink.shape[:2]
    closed = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_close, k_close)))
    # Поле в 1 px не даёт рисунку отрезать угол кадра от заливки
    flood = cv2.copyMakeBorder(closed, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    cv2.floodFill(flood, np.zeros((h + 4, w + 4), np.uint8), (0, 0), 128)
    enclosed = (flood[1:-1, 1:-1] != 128).astype(np.uint8) * 255
    enclosed = cv2.morphologyEx(enclosed, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_open, k_open)))
    return cv2.findContours(enclosed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]


def _inner_radius(contour: np.ndarray) -> float:
    """Радиус наибольшей окружности внутри контура, px."""
    x, y, w, h = cv2.boundingRect(contour)
    mask = np.zeros((h + 2, w + 2), np.uint8)
    cv2.drawContours(mask, [contour], -1, 255, -1, offset=(1 - x, 1 - y))
    return float(cv2.distanceTransform(mask, cv2.DIST_L2, 5).max())


def _hatched(contour: np.ndarray, norm: np.ndarray) -> bool:
    """Фигура заштрихована почти целиком: это карман, а не доска."""
    x, y, w, h = cv2.boundingRect(contour)
    mask = np.zeros((h, w), np.uint8)
    cv2.drawContours(mask, [contour], -1, 255, -1, offset=(-x, -y))
    side = min(w, h)
    e, k = max(3, int(side * 0.1)) | 1, max(3, int(side * 0.08)) | 1
    inner = cv2.erode(cv2.copyMakeBorder(mask, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0), np.ones((e, e), np.uint8))[1:-1, 1:-1]
    dark = (norm[y:y + h, x:x + w] < HATCH_LEVEL).astype(np.uint8) * 255
    dark = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    return np.count_nonzero(dark & inner) > 0.7 * max(1, np.count_nonzero(inner))


def _inside(a: np.ndarray, b: np.ndarray) -> bool:
    """Контур a лежит внутри b и заметно меньше его."""
    ax, ay, aw, ah = cv2.boundingRect(a)
    bx, by, bw, bh = cv2.boundingRect(b)
    return ax >= bx and ay >= by and ax + aw <= bx + bw and ay + ah <= by + bh and aw * ah < 0.9 * bw * bh


def find_outer_outline(filtered_ink: np.ndarray, debug: bool = False, lang: str = None, norm: np.ndarray = None,
                       outer: bool = False, frames: list = None) -> Tuple[np.ndarray, np.ndarray, List[str]]:
    """Замыкание контура, flood-fill снаружи и выделение наружного контура доски.

    Прямоугольник вокруг фигуры - рамка заготовки, а пустой или с одной штриховкой внутри (нужен norm) - сама доска.
    outer: доска - внешний прямоугольник, что бы в нём ни было. frames: сюда кладутся найденные прямоугольники.
    """
    frames = [] if frames is None else frames
    h, w = filtered_ink.shape[:2]
    warnings = []

    # Разрывы карандаша закрываем всё более крупным ядром
    k_close = max(5, int(max(h, w) * 0.012)) | 1
    k_open = max(3, int(k_close * 0.8)) | 1
    outline, touches, seen = None, False, False
    best_r, best_step = 0.0, None
    for step in (0.8, 1.25, 2, 3):
        valid, inks = [], [filtered_ink]
        while inks:
            layer = inks.pop()
            for c in _closed_regions(layer, max(3, int(k_close * step)) | 1, k_open):
                area = cv2.contourArea(c)
                if area < MIN_BOARD_SHARE * h * w:
                    continue
                seen = True
                bx, by, bw, bh = cv2.boundingRect(c)
                if bx <= 2 or by <= 2 or bx + bw >= w - 2 or by + bh >= h - 2:
                    touches = True
                    continue
                # Прямоугольник — это рамка заготовки или размеров: доска нарисована внутри
                (_, (rw, rh), _) = cv2.minAreaRect(c)
                if area / max(1.0, rw * rh) > 0.9:
                    mask = np.zeros((h, w), np.uint8)
                    cv2.drawContours(mask, [c], -1, 255, -1)
                    inner = cv2.erode(mask, np.ones((3 * k_close, 3 * k_close), np.uint8))
                    inks.append(cv2.bitwise_and(layer, inner))
                    frames.append(c)
                    continue
                valid.append(c)
        # Доска — самая «толстая» фигура: полоса между размерными линиями бывает больше по площади.
        # Ядро крупнее берём, только если с ним замкнулось заметно больше (тело, а не одна голова).
        for c in valid:
            r = _inner_radius(c)
            if r > best_r * (1.0 if step == best_step else 1.25):
                outline, best_r, best_step = c, r, step

    # Свои кромки прямоугольная доска находит на первом шаге, дальше те же рамки повторяются
    boards = [f for f in frames if norm is None or not _hatched(f, norm)]
    if outer and frames:
        outline = max(frames, key=_inner_radius)
    elif boards and (outline is None or norm is not None and _hatched(outline, norm)):
        around = [f for f in boards if outline is None or _inside(outline, f)]
        leaves = [f for f in around if not any(_inside(g, f) for g in around)]
        outline = max(leaves, key=_inner_radius, default=outline)

    if outline is None:
        if touches:
            raise ValueError(i18n.t("errors.trace.contour_touches_border", lang))
        raise ValueError(i18n.t("errors.trace.no_valid_contour" if seen else "errors.trace.no_contour", lang))

    # Маска контура
    outline_mask = np.zeros((h, w), np.uint8)
    cv2.drawContours(outline_mask, [outline], -1, 255, -1)

    return outline, outline_mask, warnings


def find_pocket(clean_ink: np.ndarray, norm: np.ndarray, outline_contour: np.ndarray, outline_mask: np.ndarray,
                debug: bool = False, lang: str = None) -> Tuple[Optional[np.ndarray], List[str]]:
    """Выделение кармана по штриховке внутри контура доски.

    Берётся яркость фото, а не маска чернил: бледная штриховка в маску не попадает.
    """
    h, w = clean_ink.shape[:2]
    warnings = []
    bbox = cv2.boundingRect(outline_contour)
    bw, bh = bbox[2], bbox[3]

    # Сжатие маски контура, чтобы отрезать саму наружную линию доски
    erode_r = max(3, int(min(bw, bh) * 0.02))
    kernel_erode = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (erode_r * 2 + 1, erode_r * 2 + 1))
    inner_mask = cv2.erode(outline_mask, kernel_erode)

    outline_area = cv2.contourArea(outline_contour)
    # Закрытие сливает соседние штрихи в пятно, раскрытие стирает одиночные линии: остаётся только штриховка
    side = min(bw, bh)
    p_mask = ((norm < HATCH_LEVEL) & (inner_mask > 0)).astype(np.uint8) * 255
    for op, share in ((cv2.MORPH_CLOSE, 0.04), (cv2.MORPH_OPEN, 0.07), (cv2.MORPH_CLOSE, 0.07)):
        k = max(3, int(side * share)) | 1
        p_mask = cv2.morphologyEx(p_mask, op, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    p_mask = cv2.bitwise_and(p_mask, inner_mask)
    p_conts, _ = cv2.findContours(p_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    valid_p = [c for c in p_conts if MIN_POCKET_SHARE * outline_area < cv2.contourArea(c) < 0.85 * outline_area]
    if valid_p:
        return max(valid_p, key=cv2.contourArea), warnings

    # Fallback: поиск замкнутой внутренней петли
    # Отступ от края больше: двойной штрих самой доски не должен сойти за петлю
    e = max(5, int(min(bw, bh) * 0.04)) * 2 + 1
    ink_inside = cv2.bitwise_and(clean_ink, cv2.erode(outline_mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (e, e))))
    k_inner = max(5, int(min(bw, bh) * 0.03)) | 1
    kernel_in = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_inner, k_inner))
    inner_closed = cv2.morphologyEx(ink_inside, cv2.MORPH_CLOSE, kernel_in)
    p_flood = inner_closed.copy()
    p_mask = np.zeros((h + 2, w + 2), np.uint8)
    cv2.floodFill(p_flood, p_mask, (0, 0), 128)
    inner_filled = (p_flood != 128).astype(np.uint8) * 255
    fb_conts, _ = cv2.findContours(inner_filled, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    valid_fb = [c for c in fb_conts if MIN_POCKET_SHARE * outline_area < cv2.contourArea(c) < 0.85 * outline_area]
    if valid_fb:
        pocket = max(valid_fb, key=cv2.contourArea)
        warnings.append(i18n.t("trace.warn.pocket_fallback", lang))
        return pocket, warnings

    warnings.append(i18n.t("trace.warn.pocket_not_found", lang))
    return None, warnings


# =============================================================================
# 3. Масштабирование, сглаживание и валидация контуров в миллиметрах
# =============================================================================

def periodic_smooth(pts: np.ndarray, strength: float = 1.0) -> np.ndarray:
    """Периодическое гауссовское сглаживание координат замкнутого контура."""
    n = len(pts)
    if n < 6 or strength <= 0:
        return pts

    sigma = max(0.5, float(strength) * 2.0)
    k_radius = int(math.ceil(3 * sigma))
    if k_radius * 2 + 1 >= n:
        k_radius = max(1, (n - 1) // 2)
    indices = np.arange(-k_radius, k_radius + 1)
    kernel = np.exp(-0.5 * (indices / sigma) ** 2)
    kernel /= kernel.sum()

    padded_x = np.pad(pts[:, 0], k_radius, mode="wrap")
    padded_y = np.pad(pts[:, 1], k_radius, mode="wrap")
    smooth_x = np.convolve(padded_x, kernel, mode="valid")
    smooth_y = np.convolve(padded_y, kernel, mode="valid")
    return np.column_stack([smooth_x, smooth_y])


def resample_arc_length(pts: np.ndarray, step_mm: float = 1.0) -> np.ndarray:
    """Передискретизация замкнутого контура по длине дуги с равномерным шагом ~step_mm."""
    n = len(pts)
    if n < 3:
        return pts

    diffs = np.diff(pts, axis=0, append=pts[:1])
    dists = np.hypot(diffs[:, 0], diffs[:, 1])
    total_length = np.sum(dists)
    if total_length < step_mm:
        return pts

    cum_dist = np.concatenate([[0.0], np.cumsum(dists)])
    # Замкнутый ряд координат для интерполяции
    loop_pts = np.vstack([pts, pts[:1]])

    num_samples = max(8, int(round(total_length / step_mm)))
    sample_dists = np.linspace(0.0, total_length, num_samples, endpoint=False)

    sampled_x = np.interp(sample_dists, cum_dist, loop_pts[:, 0])
    sampled_y = np.interp(sample_dists, cum_dist, loop_pts[:, 1])
    return np.column_stack([sampled_x, sampled_y])


def largest_polygon(geom) -> Polygon:
    """Самый большой многоугольник; make_valid вкладывает MultiPolygon в коллекцию."""
    if geom.geom_type == "Polygon":
        return geom
    return max((largest_polygon(g) for g in getattr(geom, "geoms", [])), key=lambda p: p.area, default=Polygon())


POCKET_R = (11.0, 10.5)     # дно со скруглением 6.35 режет фреза D19.05 (R9.53), миллиметр — запас на узкие места


def pocket_radius(pocket_pts: List[List[float]]) -> Tuple[float, float]:
    """-> (скругление выступов, доля площади, которая после него остаётся одним карманом).

    Скругление стирает всё, что уже двух радиусов, поэтому берётся наибольшее, при котором цело 90 %.
    """
    poly = Polygon(pocket_pts).buffer(0)
    best = (POCKET_R[-1], 0.0)
    for r in POCKET_R:
        kept = largest_polygon(poly.buffer(-r).buffer(r)).area / poly.area if poly.area else 0.0
        if kept >= 0.9:
            return r, kept
        if kept > best[1]:
            best = (r, kept)
    return best


TIP_R = 5.0     # tip_r в шаблоне .scad


def rounded(pts: List[List[float]], convex_r: float, concave_r: float) -> List[List[float]]:
    """Контур после скруглений шаблона .scad: таким его и вырежет фреза."""
    p = Polygon(pts).buffer(0).buffer(-convex_r, join_style=2).buffer(convex_r)
    p = largest_polygon(p.buffer(concave_r, join_style=2).buffer(-concave_r))
    return [[round(x, 3), round(y, 3)] for x, y in list(p.exterior.coords)[:-1]]


def drop_thin_parts(outline_pts: List[List[float]]) -> Tuple[List[List[float]], float]:
    """-> (контур без кусков, которые скругление tip_r отрывает от доски, доля потерянной площади)."""
    poly = Polygon(outline_pts).buffer(0)
    core = poly.buffer(-TIP_R)
    if core.geom_type == "Polygon" or core.is_empty:
        return outline_pts, 0.0
    body = largest_polygon(largest_polygon(core).buffer(TIP_R * 1.2).intersection(poly))
    ring = shapely.geometry.polygon.orient(body, sign=1.0).exterior.coords
    return [[round(x, 3), round(y, 3)] for x, y in list(ring)[:-1]], 1.0 - body.area / poly.area


def clean_and_simplify_contour(pts_mm: np.ndarray, rdp_tolerance: float = 0.3,
                               max_points: int = 400, strength: float = 1.0) -> List[List[float]]:
    """Периодическое сглаживание, ресемплинг, RDP-упрощение, ориентация CCW и валидация через shapely."""
    # 1. Периодическое сглаживание
    smoothed = periodic_smooth(pts_mm, strength=strength)

    # 2. Ресемплинг с шагом ~1.0 мм
    resampled = resample_arc_length(smoothed, step_mm=1.0)

    # 3. Формирование полигона в Shapely
    poly = Polygon(resampled)
    if not poly.is_valid:
        poly = largest_polygon(shapely.validation.make_valid(poly))

    # 4. RDP-упрощение с адаптивным подбором допуска до <= max_points
    tol = rdp_tolerance
    simplified_poly = poly.simplify(tol, preserve_topology=True)
    coords = list(simplified_poly.exterior.coords)[:-1]

    while len(coords) > max_points and tol < 3.0:
        tol += 0.1
        simplified_poly = poly.simplify(tol, preserve_topology=True)
        coords = list(simplified_poly.exterior.coords)[:-1]

    # 5. Ориентация CCW (против часовой стрелки)
    poly_oriented = shapely.geometry.polygon.orient(Polygon(coords), sign=1.0)
    final_pts = [[round(float(p[0]), 3), round(float(p[1]), 3)] for p in list(poly_oriented.exterior.coords)[:-1]]
    return final_pts


def transform_contours(outline_c: np.ndarray, pocket_c: Optional[np.ndarray],
                       spec: SketchSpec, lang: str = None) -> Tuple[List[List[float]], List[List[float]], float, float, List[str]]:
    """Масштабирование к spec.size_mm, отражение Y и центрирование (0,0) по контракту leaf.scad."""
    warnings = []
    bx, by, bw, bh = cv2.boundingRect(outline_c)
    if bw <= 0 or bh <= 0:
        raise ValueError(i18n.t("errors.trace.bad_bbox", lang))

    target_w, target_h = float(spec.size_mm[0]), float(spec.size_mm[1])
    # Задана одна сторона: вторая берётся из пропорций рисунка
    target_w = target_w or target_h * bw / bh
    target_h = target_h or target_w * bh / bw
    spec.size_mm = [round(target_w, 2), round(target_h, 2)]
    scale_x = target_w / float(bw)
    scale_y = target_h / float(bh)

    diff = abs(scale_x - scale_y) / max(scale_x, scale_y)
    if diff > 0.03 and not spec.stretch:
        warnings.append(
            i18n.t("trace.warn.aspect_ratio", lang, target_w=target_w, target_h=target_h, diff=diff * 100.0)
        )

    # Равномерный масштаб по большей стороне
    scale_mm_per_px = max(target_w, target_h) / float(max(bw, bh))
    scale_px_per_mm = 1.0 / scale_mm_per_px
    if not spec.stretch:
        scale_x = scale_y = scale_mm_per_px

    # Центрирование в (0, 0)
    cx_px = bx + bw / 2.0
    cy_px = by + bh / 2.0

    def to_mm(pts_px: np.ndarray) -> np.ndarray:
        pts = pts_px.reshape(-1, 2).astype(np.float64)
        x_mm = (pts[:, 0] - cx_px) * scale_x
        # Переворот оси Y (в картинке Y вниз, в CAD Y вверх)
        y_mm = -(pts[:, 1] - cy_px) * scale_y
        return np.column_stack([x_mm, y_mm])

    outline_mm_raw = to_mm(outline_c)
    outline_clean = clean_and_simplify_contour(
        outline_mm_raw,
        rdp_tolerance=spec.rdp_tolerance_mm,
        max_points=spec.max_contour_points,
        strength=spec.smoothing_strength
    )

    pocket_clean = []
    if pocket_c is not None:
        pocket_mm_raw = to_mm(pocket_c)
        pocket_clean = clean_and_simplify_contour(
            pocket_mm_raw,
            rdp_tolerance=spec.rdp_tolerance_mm,
            max_points=spec.max_contour_points,
            strength=spec.smoothing_strength
        )

    return outline_clean, pocket_clean, scale_px_per_mm, scale_mm_per_px, warnings


def validate_contours(outline_pts: List[List[float]], pocket_pts: List[List[float]],
                      spec: SketchSpec, blank_x: float, blank_y: float, lang: str = None) -> Tuple[Dict[str, Any], List[str], List[str]]:
    """Валидация геометрии: зазор кармана до края, вписывание в заготовку, площадь."""
    warnings = []
    errors = []
    metrics = {}

    outline_poly = Polygon(outline_pts)
    if not outline_poly.is_valid:
        outline_poly = shapely.validation.make_valid(outline_poly)

    min_x, min_y, max_x, max_y = outline_poly.bounds
    actual_w = max_x - min_x
    actual_h = max_y - min_y
    metrics["outline_width_mm"] = round(actual_w, 2)
    metrics["outline_height_mm"] = round(actual_h, 2)
    metrics["outline_area_cm2"] = round(outline_poly.area / 100.0, 2)
    metrics["outline_points_count"] = len(outline_pts)

    # Проверка заготовки
    if actual_w + 20.0 > blank_x or actual_h + 20.0 > blank_y:
        errors.append(
            i18n.t("errors.trace.blank_fit", lang, w=actual_w, h=actual_h, blank_x=blank_x, blank_y=blank_y)
        )

    if pocket_pts:
        pocket_poly = Polygon(pocket_pts)
        if not pocket_poly.is_valid:
            pocket_poly = shapely.validation.make_valid(pocket_poly)

        metrics["pocket_area_cm2"] = round(pocket_poly.area / 100.0, 2)
        metrics["pocket_points_count"] = len(pocket_pts)

        # Проверка, что карман внутри контура
        if not outline_poly.contains(pocket_poly):
            warnings.append(i18n.t("trace.warn.pocket_outside", lang))

        # Измерение минимального расстояния до наружного контура
        measured_wall = outline_poly.exterior.distance(pocket_poly)
        metrics["measured_min_wall_mm"] = round(measured_wall, 2)

        if measured_wall < spec.min_wall_mm:
            warnings.append(
                i18n.t("trace.warn.wall_thin", lang, wall=measured_wall, min=spec.min_wall_mm)
            )
    else:
        metrics["pocket_area_cm2"] = 0.0
        metrics["pocket_points_count"] = 0
        metrics["measured_min_wall_mm"] = None

    return metrics, warnings, errors


# =============================================================================
# 4. Генерация OpenSCAD по контракту leaf.scad
# =============================================================================

SCAD_TEMPLATE = """// =============================================================================
//  Traced sketch board — сгенерировано boardcam.trace
// =============================================================================
//  Контур и карман извлечены детерминированно из эскиза через OpenCV.
//  Контракт boardcam совпадает с leaf.scad (кленовый лист).
// =============================================================================

/* [Заготовка] */
// Заготовка по X, мм
blank_x = {blank_x};         // [150:5:800]
// Заготовка по Y, мм
blank_y = {blank_y};         // [150:5:800]
// Толщина заготовки, мм
blank_thick = {blank_thick}; // [12:1:60]

/* [Изделие] */
// Габарит изделия по X, мм
size_x = {size_x};           // [100:2:760]
// Габарит изделия по Y, мм
size_y = {size_y};           // [100:2:760]
// Высота, мм
thick = {thick};             // [12:1:60]
// Скругление остриёв наружного контура, мм
tip_r = 5;                   // [3:0.5:20]
// Скругление выемок наружного контура, мм
notch_r = 5;                 // [4:0.5:20]
// Ширина бортика, мм
rim_w = {rim_w};             // [6:1:40]
// Глубина кармана, мм
pocket_depth = {pocket_depth}; // [4:0.5:20]
// Скругление выступов кармана в плане, мм
pocket_r = {pocket_r};               // [6:0.05:40]

/* [Hidden] */
export = "";
seg_2d = 0.5;
seg_3d = 2.0;
floor_style = "steps";
floor_steps = 12;
bowl_r = {bowl_r};

// ---------------------------------------------------------------- геометрия ---

// точки записаны для этого размера; size_x и size_y его растягивают
size_k = [size_x / {pts_x}, size_y / {pts_y}];
outline_pts = [
{outline_points_str}
];

{pocket_pts_definition}

function fn_for(r, seg) = max(16, ceil(2 * PI * r / seg));

module outline_region(seg) {{
    offset(r = -notch_r, $fn = fn_for(notch_r, seg)) offset(delta = notch_r)
        offset(r = tip_r, $fn = fn_for(tip_r, seg)) offset(delta = -tip_r)
            scale(size_k) polygon(outline_pts);
}}

{feature_region_module}

module feature_cut(k, seg) {{
    eps = 0.01;
    if (floor_style == "exact") {{
        minkowski() {{
            translate([0, 0, -pocket_depth + bowl_r])
                linear_extrude(pocket_depth + 2) offset(delta = -bowl_r) feature_region(k, seg);
            sphere(r = bowl_r, $fn = 32);
        }}
    }} else {{
        for (s = [0 : floor_steps - 1]) {{
            h0 = bowl_r * (1 - cos(90 * s / floor_steps));
            h1 = bowl_r * (1 - cos(90 * (s + 1) / floor_steps));
            d  = bowl_r * (1 - sin(90 * (s + 0.5) / floor_steps));
            if (h0 < pocket_depth)
                translate([0, 0, -pocket_depth + h0 - eps])
                    linear_extrude(min(h1, pocket_depth + 1) - h0 + 2 * eps)
                        offset(delta = -d) feature_region(k, seg);
        }}
        if (pocket_depth > bowl_r)
            translate([0, 0, -pocket_depth + bowl_r - eps])
                linear_extrude(pocket_depth - bowl_r + 1 + eps) feature_region(k, seg);
    }}
}}

module model() {{
    $fa = 2;
    difference() {{
        translate([0, 0, -thick]) linear_extrude(thick) outline_region(seg_3d);
        {model_feature_cuts}
    }}
}}

// ------------------------------------------------------------- контракт boardcam ---

function messages() = concat(
    (pocket_depth > thick - 3)
        ? [["error", "TOO_DEEP", str("глубина отсека ", pocket_depth, " оставляет дну меньше 3 мм при высоте ", thick)]] : [],
    (size_x + 20 > blank_x || size_y + 20 > blank_y)
        ? [["error", "BLANK_SMALL", str("доска ", size_x, " x ", size_y, " мм не помещается в заготовку ", blank_x, " x ", blank_y, " с полями 10 мм")]] : []
);
function has_error() = len([for (m = messages()) if (m[0] == "error") m]) > 0;

echo(boardcam_design = [
    ["schema", 1], ["shape", "traced_sketch"], ["variant", "sketch"], ["units", "mm"],
    ["blank", [blank_x, blank_y, blank_thick]], ["origin", "corner"],
    ["thick", thick],
    ["outline", ["svg", "outline"]],
    ["features", {features_echo_list}],
    ["derived", [["wall_min", rim_w], ["size", max(size_x, size_y)]]],
    ["messages", messages()]
]);

if (!has_error()) {{
    if (export == "") {{
        model();
    }} else if (export == "outline") {{
        outline_region(seg_2d);
    }} {export_pocket_branch}
}}
"""


def generate_scad(trace_result: TraceResult, spec: SketchSpec) -> str:
    """Генерация файла .scad с точным соблюдением контракта leaf.scad."""
    outline_lines = [f"    [{p[0]:.2f}, {p[1]:.2f}]" for p in trace_result.outline_pts]
    outline_points_str = ",\n".join(outline_lines)

    actual_w = trace_result.metrics.get("outline_width_mm", spec.size_mm[0])
    actual_h = trace_result.metrics.get("outline_height_mm", spec.size_mm[1])
    # Сглаживание съедает доли миллиметра: заданный размер пишем как задан, точки растягивает size_k
    size_x, size_y = spec.size_mm if spec.stretch else (actual_w, actual_h)
    blank_x = math.ceil((size_x + 40.0) / 10.0) * 10.0
    blank_y = math.ceil((size_y + 40.0) / 10.0) * 10.0
    blank_thick = spec.thickness_mm

    has_pocket = bool(trace_result.pocket_pts)

    if has_pocket:
        pocket_lines = [f"    [{p[0]:.2f}, {p[1]:.2f}]" for p in trace_result.pocket_pts]
        pocket_points_str = ",\n".join(pocket_lines)
        pocket_pts_definition = f"pocket_pts = [\n{pocket_points_str}\n];"
        feature_region_module = """module feature_region(k, seg) {
    offset(r = -3, $fn = fn_for(3, seg)) offset(delta = 3)
        offset(r = pocket_r, $fn = fn_for(pocket_r, seg)) offset(delta = -pocket_r)
            scale(size_k) polygon(pocket_pts);
}"""
        model_feature_cuts = "feature_cut(1, seg_3d);"
        features_echo_list = '[["pocket", 1, ["svg", "pocket:1"], pocket_depth, bowl_r]]'
        export_pocket_branch = 'else if (export == "pocket:1") {\n        feature_region(1, seg_2d);\n    }'
    else:
        pocket_pts_definition = "pocket_pts = [];"
        feature_region_module = """module feature_region(k, seg) {
    square([1, 1]);
}"""
        model_feature_cuts = "// карман не обнаружен"
        features_echo_list = "[]"
        export_pocket_branch = ""

    rim_w = trace_result.metrics.get("measured_min_wall_mm") or spec.min_wall_mm

    scad = SCAD_TEMPLATE.format(
        blank_x=blank_x,
        blank_y=blank_y,
        blank_thick=blank_thick,
        size_x=size_x,
        size_y=size_y,
        pts_x=actual_w,
        pts_y=actual_h,
        thick=spec.thickness_mm,
        rim_w=round(rim_w, 1),
        pocket_depth=spec.pocket_depth_mm,
        bowl_r=spec.bowl_r_mm,
        pocket_r=("%g" % pocket_radius(trace_result.pocket_pts)[0]) if has_pocket else 12,
        outline_points_str=outline_points_str,
        pocket_pts_definition=pocket_pts_definition,
        feature_region_module=feature_region_module,
        model_feature_cuts=model_feature_cuts,
        features_echo_list=features_echo_list,
        export_pocket_branch=export_pocket_branch
    )
    return scad


def render_debug_image(img_upright: np.ndarray, outline_c: np.ndarray,
                       pocket_c: Optional[np.ndarray], trace_result: TraceResult,
                       spec: SketchSpec, out_path: str) -> None:
    """Создание debug.png с нанесённым контуром, карманом, размерами и пояснениями."""
    dbg = img_upright.copy()

    # Зелёный наружный контур
    cv2.drawContours(dbg, [outline_c], -1, (0, 255, 0), 2)

    # Красный контур кармана
    if pocket_c is not None:
        cv2.drawContours(dbg, [pocket_c], -1, (0, 0, 255), 2)

    # Синяя габаритная рамка
    bx, by, bw, bh = cv2.boundingRect(outline_c)
    cv2.rectangle(dbg, (bx, by), (bx + bw, by + bh), (255, 0, 0), 1)

    # Информационные надписи
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = 0.5
    color = (20, 20, 20)
    bg_color = (240, 240, 240)

    lines = [
        f"BoardCam Trace: {spec.size_mm[0]:.0f}x{spec.size_mm[1]:.0f} mm (scale: {trace_result.scale_px_per_mm:.2f} px/mm)",
        f"Outline: {len(trace_result.outline_pts)} pts | Area: {trace_result.metrics.get('outline_area_cm2', 0)} cm2",
        f"Pocket: {len(trace_result.pocket_pts)} pts | Area: {trace_result.metrics.get('pocket_area_cm2', 0)} cm2",
        f"Min wall: {trace_result.metrics.get('measured_min_wall_mm', 'N/A')} mm (target: {spec.min_wall_mm} mm)",
    ]
    if trace_result.warnings:
        lines.append(f"Warnings: {len(trace_result.warnings)}")

    y_text = 20
    for line in lines:
        (tw, th), _ = cv2.getTextSize(line, font, scale, 1)
        cv2.rectangle(dbg, (10, y_text - th - 4), (15 + tw, y_text + 4), bg_color, -1)
        cv2.putText(dbg, line, (12, y_text), font, scale, color, 1, cv2.LINE_AA)
        y_text += 22

    cv2.imwrite(out_path, dbg)


# =============================================================================
# 5. Интеграция с DeepSeek Flash LLM
# =============================================================================

LLM_SYSTEM_PROMPT = """You are a technical drawing reading assistant.
You read handwritten dimensions, annotations, and orientation from a photo of a charcuterie board sketch.
DO NOT output code. Output ONLY valid JSON matching this exact schema:

{
  "rotate_deg": 0|90|180|270,
  "outline_size_mm": [w|null, h|null],
  "units_detected": "mm"|"inch",
  "thickness_mm": number|null,
  "pocket_depth_mm": number|null,
  "other_features": [
    {"type": "hole|slot|groove", "x_mm": 0, "y_mm": 0, "d_mm": 0, "depth_mm": 0}
  ],
  "transcription": [
    {"label": "text as read", "meaning": "what it dimensions"}
  ],
  "confidence": 0.0-1.0,
  "assumptions": ["string"]
}

Rules:
- rotate_deg: rotation angle needed to make the drawing and text upright (0, 90, 180, or 270).
  Use 90 if rotating 90 degrees counter-clockwise (270 clockwise) makes it upright.
- outline_size_mm: [width, height] of the figure that is cut out, as it stands after rotate_deg.
  A dimension line has arrows or ticks at its ends, and thin extension lines lead from it to the edges of the figure:
  its number is the size of the figure, even when these thin lines together look like a square around it.
  Only a closed rectangle without arrows, drawn as firmly as the figure, is the blank: do not use the size written
  on such a rectangle, mention it in assumptions. In doubt the number belongs to the figure.
  Give null for a side that has no dimension of its own. If the drawing says one size for both sides, repeat it.
- units_detected: "mm" or "inch". Always convert to mm (from cm and inches) in outline_size_mm, thickness_mm, and pocket_depth_mm.
- other_features: only holes, slots and grooves beside the main hatched pocket. The pocket itself is not listed.
- Missing values are null. Do not explain them in assumptions: list there only what you had to interpret.
- Do NOT output markdown code fences (```json). Output ONLY the raw JSON object.
"""


def _read_image_b64(image_path: str) -> Tuple[str, str]:
    """Фото для отправки: JPEG без метаданных (координат съёмки)."""
    with open(image_path, "rb") as f:
        return "image/jpeg", photo.clean_jpeg_b64(f.read())


def _spec_from_content(content: str, lang: str = None) -> SketchSpec:
    """Парсит сырой ответ LLM (JSON) в SketchSpec; бросает исключение при ошибке."""
    content = re.sub(r"^```[a-zA-Z]*\s*", "", content.strip())
    content = re.sub(r"\s*```$", "", content)

    data = json.loads(content)
    parsed = LLMSketchSpec.model_validate(data)

    # Дюймы переводит в мм сама модель, так велит промпт
    size = (list(parsed.outline_size_mm or []) + [None, None])[:2]
    size_mm = [float(s) if s and s > 0 else 0.0 for s in size]
    thick = parsed.thickness_mm or 22.0
    p_depth = parsed.pocket_depth_mm or 12.0

    assumptions = list(parsed.assumptions)
    guessed = [name for name, known in (("size", any(size_mm)), ("thickness", parsed.thickness_mm),
                                        ("pocket_depth", parsed.pocket_depth_mm)) if not known]
    if not any(size_mm):
        size_mm = [200.0, 200.0]
        assumptions.append(i18n.t("trace.assume.size", lang))
    if not parsed.thickness_mm:
        assumptions.append(i18n.t("trace.assume.thickness", lang))
    if not parsed.pocket_depth_mm:
        assumptions.append(i18n.t("trace.assume.pocket_depth", lang))

    return SketchSpec(
        rotate_deg=parsed.rotate_deg,
        size_mm=size_mm,
        thickness_mm=thick,
        pocket_depth_mm=p_depth,
        units_detected=parsed.units_detected,
        other_features=[f.model_dump() for f in parsed.other_features],
        transcription=[t.model_dump() for t in parsed.transcription],
        confidence=parsed.confidence,
        assumptions=assumptions,
        guessed=guessed,
    )


def call_deepseek_for_spec(image_path: str, api_key: Optional[str] = None, lang: str = None) -> SketchSpec:
    """DeepSeek-flash читает размеры и текстовые метки эскиза."""
    key = api_key or os.environ.get("DEEPSEEK_API_KEY") or os.environ.get("MOONSHOT_API_KEY")
    if not key:
        return SketchSpec(assumptions=[i18n.t("trace.assume.no_api_key", lang)])

    from openai import OpenAI

    mime, b64 = _read_image_b64(image_path)
    client = OpenAI(api_key=key, base_url="https://api.deepseek.com")

    messages = [
        {"role": "system", "content": LLM_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                {"type": "text", "text": "Extract sketch dimensions and orientation as JSON."},
            ],
        },
    ]

    for attempt in range(2):
        resp = client.chat.completions.create(
            model="deepseek-flash",
            temperature=0.0,
            messages=messages,
        )
        content = resp.choices[0].message.content.strip()
        if getattr(resp, "usage", None):
            u = resp.usage
            print(f"   [DeepSeek] токены: prompt={u.prompt_tokens}, completion={u.completion_tokens}, всего={u.total_tokens}")
        try:
            return _spec_from_content(content, lang)
        except Exception as err:
            if attempt == 0:
                messages.append({"role": "assistant", "content": content})
                messages.append({
                    "role": "user",
                    "content": f"JSON failed schema validation: {err}. Please fix and return ONLY valid JSON.",
                })
            else:
                return SketchSpec(assumptions=[i18n.t("trace.assume.llm_validation_error", lang, err=err)])

    return SketchSpec(assumptions=[i18n.t("trace.assume.llm_invalid_json", lang)])


# =============================================================================
# 6. Главная функция трассировки: trace_sketch
# =============================================================================

def trace_sketch(image_path: str, spec: Optional[SketchSpec] = None,
                 out_dir: Optional[str] = None, debug: bool = False, lang: str = None) -> TraceResult:
    """Детерминированная трассировка эскиза доски.

    Функция выполняет полный конвейер:
      1. Загрузка фото, EXIF и поворот;
      2. Выравнивание освещения и бинаризация штриха;
      3. Фильтрация размерных рамок, текста и штрихкода;
      4. Выделение наружного контура через замыкание и flood-fill;
      5. Выделение кармана по плотности штриховки;
      6. Масштабирование, сглаживание и RDP-упрощение;
      7. Валидация геометрии в мм;
      8. Экспорт trace.json, debug.png и .scad по контракту leaf.scad.
    """
    if spec is None:
        spec = SketchSpec()

    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    else:
        out_dir = "."

    result = TraceResult()
    result.size_mm = list(spec.size_mm)

    # 1. Загрузка и поворот
    try:
        img_upright = load_image(image_path, spec.rotate_deg, lang)
    except Exception as e:
        result.success = False
        result.errors.append(str(e))
        return result

    result.image_px = [img_upright.shape[1], img_upright.shape[0]]
    pad = int(round(max(img_upright.shape[:2]) * spec.margin))
    if pad:
        img_upright = cv2.copyMakeBorder(img_upright, pad, pad, pad, pad, cv2.BORDER_REPLICATE)

    # 2. Выравнивание фона и маска карандаша
    ink_mask, norm_gray = extract_ink_mask(img_upright, thresh_method=spec.threshold_method, debug=debug)

    # 3. Фильтрация мусора
    filtered_ink = filter_junk(ink_mask, debug=debug)

    if debug:
        cv2.imwrite(os.path.join(out_dir, "debug_01_norm.png"), norm_gray)
        cv2.imwrite(os.path.join(out_dir, "debug_02_ink.png"), ink_mask)
        cv2.imwrite(os.path.join(out_dir, "debug_03_filtered.png"), filtered_ink)

    # 4. Наружный контур
    try:
        frames = []
        outline_c, outline_mask, w_out = find_outer_outline(filtered_ink, debug=debug, lang=lang, norm=norm_gray,
                                                            outer=spec.outer, frames=frames)
        result.outer_found = spec.outer or any(_inside(outline_c, f) for f in frames)
        result.warnings.extend(w_out)
    except Exception as e:
        result.success = False
        result.errors.append(str(e))
        # Сохраняем debug.png даже при ошибке
        dbg_err = img_upright.copy()
        cv2.putText(dbg_err, f"ERROR: {e}", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
        debug_path = os.path.join(out_dir, "debug.png")
        cv2.imwrite(debug_path, dbg_err)
        result.debug_path = debug_path
        return result

    # 5. Карман
    pocket_c, w_pock = find_pocket(filtered_ink, norm_gray, outline_c, outline_mask, debug=debug, lang=lang)
    result.warnings.extend(w_pock)

    # 6. Масштабирование, сглаживание, RDP-упрощение
    try:
        outline_pts, pocket_pts, scale_px, scale_mm, w_trans = transform_contours(outline_c, pocket_c, spec, lang)
        result.outline_pts = outline_pts
        result.pocket_pts = pocket_pts
        result.scale_px_per_mm = scale_px
        result.scale_mm_per_px = scale_mm
        result.warnings.extend(w_trans)
        bx, by, bw, bh = cv2.boundingRect(outline_c)
        kx, ky = (bw / spec.size_mm[0], bh / spec.size_mm[1]) if spec.stretch else (scale_px, scale_px)
        result.to_px = [kx, ky, bx + bw / 2.0 - pad, by + bh / 2.0 - pad]
    except Exception as e:
        result.success = False
        result.errors.append(str(e))
        return result

    outline_pts, lost = drop_thin_parts(outline_pts)
    if lost > 0:
        # Без отрезанного куска центр сместился, а контракт .scad ждёт изделие в (0, 0)
        x0, y0, x1, y1 = Polygon(outline_pts).bounds
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        outline_pts, pocket_pts = ([[round(x - cx, 3), round(y - cy, 3)] for x, y in pts]
                                   for pts in (outline_pts, pocket_pts))
        result.outline_pts, result.pocket_pts = outline_pts, pocket_pts
        result.to_px[2] += cx * result.to_px[0]
        result.to_px[3] -= cy * result.to_px[1]
        if spec.stretch:
            spec.size_mm = [round(x1 - x0, 2), round(y1 - y0, 2)]
        result.warnings.append(i18n.t("trace.warn.thin_part", lang, width=2 * TIP_R, lost=100 * lost))
    if pocket_pts:
        r, kept = pocket_radius(pocket_pts)
        if kept < 0.5:
            result.pocket_pts = pocket_pts = []
            result.warnings.append(i18n.t("trace.warn.pocket_too_narrow", lang, width=2 * r))
        elif kept < 0.9:
            result.warnings.append(i18n.t("trace.warn.pocket_shrunk", lang, lost=100 * (1 - kept), width=2 * r))

    result.size_mm = list(spec.size_mm)

    # 7. Валидация геометрии
    blank_x = math.ceil((spec.size_mm[0] + 40.0) / 10.0) * 10.0
    blank_y = math.ceil((spec.size_mm[1] + 40.0) / 10.0) * 10.0
    metrics, w_val, e_val = validate_contours(outline_pts, pocket_pts, spec, blank_x, blank_y, lang)
    result.metrics = metrics
    result.warnings.extend(w_val)
    result.errors.extend(e_val)
    if e_val:
        result.success = False

    # 8. Генерация SCAD
    scad_code = generate_scad(result, spec)
    result.scad_code = scad_code
    scad_path = os.path.join(out_dir, "board.scad")
    with open(scad_path, "w", encoding="utf-8") as f:
        f.write(scad_code)
    result.scad_path = scad_path

    # 9. Отрисовка debug.png
    debug_path = os.path.join(out_dir, "debug.png")
    render_debug_image(img_upright, outline_c, pocket_c, result, spec, debug_path)
    result.debug_path = debug_path

    # 10. Сохранение trace.json
    trace_data = {
        "outline_pts": result.outline_pts,
        "pocket_pts": result.pocket_pts,
        "scale_px_per_mm": round(result.scale_px_per_mm, 4),
        "scale_mm_per_px": round(result.scale_mm_per_px, 4),
        "size_mm": spec.size_mm,
        "metrics": result.metrics,
        "warnings": result.warnings,
        "errors": result.errors,
        "success": result.success,
        "assumptions": spec.assumptions,
    }
    json_path = os.path.join(out_dir, "trace.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(trace_data, f, ensure_ascii=False, indent=2)
    result.json_path = json_path

    return result


# =============================================================================
# 7. Точка входа командной строки (CLI)
# =============================================================================

def parse_args(argv=None):
    import argparse
    parser = argparse.ArgumentParser(
        prog="boardcam.trace",
        description="Детерминированная трассировка эскиза доски (OpenCV + чтение размеров LLM)."
    )
    parser.add_argument("image", help="Путь к фотографии эскиза (JPG/PNG)")
    parser.add_argument("--size", help="Размер габарита наружного контура, например 200x200 (мм)")
    parser.add_argument("--thickness", type=float, help="Толщина доски, мм (по умолчанию 22)")
    parser.add_argument("--pocket-depth", type=float, help="Глубина кармана, мм (по умолчанию 12)")
    parser.add_argument("--min-wall", type=float, default=10.0, help="Минимальная ширина стенки, мм (по умолчанию 10)")
    parser.add_argument("--rotate", type=int, choices=[0, 90, 180, 270], help="Угол поворота для вертикального положения (0, 90, 180, 270)")
    parser.add_argument("--threshold", choices=["otsu", "adaptive"], default="otsu", help="Метод бинаризации")
    parser.add_argument("--out", default="out", help="Каталог для выходных файлов (trace.json, debug.png, board.scad)")
    parser.add_argument("--debug", action="store_true", help="Печать подробностей и запись промежуточных масок")
    parser.add_argument("--llm", choices=["none", "deepseek"], default="none",
                        help="Размеры, которых нет в параметрах: none - значения по умолчанию, deepseek - прочитать с фото (оно уходит на api.deepseek.com)")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    lang = i18n.resolve_lang(env_lang=os.environ.get("LANG"))

    # Если какие-то флаги опущены, запрашиваем LLM
    spec = None
    flags_complete = (args.size is not None and args.thickness is not None and
                      args.pocket_depth is not None and args.rotate is not None)

    if not flags_complete and args.llm != "none":
        print(i18n.t("trace.cli.reading", lang, backend=args.llm, image=args.image))
        try:
            spec = call_deepseek_for_spec(args.image, lang=lang)
            print(i18n.t("trace.cli.llm_reply", lang, rotate=spec.rotate_deg,
                         size=spec.size_mm, units=spec.units_detected))
        except Exception as e:
            print(i18n.t("trace.cli.llm_error", lang, err=e))

    if spec is None:
        spec = SketchSpec()

    # Флаги CLI имеют наивысший приоритет
    if args.rotate is not None:
        spec.rotate_deg = args.rotate
    if args.thickness is not None:
        spec.thickness_mm = args.thickness
    if args.pocket_depth is not None:
        spec.pocket_depth_mm = args.pocket_depth
    if args.min_wall is not None:
        spec.min_wall_mm = args.min_wall
    if args.threshold is not None:
        spec.threshold_method = args.threshold

    if args.size:
        parts = args.size.lower().replace("х", "x").split("x")
        if len(parts) == 2:
            spec.size_mm = [float(parts[0]), float(parts[1])]
        elif len(parts) == 1:
            val = float(parts[0])
            spec.size_mm = [val, val]

    print(i18n.t("trace.cli.tracing", lang, image=args.image))
    print(i18n.t("trace.cli.params", lang, rotate=spec.rotate_deg, size=spec.size_mm,
                 thickness=spec.thickness_mm, pocket_depth=spec.pocket_depth_mm))

    res = trace_sketch(args.image, spec=spec, out_dir=args.out, debug=args.debug, lang=lang)

    if res.success:
        print(i18n.t("trace.cli.success", lang))
        outline = i18n.t("trace.points", lang, n=len(res.outline_pts))
        pocket = i18n.t("trace.points", lang, n=len(res.pocket_pts))
        print(i18n.t("trace.cli.points", lang, outline=outline, pocket=pocket))
        print(i18n.t("trace.cli.scale", lang, px_per_mm=res.scale_px_per_mm, mm_per_px=res.scale_mm_per_px))
        if res.metrics.get("measured_min_wall_mm") is not None:
            print(i18n.t("trace.cli.min_wall", lang, wall=res.metrics['measured_min_wall_mm']))
        print(i18n.t("trace.cli.saved_scad", lang, path=res.scad_path))
        print(i18n.t("trace.cli.saved_json", lang, path=res.json_path))
        print(i18n.t("trace.cli.saved_debug", lang, path=res.debug_path))
        if res.warnings:
            for w in res.warnings:
                print(i18n.t("trace.cli.warning", lang, warning=w))
        return 0
    else:
        print(i18n.t("trace.cli.error_header", lang))
        for err in res.errors:
            print(i18n.t("trace.cli.error", lang, error=err))
        if res.debug_path:
            print(i18n.t("trace.cli.debug_image", lang, path=res.debug_path))
        return 1


if __name__ == "__main__":
    sys.exit(main())
