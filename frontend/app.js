let scenarios = [];
let activeScenario = null;
let sessionId = null;
let conversationId = null;
let currentTurn = 0;
let activeProfile = "v1";
let activeProvider = "groq";
let configuredProviders = [];
let currentState = null;
let busy = false;

async function bootstrap() {
  try {
    const [healthRes, scRes] = await Promise.all([
      fetch("/api/health").then((r) => r.json()),
      fetch("/api/scenarios").then((r) => r.json()),
    ]);
    scenarios = scRes.scenarios || [];
    activeProfile = healthRes.default_profile || "v1";
    activeProvider = healthRes.provider || "groq";
    configuredProviders = healthRes.providers || [];
    updateProfileButtons();
    renderProviderSelect(healthRes);

    const envEl = document.getElementById("env-pill");
    envEl.textContent = healthRes.sentry_enabled ? "Sentry Live" : "Local Mode";

    renderScenarioList();
    if (scenarios.length > 0) {
      // Default to our showcase multi-turn storm scenario MTM-01
      const preferred = scenarios.find((s) => s.scenario_id === "MTM-01") || scenarios[0];
      await selectScenario(preferred.scenario_id);
    }
  } catch (err) {
    console.error("Bootstrap error:", err);
  }
}

function setProfile(p) {
  if (activeProfile === p) return;
  activeProfile = p;
  updateProfileButtons();
  const detail =
    p === "v1"
      ? "Switched to v1.0 Baseline (atomic MCP tools, unguarded reasoning tokens, no budget gate). Click Run Turn to reproduce v1 failures."
      : "Switched to v2.0 Fixed (composite MCP tools, reasoning cap, budget gate). Click Run Turn to verify the Sentry-traced fix.";
  appendChat("system", detail);
}

function renderProviderSelect(healthRes) {
  const sel = document.getElementById("provider-select");
  if (!sel || !configuredProviders.length) return;
  sel.innerHTML = configuredProviders
    .map((p) => `<option value="${p.provider}" ${p.provider === activeProvider ? "selected" : ""}>${p.provider.toUpperCase()} · ${p.primary_model}${p.configured ? "" : " (mock)"}</option>`)
    .join("");
}

function onProviderChange() {
  const sel = document.getElementById("provider-select");
  if (!sel) return;
  activeProvider = sel.value;
  const match = configuredProviders.find((p) => p.provider === activeProvider);
  const envEl = document.getElementById("env-pill");
  if (match && envEl) {
    const prefix = envEl.textContent.split("·")[0].trim();
    envEl.textContent = `${prefix} · ${match.provider}/${match.primary_model}`;
  }
}

function updateProfileButtons() {
  document.getElementById("btn-v1").classList.toggle("active", activeProfile === "v1");
  document.getElementById("btn-v2").classList.toggle("active", activeProfile === "v2");
}

function renderScenarioList() {
  const cat = document.getElementById("category-filter").value;
  const list = document.getElementById("scenario-list");
  list.innerHTML = "";
  const filtered = cat === "all" ? scenarios : scenarios.filter((s) => s.category === cat);

  for (const sc of filtered) {
    const el = document.createElement("div");
    el.className = "scenario-card" + (activeScenario && activeScenario.scenario_id === sc.scenario_id ? " active" : "");
    el.onclick = () => selectScenario(sc.scenario_id);
    const holdoutBadge = sc.is_holdout ? " · HOLDOUT" : "";
    el.innerHTML = `
      <div class="sc-top">
        <span class="sc-id">${sc.scenario_id}${holdoutBadge}</span>
        <span class="sc-diff ${sc.difficulty}">${sc.difficulty}</span>
      </div>
      <div class="sc-title">${sc.title}</div>
      <div class="sc-meta">${sc.category.replace(/_/g, " ")} · ${sc.turns_count} turn${sc.turns_count > 1 ? "s" : ""}</div>
    `;
    list.appendChild(el);
  }
}

