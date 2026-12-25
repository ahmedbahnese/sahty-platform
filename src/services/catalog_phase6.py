"""Phase 6: قوائم مقدمين — تحقق عرض، استيراد CSV/XLSX بمعاينة،
واعتماد طلب مراجعة قاموس. لا باركود (مؤجل بقرار أحمد) ولا
«أشهر 200» قبل مراجعته/الطبيب — لا بيانات مخترعة.
"""
import base64
import csv
import io
import re
import zipfile
from datetime import datetime
from xml.etree import ElementTree

from src.models.user import db

MAX_IMPORT_ROWS = 500
MAX_IMPORT_BYTES = 2 * 1024 * 1024


def valid_duration(value):
    """(قيمة, خطأ) — مدة معلنة من المزود أو فارغة، لا اختراع."""
    if value is None or value == '':
        return None, None
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        return None, 'المدة يجب أن تكون عدد دقائق صحيحًا.'
    if minutes < 1 or minutes > 10080:
        return None, 'المدة يجب أن تكون بين دقيقة و7 أيام.'
    return minutes, None


def valid_preparation(value):
    if value is None:
        return None, None
    text = str(value).strip()
    if len(text) > 1000:
        return None, 'نص التحضير أطول من 1000 حرف.'
    return text or None, None


def valid_price(value):
    if value is None or value == '':
        return None, None
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None, 'السعر يجب أن يكون رقمًا.'
    if price < 0:
        return None, 'السعر لا يكون سالبًا.'
    return price, None


def apply_offer_fields(row, data):
    """مدة/تحضير على عرض مزود — يرجع رسالة خطأ عربية أو None."""
    if 'duration_minutes' in data:
        value, error = valid_duration(data.get('duration_minutes'))
        if error:
            return error
        row.duration_minutes = value
    if 'preparation_note' in data:
        value, error = valid_preparation(
            data.get('preparation_note'))
        if error:
            return error
        row.preparation_note = value
    return None


# ── استيراد قوائم المزود: معاينة بلا حفظ ثم حفظ الصالح فقط ─────
_HEADER_ALIASES = {
    'code': 'code', 'catalog_code': 'code', 'الكود': 'code',
    'catalog_item_id': 'catalog_item_id', 'item_id': 'catalog_item_id',
    'id': 'catalog_item_id', 'المعرف': 'catalog_item_id',
    'price': 'price_egp', 'price_egp': 'price_egp',
    'السعر': 'price_egp',
    'quantity': 'stock_quantity', 'stock': 'stock_quantity',
    'stock_quantity': 'stock_quantity', 'الكمية': 'stock_quantity',
    'duration': 'duration_minutes',
    'duration_minutes': 'duration_minutes',
    'المدة': 'duration_minutes',
    'preparation': 'preparation_note',
    'preparation_note': 'preparation_note',
    'التحضير': 'preparation_note',
    'available': 'available', 'متاح': 'available',
}


def _rows_from_csv(text):
    sample = text[:2048]
    delimiter = ';' if sample.count(';') > sample.count(',') else ','
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    return [row for row in reader]


def _rows_from_xlsx(raw):
    """قارئ XLSX بالمكتبة القياسية فقط (أول ورقة، قيم نصية/رقمية)."""
    ns = {'m': 'http://schemas.openxmlformats.org/'
               'spreadsheetml/2006/main'}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        shared = []
        if 'xl/sharedStrings.xml' in archive.namelist():
            root = ElementTree.fromstring(
                archive.read('xl/sharedStrings.xml'))
            for item in root.findall('m:si', ns):
                shared.append(''.join(
                    node.text or ''
                    for node in item.iter(
                        '{%s}t' % ns['m'])))
        sheet_name = next(
            (n for n in archive.namelist()
             if re.match(r'xl/worksheets/sheet\d+\.xml$', n)), None)
        if sheet_name is None:
            raise ValueError('لا ورقة عمل في الملف')
        root = ElementTree.fromstring(archive.read(sheet_name))
    rows = []
    for row_el in root.iter('{%s}row' % ns['m']):
        cells = {}
        for cell in row_el.findall('m:c', ns):
            ref = cell.get('r') or ''
            letters = re.match(r'[A-Z]+', ref)
            if not letters:
                continue
            index = 0
            for char in letters.group(0):
                index = index * 26 + (ord(char) - 64)
            inline = cell.find('m:is/m:t', ns)
            value_el = cell.find('m:v', ns)
            if inline is not None:
                value = inline.text or ''
            elif value_el is None:
                value = ''
            elif cell.get('t') == 's':
                pos = int(value_el.text or 0)
                value = shared[pos] if pos < len(shared) else ''
            else:
                value = value_el.text or ''
            cells[index - 1] = value
        if cells:
            rows.append([cells.get(i, '')
                         for i in range(max(cells) + 1)])
    return rows


