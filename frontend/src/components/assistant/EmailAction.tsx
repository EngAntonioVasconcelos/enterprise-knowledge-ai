"use client";

import { AlertTriangle, Mail, Send, Sparkles, X } from "lucide-react";
import { useEffect, useRef, useState, useTransition } from "react";

import type { EmailOutcome, EmailRequest, ReviewOutcome } from "@/app/(app)/assistente/actions";
import { useI18n } from "@/i18n/client";
import type { ActionProposal, Colleague, EmailRecipient, EmailReview } from "@/lib/api-types";

/** The server actions this card calls; a client component never imports server code. */
export type EmailTools = {
  send: (
    organizationId: string,
    actionId: string,
    decision: "confirm" | "cancel",
    email?: { subject: string; body: string; recipients: string[]; via: "eka" | "mailto"; externalOk: boolean },
  ) => Promise<EmailOutcome>;
  compose: (organizationId: string, actionId: string, request: EmailRequest) => Promise<ReviewOutcome>;
  check: (
    organizationId: string,
    actionId: string,
    request: EmailRequest & { subject: string; body: string },
  ) => Promise<ReviewOutcome>;
  colleagues: (organizationId: string) => Promise<Colleague[]>;
};

type Tone = "formal" | "neutral" | "friendly";
type Chosen = { value: string; label: string };
type Note =
  | "editing"
  | "expired"
  | "failed"
  | "tooMany"
  | "unavailable"
  | "invalid"
  | "refused"
  | "composeFailed"
  | "badAddress"
  | "max";
type Finished = { kind: "sent"; who: string } | { kind: "opened"; copied: boolean } | { kind: "cancelled" };
type Texts = ReturnType<typeof useI18n>["t"]["assistant"]["email"];

