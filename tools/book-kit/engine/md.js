// 原稿(Markdown の小さな部分集合)→ HTML。外の部品は使わない。
// 対応: # 見出し / 段落 / - 1. 箇条書き / ```コード``` / | 表 | / ![図](src){w=80%} / > 引用
//       :::note 題 … ::: の囲み / --- 改ページ / **太字** `コード` [字](url) {漢字|かんじ}
(function () {
  const esc = s => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

  function inline(s) {
    const keep = [];
    s = s.replace(/`([^`]+)`/g, (_, c) => { keep.push('<code>' + esc(c) + '</code>'); return '\u0000' + (keep.length - 1) + '\u0000'; });
    s = esc(s);
    s = s.replace(/\{([^|{}]+)\|([^|{}]+)\}/g, '<ruby>$1<rt>$2</rt></ruby>');
    s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    s = s.replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2">$1</a>');
    s = s.replace(/\u0000(\d+)\u0000/g, (_, i) => keep[+i]);
    return s;
  }

  function parse(src, ctx) {
    ctx = ctx || {};
    const lines = src.replace(/\r/g, '').split('\n');
    const out = [];
    let i = 0;
    const isBlockStart = l => /^(#{1,4} |```|:::|\||!\[|> |---\s*$|\s*[-*] |\s*\d+\. )/.test(l);
    while (i < lines.length) {
      let l = lines[i];
      if (!l.trim()) { i++; continue; }
      let m;
      if ((m = l.match(/^(#{1,4}) (.*)$/))) {
        const lv = m[1].length;
        out.push(`<h${lv}>${inline(m[2].trim())}</h${lv}>`); i++; continue;
      }
      if (/^---\s*$/.test(l)) { out.push('<div class="pagebreak"></div>'); i++; continue; }
      if ((m = l.match(/^```(\w*)\s*(.*)$/))) {
        const lang = m[1], title = m[2]; const buf = []; i++;
        while (i < lines.length && !/^```/.test(lines[i])) buf.push(lines[i++]);
        i++;
        out.push(`<div class="code">${title ? `<div class="code-title">${esc(title)}</div>` : ''}<pre data-lang="${lang}"><code>${esc(buf.join('\n'))}</code></pre></div>`);
        continue;
      }
      if ((m = l.match(/^:::(\w+)\s*(.*)$/))) {
        const kind = m[1], title = m[2]; const buf = []; i++;
        while (i < lines.length && !/^:::\s*$/.test(lines[i])) buf.push(lines[i++]);
        i++;
        out.push(`<aside class="box ${kind}">${title ? `<div class="box-title">${inline(title)}</div>` : ''}${parse(buf.join('\n'), ctx)}</aside>`);
        continue;
      }
      if ((m = l.match(/^!\[([^\]]*)\]\(([^)]+)\)(?:\{([^}]*)\})?\s*$/))) {
        const attrs = {}; (m[3] || '').split(/\s+/).forEach(kv => { const [k, v] = kv.split('='); if (k) attrs[k] = v; });
        const src2 = (ctx.resolve ? ctx.resolve(m[2]) : m[2]);
        const style = attrs.w ? ` style="width:${attrs.w}"` : '';
        const cls = attrs.frame === '0' ? '' : ' class="framed"';
        out.push(`<figure${attrs.cls ? ` class="${attrs.cls}"` : ''}><img src="${src2}"${style}${cls}>${m[1] ? `<figcaption>${inline(m[1])}</figcaption>` : ''}</figure>`);
        i++; continue;
      }
      if (/^\|/.test(l)) {
        const rows = [];
        while (i < lines.length && /^\|/.test(lines[i])) rows.push(lines[i++]);
        const cells = r => r.replace(/^\||\|\s*$/g, '').split('|').map(c => c.trim());
        let cap = '';
        if (i < lines.length && (m = lines[i].match(/^表: (.*)$/))) { cap = m[1]; i++; }
        const head = cells(rows[0]);
        const body = rows.slice(/^\|[\s:|-]+\|?\s*$/.test(rows[1] || '') ? 2 : 1).map(cells);
        out.push(`<figure class="tbl">${cap ? `<figcaption>${inline(cap)}</figcaption>` : ''}<table><thead><tr>${head.map(c => `<th>${inline(c)}</th>`).join('')}</tr></thead><tbody>${body.map(r => `<tr>${r.map(c => `<td>${inline(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></figure>`);
        continue;
      }
      if (/^> /.test(l)) {
        const buf = [];
        while (i < lines.length && /^> ?/.test(lines[i]) && lines[i].trim()) buf.push(lines[i++].replace(/^> ?/, ''));
        out.push(`<blockquote>${buf.map(inline).join('<br>')}</blockquote>`);
        continue;
      }
      if ((m = l.match(/^\s*([-*]|\d+\.) /))) {
        const ordered = /\d/.test(m[1]); const items = [];
        while (i < lines.length && /^\s*([-*]|\d+\.) /.test(lines[i])) {
          let t = lines[i++].replace(/^\s*([-*]|\d+\.) /, '');
          while (i < lines.length && /^\s{2,}\S/.test(lines[i]) && !/^\s*([-*]|\d+\.) /.test(lines[i])) t += lines[i++].trim();
          items.push(t);
        }
        out.push(`<${ordered ? 'ol' : 'ul'}>${items.map(t => `<li>${inline(t)}</li>`).join('')}</${ordered ? 'ol' : 'ul'}>`);
        continue;
      }
      const buf = [];
      while (i < lines.length && lines[i].trim() && !isBlockStart(lines[i])) buf.push(lines[i++].trim());
      if (!buf.length) { buf.push(lines[i++]); }
      out.push(`<p>${inline(buf.join(''))}</p>`);
    }
    return out.join('\n');
  }

  window.BookMD = { parse, inline, esc };
})();
