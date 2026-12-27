// The static report remains usable offline. Only the local server can execute a test.
const retestLocal=location.protocol==='http:'&&location.hostname==='127.0.0.1';
const retestArchive=new Map();
let retestRevision='',retestView=0;
function rerunControl(id){
  if(!recentRun||!faq[id])return '';
  return `<button type="button" data-retest="${esc(id)}" class="btn primary">${icon('reset',16)}重新复测</button>`;
}
async function retestApi(body){
  const res=await fetch('/_local/retest',{method:'POST',credentials:'same-origin',
    headers:{'Content-Type':'application/json','X-JourneyBench':'retest'},body:JSON.stringify(body)});
  const data=await res.json();
  if(!res.ok)throw new Error(data.error||'本机服务未能启动复测。');
  return data;
}
function applyRetests(data){
  if(!data.latest||data.revision===retestRevision)return false;
  for(const [id,fresh] of Object.entries(data.latest)){
    if(!Object.hasOwn(faq,id)||!Object.values(runStatus).includes(fresh.status)||
        fresh.assertions?.length!==faq[id].criteria.length||!fresh.recording||
        fresh.assertions.some((a,i)=>a.expected!==faq[id].criteria[i]||typeof a.met!=='boolean'||!a.actual||!a.proof)||
        fresh.status!==(fresh.assertions.every(a=>a.met)?runStatus.verified:runStatus.issues))continue;
    const original=faq[id];
    retestArchive.set(id,original);
    const before=recentRun.rows[id];
    if(before?.retest)for(const name of before.calls)delete recentRun.events[name];
    const calls=fresh.receipts.map(c=>{
      const name=id+'·'+c.id;
      recentRun.events[name]={...c,id:name};
      return name;
    });
    // Never carry old proof, problem wording, references or timestamps into a new result.
    recentRun.rows[id]={id,group:original.group,question:original.question,link:original.link,
      ...fresh,calls,retest:true};
  }
  retestRevision=data.revision;
  return true;
}
function policyPanel(id){
  const row=D.policyTests?.[id];
  if(!row)return '';
  return `<section class="panel panel-body" data-policy-result="${esc(id)}">
    <h2>本地策略回放 · ${esc(row.status)}</h2><p class="qa-limits">${time(row.reviewedAt)} · 不计入 Infron 线上实测</p>
    ${row.assertions.map(a=>`<div class="accept-line" data-met="${a.met}"><div>${esc(a.expected)}</div><div>${esc(a.actual)}</div></div>`).join('')}
    <details><summary>执行轨迹与边界对照</summary><pre>${esc(JSON.stringify({轨迹:row.observed,对照:row.control},null,2))}</pre></details>
  </section>`;
}
function mountRetest(id){
  const btn=$('[data-retest]'),box=$('[data-retest-status]');
  const ticket=++retestView;
  const active=()=>ticket===retestView&&(!btn||btn.isConnected);
  function status(message,kind){
    if(!box)return;
    box.hidden=!message;
    box.dataset.state=kind;
    box.textContent=message;
    btn.disabled=kind==='running';
  }
  async function update(start=false){
    if(!active())return;
    if(start)status('正在启动 '+id+' 的单项复测…','running');
    try{
      const data=await retestApi({op:start?'start':'state',id,revision:retestRevision});
      if(!active()||D.currentRound&&data.round!==D.currentRound.id)return;
      const tabs=app.querySelector('.explore-switch[aria-label="记录类型"]');
      if(data.fullRegression&&tabs&&!tabs.querySelector('[data-full-run]')){
        const entry=document.createElement('a');
        entry.href='full-regression/index.html';
        entry.textContent='全量复测';
        entry.dataset.fullRun='1';
        tabs.prepend(entry);
      }
      if(data.policy?.id===id&&D.policyTests?.[id]&&Date.parse(data.policy.reviewedAt)>Date.parse(D.policyTests[id].reviewedAt)){
        D.policyTests[id]=data.policy;
        $('[data-policy-result]').outerHTML=policyPanel(id);
      }
      if(applyRetests(data)){
        navigate(true);
        return;
      }
      const job=data.job;
      if(job?.state==='running'){
        status((job.id===id?'复测中':'正在复测 '+job.id)+' · '+job.message,'running');
        setTimeout(()=>{if(active())update()},1750);
      }else if(job?.id===id&&job.state==='failed'){
        status('复测中断 · '+job.message+' 已保留原记录。','failed');
      }else if(btn&&recentRun.rows[id]?.retest){
        status('已更新 · '+time(recentRun.rows[id].reviewedAt)+'（北京）','done');
      }else status('','');
    }catch(e){
      if(active()&&(start||btn?.disabled))status('复测状态待确认 · '+e.message+' 刷新可查询进度。','failed');
    }
  }
  if(btn)btn.onclick=()=>{
    if(!retestLocal){
      dialog('在本机复测',`<p>请启动本地报告服务，打开 ${link('http://127.0.0.1:8788/#task/'+id+'/check','本机 '+id+' 详情','inline')} 后复测。</p>`);
      return;
    }
    if(D.policyTests?.[id]){
      status('正在执行本地策略回放','running');
      retestApi({op:'replay',id}).then(({policy})=>{
        if(!active())return;
        if(policy?.id!==id||policy.assertions.length!==3)throw new Error();
        D.policyTests[id]=policy;
        $('[data-policy-result]').outerHTML=policyPanel(id);
        status('已更新本地回放 · '+time(policy.reviewedAt),'done');
      }).catch(()=>{if(active())status('回放中断，保留上次结果。','failed')});
      return;
    }
    if(!D.automated?.includes(id)){
      const q=faq[id];
      dialog('现场复测 · '+id,`<p>${esc(q.question)}</p><p>${id==='API02'?'预设变更只能在测试空间执行，不能绑定到指定计费团队或个人密钥。':'本题需人工执行并核对以下条件。'}未发起模型请求。</p>${criteriaList(q.criteria)}
        <p>${esc(q.steps[3].action||q.steps[3].actions.join(' '))}</p>`);
      return;
    }
    const row={...faq[id],calls:D.retestCalls[id]};
    const voice=id==='ZDR01';
    const planned=new Set(row.calls);
    for(const code of row.calls){
      if(/^H[345]2$/.test(code)){planned.add('H31');planned.add(code.slice(0,2)+'1')}
      if(code.endsWith('Q'))planned.add(code.slice(0,-1));
    }
    const amount=planned.size||voice;
    dialog('重新复测 · '+id,`<div class="retest-confirm"><p><b>${esc(row.question)}</b></p>
      <p>在 Infron 逐步走查并录制，完成后替换本题的本机记录。中断时保留原记录。</p>
      <p>${amount?`只使用已核对的指定团队临时密钥，计划 ${planned.size} 笔关联请求。密钥失效或团队不匹配时停止。`:'本题不发起计费请求。'}不充值，不修改团队设置。</p>
      <div class="actions"><button type="button" class="btn" data-cancel-retest>取消</button>
      <button type="button" class="btn primary" data-start-retest>开始复测</button></div></div>`);
    $('[data-cancel-retest]',modal).onclick=()=>modal.close();
    $('[data-start-retest]',modal).onclick=()=>{modal.close();update(true)};
  };
  if(retestLocal&&recentRun&&(!id||Object.hasOwn(D.retestCalls,id)))update();
}
function retestFindings(row){
  return `<section class="retest-result"><h3>复测结果</h3>
    ${row.directory?retestedNodes(row.directory):''}
    ${row.timing?.length?presetSamples(row.timing,row.receipts):''}
    ${row.checks.map(c=>`<div class="retest-check"><b>${esc(c.kind)}</b><span>${esc(c.note)} ${runProof(c,row.id)}</span></div>`).join('')}
    <p class="run-next"><b>${row.status==='有问题'?'建议':'核验范围'}</b>　${esc(row.next)}</p>
    ${row.calls.length?`<h3>请求日志 · ${row.calls.length}</h3>${row.calls.map(runReceipt).join('')}`:''}
    </section>`;
}
function retestedNodes(info){
  const targets=info.rows.filter(r=>r.model===info.target);
  const target=targets.find(r=>r.pageZdr!=null&&r.current!==r.pageZdr)||targets[0];
  const published=r=>r.pageZdr==null?'未列出':r.pageZdr?'Yes':'No';
  const flagged=info.rows.filter(r=>r.current).length;
  return `<section class="run-nodes" aria-label="节点核验">
    <div class="proof-heading"><h3>节点核验</h3>
      <span>${esc(target.provider)} · ${esc(target.region)} · WebSocket</span>
      <div class="proof-jumps">${frameButton(target.seq,'看节点详情')}${frameButton(target.repeat,'看复查')}</div>
    </div>
    <div class="proof-compare">
      <div><small>预期</small><b>明确标注 ZDR 资格</b><span>模型页、供应商详情和目录应一致。</span></div>
      <div class="${target.direct?'':'proof-warning'}"><small>供应商详情</small><b>${esc(target.retention)}</b>
        <span>${target.direct?'单列了 ZDR 标记':'未单列 ZDR 标记'}</span></div>
      <div class="${target.pageZdr===target.current?'':'proof-warning'}"><small>目录与公开页</small><b><code>is_zdr = ${target.current}</code></b><span>公开模型页 · ${published(target)}</span></div>
    </div>
    <details class="proof-more">
      <summary><b>GET /v1/models · 两次查询</b><span>目录支持 ${flagged} / ${info.rows.length} 个节点</span>${icon('down',16)}</summary>
      <p>无请求体。按模型 ID、供应商、端点和区域核对 <code>data[].providers[].is_zdr</code>。</p>
      <div class="run-table-wrap"><table>
        <thead><tr><th>模型与节点</th><th>初查 ${esc(proofTime(info.first))}</th><th>复查 ${esc(proofTime(info.last))}</th><th>模型页</th><th>供应商详情</th></tr></thead>
        <tbody>${info.rows.map(n=>`<tr><td>${esc(n.model)}<br>${esc(n.provider)} · ${esc(n.region)} · ${esc(n.tier)}</td>
        <td>${n.first}</td><td>${n.current}</td><td>${published(n)}</td>
        <td>${esc(n.retention)} ${frameButton(n.seq,'看录像')}</td></tr>`).join('')}</tbody>
      </table></div>
    </details>
  </section>`;
}
