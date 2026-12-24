import CloudKit
import Foundation

/// The zone the phone and the Mac share, kept in your iCloud (C145, step 3): the private database of Friday's container
/// (iCloud.com.rubenhayrapetyan.friday), one record zone, its records as LinkZone.swift describes them. Each side keeps
/// its place with CloudKit's change token, so a round fetches only what changed since; a silent push from the zone's
/// subscription wakes the other side when something does. The Mac app (PhoneLink.swift) and the iPhone app compile
/// this same file. Friday Test and builds from Xcode use CloudKit's Development environment, Friday its Production.
final class CloudStore: RecordStore {
    static let container = "iCloud.com.rubenhayrapetyan.friday"
    static let zoneName = "FridayLink"  // tests use a zone of their own (FRIDAY_ZONE), deleted after

    let database: CKDatabase
    private let home: CKContainer
    let zone: CKRecordZone.ID
    private var made = false

    init(container: CKContainer = CKContainer(identifier: CloudStore.container), zoneName: String = CloudStore.zoneName) {
        database = container.privateCloudDatabase
        home = container
        zone = CKRecordZone.ID(zoneName: zoneName, ownerName: CKCurrentUserDefaultName)
    }

    /// This side and the other, for the words: this Mac (System Settings) and your iPhone, or the other way round.
    struct Side: Equatable {
        let device: String, other: String, settings: String
        static let mac = Side(device: "Mac", other: "iPhone", settings: "System Settings")
        static let iPhone = Side(device: "iPhone", other: "Mac", settings: "Settings")
        #if os(macOS)
        static let here = mac
        #else
        static let here = iPhone
        #endif
    }

    /// Whether this device is signed into iCloud and may use it: nil when it is, else what to say.
    static func unavailable(_ container: CKContainer = CKContainer(identifier: CloudStore.container),
                            on side: Side = .here) async -> String? {
        words(for: (try? await container.accountStatus()) ?? .couldNotDetermine, on: side)
    }

    static func words(for status: CKAccountStatus, on side: Side) -> String? {
        switch status {
        case .available: return nil
        case .noAccount:
            return "Sign in to iCloud in \(side.settings) on this \(side.device), with the Apple ID your \(side.other) uses."
        case .restricted: return "iCloud is restricted on this \(side.device) (Screen Time or a profile)."
        case .temporarilyUnavailable: return "iCloud isn't ready on this \(side.device) yet: it may still be signing in."
        default: return "iCloud can't be reached right now."
        }
    }

    func words(for error: Error) -> String { CloudStore.words(for: error, on: .here) }

    func passing(_ error: Error) -> Bool { CloudStore.passing(error) }

    func gone(_ error: Error) -> Bool { CloudStore.gone(error) }

    func refuses(_ error: Error) -> Bool { CloudStore.refuses(error) }

    /// Whether iCloud won't take this record, however often it's asked: what's wrong is in it. Anything else may go yet.
    static func refuses(_ error: Error) -> Bool {
        guard let code = (error as? CKError)?.code else { return false }
        return [.invalidArguments, .limitExceeded, .serverRejectedRequest, .permissionFailure, .constraintViolation,
                .incompatibleVersion].contains(code)
    }

    /// Whether iCloud says the zone isn't there: Friday's data deleted in iCloud's settings.
    static func gone(_ error: Error) -> Bool {
        [.zoneNotFound, .userDeletedZone].contains((error as? CKError)?.code)
    }

    /// What passes by itself, so the same is asked again next round: offline, signed out, iCloud busy or full (as
    /// `words` tells them apart). Anything else from iCloud (a change token refused: changeTokenExpired) isn't.
    static func passing(_ error: Error) -> Bool {
        guard let code = (error as? CKError)?.code else { return true }
        switch code {
        case .networkUnavailable, .networkFailure, .notAuthenticated, .quotaExceeded, .serviceUnavailable,
             .requestRateLimited, .zoneBusy:
            return true
        default:
            return false
        }
    }

    /// What iCloud said went wrong, as a person would say it; anything else, that it can't be reached.
    static func words(for error: Error, on side: Side) -> String {
        switch (error as? CKError)?.code {
        case .networkUnavailable?, .networkFailure?: return "This \(side.device) isn't online."
        case .notAuthenticated?: return words(for: .noAccount, on: side) ?? ""
        case .quotaExceeded?: return "Your iCloud storage is full."
        case .serviceUnavailable?, .requestRateLimited?, .zoneBusy?: return "iCloud is busy. Friday tries again by itself."
        default: return "iCloud can't be reached right now."
        }
    }

    /// Saved whole, as the zone keeps records: CloudKit keeps a field the new version leaves out, so the one it has
    /// is read first and what it had and this hasn't is cleared (found by the contract against iCloud, 10 Dec).
    func save(_ record: LinkRecord) async throws { try await inZone { try await self.put(record) } }

