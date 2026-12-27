// Each review keeps its document sources, browser steps and offline checks distinct.
const docGrades={error:'确认不一致',stale:'内容过时',match:'本项一致'};
const docCategories={C01:'文档引用',C02:'截图与操作',C03:'示例与 API'};
const docBase='#scenes/consistency';
function docTag(grade){
  return `<span class="dr-grade" data-grade="${grade}">${docGrades[grade]}</span>`;
}
function docSourceLink(i){
  const d=D.guides.docs[i];
  return ext(guideDoc(i),d.title==='Overview'?d.path.split('/').at(-2)+' · '+d.title:d.title);
}
function docFindings(list,local=false){
  const findings=Object.keys(docGrades).flatMap(status=>list.filter(f=>f.status===status));
  return findings.map(f=>{
    const page=D.coverageRun.audit.pages[f.refs[0]];
    const frame=local?frameButton(f.step,'查看第 '+f.step+' 步'):
      link(docBase+'/'+f.case+'/'+f.step,icon('play',13)+'查看第 '+f.step+' 步','inline');
    return `<details class="dr-finding" data-finding="${f.key}">
      <summary>${docTag(f.status)}<b>${esc(f.title)}</b><small>${esc(page.title)}</small>${icon('down',14)}</summary>
      <div class="dr-evidence"><dl><div><dt>预期</dt><dd>${esc(f.expected)}</dd></div>
      <div><dt>实际</dt><dd><strong>${esc(f.actual)}</strong></dd></div>
      <div><dt>建议</dt><dd>${esc(f.fix)}</dd></div></dl>
      <div class="dr-trace">${esc(f.proof)}</div>
      <div class="dr-sources">${f.refs.map(docSourceLink).join(' ')}
        ${f.target!==undefined?ext(guideDoc(f.target),'建议目标 · '+D.guides.docs[f.target].title):''}
        ${f.dashboard?ext('https://infron.ai'+f.dashboard,'当前后台入口'):''}
        ${f.live?link('#records/requests/JB01','8 笔请求与日志','inline'):''}
        ${f.static?'<small>按原文解析</small>':frame}</div>

      </div></details>`;
  }).join('');
}
function docObservation(a,key){
  if(key==='C03'){
    const s=a.schema;
    return `<details class="panel dr-inspect"><summary>查看目录字段核对表 · ${s.models} 个模型 / ${s.providers} 条节点记录</summary>
      <div><small>GET /v1/models　${esc(time(a.previousAt))}、${esc(time(a.observedAt))} · ${a.sameSchemaCounts?'两次统计一致':'取第二次结果'}</small>
      <div class="dr-scroll"><table><thead><tr><th>字段</th><th>文档类型</th><th>必填</th><th>缺失</th><th>null</th><th>小数</th></tr></thead><tbody>
      ${s.fields.map(f=>`<tr><td><code>${esc(f.name)}</code></td><td>${esc([f.type].flat().join(' / '))}</td><td>${f.required?'是':'否'}</td>
      <td class="${f.required&&f.missing?'dr-bad':''}">${f.missing}</td><td class="${f.nulls?'dr-bad':''}">${f.nulls}</td><td class="${f.type==='integer'&&f.fractional?'dr-bad':''}">${f.fractional}</td></tr>`).join('')}
      </tbody></table></div><small>缺失与空值分列。一个模型可涉及多项差异。</small>
      <div class="dr-scroll"><table><thead><tr><th>节点字段</th><th>接口定义</th><th>实际返回条数</th></tr></thead><tbody>
      ${s.providerFields.map(f=>`<tr><td><code>${esc(f.name)}</code></td><td>${f.documented?'已列出':'未列出'}</td><td>${f.seen}</td></tr>`).join('')}
      </tbody></table></div></div></details>`;
  }
  if(key==='C02')return `<details class="panel dr-inspect"><summary>查看 ${a.controls.length} 个后台页面的实测控件</summary>
    <div><small>按可见文字匹配。没有提取到标签时，可回看对应画面。原链接于 ${esc(time(a.redirect.at))} 再次打开，落在 ${esc(a.redirect.route)}。</small>
      ${a.controls.map(c=>`<div class="dr-control">${frameButton(c.step,'第 '+c.step+' 步')}<code>${esc(c.page)}</code><span>${esc(c.labels.join(' · ')||'未匹配到预选标签')}</span></div>`).join('')}</div></details>`;
  return '';
}
function docReview(key){
  if(D.currentRound)return roundDocs(key);
  const run=D.coverageRun,a=run.audit,t=a.stats,c=a.cases.find(x=>x.id===key);
  const title=`<div class="directory-top"><h1>文档一致性</h1><div class="flexline">
    ${download('gw/Infron-doc-audit.json','逐页数据')}${link('#records/coverage','录像与步骤','inline')}</div></div>`;
  if(c){
    const rec=run.films[key],findings=a.findings.filter(f=>f.case===key);
    return `<div class="dr-body">
      <div class="dr-sources">${link(docBase,icon('left',14)+'文档一致性','inline')}
        ${a.cases.map(k=>link(docBase+'/'+k.id,k.id+' · '+docCategories[k.id],key===k.id?'dr-active':'inline')).join('')}</div>
      <section class="panel dr-info"><h1>${esc(c.question)}</h1><p>${esc(c.role)} · ${esc(c.scenario)}</p>
        <dl><div><dt>验收条件</dt><dd>${esc(c.accept)}</dd></div><div><dt>测试流程</dt><dd>${esc(c.process)}</dd></div></dl></section>
      <section class="run-panel dr-player panel" data-run-panel="${key}"><div>
        ${runPlayback(rec)}<p class="dr-trace">${esc(time(rec.began))} · ${esc(c.scope)}</p></div>
        ${docObservation(a,key)}
        <section class="panel dr-list"><h2>核对结果 · ${findings.length}</h2>${docFindings(findings,true)}</section>
      </section></div>`;
  }
  const pages=key==='pages';
  return `<div class="dr-body">${title}${sceneViews('consistency')}
   <div class="dr-cases">${a.cases.map(c=>{
      const rec=run.films[c.id];
      return link(docBase+'/'+c.id,`<span>${c.id}　${docCategories[c.id]}</span><b>${esc(c.question)}</b>
        <small>${icon('play',12)} ${clock(rec.durationMs)}　${rec.steps.length} 步</small>`,'panel dr-case');
   }).join('')}</div>
   <div class="dr-strip">
     <nav class="explore-switch" aria-label="核对数据视图">${link(docBase,'核对结果 · '+a.findings.length,'',pages?'':'aria-current="page"')}
       ${link(docBase+'/pages','逐页证据 · '+t.pages,'',pages?'aria-current="page"':'')}</nav>
     <small>${t.images} 处配图 · ${t.blocks} 段代码 · ${t.specs} 份接口定义</small>
   </div>
   <section class="panel dr-list">
      <div class="run-filters">
      <label class="search">${icon('search',16)}<input type="search" id="dr-search" aria-label="查找文档或字段" placeholder="文档、入口、字段或型号"></label>
      ${pages?select('dr-scope','按证据类别筛选',[['','全部页面'],['images','有配图'],['specs','有接口定义'],['code','有代码示例'],['broken','有失效引用'],['dashboard','涉及后台']],''):
        select('dr-scope','按核对主题筛选',[['','全部主题'],...Object.entries(docCategories)],'')+
        select('dr-grade','按核对结果筛选',[['','全部结果'],['issue','不一致与过时'],...Object.entries(docGrades).map(([k,s])=>[k,s+' · '+(t.results[k]||0)])],'')}
      <button class="text-btn" id="dr-clear">重置</button><small id="dr-count" role="status"></small>
      </div>
      <p class="dr-trace">${pages?'逐页列出可复查的证据。未列出问题的页面仍可能有未验证的行为。':'按问题合并重复出现的位置。点击查看预期、实际、原文和建议。'} 行号按官方 Markdown 计算。</p>
      <div id="dr-results"></div>
    </section>
    <details class="panel dr-inspect"><summary>检查范围与限制</summary><div>
     <p>取自 ${esc(time(a.checkedAt))} 归档的 ${t.pages} 页 Infron 文档。逐页比对标题与正文摘要，核对 ${t.references} 条跨页引用，并提取 ${t.dashboard} 个后台链接。</p>
     <p>${t.uniqueImages} 个独立图片文件中，${t.raster} 张经过文字识别，另有 ${t.uniqueImages-t.raster} 个 SVG。比对涉及 ${a.controls.length} 个实际后台页面。第三方客户端和不同权限下的界面未全部复现。</p>
     <p>Python 语法检查 ${t.languages.python} 段，${t.pythonErrors} 段报错。TypeScript ${t.tsParsed} 段解析通过。${t.languages.json} 段 JSON 中有 ${t.jsonParsed} 段可直接解析，另含局部片段及故意构造的错误输入。${t.parsed} / ${t.bodies} 份 cURL 请求体可作为 JSON 解析。</p>
     <p>${t.specs} 份 OpenAPI 定义涉及 ${t.endpoints} 个不同方法与路径。实测数据来自模型目录和聊天补全，其他接口只做静态检查。</p>
    </div></details></div>`;
}
function docEvidence(p){
  const ranges=p.code.map(b=>'L'+b.line+' '+b.lang+(b.check==='syntax-error'?' · 语法错误 L'+b.errorLine:b.check==='fragment'?' · 未独立解析':b.parses===false?' · 需上下文':''));
  const items=[['失效引用',p.broken.map(l=>'L'+l)],['后台地址',p.dashboard.map(t=>'L'+t.line+' '+t.target)],
    ['接口定义',p.specs],['代码块',ranges],['模型名',p.models.map(m=>'L'+m.line+' '+m.value+(m.listed?'':' · 目录未命中'))],
    ['图片',p.images.map(f=>'L'+f.line+' '+f.format.toUpperCase()+' '+(f.width?f.width+' × '+f.height:'')+(f.brand?' · OneRouter':''))],
    ['站内引用',p.targets.map(d=>'L'+d.line+' '+d.target)]];
  return `<details class="dr-finding" data-review-page="${p.id}"><summary><code>${String(p.id+1).padStart(3,'0')}</code>
    <b>${esc(p.title)}</b><small>${p.images.length} 图 · ${p.code.length} 代码块 · ${p.specs.length} 接口定义</small>${icon('down',14)}</summary>
    <div class="dr-evidence"><div class="dr-sources">${docSourceLink(p.id)}<small>HTTP 200 · ${esc(time(p.receivedAt))}</small></div>
    <p class="dr-trace">${esc(p.path)}</p><dl>${items.filter(([,v])=>v.length).map(([k,v])=>`<div><dt>${k}</dt><dd>${v.map(esc).join('　')}</dd></div>`).join('')}</dl>
    <small>Markdown SHA-256　${esc(p.sourceSha256)}</small></div></details>`;
}
function mountDocReview(key){
  const input=$('#dr-search');
  if(!input)return;
  const pages=key==='pages',a=D.coverageRun.audit,scope=$('#dr-scope'),grade=$('#dr-grade');
  const draw=()=>{
    const words=input.value.toLowerCase().trim().split(/\s+/);
    const matches=s=>words.every(w=>s.toLowerCase().includes(w));
    const selected=pages?a.pages.filter(p=>(!scope.value||p[scope.value].length)&&matches(JSON.stringify(p))):
     a.findings.filter(f=>(!scope.value||scope.value===f.case)&&(!grade.value||
       (grade.value==='issue'?['error','stale'].includes(f.status):grade.value===f.status))&&
       matches([f.key,f.title,f.actual,f.expected,f.fix,f.proof,...f.refs.map(i=>a.pages[i].path)].join(' ')));
    $('#dr-count').textContent=selected.length+(pages?' 页':' 条');
    $('#dr-results').innerHTML=!selected.length?'<div class="empty">没有匹配的记录</div>':
      pages?selected.map(docEvidence).join(''):docFindings(selected);
  };
  input.oninput=scope.onchange=draw;
  if(grade)grade.onchange=draw;
  $('#dr-clear').onclick=()=>{input.value=scope.value='';if(grade)grade.value='';draw();input.focus()};
  draw();
}
