const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname,'../static/app.js'),'utf8');
const start = source.indexOf('function kpiComparison(');
const end = source.indexOf('\nfunction render(){', start);
assert.ok(start >= 0 && end > start);
const context = vm.createContext({});
vm.runInContext(source.slice(start,end),context);
const compare = context.kpiComparison;
for (const metric of ['impressions','clicks','ctr','conversions']) {
  assert.equal(compare(metric,120,100).tone,'positive');
  assert.equal(compare(metric,80,100).tone,'negative');
}
for (const metric of ['cpc','cpa']) {
  assert.equal(compare(metric,120,100).tone,'negative');
  assert.equal(compare(metric,80,100).tone,'positive');
}
for (const metric of ['spend','unknown']) {
  assert.equal(compare(metric,120,100).tone,'neutral');
  assert.equal(compare(metric,80,100).tone,'neutral');
}
for (const metric of ['spend','impressions','clicks','ctr','conversions','cpc','cpa']) {
  assert.equal(compare(metric,100,100).tone,'neutral');
  assert.equal(compare(metric,99.99,100).text,'0.0% vs prior period');
  assert.equal(compare(metric,100.01,100).tone,'neutral');
  assert.equal(compare(metric,null,100).text,'Comparison unavailable');
  assert.equal(compare(metric,100,null).tone,'neutral');
  assert.equal(compare(metric,100,0).tone,'neutral');
}
assert.equal(compare('cpa',80,100).text,'-20.0% vs prior period');
assert.equal(compare('ctr',120,100).text,'+20.0% vs prior period');
assert.match(source,/element\("span","delta "\+comparison\.tone,comparison\.text\)/);
const css=fs.readFileSync(path.join(__dirname,'../static/style.css'),'utf8');
for(const [tone,variable] of [['positive','green'],['negative','danger'],['neutral','muted']])assert.ok(css.includes(`.delta.${tone}{color:var(--${variable})}`));
console.log('KPI comparison checks passed (direction, rounded zero, unavailable values, rendering classes).');
