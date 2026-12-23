/*
 * Helm sidebar panel.
 *
 * Plain JavaScript, no build step, served by the integration (panel.py).
 * - live state, prices, decisions: websocket `helm/subscribe` (Controller.insights());
 * - 24 h curves: Home Assistant's own statistics and history.
 * French when Home Assistant is in French, English otherwise.
 */

const HOUR = 3600000;
const CHART_REFRESH = 5 * 60000;
const STALE_AFTER = 5 * 60000; // Helm decides every minute

// ------------------------------------------------------------------- texts

const TEXT = {
  en: {
    locale: "en-GB",
    loading: "Loading…",
    unreachable: (e) => `Helm is not responding (${e}). Trying again in a few seconds.`,
    waiting: "Helm has not made a decision yet.",
    driving: "Helm controls the battery and the water heater.",
    advising: "Helm only gives advice: it controls nothing.",
    updated: (t) => `Last calculation at ${t}`,
    stale: (t) => `No new calculation since ${t}.`,
    failed: (e) => `The last calculation failed: ${e}. Helm keeps its previous decision.`,
    today: "Today", tomorrow: "Tomorrow", inTwoDays: "In two days",
    colors: { blue: "blue", white: "white", red: "red" },
    unknown: "not published",
    battery: "Battery", boiler: "Water heater", solar: "Solar", grid: "Grid", radiators: "Radiators",
    house: "Rest of the house", now: "now",
    modes: { quick_charge: "Charging from the grid", smart_matching: "Following the meter", smart_charge_only: "Charge only" },
    on: "On", off: "Off", unchanged: "Unchanged", notConfigured: "Not configured",
    rules: {
      R1: "Cheap night charge before an expensive peak", R2: "Discharge during an expensive peak",
      R3: "Hold the charge at night", R4: "Daily solar cycle", R5: "Keep the sun for an expensive day",
      R9: "Wait for the latest good time to charge", R10: "Shave a consumption peak",
      R10_low_demand: "Consumption too low to discharge", boiler_solar: "Water heater running on solar",
      power_limit_shift: "Charge paused by the power limit",
    },
    ruleShort: { R10_low_demand: "R10", boiler_solar: "Solar tank", power_limit_shift: "Limit" },
    rule: "Rule",
    range: (a, b) => `Allowed range ${a}–${b} %`,
    chargeAt: (t) => `Grid charge planned at ${t}`,
    mismatch: (m) => `The battery is currently in another mode: ${m}`,
    relay: (on) => `Relay ${on ? "on" : "off"}`, tankFull: "tank full", hotWater: (l) => `${l} L of hot water at 40 °C`,
    importing: "importing", exporting: "exporting", charging: "charging", discharging: "discharging", idle: "idle",
    power: "Power now",
    limitTitle: "Power limit", limitOf: (a, b) => `${a} used of ${b}`,
    budget: (w) => `Helm leaves ${w} for the radiators`,
    surplusTitle: "Solar surplus", noSurplus: "No solar surplus to share right now.",
    surplusOf: (w) => `${w} to share`,
    threshold: (w) => `The water heater needs at least ${w} left over to start`,
    prices: "Prices ahead", period: "Period", price: "Price", assumed: "assumed", peak: "peak", offpeak: "off-peak",
    last24: "Last 24 hours", charge: "Battery charge", boilerOn: "Water heater on",
    noCurves: "No measurements to show yet.", curvesError: "The curves could not be loaded.",
    chartPower: "Power, average over 5 minutes", chartSoc: "Battery charge",
    decisions: "Decisions", noDecisions: "No decision recorded yet.",
    commands: "Commands sent", noCommands: "No command recorded yet.",
    advice: "advice",
    control: "Control", advisoryOn: "Advisory mode is on", advisoryOff: "Helm is in control",
    toAdvisory: "Switch to advisory mode", toDriving: "Give control to Helm",
    confirmAdvisory: "Helm will stop controlling the battery and the water heater. They stay in their current state.",
    confirmDriving: "Helm will start controlling the battery and the water heater immediately.",
    confirm: "Confirm", cancel: "Cancel", settings: "Prices and settings",
    toggleFailed: (e) => `The change failed: ${e}`,
    alerts: {
      charge_not_started: "The night charge of the battery did not start. Check the battery.",
      price_grid_stale: "The Tempo prices are more than six months old. Check them in the settings.",
      tempo_color_unknown: "Tomorrow's Tempo colour is unknown: Helm assumes a red day.",
      input_missing: "The grid power reading is missing: Helm decides without the meter.",
    },
  },
  fr: {
    locale: "fr-FR",
    loading: "Chargement…",
    unreachable: (e) => `Helm ne répond pas (${e}). Nouvel essai dans quelques secondes.`,
    waiting: "Helm n’a pas encore pris de décision.",
    driving: "Helm pilote la batterie et le ballon.",
    advising: "Helm conseille seulement : il ne pilote rien.",
    updated: (t) => `Dernier calcul à ${t}`,
    stale: (t) => `Pas de nouveau calcul depuis ${t}.`,
    failed: (e) => `Le dernier calcul a échoué : ${e}. Helm garde sa décision précédente.`,
    today: "Aujourd’hui", tomorrow: "Demain", inTwoDays: "Après-demain",
    colors: { blue: "bleu", white: "blanc", red: "rouge" },
    unknown: "non publié",
    battery: "Batterie", boiler: "Ballon", solar: "Solaire", grid: "Réseau", radiators: "Radiateurs",
    house: "Reste de la maison", now: "maintenant",
    modes: { quick_charge: "Charge réseau", smart_matching: "Suivi du compteur", smart_charge_only: "Charge seule" },
    on: "Allumé", off: "Éteint", unchanged: "Inchangé", notConfigured: "Non configuré",
    rules: {
      R1: "Charge de nuit avant une heure pleine chère", R2: "Décharge en heure pleine chère",
      R3: "Garder la charge la nuit", R4: "Cycle solaire quotidien", R5: "Garder le solaire pour un jour cher",
      R9: "Attendre l’heure de charge tardive", R10: "Écrêtage d’une pointe",
      R10_low_demand: "Consommation trop faible pour décharger", boiler_solar: "Ballon en marche sur le solaire",
      power_limit_shift: "Charge suspendue par la limite de puissance",
    },
    ruleShort: { R10_low_demand: "R10", boiler_solar: "Ballon solaire", power_limit_shift: "Limite" },
    rule: "Règle",
    range: (a, b) => `Plage autorisée ${a}–${b} %`,
    chargeAt: (t) => `Charge réseau prévue à ${t}`,
    mismatch: (m) => `La batterie est actuellement dans un autre mode : ${m}`,
    relay: (on) => `Relais ${on ? "allumé" : "éteint"}`, tankFull: "ballon plein", hotWater: (l) => `${l} L d’eau chaude à 40 °C`,
    importing: "import", exporting: "export", charging: "charge", discharging: "décharge", idle: "au repos",
    power: "Puissances actuelles",
    limitTitle: "Limite de puissance", limitOf: (a, b) => `${a} utilisés sur ${b}`,
    budget: (w) => `Helm laisse ${w} aux radiateurs`,
    surplusTitle: "Surplus solaire", noSurplus: "Pas de surplus solaire à partager pour l’instant.",
    surplusOf: (w) => `${w} à partager`,
    threshold: (w) => `Le ballon démarre s’il lui reste au moins ${w}`,
    prices: "Prix à venir", period: "Période", price: "Prix", assumed: "supposé", peak: "heures pleines", offpeak: "heures creuses",
    last24: "Dernières 24 heures", charge: "Charge de la batterie", boilerOn: "Ballon allumé",
    noCurves: "Pas encore de mesure à afficher.", curvesError: "Les courbes n’ont pas pu être chargées.",
    chartPower: "Puissance, moyenne sur 5 minutes", chartSoc: "Charge de la batterie",
    decisions: "Décisions", noDecisions: "Aucune décision enregistrée.",
    commands: "Commandes envoyées", noCommands: "Aucune commande enregistrée.",
    advice: "conseil",
    control: "Pilotage", advisoryOn: "Mode conseil actif", advisoryOff: "Helm pilote",
    toAdvisory: "Passer en mode conseil", toDriving: "Donner la main à Helm",
    confirmAdvisory: "Helm cessera de piloter la batterie et le ballon. Ils resteront dans leur état actuel.",
    confirmDriving: "Helm pilotera immédiatement la batterie et le ballon.",
    confirm: "Confirmer", cancel: "Annuler", settings: "Prix et réglages",
    toggleFailed: (e) => `Le changement a échoué : ${e}`,
    alerts: {
      charge_not_started: "La charge de nuit de la batterie n’a pas démarré. Vérifier la batterie.",
      price_grid_stale: "Les prix Tempo ont plus de six mois. Les vérifier dans les réglages.",
      tempo_color_unknown: "Couleur Tempo de demain inconnue : Helm suppose un jour rouge.",
      input_missing: "Puissance réseau indisponible : Helm décide sans le compteur.",
    },
  },
};