const MAX_RECIPIENTS = 3;
const MAILTO_LIMIT = 1800;
const ADDRESS = /^[^@\s<>,;"']+@[^@\s<>,;"']+\.[a-z]{2,}$/i;
const field =
  "w-full rounded-control border border-line-strong bg-surface px-3 py-2 text-body text-ink outline-none focus-visible:ring-2 focus-visible:ring-signal";

/** A mailto link the person's own e-mail program opens; a long message goes by the clipboard. */
export function mailtoLink(to: string[], subject: string, body: string, pasteHere: string) {
  const head = `mailto:${to.join(",")}?subject=${encodeURIComponent(subject)}`;
  const full = `${head}&body=${encodeURIComponent(body)}`;
  if (full.length <= MAILTO_LIMIT) return { url: full, copied: false };
  return { url: `${head}&body=${encodeURIComponent(pasteHere)}`, copied: true };
}

/**
 * E-mail a checked answer (ADR-009, Phases 2c and 2d). The draft starts
 * addressed to the person; they may add up to two people (an address or a
 * colleague), say what the e-mail is for and have the agent write it, and
 * edit everything. Before it leaves, the platform says who may not open a
 * source, who is outside the organization and which numbers are not in the
 * sources. It leaves only when they press a button: through their own
 * e-mail program, or through EKA when the platform sends e-mail.
 */
export function EmailAction({
  organizationId,
  action,
  tools,
}: {
  organizationId: string;
  action: ActionProposal;
  tools: EmailTools;
}) {
  const t = useI18n().t.assistant.email;
  const draft = action.draft;
  const own = draft?.recipient ?? "";
  const canCompose = draft?.can_compose === true;
  const canSend = draft?.can_send === true;

  const [open, setOpen] = useState(false);
  const [finished, setFinished] = useState<Finished | null>(null);
  const [note, setNote] = useState<Note>("editing");
  const [chosen, setChosen] = useState<Chosen[]>([{ value: own, label: `${own} (${t.me})` }]);
  const [typed, setTyped] = useState("");
  const [colleagues, setColleagues] = useState<Colleague[]>([]);
  const [objective, setObjective] = useState("");
  const [tone, setTone] = useState<Tone>("neutral");
  const [subject, setSubject] = useState(draft?.subject ?? "");
  const [body, setBody] = useState(draft?.body ?? "");
  const [review, setReview] = useState<EmailReview | null>(null);
  const [externalOk, setExternalOk] = useState(false);
  const [busy, setBusy] = useState<"compose" | "check" | "send" | null>(null);
  const [, startTransition] = useTransition();
  const asked = useRef(false);

  useEffect(() => {
    if (!open || !canCompose || asked.current) return;
    asked.current = true;
    tools.colleagues(organizationId).then((found) => setColleagues(found));
  }, [open, canCompose, organizationId, tools]);

  if (!draft) return null;
  const values = chosen.map((c) => c.value);

  const failed = (outcome: ReviewOutcome | EmailOutcome, fallback: Note) => {
    if (!("failure" in outcome)) return false;
    const map: Record<string, Note> = {
      tooMany: "tooMany",
      unavailable: "unavailable",
      expired: "expired",
      refused: "refused",
      invalid: fallback,
    };
    setNote(map[outcome.failure] ?? fallback);
    return true;
  };

  const runCheck = (next: string[]) => {
    if (!canCompose) return;
    setBusy("check");
    startTransition(async () => {
      const outcome = await tools.check(organizationId, action.id, { recipients: next, subject, body, objective });
      setBusy(null);
      if (failed(outcome, "badAddress")) return;
      if ("review" in outcome) setReview(outcome.review);
    });
  };

  const addRecipient = (value: string, label: string) => {
    if (values.includes(value)) return;
    if (chosen.length >= MAX_RECIPIENTS) {
      setNote("max");
      return;
    }
    const next = [...chosen, { value, label }];
    setChosen(next);
    setNote("editing");
    runCheck(next.map((c) => c.value));
  };

  const addTyped = () => {
    const address = typed.trim().toLowerCase();
    if (!address) return;
    if (!ADDRESS.test(address)) {
      setNote("badAddress");
      return;
    }
    setTyped("");
    addRecipient(address, address);
  };

  const removeRecipient = (value: string) => {
    const next = chosen.filter((c) => c.value !== value);
    if (!next.length) return;
    setChosen(next);
    setNote("editing");
    runCheck(next.map((c) => c.value));
  };

  const compose = () => {
    setBusy("compose");
    setNote("editing");
    startTransition(async () => {
      const outcome = await tools.compose(organizationId, action.id, { recipients: values, objective, tone });
      setBusy(null);
      if (failed(outcome, "composeFailed")) return;
      if ("review" in outcome) {
        setReview(outcome.review);
        setSubject(outcome.review.subject);
        setBody(outcome.review.body);
      }
    });
  };

  const send = (via: "eka" | "mailto" | "cancel") => {
    if (via !== "cancel" && (!subject.trim() || !body.trim())) {
      setNote("invalid");
      return;
    }
    setBusy("send");
    startTransition(async () => {
      const outcome =
        via === "cancel"
          ? await tools.send(organizationId, action.id, "cancel")
          : await tools.send(organizationId, action.id, "confirm", { subject, body, recipients: values, via, externalOk });
      setBusy(null);
      if (failed(outcome, "refused") || !("status" in outcome)) return;
      if (outcome.status === "cancelled") return setFinished({ kind: "cancelled" });
      if (outcome.status === "expired") return setNote("expired");
      if (outcome.status !== "done") return setNote("failed");
      const addresses = review?.recipients.map((r) => r.address) ?? [own];
      if (via === "mailto") {
        const link = mailtoLink(addresses, subject, body, t.pasteHere);
        if (link.copied) await navigator.clipboard?.writeText(body).catch(() => undefined);
        window.location.href = link.url;
        return setFinished({ kind: "opened", copied: link.copied });
      }
      setFinished({ kind: "sent", who: addresses.join(", ") });
    });
  };

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="mt-4 ml-3 inline-flex h-9 items-center gap-2 rounded-control border border-line bg-surface px-3.5 text-body font-medium text-ink transition-colors hover:border-signal hover:text-signal-deep"
      >
        <Mail aria-hidden className="size-4 text-signal" />
        {t.open}
      </button>
    );
  }
  if (finished) {
    const said =
      finished.kind === "sent"
        ? t.done(finished.who)
        : finished.kind === "opened"
          ? finished.copied
            ? `${t.opened} ${t.copied}`
            : t.opened
          : t.cancelled;
    return (
      <p role="status" className="mt-4 flex items-center gap-2 text-body text-ink-soft">
        <Mail aria-hidden className="size-4 text-signal" />
        {said}
      </p>
    );
  }

  const external = review?.needs_external_ok === true;
  const blocked = review?.recipients.some((r) => r.blocked) === true;
  // Someone besides the person, not checked yet: wait for the check.
  const unchecked = busy === "check" || (canCompose && values.length > 1 && !review);
  const working = busy !== null;
  const otherColleagues = colleagues.filter((c) => !values.includes(c.user_id));

  return (
    <section aria-label={t.title} className="mt-4 rounded-control border border-line bg-surface px-5 py-4">
      <h3 className="flex items-center gap-2 text-body font-semibold">
        <Mail aria-hidden className="size-5 text-signal" />
        {t.title}
      </h3>

      <fieldset className="mt-3">
        <legend className="text-meta text-ink-soft">{t.to}</legend>
        <ul className="mt-1.5 flex flex-wrap gap-2">
          {chosen.map((c) => (
            <li
              key={c.value}
              className="inline-flex items-center gap-1 rounded-full border border-line bg-paper px-3 py-1 text-meta text-ink"
            >
              {c.label}
              {canCompose && c.value !== own ? (
                <button
                  type="button"
                  onClick={() => removeRecipient(c.value)}
                  aria-label={t.remove(c.label)}
                  className="rounded-full p-0.5 text-ink-faint hover:text-ink"
                >
                  <X aria-hidden className="size-3.5" />
                </button>
              ) : null}
            </li>
          ))}
        </ul>
        {canCompose && chosen.length < MAX_RECIPIENTS ? (
          <div className="mt-2 flex flex-wrap gap-2">
            <div className="flex w-full gap-2 sm:w-80">
              <input
                type="email"
                value={typed}
                placeholder={t.addPlaceholder}
                aria-label={t.addPlaceholder}
                onChange={(event) => setTyped(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    event.preventDefault();
                    addTyped();
                  }
                }}
                className={`${field} min-w-0 flex-1`}
              />
              <button
                type="button"
                onClick={addTyped}
                className="shrink-0 rounded-control border border-line px-3 text-body text-ink hover:border-signal"
              >
                {t.add}
              </button>
            </div>
            {otherColleagues.length ? (
              <select
                aria-label={t.colleague}
                value=""
                onChange={(event) => {
                  const picked = otherColleagues.find((c) => c.user_id === event.target.value);
                  if (picked) addRecipient(picked.user_id, picked.full_name);
                }}
                className={`${field} max-w-56`}
              >
                <option value="">{t.colleague}</option>
                {otherColleagues.map((c) => (
                  <option key={c.user_id} value={c.user_id}>
                    {c.full_name}
                  </option>
                ))}
              </select>
            ) : null}
          </div>
        ) : null}
      </fieldset>

      {canCompose ? (
        <div className="mt-4 grid gap-3 rounded-control bg-paper px-4 py-3">
          <label className="grid gap-1.5 text-meta text-ink-soft">
            {t.objective}
            <input
              value={objective}
              maxLength={500}
              placeholder={t.objectivePlaceholder}
              onChange={(event) => setObjective(event.target.value)}
              className={field}
            />
          </label>
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-meta text-ink-soft" id={`tone-${action.id}`}>
              {t.tone}
            </span>
            <div role="radiogroup" aria-labelledby={`tone-${action.id}`} className="inline-flex rounded-control border border-line">
              {(["formal", "neutral", "friendly"] as const).map((value) => (
                <button
                  key={value}
                  type="button"
                  role="radio"
                  aria-checked={tone === value}
                  onClick={() => setTone(value)}
                  className={`h-8 px-3 text-meta first:rounded-l-control last:rounded-r-control ${
                    tone === value ? "bg-signal text-white" : "text-ink-soft hover:text-ink"
                  }`}
                >
                  {t.tones[value]}
                </button>
              ))}
            </div>
            <button
              type="button"
              onClick={compose}
              disabled={working}
              className="ml-auto inline-flex h-9 items-center gap-2 rounded-control border border-signal px-3.5 text-body font-medium text-signal-deep hover:bg-signal hover:text-white disabled:cursor-not-allowed disabled:opacity-60"
            >
              <Sparkles aria-hidden className="size-4" />
              {busy === "compose" ? t.composing : t.compose}
            </button>
          </div>
        </div>
      ) : null}

      <label className="mt-4 grid gap-1.5 text-meta text-ink-soft">
        {t.subject}
        <input
          value={subject}
          maxLength={200}
          onChange={(event) => setSubject(event.target.value)}
          onBlur={() => (review ? runCheck(values) : undefined)}
          className={field}
        />
      </label>
      <label className="mt-3 grid gap-1.5 text-meta text-ink-soft">
        {t.body}
        <textarea
          value={body}
          maxLength={20000}
          rows={9}
          onChange={(event) => setBody(event.target.value)}
          onBlur={() => (review ? runCheck(values) : undefined)}
          className={`${field} font-reading leading-relaxed`}
        />
      </label>

      <Warnings review={review} t={t} />

      {external ? (
        <label className="mt-3 flex items-start gap-2 text-body text-ink">
          <input
            type="checkbox"
            checked={externalOk}
            onChange={(event) => setExternalOk(event.target.checked)}
            className="mt-1 size-4 accent-signal"
          />
          {t.externalOk}
        </label>
      ) : null}

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => send("mailto")}
          disabled={working || unchecked || (external && !externalOk)}
          className="inline-flex h-9 items-center gap-2 rounded-control bg-ink px-4 text-body font-medium text-white transition-colors hover:bg-signal-deep disabled:cursor-not-allowed disabled:bg-line-strong"
        >
          <Mail aria-hidden className="size-4" />
          {t.openMail}
        </button>
        {canSend ? (
          <button
            type="button"
            onClick={() => send("eka")}
            disabled={working || unchecked || blocked || (external && !externalOk)}
            className="inline-flex h-9 items-center gap-2 rounded-control border border-line-strong px-4 text-body font-medium text-ink hover:border-signal disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Send aria-hidden className="size-4" />
            {busy === "send" ? t.working : t.send}
          </button>
        ) : null}
        <button
          type="button"
          onClick={() => send("cancel")}
          disabled={working}
          className="h-9 rounded-control px-3 text-body font-medium text-ink-soft hover:text-ink"
        >
          {t.cancel}
        </button>
      </div>
      <p className="mt-3 text-meta text-ink-faint">{busy === "check" ? t.checking : canSend ? t.note : t.noPlatform}</p>
      {note !== "editing" ? (
        <p role="status" className="mt-2 text-body text-caution">
          {t[note]}
        </p>
      ) : null}
    </section>
  );
}

