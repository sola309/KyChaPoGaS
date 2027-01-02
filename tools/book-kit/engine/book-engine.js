// book-kit: 本を組むエンジン。
// 画面のプレビュー(アプリの 📖 本 のタブ)と PDF の書き出し(render.py)が同じこのコードを通る(comp-kit と同じ作り方)。
// 流れ: book.json → 版面の寸法 → 章を Markdown から HTML に → 段組みで測る → ページ番号 → 目次 → 紙を並べる → 点検
(function () {
  const BK = (window.BookKit = { ready: false, error: null, report: null });
  const MM = 96 / 25.4; // 1mm が何 px か(CSS の決まり)
  const GAP = 40;       // 測るときの段のあいだ(mm)。となりのページが窓に入らない広さ
  const $ = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
  const esc = s => BookMD.esc(String(s == null ? '' : s));
  const r2 = v => Math.round(v * 100) / 100;

  const DEFAULTS = {
    title: '', subtitle: '', author: '', circle: '',
    trim_mm: [182, 257], bleed_mm: 3,
    binding: 'left',          // left = 左綴じ(横書き)。奇数ページが右に来る
    binding_type: 'saddle',   // saddle = 中綴じ(4 の倍数)/ perfect = 無線綴じ(偶数)
    first_page_no: 3,         // 表紙を 1 ページ目と数える印刷所が多い
    chapter_start: 'any',     // odd = 章は必ず奇数ページから(足りなければ白ページ)
    body: { size_q: 13, chars: 44, line_q: 23, lines: 37 },
    margins_mm: { top: 20, inner: 21 },
    min_dpi: 300,
    float_figures: true,      // 入りきらず次のページへ送られた図・表の前へ、後ろの段落を動かして空きを埋める
    max_gap_mm: 30,           // ページの下がこれより空いたら知らせる
    sections: [],
  };
  const BOX_LABEL = { note: 'NOTE', warn: 'CAUTION', tip: 'TIP', column: 'COLUMN' };
  let G = null;

  function geometry(cfg) {
    const b = cfg.body, [tw, th] = cfg.trim_mm;
    const tbw = b.chars * b.size_q * 0.25, tbh = b.lines * b.line_q * 0.25;
    const top = cfg.margins_mm.top, inner = cfg.margins_mm.inner;
    return { tw, th, bleed: cfg.bleed_mm, tbw, tbh, top, inner, outer: r2(tw - inner - tbw), bottom: r2(th - top - tbh), fs: b.size_q, lh: b.line_q };
  }

  function applyGeometry(g) {
    const st = document.documentElement.style;
    const set = (k, v) => st.setProperty(k, v);
    set('--trim-w', g.tw + 'mm'); set('--trim-h', g.th + 'mm'); set('--bleed', g.bleed + 'mm');
    set('--tbw', g.tbw + 'mm'); set('--tbh', g.tbh + 'mm');
    set('--m-top', g.top + 'mm'); set('--m-inner', g.inner + 'mm'); set('--m-outer', g.outer + 'mm'); set('--m-bottom', g.bottom + 'mm');
    set('--fs', g.fs + 'Q'); set('--lh', g.lh + 'Q'); set('--gap', GAP + 'mm');
    // @page の中では var() が効かないので字で差し込む。紙の大きさ = 仕上がり + 塗り足し
    const page = $('style');
    page.textContent = `@page { size: ${r2(g.tw + 2 * g.bleed)}mm ${r2(g.th + 2 * g.bleed)}mm; margin: 0; }`;
    document.head.append(page);
  }

  // ---- 章を作る ----
  function splitNotes(src) {
    const defs = {}, body = [];
    for (const l of src.replace(/\r/g, '').split('\n')) {
      const m = l.match(/^\[\^([^\]]+)\]:\s*(.*)$/);
      if (m) defs[m[1]] = m[2]; else body.push(l);
    }
    return { body: body.join('\n'), defs };
  }

  // 本文の [^id] を注の番号に替え、章の終わりに注を並べる。コードの中は触らない
  function applyNotes(flow, defs) {
    const order = [];
    const walker = document.createTreeWalker(flow, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) if (!walker.currentNode.parentElement.closest('pre, code')) nodes.push(walker.currentNode);
    for (const n of nodes) {
      const text = n.nodeValue;
      if (!/\[\^[^\]]+\]/.test(text)) continue;
      const frag = document.createDocumentFragment();
      const re = /\[\^([^\]]+)\]/g;
      let last = 0, m;
      while ((m = re.exec(text))) {
        frag.append(text.slice(last, m.index));
        let k = order.indexOf(m[1]);
        if (k < 0) { order.push(m[1]); k = order.length - 1; }
        const sup = $('sup', 'fn'); sup.textContent = '*' + (k + 1);
        frag.append(sup);
        last = m.index + m[0].length;
      }
      frag.append(text.slice(last));
      n.replaceWith(frag);
    }
    if (order.length) {
      flow.append($('div', 'notes', '<ol>' + order.map(id => `<li>${BookMD.inline(defs[id] || '')}</li>`).join('') + '</ol>'));
    }
    return order.filter(id => !(id in defs));
  }

  function decorate(flow, sec) {
    const ch = sec.ch, pre = ch.no ? ch.no + '.' : '';
    const h1 = flow.querySelector(':scope > h1');
    if (h1) {
      sec.title = h1.textContent;
      h1.className = 'chapter' + (ch.no ? '' : ' plain');
      h1.innerHTML = (ch.label ? `<span class="ch-label">${esc(ch.label)}</span>` : '') + (ch.no ? `<span class="ch-no">${ch.no}</span>` : '') + `<span class="ch-title">${h1.innerHTML}</span>`;
      const nx = h1.nextElementSibling;
      if (nx && nx.tagName === 'BLOCKQUOTE') nx.replaceWith($('p', 'lead', nx.innerHTML.replace(/<br>/g, '')));
    } else sec.title = sec.title || '';
    let s = 0, f = 0, t = 0, l = 0;
    flow.querySelectorAll(':scope > h2').forEach(h => {
      s++; h.dataset.title = h.textContent; h.dataset.no = ch.no ? pre + s : '';
      if (ch.no) h.insertAdjacentHTML('afterbegin', `<span class="no">${pre}${s}</span>`);
    });
    flow.querySelectorAll('figure:not(.tbl) > figcaption').forEach(c => c.insertAdjacentHTML('afterbegin', `<span class="no">図 ${pre}${++f}</span>`));
    flow.querySelectorAll('figure.tbl > figcaption').forEach(c => c.insertAdjacentHTML('afterbegin', `<span class="no">表 ${pre}${++t}</span>`));
    flow.querySelectorAll('.code-title').forEach(c => c.insertAdjacentHTML('afterbegin', `<span class="no">リスト ${pre}${++l}</span>`));
    // コードは 1 行ずつ箱にする(折り返した行を点検で数えるため)
    flow.querySelectorAll('.code pre code').forEach(c => { c.innerHTML = c.innerHTML.split('\n').map(x => `<span class="ln">${x}</span>`).join(''); });
    flow.querySelectorAll('.box').forEach(b => {
      const kind = [...b.classList].find(k => BOX_LABEL[k]);
      const title = b.querySelector(':scope > .box-title');
      if (title && kind) title.dataset.label = BOX_LABEL[kind];
    });
  }

  // SVG の図は中身をページに埋め込む(本文と同じフォントで組み、字を字のまま PDF に入れるため)。
  // id は図ごとに別の名前にする(矢印の形などが図どうしでぶつからないように)
  let svgSeq = 0;
  async function inlineSvg(flow, name, problems) {
    for (const im of [...flow.querySelectorAll('figure > img')]) {
      const src = im.getAttribute('src');
      if (!/\.svg(\?|$)/i.test(src)) continue;
      const res = await fetch(src, { cache: 'no-store' });
      const pre = 'f' + (++svgSeq) + '-';
      const text = res.ok ? (await res.text()).replace(/\bid="([^"]+)"/g, `id="${pre}$1"`).replace(/url\(#([^)]+)\)/g, `url(#${pre}$1)`).replace(/href="#([^"]+)"/g, `href="#${pre}$1"`) : '';
      const svg = text ? new DOMParser().parseFromString(text, 'image/svg+xml').documentElement : null;
      if (!svg || svg.nodeName !== 'svg') { problems.push({ level: 'error', where: name, what: '図が読めない', detail: src }); continue; }
      svg.removeAttribute('width'); svg.removeAttribute('height');
      svg.style.width = im.style.width || '100%';
      svg.dataset.src = src;
      im.replaceWith(document.importNode(svg, true));
    }
  }

  async function chapterFlow(sec, base, problems) {
    let text = BK.drafts ? BK.drafts[sec.src] : null;   // 画面だけ: アプリが渡した保存前の原稿(page.html)
    if (text == null) {
      const res = await fetch(base + sec.src, { cache: 'no-store' });
      if (!res.ok) throw new Error('原稿が読めません: ' + sec.src + ' (' + res.status + ')');
      text = await res.text();
    }
    const { body, defs } = splitNotes(text);
    const flow = $('div', 'flow measuring', BookMD.parse(body, { resolve: u => (/^(https?:|\/)/.test(u) ? u : base + u) }));
    await inlineSvg(flow, sec.src, problems);
    decorate(flow, sec);
    for (const id of applyNotes(flow, defs)) problems.push({ level: 'error', where: sec.src, what: '注の本文がない', detail: '[^' + id + ']' });
    return flow;
  }

  function tocHtml(secs) {
    const li = (cls, no, title, page) => `<li class="${cls}"><span class="t">${no ? `<span class="tno">${esc(no)}</span>` : ''}${esc(title)}</span><span class="dots"></span><span class="p">${page}</span></li>`;
    let html = '';
    for (const s of secs) {
      if (s.type !== 'chapter' || s.toc === false) continue;
      const known = s.start != null && s.m;
      html += li('l1', s.ch.no ? `${s.ch.label} ${s.ch.no}` : '', s.title, known ? s.start : '00');
      s.flow.querySelectorAll(':scope > h2').forEach((h, i) => { html += li('l2', h.dataset.no, h.dataset.title, known ? s.start + s.m.heads2[i].col : '00'); });
    }
    return html;
  }

  // ---- 測る ----
  // 段落の頭の字。ルビ・注の番号・コードの手前までを取る(PDF の中では字の並ぶ順が変わるため)
  const plain = el => {
    let t = '';
    const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    while (w.nextNode() && t.length < 40) {
      if (w.currentNode.parentElement.closest('ruby, sup.fn, code')) break;
      t += w.currentNode.nodeValue;
    }
    return t.replace(/\s+/g, '');
  };

  // ---- 図の送り込み ----
  // 図・表・囲み・題つきのコードは途中で切れないので、入りきらないと次のページの頭へ送られ、前のページの下が大きく空く。
  // そのときは後ろの段落(と、種類の違う図・表)を 1 つずつその前へ動かして、空きが減るなら採る。
  // 見出し・囲み・コードは越えない。改ページを書いた所の空きは、わざと空けたものなので触らない
  function floatFigures(flow, name) {
    const fr = flow.getBoundingClientRect();
    const pitch = (G.tbw + GAP) * MM, H = G.tbh * MM, limit = 3 * G.lh * 0.25 * MM;
    const colOf = r => Math.max(0, Math.floor((r.left - fr.left + 1) / pitch));
    const rectsIn = (el, c) => [...el.getClientRects()].filter(r => (r.width > 0 || r.height > 0) && colOf(r) === c);
    const isHead = el => /^H[2-4]$/.test(el.tagName);
    const kindOf = el => el.tagName === 'FIGURE' ? (el.classList.contains('tbl') ? 'tbl' : 'fig')
      : el.matches('aside.box') ? 'box' : el.matches('div.code') && el.querySelector('.code-title') ? 'code' : null;
    const holeGap = c => {      // c ページ目(0 始まり)の下の空き
      let bottom = 0;
      for (const el of flow.children) for (const q of rectsIn(el, c)) bottom = Math.max(bottom, q.bottom - fr.top);
      return H - bottom;
    };
    const deferred = f => {     // f がページの頭(上にあるのは見出しだけ)に送られているなら、そのページ
      const r = f.getClientRects()[0], c = r ? colOf(r) : 0;
      if (c === 0) return 0;
      for (const el of flow.children) {
        if (el === f) return c;
        if (!isHead(el) && rectsIn(el, c).length) return 0;
      }
      return 0;
    };
    const done = [];
    for (const f of [...flow.children].filter(kindOf)) {
      const c = deferred(f);
      if (!c) continue;
      let pv = f.previousElementSibling;
      while (pv && isHead(pv)) pv = pv.previousElementSibling;
      if (!pv || pv.classList.contains('pagebreak')) continue;
      const gap0 = holeGap(c - 1);
      if (gap0 <= limit) continue;
      const kind = kindOf(f), moved = [];
      let gap = gap0, cur = f.nextElementSibling;
      for (let i = 0; i < 8 && cur && gap > limit; i++) {
        const k = kindOf(cur);
        if (!(/^(P|UL|OL)$/.test(cur.tagName) || ((k === 'fig' || k === 'tbl') && k !== kind))) break;
        const next = cur.nextElementSibling, back = cur.nextSibling;
        flow.insertBefore(cur, f);
        const g = holeGap(c - 1);
        if (g < gap - 1) { gap = g; moved.push(cur); }
        else flow.insertBefore(cur, back);      // 空きが減らないなら元の所へ
        cur = next;
      }
      if (!moved.length) continue;
      const cap = f.querySelector('figcaption, .box-title, .code-title');
      done.push({ where: name, col: c - 1, block: cap ? cap.textContent.slice(0, 24) : kind, moved: moved.length, gap_before_mm: r2(gap0 / MM), gap_after_mm: r2(gap / MM) });
    }
    return done;
  }

  function measure(flow, name, cfg, problems) {
    const fr = flow.getBoundingClientRect();
    const pitch = (G.tbw + GAP) * MM, W = G.tbw * MM, H = G.tbh * MM;
    const colOf = r => Math.max(0, Math.floor((r.left - fr.left + 1) / pitch));
    const first = el => { const r = el.getClientRects()[0]; return r ? colOf(r) : 0; };
    let pages = 1;
    const bottoms = [];
    const flagged = [];
    const flag = (el, col, what, mm) => {
      if (flagged.some(x => x.contains(el))) return;
      flagged.push(el);
      const cls = (el.getAttribute('class') || '').split(' ')[0];
      problems.push({ level: mm > 1 ? 'error' : 'warn', where: name, col, what, detail: `${el.tagName.toLowerCase()}${cls ? '.' + cls : ''} が ${r2(mm)}mm「${el.textContent.trim().slice(0, 18)}」` });
    };
    for (const el of flow.querySelectorAll('*')) {
      if (el.ownerSVGElement) continue;   // SVG の中身は図の枠で切られるので、枠(svg)だけ見る
      for (const r of el.getClientRects()) {
        if (r.width <= 0 && r.height <= 0) continue;
        const c = colOf(r);
        if (c + 1 > pages) pages = c + 1;
        bottoms[c] = Math.max(bottoms[c] || 0, r.bottom - fr.top);
        if (el.classList.contains('ch-no')) continue;   // 章番号はわざと版面から少し出す
        const left = fr.left + c * pitch;
        const over = Math.max(r.right - (left + W), left - r.left) / MM;
        if (over > 0.2) flag(el, c, '版面の左右にはみ出し', over);
        const under = (r.bottom - (fr.top + H)) / MM;
        if (under > 0.2) flag(el, c, '版面の下にはみ出し', under);
      }
    }
    // ページの下の大きな空き。改ページを書いた所と、章の最後のページは数えない
    const breaks = new Set([...flow.querySelectorAll(':scope > .pagebreak')].map(first));
    for (let c = 0; c < pages - 1; c++) {
      const gap = (H - (bottoms[c] || 0)) / MM;
      if (gap <= cfg.max_gap_mm || breaks.has(c)) continue;
      // 次のページへ送られた物と、あとどれだけ詰めれば入るかを添える
      const nx = [...flow.children].find(el => !/^H[2-4]$/.test(el.tagName) && el.getClientRects().length && first(el) === c + 1);
      const cap = nx && nx.querySelector('figcaption, .box-title, .code-title');
      const need = nx ? (nx.getBoundingClientRect().height + parseFloat(getComputedStyle(nx).marginTop)) / MM : 0;
      problems.push({ level: 'warn', where: name, col: c, what: 'ページの下が空いている', detail: `${r2(gap)}mm` + (nx ? `。次のページへ送られた「${(cap ? cap.textContent : nx.textContent).trim().slice(0, 16)}」は約 ${r2(need)}mm(あと約 ${r2(need - gap)}mm 詰めれば入る)` : '') });
    }
    const gaps = Array.from({ length: pages }, (_, c) => r2((H - (bottoms[c] || 0)) / MM));
    const heads2 = [...flow.querySelectorAll(':scope > h2')].map(h => ({ title: h.dataset.title, no: h.dataset.no, col: first(h) }));
    // 各ページで最初・最後に始まる段落の頭の字。PDF にした後の字と照らして、画面と刷りのページ送りが同じか確かめる
    const heads = {}, tails = {};
    for (const p of flow.querySelectorAll(':scope > p, :scope > ul > li, :scope > ol > li')) {
      const t = plain(p).slice(0, 14);
      if (t.length < 6) continue;
      const c = first(p);
      if (!(c in heads)) heads[c] = t;
      tails[c] = t;
    }
    const images = [...flow.querySelectorAll('img')].map(im => {
      const r = im.getBoundingClientRect(), wmm = r.width / MM, src = im.getAttribute('src');
      const vector = /\.svg(\?|$)/i.test(src);
      const dpi = vector || !wmm ? null : Math.round(im.naturalWidth / (wmm / 25.4));
      if (!im.naturalWidth) problems.push({ level: 'error', where: name, col: colOf(r), what: '図が読めない', detail: src });
      else if (!vector && dpi < cfg.min_dpi) problems.push({ level: 'warn', where: name, col: colOf(r), what: '図の解像度が足りない', detail: `${src} は刷り幅 ${r2(wmm)}mm で ${dpi}dpi(目安 ${cfg.min_dpi}dpi 以上)` });
      return { src, col: colOf(r), w_mm: r2(wmm), px: vector ? null : [im.naturalWidth, im.naturalHeight], dpi };
    });
    let wraps = 0;
    flow.querySelectorAll('.code .ln').forEach(ln => {
      const lh = parseFloat(getComputedStyle(ln).lineHeight) || 16;
      if (ln.getBoundingClientRect().height > lh * 1.5) wraps++;
    });
    if (wraps) problems.push({ level: 'warn', where: name, what: 'コードの行が折り返している', detail: wraps + ' 行' });
    return { pages, heads2, heads, tails, images, gaps };
  }

  // ---- ページ番号 ----
  function paginate(cfg, secs) {
    let no = cfg.first_page_no;
    const pages = [];
    const push = (kind, sec, k) => pages.push({ no: no++, kind, sec, k });
    for (const s of secs) {
      if (s.flow) {
        if (s.type === 'chapter' && cfg.chapter_start === 'odd' && no % 2 === 0) push('blank', null, 0);
        s.start = no;
        for (let k = 0; k < s.m.pages; k++) push(s.type, s, k);
      } else { s.start = no; push(s.type, s, 0); }
    }
    return pages;
  }

  // ---- 決まった形のページ ----
  function titlePage(cfg) {
    const t = cfg.title_page || {};
    return $('div', 'title-page',
      '<div class="rule"></div><div class="name">' +
      (t.expand || []).map(l => `<p class="expand">${BookMD.inline(l[0])}${l[1] ? `<span class="ja">${esc(l[1])}</span>` : ''}</p>`).join('') +
      `<h1>${esc(t.logo || cfg.title)}</h1>` + (t.yomi ? `<p class="yomi">${esc(t.yomi)}</p>` : '') +
      (cfg.subtitle ? `<p class="sub">${esc(cfg.subtitle)}</p>` : '') + (t.note ? `<p class="note">${esc(t.note)}</p>` : '') + '</div>' +
      `<div class="who">${cfg.author ? `<b>${esc(cfg.author)}</b>` : ''}${esc(cfg.circle || '')}</div>` +
      `<div class="band"></div><div class="band-text">${esc(t.band || '')}</div>`);
  }

  function colophon(cfg) {
    const c = cfg.colophon || {};
    return $('div', 'colophon',
      `<h1>${esc(cfg.title)}</h1>` + (cfg.subtitle ? `<p class="sub">${esc(cfg.subtitle)}</p>` : '') +
      '<dl>' + (c.rows || []).map(([k, v]) => `<dt>${esc(k)}</dt><dd>${BookMD.inline(String(v))}</dd>`).join('') + '</dl>' +
      (c.fine ? `<p class="fine">${BookMD.inline(String(c.fine))}</p>` : ''));
  }

  // ---- 紙を並べる ----
  function buildSheets(cfg, pages, root) {
    const out = [];
    for (const p of pages) {
      const odd = p.no % 2 === 1;
      const gutterLeft = (cfg.binding === 'left') === odd;
      const sheet = $('div', 'sheet ' + (gutterLeft ? 'gutter-left' : 'gutter-right'));
      sheet.dataset.page = p.no; sheet.dataset.kind = p.kind;
      const trim = $('div', 'trim'); sheet.append(trim);
      const info = { no: p.no, kind: p.kind, side: gutterLeft === (cfg.binding === 'left') ? 'right' : 'left' };
      let shown = false;
      if (p.sec && p.sec.flow) {
        const s = p.sec, win = $('div', 'win');
        // 0 ページ目は測った本体、後ろのページはその写し。段を 1 つずつ左へずらして窓からのぞく
        const flow = p.k === 0 ? s.flow : s.flow.cloneNode(true);
        flow.classList.remove('measuring');
        flow.style.transform = p.k ? `translateX(calc(-${p.k} * (var(--tbw) + var(--gap))))` : '';
        win.append(flow); trim.append(win);
        shown = true;
        info.head = s.m.heads[p.k] || null; info.tail = s.m.tails[p.k] || null; info.gap_mm = s.m.gaps[p.k];
        if (p.kind === 'chapter') {
          info.chapter = s.title;
          if (p.k > 0) {
            const here = s.m.heads2.filter(h => h.col === p.k)[0] || s.m.heads2.filter(h => h.col < p.k).pop();
            const chName = (s.ch.no ? `${s.ch.label} ${s.ch.no}  ` : '') + s.title;
            const text = odd && here ? (here.no ? here.no + '  ' : '') + here.title : chName;
            trim.append($('div', 'hashira', esc(text)));
            info.hashira = text;
          }
          if (s.ch.no) {
            const tab = $('div', 'tsume', String(s.ch.no));
            tab.style.top = 24 + ((s.ch.no - 1) % 13) * 16 + 'mm';
            trim.append(tab);
          }
        }
      } else if (p.kind === 'title') trim.append(titlePage(cfg));
      else if (p.kind === 'colophon') { const win = $('div', 'win'); win.append(colophon(cfg)); trim.append(win); }
      const n = $('div', 'nombre' + (shown ? '' : ' hidden'), String(p.no));
      trim.append(n);
      root.append(sheet);
      out.push(info);
    }
    return out;
  }

  async function assetsReady(problems) {
    const want = ['400 16px "BK Mincho"', '700 16px "BK Mincho"', '400 16px "BK Gothic"', '500 16px "BK Gothic"', '700 16px "BK Gothic"', '900 16px "BK Gothic"', '300 16px "BK Display"', '400 16px "BK Display"', '500 16px "BK Display"', '600 16px "BK Display"', '700 16px "BK Display"', '400 16px "BK Mono"', '700 16px "BK Mono"'];
    await Promise.allSettled(want.map(f => document.fonts.load(f, 'あA1')));
    await document.fonts.ready;
    await Promise.all([...document.images].map(im => (im.complete ? null : new Promise(r => { im.onload = im.onerror = r; }))));
    const fonts = [...document.fonts].map(f => ({ family: f.family.replace(/"/g, ''), weight: f.weight, status: f.status }));
    for (const f of fonts) if (f.status === 'error') problems.push({ level: 'error', where: 'font', what: 'フォントが読めない', detail: `${f.family} ${f.weight}` });
    return fonts;
  }

  // ---- 画面だけの物(刷りには関わらない)----
  // 見開きで並べる。見開きは(偶数, 奇数)の組。左右は CSS が綴じ方(gutter-left / gutter-right)で決める
  function spreadView(root) {
    const groups = new Map();
    for (const sheet of [...root.children]) {
      const k = Math.floor(sheet.dataset.page / 2);
      if (!groups.has(k)) { const sp = $('div', 'spread'); groups.set(k, sp); root.append(sp); }
      groups.get(k).append(sheet);
    }
  }

  // そのページへ動く(目次・点検の行から)
  BK.goto = function (no, smooth) {
    const el = document.querySelector(`.sheet[data-page="${Number(no)}"]`);
    if (!el) return false;
    const r = el.getBoundingClientRect();
    const top = (el.closest('.spread') || el).getBoundingClientRect().top + window.scrollY - 4 * MM;
    // 窓が紙より狭いとき(見開きの 100% など)は、横もその紙へ寄せる
    const off = r.left < 0 || r.right > window.innerWidth;
    const left = off ? Math.max(0, r.left + window.scrollX - 4 * MM) : window.scrollX;
    window.scrollTo({ top: Math.max(0, top), left, behavior: smooth ? 'smooth' : 'auto' });
    return true;
  };

  // いま見ているページ(画面にいちばん広く映っている紙)
  BK.current = function () {
    let best = null, area = 0;
    for (const el of document.querySelectorAll('.sheet')) {
      const r = el.getBoundingClientRect();
      const h = Math.min(r.bottom, window.innerHeight) - Math.max(r.top, 0);
      const w = Math.min(r.right, window.innerWidth) - Math.max(r.left, 0);
      const a = Math.max(0, h) * Math.max(0, w);
      if (a > area) { area = a; best = Number(el.dataset.page); }
    }
    return best;
  };

  // アプリのタブ(iframe の親)へ知らせる。同じ出どころにだけ送る
  function tell(msg) {
    if (window.parent !== window) window.parent.postMessage(Object.assign({ source: 'bookkit' }, msg), location.origin);
  }
  let ticking = false, lastPage = null;
  window.addEventListener('scroll', () => {
    if (ticking || !BK.ready) return;
    ticking = true;
    requestAnimationFrame(() => {
      ticking = false;
      const p = BK.current();
      if (p !== lastPage) { lastPage = p; tell({ type: 'page', page: p }); }
    });
  }, { passive: true });

  BK.build = async function (bookUrl) {
    try {
      const raw = await (await fetch(bookUrl, { cache: 'no-store' })).json();
      const cfg = Object.assign({}, DEFAULTS, raw, { body: Object.assign({}, DEFAULTS.body, raw.body), margins_mm: Object.assign({}, DEFAULTS.margins_mm, raw.margins_mm) });
      const base = bookUrl.replace(/[^/]*$/, '');
      const problems = [];
      G = geometry(cfg); applyGeometry(G);
      if (G.outer < 10) problems.push({ level: 'error', where: 'book.yaml', what: '小口の余白が足りない', detail: G.outer + 'mm(字数か字の大きさを減らす)' });
      if (G.bottom < 12) problems.push({ level: 'error', where: 'book.yaml', what: '地の余白が足りない', detail: G.bottom + 'mm(行数か行送りを減らす)' });
      const root = document.getElementById('book'); root.innerHTML = '';
      if (new URLSearchParams(location.search).get('guides')) document.body.classList.add('guides');

      // 1. 章を HTML にして、測るための場所に置く
      const stage = $('div', 'stage'); document.body.append(stage);
      const secs = []; let chNo = 0;
      for (const sec of cfg.sections) {
        const s = Object.assign({}, sec);
        if (s.type === 'chapter') {
          const numbered = s.number !== false;
          if (numbered) chNo++;
          s.ch = { no: numbered ? chNo : null, label: s.label != null ? s.label : (numbered ? 'Chapter' : '') };
          s.flow = await chapterFlow(s, base, problems);
          stage.append(s.flow);
        }
        secs.push(s);
      }
      const toc = secs.find(s => s.type === 'toc');
      if (toc) {
        toc.flow = $('div', 'flow measuring', `<h1 class="chapter plain"><span class="ch-label">Contents</span><span class="ch-title">${esc(toc.title || '目次')}</span></h1><ul class="toc-list">${tocHtml(secs)}</ul>`);
        stage.append(toc.flow);
      }
      const fonts = await assetsReady(problems);
      const floats = [];
      if (cfg.float_figures) for (const s of secs) if (s.type === 'chapter') floats.push(...floatFigures(s.flow, s.src));

      // 2. 測る → 3. ページ番号 → 4. 目次に本当のページを入れて測り直す(目次のページ数が変わったらもう 1 回)
      for (const s of secs) if (s.flow) s.m = measure(s.flow, s.src || s.type, cfg, s === toc ? [] : problems);
      let pages = paginate(cfg, secs);
      let tocProblems = [];
      for (let i = 0; toc && i < 3; i++) {
        toc.flow.querySelector('.toc-list').innerHTML = tocHtml(secs);
        const before = toc.m.pages;
        tocProblems = [];
        toc.m = measure(toc.flow, 'toc', cfg, tocProblems);
        pages = paginate(cfg, secs);
        if (toc.m.pages === before && i) break;
      }
      problems.push(...tocProblems);

      // 5. 紙を並べる
      const sheets = buildSheets(cfg, pages, root);
      stage.remove();
      // 見開きは画面だけ。PDF の道(render.py)は view を付けないので、刷りの並びは変わらない
      if (new URLSearchParams(location.search).get('view') === 'spread') spreadView(root);

      // 6. 点検の報告
      const unit = cfg.binding_type === 'saddle' ? 4 : 2;
      if (sheets.length % unit) problems.push({ level: 'warn', where: 'book', what: `本文のページ数が ${unit} の倍数でない`, detail: `${sheets.length} ページ(あと ${unit - (sheets.length % unit)} ページ足すか減らす)` });
      for (const pr of [...problems, ...floats]) if (pr.col != null) { const s = secs.find(x => (x.src || x.type) === pr.where); if (s && s.start != null) pr.page = s.start + pr.col; }
      BK.report = {
        title: cfg.title, binding: cfg.binding, binding_type: cfg.binding_type, first_page_no: cfg.first_page_no,
        geometry: G, page_mm: [r2(G.tw + 2 * G.bleed), r2(G.th + 2 * G.bleed)],
        total_pages: sheets.length, pages: sheets,
        chapters: secs.filter(s => s.flow).map(s => ({ type: s.type, src: s.src || null, title: s.title || null, no: s.ch ? s.ch.no : null, start: s.start, pages: s.m.pages, sections: s.m.heads2.map(h => ({ no: h.no, title: h.title, page: s.start + h.col })), images: s.m.images.map(im => Object.assign({}, im, { page: s.start + im.col })) })),
        fonts, floats, drafts: Object.keys(BK.drafts || {}),
        supports: { text_spacing_trim: CSS.supports('text-spacing-trim', 'normal'), text_autospace: CSS.supports('text-autospace', 'normal'), line_break_strict: CSS.supports('line-break', 'strict') },
        problems,
      };
      BK.ready = true;
      tell({ type: 'ready', report: BK.report });
    } catch (e) {
      console.error(e);
      BK.error = String(e && e.stack ? e.stack : e);
      tell({ type: 'error', error: BK.error });
    }
  };
})();
