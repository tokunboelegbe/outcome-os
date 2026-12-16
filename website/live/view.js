import { subscribe } from "./source.js";

const labels = {verified: "Verified", "agent-reported": "Agent-reported", reconstructed: "Reconstructed"};
const names = {"live-ui":"Live UI", "live-events":"Live events", "live-store":"Live store", github:"GitHub"};
const nameOf = slug => Object.hasOwn(names, slug) ? names[slug] : slug[0].toUpperCase() + slug.slice(1);
const repo = "https://github.com/tokunboelegbe/outcome-os";
const icons = {
  play: "M7 4 20 12 7 20Z", pause: "M7 5V19M17 5V19",
  back: "M19 5 9 12 19 19ZM5 5V19", next: "M5 5 15 12 5 19ZM19 5V19",
  restart: "M3 11a9 9 0 1 1 3 7M3 4v7h7",
  arrow: "M6 18 18 6M6 6H18V18",
  feed: "M2 12H7L10 5L14 19L17 12H22",
  network: "M11 5a3 3 0 1 0 0-.01M21 17a3 3 0 1 0 0-.01M8 18a3 3 0 1 0 0-.01M6 15 7 8M10 7 16 15M8 18H15",
  test: "M4 13 9 18 20 6", failure: "M5 5 19 19M5 19 19 5",
  branch: "M6 4V20M7 14Q18 14 18 4M14 8 18 4 22 8",
  down: "M5 9 12 16 19 9",
};
const icon = key => `<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${key === 'pause' ? 4 : 1.9}" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[key]}"/></svg>`;
const control = (id, label) => `<button type="button" id="${id}" title="${label}" aria-label="${label}">${icon(id)}</button>`;
const template = `
<link rel="stylesheet" href="${new URL('./view.css',import.meta.url).href}">
<div class="shell">
<header>
  <div class="logo">
    <svg width="28" height="28" viewBox="0 0 30 30" fill="none" aria-hidden="true"><circle cx="15" cy="15" r="12" stroke="currentColor" stroke-width="4"/><circle cx="15" cy="15" r="5" fill="currentColor"/><path d="M15 15 28 2" stroke="currentColor" stroke-width="4"/></svg>
    Outcome OS
  </div>
  <span class="context">Public build log</span>
  <a href="${repo}" rel="noopener noreferrer" target="_blank">GitHub ${icon("arrow")}</a>
</header>
<main>
  <div class="heading">
    <h1>Building Outcome OS <span>— Live</span></h1>
    <div class="feed" role="status"><b id="mode">Checking feed</b><span id="checked"></span><span id="newest"></span></div>
  </div>
  <p id="warn" role="alert" hidden></p>
  <div id="empty" role="status">Reading the public event history…</div>
  <div id="content" hidden>
    <div class="metrics">
      <div class="tally"><strong id="actors"></strong><span>Participants</span></div>
      <div class="tally"><strong id="tasks"></strong><span>Work items</span></div>
      <div class="tally"><strong id="outcomes"></strong><span>Verified deliveries</span></div>
      <div class="provenance">
        <div><strong id="total"></strong> events by evidence source</div>
        <div id="meter" aria-hidden="true"></div>
        <div id="shares"></div>
      </div>
    </div>
    <div class="workspace">
      <section class="board">
        <div class="panel-head">
          <h2>${icon("network")}<span id="map-title">Agent network</span></h2>
          <div class="toggle">
            <button id="agents" aria-pressed="true">Agents</button>
            <button id="deps" aria-pressed="false">Dependencies</button>
          </div>
        </div>
        <div class="stage">
          <div id="graph" role="group" aria-labelledby="map-title"></div>
          <p class="key" id="key"></p>
          <div class="sr" id="edges"></div>
        </div>
        <div class="selection" id="selected"></div>
        <div class="controls">
          <div class="position"><span id="when"></span><span id="position"></span></div>
          <div class="track"><div id="ticks" aria-hidden="true"></div>
          <input type="range" min="1" step="1" id="cursor" aria-label="Replay position"></div>
          <div class="transport">
            ${control("restart","Replay from start")}${control("back","Previous event")}${control("play","Play replay")}${control("next","Next event")}
            <select id="speed" aria-label="Replay speed" title="Replay speed">
              <option value="0.5">0.5×</option><option value="1" selected>1×</option>
              <option value="2">2×</option><option value="4">4×</option><option value="8">8×</option>
            </select>
            <button id="latest">Latest</button>
          </div>
        </div>
      </section>
      <section class="timeline">
        <div class="panel-head">
          <h2>${icon("feed")} Activity</h2>
          <select id="source" aria-label="Filter activity by evidence source">
            <option value="">All sources</option>
            <option value="verified">Verified</option>
            <option value="agent-reported">Agent-reported</option>
            <option value="reconstructed">Reconstructed</option>
          </select>
        </div>
        <div class="filter">
          <span id="matches"></span>
          <button id="clear" hidden>Clear filters ×</button>
        </div>
        <div id="list" aria-label="Recorded events, newest first"></div>
      </section>
    </div>
    <details>
      <summary>How to read this build log</summary>
      <p>While this tab is visible, the saved history refreshes every 15 seconds. Live mode checks GitHub every 10 to 15 minutes, subject to rate limits. Stale means that a source failed and the history may be incomplete. The graph and totals show the record through the selected event. Activity lists the whole history, newest first. Select a participant or work item to filter the list. Arrows connect only recorded relationships. The replay advances one event every two seconds at 1×. The displayed times are the recorded UTC times.</p>
      <p><b>Verified</b> identifies a checked event with public evidence. <b>Agent-reported</b> records a participant’s account, even when it links to supporting material. <b>Reconstructed</b> identifies activity assembled from earlier records. Counts show recorded events, not project completion. The delivery counter includes only verified outcome and release events.</p>
      <p>Snapshot mode shows saved history. Live mode polls public GitHub activity. Neither indicates whether an agent is currently online. A block or failure is a historical event and may have been resolved later. Open the linked evidence to check the current status.</p>
    </details>
  </div>
</main>
</div>`;

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}
function svg(tag, attrs) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  return node;
}
function evidence(event) {
  const links = el("div", "links");
  for (const url of event.evidence) {
    if (!url.startsWith(repo + "/")) continue;
    const [, type, id, run, , attempt] = url.slice(repo.length).split("/");
    const label = {pull: "PR #", issues: "Issue #", commit: "Commit ", actions: "Run ", releases: "Release "}[type];
    const ref = type === "actions" ? run + (attempt ? " (attempt " + attempt + ")" : "")
      : type === "commit" ? id.slice(0, 8)
      : url.split("/").pop().replace(/#issuecomment-\d+$/, " comment");
    const a = el("a", "", (label || "Evidence ") + ref);
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.insertAdjacentHTML("beforeend", icon("arrow"));
    links.append(a);
  }
  return links;
}

function provenance(source) {
  return el("span", "source " + source, labels[source]);
}
const verb = e => nameOf(e.actor) + (e.to ? " → " + nameOf(e.to) : "");
const alertKind = e => ["failure", "blocker"].includes(e.kind) ? "danger" : "";
const time = at => at.slice(11, 19);
const dateTime = at => at.slice(0,10) + "   " + time(at) + " UTC";
const unique = data => Array.from(new Set(data));
function actorsOf(events) {
  return unique(events.flatMap(e => [e.actor, e.to]).filter(Boolean));
}
function taskIds(events) {
  return unique(events.flatMap(e => [e.task, ...e.depends_on]));
}

// Only explicit targets and dependencies
// create edges. Their presence is never inferred from chronological proximity.
function relationGraph(events, deps) {
  const links = new Map();
  function add(from, to, label) {
    if (from === to) return;
    links.set([from, to].join(":"), {from, to, label});
  }
  for (const e of events) {
    if (deps) for (const dep of e.depends_on) add(dep, e.task, dep + " → " + e.task);
    else if (e.to) add(e.actor, e.to, nameOf(e.actor) + " → " + nameOf(e.to));
  }
  return [...links.values()];
}

// Place the best-connected node centrally. A row layout keeps dense or narrow
// networks legible without excluding late participants.
function layout(ids, links, width) {
  const count = ids.length;
  const maxCols = Math.max(2, Math.floor(width / 120));
  const rows = Math.ceil(count / maxCols);
  let height = Math.max(310, rows * 108 + 36);
  const points = new Map();
  if (count >= 4 && count <= 13) {
    const scores = new Map(ids.map(id => [id,0]));
    for (const {from,to} of links) {
      for (const id of [from,to]) scores.set(id, scores.get(id) + 1);
    }
    const hub = ids.reduce((a,b) => scores.get(b) > scores.get(a) ? b : a);
    const others = ids.filter(id => id !== hub);
    const compact = width < 530;
    const columns = compact ? (width > 330 ? 3 : 2) : Math.min(5, Math.floor(width/110));
    const middlePairs = Math.max(0, Math.ceil((others.length-2*columns)/2));
    const sides = Math.min(2*middlePairs, others.length - 2);
    const top = Math.ceil((others.length-sides)/2);
    const bottom = others.length-sides-top;
    height = Math.max(310, 108 * (middlePairs+1) + 112);
    points.set(hub, [width/2,height/2-7]);
    others.forEach((id, i) => {
      if (i < top+bottom) {
        const n = i < top ? top : bottom;
        const col = i < top ? i : i-top;
        const gap = Math.min(width/n, compact ? 200 : 148);
        const bend = compact ? 0 : Math.abs(col-(n-1)/2)*6;
        points.set(id,[width/2 + (col-(n-1)/2)*gap, i < top ? 44+bend : height-63-bend]);
      } else {
        const offset = i-top-bottom;
        points.set(id,[offset % 2 ? width - 62 : 62, 45 + (Math.floor(offset/2)+1)*108]);
      }
    });
  } else {
    ids.forEach((id, i) => {
      const row = Math.floor(i / maxCols);
      const cols = Math.min(count-row*maxCols,maxCols);
      const w = Math.min(width/cols, 260);
      points.set(id, [width/2 + (i%maxCols-(cols-1)/2)*w,height/2-7+(row-(rows-1)/2)*108]);
    });
  }
  return {height, points};
}

class OutcomeLive extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode:"open"});
    this.shadowRoot.innerHTML = template;
    this.get = id => this.shadowRoot.getElementById(id);
    this.events = [];
    this.position = -1;
    this.follow = true;
    this.deps = false;
    this.filter = "";
    this.timer = null;
    const g = this.get;
    g("play").onclick = () => {
      if (this.timer) this.pause();
      else this.start(this.position === this.events.length-1 ? 0 : this.position);
    };
    g("restart").onclick = () => this.start(0);
    g("latest").onclick = () => this.jump(this.events.length-1, true);
    g("back").onclick = () => this.jump(this.position-1);
    g("next").onclick = () => this.jump(this.position+1);
    g("speed").onchange = () => { if (this.timer) this.start(this.position); };
    g("cursor").oninput = () => this.jump(+g("cursor").value-1);
    g("source").onchange = () => this.activity();
    g("clear").onclick = () => {
      this.filter = "";
      g("source").value = "";
      this.activity();
      this.map(false);
    };
    for (const id of ["agents","deps"]) g(id).onclick = () => {
      this.filter = "";
      this.deps = id === "deps";
      this.map(false);
      this.activity();
    };
  }
  connectedCallback() {
    this.resize = new ResizeObserver(() => {
      const width = this.get("graph").clientWidth;
      if (width && width !== this.width) this.map(false);
    });
    this.resize.observe(this.get("graph"));
    this.stop = subscribe((events,meta) => {
      this.get("warn").hidden = true;
      this.get("mode").textContent = meta.mode === "live" ? "Live feed" : "Snapshot";
      this.get("mode").classList.toggle("online",meta.mode === "live");
      this.get("checked").textContent = meta.checkedAt ? "Checked " + dateTime(meta.checkedAt) : "";
      this.get("newest").textContent = events.length ? "Newest " + dateTime(events.at(-1).at) : "";
      const previous = this.events[this.position]?.id;
      const changed = JSON.stringify(this.events) !== JSON.stringify(events);
      this.events = events;
      this.get("empty").textContent = "No public events available.";
      this.get("empty").hidden = !!events.length;
      this.get("content").hidden = !events.length;
      if (!events.length) {
        this.pause();
        this.position = -1;
        return;
      }
      if (!changed) return;
      const anchor = events.findIndex(e => e.id === previous);
      this.position = this.follow ? events.length-1 : Math.max(0,anchor);
      this.history();
      this.render(previous !== events[this.position].id);
    }, message => {
      const warn = this.get("warn");
      warn.hidden = false;
      warn.textContent = message;
      const mode = this.get("mode");
      mode.classList.remove("online");
      mode.textContent = this.events.length ? "Stale" : "Unavailable";
      if (!this.events.length) this.get("checked").textContent = "";
    });
  }
  disconnectedCallback() {
    this.pause();
    this.resize.disconnect();
    this.stop?.();
  }
  pause() {
    clearInterval(this.timer);
    this.timer = null;
    const play = this.get("play");
    play.innerHTML = icon("play");
    play.title = "Play replay";
    play.setAttribute("aria-label", play.title);
  }
  start(position) {
    this.jump(position);
    const play = this.get("play");
    play.innerHTML = icon("pause");
    play.title = "Pause replay";
    play.setAttribute("aria-label",play.title);
    this.timer = setInterval(() => {
      this.position = Math.min(this.position+1,this.events.length-1);
      this.render(true);
      if (this.position === this.events.length-1) this.pause();
    }, 2000 / +this.get("speed").value);
  }
  jump(index, follow = false) {
    this.pause();
    this.follow = follow;
    this.position = Math.min(this.events.length-1,Math.max(index,0));
    this.render(true);
  }
  history() {
    this.activity();
    const ticks = this.get("ticks");
    ticks.replaceChildren();
    const stride = Math.ceil(this.events.length / 180);
    for (let i=0; i<this.events.length; i+=stride) {
      const tick = el("i", this.events[i].source);
      const kinds = this.events.slice(i,i+stride).map(e => e.kind);
      if (kinds.some(k => k === "failure" || k === "blocker")) tick.classList.add("failure");
      if (kinds.some(k => k === "release" || k === "outcome")) tick.classList.add("outcome");
      ticks.append(tick);
    }
  }
  activity() {
    const g = this.get, list = g("list"), source = g("source").value;
    list.replaceChildren();
    for (let i=this.events.length-1; i>=0; i--) {
      const e = this.events[i];
      if (source && e.source !== source) continue;
      if (this.filter && !(this.deps ? [e.task,...e.depends_on] : [e.actor,e.to]).includes(this.filter)) continue;
      const row = el("button","event");
      const head = el("span","event-info");
      head.append(el("time","",time(e.at)),el("span","kind "+alertKind(e),nameOf(e.kind)),el("code","",e.task));
      row.id = "row-" + i;
      row.title = dateTime(e.at);
      row.append(head,el("strong","",verb(e)),el("span","summary",e.summary),provenance(e.source));
      row.onclick = () => this.jump(i);
      list.append(row);
    }
    const count = list.childElementCount;
    g("matches").textContent = (this.filter ? this.filter+" / " : "") + count + (count === 1 ? " event" : " events") + " · UTC";
    g("clear").hidden = !this.filter && !source;
    if (!list.childElementCount) list.append(el("p","none","No matching events."));
    this.mark();
  }
  mark() {
    const list = this.get("list");
    list.querySelector("[aria-current]")?.removeAttribute("aria-current");
    const selected = this.get("row-" + this.position);
    if (!selected) return;
    selected.setAttribute("aria-current","step");
    if (selected.offsetTop < list.scrollTop ||
        selected.offsetTop+selected.offsetHeight > list.scrollTop+list.clientHeight) {
      list.scrollTop = selected.offsetTop;
    }
  }
  render(animate) {
    const g = this.get, count = this.position+1, e = this.events[this.position];
    const seen = this.events.slice(0,count);
    g("actors").textContent = actorsOf(seen).length;
    g("tasks").textContent = unique(seen.map(item => item.task)).length;
    g("outcomes").textContent = seen.filter(item => item.source === "verified" && ["outcome","release"].includes(item.kind)).length;
    g("total").textContent = count;
    g("meter").replaceChildren();
    g("shares").replaceChildren();
    for (const source of Object.keys(labels)) {
      const total = seen.filter(item => item.source === source).length;
      const section = el("i",source);
      section.style.flexGrow = total;
      g("meter").append(section);
      const label = provenance(source);
      label.append(el("b","",total));
      g("shares").append(label);
    }
    const tags = el("div","tags");
    tags.append(el("span","kind "+alertKind(e),nameOf(e.kind)),el("code","",e.task),provenance(e.source));
    const title = el("div","current-title");
    title.append(el("strong","",verb(e)), tags);
    const related = el("div","related");
    if (e.depends_on.length) related.append(el("span","","Depends on "+e.depends_on.join(", ")));
    related.append(e.evidence.length ? evidence(e) : el("span","","No evidence linked"));
    g("selected").replaceChildren(title,el("p","",e.summary),related);
    g("when").textContent = dateTime(e.at);
    g("position").textContent = count + " / " + this.events.length;
    g("cursor").max = this.events.length;
    g("cursor").value = count;
    g("cursor").setAttribute("aria-valuetext","Event " + count + " at " + dateTime(e.at));
    g("back").disabled = count === 1;
    g("next").disabled = count === this.events.length;
    g("latest").disabled = this.follow;
    g("latest").textContent = this.follow ? "Latest" : "Jump to latest";
    for (const id of ["play","restart","cursor"]) g(id).disabled = this.events.length < 2;
    this.mark();
    this.map(animate);
  }
  map(animate) {
    if (this.position < 0) return;
    const g = this.get, graph = g("graph"), width = graph.clientWidth;
    if (!width) return;
    this.width = width;
    const seen = this.events.slice(0,this.position+1), e = seen.at(-1);
    const ids = this.deps ? taskIds(seen) : actorsOf(seen);
    const links = relationGraph(seen,this.deps);
    const {height,points} = layout(ids,links,width);
    const drawing = svg("svg",{width:"100%",height,"aria-hidden":"true"});
    graph.replaceChildren(drawing);
    g("agents").setAttribute("aria-pressed",String(!this.deps));
    g("deps").setAttribute("aria-pressed",String(this.deps));
    g("map-title").textContent = this.deps ? "Task map" : "Agent network";
    g("key").textContent = this.deps ? "Prerequisite → dependent task" : "Sender → recipient";
    if (!links.length) g("key").textContent = this.deps ? "No dependencies recorded yet" : "No directed exchanges recorded yet";
    g("edges").textContent = links.map(link => link.label).join(", ");
    for (const {from,to} of links) {
      const active = this.deps ? e.depends_on.includes(from) && e.task === to : e.actor === from && e.to === to;
      const [sx,sy] = points.get(from), [tx,ty] = points.get(to);
      const angle = Math.atan2(ty-sy,tx-sx);
      const cx = (sx+tx)/2-17*Math.sin(angle), cy = (sy+ty)/2+17*Math.cos(angle);
      const endAngle = Math.atan2(ty-cy,tx-cx);
      const x = tx-31*Math.cos(endAngle), y = ty-31*Math.sin(endAngle);
      const d = "M"+sx+" "+sy+" Q"+cx+" "+cy+" "+x+" "+y;
      drawing.append(svg("path",{d,class:active?"edge active":"edge"}));
      drawing.append(svg("path",{d:"M-8 -4 0 0 -8 4",transform:"translate("+x+" "+y+") rotate("+endAngle*180/Math.PI+")",class:active?"edge active":"edge"}));
      if (active && animate) drawing.append(svg("path",{d,class:"trace",pathLength:100}));
    }
    for (const [id,[x,y]] of points) {
      const focus = id === (this.deps ? e.task : e.actor);
      const related = this.deps ? e.depends_on.includes(id) : e.to === id;
      const node = el("button","node"+(focus?" focus":"")+(related?" target":"")+(focus && animate?" pulse":""));
      node.style.left = x + "px";
      node.style.top = y + "px";
      const label = this.deps ? id : nameOf(id);
      const initials = id.includes("-") ? id.split("-").map(part=>part[0]).join("").slice(0,2) : id.slice(0,2);
      const symbol = this.deps ? id.slice(0,4) : id === "github" ? "GH" : initials.toUpperCase();
      node.title = "Filter activity by " + label;
      node.setAttribute("aria-label",node.title);
      node.setAttribute("aria-pressed",String(id === this.filter));
      node.append(el("span","orb",symbol),el("span","caption",label));
      node.onclick = () => {
        this.filter = this.filter === id ? "" : id;
        for (const candidate of graph.querySelectorAll(".node")) candidate.setAttribute("aria-pressed",String(candidate === node && !!this.filter));
        this.activity();
      };
      graph.append(node);
    }
  }
}
if (!customElements.get("outcome-live")) customElements.define("outcome-live",OutcomeLive);
