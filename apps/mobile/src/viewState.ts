// Which of four looks a list or map shows: loading (a skeleton), error (a retry), empty (one next
// step) or ready. Loading is never shown as empty, and a failed first load is never silent. Pure,
// so node --test checks it.
export type ViewState = "loading" | "error" | "empty" | "ready";

export function viewState({ loading, error, empty }: { loading: boolean; error: boolean; empty: boolean }): ViewState {
  if (loading) return "loading";
  if (error) return "error";
  return empty ? "empty" : "ready";
}

/** The first load: still waiting, failed, or done. Later refreshes never flip back to loading. */
export type LoadPhase = "loading" | "error" | "done";
