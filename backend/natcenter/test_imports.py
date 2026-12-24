from datetime import date
from io import BytesIO
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from openpyxl import Workbook, load_workbook

from .imports import MAX_BYTES, MAX_ROWS, SheetRequired, parse_upload, template_xlsx


def as_xlsx(book):
    output = BytesIO()
    book.save(output)
    book.close()
    return SimpleUploadedFile("Список.XLSX", output.getvalue())


def as_csv(text, encoding="utf-8"):
    return SimpleUploadedFile("Список.csv", text.encode(encoding))


def as_docx(table_xml):
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", b"<Types/>")
        archive.writestr("word/document.xml", (
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f'<w:body>{table_xml}</w:body></w:document>'
        ).encode())
    return SimpleUploadedFile("Справочник.docx", output.getvalue())


class RegisterCSVTests(SimpleTestCase):
    def test_delimiters_encodings_and_header_order(self):
        for delimiter in (";", ",", "\t"):
            for encoding in ("utf-8-sig", "cp1251"):
                with self.subTest(delimiter=delimiter, encoding=encoding):
                    lines = [
                        delimiter.join(("Примечания", " КУЛЬТУРА ", "Код  образца", "Архив", "№ кат. ВИР")),
                        delimiter.join(('"Первая, вторая; третья"', "Тест", " 001 ", "папка", "0002")),
                    ]
                    self.assertEqual(parse_upload(as_csv("\r\n".join(lines), encoding)), [
                        {"row": 2, "code": "001", "crop": "Тест", "catalog_number": "0002",
                         "variety": "", "notes": "Первая, вторая; третья"},
                    ])

    def test_missing_values_and_duplicates_are_preserved(self):
        upload = as_csv("\nSample_code;Crop;catalog_number\n;;\n007\n007;Тест;04\n;Тест;05\n")
        rows = parse_upload(upload)
        self.assertEqual([(r["row"], r["code"], r["crop"], r["catalog_number"]) for r in rows], [
            (4, "007", "", ""), (5, "007", "Тест", "04"), (6, "", "Тест", "05")
        ])

    def test_crop_from_file_precedes_default(self):
        upload = as_csv("Код;Культура;ВИР\nX;Из файла;001\nY;;002\n")
        rows = parse_upload(upload, crop=" Общая ")
        self.assertEqual([r["crop"] for r in rows], ["Из файла", "Общая"])
        with self.assertRaisesMessage(ValidationError, "культуру"):
            parse_upload(as_csv("Код;ВИР\nX;001"))

    def test_catalog_accepts_names_without_codes_but_requires_a_name_header(self):
        upload = as_csv("Название;№ кат. ВИР\n[Не указано];0001234567890123456789")
        rows = parse_upload(upload, crop="Общая", catalog=True)
        self.assertEqual(rows, [{
            "row": 2, "code": "", "crop": "Общая", "catalog_number": "0001234567890123456789",
            "variety": "", "notes": "",
        }])
        with self.assertRaisesMessage(ValidationError, "Код образца"):
            parse_upload(upload, crop="Общая")
        with self.assertRaisesMessage(ValidationError, "Название"):
            parse_upload(as_csv("Код;ВИР\nX;001"), crop="Общая", catalog=True)

    def test_multiline_notes_keep_source_line_numbers(self):
        upload = as_csv('Код;ВИР;Комментарий\n1;007;"один\nдва"\n2;008;\n')
        rows = parse_upload(upload, crop="Тест")
        self.assertEqual(rows[0]["notes"], "один\nдва")
        self.assertEqual(rows[1]["row"], 4)

    def test_rejects_bad_headers_malformed_rows_and_formulas(self):
        for text, fragment in [
            ("Код;Культура\n1;А", "заголовки"),
            ("Код;ВИР;Код образца\n1;А;2", "дважды"),
            ("Код;ВИР\n ; \n", "нет строк"),
            ('Код;ВИР\n1;"текст\n', "CSV"),
            ("Код;ВИР\n  =1+1;А", "формул"),
            ("Код;ВИР\n@SUM(A1);А", "формул"),
            ("a" * 150_000, "CSV"),
            ("Код;ВИР\n1;А\x00", "CSV"),
        ]:
            with self.subTest(fragment=fragment), self.assertRaisesMessage(ValidationError, fragment):
                parse_upload(as_csv(text), crop="Тест")

    def test_row_limit_excludes_header_and_empty_lines(self):
        text = "Код;ВИР\n" + "1;А\n\n" * MAX_ROWS
        self.assertEqual(len(parse_upload(as_csv(text), crop="Тест")), MAX_ROWS)
        with self.assertRaisesMessage(ValidationError, str(MAX_ROWS)):
            parse_upload(as_csv(text + "2;Б\n"), crop="Тест")

    def test_extension_size_and_empty_upload(self):
        with self.assertRaisesMessage(ValidationError, ".xlsx"):
            parse_upload(SimpleUploadedFile("data.xls", b"x"))
        with self.assertRaisesMessage(ValidationError, "пуст"):
            parse_upload(as_csv(""))
        upload = SimpleUploadedFile("data.csv", b"x" * (MAX_BYTES + 1))
        upload.size = 0
        with self.assertRaisesMessage(ValidationError, "5 МБ"):
            parse_upload(upload)


