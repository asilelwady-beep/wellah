"""Seed an isolated store demo from environment-provided credentials."""
import os

import server


def seed():
    with server.connect() as db:
        if db.execute("SELECT 1 FROM users WHERE username='demo_store'").fetchone():
            return
        db.execute('BEGIN IMMEDIATE')
        area = 'مدينة البدرشين'
        merchant = db.execute(
            "INSERT INTO merchants(name,category,area,address,lat,lon) VALUES(?,?,?,?,?,?)",
            ('مخزن ولعة', 'سوبر ماركت', area, 'البدرشين · عنوان تجريبي', 29.8513, 31.2744),
        ).lastrowid
        merchant_user = server.create_user(
            db, 'مخزن ولعة', 'merchant:demo_store', 'merchant', os.environ['DEMO_STORE_PASSWORD'], 'demo_store',
        )
        db.execute('INSERT INTO merchant_accounts VALUES (?,?)', (merchant, merchant_user))
        customer = server.create_user(
            db, 'عميل تجريبي', '01000009991', 'customer', os.environ['DEMO_CUSTOMER_PASSWORD'],
        )
        product = db.execute(
            'INSERT INTO products(name,category,price,stock,active,merchant_id) VALUES(?,?,?,?,1,?)',
            ('عصير مانجو · منتج تجريبي', 'سوبر ماركت', 25, 10, merchant),
        ).lastrowid
        order = db.execute("""INSERT INTO orders(user_id,client_request_id,kind,customer,phone,area,address,
            payment,payment_status,status,total,delivery_fee,created_at,merchant_id,pickup_lat,pickup_lon,latitude,longitude)
            VALUES (?,?,'products',?,?,?,?,'cash','confirmed','new',?,?,?, ?,?,?,?,?)""",
            (customer, 'store-demo-seed', 'عميل تجريبي', '01000009991', area, 'البدرشين · عنوان تسليم تجريبي',
             80, 30, server.now(), merchant, 29.8513, 31.2744, 29.855, 31.278)).lastrowid
        db.execute('UPDATE products SET stock=stock-2 WHERE id=?',(product,))
        db.execute('INSERT INTO order_items(order_id,product_id,name,quantity,unit_price,unit,stock_quantity) VALUES (?,?,?,?,?,?,?)',
                   (order,product,'عصير مانجو · منتج تجريبي',2,25,'قطعة',2))
        server.log(db,order,'أوردر تجريبي لمخزن ولعة')
        server.assign(db,order)


if __name__ == '__main__':
    server.init()
    seed()