/** The engine writes its reasons in English. A reason missing here is shown as is. */
const NUM = "([\\d.]+)";
const PEAK_EN = `peak at ${NUM} €/kWh( \\(colour not published, assumed\\))?`;
const peakFr = (price, guess) =>
  `une heure pleine à ${price.replace(".", ",")} €/kWh${guess ? " (couleur non publiée, supposée)" : ""}`;
const REASONS_FR = [
  ["night: keep the charge for the peak", () => "nuit : garder la charge pour les heures pleines"],
  [`charged for ${PEAK_EN}`, (p, g) => `chargée pour ${peakFr(p, g)}`],
  [`grid charge to ${NUM} % for ${PEAK_EN}`, (s, p, g) => `charge réseau jusqu’à ${s} % pour ${peakFr(p, g)}`],
  [`grid charge planned at (\\d\\d:\\d\\d) for ${PEAK_EN}`, (t, p, g) => `charge réseau prévue à ${t} pour ${peakFr(p, g)}`],
  [`expensive peak \\(${NUM} €/kWh\\): discharge`, (p) => `heure pleine chère (${p.replace(".", ",")} €/kWh) : décharge`],
  ["expensive peak tomorrow: keep the sun for it", () => "heures pleines chères demain : garder le solaire pour elles"],
  ["water heater on solar: do not empty the battery into it", () => "ballon sur le solaire : ne pas y vider la batterie"],
  [`house draws (-?[\\d.]+) W on average: too little to discharge efficiently`, (w) => `la maison tire ${w} W en moyenne : trop peu pour décharger efficacement`],
  ["peak hours: give back the stored sun", () => "heures pleines : rendre le solaire stocké"],
  [`grid charge paused: ${NUM} W already used of ${NUM} W`, (a, b) => `charge réseau suspendue : ${a} W déjà utilisés sur ${b} W`],
  [`house above ${NUM} W: discharge to shave the peak`, (w) => `maison au-dessus de ${w} W : décharge pour écrêter la pointe`],
  ["not configured", () => "non configuré"],
  ["night heating \\(off-peak\\)", () => "chauffe de nuit (heures creuses)"],
  ["off-peak, outside the night heating window", () => "heures creuses, hors de la plage de chauffe de nuit"],
  ["expensive peak: no solar run", () => "heure pleine chère : pas de chauffe solaire"],
  ["tank full \\(thermostat cut\\)", () => "ballon plein (thermostat coupé)"],
  [`importing ${NUM} W: surplus gone`, (w) => `import de ${w} W : plus de surplus`],
  ["importing, waiting before cut", () => "import en cours, attente avant coupure"],
  ["solar surplus", () => "surplus solaire"],
  ["tank full until tonight", () => "ballon plein jusqu’à ce soir"],
  ["rest after switch-off \\(relay wear\\)", () => "repos après l’arrêt (usure du relais)"],
  [`surplus ${NUM} W below ${NUM} W`, (a, b) => `surplus de ${a} W, sous le seuil de ${b} W`],
  ["surplus, waiting for it to last", () => "surplus présent, attente qu’il dure"],
  ["sky not steady", () => "ciel instable"],
  [`solar surplus ${NUM} W ≥ ${NUM} W`, (a, b) => `surplus solaire de ${a} W, au-dessus du seuil de ${b} W`],
].map(([re, fn]) => [new RegExp(`^${re}$`), fn]);

