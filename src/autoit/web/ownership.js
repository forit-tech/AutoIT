// Состояние живёт только на этой странице. Ключ — ID модификации.
const picks = new Map();
const calc = $('#calculator');
const result = $('#outcome');
let calculation;
const labels = {
  purchase:'Покупка, ₽', consumption:'Расход, л/100 км', fuel_price:'Топливо, ₽/л',
  maintenance:'ТО, ₽/год', insurance:'Страховка, ₽/год', tax:'Налог, ₽/год',
  repair:'Ремонт, ₽/год', other:'Прочее, ₽/год', resale:'Перепродажа в конце срока, ₽'
};
const entries = () => Array.from(picks.values());
const title = v => [v.brand, v.model, v.version_name, v.trim_level].filter(Boolean).join(' · ');

function compareButton(item) {
  const b = element('button', 'Сравнить');
  b.className = 'pick';
  b.dataset.id = item.modification_id;
  b.onclick = () => {
    const id = item.modification_id;
    if (picks.has(id)) picks.delete(id);
    else if (picks.size < 3) picks.set(id, {item, values:{}, resale:{}});
    renderSelection();
  };
  updatePick(b);
  return b;
}

function updatePick(b) {
  const active = picks.has(Number(b.dataset.id));
  b.textContent = active ? 'Убрать из сравнения' : 'Сравнить';
  b.setAttribute('aria-pressed', String(active));
  b.disabled = !active && picks.size >= 3;
}

function invalidate() {
  calculation?.abort();
  result.replaceChildren();
}

function table(caption, rows, differences=false) {
  const wrapper = element('div','');
  wrapper.className = 'scroll';
  wrapper.tabIndex = 0;
  const t = document.createElement('table');
  t.append(element('caption', caption));
  const head = t.createTHead().insertRow();
  for (const name of ['Параметр', ...entries().map(e=>title(e.item))]) {
    const th = element('th', name);
    th.scope = 'col';
    head.append(th);
  }
  const body = t.createTBody();
  for (const [name, values] of rows) {
    const tr = body.insertRow();
    const th = element('th', name);
    th.scope = 'row';
    tr.append(th);
    if (differences && new Set(values.filter(v=>v!=null)).size > 1) tr.className = 'diff';
    for (const value of values) {
      const cell = tr.insertCell();
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value ?? 'Нет данных';
    }
  }
  wrapper.append(t);
  return wrapper;
}

