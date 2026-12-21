import { useSuspenseQuery } from '@tanstack/react-query'
import { type ReactNode, useId, useState } from 'react'

import { Scroll } from '@/components/layout'
import { Button } from '@/components/ui/button'
import { Pill } from '@/components/ui/pill'
import { longDate, sentence } from '@/lib/format'
import {
  clientQueries,
  useClient,
  useSaveFileText,
  useSaveIdentity,
  useSaveRules,
  useSaveSkill,
} from '@/lib/queries'
import { cn } from '@/lib/utils'

import { inClientFolder } from '../runs/runs'
import { DoNotContactEditor, FactSheetEditor, InboxDaysSection } from './data-files'
import { EditButton, SaveBar, useEditInPlace } from './edit-in-place'
import { IdentityForm, type Rules, RulesForm, SkillForm, WordsForm } from './forms'
import { Section, TABLE, TD, TH } from './section'
import { partName, problemWith, ruleValue, type Setup, type SetupProblem, validity } from './setup'

/**
 * Setup: what the pipeline works from for this Client, read from its folder each time the screen
 * loads. Every part but the Guarantees is edited in place: the rules, the identity and the Skill in
 * forms, the Fact sheet, the do-not-contact list and the inbox days as their files. A rules,
 * identity or Skill file a run would stop on is edited as text until it passes, when its form
 * returns. Each save writes the Client's file, checked as a run reads it. It scrolls as one page
 * under the top bar.
 */
export function SetupScreen() {
  const client = useClient()
  const setup = useSuspenseQuery(clientQueries.setup(client)).data
  const valid = validity(setup)

  return (
    <Scroll>
      <div className="flex flex-col gap-6 px-9 pt-8 pb-10">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="min-w-0 flex-[1_1_480px]">
            <h1 className="serif m-0 text-34">Setup</h1>
            <p className="mt-1.5 mb-0 max-w-[720px] text-14 text-fg-secondary">
              What the pipeline works from for this Client. It is read from the Client's folder each
              time this screen loads. Edit a part here, or change it in its file; the next run uses
              the new value.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Pill tone={valid.valid ? 'green' : 'red'} dot>
              {valid.label}
            </Pill>
          </div>
        </div>
        {setup.problems.map((problem) => (
          <StopBanner key={problem.path} problem={problem} />
        ))}
        <div className="flex flex-wrap items-start gap-6">
          <div className="flex min-w-0 flex-[3_1_520px] flex-col gap-6">
            <RulesSection setup={setup} />
            <FactSheetSection setup={setup} />
            <NeverContactSection setup={setup} />
            <InboxDaysSection />
          </div>
          <div className="flex min-w-0 flex-[2_1_340px] flex-col gap-6">
            <SkillSection setup={setup} />
            <IdentitySection setup={setup} />
            <WordsSection setup={setup} />
          </div>
        </div>
      </div>
    </Scroll>
  )
}

/** A file a run would stop on, with the cause the run would stop with and the file, named from
 * inside the Client's folder as a refused save names it. */
function StopBanner({ problem }: { problem: SetupProblem }) {
  const file = inClientFolder(problem.path, useClient())
  return (
    <div
      role="alert"
      className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3 rounded-md border border-warn-fg/25 bg-warn-bg px-5 py-[18px]"
    >
      <div className="min-w-0 flex-[1_1_420px]">
        <div className="serif text-24 text-warn-deep">A run would stop on {partName(problem.part)}</div>
        <p className="mt-1.5 mb-0 text-13 leading-5 text-warn-deep">{problem.cause}</p>
      </div>
      <span className="rounded border border-warn-fg/25 bg-white px-2.5 py-1.5 font-mono text-12 break-all text-warn-deep">
        {file}
      </span>
    </div>
  )
}

