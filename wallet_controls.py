"""Owner reauthentication, auditable wallet changes, and retained chat review."""
import hashlib
import hmac
import json
import re
import time
from decimal import Decimal, InvalidOperation
from account_support import limit


def init_wallet_controls(db):
    db.executescript('''
    CREATE TABLE IF NOT EXISTS wallet_unlocks(session_hash TEXT PRIMARY KEY, expires INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS wallet_adjustments(id INTEGER PRIMARY KEY,driver_id INTEGER NOT NULL REFERENCES drivers(id),admin_id INTEGER NOT NULL REFERENCES users(id),amount_cents INTEGER NOT NULL,reason TEXT NOT NULL,at TEXT NOT NULL,settled INTEGER NOT NULL DEFAULT 0);
    CREATE INDEX IF NOT EXISTS wallet_adjustments_driver ON wallet_adjustments(driver_id,settled);
    CREATE TABLE IF NOT EXISTS wallet_audit(id INTEGER PRIMARY KEY,driver_id INTEGER NOT NULL REFERENCES drivers(id),admin_id INTEGER NOT NULL REFERENCES users(id),request_id TEXT NOT NULL,action TEXT NOT NULL,details TEXT NOT NULL,at TEXT NOT NULL,UNIQUE(admin_id,request_id));
    ''')
    if 'kind' not in {r['name'] for r in db.execute('PRAGMA table_info(wallet_adjustments)')}:
        db.execute("ALTER TABLE wallet_adjustments ADD COLUMN kind TEXT NOT NULL DEFAULT 'adjust'")
    driver_columns={r['name'] for r in db.execute('PRAGMA table_info(drivers)')}
    if 'cash_limit_cents' not in driver_columns:
        db.execute('ALTER TABLE drivers ADD COLUMN cash_limit_cents INTEGER CHECK(cash_limit_cents > 0)')
    if 'debt_limit_cents' not in driver_columns:
        db.execute('ALTER TABLE drivers ADD COLUMN debt_limit_cents INTEGER CHECK(debt_limit_cents > 0)')
    if 'debt_grace_cents' not in driver_columns:
        db.execute('ALTER TABLE drivers ADD COLUMN debt_grace_cents INTEGER NOT NULL DEFAULT 0 CHECK(debt_grace_cents >= 0)')
    if 'commission_settled' not in {r['name'] for r in db.execute('PRAGMA table_info(orders)')}:
        db.execute('ALTER TABLE orders ADD COLUMN commission_settled INTEGER NOT NULL DEFAULT 0')


CASH_LIMIT_MESSAGE = 'وصلت لحد المحفظة. اشحن محفظتك عن طريق الإدارة عشان تستقبل طلبات جديدة.'


DEBT_LIMIT_MESSAGE = 'وصلت لحد المديونية بعد السماح. سوّي محفظتك مع الإدارة عشان تستقبل طلبات جديدة.'


def cash_due_cents(db, driver_id):
    return db.execute("""SELECT CAST(ROUND(COALESCE(SUM(CASE WHEN payment='cash' THEN total
        ELSE return_fee END),0)*100) AS INTEGER)
        FROM orders WHERE driver_id=? AND status IN ('delivered','returned')
        AND cash_collected AND NOT cash_settled""", (driver_id,)).fetchone()[0]


def wallet_limits(db, driver_id):
    return db.execute("SELECT id,cash_limit_cents,debt_limit_cents,debt_grace_cents FROM drivers WHERE id=?", (driver_id,)).fetchone()


def wallet_debt_summary(limits, commission_cents, adjustments_cents):
    # Commission is already net of platform-funded discounts on completed orders.
    balance=adjustments_cents-commission_cents
    debt=max(0,-balance)
    limit=limits['debt_limit_cents']
    grace=limits['debt_grace_cents']
    state='open'
    if limit is not None and debt>=limit:
        state='blocked' if debt>=limit+grace else 'grace'
    return {'balance_cents':balance,'limit_cents':limit,'grace_cents':grace,
            'remaining_cents':max(0,limit+grace-debt) if limit is not None else None,'state':state}


def wallet_dispatch_message(db, driver):
    driver_id=driver['id']
    if driver['debt_limit_cents'] is not None:
        commission=db.execute("""SELECT COALESCE(SUM(commission_cents),0) FROM orders
            WHERE driver_id=? AND status IN ('delivered','returned') AND NOT commission_settled""",(driver_id,)).fetchone()[0]
        adjustments=db.execute("""SELECT COALESCE(SUM(amount_cents),0) FROM wallet_adjustments
            WHERE driver_id=? AND settled=0""",(driver_id,)).fetchone()[0]
        if wallet_debt_summary(driver,commission,adjustments)['state']=='blocked':
            return DEBT_LIMIT_MESSAGE
    cash_limit=driver['cash_limit_cents']
    if cash_limit is not None and cash_due_cents(db,driver_id)>=cash_limit:
        return CASH_LIMIT_MESSAGE
    return None