function sources(item) {
  const list = element('div','');
  for (const s of item.sources ?? []) {
    if (!/^https?:\/\//i.test(s.url)) continue;
    const link = element('a','Источник · ' + s.observed_on);
    link.href = s.url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    list.append(link);
    if (s.note) list.append(element('small',s.note));
  }
  return list.childElementCount ? list : null;
}

function renderSelection() {
  invalidate();
  $('#chosen').textContent = picks.size + '/3';
  document.querySelectorAll('.pick').forEach(updatePick);
  const list = $('#selection');
  list.replaceChildren();
  for (const {item} of entries()) {
    const b = element('button', title(item) + ' ×');
    b.setAttribute('aria-label','Убрать ' + title(item));
    b.onclick = () => { picks.delete(item.modification_id); renderSelection(); };
    list.append(b);
  }
  if (picks.size === 3) list.append(element('small','Выбрано три. Уберите одну версию, чтобы добавить другую.'));
  $('#clear-cars').disabled = !picks.size;
  calc.hidden = picks.size < 2;
  $('#compare-hint').textContent = calc.hidden ? 'Выберите в подборе две или три разные модификации.' :
    'Цветом выделены различия между известными значениями.';
  $('#specs').replaceChildren();
  $('#assumptions').replaceChildren();
  if (calc.hidden) return;
  const fields = {origin_country:'Страна марки', generation_code:'Поколение', market_region:'Рынок',
    model_year_from:'Модельный год от',model_year_to:'Модельный год до',body_type:'Кузов',
    engine:'Двигатель',displacement_cc:'Объём, см³',power_hp:'Мощность, л.с.',fuel_type:'Топливо',
    transmission:'Коробка',drivetrain:'Привод',steering_side:'Руль',trim_level:'Комплектация'};
  const rows = Object.entries(fields).map(([key,name])=>[name, entries().map(({item})=>{
    if (key==='transmission') return gearbox(item[key]);
    if (key==='steering_side') return new Map([['left','Слева'],['right','Справа'],['center','По центру']]).get(item[key]) ?? item[key];
    return item[key];
  })]);
  rows.push(['Источники',entries().map(e=>sources(e.item))]);
  $('#specs').append(table('Характеристики',rows,true));
  renderInputs();
}

function renderInputs() {
  const years = $('#years').value;
  $('#assumptions').replaceChildren();
  for (const e of entries()) {
    const field = document.createElement('fieldset');
    field.append(element('legend',title(e.item)));
    for (const [key,text] of Object.entries(labels)) {
      const label = element('label',text);
      const input = document.createElement('input');
      const resale = key === 'resale';
      const store = resale ? e.resale : e.values;
      const name = resale ? years : key;
      input.type='number';
      input.min='0';
      input.step='0.01';
      input.max=key==='consumption' ? '1000' : key==='fuel_price' ? '100000' : '99999999999';
      input.name=key;
      input.placeholder='Нет данных';
      input.value=store[name] ?? '';
      input.oninput=()=>{store[name]=input.value;};
      label.append(input);
      field.append(label);
    }
    $('#assumptions').append(field);
  }
}

function showCompare(active) {
  $('#catalog').hidden = active;
  $('#ownership').hidden = !active;
  $('#browse').setAttribute('aria-pressed', String(!active));
  $('#compare').setAttribute('aria-pressed', String(active));
  $('h1').textContent = active ? 'Сравнение и владение' : 'Подбор автомобиля';
}
$('#browse').onclick=()=>showCompare(false);
$('#compare').onclick=()=>showCompare(true);
$('#clear-cars').onclick=()=>{picks.clear(); renderSelection(); showCompare(false);};
$('#years').onchange=()=>{invalidate(); renderInputs();};
calc.oninput=invalidate;
$('#reset-values').onclick=()=>{
  for (const e of entries()) {e.values={}; e.resale={};}
  $('#km').value='';
  $('#years').value='1';
  invalidate();
  renderInputs();
};

const rub = value => value == null ? null :
  Number(value).toLocaleString('ru-RU',{maximumFractionDigits:2}) + ' ₽';

function showResults(data) {
  const costs=data.results;
  const rows=[];
  const components={purchase:'Покупка',fuel:'Топливо',maintenance:'ТО',insurance:'Страховка',
    tax:'Налог',repair:'Ремонт',other:'Прочее'};
  for (const [key,name] of Object.entries(components)) {
    rows.push([name,costs.map(c=>rub(c.components[key]))]);
  }
  const totals={known_outflow:'Известные выплаты',total_outflow:'Все выплаты',resale:'Перепродажа',
    net_cost:'Стоимость владения',per_year:'В среднем за год',per_month:'В среднем за месяц',
    per_km:'На километр',difference:'Разница с первой машиной'};
  for (const [key,name] of Object.entries(totals)) {
    rows.push([name,costs.map(c=>key==='per_km' && !data.distance ? 'Нет пробега' : rub(c[key]))]);
  }
  result.replaceChildren(element('h2','Расчёт за срок · ' + data.distance.toLocaleString('ru-RU') + ' км'));
  if (!data.complete) result.append(element('p','Расчёт неполный. Для сравнения итогов заполните пропуски.'));
  const max=Math.max(1,...costs.map(c=>Math.abs(Number(c.net_cost))));
  costs.forEach((c,i)=>{
    const name=title(entries()[i].item);
    if (c.missing.length) result.append(element('p',name + ' — нужны поля «' + c.missing.map(k=>labels[k]).join('», «')+'».'));
    if (data.complete) {
      result.append(element('p',name+' — '+rub(c.net_cost)));
      const bar=document.createElement('meter');
      bar.max=max;
      bar.value=Math.abs(Number(c.net_cost));
      bar.setAttribute('aria-label',name+' — абсолютная величина стоимости');
      result.append(bar);
    }
  });
  if (costs.some(c=>Number(c.net_cost)<0)) result.append(element('p','Полосы показывают величину без знака. Проверьте, почему перепродажа превышает выплаты.'));
  result.append(table('Расходы за весь срок и средние значения',rows));
  result.append(element('p','Владение = все выплаты минус перепродажа. Потеря стоимости уже учтена.'));
  result.scrollIntoView({block:'start'});
}

calc.onsubmit=async event=>{
  event.preventDefault();
  invalidate();
  const request=calculation=new AbortController();
  const years=Number($('#years').value);
  const cars=entries().map(e=>({modification_id:e.item.modification_id,
    ...Object.fromEntries(Object.entries(e.values).filter(([,v])=>v!=='')),resale:e.resale[years] || null}));
  result.textContent='Считаем…';
  try {
    const response=await fetch('/api/ownership',{method:'POST',signal:request.signal,
      headers:{'Content-Type':'application/json'},body:JSON.stringify({years,annual_km:Number($('#km').value),cars})});
    if (!response.ok) throw Error();
    const data=await response.json();
    if (!request.signal.aborted) showResults(data);
  } catch {
    if (!request.signal.aborted) result.textContent='Не удалось рассчитать. Проверьте значения и доступность сервера.';
  }
};
renderSelection();
load();
