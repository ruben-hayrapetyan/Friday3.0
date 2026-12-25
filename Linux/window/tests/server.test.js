import assert from "node:assert/strict"
import { createServer } from "node:http"
import { test } from "node:test"
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { FridayServer, isFridays, keptPort, mine, opensOutside } from "../server.js"

test("only Friday's own pages stay in the window", () => {
  const base = "http://127.0.0.1:8765"
  assert.ok(isFridays("http://127.0.0.1:8765/#/inbox", base))
  for (const no of ["http://127.0.0.1:8766/", "http://127.0.0.1:8765.evil.com/", "https://127.0.0.1:8765/", "http://127.0.0.1:8765@evil.com/",
    "http://ana@127.0.0.1:8765/", "http://ana:secret@127.0.0.1:8765/",
    "file:///etc/passwd", "about:blank", "", "javascript:alert(1)"]) assert.ok(!isFridays(no, base), no)
})

test("only the web, mail and phone numbers are handed to the desktop", () => {
  for (const yes of ["https://zoom.us/j/1", "http://example.com", "mailto:a@b.c", "tel:+16075550100"]) assert.ok(opensOutside(yes), yes)
  for (const no of ["file:///etc/passwd", "javascript:alert(1)", "smb://x/y", "vscode://x", "friday://new", "", "x"]) assert.ok(!opensOutside(no), no)
})

async function answering(t, handler) {
  const web = createServer(handler)
  await new Promise((r) => web.listen(0, "127.0.0.1", r))
  t.after(() => (web.closeAllConnections(), web.close())) // a check that fails too: left listening, the run never ended
  return { server: new FridayServer(() => web.address()?.port ?? 1), close: () => (web.closeAllConnections(), web.close()) }
}

test("reads and commands, as the Mac app sends them", async (t) => {
  const got = []
  const { server, close } = await answering(t, (q, s) => {
    let body = ""
    q.on("data", (d) => (body += d)).on("end", () => {
      got.push([q.method, q.url, q.headers["x-friday-client"], body])
      s.setHeader("content-type", "application/json")
      if (q.url === "/api/q/broken") return s.end("{")
      if (q.url === "/api/q/gone") return (s.statusCode = 404), s.end("{}")
      if (q.url === "/api/c/refused") return (s.statusCode = 422), s.end('{"result":{},"detail":"no"}')
      if (q.url === "/api/c/unsaid") return s.end('{"detail":"what is that?"}')
      s.end(q.method === "GET" ? '{"ready":true}' : '{"result":{"message":"Added"}}')
    })
  })
  assert.deepEqual(await server.get("status"), { ready: true })
  assert.equal(await server.get("broken"), null)
  assert.equal(await server.get("gone"), null)
  assert.equal(await server.send("add", { text: "essay 3h" }), true)
  assert.equal(await server.send("refused", {}), false)
  assert.equal(await server.send("unsaid", {}), false, "an answer with no result: not done")
  assert.deepEqual(got[0].slice(0, 2), ["GET", "/api/q/status"])
  assert.deepEqual(got[3], ["POST", "/api/c/add", "linux", '{"text":"essay 3h"}'])
  close()
})

test("nothing there, or one that never answers: null, soon", async (t) => {
  const gone = await answering(t, () => {})
  gone.close()
  assert.equal(await gone.server.get("status"), null)
  assert.equal(await gone.server.send("add", {}), false)
  const slow = await answering(t, () => {})
  slow.server.patience = 50
  const began = Date.now()
  assert.equal(await slow.server.get("status"), null)
  assert.ok(Date.now() - began < 1000)
  slow.close()
})

