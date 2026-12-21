/**
 * The rows of a CSV text, each a list of its fields, for showing what a file holds. A quoted
 * field may hold commas, doubled quotes and line breaks. Blank lines are no rows. Nothing here
 * checks a file: the API does, as a run reads it.
 */
export function csvRows(text: string): string[][] {
  const rows: string[][] = []
  let row: string[] = []
  let field = ''
  let quoted = false
  for (let at = 0; at < text.length; at++) {
    const character = text[at]!
    if (quoted) {
      if (character === '"' && text[at + 1] === '"') {
        field += '"'
        at++
      } else if (character === '"') quoted = false
      else field += character
    } else if (character === '"') quoted = true
    else if (character === ',') {
      row.push(field)
      field = ''
    } else if (character === '\n' || character === '\r') {
      if (character === '\r' && text[at + 1] === '\n') at++
      row.push(field)
      if (row.some(Boolean)) rows.push(row)
      row = []
      field = ''
    } else field += character
  }
  row.push(field)
  if (row.some(Boolean)) rows.push(row)
  return rows
}
