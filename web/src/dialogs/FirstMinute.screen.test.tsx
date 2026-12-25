// The first minute (change 1, as drawn): one box in place of Setup's questions. Each line's reading beside it as you
// type, a question where only you can tell, and one press for the whole week. Over a real Friday, as a page has it.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { cleanup, render, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router"
import { beforeEach, expect, it, vi } from "vitest"
import { FROM_THE_BUILD } from "@/api/wire"
import { Toasts } from "@/components/Toasts"
import { ShellProvider } from "@/shell/ShellContext"
import { friday } from "@/test/friday"
import { FirstMinute } from "./FirstMinute"

beforeEach(() => localStorage.clear())

async function opened(client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  const closed = vi.fn()
  render(
    <QueryClientProvider client={client}>
      <Toasts>
        <MemoryRouter>
          <ShellProvider today={(await friday.q<{ now: string }>("calendar")).now.slice(0, 10)}>
            <FirstMinute onClose={closed} />
          </ShellProvider>
        </MemoryRouter>
      </Toasts>
    </QueryClientProvider>,
  )
  const user = userEvent.setup()
  const box = await screen.findByRole("textbox", { name: "What's on your plate?" })
  return { user, box, closed, plan: () => screen.getByRole("button", { name: /^(Plan my week|\w+ questions? first)$/ }) as HTMLButtonElement }
}

const group = (name: string) => screen.findByRole("region", { name }, { timeout: 5000 })

it("shows what each line reads as, in its group, as you type", async () => {
  const { user, box, plan } = await opened()
  expect(plan().disabled).toBe(true)
  await user.type(box, "Statistics MWF 10-10:50{Enter}History essay 3h due Friday{Enter}Stats problem set due Thursday{Enter}Dentist Tuesday 2")
  expect((await group("Every week")).textContent).toContain("StatisticsMon, Wed, Fri, 10–10:50am")
  await waitFor(async () => expect((await group("On a day")).textContent).toContain("DentistTuesday, 2pm"))
  const work = await group("To plan")
  expect(within(work).getByText("History essay").nextSibling?.textContent).toBe("3h, due Friday")
  expect(within(work).getByText("Stats problem set").nextSibling?.textContent).toMatch(/^~.+, due Thursday$/)
  expect(plan().disabled).toBe(false)
})

it("asks which day when nothing says it, and waits for the answer", async () => {
  const { user, box, plan } = await opened()
  await user.type(box, "Study group 7-9")
  expect(await screen.findByText("Which day is Study group?", {}, { timeout: 5000 })).toBeTruthy()
  expect(plan().textContent).toBe("One question first")
  expect(plan().disabled).toBe(true)
  await user.click(screen.getByRole("button", { name: "Tuesday" }))
  expect((await group("On a day")).textContent).toContain("Study groupTuesday, 7–9pm")
  await waitFor(() => expect(plan().textContent).toBe("Plan my week"))
})

it("adds it all with your hours in one press", async () => {
  const { user, box, closed, plan } = await opened()
  await user.type(box, "Robotics club saturday 3-5{Enter}Lab notebook 90m due Friday")
  await group("On a day")
  const up = screen.getByRole("textbox", { name: "Up at" })
  await user.clear(up)
  await user.type(up, "7am{Enter}")
  await user.click(screen.getByRole("button", { name: "Work at most" }))
  await user.click(await screen.findByRole("option", { name: "4 hours a day" }))
  await waitFor(() => expect(plan().disabled).toBe(false))
  await user.click(plan())
  await waitFor(() => expect(closed).toHaveBeenCalled(), { timeout: 5000 })
  expect(screen.getByText("Added 2 things")).toBeTruthy()
  expect((await friday.q<{ title: string }[]>("items")).map((i) => i.title)).toContain("Lab notebook")
  const settings = await friday.q<{ sleep: Record<string, { wake: string }>; daily_cap: Record<string, number> }>("settings")
  expect([settings.sleep.mon.wake, settings.daily_cap.mon]).toEqual(["07:00", 4])
})

it("can be skipped, keeping Friday's guesses", async () => {
  const { user, closed } = await opened()
  const skip = screen.getByRole("button", { name: "Skip" }) as HTMLButtonElement
  await waitFor(() => expect(skip.disabled).toBe(false)) // Friday's guesses are here
  await user.click(skip)
  await waitFor(() => expect(closed).toHaveBeenCalled(), { timeout: 5000 })
  expect(screen.queryByText(/setup/i)).toBeNull() // nothing of yours was changed: nothing to say
})

it("keeps what you've written, answers and all, when the page is closed part way", async () => {
  const first = await opened()
  await first.user.type(first.box, "Study group 7-9{Enter}Haircut 3pm")
  await first.user.click((await screen.findAllByRole("button", { name: "Tuesday" }))[0])
  cleanup()
  const { box, plan } = await opened()
  expect((box as HTMLTextAreaElement).value).toBe("Study group 7-9\nHaircut 3pm")
  expect((await group("On a day")).textContent).toContain("Study groupTuesday, 7–9pm")
  await waitFor(() => expect(plan().textContent).toBe("One question first")) // the haircut's
})

it("can join your other device while Friday is still loading, and goes back to what you wrote", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } })
  client.setQueryData(["status"], await friday.q<object>("status"), { updatedAt: FROM_THE_BUILD })
  const { user, box } = await opened(client)
  await user.type(box, "Lab notebook")
  expect(screen.getByText("Friday is loading: type away")).toBeTruthy()
  await user.click(screen.getByRole("button", { name: "Already use Friday on another device?" }))
  expect(await screen.findByRole("textbox", { name: "Already use Friday on another device?" })).toBeTruthy()
  await user.click(screen.getByRole("button", { name: "Back" }))
  expect((screen.getByRole("textbox", { name: "What's on your plate?" }) as HTMLTextAreaElement).value).toBe("Lab notebook")
})
