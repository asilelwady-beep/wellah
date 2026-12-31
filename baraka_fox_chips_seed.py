"""Non-destructive Fox chips photo catalog import for the uniquely named Al Baraka supermarket.

Never changes existing merchant prices, stock, availability or confirmed photos.
New products are only hidden drafts until the merchant verifies price and quantity.
"""
import json
import logging
import re
import sqlite3
import unicodedata
from pathlib import Path

IMPORT_KEY = 'baraka-sourced-fox-chips-20261231-v1'
SECTION = 'فوكس'

def _key(value):
    value = unicodedata.normalize('NFKC', str(value or '')).casefold()
    value = value.translate(str.maketrans({'أ':'ا','إ':'ا','آ':'ا','ى':'ي','ة':'ه','ـ':''}))
    value = re.sub(r'[\u064b-\u065f\u0670]', '', value)
    value = re.sub(r'(?<![a-z])fox(?![a-z])','فوكس',value)
    return ' '.join(re.sub(r'[^a-z0-9\u0621-\u064a]+',' ',value).split())

def _product_key(value):
    name = _key(value).replace('الشطه','شطه').replace('الليمون','ليمون')
    name = name.replace('الطماطم','طماطم').replace('الملح','ملح')
    words = [word for word in name.split() if word not in {
        'شيبسي','شيبس','بطاطس','رقائق','رقايق','نكهه','نكهة',
        'بطعم','بنكهه','بنكهة','طعم','عبوة','جرام','جم','ج'}]
    return ' '.join(sorted(words))

def seed_baraka_fox_chips(db, root, now):
    source_file = Path(root) / 'baraka-fox-chips-catalog.json'
    if not source_file.is_file():
        return
    if db.execute('SELECT 1 FROM catalog_imports WHERE key=?',(IMPORT_KEY,)).fetchone():
        return
    shops = []
    for shop in db.execute('SELECT id,name,category FROM merchants WHERE deleted=0'):
        name, category = _key(shop['name']), _key(shop['category'])
        if 'البركه' in name.split() and ('سوبر' in category or 'بقال' in category):
            shops.append(shop)
    if len(shops)>1:
        shops = [shop for shop in shops if _key(shop['name'])=='البركه']
    if len(shops)!=1:
        logging.warning('Baraka Fox chips importer skipped: expected exactly one Al Baraka supermarket, found %s',len(shops))
        return
    shop=shops[0]
    try:
        products=json.loads(source_file.read_text(encoding='utf-8'))['products']
        if not isinstance(products,list) or not 1<=len(products)<=200:
            raise ValueError('Invalid Fox catalog size')
        seen_names=set()
        seen_images=set()
        seen_skus=set()
        checked=[]
        for item in products:
            if not isinstance(item,dict):
                raise ValueError('Invalid catalog item')
            name,image,source,section = (item.get(k) for k in ('name','image','source','section'))
            key=_product_key(name)
            sku=str(item.get('product_id') or '')
            is_carrefour = bool(isinstance(image,str) and image.startswith('https://cdn.mafrservices.com/'))
            is_alkhan = bool(isinstance(image,str) and image.startswith('https://alkhan-mart.com/images/thumbs/'))
            if (not isinstance(name,str) or not 3<=len(name)<=160
                or not isinstance(image,str) or not isinstance(source,str)
                or not key or 'فوكس' not in key.split()
                or section!=SECTION or item.get('brand')!='فوكس'
                or key in seen_names or image in seen_images
                or (not is_carrefour and not is_alkhan)
                or (is_carrefour and not (
                    sku.isdigit() and 3<=len(sku)<=8
                    and sku not in seen_skus
                    and image.split('?')[0].endswith('/'+sku+'_main.jpg')
                    and source.startswith('https://www.carrefouregypt.com/mafegy/')
                    and source.endswith('/p/'+sku)))
                or (is_alkhan and not (
                    source.startswith('https://alkhan-mart.com/')
                    and re.search(r'\.(?:jpeg|jpg|png|webp)$',image,re.I)))):
                raise ValueError('Invalid or duplicated Fox product: '+str(name))
            seen_names.add(key)
            seen_images.add(image)
            if sku:seen_skus.add(sku)
            checked.append((name,image,source,key,'Carrefour Egypt' if is_carrefour else 'Alkhan Mart'))
    except (OSError,KeyError,ValueError,TypeError):
        logging.exception('Baraka Fox chips catalog validation failed')
        return

    db.execute('SAVEPOINT seed_baraka_fox_chips')
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS baraka_fox_chip_catalog_sources(
           product_id INTEGER PRIMARY KEY REFERENCES products(id),
           source_url TEXT NOT NULL,
           image_url TEXT NOT NULL,
           recorded_at TEXT NOT NULL)""")
        existing={}
        existing_images=set()
        for row in db.execute(
            'SELECT id,name,image FROM products WHERE merchant_id=? AND deleted=0',
            (shop['id'],)
        ):
            existing.setdefault(_product_key(row['name']),[]).append(row)
            if row['image']:existing_images.add(row['image'])
        added=photos=skipped=0
        for name,image,source,key,credit in checked:
            matches=existing.get(key,[])
            if len(matches)>1:
                skipped+=1
                continue
            if len(matches)==1:
                original=matches[0]
                prior=original['image'] or ''
                if prior and not prior.startswith('/product-illustration/'):
                    skipped+=1
                    continue
                if image in existing_images:
                    skipped+=1
                    continue
                db.execute("""UPDATE products SET image=?,image_credit=?
                    WHERE id=? AND merchant_id=? AND deleted=0""",
                    (image,credit,original['id'],shop['id']))
                pid=original['id']
                photos+=1
            else:
                if image in existing_images:
                    skipped+=1
                    continue
                pid=db.execute("""INSERT INTO products(
                    name,category,store_section,price,stock,active,price_pending,
                    merchant_id,image,image_credit,catalog_preview
                ) VALUES(?,?,?,0,0,0,1,?,?,?,0)""",
                (name,shop['category'],SECTION,shop['id'],image,credit)).lastrowid
                added+=1
                existing.setdefault(key,[]).append({'id':pid,'name':name,'image':image})
            existing_images.add(image)
            db.execute('INSERT OR REPLACE INTO baraka_fox_chip_catalog_sources VALUES(?,?,?,?)',
                        (pid,source,image,now()))
        db.execute('INSERT INTO catalog_imports(key,imported_at) VALUES(?,?)',(IMPORT_KEY,now()))
        db.execute('RELEASE SAVEPOINT seed_baraka_fox_chips')
        logging.warning(
            'Baraka Fox chips catalog applied to shop %s (%s): added %s hidden drafts, added %s missing photos, skipped %s existing',
            shop['name'],shop['id'],added,photos,skipped)
    except (sqlite3.Error,TypeError,ValueError):
        db.execute('ROLLBACK TO SAVEPOINT seed_baraka_fox_chips')
        db.execute('RELEASE SAVEPOINT seed_baraka_fox_chips')
        logging.exception('Baraka Fox chips import rolled back; application continues normally')
