// A read-only browser projection. GitHub text, logins and returned URLs are never relayed.
const REPO = 'tokunboelegbe/outcome-os';
const REPO_ID = 1495863706;
const API = 'https://api.github.com/repos/' + REPO;
const WEB = 'https://github.com/' + REPO + '/';
const SNAPSHOT = new URL('./events.json', import.meta.url);
const TICK = 15_000, REFRESH = 600_000, EXTENDED_REFRESH = 900_000;
// Additional history requires a reviewed PR/ref pair. Never follow a prefix.
const REVIEW_HISTORY = new Map([
  [11, 'build/verification'], [13, 'build/execution-receipts'],
  [14, 'review/historical-replay'], [15, 'review/contract-rehearsal'],
  [16, 'review/reply-discovery'], [17, 'review/lovable-time'],
]);
const ACTORS = 'principal historical lovable adapters exchange contracts customs live-ui live-events live-store github maintainer implementation'.split(' ');
const KINDS = 'claim research execution collaboration handoff test failure correction intervention blocker outcome release'.split(' ');
const KEYS = 'version id at actor kind task depends_on to source summary evidence'.split(' ');
const TASKS = ['B01', 'B02', 'C09', 'C08', 'B01', 'B03', 'B04', 'B01', 'B09', 'B09'];
const SHA = /^[0-9a-f]{40}$/;
const PUBLISHED = 'GitHub published a release.';
const TAG = /^(?:historical-data-preparation-)?v?[0-9]{1,8}\.[0-9]{1,8}\.[0-9]{1,8}(?:-(?:alpha|beta|rc|preview)(?:\.?[0-9]{1,8})?)?$/;
const LEAK = /@|https?:\/\/|www\.|[<>]|gh[pousr]_|github_pat_|sk_(?:test|live)_|whsec_|xox[baprs]-|AKIA[A-Z0-9]{16}|-----BEGIN|Bearer\s+|(?:password|api[_ -]?key|token|secret)\s*[:=]|(?:\+|00)\d[ \d-]{8,}\d|(?:\b\d{1,3}\.){3}\d{1,3}\b/i;

function check(ok) {
  if (!ok) throw new Error('Unavailable activity data.');
}

function slug(value) {
  return typeof value === 'string' && /^[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}$/.test(value) && !LEAK.test(value);
}

