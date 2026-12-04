// shell/（画面の側）と mumei の API をつなぐ。shell のファイルは書き換えずに、このファイルだけで接続する。
// - 「比べる」→ NewsCompare.onSearch → /api/compare → NewsCompare.render(data)
// - shell に欄のない警告（別々の出来事が混ざっている等）は、結果の上に独自の枠で出す
// - /?demo=1 で架空のサンプル記事を表示する（GaranAI を使わない）
(function () {
  "use strict";
  const NC = window.NewsCompare;
  if (!NC) return;

  const esc = (v) => String(v == null ? "" : v)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");

  const result = document.getElementById("result");
  const warnBox = document.createElement("div");
  warnBox.id = "mumei-warnings";
  result.parentNode.insertBefore(warnBox, result);

  const demoLink = document.createElement("p");
  demoLink.className = "muted";
  demoLink.innerHTML = '<a href="/?demo=1">架空のサンプル記事で試す</a>（GaranAI を使いません）';
  const err = document.getElementById("nc-error");
  err.parentNode.insertBefore(demoLink, err.nextSibling);

  function showWarnings(list) {
    warnBox.innerHTML = list && list.length
      ? `<div class="pn state error" role="status" style="text-align:left"><p><b>確認してください</b></p><ul>${
          list.map((w) => `<li>${esc(w)}</li>`).join("")}</ul></div>`
      : "";
  }

  async function load(url, message) {
    showWarnings([]);
    NC.showLoading(message);
    try {
      const res = await fetch(url);
      const text = await res.text();
      let d;
      try { d = JSON.parse(text); } catch { throw new Error(`${res.status} ${text.slice(0, 200)}`); }
      if (!res.ok) throw new Error(d.detail || `エラー ${res.status}`);
      const warnings = (d.mumei && d.mumei.warnings) || [];
      if (!d.outlets || !d.outlets.length) { NC.showEmpty(); showWarnings(warnings); return; }
      NC.render(d);
      showWarnings(warnings);
    } catch (e) {
      NC.showError(e.message);
    }
  }

  NC.onSearch = ({ query, period, outlets }) => {
    const p = new URLSearchParams({ q: query, from: period.from, to: period.to, outlets: String(outlets) });
    load(`/api/compare?${p}`, "記事を検索して、各社の記述を突き合わせています…");
  };

  if (new URLSearchParams(location.search).has("demo")) {
    load("/api/compare?demo=1&outlets=6", "架空のサンプル記事を分析しています…");
  }
})();
