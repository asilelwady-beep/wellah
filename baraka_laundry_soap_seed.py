"""Safe, deduplicating Al Baraka laundry detergent and soap import."""
import json
import logging
import re
import sqlite3
import unicodedata
from pathlib import Path

IMPORT_KEY = 'baraka-laundry-soap-20261231-v1'
SECTIONS = {'مسحوق غسيل أوتوماتيك','مسحوق غسيل عادي ويدوي','جل وسوائل غسيل الملابس',
            'عروض ومنتجات غسيل الملابس','منعم ومعطر الملابس',
            'صابون الاستحمام والعناية بالجسم','عروض الصابون متعددة القطع'}
IMAGE_PREFIXES = (
  'https://cdn.mafrservices.com/sys-master-root/',
  'https://cdn.mafrservices.com/pim-content/',
  'https://cdnprod.mafretailproxy.com/sys-master-root/',
  'https://www.osmanmarket.com/us/136/pidwebp600/',
  'https://assets.kenzz.com/products/',
  'https://talabat.dhmedia.io/image/',
  'https://metro-website-images.s3.eu-west-1.amazonaws.com/products/',
  'https://www.alosraonline.com/media/catalog/product/',
  'https://img.dawaaegypt.com/photos/',
  'https://lemon.sa/image/catalog/',
  'https://nazarjanssupermarket.com/cdn/shop/products/',
  'https://mcprod.spinneys-egypt.com/media/catalog/product/',
  'https://wuilt-assets-v2-dev.s3.amazonaws.com/',
)
SOURCE_PREFIXES = (
  'https://www.carrefouregypt.com/mafegy/',
  'https://www.osmanmarket.com/p/',
  'https://kenzz.com/product/',
  'https://www.talabat.com/egypt/',
  'https://www.metro-markets.com/product/',
  'https://www.alosraonline.com/',
  'https://dawaaegypt.com/product/',
  'https://lemon.sa/en/',
  'https://nazarjanssupermarket.com/products/',
  'https://spinneys-egypt.com/en/',
  'https://saheb-elsaada.com/ar/product/',
)

def _key(s):
    s = unicodedata.normalize('NFKC', str(s or '')).casefold()
    s = s.translate(str.maketrans({'أ':'ا','إ':'ا','آ':'ا','ى':'ي','ة':'ه','ـ':''}))
    s = re.sub(r'[\u064b-\u065f\u0670]', '', s)
    return ' '.join(sorted(re.sub(r'[^a-z0-9\u0621-\u064a]+', ' ', s).split()))

