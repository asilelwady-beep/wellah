"""Recoverable one-time courier-priced supermarket catalog copy."""
import json
import logging
from clone_baraka_to_baqala import normalize

KEY = 'owner-temp-courier-priced-walla-store-20261231-v1'


def activate_courier_supermarket(db, now):
    if db.execute('SELECT 1 FROM catalog_imports WHERE key=?', (KEY,)).fetchone():
        return

    shops = [dict(s) for s in db.execute('SELECT * FROM merchants WHERE deleted=0')]
    source = [s for s in shops if s['id'] == 16
              and 'البركه' in normalize(s['name'])
              and ('سوبر' in normalize(s['category']) or 'بقال' in normalize(s['category']))]
    targets = [s for s in shops if normalize(s['name']) in
               ('مخزن ولعه', 'مخزون ولعه', 'متجر ولعه')
               and ('سوبر' in normalize(s['category']) or 'بقال' in normalize(s['category']))]
    if len(source) != 1 or len(targets) > 1:
        logging.error('COURIER-PILOT ABORT: unknown source or warehouse: source=%s target=%s',
                      [s['id'] for s in source], [s['id'] for s in targets])
        return
    baraka = source[0]
    source_products = [dict(p) for p in db.execute(
        'SELECT * FROM products WHERE merchant_id=? AND deleted=0 ORDER BY id', (baraka['id'],))]
    products = []
    seen = set()
    for item in source_products:
        if item.get('offer_pack') or item.get('requires_prescription') or item['category'] == 'أدوية':
            continue
        identity = (normalize(item['name']), normalize(item.get('store_section')),
                    normalize(item['category']))
        if not identity[0] or identity in seen:
            continue
        seen.add(identity)
        products.append(item)
    if not 20 <= len(products) <= 60000:
        logging.error('COURIER-PILOT ABORT: unsafe source count %s', len(products))
        return

    columns = [c['name'] for c in db.execute('PRAGMA table_info(products)')]
    required = {'id', 'merchant_id', 'name', 'image', 'price', 'price_pending',
                'stock', 'active', 'deleted', 'catalog_preview', 'offer_pack'}
    if not required.issubset(columns):
        logging.error('COURIER-PILOT ABORT: unknown products schema')
        return
    fields = [col for col in columns if col != 'id']
    quote = lambda col: '"' + col.replace('"', '""') + '"'
    insert = ('INSERT INTO products (' + ','.join(map(quote, fields)) + ') VALUES (' +
              ','.join('?' for _ in fields) + ')')

    db.execute('SAVEPOINT courier_supermarket_pilot')
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS courier_pilot_product_backup (
            import_key TEXT NOT NULL, merchant_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL, row_json TEXT NOT NULL,
            saved_at TEXT NOT NULL, PRIMARY KEY(import_key,product_id))""")
        db.execute("""CREATE TABLE IF NOT EXISTS courier_pilot_merchant_backup (
            import_key TEXT NOT NULL, merchant_id INTEGER NOT NULL,
            row_json TEXT NOT NULL, saved_at TEXT NOT NULL,
            PRIMARY KEY(import_key,merchant_id))""")
        db.execute("""CREATE TABLE IF NOT EXISTS courier_pilot_copy_map (
            import_key TEXT NOT NULL, source_product_id INTEGER NOT NULL,
            copied_product_id INTEGER NOT NULL, PRIMARY KEY(import_key,source_product_id))""")
        stamp = now()
        if targets:
            target = targets[0]
            destination = target['id']
        else:
            # This is a virtual store. Courier dispatch uses the customer's coordinates.
            destination = db.execute(
                """INSERT INTO merchants(name,category,area,address,lat,lon,active)
                   VALUES (?,?,?,?,?,?,1)""",
                ('متجر ولعة', 'سوبر ماركت', baraka['area'],
                 'الشراء من أي سوبر ماركت مناسب بواسطة الطيار',
                 baraka['lat'], baraka['lon'])).lastrowid
            target = dict(db.execute('SELECT * FROM merchants WHERE id=?', (destination,)).fetchone())
        old_products = [dict(p) for p in db.execute(
            'SELECT * FROM products WHERE merchant_id=? AND deleted=0 ORDER BY id', (destination,))]
        if len(old_products) > 100000:
            raise ValueError('Unexpected existing warehouse size')

        hidden = []
        for shop in shops:
            name = normalize(shop['name'])
            if shop['id'] == destination:
                continue
            if (name in ('البركه', 'محل البركه', 'متجر البركه',
                        'سوبر ماركت البركه', 'البقاله الجديده',
                        'مده', 'متجر مده', 'المده')
                or (shop['id'] == 15 and 'بقال' in name and 'جديد' in name)
                or shop['id'] == baraka['id']):
                hidden.append(shop)
        for shop in [target] + hidden:
            db.execute('INSERT INTO courier_pilot_merchant_backup VALUES (?,?,?,?)',
                       (KEY, shop['id'], json.dumps(shop, ensure_ascii=False, default=str), stamp))
        for p in old_products:
            db.execute('INSERT INTO courier_pilot_product_backup VALUES (?,?,?,?,?)',
                       (KEY, destination, p['id'], json.dumps(p,ensure_ascii=False,default=str), stamp))

        db.execute('UPDATE products SET active=0,deleted=1,catalog_preview=0 WHERE merchant_id=? AND deleted=0',
                   (destination,))
        db.execute('UPDATE merchants SET name=?,category=?,active=1,deleted=0,opens_at=?,closes_at=? WHERE id=?',
                   ('متجر ولعة', 'سوبر ماركت', '', '', destination))
        for shop in hidden:
            db.execute('UPDATE merchants SET active=0 WHERE id=?', (shop['id'],))

        for item in products:
            values = []
            for field in fields:
                if field == 'merchant_id': val = destination
                elif field == 'price': val = 0
                elif field == 'price_pending': val = 1
                elif field == 'stock': val = max(100, float(item['stock'] or 0))
                elif field == 'active': val = 1
                elif field == 'deleted': val = 0
                elif field == 'catalog_preview': val = 0
                elif field == 'offer_pack': val = 0
                else: val = item[field]
                values.append(val)
            copied = db.execute(insert, values).lastrowid
            db.execute('INSERT INTO courier_pilot_copy_map VALUES (?,?,?)', (KEY, item['id'], copied))
        actual = db.execute('SELECT COUNT(*) FROM products WHERE merchant_id=? AND deleted=0',
                            (destination,)).fetchone()[0]
        if actual != len(products):
            raise ValueError('Catalog count mismatch')
        for setting, value in [('temp_walla_store_id', str(destination)),
                               ('temp_walla_pilot_enabled', '1')]:
            db.execute('INSERT INTO settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                       (setting, value))
        db.execute('INSERT INTO catalog_imports(key,imported_at) VALUES (?,?)', (KEY, stamp))
        db.execute('RELEASE SAVEPOINT courier_supermarket_pilot')
        logging.warning('COURIER-PILOT SUCCESS: source=%s target=%s archived=%s copied=%s hidden=%s',
                        baraka['id'], destination, len(old_products), actual,
                        [(s['id'], s['name']) for s in hidden])
    except Exception:
        db.execute('ROLLBACK TO SAVEPOINT courier_supermarket_pilot')
        db.execute('RELEASE SAVEPOINT courier_supermarket_pilot')
        logging.exception('COURIER-PILOT ROLLED BACK: nothing changed')
