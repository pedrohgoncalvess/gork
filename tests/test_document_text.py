import unittest
from io import BytesIO
from zipfile import ZipFile

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from services.document_text import extract_document_text


def office_file(entries):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


class DocumentTextTests(unittest.TestCase):
    def test_extracts_text_from_pdf(self):
        writer = PdfWriter()
        page = writer.add_blank_page(width=300, height=400)
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        })
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 12 Tf 20 20 Td (Atendimento confirmado) Tj ET")
        page[NameObject("/Contents")] = stream
        buffer = BytesIO()
        writer.write(buffer)
        self.assertEqual(extract_document_text(buffer.getvalue(), "agenda.pdf"), "Atendimento confirmado")

    def test_extracts_text_from_docx_and_pptx(self):
        word = office_file({"word/document.xml": (
            '<w:document xmlns:w="urn:word"><w:p><w:r><w:t>Plano de </w:t>'
            '<w:t>entrega</w:t></w:r></w:p></w:document>'
        )})
        slides = office_file({
            "ppt/slides/slide1.xml": '<p:sld xmlns:p="urn:p" xmlns:a="urn:a"><a:p><a:t>Inicio</a:t></a:p></p:sld>',
            "ppt/slides/slide2.xml": '<p:sld xmlns:p="urn:p" xmlns:a="urn:a"><a:p><a:t>Resultados</a:t></a:p></p:sld>',
        })
        self.assertEqual(extract_document_text(word, "PLANO.DOCX"), "Plano de entrega")
        self.assertEqual(extract_document_text(slides, "apresentacao.pptx"), "Inicio\nResultados")

    def test_resolves_xlsx_shared_strings_and_values(self):
        workbook = office_file({
            "xl/sharedStrings.xml": "<sst><si><t>Orcamento</t></si></sst>",
            "xl/worksheets/sheet1.xml": (
                '<worksheet><row><c t="s"><v>0</v></c><c><v>42</v></c>'
                '<c t="inlineStr"><is><t>Reais</t></is></c></row></worksheet>'
            ),
        })
        self.assertEqual(extract_document_text(workbook, "dados.xlsx"), "Orcamento 42 Reais")

    def test_decodes_text_and_skips_unknown_files(self):
        self.assertEqual(extract_document_text("Opção;preço".encode("cp1252"), "precos.csv"), "Opção;preço")
        self.assertEqual(extract_document_text(b"opaque data", "program.exe"), "")
