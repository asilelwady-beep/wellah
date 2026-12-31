"""Recoverable one-time supermarket catalog clone; fresh vegetables excluded."""
import json
import logging
import re
import unicodedata

KEY='baqala-gadida-from-baraka-excluding-veg-20261231-v1'
APPLY=True  # Verified merchant IDs and preflight figures; transaction with backup/rollback.

def normalize(x):
    x=unicodedata.normalize('NFKC',str(x or '')).lower()
    x=x.translate(str.maketrans({'أ':'ا','إ':'ا','آ':'ا','ى':'ي','ة':'ه','ـ':''}))
    x=re.sub(r'[\u064b-\u065f\u0670]','',x)
    return re.sub(r'\s+',' ',re.sub(r'[^a-z0-9\u0621-\u064a]+',' ',x)).strip()

VEG=re.compile(r'^(?:ال)?(?:طماطم|بصل|بطاطس|بطاطا|خيار|باذنجان|كوسه|جزر|ملوخيه|سبانخ|بروكلي|قرنبيط|كرنب|خس|جرجير|بقدونس|كزبره|شبت|كرفس|باميه|بسله|فاصوليا خضراء|ثوم|فجل|بنجر|لفت|فلفل رومي|فلفل الوان|ورق عنب)(?:\s|$)')
FRUIT=re.compile(r'^(?:ال)?(?:تفاح|موز|برتقال|يوسفي|مانجو|رمان|جوافه|عنب|بطيخ|شمام|خوخ|تين|كمثري|فراوله|اناناس|كيوي|افوكادو|بلح طازج)(?:\s|$)')
PROCESSED=re.compile(r'صلصه|كاتشب|صوص|مخلل|معلب|مجمد|فروزن|عصير|شيبسي|نكهه|شوربه|مرقه|توابل|بهارات|خلطه|معجون|مسحوق|مجفف|طعم|زيت|جبنه|كريم|مفروم|مطبوخ|مقرمش|بودر|بوريه|مثلج')
FRESH_SECTION=re.compile(r'خضار|خضروات|فاكه|فواكه|ورقيات|خضر طازج')

def fresh_vegetable(row):
    section=normalize(row.get('store_section'))
    category=normalize(row.get('category'))
    name=normalize(row.get('name'))
    # Explicit processed/frozen foods belong in the grocery copy, even if
    # their package happens to contain onion, tomato, peas or spinach.
    if PROCESSED.search(section) or PROCESSED.search(name): return False
    if FRESH_SECTION.search(section) or category in ('خضار','الخضار','خضروات','الخضروات','فاكه','الفاكهه'): return True
    return bool(VEG.search(name) or FRUIT.search(name)
                or 'خضار طازج' in name or 'خضروات طازجه' in name or 'فاكهه طازجه' in name)

