"""Safely add sourced Heinz ketchup, mayonnaise, BBQ, mustard and other sauces for Al Baraka."""
import json
import logging
import re
import sqlite3
import unicodedata
from pathlib import Path

IMPORT_KEY = 'baraka-heinz-sauces-20261231-v2'
SECTIONS = {'الكاتشب','المايونيز','المستردة','صوصات وتتبيلات','صلصة الطماطم','الخل'}
ALLOWED_BRANDS = {'هاينز','ديكسي ميلز','أيلو','أمريكان جاردن','جاردينو','كاتشي','هارفست','درة','كوكس','قها'}
ALLOWED_IMAGE_HOSTS = ('https://cdn.mafrservices.com/pim-content/',
    'https://cdn.mafrservices.com/sys-master-root/',
    'https://cdnprod.mafretailproxy.com/sys-master-root/',
    'https://talabat.dhmedia.io/image/',
    'https://cdn.taw9eel.com/media/catalog/product/',
    'https://dixie-mills.com/images/thumbs/',
    'https://www.dixie-mills.com/images/thumbs/',
    'https://www.riccostores.com/image/cache/',
    'https://www.osmanmarket.com/us/136/pidwebp600/',
    'https://azwaaa.com/cdn/shop/files/')
ALLOWED_SOURCE_HOSTS = ('https://www.carrefouregypt.com/mafegy/en/',
    'https://www.talabat.com/egypt/',
    'https://www.taw9eel.com/en/',
    'https://dixie-mills.com/en/',
    'https://www.dixie-mills.com/',
    'https://www.riccostores.com/',
    'https://www.carrefouregypt.com/mafegy/ar/',
    'https://supermarket.kanbkam.com/eg/',
    'https://www.osmanmarket.com/p/',
    'https://azwaaa.com/products/')

def _name_key(value):
    s = unicodedata.normalize('NFKC', str(value or '')).casefold()
    s = s.translate(str.maketrans({
        'أ':'ا','إ':'ا','آ':'ا','ى':'ي','ة':'ه','ـ':'',
        '٠':'0','١':'1','٢':'2','٣':'3','٤':'4','٥':'5','٦':'6',
        '٧':'7','٨':'8','٩':'9',
    }))
    s = re.sub(r'[\u064b-\u065f\u0670]', '', s)
    return ' '.join(sorted(re.sub(r'[^a-z0-9\u0621-\u064a]+', ' ', s).split()))

