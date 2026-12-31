"""Reversible customer-facing catalogue for the interim courier-priced market.

Never changes merchant visibility, product prices, inventory or historic orders in
the database. The switch is a setting, so disabling it restores the normal views.
"""
ALLOWED_CATEGORIES = ('سوبر ماركت', 'خضار', 'فاكهة', 'فواكه')


def enabled(db):
    row = db.execute("SELECT value FROM settings WHERE key='temporary_market_mode'").fetchone()
    return bool(row and row[0] == '1')


def source_product(db, product_id):
    return db.execute("""SELECT p.* FROM products p
        JOIN categories c ON c.name=p.category
        WHERE p.id=? AND p.deleted=0 AND c.active=1 AND NOT c.deleted
        AND p.category IN (?,?,?,?)
        AND (p.active=1 OR p.catalog_preview=1)""",
        (product_id, *ALLOWED_CATEGORIES)).fetchone()


def catalogue(db, product_ids=None):
    params = list(ALLOWED_CATEGORIES)
    where = """p.deleted=0 AND c.active=1 AND NOT c.deleted
        AND p.category IN (?,?,?,?) AND (p.active=1 OR p.catalog_preview=1)"""
    if product_ids is not None:
        if not product_ids:
            return []
        where += " AND p.id IN (" + ",".join("?" for _ in product_ids) + ")"
        params.extend(product_ids)
    rows = db.execute("""SELECT p.id,p.name,p.category,p.store_section,p.price_basis_weight_kg,
        p.sale_step_grams,p.min_weight_grams,p.image,p.catalog_preview
        FROM products p JOIN categories c ON c.name=p.category WHERE """ + where +
        " ORDER BY (p.image <> '') DESC, p.id DESC", params).fetchall()
    items = []
    seen = set()
    for product in rows:
        name = str(product['name'] or '').strip()
        if not name:
            continue
        key = (product['category'], ' '.join(name.split()).casefold())
        if product_ids is None and key in seen:
            continue
        seen.add(key)
        image = product['image'] or (
            '/product-illustration/' + str(product['id']) + '.svg'
            if product['catalog_preview'] else '/icon.svg')
        items.append(dict(
            id=product['id'], name=name, category=product['category'],
            store_section=product['store_section'] or '',
            price=0, price_pending=1, stock=1000000, active=1,
            merchant_id=None, catalog_preview=1, requires_prescription=0,
            price_basis_weight_kg=product['price_basis_weight_kg'],
            sale_step_grams=product['sale_step_grams'],
            min_weight_grams=product['min_weight_grams'], image=image))
    return items


def public_categories(db):
    return [dict(row) for row in db.execute(
        "SELECT * FROM categories WHERE active=1 AND NOT deleted "
        "AND name IN (?,?,?,?) ORDER BY sort_order,name", ALLOWED_CATEGORIES)]
