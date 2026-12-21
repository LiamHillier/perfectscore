import { type ReactNode, useId, useState } from 'react'

import { Button } from '@/components/ui/button'
import type { Schemas } from '@/lib/api/client'
import { cn } from '@/lib/utils'

/**
 * The forms for a Client's rules, identity and Skill. Setup opens them in place over a saved
 * setup; New Client fills them from a proposal. Each takes a value and reports every change with
 * the whole new value; none fetches or saves, and none checks: the API checks a save exactly as a
 * run reads the file, and says why one fails.
 */

export type Rules = Schemas['SetupRules']
export type FieldRule = Schemas['SetupFieldRule']
export type IdentityLines = Schemas['SetupIdentity']
export type Skill = Schemas['Skill']

/** The Field rule operators, spelt as the rules file writes them. The set is fixed in code. */
export const OPERATORS = ['is one of', 'is not one of', 'in ranges', 'equals', 'is not empty'] as const
type Operator = (typeof OPERATORS)[number]

/** Fields the column mapping must name: the pipeline itself needs them. */
const REQUIRED_FIELDS = ['id', 'business', 'email']

/** What each operator takes as its value. */
function takes(operator: string): 'list' | 'one' | 'none' {
  if (operator === 'equals') return 'one'
  if (operator === 'is not empty') return 'none'
  return 'list'
}

/** A rule's value carried over to a new operator, as that operator takes it. */
function valueFor(operator: Operator, value: FieldRule['value']): FieldRule['value'] {
  const list = value === null ? [] : typeof value === 'string' ? (value ? [value] : []) : value
  switch (takes(operator)) {
    case 'list':
      return list
    case 'one':
      return list[0] ?? ''
    case 'none':
      return null
  }
}

const INPUT =
  'w-full min-w-0 rounded-md border border-line-input bg-white px-3 py-2 text-14 text-fg-body placeholder:text-fg-muted'

// --- Pieces --------------------------------------------------------------------------------

/** A part of a form: its heading and what it is, then its fields. */
function FormPart({ title, note, children }: { title: string; note: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-2.5">
      <div className="flex flex-col gap-0.5">
        <h3 className="m-0 text-13 font-semibold text-ink">{title}</h3>
        <p className="m-0 text-13 text-fg-muted">{note}</p>
      </div>
      {children}
    </div>
  )
}

/** A labelled field: the label above, any hint below, tied to the control by id. */
function Field({
  label,
  hint,
  className,
  children,
}: {
  label: string
  hint?: string
  className?: string
  children: (ids: { id: string; describedBy: string | undefined }) => ReactNode
}) {
  const id = useId()
  const hintId = `${id}-hint`
  return (
    <div className={cn('flex min-w-0 flex-col gap-1.5', className)}>
      <label htmlFor={id} className="text-12 font-medium text-fg-secondary">
        {label}
      </label>
      {children({ id, describedBy: hint ? hintId : undefined })}
      {hint && (
        <p id={hintId} className="m-0 text-12 text-fg-muted">
          {hint}
        </p>
      )}
    </div>
  )
}

function TextField({
  label,
  hint,
  value,
  onChange,
  mono = false,
  lines,
  className,
  placeholder,
}: {
  label: string
  hint?: string
  value: string
  onChange: (value: string) => void
  mono?: boolean
  /** Rows of a multi-line box; a one-line input when not given. */
  lines?: number
  className?: string
  placeholder?: string
}) {
  return (
    <Field label={label} hint={hint} className={className}>
      {({ id, describedBy }) =>
        lines === undefined ? (
          <input
            id={id}
            aria-describedby={describedBy}
            value={value}
            placeholder={placeholder}
            onChange={(event) => onChange(event.target.value)}
            className={cn(INPUT, mono && 'font-mono text-13')}
          />
        ) : (
          <textarea
            id={id}
            aria-describedby={describedBy}
            value={value}
            rows={lines}
            placeholder={placeholder}
            onChange={(event) => onChange(event.target.value)}
            className={cn(INPUT, 'resize-y', mono && 'font-mono text-13')}
          />
        )
      }
    </Field>
  )
}

/**
 * A list a person adds to, changes and removes from, in order. Each entry is labelled with
 * `item` and its number ("Stop keyword 2"); a new entry takes the focus.
 */
