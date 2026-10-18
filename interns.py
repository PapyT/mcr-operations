"""SIWES lifecycle, redacted workspace and observational review workflow."""
import csv
import datetime as dt
import io
import json
import re
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path
from fastapi import Request
from fastapi.responses import Response

VERSION = '2026-10-siwes-v1'
SCHEMA = '''
CREATE TABLE IF NOT EXISTS schema_migrations(version TEXT PRIMARY KEY, applied_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS intern_profiles(
 user_id INTEGER PRIMARY KEY REFERENCES users(id), email TEXT NOT NULL DEFAULT '',
 department TEXT NOT NULL CHECK(department IN ('Operations','Analytic & Statistical')),
 supervisor_id INTEGER NOT NULL REFERENCES users(id), start_date TEXT NOT NULL,end_date TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'Active' CHECK(status IN ('Active','Suspended','Expired')),
 allow_export INTEGER NOT NULL DEFAULT 0 CHECK(allow_export IN (0,1)),
 created_at TEXT NOT NULL,updated_at TEXT NOT NULL,CHECK(start_date<=end_date));
CREATE TABLE IF NOT EXISTS intern_submissions(
 id INTEGER PRIMARY KEY,intern_id INTEGER NOT NULL REFERENCES users(id),
 type TEXT NOT NULL CHECK(type IN ('inventory','goods','production','packaging','activity','daily_report','weekly_report')),
 title TEXT NOT NULL,work_date TEXT NOT NULL,body TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'Draft' CHECK(status IN ('Draft','Submitted','Under Review','Approved','Returned','Rejected')),
 revision INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,
 submitted_at TEXT,reviewed_at TEXT,reviewed_by INTEGER REFERENCES users(id));
CREATE TABLE IF NOT EXISTS intern_reviews(
 id INTEGER PRIMARY KEY,submission_id INTEGER NOT NULL REFERENCES intern_submissions(id),
 reviewer_id INTEGER NOT NULL REFERENCES users(id),decision TEXT NOT NULL,
 comment TEXT NOT NULL DEFAULT '',revision INTEGER NOT NULL,created_at TEXT NOT NULL,body_snapshot TEXT NOT NULL DEFAULT '{}',title_snapshot TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS intern_supervisor_idx ON intern_profiles(supervisor_id,status);
CREATE INDEX IF NOT EXISTS intern_submission_queue_idx ON intern_submissions(intern_id,status,work_date);
CREATE INDEX IF NOT EXISTS intern_review_history_idx ON intern_reviews(submission_id,id);
'''

def today():
 return (dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=1)).date()

