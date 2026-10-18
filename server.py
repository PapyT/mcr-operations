"""MCR Operations MVP. Local/private deployment with SQLite and server-side authorization."""
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from contextlib import contextmanager, closing
from pathlib import Path
import os, sqlite3, hashlib, secrets, hmac, json, datetime, time, sys
import interns

ROOT=Path(__file__).resolve().parent
DB=Path(os.environ.get('MCR_DB',ROOT/'mcr.sqlite3'))
app=FastAPI(title='MCR Operations MVP', docs_url=None,redoc_url=None)

SCHEMA='''
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,name TEXT NOT NULL,username TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN ('owner','sales','operations','finance','intern')),active INTEGER DEFAULT 1,created_at TEXT DEFAULT CURRENT_TIMESTAMP,must_change_password INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY,sku TEXT UNIQUE NOT NULL,name TEXT NOT NULL,category TEXT NOT NULL,pack TEXT NOT NULL,unit TEXT NOT NULL DEFAULT 'bottle',carton_size INTEGER NOT NULL DEFAULT 1 CHECK(carton_size>0),unit_price INTEGER NOT NULL CHECK(unit_price>=0),carton_price INTEGER NOT NULL CHECK(carton_price>=0),unit_cost INTEGER NOT NULL CHECK(unit_cost>=0),stock INTEGER NOT NULL DEFAULT 0 CHECK(stock>=0),reorder INTEGER NOT NULL DEFAULT 10,source TEXT NOT NULL DEFAULT 'Manufactured',active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY,name TEXT NOT NULL,phone TEXT DEFAULT '',type TEXT DEFAULT 'Retail',created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS suppliers(id INTEGER PRIMARY KEY,name TEXT NOT NULL,phone TEXT DEFAULT '',created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS sales(id INTEGER PRIMARY KEY,number TEXT UNIQUE NOT NULL,customer_id INTEGER REFERENCES customers(id),customer_name TEXT NOT NULL,status TEXT NOT NULL,subtotal INTEGER NOT NULL DEFAULT 0,created_by INTEGER REFERENCES users(id),created_at TEXT DEFAULT CURRENT_TIMESTAMP,completed_at TEXT);
CREATE TABLE IF NOT EXISTS sale_items(id INTEGER PRIMARY KEY,sale_id INTEGER NOT NULL REFERENCES sales(id),product_id INTEGER NOT NULL REFERENCES products(id),sku TEXT NOT NULL,name TEXT NOT NULL,quantity INTEGER NOT NULL CHECK(quantity>0),package_type TEXT NOT NULL,unit_price INTEGER NOT NULL,unit_cost INTEGER NOT NULL,line_total INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY,sale_id INTEGER NOT NULL REFERENCES sales(id),amount INTEGER NOT NULL CHECK(amount>0),method TEXT NOT NULL,status TEXT NOT NULL,reference TEXT DEFAULT '',created_by INTEGER REFERENCES users(id),verified_by INTEGER REFERENCES users(id),created_at TEXT DEFAULT CURRENT_TIMESTAMP,verified_at TEXT);
CREATE TABLE IF NOT EXISTS approvals(id INTEGER PRIMARY KEY,kind TEXT NOT NULL,entity_id INTEGER NOT NULL,status TEXT NOT NULL DEFAULT 'Pending',requested_by INTEGER REFERENCES users(id),reviewed_by INTEGER REFERENCES users(id),notes TEXT DEFAULT '',created_at TEXT DEFAULT CURRENT_TIMESTAMP,reviewed_at TEXT);
CREATE TABLE IF NOT EXISTS batches(id INTEGER PRIMARY KEY,number TEXT UNIQUE NOT NULL,product_id INTEGER REFERENCES products(id),target INTEGER NOT NULL,produced INTEGER DEFAULT 0,rejected INTEGER DEFAULT 0,material_notes TEXT DEFAULT '',status TEXT DEFAULT 'Draft',created_by INTEGER REFERENCES users(id),qc_by INTEGER REFERENCES users(id),created_at TEXT DEFAULT CURRENT_TIMESTAMP,closed_at TEXT);
CREATE TABLE IF NOT EXISTS batch_materials(id INTEGER PRIMARY KEY,batch_id INTEGER NOT NULL REFERENCES batches(id),product_id INTEGER NOT NULL REFERENCES products(id),quantity INTEGER NOT NULL CHECK(quantity>0));
CREATE TABLE IF NOT EXISTS stock_movements(id INTEGER PRIMARY KEY,product_id INTEGER REFERENCES products(id),quantity INTEGER NOT NULL,type TEXT NOT NULL,reference TEXT NOT NULL,notes TEXT DEFAULT '',user_id INTEGER REFERENCES users(id),created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS receipts(id INTEGER PRIMARY KEY,reference TEXT UNIQUE NOT NULL,supplier_id INTEGER REFERENCES suppliers(id),product_id INTEGER REFERENCES products(id),quantity INTEGER NOT NULL CHECK(quantity>0),unit_cost INTEGER NOT NULL,created_by INTEGER REFERENCES users(id),created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS expenses(id INTEGER PRIMARY KEY,category TEXT NOT NULL,description TEXT NOT NULL,amount INTEGER NOT NULL CHECK(amount>0),created_by INTEGER REFERENCES users(id),created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS returns(id INTEGER PRIMARY KEY,sale_id INTEGER NOT NULL REFERENCES sales(id),product_id INTEGER NOT NULL REFERENCES products(id),quantity INTEGER NOT NULL,reason TEXT NOT NULL,status TEXT DEFAULT 'Pending',refund_amount INTEGER NOT NULL DEFAULT 0,created_by INTEGER REFERENCES users(id),reviewed_by INTEGER REFERENCES users(id),created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,actor_id INTEGER,action TEXT NOT NULL,entity TEXT NOT NULL,entity_id INTEGER,details TEXT DEFAULT '{}',created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE UNIQUE INDEX IF NOT EXISTS pending_approval_unique ON approvals(kind,entity_id) WHERE status='Pending';
'''

