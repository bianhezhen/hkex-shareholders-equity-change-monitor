const sides=['buy','sell'];
const opposite=side=>side==='buy'?'sell':'buy';
const screenCount=(period,test)=>data.capital[period].filter(test).length;
const both=v=>v.buy.flags.length>0 && v.sell.flags.length>0;
const names=items=>new Set(items.map(v=>v.name)).size;
const counts=[
  ['机会清单',v=>v.buy.flags.length],
  ['风险清单',v=>v.sell.flags.length],
  ['同时入选',both],
  ['高管与机构分歧',v=>v.buy.flags.includes('高管与机构分歧')]
];
el('totals').innerHTML=table(['证券数','近期','年内'],counts.map(([label,test])=>
  [label,...['recent','year'].map(per=>n(screenCount(per,test)))]),'');
el('spanLabel').textContent=`近期 ${r.start} 至 ${r.end}　·　年内自 ${y.start}`;
const multi=(side,role)=>screenCount('recent',v=>v[side].flags.includes(role+'多日'));
el('verdict').textContent=`高管多日增持 ${multi('buy','高管')} 只，减持 ${multi('sell','高管')} 只`;
const combinations=data.risks.recent.combo;
el('insight').textContent=`近期大型机构多日增持 ${multi('buy','机构')} 只，减持 ${multi('sell','机构')} 只。另有 ${names(combinations)} 只证券出现借出股份并增加衍生工具淡仓的申报。先核对是否有反向交易，再判断行动能否持续。`;
el('sampleNames').textContent=`机构样本按 ${Object.keys(data.managers).length} 个申报全名匹配，合并同一机构家族，包括 ${[...new Set(Object.values(data.managers))].join('、')}。不代表全部大型机构，也不按资产规模排名。投行等金融集团样本包括 ${Object.values(data.banks).join('、')}，只作背景，不触发机构买卖信号。`;

