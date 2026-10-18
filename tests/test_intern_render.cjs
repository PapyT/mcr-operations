'use strict';
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const root=path.join(__dirname,'../static');
const context=vm.createContext({console,Date,Intl,URLSearchParams,setTimeout,document:{addEventListener(){}},window:{addEventListener(){}}});
vm.runInContext(fs.readFileSync(path.join(root,'intern.js'),'utf8')+'\n'+fs.readFileSync(path.join(root,'app.js'),'utf8').replace(/\bboot\(\);/g,''),context);
const count=vm.runInContext(`
APP.user={id:9,name:'Placement Intern',role:'intern'};
APP.intern={today:'2026-10-18',profiles:[{user_id:9,name:'Placement Intern',username:'intern',department:'Operations',supervisor_name:'Supervisor',start_date:'2026-10-01',end_date:'2026-12-31',effective_status:'Active',allow_export:1}],products:[{id:1,name:'Engine Oil',sku:'EO-1L',pack:'1 L',unit:'bottle',stock:12,category:'Engine Oil',source:'Manufactured'},{id:2,name:'Base material',sku:'RM-BASE',pack:'1 L',unit:'litre',stock:25,category:'Raw Material',source:'Raw Material'}],batches:[],analytics:{monthly:[{month:'2026-10',units:12,transactions:2}],categories:[{category:'Engine Oil',units:12}]},submissions:[{id:7,intern_id:9,intern_name:'Placement Intern',type:'inventory',title:'Count <check>',work_date:'2026-10-18',updated_at:'2026-10-18T10:00:00Z',status:'Returned',revision:4,body:{product_id:1,counted_quantity:12,notes:'<script>unsafe</script>'},history:[{reviewer_name:'Supervisor',decision:'Returned',revision:4,body_snapshot:{notes:'Recorded count'},comment:'Please recount',created_at:'2026-10-18T10:00:00Z'}]}]};
let checks=0;
for(const pageId of ['intern-overview','intern-inventory','intern-production','intern-goods','intern-analytics','intern-activity','intern-submissions']){APP.page=pageId;const html=internPage();if(!html||html.includes('undefined')||html.includes('₦'))throw Error('Invalid/redaction render '+pageId);checks++}
for(const type of Object.keys(internTypes)){APP.modal='siwes-new-'+type;const html=internModal();if(!html.includes('Save draft')||!html.includes('role="dialog"'))throw Error('Form failed '+type);checks++}
APP.internEntity=7;
for(const mode of ['siwes-detail','siwes-edit']){APP.modal=mode;const html=internModal();if(html.includes('<script>unsafe</script>'))throw Error('Unescaped intern note');checks++}
APP.user={id:1,name:'Owner',role:'owner'};APP.data={users:[],intern_profiles:[],supervisors:[{id:1,name:'Owner',role:'owner'}]};
APP.page='intern-reviews';if(!internReviews().includes('Review queue'))throw Error('Supervisor page failed');checks++;
for(const mode of ['siwes-account','siwes-reset','siwes-review','siwes-password']){APP.modal=mode;if(!internModal().includes('role="dialog"'))throw Error('Admin dialog failed');checks++}
APP.data.users=[{id:1,name:'Owner',username:'owner',role:'owner',active:1},{id:2,name:'Sales Officer',username:'sales',role:'sales',active:1}];APP.internEntity=2;APP.modal='siwes-staff';const staffEdit=internModal();if(!staffEdit.includes('Save staff details')||!staffEdit.includes('name="username"')||!staffAdministration().includes('staff:1'))throw Error('Staff editor failed');checks++;APP.data.intern_profiles=[{...APP.intern.profiles[0],email:'',status:'Active',supervisor_id:1}];APP.internEntity=9;APP.modal='siwes-placement';if(!internModal().includes('name="username"'))throw Error('Intern identity editor failed');checks++;
if(!passwordGate().includes('passwordform'))throw Error('Password gate failed');checks++;
checks;
`,context);
console.log(`${count} SIWES page/dialog render checks passed, including redaction and note escaping.`);
