"""Source-matched Dreem, baking powder and vanilla catalogue: non-destructive Al Baraka import."""
import json
import logging
import re
import sqlite3
import unicodedata
from pathlib import Path

IMPORT_KEY = 'baraka-dreem-baking-20261231-v2'
SECTIONS = {'البيكنج بودر والفانيليا','مستلزمات الحلويات','الكريم شانتيه',
            'الجيلي والكريم كراميل','خلطات الكيك','بودر الآيس كريم'}
IMAGE_PREFIXES = ('https://www.osmanmarket.com/us/136/pidwebp600/',
                  'https://mcprod.spinneys-egypt.com/media/catalog/product/',
                  'https://cdn.mafrservices.com/sys-master-root/',
                  'https://cdnprod.mafretailproxy.com/sys-master-root/',
                  'https://talabat.dhmedia.io/image/',
                  'https://images.deliveryhero.io/image/',
                  'https://egifood.com/wp-content/uploads/')
SOURCE_PREFIXES = ('https://www.osmanmarket.com/p/',
                   'https://spinneys-egypt.com/ar/product/',
                   'https://www.carrefouregypt.com/mafegy/',
                   'https://www.talabat.com/ar/egypt/',
                   'https://www.talabat.com/egypt/',
                   'https://egifood.com/shop/')

def _name_key(value):
    value = unicodedata.normalize('NFKC', str(value or '')).casefold()
    value = value.translate(str.maketrans({
        'أ':'ا','إ':'ا','آ':'ا','ى':'ي','ة':'ه','ـ':'',
        '٠':'0','١':'1','٢':'2','٣':'3','٤':'4','٥':'5','٦':'6',
        '٧':'7','٨':'8','٩':'9',
    }))
    value = re.sub(r'[\u064b-\u065f\u0670]', '', value)
    return ' '.join(sorted(re.sub(r'[^a-z0-9\u0621-\u064a]+', ' ', value).split()))

def seed_baraka_dreem_baking(db, root, now):
    path = Path(root) / 'baraka-dreem-baking-catalog.json'
    if not path.is_file():
        return
    if db.execute('SELECT 1 FROM catalog_imports WHERE key=?', (IMPORT_KEY,)).fetchone():
        return
    shops = [s for s in db.execute(
        'SELECT id,name,category FROM merchants WHERE deleted=0')
        if 'البركه' in _name_key(s['name']).split() and
        ('سوبر' in s['category'] or 'بقال' in s['category'])]
    if len(shops) > 1:
        shops = [s for s in shops if _name_key(s['name']) == 'البركه']
    if len(shops) != 1:
        logging.warning('Dreem catalogue import skipped; Al Baraka shop count=%s', len(shops))
        return
    try:
        manifest = json.loads(path.read_text(encoding='utf-8'))
        if manifest.get('import_key') != IMPORT_KEY:
            raise ValueError('Mismatched catalog version')
        entries = manifest['products']
        if not isinstance(entries, list) or not 1 <= len(entries) <= 100:
            raise ValueError('Bad product count')
        verified = []
        names = set()
        for entry in entries:
            name, section, image, source, credit = (
                entry.get(k) for k in ('name','section','image','source','credit'))
            if not isinstance(name, str) or not 5 <= len(name) <= 145 or section not in SECTIONS:
                raise ValueError('Invalid product identity')
            if not isinstance(image, str) or not image.startswith(IMAGE_PREFIXES):
                raise ValueError('Invalid photo source ' + name)
            if not isinstance(source, str) or not source.startswith(SOURCE_PREFIXES):
                raise ValueError('Invalid retail source ' + name)
            if not isinstance(credit, str) or not credit:
                raise ValueError('Invalid photo credit')
            key = _name_key(name)
            if not key or key in names:
                raise ValueError('Duplicate product ' + name)
            names.add(key)
            if source.startswith('https://www.osmanmarket.com/p/'):
                product_id = source.rsplit('/', 1)[-1]
                if not product_id.isdigit() or ('/pidwebp600/' + product_id + '/') not in image:
                    raise ValueError('Photo page mismatch ' + name)
            elif source.startswith('https://spinneys-egypt.com/ar/product/'):
                if not image.startswith('https://mcprod.spinneys-egypt.com/'):
                    raise ValueError('Spinneys image mismatch ' + name)
            verified.append((name, section, image, source, credit, key))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        logging.exception('Dreem catalogue validation failed')
        return

    db.execute('SAVEPOINT baraka_dreem_baking')
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS baraka_dreem_catalog_sources(
            product_id INTEGER PRIMARY KEY REFERENCES products(id),
            source_url TEXT NOT NULL,
            image_url TEXT NOT NULL,
            recorded_at TEXT NOT NULL)""")
        shop = shops[0]
        existing = {}
        for product in db.execute(
                'SELECT id,name,image FROM products WHERE merchant_id=? AND deleted=0',
                (shop['id'],)):
            existing.setdefault(_name_key(product['name']), []).append(product)
        added = filled = skipped = 0
        counts = {}
        for name, section, image, source, credit, key in verified:
            matches = existing.get(key, [])
            if len(matches) > 1:
                skipped += 1
                continue
            if len(matches) == 1:
                old = matches[0]
                photo = (old['image'] or '').strip()
                if photo and not photo.startswith('/product-illustration/'):
                    skipped += 1
                    continue
                db.execute(
                    'UPDATE products SET image=?, image_credit=? WHERE id=? AND merchant_id=? AND deleted=0',
                    (image, credit, old['id'], shop['id']))
                pid = old['id']
                filled += 1
            else:
                pid = db.execute("""INSERT INTO products(
                    name,category,store_section,price,stock,active,price_pending,
                    merchant_id,image,image_credit,catalog_preview,
                    sale_step_grams,min_weight_grams
                ) VALUES (?,?,?,0,0,0,1,?,?,?,0,0,0)""",
                (name, shop['category'], section, shop['id'], image, credit)).lastrowid
                existing.setdefault(key, []).append({'id':pid,'name':name,'image':image})
                added += 1
                counts[section] = counts.get(section, 0) + 1
            db.execute('INSERT OR REPLACE INTO baraka_dreem_catalog_sources VALUES (?,?,?,?)',
                       (pid, source, image, now()))
        db.execute('INSERT INTO catalog_imports(key,imported_at) VALUES(?,?)',
                   (IMPORT_KEY, now()))
        db.execute('RELEASE SAVEPOINT baraka_dreem_baking')
        logging.warning(
            'Al Baraka Dreem baking catalogue: added %s hidden product drafts, filled %s missing images, skipped %s existing; section counts=%s shop=%s',
            added, filled, skipped, counts, shop['id'])
    except (sqlite3.Error, TypeError, ValueError):
        db.execute('ROLLBACK TO SAVEPOINT baraka_dreem_baking')
        db.execute('RELEASE SAVEPOINT baraka_dreem_baking')
        logging.exception('Dreem catalogue rolled back; existing data unchanged')
