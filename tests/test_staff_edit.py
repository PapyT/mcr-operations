"""Owner staff editing uses disposable databases and existing SIWES fixtures."""
import unittest
from contextlib import closing
import test_interns as fixture
import server
TEMP=fixture.TEMP

class StaffEditTests(unittest.TestCase):
 def setUp(self):self.h=fixture.InternTests();self.h.setUp();self.owner=self.h.owner
 def tearDown(self):self.h.tearDown()
 def details(self,uid):
  with closing(server.connect()) as c:return dict(c.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone())
 def test_edit_name_username_role_preserves_password_and_revokes_sessions(self):
  client,uid=self.h.staff('staff','sales');before=self.details(uid)
  self.h.do(self.owner,'user.update',dict(id=uid,name='Updated Finance Officer',username='new.finance',role='finance',active='1'))
  self.assertEqual(client.get('/api/state').status_code,401)
  self.h.login(client,'staff',TEMP,401);self.h.login(client,'new.finance',TEMP)
  state=client.get('/api/state').json();self.assertEqual(state['user']['role'],'finance');self.assertEqual(state['user']['name'],'Updated Finance Officer')
  self.assertEqual(before['password_hash'],self.details(uid)['password_hash'])
  audit=self.owner.get('/api/state').json()['data']['audit'];event=next(x for x in audit if x['action']=='user.update');self.assertIn('new.finance',event['details']);self.assertNotIn('password_hash',event['details'])
 def test_nonowners_cannot_edit_staff(self):
  for role in ['sales','operations','finance']:
   client,uid=self.h.staff('staff_'+role,role);self.h.do(client,'user.update',{'id':1,'name':'Unauthorized'},403)
  intern,uid=self.h.new_intern();self.h.do(intern,'user.update',{'id':uid,'role':'owner'},403)
 def test_current_owner_can_edit_identity_but_not_remove_own_access(self):
  before=self.details(1)
  self.h.do(self.owner,'user.update',dict(id=1,name='Updated Owner',username='owner.updated',role='owner',active=1))
  state=self.owner.get('/api/state').json();self.assertEqual(state['user']['name'],'Updated Owner')
  self.h.do(self.owner,'user.update',dict(id=1,role='sales'),400)
  self.h.do(self.owner,'user.update',dict(id=1,active=0),400)
  self.assertEqual(before['password_hash'],self.details(1)['password_hash'])
 def test_duplicate_username_and_invalid_input_roll_back(self):
  client,uid=self.h.staff('staff','sales');before=self.details(uid)
  self.h.do(self.owner,'user.update',dict(id=uid,name='Should not persist',username='OWNER',role='finance',active=0),409)
  self.assertEqual(before,self.details(uid))
  self.h.do(self.owner,'user.update',['invalid'],400)
  for payload in [dict(username='contains space'),dict(role='intern'),dict(name=''),dict(active='maybe')]:
   self.h.do(self.owner,'user.update',dict(id=uid,**payload),400)
  self.assertEqual(before,self.details(uid))
 def test_inactive_staff_can_be_reactivated(self):
  client,uid=self.h.staff('staff','sales');self.h.do(self.owner,'user.disable',{'id':uid});self.h.login(client,'staff',TEMP,401)
  self.h.do(self.owner,'user.update',dict(id=uid,name='Reactivated Officer',username='staff',role='sales',active=1));self.h.login(client,'staff',TEMP)
 def test_supervisor_role_and_status_require_reassignment(self):
  client,uid=self.h.staff('supervisor','operations');intern,iid=self.h.new_intern(supervisor=uid)
  self.h.do(self.owner,'user.update',dict(id=uid,role='finance'),400)
  self.h.do(self.owner,'user.update',dict(id=uid,active=0),400)
  self.h.do(self.owner,'user.disable',dict(id=uid),400)
  profile=self.h.profile(supervisor=1);profile['id']=iid;self.h.do(self.owner,'intern.account.update',profile)
  self.h.do(self.owner,'user.update',dict(id=uid,role='finance',active=1))
 def test_intern_identity_edit_retains_placement_history_and_password(self):
  client,uid=self.h.new_intern();rid=self.h.draft(client);before=self.details(uid)
  profile=self.h.profile();profile.update(id=uid,name='Corrected Intern Name',username='intern.updated');self.h.do(self.owner,'intern.account.update',profile)
  self.assertEqual(self.details(uid)['password_hash'],before['password_hash'])
  self.assertEqual(self.details(uid)['role'],'intern');self.assertEqual(client.get('/api/intern/state').status_code,401)
  self.h.login(client,'intern.updated');self.assertEqual(client.get('/api/intern/state').json()['submissions'][0]['id'],rid)
  self.h.do(self.owner,'user.update',dict(id=uid,role='sales'),400)

if __name__=='__main__':unittest.main(verbosity=2)
