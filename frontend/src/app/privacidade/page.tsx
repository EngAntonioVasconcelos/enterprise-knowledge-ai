import type { Metadata } from "next";
import Link from "next/link";

import { Wordmark } from "@/components/Wordmark";
import { PrivacyText } from "@/components/privacy/PrivacyText";
import { LanguageSwitch } from "@/components/shell/LanguageSwitch";
import { getMessages } from "@/i18n/server";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getMessages();
  return { title: t.privacy.link };
}

// Open to everyone, signed in or not: it is linked from the entry page.
export default async function PrivacyPage() {
  const { t } = await getMessages();
  return (
    <main className="mx-auto max-w-3xl px-6 py-12 lg:py-16">
      <div className="flex items-center justify-between gap-6">
        <Link href="/" aria-label={t.privacy.back} className="rounded-control outline-none focus-visible:ring-2 focus-visible:ring-signal">
          <Wordmark />
        </Link>
        <LanguageSwitch align="end" />
      </div>
      <div className="mt-12">
        <PrivacyText t={t.privacy} />
      </div>
      <p className="mt-14 border-t border-line pt-6 text-meta">
        <Link href="/" className="text-ink-soft underline underline-offset-2 hover:text-ink">{t.privacy.back}</Link>
      </p>
    </main>
  );
}
