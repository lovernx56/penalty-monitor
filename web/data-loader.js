/* ==================== 分片数据加载层 ====================
   GitHub Pages 静态部署用：数据按年度分片存放（web/data/cases-<year>.jsonl），
   manifest.json 提供索引。页面按需加载年份分片，避免一次性拉 20MB+。

   行为：
   - 启动加载 manifest + 当年 + 去年分片
   - 搜索涉及未加载年份时，自动补载对应分片
   - 服务端模式（本地 FastAPI）仍走 /api/* 接口，不走此层
   ================================================================= */

const SHARD = {
  manifest: null,
  loaded: new Set(),      // 已加载的年份
  cases: [],              // 已加载的案例
  byYear: new Map(),      // year -> [case]
  mode: 'unknown',        // 'shard' | 'api'

  async detect(){
    // 探测是否为分片部署（存在 manifest.json）
    try{
      const r = await fetch('data/manifest.json', {cache:'no-store'});
      if(r.ok){
        this.manifest = await r.json();
        this.mode = 'shard';
        return true;
      }
    }catch(e){ /* 忽略 */ }
    this.mode = 'api';
    return false;
  },

  async loadYear(y){
    if(this.loaded.has(String(y))) return;
    const info = this.manifest.years[String(y)];
    if(!info) return;
    const r = await fetch(info.file, {cache:'no-store'});
    if(!r.ok) throw new Error('分片加载失败: '+info.file);
    const txt = await r.text();
    const arr = [];
    for(const line of txt.split('\n')){
      const s = line.trim();
      if(!s) continue;
      try{ arr.push(JSON.parse(s)); }catch(e){ /* 跳过坏行 */ }
    }
    this.loaded.add(String(y));
    this.byYear.set(String(y), arr);
    this.cases = this.cases.concat(arr);
  },

  async loadYears(ys){
    for(const y of ys){
      if(y && !this.loaded.has(String(y))) await this.loadYear(y);
    }
  },

  async ensureLoaded(years){
    // 保证给定年份都已加载
    const need = (years||[]).filter(y=>y && !this.loaded.has(String(y)));
    if(need.length) await this.loadYears(need);
  },

  async loadInitial(){
    const cur = new Date().getFullYear();
    const ys = [cur, cur-1];
    // 若当年无分片，退回最新有数据的年份
    for(const y of ys){
      if(!this.manifest.years[String(y)]){
        const latest = this.manifest.facets.years[0];
        if(latest) ys[ys.indexOf(y)] = latest;
      }
    }
    await this.loadYears([...new Set(ys)]);
  },

  async loadAll(){
    await this.loadYears(this.manifest.facets.years);
  },

  get loadedYears(){ return [...this.loaded].sort().reverse(); }
};

