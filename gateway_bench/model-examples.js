// Local guides for the video sampling task. Never turn these examples into platform observations.
const sampleRates=[1,2,4,5,8,10,20];
const sampleOffsets=['从 0 秒开始','延后 ¼ 个间隔','延后 ½ 个间隔','延后 ¾ 个间隔'];
function sampleWindow(fps,offset){
  if(!sampleRates.includes(fps)||!Number.isInteger(offset)||offset<0||offset>3)throw new RangeError('选择有效采样设置');
  // Scale milliseconds by fps to avoid boundary errors at exactly 4.2 and 4.4 seconds.
  const points=Array.from({length:12*fps},(_,n)=>1000*n+250*offset);
  const window=points.filter(p=>p>=4000*fps&&p<=5000*fps);
  const hit=p=>p>=4200*fps&&p<4400*fps;
  return {total:points.length,hits:points.filter(hit).length,interval:1000/fps,
    visible:window.map(p=>({ms:p/fps,hit:hit(p),percent:(p-4000*fps)/(10*fps)}))};
}
function sampleExplanation(fps,offset){
  const result=sampleWindow(fps,offset);
  const picked=result.visible.filter(p=>p.hit).map(p=>p.ms/1000+' 秒');
  const alignments=sampleOffsets.map((title,i)=>({title,hits:sampleWindow(fps,i).hits}));
  const total=alignments.filter(row=>row.hits>0).length;
  return `<h3>${result.hits?'采到事件 · '+result.hits+' 帧':'漏检 · 没有采样点落在事件内'}</h3>
    <p>全片 12 秒，均匀抽取 ${result.total} 帧，相邻采样点间隔 ${result.interval} 毫秒。${picked.length?'命中时刻为 '+picked.join('、')+'。':'可调整首帧位置或提高采样频率后再试。'}</p>
    <div class="frame-view" aria-hidden="true"><div class="frame-rail"><span></span>
      ${result.visible.map(p=>`<i style="left:${p.percent}%" class="${p.hit?'hit':'miss'}"></i>`).join('')}</div>
      <div class="frame-axis">${['4.0','4.2','4.4','4.6','4.8','5.0'].map(t=>`<small>${t}</small>`).join('')}</div></div>
    <p><b>4 至 5 秒内的采样点</b>　${result.visible.map(p=>p.ms/1000+(p.hit?' ✓':'')).join('、')} 秒</p>
    <small>事件从 4.2 秒开始，4.4 秒结束，恰好在 4.4 秒取帧时事件已经结束。勾号表示命中。</small>
    <p>在这 4 种首帧位置中，有 <strong data-phase-count>${total}</strong> 种能采到事件。这个计数只比较示例起点，无法推算模型识别成功率。</p>
    <div class="frame-phases">${alignments.map((a,i)=>`<div class="${a.hits?'hit':'miss'}" ${i===offset?'aria-current="true"':''}><small>${a.title}</small><b>${a.hits?a.hits+' 帧命中':'漏检'}</b></div>`).join('')}</div>`;
}
function videoExample(){
  const options=sampleRates.map(n=>[String(n),n+' 帧／秒']);
  return `<section class="panel panel-body expansion-block model-example" data-example="M12">
    <h2>短暂事件会被漏掉吗？ <small>本地时间轴</small></h2>
    <p>4.2 秒出现的信号只持续 0.2 秒。先从整秒取帧，再试每秒 4 帧并改变首帧位置。</p>
    <div class="example-controls"><label>采样频率${select('frame-rate','采样频率',options,'1')}</label>
    <label>首帧位置${select('frame-offset','首帧位置',sampleOffsets.map((v,i)=>[String(i),v]),'0')}</label>
    ${btn('example-reset','恢复初始条件','btn')}</div>
    <div role="status" class="model-answer" aria-live="polite">${sampleExplanation(1,0)}</div>
    <p>这里模拟均匀取帧。核对站点时需区分原生视频与图片序列，查明时间戳、帧数上限、计价单位及音轨费用。采到一帧仍需验证模型能否识别事件。</p>
  </section>`;
}
function modelExample(t){
  return t.id==='M12'?videoExample():'';
}
function updateModelExample(panel,action=''){
  const rate=$('#frame-rate',panel),offset=$('#frame-offset',panel);
  if(action==='example-reset'){rate.value='1';offset.value='0';}
  $('.model-answer',panel).innerHTML=sampleExplanation(Number(rate.value),Number(offset.value));
}
