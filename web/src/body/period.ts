// The words for Insights' period (2, 4 or 12 weeks) under the Sleep and Meals cards, from the one number their
// figures use, so the lists never say another period than the figures above them (1 Dec, a tester's notes: "Your
// naps: None in the last two weeks" and "Your nights: The last two weeks" with 4 weeks picked).

/** "The last 4 weeks": a period of whole weeks, as the period picker says it ("1 week" for one). */
export function lastWeeks(weeks: number): string {
  return weeks === 1 ? "The last week" : `The last ${weeks} weeks`
}
