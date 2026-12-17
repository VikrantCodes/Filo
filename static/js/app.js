/* ==========================================================================
   Filo — application
   One module, one state object, one navigation path. Every screen is
   rendered from the same data, so a route change can never leave two
   screens disagreeing about what is loaded.
   ========================================================================== */

"use strict";

(() => {
  /* ---------------------------------------------------------------- state */

  const state = {
    screen: "landing",
    workspaces: [],
    workspace: null,
    documents: [],
    attachments: [],
    models: [],
    model: null,
    supportedExtensions: [],
    supportedBasenames: [],
    connOk: false,
    indexTimer: null,
    indexSlug: null,
    abort: null,
    viewerDoc: null,
    viewerPage: 1,
    viewerHighlight: "",
    viewerGranularity: "page",
    findMatches: [],
    findIndex: 0,
    panelDoc: null,
    panelPage: 1,
    panelGranularity: "page",
    welcomeNode: null,
    rejectedCount: 0,
    targetWorkspace: null,
  };

  /* ------------------------------------------------------------- elements */

  const $ = (id) => document.getElementById(id);

  const el = {
    themeToggle: $("theme-toggle"),

    connStatus: $("conn-status"),
    landingExisting: $("landing-existing"),
    landingSubjectList: $("landing-subject-list"),
    landingCount: $("landing-workspace-count"),
    btnLandingStart: $("btn-landing-start"),
    btnLandingWorkspaces: $("btn-landing-workspaces"),

    inputWorkspaceName: $("input-workspace-name"),
    createTitle: $("create-title"),
    createLede: $("create-lede"),
    createNameHint: $("create-name-hint"),
    fileInput: $("file-input"),
    dropZone: $("drop-zone"),
    dzFeedback: $("dz-feedback"),
    attachTray: $("attach-tray"),
    footerNote: $("footer-note"),
    btnCreateNext: $("btn-create-next"),
    btnCreateBack: $("btn-create-back"),

    btnProcessingStart: $("btn-processing-start"),
    btnProcessingRetry: $("btn-processing-retry"),
    btnProcessingBack: $("btn-processing-back"),
    btnProcessingBack2: $("btn-processing-back2"),
    processingError: $("processing-error"),
    progressFill: $("progress-fill"),
    spinnerWrap: $("spinner-wrap"),
    processingTitle: $("processing-title"),
    stepNote: $("step-note"),
    checklist: $("checklist"),

    btnHubNew: $("btn-hub-new"),
    btnEmptyCreate: $("btn-empty-create"),
    workspaceGrid: $("workspace-grid"),
    hubEmpty: $("hub-empty"),
    hubStats: $("hub-stats"),

    btnDocsBack: $("btn-docs-back"),
    btnDocsAdd: $("btn-docs-add"),
    btnDocsReset: $("btn-docs-reset"),
    docsTitle: $("docs-title"),
    docsSub: $("docs-sub"),
    docsList: $("docs-list"),
    docsEmpty: $("docs-empty"),
    sumFiles: $("sum-files"),
    sumSections: $("sum-sections"),
    sumChunks: $("sum-chunks"),
    sumChars: $("sum-chars"),
    sumBackend: $("sum-backend"),

    btnDocBack: $("btn-doc-back"),
    btnDocClose: $("btn-doc-close"),
    docViewTitle: $("doc-view-title"),
    docViewSub: $("doc-view-sub"),
    docViewKind: $("doc-view-kind"),
    docViewSummary: $("doc-view-summary"),
    docViewFileList: $("viewer-file-list"),
    docViewPageList: $("viewer-page-list"),
    docViewCanvas: $("doc-view-canvas"),
    docViewEmpty: $("doc-view-empty"),
    docViewFindInput: $("doc-view-find-input"),
    docViewFindCount: $("doc-view-find-count"),
    docViewFindPrev: $("doc-view-find-prev"),
    docViewFindNext: $("doc-view-find-next"),
    docViewGranularity: $("doc-view-granularity"),
    docViewModes: $("doc-view-modes"),
    pageNav: $("page-nav"),
    pageNavLabel: $("page-nav-label"),
    btnPagePrev: $("btn-page-prev"),
    btnPageNext: $("btn-page-next"),
    docStatPages: $("doc-stat-pages"),
    docStatChunks: $("doc-stat-chunks"),
    docStatChars: $("doc-stat-chars"),

    btnChatBack: $("btn-chat-back"),
    btnChatDocs: $("btn-chat-docs"),
    btnChatDocsClose: $("btn-chat-docs-close"),
    btnChatDocsManage: $("btn-chat-docs-manage"),
    btnChatClear: $("btn-chat-clear"),
    chatDocsDrawer: $("chat-docs-drawer"),
    chatDocsList: $("chat-docs-list"),
    chatSubjectBadge: $("chat-subject-badge"),
    chatConn: $("chat-conn"),
    chatMessages: $("chat-messages"),
    formChat: $("form-chat"),
    inputChat: $("input-chat"),
    btnChatSend: $("btn-chat-send"),
    selectModel: $("select-model"),

    chatDocPanel: $("chat-doc-panel"),
    chatDocPanelTitle: $("chat-doc-panel-title"),
    chatDocPanelSub: $("chat-doc-panel-sub"),
    chatDocPanelPages: $("chat-doc-panel-pages"),
    chatDocPanelCanvas: $("chat-doc-panel-canvas"),
    chatDocPanelGranularity: $("chat-doc-panel-granularity"),
    chatDocPanelModes: $("chat-doc-panel-modes"),
    chatPanelNav: $("chat-panel-nav"),
    chatPanelNavLabel: $("panel-nav-label"),
    btnPanelPrev: $("btn-panel-prev"),
    btnPanelNext: $("btn-panel-next"),
    btnChatDocPanelClose: $("btn-chat-doc-panel-close"),
    btnChatDocPanelFull: $("btn-chat-doc-panel-full"),
  };

  /* ---------------------------------------------------------------- theme */

  function currentTheme() {
    return document.documentElement.getAttribute("data-theme") || "light";
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    try {
      localStorage.setItem("filo-theme", theme);
    } catch (err) {
      /* private mode — the theme simply will not persist */
    }
    if (el.themeToggle) {
      const label = el.themeToggle.querySelector(".theme-toggle-label");
      if (label) label.textContent = theme === "dark" ? "Dark" : "Light";
      el.themeToggle.setAttribute("aria-pressed", theme === "dark" ? "true" : "false");
    }
  }

  function toggleTheme() {
    applyTheme(currentTheme() === "dark" ? "light" : "dark");
  }

  /** Keep the theme switch inside the active screen's header. */
  function mountThemeToggle(screenId) {
    const screen = Routes.screens[screenId];
    if (!el.themeToggle || !screen) return;

    // Point the skip link at the main region of the visible screen.
    const skip = document.querySelector(".skip-link");
    const main = screen.querySelector("main[id]");
    if (skip && main) skip.setAttribute("href", `#${main.id}`);

    const host = screen.querySelector(".app-header-actions");
    if (!host) return;
    if (el.themeToggle.parentElement !== host) host.appendChild(el.themeToggle);
    el.themeToggle.classList.remove("is-floating");
  }

  /* ----------------------------------------------------------- navigation */

  const navigate = (path) => Routes.go(path);

  /* ------------------------------------------------------------ utilities */

  const fmt = {
    number: UI.formatNumber,
    bytes: UI.formatBytes,
    date: UI.formatDate,
    time: UI.formatTime,
    relative: UI.relativeDate,
    plural: UI.plural,
  };

  function initials(text) {
    const words = String(text || "").trim().split(/\s+/).filter(Boolean);
    if (!words.length) return "?";
    if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
    return (words[0][0] + words[1][0]).toUpperCase();
  }

  function currentSlug() {
    return state.workspace ? state.workspace.slug : null;
  }

  /* ------------------------------------------------------ text highlighting */

  /** Collapse whitespace while keeping a map back to the original offsets. */
  function normalizeWithMap(text) {
    let out = "";
    const map = [];
    let prevSpace = false;
    for (let i = 0; i < text.length; i += 1) {
      const ch = text[i];
      if (/\s/.test(ch)) {
        if (prevSpace) continue;
        out += " ";
        map.push(i);
        prevSpace = true;
      } else {
        out += ch;
        map.push(i);
        prevSpace = false;
      }
    }
    return { text: out, map };
  }

  /**
   * Find where a citation excerpt sits inside a page of text.
   *
   * The whole excerpt is tried first. Only if it cannot be found do we fall
   * back to shorter leading clauses, so a citation still lands on the right
   * paragraph when the excerpt was trimmed or re-flowed during chunking.
   * The length of the match is returned so the best candidate can win.
   */
  function locateSpan(pageText, excerpt) {
    if (!pageText || !excerpt) return null;
    const hay = normalizeWithMap(pageText);
    const needle = normalizeWithMap(excerpt).text.trim().toLowerCase();
    if (!needle) return null;
    const flat = hay.text.toLowerCase();

    const candidates = [needle];
    const sentence = needle.split(/(?<=[.!?])\s/)[0];
    if (sentence.length > 12) candidates.push(sentence);
    const clause = needle.split(/[,;:]/)[0];
    if (clause.length > 12) candidates.push(clause);
    for (let len = 140; len >= 24; len -= 24) {
      if (needle.length > len) candidates.push(needle.slice(0, len));
    }

    let best = null;
    for (const candidate of candidates) {
      const index = flat.indexOf(candidate);
      if (index === -1) continue;
      const start = hay.map[index];
      const endIndex = Math.min(index + candidate.length - 1, hay.map.length - 1);
      const end = hay.map[endIndex] + 1;
      if (end > start && (!best || candidate.length > best.length)) {
        best = { start, end, length: candidate.length };
      }
      // The full excerpt matched: nothing shorter can beat it.
      if (candidate === needle) break;
    }
    return best;
  }

  /**
   * Pick the single best page for a citation across a whole document.
   * The page carrying the longest matching passage wins, so the highlight
   * lands on the exact place the answer came from rather than on every
   * page that happens to share a word.
   */
  function locateBestPage(pages, excerpt) {
    if (!pages || !pages.length || !excerpt) return null;
    let best = null;
    for (const page of pages) {
      const span = locateSpan(page.text || "", excerpt);
      if (!span) continue;
      if (!best || span.length > best.length) {
        best = { page: page.number, ...span };
      }
    }
    return best;
  }

  /** Every occurrence of a search term, with offsets. */
  function findAll(text, term) {
    const hits = [];
    if (!text || !term) return hits;
    const hay = normalizeWithMap(text);
    const needle = normalizeWithMap(term).text.trim().toLowerCase();
    if (!needle) return hits;
    const flat = hay.text.toLowerCase();
    let from = 0;
    for (;;) {
      const index = flat.indexOf(needle, from);
      if (index === -1) break;
      const start = hay.map[index];
      const endIndex = Math.min(index + needle.length - 1, hay.map.length - 1);
      hits.push({ start, end: hay.map[endIndex] + 1 });
      from = index + needle.length;
    }
    return hits;
  }

  /**
   * Split a page into segments for the chosen granularity, keeping the
   * original offsets so a highlight can be placed precisely.
   */
  function splitSegments(text, granularity) {
    if (!text) return [];
    const push = (type, start, end) => {
      const slice = text.slice(start, end);
      if (slice.trim()) segments.push({ type, start, end, text: slice });
    };
    const segments = [];

    if (granularity === "page") {
      push("page", 0, text.length);
      return segments;
    }

    if (granularity === "paragraph") {
      const re = /\n\s*\n/g;
      let last = 0;
      let match;
      while ((match = re.exec(text)) !== null) {
        push("paragraph", last, match.index);
        last = match.index + match[0].length;
      }
      push("paragraph", last, text.length);
      return segments;
    }

    if (granularity === "line") {
      let last = 0;
      text.split("\n").forEach((_line, index, lines) => {
        const end = index === lines.length - 1 ? text.length : last + _line.length + 1;
        push("line", last, Math.min(end, text.length));
        last = end;
      });
      return segments;
    }

    if (granularity === "sentence") {
      const re = /[^.!?\n]+[.!?]*\n?/g;
      let match;
      while ((match = re.exec(text)) !== null) {
        push("sentence", match.index, match.index + match[0].length);
      }
      return segments;
    }

    // Phrase: split on clause punctuation, keeping clauses intact.
    const re = /[^,;:\n]+[,;:\n]?/g;
    let match;
    while ((match = re.exec(text)) !== null) {
      push("phrase", match.index, match.index + match[0].length);
    }
    return segments;
  }

  /** Render segments, wrapping any overlap with the highlight span. */
  function renderSegments(text, granularity, span) {
    const segments = splitSegments(text, granularity);
    if (!segments.length) return "";
    return segments
      .map((seg) => {
        let html;
        if (span) {
          const from = Math.max(span.start, seg.start);
          const to = Math.min(span.end, seg.end);
          if (to > from) {
            html =
              UI.escapeHtml(text.slice(seg.start, from)) +
              `<mark class="cite-highlight">${UI.escapeHtml(text.slice(from, to))}</mark>` +
              UI.escapeHtml(text.slice(to, seg.end));
          } else {
            html = UI.escapeHtml(seg.text);
          }
        } else {
          html = UI.escapeHtml(seg.text);
        }
        return `<div class="seg seg-${seg.type}" data-start="${seg.start}">${html}</div>`;
      })
      .join("");
  }

  /* ====================================================================== */
  /* Landing                                                                 */
  /* ====================================================================== */

  async function loadWorkspaces() {
    try {
      const data = await Api.workspaces();
      state.workspaces = (data && data.workspaces) || [];
    } catch (err) {
      state.workspaces = [];
      if (el.hubEmpty) {
        el.hubEmpty.style.display = "block";
        el.hubEmpty.innerHTML =
          '<span class="empty-icon" aria-hidden="true">!</span>' +
          "<p>Could not reach the Filo backend.</p>";
      }
      return;
    }
    renderSubjectRail();
    renderHub();
  }

  function renderSubjectRail() {
    if (!el.landingExisting || !el.landingSubjectList) return;
    el.landingSubjectList.innerHTML = "";
    const count = state.workspaces.length;

    if (el.landingCount) {
      el.landingCount.textContent = `${fmt.number(count)} subject${count === 1 ? "" : "s"}`;
    }

    if (count === 0) {
      el.landingExisting.hidden = true;
      return;
    }
    el.landingExisting.hidden = false;

    state.workspaces.forEach((ws) => {
      const link = document.createElement("a");
      link.className = "landing-subject";
      link.href = `/chat?slug=${encodeURIComponent(ws.slug)}`;
      link.textContent = ws.subject_name || ws.slug;
      link.addEventListener("click", (event) => {
        event.preventDefault();
        state.workspace = ws;
        navigate(`/chat?slug=${encodeURIComponent(ws.slug)}`);
      });
      el.landingSubjectList.appendChild(link);
    });
  }

  /* ====================================================================== */
  /* Create — the attachment tray                                            */
  /* ====================================================================== */

  function fileKind(name) {
    const base = String(name || "").toLowerCase();
    const dot = base.lastIndexOf(".");
    const ext = dot > 0 ? base.slice(dot) : "";
    if (ext === ".pdf") return "pdf";
    if (ext === ".docx") return "word";
    if (ext === ".pptx") return "slides";
    if (ext === ".xlsx" || ext === ".csv" || ext === ".tsv") return "sheet";
    if ([".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp"].includes(ext)) {
      return "image";
    }
    if (ext === ".epub") return "ebook";
    if (ext === ".ipynb") return "notebook";
    if (ext === ".html" || ext === ".htm") return "web";
    return "text";
  }

  function isSupported(name) {
    const base = String(name || "").toLowerCase();
    const dot = base.lastIndexOf(".");
    const ext = dot > 0 ? base.slice(dot) : "";
    if (!state.supportedExtensions.length) return true;
    if (state.supportedExtensions.includes(ext)) return true;
    const stem = base.replace(/^\.+/, "");
    return state.supportedBasenames.some(
      (candidate) => candidate.replace(/^\.+/, "").toLowerCase() === stem
    );
  }

  function addAttachments(files) {
    const rejected = [];
    files.forEach((file) => {
      if (!isSupported(file.name)) {
        rejected.push(file.name);
        return;
      }
      const duplicate = state.attachments.some(
        (item) => item.file.name === file.name && item.file.size === file.size
      );
      if (duplicate) return;
      state.attachments.push({
        file,
        name: file.name,
        size: file.size,
        kind: fileKind(file.name),
      });
    });

    state.rejectedCount = rejected.length;
    renderAttachmentTray();
  }

  function renderAttachmentTray() {
    if (!el.attachTray) return;
    el.attachTray.innerHTML = "";

    state.attachments.forEach((item, index) => {
      const chip = document.createElement("li");
      chip.className = "attach-chip";
      chip.innerHTML =
        UI.kindBadge(item.kind) +
        `<span class="attach-name" title="${UI.escapeAttr(item.name)}">${UI.escapeHtml(item.name)}</span>` +
        `<span class="attach-size">${UI.formatBytes(item.size)}</span>` +
        `<button class="attach-remove" type="button" aria-label="Remove ${UI.escapeAttr(item.name)}">&times;</button>`;

      chip.querySelector(".attach-remove").addEventListener("click", () => {
        state.attachments.splice(index, 1);
        renderAttachmentTray();
      });
      el.attachTray.appendChild(chip);
    });

    const count = state.attachments.length;
    const names = state.attachments.map((item) => item.name).join(", ");

    if (el.footerNote) {
      el.footerNote.textContent = count
        ? `${fmt.plural(count, "file")} ready`
        : "No files attached";
    }
    if (el.dzFeedback) {
      const skipped = state.rejectedCount
        ? `Skipped ${state.rejectedCount} unsupported file(s). `
        : "";
      el.dzFeedback.textContent = count ? `${skipped}Attached: ${names}` : skipped;
      el.dzFeedback.className = `dz-feedback${
        state.rejectedCount ? " is-warning" : ""
      }`;
    }
    el.btnCreateNext.disabled = count === 0 || !el.inputWorkspaceName.value.trim();
  }

  async function submitCreate() {
    const name = el.inputWorkspaceName.value.trim();
    if (!name || !state.attachments.length) return;

    el.btnCreateNext.disabled = true;
    el.btnCreateNext.textContent = "Uploading…";

    try {
      const form = new FormData();
      state.attachments.forEach((item) => form.append("file", item.file));
      const target = state.targetWorkspace;
      if (target) {
        // Add mode: the files join the subject that is already there.
        form.append("slug", target.slug);
        form.append("subject_name", target.subject_name || name);
      } else {
        form.append("subject_name", name);
      }

      const data = await Api.upload(form);
      const uploads = data.uploads || (data.upload_id ? [data] : []);
      if (!uploads.length) {
        throw new Error(data.error || "No files were uploaded");
      }

      const slug = uploads[0].slug;
      state.workspace = { slug, subject_name: name };

      // Index every file in one batch so progress stays coherent.
      await Api.startIndex(
        slug,
        uploads.map((item) => item.upload_id)
      ).catch(() => {
        /* The polling screen surfaces any failure. */
      });

      state.attachments = [];
      el.btnCreateNext.textContent = "Index files";
      navigate("/processing");
    } catch (err) {
      el.btnCreateNext.textContent = "Index files";
      el.btnCreateNext.disabled = false;
      el.dzFeedback.textContent = err.message || "Something went wrong";
      el.dzFeedback.className = "dz-feedback is-error";
    }
  }

  /* ====================================================================== */
  /* Processing                                                               */
  /* ====================================================================== */

  const STEPS = ["extracting", "chunking", "preparing", "done"];

  function setStepState(step, value) {
    const node = document.getElementById(`step-${step}`);
    if (!node) return;
    node.classList.remove("is-active", "is-done", "is-error");
    const stateNode = node.querySelector(".step-state");
    if (value === "active") {
      node.classList.add("is-active");
      if (stateNode) stateNode.textContent = "working";
    } else if (value === "done") {
      node.classList.add("is-done");
      if (stateNode) stateNode.textContent = "done";
    } else if (value === "error") {
      node.classList.add("is-error");
      if (stateNode) stateNode.textContent = "failed";
    } else if (stateNode) {
      stateNode.textContent = "waiting";
    }
  }

  function setProgress(value) {
    const pct = Math.max(0, Math.min(100, Number(value) || 0));
    if (el.progressFill) {
      el.progressFill.style.width = `${pct}%`;
      el.progressFill.parentElement.setAttribute("aria-valuenow", String(pct));
    }
  }

  /** Drive the big indicator: spinning, ticked, or failed. */
  function setProcessingState(status) {
    const wrap = el.spinnerWrap;
    if (!wrap) return;
    wrap.classList.remove("is-done", "is-failed");
    if (status === "done") {
      wrap.classList.add("is-done");
    } else if (status === "error") {
      wrap.classList.add("is-failed");
    }
    if (el.processingTitle) {
      el.processingTitle.textContent =
        status === "done"
          ? "Your files are ready"
          : status === "error"
            ? "Indexing failed"
            : "Indexing your files";
    }
  }

  function resetProcessing() {
    STEPS.forEach((step) => setStepState(step, "waiting"));
    setProgress(0);
    setProcessingState("running");
    el.processingError.textContent = "";
    el.btnProcessingStart.disabled = true;
    el.btnProcessingStart.classList.add("is-hidden");
    el.btnProcessingRetry.classList.add("is-hidden");
    el.btnProcessingBack2.classList.add("is-hidden");
  }

  function applyIndexStatus(status) {
    const step = status.step || "extracting";
    const progress = status.progress || 0;
    setProgress(progress);

    const order = STEPS.indexOf(step);
    STEPS.forEach((name, index) => {
      if (status.status === "error") {
        setStepState(name, index === order ? "error" : index < order ? "done" : "waiting");
      } else if (index < order) {
        setStepState(name, "done");
      } else if (index === order) {
        setStepState(name, "active");
      } else {
        setStepState(name, "waiting");
      }
    });

    const total = status.files_total || 0;
    const done = status.files_done || 0;
    const current = status.current_file || "";

    if (status.status === "running") {
      if (total > 1) {
        el.stepNote.textContent = `Indexing ${done + 1} of ${total} — ${current}`;
      } else if (current) {
        el.stepNote.textContent = `Indexing ${current}`;
      } else {
        el.stepNote.textContent = "Indexing your files…";
      }
    } else if (status.status === "done") {
      const result = status.result || {};
      const files = result.files || 1;
      el.stepNote.textContent = `Indexed ${fmt.plural(files, "file")} — ${fmt.number(
        result.chunks || 0
      )} chunks ready.`;
      STEPS.forEach((name) => setStepState(name, "done"));
      setProgress(100);
      setProcessingState("done");
      el.btnProcessingStart.disabled = false;
      el.btnProcessingStart.classList.remove("is-hidden");
    } else if (status.status === "error") {
      el.stepNote.textContent = "Indexing failed.";
      el.processingError.textContent = status.error || "Indexing failed.";
      setProcessingState("error");
      el.btnProcessingRetry.classList.remove("is-hidden");
      el.btnProcessingBack2.classList.remove("is-hidden");
    }
  }

  function startPolling(slug) {
    clearInterval(state.indexTimer);
    state.indexTimer = setInterval(async () => {
      try {
        const status = await Api.indexStatus(slug);
        applyIndexStatus(status);
        if (status.status === "done" || status.status === "error") {
          clearInterval(state.indexTimer);
          state.indexTimer = null;
        }
      } catch (err) {
        clearInterval(state.indexTimer);
        state.indexTimer = null;
        el.processingError.textContent = err.message;
        el.btnProcessingRetry.classList.remove("is-hidden");
        el.btnProcessingBack2.classList.remove("is-hidden");
      }
    }, 600);
  }

  async function recoverProcessing() {
    resetProcessing();
    const slug = state.indexSlug || currentSlug();
    if (slug) {
      state.indexSlug = slug;
      try {
        const status = await Api.indexStatus(slug);
        if (status.status === "running") {
          startPolling(slug);
          return;
        }
        if (status.status === "done" || status.status === "error") {
          applyIndexStatus(status);
          return;
        }
      } catch (err) {
        /* fall through to the idle state */
      }
    }
    try {
      const status = await Api.recentIndexStatus();
      if (status.status === "done" || status.status === "error") {
        applyIndexStatus(status);
        return;
      }
      if (status.slug) {
        state.indexSlug = status.slug;
        startPolling(status.slug);
        return;
      }
    } catch (err) {
      /* no job on record */
    }
    el.stepNote.textContent = "Nothing is being indexed right now.";
    setProcessingState("idle");
    el.btnProcessingBack2.classList.remove("is-hidden");
  }

  /* ====================================================================== */
  /* Hub                                                                      */
  /* ====================================================================== */

  function renderHub() {
    const list = state.workspaces || [];
    const totalFiles = list.reduce(
      (sum, ws) => sum + ((ws.documents && ws.documents.length) || 0),
      0
    );

    if (el.hubStats) {
      el.hubStats.innerHTML =
        `<span class="hub-stat"><strong>${fmt.number(list.length)}</strong> ${
          list.length === 1 ? "Subject" : "Subjects"
        }</span>` +
        `<span class="hub-stat"><strong>${fmt.number(totalFiles)}</strong> ${
          totalFiles === 1 ? "File" : "Files"
        }</span>`;
    }

    if (el.workspaceGrid) el.workspaceGrid.innerHTML = "";
    if (!list.length) {
      el.hubEmpty.style.display = "block";
      el.hubEmpty.innerHTML =
        '<span class="empty-icon" aria-hidden="true">' +
        '<svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" ' +
        'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">' +
        '<path d="M4 5.5A1.5 1.5 0 0 1 5.5 4H9l2 2.5h7.5A1.5 1.5 0 0 1 20 8v10a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 18z" />' +
        "</svg></span><p>No subjects yet.</p>" +
        '<button class="btn btn-primary btn-sm" id="btn-empty-create" type="button">' +
        "Create your first subject</button>";
      const button = el.hubEmpty.querySelector("#btn-empty-create");
      if (button) button.addEventListener("click", () => navigate("/create"));
      return;
    }

    el.hubEmpty.style.display = "none";

    list.forEach((ws) => {
      const card = document.createElement("article");
      card.className = "workspace-card";
      card.tabIndex = 0;
      card.setAttribute("role", "button");

      const files = (ws.documents && ws.documents.length) || 0;
      const updated = ws.created_at ? fmt.relative(ws.created_at) : "";

      card.innerHTML =
        `<span class="card-abbr">${UI.escapeHtml(initials(ws.subject_name || ws.slug))}</span>` +
        `<span class="card-name">${UI.escapeHtml(ws.subject_name || ws.slug)}</span>` +
        `<span class="card-meta">${fmt.plural(files, "file")}</span>` +
        (updated ? `<span class="card-time">${UI.escapeHtml(updated)}</span>` : "") +
        '<button class="card-delete" type="button" aria-label="Delete subject">&times;</button>';

      const open = () => {
        state.workspace = ws;
        navigate(`/chat?slug=${encodeURIComponent(ws.slug)}`);
      };
      card.addEventListener("click", (event) => {
        if (event.target.closest(".card-delete")) return;
        open();
      });
      card.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          open();
        }
      });
      card.querySelector(".card-delete").addEventListener("click", (event) => {
        event.stopPropagation();
        deleteSubject(ws);
      });

      el.workspaceGrid.appendChild(card);
    });
  }

  async function deleteSubject(ws) {
    const label = ws.subject_name || ws.slug;
    const ok = await UI.confirmDialog({
      title: `Delete "${label}"?`,
      body: "Every indexed file and the chat history for this subject will be removed.",
      confirmLabel: "Delete subject",
    });
    if (!ok) return;
    try {
      await Api.deleteWorkspace(ws.slug);
      state.workspaces = state.workspaces.filter((item) => item.slug !== ws.slug);
      renderSubjectRail();
      renderHub();
      UI.toast(`Deleted "${label}".`, "success");
    } catch (err) {
      UI.toast(err.message, "error");
    }
  }

  /* ====================================================================== */
  /* Documents — the file manager                                             */
  /* ====================================================================== */

  async function loadDocuments(slug) {
    try {
      const data = await Api.documents(slug);
      state.documents = (data && data.documents) || [];
      renderDocuments(data || {});
      return data || {};
    } catch (err) {
      state.documents = [];
      renderDocuments({});
      return {};
    }
  }

  function renderDocuments(data) {
    const docs = state.documents || [];

    if (el.sumFiles) el.sumFiles.textContent = fmt.number(docs.length);
    if (el.sumSections) el.sumSections.textContent = fmt.number(data.total_pages || 0);
    if (el.sumChunks) el.sumChunks.textContent = fmt.number(data.total_chunks || 0);
    if (el.sumChars) el.sumChars.textContent = fmt.number(data.total_characters || 0);
    if (el.sumBackend) {
      const backend = data.embedding_backend || "";
      el.sumBackend.textContent =
        backend === "ollama" ? "Ollama" : backend === "tfidf" ? "TF-IDF" : "—";
    }

    if (el.docsTitle) {
      const subject = state.workspace ? state.workspace.subject_name : "";
      el.docsTitle.textContent = subject ? `${subject} — files` : "Files";
    }
    if (el.docsSub) {
      el.docsSub.textContent = docs.length
        ? `${fmt.plural(docs.length, "file")} indexed and searchable.`
        : "Nothing has been indexed for this subject yet.";
    }

    if (el.docsList) {
      el.docsList.innerHTML = "";
      docs.forEach((doc) => el.docsList.appendChild(fileCard(doc)));
    }

    // The empty state is shown only when there are genuinely no files.
    if (el.docsEmpty) {
      el.docsEmpty.style.display = docs.length === 0 ? "block" : "none";
      el.docsEmpty.classList.toggle("is-hidden", docs.length !== 0);
    }
  }

  function fileCard(doc) {
    const slug = currentSlug();
    const item = document.createElement("li");
    item.className = "file-card";
    item.dataset.docId = doc.id;

    const pages = doc.pages || 0;
    const chunks = doc.chunks || 0;
    const chars = doc.characters || 0;

    item.innerHTML =
      '<div class="file-card-head">' +
      UI.kindBadge(doc.kind) +
      `<button class="file-open" type="button" data-open>${UI.escapeHtml(
        doc.filename || "Untitled"
      )}</button>` +
      '<button class="file-remove" type="button" data-remove aria-label="Remove ' +
      UI.escapeAttr(doc.filename || "file") +
      '">&times;</button>' +
      "</div>" +
      `<p class="file-card-meta">${UI.escapeHtml(doc.label || "")} · ${fmt.plural(
        pages,
        "page"
      )} · ${fmt.plural(chunks, "chunk")} · ${fmt.number(chars)} chars</p>` +
      (doc.uploaded_at
        ? `<p class="file-card-time">Indexed ${UI.escapeHtml(
            fmt.date(doc.uploaded_at)
          )}</p>`
        : "") +
      (doc.warnings && doc.warnings.length
        ? `<p class="file-card-warning">${UI.escapeHtml(doc.warnings.join(" "))}</p>`
        : "") +
      (doc.page_map && doc.page_map.length
        ? '<details class="file-pages"><summary>Page map</summary>' +
          doc.page_map
            .map(
              (page) =>
                `<button class="file-page" type="button" data-page="${page.number}">` +
                `<span class="file-page-num">${page.number}</span>` +
                `<span class="file-page-label">${UI.escapeHtml(page.label || "")}</span>` +
                `<span class="file-page-chunks">${page.chunks || 0}</span>` +
                "</button>"
            )
            .join("") +
          "</details>"
        : "");

    item.querySelector("[data-open]").addEventListener("click", () => {
      navigate(
        `/doc-viewer/${encodeURIComponent(slug)}/${encodeURIComponent(doc.id)}`
      );
    });
    item.querySelector("[data-remove]").addEventListener("click", (event) => {
      event.stopPropagation();
      removeDocument(doc);
    });
    item.querySelectorAll("[data-page]").forEach((button) => {
      button.addEventListener("click", (event) => {
        event.stopPropagation();
        navigate(
          `/doc-viewer/${encodeURIComponent(slug)}/${encodeURIComponent(
            doc.id
          )}?page=${encodeURIComponent(button.dataset.page)}`
        );
      });
    });

    return item;
  }

  async function removeDocument(doc) {
    const slug = currentSlug();
    if (!slug) return;
    const ok = await UI.confirmDialog({
      title: `Remove "${doc.filename}"?`,
      body: "Its extracted text, chunks and embeddings are deleted from this subject.",
      confirmLabel: "Remove file",
    });
    if (!ok) return;
    try {
      await Api.deleteDocument(slug, doc.id);
      await loadDocuments(slug);
      UI.toast(`Removed "${doc.filename}".`, "success");
    } catch (err) {
      UI.toast(err.message, "error");
    }
  }

  /* ====================================================================== */
  /* Document viewer                                                          */
  /* ====================================================================== */

  async function openViewer(slug, docId, query) {
    const data = await Api.documents(slug);
    state.documents = (data && data.documents) || [];

    const doc =
      state.documents.find((item) => item.id === docId) ||
      state.documents.find((item) => item.filename === docId);
    if (!doc) {
      UI.toast("That file is no longer in this subject.", "error");
      return;
    }

    state.viewerDoc = doc;
    state.viewerHighlight = query ? query.get("highlight") || "" : "";
    state.viewerGranularity = state.viewerGranularity || "page";
    state.viewerMode = state.viewerMode || "scroll";
    syncModeSwitch(el.docViewModes, state.viewerMode);
    const requestedPage = query ? parseInt(query.get("page"), 10) : NaN;
    state.viewerPage = Number.isFinite(requestedPage) ? requestedPage : 1;

    renderViewer();
  }

  function renderViewer() {
    const doc = state.viewerDoc;
    if (!doc) return;

    el.docViewTitle.textContent = doc.filename || "Document";
    el.docViewSub.textContent = `${doc.label || ""} · ${fmt.plural(
      doc.pages || 0,
      "page"
    )} · ${fmt.plural(doc.chunks || 0, "chunk")}`;
    el.docViewKind.textContent = (doc.kind || "text").toUpperCase();
    el.docViewKind.className = `kind-badge kind-${doc.kind || "text"}`;

    el.docStatPages.textContent = fmt.number(doc.pages || 0);
    el.docStatChunks.textContent = fmt.number(doc.chunks || 0);
    el.docStatChars.textContent = fmt.number(doc.characters || 0);

    renderViewerFileRail();
    renderViewerPageRail();
    renderViewerPage();
  }

  function renderViewerFileRail() {
    if (!el.docViewFileList) return;
    el.docViewFileList.innerHTML = "";
    state.documents.forEach((doc) => {
      const button = document.createElement("li");
      const active = state.viewerDoc && doc.id === state.viewerDoc.id;
      button.className = `rail-file${active ? " is-active" : ""}`;
      button.innerHTML =
        UI.kindBadge(doc.kind) +
        `<span class="rail-file-name">${UI.escapeHtml(doc.filename || "")}</span>` +
        `<span class="rail-file-pages">${doc.pages || 0}</span>`;
      button.addEventListener("click", () => {
        navigate(
          `/doc-viewer/${encodeURIComponent(currentSlug())}/${encodeURIComponent(doc.id)}`
        );
      });
      el.docViewFileList.appendChild(button);
    });
  }

  function renderViewerPageRail() {
    if (!el.docViewPageList) return;
    el.docViewPageList.innerHTML = "";
    const pages = (state.viewerDoc && state.viewerDoc.page_map) || [];
    pages.forEach((page) => {
      const button = document.createElement("li");
      const active = Number(page.number) === Number(state.viewerPage);
      button.className = `rail-page${active ? " is-active" : ""}`;
      button.innerHTML =
        `<span class="rail-page-num">${page.number}</span>` +
        `<span class="rail-page-label">${UI.escapeHtml(page.label || "")}</span>` +
        `<span class="rail-page-chunks">${page.chunks || 0}</span>`;
      button.addEventListener("click", () => {
        state.viewerPage = page.number;
        state.viewerHighlight = "";
        renderViewerPageRail();
        renderViewerPage();
      });
      el.docViewPageList.appendChild(button);
    });
  }

  /**
   * Render a document into a container.
   *
   * mode "scroll"  every page stacked, read top to bottom
   * mode "page"    one page at a time, with the page rail and arrows
   * mode "spread"  two pages side by side, like an open book
   */
  function renderDocument(container, doc, pageNum, mode, granularity, highlightText) {
    if (!container) return;
    const pages = doc.page_map || [];
    if (!pages.length) {
      container.innerHTML = '<p class="drawer-empty">No text available.</p>';
      return;
    }

    // The citation resolves to one page — the one carrying the longest
    // matching passage — so the mark never appears in several places.
    const best = highlightText ? locateBestPage(pages, highlightText) : null;

    const index = Math.max(
      0,
      Math.min(
        pages.findIndex((item) => Number(item.number) === Number(pageNum)),
        pages.length - 1
      )
    );

    let shown;
    if (mode === "spread") {
      shown = [pages[index], pages[index + 1]].filter(Boolean);
    } else if (mode === "page") {
      shown = [pages[index]];
    } else {
      shown = pages;
    }

    const articles = shown
      .map((page) => {
        const text = page.text || "";
        const isBest = best && Number(best.page) === Number(page.number);
        const span = isBest ? { start: best.start, end: best.end } : null;
        const body = renderSegments(text, granularity, span);
        return (
          `<article class="reader-page" data-page="${page.number}">` +
          `<div class="reader-page-head">` +
          `<h2 class="reader-page-title">${UI.escapeHtml(
            page.label || `Page ${page.number}`
          )}</h2>` +
          `<span class="reader-page-meta">${fmt.plural(
            page.chunks || 0,
            "chunk"
          )} · ${fmt.number(page.characters || 0)} chars</span>` +
          `</div>` +
          `<div class="reader-page-body">${body}</div>` +
          `</article>`
        );
      })
      .join("");

    container.innerHTML =
      mode === "spread" ? `<div class="reader-spread">${articles}</div>` : articles;

    // Bring the marked passage into view.
    if (highlightText) {
      requestAnimationFrame(() => {
        const mark = container.querySelector(".cite-highlight");
        if (mark) mark.scrollIntoView({ behavior: "smooth", block: "center" });
      });
    }
  }

  function renderViewerPage() {
    const doc = state.viewerDoc;
    if (!doc || !el.docViewCanvas) return;
    const pages = doc.page_map || [];

    if (!pages.length) {
      el.docViewCanvas.innerHTML = "";
      el.docViewEmpty.classList.remove("is-hidden");
      el.docViewEmpty.style.display = "block";
      return;
    }
    el.docViewEmpty.style.display = "none";
    el.docViewEmpty.classList.add("is-hidden");

    renderDocument(
      el.docViewCanvas,
      doc,
      state.viewerPage,
      state.viewerMode,
      state.viewerGranularity,
      state.viewerHighlight
    );

    // Page arrows only make sense when a single page is in view.
    const paged = state.viewerMode !== "scroll";
    if (el.pageNav) el.pageNav.hidden = !paged;
    if (el.pageNavLabel) {
      el.pageNavLabel.textContent = `Page ${state.viewerPage} / ${pages.length}`;
    }
    if (el.btnPagePrev) el.btnPagePrev.disabled = state.viewerPage <= 1;
    if (el.btnPageNext) {
      el.btnPageNext.disabled =
        state.viewerMode === "spread"
          ? state.viewerPage >= pages.length - 1
          : state.viewerPage >= pages.length;
    }

    updateFindCount();
  }

  function updateFindCount(count) {
    if (!el.docViewFindCount) return;
    const total = count !== undefined ? count : state.findMatches.length;
    if (!total) {
      el.docViewFindCount.textContent = "0 / 0";
      return;
    }
    el.docViewFindCount.textContent = `${state.findIndex + 1} / ${total}`;
  }

  function runFind(term) {
    const doc = state.viewerDoc;
    if (!doc || !el.docViewCanvas) return;
    const pages = doc.page_map || [];
    const needle = String(term || "").trim();

    if (!needle) {
      state.findMatches = [];
      state.findIndex = 0;
      renderViewerPage();
      return;
    }

    // Search the whole document so matches can be listed across pages.
    const hits = [];
    pages.forEach((page) => {
      findAll(page.text || "", needle).forEach((span) => {
        hits.push({ page: page.number, ...span });
      });
    });
    state.findMatches = hits;
    state.findIndex = 0;

    // Show the page holding the first hit.
    if (hits.length) {
      state.viewerPage = hits[0].page;
      state.viewerHighlight = needle;
      renderViewerPageRail();
      renderViewerPage();
    } else {
      updateFindCount(0);
    }
  }

  function jumpFind(direction) {
    if (!state.findMatches.length) return;
    state.findIndex =
      (state.findIndex + direction + state.findMatches.length) %
      state.findMatches.length;
    const hit = state.findMatches[state.findIndex];
    state.viewerPage = hit.page;
    state.viewerHighlight = el.docViewFindInput.value.trim();
    renderViewerPageRail();
    renderViewerPage();
    requestAnimationFrame(() => {
      const marks = el.docViewCanvas.querySelectorAll(".cite-highlight");
      if (marks.length) {
        marks.forEach((mark) => mark.classList.remove("is-current"));
        marks[state.findIndex % marks.length].classList.add("is-current");
      }
      updateFindCount();
    });
  }

  /* ====================================================================== */
  /* Chat                                                                     */
  /* ====================================================================== */

  function welcomeMessage(subject) {
    const wrap = document.createElement("div");
    wrap.className = "msg msg-assistant msg-welcome";
    wrap.innerHTML =
      '<div class="msg-row">' +
      '<span class="avatar avatar-assistant" aria-hidden="true">F</span>' +
      '<div class="bubble bubble-assistant">' +
      `<p>I'm Filo — your offline study assistant.</p>` +
      `<p>Ask anything about the notes in <strong>${UI.escapeHtml(
        subject || "your subject"
      )}</strong>. I answer only from what you uploaded, and I cite the source excerpt behind every reply.</p>` +
      "</div></div>";
    return wrap;
  }

  function appendMessage(role, text) {
    const wrap = document.createElement("div");
    wrap.className = `msg msg-${role}`;
    const isAssistant = role === "assistant";

    const row = document.createElement("div");
    row.className = "msg-row";
    row.innerHTML =
      `<span class="avatar avatar-${isAssistant ? "assistant" : "user"}" aria-hidden="true">${
        isAssistant ? "F" : "U"
      }</span>` +
      `<div class="bubble bubble-${isAssistant ? "assistant" : "user"}">${UI.renderMarkdown(
        isAssistant ? cleanAnswer(text) : text
      )}</div>`;
    wrap.appendChild(row);

    const meta = document.createElement("div");
    meta.className = "msg-meta";
    meta.innerHTML = `<span class="msg-time">${UI.formatTime()}</span>`;
    if (isAssistant) {
      const copy = document.createElement("button");
      copy.className = "msg-copy";
      copy.type = "button";
      copy.textContent = "Copy";
      copy.addEventListener("click", () => {
        const source = row.querySelector(".bubble").innerText || "";
        const done = () => {
          copy.textContent = "Copied";
          setTimeout(() => {
            copy.textContent = "Copy";
          }, 1500);
        };
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(source).then(done, done);
        } else {
          done();
        }
      });
      meta.appendChild(copy);
    }
    wrap.appendChild(meta);

    el.chatMessages.appendChild(wrap);
    scrollChatDown();
    return wrap;
  }

  /** Remove artifacts small models emit and normalise loose headings. */
  function cleanAnswer(text) {
    let out = text == null ? "" : String(text);
    out = out.replace(/^\s*\(\d+\s*[.)]\s*/, "");
    out = out.replace(/^\s*\[\d+\s*[.)]\s*/, "");
    out = out.replace(/^(\s*)\(\d+\)\s*/gm, "$1");
    out = out.replace(/^\s*\*\*([^*\n]+)\*\*\s*$/gm, "## $1");
    out = out.replace(/\n{3,}/g, "\n\n");
    return out.trim();
  }

  function updateAssistantBubble(wrap, text) {
    const bubble = wrap.querySelector(".bubble");
    bubble.innerHTML =
      UI.renderMarkdown(cleanAnswer(text)) + '<span class="stream-cursor"></span>';
    scrollChatDown();
  }

  function scrollChatDown() {
    if (el.chatMessages) el.chatMessages.scrollTop = el.chatMessages.scrollHeight;
  }

  /** Render the citation panel under an answer. */
  function attachSources(wrap, sources, query) {
    if (!wrap) return;
    let panel = wrap.querySelector(".msg-sources");
    if (!panel) {
      panel = document.createElement("details");
      panel.className = "msg-sources";
      wrap.appendChild(panel);
    }
    if (!sources || !sources.length) {
      panel.style.display = "none";
      return;
    }
    panel.style.display = "block";
    panel.innerHTML = "";

    // One citation per page — overlapping chunks would otherwise repeat.
    const byPage = new Map();
    sources.forEach((source) => {
      const key = `${source.document}|${source.page}`;
      const existing = byPage.get(key);
      if (!existing || (source.score || 0) > (existing.score || 0)) {
        byPage.set(key, source);
      }
    });
    const unique = [...byPage.values()];

    const summary = document.createElement("summary");
    summary.textContent = `${fmt.plural(unique.length, "source")} from your files`;
    panel.appendChild(summary);

    const list = document.createElement("ul");
    unique.forEach((source) => {
      const item = document.createElement("li");
      item.className = "source-item";

      const chip = document.createElement("button");
      chip.className = "src-chip";
      chip.type = "button";
      chip.textContent = `${source.document} · p. ${source.page}`;
      chip.title = "Preview this passage";
      // The citation opens the slide-over so the answer stays in view.
      chip.addEventListener("click", () => openCitationPanel(source));

      const score = document.createElement("span");
      score.className = "src-score";
      score.textContent = `· ${Math.round((source.score || 0) * 100)}% match`;

      const excerpt = document.createElement("div");
      excerpt.className = "src-excerpt";
      let text = String(source.text || "")
        .replace(/-\s+/g, "")
        .replace(/\s+/g, " ")
        .trim();
      if (text.length > 240) {
        const cut = text.lastIndexOf(" ", 240);
        text = text.slice(0, cut !== -1 ? cut : 240) + "…";
      }
      excerpt.textContent = text;

      item.appendChild(chip);
      item.appendChild(score);
      item.appendChild(excerpt);
      list.appendChild(item);
    });
    panel.appendChild(list);
    panel.open = true;
    scrollChatDown();
  }

  async function loadChat(slug) {
    const subject = state.workspace ? state.workspace.subject_name : "your subject";
    el.chatSubjectBadge.textContent = subject;
    el.inputChat.value = "";
    el.inputChat.disabled = false;
    el.btnChatSend.disabled = false;
    el.inputChat.placeholder = `Ask about ${subject}…`;
    el.chatMessages.innerHTML = "";
    state.welcomeNode = null;

    try {
      const data = await Api.conversation(slug);
      const messages = (data && data.messages) || [];
      let lastQuery = "";
      messages.forEach((message) => {
        if (message.role === "system") return;
        const wrap = appendMessage(message.role, message.content);
        if (message.role === "user") lastQuery = message.content;
        if (message.role === "assistant" && message.sources && message.sources.length) {
          attachSources(wrap, message.sources, lastQuery);
        }
      });
    } catch (err) {
      /* A missing history simply means a fresh conversation. */
    }

    // An empty transcript gets the welcome card; a real one does not.
    if (!el.chatMessages.querySelector(".msg:not(.msg-welcome)")) {
      state.welcomeNode = welcomeMessage(subject);
      el.chatMessages.appendChild(state.welcomeNode);
    }
    scrollChatDown();
  }

  async function sendChat(text) {
    const slug = currentSlug();
    if (!slug || !text.trim()) return;

    // The welcome card gives way as soon as the real conversation begins.
    if (state.welcomeNode && state.welcomeNode.parentElement) {
      state.welcomeNode.remove();
    }
    state.welcomeNode = null;

    appendMessage("user", text);
    const assistant = appendMessage("assistant", "");
    const bubble = assistant.querySelector(".bubble");

    // Show a breathing indicator until the model produces its first token.
    bubble.innerHTML =
      '<span class="thinking"><span></span><span></span><span></span>' +
      '<span class="thinking-label">Reading your files…</span></span>';

    state.abort = new AbortController();
    let streamed = "";
    let sources = [];
    let firstToken = false;

    try {
      const res = await fetch(`${Api.BASE}/api/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ slug, message: text, model: state.model || "" }),
        signal: state.abort.signal,
      });

      if (!res.ok || !res.body) {
        const payload = await res.json().catch(() => ({}));
        throw new Error(payload.error || "The model could not be reached.");
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const frames = buffer.split("\n\n");
        buffer = frames.pop() || "";

        for (const frame of frames) {
          const event = (frame.match(/^event:\s*(.+)$/m) || [])[1] || "";
          const dataLine = (frame.match(/^data:\s*(.+)$/m) || [])[1];
          if (!dataLine) continue;
          let payload;
          try {
            payload = JSON.parse(dataLine);
          } catch (err) {
            continue;
          }
          if (event === "sources") {
            sources = Array.isArray(payload) ? payload : [];
          } else if (event === "error") {
            throw new Error(payload.error || "The model stream failed.");
          } else if (event === "done") {
            /* The final frame; the answer is already streamed in. */
          } else if (payload && typeof payload.token === "string") {
            // Token frames carry no event name, only a token payload.
            if (!firstToken) {
              firstToken = true;
              bubble.innerHTML = "";
            }
            streamed += payload.token;
            updateAssistantBubble(assistant, streamed);
          }
        }
      }

      bubble.innerHTML = UI.renderMarkdown(cleanAnswer(streamed));
      attachSources(assistant, sources, text);
    } catch (err) {
      if (err.name === "AbortError") {
        bubble.innerHTML = streamed.trim()
          ? UI.renderMarkdown(cleanAnswer(streamed))
          : '<p class="stream-warning">The request was cancelled.</p>';
        return;
      }
      const partial = streamed.trim();
      if (!partial && !firstToken) bubble.innerHTML = "";
      bubble.innerHTML = partial
        ? UI.renderMarkdown(cleanAnswer(partial)) +
          `<p class="stream-warning">The answer was cut short — ${UI.escapeHtml(
            err.message
          )}.</p>`
        : `<p class="stream-warning">${UI.escapeHtml(
            err.message || "The model could not be reached."
          )}</p>`;
    }
  }

  /* ------------------------------------------------------- chat file drawer */

  async function loadDrawerFiles() {
    const slug = currentSlug();
    if (!el.chatDocsList) return;
    if (!slug) {
      el.chatDocsList.innerHTML = '<p class="drawer-empty">No subject selected.</p>';
      return;
    }
    el.chatDocsList.innerHTML = '<p class="drawer-empty">Loading…</p>';
    try {
      const data = await Api.documents(slug);
      const docs = (data && data.documents) || [];
      state.documents = docs;
      if (!docs.length) {
        el.chatDocsList.innerHTML = '<p class="drawer-empty">No files in this subject yet.</p>';
        return;
      }
      el.chatDocsList.innerHTML = "";
      docs.forEach((doc) => {
        const row = document.createElement("div");
        row.className = "drawer-file";
        row.innerHTML =
          UI.kindBadge(doc.kind) +
          `<button class="drawer-file-name" type="button">${UI.escapeHtml(
            doc.filename || ""
          )}</button>` +
          `<span class="drawer-file-meta">${doc.pages || 0}p</span>` +
          '<button class="drawer-file-remove" type="button" aria-label="Remove">&times;</button>';
        row.querySelector(".drawer-file-name").addEventListener("click", () => {
          navigate(
            `/doc-viewer/${encodeURIComponent(slug)}/${encodeURIComponent(doc.id)}`
          );
        });
        row.querySelector(".drawer-file-remove").addEventListener("click", () => {
          removeDocument(doc);
          loadDrawerFiles();
        });
        el.chatDocsList.appendChild(row);
      });
    } catch (err) {
      el.chatDocsList.innerHTML = '<p class="drawer-empty">Could not load files.</p>';
    }
  }

  async function toggleDrawer() {
    if (!el.chatDocsDrawer) return;
    if (!el.chatDocsDrawer.hidden) {
      el.chatDocsDrawer.hidden = true;
      return;
    }
    el.chatDocsDrawer.hidden = false;
    await loadDrawerFiles();
  }

  /** Keep a segmented control showing the active mode. */
  function syncModeSwitch(group, mode) {
    if (!group) return;
    group.querySelectorAll(".mode-btn").forEach((button) => {
      button.classList.toggle("is-active", button.dataset.mode === mode);
    });
  }

  /* ====================================================================== */
  /* Wiring                                                                   */
  /* ====================================================================== */

  function wire() {
    el.themeToggle.addEventListener("click", toggleTheme);

    /* --- landing --- */
    el.btnLandingStart.addEventListener("click", () => navigate("/create"));
    el.btnLandingWorkspaces.addEventListener("click", () => navigate("/hub"));

    /* --- create --- */
    el.inputWorkspaceName.addEventListener("input", () => {
      el.btnCreateNext.disabled =
        !state.attachments.length || !el.inputWorkspaceName.value.trim();
    });

    ["dragenter", "dragover"].forEach((name) =>
      el.dropZone.addEventListener(name, (event) => {
        event.preventDefault();
        el.dropZone.classList.add("is-over");
      })
    );
    ["dragleave", "drop"].forEach((name) =>
      el.dropZone.addEventListener(name, (event) => {
        event.preventDefault();
        el.dropZone.classList.remove("is-over");
      })
    );
    el.dropZone.addEventListener("drop", (event) => {
      const files = Array.from(event.dataTransfer.files || []);
      if (files.length) addAttachments(files);
    });
    el.dropZone.addEventListener("click", () => el.fileInput.click());
    el.dropZone.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        el.fileInput.click();
      }
    });
    el.fileInput.addEventListener("change", (event) => {
      const files = Array.from(event.target.files || []);
      if (files.length) addAttachments(files);
      event.target.value = "";
    });
    el.btnCreateNext.addEventListener("click", submitCreate);
    el.btnCreateBack.addEventListener("click", () => navigate("/"));

    /* --- processing --- */
    el.btnProcessingStart.addEventListener("click", () => {
      navigate(`/chat?slug=${encodeURIComponent(currentSlug() || "")}`);
    });
    el.btnProcessingRetry.addEventListener("click", () => navigate("/create"));
    el.btnProcessingBack.addEventListener("click", () => navigate("/hub"));
    el.btnProcessingBack2.addEventListener("click", () => navigate("/hub"));

    /* --- hub --- */
    el.btnHubNew.addEventListener("click", () => navigate("/create"));

    /* --- documents --- */
    el.btnDocsBack.addEventListener("click", () => navigate("/hub"));
    el.btnDocsAdd.addEventListener("click", () => {
      const slug = currentSlug();
      if (slug) navigate(`/create?slug=${encodeURIComponent(slug)}`);
      else navigate("/create");
    });
    el.btnDocsReset.addEventListener("click", async () => {
      const slug = currentSlug();
      const subject = state.workspace ? state.workspace.subject_name : "this subject";
      if (!slug) return;
      const ok = await UI.confirmDialog({
        title: `Reset "${subject}"?`,
        body: "Every file, its embeddings and the chat history will be removed.",
        confirmLabel: "Reset subject",
      });
      if (!ok) return;
      try {
        await Api.clearConversation(slug);
        const data = await Api.documents(slug);
        const docs = (data && data.documents) || [];
        for (const doc of docs) {
          await Api.deleteDocument(slug, doc.id);
        }
        await loadDocuments(slug);
        UI.toast("Subject reset.", "success");
      } catch (err) {
        UI.toast(err.message, "error");
      }
    });

    /* --- viewer --- */
    el.btnDocBack.addEventListener("click", () =>
      navigate(`/documents/${encodeURIComponent(currentSlug() || "")}`)
    );
    el.btnDocClose.addEventListener("click", () =>
      navigate(`/documents/${encodeURIComponent(currentSlug() || "")}`)
    );
    el.docViewFindInput.addEventListener("input", (event) => {
      runFind(event.target.value);
    });
    el.docViewFindPrev.addEventListener("click", () => jumpFind(-1));
    el.docViewFindNext.addEventListener("click", () => jumpFind(1));
    el.docViewGranularity.addEventListener("change", (event) => {
      state.viewerGranularity = event.target.value;
      state.panelGranularity = event.target.value;
      renderViewerPage();
      if (state.panelDoc) renderPanelPage();
    });

    // Reading mode: continuous scroll, one page, or a two-page spread.
    if (el.docViewModes) {
      el.docViewModes.addEventListener("click", (event) => {
        const button = event.target.closest(".mode-btn");
        if (!button) return;
        state.viewerMode = button.dataset.mode || "scroll";
        state.panelMode = state.viewerMode;
        syncModeSwitch(el.docViewModes, state.viewerMode);
        syncModeSwitch(el.chatDocPanelModes, state.panelMode);
        renderViewerPage();
        if (state.panelDoc) renderPanelPage();
      });
    }
    if (el.chatDocPanelModes) {
      el.chatDocPanelModes.addEventListener("click", (event) => {
        const button = event.target.closest(".mode-btn");
        if (!button) return;
        state.panelMode = button.dataset.mode || "scroll";
        state.viewerMode = state.panelMode;
        syncModeSwitch(el.chatDocPanelModes, state.panelMode);
        syncModeSwitch(el.docViewModes, state.viewerMode);
        renderPanelPage();
        if (state.viewerDoc) renderViewerPage();
      });
    }
    if (el.btnPagePrev) {
      el.btnPagePrev.addEventListener("click", () => {
        state.viewerPage = Math.max(1, state.viewerPage - 1);
        renderViewerPageRail();
        renderViewerPage();
      });
    }
    if (el.btnPageNext) {
      el.btnPageNext.addEventListener("click", () => {
        const total = (state.viewerDoc && state.viewerDoc.page_map) || [];
        const step = state.viewerMode === "spread" ? 2 : 1;
        state.viewerPage = Math.min(total.length, state.viewerPage + step);
        renderViewerPageRail();
        renderViewerPage();
      });
    }
    if (el.btnPanelPrev) {
      el.btnPanelPrev.addEventListener("click", () => {
        state.panelPage = Math.max(1, state.panelPage - 1);
        renderPanelPages();
        renderPanelPage();
      });
    }
    if (el.btnPanelNext) {
      el.btnPanelNext.addEventListener("click", () => {
        const total = (state.panelDoc && state.panelDoc.page_map) || [];
        const step = state.panelMode === "spread" ? 2 : 1;
        state.panelPage = Math.min(total.length, state.panelPage + step);
        renderPanelPages();
        renderPanelPage();
      });
    }

    /* --- chat --- */
    el.btnChatBack.addEventListener("click", () => navigate("/hub"));
    el.btnChatDocs.addEventListener("click", toggleDrawer);
    el.btnChatDocsClose.addEventListener("click", () => {
      el.chatDocsDrawer.hidden = true;
    });
    el.btnChatDocsManage.addEventListener("click", () =>
      navigate(`/documents/${encodeURIComponent(currentSlug() || "")}`)
    );
    el.btnChatClear.addEventListener("click", async () => {
      const slug = currentSlug();
      const subject = state.workspace ? state.workspace.subject_name : "this subject";
      if (!slug) return;
      const ok = await UI.confirmDialog({
        title: "Clear the chat session?",
        body: `Messages for "${subject}" are removed. Your files stay indexed.`,
        confirmLabel: "Clear session",
      });
      if (!ok) return;
      try {
        await Api.clearConversation(slug);
        await loadChat(slug);
        UI.toast("Session cleared.", "success");
      } catch (err) {
        UI.toast(err.message, "error");
      }
    });
    el.btnChatDocPanelClose.addEventListener("click", () => {
      el.chatDocPanel.hidden = true;
      document.body.classList.remove("has-doc-panel");
    });
    el.btnChatDocPanelFull.addEventListener("click", () => {
      const doc = state.panelDoc;
      const slug = currentSlug();
      if (!doc || !slug) return;
      const query = new URLSearchParams({
        page: String(state.panelPage),
        highlight: state.viewerHighlight || "",
      });
      navigate(`/doc-viewer/${encodeURIComponent(slug)}/${encodeURIComponent(doc.id)}?${query}`);
    });
    el.chatDocPanelGranularity.addEventListener("change", (event) => {
      state.panelGranularity = event.target.value;
      renderPanelPage();
    });
    el.selectModel.addEventListener("change", (event) => {
      state.model = event.target.value || null;
    });

    el.formChat.addEventListener("submit", (event) => {
      event.preventDefault();
      const text = el.inputChat.value.trim();
      if (!text) return;
      el.inputChat.value = "";
      sendChat(text);
    });

    /* Keyboard shortcuts. */
    document.addEventListener("keydown", (event) => {
      const typing = ["INPUT", "TEXTAREA", "SELECT"].includes(
        document.activeElement ? document.activeElement.tagName : ""
      );
      if (event.key === "/" && !typing) {
        event.preventDefault();
        if (state.screen === "chat") el.inputChat.focus();
      }
      if (event.key === "Escape" && document.activeElement === el.inputChat) {
        el.inputChat.blur();
      }
    });

    /* Code-block copy buttons are created at render time. */
    el.chatMessages.addEventListener("click", (event) => {
      const button = event.target.closest("[data-copy-code]");
      if (!button) return;
      const block = button.closest(".code-block");
      const source = block ? block.querySelector(".code-text").innerText : "";
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(source).then(
          () => {
            button.textContent = "Copied";
            setTimeout(() => {
              button.textContent = "Copy";
            }, 1500);
          },
          () => {}
        );
      }
    });
  }

  /* ------------------------------------------------ inline citation preview */

  function renderPanelPage() {
    const doc = state.panelDoc;
    if (!doc || !el.chatDocPanelCanvas) return;
    const pages = doc.page_map || [];

    renderDocument(
      el.chatDocPanelCanvas,
      doc,
      state.panelPage,
      state.panelMode,
      state.panelGranularity,
      state.viewerHighlight
    );

    const paged = state.panelMode !== "scroll";
    if (el.chatPanelNav) el.chatPanelNav.hidden = !paged;
    if (el.chatPanelNavLabel) {
      el.chatPanelNavLabel.textContent = `Page ${state.panelPage} / ${pages.length}`;
    }
    if (el.btnPanelPrev) el.btnPanelPrev.disabled = state.panelPage <= 1;
    if (el.btnPanelNext) {
      el.btnPanelNext.disabled =
        state.panelMode === "spread"
          ? state.panelPage >= pages.length - 1
          : state.panelPage >= pages.length;
    }
  }

  function renderPanelPages() {
    if (!el.chatDocPanelPages) return;
    el.chatDocPanelPages.innerHTML = "";
    const pages = (state.panelDoc && state.panelDoc.page_map) || [];
    pages.forEach((page) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = `panel-page${
        Number(page.number) === Number(state.panelPage) ? " is-active" : ""
      }`;
      button.textContent = page.number;
      button.title = page.label || `Page ${page.number}`;
      button.addEventListener("click", () => {
        state.panelPage = page.number;
        renderPanelPages();
        renderPanelPage();
      });
      el.chatDocPanelPages.appendChild(button);
    });
  }

  async function openCitationPanel(source) {
    const slug = currentSlug();
    if (!slug) return;
    try {
      const data = await Api.documents(slug);
      const docs = (data && data.documents) || [];
      state.documents = docs;
      const doc =
        docs.find((item) => item.filename === source.document) ||
        docs.find((item) => item.id === source.document);
      if (!doc) {
        UI.toast("That file is no longer in this subject.", "error");
        return;
      }
      state.panelDoc = doc;
      state.panelPage = source.page || 1;
      state.viewerHighlight = source.text || "";
      state.panelGranularity = state.viewerGranularity || "page";
      state.panelMode = state.viewerMode || "scroll";
      el.chatDocPanelTitle.textContent = doc.filename || "Document";
      el.chatDocPanelSub.textContent = `${doc.label || ""} · page ${state.panelPage}`;
      el.chatDocPanel.hidden = false;
      document.body.classList.add("has-doc-panel");
      syncModeSwitch(el.chatDocPanelModes, state.panelMode);
      renderPanelPages();
      renderPanelPage();
    } catch (err) {
      UI.toast(err.message, "error");
    }
  }

  /* ====================================================================== */
  /* Boot                                                                     */
  /* ====================================================================== */

  async function loadModels() {
    try {
      const data = await Api.ollamaModels();
      const models = (data && data.models) || [];
      state.models = models;
      if (!models.length) {
        el.selectModel.innerHTML =
          '<option value="">No chat models — run: ollama pull lfm3:1.7b</option>';
        return;
      }
      el.selectModel.innerHTML = models
        .map(
          (name) =>
            `<option value="${UI.escapeAttr(name)}">${UI.escapeHtml(name)}</option>`
        )
        .join("");
      if (!models.includes(state.model)) state.model = models[0];
      el.selectModel.value = state.model;
    } catch (err) {
      el.selectModel.innerHTML = '<option value="">Ollama unavailable</option>';
    }
  }

  async function loadSupportedTypes() {
    try {
      const data = await Api.supportedTypes();
      state.supportedExtensions = (data && data.extensions) || [];
      state.supportedBasenames = (data && data.basenames) || [];
    } catch (err) {
      /* The client falls back to accepting everything. */
    }
  }

  async function checkConnection() {
    try {
      const data = await Api.ollamaStatus();
      state.connOk = !!(data && data.ok);
    } catch (err) {
      state.connOk = false;
    }
    const label = state.connOk ? "Backend online" : "Backend offline";
    if (el.connStatus) {
      el.connStatus.textContent = label;
      el.connStatus.className = `status-pill ${state.connOk ? "is-ok" : "is-down"}`;
    }
    if (el.chatConn) {
      el.chatConn.textContent = state.connOk ? "Ollama ready" : "Ollama offline";
      el.chatConn.className = `status-pill ${state.connOk ? "is-ok" : "is-down"}`;
    }
  }

  /** Resolve the workspace a route needs before the screen renders. */
  async function resolveWorkspace(slug) {
    if (!slug) return false;
    if (state.workspace && state.workspace.slug === slug) return true;
    try {
      const ws = await Api.workspace(slug);
      state.workspace = ws;
      return true;
    } catch (err) {
      return false;
    }
  }

  Routes.setWorkspaceResolver(resolveWorkspace);

  Routes.onChange(async (screen, context) => {
    mountThemeToggle(screen);
    if (screen === "landing" || screen === "hub") {
      await loadWorkspaces();
    }
    if (screen === "create") {
      resetProcessing();
      el.dzFeedback.textContent = "";
      el.dzFeedback.className = "dz-feedback";
      state.rejectedCount = 0;

      const addSlug = context.query ? context.query.get("slug") : null;
      if (addSlug) {
        // Add mode: the subject already exists and its name is locked.
        const target = await Api.workspace(addSlug).catch(() => null);
        if (target) {
          state.targetWorkspace = target;
          state.workspace = target;
          el.inputWorkspaceName.value = target.subject_name || "";
          el.inputWorkspaceName.readOnly = true;
          el.createTitle.textContent = "Add files";
          el.createLede.textContent =
            "Attach more files. They are indexed into this subject alongside " +
            "the ones already there.";
          el.createNameHint.textContent = "Adding to this subject";
        }
      } else {
        state.targetWorkspace = null;
        el.inputWorkspaceName.value = "";
        el.inputWorkspaceName.readOnly = false;
        el.createTitle.textContent = "New subject";
        el.createLede.textContent =
          "Name it, then attach every file you want studied. They are all " +
          "indexed together so one question can draw on all of them.";
        el.createNameHint.textContent = "Used as the workspace title";
      }
      renderAttachmentTray();
    }
    if (screen === "processing") {
      await recoverProcessing();
    }
    if (screen === "documents") {
      const data = await loadDocuments(context.slug);
      renderDocuments(data);
    }
    if (screen === "doc-viewer") {
      await openViewer(context.slug, context.params.doc_id, context.query);
    }
    if (screen === "chat") {
      await loadModels();
      await loadChat(context.slug);
      await loadDocuments(context.slug);
    } else {
      // Leaving the chat closes any open preview.
      el.chatDocPanel.hidden = true;
      document.body.classList.remove("has-doc-panel");
      state.panelDoc = null;
      state.viewerHighlight = "";
      if (el.chatDocPanelCanvas) el.chatDocPanelCanvas.innerHTML = "";
    }
  });

  async function boot() {
    applyTheme(currentTheme());
    wire();
    await loadSupportedTypes();
    await checkConnection();
    renderAttachmentTray();
    await Routes.resolve(location.pathname + location.search);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