def migrate(database):
 """Idempotent legacy CHECK-constraint migration; preserve all existing IDs."""
 c=sqlite3.connect(database,timeout=30,isolation_level=None)
 try:
  c.execute('PRAGMA busy_timeout=30000')
  definition=c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone()[0]
  columns=[r[1] for r in c.execute('PRAGMA table_info(users)')]
  needs_role="'intern'" not in definition
  needs_flag='must_change_password' not in columns
  if needs_role or needs_flag:
   backup=Path(database).parent/'backups'/('pre-siwes-'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d-%H%M%S-%f')+'.sqlite3')
   backup.parent.mkdir(exist_ok=True)
   with closing(sqlite3.connect(backup)) as destination:c.backup(destination)
   c.execute('PRAGMA foreign_keys=OFF')
   c.execute('BEGIN IMMEDIATE')
   try:
    if needs_role:
     expected={'id','name','username','password_hash','role','active','created_at','must_change_password'}
     if not set(columns)<=expected:raise RuntimeError('Unknown users columns: review migration before continuing')
     c.execute("CREATE TABLE users_siwes(id INTEGER PRIMARY KEY,name TEXT NOT NULL,username TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN ('owner','sales','operations','finance','intern')),active INTEGER DEFAULT 1,created_at TEXT DEFAULT CURRENT_TIMESTAMP,must_change_password INTEGER NOT NULL DEFAULT 0)")
     names=','.join(columns)
     c.execute('INSERT INTO users_siwes('+names+') SELECT '+names+' FROM users')
     c.execute('DROP TABLE users')
     c.execute('ALTER TABLE users_siwes RENAME TO users')
    elif needs_flag:c.execute('ALTER TABLE users ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0')
    if c.execute('PRAGMA foreign_key_check').fetchall():raise RuntimeError('Foreign-key check failed during SIWES migration')
    c.execute('COMMIT')
   except Exception:c.execute('ROLLBACK');raise
   finally:c.execute('PRAGMA foreign_keys=ON')
  c.executescript(SCHEMA)
  review_columns={r[1] for r in c.execute('PRAGMA table_info(intern_reviews)')}
  for column,default in [('body_snapshot',"'{}'"),('title_snapshot',"''")]:
   if column not in review_columns:c.execute('ALTER TABLE intern_reviews ADD COLUMN '+column+' TEXT NOT NULL DEFAULT '+default)
  c.execute('INSERT OR IGNORE INTO schema_migrations(version,applied_at) VALUES (?,?)',(VERSION,dt.datetime.now(dt.timezone.utc).isoformat()))
 finally:c.close()

def eligible(c,user):
 if user['role']!='intern':return True
 profile=c.execute('SELECT * FROM intern_profiles WHERE user_id=?',(user['id'],)).fetchone()
 day=today().isoformat()
 return bool(profile and profile['status']=='Active' and profile['start_date']<=day<=profile['end_date'])

def as_date(s,value,label):
 try:
  if not isinstance(value,str) or len(value)!=10:raise ValueError()
  return dt.date.fromisoformat(value)
 except (ValueError,TypeError):s.err('Invalid '+label)

def text(s,value,label,maximum=4000,required=False):
 if not isinstance(value,str):s.err('Invalid '+label)
 value=value.strip()
 if len(value)>maximum or (required and not value):s.err(label+' is required or exceeds its length limit')
 return value

def boolean(s,value):
 if value in (True,1,'1','true'):return 1
 if value in (False,0,'0','false'):return 0
 s.err('Invalid yes/no value')

def profile_values(s,c,p):
 email=text(s,p.get('email',''),'Email',254)
 if email and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email):s.err('Enter a valid email address')
 department=p.get('department','Operations')
 if department not in ('Operations','Analytic & Statistical'):s.err('Invalid department')
 supervisor=s.integer(p.get('supervisor_id'),1)
 if not s.row(c,"SELECT id FROM users WHERE id=? AND active=1 AND role IN ('owner','operations')",(supervisor,)):s.err('Choose an active Owner or Operations supervisor')
 start=as_date(s,p.get('start_date'),'placement start date');end=as_date(s,p.get('end_date'),'placement end date')
 if start>end:s.err('Placement end must not precede its start')
 status=p.get('status','Active')
 if status not in ('Active','Suspended','Expired'):s.err('Invalid placement status')
 return email,department,supervisor,start.isoformat(),end.isoformat(),status,boolean(s,p.get('allow_export',False))

def account_username(s,value):
 value=text(s,value,'Username',64,True).lower()
 if not re.fullmatch(r'[a-z0-9_.-]{2,64}',value):s.err('Username must contain 2–64 letters, digits, dots, underscores or hyphens')
 return value

def guard_staff_access(s,c,u,target,role,active):
 if target['id']==u['id'] and (role!='owner' or not active):s.err('You cannot remove your own Owner access')
 if target['role']=='owner' and target['active'] and (role!='owner' or not active):
  if not s.row(c,"SELECT id FROM users WHERE role='owner' AND active=1 AND id!=?",(target['id'],)):s.err('At least one active Owner must remain')
 if (role not in ('owner','operations') or not active) and s.row(c,"SELECT user_id FROM intern_profiles WHERE supervisor_id=? AND end_date>=? AND status!='Expired' LIMIT 1",(target['id'],today().isoformat())):
  s.err('Reassign this staff member’s current intern placements before removing supervisor access')

