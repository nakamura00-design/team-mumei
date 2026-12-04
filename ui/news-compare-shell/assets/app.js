// ニュース比べ読み：画面の「側」。
// ページ内の <script type="application/json" id="news-data"> の JSON を読んで画面を組み立てる。
// JS から渡す場合は NewsCompare.render(data) を呼ぶ。データの形は README.md を参照。
(function () {
  "use strict";

  const COLORS = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00"];
  const WEEK = "日月火水木金土";
  const PRESETS = [7, 30, 90];

  const $ = (id) => document.getElementById(id);
  const result = () => $("result");

  // 外部データはすべてエスケープしてから HTML に入れる
  function esc(v) {
    return String(v == null ? "" : v)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function safeColor(c, fallback) {
    return typeof c === "string" && /^#[0-9a-fA-F]{3,8}$/.test(c) ? c : fallback;
  }
  function safeUrl(u) {
    return typeof u === "string" && /^https?:\/\//i.test(u) ? u : null;
  }

  // ---- 日付 ----
  function toDate(s) {
    if (!s) return null;
    const d = new Date(s);
    return isNaN(d) ? null : d;
  }
  function dayStart(s) { return toDate(/T/.test(s || "") ? s : s + "T00:00:00+09:00"); }
  function dayEnd(s) { return toDate(/T/.test(s || "") ? s : s + "T23:59:59+09:00"); }
  // 表示は日本時間で
  function jst(d) { return new Date(d.getTime() + (9 * 60 + d.getTimezoneOffset()) * 60000); }
  function fmtDate(d) { if (!d) return ""; const j = jst(d); return `${j.getMonth() + 1}/${j.getDate()}(${WEEK[j.getDay()]})`; }
  function fmtShort(d) { if (!d) return ""; const j = jst(d); return `${j.getMonth() + 1}/${j.getDate()}`; }
  function fmtTime(d) { const j = jst(d); return `${j.getHours()}:${String(j.getMinutes()).padStart(2, "0")}`; }
  function fmtDateTime(d, now) {
    if (!d) return "";
    if (now) {
      const h = Math.floor((now - d) / 3600000);
      if (h >= 0 && h < 24) return h === 0 ? "1時間以内" : `${h}時間前`;
    }
    return `${fmtDate(d)} ${fmtTime(d)}`;
  }
  function isoDay(d) { const j = jst(d); return `${j.getFullYear()}-${String(j.getMonth() + 1).padStart(2, "0")}-${String(j.getDate()).padStart(2, "0")}`; }

  // ---- 状態 ----
  const ui = { sel: [], open: new Set(), data: null, srcOpen: false };

  function chip(o, on = true) {
    const extra = on ? "" : ` aria-label="${esc(o.name)}（触れていない）"`;
    return `<span class="oc ${on ? "on" : "off"}" style="--c:${o.color}"${extra}><span class="dot"></span>${esc(o.name)}</span>`;
  }

  // データを画面用に整える（不足や null に耐える）
  function normalize(raw, maxOutlets) {
    const d = raw && typeof raw === "object" ? raw : {};
    let outlets = Array.isArray(d.outlets) ? d.outlets.filter((o) => o && o.id != null) : [];
    const found = outlets.length;
    if (maxOutlets) outlets = outlets.slice(0, maxOutlets);
    outlets = outlets.map((o, i) => ({
      id: String(o.id),
      name: o.name || `社${i + 1}`,
      color: safeColor(o.color, COLORS[i % COLORS.length]),
      focus: o.focus || "",
      summary: o.summary || "",
      articles: (Array.isArray(o.articles) ? o.articles : []).filter(Boolean).map((a) => ({
        number: a.number,
        title: a.title || null,
        date: toDate(a.publishedAt),
        sourceName: a.sourceName || null,
        url: safeUrl(a.sourceUrl),
      })),
    }));
    const ids = new Set(outlets.map((o) => o.id));
    const byNumber = {};
    outlets.forEach((o) => o.articles.forEach((a) => { if (a.number != null) byNumber[a.number] = a; }));
    const topics = (Array.isArray(d.topics) ? d.topics : [])
      .filter((t) => t && t.label)
      .map((t) => {
        const notes = {};
        Object.entries(t.notes || {}).forEach(([k, v]) => {
          if (!ids.has(k) || !v) return;
          notes[k] = { text: v.text || "", evidence: Array.isArray(v.evidence) ? v.evidence : [] };
        });
        return { label: t.label, notes };
      })
      .filter((t) => Object.keys(t.notes).length > 0);
    const allDates = outlets.flatMap((o) => o.articles.map((a) => a.date)).filter(Boolean).sort((a, b) => a - b);
    const period = d.period || {};
    let from = dayStart(period.from);
    let to = dayEnd(period.to);
    if (!from && allDates.length) from = allDates[0];
    if (!to && allDates.length) to = allDates[allDates.length - 1];
    return {
      query: d.query || "",
      periodRaw: period,
      from, to,
      fetchedAt: toDate(d.fetchedAt),
      event: d.event || {},
      oneLine: d.oneLine || "",
      coreFacts: Array.isArray(d.coreFacts) ? d.coreFacts.filter(Boolean) : [],
      topicSummary: d.topicSummary || "",
      outlets, topics, byNumber, allDates, found,
    };
  }

  function evidenceText(note, m) {
    const nums = note.evidence.filter((n) => n != null);
    if (!nums.length) return "";
    const first = m.byNumber[nums[0]];
    const date = first && first.date ? fmtDate(first.date) + " " : "";
    return `${date}${nums.map((n) => `[${esc(n)}]`).join("")}`;
  }

  // ---- 各部分 ----
  function hero(m) {
    const articles = m.outlets.reduce((s, o) => s + o.articles.length, 0);
    const inRange = m.allDates;
    const meta = [];
    if (m.from && m.to) meta.push(`<span>指定 <b>${fmtDate(m.from)}〜${fmtDate(m.to)}</b></span>`);
    meta.push(`<span>見つかった記事 <b>${inRange.length ? `${fmtDate(inRange[0])}〜${fmtDate(inRange[inRange.length - 1])}` : "日付なし"}</b></span>`);
    if (m.fetchedAt) meta.push(`<span>${fmtDate(m.fetchedAt)} ${fmtTime(m.fetchedAt)} 時点</span>`);
    meta.push(`<span>${m.outlets.length}社・記事${articles}本</span>`);
    return `<section class="pn hero" aria-labelledby="headline">
      <div class="meta">${meta.join("")}</div>
      <h2 class="headline" id="headline">${esc(m.event.title || m.query || "（見出しなし）")}</h2>
      ${m.oneLine ? `<p class="oneline">${esc(m.oneLine)}</p>` : ""}
      ${m.coreFacts.length ? `<div class="facts"><b>共通の事実</b>${m.coreFacts.map(esc).join(" ／ ")}</div>` : ""}
    </section>`;
  }

  function topicTable(m) {
    const total = m.outlets.length;
    const count = (t) => Object.keys(t.notes).length;
    const table = `<div class="ot"><table>
      <thead><tr><th scope="col">論点</th>${m.outlets.map((o) => `<th scope="col" style="--c:${o.color}"><span class="dot" style="--c:${o.color}"></span>${esc(o.name)}</th>`).join("")}</tr></thead>
      <tbody>${m.topics.map((t) => `<tr><th scope="row">${esc(t.label)}<br><span class="badge">${total}社中 ${count(t)}社</span></th>${m.outlets.map((o) => {
        const n = t.notes[o.id];
        return n
          ? `<td>${esc(n.text)}<span class="dt">${evidenceText(n, m)}</span></td>`
          : `<td class="none" aria-label="${esc(o.name)}：記載なし">—<br>記載なし</td>`;
      }).join("")}</tr>`).join("")}</tbody>
    </table></div>`;
    const cards = `<div class="ot-cards">${m.topics.map((t) => `<div class="ot-card"><h3>${esc(t.label)}<span class="badge">${total}社中 ${count(t)}社</span></h3><ul>${m.outlets.map((o) => {
      const n = t.notes[o.id];
      return n
        ? `<li><span>${chip(o)}</span><span>${esc(n.text)}<span class="dt">${evidenceText(n, m)}</span></span></li>`
        : `<li class="none"><span>${chip(o, false)}</span><span>記載なし</span></li>`;
    }).join("")}</ul></div>`).join("")}</div>`;
    return table + cards;
  }

  function topicsSection(m) {
    if (!m.topics.length) return "";
    return `<section aria-labelledby="h-topics">
      <div class="sec-h"><h2 id="h-topics">どの社が、どの論点を取り上げた？</h2></div>
      ${m.topicSummary ? `<p class="topic-summary">${esc(m.topicSummary)}</p>` : ""}
      ${topicTable(m)}
    </section>`;
  }

  function strip(o, m) {
    if (!m.from || !m.to || m.to <= m.from) return "";
    const span = m.to - m.from;
    const dots = o.articles.filter((a) => a.date && a.date >= m.from && a.date <= m.to)
      .map((a) => `<span style="left:${(((a.date - m.from) / span) * 100).toFixed(1)}%" title="${esc(fmtDate(a.date))}"></span>`).join("");
    return `<div class="strip" style="--c:${o.color}" aria-hidden="true">${dots}</div>
      <div class="strip-axis" aria-hidden="true"><span>${fmtShort(m.from)}</span><span>${fmtShort(m.to)}</span></div>`;
  }
  function range(o) {
    const ds = o.articles.map((a) => a.date).filter(Boolean).sort((a, b) => a - b);
    if (!ds.length) return `<div class="range">記事${o.articles.length}本（日付なし）</div>`;
    return `<div class="range">最初 ${fmtDate(ds[0])} ／ 最新 ${fmtDate(ds[ds.length - 1])}・${o.articles.length}本</div>`;
  }

  function cardsSection(m) {
    return `<section aria-labelledby="h-cards">
      <div class="sec-h"><h2 id="h-cards">各社の焦点</h2><span class="muted">2つ選ぶと比べられます</span></div>
      <div class="cards">${m.outlets.map((o) => {
        const sel = ui.sel.includes(o.id);
        const open = ui.open.has(o.id);
        return `<article class="card${sel ? " sel" : ""}" style="--c:${o.color}">
          <div>${chip(o)}</div>
          <div class="focus-label">${esc(o.name)}の焦点</div>
          <h3 class="focus">${esc(o.focus || "—")}</h3>
          <p class="summary${open ? "" : " clamp"}" id="sum-${esc(o.id)}">${esc(o.summary)}</p>
          ${strip(o, m)}${range(o)}
          <div class="card-foot">
            <button type="button" class="link-btn" data-more="${esc(o.id)}" aria-expanded="${open}" aria-controls="sum-${esc(o.id)}">${open ? "閉じる" : "続き"}</button>
            <label class="pick"><input type="checkbox" data-pick="${esc(o.id)}"${sel ? " checked" : ""}>比べる</label>
          </div>
        </article>`;
      }).join("")}</div>
      ${comparePanel(m)}
    </section>`;
  }

  function comparePanel(m) {
    if (ui.sel.length !== 2) return "";
    const [a, b] = ui.sel.map((id) => m.outlets.find((o) => o.id === id));
    if (!a || !b) return "";
    const both = m.topics.filter((t) => t.notes[a.id] && t.notes[b.id]).map((t) => t.label);
    const onlyA = m.topics.filter((t) => t.notes[a.id] && !t.notes[b.id]).map((t) => t.label);
    const onlyB = m.topics.filter((t) => !t.notes[a.id] && t.notes[b.id]).map((t) => t.label);
    const list = (items) => items.length ? `<ul>${items.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : `<span class="muted">なし</span>`;
    const col = (o) => `<div class="compare-col" style="--c:${o.color}">${chip(o)}<div class="focus">${esc(o.focus || "—")}</div><div>${esc(o.summary)}</div>${range(o)}</div>`;
    return `<div class="pn compare" role="region" aria-label="2社の比較">
      <div class="compare-h"><span>2社を比べる</span><button type="button" class="link-btn" data-close-compare>閉じる ×</button></div>
      <div class="compare-body">${col(a)}${col(b)}</div>
      <div class="compare-topics">
        <div><h3>両方が取り上げた論点</h3>${list(both)}</div>
        <div><h3>${esc(a.name)}だけ</h3>${list(onlyA)}</div>
        <div><h3>${esc(b.name)}だけ</h3>${list(onlyB)}</div>
      </div>
    </div>`;
  }

  function sourcesSection(m) {
    const total = m.outlets.reduce((s, o) => s + o.articles.length, 0);
    if (!total) return "";
    return `<details class="pn sources"${ui.srcOpen ? " open" : ""}><summary>出典（${total}本）</summary><ul>${m.outlets.map((o) => o.articles.map((a) => {
      const title = esc(a.title || "（無題）");
      const t = a.url ? `<a href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">${title}</a>` : title;
      const src = a.sourceName ? `<span class="muted">${esc(a.sourceName)}</span>` : "";
      const date = a.date ? `<span class="muted">${fmtDateTime(a.date, m.fetchedAt)}</span>` : "";
      return `<li><span>${chip(o)}</span><span>${a.number != null ? `[${esc(a.number)}] ` : ""}${t} ${src} ${date}</span></li>`;
    }).join("")).join("")}</ul></details>`;
  }

  // ---- 描画 ----
  function draw() {
    const raw = ui.data;
    const maxOutlets = parseInt($("nc-outlets") && $("nc-outlets").value, 10) || 0;
    const m = normalize(raw, maxOutlets);
    ui.sel = ui.sel.filter((id) => m.outlets.some((o) => o.id === id));
    if (!m.outlets.length) { showEmptyResult(); return; }
    const short = maxOutlets && m.found < maxOutlets
      ? `<p class="muted" role="status">${m.found}社分しか見つかりませんでした。見つかった分だけ表示しています。</p>` : "";
    result().innerHTML = hero(m) + short + topicsSection(m) + cardsSection(m) + sourcesSection(m);
  }

  function fillForm(raw) {
    if (!raw) return;
    if (raw.query && $("nc-query")) $("nc-query").value = raw.query;
    const p = raw.period || {};
    if (p.from && p.to && $("nc-period")) {
      const days = Math.round((dayStart(p.to) - dayStart(p.from)) / 86400000);
      const fetchedDay = raw.fetchedAt ? isoDay(new Date(raw.fetchedAt)) : null;
      if (PRESETS.includes(days) && (!fetchedDay || fetchedDay === p.to)) {
        $("nc-period").value = String(days);
      } else {
        $("nc-period").value = "custom";
      }
      $("nc-from").value = p.from;
      $("nc-to").value = p.to;
      syncCustom();
    }
    if (Array.isArray(raw.outlets) && $("nc-outlets")) {
      const n = Math.min(6, Math.max(2, raw.outlets.length));
      if (raw.outlets.length >= 2) $("nc-outlets").value = String(n);
    }
  }

  function showEmptyResult() {
    result().innerHTML = `<div class="pn state"><p>記事が見つかりませんでした。</p><p class="muted">言い方を変えるか、期間を広げて試してください。</p></div>`;
  }

  const NewsCompare = {
    onSearch: null,
    render(data) {
      ui.data = data;
      ui.sel = [];
      ui.open = new Set();
      fillForm(data);
      draw();
    },
    showLoading(stepText) {
      result().innerHTML = `<div class="pn state" role="status" aria-live="polite"><div class="spinner" aria-hidden="true"></div><p>${esc(stepText || "記事を検索しています…")}</p></div>`;
    },
    showEmpty() {
      ui.data = null;
      showEmptyResult();
    },
    showError(message) {
      result().innerHTML = `<div class="pn state error" role="alert"><p>${esc(message || "うまく取得できませんでした。")}</p><button type="button" class="btn-primary" data-retry>もう一度試す</button></div>`;
    },
    showInitial() {
      ui.data = null;
      result().innerHTML = `<div class="pn state"><p>調べたい出来事を入力して「比べる」を押してください。</p><p class="muted">同じ出来事を、各社がどう伝えたかを並べて見せます。</p></div>`;
    },
  };
  window.NewsCompare = NewsCompare;

  // ---- フォーム ----
  function syncCustom() {
    const custom = $("nc-period").value === "custom";
    $("nc-custom").classList.toggle("on", custom);
  }
  function readPeriod() {
    const v = $("nc-period").value;
    if (v === "custom") return { from: $("nc-from").value, to: $("nc-to").value };
    const to = new Date();
    const from = new Date(to.getTime() - parseInt(v, 10) * 86400000);
    return { from: isoDay(from), to: isoDay(to) };
  }
  function formError(msg) { $("nc-error").textContent = msg || ""; }

  function onSubmit(e) {
    e.preventDefault();
    const query = $("nc-query").value.trim();
    if (!query) { formError("調べたい出来事を入力してください。"); $("nc-query").focus(); return; }
    if (query.length > 500) { formError("500文字以内で入力してください。"); $("nc-query").focus(); return; }
    const period = readPeriod();
    if (!period.from || !period.to) { formError("期間の開始日と終了日を入れてください。"); return; }
    if (period.from > period.to) { formError("開始日が終了日より後になっています。"); return; }
    formError("");
    const outlets = parseInt($("nc-outlets").value, 10);
    if (typeof NewsCompare.onSearch === "function") {
      NewsCompare.onSearch({ query, period, outlets });
    } else {
      formError("検索システムにまだつながっていません（画面の見本です）。");
    }
  }

  function onClick(e) {
    const t = e.target.closest("button");
    if (!t) return;
    if (t.dataset.more) {
      const id = t.dataset.more;
      ui.open.has(id) ? ui.open.delete(id) : ui.open.add(id);
      draw();
      const b = result().querySelector(`[data-more="${CSS.escape(id)}"]`);
      if (b) b.focus();
      return;
    }
    if ("closeCompare" in t.dataset) { ui.sel = []; draw(); return; }
    if ("retry" in t.dataset) { $("nc-form").requestSubmit(); }
  }

  function onChange(e) {
    const t = e.target;
    if (t.dataset && t.dataset.pick) {
      const id = t.dataset.pick;
      if (t.checked) { ui.sel = ui.sel.filter((x) => x !== id).concat(id); if (ui.sel.length > 2) ui.sel.shift(); }
      else ui.sel = ui.sel.filter((x) => x !== id);
      draw();
      const box = result().querySelector(`[data-pick="${CSS.escape(id)}"]`);
      if (box) box.focus();
    }
  }

  function init() {
    $("nc-form").addEventListener("submit", onSubmit);
    $("nc-period").addEventListener("change", syncCustom);
    $("nc-outlets").addEventListener("change", () => { if (ui.data) draw(); });
    $("nc-query").addEventListener("input", () => formError(""));
    result().addEventListener("click", onClick);
    result().addEventListener("change", onChange);
    // 再描画しても出典の開閉を保つ
    result().addEventListener("toggle", (e) => { if (e.target.matches("details.sources")) ui.srcOpen = e.target.open; }, true);
    syncCustom();

    const slot = $("news-data");
    const text = slot ? slot.textContent.trim() : "";
    if (!text) { NewsCompare.showInitial(); return; }
    let data;
    try { data = JSON.parse(text); }
    catch (err) { NewsCompare.showError("データの読み込みに失敗しました（JSON の形が正しくありません）。"); return; }
    NewsCompare.render(data);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
