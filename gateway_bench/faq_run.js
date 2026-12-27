// Scenarios and supporting material have their own indexes.
const recentRun=D.faqRun,runStatus={issues:'有问题',verified:'没问题'};
function runBadge(row){
  if(!row)return '';
  const state=Object.keys(runStatus).find(id=>runStatus[id]===row.status);
  return state?`<small class="run-state" data-state="${state}">${esc(row.status)}</small>`:'';
}
function runDirectory(filter,count){
  const all=Object.values(recentRun.rows),groups=new Set(all.map(r=>r.group));
  const choices=[['','全部结果 · '+all.length],...Object.entries(runStatus).map(([k,label])=>[k,label+' · '+all.filter(r=>r.status===label).length])];
  return `<div class="directory-top"><h1>测试记录</h1><div class="flexline">
    ${D.resultsWorkbook?download('gw/Infron-results.xlsx','验收明细 · Excel'):''}${download('gw/Infron-results.json','JSON')}</div></div>
    <nav class="explore-switch" aria-label="记录类型">
      ${link('#records/faq','完整记录 · '+all.length,'','aria-current="true"')}
      ${D.blackbox?link('#records/blackbox','黑盒验收 · '+Object.keys(D.blackbox.rows).length):''}
      ${D.currentRound?'':link('#records/requests','请求与账单')}
      ${link('#scenes/consistency','文档证据')}
    </nav>
    ${D.currentRound?roundProgress():''}
    <section class="panel run-toolbar">
      <div class="run-meta"><b>Infron</b><span>${all.length} 项有独立录像 · 共 ${recentRun.total} 个测试场景</span>${link('#scenes','查看全部测试场景','inline')}</div>
      ${retestArchive.size?'<small>当前页面含本机复测。文件下载对应发布时的记录。</small>':''}
      <div class="run-filters"><label class="search">${icon('search')}<input type="search" id="run-search" aria-label="搜索测试记录" placeholder="搜索问题、模型或请求"></label>
        ${select('run-filter','筛选核验结果',choices,filter)}
        ${select('run-topic','选择问题分类',[['','全部分类'],...topics.filter(g=>groups.has(g.id)).map(g=>[g.id,g.name])],'')}
        ${select('run-count','不符合预期的条件数',[['','全部条件'],...Array.from(new Set(all.map(r=>r.assertions.filter(a=>!a.met).length))).filter(Boolean).sort().map(n=>[String(n),n+' 项条件不符'])],count)}
      </div></section>
    <div id="run-list" aria-live="polite"></div>`;
}
function mountRunFilters(){
  const search=$('#run-search'),status=$('#run-filter'),topic=$('#run-topic'),count=$('#run-count');
  const index=Object.values(recentRun.rows).map(r=>({row:r,failed:r.assertions.filter(a=>!a.met).length,
    text:[r.id,r.question,topicOf(r.id).name,r.status,r.scope,...r.assertions.flatMap(a=>[a.actual,a.proof]),
      ...Object.entries(r.observations?.transactions||{}).flatMap(([k,e])=>[k,e.ref,e.request.model,e.provider,e.log.provider]),
      ...(r.receipts||[]).flatMap(e=>[e.id,e.ref,e.model,e.returnedModel,e.providerSeen,e.route,e.http]),
      ...(r.samples||[]),...r.calls.flatMap(id=>[id,recentRun.events[id]?.model,recentRun.events[id]?.providerSeen])].join(' ').toLowerCase()}));
  function draw(){
    const terms=search.value.trim().toLowerCase().split(/\s+/);
    const matches=index.filter(({row,text,failed})=>(!status.value||row.status===runStatus[status.value])&&
      (!topic.value||topic.value===row.group)&&(!count.value||failed===Number(count.value))&&terms.every(w=>text.includes(w)));
    const html=topics.map(g=>{
      const items=matches.filter(x=>x.row.group===g.id);
      return !items.length?'':`<section class="scene-card panel"><header><h2>${icon(g.icon)}${esc(g.name)}</h2><span>${items.length} 项</span></header>
        ${items.map(({row})=>link(row.link,`${marker(row)}<span class="faq-question">${esc(row.question)}</span>
          <span class="run-scope">${esc(row.scope)}</span>${runBadge(row)}${icon('right',14)}`,'faq-link run-row',`data-run-id="${row.id}"`)).join('')}</section>`;
    }).join('');
    $('#run-list').innerHTML=`<small>${matches.length} 条记录</small>`+(html||'<div class="empty panel">没有匹配的测试记录</div>');
  }
  search.oninput=topic.onchange=draw;
  status.onchange=count.onchange=()=>{
    const path=count.value?'/'+(status.value||'all')+'/'+count.value:status.value?'/'+status.value:'';
    replaceReportUrl('#records/faq'+path);
    draw();
  };
  draw();
}
function dashboardReceipt(n){
  const item=recentRun.dashboardRetry?.logs[n];
  if(!item)return '';
  const fields=['后台编号匹配',item.billMatched?'金额一致':'金额待核对'];
  if(item.retries!=null)fields.push('重试 '+item.retries+' 次');
  if(item.unsupported)fields.push('上游不支持 queries');
  if(item.flowId){
    const flag=v=>v==='yes'?'开启':v==='no'?'关闭':'未显示';
    fields.push('ZDR '+flag(item.zdr),'回退 '+flag(item.fallback),'数据收集 '+(item.collection==='deny'?'拒绝':item.collection==='allow'?'允许':'未显示'));
    if(item.policy)fields.push('DataPolicyFilter '+item.policy.join(' → '));
    if(item.azure)fields.push('Azure');
  }
  return `<p class="run-log-proof">${esc(fields.join(' · '))}　<small>${esc(time(item.at))}</small></p>`;
}
function runReceipt(n){
  const c=recentRun.events[n],rate=recentRun.prices[n];
  const check=D.coverageRun?.receipts[n];
  const verified=check&&check.ref===c.ref?`<p>${esc(time(check.at))} · 回查日志 HTTP ${check.http} · ${check.matched?'请求、用量与实扣一致':'未完成匹配'}${check.delta!=null?' · 按原单价复算差额 '+esc(check.delta)+' 美元':''}${check.discountRate!=null?' · 计费系数 '+esc(check.discountRate):''}</p>`:'';
  return `<details class="run-receipt"><summary><b>${esc(n)}</b>　${esc(c.model)} · HTTP ${c.http} · ${esc(c.status)} · ${esc(c.meteredUsd)} USD</summary>
    <p>${esc(c.label)} · ${esc(c.route)} · ${c.elapsedMs} ms · ${esc(time(c.at))}</p>${verified}
    <div class="run-details">${[
      ['指定线路',c.requestedRoute?.join('、')],['返回线路',c.providerSeen],['返回模型',c.returnedModel],['结束原因',c.finish],
      ['正文字符',c.textLength],['输出上限',c.outputLimit],['推理 token',c.reasoning_tokens],
      ['输入 token',c.log_prompt_tokens],['输出 token',c.log_completion_tokens],['前序请求',c.parent],
      ['重排索引',c.rankIndices?.join('、')],['分数',c.scores?.join('、')],['预期首位索引',c.expectedIndex],
      ['转写词数',c.wordCount],['前两词合并',c.mergedPrefix==null?null:c.mergedPrefix?'是':'否'],['时间戳（秒）',c.mergedTimes?.map(t=>t.join('–')).join('、')],['音频秒数',c.durationSec]
    ].filter(([,v])=>v!=null&&v!=='').map(([k,v])=>`<span>${k} <b>${esc(v)}</b></span>`).join('')}</div>
    <p>${Object.entries(c.checks||{}).map(([key,yes])=>(yes?'✓ ':'× ')+esc(key)).join('　')||'未取得可核验的业务结果'}</p>
    ${c.input?`<div class="proof-pair"><p>输入 ${esc(c.input)}</p><p>预期 ${esc(c.expected)}　实际 ${esc(c.output)}</p></div>`:''}
    ${dashboardReceipt(n)}
    ${rate?`<p>${esc(rate.provider)}　输入 ${rate.input} × ${rate.inputPrice}，输出 ${rate.output} × ${rate.outputPrice}（美元 / 百万 token）。计费系数 ${rate.multiplier}，实扣减原始估算为 ${esc(rate.unroundedDelta)} 美元，按六位小数复算后差额为 ${esc(rate.delta)} 美元。${ext(rate.source,'模型价格')}</p>`:''}
    ${c.policy?`<p>路由参数　<code>${esc(JSON.stringify(c.policy))}</code></p>`:''}
    <small>脱敏请求摘要 ${esc(c.ref)} · 已核对计费日志</small>
  </details>`;
}
function runProof(check,id){
  const proof=check.video;
  if(!proof)return check.source.startsWith('https://')?ext(check.source,'原文'):'';
  const label=esc(proof.task)+' 录像 · 第 '+proof.seq+' 步';
  if(proof.task===id)return `<button class="run-jump" type="button" data-frame-seq="${proof.seq}">${icon('play',13)}${label}</button>`;
  return link('#task/'+proof.task+'/check/'+proof.seq,label,'inline');
}
function playbackFor(row){
  return recentRun.films?.[row.films?.[0]]||row.recording;
}
function runPanel(id){
  const row=recentRun?.rows[id];
  if(!row)return D.currentRound?roundItem(id):'';
  const recording=playbackFor(row);
  const clips=(row.films||[]).map(key=>recentRun.films[key]).concat(row.recording);
  const questions=row.assertions.map((a,i)=>`<div class="accept-line" data-met="${a.met}">
    <div><small>验收 ${i+1}</small>${esc(a.expected)}</div>
    <div><b>${a.met?'符合预期':'不符合预期'}</b>${esc(a.actual)}<small>${esc(a.proof)}</small></div></div>`).join('');
  const source=D.currentRound&&row.round?roundProof(row):row.retest?retestFindings(row):row.presetReview?presetFindings(row):id==='ZDR11'?nodeSummary(row):'';
  return `<details class="run-panel panel" data-run-panel="${id}" open>
    <summary>${runBadge(row)}<strong>${esc(row.scope)}</strong><small>${esc(time(row.reviewedAt))} · 北京</small>${icon('down',16)}</summary>
    <div>${clips.length>1?`<div class="clip-select" role="group" aria-label="选择录像">${clips.map((rec,i)=>`<button type="button" data-clip="${i}" aria-pressed="${i===0}">${i===clips.length-1?'场景流程':esc(rec.title||'后台复查')}</button>`).join('')}</div>`:''}
      <div data-run-player>${runPlayback(recording)}</div>
      <section class="accept-checks" aria-label="逐条验收"><h3>验收结果</h3>${questions}</section>
      ${row.retest||row.presetReview?'':`<p class="run-next"><b>${row.status==='有问题'?'修复建议':'操作建议'}</b>　${esc(row.next)}</p>`}
      ${source}
      ${transactionTable(row)}
      ${row.references?.length?`<div class="flexline">${row.references.map(([label,url])=>ext(url,label)).join('')}</div>`:''}
      ${row.samples?.length?`<div class="flexline"><b>请求与账单</b>${row.samples.map(n=>link('#records/requests/'+n,n,'btn')).join('')}</div>`:''}
      ${row.calls.length&&!row.retest?`<h3>关联回执 · ${row.calls.length}</h3>${row.calls.map(runReceipt).join('')}`:''}
      <div class="flexline">${link('#records/faq',icon('left')+'全部记录','inline')}</div>
    </div></details>`;
}
function transactionTable(row){
  const entries=Object.entries(row.observations?.transactions||{});
  if(!entries.length)return '';
  const rows=entries.map(([name,e])=>{
    const {log,request}=e;
    const step=recentRun.films[row.films[0]].steps.find(s=>s.sample===name);
    const qty=e.seconds!=null?e.seconds+' 秒':log.input+' / '+log.output;
    const note=e.words?.map(w=>w[0]).join(' ')??e.output??(e.vectors?e.vectors.length+' 条向量':e.finish);
    const result=note===''?'正文为空':Array.isArray(note)?note.join(' '):note;
    const provider=e.provider||log.provider;
    const route=e.route||'chat/completions';
    return `<tr data-bill="${esc(name)}">
      <th scope="row">${frameButton(step.seq,name)}<small>${esc(time(e.at))}</small></th>
      <td>${esc(request.model)}<small>${esc([provider,'/v1/'+route].filter(Boolean).join(' · '))}</small></td>
      <td>HTTP ${esc(e.http)}<small>${esc(result||'')}</small></td>
      <td>${esc(qty)}<small>${e.reasoning?'其中推理 '+esc(e.reasoning):'命中 '+esc(log.matches)+' 笔'}</small></td>
      <td>$${esc(e.charged)}<small>${esc(e.ref)}</small></td></tr>`;
  }).join('');
  return `<section class="team-bills" aria-label="逐笔对账"><h3>请求与账单</h3>
    <div><table><thead><tr><th>定位录像</th><th>模型与接口</th><th>实际返回</th><th>输入 / 输出或时长</th><th>金额与编号摘要</th></tr></thead><tbody>${rows}</tbody></table></div></section>`;
}
function nodeSummary(row){
  const {comparison:z,nodes}=row.observations;
  return `<section class="run-nodes"><h3>节点明细</h3>
    <p>${ext(z.url,z.model)} · ${esc(z.method)} · ${z.samples.map(s=>esc(time(s.at))).join('、')}</p>
    <div class="run-table-wrap"><table><thead><tr><th>模型和供应商</th><th>区域及协议</th><th>目录 is_zdr</th><th>详情留存说明</th><th>项目证明</th></tr></thead>
    <tbody>${nodes.map(n=>`<tr><td>${ext(n.source,n.model)}<small>${esc(n.name)} · ${esc(n.endpoint)}</small></td>
      <td>${esc(n.region)} · ${esc(n.protocols.join(' / '))}</td><td>${String(n.is_zdr)}</td><td>${esc(n.retention)} ${frameButton(n.seq,'查看')}</td><td>无有效证明</td></tr>`).join('')}</tbody></table></div>
  </section>`;
}
function frameButton(seq,label){
  return seq?`<button type="button" class="run-jump" data-frame-seq="${seq}">${icon('play',12)}${esc(label)}</button>`:'';
}
function runPlayback(rec){
  if(!rec)return '';
  return `<section class="run-playback" aria-label="实验录像">
    <div class="run-film-heading"><h3>${rec.previous?'场景流程':'实验录像'}</h3>
      ${rec.previous||rec.supplement?`<span>${esc(time(rec.began))} · 请求按原回执时间单列</span>`:''}
      <span>${clock(Math.round(rec.durationMs/1000)*1000)} · ${rec.pages} 个页面 · ${rec.clicks} 次点击</span>
      <div class="flexline">${download('gw/'+rec.movie,'下载录像')}${download('gw/'+rec.record,'步骤与证据')}</div>
    </div>
    <div class="run-stage"><div class="run-screen">
      <video id="run-movie" controls playsinline preload="metadata" poster="gw/${esc(rec.poster)}" src="gw/${esc(rec.movie)}" aria-label="${esc(rec.task||rec.movie.split('/').at(-2))} 实验录像">浏览器无法播放此录像，请下载 MP4。</video>
      <div class="run-caption"><span data-run-caption></span><button type="button" class="run-jump" data-run-still>${icon('pic',15)}查看原帧</button></div>
    </div>
    <div class="run-timeline">
      <div class="run-film-heading"><b>操作步骤</b><span class="run-count"><b data-run-index>1</b> / ${rec.steps.length}</span>
        <button type="button" class="run-jump" data-run-follow title="滚动到当前播放步骤">${icon('reset',14)}定位当前</button>
        <progress class="run-progress" aria-label="步骤进度" max="${rec.steps.length}" value="1"></progress>
      </div>
      <ol aria-label="按时间定位">${rec.steps.map(s=>`<li><button type="button" data-seek-seq="${s.seq}"><span class="run-seq">${pad(s.seq)}</span><span>${esc(s.label)}</span><time>${clock(s.ms)}</time></button></li>`).join('')}</ol>
    </div></div>
    ${rec.segments.length>1?`<details class="run-sessions"><summary>分 ${rec.segments.length} 段采集 · 未录制登录过程</summary>
      ${rec.segments.map((s,i)=>`<span>第 ${i+1} 段　${esc(time(s.began))}（北京）</span>`).join('')}</details>`:''}
  </section>`;
}