def seed_baraka_heinz_sauces(db, root, now):
    path = Path(root) / 'baraka-heinz-sauces-catalog.json'
    if not path.is_file():
        return
    if db.execute('SELECT 1 FROM catalog_imports WHERE key=?', (IMPORT_KEY,)).fetchone():
        return
    shops = []
    for shop in db.execute('SELECT id,name,category FROM merchants WHERE deleted=0'):
        if ('البركه' in _name_key(shop['name']).split() and
            ('سوبر' in _name_key(shop['category']) or 'بقال' in _name_key(shop['category']))):
            shops.append(shop)
    if len(shops) > 1:
        shops = [s for s in shops if _name_key(s['name']) == 'البركه']
    if len(shops) != 1:
        logging.warning('Al Baraka sauces import skipped: shop count=%d', len(shops))
        return
    shop = shops[0]
    try:
        doc = json.loads(path.read_text(encoding='utf-8'))
        if doc.get('import_key') != IMPORT_KEY:
            raise ValueError('Mismatched catalog import key')
        items = doc['products']
        if not isinstance(items, list) or not 1 <= len(items) <= 110:
            raise ValueError('Invalid catalog size')
        checked, seen = [], set()
        for item in items:
            name, section, brand, image, source, credit = (
                item.get(k) for k in ('name','section','brand','image','source','credit'))
            if not isinstance(name, str) or not 8 <= len(name) <= 170:
                raise ValueError('Invalid product name')
            if section not in SECTIONS or brand not in ALLOWED_BRANDS or brand not in name:
                raise ValueError('Invalid section or brand for ' + name)
            if not isinstance(image, str) or not image.startswith(ALLOWED_IMAGE_HOSTS):
                raise ValueError('Unexpected image source for ' + name)
            if not isinstance(source, str) or not source.startswith(ALLOWED_SOURCE_HOSTS):
                raise ValueError('Unexpected merchant source for ' + name)
            if not isinstance(credit, str) or not credit:
                raise ValueError('Image attribution missing for ' + name)
            key = _name_key(name)
            if not key or key in seen:
                raise ValueError('Duplicate item name ' + name)
            seen.add(key)
            if source.startswith('https://www.osmanmarket.com/p/'):
                sku = source.split('/p/')[-1].split('?', 1)[0]
                if not sku.isdigit() or ('/pidwebp600/' + sku + '/') not in image:
                    raise ValueError('Osman Market image/SKU mismatch: ' + name)
            if source.startswith('https://www.osmanmarket.com/p/'):
                sku = source.split('/p/')[-1].split('?', 1)[0]
                if not sku.isdigit() or '/pidwebp600/' + sku + '/' not in image:
                    raise ValueError('Osman product/photo mismatch: ' + name)
            if source.startswith('https://www.carrefouregypt.com/'):
                sku = source.split('/p/')[-1].split('?', 1)[0]
                if not sku.isdigit():
                    raise ValueError('Carrefour SKU absent: ' + name)
                if image.startswith('https://cdn.mafrservices.com/'):
                    filename = image.split('?',1)[0].rsplit('/',1)[-1]
                    if filename not in (sku+'_main.jpg',sku+'_1.jpg',sku+'_2.jpg'):
                        raise ValueError('Carrefour image does not match SKU: ' + name)
            checked.append((name,section,image,source,credit,key))
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        logging.exception('Al Baraka sauces manifest validation failed')
        return
    db.execute('SAVEPOINT baraka_heinz_sauces')
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS baraka_heinz_sauces_sources (
            product_id INTEGER PRIMARY KEY REFERENCES products(id),
            source_url TEXT NOT NULL,
            image_url TEXT NOT NULL,
            recorded_at TEXT NOT NULL
        )""")
        existing = {}
        for p in db.execute('SELECT id,name,image FROM products WHERE merchant_id=? AND deleted=0', (shop['id'],)):
            existing.setdefault(_name_key(p['name']), []).append(p)
        added, filled, skipped = 0,0,0
        sections = {}
        for name,section,image,source,credit,key in checked:
            matches = existing.get(key, [])
            if len(matches) != 0:
                if len(matches) != 1:
                    skipped += 1
                    continue
                current = str(matches[0]['image'] or '').strip()
                if current and not current.startswith('/product-illustration/'):
                    skipped += 1
                    continue
                db.execute('UPDATE products SET image=?,image_credit=? WHERE id=? AND merchant_id=? AND deleted=0',
                           (image,credit,matches[0]['id'],shop['id']))
                pid = matches[0]['id']
                filled += 1
            else:
                pid = db.execute("""INSERT INTO products (
                    name,category,store_section,price,stock,active,price_pending,
                    merchant_id,image,image_credit,catalog_preview,
                    sale_step_grams,min_weight_grams
                ) VALUES (?,?,?,0,0,0,1,?,?,?,0,0,0)""",
                    (name,shop['category'],section,shop['id'],image,credit)).lastrowid
                added += 1
                sections[section] = sections.get(section,0)+1
                existing.setdefault(key,[]).append({'id':pid,'name':name,'image':image})
            db.execute('INSERT OR REPLACE INTO baraka_heinz_sauces_sources VALUES (?,?,?,?)',
                       (pid,source,image,now()))
        db.execute('INSERT INTO catalog_imports(key,imported_at) VALUES (?,?)',(IMPORT_KEY,now()))
        db.execute('RELEASE SAVEPOINT baraka_heinz_sauces')
        logging.warning('Al Baraka sauces: added %s hidden drafts, filled %s missing photos, skipped %s existing; sections=%s shop=%s',
                        added,filled,skipped,sections,shop['id'])
    except (sqlite3.Error, ValueError, TypeError):
        db.execute('ROLLBACK TO SAVEPOINT baraka_heinz_sauces')
        db.execute('RELEASE SAVEPOINT baraka_heinz_sauces')
        logging.exception('Al Baraka sauces import rolled back')