@app.exception_handler(sqlite3.IntegrityError)
async def integrity_error(req:Request, exc:sqlite3.IntegrityError):
 message=str(exc)
 if 'UNIQUE constraint' in message:
  return JSONResponse({'detail':'A record with this SKU, username or receipt reference already exists.'},status_code=409)
 return JSONResponse({'detail':'Record validation failed. Check the values and linked records.'},status_code=400)

if os.environ.get('TURSO_DATABASE_URL'):
 from turso_serverless import IntegrityError as CloudIntegrityError
 app.add_exception_handler(CloudIntegrityError,integrity_error)

def now(): return datetime.datetime.now(datetime.timezone.utc).isoformat()
def hash_password(p):
 salt=secrets.token_bytes(16)
 return salt.hex()+':'+hashlib.pbkdf2_hmac('sha256',p.encode(),salt,260000).hex()
def verify_password(p, stored):
 try:
  salt,digest=stored.split(':'); return hmac.compare_digest(hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(salt),260000),bytes.fromhex(digest))
 except Exception:return False

def connect():
 if os.environ.get('TURSO_DATABASE_URL'):
  from cloud_db import connect as cloud_connect
  return cloud_connect()
 if os.environ.get('VERCEL'):
  raise RuntimeError('A durable Turso database is required on Vercel')
 c=sqlite3.connect(DB,timeout=15,isolation_level=None)
 c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON');c.execute('PRAGMA busy_timeout=15000')
 return c
@contextmanager
def transaction():
 c=connect()
 try:
  c.execute('BEGIN IMMEDIATE');yield c;c.execute('COMMIT')
 except Exception:
  c.execute('ROLLBACK');raise
 finally:c.close()
def row(c,q,args=()):
 r=c.execute(q,args).fetchone();return dict(r) if r else None
def rows(c,q,args=()):return [dict(x) for x in c.execute(q,args).fetchall()]
def audit(c,user,action,entity,entity_id,details=None):c.execute('INSERT INTO audit(actor_id,action,entity,entity_id,details) VALUES (?,?,?,?,?)',(user,action,entity,entity_id,json.dumps(details or {})))
def err(msg,status=400):raise HTTPException(status_code=status,detail=msg)
def require(user,*roles):
 if user['role'] not in roles:err('Your role is not permitted to do this.',403)
