"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { useSession } from "./Session";

export function LaunchLink({ label = "Open the demo" }: { label?: string }) {
  const { user } = useSession();
  return (
    <Link className="button button-primary" href={user ? (user.role === "student" ? "/workspace" : "/security") : "/login"}>
      {label} <ArrowRight size={18} aria-hidden="true" />
    </Link>
  );
}
