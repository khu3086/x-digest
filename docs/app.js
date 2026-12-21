(() => {
  const KEY = "xdigest-pw";
  const $ = (id) => document.getElementById(id);
  const store = {
    get() { try { return localStorage.getItem(KEY); } catch { return null; } },
    set(v) { try { localStorage.setItem(KEY, v); } catch {} },
    clear() { try { localStorage.removeItem(KEY); } catch {} },
  };
  const b64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : "#");

  async function decrypt(blob, password) {
    const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(password), "PBKDF2", false, ["deriveKey"]);
    const key = await crypto.subtle.deriveKey(
      { name: "PBKDF2", salt: b64(blob.salt), iterations: blob.iter, hash: "SHA-256" },
      base, { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
    const pt = await crypto.subtle.decrypt({ name: "AES-GCM", iv: b64(blob.iv) }, key, b64(blob.ct));
    return JSON.parse(new TextDecoder().decode(pt));
  }

  let DATA = null;
  const state = { tab: "all", q: "", tag: null };

  async function unlock(password, remember) {
    const res = await fetch("data.enc.json", { cache: "no-store" });
    const blob = await res.json();
    try {
      DATA = await decrypt(blob, password);
    } catch {
      $("err").textContent = "Wrong password";
      store.clear();
      return;
    }
    if (remember) store.set(password);
    $("lock").hidden = true;
    $("app").hidden = false;
    render();
  }

  const fmtDate = (s) => { const d = new Date(s); return isNaN(d) ? "" : d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }); };
  const tagLabel = (t) => t.includes(":") ? t.split(":").slice(1).join(":") : t;

  function matches(it) {
    if (state.tab !== "all" && it.category !== state.tab) return false;
    if (state.tag && !(it.tags || []).includes(state.tag)) return false;
    if (!state.q) return true;
    const hay = [it.title, it.text, it.author, ...(it.tags || []), ...(it.companies || []),
      ...(it.links || []).map((l) => `${l.title} ${l.description} ${l.url}`)].join(" ").toLowerCase();
    return state.q.toLowerCase().split(/\s+/).every((w) => hay.includes(w));
  }

  function card(it) {
    const cat = DATA.categories[it.category] || it.category;
    const links = (it.links || []).filter((l) => (l.title || l.url) !== it.title).slice(0, 3).map((l) =>
      `<a href="${esc(safeUrl(l.url))}" target="_blank" rel="noopener">${esc(l.title || l.url)}</a>`).join("<br>");
    const showText = it.text && it.text !== it.title;
    const href = it.source === "bookmark" ? it.url : ((it.links || [])[0] || {}).url || it.url;
    const title = /^https?:\/\//i.test(href || "")
      ? `<a href="${esc(href)}" target="_blank" rel="noopener">${esc(it.title)}</a>` : esc(it.title);
    const badge = { bookmark: "Bookmark", dm: "DM", note: "Note" }[it.source] || it.source;
    return `<article class="card">
      <h3>${title}</h3>
      ${showText ? `<p class="text">${esc(it.text)}</p>` : ""}
      ${links ? `<div class="links">${links}</div>` : ""}
      <div class="row">
        <span class="badge">${esc(badge)}</span>
        <span>${esc(cat)}</span>
        ${it.source === "bookmark" ? `<span>@${esc(it.author)}</span>` : ""}
        <span>saved ${esc(fmtDate(it.saved_at))}</span>
      </div>
    </article>`;
  }

  function companiesTable(items) {
    const rows = [];
    const seen = new Set();
    for (const it of items) {
      for (const name of it.companies || []) {
        const k = name.toLowerCase();
        if (seen.has(k)) continue;
        seen.add(k);
        const link = (it.links || []).find((l) => l.title && l.title.startsWith(name)) || (it.links || [])[0];
        rows.push(`<tr><td><strong>${esc(name)}</strong></td>
          <td>${esc((link && link.description) || it.title)}</td>
          <td>${link ? `<a href="${esc(safeUrl(link.url))}" target="_blank" rel="noopener">site</a>` : ""}
              · <a href="${esc(safeUrl(it.url))}" target="_blank" rel="noopener">source</a></td>
          <td>${esc(fmtDate(it.saved_at))}</td></tr>`);
      }
    }
    const list = items.map(card).join("");
    return `${rows.length ? `<h2>Companies list</h2><div class="tablewrap"><table>
      <thead><tr><th>Company</th><th>What they do</th><th>Links</th><th>First saved</th></tr></thead>
      <tbody>${rows.join("")}</tbody></table></div>` : ""}
      <h2>Saved items</h2><div class="grid">${list || '<p class="empty">Nothing here yet.</p>'}</div>`;
  }

  function render() {
    const items = DATA.items;
    const counts = { all: items.length };
    for (const it of items) counts[it.category] = (counts[it.category] || 0) + 1;
    $("meta").textContent = `${items.length} items · updated ${new Date(DATA.generated_at).toLocaleString()}`;

    const tabs = [["all", "All"], ...Object.entries(DATA.categories)];
    $("tabs").innerHTML = tabs.map(([id, label]) =>
      `<button role="tab" data-tab="${esc(id)}" aria-selected="${state.tab === id}">${esc(label)}<span class="n">${counts[id] || 0}</span></button>`).join("");

    const inTab = items.filter((it) => state.tab === "all" || it.category === state.tab);
    const tagCounts = {};
    for (const it of inTab) for (const t of it.tags || []) tagCounts[t] = (tagCounts[t] || 0) + 1;
    const topTags = Object.entries(tagCounts).sort((a, b) => b[1] - a[1]).slice(0, 14);
    $("chips").innerHTML = topTags.map(([t]) =>
      `<button class="chip ${state.tag === t ? "on" : ""}" data-tag="${esc(t)}">${esc(tagLabel(t))}</button>`).join("");

    const shown = items.filter(matches);
    const weekAgo = Date.now() - 7 * 864e5;
    const fresh = shown.filter((it) => new Date(it.saved_at).getTime() >= weekAgo);
    $("fresh").innerHTML = fresh.length && !state.q
      ? `<h2>New this week · ${fresh.length}</h2><div class="strip">${fresh.slice(0, 12).map(card).join("")}</div>` : "";

    $("list").innerHTML = state.tab === "companies"
      ? companiesTable(shown)
      : `<h2>${state.q || state.tag ? `${shown.length} results` : "Everything"}</h2>
         <div class="grid">${shown.map(card).join("") || '<p class="empty">Nothing here yet.</p>'}</div>`;
  }

  $("tabs").addEventListener("click", (e) => {
    const b = e.target.closest("[data-tab]");
    if (!b) return;
    state.tab = b.dataset.tab; state.tag = null; render();
  });
  $("chips").addEventListener("click", (e) => {
    const b = e.target.closest("[data-tag]");
    if (!b) return;
    state.tag = state.tag === b.dataset.tag ? null : b.dataset.tag; render();
  });
  $("q").addEventListener("input", (e) => { state.q = e.target.value.trim(); render(); });
  $("unlock").addEventListener("submit", (e) => { e.preventDefault(); $("err").textContent = ""; unlock($("pw").value, true); });
  $("lockbtn").addEventListener("click", () => { store.clear(); location.reload(); });

  const saved = store.get();
  if (saved) unlock(saved, false);
})();