function ListEditor({
  item,
  add,
  items,
  onChange,
  mono = false,
  multiline = false,
  placeholder,
}: {
  item: string
  add: string
  items: readonly string[]
  onChange: (items: string[]) => void
  mono?: boolean
  multiline?: boolean
  placeholder?: string
}) {
  const [added, setAdded] = useState(false)
  const change = (index: number, text: string) =>
    onChange(items.map((current, at) => (at === index ? text : current)))
  return (
    <div className="flex flex-col gap-2">
      {items.length > 0 && (
        <ol className="m-0 flex list-none flex-col gap-2 p-0">
          {items.map((text, index) => {
            const label = `${item} ${index + 1}`
            const props = {
              'aria-label': label,
              value: text,
              placeholder,
              autoFocus: added && index === items.length - 1,
              className: cn(INPUT, multiline && 'resize-y', mono && 'font-mono text-13'),
            }
            return (
              <li key={index} className="flex items-start gap-2">
                {multiline ? (
                  <textarea {...props} rows={2} onChange={(event) => change(index, event.target.value)} />
                ) : (
                  <input {...props} onChange={(event) => change(index, event.target.value)} />
                )}
                <Button
                  variant="secondary"
                  size="sm"
                  aria-label={`Remove ${label}`}
                  onClick={() => onChange(items.filter((_, at) => at !== index))}
                >
                  Remove
                </Button>
              </li>
            )
          })}
        </ol>
      )}
      <Button
        variant="link"
        size="link"
        className="min-h-9 self-start"
        onClick={() => {
          setAdded(true)
          onChange([...items, ''])
        }}
      >
        {add}
      </Button>
    </div>
  )
}

function Select({
  label,
  value,
  options,
  onChange,
  mono = false,
}: {
  label: string
  value: string
  options: readonly { value: string; label: string }[]
  onChange: (value: string) => void
  mono?: boolean
}) {
  return (
    <Field label={label}>
      {({ id }) => (
        <select
          id={id}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          className={cn(INPUT, 'min-h-[42px] pr-8', mono && 'font-mono text-13')}
        >
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      )}
    </Field>
  )
}

// --- Rules ---------------------------------------------------------------------------------

/**
 * The rules file's columns, Field rules, Judgement rules and the Facts first emails leave out.
 * A Field rule's field is picked from the mapped fields, its operator from the fixed set, and its
 * value is a list or one value as the operator takes; rules run in the order shown.
 */
export function RulesForm({
  value,
  onChange,
  factNames,
}: {
  value: Rules
  onChange: (rules: Rules) => void
  /** The Fact sheet's Fact names, to pick the ones first emails leave out. */
  factNames: readonly string[]
}) {
  const set = (part: Partial<Rules>) => onChange({ ...value, ...part })
  const fields = [...new Set(value.columns.map((mapped) => mapped.field).filter(Boolean))]
  const rules = value.field_rules
  const setRule = (index: number, rule: FieldRule) =>
    set({ field_rules: rules.map((current, at) => (at === index ? rule : current)) })
  const move = (index: number, by: -1 | 1) => {
    const moved = [...rules]
    const [rule] = moved.splice(index, 1)
    moved.splice(index + by, 0, rule!)
    set({ field_rules: moved })
  }

  return (
    <div className="flex flex-col gap-6">
      <FormPart
        title="Field rules"
        note="Checked in code, in this order. The first one a Prospect fails decides the skip."
      >
        {rules.length > 0 && (
          <ol className="m-0 flex list-none flex-col gap-2.5 p-0">
            {rules.map((rule, index) => (
              <li key={index}>
                <FieldRuleEditor
                  rule={rule}
                  number={index + 1}
                  last={index === rules.length - 1}
                  fields={fields}
                  onChange={(changed) => setRule(index, changed)}
                  onMove={(by) => move(index, by)}
                  onRemove={() => set({ field_rules: rules.filter((_, at) => at !== index) })}
                />
              </li>
            ))}
          </ol>
        )}
        <Button
          variant="link"
          size="link"
          className="min-h-9 self-start"
          onClick={() =>
            set({
              field_rules: [
                ...rules,
                {
                  name: '',
                  field: fields[0] ?? '',
                  operator: 'is one of',
                  value: [],
                  reason: '',
                  withdraws_queued_draft: true,
                },
              ],
            })
          }
        >
          Add a Field rule
        </Button>
      </FormPart>

      <FormPart
        title="Judgement rules"
        note="Plain sentences the Decider applies to every Prospect that passes the Field rules. A rule no operator fits goes here."
      >
        <ListEditor
          item="Judgement rule"
          add="Add a Judgement rule"
          multiline
          items={value.judgement_rules}
          onChange={(judgement_rules) => set({ judgement_rules })}
        />
      </FormPart>

      <FormPart
        title="Columns"
        note="Which column of the Prospect list holds each field the rules use. id, business and email are required; notes is never shown to the Writer."
      >
        <ColumnsEditor columns={value.columns} onChange={(columns) => set({ columns })} />
      </FormPart>

      <FormPart
        title="First emails leave out"
        note="Facts the Writer is never shown for a first email, so a later change to one cannot make a first email already sent wrong."
      >
        <LeaveOutPicker
          factNames={factNames}
          chosen={value.first_email_leaves_out}
          onChange={(first_email_leaves_out) => set({ first_email_leaves_out })}
        />
      </FormPart>
    </div>
  )
}

