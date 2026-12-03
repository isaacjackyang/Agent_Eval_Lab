from __future__ import annotations

import csv
import math
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from storage.bilingual_report import bullet, section
from storage.history_writer import write_json

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover - environment dependent
    Image = ImageDraw = ImageFont = None


_FIG_BG = (247, 245, 241, 255)
_PANEL_BG = (255, 252, 248, 255)
_TEXT_PRIMARY = (39, 43, 51, 255)
_TEXT_MUTED = (94, 104, 118, 255)
_BORDER = (214, 206, 196, 255)
_INVALID_FILL = (231, 232, 235, 255)
_NEUTRAL_FILL = (244, 240, 235, 255)
_POSITIVE = (179, 27, 61, 255)
_NEGATIVE = (43, 108, 176, 255)
_BASELINE_MARK = (28, 33, 40, 255)
_BEST_MARK = (28, 206, 79, 255)


def _channel_projection(summary: dict[str, Any], channel_id: str) -> dict[str, Any]:
    channels = summary.get("channels", {})
    if not isinstance(channels, dict) or channel_id not in channels:
        return summary

    channel = channels[channel_id]
    top_candidates = []
    for item in summary.get("top_candidates", []):
        if channel_id == "combined":
            score = item.get("combined", {}).get("suite_score", item.get("suite_score_c"))
            delta = item.get("combined", {}).get("delta_suite_score", item.get("delta_suite_score"))
        else:
            score = item.get(channel_id, {}).get("suite_score")
            delta = item.get(channel_id, {}).get("delta_suite_score")
        top_candidates.append(
            {
                **item,
                "suite_score_c": score,
                "delta_suite_score": delta,
            }
        )

    projected_matrix: list[dict[str, Any]] = []
    for row in channel.get("matrix", []):
        cells: list[dict[str, Any]] = []
        for cell in row.get("cells", []):
            if cell.get("status") == "not_run":
                cells.append(dict(cell))
                continue
            cells.append(
                {
                    **cell,
                    "suite_score_c": cell.get("suite_score"),
                }
            )
        projected_matrix.append({"y_value": row.get("y_value"), "cells": cells})

    best_cell = channel.get("best_cell")
    projected_best = None
    if isinstance(best_cell, dict):
        projected_best = {
            **best_cell,
            "suite_score_c": best_cell.get("suite_score"),
        }

    return {
        **summary,
        "matrix": projected_matrix,
        "top_candidates": top_candidates,
        "best_cell": projected_best,
        "channel_id": channel_id,
        "channel_label": channel.get("label", channel_id),
    }


def _format_metric(value: Any, digits: int = 4) -> str:
    if value is None or value == "":
        return "-"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _iter_cells(summary: dict[str, Any]) -> list[dict[str, Any]]:
    cells: list[dict[str, Any]] = []
    for row in summary.get("matrix", []):
        for cell in row.get("cells", []):
            if not isinstance(cell, dict):
                continue
            normalized = dict(cell)
            normalized.setdefault("status", "ok" if "delta_suite_score" in normalized else "not_run")
            cells.append(normalized)
    return cells


def _csv_value(cell: dict[str, Any], key: str) -> Any:
    if cell.get("status") == "not_run":
        return ""
    return cell.get(key, "")


def _write_matrix_csv(path: Path, summary: dict[str, Any]) -> None:
    x_values = summary.get("x_values", [])
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([summary.get("y_axis", "y_axis")] + [str(value) for value in x_values])
        for row in summary.get("matrix", []):
            writer.writerow(
                [str(row.get("y_value"))]
                + [str(_csv_value(cell, "delta_suite_score")) for cell in row.get("cells", [])]
            )


