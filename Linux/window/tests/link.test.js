// Friday's links on Linux: the same cases as the Mac's (Mac/Tests/main.swift, "Friday's links").
import assert from "node:assert/strict"
import { test } from "node:test"
import { addLinked, hashOf, linkIn, linkOf, openedWith, pageArg } from "../link.js"

const add = (text) => ({ add: text })
const open = (action, argument) => ({ open: argument === undefined ? { action } : { action, argument } })

test("add a to-do, open a page or a new box; anything else is ignored", () => {
  assert.deepEqual(linkOf("friday://add?text=essay%203h%20due%20fri"), add("essay 3h due fri"))
  assert.equal(linkOf("friday://add?text=%20%20"), null)
  assert.equal(linkOf("friday://add"), null)
  assert.deepEqual(linkOf("friday://open?page=Inbox"), open("go", "/inbox"))
  assert.deepEqual(linkOf("friday://open"), open("go", "/"))
  assert.equal(linkOf("friday://open?page=passwords"), null)
  assert.equal(linkOf("friday://open?page=constructor"), null)
  assert.deepEqual(linkOf("friday://new?what=event"), open("newEvent"))
  assert.deepEqual(linkOf("friday://new"), open("newTodo"))
  assert.equal(linkOf("fridaytest://add?text=x"), null)
  assert.equal(linkOf("friday://delete?all=1"), null)
  assert.equal(linkOf("https://example.com/?text=x"), null)
  assert.equal(linkOf("not a link"), null)
})

test("every page Friday has, by its name", () => {
  const pages = { plan: "/", todo: "/todo", projects: "/projects", inbox: "/inbox", insights: "/insights", rules: "/rules", settings: "/settings" }
  for (const [name, address] of Object.entries(pages)) assert.deepEqual(linkOf(`friday://open?page=${name}`), open("go", address))
})

test("an invite is only an invite's letters", () => {
  assert.deepEqual(linkOf("friday://join?invite=Inv1te-abcdefghijklmnop"), open("join", "Inv1te-abcdefghijklmnop"))
  assert.equal(linkOf("friday://join?invite=short"), null)
  assert.equal(linkOf("friday://join"), null)
  assert.equal(linkOf("friday://join?invite=%3Cscript%3Exxxxxxxxxxxxxxxx"), null)
  assert.equal(linkOf("friday://join?invite=Inv1te-abcdefghijklmnop%0Ax"), null)
})

test("a + is a +, %2B one too, and %20 or a space a space", () => {
  assert.deepEqual(linkOf("friday://add?text=C++%20homework"), add("C++ homework"))
  assert.deepEqual(linkOf("friday://add?text=+1%20call%20mom"), add("+1 call mom"))
  assert.deepEqual(linkOf("friday://add?text=essay+3h"), add("essay+3h"))
  assert.deepEqual(linkOf("friday://add?text=a%2Bb%20c"), add("a+b c"))
  assert.deepEqual(linkOf("friday://add?text=C++ 2h due fri"), add("C++ 2h due fri"))
})

test("the text is everything after text=, & and # included", () => {
  assert.deepEqual(linkOf("friday://add?text=Tom%20&%20Jerry%20due%20fri"), add("Tom & Jerry due fri"))
  assert.deepEqual(linkOf("friday://add?text=read%20ch.%204#2"), add("read ch. 4#2"))
  assert.deepEqual(linkOf("friday://add?text=a&b=c"), add("a&b=c"))
  assert.deepEqual(linkOf("friday://add?text=Tom%20%26%20Jerry"), add("Tom & Jerry"))
  assert.deepEqual(linkOf("friday://add?text=100%25%20done"), add("100% done"))
  assert.deepEqual(linkOf("friday://add?text=100% done"), add("100% done"))
  assert.deepEqual(linkOf("friday://add?x=1&text=essay"), add("essay"))
  assert.deepEqual(linkOf("friday://open?page=inbox&x=1"), open("go", "/inbox"))
})

test("a to-do can be as long as you like, and is said by how it begins (24 Dec)", async () => {
  // over 500 letters, a pasted paragraph, it was left without a word
  const long = "read the chapter and ".repeat(60) + "send notes"
  assert.deepEqual(linkOf(`friday://add?text=${encodeURIComponent(long)}`), add(long))
  const { why } = await adding(long, [{ status: 422, said: { field: null, message: "No" } }])
  assert.equal(why, `“${long.slice(0, 59)}…” wasn't added. No`)
})

test("the link among what a desktop starts the app with", () => {
  assert.equal(linkIn(["/opt/friday-window", "--some-flag", "friday://new"]), "friday://new")
  assert.equal(linkIn(["/opt/friday-window", "--page=friday://new"]), null)
  assert.equal(linkIn(["/opt/friday-window"]), null)
})

