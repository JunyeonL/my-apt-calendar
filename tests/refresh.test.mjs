import {test} from 'node:test';
import assert from 'node:assert/strict';
import {coverage,dispatch,matches,readPublished} from '../refresh.mjs';
import {createHash} from 'node:crypto';

test('dispatch only the fixed main workflow and do not put credentials in URLs or JSON', async t=>{
  const request='a'.repeat(32);
  t.mock.method(globalThis,'fetch',async (url,opts)=>{
    assert.equal(url,'https://api.github.com/repos/JunyeonL/my-apt-calendar/actions/workflows/pages.yml/dispatches');
    assert.equal(opts.method,'POST');
    assert.equal(opts.headers.Authorization,'Bearer fake');
    assert.equal(opts.redirect,'error');
    assert.equal(opts.credentials,'omit');
    assert.deepEqual(JSON.parse(opts.body),{ref:'main',inputs:{refresh_data:true,request_id:request}});
    return Response.json({workflow_run_id:1234});
  });
  assert.equal(await dispatch('fake',request),'1234');
});
test('never confuse an unrelated or incomplete publication with a requested build',()=>{
  const result={run:'200',request:'abc',hashes:{'data/listings.json':'x','prices/watchlist-summary.json':'y'}};
  assert.ok(matches(result,'abc','200'));
  assert.ok(matches(result,'abc',''));
  assert.equal(matches(result,'def','200'),false);
  assert.equal(matches(result,'abc','201'),false);
  assert.equal(matches({...result,hashes:{}},'abc','200'),false);
});
test('ignore stale responses and request fresh data without a credential',async t=>{
  const content=JSON.stringify({items:['전용 84㎡']});
  t.mock.method(globalThis,'fetch',async (url,opts)=>{
    assert.equal(url,'data/listings.json?v=X');
    assert.equal(opts.cache,'no-store');
    assert.equal(opts.headers,undefined);
    return new Response(content);
  });
  assert.deepEqual(await readPublished('data/listings.json','X',createHash('sha256').update(content).digest('hex')),JSON.parse(content));
  await assert.rejects(readPublished('data/listings.json','X','different'));
});
test('coverage only counts current verified quotes, including real empty listings',()=>{
  const day='2026-12-11';
  assert.deepEqual(coverage({regions:{A:{complexes:[['a'],['b'],['c'],['d'],['e']]}},
    history:{[day]:{A:{a:{as_of:day,count:1,prices:[100]},b:{as_of:day,count:0,prices:[]},
      c:{as_of:'2026-12-10',count:1,prices:[100]},d:{as_of:day,count:2,prices:[]}}}}},day),{count:2,total:5});
});
