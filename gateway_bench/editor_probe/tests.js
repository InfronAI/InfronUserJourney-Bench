'use strict';
// The only routing rules here belong to the two synthetic fixtures, never to a real organization.
const fs = require('node:fs');
const assert = require('node:assert/strict');
const vscode = require('vscode');
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
async function run() {
  const state = {version:vscode.version, stage:'activation'};
  try {
    const api = await vscode.extensions.getExtension('journeybench.journeybench-model-probe').activate();
    const folders = vscode.workspace.workspaceFolders;
    assert.equal(folders.length, 1);
    const role = folders[0].name;
    assert.ok(['lab-a','lab-b'].includes(role));
    state.workspace = role;
    state.time = new Date().toISOString();
    state.allow = api.enabled();
    state.trusted = vscode.workspace.isTrusted;
    state.stage = 'list';
    assert.equal(state.allow, role==='lab-a');
    const find = vendor => vscode.lm.selectChatModels({vendor});
    let models;
    for (let j=0;j<65;j++) {
      models=await find('jb-native');
      if (models.length===1) break;
      await pause(140);
    }
    const optional = await find('jb-external');
    state.options = [...models,...optional].map(m=>({vendor:m.vendor,id:m.id,model:m.name}));
    assert.equal(models.length,1);
    assert.equal(optional.length,state.allow?1:0);
    const call=async model=>{
      const result=await model.sendRequest([vscode.LanguageModelChatMessage.User('Return the local label.')]);
      let out='';
      for await(const value of result.text)out+=value;
      return out==='ack:'+model.id;
    };
    state.stage='choice';
    const preferred=await vscode.lm.selectChatModels({id:'jb-extra',vendor:'jb-external'});
    state.match=preferred.length;
    assert.equal(state.match,state.allow?1:0);
    if(preferred.length)assert.ok(await call(preferred[0]));
    state.stage='default';
    const fallback=await vscode.lm.selectChatModels({id:'jb-default',vendor:'jb-native'});
    assert.equal(fallback.length,1);
    state.defaultConfirmed=await call(fallback[0]);
    state.calls=api.calls;
    assert.equal(state.calls.length,state.allow?2:1);
    assert.ok(state.calls.every(c=>c.allowed));
    assert.ok(state.defaultConfirmed);
    const commands=await vscode.commands.getCommands(true);
    state.pickerCommand=commands.includes('workbench.action.chat.openModelPicker');
    // This records the genuine workbench screen even if the client shows a sign-in prompt.
    // Never enter an account, transmit the fixture, or infer UI coverage from the API check.
    if (state.pickerCommand && fs.existsSync('/usr/bin/scrot')) {
      const bounded = async id => Promise.race([
        vscode.commands.executeCommand(id).then(()=>true,()=>false), pause(2800).then(()=>false)
      ]);
      if (commands.includes('workbench.action.chat.open')) await bounded('workbench.action.chat.open');
      await pause(4800);
      const local = (app, args) => {
        const child = require('node:child_process').spawnSync('/usr/bin/'+app, args,
          {timeout:15000, stdio:'ignore'});
        assert.equal(child.status,0);
      };
      const screenshot = tag => local('scrot',['-z','-o','/tmp/'+tag+'.png']);
      // Allow the initial restoration of the chat pane to settle. The picker sometimes
      // loses focus during startup. Never interact until text appears in its title area.
      assert.equal(process.env.JB_VIRTUAL_UI,'1400x900');
      const titleVisible = () => {
        const region='/tmp/picker-title.png';
        local('scrot',['-z','-o','-a','925,738,150,28',region]);
        return fs.statSync(region).size>700;
      };
      let opened=false;
      for (let n=0;n<3;n++){
        await bounded('workbench.action.chat.openModelPicker');
        await pause(750);
        if (titleVisible()) {
          await pause(370);
          if (titleVisible()) {opened=true;break;}
        }
        await pause(1300);
      }
      assert.ok(opened,'missing model list');
      screenshot('model-options');
      if (state.allow && process.env.JB_VIRTUAL_UI==='1400x900') {
        // Second vendor tab in the dedicated Xvfb display. Never interact with the host desktop.
        local('xdotool',['mousemove','--sync','1100','751']);
        await pause(500);
        local('xdotool',['click','1']);
        await pause(325);
        local('xdotool',['mousemove','--sync','866','692']);
        await pause(600);
        assert.ok(titleVisible(),'model list disappeared');
        screenshot('model-provider');
      }
      state.captured = true;
    }
    state.stage='complete';
  } catch(error) {
    state.problem = String(error?.message||'Unknown error').replace(/\/\S+|[a-z0-9]+@[a-z0-9.]+/gi,'[redacted]').slice(0,180);
    throw error;
  } finally {
    fs.writeFileSync('/tmp/journey-result.json', JSON.stringify(state));
  }
}
module.exports = {run};
