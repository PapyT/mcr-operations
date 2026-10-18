"""Run from the MVP folder: python -m unittest discover -s tests -v.
All tests create an isolated temporary SQLite database. No live data is used.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
import server

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original_db = server.DB
        server.DB = Path(self.temp.name) / 'test.sqlite3'
        os.environ['MCR_INITIAL_PASSWORD'] = 'Test-Only-Password-2026'
        self.ctx = TestClient(server.app)
        self.client = self.ctx.__enter__()
        self.login('owner')

    def tearDown(self):
        self.ctx.__exit__(None, None, None)
        server.DB = self.original_db
        self.temp.cleanup()

    def login(self, user):
        r = self.client.post('/api/login', json={'username': user, 'password': 'Test-Only-Password-2026'})
        self.assertEqual(r.status_code, 200, r.text)

    def action(self, action, payload, expected=200):
        r = self.client.post('/api/action', json={'action': action, 'payload': payload})
        self.assertEqual(r.status_code, expected, r.text)
        return r.json()

    def state(self):
        return self.client.get('/api/state').json()['data']

    def setup_product(self):
        self.action('product.create', dict(sku='TEST-OIL', name='Test engine oil', category='Engine Oil', pack='1 L', unit='bottle', carton_size=6, unit_price=2000, carton_price=11000, unit_cost=1000, reorder=5, source='Manufactured'))
        self.action('supplier.create', dict(name='Test Supplier', phone=''))
        d = self.state()
        pid = d['products'][0]['id']
        self.action('receipt.create', dict(reference='TEST-RECEIPT', supplier_id=d['suppliers'][0]['id'], product_id=pid, quantity=100, unit_cost=1000))
        return pid

    def sale(self, pid, method='Cash', customer=None, count=1, mode='unit'):
        self.action('sale.create', dict(items=[dict(product_id=pid,count=count,mode=mode)], method=method, customer_id=customer, reference='TEST'))
        return self.state()['sales'][0]['id']

    def test_authentication_and_headers(self):
        self.client.post('/api/logout', json={})
        self.assertEqual(self.client.get('/api/state').status_code,401)
        self.assertEqual(self.client.post('/api/login',json={'username':'owner','password':'wrong'}).status_code,401)
        self.login('owner')
        r=self.client.get('/')
        self.assertEqual(r.status_code,200)
        self.assertIn("script-src 'self'",r.headers['content-security-policy'])
        self.assertEqual(r.headers['x-frame-options'],'DENY')
        r=self.client.post('/api/logout',json={},headers={'origin':'https://invalid.example'})
        self.assertEqual(r.status_code,403)

    def test_duplicate_receipt_is_a_friendly_conflict_and_rolls_back(self):
        pid=self.setup_product()
        supplier=self.state()['suppliers'][0]['id']
        result=self.action('receipt.create',dict(reference='TEST-RECEIPT',supplier_id=supplier,product_id=pid,quantity=7,unit_cost=999),409)
        self.assertIn('already exists',result['detail'])
        self.assertEqual(self.state()['products'][0]['stock'],100)
        self.assertEqual(self.state()['products'][0]['unit_cost'],1000)

    def test_cash_carton_and_oversell_rollback(self):
        pid=self.setup_product()
        self.sale(pid,count=2,mode='carton')
        d=self.state()
        self.assertEqual(d['sales'][0]['subtotal'],22000)
        self.assertEqual(d['products'][0]['stock'],88)
        self.assertEqual(d['items'][0]['quantity'],12)
        before=len(d['sales'])
        self.action('sale.create',dict(items=[dict(product_id=pid,count=89,mode='unit')],method='Cash'),400)
        self.assertEqual(len(self.state()['sales']),before)
        self.assertEqual(self.state()['products'][0]['stock'],88)

    def test_transfer_confirmation_and_repeat_protection(self):
        pid=self.setup_product()
        self.sale(pid,'Transfer',count=4)
        d=self.state()
        self.assertEqual(d['products'][0]['stock'],100)
        self.assertEqual(d['sales'][0]['status'],'Awaiting Verification')
        pay=d['payments'][0]['id']
        self.action('payment.confirm',{'id':pay})
        self.assertEqual(self.state()['products'][0]['stock'],96)
        self.action('payment.confirm',{'id':pay},400)
        self.assertEqual(self.state()['products'][0]['stock'],96)

    def test_rejected_payment_can_be_replaced_without_double_release(self):
        pid=self.setup_product()
        sid=self.sale(pid,'Transfer',count=2)
        payment=self.state()['payments'][0]['id']
        self.action('payment.record',dict(sale_id=sid,amount=4000,method='Cash'),400)
        self.action('payment.reject',dict(id=payment))
        self.action('payment.record',dict(sale_id=sid,amount=4000,method='Cash'))
        self.assertEqual(self.state()['sales'][0]['status'],'Completed')
        self.assertEqual(self.state()['products'][0]['stock'],98)

    def test_credit_approval_and_debt_payment(self):
        pid=self.setup_product()
        self.action('customer.create',dict(name='Test Customer'))
        cid=self.state()['customers'][0]['id']
        sid=self.sale(pid,'Credit',cid,count=3)
        d=self.state()
        self.assertEqual(d['products'][0]['stock'],100)
        self.action('credit.review',dict(id=d['approvals'][0]['id'],approved=True))
        self.assertEqual(self.state()['products'][0]['stock'],97)
        self.action('payment.record',dict(sale_id=sid,amount=2000,method='Cash'))
        self.action('payment.record',dict(sale_id=sid,amount=5000,method='Cash'),400)
        self.assertEqual(sum(p['amount'] for p in self.state()['payments']),2000)

    def test_credit_rejection_keeps_stock(self):
        pid=self.setup_product()
        self.action('customer.create',dict(name='Test Customer'))
        self.sale(pid,'Credit',self.state()['customers'][0]['id'])
        self.action('credit.review',dict(id=self.state()['approvals'][0]['id'],approved=False))
        self.assertEqual(self.state()['sales'][0]['status'],'Cancelled')
        self.assertEqual(self.state()['products'][0]['stock'],100)

    def test_qc_material_consumption_and_rollback(self):
        pid=self.setup_product()
        self.action('product.create',dict(sku='TEST-RAW',name='Test raw material',source='Raw Material',category='Raw Material',pack='Unit',unit_cost=1))
        mid=self.state()['products'][0]['id']
        self.action('batch.create',dict(product_id=pid,target=10,materials=[dict(product_id=mid,quantity=5)]))
        bid=self.state()['batches'][0]['id']
        self.action('batch.submit',dict(id=bid,produced=10,rejected=11),400)
        self.action('batch.submit',dict(id=bid,produced=10,rejected=2))
        self.action('batch.qc',dict(id=bid,approved=True),400)
        self.assertEqual(self.state()['batches'][0]['status'],'Awaiting QC')
        self.action('receipt.create',dict(reference='TEST-RAW-RECEIPT',supplier_id=self.state()['suppliers'][0]['id'],product_id=mid,quantity=5,unit_cost=1))
        self.action('batch.qc',dict(id=bid,approved=True))
        stocks={p['id']:p['stock'] for p in self.state()['products']}
        self.assertEqual(stocks[pid],108)
        self.assertEqual(stocks[mid],0)
        self.action('batch.qc',dict(id=bid,approved=True),400)

    def test_returns_eligibility_limits_and_quarantine(self):
        pid=self.setup_product()
        sid=self.sale(pid,'Transfer')
        self.action('return.create',dict(sale_id=sid,product_id=pid,quantity=1,reason='Test'),400)
        sid=self.sale(pid,count=3)
        self.action('return.create',dict(sale_id=sid,product_id=pid,quantity=4,reason='Test'),400)
        self.action('return.create',dict(sale_id=sid,product_id=pid,quantity=2,reason='Test seal issue'))
        ret=self.state()['returns'][0]
        self.assertEqual(ret['refund_amount'],4000)
        self.action('return.review',dict(id=ret['id'],approved=True))
        self.assertEqual(self.state()['products'][0]['stock'],97)
        self.action('return.create',dict(sale_id=sid,product_id=pid,quantity=2,reason='Test'),400)

    def test_role_permissions_and_session_revocation(self):
        pid=self.setup_product()
        for role in ['sales','finance','operations']:
            self.action('user.create',dict(name=role,username=role,role=role,password='Test-Only-Password-2026'))
        users=self.state()['users']
        for role,denied in [('sales','product.create'),('finance','sale.create'),('operations','expense.create')]:
            self.login(role)
            self.action(denied,{},403)
            self.action('user.create',{},403)
            self.action('credit.review',{},403)
            self.action('return.review',{},403)
            self.action('user.disable',{},403)
            self.assertNotIn('users',self.state())
            self.login('owner')
        target=next(u['id'] for u in users if u['role']=='sales')
        staff_client=TestClient(server.app)
        self.assertEqual(staff_client.post('/api/login',json={'username':'sales','password':'Test-Only-Password-2026'}).status_code,200)
        self.action('user.disable',dict(id=target))
        self.assertEqual(staff_client.get('/api/state').status_code,401)
        staff_client.close()
        self.assertEqual(self.client.post('/api/login',json={'username':'sales','password':'Test-Only-Password-2026'}).status_code,401)
        self.action('user.disable',dict(id=users[0]['id']),400)

if __name__=='__main__':unittest.main(verbosity=2)
