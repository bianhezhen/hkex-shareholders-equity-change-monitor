'use strict';
const el = id => document.getElementById(id);
const data = JSON.parse(el('analysis').textContent);
const {recent: r, previous: p, year: y, week, lagged: lag, lagPrevious: beforeLag, people} = data;
const n = v => v == null ? '—' : v.toLocaleString('zh-CN');
const delta = v => (v > 0 ? '+' : '') + n(v);
const pct = (value, total) => total ? (100 * value / total).toFixed(1) + '%' : '—';
const esc = text => String(text).replaceAll('&', '&amp;').replaceAll('<', '&lt;')
  .replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#39;');
const range = period => period.start.slice(5) + ' 至 ' + period.end.slice(5);
const sideName = {buy: '买入', sell: '出售'};
const roleName = {'3A': '董事／最高行政人员', '2': '法团大股东', '1': '个人大股东', '其他': '其他'};
const normalized = value => String(value).toLowerCase().replaceAll('棟','栋').replaceAll('榮','荣')
  .replaceAll('邱栋荣','丘栋荣').replaceAll('潯','浔').replaceAll('資','资')
  .replaceAll('雲','云').replace(/\b(\d{4,5})\.hk\b/g,'$1').replace(/\s+/g,' ').trim();
function searchFields(name,fields,q) {
  const note=data.notes.year[name] || data.notes.recent[name];
  return !q || normalized([name,note?.code,note?.short,...fields].join(' ')).includes(normalized(q));
}
const formula = (a, b, unit) => a === b ? '一样多' : (a > b ? '多 ' : '少 ') + n(Math.abs(a - b)) + unit;
const change = (now, prior) => now === prior ? '持平' : now > prior ? '增加' : '减少';
const source = (event, label) => `<a target="_blank" rel="noopener noreferrer" href="${esc(event[5])}">${label} ↗</a>`;
const table = (labels, rows, cls='mini') => `<table class="${cls}"><thead><tr>${labels.map(s => '<th>'+s+'</th>').join('')}</tr></thead>
 <tbody>${rows.map(cells => '<tr>'+cells.map(s => '<td>'+s+'</td>').join('')+'</tr>').join('')}</tbody></table>`;
const buySell = (label, b, s) => [label, '<b class="buy">'+n(b)+'</b>', '<b class="sell">'+n(s)+'</b>'];

