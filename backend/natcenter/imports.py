"""Чтение входных списков Наццентра без обращения к базе данных."""
import csv
import re
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from defusedxml.ElementTree import fromstring, iterparse
from django.core.exceptions import ValidationError
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill


MAX_ROWS = 1000
MAX_BYTES = 5 * 1024 * 1024
MAX_UNPACKED = 20 * 1024 * 1024
MAX_COLUMNS = 64
HEADERS = ("Код образца", "Культура", "№ кат. ВИР", "Сорт", "Примечание")
FORMULA = re.compile(r"^(?:=|[+@-]\s*[\w.]+\s*\()")
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
ALIASES = {
    "code": {
        "код образца", "код пробы", "номер образца", "образец", "код", "code", "sample code",
        "№ (psv)", "идентификатор (psa)",
    },
    "crop": {"культура", "наименование культуры", "название культуры", "crop"},
    "catalog_number": {
        "№ кат вир", "кат № вир", "каталог вир", "№ вир", "номер вир", "вир",
        "номер по каталогу вир", "№ по каталогу вир", "каталожный номер вир", "catalog number",
    },
    "variety": {
        "сорт", "название", "название сорта", "название сорта/популяции", "сорт/название",
        "название/сорт", "наименование", "variety", "name",
    },
    "notes": {"примечание", "примечания", "комментарий", "комментарии", "note", "notes", "comment"},
}


class SheetRequired(ValidationError):
    def __init__(self, sheets):
        self.sheets = list(sheets)
        super().__init__("Выберите лист Excel для загрузки.")


def _header(text):
    normalized = " ".join(text.casefold().replace("_", " ").replace(".", " ").split())
    normalized = re.sub(r"\s*/\s*", "/", normalized)
    return next((key for key, names in ALIASES.items() if normalized in names), None)


def _columns(headers, *, sheet, crop, catalog):
    columns = {}
    for index, value in enumerate(headers):
        field = "code" if sheet == "PS" and value == "№" else _header(value)
        if field in columns:
            raise ValidationError(f"Столбец «{value}» указан дважды.")
        if field:
            columns[field] = index
    if "catalog_number" not in columns or ("variety" if catalog else "code") not in columns:
        if catalog:
            raise ValidationError("Для справочника нужны заголовки «№ кат. ВИР» и «Название» или «Сорт».")
        raise ValidationError("Нужны заголовки «Код образца» и «№ кат. ВИР».")
    if not crop and "crop" not in columns:
        raise ValidationError("Укажите культуру при загрузке или добавьте столбец «Культура».")
    return columns


def _identifier(cell, key, errors):
    """Не выдавать округлённый Excel номер за точный идентификатор."""
    if isinstance(cell, str) or cell.value is None or isinstance(cell.value, str):
        return _cell_text(cell)
    if type(cell.value) is int and len(str(abs(cell.value))) <= 15:
        fmt = cell.number_format or "General"
        if re.fullmatch(r"0{1,64}", fmt):
            return str(cell.value).zfill(len(fmt))
        if fmt in {"General", "@"}:
            return str(cell.value)
    label = "номер ВИР" if key == "catalog_number" else "код образца"
    errors.append(f"Проверьте ячейку {cell.coordinate}. Введите {label} как текст без округления.")
    return ""


