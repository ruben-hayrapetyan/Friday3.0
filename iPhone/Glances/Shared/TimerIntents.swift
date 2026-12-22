import AppIntents

/// Pause and Done on the live timer's expanded Dynamic Island (20 Dec, approved): they run in the app, as every tap
/// does there (Phone.stop: shown at once, made by your Mac). The app says what they do when it starts.
enum GlanceActions {
    @MainActor static var stop: ((_ itemId: Int, _ done: Bool) async -> Void)?
}

struct PauseTimerIntent: LiveActivityIntent {
    static let title: LocalizedStringResource = "Pause"
    @Parameter(title: "What's timed") var itemId: Int

    init() {}
    init(itemId: Int) { self.itemId = itemId }

    func perform() async throws -> some IntentResult {
        let stop = await GlanceActions.stop
        await stop?(itemId, false)
        return .result()
    }
}

struct DoneTimerIntent: LiveActivityIntent {
    static let title: LocalizedStringResource = "Done"
    @Parameter(title: "What's timed") var itemId: Int

    init() {}
    init(itemId: Int) { self.itemId = itemId }

    func perform() async throws -> some IntentResult {
        let stop = await GlanceActions.stop
        await stop?(itemId, true)
        return .result()
    }
}
