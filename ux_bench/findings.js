function issuesPage(id){
  const item=issues[id];
  if(item){
    const ss=item.evidence.map(ref=>byStep(ref).steps.find(s=>s.id===ref));
    const relatedTasks=[...new Set(item.evidence.map(byStep))];
    const focus=ss[0],clip=item.focus;
    const action=clip?`<a class="btn primary" href="#watch/${clip.task}/${clip.step}">${icon('play',15)}从 ${clock(tasks[clip.task].movie.steps[clip.step-1].ms)} 看录像</a>`:'';
    app.innerHTML=`<a class="crumb" href="#issues">${icon('back')}问题与证据</a>
      <div class="heading"><div><div class="flex"><span class="severity ${item.level}">${D.levels[item.level]}</span>${esc(item.id)} · ${esc(item.area)}</div><h1>${esc(item.title)}</h1></div>${action}</div>
      <div class="issue-body">
       <article class="panel padded">${[['观察到的现象',item.observation],['对用户的影响',item.impact],['改进建议',item.fix],['复测通过条件',item.verify]].map(([k,v])=>`<section><h3>${k}</h3><p>${esc(v)}</p></section>`).join('')}
        ${isOR?`<a href="#compare/${byStep(focus.id).id}" class="related">同题对比 ${icon('right')}</a>`:`<a href="reports/v0.7/index.html#issues/${item.id}" class="related">记录处理进度 ${icon('right')}</a>`}
       </article>
       <section class="panel padded issue-evidence">${clip?`<a class="clip-link" href="#watch/${clip.task}/${clip.step}">${icon('play',16)} ${clip.task} · ${esc(clip.note)}${icon('right',16)}</a>`:''}<h2>${evidenceName} <small>${ss.length} 个步骤</small></h2>
         <a class="snapshot" href="${stepPath(byStep(focus.id).id,+focus.id.split('-')[1])}"><img src="${shot(focus)}" alt="${esc(focus.action)}"></a>
         ${ss.map(s=>`<a class="related" href="${stepPath(byStep(s.id).id,+s.id.split('-')[1])}"><b>${s.id}</b> ${esc(s.action)}${icon('right')}</a>`).join('')}
       </section>
      </div><h2 class="section-label">关联任务</h2><div class="panel task-table">${relatedTasks.map(row).join('')}</div>`;
    return;
  }
  app.innerHTML=head(D.product+' 问题与证据',`共记录 ${D.issues.length} 项问题，其中 ${D.issues.filter(i=>i.level==='high').length} 项优先修复。选择问题查看影响、原始画面和复测条件。`,
    isOR?`<a class="btn" href="openrouter/issues.json" download>${icon('download')}下载问题清单</a>`:`<a class="btn" href="reports/v0.7/issues.csv" download>${icon('download')}下载问题清单</a>`)+
    `<div class="filters">${queryBox('搜索问题、角色或编号',filters.term)}${scenesFilter()}
    ${dropdown('level','按优先级筛选',[['','全部优先级'],...Object.entries(D.levels)],filters.level)}${btn('reset',icon('reset',16)+' 重置','text-btn')}</div><div id="issue-list"></div>`;
  refreshIssues();
}
function refreshIssues(){
  const list=D.issues.filter(i=>(!filters.level||filters.level===i.level)&&
    (!filters.scene||i.evidence.some(s=>sceneOf(byStep(s).id).id===filters.scene))&&
    matches([i.title,i.area,i.observation,i.id,...i.evidence.flatMap(s=>[s,people[byStep(s).role].name,people[byStep(s).role].actor])].join(' ')));
  const levelOrder={high:0,medium:1,low:2};
  list.sort((a,b)=>levelOrder[a.level]-levelOrder[b.level]);
  $('#issue-list').innerHTML=list.length?`<div class="panel issues-list">${list.map(i=>{
    const ids=[...new Set(i.evidence.map(s=>byStep(s).id))];
    return `<a class="issue-item" href="#issues/${i.id}"><span class="severity ${i.level}">${D.levels[i.level]}</span>
      <span><strong>${esc(i.title)}</strong><small>${i.id} · ${esc(i.area)} · ${esc(ids.map(id=>people[tasks[id].role].name).filter((n,j,a)=>a.indexOf(n)===j).join('、'))}</small></span>
      <span class="issue-count">${ids.join('、')} · ${i.evidence.length} 步证据</span>${icon('right')}</a>`;
  }).join('')}</div>`:noResults();
}
function prerequisiteList(){
  const missing=D.tasks.filter(t=>t.requires&&!t.movie&&t.outcome==='blocked');
  if(!missing.length)return '';
  const groups=new Map();
  const labels={登录:'账户与账单权限',试用:'独立试验台',团队:'团队成员权限',调用:'实际调用与回执'};
  for(const t of missing){
    if(!groups.has(t.requires))groups.set(t.requires,[]);
    groups.get(t.requires).push(t);
  }
  return `<details class="prerequisites"><summary>查看 ${missing.length} 项尚未录制的任务及所需条件</summary>
    ${[...groups].map(([key,list])=>`<div class="diff-line"><strong>${esc(labels[key]||key)} · ${list.length}</strong>
      ${list.map(t=>`<a href="#task/${t.id}"><b>${t.id}</b>${esc(t.title)}</a>`).join('')}</div>`).join('')}
    </details>`;
}
function method(){
  const s=D.stats;
  const examples=[
    ['01','定义任务','先写用户遇到的场景、角色背景、访问阶段、入口与限制，再列出能从页面验证的完成条件。首次、回访和故障情境来自任务设定。'],
    ['02','按角色操作','同一 Codex 会话了解任务和站点界面，再按角色编写并执行交互脚本。手机任务使用窄屏视口。站点间不共享账户数据。'],
    ['03','留存过程','从任务入口加载后开始录制 Chromium 标签页。光标和按键提示来自实际输入事件，文字输入不写进键盘日志。切页时部分底层事件可能丢失，步骤本身保留。'],
    ['04','逐条判定','逐条对照条件与可见证据。缺少同档型号、可用团队或可核对的记录时注明限制。相同条件且两站均有本轮实录的任务才纳入横向统计。']
  ];
  const env=cohort?.execution;
  app.innerHTML=head('评测方法','本轮由 AI 模拟角色执行。结果描述本次任务表现，不能推算真人成功率或留存率。',
    `<a class="btn primary" href="${assets}benchmark.json" download>${icon('download')}导出基准题目</a>`)+
  `<section class="panel padded method-overview"><h2>${D.product} · 本轮范围</h2>
    ${env?`<div class="review-meta"><div><b>被测产品 · ${esc(D.product)}</b><small>${esc(D.origin)}</small></div><div><b>Agent · ${esc(env.agent.name)}</b><small>${esc(env.mode)}</small></div><div><b>模型 · ${esc(env.model.name)}</b><small>${esc(env.model.source)}</small></div></div>`:''}
    <div class="stats">${[['角色任务',D.tasks.length+' 条',D.roles.length+' 个角色 · '+D.scenarios.length+' 个场景'],
    ['目标完成',s.complete+' / '+s.missions,s.outcomes.done+' 条直接完成 · '+s.outcomes.detour+' 条绕路完成'],
    [evidenceName,s.steps+' 步',s.images+' 张独立画面'],['操作录像',filmTasks.length+' 条',filmTasks.reduce((n,t)=>n+t.movie.steps.length,0)+' 个带时间点的动作']].map(([a,b,c])=>`<div><span>${a}</span><strong>${b}</strong><small>${c}</small></div>`).join('')}</div>
    ${isOR&&tasks.T1?.requires?`<p>${esc(tasks.T1.review)} <a href="#task/T1">查看团队接入前提 ${icon('right',14)}</a></p>`:''}
    ${prerequisiteList()}
    <p>${s.outcomes.partial} 条部分完成，${s.outcomes.failed} 条未完成。${isOR?`另有 ${s.outcomes.blocked} 条条件受限，其中 ${D.tasks.filter(t=>t.movie&&t.outcome==='blocked').length} 条留有录像。${s.outcomes.pending?'还有 '+s.outcomes.pending+' 条待测。':''}受限或待测的任务不计入分母。`:`初测的 42 项任务与 ${D.probes.length} 项专项检查、${s.runs} 次公开路径复测分开统计。`}<a href="reports/index.html">历史报告 ${icon('right',14)}</a></p>
  </section>
  <div class="cols separated method-cols">
    <section class="panel padded"><h2>怎样执行一次评测</h2>${examples.map(([i,k,v])=>`<div class="method-step"><span class="seq">${i}</span><div><h3>${k}</h3><p>${v}</p></div></div>`).join('')}
      <a class="related" href="#watch/D1">从开发者搜索基础版看完整流程 ${icon('right')}</a>
    </section>
    <section class="panel padded"><h2>怎样判断任务结果</h2>
    ${[['done','所有完成条件满足，沿预期路径完成。'],['detour','所有完成条件满足，但要尝试替代路径或恢复设置。'],['partial','满足了部分条件，未完成全部目标。'],['failed','关键目标明确失败，或全部条件未满足。'],['blocked','前置条件不具备，或缺少可判定证据。单列，不算成功。']].map(([v,desc])=>`<div class="rule">${mark({outcome:v})}<span>${desc}</span></div>`).join('')}
    <h3>如何解读录像</h3><p>Infron 初测保留截图，后续录像重走相同目标。OpenRouter 的步骤图直接选自当次原始录制。分项检查不替代整体判定。录像时长包含阅读停留、脚本与渲染开销。</p>
    <p>公开功能只使用模型目录、定价和文档等公开页面。OpenRouter 的 N1、N4 和 P1 使用独立访客配置，其他公开项目使用原浏览器配置。未进入原账号的消费、日志或团队管理页面。浏览器状态与网站菜单可能影响键盘动作数。</p>
    <p>这是一次非盲的产品走查。操作者已了解站点，并针对各站分别实现操作路径。未获得精确模型快照，不能据此排名 Agent 或模型。具体执行范围见各段录像。</p>
    </section></div>
  <section class="panel padded separated"><h2>复用这套基准</h2><p>先固定产品、场景、角色、入口、设备、前置任务与完成条件。新一轮保留同一题号，独立记录每次执行。对比时只比较相同条件的任务。题面文件不含初测答案。</p>
    <div class="flex links">${cohort?.has_kit?`<a class="btn primary" href="JourneyBench-kit-v0.9.zip" download>${icon('download')}下载任务包和复算示例</a>`:''}<a class="btn" href="${assets}benchmark.json" download>${icon('download')}题目 JSON</a><a class="btn" href="${assets}results.json" download>${icon('download')}结果 JSON</a>
    ${cohort?`<a class="btn" href="suite.json" download>${icon('download')}公共题面</a><a class="btn" href="comparison.json" download>${icon('download')}对照与执行配置</a>
    <a class="btn" href="${assets}attempts.json" download>${icon('download')}本产品评分记录</a>
    <a class="btn" href="scores.json" download>${icon('download')}双站复算结果</a>
    <a class="btn" href="${assets}example-D2.json" download>${icon('download')}D2 评分示例</a>`:''}
    <a href="reports/index.html">Infron 历史报告</a><a href="batches.html">历史实站批次</a></div>
  </section>`;
}