export function reasonText(reason, lang) {
  const text = String(reason ?? "");
  if (lang === "fr") {
    for (const [re, fn] of REASONS_FR) {
      const m = text.match(re);
      if (m) return fn(...m.slice(1));
    }
  }
  return text;
}

// ----------------------------------------------------------------- helpers

const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
const isNum = (v) => typeof v === "number" && Number.isFinite(v);
const capital = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

/** Texts and number formats of one language, in the time zone of the server. */
function formats(lang, timeZone) {
  const t = TEXT[lang];
  const time = new Intl.DateTimeFormat(t.locale, { hour: "2-digit", minute: "2-digit", timeZone });
  const day = new Intl.DateTimeFormat(t.locale, { day: "numeric", month: "short", timeZone });
  const weekday = new Intl.DateTimeFormat(t.locale, { weekday: "short", timeZone });
  return {
    lang,
    t,
    time: (d) => time.format(new Date(d)),
    day: (d) => day.format(new Date(d)),
    weekday: (d) => weekday.format(new Date(d)),
    hour: (d) => Number(new Intl.DateTimeFormat("en-GB", { hour: "2-digit", hourCycle: "h23", timeZone }).format(new Date(d))),
    watts: (w) => (isNum(w) ? `${Math.round(w).toLocaleString(t.locale)} W` : "—"),
    price: (p) => `${p.toLocaleString(t.locale, { minimumFractionDigits: 4 })} €/kWh`,
    pct: (v) => (isNum(v) ? `${Math.round(v)} %` : "—"),
    reason: (r) => reasonText(r, lang),
  };
}

// ---------------------------------------------------------------- sections

function header(d, f, now) {
  const { t } = f;
  // One Tempo day = its peak slot then its off-peak slot (06:00 to 06:00).
  const today = d.tariff[0];
  const tomorrow = d.tariff.find((s) => s.peak && new Date(s.start) > now);
  const chip = (label, slot) =>
    slot
      ? `<span class="chip"><i class="dot tempo-${esc(slot.color)}"></i>${label} : ${slot.certain ? t.colors[slot.color] : `${t.unknown} (${t.colors[slot.color]} ${t.assumed})`}</span>`
      : "";
  const old = d.decided_at && now - new Date(d.decided_at) > STALE_AFTER;
  const notes = [];
  if (d.error) notes.push(["red", t.failed(d.error)]);
  else if (old) notes.push(["red", t.stale(f.time(d.decided_at))]);
  for (const a of d.decision?.alerts || []) notes.push(["wait", t.alerts[a] || a]);
  const colon = f.lang === "fr" ? " : " : ": ";
  return `
    <div class="head">
      <div>
        <h1>${d.advisory ? t.advising : t.driving}</h1>
        <p class="muted">${d.decided_at ? esc(t.updated(f.time(d.decided_at))) : ""}</p>
      </div>
      <div class="chips">
        ${chip(t.today, today)}${chip(t.tomorrow, tomorrow)}
        ${d.red_in_two_days ? `<span class="chip"><i class="dot tempo-red"></i>${t.inTwoDays} : ${t.colors.red}</span>` : ""}
      </div>
    </div>
    ${notes.map(([tone, text]) => `<p class="note ${tone}" role="alert">⚠ ${esc(text)}</p>`).join("")}`
    .replaceAll(" : ", colon);
}

function decisionCards(d, f) {
  const { t } = f;
  const x = d.decision;
  if (!x) return `<p class="card muted">${t.waiting}</p>`;
  const b = x.battery;
  const w = x.boiler;
  const boilerState = !w.configured ? t.notConfigured : w.on === null ? t.unchanged : w.on ? t.on : t.off;
  const boilerFacts = [];
  if (w.configured) {
    boilerFacts.push(t.relay(w.relay_on) + (w.relay_on && w.heating === false ? `, ${t.tankFull}` : ""));
    if (isNum(w.hot_water)) boilerFacts.push(t.hotWater(Math.round(w.hot_water)));
  }
  return `
    <div class="card">
      <div class="card-head"><h2>${t.battery}</h2><span class="tag" title="${esc(t.rules[b.rule] || "")}">${t.rule} ${esc(t.ruleShort[b.rule] || b.rule)}</span></div>
      <strong class="big">${esc(t.modes[b.mode] || b.mode)}</strong>
      <p>${esc(capital(f.reason(b.reason)))}</p>
      <div>
        <div class="between small"><span>${t.charge}</span><strong>${f.pct(b.soc)}</strong></div>
        <div class="bar"><div class="fill battery" style="width:${clamp(b.soc, 0, 100)}%"></div>
          <i class="mark" style="left:${clamp(b.soc_min, 0, 100)}%"></i><i class="mark" style="left:${clamp(b.soc_max, 0, 100)}%"></i></div>
        <p class="muted small">${esc(t.range(b.soc_min, b.soc_max))}</p>
      </div>
      ${b.charge_start ? `<p class="note">${esc(t.chargeAt(f.time(b.charge_start)))}</p>` : ""}
      ${!d.advisory && b.current_mode !== b.mode ? `<p class="note wait">${esc(t.mismatch(t.modes[b.current_mode] || b.current_mode || "—"))}</p>` : ""}
    </div>
    <div class="card">
      <div class="card-head"><h2>${t.boiler}</h2></div>
      <strong class="big">${boilerState}</strong>
      ${w.configured ? `<p>${esc(capital(f.reason(w.reason)))}</p>` : ""}
      ${boilerFacts.length ? `<p class="muted small">${esc(boilerFacts.join(" · "))}</p>` : ""}
      ${isNum(x.allocation.boiler_threshold) && !w.on ? `<p class="muted small">${esc(t.threshold(f.watts(x.allocation.boiler_threshold)))}</p>` : ""}
    </div>`;
}

