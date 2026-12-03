"use strict";
const $ = (id) => document.getElementById(id);
const area = $("text");
let original = "", history = [], changes = [], issues = [], report = null, samples = [], selection = "", busy = false;

// Tout le contenu est inséré avec textContent : aucun HTML venant du document n'est interprété.
function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
const notice = (text) => { $("notice").textContent = text; };

function show(tab) {
  document.querySelectorAll(".panel").forEach((p) => { p.hidden = p.id !== tab; });
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
}

async function api(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(typeof data.detail === "string" ? data.detail : "La demande a échoué.");
  }
  return response;
}
const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

async function task(label, work) {
  if (busy) return;
  busy = true;
  document.body.style.cursor = "progress";
  notice(label);
  try { notice((await work()) || ""); }
  catch (error) { notice(error.message); }
  finally { busy = false; document.body.style.cursor = ""; }
}

// Les résultats calculés sur un ancien texte sont effacés
function invalidate() {
  changes = []; issues = []; report = null;
  renderChanges();
  $("diagnostic").replaceChildren(el("p", "Le texte a changé : relancez l'analyse.", "hint"));
  $("report").replaceChildren(el("p", "Demandez une synthèse.", "hint"));
}
function load(text) {
  area.value = original = text;
  history = []; selection = "";
  $("undo").disabled = true; $("original").disabled = !text;
  invalidate();
  $("messages").replaceChildren();
}
function replaceText(text) {
  history.push(area.value);
  area.value = text;
  $("undo").disabled = false; $("original").disabled = false;
}

function log(agents) {
  for (const a of agents) $("log").append(el("li", `${a.agent} — ${a.engine} — ${a.ms} ms`));
  $("log").scrollTop = $("log").scrollHeight;
}

function chips(title, values) {
  const box = el("div");
  box.append(el("h3", title));
  if (!values.length) box.append(el("span", "Aucun élément", "hint"));
  values.forEach((v) => box.append(el("span", v, "chip")));
  return box;
}
function renderIssues(list) {
  const nodes = [el("h3", `Points à vérifier (${list.length})`)];
  if (!list.length) nodes.push(el("p", "Aucun problème détecté. Cela ne garantit pas l'exactitude.", "hint"));
  for (const i of list) {
    const item = el("div", undefined, `item ${i.severity}`);
    item.append(el("strong", `${i.type} · gravité ${i.severity}${i.paragraph ? " · §" + i.paragraph : ""}`), el("div", i.message));
    if (i.excerpt) item.append(el("div", `« ${i.excerpt} »`, "hint"));
    if (i.excerpt && area.value.includes(i.excerpt)) {
      const go = el("button", "Voir dans le texte");
      go.onclick = () => {
        const start = area.value.indexOf(i.excerpt);
        if (start < 0) { notice("Ce passage a changé."); return; }
        area.focus();
        area.setSelectionRange(start, start + i.excerpt.length);
        selection = i.excerpt;
        notice("Passage sélectionné : une correction demandée s'y limitera.");
      };
      item.append(go);
    }
    nodes.push(item);
  }
  return nodes;
}

function renderChanges() {
  $("count").textContent = changes.length ? `(${changes.length})` : "";
  const box = $("changes");
  box.replaceChildren();
  if (!changes.length) { box.append(el("p", "Aucune modification en attente.", "hint")); return; }
  const all = el("div", undefined, "row");
  const yes = el("button", "Tout accepter", "primary"), no = el("button", "Tout refuser");
  yes.onclick = () => {
    let text = area.value;
    changes.forEach((c) => { text = text.replace(c.original, () => c.replacement); });
    replaceText(text); changes = []; issues = []; report = null; renderChanges();
  };
  no.onclick = () => { changes = []; renderChanges(); };
  all.append(yes, no);
  box.append(all);
  changes.forEach((c, index) => {
    const item = el("div", undefined, "item");
    const row = el("div", undefined, "row");
    const accept = el("button", "Accepter", "primary"), refuse = el("button", "Refuser");
    accept.onclick = () => {
      if (!area.value.includes(c.original)) notice("Ce passage a changé : modification ignorée.");
      else { replaceText(area.value.replace(c.original, () => c.replacement)); issues = []; report = null; }
      changes.splice(index, 1); renderChanges();
    };
    refuse.onclick = () => { changes.splice(index, 1); renderChanges(); };
    row.append(accept, refuse);
    item.append(el("del", c.original), el("ins", c.replacement || "(suppression)"), el("div", c.reason, "hint"), row);
    box.append(item);
  });
}

$("analyze").onclick = () => task("Les agents analysent le document…", async () => {
  if (!area.value.trim()) throw new Error("Ajoutez d'abord un document.");
  const sent = area.value;
  const data = await (await post("/api/analyze", { text: sent })).json();
  log(data.agents);
  if (area.value !== sent) return "Le texte a changé pendant l'analyse : relancez-la.";
  const a = data.analysis;
  issues = data.issues;
  $("diagnostic").replaceChildren(
    el("h3", "Thème"), el("div", `${a.theme} (${a.type})`),
    el("div", `${a.stats.mots} mots · ${a.stats.phrases} phrases · ${a.stats.paragraphes} paragraphes · ${a.stats.mots_par_phrase} mots par phrase`, "hint"),
    ...renderIssues(issues), chips("Structure", a.structure), chips("Entités", a.entities),
    chips("Dates", a.dates), chips("Mots-clés", a.keywords));
  show("diagnostic");
  return data.warnings.join(" ");
});

