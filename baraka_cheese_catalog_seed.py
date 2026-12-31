"""Source-checked Al Baraka cheese catalog: only hidden unpriced new drafts.

Shop is resolved by exact Arabic name, category guard. Existing prices, quantities,
publication status and merchant photographs are never overwritten.
"""
import json
import logging
import re
import sqlite3
import unicodedata
from pathlib import Path

IMPORT_KEY = 'baraka-cheese-brands-photos-20261231-v1'
SECTION = 'الجبن'
ALLOWED_IMAGE = (
    'https://cdn.mafrservices.com/',
    'https://bucket.tawfeery.com/products/',
    'https://market.hypermousa.com/',
    'https://talabat.dhmedia.io/image/product-information-management/',
    'https://cdn.vatrin.app/',
    'https://media.altreeq.com/img/',
    'https://cdnprod.mafretailproxy.com/',
    'https://alkhan-mart.com/images/thumbs/',
    'https://alwarraqegypt.com/assets/img/products/',
)
ALLOWED_SOURCE = (
    'https://www.carrefouregypt.com/mafegy/',
    'https://www.talabat.com/ar/egypt/',
    'https://www.spinneys-egypt.com/ar/',
    'https://alkhan-mart.com/',
    'https://alwarraqegypt.com/ar/',
)

def name_key(value):
    value = unicodedata.normalize('NFKC', str(value or '')).casefold()
    value = value.translate(str.maketrans({
        'أ':'ا','إ':'ا','آ':'ا','ى':'ي','ة':'ه','ـ':'',
        '٠':'0','١':'1','٢':'2','٣':'3','٤':'4',
        '٥':'5','٦':'6','٧':'7','٨':'8','٩':'9'}))
    value = re.sub(r'[\u064b-\u065f\u0670]', '', value)
    value = re.sub(r'\b(?:جرا?م|جم)\b', 'جم', value)
    value = re.sub(r'\b(?:كجم|كيلو(?:جرام)?)\b', 'كجم', value)
    value = re.sub(r'\b(?:جبنه|جبن)\b', 'جبن', value)
    return ' '.join(sorted(re.sub(r'[^a-z0-9\u0621-\u064a]+',' ',value).split()))

def image_key(value):
    return str(value or '').split('?',1)[0]

def seed_baraka_cheese(db, root, now):
    manifest_path = Path(root) / 'baraka-cheese-brands-catalog.json'
    if not manifest_path.is_file():
        return
    if db.execute('SELECT 1 FROM catalog_imports WHERE key=?',(IMPORT_KEY,)).fetchone():
        return
    shops=[]
    for row in db.execute('SELECT id,name,category FROM merchants WHERE deleted=0'):
        name=name_key(row['name']).split()
        kind=name_key(row['category']).split()
        if 'البركه' in name and ('سوبر' in kind or 'بقاله' in kind):
            shops.append(row)
    if len(shops)>1:
        shops=[shop for shop in shops if name_key(shop['name'])==name_key('البركه')]
    if len(shops)!=1:
        logging.warning('Baraka cheese catalog skipped: expected exactly one matching supermarket, found %d',len(shops))
        return
    shop=shops[0]
    try:
        products=json.loads(manifest_path.read_text(encoding='utf-8'))['products']
        if not isinstance(products,list) or not 1<=len(products)<=200:
            raise ValueError('Invalid catalog size')
        seen=set()
        seen_image=set()
        prepared=[]
        for item in products:
            if not isinstance(item,dict):
                raise ValueError('Malformed cheese product')
            name,image,source,section=(item.get(k) for k in ('name','image','source','section'))
            key=name_key(name)
            if (not isinstance(name,str) or not 2<=len(name)<=160
                or not isinstance(image,str) or not image.startswith(ALLOWED_IMAGE)
                or not isinstance(source,str) or not source.startswith(ALLOWED_SOURCE)
                or section!=SECTION or key in seen or image_key(image) in seen_image):
                raise ValueError('Unverified/duplicated cheese product: '+str(name))
            sku=str(item.get('sku') or '')
            if sku:
                if (not re.fullmatch(r'[0-9]{3,8}',sku)
                    or not image_key(image).endswith('/'+sku+'_main.jpg')
                    or not source.endswith('/p/'+sku)):
                    raise ValueError('Carrefour SKU and image mismatch: '+name)
            prepared.append((name,image,source,key,item.get('credit') or 'Carrefour Egypt'))
            seen.add(key)
            seen_image.add(image_key(image))
    except (OSError, ValueError, KeyError, TypeError):
        logging.exception('Baraka cheese catalog validation failed')
        return
    db.execute('SAVEPOINT baraka_cheese_catalog')
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS baraka_cheese_catalog_sources(
           product_id INTEGER PRIMARY KEY REFERENCES products(id),
           source_url TEXT NOT NULL,
           image_url TEXT NOT NULL,
           recorded_at TEXT NOT NULL)""")
        known={}
        image_keys=set()
        for product in db.execute('SELECT id,name,image FROM products WHERE merchant_id=? AND deleted=0',(shop['id'],)):
            known.setdefault(name_key(product['name']),[]).append(product)
            if product['image']: image_keys.add(image_key(product['image']))
        added=photos=skipped=0
        for name,image,source,key,credit in prepared:
            matches=known.get(key,[])
            if len(matches)>1:
                skipped+=1
                continue
            if len(matches)==1:
                product=matches[0]
                previous=product['image'] or ''
                if previous and not previous.startswith('/product-illustration/'):
                    skipped+=1
                    continue
                if image_key(image) in image_keys:
                    skipped+=1
                    continue
                db.execute("UPDATE products SET image=?, image_credit=? WHERE id=? AND merchant_id=? AND deleted=0",
                           (image,credit,product['id'],shop['id']))
                pid=product['id']
                photos+=1
            else:
                if image_key(image) in image_keys:
                    skipped+=1
                    continue
                pid=db.execute("""INSERT INTO products (
                    name,category,store_section,price,stock,active,price_pending,
                    merchant_id,image,image_credit,catalog_preview
                ) VALUES (?,?,?,0,0,0,1,?,?,?,0)""",
                    (name,shop['category'],SECTION,shop['id'],image,credit)).lastrowid
                added+=1
                known.setdefault(key,[]).append({'id':pid,'name':name,'image':image})
            image_keys.add(image_key(image))
            db.execute('INSERT OR REPLACE INTO baraka_cheese_catalog_sources VALUES(?,?,?,?)',
                       (pid,source,image,now()))
        db.execute('INSERT INTO catalog_imports(key,imported_at) VALUES (?,?)',(IMPORT_KEY,now()))
        db.execute('RELEASE SAVEPOINT baraka_cheese_catalog')
        logging.warning('Baraka cheese brands catalog applied to shop %s (%s): added %s hidden drafts, added %s missing photos, skipped %s existing',
                        shop['name'],shop['id'],added,photos,skipped)
    except (sqlite3.Error,ValueError,TypeError):
        db.execute('ROLLBACK TO SAVEPOINT baraka_cheese_catalog')
        db.execute('RELEASE SAVEPOINT baraka_cheese_catalog')
        logging.exception('Baraka cheese import rolled back; application continues')
