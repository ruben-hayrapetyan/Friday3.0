// Initials count only as a word of their own in the event's name (30 Nov, the user's screenshot: "Chem 2091 Lab (room
// G01 C)" asked "Is this time for Read about Beta Risk?", a task with no due date at all: "ab", "abr" and "br", the
// initials of "about Beta Risk", sat inside "lab room"; "Open Table Tennis" and "library room" matched the same way).
import { describe, expect, it } from "vitest"
import { likelyTask, likeness } from "./holds"

const beta = { id: 10, title: "Read about Beta Risk" }

function rng(seed: number) {
  let a = seed >>> 0
  return () => {
    a = (a + 0x6d2b79f5) >>> 0
    let t = a
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

describe("initials inside another word aren't a task's", () => {
  it("the user's events don't ask about Read about Beta Risk", () => {
    for (const event of ["Chem 2091 Lab (room G01 C)", "CS 2112 Lab (room 114)", "Open Table Tennis Practice",
      "Uris 4B02 library room", "Uris 4B04 library room"]) {
      expect(likelyTask(event, [beta]), event).toBeNull()
      expect(likeness(event, beta.title), event).toBe(0)
    }
  })

  it("initials standing as a word still count, glued to a course number or not", () => {
    expect(likeness("A4dd", "CS A4 Design Doc")).toBe(3) // A4, and dd for design doc
    expect(likeness("A4 dd", "CS A4 Design Doc")).toBe(3)
    expect(likeness("BR reading", "Read about Beta Risk")).toBe(2) // br, and "read" in "reading"
    expect(likelyTask("Work on BR", [beta, { id: 11, title: "Laundry" }])?.id).toBeUndefined() // one point isn't enough
  })

  it("over random names: initials hidden inside a longer word never count", () => {
    const letters = "abcdefghijklmnopqrstuvwxyz"
    for (let seed = 1; seed <= 3000; seed++) {
      const r = rng(seed)
      const word = (n: number) => Array.from({ length: n }, () => letters[Math.floor(r() * 26)]).join("")
      const task = Array.from({ length: 2 + Math.floor(r() * 3) }, () => word(3 + Math.floor(r() * 5))).join(" ")
      const initials = task.split(" ").slice(0, 2).map((w) => w[0]).join("")
      const hidden = `${word(1 + Math.floor(r() * 3))}${initials}${word(1 + Math.floor(r() * 3))}`
      const plain = likeness(`${hidden} (room 12)`, task)
      const alone = likeness(`${hidden} ${initials} (room 12)`, task)
      expect(alone, `seed ${seed}: ${task} / ${hidden}`).toBeGreaterThan(plain) // the same initials as a word count
      expect(plain, `seed ${seed}: ${task} / ${hidden}`).toBe(wordScore(`${hidden} (room 12)`, task)) // initials add nothing
    }
  })
})

/** What the task's own words score inside a name (each of 3 letters or more found in it): all a name with the
 * initials only inside a longer word should score. */
function wordScore(name: string, task: string): number {
  const squashed = name.toLowerCase().replace(/[^a-z0-9]/g, "")
  return task.split(" ").filter((w) => w.length >= 3 && squashed.includes(w)).length
}
