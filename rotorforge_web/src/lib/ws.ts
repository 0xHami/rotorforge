// The Mode 2 WebSocket (docs/SERVICE.md "/ws/live", API-012). The island sends {type: "fields", seq, fields} after a
// 200 ms debounce; the server answers feasibility then result (Build or Refusal, ok=false) or invalid, each
// echoing seq. Replies for an older seq than the latest sent are dropped here as well as on the server.
import { ref, type Ref } from "vue";

export type LiveMessage =
  | { type: "feasibility"; seq: number; data: Record<string, unknown> }
  | { type: "result"; seq: number; data: Record<string, unknown> }
  | { type: "invalid"; seq: number; errors: unknown[] };

export type LiveState = "connecting" | "open" | "closed";

export class LiveSocket {
  readonly state: Ref<LiveState> = ref("connecting");
  private ws: WebSocket | null = null;
  private url: string;
  private seq = 0;
  private pending: string | null = null;
  private closedByUser = false;
  private backoffMs = 400;
  private handlers: Array<(m: LiveMessage) => void> = [];

  constructor(path = "/ws/live") {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const key = new URLSearchParams(location.search).get("api_key");
    this.url = `${proto}://${location.host}${path}${key ? `?api_key=${encodeURIComponent(key)}` : ""}`;
  }

  connect(): void {
    this.closedByUser = false;
    this.state.value = "connecting";
    const ws = new WebSocket(this.url);
    this.ws = ws;
    ws.onopen = () => {
      this.state.value = "open";
      this.backoffMs = 400;
      if (this.pending) {
        ws.send(this.pending);
        this.pending = null;
      }
    };
    ws.onmessage = (ev) => {
      let msg: LiveMessage;
      try {
        msg = JSON.parse(ev.data as string) as LiveMessage;
      } catch {
        return;
      }
      if (typeof msg.seq === "number" && msg.seq < this.seq) return; // stale
      for (const h of this.handlers) h(msg);
    };
    ws.onclose = () => {
      this.state.value = "closed";
      if (!this.closedByUser) {
        setTimeout(() => this.connect(), this.backoffMs);
        this.backoffMs = Math.min(this.backoffMs * 2, 8000);
      }
    };
    ws.onerror = () => {
      /* onclose follows and reconnects */
    };
  }

  /** Send the partial RequirementSet; returns the seq used. The latest payload waits for the socket when it is not open. */
  sendFields(fields: Record<string, unknown>): number {
    const seq = ++this.seq;
    const payload = JSON.stringify({ type: "fields", seq, fields });
    if (this.ws && this.ws.readyState === WebSocket.OPEN) this.ws.send(payload);
    else this.pending = payload;
    return seq;
  }

  get latestSeq(): number {
    return this.seq;
  }

  onMessage(handler: (m: LiveMessage) => void): () => void {
    this.handlers.push(handler);
    return () => {
      this.handlers = this.handlers.filter((h) => h !== handler);
    };
  }

  close(): void {
    this.closedByUser = true;
    this.ws?.close();
  }
}

/** Debounce helper for the live form (200 ms per docs/SERVICE.md). */
export function debounce<T extends unknown[]>(fn: (...args: T) => void, ms: number): (...args: T) => void {
  let t: ReturnType<typeof setTimeout> | undefined;
  return (...args: T) => {
    if (t !== undefined) clearTimeout(t);
    t = setTimeout(() => fn(...args), ms);
  };
}
