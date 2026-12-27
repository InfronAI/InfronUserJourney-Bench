// Optional local control channel. Commands contain literal UI moves, never simulator calls.
// The recorder and the actor share one Page handle so CDP cannot invalidate a concurrent snapshot.
import {readFile,rename,writeFile,unlink} from "node:fs/promises";
import {join} from "node:path";

async function visible(page) {
  return page.evaluate(()=>{
    const active = !document.getElementById("app").hidden;
    return {
      task:document.getElementById("count").innerText,
      goal:active ? document.getElementById("goal").innerText : "",
      step:active ? document.getElementById("steps").innerText : "",
      buttons:[...document.querySelectorAll("button")].filter(b=>b.offsetHeight&&!b.disabled).map(b=>b.innerText),
      fields:[...document.querySelectorAll("input,select")].filter(e=>e.offsetHeight).map(e=>({
        name:e.name,label:e.parentElement.innerText.split("\n")[0],value:e.value,
        ...(e.options?{options:[...e.options].map(o=>o.text)}:{})
      })),
      feedback:active ? document.querySelector(".current").innerText : "",
      end:document.getElementById("end").hidden ? "" : document.getElementById("end").innerText
    };
  });
}

async function move(page, item) {
  const snapshot = await page.snapshot({scope:"full_page"});
  const view = await visible(page);
  if (typeof item==="string") {
    if (!view.buttons.includes(item) || !snapshot.includes(item)) return "按钮不可用 · "+item;
    await page.click("loc=role:button[name="+JSON.stringify(item)+"]");
    return;
  }
  if (!item || typeof item!=="object" || Array.isArray(item)) return "需要按钮名称或字段对象";
  for (const [key,raw] of Object.entries(item)) {
    const field = view.fields.find(f=>f.name===key);
    if (!field || !/^[a-z][a-z_0-9]*$/.test(key)) return "找不到控件 · "+key;
    const value = raw === null ? "null" : String(raw);
    if (value.length>128 || (field.options && !field.options.includes(value))) return "控件值不合法 · "+key;
    const target = "section:not([hidden]) "+(field.options?"select":"input")+"[name="+key+"]";
    if (field.options) await page.selectOption(target,value);
    else await page.fill(target,value);
  }
}

export function controller(root) {
  const slot = join(root,"control");
  let current;
  const path = join(slot,"request.json");
  async function answer(page, error) {
    const data = {id:current.id, ...(error?{error}:{}),view:await visible(page)};
    await writeFile(join(slot,"result.part"),JSON.stringify(data),{mode:0o600});
    await rename(join(slot,"result.part"),join(slot,"result.json"));
    current = null;
  }
  return async (page,state,last) => {
    if (!current) {
      try { current=JSON.parse(await readFile(path,"utf8")); }
      catch(e) { if (e.code==="ENOENT") return; throw e; }
      await unlink(path);
      // Return control to the screencast between fields, even on a slow host.
      current.moves=current.moves.flatMap(item =>
        item && typeof item==="object" && !Array.isArray(item) && Object.keys(item).length>1
          ? Object.entries(item).map(([k,v])=>({[k]:v})) : [item]);
    }
    if (!current.moves.length) return answer(page);
    if (Date.now()>current.deadline) return answer(page,"指令已过期，请先检查页面状态");
    if (state==="done" && current.moves[0]==="开始本轮" && !last) return;
    if (state==="done") return answer(page,"本轮已结束");
    const error=await move(page,current.moves.shift());
    if (error) await answer(page,error);
  };
}