function powerTiles(d, f) {
  const x = d.decision;
  if (!x) return "";
  const { t } = f;
  const flow = (w, plus, minus) => (!isNum(w) ? "" : Math.abs(w) < 10 ? t.idle : w > 0 ? plus : minus);
  const tile = (name, key, watts, note) => `
    <div class="tile"><span class="muted small"><i class="dot ${key}"></i>${name}</span>
      <strong class="value">${f.watts(watts)}</strong><span class="muted small">${note || "&nbsp;"}</span></div>`;
  const abs = (w) => (isNum(w) ? Math.abs(w) : null);
  return `
    <h2>${t.power}</h2>
    <div class="tiles">
      ${tile(t.solar, "solar", x.solar)}
      ${tile(t.grid, "grid", abs(x.grid), flow(x.grid, t.importing, t.exporting))}
      ${tile(t.battery, "battery", abs(x.battery.power), flow(x.battery.power, t.charging, t.discharging))}
      ${tile(t.radiators, "radiators", x.radiators)}
      ${x.boiler.configured ? tile(t.boiler, "boiler", x.boiler.power) : ""}
    </div>`;
}

function sharing(d, f) {
  const x = d.decision;
  if (!x) return "";
  const { t } = f;
  const a = x.allocation;
  const used = [
    [t.house, "house", a.base_load],
    [t.boiler, "boiler", x.boiler.power],
    [t.battery, "battery", Math.max(0, x.battery.power)],
    [t.radiators, "radiators", x.radiators],
  ].filter(([, , w]) => w >= 1);
  const total = used.reduce((sum, [, , w]) => sum + w, 0);
  const scale = Math.max(a.power_limit, total) || 1;
  const surplus = [
    [t.radiators, "radiators", a.radiators_solar],
    [t.battery, "battery", a.battery],
    [t.boiler, "boiler", a.boiler],
  ];
  const stack = (parts, of) =>
    `<div class="stack">${parts.filter(([, , w]) => w >= 1).map(([name, key, w]) => `<i class="${key}" style="width:${(w / of) * 100}%" title="${esc(name)}, ${f.watts(w)}"></i>`).join("")}</div>`;
  const list = (parts) =>
    `<ul class="parts">${parts.map(([name, key, w]) => `<li><span><i class="dot ${key}"></i>${name}</span><strong>${f.watts(w)}</strong></li>`).join("")}</ul>`;
  return `
    <div class="card">
      <div class="card-head"><h2>${t.limitTitle}</h2><span class="${total > a.power_limit ? "red" : "muted"} small">${esc(t.limitOf(f.watts(total), f.watts(a.power_limit)))}</span></div>
      ${stack(used, scale)}${list(used)}
      <p class="muted small">${esc(t.budget(f.watts(a.radiators_budget)))}</p>
    </div>
    <div class="card">
      <div class="card-head"><h2>${t.surplusTitle}</h2>${a.surplus >= 1 ? `<span class="muted small">${esc(t.surplusOf(f.watts(a.surplus)))}</span>` : ""}</div>
      ${a.surplus >= 1 ? stack(surplus, a.surplus) + list(surplus) : `<p class="muted">${t.noSurplus}</p>`}
    </div>`;
}

function prices(d, f, now) {
  const { t } = f;
  return `
    <div class="card">
      <h2>${t.prices}</h2>
      <table>
        <thead><tr><th>${t.period}</th><th></th><th class="num">${t.price}</th></tr></thead>
        <tbody>${d.tariff.map((s) => {
          const current = new Date(s.start) <= now;
          return `<tr><td>${current ? `<strong>${capital(t.now)}</strong>` : `${f.weekday(s.start)} ${f.time(s.start)}`} → ${f.time(s.end)}</td>
            <td><i class="dot tempo-${esc(s.color)}"></i>${t.colors[s.color] || esc(s.color)}, ${s.peak ? t.peak : t.offpeak}${s.certain ? "" : ` <span class="muted">(${t.assumed})</span>`}</td>
            <td class="num">${f.price(s.price)}</td></tr>`;
        }).join("")}</tbody>
      </table>
    </div>`;
}

function control(d, f, ui, admin) {
  const { t } = f;
  return `
    <div class="card">
      <h2>${t.control}</h2>
      <p>${d.advisory ? t.advisoryOn : t.advisoryOff}</p>
      ${ui.confirming
        ? `<p class="note wait">${d.advisory ? t.confirmDriving : t.confirmAdvisory}</p>
           <div class="buttons"><button class="primary" data-act="confirm">${t.confirm}</button><button data-act="cancel">${t.cancel}</button></div>`
        : `<div class="buttons">
             ${d.advisory_switch ? `<button data-act="ask">${d.advisory ? t.toDriving : t.toAdvisory}</button>` : ""}
             ${admin ? `<button data-act="settings">${t.settings}</button>` : ""}
           </div>`}
      ${ui.error ? `<p class="note red" role="alert">${esc(t.toggleFailed(ui.error))}</p>` : ""}
    </div>`;
}

