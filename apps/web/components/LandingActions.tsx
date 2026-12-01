"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { useSession } from "./Session";

export function LaunchLink() {
  const { user } = useSession();
  return (
    <Link className="button button-primary" href={user ? (user.role === "student" ? "/workspace" : "/security") : "/login"}>
      Open workspace <ArrowRight size={16} aria-hidden="true" />
    </Link>
  );
}