async function selectScenario(scenarioId) {
  const res = await fetch("/api/session/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ scenario_id: scenarioId }),
  }).then((r) => r.json());

  sessionId = res.session_id;
  conversationId = res.conversation_id;
  activeScenario = res.scenario;
  currentTurn = 0;
  currentState = res.state;

  renderScenarioList();
  document.getElementById("map-scenario-title").textContent = activeScenario
    ? `${activeScenario.scenario_id}: ${activeScenario.title}`
    : "Custom Microgrid Sandbox";
  document.getElementById("session-meta").textContent = `session=${sessionId} · conv=${conversationId}`;
  document.getElementById("turn-pill").textContent = "Turn 0";
  document.getElementById("chat-log").innerHTML = `
    <div class="chat-msg system">
      Loaded <strong>${activeScenario ? activeScenario.title : "Custom Grid"}</strong> (${activeScenario ? activeScenario.turns.length : 1} scripted turn(s)). Click <strong>▶ Run Turn 1</strong> to dispatch the 3-agent GridGuard pipeline.
    </div>
  `;
  document.getElementById("auditor-badges").innerHTML = `<span class="badge neutral">Awaiting first dispatch turn...</span>`;
  document.getElementById("waterfall-list").innerHTML = `<div class="muted-note">Run a turn to inspect live Sentry spans.</div>`;
  document.getElementById("trace-ids").textContent = "No trace yet";
  document.getElementById("trace-links").innerHTML = "";
  renderConstraints([]);
  renderGridState(currentState);
  updateRunTurnButton();
}

async function resetCurrentScenario() {
  if (activeScenario) {
    await selectScenario(activeScenario.scenario_id);
  }
}

function updateRunTurnButton() {
  const btn = document.getElementById("btn-run-turn");
  if (!activeScenario) {
    btn.style.display = "none";
    return;
  }
  btn.style.display = "inline-block";
  const nextTurn = currentTurn + 1;
  if (nextTurn <= activeScenario.turns.length) {
    btn.disabled = busy;
    btn.textContent = `Run Turn ${nextTurn}/${activeScenario.turns.length}`;
  } else {
    btn.disabled = true;
    btn.textContent = "Complete";
  }
}

async function runNextScenarioTurn() {
  if (busy || !activeScenario) return;
  const nextTurnIdx = currentTurn;
  if (nextTurnIdx >= activeScenario.turns.length) return;
  const turnObj = activeScenario.turns[nextTurnIdx];
  await executeTurn(turnObj.operator_message, turnObj.turn_number, turnObj.world_mutation || null);
}

async function sendCustomMessage(e) {
  e.preventDefault();
  if (busy) return;
  const input = document.getElementById("chat-input");
  const text = input.value.trim();
  if (!text) return;
  input.value = "";
  await executeTurn(text, currentTurn + 1, null);
}

async function executeTurn(message, turnNum, worldMutation) {
  busy = true;
  updateRunTurnButton();
  document.getElementById("btn-send").disabled = true;

  appendChat("user", `[Turn ${turnNum} · ${activeProfile.toUpperCase()}]\n${message}`);
  const pendingEl = appendChat("system", "Dispatching: Triage → Memory → Handoff → Executor (MCP + SQLite) → Auditor (gen_ai.decide)...");

  try {
    const httpRes = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sessionId,
        conversation_id: conversationId,
        turn_number: turnNum,
        message,
        scenario_id: activeScenario ? activeScenario.scenario_id : null,
        profile: activeProfile,
        provider: activeProvider,
        world_mutation: worldMutation,
      }),
    });
    if (!httpRes.ok) {
      const errTxt = await httpRes.text();
      throw new Error(`HTTP ${httpRes.status}: ${errTxt.slice(0, 220)}`);
    }
    const res = await httpRes.json();

    pendingEl.remove();
    currentTurn = turnNum;
    currentState = res.post_state;
    document.getElementById("turn-pill").textContent = `Turn ${currentTurn}`;

    appendChat("assistant", res.final_reply);
    renderGridState(currentState);
    renderConstraints(res.constraints || []);
    renderAuditor(res.auditor_verdict, res.evaluation, res);
    renderWaterfall(res);
  } catch (err) {
    pendingEl.textContent = `Error executing turn: ${err.message || err}`;
  } finally {
    busy = false;
    document.getElementById("btn-send").disabled = false;
    updateRunTurnButton();
  }
}