/** In place of a part whose file a run would stop on. */
function NotShown({ problem, children }: { problem: SetupProblem; children?: ReactNode }) {
  const file = inClientFolder(problem.path, useClient())
  return (
    <div className="flex flex-col gap-1 px-5 pb-5 text-13 text-fg-secondary">
      <p className="m-0">
        {sentence(partName(problem.part))} cannot be used: {problem.cause}.
      </p>
      {children}
      <span className="font-mono text-12 break-all text-fg-muted">{file}</span>
    </div>
  )
}

/** The Edit as text button, in place of Edit, for a part whose file a run would stop on. */
function EditAsTextButton({ onClick }: { onClick: () => void }) {
  return (
    <Button size="sm" variant="secondary" onClick={onClick}>
      Edit as text
    </Button>
  )
}

/**
 * A file a run would stop on, as its text in a box, saved word for word through the same checks
 * as any save: refused with the run's message until a run would read it. Once it passes, the
 * setup is read again and the part's form returns.
 */
function EditAsText({ problem, onDone }: { problem: SetupProblem; onDone: () => void }) {
  const id = useId()
  const client = useClient()
  const save = useSaveFileText(client)
  const [text, setText] = useState(problem.text ?? '')
  const [refusal, setRefusal] = useState<string>()
  return (
    <div className="flex flex-col gap-3.5 px-5 pb-5">
      <p className="m-0 text-13 text-fg-secondary">
        {sentence(partName(problem.part))} cannot be used: {problem.cause}.
      </p>
      <label htmlFor={id} className="font-mono text-12 break-all text-fg-secondary">
        {inClientFolder(problem.path, client)}
      </label>
      <textarea
        id={id}
        value={text}
        spellCheck={false}
        rows={Math.min(Math.max(text.split('\n').length + 1, 6), 24)}
        onChange={(event) => setText(event.target.value)}
        className="w-full resize-y rounded-md border border-line-input bg-white px-3 py-2.5 font-mono text-12 leading-5 whitespace-pre text-fg-body"
      />
      <SaveBar
        note="Saved word for word, once a run would read it. Then the form returns."
        refusal={refusal}
        pending={save.isPending}
        onCancel={onDone}
        onSave={() => {
          if (save.isPending) return
          setRefusal(undefined)
          save.mutate({ part: problem.part, text }, { onSuccess: onDone, onError: (error) => setRefusal(error.message) })
        }}
      />
    </div>
  )
}

/** A section's form, opened in place where the section's content stood, with Save and Cancel. */
function EditForm({
  edit,
  onSave,
  children,
}: {
  edit: { refusal: string | undefined; pending: boolean; cancel: () => void }
  onSave: () => void
  children: ReactNode
}) {
  return (
    <div className="flex flex-col gap-5 px-5 pb-5">
      {children}
      <div className="border-t border-line pt-3.5">
        <SaveBar
          note="Saving checks the file as a run reads it. The next run uses it; earlier runs keep their decisions."
          refusal={edit.refusal}
          pending={edit.pending}
          onCancel={edit.cancel}
          onSave={onSave}
        />
      </div>
    </div>
  )
}

/** The Fact names a first email can leave out: the Fact sheet's, when it can be read. */
function factNames(setup: Setup): string[] {
  return setup.fact_sheet?.facts.map((fact) => fact.name) ?? []
}

function SubHeading({ title, note, children }: { title: string; note: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <h3 className="m-0 text-13 font-semibold text-ink">{title}</h3>
      <p className="m-0 text-13 text-fg-muted">{note}</p>
      {children}
    </div>
  )
}

/** What the Rules form edits; the rest of the rules file is the Words and topics form's. */
function rulesPart({ columns, field_rules, judgement_rules, first_email_leaves_out }: Rules) {
  return { columns, field_rules, judgement_rules, first_email_leaves_out }
}

