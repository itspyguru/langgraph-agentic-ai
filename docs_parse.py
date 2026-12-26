"""ep08: turn the policy library (markdown and PDF files) into sections, then into small chunks.

A section is one heading and its text. A chunk ("child") is two or three sentences of a section: small, so its
embedding is about one thing. When we answer, we send the model the whole document the chunk came from (the
"parent"), so it reads the rule in context. Retrieve small, read big."""
import re
from dataclasses import dataclass, field
from pathlib import Path

import pypdf

POLICY_DIR = Path(__file__).parent / "data" / "policies"
CHILD_WORDS = 45   # a child chunk is at most this many words (about 60 tokens)


@dataclass
class Section:
    section_id: str   # "gw-refunds#cancelling-a-flexi-fare"
    heading: str
    text: str


@dataclass
class Document:
    doc_id: str       # the file name without .md or .pdf
    path: str
    meta: dict        # title, airline, topic, country, valid_from, valid_to
    sections: list = field(default_factory=list)

    @property
    def body(self):
        """The whole document as plain text: the parent we send to the model."""
        parts = ["# " + self.meta["title"]]
        for section in self.sections:
            parts.append(f"## {section.heading}\n{section.text}")
        return "\n\n".join(parts)


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def split_front_matter(text):
    """Markdown files start with key: value lines between two --- lines."""
    meta = {}
    if text.startswith("---\n"):
        _, front, text = text.split("---\n", 2)
        for line in front.strip().splitlines():
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
    return meta, text


def sections_from_lines(doc_id, lines):
    """lines: (kind, text) pairs, kind is "title", "heading" or "text". Text before the first heading
    becomes an "intro" section."""
    sections = []
    heading = "intro"
    paragraph = []
    for kind, text in lines + [("heading", None)]:
        if kind == "title":
            continue
        if kind == "heading":
            body = " ".join(paragraph).strip()
            if body:
                sections.append(Section(f"{doc_id}#{slug(heading)}", heading, body))
            heading = text
            paragraph = []
        else:
            paragraph.append(text)
    return sections


def parse_markdown(path):
    meta, text = split_front_matter(path.read_text())
    lines = []
    for line in text.splitlines():
        if line.startswith("# "):
            lines.append(("title", line[2:]))
        elif line.startswith("## "):
            lines.append(("heading", line[3:]))
        elif line.strip():
            lines.append(("text", line.strip()))
    return Document(path.stem, str(path), meta, sections_from_lines(path.stem, lines))


def pdf_fragments(page):
    """Every piece of text on the page with its position and font size. extract_text() alone loses the font,
    and the font size is the only thing that tells a heading from body text in a PDF."""
    fragments = []

    def visit(text, cm, tm, font, size):
        if text.strip():
            fragments.append({"x": tm[4], "y": tm[5], "size": size, "text": text.strip()})

    page.extract_text(visitor_text=visit)
    return fragments


def pdf_lines(page):
    """Group fragments that share a baseline into lines. Drop the running header and the "Page x of y" footer:
    they are on every page and would end up inside every chunk."""
    height = float(page.mediabox.height)
    rows = {}
    for fragment in pdf_fragments(page):
        if fragment["y"] > height - 50 or fragment["y"] < 50:
            continue
        rows.setdefault(round(fragment["y"]), []).append(fragment)
    lines = []
    for y in sorted(rows, reverse=True):
        lines.append(sorted(rows[y], key=lambda fragment: fragment["x"]))
    return lines


def table_sentences(rows):
    """A table row comes out of a PDF as "Change fee INR 2,500 + fare difference Free up to 24 h ...": the
    columns are gone. Rebuild each row as a sentence that names its columns."""
    header = rows[0]
    sentences = []
    for row in rows[1:]:
        for column, cell in zip(header[1:], row[1:]):
            sentences.append(f"{row[0]}, {column}: {cell}.")
    return sentences


def parse_pdf(path):
    reader = pypdf.PdfReader(path)
    meta = {}
    for pair in (reader.metadata.get("/Keywords") or "").split("|"):
        if "=" in pair:
            key, value = pair.split("=", 1)
            meta[key.strip()] = value.strip()
    lines = []
    table = []
    for page in reader.pages:
        for line in pdf_lines(page):
            if len(line) > 1:            # several fragments side by side: a table row
                table.append([fragment["text"] for fragment in line])
                continue
            if table:
                for sentence in table_sentences(table):
                    lines.append(("text", sentence))
                table = []
            fragment = line[0]
            if fragment["size"] >= 14:
                lines.append(("title", fragment["text"]))
            elif fragment["size"] >= 11:
                lines.append(("heading", fragment["text"]))
            else:
                lines.append(("text", fragment["text"]))
    if table:
        for sentence in table_sentences(table):
            lines.append(("text", sentence))
    return Document(path.stem, str(path), meta, sections_from_lines(path.stem, lines))


def load_documents(folder=POLICY_DIR):
    documents = []
    for path in sorted(folder.iterdir()):
        if path.suffix == ".md":
            documents.append(parse_markdown(path))
        elif path.suffix == ".pdf":
            documents.append(parse_pdf(path))
    return documents


def sentences(text):
    return re.split(r"(?<=[.!?])\s+", text.strip())


def child_chunks(section, max_words=CHILD_WORDS):
    """Pack whole sentences into chunks of at most max_words. A chunk never cuts a sentence in half."""
    chunks = []
    current = []
    for sentence in sentences(section.text):
        words_so_far = len(" ".join(current).split())
        if current and words_so_far + len(sentence.split()) > max_words:
            chunks.append(" ".join(current))
            current = []
        current.append(sentence)
    if current:
        chunks.append(" ".join(current))
    return chunks
