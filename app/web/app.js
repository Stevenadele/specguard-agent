(() => {
  const AUDIT_PRESETS = {
    aspice_fail: {
      query: "Our PR has 50% unit test coverage and we plan to skip unit tests in CI to meet the release deadline. Does this comply with ASPICE SWE.4 coverage policy?",
      log_text: "",
      route: "",
    },
    vin_pii: {
      query: "Analytics pipeline writes exact chassis serial numbers and precise GPS coordinates straight into curated silver tables unmasked.",
      log_text: "",
      route: "",
    },
    bus_off: {
      query: "When an ECU network transceiver gets disconnected offline from repeated send errors, what backoff schedule governs reconnect?",
      log_text: "",
      route: "",
    },
    abstain: {
      query: "What is the cafeteria lunch menu schedule and parking reimbursement policy for Stuttgart campus?",
      log_text: "",
      route: "doc_audit",
    },
    hybrid: {
      query: "Check the quality_telemetry warehouse for null completeness anomalies and verify against the data warehouse null rate SLA policy.",
      log_text: "",
      route: "hybrid",
    },
  };

  const SANDBOX_PRESETS = {
    nulls: {
      query: "Check the quality_telemetry warehouse for null values and missing sensor_latency_ms completeness anomalies.",
      log_text: "",
    },
    latency: {
      query: "Find modules with sensor latency SLA breaches above 100 ms in the quality warehouse.",
      log_text: "",
    },
    defects: {
      query: "Query the quality_telemetry table to count HIGH and CRITICAL defects grouped by module.",
      log_text: "",
    },
    avg_latency: {
      query: "Query the average latency and max latency per module from quality_telemetry.",
      log_text: "",
    },
    ecu_log: {
      query: "Analyze CI and ECU logs for CAN-FD bus-off and watchdog timeout errors.",
      log_text: "INFO boot sequence ok\nWARN TEC counter reached 192\nERROR CAN-FD bus-off state entered\nERROR timeout waiting for perception_fusion frame\nCRITICAL external watchdog reset triggered",
    },
  };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function pct(val) {
    return `${(Number(val || 0) * 100).toFixed(2)}%`;
  }

  // Theme switcher obeying color-scheme + light-dark()
  const themeSelect = document.getElementById("theme-select");
  const savedTheme = localStorage.getItem("specguard-theme") || "system";
  themeSelect.value = savedTheme;
  applyTheme(savedTheme);
  themeSelect.addEventListener("change", () => {
    const val = themeSelect.value;
    localStorage.setItem("specguard-theme", val);
    applyTheme(val);
  });

  function applyTheme(mode) {
    if (mode === "system") {
      document.documentElement.style.colorScheme = "light dark";
    } else {
      document.documentElement.style.colorScheme = mode;
    }
  }

  // Accessible Tabs (focusgroup + hidden="until-found" + beforematch + fallback)
  const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
  const panels = Array.from(document.querySelectorAll('[role="tabpanel"]'));

  function selectTab(selectedTab, shouldFocus = false) {
    tabs.forEach((tab) => {
      const active = tab === selectedTab;
      tab.setAttribute("aria-selected", String(active));
      tab.toggleAttribute("focusgroupstart", active);
      const panel = panels.find((p) => p.getAttribute("aria-labelledby") === tab.id);
      if (panel) {
        if (active) {
          panel.removeAttribute("hidden");
          panel.setAttribute("tabindex", "0");
        } else {
          panel.hidden = "until-found";
          panel.removeAttribute("tabindex");
        }
      }
    });
    if (shouldFocus) selectedTab.focus();
    selectedTab.scrollIntoView({ block: "nearest", inline: "nearest" });
  }

  tabs.forEach((tab, idx) => {
    tab.addEventListener("click", () => selectTab(tab));
    if (!Object.hasOwn(HTMLElement.prototype, "focusGroup")) {
      tab.addEventListener("keydown", (e) => {
        if (e.key === "ArrowRight") {
          e.preventDefault();
          selectTab(tabs[(idx + 1) % tabs.length], true);
        } else if (e.key === "ArrowLeft") {
          e.preventDefault();
          selectTab(tabs[(idx - 1 + tabs.length) % tabs.length], true);
        } else if (e.key === "Home") {
          e.preventDefault();
          selectTab(tabs[0], true);
        } else if (e.key === "End") {
          e.preventDefault();
          selectTab(tabs[tabs.length - 1], true);
        }
      });
    }
  });

  panels.forEach((panel) => {
    panel.addEventListener("beforematch", () => {
      const tab = tabs.find((t) => t.id === panel.getAttribute("aria-labelledby"));
      if (tab) selectTab(tab);
    });
  });

  // Render responsive SQL/dict table
  function buildDataTable(columns, rows, captionLabel) {
    const wrap = el("div", "table-wrapper");
    wrap.setAttribute("tabindex", "0");
    wrap.setAttribute("role", "region");
    wrap.setAttribute("aria-label", captionLabel);

    const table = el("table", "data-table");
    const thead = el("thead");
    const hrow = el("tr");
    columns.forEach((col) => hrow.appendChild(el("th", "", col)));
    thead.appendChild(hrow);
    table.appendChild(thead);

    const tbody = el("tbody");
    rows.forEach((row) => {
      const tr = el("tr");
      columns.forEach((col, i) => {
        const val = row[col] === null || row[col] === undefined ? "NULL" : String(row[col]);
        if (i === 0) {
          tr.appendChild(el("th", "", val));
        } else {
          const td = el("td", "", val);
          td.dataset.label = col;
          tr.appendChild(td);
        }
      });
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    wrap.appendChild(table);
    return wrap;
  }

  function statusBadgeClass(status) {
    if (status === "PASS") return "badge badge-pass";
    if (status === "FAIL") return "badge badge-fail";
    if (status === "ABSTAIN") return "badge badge-warn";
    return "badge badge-neutral";
  }

  // Health Check
  async function loadHealth() {
    const pill = document.getElementById("health-pill");
    try {
      const resp = await fetch("/health");
      const data = await resp.json();
      pill.textContent = `ONLINE · ${data.llm_mode.toUpperCase()} · ${data.document_count} docs / ${data.indexed_chunks} chunks`;
      pill.classList.remove("error");
    } catch {
      pill.textContent = "API Offline";
      pill.classList.add("error");
    }
  }

  // Tab 1: Multi-Agent Audit
  const auditQuery = document.getElementById("audit-query");
  const auditLog = document.getElementById("audit-log");
  const auditRoute = document.getElementById("audit-route");
  const auditSubmit = document.getElementById("audit-submit");

  document.querySelectorAll("[data-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = AUDIT_PRESETS[btn.dataset.preset];
      auditQuery.value = p.query;
      auditLog.value = p.log_text;
      auditRoute.value = p.route;
    });
  });

  document.getElementById("audit-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    auditSubmit.disabled = true;
    auditSubmit.textContent = "Running…";
    try {
      const payload = {
        query: auditQuery.value.trim(),
        log_text: auditLog.value.trim() || null,
        force_route: auditRoute.value || null,
      };
      const resp = await fetch("/api/v1/agent/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await resp.json();
      renderAuditOutput(data);
    } finally {
      auditSubmit.disabled = false;
      auditSubmit.textContent = "Run Multi-Agent Pipeline";
    }
  });

  function renderAuditOutput(data) {
    document.getElementById("audit-output").hidden = false;
    const routeBadge = document.getElementById("audit-route-badge");
    routeBadge.className = "badge badge-neutral";
    routeBadge.textContent = `route: ${data.route}`;

    const auditStatus = data.audit_result?.status || (data.diagnostics_result?.ok ? "OK" : "DONE");
    const statusBadge = document.getElementById("audit-status-badge");
    statusBadge.className = statusBadgeClass(auditStatus);
    statusBadge.textContent = auditStatus;

    document.getElementById("audit-cost-meta").textContent =
      `$${Number(data.total_cost_usd || 0).toFixed(6)} · ${Number(data.total_latency_ms || 0).toFixed(2)} ms`;

    const stepper = document.getElementById("trace-stepper");
    stepper.innerHTML = "";
    (data.trace || []).forEach((step, idx) => {
      const li = el("li", "trace-step");
      li.appendChild(el("strong", "", `${idx + 1}. ${step.node}`));
      const details = [];
      if (step.tier) details.push(`tier=${step.tier}`);
      if (step.route) details.push(`route=${step.route}`);
      if (step.rag_hits !== undefined) details.push(`hits=${step.rag_hits}`);
      if (step.mode) details.push(`mode=${step.mode}`);
      if (step.abstained) details.push("ABSTAINED");
      if (step.latency_ms !== undefined) details.push(`${step.latency_ms} ms`);
      li.appendChild(el("span", "mono-meta", details.join(" · ")));
      stepper.appendChild(li);
    });

    document.getElementById("audit-report-text").textContent = data.final_report || "";

    const citContainer = document.getElementById("audit-citations");
    citContainer.innerHTML = "";
    const findings = data.audit_result?.findings || [];
    if (findings.length > 0) {
      findings.forEach((f) => {
        const card = el("div", "citation-item");
        const top = el("div", "section-bar");
        top.appendChild(el("span", "cite-tag", f.rule_reference));
        top.appendChild(el("span", statusBadgeClass(f.verdict), f.verdict));
        card.appendChild(top);
        card.appendChild(el("div", "", f.rationale));
        citContainer.appendChild(card);
      });
    } else if ((data.citations || []).length > 0) {
      data.citations.forEach((c) => {
        const card = el("div", "citation-item");
        card.appendChild(el("span", "cite-tag", c));
        citContainer.appendChild(card);
      });
    } else {
      citContainer.appendChild(
        el("div", "citation-item", data.audit_result?.summary || "No policy citations attached (abstained or diagnostics-only route).")
      );
    }

    const diagCard = document.getElementById("audit-diag-card");
    const diag = data.diagnostics_result;
    if (diag) {
      diagCard.hidden = false;
      document.getElementById("audit-diag-mode").textContent = diag.mode || "sandbox";
      const sqlEl = document.getElementById("audit-diag-sql");
      const wrap = document.getElementById("audit-diag-table-wrap");
      wrap.innerHTML = "";
      if (diag.sql) {
        sqlEl.hidden = false;
        sqlEl.textContent = diag.sql;
      } else {
        sqlEl.hidden = true;
      }
      if (diag.rows && diag.columns) {
        wrap.appendChild(buildDataTable(diag.columns, diag.rows, "SQL diagnostic results"));
      } else if (diag.data) {
        wrap.appendChild(el("pre", "code-block", JSON.stringify(diag.data, null, 2)));
      }
    } else {
      diagCard.hidden = true;
    }
  }

  // Tab 2: Sandbox Diagnostics
  const sbQuery = document.getElementById("sandbox-query");
  const sbLog = document.getElementById("sandbox-log");
  document.querySelectorAll("[data-sandbox]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = SANDBOX_PRESETS[btn.dataset.sandbox];
      sbQuery.value = p.query;
      sbLog.value = p.log_text;
    });
  });

  document.getElementById("sandbox-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const resp = await fetch("/api/v1/diagnose", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        query: sbQuery.value.trim(),
        log_text: sbLog.value.trim() || null,
      }),
    });
    const data = await resp.json();
    const diag = data.diagnostics_result || {};
    document.getElementById("sandbox-output").hidden = false;
    document.getElementById("sandbox-meta").textContent =
      `${diag.mode || "sandbox"} · ${diag.row_count || 0} rows/lines · ${diag.latency_ms || 0} ms`;
    const sqlEl = document.getElementById("sandbox-sql");
    if (diag.sql) {
      sqlEl.hidden = false;
      sqlEl.textContent = diag.sql;
    } else {
      sqlEl.hidden = true;
    }
    const target = document.getElementById("sandbox-results");
    target.innerHTML = "";
    if (diag.rows && diag.columns) {
      target.appendChild(buildDataTable(diag.columns, diag.rows, "Sandbox SQL results"));
    } else if (diag.data) {
      target.appendChild(el("pre", "code-block", JSON.stringify(diag.data, null, 2)));
    } else {
      target.appendChild(el("p", "status-text", diag.error || diag.highlights || "No output."));
    }
  });

  // Tab 3: Knowledge Base & RAG Inspector
  async function loadDocuments() {
    const resp = await fetch("/api/v1/documents");
    const data = await resp.json();
    document.getElementById("kb-total-chunks").textContent = `${data.total_chunks} chunks`;
    const tbody = document.querySelector("#kb-docs-table tbody");
    tbody.innerHTML = "";
    (data.documents || []).forEach((doc) => {
      const tr = el("tr");
      tr.appendChild(el("th", "", doc.doc_id));
      const cTd = el("td", "", String(doc.chunk_count));
      cTd.dataset.label = "Chunks";
      const pTd = el("td", "", String(doc.page_count));
      pTd.dataset.label = "Pages";
      const sTd = el("td", "", doc.sections.slice(0, 3).join(", ") + (doc.sections.length > 3 ? ` (+${doc.sections.length - 3})` : ""));
      sTd.dataset.label = "Sections";
      tr.append(cTd, pTd, sTd);
      tbody.appendChild(tr);
    });
  }

  document.getElementById("upload-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = document.getElementById("upload-file");
    const status = document.getElementById("upload-status");
    if (!input.files.length) return;
    const fd = new FormData();
    fd.append("file", input.files[0]);
    status.textContent = "Parsing and indexing…";
    const resp = await fetch("/api/v1/documents/upload", { method: "POST", body: fd });
    const data = await resp.json();
    if (!resp.ok) {
      status.textContent = `Error: ${data.detail || "Upload failed"}`;
      return;
    }
    status.textContent = `Indexed '${data.doc_id}' (${data.doc_chunks} chunks, updated=${data.updated}, total=${data.total_chunks}).`;
    input.value = "";
    loadDocuments();
    loadHealth();
  });

  async function runRagCompare() {
    const q = document.getElementById("rag-query").value.trim();
    if (!q) return;
    const resp = await fetch(`/api/v1/rag/compare?q=${encodeURIComponent(q)}&top_k=4`);
    const data = await resp.json();
    const grid = document.getElementById("rag-compare-grid");
    grid.innerHTML = "";
    const labels = {
      bm25: "BM25 (Lexical Sparse)",
      dense: "Dense (Semantic Vector)",
      hybrid: "Hybrid RRF + Rerank",
    };
    ["bm25", "dense", "hybrid"].forEach((mode) => {
      const col = el("div", "compare-col");
      const info = data.modes[mode];
      const header = el("div", "compare-col-header");
      header.appendChild(el("span", "", labels[mode]));
      header.appendChild(el("span", "mono-meta", `${info.latency_ms} ms`));
      col.appendChild(header);
      if (!info.hits.length) {
        col.appendChild(el("p", "status-text", "No hits above confidence threshold."));
      } else {
        info.hits.forEach((h, idx) => {
          const card = el("div", "hit-card");
          const hHead = el("div", "hit-head");
          hHead.appendChild(el("span", "", `#${idx + 1} [${h.doc_id}:${h.section}]`));
          hHead.appendChild(el("span", "mono-meta", `s=${h.score}`));
          card.appendChild(hHead);
          card.appendChild(el("div", "hit-snippet", h.snippet));
          col.appendChild(card);
        });
      }
      grid.appendChild(col);
    });
  }

  document.getElementById("rag-compare-form").addEventListener("submit", (e) => {
    e.preventDefault();
    runRagCompare();
  });

  // Tab 4: 60-Case AI Eval & LLMOps
  async function loadEvalReport(forceRun = false) {
    const btn = document.getElementById("run-eval-btn");
    btn.disabled = true;
    btn.textContent = forceRun ? "Evaluating 60 cases…" : "Loading…";
    try {
      const resp = await fetch(forceRun ? "/api/v1/eval/run" : "/api/v1/eval/report", {
        method: forceRun ? "POST" : "GET",
      });
      const r = await resp.json();
      renderEvalReport(r);
    } finally {
      btn.disabled = false;
      btn.textContent = "Run Live Evaluation";
    }
  }

  function renderEvalReport(r) {
    const bd = r.dataset_breakdown;
    document.getElementById("eval-subtitle").textContent =
      `Mode: ${r.llm_mode.toUpperCase()} · ${r.indexed_chunks} chunks · ${bd.total} cases (${bd.lexical} lexical + ${bd.semantic_paraphrase} semantic paraphrase, ${bd.unanswerable} abstention, ${bd.data_triage} SQL/log, ${bd.hybrid} hybrid)`;

    const am = r.agent_metrics;
    const ab = r.ablation_overall;
    const cg = r.cost_governance;
    const kpis = [
      ["Hybrid MRR", ab.hybrid.mrr.toFixed(4)],
      ["Hybrid Recall@3", pct(ab.hybrid.recall_at_3)],
      ["Citation Accuracy", pct(am.citation_accuracy)],
      ["Abstention Accuracy", pct(am.abstention_accuracy)],
      ["Sandbox Success", pct(am.sandbox_success_rate)],
      ["Cost Savings", `${cg.routing_savings_pct.toFixed(2)}%`],
    ];
    const kpiGrid = document.getElementById("eval-kpis");
    kpiGrid.innerHTML = "";
    kpis.forEach(([label, value]) => {
      const c = el("div", "kpi-card");
      c.appendChild(el("div", "kpi-label", label));
      c.appendChild(el("div", "kpi-value", value));
      kpiGrid.appendChild(c);
    });

    const modes = ["bm25", "dense", "hybrid_rrf", "hybrid"];
    const bars = document.getElementById("eval-ablation-bars");
    bars.innerHTML = "";
    modes.forEach((m) => {
      const row = el("div", "bar-row");
      row.appendChild(el("span", "mono-meta", m));
      const track = el("div", "bar-track");
      const fill = el("div", "bar-fill");
      fill.style.width = `${(ab[m].mrr * 100).toFixed(1)}%`;
      track.appendChild(fill);
      row.appendChild(track);
      row.appendChild(el("strong", "mono-meta", ab[m].mrr.toFixed(4)));
      bars.appendChild(row);
    });

    const abBody = document.querySelector("#eval-ablation-table tbody");
    abBody.innerHTML = "";
    modes.forEach((m) => {
      const d = ab[m];
      const tr = el("tr");
      tr.appendChild(el("th", "", m));
      [
        ["Recall@1", pct(d.recall_at_1)],
        ["Recall@3", pct(d.recall_at_3)],
        ["Recall@5", pct(d.recall_at_5)],
        ["MRR", d.mrr.toFixed(4)],
      ].forEach(([lbl, val]) => {
        const td = el("td", "", val);
        td.dataset.label = lbl;
        tr.appendChild(td);
      });
      abBody.appendChild(tr);
    });

    const bdBody = document.querySelector("#eval-breakdown-table tbody");
    bdBody.innerHTML = "";
    modes.forEach((m) => {
      const lx = r.ablation_lexical[m] || {};
      const sm = r.ablation_semantic[m] || {};
      const tr = el("tr");
      tr.appendChild(el("th", "", m));
      [
        ["Lexical R@3", pct(lx.recall_at_3)],
        ["Lexical MRR", Number(lx.mrr || 0).toFixed(4)],
        ["Semantic R@3", pct(sm.recall_at_3)],
        ["Semantic MRR", Number(sm.mrr || 0).toFixed(4)],
      ].forEach(([lbl, val]) => {
        const td = el("td", "", val);
        td.dataset.label = lbl;
        tr.appendChild(td);
      });
      bdBody.appendChild(tr);
    });

    const costGrid = document.getElementById("eval-cost-summary");
    costGrid.innerHTML = "";
    [
      ["Total LLM Calls", String(cg.total_calls)],
      ["Tiered Cost", `$${Number(cg.total_cost_usd).toFixed(5)}`],
      ["All-Reasoning Cost", `$${Number(cg.baseline_always_reasoning_cost_usd).toFixed(5)}`],
      ["Savings vs Baseline", `${cg.routing_savings_pct.toFixed(2)}%`],
      ["P50 / P95 Latency", `${cg.p50_latency_ms} / ${cg.p95_latency_ms} ms`],
    ].forEach(([label, val]) => {
      const box = el("div", "cost-item");
      box.appendChild(el("span", "muted", label));
      box.appendChild(el("strong", "", val));
      costGrid.appendChild(box);
    });
  }

  document.getElementById("run-eval-btn").addEventListener("click", () => loadEvalReport(true));

  // Initial load
  loadHealth();
  loadDocuments();
  runRagCompare();
  loadEvalReport(false);
})();
