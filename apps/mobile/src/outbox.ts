// Answers typed while offline (v21): "I'm safe" check-ins and "Are you OK?" answers wait in memory
// (never on disk) and are sent once when the socket is back; each carries a client_id so the server
// drops a repeat. Location and sharing updates are never replayed. Pure, so node --test checks it.
const QUEUEABLE = new Set(["check_in", "ok_answer"]);
const MAX_HELD = 20;

type Message = { type: string; client_id?: string };

export class Outbox<M extends Message = Message> {
  private held: M[] = [];
  private readonly newId: () => string;
  constructor(newId: () => string) {
    this.newId = newId;
  }

  queueable(message: Message): boolean {
    return QUEUEABLE.has(message.type);
  }

  /** The message with a client_id when it is an answer (kept if it already has one). */
  prepare(message: M): M {
    if (!this.queueable(message) || message.client_id) return message;
    return { ...message, client_id: this.newId() };
  }

  hold(message: M): void {
    this.held.push(message);
    if (this.held.length > MAX_HELD) this.held.shift();
  }

  drain(): M[] {
    const out = this.held;
    this.held = [];
    return out;
  }
}
