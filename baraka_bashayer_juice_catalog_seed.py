"""Idempotent Bashayer juice photo catalog for Al Baraka's supermarket only.

Product photos are referenced by exact Carrefour product ID. New items are
unpublished, unpriced and zero-stock. Existing prices and quantities never change.
"""
import json
import logging
import re
import sqlite3
import unicodedata
from pathlib import Path

IMPORT_KEY = 'al-baraka-bashayer-juice-20261231-v1'
SECTION = 'العصائر'


def normalize_name(value):
    value = unicodedata.normalize('NFKC', str(value or '')).casefold()
    value = value.translate(str.maketrans({'أ':'ا','إ':'ا','آ':'ا','ى':'ي','ة':'ه','ـ':''}))
    value = re.sub(r'[\u064b-\u065f\u0670]', '', value)
    return ' '.join(re.sub(r'[^a-z0-9\u0621-\u064a]+', ' ', value).split())


def equivalent_name(value):
    value = normalize_name(re.sub(r'\b1\s*(?:لتر|ليتر)\b', '1000 مل', str(value or '').translate(str.maketrans('٠١٢٣٤٥٦٧٨٩','0123456789')))).replace('بشائر','بشاير')
    # Old imports frequently include generic category words that the new
    # sourced names omit. Keep flavor, packaging and volume distinctions.
    ignore = {'مشروب','مشروبات','الطاقه','طاقه','اصلي','الاصلي',
              'مل','مللي','عبوه','منتج','المنتج','عصير','عصائر','نكتار','فاكهه','فاكهة'}
    return ' '.join(sorted(w for w in value.split() if w not in ignore))


def seed_baraka_bashayer_juice(db, root, now):
    source_file = Path(root) / 'baraka-bashayer-juice-catalog.json'
    if not source_file.is_file():
        return
    if db.execute('SELECT 1 FROM catalog_imports WHERE key=?',(IMPORT_KEY,)).fetchone():
        return

    shops = []
    for row in db.execute('SELECT id,name,category FROM merchants WHERE deleted=0'):
        name, category = normalize_name(row['name']), normalize_name(row['category'])
        if 'البركه' in name.split() and ('سوبر' in category or 'بقال' in category):
            shops.append(row)
    if len(shops)>1:
        shops=[row for row in shops if normalize_name(row['name'])=='البركه']
    if len(shops)!=1:
        logging.warning('Al Baraka Bashayer juice import skipped: expected one shop, found %d',len(shops))
        return
    shop = shops[0]

    try:
        manifest = json.loads(source_file.read_text(encoding='utf-8'))
        products = manifest['products']
        if not isinstance(products,list) or not 1<=len(products)<=200:
            raise ValueError('Invalid product count')
        checked,seen_ids,seen_names=set(),set(),set()
        prepared=[]
        for item in products:
            if not isinstance(item,dict):
                raise ValueError('Invalid item')
            name,image,source,section,sku = [item.get(k) for k in
                ('name','image','source','section','product_id')]
            sku=str(sku or '')
            key=normalize_name(name)
            if (not isinstance(name,str) or not 1<=len(name)<=160 or not key
                or key in seen_names or sku in seen_ids
                or not re.fullmatch(r'[0-9]{3,8}',sku)
                or not isinstance(image,str)
                or not image.startswith('https://cdn.mafrservices.com/')
                or not re.search(r'/'+sku+r'_main[.]jpg$',image)
                or not isinstance(source,str)
                or not source.startswith('https://www.carrefouregypt.com/mafegy/')
                or not source.endswith('/p/'+sku)
                or section!=SECTION
                or 'بشاير' not in key
                or item.get('size_ml') not in (200,1000)):
                raise ValueError('Product invalid or repeated: '+str(name))
            seen_ids.add(sku)
            seen_names.add(key)
            prepared.append((name,image,source,key))
    except (OSError, ValueError, TypeError, KeyError):
        logging.exception('Al Baraka Bashayer juice photo catalog validation failed')
        return

    db.execute('SAVEPOINT baraka_bashayer_juice')
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS baraka_bashayer_juice_sources(
            product_id INTEGER PRIMARY KEY REFERENCES products(id),
            source_url TEXT NOT NULL,
            image_url TEXT NOT NULL,
            recorded_at TEXT NOT NULL)""")
        existing = {}
        existing_photos=set()
        for product in db.execute(
            'SELECT id,name,image FROM products WHERE merchant_id=? AND deleted=0',(shop['id'],)
        ):
            existing.setdefault(equivalent_name(product['name']),[]).append(product)
            if product['image']:
                existing_photos.add(product['image'])

        added=photos=skipped=0
        for name,image,source,key in prepared:
            matches=existing.get(equivalent_name(name),[])
            if len(matches)>1:
                skipped+=1
                continue
            if len(matches)==1:
                product=matches[0]
                prior=product['image'] or ''
                if prior and not prior.startswith('/product-illustration/'):
                    skipped+=1
                    continue
                db.execute(
                    "UPDATE products SET image=?,image_credit='Carrefour Egypt' WHERE id=? AND merchant_id=? AND deleted=0",
                    (image,product['id'],shop['id'])
                )
                pid=product['id']
                photos+=1
            else:
                # Also avoid reusing a photo for another differently named draft.
                if image in existing_photos:
                    skipped+=1
                    continue
                pid=db.execute("""INSERT INTO products(
                    name,category,store_section,price,stock,active,price_pending,
                    merchant_id,image,image_credit,catalog_preview
                ) VALUES(?,?,?,0,0,0,1,?,?,'Carrefour Egypt',0)""",
                    (name,shop['category'],SECTION,shop['id'],image)).lastrowid
                added+=1
                existing.setdefault(equivalent_name(name),[]).append({'id':pid,'image':image})
            existing_photos.add(image)
            db.execute('INSERT OR REPLACE INTO baraka_bashayer_juice_sources VALUES(?,?,?,?)',
                (pid,source,image,now()))
        db.execute('INSERT INTO catalog_imports(key,imported_at) VALUES(?,?)',(IMPORT_KEY,now()))
        db.execute('RELEASE SAVEPOINT baraka_bashayer_juice')
        logging.warning('Baraka Bashayer juice catalog applied to shop %s (%s): added %s hidden drafts, added %s missing photos, skipped %s existing',
                        shop['name'],shop['id'],added,photos,skipped)
    except (sqlite3.Error, ValueError, TypeError):
        db.execute('ROLLBACK TO SAVEPOINT baraka_bashayer_juice')
        db.execute('RELEASE SAVEPOINT baraka_bashayer_juice')
        logging.exception('Baraka Bashayer juice import rolled back; app continues normally')