const proofTime=iso=>new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'}).format(new Date(iso));
function requestLogRow(kind,method,title,input,expected,actual,body){
  const cell=(title,text)=>`<span class="proof-field"><small>${title}</small><span>${text}</span></span>`;
  return `<details data-proof="${kind}">
    <summary><span class="proof-method"><b>${method}</b>${title}</span>
      ${cell('输入',input)}${cell('预期',expected)}${cell('实际返回',actual)}${icon('down',15)}
    </summary><div class="proof-body">${body}</div>
  </details>`;
}
function proofSnippet(title,data){
  return `<div class="proof-code"><b>${esc(title)}</b><pre><code>${esc(JSON.stringify(data,null,2))}</code></pre></div>`;
}
function presetSamples(groups,receipts){
  const seconds=ms=>ms==null?'未观测到':(ms/1000).toFixed(3)+' 秒';
  const label=p=>p==='azure'?'Azure':'OpenAI';
  const byId=new Map(receipts.map(r=>[r.id,r]));
  return `<section class="proof-log" aria-label="预设生效时间">
    <div class="proof-heading"><h3>切换采样</h3><small>按请求发起时间排列，连续 5 次命中为稳定判据</small></div>
    ${groups.map(g=>{
      const old=label(g.target==='openai'?'azure':'openai'), goal=label(g.target);
      const verdict=g.stableMs==null?'尚未连续命中 5 次':g.lastOldMs==null?'首笔已走新线路':
        `末次旧线路与后续连续命中相隔 ${seconds(g.stableMs-g.lastOldMs)}`;
      return `<details class="preset-samples" open><summary>${old} → ${goal} · ${g.ids.length} 笔</summary>
        <div class="proof-compare">
          <div><small>首次命中 ${goal}</small><b>${seconds(g.firstMs)}</b></div>
          <div class="${g.oldCount?'proof-warning':''}"><small>最后一次走 ${old}</small><b>${seconds(g.lastOldMs)}</b>
            <span>${g.reverted?'首次命中新线路后又回到旧线路':'旧线路共 '+g.oldCount+' 笔'}</span></div>
          <div><small>连续命中新线路的起点</small><b>${seconds(g.stableMs)}</b><span>${verdict}</span></div>
        </div>
        <div class="preset-seq">${g.ids.map((id,i)=>{
          const e=byId.get(id),target=e.providerSeen===g.target;
          return `<span data-hit="${target}" title="${esc(id)} · ${label(e.providerSeen)} · ${esc(e.ref)}">${label(e.providerSeen)}<br>+${seconds(g.offsets[i])}</span>`;
        }).join('')}</div></details>`;
    }).join('')}
    <div class="proof-limit">各组从控制台确认新配置后计时，沿用同一密钥和请求参数。采样间隔与网络耗时会影响精度，不能据此断言所有节点同时生效。</div>
  </section>`;
}
function presetIntervalReport(t,brand,clock){
  const {groups,receipts}=t;
  const byId=new Map(receipts.map(e=>[e.id,e]));
  const sec=n=>n==null?'—':(n/1000).toFixed(3)+' 秒';
  const post=receipts.length-groups.length,miss=groups.reduce((s,g)=>s+g.oldCount,0);
  const starts=groups.map(g=>g.stableMs).filter(v=>v!=null);
  const range=starts.length?sec(Math.min(...starts))+' 至 '+sec(Math.max(...starts)):'尚未确认';
  const flips=groups.filter(g=>g.reverted).length,logs=receipts.filter(e=>e.dashboard).length;
  const rows=g=>{
    const calls=[g.baseline,...g.ids].map(id=>byId.get(id));
    return `<div class="proof-body">
      <div class="proof-endpoint"><b>保存成功 ${clock(g.zero)} · ${g.verb} ${g.http}</b>
      <span>${new Date(g.readback)-new Date(g.zero)} ms 后页面显示 ${brand(g.readbackTarget)} · 观察到 ${sec(g.offsets.at(-1))}</span></div>
      <div class="run-table-wrap"><table aria-label="${esc(g.id)} 逐笔请求">
      <thead><tr><th>样本</th><th>发起时间 · 北京</th><th>相对保存</th><th>预期</th><th>实际</th><th>HTTP / 输出</th><th>费用 USD</th><th>请求摘要</th><th>后台决策</th></tr></thead>
      <tbody>${calls.map((e,i)=>`<tr data-hit="${e.pass}"><td>${esc(e.id)}</td><td>${clock(e.at)}</td>
        <td>${i?'+'+sec(e.offset):'保存前对照'}</td><td>${brand(e.expected)}</td><td><b>${brand(e.providerSeen)}</b></td>
        <td>${e.http} / ${esc(e.answer)}</td><td>${esc(e.meteredUsd)}</td><td><code>${esc(e.ref)}</code></td>
        <td>${e.dashboard?brand(e.dashboard.provider.toLowerCase())+' · 无回退 · 0 重试':'—'}</td></tr>`).join('')}</tbody></table></div>
    </div>`;
  };
  return `<section class="switch-test" aria-label="预设生效时间">
    <div class="proof-heading"><h3>预设修改后，多久能连续走新线路？</h3><small>${groups.length} 轮 · ${receipts.length} 笔实调 · ${esc(t.charged)} 美元</small></div>
    <div class="proof-issue"><b>连续命中起点为 ${range}。</b> ${groups.length} 轮中有 ${flips} 轮首次命中新线路后又回到旧线路。保存后 ${post} 笔请求中，${miss} 笔仍走旧线路。${starts.length<groups.length?`另有 ${groups.length-starts.length} 轮未确认连续命中。`:''}</div>
    <div class="proof-heading"><span>以保存接口返回成功为 0 秒，按请求发起时间排列。展开各轮查看明细。</span>
      <span class="switch-key"><i></i>旧线路<i data-hit="true"></i>新线路 · 每格 1 笔</span></div>
    <div class="switch-grid">
      <div class="switch-head" aria-hidden="true"><span>切换方向 · 北京时间</span><span>实际选路顺序</span><span>首次命中新线路</span><span>末次旧线路</span><span>连续命中起点</span></div>
      ${groups.map(g=>`<details data-switch="${esc(g.id)}"><summary>
        <span><b>${esc(g.id)}　${brand(g.previous)} → ${brand(g.target)}</b><small>${clock(g.zero)}</small></span>
        <span><span class="switch-track" aria-hidden="true">${g.ids.map((id,i)=>`<i data-hit="${byId.get(id).pass}" title="${esc(id)}　+${sec(g.offsets[i])}　${brand(byId.get(id).providerSeen)}"></i>`).join('')}</span>
          <small>${g.oldCount} / ${g.ids.length} 笔走旧线路${g.reverted?' · 有回跳':''}</small></span>
        <span><em>首次命中</em>${sec(g.firstMs)}</span><span><em>末次旧线路</em>${sec(g.lastOldMs)}</span>
        <span><em>连续命中起点</em><b>${sec(g.stableMs)}</b><small>最后连续 ${g.tail} 笔</small></span>
        ${icon('down',16)}</summary>${rows(g)}</details>`).join('')}
    </div>
    <div class="proof-action"><b>如何读表</b><span>每轮先确认旧线路，再修改同一预设。沿用同一密钥，约每秒发一笔。以末次旧线路后连续至少 5 笔且到本轮结束未回跳的第一笔为起点。采样间隔和网络耗时会影响精度，无法确定所有节点的切换时刻。</span></div>
    <details class="proof-more"><summary>请求参数与费用核对 · ${receipts.length} 笔账单 · ${logs} 笔后台决策 ${icon('down',16)}</summary>
      <div class="proof-pair">${proofSnippet('POST /v1/chat/completions',t.input)}
      <div>${receipts.length} 笔均返回 HTTP 200、Standard 和 693。请求没有指定供应商，预设关闭回退。<p>其中 ${groups.length} 笔是修改前的对照。按请求编号核对费用，余额减少 ${esc(t.observedDelta)} 美元。临时密钥已撤销，预设已删除。</p></div></div></details>
  </section>`;
}
function presetFindings(row){
  const p=row.presetReview, tests=p.requests.filter(c=>c.scope==='temporary');
  const [early,late]=['PS9','PS10'].map(id=>tests.find(c=>c.id===id));
  const brand=name=>({openai:'OpenAI',azure:'Azure'}[name]||esc(name));
  const exactClock=iso=>new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',hour:'2-digit',minute:'2-digit',second:'2-digit',fractionalSecondDigits:3,hourCycle:'h23'}).format(new Date(iso));
  const request=c=>{
    const log=c.dashboard, blocked=c.scope==='configured', wrong=c.outcome==='选路不符';
    const wanted=blocked?'确认连通性':c.expectedRoute==='拒绝'?'拒绝 · 零扣费':brand(c.expectedRoute)+' · 693';
    const got=blocked?'429 · 余额不足':c.http===404?'404 · 零扣费':brand(c.provider)+' · '+esc(c.answer);
    const output={http:c.http,model:c.returnedModel?c.model:undefined,provider:c.provider,service_tier:c.tier,
      answer:c.answer,error:log?.reason||(blocked?'余额不足':undefined),
      prompt_tokens:c.prompt_tokens,completion_tokens:c.completion_tokens,charged_usd:c.charged};
    const evidence=log?.flowId?'决策日志 · '+brand(log.provider)+' · ZDR 开启 · 禁止训练 · 回退关闭 · 重试 '+esc(log.retries)+' 次':
      log?.all404?'同一请求号在列表显示两行 404。两行均为零扣费，按一笔统计。':'未进入可核验的模型选路。';
    return requestLogRow(wrong?'mismatch':'preset',esc(c.id),esc(exactClock(c.at)),esc(c.label),wanted,
      wrong?`<strong>${got}</strong>`:got,
      `<div class="proof-endpoint"><code>POST /v1/chat/completions</code>${frameButton(c.seq,'看后台记录')}</div>
      <div class="proof-pair">${proofSnippet('实际输入',c.input)}${proofSnippet('响应与计费摘录',output)}</div>
      <div class="proof-limit">${evidence}</div><small>请求编号摘要 ${esc(c.ref)} · ${c.elapsedMs} ms</small>`);
  };
  return `<section class="run-nodes" aria-label="预设核验">
    ${p.timing?presetIntervalReport(p.timing,brand,exactClock):''}
    <div class="proof-heading"><h3>原录像 · 预设已改回 Azure，下一笔仍走 OpenAI</h3>
      <div class="proof-jumps">${frameButton(p.restoreSeq,'看变更提示')}${frameButton(early.seq,'看异常选路')}</div></div>
    <div class="proof-compare">
      <div><small>预期 · PS9</small><b>只走 Azure</b><span>保存时提示立即生效。请求没有指定供应商。</span></div>
      <div class="proof-warning"><small>${icon('issue',15)} 详情回读后 ${early.afterSaveSeconds.toFixed(3)} 秒</small>
        <b>仍走 <mark>${brand(early.provider)}</mark></b><span>后台显示回退关闭，重试 0 次。答案正确，选路不符。</span></div>
      <div><small>详情回读后 ${late.afterSaveSeconds.toFixed(3)} 秒 · PS10</small><b>恢复到 ${brand(late.provider)}</b>
        <span>同一密钥、同一请求。这是原录像中变更后的第二笔请求。</span>${frameButton(late.seq,'看恢复后的选路')}</div>
    </div>
    <div class="proof-action" data-timing-gap><b>原始采样</b><span>北京时间 ${esc(exactClock(p.changes.azure.at))} 控制台已显示 Azure。PS9 和 PS10 的发起时间相隔 ${(late.afterSaveSeconds-early.afterSaveSeconds).toFixed(3)} 秒，期间没有采样。上表为独立复测。</span></div>
    <div class="proof-action"><b>建议</b><span>${esc(row.next)}</span></div>
    <section class="proof-log" aria-label="配置体验">
      <div class="proof-heading"><h3>5 组配置均可保存，刷新后值一致</h3>${frameButton(p.readbackSeq,'看回读')}</div>
      <div class="proof-limit">从新建到保存，录像内操作约 ${Math.round(p.formMs/1000)} 秒、${p.formClicks} 次点击，含试选与冲突检查。时间来自自动操作。</div>
      <div class="proof-grid">
        ${p.configuration.map(([name,value,feedback,seq])=>`<div class="preset-setting"><b>${esc(name)}</b><span>${esc(value)}</span><span>${esc(feedback)}</span>${frameButton(seq,'看操作')}</div>`).join('')}
      </div>
    </section>
    <section class="proof-log" aria-label="预设请求日志">
      <div class="proof-heading"><h3>原录像 · ${tests.length} 笔实测 · ${tests.filter(c=>c.outcome==='选路不符').length} 笔选路不符</h3><small>${esc(p.charged)} 美元 · 临时密钥和预设已清理</small></div>
      <p>GPT-4.1 mini · 21 × 33，预期只输出 693。${ext(p.source,'参数优先级')}允许请求显式覆盖预设。展开查看输入、返回和费用。</p>
      <div class="proof-grid">
        <div class="proof-columns" aria-hidden="true"><span>请求 · 北京时间</span><span>条件</span><span>预期</span><span>实际</span></div>
        ${tests.map(request).join('')}
      </div>
      <div class="proof-limit">${icon('info',15)}<span>成功请求均返回 Standard，后台均显示 ZDR 开启、禁止训练。未独立验证上游留存、延迟偏好达成率或所有服务等级。</span></div>
    </section>
    <details class="proof-more"><summary>另有 2 笔因余额不足被拦截，未计入选路判定 ${icon('down',15)}</summary>
      <div class="proof-grid">${p.requests.filter(c=>c.scope==='configured').map(request).join('')}</div>
    </details></section>`;
}
function mountRunPlayback(id,initialStep,clipIndex=0){
  const row=recentRun?.rows[id];
  const clips=row?(row.films||[]).map(n=>recentRun.films[n]).concat(row.recording):[D.coverageRun?.films[id]];
  const rec=clips[clipIndex],video=$('#run-movie');
  if(!video||!rec)return;
  const root=video.closest('.run-panel'),caption=$('[data-run-caption]',root);
  function switchClip(index,step){
    onLeave();
    const host=$('[data-run-player]',root);
    host.innerHTML=runPlayback(clips[index]);
    mountRunPlayback(id,step,index);
  }
  for(const b of $$('[data-clip]',root)){
    b.setAttribute('aria-pressed',String(Number(b.dataset.clip)===clipIndex));
    b.onclick=()=>{if(clipIndex!==Number(b.dataset.clip))switchClip(Number(b.dataset.clip))};
  }
  const tray=$('.run-timeline ol',root),list=$$('[data-seek-seq]',tray);
  const counter=$('[data-run-index]',root),progress=$('.run-progress',root);
  let current=-1,manualUntil=0,frameId;
  // Only move the list. Scrolling a step into view via the document also moves the film.
  function reveal(center=false){
    const item=list[current];
    if(!item||!tray.clientHeight)return;
    const top=item.getBoundingClientRect().top-tray.getBoundingClientRect().top;
    if(center||top<3||top+item.offsetHeight>tray.clientHeight-3){
      tray.scrollTop+=top-(tray.clientHeight-item.offsetHeight)*(center?0.5:0.32);
    }
  }
  function mark(index,force=false){
    if(!list[index])return;
    if(index!==current){
      list[current]?.removeAttribute('aria-current');
      current=index;
      const s=rec.steps[index];
      list[index].setAttribute('aria-current','step');
      counter.textContent=String(s.seq);
      progress.value=s.seq;
      caption.title=caption.textContent=clock(s.ms)+'　'+s.label;
    }
    if(force||(!video.paused&&performance.now()>=manualUntil))reveal();
  }
  const match=seconds=>rec.steps.findLastIndex(s=>s.ms<=seconds*1000+0.5);
  const sync=()=>mark(match(video.currentTime));
  function follow(){
    manualUntil=0;
    mark(match(video.currentTime),true);
  }
  function frame(_,info){
    if(video.paused||video.seeking)return;
    const index=match(info.mediaTime);
    if(index!==current)mark(index);
    frameId=video.requestVideoFrameCallback(frame);
  }
  function stopFrames(){
    if(frameId!=null)video.cancelVideoFrameCallback?.(frameId);
    frameId=undefined;
  }
  function startFrames(){
    stopFrames();
    if(!video.paused&&video.requestVideoFrameCallback)frameId=video.requestVideoFrameCallback(frame);
  }
  function seek(s,still){
    video.pause();
    manualUntil=0;
    video.currentTime=(still?s.still:s.ms)/1000;
    mark(s.seq-1,true);
    if(still)video.scrollIntoView({block:'center',behavior:window.matchMedia?.('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
    else video.play().catch(()=>{});
  }
  const inspect=()=>{manualUntil=performance.now()+3500};
  tray.onwheel=tray.ontouchmove=tray.onkeydown=tray.onpointerdown=inspect;
  video.ontimeupdate=sync;
  video.onseeking=()=>{stopFrames();follow()};
  video.onseeked=video.onplay=()=>{follow();startFrames()};
  video.onpause=()=>{stopFrames();sync()};
  video.onended=()=>mark(list.length-1,true);
  root.onclick=e=>{
    const b=e.target.closest('[data-seek-seq],[data-frame-seq],[data-run-still],[data-run-follow]');
    if(!b)return;
    if(b.hasAttribute('data-run-follow')){
      manualUntil=0;
      reveal(true);
      return;
    }
    if(b.hasAttribute('data-run-still')){
      video.pause();
      const s=rec.steps[current];
      dialog(esc(s.label),`<img class="still" alt="${esc(s.label)}" src="gw/${esc(rec.movie.slice(0,rec.movie.lastIndexOf('/')+1))}${s.frame}.jpg">`);
      return;
    }
    if(b.dataset.frameSeq&&clipIndex!==0){switchClip(0,b.dataset.frameSeq);return}
    const s=rec.steps[Number(b.dataset.seekSeq||b.dataset.frameSeq)-1];
    if(s)seek(s,!!b.dataset.frameSeq);
  };
  mark(0);
  const observer=window.ResizeObserver?new ResizeObserver(()=>reveal()):null;
  observer?.observe(tray);
  const initial=rec.steps[Number(initialStep)-1];
  if(initial){
    root.open=true;
    if(video.readyState>=1)seek(initial,true);
    else video.onloadedmetadata=()=>seek(initial,true);
  }
  root.ontoggle=()=>{if(!root.open)video.pause();else reveal()};
  onLeave=()=>{
    stopFrames();
    observer?.disconnect();
    root.onclick=root.ontoggle=null;
    tray.onwheel=tray.ontouchmove=tray.onkeydown=tray.onpointerdown=null;
    video.onloadedmetadata=video.ontimeupdate=video.onseeking=video.onseeked=video.onplay=video.onpause=video.onended=null;
    video.pause();
    video.removeAttribute('src');
    video.load();
  };
}
