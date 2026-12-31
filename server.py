#!/usr/bin/env python3
"""Local, dependency-free prototype for Wallaha. Not a production service."""
import json
import logging
import gzip
from bisect import bisect_left
import zlib
import base64
import io
import wave
import hashlib
import hmac
import os
import re
import unicodedata
import secrets
import sqlite3
import zipfile
import time
import math
from html import escape as xml_escape, unescape as html_unescape
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, urlencode
from urllib.request import urlopen, Request, build_opener, HTTPRedirectHandler
from decimal import Decimal, ROUND_HALF_UP, ROUND_CEILING, InvalidOperation
from concurrent.futures import Future, ThreadPoolExecutor
from functools import lru_cache
from itertools import groupby
import chat_notifications
import temporary_market
from catalog_file_import import MAX_FILE_BYTES, cell_text, parse_catalog_file, section_text
from contextlib import contextmanager, nullcontext
from queue import LifoQueue, Empty
from threading import BoundedSemaphore, Lock
from wallet_controls import (CASH_LIMIT_MESSAGE, DEBT_LIMIT_MESSAGE, cash_due_cents, init_wallet_controls,
                             wallet_limits, wallet_debt_summary, wallet_dispatch_message, wallet_post,
                             unlocked, verify_owner, redact_wallet)
from account_support import shift_window, valid_image, init_features, feature_post, feature_state, normalized_username, local_egyptian_mobile, registration_mobile, complete_registration, set_recovery_answer, mail_ready, send_notice_email

ROOT = Path(__file__).parent
MERCHANT_TERMS_VERSION = "merchant-2026-12-19-v1"
APP_TERMS_VERSION = "2026-12-10-r3"
# Cached Android screens can still present these published versions.
PUBLISHED_APP_TERMS_VERSIONS = frozenset((
    "2026-12-10", "2026-12-10-r2", APP_TERMS_VERSION,
))
APP_UI_REVISION = hashlib.sha256(b'\0'.join((ROOT / name).read_bytes() for name in ('index.html', 'maps.js', 'features.js', 'catalog-import.js', 'menu-loading.js', 'sw.js')) + APP_TERMS_VERSION.encode()).hexdigest()[:16]
DB = Path(os.environ.get('WALLAHA_DB_PATH', str(ROOT / 'wallaha.sqlite3')))
AREAS = ["مدينة البدرشين", "أبو رجوان البحري", "أبو رجوان القبلي", "أبو صير", "ميت رهينة", "سقارة", "دهشور", "زاوية دهشور", "الشوبك الغربي", "الطرفاية", "المرازيق", "الشنباب", "العزيزية"]
ADMIN_COOKIE_NAME = "__Host-wallah-admin"
ADMIN_COOKIE_MARKER = "wallaha-admin-cookie"
STORE_COOKIE_NAME = "__Host-wallah-store"
STORE_COOKIE_MARKER = "wallaha-store-cookie"
STORE_SESSION_SECONDS = 365 * 86400
SESSION_COOKIES = {
    ADMIN_COOKIE_MARKER: (ADMIN_COOKIE_NAME, 'admin'),
    STORE_COOKIE_MARKER: (STORE_COOKIE_NAME, 'merchant'),
}

CAIRO = ZoneInfo('Africa/Cairo')
GEOCODE_LOCK = Lock()
GEOCODE_STATE = {'last': 0.0, 'cache': {}}
ROAD_LOCK = Lock()
ROAD_STATE = {'last': 0.0, 'cache': {}}
OSM_SEARCH_LOCK = Lock()
OSM_SEARCH_STATE = {'last': 0.0}
ORDER_CALL_CLEANUP_LOCK = Lock()
ORDER_CALL_CLEANUP_STATE = {'last': 0.0}
def normalize_map_search(value):
    value = unicodedata.normalize('NFKC', str(value)).casefold()
    value = value.translate(str.maketrans('أإآةىـ', 'اااهي '))
    return re.sub(r'[\s\W_]+', '', value)


def nominatim_places(query):
    params = {
        'q': query, 'format': 'jsonv2', 'limit': 8, 'countrycodes': 'eg',
        'viewbox': '31.10,30.02,31.50,29.70', 'bounded': 1, 'accept-language': 'ar,en',
    }
    request = Request('https://nominatim.openstreetmap.org/search?' + urlencode(params),
                      headers={'User-Agent': 'Walla3ha/1.0 (+https://walla3ha.com)',
                               'Accept': 'application/json'})
    with urlopen(request, timeout=4) as response:
        places = json.load(response)
    if not isinstance(places, list):
        raise ValueError('Unexpected Nominatim response')
    normalized = normalize_map_search(query)
    is_named_facility = any(term in normalized for term in ('متحف', 'مستشف', 'شرط', 'مسجد', 'مدرس'))
    results = []
    for place in places:
        if is_named_facility and place.get('category') == 'highway' and not normalized.startswith(('شارع', 'طريق')):
            continue
        try:
            lat, lon = float(place['lat']), float(place['lon'])
        except (KeyError, TypeError, ValueError):
            continue
        label = place.get('display_name')
        if label and 29.70 <= lat <= 30.02 and 31.10 <= lon <= 31.50:
            results.append({'lat': lat, 'lon': lon, 'label': label})
    return results[:5]


def osm_named_places(query):
    """Fallback for named map features missing from Photon; one bounded user search."""
    words=re.findall(r'[^\W_]+',query.casefold())
    stop={'شارع','طريق','مركز','قسم','جامع','مسجد','قرية','مدينه','مدينة','البدرشين','البدراشين','الجيزة','صيدلية','سوبر','ماركت','محل','مدرسة'}
    terms=[w for w in words if len(w)>=3 and w not in stop]
    if not terms: return []
    token=max(terms,key=len)
    with OSM_SEARCH_LOCK:
        if time.monotonic()-OSM_SEARCH_STATE['last']<5: return []
        OSM_SEARCH_STATE['last']=time.monotonic()
    statement='[out:json][timeout:4];nwr[~"^name(:ar)?$"~"%s",i](29.70,31.10,30.02,31.50);out center 60;' % token
    request=Request('https://overpass-api.de/api/interpreter',
                    data=urlencode({'data':statement}).encode(),
                    headers={'User-Agent':'Walla3ha/1.0 (+https://walla3ha.com)',
                             'Content-Type':'application/x-www-form-urlencoded',
                             'Accept':'application/json'})
    with urlopen(request,timeout=6) as response: payload=json.load(response)
    normalized=lambda value: re.sub(r'[\s\W_]+','',str(value).casefold().replace('أ','ا').replace('إ','ا').replace('آ','ا').replace('ة','ه').replace('ى','ي'))
    required=[normalized(w) for w in terms]
    results=[]
    seen=set()
    for item in payload.get('elements',[])[:60]:
        tags=item.get('tags') or {}
        names=[str(tags.get(k) or '') for k in ('name:ar','name')]
        if not any(all(term in normalized(name) for term in required) for name in names): continue
        location=item.get('center') or item
        lat,lon=location.get('lat'),location.get('lon')
        if not isinstance(lat,(int,float)) or not isinstance(lon,(int,float)) or not (29.70<=lat<=30.02 and 31.10<=lon<=31.50): continue
        name=names[0] or names[1]
        key=(round(lat,5),round(lon,5),normalized(name))
        if key in seen: continue
        seen.add(key)
        locality=tags.get('addr:city') or tags.get('addr:suburb') or tags.get('addr:place') or 'البدرشين'
        results.append({'lat':lat,'lon':lon,'label':name+'، '+str(locality)+' — راجع الدبوس عند المدخل'})
        if len(results)>=5: break
    return results

MAP_LINK_HOSTS = {'maps.app.goo.gl', 'www.google.com', 'google.com', 'maps.google.com'}

class SafeMapsRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        target = urlparse(newurl)
        if target.scheme != 'https' or target.hostname not in MAP_LINK_HOSTS:
            raise ValueError('رابط الخريطة غير مدعوم')
        return super().redirect_request(request, fp, code, msg, headers, newurl)



def sale_step_grams(product):
    # NULL keeps the original catalog rules. Zero explicitly means sold by the piece.
    return product['sale_step_grams'] if 'sale_step_grams' in product.keys() else None


def sold_by_weight(product):
    if 'offer_pack' in product.keys() and product['offer_pack']:
        return False
    step = sale_step_grams(product)
    if step is not None:
        return step > 0
    if 'price_basis_weight_kg' in product.keys() and product['price_basis_weight_kg'] and product['price_basis_weight_kg'] > 0:
        return True
    name, category = product['name'], product['category']
    if re.search(r'علبة|عبوة|باكت|معلب|مجمد|مجمّد|Frozen|Pack|حزمة|ربطة|قطعة|قطعتين|حبة|سبريد|شرائح جاهزة', name, re.I):
        return False
    return bool(re.search(r'خضار|فاكهة|فواكه|لحوم|أسماك|دواجن', category) or
                (category == 'سوبر ماركت' and (re.search(r'^(?:لحم|لحمة|كبدة|دجاج طازج|فراخ طازجة|سمك|بلطي|بوري|جمبري|كابوريا|ثوم طازج|لانشون|لنشون|لَنشون|بسطرمة|سلامي|مرتديلا|ديك رومي|جبنة رومي|جبن رومي|جبنة شيدر|جبن شيدر)(?:\s|$)', name) or (re.search(r'لانشون|سلامي|سلامى|بسطرمة', name) and re.search(r'بالوزن|بالكيلو', name)))))


def supports_price_selected_weight(product):
    """Deli and cheese sold by weight may be ordered in 10-gram increments by spend."""
    if sale_step_grams(product) is not None or not sold_by_weight(product) or product['category'] != 'سوبر ماركت':
        return False
    return bool(re.search(r'لانشون|لنشون|لَنشون|بسطرمة|سلامي|سلامى|مرتديلا|ديك رومي|جبنة|جبن|جبنه|موتزاريلا', product['name'], re.I))


def weight_basis(product):
    if sale_step_grams(product):
        return 1.0
    match = re.search(r'(\d+(?:[.]\d+)?)\s*(كجم|كيلو|kg|جرام|غرام|جم|g)\b', product['name'], re.I)
    if not match:
        return float(product['price_basis_weight_kg'] or 1) if 'price_basis_weight_kg' in product.keys() else 1.0
    value = float(match[1])
    return (value / 1000 if match[2].lower() in ('جرام','غرام','جم','g') else value) or 1.0


def order_quantity(product, value):
    quantity = float(value)
    if not math.isfinite(quantity) or quantity <= 0 or quantity > 100000:
        raise ValueError('الكمية غير صحيحة')
    if sold_by_weight(product):
        grams = sale_step_grams(product) or (10 if supports_price_selected_weight(product) else 250)
        portions = quantity * 1000 / grams
        if abs(portions - round(portions)) > 1e-7:
            raise ValueError(f'اختر وزنًا بمضاعفات {grams} جرام')
        if sale_step_grams(product):
            minimum = product['min_weight_grams'] if 'min_weight_grams' in product.keys() else 0
            if round(portions) * grams < minimum:
                raise ValueError(f'الحد الأدنى لطلب {product["name"]} هو {minimum} جرام')
            return round(portions) * grams / 1000
    elif quantity != int(quantity):
        raise ValueError('هذا المنتج يباع بالقطعة')
    return quantity


def adjust_product_stock(db, product_id, delta):
    db.execute("""UPDATE products SET stock=CASE WHEN sale_step_grams>0
        THEN ROUND(stock+?,3) ELSE stock+? END WHERE id=?""", (delta,delta,product_id))


def connect(*, pooled=False):
    db = sqlite3.connect(DB, check_same_thread=not pooled)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


MARKET_PRICE_IMPORT = [{"id":5775,"name":"فانتا برتقال - 320 مل","category":"سوبر ماركت","price":"14.50","source":"سبينيس مصر — فانتا برتقال 320 مل — https://spinneys-egypt.com/en/category/special-offers","observed_on":"2026-10-11"},{"id":5766,"name":"قهوة تركي بن فاتح محوج من ابو عوف - 200 جم","category":"سوبر ماركت","price":"369.95","source":"طلبات مارت — Abu Auf Special Light Coffee with Cardamom, 200g — https://www.talabat.com/egypt/talabat-mart/product/abu-auf-medium-roast-with-cardamom-turkish-coffee-200g/s/903584","observed_on":"2026-10-11"},{"id":5659,"name":"أبو عوف قهوة تركي غامق محوج - 200 جرام","category":"سوبر ماركت","price":"365.00","source":"طلبات مارت — Abu Auf Dark Roasted Blended Turkish Coffee, 200g — https://www.talabat.com/egypt/talabat-mart/product/abu-auf-dark-roasted-blended-turkish-coffee-200g/s/903582","observed_on":"2026-10-11"},{"id":5653,"name":"قهوة تركي بن وسط محوج من ابو عوف - 200 جم","category":"سوبر ماركت","price":"288.00","source":"طلبات مارت — Abu Auf Special Medium Blended Turkish Coffee, 200g — https://www.talabat.com/egypt/talabat-mart/product/abu-auf-medium-roast-with-cardamom-turkish-coffee-200g/s/903584","observed_on":"2026-10-11"},{"id":5541,"name":"كوكاكولا مشروب غازي - 300 مل","category":"سوبر ماركت","price":"11.99","source":"مترو ماركت — مشروبات غازية عبوة 300 مل — https://www.metro-markets.com/categoryl1/%D9%85%D8%B4%D8%B1%D9%88%D8%A8%D8%A7%D8%AA/22?page=5","observed_on":"2026-10-11"},{"id":5531,"name":"قهوة تركي ابو عوف بن وسط سادة - 200 جم","category":"سوبر ماركت","price":"399.00","source":"طلبات مارت — Abu Auf Plain Medium Turkish Coffee, 200g — https://www.talabat.com/egypt/talabat-mart/product/abu-auf-plain-medium-turkish-coffee-200g/s/903587","observed_on":"2026-10-11"},{"id":5413,"name":"أبو عوف بن تركي بالهيل - 200جم","category":"سوبر ماركت","price":"370.00","source":"طلبات مارت — Abu Auf Medium Roast with Cardamom Turkish Coffee, 200g — https://www.talabat.com/egypt/talabat-mart/product/abu-auf-medium-roast-with-cardamom-turkish-coffee-200g/s/903584","observed_on":"2026-10-11"},{"id":5395,"name":"قهوة أبو عوف تركي غامق سادة - 200 جرام","category":"سوبر ماركت","price":"359.95","source":"طلبات مارت — Abu Auf Plain Dark Turkish Coffee, 200g — https://www.talabat.com/egypt/talabat-mart/product/abu-auf-medium-roast-with-cardamom-turkish-coffee-200g/s/903584","observed_on":"2026-10-11"},{"id":5256,"name":"فانتا برتقال زجاجة بلاستيك - 300 مل","category":"سوبر ماركت","price":"11.99","source":"مترو ماركت — مشروبات غازية عبوة 300 مل — https://www.metro-markets.com/categoryl1/%D9%85%D8%B4%D8%B1%D9%88%D8%A8%D8%A7%D8%AA/22?page=5","observed_on":"2026-10-11"},{"id":5245,"name":"جبنة أبيض طبيعي عبور لاند جولد - 250 جرام","category":"سوبر ماركت","price":"53.99","source":"كارفور مصر — https://www.carrefouregypt.com/mafegy/en/c/52790","observed_on":"2026-10-11"},{"id":5219,"name":"جبنة عبور لاند فلامنك سبريد - 50 جم","category":"سوبر ماركت","price":"12.50","source":"كارفور مصر — https://www.carrefouregypt.com/mafegy/en/c/52790","observed_on":"2026-10-11"},{"id":5116,"name":"عبور لاند جبنة فيتا - 1 كجم","category":"سوبر ماركت","price":"94.99","source":"كارفور مصر — https://www.carrefouregypt.com/mafegy/en/c/52790","observed_on":"2026-10-11"},{"id":4723,"name":"ويندكس أوريجينال منظف زجاج برائحة الياسمين - 500 مل","category":"منظفات","price":"73.99","source":"كارفور — ويندكس ياسمين 500 مل — https://www.carrefouregypt.com/mafegy/en/c/NFEGY3020502","observed_on":"2026-10-11"},{"id":4722,"name":"ويندكس أوريجينال منظف زجاج برائحة اللافندر - 500 مل","category":"منظفات","price":"73.99","source":"كارفور — ويندكس لافندر 500 مل — https://www.carrefouregypt.com/mafegy/en/c/NFEGY3020502","observed_on":"2026-10-11"},{"id":4721,"name":"ويندكس أوريجينال منظف زجاج - 500 مل","category":"منظفات","price":"73.99","source":"كارفور — ويندكس أصلي 500 مل — https://www.carrefouregypt.com/mafegy/en/c/NFEGY3020502","observed_on":"2026-10-11"},{"id":4720,"name":"ويندكس أوريجينال عبوة اعادة تعبئة منظف زجاج برائحة الليمون - 500 مل","category":"منظفات","price":"54.99","source":"كارفور — عبوة إعادة تعبئة ويندكس ليمون 500 مل — https://www.carrefouregypt.com/mafegy/en/c/NFEGY3020502","observed_on":"2026-10-11"},{"id":4719,"name":"ويندكس أوريجينال عبوة اعادة تعبئة منظف زجاج برائحة اللافندر - 500 مل","category":"منظفات","price":"54.99","source":"كارفور — عبوة إعادة تعبئة ويندكس لافندر 500 مل — https://www.carrefouregypt.com/mafegy/en/c/NFEGY3020502","observed_on":"2026-10-11"},{"id":4718,"name":"ويندكس أوريجينال عبوة اعادة تعبئة منظف زجاج - 500 مل","category":"منظفات","price":"54.99","source":"كارفور — عبوة إعادة تعبئة ويندكس أصلية 500 مل — https://www.carrefouregypt.com/mafegy/en/c/NFEGY3020502","observed_on":"2026-10-11"},{"id":4706,"name":"وي منظف زجاج - رائحة الياسمين - 500 مللي","category":"منظفات","price":"39.99","source":"كارفور — Hui منظف زجاج ياسمين 500 مل — https://www.carrefouregypt.com/mafegy/en/c/NFEGY3020502","observed_on":"2026-10-11"},{"id":4408,"name":"مبيض قهوة نستله كوفي ميت - 400 جرام","category":"سوبر ماركت","price":"179.00","source":"طلبات مارت — Nestle Coffee Mate, 400g — https://www.talabat.com/egypt/talabat-mart/product/nestle-coffee-mate-400g/s/904065","observed_on":"2026-10-11"},{"id":4279,"name":"لبن المراعي كامل الدسم - 1 لتر","category":"سوبر ماركت","price":"55.00","source":"طلبات مارت — Almarai Plain Milk Full Fat Bottle 1L — https://www.talabat.com/egypt/talabat-mart/product/almarai-plain-milk-full-fat-bottle-1l/s/900392","observed_on":"2026-10-11"},{"id":4156,"name":"كريستال زيت عباد الشمس - 700 مل","category":"سوبر ماركت","price":"77.50","source":"كارفور — كريستال زيت عباد الشمس 700 مل — https://www.carrefouregypt.com/mafegy/en/c/FEGY1760406","observed_on":"2026-10-11"},{"id":4063,"name":"قهوة سادة وسط ابو عوف - 200 جم","category":"سوبر ماركت","price":"399.00","source":"طلبات مارت — Abu Auf Plain Medium Turkish Coffee, 200g — https://www.talabat.com/egypt/talabat-mart/product/abu-auf-plain-medium-turkish-coffee-200g/s/903587","observed_on":"2026-10-11"},{"id":4051,"name":"قهوة أبو عوف تركي فاتح سادة - 200 جرام","category":"سوبر ماركت","price":"292.50","source":"طلبات مارت — Abu Auf Plain Light Turkish Coffee, 200g — https://www.talabat.com/egypt/talabat-mart/product/abu-auf-plain-light-turkish-coffee-200g/s/903586","observed_on":"2026-10-11"},{"id":3493,"name":"زيت عباد شمس سلايت - 1.5 لتر","category":"سوبر ماركت","price":"157.99","source":"كارفور — سلايت زيت عباد الشمس 1.5 لتر — https://www.carrefouregypt.com/mafegy/en/c/FEGY1760406","observed_on":"2026-10-11"},{"id":3477,"name":"زيت دوار الشمس عافية - 0.7 لتر","category":"سوبر ماركت","price":"77.50","source":"كارفور — عافية زيت عباد الشمس 700 مل — https://www.carrefouregypt.com/mafegy/en/c/FEGY1760406","observed_on":"2026-10-11"},{"id":2520,"name":"ليمون أداليا - 1 كيلو","category":"خضار","price":"28.00","source":"كارفور — ليمون أداليا 500 جم بسعر 14.00، مضروب ×2 لوزن 1 كجم — https://www.carrefouregypt.com/mafegy/en/c/fruits-vegetables","observed_on":"2026-10-11"},{"id":2499,"name":"طماطم درجة أولي - 500 جم","category":"خضار","price":"13.25","source":"كارفور — طماطم بلدي 500 جم، سعر العبوة المطابق للوزن — https://www.carrefouregypt.com/mafegy/AR/c/FEGY1660000","observed_on":"2026-10-11"},{"id":2498,"name":"طماطم درجة أولي - 1 كجم","category":"خضار","price":"26.50","source":"كارفور — طماطم بلدي 500 جم بسعر 13.25، مضروب ×2 لوزن 1 كجم — https://www.carrefouregypt.com/mafegy/AR/c/FEGY1660000","observed_on":"2026-10-11"},{"id":2430,"name":"بطاطس للقلي - 3 كجم","category":"خضار","price":"88.50","source":"كارفور — بطاطس للقلي 500 جم بسعر 14.75، مضروب ×6 لوزن 3 كجم — https://www.carrefouregypt.com/mafegy/AR/c/FEGY1660000","observed_on":"2026-10-11"},{"id":2429,"name":"بطاطس للقلي - 1 كجم","category":"خضار","price":"29.50","source":"كارفور — بطاطس للقلي 500 جم بسعر 14.75، مضروب ×2 لوزن 1 كجم — https://www.carrefouregypt.com/mafegy/AR/c/FEGY1660000","observed_on":"2026-10-11"},{"id":2409,"name":"Zyrtec 10mg 20 tab","category":"أدوية","price":"100.00","source":"صيدليات السعيد — زيرتك 10 مجم 20 قرص، متوفر وقت التحقق — https://elsaeedpharmacyeg.com/product/zyrtec-10mg-20-tab-%D8%B2%D9%8A%D8%B1%D8%AA%D9%83-10%D9%85%D8%AC%D9%85-20-%D9%82%D8%B1%D8%B5/","observed_on":"2026-10-11"},{"id":2405,"name":"ZYLORIC 100 MG 30 TAB","category":"أدوية","price":"21.00","source":"Doctor M Pharmacy — زيلوريك 100 مجم 30 قرص، سعر مرجعي بالفرع — https://doctormpharmacy.com/products/zyloric-100-mg-30-tab","observed_on":"2026-10-11"},{"id":2391,"name":"ZITHROKAN 500 MG 3 CAP","category":"أدوية","price":"60.00","source":"صيدلية الشطوري — زيثروكان 500 مجم 3 كبسولات، عرض — https://elshatoury.com/shop/06423","observed_on":"2026-10-11"},{"id":2371,"name":"YASMIN 21 TAB","category":"أدوية","price":"205.00","source":"Doctor M Pharmacy — ياسمين 21 قرص، متوفر بالفرع — https://doctormpharmacy.com/products/yasmin-21-tab","observed_on":"2026-10-11"},{"id":474,"name":"شبت - 50 جم","category":"خضار","price":"4.50","source":"كارفور — شبت 50 جم — https://www.carrefouregypt.com/mafegy/en/c/fruits-vegetables","observed_on":"2026-10-11"},{"id":473,"name":"كزبرة - 50جم","category":"خضار","price":"4.50","source":"كارفور — كزبرة 50 جم — https://www.carrefouregypt.com/mafegy/en/c/fruits-vegetables","observed_on":"2026-10-11"},{"id":426,"name":"خيار - 1 كجم","category":"خضار","price":"28.50","source":"كارفور — خيار 500 جم بسعر 14.25، مضروب ×2 لوزن 1 كجم — https://www.carrefouregypt.com/mafegy/AR/c/FEGY1660000","observed_on":"2026-10-11"},{"id":371,"name":"مشروب غازي سبرايت، 300 مل","category":"سوبر ماركت","price":"11.99","source":"مترو ماركت — مشروبات غازية عبوة 300 مل — https://www.metro-markets.com/categoryl1/%D9%85%D8%B4%D8%B1%D9%88%D8%A8%D8%A7%D8%AA/22?page=5","observed_on":"2026-10-11"},{"id":319,"name":"كريستال زيت عباد الشمس - 1 لتر","category":"سوبر ماركت","price":"107.50","source":"كارفور — كريستال زيت عباد الشمس 1 لتر — https://www.carrefouregypt.com/mafegy/en/c/FEGY1760406","observed_on":"2026-10-11"},{"id":231,"name":"ارز مصري الضحى - 5 كجم","category":"سوبر ماركت","price":"209.99","source":"كارفور — الضحى أرز مصري 5 كجم — https://www.carrefouregypt.com/mafegy/en/c/FEGY1701200","observed_on":"2026-10-11"},{"id":204,"name":"سكر أبيض المزاج - 1 كجم","category":"سوبر ماركت","price":"27.50","source":"كارفور — المزاج سكر أبيض 1 كجم — https://www.carrefouregypt.com/mafegy/en/c/FEGY1700000","observed_on":"2026-10-11"},{"id":106,"name":"جزر — 1 كجم","category":"خضار","price":"40.00","source":"كارفور — جزر 500 جم بسعر 20.00، مضروب ×2 لوزن 1 كجم — https://www.carrefouregypt.com/mafegy/en/c/fruits-vegetables","observed_on":"2026-10-11"},{"id":104,"name":"خيار — 1 كجم","category":"خضار","price":"28.50","source":"كارفور — خيار 500 جم بسعر 14.25، مضروب ×2 لوزن 1 كجم — https://www.carrefouregypt.com/mafegy/AR/c/FEGY1660000","observed_on":"2026-10-11"},{"id":102,"name":"بصل أحمر — 1 كجم","category":"خضار","price":"26.00","source":"كارفور — بصل أحمر 500 جم بسعر 13.00، مضروب ×2 لوزن 1 كجم — https://www.carrefouregypt.com/mafegy/AR/c/FEGY1660000","observed_on":"2026-10-11"},{"id":4,"name":"أرز مصري الضحى — 1 كجم","category":"سوبر ماركت","price":"39.99","source":"كارفور — الضحى أرز مصري 1 كجم — https://www.carrefouregypt.com/mafegy/en/c/FEGY1701200","observed_on":"2026-10-11"}]

HEALTH_CATEGORIES = frozenset(('أدوية', 'صيدلية', 'صيدليات', 'الصيدلية'))
HEALTH_DISABLED_MESSAGE = 'خدمة الصيدلية ورفع الروشتات غير متاحة'


def health_catalog_item(item):
    return item['category'] in HEALTH_CATEGORIES or bool(item['requires_prescription'])


def without_health_catalog(value):
    """Keep medicines outside the direct-purchase product catalog."""
    if not isinstance(value, dict) or value.get('user', {}).get('role') == 'admin':
        return value
    for key in ('products', 'draft_catalog'):
        if key in value:
            value[key] = [item for item in value[key] if not health_catalog_item(item)]
    if 'categories' in value and 'merchants' in value:
        pharmacy_categories = {shop['category'] for shop in value['merchants'] if shop.get('accepts_prescriptions')}
        value['categories'] = [category for category in value['categories']
            if category['name'] not in HEALTH_CATEGORIES or category['name'] in pharmacy_categories]
    return value


def catalog_order_product(db, product_id, quantity):
    product = db.execute("SELECT p.* FROM products p JOIN categories c ON c.name=p.category WHERE p.id=? AND p.active=1 AND p.catalog_preview=1 AND p.price_pending=0 AND p.price>0 AND c.active=1", (product_id,)).fetchone()
    if not product:
        raise ValueError('المنتج غير متاح أو سعره لم يحدد')
    if health_catalog_item(product): raise ValueError(HEALTH_DISABLED_MESSAGE)
    quantity = order_quantity(product, float(quantity))
    stock_quantity = quantity / weight_basis(product) if sold_by_weight(product) else quantity
    if stock_quantity > product['stock']:
        raise ValueError('الكمية المطلوبة أكبر من المتاح')
    return product, quantity


def apply_verified_catalog_prices(db, filename='verified-market-prices-20261013.json.gz'):
    """Fill existing unpriced catalog rows from exact source matches, once per batch."""
    price_file = ROOT / filename
    if not price_file.is_file():
        return
    try:
        raw = price_file.read_bytes()
        batch = json.loads(gzip.decompress(raw))
        if not isinstance(batch, list):
            raise ValueError('Expected a product price list')
        key = 'matched-market-prices-20261013-' + hashlib.sha256(raw).hexdigest()[:16]
        if db.execute('SELECT 1 FROM catalog_imports WHERE key=?', (key,)).fetchone():
            return
        validated = []
        seen = set()
        for item in batch:
            pid = int(item['id'])
            price = Decimal(str(item['price']))
            if pid in seen or pid <= 0 or not price.is_finite() or not 0 < price <= 10000000:
                raise ValueError('Invalid or duplicate product price')
            if price != price.quantize(Decimal('0.01')):
                raise ValueError('Price must have at most two decimal places')
            if not isinstance(item.get('name'), str) or not isinstance(item.get('category'), str):
                raise ValueError('Missing product identity')
            source = urlparse(item['source'])
            if source.scheme != 'https' or source.hostname not in ('www.carrefouregypt.com', 'elsaeedpharmacyeg.com', 'www.bloompharmacy.com'):
                raise ValueError('Unexpected price source')
            if item.get('observed_on') != '2026-10-13':
                raise ValueError('Missing observation date')
            basis = item.get('weight_basis_kg')
            if basis is not None:
                basis = Decimal(str(basis))
                if not basis.is_finite() or not 0 < basis <= 100000:
                    raise ValueError('Invalid price weight basis')
                basis = float(basis)
            seen.add(pid)
            validated.append((item, format(price, '.2f'), basis))
    except (ValueError, TypeError, KeyError, OSError, EOFError, InvalidOperation) as error:
        print('Catalog price batch skipped: ' + str(error))
        return
    db.execute('SAVEPOINT verified_catalog_prices')
    try:
        db.execute('CREATE TABLE IF NOT EXISTS product_price_import_history (import_key TEXT NOT NULL, product_id INTEGER NOT NULL, name TEXT NOT NULL, old_price REAL NOT NULL, new_price REAL NOT NULL, source TEXT NOT NULL, observed_on TEXT NOT NULL, applied_at TEXT NOT NULL, PRIMARY KEY(import_key,product_id))')
        applied = 0
        for item, price, basis in validated:
            product = db.execute('SELECT id,name,category,price,price_pending FROM products WHERE id=?', (item['id'],)).fetchone()
            if not product or product['name'] != item['name'] or product['category'] != item['category']:
                continue
            if product['price'] != 0 or not product['price_pending']:
                continue
            changed = db.execute('UPDATE products SET price=?,price_pending=0,price_basis_weight_kg=? WHERE id=? AND name=? AND category=? AND price=0 AND price_pending=1', (price,basis,item['id'],item['name'],item['category'])).rowcount
            if changed:
                db.execute('INSERT INTO product_price_import_history VALUES (?,?,?,?,?,?,?,?)', (key,item['id'],item['name'],product['price'],price,item['source'],item['observed_on'],now()))
                applied += 1
        db.execute('INSERT INTO catalog_imports VALUES (?,?)', (key,now()))
        db.execute('RELEASE verified_catalog_prices')
        print('Matched catalog prices applied: ' + str(applied) + ' existing products')
    except (sqlite3.Error, ValueError, TypeError) as error:
        db.execute('ROLLBACK TO verified_catalog_prices')
        db.execute('RELEASE verified_catalog_prices')
        print('Catalog price update rolled back: ' + str(error))


def init():
    with connect() as db:
        # Readers must not block discount/settings writes during dashboard refreshes.
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS notification_audio (id TEXT PRIMARY KEY, name TEXT NOT NULL, audio BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS area_fees (area TEXT PRIMARY KEY, fee REAL NOT NULL CHECK(fee>=0));
        CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT UNIQUE NOT NULL, role TEXT NOT NULL, salt TEXT NOT NULL, password_hash TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS login_attempts (phone TEXT NOT NULL, remote TEXT NOT NULL, attempts INTEGER NOT NULL, blocked_until INTEGER NOT NULL, PRIMARY KEY(phone,remote));
        CREATE TABLE IF NOT EXISTS products (id INTEGER PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL, price REAL NOT NULL CHECK(price >= 0), stock INTEGER NOT NULL CHECK(stock >= 0), image TEXT DEFAULT '', active INTEGER DEFAULT 1, requires_prescription INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS categories (name TEXT PRIMARY KEY, active INTEGER NOT NULL DEFAULT 1, sort_order INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS services (key TEXT PRIMARY KEY, name TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS merchants (id INTEGER PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL, area TEXT NOT NULL, address TEXT NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL, active INTEGER NOT NULL DEFAULT 1, image TEXT NOT NULL DEFAULT '', deleted INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS order_declines (order_id INTEGER NOT NULL, driver_id INTEGER NOT NULL, PRIMARY KEY(order_id,driver_id));
        CREATE TABLE IF NOT EXISTS order_offer_timeouts (order_id INTEGER NOT NULL REFERENCES orders(id), driver_id INTEGER NOT NULL REFERENCES drivers(id), retry_after INTEGER NOT NULL, PRIMARY KEY(order_id,driver_id));
        CREATE TABLE IF NOT EXISTS drivers (id INTEGER PRIMARY KEY, user_id INTEGER UNIQUE REFERENCES users(id), name TEXT NOT NULL, phone TEXT DEFAULT '', area TEXT NOT NULL, available INTEGER DEFAULT 1, lat REAL, lon REAL, location_at TEXT);
        CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id), client_request_id TEXT, kind TEXT NOT NULL, customer TEXT NOT NULL, phone TEXT NOT NULL, area TEXT NOT NULL, address TEXT NOT NULL, details TEXT DEFAULT '', vehicle TEXT DEFAULT '', pickup TEXT DEFAULT '', destination TEXT DEFAULT '', payment TEXT NOT NULL, proof TEXT DEFAULT '', reference TEXT DEFAULT '', prescription TEXT DEFAULT '', medicine_review INTEGER DEFAULT 0, cash_collected INTEGER DEFAULT 0, cash_settled INTEGER DEFAULT 0, payment_status TEXT NOT NULL, status TEXT NOT NULL, total REAL NOT NULL DEFAULT 0, delivery_fee REAL NOT NULL DEFAULT 0, quote_accepted INTEGER DEFAULT 0, driver_id INTEGER REFERENCES drivers(id), pickup_photo TEXT NOT NULL DEFAULT '', delivery_photo TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS order_items (order_id INTEGER REFERENCES orders(id), product_id INTEGER REFERENCES products(id), name TEXT NOT NULL, quantity INTEGER NOT NULL, unit_price REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS order_messages (id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id), driver_id INTEGER NOT NULL REFERENCES drivers(id), sender_id INTEGER NOT NULL REFERENCES users(id), request_id TEXT NOT NULL, body TEXT NOT NULL, at TEXT NOT NULL, UNIQUE(sender_id,request_id));
        CREATE INDEX IF NOT EXISTS order_messages_order_id ON order_messages(order_id,id);
        CREATE INDEX IF NOT EXISTS order_messages_thread ON order_messages(order_id,driver_id,id);
        CREATE TABLE IF NOT EXISTS order_calls (id TEXT PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id), driver_id INTEGER NOT NULL REFERENCES drivers(id), customer_id INTEGER NOT NULL REFERENCES users(id), caller_id INTEGER NOT NULL REFERENCES users(id), status TEXT NOT NULL, offer TEXT NOT NULL, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS order_calls_order_status ON order_calls(order_id,status,created_at);
        CREATE TABLE IF NOT EXISTS order_call_signals (id INTEGER PRIMARY KEY, call_id TEXT NOT NULL REFERENCES order_calls(id) ON DELETE CASCADE, sender_id INTEGER NOT NULL REFERENCES users(id), kind TEXT NOT NULL, payload TEXT NOT NULL, at INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS order_call_signals_thread ON order_call_signals(call_id,id);
        CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, order_id INTEGER REFERENCES orders(id), action TEXT NOT NULL, at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS cancelled_trip_checks (
            order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
            driver_id INTEGER NOT NULL REFERENCES drivers(id) ON DELETE CASCADE,
            reason TEXT NOT NULL, since REAL NOT NULL, seen REAL, distance_m INTEGER, accuracy_m INTEGER,
            reviewed INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(order_id,driver_id));
        CREATE INDEX IF NOT EXISTS trip_checks_by_driver ON cancelled_trip_checks(driver_id,since);
        CREATE TABLE IF NOT EXISTS driver_announcements (
            id INTEGER PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, body TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS driver_announcement_inbox (
            driver_id INTEGER NOT NULL REFERENCES drivers(id) ON DELETE CASCADE,
            announcement_id INTEGER NOT NULL REFERENCES driver_announcements(id) ON DELETE CASCADE,
            read_at TEXT, PRIMARY KEY(driver_id,announcement_id));
        CREATE TABLE IF NOT EXISTS driver_trip_points (driver_id INTEGER NOT NULL, order_id INTEGER NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL, at TEXT NOT NULL, PRIMARY KEY(driver_id,order_id));
        CREATE TABLE IF NOT EXISTS driver_distance_daily (driver_id INTEGER NOT NULL, day TEXT NOT NULL, meters REAL NOT NULL DEFAULT 0, PRIMARY KEY(driver_id,day));
        """)
        db.execute('DELETE FROM cancelled_trip_checks WHERE since < ?', (time.time()-TRIP_CHECK_RETENTION,))
        # Customer and driver sessions stay valid until explicit logout. This
        # also migrates sessions created before persistent sessions were enabled.
        db.execute("UPDATE sessions SET expires=0 WHERE user_id IN (SELECT id FROM users WHERE role IN ('customer','driver'))")
        # Revoke every pre-hardening admin session once, including sessions on
        # devices the owner no longer controls. The marker prevents logouts on restarts.
        session_lock_key = 'owner-only-session-reset-20261017-v1'
        if not db.execute('SELECT 1 FROM settings WHERE key=?',(session_lock_key,)).fetchone():
            db.execute("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE role='admin')")
            db.execute("INSERT INTO settings(key,value) VALUES (?,?)",(session_lock_key,'completed'))
        security_lock_key='owner-security-key-enrollment-reset-20261017-v1'
        if not db.execute('SELECT 1 FROM settings WHERE key=?',(security_lock_key,)).fetchone():
            db.execute("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE role='admin')")
            db.execute("INSERT INTO settings(key,value) VALUES (?,?)",(security_lock_key,'completed'))
        for table in ('categories','products'):
            if 'deleted' not in {r['name'] for r in db.execute(f'PRAGMA table_info({table})')}:
                db.execute(f'ALTER TABLE {table} ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0')
        if 'image' not in {r['name'] for r in db.execute('PRAGMA table_info(merchants)')}:
            db.execute("ALTER TABLE merchants ADD COLUMN image TEXT NOT NULL DEFAULT ''")
        merchant_columns = {r['name'] for r in db.execute('PRAGMA table_info(merchants)')}
        for column in ('opens_at', 'closes_at'):
            if column not in merchant_columns:
                db.execute(f"ALTER TABLE merchants ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
        db.execute('CREATE TABLE IF NOT EXISTS category_deletion_log (id INTEGER PRIMARY KEY,category TEXT NOT NULL,product_count INTEGER NOT NULL,admin_id INTEGER NOT NULL,at TEXT NOT NULL)')
        db.execute("""CREATE TABLE IF NOT EXISTS app_terms_acceptances (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            version TEXT NOT NULL, accepted_at TEXT NOT NULL,
            PRIMARY KEY (user_id, version)
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS merchant_terms_login_receipts (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            merchant_id INTEGER NOT NULL REFERENCES merchants(id),
            version TEXT NOT NULL,
            accepted_at TEXT NOT NULL
        )""")
        db.execute('CREATE INDEX IF NOT EXISTS merchant_terms_login_lookup ON merchant_terms_login_receipts(merchant_id,accepted_at)')
        init_features(db)
        init_wallet_controls(db)
        db.execute('CREATE TABLE IF NOT EXISTS staff_members (user_id INTEGER PRIMARY KEY REFERENCES users(id), permissions TEXT NOT NULL, created_by INTEGER NOT NULL REFERENCES users(id))')
        if not db.execute("SELECT 1 FROM settings WHERE key='wallet'").fetchone():
            db.executemany("INSERT INTO settings VALUES (?,?)", [("wallet", os.environ.get('WALLAHA_WALLET','')), ("whatsapp", os.environ.get('WALLAHA_WHATSAPP','')), ("delivery_fee", "20")])
        db.execute("INSERT OR IGNORE INTO settings VALUES ('per_km_rate','')")
        for pricing_key,default_value in (('delivery_base_km','3'),('delivery_base_fee',''),('delivery_extra_rate','')):
            db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES (?,?)",(pricing_key,default_value))
        legacy_rate=db.execute("SELECT value FROM settings WHERE key='per_km_rate'").fetchone()[0]
        if legacy_rate:
            current=dict(db.execute("SELECT key,value FROM settings WHERE key IN ('delivery_base_fee','delivery_extra_rate')"))
            if not current.get('delivery_base_fee') and not current.get('delivery_extra_rate'):
                legacy=Decimal(legacy_rate)
                db.execute("UPDATE settings SET value=? WHERE key='delivery_base_fee'",(str((legacy*Decimal('3')).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)),))
                db.execute("UPDATE settings SET value=? WHERE key='delivery_extra_rate'",(str(legacy.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)),))
            db.execute("UPDATE settings SET value='' WHERE key='per_km_rate'")
        seed_parcel_rate(db)
        db.execute("INSERT OR IGNORE INTO settings VALUES ('quote_secret',?)",(secrets.token_hex(32),))
        # Reversible; no merchant or product is deleted or repriced in storage.
        db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES ('temporary_market_mode','1')")
        for commission_key in ('products','delivery','custom',*RIDE_RATE_KEYS.values()):
            db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES (?,?)",('commission_'+commission_key,'0'))
        for ride_key in RIDE_RATE_KEYS.values():
            db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES (?,?)",(ride_key+'_base_km','3'))
            db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES (?,?)",(ride_key+'_base',''))
            db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES (?,?)",(ride_key+'_extra',''))
        for table,column,definition in [('orders','additional_fee','REAL NOT NULL DEFAULT 0'),('orders','route_km','REAL'),('orders','km_rate','REAL'),('orders','km_base_km','REAL'),('orders','km_base_fee','REAL'),('orders','pickup_photo',"TEXT NOT NULL DEFAULT ''"),('orders','delivery_photo',"TEXT NOT NULL DEFAULT ''"),('orders','return_photo',"TEXT NOT NULL DEFAULT ''"),('merchants','deleted','INTEGER NOT NULL DEFAULT 0'),('merchants','product_discount_percent','INTEGER NOT NULL DEFAULT 0'),('merchants','product_discount_ids','TEXT'),('products','price_pending','INTEGER NOT NULL DEFAULT 0'),('products','price_basis_weight_kg','REAL'),('products','offer_pack','INTEGER NOT NULL DEFAULT 0'),('order_items','unit',"TEXT NOT NULL DEFAULT 'قطعة'"),('order_items','stock_quantity','REAL'),('order_items','requested_amount','REAL')]:
            if column not in {x['name'] for x in db.execute(f'PRAGMA table_info({table})')}:
                db.execute(f'ALTER TABLE {table} ADD COLUMN {column} {definition}')
        if 'strips_per_box' not in {x['name'] for x in db.execute('PRAGMA table_info(products)')}:
            db.execute('ALTER TABLE products ADD COLUMN strips_per_box INTEGER NOT NULL DEFAULT 0 CHECK(strips_per_box BETWEEN 0 AND 1000)')
        if 'min_weight_grams' not in {x['name'] for x in db.execute('PRAGMA table_info(products)')}:
            db.execute('ALTER TABLE products ADD COLUMN min_weight_grams INTEGER NOT NULL DEFAULT 0 CHECK(min_weight_grams BETWEEN 0 AND 100000000)')
        if 'sale_step_grams' not in {x['name'] for x in db.execute('PRAGMA table_info(products)')}:
            db.execute('ALTER TABLE products ADD COLUMN sale_step_grams INTEGER CHECK(sale_step_grams BETWEEN 0 AND 100000)')
        if 'store_section' not in {x['name'] for x in db.execute('PRAGMA table_info(products)')}:
            db.execute("ALTER TABLE products ADD COLUMN store_section TEXT NOT NULL DEFAULT ''")
        if 'image_credit' not in {x['name'] for x in db.execute('PRAGMA table_info(products)')}:
            db.execute("ALTER TABLE products ADD COLUMN image_credit TEXT NOT NULL DEFAULT ''")
        if 'line_cents' not in {x['name'] for x in db.execute('PRAGMA table_info(order_items)')}:
            db.execute('ALTER TABLE order_items ADD COLUMN line_cents INTEGER')
        for column,definition in [('driver_earning_cents' ,'INTEGER NOT NULL DEFAULT 0'),('driver_earning_paid','INTEGER NOT NULL DEFAULT 0'),('commission_percent','REAL NOT NULL DEFAULT 0'),('commission_cents','INTEGER NOT NULL DEFAULT 0'),('commission_locked','INTEGER NOT NULL DEFAULT 0')]:
            if column not in {x['name'] for x in db.execute('PRAGMA table_info(orders)')}:
                db.execute(f'ALTER TABLE orders ADD COLUMN {column} {definition}')
        user_columns={x['name'] for x in db.execute('PRAGMA table_info(users)')}
        if 'username' not in user_columns:
            db.execute('ALTER TABLE users ADD COLUMN username TEXT')
        if 'security_salt' not in user_columns:
            db.execute('ALTER TABLE users ADD COLUMN security_salt TEXT')
        if 'security_hash' not in user_columns:
            db.execute('ALTER TABLE users ADD COLUMN security_hash TEXT')
        db.execute('CREATE TABLE IF NOT EXISTS driver_shifts (id INTEGER PRIMARY KEY,driver_id INTEGER NOT NULL REFERENCES drivers(id),selfie TEXT NOT NULL,started_at TEXT NOT NULL,ended_at TEXT)')
        for table,column,definition in [('drivers','identity_blocked_shift','INTEGER'),('driver_shifts','review_status',"TEXT NOT NULL DEFAULT 'pending'"),('driver_shifts','reviewed_at','TEXT'),('driver_shifts','reviewed_by','INTEGER'),('driver_shifts','restored_at','TEXT')]:
            if column not in {r['name'] for r in db.execute('PRAGMA table_info('+table+')')}: db.execute('ALTER TABLE '+table+' ADD COLUMN '+column+' '+definition)
        db.execute('CREATE UNIQUE INDEX IF NOT EXISTS driver_one_open_shift ON driver_shifts(driver_id) WHERE ended_at IS NULL')
        db.execute('CREATE INDEX IF NOT EXISTS driver_shift_history ON driver_shifts(driver_id,id)')
        for column,definition in [('extra_hours','INTEGER NOT NULL DEFAULT 0'),('auto_ended','INTEGER NOT NULL DEFAULT 0'),('duration_hours','INTEGER NOT NULL DEFAULT 12 CHECK(duration_hours IN (8,12))'),('second_selfie','TEXT'),('second_photo_at','TEXT'),('second_review_status',"TEXT NOT NULL DEFAULT 'pending'"),('second_reviewed_at','TEXT')]:
            if column not in {r['name'] for r in db.execute('PRAGMA table_info(driver_shifts)')}:
                db.execute('ALTER TABLE driver_shifts ADD COLUMN '+column+' '+definition)
        db.execute('CREATE TABLE IF NOT EXISTS featured_rewards (id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),kind TEXT NOT NULL,amount_cents INTEGER NOT NULL CHECK(amount_cents>0),created_at TEXT NOT NULL,used_order_id INTEGER REFERENCES orders(id))')
        db.execute('CREATE INDEX IF NOT EXISTS featured_rewards_available ON featured_rewards(user_id,kind,used_order_id)')
        db.execute('CREATE INDEX IF NOT EXISTS order_items_order_lookup ON order_items(order_id)')
        db.execute('CREATE INDEX IF NOT EXISTS events_order_lookup ON events(order_id,id)')
        db.execute('CREATE INDEX IF NOT EXISTS orders_customer_status ON orders(user_id,status)')
        db.execute("CREATE INDEX IF NOT EXISTS driver_current_orders ON orders(driver_id,id) WHERE status NOT IN ('delivered','cancelled','returned')")
        db.execute('CREATE INDEX IF NOT EXISTS orders_driver_status ON orders(driver_id,status)')
        db.execute("CREATE INDEX IF NOT EXISTS orders_dispatch_status ON orders(status)")
        db.execute("CREATE INDEX IF NOT EXISTS ratings_target_lookup ON ratings(target_id)")
        db.execute("""CREATE TABLE IF NOT EXISTS store_groups (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
            active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)))""")
        db.execute("""CREATE TABLE IF NOT EXISTS store_group_members (
            group_id INTEGER NOT NULL REFERENCES store_groups(id) ON DELETE CASCADE,
            merchant_id INTEGER NOT NULL REFERENCES merchants(id) ON DELETE CASCADE,
            PRIMARY KEY (group_id,merchant_id))""")
        db.execute("CREATE INDEX IF NOT EXISTS store_group_members_merchant ON store_group_members(merchant_id)")
        db.execute("CREATE TABLE IF NOT EXISTS banner_settings (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, offers TEXT NOT NULL)")
        db.execute("INSERT OR IGNORE INTO banner_settings VALUES (1,0,'[]')")
        init_banner_images(db)
        db.execute("""CREATE TABLE IF NOT EXISTS merchant_offers (
            product_id INTEGER PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
            merchant_id INTEGER NOT NULL REFERENCES merchants(id) ON DELETE CASCADE,
            title TEXT NOT NULL, detail TEXT NOT NULL, updated_at TEXT NOT NULL
        )""")
        if 'image' not in {column['name'] for column in db.execute('PRAGMA table_info(merchant_offers)')}:
            db.execute("ALTER TABLE merchant_offers ADD COLUMN image TEXT NOT NULL DEFAULT ''")
        if 'publication_id' not in {column['name'] for column in db.execute('PRAGMA table_info(merchant_offers)')}:
            db.execute("ALTER TABLE merchant_offers ADD COLUMN publication_id TEXT NOT NULL DEFAULT ''")
        if 'slot' not in {column['name'] for column in db.execute('PRAGMA table_info(merchant_offers)')}:
            db.execute("ALTER TABLE merchant_offers ADD COLUMN slot INTEGER NOT NULL DEFAULT 0 CHECK(slot BETWEEN 0 AND 2)")
        chat_notifications.init_tables(db)

        if 'featured' not in {r['name'] for r in db.execute('PRAGMA table_info(drivers)')}:
            db.execute('ALTER TABLE drivers ADD COLUMN featured INTEGER NOT NULL DEFAULT 0')
        user_columns={r['name'] for r in db.execute('PRAGMA table_info(users)')}
        if 'featured' not in user_columns:
            db.execute('ALTER TABLE users ADD COLUMN featured INTEGER NOT NULL DEFAULT 0')
        for column in ('shipping_discount_cents','order_discount_cents'):
            if column not in user_columns:
                db.execute('ALTER TABLE users ADD COLUMN '+column+' INTEGER NOT NULL DEFAULT 0')
        for table, columns in [('users', ('shipping_discount_reason', 'order_discount_reason')),
                               ('featured_rewards', ('reason',)), ('orders', ('discount_reason',))]:
            existing = {r['name'] for r in db.execute(f'PRAGMA table_info({table})')}
            for column in columns:
                if column not in existing:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
        if 'welcome_shipping_percent' not in user_columns:
            db.execute('ALTER TABLE users ADD COLUMN welcome_shipping_percent REAL NOT NULL DEFAULT 0')
        if 'welcome_shipping_orders' not in user_columns:
            db.execute('ALTER TABLE users ADD COLUMN welcome_shipping_orders INTEGER NOT NULL DEFAULT 0')
        if 'welcome_shipping_used' not in {r['name'] for r in db.execute('PRAGMA table_info(orders)')}:
            db.execute('ALTER TABLE orders ADD COLUMN welcome_shipping_used INTEGER NOT NULL DEFAULT 0')
        db.execute("CREATE INDEX IF NOT EXISTS orders_welcome_shipping ON orders(user_id) WHERE welcome_shipping_used=1")
        if 'customer_tier_last_reward_orders' not in user_columns:
            db.execute('ALTER TABLE users ADD COLUMN customer_tier_last_reward_orders INTEGER NOT NULL DEFAULT 0')
        if 'tier_reward_base' not in {r['name'] for r in db.execute('PRAGMA table_info(orders)')}:
            db.execute('ALTER TABLE orders ADD COLUMN tier_reward_base INTEGER')
        # Return one-time promotions attached to cancelled orders, including older cancellations.
        db.execute("UPDATE featured_rewards SET used_order_id=NULL WHERE kind IN ('discount','customer_shipping','customer_order') AND used_order_id IN (SELECT id FROM orders WHERE status='cancelled')")
        db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('return_percent','50')")
        for name,definition in [('return_percent','REAL'),('return_fee','REAL NOT NULL DEFAULT 0'),('delivery_failure_reason','TEXT')]:
            if name not in {r['name'] for r in db.execute('PRAGMA table_info(orders)')}:
                db.execute(f'ALTER TABLE orders ADD COLUMN {name} {definition}')
        if 'original_delivery_fee' not in {r['name'] for r in db.execute('PRAGMA table_info(orders)')}:
            db.execute('ALTER TABLE orders ADD COLUMN original_delivery_fee REAL')
        if 'discount_cents' not in {r['name'] for r in db.execute('PRAGMA table_info(orders)')}:
            db.execute('ALTER TABLE orders ADD COLUMN discount_cents INTEGER NOT NULL DEFAULT 0')
        db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES ('featured_min_order','35'),('customer_tier_threshold','0'),('customer_tier_percent','0'),('customer_tier_scope','shipping'),('welcome_shipping_percent','0'),('welcome_shipping_orders','0')")
        for field in ('gps_accuracy','gps_measured_ms'):
            if field not in {x['name'] for x in db.execute('PRAGMA table_info(drivers)')}:
                db.execute(f'ALTER TABLE drivers ADD COLUMN {field} REAL')
        if 'break_until' not in {x['name'] for x in db.execute('PRAGMA table_info(drivers)')}:
            db.execute('ALTER TABLE drivers ADD COLUMN break_until INTEGER NOT NULL DEFAULT 0')
        if 'photo' not in {x['name'] for x in db.execute('PRAGMA table_info(drivers)')}:
            db.execute("ALTER TABLE drivers ADD COLUMN photo TEXT NOT NULL DEFAULT ''")
        if 'vehicle_type' not in {x['name'] for x in db.execute('PRAGMA table_info(drivers)')}:
            db.execute("ALTER TABLE drivers ADD COLUMN vehicle_type TEXT NOT NULL DEFAULT 'موتوسيكل'")
        db.execute('CREATE UNIQUE INDEX IF NOT EXISTS users_username_unique ON users(username) WHERE username IS NOT NULL')
        if not db.execute("SELECT 1 FROM users WHERE username='owner'").fetchone():
            db.execute("UPDATE users SET username='owner' WHERE role='admin' AND username IS NULL")
        db.execute("INSERT OR IGNORE INTO services(key,name) VALUES ('products','المنتجات'),('delivery','توصيل أوردر'),('ride_tuktuk','مشوار توك توك'),('ride_motorbike','مشوار موتوسيكل'),('ride_car','مشوار سيارة'),('ride_microbus','مشوار ميكروباص'),('ride_bicycle','مشوار عجلة'),('ride_scooter','مشوار سكوتر')")
        db.executemany('INSERT OR IGNORE INTO categories(name,sort_order) VALUES (?,?)', [(name,i) for i,name in enumerate(('سوبر ماركت','مطاعم','خضار','أدوية','مخبوزات وعيش','أخرى'))])
        db.execute('INSERT OR IGNORE INTO categories(name,sort_order) SELECT DISTINCT category,100 FROM products')
        if 'quote_accepted' not in {x['name'] for x in db.execute('PRAGMA table_info(orders)')}:
            db.execute('ALTER TABLE orders ADD COLUMN quote_accepted INTEGER DEFAULT 0')
            db.execute("UPDATE orders SET quote_accepted=1 WHERE kind='products' OR status NOT IN ('awaiting_quote','payment_review')")
        order_columns={x['name'] for x in db.execute('PRAGMA table_info(orders)')}
        if 'temporary_market' not in order_columns:
            db.execute('ALTER TABLE orders ADD COLUMN temporary_market INTEGER NOT NULL DEFAULT 0')
        if 'products_quote' not in order_columns:
            db.execute('ALTER TABLE orders ADD COLUMN products_quote REAL')
        for table,column,definition in [('products','requires_prescription','INTEGER DEFAULT 0'),('orders','client_request_id','TEXT'),('orders','prescription',"TEXT DEFAULT ''"),('orders','prescription_only','INTEGER NOT NULL DEFAULT 0'),('orders','pharmacy_reply','TEXT'),('orders','medicine_review','INTEGER DEFAULT 0'),('orders','cash_collected','INTEGER DEFAULT 0'),('orders','cash_settled','INTEGER DEFAULT 0')]:
            if column not in {x['name'] for x in db.execute(f'PRAGMA table_info({table})')}:
                db.execute(f'ALTER TABLE {table} ADD COLUMN {column} {definition}')
        if 'service_key' not in {x['name'] for x in db.execute('PRAGMA table_info(orders)')}:
            db.execute("ALTER TABLE orders ADD COLUMN service_key TEXT DEFAULT ''")
        for column,definition in [('shop_anywhere','INTEGER NOT NULL DEFAULT 0'),('delivery_admin_id','INTEGER')]:
            if column not in {x['name'] for x in db.execute('PRAGMA table_info(orders)')}:
                db.execute(f'ALTER TABLE orders ADD COLUMN {column} {definition}')
        for column in ('shipment_type','shipment_other','sender_name','sender_phone','recipient_name','recipient_phone'):
            if column not in {x['name'] for x in db.execute('PRAGMA table_info(orders)')}:
                db.execute(f"ALTER TABLE orders ADD COLUMN {column} TEXT DEFAULT ''")
        for column in ('latitude','longitude'):
            if column not in {x['name'] for x in db.execute('PRAGMA table_info(orders)')}:
                db.execute(f'ALTER TABLE orders ADD COLUMN {column} REAL')
        db.execute('CREATE TABLE IF NOT EXISTS merchant_accounts (merchant_id INTEGER PRIMARY KEY REFERENCES merchants(id), user_id INTEGER UNIQUE NOT NULL REFERENCES users(id))')
        init_admin_catalog_revision(db)
        init_customer_live_sync(db)
        db.execute('''CREATE TABLE IF NOT EXISTS store_unavailable (
            order_id INTEGER PRIMARY KEY REFERENCES orders(id),
            item_id INTEGER NOT NULL, revision TEXT NOT NULL
        )''')
        db.execute('CREATE TABLE IF NOT EXISTS merchant_handoffs (order_id INTEGER PRIMARY KEY REFERENCES orders(id), secret TEXT NOT NULL, verified_driver_id INTEGER REFERENCES drivers(id))')
        db.execute('''CREATE TRIGGER IF NOT EXISTS merchant_handoff_driver_changed
            AFTER UPDATE OF driver_id ON orders WHEN OLD.driver_id IS NOT NEW.driver_id
            BEGIN UPDATE merchant_handoffs SET verified_driver_id=NULL,secret=lower(hex(randomblob(32))) WHERE order_id=NEW.id; END''')
        db.execute('''CREATE TABLE IF NOT EXISTS order_pickups (
            order_id INTEGER NOT NULL REFERENCES orders(id), merchant_id INTEGER NOT NULL REFERENCES merchants(id),
            position INTEGER NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL, secret TEXT,
            verified_driver_id INTEGER REFERENCES drivers(id), photo TEXT, collected_at TEXT,
            PRIMARY KEY(order_id, merchant_id), UNIQUE(order_id, position)
        )''')
        db.execute('CREATE INDEX IF NOT EXISTS order_pickups_merchant ON order_pickups(merchant_id,order_id)')
        db.execute('''CREATE TRIGGER IF NOT EXISTS order_pickups_driver_changed
            AFTER UPDATE OF driver_id ON orders WHEN OLD.driver_id IS NOT NEW.driver_id
            BEGIN UPDATE order_pickups SET secret=lower(hex(randomblob(32)))
            WHERE order_id=NEW.id AND secret IS NOT NULL AND verified_driver_id IS NULL; END''')
        db.execute('''CREATE VIEW IF NOT EXISTS merchant_order_pickups AS
            SELECT order_id,merchant_id,secret,verified_driver_id,collected_at,1 AS combined FROM order_pickups
            UNION ALL
            SELECT o.id,o.merchant_id,h.secret,h.verified_driver_id,NULL,0
            FROM orders o LEFT JOIN merchant_handoffs h ON h.order_id=o.id
            WHERE o.kind='products' AND NOT o.shop_anywhere AND o.merchant_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM order_pickups WHERE order_id=o.id)''')
        if 'pickup_merchant_id' not in {x['name'] for x in db.execute('PRAGMA table_info(order_items)')}:
            db.execute('ALTER TABLE order_items ADD COLUMN pickup_merchant_id INTEGER REFERENCES merchants(id)')
        if 'extra_pickup_cents' not in {x['name'] for x in db.execute('PRAGMA table_info(orders)')}:
            db.execute('ALTER TABLE orders ADD COLUMN extra_pickup_cents INTEGER NOT NULL DEFAULT 0')
        if 'merchant_id' not in {x['name'] for x in db.execute('PRAGMA table_info(products)')}:
            db.execute('ALTER TABLE products ADD COLUMN merchant_id INTEGER REFERENCES merchants(id)')
        init_menu_versions(db)
        db.execute('CREATE INDEX IF NOT EXISTS store_products_lookup ON products(merchant_id, id) WHERE NOT deleted')
        for column,definition in [('merchant_id','INTEGER REFERENCES merchants(id)'),('pickup_lat','REAL'),('pickup_lon','REAL'),('offer_until','INTEGER')]:
            if column not in {x['name'] for x in db.execute('PRAGMA table_info(orders)')}:
                db.execute(f'ALTER TABLE orders ADD COLUMN {column} {definition}')
        db.execute('CREATE INDEX IF NOT EXISTS orders_dispatch_lookup ON orders(status,offer_until)')
        db.execute("CREATE INDEX IF NOT EXISTS orders_merchant_status ON orders(merchant_id,status) WHERE kind='products' AND NOT shop_anywhere")
        if 'payment_channel' not in {row['name'] for row in db.execute('PRAGMA table_info(orders)')}:
            db.execute("ALTER TABLE orders ADD COLUMN payment_channel TEXT NOT NULL DEFAULT ''")
        if 'order_number' not in {row['name'] for row in db.execute('PRAGMA table_info(orders)')}:
            db.execute('ALTER TABLE orders ADD COLUMN order_number INTEGER')
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS active_orders_unique_number ON orders(order_number) "
                   "WHERE order_number IS NOT NULL AND status NOT IN ('delivered','cancelled','returned')")
        db.execute('CREATE INDEX IF NOT EXISTS orders_number_lookup ON orders(order_number)')
        db.execute('DROP INDEX IF EXISTS orders_unique_number')
        db.execute('CREATE UNIQUE INDEX IF NOT EXISTS orders_request_once ON orders(user_id,client_request_id) WHERE client_request_id IS NOT NULL')
        db.executemany('INSERT OR IGNORE INTO area_fees(area,fee) VALUES (?,?)', [(area,20) for area in AREAS])
        if 'catalog_preview' not in {x['name'] for x in db.execute('PRAGMA table_info(products)')}:
            db.execute('ALTER TABLE products ADD COLUMN catalog_preview INTEGER NOT NULL DEFAULT 0')
        db.execute('CREATE TABLE IF NOT EXISTS catalog_imports (key TEXT PRIMARY KEY, imported_at TEXT NOT NULL)')
        if not db.execute("SELECT 1 FROM catalog_imports WHERE key='delivery-service-restored-v1'").fetchone():
            db.execute("UPDATE services SET active=1 WHERE key='delivery'")
            db.execute("INSERT INTO catalog_imports VALUES ('delivery-service-restored-v1',?)",(now(),))
        if not db.execute("SELECT 1 FROM catalog_imports WHERE key='starter-catalog-v1'").fetchone():
            db.execute("INSERT OR IGNORE INTO categories(name,sort_order) VALUES ('لحوم ودواجن',6)")
            starter_catalog = [('سوبر ماركت', 'أرز مصري — 1 كجم'), ('سوبر ماركت', 'أرز بسمتي — 1 كجم'), ('سوبر ماركت', 'أرز مصري — 5 كجم'), ('سوبر ماركت', 'سكر أبيض — 1 كجم'), ('سوبر ماركت', 'دقيق أبيض — 1 كجم'), ('سوبر ماركت', 'دقيق قمح كامل — 1 كجم'), ('سوبر ماركت', 'مكرونة قلم — 400 جم'), ('سوبر ماركت', 'مكرونة سباجيتي — 400 جم'), ('سوبر ماركت', 'مكرونة خواتم — 400 جم'), ('سوبر ماركت', 'مكرونة لسان عصفور — 400 جم'), ('سوبر ماركت', 'شعرية — 400 جم'), ('سوبر ماركت', 'نودلز سريعة التحضير — عبوة'), ('سوبر ماركت', 'عدس أصفر — 500 جم'), ('سوبر ماركت', 'عدس بجبة — 500 جم'), ('سوبر ماركت', 'فول جاف — 500 جم'), ('سوبر ماركت', 'فاصوليا بيضاء — 500 جم'), ('سوبر ماركت', 'لوبيا جافة — 500 جم'), ('سوبر ماركت', 'حمص جاف — 500 جم'), ('سوبر ماركت', 'فشار — 500 جم'), ('سوبر ماركت', 'برغل — 500 جم'), ('سوبر ماركت', 'شوفان — 500 جم'), ('سوبر ماركت', 'زيت عباد الشمس — 1 لتر'), ('سوبر ماركت', 'زيت ذرة — 1 لتر'), ('سوبر ماركت', 'زيت خليط — 1 لتر'), ('سوبر ماركت', 'زيت زيتون — 250 مل'), ('سوبر ماركت', 'سمن نباتي — 700 جم'), ('سوبر ماركت', 'سمن بلدي — 500 جم'), ('سوبر ماركت', 'زبدة — 200 جم'), ('سوبر ماركت', 'صلصة طماطم — 300 جم'), ('سوبر ماركت', 'خل أبيض — 1 لتر'), ('سوبر ماركت', 'ملح طعام — 1 كجم'), ('سوبر ماركت', 'فلفل أسود — 50 جم'), ('سوبر ماركت', 'كمون — 50 جم'), ('سوبر ماركت', 'كزبرة جافة — 50 جم'), ('سوبر ماركت', 'كركم — 50 جم'), ('سوبر ماركت', 'قرفة — 50 جم'), ('سوبر ماركت', 'شطة — 50 جم'), ('سوبر ماركت', 'بهارات مشكلة — 50 جم'), ('سوبر ماركت', 'بيكنج بودر — ظرف'), ('سوبر ماركت', 'فانيليا — ظرف'), ('سوبر ماركت', 'خميرة جافة — ظرف'), ('سوبر ماركت', 'شاي أسود — 250 جم'), ('سوبر ماركت', 'شاي أخضر — 25 كيس'), ('سوبر ماركت', 'قهوة تركية — 200 جم'), ('سوبر ماركت', 'قهوة سريعة الذوبان — 50 جم'), ('سوبر ماركت', 'كاكاو — 100 جم'), ('سوبر ماركت', 'لبن كامل الدسم — 1 لتر'), ('سوبر ماركت', 'لبن قليل الدسم — 1 لتر'), ('سوبر ماركت', 'لبن بودرة — 250 جم'), ('سوبر ماركت', 'زبادي سادة — عبوة'), ('سوبر ماركت', 'جبنة بيضاء — 250 جم'), ('سوبر ماركت', 'جبنة قريش — 250 جم'), ('سوبر ماركت', 'جبنة رومي — 250 جم'), ('سوبر ماركت', 'جبنة شيدر — 250 جم'), ('سوبر ماركت', 'جبنة مثلثات — عبوة'), ('سوبر ماركت', 'جبنة موزاريلا — 250 جم'), ('سوبر ماركت', 'بيض — 10 بيضات'), ('سوبر ماركت', 'بيض — طبق 30 بيضة'), ('سوبر ماركت', 'تونة قطع — عبوة'), ('سوبر ماركت', 'تونة مفتتة — عبوة'), ('سوبر ماركت', 'سردين — عبوة'), ('سوبر ماركت', 'فول معلب — عبوة'), ('سوبر ماركت', 'ذرة حلوة — عبوة'), ('سوبر ماركت', 'مربى فراولة — 350 جم'), ('سوبر ماركت', 'مربى مشمش — 350 جم'), ('سوبر ماركت', 'عسل نحل — 500 جم'), ('سوبر ماركت', 'حلاوة طحينية — 250 جم'), ('سوبر ماركت', 'طحينة — 250 جم'), ('سوبر ماركت', 'زبدة فول سوداني — 300 جم'), ('سوبر ماركت', 'كاتشب — عبوة'), ('سوبر ماركت', 'مايونيز — عبوة'), ('سوبر ماركت', 'مستردة — عبوة'), ('سوبر ماركت', 'مخلل مشكل — 500 جم'), ('سوبر ماركت', 'زيتون مخلل — 500 جم'), ('سوبر ماركت', 'بسكويت سادة — عبوة'), ('سوبر ماركت', 'بسكويت محشو — عبوة'), ('سوبر ماركت', 'شوكولاتة — قطعة'), ('سوبر ماركت', 'رقائق بطاطس — كيس'), ('سوبر ماركت', 'مياه معدنية — 1.5 لتر'), ('سوبر ماركت', 'مياه معدنية — 600 مل'), ('سوبر ماركت', 'عصير برتقال — 1 لتر'), ('سوبر ماركت', 'عصير مانجو — 1 لتر'), ('سوبر ماركت', 'مشروب غازي — 1 لتر'), ('سوبر ماركت', 'مناديل ورقية — علبة'), ('سوبر ماركت', 'مناديل مطبخ — رول'), ('سوبر ماركت', 'ورق تواليت — عبوة'), ('سوبر ماركت', 'سائل غسيل أطباق — 750 مل'), ('سوبر ماركت', 'مسحوق غسيل — 1 كجم'), ('سوبر ماركت', 'جل غسيل ملابس — 1 لتر'), ('سوبر ماركت', 'منعم ملابس — 1 لتر'), ('سوبر ماركت', 'منظف أرضيات — 1 لتر'), ('سوبر ماركت', 'مبيض ملابس — 1 لتر'), ('سوبر ماركت', 'إسفنجة أطباق — عبوة'), ('سوبر ماركت', 'أكياس قمامة — رول'), ('سوبر ماركت', 'ورق ألومنيوم — رول'), ('سوبر ماركت', 'أكياس حفظ طعام — عبوة'), ('خضار', 'طماطم — 1 كجم'), ('خضار', 'بطاطس — 1 كجم'), ('خضار', 'بصل أحمر — 1 كجم'), ('خضار', 'بصل أبيض — 1 كجم'), ('خضار', 'خيار — 1 كجم'), ('خضار', 'كوسة — 1 كجم'), ('خضار', 'جزر — 1 كجم'), ('خضار', 'باذنجان رومي — 1 كجم'), ('خضار', 'باذنجان عروس — 1 كجم'), ('خضار', 'فلفل أخضر — 1 كجم'), ('خضار', 'فلفل ألوان — 500 جم'), ('خضار', 'فلفل حار — 250 جم'), ('خضار', 'ليمون — 500 جم'), ('خضار', 'ثوم — 250 جم'), ('خضار', 'فاصوليا خضراء — 500 جم'), ('خضار', 'بسلة — 500 جم'), ('خضار', 'بامية — 500 جم'), ('خضار', 'ملوخية — 500 جم'), ('خضار', 'سبانخ — 500 جم'), ('خضار', 'كرنب — ثمرة'), ('خضار', 'قرنبيط — ثمرة'), ('خضار', 'خس — حزمة'), ('خضار', 'جرجير — حزمة'), ('خضار', 'بقدونس — حزمة'), ('خضار', 'كزبرة خضراء — حزمة'), ('خضار', 'شبت — حزمة'), ('خضار', 'نعناع — حزمة'), ('خضار', 'بصل أخضر — حزمة'), ('خضار', 'بطاطا — 1 كجم'), ('خضار', 'بنجر — 500 جم'), ('خضار', 'تفاح — 1 كجم'), ('خضار', 'موز — 1 كجم'), ('خضار', 'برتقال — 1 كجم'), ('خضار', 'يوسفي — 1 كجم'), ('خضار', 'جوافة — 1 كجم'), ('خضار', 'عنب — 1 كجم'), ('خضار', 'مانجو — 1 كجم'), ('خضار', 'فراولة — 500 جم'), ('خضار', 'بلح — 500 جم'), ('خضار', 'بطيخ — ثمرة'), ('لحوم ودواجن', 'لحم بقري مكعبات — 1 كجم'), ('لحوم ودواجن', 'لحم بقري مفروم — 1 كجم'), ('لحوم ودواجن', 'لحم بقري شرائح — 1 كجم'), ('لحوم ودواجن', 'لحم بقري للطبخ — 1 كجم'), ('لحوم ودواجن', 'لحم ضأن — 1 كجم'), ('لحوم ودواجن', 'ريش ضأن — 1 كجم'), ('لحوم ودواجن', 'كبدة بقري — 500 جم'), ('لحوم ودواجن', 'كلاوي بقري — 500 جم'), ('لحوم ودواجن', 'قلب بقري — 500 جم'), ('لحوم ودواجن', 'كفتة — 500 جم'), ('لحوم ودواجن', 'برجر لحم — 500 جم'), ('لحوم ودواجن', 'سجق بلدي — 500 جم'), ('لحوم ودواجن', 'دجاجة كاملة — بالكيلو'), ('لحوم ودواجن', 'صدور دجاج — 1 كجم'), ('لحوم ودواجن', 'أوراك دجاج — 1 كجم'), ('لحوم ودواجن', 'دبابيس دجاج — 1 كجم'), ('لحوم ودواجن', 'أجنحة دجاج — 1 كجم'), ('لحوم ودواجن', 'فيليه دجاج — 1 كجم'), ('لحوم ودواجن', 'شيش طاووق — 500 جم'), ('لحوم ودواجن', 'كبد وقوانص دجاج — 500 جم'), ('لحوم ودواجن', 'بانيه دجاج — 1 كجم'), ('لحوم ودواجن', 'بط — بالكيلو'), ('لحوم ودواجن', 'أرانب — بالكيلو'), ('لحوم ودواجن', 'سمك بلطي — 1 كجم'), ('لحوم ودواجن', 'سمك بوري — 1 كجم'), ('لحوم ودواجن', 'فيليه سمك — 500 جم'), ('لحوم ودواجن', 'جمبري — 500 جم'), ('أدوية', 'قطن طبي — عبوة'), ('أدوية', 'شاش طبي معقم — عبوة'), ('أدوية', 'شاش طبي رول — عبوة'), ('أدوية', 'ضمادات لاصقة — عبوة'), ('أدوية', 'بلاستر طبي — رول'), ('أدوية', 'رباط ضاغط — عبوة'), ('أدوية', 'رباط شاش — عبوة'), ('أدوية', 'كمامات طبية — عبوة'), ('أدوية', 'قفازات طبية — عبوة'), ('أدوية', 'ترمومتر رقمي — جهاز'), ('أدوية', 'كحول طبي 70% — 100 مل'), ('أدوية', 'جل تعقيم اليدين — 100 مل'), ('أدوية', 'مناديل مبللة — عبوة'), ('أدوية', 'فوط صحية — عبوة'), ('أدوية', 'حفاضات أطفال مقاس 1 — عبوة'), ('أدوية', 'حفاضات أطفال مقاس 2 — عبوة'), ('أدوية', 'حفاضات أطفال مقاس 3 — عبوة'), ('أدوية', 'حفاضات أطفال مقاس 4 — عبوة'), ('أدوية', 'حفاضات أطفال مقاس 5 — عبوة'), ('أدوية', 'حفاضات كبار — عبوة'), ('أدوية', 'فرشاة أسنان — قطعة'), ('أدوية', 'معجون أسنان — 75 مل'), ('أدوية', 'خيط تنظيف أسنان — عبوة'), ('أدوية', 'غسول فم — 250 مل'), ('أدوية', 'صابون يدين — قطعة'), ('أدوية', 'شامبو — 250 مل'), ('أدوية', 'شامبو أطفال — 200 مل'), ('أدوية', 'كريم ترطيب — عبوة'), ('أدوية', 'فازلين — عبوة'), ('أدوية', 'واقي شمس — عبوة')]
            for category,name in starter_catalog:
                if not db.execute('SELECT 1 FROM products WHERE name=? AND category=?',(name,category)).fetchone():
                    db.execute('INSERT INTO products(name,category,price,stock,active,price_pending,catalog_preview) VALUES (?,?,0,0,0,1,1)',(name,category))
            db.execute("INSERT INTO catalog_imports VALUES ('starter-catalog-v1',?)",(now(),))
        # Verified Egyptian retail pack photographs; sale prices and stock remain owner-controlled.
        if not db.execute("SELECT 1 FROM catalog_imports WHERE key='market-pack-photos-v1'").fetchone():
            market_products = [('سكر أبيض الضحى — 1 كجم', '/product-photo-17964.jpg', 'سكر أبيض — 1 كجم'), ('أرز مصري الضحى — 1 كجم', '/product-photo-17997.jpg', 'أرز مصري — 1 كجم'), ('زيت عباد الشمس عافية — 2.2 لتر', '/product-photo-544731.jpg', None), ('زيت عباد الشمس كريستال — 1.6 لتر', '/product-photo-488095.jpg', None), ('مكرونة مرمرية الملكة — 400 جم', '/product-photo-46905.jpg', 'مكرونة خواتم — 400 جم'), ('صلصة طماطم هارفست — 320 جم', '/product-photo-322974.jpg', None), ('تونة صن شاين إكسبريس قطعة واحدة — 160 جم', '/product-photo-399095.jpg', None), ('ملح كوكس — 400 جم', '/product-photo-641453.jpg', None)]
            for name,image,old_name in market_products:
                existing = db.execute('SELECT id FROM products WHERE name=? AND category=?',(name,'سوبر ماركت')).fetchone()
                if existing:
                    continue
                draft = db.execute("SELECT id FROM products WHERE name=? AND category='سوبر ماركت' AND catalog_preview=1 AND price_pending=1 AND active=0 AND stock=0 AND image=''",(old_name,)).fetchone() if old_name else None
                if draft:
                    db.execute('UPDATE products SET name=?,image=? WHERE id=?',(name,image,draft['id']))
                else:
                    db.execute("INSERT INTO products(name,category,price,stock,active,price_pending,catalog_preview,image) VALUES (?,'سوبر ماركت',0,0,0,1,1,?)",(name,image))
            db.execute("INSERT INTO catalog_imports VALUES ('market-pack-photos-v1',?)",(now(),))
        # Import a locally bundled, sourced photo catalog once without changing owner pricing.
        archive=ROOT/'market-catalog.zip'
        if archive.is_file() and not db.execute("SELECT 1 FROM catalog_imports WHERE key='market-photo-catalog-v2'").fetchone():
            with zipfile.ZipFile(archive) as bundle:
                manifest=json.loads(bundle.read('manifest.json'))
                bundled_names=set(bundle.namelist())
            db.execute('CREATE TABLE IF NOT EXISTS catalog_sources (product_id INTEGER PRIMARY KEY REFERENCES products(id), source_url TEXT NOT NULL, image_source_url TEXT NOT NULL)')
            for item in manifest['products']:
                image=item['image']
                if not re.fullmatch(r'/product-photo-[0-9]+[.]jpg',image) or image[1:] not in bundled_names:
                    raise ValueError('Catalog photograph is missing')
                db.execute('INSERT OR IGNORE INTO categories(name,sort_order) VALUES (?,?)',(item['category'],5))
                existing=db.execute('SELECT id FROM products WHERE image=? OR (name=? AND category=?) ORDER BY id LIMIT 1',(image,item['name'],item['category'])).fetchone()
                if existing:
                    pid=existing['id']
                else:
                    pid=db.execute('INSERT INTO products(name,category,price,stock,active,price_pending,catalog_preview,image) VALUES (?,?,0,0,0,1,1,?)',(item['name'],item['category'],image)).lastrowid
                db.execute('INSERT OR IGNORE INTO catalog_sources(product_id,source_url,image_source_url) VALUES (?,?,?)',(pid,item['source'],item['image_source']))
            for category,name in manifest['retired_placeholders']:
                db.execute("UPDATE products SET catalog_preview=0 WHERE name=? AND category=? AND catalog_preview=1 AND price_pending=1 AND active=0 AND stock=0 AND price=0 AND image='' AND merchant_id IS NULL",(name,category))
            db.execute("INSERT INTO catalog_imports VALUES ('market-photo-catalog-v2',?)",(now(),))
        health_archive=ROOT/'health-beauty-catalog.zip'
        if health_archive.is_file() and not db.execute("SELECT 1 FROM catalog_imports WHERE key='health-beauty-photos-v1'").fetchone():
            with zipfile.ZipFile(health_archive) as bundle:
                health_manifest=json.loads(bundle.read('manifest.json'))
                photo_names=set(bundle.namelist())
            db.execute("INSERT OR IGNORE INTO categories(name,sort_order) VALUES ('مستحضرات تجميل',7)")
            for image in health_manifest['move_care_images']:
                db.execute("UPDATE products SET category='مستحضرات تجميل' WHERE image=? AND category='أدوية' AND price_pending=1 AND price=0 AND stock=0 AND active=0 AND merchant_id IS NULL",(image,))
            for item in health_manifest['products']:
                image=item['image']
                if not re.fullmatch(r'/product-photo-[0-9]+[.]jpg',image) or image[1:] not in photo_names:
                    raise ValueError('Health catalog photograph is missing')
                existing=db.execute('SELECT id FROM products WHERE image=? OR (name=? AND category=?) ORDER BY id LIMIT 1',(image,item['name'],item['category'])).fetchone()
                pid=existing['id'] if existing else db.execute('INSERT INTO products(name,category,price,stock,active,price_pending,catalog_preview,image) VALUES (?,?,0,0,0,1,1,?)',(item['name'],item['category'],image)).lastrowid
                db.execute('INSERT OR IGNORE INTO catalog_sources(product_id,source_url,image_source_url) VALUES (?,?,?)',(pid,item['source'],item['image_source']))
            db.execute("INSERT INTO catalog_imports VALUES ('health-beauty-photos-v1',?)",(now(),))
        expanded_catalog=ROOT/'expanded-market-catalog.json'
        if expanded_catalog.is_file() and not db.execute("SELECT 1 FROM catalog_imports WHERE key='expanded-source-catalog-v1'").fetchone():
            manifest=json.loads(expanded_catalog.read_text())
            db.execute('CREATE INDEX IF NOT EXISTS product_image_lookup ON products(image)')
            db.execute('CREATE INDEX IF NOT EXISTS product_name_category_lookup ON products(name,category)')
            for item in manifest['products']:
                image=item['image']
                parsed=urlparse(image)
                if parsed.scheme!='https' or not parsed.hostname or item['category'] not in ('سوبر ماركت','خضار','أدوية'):
                    raise ValueError('Invalid source catalog item')
                existing=db.execute('SELECT id FROM products WHERE image=? OR (name=? AND category=?) ORDER BY id LIMIT 1',(image,item['name'],item['category'])).fetchone()
                pid=existing['id'] if existing else db.execute('INSERT INTO products(name,category,price,stock,active,price_pending,catalog_preview,image) VALUES (?,?,0,0,0,1,1,?)',(item['name'],item['category'],image)).lastrowid
                db.execute('INSERT OR IGNORE INTO catalog_sources(product_id,source_url,image_source_url) VALUES (?,?,?)',(pid,item['source'],item['image_source']))
            db.execute("INSERT INTO catalog_imports VALUES ('expanded-source-catalog-v1',?)",(now(),))
        # Surface household cleaners and spices as browsable sections, and add
        # loose-weight goods missing from the sourced packaged-goods catalog.
        if not db.execute("SELECT 1 FROM catalog_imports WHERE key='everyday-goods-v1'").fetchone():
            for category,position in [('منظفات',8),('عطارة',9)]:
                db.execute('INSERT OR IGNORE INTO categories(name,sort_order) VALUES (?,?)',(category,position))
            cleaner_terms=('منظف','مطهر','كلور','سائل غسيل','مسحوق غسيل','جل غسيل','منعم ملابس','صابون أطباق','سائل أطباق','ملمع','معطر جو','أكياس قمامة','إسفنجة أطباق')
            spice_terms=('كمون','كزبرة جافة','كركم','قرفة','شطة','بابريكا','فلفل أسود','زعتر','يانسون','كركديه','حبهان','حبه البركة','حبة البركة','قرنفل','زنجبيل مطحون','بهارات','سماق')
            for product in db.execute("SELECT id,name FROM products WHERE category='سوبر ماركت' AND catalog_preview=1 AND price_pending=1 AND active=0 AND stock=0 AND merchant_id IS NULL AND image<>''").fetchall():
                name=product['name']
                if any(term in name for term in cleaner_terms):
                    db.execute("UPDATE products SET category='منظفات' WHERE id=?",(product['id'],))
                elif any(term in name for term in spice_terms) and not any(term in name for term in ('جبنة','بسكويت','شاي','شوربة','شيبسي','شوكولاتة','عسل','صوص','كاتشب','فول مدمس')):
                    db.execute("UPDATE products SET category='عطارة' WHERE id=?",(product['id'],))
            loose_goods=[('خضار','ثوم بلدي طازج'),('خضار','ثوم صيني طازج'),('سوبر ماركت','لانشون سادة'),('سوبر ماركت','لانشون فراخ'),('سوبر ماركت','لانشون لحم'),('سوبر ماركت','بسطرمة شرائح بالوزن'),('سوبر ماركت','سلامي شرائح بالوزن'),('سوبر ماركت','جبنة رومي بالوزن'),('سوبر ماركت','جبنة شيدر بالوزن'),('منظفات','سائل غسيل أطباق — 750 مل'),('منظفات','مسحوق غسيل ملابس — 1 كجم'),('منظفات','مطهر أرضيات — 1 لتر'),('منظفات','كلور أبيض — 1 لتر'),('منظفات','منظف زجاج — 500 مل'),('عطارة','كمون مطحون — 50 جم'),('عطارة','فلفل أسود مطحون — 50 جم'),('عطارة','كزبرة ناشفة — 50 جم'),('عطارة','كركم مطحون — 50 جم'),('عطارة','يانسون — 100 جم'),('عطارة','كركديه — 100 جم'),('عطارة','حبة البركة — 100 جم'),('عطارة','زعتر — 100 جم')]
            for category,name in loose_goods:
                db.execute('INSERT INTO products(name,category,price,stock,active,price_pending,catalog_preview) SELECT ?,?,0,0,0,1,1 WHERE NOT EXISTS (SELECT 1 FROM products WHERE name=? AND category=?)',(name,category,name,category))
            db.execute("INSERT INTO catalog_imports VALUES ('everyday-goods-v1',?)",(now(),))
        if not db.execute("SELECT 1 FROM catalog_imports WHERE key='branded-deli-photos-v1'").fetchone():
            branded_deli=[
                ('أطياب لانشون بقري بالزيتون — بالوزن','atyab-beef-with-olive-luncheon-by-weight','o/l/olives_1_1.jpg'),
                ('أطياب لانشون بقري بالتوابل — بالوزن','atyab-beef-with-bohar-luncheon-by-weight','b/l/black_pepper_1.jpg'),
                ('الإلهامي لانشون سادة — بالوزن','elleheimy-plain-luncheon-by-weight','2/7/273634_yqnhvzidgal4ylqj.jpg'),
                ('ريتش فوود سلامي — بالوزن','rich-food-salami-by-weight','s/a/salami_2.jpg'),
            ]
            base='https://mcprod.spinneys-egypt.com/media/catalog/product/cache/74c1057f7991b4edb2bc7bdaa94de933/'
            db.execute('CREATE TABLE IF NOT EXISTS catalog_sources (product_id INTEGER PRIMARY KEY REFERENCES products(id), source_url TEXT NOT NULL, image_source_url TEXT NOT NULL)')
            for name,slug,photo in branded_deli:
                image=base+photo+'?width=250&format=webp'
                existing=db.execute("SELECT id FROM products WHERE name=? AND category='سوبر ماركت'",(name,)).fetchone()
                pid=existing['id'] if existing else db.execute("INSERT INTO products(name,category,price,stock,active,price_pending,catalog_preview,image) VALUES (?,'سوبر ماركت',0,0,0,1,1,?)",(name,image)).lastrowid
                db.execute('INSERT OR IGNORE INTO catalog_sources(product_id,source_url,image_source_url) VALUES (?,?,?)',(pid,'https://spinneys-egypt.com/ar/'+slug,image))
            db.execute("INSERT INTO catalog_imports VALUES ('branded-deli-photos-v1',?)",(now(),))
        if not db.execute("SELECT 1 FROM catalog_imports WHERE key='chicken-luncheon-photos-v1'").fetchone():
            spinneys='https://mcprod.spinneys-egypt.com/media/catalog/product/cache/74c1057f7991b4edb2bc7bdaa94de933/'
            chicken_deli=[
                ('الحسن والحسين لانشون فراخ — بالوزن','https://elhassanwelhussain.com/product/لانشون-فراخ/','https://elhassanwelhussain.com/wp-content/uploads/2020/12/4-scaled.jpg'),
                ('الحسن والحسين لانشون فراخ فاخر — بالوزن','https://elhassanwelhussain.com/product/لانشون-فراخ-فاخر/','https://elhassanwelhussain.com/wp-content/uploads/2020/11/h1414.jpg'),
                ('الحسن والحسين لانشون بقري فاخر — بالوزن','https://elhassanwelhussain.com/product/لانشون-بقري-بيف-فاخر/','https://elhassanwelhussain.com/wp-content/uploads/2020/11/h1212-scaled.jpg'),
                ('الوطنية لانشون دجاج سادة — بالوزن','https://spinneys-egypt.com/ar/306963',spinneys+'3/0/306963.jpg?format=webp'),
                ('الإلهامي لانشون دجاج — بالوزن','https://spinneys-egypt.com/ar/elleheimy-chicken-luncheon-by-weight',spinneys+'c/h/chicken_luncheon_5.jpg?format=webp'),
                ('حلواني لانشون دجاج — بالوزن','https://spinneys-egypt.com/ar/halwani-bros-chicken-luncheon-1-kg',spinneys+'c/h/chicken_luncheon_4.jpg?format=webp'),
            ]
            db.execute('CREATE TABLE IF NOT EXISTS catalog_sources (product_id INTEGER PRIMARY KEY REFERENCES products(id), source_url TEXT NOT NULL, image_source_url TEXT NOT NULL)')
            for name,source,image in chicken_deli:
                existing=db.execute("SELECT id FROM products WHERE name=? AND category='سوبر ماركت'",(name,)).fetchone()
                pid=existing['id'] if existing else db.execute("INSERT INTO products(name,category,price,stock,active,price_pending,catalog_preview,image) VALUES (?,'سوبر ماركت',0,0,0,1,1,?)",(name,image)).lastrowid
                db.execute('INSERT OR IGNORE INTO catalog_sources(product_id,source_url,image_source_url) VALUES (?,?,?)',(pid,source,image))
            db.execute("UPDATE products SET catalog_preview=0 WHERE name IN ('لانشون سادة','لانشون فراخ','لانشون لحم') AND category='سوبر ماركت' AND catalog_preview=1 AND price_pending=1 AND active=0 AND stock=0 AND price=0 AND image='' AND merchant_id IS NULL")
            db.execute("INSERT INTO catalog_imports VALUES ('chicken-luncheon-photos-v1',?)",(now(),))
        # Apply verified market references once, and only when every exported product still matches.
        market_price_import_key = 'market-prices-20261011-v1'
        if not db.execute('SELECT 1 FROM catalog_imports WHERE key=?',(market_price_import_key,)).fetchone():
            pending_market_prices=[]
            mismatched_market_prices=[]
            for item in MARKET_PRICE_IMPORT:
                try:
                    product_id=int(item['id'])
                    price=Decimal(str(item['price']))
                except (KeyError,TypeError,ValueError,InvalidOperation):
                    mismatched_market_prices.append('invalid row')
                    continue
                if not price.is_finite() or price < 0 or price > Decimal('10000000'):
                    mismatched_market_prices.append(str(product_id))
                    continue
                product=db.execute('SELECT id,name,category,price FROM products WHERE id=?',(product_id,)).fetchone()
                if not product or product['name']!=item['name'] or product['category']!=item['category']:
                    mismatched_market_prices.append(str(product_id))
                    continue
                pending_market_prices.append((product,price,item))
            if mismatched_market_prices:
                print('Verified market prices skipped; ID/name/category mismatch for product IDs: '+','.join(mismatched_market_prices))
            else:
                db.execute('CREATE TABLE IF NOT EXISTS product_price_import_history (import_key TEXT NOT NULL, product_id INTEGER NOT NULL, name TEXT NOT NULL, old_price REAL NOT NULL, new_price REAL NOT NULL, source TEXT NOT NULL, observed_on TEXT NOT NULL, applied_at TEXT NOT NULL, PRIMARY KEY(import_key,product_id))')
                for product,price,item in pending_market_prices:
                    price_text=format(price.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP),'f')
                    db.execute('INSERT INTO product_price_import_history VALUES (?,?,?,?,?,?,?,?)',(market_price_import_key,product['id'],product['name'],product['price'],price_text,item['source'],item['observed_on'],now()))
                    db.execute('UPDATE products SET price=?,price_pending=0 WHERE id=?',(price_text,product['id']))
                db.execute('INSERT INTO catalog_imports VALUES (?,?)',(market_price_import_key,now()))
                print('Verified market prices imported once: '+str(len(pending_market_prices))+' products')
        apply_verified_catalog_prices(db)
        apply_verified_catalog_prices(db, 'verified-price-supplement-20261013.json.gz')
        from catalog_expansion import apply_catalog_expansion
        apply_catalog_expansion(db, ROOT, now)
        from baraka_chip_catalog_seed import seed_baraka_chips
        seed_baraka_chips(db, ROOT, now)
        from baraka_fox_chips_seed import seed_baraka_fox_chips
        seed_baraka_fox_chips(db, ROOT, now)
        from baraka_cheese_catalog_seed import seed_baraka_cheese
        seed_baraka_cheese(db, ROOT, now)
        from baraka_bulk_deli_seed import seed_baraka_bulk_deli
        seed_baraka_bulk_deli(db, ROOT, now)
        from baraka_dreem_baking_seed import seed_baraka_dreem_baking
        seed_baraka_dreem_baking(db, ROOT, now)
        from baraka_yogurt_seed import seed_baraka_yogurt
        seed_baraka_yogurt(db, ROOT, now)
        from baraka_laundry_soap_seed import seed_baraka_laundry_soap
        seed_baraka_laundry_soap(db, ROOT, now)
        from baraka_laundry_sachets_dishwash_seed import seed_baraka_laundry_sachets_dishwash
        seed_baraka_laundry_sachets_dishwash(db, ROOT, now)
        from baraka_baby_diapers_seed import seed_baraka_baby_diapers
        seed_baraka_baby_diapers(db, ROOT, now)
        from baraka_tissues_seed import seed_baraka_tissues
        seed_baraka_tissues(db, ROOT, now)
        from baraka_heinz_sauces_seed import seed_baraka_heinz_sauces
        seed_baraka_heinz_sauces(db, ROOT, now)
        from baraka_catalog_transfer_audit import audit_baraka_to_baqala
        audit_baraka_to_baqala(db)
        from baraka_basbousa_desserts_seed import seed_baraka_basbousa_desserts
        seed_baraka_basbousa_desserts(db, ROOT, now)
        from baraka_juices_milk_catalog_seed import seed_baraka_juices_milk
        seed_baraka_juices_milk(db, ROOT, now)
        from baraka_energy_drinks_catalog_seed import seed_baraka_energy_drinks
        seed_baraka_energy_drinks(db, ROOT, now)
        from baraka_bashayer_juice_catalog_seed import seed_baraka_bashayer_juice
        seed_baraka_bashayer_juice(db, ROOT, now)
        from baraka_icecream_catalog_seed import seed_baraka_icecream
        seed_baraka_icecream(db, ROOT, now)
        from baraka_mega_icecream_catalog_seed import seed_baraka_mega_icecream
        seed_baraka_mega_icecream(db, ROOT, now)
        from clone_baraka_to_baqala import clone_baraka_to_baqala
        clone_baraka_to_baqala(db, now)
        purchase_key = 'owner-catalog-purchase-enable-20261013-v1'
        if not db.execute('SELECT 1 FROM catalog_imports WHERE key=?', (purchase_key,)).fetchone():
            db.execute("UPDATE products SET active=1 WHERE catalog_preview=1 AND price_pending=0 AND price>0 AND stock>0 AND category IN (SELECT name FROM categories WHERE active=1)")
            db.execute('INSERT INTO catalog_imports VALUES (?,?)', (purchase_key,now()))

        stock_key = 'owner-stock-100-all-products-20261013-v1'
        if not db.execute('SELECT 1 FROM catalog_imports WHERE key=?', (stock_key,)).fetchone():
            db.execute('CREATE TABLE IF NOT EXISTS product_stock_import_history (import_key TEXT NOT NULL,product_id INTEGER NOT NULL,old_stock REAL NOT NULL,new_stock REAL NOT NULL,applied_at TEXT NOT NULL,PRIMARY KEY(import_key,product_id))')
            applied_at = now()
            db.execute('INSERT INTO product_stock_import_history SELECT ?,id,stock,100,? FROM products', (stock_key,applied_at))
            changed = db.execute('UPDATE products SET stock=100').rowcount
            db.execute('INSERT INTO catalog_imports VALUES (?,?)', (stock_key,applied_at))
            print('Owner stock baseline applied: ' + str(changed) + ' products set to 100')

        link_approved_banner_stores(db)
        create_approved_offer_packs(db)
        # Older stop actions left standalone packs in the public catalog.
        db.execute("""UPDATE products SET active=0,deleted=1,catalog_preview=0
            WHERE offer_pack=1 AND deleted=0 AND NOT EXISTS (
                SELECT 1 FROM merchant_offers o WHERE o.product_id=products.id
                AND o.merchant_id=products.merchant_id)""")

        if not db.execute("SELECT 1 FROM products").fetchone():
            db.executemany("INSERT INTO products(name,category,price,stock) VALUES (?,?,?,?)", [("منتج تجريبي: أرز 1 كجم", "سوبر ماركت", 40, 20), ("منتج تجريبي: خضار مشكل", "خضار", 35, 15), ("منتج تجريبي: وجبة", "مطاعم", 85, 10)])
        if not db.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
            password = os.environ.get('WALLAHA_ADMIN_PASSWORD', '')
            if not password or len(password) < 10:
                raise RuntimeError('Set WALLAHA_ADMIN_PASSWORD to at least 10 characters before first run')
            create_user(db, 'المسؤول', os.environ.get('WALLAHA_ADMIN_PHONE', 'admin-account'), 'admin', password, os.environ.get('WALLAHA_ADMIN_USERNAME','owner'))

        # A deliberate change to the deployment's admin secret recovers the owner account.
        # Store the baseline privately; ordinary restarts never overwrite an in-app password change.
        db.execute('CREATE TABLE IF NOT EXISTS admin_recovery (id INTEGER PRIMARY KEY CHECK(id=1), config_hash TEXT NOT NULL)')
        configured=os.environ.get('WALLAHA_ADMIN_PASSWORD','')
        if len(configured)>=10:
            fingerprint=hashlib.sha256(configured.encode()).hexdigest()
            previous=db.execute('SELECT config_hash FROM admin_recovery WHERE id=1').fetchone()
            if previous and not hmac.compare_digest(previous['config_hash'],fingerprint):
                owner=db.execute("SELECT id,phone,username FROM users WHERE role='admin' AND username=?",(os.environ.get('WALLAHA_ADMIN_USERNAME','owner'),)).fetchone()
                if owner:
                    salt=secrets.token_hex(16)
                    digest=hashlib.scrypt(configured.encode(),salt=bytes.fromhex(salt),n=2**14,r=8,p=1).hex()
                    db.execute('UPDATE users SET salt=?,password_hash=? WHERE id=?',(salt,digest,owner['id']))
                    db.execute('DELETE FROM sessions WHERE user_id=?',(owner['id'],))
                    db.execute('DELETE FROM login_attempts WHERE phone IN (?,?)',(owner['phone'],owner['username']))
            db.execute('INSERT INTO admin_recovery VALUES (1,?) ON CONFLICT(id) DO UPDATE SET config_hash=excluded.config_hash',(fingerprint,))


def create_user(db, name, phone, role, password, username=None):
    if not name.strip():
        raise ValueError('اكتب الاسم قبل إنشاء الحساب')
    if not phone.strip():
        raise ValueError('اكتب رقم الهاتف قبل إنشاء الحساب')
    if len(password) < 10:
        raise ValueError('كلمة المرور لازم تكون 10 أحرف على الأقل')
    if username is not None:
        username=normalized_username(username)
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()
    uid=db.execute('INSERT INTO users(name,phone,role,salt,password_hash,username) VALUES (?,?,?,?,?,?)', (name.strip(), phone.strip(), role, salt, digest, username)).lastrowid
    if role=='customer':
        welcome={r['key']:r['value'] for r in db.execute(
            "SELECT key,value FROM settings WHERE key IN ('welcome_shipping_percent','welcome_shipping_orders')")}
        db.execute('UPDATE users SET welcome_shipping_percent=?,welcome_shipping_orders=? WHERE id=?',
                   (float(welcome.get('welcome_shipping_percent',0)),int(welcome.get('welcome_shipping_orders',0)),uid))
    return uid


def authenticate(db, phone, password):
    u = db.execute('SELECT * FROM users WHERE disabled=0 AND (phone=? OR username=? OR email=?)', (str(phone).strip(),str(phone).strip().lower(),str(phone).strip().lower())).fetchone()
    if not u: return None
    digest = hashlib.scrypt(str(password).encode(), salt=bytes.fromhex(u['salt']), n=2**14, r=8, p=1).hex()
    return u if hmac.compare_digest(digest, u['password_hash']) else None


def login_allowed(db, phone, remote):
    record = db.execute('SELECT attempts,blocked_until FROM login_attempts WHERE phone=? AND remote=?', (phone,remote)).fetchone()
    return not record or record['attempts'] < 5 or record['blocked_until'] <= int(time.time())


def record_failed_login(db, phone, remote):
    record = db.execute('SELECT attempts,blocked_until FROM login_attempts WHERE phone=? AND remote=?', (phone,remote)).fetchone()
    attempts = (record['attempts'] if record and record['blocked_until'] > int(time.time()) else 0) + 1
    db.execute('INSERT INTO login_attempts(phone,remote,attempts,blocked_until) VALUES (?,?,?,?) ON CONFLICT(phone,remote) DO UPDATE SET attempts=excluded.attempts,blocked_until=excluded.blocked_until', (phone,remote,attempts,int(time.time())+(900 if attempts >= 5 else 60)))


def new_order_number(db):
    # Order creation holds the SQLite write lock until the number is saved.
    # Try indexed, uniformly random unused numbers before scanning for
    # the remaining gaps or recycling closed orders in a full range.
    for _ in range(12):
        candidate = 1000 + secrets.randbelow(9000)
        if not db.execute('SELECT 1 FROM orders WHERE order_number=? OR (order_number IS NULL AND id=?) LIMIT 1',
                          (candidate, candidate)).fetchone():
            return candidate
    used_numbers, active_numbers = set(), set()
    for number, status in db.execute(
        'SELECT COALESCE(order_number,id), status FROM orders '
        'WHERE order_number BETWEEN 1000 AND 9999 OR (order_number IS NULL AND id BETWEEN 1000 AND 9999)'
    ):
        used_numbers.add(number)
        if status not in ('delivered', 'cancelled', 'returned'):
            active_numbers.add(number)
    available = sorted(set(range(1000, 10000)) - used_numbers)
    if not available:
        available = sorted(used_numbers - active_numbers)
    if not available:
        # All four-digit numbers are busy. Keep historic and legacy IDs unambiguous.
        return db.execute("""SELECT max(9999, COALESCE(max(order_number),0),
            COALESCE((SELECT max(id) FROM orders WHERE order_number IS NULL),0))+1
            FROM orders""").fetchone()[0]
    return secrets.choice(available)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def admin_daily_stats(db):
    today = datetime.now(CAIRO).date()
    start = datetime.combine(today, datetime.min.time(), CAIRO).astimezone(timezone.utc).isoformat(timespec='seconds')
    end = datetime.combine(today + timedelta(days=1), datetime.min.time(), CAIRO).astimezone(timezone.utc).isoformat(timespec='seconds')
    customers = rows(db, """SELECT u.id,u.name,u.phone,COUNT(o.id) AS orders_today,
        COALESCE(SUM(o.total),0) AS amount_today
        FROM users u LEFT JOIN orders o ON o.user_id=u.id AND o.created_at>=? AND o.created_at<?
        WHERE u.role='customer' GROUP BY u.id ORDER BY orders_today DESC,u.id""", (start,end))
    drivers = rows(db, """SELECT d.id,d.name,d.area,d.vehicle_type,
        COUNT(o.id) AS delivered_today,
        COALESCE(SUM(o.total),0) AS amount_today,
        COALESCE(k.meters,0) AS meters_today
        FROM drivers d LEFT JOIN orders o ON o.driver_id=d.id AND EXISTS (
            SELECT 1 FROM events e WHERE e.order_id=o.id
            AND e.action IN ('تم التسليم','تم التسليم وأرفق الطيار صورة المكان','أكدت الإدارة التسليم نيابة عن الطيار لضعف الشبكة')
            AND e.at>=? AND e.at<?
        )
        LEFT JOIN driver_distance_daily k ON k.driver_id=d.id AND k.day=?
        GROUP BY d.id ORDER BY delivered_today DESC,d.id""", (start,end,str(today)))
    return {'day':str(today),'customers':customers,'drivers':drivers}


TRIP_CHECK_WINDOW = 30 * 60
TRIP_CHECK_RADIUS = 100
TRIP_CHECK_RETENTION = 30 * 86400


def watch_cancelled_trip(db, order, reason):
    if not order['driver_id'] or order['latitude'] is None or order['longitude'] is None:
        return
    stamp=time.time()
    db.execute('DELETE FROM cancelled_trip_checks WHERE since < ?', (stamp-TRIP_CHECK_RETENTION,))
    db.execute("""INSERT INTO cancelled_trip_checks(order_id,driver_id,reason,since) VALUES (?,?,?,?)
        ON CONFLICT(order_id,driver_id) DO UPDATE SET reason=excluded.reason,since=excluded.since
        WHERE cancelled_trip_checks.seen IS NULL""",(order['id'],order['driver_id'],reason,stamp))


def check_cancelled_trip_location(db, driver_id, lat, lon, sample):
    if sample.get('foreground') is not True:
        return
    try:
        fix=float(sample['fix_ms'])/1000
        accuracy=float(sample['accuracy_m'])
    except (KeyError,TypeError,ValueError,OverflowError):
        return
    stamp=time.time()
    if not 0 <= stamp-fix <= 60 or not 0 < accuracy <= 50:
        return
    shift_start=datetime.fromtimestamp(fix-86400,timezone.utc).isoformat(timespec='seconds')
    fix_iso=datetime.fromtimestamp(fix,timezone.utc).isoformat(timespec='seconds')
    candidates=db.execute("""SELECT c.order_id,o.latitude,o.longitude FROM cancelled_trip_checks c
        JOIN orders o ON o.id=c.order_id WHERE c.driver_id=? AND c.seen IS NULL AND c.since>=? AND c.since<?
        AND EXISTS(SELECT 1 FROM driver_shifts WHERE driver_id=c.driver_id AND ended_at IS NULL
                   AND started_at>? AND started_at<=?)""",(driver_id,fix-TRIP_CHECK_WINDOW,fix,shift_start,fix_iso))
    active_order_ids={row[0] for row in db.execute(
        "SELECT id FROM orders WHERE driver_id=? AND status IN ('assigned','ready','picked_up','on_way','returning')",
        (driver_id,),
    )}
    for row in candidates:
        dest_lat,dest_lon=row['latitude'],row['longitude']
        if dest_lat is None or dest_lon is None:
            continue
        delta_lat=math.radians(dest_lat-lat);delta_lon=math.radians(dest_lon-lon)
        h=math.sin(delta_lat/2)**2+math.cos(math.radians(lat))*math.cos(math.radians(dest_lat))*math.sin(delta_lon/2)**2
        distance=12742000*math.asin(math.sqrt(max(0,min(1,h))))
        if distance+accuracy<=TRIP_CHECK_RADIUS:
            if active_order_ids - {row['order_id']}:
                db.execute("DELETE FROM cancelled_trip_checks WHERE order_id=? AND driver_id=? AND seen IS NULL",
                           (row['order_id'],driver_id))
                continue
            db.execute("""UPDATE cancelled_trip_checks SET seen=?,distance_m=?,accuracy_m=?
                WHERE order_id=? AND driver_id=? AND seen IS NULL""",
                (fix,round(distance),math.ceil(accuracy),row['order_id'],driver_id))


def owner_trip_alerts(db):
    return rows(db, """SELECT c.order_id,c.driver_id,d.name AS driver_name,c.reason,c.since,c.seen,
        c.distance_m,c.accuracy_m,c.reviewed FROM cancelled_trip_checks c JOIN drivers d ON d.id=c.driver_id
        WHERE c.seen IS NOT NULL AND c.since>=? ORDER BY c.reviewed,c.seen DESC LIMIT 100""",
        (time.time()-TRIP_CHECK_RETENTION,))


def driver_sample_quality(previous, sample, clock):
    # Legacy background clients send only coordinates. Do not let those
    # overwrite a fresh measured position from Android or the foreground.
    recent = False
    age = float('inf')
    if previous['location_at']:
        try:
            age = clock - datetime.fromisoformat(previous['location_at']).timestamp()
            recent = -5 <= age < 90
        except (TypeError, ValueError, OverflowError):
            pass
    if 'accuracy_m' not in sample and 'fix_ms' not in sample:
        return None if previous['gps_accuracy'] is not None and -5 <= age < 300 else (None, None)
    accuracy = float(sample.get('accuracy_m') or 0)
    measured = float(sample.get('fix_ms') or 0)
    if not (0 < accuracy <= 150 and -60 <= clock - measured/1000 <= 60):
        return None
    if recent and previous['gps_accuracy'] is not None:
        if measured <= (previous['gps_measured_ms'] or 0) or accuracy > max(50, previous['gps_accuracy']*2):
            return None
        # Ignore a sudden jump between measured fixes. Allow both accuracy
        # radii plus 55 m/s, and let a later reading recover from a bad fix.
        if (previous['gps_measured_ms'] and 'lat' in previous.keys() and 'lon' in previous.keys()
                and previous['lat'] is not None and previous['lon'] is not None
                and 'lat' in sample and 'lon' in sample):
            elapsed = (measured - previous['gps_measured_ms']) / 1000
            metres = 1000 * pickup_distance_km(previous, dict(lat=float(sample['lat']), lon=float(sample['lon'])))
            if metres > 55 * elapsed + accuracy + previous['gps_accuracy'] + 30:
                return None
    return accuracy, measured


def record_driver_distance(db, driver_id, lat, lon):
    active = db.execute("""SELECT id FROM orders WHERE driver_id=? AND status IN ('assigned','ready','picked_up','on_way','returning') ORDER BY id DESC LIMIT 1""",(driver_id,)).fetchone()
    if not active: return
    oid = active['id']
    stamp = datetime.now(timezone.utc)
    previous = db.execute('SELECT lat,lon,at FROM driver_trip_points WHERE driver_id=? AND order_id=?',(driver_id,oid)).fetchone()
    db.execute('INSERT OR REPLACE INTO driver_trip_points VALUES (?,?,?,?,?)',(driver_id,oid,lat,lon,stamp.isoformat(timespec='seconds')))
    if not previous: return
    elapsed = (stamp-datetime.fromisoformat(previous['at'])).total_seconds()
    a,b = math.radians(previous['lat']),math.radians(lat)
    da,dl=math.radians(lat-previous['lat']),math.radians(lon-previous['lon'])
    meters = 12742000*math.asin(min(1,math.sqrt(math.sin(da/2)**2+math.cos(a)*math.cos(b)*math.sin(dl/2)**2)))
    if 5 <= elapsed <= 300 and 20 <= meters <= 5000 and meters/elapsed <= 40:
        day=stamp.astimezone(CAIRO).date().isoformat()
        db.execute('INSERT INTO driver_distance_daily(driver_id,day,meters) VALUES (?,?,?) ON CONFLICT(driver_id,day) DO UPDATE SET meters=meters+excluded.meters',(driver_id,day,meters))


def log(db, oid, action):
    db.execute("INSERT INTO events(order_id,action,at) VALUES (?,?,?)", (oid, action, now()))


RIDE_RATE_KEYS = {'عجلة':'ride_bicycle', 'سكوتر':'ride_scooter', 'موتوسيكل':'ride_motorbike', 'توك توك':'ride_tuktuk', 'سيارة':'ride_car', 'ميكروباص':'ride_microbus'}

def merchant_hours(opens_at, closes_at):
    if opens_at == closes_at == '':
        return '', ''
    if not all(isinstance(value, str) and re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', value)
               for value in (opens_at, closes_at)) or opens_at == closes_at:
        raise ValueError('حدد وقت فتح ووقت قفل مختلفين، أو اترك الاثنين فارغين للفتح طوال اليوم')
    return opens_at, closes_at


def merchant_is_open(merchant, at=None):
    opens_at, closes_at = merchant['opens_at'], merchant['closes_at']
    if not opens_at or not closes_at:
        return True
    current = (at or datetime.now(CAIRO)).astimezone(CAIRO).strftime('%H:%M')
    if opens_at < closes_at:
        return opens_at <= current < closes_at
    return current >= opens_at or current < closes_at


def require_open_merchant(merchant, at=None):
    if merchant and not merchant_is_open(merchant, at):
        raise ValueError(f"المحل «{merchant['name']}» مغلق حاليًا")


MAX_PICKUP_DISTANCE_KM = 1


def pickup_fee_cents(db):
    setting = db.execute("SELECT value FROM settings WHERE key='extra_pickup_fee_cents'").fetchone()
    return int(setting['value']) if setting else None


def pickup_distance_km(a, b):
    lat1, lat2 = math.radians(a['lat']), math.radians(b['lat'])
    lon_delta = math.radians(b['lon'] - a['lon'])
    h = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(lon_delta/2)**2
    return 12742*math.asin(min(1, math.sqrt(h)))


def combined_pickups(db, data):
    ids = data.get('pickup_merchant_ids')
    if ids is None or ids == []:
        return []
    if (data.get('kind') != 'products' or data.get('shop_anywhere') or data.get('catalog_order')
        or not isinstance(ids, list) or len(ids) < 2
        or any(type(mid) is not int or not 0 < mid < 2**63 for mid in ids)
        or len(set(ids)) != len(ids) or ids[0] != data.get('merchant_id')):
        raise ValueError('اختر محلات صالحة للطلب المجمع')
    if pickup_fee_cents(db) is None:
        raise ValueError('خدمة التنقلات غير متاحة حاليًا')
    shops = []
    for mid in ids:
        shop = db.execute('''SELECT m.* FROM merchants m JOIN merchant_accounts a ON a.merchant_id=m.id
            JOIN users u ON u.id=a.user_id AND u.disabled=0 WHERE m.id=? AND m.active=1 AND NOT m.deleted''',
            (mid,)).fetchone()
        if not shop or not dispatch_point(shop['lat'],shop['lon']):
            raise ValueError('أحد المحلات غير متاح للطلب المجمع')
        if shop['category'] in HEALTH_CATEGORIES:
            raise ValueError(HEALTH_DISABLED_MESSAGE)
        require_open_merchant(shop)
        if any(shop['area'] != other['area'] or pickup_distance_km(other,shop) > MAX_PICKUP_DISTANCE_KM
               for other in shops):
            raise ValueError('اختار محلات في نفس المنطقة وقريبة من بعض في حدود ١ كم')
        shops.append(shop)
    return shops


def delivery_points(db,data):
    kind=data.get('kind')
    if kind not in ('products','delivery','ride'): raise ValueError('نوع الخدمة لا يدعم حساب الطريق')
    if kind=='products':
        m=db.execute('SELECT name,lat,lon,opens_at,closes_at FROM merchants WHERE id=? AND active=1',(int(data.get('merchant_id') or 0),)).fetchone()
        if not m: raise ValueError('اختر محلًا متاحًا')
        require_open_merchant(m)
        origin=[m['lat'],m['lon']]
    else: origin=[data.get('pickup_lat'),data.get('pickup_lon')]
    dest=[data.get('latitude'),data.get('longitude')]
    try: points=[float(x) for x in origin+dest]
    except (TypeError,ValueError): raise ValueError('حدد نقطتي الاستلام والتسليم على الخريطة لحساب الكيلومترات')
    if not all(math.isfinite(x) for x in points) or not (-90<=points[0]<=90 and -180<=points[1]<=180 and -90<=points[2]<=90 and -180<=points[3]<=180):
        raise ValueError('إحداثيات غير صحيحة')
    return points


def google_maps_request(url, body, field_mask, *, timeout=12):
    key = os.environ.get('WALLAHA_GOOGLE_MAPS_SERVER_KEY', '').strip()
    request = Request(url, data=json.dumps(body).encode('utf-8'), headers={
        'Content-Type': 'application/json', 'X-Goog-Api-Key': key,
        'X-Goog-FieldMask': field_mask,
    }, method='POST')
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read(1_000_000))


ROUTE_DISTANCE_CACHE = {}
ROUTE_DISTANCE_LOCK = Lock()
ROUTE_DISTANCE_PENDING = {}

def road_km(points):
    # Cache road distance only; prices and discounts are always read anew.
    provider=hashlib.sha256(os.environ.get('WALLAHA_GOOGLE_MAPS_SERVER_KEY','').strip().encode()).hexdigest()
    key=(provider,tuple(points))
    current=time.monotonic()
    with ROUTE_DISTANCE_LOCK:
        cached=ROUTE_DISTANCE_CACHE.get(key)
        if cached and current-cached[0]<86400: return cached[1]
        pending=ROUTE_DISTANCE_PENDING.get(key)
        owner=pending is None
        if owner:
            pending=ROUTE_DISTANCE_PENDING[key]=Future()
    if not owner:
        return pending.result()
    try:
        distance=fetch_road_km(points)
        with ROUTE_DISTANCE_LOCK:
            if len(ROUTE_DISTANCE_CACHE)>=2048: ROUTE_DISTANCE_CACHE.pop(next(iter(ROUTE_DISTANCE_CACHE)))
            ROUTE_DISTANCE_CACHE[key]=(time.monotonic(),distance)
        pending.set_result(distance)
        return distance
    except Exception as exc:
        pending.set_exception(exc)
        raise
    finally:
        with ROUTE_DISTANCE_LOCK:
            ROUTE_DISTANCE_PENDING.pop(key,None)


def fetch_road_km(points):
    lat,lon,dlat,dlon=points
    if os.environ.get('WALLAHA_GOOGLE_MAPS_SERVER_KEY', '').strip():
        try:
            result=google_maps_request('https://routes.googleapis.com/directions/v2:computeRoutes', {
                'origin': {'location': {'latLng': {'latitude': lat, 'longitude': lon}}},
                'destination': {'location': {'latLng': {'latitude': dlat, 'longitude': dlon}}},
                'travelMode': 'DRIVE', 'routingPreference': 'TRAFFIC_UNAWARE',
            }, 'routes.distanceMeters')
            meters=float(result['routes'][0]['distanceMeters'])
            if not math.isfinite(meters) or not 0<=meters<=500_000: raise ValueError()
            return round(meters/1000,3)
        except Exception:
            raise ValueError('تعذر حساب الطريق عبر خرائط جوجل. راجع النقطتين وحاول مرة أخرى')
    url=f'https://router.project-osrm.org/route/v1/driving/{lon},{lat};{dlon},{dlat}?overview=false'
    try:
        with urlopen(url,timeout=12) as response: result=json.loads(response.read(1_000_000))
        meters=float(result['routes'][0]['distance'])
        if result.get('code')!='Ok' or not math.isfinite(meters) or not 0<=meters<=500_000: raise ValueError()
        return round(meters/1000,3)
    except Exception:
        raise ValueError('تعذر حساب طريق الشوارع. حاول مرة أخرى؛ لم تُحسب رسوم بديلة')


def calculate_distance_fee(km, base_km, base_fee, extra_rate):
    distance=Decimal(str(km))
    threshold=Decimal(str(base_km))
    extra_km=max(0,int((distance-threshold).to_integral_value(rounding=ROUND_CEILING)))
    return (Decimal(str(base_fee))+Decimal(str(extra_rate))*extra_km).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)


def normalize_contact_phone(value, contact=''):
    # Arabic WebViews can include invisible bidi marks or localized formatting around phone digits.
    digits_map=str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹','01234567890123456789')
    raw=str(value or '').translate(digits_map)
    raw=''.join(char for char in raw if not unicodedata.category(char).startswith('C'))
    number=''.join(char for char in raw if char.isdigit())
    if number.startswith('0020'):
        number='0'+number[4:]
    elif number.startswith('20') and len(number)==12:
        number='0'+number[2:]
    if not 7 <= len(number) <= 25:
        message=f'رقم تليفون {contact} غير صحيح' if contact else 'اكتب رقم تليفون صحيح للمرسل والمستلم'
        raise ValueError(message)
    return number


def discount_reason_input(data):
    reason = data.get('reason', '')
    if not isinstance(reason, str) or len(reason.strip()) > 120:
        raise ValueError('اكتب سبب الخصم في ١٢٠ حرفًا أو أقل')
    return reason.strip()


def applied_scope_reasons(terms, scope, base_cents, tier_cents):
    recurring = terms[scope + '_recurring']
    fixed = recurring + terms[scope + '_reward_cents']
    if base_cents <= 0:
        return []
    if tier_cents > 0 and min(base_cents, tier_cents) >= min(base_cents, fixed):
        return [terms['tier_reason']]
    reasons = []
    if recurring > 0:
        reasons.append(terms[scope + '_recurring_reason'])
    if min(base_cents, fixed) > min(base_cents, max(recurring, tier_cents)):
        reasons.append(terms[scope + '_reward_reason'])
    return reasons


def customer_discount_terms(db,user_id):
    user=db.execute("SELECT COALESCE(shipping_discount_cents,0) AS shipping_recurring,shipping_discount_reason,order_discount_reason,COALESCE(order_discount_cents,0) AS order_recurring,COALESCE(customer_tier_last_reward_orders,0) AS tier_last_reward_orders,welcome_shipping_percent,welcome_shipping_orders FROM users WHERE id=? AND role='customer'",(user_id,)).fetchone()
    if not user: return {'shipping_recurring':0,'order_recurring':0,'shipping_reward_id':None,'shipping_reward_cents':0,'order_reward_id':None,'order_reward_cents':0,'completed_orders':0,'tier_last_reward_orders':0,'tier_threshold':0,'tier_percent':0.0,'tier_scope':'shipping'}
    shipping=db.execute("SELECT id,amount_cents,reason FROM featured_rewards WHERE user_id=? AND kind='customer_shipping' AND used_order_id IS NULL ORDER BY id LIMIT 1",(user_id,)).fetchone()
    order=db.execute("SELECT id,amount_cents,reason FROM featured_rewards WHERE user_id=? AND kind='customer_order' AND used_order_id IS NULL ORDER BY id LIMIT 1",(user_id,)).fetchone()
    completed=int(db.execute("SELECT COUNT(*) FROM orders WHERE user_id=? AND status='delivered'",(user_id,)).fetchone()[0] or 0)
    settings={r['key']:r['value'] for r in db.execute("SELECT key,value FROM settings WHERE key IN ('customer_tier_threshold','customer_tier_percent','customer_tier_scope','customer_tier_reason')")}
    threshold=max(0,int(float(settings.get('customer_tier_threshold',0) or 0)))
    percent=float(settings.get('customer_tier_percent',0) or 0)
    scope=settings.get('customer_tier_scope','shipping') if settings.get('customer_tier_scope') in ('shipping','order') else 'shipping'
    last_reward_orders=max(0,int(user['tier_last_reward_orders'] or 0))
    reserved=db.execute("SELECT 1 FROM orders WHERE user_id=? AND tier_reward_base IS NOT NULL AND status NOT IN ('delivered','cancelled','returned') LIMIT 1",(user_id,)).fetchone()
    if threshold<=0 or completed<last_reward_orders+threshold or reserved: percent=0.0
    welcome_percent=user['welcome_shipping_percent']
    welcome_remaining=0
    if welcome_percent>0 and user['welcome_shipping_orders']>0:
        used=db.execute("SELECT COUNT(*) FROM orders WHERE user_id=? AND welcome_shipping_used=1 AND status NOT IN ('cancelled','returned')",(user_id,)).fetchone()[0]
        welcome_remaining=max(0,user['welcome_shipping_orders']-used)
    return {'shipping_recurring':int(user['shipping_recurring'] or 0),'order_recurring':int(user['order_recurring'] or 0),
            'shipping_recurring_reason':user['shipping_discount_reason'],'order_recurring_reason':user['order_discount_reason'],
            'shipping_reward_reason':shipping['reason'] if shipping else '', 'order_reward_reason':order['reason'] if order else '',
            'tier_reason':settings.get('customer_tier_reason',''),
            'welcome_shipping_percent':welcome_percent if welcome_remaining else 0,
            'welcome_shipping_remaining':welcome_remaining,
            'shipping_reward_id':shipping['id'] if shipping else None,'shipping_reward_cents':int(shipping['amount_cents']) if shipping else 0,
            'order_reward_id':order['id'] if order else None,'order_reward_cents':int(order['amount_cents']) if order else 0,
            'completed_orders':completed,'tier_last_reward_orders':last_reward_orders,'tier_threshold':threshold,'tier_percent':percent,'tier_scope':scope}


def percent_discount_cents(amount_cents,percent):
    if amount_cents<=0 or percent<=0: return 0
    return int((Decimal(amount_cents)*Decimal(str(percent))/Decimal('100')).quantize(Decimal('1'),rounding=ROUND_HALF_UP))


def welcome_shipping_cents(kind, original_cents, terms):
    return percent_discount_cents(original_cents,terms.get('welcome_shipping_percent',0)) if kind in ('products','delivery') else 0


STORE_RATE_KEYS=('delivery_base_km','delivery_base_fee','delivery_extra_rate')
PARCEL_RATE_KEYS=('parcel_base_km','parcel_base_fee','parcel_extra_rate')


def seed_parcel_rate(db):
    # Snapshot the existing tariff once, including installations configured after setup.
    prices=dict(db.execute('SELECT key,value FROM settings WHERE key IN (?,?,?)',STORE_RATE_KEYS))
    if all(prices.get(k) for k in STORE_RATE_KEYS):
        db.executemany('INSERT OR IGNORE INTO settings(key,value) VALUES (?,?)',
                       [(key,prices[source]) for key,source in zip(PARCEL_RATE_KEYS,STORE_RATE_KEYS)])


def delivery_rate(db, kind, vehicle):
    if kind=='ride':
        key=RIDE_RATE_KEYS.get(vehicle)
        if not key or not db.execute('SELECT 1 FROM services WHERE key=? AND active=1',(key,)).fetchone():
            raise ValueError('المركبة غير متاحة')
        keys=(key+'_base_km',key+'_base',key+'_extra')
        error='لم تحدد الإدارة تسعيرة هذه المركبة بعد'
    else:
        keys=PARCEL_RATE_KEYS if kind=='delivery' else STORE_RATE_KEYS
        error='لم تُفعّل الإدارة تسعير الكيلومتر بعد'
    prices={r['key']:r['value'] for r in db.execute('SELECT key,value FROM settings WHERE key IN (?,?,?)',keys)}
    if not all(prices.get(k) for k in keys):
        raise ValueError(error)
    return tuple(Decimal(prices[k]) for k in keys)


def check_service_kind(kind):
    if kind == 'ride':
        raise ValueError('خدمة المشاوير غير متاحة حاليًا')


def quote_delivery(db,user_id,data):
    check_service_kind(data.get('kind'))
    kind=data.get('kind')
    vehicle=str(data.get('vehicle',''))
    base_km,base,extra=delivery_rate(db,kind,vehicle)
    shops = combined_pickups(db,data)
    points = delivery_points(db,data)
    extra_pickup_cents = (len(shops)-1)*pickup_fee_cents(db) if shops else 0
    last_pickup = [shops[-1]['lat'],shops[-1]['lon']] if shops else points[:2]
    km = road_km(last_pickup + points[2:])
    original_fee = float(calculate_distance_fee(km,base_km,base,extra) + Decimal(extra_pickup_cents)/100)
    original_fee_cents=int((Decimal(str(original_fee))*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
    terms=customer_discount_terms(db,user_id)
    featured=db.execute("SELECT id,amount_cents,reason FROM featured_rewards WHERE user_id=? AND kind='discount' AND used_order_id IS NULL ORDER BY id LIMIT 1",(user_id,)).fetchone() if kind=='delivery' else None
    fixed_shipping=terms['shipping_reward_cents']+terms['shipping_recurring']
    tier_shipping=percent_discount_cents(original_fee_cents,terms['tier_percent']) if terms['tier_scope']=='shipping' else 0
    shipping_discount_cents=min(original_fee_cents,max(fixed_shipping,tier_shipping,welcome_shipping_cents(kind,original_fee_cents,terms)))
    fee=max(0,original_fee_cents-shipping_discount_cents)/100
    order_discount_cents=terms['order_reward_cents']+terms['order_recurring']
    payload={'user_id':user_id,'kind':kind,'points':points,'km':km,'rate':float(extra),'base_km':float(base_km),'base_fee':float(base),'original_fee':original_fee,'fee':fee,'customer_shipping_discount_cents':shipping_discount_cents,'customer_order_discount_cents':order_discount_cents,'customer_featured_discount_cents':int(featured['amount_cents']) if featured else 0,'customer_featured_discount_id':featured['id'] if featured else None,'customer_shipping_reward_id':terms['shipping_reward_id'],'customer_order_reward_id':terms['order_reward_id'],'customer_shipping_recurring_cents':terms['shipping_recurring'],'customer_order_recurring_cents':terms['order_recurring'],'customer_tier_threshold':terms['tier_threshold'],'customer_tier_percent':terms['tier_percent'],'customer_tier_scope':terms['tier_scope'],'customer_completed_orders':terms['completed_orders'],'customer_tier_last_reward_orders':terms['tier_last_reward_orders'],'expires':int(time.time())+600}
    if shops:
        payload['pickups'] = [[shop['id'],shop['lat'],shop['lon']] for shop in shops]
        payload['extra_pickup_cents'] = extra_pickup_cents
    payload['discount_terms'] = terms
    payload['featured_reason'] = featured['reason'] if featured else ''
    if kind=='delivery':
        payload['return_percent']=float(db.execute("SELECT value FROM settings WHERE key='return_percent'").fetchone()[0])
    if kind=='ride': payload['vehicle']=vehicle
    body=base64.urlsafe_b64encode(json.dumps(payload,separators=(',',':')).encode()).decode()
    secret=db.execute("SELECT value FROM settings WHERE key='quote_secret'").fetchone()[0]
    signature=hmac.new(secret.encode(),body.encode(),hashlib.sha256).hexdigest()
    return {**payload,'quote_token':body+'.'+signature}


def verify_delivery_quote(db,user_id,data):
    try:
        body,signature=str(data.get('delivery_quote','')).split('.')
        secret=db.execute("SELECT value FROM settings WHERE key='quote_secret'").fetchone()[0]
        if not hmac.compare_digest(signature,hmac.new(secret.encode(),body.encode(),hashlib.sha256).hexdigest()): raise ValueError()
        q=json.loads(base64.urlsafe_b64decode(body))
        terms=customer_discount_terms(db,user_id)
        featured=db.execute("SELECT id,amount_cents,reason FROM featured_rewards WHERE user_id=? AND kind='discount' AND used_order_id IS NULL ORDER BY id LIMIT 1",(user_id,)).fetchone() if q.get('kind')=='delivery' else None
        original_cents=int((Decimal(str(q.get('original_fee',0)))*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
        fixed_shipping=terms['shipping_reward_cents']+terms['shipping_recurring']
        tier_shipping=percent_discount_cents(original_cents,terms['tier_percent']) if terms['tier_scope']=='shipping' else 0
        expected_shipping=min(original_cents,max(fixed_shipping,tier_shipping,welcome_shipping_cents(q['kind'],original_cents,terms)))
        if q['user_id']!=user_id or q['kind']!=data['kind'] or q['expires']<int(time.time()) or q['points']!=delivery_points(db,data) or (q['kind']=='ride' and q.get('vehicle')!=data.get('vehicle')): raise ValueError()
        shops = combined_pickups(db,data)
        if q.get('pickups',[]) != [[shop['id'],shop['lat'],shop['lon']] for shop in shops]:
            raise ValueError()
        if shops and q.get('extra_pickup_cents') != (len(shops)-1)*pickup_fee_cents(db):
            raise ValueError()
        if tuple(Decimal(str(q[key])) for key in ('base_km','base_fee','rate')) != delivery_rate(db,q['kind'],q.get('vehicle')):
            raise ValueError()
        if q['kind']=='delivery' and float(db.execute("SELECT value FROM settings WHERE key='return_percent'").fetchone()[0])!=q.get('return_percent'):
            raise ValueError()
        if q.get('customer_shipping_reward_id')!=terms['shipping_reward_id'] or q.get('customer_order_reward_id')!=terms['order_reward_id'] or q.get('customer_shipping_recurring_cents')!=terms['shipping_recurring'] or q.get('customer_order_recurring_cents')!=terms['order_recurring'] or q.get('customer_shipping_discount_cents')!=expected_shipping or q.get('customer_order_discount_cents')!=terms['order_reward_cents']+terms['order_recurring'] or q.get('customer_featured_discount_id')!=(featured['id'] if featured else None) or q.get('customer_featured_discount_cents')!=(int(featured['amount_cents']) if featured else 0) or q.get('customer_tier_threshold')!=terms['tier_threshold'] or q.get('customer_tier_percent')!=terms['tier_percent'] or q.get('customer_tier_scope')!=terms['tier_scope'] or q.get('customer_completed_orders')!=terms['completed_orders'] or q.get('customer_tier_last_reward_orders')!=terms['tier_last_reward_orders']: raise ValueError()
        if 'discount_terms' in q and (q['discount_terms'] != terms or q.get('featured_reason','') != (featured['reason'] if featured else '')):
            raise ValueError()
        return q
    except (ValueError,KeyError,TypeError,InvalidOperation):
        raise ValueError('احسب رسوم التوصيل مجددًا بعد تحديد الموقع؛ عرض السعر غير صالح أو انتهت صلاحيته')


def dispatch_point(lat, lon):
    if lat is None or lon is None: return None
    try: point=(float(lat),float(lon))
    except (ValueError,TypeError): return None
    return point if all(math.isfinite(v) for v in point) and -90<=point[0]<=90 and -180<=point[1]<=180 else None


def dispatch_origin(order, merchant=None):
    """Rank drivers around the pickup point, never a shipment's destination."""
    pickup=dispatch_point(order['pickup_lat'],order['pickup_lon'])
    if order['kind']=='products':
        if order['shop_anywhere']:
            return dispatch_point(order['latitude'],order['longitude'])
        return pickup or (dispatch_point(merchant['lat'],merchant['lon']) if merchant else None)
    return pickup


def dispatch_driver_has_fresh_gps(driver):
    if not dispatch_point(driver['lat'],driver['lon']) or not driver['location_at']: return False
    try:
        timestamp=datetime.fromisoformat(driver['location_at'])
        if timestamp.tzinfo is None: timestamp=timestamp.replace(tzinfo=timezone.utc)
        age=time.time()-timestamp.timestamp()
        return -60<=age<=300
    except (ValueError,TypeError,OverflowError): return False


def merchant_shop(db, user_id):
    return db.execute('''SELECT m.id,m.name,m.category,m.product_discount_percent,m.product_discount_ids FROM merchants m
        JOIN merchant_accounts a ON a.merchant_id=m.id
        WHERE a.user_id=? AND m.active=1 AND m.deleted=0''',(user_id,)).fetchone()


def create_store_account(db, merchant_id, name, username, password):
    if db.execute('SELECT 1 FROM users WHERE username=?',(username,)).fetchone():
        raise ValueError('اسم المستخدم مستخدم بالفعل. اختر اسمًا مختلفًا.')
    user_id=create_user(db,name,'merchant:'+username,'merchant',password,username)
    db.execute('INSERT INTO merchant_accounts VALUES (?,?)',(merchant_id,user_id))


def cash_store_returns_enabled():
    # Keep the existing failure-only flow until the payout policy is approved.
    return os.environ.get('WALLAHA_CASH_STORE_RETURNS') == 'zero_payout'


def store_pickup_qr(order_id, secret):
    return f'walla3ha:pickup:{order_id}:{secret}'


def store_waits_for_preparation(db, order):
    pickup_status = db.execute('SELECT COUNT(*), COUNT(secret) FROM order_pickups WHERE order_id=?',
                               (order['id'],)).fetchone()
    if pickup_status[0]:
        return pickup_status[0] != pickup_status[1]
    if order['kind'] != 'products' or order['shop_anywhere']:
        return False
    if order['pharmacy_reply'] is None and not db.execute('SELECT 1 FROM merchant_accounts WHERE merchant_id=?', (order['merchant_id'],)).fetchone():
        return False
    return not db.execute('SELECT 1 FROM merchant_handoffs WHERE order_id=?', (order['id'],)).fetchone()


def pending_store_item(db, order_id):
    return db.execute('''SELECT i.rowid AS item_id,u.revision,i.* FROM store_unavailable u
        JOIN order_items i ON i.rowid=u.item_id AND i.order_id=u.order_id
        WHERE u.order_id=?''',(order_id,)).fetchone()


def store_item_cents(amount):
    return int((Decimal(str(amount))*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))


def order_item_amount(item):
    if item['line_cents'] is not None:
        return Decimal(item['line_cents'])/100
    if item['requested_amount'] is not None:
        return Decimal(str(item['requested_amount']))
    return Decimal(str(item['unit_price']))*Decimal(str(item['quantity']))


def store_order_cents(order, items):
    value = (sum(order_item_amount(item) for item in items) if items
             else Decimal(str(order['total'])) - Decimal(str(order['delivery_fee'])))
    return max(0, store_item_cents(value))


def store_wallet(db, shop_id):
    entries = db.execute("""SELECT o.id, o.status, o.total, o.delivery_fee, oi.rowid AS item_id,
        oi.quantity, oi.requested_amount, oi.unit_price, oi.line_cents
        FROM orders o JOIN merchant_order_pickups h ON h.order_id=o.id
        LEFT JOIN order_items oi ON oi.order_id=o.id AND (NOT h.combined OR oi.pickup_merchant_id=h.merchant_id)
        WHERE h.merchant_id=? AND o.kind='products' AND NOT o.shop_anywhere
        AND (o.status='delivered' OR (
            o.status IN ('picked_up','on_way') AND o.payment_status='confirmed' AND o.medicine_review=0
            AND (NOT o.prescription_only OR o.quote_accepted)))
        ORDER BY o.id""", (shop_id,))
    wallet = {'balance_cents': 0, 'pending_cents': 0}
    for _, group in groupby(entries, key=lambda entry: entry['id']):
        order = next(group)
        items = [order, *group] if order['item_id'] is not None else []
        key = 'balance_cents' if order['status'] == 'delivered' else 'pending_cents'
        wallet[key] += store_order_cents(order, items)
    return wallet


def store_statement(db, shop_id, month):
    if month == 'current':
        month = datetime.now(CAIRO).strftime('%Y-%m')
    if not re.fullmatch(r'20[0-9]{2}-(0[1-9]|1[012])', month):
        raise ValueError('شهر غير صالح')
    start = datetime.fromisoformat(month+'-01').replace(tzinfo=CAIRO)
    end = (start + timedelta(days=32)).replace(day=1)
    bounds = [t.astimezone(timezone.utc).isoformat() for t in (start, end)]
    entries = db.execute("""SELECT o.id, o.order_number, o.created_at, o.status, o.payment,
        o.payment_channel, o.total, o.delivery_fee, h.combined, oi.rowid AS item_id,
        oi.quantity, oi.requested_amount, oi.unit_price, oi.line_cents
        FROM orders o JOIN merchant_order_pickups h ON h.order_id=o.id
        LEFT JOIN order_items oi ON oi.order_id=o.id AND (NOT h.combined OR oi.pickup_merchant_id=h.merchant_id)
        WHERE h.merchant_id=? AND o.kind='products' AND NOT o.shop_anywhere
        AND o.created_at>=? AND o.created_at<?
        AND o.status IN ('delivered','picked_up','on_way','returning','returned','delivery_failed','cancelled')
        ORDER BY o.id DESC""", (shop_id, *bounds))
    orders = []
    for _, group in groupby(entries, key=lambda entry: entry['id']):
        order = next(group)
        items = [order, *group] if order['item_id'] is not None else []
        cents = 0 if order['combined'] and not items else store_order_cents(order, items)
        orders.append(dict(number=order['order_number'] or order['id'], created_at=order['created_at'],
                           status=order['status'], cents=cents,
                           channel='cash' if order['payment']=='cash' else order['payment_channel'] or 'unknown'))
    return dict(month=month, orders=orders)


def order_line_cents(unit_price, quantity):
    return store_item_cents(Decimal(str(unit_price))*Decimal(str(quantity)))


def store_replacement(db, order, item, product_id=None):
    sql='''SELECT * FROM products WHERE merchant_id=? AND id<>? AND active=1
        AND deleted=0 AND price_pending=0 AND price>0 AND stock>0 AND NOT requires_prescription
        AND EXISTS (SELECT 1 FROM categories c WHERE c.name=products.category AND c.active=1 AND c.deleted=0)'''
    discounts=merchant_product_discounts(db)
    args=[order['merchant_id'],item['product_id']]
    if product_id is not None:
        sql+=' AND id=?'
        args.append(product_id)
    for product in db.execute(sql+' ORDER BY name',args):
        weighted=sold_by_weight(product)
        if product['category'] in HEALTH_CATEGORIES or weighted!=(item['unit']=='كجم'):
            continue
        basis=weight_basis(product) if weighted else 1
        unit_price=merchant_product_price(product,discounts)/basis
        quantity=float(item['requested_amount'])/unit_price if item['requested_amount'] is not None else item['quantity']
        if sale_step_grams(product):
            if item['requested_amount'] is not None:
                continue
            try:
                quantity=order_quantity(product,quantity)
            except ValueError:
                continue
        if quantity/basis<=product['stock']:
            cents=store_item_cents(item['requested_amount']) if item['requested_amount'] is not None else order_line_cents(unit_price,quantity)
            yield {'id':product['id'],'name':product['name'],'quantity':quantity,'unit_price':unit_price,
                   'stock_quantity':quantity/basis,'cents':cents,'line_cents':cents if sale_step_grams(product) else None}


def store_item_total(order, item, replacement_cents):
    original=store_item_cents(order_item_amount(item))
    total=store_item_cents(order['total'])
    return max(0,total+replacement_cents-original)


def assign(db, oid):
    # Serialize selection and reservation so two concurrent orders cannot claim one driver.
    if not db.in_transaction:
        db.execute('BEGIN IMMEDIATE')
    o = db.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
    if not o or o['status'] not in ('new','awaiting_driver','offered') or o["payment_status"] != "confirmed" or (o['kind']!='products' and not o['quote_accepted']) or o['medicine_review'] or (o['prescription_only'] and not o['quote_accepted']):
        return
    if store_waits_for_preparation(db,o):
        return
    merchant = db.execute('SELECT area,lat,lon FROM merchants WHERE id=?',(o['merchant_id'],)).fetchone() if o['merchant_id'] else None
    # Area labels and featured status must not override distance from pickup.
    origin=dispatch_origin(o,merchant)
    if origin is None:
        db.execute("UPDATE orders SET driver_id=NULL,status='awaiting_driver',offer_until=NULL WHERE id=? AND (status<>'awaiting_driver' OR driver_id IS NOT NULL OR offer_until IS NOT NULL)",(oid,))
        if o['status']!='awaiting_driver': log(db,oid,'بانتظار تحديد موقع الاستلام لتوزيع الطلب')
        return
    query = """SELECT d.id,d.lat,d.lon,d.location_at,d.area,d.vehicle_type,d.featured,d.cash_limit_cents,d.debt_limit_cents,d.debt_grace_cents,
        EXISTS (SELECT 1 FROM order_declines x WHERE x.order_id=? AND x.driver_id=d.id) AS declined FROM drivers d JOIN users du ON du.id=d.user_id WHERE du.disabled=0 AND d.identity_blocked_shift IS NULL AND d.available=1 AND d.break_until<=?
        AND NOT EXISTS (SELECT 1 FROM orders x WHERE x.driver_id=d.id AND x.id<>?
            AND x.status IN ('offered','assigned','quote_pending','ready','picked_up','on_way','returning'))
        AND NOT EXISTS (SELECT 1 FROM order_offer_timeouts t WHERE t.order_id=? AND t.driver_id=d.id AND t.retry_after>?)
        AND EXISTS (SELECT 1 FROM driver_shifts s WHERE s.driver_id=d.id AND s.ended_at IS NULL AND unixepoch(s.started_at)+3600*(s.duration_hours+s.extra_hours)>? AND (s.started_at>? OR s.second_selfie IS NOT NULL))"""
    params = (oid,int(time.time()),oid,oid,int(time.time()),int(time.time()),datetime.fromtimestamp(time.time()-21600,timezone.utc).isoformat(timespec='seconds'))
    if o['kind']=='ride':
        query += ' AND d.vehicle_type=?'
        params += (o['vehicle'],)
    if db.execute("SELECT sqlite_compileoption_used('ENABLE_MATH_FUNCTIONS')").fetchone()[0]:
        # The haversine term is monotonic in great-circle distance. Stream
        # nearest first so only the candidates we need cross into Python.
        query += """ ORDER BY declined,
            pow(sin(radians(d.lat-?)/2),2) +
            cos(radians(?))*cos(radians(d.lat))*pow(sin(radians(d.lon-?)/2),2), d.id"""
        candidates = db.execute(query, params + (origin[0], origin[0], origin[1]))
    else:
        point = dict(lat=origin[0],lon=origin[1])
        candidates = sorted((row for row in db.execute(query,params) if dispatch_point(row['lat'],row['lon'])),
                            key=lambda row:(row['declined'],pickup_distance_km(point,row),row['id']))
    d=next((row for row in candidates if dispatch_driver_has_fresh_gps(row)
            and not wallet_dispatch_message(db,row)), None)
    if isinstance(candidates, sqlite3.Cursor):
        candidates.close()
    if d:
        if not o['commission_locked']:
            percent,share,net=order_commission_split(db,o,d['vehicle_type'])
            db.execute('UPDATE orders SET commission_percent=?,commission_cents=?,driver_earning_cents=?,commission_locked=1 WHERE id=?',(percent,share,net,oid))
        db.execute("UPDATE orders SET driver_id=?,status='offered',offer_until=? WHERE id=?", (d['id'],int(time.time())+90,oid))
        if d['declined']:
            log(db, oid, 'أُعيد عرض الطلب على طيار سبق له الاعتذار لعدم توفر بديل')
        else:
            log(db, oid, "عُرض الطلب تلقائيًا على أقرب طيار متاح إلى "+("المحل" if o['kind']=='products' and not o['shop_anywhere'] else "مكان المرسل" if o['kind']=='delivery' else "نقطة الاستلام"))
    else:
        db.execute("UPDATE orders SET driver_id=NULL,status='awaiting_driver',offer_until=NULL WHERE id=? AND (status<>'awaiting_driver' OR driver_id IS NOT NULL OR offer_until IS NOT NULL)", (oid,))
        if o['status']!='awaiting_driver': log(db, oid, "بانتظار طيار متاح بشيفت نشط وموقع GPS حديث")


def release_wallet_offers(db, driver_id):
    if driver_id is None or not wallet_dispatch_message(db,wallet_limits(db,driver_id)):
        return
    for offer in db.execute("SELECT id FROM orders WHERE driver_id=? AND status='offered'", (driver_id,)).fetchall():
        log(db,offer['id'],'أُعيد توزيع العرض بعد وصول الطيار إلى حد المحفظة')
        assign(db, offer['id'])


def expire_driver_shifts(db):
    due = """SELECT driver_id,started_at,duration_hours,extra_hours FROM driver_shifts
        WHERE ended_at IS NULL AND unixepoch(started_at)+3600*(duration_hours+extra_hours)<=?"""
    clock=int(time.time())
    if not db.execute(due+' LIMIT 1',(clock,)).fetchone():
        return
    if not db.in_transaction:
        db.execute('BEGIN IMMEDIATE')
    for row in db.execute(due,(clock,)).fetchall():
        did=row['driver_id']
        end=datetime.fromisoformat(row['started_at'])+timedelta(hours=row['duration_hours']+row['extra_hours'])
        db.execute('UPDATE driver_shifts SET ended_at=?,auto_ended=1 WHERE driver_id=? AND ended_at IS NULL',(end.isoformat(),did))
        db.execute('UPDATE drivers SET available=0,break_until=0 WHERE id=?',(did,))
        for offer in db.execute("SELECT id FROM orders WHERE driver_id=? AND status='offered'",(did,)).fetchall():
            assign(db,offer['id'])


def refresh_offers(db):
    expire_driver_shifts(db)
    # Avoid retrying the entire queue on every poll while every courier
    # is occupied. Expired offers must always be released first.
    clock = int(time.time())
    if not db.execute("SELECT 1 FROM orders WHERE status='offered' AND offer_until<? LIMIT 1", (clock,)).fetchone():
        if not db.execute("SELECT 1 FROM orders WHERE status='awaiting_driver' LIMIT 1").fetchone():
            return
        if not db.execute('''SELECT 1 FROM drivers d WHERE d.available=1 AND d.break_until<=?
                AND NOT EXISTS (SELECT 1 FROM orders o WHERE o.driver_id=d.id
                    AND o.status IN ('offered','assigned','ready','picked_up','on_way','returning'))
                LIMIT 1''',(clock,)).fetchone():
            return
    if not db.in_transaction:
        db.execute('BEGIN IMMEDIATE')
    for o in db.execute("SELECT id,driver_id FROM orders WHERE status='offered' AND offer_until<?",(int(time.time()),)).fetchall():
        db.execute('INSERT INTO order_offer_timeouts(order_id,driver_id,retry_after) VALUES (?,?,?) ON CONFLICT(order_id,driver_id) DO UPDATE SET retry_after=excluded.retry_after',(o['id'],o['driver_id'],int(time.time())+30))
        log(db,o['id'],'انتهت مهلة قبول المندوب؛ يجري البحث عن التالي')
        assign(db,o['id'])
    for o in db.execute("SELECT id FROM orders WHERE status='awaiting_driver'").fetchall():
        assign(db,o['id'])


def product_illustration(name,category):
    title=xml_escape(name);label=xml_escape(name.split('—')[0].strip());size=xml_escape(name.split('—')[-1].strip() if '—' in name else '')
    tone=['#fff0df','#eef6e8','#fcebea','#eaf2fc'][int(hashlib.sha256(name.encode()).hexdigest()[:4],16)%4]
    def has(*terms): return any(t in name for t in terms)
    art=''
    if category=='خضار':
        if has('بقدونس','جرجير','كزبرة','شبت','نعناع','خس','سبانخ','ملوخية','بصل أخضر'):
            art='<path d="M143 155L162 85M157 156L185 100M168 155L132 90" stroke="#50984a" stroke-width="7"/>' + ''.join(f'<ellipse cx="{x}" cy="{y}" rx="22" ry="13" transform="rotate({r} {x} {y})" fill="{c}"/>' for x,y,r,c in [(140,84,-35,'#539b45'),(172,76,30,'#3b813c'),(181,108,-35,'#64aa4d'),(129,110,40,'#70b151'),(155,120,-30,'#448b40')])
        elif has('جزر','بطاطا'):
            art='<path d="M140 75Q175 70 184 92L132 165Q126 170 129 158Z" fill="#eb8a32"/><path d="M147 77L141 49M156 75L165 45M166 77L185 52" stroke="#4a944c" stroke-width="7" stroke-linecap="round"/><path d="M142 111L154 113M133 137L145 139" stroke="#cf6d22" stroke-width="3"/>'
        elif has('خيار','كوسة','باذنجان','موز'):
            color='#683c80' if has('باذنجان') else '#efca4a' if has('موز') else '#55924e'
            art=f'<path d="M130 70C104 90 117 160 154 165Q174 172 184 145C163 145 150 90 158 72Z" fill="{color}"/><path d="M143 76L158 61" stroke="#4b7d3c" stroke-width="8"/>'
        elif has('عنب'):
            art=''.join(f'<circle cx="{x}" cy="{y}" r="16" fill="#825eaa" stroke="#725096" stroke-width="2"/>' for x,y in [(140,87),(167,85),(127,112),(153,111),(179,110),(141,138),(167,137),(154,159)])+'<path d="M158 71Q151 47 179 45" fill="none" stroke="#548149" stroke-width="5"/>'
        else:
            color='#e85c4f' if has('طماطم','تفاح','فراولة') else '#e9aa46' if has('برتقال','يوسفي','مانجو') else '#e3cc64' if has('ليمون','جوافة') else '#d6bda0' if has('بطاطس','بصل','ثوم') else '#5e9b52'
            art=f'<ellipse cx="155" cy="119" rx="51" ry="43" fill="{color}"/><ellipse cx="136" cy="103" rx="10" ry="17" fill="#ffffff" opacity=".18"/><path d="M155 77L160 55" stroke="#55784b" stroke-width="6"/><path d="M158 69Q175 47 186 61Q177 79 158 69" fill="#659652"/>'
    elif category=='لحوم ودواجن':
        if has('سمك','جمبري'):
            art='<path d="M102 117Q148 56 195 118Q152 172 102 117L77 91L77 145Z" fill="#77a8b7"/><path d="M134 89L151 71L159 84M137 146L157 159L161 145" fill="#5b8b9c"/><circle cx="181" cy="112" r="5" fill="#24424c"/><path d="M163 99Q148 118 162 139" fill="none" stroke="#48788a" stroke-width="3"/>'
        elif has('دجاج','دبابيس','دجاجة','أجنحة','بط','أرانب','قوانص','بانيه','شيش'):
            art='<path d="M138 131L176 160" stroke="#ead4b9" stroke-width="16" stroke-linecap="round"/><circle cx="181" cy="164" r="11" fill="#f6e9d8"/><circle cx="178" cy="152" r="10" fill="#f6e9d8"/><path d="M110 77C158 59 181 113 145 142C112 164 78 98 110 77" fill="#dfab7f" stroke="#c98e68" stroke-width="5"/><path d="M114 83Q137 77 151 101" fill="none" stroke="#f4caaa" stroke-width="8" stroke-linecap="round"/>'
        else:
            art='<path d="M114 73C139 62 183 78 193 111C213 144 171 166 142 158C116 164 87 138 92 111Z" fill="#b95f62" stroke="#f0c4b1" stroke-width="9"/><path d="M137 85L154 115L145 145M111 116L156 119L182 142" fill="none" stroke="#f3c5b6" stroke-width="6"/><ellipse cx="166" cy="94" rx="13" ry="9" fill="#f3d9c6"/>'
    elif category=='أدوية':
        if has('ترمومتر'):
            art='<rect x="126" y="65" width="55" height="105" rx="22" fill="#f7fafc" stroke="#91c4d0" stroke-width="5"/><rect x="139" y="82" width="30" height="32" rx="5" fill="#bce1d6"/><text x="154" y="104" text-anchor="middle" font-size="14" fill="#305955">°C</text><circle cx="154" cy="136" r="6" fill="#64a8b9"/>'
        elif has('كمامات'):
            art='<path d="M115 91C79 81 79 150 115 140M197 91C231 81 231 150 197 140" fill="none" stroke="#87b8ce" stroke-width="5"/><rect x="109" y="85" width="91" height="66" rx="12" fill="#97d0e0"/><path d="M121 100H188M121 116H188M121 132H188" stroke="#d1edf3" stroke-width="4"/>'
        elif has('بلاستر','ضمادات','رباط','شاش','قطن'):
            art='<rect x="95" y="77" width="126" height="74" rx="31" transform="rotate(-25 158 114)" fill="#deb68b"/><rect x="135" y="86" width="46" height="57" rx="8" transform="rotate(-25 158 114)" fill="#f2d3ad"/><g fill="#b28a66"><circle cx="112" cy="120" r="3"/><circle cx="124" cy="114" r="3"/><circle cx="194" cy="98" r="3"/><circle cx="207" cy="91" r="3"/></g>'
        elif has('شامبو','كحول','غسول','جل','كريم','فازلين'):
            art='<rect x="131" y="49" width="47" height="25" rx="5" fill="#64a7b9"/><rect x="117" y="71" width="75" height="94" rx="18" fill="#f9fcfc" stroke="#b7dce2" stroke-width="4"/><rect x="119" y="102" width="71" height="39" fill="#91c7ce"/><path d="M154 110V132M143 121H165" stroke="white" stroke-width="5"/>'
        else:
            art='<rect x="107" y="67" width="98" height="102" rx="13" fill="#f8fcff" stroke="#aec9df" stroke-width="4"/><path d="M108 79H204V109H108Z" fill="#8bc7c3"/><path d="M146 126H165M155 117V136" stroke="#62aaa5" stroke-width="5"/><path d="M123 151H184" stroke="#d3e3ef" stroke-width="5"/>'
    elif has('زيت','خل','مياه','عصير','مشروب','سائل','جل غسيل','منعم','منظف','مبيض'):
        color='#efd164' if has('زيت') else '#dba54f' if has('عصير') else '#9cd2e7' if has('مياه') else '#76b7a7'
        art=f'<rect x="139" y="47" width="32" height="20" rx="5" fill="#687f78"/><path d="M139 65H171V77Q190 85 190 103V161Q156 173 120 161V103Q120 84 139 77Z" fill="{color}" stroke="#ffffff" stroke-width="4"/><rect x="122" y="110" width="66" height="33" rx="5" fill="#fffdf5"/><path d="M135 90V105" stroke="#ffffff" stroke-width="5" opacity=".7"/>'
    elif has('لبن','زبادي','جبنة','زبدة'):
        art='<path d="M121 80L146 55H188L201 80V167H112V83Z" fill="#fafcff" stroke="#b4cfdf" stroke-width="4"/><path d="M121 80H201L188 55H146Z" fill="#75b4cd"/><path d="M145 57V79" stroke="#e5f2fa" stroke-width="4"/><path d="M113 111H200V151H113Z" fill="#9dcdda"/><circle cx="156" cy="132" r="12" fill="#fff"/>'
    elif has('بيض'):
        art='<path d="M89 135L105 164H210L227 135Z" fill="#b69a76"/>'+''.join(f'<ellipse cx="{x}" cy="{y}" rx="17" ry="24" fill="{c}" stroke="#e4d4bd" stroke-width="2"/>' for x,y,c in [(119,112,'#f9eee0'),(155,104,'#f3e4cf'),(191,112,'#fff5e8')])
    elif has('تونة','سردين','معلب','ذرة'):
        art='<rect x="111" y="79" width="90" height="77" rx="8" fill="#dc9163"/><ellipse cx="156" cy="80" rx="45" ry="12" fill="#dce4e4" stroke="#a5b3b5" stroke-width="3"/><ellipse cx="156" cy="154" rx="45" ry="10" fill="#c77a50"/><path d="M115 98H197V137H115Z" fill="#fff5df"/><ellipse cx="157" cy="80" rx="12" ry="4" fill="none" stroke="#98a4a6" stroke-width="3"/>'
    elif has('مربى','عسل','حلاوة','طحينة','قهوة','كاكاو','كاتشب','مايونيز','مستردة','مخلل','زيتون'):
        art='<rect x="121" y="63" width="73" height="20" rx="7" fill="#8f6951"/><rect x="115" y="83" width="85" height="80" rx="18" fill="#d7a460"/><rect x="117" y="105" width="81" height="35" rx="4" fill="#fff4d9"/><path d="M128 89V99" stroke="#f1d4a8" stroke-width="5"/>'
    elif has('شوكولاتة','بسكويت','بطاطس'):
        art='<path d="M104 68H204V164H104Z" fill="#bd6959"/><path d="M104 68H204V94H104Z" fill="#f1d6a5"/><rect x="125" y="103" width="58" height="45" rx="5" fill="#755044"/><path d="M145 105V146M164 105V146M127 125H181" stroke="#ad8070" stroke-width="3"/>'
    else:
        color='#d3ae6c' if has('أرز','دقيق','سكر','ملح') else '#bb965a' if has('مكرونة','شعرية','نودلز') else '#91a46f'
        grains=''.join(f'<ellipse cx="{130+(i%5)*12}" cy="{104+(i//5)*12}" rx="3" ry="5" transform="rotate(25 {130+(i%5)*12} {104+(i//5)*12})" fill="#fff4cf"/>' for i in range(15))
        art=f'<path d="M117 62H195L200 163Q156 176 110 163Z" fill="{color}" stroke="#ffffff" stroke-width="3"/><path d="M118 65H194M115 155H198" stroke="#886944" stroke-width="4" opacity=".3"/><rect x="121" y="92" width="68" height="54" rx="13" fill="#80643f" opacity=".25"/>'+grains
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="320" height="240" viewBox="0 0 320 240" role="img"><title>صورة توضيحية: {title}</title><rect width="320" height="240" rx="22" fill="{tone}"/><circle cx="157" cy="105" r="83" fill="white" opacity=".6"/><ellipse cx="157" cy="174" rx="66" ry="9" fill="#473a2f" opacity=".1"/>{art}<text x="160" y="204" text-anchor="middle" direction="rtl" font-family="Tahoma,Arial,sans-serif" font-size="15" font-weight="bold" fill="#544136">{label}</text><text x="160" y="225" text-anchor="middle" direction="rtl" font-family="Tahoma,Arial,sans-serif" font-size="12" fill="#8d796d">{size} · صورة توضيحية</text></svg>'


def warehouse_for_category(db, category):
    """Use the owner's saved pickup point for products from their own stock."""
    existing=db.execute("SELECT id FROM merchants WHERE name='مخزن ولعه' AND category=? AND active=1 ORDER BY id LIMIT 1",(category,)).fetchone()
    if existing: return existing['id']
    settings={r['key']:r['value'] for r in db.execute("SELECT key,value FROM settings WHERE key IN ('warehouse_area','warehouse_address','warehouse_lat','warehouse_lon')")}
    if len(settings)!=4: return None
    cur=db.execute('INSERT INTO merchants(name,category,area,address,lat,lon) VALUES (?,?,?,?,?,?)',('مخزن ولعه',category,settings['warehouse_area'],settings['warehouse_address'],float(settings['warehouse_lat']),float(settings['warehouse_lon'])))
    return cur.lastrowid


def store_groups(db, public=False):
    groups = rows(db, "SELECT id,name,active FROM store_groups" + (" WHERE active=1" if public else "") + " ORDER BY id")
    members = {}
    for row in db.execute("""SELECT gm.group_id,m.id,m.active,m.category,c.active AS category_active
        FROM store_group_members gm JOIN merchants m ON m.id=gm.merchant_id
        LEFT JOIN categories c ON c.name=m.category WHERE NOT m.deleted ORDER BY m.id"""):
        if public and (not row['active'] or not row['category_active'] or row['category'] in HEALTH_CATEGORIES):
            continue
        members.setdefault(row['group_id'], []).append(row['id'])
    for group in groups:
        group['merchant_ids'] = members.get(group['id'], [])
    return [group for group in groups if not public or group['merchant_ids']]


def save_store_group(db, data):
    group_id = data.get('id', 0)
    if type(group_id) is not int or not 0 <= group_id < 2**63:
        raise ValueError('رقم المجموعة غير صحيح')
    if data.get('action') == 'delete':
        if not group_id:
            raise ValueError('اختار المجموعة المراد حذفها')
        db.execute('DELETE FROM store_groups WHERE id=?', (group_id,))
        return
    name, active, merchant_ids = data.get('name'), data.get('active'), data.get('merchant_ids')
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
        raise ValueError('اكتب اسم مجموعة من ١ إلى ٦٠ حرفًا')
    if type(active) is not bool or not isinstance(merchant_ids, list) or any(
        type(mid) is not int or not 0 < mid < 2**63 for mid in merchant_ids
    ):
        raise ValueError('راجع المحلات المختارة وحالة ظهور المجموعة')
    name = name.strip()
    merchant_ids = set(merchant_ids)
    db.execute('BEGIN IMMEDIATE')
    if db.execute('SELECT 1 FROM store_groups WHERE name=? AND id<>?', (name, group_id)).fetchone():
        raise ValueError('فيه مجموعة بنفس الاسم')
    registered = {row['id'] for row in db.execute('SELECT id FROM merchants WHERE NOT deleted')}
    if not merchant_ids <= registered:
        raise ValueError('محل من المحلات المختارة لم يعد موجودًا. حدّث الصفحة وجرب تاني')
    if group_id:
        updated = db.execute('UPDATE store_groups SET name=?,active=? WHERE id=?', (name, active, group_id))
        if not updated.rowcount:
            raise ValueError('المجموعة غير موجودة')
        db.execute('DELETE FROM store_group_members WHERE group_id=?', (group_id,))
    else:
        group_id = db.execute('INSERT INTO store_groups(name,active) VALUES (?,?)', (name, active)).lastrowid
    db.executemany('INSERT INTO store_group_members VALUES (?,?)', ((group_id, mid) for mid in merchant_ids))


def init_menu_versions(db):
    # Slot zero covers category changes shared by all stores.
    db.execute("CREATE TABLE IF NOT EXISTS menu_versions(shop INTEGER PRIMARY KEY, token TEXT NOT NULL)")
    db.execute("INSERT OR IGNORE INTO menu_versions VALUES(0,hex(randomblob(16)))")
    for table, column in [('products','merchant_id'), ('merchants','id'), ('categories',None)]:
        for action, refs in [('INSERT',['NEW']), ('DELETE',['OLD']), ('UPDATE',['OLD','NEW'])]:
            slots = [f'{ref}.{column}' for ref in refs] if column else ['0']
            statements = ' '.join(
                f'INSERT INTO menu_versions SELECT {slot},hex(randomblob(16)) WHERE {slot} IS NOT NULL '
                + (f'AND {slot} IS NOT {slots[0]} ' if slot != slots[0] else '')
                + 'ON CONFLICT(shop) DO UPDATE SET token=excluded.token;' for slot in slots)
            db.execute(f'CREATE TRIGGER IF NOT EXISTS menu_{table}_{action} AFTER {action} ON {table} BEGIN {statements} END')


def menu_version(db, shop_id):
    return db.execute("""SELECT global.token || '-' || ? || '-' || coalesce(local.token,'')
        FROM menu_versions global LEFT JOIN menu_versions local ON local.shop=?
        WHERE global.shop=0""",(shop_id,shop_id)).fetchone()[0]


def init_admin_catalog_revision(db):
    db.execute('CREATE TABLE IF NOT EXISTS admin_catalog_revision (id INTEGER PRIMARY KEY CHECK(id=1), revision TEXT NOT NULL)')
    db.execute("INSERT OR IGNORE INTO admin_catalog_revision VALUES (1,lower(hex(randomblob(16))))")
    for table in ('products','categories','merchants','merchant_accounts','store_groups','store_group_members'):
        for action in ('INSERT','UPDATE','DELETE'):
            db.execute(f"CREATE TRIGGER IF NOT EXISTS admin_catalog_{table}_{action.lower()} AFTER {action} ON {table} BEGIN UPDATE admin_catalog_revision SET revision=lower(hex(randomblob(16))) WHERE id=1; END")


def admin_catalog_state(db, known_revision='', summary=False):
    revision=db.execute('SELECT revision FROM admin_catalog_revision WHERE id=1').fetchone()['revision']
    if summary:
        return {'admin_products_loaded':False,'admin_catalog_unchanged':False,
                'products':[],'draft_catalog':[],'archived_products':[],
                'categories':rows(db,'SELECT * FROM categories WHERE deleted=0 ORDER BY sort_order,name'),
                'merchants':rows(db,'SELECT * FROM merchants ORDER BY id DESC')}
    result={'admin_products_loaded':True,'admin_catalog_revision':revision,'admin_catalog_unchanged':revision==known_revision}
    if revision==known_revision: return result
    result.update(products=rows(db,'SELECT * FROM products WHERE deleted=0 ORDER BY id DESC'),
                  draft_catalog=preview_catalog(db),
                  categories=rows(db,'SELECT * FROM categories WHERE deleted=0 ORDER BY sort_order,name'),
                  merchants=rows(db,'SELECT * FROM merchants ORDER BY id DESC'),
                  archived_products=rows(db,'SELECT p.id,p.name,p.category,p.price,p.stock,p.merchant_id FROM products p JOIN categories c ON c.name=p.category WHERE p.deleted=1 AND c.deleted=0 ORDER BY p.id DESC'))
    return result


def init_customer_live_sync(db):
    db.execute('CREATE TABLE IF NOT EXISTS customer_live_state (id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL DEFAULT 0, reload_version INTEGER NOT NULL DEFAULT 0)')
    db.execute('INSERT OR IGNORE INTO customer_live_state(id) VALUES(1)')
    db.execute('CREATE TABLE IF NOT EXISTS customer_product_changes (product_id INTEGER PRIMARY KEY, version INTEGER NOT NULL)')
    db.execute('CREATE INDEX IF NOT EXISTS customer_product_changes_version ON customer_product_changes(version)')
    for action in ('INSERT','UPDATE','DELETE'):
        ref='OLD' if action=='DELETE' else 'NEW'
        db.execute(f"CREATE TRIGGER IF NOT EXISTS customer_live_products_{action.lower()} AFTER {action} ON products BEGIN UPDATE customer_live_state SET version=version+1 WHERE id=1; INSERT INTO customer_product_changes(product_id,version) VALUES({ref}.id,(SELECT version FROM customer_live_state WHERE id=1)) ON CONFLICT(product_id) DO UPDATE SET version=excluded.version; END")
        for table in ('categories','merchants','merchant_accounts','settings','services','area_fees','banner_settings','merchant_offers',
                      'store_groups','store_group_members'):
            extra='' if table in ('banner_settings','merchant_offers') else ',reload_version=version+1'
            db.execute(f"CREATE TRIGGER IF NOT EXISTS customer_live_{table}_{action.lower()} AFTER {action} ON {table} BEGIN UPDATE customer_live_state SET version=version+1{extra} WHERE id=1; END")


    db.execute("""CREATE TRIGGER IF NOT EXISTS customer_live_pharmacy_account_status AFTER UPDATE OF disabled ON users
        WHEN NEW.role='merchant' AND OLD.disabled IS NOT NEW.disabled
        BEGIN
          UPDATE admin_catalog_revision SET revision=lower(hex(randomblob(16))) WHERE id=1;
          UPDATE customer_live_state SET version=version+1,reload_version=version+1 WHERE id=1;
        END""")
    db.execute("""CREATE TABLE IF NOT EXISTS customer_account_revision (
        user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, version INTEGER NOT NULL)""")
    for table in ('orders', 'events', 'featured_rewards'):
        for action in ('INSERT', 'UPDATE', 'DELETE'):
            record = 'OLD' if action == 'DELETE' else 'NEW'
            user_id = f'{record}.user_id' if table != 'events' else f'(SELECT user_id FROM orders WHERE id={record}.order_id)'
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS customer_account_{table}_{action.lower()}
                AFTER {action} ON {table} WHEN {user_id} IS NOT NULL BEGIN
                INSERT INTO customer_account_revision(user_id,version) VALUES ({user_id},1)
                ON CONFLICT(user_id) DO UPDATE SET version=version+1;
                END""")

    db.execute("""CREATE TRIGGER IF NOT EXISTS customer_account_discount_update
        AFTER UPDATE OF shipping_discount_cents,order_discount_cents ON users
        WHEN NEW.role='customer' AND (NEW.shipping_discount_cents IS NOT OLD.shipping_discount_cents
            OR NEW.order_discount_cents IS NOT OLD.order_discount_cents) BEGIN
        INSERT INTO customer_account_revision(user_id,version) VALUES (NEW.id,1)
        ON CONFLICT(user_id) DO UPDATE SET version=version+1;
        END""")


def customer_account_revision(db, user_id):
    row = db.execute('SELECT version FROM customer_account_revision WHERE user_id=?', (user_id,)).fetchone()
    return row['version'] if row else 0


def customer_live_delta(db, since):
    sync=db.execute('SELECT version,reload_version FROM customer_live_state WHERE id=1').fetchone()
    result={'customer_live_revision':sync['version'],'ui_revision':APP_UI_REVISION,'changed':since!=sync['version']}
    if not result['changed']:return result
    if since < 0 or since > sync['version'] or since < sync['reload_version']:
        result['reload_state'] = True
        return result
    changes=rows(db,'SELECT product_id FROM customer_product_changes WHERE version>? ORDER BY version LIMIT 201',(since,))
    result['reload_state']=len(changes)>200
    if result['reload_state']:return result
    ids=[r['product_id'] for r in changes]
    result.update(changed_product_ids=ids,products=[],draft_catalog=[],banner_offers=published_banner_offers(db),
                  customer_catalog_revision=db.execute('SELECT revision FROM admin_catalog_revision WHERE id=1').fetchone()['revision'])
    if ids:
        result['products']=customer_products(db,ids)
        result['draft_catalog']=apply_customer_product_prices(db,preview_catalog(db,ids))
    return result


_customer_catalog_lock = Lock()
_catalog_zip_lock = Lock()
_catalog_zip = None


def gzip_catalog_response(value):
    """Reuse only the public product arrays. Finish a separate gzip stream per request."""
    global _catalog_zip
    keys = ('products_packed', 'draft_catalog_packed')
    with _catalog_zip_lock:
        # Check identity against the public snapshot, never trust a request revision.
        cached = _packed_products_cache
        if not cached or any(value.get(k) is not cached[1][k] for k in keys):
            return None
        if not _catalog_zip or _catalog_zip[0] != cached[0]:
            prefix = json.dumps({k: value[k] for k in keys}, ensure_ascii=False, separators=(',', ':'))[:-1]
            stream = zlib.compressobj(3, wbits=31)
            chunk = stream.compress(prefix.encode())
            _catalog_zip = (cached[0], chunk, stream)
        chunk, encoder = _catalog_zip[1], _catalog_zip[2].copy()
    private = {k: v for k, v in value.items() if k not in keys}
    suffix = ',' + json.dumps(private, ensure_ascii=False, separators=(',', ':'))[1:] if private else '}'
    return chunk + encoder.compress(suffix.encode()) + encoder.flush()

_customer_catalog_cache = None
_packed_products_cache = None

def pack_catalog_items(items):
    fields = list(dict.fromkeys(field for item in items for field in item))
    return [fields, [[item.get(field) for field in fields] for item in items]]



def refresh_catalog_stock(db, key, version):
    """Copy only modified rows when visible items have changed stock only.
    Both lists are ordered by descending product ID. Never mutate in-flight responses.
    """
    cached = _customer_catalog_cache
    if not cached or cached[0][0] != key[0] or version <= cached[2]:
        return None
    since = cached[2]
    if db.execute('SELECT reload_version FROM customer_live_state WHERE id=1').fetchone()[0] > since:
        return None
    ids = [r[0] for r in db.execute(
        'SELECT product_id FROM customer_product_changes WHERE version>? ORDER BY version LIMIT 201', (since,))]
    if not ids or len(ids) > 200:
        return None
    updates = customer_products(db, ids)
    if len(updates) != len(ids):
        return None
    previous = cached[1]['products']
    changed = []
    for item in updates:
        pos = bisect_left(previous, -item['id'], key=lambda p: -p['id'])
        if pos == len(previous) or dict(previous[pos], stock=item['stock']) != item:
            return None
        changed.append((pos, item))
    products = previous.copy()
    for pos, item in changed:
        products[pos] = item
    return dict(cached[1], products=products), updates


def refresh_packed_stock(previous_key, updates):
    if not _packed_products_cache or _packed_products_cache[0] != previous_key:
        return None
    previous = _packed_products_cache[1]
    fields, original = previous['products_packed']
    if 'id' not in fields or 'stock' not in fields:
        return None
    index = fields.index('id')
    packed = original.copy()
    for item in updates:
        if health_catalog_item(item):
            continue
        pos = bisect_left(original, -item['id'], key=lambda row: -row[index])
        if pos == len(original) or original[pos][index] != item['id']:
            return None
        packed[pos] = [item.get(field) for field in fields]
    return dict(previous, products_packed=[fields, packed])


def customer_catalog_state(db, known_revision='', *, packed=False):
    revision=db.execute('SELECT revision FROM admin_catalog_revision WHERE id=1').fetchone()['revision']
    if temporary_market.enabled(db):
        revision=str(revision)+'-temporary-market-v1'
    result={'customer_catalog_revision':revision,'customer_catalog_unchanged':revision==known_revision,'customer_live_revision':db.execute('SELECT version FROM customer_live_state WHERE id=1').fetchone()['version']}
    if revision==known_revision:return result
    global _customer_catalog_cache, _packed_products_cache
    key = (DB, revision)
    with _customer_catalog_lock:
        if _customer_catalog_cache is None or _customer_catalog_cache[0] != key:
            version = result['customer_live_revision']
            incremental = refresh_catalog_stock(db, key, version)
            if incremental is None:
                catalog = load_customer_catalog(db)
            else:
                catalog, updates = incremental
                updated = refresh_packed_stock(_customer_catalog_cache[0], updates)
                if updated is not None:
                    _packed_products_cache = (key, updated)
            _customer_catalog_cache = (key, catalog, version)
        result.update(_customer_catalog_cache[1])
        if packed:
            # Only shared public products. Account, prices of orders and banners
            # remain request-specific. Preserve the normal health filter.
            if _packed_products_cache is None or _packed_products_cache[0] != key:
                _packed_products_cache = (key, {
                    name + '_packed': pack_catalog_items([item for item in result[name] if not health_catalog_item(item)])
                    for name in ('products', 'draft_catalog')
                })
            result.pop('products')
            result.pop('draft_catalog')
            result.update(_packed_products_cache[1])
    return result


def discounted_product_price(price, percent):
    if not percent or price <= 0:
        return price
    amount = Decimal(str(price)) * (100 - percent) / 100
    return float(max(Decimal('.01'), amount.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)))


def merchant_product_discounts(db, shop_id=None):
    scope = ' AND id=?' if shop_id is not None else ''
    return {
        row['id']: (row['product_discount_percent'], set(json.loads(row['product_discount_ids']))
                    if row['product_discount_ids'] is not None else None)
        for row in db.execute("""SELECT id,product_discount_percent,product_discount_ids FROM merchants
                                 WHERE active=1 AND NOT deleted AND product_discount_percent>0""" + scope, (shop_id,) if scope else ())
    }


def merchant_product_discount_percent(product, discounts):
    percent, ids = discounts.get(product['merchant_id'], (0, None))
    return percent if ids is None or product['id'] in ids else 0


def merchant_product_price(product, discounts):
    return discounted_product_price(product['price'], merchant_product_discount_percent(product, discounts))


def apply_customer_product_prices(db, products):
    discounts = merchant_product_discounts(db)
    for product in products:
        percent = merchant_product_discount_percent(product, discounts)
        price = discounted_product_price(product['price'], percent)
        if price < product['price'] and not product['price_pending']:
            product['original_price'] = product['price']
            product['discount_percent'] = percent
            product['price'] = price
    return products


def store_discount_products(db, shop_id):
    return rows(db, """SELECT p.id,p.name FROM products p JOIN categories c ON c.name=p.category
        WHERE p.merchant_id=? AND NOT p.deleted AND p.active AND p.price>0 AND NOT p.price_pending
        AND NOT p.requires_prescription AND c.active AND NOT c.deleted ORDER BY p.name,p.id""", (shop_id,))


def save_store_discount(db, shop, data):
    percent, ids = data.get('percent'), data.get('product_ids')
    if type(percent) is not int or not 0 <= percent <= 99:
        raise ValueError('اكتب نسبة خصم من ١ إلى ٩٩٪')
    if shop['category'] in HEALTH_CATEGORIES:
        raise ValueError(HEALTH_DISABLED_MESSAGE)
    if not percent:
        ids = None
    if ids is not None:
        if not isinstance(ids,list) or not ids or any(type(pid) is not int for pid in ids):
            raise ValueError('اختار منتج واحد على الأقل')
        eligible = {p['id'] for p in store_discount_products(db, shop['id'])}
        if not set(ids) <= eligible:
            raise ValueError('اختار منتجات متاحة من محلك')
        ids = sorted(set(ids))
    encoded = json.dumps(ids, separators=(',',':')) if ids is not None else None
    db.execute("""UPDATE merchants SET product_discount_percent=?,product_discount_ids=?
                  WHERE id=? AND (product_discount_percent<>? OR product_discount_ids IS NOT ?)""",
               (percent,encoded,shop['id'],percent,encoded))
    db.commit()
    return {'percent':percent,'product_ids':ids}


def customer_products(db, ids=None):
    if temporary_market.enabled(db):
        return []
    query = """SELECT p.* FROM products p JOIN merchants m ON m.id=p.merchant_id
        JOIN categories c ON c.name=p.category
        WHERE p.deleted=0 AND p.active=1 AND p.stock>0 AND m.active=1 AND c.active=1"""
    if ids is not None:
        query += ' AND p.id IN (' + ','.join('?' for _ in ids) + ')'
    return apply_customer_product_prices(db, rows(db, query + ' ORDER BY p.id DESC', ids or ()))


def customer_merchants(db):
    if temporary_market.enabled(db):
        return []
    shops = rows(db, '''SELECT m.*, EXISTS (
        SELECT 1 FROM merchant_accounts a JOIN users u ON u.id=a.user_id
        WHERE a.merchant_id=m.id AND u.role='merchant' AND NOT u.disabled
    ) AS has_store_account FROM merchants m WHERE m.active=1 AND NOT m.deleted ORDER BY m.id DESC''')
    active_categories = {row['name'] for row in db.execute('SELECT name FROM categories WHERE active=1 AND NOT deleted')}
    available = []
    for shop in shops:
        has_account = shop.pop('has_store_account')
        shop['supports_combined_pickup'] = has_account
        if shop['category'] in HEALTH_CATEGORIES:
            if not has_account or shop['category'] not in active_categories:
                continue
            shop['accepts_prescriptions'] = True
            shop['supports_combined_pickup'] = 0
        available.append(shop)
    return available


def load_customer_catalog(db):
    if temporary_market.enabled(db):
        products=temporary_market.catalogue(db)
        return dict(products=products,draft_catalog=products,draft_catalog_ids=[p['id'] for p in products],
                    categories=temporary_market.public_categories(db),merchants=[],store_groups=[],
                    temporary_market_mode=True)
    products=customer_products(db)
    draft=apply_customer_product_prices(db,preview_catalog(db))
    ids={p['id'] for p in products}
    return dict(products=products,draft_catalog=[p for p in draft if p['id'] not in ids],
                draft_catalog_ids=[p['id'] for p in draft],
                categories=rows(db,'SELECT * FROM categories WHERE active=1 ORDER BY sort_order,name'),
                merchants=customer_merchants(db),
                store_groups=store_groups(db, public=True))


NOTIFICATION_TONE_DEFAULTS = {'customer': 'soft', 'driver': 'clear', 'merchant': 'clear'}
NOTIFICATION_REPEAT_DEFAULTS = {'customer': (1, 2), 'driver': (0, 8), 'merchant': (4, 2)}
TONE_AUDIO = ROOT / 'android-app/app/src/main/res/raw'
NOTIFICATION_TONES = ('soft', 'clear', 'bell', 'rising', 'pulse', 'bright')


CUSTOM_TONE_ID = re.compile(r'custom-[0-9a-f]{64}')
NOTIFICATION_AUDIO_RATE = 24000
NOTIFICATION_AUDIO_MAX_SECONDS = 30


def valid_notification_tone(db, tone):
    return isinstance(tone, str) and (tone in NOTIFICATION_TONES or (
        CUSTOM_TONE_ID.fullmatch(tone) is not None and db.execute(
            'SELECT 1 FROM notification_audio WHERE id=?', (tone,)
        ).fetchone() is not None
    ))


def upload_notification_audio(db, data):
    name = data.get('name')
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
        raise ValueError('اكتب اسم نغمة من حرف واحد إلى ٨٠ حرفًا')
    name = name.strip()
    max_frames = NOTIFICATION_AUDIO_RATE * NOTIFICATION_AUDIO_MAX_SECONDS
    try:
        raw = base64.b64decode(data.get('audio', ''), validate=True)
        if len(raw) > max_frames * 2 + 44:
            raise ValueError()
        with wave.open(io.BytesIO(raw), 'rb') as reader:
            frames = reader.getnframes()
            if (reader.getnchannels(), reader.getsampwidth(), reader.getframerate()) != (1, 2, NOTIFICATION_AUDIO_RATE) or not 1 <= frames <= max_frames:
                raise ValueError()
            samples = reader.readframes(frames)
            if len(samples) != frames * 2:
                raise ValueError()
    except (TypeError, ValueError, EOFError, wave.Error):
        raise ValueError('ملف الصوت غير صالح. اختر ملفًا صالحًا مدته ٣٠ ثانية أو أقل.') from None
    canonical = io.BytesIO()
    with wave.open(canonical, 'wb') as writer:
        writer.setparams((1, 2, NOTIFICATION_AUDIO_RATE, 0, 'NONE', 'not compressed'))
        writer.writeframes(samples)
    tone = 'custom-' + hashlib.sha256(samples).hexdigest()
    db.execute('INSERT OR IGNORE INTO notification_audio VALUES (?,?,?)', (tone, name, canonical.getvalue()))
    stored = db.execute('SELECT id,name FROM notification_audio WHERE id=?', (tone,)).fetchone()
    return dict(stored)


def notification_tones(db):
    saved = {row['key']: row['value'] for row in db.execute(
        "SELECT key,value FROM settings WHERE key IN ('notification_tone_customer','notification_tone_driver','notification_tone_merchant')")}
    tones = {role: value if valid_notification_tone(db, value := saved.get('notification_tone_' + role)) else default
             for role, default in NOTIFICATION_TONE_DEFAULTS.items()}
    if not valid_notification_tone(db, saved.get('notification_tone_merchant')):
        tones['merchant'] = tones['driver']
    return tones


def valid_notification_repeat(role, value):
    if not isinstance(value, dict):
        return False
    count, interval = value.get('count'), value.get('interval_seconds')
    minimum = 0 if role == 'driver' else 1
    return type(count) is int and minimum <= count <= 20 and type(interval) is int and 1 <= interval <= 60


def notification_repeats(db):
    repeats = {role: {'count': count, 'interval_seconds': interval}
               for role, (count, interval) in NOTIFICATION_REPEAT_DEFAULTS.items()}
    for key, raw in db.execute(
        "SELECT key,value FROM settings WHERE key IN ('notification_repeat_customer','notification_repeat_driver','notification_repeat_merchant')"
    ):
        role = key.removeprefix('notification_repeat_')
        try:
            value = json.loads(raw)
        except (ValueError, TypeError):
            continue
        if valid_notification_repeat(role, value):
            repeats[role] = value
    return repeats


def notification_audio_settings(db, role):
    return {'notification_tone': notification_tones(db)[role],
            'notification_repeat': notification_repeats(db)[role]}


def banner_settings(db):
    row = db.execute('SELECT revision,offers FROM banner_settings WHERE id=1').fetchone()
    return {'revision': row['revision'], 'offers': json.loads(row['offers'])}


def store_banner_image(db, raw):
    key = hashlib.sha256(raw).hexdigest()
    db.execute('INSERT INTO banner_images(digest, jpeg, updated) VALUES(?,?,?) '
               'ON CONFLICT(digest) DO UPDATE SET updated=excluded.updated', (key, raw, int(time.time())))
    return '/banner-image/' + key + '.jpg'


def init_banner_images(db):
    # Attach the commissioned artwork to the three existing demo offers once.
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='banner_images'").fetchone():
        return
    db.execute('CREATE TABLE banner_images(digest TEXT PRIMARY KEY, jpeg BLOB NOT NULL, updated INTEGER NOT NULL)')
    demo_files = {'٢ كيلو سكر وباكو شاي بـ٩٩ جنيه':'sugar-tea.jpg',
                  'عرض الصيدلية بـ٥٩ جنيه':'care.jpg', '٣ عبوات مناديل بـ٢٥ جنيه':'tissues.jpg'}
    saved = banner_settings(db)
    changed = False
    for item in saved['offers']:
        filename = demo_files.get(item['title'])
        if filename and not item.get('image') and 'عرض تجريبي' in item['detail']:
            item['image'] = store_banner_image(db, (ROOT/'banner-art'/filename).read_bytes())
            changed = True
    if changed:
        db.execute('UPDATE banner_settings SET revision=revision+1,offers=? WHERE id=1',
                   (json.dumps(saved['offers'], ensure_ascii=False),))


def link_approved_banner_stores(db):
    # Owner selected مخزن ولعه for these existing offers on 2026-11-11.
    # Match the exact title + artwork, preserve subsequent dashboard edits.
    key='owner-banner-stores-20261112-v1'
    if db.execute('SELECT 1 FROM catalog_imports WHERE key=?',(key,)).fetchone():return
    approved={
        ('٢ كيلو سكر وباكو شاي بـ٩٩ جنيه','dac9f8a04af9fdd2bd30649c593ef219a92b2fdc43674ec4a166ce459b765cc5'):'سوبر ماركت',
        ('عرض الصيدلية بـ٥٩ جنيه','6211df7315673e2c58f527dee73f6862f4505a61cec73ba6aee9cfce74bb9502'):'مستحضرات تجميل',
        ('٣ عبوات مناديل بـ٢٥ جنيه','bb7a6b2a96c6eff1bd4a521add9b1f8b5d488f01ab6c5a8cfb3761f622038a6c'):'سوبر ماركت',
        ('3كيلو بي 10','ca174aca84391b722577ab71c2d57c9149d5d4b7ca1b35e29675975b26ca14fb'):'مخبوزات وعيش',
    }
    saved=banner_settings(db);changed=False
    for offer in saved['offers']:
        if offer.get('merchant_id'):continue
        digest=str(offer.get('image','')).removeprefix('/banner-image/').removesuffix('.jpg')
        category=approved.get((offer['title'],digest))
        if not category:continue
        merchant=db.execute("SELECT id FROM merchants WHERE name='مخزن ولعه' AND category=? AND active=1 AND deleted=0 ORDER BY id LIMIT 1",(category,)).fetchone()
        if merchant:
            offer['merchant_id']=merchant['id'];changed=True
    if changed:
        db.execute('UPDATE banner_settings SET revision=revision+1,offers=? WHERE id=1',(json.dumps(saved['offers'],ensure_ascii=False),))
    db.execute('INSERT INTO catalog_imports VALUES (?,?)',(key,now()))


def create_approved_offer_packs(db):
    # Owner explicitly approved ONE purchasable pack for each of these three offers.
    key='owner-banner-packs-20261112-v1'
    if db.execute('SELECT 1 FROM catalog_imports WHERE key=?',(key,)).fetchone():return
    approved={
        '٢ كيلو سكر وباكو شاي بـ٩٩ جنيه':('dac9f8a04af9fdd2bd30649c593ef219a92b2fdc43674ec4a166ce459b765cc5','سوبر ماركت',99,'باقة عرض: ٢ كيلو سكر + باكو شاي ٢٥٠ جم'),
        'عرض الصيدلية بـ٥٩ جنيه':('6211df7315673e2c58f527dee73f6862f4505a61cec73ba6aee9cfce74bb9502','مستحضرات تجميل',59,'باقة عرض العناية: صابونة عناية + مناديل مبللة'),
        '٣ عبوات مناديل بـ٢٥ جنيه':('bb7a6b2a96c6eff1bd4a521add9b1f8b5d488f01ab6c5a8cfb3761f622038a6c','سوبر ماركت',25,'باقة عرض: ٣ عبوات مناديل جيب'),
    }
    saved=banner_settings(db);changed=False
    for offer in saved['offers']:
        spec=approved.get(offer['title'])
        if not spec or offer.get('product_id') or offer.get('image')!='/banner-image/'+spec[0]+'.jpg':continue
        merchant=db.execute("SELECT id FROM merchants WHERE id=? AND name='مخزن ولعه' AND category=? AND active=1 AND deleted=0",(offer.get('merchant_id',0),spec[1])).fetchone()
        if not merchant:continue
        pid=db.execute('INSERT INTO products(name,category,price,stock,active,price_pending,catalog_preview,merchant_id,image) VALUES(?,?,?,1,1,0,1,?,?)',(spec[3],spec[1],spec[2],merchant['id'],offer['image'])).lastrowid
        offer['product_id']=pid;changed=True
    if changed:db.execute('UPDATE banner_settings SET revision=revision+1,offers=? WHERE id=1',(json.dumps(saved['offers'],ensure_ascii=False),))
    db.execute('INSERT INTO catalog_imports VALUES (?,?)',(key,now()))


def stop_store_offer(db, merchant_id, product_id):
    # Caller holds BEGIN IMMEDIATE. Keep order references and ordinary products intact.
    removed = db.execute('DELETE FROM merchant_offers WHERE merchant_id=? AND product_id=?',
                         (merchant_id, product_id)).rowcount
    if not removed:
        return
    db.execute("""UPDATE products SET active=0,deleted=1,catalog_preview=0
                  WHERE merchant_id=? AND id=? AND offer_pack=1""", (merchant_id, product_id))
    saved = banner_settings(db)
    changed = False
    for item in saved['offers']:
        if item.get('merchant_id') == merchant_id and item.get('product_id') == product_id and item.get('visible'):
            item['visible'] = False
            changed = True
    if changed:
        db.execute('UPDATE banner_settings SET revision=revision+1,offers=? WHERE id=1',
                   (json.dumps(saved['offers'], ensure_ascii=False),))


def published_banner_offers(db):
    result = []
    for shop in db.execute('''SELECT m.id,m.name,m.category,m.product_discount_percent,m.product_discount_ids FROM merchants m
        JOIN categories c ON c.name=m.category
        WHERE m.active=1 AND NOT m.deleted AND c.active=1 AND NOT c.deleted AND m.product_discount_percent>0
        ORDER BY m.id DESC'''):
        if shop['category'] not in HEALTH_CATEGORIES:
            selected = shop['product_discount_ids']
            if selected is not None and not db.execute('''SELECT 1 FROM json_each(?) ids
                JOIN products p ON p.id=ids.value JOIN categories c ON c.name=p.category
                WHERE p.merchant_id=? AND NOT p.deleted AND p.active AND p.stock>0
                AND NOT p.price_pending AND p.price>0 AND c.active AND NOT c.deleted LIMIT 1''',
                (selected, shop['id'])).fetchone():
                continue
            scope = 'منتجات مختارة من' if selected is not None else 'منتجات'
            result.append({
                'title': f"خصم {shop['product_discount_percent']}٪ على {scope} {shop['name']}",
                'purchase': {'merchant_id': shop['id'], 'merchant_name': shop['name'],
                             'merchant_category': shop['category'], 'store_available': True},
            })
    merchant_offers = rows(db, """SELECT merchant_id, product_id, title, detail, image, publication_id, slot, 1 AS visible, 1 AS merchant_published
        FROM merchant_offers ORDER BY updated_at DESC, rowid DESC""")
    for item in merchant_offers + banner_settings(db)['offers']:
        if not item['visible']:
            continue
        offer = {key: item[key] for key in ('title','detail','image','slot') if key in item}
        if item.get('publication_id'):
            offer['publication_id']=item['publication_id']
        if item.get('merchant_id'):
            merchant = db.execute('SELECT * FROM merchants WHERE id=?', (item['merchant_id'],)).fetchone()
            product = db.execute('SELECT * FROM products WHERE id=?', (item.get('product_id',0),)).fetchone()
            store_available = bool(merchant and merchant['active'] and not merchant['deleted']
                and merchant['category'] not in ('أدوية','صيدلية','صيدليات','الصيدلية'))
            category = db.execute('SELECT active,deleted FROM categories WHERE name=?',
                                  (product['category'],)).fetchone() if product else None
            available = bool(store_available and product and product['merchant_id']==merchant['id']
                and product['active'] and not product['deleted'] and product['stock']>0
                and not product['price_pending'] and product['price']>0 and not product['requires_prescription']
                and category and category['active'] and not category['deleted']
                and product['category'] not in ('أدوية','صيدلية','صيدليات','الصيدلية'))
            if product and product['offer_pack'] and product['deleted']:
                continue
            if item.get('merchant_published') and not available:
                continue
            offer['purchase'] = {
                'merchant_id': item['merchant_id'], 'product_id': item.get('product_id',0),
                'merchant_name': merchant['name'] if merchant else 'متجر غير متاح',
                'merchant_category': merchant['category'] if merchant else '',
                'store_available': store_available, 'available': available,
                'product_name': product['name'] if product else '',
                'product_image': product['image'] if product else '',
            }
        result.append(offer)
    return result


def banner_jpeg(image):
    if not valid_image(image, 1_500_000) or not image.startswith('data:image/jpeg;base64,'):
        raise ValueError('اختر صورة صالحة للعرض')
    raw = base64.b64decode(image.split(',',1)[1], validate=True)
    if not raw.startswith(bytes.fromhex('ffd8ff')) or not raw.endswith(bytes.fromhex('ffd9')):
        raise ValueError('تعذّر قراءة صورة العرض')
    return raw


def upload_banner_image(handler, db, data):
    raw = banner_jpeg(data.get('image'))
    db.execute('BEGIN IMMEDIATE')
    # Remove old drafts only. Published and hidden offers both keep their images.
    db.execute("""DELETE FROM banner_images WHERE updated<? AND NOT EXISTS(
        SELECT 1 FROM banner_settings, json_each(offers) AS item
        WHERE json_extract(item.value,'$.image')='/banner-image/'||digest||'.jpg')
        AND NOT EXISTS(SELECT 1 FROM merchant_offers WHERE image='/banner-image/'||digest||'.jpg')
        AND NOT EXISTS(SELECT 1 FROM products WHERE image='/banner-image/'||digest||'.jpg')""",
        (int(time.time())-30*86400,))
    url = store_banner_image(db, raw)
    db.commit()
    return handler.respond({'image':url})


def remove_banner_offer(handler, db, data):
    revision, index = data.get('revision'), data.get('index')
    if type(revision) is not int or type(index) is not int or index < 0:
        raise ValueError('راجع بيانات العرض')
    db.execute('BEGIN IMMEDIATE')
    saved = banner_settings(db)
    if revision != saved['revision']:
        db.rollback()
        return handler.respond({'error': 'اتغيّرت العروض من جلسة تانية. حمّل آخر نسخة قبل التعديل.'}, 409)
    if index >= len(saved['offers']):
        raise ValueError('العرض غير موجود')
    del saved['offers'][index]
    saved['revision'] += 1
    db.execute('UPDATE banner_settings SET revision=?,offers=? WHERE id=1',
               (saved['revision'], json.dumps(saved['offers'], ensure_ascii=False)))
    db.commit()
    return handler.respond(saved)


def publish_banner_offers(handler, db, data):
    revision = data.get('revision')
    items = data.get('offers')
    if type(revision) is not int or not isinstance(items, list) or len(items) > 20:
        raise ValueError('يمكن نشر ٢٠ عرضًا كحد أقصى')
    db.execute('BEGIN IMMEDIATE')
    offers = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get('title'), str) or not isinstance(item.get('detail'), str) or type(item.get('visible')) is not bool:
            raise ValueError('راجع بيانات العرض')
        title, detail = item['title'].strip(), item['detail'].strip()
        if not title or len(title) > 80 or len(detail) > 180:
            raise ValueError('اكتب عنوانًا حتى ٨٠ حرفًا ووصفًا حتى ١٨٠ حرفًا')
        offer = {'title': title, 'detail': detail, 'visible': item['visible']}
        slot = item.get('slot', 0)
        if type(slot) is not int or slot not in (0, 1, 2):
            raise ValueError('اختر مكان العرض')
        if slot:
            offer['slot'] = slot
        merchant_id, product_id = item.get('merchant_id',0), item.get('product_id',0)
        if type(merchant_id) is not int or type(product_id) is not int or merchant_id<0 or product_id<0:
            raise ValueError('اختر المتجر والمنتج من القائمة')
        if product_id and not merchant_id:
            raise ValueError('اختر المتجر التابع له العرض')
        if merchant_id:
            merchant = db.execute('SELECT id FROM merchants WHERE id=? AND deleted=0',(merchant_id,)).fetchone()
            if not merchant:
                raise ValueError('المتجر غير موجود')
            offer['merchant_id'] = merchant_id
            if product_id:
                product = db.execute('SELECT id FROM products WHERE id=? AND merchant_id=? AND deleted=0',
                                     (product_id,merchant_id)).fetchone()
                if not product:
                    raise ValueError('اختر منتجًا تابعًا لنفس المتجر')
                offer['product_id'] = product_id

        if item.get('image'):
            image = item['image']
            match = re.fullmatch(r'/banner-image/([0-9a-f]{64})[.]jpg',image) if isinstance(image,str) else None
            if not match or not db.execute('SELECT 1 FROM banner_images WHERE digest=?',(match[1],)).fetchone():
                raise ValueError('صورة العرض غير متاحة. ارفع الصورة مرة أخرى')
            offer['image'] = image
        offers.append(offer)
    saved = banner_settings(db)
    if offers != saved['offers']:
        if revision != saved['revision']:
            db.rollback()
            return handler.respond({'error': 'اتغيّرت العروض من جلسة تانية. حمّل آخر نسخة قبل التعديل.'}, 409)
        saved = {'revision': revision + 1, 'offers': offers}
        db.execute('UPDATE banner_settings SET revision=?,offers=? WHERE id=1',
                   (saved['revision'], json.dumps(offers, ensure_ascii=False)))
    db.commit()
    return handler.respond(saved)


def preview_catalog(db, product_ids=None):
    if temporary_market.enabled(db):
        return temporary_market.catalogue(db, product_ids)
    query="SELECT p.id,p.name,p.category,p.store_section,p.price,p.price_pending,p.price_basis_weight_kg,p.sale_step_grams,p.min_weight_grams,p.stock,p.active,p.merchant_id,p.catalog_preview,p.requires_prescription,CASE WHEN p.image<>'' THEN p.image ELSE '/product-illustration/' || p.id || '.svg' END AS image FROM products p JOIN categories c ON c.name=p.category WHERE p.deleted=0 AND p.catalog_preview=1 AND c.active=1 ORDER BY CASE WHEN p.price_pending=0 AND p.price>0 THEN 0 ELSE 1 END,CASE WHEN p.image<>'' AND (p.name LIKE '%لانشون%فراخ%بالوزن' OR p.name LIKE '%لانشون%دجاج%بالوزن') THEN 0 WHEN p.image<>'' AND (p.name LIKE '%لانشون%بالوزن' OR p.name LIKE '%سلامي%بالوزن') THEN 1 WHEN p.name IN ('ثوم بلدي طازج','ثوم صيني طازج') THEN 2 ELSE 3 END,(p.image LIKE '/product-photo-%') DESC,c.sort_order,p.category,p.id"
    params=()
    if product_ids is not None:
        if not product_ids:return []
        query=query.replace(' ORDER BY ', ' AND p.id IN ('+','.join('?' for _ in product_ids)+') ORDER BY ',1)
        params=product_ids
    return rows(db,query,params)


def rows(db, sql, args=()):
    return [dict(x) for x in db.execute(sql, args)]


def commission_key(kind, vehicle=''):
    return RIDE_RATE_KEYS.get(vehicle,kind)


def commission_split(db, kind, vehicle, amount):
    key='commission_'+commission_key(kind,vehicle)
    row=db.execute('SELECT value FROM settings WHERE key=?',(key,)).fetchone()
    percent=Decimal(row['value'] if row else '0')
    cents=int((Decimal(str(amount))*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
    share=int((Decimal(cents)*percent/100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
    return float(percent),share,cents-share


def order_commission_split(db, order, vehicle, extra=0):
    order = dict(order)
    original = order.get('original_delivery_fee')
    fare = Decimal(str(original if original is not None else order['delivery_fee'])) + Decimal(str(extra))
    percent, share, earning = commission_split(db, order['kind'], vehicle, fare)
    if order.get('commission_locked'):
        percent = float(order['commission_percent'])
        cents = int((fare * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        share = int((Decimal(cents) * Decimal(str(percent)) / 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        earning = cents - share
    # Customer promotions are a platform expense, including amounts above our commission.
    # Legacy settled orders have no original fare snapshot and retain their accounting.
    subsidy = int(order.get('discount_cents') or 0) if original is not None else 0
    return percent, share - subsidy, earning


def driver_wallet(db, driver_id):
    entries=rows(db,"SELECT id,order_number,status,total,return_fee,payment,cash_collected,cash_settled,original_delivery_fee,discount_cents,driver_earning_cents,driver_earning_paid,commission_percent,commission_cents,commission_settled,created_at FROM orders WHERE driver_id=? AND status IN ('delivered','returned') ORDER BY id DESC",(driver_id,))
    adjustments=rows(db,'SELECT id,amount_cents,reason,at,settled,kind FROM wallet_adjustments WHERE driver_id=? ORDER BY id DESC',(driver_id,))
    audit=rows(db,'SELECT action,details,at FROM wallet_audit WHERE driver_id=? ORDER BY id DESC LIMIT 100',(driver_id,))
    cash_due = cash_due_cents(db, driver_id)
    limits=wallet_limits(db,driver_id)
    cash_limit=limits['cash_limit_cents']
    commission_due=sum(o['commission_cents'] for o in entries if not o['commission_settled'])
    outstanding_adjustments=sum(a['amount_cents'] for a in adjustments if not a['settled'])
    return {'balance':(sum(o['driver_earning_cents'] for o in entries if not o['driver_earning_paid'])+outstanding_adjustments)/100,
            'earned':(sum(o['driver_earning_cents'] for o in entries)+sum(a['amount_cents'] for a in adjustments))/100,
            'paid':(sum(o['driver_earning_cents'] for o in entries if o['driver_earning_paid'])+sum(a['amount_cents'] for a in adjustments if a['settled']))/100,
            'commission_due':commission_due/100,
            'debt':wallet_debt_summary(limits,commission_due,outstanding_adjustments),
            'cash_due':cash_due/100,
            'cash_limit':cash_limit/100 if cash_limit is not None else None,
            'cash_limit_blocked':cash_limit is not None and cash_due >= cash_limit,
            'entries':entries,'adjustments':adjustments,'audit':audit}

STAFF_SECTIONS = {'admin-overview','admin-orders','admin-driver-list','admin-driver-shifts','admin-map-section','admin-daily','admin-activity','admin-products','admin-merchants','admin-categories','admin-delivery-rate','admin-commission','admin-services','admin-ratings','admin-featured','admin-support'}

def staff_access(user, section):
    if user['role'] != 'admin': return False
    return user['staff_permissions'] is None or section in json.loads(user['staff_permissions'])

TRACKABLE_ORDER_STATUSES = ('assigned', 'ready', 'picked_up', 'on_way', 'returning')
DRIVER_OFFER_FIELDS = ('id', 'status', 'kind', 'area', 'vehicle', 'offer_until',
                       'delivery_fee', 'original_delivery_fee', 'shop_anywhere')


def add_offer_pickups(db, offers):
    # Both the driver screen and background alerts use this limited public label.
    by_id = {offer['id']: offer for offer in offers}
    if not by_id:
        return
    placeholders = ','.join('?' for _ in by_id)
    for row in db.execute(f"""SELECT o.id,m.name,m.area,m.category FROM orders o
            JOIN merchants m ON m.id=COALESCE(
                (SELECT merchant_id FROM order_pickups WHERE order_id=o.id ORDER BY position LIMIT 1),
                o.merchant_id)
            WHERE o.id IN ({placeholders}) AND o.kind='products' AND NOT o.shop_anywhere""",tuple(by_id)):
        name, area = row['name'].strip(), row['area'].strip()
        if not name:
            continue
        if row['category'].strip() == 'سوبر ماركت' and 'سوبرماركت' not in ''.join(name.split()):
            name = 'سوبر ماركت ' + name
        if area and not name.endswith(area):
            name += ' ب' + area
        by_id[row['id']]['pickup_label'] = name


def order_call_ice_config(user_id):
    urls=[x.strip() for x in os.environ.get('WALLAHA_TURN_URL','').split(',') if x.strip()]
    secret=os.environ.get('WALLAHA_TURN_SECRET','')
    servers=[{'urls':'stun:stun.cloudflare.com:3478'}]
    if urls and secret:
        username=f'{int(time.time())+10800}:{int(user_id)}'
        credential=base64.b64encode(hmac.new(secret.encode(),username.encode(),hashlib.sha1).digest()).decode()
        servers.append({'urls':urls,'username':username,'credential':credential})
        return servers,'relay'
    return servers,'all'

def cleanup_order_calls(db):
    now_s=int(time.time())
    if now_s-ORDER_CALL_CLEANUP_STATE['last']<60: return
    with ORDER_CALL_CLEANUP_LOCK:
        if now_s-ORDER_CALL_CLEANUP_STATE['last']<60: return
        db.execute("UPDATE order_calls SET status='ended',offer='{}',updated_at=? WHERE status='ringing' AND created_at<=?",(now_s,now_s-90))
        db.execute("UPDATE order_calls SET status='ended',offer='{}',updated_at=? WHERE status='connected' AND updated_at<=?",(now_s,now_s-7200))
        db.execute("DELETE FROM order_call_signals WHERE call_id IN (SELECT id FROM order_calls WHERE status IN ('ended','rejected'))")
        db.execute('DELETE FROM order_calls WHERE updated_at<?',(now_s-86400,))
        ORDER_CALL_CLEANUP_STATE['last']=now_s


def staff_state(view, permissions):
    allowed=set(permissions)
    if not allowed.intersection({'admin-orders','admin-driver-list','admin-map-section','admin-daily','admin-overview'}): view['orders']=[]
    if not allowed.intersection({'admin-driver-list','admin-driver-shifts','admin-map-section','admin-daily','admin-overview'}): view['drivers']=[]
    if not allowed.intersection({'admin-products','admin-categories','admin-overview'}): view['products']=[]
    if not allowed.intersection({'admin-products','admin-merchants','admin-categories'}): view['merchants']=[];view['categories']=[]
    if 'admin-driver-shifts' not in allowed: view['driver_shifts']=[]
    if 'admin-daily' not in allowed: view['daily_distances']=[];view['daily_resets']=[]
    if 'admin-ratings' not in allowed: view['ratings']=[];view['driver_complaints']=[]
    if 'admin-featured' not in allowed: view['featured_people']=[];view['featured_rewards']=[]
    if 'admin-support' not in allowed: view['support_tickets']=[]
    if 'admin-overview' not in allowed and 'admin-daily' not in allowed: view['daily_stats']=None
    if 'admin-products' not in allowed: view['draft_catalog']=[]
    if 'admin-services' not in allowed: view['services']=[]
    if 'admin-delivery-rate' not in allowed: view['area_fees']={}
    if 'admin-orders' not in allowed and 'admin-driver-list' not in allowed: view['chat_threads']=[];view['chat_counts']={}
    view['driver_wallets']={};view['wallet_unlocked']=False
    view['settings']={k:v for k,v in view['settings'].items() if (k.startswith('commission_') and 'admin-commission' in allowed) or ((k in ('delivery_fee','per_km_rate','delivery_base_km','delivery_base_fee','delivery_extra_rate') or k in PARCEL_RATE_KEYS or k.startswith('ride_')) and 'admin-delivery-rate' in allowed)}
    view['staff_permissions']=list(allowed)
    return view


def accepted_app_terms(db, user_id):
    return bool(db.execute(
        'SELECT 1 FROM app_terms_acceptances WHERE user_id=? AND version=?',
        (user_id, APP_TERMS_VERSION),
    ).fetchone())


def submitted_app_terms_version(data):
    version = data.get('terms_version')
    return version if isinstance(version, str) and version in PUBLISHED_APP_TERMS_VERSIONS else None


def record_app_terms(db, user_id, version):
    db.execute('INSERT OR IGNORE INTO app_terms_acceptances VALUES (?, ?, ?)',
               (user_id, version, now()))


def merchant_terms_email_body(shop, username, accepted_at):
    """Include a snapshot of the accepted terms in the archived receipt."""
    markup=(ROOT / 'store.html').read_text(encoding='utf-8')
    match=re.search(r'<div class="terms-text" tabindex="0">([\s\S]*?)</div>\s*</dialog>',markup)
    if not match:
        raise ValueError('نص شروط المتجر غير متاح للأرشفة البريدية')
    paragraph_breaks=re.sub(r'</(?:p|h3|section)>', '\n', match.group(1))
    plain=html_unescape(re.sub(r'<[^>]+>', '', paragraph_breaks))
    terms='\n'.join(line.strip() for line in plain.splitlines() if line.strip())
    return (f'إيصال موافقة تاجر على شروط وأحكام ولعة\n'
            f'اسم المتجر: {shop}\n'
            f'اسم حساب التاجر: {username}\n'
            f'تاريخ الموافقة (UTC): {accepted_at}\n'
            f'إصدار الشروط: {MERCHANT_TERMS_VERSION}\n\n'
            f'نص الشروط وقت الموافقة:\n{terms}\n')


@lru_cache(maxsize=5)
def app_document(path):
    # Inline the recovery code so it is available even with a weak connection.
    loader = (ROOT / 'menu-loading.js').read_text().replace('</script', '<\\/script')
    def with_loader(html):
        return html.replace('</body>', '<script>' + loader + '</script></body>', 1).encode()
    if path == '/store':
        html = (ROOT / 'store.html').read_text().replace('__MERCHANT_TERMS_VERSION__', MERCHANT_TERMS_VERSION)
        for name, url in (('vendor/qrcode.js', '/vendor/qrcode.js'), ('catalog-import.js', '/catalog-import.js?v=1')):
            source = (ROOT / name).read_text().replace('</script', '<\\/script')
            html = html.replace(f'<script src="{url}"></script>', '<script>' + source + '</script>')
        return with_loader(html)
    html = (ROOT / 'index.html').read_text().replace('__WALLAHA_UI_REVISION__', APP_UI_REVISION)
    html = html.replace('__WALLAHA_TERMS_VERSION__', APP_TERMS_VERSION)
    if path in ('/', '/customer', '/admin'):
        # Ship startup dependencies in one compressed response, including on weak connections.
        for name in ('maps.js', 'catalog-import.js', 'features.js'):
            source = (ROOT / name).read_text().replace('</script', '<\\/script')
            html = re.sub(r'<script src="/' + re.escape(name) + r'\?[^"<>]*"></script>',
                          lambda match: '<script>' + source + '</script>', html)
            html = re.sub(r'<link rel="preload" as="script" href="/' + re.escape(name) + r'\?[^"<>]*">', '', html)
    return with_loader(html)


@lru_cache(maxsize=6)
def compressed_app_document(path):
    return gzip.compress(app_document(path), compresslevel=5, mtime=0)


@lru_cache(maxsize=32)
def catalog_photo_bytes(path):
    if not re.fullmatch(r'/product-photo-[0-9]+[.]jpg', path):
        return None
    filename = path[1:]
    photo = ROOT / filename
    if photo.is_file():
        return photo.read_bytes()
    for archive_name in ('market-catalog.zip', 'health-beauty-catalog.zip'):
        try:
            with zipfile.ZipFile(ROOT / archive_name) as bundle:
                return bundle.read(filename)
        except (FileNotFoundError, KeyError, zipfile.BadZipFile):
            continue
    return None


APP_PAGES = ('/', '/customer', '/driver', '/driver/settings', '/admin', '/store')


@lru_cache(maxsize=6)
def page_tag(path):
    return 'W/"' + hashlib.sha256(app_document(path)).hexdigest() + '"'


class Handler(BaseHTTPRequestHandler):
    def do_HEAD(self):
        path = urlparse(self.path).path
        if path not in APP_PAGES:
            return self.send_error(405)
        self.serve_page(path)

    def serve_page(self, path):
        # Only the public shell is reusable. User-specific JSON remains no-store.
        tag = page_tag(path)
        tags = [v.strip() for v in self.headers.get('If-None-Match', '').split(',')]
        unchanged = tag in tags or '*' in tags
        self.send_response(304 if unchanged else 200)
        self.send_header('ETag', tag)
        self.send_header('Cache-Control', 'private, no-cache, must-revalidate')
        self.send_header('Vary', 'Accept-Encoding')
        if not unchanged:
            compressed = 'gzip' in self.headers.get('Accept-Encoding', '').lower()
            data = compressed_app_document(path) if compressed else app_document(path)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            if compressed:
                self.send_header('Content-Encoding', 'gzip')
            self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        if not unchanged and self.command != 'HEAD':
            self.wfile.write(data)

    def end_headers(self):
        # Apply browser protections to JSON, HTML, and static responses alike.
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Referrer-Policy', 'strict-origin-when-cross-origin')
        self.send_header('Strict-Transport-Security', 'max-age=31536000')
        self.send_header('Permissions-Policy', 'camera=(self), geolocation=(self), microphone=(self)')
        if getattr(self, '_session_cookie_header', None):
            self.send_header('Set-Cookie', self._session_cookie_header)
        super().end_headers()

    def request_db(self, path):
        server = getattr(self, 'server', None)
        return server.request_db(path) if isinstance(server, WallahaHTTPServer) else connect()

    def session_cookie_token(self, name):
        try:
            cookie = SimpleCookie(self.headers.get('Cookie', '')).get(name)
        except CookieError:
            return None
        return cookie.value if cookie and re.fullmatch(r'[A-Za-z0-9_-]{43}', cookie.value) else None

    def session_digest(self):
        authorization = self.headers.get('Authorization', '')
        if not authorization.startswith('Bearer '):
            return None
        raw = authorization[7:]
        if raw in SESSION_COOKIES:
            name, _ = SESSION_COOKIES[raw]
            raw = self.session_cookie_token(name)
        return hashlib.sha256(raw.encode()).hexdigest() if raw else None

    def set_session_cookie(self, name, token, max_age):
        cookie = SimpleCookie()
        cookie[name] = token
        settings = cookie[name]
        settings['path'] = '/'
        settings['secure'] = True
        settings['httponly'] = True
        settings['samesite'] = 'Strict'
        settings['max-age'] = max(0, max_age)
        self._session_cookie_header = settings.OutputString()

    def sync_customer_id(self, db):
        # Recheck session validity on every poll without loading checkout or rewards.
        digest = self.session_digest()
        cookie = SESSION_COOKIES.get(self.headers.get('Authorization', '').removeprefix('Bearer '))
        if not digest or (cookie and cookie[1] != 'customer'):
            return None
        row = db.execute("""SELECT u.id FROM sessions s JOIN users u ON u.id=s.user_id
            WHERE s.token_hash=? AND (s.expires>? OR s.expires=0)
            AND u.disabled=0 AND u.role='customer'""", (digest, int(time.time()))).fetchone()
        return row['id'] if row else None

    def user(self, db):
        digest = self.session_digest()
        if not digest: return None
        user = db.execute("""SELECT u.id,u.name,u.phone,u.role,u.username,u.email,
            COALESCE((SELECT COUNT(*) FROM orders o WHERE o.user_id=u.id AND o.status='delivered'),0) AS completed_orders,
            COALESCE(u.customer_tier_last_reward_orders,0) AS customer_tier_last_reward_orders,
            COALESCE(u.shipping_discount_cents,0) AS shipping_discount_cents,
            COALESCE(u.order_discount_cents,0) AS order_discount_cents,
            COALESCE((SELECT amount_cents FROM featured_rewards fr WHERE fr.user_id=u.id AND fr.kind='customer_shipping' AND fr.used_order_id IS NULL ORDER BY fr.id LIMIT 1),0) AS next_shipping_discount_cents,
            COALESCE((SELECT amount_cents FROM featured_rewards fr WHERE fr.user_id=u.id AND fr.kind='customer_order' AND fr.used_order_id IS NULL ORDER BY fr.id LIMIT 1),0) AS next_order_discount_cents,
            COALESCE((SELECT amount_cents FROM featured_rewards fr WHERE fr.user_id=u.id AND fr.kind='discount' AND fr.used_order_id IS NULL ORDER BY fr.id LIMIT 1),0) AS next_featured_discount_cents,
            (SELECT id FROM featured_rewards fr WHERE fr.user_id=u.id AND fr.kind='customer_shipping' AND fr.used_order_id IS NULL ORDER BY fr.id LIMIT 1) AS next_shipping_discount_id,
            (SELECT id FROM featured_rewards fr WHERE fr.user_id=u.id AND fr.kind='customer_order' AND fr.used_order_id IS NULL ORDER BY fr.id LIMIT 1) AS next_order_discount_id,
            sm.permissions AS staff_permissions
            FROM sessions s JOIN users u ON u.id=s.user_id LEFT JOIN staff_members sm ON sm.user_id=u.id
            WHERE s.token_hash=? AND (s.expires>? OR (u.role IN ('customer','driver') AND s.expires=0)) AND u.disabled=0""", (digest, int(time.time()))).fetchone()
        # The owner requested exclusive access to the admin dashboard. Existing staff
        # sessions remain stored but cannot read data or call any protected endpoint.
        cookie_session = SESSION_COOKIES.get(self.headers.get('Authorization', '').removeprefix('Bearer '))
        if user and cookie_session and user['role'] != cookie_session[1]:
            return None
        if user and user['role'] == 'admin' and user['staff_permissions'] is not None:
            return None
        return user

    def respond(self, value, code=200):
        value = without_health_catalog(value)
        packed = getattr(self, '_pack_customer_catalog', False)
        if packed:
            for key in ('products', 'draft_catalog'):
                items = value.pop(key, None)
                if items is not None:
                    value[key + '_packed'] = pack_catalog_items(items)
        accepts_gzip = 'gzip' in self.headers.get('Accept-Encoding', '').lower()
        data = gzip_catalog_response(value) if packed and accepts_gzip and 'products_packed' in value else None
        compressed = data is not None
        if data is None:
            data = json.dumps(value, ensure_ascii=False, separators=(',', ':') if packed else None).encode()
            compressed = len(data) > 2048 and accepts_gzip
            if compressed: data = gzip.compress(data, compresslevel=3)
        self.send_response(code)
        if compressed: self.send_header('Content-Encoding', 'gzip')
        self.send_header('Vary', 'Accept-Encoding')
        self.send_header('Cache-Control', 'no-store')
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        is_catalog_file = urlparse(self.path).path == '/api/products/import-file'
        max_bytes = ((MAX_FILE_BYTES + 2) // 3) * 4 + 2048 if is_catalog_file else 3_000_000
        n = int(self.headers.get("Content-Length", "0"))
        if not 0 <= n <= max_bytes:
            raise ValueError("حجم الطلب كبير")
        return json.loads(self.rfile.read(n) or b"{}")

    def store_read(self, path):
        def response(data, code=200):
            return data, code

        with self.request_db(path) as db:
            user=self.user(db)
            if not user: return response({'error':'سجّل الدخول أولًا'},401)
            if user['role']!='merchant': return response({'error':'خاص بحساب المتجر'},403)
            if temporary_market.enabled(db):
                return response({'error':'تطبيق المتجر متوقف مؤقتًا لحين التعاقد مع المحلات؛ بياناته محفوظة.'},503)
            shop=merchant_shop(db,user['id'])
            if not shop: return response({'error':'حساب المتجر غير نشط'},403)
            if path.endswith('/order-alerts'):
                db.execute('BEGIN')
                orders=rows(db,'''SELECT CASE WHEN o.status='medicine_review' THEN -(o.id*8+1) ELSE o.id END AS id,
                    o.id AS order_id,o.order_number,CASE WHEN o.status='medicine_review' THEN 'روشتة جديدة للمراجعة'
                    WHEN o.prescription_only THEN 'تمت الموافقة على الطلب للتجهيز' ELSE 'طلب جديد للتجهيز' END AS detail FROM orders o
                    JOIN merchant_order_pickups h ON h.order_id=o.id
                    WHERE h.merchant_id=? AND o.kind='products' AND NOT o.shop_anywhere
                    AND ((o.pharmacy_reply IS NOT NULL AND o.status='medicine_review')
                    OR (o.status IN ('new','awaiting_driver') AND o.payment_status='confirmed'
                    AND o.medicine_review=0 AND (NOT o.prescription_only OR o.quote_accepted)))
                    AND h.secret IS NULL
                    AND NOT EXISTS (SELECT 1 FROM store_unavailable u JOIN order_items i
                        ON i.rowid=u.item_id AND i.order_id=u.order_id WHERE u.order_id=o.id)
                    ORDER BY o.id''',(shop['id'],))
                orders.extend(chat_notifications.store_activity(db,shop['id']))
                # Older Android clients wrap the display number in a fixed
                # preparation prompt. Keep non-preparation alerts unambiguous.
                if self.headers.get('User-Agent','').startswith('Dalvik/') and 'details' not in parse_qs(urlparse(self.path).query):
                    for alert in orders:
                        if alert['id']<0:
                            number=alert['order_number'] or alert['order_id']
                            alert['number']=number
                            alert['order_number']=f"{number} · {alert['detail']} · الطلب ده مش"
                return response({'orders':orders,**notification_audio_settings(db, 'merchant')})
            if path.endswith('/profile'):
                details=db.execute('SELECT name,category,area,address,image FROM merchants WHERE id=?',(shop['id'],)).fetchone()
                accepted = db.execute('SELECT 1 FROM app_terms_acceptances WHERE user_id=? AND version=?',
                                      (user['id'], MERCHANT_TERMS_VERSION)).fetchone()
                return response({**dict(details),'username':user['username'],'terms_accepted':bool(accepted)})
            if path.endswith('/discounts'):
                ids=shop['product_discount_ids']
                return response({'percent':shop['product_discount_percent'],
                    'product_ids':json.loads(ids) if ids is not None else None,
                    'items':store_discount_products(db,shop['id'])})
            if path.endswith('/offers'):
                return response({'product_discount_percent': shop['product_discount_percent'], 'items':rows(db,"""SELECT o.product_id,o.title,o.detail,o.image,o.slot,p.price,p.name AS product_name
                    FROM merchant_offers o JOIN products p ON p.id=o.product_id
                    WHERE o.merchant_id=? AND p.merchant_id=o.merchant_id AND NOT p.deleted ORDER BY o.updated_at DESC, o.product_id DESC""",(shop['id'],))})
            if path.endswith('/products'):
                db.execute('BEGIN')
                revision = menu_version(db, shop['id'])
                known = parse_qs(urlparse(self.path).query).get('revision', [''])[0]
                if revision == known:
                    return response({'revision':revision,'unchanged':True})
                items=rows(db, """SELECT p.id,p.name,p.price,p.stock,p.active,p.image,p.merchant_id,p.category,p.store_section,
                    p.requires_prescription,p.price_pending,p.price_basis_weight_kg,p.sale_step_grams,p.min_weight_grams,p.strips_per_box,p.offer_pack,
                    c.active AND NOT c.deleted AS category_active
                    FROM products p LEFT JOIN categories c ON c.name=p.category
                    WHERE p.merchant_id=? AND NOT p.deleted ORDER BY p.id DESC""", (shop['id'],))
                discounts=merchant_product_discounts(db, shop['id'])
                for item in items:
                    if (item['active'] and item['category_active'] and item['price']>0
                        and not item['price_pending'] and not health_catalog_item(item)):
                        percent=merchant_product_discount_percent(item,discounts)
                        if percent:
                            item['discount_percent']=percent
                            item['discounted_price']=merchant_product_price(item,discounts)
                    item['sold_by_weight']=sold_by_weight(item)
                    if item['sold_by_weight'] and item['sale_step_grams'] is None:
                        item['stock_kg']=round(item['stock'] * weight_basis(item), 6)
                    for key in ('merchant_id','category','requires_prescription','price_pending','category_active','price_basis_weight_kg'):
                        item.pop(key)
                return response({'items':items,'revision':revision,'pharmacy':shop['category'] in HEALTH_CATEGORIES})
            db.execute('BEGIN')
            view = parse_qs(urlparse(self.path).query).get('view', [''])[0]
            if view == 'wallet':
                result = {'wallet': store_wallet(db, shop['id'])}
                month = parse_qs(urlparse(self.path).query).get('month', [''])[0]
                if month:
                    result['statement'] = store_statement(db, shop['id'], month)
                return response(result)
            historical_orders = "o.status IN ('delivered','cancelled','returned','delivery_failed')"
            current_orders = """(o.status='returning' OR
                (o.pharmacy_reply IS NOT NULL AND o.status IN ('medicine_review','quote_pending','payment_review')) OR (
                o.payment_status='confirmed' AND o.medicine_review=0 AND
                (NOT o.prescription_only OR o.quote_accepted) AND
                o.status IN ('new','awaiting_driver','offered','assigned','ready','picked_up','on_way')))"""
            if view=='history' and parse_qs(urlparse(self.path).query).get('include_returns')==['1']:
                historical_orders = f"({historical_orders} OR o.status='returning')"
            conditions = {'current': current_orders, 'history': historical_orders}
            condition = conditions.get(view, f'({historical_orders} OR {current_orders})')
            orders=rows(db,f'''SELECT o.id,o.order_number,o.status,o.total,o.delivery_fee,o.delivery_failure_reason,o.payment,o.payment_channel,
                o.pharmacy_reply,
                o.pharmacy_reply IS NOT NULL AND o.status IN ('medicine_review','quote_pending','payment_review','new','awaiting_driver')
                    AND h.secret IS NULL AS can_view_prescription,
                d.name AS driver_name,h.secret IS NOT NULL AS prepared,h.combined,
                h.verified_driver_id IS NOT NULL AS verified,h.secret AS handoff_secret,
                COALESCE(h.collected_at,(SELECT MIN(e.at) FROM events e WHERE e.order_id=o.id AND e.action IN (
                    'الطيار استلم الطلب من المتجر بمسح QR وهو في الطريق للتسليم',
                    'استلم المندوب الطلب وأرفق صورة الاستلام وهو في الطريق للتسليم'
                ))) AS picked_up_at,
                (SELECT MIN(e.at) FROM events e WHERE e.order_id=o.id AND e.action IN (
                    'تم التسليم وأرفق الطيار صورة المكان','أكدت الإدارة التسليم نيابة عن الطيار لضعف الشبكة')) AS delivered_at
                FROM orders o JOIN merchant_order_pickups h ON h.order_id=o.id
                LEFT JOIN drivers d ON d.id=COALESCE(h.verified_driver_id,o.driver_id)
                WHERE h.merchant_id=? AND o.kind='products' AND NOT o.shop_anywhere
                AND {condition}
                ORDER BY o.id DESC''',(shop['id'],))
            wallet={'balance_cents':0,'pending_cents':0}
            for order in orders:
                secret=order.pop('handoff_secret')
                if secret and not order['verified'] and order['status'] in ('awaiting_driver','offered','assigned','ready'):
                    order['pickup_qr']=store_pickup_qr(order['id'],secret)
                pending=pending_store_item(db,order['id']) if order['status'] in ('new','awaiting_driver') else None
                order['unavailable_item']=pending['name'] if pending else ''
                order['can_reply_prescription'] = order['pharmacy_reply'] is not None and order['status']=='medicine_review'
                order['can_prepare']=not pending and not order['prepared'] and order['status'] in ('new','awaiting_driver')
                order['can_report_unavailable']=order['can_prepare'] and order['payment']=='cash' and not order['combined']
                items=rows(db,'''SELECT oi.rowid AS item_id,oi.name,oi.quantity,oi.unit,oi.requested_amount,oi.unit_price,oi.line_cents,
                    COALESCE(p.image,'') AS image
                    FROM order_items oi LEFT JOIN products p ON p.id=oi.product_id
                    WHERE oi.order_id=? AND (?=0 OR oi.pickup_merchant_id=?) ORDER BY oi.rowid''',(order['id'],order['combined'],shop['id']))
                order['items']=items
                order['products_cents']=store_order_cents(order, items)
                del order['delivery_fee'], order['total']
                if order['status']=='delivered':
                    wallet['balance_cents']+=order['products_cents']
                elif order['status'] in ('picked_up','on_way'):
                    wallet['pending_cents']+=order['products_cents']
            if view in ('history','returns'):
                return response({'orders':orders})
            result = {'shop':shop['name'],'orders':orders,**notification_audio_settings(db, 'merchant')}
            if view == 'current':
                result['activity']=chat_notifications.store_activity(db,shop['id'])
            if view != 'current':
                result['wallet'] = wallet
            return response(result)

    def do_GET(self):
        path = urlparse(self.path).path
        if path.startswith('/notification-audio/'):
            tone = path.removeprefix('/notification-audio/').removesuffix('.wav')
            audio = None
            if path == f'/notification-audio/{tone}.wav':
                if tone in NOTIFICATION_TONES:
                    audio = (TONE_AUDIO / f'tone_{tone}.wav').read_bytes()
                elif CUSTOM_TONE_ID.fullmatch(tone):
                    with connect() as db:
                        stored = db.execute('SELECT audio FROM notification_audio WHERE id=?', (tone,)).fetchone()
                    audio = stored['audio'] if stored else None
            if audio is None:
                return self.respond({'error':'النغمة غير موجودة'},404)
            size = len(audio)
            start, end = 0, size - 1
            requested = re.fullmatch(r'bytes=(\d{0,10})-(\d{0,10})', self.headers.get('Range',''))
            if requested and (requested[1] or requested[2]):
                if requested[1]:
                    start = int(requested[1])
                    if requested[2]:
                        end = min(end, int(requested[2]))
                else:
                    start = max(0, size - int(requested[2]))
                if start > end:
                    self.send_response(416)
                    self.send_header('Content-Range', f'bytes */{size}')
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                self.send_response(206)
                self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
            else:
                self.send_response(200)
            self.send_header('Accept-Ranges','bytes')
            self.send_header('Content-Type','audio/wav')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Length',str(end-start+1))
            self.send_header('Cache-Control','public, max-age=86400')
            self.end_headers()
            self.wfile.write(audio[start:end+1])
            return
        if path == '/api/store/prescription':
            with connect() as db:
                user = self.user(db)
                if not user or user['role'] != 'merchant':
                    return self.respond({'error':'خاص بحساب الصيدلية'},403)
                shop = merchant_shop(db, user['id'])
                oid = parse_qs(urlparse(self.path).query).get('id', [''])[0]
                order = db.execute('''SELECT prescription FROM orders WHERE id=? AND merchant_id=?
                    AND pharmacy_reply IS NOT NULL AND NOT shop_anywhere
                    AND status IN ('medicine_review','quote_pending','payment_review','new','awaiting_driver')
                    AND NOT EXISTS (SELECT 1 FROM merchant_handoffs WHERE order_id=orders.id)''', (oid, shop['id'])).fetchone() if shop and shop['category'] in HEALTH_CATEGORIES else None
                if not order:
                    return self.respond({'error':'الروشتة غير متاحة لهذه الصيدلية'},404)
                return self.respond({'image':order['prescription']})
        if path in ('/api/store/orders','/api/store/order-alerts','/api/store/products','/api/store/profile','/api/store/offers','/api/store/discounts'):
            # Release the read slot and snapshot before compression or socket I/O.
            return self.respond(*self.store_read(path))
        if path == '/health':
            try:
                with connect() as db:
                    db.execute('SELECT 1').fetchone()
                return self.respond({'ok':True})
            except sqlite3.Error:
                return self.respond({'ok':False},503)
        banner_image = re.fullmatch(r'/banner-image/([0-9a-f]{64})[.]jpg',path)
        if banner_image:
            with connect() as db:
                row = db.execute('SELECT jpeg FROM banner_images WHERE digest=?',(banner_image[1],)).fetchone()
            if not row: return self.respond({'error':'الصورة غير متاحة'},404)
            self.send_response(200)
            self.send_header('Content-Type','image/jpeg')
            self.send_header('Cache-Control','public, max-age=31536000, immutable')
            self.send_header('Content-Length',str(len(row['jpeg'])))
            self.end_headers()
            self.wfile.write(row['jpeg'])
            return
        if path == '/api/map-roads':
            params = parse_qs(urlparse(self.path).query)
            try:
                lat = float(params.get('lat', [''])[0])
                lon = float(params.get('lon', [''])[0])
            except (ValueError, TypeError):
                return self.respond({'error':'حدد منطقة على الخريطة أولاً'},400)
            if not (29.68 <= lat <= 30.04 and 31.08 <= lon <= 31.52):
                return self.respond({'error':'المكان خارج نطاق خريطة البدرشين'},400)
            # A small, explicitly requested viewport keeps the public OSM service load bounded.
            key = (round(lat, 3), round(lon, 3))
            with ROAD_LOCK:
                entry = ROAD_STATE['cache'].get(key)
                if entry and time.monotonic()-entry[0] < 86400:
                    return self.respond({'roads':entry[1], 'source':'OpenStreetMap'})
                if time.monotonic()-ROAD_STATE['last'] < 4:
                    return self.respond({'error':'انتظر ثواني ثم جرّب منطقة أخرى'},429)
                ROAD_STATE['last'] = time.monotonic()
            query = ('[out:json][timeout:15];'
                     '(way(around:900,%.5f,%.5f)[highway~"^(residential|living_street|unclassified|service|pedestrian|footway|tertiary|secondary|primary)$"];);'
                     'out geom 400;') % key
            try:
                request = Request('https://overpass-api.de/api/interpreter',
                                  data=urlencode({'data':query}).encode(),
                                  headers={'User-Agent':'Walla3ha/1.0 (+https://walla3ha.com)',
                                           'Content-Type':'application/x-www-form-urlencoded',
                                           'Accept':'application/json'})
                with urlopen(request,timeout=20) as response:
                    payload=json.load(response)
                roads=[]
                for item in payload.get('elements',[])[:400]:
                    geometry=item.get('geometry') or []
                    coords=[[node['lat'],node['lon']] for node in geometry
                            if isinstance(node.get('lat'),(int,float)) and isinstance(node.get('lon'),(int,float))]
                    if len(coords)<2: continue
                    tags=item.get('tags') or {}
                    roads.append({'id':item.get('id'), 'name':tags.get('name:ar') or tags.get('name') or '',
                                  'points':coords})
                with ROAD_LOCK:
                    cache=ROAD_STATE['cache']
                    if len(cache)>120: cache.clear()
                    cache[key]=(time.monotonic(),roads)
                return self.respond({'roads':roads,'source':'OpenStreetMap'})
            except Exception:
                return self.respond({'error':'تعذر تحميل شوارع المنطقة الآن؛ كبّر الخريطة وحدد النقطة يدويًا'},502)
        if path == '/api/geocode':
            query = parse_qs(urlparse(self.path).query).get('q', [''])[0].strip()
            if len(query) < 3 or len(query) > 150: return self.respond({'error':'اكتب عنوانًا واضحًا داخل البدرشين'},400)
            normalized_query = normalize_map_search(query)
            if normalized_query in ('متحفميترهينه', 'متحفميترهينهالمفتوح', 'متحفممفيس', 'متحفممفيسالمفتوح', 'mitrahinamuseum', 'memphisopenairmuseum'):
                # OpenStreetMap way 653703866 provides the museum's mapped center.
                return self.respond({'results': [{
                    'lat': 29.8495393, 'lon': 31.2551183,
                    'label': 'متحف ميت رهينة المفتوح، البدرشين، الجيزة',
                }], 'source': 'OpenStreetMap'})
            cache_key = query.casefold()
            with GEOCODE_LOCK:
                entry = GEOCODE_STATE['cache'].get(cache_key)
                if entry and time.monotonic()-entry[0] < (3600 if entry[1] else 30): return self.respond({'results':entry[1]})
                if time.monotonic()-GEOCODE_STATE['last'] < 1.2: return self.respond({'error':'انتظر لحظة ثم ابحث مرة أخرى'},429)
                GEOCODE_STATE['last'] = time.monotonic()
            # Verified Google Maps place listing; keep explicit pin review for moved venues.
            if normalized_query in ('مركزشرطهالبدرشين','قسمشرطهالبدرشين','مركزشرطهالبدراشين'):
                return self.respond({'results':[{
                    'lat':29.8469292,'lon':31.2742704,
                    'label':'مركز شرطة البدرشين، مدينة البدراشين، الجيزة — راجع الدبوس عند المدخل',
                }],'source':'Google Maps place listing'})
            results = []
            source = 'OpenStreetMap'
            provider_responded = False
            if os.environ.get('WALLAHA_GOOGLE_MAPS_SERVER_KEY', '').strip():
                try:
                    payload=google_maps_request('https://places.googleapis.com/v1/places:searchText', {
                        'textQuery':query, 'languageCode':'ar', 'regionCode':'EG',
                        'pageSize':8,
                        'locationRestriction': {'rectangle': {
                            'low': {'latitude':29.70,'longitude':31.10},
                            'high': {'latitude':30.02,'longitude':31.50},
                        }},
                    }, 'places.id,places.displayName,places.formattedAddress,places.location,places.types', timeout=5)
                    results=[]
                    for place in payload.get('places',[]):
                        location=place.get('location') or {}
                        lat,lon=location.get('latitude'),location.get('longitude')
                        if not isinstance(lat,(int,float)) or not isinstance(lon,(int,float)) or not (29.70<=lat<=30.02 and 31.10<=lon<=31.50): continue
                        title=(place.get('displayName') or {}).get('text','')
                        address=place.get('formattedAddress','')
                        results.append({'lat':lat,'lon':lon,'label':(title+'، '+address).strip('، '),'place_id':place.get('id')})
                    provider_responded = True
                    if results:
                        source = 'Google Maps'
                except Exception:
                    results = []
            if not results:
                try:
                    results = nominatim_places(query)
                    provider_responded = True
                except (OSError, ValueError):
                    pass
            if not results:
                try:
                    # A street with a similar name is not a trustworthy match for a named place.
                    url = 'https://photon.komoot.io/api/?' + urlencode({'q':query,'limit':8,'countrycode':'EG','bbox':'31.10,29.70,31.50,30.02','lat':'29.8513','lon':'31.2744'})
                    request = Request(url,headers={'User-Agent':'Walla3ha/1.0 (+https://walla3ha.com)','Accept':'application/json'})
                    with urlopen(request,timeout=5) as response: payload=json.load(response)
                    results=[]
                    for feature in payload.get('features',[])[:8]:
                        lon,lat=feature.get('geometry',{}).get('coordinates',[None,None])[:2]
                        if not isinstance(lat,(int,float)) or not isinstance(lon,(int,float)) or not (29.70<=lat<=30.02 and 31.10<=lon<=31.50): continue
                        props=feature.get('properties',{})
                        name=str(props.get('name') or '')
                        normalized=lambda value: re.sub(r'[\s\W_]+','',str(value).casefold().replace('أ','ا').replace('إ','ا').replace('آ','ا').replace('ة','ه').replace('ى','ي'))
                        terms=[normalized(word) for word in query.split() if len(normalized(word))>2 and normalized(word) not in ('شارع','طريق','مركز','مدينه')]
                        context=' '.join(str(props.get(k) or '') for k in ('name','street','housenumber','district','city','county','state'))
                        if terms and not all(term in normalized(context) for term in terms): continue
                        if ('شرط' in normalized(query) or 'مستشف' in normalized(query)) and (props.get('osm_key')=='highway' or name.strip().startswith('شارع ')): continue
                        label='، '.join(str(props[k]) for k in ('name','street','housenumber','district','city','county','state') if props.get(k))
                        results.append({'lat':lat,'lon':lon,'label':label or query})
                    results=results[:5]
                    provider_responded = True
                except Exception:
                    results = []
            if not results:
                try:
                    results = osm_named_places(query)
                    provider_responded = True
                except Exception:
                    pass
            if not results and not provider_responded:
                return self.respond({'error':'البحث غير متاح الآن؛ حدد المكان بلمسة على الخريطة أو الصق رابط اللوكيشن'},502)
            with GEOCODE_LOCK:
                cache = GEOCODE_STATE['cache']
                if len(cache) > 400:
                    cache.clear()
                cache[cache_key] = (time.monotonic(), results)
            return self.respond({'results':results,'source':source})
        if path == '/api/resolve-map-link':
            link=parse_qs(urlparse(self.path).query).get('url',[''])[0].strip()
            parsed=urlparse(link)
            if len(link)>512 or parsed.scheme!='https' or parsed.hostname not in MAP_LINK_HOSTS:
                return self.respond({'error':'الصق رابط Google Maps صحيحًا'},400)
            try:
                request=Request(link,headers={'User-Agent':'Walla3ha/1.0 (+https://walla3ha.com)'})
                with build_opener(SafeMapsRedirect()).open(request,timeout=7) as response:
                    final=response.url
                if urlparse(final).hostname not in MAP_LINK_HOSTS: raise ValueError()
                return self.respond({'url':final})
            except Exception:
                return self.respond({'error':'تعذر قراءة الرابط المختصر؛ افتح اللوكيشن وانسخ الرابط الكامل أو حدد النقطة على الخريطة'},502)
        if path == '/api/ui-version':
            return self.respond({'revision': APP_UI_REVISION})
        if path == '/api/auth-config':
            from account_support import mail_ready, sms_ready
            with connect() as db:
                wa=db.execute("SELECT value FROM settings WHERE key='whatsapp'").fetchone()
                return self.respond({'email_otp_ready':mail_ready(),'sms_otp_ready':sms_ready(),'ai_ready':bool(os.environ.get('OPENAI_API_KEY')),'whatsapp':wa['value'] if wa else ''})
        if path == '/api/maps-config':
            # Maps JavaScript browser keys are public; restrict this key to walla3ha.com
            # and to the Maps JavaScript API in Google Cloud Console.
            with connect() as db:
                saved=db.execute("SELECT value FROM settings WHERE key='google_maps_browser_key'").fetchone()
            return self.respond({'google_maps_key': saved['value'] if saved else os.environ.get('WALLAHA_GOOGLE_MAPS_API_KEY','')})
        if path == '/api/customer-sync':
            raw=parse_qs(urlparse(self.path).query).get('since',['-1'])[0]
            try:since=int(raw)
            except (ValueError,TypeError):since=-1
            if not -1<=since<=9007199254740991:since=-1
            with self.request_db(path) as db:
                db.execute('BEGIN')
                authenticated = bool(self.headers.get('Authorization'))
                user_id = self.sync_customer_id(db) if authenticated else None
                if authenticated and user_id is None:
                    result = None
                else:
                    result = customer_live_delta(db, since)
                    if authenticated:
                        result['customer_account_revision'] = customer_account_revision(db, user_id)
                        result.update(notification_audio_settings(db, 'customer'))
            if result is None:
                return self.respond({'error':'سجل الدخول بحساب العميل'},401)
            return self.respond(result)
        if path == '/api/catalog':
            with self.request_db(path) as db:
                params=parse_qs(urlparse(self.path).query)
                if params.get('customer_catalog',[''])[0]=='compact':
                    self._pack_customer_catalog = params.get('catalog_format',[''])[0]=='rows'
                    db.execute('BEGIN')
                    return self.respond({**customer_catalog_state(db,params.get('customer_catalog_revision',[''])[0],packed=self._pack_customer_catalog),
                        'banner_offers':published_banner_offers(db),'areas':AREAS,
                        'area_fees':{x['area']:x['fee'] for x in db.execute('SELECT * FROM area_fees')},
                        'services':rows(db,'SELECT * FROM services WHERE active=1 AND key NOT GLOB "ride_*" ORDER BY rowid')})
                return self.respond({
                    'banner_offers': published_banner_offers(db),
                    'draft_catalog': apply_customer_product_prices(db,preview_catalog(db)),
                    'areas': AREAS,
                    'area_fees': {x['area']:x['fee'] for x in db.execute('SELECT * FROM area_fees')},
                    'categories': temporary_market.public_categories(db) if temporary_market.enabled(db) else rows(db, 'SELECT * FROM categories WHERE active=1 ORDER BY sort_order,name'),
                    'merchants': customer_merchants(db),
                    'store_groups': [] if temporary_market.enabled(db) else store_groups(db, public=True),
                    'temporary_market_mode': temporary_market.enabled(db),
                    'products': temporary_market.catalogue(db) if temporary_market.enabled(db) else customer_products(db),
                    'services': rows(db, 'SELECT * FROM services WHERE active=1 AND key NOT GLOB "ride_*" ORDER BY rowid'),
                })
        if path in APP_PAGES:
            return self.serve_page(path)
        if path.startswith('/manifest/') and path.endswith('.json'):
            role=path.split('/')[-1][:-5]
            if role not in ('customer','driver','admin'): return self.respond({'error':'غير موجود'},404)
            title={'customer':'ولعه للعميل','driver':'ولعه للمندوب','admin':'ولعه الإدارة'}[role]
            data=json.dumps({'name':title,'short_name':title,'id':'/'+role,'start_url':'/'+role,'scope':'/','display':'standalone','background_color':'#f3f7f5','theme_color':'#093d3a','icons':[{'src':'/icon-192.png','sizes':'192x192','type':'image/png','purpose':'any maskable'},{'src':'/icon-512.png','sizes':'512x512','type':'image/png','purpose':'any maskable'}]},ensure_ascii=False).encode()
            self.send_response(200);self.send_header('Content-Type','application/manifest+json');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
            return
        if re.fullmatch(r'/product-photo-[0-9]+[.]jpg',path):
            data = catalog_photo_bytes(path)
            if data is None:
                return self.respond({'error':'الصورة غير متاحة'},404)
            self.send_response(200);self.send_header('Content-Type','image/jpeg');self.send_header('Cache-Control','public, max-age=86400');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
            return
        if re.fullmatch(r'/product-illustration/[0-9]+[.]svg',path):
            pid=int(path.split('/')[-1][:-4])
            with connect() as db:
                p=db.execute('SELECT name,category,image FROM products WHERE id=? AND (catalog_preview=1 OR image=?)',(pid,path)).fetchone()
            if not p: return self.respond({'error':'الصورة غير متاحة'},404)
            if re.fullmatch(r'/product-photo-[0-9]+[.]jpg',p['image'] or '') or (p['image'] or '').startswith('https://'):
                self.send_response(302);self.send_header('Location',p['image']);self.end_headers();return
            image=product_illustration(p['name'],p['category']).encode()
            self.send_response(200);self.send_header('Content-Type','image/svg+xml; charset=utf-8');self.send_header('Cache-Control','public, max-age=3600');self.send_header('Content-Length',str(len(image)));self.end_headers();self.wfile.write(image)
            return
        if path == '/icon.svg':
            data=(ROOT/'icon.svg').read_bytes()
            self.send_response(200);self.send_header('Content-Type','image/svg+xml');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
            return
        if path in ('/vendor/jsQR.js','/vendor/qrcode.js'):
            data=(ROOT/path[1:]).read_bytes()
            self.send_response(200)
            self.send_header('Content-Type','application/javascript; charset=utf-8')
            self.send_header('Cache-Control','public, max-age=86400')
            self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path in ('/icon-192.png','/icon-512.png','/sw.js','/maps.js','/features.js','/catalog-import.js','/leaflet.js','/leaflet.css'):
            data=(ROOT/path[1:]).read_bytes()
            mime='text/css' if path=='/leaflet.css' else 'application/javascript' if path in ('/sw.js','/maps.js','/features.js','/catalog-import.js','/leaflet.js') else 'image/png'
            compressed = mime!='image/png' and len(data)>2048 and 'gzip' in self.headers.get('Accept-Encoding','').lower()
            if compressed: data=gzip.compress(data,compresslevel=5)
            self.send_response(200);self.send_header('Content-Type',mime);self.send_header('Cache-Control','no-cache' if path in ('/sw.js','/maps.js','/features.js','/catalog-import.js') else 'public, max-age=86400');self.send_header('Vary','Accept-Encoding')
            if compressed: self.send_header('Content-Encoding','gzip')
            self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
            return
        if path == "/api/driver/offers":
            with self.request_db(path) as db:
                user = self.user(db)
                if not user: return self.respond({"error":"سجل الدخول أولًا"},401)
                if user["role"] != "driver": return self.respond({"error":"خاص بالطيار فقط"},403)
                driver = db.execute("SELECT id FROM drivers WHERE user_id=?",(user["id"],)).fetchone()
                if not driver: return self.respond({"error":"حساب الطيار غير موجود"},404)
                refresh_offers(db)
                db.commit()
                offers = rows(db,"SELECT id,offer_until FROM orders WHERE driver_id=? AND status='offered' AND offer_until>? ORDER BY id DESC LIMIT 20",(driver["id"],int(time.time())))
                add_offer_pickups(db, offers)
                return self.respond({"offers":offers,**notification_audio_settings(db, 'driver')})
        if path == '/api/order/submission':
            request_id=parse_qs(urlparse(self.path).query).get('request_id',[''])[0]
            if not request_id or len(request_id)>100:
                return self.respond({'error':'معرف الطلب غير صالح'},400)
            with connect() as db:
                user=self.user(db)
                if not user or user['role']!='customer':
                    return self.respond({'error':'سجل الدخول بحساب العميل'},401)
                order=db.execute('SELECT id FROM orders WHERE user_id=? AND client_request_id=?',
                                 (user['id'],request_id)).fetchone()
                return self.respond({'order_id':order['id'] if order else None})
        if path == '/api/order/driver-avatar':
            raw = parse_qs(urlparse(self.path).query).get('order_id', [''])[0]
            if not re.fullmatch(r'[0-9]{1,18}', raw):
                return self.respond({'error': 'رقم الطلب غير صحيح'}, 400)
            with connect() as db:
                user = self.user(db)
                if not user or user['role'] != 'customer':
                    return self.respond({'error': 'سجل الدخول بحساب العميل'}, 401)
                row = db.execute('''SELECT o.status, d.photo FROM orders o
                    JOIN drivers d ON d.id=o.driver_id
                    WHERE o.id=? AND o.user_id=?''', (int(raw), user['id'])).fetchone()
                if not row or row['status'] not in (*TRACKABLE_ORDER_STATUSES, 'delivered'):
                    return self.respond({'error': 'غير متاح'}, 404)
                return self.respond({'photo': row['photo']})
        if path == '/api/order/tracking':
            raw=parse_qs(urlparse(self.path).query).get('order_id',[''])[0]
            if not raw.isdigit(): return self.respond({'error':'رقم الطلب غير صحيح'},400)
            with connect() as db:
                user=self.user(db)
                if not user: return self.respond({'error':'سجل الدخول أولًا'},401)
                order=db.execute("SELECT o.id,o.user_id,o.status,o.driver_id,o.pickup_lat,o.pickup_lon,o.latitude,o.longitude,d.lat AS driver_lat,d.lon AS driver_lon,d.location_at AS driver_location_at FROM orders o LEFT JOIN drivers d ON d.id=o.driver_id WHERE o.id=?",(int(raw),)).fetchone()
                if not order or user['role']!='customer' or order['user_id']!=user['id']:
                    return self.respond({'error':'التتبع متاح لصاحب الطلب فقط'},403)
                result=dict(order);result.pop('user_id')
                if result['status'] not in TRACKABLE_ORDER_STATUSES:
                    result['driver_lat']=result['driver_lon']=result['driver_location_at']=None
                return self.respond({'order':result})
        if path != "/api/state":
            return self.respond({"error": "غير موجود"}, 404)
        with connect() as db:
            user = self.user(db)
            if not user: return self.respond({'error':'سجل الدخول أولًا'}, 401)
            if user['role']=='merchant': return self.respond({'error':'استخدم تطبيق المتاجر'},403)
            refresh_offers(db)
            cleanup_order_calls(db)
            # Release maintenance writes before building the potentially large snapshot.
            db.commit()
            # Keep the revision and catalog rows in the same SQLite snapshot.
            if not db.in_transaction: db.execute('BEGIN')
            params=parse_qs(urlparse(self.path).query)
            compact_customer=user['role']=='customer' and params.get('customer_catalog',[''])[0]=='compact'
            # Only the new customer UI knows how to load driver avatars on demand.
            light_orders = compact_customer and self.headers.get('X-Customer-Media') == 'lazy'
            driver_state_view=parse_qs(urlparse(self.path).query).get('driver_view',['active'])[0]
            if driver_state_view not in ('active','history','settings'): driver_state_view='active'
            if user['role']=='admin':
                clause,args='',()
            elif user['role']=='customer':
                clause,args=" WHERE o.user_id=?",(user['id'],)
            elif driver_state_view=='history':
                clause,args=' WHERE d.user_id=?',(user['id'],)
            else:
                clause,args=" WHERE d.user_id=? AND o.status NOT IN ('delivered','cancelled','returned')",(user['id'],)
            if user['staff_permissions'] is not None and not set(json.loads(user['staff_permissions'])).intersection({'admin-orders','admin-driver-list','admin-map-section','admin-daily','admin-overview'}):
                clause, args = ' WHERE 0', ()
            # Proof photos have a separate authenticated endpoint. Read only their presence here.
            columns=[f'o."{col[1]}"' for col in db.execute('PRAGMA table_info(orders)') if col[1] not in ('pickup_photo','delivery_photo','return_photo','prescription')]
            columns.extend(["length(o.pickup_photo)>0 AS has_pickup_photo","length(o.delivery_photo)>0 AS has_delivery_photo","length(o.return_photo)>0 AS has_return_photo","length(o.prescription)>0 AS has_prescription"])
            if user['role']=='driver':
                columns.append("CASE WHEN o.pharmacy_reply IS NULL AND o.status IN ('assigned','ready','picked_up','on_way','returning') THEN o.prescription ELSE '' END AS prescription")
            if light_orders:
                columns.remove('o."proof"')
                columns.append('length(o.proof)>0 AS proof')
            driver_photo="NULL" if light_orders or user['role'] in ('admin','driver') else "d.photo"
            orders = rows(db, "SELECT "+",".join(columns)+",d.name AS driver_name,d.phone AS driver_phone,d.vehicle_type AS driver_vehicle,"+driver_photo+" AS driver_photo,d.lat AS driver_lat,d.lon AS driver_lon,d.location_at AS driver_location_at,m.name AS merchant_name,m.address AS merchant_address FROM orders o LEFT JOIN drivers d ON d.id=o.driver_id LEFT JOIN merchants m ON m.id=o.merchant_id"+clause+" ORDER BY o.id DESC", args)
            item_groups, event_groups = {}, {}
            order_scope = "SELECT o.id FROM orders o LEFT JOIN drivers d ON d.id=o.driver_id" + clause
            if orders:
                item_source = "NULL AS image FROM order_items oi" if light_orders else "COALESCE(NULLIF(p.image,''),CASE WHEN p.catalog_preview=1 THEN '/product-illustration/' || p.id || '.svg' ELSE '/icon.svg' END) AS image FROM order_items oi LEFT JOIN products p ON p.id=oi.product_id"
                for item in rows(db, "SELECT oi.order_id,oi.product_id,oi.name,oi.quantity,oi.unit_price,oi.unit,oi.requested_amount,oi.line_cents,oi.pickup_merchant_id,"+item_source+" WHERE oi.order_id IN ("+order_scope+") ORDER BY oi.rowid", args):
                    item_groups.setdefault(item.pop('order_id'), []).append(item)
                for event in rows(db, "SELECT order_id,action,at FROM events WHERE order_id IN ("+order_scope+") ORDER BY id", args):
                    event_groups.setdefault(event.pop('order_id'), []).append(event)
            stop_groups = {}
            if orders:
                for stop in rows(db, 'SELECT p.order_id,p.merchant_id,p.lat,p.lon,p.verified_driver_id IS NOT NULL AS collected,'
                                 'm.name,m.address FROM order_pickups p JOIN merchants m ON m.id=p.merchant_id '
                                 'WHERE p.order_id IN ('+order_scope+') ORDER BY p.position', args):
                    stop_groups.setdefault(stop.pop('order_id'),[]).append(stop)
            if user['role']=='driver':
                add_offer_pickups(db, (order for order in orders if order['status']=='offered'))
            for i, o in enumerate(orders):
                if user['role']=='driver' and o['status']=='offered':
                    orders[i]={key:o[key] for key in DRIVER_OFFER_FIELDS}
                    if o.get('pickup_label'):
                        orders[i]['pickup_label']=o['pickup_label']
                    continue
                if user['role']=='driver' and o['kind']=='products' and o['status']=='on_way':
                    o['can_return_to_store']=bool(cash_store_returns_enabled() and o['payment']=='cash' and not o['cash_collected'] and o['merchant_id']
                        and not o['shop_anywhere'] and not o['prescription_only'] and dispatch_point(o['pickup_lat'],o['pickup_lon'])
                        and db.execute('SELECT 1 FROM merchant_handoffs WHERE order_id=? AND verified_driver_id=?',(o['id'],o['driver_id'])).fetchone())
                if o['id'] in stop_groups:
                    o['pickup_stops']=stop_groups[o['id']]
                    if user['role']=='driver' and o['status'] in ('assigned','ready'):
                        next_stop=next((stop for stop in o['pickup_stops'] if not stop['collected']),None)
                        if next_stop:
                            o['merchant_name'],o['merchant_address']=next_stop['name'],next_stop['address']
                if user['role']=='driver' and o['status'] in ('assigned','ready'):
                    o['store_pickup_requires_qr']=bool(o.get('pickup_stops')) or db.execute(
                        'SELECT 1 FROM merchant_handoffs WHERE order_id=?',(o['id'],)).fetchone() is not None
                if user['role'] in ('customer','admin') and o['status'] in ('new','awaiting_driver'):
                    if o['payment_status']=='confirmed' and store_waits_for_preparation(db,o):
                        o['store_preparing']=True
                    item=pending_store_item(db,o['id'])
                    if item:
                        change={'item_id':item['item_id'],'name':item['name'],'revision':item['revision']}
                        if user['role']=='customer':
                            count=db.execute('SELECT COUNT(*) FROM order_items WHERE order_id=?',(o['id'],)).fetchone()[0]
                            change['remove_total_cents']=0 if count==1 else store_item_total(o,item,0)
                            change['last_item']=count==1
                            change['options']=[{'id':option['id'],'name':option['name'],'cents':option['cents'],
                                'total_cents':store_item_total(o,item,option['cents'])} for option in store_replacement(db,o,item)]
                        o['store_unavailable']=change
                o["has_pickup_photo"]=bool(o["has_pickup_photo"])
                o["has_delivery_photo"]=bool(o["has_delivery_photo"])
                o["has_return_photo"]=bool(o["has_return_photo"])
                if light_orders and o['driver_id'] and o['status'] in (*TRACKABLE_ORDER_STATUSES, 'delivered'):
                    o['lazy_driver_photo'] = True
                o["items"] = item_groups.get(o['id'], [])
                owner = user['role']=='admin' and user['staff_permissions'] is None
                if owner and o['kind']=='products' and not o['shop_anywhere'] and o['merchant_id']:
                    groups = {}
                    if o.get('pickup_stops'):
                        for item in o['items']:
                            groups.setdefault(item['pickup_merchant_id'], []).append(item)
                        # Never attribute the whole combined total to an empty stop.
                        o['shop_cents'] = {stop['merchant_id']:store_order_cents(o, lines) if lines else 0
                            for stop in o['pickup_stops'] for lines in [groups.get(stop['merchant_id'])]}
                    else:
                        o['shop_cents'] = {o['merchant_id']:store_order_cents(o, o['items'])}
                for item in o['items']:
                    item.pop('pickup_merchant_id', None)
                o["events"] = event_groups.get(o['id'], [])
                if user['role']!='admin':
                    o.pop('delivery_admin_id',None)
                    if user['role']=='customer' and o['status'] not in TRACKABLE_ORDER_STATUSES:
                        o['driver_lat']=o['driver_lon']=o['driver_location_at']=None
                        if o['status']!='delivered':
                            o['driver_name']=o['driver_phone']=o['driver_photo']=o['driver_vehicle']=None
                    o['has_proof']=bool(o['proof'])
                    o['has_prescription']=bool(o['has_prescription'])
                    o.pop('proof', None)
                    o.pop('reference', None)
                    if user['role']=='driver':
                        o.pop('pharmacy_reply', None)
                    for key in list(o):
                        if key.startswith('commission_'): o.pop(key)
                    if user['role']=='customer':
                        o.pop('driver_earning_cents',None);o.pop('driver_earning_paid',None)
            profile=db.execute('SELECT id,name,phone,photo,area,vehicle_type,available,break_until,lat,lon,location_at,gps_accuracy,identity_blocked_shift FROM drivers WHERE user_id=?',(user['id'],)).fetchone() if user['role']=='driver' else None
            wallets={str(d['id']):driver_wallet(db,d['id']) for d in db.execute('SELECT id FROM drivers')} if user['role']=='admin' and unlocked(self,db) else {}
            view={**feature_state(db,user),"draft_catalog":apply_customer_product_prices(db,preview_catalog(db)) if user['role']=='customer' and not compact_customer else [],"driver_profile":dict(profile) if profile else None,"wallet_unlocked":unlocked(self,db) if user['role']=='admin' else False,"driver_wallet":redact_wallet(driver_wallet(db,profile['id'])) if profile else None,"driver_wallets":wallets,"user":dict(user),"areas": AREAS,"area_fees":{x['area']:x['fee'] for x in db.execute('SELECT * FROM area_fees')} if user['role']!='driver' else {}, "categories": [] if user['role']=='admin' or compact_customer else (temporary_market.public_categories(db) if temporary_market.enabled(db) else rows(db,"SELECT * FROM categories WHERE active=1 ORDER BY sort_order,name")) if user['role']=='customer' else [], "merchants":[] if user['role']=='admin' or compact_customer else customer_merchants(db) if user['role']=='customer' else [], "products": [] if user['role']=='admin' or compact_customer else customer_products(db) if user['role']=='customer' else [], "services":rows(db,"SELECT * FROM services ORDER BY rowid") if user['role']!='driver' else [], "drivers": rows(db, "SELECT d.*,u.username,u.disabled,u.email FROM drivers d JOIN users u ON u.id=d.user_id ORDER BY d.id") if user['role']=='admin' else [], "orders": orders, "daily_stats": admin_daily_stats(db) if user["role"]=="admin" else None, "settings": {x["key"]: x["value"] for x in db.execute("SELECT * FROM settings WHERE key<>'quote_secret'")} if user['role']!='driver' else {}, "privacy_policy_url": (db.execute("SELECT value FROM settings WHERE key='privacy_policy_url'").fetchone() or [''])[0]}
            if user['role']=='customer':
                view['temporary_market_mode']=temporary_market.enabled(db)
                if not compact_customer and view['temporary_market_mode']:
                    view['draft_catalog']=temporary_market.catalogue(db)
                    view['products']=view['draft_catalog']
                    view['store_groups']=[]
            if profile:
                view['driver_announcements']=rows(db, """SELECT a.id,a.body,a.created_at,i.read_at
                    FROM driver_announcement_inbox i JOIN driver_announcements a ON a.id=i.announcement_id
                    WHERE i.driver_id=? ORDER BY a.id DESC LIMIT 100""",(profile['id'],))
            if compact_customer:
                self._pack_customer_catalog = params.get('catalog_format',[''])[0]=='rows'
                for key in ('products','draft_catalog','categories','merchants'):view.pop(key,None)
                view.update(customer_catalog_state(db,params.get('customer_catalog_revision',[''])[0],packed=self._pack_customer_catalog))
            if user['role']=='customer':
                view['services'] = [s for s in view['services'] if not s['key'].startswith('ride_')]
                if not compact_customer:
                    view['store_groups'] = store_groups(db, public=True)
                view['customer_account_revision'] = customer_account_revision(db, user['id'])
                view['banner_offers'] = published_banner_offers(db)
                view['discount_terms'] = customer_discount_terms(db,user['id'])
                reward = db.execute("SELECT reason FROM featured_rewards WHERE user_id=? AND kind='discount' AND used_order_id IS NULL ORDER BY id LIMIT 1",(user['id'],)).fetchone()
                view['featured_reason'] = reward['reason'] if reward else ''
            view['archived_products']=[]
            if user['role']=='admin':
                params=parse_qs(urlparse(self.path).query)
                catalog=admin_catalog_state(db,params.get('admin_catalog_revision',[''])[0],summary=params.get('admin_catalog',[''])[0]=='summary')
                for key in ('products','draft_catalog','categories','merchants','archived_products'): view.pop(key,None)
                view.update(catalog)
            if user['staff_permissions'] is not None: staff_state(view,json.loads(user['staff_permissions']))
            else: view['staff_permissions']=None
            tones = notification_tones(db)
            if user['role'] == 'admin':
                if user['staff_permissions'] is None:
                    view['notification_tones'] = tones
                    view['notification_repeats'] = notification_repeats(db)
                    view['custom_notification_tones'] = rows(db, 'SELECT id,name FROM notification_audio ORDER BY rowid DESC')
            else:
                view['notification_tone'] = tones[user['role']]
                view['notification_repeat'] = notification_repeats(db)[user['role']]
            if user['role'] in ('customer', 'driver'):
                view['app_terms_accepted'] = accepted_app_terms(db, user['id'])
            if user['role']=='admin' and user['staff_permissions'] is None: view['staff_members']=[dict(r) for r in db.execute("SELECT u.id,u.name,u.username,u.disabled,s.permissions FROM staff_members s JOIN users u ON u.id=s.user_id ORDER BY u.id DESC")]
            if user['role']=='admin' and user['staff_permissions'] is None:
                view['store_groups'] = store_groups(db)
                view['banner_editor'] = banner_settings(db)
                view['trip_proximity_alerts']=owner_trip_alerts(db)
                view['customers']=[dict(r) for r in db.execute("""SELECT u.id,u.name,u.phone,u.email,u.disabled,
                    COALESCE(u.shipping_discount_cents,0) AS shipping_discount_cents,
                    COALESCE(u.order_discount_cents,0) AS order_discount_cents,
                    COALESCE((SELECT amount_cents FROM featured_rewards fr WHERE fr.user_id=u.id AND fr.kind='customer_shipping' AND fr.used_order_id IS NULL ORDER BY fr.id LIMIT 1),0) AS next_shipping_discount_cents,
                    COALESCE((SELECT amount_cents FROM featured_rewards fr WHERE fr.user_id=u.id AND fr.kind='customer_order' AND fr.used_order_id IS NULL ORDER BY fr.id LIMIT 1),0) AS next_order_discount_cents,
                    u.shipping_discount_reason,u.order_discount_reason,
                    (SELECT reason FROM featured_rewards WHERE user_id=u.id AND kind='customer_shipping' AND used_order_id IS NULL ORDER BY id LIMIT 1) AS next_shipping_discount_reason,
                    (SELECT reason FROM featured_rewards WHERE user_id=u.id AND kind='customer_order' AND used_order_id IS NULL ORDER BY id LIMIT 1) AS next_order_discount_reason,
                    COUNT(o.id) AS total_orders,
                    SUM(CASE WHEN o.status='delivered' THEN 1 ELSE 0 END) AS completed_orders,
                    COALESCE(u.customer_tier_last_reward_orders,0) AS customer_tier_last_reward_orders
                    FROM users u LEFT JOIN orders o ON o.user_id=u.id WHERE u.role='customer'
                    GROUP BY u.id ORDER BY u.id DESC""")]
            else: view['customers']=[]
            # Never hold the snapshot lock while serializing or sending to a slow client.
            db.commit()
            self.respond(view)

    def import_product_file(self, db, user, data):
        action = data.get('action')
        if action not in ('preview', 'confirm'):
            raise ValueError('إجراء الاستيراد غير معروف')

        def select_shop():
            if user['role'] == 'merchant':
                if 'merchant_id' in data:
                    raise ValueError('استيراد المنتجات متاح لمتجرك فقط')
                return merchant_shop(db, user['id'])
            return db.execute('SELECT id,name,category FROM merchants WHERE id=? AND active=1 AND deleted=0',
                              (int(data.get('merchant_id') or 0),)).fetchone()

        shop = select_shop()
        if not shop:
            raise ValueError('اختر محلًا نشطًا للاستيراد')
        sections_only = data.get('sections_only') is True
        if sections_only and (user['role'] != 'admin' or user['staff_permissions'] is not None):
            return self.respond({'error':'تحديث الأقسام للمسؤول الرئيسي فقط'},403)
        products = parse_catalog_file(data.get('filename'), data.get('file'), sections_only=sections_only)
        if action == 'confirm':
            db.execute('BEGIN IMMEDIATE')
            current = select_shop()
            if not current or (current['id'], current['category']) != (shop['id'], shop['category']):
                raise ValueError('بيانات المحل تغيّرت. راجع الملف وأعد المحاولة')
        category = shop['category']
        if category in HEALTH_CATEGORIES:
            raise ValueError(HEALTH_DISABLED_MESSAGE)
        if not db.execute('SELECT 1 FROM categories WHERE name=? AND active=1 AND deleted=0', (category,)).fetchone():
            raise ValueError('قسم المتجر غير متاح حاليًا')

        existing = {}
        for row in db.execute('SELECT id,name,image,store_section FROM products WHERE merchant_id=? AND deleted=0',
                              (shop['id'],)):
            existing.setdefault(cell_text(row['name']).casefold(), []).append(row)
        if sections_only:
            updates = []
            for product in products:
                matches = existing.get(product['name'].casefold(), [])
                if len(matches) != 1:
                    raise ValueError('لازم يكون اسم المنتج موجود مرة واحدة في المحل: ' + product['name'])
                match = matches[0]
                product['previous_section'] = match['store_section']
                product['section_update'] = match['store_section'] != product['store_section']
                if product['section_update']:
                    updates.append((product['store_section'], match['id'], shop['id']))
            if action == 'confirm':
                db.executemany('UPDATE products SET store_section=? WHERE id=? AND merchant_id=? AND deleted=0', updates)
                db.commit()
            return self.respond({'shop':shop['name'], 'total':len(products), 'section_updates':len(updates),
                                 'sections_only':True, 'new':0, 'published':0, 'hidden':0, 'photo_updates':0,
                                 'skipped':len(products)-len(updates),
                                 'sample':products[:20] if action=='preview' else []})
        photo_updates = []
        for product in products:
            matches = existing.get(product['name'].casefold(), [])
            product['duplicate'] = bool(matches)
            product['active'] = product['stock'] >= (product['sale_step_grams'] / 1000 or 1)
            # A repeated import can repair a missing image, without changing existing
            # product prices, stock, activity, or images supplied by the merchant.
            if len(matches) == 1 and product.get('image'):
                match = matches[0]
                if not match['image'] or match['image'] == f"/product-illustration/{match['id']}.svg":
                    product['photo_update'] = True
                    photo_updates.append((product['image'], 'Carrefour Egypt', match['id'], shop['id']))

        new = [product for product in products if not product['duplicate']]
        published = sum(product['active'] for product in new)
        if action == 'confirm':
            db.executemany('''INSERT INTO products(name,category,price,stock,active,merchant_id,sale_step_grams,image,image_credit)
                VALUES(?,?,?,?,?,?,?,?,?)''', [(p['name'], category, p['price'], p['stock'], int(p['active']),
                                           shop['id'], p['sale_step_grams'], p.get('image', ''),
                                           'Carrefour Egypt' if p.get('image') else '') for p in new])
            db.executemany('UPDATE products SET image=?,image_credit=? WHERE id=? AND merchant_id=? AND deleted=0', photo_updates)
            db.commit()
        return self.respond({'shop': shop['name'], 'total': len(products), 'new': len(new),
                             'published': published, 'hidden': len(new) - published,
                             'photo_updates': len(photo_updates),
                             'skipped': len(products) - len(new) - len(photo_updates),
                             'sample': products[:20] if action == 'preview' else []})

    def replace_store_product_drafts(self, db, data):
        items = data.get('rows')
        if not isinstance(items, list) or not 1 <= len(items) <= 20000:
            raise ValueError('ارفع ملفًا فيه من 1 إلى 20000 اسم منتج')
        names = {}
        for row in items:
            name = cell_text(row.get('name')) if isinstance(row, dict) else ''
            if not 1 <= len(name) <= 160 or name.casefold() in names:
                raise ValueError('راجع أسماء المنتجات المكررة أو غير الصحيحة')
            names[name.casefold()] = name

        db.execute('BEGIN IMMEDIATE')
        shop = db.execute('SELECT id,name,category FROM merchants WHERE id=? AND active=1 AND deleted=0',
                          (int(data.get('merchant_id') or 0),)).fetchone()
        if not shop or shop['name'] != data.get('confirm_shop'):
            raise ValueError('راجع اسم المحل قبل استبدال المسودات')
        if shop['category'] in HEALTH_CATEGORIES:
            raise ValueError(HEALTH_DISABLED_MESSAGE)
        revision = db.execute('SELECT revision FROM admin_catalog_revision WHERE id=1').fetchone()['revision']
        if revision != data.get('catalog_revision'):
            raise ValueError('المنتجات اتغيّرت. حدّث البيانات وأعد معاينة الملف')
        existing = rows(db, '''SELECT id,name,image,price,stock,active,price_pending,catalog_preview,
            id IN (SELECT product_id FROM order_items WHERE product_id IS NOT NULL) AS ordered
            FROM products WHERE merchant_id=? AND NOT deleted''', (shop['id'],))
        drafts = [p for p in existing if p['price_pending'] and not (
            p['price'] or p['stock'] or p['active'] or p['catalog_preview'] or p['ordered'] or p['image'])]
        if not drafts or len(drafts) != data.get('draft_count'):
            raise ValueError('عدد المسودات اتغيّر. راجع بيانات المحل وأعد معاينة الملف')
        draft_ids = {p['id'] for p in drafts}
        retained = {cell_text(p['name']).casefold() for p in existing if p['id'] not in draft_ids}
        photos = {}
        for product in db.execute("SELECT name,image FROM products WHERE NOT deleted AND image LIKE '/product-photo-%.jpg'"):
            key = cell_text(product['name']).casefold()
            if key in names:
                photos.setdefault(key, set()).add(product['image'])

        db.executemany('UPDATE products SET deleted=1 WHERE id=?', ((p['id'],) for p in drafts))
        created = photo_count = 0
        for key, name in names.items():
            if key in retained:
                continue
            matches = photos.get(key, ())
            image = next(iter(matches)) if len(matches) == 1 else ''
            pid = db.execute('''INSERT INTO products(name,category,price,stock,active,merchant_id,price_pending,image)
                VALUES (?,?,0,0,0,?,1,?)''', (name,shop['category'],shop['id'],image)).lastrowid
            if image:
                photo_count += 1
            else:
                db.execute('UPDATE products SET image=? WHERE id=?', (f'/product-illustration/{pid}.svg',pid))
            created += 1
        db.commit()
        return self.respond({'created':created,'archived':len(drafts),'photos':photo_count,
                             'illustrations':created-photo_count,'retained':len(names)-created})

    def import_store_product_photos(self, db, data):
        items = data.get('rows')
        if not isinstance(items, list) or not 1 <= len(items) <= 5000:
            raise ValueError('ارفع حتى 5000 صورة في الدفعة')
        merchant_id = int(data.get('merchant_id') or 0)
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM merchants WHERE id=? AND NOT deleted', (merchant_id,)).fetchone():
            raise ValueError('المحل غير موجود')
        products = {}
        for row in db.execute('SELECT id,name,image FROM products WHERE merchant_id=? AND NOT deleted', (merchant_id,)):
            products.setdefault(row['name'], []).append(row)
        pending = []
        seen = set()
        skipped = 0
        for item in items:
            if not isinstance(item, dict):
                raise ValueError('صف الصورة غير صحيح')
            name, image = item.get('name'), item.get('image')
            credit = cell_text(item.get('credit'))
            if not isinstance(name, str) or name in seen or not isinstance(image, str):
                raise ValueError('راجع أسماء المنتجات وروابط الصور')
            seen.add(name)
            external = re.fullmatch(r'https://openfoodfacts-images[.]s3[.]eu-west-3[.]amazonaws[.]com/data/[0-9]{3}/[0-9]{3}/[0-9]{3}/[0-9]{4,5}/[0-9]+[.]400[.]jpg', image)
            uploaded = image.startswith('data:image/jpeg;base64,')
            if uploaded:
                raw_image = banner_jpeg(image)
                valid_photo = 1 <= len(credit) <= 120
            elif external:
                valid_photo = 1 <= len(credit) <= 120
            else:
                valid_photo = catalog_photo_bytes(image) is not None
            if not valid_photo:
                raise ValueError('رابط الصورة أو حقوقها غير صالحة: ' + name)
            matches = products.get(name, ())
            if len(matches) != 1:
                raise ValueError('اسم الصنف غير موجود أو مكرر في المحل: ' + name)
            product = matches[0]
            if product['image'] and product['image'] != f"/product-illustration/{product['id']}.svg":
                skipped += 1
            else:
                if uploaded:
                    image = store_banner_image(db, raw_image)
                pending.append((image, credit if external or uploaded else '', product['id']))
        db.executemany('UPDATE products SET image=?,image_credit=? WHERE id=?', pending)
        db.commit()
        return self.respond({'updated': len(pending), 'skipped': skipped})

    def do_POST(self):
        try:
            path = urlparse(self.path).path
            data = self.body()
            with self.request_db(path) as db:
                actor=self.user(db)
                if path.startswith('/api/store/') and temporary_market.enabled(db):
                    return self.respond({'error':'تطبيق المتجر متوقف مؤقتًا لحين التعاقد مع المحلات؛ بياناته محفوظة.'},503)
                if actor and actor['staff_permissions'] is not None:
                    readable=path=='/api/admin/activity' and staff_access(actor,'admin-activity') or path=='/api/admin/chat/archive' and (staff_access(actor,'admin-orders') or staff_access(actor,'admin-driver-list'))
                    if not readable and path not in ('/api/logout','/api/change-password','/api/login','/api/admin/login'):
                        return self.respond({'error':'حساب الفريق للعرض فقط؛ هذا الإجراء يحتاج المسؤول الرئيسي'},403)
                if actor and actor['role']=='merchant' and path not in (
                    '/api/logout','/api/change-password','/api/login','/api/app-terms/accept','/api/store/subscribe','/api/store/push-key','/api/store/ready','/api/store/products','/api/store/profile','/api/store/unavailable','/api/store/prescription-reply','/api/store/offers','/api/store/discounts','/api/products/import-file'
                ):
                    return self.respond({'error':'خاص بحسابات ولعة الأخرى'},403)
                if wallet_post(self,db,path,data,actor,now,driver_wallet,release_wallet_offers): return
                if feature_post(self, db, path, data, actor, create_user, AREAS, now): return
                if path == '/api/app-terms/accept':
                    if actor and actor['role']=='merchant':
                        if not merchant_shop(db,actor['id']):
                            return self.respond({'error':'حساب المتجر غير نشط'},403)
                        if data.get('accepted') is not True or data.get('terms_version')!=MERCHANT_TERMS_VERSION:
                            raise ValueError('راجع أحدث إصدار من شروط المتجر وحدد الموافقة')
                        record_app_terms(db,actor['id'],MERCHANT_TERMS_VERSION)
                        db.commit()
                        return self.respond({'ok':True})
                    if not actor or actor['role'] not in ('customer', 'driver'):
                        return self.respond({'error':'سجّل الدخول بحساب العميل أو الطيار أولًا'},403)
                    if data.get('terms_version') != APP_TERMS_VERSION:
                        raise ValueError('راجع الشروط والأحكام الحالية واضغط موافق')
                    record_app_terms(db, actor['id'], APP_TERMS_VERSION)
                    db.commit()
                    return self.respond({'ok':True})
                if path == '/api/register':
                    terms_version = submitted_app_terms_version(data)
                    if not terms_version:
                        raise ValueError('لازم توافق على الشروط والأحكام قبل إنشاء الحساب')
                    if data.get('challenge_id') or data.get('code'):
                        uid=complete_registration(db,data,create_user)
                        record_app_terms(db, uid, terms_version)
                        db.commit()
                        return self.respond({'ok':True,'id':uid})
                    if data.get('password') != data.get('confirm_password'):
                        raise ValueError('كلمتا المرور غير متطابقتين')
                    phone=registration_mobile(data.get('phone',''))
                    uid=create_user(db,str(data.get('name','')),phone,'customer',str(data.get('password','')))
                    set_recovery_answer(db,uid,data.get('recovery_answer'))
                    record_app_terms(db, uid, terms_version)
                    db.commit()
                    return self.respond({'ok':True,'id':uid})
                if path in ('/api/login','/api/admin/login'):
                    phone=str(data.get('phone','')).strip()[:64]
                    if path=='/api/login' and data.get('expected_role')=='customer':
                        phone=local_egyptian_mobile(phone) or phone
                    remote=self.client_address[0]
                    if not login_allowed(db,phone,remote): return self.respond({'error':'محاولات دخول كثيرة. حاول لاحقًا'},429)
                    u=authenticate(db,phone,data.get('password',''))
                    if not u:
                        record_failed_login(db,phone,remote)
                        db.commit()
                        return self.respond({'error':'بيانات الدخول غير صحيحة'},401)
                    if u['role'] == 'admin' and db.execute('SELECT 1 FROM staff_members WHERE user_id=?',(u['id'],)).fetchone():
                        return self.respond({'error':'لوحة التحكم متاحة للمسؤول الرئيسي فقط'},403)
                    if path == '/api/admin/login' and u['role'] != 'admin':
                        return self.respond({'error':'لوحة التحكم خاصة بالمسؤول فقط'},403)
                    expected_role=data.get('expected_role')
                    if expected_role is not None:
                        if expected_role not in ('customer','driver','admin','merchant'):
                            return self.respond({'error':'نوع التطبيق غير صحيح'},400)
                        if u['role'] != expected_role:
                            label={'customer':'عميل','driver':'طيار','admin':'مسؤول','merchant':'متجر'}[expected_role]
                            return self.respond({'error':'هذا التطبيق يحتاج حساب '+label+'؛ الحساب الذي أدخلته من نوع مختلف'},403)
                    if u['role']=='merchant':
                        if data.get('merchant_terms_accepted') is not True or data.get('terms_version')!=MERCHANT_TERMS_VERSION:
                            return self.respond({'error':'اقرأ شروط وأحكام المتجر وحدد مربع الموافقة قبل تسجيل الدخول'},403)
                        merchant=merchant_shop(db,u['id'])
                        if not merchant:
                            return self.respond({'error':'حساب المتجر غير نشط'},403)
                        first_merchant_terms_acceptance=not db.execute(
                            'SELECT 1 FROM app_terms_acceptances WHERE user_id=? AND version=?',
                            (u['id'],MERCHANT_TERMS_VERSION)).fetchone()
                        record_app_terms(db,u['id'],MERCHANT_TERMS_VERSION)
                        accepted_at=now()
                        db.execute('INSERT INTO merchant_terms_login_receipts(user_id,merchant_id,version,accepted_at) VALUES (?,?,?,?)',
                                   (u['id'],merchant['id'],MERCHANT_TERMS_VERSION,accepted_at))
                    if u['role'] in ('customer', 'driver') and not accepted_app_terms(db, u['id']):
                        terms_version = submitted_app_terms_version(data)
                        if not terms_version:
                            return self.respond({'error':'علّم على مربع «أنا موافق على الشروط والأحكام» لإكمال تسجيل الدخول'},403)
                        record_app_terms(db, u['id'], terms_version)
                    if u['role']=='admin':
                        security=u['security_hash'] if 'security_hash' in u.keys() else None
                        if not security:
                            return self.respond({'security_setup_required':True,'recovery_question':u['recovery_question'] if u['recovery_question'] else None})
                        supplied=str(data.get('security_key',''))[:128]
                        salt=u['security_salt'] or '0'*32
                        candidate=hashlib.scrypt(supplied.encode(),salt=bytes.fromhex(salt),n=2**14,r=8,p=1).hex()
                        if not supplied or not hmac.compare_digest(candidate,security):
                            record_failed_login(db,phone,remote)
                            db.commit()
                            return self.respond({'error':'رمز الأمان غير صحيح'},401)
                    db.execute('DELETE FROM login_attempts WHERE phone=? AND remote=?',(phone,remote))
                    token=secrets.token_urlsafe(32)
                    if u['role']=='admin':
                        local_now=datetime.now(CAIRO)
                        session_end=datetime.combine(local_now.date()+timedelta(days=1),datetime.min.time(),tzinfo=CAIRO)
                        expires=int(session_end.timestamp())
                    elif u['role']=='merchant':
                        store_cookie = expected_role=='merchant' and data.get('cookie_session') is True
                        if store_cookie and not merchant_shop(db,u['id']):
                            return self.respond({'error':'حساب المتجر غير نشط'},403)
                        expires=int(time.time())+(STORE_SESSION_SECONDS if store_cookie else 86400)
                    else:
                        expires=0  # Customer and driver sessions end only on explicit logout.
                    db.execute('INSERT INTO sessions VALUES (?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),u['id'],expires))
                    if u['role']=='admin' and path=='/api/admin/login' and data.get('cookie_session') is True:
                        self.set_session_cookie(ADMIN_COOKIE_NAME,token,expires-int(time.time()))
                        db.commit()
                        return self.respond({'cookie_session':True,'role':u['role']})
                    if u['role']=='merchant' and store_cookie:
                        previous_digest = self.session_digest()
                        if actor and actor['role']=='merchant' and previous_digest:
                            db.execute('DELETE FROM sessions WHERE token_hash=?',(previous_digest,))
                        self.set_session_cookie(STORE_COOKIE_NAME,token,STORE_SESSION_SECONDS)
                        db.commit()
                        archive_email=os.environ.get('WALLAHA_TERMS_ARCHIVE_EMAIL','').strip()
                        if first_merchant_terms_acceptance and archive_email and mail_ready():
                            try:
                                receipt=merchant_terms_email_body(merchant['name'],u['username'],accepted_at)
                                if not send_notice_email(
                                    archive_email,'موافقة تاجر على شروط ولعة: '+merchant['name'],receipt):
                                    logging.warning('Merchant terms consent was saved, but email archive delivery failed')
                            except (OSError,ValueError):
                                logging.exception('Unable to archive merchant terms receipt via email')
                        result={'cookie_session':True,'role':u['role']}
                        if data.get('remember_session') is True:
                            result['remember_token']=token
                        return self.respond(result)
                    return self.respond({'token':token,'role':u['role']})
                user=actor
                if not user: return self.respond({'error':'سجل الدخول أولًا'},401)
                if path=='/api/products/import-file':
                    if user['role'] not in ('admin', 'merchant'):
                        return self.respond({'error':'خاص بحساب المتجر أو المسؤول الرئيسي'},403)
                    return self.import_product_file(db, user, data)
                if path=='/api/admin/store-account':
                    if user['role']!='admin': return self.respond({'error':'خاص بالمسؤول الرئيسي'},403)
                    mid=int(data['merchant_id'])
                    db.execute('BEGIN IMMEDIATE')
                    shop=db.execute('SELECT name FROM merchants WHERE id=? AND deleted=0',(mid,)).fetchone()
                    if not shop: raise ValueError('المتجر غير موجود')
                    username=normalized_username(str(data.get('username','')))
                    password=str(data.get('password',''))
                    if len(password)<10 or len(password)>128: raise ValueError('كلمة المرور من 10 إلى 128 حرفًا')
                    existing=db.execute('SELECT a.user_id,u.username FROM merchant_accounts a JOIN users u ON u.id=a.user_id WHERE merchant_id=?',(mid,)).fetchone()
                    if existing:
                        if existing['username']!=username: raise ValueError('استخدم اسم الحساب الحالي: '+existing['username'])
                        salt=secrets.token_hex(16)
                        digest=hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=2**14,r=8,p=1).hex()
                        db.execute('UPDATE users SET salt=?,password_hash=? WHERE id=?',(salt,digest,existing['user_id']))
                        db.execute('DELETE FROM sessions WHERE user_id=?',(existing['user_id'],))
                    else:
                        create_store_account(db,mid,shop['name'],username,password)
                    db.commit()
                    return self.respond({'ok':True})
                if path=='/api/store/profile':
                    if user['role']!='merchant': return self.respond({'error':'خاص بحساب المتجر'},403)
                    image=data.get('image')
                    if not valid_image(image,800_000) or not image.startswith('data:image/jpeg;base64,'):
                        raise ValueError('اختر صورة صالحة للمحل')
                    db.execute('BEGIN IMMEDIATE')
                    shop=merchant_shop(db,user['id'])
                    if not shop: return self.respond({'error':'حساب المتجر غير نشط'},403)
                    db.execute('UPDATE merchants SET image=? WHERE id=?',(image,shop['id']))
                    db.commit()
                    return self.respond({'ok':True})
                if path in ('/api/store/offers','/api/store/discounts'):
                    if user['role']!='merchant': return self.respond({'error':'خاص بحساب المتجر'},403)
                    db.execute('BEGIN IMMEDIATE')
                    shop=merchant_shop(db,user['id'])
                    if not shop: return self.respond({'error':'حساب المتجر غير نشط'},403)
                    pid=data.get('product_id')
                    action=data.get('action')
                    if path.endswith('/discounts'):
                        return self.respond(save_store_discount(db,shop,data))
                    if action=='product-discount':
                        saved=save_store_discount(db,shop,data)
                        return self.respond({'product_discount_percent':saved['percent']})
                    if action!='create' and (type(pid) is not int or not 0<pid<2**63):
                        raise ValueError('اختر منتجًا من المحل')
                    if action=='remove':
                        stop_store_offer(db, shop['id'], pid)
                    elif action in ('save','create'):
                        title,detail=data.get('title'),data.get('detail','')
                        if not isinstance(title,str) or not 1<=len(title.strip())<=80:
                            raise ValueError('اكتب عنوانًا للعرض حتى ٨٠ حرفًا')
                        if not isinstance(detail,str) or len(detail.strip())>180:
                            raise ValueError('وصف العرض يجب ألا يزيد على ١٨٠ حرفًا')
                        if shop['category'] in HEALTH_CATEGORIES:
                            raise ValueError(HEALTH_DISABLED_MESSAGE)
                        image = store_banner_image(db,banner_jpeg(data['image'])) if 'image' in data else None
                        if action=='create':
                            price=Decimal(str(data.get('price','')))
                            stock=str(data.get('stock',''))
                            if not price.is_finite() or not 0<price<=10000000 or price!=price.quantize(Decimal('.01')) or not re.fullmatch(r'[1-9][0-9]{0,6}',stock):
                                raise ValueError('اكتب سعر العرض وعدد الباقات المتاحة')
                            if not image:
                                raise ValueError('اختار صورة للباقة')
                            if not db.execute('SELECT 1 FROM categories WHERE name=? AND active AND NOT deleted',(shop['category'],)).fetchone():
                                raise ValueError('قسم المتجر غير متاح حاليًا')
                            pid=db.execute('''INSERT INTO products(name,category,price,stock,active,merchant_id,image,offer_pack)
                                VALUES (?,?,?,?,1,?,?,1)''',(title.strip(),shop['category'],str(price),int(stock),shop['id'],image)).lastrowid
                        else:
                            product=db.execute("""SELECT p.category FROM products p JOIN categories c ON c.name=p.category
                                WHERE p.id=? AND p.merchant_id=? AND NOT p.deleted AND p.active AND p.stock>0
                                AND p.price>0 AND NOT p.price_pending AND NOT p.requires_prescription
                                AND c.active AND NOT c.deleted""",(pid,shop['id'])).fetchone()
                            if not product or product['category'] in HEALTH_CATEGORIES:
                                raise ValueError('اختر منتجًا معروضًا ومتوفرًا من نفس المحل')
                        published = db.execute('SELECT slot FROM merchant_offers WHERE product_id=? AND merchant_id=?',
                                               (pid,shop['id'])).fetchone()
                        slot=data.get('slot', published['slot'] if published else 0)
                        if type(slot) is not int or slot not in (0,1,2):
                            raise ValueError('اختر رقم البانر من القائمة')
                        publication_id=secrets.token_hex(16) if not published else ''
                        db.execute('''INSERT INTO merchant_offers(product_id,merchant_id,title,detail,updated_at,image,publication_id,slot)
                            VALUES(?,?,?,?,?,COALESCE(?,''),?,?) ON CONFLICT(product_id) DO UPDATE SET slot=excluded.slot,
                            merchant_id=excluded.merchant_id,title=excluded.title,updated_at=excluded.updated_at,
                            publication_id=COALESCE(NULLIF(excluded.publication_id,''),merchant_offers.publication_id),
                            detail=CASE WHEN merchant_offers.merchant_id=excluded.merchant_id AND ?
                                THEN merchant_offers.detail ELSE excluded.detail END,
                            image=CASE WHEN merchant_offers.merchant_id=excluded.merchant_id
                                THEN COALESCE(?,merchant_offers.image) ELSE excluded.image END''',
                            (pid,shop['id'],title.strip(),detail.strip(),now(),image,publication_id,slot,'detail' not in data,image))
                        if not published:
                            chat_notifications.enqueue_offer(db,pid,publication_id)
                    else:
                        raise ValueError('إجراء العرض غير معروف')
                    db.commit()
                    return self.respond({'ok':True})
                if path=='/api/store/products':
                    if user['role']!='merchant': return self.respond({'error':'خاص بحساب المتجر'},403)
                    db.execute('BEGIN IMMEDIATE')
                    shop=merchant_shop(db,user['id'])
                    if not shop: return self.respond({'error':'حساب المتجر غير نشط'},403)
                    pharmacy=shop['category'] in HEALTH_CATEGORIES
                    action=data.get('action')
                    if action in ('add','publish') and not db.execute(
                        'SELECT 1 FROM categories WHERE name=? AND active=1 AND deleted=0',(shop['category'],)
                    ).fetchone():
                        raise ValueError('قسم المتجر غير متاح حاليًا')
                    if action in ('add','edit'):
                        existing=None
                        if action=='edit':
                            existing=db.execute('SELECT * FROM products WHERE merchant_id=? AND id=? AND deleted=0',
                                                (shop['id'],int(data['id']))).fetchone()
                            if not existing:
                                return self.respond({'error':'المنتج غير موجود في متجرك'},404)
                        raw_name=data.get('name')
                        name=raw_name.strip() if isinstance(raw_name,str) else ''
                        price=Decimal(str(data.get('price','')))
                        stock=Decimal(str(data.get('stock','')))
                        if (not 1<=len(name)<=160 or not price.is_finite() or not 0<price<=10000000
                            or price!=price.quantize(Decimal('.01')) or not stock.is_finite() or not 0<=stock<=9999999):
                            raise ValueError('اكتب اسم المنتج وسعرًا صحيحًا وكمية صحيحة')
                        step=sale_step_grams(existing) if existing else None
                        if 'sale_step_grams' in data:
                            step=data['sale_step_grams']
                            if type(step) is not int or not 0<=step<=100000:
                                raise ValueError('اكتب زيادة الوزن بالجرام كرقم صحيح')
                            if step and existing and existing['offer_pack']:
                                raise ValueError('العرض الجاهز يُباع بالقطعة')
                        strips=data.get('strips_per_box',existing['strips_per_box'] if existing else 0)
                        if type(strips) is not int or not 0<=strips<=1000:
                            raise ValueError('اكتب عدد شرائط صحيح من ١ إلى ١٠٠٠')
                        if strips and (not pharmacy or (existing and existing['offer_pack'])):
                            raise ValueError('بيع الشرائط متاح لأصناف الصيدلية فقط')
                        if pharmacy:
                            if step:
                                raise ValueError('البيع بالوزن غير متاح للصيدليات')
                            step=0
                            if strips and price*100<strips:
                                raise ValueError('سعر الشريط لازم يكون قرش على الأقل')
                        minimum=data.get('min_weight_grams',existing['min_weight_grams'] if existing and step else 0)
                        if type(minimum) is not int or not 0<=minimum<=100000000 or (minimum and not step):
                            raise ValueError('اكتب الحد الأدنى بالجرام كعدد صحيح لمنتج يُباع بالوزن')
                        if minimum:
                            step=1
                        updated={**(dict(existing) if existing else {'category':shop['category']}),
                                 'name':name,'sale_step_grams':step}
                        weighted=sold_by_weight(updated)
                        if step and stock!=stock.quantize(Decimal('.001')):
                            raise ValueError('اكتب المخزون بالكيلو بدقة لحد جرام واحد')
                        if not weighted and stock!=stock.to_integral_value():
                            raise ValueError('اكتب عدد قطع صحيح')
                        if existing:
                            old_weighted=sold_by_weight(existing)
                            old_basis=weight_basis(existing) if old_weighted else 1
                            new_basis=weight_basis(updated) if weighted else 1
                            if (('sale_step_grams' in data or step is not None)
                                and (weighted!=old_weighted or old_basis!=new_basis)
                                and db.execute("""SELECT 1 FROM order_items i JOIN orders o ON o.id=i.order_id
                                    WHERE i.product_id=? AND o.status NOT IN ('delivered','cancelled','returning','returned')
                                    AND COALESCE(i.stock_quantity,i.quantity)>0 LIMIT 1""",(existing['id'],)).fetchone()):
                                raise ValueError('في طلبات جارية للمنتج. كمّلها قبل تغيير وحدة البيع')
                        section=section_text(data.get('store_section',existing['store_section'] if existing else ''))
                        image=data.get('image')
                        if 'image' in data and (not valid_image(image,800_000) or not image.startswith('data:image/jpeg;base64,')):
                            raise ValueError('اختر صورة صالحة للمنتج')
                        if existing:
                            db.execute("""UPDATE products SET name=?,price=?,stock=?,price_pending=0,
                                image=COALESCE(?,image),sale_step_grams=?,min_weight_grams=?,strips_per_box=?,store_section=? WHERE id=?""",
                                (name,str(price),str(stock),image,step,minimum,strips,section,existing['id']))
                        else:
                            db.execute("""INSERT INTO products(name,category,price,stock,active,merchant_id,image,sale_step_grams,min_weight_grams,strips_per_box,store_section)
                                VALUES (?,?,?,?,1,?,?,?,?,?,?)""",(name,shop['category'],str(price),str(stock),shop['id'],image or '',step,minimum,strips,section))
                    elif action in ('hide','publish','archive'):
                        product=db.execute('SELECT id,price,price_pending FROM products WHERE merchant_id=? AND id=? AND deleted=0',
                                           (shop['id'],int(data['id']))).fetchone()
                        if not product: return self.respond({'error':'المنتج غير موجود في متجرك'},404)
                        if action=='publish':
                            if product['price_pending'] or product['price']<=0: raise ValueError('اطلب من الإدارة تحديد سعر المنتج أولًا')
                            db.execute('UPDATE products SET active=1 WHERE id=?',(product['id'],))
                        else:
                            db.execute('UPDATE products SET active=0,catalog_preview=0,deleted=? WHERE id=?',
                                       (int(action=='archive'),product['id']))
                    else: raise ValueError('إجراء المنتج غير معروف')
                    db.commit()
                    return self.respond({'ok':True})
                if path in ('/api/store/unavailable','/api/order/store-item'):
                    reporting=path=='/api/store/unavailable'
                    if user['role']!=('merchant' if reporting else 'customer'):
                        return self.respond({'error':'غير مصرح'},403)
                    db.execute('BEGIN IMMEDIATE')
                    oid=int(data.get('id',0))
                    order=db.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
                    scope='merchant_id=(SELECT merchant_id FROM merchant_accounts WHERE user_id=?)' if reporting else 'user_id=?'
                    if not order or not db.execute('SELECT 1 FROM orders WHERE id=? AND '+scope,(oid,user['id'])).fetchone():
                        return self.respond({'error':'الطلب غير متاح'},404)
                    if db.execute('SELECT 1 FROM order_pickups WHERE order_id=?',(oid,)).fetchone():
                        raise ValueError('تواصل مع الإدارة لتعديل الطلب المجمع')
                    if (order['kind']!='products' or order['shop_anywhere'] or order['payment']!='cash'
                        or order['payment_status']!='confirmed' or order['medicine_review']
                        or (order['prescription_only'] and not order['quote_accepted'])
                        or order['status'] not in ('new','awaiting_driver') or order['driver_id']
                        or db.execute('SELECT 1 FROM merchant_handoffs WHERE order_id=?',(oid,)).fetchone()):
                        raise ValueError('التعديل متاح لطلبات الدفع عند الاستلام قبل التجهيز')
                    item_id=int(data.get('item_id',0))
                    if reporting:
                        if not merchant_shop(db,user['id']): return self.respond({'error':'حساب المتجر غير نشط'},403)
                        item=db.execute('SELECT name FROM order_items WHERE rowid=? AND order_id=?',(item_id,oid)).fetchone()
                        if not item: raise ValueError('الصنف غير موجود في الطلب')
                        pending=pending_store_item(db,oid)
                        if pending and pending['item_id']!=item_id:
                            raise ValueError('انتظر قرار العميل بخصوص الصنف الأول')
                        if not pending:
                            db.execute('INSERT INTO store_unavailable VALUES (?,?,?)',(oid,item_id,secrets.token_hex(16)))
                            log(db,oid,'صنف غير متوفر في المتجر: '+item['name'])
                    else:
                        item=pending_store_item(db,oid)
                        if not item or item['item_id']!=item_id or item['revision']!=data.get('revision'):
                            return self.respond({'error':'البلاغ اتحدّث. افتح الطلب مرة تانية.'},409)
                        product_id=int(data.get('product_id',0))
                        replacement=next(store_replacement(db,order,item,product_id),None) if product_id else None
                        if product_id and not replacement:
                            raise ValueError('البديل غير متوفر حاليًا')
                        last=db.execute('SELECT COUNT(*) FROM order_items WHERE order_id=?',(oid,)).fetchone()[0]==1
                        total=0 if last and not replacement else store_item_total(order,item,replacement['cents'] if replacement else 0)
                        if data.get('total_cents')!=total or (replacement and data.get('replacement_cents')!=replacement['cents']):
                            return self.respond({'error':'السعر اتغير. راجع الإجمالي الجديد.'},409)
                        adjust_product_stock(db,item['product_id'],
                                             item['stock_quantity'] if item['stock_quantity'] is not None else item['quantity'])
                        if replacement:
                            adjust_product_stock(db,product_id,-replacement['stock_quantity'])
                            db.execute('''UPDATE order_items SET product_id=?,name=?,quantity=?,unit_price=?,stock_quantity=?,line_cents=?
                                WHERE rowid=? AND order_id=?''',(product_id,replacement['name'],replacement['quantity'],
                                replacement['unit_price'],replacement['stock_quantity'],replacement['line_cents'],item_id,oid))
                        else:
                            db.execute('DELETE FROM order_items WHERE rowid=? AND order_id=?',(item_id,oid))
                        if last and not replacement:
                            db.execute("UPDATE orders SET status='cancelled',total=0,discount_cents=0 WHERE id=?",(oid,))
                            db.execute("UPDATE featured_rewards SET used_order_id=NULL WHERE used_order_id=? AND kind IN ('discount','customer_shipping','customer_order')",(oid,))
                            log(db,oid,'أُلغي الطلب بعد حذف آخر صنف')
                        else:
                            old_value=store_item_cents(order_item_amount(item))
                            delta=(replacement['cents'] if replacement else 0)-old_value
                            discount=min(order['discount_cents'],max(0,store_item_cents(order['total'])+order['discount_cents']+delta))
                            db.execute('UPDATE orders SET total=?,discount_cents=? WHERE id=?',(total/100,discount,oid))
                            log(db,oid,('استبدل العميل الصنف بـ '+replacement['name']) if replacement else ('حذف العميل الصنف: '+item['name']))
                        db.execute('DELETE FROM store_unavailable WHERE order_id=?',(oid,))
                    db.commit()
                    return self.respond({'ok':True})
                if path in ('/api/store/subscribe','/api/store/push-key'):
                    if user['role']!='merchant' or not merchant_shop(db,user['id']):
                        return self.respond({'error':'خاص بالمتجر'},403)
                    if path.endswith('push-key'):
                        return self.respond({'key':chat_notifications.public_key(db)})
                    enabled=data.get('enabled') is True
                    chat_notifications.subscribe(db,user,self.headers['Authorization'],data.get('subscription'),
                                                 chat_enabled=enabled,session_hash=self.session_digest())
                    db.commit()
                    return self.respond({'enabled':enabled})
                if path == '/api/store/prescription-reply':
                    if user['role'] != 'merchant':
                        return self.respond({'error':'خاص بحساب الصيدلية'},403)
                    db.execute('BEGIN IMMEDIATE')
                    shop = merchant_shop(db, user['id'])
                    oid = int(data['id'])
                    order = db.execute('''SELECT status, original_delivery_fee FROM orders
                        WHERE id=? AND merchant_id=? AND pharmacy_reply IS NOT NULL''', (oid, shop['id'])).fetchone() if shop and shop['category'] in HEALTH_CATEGORIES else None
                    if not order:
                        return self.respond({'error':'الروشتة غير متاحة لهذه الصيدلية'},404)
                    if order['status'] != 'medicine_review':
                        return self.respond({'error':'تم الرد على الروشتة أو إلغاؤها بالفعل'},409)
                    action = data.get('action')
                    note = data.get('note', '')
                    if not isinstance(note, str) or len(note.strip()) > 600:
                        raise ValueError('اكتب ردًا بحد أقصى ٦٠٠ حرف')
                    note = note.strip()
                    if action == 'unavailable':
                        if not note:
                            raise ValueError('اكتب الأصناف غير المتوفرة أو سبب تعذر تنفيذ الروشتة')
                        db.execute("UPDATE orders SET pharmacy_reply=?,medicine_review=0,status='cancelled' WHERE id=?", (note, oid))
                        log(db,oid,'تعذّر على الصيدلية تنفيذ الروشتة')
                    elif action == 'quote':
                        try:
                            products_amount = Decimal(str(data.get('products_amount', '')))
                        except InvalidOperation:
                            raise ValueError('اكتب قيمة الأصناف المتوفرة')
                        if not products_amount.is_finite() or not 0 < products_amount <= 100000 or products_amount != products_amount.quantize(Decimal('0.01')):
                            raise ValueError('اكتب قيمة الأصناف بحد أقصى منزلتين عشريتين')
                        delivery = Decimal(str(order['original_delivery_fee']))
                        db.execute("""UPDATE orders SET pharmacy_reply=?,medicine_review=0,status='quote_pending',
                            total=?,delivery_fee=? WHERE id=?""", (note, float(products_amount + delivery), float(delivery), oid))
                        log(db,oid,'أرسلت الصيدلية السعر للعميل للموافقة')
                    else:
                        raise ValueError('اختر نوع الرد على الروشتة')
                    chat_notifications.order_update(db,oid,'price' if action=='quote' else 'unavailable')
                    db.commit()
                    return self.respond({'ok':True})
                if path=='/api/store/ready':
                    if user['role']!='merchant': return self.respond({'error':'خاص بحساب المتجر'},403)
                    oid=int(data['id'])
                    db.execute('BEGIN IMMEDIATE')
                    order=db.execute('''SELECT o.*,h.secret,h.verified_driver_id,h.combined,h.merchant_id AS pickup_shop FROM orders o
                        JOIN merchant_order_pickups h ON h.order_id=o.id
                        JOIN merchant_accounts a ON a.merchant_id=h.merchant_id
                        JOIN merchants m ON m.id=a.merchant_id
                        WHERE o.id=? AND a.user_id=? AND m.active=1 AND m.deleted=0
                        AND o.kind='products' AND NOT o.shop_anywhere AND o.payment_status='confirmed' AND o.medicine_review=0
                        AND (NOT o.prescription_only OR o.quote_accepted)''',(oid,user['id'])).fetchone()
                    if not order: return self.respond({'error':'الطلب غير متاح لهذا المتجر'},404)
                    if pending_store_item(db,oid): raise ValueError('انتظر رد العميل على الصنف الناقص')
                    if not order['secret']:
                        if order['status'] not in ('new','awaiting_driver') or order['driver_id']:
                            raise ValueError('الطلب لم يعد في مرحلة التجهيز')
                        secret=secrets.token_hex(32)
                        if order['combined']:
                            db.execute('UPDATE order_pickups SET secret=? WHERE order_id=? AND merchant_id=?',
                                       (secret,oid,order['pickup_shop']))
                        else:
                            db.execute('INSERT INTO merchant_handoffs(order_id,secret) VALUES (?,?)',(oid,secret))
                        log(db,oid,'المتجر أكد تجهيز الطلب')
                        assign(db,oid)
                    db.commit()
                    return self.respond({'ok':True})
                if path == '/api/admin/store-groups':
                    if user['role'] != 'admin' or user['staff_permissions'] is not None:
                        return self.respond({'error':'إدارة مجموعات المحلات للمالك فقط'},403)
                    save_store_group(db, data)
                    db.commit()
                    return self.respond({'store_groups':store_groups(db)})
                if path in ('/api/admin/banner-offers','/api/admin/banner-image'):
                    if user['role'] != 'admin' or user['staff_permissions'] is not None:
                        return self.respond({'error':'إدارة العروض للمالك فقط'},403)
                    if path.endswith('/banner-image'):
                        return upload_banner_image(self, db, data)
                    if data.get('action') == 'remove':
                        return remove_banner_offer(self, db, data)
                    return publish_banner_offers(self, db, data)
                if path == '/api/order/call':
                    return self.respond({'error':'الاتصال داخل التطبيق غير متاح. استخدم رقم الهاتف أو الشات.'},410)
                if path == '/api/admin/team':
                    if user['role']!='admin' or user['staff_permissions'] is not None: return self.respond({'error':'إدارة الفريق للمسؤول الرئيسي فقط'},403)
                    action=str(data.get('action',''))
                    permissions=json.dumps(sorted(set(data.get('permissions',[])) & STAFF_SECTIONS),ensure_ascii=False)
                    if action=='create':
                        username=normalized_username(str(data.get('username','')))
                        if not json.loads(permissions): raise ValueError('اختر قسمًا واحدًا على الأقل')
                        uid=create_user(db,str(data.get('name','')), 'staff:'+username,'admin',str(data.get('password','')),username)
                        db.execute('INSERT INTO staff_members(user_id,permissions,created_by) VALUES (?,?,?)',(uid,permissions,user['id']))
                    elif action in ('update','disable','enable'):
                        uid=int(data.get('id',0))
                        if not db.execute('SELECT 1 FROM staff_members WHERE user_id=?',(uid,)).fetchone(): raise ValueError('عضو الفريق غير موجود')
                        if action=='update':
                            if not json.loads(permissions): raise ValueError('اختر قسمًا واحدًا على الأقل')
                            db.execute('UPDATE staff_members SET permissions=? WHERE user_id=?',(permissions,uid))
                        else: db.execute('UPDATE users SET disabled=? WHERE id=?',(int(action=='disable'),uid))
                        db.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
                    else: raise ValueError('إجراء غير معروف')
                    return self.respond({'ok':True})
                if user['role']=='driver' and path not in ('/api/logout','/api/support') and db.execute('SELECT 1 FROM drivers WHERE user_id=? AND identity_blocked_shift IS NOT NULL',(user['id'],)).fetchone():
                    return self.respond({'error':'حسابك موقوف بإنذار مراجعة الهوية. تواصل مع الإدارة لإعادة التفعيل.'},403)
                if path == '/api/admin/shift/review':
                    if user['role']!='admin': return self.respond({'error':'خاص بالمسؤول فقط'},403)
                    db.execute('BEGIN IMMEDIATE')
                    shift=db.execute('SELECT * FROM driver_shifts WHERE id=?',(int(data.get('id',0)),)).fetchone()
                    if not shift: raise ValueError('الشيفت غير موجود')
                    action=data.get('action')
                    if action=='delete_photo':
                        second=bool(data.get('second'))
                        if second:
                            if not shift['second_selfie']: raise ValueError('الصورة الثانية محذوفة بالفعل')
                            db.execute("UPDATE driver_shifts SET second_selfie=NULL,second_photo_at=NULL,second_review_status='deleted',second_reviewed_at=?,reviewed_by=? WHERE id=?",(now(),user['id'],shift['id']))
                        else:
                            if not shift['selfie']: raise ValueError('صورة بداية الشيفت محذوفة بالفعل')
                            db.execute("UPDATE driver_shifts SET selfie='',review_status='deleted',reviewed_at=?,reviewed_by=? WHERE id=?",(now(),user['id'],shift['id']))
                    elif action=='restore':
                        blocked=db.execute('SELECT identity_blocked_shift FROM drivers WHERE id=?',(shift['driver_id'],)).fetchone()['identity_blocked_shift']
                        if blocked!=shift['id']: raise ValueError('هذا الإنذار ليس سبب الإيقاف الحالي')
                        db.execute('UPDATE drivers SET identity_blocked_shift=NULL,available=0 WHERE id=?',(shift['driver_id'],))
                        db.execute('UPDATE driver_shifts SET restored_at=? WHERE id=?',(now(),shift['id']))
                    elif action in ('confirm','warn','confirm_second','warn_second') and (shift['review_status'] if action in ('confirm','warn') else shift['second_review_status'])=='pending' and (action in ('confirm','warn') or shift['second_selfie']):
                        if action in ('confirm','warn'):
                            db.execute('UPDATE driver_shifts SET review_status=?,reviewed_at=?,reviewed_by=? WHERE id=?',('confirmed' if action=='confirm' else 'warned',now(),user['id'],shift['id']))
                        else:
                            db.execute('UPDATE driver_shifts SET second_review_status=?,second_reviewed_at=?,reviewed_by=? WHERE id=?',('confirmed' if action=='confirm_second' else 'warned',now(),user['id'],shift['id']))
                        if action in ('warn','warn_second'):
                            db.execute('UPDATE drivers SET identity_blocked_shift=?,available=0 WHERE id=?',(shift['id'],shift['driver_id']))
                            db.execute('UPDATE driver_shifts SET ended_at=? WHERE driver_id=? AND ended_at IS NULL',(now(),shift['driver_id']))
                            for offered in db.execute("SELECT id FROM orders WHERE driver_id=? AND status='offered'",(shift['driver_id'],)).fetchall():
                                db.execute("UPDATE orders SET driver_id=NULL,status='awaiting_driver',offer_until=NULL WHERE id=?",(offered['id'],));assign(db,offered['id'])
                    else: raise ValueError('تمت مراجعة الصورة بالفعل أو الإجراء غير صحيح')
                    return self.respond({'ok':True})
                if path in ('/api/driver/shift/start','/api/driver/shift/extend','/api/driver/shift/end','/api/driver/shift/second'):
                    if user['role']!='driver': return self.respond({'error':'خاص بالطيار فقط'},403)
                    driver=db.execute('SELECT id FROM drivers WHERE user_id=?',(user['id'],)).fetchone()
                    if not driver: raise ValueError('حساب الطيار غير موجود')
                    did=driver['id']
                    db.execute('BEGIN IMMEDIATE')
                    expire_driver_shifts(db)
                    active,next_start,extension=shift_window(db,did)
                    if path.endswith('/extend'):
                        sid=data.get('shift_id')
                        if not extension or type(sid) is not int or sid!=extension['shift_id']:
                            raise ValueError('التمديد غير متاح لهذا الشيفت')
                        if data.get('hours',extension['hours'])!=extension['hours']:
                            raise ValueError('مدة التمديد غير متاحة')
                        db.execute('UPDATE driver_shifts SET extra_hours=?,ended_at=NULL,auto_ended=0 WHERE id=? AND driver_id=?',
                                   (extension['hours'],sid,did))
                        if not active:
                            db.execute('UPDATE drivers SET available=1 WHERE id=?',(did,))
                        return self.respond({'ok':True,'ends_at':extension['ends_at']})
                    if path.endswith('/start'):
                        if active: return self.respond({'ok':True,'shift_id':active['id']})
                        selfie=data.get('selfie','')
                        if not valid_image(selfie,1_500_000): raise ValueError('صورة وجه حديثة من الكاميرا مطلوبة لبدء الشيفت')
                        if next_start: raise ValueError('لسه في فترة الراحة. راجع ميعاد الشيفت الجديد في صفحة الشيفت')
                        hours=data.get('duration_hours',12)
                        if type(hours) is not int or hours not in (8,12): raise ValueError('اختار شيفت ٨ أو ١٢ ساعة')
                        sid=db.execute('INSERT INTO driver_shifts(driver_id,selfie,started_at,duration_hours) VALUES (?,?,?,?)',(did,selfie,now(),hours)).lastrowid
                        db.execute('UPDATE drivers SET available=1,break_until=0 WHERE id=?',(did,))
                        return self.respond({'ok':True,'shift_id':sid})
                    if path.endswith('/second'):
                        if not active: raise ValueError('ابدأ الشيفت أولًا')
                        elapsed=time.time()-datetime.fromisoformat(active['started_at']).timestamp()
                        if elapsed<21600: raise ValueError('الصورة الثانية متاحة بعد ٦ ساعات وقبل انتهاء الشيفت')
                        if active['has_second_selfie']: raise ValueError('الصورة الثانية مسجلة بالفعل')
                        selfie=data.get('selfie','')
                        if not valid_image(selfie,1_500_000): raise ValueError('التقط صورة وجه حديثة بالكاميرا')
                        db.execute('UPDATE driver_shifts SET second_selfie=?,second_photo_at=? WHERE id=?',(selfie,now(),active['id']))
                        return self.respond({'ok':True})
                    if db.execute("SELECT 1 FROM orders WHERE driver_id=? AND status IN ('assigned','quote_pending','ready','picked_up','on_way','returning')",(did,)).fetchone(): raise ValueError('أكمل الطلب الجاري قبل إنهاء الشيفت')
                    db.execute('UPDATE driver_shifts SET ended_at=? WHERE driver_id=? AND ended_at IS NULL',(now(),did))
                    db.execute('UPDATE drivers SET available=0,break_until=0 WHERE id=?',(did,))
                    for offer in db.execute("SELECT id FROM orders WHERE driver_id=? AND status='offered'",(did,)).fetchall():
                        assign(db,offer['id'])
                    return self.respond({'ok':True})
                if path == '/api/admin/shift/photo':
                    if user['role']!='admin': return self.respond({'error':'خاص بالمسؤول فقط'},403)
                    shift=db.execute('SELECT selfie,second_selfie FROM driver_shifts WHERE id=?',(int(data.get('id',0)),)).fetchone()
                    if not shift: raise ValueError('الشيفت غير موجود')
                    photo=shift['second_selfie'] if data.get('second') else shift['selfie']
                    if not photo: raise ValueError('لم تُلتقط الصورة الثانية بعد')
                    return self.respond({'photo':photo})
                if path == '/api/admin/featured':
                    if user['role']!='admin': return self.respond({'error':'خاص بالمسؤول فقط'},403)
                    uid=int(data.get('user_id',0))
                    person=db.execute("SELECT id,role FROM users WHERE id=? AND disabled=0 AND role IN ('customer','driver')",(uid,)).fetchone()
                    if not person: raise ValueError('الحساب غير موجود')
                    action=data.get('action')
                    if action=='mark':
                        featured=int(bool(data.get('featured')))
                        db.execute('UPDATE users SET featured=? WHERE id=?',(featured,uid))
                        if person['role']=='driver': db.execute('UPDATE drivers SET featured=? WHERE user_id=?',(featured,uid))
                    elif action in ('discount','bonus'):
                        if (action=='discount' and person['role']!='customer') or (action=='bonus' and person['role']!='driver'): raise ValueError('نوع المكافأة لا يناسب الحساب')
                        amount=Decimal(str(data.get('amount','')))
                        if not amount.is_finite() or not Decimal('0.01')<=amount<=Decimal('10000'): raise ValueError('اكتب مبلغًا من ٠٫٠١ إلى ١٠٠٠٠ جنيه')
                        cents=int((amount*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
                        db.execute('INSERT INTO featured_rewards(user_id,kind,amount_cents,reason,created_at) VALUES (?,?,?,?,?)',(uid,action,cents,discount_reason_input(data) if action=='discount' else '',now()))
                        if action=='bonus':
                            did=db.execute('SELECT id FROM drivers WHERE user_id=?',(uid,)).fetchone()['id']
                            db.execute('INSERT INTO wallet_adjustments(driver_id,admin_id,amount_cents,reason,at,kind) VALUES (?,?,?,?,?,?)',(did,user['id'],cents,'بونص الطيار المميز',now(),'bonus'))
                    else: raise ValueError('الإجراء غير صحيح')
                    return self.respond({'ok':True})
                if path == '/api/admin/customer':
                    if user['role']!='admin' or user['staff_permissions'] is not None:
                        return self.respond({'error':'إدارة حسابات العملاء للمسؤول الرئيسي فقط'},403)
                    uid=int(data.get('user_id',0))
                    action=data.get('action')
                    customer=db.execute("SELECT id FROM users WHERE id=? AND role='customer'",(uid,)).fetchone()
                    if not customer: raise ValueError('حساب العميل غير موجود')
                    if action in ('disable','enable'):
                        db.execute('UPDATE users SET disabled=? WHERE id=?',(int(action=='disable'),uid))
                        if action=='disable': db.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
                        db.commit(); return self.respond({'ok':True})
                    if action=='discount':
                        scope=str(data.get('scope',''))
                        frequency=str(data.get('frequency',''))
                        if scope not in ('shipping','order') or frequency not in ('recurring','once'): raise ValueError('اختر نوع الخصم وموعد تطبيقه')
                        amount=Decimal(str(data.get('amount','')))
                        maximum=Decimal('10000')
                        if not amount.is_finite() or not Decimal('0')<=amount<=maximum: raise ValueError('اكتب خصمًا من ٠ إلى ١٠٠٠٠ جنيه')
                        cents=int((amount*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
                        reason = discount_reason_input(data) if cents else ''
                        if frequency=='recurring':
                            column='shipping_discount_cents' if scope=='shipping' else 'order_discount_cents'
                            db.execute(f'UPDATE users SET {column}=?, {scope}_discount_reason=? WHERE id=?',(cents,reason,uid))
                        else:
                            kind='customer_shipping' if scope=='shipping' else 'customer_order'
                            if cents==0:
                                db.execute('DELETE FROM featured_rewards WHERE user_id=? AND kind=? AND used_order_id IS NULL',(uid,kind))
                                db.commit(); return self.respond({'ok':True})
                            pending=db.execute('SELECT id FROM featured_rewards WHERE user_id=? AND kind=? AND used_order_id IS NULL ORDER BY id LIMIT 1',(uid,kind)).fetchone()
                            if pending: db.execute('UPDATE featured_rewards SET amount_cents=?,reason=? WHERE id=?',(cents,reason,pending['id']))
                            else: db.execute('INSERT INTO featured_rewards(user_id,kind,amount_cents,reason,created_at) VALUES (?,?,?,?,?)',(uid,kind,cents,reason,now()))
                        db.commit(); return self.respond({'ok':True})
                    raise ValueError('الإجراء غير صحيح')
                if path == '/api/admin/notification-audio':
                    if user['role'] != 'admin' or user['staff_permissions'] is not None:
                        return self.respond({'error':'خاص بالمسؤول الرئيسي فقط'},403)
                    tone = upload_notification_audio(db, data)
                    db.commit()
                    return self.respond({'tone': tone})
                if path == '/api/admin/notification-tones':
                    if user['role'] != 'admin' or user['staff_permissions'] is not None:
                        return self.respond({'error':'خاص بالمسؤول الرئيسي فقط'},403)
                    # Older dashboard pages submit only customer and driver tones.
                    roles = [role for role in NOTIFICATION_TONE_DEFAULTS if role != 'merchant' or role in data]
                    if any(not valid_notification_tone(db, data.get(role)) for role in roles):
                        raise ValueError('اختر نغمة صالحة لكل تطبيق')
                    repeats = data.get('repeats', {})
                    if not isinstance(repeats, dict) or any(
                        role not in NOTIFICATION_REPEAT_DEFAULTS or not valid_notification_repeat(role, value)
                        for role, value in repeats.items()
                    ):
                        raise ValueError('اختار عدد تشغيل من ١ إلى ٢٠ وفاصل من ١ إلى ٦٠ ثانية. ٠ متاح للطيار للتكرار حتى انتهاء العرض.')
                    settings = [('notification_tone_' + role, data[role]) for role in roles]
                    settings += [('notification_repeat_' + role, json.dumps({
                        'count': value['count'], 'interval_seconds': value['interval_seconds']
                    })) for role, value in repeats.items()]
                    db.executemany('INSERT INTO settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                                   settings)
                    db.commit()
                    return self.respond({'ok': True})
                if path == '/api/admin/welcome-shipping':
                    if user['role']!='admin' or user['staff_permissions'] is not None:
                        return self.respond({'error':'خاص بالمسؤول الرئيسي فقط'},403)
                    count=data.get('orders')
                    percent=Decimal(str(data.get('percent','')))
                    if type(count) is not int or not 0<=count<=100000 or not percent.is_finite() or not 0<=percent<=100:
                        raise ValueError('اكتب عددًا صحيحًا من ٠ إلى ١٠٠٠٠٠ ونسبة من ٠ إلى ١٠٠٪')
                    db.executemany('INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)',
                                  [('welcome_shipping_percent',str(percent)),('welcome_shipping_orders',str(count))])
                    return self.respond({'ok':True})
                if path == '/api/admin/customer-tier':
                    if user['role']!='admin' or user['staff_permissions'] is not None:
                        return self.respond({'error':'إدارة خصم الولاء للمسؤول الرئيسي فقط'},403)
                    try:
                        threshold=int(data.get('threshold',0))
                        percent=Decimal(str(data.get('percent','0')))
                    except (TypeError,ValueError,InvalidOperation):
                        raise ValueError('اكتب عدد الطلبات والنسبة بشكل صحيح')
                    scope=str(data.get('scope','shipping'))
                    if threshold<0 or threshold>100000 or not percent.is_finite() or not Decimal('0')<=percent<=Decimal('100') or scope not in ('shipping','order'):
                        raise ValueError('الحد من ٠ إلى ١٠٠٠٠٠ طلب، والنسبة من ٠ إلى ١٠٠٪')
                    db.executemany('INSERT INTO settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',[
                        ('customer_tier_threshold',str(threshold)),('customer_tier_percent',str(percent)),('customer_tier_scope',scope),('customer_tier_reason',discount_reason_input(data))])
                    return self.respond({'ok':True})
                if path == '/api/admin/chat/archive':
                    if user['role']!='admin': return self.respond({'error':'خاص بالمسؤول فقط'},403)
                    oid=int(data.get('order_id',0))
                    if not db.execute('SELECT 1 FROM orders WHERE id=?',(oid,)).fetchone(): raise ValueError('الطلب غير موجود')
                    after=max(0,int(data.get('after_id',0)))
                    messages=rows(db,"SELECT m.id,m.body,m.at,m.driver_id,u.name AS sender_name,u.role AS sender_role FROM order_messages m JOIN users u ON u.id=m.sender_id WHERE m.order_id=? AND m.id>? ORDER BY m.id LIMIT 101",(oid,after))
                    more=len(messages)>100
                    messages=messages[:100]
                    return self.respond({'messages':messages,'next_id':messages[-1]['id'] if messages else after,'has_more':more})
                if path == '/api/chat/subscribe-android':
                    if user['role'] not in ('customer','driver'):
                        return self.respond({'error':'غير مصرح'},403)
                    chat_notifications.subscribe_android(db, user, self.session_digest(), data)
                    return self.respond({'ok':True})
                if path in ('/api/chat/push-key','/api/chat/subscribe'):
                    if user['role'] not in ('customer','driver'):return self.respond({'error':'غير مصرح'},403)
                    if path.endswith('push-key'):
                        return self.respond({'key':chat_notifications.public_key(db)})
                    enabled=chat_notifications.subscribe(db,user,self.headers['Authorization'],
                                                         data.get('subscription'),data.get('offers_enabled'),
                                                         True if data.get('chat_enabled') is True else None)
                    return self.respond({'ok':True,'offers_enabled':enabled})
                if path == '/api/order/chat':
                    oid=int(data['order_id'])
                    o=db.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
                    d=db.execute('SELECT user_id FROM drivers WHERE id=?',(o['driver_id'],)).fetchone() if o and o['driver_id'] else None
                    is_customer=bool(o and user['role']=='customer' and o['user_id']==user['id'])
                    is_driver=bool(d and user['role']=='driver' and d['user_id']==user['id'])
                    if is_customer and o['status'] in ('delivered','cancelled','returned'):
                        return self.respond({'error':'انتهى الطلب؛ سجل المحادثة محفوظ لدى إدارة ولعه'},403)
                    if not o or not d or not (is_customer or is_driver) or o['status'] not in ('assigned','ready','picked_up','on_way','returning','delivered','cancelled'):
                        return self.respond({'error':'الدردشة متاحة لصاحب الطلب والمندوب الذي قبله فقط'},403)
                    if data.get('driver_id') is not None and data['driver_id']!=o['driver_id']:
                        return self.respond({'error':'تغيّر الطيار المسؤول عن الطلب. افتح المحادثة الحالية.'},409)
                    mode=data.get('mode','list')
                    if mode not in ('list','send','read'): raise ValueError('إجراء دردشة غير معروف')
                    if mode=='read':
                        chat_notifications.mark_read(db,user['id'],oid,o['driver_id'],data['through'])
                        return self.respond(chat_notifications.unread(db,user['id'],oid,o['driver_id']))
                    if mode == 'list' and 'known_last_id' in data:
                        query = 'SELECT MAX(id) FROM order_messages WHERE order_id=?'
                        params = (oid,)
                        if is_driver:
                            query += ' AND driver_id=?'
                            params += (o['driver_id'],)
                        last_id = db.execute(query, params).fetchone()[0] or 0
                        if data['known_last_id'] == last_id:
                            return self.respond({'unchanged':True,**chat_notifications.unread(db,user['id'],oid,o['driver_id'])})
                    if mode=='send':
                        db.execute('BEGIN IMMEDIATE')
                        # Check assignment again under the write lock before recording a private message.
                        current=db.execute('SELECT driver_id,status FROM orders WHERE id=?',(oid,)).fetchone()
                        if current['driver_id']!=o['driver_id'] or current['status'] not in ('assigned','ready','picked_up','on_way','returning'):
                            raise ValueError('انتهى الطلب أو تغيّر المندوب؛ لا يمكن إرسال رسالة الآن')
                        body=str(data.get('body','')).strip()
                        request_id=str(data.get('request_id',''))
                        if not body or len(body)>1000: raise ValueError('الرسالة من حرف إلى 1000 حرف')
                        if not re.fullmatch(r'[a-zA-Z0-9_-]{10,100}',request_id): raise ValueError('معرف الرسالة غير صالح')
                        previous=db.execute('SELECT order_id,driver_id,body FROM order_messages WHERE sender_id=? AND request_id=?',(user['id'],request_id)).fetchone()
                        if previous:
                            if previous['order_id']!=oid or previous['driver_id']!=o['driver_id'] or previous['body']!=body: raise ValueError('معرف الرسالة مستخدم لرسالة أخرى')
                        else:
                            cutoff=datetime.fromtimestamp(time.time()-60,timezone.utc).isoformat(timespec='seconds')
                            if db.execute('SELECT COUNT(*) FROM order_messages WHERE sender_id=? AND at>=?',(user['id'],cutoff)).fetchone()[0]>=30:
                                return self.respond({'error':'رسائل كثيرة؛ انتظر قليلًا ثم أرسل'},429)
                            msg=db.execute('INSERT INTO order_messages(order_id,driver_id,sender_id,request_id,body,at) VALUES (?,?,?,?,?,?)',(oid,o['driver_id'],user['id'],request_id,body,now()))
                            chat_notifications.enqueue(db,msg.lastrowid,d['user_id'] if is_customer else o['user_id'])
                    messages=rows(db,"SELECT id,sender_id,body,at FROM (SELECT id,sender_id,body,at FROM order_messages WHERE order_id=? AND (driver_id=? OR ?=1) ORDER BY id DESC LIMIT 200) ORDER BY id",(oid,o['driver_id'],int(is_customer)))
                    return self.respond({'messages':messages,**chat_notifications.unread(db,user['id'],oid,o['driver_id']),'driver_id':o['driver_id'],'can_send':o['status'] in ('assigned','ready','picked_up','on_way','returning')})
                if path == '/api/delivery-quote':
                    if user['role']!='customer': return self.respond({'error':'غير مصرح'},403)
                    return self.respond(quote_delivery(db,user['id'],data))
                if path == '/api/logout':
                    db.execute('DELETE FROM wallet_unlocks WHERE session_hash=?',(self.session_digest(),))
                    db.execute('DELETE FROM sessions WHERE token_hash=?',(self.session_digest(),))
                    cookie_session = SESSION_COOKIES.get(self.headers.get('Authorization', '').removeprefix('Bearer '))
                    if cookie_session:
                        self.set_session_cookie(cookie_session[0],'',0)
                    elif user['role']=='merchant':
                        self.set_session_cookie(STORE_COOKIE_NAME,'',0)
                    db.commit()
                    return self.respond({'ok':True})
                if path == '/api/driver/photo':
                    if user['role']!='driver': return self.respond({'error':'خاص بالطيار فقط'},403)
                    photo=data.get('photo')
                    if not valid_image(photo,1_500_000): raise ValueError('تعذر حفظ الصورة بعد ضغطها؛ اختر صورة أخرى')
                    db.execute('UPDATE drivers SET photo=? WHERE user_id=?',(photo,user['id']))
                    return self.respond({'ok':True})
                if path == '/api/driver/reset-password':
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    driver=db.execute('SELECT user_id FROM drivers WHERE id=?',(int(data.get('driver_id',0)),)).fetchone()
                    if not driver: raise ValueError('الطيار غير موجود')
                    temporary=secrets.token_urlsafe(15)
                    salt=secrets.token_hex(16)
                    digest=hashlib.scrypt(temporary.encode(),salt=bytes.fromhex(salt),n=2**14,r=8,p=1).hex()
                    db.execute('UPDATE users SET salt=?,password_hash=? WHERE id=?',(salt,digest,driver['user_id']))
                    db.execute('DELETE FROM sessions WHERE user_id=?',(driver['user_id'],))
                    return self.respond({'ok':True,'temporary_password':temporary})
                if path == '/api/change-password':
                    current=str(data.get('current_password',''))
                    replacement=str(data.get('new_password',''))
                    if len(replacement)<10: raise ValueError('كلمة المرور الجديدة يجب أن تكون 10 أحرف على الأقل')
                    if not authenticate(db,user['phone'],current): return self.respond({'error':'كلمة المرور الحالية غير صحيحة'},403)
                    salt=secrets.token_hex(16)
                    digest=hashlib.scrypt(replacement.encode(),salt=bytes.fromhex(salt),n=2**14,r=8,p=1).hex()
                    db.execute('UPDATE users SET salt=?,password_hash=? WHERE id=?',(salt,digest,user['id']))
                    db.execute('DELETE FROM sessions WHERE user_id=? AND token_hash<>?',(user['id'],self.session_digest()))
                    return self.respond({'ok':True})
                if path == "/api/product":
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    name = str(data["name"]).strip()
                    category = str(data["category"]).strip()
                    price, stock = float(data["price"]), int(data["stock"])
                    draft=data.get('store_draft') is True
                    category_row=db.execute('SELECT active FROM categories WHERE name=? AND deleted=0',(category,)).fetchone()
                    if not name or not category_row or not (draft or category_row['active']) or not math.isfinite(price) or price < 0 or stock < 0: raise ValueError("بيانات المنتج أو القسم غير صحيحة")
                    merchant_id=int(data.get('merchant_id') or 0) or (None if draft else warehouse_for_category(db,category))
                    merchant=db.execute('SELECT active FROM merchants WHERE id=? AND category=? AND deleted=0',(merchant_id,category)).fetchone()
                    if not merchant or not (draft or merchant['active']): raise ValueError('حدد موقع المخزن مرة واحدة من قسم المحلات، أو اختر محلًا نشطًا من نفس القسم')
                    image=str(data.get('image',''))
                    if image and not valid_image(image,1_500_000): raise ValueError('صورة المنتج يجب أن تكون PNG أو JPEG أو WebP وحجمها صغير')
                    section=section_text(data.get('store_section',''))
                    db.execute("INSERT INTO products(name,category,price,stock,image,requires_prescription,merchant_id,active,store_section) VALUES (?,?,?,?,?,?,?,?,?)",
                               (name,category,price,stock,image,int(bool(data.get('requires_prescription')) and category=='أدوية'),merchant_id,int(not draft),section))
                elif path == '/api/product/delete':
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    cur=db.execute('UPDATE products SET active=0,catalog_preview=0 WHERE id=?',(int(data['id']),))
                    if not cur.rowcount: raise ValueError('المنتج غير موجود')
                elif path == '/api/products/archive-store':
                    if user['role']!='admin' or user['staff_permissions'] is not None:
                        return self.respond({'error':'حذف منتجات المحل للمسؤول الرئيسي فقط'},403)
                    merchant_id = int(data['merchant_id'])
                    expected_count = data.get('expected_count')
                    if type(expected_count) is not int or expected_count < 1:
                        raise ValueError('عدد منتجات المحل غير صالح')
                    db.execute('BEGIN IMMEDIATE')
                    merchant = db.execute('SELECT name FROM merchants WHERE id=? AND deleted=0', (merchant_id,)).fetchone()
                    if not merchant or merchant['name'] != data.get('confirm_name'):
                        raise ValueError('اسم المحل غير مطابق؛ حدّث الصفحة')
                    current_count = db.execute('SELECT COUNT(*) FROM products WHERE merchant_id=? AND deleted=0', (merchant_id,)).fetchone()[0]
                    if current_count != expected_count:
                        raise ValueError('عدد منتجات المحل اتغيّر. حدّث الصفحة وأعد المحاولة')
                    archived = db.execute('UPDATE products SET deleted=1,active=0,catalog_preview=0 WHERE merchant_id=? AND deleted=0',
                                          (merchant_id,)).rowcount
                    db.commit()
                    return self.respond({'ok':True,'merchant_id':merchant_id,'archived':archived})
                elif path in ('/api/product/archive','/api/product/restore'):
                    if user['role']!='admin' or user['staff_permissions'] is not None:
                        return self.respond({'error':'إدارة المنتجات للمسؤول الرئيسي فقط'},403)
                    product_id=int(data.get('id') or 0)
                    product=db.execute('SELECT id,name,category,deleted FROM products WHERE id=?',(product_id,)).fetchone()
                    if not product: raise ValueError('المنتج غير موجود')
                    if path.endswith('/archive'):
                        if product['deleted']: raise ValueError('المنتج محذوف بالفعل')
                        if data.get('confirm_name')!=product['name']: raise ValueError('اسم المنتج غير مطابق؛ حدّث الصفحة')
                        db.execute('UPDATE products SET deleted=1,active=0,catalog_preview=0 WHERE id=?',(product_id,))
                    else:
                        if not product['deleted']: raise ValueError('المنتج موجود بالفعل')
                        if not db.execute('SELECT 1 FROM categories WHERE name=? AND deleted=0',(product['category'],)).fetchone():
                            raise ValueError('استرجع قسم المنتج أولًا')
                        db.execute('UPDATE products SET deleted=0,active=0,catalog_preview=0 WHERE id=?',(product_id,))
                    return self.respond({'ok':True,'id':product_id})
                elif path == '/api/product/appearance':
                    if user['role']!='admin' or user['staff_permissions'] is not None:
                        return self.respond({'error':'تعديل الصور والأقسام للمسؤول الرئيسي فقط'},403)
                    product_id=int(data.get('id') or 0)
                    merchant_id=int(data.get('merchant_id') or 0)
                    section=section_text(data.get('store_section',''))
                    image=data.get('image')
                    if 'image' in data and not valid_image(image,800_000):
                        raise ValueError('اختر صورة PNG أو JPEG أو WebP صالحة')
                    db.execute('BEGIN IMMEDIATE')
                    old=db.execute('SELECT id FROM products WHERE id=? AND merchant_id=? AND deleted=0',
                                   (product_id,merchant_id)).fetchone()
                    if not old:
                        raise ValueError('المنتج غير موجود في المحل المحدد')
                    if 'image' in data:
                        db.execute("UPDATE products SET store_section=?, image=?, image_credit='' WHERE id=? AND merchant_id=?",
                                   (section,image,product_id,merchant_id))
                    else:
                        db.execute('UPDATE products SET store_section=? WHERE id=? AND merchant_id=?',
                                   (section,product_id,merchant_id))
                    db.commit()
                    return self.respond({'ok':True,'id':product_id,'store_section':section})
                elif path == '/api/product/update':
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    old=db.execute('SELECT category,sale_step_grams FROM products WHERE id=? AND deleted=0',(int(data['id']),)).fetchone()
                    if not old: raise ValueError('المنتج غير موجود')
                    price=float(data['price'])
                    stock=Decimal(str(data['stock'])) if sale_step_grams(old) else int(data['stock'])
                    if (not math.isfinite(price) or price<0 or not math.isfinite(stock) or stock<0
                        or sale_step_grams(old) and stock!=stock.quantize(Decimal('.001'))):
                        raise ValueError('السعر أو الكمية غير صحيحة')
                    merchant_id=int(data.get('merchant_id') or 0) or (warehouse_for_category(db,old['category']) if data.get('active') else None)
                    if data.get('active') and not db.execute('SELECT 1 FROM merchants WHERE id=? AND category=? AND active=1',(merchant_id,old['category'])).fetchone(): raise ValueError('حدد موقع المخزن مرة واحدة من قسم المحلات، أو اختر محلًا نشطًا من نفس القسم')
                    if data.get('active') and not db.execute('SELECT 1 FROM categories WHERE name=? AND active=1',(old['category'],)).fetchone(): raise ValueError('فعّل القسم أولًا')
                    cur=db.execute('UPDATE products SET price_pending=0,price=?,stock=?,active=?,requires_prescription=?,merchant_id=? WHERE id=?',(price,str(stock),1 if data.get('active') else 0,1 if data.get('requires_prescription') and old['category']=='أدوية' else 0,merchant_id or None,int(data['id'])))
                    if not cur.rowcount: raise ValueError('المنتج غير موجود')
                elif path == '/api/service':
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    key=str(data.get('key',''))
                    cur=db.execute('UPDATE services SET active=? WHERE key=?',(1 if data.get('active') else 0,key))
                    if not cur.rowcount: raise ValueError('خدمة غير معروفة')
                elif path == '/api/category/create':
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    name=str(data.get('name','')).strip()
                    if not 2<=len(name)<=50: raise ValueError('اسم القسم من 2 إلى 50 حرفًا')
                    existing=db.execute('SELECT deleted FROM categories WHERE name=?',(name,)).fetchone()
                    if existing and not existing['deleted']: raise ValueError('القسم موجود بالفعل')
                    db.execute('INSERT INTO categories(name,sort_order) VALUES (?,COALESCE((SELECT MAX(sort_order)+1 FROM categories),0)) ON CONFLICT(name) DO UPDATE SET deleted=0,active=1',(name,))
                elif path == '/api/merchant/create':
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    name=str(data.get('name','')).strip();category=str(data.get('category','')).strip()
                    area=str(data.get('area','')).strip();address=str(data.get('address','')).strip()
                    lat,lon=float(data['lat']),float(data['lon'])
                    image=str(data.get('image') or '').strip()
                    if image and (len(image)>800_000 or not re.fullmatch(r'data:image/jpeg;base64,[A-Za-z0-9+/]*={0,2}',image)):
                        raise ValueError('اختر صورة JPEG صالحة بحجم مناسب')
                    if not (2<=len(name)<=70 and 3<=len(address)<=200 and area in AREAS and -90<=lat<=90 and -180<=lon<=180): raise ValueError('بيانات المحل أو موقعه غير صحيحة')
                    if not db.execute('SELECT 1 FROM categories WHERE name=? AND active=1',(category,)).fetchone(): raise ValueError('قسم غير نشط')
                    username=str(data.get('store_username') or '').strip()
                    password=str(data.get('store_password') or '')
                    if username or password:
                        username=normalized_username(username)
                        if not 10<=len(password)<=128: raise ValueError('كلمة مرور المتجر من 10 إلى 128 حرفًا')
                    opens_at, closes_at = merchant_hours(data.get('opens_at', ''), data.get('closes_at', ''))
                    merchant_id=db.execute('INSERT INTO merchants(name,category,area,address,lat,lon,image,opens_at,closes_at) VALUES (?,?,?,?,?,?,?,?,?)',
                                           (name,category,area,address,lat,lon,image,opens_at,closes_at)).lastrowid
                    if username:
                        create_store_account(db,merchant_id,name,username,password)
                    db.commit()
                    return self.respond({'ok':True,'id':merchant_id,'store_username':username})
                elif path == '/api/warehouse/setup':
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    area=str(data.get('area','')).strip();address=str(data.get('address','')).strip()
                    lat,lon=float(data['lat']),float(data['lon'])
                    if area not in AREAS or not 3<=len(address)<=200 or not all(math.isfinite(x) for x in (lat,lon)) or not (29.70<=lat<=30.02 and 31.10<=lon<=31.50):
                        raise ValueError('حدد عنوان وموقع المخزن الحقيقي داخل منطقة الخدمة')
                    for key,value in [('warehouse_area',area),('warehouse_address',address),('warehouse_lat',str(lat)),('warehouse_lon',str(lon))]:
                        db.execute('INSERT INTO settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,value))
                    for category in db.execute("SELECT name FROM categories WHERE name<>'مطاعم'").fetchall():
                        name=category['name']
                        existing=db.execute("SELECT id FROM merchants WHERE name='مخزن ولعه' AND category=? ORDER BY id LIMIT 1",(name,)).fetchone()
                        if existing:
                            mid=existing['id']
                            db.execute('UPDATE merchants SET area=?,address=?,lat=?,lon=?,active=1 WHERE id=?',(area,address,lat,lon,mid))
                        else:
                            mid=warehouse_for_category(db,name)
                        db.execute('UPDATE products SET merchant_id=? WHERE category=? AND merchant_id IS NULL',(mid,name))
                    db.execute("UPDATE products SET active=1 WHERE catalog_preview=1 AND price_pending=0 AND price>0 AND stock>0 AND merchant_id IN (SELECT id FROM merchants WHERE active=1) AND category IN (SELECT name FROM categories WHERE active=1)")
                elif path == '/api/merchant/update':
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    merchant=db.execute('SELECT * FROM merchants WHERE id=? AND deleted=0',(int(data['id']),)).fetchone()
                    if not merchant: raise ValueError('المحل غير موجود')
                    active=int(bool(data.get('active',merchant['active'])))
                    name=str(data.get('name',merchant['name'])).strip()
                    category=str(data.get('category',merchant['category'])).strip()
                    area=str(data.get('area',merchant['area'])).strip()
                    address=str(data.get('address',merchant['address'])).strip()
                    lat=float(data.get('lat',merchant['lat']));lon=float(data.get('lon',merchant['lon']))
                    image=str(data.get('image',merchant['image']) or '').strip()
                    if image and (len(image)>800_000 or not re.fullmatch(r'data:image/jpeg;base64,[A-Za-z0-9+/]*={0,2}',image)):
                        raise ValueError('اختر صورة JPEG صالحة بحجم مناسب')
                    if not (2<=len(name)<=70 and 3<=len(address)<=200 and area in AREAS and -90<=lat<=90 and -180<=lon<=180): raise ValueError('بيانات المحل أو موقعه غير صحيحة')
                    if category!=merchant['category'] and not db.execute('SELECT 1 FROM categories WHERE name=? AND active=1',(category,)).fetchone(): raise ValueError('القسم الجديد غير نشط')
                    opens_at, closes_at = merchant_hours(data.get('opens_at', merchant['opens_at']), data.get('closes_at', merchant['closes_at']))
                    db.execute('UPDATE merchants SET active=?,name=?,category=?,area=?,address=?,lat=?,lon=?,image=?,opens_at=?,closes_at=? WHERE id=?',
                               (active,name,category,area,address,lat,lon,image,opens_at,closes_at,int(data['id'])))
                    if category!=merchant['category']:
                        db.execute('UPDATE products SET category=? WHERE merchant_id=? AND deleted=0',(category,int(data['id'])))
                elif path == '/api/merchant/delete':
                    if user['role']!='admin' or user['staff_permissions'] is not None: return self.respond({'error':'حذف المحلات للمسؤول الرئيسي فقط'},403)
                    mid=int(data.get('id',0)); db.execute('BEGIN IMMEDIATE')
                    merchant=db.execute('SELECT id,name,deleted FROM merchants WHERE id=?',(mid,)).fetchone()
                    if not merchant or merchant['deleted']: raise ValueError('المحل غير موجود أو تم حذفه بالفعل')
                    if data.get('confirm_name')!=merchant['name']: raise ValueError('اسم المحل غير مطابق للتأكيد')
                    product_count=db.execute('SELECT COUNT(*) AS n FROM products WHERE merchant_id=? AND deleted=0',(mid,)).fetchone()['n']
                    if data.get('expected_products')!=product_count: raise ValueError('عدد منتجات المحل اتغير؛ حدّث الصفحة وراجع العدد قبل الحذف')
                    db.execute('UPDATE products SET active=0 WHERE merchant_id=? AND deleted=0',(mid,))
                    db.execute('UPDATE merchants SET active=0,deleted=1 WHERE id=?',(mid,))
                    log(db,None,'حذف المسؤول محلًا وإخفاء منتجاته مع الاحتفاظ بالطلبات السابقة')
                    return self.respond({'ok':True,'deleted_merchant':mid,'hidden_products':product_count})
                elif path == '/api/category/delete':
                    if user['role']!='admin' or user['staff_permissions'] is not None:
                        return self.respond({'error':'حذف الأقسام للمسؤول الرئيسي فقط'},403)
                    name=str(data.get('name','')).strip()
                    if data.get('confirm_name')!=name or data.get('delete_products') is not True:
                        raise ValueError('أكد اسم القسم وحذف منتجاته أولًا')
                    db.execute('BEGIN IMMEDIATE')
                    category=db.execute('SELECT name FROM categories WHERE name=? AND deleted=0',(name,)).fetchone()
                    if not category: raise ValueError('القسم غير موجود أو تم حذفه بالفعل')
                    count=db.execute('SELECT COUNT(*) AS n FROM products WHERE category=? AND deleted=0',(name,)).fetchone()['n']
                    if data.get('expected_count')!=count:
                        raise ValueError('عدد منتجات القسم اتغير؛ حدّث الصفحة وراجع العدد قبل الحذف')
                    db.execute('UPDATE products SET deleted=1,active=0,catalog_preview=0 WHERE category=? AND deleted=0',(name,))
                    db.execute('UPDATE categories SET deleted=1,active=0 WHERE name=?',(name,))
                    db.execute('INSERT INTO category_deletion_log(category,product_count,admin_id,at) VALUES (?,?,?,?)',(name,count,user['id'],now()))
                    return self.respond({'ok':True,'deleted_category':name,'deleted_products':count})
                elif path == '/api/category/update':
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    name=str(data.get('name','')).strip()
                    category=db.execute('SELECT name FROM categories WHERE name=? AND deleted=0',(name,)).fetchone()
                    if not category: raise ValueError('القسم غير موجود')
                    if 'new_name' in data:
                        if user['staff_permissions'] is not None:
                            return self.respond({'error':'تعديل الأقسام للمسؤول الرئيسي فقط'},403)
                        new_name=str(data.get('new_name','')).strip()
                        if not 2<=len(new_name)<=50: raise ValueError('اسم القسم من 2 إلى 50 حرفًا')
                        if new_name!=name:
                            if db.execute('SELECT 1 FROM categories WHERE name=?',(new_name,)).fetchone():
                                raise ValueError('اسم القسم مستخدم بالفعل')
                            db.execute('UPDATE categories SET name=? WHERE name=? AND deleted=0',(new_name,name))
                            db.execute('UPDATE products SET category=? WHERE category=?',(new_name,name))
                            db.execute('UPDATE merchants SET category=? WHERE category=?',(new_name,name))
                            name=new_name
                    if 'active' in data:
                        active=bool(data.get('active'))
                        if not active and db.execute('SELECT 1 FROM products WHERE category=? AND active=1 LIMIT 1',(name,)).fetchone():
                            raise ValueError('أخفِ المنتجات الظاهرة في القسم أولًا')
                        db.execute('UPDATE categories SET active=? WHERE name=? AND deleted=0',(int(active),name))
                    return self.respond({'ok':True,'category':name})
                elif path == '/api/service/create':
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    name=str(data.get('name','')).strip()
                    if not 3<=len(name)<=60: raise ValueError('اسم الخدمة يجب أن يكون بين 3 و60 حرفًا')
                    db.execute('INSERT INTO services(key,name) VALUES (?,?)',('custom_'+secrets.token_hex(6),name))
                elif path == '/api/extra-pickup-fee':
                    if user['role'] != 'admin': return self.respond({'error':'غير مصرح'},403)
                    amount = Decimal(str(data['amount']).strip())
                    if not amount.is_finite() or not 0 <= amount <= 100000:
                        raise ValueError('اكتب مبلغًا من صفر إلى 100000 جنيه')
                    db.execute("INSERT OR REPLACE INTO settings VALUES ('extra_pickup_fee_cents',?)",
                               (str(store_item_cents(amount)),))
                elif path in ('/api/delivery-rate','/api/parcel-rate'):
                    is_parcel=path=='/api/parcel-rate'
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    if 'return_percent' in data:
                        rate=Decimal(str(data['return_percent']))
                        if not rate.is_finite() or not 0<=rate<=100: raise ValueError('نسبة المرتجع من صفر إلى 100')
                        db.execute("UPDATE settings SET value=? WHERE key='return_percent'",(str(rate),))
                    if is_parcel and any(not str(data.get(k,'')).strip() for k in ('base_km','base_fee','extra_rate')):
                        raise ValueError('أدخل المسافة وسعر البداية وسعر الكيلومتر الإضافي')
                    legacy=None if is_parcel else data.get('per_km_rate')
                    base_km=str(data.get('base_km','3')).strip() or '3'
                    base=str(data.get('base_fee','')).strip()
                    extra=str(data.get('extra_rate','')).strip()
                    if legacy is not None and 'base_fee' not in data:
                        legacy=str(legacy).strip()
                        if legacy:
                            old_rate=Decimal(legacy)
                            if not old_rate.is_finite() or old_rate<=0 or old_rate>10000: raise ValueError('سعر الكيلومتر يجب أن يكون أكبر من صفر وحتى 10000 جنيه')
                            base_km='3';base=str(old_rate*3);extra=str(old_rate)
                    threshold=Decimal(base_km)
                    if not threshold.is_finite() or threshold<=0 or threshold>10000: raise ValueError('المسافة الأساسية يجب أن تكون أكبر من صفر وحتى 10000 كم')
                    if bool(base)!=bool(extra): raise ValueError('أدخل السعر الأساسي وسعر الكيلومتر الإضافي معًا')
                    values=[]
                    for value,allow_zero in ((base,True),(extra,True)):
                        if not value:
                            values.append('')
                            continue
                        amount=Decimal(value)
                        if not amount.is_finite() or amount<0 or amount>100000: raise ValueError('السعر يجب أن يكون من صفر وحتى 100000 جنيه')
                        values.append(str(amount.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)))
                    keys=PARCEL_RATE_KEYS if is_parcel else STORE_RATE_KEYS
                    db.executemany("INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)",
                                   list(zip(keys,(format(threshold,'f'),*values))))
                    if not is_parcel:
                        db.execute("UPDATE settings SET value=? WHERE key='per_km_rate'",(values[1],))
                        seed_parcel_rate(db)
                elif path == '/api/ride-rates':
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    key=RIDE_RATE_KEYS.get(str(data.get('vehicle','')))
                    if not key: raise ValueError('المركبة غير معروفة')
                    base_km=str(data.get('base_km','3')).strip() or '3'
                    base=str(data.get('base','')).strip()
                    extra=str(data.get('extra','')).strip()
                    threshold=Decimal(base_km)
                    if not threshold.is_finite() or threshold<=0 or threshold>10000: raise ValueError('المسافة الأساسية يجب أن تكون أكبر من صفر وحتى 10000 كم')
                    if bool(base)!=bool(extra): raise ValueError('أدخل السعر الأساسي وزيادة الكيلومتر معًا')
                    values=[]
                    for value in (base,extra):
                        if not value:
                            values.append('')
                            continue
                        amount=Decimal(value)
                        if not amount.is_finite() or amount<0 or amount>100000: raise ValueError('السعر يجب أن يكون من صفر وحتى 100000 جنيه')
                        values.append(str(amount.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)))
                    db.execute('UPDATE settings SET value=? WHERE key=?',(str(threshold.normalize()),key+'_base_km'))
                    for suffix,value in zip(('_base','_extra'),values):
                        db.execute('UPDATE settings SET value=? WHERE key=?',(value,key+suffix))
                elif path == '/api/products/import-store-photos':
                    if user['role']!='admin' or user['staff_permissions'] is not None:
                        return self.respond({'error':'استيراد الصور للمسؤول الرئيسي فقط'},403)
                    return self.import_store_product_photos(db, data)
                elif path == '/api/products/replace-store-drafts':
                    if user['role']!='admin' or user['staff_permissions'] is not None:
                        return self.respond({'error':'استيراد المنتجات للمسؤول الرئيسي فقط'},403)
                    return self.replace_store_product_drafts(db, data)
                elif path == '/api/products/import-csv':
                    if user['role']!='admin' or user['staff_permissions'] is not None: return self.respond({'error':'استيراد المنتجات للمسؤول الرئيسي فقط'},403)
                    items=data.get('rows')
                    if not isinstance(items,list) or not items or len(items)>10000: raise ValueError('الملف يجب أن يحتوي من منتج واحد وحتى 10000 منتج')
                    category_scope=str(data.get('category') or '').strip()
                    if category_scope and not db.execute('SELECT 1 FROM categories WHERE name=?',(category_scope,)).fetchone(): raise ValueError('القسم المحدد غير موجود')
                    merchant=None
                    if 'merchant_id' in data:
                        mid=int(data['merchant_id'])
                        db.execute('BEGIN IMMEDIATE')
                        merchant=db.execute('SELECT id,category FROM merchants WHERE id=? AND deleted=0',(mid,)).fetchone()
                        if not merchant: raise ValueError('المحل المحدد غير موجود')
                    seen=set()
                    prepared=[]
                    new_products={}
                    for row in items:
                        if not isinstance(row,dict): raise ValueError('تنسيق صفوف الملف غير صحيح')
                        if merchant and row.get('id') is None:
                            name=str(row.get('name') or '').strip()
                            if not 1<=len(name)<=160 or row.get('category')!=merchant['category']:
                                raise ValueError('اسم المنتج مطلوب ويجب أن يكون من قسم المحل المحدد')
                            if name in new_products: raise ValueError('اسم منتج جديد مكرر في الملف: '+name)
                            price=Decimal(str(row.get('price','0')).strip())
                            raw_stock=str(row.get('stock','0')).strip()
                            if not price.is_finite() or not 0<=price<=10000000:
                                raise ValueError('سعر غير مسموح للمنتج '+name)
                            if not re.fullmatch(r'[0-9]{1,8}',raw_stock) or int(raw_stock)>10000000:
                                raise ValueError('كمية غير مسموح بها للمنتج '+name)
                            new_products[name]=(str(price.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)),int(raw_stock))
                            continue
                        try: product_id=int(row.get('id'))
                        except (TypeError,ValueError): raise ValueError('رقم منتج غير صحيح')
                        if product_id in seen: raise ValueError('يوجد رقم منتج مكرر في الملف: '+str(product_id))
                        seen.add(product_id)
                        old=db.execute('SELECT id,name,category,price,stock,active,merchant_id FROM products WHERE id=? AND deleted=0',(product_id,)).fetchone()
                        if not old: raise ValueError('المنتج رقم '+str(product_id)+' غير موجود؛ لم يتم تطبيق أي تعديل')
                        if merchant and old['merchant_id']!=merchant['id']: raise ValueError('المنتج رقم '+str(product_id)+' ليس من المحل المحدد')
                        if category_scope and old['category']!=category_scope: raise ValueError('المنتج رقم '+str(product_id)+' ليس من القسم المحدد')
                        if str(row.get('name','')).strip()!=old['name'] or str(row.get('category','')).strip()!=old['category']:
                            raise ValueError('اسم أو قسم المنتج رقم '+str(product_id)+' مختلف عن بيانات النظام')
                        price=None
                        if 'price' in row:
                            try: price=Decimal(str(row['price']).strip())
                            except (InvalidOperation,ValueError): raise ValueError('سعر غير صحيح للمنتج رقم '+str(product_id))
                            if not price.is_finite() or price<0 or price>Decimal('10000000'): raise ValueError('سعر غير مسموح للمنتج رقم '+str(product_id))
                        stock=None
                        if 'stock' in row:
                            try:
                                raw_stock=str(row['stock']).strip()
                                if not re.fullmatch(r'\d+',raw_stock): raise ValueError()
                                stock=int(raw_stock)
                            except (TypeError,ValueError): raise ValueError('كمية غير صحيحة للمنتج رقم '+str(product_id))
                            if stock>10000000: raise ValueError('كمية غير مسموح بها للمنتج رقم '+str(product_id))
                        active=row.get('active',None)
                        if active is not None and not isinstance(active,bool): raise ValueError('حالة النشر غير صحيحة للمنتج رقم '+str(product_id))
                        final_active=old['active'] if active is None else int(active)
                        final_stock=old['stock'] if stock is None else stock
                        if final_active and final_stock<=0: raise ValueError('المنتج رقم '+str(product_id)+' لا يمكن نشره بدون مخزون')
                        if final_active:
                            if not db.execute('SELECT 1 FROM merchants WHERE id=? AND category=? AND active=1',(old['merchant_id'],old['category'])).fetchone(): raise ValueError('المنتج رقم '+str(product_id)+' يحتاج محلًا نشطًا من نفس القسم قبل نشره')
                            if not db.execute('SELECT 1 FROM categories WHERE name=? AND active=1',(old['category'],)).fetchone(): raise ValueError('قسم المنتج رقم '+str(product_id)+' غير نشط')
                        prepared.append((product_id,price,stock,active))
                    for product_id,price,stock,active in prepared:
                        updates=[]; values=[]
                        if price is not None:
                            updates.extend(['price=?','price_pending=0']);values.append(str(price.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)))
                        if stock is not None: updates.append('stock=?');values.append(stock)
                        if active is not None: updates.append('active=?');values.append(int(active))
                        if updates: db.execute('UPDATE products SET '+','.join(updates)+' WHERE id=?',(*values,product_id))
                    result={'ok':True,'updated':len(prepared)}
                    if merchant:
                        names={r['name'] for r in db.execute('SELECT name FROM products WHERE merchant_id=? AND deleted=0',(merchant['id'],))}
                        created=0
                        for name,(price,stock) in new_products.items():
                            if name in names: continue
                            db.execute('INSERT INTO products(name,category,price,stock,active,merchant_id,price_pending) VALUES (?,?,?,?,0,?,?)',
                                       (name,merchant['category'],price,stock,merchant['id'],int(Decimal(price)==0)))
                            created+=1
                        result.update(created=created,already_imported=len(new_products)-created)
                    db.commit()
                    return self.respond(result)
                elif path == '/api/products/import-supermarket-new':
                    if user['role']!='admin' or user['staff_permissions'] is not None:
                        return self.respond({'error':'للمسؤول الرئيسي فقط'},403)
                    merchant_id=int(data.get('merchant_id') or 0)
                    merchant=db.execute("SELECT id FROM merchants WHERE id=? AND category='سوبر ماركت' AND active=1 AND deleted=0",(merchant_id,)).fetchone()
                    if not merchant: raise ValueError('اختر سوبر ماركت نشطًا أولاً')
                    import_rows=data.get('rows')
                    if not isinstance(import_rows,list) or not 1<=len(import_rows)<=200: raise ValueError('ارفع دفعات من 1 إلى 200 صنف')
                    db.execute("""CREATE TABLE IF NOT EXISTS supermarket_import_rows
                        (batch_key TEXT NOT NULL, source_row INTEGER NOT NULL,
                         product_id INTEGER NOT NULL, source_json TEXT NOT NULL,
                         PRIMARY KEY(batch_key,source_row))""")
                    batch_key=str(data.get('batch_key') or '').strip()
                    if not re.fullmatch(r'[a-f0-9]{64}',batch_key): raise ValueError('معرف الملف غير صحيح')
                    prepared=[];seen=set()
                    for row in import_rows:
                        if not isinstance(row,dict): raise ValueError('صف غير صحيح')
                        n=int(row.get('source_row') or 0)
                        if n<=0 or n in seen: raise ValueError('رقم صف مكرر أو غير صحيح')
                        seen.add(n)
                        original=row.get('original_columns')
                        if not isinstance(original,list) or len(original)!=20: raise ValueError('الأعمدة الأصلية يجب أن تكون 20')
                        name=str(original[1] or '').strip()
                        if not name or len(name)>160 or name.upper()=='NULL': raise ValueError('اسم غير صحيح في السطر '+str(n))
                        try: price=Decimal(str(original[9]))
                        except (InvalidOperation,ValueError,TypeError): raise ValueError('سعر غير صحيح في السطر '+str(n))
                        if not price.is_finite() or price<0 or price>10000000: raise ValueError('سعر غير مسموح في السطر '+str(n))
                        prepared.append((n,name,price,original))
                    created=0;skipped=0
                    for n,name,price,original in prepared:
                        if db.execute('SELECT 1 FROM supermarket_import_rows WHERE batch_key=? AND source_row=?',(batch_key,n)).fetchone():
                            skipped+=1;continue
                        cur=db.execute("""INSERT INTO products
                            (name,category,price,stock,active,merchant_id,price_pending,catalog_preview)
                            VALUES (?,'سوبر ماركت',?,100,?,?,?,1)""",
                            (name,str(price),int(price>0),merchant_id,int(price==0)))
                        db.execute('INSERT INTO supermarket_import_rows VALUES (?,?,?,?)',
                            (batch_key,n,cur.lastrowid,json.dumps(original,ensure_ascii=False,default=str)))
                        created+=1
                    return self.respond({'ok':True,'created':created,'already_imported':skipped})
                elif path == '/api/products/import-names':
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    merchant=db.execute("SELECT id FROM merchants WHERE id=? AND category='سوبر ماركت' AND active=1",(int(data.get('merchant_id') or 0),)).fetchone()
                    if not merchant: raise ValueError('اختر سوبر ماركت نشطًا')
                    names=list(dict.fromkeys(str(data.get('names','')).splitlines()))
                    names=[n.strip() for n in names if n.strip()]
                    if not names or len(names)>1000 or any(len(n)>160 for n in names): raise ValueError('أدخل حتى 1000 اسم، كل منتج في سطر وبحد أقصى 160 حرفًا')
                    count=0
                    for name in names:
                        if db.execute('SELECT 1 FROM products WHERE merchant_id=? AND name=?',(merchant['id'],name)).fetchone(): continue
                        db.execute("INSERT INTO products(name,category,price,stock,active,merchant_id,price_pending) VALUES (?,'سوبر ماركت',0,0,0,?,1)",(name,merchant['id']))
                        count+=1
                    return self.respond({'ok':True,'imported':count})
                elif path == '/api/maps-settings':
                    if user['role']!='admin' or user['staff_permissions'] is not None: return self.respond({'error':'ربط الخرائط للمسؤول الرئيسي فقط'},403)
                    key=str(data.get('browser_key','')).strip()
                    if not re.fullmatch(r'AIza[A-Za-z0-9_-]{35}',key): raise ValueError('أدخل مفتاح Maps JavaScript API الصحيح من حساب جوجل')
                    db.execute('INSERT INTO settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',('google_maps_browser_key',key))
                    return self.respond({'ok':True})
                elif path == '/api/admin/temporary-market':
                    if user['role']!='admin' or user['staff_permissions'] is not None:
                        return self.respond({'error':'الإعداد متاح لمالك ولعة فقط'},403)
                    if type(data.get('enabled')) is not bool:
                        raise ValueError('حدد تشغيل أو إيقاف النظام المؤقت')
                    db.execute("INSERT INTO settings(key,value) VALUES ('temporary_market_mode',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",('1' if data['enabled'] else '0',))
                    # Invalidate both the full catalogue and the live client delta feed.
                    db.execute("UPDATE admin_catalog_revision SET revision=lower(hex(randomblob(16))) WHERE id=1")
                    db.execute("UPDATE customer_live_state SET version=version+1,reload_version=version+1 WHERE id=1")
                    db.commit()
                    return self.respond({'ok':True,'enabled':data['enabled']})
                elif path == '/api/settings':
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    current=dict(db.execute('SELECT key,value FROM settings'))
                    fee=float(data.get('delivery_fee',current.get('delivery_fee','20')))
                    if not math.isfinite(fee) or fee<0: raise ValueError('رسوم التوصيل غير صحيحة')
                    policy_url=str(data.get('privacy_policy_url',current.get('privacy_policy_url',''))).strip()
                    if len(policy_url)>2048 or (policy_url and (not re.match(r'^https://',policy_url,re.I) or re.search(r'[\s<>"\']',policy_url))): raise ValueError('أدخل رابط سياسة خصوصية صحيح يبدأ بـ https://')
                    values=[('wallet',str(data.get('wallet',current.get('wallet',''))).strip()),('instapay',str(data.get('instapay',current.get('instapay',''))).strip()),('whatsapp',str(data.get('whatsapp',current.get('whatsapp',''))).strip()),('delivery_fee',str(fee)),('privacy_policy_url',policy_url)]
                    if any(len(v)>100 for k,v in values if k!='privacy_policy_url'): raise ValueError('رقم أو حساب التحويل طويل جدًا')
                    for k,v in values:
                        db.execute('INSERT INTO settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(k,v))
                elif path == '/api/commission-rate':
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    key=str(data.get('key',''))
                    if key not in ('products','delivery','custom',*RIDE_RATE_KEYS.values()): raise ValueError('نوع الخدمة غير معروف')
                    try: percent=Decimal(str(data.get('percent','')))
                    except InvalidOperation: raise ValueError('النسبة غير صحيحة')
                    if not percent.is_finite() or percent<0 or percent>100 or percent!=percent.quantize(Decimal('0.01')): raise ValueError('النسبة من صفر إلى 100 وبحد أقصى منزلتين عشريتين')
                    db.execute('UPDATE settings SET value=? WHERE key=?',(str(percent),'commission_'+key))
                elif path == '/api/area-fee':
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    area,fee=data['area'],float(data['fee'])
                    if area not in AREAS or fee<0: raise ValueError('المنطقة أو الرسوم غير صحيحة')
                    db.execute('UPDATE area_fees SET fee=? WHERE area=?',(fee,area))
                elif path == '/api/driver/earning':
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    if not unlocked(self,db): raise ValueError('افتح المحفظة بكلمة السر أولًا')
                    verify_owner(self,db,user,data.get('wallet_password'))
                    o=db.execute("SELECT * FROM orders WHERE id=? AND status='delivered' AND driver_id IS NOT NULL",(int(data['id']),)).fetchone()
                    if not o: raise ValueError('حدد مشوارًا تم تسليمه')
                    if o['driver_earning_paid']: raise ValueError('تم صرف المستحق بالفعل')
                    if data.get('paid') is True:
                        if o['driver_earning_cents']<=0: raise ValueError('حدد أجر المشوار أولًا')
                        db.execute('UPDATE orders SET driver_earning_paid=1 WHERE id=?',(o['id'],))
                        log(db,o['id'],'سجل المسؤول صرف مستحق الطيار')
                    else:
                        try: amount=Decimal(str(data.get('amount','')))
                        except InvalidOperation: raise ValueError('أجر غير صالح')
                        if not amount.is_finite() or amount<0 or amount>100000 or amount!=amount.quantize(Decimal('0.01')): raise ValueError('اكتب مبلغًا صحيحًا بحد أقصى منزلتين عشريتين')
                        if o['commission_percent'] or o['commission_cents']: raise ValueError('الأجر محسوب تلقائيًا من نسبة الخدمة')
                        db.execute('UPDATE orders SET driver_earning_cents=? WHERE id=?',(int(amount*100),o['id']))
                        log(db,o['id'],'حدد المسؤول أجر الطيار: '+str(amount)+' جنيه')
                elif path == '/api/driver/break':
                    if user['role']!='driver': return self.respond({'error':'خاص بالطيار فقط'},403)
                    minutes=data.get('minutes')
                    if type(minutes) is not int or minutes not in (0,15,30,45): raise ValueError('اختر 15 أو 30 أو 45 دقيقة؛ أقصى راحة 45 دقيقة')
                    driver=db.execute('SELECT id FROM drivers WHERE user_id=?',(user['id'],)).fetchone()
                    if not driver: raise ValueError('حساب الطيار غير موجود')
                    did=driver['id']
                    db.execute('UPDATE drivers SET break_until=? WHERE id=?',(int(time.time())+minutes*60 if minutes else 0,did))
                    if minutes:
                        for offer in db.execute("SELECT id FROM orders WHERE driver_id=? AND status='offered'",(did,)).fetchall():
                            db.execute('INSERT OR IGNORE INTO order_declines VALUES (?,?)',(offer['id'],did))
                            assign(db,offer['id'])
                    else: refresh_offers(db)
                elif path == '/api/driver/availability':
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    did=int(data['id'])
                    account=db.execute('SELECT u.disabled FROM users u JOIN drivers d ON d.user_id=u.id WHERE d.id=?',(did,)).fetchone()
                    if not account: raise ValueError('المندوب غير موجود')
                    if account['disabled']: raise ValueError('استرجع حساب الطيار أولًا')
                    cur=db.execute('UPDATE drivers SET available=? WHERE id=?',(1 if data.get('available') else 0,did))
                    if not cur.rowcount: raise ValueError('المندوب غير موجود')
                    if not data.get('available'):
                        for offer in db.execute("SELECT id FROM orders WHERE driver_id=? AND status='offered'",(did,)).fetchall():
                            db.execute('INSERT OR IGNORE INTO order_declines VALUES (?,?)',(offer['id'],did))
                            assign(db,offer['id'])
                elif path == '/api/order/reassign':
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    oid,did=int(data['id']),int(data['driver_id'])
                    db.execute('BEGIN IMMEDIATE')
                    o=db.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
                    d=db.execute('SELECT * FROM drivers WHERE id=?',(did,)).fetchone()
                    if d and d['identity_blocked_shift'] is not None: raise ValueError('الطيار موقوف بإنذار الهوية')
                    if db.execute('SELECT 1 FROM order_pickups WHERE order_id=? AND verified_driver_id IS NOT NULL',(oid,)).fetchone():
                        raise ValueError('بدأ الطيار استلام الطلب المجمع')
                    if not o or not d or (o['kind']=='ride' and d['vehicle_type']!=o['vehicle']) or o['area']!=d['area'] or not d['available'] or d['break_until']>int(time.time()) or o['payment_status']!='confirmed' or o['status'] not in ('assigned','awaiting_driver','ready') or (o['kind']!='products' and not o['quote_accepted']):
                        raise ValueError('تعذر إسناد الطلب لهذا المندوب')
                    if o['driver_id']!=did:
                        wallet_message=wallet_dispatch_message(db,d)
                        if wallet_message: raise ValueError(wallet_message)
                    if store_waits_for_preparation(db,o): raise ValueError('انتظر تجهيز الطلب من المتجر')
                    if not o['commission_locked']:
                        percent,share,net=order_commission_split(db,o,d['vehicle_type'])
                        db.execute('UPDATE orders SET commission_percent=?,commission_cents=?,driver_earning_cents=?,commission_locked=1 WHERE id=?',(percent,share,net,oid))
                    db.execute('UPDATE orders SET driver_id=?,status=? WHERE id=?',(did,'ready' if o['status']=='ready' else 'assigned',oid))
                    db.execute('DELETE FROM cancelled_trip_checks WHERE order_id=? AND driver_id=? AND seen IS NULL',(oid,did))
                    log(db,oid,'أعاد المسؤول إسناد الطلب إلى مندوب آخر')
                elif path == "/api/driver":
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    if data["area"] not in AREAS: raise ValueError("منطقة غير معروفة")
                    vehicle=str(data.get('vehicle_type','موتوسيكل'))
                    if vehicle not in ('موتوسيكل','عجلة','توك توك','سيارة','ميكروباص','سكوتر'): raise ValueError('نوع المركبة غير معروف')
                    if data.get('password') != data.get('confirm_password'): raise ValueError('كلمتا المرور غير متطابقتين')
                    if not data.get('username'): raise ValueError('اسم المستخدم مطلوب')
                    email=str(data.get('email','')).strip().lower()
                    if email and (len(email)>254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email)): raise ValueError('أدخل إيميل الطيار الصحيح')
                    if email and db.execute('SELECT 1 FROM users WHERE email=?',(email,)).fetchone(): raise ValueError('الإيميل مستخدم بحساب آخر')
                    uid=create_user(db,str(data['name']),str(data['phone']),'driver',str(data['password']),data.get('username'))
                    if email: db.execute('UPDATE users SET email=? WHERE id=?',(email,uid))
                    db.execute("INSERT INTO drivers(user_id,name,phone,area,vehicle_type) VALUES (?,?,?,?,?)", (uid,str(data["name"]).strip(), str(data["phone"]).strip(), data["area"],vehicle))
                elif path == "/api/order":
                    if user['role']!='customer': return self.respond({'error':'غير مصرح'},403)
                    request_id=str(data.get('client_request_id','')).strip()
                    if not request_id or len(request_id)>100: raise ValueError('معرف الطلب غير صالح')
                    if not db.in_transaction: db.execute('BEGIN IMMEDIATE')
                    previous=db.execute('SELECT id,order_number,status,total,payment_status,driver_id FROM orders WHERE user_id=? AND client_request_id=?',(user['id'],request_id)).fetchone()
                    if previous: return self.respond({'ok':True,'id':previous['id'],'order_number':previous['order_number'],'status':previous['status'],'total':previous['total'],'payment_status':previous['payment_status'],'driver_id':previous['driver_id'],'duplicate':True})
                    kind = data["kind"]
                    interim_order = kind=='products' and temporary_market.enabled(db)
                    check_service_kind(kind)
                    if kind not in ("products", "delivery", "ride", "custom"): raise ValueError("نوع خدمة غير معروف")
                    parcel={}
                    if kind=='delivery':
                        parcel={key:str(data.get(key,'')).strip() for key in ('shipment_type','shipment_other','sender_name','sender_phone','recipient_name','recipient_phone')}
                        if parcel['shipment_type'] not in ('ملابس','إلكترونيات وسماعات','كوزماتيكس','بيرفيوم','مواد غذائية وأطعمة','أخرى'): raise ValueError('اختر نوع الشحنة أولًا')
                        if parcel['shipment_type']=='أخرى' and not parcel['shipment_other']: raise ValueError('اكتب وصف نوع الشحنة')
                        if any(not parcel[key] or len(parcel[key])>120 for key in ('sender_name','recipient_name')): raise ValueError('اكتب اسم المرسل والمستلم')
                        try:
                            parcel['sender_phone']=normalize_contact_phone(parcel['sender_phone'],'المرسل')
                        except ValueError:
                            # Sender details default to the signed-in customer's verified account phone.
                            parcel['sender_phone']=normalize_contact_phone(user['phone'],'المرسل')
                        parcel['recipient_phone']=normalize_contact_phone(parcel['recipient_phone'],'المستلم')
                    service_key='products' if kind=='products' else 'delivery' if kind=='delivery' else RIDE_RATE_KEYS.get(data.get('vehicle'),'') if kind=='ride' else str(data.get('service_key',''))
                    if kind=='custom' and not service_key.startswith('custom_'): raise ValueError('الخدمة غير معروفة')
                    if not db.execute('SELECT 1 FROM services WHERE key=? AND active=1',(service_key,)).fetchone(): raise ValueError('الخدمة غير متاحة حاليًا')
                    if data["area"] not in AREAS: raise ValueError("اختر منطقة الخدمة")
                    payment = data["payment"]
                    if payment not in ("cash", "wallet"): raise ValueError("طريقة دفع غير معروفة")
                    proof = str(data.get("proof", ""))
                    if len(proof) > 2_500_000: raise ValueError("صورة الإثبات كبيرة")
                    customer,phone=user['name'],user['phone']
                    address=str(data.get('address','')).strip()
                    if not address: raise ValueError("العنوان مطلوب")
                    lat,lon=data.get('latitude'),data.get('longitude')
                    if lat is None and lon is None and data.get('address_mode')=='manual':
                        lat=lon=None
                    else:
                        if lat is None or lon is None: raise ValueError('حدد موقع العنوان على الخريطة')
                        lat,lon=float(lat),float(lon)
                        if not (-90<=lat<=90 and -180<=lon<=180): raise ValueError('إحداثيات العنوان غير صحيحة')
                    fee = float(db.execute('SELECT fee FROM area_fees WHERE area=?',(data['area'],)).fetchone()[0])
                    subtotal = 0
                    items = []
                    medicine_review = False
                    requires_prescription = False
                    prescription_only = data.get('prescription_only') is True
                    if (prescription_only and kind!='products') or (data.get('prescription') and not prescription_only):
                        raise ValueError('أرسل الروشتة بطلب مستقل إلى صيدلية محددة')
                    merchant=None
                    shops=combined_pickups(db,data)
                    pickup_ids={shop['id'] for shop in shops}
                    catalog_order = kind == "products" and data.get("catalog_order") is True
                    if interim_order:
                        if not catalog_order or data.get('merchant_id') or pickup_ids or data.get('prescription_only'):
                            raise ValueError('الطلبات حاليًا من مخزون ولعة المؤقت فقط')
                        if payment!='cash':
                            raise ValueError('الدفع حاليًا نقدًا بعد الموافقة على السعر')
                    if kind == "products":
                        merchant=db.execute('SELECT * FROM merchants WHERE id=? AND active=1 AND NOT deleted',(int(data.get('merchant_id') or 0),)).fetchone()
                        if not merchant and not catalog_order: raise ValueError('اختر محلًا أو صيدلية متاحة')
                        order_time = datetime.now(CAIRO)
                        require_open_merchant(merchant, order_time)
                        if prescription_only:
                            if (not merchant or merchant['category'] not in HEALTH_CATEGORIES or catalog_order
                                or data.get('shop_anywhere') or pickup_ids or data.get('items')):
                                raise ValueError('اختر صيدلية لطلب الروشتة دون منتجات')
                            if not db.execute('''SELECT 1 FROM merchant_accounts a JOIN users u ON u.id=a.user_id
                                JOIN categories c ON c.name=? AND c.active=1 AND NOT c.deleted
                                WHERE a.merchant_id=? AND u.role='merchant' AND NOT u.disabled''',
                                (merchant['category'], merchant['id'])).fetchone():
                                raise ValueError('الصيدلية غير متاحة لاستقبال الروشتات')
                            medicine_review = requires_prescription = True
                        elif merchant and merchant['category'] in HEALTH_CATEGORIES:
                            raise ValueError(HEALTH_DISABLED_MESSAGE)
                        shop_anywhere=catalog_order or bool(data.get('shop_anywhere'))
                        if shop_anywhere and not catalog_order and merchant['category']!='سوبر ماركت': raise ValueError('الشراء من أي متجر متاح للسوبر ماركت فقط')
                        product_discounts = merchant_product_discounts(db)
                        allowed_merchants = pickup_ids or ({merchant['id']} if merchant else set())
                        for it in data.get("items", []):
                            qty = float(it["quantity"])
                            requested_amount = it.get('spend_amount')
                            p = temporary_market.source_product(db, it["product_id"]) if interim_order else catalog_order_product(db, it["product_id"], 0.01 if requested_amount is not None else qty)[0] if catalog_order else db.execute("SELECT * FROM products WHERE id=? AND active=1", (it["product_id"],)).fetchone()
                            if interim_order and requested_amount is not None:
                                raise ValueError('حدد الوزن أو العدد؛ الشراء بمبلغ محدد غير متاح قبل التسعير')
                            if not p: raise ValueError('المنتج غير متاح')
                            if health_catalog_item(p): raise ValueError(HEALTH_DISABLED_MESSAGE)
                            if catalog_order and p['merchant_id']:
                                require_open_merchant(db.execute('SELECT name,opens_at,closes_at FROM merchants WHERE id=?',
                                                                 (p['merchant_id'],)).fetchone(), order_time)
                            p = dict(p)
                            p['price'] = 0 if interim_order else merchant_product_price(p,product_discounts)
                            if requested_amount is not None:
                                try: requested_amount = float(requested_amount)
                                except (TypeError,ValueError): raise ValueError('مبلغ المنتج غير صحيح')
                                if not math.isfinite(requested_amount) or requested_amount <= 0 or requested_amount > 10000000: raise ValueError('مبلغ المنتج غير صحيح')
                                if not supports_price_selected_weight(p) or not sold_by_weight(p): raise ValueError('اختيار المبلغ متاح فقط للمنتجات المباعة بالوزن')
                                unit_price = p["price"] / weight_basis(p)
                                if unit_price <= 0: raise ValueError('سعر الكيلو غير متاح')
                                qty = requested_amount / unit_price
                            else:
                                qty = order_quantity(p, qty)
                            if interim_order and (qty>100 or (sold_by_weight(p) and qty>20)):
                                raise ValueError('الكمية كبيرة؛ تواصل مع خدمة العملاء للطلبات الخاصة')
                            stock_qty = qty / weight_basis(p) if sold_by_weight(p) else qty
                            if any(existing['id'] == p['id'] for existing, _, _, _ in items): raise ValueError('منتج مكرر في السلة')
                            if not interim_order and ((not catalog_order and p['merchant_id'] not in allowed_merchants) or p["stock"] < stock_qty): raise ValueError("اختر منتجات من نفس المحل وبكمية متاحة")
                            unit_price=p['price']/weight_basis(p) if sold_by_weight(p) else p['price']
                            line_cents=order_line_cents(unit_price,qty) if sale_step_grams(p) else None
                            items.append((p, qty, requested_amount, line_cents))
                            medicine_review |= p['category']=='أدوية'
                            requires_prescription |= p['category']=='أدوية' or bool(p['requires_prescription'])
                            subtotal += line_cents/100 if line_cents is not None else requested_amount if requested_amount is not None else unit_price*qty
                        if shops and pickup_ids != {p['merchant_id'] for p, *_ in items}:
                            raise ValueError('كل محل في الطلب المجمع لازم يكون له منتجات في السلة')
                        if not items and not prescription_only: raise ValueError("السلة فارغة")
                        if 'expected_subtotal_cents' in data and data['expected_subtotal_cents']!=store_item_cents(subtotal):
                            return self.respond({'error':'سعر السلة اتغير. راجع الأسعار الحالية وأكد الطلب مرة تانية.'},409)
                    prescription=str(data.get('prescription',''))
                    if requires_prescription and not valid_image(prescription,2_500_000): raise ValueError('صورة الوصفة مطلوبة لهذا المنتج')
                    if prescription and not valid_image(prescription,2_500_000): raise ValueError('صورة الوصفة غير صالحة')
                    if payment=='wallet' and kind=='products' and not medicine_review and not valid_image(proof,2_500_000): raise ValueError('صورة إثبات التحويل مطلوبة')
                    if medicine_review and proof: raise ValueError('انتظر مراجعة طلب الأدوية قبل التحويل')
                    if kind == "ride" and data.get("vehicle") not in ("توك توك", "موتوسيكل", "سيارة", "ميكروباص", "عجلة", "سكوتر"): raise ValueError("اختر نوع المركبة")
                    if kind in ("ride", "delivery") and not data.get("pickup"): raise ValueError("اكتب مكان الاستلام")
                    if kind in ("ride", "delivery") and not data.get("destination"): raise ValueError("اكتب الوجهة")
                    pickup_lat,pickup_lon=None,None
                    if kind!='products':
                        if data.get('pickup_lat') is None or data.get('pickup_lon') is None: raise ValueError('حدد مكان الاستلام على الخريطة')
                        pickup_lat,pickup_lon=float(data['pickup_lat']),float(data['pickup_lon'])
                        if not (-90<=pickup_lat<=90 and -180<=pickup_lon<=180): raise ValueError('موقع الاستلام غير صحيح')
                    # Service prices require admin review; fee is shown only for catalog orders.
                    if kind != "products": fee = 0
                    km_quote=None
                    pricing_keys=PARCEL_RATE_KEYS if kind=='delivery' else STORE_RATE_KEYS
                    delivery_pricing=dict(db.execute("SELECT key,value FROM settings WHERE key IN (?,?,?)",pricing_keys))
                    delivery_priced=all(delivery_pricing.get(k) for k in pricing_keys)
                    if kind=='delivery' and not delivery_priced: raise ValueError('تعريفة التوصيل بالكيلومتر غير مكتملة في لوحة الإدارة')
                    ride_rate_key=RIDE_RATE_KEYS.get(data.get('vehicle','')) if kind=='ride' else None
                    ride_prices={r['key']:r['value'] for r in db.execute("SELECT key,value FROM settings WHERE key IN (?,?,?)",(ride_rate_key+'_base_km',ride_rate_key+'_base',ride_rate_key+'_extra'))} if ride_rate_key else {}
                    ride_priced=bool(ride_rate_key and all(ride_prices.get(ride_rate_key+suffix) for suffix in ('_base_km','_base','_extra')))
                    if shops or (delivery_priced and kind in ('products','delivery') and not (kind=='products' and shop_anywhere)) or (kind=='ride' and ride_priced):
                        km_quote=verify_delivery_quote(db,user['id'],data)
                        fee=km_quote['fee']
                    customer_terms=customer_discount_terms(db,user['id'])
                    fixed_shipping=customer_terms['shipping_reward_cents']+customer_terms['shipping_recurring']
                    original_fee_cents=int((Decimal(str(km_quote['original_fee'] if km_quote else fee))*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
                    tier_shipping=percent_discount_cents(original_fee_cents,customer_terms['tier_percent']) if customer_terms['tier_scope']=='shipping' else 0
                    welcome_discount=welcome_shipping_cents(kind,original_fee_cents,customer_terms) if not prescription_only else 0
                    welcome_used=welcome_discount>0 and welcome_discount>=min(original_fee_cents,max(fixed_shipping,tier_shipping))
                    if km_quote:
                        shipping_discount_cents=int(km_quote['customer_shipping_discount_cents'])
                        fixed_order_discount=int(km_quote['customer_order_discount_cents'])
                        shipping_reward_id=km_quote.get('customer_shipping_reward_id')
                        order_reward_id=km_quote.get('customer_order_reward_id')
                    else:
                        shipping_reward_id=customer_terms['shipping_reward_id']
                        order_reward_id=customer_terms['order_reward_id']
                        shipping_discount_cents=min(original_fee_cents,max(fixed_shipping,tier_shipping,welcome_discount))
                        fee=max(0,original_fee_cents-shipping_discount_cents)/100
                        fixed_order_discount=customer_terms['order_reward_cents']+customer_terms['order_recurring']
                    shipping_reward_used=not welcome_used and min(original_fee_cents,fixed_shipping)>min(original_fee_cents,max(customer_terms['shipping_recurring'],tier_shipping))
                    tier_order_discount=percent_discount_cents(int((Decimal(str(subtotal+fee))*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP)),customer_terms['tier_percent']) if customer_terms['tier_scope']=='order' else 0
                    order_discount_cents=max(fixed_order_discount,tier_order_discount)
                    order_base_cents=int((Decimal(str(subtotal+fee))*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
                    order_reward_used=bool(order_reward_id and customer_terms['order_reward_cents']>0 and min(order_base_cents,fixed_order_discount)>min(order_base_cents,max(customer_terms['order_recurring'],tier_order_discount)))
                    tier_reward_used=bool(customer_terms['tier_percent']>0 and not prescription_only and not (welcome_used and customer_terms['tier_scope']=='shipping'))
                    ps = "confirmed" if payment == "cash" else "pending"
                    status = "awaiting_quote" if kind != "products" else ("medicine_review" if medicine_review else ("new" if payment == "cash" else "payment_review"))
                    order_number = new_order_number(db)
                    cur = db.execute("INSERT INTO orders(order_number,user_id,client_request_id,kind,customer,phone,area,address,details,vehicle,pickup,destination,payment,proof,reference,prescription,medicine_review,payment_status,status,total,delivery_fee,quote_accepted,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (order_number,user['id'],request_id,kind, customer, phone, data["area"], address, str(data.get("details", "")), str(data.get("vehicle", "")), str(data.get("pickup", "")), str(data.get("destination", "")), payment, proof, str(data.get("reference", "")), prescription,1 if medicine_review else 0, ps, status, subtotal+fee, fee,0 if interim_order else 1 if kind=='products' else 0, now()))
                    oid = cur.lastrowid
                    if interim_order:
                        db.execute('UPDATE orders SET temporary_market=1 WHERE id=?',(oid,))
                    if shops:
                        db.execute('UPDATE orders SET extra_pickup_cents=? WHERE id=?',(km_quote['extra_pickup_cents'],oid))
                        db.executemany('INSERT INTO order_pickups(order_id,merchant_id,position,lat,lon) VALUES (?,?,?,?,?)',
                                       ((oid,shop['id'],i,shop['lat'],shop['lon']) for i,shop in enumerate(shops)))
                    if welcome_used:
                        db.execute('UPDATE orders SET welcome_shipping_used=1 WHERE id=?',(oid,))
                    if kind=='delivery' and km_quote:
                        db.execute('UPDATE orders SET return_percent=? WHERE id=?',(km_quote.get('return_percent'),oid))
                    db.execute('UPDATE orders SET original_delivery_fee=? WHERE id=?',(original_fee_cents/100,oid))
                    if not prescription_only:
                        total_cents=int((Decimal(str(subtotal+fee))*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
                        applied_order_discount=min(order_discount_cents,total_cents)
                        total_cents-=applied_order_discount
                        if order_reward_used and min(customer_terms['order_reward_cents'],int((Decimal(str(subtotal+fee))*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP)))>0:
                            db.execute('UPDATE featured_rewards SET used_order_id=? WHERE id=?',(oid,order_reward_id))
                        legacy_discount=0
                        if kind in ('products','delivery') and payment=='cash' and not medicine_review:
                            reward=db.execute("SELECT id,amount_cents,reason FROM featured_rewards WHERE user_id=? AND kind='discount' AND used_order_id IS NULL ORDER BY id LIMIT 1",(user['id'],)).fetchone()
                            if reward:
                                legacy_discount=min(reward['amount_cents'],total_cents)
                                total_cents-=legacy_discount
                                db.execute('UPDATE featured_rewards SET used_order_id=? WHERE id=?',(oid,reward['id']))
                        if shipping_reward_id and shipping_reward_used>0:
                            db.execute('UPDATE featured_rewards SET used_order_id=? WHERE id=?',(oid,shipping_reward_id))
                        if tier_reward_used:
                            db.execute('UPDATE orders SET tier_reward_base=? WHERE id=?',(customer_terms['completed_orders'],oid))
                        applied_discount=shipping_discount_cents+applied_order_discount+legacy_discount
                        if applied_discount:
                            reasons = ['خصم ترحيبي على التوصيل'] if welcome_used else applied_scope_reasons(customer_terms,'shipping',original_fee_cents,tier_shipping)
                            reasons += applied_scope_reasons(customer_terms,'order',order_base_cents,tier_order_discount)
                            if legacy_discount:
                                reasons.append(reward['reason'])
                            reason = ' · '.join(dict.fromkeys(filter(None,reasons)))
                            db.execute('UPDATE orders SET total=?,discount_cents=?,discount_reason=? WHERE id=?',(total_cents/100,applied_discount,reason,oid))
                            log(db,oid,f'خصم عميل مميز بقيمة {applied_discount/100:.2f} جنيه')
                    if prescription_only: db.execute("UPDATE orders SET prescription_only=1,pharmacy_reply='',total=0,delivery_fee=0,quote_accepted=0 WHERE id=?",(oid,))
                    if km_quote:
                        db.execute('UPDATE orders SET route_km=?,km_rate=?,km_base_km=?,km_base_fee=? WHERE id=?',(km_quote['km'],km_quote['rate'],km_quote['base_km'],km_quote['base_fee'],oid))
                        if kind in ('delivery','ride'):
                            status = 'new' if payment == 'cash' else 'payment_review'
                            db.execute("UPDATE orders SET status=?,quote_accepted=1 WHERE id=?", (status, oid))
                        log(db,oid,f"رسوم الطريق: {km_quote['km']} كم، {km_quote.get('vehicle','توصيل')} = {fee} ج")
                    if parcel:
                        db.execute('UPDATE orders SET shipment_type=?,shipment_other=?,sender_name=?,sender_phone=?,recipient_name=?,recipient_phone=? WHERE id=?',tuple(parcel[key] for key in ('shipment_type','shipment_other','sender_name','sender_phone','recipient_name','recipient_phone'))+(oid,))
                    db.execute('UPDATE orders SET service_key=?,latitude=?,longitude=?,merchant_id=?,pickup_lat=?,pickup_lon=?,shop_anywhere=?,pickup=? WHERE id=?',(service_key,lat,lon,merchant['id'] if merchant else None,None if kind=='products' and shop_anywhere else merchant['lat'] if merchant else pickup_lat,None if kind=='products' and shop_anywhere else merchant['lon'] if merchant else pickup_lon,1 if kind=='products' and shop_anywhere else 0,'محل أو صيدلية مناسبة يختارها الطيار' if catalog_order else 'أي سوبر ماركت قريب يختاره الطيار' if kind=='products' and shop_anywhere else str(data.get('pickup','')),oid))
                    for p, qty, requested_amount, line_cents in items:
                        stock_qty=qty / weight_basis(p) if sold_by_weight(p) else qty
                        if (catalog_order and not interim_order) or not (kind=='products' and shop_anywhere): adjust_product_stock(db,p["id"],-stock_qty)
                        db.execute("INSERT INTO order_items(order_id,product_id,name,quantity,unit_price,unit,stock_quantity,requested_amount,line_cents,pickup_merchant_id) VALUES (?,?,?,?,?,?,?,?,?,?)", (oid, p["id"], p["name"], qty, p["price"] / weight_basis(p) if sold_by_weight(p) else p["price"], "كجم" if sold_by_weight(p) else "قطعة", 0 if interim_order or kind=='products' and shop_anywhere and not catalog_order else stock_qty, requested_amount,line_cents,p['merchant_id'] if shops else None))
                    log(db, oid, "أنشأ العميل الطلب")
                    if prescription_only:
                        chat_notifications.order_update(db,oid,'request')
                    elif status=='new' and merchant and not shop_anywhere and not shops:
                        chat_notifications.order_update(db,oid,'order')
                    if status == 'new': assign(db, oid)
                    saved=db.execute('SELECT status,total,payment_status,driver_id FROM orders WHERE id=?',(oid,)).fetchone()
                    db.commit()
                    return self.respond({'ok':True,'id':oid,'order_number':order_number,'status':saved['status'],'total':saved['total'],'payment_status':saved['payment_status'],'driver_id':saved['driver_id']})
                elif path == '/api/order/additional-fee':
                    if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    oid=int(data.get('id',0))
                    o=db.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
                    if not o: raise ValueError('الطلب غير موجود')
                    if o['status'] in ('delivered','cancelled','awaiting_quote','quote_pending') or (o['pharmacy_reply'] is not None and not o['quote_accepted']): raise ValueError('لا يمكن تعديل الرسوم قبل اعتماد السعر أو بعد إكمال الطلب')
                    if o['driver_earning_paid']: raise ValueError('تمت تسوية مستحقات الطيار لهذا الطلب')
                    try: amount=Decimal(str(data.get('amount','0')).strip() or '0')
                    except InvalidOperation: raise ValueError('اكتب مبلغًا صحيحًا')
                    if not amount.is_finite() or amount<0 or amount>Decimal('100000'): raise ValueError('الرسوم الإضافية يجب أن تكون من صفر وحتى 100000 جنيه')
                    amount=amount.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
                    previous=Decimal(str(o['additional_fee'] or 0))
                    delta=amount-previous
                    if delta and o['payment']!='cash' and o['payment_status']=='confirmed':
                        raise ValueError('تم تأكيد دفع المحفظة؛ لا يمكن تغيير الإجمالي بعد تأكيده')
                    total=Decimal(str(o['total'] or 0))+delta
                    delivery=Decimal(str(o['delivery_fee'] or 0))+delta
                    if total<0 or delivery<0: raise ValueError('تعذر تحديث إجمالي الطلب')
                    db.execute('UPDATE orders SET additional_fee=?,total=?,delivery_fee=?,original_delivery_fee=CASE WHEN original_delivery_fee IS NULL THEN NULL ELSE original_delivery_fee+? END WHERE id=?',(float(amount),float(total),float(delivery),float(delta),oid))
                    if delta and o['payment']!='cash' and o['proof']:
                        db.execute("UPDATE orders SET proof='',reference='',payment_status='pending' WHERE id=?",(oid,))
                    if o['commission_locked'] and o['driver_id']:
                        driver=db.execute('SELECT vehicle_type FROM drivers WHERE id=?',(o['driver_id'],)).fetchone()
                        if driver:
                            percent,share,net=order_commission_split(db,o,driver['vehicle_type'],delta)
                            db.execute('UPDATE orders SET commission_percent=?,commission_cents=?,driver_earning_cents=? WHERE id=?',(percent,share,net,oid))
                    log(db,oid,'عدّلت الإدارة الرسوم الإضافية إلى '+str(amount)+' جنيه')
                    return self.respond({'ok':True,'additional_fee':float(amount),'total':float(total),'delivery_fee':float(delivery)})
                elif path == "/api/order/action":
                    oid, action = int(data["id"]), data["action"]
                    if action!='get_delivery_photos' and not db.in_transaction: db.execute('BEGIN IMMEDIATE')
                    o = db.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
                    if not o: raise ValueError("الطلب غير موجود")
                    if action=='get_delivery_photos':
                        if user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                        return self.respond({'pickup_photo':o['pickup_photo'],'delivery_photo':o['delivery_photo'],'return_photo':o['return_photo']})
                    if action=='submit_proof':
                        if user['role']!='customer' or o['user_id']!=user['id']: return self.respond({'error':'غير مصرح'},403)
                    elif action in ('accept_quote','decline_quote'):
                        if user['role']!='customer' or o['user_id']!=user['id']: return self.respond({'error':'غير مصرح'},403)
                    elif action=='customer_cancel':
                        if user['role']!='customer' or o['user_id']!=user['id']: return self.respond({'error':'غير مصرح'},403)
                    elif action in ('accept_offer','decline_offer','withdraw_order','picked_up','store_qr_pickup','on_way','delivered','returning','returned','delivery_failed','driver_price'):
                        d=db.execute('SELECT id FROM drivers WHERE user_id=?',(user['id'],)).fetchone()
                        if user['role']!='driver' or not d or o['driver_id']!=d['id']: return self.respond({'error':'غير مصرح'},403)
                        if action=='accept_offer':
                            wallet_message=wallet_dispatch_message(db,wallet_limits(db,d['id']))
                            if wallet_message: raise ValueError(wallet_message)
                            shift=db.execute('SELECT started_at,second_selfie,duration_hours,extra_hours FROM driver_shifts WHERE driver_id=? AND ended_at IS NULL',(d['id'],)).fetchone()
                            if not shift or datetime.fromisoformat(shift['started_at']).timestamp()+3600*(shift['duration_hours']+shift['extra_hours'])<=time.time(): raise ValueError('ابدأ الشيفت بصورة وجه حديثة قبل قبول طلب جديد')
                            if datetime.fromisoformat(shift['started_at']).timestamp()+21600<=time.time() and not shift['second_selfie']: raise ValueError('التقط صورة الشيفت الثانية قبل قبول طلب جديد')
                    elif user['role']!='admin': return self.respond({'error':'غير مصرح'},403)
                    if o['temporary_market'] and not o['quote_accepted'] and action in ('picked_up','store_qr_pickup','on_way','ready','delivered','admin_deliver'):
                        raise ValueError('انتظر موافقة العميل على سعر المنتجات قبل الشراء أو الاستلام')
                    manual_delivery = action=='admin_deliver'
                    if manual_delivery:
                        if user['role']!='admin' or user['staff_permissions'] is not None:
                            return self.respond({'error':'غير مصرح'},403)
                        if not o['driver_id'] or data.get('driver_id')!=o['driver_id'] or data.get('total')!=o['total'] or data.get('payment')!=o['payment']:
                            return self.respond({'error':'بيانات الطلب اتغيرت. راجع الطيار والمبلغ من جديد.'},409)
                        if data.get('confirmed') is not True or o['payment_status']!='confirmed':
                            raise ValueError('تأكد من الدفع ومن استلام العميل للطلب')
                        action='delivered'
                    alternate_store = None
                    if action=='customer_cancel' and 'unavailable_revision' in data:
                        alternate_store = db.execute('SELECT category FROM merchants WHERE id=?',(o['merchant_id'],)).fetchone()
                        if not alternate_store:
                            raise ValueError('قسم المتجر غير متاح')
                        if o['status']=='cancelled':
                            return self.respond({'ok':True,'merchant_category':alternate_store['category']})
                        item = pending_store_item(db,oid)
                        if not item or item['revision']!=data['unavailable_revision']:
                            return self.respond({'error':'البلاغ اتحدّث. افتح الطلب مرة تانية.'},409)
                    if action in ('store_qr_pickup','picked_up','withdraw_order','customer_cancel'):
                        stops = rows(db,'SELECT * FROM order_pickups WHERE order_id=? ORDER BY position',(oid,))
                        if stops and action=='picked_up':
                            raise ValueError('امسح رمز كل محل لتأكيد الاستلام')
                        if action in ('withdraw_order','customer_cancel') and any(stop['verified_driver_id'] for stop in stops):
                            raise ValueError('بدأ استلام الطلب المجمع. تواصل مع الإدارة')
                        if stops and action=='store_qr_pickup':
                            scanned=data.get('qr')
                            if not isinstance(scanned,str):
                                raise ValueError('رمز الاستلام غير صالح')
                            stop=next((stop for stop in stops if stop['secret'] and
                                       hmac.compare_digest(scanned,store_pickup_qr(oid,stop['secret']))),None)
                            if not stop:
                                raise ValueError('رمز الاستلام غير صالح لهذا الطلب')
                            if stop['verified_driver_id']==o['driver_id']:
                                return self.respond({'ok':True,'status':o['status']})
                            next_stop=next((item for item in stops if not item['verified_driver_id']),None)
                            if o['status'] not in ('assigned','ready') or stop != next_stop:
                                raise ValueError('امسح رمز المحل اللي عليه الدور في خط السير')
                            photo=data.get('pickup_photo')
                            if not valid_image(photo,1_000_000):
                                raise ValueError('أعد تصوير رمز QR من كاميرا التطبيق')
                            db.execute('UPDATE order_pickups SET verified_driver_id=?,photo=?,collected_at=? WHERE order_id=? AND merchant_id=?',
                                       (o['driver_id'],photo,now(),oid,stop['merchant_id']))
                            next_stop=next((item for item in stops if item['position']>stop['position']),None)
                            status=o['status'] if next_stop else 'on_way'
                            if next_stop:
                                db.execute('UPDATE orders SET pickup_lat=?,pickup_lon=? WHERE id=?',
                                           (next_stop['lat'],next_stop['lon'],oid))
                            else:
                                db.execute('UPDATE orders SET pickup_photo=?,status=? WHERE id=?',(photo,status,oid))
                            name=db.execute('SELECT name FROM merchants WHERE id=?',(stop['merchant_id'],)).fetchone()[0]
                            log(db,oid,'استلم الطيار من '+name)
                            db.commit()
                            return self.respond({'ok':True,'status':status})
                    if action=='store_qr_pickup':
                        handoff=db.execute('SELECT secret,verified_driver_id FROM merchant_handoffs WHERE order_id=?',(oid,)).fetchone()
                        scanned=data.get('qr')
                        if not handoff or not isinstance(scanned,str) or not re.fullmatch(r'walla3ha:pickup:[0-9]{1,19}:[a-f0-9]{64}',scanned) or not hmac.compare_digest(scanned,store_pickup_qr(oid,handoff['secret'])):
                            raise ValueError('رمز QR غير صالح لهذا الطلب. اطلب الرمز الحالي من المتجر')
                        if o['status']=='on_way' and handoff['verified_driver_id']==o['driver_id']:
                            return self.respond({'ok':True})
                        if o['status'] not in ('assigned','ready'):
                            raise ValueError('اقبل الطلب أولًا وتأكد إنه ما زال معك')
                        photo=data.get('pickup_photo')
                        if not valid_image(photo,1_000_000): raise ValueError('أعد تصوير رمز QR من كاميرا التطبيق')
                        db.execute('UPDATE merchant_handoffs SET verified_driver_id=? WHERE order_id=?',(o['driver_id'],oid))
                        db.execute("UPDATE orders SET pickup_photo=?,status='on_way' WHERE id=?",(photo,oid))
                        log(db,oid,'الطيار استلم الطلب من المتجر بمسح QR وهو في الطريق للتسليم')
                        db.commit()
                        return self.respond({'ok':True})
                    if action == 'retry_dispatch' and user['role']=='admin' and o['status']=='awaiting_driver' and o['payment_status']=='confirmed' and (o['kind']=='products' or o['quote_accepted']):
                        db.execute('DELETE FROM order_declines WHERE order_id=?',(oid,))
                        db.execute('DELETE FROM order_offer_timeouts WHERE order_id=?',(oid,))
                        log(db,oid,'طلب المسؤول إعادة محاولة توزيع الطيارين')
                        assign(db,oid)
                    elif action == "confirm_payment" and o["payment_status"] == "pending" and o["proof"] and o["status"] == "payment_review":
                        channel = data.get('payment_channel', '')
                        if channel not in ('', 'wallet', 'instapay', 'visa', 'other'):
                            raise ValueError('طريقة دفع غير معروفة')
                        db.execute("UPDATE orders SET payment_status='confirmed',payment_channel=?,status='new' WHERE id=?", (channel, oid))
                        log(db, oid, "أكد المسؤول وصول التحويل")
                        if o['kind']=='products' and o['merchant_id'] and not o['shop_anywhere']:
                            chat_notifications.order_update(db,oid,'confirmed')
                        assign(db,oid)
                    elif action == 'approve_order' and o['status']=='new' and o['payment_status']=='confirmed':
                        log(db,oid,'راجع المسؤول الطلب ووافق على توزيعه')
                        assign(db,oid)
                    elif action == 'approve_medicine' and o['status']=='medicine_review' and o['medicine_review'] and o['pharmacy_reply'] is None:
                        db.execute("UPDATE orders SET medicine_review=0,status=? WHERE id=?",('awaiting_quote' if o['prescription_only'] else 'payment_review' if o['payment']=='wallet' else 'new',oid))
                        log(db,oid,'راجع المسؤول طلب الأدوية')
                        if o['payment']=='cash' and not o['prescription_only']: assign(db,oid)
                    elif action == 'driver_price' and o['temporary_market'] and o['kind']=='products' and not o['quote_accepted'] and o['status']=='assigned':
                        try:
                            amount=Decimal(str(data.get('amount','')))
                        except (InvalidOperation,ValueError):
                            raise ValueError('اكتب سعر المنتجات الصحيح')
                        if not amount.is_finite() or not 0<amount<=100000 or amount!=amount.quantize(Decimal('0.01')):
                            raise ValueError('اكتب سعر المنتجات الفعلي بالجنيه وبحد أقصى منزلتين عشريتين')
                        total=(Decimal(str(o['total']))+amount).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
                        db.execute("UPDATE orders SET products_quote=?,total=?,status='quote_pending' WHERE id=?",(float(amount),float(total),oid))
                        log(db,oid,f'حدد المندوب سعر المنتجات {amount} جنيه وينتظر موافقة العميل')
                        chat_notifications.order_update(db,oid,'price')
                    elif action == "price" and o['pharmacy_reply'] is None and (o["kind"] != "products" or o['prescription_only']) and o["status"] in ('awaiting_quote','quote_pending'):
                        try:
                            amount=Decimal(str(data.get('amount','')))
                        except InvalidOperation: raise ValueError('السعر غير صحيح')
                        if not amount.is_finite() or amount<0 or amount>100000 or amount!=amount.quantize(Decimal('0.01')): raise ValueError('اكتب سعرًا صحيحًا بحد أقصى منزلتين عشريتين')
                        delivery_amount=amount
                        if o['prescription_only']:
                            try: delivery_amount=Decimal(str(data.get('delivery_amount','')))
                            except InvalidOperation: raise ValueError('حدد مبلغ التوصيل')
                            if not delivery_amount.is_finite() or delivery_amount<0 or delivery_amount>amount or delivery_amount!=delivery_amount.quantize(Decimal('0.01')): raise ValueError('التوصيل يجب أن يكون مبلغًا صحيحًا لا يتجاوز الإجمالي')
                        db.execute("UPDATE orders SET total=?,delivery_fee=?,original_delivery_fee=?,status='quote_pending',quote_accepted=0 WHERE id=?", (float(amount),float(delivery_amount),float(delivery_amount),oid))
                        log(db, oid, "حدد المسؤول سعر الخدمة وينتظر موافقة العميل")
                    elif action == 'accept_quote' and o['status']=='quote_pending':
                        if o['temporary_market']:
                            if not o['driver_id'] or o['products_quote'] is None:
                                raise ValueError('لم يكتمل عرض السعر من المندوب')
                            db.execute("UPDATE orders SET quote_accepted=1,status='assigned' WHERE id=?",(oid,))
                            log(db,oid,'وافق العميل على سعر المنتجات؛ يستطيع المندوب الشراء الآن')
                            db.commit()
                            return self.respond({'ok':True,'status':'assigned'})
                        db.execute("UPDATE orders SET quote_accepted=1,status=? WHERE id=?",('payment_review' if o['payment']=='wallet' else 'new',oid))
                        log(db,oid,'وافق العميل على السعر')
                        if o['pharmacy_reply'] is not None:
                            chat_notifications.order_update(db,oid,'payment' if o['payment']=='wallet' else 'approved')
                        if o['payment']=='cash':
                            db.execute('UPDATE orders SET quote_accepted=1 WHERE id=?',(oid,))
                            assign(db,oid)
                    elif action == 'decline_quote' and o['status']=='quote_pending':
                        db.execute("UPDATE orders SET status='cancelled' WHERE id=?",(oid,))
                        log(db,oid,'رفض العميل السعر')
                        if o['pharmacy_reply'] is not None:
                            chat_notifications.order_update(db,oid,'declined')
                    elif action == "submit_proof" and o["status"] == "payment_review" and o["payment"] == "wallet":
                        proof = str(data.get("proof", ""))
                        if not valid_image(proof,2_500_000): raise ValueError("صورة إثبات صالحة مطلوبة")
                        db.execute("UPDATE orders SET proof=?,reference=? WHERE id=?", (proof, str(data.get("reference", "")), oid))
                        log(db, oid, "رفع العميل إثبات التحويل")
                    elif action == "ready" and o["kind"] == "products" and o["status"] == "assigned":
                        db.execute("UPDATE orders SET status='ready' WHERE id=?", (oid,))
                        log(db, oid, "الطلب جاهز للاستلام من مكان المسؤول")
                    elif action=='accept_offer' and o['status']=='offered' and o['offer_until']>=int(time.time()):
                        db.execute('DELETE FROM cancelled_trip_checks WHERE order_id=? AND driver_id=? AND seen IS NULL',(oid,d['id']))
                        db.execute("UPDATE orders SET status='assigned',offer_until=NULL WHERE id=?",(oid,))
                        log(db,oid,'قبل المندوب الطلب ويتجه للمحل')
                    elif (action=='decline_offer' and o['status']=='offered') or (
                        action=='withdraw_order' and o['status'] in ('assigned','ready')
                    ):
                        db.execute('INSERT OR IGNORE INTO order_declines VALUES (?,?)',(oid,o['driver_id']))
                        db.execute('INSERT INTO order_offer_timeouts(order_id,driver_id,retry_after) VALUES (?,?,?) ON CONFLICT(order_id,driver_id) DO UPDATE SET retry_after=excluded.retry_after',(oid,o['driver_id'],int(time.time())+30))
                        if action=='withdraw_order':
                            watch_cancelled_trip(db,o,'driver_withdrawal')
                            db.execute("UPDATE orders SET driver_id=NULL,status='awaiting_driver',offer_until=NULL WHERE id=?",(oid,))
                        log(db,oid,'اعتذر المندوب عن الطلب')
                        assign(db,oid)
                    elif action in ('returning','delivery_failed') and o['status'] in ('picked_up','on_way') and (
                        (action=='delivery_failed' and o['kind'] in ('delivery','products'))
                        or (action=='returning' and o['kind']=='delivery' and o['return_percent'] is not None)
                    ):
                        if action=='delivery_failed':
                            reason=data.get('reason')
                            if not isinstance(reason,str) or not 1<=len(reason.strip())<=240:
                                raise ValueError('اختار سبب عدم الاستلام أو اكتبه في 240 حرف أو أقل')
                            reason=reason.strip()
                            if reason==o['delivery_failure_reason'] and not data.get('return_to_store'):
                                return self.respond({'ok':True})
                            db.execute('UPDATE orders SET delivery_failure_reason=? WHERE id=?',(reason,oid))
                            log(db,oid,'تعذّر التسليم · سبب عدم الاستلام: '+reason)
                        if o['kind']=='products' and data.get('return_to_store') is True:
                            if not cash_store_returns_enabled():
                                raise ValueError('راجع الإدارة لترتيب إرجاع هذا الطلب')
                            verified=db.execute('SELECT 1 FROM merchant_handoffs WHERE order_id=? AND verified_driver_id=?',
                                                (oid,o['driver_id'])).fetchone()
                            if not verified or o['payment']!='cash' or o['cash_collected'] or not o['merchant_id'] or o['shop_anywhere'] or o['prescription_only'] or not dispatch_point(o['pickup_lat'],o['pickup_lon']):
                                raise ValueError('راجع الإدارة لترتيب إرجاع هذا الطلب')
                            db.execute("UPDATE orders SET status='returning',return_fee=0 WHERE id=?",(oid,))
                            log(db,oid,'جاري الإرجاع للمحل بدون رسوم إضافية')
                            chat_notifications.order_update(db,oid,'returning')
                        if o['kind']=='delivery' and o['return_percent'] is not None:
                            fee=(Decimal(str(o['original_delivery_fee']))*Decimal(str(o['return_percent']))/100).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
                            db.execute("UPDATE orders SET status='returning',return_fee=?,total=ROUND(total+?,2) WHERE id=?",(float(fee),float(fee),oid))
                            log(db,oid,f'جاري الإرجاع للمرسل · رسوم الرجوع {fee} جنيه')
                    elif action=='delivery_failed' and o['status'] in ('returning','returned') and o['delivery_failure_reason'] and o['delivery_failure_reason']==data.get('reason'):
                        return self.respond({'ok':True})
                    elif action=='returned' and o['kind'] in ('delivery','products') and o['status']=='returned' and o['return_photo']:
                        return self.respond({'ok':True})
                    elif action=='returned' and o['kind']=='products' and o['status']=='returning':
                        photo=data.get('return_photo')
                        if not valid_image(photo,1_000_000) or photo==o['pickup_photo']:
                            raise ValueError('صوّر تسليم المرتجع للمحل بصورة جديدة')
                        if data.get('cash_collected') or o['cash_collected'] or o['payment']!='cash':
                            raise ValueError('راجع الإدارة لتسوية التحصيل')
                        db.execute("UPDATE orders SET status='returned',return_photo=?,return_fee=0,commission_cents=0,driver_earning_cents=0,commission_locked=1 WHERE id=?",(photo,oid))
                        db.execute("UPDATE featured_rewards SET used_order_id=NULL WHERE used_order_id=? AND kind IN ('discount','customer_shipping','customer_order')",(oid,))
                        log(db,oid,'تم الإرجاع للمحل بدون تحصيل. على المتجر مراجعة حالة المنتجات قبل إعادة الكمية للمخزون.')
                        chat_notifications.order_update(db,oid,'returned')
                    elif action=='returned' and o['kind']=='delivery' and o['status']=='returning':
                        return_photo=data.get('return_photo')
                        if not valid_image(return_photo,1_000_000): raise ValueError('صوّر الشحنة عند تسليم المرتجع للمرسل أولًا')
                        if return_photo==o['pickup_photo']: raise ValueError('التقط صورة جديدة للمرتجع عند تسليمه للمرسل')
                        if data.get('cash_collected') is not True: raise ValueError('أكد استلام المرسل والتحصيل أولًا')
                        driver=db.execute('SELECT vehicle_type FROM drivers WHERE id=?',(o['driver_id'],)).fetchone()
                        percent,share,earning=order_commission_split(db,o,driver[0],o['return_fee'])
                        db.execute("UPDATE orders SET status='returned',return_photo=?,cash_collected=1,commission_percent=?,commission_cents=?,driver_earning_cents=?,commission_locked=1 WHERE id=?",(return_photo,percent,share,earning,oid))
                        release_wallet_offers(db, d['id'])
                        db.execute("UPDATE featured_rewards SET used_order_id=NULL WHERE used_order_id=? AND kind IN ('discount','customer_shipping','customer_order')",(oid,))
                        log(db,oid,'تم إرجاع الشحنة للمرسل والتحصيل وإرفاق صورة المرتجع')
                    elif action=='delivered' and o['status']=='delivered':
                        # A delayed courier upload can supply the missing proof without settling twice.
                        if not manual_delivery and o['delivery_admin_id'] and not o['delivery_photo'] and valid_image(data.get('delivery_photo'),1_000_000):
                            db.execute('UPDATE orders SET delivery_photo=? WHERE id=?',(data['delivery_photo'],oid))
                            log(db,oid,'أرفق الطيار صورة التسليم بعد تأكيد الإدارة')
                            db.commit()
                        # The courier may have lost the response after the first commit.
                        return self.respond({'ok':True})
                    elif action in ('picked_up','on_way') and o['status']=='on_way' and o['pickup_photo']:
                        # A repeated pickup or an older client's departure tap has already been applied.
                        return self.respond({'ok':True})
                    elif action in ("picked_up", "on_way", "delivered") and o["driver_id"] and o["status"] in ({'picked_up': ('assigned','ready'),'on_way':('picked_up',),'delivered':('picked_up','on_way')}[action]):
                        pickup_photo=str(data.get('pickup_photo',''))
                        delivery_photo='' if manual_delivery else str(data.get('delivery_photo',''))
                        if action=='picked_up':
                            if db.execute('SELECT 1 FROM merchant_handoffs WHERE order_id=?',(oid,)).fetchone():
                                raise ValueError('امسح رمز QR من تطبيق المتجر لتأكيد الاستلام')
                        if action=='picked_up' and not valid_image(pickup_photo,1_000_000): raise ValueError('ارفع صورة واضحة لمكان استلام الطلب')
                        if action=='delivered' and not manual_delivery and not valid_image(delivery_photo,1_000_000): raise ValueError('ارفع صورة واضحة لمكان تسليم الطلب')
                        if action=='delivered' and o['payment']=='cash' and data.get('cash_collected') is not True: raise ValueError('أكد تحصيل المبلغ النقدي أولًا')
                        if action=='delivered' and not o['commission_locked']:
                            driver=db.execute('SELECT vehicle_type FROM drivers WHERE id=?',(o['driver_id'],)).fetchone()
                            percent,share,net=order_commission_split(db,o,driver['vehicle_type'] if driver else o['vehicle'])
                            db.execute('UPDATE orders SET commission_percent=?,commission_cents=?,driver_earning_cents=?,commission_locked=1 WHERE id=?',(percent,share,net,oid))
                        if action=='picked_up' and o['shop_anywhere']:
                            shop=str(data.get('purchase_shop','')).strip()
                            if not 3<=len(shop)<=120: raise ValueError('اكتب اسم أو عنوان السوبر ماركت الذي اشتريت منه')
                            coords=data.get('purchase_lat'),data.get('purchase_lon')
                            if coords[0] is not None or coords[1] is not None:
                                if coords[0] is None or coords[1] is None: raise ValueError('موقع الشراء غير مكتمل')
                                plat,plon=float(coords[0]),float(coords[1])
                                if not all(math.isfinite(x) for x in (plat,plon)) or not (-90<=plat<=90 and -180<=plon<=180): raise ValueError('موقع الشراء غير صحيح')
                                db.execute('UPDATE orders SET pickup_lat=?,pickup_lon=? WHERE id=?',(plat,plon,oid))
                            db.execute('UPDATE orders SET pickup=? WHERE id=?',(shop,oid))
                        if action=='picked_up': db.execute("UPDATE orders SET pickup_photo=?,status='on_way' WHERE id=?",(pickup_photo,oid))
                        elif action=='delivered':
                            db.execute("UPDATE orders SET delivery_photo=?,status=?,delivery_admin_id=? WHERE id=?",
                                       (delivery_photo,action,user['id'] if manual_delivery else None,oid))
                        else: db.execute("UPDATE orders SET status=? WHERE id=?",(action,oid))
                        if action=='delivered' and o['tier_reward_base'] is not None:
                            db.execute('UPDATE users SET customer_tier_last_reward_orders=MAX(COALESCE(customer_tier_last_reward_orders,0),?) WHERE id=?',(o['tier_reward_base'],o['user_id']))
                        if action=='delivered':
                            if o['payment']=='cash':
                                db.execute('UPDATE orders SET cash_collected=1 WHERE id=?',(oid,))
                            release_wallet_offers(db,o['driver_id'])
                        log(db, oid, 'أكدت الإدارة التسليم نيابة عن الطيار لضعف الشبكة' if manual_delivery else {"picked_up": "استلم المندوب الطلب وأرفق صورة الاستلام وهو في الطريق للتسليم", "on_way": "المندوب في الطريق", "delivered": "تم التسليم وأرفق الطيار صورة المكان"}[action])
                    elif action=='settle_cash' and (o['payment']=='cash' or o['status']=='returned') and o['status'] in ('delivered','returned') and o['cash_collected'] and not o['cash_settled']:
                        if not unlocked(self,db): raise ValueError('افتح المحفظة بكلمة السر أولًا')
                        verify_owner(self,db,user,data.get('wallet_password'))
                        db.execute('UPDATE orders SET cash_settled=1,commission_settled=1 WHERE id=?',(oid,))
                        release_wallet_offers(db,o['driver_id'])
                        log(db,oid,'أكد المسؤول استلام الكاش من المندوب')
                    elif action in ('cancel','reject_medicine','customer_cancel') and o["status"] not in ("delivered", "cancelled","returning","returned") and (action!='reject_medicine' or o['status']=='medicine_review') and (action!='customer_cancel' or (o['status'] in ('awaiting_quote','quote_pending','medicine_review','payment_review','new','awaiting_driver','offered','assigned') and not (o['payment']=='wallet' and (o['payment_status']=='confirmed' or bool(o['proof']))))):
                        if action in ('cancel','customer_cancel'):
                            watch_cancelled_trip(db,o,'customer_cancel' if action=='customer_cancel' else 'admin_cancel')
                        db.execute("UPDATE orders SET status='cancelled' WHERE id=?", (oid,))
                        db.execute("DELETE FROM store_unavailable WHERE order_id=?",(oid,))
                        # used_order_id reserves a one-time reward while its order is active.
                        # Cancellation releases the reservation; delivery keeps it consumed.
                        db.execute("UPDATE featured_rewards SET used_order_id=NULL WHERE used_order_id=? AND kind IN ('discount','customer_shipping','customer_order')",(oid,))
                        for it in db.execute("SELECT * FROM order_items WHERE order_id=?", (oid,)):
                            adjust_product_stock(db,it["product_id"],it["stock_quantity"] if it["stock_quantity"] is not None else it["quantity"])
                        reason=data.get('reason','') if action=='customer_cancel' else ''
                        if not isinstance(reason,str) or len(reason)>240:
                            raise ValueError('اكتب سبب الإلغاء في 240 حرف أو أقل')
                        message="ألغي الطلب وأعيدت المنتجات للكمية المتاحة"
                        if reason.strip():
                            message+=" · سبب الإلغاء: "+reason.strip()
                        log(db, oid, message)
                        if action=='customer_cancel' and o['pharmacy_reply'] is not None:
                            chat_notifications.order_update(db,oid,'cancelled')
                        if alternate_store:
                            db.commit()
                            return self.respond({'ok':True,'merchant_category':alternate_store['category']})
                    else: raise ValueError("الإجراء غير متاح في حالة الطلب الحالية")
                elif path == '/api/admin/driver-announcements':
                    if user['role']!='admin' or user['staff_permissions'] is not None:
                        return self.respond({'error':'غير مصرح'},403)
                    body=data.get('body')
                    if not isinstance(body,str) or not 1<=len(body.strip())<=1000:
                        raise ValueError('اكتب رسالة من ١ إلى ١٠٠٠ حرف')
                    target=data.get('driver_id')
                    if target is not None and (type(target) is not int or target<=0):
                        raise ValueError('اختار طيارًا أو كل الطيارين')
                    if not db.in_transaction:
                        db.execute('BEGIN IMMEDIATE')
                    request_id=data.get('request_id')
                    if not isinstance(request_id,str) or not 1<=len(request_id)<=80:
                        raise ValueError('رقم عملية الإرسال غير صحيح')
                    if db.execute('SELECT 1 FROM driver_announcements WHERE request_id=?',(request_id,)).fetchone():
                        return self.respond({'ok':True})
                    recipients=db.execute("""SELECT d.id FROM drivers d JOIN users u ON u.id=d.user_id
                        WHERE u.role='driver' AND u.disabled=0 AND (? IS NULL OR d.id=?)""",(target,target)).fetchall()
                    if not recipients:
                        raise ValueError('لا يوجد طيار متاح لهذا الإرسال')
                    aid=db.execute('INSERT INTO driver_announcements(request_id,body,created_at) VALUES(?,?,?)',(request_id,body.strip(),now())).lastrowid
                    db.executemany('INSERT INTO driver_announcement_inbox(driver_id,announcement_id) VALUES(?,?)',
                                   ((recipient['id'],aid) for recipient in recipients))
                elif path == '/api/driver/announcements/read':
                    if user['role']!='driver':
                        return self.respond({'error':'غير مصرح'},403)
                    latest=data.get('through')
                    if type(latest) is not int or latest<=0:
                        raise ValueError('رقم الإشعار غير صحيح')
                    db.execute("""UPDATE driver_announcement_inbox SET read_at=?
                        WHERE driver_id=(SELECT id FROM drivers WHERE user_id=?)
                          AND announcement_id<=? AND read_at IS NULL""",(now(),user['id'],latest))
                elif path == '/api/trip-alert/review':
                    if user['role']!='admin' or user['staff_permissions'] is not None:
                        return self.respond({'error':'غير مصرح'},403)
                    db.execute('UPDATE cancelled_trip_checks SET reviewed=1 WHERE order_id=? AND driver_id=? AND seen IS NOT NULL',
                               (int(data['order_id']),int(data['driver_id'])))
                elif path == '/api/location':
                    if user['role']!='driver': return self.respond({'error':'غير مصرح'},403)
                    lat,lon=float(data['lat']),float(data['lon'])
                    if not (-90<=lat<=90 and -180<=lon<=180): raise ValueError('الموقع غير صالح')
                    d=db.execute('SELECT id FROM drivers WHERE user_id=?',(user['id'],)).fetchone()
                    available=db.execute('SELECT available FROM drivers WHERE id=?',(d['id'],)).fetchone() if d else None
                    if not available or not available['available']:
                        active,restart,_=shift_window(db,d['id']) if d else (None,None,None)
                        if active or not restart or not db.execute("SELECT 1 FROM orders WHERE driver_id=? AND status IN ('assigned','ready','picked_up','on_way','returning')",(d['id'],)).fetchone():
                            return self.respond({'error':'المندوب غير متاح'},403)
                    if not db.in_transaction: db.execute('BEGIN IMMEDIATE')
                    previous=db.execute('SELECT lat,lon,gps_accuracy,gps_measured_ms,location_at FROM drivers WHERE id=?',(d['id'],)).fetchone()
                    quality=driver_sample_quality(previous,data,time.time())
                    if quality is None: return self.respond({'ok':True,'location_saved':False})
                    check_cancelled_trip_location(db,d['id'],lat,lon,data)
                    record_driver_distance(db,d['id'],lat,lon)
                    db.execute('UPDATE drivers SET lat=?,lon=?,location_at=?,gps_accuracy=?,gps_measured_ms=? WHERE id=?',(lat,lon,now(),*quality,d['id']))
                    refresh_offers(db)
                else: return self.respond({"error": "غير موجود"}, 404)
            self.respond({"ok": True})
        except sqlite3.Error:
            logging.exception('Database error while processing a request')
            self.respond({'error':'تعذر تنفيذ الطلب على الخادم. حاول مرة أخرى.'},500)
        except (ValueError, InvalidOperation, KeyError, TypeError) as e:
            self.respond({"error": str(e)}, 400)


class WallahaHTTPServer(ThreadingHTTPServer):
    request_queue_size = 4096

    @contextmanager
    def request_db(self, path):
        if path not in ('/api/customer-sync', '/api/catalog', '/api/order', '/api/store/products', '/api/store/orders', '/api/store/order-alerts', '/api/driver/offers', '/api/location', '/api/store/ready'):
            with connect() as db:
                yield db
            return
        # Limit competing SQLite readers on heavily polled endpoints.
        gate = self._store_readers if path in ('/api/store/products', '/api/store/orders', '/api/store/order-alerts') else nullcontext()
        # SQLite allows one writer. Queue checkouts before opening a transaction
        # so competing orders cannot repeatedly win BEGIN IMMEDIATE over a waiter.
        if path == '/api/customer-sync':
            gate = self._sync_readers
        if path == '/api/order':
            gate = self._order_writer
        with gate, self.checkout() as db:
            yield db

    @contextmanager
    def checkout(self):
        # Exclusive checkout per request. No session or response is cached.
        try:
            db = self._connections.get_nowait()
        except Empty:
            db = connect(pooled=True)
        try:
            with db:
                yield db
        except BaseException:
            db.close()
            raise
        else:
            self._connections.put_nowait(db)

    def server_close(self):
        super().server_close()
        self._workers.shutdown(wait=True)
        while True:
            try:
                self._connections.get_nowait().close()
            except Empty:
                break


    def __init__(self, address, handler):
        self._order_writer = Lock()
        self._sync_readers = BoundedSemaphore(1)
        self._store_readers = BoundedSemaphore(1)
        self._connections = LifoQueue()
        self._request_slots = BoundedSemaphore(8)
        self._workers = ThreadPoolExecutor(max_workers=8, thread_name_prefix="http")
        super().__init__(address, handler)

    def service_actions(self):
        # Close shifts even when no phones are polling. Keep the accept loop free.
        if time.monotonic()>=getattr(self,'_shift_check_at',0):
            self._shift_check_at=time.monotonic()+5
            self._workers.submit(self._check_shifts)

    @staticmethod
    def _check_shifts():
        try:
            with connect() as db:
                expire_driver_shifts(db)
        except Exception:
            logging.exception('Shift expiry failed')

    def process_request(self, request, client_address):
        self._request_slots.acquire()
        try:
            request.settimeout(15)
            self._workers.submit(self.process_request_thread, request, client_address)
        except BaseException:
            self._request_slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._request_slots.release()


if __name__ == "__main__":
    init()
    chat_notifications.start_worker(connect)
    host=os.environ.get('WALLAHA_BIND','127.0.0.1')
    port=int(os.environ.get('WALLAHA_PORT',os.environ.get('PORT','8080')))
    print(f"Wallaha development server: http://{host}:{port}")
    WallahaHTTPServer((host,port), Handler).serve_forever()