def _records(rows, *, crop, catalog, sheet=""):
    columns = None
    records = []
    remaining = MAX_BYTES
    for number, cells in rows:
        if len(cells) > MAX_COLUMNS:
            raise ValidationError(f"В файле должно быть не больше {MAX_COLUMNS} столбцов.")
        values = [_cell_text(cell) for cell in cells]
        if not any(values):
            continue
        if any(FORMULA.match(value) for value in values):
            raise ValidationError(f"Строка {number}. Замените формулы значениями.")
        if columns is None:
            columns = _columns(values, sheet=sheet, crop=crop, catalog=catalog)
            ps_number = sheet == "PS" and "code" in columns and values[columns["code"]] == "№"
            continue
        if len(records) >= MAX_ROWS:
            raise ValidationError(f"За один раз можно загрузить не более {MAX_ROWS} строк с данными.")
        record = {"row": number, **dict.fromkeys(ALIASES, "")}
        errors = []
        for key, index in columns.items():
            if index >= len(cells):
                continue
            cell, value = cells[index], values[index]
            if value.casefold() == "[не указано]":
                continue
            if key in {"catalog_number", "code"}:
                value = _identifier(cell, key, errors)
            elif key == "variety" and getattr(cell, "data_type", "") == "d":
                errors.append(f"Вместо сорта в таблице дата. Проверьте ячейку {cell.coordinate}.")
            record[key] = value
            # В XLSX длинная строка может храниться один раз и повторяться в тысячах ячеек.
            remaining -= len(value)
        if remaining < 0:
            raise ValidationError("Слишком много текста. Разделите список на несколько файлов.")
        if ps_number and record["code"].isdecimal():
            record["code"] = "PS-" + record["code"]
        record["crop"] = record["crop"] or crop
        if errors:
            record["error"] = " ".join(errors)
        records.append(record)
    if not records:
        raise ValidationError("В файле нет строк с данными.")
    return records


