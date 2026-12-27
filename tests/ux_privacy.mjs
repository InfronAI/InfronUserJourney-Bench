// The browser adapter serializes its guard. Check that the code never needs an
// enclosing app scope or copies identity fields into an observation.
import {strict as assert} from 'node:assert';
import {runInNewContext} from 'node:vm';
import {captureEligible,protect} from '../ux_bench/privacy.mjs';
import {route,origin} from '../ux_bench/openrouter/site.mjs';
import {flows} from '../ux_bench/openrouter/index.mjs';
for(const task of Object.values(flows)) assert.ok(route(origin+task.entry).startsWith('/'));
for(const path of [
  '/sign-in','/sign-up','/invite/team','/settings/profile','/settings/keys',
  '/models?code=123','/models?identifier=test','/models?q=demo%2Bbench%40example.org',
  '/models?q=123456','/models?q=sk-test-example-only','/models?q=user_notrealexample',
  '/models?session_id=example','/models?%65mail=masked','/models?workspace=example'
])assert.throws(()=>route(origin+path));
assert.throws(()=>route('https://example.org/models'));
assert.equal(route(origin+'/models?max_price=0&max_output_price=0#private'),'/models?max_price=0&max_output_price=0');
assert.equal(route(origin+'/models?q=glm-5.2&extra=tracking'),'/models?q=glm-5.2');
const evaluate=({target='',title='Models',text='',ready=true,hidden=false,host=origin}={})=>{
  const sandbox={
    location:new URL(host+'/models'),URL,args:{origin,account:false,identity:''},
    window:{__uxBench:{ready:()=>ready}},
    document:{title,body:{innerText:text},querySelectorAll:selectors=>
      selectors.split(',').includes(target)?[{tagName:'INPUT',getClientRects:()=>hidden?[]:[{}]}]:[]}
  };
  return runInNewContext('('+captureEligible.toString()+')(args)',sandbox);
};
assert.equal(evaluate(),true);
assert.equal(evaluate({ready:false}),false);
assert.equal(evaluate({host:'https://example.org'}),false);
assert.equal(evaluate({title:'Verify you are human'}),false);
assert.equal(evaluate({text:'Payment method details'}),false);
for(const target of ['input[type=password]','input[name=identifier]','input[name=emailAddress]',
    'input[autocomplete~=one-time-code]','input[aria-label="Enter verification code"]','input[autocomplete^=cc-]']){
  assert.equal(evaluate({target}),false);
  assert.equal(evaluate({target,hidden:true}),true);
}
const actions=[];
const page={cdp:async(name,params)=>{actions.push([name,params]);return {identifier:'fixture'}}};
await assert.rejects(protect(page,'https://example.org'));
const release=await protect(page,origin);
assert.equal(actions.length,1);
assert.equal(actions[0][0],'Page.addScriptToEvaluateOnNewDocument');
assert.ok(actions[0][1].source.includes('input[autocomplete~=one-time-code]'));
await release();
assert.deepEqual(actions[1],['Page.removeScriptToEvaluateOnNewDocument',{identifier:'fixture'}]);