function decisionLog(d, f) {
  const { t } = f;
  const onOff = (on) => (on === true ? t.on : on === false ? t.off : t.unchanged);
  const when = (iso) => `<time datetime="${esc(iso)}"><strong>${f.time(iso)}</strong><span class="muted small">${f.day(iso)}</span></time>`;
  const rows = d.history.map((h) => `
    <li>${when(h.time)}
      <div><strong>${esc(t.modes[h.battery] || h.battery)}</strong> <span class="tag" title="${esc(t.rules[h.rule] || "")}">${esc(t.ruleShort[h.rule] || h.rule)}</span>${h.advisory ? ` <span class="tag">${t.advice}</span>` : ""}
        <p class="muted small">${esc(capital(f.reason(h.reason)))} · ${f.pct(h.soc)}</p>
        <p class="muted small">${t.boiler}${f.lang === "fr" ? " : " : ": "}${onOff(h.water_heater).toLowerCase()}, ${esc(f.reason(h.water_heater_reason))}</p></div></li>`);
  const target = (a) =>
    a.option !== undefined ? t.modes[a.option] || a.option
      : a.value !== undefined ? a.value
        : a.call.endsWith("turn_on") ? t.on : a.call.endsWith("turn_off") ? t.off : a.call;
  const actions = d.actions.map((a) => `<li>${when(a.time)}<div>${esc(a.name)} → <strong>${esc(target(a))}</strong></div></li>`);
  return `
    <div class="card"><h2>${t.decisions}</h2>${rows.length ? `<ul class="log">${rows.join("")}</ul>` : `<p class="muted">${t.noDecisions}</p>`}</div>
    <div class="card"><h2>${t.commands}</h2>${actions.length ? `<ul class="log">${actions.join("")}</ul>` : `<p class="muted">${t.noCommands}</p>`}</div>`;
}

// ------------------------------------------------------------------ charts

const X = 1000; // charts are stretched to their width: strokes do not scale

/** One path per run of 5-minute points; a gap over 15 minutes breaks the line. */
function runs(points) {
  const out = [];
  for (const p of points) {
    const last = out.at(-1);
    if (last && p.t - last.at(-1).t <= 15 * 60000) last.push(p);
    else out.push([p]);
  }
  return out.filter((r) => r.length > 1);
}

function niceStep(span) {
  return [250, 500, 1000, 2000, 5000, 10000].find((s) => span / s <= 6) || 20000;
}

function chart({ series, lo, hi, step, height, label, c, overlays = "" }) {
  const x = (t) => clamp(((t - c.t0) / (c.t1 - c.t0)) * X, 0, X);
  const y = (v) => height - 4 - ((v - lo) / (hi - lo)) * (height - 14);
  const ticks = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(v);
  const line = (r) => r.map((p, i) => `${i ? "L" : "M"}${x(p.t).toFixed(1)} ${y(p.v).toFixed(1)}`).join("");
  const area = (r) => `${line(r)}L${x(r.at(-1).t).toFixed(1)} ${y(0).toFixed(1)}L${x(r[0].t).toFixed(1)} ${y(0).toFixed(1)}Z`;
  return `
    <div class="plot" style="height:${height}px">
      <svg viewBox="0 0 ${X} ${height}" preserveAspectRatio="none" aria-hidden="true">
        ${ticks.map((v) => `<path class="${v === 0 ? "axis" : "gridline"}" d="M0 ${y(v).toFixed(1)}H${X}"/>`).join("")}
        ${overlays}
        ${series.map((s) => runs(s.points).map((r) => (s.area ? `<path class="area ${s.key}" d="${area(r)}"/>` : `<path class="line ${s.key}" d="${line(r)}"/>`)).join("")).join("")}
      </svg>
      ${ticks.map((v) => `<span class="ylab" style="top:${(y(v) - 8).toFixed(0)}px">${label(v)}</span>`).join("")}
    </div>`;
}

function timeAxis(c, f) {
  const out = [];
  for (let t = Math.ceil(c.t0 / HOUR) * HOUR; t < c.t1 - 1.2 * HOUR; t += HOUR) {
    const h = f.hour(t);
    if (h % 3 || t - c.t0 < 0.6 * HOUR) continue;
    out.push(`<span class="${h % 6 ? "odd" : ""}${c.t1 - t < 5 * HOUR ? " late" : ""}" style="left:${((t - c.t0) / (c.t1 - c.t0)) * 100}%">${f.time(t)}</span>`);
  }
  return `<div class="axis-row">${out.join("")}<span class="end">${f.t.now}</span></div>`;
}

function charts(c, f) {
  const { t } = f;
  if (!c) return `<div class="card"><h2>${t.last24}</h2><p class="muted">${t.loading}</p></div>`;
  if (c.error) return `<div class="card"><h2>${t.last24}</h2><p class="muted">${t.curvesError} ${esc(c.error)}</p></div>`;
  const s = c.series;
  const power = [
    { key: "solar", name: t.solar, points: s.solar, area: true },
    { key: "radiators", name: t.radiators, points: s.radiators },
    { key: "grid", name: t.grid, points: s.grid },
  ].filter((p) => p.points.length > 1);
  if (!power.length && s.soc.length < 2) {
    return `<div class="card"><h2>${t.last24}</h2><p class="muted">${t.noCurves}</p></div>`;
  }
  let html = "";
  if (power.length) {
    const values = power.flatMap((p) => p.points.map((q) => q.v));
    const step = niceStep(Math.max(...values, 1000) - Math.min(...values, 0));
    const lo = Math.floor(Math.min(...values, 0) / step) * step;
    const hi = Math.ceil(Math.max(...values, 1000) / step) * step;
    html += `
      <div class="card-head"><h3>${t.chartPower}</h3>
        <div class="legend">${power.map((p) => `<span><i class="key ${p.area ? "box" : ""} ${p.key}"></i>${p.name}</span>`).join("")}</div></div>
      ${chart({ series: power, lo, hi, step, height: 220, c, label: (v) => `${(v / 1000).toLocaleString(t.locale)} kW` })}
      ${timeAxis(c, f)}`;
  }
  if (s.soc.length > 1) {
    const x = (v) => ((v - c.t0) / (c.t1 - c.t0)) * X;
    const bands = c.boilerOn.map(([a, b]) => `<rect class="band" x="${x(a).toFixed(1)}" y="0" width="${Math.max(1, x(b) - x(a)).toFixed(1)}" height="130"/>`).join("");
    html += `
      <div class="card-head"><h3>${t.chartSoc}</h3>
        <div class="legend"><span><i class="key battery"></i>${t.charge}</span>${bands ? `<span><i class="key box boiler"></i>${t.boilerOn}</span>` : ""}</div></div>
      ${chart({ series: [{ key: "battery", points: s.soc }], lo: 0, hi: 100, step: 50, height: 130, c, overlays: bands, label: (v) => `${v} %` })}
      ${timeAxis(c, f)}`;
  }
  return `<div class="card charts"><h2>${t.last24}</h2>${html}</div>`;
}

