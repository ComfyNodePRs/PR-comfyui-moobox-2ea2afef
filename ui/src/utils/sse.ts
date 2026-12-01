/**
 * Server-sent events read from a fetch body (the assistant's POST streams; EventSource cannot POST).
 * Chunks may end anywhere, even inside a line or a multi-byte character: the parser keeps the rest for the
 * next chunk. An event is `event:` plus `data:` lines ended by a blank line; lines starting with `:` are
 * comments (`: ping`). Data that is not JSON is dropped.
 */

export interface StreamEvent {
  event: string
  data: unknown
}

export class SseParser {
  private buffer = ''
  private event = ''
  private data: string[] = []
  private readonly decoder = new TextDecoder()

  /** Feeds raw bytes; returns the events completed by them. */
  pushBytes(chunk: Uint8Array): StreamEvent[] {
    return this.push(this.decoder.decode(chunk, { stream: true }))
  }

  /** Feeds text; returns the events completed by it. */
  push(text: string): StreamEvent[] {
    this.buffer += text
    const out: StreamEvent[] = []
    let end: number
    while ((end = this.buffer.indexOf('\n')) >= 0) {
      const line = this.buffer.slice(0, end).replace(/\r$/, '')
      this.buffer = this.buffer.slice(end + 1)
      const done = this.line(line)
      if (done) out.push(done)
    }
    return out
  }

  private line(line: string): StreamEvent | null {
    if (line === '') {
      const finished = this.data.length ? this.finish() : null
      this.event = ''
      this.data = []
      return finished
    }
    if (line.startsWith(':')) return null
    const colon = line.indexOf(':')
    const field = colon < 0 ? line : line.slice(0, colon)
    const value = colon < 0 ? '' : line.slice(colon + 1).replace(/^ /, '')
    if (field === 'event') this.event = value
    else if (field === 'data') this.data.push(value)
    return null
  }

  private finish(): StreamEvent | null {
    try {
      return { event: this.event || 'message', data: JSON.parse(this.data.join('\n')) }
    } catch {
      return null
    }
  }
}

/** Reads a stream body to its end, handing every event to `onEvent`. */
export async function readEvents(reader: ReadableStreamDefaultReader<Uint8Array>, onEvent: (event: StreamEvent) => void): Promise<void> {
  const parser = new SseParser()
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    for (const event of parser.pushBytes(value)) onEvent(event)
  }
  for (const event of parser.push('\n\n')) onEvent(event)
}