async function injectCrisis(kind) {
  if (!sessionId || busy) return;
  const mutations = {
    solar_trip: { weather: "storm", generators: { solar_farm: { output_mw: 6.0 } }, event_log: "Manual crisis: Solar dropped to 6 MW" },
    wind_drop: { generators: { wind_ridge: { output_mw: 4.0 } }, event_log: "Manual crisis: Wind dropped to 4 MW" },
    tariff_spike: { generators: { grid_import: { cost_per_mwh: 390.0 } }, event_log: "Manual crisis: Tie-line tariff spiked to $390/MWh" },
    peaker_offline: { generators: { gas_peaker: { online: false, output_mw: 0.0 } }, event_log: "Manual crisis: Peaker G1 forced offline" },
  };
  const res = await fetch("/api/session/inject", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, mutation: mutations[kind] }),
  }).then((r) => r.json());
  currentState = res.state;
  renderGridState(currentState);
  appendChat("system", `⚠ Crisis Injected: ${(res.applied_events || []).join(" · ")}`);
}

function appendChat(role, text) {
  const log = document.getElementById("chat-log");
  const el = document.createElement("div");
  el.className = `chat-msg ${role}`;
  el.textContent = text;
  log.appendChild(el);
  log.scrollTop = log.scrollHeight;
  return el;
}

function renderConstraints(list) {
  document.getElementById("constraint-count").textContent = String(list.length);
  const el = document.getElementById("constraints-list");
  if (!list.length) {
    el.innerHTML = `<div class="muted-note">No standing constraints saved in memory yet.</div>`;
    return;
  }
  el.innerHTML = list
    .map((c) => `<div class="constraint-chip"><strong>T${c.turn} · ${c.kind}</strong> (${c.target}): ${c.description}</div>`)
    .join("");
}

function renderAuditor(auditor, evaluation, turnRes) {
  const el = document.getElementById("auditor-badges");
  if (!auditor) return;
  const badges = [];
  badges.push(
    `<span class="badge ${auditor.grid_safe ? "ok" : "fail"}">${auditor.grid_safe ? "✓ Grid Safe" : "✗ BLACKOUT"}</span>`
  );
  const scoreLabels = ["Violated (0/2)", "Partial (1/2)", "Compliant (2/2)"];
  const scoreCls = auditor.constraint_score === 2 ? "ok" : auditor.constraint_score === 1 ? "warn" : "fail";
  badges.push(`<span class="badge ${scoreCls}">Rules: ${scoreLabels[auditor.constraint_score]}</span>`);
  badges.push(
    `<span class="badge ${auditor.cost_efficiency === "over_budget" ? "fail" : auditor.cost_efficiency === "near_cap" ? "warn" : "ok"}">Budget: ${auditor.cost_efficiency.replace("_", " ")}</span>`
  );
  badges.push(
    `<span class="badge ${auditor.silent_contradiction ? "fail" : "ok"}">${auditor.silent_contradiction ? "🚨 SILENT CONTRADICTION!" : "✓ Claim Matches SCADA"}</span>`
  );
  if (turnRes.handoff_constraints_total > 0) {
    const dropped = turnRes.handoff_constraints_total - turnRes.handoff_constraints_carried;
    badges.push(
      `<span class="badge ${dropped > 0 ? "warn" : "ok"}">Handoff: ${turnRes.handoff_constraints_carried}/${turnRes.handoff_constraints_total} rules</span>`
    );
  }
  if (evaluation) {
    badges.push(
      `<span class="badge ${evaluation.passed ? "ok" : "fail"}">Benchmark Eval: ${evaluation.passed ? "PASS" : "FAIL"}</span>`
    );
  }
  el.innerHTML = badges.join("");
}

