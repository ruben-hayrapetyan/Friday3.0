// To-dos (tests/features.toml: items): added the way you'd say it, seen in To-do with what it was read as, opened,
// marked done and opened again; every step checked on the page and on the server.

const find = async (q, title) => (await q("items", { status: "all" })).find((i) => i.title === title)

export default [
  {
    name: "a to-do typed the way you'd say it is added, read as said, and shows in To-do",
    async run({ open, type, has, q, planned, expect }) {
      await open("/todo")
      await type("Add", "E2E lab writeup due fri 5pm ~2h", { enter: true })
      await has("E2E lab writeup")
      const item = await find(q, "E2E lab writeup")
      expect(item, "the server has no E2E lab writeup")
      expect(item.duration_min === 120, `read as ${item.duration_min} min, not 2h`)
      expect(item.due?.endsWith("T17:00") && new Date(item.due).getDay() === 5, `due ${item.due}, not Friday 5pm`)
      await planned()
    },
  },
  {
    name: "its detail opens from its row; Mark done finishes it, Open again opens it",
    async run({ open, until, click, has, q, expect }) {
      const item = await find(q, "E2E lab writeup")
      await open(`/todo?item=${item.id}`)
      await has("Planned sessions")
      await click("Mark done", { within: "[data-panel=todo-detail]" }) // the panel's, not a row's circle
      await until(`true`, 100)
      for (let i = 0; i < 40 && (await find(q, "E2E lab writeup")).status !== "done"; i++) await new Promise((r) => setTimeout(r, 250))
      expect((await find(q, "E2E lab writeup")).status === "done", "Mark done didn't finish it on the server")
      await click("Open again", { within: "[data-panel=todo-detail]" })
      for (let i = 0; i < 40 && (await find(q, "E2E lab writeup")).status !== "todo"; i++) await new Promise((r) => setTimeout(r, 250))
      expect((await find(q, "E2E lab writeup")).status === "todo", "Open again didn't open it on the server")
    },
  },
  {
    name: "Friday decides sets the length it says, says where it's from, and is the length that's planned",
    async run({ open, click, has, until, q, c, day, planned, expect }) {
      const add = async (more) => (await c("add", { title: "E2E kiln glazing", preset: "Errand", duration_min: 30, ...more })).result.item.id
      for (let n = 0; n < 3; n++) await c("done", { id: await add(), actual_min: 105 })
      const id = await add({ due: `${day(3)}T17:00` })
      const { minutes: would, detail } = (await q("item", { id })).guess
      const said = (m) => (m >= 60 ? `${Math.floor(m / 60)}h${m % 60 ? ` ${m % 60}m` : ""}` : `${m}m`)
      expect(would > 30, `Friday would say ${would} min of work that took 105 three times`)
      await open(`/todo?item=${id}`)
      const [least, most] = detail.range // how sure it is (24 Dec, change 7)
      expect(least < would && would < most, `between ${least} and ${most} min, most likely ${would}`)
      const between = `${said(least)} to ${said(most)}, most likely ${said(would)}`
      await has(`Your length. Friday would say ${between}.`)
      await click("Set", { within: "[data-panel=todo-detail]" })
      await click("Friday decides", { within: "[data-panel=todo-detail]" })
      await has(`${between}: 3 like it took you 1h 45m each.`)
      await until(`[...document.querySelectorAll("[data-panel=todo-detail] .fr-chip")].find((b) => b.innerText.trim() === "Friday decides")?.getAttribute("aria-pressed") === "true"`, 5000, "the button lit")
      for (let i = 0; i < 40 && (await q("item", { id })).item.length_by !== "friday"; i++) await new Promise((r) => setTimeout(r, 250))
      const { item } = await q("item", { id })
      expect(item.length_by === "friday" && item.duration_min === would, `the server has ${item.duration_min} min by ${item.length_by}`)
      await planned()
      const total = (await q("item", { id })).blocks.reduce((sum, b) => sum + (new Date(b.end) - new Date(b.start)) / 60_000, 0)
      expect(total === would, `planned ${total} min of the ${would} it shows`)
    },
  },
]
