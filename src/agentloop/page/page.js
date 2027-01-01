// The page: this machine's loops, started, stopped and killed; their settings and the
// machine's; the workers; and each loop's output as it comes, in the script's colours.
//
// Plain JavaScript, no framework and no build step. Every text from the server goes in through
// textContent, never as markup. Every write sends the version of the file it read, and a write
// refused because the file changed since (409) reads it again.

"use strict";

// What each run setting does, in a line (docs/settings.md, "Run settings").
const SETTINGS = {
  routes: "The model and effort a session gets: a triage, and a build by its item's complexity; voice is the call that cleans up a voice message's transcript, and file the one that files an item from a quick-add request. A Codex or an OpenCode Go worker takes only the efforts: its models are in codexRoutes or opencodeRoutes.",
  codexRoutes: "On a Codex worker, the model, effort or both each kind of session gets, over the efforts of routes; a model left empty is Codex's own default. A worker's own routes go over these.",
  opencodeRoutes: "On an OpenCode Go worker, as codexRoutes on a Codex one: the model, effort or both each kind of session gets; a model left empty is glm-5.3. A worker's own routes go over these.",
  autoWorkers: "How each worker takes part in an auto loop's pick: exclude leaves it out, include judges it with the rest, force picks it first whatever weekly usage it has left, while its 5-hour window has room. One not set is include on Claude, exclude on Codex and OpenCode Go.",
  workerTags: "Which items each worker may take in this loop, by the tracker's tags: an item must have every tag under must have, and none under must not have. A worker with neither takes any item. An auto loop picks, for each item, among the workers its tags allow.",
  escalation: "The route a build moves to once its route's model has had its go at the item. Only on a Claude worker.",
  buildAfterTriage: "The complexities a triage that leaves its item ready goes straight on to build, in the same session: at the item's own effort if higher, and not when its route is on a higher model.",
  buildInTriageUpTo: "A triage goes on to build an item of this many points or fewer, whatever its complexity.",
  trial: "Until a date, builds of one complexity up to some points go on another route, to try it. Only on a Claude worker.",
  askEveryMinutes: "While a usage limit is waited out, how often to ask whether it has lifted sooner.",
  chainUpTo: "How many items one session may work, going on to the one it asks for.",
  repeatUpTo: "Stop once sessions on one model have left an item at the same stage this many times.",
  chainContextUpTo: "A session goes on to another item only while its context is under this many tokens.",
  model: "Every session on this model, at its default effort, whatever its route. Only on a Claude worker.",
  push: "Pull before each session and push its commit after it; a conflict is given to the session to resolve.",
  pushTries: "How many times a push refused because another loop pushed first is replayed and tried again.",
  autoStart: "When the queue is empty, wait for work rather than end; the Auto button in the loop's row sets this.",
  autoStartMinutes: "While it waits for work, how often to look for an item.",
  acceptDefinition: "When the project's definition changes: auto goes on with it at once, ask runs no more sessions until the change is accepted.",
  setup: "Run the setup script the project's definition names for this system before its sessions: auto runs it when it changes, off never does.",
  leftSessions: "Take no item once a file changed before a session and again has been left uncommitted this many sessions in a row.",
  leftHours: "Take no item once such a file has been left uncommitted this many hours.",
  resumeUpTo: "How many times a session cut off before its commit is taken up again as the loop starts, those you killed not counted; then its item is flagged for you, and its changes kept on a branch. 0 never does.",
  minFreeGB: "Begin no item while a drive the loop writes to has fewer gigabytes free than this, or than a tenth of the drive where that is less; 0 never waits.",
  scratchDir: "The folder sessions' scratch folders are made in, by its full path, for a drive with more room; empty is the loop's own folder.",
  transcribe: "The speech-to-text engine that transcribes voice messages before an item is taken, and its own keys as JSON; off leaves them for a loop that transcribes.",
  transcribeOnly: "Only transcribe voice messages, for this project's other loops, and never take an item into work; needs transcribe on.",
};
const ENGINES = ["off", "whisper", "openai"];

// The programs a worker's sessions run on, by its `engine` (docs/settings.md, "Workers"): how the
// page names each, its account's folder, and what is to be said beside that folder.
const PROGRAMS = {
  claude: { label: "Claude", home: "~/.claude", example: "~/.claude-account3", variable: "CLAUDE_CONFIG_DIR", note: "" },
  codex: { label: "Codex", home: "~/.codex", example: "~/.codex-modeller", variable: "CODEX_HOME",
    note: "A custom provider, an open model and MCP servers need no setting here: they go in the folder's own config.toml, which Codex reads and AgentLoop never writes." },
  opencode: { label: "OpenCode Go", home: "~/.codex-opencode", example: "~/.codex-opencode-b", variable: "CODEX_HOME",
    note: "An experiment: OpenCode Go's models, run by Codex, which has to be installed. The folder is one of Codex's for these sessions alone, and needs no login: the worker signs in with an API key of OpenCode's, whose variable you name in its Edit." },
};
const engineOf = (worker) => worker.engine || "claude";
const folderText = (engine, folder) => folder || `the default account (${PROGRAMS[engine].home})`;
const COMPLEXITIES = ["trivial", "low", "medium", "high", "unassigned"];
const ROUTE_KEYS = ["triage", ...COMPLEXITIES, "voice", "file"];
// The run settings whose layers merge route by route (config.ROUTE_SETTINGS).
const ROUTE_SETTINGS = ["routes", "codexRoutes", "opencodeRoutes", "autoWorkers", "workerTags"];
// What a worker's mode in autoWorkers may be (config.AUTO_MODES), and its mode when not named.
const AUTO_MODES = ["exclude", "include", "force"];
const autoDefault = (worker) => (engineOf(worker) === "claude" ? "include" : "exclude");
const INTEGERS = ["buildInTriageUpTo", "chainUpTo", "repeatUpTo", "chainContextUpTo", "pushTries", "leftSessions", "resumeUpTo", "minFreeGB"];
// The SGR codes colours.py writes, by the class the page draws each in.
const SGR = {
  30: "black", 31: "darkred", 32: "darkgreen", 33: "darkyellow", 34: "darkblue", 35: "darkmagenta", 36: "darkcyan", 37: "gray",
  90: "darkgray", 91: "red", 92: "green", 93: "yellow", 94: "blue", 95: "magenta", 96: "cyan", 97: "white",
};
// A pane keeps this many lines: a long run does not grow the page without end.
const MAX_LINES = 4000;
const POLL_MS = 5000;
const OUTPUT_MS = 500;
const PANE_MIN_WIDTH = 420;

const state = {
  loops: [], loopsVersion: null, tree: [], treeSaves: 0,
  settings: null, settingsVersion: null, appDefaults: null, codexModels: [], opencodeModels: [], opencodeAsked: false, autoLeftOut: {},
  accounts: null, accountsAsked: null,
  panes: new Map(), active: null,
};

// Small helpers

function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "text") el.textContent = value;
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (value === true) el.setAttribute(key, "");
    else el.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false || child === "") continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

// Text on one line, cut where its place ends, and whole when pointed at: what changes on the page
// must not move the rest of it (item steady-page).
function cut(text, attrs = {}) {
  return h("span", { title: text, ...attrs, class: `cut ${attrs.class || ""}`.trim(), text });
}

const $ = (id) => document.getElementById(id);
const copy = (value) => JSON.parse(JSON.stringify(value ?? null));

class ApiError extends Error {
  constructor(status, data) {
    super(data && data.error ? data.error : `The server answered ${status}.`);
    this.status = status;
    this.data = data || {};
  }
}

async function api(method, path, body) {
  const options = { method, headers: {}, credentials: "same-origin" };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const answer = await fetch(path, options);
  let data = null;
  try { data = await answer.json(); } catch (_) { data = null; }
  if (!answer.ok) throw new ApiError(answer.status, data);
  return data;
}

let messageTimer = null;
function say(text, error) {
  const el = $("message");
  $("message-text").textContent = text;
  el.classList.toggle("error", !!error);
  el.hidden = !text;
  clearTimeout(messageTimer);
  if (text && !error) messageTimer = setTimeout(() => { el.hidden = true; }, 6000);
}

function failed(error) {
  if (error instanceof ApiError && error.status === 401) {
    // The token changed under the page (the server started again with another): to the form.
    location.assign("/signin.html");
  } else {
    say(error.message || String(error), true);
  }
}

function money(value) {
  return "$" + (Number(value) || 0).toFixed(2);
}

// What a run has used: dollars, and the tokens no price is known for, which are never made into
// dollars (item codex-usage).
function costText(status) {
  const tokens = status.unpriced || 0;
  const said = tokens >= 1000 ? `${Math.round(tokens / 1000)}k tokens` : `${tokens} tokens`;
  if (!tokens) return status.alive || status.cost ? money(status.cost) : "";
  return status.cost ? `${money(status.cost)} + ${said}` : said;
}

function trackerText(tracker) {
  return tracker ? tracker.server : "";
}

function routeText(route) {
  return route ? `${route.model}/${route.effort}` : "";
}

// The run settings' layers, merged as config.effective_settings merges them: routes per key,
// every other key replaced.
function merged(...layers) {
  const out = {};
  for (const layer of layers) {
    for (const [key, value] of Object.entries(layer || {})) {
      if (ROUTE_SETTINGS.includes(key)) out[key] = { ...(out[key] || {}), ...copy(value) };
      else out[key] = copy(value);
    }
  }
  return out;
}

function valueText(key, value) {
  if (value === null || value === undefined) return key === "trial" ? "none" : key === "model" ? "each route's own" : key === "scratchDir" ? "the loop's own folder" : "";
  if (key === "routes") return ROUTE_KEYS.map((k) => `${k} ${routeText(value[k])}`).join(", ");
  if (ROSTERS[key]) {
    const set = ROUTE_KEYS.filter((k) => value[k] && (value[k].model || value[k].effort));
    return set.length ? set.map((k) => `${k} ${[value[k].model || "default", value[k].effort].filter(Boolean).join("/")}`).join(", ")
      : `${ROSTERS[key].standard}, at the efforts of routes`;
  }
  if (key === "escalation") return routeText(value);
  if (key === "autoWorkers") {
    const set = Object.entries(value).map(([name, mode]) => `${name} ${mode}`);
    return [...set, "others: Claude include, Codex and OpenCode Go exclude"].join(", ");
  }
  if (key === "workerTags") {
    const set = Object.entries(value).map(([name, rule]) => [name, tagRuleText(rule)]).filter(([, text]) => text);
    return set.length ? set.map(([name, text]) => `${name} ${text}`).join("; ") : "every worker takes any item";
  }
  if (key === "buildAfterTriage") return value.length ? value.join(", ") : "none";
  if (key === "push" || key === "autoStart" || key === "transcribeOnly") return value ? "on" : "off";
  if (key === "trial") return `until ${value.until}: ${value.complexity} up to ${value.upTo} points on ${routeText(value.route)}`;
  if (key === "transcribe") {
    const { engine, ...rest } = value;
    return Object.keys(rest).length ? `${engine} ${JSON.stringify(rest)}` : String(engine);
  }
  return String(value);
}

// Views

function showView() {
  const view = (location.hash || "#loops").slice(1);
  for (const name of ["loops", "machine"]) {
    $(`view-${name}`).hidden = name !== view;
  }
  for (const a of document.querySelectorAll(".top nav a")) a.classList.toggle("active", a.dataset.view === view);
  if (view === "machine") renderMachine();
  // Nothing hidden can be measured, so what is cut is looked for again once it shows.
  else fitMore();
}

// Reading what the server holds

async function readLoops() {
  // An answer from before an arrangement was saved would undo it on the page: asked again.
  let data;
  let saves;
  do {
    saves = state.treeSaves;
    data = await api("GET", "/api/loops");
  } while (saves !== state.treeSaves);
  state.loops = data.loops;
  state.tree = data.tree || [];
  state.loopsVersion = data.version;
  state.loginStart = data.loginStart || null;
  state.stopAll = data.stopAll || null;
  renderLoops();
}

function openAlive() {
  for (const loop of state.loops) {
    if (loop.status.alive && !state.panes.has(loop.name)) openPane(loop.name, false);
  }
}

async function loadLoops() {
  await readLoops();
  openAlive();
}

async function loadSettings() {
  const data = await api("GET", "/api/settings");
  state.settings = data.settings;
  state.settingsVersion = data.version;
  state.appDefaults = data.appDefaults;
  state.codexModels = data.codexModels || [];
  state.autoLeftOut = data.autoLeftOut || {};
}

// The engines whose models are their own, by the run setting that names those for each route: the
// models the page offers, and what one left empty is.
const ROSTERS = {
  codexRoutes: { engine: "codex", models: () => state.codexModels, empty: "Codex's default", standard: "Codex's default model" },
  opencodeRoutes: { engine: "opencode", models: () => state.opencodeModels, empty: "glm-5.3", standard: "glm-5.3" },
};
const rosterOf = (engine) => Object.keys(ROSTERS).find((key) => ROSTERS[key].engine === engine);

// The models such a route is offered (items codex-models, opencode-go), as datalists the page keeps
// one of: the models, shown by name, and the efforts of each, or of them all for a model not among
// them. Only an offer: any name may be typed, another provider's model too.
function rosterLists(key) {
  const { engine, models } = ROSTERS[key];
  const all = [...new Set(models().flatMap((m) => m.efforts))];
  const lists = [[`${engine}-models`, models().map((m) => [m.model, m.name])],
    [`${engine}-efforts`, all.map((e) => [e, ""])],
    ...models().map((m) => [`${engine}-efforts-${m.model}`, m.efforts.map((e) => [e, ""])])];
  for (const [id, options] of lists) {
    const list = $(id) || document.body.appendChild(h("datalist", { id }));
    list.replaceChildren(...options.map(([value, label]) => h("option", { value, label: label || null })));
  }
}

// OpenCode Go's models come from the net, so they are asked for once a route is to be offered them, and
// the lists filled when they are there. The server asks for none while no worker is on Go.
function askOpencodeModels() {
  const used = ((state.settings || {}).workers || []).some((w) => engineOf(w) === "opencode");
  if (state.opencodeAsked || !used) return;
  state.opencodeAsked = true;
  api("GET", "/api/opencode-models").then((data) => {
    state.opencodeModels = data.models || [];
    state.opencodeAsked = state.opencodeModels.length > 0;
    rosterLists("opencodeRoutes");
  }).catch(() => { state.opencodeAsked = false; });
}

// A model and an effort input for a route of the run setting `key`, or of a worker of its engine,
// offered the roster: the efforts offered follow the model typed.
function rosterRouteInputs(key, route, name, empty = ROSTERS[key].empty) {
  const { engine, models } = ROSTERS[key];
  rosterLists(key);
  if (engine === "opencode") askOpencodeModels();
  const model = h("input", { class: "short", value: route.model || "", placeholder: empty, list: `${engine}-models`, "aria-label": `${name} model` });
  const effort = h("input", { class: "short", value: route.effort || "", placeholder: "effort", "aria-label": `${name} effort` });
  const follow = () => {
    const known = models().some((m) => m.model === model.value.trim());
    effort.setAttribute("list", known ? `${engine}-efforts-${model.value.trim()}` : `${engine}-efforts`);
  };
  model.addEventListener("input", follow);
  // The models may have come since the inputs were drawn.
  effort.addEventListener("focus", follow);
  follow();
  return [model, effort];
}

// Each program answers for its accounts in a second or two, so the page asks once and keeps the answer
// until it is asked again.
function loadAccounts(again) {
  if (!state.accountsAsked || again) {
    state.accountsAsked = api("GET", "/api/accounts").then((data) => {
      state.accounts = data;
      if (!$("view-machine").hidden) renderMachine();
      renderLoops();
      return data;
    });
    state.accountsAsked.catch(() => { state.accountsAsked = null; });
  }
  return state.accountsAsked;
}

function workerOf(name) {
  return state.accounts ? state.accounts.workers.find((w) => w.name === name) : null;
}

// The loops

// Items held, by a mention, for accounts no running loop here signs in as (item assign-bot): each
// loop says the account it is and what it saw held for others - by username, compared here, and
// by display name, shown - and the page can only know this machine's loops: a loop elsewhere may
// well run the bot.
function unrunBots(loop) {
  const others = loop.status.others || [];
  if (!others.length) return [];
  const tracker = trackerText(loop.tracker);
  const running = new Set(state.loops
    .filter((l) => l.status.alive && l.status.account && trackerText(l.tracker) === tracker)
    .map((l) => l.status.account));
  return others.filter((o) => !(o.bots || []).some((b) => running.has(b)));
}

// A time the server sent - when the loop was started again by serve (item autoloops-start), when a
// paused loop goes on or a window resets - in the reader's zone: the time alone today, else the day
// too. The server's own text is in the machine's zone (item usage-limit-reset-local-time).
function whenText(at) {
  const when = new Date(at);
  if (isNaN(when)) return at;
  const time = when.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return when.toDateString() === new Date().toDateString() ? time : `${when.toLocaleDateString([], { weekday: "short" })} ${time}`;
}

// A usage line with each window's reset said in the reader's zone (item usage-limit-reset-local-time):
// the loop writes it in the machine's, a container's being UTC unless given TZ. `resets` is when each
// window resets, by the name the line gives it, in seconds; a window it does not name keeps its text.
function localResets(line, resets) {
  if (!line || !resets) return line;
  return line.replace(/(5-hour|weekly)( \d+% used), resets [^;]*/g, (whole, name, used) =>
    resets[name] ? `${name}${used}, resets ${whenText(resets[name] * 1000)}` : whole);
}

// Whether a loop with Auto start on is not running because its last run ended on an empty queue.
const endedEmpty = (s) => !s.alive && !!s.comesBack && s.endedBy === "empty";

// The loops nobody ended that are not running (item autoloops-start): serve starts them again as
// it starts, so these are mostly ones it could not start, or ones that ended since it did.
// Everything stopped at once (item stop-everything): the server ends the loops, and then itself.
function askStopAll() {
  const alive = state.loops.filter((l) => l.status.alive);
  const working = alive.filter((l) => l.status.item).length;
  $("stop-all-text").textContent = !alive.length ? "No loop is running."
    : `${alive.length === 1 ? "1 loop is" : `${alive.length} loops are`} running, ${working || "none"} with an item at work.` +
      (working ? " Items at work can be finished first, or killed now: a killed session's changes are left uncommitted, and the loop's next start carries it on." : "");
  $("stop-all-kill").hidden = !working;
  $("stop-all-finish").textContent = working ? "Stop after their items" : "Stop";
  $("stop-all-dialog").showModal();
}

async function stopAll(kill, quit) {
  $("stop-all-dialog").close();
  try {
    state.stopAll = (await api("POST", "/api/stop-all", { kill, quit })).stopAll;
    drawStopAll();
  } catch (error) {
    failed(error);
  }
}

async function stayOpen() {
  try {
    state.stopAll = (await api("POST", "/api/stop-all/stay", {})).stopAll;
    drawStopAll();
  } catch (error) {
    failed(error);
  }
}

// The one line under the loops, there also when it says nothing, so that the output under it stays in
// place (item steady-page): that everything is stopping, or else which loops wait to come back.
let standing = "";
function drawStanding() {
  const now = state.stopAll;
  $("stop-all").disabled = !!now;
  const left = state.loops.filter((l) => l.status.alive).map((l) => l.name);
  const text = now ? stoppingText(now, left) : comingBackText();
  // Drawn only when it says something else, so that its buttons keep the keyboard.
  const drawn = JSON.stringify([text, now, left.length]);
  if (drawn === standing) return;
  standing = drawn;
  moreOf.delete("standing");
  $("standing").replaceChildren(...(!text ? [] : [
    h("span", { class: "with-more" }, cut(text, { class: now ? "" : "note" }), moreButton("standing", "The whole of it", [{ text }])),
    now && !now.kill && left.length ? h("button", { type: "button", class: "danger", onclick: () => {
      if (confirm("Kill the loops still running? Their changes are left uncommitted, and the next start carries them on.")) stopAll(true, now.quit);
    } }, "Kill them now") : null,
    now && now.quit ? h("button", { type: "button", onclick: stayOpen }, "Keep it open") : null,
  ].filter(Boolean)));
}

