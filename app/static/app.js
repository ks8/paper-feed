/* ── State ── */
const state = {
  page: 1,
  perPage: 50,
  totalPages: 1,
  total: 0,
  filters: {
    min_score: 0.25,
    source: '',
    is_read: '',
    is_starred: '',
    date_from: '',
    date_to: '',
    q: '',
    topic: '',
  },
  statusPollInterval: null,
};

/* ── DOM refs ── */
const $ = id => document.getElementById(id);
const papersList   = $('papers-list');
const papersCount  = $('papers-count');
const statusBadge  = $('status-badge');
const statusInfo   = $('status-info');

/* ── Bootstrap ── */
document.addEventListener('DOMContentLoaded', async () => {
  const cfg = await fetchJSON('/api/config').catch(() => ({}));
  if (cfg.default_min_score !== undefined) {
    state.filters.min_score = cfg.default_min_score;
    $('filter-score').value = cfg.default_min_score;
    $('score-display').textContent = cfg.default_min_score.toFixed(2);
  }
  if (cfg.papers_per_page) state.perPage = cfg.papers_per_page;

  await loadTopics();
  bindEvents();
  await loadPapers();
  await loadStatus();
  startStatusPoll();
});

/* ── Event bindings ── */
function bindEvents() {
  $('btn-fetch').addEventListener('click', triggerFetch);
  $('btn-refresh').addEventListener('click', () => loadPapers());

  // Score slider
  $('filter-score').addEventListener('input', e => {
    const v = parseFloat(e.target.value).toFixed(2);
    $('score-display').textContent = v;
    state.filters.min_score = parseFloat(v);
    debounceLoad();
  });

  // Dropdowns
  ['filter-source', 'filter-read', 'filter-starred'].forEach(id => {
    $(id).addEventListener('change', e => {
      const key = id.replace('filter-', '').replace('-', '_');
      state.filters[key === 'read' ? 'is_read' : key === 'starred' ? 'is_starred' : key] = e.target.value;
      resetPage(); loadPapers();
    });
  });

  // Date inputs
  $('filter-date-from').addEventListener('change', e => { state.filters.date_from = e.target.value; resetPage(); loadPapers(); });
  $('filter-date-to').addEventListener('change',   e => { state.filters.date_to   = e.target.value; resetPage(); loadPapers(); });

  // Search
  $('filter-q').addEventListener('input', e => { state.filters.q = e.target.value; debounceLoad(); });

  // Reset
  $('btn-reset-filters').addEventListener('click', resetFilters);

  // Pagination (top)
  $('btn-prev').addEventListener('click', () => { if (state.page > 1) { state.page--; loadPapers(); } });
  $('btn-next').addEventListener('click', () => { if (state.page < state.totalPages) { state.page++; loadPapers(); } });
  // Pagination (bottom)
  $('btn-prev2').addEventListener('click', () => { if (state.page > 1) { state.page--; loadPapers(); } });
  $('btn-next2').addEventListener('click', () => { if (state.page < state.totalPages) { state.page++; loadPapers(); } });
}

/* ── Topic tabs ── */
async function loadTopics() {
  const topics = await fetchJSON('/api/topics').catch(() => []);
  const tabsEl = $('topic-tabs');
  if (!topics.length) { tabsEl.style.display = 'none'; return; }

  const allBtn = document.createElement('button');
  allBtn.className = 'tab-btn active';
  allBtn.textContent = 'All';
  allBtn.dataset.topic = '';
  allBtn.addEventListener('click', () => selectTab('', allBtn));
  tabsEl.appendChild(allBtn);

  topics.forEach(t => {
    const btn = document.createElement('button');
    btn.className = 'tab-btn';
    btn.textContent = t.name;
    btn.dataset.topic = t.id;
    btn.addEventListener('click', () => selectTab(t.id, btn));
    tabsEl.appendChild(btn);
  });
}