def integer(v,minimum=0):
 if isinstance(v,bool):err('Invalid quantity or amount')
 try:
  n=int(v)
  if str(n)!=str(v).strip() and not isinstance(v,int):err('Whole-number value required')
 except:err('Whole-number value required')
 if n<minimum:err('Value is below minimum')
 return n

def init():
 if os.environ.get('TURSO_DATABASE_URL'):
  with closing(connect()) as c:
   version=row(c,'SELECT version FROM schema_migrations WHERE version=?',(interns.VERSION,))
   if not version or not row(c,'SELECT id FROM users LIMIT 1'):
    raise RuntimeError('Import the existing database before serving this deployment')
  return
 if os.environ.get('VERCEL'):
  raise RuntimeError('A durable Turso database is required on Vercel')
 DB.parent.mkdir(parents=True,exist_ok=True)
 with closing(connect()) as c:
  c.executescript(SCHEMA)
  interns.migrate(DB)
  if not row(c,'SELECT id FROM users LIMIT 1'):
   pwd=os.environ.get('MCR_INITIAL_PASSWORD')
   if not pwd or len(pwd)<12: raise RuntimeError('Set MCR_INITIAL_PASSWORD to a strong password (at least 12 characters) before first start.')
   c.execute('INSERT INTO users(name,username,password_hash,role) VALUES (?,?,?,?)',('Business Owner','owner',hash_password(pwd),'owner'))

@app.on_event('startup')
def startup():init()
@app.middleware('http')
async def add_headers(request:Request, call_next):
 r=await call_next(request)
 for k,v in {'X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Referrer-Policy':'no-referrer','Cache-Control':'no-store','Content-Security-Policy':"default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'"}.items():r.headers[k]=v
 return r

def session_user(req):
 token=req.cookies.get('mcr_session')
 if not token:return None
 with closing(connect()) as c:
  user=row(c,"SELECT u.id,u.name,u.username,u.role,u.must_change_password FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires>? AND u.active=1",(hashlib.sha256(token.encode()).hexdigest(),int(time.time())))
  return user if user and interns.eligible(c,user) else None

def auth(req,allow_password_change=False):
 u=session_user(req)
 if not u:err('Please sign in.',401)
 if u.get('must_change_password') and not allow_password_change:err('Change your temporary password before accessing the workspace.',403)
 return u

def csrf(req):
 origin=req.headers.get('origin');host=req.headers.get('host')
 if origin:
  from urllib.parse import urlparse
  parsed=urlparse(origin)
  if parsed.netloc!=host:err('Invalid request origin.',403)

@app.get('/')
def home():return FileResponse(ROOT/'static'/'index.html')
@app.get('/static/{name}')
def asset(name:str):
 if name not in ['app.js','intern.js','styles.css','favicon.svg']:err('Not found',404)
 return FileResponse(ROOT/'static'/name)
