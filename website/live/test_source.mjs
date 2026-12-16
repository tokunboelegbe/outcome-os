import test from 'node:test';
import assert from 'node:assert/strict';
import {setImmediate as flush} from 'node:timers/promises';
import {subscribe} from './source.js';

const repo = {id: 1495863706, full_name: 'tokunboelegbe/outcome-os', private: false};
const api = 'https://api.github.com/repos/' + repo.full_name;
const web = 'https://github.com/' + repo.full_name;
const at = '2026-12-14T05:30:00Z';
const sha = 'a'.repeat(40);
const tag = 'historical-data-preparation-v0.1.0-rc.1';
const handoff = {
  version: '0.1.0', id: 'example', at, actor: 'implementation', to: 'principal',
  kind: 'handoff', task: 'C08', depends_on: ['B01'], source: 'agent-reported',
  summary: 'Synthetic handoff.', evidence: [web + '/issues/3#issuecomment-12345'],
};
const issue = {
  version: '0.1.0', id: 'gh-issue-1-opened', at, actor: 'github', to: null, kind: 'collaboration',
  task: 'B02', depends_on: [], source: 'verified', summary: 'Issue #1 opened.', evidence: [web + '/issues/1'],
};
function feeds() {
  const commits = [{sha, commit: {committer: {date: at}, message: 'LEAK'}}];
  return {
    '': repo,
    '/issues?state=all&per_page=100': [
      {number: 1, title: 'LEAK', html_url: 'https://invalid.example', body: 'LEAK', created_at: at},
      {number: 7, pull_request: {}},
    ],
    '/pulls?state=all&per_page=100': [{number: 7, created_at: at, merged_at: '2026-12-14T06:30:00Z',
      head: {repo, sha}, body: 'LEAK'}],
    '/releases?per_page=100': [
      {id: 2, published_at: at, tag_name: tag, prerelease: true, draft: false, name: 'LEAK'},
      {id: 3, published_at: at, tag_name: 'LEAK', draft: false},
      {id: 4, published_at: at, tag_name: tag, draft: true},
    ],
    '/actions/runs?per_page=100': {workflow_runs: [
      {id: 12, run_attempt: 2, status: 'completed', conclusion: 'failure', updated_at: at},
      {id: 13, run_attempt: 1, status: 'completed', conclusion: 'success', updated_at: at},
      {id: 14, status: 'in_progress', conclusion: null},
    ]},
    '/commits?per_page=100': commits,
    ['/commits?per_page=100&sha=' + sha]: commits,
  };
}

// No network calls, files, credentials or real timers are needed for these checks.
function run(t, {snapshot = [handoff, issue], search = '', routes = feeds()} = {}) {
  const calls = [], output = [], errors = [];
  const clock = {now: Date.now()};
  globalThis.location = {search};
  globalThis.document = Object.assign(new EventTarget(), {hidden: false});
  t.after(() => { delete globalThis.location; delete globalThis.document; });
  let tick;
  t.mock.method(Date, 'now', () => clock.now);
  t.mock.method(globalThis, 'setInterval', (fn, interval) => {
    assert.equal(interval, 15000);
    tick = fn;
  });
  const state = {snapshot, routes};
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    calls.push({url: String(url), options});
    const payload = String(url) === new URL('events.json', import.meta.url).href
      ? state.snapshot : state.routes[String(url).slice(api.length)];
    if (typeof payload === 'function') return payload(options);
    return Response.json(payload);
  });
  const stop = subscribe((rows, meta) => output.push({rows, meta}), e => errors.push(e));
  t.after(stop);
  return {calls, output, errors, stop, state, last: () => output.at(-1), async advance(ms = 15000) {
    clock.now += ms;
    await tick();
    await flush();
  }};
}