function RulesSection({ setup }: { setup: Setup }) {
  const problem = problemWith(setup, 'rules')
  const edit = useEditInPlace(useSaveRules(useClient()))
  const [asText, setAsText] = useState(false)
  const { rules } = setup
  return (
    <Section
      label="Rules"
      note="From the rules file"
      action={
        rules
          ? !edit.editing && <EditButton onClick={() => edit.open(rules)} />
          : problem && !asText && <EditAsTextButton onClick={() => setAsText(true)} />
      }
    >
      {rules === null ? (
        problem &&
        (asText ? <EditAsText problem={problem} onDone={() => setAsText(false)} /> : <NotShown problem={problem} />)
      ) : edit.editing ? (
        <EditForm edit={edit} onSave={() => edit.editing && edit.save({ ...rules, ...rulesPart(edit.editing) })}>
          <RulesForm value={edit.editing} onChange={edit.change} factNames={factNames(setup)} />
        </EditForm>
      ) : (
        <>
          <div className="px-5 pb-2.5">
            <SubHeading
              title="Field rules"
              note="Checked in code, in this order. The first one a Prospect fails decides the skip. A row in a later list that fails one marked to withdraw withdraws its Business's waiting Draft."
            />
          </div>
          <div className="relative overflow-x-auto border-y border-line-subtle">
            <table aria-label="Field rules" className={cn(TABLE, 'min-w-[680px]')}>
              <thead>
                <tr>
                  <th scope="col" className={cn(TH, 'w-[5%]')}>
                    #
                  </th>
                  <th scope="col" className={cn(TH, 'w-[20%]')}>
                    Rule
                  </th>
                  <th scope="col" className={cn(TH, 'w-[15%]')}>
                    Field
                  </th>
                  <th scope="col" className={cn(TH, 'w-[15%]')}>
                    Test
                  </th>
                  <th scope="col" className={cn(TH, 'w-[29%]')}>
                    Value
                  </th>
                  <th scope="col" className={cn(TH, 'w-[16%]')}>
                    Withdraws a waiting Draft
                  </th>
                </tr>
              </thead>
              <tbody>
                {rules.field_rules.length === 0 && (
                  <tr>
                    <td colSpan={6} className={cn(TD, 'text-fg-muted')}>
                      The rules file has no Field rules.
                    </td>
                  </tr>
                )}
                {rules.field_rules.map((rule, index) => (
                  <tr key={`${index}-${rule.name}`}>
                    <td className={cn(TD, 'text-fg-muted tabular-nums')}>{index + 1}</td>
                    <th scope="row" className={cn(TD, 'font-medium text-ink')}>
                      {rule.name}
                    </th>
                    <td className={cn(TD, 'font-mono text-12 text-fg-secondary')}>{rule.field}</td>
                    <td className={cn(TD, 'text-fg-secondary')}>{rule.operator}</td>
                    <td className={cn(TD, 'text-fg-body')}>{ruleValue(rule)}</td>
                    <td className={cn(TD, 'text-fg-secondary')}>{rule.withdraws_queued_draft ? 'Yes' : 'No'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex flex-col gap-2 border-b border-line-subtle px-5 py-[18px]">
            <SubHeading
              title="Judgement rules"
              note="Plain sentences the Decider applies to every Prospect that passes the Field rules."
            />
            {rules.judgement_rules.length === 0 ? (
              <p className="m-0 text-13 text-fg-muted">The rules file has no Judgement rules.</p>
            ) : (
              <ol className="mt-1 mb-0 list-decimal pl-5 text-14 text-fg-body">
                {rules.judgement_rules.map((rule) => (
                  <li key={rule}>{rule}</li>
                ))}
              </ol>
            )}
          </div>
          <div className="flex flex-col gap-2 border-b border-line-subtle px-5 py-[18px]">
            <SubHeading
              title="Columns"
              note="Which column of the Prospect list holds each field the rules use."
            />
            <dl className="mt-1 mb-0 grid grid-cols-[max-content_minmax(0,1fr)] gap-x-4 gap-y-1 font-mono text-12">
              {rules.columns.map((mapped) => (
                <div key={mapped.field} className="contents">
                  <dt className="text-fg-secondary">{mapped.field}</dt>
                  <dd className="m-0 [overflow-wrap:anywhere] text-ink">{mapped.column}</dd>
                </div>
              ))}
            </dl>
          </div>
          <div className="flex flex-col gap-2 border-b border-line-subtle px-5 py-[18px]">
            <SubHeading
              title="First emails leave out"
              note="Facts the Writer is never shown for a first email."
            >
              <div className="mt-1.5">
                <Chips items={rules.first_email_leaves_out} none="Every Fact can be used." />
              </div>
            </SubHeading>
          </div>
        </>
      )}
      <div className="flex flex-col gap-2 rounded-b-md bg-surface-alt px-5 pt-[18px] pb-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="m-0 text-13 font-semibold text-ink">Guarantees</h3>
          <span className="text-12 text-fg-muted">Fixed in code for every Client</span>
        </div>
        <p className="m-0 text-13 text-fg-muted">No file and no setting switches these off.</p>
        <ul className="mt-1 mb-0 list-disc pl-5 text-14 text-fg-body">
          {setup.guarantees.map((guarantee) => (
            <li key={guarantee}>{guarantee}</li>
          ))}
        </ul>
      </div>
    </Section>
  )
}

function FactSheetSection({ setup }: { setup: Setup }) {
  const [editing, setEditing] = useState(false)
  const sheet = setup.fact_sheet
  // Without a problem in the Fact sheet file, a Fact changes file left it out: the first inbox
  // problem, as the API reads the Fact changes before the inbox dates.
  const problem = problemWith(setup, 'fact sheet') ?? (sheet === null ? problemWith(setup, 'inbox') : undefined)
  const note =
    sheet === null
      ? undefined
      : sheet.as_at === null
        ? 'No run yet, so no change is applied'
        : `In force for the run of ${longDate(sheet.as_at)}`
  return (
    <Section
      label="Fact sheet"
      note={note}
      action={!editing && <EditButton onClick={() => setEditing(true)} />}
    >
      <p className="-mt-2.5 mb-0 px-5 pb-3.5 text-13 text-fg-muted">
        The only source of answers. The file itself is never rewritten by a run; changes are applied
        on top of it by date.
      </p>
      {editing && <FactSheetEditor onDone={() => setEditing(false)} />}
      {sheet === null ? (
        problem && (
          <NotShown problem={problem}>
            <p className="m-0">No Fact sheet means no Drafts: every run stops before drafting.</p>
          </NotShown>
        )
      ) : (
        <div className="relative overflow-x-auto border-t border-line-subtle">
          <table className={cn(TABLE, 'min-w-[600px]')}>
            <thead>
              <tr>
                <th scope="col" className={cn(TH, 'w-[22%]')}>
                  Fact
                </th>
                <th scope="col" className={cn(TH, 'w-[54%]')}>
                  Detail
                </th>
                <th scope="col" className={cn(TH, 'w-[24%]')}>
                  Changed
                </th>
              </tr>
            </thead>
            <tbody>
              {sheet.facts.map((fact) => (
                <tr key={fact.name}>
                  <th scope="row" className={cn(TD, 'font-medium text-ink')}>
                    {fact.name}
                  </th>
                  <td className={cn(TD, 'text-fg-body')}>{fact.detail}</td>
                  <td className={TD}>
                    {fact.changed_on && (
                      <div className="flex flex-col items-start gap-0.5">
                        <Pill tone="amber">{longDate(fact.changed_on)}</Pill>
                        {fact.was && <span className="text-12 text-fg-muted">Was: {fact.was}</span>}
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Section>
  )
}

function NeverContactSection({ setup }: { setup: Setup }) {
  const [editing, setEditing] = useState(false)
  const problem = problemWith(setup, 'do-not-contact list')
  return (
    <Section
      label="Never contact"
      action={!editing && <EditButton onClick={() => setEditing(true)} />}
    >
      <p className="-mt-2.5 mb-0 px-5 pb-3.5 text-13 text-fg-muted">
        Suppressed Businesses, by email domain. A Stop is permanent and nothing here undoes one.
        Edit changes the do-not-contact list.
      </p>
      {editing && <DoNotContactEditor onDone={() => setEditing(false)} />}
      {problem && <NotShown problem={problem} />}
      <div className="relative overflow-x-auto border-t border-line-subtle">
        <table className={cn(TABLE, 'min-w-[520px]')}>
          <thead>
            <tr>
              <th scope="col" className={cn(TH, 'w-[40%]')}>
                Domain
              </th>
              <th scope="col" className={cn(TH, 'w-[36%]')}>
                Source
              </th>
              <th scope="col" className={cn(TH, 'w-[24%]')}>
                Since
              </th>
            </tr>
          </thead>
          <tbody>
            {setup.never_contact.length === 0 && (
              <tr>
                <td colSpan={3} className={cn(TD, 'text-fg-muted')}>
                  No Business is on the never-contact list.
                </td>
              </tr>
            )}
            {setup.never_contact.map((entry) => (
              <tr key={`${entry.source}-${entry.domain}`}>
                <th scope="row" className={cn(TD, 'font-mono text-12 text-ink')}>
                  {entry.domain}
                </th>
                <td className={cn(TD, 'text-fg-secondary')}>
                  {entry.source === 'stop' ? (
                    <Pill tone="red" dot>
                      Stop, from a reply
                    </Pill>
                  ) : (
                    'Do-not-contact list'
                  )}
                </td>
                <td className={cn(TD, 'text-fg-secondary tabular-nums')}>
                  {entry.since === null ? (
                    <span className="text-fg-muted">Not given</span>
                  ) : (
                    longDate(entry.since)
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  )
}

function Details({ rows }: { rows: [string, ReactNode, string?][] }) {
  return (
    <dl className="m-0 grid grid-cols-[112px_minmax(0,1fr)] gap-x-3 gap-y-2.5 text-13">
      {rows.map(([term, value, className]) => (
        <div key={term} className="contents">
          <dt className="text-fg-muted">{term}</dt>
          <dd className={cn('m-0 [overflow-wrap:anywhere] text-ink', className)}>{value}</dd>
        </div>
      ))}
    </dl>
  )
}

function SkillSection({ setup }: { setup: Setup }) {
  const [whole, setWhole] = useState(false)
  const bodyId = useId()
  const problem = problemWith(setup, 'skill')
  const edit = useEditInPlace(useSaveSkill(useClient()))
  const [asText, setAsText] = useState(false)
  const { skill } = setup
  return (
    <Section
      label="Skill"
      note="SKILL.md"
      mono
      className={edit.editing || asText ? undefined : 'pb-5'}
      action={
        skill
          ? !edit.editing && <EditButton onClick={() => edit.open(skill)} />
          : problem && !asText && <EditAsTextButton onClick={() => setAsText(true)} />
      }
    >
      {skill === null ? (
        problem &&
        (asText ? <EditAsText problem={problem} onDone={() => setAsText(false)} /> : <NotShown problem={problem} />)
      ) : edit.editing ? (
        <EditForm edit={edit} onSave={() => edit.editing && edit.save(edit.editing)}>
          <SkillForm value={edit.editing} onChange={edit.change} />
        </EditForm>
      ) : (
        <div className="flex flex-col gap-3.5 px-5">
          <Details
            rows={[
              ['Name', skill.name, 'font-mono text-12'],
              ['Description', skill.description],
              ['Used by', 'The Writer, on every Draft'],
            ]}
          />
          <div
            id={bodyId}
            className={cn(
              'rounded border border-line-subtle bg-page px-4 py-3.5 text-13 leading-5 whitespace-pre-wrap text-fg-body',
              !whole && 'max-h-[260px] overflow-hidden',
            )}
          >
            {skill.body}
          </div>
          <Button
            variant="link"
            size="link"
            className="self-start"
            aria-expanded={whole}
            aria-controls={bodyId}
            onClick={() => setWhole(!whole)}
          >
            {whole ? 'Show less' : 'Show the whole file'}
          </Button>
        </div>
      )}
    </Section>
  )
}

function IdentitySection({ setup }: { setup: Setup }) {
  const problem = problemWith(setup, 'identity')
  const edit = useEditInPlace(useSaveIdentity(useClient()))
  const [asText, setAsText] = useState(false)
  const { identity } = setup
  return (
    <Section
      label="Identity"
      note="From the identity file"
      className={edit.editing || asText ? undefined : 'pb-5'}
      action={
        identity
          ? !edit.editing && <EditButton onClick={() => edit.open(identity)} />
          : problem && !asText && <EditAsTextButton onClick={() => setAsText(true)} />
      }
    >
      {identity === null ? (
        problem &&
        (asText ? <EditAsText problem={problem} onDone={() => setAsText(false)} /> : <NotShown problem={problem} />)
      ) : edit.editing ? (
        <EditForm edit={edit} onSave={() => edit.editing && edit.save(edit.editing)}>
          <IdentityForm value={edit.editing} onChange={edit.change} />
        </EditForm>
      ) : (
        <div className="flex flex-col gap-3.5 px-5">
          <Details
            rows={[
              ['Name', identity.name, 'font-medium'],
              ...(identity.tagline ? [['Under the name', identity.tagline] as [string, string]] : []),
              ['Sender', identity.sender_name],
              ['First subject', identity.first_email_subject],
              ['Sign-off', identity.sign_off, 'whitespace-pre-line'],
              ['Unsubscribe line', identity.unsubscribe_line],
            ]}
          />
          <p className="m-0 text-13 text-fg-muted">
            Code adds the subject and the unsubscribe line to every Draft. The Writer cannot change
            either.
          </p>
        </div>
      )}
    </Section>
  )
}

function Chips({
  items,
  mono = false,
  shown = (item) => item,
  none = 'None in the rules file.',
}: {
  items: string[]
  mono?: boolean
  shown?: (item: string) => string
  none?: string
}) {
  if (items.length === 0) return <p className="m-0 text-13 text-fg-muted">{none}</p>
  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map((item) => (
        <span
          key={item}
          className={cn(
            'rounded border border-line-subtle bg-page px-2 py-[3px] text-12 text-neutral-fg',
            mono && 'font-mono',
          )}
        >
          {shown(item)}
        </span>
      ))}
    </div>
  )
}

/** What the Words and topics form edits; the rest of the rules file is the Rules form's. */
function wordsPart({ handoff_topics, stop_keywords, promise_wording }: Rules) {
  return { handoff_topics, stop_keywords, promise_wording }
}

function WordsSection({ setup }: { setup: Setup }) {
  const problem = problemWith(setup, 'rules')
  const edit = useEditInPlace(useSaveRules(useClient()))
  const { rules } = setup
  return (
    <Section
      label="Words and topics"
      note="From the rules file"
      className={edit.editing ? undefined : 'pb-5'}
      action={rules && !edit.editing && <EditButton onClick={() => edit.open(rules)} />}
    >
      {rules === null ? (
        problem && <NotShown problem={problem} />
      ) : edit.editing ? (
        <EditForm edit={edit} onSave={() => edit.editing && edit.save({ ...rules, ...wordsPart(edit.editing) })}>
          <WordsForm value={edit.editing} onChange={edit.change} />
        </EditForm>
      ) : (
        <div className="flex flex-col gap-[18px] px-5">
          <SubHeading
            title="Hand-off topics"
            note="Always passed to a person, never answered from the Fact sheet."
          >
            <div className="mt-1.5">
              <Chips items={rules.handoff_topics} shown={sentence} />
            </div>
          </SubHeading>
          <SubHeading
            title="Stop keywords"
            note="A reply with any of these is a Stop without a model call. The Decider catches other wording."
          >
            <div className="mt-1.5">
              <Chips items={rules.stop_keywords} mono />
            </div>
          </SubHeading>
          <SubHeading
            title="Promise wording"
            note="A Draft with any of these fails its code check and goes to a person."
          >
            <div className="mt-1.5">
              <Chips items={rules.promise_wording} mono />
            </div>
          </SubHeading>
        </div>
      )}
    </Section>
  )
}