function selectTab(topicId, activeBtn) {
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  activeBtn.classList.add('active');
  state.filters.topic = topicId;
  resetPage();
  loadPapers();
}

/* ── Load papers ── */
let _loadTimer = null;
function debounceLoad() {
  clearTimeout(_loadTimer);
  _loadTimer = setTimeout(() => { resetPage(); loadPapers(); }, 350);
}

function resetPage() { state.page = 1; }

async function loadPapers() {
  const params = new URLSearchParams({ page: state.page, per_page: state.perPage });
  const f = state.filters;
  if (f.min_score > 0) params.set('min_score', f.min_score);
  if (f.source)        params.set('source', f.source);
  if (f.is_read !== '') params.set('is_read', f.is_read);
  if (f.is_starred !== '') params.set('is_starred', f.is_starred);
  if (f.date_from)     params.set('date_from', f.date_from);
  if (f.date_to)       params.set('date_to', f.date_to);
  if (f.q)             params.set('q', f.q);
  if (f.topic)         params.set('topic', f.topic);

  papersList.innerHTML = '<div class="loading">Loading...</div>';

  const data = await fetchJSON(`/api/papers?${params}`).catch(err => {
    papersList.innerHTML = `<div class="empty"><p>Error loading papers: ${err.message}</p></div>`;
    return null;
  });
  if (!data) return;

  state.totalPages = data.total_pages;
  state.total = data.total;

  papersCount.textContent = `${data.total.toLocaleString()} papers`;
  updatePaginationControls();
  renderPapers(data.papers);
}

function updatePaginationControls() {
  const t = state.totalPages, p = state.page;
  const label = `${p} / ${t}`;
  $('page-indicator').textContent  = label;
  $('page-indicator2').textContent = label;
  [$('btn-prev'), $('btn-prev2')].forEach(b => b.disabled = p <= 1);
  [$('btn-next'), $('btn-next2')].forEach(b => b.disabled = p >= t);
}

/* ── Render ── */
function renderPapers(papers) {
  if (!papers.length) {
    papersList.innerHTML = `
      <div class="empty">
        <p>No papers found matching current filters.</p>
        <p>Try lowering the min score or widening the date range.</p>
      </div>`;
    return;
  }
  papersList.innerHTML = papers.map(renderCard).join('');

  // Attach event listeners to cards
  papersList.querySelectorAll('[data-action]').forEach(el => {
    el.addEventListener('click', handleCardAction);
  });
  papersList.querySelectorAll('.paper-abstract').forEach(el => {
    el.addEventListener('click', () => el.classList.toggle('expanded'));
  });
}

