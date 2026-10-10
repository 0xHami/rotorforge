// The stored run behind a result page, fetched once and shared by every island on the page (ResultHeader,
// PartsTable, Proofs, Performance, Confidence, Visual3D, Outputs all mount separately).
import { reactive } from "vue";

import { api, errorMessage } from "./api";
import type { RunResult } from "./types";

export interface RunState {
  runId: string;
  status: "loading" | "ready" | "error";
  result: RunResult | null;
  error: string | null;
}

const cache = new Map<string, RunState>();

export function useRun(runId: string): RunState {
  let st = cache.get(runId);
  if (!st) {
    st = reactive<RunState>({ runId, status: "loading", result: null, error: null });
    cache.set(runId, st);
    api
      .get<RunResult>(`/api/builds/${encodeURIComponent(runId)}`)
      .then((r) => {
        st!.result = r;
        st!.status = "ready";
      })
      .catch((e) => {
        st!.error = errorMessage(e);
        st!.status = "error";
      });
  }
  return st;
}