function stoppingText(now, left) {
  return (left.length ? `${now.kill ? "Killing" : "Stopping, once their items are done"}: ${left.join(", ")}.` : "Every loop has ended.") +
    (now.quit ? " AgentLoop then closes." : "");
}

// The server is gone, as it was asked to be: said instead of an error at each look.
function closed(error) {
  if (error instanceof ApiError || !state.stopAll || !state.stopAll.quit) return false;
  say("AgentLoop has closed, and no loop is running. Start it again with: agentloop serve --open", true);
  $("standing").replaceChildren();
  standing = "";
  return true;
}

function comingBackText() {
  const back = state.loops.filter((l) => !l.status.alive && l.status.comesBack);
  if (!back.length) return "";
  const names = back.map((l) => l.name).join(", ");
  return `${back.length === 1 ? `${names} is` : `${names} are`} waiting to come back: nobody stopped ${back.length === 1 ? "it" : "them"}, ` +
    `and agentloop serve starts ${back.length === 1 ? "it" : "them"} again when it starts. ` +
    // One in another loop's way cannot be started here: its row says what to do.
    (back.every((l) => l.status.busy) ? `${back.length === 1 ? "Its row says" : "Their rows say"} what keeps ${back.length === 1 ? "it" : "them"} from starting now.`
      : `Start ${back.length === 1 ? "it" : "them"} here, or start serve again.`) +
    // Serve not started at login here, where it could be (item loginstart).
    (state.loginStart && state.loginStart.supported && !state.loginStart.on
      ? ` To have ${back.length === 1 ? "it" : "them"} come back after a restart without opening anything, start serve at login: agentloop login-start on.`
      : "");
}

// How many loops there are, and how many are doing what (item loops-summary): each state runner.py
// gives a loop is in one group, so the counts add up to the total. The dot is the rows' own, by
// the state named first.
const SUMMARY = [
  ["running", ["running", "starting", "setting-up", "stopping"]],
  ["standing by", ["waiting", "paused", "held"]],
  ["idle", ["idle"]],
  ["stopped", ["stopped"]],
  ["stopped with an error", ["failed"]],
];

// The loops given, counted so: a dot and a number for each group that has any.
function stateCounts(loops) {
  const groups = SUMMARY.map(([label, states]) => ({ label, states, counts: new Map(), total: 0 }));
  for (const { status: s } of loops) {
    // A state this page does not know, a newer server's say, is still counted.
    const group = groups.find((g) => g.states.includes(s.state)) || groups.find((g) => g.label === (s.alive ? "standing by" : "stopped"));
    group.total += 1;
    group.counts.set(s.state, (group.counts.get(s.state) || 0) + 1);
  }
  return groups.filter((g) => g.total).map((g) => {
    // The states are named where the group's label does not say them already.
    const states = [...g.counts].map(([name, n]) => `${n} ${name}`).join(", ");
    const same = g.counts.size === 1 && g.counts.has(g.label);
    const text = `${g.total} ${g.label}${same ? "" : ` (${states})`}`;
    return h("span", { role: "img", title: text, "aria-label": text }, h("span", { class: `dot ${g.states[0]}` }), String(g.total));
  });
}

function drawSummary() {
  const all = state.loops.length;
  const el = $("loops-summary");
  el.hidden = !all;
  const allText = `${all} ${all === 1 ? "loop" : "loops"}`;
  el.replaceChildren(h("span", { role: "img", title: allText, "aria-label": allText, text: String(all) }), ...stateCounts(state.loops));
}

// The loops' order and groups (item loop-tree). The server keeps the tree - each entry a loop's name
// or a group, {name, loops}. A loop it does not name, one no one has placed, is gathered with the
// others of its tracker at each drawing (item loop-auto-group), and only a move saves where it is. A
// row is known by a key, its loop's name or its group's path of names, since every poll replaces the
// tree under it.

const CLOSED_GROUPS = "agentloop.closedGroups";
let arrangeOn = false;
let closedGroups = new Set();
try { closedGroups = new Set(JSON.parse(localStorage.getItem(CLOSED_GROUPS) || "[]")); } catch (_) { /* All are open. */ }

const loopKey = (name) => `loop:${name}`;
const groupKey = (path) => `group:${JSON.stringify(path)}`;

function keepClosed() {
  try { localStorage.setItem(CLOSED_GROUPS, JSON.stringify([...closedGroups])); } catch (_) { /* Kept until the page closes. */ }
}

// The tree as it is drawn, with the loops no one has placed in it. Where the placed loops of its tracker
// are all in one group, such a loop is beside them there; the others come after the tree, two or more
// of one tracker under a heading, a group like any other. `loose` is those loops and headings, and
// `headings` gives each heading its tracker's address.
function wholeTree(tree = state.tree) {
  const top = copy(tree);
  const placed = new Map(entriesOf(top).filter((e) => !e.path).map((e) => [e.item, e]));
  const trackers = new Map();
  for (const loop of state.loops) {
    const address = trackerText(loop.tracker);
    const key = JSON.stringify([loop.server || null, address]);
    if (!trackers.has(key)) trackers.set(key, { address, placed: [], loose: [] });
    const its = trackers.get(key);
    if (placed.has(loop.name)) its.placed.push(placed.get(loop.name));
    else its.loose.push(loop.name);
  }
  const loose = new Set([...trackers.values()].flatMap((t) => t.loose));
  const rest = [];
  for (const its of trackers.values()) {
    if (!its.loose.length) continue;
    const [first] = its.placed;
    const shared = first ? first.groups.filter((g, i) => its.placed.every((e) => e.groups[i] === g)) : [];
    if (!shared.length) {
      rest.push(its);
      continue;
    }
    const { loops } = shared[shared.length - 1];
    const last = Math.max(...its.placed.map((e) => loops.indexOf(e.groups[shared.length] || e.item)));
    loops.splice(last + 1, 0, ...its.loose);
  }
  const order = new Map(state.loops.map((l, i) => [l.name, i]));
  rest.sort((a, b) => order.get(a.loose[0]) - order.get(b.loose[0]));
  // A group is known by its name, so a heading's is one that no group beside it has.
  const names = new Set(top.filter((item) => typeof item !== "string").map((g) => g.name));
  const headings = new Map();
  for (const its of rest) {
    if (its.loose.length === 1) {
      top.push(its.loose[0]);
      continue;
    }
    let name = its.address.split("/").pop().replace(/\.os$/, "");
    if (names.has(name)) name = its.address;
    for (let n = 2; names.has(name); n += 1) name = `${its.address} (${n})`;
    names.add(name);
    const heading = { name, loops: its.loose };
    headings.set(heading, its.address);
    loose.add(heading);
    top.push(heading);
  }
  return { top, loose, headings };
}

// Every entry of a tree as it is drawn, top to bottom: its key, the list it is in and its place there,
// and the groups it is in, outermost first.
function entriesOf(list, groups = []) {
  return list.flatMap((item, index) => {
    const at = { item, list, index, groups };
    if (typeof item === "string") return [{ ...at, key: loopKey(item) }];
    const path = [...groups.map((g) => g.name), item.name];
    return [{ ...at, key: groupKey(path), path }, ...entriesOf(item.loops, [...groups, item])];
  });
}

function entryAt(top, key) {
  const found = entriesOf(top).find((e) => e.key === key);
  if (!found) throw new Error("It is not there any more: the loops were arranged elsewhere meanwhile.");
  return found;
}

// The entries to draw: all but those in a closed group. A heading's has its tracker's `address`.
function shownEntries() {
  const { top, headings } = wholeTree();
  let closed = null;
  return entriesOf(top).filter((e) => {
    if (closed && e.groups.includes(closed)) return false;
    closed = e.path && closedGroups.has(e.key) ? e.item : null;
    return true;
  }).map((e) => ({ ...e, address: headings.get(e.item) }));
}

function loopsIn(group) {
  return entriesOf(group.loops).filter((e) => !e.path).map((e) => loopOf(e.item)).filter(Boolean);
}

// Each change is made on the tree as it is once the one before it is saved, so quick presses add up.
let arranging = Promise.resolve();
function rearrange(change) {
  const done = arranging.then(() => saveTree(change));
  arranging = done.catch(() => {});
  return done;
}

// What is drawn where, whatever the groups are called.
const shapeOf = (list) => JSON.stringify(list, (key, value) => (key === "name" ? undefined : value));

// Takes out of a changed tree the loose loops and headings that are drawn in the same place without
// being saved, so that a move places what was moved and only what would otherwise jump from its place.
function leaveOut(top, loose) {
  const wanted = shapeOf(top);
  const isLoose = (item) => loose.has(item) && (typeof item === "string" || item.loops.every(isLoose));
  // From the bottom, since a loose one is drawn after all that are placed, and a heading before its
  // loops. One that has to stay may be let go once another is out.
  const tries = [...top].reverse().flatMap((item) => [item, ...(item.loops ? entriesOf(item.loops).map((e) => e.item).reverse() : [])]);
  for (let again = true; again;) {
    again = false;
    for (const item of tries) {
      const at = isLoose(item) && entriesOf(top).find((e) => e.item === item);
      if (!at) continue;
      at.list.splice(at.index, 1);
      if (shapeOf(wholeTree(top).top) === wanted) again = true;
      else at.list.splice(at.index, 0, item);
    }
  }
}

// `change` alters the tree in place and answers what it placed, if anything: an entry or a list of
// them. A heading is placed with all its loops.
async function saveTree(change) {
  const { top, loose } = wholeTree();
  const before = JSON.stringify(top);
  const closed = new Set(entriesOf(top).filter((e) => e.path && closedGroups.has(e.key)).map((e) => e.item));
  const placed = [change(top, loose)].flat();
  if (JSON.stringify(top) === before) return;
  for (const item of placed) {
    if (item && item.loops && loose.has(item)) item.loops.forEach((name) => loose.delete(name));
    loose.delete(item);
  }
  // A heading is over two loops at least.
  for (const item of [...top]) {
    if (item.loops && loose.has(item) && item.loops.length < 2) top.splice(top.indexOf(item), 1, ...item.loops);
  }
  // A closed group stays closed under the key its move or its new name gives it.
  const nowClosed = entriesOf(top).filter((e) => closed.has(e.item)).map((e) => e.key);
  leaveOut(top, loose);
  // Looked for in what is saved: a heading that is not gives way to a group of its name.
  const keys = new Set();
  for (const { key, path } of entriesOf(top)) {
    if (path && keys.has(key)) throw new Error(`There is a group named ${path[path.length - 1]} there already.`);
    keys.add(key);
  }
  state.treeSaves += 1;
  try {
    const data = await api("PUT", "/api/loop-tree", { version: state.loopsVersion, tree: top });
    state.tree = data.tree;
    state.loopsVersion = data.version;
  } catch (error) {
    if (error.status !== 409) throw error;
    await loadLoops().catch(() => {});
    throw new ApiError(409, { error: "The settings were changed since they were read; the loops are read again now: move it again." });
  } finally {
    state.treeSaves += 1;
  }
  closedGroups = new Set(nowClosed);
  keepClosed();
  renderLoops();
}

function takeOut(top, key) {
  const { list, index, item } = entryAt(top, key);
  list.splice(index, 1);
  return item;
}

function moveBy(key, step) {
  rearrange((top) => {
    const { list, index, item } = entryAt(top, key);
    const to = index + step;
    if (to < 0 || to >= list.length) return null;
    [list[index], list[to]] = [list[to], item];
    return item;
  }).catch(failed);
}

// `where` is "before", "after" or, for a group, "first" or "last" in it, of the entry `target`; with
// no target, the end of the list.
function moveTo(key, target, where) {
  return rearrange((top) => {
    const moving = entryAt(top, key).item;
    const by = target && entryAt(top, target);
    if (by && (by.item === moving || by.groups.includes(moving))) return null;
    takeOut(top, key);
    if (!by) top.push(moving);
    else if (where === "first") by.item.loops.unshift(moving);
    else if (where === "last") by.item.loops.push(moving);
    else by.list.splice(by.list.indexOf(by.item) + (where === "after" ? 1 : 0), 0, moving);
    return moving;
  });
}

// A new group in the place of what goes in it. What is among the loose ones at the end leaves them so:
// its group comes before them.
function groupUp(key, name) {
  return rearrange((top, loose) => {
    const { list, item, groups } = entryAt(top, key);
    const group = { name, loops: [item] };
    if (!loose.has(groups[0] || item)) list[list.indexOf(item)] = group;
    else {
      takeOut(top, key);
      const end = top.findIndex((other) => loose.has(other));
      top.splice(end < 0 ? top.length : end, 0, group);
    }
    return item;
  });
}

function ungroup(key) {
  rearrange((top) => {
    const { list, index, item } = entryAt(top, key);
    list.splice(index, 1, ...item.loops);
    return item.loops;
  }).catch(failed);
}

function toggleGroup(key) {
  if (!closedGroups.delete(key)) closedGroups.add(key);
  keepClosed();
  renderLoops();
}

function groupRow(entry) {
  const { key, path, item, address } = entry;
  const closed = closedGroups.has(key);
  const loops = loopsIn(item);
  const row = h("tr", { class: "loop-group" },
    h("td", { colspan: arrangeOn ? "7" : "8" }, dragHandle(key),
      h("button", { type: "button", class: "fold", "aria-expanded": String(!closed), "aria-label": `Loops of group ${path.join(" / ")}`, onclick: () => toggleGroup(key) },
        // A heading is told from a group made by hand by its weight.
        address ? h("span", { text: item.name, title: `The loops of ${address}, gathered by themselves` }) : h("strong", { text: item.name })),
      loops.length ? h("span", { class: "summary" }, stateCounts(loops)) : h("span", { class: "summary", text: "no loops" })),
    arrangeOn ? h("td", { class: "actions" }, arrangeButtons(entry)) : null);
  return row;
}

function arrangeButtons({ key, path, item, list, index }) {
  const what = path ? `group ${path.join(" / ")}` : item;
  const button = (text, label, onclick, disabled) =>
    h("button", { type: "button", class: "small", "aria-label": `${label} ${what}`, title: label, disabled, onclick }, text);
  return [
    button("↑", "Move up", () => moveBy(key, -1), index === 0),
    button("↓", "Move down", () => moveBy(key, 1), index === list.length - 1),
    button("Move to...", "Move to a group", () => askWhere(key)),
    path ? button("Rename", "Rename", () => askGroupName(key)) : null,
    path ? button("Ungroup", "Ungroup", () => ungroup(key)) : null,
  ];
}

// The dialog of Move to and of Rename: what it does is saved before it closes, so that a refusal is
// said in it.
let arrangeOpener = null;
function openArrange(title, ...body) {
  arrangeOpener = document.activeElement.getAttribute("aria-label");
  $("arrange-title").textContent = title;
  $("arrange-problem").hidden = true;
  $("arrange-body").replaceChildren(...body.filter(Boolean));
  $("arrange-dialog").showModal();
}

async function arrangeFromDialog(saving) {
  try {
    await saving;
    $("arrange-dialog").close();
  } catch (error) {
    $("arrange-problem").textContent = error.message || String(error);
    $("arrange-problem").hidden = false;
  }
}

function groupNameForm(label, value, act, save) {
  const input = h("input", { "aria-label": label, value, maxlength: "60", placeholder: "its name" });
  return h("form", { class: "group-name", onsubmit: (event) => {
    event.preventDefault();
    const name = input.value.trim();
    if (name) arrangeFromDialog(save(name));
    else input.focus();
  } }, h("label", {}, `${label} `, input), h("button", { type: "submit", class: "primary" }, act));
}

function askWhere(key) {
  const { top, loose } = wholeTree();
  const entries = entriesOf(top);
  const entry = entries.find((e) => e.key === key);
  if (!entry) return;
  const { item, groups } = entry;
  const parent = groups[groups.length - 1];
  const place = (text, depth, act) => {
    const button = h("button", { type: "button", onclick: () => arrangeFromDialog(act()) }, text);
    button.style.setProperty("--depth", depth);
    return button;
  };
  const places = entries.filter((e) => e.path && e.item !== item && !e.groups.includes(item) && e.item !== parent)
    .map((e) => place(e.item.name, e.groups.length, () => moveTo(key, e.key, "last")));
  // Out of its groups, it stays beside the one it was in: before a heading, which is after all that
  // is placed.
  if (parent) places.unshift(place("Out of every group", 0, () => moveTo(key, groupKey([groups[0].name]), loose.has(groups[0]) ? "before" : "after")));
  openArrange(`Move ${entry.path ? `the group ${item.name}` : item}`,
    places.length ? h("div", { class: "places" }, places) : null,
    groupNameForm("A new group", "", "Make it", (name) => groupUp(key, name)));
}

function askGroupName(key) {
  const entry = entriesOf(wholeTree().top).find((e) => e.key === key);
  if (!entry) return;
  openArrange(`Rename the group ${entry.item.name}`, groupNameForm("Name", entry.item.name, "Rename", (name) => rearrange((top) => {
    const { item } = entryAt(top, key);
    item.name = name;
    return item;
  })));
}

// A row dragged by its handle, by mouse, pen or touch. The rows are not drawn anew meanwhile
// (renderLoops): they would go from under the pointer. The buttons do all this too.
let drag = null;

function dragHandle(key) {
  return arrangeOn ? h("span", { class: "handle", title: "Drag to move", onpointerdown: (event) => startDrag(event, key) }) : null;
}

function startDrag(event, key) {
  if (event.button !== 0 || drag) return;
  event.preventDefault();
  const row = event.target.closest("tr");
  drag = { key, id: event.pointerId, row, over: null, target: null, where: null, undrawn: false };
  row.classList.add("dragged");
  document.body.classList.add("dragging");
  event.target.setPointerCapture(event.pointerId);
  event.target.addEventListener("pointermove", onDrag);
  event.target.addEventListener("pointerup", (up) => { onDrag(up); endDrag(true); });
  // After pointerup this finds the drag ended already.
  event.target.addEventListener("lostpointercapture", () => endDrag(false));
}

function onDrag(event) {
  if (!drag || event.pointerId !== drag.id) return;
  if (event.clientY < 40) window.scrollBy(0, -12);
  else if (event.clientY > window.innerHeight - 40) window.scrollBy(0, 12);
  if (drag.over) drag.over.classList.remove("drop-before", "drop-after", "drop-in");
  const rows = [...$("loops").rows];
  const y = event.clientY;
  // Below them all is the end of the list, out of every group.
  const row = rows.find((r) => r.getBoundingClientRect().bottom >= y) || null;
  drag.over = row || rows[rows.length - 1];
  drag.target = row ? row.dataset.key : null;
  drag.where = "after";
  if (row) {
    const box = row.getBoundingClientRect();
    const part = (y - box.top) / box.height;
    if (!row.classList.contains("loop-group")) drag.where = part < 0.5 ? "before" : "after";
    else if (part < 0.3) drag.where = "before";
    else if (!closedGroups.has(row.dataset.key)) drag.where = "first";
    else drag.where = part > 0.7 ? "after" : "last";
    const by = entriesOf(wholeTree().top);
    const moving = by.find((e) => e.key === drag.key);
    const target = by.find((e) => e.key === drag.target);
    if (!moving || !target || target.item === moving.item || target.groups.includes(moving.item)) {
      drag.over = null;
      drag.where = null;
      return;
    }
  }
  drag.over.classList.add({ before: "drop-before", after: "drop-after" }[drag.where] || "drop-in");
}

function endDrag(drop) {
  if (!drag) return;
  const { key, row, over, target, where, undrawn } = drag;
  drag = null;
  document.body.classList.remove("dragging");
  row.classList.remove("dragged");
  if (over) over.classList.remove("drop-before", "drop-after", "drop-in");
  if (undrawn) renderLoops();
  if (drop && where) moveTo(key, target, where).catch(failed);
}

// A button held down, by the pointer or by Space, in what renderLoops draws anew: the browser clicks
// only the button that had both the press and the release, so nothing is drawn between them (item
// lost-press). `timer` ends a press whose release gives no click.
let press = null;
const RELEASE_MS = 300;

