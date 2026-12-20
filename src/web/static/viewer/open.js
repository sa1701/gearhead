/* Opens the 3D part viewer in a full-screen panel over the page.
 *
 *   import("/static/viewer/open.js").then((m) => m.openViewerModal("cv-joint"))
 *
 * Three.js and the part are only loaded here, the first time someone asks for the model.
 */
import { partById } from "./parts.js";

let modal = null, viewer = null, opener = null, inerted = [];

function ensureStyles() {
  if (document.getElementById("pv-css")) return;
  const link = document.createElement("link");
  link.id = "pv-css"; link.rel = "stylesheet"; link.href = "/static/viewer/partviewer.css?v=1";
  document.head.appendChild(link);
}

export function closeViewerModal() {
  if (!modal) return;
  if (viewer) {
    if (window.GearheadViewer === viewer) window.GearheadViewer = null;
    viewer.destroy(); viewer = null;
  }
  modal.remove(); modal = null;
  document.body.style.overflow = "";
  document.removeEventListener("keydown", onKey, true);
  // the page behind is usable again before focus goes back to what opened the model
  inerted.forEach((el) => { el.inert = false; });
  inerted = [];
  if (opener && opener.focus) opener.focus();
  opener = null;
}

function onKey(e) {
  if (e.key === "Escape") { e.stopPropagation(); closeViewerModal(); }
}

export async function openViewerModal(partId, { view, recording } = {}) {
  const meta = partById(partId);
  if (!meta || modal) return;
  ensureStyles();
  opener = document.activeElement;
  const mine = document.createElement("div");
  modal = mine;
  modal.className = "pv-modal open";
  modal.setAttribute("role", "dialog");
  modal.setAttribute("aria-modal", "true");
  modal.setAttribute("aria-label", `3D model: ${meta.title}`);
  modal.innerHTML = `
    <div class="pv-modal-panel">
      <div class="pv-modal-head">
        <div><p>3D part model</p><h2></h2></div>
        <button type="button" class="pv-close">Close</button>
      </div>
      <div class="pv-host"></div>
    </div>`;
  modal.querySelector("h2").textContent = `${meta.title} · ${meta.subtitle}`;
  document.body.appendChild(modal);
  // focus trap: nothing outside the dialog can take focus or be reached by screen reader
  inerted = [...document.body.children].filter((el) => el !== mine && !el.inert);
  inerted.forEach((el) => { el.inert = true; });
  document.body.style.overflow = "hidden";
  document.addEventListener("keydown", onKey, true);
  modal.querySelector(".pv-close").addEventListener("click", closeViewerModal);
  modal.addEventListener("click", (e) => { if (e.target === modal) closeViewerModal(); });
  modal.querySelector(".pv-close").focus();

  const host = modal.querySelector(".pv-host");
  host.textContent = "Building the model…";
  try {
    const [{ createPartViewer }, build] = await Promise.all([import("./partviewer.js"), meta.load()]);
    if (modal !== mine) return;               // closed (or closed and reopened) while loading
    host.textContent = "";
    const built = createPartViewer(host, build(), { view, recording });
    if (modal !== mine) { built.destroy(); return; }   // never leave a viewer in a detached host
    viewer = built;
    if (recording && recording.audioUrl) built.setSound(true);   // a real recording: sound on, plays with Play
    window.GearheadViewer = built;
  } catch (err) {
    if (modal !== mine) return;
    host.textContent = "The 3D model could not be loaded: " + err.message;
  }
}