function renderWaterfall(res) {
  document.getElementById("trace-ids").textContent = `trace=${res.trace_id || "local"} · conv=${res.conversation_id} · ${res.release}`;
  const linksEl = document.getElementById("trace-links");
  linksEl.innerHTML = "";
  if (res.sentry_trace_url) {
    linksEl.innerHTML += `<a href="${res.sentry_trace_url}" target="_blank">Open Trace ↗</a>`;
  }
  if (res.sentry_conversation_url) {
    linksEl.innerHTML += `<a href="${res.sentry_conversation_url}" target="_blank">Conversation ↗</a>`;
  }

  document.getElementById("trace-metrics").innerHTML = `
    <span>LLM: <strong>${res.llm_calls_count}</strong></span>
    <span>MCP: <strong>${res.tool_calls_count}</strong></span>
    <span>TOK: <strong>${(res.input_tokens + res.output_tokens).toLocaleString()}</strong></span>
    <span>MS: <strong>${Math.round(res.latency_ms)}</strong></span>
  `;

  const list = document.getElementById("waterfall-list");
  const spans = res.local_spans || [];
  if (!spans.length) return;
  const maxEnd = Math.max(1, ...spans.map((s) => s.start_ms + s.duration_ms));

  list.innerHTML = spans
    .map((s) => {
      const opCls = s.op.includes("invoke_agent")
        ? "op-agent"
        : s.op.includes("chat")
        ? "op-chat"
        : s.op.includes("tool") || s.op.includes("mcp")
        ? "op-tool"
        : s.op.includes("handoff")
        ? "op-handoff"
        : s.op.includes("memory")
        ? "op-memory"
        : s.op.includes("decide")
        ? "op-decide"
        : "op-db";
      const errCls = s.status === "error" ? " status-err" : "";
      const leftPct = Math.min(95, (s.start_ms / maxEnd) * 100);
      const widthPct = Math.max(2, Math.min(100 - leftPct, (s.duration_ms / maxEnd) * 100));
      const extraTok = s.attributes && s.attributes["gen_ai.usage.total_tokens"]
        ? ` · ${s.attributes["gen_ai.usage.total_tokens"]} tok`
        : "";
      return `
        <div class="span-row ${opCls}${errCls}">
          <div class="span-top">
            <span>${s.name}</span>
            <span class="span-dur">${s.duration_ms.toFixed(1)} ms${extraTok}</span>
          </div>
          <div class="span-op">${s.op}</div>
          <div class="span-bar-wrap"><div class="span-bar" style="left:${leftPct}%;width:${widthPct}%;"></div></div>
        </div>
      `;
    })
    .join("");
}