    private func put(_ record: LinkRecord) async throws {
        let id = CKRecord.ID(recordName: record.name, zoneID: zone)
        var kept: CKRecord?
        do { kept = try await database.record(for: id) } catch let error as CKError where error.code == .unknownItem {}
        if let old = kept, old.recordType != record.type {  // another kind by that name: it goes, this comes
            try await delete(record.name)
            kept = nil
        }
        let saving = kept ?? CKRecord(recordType: record.type, recordID: id)
        for key in saving.allKeys() where record.fields[key] == nil { saving[key] = nil }
        for (key, value) in record.fields { saving[key] = value as NSString }
        let saved = try await database.modifyRecords(saving: [saving], deleting: [], savePolicy: .allKeys)
        for (_, result) in saved.saveResults { _ = try result.get() }
    }

    func delete(_ name: String) async throws { try await inZone { try await self.take(name) } }

    private func take(_ name: String) async throws {
        let id = CKRecord.ID(recordName: name, zoneID: zone)
        let done = try await database.modifyRecords(saving: [], deleting: [id])
        for (_, result) in done.deleteResults {
            if case .failure(let error) = result, (error as? CKError)?.code != .unknownItem { throw error }  // gone is gone
        }
    }

    func changes(since token: String?) async throws -> (records: [LinkRecord], deleted: [String], token: String?) {
        try await inZone { try await self.read(since: token) }
    }

    private func read(since token: String?) async throws -> (records: [LinkRecord], deleted: [String], token: String?) {
        var since = token.flatMap(CloudStore.unpack)
        var found: [CKRecord] = []
        var deleted: [String] = []
        while true {
            let page = try await database.recordZoneChanges(inZoneWith: zone, since: since)
            for (_, result) in page.modificationResultsByID { if let change = try? result.get() { found.append(change.record) } }
            deleted += page.deletions.map(\.recordID.recordName)
            since = page.changeToken
            if !page.moreComing { break }
        }
        let ordered = found.sorted { ($0.modificationDate ?? .distantPast) < ($1.modificationDate ?? .distantPast) }
        return (ordered.map(CloudStore.link), deleted, since.flatMap(CloudStore.pack))
    }

    /// Whose iCloud this is, by CloudKit's name for them in Friday's container (not their Apple ID); none when it can't be
    /// said (offline, signed out).
    func account() async -> String? { try? await home.userRecordID().recordName }

    /// Asks iCloud to wake this device (a silent push) when anything in the zone changes; once per device.
    func subscribe() async throws {
        try await makeZone()
        let subscription = CKRecordZoneSubscription(zoneID: zone, subscriptionID: "friday-link-\(zone.zoneName)")
        let info = CKSubscription.NotificationInfo()
        info.shouldSendContentAvailable = true
        subscription.notificationInfo = info
        _ = try await database.modifySubscriptions(saving: [subscription], deleting: [])
    }

    /// Whether the zone is there, without making it (the Mac waits for a phone to make it).
    func hasZone() async throws -> Bool {
        if made { return true }
        do {
            _ = try await database.recordZone(for: zone)
        } catch let error as CKError where error.code == .zoneNotFound || error.code == .userDeletedZone {
            return false
        }
        made = true
        return true
    }

    /// The zone gone, with every record in it (a test's own, at its end).
    func dropZone() async throws {
        _ = try await database.modifyRecordZones(saving: [], deleting: [zone])
        made = false
    }

    /// Work in the zone, made first when it isn't there; one found gone is made again by the next work that needs it (23
    /// Dec, the audit: with Friday's data deleted in iCloud's settings, both sides said iCloud couldn't be reached until
    /// Friday was started again). The Mac asks nothing of it until a phone has (PhoneLink.phoneShowedUp).
    private func inZone<T>(_ work: () async throws -> T) async throws -> T {
        try await makeZone()
        do {
            return try await work()
        } catch {
            if CloudStore.gone(error) { made = false }
            throw error
        }
    }

    private func makeZone() async throws {
        guard !made else { return }
        _ = try await database.modifyRecordZones(saving: [CKRecordZone(zoneID: zone)], deleting: [])
        made = true
    }

    // MARK: - the zone's records as CloudKit keeps them, and back

    static func record(_ link: LinkRecord, in zone: CKRecordZone.ID) -> CKRecord {
        let record = CKRecord(recordType: link.type, recordID: CKRecord.ID(recordName: link.name, zoneID: zone))
        for (key, value) in link.fields { record[key] = value as NSString }
        return record
    }

    static func link(_ record: CKRecord) -> LinkRecord {
        var fields: [String: String] = [:]
        for key in record.allKeys() { if let value = record[key] as? String { fields[key] = value } }
        return LinkRecord(type: record.recordType, name: record.recordID.recordName, fields: fields,
                          at: record.modificationDate)
    }

    /// A change token as text, for RecordStore's string tokens.
    static func pack(_ token: CKServerChangeToken) -> String? {
        (try? NSKeyedArchiver.archivedData(withRootObject: token, requiringSecureCoding: true))?.base64EncodedString()
    }

    static func unpack(_ text: String) -> CKServerChangeToken? {
        Data(base64Encoded: text).flatMap { try? NSKeyedUnarchiver.unarchivedObject(ofClass: CKServerChangeToken.self, from: $0) }
    }
}