test('public projection deduplicates and sorts without relaying private text or links', async t => {
  const {calls, output, errors, last} = run(t);
  await flush();
  assert.deepEqual(errors, []);
  assert.deepEqual(output.map(r => r.meta.mode), ['snapshot', 'live']);
  assert.equal(calls.length, 8);
  for (const {url, options} of calls) {
    assert.ok(url === new URL('events.json', import.meta.url).href || url.startsWith(api));
    assert.equal(options.method, 'GET');
    assert.equal(options.credentials, 'omit');
    assert.equal(options.referrerPolicy, 'no-referrer');
    assert.equal(options.redirect, 'error');
    assert.equal(options.headers, undefined);
    assert.equal(options.body, undefined);
  }
  assert.deepEqual(last().rows.map(r => r.id), [
    'example', 'gh-commit-' + sha, issue.id, 'gh-pr-7-opened', 'gh-release-2',
    'gh-run-12-2-completed', 'gh-run-13-1-completed', 'gh-pr-7-merged',
  ]);
  assert.equal(last().rows[4].evidence[0], web + '/releases/tag/' + tag);
  assert.equal(last().rows[5].kind, 'failure');
  assert.equal(last().rows[6].kind, 'test');
  assert.equal(last().rows[0].source, 'agent-reported');
  assert.doesNotMatch(JSON.stringify(output), /LEAK|invalid\.example/);
});

test('snapshot-only mode rejects unsafe evidence, false attribution and duplicate fields', async t => {
  const {state, advance, last, calls, errors} = run(t, {search: '?snapshot=1'});
  await flush();
  for (const extra of [
    {summary: 'LEAK@example.org'}, {summary: '<LEAK>'}, {summary: 'secret=LEAK'},
    {evidence: [web + '/issues/2?LEAK']}, {evidence: [web + '/pull/2#LEAK']},
    {evidence: ['https://invalid.example/issues/1']}, {actor: 'LEAK'},
    {source: 'verified'}, {id: 'gh-invalid'}, {at: '2026-02-31T00:00:00Z'},
    {depends_on: ['C08']}, {extra: 'LEAK'},
  ]) {
    state.snapshot = [{...handoff, id: 'bad', ...extra}];
    await advance();
    assert.equal(last().rows.length, 2);
  }
  state.snapshot = () => new Response(JSON.stringify([handoff]).replace('"id":', '"id":"LEAK","id":'));
  await advance();
  state.snapshot = () => new Response(' '.repeat(950001));
  await advance();
  assert.equal(errors.length, 14);
  assert.ok(calls.every(c => c.url.endsWith('/events.json')));
  assert.doesNotMatch(JSON.stringify(errors), /LEAK/);
});

test('slow or outdated snapshots cannot replace GitHub results or alter accepted IDs', async t => {
  let resolveAPI;
  const routes = feeds();
  routes[''] = () => new Promise(resolve => { resolveAPI = resolve; });
  const {state, advance, last, errors} = run(t, {routes});
  await flush();
  let resolveLocal;
  state.snapshot = () => new Promise(resolve => { resolveLocal = resolve; });
  const pending = advance();
  await flush();
  resolveAPI(Response.json(repo));
  await flush();
  assert.equal(last().rows.length, 8);
  resolveLocal(Response.json([]));
  await pending;
  assert.equal(last().rows.length, 8);
  state.snapshot = [{...handoff, id: 'next', actor: 'principal', to: 'implementation'}];
  await advance();
  assert.equal(last().rows.length, 9);
  state.snapshot = [{...handoff, summary: 'changed'}];
  await advance();
  assert.equal(errors.length, 1);
  assert.equal(last().rows[0].summary, handoff.summary);
});

test('rate limit keeps data stale, honors retry-after, then recovers', async t => {
  const {state, last, advance, errors, calls} = run(t);
  await flush();
  const count = last().rows.length;
  state.routes[''] = () => new Response('LEAK', {status: 429, headers: {'Retry-After': '1200'}});
  await advance(600000);
  assert.equal(last().meta.mode, 'snapshot');
  assert.equal(last().rows.length, count);
  assert.match(errors.at(-1), /limited/);
  assert.equal(calls.length, 10);
  state.routes[''] = repo;
  await advance(600000);
  assert.equal(calls.length, 11);
  await advance(615000);
  assert.equal(last().meta.mode, 'live');
  assert.equal(last().rows.length, count);
});

