// The questionnaire page: /survey?part=A|B|C|log[&round=practice|1|2|3]. The form is built from the
// definitions in webui/survey.py (GET /api/survey) and posted back to /api/survey.
const $ = (id) => document.getElementById(id);
const params = new URLSearchParams(location.search);
const part = params.get("part");
const round = params.get("round");

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else node.setAttribute(k, v);
  }
  node.append(...children.filter((c) => c != null));
  return node;
}

function radios(name, values, labelFor, wrapClass) {
  return el("div", { class: wrapClass }, ...values.map((v) =>
    el("label", {}, el("input", { type: "radio", name, value: v }), labelFor(v))));
}

function field(q, prefill) {
  const legend = el("legend", {}, /^[EFO]\d$/.test(q.id) ? el("span", { class: "qid" }, q.id) : null, q.text);
  const box = el("fieldset", { "data-q": q.id }, legend);
  if (q.type === "choice") {
    box.append(radios(q.id, q.options, (v) => v, "options"));
  } else if (q.type === "scale") {
    const values = [];
    for (let i = q.min; i <= q.max; i++) values.push(String(i));
    box.append(radios(q.id, values, (v) => v, `scale${values.length > 8 ? " wide" : ""}`));
    const ends = q.ends || [q.labels[0], q.labels[q.labels.length - 1]];
    box.append(el("div", { class: "ends" }, el("span", {}, `${q.min} = ${ends[0]}`),
      el("span", {}, `${q.max} = ${ends[1]}`)));
  } else if (q.type === "rank") {
    const grid = el("div", { class: "rank" });
    const n = q.items.length;
    for (const item of q.items) {
      const select = el("select", { name: `${q.id}.${item.id}`, "aria-label": item.label },
        el("option", { value: "" }, "–"));
      for (let i = 1; i <= n; i++) select.append(el("option", { value: String(i) }, String(i)));
      grid.append(el("span", {}, item.label), select);
    }
    box.append(grid);
  } else if (q.type === "number") {
    box.append(el("input", { type: "number", name: q.id, min: q.min ?? "", step: "any", inputmode: "decimal" }));
  } else {
    box.append(el("textarea", { name: q.id, maxlength: "2000" }));
  }
  const value = prefill[q.id];
  if (value != null && value !== "") setValue(box, q, String(value));
  return box;
}

function setValue(box, q, value) {
  if (q.type === "choice" || q.type === "scale") {
    const input = box.querySelector(`input[value="${CSS.escape(value)}"]`);
    if (input) input.checked = true;
  } else {
    const input = box.querySelector("input, textarea");
    if (input) input.value = value;
  }
}

function collect(questions, form) {
  const data = new FormData(form);
  const answers = {};
  for (const q of questions) {
    if (q.type === "rank") {
      answers[q.id] = Object.fromEntries(q.items.map((item) => [item.id, data.get(`${q.id}.${item.id}`) || ""]));
    } else {
      answers[q.id] = data.get(q.id) ?? "";
    }
  }
  return answers;
}

function showErrors(errors) {
  document.querySelectorAll("fieldset").forEach((box) => {
    box.classList.remove("invalid");
    box.querySelector(".error")?.remove();
  });
  let first = null;
  for (const [qid, message] of Object.entries(errors)) {
    const box = document.querySelector(`fieldset[data-q="${CSS.escape(qid)}"]`);
    if (!box) continue;
    box.classList.add("invalid");
    box.append(el("p", { class: "error" }, message));
    first = first || box;
  }
  first?.scrollIntoView({ behavior: "smooth", block: "center" });
}

// The researcher log starts with what the last trial recorded (time, bumps, how it ended).
function logPrefill(info) {
  const prefill = {};
  try { prefill.surface = localStorage.getItem("study.surface") || ""; } catch { /* private window */ }
  const last = info.last_trial;
  if (last && last.participant === info.session.participant) {
    prefill.time_s = last.seconds;
    prefill.wall_contacts = last.bumps;
    prefill.finished = last.reason === "exit" ? "Y" : "N";
  }
  return prefill;
}

async function main() {
  const info = await (await fetch("/api/survey")).json();
  const def = info.surveys[part];
  const fail = (text) => { $("title").textContent = "Can't open this survey"; $("problem").textContent = text; $("problem").hidden = false; };
  if (!def) return fail("Open it from the Session panel in the main page.");
  if (!info.session.participant) return fail("The researcher needs to start the session first (participant ID and order).");

  document.title = def.title;
  $("title").textContent = def.title;
  const plan = info.session.plan.find((r) => r.round === round);
  const bits = [`Participant ${info.session.participant}`];
  if (def.researcher) bits.push(`order ${info.session.order}`);
  if (plan) bits.push(round === "practice" ? "practice round" : `round ${round}`, `condition ${plan.letter}`);
  if (plan && def.researcher) bits[bits.length - 1] += ` (${plan.name})`;
  $("meta").textContent = bits.join(" · ");
  $("intro").textContent = def.intro || "";

  const questions = def.sections.flatMap((s) => s.questions);
  const prefill = part === "log" ? logPrefill(info) : {};
  for (const section of def.sections) {
    if (section.title) $("questions").append(el("h2", {}, section.title));
    if (section.questions.some((q) => q.labels)) {
      $("questions").append(el("p", { class: "key" },
        "Pick a number from 1 to 7: " + section.questions.find((q) => q.labels).labels.map((l, i) => `${i + 1} = ${l}`).join(" · ")));
    }
    for (const q of section.questions) $("questions").append(field(q, prefill));
  }
  $("form").hidden = false;

  $("form").onsubmit = async (event) => {
    event.preventDefault();
    $("submit").disabled = true;
    $("form-error").hidden = true;
    try {
      const answers = collect(questions, $("form"));
      if (part === "log") { try { localStorage.setItem("study.surface", answers.surface); } catch { /* ignore */ } }
      const resp = await fetch("/api/survey", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ part, round, answers }),
      });
      const result = await resp.json();
      if (result.ok) {
        $("form").hidden = true;
        $("thanks").hidden = false;
        if (def.researcher) $("thanks-text").textContent = "Saved. You can close this tab.";
        window.scrollTo(0, 0);
        return;
      }
      if (result.errors) {
        showErrors(result.errors);
        $("form-error").textContent = "Some answers are missing. They are marked in red.";
      } else {
        $("form-error").textContent = result.error || "Couldn't save. Ask the researcher.";
      }
      $("form-error").hidden = false;
    } catch {
      $("form-error").textContent = "Couldn't reach the study app. Ask the researcher.";
      $("form-error").hidden = false;
    } finally {
      $("submit").disabled = false;
    }
  };
}

main();
