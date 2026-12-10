import { useState, type FormEvent } from "react";
import type { SessionUser } from "./session";

export function LoginForm({ onSignedIn }: { onSignedIn: (user: SessionUser) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setError(null);
    try {
      const response = await fetch("/api/login", {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
      const payload = (await response.json().catch(() => null)) as { user?: SessionUser; message?: string } | null;
      if (!response.ok || !payload?.user) {
        setError(payload?.message ?? "Could not sign in.");
        return;
      }
      onSignedIn(payload.user);
    } catch {
      setError("Could not sign in.");
    } finally {
      setPending(false);
    }
  }

  return (
    <form className="login-card" onSubmit={submit}>
      <div className="login-brand">
        <h1>BalanceBot</h1>
        <p className="login-subtitle">Autonomous Liquid Delivery System</p>
      </div>
      <h2>Sign in</h2>
      <p className="hint">Delivery users submit and track requests. Administrators edit stations and manage mission recovery.</p>
      {error ? <p className="placement-message">{error}</p> : null}
      <label>
        Username
        <input aria-label="Username" value={username} autoComplete="username" onChange={(event) => setUsername(event.target.value)} />
      </label>
      <label>
        Password
        <input
          aria-label="Password"
          type="password"
          value={password}
          autoComplete="current-password"
          onChange={(event) => setPassword(event.target.value)}
        />
      </label>
      <button type="submit" className="primary" disabled={pending}>
        Sign in
      </button>
      <p className="hint">Local accounts: delivery / delivery, and admin / admin.</p>
    </form>
  );
}