@app.get('/api/session')
def session(req:Request):return {'user':session_user(req)}
@app.post('/api/login')
async def login(req:Request):
 csrf(req);d=await req.json();name=str(d.get('username','')).strip().lower();password=str(d.get('password',''))
 with closing(connect()) as c:u=row(c,'SELECT * FROM users WHERE username=? AND active=1',(name,))
 if not u or not verify_password(password,u['password_hash']):err('Incorrect username or password',401)
 with closing(connect()) as c:
  if not interns.eligible(c,u):err('This placement is inactive, has not started or has expired. Contact your supervisor.',403)
 token=secrets.token_urlsafe(40)
 with transaction() as c:
  c.execute('INSERT INTO sessions(token_hash,user_id,expires) VALUES (?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),u['id'],int(time.time())+8*3600))
 r=JSONResponse({'user':{k:u[k] for k in ('id','name','username','role','must_change_password')}})
 r.set_cookie('mcr_session',token,max_age=28800,httponly=True,samesite='strict',secure=req.url.scheme=='https',path='/')
 return r
@app.post('/api/logout')
async def logout(req:Request):
 csrf(req);tok=req.cookies.get('mcr_session')
 if tok:
  with transaction() as c:c.execute('DELETE FROM sessions WHERE token_hash=?',(hashlib.sha256(tok.encode()).hexdigest(),))
 r=JSONResponse({'ok':True});r.delete_cookie('mcr_session');return r
@app.get('/api/state')
def state(req:Request):
 u=auth(req)
 require(u,'owner','sales','operations','finance')
 with closing(connect()) as c:
  data={
  'products':rows(c,'SELECT * FROM products WHERE active=1 ORDER BY id DESC'),
  'customers':rows(c,'SELECT * FROM customers ORDER BY id DESC'),
  'suppliers':rows(c,'SELECT * FROM suppliers ORDER BY id DESC'),
  'sales':rows(c,'SELECT * FROM sales ORDER BY id DESC'),
  'items':rows(c,'SELECT * FROM sale_items ORDER BY id DESC'),
  'payments':rows(c,'SELECT * FROM payments ORDER BY id DESC'),
  'approvals':rows(c,'SELECT * FROM approvals ORDER BY id DESC'),
  'batches':rows(c,'SELECT b.*,p.name product_name FROM batches b JOIN products p ON p.id=b.product_id ORDER BY b.id DESC'),
  'receipts':rows(c,'SELECT r.*,p.name product_name,s.name supplier_name FROM receipts r LEFT JOIN products p ON p.id=r.product_id LEFT JOIN suppliers s ON s.id=r.supplier_id ORDER BY r.id DESC'),
  'expenses':rows(c,'SELECT * FROM expenses ORDER BY id DESC'),
  'returns':rows(c,'SELECT * FROM returns ORDER BY id DESC'),
  'batch_materials':rows(c,'SELECT * FROM batch_materials ORDER BY id DESC'),
  'movements':rows(c,'SELECT m.*,p.name product_name FROM stock_movements m JOIN products p ON p.id=m.product_id ORDER BY m.id DESC')}
  if u['role']=='sales':
   for key in ('expenses','receipts','batches','batch_materials','movements','suppliers'):data[key]=[]
  if u['role']=='operations':
   for key in ('expenses','payments','approvals'):data[key]=[]
  if u['role']=='owner':
   data['users']=rows(c,'SELECT id,name,username,role,active,created_at,must_change_password FROM users ORDER BY id')
   data['intern_profiles']=interns.profile_query(sys.modules[__name__],c,u)
   data['supervisors']=rows(c,"SELECT id,name,role FROM users WHERE active=1 AND role IN ('owner','operations') ORDER BY name")
  if u['role'] in ('owner','finance'):data['audit']=rows(c,'SELECT a.*,u.name actor_name FROM audit a LEFT JOIN users u ON a.actor_id=u.id ORDER BY a.id DESC')
  return {'user':u,'data':data}
@app.post('/api/action')
async def action(req:Request):
 csrf(req);u=auth(req);d=await req.json();op=d.get('action');p=d.get('payload') or {};uid=u['id']
 with transaction() as c:
  if op in ('intern.account.create','intern.account.update','user.password.reset','user.update'):
   return interns.account_action(sys.modules[__name__],c,u,op,p)
  if op=='product.create':
   require(u,'owner','operations');sku=str(p.get('sku','')).strip().upper();name=str(p.get('name','')).strip()
   if not sku or not name:err('SKU and name required')
   vals=(sku,name,str(p.get('category','Engine Oil')),str(p.get('pack','')),str(p.get('unit','bottle')),integer(p.get('carton_size',1),1),integer(p.get('unit_price',0)),integer(p.get('carton_price',0)),integer(p.get('unit_cost',0)),integer(p.get('reorder',10)),str(p.get('source','Manufactured')))
   cur=c.execute('INSERT INTO products(sku,name,category,pack,unit,carton_size,unit_price,carton_price,unit_cost,reorder,source) VALUES (?,?,?,?,?,?,?,?,?,?,?)',vals);audit(c,uid,op,'product',cur.lastrowid)
  elif op=='customer.create':
   require(u,'owner','sales','finance');name=str(p.get('name','')).strip()
   if not name:err('Customer name required')
   cur=c.execute('INSERT INTO customers(name,phone,type) VALUES (?,?,?)',(name,str(p.get('phone','')),str(p.get('type','Retail'))));audit(c,uid,op,'customer',cur.lastrowid)
  elif op=='supplier.create':
   require(u,'owner','operations');name=str(p.get('name','')).strip()
   if not name:err('Supplier name required')
   cur=c.execute('INSERT INTO suppliers(name,phone) VALUES (?,?)',(name,str(p.get('phone',''))));audit(c,uid,op,'supplier',cur.lastrowid)
  elif op=='receipt.create':
   require(u,'owner','operations');pid=integer(p.get('product_id'),1);qty=integer(p.get('quantity'),1);cost=integer(p.get('unit_cost'));ref=str(p.get('reference','')).strip()
   prod=row(c,'SELECT * FROM products WHERE id=?',(pid,))
   if not prod:err('Product unavailable')
   if not ref:err('Supplier receipt reference required')
   sid=integer(p.get('supplier_id'),1)
   if not row(c,'SELECT id FROM suppliers WHERE id=?',(sid,)):err('Supplier not found')
   cur=c.execute('INSERT INTO receipts(reference,supplier_id,product_id,quantity,unit_cost,created_by) VALUES (?,?,?,?,?,?)',(ref,sid,pid,qty,cost,uid))
   c.execute('UPDATE products SET stock=stock+?,unit_cost=? WHERE id=?',(qty,cost,pid));c.execute('INSERT INTO stock_movements(product_id,quantity,type,reference,user_id) VALUES (?,?,?,?,?)',(pid,qty,'Goods receipt',ref,uid));audit(c,uid,op,'receipt',cur.lastrowid)
  elif op=='sale.create':
   require(u,'owner','sales');items=p.get('items') or []
   if not isinstance(items,list) or not items or len(items)>60:err('Add products to the sale')
   customer_id=p.get('customer_id');customer=None
   if customer_id:
    customer=row(c,'SELECT * FROM customers WHERE id=?',(integer(customer_id,1),))
    if not customer:err('Customer not found')
   method=str(p.get('method','Cash'))
   if method not in ['Cash','Transfer','POS','Credit']:err('Invalid payment method')
   if method=='Credit' and not customer:err('Registered customer required for credit')
   lines=[];total=0;needed={}
   for x in items:
    prod=row(c,'SELECT * FROM products WHERE id=? AND active=1',(integer(x.get('product_id'),1),))
    if not prod:err('Unavailable product')
    n=integer(x.get('count'),1);mode=x.get('mode','unit')
    if mode not in ['unit','carton']:err('Invalid selling unit')
    q=n*(prod['carton_size'] if mode=='carton' else 1);needed[prod['id']]=needed.get(prod['id'],0)+q
    price=prod['carton_price'] if mode=='carton' else prod['unit_price']
    if price<=0:err('Product pricing not configured')
    lines.append((prod,q,mode,n,price));total+=price*n
   for pid,q in needed.items():
    prod=row(c,'SELECT stock,name FROM products WHERE id=?',(pid,))
    if prod['stock']<q:err(f'Insufficient stock for {prod["name"]}')
   number='MCR-'+datetime.datetime.now().strftime('%Y%m%d')+'-'+secrets.token_hex(3).upper()
   status='Awaiting Credit Approval' if method=='Credit' else ('Awaiting Verification' if method in ['Transfer','POS'] else 'Completed')
   cur=c.execute('INSERT INTO sales(number,customer_id,customer_name,status,subtotal,created_by,completed_at) VALUES (?,?,?,?,?,?,?)',(number,customer['id'] if customer else None,customer['name'] if customer else 'Walk-in Customer',status,total,uid,now() if status=='Completed' else None));sid=cur.lastrowid
   for prod,q,mode,n,price in lines:c.execute('INSERT INTO sale_items(sale_id,product_id,sku,name,quantity,package_type,unit_price,unit_cost,line_total) VALUES (?,?,?,?,?,?,?,?,?)',(sid,prod['id'],prod['sku'],prod['name'],q,mode,price,prod['unit_cost'],price*n))
   if method=='Credit':c.execute('INSERT INTO approvals(kind,entity_id,requested_by) VALUES (?,?,?)',('Credit sale',sid,uid))
   else:
    pstatus='Confirmed' if method=='Cash' else 'Pending'
    c.execute('INSERT INTO payments(sale_id,amount,method,status,reference,created_by,verified_by,verified_at) VALUES (?,?,?,?,?,?,?,?)',(sid,total,method,pstatus,str(p.get('reference','')).strip(),uid,uid if pstatus=='Confirmed' else None,now() if pstatus=='Confirmed' else None))
   if status=='Completed':release_sale(c,sid,uid)
   audit(c,uid,op,'sale',sid,{'total':total,'status':status});return {'ok':True,'sale_number':number}
  elif op=='payment.confirm':
   require(u,'owner','finance');pay=row(c,'SELECT * FROM payments WHERE id=?',(integer(p.get('id'),1),))
   if not pay or pay['status']!='Pending':err('Pending payment not found')
   c.execute("UPDATE payments SET status='Confirmed',verified_by=?,verified_at=? WHERE id=?",(uid,now(),pay['id']))
   update_sale_if_paid(c,pay['sale_id'],uid);audit(c,uid,op,'payment',pay['id'])
  elif op=='payment.reject':
   require(u,'owner','finance');pay=row(c,'SELECT * FROM payments WHERE id=?',(integer(p.get('id'),1),))
   if not pay or pay['status']!='Pending':err('Pending payment not found')
   c.execute("UPDATE payments SET status='Rejected',verified_by=?,verified_at=? WHERE id=?",(uid,now(),pay['id']))
   audit(c,uid,op,'payment',pay['id'])
  elif op=='credit.review':
   require(u,'owner');approved=bool(p.get('approved'));aid=integer(p.get('id'),1)
   ap=row(c,"SELECT * FROM approvals WHERE id=? AND kind='Credit sale' AND status='Pending'",(aid,))
   if not ap:err('Pending credit request not found')
   sale=row(c,'SELECT * FROM sales WHERE id=?',(ap['entity_id'],))
   if not sale or sale['status']!='Awaiting Credit Approval':err('Credit sale is no longer awaiting approval')
   c.execute('UPDATE approvals SET status=?,reviewed_by=?,reviewed_at=? WHERE id=?',('Approved' if approved else 'Rejected',uid,now(),aid))
   if approved:
    ensure_stock(c,sale['id']);c.execute("UPDATE sales SET status='Completed',completed_at=? WHERE id=?",(now(),sale['id']));release_sale(c,sale['id'],uid)
   else:c.execute("UPDATE sales SET status='Cancelled' WHERE id=?",(sale['id'],))
   audit(c,uid,op,'approval',aid,{'approved':approved})
  elif op=='payment.record':
   require(u,'owner','sales','finance');sid=integer(p.get('sale_id'),1);amount=integer(p.get('amount'),1);method=str(p.get('method','Cash'))
   if method not in ('Cash','Transfer','POS'):err('Invalid method')
   sale=row(c,'SELECT * FROM sales WHERE id=?',(sid,))
   if not sale or sale['status'] in ('Cancelled','Awaiting Credit Approval'):err('Sale unavailable')
   paid=row(c,"SELECT COALESCE(SUM(amount),0) a FROM payments WHERE sale_id=? AND status IN ('Confirmed','Pending')",(sid,))['a']
   if amount>sale['subtotal']-paid:err('Payment exceeds outstanding amount, including pending payments')
   confirmed=method=='Cash'
   cur=c.execute('INSERT INTO payments(sale_id,amount,method,status,reference,created_by,verified_by,verified_at) VALUES (?,?,?,?,?,?,?,?)',(sid,amount,method,'Confirmed' if confirmed else 'Pending',str(p.get('reference','')),uid,uid if confirmed else None,now() if confirmed else None))
   update_sale_if_paid(c,sid,uid);audit(c,uid,op,'payment',cur.lastrowid)
  elif op=='batch.create':
   require(u,'owner','operations');pid=integer(p.get('product_id'),1);target=integer(p.get('target'),1)
   prod=row(c,'SELECT * FROM products WHERE id=?',(pid,))
   if not prod:err('Product not found')
   number='BCH-'+datetime.datetime.now().strftime('%y%m%d')+'-'+secrets.token_hex(2).upper()
   cur=c.execute('INSERT INTO batches(number,product_id,target,material_notes,created_by,status) VALUES (?,?,?,?,?,?)',(number,pid,target,str(p.get('material_notes','')),uid,'In Progress'))
   materials=p.get('materials') or []
   if not isinstance(materials,list):err('Invalid materials list')
   for item in materials:
    mid=integer(item.get('product_id'),1);qty=integer(item.get('quantity'),1)
    if mid==pid:err('Finished product cannot be its own material')
    if not row(c,'SELECT id FROM products WHERE id=?',(mid,)):err('Material product does not exist')
    c.execute('INSERT INTO batch_materials(batch_id,product_id,quantity) VALUES (?,?,?)',(cur.lastrowid,mid,qty))
   audit(c,uid,op,'batch',cur.lastrowid)
  elif op=='batch.submit':
   require(u,'owner','operations');bid=integer(p.get('id'),1);produced=integer(p.get('produced'),1);rejected=integer(p.get('rejected',0))
   b=row(c,'SELECT * FROM batches WHERE id=?',(bid,))
   if not b or b['status']!='In Progress':err('Batch cannot be submitted')
   if rejected>produced:err('Rejected quantity cannot exceed produced')
   c.execute("UPDATE batches SET produced=?,rejected=?,status='Awaiting QC' WHERE id=?",(produced,rejected,bid));audit(c,uid,op,'batch',bid)
  elif op=='batch.qc':
   require(u,'owner','operations');bid=integer(p.get('id'),1);approved=bool(p.get('approved'))
   b=row(c,'SELECT * FROM batches WHERE id=?',(bid,))
   if not b or b['status']!='Awaiting QC':err('Batch is not awaiting QC')
   c.execute('UPDATE batches SET status=?,qc_by=?,closed_at=? WHERE id=?',('Approved' if approved else 'Rejected',uid,now(),bid))
   if approved:
    materials=rows(c,'SELECT product_id,SUM(quantity) q FROM batch_materials WHERE batch_id=? GROUP BY product_id',(bid,))
    for material in materials:
     m=row(c,'SELECT stock,name FROM products WHERE id=?',(material['product_id'],))
     if m['stock']<material['q']:err('Insufficient material stock for '+m['name'])
    for material in materials:
     c.execute('UPDATE products SET stock=stock-? WHERE id=?',(material['q'],material['product_id']))
     c.execute('INSERT INTO stock_movements(product_id,quantity,type,reference,user_id) VALUES (?,?,?,?,?)',(material['product_id'],-material['q'],'Production consumption',b['number'],uid))
    accepted=b['produced']-b['rejected']
    c.execute('UPDATE products SET stock=stock+? WHERE id=?',(accepted,b['product_id']))
    c.execute('INSERT INTO stock_movements(product_id,quantity,type,reference,notes,user_id) VALUES (?,?,?,?,?,?)',(b['product_id'],accepted,'Production output',b['number'],f'Rejected: {b["rejected"]}',uid))
   audit(c,uid,op,'batch',bid,{'approved':approved})
  elif op=='expense.create':
   require(u,'owner','finance');amount=integer(p.get('amount'),1);description=str(p.get('description','')).strip()
   if not description:err('Expense description required')
   cur=c.execute('INSERT INTO expenses(category,description,amount,created_by) VALUES (?,?,?,?)',(str(p.get('category','Other')),description,amount,uid));audit(c,uid,op,'expense',cur.lastrowid)
  elif op=='return.create':
   require(u,'owner','sales','operations');sid=integer(p.get('sale_id'),1);pid=integer(p.get('product_id'),1);qty=integer(p.get('quantity'),1)
   sale=row(c,'SELECT status FROM sales WHERE id=?',(sid,))
   if not sale or sale['status']!='Completed':err('Returns require a completed sale')
   item=row(c,'SELECT SUM(quantity) quantity,SUM(line_total) total FROM sale_items WHERE sale_id=? AND product_id=?',(sid,pid))
   if not item or not item['quantity']:err('Product was not sold in this transaction')
   existing=row(c,"SELECT COALESCE(SUM(quantity),0) q FROM returns WHERE sale_id=? AND product_id=? AND status!='Rejected'",(sid,pid))['q']
   if qty>item['quantity']-existing:err('Return exceeds eligible quantity')
   reason=str(p.get('reason','')).strip()
   if not reason:err('Return reason required')
   refund=round(item['total']*qty/item['quantity'])
   cur=c.execute('INSERT INTO returns(sale_id,product_id,quantity,reason,refund_amount,created_by) VALUES (?,?,?,?,?,?)',(sid,pid,qty,reason,refund,uid));audit(c,uid,op,'return',cur.lastrowid)
  elif op=='return.review':
   require(u,'owner');rid=integer(p.get('id'),1);approved=bool(p.get('approved'))
   ret=row(c,"SELECT * FROM returns WHERE id=? AND status='Pending'",(rid,))
   if not ret:err('Pending return not found')
   c.execute('UPDATE returns SET status=?,reviewed_by=? WHERE id=?',('Approved' if approved else 'Rejected',uid,rid))
   # Returns are quarantined, not added back to saleable stock automatically.
   audit(c,uid,op,'return',rid,{'approved':approved,'refund_requires_manual_recording':True})
  elif op=='user.create':
   require(u,'owner');username=str(p.get('username','')).strip().lower();pw=str(p.get('password',''));name=str(p.get('name','')).strip();role=str(p.get('role',''))
   if role not in ('owner','sales','operations','finance') or len(pw)<12 or not username or not name:err('Enter name, username, valid role and password of at least 12 characters')
   cur=c.execute('INSERT INTO users(name,username,password_hash,role) VALUES (?,?,?,?)',(name,username,hash_password(pw),role));audit(c,uid,op,'user',cur.lastrowid)
  elif op=='user.disable':
   require(u,'owner');target=integer(p.get('id'),1)
   if target==uid:err('Cannot deactivate your own account')
   record=row(c,'SELECT * FROM users WHERE id=?',(target,))
   if not record:err('Account not found',404)
   interns.guard_staff_access(sys.modules[__name__],c,u,record,record['role'],0)
   c.execute('UPDATE users SET active=0 WHERE id=?',(target,));c.execute('DELETE FROM sessions WHERE user_id=?',(target,));audit(c,uid,op,'user',target)
  else:err('Unknown action')
 return {'ok':True}

def ensure_stock(c,sid):
 demand={}
 for it in rows(c,'SELECT product_id,quantity FROM sale_items WHERE sale_id=?',(sid,)):demand[it['product_id']]=demand.get(it['product_id'],0)+it['quantity']
 for pid,q in demand.items():
  pr=row(c,'SELECT stock,name FROM products WHERE id=?',(pid,))
  if not pr or pr['stock']<q:err(f'Insufficient stock for {pr["name"] if pr else "product"}')
def release_sale(c,sid,uid):
 ensure_stock(c,sid)
 for it in rows(c,'SELECT product_id,quantity FROM sale_items WHERE sale_id=?',(sid,)):
  changed=c.execute('UPDATE products SET stock=stock-? WHERE id=? AND stock>=?',(it['quantity'],it['product_id'],it['quantity'])).rowcount
  if not changed:err('Insufficient stock')
  c.execute('INSERT INTO stock_movements(product_id,quantity,type,reference,user_id) VALUES (?,?,?,?,?)',(it['product_id'],-it['quantity'],'Sale',str(sid),uid))
def update_sale_if_paid(c,sid,uid):
 s=row(c,'SELECT * FROM sales WHERE id=?',(sid,))
 if not s or s['status'] in ('Completed','Cancelled','Awaiting Credit Approval'):return
 amount=row(c,"SELECT COALESCE(SUM(amount),0) a FROM payments WHERE sale_id=? AND status='Confirmed'",(sid,))['a']
 if amount>=s['subtotal']:
  release_sale(c,sid,uid);c.execute("UPDATE sales SET status='Completed',completed_at=? WHERE id=?",(now(),sid))


interns.install(sys.modules[__name__])
