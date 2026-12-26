#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["python-docx==1.2.0"]
# ///
"""Собирает report.docx и report.pdf из report.md по шаблону ГУАП.

Запуск: docs/build_report.py lab1-postgres-ha/docs/report.md
Поддерживает только то, что есть в отчётах: заголовки, абзацы, списки, таблицы, рисунки, **жирный** и `код`.
Нужны LibreOffice и pdftotext.
"""
import re
import subprocess
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Mm, Pt, RGBColor

CENTER, JUSTIFY, LEFT = WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.JUSTIFY, WD_ALIGN_PARAGRAPH.LEFT
UNNUMBERED = ("ВВЕДЕНИЕ", "ЗАКЛЮЧЕНИЕ", "СПИСОК")


def setup():
    doc = Document()
    page = doc.sections[0]
    page.page_width, page.page_height = Mm(210), Mm(297)
    page.left_margin, page.right_margin = Mm(30), Mm(15)
    page.top_margin = page.bottom_margin = Mm(20)
    page.footer_distance = Mm(10)
    page.different_first_page_header_footer = True  # на титуле номера страницы нет
    for name in ("Normal", "Heading 1", "Heading 2"):
        style = doc.styles[name]
        style.font.name, style.font.size = "Times New Roman", Pt(12)
        style.font.color.rgb = RGBColor(0, 0, 0)
        fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
        for attribute in list(fonts.attrib):
            if "Theme" in attribute:
                del fonts.attrib[attribute]
        for script in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            fonts.set(qn(script), "Times New Roman")
        style.paragraph_format.line_spacing = 1.5
        style.paragraph_format.space_before = style.paragraph_format.space_after = Pt(0)
    for name in ("Heading 1", "Heading 2"):
        doc.styles[name].font.bold = True
        doc.styles[name].paragraph_format.space_before = Pt(6)
    footer = page.footer.paragraphs[0]
    footer.alignment = CENTER
    for kind, text in (("begin", None), (None, "PAGE"), ("end", None)):
        run = footer.add_run()
        if kind:
            mark = OxmlElement("w:fldChar")
            mark.set(qn("w:fldCharType"), kind)
        else:
            mark = OxmlElement("w:instrText")
            mark.text = text
        run._r.append(mark)
    return doc


def add_text(paragraph, text, size=None):
    for part in re.split(r"(\*\*.+?\*\*|`.+?`)", text):
        if not part:
            continue
        bold, code = part.startswith("**"), part.startswith("`")
        run = paragraph.add_run(part.strip("*") if bold else part.strip("`") if code else part)
        run.bold = bold or None
        if code:
            run.font.name = "Courier New"
            run.font.size = Pt((size or 12) - 1.5)
        elif size:
            run.font.size = Pt(size)


def paragraph(doc, text, align=JUSTIFY, indent=True, size=None, before=0, after=0, spacing=1.5):
    item = doc.add_paragraph()
    item.alignment = align
    style = item.paragraph_format
    style.first_line_indent = Cm(1.25) if indent else Cm(0)
    style.space_before, style.space_after, style.line_spacing = Pt(before), Pt(after), spacing
    add_text(item, text, size)
    return item


def title_page(doc, title):
    def line(text, align=CENTER, before=0, size=None):
        return paragraph(doc, text, align, False, size, before, 0, 1.0)

    def signature(cells):
        table = doc.add_table(2, len(cells))
        for column, (value, caption) in enumerate(cells):
            for row, text in enumerate((value, caption)):
                cell = table.cell(row, column).paragraphs[0]
                cell.alignment = CENTER
                cell.paragraph_format.line_spacing = 1.0
                add_text(cell, text, 12 if row == 0 else 9)
        return table

    blank = "_" * 22
    line("МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ РОССИЙСКОЙ ФЕДЕРАЦИИ")
    line("Федеральное государственное автономное образовательное учреждение высшего образования", before=6)
    line("«Санкт-Петербургский государственный университет аэрокосмического приборостроения»")
    line("КАФЕДРА № ______", before=24)
    line("РАБОТА ЗАЩИЩЕНА С ОЦЕНКОЙ ____________", LEFT, 60)
    line("ПРЕПОДАВАТЕЛЬ", LEFT, 12)
    line("", LEFT, 12)
    signature([(blank, "должность, уч. степень, звание"), (blank, "подпись, дата"), (blank, "инициалы, фамилия")])
    line("РЕФЕРАТ", before=60, size=14)
    line(title.upper(), before=24, size=14)
    line("по дисциплине: Проектирование облачных приложений", before=30)
    line("РАБОТУ ВЫПОЛНИЛ", LEFT, 110)
    line("", LEFT, 12)
    signature([("СТУДЕНТ гр. № ________", ""), (blank, "подпись, дата"), (blank, "инициалы, фамилия")])
    line("Санкт-Петербург 2026", before=90)


