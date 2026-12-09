import Foundation

// Rounds of the iPhone link (Sources/PhoneLink.swift) from the command line, the same code the app runs: for the
// end-to-end test (tests/system/test_phone_link_e2e.py), a real fridayd and the stand-in for iCloud
// (tests/phone/standin.py), and by hand before the real iCloud exists.
//
//     phonelink --server http://127.0.0.1:8765/ --store http://127.0.0.1:8790/ --mac mac-1 [--rounds 1]
//
// Prints what each round did: the changes answered and whether the snapshot was saved.

func option(_ name: String) -> String? {
    let all = CommandLine.arguments
    return all.firstIndex(of: name).flatMap { $0 + 1 < all.count ? all[$0 + 1] : nil }
}

guard let server = option("--server").flatMap(URL.init(string:)), let store = option("--store").flatMap(URL.init(string:)),
      let mac = option("--mac") else {
    FileHandle.standardError.write(Data("usage: phonelink --server URL --store URL --mac NAME [--rounds N]\n".utf8))
    exit(2)
}
let link = PhoneLink(store: StandInStore(base: store), api: LocalFriday(base: server), mac: mac)
let rounds = Int(option("--rounds") ?? "1") ?? 1
let finished = DispatchSemaphore(value: 0)
Task.detached {
    for round in 1 ... max(1, rounds) {
        let answered = await link.apply()
        let saved = await link.publish()
        print("round \(round): \(answered) answered, snapshot \(saved ? "saved" : "unchanged"), token \(link.token ?? "-")")
    }
    finished.signal()
}
finished.wait()
