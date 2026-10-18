'use strict';
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const appPath=process.argv[2]||require('path').join(__dirname,'../static/app.js');
const source=(fs.readFileSync(require('path').join(require('path').dirname(appPath),'intern.js'),'utf8')+'\n'+fs.readFileSync(appPath,'utf8')).replace(/\bboot\(\);/g,'');
const ctx=vm.createContext({console,window:{addEventListener(){}},document:{addEventListener(){}},setTimeout,Intl,Date});
vm.runInContext(source,ctx);
const check=String.raw`
APP.data={products:[{id:1,sku:'TEST-OIL',name:'Test <engine> oil',category:'Engine Oil',pack:'1 L',unit:'bottle',stock:20,reorder:5,unit_price:2000,carton_price:11000,carton_size:6,unit_cost:1000,source:'Manufactured'}],sales:[{id:1,number:'TEST-1',customer_id:1,customer_name:'Test customer',subtotal:2000,status:'Completed',created_at:'2026-10-18 12:00:00',completed_at:'2026-10-18T12:00:00Z'}],payments:[{id:1,sale_id:1,amount:2000,status:'Confirmed',created_at:'2026-10-18 12:00:00',verified_at:'2026-10-18 12:00:00'}],customers:[{id:1,name:'Test customer',phone:'',type:'Retail',created_at:'2026-10-18 12:00:00'}],suppliers:[],items:[{sale_id:1,product_id:1,name:'Test oil',quantity:1}],receipts:[],batches:[],batch_materials:[],expenses:[],movements:[],audit:[],returns:[],approvals:[],users:[]};
APP.year=2026;
let count=0;
for(const role of ['owner','sales','finance','operations']){APP.user={id:1,name:'Test User',role};for(const p of Object.keys(access)){APP.page=p;const html=page();if(!html||html.includes('undefined')||html.includes('NaN'))throw Error(role+' '+p+' render failed');if(!accessible(p)&&!html.includes('Access restricted'))throw Error('Role leakage: '+role+' '+p);count++}for(const m of ['product','customer','supplier','receipt','batch','batch-output','batch-qc','expense','checkout','sales','payment','user','return']){APP.modal=m;APP.entity=1;const html=modal();if(!html.includes('role="dialog"'))throw Error(m+' dialog failed');count++}}
APP.user={id:1,name:'Owner',role:'owner'};APP.page='reports';if(!reports().includes('₦2,000'))throw Error('Real amount formatting failed');APP.year=2025;if(reports().includes('₦2,000'))throw Error('Year filtering failed');APP.year=2026;APP.page='inventory';if(!inventory().includes('Test &lt;engine&gt; oil'))throw Error('HTML escaping failed');APP.user=null;if(login().includes('loginart'))throw Error('Old login illustration remains');count;
`;
const count=vm.runInContext(check,ctx);
console.log(`${count} role/screen/dialog render checks passed; year isolation and escaping passed.`);