def table(doc, lines):
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines]
    widths = [len(cell) for cell in rows[1]]  # число дефисов в разделителе задаёт долю ширины
    del rows[1]
    grid = doc.add_table(len(rows), len(rows[0]), style="Table Grid")
    grid.alignment = WD_TABLE_ALIGNMENT.CENTER
    grid.autofit = False
    for column, width in zip(grid.columns, widths):
        column.width = Mm(165 * width / sum(widths))
    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            cell = grid.cell(r, c)
            cell.width = Mm(165 * widths[c] / sum(widths))
            item = cell.paragraphs[0]
            item.paragraph_format.line_spacing = 1.0
            item.paragraph_format.space_before = item.paragraph_format.space_after = Pt(1.5)
            item.alignment = LEFT
            add_text(item, f"**{text}**" if r == 0 else text, 10)
    for row in grid.rows:  # строка не разрывается между страницами
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    header = OxmlElement("w:tblHeader")
    grid.rows[0]._tr.get_or_add_trPr().append(header)
    paragraph(doc, "", spacing=0.5)


def build(source, pages):
    """Собирает документ. pages: номера страниц для содержания из прошлого прохода."""
    doc = setup()
    lines = source.read_text().splitlines()
    title = lines[0].removeprefix("# ")
    title_page(doc, title)
    contents = paragraph(doc, "**СОДЕРЖАНИЕ**", CENTER, False, after=6)
    contents.paragraph_format.page_break_before = True
    headings = [(line.count("#", 0, 3) - 1, line.lstrip("# ")) for line in lines[1:] if line.startswith("##")]
    for level, text in headings:
        item = paragraph(doc, f"{text}\t{pages.get(text, '')}", LEFT, False)
        item.paragraph_format.left_indent = Cm(0.5 * (level - 1))
        item.paragraph_format.tab_stops.add_tab_stop(Mm(165), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)

    index, first = 1, True
    while index < len(lines):
        line = lines[index]
        index += 1
        if not line.strip():
            continue
        if line.startswith("##"):
            level, text = (1, line[3:]) if line.startswith("## ") else (2, line[4:])
            item = doc.add_paragraph(text, style=f"Heading {level}")
            if text.startswith(UNNUMBERED):
                item.alignment = CENTER
            else:
                item.paragraph_format.first_line_indent = Cm(1.25)
            item.paragraph_format.page_break_before = first or text.startswith("СПИСОК")
            first = False
        elif line.startswith("|"):
            start = index - 1
            while index < len(lines) and lines[index].startswith("|"):
                index += 1
            table(doc, lines[start:index])
        elif line.startswith("Таблица "):
            paragraph(doc, line, LEFT, False, before=6).paragraph_format.keep_with_next = True
        elif match := re.match(r"!\[(.*?)]\((.*?)\)(?:\{(\d+)})?", line):
            caption, image, width = match.groups()
            item = paragraph(doc, "", CENTER, False, before=6, spacing=1.0)
            item.add_run().add_picture(str(source.parent / image), width=Mm(int(width or 150)))
            item.paragraph_format.keep_with_next = True
            paragraph(doc, caption, CENTER, False, after=6)
        elif line.startswith("- "):
            paragraph(doc, f"– {line[2:]}")
        else:
            paragraph(doc, line)
    target = source.with_suffix(".docx")
    doc.core_properties.title, doc.core_properties.author = title, ""
    doc.save(target)
    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", source.parent, target],
                   check=True, capture_output=True)
    text = subprocess.run(["pdftotext", "-layout", source.with_suffix(".pdf"), "-"],
                          check=True, capture_output=True, text=True).stdout
    found = {}
    sheets = text.split("\f")[:-1]
    for number, sheet in enumerate(sheets, 1):
        if number > 2:  # титул и содержание пропускаем
            flat = re.sub(r"\s+", " ", sheet)
            found.update({name: number for _, name in headings if name not in found and name in flat})
    return found, len(sheets)


source = Path(sys.argv[1])
pages, _ = build(source, {})
pages, total = build(source, pages)
sources = total - next(number for name, number in pages.items() if name.startswith("СПИСОК")) + 1
body = total - 1 - sources
print(f"{source}: всего {total} стр., без титула и источников {body}")
if body > 10:
    sys.exit("Больше 10 страниц: сократите текст")
