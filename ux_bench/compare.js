// Matched task inspection. Product switching never changes the role or the task.
const other=cohort?.alternate, pairMap=map(cohort?.pairs||[]), leftTasks=map(base.tasks),rightTasks=map(other?.tasks||[]);
let pairMedia=null;
const takeVerdict=(p,record)=>record===leftTasks[p.id]&&p.left.outcome?{...record,outcome:p.left.outcome}:record;
const completeOn=(p,site)=>['done','detour'].includes(takeVerdict(p,site[p.id]).outcome);
function pairGroup(p){
  if(!p.paired)return 'other';
  const a=completeOn(p,leftTasks),b=completeOn(p,rightTasks);
  return a&&b?'shared':a?'left':b?'right':'neither';
}
function contrastNotes(rows){
  if(!rows.length)return '';
  const focus=rows.filter(p=>['left','right'].includes(pairGroup(p)));
  const n=key=>rows.filter(p=>pairGroup(p)===key).length;
  const examples=(key,label)=>!n(key)?'':`<div class="diff-line"><strong>仅 ${label} 完成</strong>${focus.filter(p=>pairGroup(p)===key).map(p=>`<a href="#compare/${p.id}"><b>${p.id}</b>${esc(leftTasks[p.id].title)}${icon('right',13)}</a>`).join('')}</div>`;
  return `<div class="diff-block"><div class="diff-summary"><strong>完成情况</strong><span>两站均完成 ${n('shared')} 项</span><span>仅一站完成 ${focus.length} 项</span><span>两站均未完全达成 ${n('neither')} 项</span></div>
    ${examples('left','Infron')}${examples('right','OpenRouter')}</div>`;
}
function outcomeHint(t){
  return t.outcome==='pending'?'待测':t.outcome==='blocked'?'前提受限':t.outcome==='partial'?'只完成部分条件':t.outcome==='failed'?'关键目标未达成':'已完成';
}
function renderCompare(t){
  if(t){inspectPair(t);return;}
  app.innerHTML=head('同题对比','同一角色、同一任务。选择一行核对两边的操作和结果。',experiment())+
    `<div class="filters compare-filters">${queryBox('搜索任务、型号或角色',filters.term)}${scenesFilter()}${roleFilter()}
      ${dropdown('status','可比范围',[['','全部任务'],['both','两站都有录像'],['matched','可比任务'],['diff','仅一站完成'],['shared','两站均完成'],['neither','均未完全达成'],['other','条件不同或受限']],filters.status)}
      ${btn('reset',icon('reset',16)+' 重置','text-btn')}</div>
     <div id="compare-overview"></div><div id="pairs"></div>`;
  refreshCompare();
}
function refreshCompare(){
  const ids=base.scenarios.flatMap(s=>s.tasks);
  const items=ids.map(id=>pairMap[id]).filter(p=>{
    const a=leftTasks[p.id],b=rightTasks[p.id],s=sceneOf(p.id),role=people[a.role];
    return (!filters.scene||s.id===filters.scene)&&(!filters.who||filters.who===a.role)&&
      (!filters.status||(filters.status==='matched'?p.paired:filters.status==='both'?a.movie&&b.movie:filters.status==='diff'?['left','right'].includes(pairGroup(p)):pairGroup(p)===filters.status&&b.outcome!=='pending'))&&
      matches([a.title,a.id,a.goal,p.note,p.reason,a.review,b.review,s.name,role.name,role.actor,...a.criteria].join(' '));
  });
  const paired=items.filter(r=>r.paired),n=paired.length,filmed=items.filter(x=>leftTasks[x.id].movie&&rightTasks[x.id].movie).length;
  const count=d=>paired.filter(p=>completeOn(p,d)).length;
  const card=(title,value,explain)=>`<div><span>${title}</span><strong>${value}</strong><small>${explain}</small></div>`;
  const score=d=>n?count(d)+' / '+n:'—';
  const hint=d=>{
    const detours=paired.filter(p=>takeVerdict(p,d[p.id]).outcome==='detour').length;
    return n?`${count(d)-detours} 项直接完成 · ${detours} 项绕路完成`:'当前没有可比样本';
  };
  $('#compare-overview').innerHTML=items.length?`<div class="panel paired-stats"><div class="stats">
    ${card('已选任务',items.length,filmed+' 项有双站实录')}${card('可比任务',n,'仅统计这部分任务')}
    ${card('Infron 完成',score(leftTasks),hint(leftTasks))}${card('OpenRouter 完成',score(rightTasks),hint(rightTasks))}
    </div>${contrastNotes(paired)}<p>只统计有双站录像、题面与视口一致、前提可比的任务。其他任务单列。<a href="#method">评测方法 ${icon('right',13)}</a></p></div>`:'';
  $('#pairs').innerHTML=items.length?`<div class="panel pair-table">
    <div class="pair-grid pair-label"><span>任务与角色</span><span>Infron</span><span>OpenRouter</span><span>实测差异</span><span></span></div>
    ${items.map(p=>{
      const a=leftTasks[p.id],b=rightTasks[p.id];
      return `<a class="pair-grid pair-row" href="#compare/${p.id}"><span class="pair-title"><strong><em>${p.id}</em>${esc(a.title)}</strong><small>${esc(people[a.role].name)} · ${phase[a.phase]} · ${esc(sceneOf(a.id).name)}</small></span>
        <span><small class="mobile-name">Infron</small>${mark(takeVerdict(p,a))}</span><span><small class="mobile-name">OpenRouter</small>${mark(b)}</span>
        <span class="pair-note">${!p.paired&&b.outcome!=='pending'?'<b>单列</b>':''}${esc(p.note||p.reason)}</span>${icon('right',17)}</a>`;
    }).join('')}</div>`:noResults();
}
function releasePair(){
  if(!pairMedia)return;
  for(const v of pairMedia.videos){v.pause();v.removeAttribute('src');v.load();}
  for(const url of pairMedia.urls)URL.revokeObjectURL(url);
  pairMedia=null;
}
function inspectPair(t){
  const p=pairMap[t.id],a=leftTasks[t.id],b=rightTasks[t.id],both=a.movie&&b.movie;
  const role=people[t.role],s=sceneOf(t.id);
  const col=(record,title,site,dir,facts)=>{
    const link=scopeHref(site,(record.movie?'watch/':'task/')+t.id),f=record.movie;
    let covered=!!facts.results&&facts.results.length;
    return `<article class="panel compare-side"><div class="between"><h2>${title}</h2>${mark(takeVerdict(p,record))}</div>
      ${f?`<video data-side="${site}" poster="${dir}records/${t.id}.jpg" aria-label="${title} 的任务录像" muted playsinline preload="metadata" controls class="paired-film ${t.device}"></video>
        <div class="paired-caption"><span class="seq">01</span><span></span></div>`:''}
      <p>${esc(facts.review||record.review)}</p>
      ${facts.outcome&&facts.outcome!==record.outcome?`<small>本页按复查录像判定。初测结果为「${esc(D.outcomes[record.outcome])}」，可查看初测证据。</small>`:''}
      <div class="flex links"><a class="btn" href="${link}">${icon(f?'play':'list',14)}${f?'单独看录像':'查看任务'}</a>
      ${f?`<a href="${scopeHref(site,'task/'+t.id)}">任务与证据 ${icon('right',14)}</a>`:''}</div>
      ${covered&&f?`<div class="criteria"><h4>按录像逐项核对</h4>${record.criteria.map((label,i)=>{
        const n=facts.results[i];
        return n?`<a class="condition ${n>0?'good':'bad'}" href="${scopeHref(site,'watch/'+record.id+'/'+Math.abs(n))}"><i>${icon(n>0?'check':'x',14)}</i><span>${esc(label)}</span><small>第 ${Math.abs(n)} 步 ${icon('right',13)}</small></a>`:`<div class="condition unknown"><i>${icon('info',14)}</i><span>${esc(label)}</span><small>未核对</small></div>`;
      }).join('')}</div>`:''}
      <small>${f?when(f.recorded)+' · '+f.capture.width+' × '+f.capture.height+' · '+esc(f.scope):esc(outcomeHint(record))}</small>
    </article>`;
  };
  app.innerHTML=`<div class="bread"><a class="crumb" href="#compare">${icon('back')}同题对比</a><span>/</span><a href="#scenes/${s.id}">${esc(s.name)}</a> / ${t.id} ${experiment()}</div>
    ${head(esc(t.title),esc(role.name+' · '+role.actor+' · '+phase[t.phase]+' · '+t.goal))}
    <section class="panel match-info"><div class="match-text"><strong>${p.paired?'计入同题对比':b.outcome==='pending'?'待测':'单独展示，不计入完成数'}</strong>
    ${p.note?`<p>${esc(p.note)}</p>`:''}${p.reason&&p.reason!==p.note?`<p>${esc(p.reason)}</p>`:''}</div>
    ${both?`<div class="flex pair-tools">${btn('pair-play',icon('play',14)+' 一起播放','btn primary','disabled')}
      ${btn('pair-jump','回到开头','slim','data-i="-1" disabled')}
      ${p.landmarks.map((l,i)=>btn('pair-jump',icon('time',14)+esc(l.label),'slim',`data-i="${i}" disabled`)).join('')}
      ${p.landmarks.length?`<label class="seek-picker">定位到 ${dropdown('pair-position','两段录像的定位位置',[['action','动作开始'],['result','操作结果']],'action')}</label>`:''}</div>`:''}
    </section>
    <div class="cols paired-columns">${col(a,'Infron','infron','',p.left)}${col(b,'OpenRouter','openrouter','openrouter/',p.right)}</div>
    <p class="explain">${both?'两边按各自的原始时间播放。'+(p.landmarks.length?'点击同一操作可以对齐两段录像。':'')+'录像包括阅读停留、等待与脚本开销，时长不用于排名。':'未取得两边的录像，这项任务单独展示。'}<a href="#method">查看执行条件</a></p>`;
  const ctx=pairMedia={videos:$$('video[data-side]'),urls:[],pairs:p,selected:-1};
  const position=$('#pair-position');
  if(position){
    position.disabled=true;
    position.addEventListener('change',()=>{if(ctx===pairMedia)jumpPair(Math.max(ctx.selected,0));});
  }
  const ready=()=>{
    if(pairMedia!==ctx||ctx.ready||!ctx.videos.every(v=>v.readyState>=1))return;
    ctx.ready=true;
    for(const c of $$('.pair-tools button, .pair-tools select'))c.disabled=false;
    const [, ,n,mode]=location.hash.split('/');
    if(position&&/^\d+$/.test(n)&&p.landmarks[Number(n)-1]){
      position.value=mode==='result'?'result':'action';
      jumpPair(Number(n)-1);
    }
  };
  for(const v of ctx.videos){
    const site=v.dataset.side;
    const q=site==='infron'?a:b, url=(site==='infron'?'':'openrouter/')+'records/'+q.id+'.mp4';
    const fill=()=>{
      const i=stepAt(q,v.currentTime*1000);
      const s=q.movie.steps[i];
      const after=v.currentTime*1000>=s.visible-20;
      const label=after?'结果':'动作';
      const caption=v.nextElementSibling,key=i+'-'+label;
      if(caption.dataset.moment===key)return;
      caption.dataset.moment=key;
      caption.innerHTML=`<span class="seq">${pad(i+1)}</span><span><b>${label}</b>${esc(after?s.result:s.label)}</span>`;
    };
    fill();v.addEventListener('timeupdate',fill);v.addEventListener('seeked',fill);v.addEventListener('loadedmetadata',ready);
    v.addEventListener('play',syncPair);v.addEventListener('pause',syncPair);
    v.addEventListener('error',()=>{if(ctx===pairMedia)v.nextElementSibling.textContent='视频加载失败，请打开单独录像查看。';});
    if(location.protocol==='file:')v.src=url;
    else fetch(url).then(res=>{if(!res.ok)throw Error('No film');return res.blob();}).then(blob=>{
      if(pairMedia!==ctx)return;
      const u=URL.createObjectURL(blob);ctx.urls.push(u);v.src=u;
    }).catch(()=>{if(pairMedia===ctx)v.src=url;});
  }
}
function syncPair(){
  const b=$('[data-act="pair-play"]');
  if(!b||!pairMedia)return;
  const running=pairMedia.videos.some(v=>!v.paused);
  b.innerHTML=running?icon('pause',14)+' 全部暂停':icon('play',14)+' 一起播放';
}
function jumpPair(i){
  const p=pairMedia.pairs,spot=p.landmarks[i];
  const after=$('#pair-position')?.value==='result';
  pairMedia.selected=i;
  if(!spot&&$('#pair-position'))$('#pair-position').value='action';
  history.replaceState(null,'','#compare/'+p.id+(spot?'/'+(i+1)+(after?'/result':''):''));
  for(const v of pairMedia.videos){
    const side=v.dataset.side,task=(side==='infron'?leftTasks:rightTasks)[p.id];
    const step=spot&&task.movie.steps[spot[side]-1];
    v.pause();v.currentTime=step?(after?resultPoint(step):step.ms)/1000:0;
  }
  for(const b of $$('.pair-tools [data-i]'))b.setAttribute('aria-pressed',String(+b.dataset.i===i));
  syncPair();
}
function playPair(){
  const ctx=pairMedia,playing=ctx.videos.some(v=>!v.paused);
  if(!playing&&ctx.videos.some(v=>v.ended))jumpPair(-1);
  for(const v of ctx.videos)if(playing)v.pause();else v.play().catch(()=>notify('请用视频下方的播放键再试。'));
  syncPair();
}
