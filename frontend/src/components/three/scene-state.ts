export type StoryPhase =
  | "hero"
  | "problem"
  | "network"
  | "intelligence"
  | "challenges"
  | "human"
  | "portals";

export interface ScrollSceneState {
  progress: number;
  phase: StoryPhase;
  pointerX: number;
  pointerY: number;
  activeStage: number;
}

export function createInitialSceneState(): ScrollSceneState {
  return {
    progress: 0,
    phase: "hero",
    pointerX: 0,
    pointerY: 0,
    activeStage: 0,
  };
}
