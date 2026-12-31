"""Safe import of bulk cheese, loose halawa and varied luncheon for Al Baraka only.

Prices, stock, merchant images and publication flags on existing products stay
untouched. New products are hidden unpriced drafts. Weighted products support
10-gram increments and have an adjustable 100-gram initial minimum.
"""
import json
import logging
import re
import sqlite3
import unicodedata
from pathlib import Path

IMPORT_KEY = 'baraka-bulk-cheese-halawa-luncheon-20261231-v2'
SECTION_NAMES = {'الجبن السايب','الحلاوة السايبة','اللانشون'}
IMAGE_PREFIXES = (
    'https://cdn.mafrservices.com/',
    'https://cdn.vatrin.app/',
    'https://lifeglobe.net/xf/photoset/',
    'https://halalo.co.uk/images/',
    'https://www.osmanmarket.com/us/',
    'https://mcprod.spinneys-egypt.com/',
    'https://men-masr.com/cdn/shop/',
)
SOURCE_PREFIXES = (
    'https://www.carrefouregypt.com/mafegy/',
    'https://alaajmy.vatrin.app/',
    'https://lifeglobe.net/photos/',
    'https://halalo.co.uk/cultural-esellers/',
    'https://www.osmanmarket.com/p/',
    'https://spinneys-egypt.com/ar/',
    'https://men-masr.com/products/',
)

def _normalize(value):
    value = unicodedata.normalize('NFKC', str(value or '')).casefold()
    value = value.translate(str.maketrans({
        'أ':'ا','إ':'ا','آ':'ا','ى':'ي','ة':'ه','ـ':'',
        '٠':'0','١':'1','٢':'2','٣':'3','٤':'4','٥':'5','٦':'6','٧':'7','٨':'8','٩':'9',
    }))
    value = re.sub(r'[\u064b-\u065f\u0670]','',value)
    value = re.sub(r'\bجبنه\b','جبنه',value)
    return ' '.join(re.sub(r'[^a-z0-9\u0621-\u064a]+',' ',value).split())

def _key(value):
    return ' '.join(sorted(_normalize(value).split()))

def _repair_olive_luncheon_photos(db, root, now):
    """Only replace missing/placeholder olive luncheon pictures or the old Halwani olive link."""
    path = Path(root) / 'baraka-bulk-deli-catalog.json'
    if not path.is_file():
        return
    data = json.loads(path.read_text(encoding='utf-8'))['products']
    olive_photos = {_key(p['name']): p for p in data
                    if p.get('section') == 'اللانشون' and 'زيتون' in p.get('name', '')}
    shops = []
    for s in db.execute('SELECT id,name,category FROM merchants WHERE deleted=0'):
        if 'البركه' in _normalize(s['name']).split() and (
                'سوبر' in _normalize(s['category']) or 'بقال' in _normalize(s['category'])):
            shops.append(s)
    if len(shops) > 1:
        shops = [s for s in shops if _normalize(s['name']) == 'البركه']
    if len(shops) != 1:
        return
    shop_id = shops[0]['id']
    fixed = 0
    old_halwani = 'https://halalo.co.uk/images/detailed/62/Egyptia_Luncheo_Green_Olives.webp'
    for p in db.execute('SELECT id,name,image FROM products WHERE merchant_id=? AND deleted=0', (shop_id,)):
        match = olive_photos.get(_key(p['name']))
        if not match:
            continue
        current = str(p['image'] or '').strip()
        if current and not current.startswith('/product-illustration/') and current != old_halwani:
            continue
        db.execute('UPDATE products SET image=?,image_credit=? WHERE id=? AND merchant_id=? AND deleted=0',
                   (match['image'],match['credit'],p['id'],shop_id))
        db.execute('''UPDATE baraka_bulk_deli_catalog_sources SET source_url=?,image_url=?,recorded_at=?
                      WHERE product_id=?''', (match['source'],match['image'],now(),p['id']))
        fixed += 1
    if fixed:
        logging.warning('Al Baraka olive luncheon image fix: repaired %s missing/legacy photos in merchant %s',
                        fixed, shop_id)


