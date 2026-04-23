"""Экспорт отчётов по модулям производства в .xlsx и .pdf."""
from __future__ import annotations

import io
import logging
from datetime import datetime
from typing import Iterable

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

_logger = logging.getLogger(__name__)

_EXCEL_HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
_EXCEL_HEADER_FONT = Font(bold=True, color="FFFFFF")
_EXCEL_HEADER_ALIGN = Alignment(horizontal="center", vertical="center")
_FONT_REGISTERED = False


def _register_cyrillic_font() -> str:
    """Зарегистрировать кириллический шрифт для reportlab (если доступен)."""
    global _FONT_REGISTERED
    if _FONT_REGISTERED:
        return "CyrillicFont"
    for candidate in ("arial.ttf", "DejaVuSans.ttf", "calibri.ttf", "tahoma.ttf"):
        for base in (
            "C:/Windows/Fonts/",
            "/usr/share/fonts/truetype/dejavu/",
            "/System/Library/Fonts/Supplemental/",
        ):
            try:
                pdfmetrics.registerFont(TTFont("CyrillicFont", base + candidate))
                _FONT_REGISTERED = True
                return "CyrillicFont"
            except Exception:  # noqa: BLE001
                continue
    return "Helvetica"


_FORBIDDEN_SHEET_CHARS = ("*", ":", "/", "\\", "?", "[", "]")


def _sanitize_sheet_title(title: str) -> str:
    """Привести имя листа к требованиям openpyxl.

    - убрать запрещённые символы (``* : / \\ ? [ ]``);
    - схлопнуть пробелы;
    - обрезать до 31 символа.
    """
    cleaned = title or "Report"
    for ch in _FORBIDDEN_SHEET_CHARS:
        cleaned = cleaned.replace(ch, " ")
    cleaned = " ".join(cleaned.split()).strip()
    return cleaned[:31] or "Report"


def build_xlsx(
    *,
    title: str,
    headers: list[str],
    rows: Iterable[list],
) -> bytes:
    """Собрать .xlsx из заголовка и строк."""
    wb = Workbook()
    ws = wb.active
    # Имя листа в Excel не допускает символов * : / \ ? [ ] и длину >31 символа.
    # Используем безопасное статичное имя — русский заголовок всё равно пишем в A1.
    safe_title = _sanitize_sheet_title(title)
    try:
        ws.title = safe_title
    except Exception:  # noqa: BLE001
        ws.title = "Report"

    ws.append([title])
    ws.append([f"Сформировано: {datetime.now().strftime('%d.%m.%Y %H:%M')}"])
    ws.append([])
    ws.append(headers)

    for cell in ws[4]:
        cell.fill = _EXCEL_HEADER_FILL
        cell.font = _EXCEL_HEADER_FONT
        cell.alignment = _EXCEL_HEADER_ALIGN

    for row in rows:
        ws.append(row)

    for idx, col in enumerate(ws.columns, start=1):
        max_len = 12
        for cell in col:
            try:
                max_len = max(max_len, min(60, len(str(cell.value or ""))))
            except Exception:
                continue
        ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = max_len + 2

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def build_pdf(
    *,
    title: str,
    headers: list[str],
    rows: Iterable[list],
) -> bytes:
    """Собрать .pdf из заголовка и строк (табличный вид)."""
    font_name = _register_cyrillic_font()
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=1.5 * cm,
        rightMargin=1.5 * cm,
        topMargin=1.2 * cm,
        bottomMargin=1.2 * cm,
    )
    styles = getSampleStyleSheet()
    title_style = styles["Title"]
    title_style.fontName = font_name
    normal_style = styles["Normal"]
    normal_style.fontName = font_name

    story = [
        Paragraph(title, title_style),
        Paragraph(
            f"Сформировано: {datetime.now().strftime('%d.%m.%Y %H:%M')}",
            normal_style,
        ),
        Spacer(1, 0.4 * cm),
    ]

    data = [headers]
    for row in rows:
        data.append([str(c) if c is not None else "" for c in row])

    table = Table(data, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F4E78")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                ("FONTNAME", (0, 0), (-1, -1), font_name),
                ("FONTSIZE", (0, 0), (-1, 0), 10),
                ("FONTSIZE", (0, 1), (-1, -1), 8),
                ("ALIGN", (0, 0), (-1, 0), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#9CA3AF")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.whitesmoke, colors.white]),
            ]
        )
    )
    story.append(table)
    doc.build(story)
    return buffer.getvalue()


def _truncate(value, limit: int = 80) -> str:
    text = "" if value is None else str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def defects_headers() -> list[str]:
    """Заголовки для экспорта заявок по браку."""
    return [
        "ID",
        "Дата",
        "Автор",
        "Участок",
        "Статус",
        "Описание",
        "Фото (ID)",
        "Комментариев",
    ]


def defects_rows(items: list) -> list[list]:
    """Преобразовать выдачу defect_service.list_defects в строки таблицы."""
    result = []
    for defect, author, comments_count in items:
        result.append(
            [
                defect.id,
                defect.created_at.strftime("%d.%m.%Y %H:%M") if defect.created_at else "",
                (author.display_name or author.login) if author else f"#{defect.author_id}",
                defect.workshop or "—",
                defect.status,
                _truncate(defect.description, 120),
                defect.photo_file_id or "",
                comments_count,
            ]
        )
    return result


def schemes_headers() -> list[str]:
    """Заголовки для экспорта правок схем."""
    return [
        "ID",
        "Дата",
        "Конструктор",
        "Участок",
        "Название",
        "Статус согласования",
        "Версия",
        "Файл (ID)",
        "Описание",
    ]


def schemes_rows(items: list) -> list[list]:
    """Строки для экспорта правок схем."""
    result = []
    for scheme, user in items:
        result.append(
            [
                scheme.id,
                scheme.created_at.strftime("%d.%m.%Y %H:%M") if scheme.created_at else "",
                (user.display_name or user.login) if user else f"#{scheme.constructor_id}",
                scheme.workshop or "—",
                _truncate(scheme.title, 80),
                scheme.approval_status,
                scheme.current_version,
                scheme.current_file_id or "",
                _truncate(scheme.description, 120),
            ]
        )
    return result


def daily_reports_headers() -> list[str]:
    """Заголовки для экспорта ежедневных отчётов."""
    return [
        "ID",
        "Дата отчёта",
        "Сотрудник",
        "Статус",
        "Задач",
        "Выполнено",
        "Отправлен",
    ]


def daily_reports_rows(items: list) -> list[list]:
    """Строки для экспорта ежедневных отчётов."""
    result = []
    for report, user in items:
        tasks = report.tasks or []
        done = sum(1 for t in tasks if isinstance(t, dict) and t.get("done"))
        result.append(
            [
                report.id,
                report.report_date.strftime("%d.%m.%Y") if report.report_date else "",
                (user.display_name or user.login) if user else f"#{report.employee_id}",
                report.status,
                len(tasks),
                done,
                report.submitted_at.strftime("%d.%m.%Y %H:%M")
                if report.submitted_at
                else "—",
            ]
        )
    return result