function pagination(id,offset,total,limit,go,unit) {
  const target=el(id);
  target.innerHTML=`<span class="small">${total?`${offset+1}–${Math.min(offset+limit,total)} / ${n(total)} ${unit}`:'无匹配记录'}</span>
    <div><button ${offset===0?'disabled':''}>上一页</button><button ${offset+limit>=total?'disabled':''}>下一页</button></div>`;
  target.querySelectorAll('button').forEach((btn,i)=>btn.onclick=()=>go(offset+(i?1:-1)*limit));
}
function chooseScope(id,changeScope){
  el(id).addEventListener('click',e=>{
    if(!e.target.dataset.scope)return;
    for(const b of el(id).querySelectorAll('button')) b.setAttribute('aria-pressed',b===e.target);
    changeScope(e.target.dataset.scope);
  });
}
let scope='recent';
const actors=part=>[...part.director.actors,...part.manager.actors];
const money=hkd=>hkd>=1e8?(hkd/1e8).toFixed(2)+' 亿':n(Math.round(hkd/1e4))+' 万';
const eventAt=([i,j])=>people[i].events[j];
const trailNames=t=>t.paths.map(path=>people[path[0][0]].person);
function trailHtml(t){
  const names=trailNames(t), primary=t.paths[0], events=primary.map(eventAt);
  const person=people[primary[0][0]];
  const steps=events.map(event=>{
    const pct=event[3].match(/^([\d.]+)\(L\)/);
    const action=event[6]==='1001(L)'?'举牌':event[6]==='1201(L)'?'减持':'增持';
    const before=event[0]<data[scope].start?'期前 ':'';
    return source(event,`${before}${event[0].slice(5)} ${action}<b>${pct?esc(pct[1])+'%':'—'}</b>`);
  }).join('<span>→</span>');
  const last=events.at(-1);
  const post=last[7].match(/^([\d,]+)\(L\)/);
  const overlap=names.length>1?`<small>${names.length} 个主体的记录重叠，合并展示，未加总股数。</small>`:'';
  const evidence=t.paths.map(path=>`<p>${esc(people[path[0][0]].person)}　${path.map(ref=>{
    const e=eventAt(ref);
    return source(e,`${e[0]} ${esc(e[6])} ${esc(e[1])} ${esc(e[2])}`);
  }).join('<br>')}</p>`).join('');
  const caution=t.exit?`<p class="warning">${t.exit} 另有 1704 申报，已不再持有须具报权益。无法据此确定剩余持股或交易方式。</p>`:'';
  const sale=last[6]==='1201(L)'&&!t.flags.includes('举牌后减持')?'<small>同一申报人随后有出售，注意最后一笔方向。</small>':'';
  return `<div class="stakePath"><b>${esc(person.person)}</b>　<small>${roleName[person.kind]} · ${t.flags.join(' / ')}</small>
    <div class="trailSteps">${steps}</div>
    <small>${last[0]} 事后好仓 ${post?esc(post[1])+' 股':'股数待核'}${last[3].includes('(S)')?'，另见淡仓':''}。不代表当前持仓。</small>${sale}${overlap}${caution}
    <details><summary>核对申报主体和逐笔原表</summary>${evidence}</details></div>`;
}
function holderBlock(trails){
  if(!trails.length)return '';
  const extra=trails.length>1?`<details><summary>其余 ${trails.length-1} 组举牌记录</summary>${trails.slice(1).map(trailHtml).join('')}</details>`:'';
  return trailHtml(trails[0])+extra;
}
function trailMatches(t,query) {
  return trailNames(t).some(p=>normalized(p+' '+(data.managers[p]||'')).includes(normalized(query)));
}
function matchesTrack(v,side,period,query,role,signal){
  const t=v[side], note=data.notes[period][v.name];
  if(!t.flags.length || (role && !t[role].count))return false;
  if(signal==='both'?!both(v):signal==='only'?both(v):signal==='verified'?!note:signal&&!t.flags.includes(signal))return false;
  if(!query)return true;
  const fields=actors(t).flatMap(a=>[a.family,people[a.id].person]);
  return searchFields(v.name,fields,query)||t.holder.trails.some(x=>trailMatches(x,query));
}
function advanceTo(period,query='',signal=''){
  el('actionQuery').value=query;
  el('driver').value='';
  el('signal').value=signal;
  el('scope').querySelector(`[data-scope="${period}"]`).click();
  el('screens').scrollIntoView();
}
function renderLeaders(){
  const summaries=[];
  for(const period of ['recent','year']){
    const hits=data.capital[period].filter(v=>v.buy.flags.includes('举牌后加仓'));
    if(!hits.length)continue;
    const notes=data.notes[period];
    const ranked=hits.map(v=>{
      const t=v.buy.holder.trails.find(x=>x.flags.includes('举牌后加仓'));
      const events=t.paths[0].map(eventAt);
      const active=!t.exit && !events.some(e=>e[6]==='1201(L)');
      const note=notes[v.name];
      const verified=note?.refs.some(([i,j])=>t.paths.some(path=>path.some(([x,y])=>i===x&&j===y)));
      return {v,t,events,active,note,verified:!!verified};
    }).sort((a,b)=>Number(b.active)-Number(a.active)||Number(b.verified)-Number(a.verified)||
      Number(b.events[0][0]>=r.start)-Number(a.events[0][0]>=r.start)||
      Number(b.t.flags.includes('举牌达 7%'))-Number(a.t.flags.includes('举牌达 7%'))||
      b.events.length-a.events.length||b.events.at(-1)[0].localeCompare(a.events.at(-1)[0]));
    const best=ranked.find(a=>a.active && (period==='recent'||a.events.at(-1)[0]<r.start))||ranked[0];
    const {v,t,events,note}=best;
    const title=note?`${note.short} ${note.code}`:v.name;
    const person=trailNames(t)[0];
    const path=events.map(e=>e[3].match(/^([\d.]+)\(L\)/)?.[1]||'—');
    const values=path.length<=4?path.map(v=>v+'%').join(' → '):`${path[0]}% → … → ${path.at(-1)}%`;
    const dates=`${events[0][0].slice(5)} 至 ${events.at(-1)[0].slice(5)}`;
    summaries.push(`<div class="row">
      <div><h3>${period==='year'?'年内':'近期'}举牌后加仓 · ${hits.length} 只</h3>
       <button class="namebutton" data-period="${period}" data-name="${esc(note?.code||v.name)}">${esc(title)}　${esc(person)}　${esc(values)} ↘</button>
       <small>${dates} · ${best.active?'事后好仓占该股类比例':'另有后续变化，须复核'}</small></div>
       <button data-period="${period}" class="small">查看全部 ${hits.length} 只</button></div>`);
  }
  el('stakes').hidden=!summaries.length;
  el('stakes').innerHTML=summaries.join('');
}
el('stakes').addEventListener('click',e=>{
  const b=e.target.closest('[data-period]');
  if(b)advanceTo(b.dataset.period,b.dataset.name||'',b.dataset.name?'':'举牌后加仓');
});