function FieldRuleEditor({
  rule,
  number,
  last,
  fields,
  onChange,
  onMove,
  onRemove,
}: {
  rule: FieldRule
  number: number
  last: boolean
  fields: readonly string[]
  onChange: (rule: FieldRule) => void
  onMove: (by: -1 | 1) => void
  onRemove: () => void
}) {
  const set = (part: Partial<FieldRule>) => onChange({ ...rule, ...part })
  const fieldOptions = (fields.includes(rule.field) ? fields : [rule.field, ...fields]).map((field) => ({
    value: field,
    label: fields.includes(field) ? field : `${field || 'None'} (not mapped)`,
  }))
  // An operator none of the tests is, as a proposal may give, is shown as it is, to be changed.
  const operatorOptions = [
    ...((OPERATORS as readonly string[]).includes(rule.operator)
      ? []
      : [{ value: rule.operator, label: `${rule.operator || 'None'} (no such test)` }]),
    ...OPERATORS.map((operator) => ({ value: operator, label: operator })),
  ]
  const kind = takes(rule.operator)
  const listed = Array.isArray(rule.value) ? rule.value : []

  return (
    <fieldset className="m-0 flex min-w-0 flex-col gap-3 rounded-md border border-line bg-white px-4 py-3.5">
      <legend className="sr-only">Field rule {number}</legend>
      <div className="flex flex-wrap items-end gap-x-3 gap-y-2">
        <span aria-hidden="true" className="pb-2.5 text-13 text-fg-muted tabular-nums">
          {number}
        </span>
        <TextField
          label="Name"
          value={rule.name}
          onChange={(name) => set({ name })}
          className="flex-[1_1_200px]"
        />
        <div className="flex gap-1.5">
          <Button
            variant="secondary"
            size="sm"
            aria-label={`Move rule ${number} up`}
            disabled={number === 1}
            onClick={() => onMove(-1)}
          >
            Up
          </Button>
          <Button
            variant="secondary"
            size="sm"
            aria-label={`Move rule ${number} down`}
            disabled={last}
            onClick={() => onMove(1)}
          >
            Down
          </Button>
          <Button variant="secondary" size="sm" aria-label={`Remove rule ${number}`} onClick={onRemove}>
            Remove
          </Button>
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <Select label="Field" mono value={rule.field} options={fieldOptions} onChange={(field) => set({ field })} />
        <Select
          label="Test"
          value={rule.operator}
          options={operatorOptions}
          onChange={(operator) =>
            set({ operator, value: valueFor(operator as Operator, rule.value) })
          }
        />
      </div>
      {kind === 'list' && (
        <div className="flex flex-col gap-1.5">
          <span className="text-12 font-medium text-fg-secondary">
            {rule.operator === 'in ranges' ? 'Ranges, both ends included' : 'Values'}
          </span>
          <ListEditor
            item="Value"
            add="Add a value"
            items={listed}
            placeholder={rule.operator === 'in ranges' ? '1000-1999' : undefined}
            onChange={(value) => set({ value })}
          />
        </div>
      )}
      {kind === 'one' && (
        <TextField
          label="Value"
          value={typeof rule.value === 'string' ? rule.value : ''}
          onChange={(value) => set({ value })}
        />
      )}
      {kind === 'none' && <p className="m-0 text-13 text-fg-muted">This test takes no value.</p>}
      <TextField
        label="Reason"
        hint="The one-line reason for a skip. {value} becomes the Prospect's value for the field."
        value={rule.reason}
        onChange={(reason) => set({ reason })}
      />
      <label className="flex items-start gap-2.5 text-13 text-ink">
        <input
          type="checkbox"
          checked={rule.withdraws_queued_draft}
          onChange={(event) => set({ withdraws_queued_draft: event.target.checked })}
          className="mt-0.5 size-4 accent-brand"
        />
        <span className="flex flex-col gap-0.5">
          Withdraws a waiting Draft
          <span className="text-12 text-fg-muted">
            When a later list's row for a Business with a Draft waiting fails this rule. Leave it off
            for a rule about the contact rather than the Business.
          </span>
        </span>
      </label>
    </fieldset>
  )
}

