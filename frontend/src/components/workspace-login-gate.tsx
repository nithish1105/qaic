"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { useAuth } from "@/lib/auth";
import { api } from "@/lib/api";

export function WorkspaceLoginGate() {
  const { login } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [registering, setRegistering] = useState(false);
  const [villageId, setVillageId] = useState("");
  const [villageName, setVillageName] = useState("");
  const [options, setOptions] = useState<any[]>([]);
  const [loadingVillages, setLoadingVillages] = useState(false);
  const [villageLoadError, setVillageLoadError] = useState("");
  const selectedVillage = options.find((v) => v.id === villageId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    if (registering && !villageId) {
      setError("Enter a village name and choose a matching village from the suggestions.");
      return;
    }
    setBusy(true);
    try {
      if (registering) {
        await api("/auth/register", {
          method: "POST",
          body: JSON.stringify({ email, password, village_id: villageId }),
        });
      }
      await login(email, password);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function switchMode() {
    const next = !registering;
    setRegistering(next);
    setError("");
    if (!next || options.length || loadingVillages) return;
    setVillageLoadError("");
    setLoadingVillages(true);
    try {
      const list = await api<any[]>("/auth/register-options");
      setOptions(list);
      if (!list.length) setVillageLoadError("No villages are available for registration yet.");
    } catch (e: any) {
      setVillageLoadError(
        "Could not load villages. Check that the Q-WATER API is running, then try again."
      );
      setError(e.message);
    } finally {
      setLoadingVillages(false);
    }
  }

  function updateVillageName(value: string) {
    setVillageName(value);
    const match = options.find(
      (v) => v.name.trim().toLocaleLowerCase() === value.trim().toLocaleLowerCase()
    );
    setVillageId(match?.id || "");
  }

  return (
    <div className="login-page">
      <div className="login-left">
        <Link className="login-brand" href="/" aria-label="Q-WATER AP home">
          <span className="brand-mark">Q</span>
          <span>
            Q-WATER AP<small>WATER ALLOCATION &amp; DECISION SUPPORT</small>
          </span>
        </Link>
        <div className="login-copy">
          <div className="eyebrow">ANDHRA PRADESH · PILOT WORKSPACE</div>
          <h1>
            Water decisions,
            <br />
            <em>grounded in the network.</em>
          </h1>
          <p>
            A connected view of source availability, crop demand, canal capacity, and fair
            allocation decisions.
          </p>
          <div className="login-lines">
            <span>Reservoir → canal → village</span>
            <span>Supply, demand, and evidence in one place</span>
          </div>
        </div>
        <div className="login-left-foot">
          <Link href="/" style={{ textDecoration: "underline" }}>
            ← Back to Q-WATER AP overview
          </Link>
        </div>
      </div>
      <div className="login-right">
        <form className="login-form" onSubmit={submit}>
          <div className="eyebrow">{registering ? "FARMER REGISTRATION" : "SECURE SIGN IN"}</div>
          <h2>{registering ? "Create a farmer account" : "Welcome back"}</h2>
          <p>
            {registering
              ? "Create an account scoped to your selected demonstration village."
              : "Sign in to continue to your water workspace."}
          </p>
          {error && (
            <div className="notice danger" role="alert">
              {error}
            </div>
          )}
          <label>
            Email address
            <input
              autoComplete="username"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
          <label>
            Password
            <input
              autoComplete={registering ? "new-password" : "current-password"}
              type="password"
              minLength={registering ? 12 : 1}
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            {registering && <small className="field-help">Use at least 12 characters.</small>}
          </label>
          {registering && (
            <label htmlFor="village-name">
              Village name
              <input
                id="village-name"
                name="village_name"
                type="text"
                list="qwater-village-options"
                autoComplete="off"
                required
                value={villageName}
                onChange={(e) => updateVillageName(e.target.value)}
                aria-describedby="village-help"
              />
              <datalist id="qwater-village-options">
                {options.map((v) => (
                  <option key={v.id} value={v.name} label={`${v.mandal} · ${v.district}`} />
                ))}
              </datalist>
              <small id="village-help">
                {villageLoadError ||
                  (loadingVillages
                    ? "Loading available villages… You can start typing."
                    : selectedVillage
                      ? `Selected: ${selectedVillage.name} · ${selectedVillage.mandal}, ${selectedVillage.district}`
                      : options.length
                        ? "Type a name and choose a matching suggestion."
                        : "Village options are unavailable. Retry registration after the service is restored.")}
              </small>
            </label>
          )}
          <button
            className="button primary wide"
            disabled={
              busy || loadingVillages || (registering && (!villageId || options.length === 0))
            }
          >
            {busy
              ? registering
                ? "Creating account…"
                : "Signing in…"
              : registering
                ? "Create account"
                : "Sign in"}
          </button>
          <button type="button" className="auth-toggle" onClick={switchMode}>
            {registering ? "Already registered? Sign in" : "Farmer? Create an account"}
          </button>
          <div className="login-demo-note">
            <b>Demonstration environment</b>
            <br />
            Seeded administrator and farmer details are in the local installation guide. Change all
            credentials before deployment.
          </div>
        </form>
      </div>
    </div>
  );
}
