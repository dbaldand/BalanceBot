const REQUESTER_KEY = "balancebot.requester.v1";

export type Requester = {
  id: string;
  name: string;
};

export function readRequester(): Requester {
  const raw = localStorage.getItem(REQUESTER_KEY);
  if (raw) {
    try {
      const parsed = JSON.parse(raw) as Partial<Requester>;
      if (typeof parsed.id === "string" && parsed.id.length > 0 && typeof parsed.name === "string") {
        return { id: parsed.id, name: parsed.name };
      }
    } catch {
      // A broken saved identity is replaced below.
    }
  }
  const requester = { id: crypto.randomUUID(), name: "" };
  localStorage.setItem(REQUESTER_KEY, JSON.stringify(requester));
  return requester;
}

export function writeRequester(requester: Requester): void {
  localStorage.setItem(REQUESTER_KEY, JSON.stringify(requester));
}