def limit_amount_cents(raw, minimum, error):
    if not re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,2})?',raw):
        raise ValueError(error)
    amount=Decimal(raw)
    if not minimum<=amount<=100000:
        raise ValueError(error)
    return int(amount*100)


def session_hash(handler):
    return handler.session_digest()


def unlocked(handler,db):
    return bool(db.execute('SELECT 1 FROM wallet_unlocks WHERE session_hash=? AND expires>?',(session_hash(handler),int(time.time()))).fetchone())


def verify_owner(handler,db,user,password):
    if not user or user['role']!='admin': raise ValueError('محافظ الإدارة خاصة بالمسؤول فقط')
    actor=str(user['id'])+':'+handler.client_address[0]
    failures=db.execute('SELECT count FROM feature_limits WHERE scope=? AND actor=? AND bucket=?',('wallet-password',actor,int(time.time())//600)).fetchone()
    if failures and failures['count']>=10: raise ValueError('محاولات كلمة سر كثيرة؛ حاول بعد عشر دقائق')
    row=db.execute('SELECT salt,password_hash FROM users WHERE id=?',(user['id'],)).fetchone()
    digest=hashlib.scrypt(str(password or '').encode(),salt=bytes.fromhex(row['salt']),n=2**14,r=8,p=1).hex()
    if not hmac.compare_digest(digest,row['password_hash']):
        limit(db,'wallet-password',actor,600,10)
        raise ValueError('كلمة سر لوحة التحكم غير صحيحة')


def redact_wallet(wallet):
    wallet.pop('commission_due',None)
    wallet.pop('audit',None)
    wallet['paid']=0
    wallet['entries']=[entry for entry in wallet['entries'] if not entry['driver_earning_paid'] or (entry['cash_collected'] and not entry['cash_settled'])]
    wallet['adjustments']=[entry for entry in wallet['adjustments'] if not entry['settled'] or entry['kind']=='discipline']
    for entry in wallet['entries']:
        for key in list(entry):
            if key.startswith('commission_'): entry.pop(key)
    return wallet


def wallet_post(handler,db,path,data,user,now,driver_wallet,release_wallet_offers):
    if path not in ('/api/admin/wallet/unlock','/api/admin/wallet/lock','/api/admin/wallet/change','/api/admin/chat/archive'): return False
    if not user or user['role']!='admin':
        handler.respond({'error':'غير مصرح'},403);return True
    if path=='/api/admin/chat/archive':
        oid=int(data.get('order_id',0));after=int(data.get('after_id',0))
        if not db.execute('SELECT 1 FROM orders WHERE id=?',(oid,)).fetchone(): raise ValueError('الطلب غير موجود')
        messages=[dict(r) for r in db.execute('SELECT m.id,m.driver_id,m.sender_id,m.body,m.at,u.name AS sender_name,u.role AS sender_role FROM order_messages m JOIN users u ON u.id=m.sender_id WHERE m.order_id=? AND m.id>? ORDER BY m.id LIMIT 200',(oid,after))]
        handler.respond({'messages':messages,'next_id':messages[-1]['id'] if messages else after,'has_more':bool(messages and db.execute('SELECT 1 FROM order_messages WHERE order_id=? AND id>?',(oid,messages[-1]['id'])).fetchone())});return True
    if path.endswith('/lock'):
        db.execute('DELETE FROM wallet_unlocks WHERE session_hash=?',(session_hash(handler),));handler.respond({'ok':True});return True
    verify_owner(handler,db,user,data.get('wallet_password'))
    if path.endswith('/unlock'):
        db.execute('INSERT INTO wallet_unlocks VALUES (?,?) ON CONFLICT(session_hash) DO UPDATE SET expires=excluded.expires',(session_hash(handler),int(time.time())+300));handler.respond({'ok':True});return True
    if not unlocked(handler,db): raise ValueError('افتح المحفظة بكلمة السر أولًا؛ القفل يعود بعد خمس دقائق')
    driver_id=int(data.get('driver_id',0));action=str(data.get('action',''));request_id=str(data.get('request_id',''))
    if not re.fullmatch(r'[a-zA-Z0-9_-]{10,100}',request_id): raise ValueError('معرف تسوية غير صالح')
    reason=str(data.get('reason','')).strip()
    if not 3<=len(reason)<=300: raise ValueError('اكتب سبب التعديل أو التسوية من 3 إلى 300 حرف')
    # Lock before reading balances or settling: simultaneous submissions cannot duplicate adjustments.
    db.execute('BEGIN IMMEDIATE')
    driver=db.execute('SELECT user_id FROM drivers WHERE id=?',(driver_id,)).fetchone()
    if not driver: raise ValueError('الطيار غير موجود')
    existing=db.execute('SELECT driver_id,action,details FROM wallet_audit WHERE admin_id=? AND request_id=?',(user['id'],request_id)).fetchone()
    intent={'reason':reason,'amount':str(data.get('amount','')),'email':str(data.get('email','')).strip().lower()}
    if action=='debt_limit':
        intent['grace']=str(data.get('grace','')).strip()
    if existing:
        previous=json.loads(existing['details'])
        if existing['driver_id']!=driver_id or existing['action']!=action or previous['intent']!=intent: raise ValueError('معرف التسوية مستخدم لتعديل آخر')
        handler.respond({'ok':True,'wallet':driver_wallet(db,driver_id)});return True
    before=driver_wallet(db,driver_id)
    if action in ('adjust','discipline','credit'):
        try: amount=Decimal(intent['amount'])
        except InvalidOperation: raise ValueError('المبلغ غير صالح')
        if not amount.is_finite() or amount==0 or abs(amount)>100000 or amount!=amount.quantize(Decimal('0.01')): raise ValueError('اكتب مبلغ إضافة أو خصم بحد أقصى منزلتين عشريتين')
        if action=='credit' and amount<=0:
            raise ValueError('اكتب قيمة تخفيض المديونية أو إضافة الرصيد بالموجب')
        if action=='discipline':
            if amount<=0: raise ValueError('اكتب مبلغ الخصم التأديبي بالموجب')
            if amount>Decimal(str(before['balance'])):
                raise ValueError('مبلغ الخصم أكبر من مستحقات الطيار المتاحة')
            amount=-amount
        db.execute('INSERT INTO wallet_adjustments(driver_id,admin_id,amount_cents,reason,at,kind) VALUES (?,?,?,?,?,?)',
                   (driver_id,user['id'],int(amount*100),reason,now(),action))
    elif action in ('settle','pay','cash'):
        if action in ('settle','pay'):
            db.execute("UPDATE orders SET driver_earning_paid=1 WHERE driver_id=? AND status IN ('delivered','returned')",(driver_id,))
            db.execute('UPDATE wallet_adjustments SET settled=1 WHERE driver_id=?',(driver_id,))
        if action in ('settle','cash'):
            db.execute("UPDATE orders SET cash_settled=1,commission_settled=1 WHERE driver_id=? AND status IN ('delivered','returned')",(driver_id,))
    elif action in ('cash_limit','debt_limit'):
        raw=intent['amount'].strip()
        cap=limit_amount_cents(raw,Decimal('0.01'),
            'اكتب حدًا أكبر من صفر وحتى ١٠٠٬٠٠٠ جنيه بمنزلتين عشريتين على الأكثر') if raw else None
        if action=='cash_limit':
            db.execute('UPDATE drivers SET cash_limit_cents=? WHERE id=?',(cap,driver_id))
        else:
            grace=limit_amount_cents(intent['grace'] or '0',0,
                'اكتب مبلغ سماح من صفر إلى ١٠٠٬٠٠٠ جنيه بمنزلتين عشريتين على الأكثر')
            if cap is None and grace:
                raise ValueError('حدد حد المديونية قبل إضافة مبلغ سماح')
            db.execute('UPDATE drivers SET debt_limit_cents=?,debt_grace_cents=? WHERE id=?',(cap,grace,driver_id))
    elif action=='identity':
        email=intent['email']
        if len(email)>254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email): raise ValueError('اكتب بريد الطيار الصحيح')
        db.execute('UPDATE users SET email=? WHERE id=?',(email,driver['user_id']))
    else: raise ValueError('تعديل المحفظة غير معروف')
    if action not in ('identity','credit','settle'):
        release_wallet_offers(db,driver_id)
    after=driver_wallet(db,driver_id)
    if action=='settle' and any(abs(after[key])>0.001 for key in ('balance','commission_due','cash_due')): raise ValueError('تعذر تصفير جميع مبالغ الطيار؛ راجع بيانات المشاوير')
    details=json.dumps({'intent':intent,'before':{k:v for k,v in before.items() if k not in ('entries','adjustments','audit')},'after':{k:v for k,v in after.items() if k not in ('entries','adjustments','audit')}},ensure_ascii=False)
    db.execute('INSERT INTO wallet_audit(driver_id,admin_id,request_id,action,details,at) VALUES (?,?,?,?,?,?)',(driver_id,user['id'],request_id,action,details,now()))
    handler.respond({'ok':True,'wallet':after});return True
