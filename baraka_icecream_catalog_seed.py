"""One-off, idempotent Friday, Gersey and Kimo Cono ice cream photo catalog for Al Baraka grocery store.

Only inserts unpublished, zero-stock, unpriced products or fills genuinely missing
photos on exactly matching existing names. Never changes an existing selling
price, inventory balance, visibility, or a merchant-supplied photograph.
"""
import json
import logging
import re
import sqlite3
import unicodedata
from pathlib import Path

_IMPORT_KEY = 'al-baraka-friday-gersey-kimo-cono-icecream-20261231-v2'
_TARGET_WORD = 'البركه'
_KNOWN_SECTIONS = {'الآيس كريم'}


def _name_key(value):
    value = unicodedata.normalize('NFKC', str(value or '')).casefold()
    value = value.translate(str.maketrans({'أ':'ا','إ':'ا','آ':'ا','ى':'ي','ة':'ه','ـ':''}))
    value = re.sub(r'[\u064b-\u065f\u0670]', '', value)
    return ' '.join(re.sub(r'[^a-z0-9\u0621-\u064a]+', ' ', value).split())

def _canonical_key(value):
    normalized = _name_key(value).replace('فراي داي','فرايداي')
    normalized = normalized.replace('ايسكريم', 'ايس كريم')
    return ' '.join(sorted(
        word for word in normalized.split()
        if word not in {'ايس','كريم','نباتي','الدهن','طعم'}
    ))