function validLink(url) {
  if (typeof url !== 'string' || !url.startsWith(WEB)) return false;
  const path = url.slice(WEB.length);
  return /^(?:(?:issues|pull)\/[1-9][0-9]{0,18}(?:#issuecomment-[1-9][0-9]{0,18})?|commit\/[0-9a-f]{40}|actions\/runs\/[1-9][0-9]{0,18}(?:\/attempts\/[1-9][0-9]{0,8})?)$/.test(path)
    || (path.startsWith('releases/tag/') && TAG.test(path.slice('releases/tag/'.length)));
}

function list(values, max, validate) {
  return Array.isArray(values) && values.length <= max && values.every(validate)
    && new Set(values).size === values.length;
}

function validate(row) {
  check(row && Object.keys(row).length === KEYS.length && KEYS.every(key => Object.hasOwn(row, key)));
  // A full public commit hash can contain a long run of digits by chance.
  const commitID = row.source === 'verified' && typeof row.id === 'string' && /^gh-commit-[0-9a-f]{40}$/.test(row.id);
  check(row.version === '0.1.0' && (commitID || slug(row.id)) && slug(row.task) && ACTORS.includes(row.actor)
    && KINDS.includes(row.kind) && (row.to === null || ACTORS.includes(row.to)));
  check(typeof row.at === 'string' && /^[0-9]{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(row.at)
    && !row.at.startsWith('0000') && new Date(row.at).toISOString() === row.at.replace('Z', '.000Z'));
  check(list(row.depends_on, 64, slug) && !row.depends_on.includes(row.task) && list(row.evidence, 16, validLink));
  check(typeof row.summary === 'string' && row.summary.trim() && [...row.summary].length <= 180
    && !/[\p{C}\p{Z}]/u.test(row.summary.replaceAll(' ', '')) && !LEAK.test(row.summary));
  check(['verified', 'agent-reported', 'reconstructed'].includes(row.source)
    && (row.source === 'agent-reported' || row.evidence.length > 0));
  if (row.source === 'verified') {
    check(row.id.startsWith('gh-') && row.actor === 'github' && row.to === null
      && !row.depends_on.length && row.evidence.length === 1);
  } else check(!row.id.startsWith('gh-'));
}

// A second source may repeat history but may never rewrite an accepted event.
function merge(previous, rows) {
  check(Array.isArray(rows));
  const next = new Map(previous);
  for (const input of rows) {
    validate(input);
    // Normalize only the earlier publisher's fixed wording. A release may change status.
    const legacy = input.source === 'verified' && input.kind === 'release'
      && /^gh-release-[1-9][0-9]*$/.test(input.id) && input.evidence[0].startsWith(WEB + 'releases/tag/')
      && input.summary === 'GitHub published a prerelease.';
    const row = legacy ? {...input, summary: PUBLISHED} : input;
    const existing = next.get(row.id);
    if (existing) check(KEYS.every(key => JSON.stringify(existing[key]) === JSON.stringify(row[key])));
    else next.set(row.id, row);
  }
  check(next.size <= 5000);
  return next;
}

function positive(n) {
  check(Number.isSafeInteger(n) && n > 0);
  return n;
}

async function github(read) {
  const repo = await read('');
  check(repo.id === REPO_ID && repo.private === false && repo.full_name === REPO);
  const rows = [];
  function add(id, at, kind, summary, path, task = 'B01') {
    rows.push({version: '0.1.0', id: 'gh-' + id, at, actor: 'github', kind, task,
      depends_on: [], to: null, source: 'verified', summary, evidence: [WEB + path]});
  }
  async function page(path) {
    const data = await read(path);
    const items = path.startsWith('/actions/') ? data.workflow_runs : data;
    check(Array.isArray(items) && items.length <= 100);
    return items;
  }
  const issues = await page('/issues?state=all&per_page=100');
  for (const item of issues) {
    if ('pull_request' in item) continue;
    const n = positive(item.number);
    add('issue-' + n + '-opened', item.created_at, 'collaboration',
      'Issue #' + n + ' opened.', 'issues/' + n, TASKS[n]);
  }
  const heads = new Map();
  for (const pr of await page('/pulls?state=all&per_page=100')) {
    const n = positive(pr.number);
    add('pr-' + n + '-opened', pr.created_at, 'collaboration',
      'Pull request #' + n + ' opened.', 'pull/' + n, TASKS[n]);
    if (pr.merged_at) add('pr-' + n + '-merged', pr.merged_at, 'outcome',
      'Pull request #' + n + ' merged.', 'pull/' + n, TASKS[n]);
    const origin = pr.head?.repo;
    if (origin?.id !== REPO_ID || origin.full_name !== REPO || origin.private === true) continue;
    const reviewed = origin.private === false && REVIEW_HISTORY.has(n) && REVIEW_HISTORY.get(n) === pr.head.ref;
    if (n !== 7 && n !== 9 && !reviewed) continue;
    const sha = pr.head.sha;
    check(typeof sha === 'string' && SHA.test(sha) && (!heads.has(n) || heads.get(n) === sha));
    heads.set(n, sha);
  }
  for (const release of await page('/releases?per_page=100')) {
    const tag = release.tag_name;
    if (release.draft !== false || !release.published_at || typeof tag !== 'string' || !TAG.test(tag)) continue;
    check(typeof release.prerelease === 'boolean');
    add('release-' + positive(release.id), release.published_at, 'release', PUBLISHED,
      'releases/tag/' + tag, tag.startsWith('historical-data-preparation-') ? 'B02' : 'B01');
  }
  for (const run of await page('/actions/runs?per_page=100')) {
    const result = run.conclusion;
    if (run.status !== 'completed' || !['success', 'failure', 'cancelled', 'neutral', 'skipped',
      'timed_out', 'action_required', 'stale', 'startup_failure'].includes(result)) continue;
    const id = positive(run.id), attempt = positive(run.run_attempt);
    add('run-' + id + '-' + attempt + '-completed', run.updated_at, result === 'success' ? 'test' : 'failure',
      'GitHub Actions run #' + id + ', attempt ' + attempt + ' concluded with ' + result + '.',
      'actions/runs/' + id + '/attempts/' + attempt);
  }
  async function commits(query) {
    for (const item of await page('/commits?per_page=100' + query)) {
      check(typeof item.sha === 'string' && SHA.test(item.sha));
      add('commit-' + item.sha, item.commit.committer.date, 'execution',
        'Commit ' + item.sha.slice(0, 7) + ' recorded.', 'commit/' + item.sha);
    }
  }
  await commits('');
  for (const head of new Set(heads.values())) await commits('&sha=' + head);
  return rows;
}

async function readJSON(url, lifetime, defer) {
  const abort = new AbortController();
  const stop = () => abort.abort();
  lifetime.addEventListener('abort', stop, {once: true});
  const timer = setTimeout(stop, 12_000);
  try {
    check(!lifetime.aborted);
    const response = await fetch(url, {
      method: 'GET', credentials: 'omit', cache: 'no-store', redirect: 'error',
      referrerPolicy: 'no-referrer', signal: abort.signal,
    });
    if (defer) defer(response);
    check(response.ok && !response.redirected);
    const limit = defer ? 4_000_000 : 950_000;
    check(Number(response.headers.get('content-length')) <= limit);
    const reader = response.body.getReader(), decoder = new TextDecoder('utf-8', {fatal: true});
    let count = 0, text = '';
    for (;;) {
      const {value, done} = await reader.read();
      if (done) break;
      count += value.byteLength;
      check(count <= limit);
      text += decoder.decode(value, {stream: true});
    }
    text += decoder.decode();
    const data = JSON.parse(text);
    if (!defer) {
      // The flat event format has a fixed key count. JSON.parse alone loses duplicate keys.
      let count = 0;
      for (const match of text.matchAll(/"(?:[^"\\]|\\.)*"|:/g)) if (match[0] === ':') count++;
      check(Array.isArray(data) && count === data.length * KEYS.length);
    }
    return data;
  } finally {
    clearTimeout(timer);
    lifetime.removeEventListener('abort', stop);
    stop();
  }
}

export function subscribe(onData, onError = () => {}) {
  const lifetime = new AbortController();
  const localOnly = globalThis.location?.protocol === 'file:'
    || new URLSearchParams(globalThis.location?.search).get('snapshot') === '1';
  let history = new Map(), scheduled = 0, reading = false, polling = false;
  let exhausted = false, checkedAt, snapshotAt, localError = '', remoteError = '';
  function report() {
    if (lifetime.signal.aborted) return;
    const events = [...history.values()].sort((a, b) => {
      const x = a.at + a.id, y = b.at + b.id;
      return x < y ? -1 : x > y ? 1 : 0;
    });
    onData(structuredClone(events), {
      mode: checkedAt && !remoteError ? 'live' : 'snapshot',
      checkedAt: checkedAt || snapshotAt || new Date().toISOString(),
    });
    if (remoteError || localError) onError(remoteError || localError);
  }
  function rateLimit(response) {
    const headers = response.headers;
    if (headers.get('x-ratelimit-remaining') === '0' || [403, 429].includes(response.status)) {
      exhausted = true;
      const reset = Number(headers.get('x-ratelimit-reset')) * 1000;
      const delay = headers.get('retry-after');
      const retry = /^\d+$/.test(delay) ? Date.now() + Number(delay) * 1000 : Date.parse(delay);
      scheduled = Math.max(scheduled, reset || 0, retry || 0) + 1000;
      if (!response.ok) throw new Error('rate');
    }
  }
  async function refresh() {
    if (localOnly || polling || Date.now() < scheduled || lifetime.signal.aborted) return;
    polling = true;
    const started = Date.now();
    scheduled = started + REFRESH;
    let requests = 0;
    try {
      exhausted = false;
      const batch = await github(path => {
        if (exhausted) throw new Error('rate');
        // At most six base reads and eight distinct heads. Space larger batches
        // to avoid routinely exhausting the anonymous quota in a single tab.
        check(++requests <= 14);
        if (requests === 11) scheduled = Math.max(scheduled, started + EXTENDED_REFRESH);
        return readJSON(API + path, lifetime.signal, rateLimit);
      });
      history = merge(history, batch);
      checkedAt = new Date().toISOString();
      remoteError = '';
    } catch (error) {
      remoteError = error?.message === 'rate'
        ? 'GitHub access is limited. Showing saved activity until the next check.'
        : 'GitHub is unavailable. Showing saved activity.';
    } finally {
      polling = false;
      report();
    }
  }
  async function tick() {
    if (reading || lifetime.signal.aborted || globalThis.document?.hidden) return;
    reading = true;
    try {
      check(SNAPSHOT.protocol === 'file:' || SNAPSHOT.origin === globalThis.location.origin);
      const snapshot = await readJSON(SNAPSHOT, lifetime.signal);
      history = merge(history, snapshot);
      snapshotAt = new Date().toISOString();
      localError = '';
    } catch {
      localError = 'The activity snapshot is unavailable. Previously loaded events are retained.';
    } finally {
      reading = false;
      report();
      void refresh();
    }
  }
  const interval = setInterval(tick, TICK);
  globalThis.document?.addEventListener('visibilitychange', tick, {signal: lifetime.signal});
  void tick();
  return () => {
    clearInterval(interval);
    lifetime.abort();
  };
}