function summary() {
  el('asof').innerHTML = `查询截至 ${data.date}<br>最新有效事件 ${data.latest || '暂无'}`;
  el('headlineDate').textContent = '近期观察　' + range(r);
  const tag = (key, word) => {
    const x = r[key].names, z = p[key].names;
    return word + '覆盖面' + (x === z ? '持平' : x > z ? '扩大' : '收窄');
  };
  el('headline').textContent = p ? tag('buy','买入') + '，' + tag('sell','出售') : '近期买卖披露概览';
  el('leadText').textContent = p
    ? `出现买入披露的证券由 ${n(p.buy.names)} 个变为 ${n(r.buy.names)} 个，其中只出现一天的由 ${n(p.buy.single)} 个变为 ${n(r.buy.single)} 个。至少三天出现买入的证券由 ${n(p.buy.repeat)} 个变为 ${n(r.buy.repeat)} 个。`
    : '当前快照未覆盖完整前期，仅列出已覆盖的区间。';
  const compare = (title, past, current) => [title, n(past), n(current), past == null ? '—' : delta(current - past)];
  el('period').textContent = (p ? '前期 ' + range(p) + '　/　' : '') + '近期 ' + range(r);
  for (const [id, key] of [['breadth','buy'], ['sale','sell']]) {
    const now = r[key], old = p?.[key], name = sideName[key];
    const metrics = [['涉及证券数','names'],['只出现 1 天','single'],['至少出现 3 天','repeat'],['事件天数合计','days'],['披露份数','forms']];
    const rows = metrics.map(([label, k]) => compare(label, old?.[k], now[k]));
    const differs = old && (now.names - old.names) * (now.forms - old.forms) < 0;
    const title = old ? '涉及证券' + change(now.names, old.names) + '，披露份数' + change(now.forms, old.forms) : '涉及 ' + n(now.names) + ' 个证券';
    const line = now.names ? `平均每个证券有 ${(now.days / now.names).toFixed(1)} 个${name}事件日` +
      (old?.names ? `，前期为 ${(old.days / old.names).toFixed(1)} 天。` : '。') : '本期未见符合条件的披露。';
    el(id).innerHTML = `<h3><span class="${key}">${name}</span> · ${title}</h3>` +
      table(['指标','前期','近期','变化'],rows) + `<div class="small">${line}${differs ? '只看表格份数，会漏掉覆盖面的反向变化。' : ''}</div>`;
  }
  let note = week ? `最近 7 个日历日有 ${n(week.valid)} 份有效披露，其中买入 ${n(week.buy.forms)} 份、出售 ${n(week.sell.forms)} 份。` : '';
  if (lag && beforeLag) {
    const consistent = ['buy','sell'].every(side =>
      Math.sign(lag[side].names - beforeLag[side].names) === Math.sign(r[side].names - p[side].names));
    note += `考虑近期可能有补报，把比较窗口同时前移 7 天（${range(beforeLag)} 对比 ${range(lag)}），买入覆盖由 ${n(beforeLag.buy.names)} 个变为 ${n(lag.buy.names)} 个，出售覆盖由 ${n(beforeLag.sell.names)} 个变为 ${n(lag.sell.names)} 个。${consistent ? '两项变化方向均未改变。' : '部分方向发生变化，近期判断对截止日敏感。'}`;
  }
  el('lag').textContent = note;
  el('yearLabel').textContent = y.start + ' 至 ' + y.end + '　·　' + n(y.valid) + ' 份有效披露';
  const bt = y.buy, st = y.sell;
  const contrast = (bt.forms - st.forms) * (bt.names - st.names) < 0;
  el('annual').innerHTML = '<h3>' + (contrast ? '披露份数和覆盖面给出了不同答案' : '年内哪些证券反复出现') + '</h3>' +
    `<p>年内买入表格比出售表格${formula(bt.forms, st.forms,' 份')}，${contrast ? '但' : ''}买入覆盖的证券比出售${formula(bt.names,st.names,' 个')}。</p>` +
    table(['年内累计','买入','出售'], [
      buySell('涉及证券数',bt.names,st.names), buySell('至少出现 3 天',bt.repeat,st.repeat),
      buySell('事件天数合计',bt.days,st.days), buySell('披露份数',bt.forms,st.forms)]) +
    '<div class="small">同一证券同一方向在同一天只计一次。全年覆盖数按证券去重，不能直接相加各月数字。</div>';
  const roles = ['3A','2','1','其他'].filter(k => k !== '其他' || bt.roles[k] + st.roles[k]);
  const diff = bt.roles['3A'] - st.roles['3A'];
  const rest = bt.forms - st.forms - diff;
  const gap = d => d === 0 ? '买卖份数相同' : (d > 0 ? '买入' : '出售') + '多 ' + n(Math.abs(d)) + ' 份';
  el('roles').innerHTML = '<h3>不同申报身份的方向' + (diff * rest < 0 ? '相反' : '对比') + '</h3>' +
    `<p>年内董事及最高行政人员表格中，${gap(diff)}。其他类别合计，${gap(rest)}。</p>` +
    table(['表格类别','买入','出售','买入减出售'],roles.map(k => [
      ...buySell(k === '3A' ? '董事等（3A）' : roleName[k],bt.roles[k],st.roles[k]),delta(bt.roles[k] - st.roles[k])
    ]).concat([[...buySell('合计',bt.forms,st.forms),delta(bt.forms - st.forms)]])) +
    `<div class="small">近期 3A 买入 ${n(r.buy.roles['3A'])} 份、出售 ${n(r.sell.roles['3A'])} 份。申报身份并不说明资金来源。</div>`;
  el('sample').innerHTML = table(['范围','原始表格','剔除','有效','买卖占比'], [r,y].map(t =>
    [t===r ? '近期' : '年内',n(t.raw),n(t.raw-t.valid),n(t.valid),pct(t.buy.forms+t.sell.forms,t.valid)])) +
    `<p>年内其余 ${n(y.valid-bt.forms-st.forms)} 份不纳入买卖比较。其中单独披露证券借出或收回（1313、1314 好仓）的有 ${n(y.loans)} 份，其他增减事件（1113、1213 好仓）有 ${n(y.otherEvents)} 份。</p>`;
}