test("busy isn't gone: an answer that's late, or that isn't one, says Friday is there", async (t) => {
  // 24 Dec, the audit: a server busy for five seconds was "Friday isn't running" in the top bar
  const { server, close } = await answering(t, (q, s) => {
    if (q.url === "/api/q/late") return
    if (q.url === "/api/q/dropped") return q.socket.destroy()
    if (q.url === "/api/q/broke") s.statusCode = 500
    s.end(q.url === "/api/q/cut" ? "{" : '{"ready":true}')
  })
  server.patience = 200
  assert.deepEqual(await server.ask("status"), { said: { ready: true }, busy: false })
  for (const query of ["late", "broke", "cut"]) assert.deepEqual(await server.ask(query), { said: null, busy: true }, query)
  assert.deepEqual(await server.ask("dropped"), { said: null, busy: false }, "broken off: it went away")
  close()
  assert.deepEqual(await server.ask("status"), { said: null, busy: false }, "nothing there")
})

test("a command's answer, whole: what Friday said to one it won't do, and the key its tries share", async (t) => {
  const keys = []
  const { server, close } = await answering(t, (q, s) => {
    keys.push(q.headers["idempotency-key"])
    q.resume()
    if (q.url === "/api/c/late") return
    if (q.url === "/api/c/refused") s.statusCode = 422
    s.end(q.url === "/api/c/refused" ? '{"field":"title","message":"give it a title: what is it?"}' : '{"result":{}}')
  })
  server.patience = 100
  assert.deepEqual(await server.post("add", { text: "x" }, "key-1"), { status: 200, said: { result: {} } })
  assert.deepEqual(await server.post("refused", {}, "key-1"), { status: 422, said: { field: "title", message: "give it a title: what is it?" } })
  assert.equal(await server.post("late", {}), null)
  assert.deepEqual(keys, ["key-1", "key-1", undefined])
  close()
  assert.equal(await server.post("add", {}), null)
})

// 22 Dec, the review: with two people on one computer, the second one's window showed the first one's Friday
const row = (port, uid, state = "0A") => `   0: 0100007F:${port.toString(16).toUpperCase().padStart(4, "0")} 00000000:0000 ${state} 00000000:00000000 00:00000000 00000000  ${uid}        0 1 1 0 100 0 0 10 0`
function listening(...rows) {
  const proc = mkdtempSync(join(tmpdir(), "friday-proc-"))
  mkdirSync(join(proc, "net"))
  writeFileSync(join(proc, "net/tcp"), ["  sl  local_address rem_address   st", ...rows, ""].join("\n"))
  return proc
}

test("only a port nobody else listens on is yours", () => {
  const proc = listening(row(8765, 1001), row(8766, 1000), row(8767, 1001, "01"))
  assert.ok(!mine(8765, proc, 1000))
  assert.ok(mine(8766, proc, 1000))
  assert.ok(mine("8767", proc, 1000), "a connection through it, not a program waiting on it")
  assert.ok(mine(9000, proc, 1000) && mine(8765, "/nowhere", 1000))
  rmSync(proc, { recursive: true })
})

test("another person's Friday is never asked, or told, anything", async (t) => {
  const got = []
  const { server, close } = await answering(t, (q, s) => (got.push(q.url), s.end("{}")))
  const proc = (process.env.FRIDAY_PROC = listening(row(server.port(), process.getuid() + 1)))
  try {
    assert.equal(await server.get("status"), null)
    assert.equal(await server.send("add", { text: "x" }), false)
    assert.deepEqual(got, [])
  } finally {
    delete process.env.FRIDAY_PROC
    rmSync(proc, { recursive: true })
    close()
  }
})

test("Friday is where its folder says, read each time", () => {
  const root = mkdtempSync(join(tmpdir(), "friday-root-"))
  const server = new FridayServer(() => keptPort(root))
  assert.equal(server.base, "http://127.0.0.1:8765")
  writeFileSync(join(root, "port"), "8767\n")
  assert.equal(server.base, "http://127.0.0.1:8767")
  for (const bad of ["", "x", "87 67"]) {
    writeFileSync(join(root, "port"), bad)
    assert.equal(keptPort(root), "8765")
  }
  rmSync(root, { recursive: true })
})