def seed_baraka_bulk_deli(db, root, now):
    path = Path(root) / 'baraka-bulk-deli-catalog.json'
    try:
        _repair_olive_luncheon_photos(db, root, now)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        logging.exception('Al Baraka olive luncheon photo repair skipped due to error')
    if not path.is_file():
        return
    if db.execute('SELECT 1 FROM catalog_imports WHERE key=?',(IMPORT_KEY,)).fetchone():
        return
    shops=[]
    for row in db.execute('SELECT id,name,category FROM merchants WHERE deleted=0'):
        n=_normalize(row['name']).split()
        cat=_normalize(row['category'])
        if 'البركه' in n and ('سوبر' in cat or 'بقال' in cat):
            shops.append(row)
    if len(shops)>1:
        shops=[r for r in shops if _normalize(r['name'])=='البركه']
    if len(shops)!=1:
        logging.warning('Baraka bulk deli import skipped: found %s matching supermarkets',len(shops))
        return
    shop=shops[0]

    try:
        manifest=json.loads(path.read_text(encoding='utf-8'))
        data=manifest['products']
        if not isinstance(data,list) or not 1<=len(data)<=160:
            raise ValueError('Bad bulk-deli catalog size')
        seen=set()
        rows=[]
        for item in data:
            if not isinstance(item,dict):
                raise ValueError('Invalid bulk-deli entry')
            name,section,image,source,credit=(
                item.get(k) for k in ('name','section','image','source','credit'))
            key=_key(name)
            by_weight=item.get('is_weight')
            weight_step=item.get('weight_step_g')
            minimum=item.get('min_weight_g')
            if (not isinstance(name,str) or not 4<=len(name)<=160
                or not key or key in seen or section not in SECTION_NAMES
                or not isinstance(image,str) or not image.startswith(IMAGE_PREFIXES)
                or not isinstance(source,str) or not source.startswith(SOURCE_PREFIXES)
                or not isinstance(credit,str) or not credit
                or not isinstance(by_weight,bool)
                or weight_step!=10 or minimum!=100
                or (section!='اللانشون' and not by_weight)):
                raise ValueError('Bad/duplicate bulk-deli product '+str(name))
            sku=item.get('sku')
            if sku:
                sku=str(sku)
                if (not re.fullmatch(r'[0-9]{3,8}',sku)
                    or not image.split('?',1)[0].endswith('/'+sku+'_main.jpg')
                    or not source.endswith('/p/'+sku)):
                    raise ValueError('Carrefour photo/source SKU mismatch '+name)
            seen.add(key)
            rows.append((name,section,image,source,credit,int(by_weight),key))

    except (OSError,ValueError,KeyError,TypeError):
        logging.exception('Baraka bulk deli catalog validation failed')
        return

    db.execute('SAVEPOINT baraka_bulk_deli')
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS baraka_bulk_deli_catalog_sources(
            product_id INTEGER PRIMARY KEY REFERENCES products(id),
            source_url TEXT NOT NULL,
            image_url TEXT NOT NULL,
            recorded_at TEXT NOT NULL)""")
        existing={}
        for p in db.execute(
            'SELECT id,name,image FROM products WHERE merchant_id=? AND deleted=0',
            (shop['id'],)
        ):
            existing.setdefault(_key(p['name']),[]).append(p)
        added={'الجبن السايب':0,'الحلاوة السايبة':0,'اللانشون':0}
        filled=skipped=0
        for name,section,image,source,credit,by_weight,key in rows:
            matches=existing.get(key,[])
            if len(matches)>1:
                skipped+=1
                continue
            if len(matches)==1:
                old=matches[0]
                photo=old['image'] or ''
                if photo and not photo.startswith('/product-illustration/'):
                    skipped+=1
                    continue
                # Only repair a truly missing placeholder image, never change
                # selling price, inventory, weight mode, or publication status.
                db.execute(
                    'UPDATE products SET image=?, image_credit=? WHERE id=? AND merchant_id=? AND deleted=0',
                    (image,credit,old['id'],shop['id']))
                pid=old['id']
                filled+=1
            else:
                # One price is the merchant-entered price PER KILO; the sale
                # step/minimum determine customers' selectable quantities.
                pid=db.execute("""INSERT INTO products(
                    name,category,store_section,price,stock,active,price_pending,
                    merchant_id,image,image_credit,catalog_preview,
                    sale_step_grams,min_weight_grams
                ) VALUES (?,?,?,0,0,0,1,?,?,?,0,?,?)""",
                (name,shop['category'],section,shop['id'],image,credit,
                 10 if by_weight else 0,100 if by_weight else 0)).lastrowid
                added[section]+=1
                existing.setdefault(key,[]).append({'id':pid,'name':name,'image':image})
            db.execute('INSERT OR REPLACE INTO baraka_bulk_deli_catalog_sources VALUES(?,?,?,?)',
                       (pid,source,image,now()))
        db.execute('INSERT INTO catalog_imports(key,imported_at) VALUES(?,?)',(IMPORT_KEY,now()))
        db.execute('RELEASE SAVEPOINT baraka_bulk_deli')
        logging.warning(
            'Baraka bulk deli catalog applied to shop %s (%s): added %s loose cheese, %s loose halawa, %s luncheon hidden drafts, added %s missing photos, skipped %s existing',
            shop['name'],shop['id'],added['الجبن السايب'],added['الحلاوة السايبة'],added['اللانشون'],filled,skipped)
    except (sqlite3.Error,TypeError,ValueError):
        db.execute('ROLLBACK TO SAVEPOINT baraka_bulk_deli')
        db.execute('RELEASE SAVEPOINT baraka_bulk_deli')
        logging.exception('Baraka bulk deli import rolled back; app keeps running normally')