function chart(key) {
  for (const button of el('metric').querySelectorAll('button')) button.setAttribute('aria-pressed',button.dataset.key === key);
  const labels = {names:'涉及证券数',days:'事件天数合计',forms:'披露份数'};
  const max = Math.max(1,...data.months.flatMap(m => [m.buy[key], m.sell[key]]));
  const area = el('months');
  area.style.setProperty('--n',data.months.length);
  area.innerHTML = data.months.map((m,i) => {
    const b = m.buy[key], s = m.sell[key];
    const tip = `${i + 1} 月${labels[key]}　买入 ${n(b)}，出售 ${n(s)}`;
    return `<div class="month" title="${tip}" role="img" aria-label="${tip}">
      <div class="bars"><span class="buy" style="height:${b*96/max}%"></span><span class="sell" style="height:${s*96/max}%"></span></div>
      <strong>${i+1}月</strong><small><b class="buy">${b}</b><b class="sell">${s}</b></small></div>`;
  }).join('');
  const closed = data.months.slice(0,-1);
  const peak = side => {
    const values = closed.map(m => m[side][key]);
    const highest = Math.max(...values);
    return sideName[side] + (highest > 0 ? '最高为 ' + values.flatMap((v,i) => v===highest ? [i+1] : []).join('、') + ' 月（' + n(highest) + '）' : '暂无记录');
  };
  const ahead = closed.filter(m=>m.buy[key]>m.sell[key]).length;
  el('trendText').innerHTML = (closed.length ? `已结束的 ${closed.length} 个月中，有 ${ahead} 个月买入的${labels[key]}高于出售。` : '') + (closed.length ? `<b>按已结束月份的${labels[key]}比较</b>，${peak('buy')}，${peak('sell')}。` : '') +
    `${data.months.length} 月截至查询日，最新披露可能滞后，未参与峰值比较。`;
}

const sortBy = key => (a,b) => b[key] - a[key] || b.year - a.year || b.events[0][0].localeCompare(a.events[0][0]) || a.id - b.id;
const newGroup = a => a.recent >= 3 && a.year === a.recent && r.start >= y.start;
people.forEach((a,i) => { a.id=i; a.more = a.recent - (a.previous || 0); });
function cases() {
  const multi = people.filter(a => a.recent >= 3);
  const repeated = multi.filter(a => a.side === 'buy' && a.previous > 0);
  const picks = [
    ['年内多日买入',repeated.slice().sort(sortBy('year'))[0]],
    ['近期买入天数增加',repeated.filter(a=>a.more>0).sort(sortBy('recent'))[0]],
    ['年内首见多日出售',multi.filter(a=>a.side==='sell' && newGroup(a)).sort(sortBy('recent'))[0]],
    ['近期多日出售',multi.filter(a=>a.side==='sell').sort(sortBy('recent'))[0]],
    ...multi.sort(sortBy('recent')).slice(0,3).map(a=>['近期多日'+sideName[a.side],a])
  ];
  const used = new Set();
  const items=[];
  for (const [caption,a] of picks) {
    if (!a || used.has(a.name)) continue;
    used.add(a.name);
    const e = a.events[0];
    const action = sideName[a.side];
    const previous = a.previous == null ? '' : `，前期 ${a.previous} 天`;
    items.push(`<article class="box ${a.side}"><span class="kind">${caption}</span>
      <h3>${esc(a.person)} · ${esc(a.name)}</h3>
      <p>近期有 ${a.recent} 天披露${action}${previous}，年内共 ${a.year} 天。最近一次在 ${e[0].slice(5)}${e[1] ? '，涉及 '+esc(e[1])+' 股' : ''}。</p>
      ${source(e,'查看最近一份申报')}</article>`);
    if (items.length === 3) break;
  }
  el('cases').innerHTML = items.join('');
  el('casesNote').textContent = !items.length ? '当前区间没有满足多日条件的记录。' :
    (r.start >= y.start ? `近期有 ${multi.filter(a=>a.side==='buy' && newGroup(a)).length} 组买入、${multi.filter(a=>a.side==='sell' && newGroup(a)).length} 组出售在年内首次出现且涉及至少 3 天。` : '') +
    '每组对应一个证券名称、披露人、表格类别和方向。个案按天数选取，同一证券只展示一个例子。';
}