/** Values under the pointer, for the tooltip shared by both charts. */
function valuesAt(c, f, time) {
  const { t } = f;
  const near = (points) => {
    let best = null;
    for (const p of points) if (!best || Math.abs(p.t - time) < Math.abs(best.t - time)) best = p;
    return best && Math.abs(best.t - time) <= 10 * 60000 ? best.v : null;
  };
  const rows = [
    ["solar", t.solar, f.watts], ["radiators", t.radiators, f.watts],
    ["grid", t.grid, f.watts], ["soc", t.charge, f.pct],
  ].map(([key, name, fmt]) => [key === "soc" ? "battery" : key, name, near(c.series[key]), fmt])
    .filter(([, , v]) => v !== null);
  if (c.boilerOn.some(([a, b]) => time >= a && time <= b)) rows.push(["boiler", t.boilerOn, 1, () => ""]);
  return `<strong>${f.time(time)}</strong>${rows.map(([key, name, v, fmt]) => `<span><i class="dot ${key}"></i>${name} <b>${fmt(v)}</b></span>`).join("")}`;
}

async function loadCurves(hass, entities) {
  const t1 = Date.now();
  const t0 = t1 - 24 * HOUR;
  const start = new Date(t0).toISOString();
  const keys = ["solar", "grid", "radiators", "soc"];
  const ids = [...new Set(keys.map((k) => entities[k]).filter(Boolean))];
  const [stats, relay] = await Promise.all([
    hass.callWS({
      type: "recorder/statistics_during_period", start_time: start, statistic_ids: ids,
      period: "5minute", types: ["mean"], units: { power: "W" },
    }),
    entities.boiler
      ? hass.callWS({
          type: "history/history_during_period", start_time: start, entity_ids: [entities.boiler],
          minimal_response: true, no_attributes: true, significant_changes_only: false,
        })
      : {},
  ]);
  const series = {};
  for (const k of keys) {
    series[k] = (stats[entities[k]] || [])
      .filter((r) => isNum(r.mean))
      .map((r) => ({ t: (r.start + r.end) / 2, v: r.mean }));
  }
  const boilerOn = [];
  const states = relay[entities.boiler] || [];
  states.forEach((s, i) => {
    if (s.s !== "on") return;
    const at = (x) => (x.lc ?? x.lu) * 1000;
    boilerOn.push([Math.max(t0, at(s)), i + 1 < states.length ? at(states[i + 1]) : t1]);
  });
  return { t0, t1, series, boilerOn };
}

// ------------------------------------------------------------------- style

