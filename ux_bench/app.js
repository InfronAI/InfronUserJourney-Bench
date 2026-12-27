'use strict';
const $=(s,r=document)=>r.querySelector(s), $$=(s,r=document)=>Array.from(r.querySelectorAll(s));
const base=JSON.parse($('#bench-data').textContent), cohort=base.cohort;
const isOR=!!cohort&&new URLSearchParams(location.search).get('site')==='openrouter';
const D=isOR?cohort.alternate:base, assets=isOR?'openrouter/':'';
const evidenceName=isOR?'录像截帧':'初测截图', reviewName=isOR?'任务结论':'初测结论';
const siteName=isOR?'openrouter':'infron';
const scopeHref=(site,hash)=>site===siteName?'#'+hash:'?site='+site+'#'+hash;
const subtaskLink=t=>cohort?`<a class="compare-link" href="#compare/${t.id}">${icon('branch',15)}同题对比</a>`:'';
const app=$('#page'),modal=$('#modal'),esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const map=arr=>Object.fromEntries(arr.map(item=>[item.id,item]));
const tasks=map(D.tasks), people=map(D.roles), scenes=map(D.scenarios), issues=map(D.issues), probes=map(D.probes);
const sceneOf=id=>D.scenarios.find(s=>s.tasks.includes(id)||s.probes.includes(id));
const filmTasks=D.scenarios.flatMap(s=>s.tasks.map(id=>tasks[id])).filter(t=>t.movie);
const byStep=id=>tasks[id.split('-')[0]];
const shot=s=>(isOR?'openrouter/screens/':'reports/screens/')+s.sha256+'.jpg';
const when=dt=>new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date(dt));
const pad=v=>String(v).padStart(2,'0');
const clock=(ms,round=false)=>{const n=round?Math.round(ms/1000):Math.floor(ms/1000);return pad(Math.floor(n/60))+':'+pad(n%60);};
const duration=t=>clock(t.movie.video.duration_ms,true);
const paths={
 grid:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
 list:'M8 6h13M8 12h13M8 18h13M3 6h.5M3 12h.5M3 18h.5',
 search:'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0ZM16 16l5 5',
 video:'M3 5h18v14H3z M10 9l5 3-5 3z',play:'M7 4l12 8-12 8z',
 pause:'M8 5v14M16 5v14',right:'M9 5l7 7-7 7',left:'M15 5l-7 7 7 7',down:'M5 9l7 7 7-7',
 arrow:'M4 12h16m-6-6 6 6-6 6',back:'M20 12H4m6-6-6 6 6 6',
 issue:'M12 3 2 21h20L12 3zM12 9v5M12 17v.3',info:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 11v6M12 7v.3',
 book:'M3 4h6q3 0 3 3 0-3 3-3h6v15h-6q-3 0-3 2 0-2-3-2H3z M12 7v13',
 archive:'M3 4h18v4H3z M5 8v12h14V8M10 12h4',download:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
 check:'M5 12l4.5 4.5L19 7',x:'M6 6l12 12M18 6 6 18',
 code:'M8 6 2 12l6 6M16 6l6 6-6 6M14 3l-4 18',
 branch:'M6 3v12a3 3 0 1 0 3 3 3 3 0 0 0-3-3M6 13Q18 13 18 9M21 6a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z',
 users:'M3 20v-2q0-4 6-4t6 4v2M13 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM16 4q5 3 0 6m1 4q5 1 4 6',
 alert:'M3 12h4l3-8 4 16 3-8h4',wallet:'M19 7V4L5 6Q3 6 3 9v9q0 2 2 2h16V8H5M21 12h-6v4h6',
 headset:'M3 14v-2a9 9 0 0 1 18 0v5q0 4-7 4h-2M3 12h4v6H5q-2 0-2-2zM21 12h-4v6h3',
 film:'M3 4h18v16H3zM7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4',
 spark:'M10 3q1 8 8 9-7 1-8 9-1-8-8-9 7-1 8-9ZM19 3v5m-2.5-2.5h5M19 16v5m-2.5-2.5h5',
 pic:'M3 4h18v16H3zM3 17l5-5 4 4 4-6 5 7M10 8a1 1 0 1 1-2 0 1 1 0 1 1 2 0Z',
 expand:'M4 9V4h5M15 4h5v5M4 15v5h5M15 20h5v-5',link:'M14 4h6v6M20 4l-9 9M10 5H4v15h15v-6',
 time:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 7v5l3 2',
 phone:'M6 3h12v18H6zM11 18h2',desktop:'M3 4h18v12H3zM12 16v4M8 20h8',reset:'M4 5v5h5M4 10a8 8 0 1 1 1 7',
 copy:'M8 8h12v13H8z M4 16H3V3h13v1',
};
const icon=(name,size=17)=>`<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" stroke="currentColor" fill="${name==='play'?'currentColor':'none'}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]||paths.grid}"/></svg>`;
const btn=(act,label,cls='btn',extra='')=>`<button type="button" class="${cls}" data-act="${act}" ${extra}>${label}</button>`;
const opt=(list,v)=>list.map(([id,text])=>`<option value="${esc(id)}" ${String(v)===String(id)?'selected':''}>${esc(text)}</option>`).join('');
const dropdown=(id,label,list,v)=>`<select id="${id}" aria-label="${label}">${opt(list,v)}</select>`;
const queryBox=(placeholder,v)=>`<label class="search">${icon('search')}<input id="query" type="search" placeholder="${placeholder}" aria-label="${placeholder}" value="${esc(v)}"></label>`;
const mark=t=>`<span class="state ${t.outcome}"><i></i>${esc(D.outcomes[t.outcome])}</span>`;
const avatar=(p,size='')=>`<span class="avatar c${D.roles.indexOf(p)%6} ${size}" aria-hidden="true">${esc(p.actor.slice(0,1))}</span>`;
const roleName=p=>`<div class="identity">${avatar(p)}<div><strong>${esc(p.name)}</strong><small>${esc(p.actor)}</small></div></div>`;
const device=t=>`<span class="device">${icon(t.device==='mobile'?'phone':'desktop',14)}${t.device==='mobile'?'手机视口':'桌面'}</span>`;
const phase={first:'初次访问',second:'第二次访问',routine:'日常使用',incident:'遇到问题'};
const stepPath=(id,n)=>'#evidence/'+id+'/'+n;
const head=(title,sub,extra='')=>`<div class="heading"><div><h1>${title}</h1><p>${sub}</p></div>${extra}</div>`;
const noResults=(s='请尝试其他关键词，或清除筛选条件。')=>`<div class="empty">${icon('search',26)}<h3>没有匹配的结果</h3><p>${s}</p>${btn('reset','清除筛选')}</div>`;
const timeTag=t=>!t.movie&&!t.steps.length?`<a class="btn" href="#task/${t.id}">${t.outcome==='blocked'?'查看限制':'查看任务'}${icon('right',15)}</a>`:t.movie?`<a class="btn watch" href="#watch/${t.id}">${icon('play',14)}看录像<span>${duration(t)}</span></a>`:`<a class="btn" href="#evidence/${t.id}/1">${icon('pic',15)}看截图<span>${t.steps.length} 步</span></a>`;
const jsonView=o=>`<pre class="json" tabindex="0">${esc(JSON.stringify(o,null,2))}</pre>`;
const issueFor=t=>D.issues.filter(issue=>issue.evidence.some(s=>byStep(s)===t));
const related=t=>issueFor(t).map(i=>`<a class="related" href="#issues/${i.id}"><b>${i.id}</b> ${esc(i.title)}${icon('right',15)}</a>`).join('');
const names={scenes:'测试场景',videos:'操作录像',issues:'问题与证据',...(cohort?{compare:'同题对比'}:{}),method:'评测方法'};
let routeName='',prev='',taskId='',serial=0,animFrame=0,scene=D.scenarios[0].id,mode='tasks';
let filters={term:'',who:'',phase:'',status:'',scene:'',level:''};
function experiment(){
  if(!cohort)return '';
  const r=cohort.execution;
  return `<a class="runner" href="#method" title="${esc(r.model.source)}"><span>Agent <b>${esc(r.agent.name)}</b></span><span>模型 <b>${esc(r.model.name)}</b> ${icon('info',14)}</span></a>`;
}
function nav(key){
  const hash=location.hash.slice(1).split('/'),id=hash[1];
  const swap=site=>{
    const other=site==='infron'?base:cohort.alternate;
    if(key==='compare')return id&&tasks[id]?'task/'+id:'scenes';
    if(['checks','probe'].includes(routeName))return 'scenes';
    if(routeName==='issues')return 'issues';
    if(id&&tasks[id]&&['watch','evidence','task'].includes(routeName)){
      const t=other.tasks.find(x=>x.id===id);
      return (routeName==='watch'&&t?.movie?'watch':routeName==='evidence'&&t?.steps.length?'evidence':'task')+'/'+id;
    }
    return hash.join('/')||'scenes';
  };
  $('#mast').innerHTML=`<div class="wrap mast-inner">
    <a class="brand" href="#scenes"><img src="favicon.svg" width="32" height="32" alt=""><b>JourneyBench</b></a>
    <nav aria-label="主菜单">${Object.entries(names).map(([id,text])=>`<a href="#${id}" ${key===id?'aria-current="page"':''}>${text}</a>`).join('')}</nav>
    ${cohort?`<div class="switch products" aria-label="切换评测产品">${cohort.products.map(s=>`<a href="${esc(scopeHref(s.id,swap(s.id)))}" ${s.id===siteName&&key!=='compare'?'aria-current="page"':''}>${esc(s.name)}</a>`).join('')}</div>`:'<a class="archive" href="reports/index.html">历史报告</a>'}</div>`;
}
function openDialog(title,body){
  modal.innerHTML=`<div class="dialog-head"><h2 id="dialog-title">${esc(title)}</h2>${btn('dismiss',icon('x',21),'icon-btn','aria-label="关闭"')}</div>${body}`;
  if(!modal.open)modal.showModal();
}
function download(filename,object){
  const url=URL.createObjectURL(new Blob([JSON.stringify(object,null,2)],{type:'application/json'}));
  const a=document.createElement('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
}
function notify(message){
  $('#toast').textContent=message;$('#toast').className='shown';clearTimeout(notify.timer);
  notify.timer=setTimeout(()=>$('#toast').className='',2400);
}
