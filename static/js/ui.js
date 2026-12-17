/* ==========================================================================
   Filo — shared UI helpers
   Small, dependency-free utilities used by every screen: escaping, markdown
   rendering, toasts, confirmations and file-type presentation.
   ========================================================================== */

"use strict";

const UI = (() => {
  /* ---------------------------------------------------------------- escape */

  const ENT_AMP = "&amp;";
  const ENT_LT = "&lt;";
  const ENT_GT = "&gt;";
  const ENT_QUOT = "&quot;";
  const ENT_APOS = "&#39;";

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, ENT_AMP)
      .replace(/</g, ENT_LT)
      .replace(/>/g, ENT_GT)
      .replace(/"/g, ENT_QUOT)
      .replace(/'/g, ENT_APOS);
  }

  function escapeAttr(value) {
    return escapeHtml(value).replace(/`/g, "&#96;");
  }

  /* -------------------------------------------------------------- markdown */

  /** Escape first, then apply markdown transforms to the escaped text. */
  function renderMarkdown(source) {
    const blocks = [];
    let text = String(source == null ? "" : source);

    // Pull fenced code out before anything else so its contents are never
    // treated as markdown. The placeholder sits on its own line so it is
    // emitted as a block-level sibling rather than inside a paragraph.
    text = text.replace(/```([\w+-]*)\n?([\s\S]*?)```/g, (_m, lang, code) => {
      blocks.push({ lang: lang || "", code });
      return `\n\n@@FILO_CODE_${blocks.length - 1}@@\n\n`;
    });

    text = escapeHtml(text);

    // Inline code.
    text = text.replace(/`([^`\n]+)`/g, (_m, code) => `<code class="inline-code">${code}</code>`);

    // Bold then italic, strongest first.
    text = text.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
    text = text.replace(/(^|[^*\w])\*([^*\n]+)\*/g, "$1<em>$2</em>");
    text = text.replace(/(^|[^_\w])_([^_\n]+)_/g, "$1<em>$2</em>");

    // Lists.
    const lines = text.split("\n");
    const out = [];
    let listType = null;
    const closeList = () => {
      if (listType) {
        out.push(`</${listType}>`);
        listType = null;
      }
    };
    for (const line of lines) {
      const bullet = line.match(/^\s*[-*+]\s+(.*)$/);
      const numbered = line.match(/^\s*(\d+)[.)]\s+(.*)$/);
      if (bullet) {
        if (listType !== "ul") {
          closeList();
          out.push("<ul>");
          listType = "ul";
        }
        out.push(`<li>${bullet[1]}</li>`);
      } else if (numbered) {
        if (listType !== "ol") {
          closeList();
          out.push("<ol>");
          listType = "ol";
        }
        out.push(`<li>${numbered[2]}</li>`);
      } else {
        closeList();
        out.push(line);
      }
    }
    closeList();
    text = out.join("\n");

    // Headings.
    text = text.replace(/^###\s+(.+)$/gm, "<h4>$1</h4>");
    text = text.replace(/^##\s+(.+)$/gm, "<h3>$1</h3>");
    text = text.replace(/^#\s+(.+)$/gm, "<h3>$1</h3>");

    // Blockquote.
    text = text.replace(/^>\s?(.*)$/gm, "<blockquote>$1</blockquote>");

    // Paragraphs: two blank lines separate them.
    text = text
      .split(/\n{2,}/)
      .map((block) => {
        const trimmed = block.trim();
        if (!trimmed) return "";
        if (/^@@FILO_CODE_\d+@@$/.test(trimmed)) return trimmed;
        if (/^<(h[1-6]|ul|ol|blockquote|pre|div)/.test(trimmed)) return trimmed;
        return `<p>${trimmed.replace(/\n/g, "<br />")}</p>`;
      })
      .join("\n");

    // Restore code blocks.
    text = text.replace(/@@FILO_CODE_(\d+)@@/g, (_m, index) =>
      renderCodeBlock(blocks[Number(index)])
    );

    return text;
  }

  /** A code block with a language chip, a copy button and line numbers. */
  function renderCodeBlock(block) {
    const lines = String(block.code || "").split("\n");
    const numbers = lines
      .map((_line, i) => `<span class="code-num">${i + 1}</span>`)
      .join("");
    return (
      `<div class="code-block">` +
      `<div class="code-head">` +
      `<span class="code-lang">${escapeHtml(block.lang || "text")}</span>` +
      `<button class="code-copy" type="button" data-copy-code>Copy</button>` +
      `</div>` +
      `<pre class="code-body"><code class="code-text">` +
      `<span class="code-lines">${numbers}</span>` +
      highlightCode(block.code || "") +
      `</code></pre>` +
      `</div>`
    );
  }

  /* A tiny tokeniser: enough to colour keywords, strings, comments and
     numbers without pulling in a highlighter dependency. */
  function highlightCode(code) {
    const src = escapeHtml(code);
    const pattern = /(".*?"|'.*?'|'.*?'|`[^`]*`|\/\/[^\n]*|#[^\n]*|\b\d+(?:\.\d+)?\b|\b(?:const|let|var|function|return|if|else|for|while|class|extends|import|from|export|default|new|try|catch|finally|throw|async|await|def|elif|except|pass|raise|lambda|with|as|in|not|and|or|is|None|True|False|null|true|false|this|self|static|public|private|void|int|float|string|bool|type|struct|impl|fn|pub|match|use|mut|package|interface|extends|super|typeof|instanceof)\b)/g;
    return src.replace(pattern, (match) => {
      let cls = "tok-plain";
      if (/^(\/\/|#)/.test(match)) cls = "tok-comment";
      else if (/^("|'|'|`)/.test(match)) cls = "tok-string";
      else if (/^\d/.test(match)) cls = "tok-number";
      else cls = "tok-keyword";
      return `<span class="${cls}">${match}</span>`;
    });
  }

  /* ---------------------------------------------------------------- toasts */

  function toast(message, kind = "info") {
    const region = document.getElementById("toast-region");
    if (!region) return;
    const node = document.createElement("div");
    node.className = `toast toast-${kind}`;
    node.textContent = message;
    region.appendChild(node);
    requestAnimationFrame(() => node.classList.add("is-visible"));
    setTimeout(() => {
      node.classList.remove("is-visible");
      setTimeout(() => node.remove(), 300);
    }, 4200);
  }

  /* ------------------------------------------------------------- confirm */

  /**
   * Promise-based confirmation. Uses the browser's own dialog so the
   * behaviour is consistent across every screen and never blocks the page
   * with a second, competing modal.
   */
  function confirmDialog(options) {
    const opts = options || {};
    const title = opts.title || "Are you sure?";
    const body = opts.body || "";
    const message = body ? `${title}\n\n${body}` : title;
    return Promise.resolve(Boolean(window.confirm(message)));
  }

  /* ------------------------------------------------------------ formatting */

  function formatNumber(value) {
    const n = Number(value || 0);
    return n.toLocaleString("en-US");
  }

  function formatBytes(bytes) {
    if (bytes == null) return "—";
    const n = Number(bytes);
    if (!n) return "0 B";
    const units = ["B", "KB", "MB", "GB"];
    const i = Math.min(Math.floor(Math.log(n) / Math.log(1024)), units.length - 1);
    return `${(n / 1024 ** i).toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
  }

  function formatDate(value) {
    if (!value) return "";
    const date = new Date(String(value).replace(" ", "T"));
    if (Number.isNaN(date.getTime())) return String(value);
    return date.toLocaleDateString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
    });
  }

  function formatTime(value) {
    const date = value ? new Date(value) : new Date();
    if (Number.isNaN(date.getTime())) return "";
    return date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  }

  function relativeDate(value) {
    if (!value) return "";
    const date = new Date(String(value).replace(" ", "T"));
    if (Number.isNaN(date.getTime())) return String(value);
    const days = Math.floor((Date.now() - date.getTime()) / 86400000);
    if (days <= 0) return "today";
    if (days === 1) return "yesterday";
    if (days < 30) return `${days} days ago`;
    return formatDate(value);
  }

  /* ----------------------------------------------------------- file kinds */

  const KIND_ICON = {
    pdf: "PDF",
    word: "DOC",
    slides: "PPT",
    sheet: "CSV",
    image: "IMG",
    ebook: "EPUB",
    notebook: "NB",
    web: "WEB",
    code: "CODE",
    text: "TXT",
  };

  function kindBadge(kind) {
    const label = KIND_ICON[kind] || "FILE";
    return `<span class="kind-badge kind-${escapeAttr(kind)}">${label}</span>`;
  }

  function plural(count, singular, pluralForm) {
    return `${formatNumber(count)} ${count === 1 ? singular : pluralForm || `${singular}s`}`;
  }

  return {
    escapeHtml,
    escapeAttr,
    renderMarkdown,
    renderCodeBlock,
    toast,
    confirmDialog,
    formatNumber,
    formatBytes,
    formatDate,
    formatTime,
    relativeDate,
    kindBadge,
    plural,
  };
})();
