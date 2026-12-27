// YatraDesk's page: three views over the same API the curl commands used.
// No framework and no build step. The browser's fetch() and a few template strings are enough.

const $ = (id) => document.getElementById(id);
const rupees = (n) => "₹" + Number(n).toLocaleString("en-IN");
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));

async function api(method, path, body) {
  const response = await fetch(path, {
    method: method,
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json();
  return { status: response.status, data: data };
}

// a chat message: "me" is a plain bubble, "bot" gets the avatar and returns its body to fill
function say(thread, who, html) {
  const empty = thread.querySelector(".empty");
  if (empty) empty.remove();
  const message = document.createElement("div");
  message.className = "msg " + who;
  if (who === "me") {
    message.textContent = html;
  } else {
    message.innerHTML = `<div class="avatar">✈</div><div class="body">${html}</div>`;
  }
  thread.append(message);
  thread.scrollTop = thread.scrollHeight;
  return message.querySelector(".body");
}

const TYPING = `<div class="say typing"><span></span><span></span><span></span></div>`;

// ---------- tabs and health ----------

document.querySelectorAll(".tab").forEach((tab) => {
  tab.onclick = () => showView(tab.dataset.view);
});

function showView(name) {
  document.querySelectorAll(".tab").forEach((tab) => tab.classList.toggle("on", tab.dataset.view === name));
  document.querySelectorAll(".view").forEach((view) => view.classList.toggle("on", view.id === "view-" + name));
  location.hash = name;
}

async function checkHealth() {
  // /ready is true only when the desk can reach Postgres and Redis
  const ready = await fetch("/ready").then((r) => r.ok).catch(() => false);
  $("health").classList.toggle("ok", ready);
}

// Enter sends, Shift+Enter makes a new line (like every chat app)
document.querySelectorAll(".composer textarea").forEach((box) => {
  box.onkeydown = (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      box.form.requestSubmit();
    }
  };
});

// ---------- 1. booking ----------

const STEP_TEXT = {
  parse: "Read the request into a trip",
  search: "Searched the flights",
  pick: "Picked the cheapest allowed fare",
  human: "A human answered",
  pay: "Paid for the held seat",
  email: "Emailed the traveller",
  confirm: "Wrote the confirmation",
};

let booking = null;
let shownSteps = 0;
let botBody = null;

$("book-form").onsubmit = async (event) => {
  event.preventDefault();
  const text = $("book-text").value.trim();
  if (!text) return;
  $("book-text").value = "";
  $("steps").innerHTML = "";
  shownSteps = 0;
  say($("book-thread"), "me", text);
  botBody = say($("book-thread"), "bot", TYPING);
  const { data } = await api("POST", "/bookings", { request: text });
  booking = data;
  botBody.innerHTML = "";
  await showBooking();
};

async function showBooking() {
  // the graph has already run up to the pause: reveal its real steps one by one
  for (const step of booking.steps.slice(shownSteps)) {
    addStep(step);
    if (step.startsWith("search")) {
      const trip = booking.trip;
      botBody.insertAdjacentHTML("beforeend",
        `<div class="say">Found ${booking.options.length} flights from <b>${trip.origin}</b> to <b>${trip.dest}</b> on ${trip.date}.</div>
         <div class="flights" id="flights-${booking.id}"></div>`);
      showFlights(null);
    }
    if (step.startsWith("pick")) showFlights(booking.choice);
    await sleep(600);
  }
  shownSteps = booking.steps.length;
  if (booking.status === "waiting_for_approval") {
    addStep("waiting: for a human to approve", "wait");
    showApproval(booking.question);
  }
  if (booking.status === "done") showPass();
  $("book-thread").scrollTop = $("book-thread").scrollHeight;
}

function addStep(step, kind) {
  $("steps").querySelector(".wait")?.remove();
  const [name, ...rest] = step.split(": ");
  const detail = rest.join(": ") || STEP_TEXT[name] || "";
  const item = document.createElement("li");
  item.className = kind || (name === "human" ? "human" : "");
  item.innerHTML = `<b>${name}</b><span>${detail}</span>`;
  $("steps").append(item);
}

function showFlights(choice) {
  $("flights-" + booking.id).innerHTML = booking.options.map((flight) => {
    const picked = choice && choice.flight_id === flight.flight_id;
    const fares = Object.entries(flight.fares).map(([fareClass, fare]) => {
      const isPick = picked && choice.fare_class === fareClass;
      const css = isPick ? "picked" : fare.seats === 0 ? "none" : "";
      return `<div class="fare ${css}"><span>${fareClass}</span><span>${rupees(fare.price)}</span></div>`;
    }).join("");
    return `<div class="flight ${picked ? "picked" : ""}">
      <div class="airline"><span>${flight.airline} · ${flight.flight_id}</span><span class="tag">agent's pick</span></div>
      <div class="times">${flight.depart} <small>to</small> ${flight.arrive}</div>
      <div class="fares">${fares}</div></div>`;
  }).join("");
}

function showApproval(question) {
  botBody.insertAdjacentHTML("beforeend", `<div class="approval" id="approval">
    <div class="icon">✋</div>
    <div><div class="q">${question.question}</div>
    <div class="meta">${question.flight_id} · ${question.fare_class} · departs ${question.depart} · ${rupees(question.price)}
    · seat held <span class="mono">${question.hold_id}</span></div></div>
    <div class="actions"><button class="btn ghost" id="reject">Reject</button>
    <button class="btn" id="approve">Approve</button></div></div>`);
  $("approve").onclick = () => decide("approve");
  $("reject").onclick = () => decide("reject");
}

async function decide(action) {
  $("approval").querySelector(".actions").innerHTML = `<span class="approved">${action === "approve" ? "✓ Approved" : "Rejected"}</span>`;
  const { data } = await api("POST", `/bookings/${booking.id}/decision`, { action: action });
  booking = data;
  await showBooking();
}

function showPass() {
  const payment = booking.payment;
  if (!payment) {
    botBody.insertAdjacentHTML("beforeend", `<div class="say">${booking.reply || "Closed without paying."}</div>`);
    return;
  }
  const trip = booking.trip;
  const choice = booking.choice;
  botBody.insertAdjacentHTML("beforeend", `<div class="pass">
    <div class="main">
      <span class="muted">${trip.traveller_id} · ${choice.flight_id} · ${choice.fare_class}</span>
      <div class="route"><div class="code">${trip.origin}</div><div class="plane"></div><div class="code">${trip.dest}</div></div>
      <div class="rows"><div><span>Date</span><b>${trip.date}</b></div><div><span>Departs</span><b>${choice.depart}</b></div>
      <div><span>Payment</span><b class="mono">${payment.payment_id}</b></div></div>
    </div>
    <div class="stub"><span class="ok">BOOKED</span><div class="paid">Paid<b>${rupees(payment.amount)}</b></div></div>
  </div>
  <div class="email"><h5>Email sent to the traveller</h5>${booking.reply}</div>`);
}

// ---------- 2. policy desk ----------

$("ask-form").onsubmit = async (event) => {
  event.preventDefault();
  const text = $("ask-text").value.trim();
  if (!text) return;
  $("ask-text").value = "";
  say($("ask-thread"), "me", text);
  const body = say($("ask-thread"), "bot", TYPING);
  const started = performance.now();
  const { status, data } = await api("POST", "/desk/ask", { text: text, user: "U-0042" });
  const took = Math.round(performance.now() - started);
  if (status === 400) {
    body.innerHTML = `<div class="blocked"><div class="shield">!</div>
      <div><div class="big">Blocked by the input guard</div>
      <div class="muted">The model never saw this message. Rule <code>${data.blocked.join(", ")}</code> · HTTP 400 · $0 · ${took} ms</div></div></div>`;
    $("ask-thread").scrollTop = $("ask-thread").scrollHeight;
    return;
  }
  const chips = data.sources.map((id) => `<button class="chip" data-id="${id}">${id}</button>`).join("");
  body.innerHTML = `<div class="answer">${data.answer}</div>
    <div class="chips">${chips}</div>
    <div class="facts">
      <span class="fact ${data.cached ? "good" : ""}">${data.cached ? "<b>from cache</b>" : "fresh answer"}</span>
      <span class="fact">took <b>${took} ms</b></span>
      <span class="fact">model <b>${data.provider}</b></span>
      <span class="fact">prompt <b>${data.version}</b></span>
      <span class="fact">cost <b>$${data.cost.toFixed(5)}</b></span>
      <span class="fact">trace <b class="mono">${data.trace_id.slice(0, 10)}</b></span></div>`;
  body.querySelectorAll(".chip").forEach((chip) => (chip.onclick = () => openSource(chip)));
  $("ask-thread").scrollTop = $("ask-thread").scrollHeight;
};

async function openSource(chip) {
  document.querySelectorAll(".chip").forEach((other) => other.classList.toggle("on", other === chip));
  // the id has a "#" in it, so it must be encoded, or the browser treats the rest as a page anchor
  const { data } = await api("GET", "/desk/source/" + encodeURIComponent(chip.dataset.id));
  $("source").outerHTML = `<div id="source" class="source"><h4>${data.heading}</h4>
    <div class="doc">${data.title}</div><div class="text">${data.text}</div></div>`;
}

// ---------- 3. live dashboard ----------

const history = [];      // requests per second, one point per poll
let last = null;

async function pollMetrics() {
  if (!$("view-live").classList.contains("on")) return;
  const { data } = await api("GET", "/desk/metrics");
  if (last && data.uptime < last.uptime) {
    // the desk restarted: its counters started again from zero, so the chart does too
    history.length = 0;
    last = null;
  }
  if (last) {
    const seconds = (data.uptime - last.uptime) || 1;
    history.push(((data.layers.requests || 0) - (last.layers.requests || 0)) / seconds);
    if (history.length > 80) history.shift();
  }
  last = data;
  showTiles(data);
  drawChart();
  showCanary(data.canary);
}

function showTiles(data) {
  const layers = data.layers;
  const p95 = data.latency_ms.answered_p95;
  const tiles = [
    ["requests", layers.requests || 0],
    ["answered", layers.answered || 0],
    ["from cache", layers.cache_hits || 0],
    ["attacks blocked", layers.blocked_by_guard || 0, "red"],
    ["shed with 429", layers.shed_429 || 0],
    ["p95 answer", p95 === null ? "–" : Math.round(p95) + " ms"],
  ];
  $("tiles").innerHTML = tiles.map(([label, value, css]) =>
    `<div class="tile ${css || ""}"><div class="n">${value.toLocaleString("en-IN")}</div><div class="l">${label}</div></div>`
  ).join("");
}

function drawChart() {
  const canvas = $("rps");
  const pen = canvas.getContext("2d");
  const width = canvas.width;
  const height = canvas.height;
  pen.clearRect(0, 0, width, height);
  const top = Math.max(120, ...history);
  const points = history.map((value, i) => [(i / 79) * width, height - 16 - (value / top) * (height - 60)]);
  if (points.length < 2) return;
  const fill = pen.createLinearGradient(0, 0, 0, height);
  fill.addColorStop(0, "rgba(229, 83, 45, .28)");
  fill.addColorStop(1, "rgba(229, 83, 45, 0)");
  pen.beginPath();
  points.forEach(([x, y], i) => (i === 0 ? pen.moveTo(x, y) : pen.lineTo(x, y)));
  pen.lineTo(points.at(-1)[0], height);
  pen.lineTo(0, height);
  pen.fillStyle = fill;
  pen.fill();
  pen.beginPath();
  points.forEach(([x, y], i) => (i === 0 ? pen.moveTo(x, y) : pen.lineTo(x, y)));
  pen.strokeStyle = "#e5532d";
  pen.lineWidth = 6;
  pen.stroke();
  pen.fillStyle = "#17151a";
  pen.font = "700 44px Geist";
  pen.fillText(Math.round(history.at(-1)) + " / s", width - 200, 52);
}

function showCanary(canary) {
  const flag = canary.flag || {};
  const card = (version, role) => {
    const counts = canary.counts[version] || { requests: 0, bad: 0 };
    const share = counts.requests ? (100 * counts.bad) / counts.requests : 0;
    return `<div class="panel version"><h3>${role} · prompt ${version}</h3>
      <div class="big">${counts.bad} bad <span class="muted">of ${counts.requests}</span></div>
      <div class="bar"><i style="width:${Math.min(100, share * 3)}%"></i></div>
      <div class="muted">${share.toFixed(1)}% made-up numbers or broken JSON</div></div>`;
  };
  const event = canary.events.at(-1);
  let status = `<div class="event">${flag.state === "canary" ? "Canary on " + flag.percent + "% of travellers" : "No canary running"}</div>`;
  if (event) {
    status = `<div class="event ${event.action}">${event.action === "rolled_back" ? "ROLLED BACK" : "PROMOTED"} at request ${event.at_request}</div>
      <p class="muted">${event.reason || ""}</p>`;
  }
  $("canary").innerHTML = (flag.stable ? card(flag.stable, "stable") : "") +
    (flag.canary ? card(flag.canary, "canary") : "") + `<div class="panel"><h3>Release</h3>${status}</div>`;
}

// ---------- start ----------

checkHealth();
setInterval(checkHealth, 5000);
setInterval(pollMetrics, 500);
showView(location.hash.slice(1) || "book");
