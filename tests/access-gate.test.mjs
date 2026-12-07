import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {webcrypto,createHash} from 'node:crypto';
const html=readFileSync(new URL('../index.html',import.meta.url),'utf8');
const original=html.match(/<script>\s*([\s\S]*?)<\/script>/)[1];
// Test the implementation with an unrelated fixture key, not the user's PIN.
const fixture='test-gate';
const hash=createHash('sha256').update(fixture).digest('hex');
const script=original.replace(/const expected='[a-f0-9]{64}'/, "const expected='"+hash+"'");
function boot(saved){
  const nodes=Object.fromEntries(['calendar-lock','calendar-lock-form','calendar-key','calendar-lock-error','site-shell'].map(id=>[id,{hidden:id==='site-shell',textContent:'',value:'',focus(){},select(){},querySelector(){return this.button??={disabled:false}},addEventListener(type,fn){this.submit=fn}}]));
  const state=new Map(saved?[['calendar-ui-v1',hash]]:[]);
  const window={};
  runInNewContext(script,{window,document:{getElementById:id=>nodes[id]},crypto:webcrypto,TextEncoder,Uint8Array,Array,sessionStorage:{getItem:k=>state.get(k),setItem:(k,v)=>state.set(k,v)}});
  return {nodes,state,window};
}
test('entry gate rejects wrong key, accepts correct key and keeps session',async()=>{
  const {nodes,state,window}=boot(false),form=nodes['calendar-lock-form'],input=nodes['calendar-key'];
  input.value='wrong';await form.submit({preventDefault(){}});
  assert.equal(nodes['site-shell'].hidden,true);
  assert.ok(nodes['calendar-lock-error'].textContent);
  input.value=fixture;await form.submit({preventDefault(){}});await window.calendarGate;
  assert.equal(nodes['site-shell'].hidden,false);
  assert.equal(nodes['calendar-lock'].hidden,true);
  assert.equal(state.get('calendar-ui-v1'),hash);
  const restored=boot(true);await restored.window.calendarGate;
  assert.equal(restored.nodes['site-shell'].hidden,false);
});
