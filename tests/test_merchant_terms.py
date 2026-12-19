import server,unittest,test_store_handoff
class StoreTerms(unittest.TestCase):
    def test_consent(self):
        f=test_store_handoff.StoreHandoffTest()
        self.addCleanup(f.doCleanups)
        f.setUp()
        a=f.app
        path='/api/app-terms/accept'
        accepted=lambda uid:a.request(uid,'/api/store/profile')[1]['terms_accepted']
        self.assertFalse(accepted(f.store_user))
        payload={'accepted':True,'terms_version':server.MERCHANT_TERMS_VERSION}
        for bad in [{},dict(payload,accepted=False),dict(payload,terms_version=server.APP_TERMS_VERSION)]:
            self.assertEqual(a.request(f.store_user,path,bad)[0],400)
        self.assertFalse(accepted(f.store_user))
        self.assertEqual(a.request(a.customer,path,payload)[0],400)
        for _ in range(2):
            self.assertTrue(a.post(f.store_user,path,payload)['ok'])
        self.assertTrue(accepted(f.store_user))
        self.assertFalse(accepted(f.other_user))
        with server.connect() as db:
            records=db.execute('select accepted_at from app_terms_acceptances where user_id=? and version=?',(f.store_user,server.MERCHANT_TERMS_VERSION)).fetchall()
            self.assertEqual(len(records),1)
            self.assertTrue(records[0][0])
    def test_store_document(self):
        html=server.app_document('/store').decode()
        self.assertEqual(html.count('data-merchant-terms aria-haspopup'),2)
        self.assertIn('data-version="'+server.MERCHANT_TERMS_VERSION+'"',html)
        self.assertIn('كل رحلة على المتجر مرة واحدة فقط',html)
        self.assertNotIn('__MERCHANT_TERMS_VERSION__',html)