function startPress(event) {
  const button = event.target instanceof Element && event.target.closest("button:not(:disabled)");
  if (!button || !button.closest("#loops, #loop-menu, #standing")) return;
  if (press) clearTimeout(press.timer);
  press = { undrawn: !!press && press.undrawn, timer: null };
}

// A click comes after the release, for a touch as an event of its own a little later. Released off
// the button, there is none.
function releasePress() {
  if (!press) return;
  clearTimeout(press.timer);
  press.timer = setTimeout(endPress, RELEASE_MS);
}

function endPress() {
  if (!press) return;
  const { undrawn, timer } = press;
  press = null;
  clearTimeout(timer);
  // Not at once: at a click the button's own handler is still to run, and looks for it on the page.
  if (undrawn) setTimeout(renderLoops, 0);
}

document.addEventListener("pointerdown", (event) => { if (event.isPrimary && event.button === 0) startPress(event); }, true);
document.addEventListener("pointerup", (event) => { if (event.isPrimary) releasePress(); }, true);
document.addEventListener("pointercancel", (event) => { if (event.isPrimary) endPress(); }, true);
// Space clicks when it is let go, Enter when it is pressed.
document.addEventListener("keydown", (event) => { if (event.key === " ") startPress(event); }, true);
document.addEventListener("keyup", (event) => { if (event.key === " ") releasePress(); }, true);
document.addEventListener("click", endPress, true);
// The release may go to another window, and never be told here.
window.addEventListener("blur", endPress);

function renderLoops() {
  const held = drag || press;
  if (held) {
    held.undrawn = true;
    return;
  }
  const body = $("loops");
  // Every row is drawn anew: the button that has the keyboard keeps it.
  const focused = body.contains(document.activeElement) ? document.activeElement.getAttribute("aria-label") : null;
  body.replaceChildren();
  $("no-loops").hidden = state.loops.length > 0;
  drawStanding();
  drawSummary();
  drawTabs();
  let striped = false;
  const draw = (row, entry) => {
    row.dataset.key = entry.key;
    row.style.setProperty("--depth", Math.min(entry.groups.length, 6));
    body.append(row);
  };
  for (const entry of shownEntries()) {
    if (entry.path) {
      draw(groupRow(entry), entry);
      striped = false;
      continue;
    }
    const loop = loopOf(entry.item);
    if (!loop) continue;
    const s = loop.status;
    // An auto loop's limit and login are those of the worker it is on now (item auto-worker-choice).
    const onWorker = loop.worker === "auto" && s.worker ? s.worker : loop.worker;
    const worker = workerOf(onWorker);
    const setupState = (loop.setup || {}).state;
    const lines = stateLines(loop, onWorker);
    const moreKey = `loop:${loop.name}`;
    if (!lines.length) moreOf.delete(moreKey);
    const canStart = !s.alive && !s.busy;
    // Every cell is two lines at most, each cut where the column ends, whatever the loop does.
    const cell = (label, ...content) => h("td", { "data-label": label }, h("div", { class: "cell" }, content.flat()));
    const tracker = trackerText(loop.tracker);
    const nameAt = tracker.lastIndexOf("/") + 1;
    const cost = costText(s);
    const row = h("tr", { class: striped ? "striped" : null },
      cell("loop", h("div", { class: "loop-name" }, dragHandle(entry.key), h("button", {
        type: "button", class: "cut opens", title: loop.name, "aria-label": `${loop.name}: show its output`, onclick: () => showOutput(loop.name), text: loop.name,
      })),
        loop.like ? cut(`copy of ${loop.like}`, { class: "sub" }) : null),
      cell("project", cut(loop.project), h("div", { class: "chips" },
        // A changed definition: waiting to be accepted, or used at once and not yet dismissed
        // (item doc-change).
        loop.definitionChange ? h("button", {
          type: "button", class: `chip link${loop.definitionChange.pending ? " warn" : ""}`,
          title: loop.definitionChange.pending ? "The definition changed; no session runs until the change is accepted" : "The definition changed, and the loop goes on with it",
          onclick: () => showDefinitionChange(loop.name),
        }, loop.definitionChange.pending ? "changed: accept?" : "changed") : null,
        // A loop that reaches its tracker on a server of its own, not its worker's (item loop-from-url).
        loop.server ? h("span", { class: "chip cut", title: `Its tracker is on this server, reached with the loop's own key file, not its worker's: ${loop.server}`, text: loop.server }) : null)),
      // The document's name is what tells one tracker from another: its folder is cut first.
      cell("tracker", h("span", { class: "tracker mono", title: loop.server ? `${tracker}, on ${loop.server}` : tracker }, h("span", { class: "cut", text: tracker.slice(0, nameAt) }), h("span", { class: "cut", text: tracker.slice(nameAt) }))),
      cell("state",
        h("div", { class: "state" }, h("span", {}, h("span", { class: `dot ${s.state}` }), s.state), stateButtons(loop, onWorker)),
        h("div", { class: "with-more" }, lines.length ? [h("span", { class: `cut ${lines[0].class || "sub"}`, title: lines[0].title || lines[0].text, text: lines[0].text }),
          moreButton(moreKey, `All that is said of ${loop.name}`, lines, lines.length - 1)] : null)),
      cell("item at work", s.item ? [cut(`${s.kind || ""} ${s.item}`.trim()), s.title ? cut(s.title, { class: "sub" }) : null] : null),
      cell("cost", cut(cost, s.unpriced ? { title: `${cost}\nTokens of models the worker's prices do not name: Codex says what a session used, not what it cost` } : {})),
      cell("worker", loop.worker === "auto"
        ? cut(s.alive && s.worker ? `auto → ${s.worker}` : "auto",
          { title: `${s.alive && s.worker ? `On ${s.worker} now. ` : ""}Picks a Claude worker before each item it takes afresh, by the usage each has left and the other loops at work` })
        : cut(loop.worker), worker && worker.login.state !== "in" ? cut(worker.login.line, { class: "problem" }) : null),
      arrangeOn ? h("td", { class: "actions" }, arrangeButtons(entry)) : h("td", { class: "actions" }, h("div", { class: "slots" },
        // Each button has a slot of its own, empty while it is not there.
        setupState && setupState !== "none" && setupState !== "off" ? h("button", {
          type: "button", class: "small setup", "aria-label": `${setupState === "due" ? "Run" : "Rerun"} setup of ${loop.name}`, disabled: setupState === "due" && s.alive,
          title: setupTitle(loop.setup, s.alive), onclick: () => rerunSetup(loop.name),
        }, setupState === "due" ? "Run setup" : "Rerun setup") : h("span", { class: "setup" }),
        startStop(loop, canStart),
        h("button", { type: "button", class: "small toggle", "aria-pressed": String(!!loop.effective.autoStart), "aria-label": `Auto-start ${loop.name}`, title: "On: wait for work when the queue is empty, looking every so often, rather than end", onclick: () => toggleAuto(loop.name, canStart) }, "Auto"),
        h("button", { type: "button", class: "small", "aria-label": `Output of ${loop.name}`, onclick: () => showOutput(loop.name) }, "Output"),
        h("button", { type: "button", class: "small", "aria-label": `Edit ${loop.name}`, onclick: () => editLoop(loop.name) }, "Edit"),
        // A copy of a copy is a copy of its original: one level only.
        h("button", { type: "button", class: "small", "aria-label": `Copy ${loop.name}`, title: "A second loop on this project, in clones of its own", onclick: () => editLoop(null, null, loop.like || loop.name) }, "Copy"),
        h("button", { type: "button", class: "small danger", "aria-label": `Delete ${loop.name}`, disabled: s.alive, title: s.alive ? "Stop it first" : "", onclick: () => deleteLoop(loop.name) }, "Delete"),
      )),
    );
    draw(row, entry);
    striped = !striped;
  }
  if (focused) {
    const button = [...body.querySelectorAll("button")].find((b) => b.getAttribute("aria-label") === focused);
    if (button) button.focus({ preventScroll: true });
  }
  followMenu();
  fitMore();
}

// What there is to say of a loop beside its state, the most pressing first: what is wrong or for a
// person to do, then why it is not at work, then the rest. Its row shows the first, and all of them
// open from it, so that a row is as high whatever its loop has to say (item steady-page).
const WRONG = 0;
const WAITS = 1;
const ALSO = 2;

function stateLines(loop, onWorker) {
  const s = loop.status;
  const lines = [];
  const add = (rank, text, more = {}) => lines.push({ rank, text, class: rank === WRONG ? "problem" : "sub", ...more });
  // Paused at its worker's own limit (item h87x): why; `stateButtons` has the approval that lets it go on.
  if (s.state === "paused" && s.over) {
    add(WAITS, overText(s.over));
  } else if (s.state === "paused" && s.held) {
    // Its account refused by a usage limit, found so by any loop on it (item pause-group-claims-during-limit-wait).
    add(WAITS, `its account is ${s.held}; no item is taken until it is usable again`);
  } else if (s.state === "paused" && s.limit === "auto") {
    add(WAITS, "every worker it may pick is blocked; its output says why");
  }
  if (s.until) add(WAITS, s.state === "idle" ? `${s.watching ? "on any change, else " : ""}next look ${whenText(s.until)}` : `until ${whenText(s.until)}`);
  if (s.state === "failed" && s.error) add(WRONG, s.error);
  // What a held loop waits for: room on a drive, or the tracker (item held-items).
  if (s.state === "held" && s.heldWhy) add(WRONG, s.heldWhy);
  // The account it runs on has to be signed in to again (item signed-out): how, for a terminal.
  if (s.state === "held" && s.heldDo) add(WRONG, s.heldDo, { pre: true });
  // Started again by serve as it started, or not, and why (item autoloops-start).
  if (s.restarted && s.restarted.error) {
    add(WRONG, `not started again at ${whenText(s.restarted.at)}: ${s.restarted.error}`, { title: s.restarted.why });
  } else if (s.restarted) {
    add(ALSO, `started again at ${whenText(s.restarted.at)}: ${s.restarted.why}`);
  }
  if (endedEmpty(s)) {
    // Said apart from a loop that waits for work, which it could be taken for.
    add(WAITS, `not running, so not looking for work: its last run ended on an empty queue, before Auto was on. ${s.busy ? "It comes" : "Start it, or it comes"} back when serve starts`);
  } else if (!s.alive && s.comesBack) add(WAITS, `comes back when serve starts: ${s.comesBack}`);
  if (s.busy) add(WAITS, s.busy);
  const unrun = unrunBots(loop);
  if (unrun.length) {
    add(ALSO, `${unrun.length === 1 ? "1 item" : unrun.length + " items"} for bots not run here`, { class: "chip warn",
      title: `Mentioning accounts no running loop on this machine signs in as - a loop on another machine may run them:\n${unrun.map((o) => `${o.handle} (${(o.names || o.bots).join(", ")})`).join("\n")}` });
  }
  // Items held until their voice messages are transcribed (item voice-loop): this loop does it
  // before it takes an item, unless its transcription is off - then another loop must. That is
  // nothing wrong: the items are only not free to take yet, so it is said plainly
  // rather than as a warning (item voice-tweaks).
  // A loop that only transcribes (item transcribe-only) takes no item: it is marked, and the
  // items it holds for their voice messages are the ones it transcribes for the other loops.
  // A running loop says so itself; one not running is marked by the setting it would start with.
  const onlyTranscribes = s.alive ? !!s.transcribeOnly : !!(loop.effective || {}).transcribeOnly;
  if (onlyTranscribes) {
    add(ALSO, "transcribe only", { class: "chip", title: "Only transcribes voice messages, for this project's other loops, and never takes an item into work" });
  }
  // A worker that takes only its account's items (item assigned-only): why its loop has nothing to do.
  if (s.assignedOnly && (s.state === "idle" || (!s.alive && s.endedBy === "empty"))) {
    add(WAITS, `no item assigned to its account${s.account ? `, ${s.account},` : ""} is free to take${s.unassigned ? `; ${s.unassigned} for no one left to other loops` : ""}`);
  }
  // Items its workers' tag rules and levels keep from it (items account-tag-rules, worker-levels),
  // or the workers at a usage limit it waits for, as what is left is only for them. A loop of an
  // older build does not say by which: it knows only tags.
  const taggedBy = s.taggedBy || ["tags"];
  if (s.state === "idle" && s.awaiting && s.awaiting.length) {
    const by = (s.awaitingBy || ["tags"]).join(" and ");
    add(WAITS, `what is left is only for ${s.awaiting.join(", ")}, ${by ? `by its ${by}, ` : ""}at a usage limit now`);
  } else if (s.tagged && (s.state === "idle" || (!s.alive && s.endedBy === "empty"))) {
    add(WAITS, `${s.tagged === 1 ? "1 item is" : `${s.tagged} items are`} kept from ${loop.worker === "auto" ? "every free worker" : "its worker"}${taggedBy.length ? ` by ${taggedBy.join(" and ")}` : ""}`,
      { title: taggedBy.map((by) => (by === "level" ? "As the levels its worker takes say, in the worker's Edit" : "As workerTags in this loop's settings says")).join("\n") });
  }
  if (s.unheard) {
    const off = s.transcribe === false;
    add(ALSO, `${s.unheard === 1 ? "1 item waits for its voice messages" : s.unheard + " items wait for their voice messages"} to be transcribed${s.assignedOnly ? " by another loop" : off ? " - transcription is off on this loop" : ""}`,
      { class: "chip", title: s.assignedOnly ? "Its worker takes only the items assigned to its account: another loop transcribes them"
        : off ? "Set transcribe on this loop, or run one that has it, to have them transcribed"
        : onlyTranscribes ? "This loop transcribes them, for the project's other loops to take" : "Transcribed before this loop takes its next item" });
  }
  // Files changed before a session and again by it, left uncommitted (item leftfiles): named
  // here, and once one has been left too long the loop takes no item until they are committed
  // or stashed.
  if (s.leftFiles && s.leftFiles.length) {
    const names = s.leftFiles.map((f) => `${f.repo}/${f.path} (${f.sessions === 1 ? "1 session" : `${f.sessions} sessions`}, since ${whenText(f.since)})`);
    if (s.state === "held" && s.heldFor === "left") {
      add(WRONG, `takes no item until these are committed or stashed: ${names.join(", ")}`);
    } else {
      add(WRONG, `left uncommitted, changed before a session and again: ${names.join(", ")}`,
        { title: "Changed before a session and again by it, so in no commit: commit them, or stash them" });
    }
  }
  if (s.pushProblem) add(WRONG, `waiting to push or pull: ${s.pushProblem}`);
  if (s.voiceProblem) add(WRONG, `voice message not transcribed: ${s.voiceProblem}`);
  if (s.quickAddProblem) add(WRONG, `quick-add request not filed: ${s.quickAddProblem}`);
  // The project's setup script (item project-setup): a failed run with the end of its output,
  // and one still to run said, for no session runs until it has succeeded.
  const setupState = (loop.setup || {}).state;
  if (setupState === "failed") {
    add(WRONG, `setup failed: ${loop.setup.file}`);
    if ((loop.setup.tail || []).length) add(WRONG, loop.setup.tail.slice(-15).join("\n"), { pre: true });
  } else if (setupState === "due" && !s.alive) {
    add(ALSO, `sets up with ${loop.setup.file} at its next start`);
  }
  if (!s.alive && loop.missing && loop.missing.length) {
    add(WRONG, `${loop.missing.length === 1 ? "one thing" : loop.missing.length + " things"} to set before it starts`);
  }
  if (s.alive && s.loginWarning) add(WRONG, `${onWorker}: ${s.loginWarning}`);
  // A session cut off: its item stays the loop's, which goes on with it at its next start - by a
  // new session, where one was asked for (item start-afresh) - until it is given back in the menu.
  if (!s.alive && s.cutOff) {
    add(WAITS, `${s.cutOff.item} is unfinished and still this loop's${s.cutOff.since ? `, halted ${whenText(s.cutOff.since)}` : ""}${s.cutOff.fresh ? "; next start: a new session on it" : ""}`,
      { title: "No other loop takes it. The menu beside Start hands it over, or discards its work" });
  }
  return lines.sort((a, b) => a.rank - b.rank);
}

// What can be done about a loop paused at its worker's limit, beside its state and never cut. Extra
// usage is never approved for a while (item 83ys): only the worker's setting allows it.
function stateButtons(loop, onWorker) {
  const s = loop.status;
  if (s.state !== "paused" || !s.over) return [];
  return [
    s.over.window === "overage" ? null : h("button", { type: "button", class: "small", "aria-label": `Go on past the limit, ${loop.name}`,
      title: `Go on past the limit: lets every loop on ${onWorker} go on past its ${s.over.name} limit until the window resets`,
      onclick: () => approveLimit(onWorker, s.over.window) }, "Go on"),
    checkUsageButton(onWorker, loop.name),
  ];
}

// The popover of what a line had no room for (item steady-page): one of the page, as the loops' menu
// is, since what it opens from is drawn anew under it. `moreOf` holds what each line would open, by
// the key its button carries, and `openMore` the key it is open for and what it was drawn from.
const moreOf = new Map();
let openMore = null;

// The button at the end of a line that is cut: always in its place, and seen when there is more to
// read than the line shows (`fitMore`). `others` is how many lines it opens beside the one shown.
function moreButton(key, label, lines, others = 0) {
  moreOf.set(key, lines);
  return h("button", { type: "button", class: "more", "data-more": key, "data-others": String(others), "aria-label": label,
    "aria-haspopup": "dialog", "aria-expanded": "false", onclick: () => toggleMore(key) }, others ? `+${others} more` : "more");
}

function moreButtonOf(key) {
  return [...document.querySelectorAll("[data-more]")].find((b) => b.dataset.more === key) || null;
}

// Shows the buttons of the lines that are cut at this width, and keeps the open popover by its own.
function fitMore() {
  const buttons = [...document.querySelectorAll("[data-more]")];
  // All are measured before any is changed, or each would have the page laid out again.
  const needed = buttons.map((b) => {
    const text = b.parentElement.querySelector(".cut");
    return Number(b.dataset.others) > 0 || text.scrollWidth > text.clientWidth;
  });
  buttons.forEach((b, i) => { b.style.visibility = needed[i] ? "" : "hidden"; });
  if (!openMore) return;
  const button = moreButtonOf(openMore.key);
  const lines = moreOf.get(openMore.key);
  if (!button || !lines || button.style.visibility) {
    closeMore(true);
    return;
  }
  // Drawn again only when it says something else: a command being selected in it stays so.
  if (JSON.stringify(lines) !== openMore.drawn) drawMore(lines);
  placeMore();
}

function toggleMore(key) {
  if (openMore && openMore.key === key) {
    closeMore(true);
    return;
  }
  closeMenu(false);
  closeMore(false);
  openMore = { key, drawn: "" };
  drawMore(moreOf.get(key));
  $("more").setAttribute("aria-label", moreButtonOf(key).getAttribute("aria-label"));
  $("more").showPopover();
  placeMore();
  $("more").focus({ preventScroll: true });
}

function drawMore(lines) {
  openMore.drawn = JSON.stringify(lines);
  $("more").replaceChildren(...lines.map((line) => line.pre ? h("pre", { class: "mono", text: line.text })
    : h("p", { class: line.class && !line.class.startsWith("chip") ? line.class : null }, h("span", { class: line.class && line.class.startsWith("chip") ? line.class : null, text: line.text }),
      line.title ? h("span", { class: "sub", text: line.title }) : null)));
}

function placeMore() {
  const button = openMore && moreButtonOf(openMore.key);
  if (button) placeBy($("more"), button);
}

function closeMore(refocus) {
  if (!openMore) return;
  const button = moreButtonOf(openMore.key);
  openMore = null;
  $("more").hidePopover();
  if (!button) return;
  button.setAttribute("aria-expanded", "false");
  if (refocus) button.focus({ preventScroll: true });
}
// Start and Stop (item start-afresh): never both usable, so one button in one place, with a chevron
// beside it for its variants - Kill among Stop's, and among Start's, when a session was cut off,
// whether to carry it on or begin a new one.

