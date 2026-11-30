"use client";

import { ReactNode } from "react";
import { AuthProvider } from "@/contexts/AuthContext";
import { LocaleProvider } from "@/contexts/LocaleContext";

export default function Providers({ children }: { children: ReactNode }) {
  return <LocaleProvider><AuthProvider>{children}</AuthProvider></LocaleProvider>;
}
