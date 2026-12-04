import type { BuildAction, BuildState } from "./buildPlacement.ts";
import type { ShellSettings } from "./connectedDraftShell.ts";
import type { HistoryAction } from "./editorControls.ts";
import type { ItemDraft } from "./itemPlacement.ts";
import type { SlabHistory } from "./slabHistory.ts";
import type { SavedSite } from "./vrDraftSave.ts";
import type { ServiceConnection } from "./serviceRouteStudy.ts";

export type StarterDesign = {
  build: BuildState;
  items: ItemDraft;
  slabs: SlabHistory;
  shell: ShellSettings;
  site: SavedSite | null;
  services: ServiceConnection[];
};

export type StarterReset = { before: StarterDesign; original: StarterDesign };

export function sameStarterDesign(a: StarterDesign, b: StarterDesign): boolean {
  const sameSite = a.site === b.site ||
    !!a.site && !!b.site && a.site.bounds === b.site.bounds && a.site.fence === b.site.fence;
  const sameServices = a.services === b.services || (!a.services.length && !b.services.length);
  return sameServices && a.build.walls === b.build.walls && a.build.ceilings === b.build.ceilings &&
    a.items.items === b.items.items && a.slabs.slabs === b.slabs.slabs &&
    a.shell === b.shell && sameSite;
}

export function starterResetDestination(
  reset: StarterReset | null, current: StarterDesign | null, action: HistoryAction,
): StarterDesign | null {
  if (!reset || !current) return null;
  const [from, to] = action === "undo" ? [reset.original, reset.before] : [reset.before, reset.original];
  return sameStarterDesign(current, from) ? to : null;
}

export function restoreStarterGeometry(
  current: BuildState, original: BuildState, id: string, level: string | null,
): BuildAction | null {
  if (!level) return null;
  const wall = original.walls.find(w => w.proposalId === id && w.levelId === level);
  const previousWall = current.walls.find(w => w.proposalId === id && w.levelId === level &&
    w.scopeKey === wall?.scopeKey);
  if (wall && previousWall && wall !== previousWall) {
    return { kind: "adjust", previous: previousWall, wall, connected: true, allowTJunctions: true };
  }
  const ceiling = original.ceilings.find(c => c.proposalId === id && c.levelId === level);
  const previousCeiling = current.ceilings.find(c => c.proposalId === id && c.levelId === level &&
    c.scopeKey === ceiling?.scopeKey);
  return ceiling && previousCeiling && ceiling !== previousCeiling
    ? { kind: "adjust-ceiling", previous: previousCeiling, ceiling }
    : null;
}
