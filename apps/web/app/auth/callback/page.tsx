"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useSession } from "@/components/Session";
import { setCloudToken } from "@/lib/api";
import { finishCognito } from "@/lib/cognito";

export default function CognitoCallback() {
  const [error, setError] = useState("");
  const attempted = useRef(false);
  const { refresh } = useSession();
  const router = useRouter();

  useEffect(() => {
    if (attempted.current) return;
    attempted.current = true;

    async function complete() {
      const search = location.search;
      history.replaceState(null, "", location.pathname);
      try {
        const { value, expiresIn } = await finishCognito(search);
        setCloudToken(value, expiresIn);
        const session = await refresh();
        if (!session?.user) throw new Error("LabLock has no account linked to this Cognito identity.");
        router.replace(session.user.role === "student" ? "/workspace" : "/security");
      } catch (problem) {
        setCloudToken(null);
        setError(problem instanceof Error ? problem.message : "Could not finish sign-in.");
      }
    }
    void complete();
  }, [refresh, router]);

  return (
    <section className="page-wrap fallback-page">
      <h1>Verify your sign-in</h1>
      {error ? (
        <>
          <p className="form-error" role="alert">{error}</p>
          <Link className="button button-primary" href="/login">Return to sign-in</Link>
        </>
      ) : <p className="muted" role="status">Checking your Cognito session…</p>}
    </section>
  );
}
