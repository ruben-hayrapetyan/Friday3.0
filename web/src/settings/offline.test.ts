// No internet, however a source says it (30 Nov, a tester: Slack and GitHub said "Friday couldn't reach Slack: check
// the internet connection" each, rather than one line for all): the page's test, the server's OFFLINE's twin.
import { describe, expect, it } from "vitest"
import { offline, readable } from "./GoogleConnect"

describe("no internet, in a source's error", () => {
  it("is a connector's own words too", () => {
    expect(offline("Friday couldn't reach Slack: check the internet connection")).toBe(true)
    expect(offline("Friday couldn't reach Gmail: check the internet connection, then try again")).toBe(true)
    expect(readable("Friday couldn't reach GitHub: check the internet connection")).toBe("Couldn't reach the internet; reads again once you're online")
  })

  it("isn't a slow or failing server, or a sign-in gone", () => {
    expect(offline("Slack didn't answer in time: Friday tries again shortly")).toBe(false)
    expect(offline("Slack is having trouble (503): Friday tries again")).toBe(false)
    expect(offline("RefreshError: invalid_grant")).toBe(false)
  })
})
