/* DuyAI – giao diện người dùng (JavaScript thuần, không cần build). */
(function () {
  "use strict";
  const D = window.DUYAI || {};
  let CSRF = (document.querySelector('meta[name="csrf"]') || {}).content || "";
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));

  // ---------------------------------------------------------------- tiện ích
  function el(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") n.className = v;
      else if (k === "text") n.textContent = v;
      else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
      else if (k === "dataset") Object.assign(n.dataset, v);
      else if (k === "style") n.setAttribute("style", v);
      else if (k in n && typeof v !== "string") n[k] = v;
      else n.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat()) {
      if (kid === null || kid === undefined || kid === false) continue;
      n.appendChild(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return n;
  }
  function clear(n) { while (n && n.firstChild) n.removeChild(n.firstChild); return n; }
  function toast(msg, err) {
    const box = $("#toast"); if (!box) return alert(msg);
    const t = el("div", { class: err ? "err" : "", text: msg }); box.appendChild(t);
    setTimeout(() => t.remove(), err ? 7000 : 3500);
  }
  async function request(method, url, body, isForm) {
    const opt = { method, headers: { "X-CSRF-Token": CSRF, Accept: "application/json" }, credentials: "same-origin" };
    if (body !== undefined) {
      if (isForm) opt.body = body;
      else { opt.body = JSON.stringify(body); opt.headers["Content-Type"] = "application/json"; }
    }
    const r = await fetch(url, opt);
    let data = null;
    try { data = await r.json(); } catch (e) { data = null; }
    if (r.status === 401 && D.page !== "panel") { location.href = D.base + "/login?next=" + encodeURIComponent(location.pathname); throw new Error("401"); }
    if (!r.ok) throw new Error((data && (data.error || data.detail)) || ("Lỗi " + r.status));
    return data;
  }
  let ACC = D.accountId;
  const api = (m, p, b, f) => request(m, D.base + "/api/a/" + ACC + p, b, f);
  const money = (v) => v === null || v === undefined || v === "" ? "—" : Number(v).toLocaleString("vi-VN") + "đ";
  const dt = (s) => s ? new Date(s).toLocaleString("vi-VN") : "";
  const busy = async (btn, fn) => { const old = btn.textContent; btn.disabled = true; btn.textContent = "Đang xử lý…";
    try { return await fn(); } catch (e) { if (e.message !== "401") toast(e.message, true); } finally { btn.disabled = false; btn.textContent = old; } };
  const OUTCOME = { sent: ["Đã gửi cho khách", "ok"], draft: ["Bản nháp chờ duyệt", "info"], suggested: ["Gợi ý cho nhân viên", "info"],
    handoff: ["Chuyển nhân viên", "warn"], blocked: ["Đã chặn (thiếu căn cứ)", "bad"], skipped: ["Bỏ qua", ""], error: ["Lỗi", "bad"], pending: ["Đang xử lý", ""] };
  const PSTATUS = { active: ["Đang dùng", "ok"], needs_review: ["Cần xem lại", "warn"], conflict: ["Mâu thuẫn", "bad"], superseded: ["Đã thay thế", ""], disabled: ["Đã tắt", ""] };
  const DSTATUS = { queued: ["Chờ xử lý", ""], processing: ["Đang xử lý…", "info"], ready: ["Hoàn tất", "ok"], error: ["Lỗi", "bad"], superseded: ["Đã thay thế", ""] };
  const KIND = { image: "Ảnh", pdf: "PDF", docx: "Word", xlsx: "Excel", pptx: "PowerPoint", html: "HTML", csv: "CSV", txt: "TXT", text: "Văn bản" };
  const badge = (pair) => el("span", { class: "badge " + (pair[1] || ""), text: pair[0] });

  // menu & chuyển tài khoản
  const mb = $("#menuBtn"); if (mb) mb.onclick = () => $("#sidebar").classList.toggle("open");
  const sw = $("#acctSwitch"); if (sw) sw.onchange = () => { location.href = D.base + "/a/" + sw.value + "/" + D.page; };

  // ================================================================ THIẾT LẬP
  async function pageSetup() {
    let mode = "approve";
    async function load() {
      let s;
      try { s = await api("GET", "/setup"); } catch (e) { toast(e.message, true); return; }
      const alerts = clear($("#setupAlerts"));
      (s.errors || []).forEach((m) => alerts.appendChild(el("div", { class: "alert bad", text: m })));
      if (!s.is_admin) alerts.appendChild(el("div", { class: "alert info", text: "Bạn là Nhân viên: một số bước cần Quản trị viên thực hiện." }));
      if (s.auto_paused_reason) alerts.appendChild(el("div", { class: "alert warn", text: "Chế độ Tự động đang tạm dừng: " + s.auto_paused_reason }));
      const done = (id, ok) => { $("#" + id).classList.toggle("done", !!ok); };
      done("st-connect", s.connected);
      $("#connectState").className = "badge " + (s.connected ? "ok" : "warn");
      $("#connectState").textContent = s.connected ? "Đã kết nối" : "Chưa kết nối";
      $("#btnConnect").textContent = s.connected ? "Kết nối lại" : "Kết nối";
      $("#btnConnect").disabled = !s.is_admin;
      const list = clear($("#inboxList")); list.className = "";
      if (!s.inboxes.length) list.appendChild(el("div", { class: "empty", text: "Chưa có kênh nào. Hãy tạo kênh Website Chat hoặc thêm kênh trong Chatwoot." }));
      s.inboxes.forEach((ib) => list.appendChild(el("label", { class: "row", style: "font-weight:400;margin:6px 0" },
        el("input", { type: "checkbox", value: ib.id, checked: ib.ai, disabled: !s.connected || !s.is_admin }),
        el("span", { text: ib.name }), el("span", { class: "badge", text: (ib.channel_type || "").replace("Channel::", "") }),
        ib.other_bot ? el("span", { class: "badge warn", text: "đang dùng bot khác" }) : null)));
      done("st-inbox", s.inboxes.some((i) => i.ai));
      done("st-kb", s.kb_ready > 0);
      $("#kbState").className = "badge " + (s.kb_ready ? "ok" : "");
      $("#kbState").textContent = s.kb_ready ? s.kb_ready + " tài liệu sẵn sàng" : "Chưa có tài liệu";
      done("st-cfg", s.config_saved); $("#cfgState").textContent = s.config_saved ? "Đã lưu" : "Đang dùng mặc định";
      $("#cfgState").className = "badge " + (s.config_saved ? "ok" : "");
      done("st-test", s.tested); $("#testState").textContent = s.tested ? "Đã thử" : "Chưa thử";
      $("#testState").className = "badge " + (s.tested ? "ok" : "");
      done("st-activate", s.active);
      $("#activeState").className = "badge " + (s.active ? "ok" : "warn");
      $("#activeState").textContent = s.active ? "AI đang hoạt động" : "AI chưa hoạt động";
      $("#btnDeactivate").classList.toggle("hidden", !s.active || !s.is_admin);
      $("#btnActivate").textContent = s.active ? "Lưu chế độ" : "Kích hoạt AI";
      $("#btnActivate").disabled = !s.connected || !s.is_admin;
      mode = s.default_mode || mode;
      const msw = clear($("#modeSwitch"));
      Object.entries(s.modes).forEach(([k, v]) => msw.appendChild(el("button", { class: k === mode ? "on" : "", text: v, type: "button",
        onclick: () => { mode = k; $$("#modeSwitch button").forEach((b) => b.classList.toggle("on", b.textContent === v)); } })));
      $$(".steps li").forEach((li) => li.classList.remove("current"));
      const cur = $$(".steps li").find((li) => !li.classList.contains("done")); if (cur) cur.classList.add("current");
    }
    $("#btnConnect").onclick = (e) => busy(e.target, async () => { await api("POST", "/setup/connect"); toast("Đã kết nối với Chatwoot"); await load(); });
    $("#btnInboxes").onclick = (e) => busy(e.target, async () => {
      const ids = $$("#inboxList input:checked").map((i) => Number(i.value));
      const r = await api("POST", "/setup/inboxes", { inbox_ids: ids });
      if (r.skipped && r.skipped.length) toast("Bỏ qua: " + r.skipped.map((x) => x.name + " (" + x.reason + ")").join(", "), true);
      else toast("Đã lưu kênh"); await load();
    });
    $("#btnNewWeb").onclick = () => $("#webInboxForm").classList.toggle("hidden");
    $("#btnCreateWeb").onclick = (e) => busy(e.target, async () => {
      const r = await api("POST", "/setup/web-inbox", { name: $("#wiName").value, website_url: $("#wiUrl").value });
      const box = clear($("#wiResult"));
      box.appendChild(el("div", { class: "alert ok", text: "Đã tạo kênh " + (r.name || "") + ". Dán đoạn mã dưới đây vào website (trước thẻ </body>):" }));
      box.appendChild(el("textarea", { class: "mono", rows: 6, readonly: true, text: r.script || "" }));
      await load();
    });
    $("#btnActivate").onclick = (e) => busy(e.target, async () => { await api("POST", "/setup/activate", { mode }); toast("Đã lưu"); await load(); });
    $("#btnDeactivate").onclick = (e) => { if (confirm("Tạm dừng AI cho toàn bộ tài khoản?")) busy(e.target, async () => { await api("POST", "/setup/deactivate", { detach: false }); await load(); }); };
    await load();
  }

  // ================================================================ KHO KIẾN THỨC
  async function pageKnowledge() {
    let products = [], poll = null, editing = null;
    async function loadDocs() {
      const r = await api("GET", "/kb/documents");
      const st = r.status, pc = st.products || {};
      const cards = clear($("#kbStats"));
      const card = (t, v, sub, cls) => el("div", { class: "card" }, el("div", { class: "muted small", text: t }), el("div", { style: "font-size:26px;font-weight:700", class: cls || "", text: v }), el("div", { class: "small muted", text: sub || "" }));
      cards.appendChild(card("Tài liệu sẵn sàng", (st.documents.ready || 0), ((st.documents.queued || 0) + (st.documents.processing || 0)) + " đang xử lý · " + (st.documents.error || 0) + " lỗi"));
      cards.appendChild(card("Sản phẩm AI đã hiểu", pc.active || 0, "đang được dùng để trả lời"));
      cards.appendChild(card("Cần bạn xem lại", (pc.review || 0) + (pc.conflict || 0), (pc.conflict || 0) + " mâu thuẫn giá · " + (pc.review || 0) + " thiếu/chưa chắc"));
      const body = clear($("#docBody"));
      if (!r.documents.length) body.appendChild(el("tr", {}, el("td", { colspan: 6, class: "empty", text: "Chưa có tài liệu. Hãy tải lên ở phía trên." })));
      r.documents.forEach((d) => {
        const stats = d.stats || {};
        body.appendChild(el("tr", {},
          el("td", {}, el("div", { text: d.title, style: "font-weight:600" }), el("div", { class: "small muted", text: d.summary || dt(d.created_at) })),
          el("td", { text: KIND[d.kind] || d.kind }),
          el("td", {}, badge(DSTATUS[d.status] || [d.status]), d.error ? el("div", { class: "small", style: "color:var(--bad)", text: d.error }) : null),
          el("td", { class: "small" }, d.status === "ready" ? (d.product_count + " sản phẩm, " + (stats.chunks || 0) + " đoạn" + (d.issue_count ? " · " + d.issue_count + " cần xem" : "")) : "",
            stats.method ? el("div", { class: "muted", text: "Cách đọc: " + stats.method.join(", ") }) : null),
          el("td", {}, d.status === "superseded" ? el("span", { class: "muted small", text: "—" }) :
            el("input", { type: "checkbox", checked: d.enabled, title: "Bật/tắt nguồn kiến thức", onchange: async (e) => { try { await api("PATCH", "/kb/documents/" + d.id, { enabled: e.target.checked }); toast(e.target.checked ? "Đã bật nguồn" : "Đã tắt nguồn"); refresh(); } catch (x) { toast(x.message, true); } } })),
          el("td", { class: "nowrap" },
            d.kind !== "text" ? el("a", { class: "btn sm ghost", href: D.base + "/api/a/" + ACC + "/kb/documents/" + d.id + "/file", text: "Tệp gốc" }) : null,
            el("button", { class: "btn sm ghost", text: "Thay thế", title: "Tải phiên bản mới thay cho tài liệu này", onclick: () => replaceDoc(d.id) }),
            d.status === "error" ? el("button", { class: "btn sm ghost", text: "Thử lại", onclick: async () => { await api("POST", "/kb/documents/" + d.id + "/reprocess"); refresh(); } }) : null,
            D.isAdmin ? el("button", { class: "btn sm danger", text: "Xóa", onclick: async () => { if (confirm("Xóa tài liệu và dữ liệu AI trích xuất từ nó?")) { await api("DELETE", "/kb/documents/" + d.id); toast("Đã xóa"); refresh(); } } }) : null)));
      });
      const pending = r.documents.some((d) => d.status === "queued" || d.status === "processing");
      if (pending && !poll) poll = setInterval(refresh, 3000);
      if (!pending && poll) { clearInterval(poll); poll = null; loadProducts(); }
    }
    async function loadProducts() {
      const q = encodeURIComponent($("#prodQ").value || ""), f = $("#prodFilter").value;
      products = (await api("GET", "/kb/products?q=" + q + "&status=" + f)).products;
      const body = clear($("#prodBody"));
      const shown = f ? products : products.filter((p) => p.status !== "superseded" && p.status !== "disabled");
      if (!shown.length) body.appendChild(el("tr", {}, el("td", { colspan: 7, class: "empty", text: "Không có sản phẩm." })));
      shown.forEach((p) => body.appendChild(el("tr", {},
        el("td", {}, el("div", { style: "font-weight:600", text: p.name }), el("div", { class: "small muted", text: [p.brand, p.material].filter(Boolean).join(" · ") }),
          p.description ? el("div", { class: "small muted", text: p.description.slice(0, 120) }) : null),
        el("td", { text: p.variant || "—" }),
        el("td", { class: "nowrap", text: money(p.price) }),
        el("td", { text: p.category || "—" }),
        el("td", {}, badge(PSTATUS[p.status] || [p.status]), p.confirmed ? el("span", { class: "badge ok", text: "đã xác nhận", style: "margin-left:4px" }) : null,
          ...(p.issues || []).map((i) => el("div", { class: "small", style: "color:var(--warn)", text: "• " + i.message }))),
        el("td", { class: "small muted", text: (p.document_title || "") + (p.source_ref ? " · " + p.source_ref : "") }),
        el("td", { class: "nowrap" }, el("button", { class: "btn sm", text: "Sửa", onclick: () => openEdit(p) }),
          el("button", { class: "btn sm ghost", text: p.status === "disabled" ? "Bật" : "Tắt", onclick: async () => { await api("POST", "/kb/products/" + p.id + "/disable", { disabled: p.status !== "disabled" }); loadProducts(); } })))));
    }
    function openEdit(p) {
      editing = p; const f = $("#prodForm");
      ["name", "brand", "variant", "price", "category", "material", "description"].forEach((k) => { f.elements[k].value = p[k] === null || p[k] === undefined ? "" : (k === "price" ? Math.round(Number(p[k])) : p[k]); });
      $("#prodDialog").showModal();
    }
    $("#prodSave").onclick = async (e) => {
      e.preventDefault(); const f = $("#prodForm"), body = {};
      ["name", "brand", "variant", "price", "category", "material", "description"].forEach((k) => body[k] = f.elements[k].value.trim() || null);
      try { await api("PATCH", "/kb/products/" + editing.id, body); $("#prodDialog").close(); toast("Đã lưu và xác nhận"); loadProducts(); loadDocs(); } catch (x) { toast(x.message, true); }
    };
    async function upload(files, replaces) {
      if (!files.length) return;
      const fd = new FormData(); Array.from(files).forEach((f) => fd.append("files", f));
      fd.append("prefer_newer", $("#preferNewer").checked ? "true" : "false");
      if (replaces) fd.append("replaces", replaces);
      const box = clear($("#uploadResults")); box.appendChild(el("div", { class: "alert info", text: "Đang tải lên " + files.length + " tệp…" }));
      try {
        const r = await api("POST", "/kb/upload", fd, true); clear(box);
        r.results.forEach((x) => box.appendChild(el("div", { class: "alert " + (x.ok ? (x.duplicate ? "warn" : "ok") : "bad"),
          text: x.file + ": " + (x.ok ? (x.duplicate ? "tệp này đã có trong kho (bỏ qua bản trùng)" : "đã nhận, AI đang xử lý…") : x.error) })));
      } catch (e) { clear(box); toast(e.message, true); }
      refresh();
    }
    function replaceDoc(id) { const i = el("input", { type: "file" }); i.onchange = () => upload(i.files, id); i.click(); }
    const dz = $("#dropzone"), fi = $("#fileInput");
    dz.onclick = () => fi.click(); fi.onchange = () => { upload(fi.files); fi.value = ""; };
    dz.ondragover = (e) => { e.preventDefault(); dz.classList.add("drag"); }; dz.ondragleave = () => dz.classList.remove("drag");
    dz.ondrop = (e) => { e.preventDefault(); dz.classList.remove("drag"); upload(e.dataTransfer.files); };
    $("#btnTextDoc").onclick = () => $("#textDocForm").classList.toggle("hidden");
    $("#btnSaveText").onclick = (e) => busy(e.target, async () => {
      await api("POST", "/kb/text", { title: $("#tdTitle").value, content: $("#tdContent").value, prefer_newer: $("#preferNewer").checked });
      $("#tdContent").value = ""; $("#tdTitle").value = ""; toast("Đã lưu, AI đang xử lý"); refresh();
    });
    $$("#kbTabs button").forEach((b) => b.onclick = () => { $$("#kbTabs button").forEach((x) => x.classList.toggle("active", x === b));
      ["products", "docs", "search"].forEach((t) => $("#tab-" + t).classList.toggle("hidden", t !== b.dataset.tab)); });
    let tmr; $("#prodQ").oninput = () => { clearTimeout(tmr); tmr = setTimeout(loadProducts, 300); }; $("#prodFilter").onchange = loadProducts;
    $("#btnTestQ").onclick = (e) => busy(e.target, async () => {
      const r = await api("GET", "/kb/search?q=" + encodeURIComponent($("#testQ").value)); const box = clear($("#testResults"));
      if (!r.results.length) box.appendChild(el("div", { class: "empty", text: "Không tìm thấy kiến thức phù hợp." }));
      r.results.forEach((s) => box.appendChild(el("div", { class: "card" }, el("div", { class: "row" }, el("span", { class: "badge info", text: s.kind === "product" ? "Sản phẩm" : "Đoạn tài liệu" }),
        !s.trusted_price ? el("span", { class: "badge warn", text: "giá chưa xác nhận" }) : null, el("span", { class: "small muted", text: s.document_title + (s.source_ref ? " · " + s.source_ref : "") })),
        el("div", { style: "margin-top:6px;white-space:pre-wrap", text: s.text }))));
    });
    async function refresh() { try { await loadDocs(); } catch (e) { toast(e.message, true); } }
    await refresh(); await loadProducts();
  }

  // ================================================================ CÀI ĐẶT AI
  function getPath(o, p) { return p.split(".").reduce((a, k) => (a || {})[k], o); }
  function setPath(o, p, v) { const ks = p.split("."); let a = o; ks.slice(0, -1).forEach((k) => a = a[k] = a[k] || {}); a[ks[ks.length - 1]] = v; }
  async function pageSettings() {
    let data;
    try { data = await api("GET", "/config"); } catch (e) { return toast(e.message, true); }
    const form = $("#cfgForm");
    const ms = form.elements["default_mode"]; Object.entries(data.modes).forEach(([k, v]) => ms.appendChild(el("option", { value: k, text: v })));
    const hg = $("#hoursGrid");
    data.days.forEach((d) => hg.appendChild(el("div", {}, el("label", { text: d.label }), el("div", { class: "row" },
      el("input", { type: "time", name: "h-" + d.key + "-0", style: "max-width:130px" }), el("span", { text: "–" }), el("input", { type: "time", name: "h-" + d.key + "-1", style: "max-width:130px" })))));
    function fill(cfg) {
      Array.from(form.elements).forEach((inp) => {
        if (!inp.name || inp.name.startsWith("h-")) return;
        const v = getPath(cfg, inp.name);
        if (inp.type === "checkbox") inp.checked = !!v; else inp.value = v === null || v === undefined ? "" : v;
      });
      data.days.forEach((d) => { const r = ((cfg.hours || {}).days || {})[d.key] || []; const first = r[0] || ["", ""];
        form.elements["h-" + d.key + "-0"].value = first[0] || ""; form.elements["h-" + d.key + "-1"].value = first[1] || ""; });
    }
    function collect() {
      const cfg = JSON.parse(JSON.stringify(data.config));
      Array.from(form.elements).forEach((inp) => {
        if (!inp.name || inp.name.startsWith("h-")) return;
        let v = inp.type === "checkbox" ? inp.checked : inp.value;
        if (inp.type === "number") v = Number(v || 0);
        setPath(cfg, inp.name, v);
      });
      cfg.hours.days = {};
      data.days.forEach((d) => { const a = form.elements["h-" + d.key + "-0"].value, b = form.elements["h-" + d.key + "-1"].value; cfg.hours.days[d.key] = a && b ? [[a, b]] : []; });
      return cfg;
    }
    fill(data.config);
    const tr = $("#tplRow");
    Object.entries(data.templates).forEach(([k, v]) => tr.appendChild(el("button", { class: "btn" + (data.config.template === k ? " primary" : ""), type: "button", text: v,
      onclick: async () => { const r = await api("POST", "/config/template", { template: k }); data.config = { ...data.config, ...r.config }; fill(data.config);
        $$("#tplRow button").forEach((b) => b.classList.toggle("primary", b.textContent === v)); toast("Đã áp dụng mẫu \"" + v + "\" – bấm Lưu cài đặt để dùng"); } })));
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      $("#btnNlMic").disabled = true;
      $("#btnNlMic").title = "Trình duyệt không hỗ trợ nhập giọng nói";
    } else {
      const rec = new SR(); rec.lang = "vi-VN"; rec.interimResults = false; rec.continuous = false;
      let listening = false;
      $("#btnNlMic").onclick = () => {
        if (listening) { rec.stop(); return; }
        try { rec.start(); } catch (_) { toast("Không mở được micro – kiểm tra quyền trình duyệt"); }
      };
      rec.onstart = () => { listening = true; $("#btnNlMic").textContent = "⏹ Đang nghe…"; };
      rec.onend = () => { listening = false; $("#btnNlMic").textContent = "🎙 Nhập bằng giọng nói"; };
      rec.onerror = () => { toast("Không nhận được giọng nói – kiểm tra micro và quyền trình duyệt"); };
      rec.onresult = (event) => {
        const text = Array.from(event.results).map((r) => r[0].transcript).join(" ").trim();
        if (!text) return;
        const field = $("#nlDesc"); field.value = (field.value ? field.value + " " : "") + text;
        field.dispatchEvent(new Event("input", { bubbles: true }));
        toast("Đã nhận giọng nói – xem lại rồi bấm Tạo cấu hình");
      };
    }
    $("#btnNl").onclick = (e) => busy(e.target, async () => {
      const r = await api("POST", "/config/from-text", { description: $("#nlDesc").value }); data.config = r.config; fill(r.config);
      $("#nlResult").textContent = r.changed.length ? "Đã điền: " + r.changed.join(", ") + " – xem lại rồi bấm Lưu" : "Không có gì thay đổi";
    });
    $("#btnSaveCfg").onclick = (e) => busy(e.target, async () => { const r = await api("PUT", "/config", collect()); data.config = r.config; fill(r.config); toast("Đã lưu cài đặt AI"); loadHistory(); });
    if (!D.isAdmin) $("#btnSaveCfg").disabled = true;
    $("#ownKeyState").textContent = data.has_own_key ? "Đang dùng khóa riêng" : "Dùng khóa hệ thống"; $("#ownKeyState").className = "badge " + (data.has_own_key ? "info" : "");
    $("#btnOwnKey").onclick = (e) => busy(e.target, async () => { const r = await api("PUT", "/provider-key", { api_key: $("#ownKey").value }); $("#ownKey").value = "";
      $("#ownKeyState").textContent = r.has_own_key ? "Đang dùng khóa riêng" : "Dùng khóa hệ thống"; toast("Đã lưu"); });
    async function loadHistory() {
      const r = await api("GET", "/config/history"); const box = clear($("#cfgHistory"));
      if (!r.history.length) box.appendChild(el("div", { class: "muted", text: "Chưa có thay đổi." }));
      r.history.forEach((h) => box.appendChild(el("div", { class: "row between", style: "border-bottom:1px solid var(--line);padding:6px 0" },
        el("span", { text: "Phiên bản " + h.version + " · " + (h.updated_by || "") + " · " + dt(h.created_at) }),
        el("div", { class: "row" },
          el("button", { class: "btn sm", text: "Khôi phục vào biểu mẫu", onclick: () => { data.config = h.config; fill(h.config); toast("Đã nạp phiên bản " + h.version + " – bấm Lưu để áp dụng"); } }),
          D.isAdmin ? el("button", { class: "btn sm primary", text: "Dùng ngay", onclick: (e) => busy(e.target, async () => {
            if (!window.confirm("Dùng ngay cấu hình phiên bản " + h.version + "?")) return;
            const r = await api("PUT", "/config", h.config); data.config = r.config; fill(r.config);
            toast("Đã khôi phục phiên bản " + h.version); loadHistory();
          }) }) : null))));
    }
    loadHistory();
  }

  // ================================================================ LIÊN HỆ
  function contactEditor(container, contactId, opts) {
    opts = opts || {};
    return (async function load() {
      const r = await api("GET", "/contacts/" + contactId); const s = r.settings || {};
      clear(container);
      const f = el("form", {});
      const inp = (name, label, val, type, hint) => el("div", {}, el("label", {}, label, hint ? el("span", { class: "hint", text: " " + hint }) : null),
        type === "textarea" ? el("textarea", { name, rows: 2, text: val || "" }) : el("input", { type: type || "text", name, value: val || "" }));
      const sel = (name, label, options, val) => el("div", {}, el("label", { text: label }), el("select", { name }, ...Object.entries(options).map(([k, v]) => el("option", { value: k, text: v, selected: String(val ?? "") === k }))));
      container.appendChild(el("div", { class: "row between" }, el("div", {}, el("h2", { text: (r.contact.name || "Liên hệ #" + contactId) }),
        el("div", { class: "small muted", text: [r.contact.phone, r.contact.email].filter(Boolean).join(" · ") || "Mã liên hệ #" + contactId })),
        s.contact_id ? el("span", { class: "badge info", text: "Có cài đặt riêng" }) : el("span", { class: "badge", text: "Đang theo cài đặt chung" })));
      f.appendChild(el("div", { class: "grid g2" },
        sel("relationship", "Phân loại mối quan hệ", r.relationships, s.relationship || "default"),
        sel("ai_enabled", "AI cho liên hệ này", { "": "Theo loại quan hệ", "true": "Bật", "false": "Tắt" }, s.ai_enabled === null || s.ai_enabled === undefined ? "" : String(s.ai_enabled)),
        sel("mode", "Chế độ riêng", Object.assign({ "": "Theo cài đặt chung" }, r.modes), s.mode || ""),
        sel("memory_mode", "Bộ nhớ", { "": "Theo cài đặt chung", long: "Dài hạn", short: "Ngắn hạn", off: "Không dùng" }, s.memory_mode || ""),
        inp("display_name", "Tên gọi", s.display_name), inp("address_as", "Cách xưng hô với người này", s.address_as, "text", "vd. anh Tuấn")));
      f.appendChild(inp("style", "Phong cách giao tiếp riêng", s.style));
      f.appendChild(inp("instructions", "Chỉ dẫn riêng cho AI", s.instructions, "textarea"));
      f.appendChild(inp("notes", "Thông tin cần ghi nhớ", s.notes, "textarea"));
      f.appendChild(inp("confidential", "Thông tin KHÔNG được tiết lộ với người này", s.confidential, "textarea", "(ngăn cách bằng dấu phẩy)"));
      const scope = s.knowledge_scope || { mode: "all", document_ids: [] };
      const scopeBox = el("div", { class: scope.mode === "selected" ? "" : "hidden" }, ...r.documents.map((d) => el("label", { class: "row", style: "font-weight:400;margin:2px 0" },
        el("input", { type: "checkbox", value: d.id, checked: (scope.document_ids || []).includes(d.id), class: "scope-doc" }), d.title)));
      f.appendChild(el("div", {}, el("label", { text: "Kiến thức được phép sử dụng" }),
        el("select", { name: "scope_mode", onchange: (e) => scopeBox.classList.toggle("hidden", e.target.value !== "selected") },
          el("option", { value: "all", text: "Toàn bộ kho kiến thức", selected: scope.mode !== "selected" }), el("option", { value: "selected", text: "Chỉ các tài liệu được chọn", selected: scope.mode === "selected" })), scopeBox));
      const hrs = s.hours && s.hours.enabled;
      f.appendChild(el("label", { class: "row", style: "font-weight:400" }, el("input", { type: "checkbox", name: "hours_on", checked: !!hrs }), "Chỉ trả lời người này trong khung giờ",
        el("input", { type: "time", name: "h0", value: hrs ? ((s.hours.days || {}).mon || [["", ""]])[0][0] : "08:00", style: "max-width:120px" }), "–",
        el("input", { type: "time", name: "h1", value: hrs ? ((s.hours.days || {}).mon || [["", ""]])[0][1] : "21:00", style: "max-width:120px" })));
      const save = el("button", { class: "btn primary", type: "submit", text: "Lưu cài đặt riêng" });
      f.appendChild(el("div", { class: "row", style: "margin-top:12px" }, save,
        s.contact_id ? el("button", { class: "btn danger", type: "button", text: "Về cài đặt chung", onclick: async () => { await api("DELETE", "/contacts/" + contactId + "/settings"); toast("Đã xóa cài đặt riêng"); load(); opts.onSaved && opts.onSaved(); } }) : null));
      f.onsubmit = (e) => { e.preventDefault(); busy(save, async () => {
        const E = f.elements, ai = E.ai_enabled.value, h0 = E.h0.value, h1 = E.h1.value;
        const days = {}; ["mon", "tue", "wed", "thu", "fri", "sat", "sun"].forEach((d) => days[d] = [[h0, h1]]);
        await api("PUT", "/contacts/" + contactId, { contact_name: r.contact.name || "", relationship: E.relationship.value, display_name: E.display_name.value || null,
          address_as: E.address_as.value || null, style: E.style.value || null, instructions: E.instructions.value || null, notes: E.notes.value || null,
          confidential: E.confidential.value || null, ai_enabled: ai === "" ? null : ai === "true", mode: E.mode.value || null, memory_mode: E.memory_mode.value || null,
          knowledge_scope: { mode: E.scope_mode.value, document_ids: $$(".scope-doc:checked", f).map((x) => Number(x.value)) },
          hours: E.hours_on.checked && h0 && h1 ? { enabled: true, days } : null });
        toast("Đã lưu cài đặt riêng"); opts.onSaved && opts.onSaved(); load(); }); };
      container.appendChild(f);
      // bộ nhớ (tải lại riêng phần này để không mất thay đổi chưa lưu trong biểu mẫu)
      const mem = el("div", { style: "margin-top:16px" });
      async function renderMem() {
        const mems = (await api("GET", "/contacts/" + contactId)).memories;
        clear(mem);
        mem.appendChild(el("div", { class: "row between" }, el("h3", { text: "Bộ nhớ về liên hệ này" }),
          mems.length ? el("button", { class: "btn sm danger", type: "button", text: "Xóa toàn bộ", onclick: async () => { if (confirm("Xóa toàn bộ bộ nhớ của liên hệ này?")) { await api("DELETE", "/contacts/" + contactId + "/memories"); renderMem(); } } }) : null));
        if (!mems.length) mem.appendChild(el("div", { class: "muted small", text: "Chưa có. AI sẽ ghi nhận nhu cầu, sở thích… trong quá trình trò chuyện (nếu bật bộ nhớ)." }));
        mems.forEach((m) => mem.appendChild(el("div", { class: "row between", style: "border-bottom:1px solid var(--line);padding:6px 0" },
          el("div", { class: "grow" }, el("span", { class: "badge " + (m.source === "user_confirmed" ? "ok" : ""), text: m.source === "user_confirmed" ? "đã xác nhận" : (m.term === "short" ? "AI · ngắn hạn" : "AI ghi nhận") }), " ", m.content),
          el("span", { class: "nowrap" },
            m.source !== "user_confirmed" ? el("button", { class: "btn sm", type: "button", text: "Xác nhận", onclick: async () => { await api("PATCH", "/memories/" + m.id, { confirm: true }); renderMem(); } }) : null,
            el("button", { class: "btn sm", type: "button", text: "Sửa", onclick: async () => { const v = prompt("Sửa nội dung", m.content); if (v !== null) { await api("PATCH", "/memories/" + m.id, { content: v }); renderMem(); } } }),
            el("button", { class: "btn sm danger", type: "button", text: "Xóa", onclick: async () => { await api("DELETE", "/memories/" + m.id); renderMem(); } })))));
        const add = el("input", { type: "text", placeholder: "Thêm điều cần nhớ, vd: thích màu xanh, hay mua đệm cỡ 1m8" });
        mem.appendChild(el("div", { class: "row", style: "margin-top:8px" }, add, el("button", { class: "btn", type: "button", text: "Thêm",
          onclick: async () => { if (add.value.trim()) { await api("POST", "/contacts/" + contactId + "/memories", { kind: "note", content: add.value }); toast("Đã thêm vào bộ nhớ"); renderMem(); } } })));
      }
      await renderMem();
      container.appendChild(mem);
    })().catch((e) => { clear(container).appendChild(el("div", { class: "alert bad", text: e.message })); });
  }
  async function pageContacts() {
    const rel = {};
    async function lists() {
      const r = await api("GET", "/contacts"); Object.assign(rel, r.relationships);
      const cfgd = clear($("#cConfigured"));
      if (!r.configured.length) cfgd.appendChild(el("div", { class: "muted small", text: "Chưa có liên hệ nào được cài đặt riêng." }));
      r.configured.forEach((c) => cfgd.appendChild(el("div", { class: "row between", style: "padding:6px 0;border-bottom:1px solid var(--line)" },
        el("a", { href: "#", text: c.contact_name || ("#" + c.contact_id), onclick: (e) => { e.preventDefault(); open(c.contact_id); } }),
        el("span", {}, el("span", { class: "badge", text: rel[c.relationship] || c.relationship }), c.ai_enabled === false ? el("span", { class: "badge warn", text: "AI tắt" }) : null))));
      const rec = clear($("#cRecent"));
      if (!r.recent.length) rec.appendChild(el("div", { class: "muted small", text: "Chưa có tin nhắn nào qua AI." }));
      r.recent.forEach((c) => rec.appendChild(el("div", { class: "row between", style: "padding:4px 0" }, el("a", { href: "#", text: "Liên hệ #" + c.contact_id, onclick: (e) => { e.preventDefault(); open(c.contact_id); } }),
        el("span", { class: "small muted", text: c.n + " tin · " + dt(c.last_at) }))));
    }
    function open(id) { contactEditor($("#contactEditor"), id, { onSaved: lists }); }
    $("#btnCQ").onclick = (e) => busy(e.target, async () => {
      const r = await api("GET", "/contacts?q=" + encodeURIComponent($("#cQ").value)); const box = clear($("#cFound"));
      if (!r.found.length) box.appendChild(el("div", { class: "muted small", text: "Không tìm thấy." }));
      r.found.forEach((c) => box.appendChild(el("div", { class: "row between", style: "padding:4px 0" }, el("a", { href: "#", text: c.name || ("#" + c.contact_id), onclick: (ev) => { ev.preventDefault(); open(c.contact_id); } }),
        el("span", { class: "small muted", text: [c.phone, c.email].filter(Boolean).join(" · ") }))));
    });
    const q = new URLSearchParams(location.search).get("contact"); if (q) open(Number(q));
    lists();
  }

  // ================================================================ KIỂM THỬ
  function resultCard(title, r) {
    const oc = OUTCOME[r.outcome] || [r.outcome];
    const willDo = { sent: "AI sẽ gửi trực tiếp cho khách", draft: "AI sẽ tạo bản nháp để bạn duyệt", suggested: "AI sẽ gợi ý cho nhân viên (ghi chú nội bộ)",
      handoff: "AI sẽ chuyển hội thoại cho nhân viên", blocked: "AI sẽ không gửi nội dung này (thiếu căn cứ)", skipped: "AI sẽ không phản hồi" }[r.outcome] || "";
    const card = el("div", { class: "card" }, el("div", { class: "row between" }, el("h3", { text: title }), badge(oc)),
      el("div", { class: "alert info small", text: "Chế độ thử – không gửi cho khách thật. " + willDo + (r.reason ? " · Lý do: " + r.reason : "") }),
      r.reply ? el("div", { class: "bubble out", style: "max-width:100%", text: r.reply }) : el("div", { class: "muted", text: "(không có câu trả lời)" }));
    if (r.guard && r.guard.issues && r.guard.issues.length) card.appendChild(el("div", { class: "alert warn small" }, el("b", { text: "Kiểm tra căn cứ phát hiện: " }), r.guard.issues.map((i) => i.message).join("; ")));
    const src = el("details", { open: true }, el("summary", { text: "Nguồn kiến thức AI đã dùng (" + (r.sources || []).filter((s) => s.used).length + "/" + (r.sources || []).length + ")" }));
    (r.sources || []).forEach((s) => src.appendChild(el("div", { class: "small", style: "padding:5px 0;border-bottom:1px solid var(--line)" + (s.used ? "" : ";opacity:.6") },
      el("b", { text: "[" + s.sid + "] " }), s.used ? el("span", { class: "badge ok", text: "đã dùng" }) : null, " ", s.text.slice(0, 260), el("div", { class: "muted", text: s.document_title + (s.source_ref ? " · " + s.source_ref : "") }))));
    card.appendChild(src);
    const st = el("details", {}, el("summary", { text: "Các bước xử lý" }), el("ol", { class: "steplog" }, ...(r.steps || []).map((s) =>
      el("li", { style: s.ok ? "" : "color:var(--bad)" }, s.name + (s.detail ? " – " + s.detail : "") + " (" + s.ms + " ms)"))));
    card.appendChild(st);
    card.appendChild(el("div", { class: "small muted", text: "Token: " + r.tokens_in + " vào / " + r.tokens_out + " ra · chi phí ước tính $" + r.cost_usd }));
    return card;
  }
  async function pagePlayground() {
    let history = [], cfg = null;
    try { cfg = (await api("GET", "/config")).config; } catch (e) { toast(e.message, true); }
    $("#pgCompare").onchange = (e) => $("#pgCompareBox").classList.toggle("hidden", !e.target.checked);
    const chat = $("#pgChat");
    $("#pgReset").onclick = () => { history = []; clear(chat); clear($("#pgResult")).appendChild(el("div", { class: "card empty", text: "Đã làm mới." })); };
    $("#pgSend").onclick = (e) => busy(e.target, async () => {
      const msg = $("#pgMsg").value.trim(); if (!msg) return toast("Hãy nhập tin nhắn", true);
      const body = { message: msg, history: $("#pgKeep").checked ? history : [], mode: $("#pgMode").value || null };
      const cid = $("#pgContact").value; if (cid) body.contact_id = Number(cid);
      if ($("#pgCompare").checked && cfg) { body.draft_config = JSON.parse(JSON.stringify(cfg)); if ($("#pgStyle").value) body.draft_config.style = $("#pgStyle").value; if ($("#pgLen").value) body.draft_config.reply_length = $("#pgLen").value; }
      chat.appendChild(el("div", { class: "bubble in", text: msg }));
      const r = await api("POST", "/playground", body);
      if (r.current.reply) chat.appendChild(el("div", { class: "bubble out", text: r.current.reply }));
      history.push({ direction: "in", content: msg }); if (r.current.reply) history.push({ direction: "out", content: r.current.reply });
      if (!$("#pgKeep").checked) history = [];
      const box = clear($("#pgResult"));
      if (r.draft) box.appendChild(el("div", { class: "compare" }, resultCard("Cài đặt hiện tại", r.current), resultCard("Cài đặt thử", r.draft)));
      else box.appendChild(resultCard("Kết quả", r.current));
      $("#pgMsg").value = "";
    });
  }

  // ================================================================ NHẬT KÝ
  async function pageLogs() {
    async function stats() {
      const s = await api("GET", "/stats"); const sm = s.summary || {}; const box = clear($("#statCards"));
      const total = sm.total || 0, bo = s.by_outcome || {};
      const c = (t, v, sub) => el("div", { class: "card" }, el("div", { class: "muted small", text: t }), el("div", { style: "font-size:24px;font-weight:700", text: v }), el("div", { class: "small muted", text: sub }));
      box.appendChild(c("Tin nhắn AI xử lý (30 ngày)", total, (bo.sent || 0) + " gửi · " + (bo.draft || 0) + " nháp · " + (bo.handoff || 0) + " chuyển NV · " + (bo.blocked || 0) + " chặn"));
      box.appendChild(c("Đánh giá", (sm.good || 0) + " đúng / " + (sm.bad || 0) + " sai", (sm.edited || 0) + " câu được nhân viên sửa trước khi gửi"));
      box.appendChild(c("Hiệu năng & chi phí", Math.round((sm.avg_latency_ms || 0) / 100) / 10 + " giây", "Chi phí ước tính: $" + Number(sm.cost_usd || 0).toFixed(4)));
      const sg = await api("GET", "/suggestions"); const sb = clear($("#suggestBox"));
      sb.appendChild(el("h2", { text: "Đề xuất cập nhật kiến thức (" + sg.suggestions.length + ")" }));
      if (!sg.suggestions.length) sb.appendChild(el("div", { class: "muted small", text: "Khi đánh giá một câu trả lời là sai, bạn có thể đề xuất thông tin đúng – đề xuất sẽ hiện ở đây để duyệt." }));
      sg.suggestions.forEach((x) => sb.appendChild(el("div", { class: "row between", style: "border-bottom:1px solid var(--line);padding:6px 0" }, el("div", { class: "grow", text: x.content }),
        D.isAdmin ? el("span", { class: "nowrap" }, el("button", { class: "btn sm primary", text: "Thêm vào kiến thức", onclick: async () => { await api("POST", "/suggestions/" + x.id + "/accept"); toast("Đã thêm"); stats(); } }),
          el("button", { class: "btn sm", text: "Bỏ qua", onclick: async () => { await api("POST", "/suggestions/" + x.id + "/reject"); stats(); } })) : null)));
    }
    async function list() {
      const r = await api("GET", "/replies?outcome=" + $("#lgOutcome").value + "&rating=" + $("#lgRating").value); const box = clear($("#lgList"));
      if (!r.replies.length) box.appendChild(el("div", { class: "empty", text: "Chưa có nhật ký." }));
      r.replies.forEach((x) => {
        const d = el("details", { class: "card", style: "margin-bottom:8px" }, el("summary", {}, el("span", { class: "row", style: "display:inline-flex" }, badge(OUTCOME[x.outcome] || [x.outcome]),
          el("span", { class: "small muted", text: "Hội thoại #" + x.conversation_id + " · " + dt(x.created_at) }), x.rating === 1 ? el("span", { class: "badge ok", text: "đúng" }) : x.rating === -1 ? el("span", { class: "badge bad", text: "sai" }) : null)),
          el("div", { style: "margin:8px 0;white-space:pre-wrap", text: x.content || "" }),
          x.corrected_content ? el("div", { class: "alert ok small", text: "Nhân viên đã sửa thành: " + x.corrected_content }) : null,
          (x.guard && x.guard.issues && x.guard.issues.length) ? el("div", { class: "alert warn small", text: x.guard.issues.map((i) => i.message).join("; ") }) : null,
          el("ol", { class: "steplog" }, ...(x.steps || []).map((s) => el("li", { style: s.ok ? "" : "color:var(--bad)" }, s.name + (s.detail ? " – " + s.detail : "")))),
          el("div", { class: "small muted", text: "Nguồn: " + (x.sources || []).filter((s) => s.used).map((s) => s.document_title + " " + (s.source_ref || "")).join("; ") }));
        const note = el("textarea", { rows: 2, placeholder: "Câu trả lời đúng là… (tùy chọn – sẽ thành đề xuất cập nhật kiến thức)" });
        d.appendChild(el("div", { style: "margin-top:8px" }, note, el("div", { class: "row", style: "margin-top:6px" },
          el("button", { class: "btn sm", text: "👍 Đúng", onclick: async () => { await api("POST", "/replies/" + x.id + "/rate", { rating: 1 }); toast("Cảm ơn bạn"); list(); stats(); } }),
          el("button", { class: "btn sm danger", text: "👎 Sai", onclick: async () => { await api("POST", "/replies/" + x.id + "/rate", { rating: -1, corrected_content: note.value || null, suggest_knowledge: note.value || null }); toast("Đã ghi nhận"); list(); stats(); } }))));
        box.appendChild(d);
      });
    }
    $("#lgOutcome").onchange = list; $("#lgRating").onchange = list;
    await stats(); await list();
    if (D.isAdmin && $("#auditList")) { const a = await api("GET", "/audit"); const box = $("#auditList");
      a.items.forEach((i) => box.appendChild(el("div", { style: "padding:4px 0;border-bottom:1px solid var(--line)", text: dt(i.created_at) + " · " + i.actor + " · " + i.action }))); }
  }

  // ================================================================ GÓI
  async function pagePlan() {
    const r = await api("GET", "/plan"); const al = clear($("#planAlerts"));
    if (r.auto_paused_reason) al.appendChild(el("div", { class: "alert warn" }, "Chế độ Tự động đang tạm dừng: " + r.auto_paused_reason + " ",
      r.is_admin ? el("button", { class: "btn sm", text: "Bật lại", onclick: async () => { await api("POST", "/plan/resume-auto"); location.reload(); } }) : null));
    r.warnings.forEach((w) => al.appendChild(el("div", { class: "alert " + (w.level === "danger" ? "bad" : "warn"), text: w.message + ": " + w.label + " (" + w.used + "/" + w.limit + ")" })));
    const uc = clear($("#usageCard")); uc.appendChild(el("div", { class: "row between" }, el("h2", { text: "Gói hiện tại: " + r.plan.name }), el("span", { class: "badge info", text: r.plan.price_vnd ? money(r.plan.price_vnd) + "/tháng" : "Miễn phí" })));
    r.items.forEach((i) => uc.appendChild(el("div", { style: "margin:12px 0" }, el("div", { class: "row between small" }, el("span", { text: i.label }), el("span", { text: i.used + " / " + (i.limit ?? "∞") })),
      el("div", { class: "progress " + (i.level === "danger" ? "danger" : i.level === "warn" ? "warn" : "") }, el("i", { style: "width:" + Math.min(100, i.pct) + "%" })))));
    const pc = clear($("#plansCard")); pc.appendChild(el("h2", { text: "Các gói" }));
    const t = el("table", {}, el("thead", {}, el("tr", {}, el("th", { text: "Gói" }), el("th", { text: "Tin nhắn AI" }), el("th", { text: "Kho KT" }), el("th", { text: "Kênh" }), el("th", { text: "Giá" }))));
    const tb = el("tbody"); r.plans.forEach((p) => tb.appendChild(el("tr", {}, el("td", {}, p.name, p.code === r.plan.code ? el("span", { class: "badge ok", text: "đang dùng", style: "margin-left:6px" }) : null),
      el("td", { text: p.limits.ai_messages }), el("td", { text: p.limits.kb_mb + " MB" }), el("td", { text: p.limits.channels }), el("td", { text: p.price_vnd ? money(p.price_vnd) : "0đ" }))));
    t.appendChild(tb); pc.appendChild(el("div", { class: "table-wrap" }, t));
    pc.appendChild(el("p", { class: "small muted", text: "Nâng cấp gói: liên hệ quản trị hệ thống. Thanh toán trực tuyến thuộc giai đoạn thương mại hóa." }));
    const del = $("#btnDelete"); if (del) del.onclick = (e) => { if (confirm("Chắc chắn xóa toàn bộ dữ liệu AI?")) busy(e.target, async () => { await api("POST", "/delete-data", { confirm: $("#delConfirm").value }); toast("Đã xóa dữ liệu AI"); }); };
  }

  // ================================================================ TAB "TRỢ LÝ AI" TRONG CHATWOOT
  async function pagePanel() {
    const root = $("#panel"); let convId = null, contact = null;
    function needLogin() {
      clear(root).appendChild(el("div", { class: "card" }, el("h3", { text: "Cần đăng nhập DuyAI" }),
        el("p", { class: "small muted", text: "Đăng nhập một lần bằng tài khoản Chatwoot, sau đó bấm Tải lại." }),
        el("div", { class: "row" }, el("a", { class: "btn primary", href: D.base + "/login", target: "_blank", rel: "noopener", text: "Đăng nhập" }),
          el("button", { class: "btn", text: "Tải lại", onclick: () => location.reload() }))));
    }
    try { const s = await request("GET", D.base + "/api/sso"); CSRF = s.csrf; } catch (e) { return needLogin(); }
    async function render() {
      if (!convId || !ACC) return;
      let r; try { r = await api("GET", "/conversations/" + convId); } catch (e) { clear(root).appendChild(el("div", { class: "alert bad", text: e.message })); return; }
      clear(root);
      if (!r.tenant_active) root.appendChild(el("div", { class: "alert warn small" }, "AI chưa được kích hoạt cho tài khoản. ", el("a", { href: D.base + "/a/" + ACC + "/setup", target: "_blank", text: "Mở Thiết lập" })));
      const modes = Object.assign({ "": "Theo mặc định" }, r.modes);
      const sw = el("div", { class: "switch" }, ...Object.entries(modes).map(([k, v]) => el("button", { class: ((r.state.mode_override || "") === k) ? "on" : "", text: v,
        onclick: async () => { await api("POST", "/conversations/" + convId + "/mode", { mode: k || null }); toast("Đã đổi chế độ hội thoại"); render(); } })));
      root.appendChild(el("div", { class: "card" }, el("div", { class: "row between" }, el("h3", { text: "Chế độ AI cho hội thoại này" }), badge([r.modes[r.effective_mode] || r.effective_mode, r.effective_mode === "auto" ? "ok" : "info"])), sw,
        r.mode_note ? el("div", { class: "small muted", text: r.mode_note }) : null,
        r.ai_enabled === false ? el("div", { class: "alert warn small", text: "AI đang tắt cho liên hệ này (cài đặt riêng / loại quan hệ)." }) : null,
        r.state.takeover ? el("div", { class: "alert warn small" }, "Nhân viên đang tiếp quản – AI tạm dừng. ", r.state.takeover_reason ? "(" + r.state.takeover_reason + ") " : "",
          el("button", { class: "btn sm primary", text: "Bật lại AI", onclick: async () => { await api("POST", "/conversations/" + convId + "/takeover", { on: false }); render(); } }))
          : el("div", { class: "row", style: "margin-top:8px" }, el("button", { class: "btn sm", text: "Tôi tiếp quản (dừng AI)", onclick: async () => { await api("POST", "/conversations/" + convId + "/takeover", { on: true }); render(); } }))));
      r.drafts.forEach((d) => { const ta = el("textarea", { rows: 4, text: d.content });
        root.appendChild(el("div", { class: "card" }, el("h3", { text: "📝 Bản nháp chờ duyệt" }), ta, el("div", { class: "row", style: "margin-top:8px" },
          el("button", { class: "btn primary", text: "Gửi cho khách", onclick: (e) => busy(e.target, async () => { await api("POST", "/conversations/" + convId + "/drafts/" + d.id + "/send", { content: ta.value }); toast("Đã gửi"); render(); }) }),
          el("button", { class: "btn", text: "Bỏ", onclick: async () => { await api("POST", "/conversations/" + convId + "/drafts/" + d.id + "/discard"); render(); } })))); });
      if (r.replies.length) root.appendChild(el("details", { class: "card" }, el("summary", { text: "Hoạt động AI gần đây (" + r.replies.length + ")" }), ...r.replies.map((x) =>
        el("div", { class: "small", style: "padding:6px 0;border-bottom:1px solid var(--line)" }, badge(OUTCOME[x.outcome] || [x.outcome]), " ", dt(x.created_at), el("div", { text: (x.content || "").slice(0, 300) }),
          (x.guard && x.guard.issues && x.guard.issues.length) ? el("div", { style: "color:var(--warn)", text: x.guard.issues.map((i) => i.message).join("; ") }) : null))));
      if (r.contact && r.contact.id) {
        const box = el("div", { class: "card" }, el("div", { class: "empty", text: "Đang tải cài đặt liên hệ…" }));
        root.appendChild(el("h3", { text: "Cài đặt AI riêng cho liên hệ", style: "margin:14px 0 6px" })); root.appendChild(box);
        contactEditor(box, r.contact.id, { onSaved: render });
      }
    }
    const cwOrigin = (() => { try { return new URL(D.chatwootUrl).origin; } catch (e) { return ""; } })();
    window.addEventListener("message", (ev) => {
      if (ev.source !== window.parent) return;
      if (cwOrigin && ev.origin !== cwOrigin && ev.origin !== location.origin) return;  // chỉ nhận dữ liệu từ Chatwoot
      let data = ev.data; if (typeof data === "string") { try { data = JSON.parse(data); } catch (e) { return; } }
      if (!data || data.event !== "appContext" || !data.data) return;
      const conv = data.data.conversation || {}; contact = data.data.contact || null;
      const acc = conv.account_id || (data.data.currentAgent || {}).account_id; const id = conv.id;
      if (!id || !acc) return;
      if (id !== convId || acc !== ACC) { convId = id; ACC = acc; render(); }
    });
    window.parent.postMessage("chatwoot-dashboard-app:fetch-info", "*");
    setTimeout(() => { if (!convId) clear(root).appendChild(el("div", { class: "empty", text: "Mở tab này bên trong một hội thoại của Chatwoot." })); }, 4000);
    setInterval(() => { if (convId && document.visibilityState === "visible") render(); }, 20000);
  }

  const PAGES = { setup: pageSetup, knowledge: pageKnowledge, settings: pageSettings, contacts: pageContacts, playground: pagePlayground,
    logs: pageLogs, plan: pagePlan, panel: pagePanel };
  if (PAGES[D.page]) PAGES[D.page]().catch((e) => { if (e.message !== "401") toast(e.message, true); });
})();
