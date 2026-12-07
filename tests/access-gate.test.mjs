import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
test('public calendar opens directly without password gate',()=>{
  const html=readFileSync(new URL('../index.html',import.meta.url),'utf8');
  assert.match(html,/<div class="shell" id="site-shell">/);
  assert.doesNotMatch(html,/calendar-lock|site-lock-form|window\.calendarGate|type="password"/);
});