def parse_import_file(filename, content_base64=None, content_text=None):
    """(صفوف خام, خطأ) — CSV نصًا أو XLSX/CSV base64."""
    name = (filename or '').lower()
    if content_text is not None:
        if len(content_text.encode('utf-8')) > MAX_IMPORT_BYTES:
            return None, 'الملف أكبر من 2 ميجابايت.'
        return _rows_from_csv(content_text), None
    if not content_base64:
        return None, 'ارفع ملف CSV أو Excel أولًا.'
    try:
        raw = base64.b64decode(content_base64, validate=True)
    except Exception:
        return None, 'محتوى الملف غير صالح.'
    if len(raw) > MAX_IMPORT_BYTES:
        return None, 'الملف أكبر من 2 ميجابايت.'
    try:
        if name.endswith('.xlsx'):
            return _rows_from_xlsx(raw), None
        return _rows_from_csv(raw.decode('utf-8-sig')), None
    except Exception:
        return None, 'تعذر قراءة الملف — تأكد أنه CSV أو Excel سليم.'


def _catalog_lookup(kind, code, item_id):
    if kind == 'lab':
        from src.models.lab_imaging import LabTestCatalog
        model = LabTestCatalog
    elif kind == 'radiology':
        from src.models.lab_imaging import ImagingExam
        model = ImagingExam
    else:
        from src.models.drugs import Drug
        model = Drug
    if item_id:
        try:
            return db.session.get(model, int(item_id))
        except (TypeError, ValueError):
            return None
    if code and kind in ('lab', 'radiology'):
        return model.query.filter_by(code=str(code).strip()).first()
    return None


def preview_import(kind, raw_rows):
    """معاينة بلا أي حفظ: صالح/خطأ برقم السطر كما قرر أحمد."""
    if not raw_rows:
        return None, 'الملف فارغ.'
    header = [_HEADER_ALIASES.get(str(cell).strip().lower(),
                                  str(cell).strip().lower())
              for cell in raw_rows[0]]
    if not ({'code', 'catalog_item_id'} & set(header)):
        return None, ('أول سطر يجب أن يحمل عناوين الأعمدة، '
                      'وفيها code أو catalog_item_id على الأقل.')
    if len(raw_rows) - 1 > MAX_IMPORT_ROWS:
        return None, f'الحد الأقصى {MAX_IMPORT_ROWS} سطرًا في الملف.'
    valid, errors = [], []
    for offset, cells in enumerate(raw_rows[1:], start=2):
        if not any(str(cell).strip() for cell in cells):
            continue
        data = {header[i]: (cells[i].strip()
                            if i < len(cells) else '')
                for i in range(len(header))}
        item = _catalog_lookup(
            kind, data.get('code'), data.get('catalog_item_id'))
        if item is None:
            errors.append({
                'line': offset,
                'error': 'عنصر غير موجود في القاموس بهذا '
                         'الكود/المعرف.'})
            continue
        price, error = valid_price(data.get('price_egp'))
        if error:
            errors.append({'line': offset, 'error': error})
            continue
        duration, error = valid_duration(
            data.get('duration_minutes'))
        if error:
            errors.append({'line': offset, 'error': error})
            continue
        preparation, error = valid_preparation(
            data.get('preparation_note'))
        if error:
            errors.append({'line': offset, 'error': error})
            continue
        stock = None
        if data.get('stock_quantity'):
            try:
                stock = int(float(data['stock_quantity']))
                if stock < 0:
                    raise ValueError
            except ValueError:
                errors.append({
                    'line': offset,
                    'error': 'الكمية يجب أن تكون عددًا غير سالب.'})
                continue
        available = str(data.get('available') or '').strip().lower()
        valid.append({
            'line': offset, 'catalog_item_id': item.id,
            'code': getattr(item, 'code', None),
            'name': getattr(item, 'name_ar', None)
                    or getattr(item, 'name_en', None),
            'price_egp': price, 'stock_quantity': stock,
            'duration_minutes': duration,
            'preparation_note': preparation,
            'available': available not in (
                '0', 'false', 'no', 'لا', 'غير متاح'),
        })
    return {'valid': valid, 'errors': errors,
            'valid_count': len(valid),
            'error_count': len(errors)}, None


