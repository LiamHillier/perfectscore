import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { expect, test } from 'vitest'

import { renderWithFormats } from '@/test/harness'

import { type Rules, RulesForm } from './forms'

/** The forms take a value and report changes, with no API: as New Client uses them. */

const proposal: Rules = {
  columns: [
    { field: 'id', column: 'ref' },
    { field: 'business', column: 'company' },
    { field: 'email', column: 'mail' },
    { field: 'state', column: 'status' },
  ],
  field_rules: [
    {
      name: 'Trading',
      field: 'state',
      operator: 'is one of',
      value: ['open', 'trading'],
      reason: 'Status is {value}',
      withdraws_queued_draft: true,
    },
  ],
  judgement_rules: [],
  first_email_leaves_out: [],
  handoff_topics: [],
  stop_keywords: [],
  promise_wording: [],
}

/** The form over a value it holds itself, reporting each change. */
function Holder({ changes }: { changes: Rules[] }) {
  const [rules, setRules] = useState(proposal)
  return (
    <RulesForm
      value={rules}
      factNames={['Who we are', 'Opening hours']}
      onChange={(next) => {
        changes.push(next)
        setRules(next)
      }}
    />
  )
}

test('The rules form edits a proposal with no API: a test takes the value its operator takes', async () => {
  const user = userEvent.setup()
  const changes: Rules[] = []
  renderWithFormats(<Holder changes={changes} />)

  const rule = screen.getByRole('group', { name: 'Field rule 1' })
  await user.selectOptions(within(rule).getByLabelText('Test'), 'equals')
  expect(within(rule).getByLabelText('Value')).toHaveValue('open')
  await user.selectOptions(within(rule).getByLabelText('Test'), 'is not empty')
  expect(within(rule).getByText('This test takes no value.')).toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'Add a column' }))
  await user.type(screen.getByLabelText('Field 5'), 'kind')
  await user.type(screen.getByLabelText('Column heading for kind'), 'category')
  await user.selectOptions(within(rule).getByLabelText('Field'), 'kind')
  await user.click(screen.getByRole('checkbox', { name: 'Opening hours' }))
  await user.click(screen.getByRole('button', { name: 'Add a Judgement rule' }))
  await user.type(screen.getByLabelText('Judgement rule 1'), 'Skip a business that only sells online.')

  expect(changes.at(-1)).toEqual({
    ...proposal,
    columns: [...proposal.columns, { field: 'kind', column: 'category' }],
    field_rules: [{ ...proposal.field_rules[0], field: 'kind', operator: 'is not empty', value: null }],
    judgement_rules: ['Skip a business that only sells online.'],
    first_email_leaves_out: ['Opening hours'],
  })
  expect(screen.queryByRole('button', { name: 'Remove the column for id' })).not.toBeInTheDocument()
})
