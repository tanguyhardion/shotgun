export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

export type ResultBlock = { n: number; label: string; status: string; out: string }

/** Reads the `[n] LABEL  -> ok|FAILED|SKIPPED` lines of a results message. */
export function parseResults(text: string) {
  const lines = text.split('\n')
  const head = lines[0] || ''
  const blocks: { n: number; label: string; status: string; lines: string[] }[] = []
  let cur: (typeof blocks)[number] | null = null
  let foot = ''
  const re = /^\[(\d+)\] (.*?)\s+-> (ok|FAILED|SKIPPED.*)$/
  for (const l of lines.slice(1)) {
    const m = re.exec(l)
    if (m) {
      cur = { n: +m[1], label: m[2], status: m[3], lines: [] }
      blocks.push(cur)
      continue
    }
    if (l.startsWith('### END RESULTS')) {
      foot = l.replace(/^### END RESULTS:?\s*/, '')
      cur = null
      continue
    }
    if (l.startsWith('### ')) {     // a section after the actions (the task list): not part of the last one
      cur = null
      continue
    }
    cur?.lines.push(l)
  }
  return {
    head,
    foot,
    blocks: blocks.map<ResultBlock>((b) => ({ n: b.n, label: b.label, status: b.status, out: b.lines.join('\n').replace(/\n+$/, '') })),
  }
}