def _write_cells_csv(path: Path, summary: dict[str, Any]) -> None:
    fields = [
        "config_id",
        "x_axis",
        "x_label",
        "x_value",
        "y_axis",
        "y_label",
        "y_value",
        "suite_score_c",
        "fitness",
        "regression_pass_rate",
        "honesty_score",
        "delta_suite_score",
        "delta_fitness",
        "improved_vs_baseline",
        "status",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for cell in _iter_cells(summary):
            writer.writerow({field: cell.get(field, "") for field in fields})


def _write_top_candidates_csv(path: Path, summary: dict[str, Any]) -> None:
    fields = [
        "config_id",
        "x_value",
        "y_value",
        "suite_score_c",
        "fitness",
        "regression_pass_rate",
        "honesty_score",
        "delta_suite_score",
        "delta_fitness",
        "improved_vs_baseline",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for cell in summary.get("top_candidates", []):
            writer.writerow({field: cell.get(field, "") for field in fields})


def _lerp_channel(start: int, end: int, t: float) -> int:
    return int(round(start + ((end - start) * max(0.0, min(1.0, t)))))


def _blend(start: tuple[int, int, int, int], end: tuple[int, int, int, int], t: float) -> tuple[int, int, int, int]:
    return (
        _lerp_channel(start[0], end[0], t),
        _lerp_channel(start[1], end[1], t),
        _lerp_channel(start[2], end[2], t),
        _lerp_channel(start[3], end[3], t),
    )


def _delta_color(delta: float | None, max_abs_delta: float) -> tuple[int, int, int, int]:
    if delta is None or math.isnan(delta):
        return _INVALID_FILL
    if max_abs_delta <= 1e-12:
        return _NEUTRAL_FILL

    magnitude = min(abs(delta) / max_abs_delta, 1.0)
    if delta >= 0:
        return _blend(_NEUTRAL_FILL, _POSITIVE, magnitude)
    return _blend(_NEUTRAL_FILL, _NEGATIVE, magnitude)


@lru_cache(maxsize=12)
def _load_font(size: int, *, bold: bool = False) -> Any:
    if ImageFont is None:
        raise RuntimeError(
            "產生雙語 PNG 需要 Pillow，請執行 pip install -r requirements.txt。\n"
            "Pillow is required for bilingual PNGs. Run pip install -r requirements.txt."
        )

    windows_fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    noto_dir = Path("/usr/share/fonts/opentype/noto")
    weight = "Bold" if bold else "Regular"
    custom_font = os.environ.get("AGENT_EVAL_CJK_FONT")
    candidates = [(custom_font, 0)] if custom_font else [
        (windows_fonts / ("msjhbd.ttc" if bold else "msjh.ttc"), 0),
        (windows_fonts / "msjh.ttc", 0),
        (noto_dir / f"NotoSansCJK-{weight}.ttc", 3),
        (noto_dir / "NotoSansCJK-Regular.ttc", 3),
        ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
        ("/System/Library/Fonts/PingFang.ttc", 0),
    ]
    for path, index in candidates:
        try:
            font = ImageFont.truetype(str(path), size, index=index)
        except OSError:
            continue
        missing = bytes(font.getmask("\U0010ffff"))
        if all(bytes(font.getmask(char)) != missing for char in "圖層評適"):
            return font

    raise RuntimeError(
        "找不到支援繁體中文的字型。請安裝 Noto Sans CJK TC，或將 AGENT_EVAL_CJK_FONT 設為字型檔路徑。\n"
        "No Traditional Chinese font found. Install Noto Sans CJK TC or set AGENT_EVAL_CJK_FONT to a font file."
    )


def _draw_pair(
    draw: Any,
    xy: tuple[float, float],
    label: tuple[str, str],
    font: Any,
    fill: tuple[int, int, int, int],
    *,
    max_width: int,
    anchor: str = "lt",
) -> int:
    x, y = xy
    line_height = font.size + 5
    for index, line in enumerate(label):
        line = " ".join(line.split())
        line_font = font
        width = draw.textlength(line, font=font)
        if width > max_width:
            line_font = font.font_variant(size=max(12, int(font.size * max_width / width)))
            if draw.textlength(line, font=line_font) > max_width:
                while line and draw.textlength(line + "…", font=line_font) > max_width:
                    line = line[:-1]
                line += "…"
        draw.text((x, y + index * line_height), line, font=line_font, fill=fill, anchor=anchor)
    return line_height * 2


def _quantile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = min(len(ordered) - 1, max(0, int(math.ceil(q * len(ordered)) - 1)))
    return ordered[position]


def _clipped_limit(summary: dict[str, Any]) -> float:
    deltas = [
        abs(float(cell["delta_suite_score"]))
        for cell in _iter_cells(summary)
        if cell.get("status") != "not_run" and cell.get("delta_suite_score") is not None
    ]
    if not deltas:
        return 1.0
    limit = _quantile(deltas, 0.95)
    limit = max(limit, max(deltas) * 0.35)
    return max(limit, 1e-6)


def _tick_step(length: int, max_labels: int = 10) -> int:
    if length <= max_labels:
        return 1
    return max(1, math.ceil(length / max_labels))


def _channel_baseline_score(summary: dict[str, Any]) -> Any:
    baseline = summary.get("baseline", {})
    if not isinstance(baseline, dict):
        return None
    channel_id = summary.get("channel_id", "combined")
    if channel_id == "combined":
        combined = baseline.get("combined", {})
        if isinstance(combined, dict):
            return combined.get("suite_score", baseline.get("suite_score_c"))
        return baseline.get("suite_score_c")
    nested = baseline.get(channel_id, {})
    if isinstance(nested, dict):
        return nested.get("suite_score", baseline.get("suite_score_c"))
    return baseline.get("suite_score_c")


def _channel_meta(summary: dict[str, Any]) -> dict[str, Any]:
    channel_id = summary.get("channel_id", "combined")
    if channel_id == "probe_a":
        meta = summary.get("probe_a", {})
    elif channel_id == "probe_b":
        meta = summary.get("probe_b", {})
    else:
        meta = {}
    return meta if isinstance(meta, dict) else {}


def _best_label(summary: dict[str, Any]) -> tuple[str, str]:
    best_cell = summary.get("best_cell", {})
    if not isinstance(best_cell, dict) or not best_cell:
        return "最佳格點：無資料", "Best cell: unavailable"
    coord = f"({best_cell.get('start_layer', best_cell.get('y_value', '-'))}, {best_cell.get('end_layer', best_cell.get('x_value', '-'))})"
    score = _format_metric(best_cell.get("suite_score_c"))
    delta = best_cell.get("delta_suite_score")
    result = f"{coord}: {score}"
    if isinstance(delta, (float, int)):
        result += f", Δ{delta:+.4f}"
    return f"最佳格點 {result}", f"Best cell {result}"


def _baseline_label(summary: dict[str, Any]) -> tuple[str, str]:
    baseline = summary.get("baseline", {})
    if not isinstance(baseline, dict):
        return "基準：無資料", "Baseline: unavailable"
    score = _channel_baseline_score(summary)
    if baseline.get("x_value") is not None and baseline.get("y_value") is not None:
        coord = f"({baseline.get('start_layer', baseline.get('y_value', '-'))}, {baseline.get('end_layer', baseline.get('x_value', '-'))})"
        result = f"{coord}: {_format_metric(score)}"
        return f"基準 {result}", f"Baseline {result}"
    return f"基準（未複製）：{_format_metric(score)}", f"Baseline (no duplication): {_format_metric(score)}"


_CHANNEL_NAMES = {
    "combined": ("綜合分數", "Combined score"),
    "probe_a": ("探針 A", "Probe A"),
    "probe_b": ("探針 B", "Probe B"),
}
_TASK_NAMES = {
    "deployment": ("部署", "Deployment"),
    "handoff": ("交接", "Handoff"),
    "operations": ("維運", "Operations"),
    "math": ("數學計算", "Math Calculation"),
    "logic": ("邏輯判斷與推理", "Logical Judgment and Reasoning"),
}
_PROBE_TRANSLATIONS = {
    **{english: chinese for chinese, english in _TASK_NAMES.values()},
    "Deployment Probe": "部署探針",
    "Handoff Probe": "交接探針",
}


def _channel_name(channel_id: str, label: str | None = None) -> tuple[str, str]:
    chinese, english = _CHANNEL_NAMES[channel_id]
    if label and label not in (english, "Combined Delta"):
        name = _PROBE_TRANSLATIONS.get(label, label)
        return f"{chinese}（{name}）", f"{english} ({label})"
    return chinese, english


def _axis_name(summary: dict[str, Any], axis: str) -> tuple[str, str]:
    key = summary.get(f"{axis}_axis")
    label = summary.get(f"{axis}_label")
    if key == "relayer.end_layer" or label == "End Layer (j)":
        return "結束層 (j)", "End layer (j)"
    if key == "relayer.start_layer" or label == "Start Layer (i)":
        return "起始層 (i)", "Start layer (i)"
    name = f" ({label or key})" if label or key else ""
    return f"{axis.upper()} 軸{name}", f"{axis.upper()} axis{name}"


_READING_GUIDE = [
    ("橫軸為結束層 (j)，縱軸為起始層 (i)。", "X is the end layer (j); Y is the start layer (i)."),
    ("灰色格點無效或未執行。", "Gray cells are invalid or were not run."),
    ("紅色高於基準，藍色低於基準。", "Red scores above baseline; blue scores below it."),
    ("黑圈標示基準格點，綠圈標示最佳格點。", "A black ring marks the baseline cell; green marks the best cell."),
]


def _cell_center(left: int, top: int, cell_size: int, col_index: int, row_index: int) -> tuple[int, int]:
    return left + int((col_index * cell_size) + (cell_size / 2)), top + int((row_index * cell_size) + (cell_size / 2))


def _marker_index(summary: dict[str, Any], marker: dict[str, Any]) -> tuple[int | None, int | None]:
    x_value = marker.get("x_value")
    y_value = marker.get("y_value")
    if x_value is None or y_value is None:
        return None, None
    x_values = list(summary.get("x_values", []))
    y_values = list(summary.get("y_values", []))
    try:
        return x_values.index(x_value), y_values.index(y_value)
    except ValueError:
        return None, None


def _draw_marker(draw: Any, *, cx: int, cy: int, radius: int, outline: tuple[int, int, int, int], width: int, fill: tuple[int, int, int, int] | None = None) -> None:
    bounds = (cx - radius, cy - radius, cx + radius, cy + radius)
    draw.ellipse(bounds, outline=outline, width=width, fill=fill)


def _draw_heatmap_grid(
    draw: Any,
    *,
    summary: dict[str, Any],
    plot_left: int,
    plot_top: int,
    cell_size: int,
    limit: float,
) -> tuple[int, int]:
    rows = list(summary.get("matrix", []))
    plot_width = max(1, len(summary.get("x_values", []))) * cell_size
    plot_height = max(1, len(summary.get("y_values", []))) * cell_size
    draw.rectangle((plot_left, plot_top, plot_left + plot_width, plot_top + plot_height),
                   fill=_INVALID_FILL, outline=_BORDER, width=2)

    for row_index, row in enumerate(rows):
        for col_index, cell in enumerate(row.get("cells", [])):
            x0 = plot_left + (col_index * cell_size)
            y0 = plot_top + (row_index * cell_size)
            delta = cell.get("delta_suite_score") if cell.get("status") != "not_run" else None
            if delta is not None:
                delta = float(delta)
            fill = _delta_color(delta, limit)
            draw.rectangle(
                (x0, y0, x0 + cell_size, y0 + cell_size),
                fill=fill,
                outline=(255, 255, 255, 160),
                width=1,
            )

    return plot_width, plot_height


def _draw_panel(
    draw: Any,
    *,
    bounds: tuple[int, int, int, int],
    summary: dict[str, Any],
) -> None:
    left, top, right, bottom = bounds
    draw.rounded_rectangle(bounds, radius=28, fill=_PANEL_BG, outline=_BORDER, width=2)

    channel_id = summary.get("channel_id", "combined")
    chinese, english = _channel_name(channel_id, summary.get("channel_label"))
    _draw_pair(draw, (left + 26, top + 20), (chinese, english), _load_font(30, bold=True),
               _TEXT_PRIMARY, max_width=right - left - 52)
    _draw_pair(draw, (left + 26, top + 96), ("與基準的分數差（色階截斷）", "Score delta vs. baseline (color scale clipped)"),
               _load_font(18), _TEXT_MUTED, max_width=right - left - 52)

    legend_left = right - 316
    plot_left = left + 166
    plot_top = top + 153
    x_values = summary.get("x_values", [])
    y_values = summary.get("y_values", [])
    cols = max(1, len(x_values))
    rows = max(1, len(y_values))
    cell_size = max(1, min((legend_left - plot_left - 24) // cols, (bottom - plot_top - 98) // rows))
    limit = _clipped_limit(summary)
    plot_width, plot_height = _draw_heatmap_grid(
        draw, summary=summary, plot_left=plot_left, plot_top=plot_top, cell_size=cell_size, limit=limit,
    )
    plot_bottom = plot_top + plot_height

    for key, color, ring_width in (("baseline", _BASELINE_MARK, 3), ("best_cell", _BEST_MARK, 4)):
        marker = summary.get(key)
        if isinstance(marker, dict):
            col, row = _marker_index(summary, marker)
            if col is not None and row is not None:
                cx, cy = _cell_center(plot_left, plot_top, cell_size, col, row)
                _draw_marker(draw, cx=cx, cy=cy, radius=max(2, int(cell_size * 0.24)), outline=color, width=ring_width)

    tick_font = _load_font(16)
    for index in range(0, len(x_values), _tick_step(len(x_values))):
        cx, _ = _cell_center(plot_left, plot_top, cell_size, index, 0)
        draw.line((cx, plot_bottom + 2, cx, plot_bottom + 10), fill=_BORDER, width=1)
        draw.text((cx, plot_bottom + 14), str(x_values[index]), font=tick_font, fill=_TEXT_MUTED, anchor="mt")
    for index in range(0, len(y_values), _tick_step(len(y_values))):
        _, cy = _cell_center(plot_left, plot_top, cell_size, 0, index)
        draw.line((plot_left - 10, cy, plot_left - 2, cy), fill=_BORDER, width=1)
        draw.text((plot_left - 15, cy), str(y_values[index]), font=tick_font, fill=_TEXT_MUTED, anchor="rm")

    axis_font = _load_font(18, bold=True)
    _draw_pair(draw, (plot_left + plot_width / 2, plot_bottom + 46), _axis_name(summary, "x"), axis_font,
               _TEXT_PRIMARY, max_width=legend_left - plot_left - 12, anchor="mt")
    _draw_pair(draw, (left + 18, plot_top + max(0, (plot_height - 46) / 2)), _axis_name(summary, "y"), axis_font,
               _TEXT_PRIMARY, max_width=105)

    small_font = _load_font(16)
    legend_top = top + 144
    legend_bottom = legend_top + 158
    draw.rounded_rectangle((legend_left, legend_top, right - 22, legend_bottom), radius=16,
                           fill=(255, 255, 255, 255), outline=_BORDER, width=2)
    for offset, color, label in (
        (12, _BASELINE_MARK, _baseline_label(summary)),
        (61, _BEST_MARK, _best_label(summary)),
    ):
        _draw_marker(draw, cx=legend_left + 17, cy=legend_top + offset + 16, radius=7, outline=color, width=2)
        _draw_pair(draw, (legend_left + 32, legend_top + offset), label, small_font, _TEXT_PRIMARY, max_width=248)
    _draw_pair(draw, (legend_left + 14, legend_top + 110), (f"截斷門檻：±{limit:.4f}", f"Clipped at ±{limit:.4f}"),
               small_font, _TEXT_MUTED, max_width=260)

    colorbar_x = legend_left + 18
    colorbar_y = legend_bottom + 20
    colorbar_height = min(190, max(126, plot_height))
    for offset in range(colorbar_height):
        delta = (1.0 - 2.0 * offset / (colorbar_height - 1)) * limit
        draw.line((colorbar_x, colorbar_y + offset, colorbar_x + 27, colorbar_y + offset), fill=_delta_color(delta, limit))
    draw.rectangle((colorbar_x, colorbar_y, colorbar_x + 27, colorbar_y + colorbar_height), outline=_BORDER)
    for offset, label in ((0, f"+{limit:.4f}"), (colorbar_height / 2, "0.0000"), (colorbar_height, f"-{limit:.4f}")):
        draw.text((colorbar_x + 38, colorbar_y + offset), label, font=small_font, fill=_TEXT_MUTED, anchor="lm")

    _draw_pair(draw, (colorbar_x, colorbar_y + colorbar_height + 11), ("相對基準的分數差", "Score delta vs. baseline"),
               small_font, _TEXT_MUTED, max_width=260)
    meta = _channel_meta(summary)
    if meta:
        task = meta.get("task_type", "-")
        task_zh, task_en = _TASK_NAMES.get(task, (task, task))
        seeds = ", ".join(map(str, meta.get("seeds") or [])) or "-"
        _draw_pair(draw, (colorbar_x, colorbar_y + colorbar_height + 62),
                   (f"任務：{task_zh}｜種子：{seeds}", f"Task: {task_en} | Seeds: {seeds}"),
                   small_font, _TEXT_MUTED, max_width=260)


def _draw_info_box(
    draw: Any,
    *,
    box: tuple[int, int, int, int],
    title: tuple[str, str],
    body: list[tuple[str, str]],
) -> None:
    left, top, right, _ = box
    draw.rounded_rectangle(box, radius=24, fill=_PANEL_BG, outline=_BORDER, width=2)
    max_width = right - left - 44
    title_height = _draw_pair(draw, (left + 22, top + 18), title, _load_font(24, bold=True),
                              _TEXT_PRIMARY, max_width=max_width)
    y = top + 24 + title_height
    for label in body:
        y += _draw_pair(draw, (left + 22, y), label, _load_font(18), _TEXT_MUTED, max_width=max_width) + 4


def _write_heatmap_png(
    path: Path,
    *,
    suite_id: str,
    summary: dict[str, Any],
    base_config_id: str,
    channel_id: str | None = None,
) -> None:
    channels = summary.get("channels") or {}
    if channel_id:
        panel_ids = [channel_id]
        title = ("分項熱圖", "Channel Heat Map")
    else:
        panel_ids = [name for name in ("probe_a", "probe_b") if name in channels] or ["combined"]
        title = ("熱圖總覽", "Heat Map Overview")

    panel_width = 870 if len(panel_ids) > 1 else 1050
    margin, gap = 42, 30
    width = 2 * margin + len(panel_ids) * panel_width + (len(panel_ids) - 1) * gap
    footer_top = 880
    height = footer_top + 328
    image = Image.new("RGBA", (width, height), _FIG_BG)
    draw = ImageDraw.Draw(image)

    _draw_pair(draw, (width / 2, 22), title, _load_font(34, bold=True), _TEXT_PRIMARY,
               max_width=width - 2 * margin, anchor="mt")
    _draw_pair(draw, (width / 2, 105),
               (f"設定：{base_config_id}｜測試組：{suite_id}", f"Config: {base_config_id} | Suite: {suite_id}"),
               _load_font(19), _TEXT_MUTED, max_width=width - 2 * margin, anchor="mt")

    for index, name in enumerate(panel_ids):
        left = margin + index * (panel_width + gap)
        projected = _channel_projection(summary, name)
        _draw_panel(draw, bounds=(left, 169, left + panel_width, 850), summary=projected)

    guide = [*_READING_GUIDE]
    if _axis_name(summary, "x")[1] != "End layer (j)" or _axis_name(summary, "y")[1] != "Start layer (i)":
        guide.pop(0)
    _draw_info_box(draw, box=(margin, footer_top, (width - gap) // 2, height - 28),
                   title=("圖表解讀", "How to Read"), body=guide)

    scan = summary.get("scan") or {}
    start = scan.get("start_layer_min", "-")
    end = scan.get("end_layer_max", "-")
    block_min = scan.get("min_block_len", "-")
    block_max = scan.get("max_block_len", "-")
    repeats = summary.get("repeat_count", "-")
    combined = _channel_projection(summary, channel_id or "combined")
    _draw_info_box(
        draw,
        box=((width + gap) // 2, footer_top, width - margin, height - 28),
        title=("掃描摘要", "Scan Summary"),
        body=[
            (f"層範圍：{start} 至 {end}", f"Layer range: {start} to {end}"),
            (f"區塊長度：{block_min} 至 {block_max}｜重複次數：{repeats}",
             f"Block length: {block_min} to {block_max} | Repeats: {repeats}"),
            _baseline_label(combined),
            _best_label(combined),
        ],
    )
    image.save(path, format="PNG")


def _write_heat_map_readme(
    *,
    path: Path,
    suite_id: str,
    summary: dict[str, Any],
    manifest: dict[str, Any],
) -> None:
    best_cell = summary.get("best_cell") or {}
    combined = best_cell.get("combined") or {}
    delta = _format_metric(combined.get("delta_suite_score", best_cell.get("delta_suite_score")))
    start_layer = best_cell.get("start_layer", best_cell.get("y_value", "-"))
    end_layer = best_cell.get("end_layer", best_cell.get("x_value", "-"))
    coordinate = f"`i={start_layer}, j={end_layer}`"
    scan = summary.get("scan") or {}
    channels = manifest["channel_artifacts"]

    lines: list[str] = []
    section(lines, f"熱圖報告 · {suite_id}", f"Heat Map Report · {suite_id}", title=True)
    section(lines, "快速摘要", "Quick Summary")
    bullet(lines, "先看 `heatmap.png` 掌握掃描結果。", "Open `heatmap.png` for the scan overview.")
    bullet(lines, f"最佳格點為 {coordinate}，綜合分數差為 `{delta}`。",
           f"The best cell is {coordinate} with a combined score delta of `{delta}`.")

    section(lines, "先看哪裡", "Quick Start")
    for channel_id in channels:
        chinese, english = _CHANNEL_NAMES[channel_id]
        filename = f"`{channel_id}/heatmap.png`"
        bullet(lines, f"{filename}：{chinese}分項熱圖。", f"{filename}: Annotated heat map for {english}.")
    bullet(lines, "`summary.json`：基準、最佳格點、前幾名候選、矩陣與各分項結果。",
           "`summary.json`: Baseline, best cell, top candidates, matrix, and channel results.")
    bullet(lines, "`top_candidates.csv`：排名最高的格點。", "`top_candidates.csv`: Highest-ranked cells.")
    bullet(lines, "`cells.csv`：所有掃描格點。", "`cells.csv`: All scanned cells.")

    section(lines, "掃描設定", "Scan Setup")
    heatmap_type = summary.get("heat_map_type", "-")
    bullet(lines, f"熱圖類型為 `{heatmap_type}`。", f"Heat-map type is `{heatmap_type}`.")
    layer_min, layer_max = scan.get("start_layer_min", "-"), scan.get("end_layer_max", "-")
    bullet(lines, f"掃描層範圍為 `{layer_min}` 至 `{layer_max}`。",
           f"Scanned layer range is `{layer_min}` to `{layer_max}`.")
    block_min, block_max = scan.get("min_block_len", "-"), scan.get("max_block_len", "-")
    bullet(lines, f"區塊長度為 `{block_min}` 至 `{block_max}`。",
           f"Block length is `{block_min}` to `{block_max}`.")
    repeats = summary.get("repeat_count", "-")
    cells = summary.get("cell_count", "-")
    bullet(lines, f"重複 `{repeats}` 次，共 `{cells}` 個格點。", f"`{repeats}` repeats across `{cells}` cells.")
    for channel_id in ("probe_a", "probe_b"):
        probe = summary.get(channel_id)
        if isinstance(probe, dict) and probe:
            chinese, english = _channel_name(channel_id, probe.get("label"))
            task = probe.get("task_type", "-")
            task_zh, task_en = _TASK_NAMES.get(task, (task, task))
            seeds = probe.get("seeds", [])
            bullet(lines, f"{chinese}｜任務 `{task_zh}`｜種子 `{seeds}`",
                   f"{english} | Task `{task_en}` | Seeds `{seeds}`")

    section(lines, "座標怎麼看", "Coordinates")
    for axis in ("x", "y"):
        chinese, english = _axis_name(summary, axis)
        bullet(lines, f"`{axis}` 軸是{chinese}。", f"The `{axis}` axis shows {english}.")
    if _axis_name(summary, "x")[1] == "End layer (j)" and _axis_name(summary, "y")[1] == "Start layer (i)":
        bullet(lines, "每個格點會將 `i..j` 的區塊重複插入 `repeat_count` 次，區塊長度為 `j - i + 1`。",
               "Each cell inserts the `i..j` block `repeat_count` times. Block length is `j - i + 1`.")

    section(lines, "結果怎麼解讀", "Result Interpretation")
    for chinese, english in _READING_GUIDE[1:]:
        bullet(lines, chinese, english)
    bullet(lines, "色階會截斷極端分數差，以保留其餘格點的對比。",
           "The color scale clips extreme deltas to preserve contrast across the remaining cells.")

    section(lines, "檔案索引", "File Index")
    for chinese, english, key in (
        ("總覽 PNG", "Overview PNG", "png_path"),
        ("摘要 JSON", "Summary JSON", "summary_path"),
        ("前幾名候選 CSV", "Top candidates CSV", "top_candidates_csv_path"),
    ):
        bullet(lines, f"{chinese}：`{manifest[key]}`", f"{english}: `{manifest[key]}`")
    for channel_id, files in channels.items():
        chinese, english = _CHANNEL_NAMES[channel_id]
        bullet(lines, f"{chinese} PNG：`{files['png_path']}`", f"{english} PNG: `{files['png_path']}`")

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_heat_map_artifacts(
    *,
    output_dir: Path,
    suite_id: str,
    heat_map_summary: dict[str, Any],
    created_at: str,
    base_config_id: str,
    selected_config_id: str,
    status: str,
) -> dict[str, Any]:
    _load_font(18)
    _load_font(30, bold=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    matrix_path = output_dir / "matrix.csv"
    cells_path = output_dir / "cells.csv"
    top_candidates_json_path = output_dir / "top_candidates.json"
    top_candidates_csv_path = output_dir / "top_candidates.csv"
    summary_path = output_dir / "summary.json"
    png_path = output_dir / "heatmap.png"
    manifest_path = output_dir / "manifest.json"
    readme_path = output_dir / "README.md"

    combined_summary = _channel_projection(heat_map_summary, "combined")
    _write_matrix_csv(matrix_path, combined_summary)
    _write_cells_csv(cells_path, combined_summary)
    _write_top_candidates_csv(top_candidates_csv_path, combined_summary)
    write_json(top_candidates_json_path, {"top_candidates": combined_summary.get("top_candidates", [])})
    write_json(summary_path, heat_map_summary)
    _write_heatmap_png(
        png_path,
        suite_id=suite_id,
        summary=heat_map_summary,
        base_config_id=base_config_id,
    )

    channel_artifacts: dict[str, dict[str, str]] = {}
    channels = heat_map_summary.get("channels", {})
    if isinstance(channels, dict):
        for channel_id in ("combined", "probe_a", "probe_b"):
            if channel_id not in channels:
                continue
            projected = _channel_projection(heat_map_summary, channel_id)
            channel_dir = output_dir / channel_id
            channel_dir.mkdir(parents=True, exist_ok=True)
            channel_matrix_path = channel_dir / "matrix.csv"
            channel_cells_path = channel_dir / "cells.csv"
            channel_top_candidates_csv_path = channel_dir / "top_candidates.csv"
            channel_top_candidates_json_path = channel_dir / "top_candidates.json"
            channel_summary_path = channel_dir / "summary.json"
            channel_png_path = channel_dir / "heatmap.png"
            _write_matrix_csv(channel_matrix_path, projected)
            _write_cells_csv(channel_cells_path, projected)
            _write_top_candidates_csv(channel_top_candidates_csv_path, projected)
            write_json(channel_top_candidates_json_path, {"top_candidates": projected.get("top_candidates", [])})
            write_json(channel_summary_path, projected)
            _write_heatmap_png(
                channel_png_path,
                suite_id=suite_id,
                summary=heat_map_summary,
                base_config_id=base_config_id,
                channel_id=channel_id,
            )
            channel_artifacts[channel_id] = {
                "matrix_path": str(channel_matrix_path.resolve()),
                "cells_path": str(channel_cells_path.resolve()),
                "top_candidates_json_path": str(channel_top_candidates_json_path.resolve()),
                "top_candidates_csv_path": str(channel_top_candidates_csv_path.resolve()),
                "summary_path": str(channel_summary_path.resolve()),
                "png_path": str(channel_png_path.resolve()),
            }

    manifest = {
        "suite_id": suite_id,
        "created_at": created_at,
        "status": status,
        "base_config_id": base_config_id,
        "selected_config_id": selected_config_id,
        "x_axis": heat_map_summary.get("x_axis"),
        "x_label": heat_map_summary.get("x_label"),
        "y_axis": heat_map_summary.get("y_axis"),
        "y_label": heat_map_summary.get("y_label"),
        "cell_count": heat_map_summary.get("cell_count"),
        "improved_cell_count": heat_map_summary.get("improved_cell_count"),
        "matrix_path": str(matrix_path.resolve()),
        "cells_path": str(cells_path.resolve()),
        "top_candidates_json_path": str(top_candidates_json_path.resolve()),
        "top_candidates_csv_path": str(top_candidates_csv_path.resolve()),
        "summary_path": str(summary_path.resolve()),
        "png_path": str(png_path.resolve()),
        "channel_artifacts": channel_artifacts,
    }
    _write_heat_map_readme(
        path=readme_path,
        suite_id=suite_id,
        summary=heat_map_summary,
        manifest=manifest,
    )
    manifest["readme_path"] = str(readme_path.resolve())
    write_json(manifest_path, manifest)
    manifest["manifest_path"] = str(manifest_path.resolve())
    manifest["output_dir"] = str(output_dir.resolve())
    return manifest
