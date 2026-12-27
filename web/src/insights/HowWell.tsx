// How well Friday's lengths do (24 Dec, change 7: UI/lengths, 7), on your own finished work, each to-do guessed only from
// what was timed before it (commands/insights.py lengths_judged), beside the lengths you typed. Under 30 timed it could
// be luck, so it says how many more it takes. Both say what doesn't count: above it, the lengths are learned from meals
// and habits too, and "72 things you timed" beside "14 more" of 30 read as a mistake (25 Dec).

import type { Schemas } from "@/api/client"

const off = (times: number) => (times < 1.05 ? "Hardly at all" : `${times} times`)
const things = (n: number) => `${n} to-do${n === 1 ? "" : "s"}`

export function HowWell({ lengths }: { lengths: Schemas["LengthsJudged"] }) {
  const { timed, need, judged = 0, friday_off, inside, typed = 0, you_off } = lengths
  if (friday_off == null || inside == null)
    return (
      <span style={{ color: "var(--color-neutral-300)", textWrap: "pretty" }}>
        {timed
          ? `You’ve timed ${things(timed)}, not counting meals and habits. Time ${Math.max(1, need - timed)} more and this says how close Friday’s lengths come.`
          : `Time ${need} to-dos and this says how close Friday’s lengths come. Meals and habits don’t count.`}
      </span>
    )
  const cell = { textAlign: "left", padding: "7px 16px 7px 0", verticalAlign: "top" } as const
  const head = { ...cell, fontWeight: 500, fontSize: 12, color: "var(--color-neutral-400)" } as const
  const rows = [
    ["Friday", off(friday_off), `${Math.round(inside * 100)}%`],
    ...(you_off == null ? [] : [["You, when you typed one", off(you_off), "No range"]]),
  ]
  return (
    <>
      <table className="tnum" style={{ borderCollapse: "collapse", width: "100%", maxWidth: 620 }}>
        <thead>
          <tr>
            {["Whose length", "Typically off by", "True inside the range"].map((title) => (
              <th key={title} scope="col" style={head}>
                {title}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(([whose, ...figures]) => (
            <tr key={whose} style={{ borderTop: "1px solid color-mix(in srgb, var(--color-text) 8%, transparent)" }}>
              <th scope="row" style={{ ...cell, fontWeight: 400 }}>
                {whose}
              </th>
              {figures.map((figure) => (
                <td key={figure} style={cell}>
                  {figure}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <span className="fr-kicker" style={{ textWrap: "pretty" }}>
        {judged} of the {things(timed)} you timed, not counting meals and habits. Each is guessed only from what you’d timed before it, so the first few only teach it. The range is meant to hold two out of three.
        {you_off == null ? "" : ` You typed a length for ${typed} of them.`}
      </span>
    </>
  )
}