test("the page a window is on, for the one that starts in its place", () => {
  assert.deepEqual(pageArg("http://127.0.0.1:8765/"), ["--page=plan"])
  assert.deepEqual(pageArg("http://127.0.0.1:8765"), ["--page=plan"])
  // as web/src/App.tsx makes them, after the # (23 Dec, the second audit: read before it, every page was the Plan)
  assert.deepEqual(pageArg("http://127.0.0.1:8765/#/"), ["--page=plan"])
  assert.deepEqual(pageArg("http://127.0.0.1:8765/#/inbox"), ["--page=inbox"])
  assert.deepEqual(pageArg("http://127.0.0.1:8765/#/todo?x=1"), ["--page=todo"])
  assert.deepEqual(pageArg("http://127.0.0.1:8765/#/settings/updates"), ["--page=settings"])
  assert.deepEqual(pageArg("http://127.0.0.1:8765/#/passwords"), [])
  assert.deepEqual(pageArg("file:///home/ana/.local/share/friday-app/current/window/starting.html"), [])
  assert.deepEqual(pageArg(""), [])
})

test("what a window was opened with, for the one that starts in its place: Friday's own, not Chrome's flags", () => {
  // 23 Dec, the audit: a request that came as Friday quit, or as an update went in, was lost with the window it reached
  const all = ["/opt/friday-window", "--allow-file-access-from-files", "--page=inbox", "--hidden", "friday://add?text=C++ & 3h", "inbox"]
  assert.deepEqual(openedWith(all), ["--page=inbox", "--hidden", "friday://add?text=C++ & 3h"])
  assert.deepEqual(openedWith(["friday://new"]), [], "the program itself")
  assert.deepEqual(openedWith(["/opt/friday-window"]), [])
})

test("the page a window was on, after the #, kept while it says Friday is starting", () => {
  assert.equal(hashOf("http://127.0.0.1:8765/#/settings/updates", "#/todo"), "#/settings/updates")
  assert.equal(hashOf("http://127.0.0.1:8765/", "#/todo"), "")
  for (const none of ["file:///home/ana/starting.html?why=x", "", "about:blank"]) assert.equal(hashOf(none, "#/todo"), "#/todo", none)
  assert.equal(hashOf("", undefined), "")
})

// ---- a to-do from a link, added without opening Friday

/** `addLinked` with a Friday that answers each try from `answers` in turn (the last one again after that). */
async function adding(text, answers, ready = async () => "") {
  const keys = []
  let pauses = 0
  const said = await addLinked(text, {
    ready,
    pause: async () => void pauses++,
    post: async (key) => (keys.push(key), answers[Math.min(keys.length, answers.length) - 1]),
  })
  return { ...said, keys, pauses }
}
const DONE = { status: 200, said: { result: { message: "Added" } } }

test("a to-do Friday refused says why, once, in the words the Mac app has", async () => {
  // 24 Dec, the audit: "due fri" has no title, and Friday said so; the notification said it didn't answer
  const refused = (said, status = 422) => adding("due fri", [{ status, said }])
  const { why, off, keys } = await refused({ field: "title", message: "give it a title: what is it?" })
  assert.equal(why, "“due fri” wasn't added. Give it a title: what is it?")
  assert.ok(!off && keys.length === 1, "it would say the same again")
  assert.equal((await refused({ field: "due", message: "due: friday the 40th isn't a day" })).why, "“due fri” wasn't added. Friday the 40th isn't a day")
  assert.equal((await refused({ field: null, message: "A number given is too large" })).why, "“due fri” wasn't added. A number given is too large")
})

test("a late answer is asked for again as the same one, so it's added once", async () => {
  const { why, keys, pauses } = await adding("essay 3h", [null, { status: 500, said: { message: "Something broke" } }, DONE])
  assert.equal(why, "")
  assert.ok(keys.length === 3 && new Set(keys).size === 1 && keys[0], JSON.stringify(keys))
  assert.equal(pauses, 2)
  assert.notEqual((await adding("essay 3h", [DONE])).keys[0], keys[0], "typed again, it's another")
})

test("one never answered is given up, with what Friday last said", async () => {
  const silent = await adding("essay 3h", [null])
  assert.equal(silent.why, "“essay 3h” wasn't added. Friday didn't answer")
  assert.ok(!silent.off && silent.keys.length === 5)
  assert.equal((await adding("essay 3h", [{ status: 500, said: { field: null, message: "Something broke" } }])).why, "“essay 3h” wasn't added. Something broke")
  assert.equal((await adding("essay 3h", [{ status: 200, said: {} }])).why, "“essay 3h” wasn't added. Friday didn't answer", "an answer with no result: not done")
})

test("a Friday that can't start is why, and nothing is asked of it", async () => {
  const { why, off, keys } = await adding("essay 3h", [DONE], async () => "The disk is full.")
  assert.equal(why, "“essay 3h” wasn't added. The disk is full.")
  assert.ok(off && keys.length === 0)
})
