export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

export type ResultBlock = { n: number; label: string; status: string; out: string }

const HEADER = /^\[(\d+)\] (.*?)\s+-> (ok|FAILED|SKIPPED.*)$/

/** Reads the `[n] LABEL  -> ok|FAILED|SKIPPED` lines of a results message.
 *
 * An action's output can hold anything, lines that look like a header or a section included, so this
 * works from the end: the END line is the last one, the task list the last section before it, and
 * action n's header is the last `[n] ...` line after a blank line before action n+1's header. */
export function parseResults(text: string) {
  const lines = text.split('\n')
  const head = lines[0] || ''
  let end = lines.length
  while (end > 1 && !lines[end - 1].startsWith('### END RESULTS')) end--
  const foot = end > 1 ? lines[end - 1].replace(/^### END RESULTS:?\s*/, '') : ''
  let stop = end > 1 ? end - 1 : lines.length
  for (let i = stop - 1; i > 1; i--) {
    if (/^### Task list \(\d+\/\d+ done\)/.test(lines[i]) && lines[i - 1] === '') { stop = i; break }
  }
  const at = (i: number) => (i > 1 && lines[i - 1] === '' ? HEADER.exec(lines[i]) : null)
  const count = /(\d+)\/(\d+) actions ran/.exec(head)
  let total = count ? +count[2] : 0
  if (!count) for (let i = 1; i < stop; i++) total = Math.max(total, +(at(i)?.[1] ?? 0))
  const found: { n: number; label: string; status: string; i: number }[] = []
  let bound = stop
  for (let n = total; n >= 1; n--) {
    for (let i = bound - 1; i > 1; i--) {
      const m = at(i)
      if (m && +m[1] === n) {
        found.unshift({ n, label: m[2], status: m[3], i })
        bound = i
        break
      }
    }
  }
  return {
    head,
    foot,
    blocks: found.map<ResultBlock>((b, k) => ({
      n: b.n, label: b.label, status: b.status,
      out: lines.slice(b.i + 1, k + 1 < found.length ? found[k + 1].i : stop).join('\n').replace(/\n+$/, ''),
    })),
  }
}
