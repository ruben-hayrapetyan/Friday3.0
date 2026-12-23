import Foundation

/// The phone's clock: now, unless it's told to live ahead, as `fridayd demo --shift-minutes` serves a Friday ahead for
/// screen tests (FRIDAY_SHIFT_MINUTES; tests/phone/demo.py --at). Never set outside tests. Its own file: the glances
/// (the widgets and the live timer, 20 Dec) read it too, without the rest of the phone.
enum Clock {
    static let given = Double(ProcessInfo.processInfo.environment["FRIDAY_SHIFT_MINUTES"] ?? "") ?? 0
    static var shift = given  // the sample week's while it's open: its Thursday at 2pm (Sample.swift)
    static var borrowed: Bool { shift != given }  // by a sample, so nothing of your own is worked out on it (23 Dec)
    private static var held: Date?  // the App Store's pictures: one minute, the status bar's, however long they take
    static func hold(_ at: Date?) { held = at }
    static func now(_ date: Date = Date()) -> Date { held ?? date.addingTimeInterval(shift * 60) }
}