const STYLE = `
  :host {
    --h-text: var(--primary-text-color, #191919); --h-muted: var(--secondary-text-color, #666);
    --h-line: var(--divider-color, #e4e6ea); --h-card: var(--ha-card-background, var(--card-background-color, #fff));
    --h-soft: rgba(127, 127, 127, 0.1);
    --grid: #2f6fd6; --radiators: #e8692a; --battery: #1f9d78; --solar: #d9a300; --boiler: #6a4ce2; --house: #8b919c;
    --red-text: #b3261e; --wait: #c98a00;
    display: block; min-height: 100vh; background: var(--primary-background-color, #fafafa); color: var(--h-text);
    font-family: var(--ha-font-family-body, Roboto, system-ui, sans-serif); font-size: 14px; line-height: 1.45;
  }
  :host([dark]) { --grid: #3987e5; --radiators: #d95926; --battery: #199e70; --solar: #c98500; --boiler: #9887ef; --red-text: #ff8a80; }
  .toolbar { position: sticky; top: 0; z-index: 3; height: var(--header-height, 56px); display: flex; align-items: center; gap: 8px; padding: 0 12px; box-sizing: border-box; background: var(--app-header-background-color, var(--primary-color)); color: var(--app-header-text-color, #fff); border-bottom: var(--app-header-border-bottom, none); font-size: 20px; }
  .wrap { max-width: 1240px; margin: 0 auto; padding: 20px 16px 40px; box-sizing: border-box; display: flex; flex-direction: column; gap: 16px; }
  section { display: flex; flex-wrap: wrap; gap: 16px; align-items: stretch; }
  section:empty { display: none; }
  section.block { display: block; }
  h1, h2, h3, p, ul { margin: 0; padding: 0; }
  h1 { font-size: 20px; font-weight: 500; } h2 { font-size: 18px; font-weight: 500; } h3 { font-size: 14px; font-weight: 500; }
  strong, b { font-weight: 500; }
  .muted { color: var(--h-muted); } .small { font-size: 12px; } .red { color: var(--red-text); }
  .between, .card-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 4px 12px; }
  .head { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 12px; }
  .chips { display: flex; flex-wrap: wrap; gap: 8px; }
  .chip { display: inline-flex; align-items: center; padding: 5px 12px; border-radius: 999px; background: var(--h-card); border: 1px solid var(--h-line); font-size: 13px; }
  .dot { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 7px; flex: none; }
  .dot[class*="tempo-"] { box-shadow: 0 0 0 1px #9aa0aa; }
  .tempo-blue { background: #2f6fd6; } .tempo-white { background: #fff; } .tempo-red { background: #d63a2f; }
  .grid { background: var(--grid); } .radiators { background: var(--radiators); } .battery { background: var(--battery); }
  .solar { background: var(--solar); } .boiler { background: var(--boiler); } .house { background: var(--house); }
  .card { flex: 1 1 340px; min-width: 0; box-sizing: border-box; padding: 18px 20px; display: flex; flex-direction: column; gap: 12px; background: var(--h-card); border: 1px solid var(--h-line); border-radius: 14px; }
  .big { font-size: 26px; line-height: 1.15; } .value { font-size: 22px; }
  .tag { font-size: 12px; padding: 1px 8px; border-radius: 999px; background: var(--h-soft); color: var(--h-muted); white-space: nowrap; }
  .note { padding: 9px 12px; border-radius: 10px; background: var(--h-soft); }
  .note.wait { background: color-mix(in srgb, var(--wait) 18%, transparent); }
  .note.red { background: color-mix(in srgb, #d63a2f 14%, transparent); color: var(--h-text); }
  .head + .note { margin-top: 12px; } .note + .note { margin-top: 8px; }
  .bar { position: relative; height: 8px; margin: 6px 0; border-radius: 4px; background: var(--h-soft); }
  .fill { height: 100%; border-radius: 4px; }
  .mark { position: absolute; top: -3px; width: 2px; height: 14px; background: var(--h-muted); }
  .tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin-top: 10px; }
  .tile { display: flex; flex-direction: column; gap: 2px; padding: 12px 16px; background: var(--h-card); border: 1px solid var(--h-line); border-radius: 14px; }
  .stack { display: flex; gap: 2px; height: 14px; border-radius: 4px; overflow: hidden; background: var(--h-soft); }
  .parts { list-style: none; } .parts li { display: flex; justify-content: space-between; padding: 3px 0; }
  table { width: 100%; border-collapse: collapse; } th, td { padding: 7px 6px 7px 0; text-align: left; border-bottom: 1px solid var(--h-line); }
  tr:last-child td { border-bottom: 0; } th { font-size: 12px; font-weight: 500; color: var(--h-muted); }
  .num { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
  .buttons { display: flex; flex-wrap: wrap; gap: 8px; }
  button { font: inherit; font-weight: 500; min-height: 40px; padding: 8px 16px; border-radius: 10px; border: 1px solid var(--h-line); background: transparent; color: var(--h-text); cursor: pointer; }
  button:hover { background: var(--h-soft); } button:focus-visible { outline: 2px solid var(--primary-color, #03a9f4); outline-offset: 2px; }
  button.primary { background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); border-color: transparent; }
  .log { list-style: none; max-height: 480px; overflow-y: auto; }
  .log li { display: flex; gap: 14px; padding: 9px 0; border-bottom: 1px solid var(--h-line); } .log li:last-child { border-bottom: 0; }
  .log time { width: 56px; flex: none; display: flex; flex-direction: column; }
  .legend { display: flex; flex-wrap: wrap; gap: 4px 16px; font-size: 12px; color: var(--h-muted); }
  .legend span { display: inline-flex; align-items: center; gap: 6px; } .key { width: 16px; height: 3px; border-radius: 2px; } .key.box { width: 12px; height: 10px; opacity: 0.4; }
  .charts { position: relative; }
  .plot, .axis-row { margin-left: 46px; }
  .plot { position: relative; touch-action: pan-y; } .plot svg { position: absolute; inset: 0; width: 100%; height: 100%; }
  svg path { background: none; vector-effect: non-scaling-stroke; }
  .gridline { fill: none; stroke: var(--h-line); } .axis { fill: none; stroke: var(--h-muted); }
  .line { fill: none; stroke-width: 2; stroke-linejoin: round; }
  .line.grid { stroke: var(--grid); } .line.radiators { stroke: var(--radiators); } .line.battery { stroke: var(--battery); }
  .area.solar { fill: var(--solar); fill-opacity: 0.4; } .band { fill: var(--boiler); fill-opacity: 0.22; }
  .ylab { position: absolute; left: -46px; font-size: 11px; color: var(--h-muted); pointer-events: none; }
  .axis-row { position: relative; height: 16px; margin-top: -6px; font-size: 11px; color: var(--h-muted); }
  .axis-row span { position: absolute; transform: translateX(-50%); } .axis-row .end { right: 0; transform: none; }
  .cursor { position: absolute; top: 0; bottom: 0; width: 1px; background: var(--h-muted); pointer-events: none; }
  .tip { position: absolute; z-index: 2; pointer-events: none; display: flex; flex-direction: column; gap: 2px; padding: 8px 12px; font-size: 12px; white-space: nowrap; background: var(--h-card); border: 1px solid var(--h-line); border-radius: 10px; box-shadow: 0 2px 10px rgba(0, 0, 0, 0.2); }
  .message { padding: 48px 16px; text-align: center; color: var(--h-muted); }
  [hidden] { display: none !important; }
  @media (max-width: 600px) { .wrap { padding: 12px 8px 32px; } .card { padding: 14px; flex-basis: 100%; } .axis-row .odd, .axis-row .late { display: none; } .tiles { grid-template-columns: repeat(2, 1fr); } }
`;

// ------------------------------------------------------------------- panel

const SECTIONS = ["head", "decision", "power", "sharing", "charts", "side", "log"];

