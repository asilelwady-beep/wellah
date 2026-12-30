"""Parse the product table shared by the merchant and dashboard import screens."""

import base64
import binascii
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import PurePath
import re
import unicodedata
from zipfile import BadZipFile, ZipFile

MAX_FILE_BYTES = 5_000_000
MAX_PRODUCTS = 10_000
MAX_COLUMNS = 64
MAX_PDF_PAGES = 100
HEADERS = {
    'name': {'اسم المنتج', 'الاسم', 'name', 'product name', 'product_name'},
    'section': {'القسم داخل المتجر', 'القسم الفرعي', 'القسم', 'store_section', 'section', 'subcategory'},
    'price': {'السعر', 'سعر الكيلو', 'السعر بالجنيه', 'price'},
    'stock': {'المخزون', 'الكمية', 'stock', 'quantity'},
    'unit': {'وحدة البيع', 'الوحدة', 'unit'},
    'step': {'زيادة الوزن بالجرام', 'weight_step_g', 'sale_step_grams'},
    'image': {'رابط الصورة', 'صورة المنتج', 'الصورة', 'image_url', 'image url', 'image', 'photo_url'},
}
DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬', '01234567890123456789.,')


def cell_text(value):
    if value is None:
        return ''
    text = unicodedata.normalize('NFKC', str(value)).replace('\u0640', '')
    return ' '.join(''.join(c for c in text if unicodedata.category(c) != 'Cf').split())


def section_text(value):
    if not isinstance(value, str):
        raise ValueError('اكتب اسم القسم كنص')
    result = cell_text(value)
    if len(result) > 80 or any(unicodedata.category(c).startswith('C') for c in result):
        raise ValueError('اسم القسم لا يتجاوز 80 حرفًا')
    return result


def header_positions(row):
    fields = [cell_text(value).lower() for value in row]
    return {key: next(i for i, label in enumerate(fields) if label in names)
            for key, names in HEADERS.items() if any(label in names for label in fields)}


def decimal_value(value, label, maximum, places):
    value = cell_text(value).translate(DIGITS)
    if not re.fullmatch(r'(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?', value):
        raise ValueError(label)
    try:
        number = Decimal(value.replace(',', ''))
        if number > maximum or number != number.quantize(Decimal(1).scaleb(-places)):
            raise ValueError(label)
    except InvalidOperation as error:
        raise ValueError(label) from error
    return number


# Allow only direct product photographs from the supported catalog image CDN.
# No request is made to user-supplied URLs on the server.
PRODUCT_PHOTO_URL = re.compile(
    r'https://cdn[.]mafrservices[.]com/(?:sys-master-root/h[0-9a-f]+/h[0-9a-f]+/[0-9]+/[0-9]+_main'
    r'|pim-content/EGY/media/product/([0-9]+)/[0-9]+/\1_main)[.](?:jpg|jpeg|png)'
    r'(?:[?]im=Resize=\(300,300\))?'
)