class RegisterXlsxTests(SimpleTestCase):
    def test_empty_template_and_round_trip(self):
        book = load_workbook(BytesIO(template_xlsx()))
        self.assertEqual(list(book.active.values), [
            ("Код образца", "Культура", "№ кат. ВИР", "Сорт", "Примечание"),
        ])
        for column in ("A", "C", "D"):
            self.assertEqual(book.active.column_dimensions[column].number_format, "@")
        book.active.append(["0004", "Тест", "02", "Название", "Архив"])
        self.assertEqual(parse_upload(as_xlsx(book)), [
            {"row": 2, "code": "0004", "crop": "Тест", "catalog_number": "02",
             "variety": "Название", "notes": "Архив"},
        ])

    def test_zeros_empty_rows_optional_notes_and_header_aliases(self):
        book = Workbook()
        sheet = book.active
        sheet.append(["crop", "Код пробы", "Кат № ВИР"])
        sheet["B4"] = 12
        sheet["B4"].number_format = "00000"
        sheet["C4"] = 23
        sheet["C4"].number_format = "000"
        sheet.append(["Тест", 0])
        self.assertEqual(parse_upload(as_xlsx(book)), [
            {"row": 4, "code": "00012", "crop": "", "catalog_number": "023", "variety": "", "notes": ""},
            {"row": 5, "code": "0", "crop": "Тест", "catalog_number": "", "variety": "", "notes": ""},
        ])

    def test_sheet_selection_and_ps_source_headers(self):
        book = Workbook()
        book.active.title = "PSV"
        book.active.append(["№ (PSV)", "№ кат. ВИР", "Название"])
        book.active.append(["PSV-009", 123, "Первый"])
        book.active.append(["PSV-018", None, None])
        psa = book.create_sheet("PSA")
        psa.append(["Идентификатор (PSA)", "Каталог ВИР", "Название сорта / популяции"])
        psa.append(["PSA-009", 700, "[Не указано]"])
        ps = book.create_sheet("PS")
        ps.append(["№", "подвид", "№ кат. ВИР", "Название"])
        ps.append([42, "Описание", "0123", None])
        upload = as_xlsx(book)
        with self.assertRaises(SheetRequired) as caught:
            parse_upload(upload)
        self.assertEqual(caught.exception.sheets, ["PSV", "PSA", "PS"])
        with self.assertRaisesMessage(ValidationError, "отсутствует"):
            parse_upload(upload, sheet="Отсутствует")
        rows = parse_upload(upload, sheet="PSV", crop="Тест")
        self.assertEqual([(r["code"], r["catalog_number"], r["variety"]) for r in rows], [
            ("PSV-009", "123", "Первый"), ("PSV-018", "", "")
        ])
        row = parse_upload(upload, sheet="PSA", crop="Тест")[0]
        self.assertEqual((row["code"], row["variety"]), ("PSA-009", ""))
        row = parse_upload(upload, sheet="PS", crop="Тест")[0]
        self.assertEqual((row["code"], row["catalog_number"]), ("PS-42", "0123"))

    def test_ordinal_is_not_a_sample_code_on_other_sheets(self):
        book = Workbook()
        book.active.append(["№", "ВИР", "Сорт"])
        book.active.append([5, 6, "Пятый"])
        upload = as_xlsx(book)
        with self.assertRaisesMessage(ValidationError, "Код образца"):
            parse_upload(upload, crop="Тест")
        self.assertEqual(parse_upload(upload, catalog=True, crop="Тест")[0]["code"], "")

    def test_unreliable_numbers_and_date_in_name_have_row_specific_errors(self):
        book = Workbook()
        book.active.append(["Код", "ВИР", "Сорт"])
        for number in (4.25, 1234567890123456, date(2004, 3, 5)):
            book.active.append(["A", number, "Первый"])
        book.active.append(["B", "004", date(2004, 3, 5)])
        book.active.append(["C", "004", "Третий"])
        rows = parse_upload(as_xlsx(book), crop="Тест")
        for record in rows[:3]:
            self.assertIn(f'B{record["row"]}', record["error"])
            self.assertEqual(record["catalog_number"], "")
        self.assertIn("Вместо сорта в таблице дата", rows[3]["error"])
        self.assertIn("C5", rows[3]["error"])
        self.assertNotIn("error", rows[-1])

    def test_formula_is_rejected_even_in_an_extra_column(self):
        book = Workbook()
        book.active.append(["Код", "ВИР", "Лишний"])
        book.active.append(["1", "А", "=1+1"])
        with self.assertRaisesMessage(ValidationError, "C2"):
            parse_upload(as_xlsx(book), crop="Тест")

    def test_rejects_external_links(self):
        book = Workbook()
        book.active["A1"].hyperlink = "https://example.org/list"
        with self.assertRaisesMessage(ValidationError, "Внешние ссылки"):
            parse_upload(as_xlsx(book))

    def test_rejects_invalid_book_and_untrusted_xml_before_openpyxl(self):
        with self.assertRaisesMessage(ValidationError, "XLSX"):
            parse_upload(SimpleUploadedFile("list.xlsx", b"no workbook"))
        for name, value in (("xl/vbaProject.bin", b"data"), ("xl/meta.xml", b"<!DOCTYPE x><x/>")):
            contents = BytesIO(template_xlsx())
            with ZipFile(contents, "a") as archive:
                archive.writestr(name, value)
            with self.subTest(name=name), patch("natcenter.imports.load_workbook") as reader:
                with self.assertRaises(ValidationError):
                    parse_upload(SimpleUploadedFile("list.xlsx", contents.getvalue()))
                reader.assert_not_called()

    def test_uncompressed_size_checked_before_reading_members(self):
        contents = BytesIO()
        with ZipFile(contents, "w", ZIP_DEFLATED) as archive:
            archive.writestr("[Content_Types].xml", b" " * 2048)
        with patch("natcenter.imports.MAX_UNPACKED", 1024), patch.object(ZipFile, "open") as opener:
            with self.assertRaisesMessage(ValidationError, "размера"):
                parse_upload(SimpleUploadedFile("list.xlsx", contents.getvalue()))
            opener.assert_not_called()