def clone_baraka_to_baqala(db, now):
    if db.execute('SELECT 1 FROM catalog_imports WHERE key=?',(KEY,)).fetchone():
        restore_fruit_products_to_baqala(db,now)
        return
    shops=[dict(m) for m in db.execute('SELECT id,name,category,area,address,active FROM merchants WHERE deleted=0')]
    src=[m for m in shops if m['id']==16 and 'البركه' in normalize(m['name']) and ('سوبر' in normalize(m['category']) or 'بقال' in normalize(m['category']))]
    dest=[m for m in shops if m['id']==15 and normalize(m['name'])=='البقاله الجديده' and normalize(m['area'])=='ميت رهينه' and ('سوبر' in normalize(m['category']) or 'بقال' in normalize(m['category']))]
    logging.warning('BAQALA-CLONE SHOPS source=%s dest=%s',[(x['id'],x['name']) for x in src],[(x['id'],x['name'],x['area']) for x in dest])
    if len(src)!=1 or len(dest)!=1 or src[0]['id']==dest[0]['id']:
        logging.warning('BAQALA-CLONE SKIP: expected unique source and destination; no changes')
        return
    source_id,target_id=src[0]['id'],dest[0]['id']
    source=[dict(p) for p in db.execute('SELECT * FROM products WHERE merchant_id=? AND deleted=0 ORDER BY id',(source_id,))]
    before=[dict(p) for p in db.execute('SELECT * FROM products WHERE merchant_id=? AND deleted=0 ORDER BY id',(target_id,))]
    vegetables=[p for p in source if fresh_vegetable(p)]
    keep=[p for p in source if not fresh_vegetable(p) and not p.get('offer_pack')]
    offers=len(source)-len(vegetables)-len(keep)
    logging.warning('BAQALA-CLONE PREVIEW: source=%d target=%d old=%d new=%d exclude_vegetables=%d exclude_offer_packs=%d excluded_examples=%s',
                    source_id,target_id,len(before),len(keep),len(vegetables),offers,[p['name'] for p in vegetables[:18]])
    if not APPLY:
        logging.warning('BAQALA-CLONE DRY-RUN: nothing changed')
        return
    if not (20<=len(source)<=60000 and len(keep)>=10):
        logging.error('BAQALA-CLONE ABORT: unsafe source counts')
        return
    columns=[r['name'] for r in db.execute('PRAGMA table_info(products)')]
    if not {'id','merchant_id','deleted','active','name','price','stock','store_section'}<=set(columns):
        logging.error('BAQALA-CLONE ABORT: unexpected schema')
        return
    fields=[c for c in columns if c!='id']
    quote=lambda c:'"'+c.replace('"','""')+'"'
    insert='INSERT INTO products ('+','.join(map(quote,fields))+') VALUES ('+','.join('?' for _ in fields)+')'
    db.execute('SAVEPOINT baqala_catalog_clone')
    try:
        db.execute('CREATE TABLE IF NOT EXISTS baqala_catalog_old_backup (import_key TEXT NOT NULL,merchant_id INTEGER NOT NULL,product_id INTEGER NOT NULL,row_json TEXT NOT NULL,archived_at TEXT NOT NULL,PRIMARY KEY(import_key,product_id))')
        db.execute('CREATE TABLE IF NOT EXISTS baqala_catalog_clone_map (import_key TEXT NOT NULL,source_id INTEGER NOT NULL,target_id INTEGER NOT NULL UNIQUE,copied_at TEXT NOT NULL,PRIMARY KEY(import_key,source_id))')
        stamp=now()
        for p in before:
            db.execute('INSERT INTO baqala_catalog_old_backup VALUES (?,?,?,?,?)',(KEY,target_id,p['id'],json.dumps(p,ensure_ascii=False,default=str),stamp))
        archived=db.execute('UPDATE products SET deleted=1,active=0,catalog_preview=0 WHERE merchant_id=? AND deleted=0',(target_id,)).rowcount
        for p in keep:
            vals=[target_id if c=='merchant_id' else p[c] for c in fields]
            new_id=db.execute(insert,vals).lastrowid
            db.execute('INSERT INTO baqala_catalog_clone_map VALUES (?,?,?,?)',(KEY,p['id'],new_id,stamp))
        total=db.execute('SELECT COUNT(*) FROM products WHERE merchant_id=? AND deleted=0',(target_id,)).fetchone()[0]
        if archived!=len(before) or total!=len(keep):
            raise ValueError('Row-count mismatch')
        db.execute('INSERT INTO catalog_imports VALUES (?,?)',(KEY,stamp))
        db.execute('RELEASE SAVEPOINT baqala_catalog_clone')
        logging.warning('BAQALA-CLONE SUCCESS archived=%d copied=%d excluded_vegetables=%d excluded_offer_packs=%d source=%d target=%d',archived,total,len(vegetables),offers,source_id,target_id)
    except Exception:
        db.execute('ROLLBACK TO SAVEPOINT baqala_catalog_clone')
        db.execute('RELEASE SAVEPOINT baqala_catalog_clone')
        logging.exception('BAQALA-CLONE ROLLED BACK, no catalog replacement persisted')