def parse_product(row, columns):
    def value(key):
        index = columns.get(key, len(row))
        return cell_text(row[index]) if index < len(row) else ''

    name = value('name')
    if not 1 <= len(name) <= 160:
        raise ValueError('اكتب اسم منتج من حرف إلى 160 حرف')
    unit = value('unit').lower()
    if unit in ('كيلو', 'كجم', 'كيلوجرام', 'وزن', 'بالوزن', 'kg', 'weight'):
        weighted = True
    elif unit in ('', 'قطعة', 'بالقطعة', 'عبوة', 'piece', 'each', 'unit'):
        weighted = False
    else:
        raise ValueError('وحدة البيع لازم تكون قطعة أو كيلو')
    step = value('step')
    if step and not weighted:
        raise ValueError('زيادة الوزن بالجرام متاحة لوحدة الكيلو فقط')
    step = int(decimal_value(step or '1', 'زيادة الوزن لازم تكون من 1 إلى 100000 جرام', 100_000, 0)) if weighted else 0
    if weighted and step == 0:
        raise ValueError('زيادة الوزن لازم تكون من 1 إلى 100000 جرام')
    price = decimal_value(value('price'), 'اكتب سعرًا صحيحًا بالجنيه برقمين بعد العلامة العشرية كحد أقصى', 10_000_000, 2)
    if price <= 0:
        raise ValueError('السعر لازم يكون أكبر من صفر')
    stock = decimal_value(value('stock') or '0', 'اكتب المخزون بعدد قطع صحيح أو بالكيلو بدقة جرام', 9_999_999, 3 if weighted else 0)
    product = {'name': name, 'price': float(price), 'stock': float(stock), 'sale_step_grams': step}
    image = value('image')
    if image:
        if len(image) > 1024 or not PRODUCT_PHOTO_URL.fullmatch(image):
            raise ValueError('رابط الصورة غير مدعوم؛ استخدم رابط صورة منتج مباشر من مصدر الكتالوج المدعوم')
        product['image'] = image
    return product


def products_from_tables(tables, *, sections_only=False):
    required = {'name', 'section'} if sections_only else {'name', 'price'}
    products = []
    names = set()
    for source, rows, inherited_columns in tables:
        columns = inherited_columns
        for index, row in enumerate(rows, 1):
            if index > MAX_PRODUCTS + MAX_PDF_PAGES:
                raise ValueError('عدد الصفوف في الملف كبير')
            if not any(cell_text(value) for value in row):
                continue
            candidate = header_positions(row)
            if required <= candidate.keys():
                columns = candidate
                continue
            if columns is None:
                # A title above the header is fine.
                continue
            try:
                if sections_only:
                    def value(key):
                        index = columns[key]
                        return cell_text(row[index]) if index < len(row) else ''
                    name, section = value('name'), section_text(value('section'))
                    if not 1 <= len(name) <= 160 or not section:
                        raise ValueError('اكتب اسم المنتج والقسم داخل المتجر')
                    product = {'name':name, 'store_section':section}
                else:
                    product = parse_product(row, columns)
                name_key = product['name'].casefold()
                if name_key in names:
                    raise ValueError('اسم المنتج مكرر في الملف: ' + product['name'])
            except ValueError as error:
                raise ValueError(f'{source}، صف {index} — {error}') from error
            names.add(name_key)
            products.append(product)
            if len(products) > MAX_PRODUCTS:
                raise ValueError('الحد الأقصى 10000 منتج في الملف')
        if columns is None:
            label = 'القسم داخل المتجر' if sections_only else 'السعر'
            raise ValueError(f'{source} يحتاج جدول فيه عمود «اسم المنتج» وعمود «{label}»')
    if not products:
        raise ValueError('الملف لا يحتوي على منتجات بعد صف العناوين')
    return products


def xlsx_tables(raw):
    from openpyxl import load_workbook

    with ZipFile(BytesIO(raw)) as archive:
        entries = archive.infolist()
        if len(entries) > 2048 or sum(entry.file_size for entry in entries) > 50_000_000:
            raise ValueError('حجم بيانات Excel بعد فك الضغط كبير')
    workbook = load_workbook(BytesIO(raw), read_only=True, data_only=True, keep_links=False)
    try:
        if not workbook.worksheets:
            raise ValueError('ملف Excel لا يحتوي على ورقة منتجات')
        sheet = workbook.worksheets[0]
        if (sheet.max_column or 0) > MAX_COLUMNS:
            raise ValueError('جدول المنتجات يحتوي على أعمدة كثيرة')
        yield 'ورقة Excel الأولى', sheet.iter_rows(max_col=sheet.max_column or MAX_COLUMNS, values_only=True), None
    finally:
        workbook.close()