class HelmPanel extends (globalThis.HTMLElement ?? class {}) {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `<style>${STYLE}</style>
      <div class="toolbar"><span class="menu"></span>Helm</div>
      <p class="message"></p>
      <div class="wrap" hidden>${SECTIONS.map((id) => `<section id="${id}" class="${["head", "power"].includes(id) ? "block" : ""}"></section>`).join("")}</div>`;
    this._menu = document.createElement("ha-menu-button");
    this.shadowRoot.querySelector(".menu").appendChild(this._menu);
    this._html = {};
    this._ui = { confirming: false, error: null };
    this.shadowRoot.addEventListener("click", (e) => this._click(e));
    this.shadowRoot.addEventListener("pointermove", (e) => this._hover(e));
    this.shadowRoot.addEventListener("pointerdown", (e) => this._hover(e));
    this.shadowRoot.addEventListener("pointerleave", () => this._hideTip(), true);
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    this._menu.hass = hass;
    this.toggleAttribute("dark", !!hass.themes?.darkMode);
    const lang = String(hass.locale?.language || hass.language || "en").startsWith("fr") ? "fr" : "en";
    if (!this._f || this._f.lang !== lang) {
      this._f = formats(lang, hass.config?.time_zone);
      if (!first) this._render();
    }
    if (first && this.isConnected) this._start();
  }

  set narrow(narrow) {
    this._menu.narrow = narrow;
  }

  set panel(_panel) {}

  set route(_route) {}

  connectedCallback() {
    if (this._hass) this._start();
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    clearInterval(this._curvesTimer);
    clearTimeout(this._retry);
    this._timer = null;
    const unsub = this._unsub;
    this._unsub = null;
    if (unsub) Promise.resolve(unsub()).catch(() => {});
  }

  _start() {
    if (this._timer) return;
    this._timer = setInterval(() => this._render(), 60000);
    this._curvesTimer = setInterval(() => this._loadCurves(), CHART_REFRESH);
    this._render();
    this._subscribe();
    if (this._data) this._loadCurves();
  }

  async _subscribe() {
    if (this._unsub || this._subscribing) return;
    this._subscribing = true;
    try {
      const unsub = await this._hass.connection.subscribeMessage((d) => this._receive(d), { type: "helm/subscribe" });
      // Left the page meanwhile: nothing would ever close the subscription.
      if (this._timer) this._unsub = unsub;
      else Promise.resolve(unsub()).catch(() => {});
    } catch (err) {
      this._error = err?.message || String(err);
      this._render();
      clearTimeout(this._retry);
      this._retry = setTimeout(() => this._timer && this._subscribe(), 10000);
    } finally {
      this._subscribing = false;
    }
  }

  _receive(data) {
    const entities = JSON.stringify(data.entities);
    this._data = data;
    this._received = Date.now();
    this._error = null;
    this._render();
    if (entities !== this._entities) {
      this._entities = entities;
      this._loadCurves();
    }
  }

  async _loadCurves() {
    if (!this._data) return;
    try {
      this._curves = await loadCurves(this._hass, this._data.entities);
    } catch (err) {
      // Keep the previous curves over a passing failure.
      if (!this._curves?.series) this._curves = { error: err?.message || String(err) };
    }
    this._render();
  }

  _set(id, html) {
    if (this._html[id] === html) return;
    this._html[id] = html;
    const el = this.shadowRoot.getElementById(id);
    const scrolls = [...el.querySelectorAll(".log")].map((l) => l.scrollTop);
    const focused = this.shadowRoot.activeElement;
    const refocus = focused && el.contains(focused);
    if (id === "charts") this._hideTip();
    el.innerHTML = html;
    el.querySelectorAll(".log").forEach((l, i) => (l.scrollTop = scrolls[i] || 0));
    if (refocus) el.querySelector("button")?.focus();
  }

  _render() {
    const f = this._f;
    if (!f) return;
    const message = this.shadowRoot.querySelector(".message");
    const wrap = this.shadowRoot.querySelector(".wrap");
    const d = this._data;
    message.hidden = !!d;
    wrap.hidden = !d;
    if (!d) {
      message.textContent = this._error ? f.t.unreachable(this._error) : f.t.loading;
      return;
    }
    // The server's clock, moved on by the time since its message.
    const now = new Date(new Date(d.now).getTime() + Date.now() - this._received);
    try {
      this._set("head", header(d, f, now));
      this._set("decision", decisionCards(d, f));
      this._set("power", powerTiles(d, f));
      this._set("sharing", sharing(d, f));
      this._set("charts", charts(this._curves, f));
      this._set("side", prices(d, f, now) + control(d, f, this._ui, this._hass.user?.is_admin));
      this._set("log", decisionLog(d, f));
    } catch (err) {
      console.error("helm-panel:", err);
      wrap.hidden = true;
      message.hidden = false;
      message.textContent = f.t.unreachable(err?.message || err);
    }
  }

  async _click(event) {
    const act = event.target.closest?.("[data-act]")?.dataset.act;
    if (!act) return;
    if (act === "settings") {
      history.pushState(null, "", "/config/integrations/integration/helm");
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
      return;
    }
    const { advisory, advisory_switch: entity_id } = this._data;
    this._ui = { confirming: act === "ask", error: null };
    if (act === "confirm") {
      try {
        await this._hass.callService("switch", advisory ? "turn_off" : "turn_on", { entity_id });
      } catch (err) {
        this._ui.error = err?.message || String(err);
      }
    }
    this._render();
  }

  _hover(event) {
    const plot = event.target.closest?.(".plot");
    const c = this._curves;
    if (!plot || !c?.series) return this._hideTip();
    const box = plot.getBoundingClientRect();
    const ratio = clamp((event.clientX - box.left) / box.width, 0, 1);
    this._hideTip();
    const card = plot.closest(".charts");
    for (const p of card.querySelectorAll(".plot")) {
      const cursor = document.createElement("div");
      cursor.className = "cursor";
      cursor.style.left = `${ratio * 100}%`;
      p.appendChild(cursor);
    }
    const tip = document.createElement("div");
    tip.className = "tip";
    tip.innerHTML = valuesAt(c, this._f, c.t0 + ratio * (c.t1 - c.t0));
    plot.appendChild(tip);
    const left = ratio * box.width;
    tip.style.top = "8px";
    tip.style.left = `${left + 12 + tip.offsetWidth > box.width ? Math.max(0, left - 12 - tip.offsetWidth) : left + 12}px`;
  }

  _hideTip() {
    this.shadowRoot.querySelectorAll(".cursor, .tip").forEach((el) => el.remove());
  }
}

if (globalThis.customElements && !customElements.get("helm-panel")) customElements.define("helm-panel", HelmPanel);