function ask(message) {
  task("Un agent traite votre demande…", async () => {
    if (!area.value.trim()) throw new Error("Ajoutez d'abord un document.");
    const sent = area.value;
    $("messages").append(el("div", message, "msg me"));
    const data = await (await post("/api/chat", { text: sent, message, selection })).json();
    log(data.agents);
    $("messages").append(el("div", data.reply, "msg"));
    $("messages").scrollTop = $("messages").scrollHeight;
    if (area.value !== sent) return "Le texte a changé pendant le traitement : relancez la demande.";
    if (data.changes) { changes = data.changes; renderChanges(); if (changes.length) show("changes"); }
    if (data.issues) { issues = data.issues; $("diagnostic").replaceChildren(...renderIssues(issues)); show("diagnostic"); }
    if (data.report) {
      report = data.report;
      issues = report.open_points.map((m) => ({ message: m }));
      const points = el("ul"), open = el("ul");
      report.key_points.forEach((p) => points.append(el("li", p)));
      report.open_points.forEach((p) => open.append(el("li", p)));
      const table = el("table");
      (report.fields || []).forEach((f) => { const row = el("tr"), head = el("th", f.label); head.scope = "row"; row.append(head, el("td", f.value)); table.append(row); });
      $("report").replaceChildren(el("h2", report.title), el("p", report.summary), el("h3", "Fiche structurée"), table, el("h3", "Points clés"), points, el("h3", "Points à vérifier"), open);
      show("report");
    }
    return data.warnings.join(" ");
  });
}

$("form").onsubmit = (event) => {
  event.preventDefault();
  const message = $("message").value.trim();
  if (message && !busy) { $("message").value = ""; ask(message); }
};
document.querySelectorAll("[data-ask]").forEach((b) => { b.onclick = () => ask(b.dataset.ask); });
document.querySelectorAll("[data-tab]").forEach((b) => { b.onclick = () => show(b.dataset.tab); });

area.addEventListener("select", () => {
  selection = area.value.slice(area.selectionStart, area.selectionEnd);
  if (selection) notice(`Passage sélectionné (${selection.length} caractères) : les corrections s'y limiteront.`);
});
area.addEventListener("click", () => { if (area.selectionStart === area.selectionEnd && selection) { selection = ""; notice(""); } });
area.addEventListener("input", () => { selection = ""; $("original").disabled = false; invalidate(); });

$("undo").onclick = () => { area.value = history.pop(); $("undo").disabled = !history.length; invalidate(); };
$("original").onclick = () => { replaceText(original); invalidate(); };

function importFile(file) {
  if (!file) return;
  task("Lecture du fichier…", async () => {
    const form = new FormData();
    form.append("file", file);
    const data = await (await api("/api/import", { method: "POST", body: form })).json();
    load(data.text);
    return data.truncated ? "Document tronqué à 40 000 caractères." : "Document importé.";
  });
}
$("file").onchange = (event) => { importFile(event.target.files[0]); event.target.value = ""; };
document.addEventListener("dragover", (event) => { if (event.dataTransfer.types.includes("Files")) event.preventDefault(); });
document.addEventListener("drop", (event) => {
  if (!event.dataTransfer.files.length) return;
  event.preventDefault();
  importFile(event.dataTransfer.files[0]);
});
$("sample").onchange = (event) => {
  const found = samples.find((s) => s.id === event.target.value);
  if (found) { load(found.text); notice("Fiche chargée. Elle contient des erreurs volontaires."); }
  event.target.value = "";
};

$("export").onclick = () => task("Préparation de l'export…", async () => {
  if (!area.value.trim()) throw new Error("Ajoutez d'abord un document.");
  const format = $("format").value;
  const blob = await (await post("/api/export", { text: area.value, format, report, issues })).blob();
  const link = el("a");
  link.href = URL.createObjectURL(blob);
  link.download = `docagent.${format}`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
});

api("/api/status").then((r) => r.json()).then((s) => { $("status").textContent = s.llm ? `IA connectée : ${s.model}` : "Mode secours : règles locales"; });
api("/api/samples").then((r) => r.json()).then((list) => {
  samples = list;
  list.forEach((s) => { const o = el("option", s.title); o.value = s.id; $("sample").append(o); });
});

// Fiche envoyée par le musée : la partie après # n'est pas transmise au serveur lors du chargement
if (location.hash.startsWith("#texte=")) {
  try { load(decodeURIComponent(location.hash.slice(7)).slice(0, 40000)); notice("Fiche reçue du musée."); }
  catch { notice("Lien de fiche illisible."); }
  window.history.replaceState(null, "", location.pathname);
}
