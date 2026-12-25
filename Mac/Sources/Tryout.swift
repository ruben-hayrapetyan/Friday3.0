import Foundation

/// `Friday --try`: whether this Friday starts on this Mac, asked before an update goes in (src/friday/sync/trying.py)
/// and before a version is released (scripts/prepare-release.sh). The app's own program is what macOS checks first: one
/// it won't run, for its signature or its age, is ended before this line. Then its own server says whether it starts, on
/// a copy of your data (`fridayd try`: src/friday/server/tryout.py). No window, no menu, no Dock icon: the app itself is
/// never begun. It ends as the server does: 0 when it starts.
enum Tryout {
    static var asked: Bool { CommandLine.arguments.contains("--try") }

    /// How the server is run for it: as the app runs its own, but on the data whoever tries it names.
    static func launcher(_ python: URL, home: URL, base: [String: String], exists: (String) -> Bool,
                         app: Server.ThisApp?) -> Server.Launcher {
        var launcher = Server.bundledLauncher(python, home: home, exists: exists, app: app)
        for named in ["FRIDAY_DATA_DIR", "FRIDAY_CONFIG"] where base[named] != nil { launcher.settings[named] = nil }
        return launcher
    }

    static func run(resources: URL? = Bundle.main.resourceURL, app: Server.ThisApp? = Server.ThisApp.running,
                    base: [String: String] = ProcessInfo.processInfo.environment) -> Int32 {
        let home = FileManager.default.homeDirectoryForCurrentUser
        guard let python = Server.bundledPython(resources: resources, isExecutable: Server.isProgram) else {
            FileHandle.standardError.write(Data("friday: its server isn't in it\n".utf8))
            return 1
        }
        let server = Process()
        server.currentDirectoryURL = home
        Server.prepare(server, launcher(python, home: home, base: base, exists: { FileManager.default.fileExists(atPath: $0) },
                                        app: app), ["try"], user: nil, base: base)
        do { try server.run() } catch {
            FileHandle.standardError.write(Data("friday: its server can't be run: \(error.localizedDescription)\n".utf8))
            return 1
        }
        server.waitUntilExit()
        return server.terminationReason == .exit ? server.terminationStatus : 1  // stopped by macOS: it didn't start
    }
}
