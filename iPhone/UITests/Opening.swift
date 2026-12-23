import XCTest

extension XCUIApplication {
    /// Opens Friday, and knows it came up with the test's settings: the stand-in for iCloud has heard from it
    /// (tests/phone/standin.py). The first app opened after the simulator starts can come up without them, on a Mac under
    /// load, and then looks in the real iCloud, which has nothing (23 Dec: "Looking for Friday on your Mac" for test1's
    /// whole minute, twice running). Then it's opened again. One that has its settings and shows nothing still fails.
    func launchHeard() {
        let base = launchEnvironment["FRIDAY_STANDIN"].flatMap(URL.init(string:))
        let before = base.flatMap(Self.heard)
        for _ in 0..<3 {
            launch()
            guard let base, let before else { return }  // no stand-in to ask: the test says so itself
            let end = Date().addingTimeInterval(20)
            while Date() < end {
                if let now = Self.heard(at: base), now > before { return }
                Thread.sleep(forTimeInterval: 0.2)
            }
            print("Friday came up without the test's settings: opened again")
        }
    }

    /// How often the phone has read from the stand-in; nil when it doesn't answer.
    private static func heard(at base: URL) -> Int? {
        let answered = DispatchSemaphore(value: 0)
        var found: Int?
        URLSession.shared.dataTask(with: base.appendingPathComponent("heard")) { data, _, _ in
            found = data.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Int] }?["phone"]
            answered.signal()
        }.resume()
        return answered.wait(timeout: .now() + 10) == .success ? found : nil
    }
}
