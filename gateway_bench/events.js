let playOnOpen=false;
function catalogUrl(f){
  const params=new URLSearchParams();
  if(f.role)params.set('role',f.role);
  if(f.q)params.set('q',f.q);
  let path=scenePath(f.source,f.byRole);
  if(!f.source){
    if(f.byRole){
      if(f.industry)params.set('industry',f.industry);
      if(f.track)params.set('track',f.track);
      if(f.scope)params.set('scope',f.scope);
    }else if(f.industry)path+='/industry/'+f.industry+(f.track?'/'+f.track:'');
    else if(f.track)path='#focus/'+f.track;
    else if(f.scope)path=(Object.hasOwn(scenes,f.scope)?'#scenes/':'#focus/')+f.scope;
    for(const key of ['kind','model','phase','lane','area','status'])if(f[key])params.set(key,f[key]);
  }
  return path+(params.size?'?'+params:'');
}
function restoreSceneFilters(f){
  const params=new URLSearchParams(location.hash.split('?')[1]||'');
  f.q=params.get('q')||'';
  if(f.source){
    f.role=groupByRole(guideRoleRows(f.source)).find(g=>g.id===params.get('role'))?.id||'';
    return;
  }
  const options=sceneFilterOptions();
  for(const key of ['role','phase','lane','area','status']){
    const value=params.get(key);
    if(options[key][1].some(([id])=>id===value))f[key]=value;
  }
  if(f.byRole){
    const industry=params.get('industry'),track=params.get('track'),scope=params.get('scope');
    if(Object.hasOwn(D.faq.industries||{},industry))f.industry=industry;
    if(Object.hasOwn(topicById,track))f.track=track;
    if(Object.hasOwn(scenes,scope)||Object.hasOwn(C.tracks,scope))f.scope=scope;
  }
  if(params.has('kind')&&modelChoices(f).kinds.includes(params.get('kind')))f.kind=params.get('kind');
  if(params.has('model')&&modelChoices(f).models.includes(params.get('model')))f.model=params.get('model');
}
function syncSceneTabs(){
  const f=filters.scenes;
  if(f.source||!$('#results'))return;
  const other=$('.scene-views a:not([aria-current])');
  if(other)other.setAttribute('href',catalogUrl({...f,byRole:!f.byRole}));
}
function results(){
  const r=$('#results');
  if(!r)return;
  replaceReportUrl(catalogUrl(filters.scenes));
  r.innerHTML=catalog();
  syncSceneTabs();
}
function chooseCategory(value,mobile=false){
  const f=filters.scenes;
  f[f.byRole?'role':'track']=value;
  f.scope='';
  results();
  const current=$(mobile?'#role-picker':'.rail-item[aria-pressed=true]');
  current.focus({preventScroll:true});
  current.scrollIntoView({block:'nearest',inline:'nearest'});
}
function updateModels(kind,model,focus){
  const f=filters.scenes;
  f.kind=kind;
  f.model=modelChoices(f).models.includes(model)?model:'';
  results();
  document.getElementById(focus)?.focus({preventScroll:true});
}
// Route saved links into their task or record instead of recreating the former indexes.
function reportRoute(){
  const parts=location.hash.slice(1).split('?')[0].split('/'),[page,arg,site]=parts;
  if(page==='task'&&site==='zdr'){
    const destination=Object.hasOwn(faq,parts[3])?'task/'+parts[3]:'focus/privacy';
    replaceReportUrl('#'+destination);
    return destination.split('/');
  }
  const aliases={
    issues:'records',trials:'records',experiments:'records',retests:'records',
    recovery:'task/'+(Object.hasOwn(exercises,arg)?arg:'R01')+'/demo',
    debug:'focus/debug',diagnose:'focus/failure',lab:'records'
  };
  if(page==='compare'&&Object.hasOwn(tasks,arg)&&/^[123]$/.test(site)){
    const rows=comparisonRows(tasks[arg]).filter(r=>r.batch===A.id);
    aliases.compare=rows.length>1?comparePath(tasks[arg],rows).slice(1):'compare/'+arg;
  }
  if(!Object.hasOwn(aliases,page))return parts;
  replaceReportUrl('#'+aliases[page]);
  return aliases[page].split('/');
}
function navigate(preserve=false){
  const route=reportRoute();
  if(route[0]==='records'&&route.length===1&&(D.faqRun||D.regression))route.push(D.faqRun?'faq':'explore');
  if(D.currentRound&&route[0]==='records'&&['requests','blackbox'].includes(route[1])){
    route.splice(1,route.length,'faq');
    replaceReportUrl('#records/faq');
  }
  if(D.faqRun&&route[0]==='records'&&!['faq','requests','blackbox'].includes(route[1])){
    const target=Object.hasOwn(D.faqRun.rows,route[2])?['task',route[2],'check']:['records','faq'];
    route.splice(0,route.length,...target);
    replaceReportUrl('#'+route.join('/'));
  }
  const result=route[0]==='records'&&resultRoutes.has(route[1])?route.splice(1,1)[0]:'';
  const [page,arg,a,b,step,chapter]=route;
  if(page==='page'){replaceReportUrl('#scenes');}
  onLeave();onLeave=()=>{};
  if(modal.open)modal.close();
  const t=Object.hasOwn(tasks,arg)?tasks[arg]:null;
  const selected=page==='watch'&&sites.includes(arg)&&Object.hasOwn(tasks,a)?run(a,arg):null;
  let renderHome=home;
  pageKind=Object.hasOwn(pageLabels,page)?page:'scenes';
  const liveRun=page==='records'&&arg==='requests'&&D.coverageRun?.live;
  const external=D.blackbox&&page==='records'&&arg==='blackbox';
  const checking=D.faqRun&&page==='records'&&arg==='faq';
  const guides=page==='scenes'&&D.guides&&Object.hasOwn(guideAreas,arg);
  const reviewing=page==='scenes'&&arg==='consistency'&&D.coverageRun?.audit;
  if(reviewing)renderHome=()=>docReview(a);
  else if(guides)renderHome=()=>guidePage(arg,a);
  else if(liveRun)renderHome=()=>liveDirectory(a);
  else if(external)renderHome=()=>externalDirectory(a);
  else if(checking)renderHome=()=>runDirectory(a,b);
  else if(page==='records')renderHome=()=>recordsPage(arg,result);
  else if(t&&page==='task'){renderHome=()=>taskPage(t);}
  else if(page==='task'&&Object.hasOwn(faq,arg))renderHome=()=>plannedPage(faq[arg]);
  else if(page==='connect')renderHome=()=>connectionPage(arg,a);
  else if(!preserve&&page==='focus'){
    setCatalogScope(arg);
  }
  else if(selected){renderHome=()=>taskPage(tasks[a]);}
  else if(page==='watch'&&Object.hasOwn(tasks,a)){
    replaceReportUrl('#task/'+a);
    renderHome=()=>taskPage(tasks[a]);
  }
  else if(page==='compare')renderHome=()=>comparePage(t,a,b==='edit');
  else if(page==='videos'){setCatalogScope('recorded');replaceReportUrl('#focus/recorded');}
  else if(page==='method')renderHome=methodPage;
  else if(!preserve&&page==='scenes'&&arg==='roles'){
    const source=sceneSources.some(([id])=>id===a)?a:'';
    filters.scenes={...defaultFilters(),byRole:true,source};
  }
  else if(!preserve&&page==='scenes'&&arg==='industry'&&Object.hasOwn(D.faq.industries||{},a)){
    filters.scenes={...defaultFilters(),industry:a,track:Object.hasOwn(topicById,b)?b:''};
  }
  else if(!preserve&&page==='scenes'&&Object.hasOwn(scenes,arg)){
    filters.scenes={...defaultFilters(),scope:arg};
  }
  else if(!preserve&&page==='scenes')filters.scenes=defaultFilters();
  if(!preserve&&renderHome===home&&(page==='scenes'||page==='focus'))restoreSceneFilters(filters.scenes);
  app.dataset.view=page==='task'||selected?'detail':pageKind;
  navbar(selected||page==='task'&&(a==='records'||a==='check')?'records':pageKind);
  app.innerHTML=renderHome();
  if(renderHome===home)syncSceneTabs();
  if(!preserve){app.focus({preventScroll:true});window.scrollTo({top:0,behavior:'instant'});}
  if(guides)mountGuides(arg,a);
  if(reviewing)mountDocReview(a);
  if(page==='connect')mountSettings();
  mountRetest(page==='task'&&$('[data-retest]')?arg:undefined);

  if(liveRun)mountLive();
  else if(external)mountExternalFilter();
  else if(checking)mountRunFilters();
  else if(page==='records'){
    showJournal({id:a,batch:b,site:step,step:chapter,initial:true});
  }
  if($('[data-review-film]'))mountReviewFilm();
  if($('#run-movie'))mountRunPlayback($('[data-run-panel]').dataset.runPanel,page==='task'&&a==='check'||reviewing?b:null);
  if(page==='task'&&a==='check'&&$('.run-panel')){
    const panel=$('.run-panel');
    panel.open=true;
  }
  if(page==='task'&&t&&a==='demo'&&interactiveCases[t.id]){
    const panel=$('[data-demo]',app);
    panel.closest('.task-fold').open=true;
    panel.scrollIntoView({block:'start'});
    $('select[data-policy]',panel).focus({preventScroll:true});
  }
  if(!D.faqRun&&page==='task'&&t&&(a==='evidence'||a==='flow')){
    const panel=$(a==='flow'?'.qa-plan':'.qa-evidence');
    if(a==='flow'){panel.closest('details').open=true;chooseJourneyStep($('[data-qa-expand]',panel));}
    else {
      panel.open=true;
      const call=$$('.qa-call',panel).find(row=>row.dataset.call===b);
      if(call)call.open=true;
    }
    panel.scrollIntoView({block:'start'});
  }
  const log=$('[data-history]',app);
  if(log&&(selected||page==='task'&&a==='records'))log.closest('.task-history').open=true;
  if(log&&selected){
    const row=experimentRows(tasks[a]).find(r=>r.media===selected);
    if(row)openExperiment(log,row.key,b,playOnOpen,true);
  }else if(log&&page==='task'&&a==='records'){
    if(b&&$$('[data-entry]',log).some(el=>el.dataset.entry===b))openExperiment(log,b,step);
    else{
      $('#history-title',log).focus({preventScroll:true});
      log.scrollIntoView({block:'start'});
    }
  }
  playOnOpen=false;
}
document.addEventListener('input',e=>{
  if(e.target.id==='journal-query'){showJournal();return;}
  if(e.target.matches('[data-price]')){updateModelExample(e.target.closest('.model-example'));return;}
  if(e.target.id==='q'){filters[pageKind].q=e.target.value;results();}
});
document.addEventListener('change',e=>{
  const el=e.target;
  if(el.id==='scene-source'){
    location.hash=scenePath(el.value,!!$('.role-catalog'));
    return;
  }
  if(el.id==='role-picker'){chooseCategory(el.value,true);return;}
  if(el.closest('.model-tools')){
    const f=filters.scenes;
    updateModels(el.id==='model-kind'?el.value:f.kind,el.id==='model-choice'?el.value:f.model,el.id);
    return;
  }
  if(el.closest('.compare-editor')){updateComparison(el);return;}
  if(el.matches('.journal-search select')){showJournal();return;}
  if(el.id==='preview-record'){
    if(el.value)openExperiment(el.closest('[data-history]'),el.value,null,true);
    return;
  }
  if(el.closest('.record-filters')){filterHistory(el.closest('[data-history]'));return;}
  if(el.closest('.model-example')){updateModelExample(el.closest('.model-example'));return;}
  if(el.matches('select[data-policy]')){updateRecovery(el.closest('.recovery-demo'));return;}
  if(el.closest('.review-form')){updateScore(el.closest('.review-form'));return;}
  if(el.closest('[data-filters]')&&el.id!=='q'){
    filters[pageKind][el.id]=el.value;
    results();
    const n=$$('[data-filters] select').filter(el=>el.value).length;
    $('.filter-toggle').innerHTML=icon('list',16)+'筛选'+(n?' · '+n:'');return;
  }
});
document.addEventListener('click',e=>{
  const menu=$('.tools-menu[open]');
  if(menu&&(!menu.contains(e.target)||e.target.closest('a,button')))menu.open=false;
  const exportButton=e.target.closest('[data-export]');
  if(exportButton){downloadRecords(exportButton);return;}
  const journeyButton=e.target.closest('[data-qa-index],[data-qa-expand]');
  if(journeyButton){chooseJourneyStep(journeyButton);return;}
  if(e.target.closest('[data-experiment],[data-subject],[data-journal-back],[data-clear-journal],#journal-options,[data-show-steps]')){journalClick(e);return;}
  if(e.target.closest('[data-reset-model]')){updateModels('','','model-kind');return;}
  const industry=e.target.closest('[data-industry]');
  if(industry){
    const f=filters.scenes;
    f.industry=industry.dataset.industry;
    if(!f.byRole)f.track='';
    f.scope=f.kind=f.model='';
    results();
    $('.industry-tabs [aria-pressed=true]')?.focus({preventScroll:true});
    return;
  }
  const item=e.target.closest('.rail-item[data-track],.rail-item[data-role]');
  if(item){chooseCategory(item.dataset.role??item.dataset.track);return;}
  const log=e.target.closest('[data-history]');
  if(log&&e.target.closest('[data-reset-records]')){filterHistory(log,true);return;}
  if(log&&e.target.closest('.entry-row,[data-close-record]')&&!e.target.closest('a')){
    openExperiment(log,e.target.closest('[data-entry]').dataset.entry,null,true);return;
  }
  if(e.target.closest('[data-policy-default]')){updateRecovery(e.target.closest('.recovery-demo'),true);return;}
  const b=e.target.closest('[data-act]'),a=e.target.closest('a[href^="#"]');
  if(b){
    const {act,id,site,step}=b.dataset;
    if(act==='example-reset'||act==='example-fill'){updateModelExample(b.closest('.model-example'),act);return;}
    if(act==='adjust'){location.hash+='/edit';return;}
    if(b.closest('.compare-editor')){updateComparison(b);return;}
    if(act==='toggle-filter'){
      filterExpanded=!filterExpanded;
      b.parentElement.dataset.expanded=String(filterExpanded);b.setAttribute('aria-expanded',String(filterExpanded));
    }
    if(act==='score-save')saveScore(b.closest('.review-form'));
    if(act==='score-reset'){const f=b.closest('.review-form');f.reset();updateScore(f);}
    if(act==='dismiss')modal.close();
    if(act==='still')still(run(id,site),Number(step));
    if(act==='reset'){
      const {byRole,source}=filters.scenes;
      filters.scenes={...defaultFilters(),byRole,source};
      replaceReportUrl(scenePath(source,byRole));
      navigate(true);$('#q')?.focus();
    }
  }
  if(a&&!e.metaKey&&!e.ctrlKey&&!e.shiftKey&&!e.altKey){
    if(a.hash==='#page'){e.preventDefault();app.focus({preventScroll:true});window.scrollTo(0,0);return;}
    playOnOpen=a.hash.startsWith('#watch/');
    if(modal.open)modal.close();
    if(a.hash===location.hash){e.preventDefault();navigate();}
  }
});
document.addEventListener('keydown',e=>{
  const menu=$('.tools-menu[open]');
  if(e.key==='Escape'&&menu){menu.open=false;$('summary',menu).focus();}
});
modal.addEventListener('click',e=>{if(e.target===modal){
  const b=modal.getBoundingClientRect();if(e.clientX<b.left||e.clientY<b.top||e.clientX>b.right||e.clientY>b.bottom)modal.close();
}});
window.matchMedia?.('(max-width:810px)').addEventListener('change',e=>{
  if(pageKind!=='records'||e.matches||!$('.journal')||$('.journal-detail'))return;
  const groups=matchingExperiments(journalFilter());
  const group=groups.find(g=>g.key===$('.journal').dataset.selected)||groups[0];
  if(group)selectJournal(group,null,null,false,false);
});
document.addEventListener('toggle',e=>{
  if(e.target.matches('[data-run-panel]')&&e.target.open&&app.contains(e.target)){
    const id=e.target.dataset.runPanel,host=$('[data-run-player]',e.target);
    if(host&&!$('#run-movie',host)){
      const history=$('[data-history]',app);
      if(history)stopPreview(history);
      host.innerHTML=runPlayback(playbackFor(recentRun.rows[id]));
      mountRunPlayback(id);
      replaceReportUrl('#task/'+id+'/check');
    }
  }
  if(e.target.matches('.task-history')&&!e.target.open&&app.contains(e.target)){
    stopPreview($('[data-history]',e.target));
    replaceReportUrl('#task/'+$('[data-history]',e.target).dataset.history);
  }
},true);
if(window.history&&'scrollRestoration' in window.history)window.history.scrollRestoration='manual';
window.addEventListener('hashchange',()=>{
  navigate();
});
navigate();
