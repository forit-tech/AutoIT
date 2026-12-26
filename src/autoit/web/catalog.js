const $ = selector => document.querySelector(selector);
const form = $('#filters');
const cards = $('#cards');
const size = 9;
let page = 1;
let applied = new URLSearchParams();
let pending;

function gearbox(value) {
  if (value === 'AT') return 'Автомат · AT';
  if (/^\d*MT$/.test(value)) return 'Механика · ' + value;
  if (/^\d*DCT$/.test(value)) return 'Робот · ' + value;
  return value;
}

async function refreshOptions(request) {
  const message = $('#options-status');
  try {
    const response = await fetch('/api/filter-options', {signal: request.signal, cache: 'no-store'});
    if (!response.ok) throw Error();
    const options = await response.json();
    if (request !== pending) return;
    const changed = [];
    for (const key of ['brand', 'model', 'body_type', 'transmission', 'fuel_type', 'drivetrain', 'market_region']) {
      const field = form.elements.namedItem(key);
      const values = options[key];
      const nodes = values.map(v => new Option(key === 'transmission' ? gearbox(v) : v, v));
      if (field.list) {
        field.list.replaceChildren(...nodes);
      } else {
        const selected = field.value;
        field.replaceChildren(field.options[0], ...nodes);
        if (values.includes(selected)) field.value = selected;
        else if (selected) changed.push(key);
      }
    }
    message.textContent = changed.length ? 'Часть вариантов исчезла. Нажмите «Подобрать» для нового поиска.' : '';
  } catch {
    if (request === pending) {
      message.textContent = 'Списки не обновились. Нажмите «Подобрать», чтобы повторить.';
    }
  }
}


function element(tag, value) {
  const node = document.createElement(tag);
  node.textContent = value ?? 'Нет данных';
  if (value == null) node.className = 'missing';
  return node;
}

function card(item) {
  const article = document.createElement('article');
  const top = document.createElement('div');
  top.append(element('h3', item.brand + ' ' + item.model), element('span', [item.body_type, item.market_region, item.model_year_from].filter(Boolean).join(' · ') || null));
  const power = item.power_hp == null ? 'Мощность · Нет данных' : item.power_hp + ' л.с.';
  article.append(top, element('p', item.version_name), element('strong', power));
  const specs = document.createElement('dl');
  for (const [label, value] of [
    ['Двигатель', item.engine],
    ['Коробка', gearbox(item.transmission)],
    ['Топливо', item.fuel_type],
    ['Привод', item.drivetrain],
    ['Комплектация', item.trim_level]
  ]) {
    const row = document.createElement('div');
    row.append(element('dt', label), element('dd', value));
    specs.append(row);
  }
  article.append(specs, compareButton(item));
  return article;
}

async function load(number = 1) {
  pending?.abort();
  const request = pending = new AbortController();
  refreshOptions(request);
  const params = new URLSearchParams(applied);
  const [sort, order] = $('#sort').value.split(' ');
  for (const [key, value] of Object.entries({sort, order, page:number, page_size:size})) {
    params.set(key, value);
  }
  page = number;
  $('#status').textContent = 'Загружаем каталог…';
  $('#count').textContent = '';
  cards.replaceChildren();
  $('nav').hidden = $('#retry').hidden = true;
  try {
    const response = await fetch('/api/modifications?' + params, {signal:request.signal});
    if (response.status === 422) {
      $('#status').textContent = 'Проверьте фильтры. Нижняя граница мощности должна быть не выше верхней.';
      return;
    }
    if (!response.ok) throw Error();
    const data = await response.json();
    if (request !== pending) return;
    const pages = Math.ceil(data.total / size);
    if (number > 1 && number > pages) return load(1);
    $('#status').textContent = data.total ? '' : 'Совпадений нет. Измените параметры или сбросьте фильтры.';
    $('#count').textContent = data.total;
    cards.replaceChildren(...data.items.map(card));
    $('nav').hidden = pages <= 1;
    $('#page').textContent = number + ' из ' + pages;
    $('#prev').disabled = number === 1;
    $('#next').disabled = number >= pages;
    if (number > 1) $('#heading').scrollIntoView();
  } catch (error) {
    if (request !== pending) return;
    $('#status').textContent = 'Каталог недоступен. Проверьте подключение к серверу.';
    $('#retry').hidden = false;
  }
}

form.onsubmit = event => {
  event.preventDefault();
  applied = new URLSearchParams();
  for (const [key, value] of new FormData(form)) {
    if (value.trim()) applied.set(key, value.trim());
  }
  load();
};
form.onreset = () => {
  applied = new URLSearchParams();
  $('#sort').selectedIndex = 0;
  load();
};
$('#sort').onchange = () => load();
$('#prev').onclick = () => load(page - 1);
$('#next').onclick = () => load(page + 1);
$('#retry').onclick = () => load(page);