// Whether each loop was running as last drawn, and when that changed. A click that lands just after
// it did was meant for the button that was there before: a second one on Start must not stop the loop.
const turned = new Map();
const TURN_MS = 600;

function startStop(loop, canStart) {
  const s = loop.status;
  const was = turned.get(loop.name);
  if (!was || was.alive !== s.alive) turned.set(loop.name, { alive: s.alive, at: was ? performance.now() : -TURN_MS });
  const settled = (act) => () => { if (performance.now() - turned.get(loop.name).at >= TURN_MS) act(); };
  const look = s.alive ? "small" : "small primary";
  const main = s.alive
    ? h("button", { type: "button", class: look, "aria-label": `Stop ${loop.name}`, disabled: s.state === "stopping",
      title: "Stop once the item at work is done", onclick: settled(() => stopLoop(loop.name)) }, "Stop")
    : h("button", { type: "button", class: look, "aria-label": `Start ${loop.name}`, disabled: !canStart,
      title: s.cutOff ? startTitle(loop) : null, onclick: settled(() => startLoop(loop.name)) }, "Start");
  // The chevron's room is kept when there is none, so that Start and Stop are one width in one place.
  if (!s.alive && !s.cutOff) return h("span", { class: "split" }, main);
  return h("span", { class: "split" }, main,
    h("button", { type: "button", class: `${look} chevron`, "data-menu": loop.name, "aria-label": `Ways to ${s.alive ? "stop" : "start"} ${loop.name}`,
      "aria-haspopup": "menu", "aria-expanded": "false", disabled: !s.alive && !canStart, onclick: settled(() => toggleMenu(loop.name)) }));
}

// Whether a cut-off session has been carried on as often as the loop's settings let it be.
function resumedOut(loop) {
  return loop.status.cutOff.resumes >= ((loop.effective || {}).resumeUpTo ?? 2);
}

function startTitle(loop) {
  const cut = loop.status.cutOff;
  if (cut.fresh) return `Begins a new session on ${cut.item}, in the place of the one cut off`;
  if (resumedOut(loop)) return `Sets aside the work on ${cut.item}, taken up as often as resumeUpTo allows, flags it for you, and picks another item`;
  return `Carries on the session cut off on ${cut.item}`;
}

function menuItems(loop) {
  const { name, status: s } = loop;
  if (s.alive) {
    return [
      { label: "Stop after this item", note: s.state === "stopping" ? "It is stopping already" : "Its work is finished and committed first",
        disabled: s.state === "stopping", act: () => stopLoop(name) },
      { label: "Kill now", note: "Ends the session at once, its changes uncommitted; the next start carries it on", danger: true, act: () => killLoop(name) },
      { label: "Kill now, new session next time", note: "The same, but the next start begins a new session on the item", danger: true, act: () => killLoop(name, true) },
    ];
  }
  const out = !s.cutOff.fresh && resumedOut(loop);
  return [
    { label: `Continue the session on ${s.cutOff.item}`,
      note: out ? "Taken up as often as resumeUpTo allows already" : "From where it was cut off, if its conversation was saved",
      disabled: out, act: () => startLoop(name, false) },
    { label: `Start a new session on ${s.cutOff.item}`, note: "Without the earlier conversation; its uncommitted changes are kept", act: () => startLoop(name, true) },
    { label: `Hand ${s.cutOff.item} over`, note: "Any loop here may take it, and goes on from its changes; this loop's clone is left clean", act: () => giveBack(name, false) },
    { label: `Discard the work on ${s.cutOff.item}`, note: "The item is begun again without its changes, which stay on a branch", danger: true, act: () => giveBack(name, true) },
  ];
}

// The one menu of the page, outside the table, which would clip it and draws its rows anew under it.
// `openMenu` is the loop it is open for, and what it was drawn from.
let openMenu = null;

function chevronOf(name) {
  return [...document.querySelectorAll("#loops [data-menu]")].find((b) => b.dataset.menu === name) || null;
}

// What the menu's items are chosen by: another state of it, and they are other items.
function menuKey(loop) {
  return JSON.stringify([loop.status.alive, loop.status.cutOff || null, loop.status.busy || null]);
}

function toggleMenu(name) {
  if (openMenu && openMenu.name === name) {
    closeMenu(true);
    return;
  }
  const loop = loopOf(name);
  if (!loop) return;
  closeMore(false);
  openMenu = { name, key: menuKey(loop) };
  drawMenu(loop);
  $("loop-menu").showPopover();
  placeMenu();
  focusItem(0);
}

function drawMenu(loop) {
  const menu = $("loop-menu");
  menu.setAttribute("aria-label", `Ways to ${loop.status.alive ? "stop" : "start"} ${loop.name}`);
  menu.replaceChildren(...menuItems(loop).map((item) => h("button", {
    type: "button", role: "menuitem", tabindex: "-1", class: item.danger ? "danger" : null, "aria-disabled": item.disabled ? "true" : null,
    onclick: () => {
      if (item.disabled) return;
      closeMenu(true);
      item.act();
    },
  }, item.label, h("span", { class: "sub", text: item.note }))));
}

function focusItem(index) {
  const items = $("loop-menu").children;
  items[(index + items.length) % items.length].focus({ preventScroll: true });
}

function placeMenu() {
  const chevron = openMenu && chevronOf(openMenu.name);
  if (chevron) placeBy($("loop-menu"), chevron);
}

// Under the button it opens from, or over it where there is no room below, and within the window.
function placeBy(menu, button) {
  button.setAttribute("aria-expanded", "true");
  const at = button.getBoundingClientRect();
  const width = document.documentElement.clientWidth;
  const below = at.bottom + 4;
  const top = below + menu.offsetHeight > window.innerHeight - 8 ? at.top - 4 - menu.offsetHeight : below;
  menu.style.left = `${Math.max(8, Math.min(at.right - menu.offsetWidth, width - menu.offsetWidth - 8))}px`;
  menu.style.top = `${Math.max(8, top)}px`;
}

function closeMenu(refocus) {
  if (!openMenu) return;
  const chevron = chevronOf(openMenu.name);
  openMenu = null;
  $("loop-menu").hidePopover();
  if (!chevron) return;
  chevron.setAttribute("aria-expanded", "false");
  if (refocus) chevron.focus({ preventScroll: true });
}

// After the rows are drawn again: the menu stays by its loop's new chevron, unless the loop has
// changed so that it would offer something else.
function followMenu() {
  if (!openMenu) return;
  const loop = loopOf(openMenu.name);
  if (!loop || !chevronOf(openMenu.name) || menuKey(loop) !== openMenu.key) {
    closeMenu(true);
    return;
  }
  const index = [...$("loop-menu").children].indexOf(document.activeElement);
  drawMenu(loop);
  placeMenu();
  if (index >= 0) focusItem(index);
}

// The setup button's tooltip: what the script does, whether a run is needed, and when a press runs
// it. The button is there after a good setup too, so it says that none is needed (item
// set-up-again-explain).
function setupTitle(setup, running) {
  const at = new Date(setup.at);
  // With its date, which whenText leaves out: a setup may be months old.
  const when = setup.at && !isNaN(at) ? ` ${at.toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}` : "";
  const standing = setup.state === "ok" ? `Not needed now: it last succeeded${when}, and runs by itself when it changes.`
    : setup.state === "failed" ? "Its last run failed: no session runs until it succeeds."
      : "It has yet to run, and does so by itself before the next session.";
  const press = running ? (setup.state === "due" ? "" : " Pressed now, it runs before the next session.")
    : " Pressed now, it runs at once, without starting a session.";
  return `Runs ${setup.file}, which installs the tools this project's sessions need on this machine; the worker and its sign-in are not touched. ${standing}${press}`;
}

// What changed in a loop's definition, with Accept for a change that waits, or Dismiss for one
// already in use.
function showDefinitionChange(name) {
  const loop = loopOf(name);
  if (!loop || !loop.definitionChange) return;
  const change = loop.definitionChange;
  const d = change.diff;
  const dialog = $("definition");
  $("definition-title").textContent = `${loop.project}'s definition changed`;
  const body = $("definition-body");
  body.replaceChildren(h("p", { text: change.pending
    ? `Read ${change.read_at}. ${loop.name} runs no more sessions until the change is accepted.`
    : `Read ${change.read_at}, and ${loop.name} went on with it (acceptDefinition is auto).` }));
  const list = [];
  for (const [part, what] of [["repos", "repository"], ["places", "place"]]) {
    for (const e of d[part].added) list.push(h("li", { class: "added" }, `added ${what} `, h("code", { text: e.name }), e.about ? ` - ${e.about}` : ""));
    for (const e of d[part].removed) list.push(h("li", { class: "removed" }, `removed ${what} `, h("code", { text: e.name })));
    for (const e of d[part].changed) list.push(h("li", {}, `${what} `, h("code", { text: e.name }), `: ${e.old || "(nothing said)"} → ${e.new || "(nothing said)"}`));
  }
  if (d.systems) {
    const said = (systems) => (systems ? systems.join(", ") : "every system");
    list.push(h("li", {}, `systems: ${said(d.systems.old)} → ${said(d.systems.new)}`));
  }
  for (const [k, v] of Object.entries(d.settings.added)) list.push(h("li", { class: "added" }, "added setting ", h("code", { text: k }), ` = ${JSON.stringify(v)}`));
  for (const [k, v] of Object.entries(d.settings.removed)) list.push(h("li", { class: "removed" }, "removed setting ", h("code", { text: k }), ` (was ${JSON.stringify(v)})`));
  for (const [k, v] of Object.entries(d.settings.changed)) list.push(h("li", {}, "setting ", h("code", { text: k }), `: ${JSON.stringify(v.old)} → ${JSON.stringify(v.new)}`));
  // The project's tools (item tools-fetch): a changed one's text diff comes after the list.
  const tools = d.tools || { added: [], removed: [], changed: [] };
  const systemsSaid = (systems) => (systems.length ? systems.join(", ") : "every system");
  for (const t of tools.added) list.push(h("li", { class: "added" }, "added tool ", h("code", { text: t.file }), t.systems.length ? ` (${systemsSaid(t.systems)})` : "",
    t.setup ? ", the setup script" : ""));
  for (const t of tools.removed) list.push(h("li", { class: "removed" }, "removed tool ", h("code", { text: t.file })));
  for (const t of tools.changed) {
    if (t.old_systems.join() !== t.new_systems.join()) list.push(h("li", {}, "tool ", h("code", { text: t.file }), ` systems: ${systemsSaid(t.old_systems)} → ${systemsSaid(t.new_systems)}`));
    // Whether it is the setup script, which AgentLoop runs on this machine (item project-setup).
    if (!!t.old_setup !== !!t.new_setup) list.push(h("li", {}, "tool ", h("code", { text: t.file }), t.new_setup ? " is now the setup script" : " is no longer the setup script"));
    if (t.contents) list.push(h("li", {}, "changed tool ", h("code", { text: t.file }), t.lines ? "" : " (not text, or not both fetched here)"));
  }
  if (list.length) body.append(h("ul", { class: "changes" }, list));
  for (const t of tools.changed.filter((t) => t.lines && t.lines.length)) {
    body.append(h("p", {}, "The tool ", h("code", { text: t.file }), ":"),
      h("pre", { class: "mono diff" }, t.lines.map((line) => h("span", {
        class: line.startsWith("+") ? "added" : line.startsWith("-") ? "removed" : line.startsWith("@@") ? "hunk" : "",
        text: line + "\n",
      }))));
  }
  if (d.description.length) {
    body.append(h("p", { text: "The description:" }),
      h("pre", { class: "mono diff" }, d.description.map((line) => h("span", {
        class: line.startsWith("+") ? "added" : line.startsWith("-") ? "removed" : line.startsWith("@@") ? "hunk" : "",
        text: line + "\n",
      }))));
  }
  if (loop.missing && loop.missing.length) {
    body.append(h("p", { class: "problem", text: "It names folders this loop has no path for: give them with Edit, or no session runs after it is accepted." }));
  }
  $("definition-buttons").replaceChildren(h("span", {},
    h("button", { type: "button", onclick: () => dialog.close() }, change.pending ? "Not now" : "Close"),
    loop.missing && loop.missing.length ? h("button", { type: "button", onclick: () => { dialog.close(); editLoop(loop.name, loop.missing); } }, "Set them") : null,
    h("button", { type: "button", class: "primary", onclick: async () => {
      try {
        const fresh = await api("POST", `/api/loops/${encodeURIComponent(name)}/accept-definition`, {});
        Object.assign(loop, fresh);
        renderLoops();
        dialog.close();
        say(change.pending ? `${name} goes on with the changed definition.` : "Dismissed.");
      } catch (error) {
        failed(error);
      }
    } }, change.pending ? "Accept" : "Dismiss"),
  ));
  dialog.showModal();
}

// A worker's own usage limits (item h87x): the windows a form offers, and how one past its limit is said.
const LIMIT_WINDOWS = [["five_hour", "5-hour"], ["seven_day", "weekly"]];

function overText(over) {
  if (over.window === "overage") return "using extra usage, billed past the plan, which its worker does not allow: it waits for the window to reset";
  return `${over.name} ${Math.round(over.used * 100)}% used, its worker's limit ${Math.round(over.limit * 100)}%`;
}

// A worker's limits as its card says them: no extra usage unless its extraUsage allows it (item 83ys).
function limitsText(worker) {
  const parts = [];
  for (const [key, value] of Object.entries(worker.limits || {})) {
    if (value === null || value === undefined || key === "overage") continue;
    parts.push(`${(LIMIT_WINDOWS.find(([k]) => k === key) || [key, key.replace(/_/g, " ")])[1]} ${Math.round(value * 100)}%`);
  }
  const extra = worker.extraUsage === true ? "lets them use extra usage, billed past the plan" : "allows no extra usage, billed past the plan";
  return parts.length ? `pauses its loops at ${parts.join(", ")}; ${extra}` : extra;
}

// Check usage now (item zxwv): a paused worker's last report is a session's, and no session runs
// while it is paused, so a reset done on the account is seen only when it is asked again.
function checkUsageButton(worker, loopName) {
  // Shorter in a loop's row, which has less room; its title and its label say the whole.
  const text = loopName ? "Check usage" : "Check usage now";
  const button = h("button", { type: "button", class: "small check-usage",
    "aria-label": loopName ? `Check usage now, ${loopName}` : `Check usage now, ${worker}`,
    title: engineOf(((state.settings || {}).workers || []).find((w) => w.name === worker) || {}) !== "claude"
      ? `Asks ${worker}'s account for its usage now, with no model call`
      : `Asks ${worker}'s account for its usage now, with one short reply; billed past the plan if it is still on extra usage`,
    onclick: () => checkUsage(worker, button) }, text);
  return button;
}

async function checkUsage(worker, button) {
  const text = button.textContent;
  button.disabled = true;
  button.textContent = "Checking…";
  try {
    const answer = await api("POST", `/api/workers/${encodeURIComponent(worker)}/check-usage`, {});
    say(answer.line);
    await loadLoops();
    if (!$("view-machine").hidden) await readUsage();
  } catch (error) {
    failed(error);
  } finally {
    button.disabled = false;
    button.textContent = text;
  }
}

async function approveLimit(worker, window) {
  try {
    await api("POST", `/api/workers/${encodeURIComponent(worker)}/approve-limit`, window ? { window } : {});
    say(`${worker}'s loops go on past the limit until the window resets.`);
    await loadLoops();
    if (!$("view-machine").hidden) await readUsage();
  } catch (error) {
    failed(error);
  }
}

function loopOf(name) {
  return state.loops.find((l) => l.name === name);
}

function setStatus(name, status) {
  const loop = loopOf(name);
  if (loop) {
    loop.status = status;
    renderLoops();
  }
  const pane = state.panes.get(name);
  if (pane) pane.setStatus(status);
}

// The loop with its definition read from the server again, as its start would read it (item 4rw6):
// what the page judges a start on is otherwise the copy last read, and a copy the loop cannot start
// on - its systems set wrong, then put right on the server - would never be read again. When it
// cannot be read, the copy, with why.
async function readLoopDefinition(name) {
  const path = `/api/loops/${encodeURIComponent(name)}`;
  try {
    return { fresh: await api("POST", `${path}/read-definition`, {}), unread: null };
  } catch (error) {
    return { fresh: await api("GET", path), unread: (error.message || String(error)).replace(/\.$/, "") };
  }
}

// With `anew`, how a session cut off is taken up (item start-afresh): true by a new one in its place,
// false carried on; left out, as the loop's record of it says.
async function startLoop(name, anew) {
  try {
    const [{ fresh, unread }] = await Promise.all([readLoopDefinition(name), loadAccounts(false).catch(() => null)]);
    const known = loopOf(name);
    if (known) {
      Object.assign(known, fresh);
      renderLoops();
    }
    const worker = workerOf(fresh.worker);
    const out = worker && (worker.login.state === "out" || worker.login.state === "no-folder");
    const unknown = worker && worker.login.state === "unknown";
    if (fresh.missing.length || out || unknown) {
      beforeStart(fresh, worker, { blocked: fresh.missing.length > 0 || out, unread, anew });
      return;
    }
    await reallyStart(name, anew);
  } catch (error) {
    failed(error);
  }
}

async function reallyStart(name, anew) {
  try {
    const status = await api("POST", `/api/loops/${encodeURIComponent(name)}/start`, anew === undefined ? {} : { fresh: anew });
    setStatus(name, status);
    openPane(name, true);
    say(`${name} started.`);
  } catch (error) {
    failed(error);
  }
}

// Asks for what a start needs first: the repositories the loop has not placed, a worker that is not
// logged in.
function beforeStart(loop, worker, { blocked, unread = null, anew }) {
  const dialog = $("before-start");
  $("before-title").textContent = `Before ${loop.name} can start`;
  const body = $("before-body");
  body.replaceChildren();
  if (loop.missing.length) {
    body.append(h("p", { text: "The loop is missing:" }),
      h("ul", {}, loop.missing.map((m) => h("li", {}, h("code", { text: m.field }), " ", m.message))));
    body.append(h("p", { class: unread ? "problem" : "", text: unread
      ? `Its definition could not be read again (${unread}), so this is judged on the copy read ${loop.definitionRead || "before"}.`
      : "Judged on its definition as just read from the tracker: put it right there, then read it again." }));
  }
  if (worker && worker.login.state !== "in") {
    body.append(h("p", {}, `Its worker ${worker.name} is `, h("strong", { text: worker.login.line }),
      worker.login.state === "unknown" ? `; ${worker.engine} could not say. The first session will say if it cannot start.`
        : worker.engine === "opencode" ? ". What it needs:" : ". Log in to the account once, in a terminal:"));
    if (worker.login.state !== "unknown") body.append(h("pre", { class: "mono", text: worker.loginCommand }));
  }
  const buttons = $("before-buttons");
  buttons.replaceChildren(h("span", {},
    h("button", { type: "button", onclick: () => dialog.close() }, "Cancel"),
    loop.missing.length ? h("button", { type: "button", onclick: () => { dialog.close(); startLoop(loop.name, anew); } }, "Read definition again") : null,
    loop.missing.length ? h("button", { type: "button", onclick: () => { dialog.close(); editLoop(loop.name, loop.missing); } }, "Set them") : null,
    worker && worker.login.state !== "in" ? h("button", { type: "button", onclick: async () => {
      dialog.close();
      await loadAccounts(true).catch(failed);
      startLoop(loop.name, anew);
    } }, "Ask again") : null,
    blocked ? null : h("button", { type: "button", class: "primary", onclick: () => { dialog.close(); reallyStart(loop.name, anew); } }, "Start anyway"),
  ));
  dialog.showModal();
}

