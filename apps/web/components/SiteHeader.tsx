"use client";

import { ArrowUpRight, LogOut } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { logout } from "@/lib/api";
import { useSession } from "./Session";
import { Brand } from "./Brand";

export function SiteHeader() {
  const { user, mode, refresh } = useSession();
  const pathname = usePathname();
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const links = user
    ? user.role === "student" ? [ ["/workspace", "Workspace"] ] : [ ["/security", "Staff console"] ]
    : [["/#controls", "Architecture"], ["/#evidence", "Evidence"]];

  async function signOut() {
    if (!mode) return;
    setBusy(true);
    setError("");
    try {
      await logout(mode);
      await refresh();
      if (mode === "local") router.replace("/login");
    } catch {
      setError("Could not sign out. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <header className="site-header">
      <div className="header-inner page-wrap">
        <Brand />
        <nav aria-label="Main navigation" className="site-nav">
          {links.map(([href, label]) => (
            <Link key={href} href={href} aria-current={pathname === href ? "page" : undefined}>{label}</Link>
          ))}
        </nav>
        <div className="header-actions">
          {user ? (
            <>
              <span className="identity-chip"><span />{user.name}</span>
              <button type="button" className="signout" disabled={busy} onClick={signOut}>
                <LogOut size={16} aria-hidden="true" /> <span>{busy ? "Signing out" : "Sign out"}</span>
              </button>
            </>
          ) : (
            <Link className="button button-header" href="/login">Open console <ArrowUpRight size={16} aria-hidden="true" /></Link>
          )}
        </div>
      </div>
      {error && <p className="header-error page-wrap" role="alert">{error}</p>}
    </header>
  );
}