FRUIT_EXTRA_KEY='baqala-gadida-restore-fruit-nonvegetables-20261231-v1'
FRUITS=re.compile(r'^(?:ال)?(?:تفاح|موز|برقوق|كليمنتين|برتقال|يوسفي|مانجو|رمان|جوافه|عنب|بطيخ|شمام|خوخ|تين|كمثري|فراوله|اناناس|كيوي|افوكادو|بلح|تمر|ليمون|جريب فروت|مشمش|كرز|زيتون)(?:\s|$)')

def restore_fruit_products_to_baqala(db,now):
    """The owner excluded vegetables, not fruit: add source fruit SKUs omitted by the initial clone."""
    if db.execute('SELECT 1 FROM catalog_imports WHERE key=?',(FRUIT_EXTRA_KEY,)).fetchone(): return
    original=db.execute('SELECT 1 FROM catalog_imports WHERE key=?',(KEY,)).fetchone()
    shops=list(db.execute('SELECT id,name,area FROM merchants WHERE id IN (15,16) AND deleted=0'))
    if not original or len(shops)!=2:
        logging.warning('BAQALA-FRUIT SKIP: clone or shop guards missing')
        return
    names={x['id']:(normalize(x['name']),normalize(x['area'])) for x in shops}
    if 'البركه' not in names[16][0] or names[15] != ('البقاله الجديده','ميت رهينه'):
        logging.warning('BAQALA-FRUIT SKIP: destination identity mismatch')
        return
    mapped={x[0] for x in db.execute('SELECT source_id FROM baqala_catalog_clone_map WHERE import_key=?',(KEY,))}
    candidates=[dict(p) for p in db.execute('SELECT * FROM products WHERE merchant_id=16 AND deleted=0 ORDER BY id')
                if p['id'] not in mapped and not p['offer_pack']
                and FRUITS.search(normalize(p['name']))]
    logging.warning('BAQALA-FRUIT PREVIEW: matching_fruit=%d names=%s',len(candidates),[x['name'] for x in candidates])
    if len(candidates)>100:
        logging.error('BAQALA-FRUIT ABORT: too many candidate products')
        return
    columns=[r['name'] for r in db.execute('PRAGMA table_info(products)')]
    fields=[x for x in columns if x!='id']
    q=lambda x:'"'+x.replace('"','""')+'"'
    insert='INSERT INTO products ('+','.join(map(q,fields))+') VALUES ('+','.join('?' for _ in fields)+')'
    db.execute('SAVEPOINT baqala_restore_fruit')
    try:
        previous=db.execute('SELECT COUNT(*) FROM products WHERE merchant_id=15 AND deleted=0').fetchone()[0]
        stamp=now()
        for item in candidates:
            row=[15 if col=='merchant_id' else item[col] for col in fields]
            copied_id=db.execute(insert,row).lastrowid
            db.execute('INSERT INTO baqala_catalog_clone_map VALUES (?,?,?,?)',
                       (FRUIT_EXTRA_KEY,item['id'],copied_id,stamp))
        current=db.execute('SELECT COUNT(*) FROM products WHERE merchant_id=15 AND deleted=0').fetchone()[0]
        if current!=previous+len(candidates): raise ValueError('Unexpected fruit-copy totals')
        db.execute('INSERT INTO catalog_imports VALUES (?,?)',(FRUIT_EXTRA_KEY,stamp))
        db.execute('RELEASE SAVEPOINT baqala_restore_fruit')
        logging.warning('BAQALA-FRUIT SUCCESS: added=%d total_target=%d, fresh vegetables remain excluded',len(candidates),current)
    except Exception:
        db.execute('ROLLBACK TO SAVEPOINT baqala_restore_fruit')
        db.execute('RELEASE SAVEPOINT baqala_restore_fruit')
        logging.exception('BAQALA-FRUIT ROLLED BACK')
