async function fetchJson(url, options = {}) {
  const headers = new Headers(options.headers || {});
  const isFormData =
    typeof FormData !== "undefined" && options.body instanceof FormData;
  if (!isFormData && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(url, {
    ...options,
    headers,
  });
  if (!response.ok) {
    const text = await response.text();
    let message = text;
    try {
      const payload = JSON.parse(text);
      message = payload.detail || text;
    } catch {}
    throw new Error(message);
  }
  return response.json();
}

let healthState = null;
let personaCatalogState = null;
let editorDirty = false;
let jobRefreshTimer = null;
let currentJobDeleted = false;
const personaJobPollers = new Map();

const READINESS_EXPLAINERS = {
  database: "Keeps every job, script edit, and stage update saved locally.",
  ffmpeg: "Stitches the voices together and exports the final podcast audio.",
  node: "Helps the YouTube tooling deal with modern site challenges.",
  yt_dlp: "Finds YouTube videos and collects the metadata we can inspect.",
  yt_dlp_ejs: "Handles extra YouTube challenge logic when the site gets fussy.",
  wikipedia: "Pulls the factual article backbone for the episode.",
  youtube: "Brings in video explainers, clips, and transcript-backed context.",
  quality_text: "Runs the full-quality writer for the strongest script draft.",
  fast_text: "Provides the quicker backup writing path.",
  quality_tts: "Renders the polished two-host performance through Chatterbox final.",
  fallback_tts: "Renders the faster draft lane through Chatterbox preview.",
  voice_library: "Temporary compatibility alias for the certified persona library.",
  persona_library: "Confirms at least two certified personas are ready for casting.",
  quality_preview: "Checks that certified personas can preview on the quality render lane.",
  fallback_preview: "Checks that certified personas can preview on the fast render lane.",
};

function stableSignature(value) {
  return JSON.stringify(value ?? null);
}

function replaceHtmlIfChanged(target, signature, html) {
  if (!target) return;
  if (target.dataset.renderSignature === signature) return;
  target.innerHTML = html;
  target.dataset.renderSignature = signature;
}

function setTextIfChanged(target, signature, text) {
  if (!target) return;
  if (target.dataset.renderSignature === signature) return;
  target.textContent = text;
  target.dataset.renderSignature = signature;
}

function isTerminalStatus(status) {
  return ["succeeded", "failed", "insufficient_sources"].includes(String(status || ""));
}

function stopJobPolling() {
  if (jobRefreshTimer) {
    window.clearInterval(jobRefreshTimer);
    jobRefreshTimer = null;
  }
}

function startJobPolling(jobId) {
  stopJobPolling();
  jobRefreshTimer = window.setInterval(() => {
    refreshJobPage(jobId).catch(() => {});
  }, 1500);
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function formatDuration(seconds) {
  if (typeof seconds !== "number" || Number.isNaN(seconds)) return "Waiting for render";
  const totalSeconds = Math.max(0, Math.round(seconds));
  const minutes = Math.floor(totalSeconds / 60);
  const remainder = totalSeconds % 60;
  return `${minutes}:${String(remainder).padStart(2, "0")}`;
}

function ringColor(progress) {
  if (progress >= 85) return "var(--success)";
  if (progress >= 55) return "var(--primary)";
  return "var(--danger)";
}

function setFeedback(selector, message, tone = "danger") {
  const target = document.querySelector(selector);
  if (!target) return;
  if (!message) {
    target.hidden = true;
    target.textContent = "";
    target.dataset.tone = "";
    return;
  }
  target.hidden = false;
  target.textContent = message;
  target.dataset.tone = tone;
}

function setCreateError(message) {
  setFeedback("#create-error", message, "danger");
}

function setPersonaCreateFeedback(message, tone = "danger") {
  setFeedback("#persona-create-feedback", message, tone);
}

function setCreateLoading(isLoading) {
  const form = document.querySelector("#create-form");
  const button = form?.querySelector('button[type="submit"]');
  if (!form || !button) return;
  form.dataset.loading = isLoading ? "true" : "false";
  button.setAttribute("aria-busy", isLoading ? "true" : "false");
  updateCreateSubmitState();
}

function personaOptionLabel(persona) {
  return `${persona.display_name} · profile v${persona.certified_profile_version} · ${persona.source_type}`;
}

function personaMetaHtml(persona) {
  if (!persona) {
    return "<p>Select a certified persona to see its status and render profile.</p>";
  }
  const quality = persona.certification_report?.quality || {};
  const detail =
    persona.certification_status === "certified"
      ? `Certified for podcast rendering. Profile v${persona.certified_profile_version}.`
      : persona.certification_error ||
        persona.training_error ||
        `Training is ${persona.training_status}.`;
  return `
    <div class="voice-persona-copy">
      <strong>${escapeHtml(persona.display_name)}</strong>
      <p>${escapeHtml(detail)}</p>
      <div class="script-chip-row">
        <span class="script-chip">${escapeHtml(persona.source_type)}</span>
        <span class="script-chip">${escapeHtml(persona.certification_status)}</span>
        <span class="script-chip">${escapeHtml(`train ${Math.round((persona.training_progress || 0) * 100)}%`)}</span>
        ${
          typeof quality.duration_sec === "number"
            ? `<span class="script-chip">${escapeHtml(`${Math.round(quality.duration_sec)}s sample`)}</span>`
            : ""
        }
      </div>
    </div>
  `;
}

function certifiedPersonas() {
  return (personaCatalogState?.personas || []).filter(
    (persona) => persona.certification_status === "certified",
  );
}

function getPersonaById(personaId) {
  return (
    personaCatalogState?.personas?.find((persona) => persona.persona_id === personaId) || null
  );
}

function updatePersonaSummaryPills() {
  const personas = personaCatalogState?.personas || [];
  const certified = certifiedPersonas();
  const totalPill = document.querySelector("#persona-total-pill");
  const certifiedPill = document.querySelector("#persona-certified-pill");
  const composerPill = document.querySelector("#composer-persona-pill");
  const libraryNote = document.querySelector("#persona-library-note");
  if (totalPill) {
    totalPill.textContent = `${personas.length} persona${personas.length === 1 ? "" : "s"}`;
  }
  if (certifiedPill) {
    certifiedPill.textContent = `${certified.length} certified`;
  }
  if (composerPill) {
    composerPill.textContent =
      certified.length >= 2
        ? `${certified.length} certified personas ready`
        : `${certified.length} certified persona${certified.length === 1 ? "" : "s"}`;
  }
  if (libraryNote) {
    libraryNote.textContent =
      certified.length >= 2
        ? "Certified personas are ready to cast into new episodes, and retraining will invalidate stale previews and turn caches automatically."
        : "Create personas from a local file or a YouTube link, wait for certification, then cast any two certified personas into a podcast.";
  }
}

function buildCreateBlockers() {
  const form = document.querySelector("#create-form");
  const mode = document.querySelector('select[name="mode"]')?.value || "quality";
  const hostASelect = document.querySelector("#voice-host-a-select");
  const hostBSelect = document.querySelector("#voice-host-b-select");
  const certified = certifiedPersonas();
  const blockers = [];
  if (certified.length < 2) {
    blockers.push("Create and certify at least two personas before generating a podcast.");
  }
  if (!hostASelect?.value || !hostBSelect?.value) {
    blockers.push("Select two certified personas for the episode.");
  }
  if (hostASelect?.value && hostASelect.value === hostBSelect?.value) {
    blockers.push("Host Persona A and Host Persona B must be different personas.");
  }
  if (healthState && !healthState.fixture_mode) {
    if (mode === "quality" && !healthState.quality_generation_ready) {
      blockers.push(healthState.quality_failure_detail);
    }
    if (mode === "fast" && !healthState.fast_generation_ready) {
      blockers.push(healthState.fast_failure_detail);
    }
  }
  if (form?.dataset.loading === "true") {
    blockers.push("Episode generation is already starting.");
  }
  return blockers;
}

function updateCreateSubmitState() {
  const form = document.querySelector("#create-form");
  const button = form?.querySelector('button[type="submit"]');
  const note = document.querySelector("#persona-selection-note");
  if (!form || !button) return;
  const blockers = buildCreateBlockers();
  const certified = certifiedPersonas();
  button.disabled = blockers.length > 0;
  if (note) {
    note.textContent =
      blockers[0] ||
      `Ready to cast ${certified.length} certified persona${certified.length === 1 ? "" : "s"} into the next podcast.`;
  }
}

function syncVoiceSelectionUi() {
  const hostASelect = document.querySelector("#voice-host-a-select");
  const hostBSelect = document.querySelector("#voice-host-b-select");
  const hostAMeta = document.querySelector("#voice-host-a-meta");
  const hostBMeta = document.querySelector("#voice-host-b-meta");
  const hostAPreview = document.querySelector("#voice-host-a-preview");
  const hostBPreview = document.querySelector("#voice-host-b-preview");
  if (!hostASelect || !hostBSelect) return;

  const hostA = getPersonaById(hostASelect.value);
  const hostB = getPersonaById(hostBSelect.value);
  replaceHtmlIfChanged(hostAMeta, stableSignature(hostA), personaMetaHtml(hostA));
  replaceHtmlIfChanged(hostBMeta, stableSignature(hostB), personaMetaHtml(hostB));

  const duplicate = hostASelect.value && hostASelect.value === hostBSelect.value;
  hostASelect.classList.toggle("is-invalid", duplicate);
  hostBSelect.classList.toggle("is-invalid", duplicate);
  if (hostAPreview) hostAPreview.disabled = !hostASelect.value || !hostA;
  if (hostBPreview) hostBPreview.disabled = !hostBSelect.value || !hostB;
  if (duplicate) {
    setCreateError("Host Persona A and Host Persona B must be different personas.");
  } else if (
    document.querySelector("#create-error")?.textContent?.includes("Host Persona")
  ) {
    setCreateError("");
  }
  updateCreateSubmitState();
}

function populateVoiceSelectors(catalog) {
  personaCatalogState = catalog;
  const hostASelect = document.querySelector("#voice-host-a-select");
  const hostBSelect = document.querySelector("#voice-host-b-select");
  if (!hostASelect || !hostBSelect) return;
  const previousHostA = hostASelect.value;
  const previousHostB = hostBSelect.value;
  const selectable = certifiedPersonas();
  const optionsHtml = selectable.length
    ? selectable
    .map(
      (persona) =>
        `<option value="${escapeHtml(persona.persona_id)}">${escapeHtml(personaOptionLabel(persona))}</option>`,
    )
    .join("")
    : '<option value="">No certified personas yet</option>';
  hostASelect.innerHTML = optionsHtml;
  hostBSelect.innerHTML = optionsHtml;
  const fallbackHostA =
    (selectable.some((persona) => persona.persona_id === previousHostA) && previousHostA) ||
    catalog.default_host_a_persona_id ||
    selectable[0]?.persona_id ||
    "";
  const fallbackHostB =
    (selectable.some(
      (persona) =>
        persona.persona_id === previousHostB && previousHostB !== fallbackHostA,
    ) &&
      previousHostB) ||
    (catalog.default_host_b_persona_id !== fallbackHostA
      ? catalog.default_host_b_persona_id
      : selectable.find((persona) => persona.persona_id !== fallbackHostA)?.persona_id) ||
    "";
  hostASelect.value = fallbackHostA;
  hostBSelect.value = fallbackHostB;
  if (!hostASelect.dataset.bound) {
    hostASelect.addEventListener("change", syncVoiceSelectionUi);
    hostASelect.dataset.bound = "true";
  }
  if (!hostBSelect.dataset.bound) {
    hostBSelect.addEventListener("change", syncVoiceSelectionUi);
    hostBSelect.dataset.bound = "true";
  }
  updatePersonaSummaryPills();
  syncVoiceSelectionUi();
}

async function previewPersona(slot) {
  const select = document.querySelector(`#voice-${slot.replace("_", "-")}-select`);
  const player = document.querySelector(`#voice-${slot.replace("_", "-")}-player`);
  const status = document.querySelector(`#voice-${slot.replace("_", "-")}-preview-status`);
  const mode = document.querySelector('select[name="mode"]')?.value || "quality";
  if (!select || !player || !status || !select.value) return;
  status.textContent = "Rendering preview…";
  try {
    const response = await fetchJson(`/api/personas/${encodeURIComponent(select.value)}/preview`, {
      method: "POST",
      body: JSON.stringify({ mode }),
    });
    player.src = `${response.audio_url}?ts=${Date.now()}`;
    player.hidden = false;
    status.textContent = `${response.preview_label} · profile v${response.certified_profile_version}`;
    await player.play();
  } catch (error) {
    status.textContent = error.message || "Preview failed.";
  }
}

function setDashboardFeedback(message, tone = "info") {
  const target = document.querySelector("#dashboard-feedback");
  if (!target) return;
  if (!message) {
    target.hidden = true;
    target.textContent = "";
    target.dataset.tone = "";
    return;
  }
  target.hidden = false;
  target.textContent = message;
  target.dataset.tone = tone;
}

function syncModePicker(mode) {
  const select = document.querySelector('select[name="mode"]');
  const chips = document.querySelectorAll(".mode-chip");
  chips.forEach((chip) => {
    const isActive = chip.dataset.mode === mode;
    chip.classList.toggle("is-active", isActive);
    chip.setAttribute("aria-pressed", isActive ? "true" : "false");
  });
  if (select) {
    select.value = mode;
  }
  updateCreateSubmitState();
}

function parseTurnBlock(text) {
  const blocks = text
    .split(/\n{2,}/)
    .map((block) => block.trim())
    .filter(Boolean);
  return blocks.map((block, index) => {
    const [speakerLine, ...bodyLines] = block.split("\n");
    const fullBody = bodyLines.join(" ").trim() || speakerLine.replace(/^.*?:\s*/, "");
    const speakerToken = speakerLine.toLowerCase();
    const speaker = speakerToken.includes("host_b") || speakerToken.includes("host b") ? "host_b" : "host_a";
    return {
      turn_id: index + 1,
      speaker,
      role: speaker === "host_a" ? "challenger" : "litigator",
      emotion: speaker === "host_a" ? "probing" : "authoritative",
      pause_before_ms: speaker === "host_a" ? 140 : 90,
      pause_after_ms: speaker === "host_a" ? 240 : 320,
      speaking_rate: 1.0,
      debate_move: speaker === "host_a" ? "challenge" : "rebuttal",
      argument_beat_refs: [],
      overlap_with_previous_ms: 0,
      text: fullBody,
      estimated_seconds: 4.0,
      source_refs: [],
    };
  });
}

function buildReadinessCards(health) {
  const qualityChecks = [
    health.database_ready,
    health.ffmpeg_ready,
    health.quality_text_ready,
    health.quality_tts_ready,
    health.persona_library_ready,
  ];
  const fastChecks = [
    health.fast_text_ready,
    health.fallback_tts_ready,
    health.node_ready,
    health.persona_library_ready,
  ];
  const researchChecks = [health.wikipedia_ready, health.youtube_ready, health.ytdlp_ready];
  return [
    {
      label: "Quality Path",
      headline: health.quality_generation_ready ? "Liquid mode ready" : "Needs attention",
      progress: Math.round((qualityChecks.filter(Boolean).length / qualityChecks.length) * 100),
      detail: health.quality_generation_ready
        ? `Qwen writing + Chatterbox final · ${health.certified_persona_count} certified personas`
        : health.quality_failure_detail,
    },
    {
      label: "Fast Lane",
      headline: health.fast_generation_ready ? "Fast mode ready" : "Partial fallback only",
      progress: Math.round((fastChecks.filter(Boolean).length / fastChecks.length) * 100),
      detail: health.fast_generation_ready
        ? `Qwen fast text + Chatterbox preview · ${health.certified_persona_count} certified personas`
        : health.fast_failure_detail,
    },
    {
      label: "Research Stack",
      headline:
        health.wikipedia_ready && health.youtube_ready ? "Sources connected" : "Source path degraded",
      progress: Math.round((researchChecks.filter(Boolean).length / researchChecks.length) * 100),
      detail: `${health.job_count} jobs tracked · ${health.text_runtime} text runtime`,
    },
  ];
}

function renderHealth(health) {
  const status = document.querySelector("#health-status");
  const checks = document.querySelector("#health-checks");
  const readinessGrid = document.querySelector("#readiness-grid");
  if (!status || !checks || !readinessGrid) return;

  const healthChecks = Array.isArray(health.checks) ? health.checks : [];
  if (health.fixture_mode) {
    status.textContent = "Fixture mode is active. Live readiness checks are bypassed.";
  } else if (health.live_ready) {
    status.textContent = "Live quality and fast paths are ready for the studio.";
  } else {
    status.textContent = health.live_failure_detail;
  }

  readinessGrid.innerHTML = buildReadinessCards(health)
    .map(
      (card) => `
        <article class="readiness-card">
          <div class="ring" style="--progress:${card.progress}; --ring-color:${ringColor(card.progress)};">
            <span>${card.progress}%</span>
          </div>
          <div>
            <p class="section-kicker">${escapeHtml(card.label)}</p>
            <h4>${escapeHtml(card.headline)}</h4>
            <p>${escapeHtml(card.detail)}</p>
          </div>
        </article>
      `,
    )
    .join("");

  checks.innerHTML = healthChecks
    .map(
      (check) => `
        <li class="${check.ready ? "health-ok" : "health-fail"}">
          <div class="health-item-topline">
            <span class="health-indicator health-indicator--${check.ready ? "ok" : "fail"}" aria-hidden="true"></span>
            <strong>${escapeHtml(check.name)}</strong>
          </div>
          <span class="health-explainer">${escapeHtml(READINESS_EXPLAINERS[check.name] || "Supports one part of the live podcast pipeline.")}</span>
          <span>${escapeHtml(check.detail)}</span>
        </li>
      `,
    )
    .join("");
}

function renderEmptyDashboardStateIfNeeded() {
  const list = document.querySelector("#job-list");
  const count = document.querySelector("#jobs-count");
  if (!list || list.querySelector("[data-job-id]")) {
    if (count && list) {
      count.textContent = `${list.querySelectorAll("[data-job-id]").length} visible`;
    }
    return;
  }
  list.innerHTML = `
    <article class="glass-panel empty-card">
      <h4>No jobs yet</h4>
      <p>Generate the first episode and the dashboard will light up with pipeline cards.</p>
    </article>
  `;
  if (count) {
    count.textContent = "0 visible";
  }
}

function personaNeedsPolling(persona) {
  return (
    Boolean(persona?.training_job_id) &&
    (
      ["queued", "running"].includes(String(persona?.training_status || "")) ||
      ["pending", "certifying"].includes(String(persona?.certification_status || ""))
    )
  );
}

function personaStatusTone(persona) {
  if (persona.certification_status === "certified") return "success";
  if (
    persona.certification_status === "rejected" ||
    persona.training_status === "failed"
  ) {
    return "danger";
  }
  if (
    ["queued", "running"].includes(persona.training_status) ||
    ["pending", "certifying"].includes(persona.certification_status)
  ) {
    return "active";
  }
  return "neutral";
}

function personaStatusBadge(persona) {
  if (persona.certification_status === "certified") {
    return { label: "Certified", tone: "success" };
  }
  if (persona.certification_status === "rejected") {
    return { label: "Rejected", tone: "danger" };
  }
  if (persona.certification_status === "certifying") {
    return { label: "Certifying", tone: "active" };
  }
  if (persona.training_status === "running" || persona.training_status === "queued") {
    return { label: "Training", tone: "active" };
  }
  return { label: "Pending", tone: "neutral" };
}

function personaDetailText(persona) {
  if (persona.certification_error) return persona.certification_error;
  if (persona.training_error) return persona.training_error;
  if (persona.certification_status === "certified") {
    return `Certified podcast persona ready on profile v${persona.certified_profile_version}.`;
  }
  if (persona.certification_status === "certifying") {
    return "Running certification checks across preview and quality render paths.";
  }
  if (persona.training_status === "running") {
    return "Preparing conditioning audio, anchors, and acoustic identity assets.";
  }
  if (persona.training_status === "queued") {
    return "Queued for persona ingest.";
  }
  return "Waiting for training data.";
}

function personaJobSummary(persona) {
  const progress = Math.round((persona.training_progress || 0) * 100);
  if (persona.training_status === "failed" || persona.certification_status === "rejected") {
    return "Training failed. Clean single-speaker audio usually fixes this.";
  }
  if (persona.certification_status === "certified") {
    return `Ready for casting and previewing. Cache invalidation is tied to profile v${persona.certified_profile_version}.`;
  }
  if (personaNeedsPolling(persona)) {
    return `Processing at ${progress}%.`;
  }
  return "Idle.";
}

function personaCardHtml(persona) {
  const badge = personaStatusBadge(persona);
  const tone = personaStatusTone(persona);
  const progress = Math.max(0, Math.min(100, Math.round((persona.training_progress || 0) * 100)));
  const previewDisabled = persona.certification_status !== "certified";
  const quality = persona.certification_report?.quality || {};
  const chips = [
    persona.source_type,
    `training ${persona.training_status}`,
    `cert ${persona.certification_status}`,
    `profile v${persona.certified_profile_version}`,
  ];
  if (typeof persona.training_audio_seconds === "number") {
    chips.push(`${Math.round(persona.training_audio_seconds)}s used`);
  }
  if (typeof quality.speech_ratio === "number") {
    chips.push(`speech ${Math.round(quality.speech_ratio * 100)}%`);
  }
  if (persona.fixture_seed) {
    chips.push("fixture seed");
  }
  return `
    <article class="persona-card persona-card--${escapeHtml(tone)}" data-persona-id="${escapeHtml(persona.persona_id)}">
      <div class="persona-card-top">
        <div>
          <h4 class="persona-card-title">${escapeHtml(persona.display_name)}</h4>
          <p class="persona-card-meta">${escapeHtml(persona.persona_id)} · ${escapeHtml(persona.source_ref || persona.source_type)}</p>
        </div>
        <span class="status-badge status-badge--${escapeHtml(badge.tone)}">${escapeHtml(badge.label)}</span>
      </div>
      <div class="script-chip-row">
        ${chips.map((chip) => `<span class="script-chip">${escapeHtml(chip)}</span>`).join("")}
      </div>
      <p class="persona-card-detail">${escapeHtml(personaDetailText(persona))}</p>
      <div class="job-progress">
        <div class="job-progress-bar"><span style="width:${progress}%"></span></div>
        <div class="job-progress-meta">
          <span>${progress}%</span>
          <span>${escapeHtml(personaJobSummary(persona))}</span>
        </div>
      </div>
      <div class="persona-card-actions">
        <button class="ghost-button" type="button" data-action="preview" data-mode="quality" data-persona-id="${escapeHtml(persona.persona_id)}" ${previewDisabled ? "disabled" : ""}>Preview Quality</button>
        <button class="ghost-button" type="button" data-action="preview" data-mode="fast" data-persona-id="${escapeHtml(persona.persona_id)}" ${previewDisabled ? "disabled" : ""}>Preview Fast</button>
        <button class="ghost-button" type="button" data-action="rename" data-persona-id="${escapeHtml(persona.persona_id)}">Rename</button>
        <button class="ghost-button" type="button" data-action="toggle-retrain" data-persona-id="${escapeHtml(persona.persona_id)}">Retrain</button>
        <button class="ghost-button" type="button" data-action="recertify" data-persona-id="${escapeHtml(persona.persona_id)}" ${persona.ref_audio_path ? "" : "disabled"}>Recertify</button>
        <button class="ghost-button" type="button" data-action="delete" data-persona-id="${escapeHtml(persona.persona_id)}">Delete</button>
      </div>
      <p class="persona-job-status" data-tone="${tone === "danger" ? "danger" : tone === "success" ? "success" : ""}">${escapeHtml(personaJobSummary(persona))}</p>
      <form class="persona-retrain-form" data-persona-id="${escapeHtml(persona.persona_id)}" hidden>
        <label class="field">
          <span class="field-label">New source</span>
          <select name="source_type">
            <option value="upload">Local audio file</option>
            <option value="youtube">YouTube link</option>
          </select>
        </label>
        <label class="field persona-retrain-youtube" hidden>
          <span class="field-label">YouTube URL</span>
          <input type="url" name="youtube_url" placeholder="https://www.youtube.com/watch?v=..." />
        </label>
        <label class="field persona-retrain-upload">
          <span class="field-label">Audio file</span>
          <input type="file" name="file" accept=".wav,.mp3,.m4a,.aac,.flac,.mp4,.mov,.mkv,.webm" />
        </label>
        <p class="form-error" data-role="retrain-feedback" hidden></p>
        <div class="persona-inline-actions">
          <button class="ghost-button" type="button" data-action="cancel-retrain" data-persona-id="${escapeHtml(persona.persona_id)}">Cancel</button>
          <button class="primary-button" type="submit">Start Retrain</button>
        </div>
      </form>
    </article>
  `;
}

function renderPersonaList() {
  const list = document.querySelector("#persona-list");
  if (!list) return;
  const personas = personaCatalogState?.personas || [];
  if (!personas.length) {
    replaceHtmlIfChanged(
      list,
      "empty",
      `
        <article class="glass-panel empty-card">
          <h4>No personas yet</h4>
          <p>Create the first persona from a clean file or YouTube clip to unlock podcast casting.</p>
        </article>
      `,
    );
    updateCreateSubmitState();
    return;
  }
  replaceHtmlIfChanged(
    list,
    stableSignature(personas),
    personas.map((persona) => personaCardHtml(persona)).join(""),
  );
  const activeJobIds = new Set();
  personas.forEach((persona) => {
    if (personaNeedsPolling(persona) && persona.training_job_id) {
      activeJobIds.add(Number(persona.training_job_id));
      startPersonaJobPolling(Number(persona.training_job_id));
    }
  });
  Array.from(personaJobPollers.keys()).forEach((jobId) => {
    if (!activeJobIds.has(jobId)) {
      stopPersonaJobPolling(jobId);
    }
  });
  updateCreateSubmitState();
}

function syncPersonaSourceFields(form) {
  if (!form) return;
  const sourceType = form.querySelector('select[name="source_type"]')?.value || "upload";
  const youtubeField =
    form.id === "persona-create-form"
      ? document.querySelector("#persona-youtube-field")
      : form.querySelector(".persona-retrain-youtube");
  const uploadField =
    form.id === "persona-create-form"
      ? document.querySelector("#persona-upload-field")
      : form.querySelector(".persona-retrain-upload");
  if (youtubeField) {
    youtubeField.hidden = sourceType !== "youtube";
  }
  if (uploadField) {
    uploadField.hidden = sourceType !== "upload";
  }
}

function stopPersonaJobPolling(jobId) {
  const timer = personaJobPollers.get(jobId);
  if (timer) {
    window.clearInterval(timer);
    personaJobPollers.delete(jobId);
  }
}

function syncPersonaJobStatus(job) {
  const card = document.querySelector(
    `.persona-card[data-persona-id="${CSS.escape(job.persona_id)}"]`,
  );
  const status = card?.querySelector(".persona-job-status");
  if (!status) return;
  if (job.status === "failed") {
    status.textContent = job.error || "Persona job failed.";
    status.dataset.tone = "danger";
    return;
  }
  if (job.status === "completed") {
    const certification = job.result?.certification_status || "completed";
    const profileVersion = job.result?.certified_profile_version;
    status.textContent =
      certification === "certified"
        ? `Certified and ready${profileVersion ? ` on profile v${profileVersion}` : ""}.`
        : `Completed with ${certification}.`;
    status.dataset.tone = certification === "certified" ? "success" : "";
    return;
  }
  status.textContent = `${job.job_type} ${job.status} · ${Math.round((job.progress || 0) * 100)}%`;
  status.dataset.tone = "";
}

function startPersonaJobPolling(jobId) {
  if (!jobId || personaJobPollers.has(jobId)) return;
  const tick = async () => {
    try {
      const job = await fetchJson(`/api/persona-jobs/${jobId}`);
      syncPersonaJobStatus(job);
      if (job.status === "completed" || job.status === "failed") {
        stopPersonaJobPolling(jobId);
        await loadPersonas();
        if (job.status === "failed") {
          setPersonaCreateFeedback(job.error || "Persona job failed.", "danger");
        }
      }
    } catch {
      stopPersonaJobPolling(jobId);
    }
  };
  personaJobPollers.set(
    jobId,
    window.setInterval(() => {
      tick().catch(() => {});
    }, 1500),
  );
  tick().catch(() => {});
}

async function loadPersonas() {
  const catalog = await fetchJson("/api/personas");
  populateVoiceSelectors(catalog);
  renderPersonaList();
  return catalog;
}

async function previewPersonaCard(personaId, mode) {
  const dock = document.querySelector("#persona-preview-dock");
  const title = document.querySelector("#persona-preview-title");
  const status = document.querySelector("#persona-preview-status");
  const player = document.querySelector("#persona-preview-player");
  const persona = getPersonaById(personaId);
  if (!dock || !title || !status || !player || !personaId || !persona) return;
  dock.hidden = false;
  title.textContent = `${persona.display_name} · ${mode} preview`;
  status.textContent = "Rendering preview…";
  try {
    const response = await fetchJson(`/api/personas/${encodeURIComponent(personaId)}/preview`, {
      method: "POST",
      body: JSON.stringify({ mode }),
    });
    player.src = `${response.audio_url}?ts=${Date.now()}`;
    status.textContent = `${response.preview_label} · profile v${response.certified_profile_version}`;
    await player.play();
  } catch (error) {
    status.textContent = error.message || "Preview failed.";
  }
}

async function handlePersonaCreate(event) {
  event.preventDefault();
  const form = event.currentTarget;
  if (!form) return;
  setPersonaCreateFeedback("");
  const formData = new FormData(form);
  const sourceType = String(formData.get("source_type") || "upload");
  const youtubeUrl = String(formData.get("youtube_url") || "").trim();
  const upload = formData.get("file");
  if (sourceType === "youtube" && !youtubeUrl) {
    setPersonaCreateFeedback("A YouTube URL is required for YouTube persona training.", "danger");
    return;
  }
  if (sourceType === "upload" && (!(upload instanceof File) || upload.size === 0)) {
    setPersonaCreateFeedback("Choose a local audio file to create this persona.", "danger");
    return;
  }
  const submit = form.querySelector('button[type="submit"]');
  if (submit) submit.disabled = true;
  try {
    const result = await fetchJson("/api/personas", {
      method: "POST",
      body: formData,
    });
    setPersonaCreateFeedback(
      `Queued ${result.persona.display_name} for ingest and certification.`,
      "success",
    );
    form.reset();
    const sourceSelect = form.querySelector('select[name="source_type"]');
    if (sourceSelect) sourceSelect.value = "upload";
    syncPersonaSourceFields(form);
    await loadPersonas();
    startPersonaJobPolling(Number(result.job_id));
  } catch (error) {
    setPersonaCreateFeedback(error.message || "Failed to create persona.", "danger");
  } finally {
    if (submit) submit.disabled = false;
  }
}

async function handlePersonaListSubmit(event) {
  const form = event.target.closest(".persona-retrain-form");
  if (!form) return;
  event.preventDefault();
  const personaId = form.dataset.personaId;
  if (!personaId) return;
  const feedback = form.querySelector('[data-role="retrain-feedback"]');
  setFeedback(
    `.persona-retrain-form[data-persona-id="${personaId}"] [data-role="retrain-feedback"]`,
    "",
  );
  const formData = new FormData(form);
  const sourceType = String(formData.get("source_type") || "upload");
  const youtubeUrl = String(formData.get("youtube_url") || "").trim();
  const upload = formData.get("file");
  if (sourceType === "youtube" && !youtubeUrl) {
    if (feedback) {
      feedback.hidden = false;
      feedback.textContent = "A YouTube URL is required for retraining.";
      feedback.dataset.tone = "danger";
    }
    return;
  }
  if (sourceType === "upload" && (!(upload instanceof File) || upload.size === 0)) {
    if (feedback) {
      feedback.hidden = false;
      feedback.textContent = "Choose a local audio file for retraining.";
      feedback.dataset.tone = "danger";
    }
    return;
  }
  try {
    const result = await fetchJson(`/api/personas/${encodeURIComponent(personaId)}/retrain`, {
      method: "POST",
      body: formData,
    });
    form.hidden = true;
    setPersonaCreateFeedback(
      `Queued retraining for ${result.persona.display_name}.`,
      "success",
    );
    await loadPersonas();
    startPersonaJobPolling(Number(result.job_id));
  } catch (error) {
    if (feedback) {
      feedback.hidden = false;
      feedback.textContent = error.message || "Retraining failed.";
      feedback.dataset.tone = "danger";
    }
  }
}

async function handlePersonaListClick(event) {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  const action = button.dataset.action;
  const personaId = button.dataset.personaId;
  const card =
    personaId &&
    document.querySelector(`.persona-card[data-persona-id="${CSS.escape(personaId)}"]`);
  if (!action || !personaId) return;

  if (action === "preview") {
    await previewPersonaCard(personaId, button.dataset.mode || "quality");
    return;
  }

  if (action === "rename") {
    const current = getPersonaById(personaId);
    const proposed = window.prompt("Rename persona", current?.display_name || "");
    if (!proposed || !proposed.trim()) return;
    try {
      await fetchJson(`/api/personas/${encodeURIComponent(personaId)}`, {
        method: "PATCH",
        body: JSON.stringify({ display_name: proposed.trim() }),
      });
      await loadPersonas();
      setPersonaCreateFeedback("Persona renamed.", "success");
    } catch (error) {
      setPersonaCreateFeedback(error.message || "Rename failed.", "danger");
    }
    return;
  }

  if (action === "toggle-retrain") {
    const form = card?.querySelector(".persona-retrain-form");
    if (!form) return;
    form.hidden = !form.hidden;
    syncPersonaSourceFields(form);
    return;
  }

  if (action === "cancel-retrain") {
    const form = card?.querySelector(".persona-retrain-form");
    if (!form) return;
    form.hidden = true;
    return;
  }

  if (action === "recertify") {
    try {
      const result = await fetchJson(`/api/personas/${encodeURIComponent(personaId)}/recertify`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      await loadPersonas();
      startPersonaJobPolling(Number(result.job_id));
      setPersonaCreateFeedback("Recertification queued.", "success");
    } catch (error) {
      setPersonaCreateFeedback(error.message || "Recertification failed.", "danger");
    }
    return;
  }

  if (action === "delete") {
    if (!window.confirm("Delete this persona and its cached previews?")) {
      return;
    }
    try {
      await fetchJson(`/api/personas/${encodeURIComponent(personaId)}`, {
        method: "DELETE",
      });
      await loadPersonas();
      setPersonaCreateFeedback("Persona deleted.", "success");
    } catch (error) {
      setPersonaCreateFeedback(error.message || "Delete failed.", "danger");
    }
  }
}

function handlePersonaListChange(event) {
  const form = event.target.closest(".persona-retrain-form");
  if (!form) return;
  if (event.target.matches('select[name="source_type"]')) {
    syncPersonaSourceFields(form);
  }
}

function bindPersonaManager() {
  const createForm = document.querySelector("#persona-create-form");
  if (createForm && !createForm.dataset.bound) {
    createForm.addEventListener("submit", handlePersonaCreate);
    createForm.dataset.bound = "true";
  }
  const sourceSelect = document.querySelector("#persona-source-type");
  if (sourceSelect && !sourceSelect.dataset.bound) {
    sourceSelect.addEventListener("change", () => syncPersonaSourceFields(createForm));
    sourceSelect.dataset.bound = "true";
  }
  if (createForm) {
    syncPersonaSourceFields(createForm);
  }
  const list = document.querySelector("#persona-list");
  if (list && !list.dataset.bound) {
    list.addEventListener("click", (event) => {
      handlePersonaListClick(event).catch(() => {});
    });
    list.addEventListener("submit", (event) => {
      handlePersonaListSubmit(event).catch(() => {});
    });
    list.addEventListener("change", handlePersonaListChange);
    list.dataset.bound = "true";
  }
}

function removeJobCard(jobId) {
  const card = document.querySelector(`[data-job-id="${CSS.escape(jobId)}"]`);
  card?.remove();
  renderEmptyDashboardStateIfNeeded();
}

function openDashboardPlayer(audioUrl, title) {
  const playerShell = document.querySelector("#dashboard-player");
  const titleNode = document.querySelector("#dashboard-player-title");
  const audio = document.querySelector("#dashboard-audio-player");
  if (!playerShell || !audio) return;
  if (titleNode) {
    titleNode.textContent = title || "Quick episode preview";
  }
  audio.src = `${audioUrl}?ts=${Date.now()}`;
  playerShell.hidden = false;
  audio.play().catch(() => {});
  playerShell.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function updateJobDeleteButton(deleteAllowed, deleteReason) {
  const button = document.querySelector("#delete-job");
  if (!button) return;
  button.disabled = !deleteAllowed;
  button.title = deleteAllowed ? "" : deleteReason || "This job cannot be deleted right now.";
}

function setJobBusyState(message) {
  const jobStatus = document.querySelector("#job-status");
  if (jobStatus) {
    setTextIfChanged(jobStatus, stableSignature(["running", "tts_render"]), message);
  }
  updateJobDeleteButton(false, "This job is still running.");
}

function renderStatusPanel(view) {
  const target = document.querySelector("#status-panel");
  if (!target) return;
  const warningCount = Array.isArray(view.job.warnings) ? view.job.warnings.length : 0;
  const runtimeLabel = view.app_build_id
    ? `${view.app_build_id} · ${view.research_contract_version || "unknown contract"}`
    : "Fingerprint pending";
  const html = `
    <article class="status-metric">
      <span class="section-kicker">Pipeline</span>
      <strong>${view.overall_progress_percent}%</strong>
      <div class="pipeline-meter-bar"><span style="width:${view.overall_progress_percent}%"></span></div>
    </article>
    <article class="status-metric">
      <span class="section-kicker">Stage</span>
      <strong>${escapeHtml(String(view.job.current_stage).replaceAll("_", " "))}</strong>
      <span class="job-meta">${escapeHtml(view.job.status)}</span>
    </article>
    <article class="status-metric">
      <span class="section-kicker">Warnings</span>
      <strong>${warningCount}</strong>
      <span class="job-meta">${warningCount ? escapeHtml(view.job.warnings[0]) : "No active warnings"}</span>
    </article>
    <article class="status-metric">
      <span class="section-kicker">Runtime</span>
      <strong>${escapeHtml(view.research_contract_current ? "current" : "stale")}</strong>
      <span class="job-meta">${escapeHtml(runtimeLabel)}</span>
    </article>
    <article class="status-metric">
      <span class="section-kicker">Audio</span>
      <strong>${formatDuration(view.audio_summary.duration_seconds)}</strong>
      <span class="job-meta">${escapeHtml(view.audio_summary.persona_pair_label || `${view.audio_summary.segment_count} segments rendered`)}</span>
    </article>
  `;
  replaceHtmlIfChanged(
    target,
    stableSignature([
      view.job.status,
      view.job.current_stage,
      warningCount,
      view.app_build_id,
      view.research_contract_version,
      view.research_contract_current,
      view.audio_summary.duration_seconds,
      view.audio_summary.segment_count,
      view.audio_summary.persona_pair_label,
      view.overall_progress_percent,
    ]),
    html,
  );
}

function renderPipelineSteps(steps) {
  const target = document.querySelector("#pipeline-steps");
  if (!target) return;
  const html = steps
    .map(
      (step, index) => {
        const progress = Math.max(0, Math.min(100, Number(step.progress_percent) || 0));
        const markerInner =
          step.state === "complete"
            ? '<span class="pipeline-step-icon pipeline-step-icon--complete" aria-label="Completed">✓</span>'
            : step.state === "warning"
              ? '<span class="pipeline-step-icon pipeline-step-icon--warning" aria-label="Warning">!</span>'
            : step.state === "failed"
              ? '<span class="pipeline-step-icon pipeline-step-icon--failed" aria-label="Failed">✕</span>'
              : `<span class="pipeline-step-index">${index + 1}</span>`;
        return `
        <li class="pipeline-step pipeline-step--${escapeHtml(step.state)}">
          <div class="pipeline-step-marker">
            ${markerInner}
          </div>
          <div class="pipeline-step-copy">
            <h4>${escapeHtml(step.label)}</h4>
            <p>${escapeHtml(step.detail)}</p>
            <div
              class="pipeline-step-progress"
              role="progressbar"
              aria-label="${escapeHtml(step.label)} progress"
              aria-valuemin="0"
              aria-valuemax="100"
              aria-valuenow="${progress}"
            >
              <span style="width:${progress}%"></span>
            </div>
          </div>
        </li>
      `;
      },
    )
    .join("");
  replaceHtmlIfChanged(target, stableSignature(steps), html);
}

function renderResearch(view) {
  const brief = document.querySelector("#research-panel");
  const cards = document.querySelector("#evidence-cards");
  if (brief) {
    const warnings = Array.isArray(view.research_warnings) ? view.research_warnings : [];
    const html = `
      <p>${escapeHtml(view.research_brief || "Research brief is not available yet.")}</p>
      ${
        warnings.length
          ? `<div class="source-chip-row">${warnings
              .map((warning) => `<span class="script-chip">${escapeHtml(warning)}</span>`)
              .join("")}</div>`
          : ""
      }
    `;
    replaceHtmlIfChanged(
      brief,
      stableSignature([view.research_brief, warnings]),
      html,
    );
  }
  if (!cards) return;
  if (!view.evidence_cards.length) {
    replaceHtmlIfChanged(
      cards,
      "empty",
      "<article class=\"evidence-card\"><p>No verified claims yet. AutoCast will surface them once evidence grounding completes.</p></article>",
    );
    return;
  }
  const html = view.evidence_cards
    .map(
      (claim, index, items) => `
        ${
          index === 0 || items[index - 1].group_label !== claim.group_label
            ? `<div class="evidence-group-label">${escapeHtml(claim.group_label || "Evidence")}</div>`
            : ""
        }
        <article class="evidence-card">
          <div class="evidence-card-top">
            <div>
              <p class="section-kicker">${escapeHtml(claim.subtopic)}</p>
              <h4>${escapeHtml(claim.claim_text)}</h4>
            </div>
            <span class="confidence-pill">${claim.confidence_percent}%</span>
          </div>
          <div class="claim-status-row">
            <span class="status-badge status-badge--${claim.status === "supported" ? "success" : claim.status === "weak" || claim.status === "moderate" ? "active" : claim.status === "strong" ? "success" : "danger"}">${escapeHtml(claim.status)}</span>
            <span class="script-chip">${escapeHtml(claim.card_type)}</span>
            ${claim.source_labels.map((label) => `<span class="script-chip">${escapeHtml(label)}</span>`).join("")}
          </div>
          ${claim.attribution_text ? `<p class="source-summary"><strong>${escapeHtml(claim.attribution_text)}:</strong></p>` : ""}
          <p class="source-summary">${escapeHtml(claim.support_reason)}</p>
        </article>
      `,
    )
    .join("");
  replaceHtmlIfChanged(cards, stableSignature(view.evidence_cards), html);
}

function renderSources(sourceCards) {
  const target = document.querySelector("#sources-panel");
  if (!target) return;
  if (!sourceCards.length) {
    replaceHtmlIfChanged(
      target,
      "empty",
      "<li class=\"source-card\"><p>No source cards yet. Retrieval is still warming up.</p></li>",
    );
    return;
  }
  const html = sourceCards
    .map(
      (source) => `
        <li class="source-card">
          <div class="source-card-top">
            <div class="source-platform source-platform--${escapeHtml(source.platform)}">${escapeHtml(source.platform_label)}</div>
            <div class="source-copy">
              <h4 class="source-title"><a href="${escapeHtml(source.url)}" target="_blank" rel="noreferrer">${escapeHtml(source.title)}</a></h4>
              <p class="source-meta">${escapeHtml(source.meta)}</p>
            </div>
          </div>
          <p class="source-summary">${escapeHtml(source.summary)}</p>
          ${
            Array.isArray(source.acceptance_reasons) && source.acceptance_reasons.length
              ? `<div class="script-chip-row">${source.acceptance_reasons
                  .map((reason) => `<span class="script-chip">${escapeHtml(reason)}</span>`)
                  .join("")}</div>`
              : ""
          }
          <div class="job-progress">
            <div class="job-progress-bar"><span style="width:${source.quality_percent}%"></span></div>
            <div class="job-progress-meta">
              <span>${source.quality_percent}% relevance</span>
              <span>${escapeHtml(source.source_kind)}</span>
            </div>
          </div>
        </li>
      `,
    )
    .join("");
  replaceHtmlIfChanged(target, stableSignature(sourceCards), html);
}

function renderScriptPreview(turns) {
  const target = document.querySelector("#script-preview");
  if (!target) return;
  if (!turns.length) {
    replaceHtmlIfChanged(
      target,
      "empty",
      "<article class=\"script-turn\"><div class=\"script-body\"><p>Waiting for the script draft to arrive.</p></div></article>",
    );
    return;
  }
  const html = turns
    .map(
      (turn) => `
        <article class="script-turn script-turn--${turn.speaker === "host_b" ? "host-b" : "host-a"}">
          <div class="script-speaker">${escapeHtml(turn.speaker.replace("_", " "))}</div>
          <div class="script-body">
            <p>${escapeHtml(turn.text)}</p>
            <div class="script-chip-row">
              <span class="script-chip">Emotion · ${escapeHtml(turn.emotion)}</span>
              <span class="script-chip">Pause · ${escapeHtml(String(turn.pause_after_ms))}ms</span>
              ${
                Array.isArray(turn.source_refs)
                  ? turn.source_refs
                      .slice(0, 3)
                      .map((ref) => `<span class="script-chip">${escapeHtml(ref)}</span>`)
                      .join("")
                  : ""
              }
            </div>
          </div>
        </article>
      `,
    )
    .join("");
  replaceHtmlIfChanged(target, stableSignature(turns), html);
}

function renderScriptEditor(turns) {
  const editor = document.querySelector("#script-editor");
  if (!editor || editorDirty) return;
  editor.value = turns.map((turn) => `${turn.speaker}: ${turn.text}`).join("\n\n");
}

function renderAudio(view, jobId) {
  const player = document.querySelector("#audio-player");
  const summary = document.querySelector("#audio-summary");
  if (summary) {
    const text = view.audio_summary.ready
      ? `${formatDuration(view.audio_summary.duration_seconds)} · ${view.audio_summary.persona_pair_label || view.audio_summary.voice_ids.join(" · ")}`
      : "Waiting for rendered audio";
    setTextIfChanged(
      summary,
      stableSignature([
        view.audio_summary.duration_seconds,
        view.audio_summary.voice_ids,
        view.audio_summary.ready,
        view.audio_summary.persona_pair_label,
      ]),
      text,
    );
  }
  if (!player) return;
  const baseUrl = view.audio_summary.playable_audio_url || (view.audio_summary.ready ? `/audio/${jobId}/final.mp3` : "");
  const audioKey = stableSignature([baseUrl, view.audio_summary.duration_seconds, view.audio_summary.segment_count]);
  if (view.audio_summary.ready && view.audio_summary.playable_audio_url) {
    if (player.dataset.audioKey !== audioKey) {
      player.src = `${view.audio_summary.playable_audio_url}?ts=${Date.now()}`;
      player.dataset.audioKey = audioKey;
    }
  } else if (view.audio_summary.ready) {
    if (player.dataset.audioKey !== audioKey) {
      player.src = `/audio/${jobId}/final.mp3?ts=${Date.now()}`;
      player.dataset.audioKey = audioKey;
    }
  } else {
    if (player.dataset.audioKey !== "pending") {
      player.removeAttribute("src");
      player.load();
      player.dataset.audioKey = "pending";
    }
  }
}

function renderArtifacts(links) {
  const target = document.querySelector("#artifact-links");
  if (!target) return;
  if (!links.length) {
    replaceHtmlIfChanged(
      target,
      "empty",
      "<p>No artifacts yet. They will appear as soon as each stage lands.</p>",
    );
    return;
  }
  const html = links
    .map(
      (link) => `
        <a class="artifact-link${link.emphasis ? " artifact-link--primary" : ""}" href="${escapeHtml(link.href)}">
          <strong>${escapeHtml(link.label)}</strong>
          <span>${escapeHtml(link.filename)}</span>
        </a>
      `,
    )
    .join("");
  replaceHtmlIfChanged(target, stableSignature(links), html);
}

function renderConsole(lines) {
  const target = document.querySelector("#console-lines");
  if (!target) return;
  const text = Array.isArray(lines) && lines.length ? lines.join("\n") : "No console output yet.";
  setTextIfChanged(target, stableSignature(lines), text);
}

function renderJobView(view, jobId) {
  const jobStatus = document.querySelector("#job-status");
  const selectedVoices = document.querySelector("#selected-voices");
  if (jobStatus) {
    setTextIfChanged(
      jobStatus,
      stableSignature([view.job.status, view.job.current_stage]),
      `${view.job.status} · ${view.job.current_stage}`,
    );
  }
  if (selectedVoices) {
    const pairLabel =
      view.selected_voices?.host_a_display_name && view.selected_voices?.host_b_display_name
        ? `${view.selected_voices.host_a_display_name} vs ${view.selected_voices.host_b_display_name}`
        : "Voice personas will appear here once the job metadata is ready.";
    setTextIfChanged(
      selectedVoices,
      stableSignature(view.selected_voices),
      pairLabel,
    );
  }
  renderStatusPanel(view);
  renderPipelineSteps(view.stage_steps || []);
  renderResearch(view);
  renderSources(view.source_cards || []);
  renderScriptPreview(view.script_turns || []);
  renderScriptEditor(view.script_turns || []);
  renderAudio(view, jobId);
  renderArtifacts(view.artifact_links || []);
  renderConsole(view.console_lines || []);
  updateJobDeleteButton(view.delete_allowed, view.delete_reason);
  if (isTerminalStatus(view.job.status)) {
    stopJobPolling();
  }
}

async function handleDeleteJob(jobId, { redirectOnSuccess = false } = {}) {
  if (!window.confirm("Delete this job and all of its artifacts? This cannot be undone.")) {
    return false;
  }
  await fetchJson(`/api/jobs/${jobId}`, { method: "DELETE" });
  if (redirectOnSuccess) {
    currentJobDeleted = true;
    if (jobRefreshTimer) {
      window.clearInterval(jobRefreshTimer);
      jobRefreshTimer = null;
    }
    window.location.href = "/";
    return true;
  }
  removeJobCard(jobId);
  setDashboardFeedback("Job deleted and disk space reclaimed.", "success");
  return true;
}

async function handleDeleteAllJobs() {
  if (!window.confirm("Delete all jobs and every generated artifact on local disk?")) {
    return;
  }
  const result = await fetchJson("/api/jobs/delete-all", {
    method: "POST",
    body: JSON.stringify({}),
  });
  const list = document.querySelector("#job-list");
  if (list) {
    list.innerHTML = "";
  }
  renderEmptyDashboardStateIfNeeded();
  const playerShell = document.querySelector("#dashboard-player");
  const audio = document.querySelector("#dashboard-audio-player");
  if (audio) {
    audio.removeAttribute("src");
    audio.load();
  }
  if (playerShell) {
    playerShell.hidden = true;
  }
  setDashboardFeedback(
    `Deleted ${result.deleted_job_count || 0} jobs and reclaimed ${Math.round((result.deleted_bytes || 0) / 1024 / 1024)} MB.`,
    "success",
  );
}

function bindDashboardActions() {
  document.querySelectorAll(".js-play-job").forEach((button) => {
    button.addEventListener("click", () => {
      openDashboardPlayer(button.dataset.audioUrl || "", button.dataset.jobTitle || "");
    });
  });
  document.querySelectorAll(".js-delete-job").forEach((button) => {
    button.addEventListener("click", async () => {
      try {
        await handleDeleteJob(button.dataset.jobId || "");
      } catch (error) {
        setDashboardFeedback(error.message || "Failed to delete job.", "error");
      }
    });
  });
  const deleteAllButton = document.querySelector("#delete-all-jobs");
  deleteAllButton?.addEventListener("click", async () => {
    try {
      await handleDeleteAllJobs();
    } catch (error) {
      setDashboardFeedback(error.message || "Failed to delete jobs.", "error");
    }
  });
}

async function initIndexPage() {
  const form = document.querySelector("#create-form");
  if (!form) return;

  bindDashboardActions();
  bindPersonaManager();
  document.querySelectorAll(".mode-chip").forEach((chip) => {
    chip.addEventListener("click", () => syncModePicker(chip.dataset.mode || "quality"));
  });
  document.querySelector("#voice-host-a-preview")?.addEventListener("click", () => {
    previewPersona("host_a").catch(() => {});
  });
  document.querySelector("#voice-host-b-preview")?.addEventListener("click", () => {
    previewPersona("host_b").catch(() => {});
  });

  loadPersonas()
    .then(() => {
      updateCreateSubmitState();
    })
    .catch((error) => {
      setCreateError(error.message || "Persona library failed to load.");
      setPersonaCreateFeedback(error.message || "Persona library failed to load.", "danger");
    });

  fetchJson("/health")
    .then((health) => {
      healthState = health;
      renderHealth(health);
      updateCreateSubmitState();
    })
    .catch((error) => {
      renderHealth({
        fixture_mode: false,
        live_ready: false,
        live_failure_detail: `Readiness check failed: ${error.message}`,
        quality_generation_ready: false,
        fast_generation_ready: false,
        database_ready: false,
        ffmpeg_ready: false,
        quality_text_ready: false,
        quality_tts_ready: false,
        fast_text_ready: false,
        fallback_tts_ready: false,
        persona_library_ready: false,
        certified_persona_count: 0,
        wikipedia_ready: false,
        youtube_ready: false,
        ytdlp_ready: false,
        node_ready: false,
        job_count: 0,
        text_runtime: "unknown",
        checks: [],
      });
      updateCreateSubmitState();
    });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    setCreateError("");
    updateCreateSubmitState();
    const data = new FormData(form);
    const payload = Object.fromEntries(data.entries());
    payload.target_length_min = Number(payload.target_length_min);
    const blockers = buildCreateBlockers();
    if (blockers.length) {
      setCreateError(blockers[0]);
      return;
    }
    try {
      setCreateLoading(true);
      const result = await fetchJson("/api/jobs", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      window.location.href = `/jobs/${result.job_id}`;
    } catch (error) {
      setCreateLoading(false);
      setCreateError(error.message || "Failed to create job.");
    }
  });

  updateCreateSubmitState();
}

async function refreshJobPage(jobId) {
  if (currentJobDeleted) return;
  const view = await fetchJson(`/api/jobs/${jobId}/view`);
  renderJobView(view, jobId);
}

async function initJobPage() {
  const jobId = document.body.dataset.jobId;
  if (!jobId) return;

  const editor = document.querySelector("#script-editor");
  editor?.addEventListener("input", () => {
    editorDirty = true;
  });

  await refreshJobPage(jobId);
  if (!isTerminalStatus(document.querySelector("#job-status")?.textContent?.split(" · ")[0])) {
    startJobPolling(jobId);
  }

  const saveButton = document.querySelector("#save-script");
  const rerenderButton = document.querySelector("#rerender-script");
  const deleteButton = document.querySelector("#delete-job");

  saveButton?.addEventListener("click", async () => {
    const turns = parseTurnBlock(editor.value);
    await fetchJson(`/api/jobs/${jobId}/script`, {
      method: "PUT",
      body: JSON.stringify({ turns }),
    });
    editorDirty = false;
    await refreshJobPage(jobId);
  });

  rerenderButton?.addEventListener("click", async () => {
    setJobBusyState("running · tts_render");
    startJobPolling(jobId);
    await fetchJson(`/api/jobs/${jobId}/rerender`, {
      method: "POST",
      body: JSON.stringify({}),
    });
    window.setTimeout(() => {
      refreshJobPage(jobId).catch(() => {});
    }, 300);
  });

  deleteButton?.addEventListener("click", async () => {
    try {
      await handleDeleteJob(jobId, { redirectOnSuccess: true });
    } catch (error) {
      window.alert(error.message || "Failed to delete job.");
    }
  });
}

initIndexPage();
initJobPage();
