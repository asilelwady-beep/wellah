"""Read-only product counts before shop catalog replacement. Does not alter database."""
import logging
import unicodedata

def audit_baraka_to_baqala(db):
    def norm(x):
        s=unicodedata.normalize('NFKC', str(x or '')).lower()
        return s.translate(str.maketrans({'أ':'ا','إ':'ا','آ':'ا','ى':'ي','ة':'ه'}))
    shops=db.execute("SELECT id,name,category,area,active,deleted FROM merchants ORDER BY id").fetchall()
    for x in shops:
        name=norm(x['name'])
        if any(tok in name for tok in ('برك','بقال','جديد')):
            count=db.execute("SELECT COUNT(*) AS n,SUM(CASE WHEN active=1 AND stock>0 AND deleted=0 THEN 1 ELSE 0 END) AS live,SUM(CASE WHEN deleted=1 THEN 1 ELSE 0 END) AS archived FROM products WHERE merchant_id=?",(x['id'],)).fetchone()
            stats=db.execute("SELECT store_section,COUNT(*) AS n FROM products WHERE merchant_id=? AND deleted=0 GROUP BY store_section ORDER BY n DESC LIMIT 12",(x['id'],)).fetchall()
            logging.warning("Catalog transfer audit shop id=%s name=%s area=%s category=%s active=%s deleted=%s total=%s live=%s archived=%s top_sections=%s",x['id'],x['name'],x['area'],x['category'],x['active'],x['deleted'],count['n'],count['live'],count['archived'],[(p['store_section'],p['n']) for p in stats])