function renderCard(p) {
  const sourceClass = { arxiv: 'badge-arxiv', huggingface: 'badge-hf', paperswithcode: 'badge-pwc' }[p.source] || '';
  const sourceLabel = { arxiv: 'arXiv', huggingface: 'HuggingFace', paperswithcode: 'Papers With Code' }[p.source] || p.source;

  const score = p.score != null ? p.score : null;
  const boostedBadge = p.is_boosted
    ? `<span class="badge-boosted" title="Score boosted from ${p.raw_score != null ? p.raw_score.toFixed(3) : '?'}">⭐ Boosted</span>`
    : '';
  const scoreBar = score != null ? `
    <div class="score-bar">
      <div class="score-bar-track"><div class="score-bar-fill" style="width:${Math.max(0,Math.min(1,score))*100}%;background:${scoreColor(score)}"></div></div>
      <span class="score-val">${score.toFixed(3)}</span>
    </div>` : '';

  const authors = p.authors && p.authors.length
    ? p.authors.slice(0, 5).join(', ') + (p.authors.length > 5 ? ' et al.' : '')
    : '';

  const dateStr = p.published_date || p.fetched_at?.slice(0, 10) || '';
  const pdftag = p.pdf_url ? `<a href="${p.pdf_url}" target="_blank" rel="noopener" class="btn btn-sm btn-secondary">PDF</a>` : '';
  const cats = (p.categories || []).slice(0, 4).map(c => `<span class="tag">${c}</span>`).join(' ');
  const relevance = p.relevance_summary
    ? `<div class="paper-relevance">${esc(p.relevance_summary)}</div>` : '';

  const readCls   = p.is_read    ? 'is-read' : '';
  const starredCls = p.is_starred ? 'is-starred' : '';
  const starIcon  = p.is_starred ? '★' : '☆';
  const starClass = p.is_starred ? 'btn-icon starred' : 'btn-icon';

  return `
<div class="paper-card ${readCls} ${starredCls}" data-id="${p.id}">
  <div class="paper-meta">
    <span class="badge ${sourceClass}">${sourceLabel}</span>
    ${boostedBadge}
    ${scoreBar}
    ${cats}
    <span class="tag">${dateStr}</span>
  </div>
  <div class="paper-title"><a href="${p.url}" target="_blank" rel="noopener">${esc(p.title)}</a></div>
  ${authors ? `<div class="paper-authors">${esc(authors)}</div>` : ''}
  ${p.abstract ? `<div class="paper-abstract" title="Click to expand">${esc(p.abstract)}</div>` : ''}
  ${relevance}
  <div class="paper-actions">
    <a href="${p.url}" target="_blank" rel="noopener" class="btn btn-sm btn-secondary">Open</a>
    ${pdftag}
    <div class="spacer"></div>
    <button class="${starClass}" data-action="star" data-id="${p.id}" data-starred="${p.is_starred}" title="${p.is_starred ? 'Unstar' : 'Star'}">${starIcon}</button>
    <button class="btn btn-sm btn-secondary" data-action="${p.is_read ? 'unread' : 'read'}" data-id="${p.id}">
      ${p.is_read ? 'Mark Unread' : 'Mark Read'}
    </button>
  </div>
</div>`;
}

function scoreColor(s) {
  if (s >= 0.6) return '#68d391';  // green
  if (s >= 0.4) return '#ecc94b';  // yellow
  if (s >= 0.25) return '#6c8ef7'; // accent blue
  return '#8892a4';                 // muted
}

function esc(s) {
  return String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

/* ── Card actions ── */
async function handleCardAction(e) {
  const btn = e.currentTarget;
  const action = btn.dataset.action;
  const id = parseInt(btn.dataset.id, 10);
  if (!action || !id) return;

  let body = {};
  if (action === 'read')   body = { is_read: true };
  if (action === 'unread') body = { is_read: false };
  if (action === 'star')   body = { is_starred: btn.dataset.starred === 'true' ? false : true };

  const updated = await fetchJSON(`/api/papers/${id}`, { method: 'PATCH', body: JSON.stringify(body) })
    .catch(err => { console.error(err); return null; });

  if (!updated) return;

  // Update card in-place without full reload
  const card = papersList.querySelector(`.paper-card[data-id="${id}"]`);
  if (card) {
    card.classList.toggle('is-read', updated.is_read);
    card.classList.toggle('is-starred', updated.is_starred);
    // Update the read/star buttons
    const readBtn = card.querySelector('[data-action="read"],[data-action="unread"]');
    if (readBtn) { readBtn.dataset.action = updated.is_read ? 'unread' : 'read'; readBtn.textContent = updated.is_read ? 'Mark Unread' : 'Mark Read'; }
    const starBtn = card.querySelector('[data-action="star"]');
    if (starBtn) {
      starBtn.dataset.starred = updated.is_starred;
      starBtn.textContent = updated.is_starred ? '★' : '☆';
      starBtn.classList.toggle('starred', updated.is_starred);
    }
  }
}

/* ── Filters reset ── */
function resetFilters() {
  state.filters = { min_score: 0.25, source: '', is_read: '', is_starred: '', date_from: '', date_to: '', q: '', topic: '' };
  $('filter-score').value = 0.25;
  $('score-display').textContent = '0.25';
  $('filter-source').value  = '';
  $('filter-read').value    = '';
  $('filter-starred').value = '';
  $('filter-date-from').value = '';
  $('filter-date-to').value   = '';
  $('filter-q').value         = '';
  // Reset topic tabs to "All"
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.toggle('active', b.dataset.topic === ''));
  resetPage(); loadPapers();
}

