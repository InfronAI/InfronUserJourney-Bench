import {logs,both} from './receipts.mjs';
export const personal=async ctx=>ctx.wait(()=>/Personal\s+Owner/i.test(document.body.innerText)&&
  [...document.querySelectorAll('button[aria-haspopup=menu]')].some(e=>/Personal\s+Owner/i.test(e.innerText)));
const role=async(page,identity)=>{
  const type=await page.evaluate(identity=>{
    if(location.origin!=='https://infron.ai'||!location.pathname.startsWith('/dashboard')||!document.body.innerText.toLowerCase().includes(identity.toLowerCase()))return 0;
    const labels=[...document.querySelectorAll('button[aria-haspopup=menu]')].map(b=>b.innerText);
    return labels.some(t=>/Personal\s+Owner/i.test(t))?1:labels.some(t=>/Member/.test(t))?2:0;
  },identity);
  if(!type)throw Error('Unverified account or workspace');
  return type;
};
const menu=s=>'button[aria-haspopup=menu]:has-text("'+s+'")';
const item=s=>'[role=menuitem]:has-text("'+s+'")';
const safeSwitch=async(page,toPersonal)=>{
  await page.snapshot({scope:'full_page'});
  await page.click(menu(toPersonal?'Member':'Personal'));
  await page.waitForFunction(()=>document.querySelector('[role=menu]')?.innerText.includes('Switch team'));
  await page.snapshot({scope:'full_page'});
  const unambiguous=await page.evaluate(()=>{
    const names=[...document.querySelectorAll('[role=menuitem]')].map(n=>n.innerText);
    return names.filter(n=>/Member/.test(n)).length===1&&names.filter(n=>/Personal\s+Owner/.test(n)).length===1;
  });
  if(!unambiguous)throw Error('Workspace choice ambiguous');
  await page.click(item(toPersonal?'Personal':'Member'));
  await page.waitForFunction(p=>[...document.querySelectorAll('button[aria-haspopup=menu]')].some(b=>p?/Personal\s+Owner/.test(b.innerText):/Member/.test(b.innerText)),toPersonal);
};
// Entry and final restoration outside the camera are allowed for the user's test identity only.
export async function setWorkspace(page,identity,toPersonal){
  if(await role(page,identity)!==(toPersonal?1:2))await safeSwitch(page,toPersonal);
  await page.waitForFunction(id=>document.body.innerText.toLowerCase().includes(id),identity);
  if(await role(page,identity)!==(toPersonal?1:2))throw Error('Workspace not restored');
}
const empty=async ctx=>{
  await personal(ctx);
  await ctx.wait(()=>location.pathname==='/dashboard/logs'&&document.body.innerText.includes('No logs found'));
};
export const workspace={
 T5:{entry:logs,account:true,multitab:true,ready:both,
   start:'在两个标签页打开成员日志',intent:'只切换同一测试用户有权访问的两个工作区，观察旧标签的同步方式。',first:'当前是标签 A。另一个已打开的标签 B 同样有两条本人记录。',
   scope:'同一账户的两个真实标签页。画面随标签切换，最后恢复团队身份。',
   async run(ctx){
     await ctx.act('click','标签 A · 查看工作区菜单','确认有个人和受邀成员两个身份。',async()=>{
       await ctx.click(menu('Member'));await ctx.see('[role=menu]','Switch team');
       await ctx.wait(()=>{const r=[...document.querySelectorAll('[role=menuitem]')].map(n=>n.innerText);
         return r.filter(t=>t.includes('Member')).length===1&&r.filter(t=>t.includes('Personal')).length===1;});
     },'Personal 是 Owner。当前组织身份为 Member，名称已遮挡。');
     await ctx.act('click','标签 A · 切换到 Personal','查看当前日志页和日期是否被保留。',async()=>{
       await ctx.click(item('Personal'));await personal(ctx);await ctx.wait(()=>location.pathname==='/dashboard');
     },'切换后返回个人首页，需要重新选择 Logs。');
     await ctx.act('click','标签 A · 查看相同时间范围的日志','区分个人和团队的记录。',async()=>{
       await ctx.click('a[href="/dashboard/logs"]');await empty(ctx);ctx.test('个人工作区没有团队两笔记录',true);
     },'个人日志显示 No logs found。');
     await ctx.act('tab','切到先前打开的标签 B','检查还没有手动刷新的旧标签。',async()=>{
       await ctx.changeTab();
       const stale=await ctx.read(()=>[...document.querySelectorAll('tbody tr')].filter(r=>r.cells.length===17).length===2&&document.body.innerText.includes('Member'));
       ctx.metrics.stale=stale;ctx.test('切换工作区后旧标签即时更新',!stale);
       if(stale)await both(ctx);
       return stale?'旧页仍显示 Member 和两条本人团队记录。没有在旧状态下发送请求。':'旧页已不再显示原来两条记录。';
     });
     await ctx.act('reload','标签 B · 手动刷新','查明刷新后实际采用哪个工作区。',async()=>{
       await ctx.refresh();await empty(ctx);ctx.test('刷新后工作区同步',true);
     },'刷新后身份变为 Personal / Owner，日志为空。');
     await ctx.act('click','标签 B · 切回团队并重进 Logs','恢复最初的工作区与两条日志。',async()=>{
       await ctx.click(menu('Personal'));await ctx.see('[role=menu]','Switch team');
       await ctx.wait(()=>[...document.querySelectorAll('[role=menuitem]')].filter(n=>n.innerText.includes('Member')).length===1);
       await ctx.click(item('Member'));await ctx.wait(()=>location.pathname==='/dashboard'&&document.body.innerText.includes('My usage'));
       await ctx.click('a[href="/dashboard/logs"]');await both(ctx);ctx.test('团队原有两笔都在',true);
     },'Member 视图重新出现 Nano 与 Mini，测试结束时已恢复团队。');
   }}
};