function Warnings({ review, t }: { review: EmailReview | null; t: Texts }) {
  if (!review) return null;
  const lines: string[] = [];
  for (const recipient of review.recipients) {
    const said = describe(recipient, t);
    if (said) lines.push(`${recipient.name ?? recipient.address}: ${said}`);
  }
  if (review.unsupported_numbers.length) lines.push(t.numbers(review.unsupported_numbers.join(", ")));
  if (!lines.length) return null;
  return (
    <ul aria-label={t.checksTitle} className="mt-3 grid gap-1.5 rounded-control border border-caution/30 bg-caution-wash px-4 py-3">
      {lines.map((line) => (
        <li key={line} className="flex items-start gap-2 text-meta text-ink">
          <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0 text-caution" />
          {line}
        </li>
      ))}
    </ul>
  );
}

function describe(recipient: EmailRecipient, t: Texts) {
  if (recipient.blocked === "no_access") {
    if (!recipient.data_allowed && recipient.missing_sources === 0) return t.noData;
    return recipient.missing_sources === 1 ? t.noAccessOne : t.noAccessMany(recipient.missing_sources);
  }
  if (recipient.blocked === "domain_not_allowed") return `${t.external}; ${t.domain}`;
  if (recipient.blocked === "viewer") return t.viewer;
  if (recipient.kind === "external") return t.external;
  return null;
}
