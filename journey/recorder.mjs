// Runs inside ego-browser's Node runtime, attached only to the dedicated trial Page.
// There is no action policy here. A separate participant operates the visible controls.
import {readFile, writeFile, appendFile, rename, unlink} from "node:fs/promises";
import {join} from "node:path";
import {pathToFileURL} from "node:url";
import {controller} from "./participant.mjs";

const interval = ms => new Promise(resolve => setTimeout(resolve,ms));
async function writeJSON(path, data) {
  await writeFile(path + ".part", JSON.stringify(data), {mode:0o600});
  await rename(path + ".part", path);
}
async function readJSON(path) {
  try { return JSON.parse(await readFile(path,"utf8")); }
  catch (e) { if (e.code === "ENOENT") return null; throw e; }
}

async function recordOne(page, url, folder, runId, data, last, control) {
  const checkPage = async () => {
    if (await page.url() !== url) throw new Error("trial_tab_changed");
  };
  await checkPage();
  await page.evaluate(data => window.trial.arm(data),data);
  if (control) {
    const until = Date.now()+1800000;
    while (await page.evaluate(()=>window.trial?.poll().state)!=="opening") {
      if (Date.now()>until) throw new Error("launch_timeout");
      await checkPage();
      await control(page,"ready",last);
      await interval(70);
    }
  } else {
    await page.waitForFunction(() => window.trial?.poll().state === "opening",undefined,{timeout:1800000});
  }
  await checkPage();
  const interactions = [], feedback = [];
  const file = name => join(folder,name);
  async function screenshot() {
    // Capture at CSS pixel size on Retina. This avoids moving a full 2x desktop
    // buffer for each frame. The clip follows the visible document region.
    const scroll = await page.evaluate(()=>({x:scrollX,y:scrollY,width:innerWidth,height:innerHeight}));
    if (scroll.width!==viewport.width || scroll.height!==viewport.height)
      throw new Error("trial_viewport_changed");
    const params = {format:"jpeg",quality:94,clip:{...scroll,scale:1/viewport.dpr}};
    try {
      return await page.cdp("Page.captureScreenshot",params,{timeout:5500});
    } catch (e) {
      if (!/timed out/i.test(e.message)) throw e;
      await checkPage();
      return page.cdp("Page.captureScreenshot",params,{timeout:9000});
    }
  }
  let frames = 0, finalAt, submitted = null, responseNumber = 0, lastFrame = 0;
  const anchors = [];
  async function frame(timestamp, data) {
    const ms = Math.round(timestamp);
    if (!Number.isFinite(ms)) throw new Error("invalid_frame_time");
    lastFrame = Math.max(lastFrame, ms);
    await writeFile(file(String(frames++).padStart(6,"0")+".jpg"), Buffer.from(data,"base64"), {mode:0o600});
    await appendFile(file("frames.jsonl"),ms+"\n",{mode:0o600});
  }
  // Chromium emits stream frames only on change. Also sample the live tab at
  // presentation/response boundaries and during idle periods, including the
  // final acknowledgement even if the compositor sends no further updates.
  async function sample(kind) {
    await checkPage();
    const shot = await screenshot();
    const at = Date.now();
    await checkPage();
    if (kind) anchors.push({kind,at,index:frames});
    await frame(at,shot.data);
  }
  async function drain() {
    const events = await page.events();
    if (events.some(e=>e.method==="Page.frameNavigated" && e.params.frame.url!==url))
      throw new Error("trial_tab_changed");
    for (const e of events) {
      if (e.method !== "Page.screencastFrame") continue;
      const {sessionId,data,metadata} = e.params;
      await page.cdp("Page.screencastFrameAck",{sessionId});
      await frame(metadata.timestamp*1000, data);
    }
  }
  await page.cdp("Page.enable");
  await page.events();
  const viewport = await page.evaluate(()=>({width:innerWidth,height:innerHeight,dpr:devicePixelRatio}));
  const first = await screenshot();
  const start = Date.now();
  await checkPage();
  await frame(start,first.data);
  await page.cdp("Page.startScreencast",{format:"jpeg",quality:94,everyNthFrame:1,
    maxWidth:viewport.width,maxHeight:viewport.height});
  let presented;
  const manifest = closed => ({
    run_id:runId,start,presented,end:lastFrame,closed,feedback,interactions,viewport,anchors
  });
  try {
    presented = await page.evaluate(()=>window.trial.present());
    await writeJSON(file("started.json"),{run_id:runId, start, presented});
    await sample("present");
    await writeJSON(file("progress.json"), manifest(false));
    let nextCheck = 0;
    while (!finalAt || Date.now() < finalAt+1250) {
      await checkPage();
      await drain();
      if (Date.now()-presented > (data.seconds+20)*1000) throw new Error("controller_unavailable");
      if (Date.now() >= nextCheck) {
        const status = await page.evaluate(()=>window.trial.poll());
        interactions.push(...status.events);
        if (status.pending && !submitted) {
          submitted = status.pending;
          await writeJSON(file("action-" + responseNumber + ".json"),submitted);
        }
        if (!finalAt && (submitted || Date.now()-presented >= data.seconds*1000)) {
          const path = file("response-"+responseNumber+".json");
          const answer = await readJSON(path);
          if (answer) {
            const visible = await page.evaluate(payload => window.trial.respond(payload),answer);
            await unlink(path);
            await sample(answer.finished ? "end" : "feedback");
            if (submitted && answer.seq != null)
              feedback.push({seq:answer.seq,submitted:submitted.submitted,visible});
            await writeJSON(file("progress.json"), manifest(false));
            submitted = null;
            responseNumber++;
            if (answer.finished) finalAt = Date.now();
          }
        }
        if (control && !submitted) await control(page,finalAt?"done":"active",last);
        nextCheck = Date.now() + 36;
      }
      if (Date.now()-lastFrame > 510) await sample();
      await interval(12);
    }
    await checkPage();
    await drain();
    if (lastFrame < anchors.at(-1).at+650) await sample();
    await writeJSON(file("capture.json"),manifest(true));
  } finally {
    await page.cdp("Page.stopScreencast");
  }
  await checkPage();
  await page.evaluate(last=>window.trial.saved(last),last);
}

export async function runRecorder(page, root, controls=false) {
  const url = pathToFileURL(join(root,"trial.html")).href;
  const control = controls ? controller(root) : null;
  try {
    const ids = await readJSON(join(root,"batch.json"));
    if (!ids?.length || !ids.every(id=>/^[0-9a-f]{16}$/.test(id))) throw new Error("invalid_batch");
    await page.goto(url);
    await page.waitForFunction(()=>Boolean(window.trial));
    for (const [index,id] of ids.entries()) {
      const folder = join(root,id);
      const path = join(folder,"setup.json");
      let data;
      const deadline = Date.now()+600000;
      while (!(data = await readJSON(path))) {
        if (Date.now()>deadline) throw new Error("controller_unavailable");
        await interval(55);
      }
      await recordOne(page, url, folder, id, data, index===ids.length-1,control);
      console.log("recorded", index+1, "of", ids.length);
    }
  } catch (e) {
    await writeJSON(join(root,"failed.json"),{failed:true});
    throw e;
  }
}