def seed_baraka_laundry_soap(db, root, now):
    path = Path(root) / 'baraka-laundry-soap-catalog.json'
    if not path.is_file():
        return
    if db.execute('SELECT 1 FROM catalog_imports WHERE key=?', (IMPORT_KEY,)).fetchone():
        return
    shops = []
    for shop in db.execute('SELECT id,name,category FROM merchants WHERE deleted=0'):
        name = _key(shop['name']).split()
        cat = _key(shop['category'])
        if 'البركه' in name and ('سوبر' in cat or 'بقال' in cat):
            shops.append(shop)
    if len(shops) > 1:
        shops = [shop for shop in shops if _key(shop['name']) == 'البركه']
    if len(shops) != 1:
        logging.warning('Al Baraka laundry and soap import skipped; matching shops=%s', len(shops))
        return
    shop = shops[0]
    try:
        doc = json.loads(path.read_text(encoding='utf-8'))
        if doc.get('import_key') != IMPORT_KEY:
            raise ValueError('Mismatched import version')
        entries = doc['products']
        if not isinstance(entries, list) or not 1 <= len(entries) <= 80:
            raise ValueError('Invalid laundry and soap catalog size')
        seen = set()
        checked = []
        for item in entries:
            name, section, image, source, credit = (item.get(k) for k in (
                'name', 'section', 'image', 'source', 'credit'))
            if not isinstance(name, str) or not 5 <= len(name) <= 160 or section not in SECTIONS:
                raise ValueError('Bad laundry or soap title or section')
            if not isinstance(image, str) or not image.startswith(IMAGE_PREFIXES):
                raise ValueError('Unverified photo host for ' + name)
            if not isinstance(source, str) or not source.startswith(SOURCE_PREFIXES):
                raise ValueError('Unverified retailer source for ' + name)
            if not isinstance(credit, str) or not credit:
                raise ValueError('Missing image credit')
            if item.get('brand') not in {'أوكسي','أريال','برسيل','تايد','بونكس','باهي','شايني','داوني','كومفرت','ديتول','سافانا','لوكس','لايفبوي','ريفولي'}:
                raise ValueError('Unexpected brand for ' + name)
            key = _key(name)
            if not key or key in seen:
                raise ValueError('Duplicate laundry or soap product in manifest: ' + name)
            seen.add(key)
            if source.startswith('https://www.osmanmarket.com/p/'):
                sku = source.rstrip('/').rsplit('/', 1)[-1]
                if not sku.isdigit() or ('/pidwebp600/' + sku + '/') not in image:
                    raise ValueError('Osman photo / product mismatch: ' + name)
            if source.startswith('https://www.carrefouregypt.com/mafegy/'):
                sku = source.split('/p/')[-1].split('?')[0]
                if image.startswith('https://cdn.mafrservices.com/'):
                    filename = image.split('?', 1)[0].rsplit('/', 1)[-1]
                    if not sku.isdigit() or filename not in (sku + '_main.jpg', sku + '_1.jpg', sku + '_2.jpg'):
                        raise ValueError('Carrefour photo / product mismatch: ' + name)
            checked.append((name, section, image, source, credit, key))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        logging.exception('Al Baraka laundry and soap manifest validation failed')
        return
    db.execute('SAVEPOINT baraka_laundry_soap')
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS baraka_laundry_soap_catalog_sources (
            product_id INTEGER PRIMARY KEY REFERENCES products(id),
            source_url TEXT NOT NULL,
            image_url TEXT NOT NULL,
            recorded_at TEXT NOT NULL)""")
        existing = {}
        for p in db.execute('SELECT id,name,image FROM products WHERE merchant_id=? AND deleted=0', (shop['id'],)):
            existing.setdefault(_key(p['name']), []).append(p)
        counts = {}
        added = filled = skipped = 0
        for name, section, image, source, credit, key in checked:
            matches = existing.get(key, [])
            if len(matches) > 1:
                skipped += 1
                continue
            if len(matches) == 1:
                old = matches[0]
                current = str(old['image'] or '').strip()
                if current and not current.startswith('/product-illustration/'):
                    skipped += 1
                    continue
                db.execute('UPDATE products SET image=?,image_credit=? WHERE id=? AND merchant_id=? AND deleted=0',
                           (image, credit, old['id'], shop['id']))
                pid = old['id']
                filled += 1
            else:
                pid = db.execute("""INSERT INTO products(
                    name,category,store_section,price,stock,active,price_pending,
                    merchant_id,image,image_credit,catalog_preview,sale_step_grams,min_weight_grams
                ) VALUES (?,?,?,0,0,0,1,?,?,?,0,0,0)""",
                (name, shop['category'], section, shop['id'], image, credit)).lastrowid
                existing.setdefault(key, []).append({'id':pid,'name':name,'image':image})
                added += 1
                counts[section] = counts.get(section, 0) + 1
            db.execute('INSERT OR REPLACE INTO baraka_laundry_soap_catalog_sources VALUES (?,?,?,?)',
                       (pid, source, image, now()))
        db.execute('INSERT INTO catalog_imports(key,imported_at) VALUES(?,?)', (IMPORT_KEY, now()))
        db.execute('RELEASE SAVEPOINT baraka_laundry_soap')
        logging.warning(
            'Al Baraka laundry and soap catalogue: added %s hidden drafts, filled %s missing photos, skipped %s existing; sections=%s shop=%s',
            added, filled, skipped, counts, shop['id'])
    except (sqlite3.Error, ValueError, TypeError):
        db.execute('ROLLBACK TO SAVEPOINT baraka_laundry_soap')
        db.execute('RELEASE SAVEPOINT baraka_laundry_soap')
        logging.exception('Al Baraka laundry and soap import rolled back')
, image.split('?', 1)[0]):
                        raise ValueError('Carrefour photo / product mismatch: ' + name)
            checked.append((name, section, image, source, credit, key))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        logging.exception('Al Baraka laundry and soap manifest validation failed')
        return
    db.execute('SAVEPOINT baraka_laundry_soap')
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS baraka_laundry_soap_catalog_sources (
            product_id INTEGER PRIMARY KEY REFERENCES products(id),
            source_url TEXT NOT NULL,
            image_url TEXT NOT NULL,
            recorded_at TEXT NOT NULL)""")
        existing = {}
        for p in db.execute('SELECT id,name,image FROM products WHERE merchant_id=? AND deleted=0', (shop['id'],)):
            existing.setdefault(_key(p['name']), []).append(p)
        counts = {}
        added = filled = skipped = 0
        for name, section, image, source, credit, key in checked:
            matches = existing.get(key, [])
            if len(matches) > 1:
                skipped += 1
                continue
            if len(matches) == 1:
                old = matches[0]
                current = str(old['image'] or '').strip()
                if current and not current.startswith('/product-illustration/'):
                    skipped += 1
                    continue
                db.execute('UPDATE products SET image=?,image_credit=? WHERE id=? AND merchant_id=? AND deleted=0',
                           (image, credit, old['id'], shop['id']))
                pid = old['id']
                filled += 1
            else:
                pid = db.execute("""INSERT INTO products(
                    name,category,store_section,price,stock,active,price_pending,
                    merchant_id,image,image_credit,catalog_preview,sale_step_grams,min_weight_grams
                ) VALUES (?,?,?,0,0,0,1,?,?,?,0,0,0)""",
                (name, shop['category'], section, shop['id'], image, credit)).lastrowid
                existing.setdefault(key, []).append({'id':pid,'name':name,'image':image})
                added += 1
                counts[section] = counts.get(section, 0) + 1
            db.execute('INSERT OR REPLACE INTO baraka_laundry_soap_catalog_sources VALUES (?,?,?,?)',
                       (pid, source, image, now()))
        db.execute('INSERT INTO catalog_imports(key,imported_at) VALUES(?,?)', (IMPORT_KEY, now()))
        db.execute('RELEASE SAVEPOINT baraka_laundry_soap')
        logging.warning(
            'Al Baraka laundry and soap catalogue: added %s hidden drafts, filled %s missing photos, skipped %s existing; sections=%s shop=%s',
            added, filled, skipped, counts, shop['id'])
    except (sqlite3.Error, ValueError, TypeError):
        db.execute('ROLLBACK TO SAVEPOINT baraka_laundry_soap')
        db.execute('RELEASE SAVEPOINT baraka_laundry_soap')
        logging.exception('Al Baraka laundry and soap import rolled back')
