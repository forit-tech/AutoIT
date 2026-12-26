// Run the actual comparison handlers with an in-memory DOM subset.
const vm = require('node:vm');
const fs = require('node:fs');
const assert = require('node:assert/strict');

class Node {
  children = [];
  dataset = {};
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute(name, val) { this[name] = val; }
  get childElementCount() { return this.children.length; }
  add() { const n = new Node(); this.append(n); return n; }
  createTHead() { return this.add(); }
  createTBody() { return this.add(); }
  insertRow() { return this.add(); }
  insertCell() { return this.add(); }
}
const nodes = {};
const $ = k => nodes[k] ??= new Node();
const context = { $, Node, document:{ createElement:()=>new Node(), querySelectorAll:()=>[] },
  element:(_,textContent)=>Object.assign(new Node(),{textContent}), gearbox:v=>v, load:()=>{} };
vm.runInNewContext(fs.readFileSync('src/autoit/web/ownership.js','utf8'),context);
const buttons = ['CA','RU','CA','CA'].map((market_region,i)=>context.compareButton({
  modification_id:i+1, brand:'Fixture', model:'Test', market_region, model_year_from:2024
}));
buttons[0].onclick();
assert.equal($('#calculator').hidden,true);
buttons[1].onclick();
assert.equal($('#calculator').hidden,false);
const rows = $('#specs').children[0].children[0].children[2].children;
const market = rows.find(row=>row.children[0].textContent==='Рынок');
assert.equal(market.className,'diff');
assert.deepEqual(market.children.slice(1).map(c=>c.textContent),['CA','RU']);
buttons[2].onclick();
buttons[3].onclick();
assert.equal($('#chosen').textContent,'3/3');
$('#clear-cars').onclick();
assert.equal($('#chosen').textContent,'0/3');
console.log('Comparison OK');