// Turned on for a loop that is not running, it starts it too: nothing else would ever look for work.
// So it is for the loop's copies that follow its Auto start and ended on an empty queue while it
// was off (item copied-loop-waits-needs-clone); one a person stopped, or with Auto off, is left.
async function toggleAuto(name, canStart) {
  const on = !loopOf(name).effective.autoStart;
  try {
    await api("POST", `/api/loops/${encodeURIComponent(name)}/auto-start`, { on });
    await readLoops();
    say(`Auto-start is ${on ? "on" : "off"} for ${name}.`);
    if (!on) return;
    const original = loopOf(name);
    const following = state.loops.filter((l) => l.like === name && endedEmpty(l.status) && !l.status.busy && !l.missing.length);
    if (canStart) await startLoop(name);
    if (following.length) await loadAccounts(false).catch(() => null);
    // Those in a folder of one just started would be refused, and those whose worker is not logged
    // in could run nothing: their rows say why.
    const taken = new Set(Object.values(original.repos));
    for (const loop of following) {
      const worker = workerOf(loop.worker);
      if (worker && ["out", "no-folder"].includes(worker.login.state)) continue;
      const folders = Object.values(loop.repos);
      if (folders.some((folder) => taken.has(folder))) continue;
      folders.forEach((folder) => taken.add(folder));
      setStatus(loop.name, await api("POST", `/api/loops/${encodeURIComponent(loop.name)}/start`, {}));
    }
  } catch (error) {
    failed(error);
  }
}

// Runs the project's setup script again (item project-setup): at once, in a run of its own, on a
// loop that is stopped; before the next session on one that is running.
async function rerunSetup(name) {
  const running = (loopOf(name) || { status: {} }).status.alive;
  try {
    const fresh = await api("POST", `/api/loops/${encodeURIComponent(name)}/setup`, {});
    Object.assign(loopOf(name), fresh);
    renderLoops();
    if (!running) openPane(name, true);
    const file = (fresh.setup || {}).file || "The setup script";
    say(running ? `${file} runs before ${name}'s next session.` : `${file} is running for ${name}: its output is in the loop's pane.`);
  } catch (error) {
    failed(error);
  }
}

async function stopLoop(name) {
  try {
    setStatus(name, await api("POST", `/api/loops/${encodeURIComponent(name)}/stop`, {}));
    say(`${name} stops once the item at work is done.`);
  } catch (error) {
    failed(error);
  }
}

// With `anew`, the next start begins a new session on the item rather than carry this one on.
async function killLoop(name, anew = false) {
  const next = anew ? "The next start begins a new session on the item, which is given them." : "The next start carries the session on.";
  if (!confirm(`Kill ${name} now? The session at work is ended, and its changes are left uncommitted. ${next}`)) return;
  try {
    const path = `/api/loops/${encodeURIComponent(name)}`;
    const killed = await api("POST", `${path}/kill`, { fresh: anew });
    // The answer says what was ended, and not how the loop stands now.
    setStatus(name, (await api("GET", path)).status);
    say(!anew ? `${name} was killed.` : killed.fresh ? `${name} was killed; its next start begins a new session.`
      : `${name} was killed; it had no session at work, so its next start picks an item.`);
  } catch (error) {
    failed(error);
  }
}

// The unfinished item of a stopped loop let go of (item held-items): handed over with its changes, or
// to be begun again without them. They are on a branch either way.
async function giveBack(name, discard) {
  const cut = (loopOf(name) || { status: {} }).status.cutOff;
  if (!cut) return;
  if (discard && !confirm(`Discard the unfinished work on ${cut.item}? The item is begun again without it. The changes are kept on a branch of ${name}'s clone.`)) return;
  try {
    const path = `/api/loops/${encodeURIComponent(name)}`;
    const given = await api("POST", `${path}/give-back`, { discard });
    setStatus(name, (await api("GET", path)).status);
    say(`${given.item} is ${given.freed ? "free" : `let go of at ${name}'s next start, as the tracker could not be reached`}`
      + `${given.branches.length ? `; its changes are on the branch ${given.branches.join(", and ")}` : "; it had no changes"}.`
      + (given.stuck.length ? ` Still in the working tree, as a program has them open: ${given.stuck.join(", ")}.` : ""));
  } catch (error) {
    failed(error);
  }
}

async function deleteLoop(name) {
  if (!confirm(`Delete the loop ${name} from this machine's settings? Its repositories are left as they are.`)) return;
  try {
    await api("DELETE", `/api/loops/${encodeURIComponent(name)}`, { version: state.loopsVersion });
    closePane(name);
    await loadLoops();
  } catch (error) {
    if (error.status === 409) await loadLoops().catch(() => {});
    failed(error);
  }
}

// The output panes

class Pane {
  constructor(name) {
    this.name = name;
    this.follow = true;
    this.count = 0;
    this.dot = h("span", { class: "dot" });
    this.tab = h("button", { type: "button", class: "tab", role: "tab", onclick: () => activate(name) }, this.dot, h("span", { class: "cut", text: name }));
    this.usage = h("span", { class: "usage cut" });
    this.lines = h("pre", { class: "lines", tabindex: "0" });
    this.jump = h("button", { type: "button", class: "small jump", hidden: true, onclick: () => this.toEnd() }, "↓ to the end");
    this.el = h("section", { class: "pane", "aria-label": `${name}'s output` },
      h("header", {}, h("span", { class: "name" }, this.dot.cloneNode(), name), this.usage,
        h("button", { type: "button", class: "small", title: "Close the pane; the loop goes on", onclick: () => closePane(name) }, "Close")),
      h("div", { class: "body" }, this.lines, this.jump));
    this.headDot = this.el.querySelector("header .dot");
    // Followed until the reader scrolls up, and again once they are back at the end.
    this.lines.addEventListener("scroll", () => {
      const atEnd = this.lines.scrollTop + this.lines.clientHeight >= this.lines.scrollHeight - 4;
      this.follow = atEnd;
      this.jump.hidden = atEnd;
    });
    // Where the output has been read to, which the server goes on from; none, after the page is
    // loaded again, is given the run's output from the top.
    this.lastId = null;
    this.lastStatus = null;
  }

  // What the server answered for this pane (`followOutput`).
  take(answer) {
    if (answer.reset) this.clear();
    // The server's text ends in a newline, which is no line of its own.
    if (answer.text) this.add(answer.text.slice(0, -1));
    this.lastId = answer.id;
    const status = JSON.stringify(answer.status);
    if (status !== this.lastStatus) {
      this.lastStatus = status;
      setStatus(this.name, answer.status);
    }
  }

  close() {
    this.tab.remove();
    this.el.remove();
  }

  clear() {
    this.lines.replaceChildren();
    this.count = 0;
    this.sayUsage("");
  }

  // On one line, and whole when pointed at: a longer one would move the output (item steady-page).
  sayUsage(text) {
    this.usage.textContent = text;
    this.usage.title = text;
  }

  setStatus(status) {
    for (const dot of [this.dot, this.headDot]) dot.className = `dot ${status.state}`;
    if (status.usageResets) this.resets = status.usageResets;
    if (status.usage) this.sayUsage(localResets(status.usage, this.resets));
  }

  add(text) {
    const fragment = document.createDocumentFragment();
    for (const line of text.split("\n")) {
      const row = drawLine(line);
      if (row.usage) this.sayUsage(localResets(row.usage, this.resets));
      fragment.append(row.el);
      this.count++;
    }
    this.lines.append(fragment);
    while (this.count > MAX_LINES) {
      this.lines.firstChild.remove();
      this.count--;
    }
    if (this.follow) this.toEnd();
  }

  toEnd() {
    this.lines.scrollTop = this.lines.scrollHeight;
    this.follow = true;
    this.jump.hidden = true;
  }
}

