"""SIWES acceptance tests: every database and credential below is disposable."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
import interns
from fastapi.testclient import TestClient

TEMP='Disposable-Temp-Password-2026'
PERSONAL='Disposable-Personal-Password-2026'
class InternTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.original=server.DB;server.DB=Path(self.temp.name)/'test.sqlite3'
  os.environ['MCR_INITIAL_PASSWORD']=TEMP
  self.owner=TestClient(server.app);self.owner.__enter__();self.clients=[]
  self.login(self.owner,'owner',TEMP)
  self.do(self.owner,'product.create',{'sku':'TEST-OIL','name':'Test Oil','category':'Engine Oil','pack':'1 L','source':'Manufactured','unit_cost':3000,'unit_price':5000,'carton_price':55000,'carton_size':12})
  self.pid=self.owner.get('/api/state').json()['data']['products'][0]['id']
 def tearDown(self):
  for c in self.clients:c.close()
  self.owner.__exit__(None,None,None);server.DB=self.original;self.temp.cleanup()
 def client(self):
  c=TestClient(server.app);self.clients.append(c);return c
 def login(self,c,user,password=PERSONAL,expected=200):
  r=c.post('/api/login',json={'username':user,'password':password});self.assertEqual(r.status_code,expected,r.text);return r.json()
 def do(self,c,action,payload,expected=200,intern=False):
  r=c.post('/api/intern/action' if intern else '/api/action',json={'action':action,'payload':payload});self.assertEqual(r.status_code,expected,r.text);return r.json()
 def profile(self,username='intern1',supervisor=1,export=True):
  now=interns.today();return dict(name='Test Intern',username=username,role='intern',email='intern@example.test',department='Analytic & Statistical',supervisor_id=supervisor,start_date=(now-dt.timedelta(days=10)).isoformat(),end_date=(now+dt.timedelta(days=90)).isoformat(),status='Active',allow_export=export,password=TEMP)
 def new_intern(self,username='intern1',supervisor=1,export=True,change=True):
  created=self.do(self.owner,'intern.account.create',self.profile(username,supervisor,export));c=self.client();login=self.login(c,username,TEMP)
  if change:
   r=c.post('/api/password/change',json={'current_password':TEMP,'new_password':PERSONAL});self.assertEqual(r.status_code,200,r.text);self.login(c,username)
  return c,created['user_id']
 def draft(self,c,kind='inventory'):
  return self.do(c,'create',{'type':kind,'title':'Test observation','work_date':interns.today().isoformat(),'body':{'product_id':self.pid,'counted_quantity':7,'quantity':3,'notes':'Observed physical count and recorded learning','category':'Operations','period_start':interns.today().isoformat(),'period_end':interns.today().isoformat(),'materials':[]}},intern=True)['id']
 def record(self,c,id):return next(r for r in c.get('/api/intern/state').json()['submissions'] if r['id']==id)
 def staff(self,username,role='operations'):
  self.do(self.owner,'user.create',dict(name=username,username=username,role=role,password=TEMP));data=self.owner.get('/api/state').json()['data'];id=next(u['id'] for u in data['users'] if u['username']==username);c=self.client();self.login(c,username,TEMP);return c,id
 def test_first_login_gate_change_and_hash_secrecy(self):
  c,uid=self.new_intern(change=False)
  session=c.get('/api/session').json()['user'];self.assertEqual(session['role'],'intern');self.assertEqual(session['must_change_password'],1)
  self.assertEqual(c.get('/api/state').status_code,403);self.assertEqual(c.get('/api/intern/state').status_code,403)
  self.assertEqual(c.post('/api/password/change',json={'current_password':'wrong','new_password':PERSONAL}).status_code,400)
  self.assertEqual(c.post('/api/password/change',json={'current_password':TEMP,'new_password':PERSONAL}).status_code,200)
  self.assertEqual(c.get('/api/intern/state').status_code,401);self.login(c,'intern1',TEMP,401);self.login(c,'intern1')
  response=c.get('/api/intern/state');self.assertEqual(response.status_code,200);self.assertNotIn('password_hash',response.text)
 def test_permissions_and_redacted_state(self):
  c,_=self.new_intern()
  for action in ['product.create','receipt.create','batch.create','batch.submit','batch.qc','sale.create','payment.confirm','payment.record','credit.review','return.create','return.review','user.create','user.disable','expense.create','intern.account.create','intern.account.update','user.password.reset']:
   self.do(c,action,{},403)
  self.assertEqual(c.get('/api/state').status_code,403)
  result=c.get('/api/intern/state').json()
  forbidden={'unit_price','carton_price','unit_cost','subtotal','amount','customers','payments','expenses','audit','password_hash','supplier_name'}
  def check(v):
   if isinstance(v,dict):
    self.assertFalse(set(v)&forbidden)
    for x in v.values():check(x)
   elif isinstance(v,list):
    for x in v:check(x)
  check(result)
  self.assertIn('stock',result['products'][0]);self.assertIn('monthly',result['analytics'])
 def test_every_observation_type_remains_officially_nonposting(self):
  c,_=self.new_intern()
  for kind in interns.TYPES:
   id=self.draft(c,kind);self.do(c,'submit',{'id':id,'revision':1},intern=True)
   self.do(self.owner,'review',{'id':id,'revision':2,'decision':'Approved','comment':'Checked against source records'},intern=True)
  d=self.owner.get('/api/state').json()['data'];self.assertEqual(d['products'][0]['stock'],0);self.assertEqual(d['movements'],[]);self.assertEqual(d['batches'],[])
 def test_return_correct_resubmit_history_and_duplicate_review(self):
  c,_=self.new_intern();id=self.draft(c);self.do(c,'submit',{'id':id,'revision':1},intern=True)
  self.do(self.owner,'review',{'id':id,'revision':2,'decision':'Under Review','comment':''},intern=True)
  self.do(self.owner,'review',{'id':id,'revision':3,'decision':'Returned','comment':'Recount the sealed cartons'},intern=True)
  p={'id':id,'revision':4,'type':'inventory','title':'Corrected count','work_date':interns.today().isoformat(),'body':{'product_id':self.pid,'counted_quantity':9,'notes':'Recount completed'}}
  self.do(c,'update',p,intern=True);self.do(c,'submit',{'id':id,'revision':5},intern=True)
  self.do(self.owner,'review',{'id':id,'revision':6,'decision':'Approved','comment':'Recount verified'},intern=True)
  self.do(self.owner,'review',{'id':id,'revision':6,'decision':'Approved','comment':'Duplicate'},409,True)
  r=self.record(c,id);self.assertEqual(r['status'],'Approved');self.assertEqual(r['body']['counted_quantity'],9);self.assertEqual(len(r['history']),5);self.assertEqual(r['history'][0]['body_snapshot']['counted_quantity'],7);self.assertEqual(r['history'][-1]['body_snapshot']['counted_quantity'],9)
  self.do(c,'update',p,409,True)
 def test_cross_intern_ownership_and_self_review_denied(self):
  a,_=self.new_intern('intern1');b,_=self.new_intern('intern2');id=self.draft(a)
  self.assertEqual(b.get('/api/intern/state').json()['submissions'],[])
  self.do(b,'submit',{'id':id,'revision':1},404,True)
  self.do(a,'review',{'id':id,'revision':1,'decision':'Approved','comment':'Self'},403,True)
 def test_assigned_supervisor_and_reassignment(self):
  ops,oid=self.staff('supervisor');other,otherid=self.staff('otherops');c,uid=self.new_intern(supervisor=oid);id=self.draft(c);self.do(c,'submit',{'id':id,'revision':1},intern=True)
  self.assertEqual(len(ops.get('/api/intern/state').json()['submissions']),1);self.assertEqual(other.get('/api/intern/state').json()['submissions'],[])
  self.do(other,'review',{'id':id,'revision':2,'decision':'Approved','comment':'Wrong reviewer'},404,True)
  p=self.profile(supervisor=otherid);p['id']=uid;self.do(self.owner,'intern.account.update',p)
  self.assertEqual(c.get('/api/intern/state').status_code,401)
  self.assertEqual(ops.get('/api/intern/state').json()['submissions'],[])
  self.do(other,'review',{'id':id,'revision':2,'decision':'Approved','comment':'Checked'},intern=True)
 def test_expiry_suspension_and_extension(self):
  c,uid=self.new_intern();p=self.profile();p['id']=uid;p['end_date']=(interns.today()-dt.timedelta(days=1)).isoformat();self.do(self.owner,'intern.account.update',p)
  self.assertEqual(c.get('/api/intern/state').status_code,401);self.login(c,'intern1',expected=403)
  self.assertEqual(self.owner.get('/api/state').json()['data']['intern_profiles'][0]['effective_status'],'Expired')
  p['end_date']=(interns.today()+dt.timedelta(days=30)).isoformat();p['status']='Active';self.do(self.owner,'intern.account.update',p);self.login(c,'intern1')
  p['status']='Suspended';self.do(self.owner,'intern.account.update',p);self.login(c,'intern1',expected=401)
 def test_calendar_expiry_revokes_existing_session(self):
  c,uid=self.new_intern()
  with server.transaction() as db:db.execute('UPDATE intern_profiles SET end_date=? WHERE user_id=?',((interns.today()-dt.timedelta(days=1)).isoformat(),uid))
  self.assertEqual(c.get('/api/intern/state').status_code,401)
 def test_admin_reset_forces_change_and_preserves_role(self):
  c,uid=self.new_intern();r=self.do(self.owner,'user.password.reset',{'id':uid});self.assertGreaterEqual(len(r['temporary_password']),12)
  self.assertEqual(c.get('/api/intern/state').status_code,401);self.login(c,'intern1',r['temporary_password']);self.assertEqual(c.get('/api/intern/state').status_code,403)
  state=c.get('/api/session').json();self.assertEqual(state['user']['role'],'intern')
  self.assertNotIn(r['temporary_password'],self.owner.get('/api/state').text)
 def test_exports_ownership_scope_and_csv_injection(self):
  c,uid=self.new_intern(export=False);self.draft(c);self.assertEqual(c.get('/api/intern/export').status_code,403)
  p=self.profile(export=True);p['id']=uid;self.do(self.owner,'intern.account.update',p);self.login(c,'intern1');id=self.draft(c,'activity')
  self.do(c,'update',{'id':id,'revision':1,'type':'activity','title':'=formula','work_date':interns.today().isoformat(),'body':{'notes':'Learning','category':'Operations'}},intern=True)
  exported=c.get('/api/intern/export');self.assertEqual(exported.status_code,200);self.assertIn("'=formula",exported.text)
  self.assertNotIn('Test observation',self.owner.get('/api/intern/export').text)
  self.do(c,'submit',{'id':id,'revision':2},intern=True);self.do(self.owner,'review',{'id':id,'revision':3,'decision':'Approved','comment':'Checked'},intern=True)
  self.assertIn("'=formula",self.owner.get('/api/intern/export').text)
 def test_validation_and_filters(self):
  ops,oid=self.staff('financeuser','finance');p=self.profile(supervisor=oid);self.do(self.owner,'intern.account.create',p,400)
  c,_=self.new_intern();id=self.draft(c)
  self.assertEqual(c.get('/api/intern/state?status=Approved').json()['submissions'],[])
  self.assertEqual(c.get('/api/intern/state?type=arbitrary').status_code,400)
  self.do(c,'submit',{'id':id,'revision':99},409,True)
  self.do(c,'create',{'type':'inventory','title':'Invalid','work_date':(interns.today()+dt.timedelta(days=1)).isoformat(),'body':{'product_id':self.pid,'counted_quantity':1,'notes':'Future'}},400,True)
 def test_invalid_payloads_and_future_placement_are_rejected(self):
  c,uid=self.new_intern()
  self.assertEqual(c.post('/api/intern/action',json=[]).status_code,400)
  self.assertEqual(c.post('/api/intern/action',json={'action':'create','payload':[]}).status_code,400)
  self.assertEqual(c.post('/api/password/change',json=[]).status_code,400)
  p=self.profile();p['id']=uid;p['start_date']=(interns.today()+dt.timedelta(days=1)).isoformat();self.do(self.owner,'intern.account.update',p)
  self.login(c,'intern1',expected=403)
 def test_audit_records_significant_actions_without_secrets(self):
  c,uid=self.new_intern();id=self.draft(c);self.do(c,'submit',{'id':id,'revision':1},intern=True);self.do(self.owner,'review',{'id':id,'revision':2,'decision':'Rejected','comment':'Unverifiable observation'},intern=True)
  audit=self.owner.get('/api/state').json()['data']['audit'];actions={x['action'] for x in audit}
  self.assertTrue({'intern.account.create','password.change','intern.draft.create','intern.submit','intern.review'}<=actions)
  self.assertNotIn(TEMP,json.dumps(audit));self.assertNotIn(PERSONAL,json.dumps(audit))

class LegacyMigrationTests(unittest.TestCase):
 def test_role_constraint_migration_preserves_records_and_is_idempotent(self):
  import ast
  with tempfile.TemporaryDirectory() as directory:
   path=Path(directory)/'legacy.sqlite3'
   # Reproduce the original MVP users constraint and a referencing business table.
   with closing(sqlite3.connect(path)) as c:
    c.execute("CREATE TABLE users(id INTEGER PRIMARY KEY,name TEXT NOT NULL,username TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN ('owner','sales','operations','finance')),active INTEGER DEFAULT 1,created_at TEXT DEFAULT CURRENT_TIMESTAMP)")
    c.execute("INSERT INTO users(id,name,username,password_hash,role) VALUES (1,'Owner','owner','keep-this-hash','owner')")
    c.execute('CREATE TABLE existing_sale(id INTEGER PRIMARY KEY,created_by INTEGER REFERENCES users(id),amount INTEGER)');c.execute('INSERT INTO existing_sale VALUES (8,1,12345)');c.commit()
   interns.migrate(path);interns.migrate(path)
   with closing(sqlite3.connect(path)) as c:
    self.assertEqual(c.execute('SELECT password_hash FROM users WHERE id=1').fetchone()[0],'keep-this-hash')
    self.assertEqual(c.execute('SELECT * FROM existing_sale').fetchone(),(8,1,12345));self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])
    self.assertEqual(c.execute('SELECT COUNT(*) FROM schema_migrations').fetchone()[0],1)
    c.execute("INSERT INTO users(name,username,password_hash,role) VALUES ('Intern','intern','hashed','intern')");c.commit()
   self.assertEqual(len(list((Path(directory)/'backups').glob('*.sqlite3'))),1)

if __name__=='__main__':unittest.main(verbosity=2)
