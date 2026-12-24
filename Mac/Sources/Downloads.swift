import AppKit

/// A file saved from the page: the backup (Settings → Integrations → Download). Kept apart from the page so tests can
/// use it (23 Dec, the audit: an error was saved as if it were the backup, and one broken off had already taken the
/// place of the last).
enum Downloads {
    static let notSaved = "The backup wasn't saved"
    static let notMade = "Friday couldn't make it. Your Mac's disk may be full: free some space, then press Download again. "
        + "If it keeps happening, the details are in Settings → Advanced → Diagnose."

    /// Whether the server answered with something other than the file.
    static func refused(_ response: URLResponse) -> Bool {
        (response as? HTTPURLResponse).map { $0.statusCode != 200 } ?? false
    }

    /// Where it's written while it comes: on the same disk as the place you chose, so a full one says so before what's
    /// there is touched. Throws why when none can be made there (24 Dec, the audit: that was taken for Cancel, and you
    /// were left thinking you had a backup).
    static func folder(for chosen: URL) throws -> URL {
        try FileManager.default.url(for: .itemReplacementDirectory, in: .userDomainMask, appropriateFor: chosen, create: true)
    }

    /// The whole file, put where you chose; what was there goes only now (the panel asked about replacing it).
    static func keep(_ file: URL, at chosen: URL) throws {
        if FileManager.default.fileExists(atPath: chosen.path) {
            _ = try FileManager.default.replaceItemAt(chosen, withItemAt: file)
        } else {
            try FileManager.default.moveItem(at: file, to: chosen)
        }
    }

    /// The folder it came into (`folder`), gone with whatever is left in it.
    static func clear(_ file: URL) { try? FileManager.default.removeItem(at: file.deletingLastPathComponent()) }
}