def account_action(s,c,u,action,p):
 s.require(u,'owner')
 if not isinstance(p,dict):s.err('Invalid account details')
 if action=='intern.account.create':
  name=text(s,p.get('name',''),'Full name',120,True);username=text(s,p.get('username',''),'Username',64,True).lower()
  if not re.fullmatch(r'[a-z0-9_.-]{2,64}',username):s.err('Username must contain 2–64 letters, digits, dots, underscores or hyphens')
  values=profile_values(s,c,p)
  password=p.get('password') or secrets.token_urlsafe(18)
  if not isinstance(password,str) or not 12<=len(password)<=256:s.err('Password must contain 12–256 characters')
  cur=c.execute("INSERT INTO users(name,username,password_hash,role,must_change_password) VALUES (?,?,?,'intern',1)",(name,username,s.hash_password(password)))
  uid=cur.lastrowid
  c.execute('INSERT INTO intern_profiles(user_id,email,department,supervisor_id,start_date,end_date,status,allow_export,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)',(uid,*values,s.now(),s.now()))
  c.execute('UPDATE users SET active=? WHERE id=?',(1 if values[5]=='Active' else 0,uid))
  s.audit(c,u['id'],action,'user',uid,{'supervisor_id':values[2],'start_date':values[3],'end_date':values[4]})
  return {'ok':True,'user_id':uid,'temporary_password':password,'username':username}
 uid=s.integer(p.get('id'),1);target=s.row(c,'SELECT * FROM users WHERE id=?',(uid,))
 if not target:s.err('Account not found',404)
 if action=='user.update':
  if target['role']=='intern' or p.get('role')=='intern':s.err('Use Manage placement to edit an intern account')
  name=text(s,p.get('name',target['name']),'Full name',120,True)
  username=account_username(s,p.get('username',target['username']))
  role=p.get('role',target['role'])
  if role not in ('owner','sales','operations','finance'):s.err('Invalid staff role')
  active=boolean(s,p.get('active',target['active']))
  guard_staff_access(s,c,u,target,role,active)
  previous={k:target[k] for k in ('name','username','role','active')}
  updated={'name':name,'username':username,'role':role,'active':active}
  if previous==updated:return {'ok':True,'changed':False}
  c.execute('UPDATE users SET name=?,username=?,role=?,active=? WHERE id=?',(name,username,role,active,uid))
  if uid!=u['id']:c.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
  s.audit(c,u['id'],action,'user',uid,{'before':previous,'after':updated})
  return {'ok':True,'changed':True}
 if action=='user.password.reset':
  if uid==u['id']:s.err('Use Change password for your own account')
  password=p.get('password') or secrets.token_urlsafe(18)
  if not isinstance(password,str) or not 12<=len(password)<=256:s.err('Password must contain 12–256 characters')
  c.execute('UPDATE users SET password_hash=?,must_change_password=1 WHERE id=?',(s.hash_password(password),uid))
  c.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
  s.audit(c,u['id'],action,'user',uid)
  return {'ok':True,'temporary_password':password,'username':target['username']}
 if action!='intern.account.update' or target['role']!='intern':s.err('Intern account not found',404)
 values=profile_values(s,c,p)
 name=text(s,p.get('name',target['name']),'Full name',120,True)
 username=account_username(s,p.get('username',target['username']))
 c.execute('UPDATE users SET name=?,username=?,active=? WHERE id=?',(name,username,1 if values[5]=='Active' else 0,uid))
 c.execute('UPDATE intern_profiles SET email=?,department=?,supervisor_id=?,start_date=?,end_date=?,status=?,allow_export=?,updated_at=? WHERE user_id=?',(*values,s.now(),uid))
 c.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
 s.audit(c,u['id'],action,'user',uid,{'supervisor_id':values[2],'start_date':values[3],'end_date':values[4],'status':values[5],'allow_export':values[6],'before_identity':{'name':target['name'],'username':target['username']},'after_identity':{'name':name,'username':username}})
 return {'ok':True}

def profile_query(s,c,u):
 where='' if u['role']=='owner' else ' WHERE p.user_id=?' if u['role']=='intern' else ' WHERE p.supervisor_id=?'
 args=() if u['role']=='owner' else (u['id'],)
 result=s.rows(c,'SELECT p.*,u.name,u.username,u.active,supervisor.name supervisor_name FROM intern_profiles p JOIN users u ON u.id=p.user_id JOIN users supervisor ON supervisor.id=p.supervisor_id'+where+' ORDER BY u.name',args)
 for profile in result:
  profile['effective_status']='Expired' if profile['end_date']<today().isoformat() or profile['status']=='Expired' else 'Suspended' if not profile['active'] or profile['status']=='Suspended' else 'Upcoming' if profile['start_date']>today().isoformat() else 'Active'
 return result

def scope(s,c,u,filters):
 clauses=[];args=[]
 if u['role']=='intern':clauses.append('x.intern_id=?');args.append(u['id'])
 elif u['role']=='operations':clauses.append('p.supervisor_id=?');args.append(u['id'])
 elif u['role']!='owner':s.err('This workspace is restricted.',403)
 if u['role']!='intern':clauses.append("x.status!='Draft'")
 if filters.get('intern_id'):
  clauses.append('x.intern_id=?');args.append(s.integer(filters['intern_id'],1))
 if filters.get('type'):
  if filters['type'] not in TYPES:s.err('Invalid submission type')
  clauses.append('x.type=?');args.append(filters['type'])
 if filters.get('status'):
  if filters['status'] not in STATUSES:s.err('Invalid submission status')
  clauses.append('x.status=?');args.append(filters['status'])
 for key,operator in [('from','>='),('to','<=')]:
  if filters.get(key):
   value=as_date(s,filters[key],key+' date').isoformat();clauses.append('x.work_date'+operator+'?');args.append(value)
 if filters.get('from') and filters.get('to') and filters['from']>filters['to']:s.err('Invalid date range')
 return ' AND '.join(clauses) or '1=1',args

