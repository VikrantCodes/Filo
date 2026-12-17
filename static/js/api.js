/* ==========================================================================
   Filo — API client
   Every network call goes through here so failures surface as real errors
   instead of masquerading as empty results.
   ========================================================================== */

"use strict";

const Api = (() => {
  const BASE = window.location.origin;

  async function request(path, options = {}) {
    let res;
    try {
      res = await fetch(BASE + path, options);
    } catch (err) {
      throw new Error("Could not reach the Filo backend.");
    }

    if (res.status === 204) return {};

    let data = null;
    const type = res.headers.get("content-type") || "";
    if (type.includes("application/json")) {
      data = await res.json().catch(() => null);
    }

    if (!res.ok) {
      const message = (data && data.error) || `Request failed (${res.status})`;
      const error = new Error(message);
      error.status = res.status;
      error.payload = data;
      throw error;
    }
    return data;
  }

  const jsonPost = (path, body) =>
    request(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });

  const enc = encodeURIComponent;

  return {
    BASE,
    request,
    jsonPost,

    health: () => request("/api/health"),
    ollamaStatus: () => request("/api/ollama-status"),
    ollamaModels: () => request("/api/ollama-models"),
    supportedTypes: () => request("/api/supported-types"),

    workspaces: () => request("/api/workspaces"),
    workspace: (slug) => request(`/api/workspaces/${enc(slug)}`),
    documents: (slug) => request(`/api/workspaces/${enc(slug)}/documents`),
    conversation: (slug) => request(`/api/workspaces/${enc(slug)}/conversation`),

    createWorkspace: (subjectName, abbreviation) =>
      jsonPost("/api/workspaces", {
        subject_name: subjectName,
        abbreviation: abbreviation || "",
      }),

    deleteWorkspace: (slug) =>
      request(`/api/workspaces/${enc(slug)}`, { method: "DELETE" }),

    deleteDocument: (slug, docId) =>
      request(`/api/workspaces/${enc(slug)}/documents/${enc(docId)}`, {
        method: "DELETE",
      }),

    clearConversation: (slug) =>
      request(`/api/workspaces/${enc(slug)}/conversation`, { method: "DELETE" }),

    indexStatus: (slug) => request(`/api/index-status/${enc(slug)}`),
    recentIndexStatus: () => request("/api/index-status"),
    startIndex: (slug, uploadIds) => {
      const list = Array.isArray(uploadIds) ? uploadIds : [uploadIds];
      const body =
        list.length === 1
          ? { upload_id: list[0] }
          : { upload_ids: list };
      return jsonPost(`/api/index/${enc(slug)}`, body);
    },

    upload: (formData) => request("/api/upload", { method: "POST", body: formData }),
  };
})();
