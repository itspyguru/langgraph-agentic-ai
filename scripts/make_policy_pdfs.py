"""Write the five policy PDFs in data/policies/ from the markdown in scripts/pdf_src/.

Real policy documents often arrive as PDFs, so ep08 has to parse some. These are made with fpdf2 on purpose like
real ones: a running header and a "Page x of y" footer on every page, headings only in a bigger bold font, and one
table. The metadata (airline, topic, dates) goes in the PDF's Keywords field.

    python scripts/make_policy_pdfs.py"""
from datetime import datetime, timezone
from pathlib import Path

from fpdf import FPDF

SOURCE = Path(__file__).parent / "pdf_src"
OUT = Path(__file__).parent.parent / "data" / "policies"


def read_source(path):
    """Split the front matter (key: value lines between ---) from the body."""
    _, front, body = path.read_text().split("---\n", 2)
    meta = {}
    for line in front.strip().splitlines():
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip()
    return meta, body


class PolicyPDF(FPDF):
    def __init__(self, header_text):
        super().__init__()
        self.header_text = header_text

    def header(self):
        self.set_font("Helvetica", "I", 8)
        self.cell(0, 8, self.header_text, align="C")
        self.ln(12)

    def footer(self):
        self.set_y(-15)
        self.set_font("Helvetica", "I", 8)
        self.cell(0, 10, f"Page {self.page_no()} of {{nb}}", align="C")


def write_table(pdf, lines):
    rows = []
    for line in lines:
        cells = []
        for cell in line.strip().strip("|").split("|"):
            cells.append(cell.strip())
        rows.append(cells)
    pdf.set_font("Helvetica", "", 8)
    with pdf.table(first_row_as_headings=True, line_height=5, col_widths=(22, 40, 40, 28)) as table:
        for cells in rows:
            row = table.row()
            for cell in cells:
                row.cell(cell)
    pdf.ln(3)


def make_pdf(path):
    meta, body = read_source(path)
    pdf = PolicyPDF(meta.pop("header"))
    pdf.set_title(meta["title"])
    keywords = []
    for key, value in meta.items():
        keywords.append(f"{key}={value}")
    pdf.set_keywords(" | ".join(keywords))
    pdf.set_creator("YatraDesk policy library")
    pdf.set_creation_date(datetime(2026, 4, 1, tzinfo=timezone.utc))   # same bytes on every run
    pdf.add_page()
    table_lines = []
    for line in body.strip().splitlines():
        if line.startswith("|"):
            table_lines.append(line)
            continue
        if table_lines:
            write_table(pdf, table_lines)
            table_lines = []
        if line.startswith("# "):
            pdf.set_font("Helvetica", "B", 16)
            pdf.multi_cell(0, 9, line[2:], new_x="LMARGIN", new_y="NEXT")
            pdf.ln(2)
        elif line.startswith("## "):
            pdf.set_font("Helvetica", "B", 12)
            pdf.multi_cell(0, 7, line[3:], new_x="LMARGIN", new_y="NEXT")
        elif line.strip():
            pdf.set_font("Helvetica", "", 10)
            pdf.multi_cell(0, 5, line, new_x="LMARGIN", new_y="NEXT")
        else:
            pdf.ln(3)
    if table_lines:
        write_table(pdf, table_lines)
    target = OUT / (path.stem + ".pdf")
    pdf.output(str(target))
    return target


if __name__ == "__main__":
    for source in sorted(SOURCE.glob("*.md")):
        print("wrote", make_pdf(source))