def _csv_rows(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("cp1251")
        except UnicodeDecodeError as exc:
            raise ValidationError("Сохраните CSV в кодировке UTF-8 или Windows-1251.") from exc
    if "\x00" in text:
        raise ValidationError("Ожидается текстовый CSV в кодировке UTF-8 или Windows-1251.")
    # На выбор разделителя не должны влиять запятые и переносы строк в примечаниях.
    first = next((line for line in StringIO(text, newline="") if line.strip()), "")
    delimiters = (";", ",", "\t")
    delimiter = max(delimiters, key=first.count)
    for candidate in delimiters:
        try:
            cells = next(csv.reader([first], delimiter=candidate))
        except csv.Error:
            continue
        if len(cells) > 1 and any(_header(value) == "catalog_number" for value in cells):
            delimiter = candidate
            break
    reader = csv.reader(StringIO(text, newline=""), delimiter=delimiter, strict=True)
    try:
        while True:
            number = reader.line_num + 1
            row = next(reader, None)
            if row is None:
                break
            yield number, row
    except csv.Error as exc:
        raise ValidationError(f"Ошибка формата CSV в строке {reader.line_num}. Проверьте кавычки и длину полей.") from exc


def _check_archive(data, kind):
    with ZipFile(BytesIO(data)) as archive:
        items = archive.infolist()
        names = {item.filename.casefold() for item in items}
        if len(items) > 256 or len(names) != len(items) or sum(i.file_size for i in items) > MAX_UNPACKED:
            raise ValidationError(f"Превышены ограничения размера или структуры {kind}.")
        if "[content_types].xml" not in names:
            raise ValidationError(f"Не удалось распознать файл {kind}.")
        elements = 0
        for item in items:
            name = item.filename.lower().replace("\\", "/")
            if (
                item.flag_bits & 1 or item.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                or ".." in name.split("/") or name.startswith("/")
                or "vbaproject" in name or "externallinks/" in name
                or name.endswith("connections.xml") or "/embeddings/" in name
            ):
                raise ValidationError(f"Нужен обычный {kind} без макросов, внешних связей и шифрования.")
            if not name.endswith((".xml", ".rels")):
                continue
            with archive.open(item) as source:
                for _, element in iterparse(source, forbid_dtd=True):
                    elements += 1
                    if elements > 300_000:
                        raise ValidationError(f"Слишком сложная структура {kind}.")
                    if element.get("TargetMode", "").casefold() == "external":
                        raise ValidationError(f"Внешние ссылки в {kind} запрещены.")
                    if "macroenabled" in element.get("ContentType", "").casefold():
                        raise ValidationError(f"Макросы в {kind} запрещены.")
                    if element.tag.endswith("}row") and int(element.get("r", "1")) > 1_048_576:
                        raise ValidationError("Недопустимый номер строки в XLSX.")
                    element.clear()


def _cell_text(cell):
    if isinstance(cell, str):
        return cell.strip()
    if cell.data_type in {"f", "e"}:
        raise ValidationError(f"Ячейка {cell.coordinate}. Замените формулы и ошибки Excel значениями.")
    value = cell.value
    if value is None:
        return ""
    if isinstance(value, str) and len(value) > 32767:
        raise ValidationError(f"Ячейка {cell.coordinate} превышает ограничение длины текста Excel.")
    return str(value).strip()


def _xlsx_records(data, *, sheet, crop, catalog):
    book = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
    try:
        sheets = [ws.title for ws in book.worksheets]
        if not sheet and len(sheets) > 1:
            raise SheetRequired(sheets)
        if not sheets or sheet and sheet not in sheets:
            raise ValidationError("Выбранный лист отсутствует в книге Excel.")
        worksheet = book[sheet or sheets[0]]
        # Не доверяем объявленному диапазону листа. Он может скрывать строки.
        worksheet.reset_dimensions()
        return _records(
            enumerate(worksheet.iter_rows(), 1), sheet=worksheet.title, crop=crop, catalog=catalog,
        )
    finally:
        book.close()


def _word_rows(table):
    for number, row in enumerate(table.findall(WORD + "tr"), 1):
        values = []
        for cell in row.findall(WORD + "tc"):
            # В объединённой ячейке текст относится только к левому столбцу.
            size = cell.find(f"{WORD}tcPr/{WORD}gridSpan")
            width = int(size.get(WORD + "val")) if size is not None else 1
            if width < 1 or len(values) + width > MAX_COLUMNS:
                raise ValidationError("Недопустимая ширина таблицы Word.")
            paragraphs = [
                "".join(node.text or "" for node in paragraph.iter(WORD + "t"))
                for paragraph in cell.findall(WORD + "p")
            ]
            values.append("\n".join(paragraphs))
            values.extend([""] * (width - 1))
        yield number, values


def _docx_records(data, crop):
    with ZipFile(BytesIO(data)) as archive:
        root = fromstring(archive.read("word/document.xml"), forbid_dtd=True)
    tables = list(root.iter(WORD + "tbl"))
    if len(tables) != 1:
        raise ValidationError("Оставьте в документе Word одну таблицу справочника.")
    table = tables[0]
    if any(node.tag in {WORD + "fldSimple", WORD + "instrText"} for node in table.iter()):
        raise ValidationError("Замените поля и формулы Word обычным текстом.")
    return _records(_word_rows(table), crop=crop, catalog=True)


def parse_upload(upload, *, sheet="", crop="", catalog=False) -> list[dict]:
    extension = Path(getattr(upload, "name", "") or "").suffix.casefold()
    crop = (crop or "").strip()
    if extension not in {".csv", ".xlsx"} and not (catalog and extension == ".docx"):
        formats = ".xlsx, .csv или .docx" if catalog else ".xlsx или .csv"
        raise ValidationError(f"Выберите файл {formats}.")
    if (getattr(upload, "size", 0) or 0) > MAX_BYTES:
        raise ValidationError("Максимальный размер файла — 5 МБ.")
    if getattr(upload, "seekable", lambda: False)():
        upload.seek(0)
    data = upload.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValidationError("Максимальный размер файла — 5 МБ.")
    if not data:
        raise ValidationError("Файл пуст.")
    if extension == ".csv":
        return _records(_csv_rows(data), crop=crop, catalog=catalog)
    kind = extension[1:].upper()
    try:
        _check_archive(data, kind)
        if extension == ".docx":
            return _docx_records(data, crop)
        return _xlsx_records(data, sheet=sheet, crop=crop, catalog=catalog)
    except ValidationError:
        raise
    except Exception as exc:
        raise ValidationError(f"Не удалось прочитать {kind}. Проверьте файл и сохраните его заново.") from exc


def template_xlsx() -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = "Входной список"
    sheet.freeze_panes = "A2"
    sheet.append(HEADERS)
    for column in ("A", "C", "D"):
        sheet.column_dimensions[column].number_format = "@"
    sheet.row_dimensions[1].height = 24
    for cell, width in zip(sheet[1], (26, 28, 22, 38, 55)):
        sheet.column_dimensions[cell.column_letter].width = width
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="145864")
        cell.alignment = Alignment(vertical="center", indent=1)
    output = BytesIO()
    book.save(output)
    book.close()
    return output.getvalue()
