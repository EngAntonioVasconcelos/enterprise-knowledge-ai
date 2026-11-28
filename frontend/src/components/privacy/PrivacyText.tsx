import type { Messages } from "@/i18n/pt-PT";
import { DATA_CONTROLLER, PRIVACY_CONTACT } from "@/lib/privacy";

/** The privacy notice: who is responsible, then what is kept and why. */
export function PrivacyText({ t }: { t: Messages["privacy"] }) {
  return (
    <article className="max-w-[68ch]">
      <h1 className="text-[2rem] leading-[1.15] font-semibold tracking-[-0.02em] text-balance">{t.title}</h1>
      <p className="mt-2 text-meta text-ink-faint">{t.updated}</p>
      <p className="mt-6 font-reading text-answer text-ink text-pretty">{t.intro}</p>

      <section aria-labelledby="privacy-who" className="mt-10 rounded-control border border-line bg-surface px-5 py-4">
        <h2 id="privacy-who" className="text-body font-semibold">{t.whoTitle}</h2>
        <p className="mt-1.5 text-body text-ink-soft text-pretty">
          {t.who(DATA_CONTROLLER)}{" "}
          <a href={`mailto:${PRIVACY_CONTACT}`} className="font-medium text-signal-deep underline underline-offset-2">
            {PRIVACY_CONTACT}
          </a>
          {"."}
        </p>
      </section>

      {t.sections.map((section, index) => (
        <section key={section.title} aria-labelledby={`privacy-${index}`} className="mt-10">
          <h2 id={`privacy-${index}`} className="text-lead font-semibold tracking-[-0.01em]">{section.title}</h2>
          <ul className="mt-3 grid gap-2.5">
            {section.items.map((item) => (
              <li key={item} className="border-l-2 border-line pl-4 font-reading text-body text-ink text-pretty">
                {item}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </article>
  );
}
