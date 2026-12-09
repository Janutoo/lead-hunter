import { cookies, headers } from "next/headers";
import { Suspense } from "react";
import { AppShell } from "@/components/shell/app-shell";
import { LangProvider } from "@/lib/i18n";
import { LANG_COOKIE, pickLang } from "@/lib/lang";

function ShellFallback() {
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[232px_1fr]">
      <div className="hidden bg-ink lg:block" />
      <div />
    </div>
  );
}

/** Reads the language per request (cookie, else Accept-Language), inside the Suspense boundary. */
async function WithLang({ children }: { children: React.ReactNode }) {
  const [cookieStore, headerStore] = await Promise.all([cookies(), headers()]);
  const lang = pickLang(cookieStore.get(LANG_COOKIE)?.value, headerStore.get("accept-language"));
  return <LangProvider initial={lang}>{children}</LangProvider>;
}

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<ShellFallback />}>
      <WithLang>
        <AppShell>{children}</AppShell>
      </WithLang>
    </Suspense>
  );
}
