import Foundation

// Rounds of the iPhone link (Sources/PhoneLink.swift) from the command line, the same code the app runs: for the
// end-to-end test (tests/system/test_phone_link_e2e.py), a real fridayd and the stand-in for iCloud
// (tests/phone/standin.py), and by hand before the real iCloud exists.
//
//     phonelink --server http://127.0.0.1:8765/ --store http://127.0.0.1:8790/ --mac mac-1 [--rounds 1] [--every 2]
//     phonelink --store icloud --zone NAME ...   your iCloud (as an app with Friday Test's profile: PhoneLinkApp.sh)
//     phonelink --store URL|icloud --contract    the zone's contract against that store; --drop deletes an iCloud zone
//     phonelink --store icloud --zone NAME --schema  every record type and field the link uses, saved and read back
//
// Prints what each round did: the changes answered and whether the snapshot was saved. With --every, a round every that
// many seconds until stopped, as the Mac app runs it (for the iPhone app in the simulator: tests/phone/demo.py).

func option(_ name: String) -> String? {
    let all = CommandLine.arguments
    return all.firstIndex(of: name).flatMap { $0 + 1 < all.count ? all[$0 + 1] : nil }
}

setvbuf(stdout, nil, _IOLBF, 0)
let finished = DispatchSemaphore(value: 0)
var failed = false

/// iCloud (`--store icloud`, a zone of its own with `--zone`) or the stand-in (`--store URL`).
func store() async -> RecordStore? {
    guard let given = option("--store") else { return nil }
    guard given == "icloud" else { return URL(string: given).map(StandInStore.init(base:)) }
    if let why = await CloudStore.unavailable() {
        FileHandle.standardError.write(Data("iCloud: \(why)\n".utf8))
        exit(3)
    }
    return CloudStore(zoneName: option("--zone") ?? CloudStore.zoneName)
}

/// The zone's contract, as the stand-in's tests hold it (tests/phone/test_standin.py), against whatever --store names:
/// saved whole, changes after a token oldest first, a deletion marked, a missing one deleted quietly.
func contract(_ zone: RecordStore) async {
    func expect(_ ok: Bool, _ what: String) {
        print("\(ok ? "ok" : "FAILED"): \(what)")
        if !ok { failed = true }
    }
    do {
        if let cloud = zone as? CloudStore {  // the zone's a phone's to make (14 Dec): asked first, it isn't there, and
            // asking (again, from a store that hasn't seen it) doesn't make it; once something's saved, it is
            let before = try await cloud.hasZone()
            let still = try await CloudStore(zoneName: cloud.zone.zoneName).hasZone()
            try await zone.save(LinkRecord(type: "Snapshot", name: "snapshot/zone", fields: ["made": "8:59"]))
            let made = try await CloudStore(zoneName: cloud.zone.zoneName).hasZone()
            try await zone.delete("snapshot/zone")
            expect(!before && !still && made, "a zone not made yet isn't there, asking doesn't make it, saving does")
            // a token from before the zone was made again is refused, and not as what passes by itself: changes(after:)
            // reads the zone from its start (15 Dec: the iPhone said "Can't reach iCloud" for good on a refused token)
            let old = try await zone.changes(since: nil).token
            try await cloud.dropZone()
            try await zone.save(LinkRecord(type: "Snapshot", name: "snapshot/remade", fields: ["made": "8:59"]))
            var refused: Error?
            do { _ = try await zone.changes(since: old) } catch { refused = error }
            let whole = try await zone.changes(after: old)
            try await zone.delete("snapshot/remade")
            expect(refused != nil && !zone.passing(refused!) && whole.records.map(\.name) == ["snapshot/remade"],
                   "a token from before the zone was made again: refused (\(refused.map { "\($0)" } ?? "not")), read from the start")
        }
        let start = try await zone.changes(since: nil)
        try await zone.save(LinkRecord(type: "Snapshot", name: "snapshot/contract", fields: ["made": "9:00", "body": "a"]))
        try await zone.save(LinkRecord(type: "Command", name: "command/contract-1", fields: ["name": "add"]))
        let first = try await zone.changes(since: start.token)
        expect(first.records.map(\.name) == ["snapshot/contract", "command/contract-1"], "two saved, oldest first")
        try await zone.save(LinkRecord(type: "Snapshot", name: "snapshot/contract", fields: ["made": "9:01"]))
        let second = try await zone.changes(since: first.token)
        expect(second.records == [LinkRecord(type: "Snapshot", name: "snapshot/contract", fields: ["made": "9:01"])],
               "saved again: only it, whole (its old body gone)")
        try await zone.delete("command/contract-1")
        try await zone.delete("command/never-there")
        let third = try await zone.changes(since: second.token)
        expect(third.records.isEmpty && third.deleted == ["command/contract-1"], "a deletion marked, a missing one quiet")
        let again = try await zone.changes(since: third.token)
        expect(again.records.isEmpty && again.deleted.isEmpty, "nothing since: nothing")
        try await zone.save(LinkRecord(type: "Result", name: "snapshot/contract", fields: ["ok": "1"]))
        let retyped = try await zone.changes(since: again.token)
        expect(retyped.records == [LinkRecord(type: "Result", name: "snapshot/contract", fields: ["ok": "1"])]
               && !retyped.deleted.contains("snapshot/contract"), "saved as another kind: that kind, whole, not deleted")
    } catch {
        expect(false, "the zone answered: \(error)")
    }
}

