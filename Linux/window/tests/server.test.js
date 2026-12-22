import assert from "node:assert/strict"
import { createServer } from "node:http"
import { test } from "node:test"
import { FridayServer, isFridays, opensOutside } from "../server.js"

test("only Friday's own pages stay in the window", () => {
  const base = "http://127.0.0.1:8765"
  assert.ok(isFridays("http://127.0.0.1:8765/#/inbox", base))
  for (const no of ["http://127.0.0.1:8766/", "http://127.0.0.1:8765.evil.com/", "https://127.0.0.1:8765/", "http://127.0.0.1:8765@evil.com/",
    "file:///etc/passwd", "about:blank", "", "javascript:alert(1)"]) assert.ok(!isFridays(no, base), no)
})

test("only the web, mail and phone numbers are handed to the desktop", () => {
  for (const yes of ["https://zoom.us/j/1", "http://example.com", "mailto:a@b.c", "tel:+16075550100"]) assert.ok(opensOutside(yes), yes)
  for (const no of ["file:///etc/passwd", "javascript:alert(1)", "smb://x/y", "vscode://x", "friday://new", "", "x"]) assert.ok(!opensOutside(no), no)
})

async function answering(handler) {
  const web = createServer(handler)
  await new Promise((r) => web.listen(0, "127.0.0.1", r))
  return { server: new FridayServer(web.address().port), close: () => (web.closeAllConnections(), web.close()) }
}

test("reads and commands, as the Mac app sends them", async () => {
  const got = []
  const { server, close } = await answering((q, s) => {
    let body = ""
    q.on("data", (d) => (body += d)).on("end", () => {
      got.push([q.method, q.url, q.headers["x-friday-client"], body])
      s.setHeader("content-type", "application/json")
      if (q.url === "/api/q/broken") return s.end("{")
      if (q.url === "/api/q/gone") return (s.statusCode = 404), s.end("{}")
      if (q.url === "/api/c/refused") return (s.statusCode = 422), s.end('{"detail":"no"}')
      s.end(q.method === "GET" ? '{"ready":true}' : '{"result":{"message":"Added"}}')
    })
  })
  assert.deepEqual(await server.get("status"), { ready: true })
  assert.equal(await server.get("broken"), null)
  assert.equal(await server.get("gone"), null)
  assert.equal(await server.send("add", { text: "essay 3h" }), true)
  assert.equal(await server.send("refused", {}), false)
  assert.deepEqual(got[0].slice(0, 2), ["GET", "/api/q/status"])
  assert.deepEqual(got[3], ["POST", "/api/c/add", "linux", '{"text":"essay 3h"}'])
  close()
})

test("nothing there, or one that never answers: null, soon", async () => {
  const gone = await answering(() => {})
  gone.close()
  assert.equal(await gone.server.get("status"), null)
  assert.equal(await gone.server.send("add", {}), false)
  const slow = await answering(() => {})
  slow.server.patience = 50
  const began = Date.now()
  assert.equal(await slow.server.get("status"), null)
  assert.ok(Date.now() - began < 1000)
  slow.close()
})