function actorLine(info) {
  const a=people[info.id], event=a.events[0];
  const alias=a.person===info.family?'':esc(info.family)+' · ';
  const label=a.kind==='3A'?'董事等':'机构';
  const amount=info.peak>=10000?` · 单表最高约 ${money(info.peak)}港元`:'';
  const freq=`近期 ${n(a.recent)} 天`+(a.previous==null?'':` / 前期 ${n(a.previous)} 天`)+` / 年内 ${n(a.year)} 天`;
  return `<div class="actor"><b>${label}　${alias}${esc(a.person)}</b>　${source(event,event[0].slice(5)+' '+sideName[a.side])}
    <small>${freq}${amount}</small><small>最近 ${esc(event[6])}　${esc(event[1])}　${esc(event[2])}　事后比例 (%) ${esc(event[3]||'—')}</small></div>`;
}
function interpretation(v,side) {
  const t=v[side], buying=side==='buy';
  if(t.flags.includes('高管与机构分歧')) return '区间内高管与机构的交易方向有分歧。核对先后顺序、交易身份、价格及后续持股，再判断哪一方在持续行动。';
  if(both(v)) return '同期也有反向交易。逐一核对是否为同一人往返交易、产品调仓或不同主体分歧。单边记录不能代表净方向。';
  if(t.holder.count){
    if(!buying)return '对比举牌与出售的先后、持股变化和后续减持。若已低于 5%，之后可能不再有同类披露。';
    if(t.holder.trails[0].exit)return '后续已出现不再持有须具报权益的记录。先核对变动原因，不能沿用举牌时的比例。';
    if(t.flags.includes('举牌后加仓'))return '跨过 5% 后继续买入，值得核实资金来源和持股链。追踪下一份披露是否反向、公司盈利能否兑现，先查股本变化再比较持股比例。';
    return '首次跨线时可能已有持仓。核实是否涉及上市配售、协议受让或关联安排，再看是否继续主动买入。';
  }
  if(t.director.shared || t.manager.shared)return '先检查是否为配偶、信托或同一持股链的申报，再评估交易规模。';
  if(t.flags.includes('高管与机构同向'))return buying?'对照双方出资身份、持股变化和下一份业绩，验证是否有独立资金持续增持。':'核查是否有减持计划或配售，结合后续申报与成交量评估供给压力。';
  if(t.manager.count) return buying?'核实实益拥有人与投资经理身份，检查淡仓和被动调仓。后续若很快回卖，应降低信号权重。':'核对产品赎回、指数调整及淡仓变化。跟踪相同主体是否继续降低好仓，跌破门槛后披露可能减少。';
  if(buying)return '查原表是否为直接出资、占原持仓多少，跟踪后续追加与经营现金流。若属关联安排，信号较弱。';
  return '检查减持是否源于行权、信托安排或既定计划。若无后续出售且主营现金流稳定，暂不作持续减持判断。';
}
function renderPick(v,side){
  const note=data.notes[scope][v.name], t=v[side], other=v[opposite(side)];
  const query=el('actionQuery').value.trim(), filter=el('signal').value;
  const trails=[...t.holder.trails].sort((a,b)=>Number(trailMatches(b,query))-Number(trailMatches(a,query))||
    Number(b.flags.includes(filter))-Number(a.flags.includes(filter)));
  const shown=new Set(trails.length?trailNames(trails[0]):[]);
  const main=actors(t).filter(a=>!shown.has(people[a.id].person)), oppositeActors=actors(other);
  const title=note?`${esc(note.short)} <small>${note.code} · ${esc(v.name)}</small>`:esc(v.name);
  const overlap=t.director.shared+t.manager.shared;
  const bankInfo=[...t.bank.actors,...other.bank.actors].map(a=>a.family);
  const bankLine=bankInfo.length?`<small>另见${esc([...new Set(bankInfo)].join('、'))}集团申报，未计作资管确认。</small>`:'';
  const extra=main.slice(2);
  const details=extra.length?`<details><summary>其余 ${extra.length} 名同向申报人</summary>${extra.map(actorLine).join('')}</details>`:'';
  const reverse=oppositeActors.length?`<p class="warning">同时有${sideName[opposite(side)]}记录　${oppositeActors.slice(0,3).map(a=>source(people[a.id].events[0],esc(a.family))).join('、')}${oppositeActors.length>3?'等':''}</p>`:
    other.holder.count?`<p class="warning">本证券还有大股东${sideName[opposite(side)]}记录，见另一侧清单。</p>`:'';
  const caution=overlap?`<p class="warning">${overlap} 组日期、股数和均价重叠，需排查关联申报。</p>`:'';
  const bonus=note?.code==='03636'?'<a target="_blank" rel="noopener noreferrer" href="https://www1.hkexnews.hk/listedco/listconews/sehk/2026/1104/2026110401868_c.pdf#page=7">股本月报 ↗</a>':'';
  const sources=note?note.refs.map(([i,j],k)=>source(people[i].events[j],`原表 ${k+1}`)).join('　'):'';
  return `<article class="pick"><h3>${title}</h3>
    <div class="tags">${t.flags.map(f=>`<span>${esc(f)}</span>`).join('')}</div>
    ${holderBlock(trails)}${main.slice(0,2).map(actorLine).join('')}${details}${reverse}${caution}
    ${note?`<p><b>原表核查　</b>${esc(note.finding)}</p>`:''}
    <p class="review"><b>${side==='buy'?'验证机会':'排查风险'}　</b>${esc(note?.check||interpretation(v,side))}</p>
    ${bankLine}<div class="row"><button class="namebutton" data-stock="${esc(v.name)}">本证券买卖明细 ↓</button><span>${sources} ${bonus}</span></div>
    </article>`;
}
function renderTrack(side,at=0){
  const query=el('actionQuery').value.trim().toLowerCase();
  const signal=el('signal').value, role=el('driver').value, notes=data.notes[scope];
  const noteOrder=Object.keys(notes);
  const matched=data.capital[scope].filter(v=>matchesTrack(v,side,scope,query,role,signal));
  const priority=v=>{
    const t=v[side];
    if(side==='buy' && t.flags.includes('举牌后加仓') && notes[v.name] && !both(v))return -200+noteOrder.indexOf(v.name);
    if(scope==='recent' && notes[v.name]) return (both(v)?-50:-100)+noteOrder.indexOf(v.name);
    if(both(v))return 5;
    if(t.flags.includes('举牌后加仓') && t.flags.includes('举牌达 7%') && !t.holder.trails[0].exit)return 0;
    if(t.flags.includes('高管与机构同向'))return 0;
    if(t.director.distinct>=2 || t.manager.distinct>=2)return 1;
    if(t.flags.some(f=>f.endsWith('多日')))return 2;
    return 3;
  };
  const days=v=>Math.max(v[side].director.days,v[side].manager.days);
  const peak=v=>Math.max(v[side].director.peak,v[side].manager.peak);
  matched.sort((a,b)=>priority(a)-priority(b)||days(b)-days(a)||peak(b)-peak(a));
  el(side+'Count').textContent=n(matched.length)+' 只证券';
  el(side+'Cards').innerHTML=matched.slice(at,at+4).map(v=>renderPick(v,side)).join('')||'<p class="pick">未发现符合这些条件的证券，可清除筛选或切换周期。</p>';
  pagination(side+'Pages',at,matched.length,4,i=>{
    renderTrack(side,i);
    el(side+'Cards').closest('.track').scrollIntoView();
  },'只');
}
function renderTracks(){
  const t=data[scope];
  const tally=(side,flag)=>screenCount(scope,v=>v[side].flags.includes(flag));
  const counts=side=>`多日${side==='buy'?'增持':'减持'} ${tally(side,'高管多日')} 只`;
  el('signalSummary').textContent=`${scope==='year'?'今年以来':'近期'}，高管${counts('buy')}、${counts('sell')}。大型机构多日增持 ${tally('buy','机构多日')} 只、减持 ${tally('sell','机构多日')} 只。双方同向买入 ${tally('buy','高管与机构同向')} 只、同向卖出 ${tally('sell','高管与机构同向')} 只，${screenCount(scope,both)} 只同时进入两张清单。`;
  el('signalSummary').textContent+=` 其中 ${tally('buy','举牌后加仓')} 只出现举牌后加仓，${tally('sell','举牌后减持')} 只出现举牌后减持。`;
  const query=el('actionQuery').value.trim();
  const showYear=scope==='recent' && query && data.capital.year.some(v=>sides.some(side=>matchesTrack(v,side,'year',query,'','')));
  el('otherPeriod').innerHTML=showYear?'<button class="namebutton">年内还有匹配记录，查看今年以来的完整轨迹 →</button>':'';
  el('scopeText').textContent=`${t.start} 至 ${t.end}　·　${scope==='recent'?'优先展示核查案例，再按':'优先展示核查过的举牌后加仓，再按'}同向、多主体、多日等条件排列，同组优先显示天数较多的证券。两栏可分别翻页。`;
  sides.forEach(side=>renderTrack(side));
}
chooseScope('scope',key=>{scope=key;renderTracks();});
for(const id of ['actionQuery','driver','signal'])el(id).addEventListener('input',renderTracks);
el('resetActions').onclick=()=>{
  for(const id of ['actionQuery','driver','signal'])el(id).value='';
  renderTracks();
};
el('screens').addEventListener('click',e=>{
  if(!e.target.dataset.stock)return;
  el('query').value=e.target.dataset.stock;
  el('side').value=el('role').value='';
  el('sort').value=scope;
  filterList();
  el('explore').scrollIntoView();
});
el('otherPeriod').onclick=()=>advanceTo('year',el('actionQuery').value);
renderLeaders();
renderTracks();
function openCase(){
  const match=location.hash.match(/^#(recent|year)-(\d{5})$/);
  if(match)advanceTo(match[1],match[2]);
}
window.addEventListener('hashchange',openCase);
openCase();

let riskScope='recent';
const readings={
  combo:'同表同时出现 1313(L) 与 14011–14015(S)。14012 明示交付义务，14015 仅为综合类别。需核对合约条款及后续归还、到期、行权或交付，不能据此推定备兑认购、锁价或已卖出。',
  short:'从末次申报回看，比较好仓股数相同且两仓股数均明确的连续记录，可用窗口前最近一份作参照。只列末次淡仓高于参照的组。按股数作差，未填淡仓不按零处理，端点之间未披露的交易无法还原。',
  follow:'1312 或 1314 搭配 1501x 提示借股归还并有衍生工具到期或注销。1203 可能涉及股份或款项交付，1304 为被行权。需逐笔匹配合约，核对好仓变化后才能判断结果。',
  placing:'1209 为配出旧股，1210 为配售中新股发行。1010、1110 代表承配获股，1011、1111 代表配出后获新股。请核对融资公告、折价、锁定期和发行股本，不能仅凭缺少一份表推断大股东套现。',
  pledge:'1305 为向合资格借出人以外的人提供股份权益作保证，同时列出同期间同一主体的 1306 解除记录。排除投行样本。核对融资用途、担保比例和到期日，不能以份数相减推算未解除余额或认定强平。',
  threshold:'表格 1、2 的单一 1001 买入，或单一 1201 出售后好仓低于 5%。核实当前事前比例与上次事后比例，另查股本变动。首次达到门槛时可能早已持股，低于门槛也可能仍持有大量股份。'
};
function trailItem(e) {
  return `<p>${source(e,e[0]+' · '+esc(e[6]))}　${esc(e[1])}　涉及 ${esc(e[2]||'—')}<br>
    <small>事后股数 ${esc(e[3]||'—')}　占该类股本 (%) ${esc(e[4]||'—')}</small></p>`;
}
function riskGroup(name,group,type,open) {
  const events=group.flatMap(a=>a.events);
  const same=new Set(events.map(e=>e.slice(0,3).join('|'))).size<events.length;
  const commentary=same?'<p class="warning">不同表格的事件日、原因及涉及股数有重叠，请先排查同一持股链。</p>':'';
  const paths=group.map(a=>{
    let follow='',delta='';
    if(type==='combo'){
      const match=v=>v.name===name && v.person===a.person && v.kind===a.kind;
      const next=data.risks[riskScope].follow.find(match)?.events.filter(e=>e[0]>a.events[0][0])||[];
      if(next.length)follow='<p><b>后续同主体披露，合约对应关系待核</b></p>'+next.map(trailItem).join('');
      const d=data.risks[riskScope].short.find(match);
      if(d)delta=`<p>披露好仓股数持平，${source(d.events[0],d.events[0][0]+' 参照')} 至 ${d.events[1][0]} 淡仓增加 <b>${n(d.delta)} 股</b>。</p>`;
    }
    if(type==='short')delta=`<p>参照至末份淡仓增加 <b>${n(a.delta)} 股</b>，好仓股数相同。</p>`;
    return `<div class="trail"><b>${esc(a.person)}</b>　${roleName[a.kind]}${a.bank?' · 投行样本':''}${delta}${a.events.map(trailItem).join('')}${follow}</div>`;
  }).join('');
  return `<details ${open?'open':''}><summary>${esc(name)}　<small>${group.length} 组 · ${events.length} 份${same?' · 有重叠':''}</small></summary>${commentary}${paths}</details>`;
}
function readingSamples(records,type){
  const byId=new Map();
  for(const a of records) for(const e of a.events)byId.set(new URL(e[5]).searchParams.get('fn'),e);
  const readings=[];
  function example(label,text,...ids){
    if(!ids.every(id=>byId.has(id)))return;
    const links=ids.map(id=>source(byId.get(id),byId.get(id)[0].slice(5)+' 原表')).join('　');
    readings.push(`<p><b>${label}　</b>${text}　${links}</p>`);
  }
  if(['combo','short'].includes(type)){
    example('龙湖集团 · 00960','吴亚军 11 月 16 日申报好仓仍为 3,061,018,581 股，淡仓由 4 亿增至 5 亿股。14015 没有指明具体是哪一种权利或责任，仍需核对结算条款。','IS20261116E00245');
    example('赤子城科技 · 09911','JZZT Limited 11 月 18 日好仓仍为 150,460,810 股，淡仓从 2,200 万增至 30,579,797 股。后续需查是否归还借股或发生交割。','CS20261118E00357');
    example('百奥赛图 · 02315','GIC 4 月 9 日的 14012 明示交付相关股份的责任，涉及 400 万股。核对交付条件与关联主体，不能把同一结构中的多份表相加。','CS20260409E00081');
  }
  if(type==='follow')example('爱康医疗 · 01789','李志疆 6 月 30 日的原表显示借股交还、合约到期或注销，好仓仍为 515,282,500 股。未见本次造成好仓股数减少。','DA20260703E00052');
  if(type==='threshold'){
    example('小米集团 · 01810','贝莱德 11 月 30 日事后好仓 1,072,855,406 股，12 月 2 日事前只有 1,068,954,697 股。中间相差 3,900,709 股，不能只加总披露买卖数量，也不能直接把差额认作场内卖出。','CS20261203E00018','CS20261205E00023');
  }
  return readings.join('');
}
function renderRisk(at=0){
  const type=el('riskType').value,q=el('riskQuery').value.trim().toLowerCase(),role=el('riskRole').value;
  const groups=new Map();
  let count=0;
  for(const a of data.risks[riskScope][type]){
    if(role==='noBank'?a.bank:role&&role!==a.kind)continue;
    if(!searchFields(a.name,[a.person,data.managers[a.person],...a.events.map(e=>e[1])],q))continue;
    if(!groups.has(a.name))groups.set(a.name,[]);
    groups.get(a.name).push(a);
    count+=a.events.length;
  }
  const period=data[riskScope];
  el('signature').innerHTML=readingSamples([...groups.values()].flat(),type);
  el('riskReading').textContent=`${period.start} 至 ${period.end}　·　${n(groups.size)} 只证券，${n(count)} 份${type==='short'?'端点':''}表格。${readings[type]}`;
  el('watchList').innerHTML=[...groups].slice(at,at+6).map(([name,group],i)=>riskGroup(name,group,type,i===0&&group.length<=8)).join('')||
    '<p style="padding:14px 0">当前条件下没有匹配记录。可切换到今年以来或其他事项。</p>';
  pagination('watchPages',at,groups.size,6,i=>{renderRisk(i);el('watch').scrollIntoView();},'只');
}
function riskOptions(){
  for(const option of el('riskType').options){
    if(!option.dataset.label)option.dataset.label=option.text;
    option.text=option.dataset.label+' · '+names(data.risks[riskScope][option.value])+' 只';
  }
  renderRisk();
}
chooseScope('riskScope',key=>{riskScope=key;riskOptions();});
for(const id of ['riskType','riskQuery','riskRole'])el(id).addEventListener('input',()=>renderRisk());
riskOptions();
