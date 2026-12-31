"""One-time, reversible switch to courier-purchased, unpriced Walla supermarket.

Runs only when the known Al Baraka source and the existing supermarket
warehouse are both present. All writes are in a savepoint; originals and the
entire destination catalog are preserved for a later rollback.
"""
import json
import logging
import unicodedata

KEY = 'walla-driver-purchase-from-baraka-20261231-v1'


def norm(value):
    value = unicodedata.normalize('NFKC', str(value or '')).lower().strip()
    return value.translate(str.maketrans({'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ى': 'ي', 'ة': 'ه'}))


def apply_driver_purchase_rollout(db, now):
    if db.execute('SELECT 1 FROM catalog_imports WHERE key=?', (KEY,)).fetchone():
        return

    src = db.execute('SELECT * FROM merchants WHERE id=16 AND deleted=0').fetchone()
    if not src or 'البركه' not in norm(src['name']) or not ('سوبر' in norm(src['category']) or 'بقال' in norm(src['category'])):
        logging.error('DRIVER-STORE skipped: expected Al Baraka supermarket merchant id=16')
        return
    destinations = db.execute("""SELECT * FROM merchants WHERE deleted=0
        AND category='سوبر ماركت' AND name IN ('مخزن ولعه', 'مخزون ولعة', 'مخزن ولعة', 'متجر ولعة') ORDER BY id""").fetchall()
    if len(destinations) != 1:
        logging.error('DRIVER-STORE skipped: expected one existing Walla supermarket warehouse, found %d', len(destinations))
        return

    dest = destinations[0]
    if dest['id'] == src['id']:
        return
    source = [dict(row) for row in db.execute(
        'SELECT * FROM products WHERE merchant_id=? AND deleted=0 ORDER BY id', (src['id'],))]
    copy = [row for row in source if not row.get('offer_pack')
            and row.get('name') and row['category'] not in ('أدوية', 'صيدلية')]
    old = [dict(row) for row in db.execute(
        'SELECT * FROM products WHERE merchant_id=? AND deleted=0 ORDER BY id', (dest['id'],))]
    if not (10 <= len(copy) <= 60000):
        logging.error('DRIVER-STORE skipped: unsafe copy count %d', len(copy))
        return

    # Hide only the named shops. Do not delete their accounts, products or orders.
    named = []
    for merchant in db.execute('SELECT * FROM merchants WHERE deleted=0'):
        n = norm(merchant['name'])
        if merchant['id'] == src['id'] or n in (
            'البقاله الجديده', 'سوبر ماركت البقاله الجديده',
            'البلد الجديده', 'سوبر ماركت البلد الجديده', 'محل البركه',
        ):
            if merchant['id'] != dest['id']:
                named.append(dict(merchant))

    fields = [col['name'] for col in db.execute('PRAGMA table_info(products)') if col['name'] != 'id']
    essential = {'merchant_id', 'price', 'price_pending', 'stock',
                 'active', 'catalog_preview', 'deleted', 'name'}
    if not essential.issubset(set(fields)):
        logging.error('DRIVER-STORE skipped: unexpected products schema')
        return

    quote = lambda s: '"' + s.replace('"', '""') + '"'
    insert = ('INSERT INTO products (' + ','.join(map(quote, fields)) +
              ') VALUES (' + ','.join('?' for _ in fields) + ')')
    stamp = now()
    db.execute('SAVEPOINT driver_store_rollout')
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS driver_store_product_backup (
            import_key TEXT NOT NULL, product_id INTEGER NOT NULL,
            row_json TEXT NOT NULL, archived_at TEXT NOT NULL,
            PRIMARY KEY(import_key,product_id))""")
        db.execute("""CREATE TABLE IF NOT EXISTS driver_store_merchant_backup (
            import_key TEXT NOT NULL, merchant_id INTEGER NOT NULL,
            row_json TEXT NOT NULL, archived_at TEXT NOT NULL,
            PRIMARY KEY(import_key,merchant_id))""")
        db.execute("""CREATE TABLE IF NOT EXISTS driver_store_clone_map (
            import_key TEXT NOT NULL, source_product_id INTEGER NOT NULL,
            new_product_id INTEGER NOT NULL, PRIMARY KEY(import_key,source_product_id))""")
        for item in old:
            db.execute('INSERT INTO driver_store_product_backup VALUES (?,?,?,?)',
                       (KEY, item['id'], json.dumps({key: item[key] for key in ('active','deleted','catalog_preview')}, ensure_ascii=False), stamp))
        for merchant in [dict(dest), *named]:
            db.execute('INSERT OR IGNORE INTO driver_store_merchant_backup VALUES (?,?,?,?)',
                       (KEY, merchant['id'], json.dumps({key: merchant[key] for key in ('name','active','deleted','opens_at','closes_at')}, ensure_ascii=False), stamp))
        archived = db.execute('UPDATE products SET deleted=1, active=0, catalog_preview=0 WHERE merchant_id=? AND deleted=0',
                              (dest['id'],)).rowcount
        for product in copy:
            record = dict(product)
            record.update(merchant_id=dest['id'], price=0, price_pending=1,
                          stock=10000, active=1, catalog_preview=0, deleted=0)
            if 'offer_pack' in record:
                record['offer_pack'] = 0
            new_id = db.execute(insert, tuple(record[field] for field in fields)).lastrowid
            db.execute('INSERT INTO driver_store_clone_map VALUES (?,?,?)',
                       (KEY, product['id'], new_id))
        db.execute("UPDATE merchants SET name='متجر ولعة',active=1,opens_at='',closes_at='' WHERE id=?", (dest['id'],))
        for merchant in named:
            db.execute('UPDATE merchants SET active=0 WHERE id=?', (merchant['id'],))
        db.execute("""INSERT INTO settings(key,value) VALUES ('driver_purchase_merchant_id',?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value""", (str(dest['id']),))
        db.execute("""INSERT INTO settings(key,value) VALUES ('merchant_app_paused','1')
            ON CONFLICT(key) DO UPDATE SET value=excluded.value""")
        count = db.execute('SELECT COUNT(*) FROM products WHERE merchant_id=? AND deleted=0', (dest['id'],)).fetchone()[0]
        if count != len(copy) or archived != len(old):
            raise ValueError('Unexpected destination catalog row count')
        db.execute('INSERT INTO catalog_imports VALUES (?,?)', (KEY, stamp))
        db.execute('RELEASE SAVEPOINT driver_store_rollout')
        logging.warning('DRIVER-STORE ready: destination=%s, archived=%s, copied=%s, hidden_shops=%s',
                        dest['id'], archived, len(copy), [(m['id'], m['name']) for m in named])
    except Exception:
        db.execute('ROLLBACK TO SAVEPOINT driver_store_rollout')
        db.execute('RELEASE SAVEPOINT driver_store_rollout')
        logging.exception('DRIVER-STORE rolled back; original records unchanged')


def driver_purchase_merchant_id(db):
    row = db.execute("SELECT value FROM settings WHERE key='driver_purchase_merchant_id'").fetchone()
    try:
        return int(row['value']) if row else None
    except (TypeError, ValueError):
        return None


def is_driver_purchase_order(db, order):
    return (bool(order['kind'] == 'products' and order['shop_anywhere']) and
            driver_purchase_merchant_id(db) is not None and
            order['merchant_id'] == driver_purchase_merchant_id(db))
