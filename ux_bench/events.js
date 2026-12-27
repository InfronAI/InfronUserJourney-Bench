let autoPlay=false;
const emptyFilters=()=>({term:'',who:'',phase:'',status:'',scene:'',level:''});
function render(){
  const [raw,id,num]=(location.hash.slice(1)||'scenes').split('/');
  if(raw==='page'){app.focus();return;}
  if(modal.open)modal.close();
  serial++;releaseMedia();
  prev=routeName;
  let next=['scenes','checks','probe','task','evidence','watch','videos','issues','method',...(cohort?['compare']:[])].includes(raw)?raw:'scenes';
  if(['task','evidence','watch'].includes(next)&&!Object.hasOwn(tasks,id))next='scenes';
  if(next==='probe'&&!Object.hasOwn(probes,id))next='checks';
  if(next==='watch'&&!tasks[id]?.movie)next='evidence';
  if(next==='evidence'&&!tasks[id].steps.length)next='task';
  if(next==='checks'&&!D.probes.length)next='scenes';
  if(next!==prev)filters=emptyFilters();
  routeName=next;
  const top=['watch','videos'].includes(next)?'videos':['issues','method','compare'].includes(next)?next:'scenes';
  nav(top);
  taskId=Object.hasOwn(tasks,id)?id:'';
  const t=tasks[taskId];
  app.className='wrap view-'+next;
  if(['scenes','checks'].includes(next)){
    mode=next==='scenes'?'tasks':'probes';
    scene=id==='all'||(Object.hasOwn(scenes,id)&&scenes[id][mode].length)?id:D.scenarios[0].id;
    if(!id)filters=emptyFilters();
    renderScenes();
    const selected=$('.rail-link[aria-current]');
    if(selected&&innerWidth<=900)selected.scrollIntoView({inline:'center',block:'nearest'});
  }else if(next==='issues')issuesPage(Object.hasOwn(issues,id)?id:'');
  else if(next==='method')method();
  else if(next==='compare')renderCompare(t);
  else if(next==='videos')videos();
  else if(next==='probe')probeDetail(probes[id]);
  else if(next==='task')taskView(t);
  else if(next==='watch'||next==='evidence'){
    const steps=next==='watch'?t.movie.steps:t.steps;
    watch(t,next==='watch',Math.min(Math.max(0,parseInt(num,10)-1||0),steps.length-1));
  }
  scrollTo(0,0);
  if(prev)app.focus({preventScroll:true});
}
function refresh(){
  if(routeName==='compare')refreshCompare();
  else if(routeName==='videos')refreshVideos();
  else if(routeName==='issues')refreshIssues();
  else refreshScenes();
}
function applyFilter(name,value){
  filters[name]=value;
  if(['scenes','checks'].includes(routeName)&&scene!=='all'&&value){
    scene='all';history.replaceState(null,'','#'+routeName+'/all');
  }
  refresh();
}
document.addEventListener('input',e=>{if(e.target.id==='query')applyFilter('term',e.target.value);});
document.addEventListener('change',e=>{
  const {id,value}=e.target;
  if(id==='scene-pick'){location.hash=routeName+'/'+value;return;}
  if(id==='speed')$('#film').playbackRate=Number(value);
  if(Object.hasOwn(filters,id))applyFilter(id,value);
});
document.addEventListener('click',async event=>{
  if(event.target===modal){modal.close();return;}
  const link=event.target.closest('a[href]');
  if(link){
    const href=link.getAttribute('href');
    autoPlay=href.startsWith('#watch/');
    if(href===location.hash&&Object.hasOwn(names,href.slice(1))){
      filters=emptyFilters();render();
    }
    return;
  }
  const b=event.target.closest('[data-act]');if(!b)return;
  const t=tasks[taskId];
  switch(b.dataset.act){
    case 'expand':{
      const id=b.dataset.id,shut=b.getAttribute('aria-expanded')==='true';
      const content=$('#more-'+id);
      content.innerHTML=shut?'':expanded(tasks[id]);
      content.hidden=shut;b.setAttribute('aria-expanded',String(!shut));
      b.closest('article').classList.toggle('expanded',!shut);break;
    }
    case 'reset':
      filters=emptyFilters();
      if(routeName==='compare')renderCompare();else if(routeName==='issues')issuesPage();else if(routeName==='videos')videos();else renderScenes();break;
    case 'pair-jump':jumpPair(Number(b.dataset.i));break;
    case 'pair-play':playPair();break;
    case 'result-point':stepResult(t);break;
    case 'step':stepTo(t,Number(b.dataset.i));break;
    case 'prev':stepTo(t,activeStep-1);break;
    case 'next':stepTo(t,activeStep+1);break;
    case 'follow':{
      autoFollow=!autoFollow;b.setAttribute('aria-pressed',String(autoFollow));
      b.textContent=autoFollow?'跟随播放':'恢复跟随';break;
    }
    case 'zoom':{
      const s=t.steps[activeStep];openDialog(t.id+' · 第 '+(activeStep+1)+' 步',`<div class="large-shot"><img alt="${esc(s.action)}" src="${shot(s)}"></div><p>${esc(s.action)} · ${s.width} × ${s.height} <a href="${shot(s)}" target="_blank" rel="noopener">打开原图 ${icon('link',14)}</a></p>`);break;
    }
    case 'dismiss':modal.close();break;
    case 'export-run':download(siteName+'-'+t.id+'-steps.json',t);break;
    case 'export-task':{
      const {id,role,title,path,via,device,goal,phase,criteria,essential,prior,memory}=t;
      download(siteName+'-'+id+'-task.json',{product:D.product,scenario:sceneOf(id).name,role:people[role],id,title,path,via,device,goal,phase,criteria,essential,prior,memory});break;
    }
  }
});
document.addEventListener('keydown',e=>{
  if(modal.open||e.altKey||e.metaKey||e.ctrlKey||e.target.closest('button,a,input,video,select,textarea,summary'))return;
  if(!['watch','evidence'].includes(routeName))return;
  if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();stepTo(tasks[taskId],activeStep+(e.key==='ArrowLeft'?-1:1));}
  if(e.key===' '&&$('#film')){e.preventDefault();const v=$('#film');if(v.paused)v.play().catch(()=>{});else v.pause();}
});
addEventListener('hashchange',render);
render();
