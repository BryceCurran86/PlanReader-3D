/** Which house an editor address means. An address that names no known house gets
 * the list of houses, never a different house opened without saying so. */
export type HouseChoice =
  | { kind: "open"; workspace: string }
  | { kind: "redirect"; search: string }
  | { kind: "list"; asked: string | null }
  | { kind: "starter" };

export const STARTER_SEARCH = "?starter";
const OWN_KEYS = new Set(["workspace", "starter", "mode", "room", "role", "name", "access", "view", "draftslot"]);

/** Same rule as the server's clean_vr_slug. */
export const houseSlug = (text: string) => text.toLowerCase().trim().replace(/[^\p{L}\p{N}_-]/gu, "");

/** The house the address names, and whether it is already written out in full. */
export function askedHouse(search: string): { asked: string | null; full: boolean } {
  const params = new URLSearchParams(search);
  const named = params.get("workspace")?.trim();
  if (named) return { asked: named, full: houseSlug(named) === named };
  // "?lot1732": a house name typed without "workspace=".
  for (const [key, value] of params) if (!value && key.trim() && !OWN_KEYS.has(key.toLowerCase())) return { asked: key.trim(), full: false };
  return { asked: null, full: false };
}

/** `houses` is what this person may open; null when the list could not be read. */
export function chooseHouse(search: string, houses: readonly string[] | null): HouseChoice {
  const params = new URLSearchParams(search);
  const { asked, full } = askedHouse(search);
  if (asked && full) return { kind: "open", workspace: asked };
  const slug = asked ? houseSlug(asked) : "";
  const match = slug && houses?.find(h => houseSlug(h) === slug);
  if (match) {
    const next = new URLSearchParams({ workspace: match });
    for (const [key, value] of params) if (key !== "workspace" && key !== asked) next.append(key, value);
    return { kind: "redirect", search: `?${next}` };
  }
  // A named house is never swapped for the starter, even when the list is empty or unreadable.
  if (asked) return { kind: "list", asked };
  // Shared rooms and client links keep opening as they did; so does a studio with no houses yet.
  if (params.has("starter") || params.get("room")?.trim() || params.get("mode") === "client" || !houses?.length) return { kind: "starter" };
  return { kind: "list", asked: null };
}
