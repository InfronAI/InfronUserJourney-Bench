const platformList=[
  ...sites.map(id=>({id,name:subjectName(id)})),
  ...D.candidates.products.filter(p=>!sites.includes(p.id)),
  {id:'custom',name:'自定义服务商'}
];
const mailboxRoles=[{id:'primary',name:'主账号'},{id:'test',name:'测试账号'},{id:'member',name:'成员账号'}];
function connectionLink(id){
  return ['A01','A02','A03','M01'].includes(id)?link('#connect',icon('code',15)+'接入配置','btn'):'';
}
function connectionPage(which,requested){
  const mail=which==='mail',kind=mail?'mail':'provider',list=mail?mailboxRoles:platformList;
  const current=list.find(p=>p.id===(requested||which))||list[0];
  const tabs=[['#connect','服务商'],['#connect/mail','邮箱']];
  return `<div class="directory-top"><h1>接入配置</h1>
    <nav class="settings-tabs" aria-label="配置类型">${tabs.map(([hash,label],i)=>link(hash,label,'',i===Number(mail)?'aria-current="page"':'')).join('')}</nav></div>
    <div class="config-layout" data-kind="${kind}" data-id="${current.id}">
      <div class="settings-list"></div>
      <section class="panel panel-body config-detail" aria-label="${esc(current.name)}"><p role="status">正在读取本机配置…</p></section>
    </div>`;
}
function settingsSummary(row,busy){
  if(busy)return ['','测试中'];
  if(!row?.saved)return ['','未配置'];
  if(!row.check)return ['ready','已配置'];
  const states=Object.values(row.check).filter(x=>x?.state).map(x=>x.state);
  if(states.includes('error'))return ['error','需检查'];
  return states.includes('pending')?['','待确认']:['ok','已通过'];
}
function settingsList(root,data){
  const {kind,id}=root.dataset,mail=kind==='mail',list=mail?mailboxRoles:platformList;
  const base=mail?'#connect/mail/':'#connect/';
  const options=list.map(p=>{
    const [cls,state]=data?settingsSummary(data.items[p.id],data.checking.includes(p.id)):['',''];
    return {...p,cls,state};
  });
  $('.settings-list',root).innerHTML=`<label class="platform-pick">${mail?'角色':'服务商'} ${select('config-platform','选择配置对象',options.map(p=>[p.id,p.name+(p.state?' · '+p.state:'')]),id)}</label>
    <aside class="panel platform-list" aria-label="${mail?'账号角色':'服务商'}">${options.map(p=>
      link(base+p.id,`<span>${esc(p.name)}</span><small class="${p.cls}">${p.state}</small>`,'platform-option',p.id===id?'aria-current="true"':'')).join('')}</aside>`;
  $('#config-platform',root).onchange=e=>location.hash=base+e.target.value;
  return list.find(p=>p.id===id).name;
}
function settingInput(label,key,value,placeholder,type='text',required=true){
  const secret=type==='password';
  return `<label>${label}<input name="${key}" type="${type}" autocomplete="${secret?'new-password':'off'}" maxlength="4096" spellcheck="false" autocapitalize="none" value="${esc(value)}" placeholder="${esc(placeholder)}" ${required?'required':''}></label>`;
}
function settingsForm(name,mail,id,row,busy){
  const [cls,state]=settingsSummary(row,busy),checks=mail?[['send','SMTP 发信'],['receive','收件箱']]:[['api','接口访问'],['model','模型调用']];
  const attempts=row.check?.attempts||[];
  const user=row.username!==row.address?row.username:'';
  const fields=mail?
    settingInput('邮箱地址','address',row.address,'user@example.com','email')+
    `<div class="smtp-fields">${settingInput('SMTP 服务器','server',row.server,'smtp.example.com')}
      <label>端口与加密<select name="port">${opt([['465','465 · TLS'],['587','587 · STARTTLS']],String(row.port||587))}</select></label></div>
      <details ${user?'open':''}><summary>SMTP 登录账号</summary>${settingInput('登录用户名','username',user,'默认同邮箱地址','text',false)}</details>`:
    settingInput('Endpoint','endpoint',row.endpoint||D.providerDefaults[id],'https://api.example.com/v1','url');
  return `<div class="config-title"><h2>${esc(name)}</h2><span class="probe-state ${cls}">${state}</span></div>
    <form class="settings-form" autocomplete="off">
      ${fields}
      ${settingInput(mail?'SMTP 应用密码':'API Key',mail?'password':'apiKey','',row.saved?'已保存，留空沿用':'请输入','password',!row.saved)}
      <small>凭据保存在本机钥匙串。${mail?'向本邮箱发送一封测试信。Gmail 通过 IMAP 只读核对收件，其他邮箱使用 macOS「邮件」。':'优先选择免费模型。失败后最多再换 6 个模型，成功即停，调用可能计费。'}</small>
      <div class="settings-actions"><button type="submit" class="btn primary">保存并测试</button>
        ${row.saved?'<button type="button" class="btn" data-recheck>重新测试</button>':''}</div>
      <div role="status" class="settings-message"></div>
    </form>
    <div class="probe-list">${checks.map(([key,label])=>{
      const item=row.check?.[key];
      return `<div><b>${label}</b><span class="probe-state ${esc(item?.state)}">${esc(item?.label||'未测试')}</span>
        ${key==='model'&&row.check?.modelId?`<small>${esc(row.check.modelId)}</small>`:''}</div>`;
    }).join('')}
      ${attempts.length>1?`<details class="model-attempts"><summary>${attempts.length} 次调用 · 查看模型及结果</summary>
        <ol>${attempts.map(a=>`<li><code>${esc(a.modelId)}</code> <span class="probe-state ${esc(a.state)}">${esc(a.label)}</span></li>`).join('')}</ol></details>`:''}
      ${row.check?.at?`<p>上次测试 · ${time(row.check.at)} 北京时间</p>`:''}</div>`;
}
async function localSettings(body){
  const response=await fetch('/_local/settings',{method:'POST',credentials:'omit',cache:'no-store',redirect:'error',
    headers:{'Content-Type':'application/json','X-JourneyBench':'settings'},body:JSON.stringify(body)});
  const result=await response.json();
  if(!response.ok)throw new Error(result.error||'本机配置未更新。');
  return result;
}
async function mountSettings(){
  const root=$('.config-layout'),{kind,id}=root.dataset,mail=kind==='mail';
  const panel=$('.config-detail',root);
  function display(data,message=''){
    if(!root.isConnected)return;
    const name=settingsList(root,data),busy=data.checking.includes(id);
    panel.innerHTML=settingsForm(name,mail,id,data.items[id]||{},busy);
    const form=$('form',panel),recheck=$('[data-recheck]',form),status=$('[role=status]',form);
    const lock=()=>{
      $$('input,button,select',form).forEach(el=>el.disabled=true);
      status.textContent=mail?'正在测试发信和收信，可能需要约一分钟…':'正在校验接口并尝试模型，最多调用 7 次…';
    };
    if(busy){
      lock();
      const timer=setTimeout(refresh,2500);
      onLeave=()=>clearTimeout(timer);
      return;
    }
    status.textContent=message;
    form.oninput=()=>{
      if(recheck)recheck.disabled=true;
      status.textContent='有未保存的更改';
      $('.probe-list',panel).hidden=true;
    };
    async function submit(action){
      if(form.querySelector('[type=submit]').disabled)return;
      const fields=action==='save'?Object.fromEntries(new FormData(form)):{};
      $('input[type=password]',form).value='';
      lock();
      try{
        display(await localSettings({kind,id,action,token:data.token,...fields}),action==='save'?'已保存，测试结果如下。':'测试完成');
      }catch(error){
        $$('input,button,select',form).forEach(el=>el.disabled=false);
        if(recheck)recheck.disabled=action==='save';
        status.textContent=error.message;
      }
    }
    form.onsubmit=e=>{e.preventDefault();submit('save');};
    if(recheck)recheck.onclick=()=>submit('check');
  }
  async function refresh(){
    let notice='离线报告无法读写本机配置。';
    if(location.protocol==='http:'&&location.hostname==='127.0.0.1'){
      try{display(await localSettings({kind,action:'view'}));return;}
      catch(error){notice=error.name==='Error'?error.message:'本机配置服务未启动。';}
    }
    if(!root.isConnected)return;
    const name=settingsList(root);
    panel.innerHTML=`<h2>${esc(name)}</h2><p class="settings-offline">${esc(notice)}</p>
      ${link('http://127.0.0.1:8788/'+location.hash,'打开本机接入配置','btn')}`;
  }
  await refresh();
}