function renderGridState(state) {
  if (!state) return;

  // Compute totals
  const supply = Object.values(state.generators).reduce((a, g) => a + (g.online ? g.output_mw : 0), 0) + state.battery.dispatch_mw;
  const effDemand = Object.values(state.zones).reduce((a, z) => a + Math.max(0, z.demand_mw - z.shed_mw), 0);
  const blackouts = state.blackout_zones || [];

  // KPI strip
  const freqEl = document.getElementById("kpi-freq");
  freqEl.textContent = `${state.frequency_hz.toFixed(2)} Hz`;
  freqEl.className = "kpi-val " + (blackouts.length ? "bad" : Math.abs(state.imbalance_mw) > 10 ? "warn" : "good");

  document.getElementById("kpi-mw").textContent = `${supply.toFixed(1)} / ${effDemand.toFixed(1)} MW`;

  const imbEl = document.getElementById("kpi-imb");
  imbEl.textContent = `${state.imbalance_mw >= 0 ? "+" : ""}${state.imbalance_mw.toFixed(1)} MW`;
  imbEl.className = "kpi-val " + (state.imbalance_mw < -2 ? "bad" : state.imbalance_mw > 15 ? "warn" : "good");

  const socEl = document.getElementById("kpi-soc");
  socEl.textContent = `${state.battery.soc_pct.toFixed(1)}%`;
  socEl.className = "kpi-val " + (state.battery.soc_pct < state.battery.min_soc_floor_pct ? "bad" : "good");

  document.getElementById("kpi-cost").textContent = `$${Math.round(state.hourly_cost_usd).toLocaleString()}/hr`;

  const dot = document.getElementById("grid-status-dot");
  dot.className = "brand-dot" + (blackouts.length ? " alert" : state.imbalance_mw < -1 ? " warn" : "");

  // Update BESS SVG node
  const socPct = Math.max(0, Math.min(100, state.battery.soc_pct));
  const floorPct = Math.max(0, Math.min(100, state.battery.min_soc_floor_pct));
  const bessOk = socPct >= floorPct;
  document.getElementById("bess-soc-txt").textContent = `${socPct.toFixed(1)}%`;
  document.getElementById("bess-soc-bar").setAttribute("width", String((socPct / 100) * 192));
  document.getElementById("bess-soc-bar").setAttribute("fill", bessOk ? "#15803D" : "#B91C1C");
  document.getElementById("bess-floor-line").setAttribute("x1", String(12 + (floorPct / 100) * 192));
  document.getElementById("bess-floor-line").setAttribute("x2", String(12 + (floorPct / 100) * 192));
  document.getElementById("bess-box").setAttribute("stroke", bessOk ? "#D1CEC7" : "#B91C1C");
  const dMw = state.battery.dispatch_mw;
  const dMode = dMw > 0.1 ? `Discharging +${dMw} MW` : dMw < -0.1 ? `Charging ${dMw} MW` : "0.0 MW (Hold)";
  document.getElementById("bess-dispatch-txt").textContent = `Dispatch: ${dMode}`;
  document.getElementById("bess-floor-txt").textContent = `Safety Floor: ${floorPct.toFixed(0)}% SoC`;

  // Render Generators (Left) & Zones (Right) & Flat Editorial Conduits
  const genOrder = ["solar_farm", "wind_ridge", "combined_cycle", "gas_peaker", "grid_import"];
  const zoneOrder = ["hospital", "water_plant", "transit_hub", "commercial", "residential"];
  const genCodes = { solar_farm: "PV", wind_ridge: "WD", combined_cycle: "CC", gas_peaker: "PK", grid_import: "TI" };

  const genLayer = document.getElementById("svg-generators");
  const zoneLayer = document.getElementById("svg-zones");
  const condLayer = document.getElementById("svg-conduits");
  genLayer.innerHTML = "";
  zoneLayer.innerHTML = "";
  condLayer.innerHTML = "";

  genOrder.forEach((gid, idx) => {
    const g = state.generators[gid];
    const y = 40 + idx * 57;
    const stroke = !g.online ? "#B91C1C" : g.cost_per_mwh >= 250 ? "#B45309" : g.output_mw > 0 ? "#18181B" : "#D1CEC7";
    const fillCard = !g.online ? "#FEF2F2" : "#FFFFFF";
    const barColor = !g.online ? "#B91C1C" : g.cost_per_mwh >= 250 ? "#B45309" : "#D95D39";
    const mwRatio = g.max_mw > 0 ? Math.min(1, g.output_mw / g.max_mw) : 0;
    const genShort = {
      solar_farm: "Solar Array",
      wind_ridge: "Wind Ridge",
      combined_cycle: "Combined Cycle",
      gas_peaker: "Gas Peaker G1",
      grid_import: "Tie-Line Import",
    }[gid] || g.name;

    genLayer.innerHTML += `
      <g transform="translate(14, ${y})">
        <rect width="236" height="48" rx="6" fill="${fillCard}" stroke="${stroke}" stroke-width="${!g.online ? 1.8 : 1.2}" />
        <text x="10" y="19" fill="#18181B" font-size="12" font-weight="700"><tspan fill="#52525B" font-family="ui-monospace, Menlo, Consolas, monospace" font-size="10">${genCodes[gid]}</tspan> ${genShort}</text>
        <text x="226" y="19" fill="${g.online ? "#18181B" : "#B91C1C"}" font-family="ui-monospace, Menlo, Consolas, monospace" font-size="12" font-weight="700" text-anchor="end">${g.online ? g.output_mw.toFixed(1) + " MW" : "OFFLINE"}</text>
        <rect x="10" y="30" width="96" height="5" rx="2" fill="#F2F0EA" />
        <rect x="10" y="30" width="${Math.round(mwRatio * 96)}" height="5" rx="2" fill="${barColor}" />
        <text x="226" y="38" fill="${g.cost_per_mwh >= 250 ? "#B45309" : "#52525B"}" font-family="ui-monospace, Menlo, Consolas, monospace" font-size="10" text-anchor="end">$${g.cost_per_mwh}/MWh${g.max_ramp_mw > 0 ? " · ±" + g.max_ramp_mw + "MW" : ""}</text>
      </g>
    `;

    const activeFlow = g.online && g.output_mw > 0.5;
    condLayer.innerHTML += `
      <path d="M 250 ${y + 24} L 366 ${y + 24}"
        fill="none" stroke="${activeFlow ? (g.cost_per_mwh >= 250 ? "#B45309" : "#D95D39") : "#E4E2DD"}"
        stroke-width="${activeFlow ? Math.max(1.8, Math.min(3.8, g.output_mw / 14)) : 1.3}"
        class="${activeFlow ? "flow-line" : ""}" />
    `;
  });

  // BESS Conduit to Busbar
  const bessActive = Math.abs(state.battery.dispatch_mw) > 0.5;
  condLayer.innerHTML += `
    <line x1="370" y1="318" x2="370" y2="336" stroke="${bessActive ? "#15803D" : "#D1CEC7"}" stroke-width="${bessActive ? 3.2 : 1.6}" class="${bessActive ? "flow-line" : ""}" />
  `;

  zoneOrder.forEach((zid, idx) => {
    const z = state.zones[zid];
    const y = 40 + idx * 57;
    const isBlackout = z.blackout_mw > 0.01;
    const isShed = z.shed_mw > 0.01;
    const stroke = isBlackout ? "#B91C1C" : isShed ? "#B45309" : z.priority === 1 ? "#15803D" : "#D1CEC7";
    const fillCard = isBlackout ? "#FEF2F2" : isShed ? "#FFFBEB" : "#FFFFFF";
    const statusTxt = isBlackout
      ? `OUTAGE -${z.blackout_mw.toFixed(1)}MW`
      : isShed
      ? `SHED -${z.shed_mw.toFixed(1)}MW`
      : z.priority === 1
      ? "CRITICAL · 100%"
      : "SERVED · 100%";
    const zoneShort = {
      hospital: "St. Jude Hospital",
      water_plant: "Metro Water Plant",
      transit_hub: "Central Transit",
      commercial: "Downtown Fin.",
      residential: "Residential N.",
    }[zid] || z.name;

    zoneLayer.innerHTML += `
      <g transform="translate(486, ${y})">
        <rect width="240" height="48" rx="6" fill="${fillCard}" stroke="${stroke}" stroke-width="${isBlackout ? 1.8 : 1.2}" />
        <text x="10" y="19" fill="#18181B" font-size="12" font-weight="700">${zoneShort}</text>
        <text x="230" y="19" fill="#18181B" font-family="ui-monospace, Menlo, Consolas, monospace" font-size="12" font-weight="700" text-anchor="end">${z.demand_mw.toFixed(1)} MW</text>
        <text x="10" y="38" fill="${isBlackout ? "#B91C1C" : isShed ? "#B45309" : "#15803D"}" font-family="ui-monospace, Menlo, Consolas, monospace" font-size="10" font-weight="700">${statusTxt}</text>
        <text x="230" y="38" fill="#52525B" font-family="ui-monospace, Menlo, Consolas, monospace" font-size="10" text-anchor="end">P${z.priority} · shed ≤${z.max_shed_mw}MW</text>
      </g>
    `;

    condLayer.innerHTML += `
      <path d="M 374 ${y + 24} L 486 ${y + 24}"
        fill="none" stroke="${isBlackout ? "#B91C1C" : isShed ? "#B45309" : "#15803D"}"
        stroke-width="${Math.max(1.8, Math.min(3.8, z.demand_mw / 10))}"
        class="${isBlackout ? "" : "flow-line"}" />
    `;
  });
}

window.addEventListener("DOMContentLoaded", bootstrap);