// One line of the output log: its text, in the colours its SGR codes give, and any other escape
// left out. The usage line, dark cyan, is also shown above the pane.
function drawLine(line) {
  const el = h("div");
  let colour = null;
  let usage = null;
  const parts = line.split(/\x1b\[([0-9;]*)m/);
  for (let i = 0; i < parts.length; i++) {
    if (i % 2 === 1) {
      for (const code of parts[i].split(";")) {
        const n = Number(code || 0);
        if (n === 0 || n === 39) colour = null;
        else if (SGR[n]) colour = SGR[n];
      }
      continue;
    }
    // Any escape that is not a colour, which the loop never writes, is not drawn either.
    const text = parts[i].replace(/\x1b\[[0-9;?]*[A-Za-z]/g, "").replace(/[\x00-\x08\x0b-\x1f\x7f]/g, "");
    if (!text) continue;
    if (colour === "darkcyan" && /^\s*Usage on /.test(text)) usage = text.trim();
    el.append(colour ? h("span", { class: `c-${colour}`, text }) : document.createTextNode(text));
  }
  return { el, usage };
}

function openPane(name, focus) {
  let pane = state.panes.get(name);
  if (!pane) {
    pane = new Pane(name);
    state.panes.set(name, pane);
    drawTabs();
    $("panes").append(pane.el);
    const loop = loopOf(name);
    if (loop) pane.setStatus(loop.status);
    arrange();
    savePanes();
  }
  if (focus || !state.active) activate(name);
  $("no-panes").hidden = true;
}

// As a person asks for it: brought into view too, since a long list of loops has it below the window.
function showOutput(name) {
  openPane(name, true);
  state.panes.get(name).el.scrollIntoView({ block: "nearest" });
}

// The open panes' names in the order of the loops' rows, a cluster for each run of loops in the same
// group. The loops of a closed group are among them: its rows are hidden, not its panes.
function tabClusters() {
  const clusters = [];
  const add = (name, group) => {
    const last = clusters[clusters.length - 1];
    if (last && last.group === group) last.names.push(name);
    else clusters.push({ group, names: [name] });
  };
  const left = new Set(state.panes.keys());
  for (const { item, path, groups } of entriesOf(wholeTree().top)) {
    if (!path && left.delete(item)) add(item, groups.map((g) => g.name).join(" / "));
  }
  // A loop deleted elsewhere has its pane until that is closed.
  for (const name of left) add(name, "");
  return clusters;
}

// Every poll comes here, so the tabs are touched only when they are to change, and then moved rather
// than made anew: one that has the keyboard keeps it.
let drawnTabs = "[]";
function drawTabs() {
  const clusters = tabClusters();
  const key = JSON.stringify(clusters);
  if (key === drawnTabs) return;
  drawnTabs = key;
  const tabs = $("tabs");
  const focused = tabs.contains(document.activeElement) ? document.activeElement : null;
  tabs.replaceChildren(...clusters.map(({ group, names }) => h("div", { class: "tab-group", role: "presentation" },
    group ? h("span", { class: "tab-group-name cut", "aria-hidden": "true", title: group, text: group }) : null,
    names.map((name) => {
      const { tab } = state.panes.get(name);
      tab.title = group ? `${group} / ${name}` : name;
      return tab;
    }))));
  if (focused && focused.isConnected) focused.focus({ preventScroll: true });
}

function closePane(name) {
  const pane = state.panes.get(name);
  if (!pane) return;
  pane.close();
  state.panes.delete(name);
  drawTabs();
  if (state.active === name) {
    state.active = null;
    const next = state.panes.keys().next();
    if (!next.done) activate(next.value);
  }
  $("no-panes").hidden = state.panes.size > 0;
  arrange();
  savePanes();
}

function activate(name) {
  state.active = name;
  for (const [key, pane] of state.panes) {
    pane.tab.classList.toggle("active", key === name);
    pane.tab.setAttribute("aria-selected", key === name ? "true" : "false");
    pane.el.classList.toggle("active", key === name);
    if (key === name && pane.follow) requestAnimationFrame(() => pane.toEnd());
  }
  savePanes();
}

// Which panes were open, which in front, and how they were laid out, kept for the next load.
function savePanes() {
  try {
    localStorage.setItem("agentloop.panes", JSON.stringify({
      open: [...state.panes.keys()], active: state.active, side: $("side-by-side").checked,
    }));
  } catch (_) { /* A browser that keeps nothing keeps nothing. */ }
}

function restorePanes() {
  let kept = null;
  try { kept = JSON.parse(localStorage.getItem("agentloop.panes") || "null"); } catch (_) { kept = null; }
  if (!kept) return;
  $("side-by-side").checked = !!kept.side;
  layout();
  for (const name of kept.open || []) if (loopOf(name)) openPane(name, false);
  if (kept.active && state.panes.has(kept.active)) activate(kept.active);
}

function layout() {
  const side = $("side-by-side").checked;
  $("panes").classList.toggle("side", side);
  $("tabs").classList.toggle("side", side);
  arrange();
  // A pane that was hidden behind its tab could not be scrolled; one that follows is taken to its
  // end now that it shows.
  followToEnd();
}

function followToEnd() {
  requestAnimationFrame(() => {
    for (const pane of state.panes.values()) if (pane.follow) pane.toEnd();
  });
}

// How many panes go in each row, first row first: one row up to four, then two rows with the
// larger first, and never more across than `fit`, so a narrow window wraps instead of squashing.
// Rows are shared out evenly: rows of a window too narrow, or of more than eight panes, differ by
// one at most.
function paneRows(count, fit) {
  const across = Math.min(count <= 4 ? count : Math.ceil(count / 2), 4, fit);
  const rows = [];
  for (let left = count; left > 0; left -= rows[rows.length - 1]) {
    rows.push(Math.ceil(left / Math.ceil(left / across)));
  }
  return rows;
}

// Sets each pane's span of the twelve columns of `.panes.side`.
function arrange() {
  const panes = $("panes");
  const gap = parseFloat(getComputedStyle(panes).columnGap) || 0;
  const fit = Math.max(1, Math.floor((panes.clientWidth + gap) / (PANE_MIN_WIDTH + gap)));
  const rows = paneRows(state.panes.size, fit);
  const spans = rows.flatMap((across) => Array(across).fill(12 / across));
  [...state.panes.values()].forEach((pane, i) => pane.el.style.setProperty("--span", spans[i]));
  panes.classList.toggle("rows", rows.length > 1);
}

// The run settings, edited a layer at a time: each key either set in this layer or left to the
// layers beneath, whose value and source it shows.

// A worker's rule in workerTags, in words; empty when it takes any item.
function tagRuleText(rule) {
  const { require = [], exclude = [] } = rule || {};
  return [require.length ? `must have ${require.join(" and ")}` : "", exclude.length ? `must not have ${exclude.join(" or ")}` : ""].filter(Boolean).join(", ");
}

// `tags` is a promise of the tracker's tags, {tag: name}, for a loop that is there to ask: only its
// settings may say workerTags, so without it that setting is left out. `leftOut` gives, for a
// worker's name, why auto cannot pick it though autoWorkers lets it take part: {text, title}, or null.
function settingsEditor(own, beneath, tags, leftOut) {
  const rows = [];
  const container = h("div");
  for (const key of Object.keys(SETTINGS)) {
    if (key === "workerTags" && !tags) continue;
    const isSet = Object.prototype.hasOwnProperty.call(own || {}, key);
    const row = settingRow(key, isSet ? own[key] : undefined, beneath[key], tags, leftOut);
    rows.push(row);
    container.append(row.el);
  }
  return {
    el: container,
    collect() {
      const out = {};
      for (const row of rows) {
        const value = row.collect();
        if (value !== undefined) out[row.key] = value;
      }
      return out;
    },
    mark(field) {
      for (const row of rows) row.mark(field);
    },
  };
}

function settingRow(key, value, beneath, tags, leftOut) {
  const here = h("input", { type: "checkbox" });
  const from = h("span", { class: "from" });
  const control = h("div", { class: "control" });
  const problem = h("span", { class: "problem", hidden: true });
  const el = h("div", { class: "field", "data-field": key },
    h("div", { class: "label" }, key),
    h("div", { class: "control" }, h("label", { class: "group" }, here, "set here"), from),
    control,
    h("div", { class: "what", text: SETTINGS[key] }),
    problem);
  const shown = value !== undefined ? value : beneath.value;
  let collect;
  let inputs = [];

  if (key === "routes") {
    const pairs = {};
    for (const name of ROUTE_KEYS) {
      const route = (value && value[name]) || (beneath.value && beneath.value[name]) || {};
      const model = h("input", { class: "short", value: route.model || "", "aria-label": `${name} model` });
      const effort = h("input", { class: "short", value: route.effort || "", "aria-label": `${name} effort` });
      pairs[name] = { model, effort, set: !!(value && value[name]) };
      inputs.push(model, effort);
      control.append(h("span", { class: "group" }, h("span", { class: "sub", text: name }), model, effort));
    }
    // A layer's routes replace only the routes it names, so only those that differ from beneath
    // are written.
    collect = () => {
      const out = {};
      for (const [name, pair] of Object.entries(pairs)) {
        const route = { model: pair.model.value.trim(), effort: pair.effort.value.trim() };
        const under = (beneath.value || {})[name] || {};
        if (pair.set || route.model !== under.model || route.effort !== under.effort) out[name] = route;
      }
      return out;
    };
  } else if (ROSTERS[key]) {
    // Like routes, but either half may be left empty: the engine's default model, routes' effort.
    const pairs = {};
    for (const name of ROUTE_KEYS) {
      const route = (value && value[name]) || (beneath.value && beneath.value[name]) || {};
      const [model, effort] = rosterRouteInputs(key, route, name);
      pairs[name] = { model, effort, set: !!(value && value[name]) };
      inputs.push(model, effort);
      control.append(h("span", { class: "group" }, h("span", { class: "sub", text: name }), model, effort));
    }
    collect = () => {
      const out = {};
      for (const [name, pair] of Object.entries(pairs)) {
        const route = {};
        if (pair.model.value.trim()) route.model = pair.model.value.trim();
        if (pair.effort.value.trim()) route.effort = pair.effort.value.trim();
        const under = (beneath.value || {})[name] || {};
        if (pair.set || (route.model || "") !== (under.model || "") || (route.effort || "") !== (under.effort || "")) out[name] = route;
      }
      return out;
    };
  } else if (key === "autoWorkers") {
    // A select for each worker of the machine, and for any name set here that no worker has now,
    // kept as it is; empty is the layers' beneath, or the worker's engine's default.
    const under = beneath.value || {};
    const names = [...(state.settings.workers || []).map((w) => w.name), ...Object.keys(value || {})];
    const selects = {};
    for (const name of [...new Set(names)]) {
      const worker = (state.settings.workers || []).find((w) => w.name === name);
      const left = under[name] || (worker ? autoDefault(worker) : "include");
      const select = h("select", { "aria-label": `${name} in auto` },
        h("option", { value: "", selected: !(value && value[name]) }, `as beneath: ${left}`),
        AUTO_MODES.map((m) => h("option", { value: m, selected: !!(value && value[name] === m) }, m)));
      selects[name] = select;
      inputs.push(select);
      const why = worker && leftOut ? leftOut(name) : null;
      const note = why && h("span", { class: "sub left-out", text: why.text, title: why.title || null });
      control.append(h("span", { class: "group auto-worker" }, h("span", { class: "sub", text: name }), select, note));
      if (note) {
        const show = () => { note.hidden = (select.value || left) === "exclude"; };
        select.addEventListener("change", show);
        show();
      }
    }
    collect = () => {
      const out = {};
      for (const [name, select] of Object.entries(selects)) if (select.value) out[name] = select.value;
      return out;
    };
  } else if (key === "workerTags") {
    // For each worker, and any name set here that no worker has now, the tags an item must and must
    // not have: each a chip to click off, and a select to add one of the tracker's. A tag the
    // tracker no longer has stays until it is taken off.
    const under = beneath.value || {};
    const names = [...(state.settings.workers || []).map((w) => w.name), ...Object.keys(under), ...Object.keys(value || {})];
    const rules = {};
    let known = {};
    const note = h("div", { class: "sub", text: "Reading the tracker's tags..." });
    const list = h("div", { class: "tag-rules" });
    control.append(note, list);
    const drawRules = () => {
      inputs = [];
      list.replaceChildren(...Object.entries(rules).map(([name, rule]) => h("div", { class: "tag-rule" },
        h("span", { class: "sub", text: name }),
        [["require", "must have"], ["exclude", "must not have"]].map(([part, label]) => {
          const chips = rule[part].map((tag) => {
            const off = h("button", { type: "button", class: "chip", title: `Take ${tag} off`, "aria-label": `${name} ${label} ${tag}: take off`,
              text: `${known[tag] || tag} \u00d7` });
            off.addEventListener("click", () => { rule[part] = rule[part].filter((t) => t !== tag); drawRules(); });
            inputs.push(off);
            return off;
          });
          const add = h("select", { "aria-label": `${name} ${label}` }, h("option", { value: "" }, "add a tag"),
            Object.keys(known).filter((t) => !rule.require.includes(t) && !rule.exclude.includes(t)).map((t) => h("option", { value: t }, known[t])));
          add.addEventListener("change", () => { if (add.value) { rule[part].push(add.value); drawRules(); } });
          inputs.push(add);
          return h("span", { class: "group" }, h("span", { class: "sub", text: label }), chips, add);
        }))));
      for (const input of inputs) input.disabled = !here.checked;
    };
    for (const name of new Set(names)) {
      const rule = (value && value[name]) || under[name] || {};
      rules[name] = { require: [...(rule.require || [])], exclude: [...(rule.exclude || [])] };
    }
    drawRules();
    tags.then((found) => {
      known = found;
      note.hidden = Object.keys(found).length > 0;
      note.textContent = "The tracker has no tags.";
      drawRules();
    }, (error) => { note.textContent = `${error.message} The rules here are kept as they are.`; });
    // Only the workers whose rule is not the one beneath are written; one cleared here is written
    // empty, since its rule beneath would hold otherwise.
    collect = () => {
      const out = {};
      for (const [name, rule] of Object.entries(rules)) {
        if (tagRuleText(rule) === tagRuleText(under[name])) continue;
        out[name] = {};
        for (const part of ["require", "exclude"]) if (rule[part].length) out[name][part] = [...rule[part]];
      }
      return out;
    };
  } else if (key === "escalation") {
    const model = h("input", { class: "short", value: (shown || {}).model || "", "aria-label": "model" });
    const effort = h("input", { class: "short", value: (shown || {}).effort || "", "aria-label": "effort" });
    inputs = [model, effort];
    control.append(h("span", { class: "group" }, "model", model, "effort", effort));
    collect = () => ({ model: model.value.trim(), effort: effort.value.trim() });
  } else if (key === "buildAfterTriage") {
    const boxes = COMPLEXITIES.map((c) => {
      const box = h("input", { type: "checkbox", value: c, checked: (shown || []).includes(c) });
      inputs.push(box);
      control.append(h("label", { class: "group" }, box, c));
      return box;
    });
    collect = () => boxes.filter((b) => b.checked).map((b) => b.value);
  } else if (key === "trial") {
    const t = shown || { until: "", complexity: "medium", upTo: 3, route: { model: "", effort: "" } };
    const none = h("input", { type: "checkbox", checked: shown === null });
    const until = h("input", { type: "date", value: t.until || "" });
    const complexity = h("select", {}, COMPLEXITIES.map((c) => h("option", { value: c, selected: c === t.complexity }, c)));
    const upTo = h("input", { type: "number", min: "0", step: "1", class: "short", value: t.upTo ?? "" });
    const model = h("input", { class: "short", value: (t.route || {}).model || "", "aria-label": "model" });
    const effort = h("input", { class: "short", value: (t.route || {}).effort || "", "aria-label": "effort" });
    inputs = [none, until, complexity, upTo, model, effort];
    control.append(h("label", { class: "group" }, none, "none"),
      h("span", { class: "group" }, "until", until), h("span", { class: "group" }, complexity, "up to", upTo, "points"),
      h("span", { class: "group" }, "on", model, effort));
    collect = () => none.checked ? null : {
      until: until.value, complexity: complexity.value, upTo: Number(upTo.value), route: { model: model.value.trim(), effort: effort.value.trim() },
    };
  } else if (key === "push" || key === "autoStart" || key === "transcribeOnly") {
    const box = h("input", { type: "checkbox", checked: !!shown });
    inputs = [box];
    control.append(h("label", { class: "group" }, box, key === "push" ? "push" : "on"));
    collect = () => box.checked;
  } else if (key === "acceptDefinition" || key === "setup") {
    const values = key === "setup" ? ["auto", "off"] : ["auto", "ask"];
    const select = h("select", {}, values.map((v) => h("option", { value: v, selected: v === (shown || "auto") }, v)));
    inputs = [select];
    control.append(select);
    collect = () => select.value;
  } else if (key === "transcribe") {
    // The engine, and its own keys - which differ by engine (docs/voice.md) - as JSON.
    const { engine, ...rest } = shown || { engine: "off" };
    const select = h("select", { "aria-label": "engine" }, ENGINES.map((v) => h("option", { value: v, selected: v === (engine || "off") }, v)));
    const keys = h("input", { value: Object.keys(rest).length ? JSON.stringify(rest) : "", placeholder: '{"model": "large-v3"}', "aria-label": "the engine's keys" });
    inputs = [select, keys];
    control.append(h("span", { class: "group" }, "engine", select), h("span", { class: "group" }, "keys", keys));
    // Keys that are not a JSON object are sent as they are, for the server to refuse and say so.
    collect = () => {
      const text = keys.value.trim();
      let more = {};
      if (text) {
        try { more = JSON.parse(text); } catch { more = text; }
      }
      return more && typeof more === "object" && !Array.isArray(more) ? { ...more, engine: select.value } : { engine: select.value, keys: more };
    };
  } else if (key === "model" || key === "scratchDir") {
    const input = h("input", { value: shown || "", placeholder: key === "model" ? "none: each route's own" : "the loop's own folder" });
    inputs = [input];
    control.append(input);
    collect = () => input.value.trim() || null;
  } else {
    const integer = INTEGERS.includes(key);
    const input = h("input", { type: "number", class: "short", min: integer ? "0" : "0.01", step: integer ? "1" : "any", value: shown ?? "" });
    inputs = [input];
    control.append(input);
    // Left empty, the key is left to the layers beneath, as if it were not set here.
    collect = () => (input.value.trim() === "" ? undefined : Number(input.value));
  }

  const sync = () => {
    for (const input of inputs) input.disabled = !here.checked;
    from.textContent = here.checked ? "" : `from ${beneath.from}: ${valueText(key, beneath.value)}`;
  };
  here.checked = value !== undefined;
  here.addEventListener("change", sync);
  sync();
  return {
    key, el,
    collect: () => (here.checked ? collect() : undefined),
    mark(field) {
      const wrong = field === key || field.startsWith(key + ".") || field.endsWith("." + key) || field.includes("." + key + ".");
      el.classList.toggle("wrong", wrong);
      for (const input of inputs) input.classList.toggle("wrong", wrong);
    },
  };
}

// What lies beneath a layer: each key's value and the layer it comes from.
function beneathOf(layers) {
  const out = {};
  for (const key of Object.keys(SETTINGS)) {
    let value;
    let from = "the app";
    for (const [name, layer] of layers) {
      if (layer && Object.prototype.hasOwnProperty.call(layer, key)) {
        value = ROUTE_SETTINGS.includes(key) ? { ...(value || {}), ...copy(layer[key]) } : copy(layer[key]);
        from = name;
      }
    }
    out[key] = { value, from };
  }
  return out;
}

function field(label, what, control, name) {
  return h("div", { class: "field", "data-field": name || "" },
    h("div", { class: "label" }, label),
    h("div", { class: "control" }, control),
    what ? h("div", { class: "what", text: what }) : null);
}

// A repository's folder with Clone here beside it (item clone), for one the definition gives an
// address: {el, what, clone, refresh}. `clone` clones into the folder the input holds, by `send`, and
// throws a refusal once it is said beside the field. `offer`, when given, is the folder a button
// fills in while the input is empty; `refresh` is for a caller that sets the input itself.
function cloneControl(repo, input, send, offer) {
  const status = h("span", { class: "sub clone-status" });
  const clone = async () => {
    button.disabled = true;
    status.className = "sub clone-status";
    status.textContent = "cloning…";
    try {
      const done = await send(input.value.trim());
      delete input.dataset.offered;
      status.textContent = done.cloned ? "cloned" : "a clone of it already, used as it is";
    } catch (error) {
      status.className = "problem clone-status";
      status.textContent = "not cloned";
      throw error;
    } finally {
      button.disabled = false;
      refresh();
    }
  };
  const button = h("button", { type: "button", text: "Clone here", onclick: async () => {
    const problems = $("editor-problems");
    for (const el of $("editor-body").querySelectorAll(".wrong")) el.classList.remove("wrong");
    try {
      await clone();
      problems.hidden = true;
    } catch (error) {
      problems.textContent = error.message;
      problems.hidden = false;
      input.classList.add("wrong");
    }
  } });
  const own = offer ? h("button", { type: "button", text: "Use its own folder", hidden: !!input.value.trim(), onclick: () => {
    input.value = offer();
    refresh();
  } }) : null;
  const refresh = () => { if (own) own.hidden = !!input.value.trim(); };
  input.addEventListener("input", refresh);
  return {
    el: h("span", { class: "group clone" }, input, own, button, status),
    what: `Cloned from ${repo.url}${repo.branch ? `, branch ${repo.branch}` : ""}: Clone here clones it into an empty or new folder; a folder holding a clone of it is used as it is.`,
    clone,
    refresh,
  };
}

// A repository's folder in the form of a loop there is, or of a copy of `loop`: with Clone here
// when its definition, `named`, gives an address (item copied-loop-waits-needs-clone).
function repoField(loop, named, repo, input, about, offer) {
  const from = (named.addresses || {})[repo];
  if (!from) return { el: field(repo, about, input, `repos.${repo}`), clone: null };
  const control = cloneControl(from, input,
    (folder) => api("POST", `/api/loops/${encodeURIComponent(loop)}/clone`, { repo, folder }), offer);
  return { el: field(repo, [about, control.what].filter(Boolean).join(" "), control.el, `repos.${repo}`), clone: control.clone, refresh: control.refresh };
}

// The editor dialog: one form at a time, saved by `save`, which may throw an ApiError whose field
// is marked.
function openEditor(title, body, save, problems) {
  const dialog = $("editor");
  $("editor-title").textContent = title;
  $("editor-body").replaceChildren(body.el);
  const shown = $("editor-problems");
  shown.textContent = problems && problems.length ? problems.map((p) => `${p.field}: ${p.message}`).join("\n") : "";
  shown.hidden = !shown.textContent;
  for (const p of problems || []) body.mark(p.field);
  const form = $("editor-form");
  let saving = false;
  form.onsubmit = async (event) => {
    event.preventDefault();
    // A save that clones takes a while: not twice at once.
    if (saving) return;
    saving = true;
    try {
      await save();
      if (body.el.isConnected) dialog.close();
    } catch (error) {
      shown.textContent = error.message;
      shown.hidden = false;
      // Every field a refusal names, when it names several (a loop added from a tracker).
      if (error instanceof ApiError && Array.isArray(error.data.problems)) for (const p of error.data.problems) body.mark(p.field);
      else if (error instanceof ApiError && error.data.field) body.mark(error.data.field);
    } finally {
      saving = false;
    }
  };
  $("editor-cancel").onclick = () => dialog.close();
  dialog.showModal();
}

function markInputs(root, field) {
  for (const el of root.querySelectorAll("[data-field]")) {
    const name = el.dataset.field;
    const wrong = !!name && (field === name || field.endsWith("." + name) || field.includes(name + "."));
    for (const input of el.querySelectorAll("input, select")) input.classList.toggle("wrong", wrong);
  }
}

// The worker select's "auto" (item auto-worker-choice): not a worker, but the loop picking one
// before each item it takes afresh, among those the run setting autoWorkers lets take part (item
// auto-select-agent-modes) that reach its tracker as it does. It needs a server to reach the
// tracker with: the loop's own, or a worker's.
function autoOption(selected, ownServer) {
  const able = state.settings.workers || [];
  const usable = able.some((w) => ownServer || w.overseer);
  return h("option", {
    value: "auto", selected, disabled: !usable,
    title: "Picks a worker before each item, among those autoWorkers lets take part, by the 5-hour and weekly usage each has left, the other loops at work and on this tracker, spreading the work",
  }, "auto - picks among the workers autoWorkers lets take part" + (usable ? "" : able.length ? " (no server)" : " (none)"));
}

// Why an auto pick leaves a worker out (item auto-left-out), as the server judged the settings it
// last read: for one loop, and for the machine's defaults, over its loops on auto.
function loopLeftOut(name) {
  return (worker) => {
    const why = (state.autoLeftOut[name] || {})[worker];
    return why ? { text: `auto cannot pick it here: it ${why}` } : null;
  };
}

function machineLeftOut(worker) {
  const loops = state.settings.loops || [];
  const reasons = new Map();
  for (const loop of loops) {
    // A copy says only what is not its original's.
    const base = loops.find((l) => l.name === loop.like) || {};
    const modeIn = (l) => ((l.settings || {}).autoWorkers || {})[worker];
    if ((loop.worker || base.worker) !== "auto" || (modeIn(loop) || modeIn(base)) === "exclude") continue;
    const why = (state.autoLeftOut[loop.name] || {})[worker];
    if (why) reasons.set(why, [...(reasons.get(why) || []), loop.name]);
  }
  if (!reasons.size) return null;
  const all = [...reasons];
  return {
    text: all.map(([why, names]) => `left out of ${names.length} ${names.length === 1 ? "loop" : "loops"} on auto: it ${why}`).join("; "),
    title: all.map(([, names]) => names.join(", ")).join("; "),
  };
}

// The tags of a loop's tracker, {tag: name}, asked for as its form opens: the form does not wait.
function loopTags(name) {
  const asked = api("GET", `/api/loops/${encodeURIComponent(name)}/tags`).then((said) => said.tags);
  // A form that shows no tags leaves a failure to no one.
  asked.catch(() => null);
  return asked;
}

// A loop's settings: project, worker, where each repository and place is, and its run settings.
// A copy of a loop (`like`, made with `copyOf`) shows what it takes from that loop greyed, and
// keeps only what is set here.
async function editLoop(name, problems, copyOf) {
  try {
    await Promise.all([loadSettings(), loadAccounts(false).catch(() => null)]);
  } catch (error) {
    failed(error);
    return;
  }
  const loops = state.settings.loops || [];
  // A new loop is added from its tracker (addFromTracker); this form edits one, or makes a copy.
  const raw = name ? copy(loops.find((l) => l.name === name)) : { name: "", like: copyOf, repos: {} };
  if (!raw) {
    say(`No loop named ${name}.`, true);
    return;
  }
  if (raw.like) {
    editCopy(name, raw, loops.find((l) => l.name === raw.like), problems);
    return;
  }
  if (!name && state.accounts) {
    const fallback = state.accounts.workers.find((w) => w.default);
    if (fallback) raw.worker = fallback.name;
  }
  const root = h("div");
  let settingsPart = null;
  const tags = loopTags(name);
  const nameInput = h("input", { value: raw.name, required: true, pattern: "[a-z0-9_-]+" });
  // A loop keeps its tracker: the form changes where its repositories are, not what it works.
  const shown = (state.loops || []).find((l) => l.name === name);
  const project = h("select", { disabled: true }, h("option", { value: "" }, raw.tracker));
  const worker = h("select");
  const placesBox = h("div");
  const settingsBox = h("div");

  const draw = () => {
    const named = shown && shown.definition;
    worker.replaceChildren(autoOption(raw.worker === "auto", raw.overseer), ...(state.settings.workers || []).map((w) => h("option", {
      value: w.name, selected: w.name === raw.worker, disabled: !w.overseer && !raw.overseer,
    }, w.name + (!w.overseer && !raw.overseer ? " (no server)" : ""))));
    placesBox.replaceChildren();
    if (named) {
      placesBox.append(h("h3", { text: "Where each repository is on this machine" }));
      for (const repo of named.repos) {
        const input = h("input", { "data-repo": repo, value: raw.repos[repo] || "", placeholder: "a folder inside a git repository" });
        placesBox.append(repoField(name, named, repo, input, named.repos[0] === repo ? "Sessions run here." : "", () => `${named.clones}/${repo}`).el);
      }
      for (const place of named.places || []) {
        const input = h("input", { "data-place": place, value: (raw.places || {})[place] || "", placeholder: "a folder; never committed" });
        placesBox.append(field(place, "A folder the brief names that is not a repository.", input, `places.${place}`));
      }
    }
    const beneath = beneathOf([["the app", state.appDefaults], ["this machine", state.settings.defaults]]);
    settingsPart = settingsEditor(raw.settings || {}, beneath, tags, loopLeftOut(name));
    if (!named) placesBox.append(h("p", { class: "sub", text: "Its repositories are named by the definition beside its tracker, read when the loop first starts." }));
    settingsBox.replaceChildren(h("h3", { text: "Run settings" }), settingsPart.el);
  };
  worker.addEventListener("change", () => { raw.worker = worker.value; });
  draw();
  root.append(
    field("name", "The page's name for the loop, unique on this machine: lower case, digits, - and _.", nameInput, "name"),
    field("tracker", "The tracker it reads its project from.", project, "tracker"),
    field("worker", "The account it runs on, and the server and key it reaches the tracker with.", worker, "worker"),
    placesBox, settingsBox);

  const body = {
    el: root,
    mark(f) {
      markInputs(root, f);
      if (settingsPart) settingsPart.mark(f.replace(/^loops\[\d+\]\./, "").replace(/^settings\./, ""));
    },
  };
  const save = async () => {
    const loop = {
      ...raw, name: nameInput.value.trim(), worker: worker.value,
      repos: {}, places: {}, settings: settingsPart.collect(),
    };
    for (const input of root.querySelectorAll("[data-repo]")) if (input.value.trim()) loop.repos[input.dataset.repo] = input.value.trim();
    for (const input of root.querySelectorAll("[data-place]")) if (input.value.trim()) loop.places[input.dataset.place] = input.value.trim();
    if (!Object.keys(loop.places).length) delete loop.places;
    await putLoop(name, loop);
  };
  openEditor(name ? `The loop ${name}` : "A new loop", body, save, problems);
}

async function putLoop(name, loop) {
  try {
    if (name) await api("PUT", `/api/loops/${encodeURIComponent(name)}`, { version: state.settingsVersion, loop });
    else await api("POST", "/api/loops", { version: state.settingsVersion, loop });
  } catch (error) {
    if (error.status === 409 && error.data.version) {
      await loadSettings();
      throw new ApiError(409, { error: "The settings were changed since they were read; they are read again now: look over the form and save again." });
    }
    throw error;
  }
  await loadLoops();
  say(`${loop.name} saved.`);
}

// A loop added from a tracker's address (item loop-from-url), in two steps on one form: the address,
// the key file for its server and the worker, read; then what the project's definition says it is,
// a path for each repository and place it names, the loop's name and its run settings. The server
// checks it whole before it is saved, and every field it refuses is marked.
async function addFromTracker() {
  try {
    await Promise.all([loadSettings(), loadAccounts(false).catch(() => null)]);
  } catch (error) {
    failed(error);
    return;
  }
  const workers = state.settings.workers || [];
  const fallback = state.accounts && state.accounts.workers.find((w) => w.default);
  let chosen = fallback ? fallback.name : (workers[0] || {}).name || "";
  const theirs = () => (workers.find((w) => w.name === chosen) || {}).overseer || null;
  const root = h("div");
  const addressInput = h("input", { placeholder: "https://overseer.example.com/doc/alice/projects/game.os", required: true });
  const keyInput = h("input", { placeholder: "the worker's, when left empty" });
  const worker = h("select", {}, workers.map((w) => h("option", { value: w.name, selected: w.name === chosen }, w.name)));
  const readButton = h("button", { type: "button", text: "Read" });
  const shownBox = h("div");
  let shown = null;
  let names = null;
  let settingsPart = null;
  const hintKey = () => {
    const o = theirs();
    keyInput.placeholder = o ? `the worker's: ${o.keyFile}` : "the file holding the agents' key for that server";
  };
  hintKey();

  const clearMarks = () => { for (const el of root.querySelectorAll(".wrong")) el.classList.remove("wrong"); };
  // Marks add up: a refusal names several fields at once.
  const mark = (f) => {
    for (const el of root.querySelectorAll("[data-field]")) {
      const name = el.dataset.field;
      if (name && (f === name || f.endsWith("." + name))) for (const input of el.querySelectorAll("input, select")) input.classList.add("wrong");
    }
  };
  const forget = () => {
    shown = null;
    shownBox.replaceChildren(h("p", { class: "sub", text: "Read the tracker to see what the project names." }));
  };

  const draw = () => {
    const s = shown.summary;
    const systems = shown.systems ? shown.systems.join(", ") : "every system";
    const parts = [
      h("h3", { text: `${shown.project}, on ${shown.server}` }),
      s.lead ? h("p", { class: "lead", text: s.lead }) : null,
      s.headings.length ? h("p", { class: "sub", text: `Its description: ${s.headings.join(" · ")}` }) : null,
      field("systems", shown.systemProblem ? `Not this one: ${shown.systemProblem}.` : `This machine runs ${shown.system}.`,
        h("span", { class: shown.systemProblem ? "problem" : "", text: systems }), "systems"),
    ];
    // The project's tools, those for this system fetched when the loop is added (item tools-fetch).
    const tools = shown.tools || [];
    if (tools.length) {
      const here = tools.filter((t) => t.here);
      parts.push(field("tools", here.length ? `Fetched to this machine, checked by hash: ${here.length} of ${tools.length}.` : "None is for this system.",
        h("span", {}, tools.map((t, i) => [i ? ", " : "", h("code", { class: t.here ? "" : "sub", text: t.file })]).flat()), "tools"));
      // The setup script for this system, run before the loop's first session (item project-setup).
      const setupHere = here.find((t) => t.setup);
      if (setupHere) {
        parts.push(field("setup", "Run before the first session, as you, to install the tools the sessions need; again whenever it changes. A loop's setup setting can turn it off.",
          h("code", { text: setupHere.file }), "setup"));
      }
    }
    parts.push(h("h3", { text: "Where each is on this machine" }));
    shown.repos.forEach((repo, index) => {
      const input = h("input", { "data-repo": repo.name, placeholder: "a folder inside a git repository" });
      const about = [index === 0 ? "Sessions run here." : "", repo.about || ""].filter(Boolean).join(" ");
      // Any repository's folder given moves the folders offered for those with an address.
      input.addEventListener("input", () => { delete input.dataset.offered; offerFolders(); });
      if (!repo.url) {
        parts.push(field(repo.name, about || "A repository the project names.", input, `repos.${repo.name}`));
        return;
      }
      // A repository the definition gives an address: its folder offered, and cloned into on
      // request (item clone). The folder offered follows the ones the person gives.
      input.dataset.offered = "1";
      const control = cloneControl(repo, input, (folder) => api("POST", "/api/clone", { ...form(), repo: repo.name, folder }));
      parts.push(field(repo.name, [about && !/[.!?]$/.test(about) ? `${about}.` : about, control.what].filter(Boolean).join(" "),
        control.el, `repos.${repo.name}`));
    });
    for (const place of shown.places) {
      const input = h("input", { "data-place": place.name, placeholder: "a folder; never committed" });
      parts.push(field(place.name, place.about || "A folder the project names that is not a repository.", input, `places.${place.name}`));
    }
    names = h("input", { value: shown.project, required: true, pattern: "[a-z0-9_-]+" });
    parts.push(h("h3", { text: "The loop" }),
      field("name", "The page's name for the loop, unique on this machine: lower case, digits, - and _.", names, "name"));
    const beneath = beneathOf([["the app", state.appDefaults], ["this machine", state.settings.defaults], ["the project", shown.settings]]);
    settingsPart = settingsEditor({}, beneath);
    parts.push(h("h3", { text: "Run settings" }), settingsPart.el,
      h("p", { class: "sub", text: "Which items each worker may take, by the tracker's tags, is set in the loop's Edit once it is added." }));
    // A part left out is null, which replaceChildren would write as text.
    shownBox.replaceChildren(...parts.filter(Boolean));
    offerFolders();
  };

  // The folder offered for a repository with an address: beside the first folder the person gave
  // another repository, else `<clones>/<repo>`, the folder the server says (item clone).
  const parentOf = (path) => {
    const trimmed = path.replace(/[\\/]+$/, "");
    const cut = Math.max(trimmed.lastIndexOf("/"), trimmed.lastIndexOf("\\"));
    return cut > 0 ? trimmed.slice(0, cut) : trimmed;
  };
  const offerFolders = () => {
    const inputs = [...root.querySelectorAll("[data-repo]")];
    const picked = inputs.find((i) => !i.dataset.offered && i.value.trim());
    const base = picked ? parentOf(picked.value.trim()) : shown.clones;
    for (const input of inputs) if (input.dataset.offered) input.value = `${base}/${input.dataset.repo}`;
  };

  const form = () => ({ address: addressInput.value.trim(), keyFile: keyInput.value.trim() || null, worker: worker.value });
  const read = async () => {
    clearMarks();
    try {
      shown = await api("POST", "/api/definition", form());
    } catch (error) {
      forget();
      throw error;
    }
    draw();
  };
  readButton.addEventListener("click", async () => {
    const problems = $("editor-problems");
    readButton.disabled = true;
    try {
      await read();
      problems.hidden = true;
    } catch (error) {
      problems.textContent = error.message;
      problems.hidden = false;
      if (error instanceof ApiError && Array.isArray(error.data.problems)) for (const p of error.data.problems) mark(p.field);
      else if (error instanceof ApiError && error.data.field) mark(error.data.field);
    } finally {
      readButton.disabled = false;
    }
  });
  for (const input of [addressInput, keyInput]) input.addEventListener("input", () => { if (shown) forget(); });
  worker.addEventListener("change", () => {
    chosen = worker.value;
    hintKey();
    if (shown) forget();
  });
  forget();

  root.append(
    field("address", "Overseer's address of the tracker, as its page shows it - or its name on the worker's server.",
      h("span", { class: "group address" }, addressInput, readButton), "address"),
    field("key file", "The file holding the agents' key for that server. Its path is kept; the key is never read here.", keyInput, "keyFile"),
    field("worker", "The account it runs on.", worker, "worker"),
    field("paste a key", "Or paste the key itself, for the address's server or else the worker's: it is checked with the server, kept in a file only you can read, and its path goes in key file.",
      pasteKey(keyInput, () => ({ address: addressInput.value.trim(), worker: worker.value })), "key"),
    shownBox);

  const body = { el: root, mark };
  const save = async () => {
    clearMarks();
    if (!shown) {
      await read();
      throw new Error("Read: now say where each repository and place is on this machine, and save again.");
    }
    const loop = { ...form(), name: names.value.trim(), repos: {}, places: {}, settings: settingsPart.collect(), version: state.settingsVersion };
    for (const input of root.querySelectorAll("[data-repo]")) loop.repos[input.dataset.repo] = input.value.trim();
    for (const input of root.querySelectorAll("[data-place]")) loop.places[input.dataset.place] = input.value.trim();
    try {
      await api("POST", "/api/loops/from-tracker", loop);
    } catch (error) {
      if (error.status === 409 && error.data.version) {
        await loadSettings();
        throw new ApiError(409, { error: "The settings were changed since they were read; they are read again now: save again." });
      }
      throw error;
    }
    await loadLoops();
    say(`${loop.name} added, on ${shown.tracker}.`);
  };
  openEditor("A loop from a tracker", body, save, []);
}

// The server a loop names itself, a copy taking its original's (config.overseer_for): with one, its
// worker needs none.
function ownServer(loop, base) {
  return "overseer" in loop ? loop.overseer : (base && base.overseer) || null;
}

// A copy of a loop: its name and its repositories' folders asked for, everything else the
// original's unless set here.
function editCopy(name, raw, base, problems) {
  if (!base) {
    say(`No loop named ${raw.like}, which ${name || "the copy"} is a copy of.`, true);
    return;
  }
  // What the original places, as its definition last read names them.
  const named = ((state.loops || []).find((l) => l.name === base.name) || {}).definition;
  const root = h("div");
  const nameInput = h("input", { value: raw.name, required: true, pattern: "[a-z0-9_-]+" });
  const worker = h("select", {},
    h("option", { value: "", selected: raw.worker === undefined }, `as ${base.name}: ${base.worker}`),
    autoOption(raw.worker === "auto", ownServer(raw, base)),
    (state.settings.workers || []).map((w) => h("option", {
      value: w.name, selected: w.name === raw.worker, disabled: !w.overseer && !ownServer(raw, base),
    }, w.name + (!w.overseer && !ownServer(raw, base) ? " (no server)" : ""))));
  const greyed = () => worker.classList.toggle("copied", worker.value === "");
  worker.addEventListener("change", greyed);
  greyed();
  // A folder left empty is the original's, shown greyed in its place.
  const folder = (kind, key, own, theirs, what) =>
    h("input", { [`data-${kind}`]: key, value: own || "", placeholder: theirs ? `as ${base.name}: ${theirs}` : what });
  const placesBox = h("div");
  // The folder of its own a repository is offered: under the folder of clones, by the copy's name.
  const offered = (repo) => `${named.clones}/${repo}-${nameInput.value.trim()}`;
  // What Save clones first: a new copy's repositories whose offered folder the person left as it is.
  const toClone = [];
  if (named) {
    const project = base.tracker.replace(/^.*\//, "").replace(/\.os$/, "");
    placesBox.append(h("h3", { text: "Where each repository is on this machine" }),
      h("p", { class: "sub", text: `Each its own clone: two loops of ${project} may not commit in one repository. Left empty, a folder is the original's, which only suits a loop that only transcribes.` }));
    for (const repo of named.repos) {
      const input = folder("repo", repo, (raw.repos || {})[repo], (base.repos || {})[repo], "a folder inside a git repository");
      const shown = repoField(name || base.name, named, repo, input, named.repos[0] === repo ? "Sessions run here." : "", () => offered(repo));
      if (!name && shown.clone) {
        input.dataset.offered = "1";
        input.addEventListener("input", () => { delete input.dataset.offered; });
        toClone.push({ repo, input, clone: shown.clone, refresh: shown.refresh });
      }
      placesBox.append(shown.el);
    }
    for (const place of named.places || []) {
      const input = folder("place", place, (raw.places || {})[place], (base.places || {})[place], "a folder; never committed");
      placesBox.append(field(place, "A folder the brief names that is not a repository; left empty, the original's.", input, `places.${place}`));
    }
  }
  // Until a new copy has a name there is no folder to offer; then it follows the name.
  nameInput.addEventListener("input", () => {
    for (const { repo, input, refresh } of toClone) {
      if (!input.dataset.offered) continue;
      input.value = nameInput.value.trim() ? offered(repo) : "";
      refresh();
    }
  });
  const beneath = beneathOf([["the app", state.appDefaults], ["this machine", state.settings.defaults],
    [`the loop ${base.name}`, base.settings]]);
  const settingsPart = settingsEditor(raw.settings || {}, beneath, loopTags(base.name),
    loopLeftOut(state.autoLeftOut[raw.name] ? raw.name : base.name));
  root.append(
    field("name", "The page's name for the loop, unique on this machine: lower case, digits, - and _.", nameInput, "name"),
    field("copy of", `What is not set here is ${base.name}'s, and follows it when it changes.`, h("strong", { text: base.name }), "like"),
    field("tracker", "The original's.", h("select", { disabled: true }, h("option", {}, base.tracker)), "tracker"),
    field("worker", "The account it runs on: another one than the original's, to run on its usage.", worker, "worker"),
    placesBox, h("h3", { text: "Run settings" }), settingsPart.el);
  const body = {
    el: root,
    mark(f) {
      markInputs(root, f);
      settingsPart.mark(f.replace(/^loops\[\d+\]\./, "").replace(/^settings\./, ""));
    },
  };
  const save = async () => {
    // Only what the copy gives itself: the rest stays the original's.
    const loop = { ...raw, name: nameInput.value.trim(), like: base.name };
    delete loop.project;
    if (worker.value) loop.worker = worker.value;
    else delete loop.worker;
    const own = (kind) => {
      const out = {};
      for (const input of root.querySelectorAll(`[data-${kind}]`)) if (input.value.trim()) out[input.dataset[kind]] = input.value.trim();
      return out;
    };
    for (const [key, value] of [["repos", own("repo")], ["places", own("place")], ["settings", settingsPart.collect()]]) {
      if (Object.keys(value).length) loop[key] = value;
      else delete loop[key];
    }
    if (toClone.some(({ input }) => input.dataset.offered)) {
      // Before anything is cloned: a name the settings would refuse must not leave a clone behind.
      if ((state.settings.loops || []).some((l) => l.name === loop.name)) {
        throw new ApiError(400, { error: `There is a loop named ${loop.name} already.`, field: "name" });
      }
      for (const { input, clone } of toClone) if (input.dataset.offered) await clone();
      // Cancelled while it cloned: the clone stays, and no loop is made.
      if (!$("editor").open || !root.isConnected) return;
    }
    await putLoop(name, loop);
  };
  openEditor(name ? `The loop ${name}` : `A copy of ${base.name}`, body, save, problems);
}

$("add-from-tracker").addEventListener("click", () => addFromTracker());
$("stop-all").addEventListener("click", askStopAll);
$("arrange").addEventListener("click", () => {
  arrangeOn = !arrangeOn;
  $("arrange").setAttribute("aria-pressed", String(arrangeOn));
  renderLoops();
});
// The rows were drawn anew under the dialog, so the button that opened it is found by its name.
$("arrange-dialog").addEventListener("close", () => {
  const button = [...$("loops").querySelectorAll("button")].find((b) => b.getAttribute("aria-label") === arrangeOpener);
  if (button) button.focus({ preventScroll: true });
});
document.addEventListener("keydown", (event) => { if (event.key === "Escape") endDrag(false); });
$("arrange-cancel").addEventListener("click", () => $("arrange-dialog").close());
$("stop-all-finish").addEventListener("click", () => stopAll(false, $("stop-all-quit").checked));
$("stop-all-kill").addEventListener("click", () => stopAll(true, $("stop-all-quit").checked));

// This machine: its workers and its settings.

async function renderMachine() {
  try {
    await loadSettings();
  } catch (error) {
    failed(error);
    return;
  }
  drawWorkers();
  drawMachineSettings();
  loadAccounts(false).catch(failed);
}

// A worker's last usage, and when it was reported, so that an old line can be told from a new one.
function usageText(usage) {
  if (!usage || !usage.line) return "";
  // An API key's line is said without a report: it has no allowance to report.
  if (!usage.at) return usage.line;
  const line = localResets(usage.line, usage.resets);
  const at = new Date(usage.at * 1000);
  const today = at.toDateString() === new Date().toDateString();
  const when = at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return `${line} (reported ${today ? when : `${at.toLocaleDateString([], { weekday: "short" })} ${when}`})`;
}

// The usage alone is read from the workers' files, not from its program, so it is asked for on each
// poll while this view is shown, and the lines are changed in place: redrawing the cards would
// lose a worker's edit form left open.
async function readUsage() {
  const data = await api("GET", "/api/usage");
  for (const [name, usage] of Object.entries(data.workers)) {
    const said = workerOf(name);
    if (said) said.usage = usage;
    const worker = (state.settings.workers || []).find((w) => w.name === name);
    for (const el of document.querySelectorAll("#workers [data-drawn]")) {
      if (el.dataset.worker !== name || !worker) continue;
      // Put in only when it says something else, so that its button keeps the keyboard.
      const drawn = el.classList.contains("usage") ? usageLine(worker, usage) : limitCard(worker, usage);
      if (drawn.dataset.drawn !== el.dataset.drawn) el.replaceWith(drawn);
    }
  }
  fitMore();
}

// The lines of a worker's card that come or change after it is drawn: each has its one line from the
// start, cut where the card ends, so that the cards stay in place (item steady-page).
function loginLine(worker, said) {
  const engine = engineOf(worker);
  if (!said) return h("div", { class: "with-more" }, h("span", { class: "problem cut", text: `asking ${engine}...` }));
  const { state: signed, line, trouble } = said.login;
  const lines = [{ text: line, class: signed === "in" ? "" : "problem" }];
  if (trouble) lines.push({ text: trouble, class: "problem" });
  if ((signed !== "in" || trouble) && said.loginCommand) lines.push({ text: said.loginCommand, pre: true });
  return h("div", { class: "with-more" }, cut(trouble ? `${line} - ${trouble}` : line, { class: lines.length > 1 || signed !== "in" ? "problem" : "" }),
    moreButton(`login:${worker.name}`, `All that is said of ${worker.name}'s login`, lines, lines.length - 1));
}

function usageLine(worker, usage) {
  const text = usageText(usage);
  return h("div", { class: "usage with-more", "data-worker": worker.name, "data-drawn": text },
    cut(text, { class: "c-darkcyan mono" }), moreButton(`usage:${worker.name}`, `The whole of ${worker.name}'s usage`, [{ text }]));
}

function drawWorkers() {
  const box = $("workers");
  box.replaceChildren();
  const found = $("found");
  found.replaceChildren();
  const accounts = state.accounts;
  const loops = state.settings.loops || [];
  const original = (l) => (l.like ? loops.find((o) => o.name === l.like) : null);
  for (const worker of state.settings.workers || []) {
    const said = accounts ? accounts.workers.find((w) => w.name === worker.name) : null;
    const overseer = worker.overseer || {};
    const stranded = loops.filter((l) => (l.worker || (original(l) || {}).worker) === worker.name && !ownServer(l, original(l))).map((l) => l.name);
    const engine = engineOf(worker);
    box.append(h("div", { class: "card" },
      h("div", { class: "head" },
        h("span", {}, h("strong", { text: worker.name }), h("span", { class: "chip", text: PROGRAMS[engine].label })),
        h("span", {}, said && said.default ? h("span", { class: "sub", text: "the default for a new loop" }) :
          h("button", { type: "button", class: "small", onclick: () => setDefault(worker.name) }, "Make it the default"),
          " ", h("button", { type: "button", class: "small", onclick: () => editWorker(worker.name) }, "Edit"))),
      h("div", { class: "folder" }, cut(folderText(engine, worker[engine]), { class: "mono" }), said && said.signIn ? cut(said.signIn, { class: "sub" }) : null),
      loginLine(worker, said),
      usageLine(worker, said && said.usage),
      limitCard(worker, said && said.usage),
      routesText(worker) ? h("div", { class: "sub" }, "its own routes: ", h("span", { class: "mono", text: routesText(worker) })) : null,
      worker.manager ? h("div", { class: "sub" }, "manager ", h("span", { class: "mono", text: worker.manager }), ": its loops take their items first") : null,
      worker.assignedOnly ? h("div", { class: "sub", text: "its loops take only the items assigned to its account" }) : null,
      levelsOf(worker).length < COMPLEXITIES.length ? h("div", { class: "sub" }, "takes only items at level ", h("span", { class: "mono", text: levelsOf(worker).join(", ") })) : null,
      worker.overseer ? h("div", { class: "sub" }, "server ", h("span", { class: "mono", text: overseer.server || "" }),
        ", key file ", h("span", { class: "mono", text: overseer.keyFile || "" }))
        : stranded.length ? h("div", { class: "problem", text: `no server: ${stranded.join(", ")} ${stranded.length === 1 ? "reaches its tracker" : "reach their trackers"} through this worker, and cannot run` })
        : h("div", { class: "sub", text: "no server of its own: each of its loops names one, as a loop added from a tracker's whole address does" })));
  }
  // One line, whether it is still looking or has found any: the form and the settings are under it.
  const others = accounts ? accounts.found : [];
  found.append(h("span", { class: "note", text: !accounts ? "Looking for accounts on this machine that no worker names yet..."
    : others.length ? "Accounts on this machine that no worker names yet:" : "Every account found on this machine has a worker." }),
    ...others.map((f) => h("span", { class: "found-account" },
      h("span", { class: "mono", text: folderText(f.engine, f[f.engine]) }), h("span", { class: "chip", text: PROGRAMS[f.engine].label }),
      h("button", { type: "button", class: "small", onclick: () => addWorker(f.engine, f[f.engine], f.name) }, `Add as ${f.name}`))));
  fitMore();
}

// The levels of the items a worker takes (item worker-levels): all of them when it does not say.
const levelsOf = (worker) => (worker.levels ? COMPLEXITIES.filter((c) => worker.levels.includes(c)) : COMPLEXITIES);

// A worker's own routes, each with what it sets of one.
function routesText(worker) {
  return ROUTE_KEYS.map((k) => [k, (worker.routes || {})[k]])
    .filter(([, r]) => r && (r.model || r.effort))
    .map(([k, r]) => `${k} ${[r.model, r.effort].filter(Boolean).join("/")}`).join(", ");
}

// A worker's own limits on its card: what they are, the one it is past, and the button that lets its
// loops go on past it.
function limitCard(worker, usage) {
  const over = usage && usage.over;
  const lines = [];
  if (over) lines.push({ text: `past it: ${overText(over)}`, class: "problem" });
  for (const [key, until] of Object.entries((usage && usage.approved) || {})) {
    if (key === "overage") continue;
    lines.push({ text: `going on past its ${(LIMIT_WINDOWS.find(([k]) => k === key) || [key, key])[1]} limit, approved, until ${new Date(until * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })}` });
  }
  lines.push({ text: limitsText(worker) });
  const text = lines.map((l) => l.text).join("; ");
  return h("div", { class: "limits", "data-worker": worker.name, "data-drawn": JSON.stringify([text, over && over.window]) },
    h("div", { class: "with-more" }, h("span", { class: "sub cut", title: text }, over ? [h("span", { class: "past", text: lines[0].text }), `; ${lines.slice(1).map((l) => l.text).join("; ")}`] : text),
      moreButton(`limits:${worker.name}`, `The whole of ${worker.name}'s limits`, lines)),
    over && over.window !== "overage" ? h("button", { type: "button", class: "small", onclick: () => approveLimit(worker.name, over.window) }, "Go on past the limit") : null,
    over ? checkUsageButton(worker.name) : null);
}

async function addWorker(engine, folder, name) {
  try {
    await api("POST", "/api/accounts", { engine, [engine]: folder || null, name: name || undefined });
    await loadSettings();
    await loadAccounts(true);
    drawWorkers();
    say("Worker added.");
  } catch (error) {
    failed(error);
  }
}

$("add-worker").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.target;
  addWorker(form.engine.value, form.folder.value.trim() || null, form.name.value.trim() || null).then(() => {
    form.reset();
    addWorkerFor();
  });
});

// The form's folder is the chosen program's.
function addWorkerFor() {
  const form = $("add-worker");
  const program = PROGRAMS[form.engine.value];
  $("add-worker-folder").textContent = `${program.label} folder`;
  form.folder.placeholder = `${program.example}, or empty for ${program.home}`;
  $("add-worker-note").textContent = program.note;
  $("add-worker-note").hidden = !program.note;
}
$("add-worker").engine.addEventListener("change", addWorkerFor);
addWorkerFor();

async function setDefault(name) {
  try {
    await api("POST", "/api/accounts/default", { worker: name });
    await loadSettings();
    await loadAccounts(true);
  } catch (error) {
    failed(error);
  }
}

// The settings file as a whole, changed in one place and written back from the version read.
async function saveSettings(change) {
  const raw = copy(state.settings);
  change(raw);
  try {
    const data = await api("PUT", "/api/settings", { version: state.settingsVersion, settings: raw });
    state.settings = data.settings;
    state.settingsVersion = data.version;
    state.autoLeftOut = data.autoLeftOut || {};
  } catch (error) {
    if (error.status === 409) {
      await loadSettings();
      throw new ApiError(409, { error: "The settings were changed since they were read; they are read again now: look it over and save again." });
    }
    throw error;
  }
}

// A key pasted in rather than a file made by hand (item paste-key): the server checks that it signs
// in, writes it to a file only this person can read, and answers the account and the path, which
// goes in the key-file field. The key is kept nowhere on the page: the field is emptied once saved.
// `target` gives what says which server it is for: {server}, or {address, worker}.
function pasteKey(keyFileInput, target) {
  const input = h("input", { type: "password", autocomplete: "off", spellcheck: "false", placeholder: "paste the key Overseer's page made" });
  const button = h("button", { type: "button", text: "Save key" });
  const said = h("span", { class: "sub" });
  button.addEventListener("click", async () => {
    button.disabled = true;
    input.classList.remove("wrong");
    try {
      const saved = await api("POST", "/api/keys", { key: input.value, ...target() });
      input.value = "";
      keyFileInput.value = saved.path;
      keyFileInput.dispatchEvent(new Event("input"));
      said.classList.remove("problem");
      said.textContent = `Signs in as ${saved.account}; kept in ${saved.path}, readable by you alone.`;
    } catch (error) {
      said.classList.add("problem");
      said.textContent = error.message;
      if (error instanceof ApiError && error.data.field === "key") input.classList.add("wrong");
    } finally {
      button.disabled = false;
    }
  });
  return h("span", { class: "group paste-key" }, input, button, said);
}

function editWorker(name) {
  const worker = (state.settings.workers || []).find((w) => w.name === name);
  if (!worker) return;
  const root = h("div");
  const engine = engineOf(worker);
  const program = PROGRAMS[engine];
  const account = h("input", { value: worker[engine] || "", placeholder: `empty for the default account, ${program.home}` });
  const hasServer = h("input", { type: "checkbox", checked: !!worker.overseer });
  const server = h("input", { value: (worker.overseer || {}).server || "", placeholder: "https://..." });
  const keyFile = h("input", { value: (worker.overseer || {}).keyFile || "", placeholder: "~/.overseer/agent.key" });
  const manager = h("input", { value: worker.manager || "", placeholder: "empty for none" });
  const assignedOnly = h("input", { type: "checkbox", checked: worker.assignedOnly === true });
  const levels = COMPLEXITIES.map((c) => h("input", { type: "checkbox", value: c, checked: levelsOf(worker).includes(c) }));
  // How it signs in: the folder's login, or a token or key from an environment variable
  // named here - the variable, never the secret.
  const signKind = worker.signIn ? Object.keys(worker.signIn)[0] : "";
  const signIn = h("select", {},
    h("option", { value: "", text: engine === "opencode" ? "the API key in OPENCODE_API_KEY" : `the login in its ${program.label} folder` }),
    engine === "claude" ? h("option", { value: "token", text: "a token (claude setup-token)" }) : null,
    h("option", { value: "apiKey", text: engine === "opencode" ? "an API key in another variable" : "an API key, billed per use" }));
  signIn.value = signKind;
  const signVariable = h("input", { class: "mono", value: signKind ? worker.signIn[signKind] : "",
    placeholder: { codex: "OPENAI_KEY_MAIN", opencode: "OPENCODE_KEY" }[engine] || "CLAUDE_CODE_OAUTH_TOKEN" });
  // Its own model and effort for each route; one left empty is the loop's, or Codex's default model.
  const roster = rosterOf(engine);
  const routeInputs = ROUTE_KEYS.map((key) => {
    const route = (worker.routes || {})[key] || {};
    // A Codex worker's are offered the Codex models (item codex-models), an OpenCode Go one's Go's.
    if (roster) return [key, ...rosterRouteInputs(roster, route, key, "model")];
    return [key,
      h("input", { class: "short", value: route.model || "", placeholder: "model", "aria-label": `${key} model` }),
      h("input", { class: "short", value: route.effort || "", placeholder: "effort", "aria-label": `${key} effort` })];
  });
  // What each model's tokens cost, a line each, for Codex, which says only the tokens (item codex-usage).
  const prices = h("textarea", { class: "mono", rows: "3", spellcheck: "false", placeholder: "model input cached output" });
  prices.value = Object.entries(worker.prices || {}).map(([model, p]) => `${model} ${p.input} ${p.cachedInput} ${p.output}`).join("\n");
  // Its own usage limits (item h87x), as %: the 5-hour and weekly windows, any other its limits or
  // its last report name, and the extra usage, which reports say is used or not, never how much.
  const limits = worker.limits || {};
  const said = workerOf(name);
  const reported = Object.keys(((said && said.usage && said.usage.rate) || {}).unifiedWindows || {});
  const windows = [...LIMIT_WINDOWS, ...(engine === "opencode" ? [["monthly", "monthly"]] : [])];
  for (const key of [...reported, ...Object.keys(limits)]) {
    if (key !== "overage" && !windows.some(([k]) => k === key)) windows.push([key, key.replace(/_/g, " ")]);
  }
  const limitInputs = windows.map(([key, label]) => [key, label, h("input", {
    type: "number", class: "short", min: "0", max: "100", step: "1", placeholder: "none",
    value: limits[key] != null ? String(Math.round(limits[key] * 100)) : "" })]);
  // Extra usage, billed past the plan's allowance (item 83ys): none unless ticked here.
  const extraUsage = h("input", { type: "checkbox", checked: worker.extraUsage === true });
  root.append(
    field(`${program.label} folder`, [`The account's folder, ${program.variable}; empty for the default account.`, program.note].filter(Boolean).join(" "), account, engine),
    field("routes", "Its own model and effort for each kind of session, over the project's and the loop's. " + (roster
      ? `A model left empty is the run setting ${roster}', else ${engine === "codex" ? "Codex's own default" : ROSTERS[roster].empty}, never the project's, which is Claude's; an effort left empty is ${roster}', else the project's.`
      : "What is left empty is theirs."),
      routeInputs.map(([key, model, effort]) => h("span", { class: "group" }, h("span", { class: "sub", text: key }), model, effort)), "routes"),
    engine === "claude" ? "" : field("prices", "For the cost of its sessions: a model a line, then dollars per million tokens of input, of cached input and of output. "
      + (engine === "opencode" ? "A model with no line has Go's own list price." : "A model with no line is shown in tokens, with no cost."), prices, "prices"),
    field("a server", "The Overseer server the trackers are on, and the key its loops sign with.", h("label", { class: "group" }, hasServer, "this worker has one"), "overseer"),
    field("server", "The server's address.", server, "server"),
    field("key file", "Where the agents' key is kept: a path only, never the key.", keyFile, "keyFile"),
    field("paste a key", "Or paste the key itself: it is checked with the server, kept in a file only you can read, and its path goes above.",
      pasteKey(keyFile, () => ({ server: server.value.trim() })), "key"),
    field("manager", "The Overseer username whose items this worker's loops take first; empty for none.", manager, "manager"),
    field("assigned items only", "Its loops take only the items for the account its key signs in as, by their for column or a mention. Items for no one, quick-add requests and voice messages are left to other loops.",
      h("label", { class: "group" }, assignedOnly, "take only items assigned to its account"), "assignedOnly"),
    field("levels", "The complexities of the items its loops take, in every project. One with no level yet is unassigned: without it, the worker triages no such item. A triage builds its item only if the level it gave is one of these.",
      levels.map((box) => h("label", { class: "group" }, box, box.value)), "levels"),
    field("signs in with", `How its sessions sign in to ${program.label}. ${engine === "claude" ? "A token or" : "A"} key is read from an environment variable where agentloop runs, as in a container.`, signIn, "signIn"),
    field("variable", "The name of the environment variable holding the token or key: never the secret itself.", signVariable, "signIn"),
    ...limitInputs.map(([key, label, input]) => field(`${label} limit`,
      `Its loops pause before a session once this % of the ${label} allowance is used, until it resets or you approve going on past it; empty for none.`,
      h("span", { class: "group" }, input, "%"), "limits")),
    field("extra usage", "Whether its sessions may go on into extra usage, billed past the plan's allowance. Unticked, a session that reports using it is ended and resumed once the window resets, and no approval lets it go on.",
      h("label", { class: "group" }, extraUsage, "allow paid extra usage"), "extraUsage"));
  const body = { el: root, mark: (f) => markInputs(root, f) };
  openEditor(`The worker ${name}`, body, async () => {
    await saveSettings((raw) => {
      const w = raw.workers.find((x) => x.name === name);
      w[engine] = account.value.trim() || null;
      const routes = {};
      for (const [key, model, effort] of routeInputs) {
        const route = {};
        if (model.value.trim()) route.model = model.value.trim();
        if (effort.value.trim()) route.effort = effort.value.trim();
        if (Object.keys(route).length) routes[key] = route;
      }
      if (Object.keys(routes).length) w.routes = routes;
      else delete w.routes;
      const priced = {};
      for (const line of prices.value.split("\n").map((l) => l.trim()).filter(Boolean)) {
        const [model, ...each] = line.split(/\s+/);
        // A line that is not a model and three numbers is for the server to refuse, naming the model.
        const [input, cachedInput, output] = each.map(Number);
        priced[model] = each.length === 3 ? { input, cachedInput, output } : {};
      }
      if (Object.keys(priced).length) w.prices = priced;
      else delete w.prices;
      w.overseer = hasServer.checked ? { server: server.value.trim(), keyFile: keyFile.value.trim() } : null;
      w.manager = manager.value.trim() || null;
      if (assignedOnly.checked) w.assignedOnly = true;
      else delete w.assignedOnly;
      // All of them is no limit, and not written; none is for the server to refuse.
      const takes = levels.filter((box) => box.checked).map((box) => box.value);
      if (takes.length < COMPLEXITIES.length) w.levels = takes;
      else delete w.levels;
      if (signIn.value) w.signIn = { [signIn.value]: signVariable.value.trim() };
      else delete w.signIn;
      const set = {};
      for (const [key, , input] of limitInputs) {
        if (input.value.trim() !== "") set[key] = Number(input.value) / 100;
      }
      if (Object.keys(set).length) w.limits = set;
      else delete w.limits;
      if (extraUsage.checked) w.extraUsage = true;
      else delete w.extraUsage;
    });
    await loadAccounts(true);
    drawWorkers();
    // A key file is never deleted with the setting that named it: say where it is left.
    const before = (worker.overseer || {}).keyFile;
    const left = before && (!hasServer.checked || keyFile.value.trim() !== before) ? ` The key file ${before} is left where it is.` : "";
    say(`${name} saved.${left}`);
  });
}

function drawMachineSettings() {
  const form = $("machine-settings");
  form.replaceChildren();
  const raw = state.settings;
  const port = h("input", { type: "number", class: "short", min: "0", max: "65535", value: (raw.server || {}).port ?? "", placeholder: "8765" });
  const install = h("input", { value: raw.install || "", placeholder: "not built yet" });
  const claude = h("input", { value: raw.claude || "", placeholder: "found on PATH" });
  const codex = h("input", { value: raw.codex || "", placeholder: "found on PATH" });
  const defaults = settingsEditor(raw.defaults || {}, beneathOf([["the app", state.appDefaults]]), null, machineLeftOut);
  const problem = h("p", { class: "problems", hidden: true });
  form.append(
    field("page's port", "The port agentloop serve listens on, on 127.0.0.1; used from the next start of the server.", port, "server.port"),
    field("build installed at", "Where agentloop build puts the copy of the app that runs.", install, "install"),
    field("claude", "The claude to run, where it is not on PATH.", claude, "claude"),
    field("codex", "The codex to run, where it is not on PATH.", codex, "codex"),
    h("h3", { text: "Run settings for every loop here" }),
    h("p", { class: "note", text: "Beneath each project's and each loop's own." }),
    defaults.el, problem,
    h("div", { class: "buttons" }, h("button", { type: "submit", class: "primary" }, "Save")));
  form.onsubmit = async (event) => {
    event.preventDefault();
    problem.hidden = true;
    try {
      await saveSettings((r) => {
        const p = port.value.trim();
        if (p) r.server = { ...(r.server || {}), port: Number(p) };
        else if (r.server) delete r.server.port;
        r.install = install.value.trim() || null;
        r.claude = claude.value.trim() || null;
        if (codex.value.trim()) r.codex = codex.value.trim();
        else delete r.codex;
        // An Overseer library named here once means nothing now: the server hands out the template.
        delete r.overseer;
        // The empty list of bundle folders settings held before bundles went (item drop-bundle-source).
        delete r.bundles;
        r.defaults = defaults.collect();
      });
      say("This machine's settings saved.");
      drawMachineSettings();
    } catch (error) {
      problem.textContent = error.message;
      problem.hidden = false;
      if (error instanceof ApiError && error.data.field) {
        markInputs(form, error.data.field);
        defaults.mark(error.data.field.replace(/^defaults\./, ""));
      }
    }
  };
}

// Starting the page

$("side-by-side").addEventListener("change", () => {
  layout();
  savePanes();
});
window.addEventListener("hashchange", showView);

// The loops' menu: closed by a press outside it, by Escape and by Tab, and moved along by the arrows.
document.addEventListener("pointerdown", (event) => {
  if (openMore && !$("more").contains(event.target)) {
    const button = event.target instanceof Element && event.target.closest("[data-more]");
    if (!button || button.dataset.more !== openMore.key) closeMore(false);
  }
  if (!openMenu || $("loop-menu").contains(event.target)) return;
  // A press on its own chevron closes it by the click.
  const chevron = event.target instanceof Element && event.target.closest("[data-menu]");
  if (!chevron || chevron.dataset.menu !== openMenu.name) closeMenu(false);
}, true);
$("loop-menu").addEventListener("keydown", (event) => {
  const items = [...event.currentTarget.children];
  const index = items.indexOf(document.activeElement);
  const to = { ArrowDown: index + 1, ArrowUp: index < 0 ? -1 : index - 1, Home: 0, End: -1 }[event.key];
  if (to !== undefined) focusItem(to);
  else if (event.key === "Escape" || event.key === "Tab") closeMenu(true);
  else return;
  event.preventDefault();
});
$("more").addEventListener("keydown", (event) => {
  if (event.key !== "Escape" && event.key !== "Tab") return;
  closeMore(true);
  event.preventDefault();
});
window.addEventListener("resize", () => {
  placeMenu();
  // What is cut depends on the width.
  fitMore();
});
window.addEventListener("scroll", (event) => {
  placeMenu();
  if (event.target !== $("more")) placeMore();
}, true);
window.addEventListener("hashchange", () => {
  closeMenu(false);
  closeMore(false);
});
$("message-close").addEventListener("click", () => say(""));

// The rows depend on the width, and the wrapped lines with it; a change of height alone, as the
// loop list grows, changes neither.
let panesWidth = 0;
new ResizeObserver(() => {
  const width = $("panes").clientWidth;
  if (width === panesWidth) return;
  panesWidth = width;
  arrange();
  followToEnd();
}).observe($("panes"));

async function poll() {
  if (!document.hidden) {
    try {
      await loadLoops();
      if (!$("view-machine").hidden) await readUsage();
    } catch (error) {
      if (!closed(error)) failed(error);
    }
  }
  setTimeout(poll, POLL_MS);
}

// One request for all the panes, and the next once it is answered: a stream for each pane would
// take up the six connections a browser has for a host, and leave none for anything else. A request
// that failed is simply asked again.
async function followOutput() {
  const asked = [...state.panes.values()];
  if (asked.length && !document.hidden) {
    try {
      const data = await api("POST", "/api/output", { loops: Object.fromEntries(asked.map((p) => [p.name, p.lastId])) });
      for (const pane of asked) {
        // A pane closed, or closed and opened again, meanwhile begins from its own start.
        const answer = data.loops[pane.name];
        if (answer && state.panes.get(pane.name) === pane) pane.take(answer);
      }
    } catch (_) { /* The next round asks again. */ }
  }
  setTimeout(followOutput, OUTPUT_MS);
}

// What the server runs, on the right of the top bar: the version and the commit, with the whole of
// `agentloop version`'s line, the build's time with it, on hover (item ba7s). Asked once, since a
// server runs one build until it is started again.
async function showVersion() {
  const about = await api("GET", "/api/about");
  const parts = [`v${about.version}`];
  if (about.commit) parts.push(about.commit.slice(0, 7));
  if (about.clean === false) parts.push("dirty");
  if (about.kind === "installed") parts.push("installed");
  const shown = document.getElementById("app-version");
  shown.textContent = parts.join(" · ");
  shown.title = about.line;
}

(async function start() {
  showView();
  showVersion().catch(() => {});
  try {
    // Opening a pane saves the panes, so what was kept is restored before any is opened.
    await readLoops();
    restorePanes();
    openAlive();
    loadSettings().catch(() => {});
    loadAccounts(false).catch(() => {});
  } catch (error) {
    failed(error);
  }
  setTimeout(poll, POLL_MS);
  followOutput();
})();
