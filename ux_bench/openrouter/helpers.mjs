export const glm='/z-ai/glm-5.2', sonnet='/anthropic/claude-sonnet-4.6', market='/models';
export const find='input[placeholder="Search models..."]';
export const card='a[aria-label="Z.ai: GLM 5.2"]';
export const catalog=async({see,wait})=>{
  await see(find);
  await wait(()=>!!document.querySelector('main a[aria-label][href*="/"]')&&!!document.querySelector("[role=tablist] [role=tab]"));
};
export const detail=async({see,wait})=>{
  await see('main','Providers');
  await wait(()=>document.querySelectorAll('main tr button[aria-label^="Open "]').length>0);
};
export const code=async ctx=>{
  await ctx.point('main button','API');
  await ctx.click('loc=role:button[name="API"]');
  await ctx.see('[role=dialog] button','TypeScript (OpenAI)');
};
export async function focus(ctx,predicate,limit=42,key='Tab',pace=145){
  await ctx.snapshot();
  for(let n=0;n<=limit;n++){
    if(await ctx.read(predicate))return n;
    if(n<limit){await ctx.page.keyboard.press(key);await ctx.pace(pace);}
  }
  return null;
}
export async function keyboardQuery(ctx,word){
  for(const c of word){await ctx.page.keyboard.type(c);await ctx.pace(132);}
}
export const open=(label,at='button')=>'loc=role:'+at+'[name="'+label+'"]';
export const pick=(ctx,label,at='button')=>ctx.click(open(label,at));
export async function searchGLM(ctx,keyboard=false){
  const {act,type,wait,read,test,metrics}=ctx;
  await act('input',keyboard?'键入 glm-5.2':'搜索 glm-5.2','对照搜索结果中的完整型号，避免误选 Fast。',async()=>{
    if(keyboard)await keyboardQuery(ctx,'glm-5.2');
    else await type(find,'glm-5.2');
    await wait(()=>location.search.includes('glm-5.2')&&!!document.querySelector('a[aria-label="Z.ai: GLM 5.2"]')&&!document.querySelector('a[aria-label*="INTELLECT-4"]'));
    const data=await read(()=>{
      const entries=[...document.querySelectorAll('a[aria-label][href^="/z-ai/glm-5.2"]')].filter(e=>e.getClientRects().length);
      return {versions:new Set(entries.map(e=>e.pathname)).size,fast:entries.some(e=>/fast/i.test(e.pathname)),base:entries.some(e=>e.pathname==='/z-ai/glm-5.2')};
    });
    Object.assign(metrics,data);
    test('出现基础版',data.base);test('型号列表同时出现 Fast',data.fast);
    return '当前匹配 '+data.versions+' 个 GLM 5.2 型号链接。'+(data.fast?'有独立的 Fast。':'没看到单独的 Fast 卡片。');
  });
}