/// Every record type and field the link uses (the phone's Command, the Mac's Snapshot and Result), saved whole and
/// read back, then deleted: CloudKit's Production side takes only the schema deployed to it (14 Dec, the user deployed
/// it), so a type or field missing there is refused here rather than on someone's Mac or phone.
func schema(_ zone: RecordStore) async {
    let body = LinkZone.packed(Data("{}".utf8)) ?? ""
    let records = [
        LinkRecord(type: "Snapshot", name: "snapshot/schema", fields: ["version": "1", "generation": "1",
                                                                       "made": "2026-12-14T13:00", "mac": "mac-schema",
                                                                       "body": body]),
        LinkRecord(type: "Command", name: "command/schema", fields: ["name": "add", "input": "{}"]),
        LinkRecord(type: "Result", name: "result/schema", fields: ["ok": "true", "message": "Done", "command": "add",
                                                                   "command_id": "1", "generation": "1"]),
    ]
    do {
        let start = try await zone.changes(since: nil)
        for record in records {
            do {
                try await zone.save(record)
            } catch {
                print("FAILED: \(record.type) refused: \(error)")
                failed = true
            }
        }
        let back = try await zone.changes(since: start.token)
        for record in records {
            let ok = back.records.contains(record)
            print("\(ok ? "ok" : "FAILED"): \(record.type) with \(record.fields.keys.sorted().joined(separator: ", "))")
            if !ok { failed = true }
            try? await zone.delete(record.name)
        }
    } catch {
        print("FAILED: the zone answered: \(error)")
        failed = true
    }
}

Task.detached {
    guard let zone = await store() else {
        FileHandle.standardError.write(Data("""
            usage: phonelink --store URL|icloud [--zone NAME] --server URL --mac NAME [--rounds N] [--every S]
                   phonelink --store URL|icloud [--zone NAME] --contract | --drop

            """.utf8))
        exit(2)
    }
    if CommandLine.arguments.contains("--contract") {
        await contract(zone)
        exit(failed ? 1 : 0)
    }
    if CommandLine.arguments.contains("--schema") {
        await schema(zone)
        exit(failed ? 1 : 0)
    }
    if CommandLine.arguments.contains("--drop"), let cloud = zone as? CloudStore {
        do { try await cloud.dropZone() } catch { print("FAILED: \(error)"); exit(1) }
        print("dropped \(cloud.zone.zoneName)")
        exit(0)
    }
    guard let server = option("--server").flatMap(URL.init(string:)), let mac = option("--mac") else { exit(2) }
    let link = PhoneLink(store: zone, api: LocalFriday(base: server), mac: mac)
    let reporter = LinkReporter(api: LocalFriday(base: server))  // as the app says how it's going (Settings → Phone)
    if let cloud = zone as? CloudStore { try? await cloud.subscribe() }
    let every = option("--every").flatMap(Double.init)
    let rounds = Int(option("--rounds") ?? (every == nil ? "1" : "0")) ?? 1  // 0: until stopped
    var round = 0
    while rounds == 0 || round < rounds {
        round += 1
        let here = await link.phoneShowedUp()  // as the app's round: nothing until a phone has shown up
        let answered = here ? await link.apply() : 0
        let saved = here ? await link.publish() : false
        if every == nil { await link.answered() }  // the last round: its questions answered before it ends
        if let said = link.report { await reporter.say(said) }
        print("round \(round): \(answered) answered, snapshot \(saved ? "saved" : "unchanged"), token \(link.token == nil ? "-" : "kept"), \(link.failure ?? "linked")")
        if let every { try? await Task.sleep(nanoseconds: UInt64(every * 1_000_000_000)) }
    }
    finished.signal()
}
finished.wait()