/* ==================== 适配层：统一对上层提供 search/facets 等 ==================== */
async function apiSearch(params){
  if(SHARD.mode === 'shard'){
    // 分片模式下本地检索
    const p = params;
    const yf = p.get('year_from'), yt = p.get('year_to');
    const years = SHARD.manifest.facets.years;
    if(yf || yt){
      const lo = yf ? +yf : Math.min(...years);
      const hi = yt ? +yt : Math.max(...years);
      await SHARD.ensureLoaded(years.filter(y=>y>=lo && y<=hi));
    } else {
      // 无年份约束 = 检索全部历史，必须加载全部分片，
      // 否则只能搜到已加载的年份（与服务器端口径不符）
      await SHARD.loadAll();
    }
    let items = SHARD.cases;
    const kw = (p.get('q')||'').trim();
    if(kw){
      const ts = kw.split(/\s+/);
      const mode = p.get('match_mode')||'and';
      items = items.filter(r=>{
        const hay = [r.title,r.entity,r.people,r.doc_no,r.summary,
                     (r.keyword||[]).join(' '),r.source_label,r.content].map(v=>String(v||''));
        return mode==='or'
          ? ts.some(t=>hay.some(h=>h.includes(t)))
          : ts.every(t=>hay.some(h=>h.includes(t)));
      });
    }
    // 年份区间过滤：SHARD.cases 是所有已加载分片的合集，
    // 补载分片后必须按 year 再过滤一次，否则会混入区间外的年份。
    if(yf || yt){
      const lo = yf ? +yf : -Infinity;
      const hi = yt ? +yt : Infinity;
      items = items.filter(r=>{
        const y = +r.year || String(r.publish_date||'').slice(0,4);
        return y>=lo && y<=hi;
      });
    }
    const et=p.get('entity_type'); if(et) items=items.filter(r=>r.entity_type===et);
    const lv=p.get('level'); if(lv) items=items.filter(r=>r.level===lv);
    const ct=p.get('category'); if(ct) items=items.filter(r=>r.category===ct);
    const sc=p.get('scope'); if(sc && sc!=='all') items=items.filter(r=>r.entity_type==='期货公司'||r.entity_type==='证券公司');
    const src=p.get('source'); if(src) items=items.filter(r=>r.source_label===src);
    const ent=p.get('entity'); if(ent) items=items.filter(r=>String(r.entity||'').includes(ent));
    const ppl=p.get('people'); if(ppl) items=items.filter(r=>String(r.people||'').includes(ppl));
    const law=p.get('law'); if(law) items=items.filter(r=>(r.laws||[]).includes(law));
    const th=p.get('theme'); if(th) items=items.filter(r=>(r.keyword||[]).includes(th));
    const df=p.get('date_from'); if(df) items=items.filter(r=>r.publish_date>=df);
    const dt=p.get('date_to'); if(dt) items=items.filter(r=>r.publish_date<=dt);
    // 金额区间：SQL 语义下 NULL 与数值比较结果为 NULL（不成立），
    // 因此金额为空的记录在设置金额上下限时一律不参与。
    const amin=p.get('amount_min'); if(amin) items=items.filter(r=>r.amount!=null && r.amount>=+amin);
    const amax=p.get('amount_max'); if(amax) items=items.filter(r=>r.amount!=null && r.amount<=+amax);
    // 排序：对齐服务器端 SQL 语义
    //   date_desc  = publish_date DESC, id DESC
    //   date_asc   = publish_date ASC,  id ASC
    //   amount_*   = amount [ASC|DESC] NULLS LAST, publish_date DESC
    const byDateDesc=(a,b)=>String(b.publish_date||'').localeCompare(String(a.publish_date||''));
    const byDateAsc =(a,b)=>String(a.publish_date||'').localeCompare(String(b.publish_date||''));
    const byIdDesc=(a,b)=>(b.id||0)-(a.id||0);
    const byIdAsc =(a,b)=>(a.id||0)-(b.id||0);
    const byAmtDesc=(a,b)=>{
      const av=a.amount==null?-Infinity:a.amount, bv=b.amount==null?-Infinity:b.amount;
      if(av!==bv) return bv-av;
      return byDateDesc(a,b);
    };
    const byAmtAsc=(a,b)=>{
      const av=a.amount==null?Infinity:a.amount, bv=b.amount==null?Infinity:b.amount;
      if(av!==bv) return av-bv;
      return byDateDesc(a,b);
    };
    const sort=p.get('sort')||'date_desc';
    const cmp = {
      date_desc:(a,b)=>byDateDesc(a,b)||byIdDesc(a,b),
      date_asc:(a,b)=>byDateAsc(a,b)||byIdAsc(a,b),
      amount_desc:byAmtDesc,
      amount_asc:byAmtAsc,
    }[sort] || ((a,b)=>byDateDesc(a,b)||byIdDesc(a,b));
    items = items.slice().sort(cmp);
    // 分页
    const page = +(p.get('page')||1), size = +(p.get('size')||20);
    const start = (page-1)*size;
    const amt = items.reduce((s,r)=>s+(r.amount||0),0)/10000;
    return {
      total: items.length, page, size,
      pages: Math.ceil(items.length/size),
      items: items.slice(start, start+size),
      agg: {amount_wan: +amt.toFixed(2),
            entities: new Set(items.map(i=>i.entity).filter(Boolean)).size}
    };
  }
  const r = await fetch('/api/search?'+params);
  if(!r.ok) throw new Error(await r.text());
  return r.json();
}