let selected=[], offset=0;
const limit=12;
function filterList() {
  const q=el('query').value.trim().toLowerCase();
  const key=el('sort').value, side=el('side').value, role=el('role').value;
  selected=people.filter(a => {
    if (side && a.side!==side || (role==='manager' ? !(a.kind==='2' && Object.hasOwn(data.managers,a.person)) : role && role!==a.kind)) return false;
    if (key==='new' && !newGroup(a) || key==='more' && a.more<=0) return false;
    if (key==='year' && !a.year || key==='recent' && !a.recent) return false;
    return searchFields(a.name,[a.person,data.managers[a.person]],q) || a.events.some(e=>e[4].toLowerCase().includes(q));
  });
  selected.sort(key==='last' ? (a,b)=>b.events[0][0].localeCompare(a.events[0][0]) : sortBy(key==='new'?'recent':key));
  offset=0;
  renderList();
}
function renderList() {
  el('list').innerHTML=selected.slice(offset,offset+limit).map(a=>{
    const e=a.events[0];
    return `<tr>
      <td><button class="namebutton" data-id="${a.id}" aria-expanded="false">${esc(a.person)} · ${esc(a.name)}</button><small>${roleName[a.kind]}</small></td>
      <td class="${a.side}"><b>${sideName[a.side]}</b></td>
      <td class="em">${n(a.recent)}</td><td>${n(a.previous)}</td><td>${n(a.year)}</td>
      <td>${e[0]}</td><td>${esc(e[3] || '—')}</td><td>${source(e,'查看')}</td>
    </tr>`;
  }).join('');
  el('prev').disabled=offset===0;
  el('next').disabled=offset+limit>=selected.length;
  el('result').textContent=selected.length ? `第 ${n(offset+1)}–${n(Math.min(selected.length,offset+limit))} 组，共 ${n(selected.length)} 组` : '无匹配记录，可切换到年内天数或清除筛选';
}
el('list').addEventListener('click',e=>{
  const button=e.target.closest('[data-id]');
  if (!button) return;
  const tr=button.closest('tr');
  if (button.getAttribute('aria-expanded')==='true') {
    tr.nextElementSibling.remove();
    button.setAttribute('aria-expanded','false');
    return;
  }
  const a=people[Number(button.dataset.id)];
  const entries=a.events.map(v=>`<a href="${esc(v[5])}" target="_blank" rel="noopener noreferrer">${[v[0],v[6]+' · '+v[1],v[2],v[3],v[4]].map(x=>'<span>'+esc(x||'—')+'</span>').join('')}</a>`).join('');
  tr.insertAdjacentHTML('afterend',`<tr class="evidence"><td colspan="8"><small>年内及近期全部同向表格 · 日期 / 原因及涉及股数 / 每股均价 / 事后比例 (%) / 表格序号</small><div class="eventlist">${entries}</div></td></tr>`);
  button.setAttribute('aria-expanded','true');
});
if (!p) el('sort').querySelector('[value="more"]').disabled=true;
if (r.start<y.start) el('sort').querySelector('[value="new"]').disabled=true;
for(const id of ['query','side','role','sort']) el(id).addEventListener('input',filterList);
el('prev').onclick=()=>{offset-=limit;renderList();};
el('next').onclick=()=>{offset+=limit;renderList();};
el('metric').addEventListener('click',e=>{if(e.target.dataset.key) chart(e.target.dataset.key);});
summary();
chart('names');
cases();
filterList();
