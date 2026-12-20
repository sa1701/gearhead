/* Which 3D parts GEARHEAD can show, and when a diagnosis is about one.
 *
 * Kept tiny on purpose: the main page imports only this file, and loads Three.js and the
 * part itself when the person opens the viewer. To add a part, write a builder module like
 * part-cv-joint.js and add one entry here.
 *
 *   id        used in the address: /viewer?part=cv-joint
 *   keywords  matched against the diagnosis text
 *   load      returns the module with the builder (loaded only when needed)
 */
export const PARTS = [
  {
    id: "cv-joint",
    title: "Outer CV joint",
    subtitle: "Nissan Patrol Y61 · wheel end of the front axle",
    keywords: /\bcv[\s-]?joints?\b|\bc\.?v\.?\s+(?:joint|boot)|constant[\s-]velocity|\bdrive\s?shafts?\b|\bhalf[\s-]?shafts?\b|\baxle\s+shafts?\b|\bdrive\s+axles?\b|\bcv\s+boots?\b/i,
    load: async () => (await import("./part-cv-joint.js")).buildCvJoint,
  },
];

export function partById(id) {
  return PARTS.find((p) => p.id === id) || null;
}

/* the first part whose keywords appear in the text, or null */
export function matchPart(text) {
  return PARTS.find((p) => p.keywords.test(text || "")) || null;
}