async function apiFacets(scope){
  if(SHARD.mode==='shard') return SHARD.manifest.facets;
  const r = await fetch('/api/facets?scope='+(scope||'target'));
  return r.json();
}

async function apiBriefing(){
  if(SHARD.mode==='shard'){
    const m = SHARD.manifest;
    const briefs = m.briefs||[];
    const latest = briefs[0];
    let training = '';
    if(latest){
      const r = await fetch(latest.file, {cache:'no-store'});
      if(r.ok){ const j = await r.json(); training = j.training||''; }
    }
    // 今日新增：加载当年分片后本地筛
    const cur = new Date().getFullYear();
    await SHARD.ensureLoaded([cur]);
    const today = localDate();
    let cases = SHARD.byYear.get(String(cur))||[];
    let used = today;
    let dcases = cases.filter(r=>r.publish_date===today);
    if(!dcases.length){
      const dates=[...new Set(cases.map(r=>r.publish_date))].filter(Boolean).sort().reverse();
      if(dates.length){ used=dates[0]; dcases=cases.filter(r=>r.publish_date===used); }
    }
    const m2 = {
      day: used, new_cases: dcases.length,
      new_entities: new Set(dcases.map(r=>r.entity).filter(Boolean)).size,
      new_amount_wan: +(dcases.reduce((s,r)=>s+(r.amount||0),0)/10000).toFixed(2),
      by_level: groupCount(dcases,'level'),
      by_type: groupCount(dcases,'entity_type'),
      by_category: groupCount(dcases,'category'),
      by_source: groupCount(dcases,'source_label'),
    };
    // 近 7 天趋势：以 used_day 为基准向前推 6 天，与服务端 SQL 一致
    const from = shiftDate(used, -6);
    const cnt = {};
    for(const r of cases){
      if(r.publish_date && r.publish_date>=from) cnt[r.publish_date]=(cnt[r.publish_date]||0)+1;
    }
    const week = Object.keys(cnt).sort().map(k=>({publish_date:k, n:cnt[k]}));
    return {
      today, used_day: used, metrics: m2, cases: dcases,
      week,
      ytd: {n: m.overview.ytd, amount_wan: m.overview.ytd_amount},
      training, briefs
    };
  }
  const r = await fetch('/api/briefing');
  return r.json();
}

/* 本地日期（YYYY-MM-DD）——不能用 toISOString，那是 UTC，
   在北京时间凌晨 0-8 点会把日期算成前一天。 */
function localDate(d){
  const t = d || new Date();
  const p = n => String(n).padStart(2,'0');
  return `${t.getFullYear()}-${p(t.getMonth()+1)}-${p(t.getDate())}`;
}

/* 日期偏移：shiftDate('2026-12-01', -6) → '2026-11-25' */
function shiftDate(d, days){
  const [y,m,dd] = String(d).split('-').map(Number);
  const t = new Date(y, m-1, dd);
  t.setDate(t.getDate()+days);
  return localDate(t);
}

/* 分组计数：输出结构与服务端 SQL 完全一致（{字段名:值, n:计数}），
   避免静态模式与服务端简报指标对不上。 */
function groupCount(arr, key){
  const map = {};
  for(const r of arr){
    const k = r[key] || '未标注';
    map[k] = (map[k]||0)+1;
  }
  return Object.entries(map).map(([k,v])=>({[key]:k, n:v}))
    .sort((a,b)=>b.n-a.n);
}
