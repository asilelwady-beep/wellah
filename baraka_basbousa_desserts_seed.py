"""Safe, deduplicating Al Baraka basbousa, kunafa and desserts import."""
import json
import logging
import re
import sqlite3
import unicodedata
from pathlib import Path

IMPORT_KEY = 'baraka-basbousa-desserts-20261231-v1'
SECTIONS = {'خلطات البسبوسة', 'سميد ومستلزمات البسبوسة', 'أم علي والمهلبية',
            'خلطات الحلويات الشرقية', 'خلطات الكيك', 'الكنافة والجلاش'}
IMAGE_PREFIXES = (
    'https://cstore-egy.com/media/catalog/product/',
    'https://www.osmanmarket.com/us/136/pidwebp600/',
    'https://ik.imagekit.io/tijarahub/images/',
    'https://cdnprod.mafretailproxy.com/sys-master-root/',
    'https://cdn.mafrservices.com/sys-master-root/',
    'https://talabat.dhmedia.io/image/product-information-management/',
    'https://mcprod.spinneys-egypt.com/media/catalog/product/',
    'https://elforatfood.com/_next/image?',
    'https://market.hypermousa.com/',
    'https://halalo.co.uk/images/',
    'https://metro-website-images.s3.eu-west-1.amazonaws.com/products/',
)
SOURCE_PREFIXES = (
    'https://cstore-egy.com/',
    'https://www.osmanmarket.com/p/',
    'https://tijarahub.com/',
    'https://supermarket.kanbkam.com/',
    'https://www.carrefouregypt.com/mafegy/',
    'https://www.talabat.com/egypt/',
    'https://spinneys-egypt.com/',
    'https://elforatfood.com/',
    'https://market.hypermousa.com/',
    'https://halalo.co.uk/',
    'https://www.metro-markets.com/',
)

def _key(s):
    s = unicodedata.normalize('NFKC', str(s or '')).casefold()
    s = s.translate(str.maketrans({'أ':'ا','إ':'ا','آ':'ا','ى':'ي','ة':'ه','ـ':''}))
    s = re.sub(r'[\u064b-\u065f\u0670]', '', s)
    return ' '.join(sorted(re.sub(r'[^a-z0-9\u0621-\u064a]+', ' ', s).split()))

def seed_baraka_basbousa_desserts(db, root, now):
    path = Path(root) / 'baraka-basbousa-desserts-catalog.json'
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
        logging.warning('Al Baraka desserts import skipped; matching shops=%s', len(shops))
        return
    shop = shops[0]
    try:
        doc = json.loads(path.read_text(encoding='utf-8'))
        if doc.get('import_key') != IMPORT_KEY:
            raise ValueError('Mismatched import version')
        entries = doc['products']
        if not isinstance(entries, list) or not 1 <= len(entries) <= 80:
            raise ValueError('Invalid dessert catalog size')
        seen = set()
        checked = []
        for item in entries:
            name, section, image, source, credit = (item.get(k) for k in (
                'name', 'section', 'image', 'source', 'credit'))
            if not isinstance(name, str) or not 5 <= len(name) <= 160 or section not in SECTIONS:
                raise ValueError('Bad dessert title or section')
            if not isinstance(image, str) or not image.startswith(IMAGE_PREFIXES):
                raise ValueError('Unverified photo host for ' + name)
            if not isinstance(source, str) or not source.startswith(SOURCE_PREFIXES):
                raise ValueError('Unverified retailer source for ' + name)
            if not isinstance(credit, str) or not credit:
                raise ValueError('Missing image credit')
            key = _key(name)
            if not key or key in seen:
                raise ValueError('Duplicate dessert in manifest: ' + name)
            seen.add(key)
            if source.startswith('https://www.osmanmarket.com/p/'):
                sku = source.rstrip('/').rsplit('/', 1)[-1]
                if not sku.isdigit() or ('/pidwebp600/' + sku + '/') not in image:
                    raise ValueError('Osman photo / product mismatch: ' + name)
            if source.startswith('https://www.carrefouregypt.com/mafegy/'):
                sku = source.split('/p/')[-1].split('?')[0]
                if (sku.isdigit() and image.startswith('https://cdn.mafrservices.com/')
                        and not image.split('?')[0].endswith('/' + sku + '_main.jpg')):
                    raise ValueError('Carrefour photo / product mismatch: ' + name)
            checked.append((name, section, image, source, credit, key))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        logging.exception('Al Baraka desserts manifest validation failed')
        return
    db.execute('SAVEPOINT baraka_desserts')
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS baraka_dessert_catalog_sources (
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
            db.execute('INSERT OR REPLACE INTO baraka_dessert_catalog_sources VALUES (?,?,?,?)',
                       (pid, source, image, now()))
        db.execute('INSERT INTO catalog_imports(key,imported_at) VALUES(?,?)', (IMPORT_KEY, now()))
        db.execute('RELEASE SAVEPOINT baraka_desserts')
        logging.warning(
            'Al Baraka desserts catalogue: added %s hidden drafts, filled %s missing photos, skipped %s existing; sections=%s shop=%s',
            added, filled, skipped, counts, shop['id'])
    except (sqlite3.Error, ValueError, TypeError):
        db.execute('ROLLBACK TO SAVEPOINT baraka_desserts')
        db.execute('RELEASE SAVEPOINT baraka_desserts')
        logging.exception('Al Baraka desserts import rolled back')
