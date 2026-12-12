"""The text of an email's attachment (abdoh/google/files.py, story 208)."""

import io
import zipfile

import pytest

from abdoh.google.files import FILE_CHARS, NoText, text_of_file


def tiny_pdf(words: str) -> bytes:
    """A one-page PDF with `words` on it."""
    stream = f"BT /F1 18 Tf 20 100 Td ({words}) Tj ET".encode()
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 144]/Contents 4 0 R"
        b"/Resources<</Font<</F1 5 0 R>>>>>>",
        b"<</Length %d>>stream\n" % len(stream) + stream + b"\nendstream",
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return out


def office(parts: dict[str, str]) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for name, xml in parts.items():
            z.writestr(name, xml)
    return data.getvalue()


def test_a_pdf():
    assert text_of_file("Deck.PDF", tiny_pdf("Ockham Labs deck")) == "[page 1]\nOckham Labs deck"


def test_word_powerpoint_and_excel():
    word = office({
        "word/document.xml": "<w:document><w:body><w:p><w:r><w:t>Two-page</w:t></w:r>"
        '<w:r><w:t xml:space="preserve"> proposal &amp; plan</w:t></w:r></w:p>'
        "<w:p><w:r><w:t>Second</w:t></w:r></w:p></w:body></w:document>"
    })  # fmt: skip
    assert text_of_file("proposal.docx", word) == "Two-page proposal & plan\nSecond"
    slide = "<p:sld><a:p><a:r><a:t>{}</a:t></a:r></a:p></p:sld>"
    slides = office({"ppt/slides/slide2.xml": slide.format("Market"),
                     "ppt/slides/slide1.xml": slide.format("Ockham")})  # fmt: skip
    assert text_of_file("deck.pptx", slides) == "[slide 1]\nOckham\n[slide 2]\nMarket"
    sheet = office({
        "xl/sharedStrings.xml": "<sst><si><t>Price</t></si></sst>",
        "xl/worksheets/sheet1.xml": '<worksheet><sheetData><row><c r="A1" t="s"><v>0</v></c>'
        '<c r="B1"><v>42</v></c></row></sheetData></worksheet>',
    })  # fmt: skip
    assert text_of_file("prices.xlsx", sheet) == "[sheet 1]\nPrice 42"


def test_text_html_and_what_has_no_text():
    assert text_of_file("notes.txt", "Größe: 3".encode()) == "Größe: 3"
    assert text_of_file("page.html", b"<p>Hi <b>there</b></p>") == "Hi there"
    assert len(text_of_file("big.txt", b"x " * FILE_CHARS)) < FILE_CHARS + 30
    with pytest.raises(NoText, match="picture"):
        text_of_file("photo.jpg", b"...")
    with pytest.raises(NoText, match="can't read .zip"):
        text_of_file("files.zip", b"...")
    with pytest.raises(NoText, match="couldn't be opened"):
        text_of_file("broken.pdf", b"not a pdf")


def test_office_zip_bomb_is_rejected(monkeypatch):
    monkeypatch.setattr("abdoh.google.files.MAX_ZIP_ENTRY_BYTES", 500)
    huge = office({"word/document.xml": "<w:p><w:t>" + ("A" * 2000) + "</w:t></w:p>"})
    with pytest.raises(NoText, match="too large"):
        text_of_file("bomb.docx", huge)