TYPES={'inventory','goods','production','packaging','activity','daily_report','weekly_report'}
STATUSES={'Draft','Submitted','Under Review','Approved','Returned','Rejected'}

def submission_rows(s,c,u,filters):
 where,args=scope(s,c,u,filters)
 result=s.rows(c,'SELECT x.*,author.name intern_name,reviewer.name reviewer_name FROM intern_submissions x JOIN intern_profiles p ON p.user_id=x.intern_id JOIN users author ON author.id=x.intern_id LEFT JOIN users reviewer ON reviewer.id=x.reviewed_by WHERE '+where+' ORDER BY x.updated_at DESC,x.id DESC',args)
 for record in result:
  record['body']=json.loads(record['body'])
  record['history']=s.rows(c,'SELECT r.*,u.name reviewer_name FROM intern_reviews r JOIN users u ON u.id=r.reviewer_id WHERE r.submission_id=? ORDER BY r.id',(record['id'],))
  for review in record['history']:review['body_snapshot']=json.loads(review['body_snapshot'])
 return result

def validate_body(s,c,u,p,existing=None):
 kind=p.get('type',existing['type'] if existing else None)
 if kind not in TYPES:s.err('Invalid submission type')
 if existing and kind!=existing['type']:s.err('A submission type cannot be changed')
 title=text(s,p.get('title',''),'Title',160,True)
 work_date=as_date(s,p.get('work_date'),'activity date')
 profile=s.row(c,'SELECT * FROM intern_profiles WHERE user_id=?',(u['id'],))
 if not profile or not profile['start_date']<=work_date.isoformat()<=profile['end_date'] or work_date>today():s.err('Activity date must fall within your placement and cannot be in the future')
 body=p.get('body')
 if not isinstance(body,dict):s.err('Invalid record details')
 result={'notes':text(s,body.get('notes',''),'Description',8000,True)}
 if kind in ('inventory','goods','production','packaging'):
  pid=s.integer(body.get('product_id'),1)
  product=s.row(c,'SELECT * FROM products WHERE id=? AND active=1',(pid,))
  if not product:s.err('Product unavailable')
  result.update(product_id=pid,product_name=product['name'])
  key='counted_quantity' if kind=='inventory' else 'quantity'
  quantity=s.integer(body.get(key),0)
  if quantity>100000000:s.err('Quantity is too large')
  result[key]=quantity
  if kind=='inventory':
   # Preserve the original snapshot when correcting a returned count.
   old=json.loads(existing['body']) if existing else {}
   result['stock_snapshot']=old.get('stock_snapshot',product['stock']) if old.get('product_id')==pid else product['stock']
   result['discrepancy']=quantity-result['stock_snapshot']
 if kind=='goods':
  result['supplier_note']=text(s,body.get('supplier_note',''),'Supplier / delivery reference',300)
 if kind in ('production','packaging'):
  bid=body.get('batch_id')
  if bid not in (None,''):
   batch=s.row(c,'SELECT id,number,product_id FROM batches WHERE id=?',(s.integer(bid,1),))
   if not batch or batch['product_id']!=result['product_id']:s.err('Choose a batch for the selected product')
   result.update(batch_id=batch['id'],batch_number=batch['number'])
 if kind=='production':
  materials=body.get('materials',[])
  if not isinstance(materials,list) or len(materials)>40:s.err('Invalid materials list')
  result['materials']=[];seen=set()
  for item in materials:
   if not isinstance(item,dict):s.err('Invalid material entry')
   mid=s.integer(item.get('product_id'),1);quantity=s.integer(item.get('quantity'),1)
   material=s.row(c,"SELECT id,name FROM products WHERE id=? AND active=1 AND source='Raw Material'",(mid,))
   if not material or mid in seen or quantity>100000000:s.err('Choose distinct raw materials with valid quantities')
   seen.add(mid);result['materials'].append({'product_id':mid,'name':material['name'],'quantity':quantity})
 if kind in ('activity','daily_report','weekly_report'):
  result['category']=text(s,body.get('category','Operations'),'Activity category',100,True)
 if kind=='weekly_report':
  start=as_date(s,body.get('period_start'),'week start');end=as_date(s,body.get('period_end'),'week end')
  if not profile['start_date']<=start.isoformat()<=end.isoformat()<=profile['end_date'] or end>today() or (end-start).days>6:s.err('Choose a reporting period of up to seven days within the placement')
  result.update(period_start=start.isoformat(),period_end=end.isoformat())
 return kind,title,work_date.isoformat(),json.dumps(result)