function ColumnsEditor({
  columns,
  onChange,
}: {
  columns: Rules['columns']
  onChange: (columns: Rules['columns']) => void
}) {
  const set = (index: number, part: Partial<Rules['columns'][number]>) =>
    onChange(columns.map((mapped, at) => (at === index ? { ...mapped, ...part } : mapped)))
  const TH = 'border-b border-line-subtle px-3 py-2.5 text-left text-12 font-medium text-fg-muted'
  const TD = 'border-b border-line-subtle px-3 py-2 align-middle'
  return (
    <div className="flex flex-col gap-2">
      <div className="overflow-x-auto rounded-md border border-line">
        <table aria-label="Columns" className="w-full min-w-[420px] border-separate border-spacing-0 text-13 [&_tbody_tr:last-child>*]:border-b-0">
          <thead>
            <tr>
              <th scope="col" className={cn(TH, 'w-[40%]')}>
                Field
              </th>
              <th scope="col" className={cn(TH, 'w-[45%]')}>
                Column heading
              </th>
              <th scope="col" className={cn(TH, 'w-[15%]')}>
                <span className="sr-only">Remove</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {columns.map((mapped, index) => {
              const required = REQUIRED_FIELDS.includes(mapped.field)
              const name = mapped.field || `row ${index + 1}`
              return (
                <tr key={index}>
                  <td className={TD}>
                    {required ? (
                      <span className="flex items-baseline gap-2">
                        <span className="font-mono text-12 text-ink">{mapped.field}</span>
                        <span className="text-12 text-fg-muted">Required</span>
                      </span>
                    ) : (
                      <input
                        aria-label={`Field ${index + 1}`}
                        value={mapped.field}
                        onChange={(event) => set(index, { field: event.target.value })}
                        className={cn(INPUT, 'py-1.5 font-mono text-13')}
                      />
                    )}
                  </td>
                  <td className={TD}>
                    <input
                      aria-label={`Column heading for ${name}`}
                      value={mapped.column}
                      onChange={(event) => set(index, { column: event.target.value })}
                      className={cn(INPUT, 'py-1.5 font-mono text-13')}
                    />
                  </td>
                  <td className={cn(TD, 'text-right')}>
                    {!required && (
                      <Button
                        variant="secondary"
                        size="sm"
                        aria-label={`Remove the column for ${name}`}
                        onClick={() => onChange(columns.filter((_, at) => at !== index))}
                      >
                        Remove
                      </Button>
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <Button
        variant="link"
        size="link"
        className="min-h-9 self-start"
        onClick={() => onChange([...columns, { field: '', column: '' }])}
      >
        Add a column
      </Button>
    </div>
  )
}

function LeaveOutPicker({
  factNames,
  chosen,
  onChange,
}: {
  factNames: readonly string[]
  chosen: readonly string[]
  onChange: (chosen: string[]) => void
}) {
  // A name the Fact sheet no longer has stays listed while it is chosen, so it can be unpicked.
  const names = [...factNames, ...chosen.filter((name) => !factNames.includes(name))]
  if (names.length === 0) {
    return <p className="m-0 text-13 text-fg-muted">The Fact sheet has no Facts to pick from.</p>
  }
  return (
    <div className="flex flex-col gap-1.5">
      {names.map((name) => (
        <label key={name} className="flex items-center gap-2.5 text-13 text-ink">
          <input
            type="checkbox"
            checked={chosen.includes(name)}
            onChange={(event) =>
              onChange(
                event.target.checked
                  ? names.filter((each) => each === name || chosen.includes(each))
                  : chosen.filter((each) => each !== name),
              )
            }
            className="size-4 accent-brand"
          />
          {name}
          {!factNames.includes(name) && <span className="text-12 text-fg-muted">Not on the Fact sheet</span>}
        </label>
      ))}
    </div>
  )
}

/** The rules file's Hand-off topics, Stop keywords and promise wording, as editable lists. */
export function WordsForm({ value, onChange }: { value: Rules; onChange: (rules: Rules) => void }) {
  const set = (part: Partial<Rules>) => onChange({ ...value, ...part })
  return (
    <div className="flex flex-col gap-6">
      <FormPart title="Hand-off topics" note="Always passed to a person, never answered from the Fact sheet.">
        <ListEditor
          item="Hand-off topic"
          add="Add a Hand-off topic"
          items={value.handoff_topics}
          onChange={(handoff_topics) => set({ handoff_topics })}
        />
      </FormPart>
      <FormPart
        title="Stop keywords"
        note="A reply with any of these is a Stop without a model call. Matched as whole words, ignoring case."
      >
        <ListEditor
          item="Stop keyword"
          add="Add a Stop keyword"
          mono
          items={value.stop_keywords}
          onChange={(stop_keywords) => set({ stop_keywords })}
        />
      </FormPart>
      <FormPart
        title="Promise wording"
        note="A Draft with any of these fails its code check and goes to a person."
      >
        <ListEditor
          item="Promise wording"
          add="Add promise wording"
          mono
          items={value.promise_wording}
          onChange={(promise_wording) => set({ promise_wording })}
        />
      </FormPart>
    </div>
  )
}

// --- Identity and Skill --------------------------------------------------------------------

/** How the Client appears in every email: code uses each line exactly as written. */
export function IdentityForm({
  value,
  onChange,
}: {
  value: IdentityLines
  onChange: (identity: IdentityLines) => void
}) {
  const set = (part: Partial<IdentityLines>) => onChange({ ...value, ...part })
  return (
    <div className="flex flex-col gap-3.5">
      <TextField
        label="Name"
        hint="As it must appear in every email."
        value={value.name}
        onChange={(name) => set({ name })}
      />
      <TextField
        label="Under the name"
        hint="Optional: a short line shown under the name on the dashboard."
        value={value.tagline ?? ''}
        onChange={(tagline) => set({ tagline: tagline === '' ? null : tagline })}
      />
      <TextField label="Sender" value={value.sender_name} onChange={(sender_name) => set({ sender_name })} />
      <TextField
        label="First subject"
        hint={'The subject of every first email. Replies use "Re: " and the Thread\'s subject.'}
        value={value.first_email_subject}
        onChange={(first_email_subject) => set({ first_email_subject })}
      />
      <TextField label="Sign-off" lines={2} value={value.sign_off} onChange={(sign_off) => set({ sign_off })} />
      <TextField
        label="Unsubscribe line"
        hint="Added by code to the end of every Draft, word for word."
        lines={2}
        value={value.unsubscribe_line}
        onChange={(unsubscribe_line) => set({ unsubscribe_line })}
      />
    </div>
  )
}

/** The Skill the Writer loads on every Draft: its name, description and body. */
export function SkillForm({ value, onChange }: { value: Skill; onChange: (skill: Skill) => void }) {
  const set = (part: Partial<Skill>) => onChange({ ...value, ...part })
  return (
    <div className="flex flex-col gap-3.5">
      <TextField
        label="Name"
        hint="Lower-case letters, digits and hyphens."
        mono
        value={value.name}
        onChange={(name) => set({ name })}
      />
      <TextField
        label="Description"
        hint="One line: what the Skill is for and when to use it."
        value={value.description}
        onChange={(description) => set({ description })}
      />
      <TextField
        label="Body"
        hint="The business rules and tone the Writer writes under, in Markdown."
        lines={18}
        value={value.body}
        onChange={(body) => set({ body })}
        className="[&_textarea]:text-13 [&_textarea]:leading-5"
      />
    </div>
  )
}
