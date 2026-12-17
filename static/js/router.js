/* ==========================================================================
   Filo — client router
   Single source of truth for which URL maps to which screen. The server
   serves the same paths, so a hard reload and an in-app click always land
   on the same screen.
   ========================================================================== */

"use strict";

const Routes = (() => {
  const screens = {
    landing: document.getElementById("screen-landing"),
    create: document.getElementById("screen-create"),
    processing: document.getElementById("screen-processing"),
    hub: document.getElementById("screen-hub"),
    chat: document.getElementById("screen-chat"),
    documents: document.getElementById("screen-documents"),
    "doc-viewer": document.getElementById("screen-doc-viewer"),
  };

  /* Each route names the screen it shows and how to resolve its parameters. */
  const table = [
    { path: "/", screen: "landing" },
    { path: "/landing", screen: "landing" },
    { path: "/create", screen: "create" },
    { path: "/new", screen: "create" },
    { path: "/processing", screen: "processing" },
    { path: "/hub", screen: "hub" },
    { path: "/workspaces", screen: "hub" },
    { path: "/chat", screen: "chat", needsWorkspace: true, slugFrom: "query" },
    { path: "/workspace/<slug>", screen: "chat", needsWorkspace: true, slugFrom: "param" },
    { path: "/documents/<slug>", screen: "documents", needsWorkspace: true, slugFrom: "param" },
    {
      path: "/doc-viewer/<slug>/<doc_id>",
      screen: "doc-viewer",
      needsWorkspace: true,
      slugFrom: "param",
    },
  ];

  const listeners = [];
  let workspaceResolver = null;

  function match(pathname) {
    for (const route of table) {
      if (!route.path.includes("<")) {
        if (route.path === pathname) return { route, params: {} };
        continue;
      }
      const wanted = route.path.split("/");
      const got = pathname.split("/");
      if (wanted.length !== got.length) continue;
      const params = {};
      let ok = true;
      for (let i = 0; i < wanted.length; i += 1) {
        if (wanted[i].startsWith("<")) {
          params[wanted[i].slice(1, -1)] = decodeURIComponent(got[i]);
        } else if (wanted[i] !== got[i]) {
          ok = false;
          break;
        }
      }
      if (ok) return { route, params };
    }
    return null;
  }

  /** Show exactly one screen. */
  function show(screenId) {
    const target = screens[screenId];
    if (!target) return;
    Object.values(screens).forEach((s) => {
      if (!s) return;
      s.classList.remove("active");
      s.setAttribute("aria-hidden", "true");
    });
    target.classList.add("active");
    target.removeAttribute("aria-hidden");
    document.body.dataset.screen = screenId;
  }

  /** Navigate to a path, pushing (or replacing) browser history. */
  function go(path, replace = false) {
    if (replace) history.replaceState({}, "", path);
    else history.pushState({}, "", path);
    resolve(location.pathname + location.search);
  }

  /** Work out which screen a URL means and render it. */
  async function resolve(pathWithQuery) {
    const url = new URL(pathWithQuery, window.location.origin);
    const hit = match(url.pathname);

    if (!hit) {
      show("landing");
      return;
    }

    const { route, params } = hit;
    let slug = null;
    if (route.slugFrom === "query") slug = url.searchParams.get("slug");
    else if (route.slugFrom === "param") slug = params.slug;

    // A workspace is only required when the URL actually names one. A bare
    // /chat still opens the chat screen, which explains itself.
    if (route.needsWorkspace && slug) {
      const ok = await ensureWorkspace(slug);
      if (!ok) {
        show("hub");
        return;
      }
    }

    show(route.screen);
    for (const fn of listeners) {
      try {
        await fn(route.screen, {
          slug,
          params,
          query: url.searchParams,
        });
      } catch (err) {
        console.error("route listener failed", err);
      }
    }
  }

  /** Register a callback fired after every route change. */
  function onChange(fn) {
    listeners.push(fn);
  }

  /** The app owns workspace data, so it supplies the resolver. */
  function setWorkspaceResolver(fn) {
    workspaceResolver = fn;
  }

  async function ensureWorkspace(slug) {
    if (!workspaceResolver) return true;
    try {
      return await workspaceResolver(slug);
    } catch (err) {
      console.error("workspace resolution failed", err);
      return false;
    }
  }

  window.addEventListener("popstate", () => {
    resolve(location.pathname + location.search);
  });

  return {
    go,
    resolve,
    onChange,
    show,
    setWorkspaceResolver,
    screens,
    table,
  };
})();