def apply_import(kind, current_user, reg, valid_rows):
    """حفظ الصالح فقط لعروض هذا المزود — لا يمس أسعارًا خارج الملف."""
    saved = 0
    for entry in valid_rows:
        item_id = entry['catalog_item_id']
        if kind == 'lab':
            from src.models.lab_imaging import LabTestPrice
            row = LabTestPrice.query.filter_by(
                lab_id=reg.id, test_id=item_id).first()
            if row is None:
                row = LabTestPrice(
                    lab_id=reg.id, lab_user_id=current_user.id,
                    test_id=item_id)
                db.session.add(row)
            row.in_stock = entry['available']
        elif kind == 'radiology':
            from src.models.lab_imaging import ImagingPrice
            row = ImagingPrice.query.filter_by(
                center_id=reg.id, exam_id=item_id).first()
            if row is None:
                row = ImagingPrice(
                    center_id=reg.id,
                    center_user_id=current_user.id, exam_id=item_id)
                db.session.add(row)
            row.available = entry['available']
        else:
            from src.models.drugs import PharmacyDrug
            row = PharmacyDrug.query.filter_by(
                pharmacy_user_id=current_user.id,
                drug_id=item_id).first()
            if row is None:
                row = PharmacyDrug(
                    pharmacy_user_id=current_user.id,
                    provider_registration_id=reg.id, drug_id=item_id)
                db.session.add(row)
            row.is_available = entry['available']
            if entry['stock_quantity'] is not None:
                row.stock_quantity = entry['stock_quantity']
        if entry['price_egp'] is not None:
            row.price_egp = entry['price_egp']
        if entry['duration_minutes'] is not None:
            row.duration_minutes = entry['duration_minutes']
        if entry['preparation_note'] is not None:
            row.preparation_note = entry['preparation_note']
        saved += 1
    db.session.commit()
    return saved


# ── اعتماد طلب مراجعة: يضيف للقاموس ولا يعدّل طلبات قائمة ──────
def approve_review(review, reviewer, data):
    """(catalog_item_id, خطأ) — المراجع يكمل بيانات القاموس."""
    name_ar = (data.get('name_ar')
               or review.proposed_name_ar or '').strip()
    name_en = (data.get('name_en')
               or review.proposed_name_en or '').strip()
    if not name_ar or not name_en:
        return None, 'الاسم العربي والإنجليزي مطلوبان للاعتماد.'
    if review.kind in ('lab', 'radiology'):
        code = (data.get('code') or '').strip().upper()
        if not code:
            return None, 'كود ثابت مطلوب لعنصر التحليل/الأشعة.'
        if review.kind == 'lab':
            from src.models.lab_imaging import LabTestCatalog
            model = LabTestCatalog
            extra = {'category': (data.get('category')
                                  or '').strip() or None,
                     'sample_type': (data.get('sample_type')
                                     or '').strip() or None}
        else:
            from src.models.lab_imaging import ImagingExam
            model = ImagingExam
            extra = {'modality': (data.get('modality')
                                  or '').strip() or None,
                     'body_part': (data.get('body_part')
                                   or '').strip() or None}
        if model.query.filter_by(code=code).first() is not None:
            return None, 'هذا الكود مستخدم لعنصر قائم في القاموس.'
        item = model(code=code, name_ar=name_ar, name_en=name_en,
                     **extra)
    else:
        from src.models.drugs import Drug
        dedupe = 'review:' + re.sub(
            r'\s+', ' ', name_en.lower()).strip()
        if Drug.query.filter_by(dedupe_key=dedupe).first():
            return None, 'دواء بهذا الاسم موجود في القاموس.'
        item = Drug(
            name_ar=name_ar, name_en=name_en,
            active_ingredient=(data.get('active_ingredient')
                               or '').strip() or None,
            dosage_form=(data.get('dosage_form')
                         or '').strip() or None,
            strength=(data.get('strength') or '').strip() or None,
            source='catalog_review', dedupe_key=dedupe)
    db.session.add(item)
    db.session.flush()
    review.status = 'approved'
    review.catalog_item_id = item.id
    review.reviewer_user_id = reviewer.id
    review.decision_note = (data.get('decision_note')
                            or '').strip() or None
    review.decided_at = datetime.utcnow()
    db.session.commit()
    return item.id, None
