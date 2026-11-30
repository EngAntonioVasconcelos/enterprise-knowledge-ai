import type { Metadata } from "next";
import Link from "next/link";

import { Wordmark } from "@/components/Wordmark";
import { GuideText } from "@/components/guide/GuideText";
import { LanguageSwitch } from "@/components/shell/LanguageSwitch";
import { getMessages } from "@/i18n/server";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getMessages();
  return { title: t.guide.title };
}

// Open to everyone, signed in or not: the invitation links to it (C4, C5).
export default async function GuidePage() {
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
        <GuideText t={t.guide} privacyTitle={t.guide.privacyLink} />
      </div>
    </main>
  );
}