def seed_baraka_icecream(db, root, now):
    manifest_path = Path(root) / 'baraka-friday-jersey-icecream-catalog.json'
    if not manifest_path.is_file():
        return
    if db.execute('SELECT 1 FROM catalog_imports WHERE key=?', (_IMPORT_KEY,)).fetchone():
        return

    shops = []
    for row in db.execute("SELECT id,name,category FROM merchants WHERE deleted=0"):
        name, category = _name_key(row['name']), _name_key(row['category'])
        if _TARGET_WORD in name.split() and ('سوبر' in category or 'بقال' in category):
            shops.append(row)
    if len(shops) > 1:
        shops = [shop for shop in shops if _name_key(shop['name']) == _TARGET_WORD]
    if len(shops) != 1:
        logging.warning('Baraka ice cream import skipped: expected one matching supermarket, found %s', len(shops))
        return
    shop = shops[0]

    try:
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        products = manifest['products']
        if not isinstance(products, list) or not 1 <= len(products) <= 250:
            raise ValueError('Invalid product catalog size')
        checked, seen = [], set()
        for item in products:
            if not isinstance(item, dict):
                raise ValueError('Invalid catalog row')
            name, image, source, section = (item.get(k) for k in ('name','image','source','store_section'))
            brand = item.get('brand')
            key = _canonical_key(name)
            if (not isinstance(name, str) or not 1 <= len(name) <= 160 or key in seen
                or not isinstance(image, str) or not (
                    image.startswith('https://alkhan-mart.com/images/thumbs/') or
                    image.startswith('https://icefoodeg.com/wp-content/uploads/') or
                    image.startswith('https://talabat.dhmedia.io/image/product-information-management/') or
                    image.startswith('https://metro-website-images.s3.eu-west-1.amazonaws.com/products/') or
                    image.startswith('https://cdn.mafrservices.com/sys-master-root/') or
                    image.startswith('https://img.ananinja.com/media/bra-public-files/services-admin/files/'))
                or not isinstance(source, str) or not (
                    source.startswith('https://alkhan-mart.com/') or
                    source.startswith('https://icefoodeg.com/product/') or
                    source.startswith('https://www.talabat.com/') or
                    source.startswith('https://www.metro-markets.com/ar/product/') or
                    source.startswith('https://www.carrefouregypt.com/mafegy/ar/cones/') or
                    source.startswith('https://ananinja.com/sa/en/product/'))
                or section not in _KNOWN_SECTIONS
                or brand not in ('فرايداي','جيرسي','كيمو كونو')
                or (brand == 'جيرسي') != image.startswith('https://icefoodeg.com/')
                or (brand == 'فرايداي') != image.startswith('https://alkhan-mart.com/')
                or (brand == 'كيمو كونو') != (('كيمو' in _name_key(name)) and ('كونو' in _name_key(name)))
                or not (re.search(r'\.(?:jpg|jpeg|png|webp|jfif)$', image, re.IGNORECASE)
                        or image.startswith('https://img.ananinja.com/media/bra-public-files/services-admin/files/'))):):
                raise ValueError('Invalid or repeated catalog product')
            checked.append((name,image,source,section,key))
            seen.add(key)
    except (OSError, TypeError, KeyError, ValueError, json.JSONDecodeError):
        logging.exception('Baraka ice cream product photo catalog validation failed')
        return

    db.execute('SAVEPOINT seed_baraka_icecream')
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS baraka_icecream_catalog_sources (
            product_id INTEGER PRIMARY KEY REFERENCES products(id),
            source_url TEXT NOT NULL,
            image_url TEXT NOT NULL,
            recorded_at TEXT NOT NULL
        )""")
        existing = {}
        existing_images = set()
        for product in db.execute(
            'SELECT id,name,image FROM products WHERE merchant_id=? AND deleted=0',
            (shop['id'],)
        ):
            existing.setdefault(_canonical_key(product['name']), []).append(product)
            if product['image']:
                existing_images.add(product['image'])

        added = photos = duplicates = 0
        for name,image,source,section,key in checked:
            credit = ('Ice Food Egypt' if image.startswith('https://icefoodeg.com/') else
                      'Alkhan Mart' if image.startswith('https://alkhan-mart.com/') else
                      'Talabat' if image.startswith('https://talabat.dhmedia.io/') else
                      'Metro Markets' if image.startswith('https://metro-website-images.') else
                      'Carrefour Egypt' if image.startswith('https://cdn.mafrservices.com/') else 'Ninja')
            matches = existing.get(key, [])
            if len(matches) > 1:
                duplicates += 1
                continue
            if len(matches) == 1:
                product = matches[0]
                prior = product['image'] or ''
                if prior and not prior.startswith('/product-illustration/'):
                    duplicates += 1
                    continue
                db.execute(
                    "UPDATE products SET image=?,image_credit=? WHERE id=? AND merchant_id=? AND deleted=0",
                    (image,credit,product['id'],shop['id'])
                )
                pid = product['id']
                photos += 1
            else:
                if image in existing_images:
                    duplicates += 1
                    continue
                pid = db.execute("""INSERT INTO products(
                    name,category,store_section,price,stock,active,price_pending,
                    merchant_id,image,image_credit,catalog_preview
                ) VALUES(?,?,?,0,0,0,1,?,?,?,0)""",
                (name,shop['category'],section,shop['id'],image,credit)).lastrowid
                added += 1
                existing[key] = [{'id':pid,'name':name,'image':image}]
            existing_images.add(image)
            db.execute(
                'INSERT OR REPLACE INTO baraka_icecream_catalog_sources VALUES (?,?,?,?)',
                (pid,source,image,now())
            )
        db.execute('INSERT INTO catalog_imports(key,imported_at) VALUES (?,?)', (_IMPORT_KEY,now()))
        db.execute('RELEASE SAVEPOINT seed_baraka_icecream')
        logging.warning(
            'Baraka Friday/Gersey/Kimo Cono ice cream catalog applied to shop %s (%s): added %s hidden drafts, added %s missing photos, skipped %s existing',
            shop['name'],shop['id'],added,photos,duplicates
        )
    except (sqlite3.Error, ValueError, TypeError):
        db.execute('ROLLBACK TO SAVEPOINT seed_baraka_icecream')
        db.execute('RELEASE SAVEPOINT seed_baraka_icecream')
        logging.exception('Baraka ice cream catalog transaction rolled back; application can continue')
