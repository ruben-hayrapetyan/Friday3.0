// Friday's links on Linux: the same cases as the Mac's (Mac/Tests/main.swift, "Friday's links").
import assert from "node:assert/strict"
import { test } from "node:test"
import { hashOf, linkIn, linkOf, openedWith, pageArg } from "../link.js"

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

test("a to-do is 500 characters at most", () => {
  assert.deepEqual(linkOf(`friday://add?text=${"x".repeat(500)}`), add("x".repeat(500)))
  assert.equal(linkOf(`friday://add?text=${"x".repeat(501)}`), null)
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
