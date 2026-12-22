// Minimal server-sent events writer. SSE is a plain-text protocol over one long
// HTTP response: each message is `event:`/`id:`/`data:` lines and a blank line.
// The browser's own EventSource handles reconnection, which is why this is enough
// here and a WebSocket would be more moving parts for a one-way stream.

const HEARTBEAT_MS = 25_000;

export function openStream(req, res) {
  res.writeHead(200, {
    'Content-Type': 'text/event-stream; charset=utf-8',
    // `no-transform` and `X-Accel-Buffering` stop proxies from buffering the stream,
    // which would hold messages back until the response ended (it never does).
    'Cache-Control': 'no-cache, no-transform',
    'X-Accel-Buffering': 'no',
    Connection: 'keep-alive',
  });
  res.flushHeaders?.();

  const send = ({ type = 'message', id, data }) => {
    if (res.writableEnded) return;
    // Only messages with a durable id set `id:`. The browser echoes the last one it
    // saw as Last-Event-ID after a drop, so it must always be a timeline cursor.
    if (id) res.write(`id: ${id}\n`);
    res.write(`event: ${type}\n`);
    res.write(`data: ${JSON.stringify(data)}\n\n`);
  };

  // A comment line keeps the connection and any idle proxy timeout alive, and is
  // ignored by EventSource. `retry` tells the browser how long to wait before
  // reconnecting after a drop.
  res.write('retry: 3000\n\n');
  const heartbeat = setInterval(() => {
    if (!res.writableEnded) res.write(': ping\n\n');
  }, HEARTBEAT_MS);
  heartbeat.unref?.();

  const close = () => {
    clearInterval(heartbeat);
    if (!res.writableEnded) res.end();
  };
  req.on('close', close);

  return { send, close };
}
