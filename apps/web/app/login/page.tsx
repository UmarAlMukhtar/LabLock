"use client";

import { ArrowRight, Fingerprint, LockKeyhole } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { useSession } from "@/components/Session";
import { login } from "@/lib/api";
import { cognitoEnabled, startCognito } from "@/lib/cognito";

export default function LoginPage() {
  const { user, loading, mode, error: sessionError, refresh } = useSession();
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const cloud = cognitoEnabled || mode === "aws";

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    const data = new FormData(event.currentTarget);
    try {
      await login(String(data.get("username") ?? ""), String(data.get("password") ?? ""));
      const current = await refresh();
      if (!current?.user) throw new Error("LabLock could not verify your session. Try signing in again.");
      router.replace(current.user.role === "student" ? "/workspace" : "/security");
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Could not sign in.");
    } finally {
      setBusy(false);
    }
  }

  async function signInWithCognito() {
    setBusy(true);
    setError("");
    try {
      await startCognito();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Could not start sign-in.");
      setBusy(false);
    }
  }

  return (
    <div className="page-wrap login-wrap">
      <section className="panel login-card">
        <span className="login-icon"><Fingerprint size={27} aria-hidden="true" /></span>
        <h1>Sign in to LabLock</h1>
        <p className="muted">Your account determines which equipment and requests you can access.</p>
        {loading && <p role="status" className="muted">Checking your session…</p>}
        {!loading && user && (
          <Link className="button button-primary" href={user.role === "student" ? "/workspace" : "/security"}>
            Continue as {user.name} <ArrowRight size={18} aria-hidden="true" />
          </Link>
        )}
        {!loading && !user && cloud && (
          <button className="button button-primary" type="button" disabled={busy || !cognitoEnabled} onClick={signInWithCognito}>
            <LockKeyhole size={17} aria-hidden="true" /> {busy ? "Opening Cognito…" : "Continue with Cognito"}
          </button>
        )}
        {!loading && !user && !cloud && (
          <form onSubmit={onSubmit} className="login-form">
            <label>Username<input name="username" autoComplete="username" required maxLength={80} /></label>
            <label>Password<input type="password" name="password" autoComplete="current-password" required maxLength={192} /></label>
            <button className="button button-primary" disabled={busy} type="submit">
              {busy ? "Signing in…" : "Sign in"} <ArrowRight size={18} aria-hidden="true" />
            </button>
            <p className="muted">Local sign-in uses the demo credentials generated when the API starts.</p>
          </form>
        )}
        {sessionError && !cloud && <p className="form-error" role="alert">{sessionError}</p>}
        {error && <p className="form-error" role="alert">{error}</p>}
      </section>
    </div>
  );
}
