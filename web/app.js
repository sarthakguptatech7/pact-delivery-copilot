/* PACT recovery desk. The interface renders API evidence; it does not invent results. */
(() => {
  'use strict';

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const escape = value => String(value ?? '').replace(/[&<>"']/g, character => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character]));
  const text = value => value == null ? '—' : typeof value === 'object' ? JSON.stringify(value) : String(value);
  const money = value => value == null || !Number.isFinite(Number(value)) ? '—' : new Intl.NumberFormat('en-IN', {style:'currency', currency:'INR', maximumFractionDigits:0}).format(Number(value));
  const number = value => value == null || !Number.isFinite(Number(value)) ? '—' : new Intl.NumberFormat('en-IN').format(Number(value));
  const asArray = value => Array.isArray(value) ? value : [];
  const safeSummary = value => typeof value === 'string' ? value : value?.message || value?.summary || value?.detail || text(value);
  const displayLabel = value => String(value ?? '').replace(/[_-]/g, ' ').replace(/\b\w/g, character => character.toUpperCase());
  const time = value => {
    if (!value) return '—';
    const date = new Date(typeof value === 'number' && value < 100000000000 ? value * 1000 : value);
    if (Number.isNaN(date.valueOf())) return String(value);
    return new Intl.DateTimeFormat('en-IN', {timeZone:'Asia/Kolkata', day:'2-digit', month:'short', hour:'2-digit', minute:'2-digit', hour12:false}).format(date).replace(',', ' ·') + ' IST';
  };

  const app = {
    mode: 'connecting', state: null, analysis: null, plan: null, approval: null,
    execution: null, discovery: null, question: 'late_paid_orders', view: 'workspace',
    evidence: [], trace: [], audit: [], recorded: null, busy: false, toastTimer: null,
    externalAgent: null, recordedStage: 'risk'
  };

  const questions = {
    late_paid_orders: {description:'Trace the risk back to both systems before making a decision.', button:'Analyze orders'},
    rescue_under_budget: {description:'Find the recovery portfolio with the highest order value within ₹600.', button:'Find recovery options'}
  };

  async function api(path, body, timeout = 90000) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeout);
    try {
      const response = await fetch(path, {method: body === undefined ? 'GET' : 'POST', headers: body === undefined ? {'Accept':'application/json'} : {'Content-Type':'application/json','Accept':'application/json'}, body: body === undefined ? undefined : JSON.stringify(body), signal:controller.signal, cache:'no-store'});
      let data;
      try { data = await response.json(); } catch { throw new Error('The service did not return a valid JSON response.'); }
      if (!response.ok || data.ok === false) {
        const detail = data.error || data.detail || {};
        const error = new Error(detail.message || data.message || `Request failed (${response.status}).`);
        error.code = detail.code || response.status;
        throw error;
      }
      return data;
    } catch (error) {
      if (error.name === 'AbortError') throw new Error('The service is still taking longer than expected. Check the local service logs, then retry.');
      throw error;
    } finally { clearTimeout(timer); }
  }

  function notify(message, isError = false) {
    clearTimeout(app.toastTimer);
    const toast = $('#status-toast');
    toast.textContent = message;
    toast.classList.toggle('error', isError);
    toast.setAttribute('role', isError ? 'alert' : 'status');
    toast.hidden = false;
    app.toastTimer = setTimeout(() => { toast.hidden = true; }, isError ? 12000 : 7000);
  }

  async function task(button, label, operation) {
    if (app.busy) return;
    app.busy = true;
    const original = button?.innerHTML;
    $$('button[data-question], #analyze-button, #discover-button, #registry-discover-button, #review-portfolio-button, #reset-button, .row-button').forEach(item => { item.disabled = true; });
    if (button) { button.disabled = true; button.classList.add('loading'); button.textContent = label; }
    try { await operation(); }
    catch (error) { notify(error.message || 'The operation could not be completed.', true); }
    finally {
      app.busy = false;
      if (button?.isConnected) { button.innerHTML = original; button.classList.remove('loading'); button.disabled = false; }
      if (app.discovery) {
        $('#discover-button').innerHTML = 'Carrier capability discovered <svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="m4 10 4 4 8-8"/></svg>';
        $('#registry-discover-button').innerHTML = 'Registry updated <svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="m4 10 4 4 8-8"/></svg>';
      }
      setActionAvailability();
    }
  }

  function setActionAvailability() {
    const live = app.mode === 'live';
    const ready = live || app.mode === 'recorded';
    $('#analyze-button').disabled = !ready || app.busy;
    $$('[data-question]').forEach(button => { button.disabled = !ready || app.busy; });
    $('#discover-button').disabled = !live || app.busy || !!app.discovery || app.state?.discoveryAvailable === false;
    $('#registry-discover-button').disabled = !live || app.busy || !!app.discovery || app.state?.discoveryAvailable === false;
    $('#reset-button').disabled = !live || app.busy;
    $('#review-portfolio-button').disabled = !app.analysis || app.busy;
    $$('.row-button').forEach(button => { button.disabled = app.busy; });
    const approve = $('#approve-button');
    if (approve) approve.disabled = !live || app.busy || !$('#approve-checkbox')?.checked || app.plan?.eligible === false;
    const execute = $('#execute-button');
    if (execute) execute.disabled = !live || app.busy || !app.approval;
    $('#export-button').disabled = !app.state && !app.recorded;
  }

  function setMode(mode) {
    app.mode = mode;
    const badge = $('#mode-badge');
    badge.className = `mode-badge ${mode === 'live' ? 'live' : mode === 'recorded' ? 'recorded' : ''}`;
    badge.textContent = mode === 'live' ? 'Live MCP · seeded scenario' : mode === 'recorded' ? 'Recorded run' : mode === 'connecting' ? 'Connecting' : 'Services unavailable';
    $('#connection-dot').classList.toggle('connected', mode === 'live');
    const banner = $('#connection-banner');
    banner.classList.remove('live-notice');
    if (mode === 'recorded') {
      banner.hidden = false;
      banner.innerHTML = '<div><strong>Recorded run.</strong> Explore captured results from the working local system. No live action is performed here.<div id="recorded-stages" class="recorded-stages"></div></div><button id="reconnect-button">Retry live connection</button>';
    } else if (mode === 'unavailable') {
      banner.hidden = false;
      banner.innerHTML = '<span><strong>The local services are not connected.</strong> No verified recording was found. Start the PACT server to run the demonstration.</span><button id="reconnect-button">Retry connection</button>';
    } else { banner.hidden = true; }
    $('#reconnect-button')?.addEventListener('click', initialize);
    $('#evidence-source-label').textContent = mode === 'recorded' ? 'Recorded tool results' : app.analysis ? 'Live tool results' : 'Awaiting run';
    setActionAvailability();
  }

  function normalizeState(response) {
    return response.state && typeof response.state === 'object' ? response.state : response;
  }

  function absorbState(response) {
    app.state = normalizeState(response);
    if (app.state.audit) app.audit = asArray(app.state.audit);
    if (app.state.externalAgent) app.externalAgent = app.state.externalAgent;
    const scenario = app.state.scenario || {};
    if (scenario.clock || scenario.asOf || scenario.as_of) $('#scenario-clock').textContent = time(scenario.clock || scenario.asOf || scenario.as_of);
    const systems = asArray(app.state.systems);
    for (const systemName of ['orders','fulfillment']) {
      const system = systems.find(item => String(item.id || item.name || item.label).toLowerCase().includes(systemName));
      const statusElement = $(`#${systemName}-status`);
      const status = app.mode === 'recorded' ? 'Recorded' : system?.status || (app.mode === 'live' ? 'connected' : 'connecting');
      statusElement.textContent = displayLabel(status);
      statusElement.classList.toggle('connected', ['connected','healthy','ready','running','ok'].includes(String(status).toLowerCase()));
    }
    renderRegistry();
    renderAudit();
    renderAgentVerification();
    if (app.state.discoveryAvailable === false && !app.discovery) {
      $('#discover-button').innerHTML = 'Carrier alerts available <svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="m4 10 4 4 8-8"/></svg>';
      $('#registry-discover-button').innerHTML = 'Carrier capability available <svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="m4 10 4 4 8-8"/></svg>';
      $('#discovery-description').textContent = 'The carrier-alert endpoint is already in the current tool registry. The recovery query will use this signal.';
      $('#discovery-note').textContent = 'Current registry includes the carrier capability';
    }
  }

  async function refreshState() {
    if (app.mode !== 'live') return;
    absorbState(await api('/api/state', undefined, 30000));
  }

  function selectView(view, focus = false) {
    if (!['workspace','evidence','tools','audit'].includes(view)) return;
    app.view = view;
    $$('.view').forEach(section => { section.hidden = section.id !== `view-${view}`; section.classList.toggle('active', !section.hidden); });
    $$('.nav-link').forEach(button => {
      const selected = button.dataset.view === view;
      button.classList.toggle('active', selected);
      if (selected) button.setAttribute('aria-current','page'); else button.removeAttribute('aria-current');
    });
    $('#breadcrumb-view').textContent = {workspace:'Recovery desk',evidence:'Evidence',tools:'Tool registry',audit:'Audit trail'}[view];
    if (focus) { window.scrollTo({top:0,behavior:'smooth'}); $('#main').focus({preventScroll:true}); }
  }

  function selectQuestion(question) {
    if (!questions[question]) return;
    app.question = question;
    $$('[data-question]').forEach(button => {
      const selected = button.dataset.question === question;
      button.classList.toggle('selected', selected);
      button.setAttribute('aria-pressed', String(selected));
    });
    $('#question-description').textContent = questions[question].description;
    $('#analyze-button').innerHTML = `<span>${app.mode === 'recorded' ? 'View recorded analysis' : questions[question].button}</span><svg viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M3 10h13M11 5l5 5-5 5"/></svg>`;
  }

  function absorbAnalysis(response) {
    app.analysis = response.analysis || response;
    app.evidence = asArray(app.analysis.evidence);
    app.trace = asArray(app.analysis.trace);
    if (app.analysis.audit) app.audit = asArray(app.analysis.audit);
    app.plan = null; app.approval = null; app.execution = null;
    renderAnalysis(); renderPlan(); renderEvidence(); renderAudit();
    $('#queue-footnote').textContent = 'Fictional orders · No customer data or payment execution';
  }

  function recordedAnalysis(question) {
    const record = app.recorded || {};
    const direct = record.analyses?.[question] || record[question] || record.queries?.[question];
    if (direct) return direct.response || direct.result || direct;
    const stageRun = question === 'late_paid_orders' ? record.runs?.q1 : ['afterDiscovery','completed'].includes(app.recordedStage) ? record.runs?.refreshed || record.runs?.q2 : record.runs?.q2;
    if (stageRun) return stageRun.analysis || stageRun.response || stageRun.result || stageRun;
    const entries = asArray(record.analyses || record.runs || record.sessions);
    const found = entries.find(item => (item.question || item.request?.question) === question);
    if (found) return found.response || found.result || found;
    if (record.analysis && (record.analysis.question === question || !record.analysis.question)) return record.analysis;
    if (record.state?.analysis && (record.state.analysis.question === question || !record.state.analysis.question)) return record.state.analysis;
    return null;
  }

  async function analyze() {
    await task($('#analyze-button'), app.mode === 'recorded' ? 'Opening recorded evidence' : 'Joining both systems', async () => {
      let response;
      if (app.mode === 'recorded') {
        response = recordedAnalysis(app.question);
        if (!response) throw new Error('This question has no verified result in the recorded session. Connect the local services to run it.');
      } else { response = await api('/api/analyze', {question:app.question,budget:600}); }
      absorbAnalysis(response);
      await refreshState();
      notify(app.mode === 'recorded' ? 'Verified recorded analysis loaded. No live action was performed.' : 'Analysis complete. The queue and evidence are ready to review.');
    });
    selectQuestion(app.question);
  }

  function orderId(order) { return String(order.id || order.order_id || order.orderId || ''); }
  function orderValue(order) { return order.total ?? order.value_inr ?? order.value ?? order.amount; }
  function renderAnalysis() {
    const analysis = app.analysis;
    if (!analysis) return;
    const metrics = analysis.metrics || {};
    const allOrders = asArray(analysis.orders);
    const orders = allOrders.filter(order => typeof order.risk !== 'boolean' || order.risk);
    $('#metric-risk').textContent = number(metrics.atRiskCount ?? metrics.at_risk_count ?? orders.length);
    $('#metric-revenue').textContent = money(metrics.revenueAtRisk ?? metrics.revenue_at_risk);
    $('#metric-budget').textContent = money(metrics.budget ?? 600);
    $('#metric-cost').textContent = money(metrics.estimatedCost ?? metrics.estimated_cost);
    const rescuable = metrics.rescuableCount ?? metrics.rescuable_count;
    $('#metric-risk-note').textContent = 'Paid orders with a late fulfillment ETA';
    $('#metric-cost-note').textContent = rescuable == null ? 'Computed from available recovery routes' : `${number(rescuable)} ${Number(rescuable) === 1 ? 'order' : 'orders'} in the recommended portfolio`;
    $('#order-count').textContent = `${orders.length} ${orders.length === 1 ? 'order' : 'orders'}`;
    $('#orders-subtitle').textContent = app.question === 'rescue_under_budget' ? 'The recommended portfolio maximizes rescued order value.' : 'Paid promises checked against fulfillment evidence.';
    const answer = $('#analysis-answer');
    answer.textContent = safeSummary(analysis.answer || '');
    answer.hidden = !analysis.answer;
    $('#review-portfolio-button').hidden = app.question !== 'rescue_under_budget' || !orders.length;
    if (!orders.length) {
      $('#orders-body').innerHTML = '<tr><td colspan="4"><div class="empty-state"><strong>No at-risk orders in this result.</strong><p>Review the source evidence for the query outcome.</p></div></td></tr>';
      return;
    }
    $('#orders-body').innerHTML = orders.map(order => {
      const id = orderId(order);
      const recovery = order.recovery || {};
      const blocked = recovery.eligible === false;
      const recovered = ['recovery_booked','recovered','committed'].includes(order.status);
      const risk = typeof order.risk === 'boolean' ? (order.risk ? 'Promise at risk' : recovered ? 'Recovery booked' : 'On time') : typeof order.risk === 'object' ? safeSummary(order.risk) : order.risk || (recovered ? 'Recovered' : 'Promise at risk');
      const promise = order.promiseAt || order.promised_at || order.promise_at;
      const recoveryLabel = blocked ? 'Outside the recommended portfolio' : recovery.action || order.reason || 'Inspect source records';
      return `<tr data-order-id="${escape(id)}" class="${asArray(app.plan?.orderIds).includes(id) || app.plan?.orderId === id ? 'selected-order' : ''}"><td><div class="order-title">${escape(id)}</div><div class="order-sub">${escape(order.customer || order.customer_name || order.city || '')}</div><div class="order-sub order-amount">${escape(money(orderValue(order)))}</div></td><td><span class="promise-time">${escape(time(promise))}</span><span class="promise-label">${escape(order.city || 'Delivery promise')}</span></td><td><span class="risk-tag ${recovered ? 'safe' : ''}"><span class="tiny-dot"></span>${escape(displayLabel(risk))}</span><div class="risk-detail">${escape(recoveryLabel)}${recovery.cost != null && !blocked ? ` · ${escape(money(recovery.cost))}` : ''}</div></td><td class="align-right"><button class="row-button" data-plan-order="${escape(id)}" aria-label="Review recovery for ${escape(id)}">${blocked ? 'Inspect' : 'Review'} <svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M5 15 15 5M5 5h10v10"/></svg></button></td></tr>`;
    }).join('');
    $$('[data-plan-order]').forEach(button => button.addEventListener('click', () => createPlan(button.dataset.planOrder, button)));
    $('#evidence-source-label').textContent = app.mode === 'recorded' ? 'Recorded tool results' : 'Live tool results';
  }

  function evidenceSystem(entry) {
    const value = String(entry.system || entry.service || entry.source || '').toLowerCase();
    if (value.includes('order') && value.includes('fulfill')) return 'Orders × Fulfillment';
    return value.includes('fulfill') ? 'Fulfillment' : value.includes('order') ? 'Orders' : displayLabel(value || 'Source');
  }

  function evidenceSummary(entry) { return safeSummary(entry.summary || entry.detail || entry.reason || entry.value || entry.result || 'Source result available in the trace.'); }

  function renderEvidence() {
    $('#evidence-count').textContent = String(app.evidence.length);
    const preview = app.evidence.slice(0,3);
    $('#evidence-preview-list').innerHTML = preview.length ? preview.map(entry => `<div class="evidence-row"><span class="source-tag ${evidenceSystem(entry) === 'Fulfillment' ? 'fulfillment' : ''}">${escape(evidenceSystem(entry))}</span><div><strong>${escape(entry.orderId || entry.order_id || entry.tool || 'Source record')}</strong><p>${escape(evidenceSummary(entry))}</p></div></div>`).join('') : '<p class="muted">Tool-level provenance appears here after analysis.</p>';
    $('#full-evidence').innerHTML = app.evidence.length ? app.evidence.map(entry => `<article class="evidence-record"><div class="evidence-record-heading"><span class="source-tag ${evidenceSystem(entry) === 'Fulfillment' ? 'fulfillment' : ''}">${escape(evidenceSystem(entry))}</span><strong>${escape(entry.orderId || entry.order_id || 'Source record')}</strong></div><p>${escape(evidenceSummary(entry))}</p>${entry.tool ? `<code>${escape(entry.tool)}</code>` : ''}</article>`).join('') : '<div class="blank-panel"><strong>No analysis yet.</strong><p>Run one of the operational questions to inspect its source evidence.</p></div>';
    $('#tool-trace').innerHTML = app.trace.length ? app.trace.map((entry,index) => {
      const tool = entry.tool || entry.name || entry.method || entry.action || 'MCP tool call';
      const detail = entry.summary || entry.description || entry.message || entry.intent || entry.status || entry.system || '';
      const duration = entry.durationMs ?? entry.elapsedMs;
      return `<div class="trace-entry"><span class="trace-index">${index+1}</span><div><span class="trace-name">${escape(tool)}</span><p>${escape(safeSummary(detail))}${duration != null ? ` · ${escape(number(duration))} ms` : ''}</p><details><summary>Inspect captured call</summary><pre>${escape(JSON.stringify(entry,null,2))}</pre></details></div></div>`;
    }).join('') : '<p class="muted pad">No captured MCP calls are available for this result.</p>';
  }

  function findRecordedPlan(id) {
    const plans = asArray(app.recorded?.plans).map(item => item.plan || item);
    if (app.recorded?.plan) plans.push(app.recorded.plan.plan || app.recorded.plan);
    for (const candidate of [app.recorded?.runs?.plan,app.recorded?.states?.plan?.plan,app.recorded?.states?.afterDiscovery?.plan]) {
      if (candidate) plans.push(candidate.plan || candidate);
    }
    if (!id) return plans.find(plan => asArray(plan.orderIds).length > 1) || plans[0];
    return plans.find(plan => plan.orderId === id || plan.order_id === id || asArray(plan.orderIds).includes(id));
  }

  async function createPlan(id, button = $('#review-portfolio-button')) {
    await task(button, 'Preparing plan', async () => {
      let response;
      if (app.mode === 'recorded') {
        const plan = findRecordedPlan(id);
        if (!plan) throw new Error('No verified plan for this selection was captured. Live services are required to prepare a new plan.');
        response = {plan};
      } else { response = await api('/api/plan', {...(id ? {order_id:id} : {}),budget:600}); }
      app.plan = response.plan || response;
      app.approval = null; app.execution = null;
      if (response.audit) app.audit = asArray(response.audit);
      renderPlan(); renderAnalysis(); renderAudit();
      await refreshState();
      notify(app.mode === 'recorded' ? 'Captured plan opened for inspection. Live approval is disabled.' : 'Recovery plan prepared. Review every change and its fingerprint before approval.');
      if (window.innerWidth < 891) $('#plan-heading').scrollIntoView({behavior:'smooth',block:'start'});
    });
  }

  function stateDiff(before, after) {
    if (before == null && after == null) return '';
    if (Array.isArray(before?.orders) && Array.isArray(after?.orders)) {
      return `<div class="state-diff"><div class="diff-heading">EXACT PROPOSED CHANGES</div>${after.orders.map(order => {
        const prior = before.orders.find(item => item.order_id === order.order_id) || {};
        return `<div class="diff-row"><span><span class="diff-key">${escape(order.order_id)}</span>${escape(displayLabel(prior.status || 'Current state'))}</span><span class="diff-arrow"><svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M3 10h13M11 5l5 5-5 5"/></svg></span><span><span class="diff-key">${escape(order.route_id || 'Recovery route')}</span>${escape(displayLabel(order.status))}</span></div>`;
      }).join('')}<details class="exact-records"><summary>Inspect exact source records</summary><pre>${escape(JSON.stringify({before,after},null,2))}</pre></details></div>`;
    }
    if (Array.isArray(before) || Array.isArray(after)) {
      return `<details class="state-diff"><summary class="diff-heading">Exact before / after records</summary><div class="diff-row"><span><span class="diff-key">Before</span>${escape(JSON.stringify(before,null,2))}</span><span class="diff-arrow"><svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M3 10h13M11 5l5 5-5 5"/></svg></span><span><span class="diff-key">After</span>${escape(JSON.stringify(after,null,2))}</span></div></details>`;
    }
    const oldState = before && typeof before === 'object' ? before : {state:before};
    const newState = after && typeof after === 'object' ? after : {state:after};
    const keys = [...new Set([...Object.keys(oldState),...Object.keys(newState)])].filter(key => !['hash','createdAt'].includes(key));
    return `<div class="state-diff"><div class="diff-heading">EXACT PROPOSED CHANGES</div>${keys.map(key => `<div class="diff-row"><span><span class="diff-key">${escape(displayLabel(key))}</span>${escape(text(oldState[key]))}</span><span class="diff-arrow"><svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M3 10h13M11 5l5 5-5 5"/></svg></span><span><span class="diff-key">After</span>${escape(text(newState[key]))}</span></div>`).join('')}</div>`;
  }

  function stepLabel(step) {
    if (typeof step === 'string') return escape(step);
    const title = step.label || step.action || step.tool || step.name || 'Recovery step';
    const detail = step.detail || step.description || step.orderId || step.order_id;
    return `<span><strong>${escape(displayLabel(title))}</strong>${detail ? `<br>${escape(safeSummary(detail))}` : ''}</span>`;
  }

  function renderExecution() {
    const execution = app.execution;
    if (!execution) return '';
    const status = String(execution.status || '').toLowerCase();
    const compensated = /rolled.?back|compensated|released/.test(status);
    const failed = !compensated && /failed|error|blocked|manual|attention|partial/.test(status);
    const title = compensated ? 'Failure contained. Reservation released.' : failed ? 'Execution needs attention.' : 'Recovery completed.';
    return `<div class="execution-result ${compensated ? 'compensated' : failed ? 'failed' : ''}" role="status"><strong>${escape(title)}</strong><p>${escape(execution.message || execution.summary || displayLabel(status))}</p>${execution.compensationVerified === true ? '<p class="verification-line"><svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="m4 10 4 4 8-8"/></svg> Readback verified: order state and stock restored.</p>' : ''}${asArray(execution.completedOrderIds).length ? `<p class="verification-line">Booked and committed: ${execution.completedOrderIds.map(escape).join(', ')}</p>` : ''}${asArray(execution.steps).length ? `<div class="execution-steps">${asArray(execution.steps).map(step => `<div>${escape(typeof step === 'string' ? step : `${step.orderId || ''} ${displayLabel(step.label || step.action || step.message || '')}`)}</div>`).join('')}</div>` : ''}</div>`;
  }

  function renderPlan() {
    const plan = app.plan;
    if (!plan) {
      $('#plan-status').textContent = 'No plan'; $('#plan-status').className = 'small-pill';
      $('#plan-content').innerHTML = '<div class="plan-empty"><div class="plan-empty-icon"><svg viewBox="0 0 32 32" fill="none" aria-hidden="true"><path d="M10 7H6v21h20V7h-4M12 4h8v6h-8zM11 16l3 3 7-7M11 23h10"/></svg></div><h3>A clear plan.<br>An explicit approval.</h3><p>Select an order to see its recovery cost, exact changes and source evidence.</p><div class="plan-principles"><span><svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="m4 10 4 4 8-8"/></svg> Budget checked</span><span><svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="m4 10 4 4 8-8"/></svg> Approval bound to plan</span><span><svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="m4 10 4 4 8-8"/></svg> Compensation on failure</span></div></div>';
      return;
    }
    const hash = plan.hash || plan.planHash || plan.plan_hash || '';
    const ids = asArray(plan.orderIds).length ? plan.orderIds : [plan.orderId || plan.order_id].filter(Boolean);
    const status = app.execution ? displayLabel(app.execution.status) : app.approval ? 'Approved' : plan.eligible === false ? 'Blocked' : 'Review required';
    const statusElement = $('#plan-status'); statusElement.textContent = status; statusElement.className = `small-pill ${app.approval || app.execution ? 'blue' : 'warn'}`;
    const warnings = asArray(plan.warnings);
    $('#plan-content').innerHTML = `<div class="plan-details">${renderExecution()}<div class="plan-order-heading"><strong>${ids.length > 1 ? `${ids.length} orders · one recovery plan` : escape(ids[0] || 'Recovery plan')}</strong><span>${escape(money(plan.cost))}</span></div><p class="plan-summary">${escape(plan.summary || 'Review the exact recovery steps before approving.')}</p>${ids.length > 1 ? `<p class="plan-order-ids">${ids.map(escape).join(' · ')}</p>` : ''}<div class="plan-cost"><span>Total recovery cost</span><strong>${escape(money(plan.cost))}</strong></div>${asArray(plan.steps).length ? `<ol class="plan-steps">${asArray(plan.steps).map(step => `<li>${stepLabel(step)}</li>`).join('')}</ol>` : ''}${stateDiff(plan.before,plan.after)}${warnings.length ? `<details class="plan-constraints"><summary>${warnings.length} guardrails active</summary>${warnings.map(warning => `<div class="plan-warning">${escape(safeSummary(warning))}</div>`).join('')}</details>` : ''}<div class="hash-block">PLAN FINGERPRINT · APPROVAL IS BOUND TO THIS EXACT PLAN<code>${escape(hash || 'No fingerprint returned — approval unavailable')}</code></div>${app.mode === 'recorded' ? '<div class="plan-warning">Recorded plan. This view cannot approve or execute a new action.</div>' : app.execution ? '<p class="plan-action-note">This approval has been consumed. Prepare a new plan for any further action.</p>' : app.approval ? `<div class="approval-receipt"><span><svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="m4 10 4 4 8-8"/></svg> Exact plan approved</span><code>${escape(app.approval.id || app.approval.approval_id || '')}</code></div><button class="button primary full-width" id="execute-button">Execute approved recovery <svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M3 10h13M11 5l5 5-5 5"/></svg></button><p class="plan-action-note">Execution checks the source versions again before writing.</p><details class="failure-drill"><summary>Failure drill</summary><label class="approval-checkbox"><input type="checkbox" id="failure-checkbox"><span>Inject failure after stock reservation</span></label><p>This deliberately tests a real reservation and compensating release in the fictional services.</p></details>` : `<label class="approval-checkbox"><input type="checkbox" id="approve-checkbox" ${plan.eligible === false || !hash ? 'disabled' : ''}><span>I reviewed the orders, cost and exact changes. I approve this plan.</span></label><button class="button primary full-width" id="approve-button" disabled>Approve exact plan <svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M3 10h13M11 5l5 5-5 5"/></svg></button><p class="plan-action-note">Approval is required before either system changes.</p>`}</div>`;
    $('#approve-checkbox')?.addEventListener('change', setActionAvailability);
    $('#approve-button')?.addEventListener('click', approvePlan);
    $('#execute-button')?.addEventListener('click', executePlan);
    setActionAvailability();
  }

  async function approvePlan() {
    if (!app.plan || !$('#approve-checkbox')?.checked || app.mode !== 'live') return;
    await task($('#approve-button'), 'Binding approval', async () => {
      const response = await api('/api/approve', {plan_id:app.plan.id,plan_hash:app.plan.hash || app.plan.planHash || app.plan.plan_hash,confirmed:true});
      app.approval = response.approval || response.receipt || {id:response.approval_id};
      if (!app.approval.id && !app.approval.approval_id) throw new Error('The service did not return an approval receipt. Execution remains locked.');
      if (response.audit) app.audit = asArray(response.audit);
      renderPlan(); renderAudit(); await refreshState();
      notify('Approval recorded for this exact plan. Execution is ready.');
    });
  }

  async function executePlan() {
    if (!app.plan || !app.approval || app.mode !== 'live') return;
    const injectFailure = !!$('#failure-checkbox')?.checked;
    await task($('#execute-button'), injectFailure ? 'Running failure drill' : 'Executing recovery', async () => {
      const response = await api('/api/execute', {plan_id:app.plan.id,approval_id:app.approval.id || app.approval.approval_id,...(injectFailure ? {failAfterStep:1} : {})});
      app.execution = response.execution || response;
      app.approval = null;
      if (response.audit) app.audit = asArray(response.audit);
      if (response.state) absorbState(response.state);
      if (response.trace || app.execution.trace) app.trace.push(...asArray(response.trace || app.execution.trace));
      renderPlan(); renderEvidence(); renderAudit(); await refreshState();
      $('#queue-footnote').textContent = 'Analysis snapshot before execution · Analyze again for the latest queue';
      notify(app.execution.message || (injectFailure ? 'Failure drill complete. Inspect the compensation evidence.' : 'Recovery executed. Inspect the audit trail for exact outcomes.'));
    });
  }

  function registryEntries() {
    const registry = app.state?.toolRegistry || app.state?.tool_registry || app.recorded?.toolRegistry || [];
    if (Array.isArray(registry)) return registry;
    if (registry && typeof registry === 'object') return Object.entries(registry).flatMap(([system,tools]) => asArray(tools?.tools || tools).map(tool => ({...tool,system:tool.system || system})));
    return [];
  }

  function renderRegistry() {
    const tools = registryEntries();
    $('#tools-count').textContent = String(tools.length || '—');
    $('#registry-tool-count').textContent = `${tools.length} ${tools.length === 1 ? 'tool' : 'tools'}`;
    $('#registry-list').innerHTML = tools.length ? tools.map(tool => {
      const system = evidenceSystem(tool);
      const newTool = tool.isNew || asArray(app.discovery?.addedTools).some(item => (item.name || item.tool) === (tool.name || tool.tool));
      return `<article class="registry-tool"><span class="system-icon ${system === 'Fulfillment' ? 'fulfillment-icon' : 'order-icon'}">${system === 'Fulfillment' ? 'F' : 'O'}</span><div><span class="registry-tool-name">${escape(tool.name || tool.tool || tool.id)}${newTool ? '<span class="registry-tool-new">NEW</span>' : ''}</span><p>${escape(tool.description || tool.summary || 'Generated from the service endpoint.')}</p><span class="source-tag ${system === 'Fulfillment' ? 'fulfillment' : ''}">${escape(system)}</span>${tool.method || tool.path ? `<span class="endpoint-label">${escape([tool.method,tool.path].filter(Boolean).join(' '))}</span>` : ''}</div></article>`;
    }).join('') : '<div class="blank-panel"><strong>No tool registry loaded.</strong><p>The live service or verified recording supplies this registry.</p></div>';
  }

  async function discover() {
    if (app.mode !== 'live') return;
    const button = app.view === 'tools' ? $('#registry-discover-button') : $('#discover-button');
    await task(button,'Discovering new capability',async () => {
      const response = await api('/api/discover',{confirmed:true},150000);
      app.discovery = response.discovery || response;
      app.plan = null; app.approval = null; app.execution = null;
      if (response.state) absorbState(response.state); else await refreshState();
      if (app.discovery.trace) app.trace.push(...asArray(app.discovery.trace));
      renderDiscovery(); renderRegistry(); renderEvidence(); renderAudit(); renderPlan();
      notify('Discovery completed. Re-run the recovery query to account for the carrier signal.');
      selectView('tools',true);
    });
  }

  function renderDiscovery() {
    if (!app.discovery) return;
    const discovery = app.discovery;
    $('#discovery-description').textContent = 'The carrier capability is now in the registry. Re-analyze the orders to account for the newly available signal.';
    $('#discover-button').innerHTML = 'Carrier capability discovered <svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="m4 10 4 4 8-8"/></svg>';
    $('#registry-discover-button').innerHTML = 'Registry updated <svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="m4 10 4 4 8-8"/></svg>';
    $('#discovery-note').textContent = app.mode === 'recorded' ? 'Discovery captured in the verified run' : 'Synapse discovery receipt is available';
    $('#discovery-results').hidden = false;
    $('#discovery-results-content').innerHTML = `<p>${escape(discovery.message || displayLabel(discovery.status || 'Discovery complete'))}</p><h3>Added tools</h3><ul>${asArray(discovery.addedTools).map(tool => `<li><code>${escape(tool.name || tool.tool || tool)}</code>${tool.description ? ` — ${escape(tool.description)}` : ''}</li>`).join('') || '<li>No new tool was reported in this receipt.</li>'}</ul>${discovery.alerts ? `<h3>New source evidence</h3><pre>${escape(JSON.stringify(discovery.alerts,null,2))}</pre>` : ''}<div class="discovery-hashes"><div class="hash-block">REGISTRY BEFORE<code>${escape(discovery.beforeHash || 'Not provided')}</code></div><div class="hash-block">REGISTRY AFTER<code>${escape(discovery.afterHash || 'Not provided')}</code></div></div><button class="button secondary" id="reanalyze-button">Re-analyze with the new signal <svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M3 10h13M11 5l5 5-5 5"/></svg></button>`;
    $('#reanalyze-button').addEventListener('click',async () => { selectView('workspace',true); selectQuestion('rescue_under_budget'); await analyze(); });
    setActionAvailability();
  }

  function renderAudit() {
    $('#audit-count').textContent = `${app.audit.length} ${app.audit.length === 1 ? 'event' : 'events'}`;
    $('#audit-list').innerHTML = app.audit.length ? [...app.audit].sort((a,b) => Number(b.timestamp || 0)-Number(a.timestamp || 0)).map(entry => {
      const label = entry.label || entry.action || entry.type || entry.event || 'Recorded action';
      const derived = entry.action === 'analysis' ? `${entry.metrics?.atRiskCount ?? '—'} at-risk promises · ${money(entry.metrics?.revenueAtRisk)} in fictional order value` : entry.action === 'plan_prepared' ? `${asArray(entry.orders).join(', ')} · ${money(entry.cost)} recovery cost` : entry.action === 'execution' ? `${displayLabel(entry.status)}${asArray(entry.orders).length ? ' · '+entry.orders.join(', ') : ''}${entry.injectedFailure ? ' · deliberate failure drill' : ''}` : entry.action === 'discovery' ? `Registry changed · ${asArray(entry.addedTools).join(', ')}` : null;
      return `<article class="audit-entry"><span class="audit-icon"><svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="m4 10 4 4 8-8"/></svg></span><div><strong>${escape(displayLabel(label))}</strong><p>${escape(safeSummary(entry.message || entry.summary || entry.detail || derived || entry.planId || entry.plan_id || 'Recorded by the PACT service.'))}</p><details><summary>Inspect event receipt</summary><pre>${escape(JSON.stringify(entry,null,2))}</pre></details></div><time>${escape(time(entry.timestamp || entry.createdAt || entry.at || entry.time))}</time></article>`;
    }).join('') : '<div class="blank-panel"><strong>The audit trail starts with your first run.</strong><p>Reviewable actions and their outcomes appear here.</p></div>';
  }

  function renderAgentVerification() {
    const agent = app.externalAgent;
    const verified = agent?.verified === true;
    $('#agent-verification-badge').textContent = verified ? 'Verified recorded trace' : 'Not loaded';
    $('#agent-verification-badge').className = verified ? 'success-pill' : 'small-pill';
    $('#registry-agent-panel').hidden = !verified;
    if (!verified) {
      $('#agent-verification-content').innerHTML = '<p class="muted">No completed, verified external agent transcript is loaded in this session.</p>';
      return;
    }
    const events = asArray(agent.events);
    const answers = events.filter(event => (event.event || event.type) === 'external_assistant_answer' && typeof event.answer === 'string');
    const registries = events.filter(event => ['tools/list','tools/list_after_reconnect'].includes(event.event || event.type) && Array.isArray(event.tools));
    const latest = registries.at(-1);
    const first = registries[0];
    const schemaHash = latest?.schemaHash || agent.schemaHash || 'Not provided';
    const countLabel = first && latest ? `${first.tools.length}${first.tools.length !== latest.tools.length ? ` to ${latest.tools.length}` : ''} tools observed` : 'Registry count unavailable';
    $('#agent-verification-content').innerHTML = `<p>External coding assistant supplied tool selections and answers through the generated MCP tools. The PACT desk uses a guided workflow. This descriptive record does not provide cryptographic proof of model identity.</p><div class="agent-proof-metrics"><span><strong>${asArray(agent.trace).length}</strong> captured MCP calls</span><span><strong>${answers.length}</strong> recorded answers</span><span><strong>${escape(countLabel)}</strong> in the agent session</span></div>${answers.map((event,index) => `<article class="agent-answer"><div><span class="source-tag">External assistant · answer ${index+1}</span><time>${escape(time(event.timestamp))}</time></div><p>${escape(event.answer)}</p></article>`).join('')}<details class="agent-transcript"><summary>Inspect complete external session evidence</summary><pre>${escape(JSON.stringify(agent,null,2))}</pre></details>`;
    $('#registry-agent-content').innerHTML = `<p>The external coding assistant observed <strong>${escape(countLabel)}</strong> through <code>tools/list</code>. ${registries.length > 1 ? 'The recorded session includes a registry refresh after endpoint discovery.' : ''}</p><div class="hash-block">LAST OBSERVED REGISTRY SCHEMA HASH<code>${escape(schemaHash)}</code></div><button class="text-button" id="open-agent-evidence">Read the assistant's recorded answers <svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M3 10h13M11 5l5 5-5 5"/></svg></button>`;
    $('#open-agent-evidence').addEventListener('click',() => { selectView('evidence',true); $('.external-agent-panel').scrollIntoView({behavior:'smooth',block:'start'}); });
  }

  async function loadExternalAgent(showNotice = false) {
    try {
      const record = await api('/evidence/external-agent-session.json',undefined,12000);
      const answers = asArray(record.events).filter(event => (event.event || event.type) === 'external_assistant_answer' && typeof event.answer === 'string');
      const calls = asArray(record.trace);
      const verified = !!record.metadata?.finishedAt && calls.length > 0 && calls.every(call => call.ok === true) && answers.length > 0;
      app.externalAgent = {...record,verified};
      renderAgentVerification();
      if (showNotice) notify(verified ? 'Completed external agent evidence loaded.' : 'The external agent record is incomplete or contains an unverified call.');
    } catch {
      if (showNotice) notify('No completed external agent record is available at this endpoint.',true);
    }
  }

  function confirmDialog(title, description, action) {
    const dialog = $('#confirm-dialog');
    $('#confirm-title').textContent = title;
    $('#confirm-description').textContent = description;
    $('#confirm-action').textContent = action;
    return new Promise(resolve => {
      const close = () => { dialog.removeEventListener('close',close); resolve(dialog.returnValue === 'confirm'); };
      dialog.addEventListener('close',close);
      dialog.returnValue = 'cancel';
      dialog.showModal();
    });
  }

  async function resetScenario() {
    if (app.mode !== 'live') return;
    if (!await confirmDialog('Reset the fictional scenario?','This restores the sample order and fulfillment databases. The current analysis, plan and approval will be cleared. Discovered source endpoints remain installed.','Reset scenario')) return;
    await task($('#reset-button'),'Resetting',async () => {
      const response = await api('/api/reset',{confirmed:true});
      app.analysis = null; app.plan = null; app.approval = null; app.execution = null; app.evidence = []; app.trace = [];
      if (response.state) absorbState(response.state); else await refreshState();
      renderPlan(); renderEvidence(); renderAudit();
      $('#metric-risk').textContent = '—'; $('#metric-revenue').textContent = '—'; $('#metric-cost').textContent = '—';
      $('#metric-risk-note').textContent = 'Awaiting analysis'; $('#metric-cost-note').textContent = 'A reviewed plan comes next';
      $('#order-count').textContent = '0 orders'; $('#analysis-answer').hidden = true; $('#review-portfolio-button').hidden = true;
      $('#queue-footnote').textContent = 'Fictional orders · No customer data or payment execution';
      $('#orders-body').innerHTML = '<tr><td colspan="4"><div class="empty-state"><strong>The seeded scenario is ready.</strong><p>Run a question to build a fresh analysis.</p></div></td></tr>';
      selectView('workspace',true);
      notify('Fictional scenario reset. The databases are ready for another run.');
    });
  }

  async function exportEvidence() {
    await task($('#export-button'),'Preparing export',async () => {
      const result = app.mode === 'live' ? await api('/api/evidence') : app.recorded;
      if (!result) throw new Error('There is no verified evidence to export.');
      const blob = new Blob([JSON.stringify(result,null,2)],{type:'application/json'});
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a'); link.href = url; link.download = 'pact-verified-evidence.json'; document.body.append(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(url),1000);
      notify('Evidence JSON exported.');
    });
  }

  async function loadRecording() {
    const record = await api('/evidence/verified-session.json',undefined,15000);
    if (!record || typeof record !== 'object' || record.metadata?.status !== 'verified') throw new Error('No verified session was found.');
    app.recorded = record;
    setMode('recorded');
    absorbState(record.states?.risk || record.states?.initial || record.state || record.finalState || record.apiState || record);
    app.externalAgent = record.externalAgent || record.external_agent || null;
    renderAgentVerification();
    if (record.discovery) { app.discovery = record.discovery.discovery || record.discovery; renderDiscovery(); }
    selectQuestion(app.question);
    const initial = recordedAnalysis(app.question);
    if (initial) absorbAnalysis(initial);
    if (record.audit) { app.audit = asArray(record.audit); renderAudit(); }
    renderRecordedStages();
  }

  function renderRecordedStages() {
    const holder = $('#recorded-stages');
    if (!holder) return;
    const labels = {risk:'1 · At-risk promises',plan:'2 · Reviewed plan',failure:'3 · Failure contained',afterDiscovery:'4 · Carrier discovery',completed:'5 · Recovery completed'};
    holder.innerHTML = Object.entries(labels).filter(([key]) => app.recorded?.states?.[key]).map(([key,label]) => `<button class="recorded-stage ${app.recordedStage === key ? 'selected' : ''}" data-recorded-stage="${key}">${label}</button>`).join('');
    $$('[data-recorded-stage]').forEach(button => button.addEventListener('click',() => loadRecordedStage(button.dataset.recordedStage)));
  }

  function loadRecordedStage(stage) {
    const record = app.recorded;
    const state = record?.states?.[stage];
    if (!state) return;
    app.recordedStage = stage;
    app.plan = null; app.approval = null; app.execution = null; app.discovery = null;
    absorbState(state);
    const question = stage === 'risk' ? 'late_paid_orders' : 'rescue_under_budget';
    selectQuestion(question);
    const analysis = state.analysis || recordedAnalysis(question);
    if (analysis) absorbAnalysis(analysis);
    const runPlan = record.runs?.plan?.plan || record.runs?.plan;
    if (stage === 'plan' || stage === 'failure') app.plan = state.plan || runPlan || null;
    if (stage === 'failure') app.execution = state.lastExecution || record.runs?.failure?.execution || record.runs?.failure || null;
    if (stage === 'completed') {
      app.plan = state.plan || record.runs?.finalPlan?.plan || record.runs?.execution?.plan || null;
      app.execution = state.lastExecution || record.runs?.execution?.execution || record.runs?.execution || null;
      if (!app.plan && app.execution) app.plan = {id:app.execution.planId,hash:app.execution.planHash,orderIds:app.execution.completedOrderIds,summary:'Captured completion from the verified local run.',steps:[],before:null,after:null,eligible:false};
    }
    if (stage === 'afterDiscovery' || stage === 'completed') {
      app.discovery = record.runs?.discovery?.discovery || record.runs?.discovery || null;
      if (app.discovery) renderDiscovery();
    } else {
      $('#discovery-results').hidden = true;
      $('#discover-button').innerHTML = 'Discover carrier alerts <svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M5 15 15 5M5 5h10v10"/></svg>';
      $('#registry-discover-button').innerHTML = 'Discover new endpoint <svg class="inline-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M5 15 15 5M5 5h10v10"/></svg>';
      $('#discovery-description').textContent = 'A carrier alert can change the best recovery. Discover the new endpoint and update the MCP tool registry.';
      $('#discovery-note').textContent = 'Runs Synapse endpoint discovery';
    }
    if (app.execution?.trace) app.trace = app.execution.trace;
    renderPlan(); renderAnalysis(); renderEvidence(); renderRegistry(); renderAudit(); renderRecordedStages();
    selectView('workspace');
    if (app.execution) $('#queue-footnote').textContent = 'Captured analysis before execution · Outcome is shown in the recovery panel';
    setActionAvailability();
    notify('Captured state loaded. No live action was performed.');
  }

  async function initialize() {
    setMode('connecting');
    try {
      const state = await api('/api/state',undefined,18000);
      setMode('live');
      absorbState(state);
      if (app.state.analysis) absorbAnalysis(app.state.analysis);
      if (app.state.discovery) { app.discovery = app.state.discovery; renderDiscovery(); }
      selectQuestion(app.question);
    } catch {
      try { await loadRecording(); } catch { setMode('unavailable'); }
    }
    await loadExternalAgent();
    setActionAvailability();
  }

  $$('[data-view]').forEach(button => button.addEventListener('click', () => selectView(button.dataset.view,true)));
  $('.brand').addEventListener('click',event => { event.preventDefault(); selectView('workspace',true); });
  $$('[data-question]').forEach(button => button.addEventListener('click', () => selectQuestion(button.dataset.question)));
  $('#analyze-button').addEventListener('click',analyze);
  $('#review-portfolio-button').addEventListener('click',() => createPlan());
  $('#discover-button').addEventListener('click',discover);
  $('#registry-discover-button').addEventListener('click',discover);
  $('#reset-button').addEventListener('click',resetScenario);
  $('#export-button').addEventListener('click',exportEvidence);
  $('#refresh-agent-button').addEventListener('click',() => loadExternalAgent(true));
  initialize();
})();
