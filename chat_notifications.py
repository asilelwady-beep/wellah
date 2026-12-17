"""Read receipts and opt-in Android and Web Push notifications."""
import base64
import importlib.util
import hashlib
import json
import logging
import os
import re
import threading
import time
from functools import lru_cache
from urllib.parse import urlsplit


def init_tables(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS chat_reads(
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
          driver_id INTEGER NOT NULL, through_id INTEGER NOT NULL,
          PRIMARY KEY(user_id,order_id,driver_id));
        CREATE TABLE IF NOT EXISTS chat_push_key(id INTEGER PRIMARY KEY, scalar TEXT NOT NULL, public TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS chat_push_devices(
          id INTEGER PRIMARY KEY, endpoint TEXT NOT NULL, role TEXT NOT NULL, user_id INTEGER NOT NULL,
          session_hash TEXT NOT NULL REFERENCES sessions(token_hash) ON DELETE CASCADE,
          subscription TEXT NOT NULL, UNIQUE(endpoint,role));
        CREATE TABLE IF NOT EXISTS chat_push_queue(
          device_id INTEGER NOT NULL REFERENCES chat_push_devices(id) ON DELETE CASCADE,
          message_id INTEGER NOT NULL REFERENCES order_messages(id) ON DELETE CASCADE,
          retry_at INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
          PRIMARY KEY(device_id,message_id));
        CREATE TABLE IF NOT EXISTS rx_push_queue(
          device_id INTEGER NOT NULL REFERENCES chat_push_devices(id) ON DELETE CASCADE,
          order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
          kind TEXT NOT NULL, expires INTEGER NOT NULL, retry_at INTEGER NOT NULL DEFAULT 0,
          attempts INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(device_id,order_id,kind));
        CREATE INDEX IF NOT EXISTS rx_push_pending ON rx_push_queue(retry_at);
        CREATE INDEX IF NOT EXISTS push_device_recipient ON chat_push_devices(user_id,role);
        CREATE TABLE IF NOT EXISTS store_activity(
          order_id INTEGER PRIMARY KEY REFERENCES orders(id) ON DELETE CASCADE,
          merchant_id INTEGER NOT NULL, kind TEXT NOT NULL, expires INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS store_activity_recent ON store_activity(merchant_id,expires);
        CREATE TABLE IF NOT EXISTS offer_push_queue(
          device_id INTEGER NOT NULL REFERENCES chat_push_devices(id) ON DELETE CASCADE,
          product_id INTEGER NOT NULL REFERENCES merchant_offers(product_id) ON DELETE CASCADE,
          publication_id TEXT NOT NULL, expires INTEGER NOT NULL, retry_at INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
          PRIMARY KEY(device_id,product_id));
    """)
    columns={column['name'] for column in db.execute('PRAGMA table_info(chat_push_devices)')}
    if 'offers_enabled' not in columns:
        db.execute('ALTER TABLE chat_push_devices ADD COLUMN offers_enabled INTEGER NOT NULL DEFAULT 0')
    if 'chat_enabled' not in columns:
        db.execute('ALTER TABLE chat_push_devices ADD COLUMN chat_enabled INTEGER NOT NULL DEFAULT 1')


def unread(db,user_id,order_id,driver_id):
    row=db.execute("""SELECT COUNT(*) AS count, MAX(id) AS latest FROM order_messages
        WHERE order_id=? AND driver_id=? AND sender_id!=? AND id>COALESCE(
          (SELECT through_id FROM chat_reads WHERE user_id=? AND order_id=? AND driver_id=?),0)""",
        (order_id,driver_id,user_id,user_id,order_id,driver_id)).fetchone()
    return {'unread_count':row['count'],'latest_incoming':row['latest'] or 0}


def mark_read(db,user_id,order_id,driver_id,through):
    db.execute("""INSERT INTO chat_reads(user_id,order_id,driver_id,through_id)
        SELECT ?,?,?,MAX(id) FROM order_messages WHERE order_id=? AND driver_id=?
        AND sender_id!=? AND id<=? HAVING MAX(id) IS NOT NULL
        ON CONFLICT(user_id,order_id,driver_id) DO UPDATE SET through_id=MAX(through_id,excluded.through_id)""",
        (user_id,order_id,driver_id,order_id,driver_id,user_id,int(through)))


def b64url(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


def public_key(db):
    if importlib.util.find_spec('pywebpush') is None:
        raise ValueError('إشعارات الجهاز غير متاحة على هذا الخادم')
    row=db.execute('SELECT public FROM chat_push_key WHERE id=1').fetchone()
    if row:return row['public']
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization
    key=ec.generate_private_key(ec.SECP256R1())
    public=b64url(key.public_key().public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint))
    scalar=b64url(key.private_numbers().private_value.to_bytes(32,'big'))
    db.execute('INSERT OR IGNORE INTO chat_push_key VALUES(1,?,?)',(scalar,public))
    return db.execute('SELECT public FROM chat_push_key WHERE id=1').fetchone()['public']


def subscribe(db,user,authorization,subscription,offers_enabled=None,chat_enabled=None,session_hash=None):
    if not isinstance(subscription,dict):raise ValueError('اشتراك تنبيهات غير صالح')
    endpoint=subscription.get('endpoint','')
    url=urlsplit(endpoint)
    providers={'fcm.googleapis.com':'/fcm/send/', 'updates.push.services.mozilla.com':'/wpush/', 'web.push.apple.com':'/'}
    prefix=providers.get(url.netloc)
    if len(endpoint)>3000 or url.scheme!='https' or not prefix or not url.path.startswith(prefix) or len(url.path)<=len(prefix):
        raise ValueError('خدمة إشعارات المتصفح غير مدعومة على هذا الجهاز')
    keys=subscription.get('keys',{})
    for name,size in [('auth',16),('p256dh',65)]:
        encoded=keys.get(name,'') if isinstance(keys,dict) else ''
        if not isinstance(encoded,str) or not re.fullmatch('[A-Za-z0-9_-]{20,90}={0,2}',encoded):
            raise ValueError('مفتاح اشتراك غير صالح')
        raw=base64.urlsafe_b64decode(encoded+'===')
        if len(raw)!=size or (name=='p256dh' and raw[0]!=4):raise ValueError('مفتاح اشتراك غير صالح')
    digest=session_hash or hashlib.sha256(authorization[7:].encode()).hexdigest()
    # Rebinding an endpoint to another account also removes its undelivered work.
    db.execute('DELETE FROM chat_push_devices WHERE endpoint=? AND role=? AND user_id!=?',(endpoint,user['role'],user['id']))
    db.execute("""INSERT INTO chat_push_devices(endpoint,role,user_id,session_hash,subscription,chat_enabled) VALUES(?,?,?,?,?,?)
        ON CONFLICT(endpoint,role) DO UPDATE SET session_hash=excluded.session_hash,subscription=excluded.subscription,
        chat_enabled=COALESCE(?,chat_push_devices.chat_enabled)""",
        (endpoint,user['role'],user['id'],digest,json.dumps({'endpoint':endpoint,'keys':keys}),
         int(chat_enabled is True or (chat_enabled is None and offers_enabled is None)),chat_enabled))
    if type(offers_enabled) is bool and user['role']=='customer':
        db.execute('UPDATE chat_push_devices SET offers_enabled=? WHERE endpoint=? AND role=?',
                   (offers_enabled,endpoint,user['role']))
        if not offers_enabled:
            db.execute("DELETE FROM offer_push_queue WHERE device_id IN (SELECT id FROM chat_push_devices WHERE endpoint=? AND role='customer')",
                       (endpoint,))
    return bool(db.execute('SELECT offers_enabled FROM chat_push_devices WHERE endpoint=? AND role=?',
                           (endpoint,user['role'])).fetchone()[0])


@lru_cache(maxsize=1)
def firebase_credentials():
    raw = os.getenv('WALLAHA_FCM_SERVICE_ACCOUNT_JSON')
    if not raw:
        return None
    from google.oauth2 import service_account
    try:
        info = json.loads(raw)
        if (not isinstance(info, dict) or info.get('type') != 'service_account'
            or info.get('token_uri') != 'https://oauth2.googleapis.com/token'
            or info.get('project_id') != 'walla3ha'):
            return None
        return service_account.Credentials.from_service_account_info(
            info, scopes=['https://www.googleapis.com/auth/firebase.messaging'])
    except (ValueError, TypeError, KeyError):
        return None


def validate_android_push():
    if not os.getenv('WALLAHA_FCM_SERVICE_ACCOUNT_JSON'):
        return
    try:
        credentials = firebase_credentials()
        if not credentials:
            logging.warning('FCM validation: invalid configuration')
            return
        from google.auth.transport.requests import AuthorizedSession
        with AuthorizedSession(credentials) as session:
            response = session.post(
                'https://fcm.googleapis.com/v1/projects/walla3ha/messages:send',
                json={'validate_only': True, 'message': {
                    'topic': 'walla3ha-config-check', 'data': {'type': 'config-check'}}},
                timeout=8, allow_redirects=False)
            logging.getLogger(__name__).log(
                logging.INFO if response.status_code == 200 else logging.WARNING,
                'FCM validation: HTTP %s', response.status_code)
            if response.status_code == 200:
                print('FCM validation: passed', flush=True)
    except Exception as exc:
        logging.warning('FCM validation: %s', type(exc).__name__)


def subscribe_android(db, user, session_hash, data):
    registration = data.get('registration')
    binding = data.get('binding')
    if not isinstance(registration, str) or not re.fullmatch(r'[A-Za-z0-9_:-]{20,4096}', registration):
        raise ValueError('معرّف إشعارات الجهاز غير صالح')
    if not isinstance(binding, str) or not re.fullmatch(r'[a-f0-9-]{36}', binding):
        raise ValueError('معرّف ربط الجهاز غير صالح')
    if not firebase_credentials():
        raise ValueError('خدمة إشعارات تطبيق أندرويد لم تُفعّل على الخادم بعد')
    endpoint = 'android:' + hashlib.sha256(registration.encode()).hexdigest()
    subscription = json.dumps({'registration': registration, 'binding': binding})
    # A reinstall or token refresh may replace this device's registration.
    db.execute("DELETE FROM chat_push_devices WHERE role=? AND endpoint LIKE 'android:%' AND endpoint!=? "
               "AND json_extract(subscription,'$.binding')=?", (user['role'], endpoint, binding))
    db.execute('DELETE FROM chat_push_devices WHERE endpoint=? AND role=? AND (user_id!=? OR session_hash!=?)',
               (endpoint, user['role'], user['id'], session_hash))
    db.execute("""INSERT INTO chat_push_devices(endpoint,role,user_id,session_hash,subscription,chat_enabled)
        VALUES(?,?,?,?,?,1) ON CONFLICT(endpoint,role) DO UPDATE SET subscription=excluded.subscription,chat_enabled=1""",
        (endpoint, user['role'], user['id'], session_hash, subscription))


def send_android(registration, payload):
    from google.auth.transport.requests import AuthorizedSession
    credentials = firebase_credentials()
    if not credentials:
        raise RuntimeError('Android chat push is unavailable')
    message = {'token': registration, 'data': {k: str(v) for k, v in payload.items()},
               'android': {'priority': 'HIGH', 'ttl': '900s'}}
    if payload.get('type') == 'order-update':
        # Android displays notification messages while the app is in the background.
        message['notification'] = {'title': 'ولعه', 'body': payload['body']}
        message['android']['notification'] = {'sound': 'default', 'tag': 'update-' + str(payload['order'])}
    with AuthorizedSession(credentials) as session:
        response = session.post(
            f'https://fcm.googleapis.com/v1/projects/{credentials.project_id}/messages:send',
            json={'message': message},
            timeout=8)
        if response.status_code == 404 and any(
            detail.get('errorCode') == 'UNREGISTERED'
            for detail in response.json().get('error', {}).get('details', [])
        ):
            return False
        response.raise_for_status()
        return True


def enqueue_offer(db,product_id,publication_id):
    db.execute("""INSERT INTO offer_push_queue(device_id,product_id,publication_id,expires)
        SELECT id,?,?,? FROM chat_push_devices WHERE role='customer' AND offers_enabled
        ON CONFLICT(device_id,product_id) DO UPDATE SET publication_id=excluded.publication_id,
        expires=excluded.expires,retry_at=0,attempts=0""",
        (product_id,publication_id,int(time.time())+3600))


def deliver_offer(connect,send):
    timestamp=int(time.time())
    with connect() as db:
        job=db.execute("""SELECT q.*, d.subscription,d.offers_enabled,k.scalar,s.expires AS session_expires,
            u.disabled,o.title,m.id AS merchant_id,m.name AS merchant_name,
            (o.publication_id=q.publication_id AND m.active AND NOT m.deleted AND p.merchant_id=m.id AND p.active AND NOT p.deleted AND p.stock>0
             AND p.price>0 AND NOT p.price_pending AND NOT p.requires_prescription AND c.active AND NOT c.deleted) AS available
            FROM offer_push_queue q JOIN chat_push_devices d ON d.id=q.device_id AND d.role='customer'
            JOIN chat_push_key k ON k.id=1 JOIN sessions s ON s.token_hash=d.session_hash
            JOIN users u ON u.id=d.user_id JOIN merchant_offers o ON o.product_id=q.product_id
            JOIN merchants m ON m.id=o.merchant_id JOIN products p ON p.id=o.product_id
            LEFT JOIN categories c ON c.name=p.category WHERE q.retry_at<=?
            ORDER BY q.retry_at,q.product_id,q.device_id LIMIT 1""",(timestamp,)).fetchone()
    if job is None:
        return False
    status=None
    if (job['offers_enabled'] and not job['disabled'] and job['available'] and job['expires']>timestamp
        and (not job['session_expires'] or job['session_expires']>timestamp)):
        try:
            send(subscription_info=json.loads(job['subscription']),data=json.dumps({
                'type':'merchant-offer','product':job['product_id'],'merchant':job['merchant_id'],
                'title':job['title'],'shop':job['merchant_name']},ensure_ascii=False),
                vapid_private_key=job['scalar'],vapid_claims={'sub':'https://walla3ha.com'},
                ttl=min(900,job['expires']-timestamp),timeout=8)
        except Exception as error:
            status=getattr(getattr(error,'response',None),'status_code',None) or 503
            logging.warning('Offer push delivery failed (status %s)',status)
    with connect() as db:
        key=(job['device_id'],job['product_id'],job['publication_id'])
        if status in (404,410):
            db.execute('DELETE FROM chat_push_devices WHERE id=?',(job['device_id'],))
        elif status and (status==429 or status>=500) and job['attempts']<6:
            db.execute('UPDATE offer_push_queue SET attempts=attempts+1,retry_at=? WHERE device_id=? AND product_id=? AND publication_id=?',
                       (timestamp+5*2**job['attempts'],*key))
        else:
            db.execute('DELETE FROM offer_push_queue WHERE device_id=? AND product_id=? AND publication_id=?',key)
    return True



def enqueue(db,message_id,recipient):
    db.execute('INSERT OR IGNORE INTO chat_push_queue(device_id,message_id) SELECT id,? FROM chat_push_devices WHERE user_id=? AND chat_enabled',
               (message_id,recipient))


def deliver_next(connect,send,send_native=send_android):
    with connect() as db:
        job=db.execute("""SELECT q.*, d.subscription,d.endpoint,d.chat_enabled,d.user_id,d.role,m.order_id,m.driver_id,k.scalar,
            o.status,o.driver_id AS assigned,o.user_id AS customer_id,c.user_id AS courier_id,s.expires,u.disabled,
            COALESCE(r.through_id,0) AS through_id, t.value AS tone
            FROM chat_push_queue q JOIN chat_push_devices d ON d.id=q.device_id
            LEFT JOIN chat_push_key k ON k.id=1 JOIN sessions s ON s.token_hash=d.session_hash JOIN users u ON u.id=d.user_id
            JOIN order_messages m ON m.id=q.message_id JOIN orders o ON o.id=m.order_id JOIN drivers c ON c.id=m.driver_id
            LEFT JOIN chat_reads r ON r.user_id=d.user_id AND r.order_id=m.order_id AND r.driver_id=m.driver_id
            LEFT JOIN settings t ON t.key='notification_tone_' || d.role
            WHERE q.retry_at<=? ORDER BY q.retry_at,q.message_id LIMIT 1""",(int(time.time()),)).fetchone()
    if job is None:return False
    attempts=job['attempts'];remove_device=False;retry=False
    allowed=job['user_id']==(job['customer_id'] if job['role']=='customer' else job['courier_id'])
    native=job['endpoint'].startswith('android:')
    if (allowed and job['chat_enabled'] and not job['disabled'] and (not job['expires'] or job['expires']>time.time()) and
        job['message_id']>job['through_id'] and job['driver_id']==job['assigned'] and
        job['status'] in ('assigned','ready','picked_up','on_way','returning')):
        try:
            subscription = json.loads(job['subscription'])
            payload = {'order': job['order_id'], 'role': job['role'], 'message': job['message_id']}
            if native:
                payload.update(type='order-chat', binding=subscription['binding'], tone=job['tone'] or 'bell')
                remove_device = not send_native(subscription['registration'], payload)
            elif job['scalar'] and send:
                send(subscription_info=subscription,data=json.dumps(payload),vapid_private_key=job['scalar'],
                     vapid_claims={'sub':'https://walla3ha.com'},ttl=900,timeout=8)
        except Exception as error:
            status=getattr(getattr(error,'response',None),'status_code',None)
            remove_device=not native and status in (404,410)
            retry=not remove_device and attempts<6 and (not status or status==429 or status>=500)
            logging.warning('Chat push delivery failed (status %s)',status)
    with connect() as db:
        if remove_device:db.execute('DELETE FROM chat_push_devices WHERE id=? AND subscription=?',
                                    (job['device_id'],job['subscription']))
        elif retry:db.execute('UPDATE chat_push_queue SET attempts=attempts+1,retry_at=? WHERE device_id=? AND message_id=?',
                              (int(time.time())+min(300,5*2**attempts),job['device_id'],job['message_id']))
        else:db.execute('DELETE FROM chat_push_queue WHERE device_id=? AND message_id=?',(job['device_id'],job['message_id']))
    return True



# Only fixed wording goes on the lock screen. Never include notes, images or names.
UPDATES = {
    'request': ('merchant', 'medicine_review', 'وصل طلب جديد للمراجعة'),
    'order': ('merchant', 'new', 'وصلك طلب جديد للتجهيز'),
    'confirmed': ('merchant', 'new', 'تم تأكيد الدفع. ابدأ التجهيز'),
    'price': ('customer', 'quote_pending', 'وصلك رد جديد على طلبك. راجع السعر في طلباتك'),
    'unavailable': ('customer', 'cancelled', 'المتجر اعتذر عن طلبك. راجع التفاصيل في طلباتك'),
    'approved': ('merchant', 'new', 'العميل وافق على السعر. ابدأ التجهيز'),
    'payment': ('merchant', 'payment_review', 'العميل وافق على السعر. انتظر تأكيد الدفع'),
    'declined': ('merchant', 'cancelled', 'العميل رفض السعر'),
    'cancelled': ('merchant', 'cancelled', 'العميل ألغى الطلب'),
    'returning': ('merchant', 'returning', 'الطيار في الطريق لإرجاع الطلب'),
    'returned': ('merchant', 'returned', 'تم إرجاع الطلب للمحل'),
}


def order_update(db, oid, kind):
    role, status, _ = UPDATES[kind]
    order = db.execute("""SELECT o.merchant_id, o.user_id, a.user_id AS shop_user
        FROM orders o LEFT JOIN merchant_accounts a ON a.merchant_id=o.merchant_id
        WHERE o.id=? AND o.status=?""", (oid,status)).fetchone()
    if not order:
        return
    expires = int(time.time()) + 900
    recipient = order['user_id'] if role == 'customer' else order['shop_user']
    if kind in ('payment','declined','cancelled','returning','returned') and recipient:
        db.execute("""INSERT OR REPLACE INTO store_activity(order_id,merchant_id,kind,expires)
            VALUES(?,?,?,?)""", (oid,order['merchant_id'],kind,expires))
    db.execute("""INSERT OR IGNORE INTO rx_push_queue(device_id,order_id,kind,expires)
        SELECT id,?,?,? FROM chat_push_devices WHERE user_id=? AND role=? AND chat_enabled=1""",
        (oid,kind,expires,recipient,role))


def store_activity(db, merchant):
    rows=db.execute("""SELECT a.order_id, a.kind, o.order_number, o.status FROM store_activity a
        JOIN orders o ON o.id=a.order_id AND o.merchant_id=a.merchant_id
        WHERE a.merchant_id=? AND a.expires>? ORDER BY a.order_id""",(merchant,int(time.time())))
    codes={'payment':2,'declined':3,'cancelled':4,'returning':5,'returned':6}
    return [dict(id=-(r['order_id']*8+codes[r['kind']]),order_id=r['order_id'],
                 kind=r['kind'],order_number=r['order_number'],detail=UPDATES[r['kind']][2])
            for r in rows if r['kind'] in codes and r['status']==UPDATES[r['kind']][1]]


def deliver_update(connect,send,send_native=send_android):
    with connect() as db:
        job=db.execute("""SELECT q.*,d.subscription,d.endpoint,d.chat_enabled,d.role,d.user_id,k.scalar,
            o.status,o.user_id AS customer,a.user_id AS merchant,s.expires AS session_end,u.disabled
            FROM rx_push_queue q JOIN chat_push_devices d ON d.id=q.device_id
            JOIN sessions s ON s.token_hash=d.session_hash AND s.user_id=d.user_id
            JOIN users u ON u.id=d.user_id JOIN orders o ON o.id=q.order_id
            LEFT JOIN merchant_accounts a ON a.merchant_id=o.merchant_id
            LEFT JOIN chat_push_key k ON k.id=1 WHERE q.retry_at<=?
            ORDER BY q.retry_at,q.rowid LIMIT 1""",(int(time.time()),)).fetchone()
    if not job: return False
    role,status,body=UPDATES[job['kind']]
    retry=remove=False
    native=job['endpoint'].startswith('android:')
    if (job['role']==role and job['user_id']==job[role] and job['status']==status and
        job['chat_enabled'] and not job['disabled'] and job['expires']>time.time() and
        (not job['session_end'] or job['session_end']>time.time())):
        try:
            sub=json.loads(job['subscription'])
            payload=dict(type='order-update',role=role,order=job['order_id'],body=body)
            if native:
                remove=not send_native(sub['registration'],payload)
            elif send and job['scalar']:
                send(subscription_info=sub,data=json.dumps(payload),vapid_private_key=job['scalar'],
                     vapid_claims={'sub':'https://walla3ha.com'},ttl=900,timeout=8)
        except Exception as error:
            code=getattr(getattr(error,'response',None),'status_code',None)
            remove=not native and code in (404,410)
            retry=not remove and job['attempts']<6 and (not code or code==429 or code>=500)
            logging.warning('Order update delivery failed (status %s)',code)
    key=(job['device_id'],job['order_id'],job['kind'])
    with connect() as db:
        if remove:
            db.execute('DELETE FROM chat_push_devices WHERE id=? AND subscription=?',(key[0],job['subscription']))
        if retry:
            db.execute("""UPDATE rx_push_queue SET attempts=attempts+1,retry_at=?
                WHERE device_id=? AND order_id=? AND kind=?""",(int(time.time())+5*2**job['attempts'],*key))
        else:
            db.execute('DELETE FROM rx_push_queue WHERE device_id=? AND order_id=? AND kind=?',key)
    return True


def start_worker(connect):
    try:
        from pywebpush import webpush
    except ImportError:
        logging.warning('Install requirements.txt to enable chat Web Push on this server')
        webpush = None
    threading.Thread(target=validate_android_push, name='fcm-check', daemon=True).start()
    def work():
        while True:
            try:
                sent = deliver_update(connect, webpush)
                if deliver_next(connect,webpush) or sent or (webpush and deliver_offer(connect,webpush)):continue
            except Exception:
                logging.exception('Could not process the chat notification queue')
            time.sleep(4)
    threading.Thread(target=work,name='chat-push',daemon=True).start()
