(() => {
  const KEY = "xdigest-pw";
  const SEEN = "xdigest-seen";
  const PAGE = 15; // rows shown per section before "Show all"
  const $ = (id) => document.getElementById(id);
  const local = {
    get(k) { try { return localStorage.getItem(k); } catch { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch {} },
    del(k) { try { localStorage.removeItem(k); } catch {} },
  };
  const b64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : "");

  async function decrypt(blob, password) {
    const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(password), "PBKDF2", false, ["deriveKey"]);
    const key = await crypto.subtle.deriveKey(
      { name: "PBKDF2", salt: b64(blob.salt), iterations: blob.iter, hash: "SHA-256" },
      base, { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
    const pt = await crypto.subtle.decrypt({ name: "AES-GCM", iv: b64(blob.iv) }, key, b64(blob.ct));
    return JSON.parse(new TextDecoder().decode(pt));
  }

  let DATA = null;
  let since = 0; // items saved after this are "new since your last visit"
  const state = { kind: "all", q: "", open: new Set(), expanded: new Set() };

  async function unlock(password, remember) {
    const res = await fetch("data.enc.json", { cache: "no-store" });
    const blob = await res.json();
    try {
      DATA = await decrypt(blob, password);
    } catch {
      $("err").textContent = "Wrong password";
      local.del(KEY);
      return;
    }
    if (remember) local.set(KEY, password);
    markVisit();
    $("lock").hidden = true;
    $("app").hidden = false;
    render();
  }

  // The "new" dots compare against the data version you saw last time. Reloading the same version
  // keeps the same dots; a newer version moves the line forward. First visit on a device: nothing is new.
  function markVisit() {
    let seen = {};
    try { seen = JSON.parse(local.get(SEEN) || "{}"); } catch {}
    if (seen.gen === DATA.generated_at) {
      since = seen.since || 0;
    } else {
      since = seen.gen ? Date.parse(seen.gen) : Date.parse(DATA.generated_at);
      local.set(SEEN, JSON.stringify({ gen: DATA.generated_at, since }));
    }
  }

  const time = (s) => { const t = Date.parse(s); return isNaN(t) ? 0 : t; };
  const isNew = (it) => time(it.saved_at) > since;
  const fmtDate = (s) => {
    const d = new Date(s);
    if (isNaN(d)) return "";
    const opts = { day: "numeric", month: "short" };
    if (d.getFullYear() !== new Date().getFullYear()) opts.year = "numeric";
    return d.toLocaleDateString(undefined, opts);
  };
  const SOURCE = { bookmark: "Bookmark", dm: "Note to self", note: "Apple Notes" };
  const mainUrl = (it) => safeUrl(it.source === "bookmark" ? it.url : ((it.links || [])[0] || {}).url || it.url);

  function matches(it) {
    if (state.kind !== "all" && it.kind !== state.kind) return false;
    if (!state.q) return true;
    const hay = [it.title, it.text, it.author, ...(it.links || []).map((l) => `${l.title} ${l.url}`)].join(" ").toLowerCase();
    return state.q.toLowerCase().split(/\s+/).every((w) => hay.includes(w));
  }

  function row(it) {
    const url = mainUrl(it);
    const meta = [esc(SOURCE[it.source] || it.source)];
    if (it.source === "bookmark" && it.author) meta.push("@" + esc(it.author));
    const date = fmtDate(time(it.created_at) ? it.created_at : it.saved_at);
    if (date) meta.push(esc(date));
    if (url) meta.push(`<a href="${esc(url)}" target="_blank" rel="noopener">open ↗</a>`);
    const open = state.open.has(it.id);
    const links = (it.links || []).filter((l) => safeUrl(l.url) && safeUrl(l.url) !== url).slice(0, 4)
      .map((l) => `<a href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.title || l.url)}</a>`).join("");
    return `<div class="row" data-id="${esc(it.id)}">
      <div class="head" role="button" tabindex="0" aria-expanded="${open}">
        <div class="title">${isNew(it) ? '<span class="dot" title="New since your last visit"></span>' : ""}${esc(it.title)}<span class="kind">${esc(DATA.kinds[it.kind] || it.kind)}</span></div>
        <div class="meta">${meta.join(" · ")}</div>
      </div>
      ${open ? `<div class="full">${esc(it.text)}${links ? `<div class="links">${links}</div>` : ""}</div>` : ""}
    </div>`;
  }

  const shownDate = (it) => time(it.created_at) || time(it.saved_at); // the date printed on the row
  const byNewest = (a, b) => (isNew(b) - isNew(a)) || (shownDate(b) - shownDate(a));

  function render() {
    const items = DATA.items.filter((it) => it.kind in DATA.kinds); // drops note headings
    const fresh = items.filter(isNew).length;
    $("meta").textContent = `${items.length} items · ${fresh} new since your last visit · updated ${new Date(DATA.generated_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}`;

    const kindCounts = { all: items.length };
    for (const it of items) kindCounts[it.kind] = (kindCounts[it.kind] || 0) + 1;
    $("kinds").innerHTML = [["all", "Everything"], ...Object.entries(DATA.kinds)].map(([k, label]) =>
      `<button data-kind="${esc(k)}" aria-pressed="${state.kind === k}">${esc(label)}<span class="n">${kindCounts[k] || 0}</span></button>`).join("");

    const shown = items.filter(matches);
    const groups = Object.keys(DATA.sections).map((s) => [s, shown.filter((it) => it.section === s).sort(byNewest)])
      .filter(([, g]) => g.length);
    $("jump").innerHTML = groups.map(([s, g]) => `<a href="#sec-${esc(s)}">${esc(DATA.sections[s])} (${g.length})</a>`).join("");

    const searching = !!state.q;
    $("list").innerHTML = groups.map(([s, g]) => {
      const all = searching || state.expanded.has(s);
      const visible = all ? g : g.slice(0, PAGE);
      const more = g.length - visible.length;
      return `<section id="sec-${esc(s)}">
        <h2><span>${esc(DATA.sections[s])}</span><span>${g.length}</span></h2>
        ${visible.map(row).join("")}
        ${more ? `<button class="more" data-expand="${esc(s)}">Show all ${g.length}</button>` : ""}
      </section>`;
    }).join("") || '<p class="empty">Nothing matches.</p>';
  }

  function toggleRow(head) {
    const id = head.closest(".row").dataset.id;
    state.open.has(id) ? state.open.delete(id) : state.open.add(id);
    render();
  }

  $("list").addEventListener("click", (e) => {
    if (e.target.closest("a")) return;
    const more = e.target.closest("[data-expand]");
    if (more) { state.expanded.add(more.dataset.expand); render(); return; }
    const head = e.target.closest(".head");
    if (head) toggleRow(head);
  });
  $("list").addEventListener("keydown", (e) => {
    const head = e.target.closest(".head");
    if (head && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); toggleRow(head); }
  });
  $("kinds").addEventListener("click", (e) => {
    const b = e.target.closest("[data-kind]");
    if (b) { state.kind = b.dataset.kind; render(); }
  });
  $("q").addEventListener("input", (e) => { state.q = e.target.value.trim(); render(); });
  $("unlock").addEventListener("submit", (e) => { e.preventDefault(); $("err").textContent = ""; unlock($("pw").value, true); });
  $("lockbtn").addEventListener("click", () => { local.del(KEY); location.reload(); });

  const saved = local.get(KEY);
  if (saved) unlock(saved, false);
})();