class RegisterDocxTests(SimpleTestCase):
    def test_catalog_table_keeps_text_numbers_and_ignores_row_ordinal(self):
        table = """
        <w:tbl>
          <w:tr>
            <w:tc><w:p><w:r><w:t>№ п.п</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>№ кат. </w:t></w:r><w:r><w:t>ВИР</w:t></w:r></w:p></w:tc>
            <w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr><w:p><w:r><w:t>Название</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>Примечание</w:t></w:r></w:p></w:tc>
          </w:tr>
          <w:tr>
            <w:tc><w:p><w:r><w:t>813</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>00</w:t></w:r><w:r><w:t>123</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>Тест</w:t></w:r></w:p></w:tc>
            <w:tc><w:p/></w:tc>
            <w:tc><w:p><w:r><w:t>Архив</w:t></w:r></w:p></w:tc>
          </w:tr>
        </w:tbl>
        """
        upload = as_docx(table)
        with self.assertRaises(ValidationError):
            parse_upload(upload, crop="Общая")
        self.assertEqual(parse_upload(upload, crop="Общая", catalog=True), [
            {"row": 2, "code": "", "catalog_number": "00123", "crop": "Общая",
             "variety": "Тест", "notes": "Архив"},
        ])

    def test_rejects_ambiguous_documents_and_word_fields(self):
        for xml in ["", "<w:tbl/><w:tbl/>", "<w:tbl><w:fldSimple/></w:tbl>"]:
            with self.subTest(xml=xml), self.assertRaises(ValidationError):
                parse_upload(as_docx(xml), crop="Тест", catalog=True)