async def request_object(s,req):
 try: value=await req.json()
 except (ValueError,TypeError):s.err('Invalid JSON request')
 if not isinstance(value,dict):s.err('A JSON object is required')
 return value

def install(s):
 @s.app.post('/api/password/change')
 async def change_password(req:Request):
  s.csrf(req);u=s.auth(req,allow_password_change=True);p=await request_object(s,req)
  old=p.get('current_password');new=p.get('new_password')
  if not isinstance(old,str) or not isinstance(new,str) or not 12<=len(new)<=256 or old==new:s.err('Use a different new password of 12–256 characters')
  with s.transaction() as c:
   target=s.row(c,'SELECT password_hash FROM users WHERE id=?',(u['id'],))
   if not s.verify_password(old,target['password_hash']):s.err('Current password is incorrect',400)
   c.execute('UPDATE users SET password_hash=?,must_change_password=0 WHERE id=?',(s.hash_password(new),u['id']))
   c.execute('DELETE FROM sessions WHERE user_id=?',(u['id'],))
   s.audit(c,u['id'],'password.change','user',u['id'])
  response=s.JSONResponse({'ok':True,'sign_in_required':True});response.delete_cookie('mcr_session',path='/');return response

 @s.app.get('/api/intern/state')
 def workspace(req:Request):
  u=s.auth(req);s.require(u,'intern','owner','operations')
  with closing(s.connect()) as c:
   profiles=profile_query(s,c,u)
   submissions=submission_rows(s,c,u,dict(req.query_params))
   products=s.rows(c,'SELECT id,sku,name,category,pack,unit,carton_size,stock,source FROM products WHERE active=1 ORDER BY name')
   batches=s.rows(c,'SELECT b.id,b.number,b.product_id,p.name product_name,b.target,b.produced,b.rejected,b.status FROM batches b JOIN products p ON p.id=b.product_id ORDER BY b.id DESC LIMIT 200')
   monthly=s.rows(c,"SELECT substr(s.completed_at,1,7) month,SUM(i.quantity) units,COUNT(DISTINCT s.id) transactions FROM sales s JOIN sale_items i ON i.sale_id=s.id WHERE s.status='Completed' GROUP BY substr(s.completed_at,1,7) ORDER BY month")
   categories=s.rows(c,"SELECT p.category,SUM(i.quantity) units FROM sale_items i JOIN sales s ON s.id=i.sale_id JOIN products p ON p.id=i.product_id WHERE s.status='Completed' GROUP BY p.category ORDER BY units DESC")
   supervisors=s.rows(c,"SELECT id,name,role FROM users WHERE active=1 AND role IN ('owner','operations') ORDER BY name") if u['role']=='owner' else []
  return {'user':u,'profiles':profiles,'submissions':submissions,'products':products,'batches':batches,'analytics':{'monthly':monthly,'categories':categories},'supervisors':supervisors,'today':today().isoformat()}

 @s.app.post('/api/intern/action')
 async def submission_action(req:Request):
  s.csrf(req);u=s.auth(req);p=await request_object(s,req);action=p.get('action');payload=p.get('payload')
  if not isinstance(payload,dict):s.err('Invalid submission payload')
  with s.transaction() as c:
   if action in ('create','update','submit'):
    s.require(u,'intern')
    if action=='create':
     kind,title,work_date,body=validate_body(s,c,u,payload)
     cur=c.execute("INSERT INTO intern_submissions(intern_id,type,title,work_date,body,status,created_at,updated_at) VALUES (?,?,?,?,?,'Draft',?,?)",(u['id'],kind,title,work_date,body,s.now(),s.now()));rid=cur.lastrowid
     s.audit(c,u['id'],'intern.draft.create','intern_submission',rid)
     return {'ok':True,'id':rid}
    rid=s.integer(payload.get('id'),1);record=s.row(c,'SELECT * FROM intern_submissions WHERE id=?',(rid,))
    if not record or record['intern_id']!=u['id']:s.err('Submission not found',404)
    if record['status'] not in ('Draft','Returned'):s.err('Only drafts and returned records can be changed',409)
    revision=s.integer(payload.get('revision'),1)
    if revision!=record['revision']:s.err('This record has changed. Refresh before continuing.',409)
    if action=='update':
     kind,title,work_date,body=validate_body(s,c,u,payload,record)
     c.execute('UPDATE intern_submissions SET title=?,work_date=?,body=?,revision=revision+1,updated_at=? WHERE id=?',(title,work_date,body,s.now(),rid))
    else:
     c.execute("UPDATE intern_submissions SET status='Submitted',submitted_at=?,updated_at=?,reviewed_at=NULL,reviewed_by=NULL,revision=revision+1 WHERE id=?",(s.now(),s.now(),rid))
     c.execute("INSERT INTO intern_reviews(submission_id,reviewer_id,decision,comment,revision,created_at,body_snapshot,title_snapshot) VALUES (?,?,'Submitted','',?,?,?,?)",(rid,u['id'],revision+1,s.now(),record['body'],record['title']))
    s.audit(c,u['id'],'intern.'+action,'intern_submission',rid,{'revision':revision+1})
    return {'ok':True,'id':rid}
   if action!='review':s.err('Unknown intern action')
   s.require(u,'owner','operations')
   rid=s.integer(payload.get('id'),1);record=s.row(c,'SELECT x.*,p.supervisor_id FROM intern_submissions x JOIN intern_profiles p ON p.user_id=x.intern_id WHERE x.id=?',(rid,))
   if not record or (u['role']!='owner' and record['supervisor_id']!=u['id']):s.err('Submission not found',404)
   if record['intern_id']==u['id']:s.err('You cannot review your own submission',403)
   if record['status'] not in ('Submitted','Under Review'):s.err('This submission is not awaiting review',409)
   revision=s.integer(payload.get('revision'),1)
   if revision!=record['revision']:s.err('This record has changed. Refresh before continuing.',409)
   decision=payload.get('decision')
   if decision not in ('Under Review','Approved','Returned','Rejected'):s.err('Invalid review decision')
   if decision=='Under Review' and record['status']=='Under Review':s.err('Review is already in progress',409)
   comment=text(s,payload.get('comment',''),'Supervisor feedback',4000,decision!='Under Review')
   c.execute('UPDATE intern_submissions SET status=?,reviewed_by=?,reviewed_at=?,updated_at=?,revision=revision+1 WHERE id=?',(decision,u['id'],s.now(),s.now(),rid))
   c.execute('INSERT INTO intern_reviews(submission_id,reviewer_id,decision,comment,revision,created_at,body_snapshot,title_snapshot) VALUES (?,?,?,?,?,?,?,?)',(rid,u['id'],decision,comment,revision+1,s.now(),record['body'],record['title']))
   s.audit(c,u['id'],'intern.review','intern_submission',rid,{'decision':decision,'revision':revision+1})
   return {'ok':True,'id':rid,'official_posting':False}

 @s.app.get('/api/intern/export')
 def export(req:Request):
  u=s.auth(req);s.require(u,'intern','owner','operations')
  with closing(s.connect()) as c:
   if u['role']=='intern':
    profile=s.row(c,'SELECT allow_export FROM intern_profiles WHERE user_id=?',(u['id'],))
    if not profile or not profile['allow_export']:s.err('Export is not enabled for your placement',403)
   records=submission_rows(s,c,u,dict(req.query_params))
   if u['role']!='intern':records=[r for r in records if r['status']=='Approved']
  output=io.StringIO();writer=csv.writer(output);writer.writerow(['Reference','Intern','Date','Type','Title','Description','Status','Reviewer','Feedback'])
  def safe(v):
   v=str(v or '');return "'"+v if re.match(r'^[=+@\t\r-]',v) else v
  for r in records:
   feedback=' | '.join(h['comment'] for h in r['history'] if h['comment'])
   writer.writerow([safe(x) for x in [r['id'],r['intern_name'],r['work_date'],r['type'],r['title'],r['body']['notes'],r['status'],r['reviewer_name'],feedback]])
  with s.transaction() as c:s.audit(c,u['id'],'intern.export','intern_submission',None,{'records':len(records)})
  return Response('\ufeff'+output.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="MCR_Operational_Activities.csv"'})