test('changed repository identity prevents a live claim, hidden documents pause and stop cancels', async t => {
  const routes = feeds();
  routes[''] = {...repo, id: 9};
  const {calls, last, stop, advance, errors} = run(t, {routes});
  await flush();
  assert.equal(calls.length, 2);
  assert.equal(last().meta.mode, 'snapshot');
  assert.equal(errors.length, 1);
  document.hidden = true;
  await advance(600000);
  assert.equal(calls.length, 2);
  stop();
  document.hidden = false;
  document.dispatchEvent(new Event('visibilitychange'));
  await advance();
  assert.equal(calls.length, 2);
});

test('a failed snapshot still permits a fresh GitHub projection', async t => {
  const {last, errors} = run(t, {snapshot: () => new Response('LEAK', {status: 404})});
  await flush();
  assert.equal(last().meta.mode, 'live');
  assert.equal(last().rows.length, 7);
  assert.equal(last().rows.every(row => row.source === 'verified'), true);
  assert.doesNotMatch(JSON.stringify(errors), /LEAK/);
});

test('a zero remaining quota stops the batch before another network request', async t => {
  const routes = feeds();
  routes[''] = () => Response.json(repo, {headers: {'X-RateLimit-Remaining': '0'}});
  const {calls, last, errors} = run(t, {routes});
  await flush();
  assert.equal(calls.length, 2);
  assert.equal(last().meta.mode, 'snapshot');
  assert.match(errors.at(-1), /limited/);
});

test('stopping an in-flight read aborts the request and suppresses callbacks', async t => {
  const pending = options => new Promise((resolve, reject) => {
    options.signal.addEventListener('abort', () => reject(new Error('cancelled')), {once: true});
  });
  const {calls, stop, output, errors} = run(t, {snapshot: pending});
  await flush();
  assert.equal(calls.length, 1);
  assert.equal(calls[0].options.signal.aborted, false);
  stop();
  await flush();
  assert.equal(calls[0].options.signal.aborted, true);
  assert.deepEqual(output, []);
  assert.deepEqual(errors, []);
});

test('promotion and reversal retain one stable publication event across sources', async t => {
  const older = {...issue, id: 'gh-release-2', kind: 'release', summary: 'GitHub published a prerelease.',
    evidence: [web + '/releases/tag/' + tag]};
  const {state, last, errors, advance} = run(t, {snapshot: [older]});
  await flush();
  const expected = {...older, summary: 'GitHub published a release.'};
  for (const prerelease of [false, true, false]) {
    state.snapshot = [prerelease ? older : expected];
    state.routes['/releases?per_page=100'][0].prerelease = prerelease;
    await advance(600000);
    assert.deepEqual(errors, []);
    assert.equal(last().meta.mode, 'live');
    assert.deepEqual(last().rows.filter(row => row.kind === 'release'), [expected]);
  }
});

test('phone-like digits are safe only inside a verified hexadecimal commit ID', async t => {
  const routes = feeds();
  const hex = 'abcd001234567890'.padEnd(40, 'e');
  routes['/commits?per_page=100'][0].sha = hex;
  const {last, errors, state, advance} = run(t, {routes});
  await flush();
  assert.deepEqual(errors, []);
  const commit = last().rows.find(row => row.id === 'gh-commit-' + hex);
  assert.equal(commit.evidence[0], web + '/commit/' + hex);
  for (const change of [{id: 'agent-' + hex}, {task: hex}, {summary: hex}, {depends_on: [hex]},
    {id: 'gh-commit-' + hex, source: 'agent-reported'}, {id: 'gh-commit-' + hex + 'f', source: 'verified'}]) {
    const count = errors.length;
    state.snapshot = [{...handoff, id: 'test', ...change}];
    await advance();
    assert.equal(errors.length, count + 1);
  }
});

test('both reviewed PR heads contribute history, fork and unrelated heads never do', async t => {
  const routes = feeds();
  const extra = 'e'.repeat(40), foreign = 'f'.repeat(40);
  const pr = (number, digest, source = repo) => ({number, created_at: at,
    head: {repo: source, sha: digest}});
  routes['/pulls?state=all&per_page=100'].push(pr(9, extra), pr(11, foreign),
    pr(9, foreign, {...repo, id: 123}));
  routes['/commits?per_page=100&sha=' + extra] =
    [{sha: extra, commit: {committer: {date: at}}}];
  const {calls, last, errors} = run(t, {routes});
  await flush();
  assert.deepEqual(errors, []);
  assert.ok(last().rows.some(e => e.id === 'gh-commit-' + extra));
  assert.equal(last().rows.find(e => e.id === 'gh-pr-9-opened').task, 'B09');
  assert.equal(calls.filter(c => c.url.includes('&sha=')).length, 2);
  assert.ok(!calls.some(c => c.url.includes(foreign)));
});