/* ── Fetch trigger ── */
async function triggerFetch() {
  $('btn-fetch').disabled = true;
  $('btn-fetch').textContent = 'Fetching...';
  statusBadge.className = 'badge badge-running';
  statusBadge.textContent = 'Fetching';
  try {
    await fetchJSON('/api/fetch/trigger', { method: 'POST' });
    startStatusPoll();
  } catch (err) {
    console.error(err);
    $('btn-fetch').disabled = false;
    $('btn-fetch').textContent = 'Fetch Now';
  }
}

/* ── Status polling ── */
function startStatusPoll() {
  if (state.statusPollInterval) clearInterval(state.statusPollInterval);
  state.statusPollInterval = setInterval(async () => {
    await loadStatus();
    if (!state.fetchInProgress) {
      clearInterval(state.statusPollInterval);
      state.statusPollInterval = null;
      loadPapers();  // refresh papers after fetch completes
    }
  }, 3000);
}

async function loadStatus() {
  const s = await fetchJSON('/api/status').catch(() => null);
  if (!s) return;
  state.fetchInProgress = s.fetch_in_progress;

  // Badge
  if (s.fetch_in_progress) {
    statusBadge.className = 'badge badge-running';
    statusBadge.textContent = 'Fetching';
    $('btn-fetch').disabled = true;
    $('btn-fetch').textContent = 'Fetching...';
  } else {
    const lastStatus = s.last_fetch?.status;
    statusBadge.className = `badge badge-${lastStatus === 'error' ? 'error' : 'idle'}`;
    statusBadge.textContent = lastStatus === 'error' ? 'Error' : 'Idle';
    $('btn-fetch').disabled = false;
    $('btn-fetch').textContent = 'Fetch Now';
  }

  // Sidebar info
  const lf = s.last_fetch || {};
  const lp = s.liked_papers || {};
  const likedTotal = (lp.config_count || 0) + (lp.sheet_count || 0);
  const likedDetail = lp.sheet_count
    ? ` (${lp.config_count} config + ${lp.sheet_count} sheet)`
    : '';
  statusInfo.innerHTML = `
    <p><strong>Total papers:</strong> ${(s.total_papers || 0).toLocaleString()}</p>
    <p><strong>Liked anchors:</strong> ${likedTotal}${likedDetail}</p>
    <p><strong>Next fetch:</strong> ${s.next_fetch ? fmtDate(s.next_fetch) : '—'}</p>
    ${lf.started_at ? `<p><strong>Last fetch:</strong> ${fmtDate(lf.started_at)}</p>` : ''}
    ${lf.papers_found != null ? `<p><strong>Found:</strong> ${lf.papers_found} / <strong>New:</strong> ${lf.papers_new}</p>` : ''}
    ${lf.error_msg ? `<p style="color:var(--red)">Error: ${esc(lf.error_msg)}</p>` : ''}
  `;
}

function fmtDate(iso) {
  try { return new Date(iso).toLocaleString(); } catch { return iso; }
}

/* ── Utility ── */
async function fetchJSON(url, opts = {}) {
  const defaults = { headers: { 'Content-Type': 'application/json' } };
  const res = await fetch(url, { ...defaults, ...opts, headers: { ...defaults.headers, ...(opts.headers || {}) } });
  if (!res.ok) throw new Error(`HTTP ${res.status}: ${await res.text()}`);
  return res.json();
}