def xls_tables(raw):
    import xlrd

    workbook = xlrd.open_workbook(file_contents=raw, on_demand=True, ragged_rows=True)
    try:
        if not workbook.nsheets:
            raise ValueError('ملف Excel لا يحتوي على ورقة منتجات')
        sheet = workbook.sheet_by_index(0)
        if sheet.ncols > MAX_COLUMNS:
            raise ValueError('جدول المنتجات يحتوي على أعمدة كثيرة')
        yield 'ورقة Excel الأولى', (sheet.row_values(i) for i in range(sheet.nrows)), None
    finally:
        workbook.release_resources()


def reverse_arabic(value):
    return re.sub(r'[\u0621-\u064a]+(?: +[\u0621-\u064a]+)*',
                  lambda match: match[0][::-1], cell_text(value))


def pdf_tables(raw):
    import pdfplumber

    with pdfplumber.open(BytesIO(raw), unicode_norm='NFKC') as document:
        if len(document.pages) > MAX_PDF_PAGES:
            raise ValueError('الحد الأقصى 100 صفحة للملف PDF')
        columns = None
        width = 0
        rtl = False
        for page in document.pages:
            source = f'صفحة PDF رقم {page.page_number}'
            found = False
            if len(page.chars) > 60_000 or len(page.edges) > 12_000:
                raise ValueError(f'{source} تحتوي على بيانات كثيرة')
            for table in page.extract_tables():
                table_width = len(table[0])
                if table_width > MAX_COLUMNS:
                    continue
                positioned_headers = [(i, header_positions(row)) for i, row in enumerate(table)]
                header = next((item for item in positioned_headers if {'name', 'price'} <= item[1].keys()), None)
                reverse_table = False
                if header is None:
                    for i, row in enumerate(table):
                        labels = header_positions([reverse_arabic(value) for value in row])
                        if {'name', 'price'} <= labels.keys():
                            header = i, labels
                            reverse_table = True
                            break
                if header is not None:
                    index, columns = header
                    width = table_width
                    rtl = reverse_table
                    table = table[index:]
                elif columns is None or table_width != width or found:
                    continue
                if rtl:
                    table = [[reverse_arabic(value) for value in row] for row in table]
                found = True
                yield source, table, columns
            if not found:
                raise ValueError(f'{source} تحتاج جدول منتجات بنص قابل للتحديد. لو الملف صور، ارفعه بصيغة Excel')


def parse_catalog_file(filename, encoded, *, sections_only=False):
    extension = PurePath(str(filename)).suffix.lower()
    readers = {'.xlsx': xlsx_tables, '.xls': xls_tables, '.pdf': pdf_tables}
    if sections_only and extension not in ('.xlsx','.xls'):
        raise ValueError('تحديث الأقسام يحتاج ملف Excel')
    if extension not in readers:
        raise ValueError('اختر ملف Excel أو PDF للمنتجات')
    if not isinstance(encoded, str) or not encoded or len(encoded) > ((MAX_FILE_BYTES + 2) // 3) * 4:
        raise ValueError('اختر ملفًا حجمه حتى 5 ميجابايت')
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as error:
        raise ValueError('تعذر استلام الملف. اختاره مرة تانية') from error
    if not raw or len(raw) > MAX_FILE_BYTES:
        raise ValueError('اختر ملفًا حجمه حتى 5 ميجابايت')
    if extension == '.pdf' and not raw.startswith(b'%PDF-'):
        raise ValueError('الملف المرفوع ليس PDF صالحًا')
    try:
        return products_from_tables(readers[extension](raw), sections_only=sections_only)
    except ValueError:
        raise
    except (ImportError, BadZipFile) as error:
        raise ValueError('تعذر فتح الملف بالصيغة المختارة. احفظ نسخة جديدة وحاول تاني') from error
    except Exception as error:
        # The document readers use format-specific errors for malformed or encrypted files.
        raise ValueError('تعذر قراءة الملف. تأكد إنه سليم ومفتوح من غير كلمة مرور') from error