const histories = [
  [7, 'build/foundation'], [9, 'build/live'], [11, 'build/verification'],
  [13, 'build/execution-receipts'], [14, 'review/historical-replay'],
  [15, 'review/contract-rehearsal'], [16, 'review/reply-discovery'], [17, 'review/lovable-time'],
];
const byHead = '/commits?per_page=100&sha=';
const pulls = '/pulls?state=all&per_page=100';
function historyFixture() {
  const routes = feeds();
  routes[pulls] = histories.map(([number, ref]) => {
    const digest = number.toString(16).padStart(40, 'b');
    routes[byHead + digest] = [{sha: digest, commit: {committer: {date: at}, message: 'LEAK'}},
      ...routes['/commits?per_page=100']];
    return {number, created_at: at, head: {ref, sha: digest, repo}, body: 'LEAK'};
  });
  return routes;
}

test('reviewed history is bounded, deduplicated and refreshed without leaking GitHub text', async t => {
  const routes = historyFixture();
  const {calls, last, errors, advance} = run(t, {routes});
  await flush();
  assert.deepEqual(errors, []);
  assert.equal(calls.filter(c => c.url.startsWith(api)).length, 14);
  const rows = last().rows.filter(e => e.id.startsWith('gh-commit-'));
  assert.equal(rows.length, 9);
  for (const {head} of routes[pulls]) {
    const row = rows.find(r => r.id === 'gh-commit-' + head.sha);
    assert.equal(row.task, 'B01');
    assert.deepEqual(row.evidence, [web + '/commit/' + head.sha]);
  }
  assert.doesNotMatch(JSON.stringify(last()), /LEAK|review\//);
  await advance(600000);
  assert.equal(calls.filter(c => c.url.startsWith(api)).length, 14);
  await advance(300000);
  assert.equal(calls.filter(c => c.url.startsWith(api)).length, 28);
  assert.deepEqual(errors, []);
});

test('a matching prefix, a fork, or a private or unbound head cannot expand history', async t => {
  const routes = historyFixture();
  const list = routes[pulls];
  list[2].head.repo = {...repo, full_name: 'other/repo'};
  list[3].head.repo = {...repo, id: 1};
  list[4].head.repo = {...repo, private: true};
  list[5].head.ref = 'review/other';
  list[6].head.ref = undefined;
  list[7].number = 81;
  list[1].head.sha = list[0].head.sha;
  const {calls, errors, last} = run(t, {routes});
  await flush();
  assert.deepEqual(errors, []);
  assert.equal(last().meta.mode, 'live');
  assert.deepEqual(calls.filter(c => c.url.includes('&sha=')).map(c => c.url),
    [api + byHead + list[0].head.sha]);
});

test('failed final branch and contradictory PR heads cannot partially update the feed', async t => {
  const routes = historyFixture();
  const {errors, last, advance} = run(t, {routes});
  await flush();
  const baseline = last().rows;
  routes['/issues?state=all&per_page=100'].push({number: 99, created_at: at});
  const path = byHead + routes[pulls].at(-1).head.sha;
  const valid = routes[path];
  routes[path] = () => new Response('LEAK', {status: 503});
  await advance(900000);
  assert.equal(last().meta.mode, 'snapshot');
  assert.deepEqual(last().rows, baseline);
  routes[path] = valid;
  routes[pulls].push({...routes[pulls][0], head: {...routes[pulls][0].head, sha}});
  await advance(900000);
  assert.equal(last().meta.mode, 'snapshot');
  assert.deepEqual(last().rows, baseline);
  assert.equal(errors.length >= 2, true);
  assert.doesNotMatch(JSON.stringify(errors), /LEAK/);
  routes[pulls].pop();
  await advance(900000);
  assert.equal(last().meta.mode, 'live');
  assert.ok(last().rows.some(row => row.id === 'gh-issue-99-opened'));
});
